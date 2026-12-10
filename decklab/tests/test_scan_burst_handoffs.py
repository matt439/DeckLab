"""Collector text retained in the other whole-card frame can expose a copy change."""

from decklab.lib import scan, scan_burst
from decklab.tests import test_collection_edit as collection


class HandoffTests(collection.CollectionEditTestCase):
    title = "Llanowar Elves"

    def choose(self, lines, weak, reverse=False):
        exact = [self.title, "C 0227", "FDN • EN"]
        pair = ((exact, scan.propose(exact)), (lines, weak))
        return scan_burst.choose(*(reversed(pair) if reverse else pair))[1]

    def test_other_physical_number_withheld_by_normal_reader_blocks_an_edition(self):
        for tail, knows_name in ((["314/280 C"], False), (["314-280'"], True),
                                 (["314", "Wizards of the Coast"], True)):
            weak = scan.propose([self.title] if knows_name else [])
            for reverse in (False, True):
                with self.subTest(tail=tail, reverse=reverse):
                    answer = self.choose([self.title, *tail], weak, reverse)
                    self.assertTrue(answer["frame_conflict"])
                    self.assertEqual(answer.get("agreed_name"), self.title if knows_name else None)
                    self.assertTrue(all(p["how"] == "name" for p in answer["proposals"]))

    def test_years_rules_text_and_uncatalogued_numbers_do_not_dispute_a_printing(self):
        weak = scan.propose([self.title])
        for tail in (["314"], ["314/280 creatures"], ["2020", "Wizards of the Coast"],
                     ["999/999 C"], ["227/300 C"], ["314/280 C", "227/300 C"]):
            with self.subTest(tail=tail):
                result = self.choose([self.title, *tail], weak)
                self.assertNotIn("frame_conflict", result)
                self.assertEqual(result["proposals"][0]["how"], "name and number")

    def test_number_and_rarity_on_an_unidentified_copy_dispute_the_other_frame(self):
        for footer in (["C 0314"], ["0314 C"], ["C", "0314"]):
            weak = scan.propose(footer)
            for reverse in (False, True):
                with self.subTest(footer=footer, reverse=reverse):
                    result = self.choose(footer, weak, reverse)
                    self.assertTrue(result.get("frame_conflict"))
                    self.assertNotIn("agreed_name", result)
                    self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))
