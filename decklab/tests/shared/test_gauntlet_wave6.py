"""Regression tests for Wave 6 Gauntlet source, schema-drift, fixing, sampling, and tags fixes."""
from __future__ import annotations

import http.client
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from decklab.lib.gauntlet import (
    catalogue,
    edhrec,
    edhrec_source,
    fixing,
    forge_source,
    precon_source,
    precons,
    sample,
    starter,
    tags,
)
from decklab.tests.shared.gauntlet_sources_support import GauntletCase, fake_limits


class TestWave6GauntletRegressions(GauntletCase):
    def test_edhrec_request_catches_incomplete_read(self):
        class BrokenResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, *_a):
                raise http.client.IncompleteRead(b'{"a":', 10)

        with mock.patch.object(edhrec, "MIN_GAP", 0), mock.patch("urllib.request.urlopen", return_value=BrokenResp()):
            with self.assertRaises(edhrec.EdhrecError):
                edhrec.get_json("commanders/year.json")

    def test_edhrec_source_validates_more_and_commander_list(self):
        bad_page = {
            "container": {
                "json_dict": {
                    "cardlists": [
                        {
                            "cardviews": [],
                            "more": "..\\..\\secret.json",
                        }
                    ]
                }
            }
        }
        rows, more = edhrec_source.parse_top(bad_page)
        self.assertEqual(rows, [])
        self.assertIsNone(more)
        with self.assertRaises(edhrec.EdhrecError):
            edhrec_source._cache_path("..\\evil.json")
        with self.assertRaises(edhrec.EdhrecError):
            edhrec_source.parse_average({"deck": {"commander": 42, "cards": {"Land": [["Island", 1]]}}})

    def test_precons_schema_drift_does_not_poison_cache_and_cools_down_by_host(self):
        cache_dir = self.tmp / "mtgjson"
        cache_dir.mkdir(parents=True, exist_ok=True)
        good_path = cache_dir / "DeckList.json"
        good_payload = json.dumps({"meta": {"date": "2026-01-01"}, "data": [{"fileName": "Ahoy_LCC", "name": "Ahoy", "code": "LCC", "type": "Commander Deck", "releaseDate": "2023-11-17"}]}).encode("utf-8")
        good_path.write_bytes(good_payload)
        precons._failed.clear()
        precons._kept.clear()
        with (
            mock.patch.object(precons, "CACHE", cache_dir),
            mock.patch.object(precons, "_fetch", return_value=b'{"meta":{},"data":[{"unexpected":1}]}'),
        ):
            with self.assertRaises(precons.PreconError):
                precons._load(cache_dir / "NewList.json", precons.LIST_URL, 0, 1024 * 1024, precons._read_deck_list)
            # Host-level cooldown blocks a different path on the same host
            self.assertIn(precons._host_key(precons.LIST_URL), precons._failed)
            with self.assertRaisesRegex(precons.PreconError, "a few minutes ago"):
                precons._load(cache_dir / "Other.json", precons.DECK_URL.format("X"), 0, 1024 * 1024, precons._read_deck_list)
        # Existing cached file was not overwritten by drifted schema
        self.assertEqual(good_path.read_bytes(), good_payload)
        precons._failed.clear()

    def test_forge_source_missing_dirs_and_catalogue_preserves_on_empty_source(self):
        with mock.patch("decklab.lib.forge.common._settings", return_value={"forge_dir": None}):
            with self.assertRaises(FileNotFoundError):
                forge_source.quest_dir()
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(FileNotFoundError):
                forge_source.constructed_decks(Path(empty))

        with (
            mock.patch.object(precons, "deck_list", return_value={"date": "2026-01-01", "decks": []}),
            mock.patch.object(precon_source, "_from_forge", return_value=[]),
        ):
            records, excluded = precon_source.decks(log=lambda *a: None)
            self.assertEqual(records, [])
            self.assertTrue(excluded)

        with mock.patch.object(catalogue, "FORGE_ROOT", self.tmp / "missing"), mock.patch.object(catalogue, "LIMITS", fake_limits()):
            saved = {"format": 1, "kind": "constructed", "built": "2026-01-01T00:00:00+00:00", "sha": "0" * 64, "decks": [{"id": "gauntlet:forge/duels/a", "title": "A", "kind": "constructed", "card_sha": "1" * 64, "tier": "medium", "identity": "R", "colours": "R", "style": {"primary": "aggro"}, "playable": True, "source": {"kind": "forge"}, "cards": {}}], "excluded": []}
            catalogue.save("constructed", saved)
            with mock.patch.object(forge_source, "constructed_decks", return_value=([], [])):
                with self.assertRaises(catalogue.GauntletError):
                    catalogue.build("constructed", log=lambda *a: None)
            self.assertEqual(catalogue.load("constructed"), saved)

    def test_fix_commander_and_fallback_entry_reject_invalid_commanders(self):
        empty = fixing.fix_commander([], [[4, "Island"]])
        self.assertFalse(empty["playable"])
        self.assertEqual(empty["cards"]["Main"], [[4, "Island"]])
        too_many = fixing.fix_commander(["Island", "Plains", "Swamp"], [[1, "Counterspell"]])
        self.assertFalse(too_many["playable"])
        self.assertTrue(any("at most 2" in p for p in too_many["problems"]))

        record = {"id": "gauntlet:precon/x", "title": "NoCmd", "kind": "commander", "tier": "precon", "commanders": [], "cards": [[100, "Wastes"]], "problems": [], "source": {"kind": "forge", "file": "x"}}
        entry = starter._fallback_entry(record, fake_limits())
        self.assertFalse(entry["playable"])
        self.assertTrue(any("at least one commander" in p for p in entry["problems"]))

    def test_is_standard_sample_distinguishes_colourless_filter(self):
        base = {
            "format": "commander",
            "size": sample.STANDARD["commander"]["size"],
            "seed": "",
            "filters": {"colours": None, "styles": None, "tiers": list(sample.STANDARD["commander"]["tiers"])},
        }
        self.assertTrue(sample.is_standard_sample(base))
        colourless = dict(base, filters={"colours": "", "styles": None, "tiers": list(sample.STANDARD["commander"]["tiers"])})
        self.assertFalse(sample.is_standard_sample(colourless))
        empty_styles = dict(base, filters={"colours": None, "styles": [], "tiers": list(sample.STANDARD["commander"]["tiers"])})
        self.assertFalse(sample.is_standard_sample(empty_styles))

    def test_tags_subtypes_preserves_multiword_time_lord(self):
        card = {"type_line": "Legendary Creature — Time Lord Doctor"}
        self.assertEqual(tags._subtypes(card), ["Time Lord", "Doctor"])


if __name__ == "__main__":
    unittest.main()
