"""Photographed front identity can separate distinct illustrations sharing a literal footer."""
import unittest
from unittest.mock import Mock, patch

from decklab.lib import scan, scan_collector_line_art as art


class CollectorLineArtTests(unittest.TestCase):
    def setUp(self):
        self.name = "Ajani Steadfast"
        self.source = ("m15", "1")
        self.promo = ("ps14", "1")
        self.paper = {key: {"set": key[0], "collector_number": key[1], "name": self.name,
                            "illustration_id": key[0] + "-front", "finishes": ["foil", "nonfoil"]}
                      for key in (self.source, self.promo)}
        self.enterContext(patch.object(art.scan_printing_review, "paper_for", return_value=self.paper))
        registry = {"m15": {"footer": {"families": ["m15"]}},
                    "ps14": {"set_type": "promo", "parent": "m15", "footer": {"families": ["m15"]}}}
        self.enterContext(patch.object(art.scan_set_model, "catalogue", return_value=registry))
        read = dict(name=self.name, name_exact=True, sets=["M15"], numbers=["1"], set_near_number=True,
                    language="en", foil=False)
        self.answer = {"read": read, "proposals": [scan._proposal(p, self.name, "name and number", read)
                                                   for p in self.paper.values()]}
        self.lookup = Mock(return_value={"confidence": "strong", "names": [self.name],
                                         "front_illustration_id": "m15-front"})

    def resolve(self):
        return art.resolve(b"photo", self.answer, self.lookup)

    def test_same_number_promo_without_a_transcribed_footer_needs_positive_distinguishing_art(self):
        self.answer["proposals"] = self.answer["proposals"][:1]
        promo = art.scan_set_model.catalogue()["ps14"]
        promo["footer"].update(status="conditional", general_families=[], printing_families={"2": ["other"]})
        def check(photos=((b"photo", True),)):
            return art.check_unmapped_promos(self.answer, photos, self.lookup)
        self.assertIs(check(), self.answer)
        for visual in (None, {"confidence": "review", "names": [self.name], "top_illustration_id": "m15-front"},
                       {"confidence": "strong", "names": [self.name], "front_illustration_id": "ps14-front"}):
            self.lookup.return_value = visual
            self.assertTrue(check()["collector_conflict"])
        self.lookup.return_value = {"confidence": "strong", "names": [self.name], "front_illustration_id": "m15-front"}
        for change in ({"illustration_id": "m15-front"}, {"illustration_id": None},
                       {"illustration_id_back": "m15-front"}):
            with patch.dict(self.paper[self.promo], change):
                self.assertTrue(check()["collector_conflict"])
        for change in ({"illustration_id": None}, {"illustration_id_back": "back"},
                       {"illustration_id_front_alt": "split"}):
            with patch.dict(self.paper[self.source], change):
                self.assertTrue(check()["collector_conflict"])
        # A plausible promo can be missing from the catalogue, while its
        # artwork is still represented on a different known edition.
        del self.paper[self.promo]
        self.paper["test", "5"] = dict(self.paper[self.source], set="test", collector_number="5",
                                      illustration_id="ps14-front")
        self.answer["collector_visual"] = self.lookup.return_value
        self.lookup.return_value = dict(self.lookup.return_value, front_illustration_id="ps14-front")
        self.assertTrue(check(((b"ordinary", True), (b"promo", False)))["collector_conflict"])
        self.assertIs(check(), self.answer)
        promo["footer"]["printing_families"]["1"] = ["other"]
        self.answer.pop("collector_visual")
        self.assertIs(check(), self.answer)

    def test_untranscribed_third_printing_keeps_art_and_finish_from_selecting_the_wrong_edition(self):
        # The known promo and the untranscribed promo use the same art and foil stock.
        self.paper[self.source]["finishes"] = ["nonfoil"]
        self.paper[self.promo]["finishes"] = ["foil"]
        unknown = ("promo", "1")
        self.paper[unknown] = dict(self.paper[self.promo], set="promo")
        art.scan_set_model.catalogue()["promo"] = {"set_type": "promo", "parent": "m15",
            "footer": {"status": "uncertain", "families": []}}
        self.lookup.return_value["front_illustration_id"] = "ps14-front"
        narrowed = self.resolve()
        self.assertEqual([self.promo], [(p["set"], p["collector_number"]) for p in narrowed["proposals"]])
        for answer in (self.answer, narrowed):
            result = art.check_unmapped_promos(answer, [(b"photo", True)], self.lookup)
            self.assertTrue(result["collector_conflict"])
            self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))
            self.assertIn(unknown, {(p["set"], p["collector_number"]) for p in result["proposals"]})

    def test_both_known_fronts_can_win_against_the_same_printed_line(self):
        for key in (self.source, self.promo):
            with self.subTest(key=key):
                self.lookup.return_value["front_illustration_id"] = self.paper[key]["illustration_id"]
                result = self.resolve()
                self.assertEqual([key], [(p["set"], p["collector_number"]) for p in result["proposals"]])
                self.assertIs(result["read"], self.answer["read"])

    def test_unknown_shared_and_alternate_faces_keep_both_editions(self):
        promo = self.paper[self.promo]
        for changes in ({"illustration_id": None}, {"illustration_id": "m15-front"},
                        {"illustration_id_back": "m15-front"}, {"illustration_id_front_alt": "m15-front"}):
            with self.subTest(changes=changes), patch.dict(promo, changes):
                self.assertIs(self.answer, self.resolve())
        self.lookup.assert_not_called()

    def test_missing_sibling_and_stamp_variants_do_not_narrow_the_candidates(self):
        for remaining in (self.promo, self.source):
            with patch.dict(self.paper, {remaining: self.paper[remaining]}, clear=True):
                self.assertIs(self.answer, self.resolve())
        reprint = {**self.paper[self.source], "set": "plst", "collector_number": "M15-1", "illustration_id": "new-id"}
        self.paper["plst", "M15-1"] = reprint
        art.scan_set_model.catalogue()["plst"] = {"footer": {"families": []}}
        self.assertIs(self.answer, self.resolve())  # The truncated suggestions omit a possible sibling.
        self.answer["proposals"].append(scan._proposal(reprint, self.name, "name and number", self.answer["read"]))
        self.assertIs(self.answer, self.resolve())

    def test_missing_footer_registry_for_a_known_printing_keeps_the_choice_open(self):
        self.paper["unknown", "1"] = dict(self.paper[self.promo], set="unknown")
        self.assertIs(self.answer, self.resolve())
        self.lookup.assert_not_called()

    def test_unlocalized_field_weak_or_wrong_name_or_unmatched_illustration_withhold(self):
        with patch.dict(self.answer["read"], {"set_near_number": False}):
            self.assertIs(self.answer, self.resolve())
        with patch.dict(self.answer, {"collector_conflict": True}):
            self.assertIs(self.answer, self.resolve())
        self.lookup.assert_not_called()
        for changes in ({"confidence": "review"}, {"names": ["Another Card"]},
                        {"front_illustration_id": "neither"}, {"front_illustration_id": None}):
            with self.subTest(changes=changes), patch.dict(self.lookup.return_value, changes):
                self.assertIs(self.answer, self.resolve())
