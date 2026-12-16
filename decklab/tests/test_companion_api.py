"""Tests for Deck Lab's zero-DB desktop companion (storage, QR/TLS, API, HTTP server, and zero-psycopg isolation).

Run with:
    python scripts/test_fixtures.py decklab.tests.test_companion_api
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from decklab.companion import APP_NAME, tls
from decklab.companion.addons import AddonsManager
from decklab.companion.scan_service import (
    MANABOX_COLUMNS,
    MAX_PHOTO_BYTES,
    validate_photo_bytes,
)
from decklab.companion.server import CompanionServer
from decklab.companion.storage import DEFAULT_SETTINGS, CompanionStorage
from decklab.lib import cards

FIXTURES = Path(__file__).parent / "fixtures"
CARDS_FILE = FIXTURES / "default_cards.jsonl"
TAGS_FILE = FIXTURES / "oracle_tags.jsonl"
BULK_DATES = {
    "default_cards": "2026-09-28T21:05:39.249+00:00",
    "oracle_tags": "2026-09-28T21:00:42.364+00:00",
}


def _decode_qr_verify_rs(matrix: list[list[bool]]) -> tuple[int, str]:
    """Verify format info parity, unmask, check RS syndromes == 0, and decode Byte payload."""
    size = len(matrix)
    ver = (size - 17) // 4
    spec = tls._QR_SPECS[ver - 1]
    coords_a = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    coords_b = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    fa = sum((1 << (14 - i)) for i, (r, c) in enumerate(coords_a) if matrix[r][c])
    fb = sum((1 << (14 - i)) for i, (r, c) in enumerate(coords_b) if matrix[r][c])
    assert fa == fb, f"QR format strip mismatch: {fa:015b} vs {fb:015b}"
    unmasked_fmt = fa ^ 0x5412
    ec_level = (unmasked_fmt >> 13) & 0b11
    mask = (unmasked_fmt >> 10) & 0b111
    assert ec_level == 0b00, f"Expected EC Level M (00), got {ec_level:02b}"

    _, reserved = tls._build_base_matrix(spec)
    bits: list[int] = []
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[row][c]:
                    bits.append(1 if (matrix[row][c] ^ tls._mask_bit(mask, row, c)) else 0)
        upward = not upward
        col -= 2

    cw = [sum(bits[i * 8 + k] << (7 - k) for k in range(8)) for i in range(len(bits) // 8)]
    _, _, total_data, ec_n, nb, dpb, _ = spec
    data_all: list[int] = []
    for b in range(nb):
        blk_d = [cw[i * nb + b] for i in range(dpb)]
        blk_e = [cw[total_data + i * nb + b] for i in range(ec_n)]
        full = blk_d + blk_e
        for root_i in range(ec_n):
            root = tls._GF_EXP[root_i]
            syndrome = 0
            for coeff in full:
                syndrome = tls._gf_mul(syndrome, root) ^ coeff
            assert syndrome == 0, f"RS syndrome non-zero for V{ver} block {b} root {root_i}"
        data_all.extend(blk_d)

    dbits = "".join(f"{byte:08b}" for byte in data_all)
    assert dbits[:4] == "0100"
    length = int(dbits[4:12], 2)
    raw = bytes(int(dbits[12 + i * 8:20 + i * 8], 2) for i in range(length))
    return ver, raw.decode("utf-8")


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

    def test_defaults_and_settings_validation(self):
        self.assertTrue((self.tmp / "companion.sqlite3").is_file())
        self.assertEqual(os.environ.get("DECKLAB_DATA_DIR"), str(self.tmp))
        settings = self.store.get_settings()
        self.assertEqual(settings, DEFAULT_SETTINGS)
        self.assertEqual(settings["currency"], "USD")
        self.assertFalse(settings["lan_enabled"])
        self.assertFalse(settings["tls_enabled"])

        updated = self.store.update_settings({"currency": "EUR", "theme": "dark", "lan_enabled": True})
        self.assertEqual(updated["currency"], "EUR")
        self.assertEqual(updated["theme"], "dark")
        self.assertTrue(updated["lan_enabled"])

        with self.assertRaises(ValueError):
            self.store.update_settings({"currency": "XYZ"})
        with self.assertRaises(ValueError):
            self.store.update_settings({"unknown_key": 1})

    def test_decks_overlay_scans_and_runs_crud(self):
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
        self.assertTrue(self.store.clear_overlay())
        self.assertIsNone(self.store.get_overlay())

        batch = self.store.create_scan_batch("Friday Pulls")
        item = self.store.add_scan_item(
            batch["id"],
            {
                "name": "Llanowar Elves",
                "set_code": "fdn",
                "set_name": "Foundations",
                "collector_number": "227",
                "finish": "foil",
                "quantity": 2,
                "status": "confirmed",
                "scryfall_id": "11111111-2222-3333-4444-555555555555",
            },
        )
        self.assertEqual(item["finish"], "foil")
        patched = self.store.update_scan_item(item["id"], {"finish": "etched", "quantity": 3})
        self.assertEqual(patched["finish"], "etched")
        self.assertEqual(patched["quantity"], 3)
        self.assertTrue(self.store.delete_scan_batch(batch["id"]))
        self.assertIsNone(self.store.get_scan_item(item["id"]))

        run = self.store.create_forge_run(sample["id"], "gauntlet", preset="quick")
        self.assertEqual(run["status"], "running")
        done = self.store.update_forge_run(run["id"], status="done", summary={"win_rate": 0.55}, finished=True)
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["summary"]["win_rate"], 0.55)
        self.assertTrue(done["finished_at"])

        self.assertTrue(self.store.delete_deck(sample["id"]))
        self.assertEqual(self.store.list_decks(), [])


class TestCompanionTlsAndQr(unittest.TestCase):
    def test_lan_ip_discovery(self):
        ip = tls.discover_lan_ip()
        parts = ip.split(".")
        self.assertEqual(len(parts), 4)
        self.assertTrue(all(p.isdigit() and 0 <= int(p) <= 255 for p in parts))

    def test_qr_svg_valid_and_rs_verified_across_versions(self):
        samples = [
            "http://a.io",
            "http://192.168.1.42:8644/#scanner",
            "https://192.168.100.200:8644/#scanner-qr?tls=1",
            "https://10.0.0.55:8644/#scanner?batch=friday-night-commander-session-2026",
        ]
        for text in samples:
            matrix = tls.qr_matrix(text)
            ver, decoded = _decode_qr_verify_rs(matrix)
            self.assertEqual(decoded, text)
            self.assertGreaterEqual(ver, 1)
            self.assertLessEqual(ver, 6)

            # Finder pattern sanity check on top-left 7x7 corner
            for i in range(7):
                self.assertTrue(matrix[0][i])
                self.assertTrue(matrix[6][i])
                self.assertTrue(matrix[i][0])
                self.assertTrue(matrix[i][6])
            self.assertTrue(matrix[3][3])

            svg = tls.qr_svg(text)
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"))
            paths = [child for child in root if child.tag.endswith("path")]
            self.assertEqual(len(paths), 1)
            self.assertTrue(paths[0].attrib.get("d", "").startswith("M"))

    def test_tls_status_fresh_dir(self):
        with tempfile.TemporaryDirectory(prefix="dl-tls-") as td:
            st = tls.tls_status(td)
            self.assertFalse(st["ready"])
            self.assertIsNone(st["cert_path"])
            self.assertIsNone(tls.build_ssl_context(td))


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

        cls.server = CompanionServer(data_dir=cls.tmp, host="127.0.0.1", port=0)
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

    def test_static_assets_and_path_traversal_guard(self):
        for route, expected_bytes in (
            ("/", b"Deck Lab"),
            ("/companion.css", b"--accent"),
            ("/companion.js", b"window.DeckLab"),
            ("/decks-tab.js", b"List & Analysis"),
            ("/scanner-tab.js", b"Export ManaBox CSV"),
            ("/addons-drawer.js", b"Forge Simulation Pack"),
            ("/shared/base.css", b"Figtree"),
            ("/shared/components.css", b".btn-primary"),
            ("/shared/symbols.js", b"renderSymbols"),
            ("/fonts/figtree.woff2", b"wOF2"),
        ):
            status, _, raw = self._req("GET", route)
            self.assertEqual(status, 200, f"Expected 200 for {route}")
            self.assertIn(expected_bytes, raw)

        status, _, _ = self._req("GET", "/../storage.py")
        self.assertEqual(status, 404)

    def test_status_settings_addons_and_lan_qr(self):
        status, data = self._json("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["app"], APP_NAME)
        self.assertEqual(data["settings"]["currency"], "USD")
        self.assertTrue(data["addons"]["scryfall"]["ready"])

        status, lan = self._json("GET", "/api/lan")
        self.assertEqual(status, 200)
        self.assertIn("<svg", lan["qr_svg"])
        self.assertIn(f":{self.server.port}/#scanner", lan["active_url"])

        status, patched = self._json("PATCH", "/api/settings", {"currency": "GBP", "theme": "dark"})
        self.assertEqual(status, 200)
        self.assertEqual(patched["settings"]["currency"], "GBP")
        self._json("PATCH", "/api/settings", {"currency": "USD", "theme": "system"})

        status, addons = self._json("GET", "/api/addons")
        self.assertEqual(status, 200)
        self.assertIn("forge", addons["addons"])
        self.assertIn("scanner", addons["addons"])

        status, forge_info = self._json("GET", "/api/forge/info")
        self.assertEqual(status, 200)
        self.assertIn("quick", forge_info["presets"])

    def test_decks_analysis_export_overlay_and_buy_carts(self):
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

        # 3. Upload read-only ManaBox collection overlay
        csv_text = (
            "Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,ManaBox ID,Scryfall ID,"
            "Purchase price,Misprint,Altered,Condition,Language,Purchase price currency\n"
            "Llanowar Elves,FDN,Foundations,227,normal,common,3,,,0,false,false,near_mint,en,USD\n"
        )
        status, ov = self._json("POST", "/api/overlay", {"filename": "my-cards.csv", "csv": csv_text})
        self.assertEqual(status, 200)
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
        from decklab.lib import deck_link_import
        from decklab.lib.forge import pods as forge_pods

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

        # 4. ForgeRunner._deck_entry avoids inventory and _exec_pod reads summary.by_deck
        sample_res = self._json("POST", "/api/decks", {"sample": True})[1]["deck"]
        deck_rec = self.server.storage.get_deck(sample_res["id"])
        sections = self.server.forge._parse_deck(deck_rec)
        with mock.patch("decklab.lib.inventory.current", side_effect=AssertionError("must not touch inventory")):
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
            import threading
            summary, _ = self.server.forge._exec_pod(
                "run_test_pod", deck_rec, sections, {"games": 16}, {"forge_dir": None}, threading.Event()
            )
        self.assertEqual(summary["games"], 16)
        self.assertEqual(summary["win_share"], 0.375)
        self.assertEqual(summary["ci_low"], 0.1848)
        self.assertEqual(summary["ci_high"], 0.6136)
        self._json("DELETE", f"/api/decks/{sample_res['id']}")

    def test_scan_batch_lifecycle_and_lossless_manabox_csv(self):
        status, created = self._json("POST", "/api/scan/batches", {"title": "Binder Pulls"})
        self.assertEqual(status, 201)
        batch_id = created["batch"]["id"]

        # Scan via OCR text lines against the fixture card index (Llanowar Elves FDN 227)
        status, scanned = self._json(
            "POST",
            f"/api/scan/batches/{batch_id}/scan",
            {"lines": ["Llanowar Elves", "C 0227", "FDN ★ EN"]},
        )
        self.assertEqual(status, 201)
        item = scanned["item"]
        self.assertEqual(item["name"], "Llanowar Elves")
        self.assertEqual(item["set_code"], "fdn")
        self.assertEqual(item["collector_number"], "227")
        self.assertEqual(item["finish"], "foil")
        self.assertEqual(item["status"], "confirmed")

        # Update finish to etched and quantity to 2
        status, patched = self._json(
            "PATCH",
            f"/api/scan/items/{item['id']}",
            {"finish": "etched", "quantity": 2, "condition": "lightly_played"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched["item"]["finish"], "etched")

        # Invalid image payload rejected cleanly
        bad_b64 = base64.b64encode(b"not-a-jpeg-or-png").decode("ascii")
        status, err = self._json("POST", f"/api/scan/batches/{batch_id}/scan", {"photo": bad_b64})
        self.assertEqual(status, 400)
        self.assertFalse(err["ok"])

        # Oversize photo validation
        with self.assertRaises(ValueError):
            validate_photo_bytes(b"\xff\xd8\xff" + b"0" * MAX_PHOTO_BYTES)

        # Download lossless ManaBox CSV
        status, headers, raw_csv = self._req("GET", f"/api/scan/batches/{batch_id}/export.csv")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", headers.get("Content-Type", ""))
        rows = list(csv.reader(io.StringIO(raw_csv.decode("utf-8"))))
        self.assertEqual(tuple(rows[0]), MANABOX_COLUMNS)
        self.assertEqual(len(rows), 2)
        rec = dict(zip(rows[0], rows[1]))
        self.assertEqual(rec["Name"], "Llanowar Elves")
        self.assertEqual(rec["Set code"], "FDN")
        self.assertEqual(rec["Collector number"], "227")
        self.assertEqual(rec["Foil"], "etched")
        self.assertEqual(rec["Quantity"], "2")
        self.assertEqual(rec["Condition"], "lightly_played")

        # Delete item & batch
        status, _ = self._json("DELETE", f"/api/scan/items/{item['id']}")
        self.assertEqual(status, 200)
        status, _ = self._json("DELETE", f"/api/scan/batches/{batch_id}")
        self.assertEqual(status, 200)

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


class TestZeroPsycopgIsolation(unittest.TestCase):
    def test_companion_imports_and_serves_without_psycopg(self):
        script = (
            "import json, sys, tempfile, urllib.request\n"
            "sys.modules['psycopg'] = None\n"
            "sys.modules['psycopg_binary'] = None\n"
            "import decklab.companion\n"
            "from decklab.companion import storage, tls, addons, forge_runner, scan_service, api, server, tray, __main__\n"
            "with tempfile.TemporaryDirectory() as td:\n"
            "    srv = server.CompanionServer(data_dir=td, host='127.0.0.1', port=0).start()\n"
            "    try:\n"
            "        with urllib.request.urlopen(srv.local_url + '/api/status', timeout=5) as r:\n"
            "            data = json.loads(r.read().decode('utf-8'))\n"
            "        assert data['ok'] is True and data['app'] == 'Deck Lab'\n"
            "    finally:\n"
            "        srv.stop()\n"
            "assert 'psycopg' not in sys.modules or sys.modules['psycopg'] is None\n"
            "print('ZERO_PSYCOPG_OK')\n"
        )
        done = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
            cwd=str(Path(__file__).resolve().parents[2]),
        )
        self.assertEqual(done.returncode, 0, f"stdout={done.stdout}\nstderr={done.stderr}")
        self.assertIn("ZERO_PSYCOPG_OK", done.stdout)


if __name__ == "__main__":
    unittest.main()
