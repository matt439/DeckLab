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
        self.assertEqual(result["orientation"], 0.75)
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


class PoorViewRetries(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("optional image-model dependencies unavailable")
        self.np, self.image = np, Image
        self.runtime = object.__new__(scan_visual._Runtime)
        self.runtime.np = np
        self.search = self.enterContext(mock.patch.object(self.runtime, "_search_window"))

    def photo(self, low, high):
        ramp = self.np.linspace(low, high, 160, dtype=self.np.uint8)
        buf = BytesIO()
        with self.image.fromarray(self.np.tile(ramp, (224, 1))) as scene:
            scene.save(buf, "PNG")
        return buf.getvalue()

    def result(self, illustration="a", x=.1, confidence="strong", score=.91):
        return {"confidence": confidence,
                "corners": ((x, .1), (x + .2, .1), (x + .2, .4), (x, .4)),
                "candidates": [{"illustration_id": illustration, "score": score}]}

    def test_low_dynamic_range_is_stretched_once_before_retrying_the_same_view(self):
        weak, strong = self.result("other", confidence="review"), self.result()
        self.search.side_effect = [weak, strong]
        answer = self.runtime.identify(self.photo(16, 62))
        self.assertIs(answer, strong)
        first, second = self.search.call_args_list
        self.assertEqual(first.args[1:], second.args[1:])
        self.assertLess(self.np.ptp(first.args[0][:, :, 0]), 52)
        self.assertGreater(self.np.ptp(second.args[0][:, :, 0]), 230)
        self.assertTrue(self.np.all(second.args[0][:, :, 3] == 255))

    def test_uniform_frame_is_not_stretched_or_searched_repeatedly(self):
        self.search.return_value = None
        self.assertIsNone(self.runtime.identify(self.photo(20, 23)))
        self.search.assert_called_once()

    def test_reflection_retry_reduces_a_local_white_veil_and_keeps_the_original_observation(self):
        expected = self.result()
        self.search.side_effect = [None, expected]
        self.assertIs(self.runtime.identify(self.photo(30, 210)), expected)
        first, second = [call.args[0] for call in self.search.call_args_list]
        self.assertGreater(first[200, -60, 0], second[200, -60, 0])
        self.assertEqual(first[200, 3, 0], second[200, 3, 0])
        self.assertTrue(self.np.all(second[:, :, 3] == 255))

    def test_review_only_match_after_enhancement_leaves_a_background_unidentified(self):
        self.search.side_effect = [None, self.result(confidence="review"), None, None, None, None]
        self.assertIsNone(self.runtime.identify(self.photo(30, 210)))

    def test_overlapping_tiles_return_the_strongest_view_of_the_same_card(self):
        self.enterContext(mock.patch.object(scan_visual, "_reduce_reflection", return_value=None))
        first, second = self.result(score=.88), self.result(x=.11)
        self.search.side_effect = [None, first, None, second, self.result(confidence="review")]
        self.assertIs(self.runtime.identify(self.photo(12, 239)), second)
        tiles = self.search.call_args_list[1:]
        self.assertEqual(len({call.args[1] for call in tiles}), 4)
        self.assertTrue(all(call.kwargs == {"tile": True} for call in tiles))

    def test_two_physical_cards_or_two_competing_artworks_cannot_win_a_tile_retry(self):
        self.enterContext(mock.patch.object(scan_visual, "_reduce_reflection", return_value=None))
        for rival in (self.result(x=.61), self.result("other"), self.result("other", x=.61)):
            with self.subTest(rival=rival):
                self.search.side_effect = [None, self.result(), None, rival]
                self.assertIsNone(self.runtime.identify(self.photo(10, 234)))

    def test_recovery_preserves_uncertainty_when_another_location_is_visible(self):
        weak = self.result(confidence="review")
        for limits in ((12, 52), (13, 242)):
            with self.subTest(limits=limits):
                self.search.side_effect = [weak, self.result(x=.64)]
                self.assertIs(self.runtime.identify(self.photo(*limits)), weak)

    def test_expected_name_skips_retries_only_for_matching_single_candidate_review(self):
        weak = self.result(confidence="review")
        strong = self.result(confidence="strong")
        multi = {
            "confidence": "review",
            "corners": weak["corners"],
            "candidates": [
                {"illustration_id": "a", "score": .65},
                {"illustration_id": "b", "score": .62},
            ],
        }
        photo = self.photo(30, 210)
        with mock.patch.object(scan_visual, "card_name", side_effect=lambda hit: "First card" if hit["illustration_id"] == "a" else "Second card"):
            # Matching expected_name with a single-candidate review skips reflection/tile retries.
            self.search.reset_mock()
            self.search.side_effect = [weak, strong]
            answer = self.runtime.identify(photo, expected_name="First card")
            self.assertIs(answer, weak)
            self.assertEqual(answer["confidence"], "review")
            self.search.assert_called_once()

            # expected_name=None, mismatched expected_name, and multi-candidate review still run retries.
            for label, initial, expected in (
                    ("none", weak, None),
                    ("mismatch", weak, "Other card"),
                    ("multi", multi, "First card"),
            ):
                with self.subTest(case=label):
                    self.search.reset_mock()
                    self.search.side_effect = [initial, strong]
                    answer = self.runtime.identify(photo, expected_name=expected)
                    self.assertIs(answer, strong)
                    self.assertEqual(self.search.call_count, 2)

    def test_expected_name_runs_enhancement_for_multi_printing_cards_but_skips_tiles(self):
        weak = self.result(confidence="review")
        strong = self.result(confidence="strong")
        multi = {
            "confidence": "review",
            "corners": weak["corners"],
            "candidates": [
                {"illustration_id": "a", "score": .65},
                {"illustration_id": "b", "score": .62},
            ],
        }
        photo = self.photo(30, 210)
        two_printings = [
            {"name": "First card", "set": "fdn", "collector_number": "723", "games": ["paper"]},
            {"name": "First card", "set": "brr", "collector_number": "1", "games": ["paper"]},
        ]
        one_printing = two_printings[:1]
        with mock.patch.object(scan_visual, "card_name",
                               side_effect=lambda hit: "First card" if hit["illustration_id"] == "a" else "Second card"):
            # Multi-printing card runs enhancement retry so strong / front_illustration_id is not suppressed.
            with mock.patch.object(scan_visual.cards, "printings", return_value=two_printings):
                self.search.reset_mock()
                self.search.side_effect = [weak, strong]
                answer = self.runtime.identify(photo, expected_name="First card")
                self.assertIs(answer, strong)
                self.assertEqual(self.search.call_count, 2)

                # When enhancement stays review on a matching top candidate, skip all 4 corner tiles.
                self.search.reset_mock()
                self.search.side_effect = [multi, self.result("b", confidence="review")]
                answer = self.runtime.identify(photo, expected_name="First card")
                self.assertIs(answer, multi)
                self.assertEqual(self.search.call_count, 2)

            # Single-printing card still returns single-candidate review immediately on first pass.
            with mock.patch.object(scan_visual.cards, "printings", return_value=one_printing):
                self.search.reset_mock()
                self.search.side_effect = [weak, strong]
                answer = self.runtime.identify(photo, expected_name="First card")
                self.assertIs(answer, weak)
                self.assertEqual(self.search.call_count, 1)

    def test_full_frame_initial_detection_skips_wasted_corner_tiles(self):
        full_frame = {
            "confidence": "review",
            "corners": ((.08, .08), (.92, .08), (.92, .88), (.08, .88)),
            "candidates": [{"illustration_id": "a", "score": .65}],
        }
        small_card = self.result(confidence="review")
        photo = self.photo(30, 210)
        self.search.side_effect = [full_frame, self.result("b", confidence="review")]
        self.assertIs(self.runtime.identify(photo), full_frame)
        self.assertEqual(self.search.call_count, 2)

        self.search.reset_mock()
        self.search.side_effect = [small_card, self.result("b", confidence="review"), None, None, None, None]
        self.assertIs(self.runtime.identify(photo), small_card)
        self.assertEqual(self.search.call_count, 6)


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


class FastDecodeTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("optional image-model dependencies unavailable")
        self.np, self.image = np, Image

    def _encode(self, mode, size, color, fmt):
        buf = BytesIO()
        with self.image.new(mode, size, color) as img:
            img.save(buf, format=fmt)
        return buf.getvalue()

    def test_opencv_decode_matches_pillow_on_png_and_jpeg_and_falls_back(self):
        import builtins
        try:
            import cv2
        except ImportError:
            self.skipTest("optional OpenCV unavailable")
        real_import = builtins.__import__

        def without_cv2(name, *args, **kwargs):
            if name == "cv2":
                raise ImportError("no cv2")
            return real_import(name, *args, **kwargs)

        for mode, size, color, fmt, tol in (
                ("RGB", (320, 480), (20, 80, 170), "PNG", 0),
                ("L", (800, 1200), 110, "PNG", 0),
                ("RGB", (900, 1200), (40, 130, 200), "JPEG", 3),
        ):
            photo = self._encode(mode, size, color, fmt)
            with self.subTest(mode=mode, fmt=fmt):
                fast = scan_visual._decode_scene(self.np, photo)
                with mock.patch.object(builtins, "__import__", side_effect=without_cv2):
                    fallback = scan_visual._decode_scene(self.np, photo)
                self.assertEqual(fast.shape, fallback.shape)
                self.assertEqual(fast.dtype, self.np.uint8)
                self.assertTrue(self.np.all(fast[:, :, 3] == 255))
                self.assertLessEqual(int(self.np.max(self.np.abs(fast.astype(int) - fallback.astype(int)))), tol)

        png = self._encode("RGB", (320, 480), (20, 80, 170), "PNG")
        with mock.patch.object(cv2, "imdecode", return_value=None):
            recovered = scan_visual._decode_scene(self.np, png)
        self.assertEqual(recovered.shape, (640, 427, 4))
        self.assertEqual(recovered[0, 0].tolist(), [20, 80, 170, 255])

        with mock.patch.object(cv2, "imdecode", side_effect=cv2.error("decode error")):
            recovered = scan_visual._decode_scene(self.np, png)
        self.assertEqual(recovered[0, 0].tolist(), [20, 80, 170, 255])

        self.assertIsNone(scan_visual._decode_scene(self.np, self._encode("RGB", (8, 8), (0, 0, 0), "PNG")))
        with self.assertRaises(ValueError):
            scan_visual._decode_scene(self.np, b"not an image")

    def test_answer_records_orientation_only_when_supplied(self):
        arts = [{"name": "Card A", "illustration_id": "a", "set": "set", "collector_number": "1"},
                {"name": "Card B", "illustration_id": "b", "set": "set", "collector_number": "2"}]
        quad = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
        plain = scan_visual._answer(arts, [0, 1], [.9, .6], quad)
        self.assertNotIn("orientation", plain)
        oriented = scan_visual._answer(arts, [0, 1], [.9, .6], quad, 0.91234)
        self.assertEqual(oriented["orientation"], 0.9123)
