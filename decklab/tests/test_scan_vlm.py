"""Unit tests for DeckLab's local loopback VLM runtime and composite builder."""
import http.server
import json
import re
import socketserver
import subprocess
import tempfile
import threading
import time
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from decklab.lib import config, scan_printing_match, scan_trace, scan_vlm

CORNERS = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]


def _make_card_png(width=400, height=560):
    from PIL import Image, ImageDraw

    buf = BytesIO()
    with Image.new("RGB", (width, height), (28, 32, 42)) as img:
        draw = ImageDraw.Draw(img)
        draw.rectangle((36, 36, width - 36, height - 36), outline=(190, 195, 205), width=4)
        draw.rectangle((48, 52, width - 48, 92), fill=(215, 220, 225))
        draw.rectangle((48, 108, width - 48, 320), fill=(70, 110, 150))
        draw.rectangle((44, height - 96, 230, height - 48), fill=(18, 18, 22))
        img.save(buf, format="PNG")
    return buf.getvalue()


class _FakeVlmServer:
    def __init__(self):
        self.health_statuses = [200]
        self.chat_status = 200
        self.chat_delay_s = 0.0
        self.chat_response = None
        self.requests = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                if self.path == "/health":
                    code = outer.health_statuses.pop(0) if len(outer.health_statuses) > 1 else outer.health_statuses[0]
                    body = json.dumps({"status": "ok" if code == 200 else "loading model"}).encode("utf-8")
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                if self.path == "/v1/chat/completions":
                    outer.requests.append(json.loads(raw.decode("utf-8")))
                    if outer.chat_delay_s > 0:
                        time.sleep(outer.chat_delay_s)
                    payload = outer.chat_response
                    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
                    try:
                        self.send_response(outer.chat_status)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    except OSError:
                        pass
                    return
                self.send_response(404)
                self.end_headers()

        class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        self._server = _Server(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


class _FakeProcess:
    def __init__(self, *, pid=42424, exit_code=None, on_stop=None, ignore_terminate=False):
        self.pid = pid
        self.returncode = exit_code
        self.stdin = None
        self.stdout = None
        self.stderr = None
        self.terminated = False
        self.killed = False
        self._on_stop = on_stop
        self._ignore_terminate = ignore_terminate

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        if not self._ignore_terminate:
            self.returncode = 0
            if self._on_stop:
                self._on_stop()

    def kill(self):
        self.killed = True
        self.returncode = -9
        if self._on_stop:
            self._on_stop()

    def wait(self, timeout=None):
        if self.returncode is None:
            raise subprocess.TimeoutExpired(cmd="llama-server", timeout=timeout or 0)
        return self.returncode


class ScanVlmTests(unittest.TestCase):
    def setUp(self):
        scan_vlm.unload()
        self.enterContext(patch.object(scan_vlm, "_warned_once", set()))

    def tearDown(self):
        scan_vlm.unload()

    def _patch_cfg(self, scan_vlm_cfg):
        return self.enterContext(patch.object(config, "load", return_value={"scan_vlm": scan_vlm_cfg}))

    def test_disabled_or_unconfigured_status_and_read_are_safe(self):
        self._patch_cfg(None)
        self.assertFalse(scan_vlm.enabled())
        self.assertFalse(scan_vlm.available())
        st = scan_vlm.status()
        self.assertFalse(st["enabled"])
        self.assertFalse(st["available"])
        self.assertFalse(st["running"])
        self.assertIsNone(scan_vlm.read_card(b"not-called"))
        scan_vlm.unload()

    def test_config_load_errors_fall_back_safely_to_disabled(self):
        for err in (config.ConfigSyntaxError(3, 12), config.InvalidConfig("bad"), OSError("unreadable")):
            with self.subTest(err=type(err).__name__), patch.object(config, "load", side_effect=err):
                self.assertFalse(scan_vlm.enabled())
                self.assertFalse(scan_vlm.available())
                st = scan_vlm.status()
                self.assertFalse(st["enabled"])
                self.assertFalse(st["available"])
                self.assertIsNone(scan_vlm.read_card(b"not-called"))

    def test_loopback_url_guard_allows_only_loopback_http(self):
        for good in (
            "http://127.0.0.1:8645",
            "http://127.0.0.1:8645/",
            "http://localhost:8080",
            "http://LOCALHOST:8080",
            "http://[::1]:8080",
            "http://127.0.0.1",
        ):
            with self.subTest(good=good):
                self.assertTrue(scan_vlm.validate_url(good).startswith("http://"))

        for bad in (
            "",
            None,
            "https://127.0.0.1:8645",
            "file:///etc/passwd",
            "http://192.168.1.50:8645",
            "http://127.0.0.2:8645",
            "http://0.0.0.0:8645",
            "http://[::]:8645",
            "http://example.com:8645",
            "http://user:pass@127.0.0.1:8645",
            "http://user@localhost:8645",
            "http://127.0.0.1@example.com:8645",
            "http://127.0.0.1:8645/v1",
            "http://127.0.0.1:8645?x=1",
            "http://127.0.0.1:8645#frag",
            "http://127.0.0.1:",
            "http://127.0.0.1:0",
            "http://127.0.0.1:70000",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scan_vlm.validate_url(bad)

    def test_remote_url_rejected_before_network_call(self):
        self._patch_cfg({"enabled": True, "url": "http://192.168.1.50:8645"})
        self.assertFalse(scan_vlm.available())
        self.assertEqual(scan_vlm.status()["error"], "non-loopback or invalid URL rejected")
        with scan_trace.capture() as trace:
            self.assertIsNone(scan_vlm.read_card(_make_card_png(), CORNERS))
        self.assertEqual(trace[0]["outcome"], "invalid-url")

    def test_low_free_vram_yields_without_spawning_llama_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "llama-server"
            model = root / "qwen3-vl.gguf"
            mmproj = root / "mmproj.gguf"
            for f in (binary, model, mmproj):
                f.write_bytes(b"stub")
            self._patch_cfg(
                {
                    "enabled": True,
                    "url": "http://127.0.0.1:59999",
                    "binary": str(binary),
                    "model": str(model),
                    "mmproj": str(mmproj),
                    "min_free_vram_mib": 4500,
                }
            )
            fake_smi = subprocess.CompletedProcess(
                args=["nvidia-smi"], returncode=0, stdout="3120\n", stderr=""
            )
            card_png = _make_card_png()
            with patch("decklab.lib.scan_vlm.subprocess.run", return_value=fake_smi) as run_mock, \
                    patch("decklab.lib.scan_vlm.subprocess.Popen") as popen_mock, \
                    scan_trace.capture() as trace:
                result = scan_vlm.read_card(card_png, CORNERS, composite=card_png)
        self.assertIsNone(result)
        run_mock.assert_called_once()
        popen_mock.assert_not_called()
        self.assertEqual(trace[0]["stage"], "vlm-escalation")
        self.assertEqual(trace[0]["outcome"], "yielded-to-vram")
        self.assertEqual(trace[0]["free_mib"], 3120)

    def test_missing_nvidia_smi_does_not_crash_or_block_managed_spawn(self):
        srv = _FakeVlmServer()
        self.addCleanup(srv.close)
        srv.chat_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "is_mtg_card": True,
                                "name": "Sol Ring",
                                "collector_number": "269",
                                "set_code": "FDN",
                                "finish_mark": "dot",
                                "language": "EN",
                                "foil_visual": "nonfoil",
                                "prerelease_date_stamp": False,
                                "legibility": "clear",
                            }
                        )
                    }
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "llama-server"
            model = root / "qwen3-vl.gguf"
            for f in (binary, model):
                f.write_bytes(b"stub")
            self._patch_cfg({"enabled": True, "url": srv.url, "binary": str(binary), "model": str(model)})
            fake_proc = _FakeProcess(pid=7760, on_stop=lambda: setattr(srv, "health_statuses", [503]))
            card_png = _make_card_png()
            with patch("decklab.lib.scan_vlm.subprocess.run", side_effect=FileNotFoundError("no nvidia-smi")), \
                    patch("decklab.lib.scan_vlm.subprocess.Popen", return_value=fake_proc):
                self.assertIsNone(scan_vlm._free_vram_mib())
                out = scan_vlm.read_card(card_png, CORNERS, composite=card_png)
                self.assertIsNotNone(out)
                self.assertEqual(out["name"], "Sol Ring")

    def test_managed_lazy_spawn_flags_health_poll_idle_unload_and_manual_unload(self):
        srv = _FakeVlmServer()
        self.addCleanup(srv.close)
        srv.health_statuses = [503, 503, 200]
        srv.chat_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "is_mtg_card": True,
                                "name": "Foundry Inspector",
                                "collector_number": "0385",
                                "set_code": "CMM",
                                "finish_mark": "dot",
                                "language": "EN",
                                "foil_visual": "nonfoil",
                                "prerelease_date_stamp": False,
                                "legibility": "clear",
                            }
                        )
                    }
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "llama-server"
            model = root / "qwen3-vl.gguf"
            mmproj = root / "mmproj.gguf"
            lib_dir = root / "cuda-libs"
            lib_dir.mkdir()
            for f in (binary, model, mmproj):
                f.write_bytes(b"stub")
            self._patch_cfg(
                {
                    "enabled": True,
                    "url": srv.url,
                    "binary": str(binary),
                    "model": str(model),
                    "mmproj": str(mmproj),
                    "lib_dir": str(lib_dir),
                    "idle_unload_s": 0.15,
                    "cold_start_timeout_s": 5.0,
                    "timeout_s": 3.0,
                }
            )
            fake_proc = _FakeProcess(pid=7771, on_stop=lambda: setattr(srv, "health_statuses", [503]))
            fake_smi = subprocess.CompletedProcess(
                args=["nvidia-smi"], returncode=0, stdout="7600\n", stderr=""
            )
            card_png = _make_card_png()
            with patch("decklab.lib.scan_vlm.subprocess.run", return_value=fake_smi), \
                    patch("decklab.lib.scan_vlm.subprocess.Popen", return_value=fake_proc) as popen_mock, \
                    patch("decklab.lib.scan_vlm.atexit.register") as atexit_mock, \
                    patch("decklab.lib.scan_vlm._atexit_registered", False), \
                    patch("decklab.lib.scan_vlm.HEALTH_POLL_INTERVAL_S", 0.02):
                out = scan_vlm.read_card(card_png, CORNERS, composite=card_png)
                self.assertIsNotNone(out)
                self.assertEqual(out["set_code"], "cmm")
                self.assertEqual(out["collector_number"], "385")
                self.assertEqual(out["language"], "en")
                atexit_mock.assert_called_once_with(scan_vlm.unload)
                popen_mock.assert_called_once()
                cmd = popen_mock.call_args.args[0]
                for flag in ("--host", "--port", "-m", "--mmproj", "-ngl", "-c", "-np", "-fa", "--reasoning", "--reasoning-budget", "--no-webui"):
                    self.assertIn(flag, cmd)
                self.assertNotIn("--image-min-tokens", cmd)
                self.assertEqual(cmd[cmd.index("-np") + 1], "1")
                self.assertEqual(cmd[cmd.index("-fa") + 1], "on")
                self.assertEqual(cmd[cmd.index("--reasoning") + 1], "off")
                self.assertEqual(cmd[cmd.index("--reasoning-budget") + 1], "0")
                env_arg = popen_mock.call_args.kwargs["env"]
                env_key = "PATH" if scan_vlm.os.name == "nt" else "LD_LIBRARY_PATH"
                self.assertIn(str(lib_dir), env_arg[env_key])
                self.assertIn(str(root), env_arg[env_key])
                self.assertTrue(scan_vlm.status()["running"])
                deadline = time.monotonic() + 2.0
                while not fake_proc.terminated and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(fake_proc.terminated)
                self.assertFalse(scan_vlm.status()["running"])

            # Spawn again and verify explicit unload() kills stubborn child on timeout.
            srv.health_statuses = [200]
            fake_proc2 = _FakeProcess(
                pid=7772,
                on_stop=lambda: setattr(srv, "health_statuses", [503]),
                ignore_terminate=True,
            )
            self._patch_cfg(
                {
                    "enabled": True,
                    "url": srv.url,
                    "binary": str(binary),
                    "model": str(model),
                    "mmproj": str(mmproj),
                    "idle_unload_s": 90,
                }
            )
            with patch("decklab.lib.scan_vlm.subprocess.run", return_value=fake_smi), \
                    patch("decklab.lib.scan_vlm.subprocess.Popen", return_value=fake_proc2):
                self.assertIsNotNone(scan_vlm.read_card(card_png, CORNERS, composite=card_png))
                self.assertEqual(scan_vlm.status()["pid"], 7772)
                scan_vlm.unload()
                self.assertTrue(fake_proc2.terminated)
                self.assertTrue(fake_proc2.killed)
                self.assertIsNone(scan_vlm.status()["pid"])
                self.assertFalse(scan_vlm.status()["running"])

    @unittest.skipUnless(scan_printing_match.available(), "optional scanner image libraries")
    def test_build_composite_single_dual_rotated_fallback_and_invalid_bytes(self):
        from PIL import Image

        pri = _make_card_png(480, 672)
        alt = _make_card_png(480, 672)
        with Image.open(BytesIO(alt)) as img:
            img.putpixel((240, 200), (255, 0, 0))
            buf = BytesIO()
            img.save(buf, format="PNG")
            alt = buf.getvalue()

        single_with_corners = scan_vlm.build_composite(pri, CORNERS)
        dual_with_corners = scan_vlm.build_composite(pri, CORNERS, alt, CORNERS)
        rotated_corners = [[0.9, 0.1], [0.9, 0.9], [0.1, 0.9], [0.1, 0.1]]
        rotated = scan_vlm.build_composite(pri, rotated_corners)
        single_fallback = scan_vlm.build_composite(pri, None)
        dual_fallback = scan_vlm.build_composite(pri, None, alt, None)

        for blob in (single_with_corners, dual_with_corners, rotated, single_fallback, dual_fallback):
            self.assertIsInstance(blob, bytes)
            self.assertTrue(blob.startswith(b"\xff\xd8\xff"))
            with Image.open(BytesIO(blob)) as out:
                self.assertEqual(out.format, "JPEG")
                self.assertEqual(out.size, scan_vlm.COMPOSITE_SIZE)

        self.assertNotEqual(single_with_corners, dual_with_corners)
        self.assertNotEqual(single_with_corners, single_fallback)
        self.assertIsNone(scan_vlm.build_composite(b"not an image"))
        self.assertIsNone(scan_vlm.build_composite(b""))

    def test_read_card_traces_composite_failed_without_spawning(self):
        self._patch_cfg({"enabled": True, "url": "http://127.0.0.1:8645"})
        with patch("decklab.lib.scan_vlm.build_composite", return_value=None) as comp_mock, \
                patch("decklab.lib.scan_vlm.subprocess.run") as run_mock, \
                patch("decklab.lib.scan_vlm.subprocess.Popen") as popen_mock, \
                scan_trace.capture() as trace:
            self.assertIsNone(scan_vlm.read_card(b"photo", CORNERS))
        comp_mock.assert_called_once_with(b"photo", CORNERS, None, None)
        run_mock.assert_not_called()
        popen_mock.assert_not_called()
        self.assertEqual(trace[0]["stage"], "vlm-escalation")
        self.assertEqual(trace[0]["outcome"], "composite-failed")

    def test_schema_order_pattern_and_prompt_prefix_order(self):
        keys = list(scan_vlm.JSON_SCHEMA["properties"])
        self.assertLess(keys.index("num"), keys.index("set"))
        self.assertNotIn("copyright_year", keys)
        self.assertNotIn("foil_visual", keys)
        self.assertEqual(
            scan_vlm.JSON_SCHEMA["properties"]["num"]["pattern"],
            r"^(|[A-Za-z0-9/-]{1,12})$",
        )
        self.assertEqual(
            scan_vlm.JSON_SCHEMA["properties"]["lg"]["pattern"],
            r"^(|[A-Z]{2,3})$",
        )
        pattern = re.compile(scan_vlm.SET_CODE_PATTERN)
        for valid in (
            "", "CMM", "FDN", "DOM", "DSC", "SPM", "PLST", "PSPM", "MH2", "10E", "40K", "MB1",
            "C13", "C14", "C15", "C16", "C17", "C18", "C19", "C20", "C21",
            "M10", "M11", "M12", "M13", "M14", "M15", "M19", "M20", "M21",
        ):
            self.assertRegex(valid, pattern)
        for invalid in ("M06", "R02", "U06", "C03", "R06", "U12", "M00", "C00", "R0253", "U0672", "C0385", "A123"):
            self.assertNotRegex(invalid, pattern)

        srv = _FakeVlmServer()
        self.addCleanup(srv.close)
        self._patch_cfg({"enabled": True, "url": srv.url})
        srv.chat_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "mtg": True,
                                "n": "Traxos, Scourge of Kroog",
                                "num": "234/269",
                                "set": "DOM",
                                "mk": "dot",
                                "lg": "EN",
                                "pre": False,
                                "leg": "clear",
                            }
                        )
                    }
                }
            ]
        }
        card_png = _make_card_png()
        res = scan_vlm.read_card(card_png, CORNERS, composite=card_png)
        self.assertEqual(res["collector_number"], "234")
        self.assertEqual(res["set_code"], "dom")
        self.assertEqual(res["foil_visual"], "unclear")
        self.assertEqual(srv.requests[0]["max_tokens"], 180)
        messages = srv.requests[0]["messages"]
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["role"], "user")
        content_parts = messages[0]["content"]
        self.assertEqual([part["type"] for part in content_parts], ["text", "image_url"])

        for raw_num, expected_num in (
            ("234/269 R", "234"),
            ("234/269R", "234"),
            ("R 0253", "253"),
            ("C 0385", "385"),
            ("0227 C", "227"),
            ("U 0042A/300", "42a"),
            ("ELD-10", "ELD-10"),
        ):
            with self.subTest(raw_num=raw_num):
                self.assertEqual(scan_vlm._normalize_collector_number(raw_num), expected_num)

    def test_read_card_parses_valid_fenced_malformed_timeouts_500_and_non_card(self):
        srv = _FakeVlmServer()
        self.addCleanup(srv.close)
        self._patch_cfg({"enabled": True, "url": srv.url, "timeout_s": 0.25})
        card_png = _make_card_png()

        # 1. Valid structured JSON
        srv.chat_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "is_mtg_card": True,
                                "name": "Traxos, Scourge of Kroog",
                                "collector_number": "234",
                                "set_code": "dom",
                                "finish_mark": "dot",
                                "language": "en",
                                "foil_visual": "nonfoil",
                                "prerelease_date_stamp": False,
                                "legibility": "clear",
                            }
                        )
                    }
                }
            ]
        }
        res = scan_vlm.read_card(card_png, CORNERS, composite=card_png)
        self.assertEqual(res["name"], "Traxos, Scourge of Kroog")
        self.assertEqual(res["set_code"], "dom")
        self.assertEqual(res["collector_number"], "234")
        self.assertEqual(res["finish_mark"], "dot")
        self.assertFalse(res["prerelease_date_stamp"])
        self.assertIsNone(res["copyright_year"])

        # 2. Markdown-fenced JSON
        inner = {
            "is_mtg_card": True,
            "name": "Steel Hellkite",
            "collector_number": "0681",
            "set_code": "FDN",
            "finish_mark": "star",
            "language": "JP",
            "foil_visual": "foil",
            "prerelease_date_stamp": False,
            "legibility": "partial",
        }
        srv.chat_response = {"choices": [{"message": {"content": f"```json\n{json.dumps(inner)}\n```"}}]}
        fenced = scan_vlm.read_card(card_png, CORNERS, composite=card_png)
        self.assertEqual(fenced["name"], "Steel Hellkite")
        self.assertEqual(fenced["set_code"], "fdn")
        self.assertEqual(fenced["collector_number"], "681")
        self.assertEqual(fenced["language"], "ja")
        self.assertEqual(fenced["finish_mark"], "star")

        # 3. is_mtg_card = False (e.g. floor photo)
        srv.chat_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "is_mtg_card": False,
                                "name": "",
                                "collector_number": "",
                                "set_code": "",
                                "finish_mark": "none",
                                "language": "",
                                "foil_visual": "nonfoil",
                                "prerelease_date_stamp": False,
                                "legibility": "unreadable",
                            }
                        )
                    }
                }
            ]
        }
        non_card = scan_vlm.read_card(card_png, CORNERS, composite=card_png)
        self.assertIsNotNone(non_card)
        self.assertFalse(non_card["is_mtg_card"])
        self.assertIsNone(non_card["name"])
        self.assertIsNone(non_card["set_code"])

        # Minimal non-card payload also rejects cleanly.
        srv.chat_response = {"choices": [{"message": {"content": json.dumps({"is_mtg_card": False})}}]}
        minimal_non_card = scan_vlm.read_card(card_png, CORNERS, composite=card_png)
        self.assertIsNotNone(minimal_non_card)
        self.assertFalse(minimal_non_card["is_mtg_card"])

        # 4. Malformed JSON & schema violations
        for bad_content in ("not json {", json.dumps({"is_mtg_card": "false"}), json.dumps({"is_mtg_card": True})):
            srv.chat_response = {"choices": [{"message": {"content": bad_content}}]}
            self.assertIsNone(scan_vlm.read_card(card_png, CORNERS, composite=card_png))

        # 5. HTTP 500
        srv.chat_status = 500
        srv.chat_response = {"error": "boom"}
        self.assertIsNone(scan_vlm.read_card(card_png, CORNERS, composite=card_png))

        # 6. HTTP timeout
        srv.chat_status = 200
        srv.chat_delay_s = 0.6
        self.assertIsNone(scan_vlm.read_card(card_png, CORNERS, composite=card_png))

    def test_cold_start_timeout_and_early_exit_clean_up_child(self):
        srv = _FakeVlmServer()
        self.addCleanup(srv.close)
        srv.health_statuses = [503]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "llama-server"
            model = root / "qwen3-vl.gguf"
            binary.write_bytes(b"stub")
            model.write_bytes(b"stub")
            self._patch_cfg(
                {
                    "enabled": True,
                    "url": srv.url,
                    "binary": str(binary),
                    "model": str(model),
                    "cold_start_timeout_s": 0.08,
                }
            )
            fake_smi = subprocess.CompletedProcess(
                args=["nvidia-smi"], returncode=0, stdout="7600\n", stderr=""
            )
            card_png = _make_card_png()
            # Timeout waiting for /health -> terminates child and traces cold-start-timeout.
            proc_timeout = _FakeProcess(pid=8801)
            with patch("decklab.lib.scan_vlm.subprocess.run", return_value=fake_smi), \
                    patch("decklab.lib.scan_vlm.subprocess.Popen", return_value=proc_timeout), \
                    patch("decklab.lib.scan_vlm.HEALTH_POLL_INTERVAL_S", 0.02), \
                    scan_trace.capture() as trace_timeout:
                self.assertIsNone(scan_vlm.read_card(card_png, CORNERS, composite=card_png))
            self.assertTrue(proc_timeout.terminated)
            self.assertEqual(trace_timeout[0]["outcome"], "cold-start-timeout")

            # Child exits immediately during startup -> cleans up and traces server-exited.
            proc_exited = _FakeProcess(pid=8802, exit_code=1)
            with patch("decklab.lib.scan_vlm.subprocess.run", return_value=fake_smi), \
                    patch("decklab.lib.scan_vlm.subprocess.Popen", return_value=proc_exited), \
                    scan_trace.capture() as trace_exit:
                self.assertIsNone(scan_vlm.read_card(card_png, CORNERS, composite=card_png))
            self.assertEqual(trace_exit[0]["outcome"], "server-exited")
            self.assertIsNone(scan_vlm.status()["pid"])

    def test_health_poll_interval_is_50ms(self):
        self.assertEqual(scan_vlm.HEALTH_POLL_INTERVAL_S, 0.05)

    @unittest.skipUnless(scan_printing_match.available(), "optional scanner image libraries")
    def test_decode_bgr_uses_cv2_imdecode_and_falls_back_to_pil(self):
        import cv2
        from PIL import Image

        card_png = _make_card_png(120, 168)
        decoded = scan_vlm._decode_bgr(card_png)
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[2].shape[:2], (168, 120))

        # Non-JPEG/PNG bytes and oversized PNG/JPEG headers are rejected before cv2.imdecode.
        buf_bmp = BytesIO()
        with Image.new("RGB", (64, 64), (10, 20, 30)) as img:
            img.save(buf_bmp, format="BMP")
        self.assertIsNone(scan_vlm._decode_bgr(buf_bmp.getvalue()))
        huge_png_hdr = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (5000).to_bytes(4, "big") + (5000).to_bytes(4, "big")
        huge_jpg_hdr = b"\xff\xd8\xff\xc0\x00\x0b\x08" + (5000).to_bytes(2, "big") + (5000).to_bytes(2, "big")
        with patch.object(cv2, "imdecode") as imdec_skip:
            self.assertIsNone(scan_vlm._decode_bgr(huge_png_hdr))
            self.assertIsNone(scan_vlm._decode_bgr(huge_jpg_hdr))
        imdec_skip.assert_not_called()

        # EXIF Orientation=6 JPEG keeps raw unrotated (height, width) matching PIL/scan_visual.
        exif_buf = BytesIO()
        with Image.new("RGB", (120, 80), (40, 80, 120)) as img:
            exif = img.getexif()
            exif[0x0112] = 6
            img.save(exif_buf, format="JPEG", exif=exif.tobytes())
        exif_decoded = scan_vlm._decode_bgr(exif_buf.getvalue())
        self.assertIsNotNone(exif_decoded)
        self.assertEqual(exif_decoded[2].shape[:2], (80, 120))

        # When cv2.imdecode returns None or raises cv2.error, PIL fallback still decodes cleanly.
        with patch.object(cv2, "imdecode", return_value=None) as imdec:
            fallback_none = scan_vlm._decode_bgr(card_png)
        imdec.assert_called_once()
        self.assertIsNotNone(fallback_none)
        self.assertEqual(fallback_none[2].shape[:2], (168, 120))

        with patch.object(cv2, "imdecode", side_effect=cv2.error("boom")):
            fallback_err = scan_vlm._decode_bgr(card_png)
        self.assertIsNotNone(fallback_err)
        self.assertEqual(fallback_err[2].shape[:2], (168, 120))

    @unittest.skipUnless(scan_printing_match.available(), "optional scanner image libraries")
    def test_build_composite_promotes_sharper_footer_and_omits_blurry_footer_2(self):
        from PIL import Image, ImageDraw

        def card_with_footer(*, crisp, phase=0):
            width, height = 480, 672
            buf = BytesIO()
            with Image.new("RGB", (width, height), (28, 32, 42)) as img:
                draw = ImageDraw.Draw(img)
                draw.rectangle((48, 67, width - 48, height - 67), outline=(180, 180, 180), width=3)
                if crisp:
                    for x in range(56 + phase, 145, 4):
                        for y in range(562, 598, 4):
                            color = (245, 245, 245) if ((x + y) // 4) % 2 == 0 else (15, 15, 15)
                            draw.rectangle((x, y, x + 2, y + 2), fill=color)
                img.save(buf, format="PNG")
            return buf.getvalue()

        blurry = card_with_footer(crisp=False)
        crisp_a = card_with_footer(crisp=True, phase=0)
        crisp_b = card_with_footer(crisp=True, phase=2)

        # Primary blurry + alternate crisp -> sharp footer promoted to footer_1_num/set, blurry footer_2 omitted.
        comp_omit = scan_vlm.build_composite(blurry, CORNERS, crisp_a, CORNERS)
        _, _, bgr_omit = scan_vlm._decode_bgr(comp_omit)
        for key in ("footer_1_num", "footer_1_set"):
            x0, y0, x1, y1 = scan_vlm.PANEL_RECTS[key][0]
            self.assertGreater(float(bgr_omit[y0:y1, x0:x1].std()), 30.0)
        for key in ("footer_2_num", "footer_2_set"):
            x0, y0, x1, y1 = scan_vlm.PANEL_RECTS[key][0]
            self.assertLess(float(bgr_omit[y0:y1, x0:x1].std()), 3.0)

        # Two crisp footers -> both footer_1 and footer_2 num/set sub-panels populated.
        comp_both = scan_vlm.build_composite(crisp_a, CORNERS, crisp_b, CORNERS)
        _, _, bgr_both = scan_vlm._decode_bgr(comp_both)
        for key in ("footer_1_num", "footer_1_set", "footer_2_num", "footer_2_set"):
            x0, y0, x1, y1 = scan_vlm.PANEL_RECTS[key][0]
            self.assertGreater(float(bgr_both[y0:y1, x0:x1].std()), 30.0)

    def test_warm_is_idempotent_and_respects_enabled_url_vram_and_idle_unload(self):
        # Disabled -> False without spawning.
        self._patch_cfg({"enabled": False})
        with patch("decklab.lib.scan_vlm.subprocess.Popen") as popen:
            self.assertFalse(scan_vlm.warm())
        popen.assert_not_called()

        # Non-loopback URL -> False without raising.
        self._patch_cfg({"enabled": True, "url": "http://example.com:8645"})
        self.assertFalse(scan_vlm.warm())

        # Unexpected exception inside settings() -> safe False without raising.
        with patch("decklab.lib.scan_vlm.settings", side_effect=RuntimeError("boom")):
            self.assertFalse(scan_vlm.warm())

        srv = _FakeVlmServer()
        self.addCleanup(srv.close)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "llama-server"
            model = root / "qwen3-vl.gguf"
            binary.write_bytes(b"stub")
            model.write_bytes(b"stub")
            self._patch_cfg(
                {
                    "enabled": True,
                    "url": srv.url,
                    "binary": str(binary),
                    "model": str(model),
                    "min_free_vram_mib": 4500,
                    "idle_unload_s": 0.15,
                }
            )
            # Low VRAM -> yields cleanly and returns False.
            low_smi = subprocess.CompletedProcess(args=["nvidia-smi"], returncode=0, stdout="1200\n", stderr="")
            with patch("decklab.lib.scan_vlm.subprocess.run", return_value=low_smi), \
                    patch("decklab.lib.scan_vlm.subprocess.Popen") as popen:
                self.assertFalse(scan_vlm.warm())
            popen.assert_not_called()

            # Sufficient VRAM -> spawns once, prefills LCP prefix once, second warm() is idempotent, idle timer unloads.
            ok_smi = subprocess.CompletedProcess(args=["nvidia-smi"], returncode=0, stdout="7600\n", stderr="")
            proc = _FakeProcess(pid=7711)
            with patch("decklab.lib.scan_vlm.subprocess.run", return_value=ok_smi), \
                    patch("decklab.lib.scan_vlm.subprocess.Popen", return_value=proc) as popen:
                self.assertTrue(scan_vlm.warm())
                self.assertTrue(scan_vlm.warm())
            popen.assert_called_once()
            self.assertEqual(len(srv.requests), 1)
            self.assertEqual(srv.requests[0]["max_tokens"], 1)
            self.assertEqual(srv.requests[0]["messages"][0]["content"][0]["text"], scan_vlm.USER_PROMPT)
            self.assertEqual(scan_vlm.status()["pid"], 7711)
            deadline = time.monotonic() + 2.0
            while not proc.terminated and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(proc.terminated)


if __name__ == "__main__":
    unittest.main()
