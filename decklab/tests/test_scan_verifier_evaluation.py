"""Check the public gallery comparison stays paired and reports withheld controls."""
import hashlib
import importlib.util
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.eval_scan_verifier import panel_inputs, summarize
from scripts.eval_scan_field_reader import summarize_reads


class VerifierEvaluationTests(unittest.TestCase):
    def test_replay_commands_preserve_their_baseline_and_model_inputs(self):
        from decklab.lib import scan_model
        from scripts import eval_scan_decaf as decaf, eval_scan_phone_crops as crops

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            installed, model, baseline = [directory / filename for filename in ("installed.onnx", "new.onnx", "base.json")]
            cases = [(crops, [directory / "panel", "--compare", baseline], baseline),
                     (crops, [directory / "panel", "--collector-model", model], model),
                     (decaf, [directory / "panel.zip", "--collector-model", model], model),
                     (decaf, [directory / "panel.zip"], installed)]
            for command, arguments, source in cases:
                source.write_bytes(b"existing input")
                argv = [command.__name__, *map(str, arguments), "--out", str(source)]
                with (self.subTest(command=command.__name__, source=source.name),
                      patch.object(sys, "argv", argv), patch.object(scan_model, "COLLECTOR_MODEL", installed),
                      redirect_stderr(StringIO()) as error, self.assertRaises(SystemExit)):
                    command.main()
                self.assertIn("Write the report outside", error.getvalue())
                self.assertEqual(source.read_bytes(), b"existing input")

    @unittest.skipUnless(importlib.util.find_spec("cv2") and shutil.which("node"), "optional scanner evaluation tools")
    def test_pair_with_unreadable_exposures_is_counted_as_withheld(self):
        from decklab.lib import scan, scan_field_reader, scan_model, scan_set_model, scan_visual
        from decklab.lib.api import collection_scan
        from scripts import eval_scan_verifier_pairs as pairs

        def unreadable(*args, **kwargs):
            self.assertIsNone(scan_model.COLLECTOR_MODEL)
            raise scan.OcrUnavailable("Unreadable")

        with (patch.object(pairs, "sample_pairs", return_value=[("c19/221", [b"first", b"second"])]),
              patch.object(pairs, "labels_and_backgrounds", return_value=[]),
              patch.object(scan_set_model, "catalogue", return_value={"c19": {}}),
              patch.object(scan, "engine_status", return_value={"available": True}),
              patch.object(scan_visual, "available", return_value=True),
              patch.object(scan_field_reader, "PaddleReader"),
              patch.object(scan_model, "COLLECTOR_MODEL", Path("installed.onnx")),
              patch.object(collection_scan, "_read_frame", side_effect=unreadable) as read_frame):
            result = pairs.run(None, None)
            self.assertEqual(scan_model.COLLECTOR_MODEL, Path("installed.onnx"))
        self.assertEqual([(b"first", False), (b"second", False)],
                         [(args[0], kwargs["recover_line"]) for args, kwargs in read_frame.call_args_list])
        self.assertEqual(result["summary"]["genuine/verified"], {"withheld": 1})
        self.assertEqual(result["baseline_collector_reader"], "native")
        self.assertEqual(result["presentations"][0]["reasons"], ["missing-original-read"])

    def test_field_comparison_counts_rarity_suffixes_and_keeps_unlocated_fields_in_the_panel(self):
        rows = [
            {"edition": "khc", "frame": 0, "field": "number", "expected": "104", "reads": {"ocr": {"text": "104U"}}},
            {"edition": "khc", "frame": 0, "field": "code", "expected": "KHC", "reads": {"ocr": {"text": "KHC EN"}}},
            {"edition": "c19", "frame": 1, "field": "number", "expected": "221", "reads": {"ocr": {"text": "C19 EN"}}},
            {"edition": "c19", "frame": 1, "field": "code", "expected": "C19", "reads": {}},
        ]
        result = summarize_reads(rows, ["ocr"])
        self.assertEqual(result["physical_poses"], 2)
        self.assertEqual(result["both_fields_correct"], {"ocr": 1})
        for key in ("physical-code", "physical-number"):
            self.assertEqual(result["totals"][key]["ocr"], {"correct": 1, "wrong": 0, "withheld": 1})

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
