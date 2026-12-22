"""Unit and end-to-end tests for Deck Lab Scanner direct NAS Audit Batch (.zip) upload."""
from datetime import datetime, timezone
import hashlib
import http.client
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile

from scripts import batch_receiver


ROOT = Path(__file__).resolve().parents[3]
PWA_DIR = ROOT / "decklab" / "scanner_pwa"
NODE = shutil.which("node")


def _make_batch_zip(label="creatures-w", captures=2):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        manifest = {
            "schemaVersion": 1,
            "batchLabel": label,
            "summary": {"totalCaptures": captures},
            "items": [],
        }
        zf.writestr("batch.json", json.dumps(manifest))
        zf.writestr("crops/001-card.jpg", b"\xff\xd8\xff\xe0test-card")
    return buf.getvalue()


def _start_server(out_dir, **kwargs):
    server = batch_receiver.create_server(out_dir, host="127.0.0.1", port=0, **kwargs)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _stop_server(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


class BatchReceiverTests(unittest.TestCase):
    def test_sanitize_zip_filename(self):
        now = datetime(2026, 12, 22, 3, 4, 5, tzinfo=timezone.utc)
        self.assertEqual(batch_receiver.sanitize_zip_filename("../../evil.zip", now=now), "evil.zip")
        self.assertEqual(batch_receiver.sanitize_zip_filename(r"C:\tmp\my batch!.ZIP", now=now), "my-batch.zip")
        self.assertEqual(batch_receiver.sanitize_zip_filename("no-ext-file", now=now), "no-ext-file.zip")
        self.assertEqual(batch_receiver.sanitize_zip_filename("///", now=now), "decklab-batch-2026-12-22-030405.zip")
        self.assertEqual(batch_receiver.sanitize_zip_filename("...---", now=now), "decklab-batch-2026-12-22-030405.zip")
        long_name = "a" * 140 + ".zip"
        sanitized = batch_receiver.sanitize_zip_filename(long_name, now=now)
        self.assertTrue(sanitized.endswith(".zip"))
        self.assertEqual(len(sanitized), 96 + 4)

    def test_cli_generate_token_and_non_loopback_guard(self):
        gen = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "batch_receiver.py"), "--generate-token"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(gen.returncode, 0, gen.stderr)
        self.assertGreaterEqual(len(gen.stdout.strip()), 32)

        refused = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "batch_receiver.py"), "--host", "0.0.0.0"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(refused.returncode, 2)
        self.assertIn("without an upload token", refused.stderr)

    def test_http_cors_auth_validation_collisions_and_put(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "batches"
            token = "test-secret-token-value"
            server, thread = _start_server(
                out_dir,
                token=token,
                allow_origins=("https://scanner.example.com",),
                max_bytes=4096,
            )
            port = server.server_address[1]
            try:
                def req(method, path, body=None, headers=None):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    try:
                        conn.request(method, path, body=body, headers=headers or {})
                        resp = conn.getresponse()
                        return resp.status, dict(resp.getheaders()), resp.read()
                    finally:
                        conn.close()

                # OPTIONS preflight allowed origin succeeds without Authorization.
                st, hdrs, _ = req("OPTIONS", "/upload", headers={"Origin": "https://scanner.example.com"})
                self.assertEqual(st, 204)
                self.assertEqual(hdrs.get("Access-Control-Allow-Origin"), "https://scanner.example.com")
                self.assertEqual(hdrs.get("Vary"), "Origin")
                self.assertEqual(hdrs.get("Cross-Origin-Resource-Policy"), "cross-origin")
                self.assertIn("Authorization", hdrs.get("Access-Control-Allow-Headers", ""))

                # OPTIONS preflight disallowed origin is rejected with 403.
                st, hdrs, _ = req("OPTIONS", "/upload", headers={"Origin": "https://evil.example.net"})
                self.assertEqual(st, 403)
                self.assertNotIn("Access-Control-Allow-Origin", hdrs)

                # GET /health without auth reports auth_required=True, authenticated=False.
                st, hdrs, raw = req("GET", "/health", headers={"Origin": "https://scanner.example.com"})
                self.assertEqual(st, 200)
                data = json.loads(raw.decode("utf-8"))
                self.assertEqual(data["ok"], True)
                self.assertEqual(data["auth_required"], True)
                self.assertEqual(data["authenticated"], False)

                # GET /health with valid Bearer reports authenticated=True.
                st, _, raw = req("GET", "/health", headers={"Authorization": f"Bearer {token}"})
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw.decode("utf-8"))["authenticated"], True)

                # GET /health with bad Bearer returns 401.
                st, _, _ = req("GET", "/health", headers={"Authorization": "Bearer wrong"})
                self.assertEqual(st, 401)

                zip_bytes = _make_batch_zip(label="lands-mono", captures=3)
                auth_hdr = {"Authorization": f"Bearer {token}"}

                # POST without auth fails 401 with CORS headers intact.
                st, hdrs, _ = req("POST", "/upload", body=zip_bytes, headers={"Origin": "https://scanner.example.com"})
                self.assertEqual(st, 401)
                self.assertEqual(hdrs.get("Access-Control-Allow-Origin"), "https://scanner.example.com")

                # Missing Content-Length fails 411.
                st, _, _ = req("POST", "/upload", headers={**auth_hdr, "Transfer-Encoding": "chunked"})
                self.assertEqual(st, 411)

                # Oversized body fails 413.
                st, _, _ = req("POST", "/upload", body=b"x" * 5000, headers=auth_hdr)
                self.assertEqual(st, 413)

                # Corrupt non-ZIP fails 400.
                st, _, _ = req("POST", "/upload", body=b"not-a-zip-file", headers=auth_hdr)
                self.assertEqual(st, 400)

                # Valid POST saves file and computes SHA-256 + captures.
                st, _, raw = req(
                    "POST",
                    "/upload",
                    body=zip_bytes,
                    headers={**auth_hdr, "Content-Type": "application/zip", "X-DeckLab-Filename": "../../lands.zip"},
                )
                self.assertEqual(st, 201)
                res = json.loads(raw.decode("utf-8"))
                self.assertEqual(res["saved_as"], "lands.zip")
                self.assertEqual(res["sha256"], hashlib.sha256(zip_bytes).hexdigest())
                self.assertEqual(res["captures"], 3)

                # Duplicate filenames auto-suffix without overwriting.
                st2, _, raw2 = req(
                    "POST",
                    "/upload",
                    body=zip_bytes,
                    headers={**auth_hdr, "X-DeckLab-Filename": "lands.zip"},
                )
                st3, _, raw3 = req(
                    "POST",
                    "/upload",
                    body=zip_bytes,
                    headers={**auth_hdr, "X-DeckLab-Filename": "lands.zip"},
                )
                self.assertEqual(st2, 201)
                self.assertEqual(st3, 201)
                self.assertEqual(json.loads(raw2.decode("utf-8"))["saved_as"], "lands-2.zip")
                self.assertEqual(json.loads(raw3.decode("utf-8"))["saved_as"], "lands-3.zip")

                # PUT /custom.zip uses path filename when header omitted.
                st4, _, raw4 = req("PUT", "/custom.zip", body=zip_bytes, headers=auth_hdr)
                self.assertEqual(st4, 201)
                self.assertEqual(json.loads(raw4.decode("utf-8"))["saved_as"], "custom.zip")
                self.assertTrue((out_dir / "custom.zip").is_file())
            finally:
                _stop_server(server, thread)

    def test_wildcard_cors_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            server, thread = _start_server(Path(tmp) / "batches")
            port = server.server_address[1]
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                conn.request("OPTIONS", "/upload", headers={"Origin": "https://any.example.com"})
                resp = conn.getresponse()
                resp.read()
                hdrs = dict(resp.getheaders())
                conn.close()
                self.assertEqual(resp.status, 204)
                self.assertEqual(hdrs.get("Access-Control-Allow-Origin"), "*")
            finally:
                _stop_server(server, thread)


@unittest.skipUnless(NODE, "Requires Node.js")
class ScannerPwaUploadTests(unittest.TestCase):
    def _run_node(self, script):
        proc = subprocess.run(
            [NODE, "--input-type=module", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            self.fail(
                f"Node test failed (rc={proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        return proc.stdout

    def test_batch_upload_helpers_and_validation(self):
        upload_url = (PWA_DIR / "batch-upload.js").resolve().as_uri()
        script = f"""
        import assert from "node:assert/strict";
        import {{
          NAS_SETTINGS_STORAGE_KEY,
          validateNasUrl,
          validateNasToken,
          resolveNasEndpoints,
          sanitizeHeaderValue,
          loadNasSettings,
          saveNasSettings,
          clearNasSettings,
          uploadBatchBundle,
        }} from {json.dumps(upload_url)};

        assert.equal(NAS_SETTINGS_STORAGE_KEY, "decklab-scanner-pwa-nas-v1");
        assert.equal(validateNasUrl("https://nas-upload.example.com/upload/", "https:").ok, true);
        assert.equal(validateNasUrl("https://nas-upload.example.com/upload/", "https:").url, "https://nas-upload.example.com/upload");
        assert.equal(validateNasUrl("http://localhost:8787", "https:").ok, true);
        assert.equal(validateNasUrl("http://127.0.0.1:8787/upload", "https:").ok, true);
        assert.equal(validateNasUrl("http://nas.example.com:8787/upload", "https:").ok, false);
        assert.equal(validateNasUrl("ftp://nas.example.com/upload", "https:").ok, false);
        assert.equal(validateNasUrl("", "https:").ok, false);

        assert.deepEqual(
          resolveNasEndpoints("https://nas.example.com"),
          {{ uploadUrl: "https://nas.example.com/upload", healthUrl: "https://nas.example.com/health" }},
        );
        assert.deepEqual(
          resolveNasEndpoints("https://nas.example.com/"),
          {{ uploadUrl: "https://nas.example.com/upload", healthUrl: "https://nas.example.com/health" }},
        );
        assert.deepEqual(
          resolveNasEndpoints("https://nas.example.com/upload"),
          {{ uploadUrl: "https://nas.example.com/upload", healthUrl: "https://nas.example.com/health" }},
        );
        assert.deepEqual(
          resolveNasEndpoints("https://nas.example.com/subpath"),
          {{ uploadUrl: "https://nas.example.com/subpath/upload", healthUrl: "https://nas.example.com/subpath/health" }},
        );
        assert.deepEqual(
          resolveNasEndpoints("https://nas.example.com/subpath/upload/"),
          {{ uploadUrl: "https://nas.example.com/subpath/upload", healthUrl: "https://nas.example.com/subpath/health" }},
        );

        assert.equal(validateNasToken("abc-123_XYZ").ok, true);
        assert.equal(validateNasToken("bad\\ntoken").ok, false);
        assert.equal(validateNasToken("tokén").ok, false);
        assert.equal(sanitizeHeaderValue("deck:my—deck\\n2026"), "deck:mydeck2026");

        const map = new Map();
        const storage = {{
          getItem: (k) => (map.has(k) ? map.get(k) : null),
          setItem: (k, v) => map.set(k, String(v)),
          removeItem: (k) => map.delete(k),
        }};
        assert.deepEqual(loadNasSettings(storage), {{ url: "", token: "", autoClear: false }});
        saveNasSettings(storage, {{ url: "https://nas.example.com/upload", token: "tok", autoClear: true }});
        assert.deepEqual(loadNasSettings(storage), {{ url: "https://nas.example.com/upload", token: "tok", autoClear: true }});
        clearNasSettings(storage);
        assert.deepEqual(loadNasSettings(storage), {{ url: "", token: "", autoClear: false }});

        const offRes = await uploadBatchBundle({{
          bytes: new Uint8Array([1, 2, 3]),
          filename: "test.zip",
          settings: {{ url: "https://nas.example.com/upload", token: "tok" }},
          onLine: false,
        }});
        assert.equal(offRes.ok, false);
        assert.match(offRes.message, /Offline/);
        console.log("UPLOAD_HELPERS_OK");
        """
        out = self._run_node(script)
        self.assertIn("UPLOAD_HELPERS_OK", out)

    def test_end_to_end_node_fetch_to_batch_receiver(self):
        batch_url = (PWA_DIR / "batch-export.js").resolve().as_uri()
        upload_url = (PWA_DIR / "batch-upload.js").resolve().as_uri()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "nas-batches"
            token = "e2e-upload-token-123"
            server, thread = _start_server(out_dir, token=token)
            base_url = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                script = f"""
                import assert from "node:assert/strict";
                import {{ buildBatchZipBundle }} from {json.dumps(batch_url)};
                import {{ testNasConnection, uploadBatchBundle }} from {json.dumps(upload_url)};

                const bundle = buildBatchZipBundle(
                  [{{
                    id: "b-1",
                    capturedAt: "2026-12-22T01:02:03.000Z",
                    source: "Live card 1",
                    found: true,
                    confidence: "exact",
                    name: "Sol Ring",
                    set: "cmm",
                    set_name: "Commander Masters",
                    collector_number: "97",
                    finish: "foil",
                    finishes: ["nonfoil", "foil"],
                    rarity: "uncommon",
                    scryfall_id: "33333333-3333-3333-3333-333333330097",
                    lang: "en",
                    candidates: [],
                    evidence: {{ foilMark: "star" }},
                  }}],
                  new Map([["b-1", {{ cardJpeg: new Uint8Array([0xFF, 0xD8, 0xFF, 0xE0, 1, 2, 3]) }}]]),
                  {{ label: "creatures-w", date: new Date("2026-12-22T01:05:00Z") }},
                );

                // Wrong token fails cleanly without throwing.
                const badPing = await testNasConnection({{ url: {json.dumps(base_url)}, token: "wrong" }});
                assert.equal(badPing.ok, false);
                assert.equal(badPing.status, 401);

                const badUpload = await uploadBatchBundle({{
                  bytes: bundle.bytes,
                  filename: bundle.filename,
                  label: "creatures-w",
                  settings: {{ url: {json.dumps(base_url)}, token: "wrong" }},
                }});
                assert.equal(badUpload.ok, false);
                assert.equal(badUpload.status, 401);

                // Valid token connects and uploads twice, auto-suffixing the second bundle.
                const goodPing = await testNasConnection({{ url: {json.dumps(base_url)}, token: {json.dumps(token)} }});
                assert.equal(goodPing.ok, true);

                const up1 = await uploadBatchBundle({{
                  bytes: bundle.bytes,
                  filename: bundle.filename,
                  label: "creatures—w",
                  settings: {{ url: {json.dumps(base_url)}, token: {json.dumps(token)} }},
                }});
                assert.equal(up1.ok, true);
                assert.equal(up1.savedAs, "decklab-batch-creatures-w-2026-12-22.zip");

                const up2 = await uploadBatchBundle({{
                  bytes: bundle.bytes,
                  filename: bundle.filename,
                  label: "creatures-w",
                  settings: {{ url: {json.dumps(base_url)}, token: {json.dumps(token)} }},
                }});
                assert.equal(up2.ok, true);
                assert.equal(up2.savedAs, "decklab-batch-creatures-w-2026-12-22-2.zip");
                console.log("E2E_UPLOAD_OK");
                """
                out = self._run_node(script)
                self.assertIn("E2E_UPLOAD_OK", out)

                for name in (
                    "decklab-batch-creatures-w-2026-12-22.zip",
                    "decklab-batch-creatures-w-2026-12-22-2.zip",
                ):
                    zpath = out_dir / name
                    self.assertTrue(zpath.is_file(), f"missing uploaded zip {name}")
                    with zipfile.ZipFile(zpath, "r") as zf:
                        self.assertIsNone(zf.testzip())
                        self.assertIn("batch.json", zf.namelist())
                        self.assertIn("crops/001-card.jpg", zf.namelist())
                        manifest = json.loads(zf.read("batch.json").decode("utf-8"))
                        self.assertEqual(manifest["summary"]["totalCaptures"], 1)
            finally:
                _stop_server(server, thread)

    def test_html_and_css_expose_nas_upload_controls(self):
        html = (PWA_DIR / "index.html").read_text(encoding="utf-8")
        css = (PWA_DIR / "scanner.css").read_text(encoding="utf-8")
        for hook in (
            "upload-batch-btn",
            "nas-settings-btn",
            "nas-settings-panel",
            "nas-url-input",
            "nas-token-input",
            "nas-autoclear-input",
            "nas-save-btn",
            "nas-test-btn",
            "nas-clear-btn",
            "nas-status",
        ):
            self.assertIn(hook, html)
        nas_input_block = re.search(r"\.nas-input\s*\{([^}]*)\}", css)
        self.assertIsNotNone(nas_input_block, ".nas-input rule missing in scanner.css")
        self.assertIn("font-size: 1rem;", nas_input_block.group(1))


if __name__ == "__main__":
    unittest.main()
