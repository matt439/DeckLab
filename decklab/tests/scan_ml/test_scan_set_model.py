"""Learned edition evidence remains optional, calibrated and subject to printing review."""
from io import BytesIO
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from decklab.lib.scan import set_model as model
from decklab.lib.scan.eval import ocr as scan, printing_review as scan_printing_review


class TestSetModel(unittest.TestCase):
    def test_absence_needs_a_readable_context_and_separate_confidence(self):
        meta = {"min_confidence": .7, "min_absence_confidence": .95}
        models = {"symbol": (None, meta), "code": (None, meta)}
        def classify(label, probability, context):
            return model.classify_scores({"symbol": [(label, probability)]}, models, context)
        self.assertEqual(classify("_absent", .99, {"symbol"})[:2], ({}, {"symbol": "absent", "code": "unreadable"}))
        for label, prob, context in [("_absent", .94, {"symbol"}), ("_absent", .99, set()),
                                     ("_unreadable", .99, {"symbol"}), ("e600", 1., {"symbol"})]:
            votes, states, observed = classify(label, prob, context)
            self.assertFalse(votes)
            self.assertEqual(states["symbol"], "unreadable")
            self.assertEqual(observed, {})

    def test_two_independently_observed_legacy_regions_can_support_an_unmarked_symbol(self):
        meta = {"min_confidence": .8, "min_absence_confidence": .95}
        models = {"symbol": (None, meta), "code": (None, meta)}
        scores = {"symbol": [("_unreadable", .91)], "code": [("_absent", .99)]}
        _, states, seen = model.classify_scores(scores, models, {"symbol", "code"})
        self.assertEqual(states, {"symbol": "absent", "code": "absent"})
        self.assertEqual(seen["symbol"]["label"], "_unreadable")
        self.assertEqual(seen["symbol"]["absence_basis"], "clear_type_line_and_legacy_footer")
        self.assertEqual(model.classify_scores(scores, models, {"code"})[1]["symbol"], "unreadable")
        scores["symbol"] = [("some-mark", .12)]
        self.assertEqual(model.classify_scores(scores, models, {"symbol", "code"})[1]["symbol"], "absent")
        scores["symbol"] = [("some-mark", .97)]
        self.assertEqual(model.classify_scores(scores, models, {"symbol", "code"})[1]["symbol"], "unreadable")

    def test_catalogue_words_and_icons_remain_observations_distinct_from_printing_votes(self):
        for label in ("xy", "abc", "abcd", "prm05", "pmps06"):
            meta = {"min_confidence": .9, "catalogue_sha256": "fixture", "aliases": {},
                    "catalogue_matches": {label: [label]}}
            votes, states, observed = model.classify_scores({"code": [(label, .98)]}, {"code": (None, meta)}, set())
            self.assertEqual(votes, {})
            self.assertEqual(states, {"code": "present"})
            self.assertEqual(observed["code"], {"label": label, "confidence": .98, "catalogue_matches": [label]})
        meta = {"min_confidence": .9, "aliases": {"icon": []}, "catalogue_matches": {"icon": ["xyz"]}}
        votes, _, observed = model.classify_scores({"symbol": [("icon", .98)]}, {"symbol": (None, meta)}, set())
        self.assertEqual(votes, {})
        self.assertEqual(observed["symbol"]["catalogue_matches"], ["xyz"])

    def test_registry_separates_printed_symbol_family_from_shared_catalogue_art_and_unmarked_face(self):
        def row(status, families):
            return {"symbol": {"status": status, "families": families}, "footer": {"status": "uncertain", "families": []}}
        registry = {"schema": 1, "sets": {"own": row("own", ["own"]), "alt": row("uncertain", []),
                                           "lea": row("unmarked", [])},
                    "symbol_assets": {"own": {"label": "glyph"}},
                    "catalogue_icons": {"badge": {"label": "glyph", "sets": ["own", "alt", "lea"]}}}
        payload = json.dumps(registry).encode()
        meta = {"catalogue_sha256": hashlib.sha256(payload).hexdigest(), "aliases": {"glyph": ["own", "alt", "lea"]},
                "min_confidence": .9}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "paper-set-catalogue.json").write_bytes(payload)
            bound = model._bind_catalogue(meta, tmp, "symbol")
            votes, states, seen = model.classify_scores({"symbol": [("glyph", 1.)]}, {"symbol": (None, bound)}, set())
        self.assertEqual(votes, {"symbol": ("own",)})
        self.assertEqual(states["symbol"], "present")
        self.assertEqual(seen["symbol"]["catalogue_matches"], ["alt"])

    def test_early_choices_need_real_name_art_compatible_printings(self):
        def row(code, num="1", **other):
            return (code, num), {"illustration_id": "shared", **other}
        paper = dict([row("lea"), row("leb"), row("2ed"), row("3ed"), row("4ed", illustration_id="changed"),
                      row("5ed", lang="zhs"), row("xyz"), row("mb1", "3"), row("plst", "LEB-1")])
        with patch.object(model, "catalogue", return_value={}):
            found = set(model.unmarked_printings(paper, {"illustration_id": "shared"}))
        self.assertEqual(found, {("lea", "1"), ("leb", "1"), ("2ed", "1"), ("3ed", "1"),
                                 ("mb1", "3"), ("plst", "LEB-1")})

    def test_unmarked_choices_follow_the_catalogues_absence_flag_for_inherited_marks(self):
        paper = {("pfdn", "30s"): {}, ("h1r", "27"): {}}
        registry = {code: {"symbol": {"status": "inherited", "can_be_absent": code == "pfdn"}}
                    for code, _ in paper}
        with patch.object(model, "catalogue", return_value=registry):
            self.assertEqual(model.unmarked_printings(paper), [("pfdn", "30s")])

    def test_literal_code_shared_with_a_promo_retains_the_manual_choice(self):
        name = "Test Card"
        rows = {("fdn", "30"): {"set": "fdn", "collector_number": "30", "name": name},
                ("pfdn", "30s"): {"set": "pfdn", "collector_number": "30s", "name": name}}
        registry = {"fdn": {"set_type": "core", "footer": {"families": ["fdn"]}},
                    "pfdn": {"set_type": "promo", "parent": "fdn", "footer": {"families": ["fdn"]}}}
        read = {"sets": ["FDN"], "numbers": ["30"], "foil": False, "language": "en"}
        with patch.object(model, "catalogue", return_value=registry), \
                patch.object(scan.cards, "named_printing_keys", return_value=[list(k) for k in rows]), \
                patch.object(scan.cards, "printing", side_effect=lambda *key: rows.get(key)):
            result = scan._shared_footer_choices(
                [scan._proposal(rows["fdn", "30"], name, "name and number", read)], read)
        self.assertEqual([p["set"] for p in result], ["fdn", "pfdn"])
        self.assertTrue(all(p["how"] == "name and number" for p in result))

    def test_ocr_accepts_the_full_code_length_without_splitting_a_short_word(self):
        for code in ("XY", "FEM", "GONE", "PRM05", "PMPS06"):
            self.assertEqual(scan.read_footer([f"{code} • EN"], {code})["sets"], [code])
        self.assertFalse(scan.read_lines(["OPEN"])["sets"])

    def test_literal_observed_only_on_one_catalogue_printing_stays_scoped(self):
        registry = {"promo": {"footer": {"families": ["prm", "j21"], "general_families": [],
                                         "printing_families": {"1": ["prm"], "8": ["j21"]}}}}
        rows = {("promo", "1"): {}, ("promo", "8"): {}, ("promo", "9"): {}}
        marks = model.promote([], rows, {"code": ("promo",)}, observed={"code": {"label": "prm"}},
                              registry=registry)
        self.assertEqual(marks, {("promo", "1"): ("code",)})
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
                patch.object(scan_printing_review.visual, "identify", return_value=None), \
                patch.object(scan_printing_review.printing_footer, "evidence", return_value={}), \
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
        with tempfile.TemporaryDirectory() as tmp, patch.object(model.set_crops, "patches") as crops:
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
        with patch.object(model, "_predict", return_value=(scores, models, set())):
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
                patch.object(model.set_crops, "patches", return_value={"code": None, "symbol": None}), \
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
