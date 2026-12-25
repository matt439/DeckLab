"""Tests for Deck Lab's lean zero-DB desktop app (storage, Win32 tray, loopback API, and zero-bloat isolation).

Run with:
    python scripts/test_fixtures.py decklab.tests.simulator.test_companion_api
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from decklab.companion import APP_NAME, __main__ as companion_main, tray
from decklab.companion.addons import AddonsManager
from decklab.companion.api import parse_multipart_upload
from decklab.companion.server import LOOPBACK_HOST, CompanionServer
from decklab.companion.storage import DEFAULT_SETTINGS, CompanionStorage
from decklab.lib import cards

REPO = Path(__file__).resolve().parents[3]
NODE = shutil.which("node")
FIXTURES = Path(__file__).parent.parent / "fixtures"
CARDS_FILE = FIXTURES / "default_cards.jsonl"
TAGS_FILE = FIXTURES / "oracle_tags.jsonl"
BULK_DATES = {
    "default_cards": "2026-09-28T21:05:39.249+00:00",
    "oracle_tags": "2026-09-28T21:00:42.364+00:00",
}


class TestCompanionStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-comp-store-"))
        self.old_env = os.environ.get("DECKLAB_DATA_DIR")
        self.store = CompanionStorage(self.tmp)

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("DECKLAB_DATA_DIR", None)
        else:
            os.environ["DECKLAB_DATA_DIR"] = self.old_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_defaults_settings_validation_and_lean_schema(self):
        self.assertTrue((self.tmp / "companion.sqlite3").is_file())
        self.assertEqual(os.environ.get("DECKLAB_DATA_DIR"), str(self.tmp))
        settings = self.store.get_settings()
        self.assertEqual(settings, DEFAULT_SETTINGS)
        self.assertEqual(set(settings.keys()), {"currency", "forge_dir", "forge_java", "theme"})
        self.assertEqual(settings["currency"], "USD")

        # Verify scan tables were stripped from schema
        with sqlite3.connect(str(self.store.db_path)) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables, {"decks", "collection_overlay", "forge_runs", "settings"})

        # Legacy LAN/TLS keys in DB are ignored on read and rejected on write
        with sqlite3.connect(str(self.store.db_path)) as conn:
            conn.execute("INSERT OR REPLACE INTO settings (key, value_json) VALUES ('lan_enabled', 'true')")
            conn.commit()
        self.assertNotIn("lan_enabled", self.store.get_settings())

        updated = self.store.update_settings({"currency": "EUR", "theme": "dark"})
        self.assertEqual(updated["currency"], "EUR")
        self.assertEqual(updated["theme"], "dark")

        for bad in ({"currency": "XYZ"}, {"lan_enabled": True}, {"tls_enabled": True}, {"unknown_key": 1}):
            with self.assertRaises(ValueError):
                self.store.update_settings(bad)

    def test_decks_overlay_and_runs_crud(self):
        sample = self.store.create_sample_deck()
        self.assertEqual(sample["format"], "commander")
        self.assertIn("Ghalta, Primal Hunger", sample["deck_text"])
        self.assertEqual(len(self.store.list_decks()), 1)

        updated = self.store.update_deck(sample["id"], title="Ghalta Tuned", format="casual")
        self.assertEqual(updated["title"], "Ghalta Tuned")
        self.assertEqual(updated["format"], "casual")

        ov = self.store.set_overlay("manabox.csv", [{"name": "Sol Ring", "quantity": 2}], {"sol ring": 2}, 2, 1)
        self.assertEqual(ov["total_copies"], 2)
        self.assertEqual(self.store.get_overlay()["by_name"]["sol ring"], 2)

        run = self.store.create_forge_run(sample["id"], "gauntlet", preset="quick")
        self.assertEqual(run["status"], "running")
        done = self.store.update_forge_run(run["id"], status="done", summary={"win_rate": 0.55}, finished=True)
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["summary"]["win_rate"], 0.55)
        self.assertTrue(done["finished_at"])

        self.assertEqual(self.store.counts(), {"decks": 1, "forge_runs": 1, "overlay_copies": 2})

        self.assertTrue(self.store.clear_overlay())
        self.assertIsNone(self.store.get_overlay())
        self.assertTrue(self.store.delete_deck(sample["id"]))
        self.assertEqual(self.store.list_decks(), [])


class TestWin32Tray(unittest.TestCase):
    def test_tray_imports_zero_third_party_packages(self):
        tray_path = REPO / "decklab" / "companion" / "tray.py"
        tree = ast.parse(tray_path.read_text(encoding="utf-8"), filename=str(tray_path))
        allowed = set(sys.stdlib_module_names) | {"__future__"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, allowed, f"Non-stdlib import in tray.py: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                self.assertIn(top, allowed, f"Non-stdlib from-import in tray.py: {node.module}")

    def test_run_tray_returns_false_on_non_windows(self):
        with mock.patch.object(tray.sys, "platform", "linux"):
            self.assertFalse(tray.run_tray(lambda: "http://127.0.0.1:8644", lambda: None))

    def test_controller_handles_double_click_open_and_quit(self):
        opened: list[str] = []
        quits: list[int] = []
        ctrl = tray._TrayController(lambda: "http://127.0.0.1:8644", lambda: quits.append(1))

        with mock.patch.object(tray.webbrowser, "open", side_effect=opened.append):
            # Double-click opens browser
            self.assertFalse(ctrl.handle_tray_callback(tray.WM_LBUTTONDBLCLK, lambda: 0))
            self.assertEqual(opened, ["http://127.0.0.1:8644"])

            # Right-click menu -> Open Deck Lab
            self.assertFalse(ctrl.handle_tray_callback(tray.WM_RBUTTONUP, lambda: tray.ID_OPEN))
            self.assertEqual(opened, ["http://127.0.0.1:8644", "http://127.0.0.1:8644"])

            # Right-click menu -> Cancel (0) does nothing
            self.assertFalse(ctrl.handle_tray_callback(tray.WM_CONTEXTMENU, lambda: 0))
            self.assertEqual(quits, [])

            # Right-click menu -> Quit invokes on_quit once and requests exit
            self.assertTrue(ctrl.handle_tray_callback(tray.WM_RBUTTONUP, lambda: tray.ID_QUIT))
            self.assertEqual(quits, [1])

            # Repeated quit is idempotent
            ctrl.quit_app()
            self.assertEqual(quits, [1])

    def test_find_icon_path_prefers_bundled_companion_assets_ico(self):
        with tempfile.TemporaryDirectory(prefix="dl-tray-ico-") as td:
            root = Path(td)
            assets = root / "companion_assets"
            assets.mkdir()
            brand_assets = root / "brand_assets"
            (brand_assets / "icons").mkdir(parents=True)
            ico = assets / "decklab.ico"
            brand_ico = brand_assets / "icons" / "decklab.ico"
            ico.write_bytes(b"\x00\x00\x01\x00")
            brand_ico.write_bytes(b"\x00\x00\x01\x00")
            with (
                mock.patch.object(tray, "companion_assets_dir", return_value=assets),
                mock.patch.object(tray, "brand_assets_dir", return_value=brand_assets),
                mock.patch.object(tray, "resource_root", return_value=root),
            ):
                self.assertEqual(tray.find_icon_path(), ico)
            ico.unlink()
            with (
                mock.patch.object(tray, "companion_assets_dir", return_value=assets),
                mock.patch.object(tray, "brand_assets_dir", return_value=brand_assets),
                mock.patch.object(tray, "resource_root", return_value=root),
            ):
                self.assertEqual(tray.find_icon_path(), brand_ico)
            brand_ico.unlink()
            with (
                mock.patch.object(tray, "companion_assets_dir", return_value=assets),
                mock.patch.object(tray, "brand_assets_dir", return_value=brand_assets),
                mock.patch.object(tray, "resource_root", return_value=root),
            ):
                self.assertIsNone(tray.find_icon_path())

    def test_run_tray_win32_dispatches_and_degrades_cleanly_on_error(self):
        with (
            mock.patch.object(tray.sys, "platform", "win32"),
            mock.patch.object(tray, "_run_win32_tray", return_value=True) as mock_run,
        ):
            self.assertTrue(tray.run_tray(lambda: "http://127.0.0.1:8644", lambda: None))
            mock_run.assert_called_once()
        with (
            mock.patch.object(tray.sys, "platform", "win32"),
            mock.patch.object(tray, "_run_win32_tray", side_effect=OSError("headless")),
        ):
            self.assertFalse(tray.run_tray(lambda: "http://127.0.0.1:8644", lambda: None))


class TestCompanionCliArgs(unittest.TestCase):
    def test_parse_args_keeps_local_flags_and_rejects_removed_lan_tls_flags(self):
        parsed = companion_main.parse_args(["--port", "9001", "--data-dir", "/tmp/dl", "--no-browser", "--no-tray"])
        self.assertEqual(parsed.port, 9001)
        self.assertEqual(parsed.data_dir, "/tmp/dl")
        self.assertTrue(parsed.no_browser)
        self.assertTrue(parsed.no_tray)

        for removed in (["--lan"], ["--host", "0.0.0.0"], ["--tls-cert", "a.pem"], ["--tls-key", "a.key"]):
            with self.subTest(removed=removed):
                with mock.patch("sys.stderr"):
                    with self.assertRaises(SystemExit):
                        companion_main.parse_args(removed)


class TestCompanionHttpApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="dl-comp-http-"))
        cls.old_env = os.environ.get("DECKLAB_DATA_DIR")
        os.environ["DECKLAB_DATA_DIR"] = str(cls.tmp)

        # Build the repo's fixture Scryfall index inside the companion temp data_dir.
        idx_path = cls.tmp / "scryfall" / "index.json.gz"
        built = cards.build_index(CARDS_FILE, TAGS_FILE, BULK_DATES, log=lambda _msg: None)
        cards.write_index(built, idx_path)
        cards.load(idx_path)

        cls.server = CompanionServer(data_dir=cls.tmp, port=0)
        cls.server.start()
        cls.base = cls.server.local_url

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()
        cards._index = None
        if cls.old_env is None:
            os.environ.pop("DECKLAB_DATA_DIR", None)
        else:
            os.environ["DECKLAB_DATA_DIR"] = cls.old_env
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _req(self, method: str, path: str, payload=None, headers=None):
        hdrs = dict(headers or {})
        body = None
        if isinstance(payload, dict):
            body = json.dumps(payload).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        elif isinstance(payload, (bytes, bytearray)):
            body = bytes(payload)
        req = urllib.request.Request(f"{self.base}{path}", data=body, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers.items()), err.read()

    def _json(self, method: str, path: str, payload=None):
        status, _, raw = self._req(method, path, payload)
        return status, json.loads(raw.decode("utf-8"))

    def test_server_binds_strictly_loopback_http(self):
        self.assertEqual(self.server.host, LOOPBACK_HOST)
        self.assertEqual(self.server.scheme, "http")
        self.assertEqual(self.server.local_url, f"http://127.0.0.1:{self.server.port}")
        self.assertEqual(self.server.server_info(), {"host": "127.0.0.1", "port": self.server.port, "scheme": "http"})
        self.assertFalse(hasattr(self.server, "lan_url"))

    def test_static_assets_lean_ui_and_path_traversal_guard(self):
        for route, expected_bytes in (
            ("/", b"Deck Lab Simulator"),
            ("/base.css", b"Figtree"),
            ("/base.css", b".btn-primary"),
            ("/companion.css", b"--accent"),
            ("/companion.js", b"window.DeckLab"),
            ("/symbols.js", b"renderSymbols"),
            ("/decks-tab.js", b"List & Analysis"),
            ("/addons-drawer.js", b"Forge Simulation Pack"),
            ("/fonts/figtree.woff2", b"wOF2"),
            ("/fonts/jetbrains-mono.woff2", b"wOF2"),
            ("/icons/icon-32.png", b"\x89PNG"),
        ):
            status, _, raw = self._req("GET", route)
            self.assertEqual(status, 200, f"Expected 200 for {route}")
            self.assertIn(expected_bytes, raw)

        # Merged base.css keeps defined --icon-chevron and omits unbundled italic font face
        _, _, base_css = self._req("GET", "/base.css")
        self.assertIn(b"var(--icon-chevron)", base_css)
        self.assertNotIn(b"--icon-chevron-right", base_css)
        self.assertNotIn(b"figtree-italic.woff2", base_css)

        # Stripped scanner UI and retired /shared/ static aliases must not exist
        _, _, index_html = self._req("GET", "/")
        for removed_marker in (b"Precision Scanner", b"dot-scanner", b"printing-modal", b"scanner-tab.js", b"/shared/"):
            self.assertNotIn(removed_marker, index_html)
        for missing_route in (
            "/scanner-tab.js",
            "/shared/base.css",
            "/shared/components.css",
            "/shared/symbols.js",
            "/shared/tokens.css",
            "/shared/fonts/figtree.woff2",
            "/shared/icons/icon-32.png",
            "/fonts/figtree-italic.woff2",
            "/icons/icon-512.png",
            "/icons/icon-192.png",
            "/icons/apple-touch-icon.png",
            "/fonts/../icons/icon-32.png",
            "/../storage.py",
        ):
            status, _, _ = self._req("GET", missing_route)
            self.assertEqual(status, 404, f"Expected 404 for {missing_route}")

    def test_frozen_resource_root_resolves_web_and_brand_assets(self):
        import decklab.companion as comp_pkg

        with tempfile.TemporaryDirectory(prefix="dl-frozen-root-") as td:
            meipass = Path(td)
            (meipass / "decklab" / "companion" / "web").mkdir(parents=True)
            (meipass / "decklab" / "assets" / "icons").mkdir(parents=True)
            (meipass / "decklab" / "assets" / "fonts").mkdir(parents=True)
            with mock.patch.object(comp_pkg, "resource_root", return_value=meipass):
                self.assertEqual(comp_pkg.companion_web_dir(), meipass / "decklab" / "companion" / "web")
                self.assertEqual(comp_pkg.brand_assets_dir(), meipass / "decklab" / "assets")

    def test_status_settings_addons_and_removed_routes_404(self):
        status, data = self._json("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["app"], APP_NAME)
        self.assertEqual(data["settings"]["currency"], "USD")
        self.assertTrue(data["addons"]["scryfall"]["ready"])
        self.assertNotIn("lan", data)
        self.assertEqual(set(data["addons"].keys()), {"scryfall", "forge"})
        self.assertEqual(set(data["counts"].keys()), {"decks", "forge_runs", "overlay_copies"})

        status, patched = self._json("PATCH", "/api/settings", {"currency": "GBP", "theme": "dark"})
        self.assertEqual(status, 200)
        self.assertEqual(patched["settings"]["currency"], "GBP")
        self._json("PATCH", "/api/settings", {"currency": "USD", "theme": "system"})

        # Removed LAN/TLS settings rejected cleanly
        status, bad = self._json("PATCH", "/api/settings", {"lan_enabled": True})
        self.assertEqual(status, 400)
        self.assertFalse(bad["ok"])

        status, addons = self._json("GET", "/api/addons")
        self.assertEqual(status, 200)
        self.assertEqual(set(addons["addons"].keys()), {"scryfall", "forge"})

        status, forge_info = self._json("GET", "/api/forge/info")
        self.assertEqual(status, 200)
        self.assertIn("quick", forge_info["presets"])

        # Removed LAN, TLS, scanner, unwired card, and set-model endpoints return 404
        for method, path in (
            ("GET", "/api/lan"),
            ("POST", "/api/tls/generate"),
            ("GET", "/api/scan/batches"),
            ("POST", "/api/scan/batches"),
            ("POST", "/api/addons/scanner"),
            ("POST", "/api/addons/set-model"),
            ("GET", "/api/cards/search"),
            ("GET", "/api/cards/printings"),
            ("GET", "/api/card-image"),
        ):
            st, err = self._json(method, path, {} if method == "POST" else None)
            self.assertEqual(st, 404, f"Expected 404 for removed route {method} {path}, got {st}")
            self.assertFalse(err["ok"])

        # Untrusted HTTP Forge release_url stays rejected
        with mock.patch.object(AddonsManager, "start_forge_install") as start_mock:
            status, err = self._json("POST", "/api/addons/forge", {"release_url": "http://127.0.0.1:9/evil.zip"})
            self.assertEqual(status, 400)
            self.assertFalse(err["ok"])
            start_mock.assert_not_called()

    def test_decks_analysis_export_overlay_multipart_and_buy_carts(self):
        # 1. Sample Commander deck
        status, created = self._json("POST", "/api/decks", {"sample": True})
        self.assertEqual(status, 201)
        sample_id = created["deck"]["id"]
        self.assertEqual(created["deck"]["card_count"], 100)

        # 2. Custom deck using cards guaranteed in fixtures/default_cards.jsonl
        deck_text = "Deck\n4 Llanowar Elves (FDN) 227 *F* #Ramp\n4 Pick Your Poison (MKM) 170\n"
        status, custom = self._json("POST", "/api/decks", {
            "title": "Green Test",
            "format": "modern",
            "deck_text": deck_text,
        })
        self.assertEqual(status, 201)
        deck_id = custom["deck"]["id"]

        # 3. Upload read-only ManaBox collection overlay via multipart/form-data
        csv_text = (
            "Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,ManaBox ID,Scryfall ID,"
            "Purchase price,Misprint,Altered,Condition,Language,Purchase price currency\n"
            "Llanowar Elves,FDN,Foundations,227,normal,common,3,,,0,false,false,near_mint,en,USD\n"
        )
        boundary = "----DeckLabTestBoundary"
        mp_body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="filename"\r\n\r\n'
            f"my-cards.csv\r\n"
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="my-cards.csv"\r\n'
            f"Content-Type: text/csv\r\n\r\n"
            f"{csv_text}\r\n"
            f"--{boundary}--\r\n"
        ).encode()
        mp_ct = f"multipart/form-data; boundary={boundary}"
        parsed_parts = parse_multipart_upload(mp_body, mp_ct)
        self.assertIn("file", parsed_parts)

        status, _, raw_ov = self._req("POST", "/api/overlay", payload=mp_body, headers={"Content-Type": mp_ct})
        self.assertEqual(status, 200)
        ov = json.loads(raw_ov.decode("utf-8"))
        self.assertEqual(ov["overlay"]["filename"], "my-cards.csv")
        self.assertEqual(ov["overlay"]["total_copies"], 3)

        # 4. Analysis with market value, curve, rules, and owned overlay badges
        status, analysis = self._json("GET", f"/api/decks/{deck_id}/analysis?currency=USD")
        self.assertEqual(status, 200)
        self.assertTrue(analysis["cards_ready"])
        self.assertTrue(analysis["has_overlay"])
        self.assertEqual(analysis["ownership"]["Llanowar Elves"], {"needed": 4, "owned": 3})
        self.assertEqual(analysis["market_value"]["currency"], "USD")
        self.assertGreaterEqual(analysis["market_value"]["total"], 0)
        self.assertIn("curve", analysis["stats"])
        self.assertIn("lands", analysis["stats"])

        # 5. Export in all 5 formats (verify Arena strips foil/category, Forge has [Main])
        for fmt in ("manabox", "moxfield", "archidekt", "arena", "forge"):
            status, exp = self._json("GET", f"/api/decks/{deck_id}/export?format={fmt}&json=1")
            self.assertEqual(status, 200, f"Export failed for {fmt}")
            self.assertIn("Llanowar Elves", exp["content"])
            if fmt == "arena":
                self.assertNotIn("*F*", exp["content"])
                self.assertNotIn("#Ramp", exp["content"])
            if fmt == "forge":
                self.assertIn("[Main]", exp["content"])

        # 6. Multi-deck deduplicated buy list + vendor cart export
        status, bl = self._json("POST", "/api/buylist", {"deck_ids": [deck_id], "ignore_basics": False})
        self.assertEqual(status, 200)
        by_name = {m["name"]: m for m in bl["missing"]}
        self.assertEqual(by_name["Llanowar Elves"]["short"], 1)  # 4 needed - 3 owned
        self.assertEqual(by_name["Pick Your Poison"]["short"], 4)

        for vendor in ("tcgplayer", "cardmarket", "cardkingdom", "text"):
            status, cart = self._json("POST", "/api/buylist/export", {"deck_ids": [deck_id], "vendor": vendor})
            self.assertEqual(status, 200)
            self.assertEqual(cart["text"], cart["content"])
            self.assertEqual(cart["count"], cart["item_count"])
            self.assertIn("1 Llanowar Elves", cart["text"])
            self.assertIn("4 Pick Your Poison", cart["text"])
            if vendor == "tcgplayer":
                self.assertTrue(cart["url"].startswith("https://www.tcgplayer.com/massentry?c="))
                self.assertIn("url_truncated", cart)

        # Cleanup
        self._json("DELETE", "/api/overlay")
        self._json("DELETE", f"/api/decks/{deck_id}")
        self._json("DELETE", f"/api/decks/{sample_id}")

    def test_cross_module_seams_paste_url_and_forge_mapping(self):
        from decklab.lib.forge import pods as forge_pods
        from decklab.lib.interop import deck_link_import

        # 1. Archidekt [Commander{top}] paste preserves Commander section via interop decklist parser
        arch_text = (
            "1x Ghalta, Primal Hunger (FDN) 222 [Commander{top}]\n"
            "1x Llanowar Elves (FDN) 227 [Ramp]\n"
            "1x Forest (FDN) 280 [Land]\n"
        )
        status, arch = self._json("POST", "/api/decks", {"format": "commander", "deck_text": arch_text})
        self.assertEqual(status, 201)
        self.assertEqual(arch["deck"]["commanders"], ["Ghalta, Primal Hunger"])
        self.assertEqual(arch["deck"]["title"], "Ghalta, Primal Hunger")
        self._json("DELETE", f"/api/decks/{arch['deck']['id']}")

        # 2. MTGO/Moxfield blank-line sideboard paste preserves Sideboard section
        mtgo_text = "40 Forest\n\n2 Llanowar Elves\n"
        status, mtgo = self._json("POST", "/api/decks", {"title": "MTGO Paste", "format": "modern", "deck_text": mtgo_text})
        self.assertEqual(status, 201)
        self.assertEqual(len(mtgo["deck"]["sections"].get("Sideboard", [])), 1)
        self.assertEqual(mtgo["deck"]["sections"]["Sideboard"][0]["name"], "Llanowar Elves")
        self._json("DELETE", f"/api/decks/{mtgo['deck']['id']}")

        # 3. deck_link_import.FetchResult metadata integration
        fake_fetch = deck_link_import.FetchResult(
            "Deck\n4 Llanowar Elves (FDN) 227\n",
            ["Imported from Moxfield"],
            {"text": "Deck\n4 Llanowar Elves (FDN) 227\n", "notes": ["Imported from Moxfield"],
             "title": "Mono Green Link", "format": "pioneer", "considering": []},
        )
        with mock.patch.object(deck_link_import, "fetch", return_value=fake_fetch):
            status, linked = self._json("POST", "/api/decks", {
                "source_url": "https://moxfield.com/decks/abc123",
            })
        self.assertEqual(status, 201)
        self.assertEqual(linked["deck"]["title"], "Mono Green Link")
        self.assertEqual(linked["deck"]["format"], "pioneer")
        self._json("DELETE", f"/api/decks/{linked['deck']['id']}")

        # 4. ForgeRunner._deck_entry works standalone and _exec_pod reads summary.by_deck
        sample_res = self._json("POST", "/api/decks", {"sample": True})[1]["deck"]
        deck_rec = self.server.storage.get_deck(sample_res["id"])
        sections = self.server.forge._parse_deck(deck_rec)
        entry = self.server.forge._deck_entry(deck_rec, sections)
        self.assertEqual(entry["kind"], "commander")
        self.assertEqual(entry["card_count"], 100)

        fake_pod_result = {
            "completed": 16,
            "sides": [{"id": entry["id"], "title": entry["title"]}],
            "summary": {
                "pods": 16,
                "by_deck": {entry["id"]: {"wins": 6, "pods": 16, "rate": 0.375, "range": [0.1848, 0.6136]}},
            },
        }
        fake_opp = dict(entry, id="opp_1", title="Opp 1")
        fake_opp2 = dict(entry, id="opp_2", title="Opp 2")
        fake_opp3 = dict(entry, id="opp_3", title="Opp 3")
        with (
            mock.patch.object(self.server.forge, "_ensure_catalogue", return_value={
                "decks": [
                    {"id": "opp_1", "title": "Opp 1", "playable": True},
                    {"id": "opp_2", "title": "Opp 2", "playable": True},
                    {"id": "opp_3", "title": "Opp 3", "playable": True},
                ]
            }),
            mock.patch("decklab.lib.forge.gauntlet._to_entry", side_effect=[fake_opp, fake_opp2, fake_opp3]),
            mock.patch.object(forge_pods, "run", return_value=fake_pod_result),
        ):
            summary, _ = self.server.forge._exec_pod(
                "run_test_pod", deck_rec, sections, {"games": 16}, {"forge_dir": None}, threading.Event()
            )
        self.assertEqual(summary["games"], 16)
        self.assertEqual(summary["win_share"], 0.375)
        self.assertEqual(summary["ci_low"], 0.1848)
        self.assertEqual(summary["ci_high"], 0.6136)
        self._json("DELETE", f"/api/decks/{sample_res['id']}")

    def test_analysis_without_scryfall_index_does_not_503(self):
        with mock.patch.object(AddonsManager, "ensure_cards_loaded", return_value=False):
            status, created = self._json("POST", "/api/decks", {"sample": True})
            self.assertEqual(status, 201)
            did = created["deck"]["id"]
            status, data = self._json("GET", f"/api/decks/{did}/analysis")
            self.assertEqual(status, 200)
            self.assertFalse(data["cards_ready"])
            self.assertIn("ownership", data)
            self._json("DELETE", f"/api/decks/{did}")

    def test_content_length_bounds_and_isolated_symbol_cache(self):
        def raw_http(req_bytes: bytes) -> tuple[int, bytes]:
            with socket.create_connection(("127.0.0.1", self.server.port), timeout=5) as sock:
                sock.sendall(req_bytes)
                chunks = []
                while True:
                    part = sock.recv(4096)
                    if not part:
                        break
                    chunks.append(part)
            resp = b"".join(chunks)
            head, _, body = resp.partition(b"\r\n\r\n")
            code = int(head.splitlines()[0].split()[1])
            return code, body

        # Malformed Content-Length returns 400 JSON cleanly
        code, body = raw_http(
            f"POST /api/decks HTTP/1.1\r\nHost: 127.0.0.1:{self.server.port}\r\nContent-Type: application/json\r\nContent-Length: nope\r\nConnection: close\r\n\r\n".encode()
        )
        self.assertEqual(code, 400)
        self.assertFalse(json.loads(body.decode("utf-8"))["ok"])

        # Oversized Content-Length (>16 MiB) returns 413 JSON before reading body
        for route in ("/api/decks", "/api/buylist"):
            code, body = raw_http(
                f"POST {route} HTTP/1.1\r\nHost: 127.0.0.1:{self.server.port}\r\nContent-Type: application/json\r\nContent-Length: 20000000\r\nConnection: close\r\n\r\n".encode()
            )
            self.assertEqual(code, 413, f"Expected 413 for oversized body on {route}")
            self.assertFalse(json.loads(body.decode("utf-8"))["ok"])

        # /sym/ serves cached SVGs from companion data_dir and stays offline-safe
        sym_dir = self.tmp / "symbols"
        sym_dir.mkdir(parents=True, exist_ok=True)
        (sym_dir / "W.svg").write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"></svg>')
        status, hdrs, raw = self._req("GET", "/sym/W.svg")
        self.assertEqual(status, 200)
        self.assertIn("image/svg+xml", hdrs.get("Content-Type", ""))
        self.assertIn(b"<svg", raw)

    def test_forge_info_data_dir_isolation_and_posix_candidates(self):
        from decklab.lib import gauntlet as gauntlet_pkg
        from decklab.lib.forge import presets as forge_presets

        # Foreign gauntlet.DATA must not leak into companion ForgeRunner.info()
        with tempfile.TemporaryDirectory(prefix="dl-foreign-g-") as foreign_td:
            foreign_path = Path(foreign_td) / "catalogue-commander.json"
            foreign_path.write_text(
                json.dumps({
                    "format": gauntlet_pkg.CATALOGUE_FORMAT,
                    "kind": "commander",
                    "decks": [{"id": "gauntlet:foreign/leak", "title": "Leaked Deck", "playable": True}],
                }),
                encoding="utf-8",
            )
            old_data = gauntlet_pkg.DATA
            gauntlet_pkg.DATA = Path(foreign_td)
            try:
                info = self.server.forge.info()
            finally:
                gauntlet_pkg.DATA = old_data
            opp_ids = [o["id"] for o in info["pod_opponents"]]
            self.assertNotIn("gauntlet:foreign/leak", opp_ids)

        # Posix candidate dirs must not include Windows C:\Tools\forge-decklab
        with mock.patch.object(forge_presets, "_is_windows", return_value=False):
            cands = [str(p) for p in forge_presets._candidate_forge_dirs({})]
        self.assertFalse(any("C:\\Tools" in c for c in cands), cands)

    def test_apply_variant_run_endpoint(self):
        deck_text = (
            "Commander\n1 Ghalta, Primal Hunger (FDN) 222\n\n"
            "Deck\n2 Llanowar Elves (FDN) 227 *F* #Ramp\n2 Forest (FDN) 280\n"
        )
        status, created = self._json("POST", "/api/decks", {
            "title": "Apply Test", "format": "commander", "deck_text": deck_text,
        })
        self.assertEqual(status, 201)
        deck_id = created["deck"]["id"]
        store = self.server.storage

        # 1. Valid completed variant run applies swap and preserves Commander section
        run = store.create_forge_run(deck_id, "variant", preset="quick")
        store.update_forge_run(
            run["id"], status="done", finished=True,
            summary={"remove": [[1, "Llanowar Elves"]], "add": [[1, "Pick Your Poison"]]},
        )
        status, applied = self._json("POST", f"/api/forge/runs/{run['id']}/apply", {})
        self.assertEqual(status, 200)
        self.assertTrue(applied["ok"])
        self.assertEqual(applied["removed"], [[1, "Llanowar Elves"]])
        self.assertEqual(applied["added"], [[1, "Pick Your Poison"]])
        updated_text = store.get_deck(deck_id)["deck_text"]
        self.assertIn("Commander\n1 Ghalta, Primal Hunger (FDN) 222", updated_text)
        self.assertIn("1 Llanowar Elves (FDN) 227 *F* #Ramp", updated_text)
        self.assertIn("1 Pick Your Poison", updated_text)

        # 2. Non-variant run (gauntlet) returns 400
        g_run = store.create_forge_run(deck_id, "gauntlet", preset="quick")
        store.update_forge_run(g_run["id"], status="done", finished=True, summary={"win_rate": 0.5})
        status, err = self._json("POST", f"/api/forge/runs/{g_run['id']}/apply", {})
        self.assertEqual(status, 400)
        self.assertFalse(err["ok"])

        # 3. Incomplete/running variant run returns 400
        r_run = store.create_forge_run(deck_id, "variant", preset="quick")
        status, err = self._json("POST", f"/api/forge/runs/{r_run['id']}/apply", {})
        self.assertEqual(status, 400)
        self.assertFalse(err["ok"])

        # 4. Unknown run ID returns 404
        status, err = self._json("POST", "/api/forge/runs/nonexistent_run/apply", {})
        self.assertEqual(status, 404)
        self.assertFalse(err["ok"])

        # 5. Missing card in deck returns 400
        m_run = store.create_forge_run(deck_id, "variant", preset="quick")
        store.update_forge_run(
            m_run["id"], status="done", finished=True,
            summary={"remove": [[1, "Black Lotus"]], "add": [[1, "Sol Ring"]]},
        )
        status, err = self._json("POST", f"/api/forge/runs/{m_run['id']}/apply", {})
        self.assertEqual(status, 400)
        self.assertFalse(err["ok"])

        self._json("DELETE", f"/api/decks/{deck_id}")


class TestZeroBloatIsolation(unittest.TestCase):
    def test_companion_imports_and_serves_without_db_ml_or_gui_deps(self):
        script = (
            "import json, sys, tempfile, urllib.error, urllib.request\n"
            "blocked = (\n"
            "    'psycopg', 'psycopg_binary', 'torch', 'cv2', 'onnxruntime',\n"
            "    'numpy', 'PIL', 'pystray', 'decklab.db', 'decklab.lib.scan',\n"
            ")\n"
            "for m in blocked:\n"
            "    sys.modules[m] = None\n"
            "import decklab.companion\n"
            "from decklab.lib import cards\n"
            "cards._get_json = lambda *a, **k: (_ for _ in ()).throw(OSError('offline'))\n"
            "from decklab.companion import storage, addons, forge_runner, api, server, tray, __main__\n"
            "with tempfile.TemporaryDirectory() as td:\n"
            "    srv = server.CompanionServer(data_dir=td, port=0).start()\n"
            "    try:\n"
            "        assert srv.host == '127.0.0.1' and srv.scheme == 'http'\n"
            "        with urllib.request.urlopen(srv.local_url + '/api/status', timeout=5) as r:\n"
            "            data = json.loads(r.read().decode('utf-8'))\n"
            "        assert data['ok'] is True and data['app'] == 'Deck Lab'\n"
            "        try:\n"
            "            urllib.request.urlopen(srv.local_url + '/sym/ZZZ999.svg', timeout=5)\n"
            "        except urllib.error.HTTPError as e:\n"
            "            assert e.code == 404\n"
            "    finally:\n"
            "        srv.stop()\n"
            "for m in blocked:\n"
            "    assert sys.modules.get(m) is None, f'{m} was unexpectedly loaded'\n"
            "print('ZERO_BLOAT_OK')\n"
        )
        done = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
            cwd=str(REPO),
        )
        self.assertEqual(done.returncode, 0, f"stdout={done.stdout}\nstderr={done.stderr}")
        self.assertIn("ZERO_BLOAT_OK", done.stdout)


@unittest.skipUnless(NODE, "Node.js is required for Simulator frontend JS checks")
class TestCompanionFrontendJavaScript(unittest.TestCase):
    def test_node_syntax_check_simulator_scripts(self):
        web_dir = REPO / "decklab" / "companion" / "web"
        js_paths = sorted(web_dir.glob("*.js"))
        self.assertTrue(js_paths, f"No Simulator scripts found in {web_dir}")
        for path in js_paths:
            with self.subTest(script=path.name):
                self.assertTrue(path.is_file(), f"Missing Simulator script: {path}")
                proc = subprocess.run(
                    [NODE, "--check", str(path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, f"node --check failed on {path.name}: {proc.stderr}")


if __name__ == "__main__":
    unittest.main()
