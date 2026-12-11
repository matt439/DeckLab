"""A damaged collector set word needs independent evidence from the physical fraction and front."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from decklab.lib import scan_collector_fraction as fraction


class CollectorFractionTest(unittest.TestCase):
    def setUp(self):
        self.name = "Card"
        self.visual = {"confidence": "strong", "names": [self.name], "front_illustration_id": "same-front"}
        self.key = "abc", "12"
        self.paper = {self.key: {"illustration_id": "same-front"}}
        self.registry = {"abc": {"footer": {"status": "own", "families": ["abc"]}}}
        self.sizes = {"abc": 234}
        self.views = [["012/234 U", "AXC • EN"]]
        self.enterContext(patch.object(fraction, "cached_sizes", return_value=self.sizes))
        self.has_set = self.enterContext(patch.object(fraction.scan.cards, "has_set", return_value=False))

    def resolve(self):
        return fraction.resolve(self.views, self.name, self.visual, self.paper, self.registry)

    def test_single_global_neighbour_agrees_with_fraction_and_known_front(self):
        self.assertEqual(self.resolve(), {"set": "abc", "number": "12", "language": "en",
                                          "set_inferred_from_fraction": True, "damaged_set_words": ["axc"]})

    def test_known_competing_code_and_alias_are_left_literal(self):
        self.has_set.return_value = True
        self.assertEqual(self.resolve(), {})
        self.has_set.return_value = False
        self.registry["another"] = {"footer": {"status": "conditional", "families": ["axc"]}}
        self.assertEqual(self.resolve(), {})

    def test_same_size_or_missing_global_rival_metadata_withholds_even_without_card_row(self):
        self.registry["ayc"] = {"footer": {"status": "own", "families": ["ayc"]}}
        self.assertEqual(self.resolve(), {})
        self.sizes["ayc"] = 234
        self.assertEqual(self.resolve(), {})
        self.sizes["ayc"] = 987
        self.assertTrue(self.resolve())
        self.sizes["abc"] = None
        self.assertEqual(self.resolve(), {})

    def test_printing_removed_and_same_front_number_and_stamp_siblings_withhold(self):
        self.paper.clear()
        self.paper["ayc", "12"] = {"illustration_id": "same-front"}
        self.assertEqual(self.resolve(), {})
        self.paper[self.key] = {"illustration_id": "same-front"}
        self.assertEqual(self.resolve(), {})
        self.paper.pop(("ayc", "12"))
        self.paper["plst", "ABC-12"] = {"illustration_id": "different-reference"}
        self.assertEqual(self.resolve(), {})

    def test_full_adjacent_fraction_and_single_consistent_exposure_required(self):
        for views in ([["/234 U", "AXC • EN"]], [["12/234 U", "AXC • EN"]],
                      [["012/234 U"], ["AXC • EN"]], [["012/234 U", "artist", "AXC • EN"]],
                      [["012/234", "AXC • EN"]], [["012/234 U", "AXC • EN"], ["012/235 U"]],
                      [["012/234 U", "AXC • EN"], ["013/234 U"]],
                      [["012/234 U", "AXC • EN"], ["ABC • DE"]]):
            with self.subTest(views=views):
                self.views = views
                self.assertEqual(self.resolve(), {})

    def test_rejects_weak_or_wrong_art_and_nonconventional_front(self):
        for visual in ({"confidence": "review"}, {"names": ["Other"]}, {"front_illustration_id": "other"}):
            with patch.dict(self.visual, visual):
                self.assertEqual(self.resolve(), {})
        self.paper[self.key]["illustration_id_back"] = "back"
        self.assertEqual(self.resolve(), {})

    def test_partial_literal_label_in_another_strip_disputes_fraction_repair(self):
        self.registry["other"] = {"footer": {"status": "own", "families": ["other"]}}
        self.views.append(["OTHER % DE"])
        self.assertEqual(self.resolve(), {})

    def test_known_back_on_numbered_rival_cannot_exclude_its_unknown_front(self):
        self.paper["other", "12"] = {"illustration_id_back": "different-back"}
        self.assertEqual(self.resolve(), {})


class CachedSizesTest(unittest.TestCase):
    def test_total_fallback_corrupt_or_missing_file_cannot_qualify(self):
        with TemporaryDirectory() as tmp, patch.object(fraction.precons, "CACHE", Path(tmp)):
            self.assertEqual(fraction.cached_sizes(), {})
            path = Path(tmp) / "SetList.json"
            path.write_text("{", encoding="utf-8")
            self.assertEqual(fraction.cached_sizes(), {})
            path.write_text(json.dumps({"data": [
                {"code": "AAA", "baseSetSize": 234, "totalSetSize": 238},
                {"code": "BBB", "baseSetSize": 234, "totalSetSize": 234},
                {"code": "CCC", "totalSetSize": 234},
            ]}), encoding="utf-8")
            self.assertEqual(fraction.cached_sizes(), {"aaa": 234, "bbb": None, "ccc": None})
