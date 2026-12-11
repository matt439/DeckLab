"""Check the public gallery comparison stays paired and reports withheld controls."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts.eval_scan_verifier import panel_inputs, summarize


class VerifierEvaluationTests(unittest.TestCase):
    def test_inputs_require_the_original_labels_and_frame_bytes_in_any_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            panel = Path(tmp)
            (panel / "card.jpg").write_bytes(b"card")
            (panel / "control.jpg").write_bytes(b"control")
            labels = [("card.jpg", {"set": "c19", "collector_number": "165"}), ("control.jpg", None)]
            rows = [{"crop": name + ".jpg", "expected_edition": truth,
                     "frame_sha256": [hashlib.sha256(name.encode()).hexdigest()]}
                    for name, truth in (("control", None), ("card", "c19/165"))]
            def read(rows, digest="original"):
                return list(panel_inputs(panel, {"crops": rows, "labels_sha256": digest}, (labels, "original")))

            self.assertEqual([b"card", b"control"], [data for _, data in read(rows)])
            for bad in (rows[:1], rows * 2, [rows[0], dict(rows[1], expected_edition="fic/302")],
                        [rows[0], dict(rows[1], frame_sha256=rows[0]["frame_sha256"])]):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    read(bad)
            with self.assertRaises(ValueError):
                read(rows, "changed")

    def test_reader_and_checked_decisions_share_denominators_and_preserve_losses(self):
        row = {"crop": "a", "expected_edition": "c19/165", "baseline": None,
               "reader_only": None, "baseline_plus_reader": None, "verified": "c19/165",
               "challenges": {"true_entry_removed": {"edition": None, "reader_edition": "plst/C19-165"}}}
        lost = dict(row, crop="b", baseline="c19/165", baseline_plus_reader="c19/165", verified=None, challenges={})
        control = dict(row, crop="c", expected_edition=None, verified=None, challenges={})
        report = summarize([row, lost, control])
        self.assertEqual({"correct": 1, "withheld": 1}, report["decisions"]["cards/verified"])
        self.assertEqual({"withheld": 1}, report["decisions"]["noncards/verified"])
        self.assertEqual(["b"], report["changes_from_baseline"]["verified/correct_to_withheld"])
        self.assertEqual({"wrong": 1}, report["baseline_withheld_challenges"]["true_entry_removed/reader_only"])
