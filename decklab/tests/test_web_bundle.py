"""In-memory /app.css and /app.js bundling: index.html collapsing, live dev invalidation,
gzip, ETag, CSP, immutable caching, and individual asset fallback."""
import gzip
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib import build, server_http, web_bundle
from decklab.tests.test_server import ServerTestCase

GZIP = {"Accept-Encoding": "gzip, deflate, br"}
NO_CACHE = "no-cache"
NODE = shutil.which("node")


class RealWebBundleTests(ServerTestCase):
    """Serve the real decklab/web/ directory through the HTTP handler."""

    def setUp(self):
        patch = mock.patch.object(self.httpd, "web_dir", server_http.WEB_DIR)
        patch.start()
        self.addCleanup(patch.stop)

    def test_index_collapses_styles_and_deferred_scripts_while_keeping_theme_boot(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Security-Policy"], server_http.PAGE_POLICY)
        self.assertEqual(headers["Cache-Control"], NO_CACHE)
        html = body.decode("utf-8")
        self.assertNotIn("__DECKLAB_WEB_REVISION__", html)
        sheets = re.findall(r'<link rel="stylesheet" href="([^"]+)">', html)
        self.assertEqual(len(sheets), 1)
        self.assertRegex(sheets[0], r"^/app\.css\?v=[0-9a-f]{16}$")
        scripts = re.findall(r'<script src="([^"]+)"( defer)?></script>', html)
        self.assertEqual(len(scripts), 2)
        self.assertRegex(scripts[0][0], r"^/theme-boot\.js\?v=[0-9a-f]{16}$")
        self.assertEqual(scripts[0][1], "")
        self.assertRegex(scripts[1][0], r"^/app\.js\?v=[0-9a-f]{16}$")
        self.assertEqual(scripts[1][1], " defer")

    def test_bundles_serve_all_files_in_order_with_gzip_etag_csp_and_individual_assets(self):
        _, _, index_body = self.request("GET", "/")
        html = index_body.decode("utf-8")
        css_url = re.search(r'href="(/app\.css\?v=[0-9a-f]{16})"', html).group(1)
        js_url = re.search(r'src="(/app\.js\?v=[0-9a-f]{16})"', html).group(1)
        disk_html = (server_http.WEB_DIR / "index.html").read_text(encoding="utf-8")
        css_tags, js_tags = web_bundle.parse_index_tags(disk_html)
        self.assertGreater(len(css_tags), 20)
        self.assertGreater(len(js_tags), 100)

        for url, content_type, expected_names in (
                (css_url, "text/css; charset=utf-8", [m[2] for m in css_tags]),
                (js_url, "text/javascript; charset=utf-8", [m[2] for m in js_tags])):
            with self.subTest(url=url):
                status, plain, body = self.request("GET", url)
                self.assertEqual(status, 200)
                self.assertEqual(plain["Content-Type"], content_type)
                self.assertEqual(plain["Content-Security-Policy"], server_http.DATA_POLICY)
                self.assertEqual(plain["X-Frame-Options"], "DENY")
                self.assertEqual(plain["Vary"], "Accept-Encoding")
                self.assertEqual(plain["Cache-Control"], server_http.IMMUTABLE)
                markers = [f"/* {name} */\n".encode("ascii") for name in expected_names]
                positions = [body.index(marker) for marker in markers]
                self.assertEqual(positions, sorted(positions), "Bundle must keep index.html order")

                status, packed, gz = self.request("GET", url, headers=GZIP)
                self.assertEqual(status, 200)
                self.assertEqual(packed["Content-Encoding"], "gzip")
                self.assertEqual(packed["Cache-Control"], server_http.IMMUTABLE)
                self.assertNotEqual(packed["ETag"], plain["ETag"])
                self.assertEqual(gzip.decompress(gz), body)
                self.assertLess(len(gz), len(body) // 3, "Gzipped bundle should compress cleanly")

                status, revalidated, empty = self.request("GET", url, headers={**GZIP, "If-None-Match": "W/" + packed["ETag"]})
                self.assertEqual((status, empty, revalidated["Cache-Control"]), (304, b"", server_http.IMMUTABLE))

                head_status, head_headers, head_body = self.request("HEAD", url, headers=GZIP)
                self.assertEqual((head_status, head_body), (200, b""))
                self.assertEqual(int(head_headers["Content-Length"]), len(gz))

        # Individual files remain directly reachable, and method/query guards still apply.
        for path, expected in (("/tokens.css", "tokens.css"), ("/core.js", "core.js"), ("/theme-boot.js", "theme-boot.js")):
            status, _, data = self.request("GET", path)
            self.assertEqual(status, 200)
            self.assertEqual(data, (server_http.WEB_DIR / expected).read_bytes())
        self.assertEqual(self.request("POST", "/app.js", b"{}")[0], 405)
        self.assertEqual(self.request("DELETE", "/app.css")[0], 405)
        self.assertEqual(self.request("GET", "/app.js?unknown=1")[0], 400)
        self.assertEqual(self.request("GET", "/app.css?v=bad!value")[0], 400)

    @unittest.skipUnless(NODE, "node not installed")
    def test_bundled_app_js_parses_cleanly_as_one_strict_script(self):
        status, _, body = self.request("GET", "/app.js")
        self.assertEqual(status, 200)
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "app.js"
            bundle.write_bytes(body)
            done = subprocess.run([NODE, "--check", str(bundle)], capture_output=True, text=True, timeout=15)
            self.assertEqual(done.returncode, 0, done.stderr)


class LiveRefreshAndCacheTests(ServerTestCase):
    """In-memory bundle caching, dev refresh on edit, and immutable revision checks."""

    FILES = {
        "index.html": (
            '<!doctype html><head>\n'
            '<meta name="decklab-web-revision" content="__DECKLAB_WEB_REVISION__">\n'
            '<!-- <link rel="stylesheet" href="/ignored.css"> -->\n'
            '<link rel="stylesheet" href="/a.css">\n'
            '<link rel="stylesheet" href="/b.css">\n'
            '<script src="/theme-boot.js"></script>\n'
            '<!-- <script src="/ignored.js" defer></script> -->\n'
            '<script src="/one.js" defer></script>\n'
            '<script src="/app.js" defer></script>\n'
            '</head><body></body>\n'
        ),
        "a.css": "body { margin: 0; }\n",
        "b.css": "main { padding: 8px; }\n",
        "ignored.css": "body { color: red; }\n",
        "theme-boot.js": "window.__boot = true;\n",
        "one.js": '"use strict";\nconst ONE = 1;\n',
        "app.js": '"use strict";\nconst TWO = ONE + 1;\n',
        "ignored.js": 'throw new Error("should not be bundled");\n',
    }

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.web = self.root / "decklab" / "web"
        self.web.mkdir(parents=True)
        for name, text in self.FILES.items():
            (self.web / name).write_bytes(text.encode("utf-8"))
        for target, name, value in (
                (build, "_root", self.root), (build, "_web_assets", None),
                (build, "_web_assets_checked", None), (build, "ASSET_RECHECK_SECONDS", 0.0),
                (self.httpd, "web_dir", self.web)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_comments_excluded_cache_reused_and_edits_invalidate_immediately(self):
        _, _, page = self.request("GET", "/")
        old_stamp = build._web_assets[1][:16]
        self.assertIn(f'/app.css?v={old_stamp}"'.encode(), page)
        self.assertIn(f'/theme-boot.js?v={old_stamp}"'.encode(), page)
        self.assertIn(f'/app.js?v={old_stamp}"'.encode(), page)
        self.assertNotIn(b"/a.css", page)
        self.assertNotIn(b"/one.js", page)

        status, h_js, js_body = self.request("GET", f"/app.js?v={old_stamp}")
        self.assertEqual((status, h_js["Cache-Control"]), (200, server_http.IMMUTABLE))
        self.assertIn(b"const ONE = 1;", js_body)
        self.assertIn(b"const TWO = ONE + 1;", js_body)
        self.assertNotIn(b"should not be bundled", js_body)

        status, h_css, css_body = self.request("GET", f"/app.css?v={old_stamp}")
        self.assertEqual((status, h_css["Cache-Control"]), (200, server_http.IMMUTABLE))
        self.assertIn(b"margin: 0;", css_body)
        self.assertIn(b"padding: 8px;", css_body)
        self.assertNotIn(b"color: red;", css_body)

        # Unchanged files hit _BUNDLE_CACHE without re-reading disk or re-fingerprinting.
        with mock.patch.object(web_bundle.Path, "read_bytes", side_effect=AssertionError("read again")), \
                mock.patch.object(build, "_fingerprints", side_effect=AssertionError("fingerprinted again")):
            for _ in range(3):
                s1, h1, _ = self.request("GET", f"/app.js?v={old_stamp}", headers=GZIP)
                s2, h2, _ = self.request("GET", f"/app.css?v={old_stamp}", headers=GZIP)
                self.assertEqual((s1, h1["Cache-Control"]), (200, server_http.IMMUTABLE))
                self.assertEqual((s2, h2["Cache-Control"]), (200, server_http.IMMUTABLE))

        # Editing one constituent script refreshes /app.js immediately and drops IMMUTABLE on old stamp.
        one = self.web / "one.js"
        stat = one.stat()
        one.write_bytes(b'"use strict";\nconst ONE = 99;\n')
        os.utime(one, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
        status, stale_h, updated_js = self.request("GET", f"/app.js?v={old_stamp}")
        self.assertEqual((status, stale_h["Cache-Control"]), (200, NO_CACHE))
        self.assertIn(b"const ONE = 99;", updated_js)
        self.assertNotEqual(stale_h["ETag"], h_js["ETag"])
        # Unstamped requests also stay no-cache.
        self.assertEqual(self.request("GET", "/app.js")[1]["Cache-Control"], NO_CACHE)

        # A fresh index load issues a new stamp, making both bundles IMMUTABLE again.
        _, _, new_page = self.request("GET", "/")
        new_stamp = build._web_assets[1][:16]
        self.assertNotEqual(new_stamp, old_stamp)
        self.assertIn(f'/app.js?v={new_stamp}"'.encode(), new_page)
        self.assertEqual(self.request("GET", f"/app.js?v={new_stamp}")[1]["Cache-Control"], server_http.IMMUTABLE)
        self.assertEqual(self.request("GET", f"/app.css?v={new_stamp}")[1]["Cache-Control"], server_http.IMMUTABLE)

    def test_file_changing_mid_bundle_read_is_not_cached(self):
        key = (str(self.web), "css")
        web_bundle._BUNDLE_CACHE.pop(key, None)
        calls = 0
        real_stat = web_bundle._stat_key

        def shifting_stat(path):
            nonlocal calls
            calls += 1
            mtime, size = real_stat(path)
            return (mtime + (1_000_000 if calls > 3 else 0), size)

        with mock.patch.object(web_bundle, "_stat_key", side_effect=shifting_stat):
            result = web_bundle.bundle_body(self.web, "css", server_http.StaticBody)
        self.assertIsNotNone(result)
        self.assertNotIn(key, web_bundle._BUNDLE_CACHE)


if __name__ == "__main__":
    unittest.main()
