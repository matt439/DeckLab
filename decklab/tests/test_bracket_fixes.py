"""Minimum cuts agree with exhaustive small-deck oracles, including overlapping combos,
fast mana Game Changers, extra-turn caps, and multi-group choices (2026-12-14 rules)."""
import copy
import itertools
import unittest

from decklab.lib.stats.commander import bracket_fixes, min_bracket


def bracket(gc=(), fast_mana=(), mld=(), turns=(), combos=()):
    return {
        "game_changers": [{"name": name, "qty": 1} for name in gc],
        "fast_mana_game_changers": [{"name": name, "qty": 1} for name in fast_mana],
        "mass_land_denial": [{"name": name, "qty": 1} for name in mld],
        "extra_turns": [{"name": name, "qty": 1} for name in turns],
        "unknown_cards": [],
        "combos": {"checked": True, "matches": [{"names": list(names), "floor": floor} for names, floor in combos]},
    }


def _verify_choices_disjoint(testcase, plan):
    seen = set(plan["fixed"])
    for group in plan["choices"]:
        names = set(group["names"])
        testcase.assertTrue(names.isdisjoint(seen), (group, seen))
        testcase.assertGreater(group["count"], 0)
        testcase.assertLessEqual(group["count"], len(names))
        seen |= names
    if len(plan["choices"]) == 1:
        testcase.assertEqual(plan["choose"], plan["choices"][0])
    else:
        testcase.assertIsNone(plan["choose"])


class BracketFixTests(unittest.TestCase):
    def test_four_game_changers_are_any_one_of_four_without_picking_a_worst(self):
        original = bracket(gc=["A", "B", "C", "D"])
        unchanged = copy.deepcopy(original)
        got = bracket_fixes(original, 3)
        self.assertTrue(got["checked"])
        self.assertEqual(got["cuts"], 1)
        self.assertEqual(got["plans"][0]["fixed"], [])
        expected_choice = {"kind": "game_changer", "label": "Game Changers", "count": 1, "names": ["A", "B", "C", "D"]}
        self.assertEqual(got["plans"][0]["choices"], [expected_choice])
        self.assertEqual(got["plans"][0]["choose"], expected_choice)
        self.assertEqual(got["plans"][0]["after_minimum"], 3)
        self.assertEqual(original, unchanged)

    def test_one_shared_combo_piece_is_fewer_than_independent_cuts_and_tags_overlap(self):
        value = bracket(gc=["A", "B", "C", "D"], mld=["A"], turns=["B"],
                        combos=[(("A", "B"), 4), (("A", "C"), 5)])
        got = bracket_fixes(value, 2)
        self.assertEqual(got["cuts"], 4)
        self.assertEqual(got["plans"][0]["fixed"], ["A", "B", "C", "D"])
        self.assertEqual(got["plans"][0]["after_minimum"], 1)
        shared = bracket_fixes(bracket(combos=[(("A", "B"), 4), (("A", "C"), 4)]), 3)
        self.assertEqual(shared["cuts"], 1)
        self.assertEqual(shared["plans"][0]["fixed"], ["A"])
        self.assertEqual(shared["plans"][0]["after_minimum"], 1)

    def test_fast_mana_and_other_game_changers_emit_disjoint_choices_at_target_four(self):
        fm = ["FM1", "FM2", "FM3", "FM4"]
        other = ["G1", "G2", "G3", "G4"]
        got = bracket_fixes(bracket(gc=fm + other, fast_mana=fm), 4)
        self.assertTrue(got["checked"])
        self.assertEqual(got["cuts"], 2)
        plan = got["plans"][0]
        self.assertEqual(plan["fixed"], [])
        self.assertEqual(plan["choices"], [
            {"kind": "fast_mana", "label": "Permanent Fast Mana Game Changers", "count": 1, "names": fm},
            {"kind": "game_changer", "label": "other Game Changers", "count": 1, "names": other},
        ])
        self.assertIsNone(plan["choose"])
        self.assertEqual(plan["after_minimum"], 4)
        _verify_choices_disjoint(self, plan)

    def test_extra_turn_game_changer_overlap_yields_optimal_single_cut(self):
        # Expropriate is both a Game Changer and an extra-turn card.
        value = bracket(gc=["Expropriate", "G1", "G2", "G3"], turns=["Expropriate", "Time Warp"])
        got = bracket_fixes(value, 3)
        self.assertTrue(got["checked"])
        self.assertEqual(got["cuts"], 1)
        self.assertEqual(got["plans"][0]["fixed"], ["Expropriate"])
        self.assertEqual(got["plans"][0]["choices"], [])
        self.assertEqual(got["plans"][0]["after_minimum"], 3)

    def test_disjoint_game_changers_and_extra_turns_emit_two_choices(self):
        value = bracket(gc=["G1", "G2", "G3", "G4"], turns=["T1", "T2"])
        got = bracket_fixes(value, 3)
        self.assertTrue(got["checked"])
        self.assertEqual(got["cuts"], 2)
        plan = got["plans"][0]
        self.assertEqual(plan["fixed"], [])
        self.assertEqual(plan["choices"], [
            {"kind": "game_changer", "label": "Game Changers", "count": 1, "names": ["G1", "G2", "G3", "G4"]},
            {"kind": "extra_turn", "label": "extra-turn cards", "count": 1, "names": ["T1", "T2"]},
        ])
        self.assertIsNone(plan["choose"])
        self.assertEqual(plan["after_minimum"], 3)
        _verify_choices_disjoint(self, plan)

    def test_exact_count_matches_exhaustive_four_card_graphs_across_all_targets(self):
        names = ("A", "B", "C", "D")
        pairs = list(itertools.combinations(names, 2))
        subsets = [frozenset(combo) for n in range(5) for combo in itertools.combinations(names, n)]
        for mask in range(1 << len(pairs)):
            combos = [(pair, 4 if i % 2 else 5) for i, pair in enumerate(pairs) if mask & (1 << i)]
            for gc, fm, turns in (
                (set(), set(), {"C", "D"}),
                ({"A"}, {"A"}, {"C"}),
                (set(names), {"A", "D"}, {"B", "C"}),
            ):
                value = bracket(gc=gc, fast_mana=fm, mld={"B"}, turns=turns, combos=combos)
                for target in (1, 2, 3, 4, 5):
                    def after(cuts):
                        floors = [floor for pair, floor in combos if not set(pair).intersection(cuts)]
                        return min_bracket(len(gc - cuts), int("B" not in cuts) + floors.count(5),
                                           len(turns - cuts), floors.count(4), len(fm - cuts))
                    expected = min(len(cuts) for cuts in subsets if after(cuts) <= target)
                    got = bracket_fixes(value, target)
                    self.assertTrue(got["checked"])
                    self.assertEqual(got["cuts"], expected, (value, target, got))
                    for plan in got["plans"]:
                        _verify_choices_disjoint(self, plan)
                        self.assertEqual(len(plan["example"]), expected)
                        self.assertEqual(after(set(plan["example"])), plan["after_minimum"])
                        self.assertLessEqual(plan["after_minimum"], target)

    def test_exhaustive_oracle_for_high_power_gc_and_fast_mana_caps(self):
        names = tuple(f"C{i}" for i in range(8))
        subsets = [frozenset(combo) for n in range(9) for combo in itertools.combinations(names, n)]
        for n_gc, n_fm, combos in (
            (7, 0, ()),
            (7, 4, ()),
            (8, 4, ()),
            (8, 5, ()),
            (7, 4, ((("C0", "C4"), 5), (("C1", "C5"), 5))),
        ):
            gc = set(names[:n_gc])
            fm = set(names[:n_fm])
            value = bracket(gc=gc, fast_mana=fm, combos=combos)
            for target in (3, 4, 5):
                def after(cuts):
                    floors = [floor for pair, floor in combos if not set(pair).intersection(cuts)]
                    return min_bracket(len(gc - cuts), floors.count(5), 0, floors.count(4), len(fm - cuts))
                expected = min(len(cuts) for cuts in subsets if after(cuts) <= target)
                got = bracket_fixes(value, target)
                self.assertTrue(got["checked"])
                self.assertEqual(got["cuts"], expected, (n_gc, n_fm, combos, target, got))
                for plan in got["plans"]:
                    _verify_choices_disjoint(self, plan)
                    self.assertEqual(len(plan["example"]), expected)
                    self.assertEqual(after(set(plan["example"])), plan["after_minimum"])
                    self.assertLessEqual(plan["after_minimum"], target)

    def test_unreadable_or_unknown_data_never_gives_an_all_clear_and_budget_is_honest(self):
        for field, value in (("mass_land_denial", None), ("extra_turns", None), ("combos", {"checked": False}),
                             ("unknown_cards", ["Unknown card"]), ("fast_mana_game_changers", None)):
            self.assertFalse(bracket_fixes({**bracket(), field: value}, 3)["checked"])
        # fast_mana must be a subset of game_changers.
        self.assertFalse(bracket_fixes(bracket(gc=["A"], fast_mana=["B"]), 4)["checked"])
        # Old floor 3 is rejected.
        self.assertFalse(bracket_fixes(bracket(combos=[(("A", "B"), 3)]), 2)["checked"])
        self.assertFalse(bracket_fixes(bracket(combos=[(("A", "B"), 4)]), 3, node_budget=0)["checked"])
        self.assertFalse(bracket_fixes(bracket(), True)["checked"])
        for value in (None, {}, "", False):
            self.assertFalse(bracket_fixes({**bracket(), "unknown_cards": value}, 3)["checked"])
        missing = bracket()
        missing.pop("unknown_cards")
        self.assertFalse(bracket_fixes(missing, 3)["checked"])

    def test_game_changer_cuts_can_also_hit_combo_edges_without_extra_cuts(self):
        value = bracket(gc=["B", "C", "D", "E", "F"], combos=[(("A", "B"), 5), (("A", "C"), 5)])
        got = bracket_fixes(value, 3)
        self.assertEqual(got["cuts"], 2)
        self.assertTrue(any(plan["fixed"] == ["B", "C"] for plan in got["plans"]))

    def test_large_game_changer_choice_is_compact_and_target_five_needs_no_cuts(self):
        value = bracket(gc=[f"GC {i}" for i in range(100)])
        answer3 = bracket_fixes(value, 3)
        self.assertEqual(answer3["cuts"], 97)
        self.assertEqual(answer3["plans"][0]["choose"]["count"], 97)
        self.assertEqual(len(answer3["plans"]), 1)
        answer4 = bracket_fixes(value, 4)
        self.assertEqual(answer4["cuts"], 94)
        self.assertEqual(answer4["plans"][0]["choose"]["count"], 94)
        self.assertEqual(bracket_fixes(value, 5)["cuts"], 0)
