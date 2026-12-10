"""A correct first suggestion and an accepted edition are different trial outcomes."""
import unittest

from scripts.eval_scan_collector import summarize


class CollectorEvaluation(unittest.TestCase):
    def test_paired_recoveries_losses_and_swap_acceptance(self):
        dark = {"condition": "dark", "expected": {"name": "A"}, "expected_edition": "set/1",
                "accepted": {"name": "A"}, "automatic_edition": None, "storage_edition": "set/1",
                "frame_sha256": ["a", "b"], "milliseconds": 20}
        swap = dict(dark, condition="same-art-handoff", expected_edition=None, storage_edition=None)
        result = summarize([dict(dark, automatic_edition="set/1", storage_edition=None),
                            dict(swap, automatic_edition="set/2")], [dark, swap])
        self.assertEqual(result["dark"]["automatic_edition_recovered"], 1)
        self.assertEqual(result["dark"]["storage_edition_lost"], 1)
        self.assertEqual(result["same-art-handoff"]["name_correct"], 1)
        self.assertEqual(result["same-art-handoff"]["automatic_edition_new_wrong"], 1)
        self.assertEqual(result["same-art-handoff"]["storage_edition_review"], 1)

    def test_comparison_requires_the_same_labelled_images(self):
        old = {"condition": "dark", "expected": {"name": "A"}, "expected_edition": "set/1",
               "frame_sha256": ["a", "b"]}
        with self.assertRaisesRegex(ValueError, "frame_sha256"):
            summarize([dict(old, frame_sha256=["c", "d"])], [old])
        with self.assertRaisesRegex(ValueError, "number of cases"):
            summarize([], [old])
