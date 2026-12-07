"""Learned edition evidence remains optional, calibrated and subject to printing review."""
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from decklab.lib import scan_printing_review, scan_set_model as model


class TestSetModel(unittest.TestCase):
    def test_partial_footer_runs_from_original_pixels_to_a_reviewed_suggestion(self):
        try:
            import cv2  # noqa: F401
            import numpy as np
            from PIL import Image, ImageDraw, ImageFont
        except (ImportError, OSError):
            self.skipTest("Optional scanner image libraries are unavailable")
        image = Image.new("RGB", (1000, 1395), (12, 13, 14))
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=23)
        for pos, word in (((64, 1303), "R 0123/415"), ((64, 1328), "FDN"), ((130, 1328), "EN  ABC")):
            draw.text(pos, word, anchor="lt", font=font, fill=(228, 225, 220))
        draw.ellipse((116, 1334, 121, 1339), fill=(228, 225, 220))
        draw.rectangle((79, 1327, 92, 1349), fill=(12, 13, 14))  # obscure the second letter
        photo = BytesIO()
        image.save(photo, "PNG")
        tensors = []

        class FixtureSession:
            def run(self, outputs, inputs):
                tensors.append(inputs["image"])
                return [np.float32([[6., 0., -1.]])]

        meta = {"labels": ["fdn", "m19", model.UNREADABLE], "temperature": 1., "min_confidence": .98}
        paper = {("m19", "34"): {"name": "Test Card"}, ("fdn", "2"): {"name": "Test Card"}}
        for (code, number), p in paper.items():
            p.update(set=code, collector_number=number)
        corners = ((0, 0), (1, 0), (1, 1), (0, 1))
        with patch.object(model, "_models", return_value={"code": (FixtureSession(), meta)}), \
                patch.object(scan_printing_review.scan_visual, "identify", return_value=None), \
                patch.object(scan_printing_review.scan_printing_footer, "evidence", return_value={}), \
                patch.object(scan_printing_review.cards, "named_printing_keys", return_value=list(paper)), \
                patch.object(scan_printing_review.cards, "printing", side_effect=lambda *key: paper[key]), \
                patch.object(scan_printing_review, "_references", return_value=([], False, False)):
            answer = scan_printing_review.review(photo.getvalue(), "Test Card", corners)
        tensor, = tensors
        self.assertEqual(tensor.shape, (1, 3, 48, 128))
        self.assertEqual(tensor.dtype, np.float32)
        self.assertGreater(tensor.max(), .8)
        self.assertLessEqual(tensor.max(), 1.)
        p, = answer["proposals"]
        self.assertEqual((p["set"], p["set_model_cues"], p["finish"]), ("fdn", ["code"], ""))
        self.assertNotIn("matched_footer", answer)

    def test_missing_pair_does_not_decode_or_classify_a_photo(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(model.scan_set_crops, "patches") as crops:
            self.assertFalse(model.available(Path(tmp)))
            self.assertEqual(model.evidence(b"photo", None, directory=Path(tmp)), {})
            self.assertEqual(model.predict(b"photo", None, directory=Path(tmp)), {})
            for task in model.SIZES:
                for ext in ("onnx", "json"):
                    (Path(tmp) / f"{task}.{ext}").write_bytes(b"broken")
            self.assertFalse(model.available(Path(tmp)))
            self.assertEqual(model.evidence(b"photo", None, directory=Path(tmp)), {})
            crops.assert_not_called()

    def test_closed_set_scores_gate_before_known_name_filter_and_keep_shared_symbols(self):
        scores = {"code": [("fdn", .8), ("blb", .2)], "symbol": [("e600", .995), ("e610", .005)]}
        models = {"code": (None, {"min_confidence": .9}),
                  "symbol": (None, {"min_confidence": .99, "aliases": {"e600": ["abc", "xyz"]}})}
        with patch.object(model, "_predict", return_value=(scores, models)):
            self.assertEqual(model.evidence(b"photo", []), {"symbol": ("abc", "xyz")})
            scores["symbol"] = [(model.UNREADABLE, .995)]
            self.assertEqual(model.evidence(b"photo", []), {})
            scores["code"] = [("blb", 1.)]
            models["code"][1]["min_confidence"] = 1.
            self.assertEqual(model.evidence(b"photo", []), {})

    def test_aliases_reprinted_mark_and_artwork_scope(self):
        original, sibling, other, alias = ("fdn", "37"), ("plst", "FDN-37"), ("fdn", "5"), ("abc", "7")
        keys = {k: {"illustration_id": "same" if k != other else "different"}
                for k in (original, sibling, other, alias)}
        art = {"illustration_id": "same"}
        self.assertEqual(list(model.promote([sibling, original], keys, {"symbol": ("fdn", "abc")}, art)),
                         [sibling, original, alias])
        self.assertEqual(list(model.promote([], keys, {"symbol": ("fdn", "abc"), "code": ("fdn",)}, art)),
                         [original, sibling])
        self.assertEqual(model.promote([], keys, {"code": ("abc",), "symbol": ("fdn",)}, art), {})
        self.assertEqual(model.promote([], keys, {"code": ("xyz",), "symbol": ("fdn",)}, art),
                         {original: ("symbol",), sibling: ("symbol",)})

    def test_native_failure_still_returns_successful_previous_cue(self):
        with patch.object(model, "_models", return_value={"code": (None, {}), "symbol": (None, {})}), \
                patch.object(model.scan_set_crops, "patches", return_value={"code": None, "symbol": None}), \
                patch.object(model, "_scores", side_effect=[[("fdn", 1.)], RuntimeError("native inference error")]):
            self.assertEqual(model.predict(b"fixture", []), {"code": [("fdn", 1.)]})

    def test_a_matching_mystery_booster_face_remains_a_choice_beside_its_possible_original(self):
        original, unknown_source, other = ("ima", "118"), ("mb1", "506"), ("lea", "9")
        keys = {key: {"illustration_id": "shared" if key != other else "old"} for key in (unknown_source, original, other)}
        marks = model.promote([unknown_source, original, other], keys, {"code": ("ima",), "symbol": ("ima",)})
        order = scan_printing_review._candidate_order([unknown_source, original, other], [], None, marks)
        self.assertEqual(order, [unknown_source, original, other])
        self.assertEqual(marks, {original: ("code", "symbol"), unknown_source: ("reprint",)})
        # A cold reference cache still surfaces the possible reprint, with its uncertainty.
        marks = model.promote([], keys, {"code": ("ima",)})
        self.assertEqual(scan_printing_review._candidate_order([], [], None, marks), [original, unknown_source])


if __name__ == "__main__":
    unittest.main()
