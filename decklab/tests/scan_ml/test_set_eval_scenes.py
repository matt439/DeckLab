"""Check whole-card benchmark truth independently of installed weights or card images."""
from types import SimpleNamespace
import importlib.util
import sys
import unittest
from unittest.mock import patch

from scripts.set_models.lib.set_eval_geometry import corner_error, estimated_corners


class SetCornerPerturbations(unittest.TestCase):
    def test_paired_errors_follow_true_card_scale_and_orientation(self):
        shape = (710, 510)
        quad = [[.79, .13], [.79, .89], [.09, .89], [.09, .13]]  # sideways card
        self.assertEqual(0, corner_error(quad, estimated_corners(quad, "exact", 12, shape), shape))
        self.assertIsNone(estimated_corners(quad, "missing", 12, shape))
        mild = estimated_corners(quad, "mild", 12, shape)
        severe = estimated_corners(quad, "severe", 12, shape)
        self.assertEqual(mild, estimated_corners(quad, "mild", 12, shape))
        self.assertGreater(corner_error(quad, severe, shape), 3 * corner_error(quad, mild, shape))
        # The estimate includes perspective: the two diagonals have different midpoints.
        self.assertNotAlmostEqual(mild[0][1] + mild[2][1], mild[1][1] + mild[3][1])


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("cv2", "numpy", "PIL")),
                     "optional OpenCV, NumPy and Pillow scene renderer")
class SetSceneEvaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.set_models import eval_set_model_scenes as scenes
        cls.scenes = scenes

    def test_detector_error_changes_only_reported_corners_and_clipped_roi_truth(self):
        scenes = self.scenes
        scene = scenes.Scene("lea", None, None, "core_unmarked", "1993")
        front, marks = scenes.scene_front(scene, None, 4)
        slots = scenes.cue_slots(scene, marks)
        def view(condition):
            return scenes.render_camera(front, marks, condition, 4, slots=slots)
        exact = view("clear")
        estimated = view("corners_mild")
        self.assertEqual(exact[0], estimated[0])
        self.assertEqual(exact[2]["quad"], estimated[2]["quad"])
        self.assertNotEqual(exact[1], estimated[1])
        self.assertEqual(exact[0], view("miss_scene")[0])
        self.assertIsNone(view("miss_scene")[1])
        for mode, codes, symbols in (("clip_symbol", 1., 0.), ("clip_footer", 0., 1.), ("clip_both", 0., 0.)):
            geom = view(mode)[2]["slots"]
            self.assertAlmostEqual(codes, geom["code"]["in_frame"], places=3)
            self.assertAlmostEqual(symbols, geom["symbol"]["in_frame"], places=3)
        for cue in ("symbol", "code"):
            clipped_slot = view("clip_half_" + cue)[2]["slots"][cue]
            self.assertAlmostEqual(.5, clipped_slot["in_frame"], delta=.02)
            self.assertEqual("partial_mark", scenes.cue_truth("ink", "clip_half_" + cue, clipped_slot))
            self.assertEqual("clipped", scenes.cue_truth(None, "clip_half_" + cue, clipped_slot))
        symbol_slot = exact[2]["slots"]["symbol"]
        self.assertEqual("empty", scenes.cue_truth(None, "clear", symbol_slot))
        self.assertEqual("obscured", scenes.cue_truth(None, "obscured", symbol_slot))
        self.assertNotEqual(exact[0], view("obscured")[0])

    def test_physical_ambiguity_uses_actual_resolvers_and_language(self):
        s = self.scenes
        scene = s.Scene("lea", None, None, "core_unmarked", "1993")
        sets = {k: {"name": k, "symbol": {"can_be_absent": k != "6ed", "status": "unmarked" if k != "6ed" else "own"}}
                for k in ("lea", "leb", "2ed", "5ed", "6ed")}
        rows, entries = s.known_candidates(scene, sets, {"code": {}, "symbol": {}})
        with patch.object(s.set_model, "catalogue", return_value=sets):
            result = s.physical_candidates(rows, entries, {}, {"symbol": "absent"}, SimpleNamespace(models=None))
            covered = s.physical_candidates(rows, entries, {}, {"symbol": "unreadable"}, SimpleNamespace(models=None))
        self.assertTrue({"lea", "leb"} <= set(result["set_suggestions"]))
        self.assertNotIn(["5ed", "2"], result["unmarked_printings"])
        self.assertFalse(covered["set_suggestions"])
        self.assertFalse(covered["unmarked_printings"])
        self.assertEqual(len(sets), covered["catalogue_choices"])

    def test_full_suite_covers_literal_controls_without_physical_claims(self):
        s = self.scenes
        meta = {"code": {"labels": ["fdn", "other", "_absent", "_unreadable"],
                         "aliases": {"fdn": ["fdn", "tfdn"]}, "catalogue_sha256": "present"},
                "symbol": {"labels": ["e001", "e002", "_absent", "_unreadable"],
                           "aliases": {"e001": ["fdn", "tfdn"], "e002": []}}}
        scenes = s.scene_list(meta, 123, sys.maxsize, "expanded")
        self.assertEqual({"fdn", "other"}, {x.code for x in scenes if x.code})
        self.assertEqual({"e001", "e002"}, {x.glyph for x in scenes if x.glyph})
        self.assertTrue(any(x.physical == "tfdn" and x.code == "fdn" for x in scenes))
        self.assertTrue(all(not x.physical for x in scenes if x.code == "other" or x.glyph == "e002"))

    def test_evaluate_passes_models_dir_path_to_bind_catalogue(self):
        import hashlib
        import json
        import tempfile
        from pathlib import Path
        from PIL import Image

        s = self.scenes
        with tempfile.TemporaryDirectory(prefix="decklab-scenes-") as tmp:
            models = Path(tmp)
            cat_bytes = json.dumps({"schema": 1, "sets": {"fdn": {"name": "Foundations", "symbol": {"families": [], "status": "own"}, "footer": {"families": ["FDN"], "status": "own"}}}, "symbol_assets": {}, "catalogue_icons": {}}).encode("utf-8")
            (models / "paper-set-catalogue.json").write_bytes(cat_bytes)
            cat_sha = hashlib.sha256(cat_bytes).hexdigest()
            for task in ("code", "symbol"):
                (models / f"{task}.onnx").write_bytes(b"")
                meta = {"labels": ["fdn", "_absent", "_unreadable"], "aliases": {"fdn": ["fdn"]},
                        "catalogue_sha256": cat_sha, "min_confidence": 0.9, "temperature": 1.0}
                (models / f"{task}.json").write_text(json.dumps(meta), encoding="utf-8")
            font_path = models / "dummy.ttf"
            font_path.write_bytes(b"")
            args = SimpleNamespace(models=models, font=font_path, seed=1, cases=1, suite="core",
                                   require_frozen=False, out=None)
            seen_dirs = []

            def fake_bind(meta, directory, task):
                seen_dirs.append((directory, task))
                return dict(meta)

            fake_font = SimpleNamespace(path=None, getname=lambda: ("Dummy", "Regular"))
            fake_photo = Image.new("RGB", (64, 64))
            fake_scene = s.Scene("fdn", "fdn", None, "modern", "2015")
            with patch.object(s.set_model, "available", return_value=True), \
                    patch.object(s.set_model, "_bind_catalogue", side_effect=fake_bind), \
                    patch.object(s.set_model, "_predict", return_value=({}, {}, set())), \
                    patch.object(s.set_model, "classify_scores", return_value=({}, {"code": "unreadable", "symbol": "unreadable"}, {})), \
                    patch.object(s, "classic_typeface", return_value=fake_font), \
                    patch.object(s.ImageFont, "truetype", return_value=fake_font), \
                    patch.object(s, "scene_list", return_value=[fake_scene]), \
                    patch.object(s, "scene_front", return_value=(fake_photo, {})), \
                    patch.object(s, "render_camera", return_value=(fake_photo, None, {"slots": {}, "quad": [], "error": None})):
                s.evaluate(args)
            self.assertEqual(seen_dirs, [(models, "code"), (models, "symbol")])
