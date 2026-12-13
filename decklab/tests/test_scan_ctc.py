"""Unit tests for constrained BGR CTC scoring, burst aggregation, and WS-A/B/E scanner fixes."""
import builtins
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from decklab.lib import (
    scan,
    scan_capture_printing as capture,
    scan_collector_line,
    scan_collector_transfer,
    scan_ctc,
    scan_printing_footer as footer,
    scan_printing_match,
    scan_set_crops,
)

try:
    import numpy as _np
except (ImportError, OSError):
    _np = None


CORNERS = [[0.05, 0.05], [0.95, 0.05], [0.95, 0.95], [0.05, 0.95]]
ALPHABET = ["", *list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/·-*. "), " "]


def _emission_for(text, alphabet=ALPHABET, *, peak=0.96, pad_steps=4):
    """Build a synthetic (T, C) CTC log-probability matrix strongly emitting `text`."""
    char_to_idx = {ch: i for i, ch in enumerate(alphabet)}
    seq = []
    for ch in text:
        seq.append(0)
        seq.append(char_to_idx[ch])
    seq.extend([0] * pad_steps)
    vocab = len(alphabet)
    other = (1.0 - peak) / max(1, vocab - 1)
    probs = _np.full((len(seq), vocab), other, dtype=_np.float64)
    for t, idx in enumerate(seq):
        probs[t, idx] = peak
    return _np.log(probs)


class CtcLogicTests(unittest.TestCase):
    """Pure-Python tests that run in fixture CI even without numpy, cv2, or onnxruntime."""

    def test_score_printings_ctc_degrades_gracefully_without_model_or_valid_image(self):
        paper = {("fdn", "681"): {"set": "fdn", "collector_number": "681", "name": "Steel Hellkite",
                                  "finishes": ["nonfoil"]}}
        self.assertIsNone(scan_ctc.score_printings_ctc(b"not-a-photo", CORNERS, paper))
        self.assertIsNone(scan_ctc.score_printings_ctc(b"", CORNERS, paper))
        self.assertIsNone(scan_ctc.score_printings_ctc(b"\xff\xd8\xff\xe0" + b"\x00" * 32, None, paper))
        with patch.object(scan_collector_line, "get_reader", return_value=None):
            self.assertIsNone(scan_ctc.score_printings_ctc(b"\xff\xd8\xff\xe0" + b"\x00" * 32, CORNERS, paper))

    def test_aggregate_burst_ctc_enforces_hardened_floors_and_margins(self):
        sharp_hit = {
            "top1": ("fdn", "681"), "language": "en", "tot": -4.0, "code_lp": -1.5, "num_lp": -2.5,
            "margin": 25.0, "accepted": True,
            "by_key": {("fdn", "681"): (-4.0, -1.5, -2.5, "en"), ("som", "205"): (-29.0, -15.0, -14.0, "en")},
        }
        blurry_peer = {
            "top1": ("som", "205"), "language": "en", "tot": -28.0, "code_lp": -14.0, "num_lp": -14.0,
            "margin": 2.0, "accepted": False,
            "by_key": {("fdn", "681"): (-30.0, -15.0, -15.0, "en"), ("som", "205"): (-28.0, -14.0, -14.0, "en")},
        }
        # 1 sharp frame overrides blurry peer cleanly.
        agg = scan_ctc.aggregate_burst_ctc(sharp_hit, blurry_peer)
        self.assertTrue(agg["accepted"])
        self.assertEqual(agg["top1"], ("fdn", "681"))
        self.assertEqual(agg["sharp_count"], 1)

        # 2 soft frames (neither sharp singly) combine when joint >= -38, margin >= 7, and best frame passes floors.
        soft1 = {
            "top1": ("fdn", "678"), "language": "en", "tot": -15.5, "code_lp": -7.5, "num_lp": -8.0,
            "margin": 4.0, "accepted": False,
            "by_key": {("fdn", "678"): (-15.5, -7.5, -8.0, "en"), ("c17", "55"): (-19.5, -10.0, -9.5, "en")},
        }
        soft2 = {
            "top1": ("fdn", "678"), "language": "en", "tot": -23.0, "code_lp": -11.0, "num_lp": -12.0,
            "margin": 5.0, "accepted": False,
            "by_key": {("fdn", "678"): (-23.0, -11.0, -12.0, "en"), ("c17", "55"): (-28.0, -14.0, -14.0, "en")},
        }
        # Note: soft1 is >= -22 (1 sharp) so test two genuinely non-sharp frames (< -22) where one still fails floor.
        soft_a = dict(soft1, tot=-22.5, code_lp=-7.5, num_lp=-15.0,
                      by_key={("fdn", "678"): (-22.5, -7.5, -15.0, "en"), ("c17", "55"): (-31.0, -15.0, -16.0, "en")})
        soft_b = dict(soft2, tot=-23.0, code_lp=-14.0, num_lp=-9.0,
                      by_key={("fdn", "678"): (-23.0, -14.0, -9.0, "en"), ("c17", "55"): (-31.0, -16.0, -15.0, "en")})
        # Independent per-field floor rejects when best frame has num_lp = -15.0 < -9.0.
        self.assertFalse(scan_ctc.aggregate_burst_ctc(soft_a, soft_b)["accepted"])

        # Two sharp frames disagreeing on language cannot auto-accept.
        sharp_de = dict(sharp_hit, language="de",
                        by_key={("fdn", "681"): (-4.5, -2.0, -2.5, "de"), ("som", "205"): (-30.0, -15.0, -15.0, "de")})
        self.assertFalse(scan_ctc.aggregate_burst_ctc(sharp_hit, sharp_de)["accepted"])

        # Two sharp frames passing margin >= 6 and independent floors accept.
        sharp_en2 = dict(sharp_hit, tot=-6.0,
                         by_key={("fdn", "681"): (-6.0, -2.5, -3.5, "en"), ("som", "205"): (-20.0, -10.0, -10.0, "en")})
        agg2 = scan_ctc.aggregate_burst_ctc(sharp_hit, sharp_en2)
        self.assertTrue(agg2["accepted"])
        self.assertEqual(agg2["sharp_count"], 2)

    def test_refine_runs_ctc_on_multi_unknown_set_typos_and_blocks_real_conflicts(self):
        name = "Steel Hellkite"
        paper = {
            ("fdn", "681"): {"set": "fdn", "collector_number": "681", "name": name,
                             "finishes": ["nonfoil"], "illustration_id": "art-hellkite"},
            ("som", "205"): {"set": "som", "collector_number": "205", "name": name,
                             "finishes": ["nonfoil", "foil"], "illustration_id": "art-som"},
        }
        ctc_ok = {
            "top1": ("fdn", "681"), "language": "en", "tot": -3.2, "code_lp": -1.2, "num_lp": -2.0,
            "margin": 52.0, "accepted": True, "code_quad": [[0, 0], [10, 0], [10, 10], [0, 10]],
            "by_key": {("fdn", "681"): (-3.2, -1.2, -2.0, "en"), ("som", "205"): (-55.2, -25.0, -30.2, "en")},
        }
        # Mirrors 81af C05-alt: two unknown OCR set typos ["FON", "PDN"] must NOT bail before CTC.
        read = {"name": name, "name_exact": True, "sets": ["FON", "PDN"], "numbers": [], "foil": False, "language": "en"}
        initial = {"read": read, "proposals": [scan._proposal(p, name, "name", read) for p in paper.values()],
                   "visual": {"confidence": "strong", "names": [name], "corners": CORNERS,
                              "front_illustration_id": "art-hellkite"},
                   "message": "Check."}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(capture.scan_set_model, "catalogue", return_value={}), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c in {"fdn", "som"}), \
                patch.object(capture.scan_field_reader, "score_printings_ctc", return_value=ctc_ok) as ctc_mock, \
                patch.object(capture.scan_printing_footer, "evidence") as panel_ocr:
            result = capture.refine(b"photo", initial)
        ctc_mock.assert_called_once()
        panel_ocr.assert_not_called()
        self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                         [("fdn", "681", "name and number")])
        self.assertEqual(result["read"]["sets"], ["FDN"])
        self.assertEqual(result["read"]["numbers"], ["681"])
        self.assertIn("_ctc", result)

        # Negative control: two KNOWN set codes ["FDN", "SOM"] must bail BEFORE CTC.
        rival_read = dict(read, sets=["FDN", "SOM"])
        rival_init = dict(initial, read=rival_read)
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(capture.scan_set_model, "catalogue", return_value={}), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c in {"fdn", "som"}), \
                patch.object(capture.scan_field_reader, "score_printings_ctc", return_value=ctc_ok) as ctc_mock:
            untouched = capture.refine(b"photo", rival_init)
        self.assertIs(untouched, rival_init)
        ctc_mock.assert_not_called()

        # Negative control: CTC contradicting strong artwork is rejected.
        wrong_art = dict(initial, visual={"confidence": "strong", "names": [name], "corners": CORNERS,
                                          "front_illustration_id": "art-som"})
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(capture.scan_set_model, "catalogue", return_value={}), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c in {"fdn", "som"}), \
                patch.object(capture.scan_field_reader, "score_printings_ctc", return_value=ctc_ok):
            rejected = capture.refine(b"photo", wrong_art)
        self.assertTrue(all(p["how"] == "name" for p in rejected["proposals"]))

    def test_refine_ctc_confirms_nonfoil_dot_on_stamped_twin_and_preserves_foil_star_conflict(self):
        name = "Iron Spider, Stark Upgrade"
        paper = {
            ("spm", "166"): {"set": "spm", "collector_number": "166", "name": name,
                             "finishes": ["nonfoil", "foil"], "illustration_id": "art-spider"},
            ("pspm", "166s"): {"set": "pspm", "collector_number": "166s", "name": name,
                               "finishes": ["foil"], "datestamped_prerelease": True,
                               "illustration_id": "art-spider"},
        }
        ctc_ok = {
            "top1": ("spm", "166"), "language": "en", "tot": -1.6, "code_lp": -0.6, "num_lp": -1.0,
            "margin": 60.0, "accepted": True, "code_quad": [[0, 0], [10, 0], [10, 10], [0, 10]],
            "by_key": {("spm", "166"): (-1.6, -0.6, -1.0, "en")},
        }
        read = {"name": name, "name_exact": True, "sets": ["GPM"], "numbers": [], "foil": False, "language": "en"}
        initial = {"read": read, "proposals": [scan._proposal(p, name, "name", read) for p in paper.values()],
                   "visual": {"confidence": "strong", "names": [name], "corners": CORNERS,
                              "front_illustration_id": "art-spider"},
                   "message": "Check."}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(capture.scan_set_model, "catalogue", return_value={}), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c in {"spm", "pspm"}), \
                patch.object(capture.scan_field_reader, "score_printings_ctc", return_value=ctc_ok), \
                patch.object(capture.scan_printing_footer, "measure_nonfoil_dot", return_value=True) as dot_mock, \
                patch.object(capture.scan_printing_footer, "evidence") as panel_ocr:
            result = capture.refine(b"photo", initial)
        dot_mock.assert_called_once()
        panel_ocr.assert_not_called()
        self.assertTrue(result["read"].get("nonfoil"))
        self.assertTrue(result["read"].get("pixel_dot"))
        self.assertTrue(result["read"].get("finish_mark_near_number"))
        self.assertEqual(result.get("nonfoil_panel"), (name, "spm", "166", "en"))

        # Literal foil star on whole-card OCR must still raise foil_conflict against a measured dot.
        star_init = dict(initial, read=dict(read, foil=True, foil_asterisk=False))
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(capture.scan_set_model, "catalogue", return_value={}), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c in {"spm", "pspm"}), \
                patch.object(capture.scan_field_reader, "score_printings_ctc", return_value=ctc_ok), \
                patch.object(capture.scan_printing_footer, "measure_nonfoil_dot", return_value=True):
            conflicted = capture.refine(b"photo", star_init)
        self.assertTrue(conflicted["read"].get("foil_conflict"))
        self.assertNotIn("nonfoil_panel", conflicted)

    def test_collector_transfer_runs_when_set_model_registry_is_absent(self):
        name = "Sol Ring"
        paper = {("c20", "252"): {"set": "c20", "collector_number": "252", "name": name,
                                  "finishes": ["nonfoil"], "illustration_id": "art-ring"}}
        read = {"name": name, "name_exact": True, "sets": [], "numbers": [], "foil": False, "language": ""}
        frame = ([name], {"read": read, "proposals": [scan._proposal(paper[("c20", "252")], name, "name", read)],
                          "visual": {"confidence": "strong", "names": [name], "corners": CORNERS,
                                     "front_illustration_id": "art-ring"},
                          "message": "Check."})
        with patch.object(scan_collector_transfer.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan_collector_transfer.scan_set_model, "catalogue", return_value={}), \
                patch.object(scan_collector_transfer.scan_collector_line, "read",
                             return_value={"set": "c20", "number": "252", "language": "en"}) as line_read, \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)):
            _, recovered = scan_collector_transfer.recover((b"photo",), (frame,), frame, lambda *_: [])
        line_read.assert_called_once()
        self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in recovered["proposals"]],
                         [("c20", "252", "name and number")])

    def test_write_panel_and_collector_line_views_fall_back_to_pillow_when_cv2_is_absent(self):
        from PIL import Image, ImageDraw

        with Image.new("L", (400, 560), 240) as img:
            ImageDraw.Draw(img).rectangle((24, 520, 120, 534), fill=20)
            buf = BytesIO()
            img.save(buf, "PNG")
            photo = buf.getvalue()
        real_import = builtins.__import__

        def block_cv2(name, *args, **kwargs):
            if name == "cv2":
                raise ImportError("cv2 unavailable")
            return real_import(name, *args, **kwargs)

        with TemporaryDirectory() as folder, patch.object(builtins, "__import__", side_effect=block_cv2):
            panel_path = Path(folder) / "panel.png"
            self.assertTrue(footer._write_panel(photo, ((0., 0.), (1., 0.), (1., 1.), (0., 1.)), panel_path))
            self.assertTrue(panel_path.is_file())
            with patch.object(scan_collector_line.scan_model, "COLLECTOR_MODEL", None), \
                    patch.object(footer, "_lines", return_value=["C 0042", "TST EN"]):
                res = scan_collector_line.read(
                    photo, [[0, 0], [1, 0], [1, 1], [0, 1]],
                    {("tst", "42"): {"set": "tst", "collector_number": "42"}}, {},
                )
            self.assertEqual(res, {"set": "tst", "number": "42", "language": "en"})


@unittest.skipUnless(_np is not None, "optional numpy CTC math")
class CtcMatrixTests(unittest.TestCase):
    def test_score_logprobs_accepts_exact_match_and_rejects_lopo_and_low_field_floors(self):
        paper = {
            ("fdn", "681"): {"set": "fdn", "collector_number": "681", "name": "Steel Hellkite"},
            ("som", "205"): {"set": "som", "collector_number": "205", "name": "Steel Hellkite"},
            ("c14", "270"): {"set": "c14", "collector_number": "270", "name": "Steel Hellkite"},
        }
        code_lp = _emission_for("FDN·EN")
        num_lp = _emission_for("R 0681")
        res = scan_ctc.score_logprobs([code_lp], [num_lp], ALPHABET, paper, {}, set_sizes={})
        self.assertTrue(res["accepted"])
        self.assertEqual(res["top1"], ("fdn", "681"))
        self.assertEqual(res["language"], "en")
        self.assertGreater(res["margin"], 10.0)

        # LOPO: removing ground truth ('fdn', '681') must NOT false-accept any remaining printing.
        lopo_paper = {k: v for k, v in paper.items() if k != ("fdn", "681")}
        lopo = scan_ctc.score_logprobs([code_lp], [num_lp], ALPHABET, lopo_paper, {}, set_sizes={})
        self.assertFalse(lopo["accepted"])

        # Independent floor: matching code with unreadable/wrong number is rejected.
        bad_num = _emission_for("R 9999")
        res_bad = scan_ctc.score_logprobs([code_lp], [bad_num], ALPHABET, paper, {}, set_sizes={})
        self.assertFalse(res_bad["accepted"])

    def test_score_logprobs_supports_non_english_languages_and_pre_one_fractions(self):
        paper = {
            ("dom", "234"): {"set": "dom", "collector_number": "234", "name": "Traxos"},
            ("dmc", "195"): {"set": "dmc", "collector_number": "195", "name": "Traxos"},
        }
        # German pre-ONE fraction format ("234/269 R" + "DOM·DE").
        code_lp = _emission_for("DOM·DE")
        num_lp = _emission_for("234/269 R")
        res = scan_ctc.score_logprobs([code_lp], [num_lp], ALPHABET, paper, {}, set_sizes={"dom": (269, 280)})
        self.assertTrue(res["accepted"])
        self.assertEqual(res["top1"], ("dom", "234"))
        self.assertEqual(res["language"], "de")

        # Without set_sizes denominator, fraction does not false-accept another printing.
        res_no_size = scan_ctc.score_logprobs([code_lp], [num_lp], ALPHABET, paper, {}, set_sizes={})
        self.assertFalse(res_no_size["accepted"])


@unittest.skipUnless(scan_printing_match.available(), "optional OpenCV symbol box check")
class RelaxedSymbolBoxTests(unittest.TestCase):
    def test_symbol_box_strict_default_vs_relaxed_ranking_thresholds(self):
        import cv2 as cv
        import numpy as np

        region = np.full((225, 294, 3), 180, dtype=np.uint8)
        # Soft type-line borders (edge delta = 11: rejected by strict min_edge=16, accepted by relaxed min_edge=8).
        region[70:142, :, :] = 169
        # High-contrast expansion symbol inside the rightmost slot (x=195..225, y=82..130).
        region[82:130, 195:225, :] = 20
        self.assertIsNone(scan_set_crops._symbol_box(cv, np, region))
        relaxed = scan_set_crops._symbol_box(cv, np, region, min_edge=8, max_height=88)
        self.assertIsNotNone(relaxed)
        self.assertEqual((relaxed[0], relaxed[2]), (195, 225))


if __name__ == "__main__":
    unittest.main()
