"""A review-grade front illustration corroborates a name only with its literal footer."""
import unittest

from decklab.lib import scan, scan_collector_art as art


class CollectorArtTests(unittest.TestCase):
    def setUp(self):
        self.name = "Example Elf"
        self.visual = {"top_name": self.name, "top_illustration_id": "one", "confidence": "review",
                       "names": [self.name, "Another Elf"], "corners": [[0, 0], [1, 0], [1, 1], [0, 1]]}
        self.lines = ["R 0007", "ABC • EN"]
        self.answer = {"read": dict(scan.read_lines(self.lines), name=None), "proposals": []}
        self.fields = {"set": "abc", "number": "7", "language": "en"}
        self.paper = {("abc", "7"): {"illustration_id": "one"},
                      ("plst", "ABC-7"): {"illustration_id": "one"}}

    def test_only_leading_front_can_nominate_a_name(self):
        self.assertEqual(art.candidate(self.answer, self.visual), self.name)
        for visual in (dict(self.visual, top_name="Another Elf"), dict(self.visual, corners=None),
                       dict(self.visual, top_illustration_id=None)):
            self.assertIsNone(art.candidate(self.answer, visual))

    def test_conflicting_titles_and_physical_readings_stay_in_review(self):
        for extra in ({"name_conflict": True}, {"collector_conflict": True}, {"frame_conflict": True},
                      {"read": dict(self.answer["read"], name="Another Elf")},
                      {"read": dict(self.answer["read"], sets=["ABC", "XYZ"])},
                      {"proposals": [dict(how="number", canonical_name="Another Elf")]}):
            self.assertIsNone(art.candidate(dict(self.answer, **extra), self.visual))

    def test_native_pair_requires_agreeing_adjacent_fields_in_original_text(self):
        read = self.answer["read"]
        self.assertEqual(art.native_fields(read, self.lines), self.fields)
        for lines in (["ABC • EN"], ["R 0007", "rules", "ABC • EN"], ["R 0007", "ACB • EN"],
                      ["R 0007", "ABC • DE"], [" /207 R", "ABC • EN"]):
            self.assertEqual(art.native_fields(read, lines), {})
        confusable = ["R O0I2", "ABC • EN"]
        self.assertEqual(scan.read_lines(confusable)["numbers"], ["12"])
        self.assertEqual(art.native_fields(scan.read_lines(confusable), confusable), {})

    def test_missing_source_and_other_illustrations_cannot_confirm_the_name(self):
        self.assertTrue(art.matches(self.name, self.visual, self.fields, self.paper, {}))
        self.assertFalse(art.matches(self.name, self.visual, self.fields,
                                     {("plst", "ABC-7"): self.paper[("plst", "ABC-7")]}, {}))
        self.assertFalse(art.matches(self.name, dict(self.visual, top_illustration_id="other"),
                                     self.fields, self.paper, {}))
        self.assertFalse(art.matches("Another Elf", self.visual, self.fields, self.paper, {}))
