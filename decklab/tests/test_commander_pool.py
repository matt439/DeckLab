"""Commander finder pool ranking over synthetic card identities."""
import unittest
from unittest import mock

from decklab.lib.decks import commander_pool
from decklab.lib.stats import role_targets


def _card(name, colour, printings):
    return {"name": name, "color_identity": [colour], "commander_legality": "legal",
            "type_line": "Legendary Creature — Example", "printings": list(range(printings))}


def _pairing(first, second):
    names = {first["name"], second["name"]}
    if names == {"Élan", "Rare Partner"} or names == {"Common One", "Common Two"}:
        return "partner with"
    return None


class SearchedPairTests(unittest.TestCase):
    def setUp(self):
        self.known = {card["name"]: card for card in (
            _card("Common One", "W", 9), _card("Common Two", "B", 8),
            _card("Élan", "G", 2), _card("Rare Partner", "U", 1))}
        self.free = dict.fromkeys(self.known, 1)

    def pairs(self, query="", pairing=_pairing):
        return commander_pool.pairs(self.free, self.known.get, lambda card: True, pairing,
                                    role_targets.CATEGORIES, max_pairable=2, query=query)

    def test_unique_search_can_reach_eligible_partner_outside_general_browse_cap(self):
        browsed, browse_caps = self.pairs()
        self.assertEqual([row["names"] for row in browsed], [["Common One", "Common Two"]])
        self.assertEqual(browse_caps, {"found": 1, "left_out": 0, "untried": 2})
        searched, search_caps = self.pairs("elan")
        self.assertEqual([row["name"] for row in searched], ["Rare Partner and Élan"])
        self.assertEqual(searched[0]["colours"], ["U", "G"])
        self.assertEqual(search_caps, {"found": 1, "left_out": 0, "untried": 0})

    def test_unique_search_still_bounds_comparisons_and_reports_untried_halves(self):
        pairing = mock.Mock(side_effect=_pairing)
        with mock.patch.object(commander_pool, "_MAX_PAIR_CHECKS", 2):
            rows, caps = self.pairs("élan", pairing)
        self.assertEqual(rows, [])
        self.assertEqual(caps, {"found": 0, "left_out": 0, "untried": 1})
        self.assertEqual(pairing.call_count, 2)
