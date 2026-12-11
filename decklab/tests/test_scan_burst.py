"""Regression tests for live burst finish recheck, partial panels, and OCR noise filtering."""
import unittest
from unittest.mock import patch

from decklab.lib import scan, scan_burst, scan_capture_printing as capture
from decklab.lib.api import collection_scan


CORNERS = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]


class BurstAndPanelRegressionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(capture.scan_set_model, "catalogue", return_value={}))
        self.enterContext(patch.object(capture.scan_printing_review, "confirm_partial", return_value=None))

    def _paper(self, name, *specs):
        return {(s, n): {"set": s, "collector_number": n, "name": name,
                         "finishes": list(finishes),
                         **({"datestamped_prerelease": True} if prerelease else {})}
                for s, n, finishes, prerelease in specs}

    def _answer(self, name, paper, *, sets=(), numbers=(), foil=False, foil_asterisk=False,
                nonfoil=False, finish_mark_near_number=False, language="", name_exact=True,
                how="name", proposals=None, visual=None, collector_visual=None):
        read = dict(name=name if name_exact else None, name_exact=name_exact,
                    sets=list(sets), numbers=list(numbers), foil=foil, language=language)
        if foil_asterisk:
            read["foil_asterisk"] = True
        if nonfoil:
            read["nonfoil"] = True
        if finish_mark_near_number:
            read["finish_mark_near_number"] = True
        if proposals is None:
            proposals = [scan._proposal(p, name, how, read) for p in paper.values()]
        answer = dict(read=read, proposals=proposals, message="Check the printing.")
        if visual is not None:
            answer["visual"] = visual
        if collector_visual is not None:
            answer["collector_visual"] = collector_visual
        return answer

    def test_partial_panel_clears_asterisk_without_forging_number_or_confirmation(self):
        name = "Foundry Inspector"
        paper = self._paper(name, ("cmm", "385", ("nonfoil", "foil"), False))
        initial = self._answer(name, paper, sets=["CMM"], numbers=["385"], foil=True,
                               foil_asterisk=True, language="en", how="name and number")
        panel = {"set": "cmm", "language": "en", "nonfoil": True, "pixel_dot": True}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(capture.scan_focus, "guide_corners", return_value=CORNERS), \
                patch.object(capture.scan_printing_footer, "evidence", return_value=panel), \
                patch.object(capture.scan_collector_rows, "recover", return_value={}):
            result = capture.refine(b"photo", initial)
        self.assertFalse(result["read"].get("foil"))
        self.assertFalse(result["read"].get("foil_asterisk"))
        self.assertTrue(result["read"].get("nonfoil"))
        self.assertFalse(result["read"].get("foil_conflict"))
        self.assertFalse(result["read"].get("finish_mark_near_number"))
        self.assertFalse(result["read"].get("finish_confirmed"))
        self.assertNotIn("nonfoil_panel", result)

    def test_collector_visual_corners_used_before_guide_corners(self):
        name = "Adaptive Automaton"
        paper = self._paper(name, ("fdn", "723", ("foil",), False))
        initial = self._answer(name, paper, sets=["FDN"], numbers=[], collector_visual={"corners": CORNERS})
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(capture.scan_focus, "guide_corners", return_value=None) as guide, \
                patch.object(capture.scan_printing_footer, "evidence",
                             return_value={"set": "fdn", "number": "723", "language": "en", "foil": True}) as ev:
            result = capture.refine(b"photo", initial)
        ev.assert_called_once()
        self.assertEqual(ev.call_args.args[2], CORNERS)
        guide.assert_not_called()
        self.assertNotIn("visual", result)
        self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                         [("fdn", "723", "name and number")])

    def test_impossible_ocr_echoes_and_bare_digits_disambiguated_by_paper(self):
        cases = (
            ("Foundry Inspector",
             (("cmm", "385", ("nonfoil", "foil"), False),),
             dict(sets=["CMM"], numbers=["385", "385s"], language="en"),
             {"set": "cmm", "number": "385", "language": "en", "nonfoil": True,
              "pixel_dot": True, "finish_mark_near_number": True},
             ("cmm", "385", "name and number", False)),
            ("Burnished Hart",
             (("fdn", "250", ("nonfoil", "foil"), False),),
             dict(sets=["FON", "FDN"], numbers=["250"], language="en"),
             {"set": "fdn", "number": "250", "language": "en", "nonfoil": True,
              "pixel_dot": True, "finish_mark_near_number": True},
             ("fdn", "250", "name and number", False)),
            ("Adaptive Automaton",
             (("fdn", "723", ("foil",), False),),
             dict(sets=[], numbers=["4"]),
             {"set": "fdn", "number": "723", "language": "en", "foil": True},
             ("fdn", "723", "name and number", False)),
            ("Iron Spider, Stark Upgrade",
             (("spm", "166", ("nonfoil", "foil"), False),
              ("pspm", "166s", ("foil",), True)),
             dict(sets=["SPM"], numbers=["1", "166"]),
             {"set": "spm", "number": "166", "language": "en"},
             ("spm", "166", "name and number", False)),
        )
        for name, specs, read_kw, panel, expected in cases:
            paper = self._paper(name, *specs)
            initial = self._answer(name, paper, **read_kw)
            with self.subTest(name=name, read=read_kw), \
                    patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                    patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                    patch.object(scan.cards, "has_set", side_effect=lambda c: c.lower() != "fon"), \
                    patch.object(capture.scan_focus, "guide_corners", return_value=CORNERS), \
                    patch.object(capture.scan_printing_footer, "evidence", return_value=panel):
                result = capture.refine(b"photo", initial)
            self.assertEqual(bool(result.get("collector_conflict")), expected[3])
            self.assertEqual(result["proposals"][0]["set"], expected[0])
            self.assertEqual(result["proposals"][0]["collector_number"], expected[1])
            self.assertEqual(result["proposals"][0]["how"], expected[2])

    def test_single_frame_strong_art_with_spurious_digit_populates_choice_and_keeps_stamp_check(self):
        name = "Iron Spider, Stark Upgrade"
        paper = self._paper(name, ("spm", "166", ("nonfoil", "foil"), False),
                            ("pspm", "166s", ("foil",), True))
        initial = self._answer(name, paper, sets=[], numbers=["1"], name_exact=False, proposals=[],
                               visual={"confidence": "strong", "names": [name], "corners": CORNERS})
        panel = {"set": "spm", "number": "166", "language": "en"}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(capture.scan_printing_footer, "evidence", return_value=panel):
            result = capture.check_stamped_finish(capture.check_reprints(capture.refine(b"photo", initial)))
        self.assertFalse(result.get("collector_conflict"))
        self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                         [("spm", "166", "art and number"), ("pspm", "166s", "art and number")])
        self.assertIn("prerelease date stamp", result["stamp_check"])

    def test_real_multi_printing_conflicts_are_never_filtered_out(self):
        name = "Solemn Simulacrum"
        paper = self._paper(name, ("dsc", "253", ("nonfoil", "foil"), False),
                            ("c20", "253", ("nonfoil", "foil"), False),
                            ("dsc", "251", ("nonfoil", "foil"), False))
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(scan.cards, "has_set", return_value=True), \
                patch.object(capture.scan_focus, "guide_corners", return_value=CORNERS), \
                patch.object(capture.scan_printing_footer, "evidence",
                             return_value={"set": "dsc", "number": "253", "language": "en"}) as ev:
            for read_kw in (dict(sets=["DSC"], numbers=["251", "253"]),
                            dict(sets=["DSC", "C20"], numbers=["253"])):
                ev.reset_mock()
                initial = self._answer(name, paper, **read_kw)
                self.assertIs(capture.refine(b"photo", initial), initial)
                ev.assert_not_called()
            valid_prev = self._answer(name, paper, sets=[], numbers=["251"])
            disputed = capture.refine(b"photo", valid_prev)
            self.assertTrue(disputed.get("collector_conflict"))
            self.assertTrue(all(p["how"] == "name" for p in disputed["proposals"]))

    def test_recheck_burst_finish_verifies_missing_frame_on_its_own_pixels(self):
        name = "Foundry Inspector"
        paper = self._paper(name, ("cmm", "385", ("nonfoil", "foil"), False))
        frame1_ans = self._answer(name, paper, sets=["CMM"], numbers=["385"], foil=True,
                                  foil_asterisk=True, language="en", how="name and number")
        frame2_ans = self._answer(name, paper, sets=["CMM"], numbers=["385"], nonfoil=True,
                                  finish_mark_near_number=True, language="en", how="name and number")
        frame2_ans["nonfoil_panel"] = (name, "cmm", "385", "en")
        first = ([name, "R 0385", "CMM * EN"], frame1_ans)
        second = ([name, "R 0385", "CMM • EN"], frame2_ans)

        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(capture.scan_focus, "guide_corners", return_value=None), \
                patch.object(capture.scan_collector_rows, "recover", return_value={}):
            chosen = scan_burst.choose(first, second)
            self.assertFalse(chosen[1]["read"].get("finish_confirmed"))

            dot_panel = {"set": "cmm", "number": "385", "language": "en", "nonfoil": True,
                         "pixel_dot": True, "finish_mark_near_number": True}
            with patch.object(capture.scan_printing_footer, "evidence", return_value=dot_panel) as ev:
                updated = capture.recheck_burst_finish(
                    (b"photo-1", b"photo-2"), first, second, chosen,
                    corners_for_photo=lambda photo: CORNERS if photo == b"photo-1" else None)
            self.assertEqual(ev.call_args.args[0], b"photo-1")
            self.assertTrue(updated[1]["read"].get("finish_confirmed"))
            self.assertTrue(updated[1]["read"].get("nonfoil"))
            self.assertFalse(updated[1]["read"].get("foil"))
            self.assertFalse(updated[1]["read"].get("foil_conflict"))

            # Negative controls: star on frame 1 or missing number keeps finish unconfirmed; conflicts stay disputed.
            for bad_panel, conflict in (
                    ({"set": "cmm", "number": "385", "language": "en", "foil": True}, True),
                    ({"set": "cmm", "language": "en", "nonfoil": True, "pixel_dot": True}, False)):
                with self.subTest(bad_panel=bad_panel), \
                        patch.object(capture.scan_printing_footer, "evidence", return_value=bad_panel):
                    kept = capture.recheck_burst_finish(
                        (b"photo-1", b"photo-2"), first, second, chosen,
                        corners_for_photo=lambda photo: CORNERS)
                self.assertFalse(kept[1]["read"].get("finish_confirmed"))
                self.assertEqual(bool(kept[1]["read"].get("foil_conflict")), conflict)

            disputed = (first[0], dict(chosen[1], frame_conflict=True))
            with patch.object(capture.scan_printing_footer, "evidence") as ev:
                untouched = capture.recheck_burst_finish(
                    (b"photo-1", b"photo-2"), first, second, disputed,
                    corners_for_photo=lambda photo: CORNERS)
            ev.assert_not_called()
            self.assertTrue(untouched[1].get("frame_conflict"))
            self.assertFalse(untouched[1]["read"].get("finish_confirmed"))

    def test_recognize_capture_single_or_identical_frame_never_confirms_two_finish_card(self):
        name = "Foundry Inspector"
        paper = self._paper(name, ("cmm", "385", ("nonfoil", "foil"), False))
        dot = {"set": "cmm", "number": "385", "language": "en", "nonfoil": True,
               "pixel_dot": True, "finish_mark_near_number": True}
        initial = self._answer(name, paper, sets=["CMM"], numbers=["385"], language="en", how="name and number")
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(capture.scan_focus, "guide_corners", return_value=CORNERS), \
                patch.object(collection_scan, "_recognize", return_value=([name], initial)), \
                patch.object(capture, "_panel_evidence", return_value=dot), \
                patch.object(collection_scan, "_unmarked_review", return_value={}):
            single = collection_scan.recognize_capture((b"same", "jpg"))
            identical = collection_scan.recognize_capture((b"same", "jpg"), (b"same", "jpg"))
        self.assertFalse(single["read"].get("finish_confirmed"))
        self.assertFalse(identical["read"].get("finish_confirmed"))
