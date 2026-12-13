"""Tests for binary multipart/form-data uploads to POST /api/collection/scan (WS-E)."""
import base64
import http.client
import json
import struct
import threading
import unittest
import zlib
from unittest import mock

from decklab.lib import access, api, scan_printing_footer, scan_printing_review, scan_visual, scan_vlm, server_http
from decklab.lib.api import collection_scan, scan_diagnostics
from decklab.tests.test_access import AUD, TEAM, Fetcher, claims, token
from decklab.tests.test_api import Sandbox
from decklab.tests.test_server import ServerTestCase, WRITE

_PROFILES = [
    {"id": "matt", "name": "Matt", "plays_as": "user", "role": "admin", "space": "home", "emails": ["matt@example.com"]},
    {"id": "user1", "name": "User1", "plays_as": "wife", "role": "member", "space": "home", "emails": ["user1@example.com"]},
    {"id": "user2", "name": "User2", "plays_as": None, "role": "member", "space": "user2", "emails": ["user2@example.com"]},
]


def _minimal_png(width=32, height=32, rgb=(24, 36, 48)):
    """Build a valid minimal PNG without requiring Pillow."""
    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    row = b"\x00" + bytes(rgb) * width
    raw = zlib.compress(row * height)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def _minimal_jpeg(width=32, height=32):
    """Build a minimal complete JPEG header+EOI accepted by accessory_fetch.sniff/dimensions/_jpeg."""
    sof0 = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    sos = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x00"
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + sof0 + sos + b"\xff\xd9"


def _build_multipart(parts, boundary="----DeckLabTestBoundary987654"):
    """Build an RFC 7578 multipart/form-data payload from (name, payload, content_type, filename) tuples."""
    chunks = []
    b_bytes = boundary.encode("ascii")
    for item in parts:
        name, payload = item[0], item[1]
        ctype = item[2] if len(item) > 2 else None
        filename = item[3] if len(item) > 3 else None
        disp = f'form-data; name="{name}"'
        if filename:
            disp += f'; filename="{filename}"'
        headers = [f"Content-Disposition: {disp}"]
        if ctype:
            headers.append(f"Content-Type: {ctype}")
        raw_payload = payload if isinstance(payload, bytes) else payload.encode("utf-8")
        chunks.append(b"--" + b_bytes + b"\r\n" + "\r\n".join(headers).encode("ascii") + b"\r\n\r\n" + raw_payload + b"\r\n")
    chunks.append(b"--" + b_bytes + b"--\r\n")
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class ScanMultipartHttpTests(ServerTestCase):
    def _scan_patches(self, ocr_fn):
        return (
            mock.patch.object(collection_scan, "OCR", ocr_fn),
            mock.patch.object(scan_printing_footer, "evidence", return_value={}),
            mock.patch.object(scan_printing_review, "available", return_value=False),
            mock.patch.object(scan_visual, "identify", return_value=None),
            mock.patch.object(scan_vlm, "enabled", return_value=False),
        )

    def _post_multipart(self, parts, *, boundary="----DeckLabTestBoundary987654", extra_headers=None,
                        viewer="matt", script=False):
        body, ctype = _build_multipart(parts, boundary=boundary)
        headers = {
            "Content-Type": ctype,
            "X-Deck-Lab": "1",
            "Origin": f"http://127.0.0.1:{self.port}",
        }
        if viewer is not None:
            headers["X-Deck-Lab-Viewer"] = viewer
        if extra_headers:
            headers.update(extra_headers)
        return self.request("POST", "/api/collection/scan", body=body, headers=headers, script=script)

    def test_single_photo_and_burst_multipart_match_json_contract(self):
        png_a = _minimal_png(32, 32, (20, 40, 60))
        jpeg_b = _minimal_jpeg(40, 56)
        seen_sizes = []

        def fake_ocr(path):
            seen_sizes.append(path.read_bytes())
            return ["Llanowar Elves", "C 0227", "FDN • EN"]

        with (
            mock.patch.object(collection_scan, "OCR", fake_ocr),
            mock.patch.object(scan_printing_footer, "evidence", return_value={}),
            mock.patch.object(scan_printing_review, "available", return_value=False),
            mock.patch.object(scan_visual, "identify", return_value=None),
            mock.patch.object(scan_vlm, "enabled", return_value=False),
        ):
            # Single PNG with reversed part order (photo before meta)
            meta = json.dumps({"profile": "matt", "space": "home", "diagnostics": True})
            status, _, raw = self._post_multipart([
                ("photo", png_a, "image/png", "card.png"),
                ("meta", meta, "application/json"),
            ])
            self.assertEqual(status, 200, raw)
            single = json.loads(raw)
            self.assertTrue(single["ok"])
            self.assertEqual(single["space"], "home")
            self.assertEqual(single["proposals"][0]["set"], "fdn")
            self.assertEqual(single["proposals"][0]["collector_number"], "227")
            self.assertIn("diagnostics", single)

            # Burst upload (primary JPEG + alternate PNG)
            seen_sizes.clear()
            status, _, raw = self._post_multipart([
                ("meta", json.dumps({"profile": "matt", "space": "home", "audit": True}), "application/json"),
                ("photo", jpeg_b, "image/jpeg", "primary.jpg"),
                ("alternate_photo", png_a, "image/png", "alternate.png"),
            ])
            self.assertEqual(status, 200, raw)
            burst = json.loads(raw)
            self.assertTrue(burst["ok"])
            self.assertIsNone(burst["proposals"][0]["owned"])
            self.assertEqual(burst["selected_frame"], "primary")
            self.assertIn(jpeg_b, seen_sizes)
            self.assertIn(png_a, seen_sizes)

            # Existing application/json contract remains 100% intact.
            json_body = json.dumps({
                "profile": "matt",
                "space": "home",
                "photo": base64.b64encode(png_a).decode("ascii"),
            }).encode("utf-8")
            code, _, json_raw = self.request(
                "POST",
                "/api/collection/scan",
                body=json_body,
                headers={**WRITE, "Origin": f"http://127.0.0.1:{self.port}", "X-Deck-Lab-Viewer": "matt"},
                script=False,
            )
            self.assertEqual(code, 200, json_raw)
            self.assertEqual(json.loads(json_raw)["proposals"][0]["set"], "fdn")

    def test_multipart_recording_stages_raw_frames(self):
        png_a = _minimal_png(32, 32, (10, 20, 30))
        png_b = _minimal_png(32, 32, (40, 50, 60))
        rec_meta = {
            "profile": "matt",
            "space": "home",
            "audit": True,
            "recording": {"id": "a" * 32, "capture": 1},
        }
        with (
            mock.patch.object(collection_scan, "OCR", return_value=["Llanowar Elves", "C 0227", "FDN • EN"]),
            mock.patch.object(scan_printing_footer, "evidence", return_value={}),
            mock.patch.object(scan_printing_review, "available", return_value=False),
            mock.patch.object(scan_visual, "identify", return_value=None),
            mock.patch.object(scan_vlm, "enabled", return_value=False),
            mock.patch.object(scan_diagnostics, "stage", return_value=True) as stage_mock,
        ):
            status, _, raw = self._post_multipart([
                ("meta", json.dumps(rec_meta), "application/json"),
                ("photo", png_a, "image/png", "p.png"),
                ("alternate_photo", png_b, "image/png", "a.png"),
            ])
        self.assertEqual(status, 200, raw)
        payload = json.loads(raw)
        self.assertTrue(payload["recording_saved"])
        stage_mock.assert_called_once_with("matt", "a" * 32, 1, (png_a, "png"), (png_b, "png"))

    def test_security_guards_and_auth_run_before_image_decoding(self):
        # Missing X-Deck-Lab, foreign Origin, cross-site Sec-Fetch-Site -> 403 before reading body.
        png = _minimal_png()
        body, ctype = _build_multipart([
            ("meta", json.dumps({"profile": "matt"}), "application/json"),
            ("photo", png, "image/png", "p.png"),
        ])
        for bad_headers, expected in (
            ({"Content-Type": ctype, "Origin": f"http://127.0.0.1:{self.port}"}, 403),
            ({"Content-Type": ctype, "X-Deck-Lab": "1", "Origin": "http://evil.example"}, 403),
            ({"Content-Type": ctype, "X-Deck-Lab": "1", "Sec-Fetch-Site": "cross-site"}, 403),
            ({"Content-Type": "text/plain", "X-Deck-Lab": "1", "Origin": f"http://127.0.0.1:{self.port}"}, 415),
        ):
            code, _, _ = self.request("POST", "/api/collection/scan", body=body, headers=bad_headers, script=False)
            self.assertEqual(code, expected, bad_headers)

        # Multipart is refused with 415 on every other POST route.
        code, _, _ = self.request(
            "POST",
            "/api/collection/scan-warm",
            body=body,
            headers={"Content-Type": ctype, "X-Deck-Lab": "1", "Origin": f"http://127.0.0.1:{self.port}"},
            script=False,
        )
        self.assertEqual(code, 415)

        # Auth check MUST run before sniffing/decoding photo bytes: unauthorized user sending garbage photo gets 403, not 400!
        listed = [
            {"id": "matt", "name": "Matt", "plays_as": "user", "role": "admin", "space": "home"},
            {"id": "user1", "name": "User1", "plays_as": "wife", "role": "member", "space": "home"},
            {"id": "user2", "name": "User2", "plays_as": None, "role": "member", "space": "user2"},
        ]
        with (
            mock.patch.object(api.settings, "_config_profiles", lambda emails=False: listed),
            mock.patch.object(collection_scan, "_photo_bytes", side_effect=AssertionError("decoded before auth")),
        ):
            status, _, _ = self._post_multipart(
                [
                    ("meta", json.dumps({"profile": "user1", "space": "user2"}), "application/json"),
                    ("photo", b"not-a-valid-image-at-all", "application/octet-stream"),
                ],
                viewer="user1",
            )
            self.assertEqual(status, 403)
            # Home listener refuses outside profile (user2) with 403 before decoding.
            status, _, raw = self._post_multipart(
                [
                    ("meta", json.dumps({"profile": "user2", "space": "user2"}), "application/json"),
                    ("photo", b"not-a-valid-image-at-all", "application/octet-stream"),
                ],
                viewer=None,
            )
            self.assertEqual(status, 403)
            self.assertIn("Sign in", json.loads(raw)["error"])

    def test_multipart_validation_errors_and_limits(self):
        png = _minimal_png()
        valid_meta = json.dumps({"profile": "matt", "space": "home"})

        # Unknown part -> 400
        status, _, _ = self._post_multipart([
            ("meta", valid_meta),
            ("photo", png),
            ("extra", b"123"),
        ])
        self.assertEqual(status, 400)

        # Duplicate part -> 400
        status, _, _ = self._post_multipart([
            ("meta", valid_meta),
            ("photo", png),
            ("photo", png),
        ])
        self.assertEqual(status, 400)

        # Missing photo part -> 400
        status, _, _ = self._post_multipart([("meta", valid_meta)])
        self.assertEqual(status, 400)

        # Missing meta part -> 400
        status, _, _ = self._post_multipart([("photo", png)])
        self.assertEqual(status, 400)

        # photo key forbidden inside meta -> 400
        status, _, _ = self._post_multipart([
            ("meta", json.dumps({"profile": "matt", "photo": "abc"})),
            ("photo", png),
        ])
        self.assertEqual(status, 400)

        # footer + alternate_photo -> 400
        status, _, _ = self._post_multipart([
            ("meta", json.dumps({"profile": "matt", "audit": True, "footer": {"name": "Llanowar Elves"}})),
            ("photo", png),
            ("alternate_photo", png),
        ])
        self.assertEqual(status, 400)

        # Invalid image bytes after auth passes -> 400
        status, _, _ = self._post_multipart([
            ("meta", valid_meta),
            ("photo", b"not-a-png-or-jpeg"),
        ])
        self.assertEqual(status, 400)

        # Oversized photo (> MAX_PHOTO) -> 413
        oversized = b"\x89PNG\r\n\x1a\n" + b"\x00" * collection_scan.MAX_PHOTO
        status, _, _ = self._post_multipart([
            ("meta", valid_meta),
            ("photo", oversized),
        ])
        self.assertEqual(status, 413)

        # Missing boundary parameter -> 400
        code, _, _ = self.request(
            "POST",
            "/api/collection/scan",
            body=b"--abc\r\n",
            headers={
                "Content-Type": "multipart/form-data",
                "X-Deck-Lab": "1",
                "Origin": f"http://127.0.0.1:{self.port}",
                "X-Deck-Lab-Viewer": "matt",
            },
            script=False,
        )
        self.assertEqual(code, 400)

        # Truncated multipart body (no closing boundary) -> 400
        truncated, ctype = _build_multipart([("meta", valid_meta), ("photo", png)])
        code, _, _ = self.request(
            "POST",
            "/api/collection/scan",
            body=truncated[:-12],
            headers={
                "Content-Type": ctype,
                "X-Deck-Lab": "1",
                "Origin": f"http://127.0.0.1:{self.port}",
                "X-Deck-Lab-Viewer": "matt",
            },
            script=False,
        )
        self.assertEqual(code, 400)


class ScanMultipartTunnelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box = Sandbox().start()
        (cls.box.web / "index.html").parent.mkdir(parents=True, exist_ok=True)
        (cls.box.web / "index.html").write_text("<!doctype html><title>Deck Lab</title>", encoding="utf-8")
        cls.log_patch = mock.patch.object(server_http, "log", lambda text: None)
        cls.log_patch.start()
        verifier = access.Verifier(TEAM, AUD, fetch=Fetcher(), clock=lambda: 1_800_000_000, profiles=lambda: _PROFILES)
        cls.remote = server_http.make_server(
            "127.0.0.1", 0, web_dir=cls.box.web, access=verifier, tunnel_hosts=("decklab.example.com",)
        )
        cls.thread = threading.Thread(target=cls.remote.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.remote.shutdown()
        cls.remote.server_close()
        cls.thread.join(5)
        cls.log_patch.stop()
        cls.box.stop()

    def _remote_post(self, body, content_type, *, email):
        conn = http.client.HTTPConnection("127.0.0.1", self.remote.server_address[1], timeout=10)
        try:
            headers = {
                "Host": "decklab.example.com",
                "Cf-Access-Jwt-Assertion": token(claims(email=email)),
                "Content-Type": content_type,
                "X-Deck-Lab": "1",
                "Content-Length": str(len(body)),
            }
            conn.putrequest("POST", "/api/collection/scan", skip_host=True, skip_accept_encoding=True)
            for key, value in headers.items():
                conn.putheader(key, value)
            conn.endheaders(body)
            resp = conn.getresponse()
            return resp.status, resp.headers, resp.read()
        finally:
            conn.close()

    def test_tunnel_overwrites_meta_profile_with_authenticated_login(self):
        png = _minimal_png()
        path = self.box.root / "config.json"
        saved = path.read_bytes()
        self.addCleanup(path.write_bytes, saved)
        path.write_text(json.dumps({"profiles": _PROFILES}), encoding="utf-8")

        # User2 signs in via Cloudflare Access but claims profile="matt", space="home" in meta ->
        # tunnel MUST overwrite profile with "user2" and refuse space="home" with 403 before decoding!
        body, ctype = _build_multipart([
            ("meta", json.dumps({"profile": "matt", "space": "home"})),
            ("photo", b"garbage-bytes-never-decoded"),
        ])
        with mock.patch.object(collection_scan, "_photo_bytes", side_effect=AssertionError("decoded before auth")):
            status, _, _ = self._remote_post(body, ctype, email="user2@example.com")
        self.assertEqual(status, 403)

        # User2 scanning into their own space works even if meta named someone else (profile overwritten to user2).
        body_own, ctype_own = _build_multipart([
            ("meta", json.dumps({"profile": "matt", "space": "user2"})),
            ("photo", png),
        ])
        with (
            mock.patch.object(collection_scan, "OCR", return_value=["Llanowar Elves", "C 0227", "FDN • EN"]),
            mock.patch.object(scan_printing_footer, "evidence", return_value={}),
            mock.patch.object(scan_printing_review, "available", return_value=False),
            mock.patch.object(scan_visual, "identify", return_value=None),
            mock.patch.object(scan_vlm, "enabled", return_value=False),
        ):
            status, _, raw = self._remote_post(body_own, ctype_own, email="user2@example.com")
        self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(raw)["space"], "user2")


class DirectMultipartParserTests(ServerTestCase):
    def test_quoted_boundary_and_oversized_meta_handled_cleanly(self):
        png = _minimal_png()
        body, _ = _build_multipart(
            [("meta", json.dumps({"profile": "matt"})), ("photo", png)],
            boundary="Quoted-Bound.123",
        )
        parts = collection_scan._parse_multipart(body, 'multipart/form-data; boundary="Quoted-Bound.123"')
        self.assertEqual(parts["photo"], png)

        big_meta = b'{"profile":"matt","pad":"' + b"x" * collection_scan.MAX_WARM_BODY + b'"}'
        body_big, ctype_big = _build_multipart([("meta", big_meta), ("photo", png)])
        with access.using("matt"), access.viewing("matt"), access.answering(True):
            with self.assertRaises(collection_scan.ApiError) as err:
                collection_scan.scan_photo_multipart(body_big, ctype_big)
        self.assertEqual(err.exception.status, 413)

    def test_dispatch_handles_handlers_without_headers_or_mock_headers(self):
        from types import SimpleNamespace
        from decklab.lib import feature_routes

        sent = []
        plain = SimpleNamespace(
            _allow=lambda *m: None,
            _no_query=lambda q: None,
            _write_body=lambda lim: b'{"profile":"matt"}',
            _send_json=lambda code, body: sent.append((code, body)),
        )
        with mock.patch.object(collection_scan, "scan_photo", return_value={"ok": True}):
            self.assertTrue(feature_routes.dispatch(plain, ["collection", "scan"], ""))
        self.assertEqual(sent, [(200, {"ok": True})])

        mocked = mock.Mock()
        mocked._write_body.return_value = b'{"profile":"matt"}'
        with mock.patch.object(collection_scan, "scan_photo", return_value={"ok": True}):
            self.assertTrue(feature_routes.dispatch(mocked, ["collection", "scan"], ""))
        mocked._send_json.assert_called_once_with(200, {"ok": True})
