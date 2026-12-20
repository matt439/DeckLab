"""Tests for decklab.lib.cards. No network: everything runs on the fixture files.

fixtures/default_cards.jsonl holds real Scryfall objects trimmed to the fields
the index uses, including a Llanowar Elves token listed before the real card,
an Un-set Pick Your Poison listed before the real one, a split card, a
transform card, an adventure, a modal double-faced card, a flip card, a
reversible printing, a digital-only card, a card with no USD price, a card
printed only in etched foil (Abaddon the Despoiler) and two versions of the
Un-set Very Cryptic Command (49d listed before 49a). The Llanowar Elves prices
are made up so the cheapest printing is known: its digital, memorabilia and
foil-only printings are cheaper than m19 and must be skipped.
fixtures/oracle_tags.jsonl is a made-up tag tree that uses real slugs; it has
no lifegain tag, to check a missing tag is only a warning.
fixtures/tokens_cards.jsonl (made by a one-off script from the 2026-10-07 bulk
file) holds real objects with their ids and all_parts
links: cards that make tokens, emblems and reminders, the objects they link
to, Hornet Queen also in a printing without links, Gala Greeters and Kaya
the Inexorable linking to printings not in the file (one Treasure fits; two
Spirits do), Role, checklist, dungeon, minigame and memorabilia objects. One
link is made up: Scryfall no longer links Llanowar Elves to its own token
printing (ttsr 12), so the fixture's fdn 227 does, for the self-name rule.

Run from the repo root: python scripts/test_fixtures.py
"""
import gzip
import http.client
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from decklab.lib import card_index, cards
from decklab.lib.config import USER_AGENT

FIXTURES = Path(__file__).parent.parent / "fixtures"
CARDS_FILE = FIXTURES / "default_cards.jsonl"
TAGS_FILE = FIXTURES / "oracle_tags.jsonl"
TOKENS_FILE = FIXTURES / "tokens_cards.jsonl"
BULK_DATES = {"default_cards": "2026-09-28T21:05:39.249+00:00",
              "oracle_tags": "2026-09-28T21:00:42.364+00:00"}

LLANOWAR = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
LLANOWAR_TOKEN = "eaddc7cf-5d58-422a-ba00-6708dee2d853"
PICK_YOUR_POISON = "9af4a832-d634-47aa-91ed-79d44fe08864"
RABBIT = "fee35fc4-a5b5-4c2c-8c6a-62dad166ea72"
MONARCH = "7c934091-1bc7-4458-acef-fdac62ec3df1"
THE_RING = "98737456-ac2a-420d-aa0e-778ba3a22cec"
TREASURE = "3c549374-6c37-42e0-8d88-a8555d46732d"


class FixtureIndex(unittest.TestCase):
    """Builds the fixture index, writes it and loads it back with cards.load()."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.log = []
        cls.index = cards.build_index(CARDS_FILE, TAGS_FILE, BULK_DATES, log=cls.log.append)
        cards.write_index(cls.index, cls.tmp / "index.json.gz")
        cards.load(cls.tmp / "index.json.gz")

    @classmethod
    def tearDownClass(cls):
        cards._index = None
        shutil.rmtree(cls.tmp, ignore_errors=True)


class TestIndex(FixtureIndex):
    def test_token_doesnt_shadow_real_card(self):
        elves = cards.card("Llanowar Elves")
        self.assertEqual(elves["oracle_id"], LLANOWAR)
        self.assertEqual(elves["type_line"], "Creature — Elf Druid")
        # The token keeps its printing, so a (set, number) lookup still works.
        token = cards.printing("ttsr", "12")
        self.assertEqual(token["oracle_id"], LLANOWAR_TOKEN)
        self.assertNotIn(["ttsr", "12"], elves["printings"])

    def test_shared_name_goes_to_the_real_card(self):
        poison = cards.card("Pick Your Poison")
        self.assertEqual(poison["oracle_id"], PICK_YOUR_POISON)
        self.assertEqual(poison["printings"], [["mkm", "170"]])   # not the Un-set cmb2 card

    def test_reversible_printing_links_to_card_without_a_name(self):
        self.assertIsNone(cards.card("Ghalta, Primal Hunger // Ghalta, Primal Hunger"))
        self.assertIn(["sld", "1124"], cards.card("Ghalta, Primal Hunger")["printings"])

    def test_card_fields(self):
        elves = cards.card("Llanowar Elves")
        self.assertEqual(elves["mana_cost"], "{G}")
        self.assertEqual(elves["cmc"], 1.0)
        self.assertEqual(elves["color_identity"], ["G"])
        self.assertEqual(elves["produced_mana"], ["G"])
        self.assertEqual((elves["power"], elves["toughness"]), ("1", "1"))
        self.assertEqual(elves["commander_legality"], "legal")
        self.assertFalse(elves["game_changer"])
        self.assertNotIn("game_changer_category", elves)
        self.assertTrue(elves["paper"])
        self.assertNotIn("faces", elves)
        dates = [cards.printing(s, n)["released_at"] for s, n in elves["printings"]]
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertEqual(len(dates), 5)

    def test_game_changer_category_indexing(self):
        from decklab.lib import card_index
        base = {"name": "Ancient Tomb", "oracle_id": "oid-1", "layout": "normal",
                "type_line": "Land", "oracle_text": "", "legalities": {"commander": "legal"}}
        kept = card_index._card_entry({**base, "game_changer": True, "game_changer_category": " FastMana "})
        self.assertEqual(kept["game_changer_category"], "fastmana")
        for extra in ({"game_changer": False, "game_changer_category": "fastmana"},
                      {"game_changer": True, "game_changer_category": "   "},
                      {"game_changer": True, "game_changer_category": None},
                      {"game_changer": True}):
            self.assertNotIn("game_changer_category", card_index._card_entry({**base, **extra}))

    def test_split_card(self):
        fire_ice = cards.card("Fire // Ice")
        self.assertEqual(fire_ice["mana_cost"], "{1}{R} // {1}{U}")
        self.assertEqual([f["name"] for f in fire_ice["faces"]], ["Fire", "Ice"])
        self.assertIn("Draw a card", fire_ice["faces"][1]["oracle_text"])

    def test_transform_card_uses_front_face(self):
        delver = cards.card("Delver of Secrets // Insectile Aberration")
        self.assertEqual(delver["mana_cost"], "{U}")
        self.assertEqual(delver["type_line"], "Creature — Human Wizard")
        self.assertEqual(delver["colors"], ["U"])
        self.assertEqual((delver["power"], delver["toughness"]), ("1", "1"))
        self.assertEqual(delver["faces"][1]["name"], "Insectile Aberration")
        self.assertEqual(delver["faces"][1]["power"], "3")
        self.assertIn("\n//\nFlying", delver["oracle_text"])

    def test_other_multi_face_cards_use_the_front_face(self):
        # Scryfall's top-level fields join both faces; in the library these
        # cards are only their front face (a split card is both halves).
        expected = {
            "Murderous Rider // Swift End": ("Creature — Zombie Knight", "{1}{B}{B}", 3.0),       # adventure
            "Emeria's Call // Emeria, Shattered Skyclave": ("Sorcery", "{4}{W}{W}{W}", 7.0),       # modal DFC
            "Bushi Tenderfoot // Kenzo the Hardhearted": ("Creature — Human Soldier", "{W}", 1.0),  # flip
        }
        for name, (type_line, mana_cost, cmc) in expected.items():
            card = cards.card(name)
            self.assertEqual((card["type_line"], card["mana_cost"], card["cmc"]), (type_line, mana_cost, cmc))
            self.assertEqual(len(card["faces"]), 2)
        self.assertEqual(cards.card("Emeria's Call // Emeria, Shattered Skyclave")["faces"][1]["type_line"],
                         "Land")
        self.assertEqual(cards.card("Fire // Ice")["type_line"], "Instant // Instant")

    def test_digital_only_card(self):
        self.assertFalse(cards.card("Oracle of the Alpha")["paper"])

    def test_printing_lookup(self):
        p = cards.printing("FDN", 227)
        self.assertEqual((p["set"], p["collector_number"], p["name"]), ("fdn", "227", "Llanowar Elves"))
        self.assertEqual((p["usd"], p["usd_foil"], p["usd_etched"]), (0.25, 1.77, None))
        self.assertEqual(p["finishes"], ["nonfoil", "foil"])
        self.assertIn("/small/", p["image_small"])
        self.assertIsNone(cards.printing("fdn", "9999"))
        self.assertIsNone(cards.printing("zzz", "1"))
        self.assertEqual(cards.printing("pdmu", "1★")["usd_foil"], 0.03)

    def test_double_faced_printing_image_is_front_face(self):
        self.assertIn("/normal/front/", cards.printing("isd", "51")["image_normal"])

    def test_printings_of_a_card(self):
        keys = [(p["set"], p["collector_number"]) for p in cards.printings("fire")]
        self.assertEqual(keys, [("apc", "128")])

    def test_game_changers(self):
        self.assertEqual(cards.game_changers(), ["Rhystic Study"])

    def test_dates(self):
        self.assertEqual(cards.price_date(), "2026-09-28")
        self.assertEqual(cards.info()["bulk"], BULK_DATES)

    def test_loaded_index_matches_built_one(self):
        self.assertEqual(cards.card("Fire // Ice"), self.index["cards"]["Fire // Ice"])


class TestVariants(FixtureIndex):
    """Un-set cards printed in several versions under one name."""

    def test_the_name_goes_to_the_lowest_collector_number(self):
        # 49d comes first in the file; the choice mustn't depend on that.
        vcc = cards.card("Very Cryptic Command")
        self.assertEqual(vcc["printings"], [["ust", "49a"]])

    def test_printing_card_finds_each_version(self):
        a, d = cards.printing_card("ust", "49a"), cards.printing_card("UST", "49d")
        self.assertIs(a, cards.card("Very Cryptic Command"))
        self.assertEqual(d["name"], "Very Cryptic Command")
        self.assertNotEqual(d["oracle_id"], a["oracle_id"])
        self.assertEqual(d["printings"], [["ust", "49d"]])
        self.assertEqual(d["oracle_id"], cards.printing("ust", "49d")["oracle_id"])

    def test_printing_card_for_ordinary_printings(self):
        self.assertIs(cards.printing_card("fdn", "227"), cards.card("Llanowar Elves"))
        self.assertIs(cards.printing_card("sld", "1124"), cards.card("Ghalta, Primal Hunger"))   # reversible
        self.assertIsNone(cards.printing_card("ttsr", "12"))      # a token, not a deck card
        self.assertIsNone(cards.printing_card("zzz", "1"))


class TokenIndexTests(unittest.TestCase):
    """The token table and what each card makes, built from fixtures/tokens_cards.jsonl."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.log = []
        cls.index = cards.build_index(TOKENS_FILE, TAGS_FILE, BULK_DATES, log=cls.log.append)
        cards.write_index(cls.index, cls.tmp / "index.json.gz")
        cards.load(cls.tmp / "index.json.gz")

    @classmethod
    def tearDownClass(cls):
        cards._index = None
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def makes(self, name):
        """[(token name, P/T, colours, kind)] a card makes, and its unresolved names."""
        found, unresolved = cards.tokens_for(name)
        return sorted((t["name"], f"{t['power']}/{t['toughness']}", "".join(t["colors"]), t["kind"])
                      for t in found), unresolved

    def test_a_card_and_what_it_makes(self):
        found, unresolved = cards.tokens_for("hare apparent")       # any name resolve() takes
        self.assertEqual(unresolved, [])
        [rabbit] = found
        self.assertEqual(rabbit["id"], RABBIT)
        self.assertEqual({k: rabbit[k] for k in ("name", "kind", "layout", "type_line", "power", "toughness",
                                                 "colors", "keywords", "faces", "face_names", "image")},
                         {"name": "Rabbit", "kind": "token", "layout": "token",
                          "type_line": "Token Creature — Rabbit", "power": "1", "toughness": "1",
                          "colors": ["W"], "keywords": [], "faces": [], "face_names": ["Rabbit"],
                          "image": ["tfdn", "5"]})
        self.assertEqual(rabbit["printings"], [["tfdn", "5"]])
        self.assertEqual(cards.card("Hare Apparent")["tokens"], [RABBIT])
        self.assertEqual(cards.tokens_for("Not A Card"), ([], []))
        self.assertEqual(cards.tokens_for("Delver of Secrets"), ([], []))     # makes nothing
        self.assertNotIn("tokens", cards.card("Delver of Secrets // Insectile Aberration"))

    def test_tokens_emblems_and_reminders(self):
        self.assertEqual(self.makes("Court of Grace"),
                         ([("Angel", "4/4", "W", "token"), ("Spirit", "1/1", "W", "token"),
                           ("The Monarch", "None/None", "", "reminder")], []))
        self.assertEqual(self.makes("Elspeth, Sun's Champion"),
                         ([("Elspeth, Sun's Champion Emblem", "None/None", "", "emblem"),
                           ("Soldier", "1/1", "W", "token")], []))
        self.assertEqual([name for name, *_ in self.makes("Shortcut Seeker")[0]],
                         ["Dungeon of the Mad Mage", "Lost Mine of Phandelver", "Tomb of Annihilation"])
        self.assertEqual({t["kind"] for t in cards.tokens_for("Shortcut Seeker")[0]}, {"reminder"})
        self.assertEqual(cards.token(TREASURE)["text"], "{T}, Sacrifice this token: Add one mana of any color.")
        self.assertEqual(cards.token("Wicked // Cursed"), None)          # keyed by oracle id only

    def test_a_double_faced_reminder(self):
        [ring] = cards.tokens_for("Galadriel, Elven-Queen")[0]
        self.assertEqual((ring["id"], ring["kind"], ring["type_line"]), (THE_RING, "reminder", "Emblem // Card"))
        self.assertEqual(ring["face_names"], ["The Ring", "The Ring Tempts You"])
        self.assertEqual([(f["name"], f["type_line"]) for f in ring["faces"]],
                         [("The Ring", "Emblem"), ("The Ring Tempts You", "Card")])

    def test_tokens_with_the_same_name_stay_apart(self):
        self.assertEqual(self.makes("Gisa, the Hellraiser")[0], [("Zombie Rogue", "2/2", "BU", "token")])
        self.assertEqual(self.makes("Army of the Damned")[0], [("Zombie", "2/2", "B", "token")])
        # Mitotic Slime makes two different Oozes; the Cats of Prideful Parent and
        # Regal Caracal differ by lifelink.
        self.assertEqual(self.makes("Mitotic Slime")[0], [("Ooze", "1/1", "G", "token"), ("Ooze", "2/2", "G", "token")])
        parent, = cards.tokens_for("Prideful Parent")[0]
        caracal, = cards.tokens_for("Regal Caracal")[0]
        self.assertNotEqual(parent["id"], caracal["id"])
        self.assertEqual((parent["keywords"], caracal["keywords"]), ([], ["Lifelink"]))

    def test_links_are_unioned_across_printings(self):
        # One Hornet Queen printing has no links; the card still makes its Insect.
        lines = [json.loads(line) for line in TOKENS_FILE.read_text(encoding="utf-8").splitlines()]
        queens = [o for o in lines if o["name"] == "Hornet Queen"]
        self.assertEqual(sorted(bool(o.get("all_parts")) for o in queens), [False, True])
        self.assertEqual(len(cards.card("Hornet Queen")["printings"]), 2)
        [insect] = cards.tokens_for("Hornet Queen")[0]
        self.assertEqual((insect["name"], insect["keywords"]), ("Insect", ["Deathtouch", "Flying"]))

    def test_a_cards_own_token_printing_isnt_something_it_makes(self):
        self.assertEqual(cards.tokens_for("Llanowar Elves"), ([], []))
        # ...unless it makes tokens: Coruscation Mage's offspring is a token named after it.
        self.assertEqual(self.makes("Coruscation Mage")[0], [("Coruscation Mage", "1/1", "R", "token")])
        self.assertEqual(cards.tokens_for("Coruscation Mage")[0][0]["type_line"], "Token Creature — Otter Wizard")

    def test_helpers_checklists_and_real_cards_are_dropped(self):
        self.assertEqual(cards.tokens_for("Brazen Borrower"), ([], []))       # On an Adventure: a helper
        self.assertEqual(cards.token_faces_at("thob", "15")[1], ["On an Adventure"])
        self.assertEqual(cards.token(cards.token_faces_at("thob", "15")[0])["kind"], "helper")
        self.assertIsNone(cards.token_faces_at("tisd", "13"))                 # Innistrad Checklist
        self.assertIsNone(cards.token_face("Innistrad Checklist"))
        # Links to real cards (Hare Apparent's link to itself, Llanowar Elves'
        # to Marwyn's Kindred) match no token and are only counted.
        self.assertTrue(any("matched no token" in line for line in self.log), self.log)

    def test_memorabilia_and_minigames_arent_tokens(self):
        self.assertIsNone(cards.token_faces_at("fj22", "36"))      # the Jumpstart front card named Treasure
        self.assertIsNone(cards.token_faces_at("mkhm", "2"))       # Booster Blitz, a minigame
        self.assertIsNone(cards.token_faces_at("ptc", "0"))        # a blank memorabilia card
        names = cards.token_face_names()
        self.assertNotIn("Booster Blitz", names)
        self.assertNotIn("Blank Card", names)
        self.assertEqual(cards.token_faces_at("tmh2", "21"), (TREASURE, ["Treasure"]))

    def test_role_printed_as_a_flip_card_is_a_token_not_a_card(self):
        self.assertIsNone(cards.card("Wicked // Cursed"))
        self.assertIsNone(cards.resolve("Wicked"))
        oracle_id, faces = cards.token_faces_at("plst", "TWOE-17")
        self.assertEqual(faces, ["Wicked", "Cursed"])
        self.assertEqual(cards.token(oracle_id)["kind"], "token")
        self.assertEqual(cards.token_face("WICKED"), "Wicked")

    def test_the_representative_printing(self):
        # The newest token set's paper printing with a picture wins over a newer Secret Lair one.
        treasure = cards.token(TREASURE)
        self.assertEqual(treasure["image"], ["tblb", "29"])          # the newest token set
        self.assertEqual(treasure["printings"], [["sld", "2820"], ["tblb", "29"], ["tmh2", "21"]])   # newest first
        copy = cards.tokens_for("Gandalf, Westward Voyager")[0][0]
        self.assertEqual((copy["name"], copy["image"]), ("Copy", ["tmsc", "17"]))      # not The List's

    def test_a_link_to_another_printing_falls_back_to_name_and_type(self):
        # Gala Greeters links a Treasure printing that isn't in the data; one token fits.
        self.assertEqual([t["id"] for t in cards.tokens_for("Gala Greeters")[0]], [TREASURE])
        # Kaya links a Spirit that isn't in the data either, and two Spirits fit:
        # Deck Lab doesn't guess.
        self.assertEqual(cards.tokens_for("Kaya the Inexorable"), ([], ["Spirit"]))
        self.assertEqual(cards.card("Kaya the Inexorable")["token_names"], ["Spirit"])
        self.assertNotIn("tokens", cards.card("Kaya the Inexorable"))

    def test_face_names_fold(self):
        self.assertEqual(cards.token_face("the ring tempts you"), "The Ring Tempts You")
        self.assertEqual(cards.token_face("THE RING//the ring tempts you"), "The Ring // The Ring Tempts You")
        self.assertEqual(cards.token_face("  the   monarch "), "The Monarch")
        self.assertIsNone(cards.token_face("Sprit"))
        self.assertIsNone(cards.token_face("Llanowar Mentor"))
        names = cards.token_face_names()
        self.assertEqual(names, sorted(set(names)))
        for name in ("The Ring", "The Ring // The Ring Tempts You", "Spirit", "Wicked // Cursed",
                     "Elspeth, Sun's Champion Emblem", "Tomb of Annihilation"):
            self.assertIn(name, names)

    def test_token_faces_at(self):
        self.assertEqual(cards.token_faces_at("TLTR", "H13"), (THE_RING, ["The Ring", "The Ring Tempts You"]))
        self.assertEqual(cards.token_faces_at("tcmr", "14"), (MONARCH, ["The Monarch"]))
        self.assertIsNone(cards.token_faces_at("fdn", "227"))       # a card, not a token
        self.assertIsNone(cards.token_faces_at("zzz", "1"))

    def test_token_returns_a_copy(self):
        rabbit = cards.token(RABBIT)
        rabbit["name"] = "Hare"
        self.assertEqual(cards.token(RABBIT)["name"], "Rabbit")
        self.assertIsNone(cards.token("no-such-id"))

    def test_info_counts_tokens(self):
        self.assertEqual(cards.info()["tokens"], len(self.index["tokens"]))
        self.assertEqual(len(self.index["tokens"]), 27)

    def test_show_prints_what_a_card_makes(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch.object(cards, "usd_to_aud", return_value=(1.5, "2026-10-09")):
            self.assertEqual(cards._show("Court of Grace"), 0)
            cards._show("Kaya the Inexorable")
        self.assertIn("Makes: Angel (Token Creature — Angel 4/4 W), The Monarch (reminder), "
                      "Spirit (Token Creature — Spirit 1/1 W)\n", out.getvalue())
        self.assertIn("Makes: Spirit (several tokens have this name)\n", out.getvalue())

    def test_old_fixtures_without_links_build_as_before(self):
        # Objects without ids or all_parts (the other fixture files) build the same
        # cards as before: no card makes anything, and only the one token is in the table.
        index = cards.build_index(CARDS_FILE, TAGS_FILE, BULK_DATES, log=lambda *a: None)
        self.assertEqual((len(index["cards"]), len(index["variants"])), (18, 2))
        self.assertFalse(any("tokens" in c or "token_names" in c for c in index["cards"].values()))
        self.assertEqual([t["name"] for t in index["tokens"].values()], ["Llanowar Elves"])
        index = cards.build_index(FIXTURES / "stats_cards.jsonl", FIXTURES / "stats_tags.jsonl", BULK_DATES, log=lambda *a: None)
        self.assertEqual((len(index["cards"]), index["tokens"]), (62, {}), "stats_cards.jsonl")


class TestResolve(FixtureIndex):
    def test_exact_and_any_case(self):
        self.assertEqual(cards.resolve("Llanowar Elves"), "Llanowar Elves")
        self.assertEqual(cards.resolve("LLANOWAR elves"), "Llanowar Elves")
        self.assertEqual(cards.resolve("  llanowar   elves "), "Llanowar Elves")

    def test_front_face_alone(self):
        self.assertEqual(cards.resolve("fire"), "Fire // Ice")
        self.assertEqual(cards.resolve("Delver of Secrets"), "Delver of Secrets // Insectile Aberration")
        self.assertEqual(cards.resolve("fire//ice"), "Fire // Ice")

    def test_accents_and_curly_quotes(self):
        self.assertEqual(cards.resolve("Lim-Dul's Vault"), "Lim-Dûl's Vault")
        self.assertEqual(cards.resolve("lim-dûl’s vault"), "Lim-Dûl's Vault")

    def test_reversible_printing_name(self):
        self.assertEqual(cards.resolve("Ghalta, Primal Hunger // Ghalta, Primal Hunger"), "Ghalta, Primal Hunger")

    def test_unknown(self):
        self.assertIsNone(cards.resolve("Fire // Nonsense"))
        self.assertIsNone(cards.resolve("Llanowar Elvez"))
        self.assertIsNone(cards.resolve(""))

    def test_card_is_exact_only(self):
        self.assertIsNone(cards.card("fire"))
        self.assertIsNone(cards.card("llanowar elves"))


class TestRoles(FixtureIndex):
    def test_roles_include_child_and_grandchild_tags(self):
        # removal -> removal-creature -> removal-burn; burn -> removal-burn and burn-player
        self.assertEqual(cards.roles("Fire // Ice"), {"removal", "burn", "draw"})
        self.assertEqual(cards.roles("Sol Ring"), {"ramp"})          # ramp -> mana-producer -> mana-rock
        self.assertEqual(cards.roles("Llanowar Elves"), {"ramp"})
        self.assertEqual(cards.roles("Wrath of God"), {"removal", "board wipe"})

    def test_parent_tag_cards_dont_flow_down(self):
        # Delver is tagged card-advantage, the parent of draw, so it isn't draw.
        self.assertEqual(cards.roles("Delver of Secrets"), set())

    def test_role_counts_deduplicate(self):
        counts = {role: info["oracle_cards"] for role, info in self.index["roles"].items()}
        self.assertEqual(counts, {"removal": 3, "ramp": 3, "draw": 2, "counterspell": 0,
                                  "board wipe": 1, "burn": 1, "lifegain": 0})

    def test_missing_tag_is_a_warning(self):
        self.assertTrue(any("lifegain" in line for line in self.log))

    def test_unknown_card(self):
        with self.assertRaises(KeyError):
            cards.roles("Not A Card")


class TestTagMembers(unittest.TestCase):
    """cards.tag_members: any oracle tag, read straight from a tag file."""
    FIRE_ICE = "ae92942b-919c-4ea9-b693-85fcef765d5a"
    SWEEPER_CARD = "34515b16-c9a4-4f98-8c77-416a7a523407"

    def setUp(self):
        cards._tag_cache.clear()
        self.addCleanup(cards._tag_cache.clear)

    def test_tag_includes_child_and_grandchild_tags(self):
        # removal -> removal-creature -> removal-burn / removal-sacrifice, and removal -> sweeper
        members = cards.tag_members(["removal", "sweeper"], TAGS_FILE)
        self.assertEqual(members["removal"], {self.FIRE_ICE, PICK_YOUR_POISON, self.SWEEPER_CARD})
        self.assertEqual(members["sweeper"], {self.SWEEPER_CARD})
        self.assertIsInstance(members["removal"], frozenset)

    def test_same_answers_as_the_roles(self):
        index = cards.build_index(CARDS_FILE, TAGS_FILE, BULK_DATES, log=lambda *a: None)
        members = cards.tag_members(list(cards.ROLE_TAGS.values())[:-1], TAGS_FILE)   # no lifegain tag
        for role, slug in list(cards.ROLE_TAGS.items())[:-1]:
            self.assertEqual(len(members[slug]), index["roles"][role]["oracle_cards"], role)

    def test_tag_with_no_cards_is_empty(self):
        self.assertEqual(cards.tag_members(["counterspell"], TAGS_FILE), {"counterspell": frozenset()})

    def test_unknown_tag_raises(self):
        with self.assertRaises(KeyError):
            cards.tag_members(["removal", "no-such-tag"], TAGS_FILE)

    def test_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            cards.tag_members(["removal"], FIXTURES / "no-such-file.jsonl")

    def test_file_read_once_and_again_when_it_changes(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = tmp / "tags.jsonl"
        shutil.copy(TAGS_FILE, path)
        with mock.patch.object(card_index, "_read_tag_tree", wraps=card_index._read_tag_tree) as read:
            cards.tag_members(["removal", "burn"], path)
            cards.tag_members(["burn"], path)
            self.assertEqual(read.call_count, 1)
            cards.tag_members(["sweeper"], path)          # not asked for yet: read again
            self.assertEqual(read.call_count, 2)
            # The file changes: a new tag file means new answers.
            lines = path.read_text(encoding="utf-8").splitlines()
            path.write_text("\n".join(line for line in lines if '"slug": "sweeper"' not in line) + "\n",
                            encoding="utf-8")
            with self.assertRaises(KeyError):
                cards.tag_members(["sweeper"], path)

    def test_tag_tree_readers_have_one_home(self):
        # Tests patch _read_tag_tree on card_index; a second binding on cards
        # would let such a patch silently miss tag_members.
        for name in ("_read_tag_tree", "_tag_closure", "_iter_jsonl", "_now"):
            self.assertTrue(hasattr(card_index, name), name)
            self.assertFalse(hasattr(cards, name), name)

    def test_default_path_is_the_downloaded_file(self):
        with mock.patch.object(cards, "bulk_path", return_value=TAGS_FILE) as bulk:
            self.assertEqual(cards.tag_members(["sweeper"])["sweeper"], {self.SWEEPER_CARD})
        bulk.assert_called_once_with("oracle_tags")


if __name__ == "__main__":
    unittest.main()
