"""Unit tests for WS-A (escalation skips, full scan-warm, O(1) exact_title, defer pre-visual RecT)
and WS-C (glyph-band sharpness, safe SET_CODE_PATTERN, compact JSON, BGR reuse, _name_only_answer, _set_variants)."""
import json
import re
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest import mock

from decklab.lib import (
    cards,
    scan,
    scan_collector_line,
    scan_ctc,
    scan_field_reader,
    scan_focus,
    scan_printing_footer,
    scan_printing_match,
    scan_printing_review,
    scan_set_model,
    scan_tesseract_card,
    scan_visual,
    scan_vlm,
    scan_vlm_resolve,
)
from decklab.lib.api import collection_scan
from decklab.tests import test_collection_edit as collection
from decklab.tests.test_scan_vlm_resolve import _answer, _make_catalogue, _patch_catalogue, _proposal, _vlm


class ScanVisualWarmTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(scan_visual, "_warmed_runtime", None))

    def test_warm_runs_dummy_detector_embed_search_once_and_degrades_cleanly(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("optional numpy unavailable")

        runtime = object.__new__(scan_visual._Runtime)
        runtime.np = np
        runtime.mask = np.ones(3, dtype=np.float32)
        runtime.detector = mock.Mock(return_value=[])
        runtime.embedder = mock.Mock()
        emb = object()
        runtime.embedder.run.return_value = [emb]
        runtime.search = mock.Mock()

        with mock.patch.object(scan_visual, "_runtime", return_value=runtime):
            self.assertTrue(scan_visual.warm())
            # Second call for the same runtime instance is an O(1) idempotent no-op.
            self.assertTrue(scan_visual.warm())

        runtime.detector.run.assert_called_once()
        win = runtime.detector.run.call_args.args[1]["window"]
        self.assertEqual(win.shape, (scan_visual.WINDOW_SIZE, scan_visual.WINDOW_SIZE, 4))
        self.assertEqual(win.dtype, np.uint8)
        runtime.embedder.run.assert_called_once()
        emb_in = runtime.embedder.run.call_args.args[1]
        self.assertEqual(emb_in["scene"].shape, (scan_visual.SCENE_SIZE, 460, 4))
        self.assertEqual(emb_in["quad"].shape, (4, 2))
        self.assertEqual(emb_in["quad"].dtype, np.float32)
        runtime.search.run.assert_called_once_with(None, {"embeddings": emb, "mask": runtime.mask})

    def test_warm_degrades_safely_when_runtime_absent_or_fails(self):
        with mock.patch.object(scan_visual, "_runtime", return_value=None):
            self.assertFalse(scan_visual.warm())

        bad = mock.Mock()
        bad.warm.side_effect = RuntimeError("cuda init failed")
        with mock.patch.object(scan_visual, "_runtime", return_value=bad):
            self.assertFalse(scan_visual.warm())


class FocusExactTitleAndDeferTests(collection.CollectionEditTestCase):
    def test_exact_title_uses_o1_resolve_without_calling_close_names(self):
        with mock.patch.object(cards, "close_names", side_effect=AssertionError("close_names must not run")):
            self.assertEqual(scan_focus.exact_title(["Llanowar Elves", "C 0227"]), "Llanowar Elves")
            self.assertEqual(scan_focus.exact_title(["Llanowar Elves {G}"]), "Llanowar Elves")
            self.assertIsNone(scan_focus.exact_title(["Llanowar Elvcs"]))
            self.assertIsNone(scan_focus.exact_title(["Garbled Noise", "Llanowar Elves"]))
            self.assertIsNone(scan_focus.exact_title([]))

    def test_defer_whole_skips_pre_visual_heuristic_rectified_title_and_close_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "card.png"
            path.write_bytes(b"photo")
            whole = mock.Mock(side_effect=AssertionError("whole OCR should be deferred"))
            with (
                mock.patch.object(scan, "platform_engines", return_value=("tesseract",)),
                mock.patch.dict(scan.ENGINES, {"tesseract": whole}),
                mock.patch.object(scan_tesseract_card, "focused_lines", return_value=["{Garbled", "R 0227", "FDN EN"]),
                mock.patch.object(scan_focus, "rectified_title") as rect,
                mock.patch.object(scan_focus.scan_scene_text, "is_flat_label") as flat,
            ):
                _, answer = scan_focus.read_card(path, scan.ocr, list, defer_whole=True)
        rect.assert_not_called()
        flat.assert_not_called()
        self.assertEqual(answer.get("_whole_deferred"), "focused")

    def test_check_art_title_skips_close_names_on_garbled_rectified_title(self):
        visual = {"confidence": "strong", "names": ["Llanowar Elves"], "corners": ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))}
        answer = scan.propose(["Unreadable"])
        with (
            mock.patch.object(scan_focus, "rectified_title", return_value=["Llanowar Elvcs"]),
            mock.patch.object(cards, "close_names", side_effect=AssertionError("close_names must not run")),
        ):
            _, out = collection_scan._check_art_title(b"photo", "png", ["Unreadable"], answer, visual)
        self.assertFalse(out["read"]["name_exact"])


class VlmHardeningAndResolverTests(unittest.TestCase):
    def setUp(self):
        self.printings, self.by_name = _make_catalogue()
        # Add FDN 681 Steel Hellkite and FDN 678 Ramos to test WS-C C05/C06 cases.
        self.printings[("fdn", "681")] = {
            "set": "fdn",
            "collector_number": "681",
            "name": "Steel Hellkite",
            "finishes": ["nonfoil"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2024-11-15",
            "illustration_id": "art-hellkite-fdn",
            "layout": "normal",
            "games": ["paper"],
            "digital": False,
        }
        self.by_name["Steel Hellkite"].append(("fdn", "681"))
        self.printings[("fdn", "678")] = {
            "set": "fdn",
            "collector_number": "678",
            "name": "Ramos, Dragon Engine",
            "finishes": ["nonfoil"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2024-11-15",
            "illustration_id": "art-ramos",
            "layout": "normal",
            "games": ["paper"],
            "digital": False,
        }
        self.by_name["Ramos, Dragon Engine"] = [("fdn", "678")]
        self.printings[("dsc", "253")] = {
            "set": "dsc",
            "collector_number": "253",
            "name": "Solemn Simulacrum",
            "finishes": ["nonfoil"],
            "frame_effects": [],
            "promo_types": [],
            "released_at": "2024-09-27",
            "illustration_id": "art-solemn-dsc",
            "layout": "normal",
            "games": ["paper"],
            "digital": False,
        }
        self.by_name["Solemn Simulacrum"].append(("dsc", "253"))

    def test_set_code_pattern_preserves_all_18_real_cm_sets_and_rejects_line1_leaks(self):
        pat = re.compile(scan_vlm.SET_CODE_PATTERN)
        real_18 = (
            "C13", "C14", "C15", "C16", "C17", "C18", "C19", "C20", "C21",
            "M10", "M11", "M12", "M13", "M14", "M15", "M19", "M20", "M21",
        )
        for code in real_18:
            with self.subTest(valid=code):
                self.assertRegex(code, pat)
                self.assertEqual(scan_vlm._normalize_set_code(code), code.lower())
        leaks = ("M06", "R02", "U06", "C03", "R06", "U12", "M00", "C00", "R99", "U99")
        for code in leaks:
            with self.subTest(rejected=code):
                self.assertNotRegex(code, pat)
                self.assertIsNone(scan_vlm._normalize_set_code(code))

    def test_compact_and_legacy_json_parse_consistently(self):
        compact = json.dumps({
            "mtg": True,
            "n": "Solemn Simulacrum",
            "num": "R 0253",
            "set": "DSC",
            "mk": "dot",
            "lg": "EN",
            "pre": False,
            "leg": "clear",
        })
        parsed = scan_vlm._parse_model_json(compact)
        self.assertEqual(parsed["is_mtg_card"], True)
        self.assertEqual(parsed["name"], "Solemn Simulacrum")
        self.assertEqual(parsed["collector_number"], "253")
        self.assertEqual(parsed["set_code"], "dsc")
        self.assertEqual(parsed["finish_mark"], "dot")
        self.assertEqual(parsed["language"], "en")
        self.assertEqual(parsed["foil_visual"], "unclear")
        self.assertFalse(parsed["prerelease_date_stamp"])
        self.assertEqual(parsed["legibility"], "clear")

        non_card = scan_vlm._parse_model_json(json.dumps({
            "mtg": False, "n": "", "num": "", "set": "", "mk": "none", "lg": "", "pre": False, "leg": "unreadable",
        }))
        self.assertFalse(non_card["is_mtg_card"])
        self.assertIsNone(non_card["set_code"])

    def test_ws_a_skips_vlm_for_settled_strong_art_and_number_and_single_finish_asterisk(self):
        # C01: multi-finish art-and-number with strong visual + confirmed finish skips VLM even with name_exact=False.
        c01 = _answer(
            read={
                "name": None,
                "name_exact": False,
                "sets": ["M12"],
                "numbers": ["201"],
                "foil": False,
                "nonfoil": True,
                "finish_confirmed": True,
                "finish_mark_near_number": True,
                "language": "en",
            },
            proposals=[_proposal(self.printings[("m12", "201")], how="art and number")],
            visual={"confidence": "strong", "names": ["Adaptive Automaton"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        # C09: single-finish nonfoil-only card with unconfirmed Tesseract foil_asterisk=True skips VLM.
        c09 = _answer(
            read={
                "name": "Solemn Simulacrum",
                "name_exact": True,
                "sets": ["DSC"],
                "numbers": ["253"],
                "foil": True,
                "foil_asterisk": True,
                "language": "en",
            },
            proposals=[_proposal(self.printings[("dsc", "253")], how="name and number")],
        )
        # Real star glyph (foil_asterisk=False) or finish_mark_near_number=True on nonfoil-only STILL escalates!
        c09_real_star = _answer(
            read={
                "name": "Solemn Simulacrum",
                "name_exact": True,
                "sets": ["DSC"],
                "numbers": ["253"],
                "foil": True,
                "foil_asterisk": False,
                "finish_mark_near_number": True,
                "language": "en",
            },
            proposals=[_proposal(self.printings[("dsc", "253")], how="name and number")],
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
        ):
            self.assertFalse(scan_vlm_resolve.needs_escalation(c01))
            self.assertFalse(scan_vlm_resolve.needs_escalation(c09))
            self.assertTrue(scan_vlm_resolve.needs_escalation(c09_real_star))

    def test_ws_c_name_only_answer_never_wipes_valid_printing_on_unattested_vlm_code(self):
        # C06-style: valid catalogue-verified printing present + unattested VLM set (m06) -> NEVER wiped!
        prior = _answer(
            frame_conflict=True,
            read={"name": "Ramos, Dragon Engine", "name_exact": True, "sets": ["FDN"], "numbers": ["678"], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("fdn", "678")], how="name and number")],
            visual={"confidence": "strong", "names": ["Ramos, Dragon Engine"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm(name="Ramos, Dragon Engine", set_code="m06", collector_number="678")),
        ):
            out = scan_vlm_resolve.escalate(b"pri", None, prior)
        self.assertIs(out, prior)
        self.assertEqual(out["read"]["sets"], ["FDN"])
        self.assertEqual(out["proposals"][0]["how"], "name and number")

        # When frame_conflict has NO valid edition and VLM returns unattested code, message never claims "M06 is not in the catalogue".
        review_only = _answer(
            frame_conflict=True,
            read={"name": "Ramos, Dragon Engine", "name_exact": True, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("fdn", "678")], how="name")],
            visual={"confidence": "strong", "names": ["Ramos, Dragon Engine"], "corners": [(0, 0), (1, 0), (1, 1), (0, 1)]},
        )
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm(name="Ramos, Dragon Engine", set_code="m06", collector_number="678")),
        ):
            out2 = scan_vlm_resolve.escalate(b"pri", None, review_only)
        self.assertNotIn("M06", out2["message"])
        self.assertTrue(all(p["how"] == "name" for p in out2["proposals"]))

    def test_ws_c_unknown_set_variants_fallback_strict_guards(self):
        # 1. Unknown set "fon" -> single-char swap "fdn" matches Steel Hellkite 681 uniquely with matching art -> resolves!
        base = _answer(
            read={"name": "Steel Hellkite", "name_exact": True, "sets": [], "numbers": [], "foil": False, "language": "en"},
            proposals=[_proposal(self.printings[("fdn", "681")], how="name")],
            visual={
                "confidence": "strong",
                "names": ["Steel Hellkite"],
                "front_illustration_id": "art-hellkite-fdn",
                "corners": [(0, 0), (1, 0), (1, 1), (0, 1)],
            },
        )
        vlm_fon = _vlm(name="Steel Hellkite", set_code="FON", collector_number="681", finish_mark="dot", legibility="clear")
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_fon),
        ):
            resolved = scan_vlm_resolve.escalate(b"pri", None, base)
        self.assertEqual(resolved["read"]["sets"], ["FDN"])
        self.assertEqual(resolved["read"]["numbers"], ["681"])
        self.assertEqual(resolved["proposals"][0]["how"], "art and number")

        # 2. Art contradiction blocks the unknown-set variant fallback!
        contradicted = dict(base, visual={**base["visual"], "front_illustration_id": "art-hellkite"})
        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_fon),
        ):
            held = scan_vlm_resolve.escalate(b"pri", None, contradicted)
        self.assertEqual(held["read"]["sets"], [])

        # 3. Known set code NEVER triggers variant fallback (even if 1 swap away from another printing with same number).
        printings_known = dict(self.printings)
        printings_known[("f0n", "999")] = {**self.printings[("fdn", "681")], "set": "f0n", "collector_number": "999"}
        with (
            _patch_catalogue(printings_known, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=_vlm(name="Steel Hellkite", set_code="F0N", collector_number="681")),
        ):
            held_known = scan_vlm_resolve.escalate(b"pri", None, base)
        self.assertEqual(held_known["read"]["sets"], [])

        # 4. Ambiguous 2-hit variant fallback is rejected!
        printings_ambig = dict(self.printings)
        printings_ambig[("f0n", "681")] = {**self.printings[("fdn", "681")], "set": "f0n", "collector_number": "681"}
        by_name_ambig = {**self.by_name, "Steel Hellkite": [*self.by_name["Steel Hellkite"], ("f0n", "681")]}
        with (
            _patch_catalogue(printings_ambig, by_name_ambig),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch("decklab.lib.scan_vlm.read_card", return_value=vlm_fon),
        ):
            held_ambig = scan_vlm_resolve.escalate(b"pri", None, base)
        self.assertEqual(held_ambig["read"]["sets"], [])

    @unittest.skipUnless(scan_printing_match.available(), "optional scanner image libraries")
    def test_glyph_band_sharpness_ignores_top_white_border_and_defocus_reuses_decoded_bgr(self):
        import numpy as np
        from PIL import Image, ImageDraw

        # 1. Glyph-band _sharpness ignores a razor-sharp white card border in the top 25% of the footer crop.
        border_only = np.full((176, 492, 3), 20, dtype=np.uint8)
        border_only[:36, :] = 240  # bright card frame bottom edge (y < 0.30)
        import cv2
        self.assertGreater(scan_vlm._sharpness(cv2, border_only, glyph_band=False), 100.0)
        self.assertLess(scan_vlm._sharpness(cv2, border_only, glyph_band=True), 1.0)

        # 2. _defocus_metrics -> read_card -> build_composite decodes each frame ONCE (no double JPEG/PNG decode).
        buf = BytesIO()
        with Image.new("RGB", (480, 672), (60, 60, 60)) as img:
            draw = ImageDraw.Draw(img)
            for x in range(30, 440, 4):
                for y in range(28, 76, 4):
                    color = (245, 245, 245) if ((x + y) // 4) % 2 == 0 else (10, 10, 10)
                    draw.rectangle((x, y, x + 2, y + 2), fill=color)
            img.save(buf, format="PNG")
        crisp_png = buf.getvalue()
        corners = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
        empty_ocr = _answer(
            read={"name": None, "name_exact": False, "sets": [], "numbers": [], "foil": False, "language": ""},
            proposals=[_proposal(self.printings[("c14", "270")], how="name")],
            visual={"confidence": "review", "names": ["Steel Hellkite"], "corners": corners},
            _burst_corners=(corners, None),
        )
        real_decode = scan_vlm._decode_bgr
        decode_calls = []

        def tracked_decode(photo):
            decode_calls.append(len(photo))
            return real_decode(photo)

        with (
            _patch_catalogue(self.printings, self.by_name),
            mock.patch("decklab.lib.scan_set_model.catalogue", return_value={}),
            mock.patch.object(scan_vlm, "_decode_bgr", side_effect=tracked_decode),
            mock.patch.object(scan_vlm, "settings", return_value={**scan_vlm.settings(), "enabled": True, "url": "http://127.0.0.1:8645"}),
            mock.patch.object(scan_vlm, "_ensure_server", return_value=(False, False)),
        ):
            scan_vlm_resolve.escalate(crisp_png, None, empty_ocr)
        self.assertEqual(len(decode_calls), 1)


class P1WarmFocusAndUnmarkedTests(collection.CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(scan_collector_line, "_warmed_reader", None))

    def test_collector_line_warm_runs_dummy_48x320_once_and_degrades_cleanly(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("optional numpy unavailable")

        reader = object.__new__(scan_field_reader.PaddleReader)
        reader.session = mock.Mock()
        reader.session.run.return_value = [np.zeros((1, 40, 10), dtype=np.float32)]

        with mock.patch.object(scan_collector_line, "get_reader", return_value=reader):
            self.assertTrue(scan_collector_line.warm())
            self.assertTrue(scan_collector_line.warm())

        reader.session.run.assert_called_once()
        tensor = reader.session.run.call_args.args[1]["x"]
        self.assertEqual(tensor.shape, (1, 3, 48, 320))
        self.assertEqual(tensor.dtype, np.float32)

        with mock.patch.object(scan_collector_line, "get_reader", return_value=None):
            self.assertFalse(scan_collector_line.warm())

        failing = mock.Mock()
        failing.warm.side_effect = RuntimeError("ort cuda init failed")
        with mock.patch.object(scan_collector_line, "get_reader", return_value=failing):
            self.assertFalse(scan_collector_line.warm())
        failing.warm.side_effect = None
        with mock.patch.object(scan_collector_line, "get_reader", return_value=failing):
            self.assertTrue(scan_collector_line.warm())

    def test_ctc_warm_loads_set_sizes_and_degrades_cleanly(self):
        with mock.patch.object(scan_ctc, "_set_sizes", return_value={"fdn": 272}) as loader:
            self.assertTrue(scan_ctc.warm())
        loader.assert_called_once()
        with mock.patch.object(scan_ctc, "_set_sizes", return_value={}):
            self.assertFalse(scan_ctc.warm())
        with mock.patch.object(scan_ctc, "_set_sizes", side_effect=OSError("missing SetList.json")):
            self.assertFalse(scan_ctc.warm())

    def test_recognize_runs_visual_for_similar_title_name_and_number_but_skips_for_exact_name(self):
        corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
        visual_hit = {"confidence": "strong", "names": ["Llanowar Elves"], "corners": corners}
        with (
            mock.patch.object(collection_scan, "OCR", return_value=["Llanowar Elvcs", "0227 C", "FDN • EN"]),
            mock.patch.object(collection_scan, "_illustration_choices", return_value=visual_hit) as vis,
        ):
            _, similar = collection_scan._recognize(b"photo", "png")
        vis.assert_called_once()
        self.assertFalse(similar["read"]["name_exact"])
        self.assertEqual(similar["proposals"][0]["how"], "name and number")
        self.assertEqual(similar.get("visual"), visual_hit)

        with (
            mock.patch.object(collection_scan, "OCR", return_value=["Llanowar Elves", "0227 C", "FDN • EN"]),
            mock.patch.object(collection_scan, "_illustration_choices", return_value=visual_hit) as vis_exact,
        ):
            _, exact = collection_scan._recognize(b"photo", "png")
        vis_exact.assert_not_called()
        self.assertTrue(exact["read"]["name_exact"])
        self.assertEqual(exact["proposals"][0]["how"], "name and number")

    def test_prefocused_retry_runs_early_rectified_title_with_visual_corners_before_whole_ocr(self):
        corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
        focused_lines = ["Llanowar Elvcs", "EN"]
        focused_answer = scan.propose(focused_lines)
        self.assertFalse(focused_answer["read"]["name_exact"])
        self.assertTrue(scan_focus._high_similarity_title(focused_answer["read"]))

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "card.png"
            path.write_bytes(b"photo")
            whole = mock.Mock(side_effect=AssertionError("whole OCR must not run when rectified-title resolves"))
            with (
                mock.patch.object(scan, "platform_engines", return_value=("tesseract",)),
                mock.patch.dict(scan.ENGINES, {"tesseract": whole}),
                mock.patch.object(scan_focus.scan_scene_text, "is_flat_label", return_value=False),
                mock.patch.object(scan_focus, "rectified_title", return_value=["Llanowar Elves"]) as rect,
            ):
                lines, answer = scan_focus.read_card(
                    path, scan.ocr, list,
                    prefocused=(focused_lines, focused_answer), corners=corners,
                )
        whole.assert_not_called()
        rect.assert_called_once_with(path, scan.ocr, corners=corners)
        self.assertTrue(answer["read"]["name_exact"])
        self.assertEqual(answer["read"]["name"], "Llanowar Elves")
        self.assertIn("Llanowar Elves", lines)

    def test_prefocused_retry_falls_back_to_whole_when_no_early_trigger_or_non_exact_rectified(self):
        corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "card.png"
            path.write_bytes(b"photo")
            # 1. No high-similarity title and no collector number -> skips early rectified-title, runs whole OCR first.
            no_trigger_lines = ["Unreadable Noise"]
            no_trigger_ans = scan.propose(no_trigger_lines)
            order = []
            whole_1 = mock.Mock(side_effect=lambda p: order.append("whole") or ["Llanowar Elves"])
            rect_1 = mock.Mock(side_effect=lambda *a, **kw: order.append("rectified") or ["Llanowar Elves"])
            with (
                mock.patch.object(scan, "platform_engines", return_value=("tesseract",)),
                mock.patch.dict(scan.ENGINES, {"tesseract": whole_1}),
                mock.patch.object(scan_focus.scan_scene_text, "is_flat_label", return_value=False),
                mock.patch.object(scan_focus, "rectified_title", side_effect=rect_1),
            ):
                _, ans_1 = scan_focus.read_card(
                    path, scan.ocr, list,
                    prefocused=(no_trigger_lines, no_trigger_ans), corners=corners,
                )
            self.assertEqual(order[0], "whole")
            whole_1.assert_called_once()
            self.assertEqual(ans_1["read"]["name"], "Llanowar Elves")

            # 2. High-similarity title whose rectified-title is still non-exact -> falls back cleanly to whole OCR.
            sim_lines = ["Llanowar Elvcs"]
            sim_ans = scan.propose(sim_lines)
            whole_2 = mock.Mock(return_value=["Llanowar Elves"])
            with (
                mock.patch.object(scan, "platform_engines", return_value=("tesseract",)),
                mock.patch.dict(scan.ENGINES, {"tesseract": whole_2}),
                mock.patch.object(scan_focus.scan_scene_text, "is_flat_label", return_value=False),
                mock.patch.object(scan_focus, "rectified_title", return_value=["Llanowar Elvcs"]) as rect_2,
            ):
                _, ans_2 = scan_focus.read_card(
                    path, scan.ocr, list,
                    prefocused=(sim_lines, sim_ans), corners=corners,
                )
            rect_2.assert_called_once_with(path, scan.ocr, corners=corners)
            whole_2.assert_called_once()
            self.assertEqual(ans_2["read"]["name"], "Llanowar Elves")

    def test_recognize_prefocused_visual_review_reuses_corners_and_skips_whole(self):
        corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
        review_visual = {"confidence": "review", "names": ["Llanowar Elves"], "corners": corners}
        whole = mock.Mock(side_effect=AssertionError("whole OCR must not run"))
        with (
            mock.patch.object(scan, "platform_engines", return_value=("tesseract",)),
            mock.patch.dict(scan.ENGINES, {"tesseract": whole}),
            mock.patch.object(scan_visual, "available", return_value=True),
            mock.patch.object(collection_scan, "_illustration_choices", return_value=review_visual),
            mock.patch.object(scan_tesseract_card, "focused_lines", return_value=["Llanowar Elvcs"]),
            mock.patch.object(scan_focus.scan_scene_text, "is_flat_label", return_value=False),
            mock.patch.object(scan_focus, "rectified_title", return_value=["Llanowar Elves"]) as rect,
        ):
            _, answer = collection_scan._recognize(b"photo", "png")
        whole.assert_not_called()
        self.assertEqual(rect.call_count, 1)
        self.assertEqual(rect.call_args.kwargs.get("corners"), corners)
        self.assertTrue(answer["read"]["name_exact"])
        self.assertEqual(answer["read"]["name"], "Llanowar Elves")
        self.assertEqual(answer.get("collector_visual"), review_visual)

    def test_unmarked_review_skips_settled_modern_and_preserves_unmarked_and_unsettled(self):
        printings, by_name = _make_catalogue()
        printings[("dsc", "253")] = {
            "set": "dsc", "collector_number": "253", "name": "Solemn Simulacrum",
            "finishes": ["nonfoil"], "frame_effects": [], "promo_types": [],
            "released_at": "2024-09-27", "illustration_id": "art-solemn-dsc",
            "layout": "normal", "games": ["paper"], "digital": False,
        }
        by_name["Solemn Simulacrum"].append(("dsc", "253"))
        printings[("lea", "161")] = {
            "set": "lea", "collector_number": "161", "name": "Adaptive Automaton",
            "finishes": ["nonfoil"], "frame_effects": [], "promo_types": [],
            "released_at": "1993-08-05", "illustration_id": "art-lea",
            "layout": "normal", "games": ["paper"], "digital": False,
        }
        by_name["Adaptive Automaton"].append(("lea", "161"))
        printings[("mb2", "201")] = {
            "set": "mb2", "collector_number": "201", "name": "Adaptive Automaton",
            "finishes": ["nonfoil"], "frame_effects": [], "promo_types": [],
            "released_at": "2024-08-02", "illustration_id": "art-mb2",
            "layout": "normal", "games": ["paper"], "digital": False,
        }
        by_name["Adaptive Automaton"].append(("mb2", "201"))
        printings[("prm", "10")] = {
            "set": "prm", "collector_number": "10", "name": "Adaptive Automaton",
            "finishes": ["nonfoil"], "frame_effects": [], "promo_types": [],
            "released_at": "2020-01-01", "illustration_id": "art-prm",
            "layout": "normal", "games": ["paper"], "digital": False,
        }
        by_name["Adaptive Automaton"].append(("prm", "10"))
        registry = {
            "dsc": {"symbol": {"can_be_absent": False}},
            "m12": {"symbol": {"can_be_absent": False}},
            "prm": {"symbol": {"can_be_absent": True}},
        }
        corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
        settled_cases = (
            ("single_finish_modern", _answer(
                read={"name": "Solemn Simulacrum", "name_exact": True, "sets": ["DSC"], "numbers": ["253"], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("dsc", "253")], how="name and number")],
            )),
            ("confirmed_multi_finish_modern", _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"],
                      "foil": False, "nonfoil": True, "finish_confirmed": True, "language": "en"},
                proposals=[_proposal(printings[("m12", "201")], how="name and number")],
            )),
            ("strong_art_settled_modern", _answer(
                read={"name": "Adaptive Automaton", "name_exact": False, "sets": ["M12"], "numbers": ["201"],
                      "foil": False, "nonfoil": True, "finish_confirmed": True, "language": "en"},
                proposals=[_proposal(printings[("m12", "201")], how="name and number")],
                visual={"confidence": "strong", "names": ["Adaptive Automaton"], "corners": corners},
            )),
        )
        kept_cases = (
            ("name_only_unmarked", _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": [], "numbers": [], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("m12", "201")], how="name")],
            )),
            ("number_only_no_set", _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": [], "numbers": ["201"], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("m12", "201")], how="name and number")],
            )),
            ("early_set_lea", _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["LEA"], "numbers": ["161"], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("lea", "161")], how="name and number")],
            )),
            ("stamped_reprint_mb2", _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["MB2"], "numbers": ["201"], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("mb2", "201")], how="name and number")],
            )),
            ("can_be_absent_set", _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["PRM"], "numbers": ["10"], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("prm", "10")], how="name and number")],
            )),
            ("unconfirmed_multi_finish", _answer(
                read={"name": "Adaptive Automaton", "name_exact": True, "sets": ["M12"], "numbers": ["201"], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("m12", "201")], how="name and number")],
            )),
            ("collector_conflict", _answer(
                read={"name": "Solemn Simulacrum", "name_exact": True, "sets": ["DSC"], "numbers": ["253"], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("dsc", "253")], how="name and number")],
                collector_conflict=True,
            )),
            ("similar_title_without_strong_art", _answer(
                read={"name": "Solemn Simulacrum", "name_exact": False, "sets": ["DSC"], "numbers": ["253"], "foil": False, "language": "en"},
                proposals=[_proposal(printings[("dsc", "253")], how="name and number")],
                visual=None,
            )),
        )
        with (
            _patch_catalogue(printings, by_name),
            mock.patch.object(scan_set_model, "catalogue", return_value=registry),
        ):
            for label, ans in settled_cases:
                with (
                    self.subTest(settled=label),
                    mock.patch.object(scan_printing_review, "unmarked_choices", return_value=[{"set": "lea"}]) as choices_mock,
                    mock.patch.object(scan_set_model, "inspect", return_value=({}, {"symbol": "present"})) as inspect_mock,
                ):
                    self.assertEqual(collection_scan._unmarked_review(ans, b"photo"), {})
                    choices_mock.assert_not_called()
                    inspect_mock.assert_not_called()

            for label, ans in kept_cases:
                with (
                    self.subTest(kept=label),
                    mock.patch.object(scan_printing_review, "unmarked_choices", return_value=[{"set": "lea"}]) as choices_mock,
                    mock.patch.object(scan_set_model, "inspect", return_value=({}, {"symbol": "absent"})) as inspect_mock,
                ):
                    out = collection_scan._unmarked_review(ans, b"photo")
                    choices_mock.assert_called_once()
                    inspect_mock.assert_called_once()
                    self.assertEqual(out["symbol_state"], "unmarked")
