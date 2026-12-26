"""Regression tests for Wave 7 scripts/batch_receiver.py security, framing, and portability fixes."""
from __future__ import annotations

import http.client
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from scripts import batch_receiver

ROOT = Path(__file__).resolve().parents[3]


def _make_zip(entries: dict[str, bytes], *, symlink_name: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for name in entries:
            info = zipfile.ZipInfo("placeholder")
            info.filename = name
            zf.writestr(info, entries[name])
        if symlink_name:
            info = zipfile.ZipInfo(symlink_name)
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, b"/etc/passwd")
    return buf.getvalue()


class TestBatchReceiverWave7(unittest.TestCase):
    def test_parse_allow_origins_empty_returns_empty_tuple(self):
        self.assertEqual(batch_receiver.parse_allow_origins(None), ("*",))
        self.assertEqual(batch_receiver.parse_allow_origins(""), ())
        self.assertEqual(batch_receiver.parse_allow_origins([""]), ())
        self.assertEqual(batch_receiver.parse_allow_origins(["   ,  "]), ())

    def test_blank_token_file_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            tok = Path(tmp) / "empty.txt"
            tok.write_text("   \n\t ", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "batch_receiver.py"), "--token-file", str(tok)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("empty", proc.stderr.lower())

    def test_windows_reserved_names_are_prefixed(self):
        self.assertEqual(batch_receiver.sanitize_zip_filename("CON.zip"), "batch-CON.zip")
        self.assertEqual(batch_receiver.sanitize_zip_filename("nul"), "batch-nul.zip")
        self.assertEqual(batch_receiver.sanitize_zip_filename("COM1.txt.zip"), "batch-COM1.txt.zip")

    def test_zip_validator_rejects_traversal_backslash_symlink_and_eoferror(self):
        for name in ("../evil.jpg", "/abs.jpg", "C:evil.jpg"):
            with self.assertRaises(ValueError):
                batch_receiver.validate_zip_bytes(_make_zip({name: b"x"}))
        # Test raw backslash entry directly (ZipInfo normalizes '\' to '/' on write/read on Windows)
        bs_info = zipfile.ZipInfo("placeholder")
        bs_info.filename = r"dir\evil.jpg"
        self.assertTrue(batch_receiver._is_unsafe_zip_member(bs_info))
        with self.assertRaises(ValueError):
            batch_receiver.validate_zip_bytes(_make_zip({"ok.jpg": b"x"}, symlink_name="link.jpg"))
        with mock.patch.object(batch_receiver, "_validate_zip_stream", side_effect=EOFError("truncated")):
            with self.assertRaisesRegex(ValueError, "Invalid ZIP archive"):
                batch_receiver.validate_zip_bytes(_make_zip({"ok.jpg": b"x"}))

    def test_post_link_unlink_oserror_does_not_fail_save_and_exclusive_fallback_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "batches"
            out_dir.mkdir()
            tmp_file = out_dir / ".upload-test.tmp"
            tmp_file.write_bytes(b"zipdata")
            with mock.patch.object(batch_receiver, "_unlink_quietly", wraps=batch_receiver._unlink_quietly):
                with mock.patch.object(Path, "unlink", side_effect=PermissionError("locked")):
                    name, target = batch_receiver._place_temp_zip_unique(out_dir, "a.zip", tmp_file)
            self.assertEqual(name, "a.zip")
            self.assertEqual(target.read_bytes(), b"zipdata")

            tmp_file2 = out_dir / ".upload-test2.tmp"
            tmp_file2.write_bytes(b"zipdata2")
            with mock.patch.object(os, "link", side_effect=OSError("unsupported")):
                name2, target2 = batch_receiver._place_temp_zip_unique(out_dir, "a.zip", tmp_file2)
            self.assertEqual(name2, "a-2.zip")
            self.assertEqual(target2.read_bytes(), b"zipdata2")

    def test_http_guards_204_cl_te_and_trickle_deadline_408(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = batch_receiver.create_server(
                Path(tmp) / "batches",
                host="127.0.0.1",
                port=0,
                allow_origins=("*",),
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_address[1]
            try:
                # 204 preflight omits Content-Length
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("OPTIONS", "/upload", headers={"Origin": "https://example.com"})
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 204)
                self.assertIsNone(resp.getheader("Content-Length"))
                conn.close()

                # DNS-rebind Host rejected when unauthenticated on loopback
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("POST", "/upload", body=b"x", headers={"Host": "evil.example.com", "Content-Type": "application/zip"})
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 403)
                conn.close()

                # Safelisted Content-Type rejected with 415
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("POST", "/upload", body=b"x", headers={"Content-Type": "text/plain"})
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 415)
                conn.close()

                # Transfer-Encoding combined with Content-Length rejected with 400
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.putrequest("POST", "/upload")
                conn.putheader("Content-Type", "application/zip")
                conn.putheader("Content-Length", "10")
                conn.putheader("Transfer-Encoding", "chunked")
                conn.endheaders()
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 400)
                conn.close()

                # Trickle upload hits short total deadline and returns HTTP 408
                with mock.patch.object(batch_receiver, "UPLOAD_TOTAL_DEADLINE_SECONDS", 0.35):
                    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
                        req = (
                            f"POST /upload HTTP/1.1\r\n"
                            f"Host: 127.0.0.1:{port}\r\n"
                            f"Content-Type: application/zip\r\n"
                            f"Content-Length: 100\r\n"
                            f"\r\n"
                        ).encode("ascii")
                        sock.sendall(req)
                        sock.sendall(b"a")
                        time.sleep(0.15)
                        sock.sendall(b"b")
                        time.sleep(0.15)
                        sock.settimeout(5)
                        reply = b""
                        while b"\r\n\r\n" not in reply:
                            chunk = sock.recv(4096)
                            if not chunk:
                                break
                            reply += chunk
                        self.assertTrue(reply.startswith(b"HTTP/1.1 408"), reply[:120])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
