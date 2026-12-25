"""Regression tests for Deck Lab Simulator HTTP security, settings validation, lifecycle, and DFC ownership."""
from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from decklab.companion.addons import AddonsManager
from decklab.companion.api import CompanionApi, parse_multipart_upload
from decklab.companion.forge_runner import ForgeRunner
from decklab.companion.server import CompanionServer
from decklab.companion.storage import CompanionStorage
from decklab.lib import cards, decks


class SimulatorHttpSecurityTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="decklab-sec-")
        self.data_dir = Path(self._tmp.name)
        self.server = CompanionServer(data_dir=self.data_dir, port=0)
        self.server.start()
        self.port = self.server.port

    def tearDown(self):
        self.server.stop()
        self._tmp.cleanup()

    def _raw_request(self, method: str, path: str, headers: dict[str, str], body: bytes = b""):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for k, v in headers.items():
                conn.putheader(k, v)
            if body:
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders(body)
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read()
        finally:
            conn.close()

    def test_host_header_rejects_dns_rebinding(self):
        status, _, _ = self._raw_request("GET", "/api/status", {"Host": f"evil.example.com:{self.port}"})
        self.assertEqual(status, 403)

    def test_cross_site_origin_and_sec_fetch_site_rejected(self):
        status, _, _ = self._raw_request(
            "GET",
            "/api/status",
            {"Host": f"127.0.0.1:{self.port}", "Origin": "https://evil.example.com"},
        )
        self.assertEqual(status, 403)

        status, _, _ = self._raw_request(
            "GET",
            "/api/status",
            {"Host": f"127.0.0.1:{self.port}", "Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(status, 403)

    def test_safelisted_content_type_rejected_on_mutating_api(self):
        payload = json.dumps({"title": "Test", "format": "casual", "deck_text": "1 Sol Ring"}).encode("utf-8")
        status, hdrs, _ = self._raw_request(
            "POST",
            "/api/decks",
            {
                "Host": f"127.0.0.1:{self.port}",
                "Origin": f"http://127.0.0.1:{self.port}",
                "Content-Type": "text/plain",
            },
            payload,
        )
        self.assertEqual(status, 415)
        self.assertEqual(hdrs.get("Connection", "").lower(), "close")

    def test_security_headers_and_no_store_on_api(self):
        status, hdrs, raw = self._raw_request("GET", "/api/status", {"Host": f"127.0.0.1:{self.port}"})
        self.assertEqual(status, 200)
        lower = {k.lower(): v for k, v in hdrs.items()}
        self.assertEqual(lower.get("cache-control"), "no-store")
        self.assertEqual(lower.get("x-frame-options"), "DENY")
        self.assertTrue(json.loads(raw)["ok"])

        status, html_hdrs, _ = self._raw_request("GET", "/", {"Host": f"127.0.0.1:{self.port}"})
        self.assertEqual(status, 200)
        csp = {k.lower(): v for k, v in html_hdrs.items()}.get("content-security-policy", "")
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("'unsafe-inline'", csp.split("script-src", 1)[1].split(";", 1)[0])

    def test_stop_cancels_active_forge_runs(self):
        called = []
        with mock.patch.object(self.server.forge, "stop_all", side_effect=lambda timeout=5.0: called.append(timeout)):
            self.server.stop()
        self.assertEqual(called, [5.0])


class SimulatorStorageAndApiLifecycleTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="decklab-life-")
        self.data_dir = Path(self._tmp.name)
        self.storage = CompanionStorage(self.data_dir)
        self.addons = AddonsManager(self.storage)
        self.forge = ForgeRunner(self.storage, self.addons)
        self.api = CompanionApi(self.storage, self.addons, self.forge)

    def tearDown(self):
        self.forge.stop_all(timeout=1.0)
        import gc
        gc.collect()
        for _ in range(5):
            try:
                self._tmp.cleanup()
                break
            except PermissionError:
                import time
                time.sleep(0.05)

    def test_local_path_settings_reject_unc_traversal_and_non_java(self):
        for bad in (r"\\server.example.com\share\forge", "//server.example.com/share/forge", "../forge", "forge\nbin"):
            with self.assertRaises(ValueError):
                self.storage.update_settings({"forge_dir": bad})
        for bad_java in (r"C:\Windows\System32\cmd.exe", r"\\host\bin\java.exe", "python.exe"):
            with self.assertRaises(ValueError):
                self.storage.update_settings({"forge_java": bad_java})
        self.storage.update_settings({"forge_java": r"C:\Tools\jdk\bin\java.exe"})
        self.assertEqual(self.storage.get_setting("forge_java"), r"C:\Tools\jdk\bin\java.exe")

    def test_startup_recovers_stale_running_forge_runs(self):
        deck = self.storage.create_deck("Deck A", "commander", "Commander\n1 Ghalta, Primal Hunger\n")
        run = self.storage.create_forge_run(deck["id"], "gauntlet", {"preset": "quick"})
        self.storage.update_forge_run(run["id"], status="running")

        restarted = CompanionStorage(self.data_dir)
        recovered = restarted.get_forge_run(run["id"])
        self.assertEqual(recovered["status"], "stopped")

    def test_patch_deck_validation_and_delete_cleans_forge_runs(self):
        deck = self.storage.create_deck("Deck B", "casual", "4 Lightning Bolt\n56 Mountain\n")
        status, _, body = self.api.handle(
            "PATCH",
            f"/api/decks/{deck['id']}",
            {},
            json.dumps({"format": "not_a_format"}).encode("utf-8"),
            "application/json",
        )
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(body)["ok"])

        status, _, body = self.api.handle(
            "PATCH",
            f"/api/decks/{deck['id']}",
            {},
            json.dumps({"deck_text": "   \n"}).encode("utf-8"),
            "application/json",
        )
        self.assertEqual(status, 400)

        run = self.storage.create_forge_run(deck["id"], "gauntlet", {"preset": "quick"})
        with mock.patch.object(self.forge, "stop_runs_for_deck") as stop_mock:
            status, _, _ = self.api.handle("DELETE", f"/api/decks/{deck['id']}", {})
        self.assertEqual(status, 200)
        stop_mock.assert_called_once_with(deck["id"])
        self.assertIsNone(self.storage.get_forge_run(run["id"]))

    def test_multipart_upload_ignores_filename_attribute(self):
        boundary = "----DeckLabTestBoundary"
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; filename="file"; name="csv"\r\n'
            "Content-Type: text/csv\r\n\r\n"
            "Quantity,Name\r\n1,Sol Ring\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")
        fields = parse_multipart_upload(body, f"multipart/form-data; boundary={boundary}")
        self.assertEqual(list(fields.keys()), ["csv"])
        self.assertIn(b"Sol Ring", fields["csv"])

    def test_dfc_ownership_matches_in_analysis_and_buylist(self):
        dfc_full = "Delver of Secrets // Insectile Aberration"
        deck = self.storage.create_deck("DFC Deck", "casual", "4 Delver of Secrets\n56 Island\n")
        self.storage.set_overlay(
            "binder.csv",
            [{"name": dfc_full, "quantity": 3}],
            {dfc_full: 3},
            3,
            1,
        )
        sections = {"Deck": [decks.DeckLine(4, "Delver of Secrets"), decks.DeckLine(56, "Island")]}
        with mock.patch.object(cards, "resolve", side_effect=lambda n: dfc_full if n.startswith("Delver") else n), \
                mock.patch.object(cards, "card", return_value={"mana_cost": "", "type_line": "", "cmc": 1}), \
                mock.patch.object(cards, "cheapest_usd", return_value=None), \
                mock.patch.object(cards, "price_date", return_value="2026-12-01"), \
                mock.patch.object(self.addons, "ensure_cards_loaded", return_value=True), \
                mock.patch("decklab.lib.stats.deck_stats", return_value={}), \
                mock.patch("decklab.companion.api._format_rules_compat", return_value={"legal": True, "problems": [], "warnings": []}), \
                mock.patch("decklab.companion.api._parse_deck_sections", return_value=sections):
            status, _, raw = self.api.handle("GET", f"/api/decks/{deck['id']}/analysis", {})
            self.assertEqual(status, 200)
            analysis = json.loads(raw)
            self.assertEqual(analysis["ownership"]["Delver of Secrets"]["owned"], 3)

            status, _, raw = self.api.handle(
                "POST",
                "/api/buylist",
                {},
                json.dumps({"deck_ids": [deck["id"]], "ignore_basics": True}).encode("utf-8"),
                "application/json",
            )
            self.assertEqual(status, 200)
            buylist = json.loads(raw)
            delver_items = [i for i in buylist["missing"] if "Delver" in i["name"]]
            self.assertEqual(len(delver_items), 1)
            self.assertEqual(delver_items[0]["short"], 1)

    def test_addons_reloads_cards_index_after_update(self):
        idx = self.data_dir / "scryfall" / "index.json.gz"
        idx.parent.mkdir(parents=True, exist_ok=True)
        idx.write_bytes(b"fake")
        loaded_paths = []
        done = threading.Event()

        def fake_update(*, force=False, log=print):
            log("index: ready")

        def fake_load(path):
            loaded_paths.append(Path(path))
            done.set()

        with mock.patch.object(cards, "update", side_effect=fake_update), \
                mock.patch.object(cards, "load", side_effect=fake_load), \
                mock.patch.object(cards, "info", return_value={"cards": 1}):
            self.addons.start_scryfall_update(force=True)
            self.assertTrue(done.wait(timeout=5))
            # Wait for the background worker thread to release SQLite before tearDown cleanup.
            for _ in range(50):
                if self.addons.task_status("scryfall")["state"] != "running":
                    break
                import time
                time.sleep(0.02)
        self.assertEqual(loaded_paths, [idx])


if __name__ == "__main__":
    unittest.main()
