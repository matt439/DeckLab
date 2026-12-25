"""Tests for core engine upgrades and zero-DB decoupling (companion shared layer).

Covers relocatable DECKLAB_DATA_DIR / frozen resource_root(), card index v5
fields & v4 fallback, cards.by_scryfall_id(), all 11 MTG formats in
stats.format_rules(), and zero-DB / no-psycopg module isolation.

Run from the repo root:
    python scripts/test_fixtures.py decklab.tests.simulator.test_companion_core
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest import mock

from decklab.lib import (
    card_index,
    cards,
    config,
    decks,
    stats,
)
from decklab.lib.scan import image as scan_image
from decklab.lib.scan.eval import (
    printing_footer as scan_printing_footer,
    printing_match as scan_printing_match,
)
from decklab.lib.stats import commander as stats_commander


def _card_obj(
    name,
    *,
    sid,
    oid,
    set_code="fdn",
    number="1",
    type_line="Creature — Elf",
    mana_cost="{G}",
    cmc=1.0,
    colors=("G",),
    identity=("G",),
    oracle_text="",
    legalities=None,
    prices=None,
    released_at="2024-11-15",
    power=None,
    toughness=None,
    loyalty=None,
):
    default_legal = {
        "standard": "legal",
        "pioneer": "legal",
        "modern": "legal",
        "pauper": "legal",
        "legacy": "legal",
        "vintage": "legal",
        "commander": "legal",
        "brawl": "legal",
    }
    if legalities:
        default_legal.update(legalities)
    obj = {
        "object": "card",
        "id": sid,
        "name": name,
        "layout": "normal",
        "set": set_code,
        "set_name": set_code.upper() + " Set",
        "set_type": "core",
        "collector_number": number,
        "oracle_id": oid,
        "mana_cost": mana_cost,
        "cmc": cmc,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "colors": list(colors),
        "color_identity": list(identity),
        "keywords": [],
        "produced_mana": [],
        "legalities": default_legal,
        "game_changer": False,
        "finishes": ["nonfoil", "foil"],
        "games": ["paper", "arena", "mtgo"],
        "digital": False,
        "prices": prices if prices is not None else {
            "usd": "0.50", "usd_foil": "1.25", "usd_etched": None,
            "eur": "0.42", "eur_foil": "1.10",
        },
        "image_uris": {"small": "https://cards.scryfall.io/small/front/a/a/test.jpg",
                       "normal": "https://cards.scryfall.io/normal/front/a/a/test.jpg"},
        "released_at": released_at,
        "oversized": False,
    }
    if power is not None:
        obj["power"] = power
    if toughness is not None:
        obj["toughness"] = toughness
    if loyalty is not None:
        obj["loyalty"] = loyalty
    return obj


def _build_fixture_objects():
    return [
        _card_obj("Forest", sid="11111111-1111-1111-1111-111111111111", oid="oid-forest",
                  number="281", type_line="Basic Land — Forest", mana_cost="", cmc=0.0,
                  colors=(), identity=("G",), oracle_text="({T}: Add {G}.)"),
        _card_obj("Island", sid="11111111-1111-1111-1111-111111111112", oid="oid-island",
                  number="274", type_line="Basic Land — Island", mana_cost="", cmc=0.0,
                  colors=(), identity=("U",), oracle_text="({T}: Add {U}.)"),
        _card_obj("Swamp", sid="11111111-1111-1111-1111-111111111113", oid="oid-swamp",
                  number="277", type_line="Basic Land — Swamp", mana_cost="", cmc=0.0,
                  colors=(), identity=("B",), oracle_text="({T}: Add {B}.)"),
        _card_obj("Mountain", sid="11111111-1111-1111-1111-111111111114", oid="oid-mountain",
                  number="279", type_line="Basic Land — Mountain", mana_cost="", cmc=0.0,
                  colors=(), identity=("R",), oracle_text="({T}: Add {R}.)"),
        _card_obj("Llanowar Elves", sid="22222222-2222-2222-2222-222222222221", oid="oid-elves",
                  number="227", type_line="Creature — Elf Druid", power="1", toughness="1",
                  oracle_text="{T}: Add {G}.",
                  prices={"usd": "0.25", "usd_foil": "1.77", "usd_etched": None,
                          "eur": "0.19", "eur_foil": "1.45"}),
        _card_obj("Grizzly Bears", sid="22222222-2222-2222-2222-222222222222", oid="oid-bears",
                  number="102", type_line="Creature — Bear", mana_cost="{1}{G}", cmc=2.0,
                  power="2", toughness="2",
                  prices={"usd": "0.15", "usd_foil": None, "usd_etched": None,
                          "eur": None, "eur_foil": None}),
        _card_obj("Finneas, Ace Archer", sid="33333333-3333-3333-3333-333333333331", oid="oid-finneas",
                  set_code="blb", number="212", type_line="Legendary Creature — Rabbit Archer",
                  mana_cost="{G}{W}", cmc=2.0, colors=("G", "W"), identity=("G", "W"),
                  power="2", toughness="2"),
        _card_obj("Jace, the Mind Sculptor", sid="33333333-3333-3333-3333-333333333332", oid="oid-jace",
                  set_code="wwk", number="31", type_line="Legendary Planeswalker — Jace",
                  mana_cost="{2}{U}{U}", cmc=4.0, colors=("U",), identity=("U",), loyalty="3",
                  legalities={"standard": "not_legal", "pioneer": "not_legal", "pauper": "not_legal",
                              "brawl": "legal"}),
        _card_obj("Lightning Bolt", sid="44444444-4444-4444-4444-444444444441", oid="oid-bolt",
                  set_code="m10", number="146", type_line="Instant", mana_cost="{R}", cmc=1.0,
                  colors=("R",), identity=("R",), oracle_text="Lightning Bolt deals 3 damage to any target.",
                  legalities={"standard": "not_legal", "pioneer": "not_legal", "modern": "legal",
                              "pauper": "legal", "legacy": "legal", "vintage": "legal", "brawl": "legal"}),
        _card_obj("Black Lotus", sid="44444444-4444-4444-4444-444444444442", oid="oid-lotus",
                  set_code="lea", number="232", type_line="Artifact", mana_cost="{0}", cmc=0.0,
                  colors=(), identity=(), oracle_text="{T}, Sacrifice Black Lotus: Add three mana of any one color.",
                  legalities={"standard": "not_legal", "pioneer": "not_legal", "modern": "not_legal",
                              "pauper": "not_legal", "legacy": "banned", "vintage": "restricted",
                              "commander": "banned", "brawl": "banned"}),
        _card_obj("Oko, Thief of Crowns", sid="44444444-4444-4444-4444-444444444443", oid="oid-oko",
                  set_code="eld", number="197", type_line="Legendary Planeswalker — Oko",
                  mana_cost="{1}{G}{U}", cmc=3.0, colors=("G", "U"), identity=("G", "U"), loyalty="4",
                  legalities={"standard": "banned", "pioneer": "banned", "modern": "banned",
                              "pauper": "not_legal", "legacy": "banned", "vintage": "legal",
                              "commander": "legal", "brawl": "banned"}),
        _card_obj("Relentless Rats", sid="55555555-5555-5555-5555-555555555551", oid="oid-rats",
                  set_code="m11", number="113", type_line="Creature — Rat", mana_cost="{1}{B}{B}",
                  cmc=3.0, colors=("B",), identity=("B",), power="2", toughness="2",
                  oracle_text="A deck can have any number of cards named Relentless Rats.",
                  legalities={"standard": "not_legal", "pioneer": "not_legal", "modern": "legal",
                              "pauper": "legal", "legacy": "legal", "vintage": "legal", "brawl": "not_legal"}),
        _card_obj("Seven Dwarves", sid="55555555-5555-5555-5555-555555555552", oid="oid-dwarves",
                  set_code="eld", number="141", type_line="Creature — Dwarf", mana_cost="{1}{R}",
                  cmc=2.0, colors=("R",), identity=("R",), power="2", toughness="2",
                  oracle_text="A deck can have up to seven cards named Seven Dwarves.",
                  legalities={"standard": "not_legal", "pioneer": "legal", "modern": "legal",
                              "pauper": "legal", "legacy": "legal", "vintage": "legal", "brawl": "legal"}),
    ]


def _write_fixture_index(folder, objects=None):
    cards_file = folder / "cards.jsonl"
    tags_file = folder / "tags.jsonl"
    objs = objects if objects is not None else _build_fixture_objects()
    cards_file.write_text("\n".join(json.dumps(o) for o in objs) + "\n", encoding="utf-8")
    tags_file.write_text("", encoding="utf-8")
    index = card_index.build_index(
        cards_file,
        tags_file,
        {"default_cards": "2026-12-01T00:00:00+00:00", "oracle_tags": "2026-12-01T00:00:00+00:00"},
        log=lambda *_: None,
    )
    path = folder / "index.json.gz"
    cards.write_index(index, path)
    return index, path


class TestConfigPaths(unittest.TestCase):
    def test_data_dir_honors_env_var_and_falls_back_to_data(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DECKLAB_DATA_DIR", None)
            self.assertEqual(config.data_dir(), config.DATA)
        with mock.patch.dict(os.environ, {"DECKLAB_DATA_DIR": "   "}):
            self.assertEqual(config.data_dir(), config.DATA)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        with mock.patch.dict(os.environ, {"DECKLAB_DATA_DIR": str(tmp)}):
            self.assertEqual(config.data_dir(), tmp)
            self.assertEqual(cards.bulk_path("default_cards"), tmp / "scryfall" / "default_cards.jsonl.gz")
            self.assertEqual(cards.fx_file("AUD"), tmp / "fx.json")
            self.assertEqual(cards.image_cache_path("fdn", "227", "normal"), tmp / "images" / "normal" / "fdn" / "227.jpg")

    def test_data_dir_env_sets_module_constants_on_import(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        env = {**os.environ, "DECKLAB_DATA_DIR": str(tmp)}
        code = (
            "from pathlib import Path\n"
            "from decklab.lib import config, cards\n"
            f"expected = Path({str(tmp)!r})\n"
            "assert config.DATA == expected, config.DATA\n"
            "assert config.data_dir() == expected, config.data_dir()\n"
            "assert cards.INDEX_FILE == expected / 'scryfall' / 'index.json.gz', cards.INDEX_FILE\n"
        )
        proc = subprocess.run([sys.executable, "-c", code], cwd=config.CHECKOUT, env=env,
                              capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_resource_root_returns_repo_or_meipass_when_frozen(self):
        self.assertEqual(config.resource_root(), config.REPO)
        fake_root = Path(tempfile.gettempdir()) / "decklab-frozen-bundle"
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", str(fake_root), create=True):
            self.assertEqual(config.resource_root(), fake_root)
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertEqual(config.resource_root(), config.REPO)

    def test_backwards_compatible_config_exports(self):
        for attr in ("REPO", "CHECKOUT", "DECKLAB", "DATA", "CONFIG_FILE", "USER_AGENT", "DEFAULTS", "load"):
            self.assertTrue(hasattr(config, attr), attr)
        self.assertFalse(hasattr(config, "MAGIC"))


class TestCardIndexV5(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(self._reset_cards)
        self.index, self.index_path = _write_fixture_index(self.tmp)
        cards.load(self.index_path)

    def _reset_cards(self):
        cards._index = None

    def test_v5_version_and_new_fields(self):
        self.assertEqual(card_index.INDEX_VERSION, 5)
        self.assertEqual(cards.INDEX_VERSION, 5)
        self.assertEqual(self.index["version"], 5)

        elves = cards.card("Llanowar Elves")
        self.assertEqual(elves["commander_legality"], "legal")
        self.assertEqual(elves["legalities"]["standard"], "legal")
        self.assertEqual(elves["legalities"]["vintage"], "legal")

        lotus = cards.card("Black Lotus")
        self.assertEqual(lotus["commander_legality"], "banned")
        self.assertEqual(lotus["legalities"]["vintage"], "restricted")
        self.assertEqual(lotus["legalities"]["legacy"], "banned")

        p = cards.printing("fdn", "227")
        self.assertEqual(p["id"], "22222222-2222-2222-2222-222222222221")
        self.assertEqual(p["eur"], 0.19)
        self.assertEqual(p["eur_foil"], 1.45)

        bears_p = cards.printing("fdn", "102")
        self.assertIsNone(bears_p["eur"])
        self.assertIsNone(bears_p["eur_foil"])

    def test_by_scryfall_id_lookup_and_reload_invalidation(self):
        hit = cards.by_scryfall_id("22222222-2222-2222-2222-222222222221")
        self.assertIsNotNone(hit)
        set_code, number, printing_dict = hit
        self.assertEqual((set_code, number), ("fdn", "227"))
        self.assertEqual(printing_dict["name"], "Llanowar Elves")
        self.assertEqual(printing_dict["set"], "fdn")
        self.assertEqual(printing_dict["collector_number"], "227")
        self.assertEqual(printing_dict["eur"], 0.19)

        # Case-insensitive and whitespace-trimmed lookup; invalid/missing returns None.
        upper_hit = cards.by_scryfall_id("  22222222-2222-2222-2222-222222222221  ".upper())
        self.assertEqual(upper_hit[:2], ("fdn", "227"))
        self.assertIsNone(cards.by_scryfall_id("00000000-0000-0000-0000-000000000000"))
        self.assertIsNone(cards.by_scryfall_id(""))
        self.assertIsNone(cards.by_scryfall_id(None))

        # Reloading a different index clears the lazy reverse index cleanly.
        alt_dir = self.tmp / "alt"
        alt_dir.mkdir()
        alt_obj = _card_obj("Forest", sid="99999999-9999-9999-9999-999999999999", oid="oid-forest",
                            set_code="m21", number="313", type_line="Basic Land — Forest",
                            mana_cost="", cmc=0.0, colors=(), identity=("G",))
        _, alt_path = _write_fixture_index(alt_dir, [alt_obj])
        cards.load(alt_path)
        self.assertIsNone(cards.by_scryfall_id("22222222-2222-2222-2222-222222222221"))
        reloaded_hit = cards.by_scryfall_id("99999999-9999-9999-9999-999999999999")
        self.assertIsNotNone(reloaded_hit)
        self.assertEqual(reloaded_hit[:2], ("m21", "313"))

    def test_v4_index_loads_gracefully_and_v3_is_refused(self):
        v4 = copy.deepcopy(self.index)
        v4["version"] = 4
        for card_entry in v4["cards"].values():
            card_entry.pop("legalities", None)
        for nums in v4["printings"].values():
            for p_entry in nums.values():
                for field in ("id", "eur", "eur_foil"):
                    p_entry.pop(field, None)
        v4_path = self.tmp / "v4.json.gz"
        cards.write_index(v4, v4_path)
        cards.load(v4_path)
        self.assertEqual(cards.card("Llanowar Elves")["commander_legality"], "legal")
        self.assertIsNone(cards.printing("fdn", "227").get("id"))
        self.assertIsNone(cards.by_scryfall_id("22222222-2222-2222-2222-222222222221"))

        v3 = copy.deepcopy(v4)
        v3["version"] = 3
        v3_path = self.tmp / "v3.json.gz"
        cards.write_index(v3, v3_path)
        with self.assertRaisesRegex(RuntimeError, "older index format"):
            cards.load(v3_path)


class TestFormatRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.index, cls.index_path = _write_fixture_index(cls.tmp)
        cards.load(cls.index_path)
        cls._patches = [
            mock.patch.object(stats_commander, "TAG_FILE", cls.tmp / "no-tags.jsonl"),
            mock.patch.object(stats_commander, "COMBO_FILE", cls.tmp / "no-combos.json"),
            mock.patch.object(stats_commander, "OFFICIAL_FILE", cls.tmp / "no-official.json"),
        ]
        for p in cls._patches:
            p.start()

    @classmethod
    def tearDownClass(cls):
        for p in cls._patches:
            p.stop()
        cards._index = None
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        cards.load(self.index_path)

    def check(self, text, fmt, check_legality=True):
        result = stats.format_rules(decks.parse_decklist(text), fmt, check_legality=check_legality)
        json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["problems"]), len(result["problem_cards"]))
        self.assertEqual(result["legal"], not result["problems"])
        self.assertEqual(result["format"], fmt.strip().lower())
        return result

    def test_supported_formats_and_unknown_format(self):
        self.assertEqual(
            stats.SUPPORTED_FORMATS,
            ("commander", "standard", "pioneer", "modern", "pauper", "legacy",
             "vintage", "brawl", "limited", "cube", "casual"),
        )
        with self.assertRaises(ValueError):
            stats.format_rules({}, "alchemy")
        with self.assertRaises(ValueError):
            stats.format_rules({}, None)

    def test_commander_format(self):
        legal = self.check("Commander\n1 Finneas, Ace Archer\n\nDeck\n1 Llanowar Elves\n98 Forest\n", "commander")
        self.assertTrue(legal["legal"], legal["problems"])
        self.assertEqual(legal["kind"], "commander")
        self.assertIsNotNone(legal["commander"])

        banned = self.check("Commander\n1 Finneas, Ace Archer\n\nDeck\n1 Black Lotus\n98 Forest\n", "commander")
        self.assertFalse(banned["legal"])
        self.assertTrue(any("Banned in Commander" in p for p in banned["problems"]))

        unchecked = self.check("Commander\n1 Finneas, Ace Archer\n\nDeck\n1 Black Lotus\n98 Forest\n",
                               "commander", check_legality=False)
        self.assertTrue(unchecked["legal"], unchecked["problems"])

    def test_brawl_accepts_60_and_100_and_planeswalker_commander(self):
        brawl_60 = self.check("Commander\n1 Jace, the Mind Sculptor\n\nDeck\n59 Island\n", "brawl")
        self.assertTrue(brawl_60["legal"], brawl_60["problems"])
        self.assertEqual(brawl_60["kind"], "commander")
        self.assertEqual(brawl_60["commander"]["commanders"], ["Jace, the Mind Sculptor"])

        brawl_100 = self.check("Commander\n1 Finneas, Ace Archer\n\nDeck\n1 Llanowar Elves\n98 Forest\n", "brawl")
        self.assertTrue(brawl_100["legal"], brawl_100["problems"])

        bad_size = self.check("Commander\n1 Finneas, Ace Archer\n\nDeck\n74 Forest\n", "brawl")
        self.assertFalse(bad_size["legal"])
        self.assertTrue(any("60 (Standard Brawl) or 100 (Historic Brawl)" in p for p in bad_size["problems"]))

        bad_brawl = self.check(
            "Commander\n1 Grizzly Bears\n\nDeck\n2 Llanowar Elves\n1 Lightning Bolt\n1 Oko, Thief of Crowns\n55 Forest\n",
            "brawl",
        )
        self.assertFalse(bad_brawl["legal"])
        joined = " | ".join(bad_brawl["problems"])
        self.assertIn("can't be a Brawl commander", joined)
        self.assertIn("2 copies of Llanowar Elves", joined)
        self.assertIn("outside the commander's colour identity", joined)
        self.assertIn("Banned in Standard Brawl: Oko, Thief of Crowns", joined)

        unchecked = self.check("Commander\n1 Finneas, Ace Archer\n\nDeck\n1 Black Lotus\n58 Forest\n",
                               "brawl", check_legality=False)
        self.assertTrue(unchecked["legal"], unchecked["problems"])

    def test_sixty_card_formats_size_sideboard_copies_and_legality(self):
        good_standard = "Deck\n4 Llanowar Elves\n4 Grizzly Bears\n52 Forest\n\nSideboard\n15 Forest\n"
        for fmt in ("standard", "pioneer", "modern", "pauper", "legacy", "vintage"):
            with self.subTest(fmt=fmt):
                res = self.check(good_standard, fmt)
                self.assertTrue(res["legal"], res["problems"])
                self.assertEqual(res["kind"], "constructed")
                self.assertIsNone(res["commander"])

        # Sideboard > 15 rejected
        big_sb = self.check("Deck\n60 Forest\n\nSideboard\n16 Forest\n", "standard")
        self.assertFalse(big_sb["legal"])
        self.assertTrue(any("16 sideboard cards" in p for p in big_sb["problems"]))

        # Main < 60 rejected
        short = self.check("Deck\n59 Forest\n", "modern")
        self.assertFalse(short["legal"])
        self.assertTrue(any("at least 60" in p for p in short["problems"]))

        # >4 copies across deck + sideboard rejected; Relentless Rats & Seven Dwarves respected
        copies = self.check(
            "Deck\n3 Llanowar Elves\n20 Relentless Rats\n8 Seven Dwarves\n29 Forest\n\nSideboard\n2 Llanowar Elves\n",
            "modern",
        )
        self.assertFalse(copies["legal"])
        self.assertIn("5 copies of Llanowar Elves (deck and sideboard together); a Modern deck can have at most 4.",
                      copies["problems"])
        self.assertIn("8 copies of Seven Dwarves; a Modern deck can have at most 7.", copies["problems"])
        self.assertFalse(any("Relentless Rats" in p for p in copies["problems"]))

        # Banned & not_legal rejection per format
        std_bad = self.check("Deck\n1 Oko, Thief of Crowns\n1 Lightning Bolt\n58 Forest\n", "standard")
        self.assertFalse(std_bad["legal"])
        self.assertIn("Banned in Standard: Oko, Thief of Crowns.", std_bad["problems"])
        self.assertIn("Not legal in Standard: Lightning Bolt.", std_bad["problems"])

        pauper_bad = self.check("Deck\n1 Jace, the Mind Sculptor\n59 Island\n", "pauper")
        self.assertFalse(pauper_bad["legal"])
        self.assertIn("Not legal in Pauper: Jace, the Mind Sculptor.", pauper_bad["problems"])

        pioneer_bad = self.check("Deck\n1 Oko, Thief of Crowns\n1 Lightning Bolt\n58 Forest\n", "pioneer")
        self.assertFalse(pioneer_bad["legal"])
        self.assertIn("Banned in Pioneer: Oko, Thief of Crowns.", pioneer_bad["problems"])
        self.assertIn("Not legal in Pioneer: Lightning Bolt.", pioneer_bad["problems"])

        legacy_bad = self.check("Deck\n1 Black Lotus\n59 Forest\n", "legacy")
        self.assertFalse(legacy_bad["legal"])
        self.assertIn("Banned in Legacy: Black Lotus.", legacy_bad["problems"])

        # check_legality=False ignores banlist/not_legal while still enforcing size, sideboard & 4-of
        bypass = self.check("Deck\n1 Oko, Thief of Crowns\n1 Black Lotus\n58 Forest\n",
                            "standard", check_legality=False)
        self.assertTrue(bypass["legal"], bypass["problems"])
        bypass_5 = self.check("Deck\n5 Black Lotus\n55 Forest\n", "standard", check_legality=False)
        self.assertFalse(bypass_5["legal"])
        self.assertTrue(any("5 copies of Black Lotus" in p for p in bypass_5["problems"]))

    def test_vintage_restricted_limit_is_one(self):
        one_lotus = self.check("Deck\n1 Black Lotus\n59 Forest\n", "vintage")
        self.assertTrue(one_lotus["legal"], one_lotus["problems"])

        two_lotus = self.check("Deck\n1 Black Lotus\n59 Forest\n\nSideboard\n1 Black Lotus\n", "vintage")
        self.assertFalse(two_lotus["legal"])
        self.assertEqual(
            two_lotus["problems"],
            ["2 copies of Black Lotus (deck and sideboard together); it is restricted to 1 copy in Vintage."],
        )
        self.assertEqual(two_lotus["problem_cards"], [["Black Lotus"]])

        # check_legality=False disables restricted-list capping (normal 4-of applies)
        unchecked = self.check("Deck\n2 Black Lotus\n58 Forest\n", "vintage", check_legality=False)
        self.assertTrue(unchecked["legal"], unchecked["problems"])

    def test_limited_cube_and_casual_formats(self):
        for fmt in ("limited", "cube"):
            with self.subTest(fmt=fmt):
                ok = self.check("Deck\n6 Llanowar Elves\n4 Black Lotus\n30 Forest\n\nSideboard\n25 Forest\n", fmt)
                self.assertTrue(ok["legal"], ok["problems"])
                too_small = self.check("Deck\n39 Forest\n", fmt)
                self.assertFalse(too_small["legal"])
                self.assertTrue(any("at least 40" in p for p in too_small["problems"]))

        casual_ok = self.check("Deck\n4 Black Lotus\n56 Forest\n\nSideboard\n20 Forest\n", "casual")
        self.assertTrue(casual_ok["legal"], casual_ok["problems"])
        casual_bad = self.check("Deck\n5 Llanowar Elves\n50 Forest\n", "casual")
        self.assertFalse(casual_bad["legal"])
        self.assertEqual(casual_bad["problems"],
                         stats.deck_rules(decks.parse_decklist("Deck\n5 Llanowar Elves\n50 Forest\n"),
                                          "constructed")["problems"])

    def test_v4_index_warns_gracefully_without_false_illegality(self):
        v4 = copy.deepcopy(self.index)
        v4["version"] = 4
        for entry in v4["cards"].values():
            entry.pop("legalities", None)
        v4_path = self.tmp / "v4_formats.json.gz"
        cards.write_index(v4, v4_path)
        cards.load(v4_path)
        res = self.check("Deck\n4 Black Lotus\n56 Forest\n", "modern", check_legality=True)
        self.assertTrue(res["legal"], res["problems"])
        self.assertTrue(any("predates v5 format legalities" in w for w in res["warnings"]), res["warnings"])


class TestZeroDbDecoupling(unittest.TestCase):
    def test_max_image_matches_scan_image_exactly(self):
        self.assertEqual(scan_printing_footer.MAX_IMAGE, scan_image.MAX_IMAGE)
        self.assertEqual(scan_printing_match.MAX_IMAGE, scan_image.MAX_IMAGE)

    def test_inlined_image_sniff_and_dimensions(self):
        from PIL import Image
        for fmt, ext in (("PNG", "png"), ("JPEG", "jpg")):
            buf = BytesIO()
            Image.new("RGB", (320, 240), (10, 20, 30)).save(buf, format=fmt)
            raw = buf.getvalue()
            self.assertEqual(scan_printing_match.sniff_image(raw), ext)
            self.assertEqual(scan_printing_match.image_dimensions(raw, ext), (320, 240))
            self.assertEqual(scan_printing_footer._sniff_image(raw), ext)
            self.assertEqual(scan_printing_footer._image_dimensions(raw, ext), (320, 240))

    def test_scanner_modules_have_no_inventory_or_accessory_fetch_imports(self):
        import ast

        targets = (
            "scan/eval/printing_footer.py",
            "scan/eval/printing_match.py",
        )
        lib_dir = config.CHECKOUT / "decklab" / "lib"
        for filename in targets:
            tree = ast.parse((lib_dir / filename).read_text(encoding="utf-8"), filename=filename)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            "inventory" in alias.name or "accessory_fetch" in alias.name,
                            f"{filename} still imports {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    names = [alias.name for alias in node.names]
                    self.assertFalse(
                        "inventory" in mod or "accessory_fetch" in mod
                        or any(n in ("inventory", "accessory_fetch") for n in names),
                        f"{filename} still imports from {mod}: {names}",
                    )

    def test_scan_core_never_imports_eval_and_pwa_builder_avoids_eval(self):
        import ast

        scan_dir = config.CHECKOUT / "decklab" / "lib" / "scan"
        for path in sorted(scan_dir.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(".eval", alias.name, f"{path.name} imports eval: {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    names = [alias.name for alias in node.names]
                    self.assertFalse(
                        mod == "eval" or mod.startswith("eval.") or ".eval" in mod or "eval" in names,
                        f"{path.name} imports eval via {mod}: {names}",
                    )
        code = (
            "import sys\n"
            "import scripts.build_scanner_pwa_assets\n"
            "leaked = [m for m in sys.modules if m == 'decklab.lib.scan.eval' or m.startswith('decklab.lib.scan.eval.')]\n"
            "assert not leaked, f'PWA builder imported eval modules: {leaked}'\n"
        )
        proc = subprocess.run([sys.executable, "-c", code], cwd=config.CHECKOUT,
                              capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_core_and_scan_modules_import_with_psycopg_blocked(self):
        code = """
import importlib, pathlib, sys
for blocked in ("psycopg", "psycopg_pool", "psycopg_binary"):
    sys.modules[blocked] = None

# 1. Pure zero-DB modules must not import decklab.db, inventory, or accessory_fetch at all.
pure = (
    "decklab.lib.config",
    "decklab.lib.card_index",
    "decklab.lib.cards",
    "decklab.lib.stats",
    "decklab.lib.stats.formats",
    "decklab.lib.scan",
    "decklab.lib.scan.eval.ocr",
    "decklab.lib.scan.eval.printing_match",
)
for mod in pure:
    importlib.import_module(mod)

leaked = [m for m in sorted(sys.modules)
          if m == "decklab.lib.accessory_fetch" or m == "decklab.lib.inventory"
          or m.startswith("decklab.lib.inventory.") or m.startswith("decklab.db")]
assert not leaked, f"Unexpected DB/inventory/accessory_fetch imports: {leaked}"

# 2. All remaining core + decklab.lib.scan modules must still import cleanly with psycopg blocked.
extra = [
    "decklab.lib.scan.eval.printing_footer",
]
extra += ["decklab.lib.scan." + p.stem for p in sorted(pathlib.Path("decklab/lib/scan").glob("*.py")) if p.stem != "__init__"]
extra += ["decklab.lib.scan.eval." + p.stem for p in sorted(pathlib.Path("decklab/lib/scan/eval").glob("*.py")) if p.stem != "__init__"]
for mod in dict.fromkeys(extra):
    importlib.import_module(mod)
assert "decklab.db" not in sys.modules
"""
        proc = subprocess.run([sys.executable, "-c", code], cwd=config.CHECKOUT,
                              capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
