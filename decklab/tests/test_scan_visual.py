"""The local artwork matcher can abstain even when the gallery returns a nearest artwork."""
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from unittest import mock

from decklab.lib import scan_model, scan_trace, scan_visual


class IllustrationEvidence(unittest.TestCase):
    def setUp(self):
        self.arts = [{"name": name, "illustration_id": id_, "set": "set", "collector_number": "1"}
                     for name, id_ in (("First card", "a"), ("Second card", "b"),
                                       ("Whiteout", scan_visual.BLANK_ILLUSTRATION))]
        self.quad = ((20, 10), (160, 10), (160, 206), (20, 206))

    def test_geometry_abstains_on_background_and_keeps_a_rotated_card(self):
        self.assertTrue(scan_visual._usable_quad(self.quad, .9, 180, 240))
        self.assertTrue(scan_visual._usable_quad(self.quad[2:] + self.quad[:2], .9, 180, 240))
        self.assertFalse(scan_visual._usable_quad(self.quad, .3, 180, 240))
        self.assertFalse(scan_visual._usable_quad(self.quad, float("nan"), 180, 240))
        self.assertFalse(scan_visual._usable_quad(self.quad[::-1], .9, 180, 240))
        self.assertFalse(scan_visual._usable_quad([(x / 5, y / 5) for x, y in self.quad], .9, 180, 240))

    def test_separated_strong_art_returns_only_the_one_representative(self):
        result = scan_visual._answer(self.arts, [0, 1], [.86, .75], self.quad)
        self.assertEqual(result["confidence"], "strong")
        self.assertEqual(result["corners"], self.quad)
        self.assertEqual(result["candidates"], [dict(self.arts[0], score=.86)])

    def test_close_runner_up_keeps_both_choices_in_review(self):
        result = scan_visual._answer(self.arts, [0, 1, 2], [.86, .82, .67], self.quad)
        self.assertEqual(result["confidence"], "review")
        self.assertEqual([r["name"] for r in result["candidates"]], ["First card", "Second card"])
        self.assertNotIn("score", self.arts[0])

    def test_low_score_or_blank_illustration_returns_no_runner_up(self):
        self.assertIsNone(scan_visual._answer(self.arts, [0, 1], [.59, .56], self.quad))
        self.assertIsNone(scan_visual._answer(self.arts, [2, 1], [.96, .72], self.quad))
        self.assertIsNone(scan_visual._answer(self.arts, [-1, 0], [.96, .72], self.quad))

    def test_weak_runner_up_is_not_shown_with_a_reviewable_top_match(self):
        result = scan_visual._answer(self.arts, [0, 1], [.72, .62], self.quad)
        self.assertEqual(result["confidence"], "review")
        self.assertEqual([r["name"] for r in result["candidates"]], ["First card"])

    def test_diagnostics_keep_art_scores_and_explain_why_candidates_are_hidden(self):
        with scan_trace.capture() as trace, scan_trace.frame("alternate"):
            result = scan_visual._answer(self.arts, [0, 1], [.72, .62], self.quad)
            rejected = scan_visual._answer(self.arts, [0, 1], [.59, .55], self.quad)
        self.assertEqual([r["name"] for r in result["candidates"]], ["First card"])
        self.assertIsNone(rejected)
        first, second = trace
        self.assertEqual((first["stage"], first["frame"], first["top_margin"]), ("artwork-search", "alternate", .1))
        self.assertEqual([(c["name"], c["score"], c["eligible"]) for c in first["candidates"]],
                         [("First card", .72, True), ("Second card", .62, False)])
        self.assertEqual(second["outcome"], "score-below-review")
        self.assertTrue(all(not c["eligible"] for c in second["candidates"]))

    def test_pinned_graph_contract_works_in_scene_pixels_and_returns_normalized_corners(self):
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("optional image-model dependencies unavailable")
        runtime = object.__new__(scan_visual._Runtime)
        runtime.np = np
        runtime.arts = self.arts
        runtime.mask = np.ones(len(self.arts), dtype=np.float32)
        quad = np.array([[64, 38], [192, 38], [192, 218], [64, 218]], dtype=np.float32)
        runtime.detector = mock.Mock()
        runtime.detector.run.return_value = [quad, np.array([3, 0]), np.array([128, 128]), np.array(64)]
        runtime.embedder = mock.Mock()
        embeddings = object()
        runtime.embedder.run.return_value = [embeddings]
        runtime.search = mock.Mock()
        runtime.search.run.return_value = [np.array([0, 1]), np.array([.9, .64])]
        photo = BytesIO()
        with Image.new("RGB", (200, 320), (20, 80, 170)) as image:
            image.save(photo, format="PNG")
        result = runtime.identify(photo.getvalue())
        self.assertEqual(result["confidence"], "strong")
        self.assertEqual(runtime.detector.run.call_count, 2)
        for call in runtime.detector.run.call_args_list:
            window = call.args[1]["window"]
            self.assertEqual(window.shape, (256, 256, 4))
            self.assertEqual(window[0, 0].tolist(), [20, 80, 170, 255])
        batch = runtime.embedder.run.call_args.args[1]
        self.assertEqual(batch["scene"].shape, (640, 400, 4))
        self.assertEqual(batch["quad"].dtype, np.float32)
        expected = np.asarray(result["corners"]) * [400, 640]
        np.testing.assert_allclose(expected, batch["quad"])
        self.assertTrue(result["corners"][0][0] < .5 < result["corners"][2][0])
        runtime.search.run.assert_called_once_with(None, {"embeddings": embeddings, "mask": runtime.mask})


class OptionalLocalRuntime(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = directory / "fixture.onnx"
        self.enterContext(mock.patch.object(scan_model, "MODEL_DIR", directory))
        self.enterContext(mock.patch.object(scan_model, "ASSETS", {self.file.name: (3, "fixture")}))
        self.enterContext(mock.patch.multiple(scan_visual, _loaded=None, _generation=None, _retry_at=0))
        self.verified = self.enterContext(mock.patch.object(scan_model, "verified", return_value=True))
        self.loader = self.enterContext(mock.patch.object(scan_visual, "_Runtime"))

    def test_missing_or_truncated_models_do_not_load_optional_packages(self):
        self.assertFalse(scan_visual.available())
        self.file.write_bytes(b"x")
        self.assertIsNone(scan_visual.identify(b"input"))
        self.verified.assert_not_called()
        self.loader.assert_not_called()

    def test_concurrent_initial_users_load_one_verified_model(self):
        self.file.write_bytes(b"abc")
        with ThreadPoolExecutor(max_workers=4) as executor:
            available = list(executor.map(lambda _: scan_visual.available(), range(8)))
        self.assertTrue(all(available))
        self.verified.assert_called_once()
        self.loader.assert_called_once()

    def test_damaged_asset_is_refused_then_its_replacement_is_checked(self):
        self.file.write_bytes(b"bad")
        self.verified.side_effect = [False, True]
        self.assertFalse(scan_visual.available())
        self.assertFalse(scan_visual.available())
        self.loader.assert_not_called()
        timestamp = self.file.stat().st_mtime_ns + 10_000_000_000
        self.file.write_bytes(b"new")
        os.utime(self.file, ns=(timestamp, timestamp))
        self.assertTrue(scan_visual.available())
        self.assertEqual(self.verified.call_count, 2)
        self.loader.assert_called_once()

    def test_backend_load_or_inference_failures_leave_ocr_usable(self):
        self.file.write_bytes(b"abc")
        self.loader.side_effect = ImportError("missing native library")
        with self.assertLogs(scan_visual.__name__, "WARNING"):
            self.assertIsNone(scan_visual.identify(b"photo"))
        self.assertFalse(scan_visual.available())
        self.loader.assert_called_once()
        runtime = mock.Mock()
        runtime.identify.side_effect = RuntimeError("graph failed")
        with mock.patch.object(scan_visual, "_runtime", return_value=runtime):
            self.assertIsNone(scan_visual.identify(b"photo"))

    def test_invalid_or_oversized_input_never_loads_the_model(self):
        self.file.write_bytes(b"abc")
        for photo in (None, "", b"", bytes(4 * 1024 * 1024 + 1)):
            self.assertIsNone(scan_visual.identify(photo))
        self.loader.assert_not_called()
