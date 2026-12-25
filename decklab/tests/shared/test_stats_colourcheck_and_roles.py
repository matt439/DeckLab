"""Offline unit tests for decklab/lib/stats/colourcheck.py, deckparts.py, and role_targets.py.

Run: python scripts/test_fixtures.py decklab.tests.shared.test_stats_colourcheck_and_roles
"""
import copy
import json
import unittest
from collections import Counter
from types import SimpleNamespace
from unittest import mock

from decklab.lib import cards
from decklab.lib.stats import colourcheck, deckparts, role_targets
from decklab.lib.stats.cardtext import Entry
from decklab.lib.stats.constants import (
    CARD_TYPES, COLOUR_ASSUMED_LANDS, COLOUR_SOURCES_COMPUTED, COLOUR_SOURCES_NEEDED,
    COMMANDER_LAND_FLOOR, COMMANDER_LIBRARY, COMMANDER_SIZE, DORK_FIRST_TURN, DORK_WEIGHT,
    MDFC_LAND_WEIGHTS, MDFC_SOURCE_WEIGHTS, MULTICOLOUR_FETCH_WEIGHT, RAMP2_FIRST_TURN,
    RAMP2_WEIGHT, RAMP3_FIRST_TURN, RAMP3_WEIGHT, ROCK_FIRST_TURN, ROCK_WEIGHT,
    SPECIAL_SOURCE_WEIGHTS)

BASIC_INFO = {
    "W": ("Plains", "Basic Land — Plains"),
    "U": ("Island", "Basic Land — Island"),
    "B": ("Swamp", "Basic Land — Swamp"),
    "R": ("Mountain", "Basic Land — Mountain"),
    "G": ("Forest", "Basic Land — Forest"),
}


def _card(name, *, mana_cost="", cmc=0, type_line="Sorcery", oracle_text="",
          produced_mana=(), keywords=(), roles=None, layout="normal", faces=None, oracle_id=None):
    data = {
        "name": name,
        "oracle_id": oracle_id or f"oid-{name.lower().replace(' ', '-').replace(',', '')}",
        "mana_cost": mana_cost, "cmc": cmc, "type_line": type_line, "oracle_text": oracle_text,
        "produced_mana": list(produced_mana), "keywords": list(keywords), "layout": layout,
    }
    if roles is not None:
        data["roles"] = list(roles)
    if faces is not None:
        data["faces"] = faces
    return data


def _entry(card, qty=1, section="Deck"):
    return Entry(qty, card["name"], section, card)


def _basic(colour, qty=1):
    name, type_line = BASIC_INFO[colour]
    return _entry(_card(name, type_line=type_line, oracle_text=f"({{T}}: Add {{{colour}}}.)",
                        produced_mana=(colour,)), qty=qty)


def _dual(name, c1, c2, *, tapped=False, extra_text=""):
    text = f"{name} enters tapped.\n" if tapped else ""
    text += f"{{T}}: Add {{{c1}}} or {{{c2}}}." + (f"\n{extra_text}" if extra_text else "")
    return _card(name, type_line="Land", oracle_text=text, produced_mana=(c1, c2))


def _spell(name, mana_cost, cmc, type_line="Sorcery", oracle_text="", **kwargs):
    return _card(name, mana_cost=mana_cost, cmc=cmc, type_line=type_line,
                 oracle_text=oracle_text, **kwargs)


def _mdfc_land(name, front_cost, front_cmc, front_type, back_colour, *, untapped=False):
    """Build a spell // land modal_dfc shaped like card_index._card_entry (front type_line)."""
    prefix = ("As this land enters, you may pay 3 life. If you don't, it enters tapped.\n"
              if untapped else "This land enters tapped.\n")
    left, right = name.split(" // ")
    return _card(
        name, mana_cost=front_cost, cmc=front_cmc, type_line=front_type, layout="modal_dfc",
        produced_mana=(back_colour,),
        faces=[
            {"name": left, "mana_cost": front_cost, "type_line": front_type, "oracle_text": ""},
            {"name": right, "mana_cost": "", "type_line": "Land",
             "oracle_text": prefix + f"{{T}}: Add {{{back_colour}}}."},
        ],
    )


def _pathway(name, c1, c2):
    """Build a Pathway land // land modal_dfc shaped like card_index._card_entry."""
    left, right = name.split(" // ")
    return _card(
        name, type_line="Land", layout="modal_dfc", produced_mana=(c1, c2),
        faces=[
            {"name": left, "type_line": "Land", "oracle_text": f"{{T}}: Add {{{c1}}}."},
            {"name": right, "type_line": "Land", "oracle_text": f"{{T}}: Add {{{c2}}}."},
        ],
    )


def _line(qty, name, set_code="", number=""):
    return SimpleNamespace(quantity=qty, name=name, set=set_code, number=number)


def _run_check(main, library=None, sideboard=None, *, size=60, kind="constructed",
               deck_lands=None, commander_identity=(), complete=True):
    lib = main if library is None else library
    sb = [] if sideboard is None else sideboard
    guidance = deckparts._guidance(kind, size)
    lands = deckparts._lands(lib, 0, kind, guidance) if deck_lands is None else {"effective": deck_lands}
    return colourcheck._colour_check(
        main, lib, sb, guidance, lands, kind,
        commander_identity=commander_identity, complete=complete,
    )


class RoleTargetsTests(unittest.TestCase):
    def test_constants_and_status_boundaries(self):
        self.assertEqual(role_targets.SOURCE_ID, "command-zone-658")
        self.assertEqual(role_targets.EPISODE, 658)
        self.assertEqual([c["category"] for c in role_targets.CATEGORIES],
                         ["lands", "ramp", "card advantage", "targeted disruption",
                          "mass disruption", "plan"])
        self.assertEqual([c["target"] for c in role_targets.CATEGORIES], [38, 10, 12, 12, 6, 30])
        self.assertEqual([c["about"] for c in role_targets.CATEGORIES],
                         [False, False, False, False, False, True])
        self.assertIsNone(role_targets.status(None, 10))
        self.assertEqual(role_targets.status(0, 10), "below")
        self.assertEqual(role_targets.status(-1, 0), "below")
        self.assertEqual(role_targets.status(0, 0), "at")
        self.assertEqual(role_targets.status(10, 10), "at")
        self.assertEqual(role_targets.status(11, 10), "above")

    def test_empty_deck_and_none_land_count(self):
        result = role_targets.role_targets([], 0)
        by_cat = {c["category"]: c for c in result["categories"]}
        self.assertEqual(result["source"], role_targets.SOURCE_ID)
        self.assertEqual(result["episode_date"], role_targets.EPISODE_DATE)
        self.assertEqual(result["checked"], role_targets.CHECKED)
        self.assertEqual(result["by_role"],
                         {"ramp": "ramp", "draw": "card advantage", "board wipe": "mass disruption"})
        self.assertEqual((by_cat["lands"]["count"], by_cat["lands"]["status"]), (0, "below"))
        self.assertEqual((by_cat["ramp"]["count"], by_cat["ramp"]["status"]), (0, "below"))
        self.assertIsNone(by_cat["plan"]["count"])
        self.assertIsNone(by_cat["plan"]["status"])
        none_lands = role_targets.role_targets([], None)
        self.assertIsNone(none_lands["categories"][0]["count"])
        self.assertIsNone(none_lands["categories"][0]["status"])

    def test_overlap_exclusions_quantities_and_immutability(self):
        main = [
            _entry(_card("Dual Purpose", roles=("ramp", "draw")), qty=2),
            _entry(_card("Flexible Answer", roles=("removal", "counterspell")), qty=1),
            _entry(_card("Sweeper Removal", roles=("removal", "board wipe")), qty=3),
            _entry(_card("Counter Wipe", roles=("counterspell", "board wipe")), qty=1),
            _entry(_card("Plain Spell", roles=("burn",)), qty=4),
            _entry(_card("No Roles Key"), qty=2),
            _entry(_card("Spot Removal", roles=("removal",)), qty=8),
            _entry(_card("Counter", roles=("counterspell",)), qty=3),
            _entry(_card("Mass Wipe", roles=("board wipe",)), qty=2),
            _entry(_card("Extra Ramp", roles=("ramp",)), qty=8),
            _entry(_card("Extra Draw", roles=("draw",)), qty=11),
        ]
        snapshot = copy.deepcopy(role_targets.CATEGORIES)
        result = role_targets.role_targets(main, 38)
        by_cat = {c["category"]: c for c in result["categories"]}
        self.assertEqual((by_cat["lands"]["count"], by_cat["lands"]["status"]), (38, "at"))
        self.assertEqual((by_cat["ramp"]["count"], by_cat["ramp"]["status"]), (10, "at"))
        self.assertEqual((by_cat["card advantage"]["count"], by_cat["card advantage"]["status"]),
                         (13, "above"))
        # Flexible Answer counts once; Sweeper Removal & Counter Wipe are excluded.
        self.assertEqual((by_cat["targeted disruption"]["count"],
                          by_cat["targeted disruption"]["status"]), (12, "at"))
        self.assertEqual((by_cat["mass disruption"]["count"],
                          by_cat["mass disruption"]["status"]), (6, "at"))
        self.assertIsNone(by_cat["plan"]["count"])
        # Mutating returned lists must not affect module-level CATEGORIES.
        by_cat["targeted disruption"]["roles"].append("burn")
        by_cat["targeted disruption"]["except"].append("lifegain")
        self.assertEqual(role_targets.CATEGORIES, snapshot)
        json.dumps(result)


class DeckPartsResolveAndGuidanceTests(unittest.TestCase):
    def test_resolve_entries_merges_sorts_warns_and_overrides_printing(self):
        bear = _card("Grizzly Bears", mana_cost="{1}{G}", cmc=2, type_line="Creature — Bear")
        bear_print = _card("Grizzly Bears", mana_cost="{1}{G}", cmc=2, type_line="Creature — Bear",
                           oracle_text="Printed variant")
        other_name = _card("Runeclaw Bear", mana_cost="{1}{G}", cmc=2, type_line="Creature — Bear")
        bolt = _card("Lightning Bolt", mana_cost="{R}", cmc=1, type_line="Instant")
        card_map = {"Grizzly Bears": bear, "Lightning Bolt": bolt}

        def fake_resolve(name):
            return name if name in card_map or name == "Ghost Card" else None

        def fake_printing(set_code, number):
            return bear_print if (set_code, number) == ("tst", "1") else (
                other_name if (set_code, number) == ("bad", "2") else None)

        sections = {
            "Sideboard": [_line(1, "Lightning Bolt")],
            "Unknown": [_line(3, "Grizzly Bears")],
            "Deck": [
                _line(2, "Lightning Bolt"),
                _line(1, "Grizzly Bears", "tst", "1"),
                _line(1, "Grizzly Bears", "bad", "2"),
                _line(1, "Grizzly Bears", "mis", "3"),
                _line(2, "Missing Card"),
                _line(1, "Ghost Card"),
                _line(1, "Missing Card"),
            ],
        }
        warnings = []
        with mock.patch.object(cards, "resolve", side_effect=fake_resolve), \
                mock.patch.object(cards, "card", side_effect=card_map.get), \
                mock.patch.object(cards, "printing_card", side_effect=fake_printing):
            entries, unresolved = deckparts.resolve_entries(sections, warnings)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Unknown", warnings[0])
        self.assertEqual(unresolved, Counter({("Deck", "Missing Card"): 3, ("Deck", "Ghost Card"): 1}))
        self.assertEqual([(e.section, e.name, e.qty) for e in entries], [
            ("Deck", "Grizzly Bears", 3), ("Deck", "Lightning Bolt", 2),
            ("Sideboard", "Lightning Bolt", 1),
        ])
        self.assertEqual(entries[0].card["oracle_text"], "Printed variant")

    def test_resolve_entries_empty_and_guidance_sizes(self):
        warnings = []
        self.assertEqual(deckparts.resolve_entries({}, warnings), ([], Counter()))
        self.assertEqual(warnings, [])
        self.assertEqual(deckparts._guidance("commander", 100),
                         {"size": COMMANDER_SIZE, "deck_size": 100,
                          "library": COMMANDER_LIBRARY, "note": None})
        cmd_off = deckparts._guidance("commander", 98)
        self.assertEqual(cmd_off["size"], 100)
        self.assertIn("98 cards", cmd_off["note"])
        for exact in (20, 40, 60):
            g = deckparts._guidance("constructed", exact)
            self.assertEqual((g["size"], g["library"], g["note"]), (exact, exact, None))
        # Ties break toward the larger size (-s).
        self.assertEqual(deckparts._guidance("constructed", 30)["size"], 40)
        self.assertEqual(deckparts._guidance("constructed", 50)["size"], 60)
        self.assertEqual(deckparts._guidance("constructed", 0)["size"], 20)
        self.assertEqual(deckparts._guidance("constructed", 100)["size"], 60)


class DeckPartsCurveAndLandsTests(unittest.TestCase):
    def test_average_mv_and_curve_edge_cases(self):
        self.assertIsNone(deckparts._average_mv([]))
        self.assertIsNone(deckparts._average_mv([_basic("G", 5)]))
        empty = deckparts._curve([], [])
        self.assertEqual([b["mv"] for b in empty["buckets"]],
                         ["0", "1", "2", "3", "4", "5", "6", "7+"])
        self.assertEqual((empty["nonland"], empty["average_mv"]), (0, None))
        self.assertEqual(empty["x_spells"], {"count": 0, "cards": []})

        library = [
            _basic("G", 2),
            _entry(_spell("X Blast", "{X}{R}", 1, "Sorcery"), qty=2),
            _entry(_spell("Half Drop", "{1}", 1.5, "Creature — Construct"), qty=1),
            _entry(_spell("Giant Wurm", "{8}{G}", 9, "Creature — Wurm"), qty=1),
            _entry(_mdfc_land("Spikefield // Cave", "{R}", 1, "Instant", "R", untapped=False), qty=2),
        ]
        outside = [_entry(_spell("Cmdr", "{2}{G}", 3, "Legendary Creature — Elf"),
                          qty=1, section="Commander")]
        curve = deckparts._curve(library, outside)
        # Nonlands: 2*1 + 1*1.5 + 1*9 + 2*1 = 14.5 / 6
        self.assertAlmostEqual(deckparts._average_mv(library), 14.5 / 6)
        self.assertEqual(curve["average_mv"], round(14.5 / 6, 2))
        self.assertEqual((curve["nonland"], curve["creatures"], curve["noncreatures"]), (6, 2, 4))
        self.assertEqual(curve["buckets"][1]["noncreatures"], 4)
        self.assertEqual(curve["buckets"][1]["creatures"], 1)
        self.assertEqual(curve["buckets"][7]["creatures"], 1)
        self.assertEqual(curve["x_spells"], {"count": 2, "cards": [{"name": "X Blast", "qty": 2}]})
        self.assertEqual(curve["outside"], [{"name": "Cmdr", "qty": 1, "section": "Commander",
                                             "mv": 3, "creature": True}])

    def test_lands_formulas_mdfc_and_empty_library(self):
        empty = deckparts._lands([_basic("R", 10)], 0, "constructed",
                                 deckparts._guidance("constructed", 60))
        self.assertIsNone(empty["recommended"])
        self.assertIsNone(empty["formula"]["worked"])
        self.assertIsNone(empty["delta"])
        self.assertIsNone(empty["verdict"])
        self.assertIsNone(empty["verdict_text"])
        self.assertIsNone(empty["floor"])

        library = [
            _basic("G", 20),
            _entry(_mdfc_land("Tapped // Land", "{1}{G}", 2, "Sorcery", "G", untapped=False)),
            _entry(_mdfc_land("Mythic // Land", "{2}{G}", 3, "Instant", "G", untapped=True)),
            _entry(_spell("Opt", "{U}", 1, "Instant", "Scry 1, then draw a card."), qty=2),
            _entry(_spell("Llanowar Elves", "{G}", 1, "Creature — Elf Druid",
                          "{T}: Add {G}.", produced_mana=("G",)), qty=2),
            _entry(_spell("Arcane Signet", "{2}", 2, "Artifact",
                          "{T}: Add one mana of any color in your commander's color identity.",
                          produced_mana=("G", "R"))),
        ]
        res60 = deckparts._lands(library, 1, "constructed", deckparts._guidance("constructed", 60))
        expected_eff = 20 + MDFC_LAND_WEIGHTS["tapped"] + MDFC_LAND_WEIGHTS["untapped"]
        self.assertEqual(res60["effective"], round(expected_eff, 2))
        self.assertEqual(res60["cheap"]["count"], 5)  # 2 Opt + 2 Llanowar + 1 Signet
        self.assertEqual([c["name"] for c in res60["mana_creatures"]], ["Llanowar Elves"])
        self.assertEqual([c["name"] for c in res60["mana_rocks"]], ["Arcane Signet"])
        self.assertEqual(res60["mana_rocks"][0]["produces"], "RG")
        self.assertTrue(res60["mana_rocks"][0]["cheap"])
        self.assertTrue(res60["formula"]["published"])
        self.assertNotIn("(60/60)", res60["formula"]["text"])

        res40 = deckparts._lands(library, 0, "constructed", deckparts._guidance("constructed", 40))
        self.assertFalse(res40["formula"]["published"])
        self.assertTrue(res40["formula"]["text"].startswith("lands = (40/60) x "))

        res100 = deckparts._lands(library, 1, "commander", deckparts._guidance("commander", 100))
        self.assertEqual(res100["floor"], COMMANDER_LAND_FLOOR)
        self.assertEqual(res100["band"], round(COMMANDER_LIBRARY / 60, 2))
        self.assertIn("companions", res100["formula"]["text"])
        self.assertIn("0.45 x 1", res100["formula"]["worked"])
        self.assertTrue(res100["formula"]["published"])

    def test_land_verdict_boundaries_and_commander_floor(self):
        self.assertEqual(deckparts._land_verdict(24, -1.0, 1.0, False)[0], "ok")
        self.assertEqual(deckparts._land_verdict(24, 1.0, 1.0, False)[0], "ok")
        self.assertEqual(deckparts._land_verdict(24, -1.01, 1.0, False)[0], "slightly low")
        self.assertEqual(deckparts._land_verdict(24, -2.0, 1.0, False)[0], "slightly low")
        self.assertEqual(deckparts._land_verdict(24, -2.01, 1.0, False)[0], "low")
        self.assertEqual(deckparts._land_verdict(24, 2.0, 1.0, False)[0], "slightly high")
        self.assertEqual(deckparts._land_verdict(24, 2.01, 1.0, False)[0], "high")
        # Commander floor (< 37) overrides ok and high, without duplicating on low.
        v_ok, t_ok = deckparts._land_verdict(36, 0.0, 1.65, True)
        self.assertEqual(v_ok, "low")
        self.assertIn("Under 37 lands", t_ok)
        v_high, t_high = deckparts._land_verdict(35, 5.0, 1.65, True)
        self.assertEqual(v_high, "low")
        self.assertIn("Under 37 lands", t_high)
        v_low, t_low = deckparts._land_verdict(34, -5.0, 1.65, True)
        self.assertEqual(v_low, "low")
        self.assertNotIn("Under 37 lands", t_low)
        self.assertEqual(deckparts._land_verdict(37, 0.0, 1.65, True)[0], "ok")


class DeckPartsTypesRolesTribesKeywordsTests(unittest.TestCase):
    def test_types_roles_tribes_and_keywords(self):
        main = [
            _entry(_card("Solemn", type_line="Artifact Creature — Golem",
                         keywords=("Vigilance",), roles=("ramp", "draw")), qty=2),
            _entry(_card("Fire // Ice", type_line="Instant // Sorcery",
                         keywords=("Flying", "Vigilance"))),
            _entry(_card("Doctor", type_line="Creature — Time Lord Time Lord",
                         keywords=("Flying",))),
            _entry(_card("Mirror Entity", type_line="Creature — Shapeshifter",
                         keywords=("Changeling",))),
            _entry(_card("Text Changeling", type_line="Kindred Instant — Shapeshifter",
                         oracle_text="Text Changeling is every creature type.")),
            _entry(_card("Back Only // Goblin", type_line="Sorcery // Creature — Goblin")),
            _basic("G", 1),
        ]
        types = {t["type"]: t["count"] for t in deckparts._types(main)}
        self.assertEqual(list(types), list(CARD_TYPES))
        # Split card back half counts in _types (via type_words), giving 5 creatures.
        self.assertEqual((types["artifact"], types["creature"], types["instant"],
                          types["sorcery"], types["land"]), (2, 5, 2, 2, 1))
        roles = {r["role"]: r["count"] for r in deckparts._roles(main)}
        self.assertEqual(list(roles), list(cards.ROLES))
        self.assertEqual((roles["ramp"], roles["draw"], roles["burn"]), (2, 2, 0))
        tribes = deckparts._tribes(main)
        tribe_counts = {t["type"]: t["count"] for t in tribes["types"]}
        self.assertEqual(tribe_counts, {"Golem": 2, "Shapeshifter": 2, "Time Lord": 1})
        self.assertNotIn("Forest", tribe_counts)
        self.assertNotIn("Goblin", tribe_counts)  # _tribes reads front face only
        self.assertEqual(tribes["changelings"]["count"], 2)
        self.assertEqual([t["type"] for t in tribes["types"]],
                         ["Golem", "Shapeshifter", "Time Lord"])
        keywords = deckparts._keywords(main)
        self.assertEqual([(k["keyword"], k["count"]) for k in keywords],
                         [("Vigilance", 3), ("Flying", 2), ("Changeling", 1)])

    def test_tribes_matches_non_cda_substring(self):
        fake = _entry(_card("Not Changeling", type_line="Creature — Human",
                            oracle_text="Target creature is every creature type until end of turn."))
        cda_name = _entry(_card("Mirror Entity", type_line="Creature — Shapeshifter",
                                oracle_text="Mirror Entity is every creature type."))
        cda_this = _entry(_card("Unnamed Form", type_line="Creature — Shapeshifter",
                                oracle_text="This card is every creature type."))
        kw_text = _entry(_card("Keyword Form", type_line="Creature — Shapeshifter",
                               oracle_text="Changeling (This card is every creature type.)"))
        result = deckparts._tribes([fake, cda_name, cda_this, kw_text])
        self.assertEqual(result["changelings"]["count"], 3)
        self.assertEqual(
            [c["name"] for c in result["changelings"]["cards"]],
            ["Keyword Form", "Mirror Entity", "Unnamed Form"],
        )


class ColourCheckHelpersTests(unittest.TestCase):
    def test_source_amount_and_cost_key(self):
        src = colourcheck._Source("Test", 2, "fetch", frozenset({"R"}), 1.0, 2, False,
                                  found=frozenset({"G"}), found_from=4, found_weight=0.5)
        self.assertEqual(src.amount(frozenset({"R"}), 1), 0.0)
        self.assertEqual(src.amount(frozenset({"R"}), 2), 2.0)
        self.assertEqual(src.amount(frozenset({"G"}), 3), 0.0)
        self.assertEqual(src.amount(frozenset({"G"}), 4), 1.0)
        self.assertEqual(src.amount(frozenset({"U"}), 5), 0.0)
        src.counted = False
        self.assertEqual(src.amount(frozenset({"R"}), 5), 0.0)
        self.assertEqual([colourcheck._cost_key(t, n) for t, n in ((1, 1), (2, 1), (3, 2), (2, 3))],
                         ["C", "1C", "1CC", "CCC"])

    def test_requirements_clamping_x_and_colourless(self):
        self.assertEqual(colourcheck._requirements(_basic("W")), [])
        self.assertEqual(colourcheck._requirements(
            _entry(_spell("Sol Ring", "{1}", 1, "Artifact"))), [])
        x_reqs = colourcheck._requirements(_entry(_spell("Fireball", "{X}{R}", 1)))
        self.assertEqual(x_reqs[0][1], 2)
        self.assertIn("X counted as 1", x_reqs[0][4])
        big_reqs = colourcheck._requirements(_entry(_spell("Ultimatum", "{5}{G}{G}{G}", 8)))
        self.assertEqual(big_reqs[0][1], 7)
        self.assertTrue(any("turn 8" in n for n in big_reqs[0][4]))
        phy_reqs = colourcheck._requirements(_entry(_spell("Phy Spell", "{W/P}{W}", 2, "Instant")))
        self.assertEqual(phy_reqs[0][2]["W"], 1)
        self.assertTrue(any("2 life" in n for n in phy_reqs[0][4]))

    def test_checks_gold_hybrid_and_doubt(self):
        self.assertEqual(colourcheck._checks(Counter({"W": 2}), Counter(), {"W"}), [("W", 2, 0)])
        pips_rg = Counter({"R": 1, "G": 1})
        self.assertEqual(colourcheck._checks(pips_rg, Counter(), {"R", "G"}),
                         [("R", 1, 1), ("G", 1, 1), ("RG", 2, 1)])
        self.assertEqual(colourcheck._checks(pips_rg, Counter(), {"R"}),
                         [("R", 1, 0), ("G", 1, 0)])
        self.assertEqual(colourcheck._checks(Counter({"W": 1, "U": 1, "B": 1}), Counter(), {"U", "B"}),
                         [("W", 1, 0), ("U", 1, 1), ("B", 1, 1), ("UB", 2, 1)])
        self.assertEqual(colourcheck._checks(Counter(), Counter({"W/G": 1}), set()), [("WG", 1, 0)])
        self.assertEqual(colourcheck._checks(Counter({"W": 1}), Counter({"W/G": 2}), set()),
                         [("W", 1, 0), ("WG", 3, 0)])

    def test_needed_hardest_first_and_verdict(self):
        self.assertEqual(colourcheck._needed(None, 1, 1), (None, None))
        self.assertEqual(colourcheck._needed(60, 1, 1), (COLOUR_SOURCES_NEEDED[60][1][1], True))
        self.assertEqual(colourcheck._needed(60, 5, 5), (COLOUR_SOURCES_COMPUTED[60][(5, 5)], False))
        self.assertEqual(colourcheck._needed(60, 1, 2), (None, None))
        checks = [
            {"margin": None, "needed": None, "pips": 2, "turn": 3},
            {"margin": None, "needed": None, "pips": 3, "turn": 4},
            {"margin": 0.0, "needed": 14, "pips": 1, "turn": 1},
            {"margin": -2.0, "needed": 18, "pips": 2, "turn": 3},
            {"margin": -2.0, "needed": 21, "pips": 2, "turn": 2},
        ]
        ordered = sorted(checks, key=colourcheck._hardest_first)
        self.assertEqual([(c["margin"], c["needed"], c["pips"]) for c in ordered], [
            (-2.0, 21, 2), (-2.0, 18, 2), (0.0, 14, 1), (None, None, 3), (None, None, 2),
        ])
        self.assertTrue(colourcheck._verdict([{"ok": True}]))
        self.assertIsNone(colourcheck._verdict([{"ok": True}], complete=False))
        self.assertIsNone(colourcheck._verdict([{"ok": True}, {"ok": None}]))
        self.assertFalse(colourcheck._verdict([{"ok": False}, {"ok": None}], complete=False))


class ColourCheckSourcesTests(unittest.TestCase):
    def test_land_types_fetches_pathways_and_commander_mana(self):
        myriad = _entry(_card(
            "Myriad Landscape", type_line="Land", produced_mana=("C",),
            oracle_text=("Myriad Landscape enters the battlefield tapped.\n{T}: Add {C}.\n"
                         "{2}, {T}, Sacrifice Myriad Landscape: Search your library for up to "
                         "two basic land cards that share a land type, put them onto the "
                         "battlefield tapped, then shuffle.")))
        wilds = _entry(_card(
            "Evolving Wilds", type_line="Land",
            oracle_text=("{T}, Sacrifice this land: Search your library for a basic land card, "
                         "put it onto the battlefield tapped, then shuffle.")))
        typed_fetch = _entry(_card(
            "Misty Rainforest", type_line="Land",
            oracle_text=("{T}, Pay 1 life, Sacrifice this land: Search your library for a Forest "
                         "or Island card, put it onto the battlefield, then shuffle.")))
        bond = _entry(_card(
            "Sea of Clouds", type_line="Land", produced_mana=("W", "U"),
            oracle_text=("Sea of Clouds enters tapped unless you have two or more opponents.\n"
                         "{T}: Add {W} or {U}.")))
        orchard = _entry(_card(
            "Exotic Orchard", type_line="Land", produced_mana=("W", "U", "B", "R", "G"),
            oracle_text="{T}: Add one mana of any color that a land an opponent controls could produce."))
        pathway = _entry(_pathway("Barkchannel // Tidechannel", "G", "U"))
        tower = _entry(_card(
            "Command Tower", type_line="Land", produced_mana=("W", "U", "B", "R", "G"),
            oracle_text="{T}: Add one mana of any color in your commander's color identity."))
        mixed_tower = _entry(_card(
            "Hybrid Tower", type_line="Land", produced_mana=("C", "W", "U", "B", "R", "G"),
            oracle_text=("{T}: Add {C}.\n"
                         "{T}: Add one mana of any color in your commander's color identity.")))
        mdfc_tapped = _entry(_mdfc_land("Spell // Tapland", "{R}", 1, "Sorcery", "R", untapped=False))
        mdfc_untapped = _entry(_mdfc_land("Spell // Shock", "{U}", 1, "Instant", "U", untapped=True))

        lib = [_basic("G"), _basic("U"), myriad, wilds, typed_fetch, bond, orchard,
               pathway, tower, mixed_tower, mdfc_tapped, mdfc_untapped]
        src = colourcheck._Sources(lib, {"W", "U", "G"}, 0, multiplayer=True, commander_identity=())
        self.assertEqual(src.library_size, 1)
        by_name = {s.name: s for s in src.list}
        self.assertAlmostEqual(by_name["Evolving Wilds"].weight, MULTICOLOUR_FETCH_WEIGHT)
        self.assertFalse(by_name["Evolving Wilds"].turn_one)
        self.assertEqual(by_name["Misty Rainforest"].weight, 1.0)
        self.assertTrue(by_name["Misty Rainforest"].turn_one)
        self.assertEqual(by_name["Myriad Landscape"].colours, frozenset({"C"}))
        self.assertEqual(by_name["Myriad Landscape"].found, frozenset({"G", "U"}))
        self.assertEqual(by_name["Myriad Landscape"].found_from, 4)
        self.assertAlmostEqual(by_name["Myriad Landscape"].found_weight, MULTICOLOUR_FETCH_WEIGHT)
        self.assertTrue(by_name["Sea of Clouds"].turn_one)
        self.assertEqual(by_name["Exotic Orchard"].weight, SPECIAL_SOURCE_WEIGHTS["Exotic Orchard"])
        self.assertAlmostEqual(by_name["Barkchannel // Tidechannel"].weight, MULTICOLOUR_FETCH_WEIGHT)
        self.assertFalse(by_name["Command Tower"].counted)
        self.assertEqual(by_name["Hybrid Tower"].colours, frozenset({"C"}))
        self.assertEqual(by_name["Spell // Tapland"].weight, MDFC_SOURCE_WEIGHTS["tapped"])
        self.assertEqual(by_name["Spell // Shock"].weight, MDFC_SOURCE_WEIGHTS["untapped"])

        # 1v1 constructed with 2 colours: bond land tapped T1, pathway full weight.
        src_1v1 = colourcheck._Sources([_basic("G"), bond, pathway], {"G", "U"}, 60, multiplayer=False)
        by_1v1 = {s.name: s for s in src_1v1.list}
        self.assertFalse(by_1v1["Sea of Clouds"].turn_one)
        self.assertEqual(by_1v1["Barkchannel // Tidechannel"].weight, 1.0)

    def test_nonland_sources_castability_and_cantrip_cap(self):
        lib = [
            _basic("G", 15), _basic("U", 15),
            _entry(_spell("Llanowar Elves", "{G}", 1, "Creature — Elf Druid",
                          "{T}: Add {G}.", produced_mana=("G",))),
            _entry(_spell("Blue Dork", "{U}{U}", 2, "Creature — Merfolk",
                          "{T}: Add {U}.", produced_mana=("U",))),
            _entry(_spell("Sol Ring", "{1}", 1, "Artifact", "{T}: Add {C}{C}.", produced_mana=("C",))),
            _entry(_spell("Fellwar Stone", "{2}", 2, "Artifact",
                          "{T}: Add one mana of any color that a land an opponent controls could produce.",
                          produced_mana=("W", "U", "B", "R", "G"))),
            _entry(_spell("Arcane Signet", "{2}", 2, "Artifact",
                          "{T}: Add one mana of any color in your commander's color identity.",
                          produced_mana=("W", "U", "B", "R", "G"))),
            _entry(_spell("Rampant Growth", "{1}{G}", 2, "Sorcery",
                          "Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.")),
            _entry(_spell("Cultivate", "{2}{G}", 3, "Sorcery",
                          "Search your library for up to two basic land cards, put one onto the battlefield tapped.")),
            _entry(_spell("Explosive Vegetation", "{3}{G}", 4, "Sorcery",
                          "Search your library for up to two basic land cards, put them onto the battlefield tapped.")),
            _entry(_spell("Crop Rotation", "{G}", 1, "Instant",
                          "As an additional cost, sacrifice a land. Search your library for a land card, put it onto the battlefield.")),
            _entry(_spell("Brainstorm", "{U}", 1, "Instant", "Draw three cards."), qty=4),
            _entry(_spell("Opt", "{U}", 1, "Instant", "Scry 1, then draw a card."), qty=4),
            _entry(_spell("Chart a Course", "{1}{U}", 2, "Sorcery", "Draw two cards."), qty=4),
        ]
        src = colourcheck._Sources(lib, {"G", "U"}, 60, commander_identity=())
        src.check_castable(60, src.in_doubt())
        by_name = {s.name: s for s in src.list}
        self.assertTrue(by_name["Llanowar Elves"].counted)
        self.assertEqual((by_name["Llanowar Elves"].weight, by_name["Llanowar Elves"].from_turn),
                         (DORK_WEIGHT, DORK_FIRST_TURN))
        self.assertFalse(by_name["Blue Dork"].counted)
        self.assertIn("can't cast it consistently", by_name["Blue Dork"].note)
        self.assertEqual((by_name["Sol Ring"].weight, by_name["Sol Ring"].from_turn),
                         (ROCK_WEIGHT, ROCK_FIRST_TURN))
        self.assertEqual(by_name["Fellwar Stone"].weight, SPECIAL_SOURCE_WEIGHTS["Fellwar Stone"])
        self.assertFalse(by_name["Arcane Signet"].counted)
        self.assertEqual((by_name["Rampant Growth"].weight, by_name["Rampant Growth"].from_turn),
                         (RAMP2_WEIGHT, RAMP2_FIRST_TURN))
        self.assertEqual((by_name["Cultivate"].weight, by_name["Cultivate"].from_turn),
                         (RAMP3_WEIGHT, RAMP3_FIRST_TURN))
        self.assertNotIn("Explosive Vegetation", by_name)
        self.assertNotIn("Crop Rotation", by_name)
        self.assertEqual((by_name["Brainstorm"].copies_counted, by_name["Opt"].copies_counted,
                          by_name["Chart a Course"].copies_counted), (4, 4, 2))
        self.assertIn("only 2 of 4 counted", by_name["Chart a Course"].note)
        # 15/60 = 0.25 per counted cantrip:
        # T1: 15 lands; T2: + 8*0.25 = 17.0; T3: + 2*0.25 + 0.5 Fellwar + 0.75 Rampant Growth = 18.75.
        self.assertEqual(src.have(frozenset({"U"}), 1), 15.0)
        self.assertAlmostEqual(src.have(frozenset({"U"}), 2), 17.0)
        self.assertAlmostEqual(src.have(frozenset({"U"}), 3), 18.75)

        as_json = src.as_json()
        json_map = {item["name"]: item for item in as_json}
        self.assertEqual(json_map["Brainstorm"]["colours"], "any")
        self.assertIsNone(json_map["Brainstorm"]["weight"])
        self.assertFalse(json_map["Arcane Signet"]["note"].startswith(";"))
        is_nonland = [item["kind"] not in ("land", "fetch", "special", "mdfc") for item in as_json]
        self.assertEqual(is_nonland, sorted(is_nonland))

    def test_cantrip_rounding_reminder_commander_and_untapped_paid_fetch(self):
        opt = _entry(_spell("Opt", "{U}", 1, "Instant", "Draw a card."), qty=4)
        src_round = colourcheck._Sources([_basic("U", 14), opt], {"U"}, 60)
        src_round.check_castable(60, src_round.in_doubt())
        self.assertEqual(src_round.have(frozenset({"U"}), 2), 14.0)  # 14/60 rounds down to 0.0

        reminder = _entry(_card(
            "Reminder Land", type_line="Land", produced_mana=("W", "U"),
            oracle_text="{T}: Add {W} or {U}. (Not your commander's color identity.)"))
        paid_untapped = _entry(_card(
            "Paid Untapped Fetch", type_line="Land", produced_mana=("C",),
            oracle_text=("{T}: Add {C}.\n{1}, {T}, Sacrifice Paid Untapped Fetch: Search your "
                         "library for a Forest card, put it onto the battlefield, then shuffle.")))
        src = colourcheck._Sources([_basic("G"), reminder, paid_untapped],
                                   {"W", "U", "G"}, 60, commander_identity=())
        by_name = {s.name: s for s in src.list}
        self.assertEqual(by_name["Reminder Land"].colours, frozenset({"W", "U"}))
        self.assertEqual(by_name["Paid Untapped Fetch"].found, frozenset({"G"}))
        self.assertEqual(by_name["Paid Untapped Fetch"].found_from, 2)
        self.assertEqual(by_name["Paid Untapped Fetch"].found_weight, 1.0)


class ColourCheckPipelineTests(unittest.TestCase):
    def test_empty_deck_and_20_card_table_none(self):
        result, sb = _run_check([], size=60)
        self.assertEqual(result["table"], 60)
        self.assertEqual((result["colours"], sb, result["ok"]), ([], [], True))
        self.assertEqual(result["land_sources_by_colour"], dict.fromkeys("WUBRGC", 0.0))

        res20, _ = _run_check([_basic("R", 8), _entry(_spell("Bolt", "{R}", 1, "Instant"))], size=20)
        self.assertIsNone(res20["table"])
        self.assertIsNone(res20["assumed_lands"])
        self.assertIsNone(res20["ok"])
        self.assertIn("20-card", res20["table_note"])

    def test_gold_split_computed_missing_and_sideboard(self):
        split_card = _entry(_card(
            "Fire // Ice", mana_cost="{1}{R} // {1}{U}", cmc=4,
            type_line="Instant // Instant", layout="split",
            faces=[
                {"name": "Fire", "mana_cost": "{1}{R}", "type_line": "Instant", "oracle_text": ""},
                {"name": "Ice", "mana_cost": "{1}{U}", "type_line": "Instant", "oracle_text": ""},
            ]))
        main = [
            _entry(_dual("Stomping Ground", "R", "G"), qty=10), _basic("G", 10), _basic("W", 5),
            _entry(_spell("RG Two", "{R}{G}", 2, "Creature — Bear")),
            _entry(_spell("GR Two", "{G}{R}", 2, "Creature — Goblin")),
            split_card,
            _entry(_spell("Five Green", "{G}{G}{G}{G}{G}", 5)),
            _entry(_spell("Six White", "{W}{W}{W}{W}{W}{W}", 6)),
        ]
        result, sb_checks = _run_check(main, sideboard=[_entry(_spell("Blue SB", "{U}{U}", 2, "Instant"))],
                                       size=60, deck_lands=25)
        self.assertIsNone(result["land_note"])
        self.assertEqual([c["colours"] for c in result["colours"]], ["W", "U", "R", "G", "RG"])
        by_label = {c["colours"]: c for c in result["colours"]}
        self.assertEqual(sorted(c["cost_in_colours"] for c in by_label["RG"]["checks"]),
                         ["{G}{R}", "{R}{G}"])
        self.assertTrue(all(c["gold"] for c in by_label["RG"]["checks"]))
        self.assertIsNone(by_label["W"]["ok"])
        self.assertEqual([c["name"] for c in by_label["U"]["checks"][0]["cards"]],
                         ["Fire // Ice (Ice)"])
        g_checks = {(c["turn"], c["pips"]): c for c in by_label["G"]["checks"]}
        self.assertFalse(g_checks[(5, 5)]["published"])
        w_checks = {(c["turn"], c["pips"]): c for c in by_label["W"]["checks"]}
        self.assertIsNone(w_checks[(6, 6)]["needed"])
        self.assertIsNone(w_checks[(6, 6)]["ok"])
        self.assertEqual(len(sb_checks), 1)
        self.assertFalse(sb_checks[0]["ok"])
        self.assertFalse(result["ok"])
        json.dumps(result)

    def test_sideboard_shortfall_and_land_note_tolerance_and_complete(self):
        sb_res, sb_checks = _run_check(
            [_basic("G", 25), _entry(_spell("Elves", "{G}", 1, "Creature — Elf"))],
            sideboard=[_entry(_spell("UU Counter", "{U}{U}", 2, "Instant"))],
            size=60, deck_lands=25)
        self.assertTrue(sb_res["ok"])
        self.assertFalse(sb_checks[0]["ok"])

        main_pass = [_entry(_dual("Taiga", "R", "G"), qty=25),
                     _entry(_spell("Bear", "{R}{G}", 2, "Creature — Bear"))]
        ok_res, _ = _run_check(main_pass, size=60, deck_lands=COLOUR_ASSUMED_LANDS[60] + 3)
        self.assertIsNone(ok_res["land_note"])
        self.assertTrue(ok_res["ok"])
        self.assertEqual([c["colours"] for c in ok_res["colours"]], ["R", "G"])

        incomp, _ = _run_check(main_pass, size=60, deck_lands=COLOUR_ASSUMED_LANDS[60] + 4,
                               complete=False)
        self.assertIsNone(incomp["ok"])
        self.assertIn("scaling", incomp["land_note"])

        cmd_within, _ = _run_check(main_pass, size=100, kind="commander",
                                   deck_lands=COLOUR_ASSUMED_LANDS[99])
        self.assertIn("free first mulligan", cmd_within["land_note"])
        self.assertNotIn("scaling", cmd_within["land_note"])

        cmd_outside, _ = _run_check(main_pass, size=100, kind="commander",
                                    deck_lands=COLOUR_ASSUMED_LANDS[99] - 5)
        self.assertIn("scaling", cmd_outside["land_note"])
        self.assertIn("free first mulligan", cmd_outside["land_note"])

        short_res, _ = _run_check([_basic("R", 5), _entry(_spell("Bolt", "{R}", 1, "Instant"))],
                                  size=40, deck_lands=17, complete=False)
        self.assertFalse(short_res["ok"])


if __name__ == "__main__":
    unittest.main()
