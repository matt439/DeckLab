"""A correct first suggestion and an accepted edition are different trial outcomes."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from scripts.eval_scan_collector import summarize


class CollectorEvaluation(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_first_printing_uses_the_review_order_and_is_not_an_automatic_match(self):
        answer = {"read": {"name": "One Card", "name_exact": True, "sets": ["END"], "numbers": []},
                  "proposals": [{"name": "One Card", "how": "name", "set": code,
                                 "collector_number": "1", "finishes": ["foil", "nonfoil"]}
                                for code in ("abc", "end")]}
        script = Path(__file__).resolve().parents[2] / "scripts" / "eval_scan_decisions.cjs"
        run = subprocess.run(["node", script], input=json.dumps([answer]), encoding="utf-8",
                             capture_output=True, timeout=10, check=True)
        row, = json.loads(run.stdout)
        self.assertEqual(row["first_edition"], "end/1")
        self.assertIsNone(row["automatic_edition"])
        self.assertEqual(row["accepted"], {"name": "One Card"})

    def test_read_counts_measure_ocr_calls_once_even_when_an_earlier_crop_wins(self):
        row = {"condition": "dim", "expected": {"name": "A"}, "expected_edition": "a/1",
               "accepted": {}, "automatic_edition": None, "storage_edition": None, "milliseconds": 20,
               "collector_retry": [{"source": "primary", "outcome": "read-panel"},
                                   {"source": "primary", "outcome": "unresolved"},
                                   {"source": "primary", "outcome": "corroborated-edition"}]}
        counts = summarize([row])["dim"]
        self.assertEqual(counts["genuine_panel_reads"], 1)
        self.assertEqual(counts["collector_panel_matches"], 1)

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

    def test_baseline_comparison_includes_photos_without_a_card(self):
        old = {"condition": "control", "expected": None, "expected_edition": None,
               "accepted": {}, "automatic_edition": None, "storage_edition": None,
               "frame_sha256": ["photo"], "milliseconds": 35}
        scores = summarize([dict(old, accepted={"name": "One Card"})], [old])["control"]
        self.assertEqual(scores["name_new_wrong"], 1)
        self.assertEqual(scores["storage_edition_review"], 1)
