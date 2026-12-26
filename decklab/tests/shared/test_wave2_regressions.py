"""Regression tests for Wave 2 shared-library and SSRF fixes."""
from __future__ import annotations

import gzip
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib import cards, cards_sync, combos, config, official_lists, venv
from decklab.lib.decks import decklist
from decklab.lib.interop import deck_link_import, manabox
from decklab.lib.stats import cardtext


class TestWave2SharedLibRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dl-wave2-"))
        self.old_data_env = os.environ.get("DECKLAB_DATA_DIR")

    def tearDown(self):
        if self.old_data_env is None:
            os.environ.pop("DECKLAB_DATA_DIR", None)
        else:
            os.environ["DECKLAB_DATA_DIR"] = self.old_data_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cards_sync_update_index_records_official_changes(self):
        data_dir = self.tmp / "data"
        (data_dir / "scryfall").mkdir(parents=True)
        old_index = {
            "version": cards_sync.INDEX_VERSION,
            "bulk": {"default_cards": "2026-01-01T00:00:00Z", "oracle_tags": "2026-01-01T00:00:00Z"},
            "cards": {
                "Sol Ring": {"oracle_id": "oid-1", "game_changer": False, "commander_legality": "legal"},
            },
            "printings": {},
            "roles": {},
            "tokens": {},
        }
        new_index = {
            "version": cards_sync.INDEX_VERSION,
            "bulk": {"default_cards": "2026-02-01T00:00:00Z", "oracle_tags": "2026-02-01T00:00:00Z"},
            "cards": {
                "Sol Ring": {"oracle_id": "oid-1", "game_changer": True, "commander_legality": "legal"},
            },
            "printings": {},
            "roles": {},
            "tokens": {},
        }
        index_path = data_dir / "scryfall" / "index.json.gz"
        meta_path = data_dir / "scryfall" / "bulk.json"
        cards_sync.write_index(old_index, index_path)
        meta_path.write_text(json.dumps({
            "default_cards": {"updated_at": "2026-02-01T00:00:00Z"},
            "oracle_tags": {"updated_at": "2026-02-01T00:00:00Z"},
        }), encoding="utf-8")

        with (
            mock.patch.dict(os.environ, {"DECKLAB_DATA_DIR": str(data_dir)}),
            mock.patch.object(official_lists, "CHANGES_FILE", None),
            mock.patch.object(cards, "build_index", return_value=new_index),
        ):
            rebuilt = cards_sync._update_index(force=True, downloaded=["default_cards"], log=lambda _m: None)
        self.assertTrue(rebuilt)
        changes_file = data_dir / "scryfall" / "official_changes.json"
        self.assertTrue(changes_file.is_file())
        saved = json.loads(changes_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["changes"], [{"name": "Sol Ring", "kind": "game_changer_added"}])

    def test_cards_sync_rejects_insecure_redirect_and_closes_fd_on_timeout_none(self):
        handler = cards_sync._ValidatingRedirectHandler()
        with self.assertRaises(ValueError):
            handler.redirect_request(
                mock.Mock(full_url="https://api.scryfall.com/bulk-data"),
                None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/",
            )

        dest = self.tmp / "dl" / "bulk.json"
        fake_resp = mock.MagicMock()
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False
        fake_resp.headers = {"Content-Length": "4"}
        fake_resp.read.side_effect = [b"data", b""]
        with mock.patch.object(cards, "_open_url", return_value=fake_resp):
            size = cards_sync._download("https://example.com/bulk.json", dest, timeout=None, max_bytes=1024)
        self.assertEqual(size, 4)
        self.assertEqual(dest.read_bytes(), b"data")

    def test_dynamic_data_dir_for_combos_and_official_lists(self):
        alt = self.tmp / "alt-data"
        with mock.patch.dict(os.environ, {"DECKLAB_DATA_DIR": str(alt)}):
            self.assertEqual(config.data_dir(), alt)
            self.assertEqual(combos._two_card_file(), alt / "combos" / "two_card.json")
            self.assertEqual(combos.three_path(), alt / "combos" / "three_card.json")
            self.assertEqual(official_lists._state_file(), alt / "scryfall" / "official_lists.json")
            with mock.patch.object(official_lists, "CHANGES_FILE", None):
                self.assertEqual(official_lists.changes_path(), alt / "scryfall" / "official_changes.json")

    def test_official_lists_unpack_catches_zlib_error(self):
        corrupt_gz = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03CORRUPT_DEFLATE_BYTES"
        with self.assertRaises(official_lists.SitemapError):
            official_lists._unpack(corrupt_gz, "gzip")

    def test_decklist_rejects_considering_and_maybeboard_when_excluded(self):
        for sample in (
            "Deck\n1 Sol Ring\n// MAYBEBOARD\n1 Black Lotus\n",
            "Deck\n1 Sol Ring\n// CONSIDERING\n1 Black Lotus\n",
            "1x Sol Ring (CMM) 410 [Ramp]\n1x Black Lotus (LEA) 232 [Maybeboard]\n",
            "1x Sol Ring (CMM) 410 [Ramp]\n1x Black Lotus (LEA) 232 [Considering]\n",
        ):
            with self.subTest(sample=sample):
                with self.assertRaises(decklist.DecklistError):
                    decklist.parse_decklist(sample, include_considering=False)

    def test_cardtext_typed_basic_and_multi_clause_land_searches(self):
        lands = [
            cardtext.Entry(1, "Forest", "Deck", {"type_line": "Basic Land — Forest", "produced_mana": ["G"]}),
            cardtext.Entry(1, "Plains", "Deck", {"type_line": "Basic Land — Plains", "produced_mana": ["W"]}),
            cardtext.Entry(1, "Island", "Deck", {"type_line": "Basic Land — Island", "produced_mana": ["U"]}),
            cardtext.Entry(1, "Mountain", "Deck", {"type_line": "Basic Land — Mountain", "produced_mana": ["R"]}),
        ]
        # Landscape: basic + constrained land types must NOT credit Mountain
        landscape_search = cardtext.land_search(
            "search your library for a basic forest, island, or swamp card, put it onto the battlefield tapped, then shuffle."
        )
        self.assertIsNotNone(landscape_search)
        self.assertEqual(cardtext._searchable_colours(landscape_search[0], lands), {"G", "U"})

        # Krosan Verge: multi-clause "a forest card and a plains card"
        verge = cardtext.land_search(
            "search your library for a forest card and a plains card, put them onto the battlefield tapped, then shuffle."
        )
        self.assertIsNotNone(verge)
        self.assertEqual(cardtext._searchable_colours(verge[0], lands), {"G", "W"})

    def test_manabox_sep_tab_and_etched_hyphen_finish(self):
        csv_text = (
            "sep=\t\n"
            "Name\tSet code\tSet name\tCollector number\tFoil\tRarity\tQuantity\tCondition\tLanguage\n"
            "Sol Ring\tCMM\tCommander Masters\t410\tetched-foil\tuncommon\t1\tnear_mint\ten\n"
        )
        parsed = manabox.parse_manabox_csv(csv_text, lookup={})
        self.assertEqual(len(parsed["items"]), 1)
        self.assertEqual(parsed["items"][0]["finish"], "etched")
        self.assertEqual(parsed["items"][0]["condition"], "near_mint")

    def test_venv_dist_packages_and_symlink_resolution(self):
        paths = ["/usr/lib/python3.14", "/usr/local/lib/python3.14/dist-packages"]
        self.assertEqual(venv._insert_at(paths), 1)
        with mock.patch.object(venv.os.path, "realpath", side_effect=lambda p: "/usr/bin"):
            self.assertEqual(venv._base_folder(), os.path.normcase("/usr/bin"))

    def test_combos_single_pass_reduce_both(self):
        export_path = self.tmp / "variants.json.gz"
        payload = {
            "timestamp": "2026-12-01T00:00:00Z",
            "version": "1.0",
            "variants": [
                {
                    "id": "c2",
                    "status": "OK",
                    "spoiler": False,
                    "requires": [],
                    "legalities": {"commander": True},
                    "uses": [
                        {"quantity": 1, "card": {"oracleId": "a", "name": "Card A"}, "zoneLocations": ["B"]},
                        {"quantity": 1, "card": {"oracleId": "b", "name": "Card B"}, "zoneLocations": ["B"]},
                    ],
                    "produces": [{"feature": {"name": "Infinite mana", "status": "S"}}],
                },
                {
                    "id": "c3",
                    "status": "OK",
                    "spoiler": False,
                    "requires": [],
                    "legalities": {"commander": True},
                    "uses": [
                        {"quantity": 1, "card": {"oracleId": "a", "name": "Card A"}, "zoneLocations": ["B"]},
                        {"quantity": 1, "card": {"oracleId": "b", "name": "Card B"}, "zoneLocations": ["B"]},
                        {"quantity": 1, "card": {"oracleId": "c", "name": "Card C"}, "zoneLocations": ["B"]},
                    ],
                    "produces": [{"feature": {"name": "Win the game", "status": "S"}}],
                },
            ],
        }
        with gzip.open(export_path, "wt", encoding="utf-8") as gz:
            json.dump(payload, gz)
        n2, n3 = combos._reduce_export_both(export_path, self.tmp / "two.json", self.tmp / "three.json", log=lambda _m: None)
        self.assertEqual((n2, n3), (1, 1))

    def test_deck_link_import_ssrf_and_redirect_guards(self):
        # _public_address blocks loopback, private, link-local, and IPv4-mapped IPv6
        for bad_ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "::ffff:169.254.169.254"):
            with self.subTest(bad_ip=bad_ip):
                self.assertFalse(deck_link_import._public_address(bad_ip))
        self.assertTrue(deck_link_import._public_address("93.184.216.34"))

        # _NoRedirects blocks HTTP redirects by returning None
        no_redir = deck_link_import._NoRedirects()
        self.assertIsNone(no_redir.redirect_request(None, None, 302, "Found", {}, "http://127.0.0.1/"))

        # _download rejects oversized responses without mocking _download itself
        fake_conn = mock.MagicMock()
        fake_conn.status = 200
        fake_conn.headers = {"Content-Length": str(deck_link_import.MAX_RESPONSE + 1)}
        fake_resp = io.BytesIO(b"x" * 10)
        fake_conn.read = fake_resp.read
        fake_conn.__enter__.return_value = fake_conn
        fake_conn.__exit__.return_value = False
        opener = mock.MagicMock()
        opener.open.return_value = fake_conn
        with (
            mock.patch.object(deck_link_import, "_check_host", return_value="93.184.216.34"),
            mock.patch.object(deck_link_import, "build_opener", return_value=opener),
        ):
            with self.assertRaises(deck_link_import.ApiError):
                deck_link_import._download("https://api2.moxfield.com/v3/decks/all/abc123")


if __name__ == "__main__":
    unittest.main()
