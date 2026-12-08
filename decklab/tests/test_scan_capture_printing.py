"""Automatic printing recovery uses evidence from the same captured card."""
import unittest
from unittest.mock import patch

from decklab.lib import scan, scan_capture_printing as capture
from decklab.lib.api import collection_scan


class CapturePrintingTests(unittest.TestCase):
    def setUp(self):
        self.name = "Solemn Simulacrum"
        self.paper = {key: {"set": key[0], "collector_number": key[1], "name": self.name,
                            "finishes": ["nonfoil", "foil"]} for key in (("dsc", "253"), ("c20", "253"))}
        self.corners = [[0, 0], [1, 0], [1, 1], [0, 1]]
        self.enterContext(patch.object(capture.scan_printing_review, "paper_for", return_value=self.paper))
        self.enterContext(patch.object(capture.scan_set_model, "catalogue", return_value={}))
        self.enterContext(patch.object(capture.scan_focus, "guide_corners", return_value=self.corners))
        self.ocr = self.enterContext(patch.object(capture.scan_printing_footer, "evidence", return_value={}))
        self.reference = self.enterContext(patch.object(capture.scan_printing_review, "confirm_partial", return_value=None))

    def initial(self, sets=(), numbers=()):
        read = dict(name=self.name, name_exact=True, sets=list(sets), numbers=list(numbers), foil=False, language="")
        return dict(read=read, proposals=[scan._proposal(p, self.name, "name", read) for p in self.paper.values()],
                    message="Check the printing.")

    def test_normal_scan_uses_a_straightened_footer_before_review(self):
        initial = self.initial(numbers=["253"])
        self.ocr.return_value = {"set": "dsc", "language": "en", "foil": True}
        with patch.object(collection_scan, "_recognize", return_value=(["first read"], initial)), \
                patch.object(collection_scan, "_unmarked_review", return_value={}):
            result = collection_scan.recognize_capture((b"photo", "jpg"))
        self.assertEqual(result["read"]["sets"], ["DSC"])
        self.assertEqual(result["read"]["numbers"], ["253"])
        [printing] = result["proposals"]
        self.assertEqual((printing["set"], printing["collector_number"], printing["how"], printing["finish"]),
                         ("dsc", "253", "name and number", "foil"))
        self.assertEqual(printing["language"], "en")
        self.reference.assert_not_called()

    def test_paper_printings_that_reproduce_a_footer_still_require_review(self):
        self.paper["plst", "DSC-253"] = dict(self.paper["dsc", "253"], set="plst", collector_number="DSC-253")
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        result = capture.refine(b"photo", self.initial())
        self.assertEqual([p["set"] for p in result["proposals"]], ["dsc", "plst"])
        self.assertTrue(all(p["how"] == "name and number" for p in result["proposals"]))
        self.reference.assert_not_called()

    def test_well_read_pair_can_correct_an_unknown_code_with_same_number(self):
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        with patch.object(capture.cards, "has_set", return_value=False):
            result = capture.refine(b"photo", self.initial(["OSC"], ["253"]))
        self.assertEqual(result["read"]["sets"], ["DSC"])
        self.assertEqual(result["proposals"][0]["how"], "name and number")

    def test_earlier_literal_code_can_complement_rectified_number_and_conflicting_language_stays_unknown(self):
        initial = self.initial(["DSC"])
        initial["read"]["language"] = "ja"
        self.ocr.return_value = {"set": "osc", "number": "253", "language": "en"}
        with patch.object(capture.cards, "has_set", return_value=False):
            result = capture.refine(b"photo", initial)
        self.assertEqual(result["read"]["sets"], ["DSC"])
        self.assertEqual(result["proposals"][0]["how"], "name and number")
        self.assertEqual(result["proposals"][0]["language"], "")

    def test_no_set_registry_still_checks_for_promo_pack_siblings(self):
        self.paper["pdsc", "253p"] = dict(self.paper["dsc", "253"], set="pdsc", collector_number="253p")
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        for via_art in (False, True):
            initial = self.initial()
            if via_art:
                initial["read"].update(name=None, name_exact=False)
                initial["visual"] = {"confidence": "strong", "names": [self.name]}
            result = capture.check_reprints(capture.refine(b"photo", initial))
            self.assertEqual([p["set"] for p in result["proposals"]], ["dsc", "pdsc"])
            self.assertIn("stamp", result["message"])

    def test_conflicting_real_codes_or_numbers_cannot_settle_the_edition(self):
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        for sets, numbers in ((["C20"], ["253"]), (["DSC"], ["252"])):
            with self.subTest(sets=sets, numbers=numbers), patch.object(capture.cards, "has_set", return_value=True):
                result = capture.refine(b"photo", self.initial(sets, numbers))
                self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))
                self.assertIn("disagree", result["message"])
        self.reference.assert_not_called()

    def test_rectified_ocr_spelling_correction_requires_title_number_and_an_unknown_code(self):
        self.ocr.return_value = {"set": "osc", "number": "253"}
        for existing, how in ((False, "name and number"), (True, "name")):
            with self.subTest(existing=existing), patch.object(capture.cards, "has_set", return_value=existing):
                result = capture.refine(b"photo", self.initial())
                self.assertEqual(result["proposals"][0]["how"], how)
                self.assertEqual(result["read"]["sets"], ["OSC"])
                if not existing:
                    self.assertEqual([p["set"] for p in result["proposals"]], ["dsc"])
        self.reference.assert_not_called()

    def test_a_model_name_and_misspelled_code_need_independent_printing_evidence(self):
        initial = self.initial()
        initial["read"].update(name=None, name_exact=False)
        initial["visual"] = {"names": [self.name], "confidence": "strong", "corners": self.corners}
        self.ocr.return_value = {"set": "osc", "number": "253"}
        with patch.object(capture.cards, "has_set", return_value=False):
            unchecked = capture.refine(b"photo", initial)
            self.assertTrue(all(p["how"] == "name" for p in unchecked["proposals"]))
            self.reference.return_value = self.paper["dsc", "253"]
            result = capture.refine(b"photo", initial)
        self.assertEqual(result["proposals"][0]["how"], "art and number")
        self.assertEqual(result["read"]["sets"], ["OSC"])

    def test_reference_confirmation_does_not_invent_a_missing_ocr_field(self):
        self.ocr.return_value = {"number": "253"}
        self.reference.return_value = self.paper["dsc", "253"]
        result = capture.refine(b"photo", self.initial())
        self.assertEqual(result["read"]["sets"], [])
        self.assertEqual(result["proposals"][0]["how"], scan.REFERENCE_MATCH)
        self.assertEqual(result["proposals"][0]["set"], "dsc")

    def test_only_an_independently_identified_name_can_trigger_reference_confirmation(self):
        initial = self.initial(numbers=["253"])
        initial["read"]["name_exact"] = False
        initial["visual"] = {"names": [self.name], "confidence": "review"}
        self.assertIs(capture.refine(b"photo", initial), initial)
        self.ocr.assert_not_called()
        self.reference.assert_not_called()
