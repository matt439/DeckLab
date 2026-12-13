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

    def test_uncorroborated_name_conflict_does_not_veto_clean_art_and_number_frame(self):
        name = "Traxos, Scourge of Kroog"
        paper = self._paper(name, ("dom", "234", ("nonfoil", "foil"), False),
                            ("pdom", "234s", ("foil",), True))
        clean = self._answer(name, paper, sets=["DOM"], numbers=["234"], language="en",
                             name_exact=False, how="art and number")
        conflict_props = [
            *({**p, "how": "name"} for p in clean["proposals"]),
            {"name": "X", "canonical_name": "X", "set": "ust", "collector_number": "137",
             "set_name": "Unstable", "finish": "nonfoil", "language": "", "how": "name"},
        ]
        conflict = dict(scan.propose([]), proposals=conflict_props, name_conflict=True,
                        message="The name bar and the other text suggest different cards. Check the name.")
        conflict_lines = [name, "x", "234/269 R", "DOM:EN Artist"]
        clean_lines = ["234/269 R", "DOM • EN"]
        for frames, expected_frame in ((((conflict_lines, conflict), (clean_lines, clean)), "alternate"),
                                       (((clean_lines, clean), (conflict_lines, conflict)), "primary")):
            with self.subTest(expected_frame=expected_frame):
                lines, chosen = scan_burst.choose(*frames)
                self.assertFalse(chosen.get("frame_conflict"))
                self.assertFalse(chosen.get("name_conflict"))
                self.assertEqual(chosen["selected_frame"], expected_frame)
                self.assertEqual(lines, clean_lines)
                self.assertEqual(chosen["proposals"][0]["how"], "art and number")

        # Negative controls: visual conflict, competing real card without matching footer, or rival footer still veto.
        real_rival_props = [
            *({**p, "how": "name"} for p in clean["proposals"]),
            {"name": "Elvish Mystic", "canonical_name": "Elvish Mystic", "set": "cmm", "collector_number": "648",
             "set_name": "CMM", "finish": "nonfoil", "language": "", "how": "name"},
        ]
        for bad_lines, bad_conflict in (
                (conflict_lines, dict(conflict, visual={"confidence": "strong", "names": ["Elvish Mystic"]})),
                (conflict_lines, dict(conflict, collector_visual={"confidence": "strong", "names": ["Elvish Mystic"]})),
                ([name, "Elvish Mystic"], dict(conflict, proposals=real_rival_props)),
                (["Elvish Mystic", "R 0648", "CMM • EN"], dict(conflict, proposals=real_rival_props)),
        ):
            with self.subTest(bad_lines=bad_lines):
                _, disputed = scan_burst.choose((bad_lines, bad_conflict), (clean_lines, clean))
                self.assertTrue(disputed.get("frame_conflict"))
                self.assertTrue(all(p["how"] == "name" for p in disputed["proposals"]))

    def test_burst_ctc_resolves_despite_other_frame_collector_conflict(self):
        name = "Adaptive Automaton"
        paper = self._paper(name, ("fdn", "723", ("foil",), False), ("brr", "1", ("nonfoil", "foil"), False))
        strong = {"confidence": "strong", "names": [name], "corners": CORNERS}
        ctc_pri = {
            "top1": ("fdn", "723"), "language": "en", "tot": -4.0, "code_lp": -1.5, "num_lp": -2.5,
            "margin": 30.0, "accepted": True,
            "by_key": {("fdn", "723"): (-4.0, -1.5, -2.5, "en"), ("brr", "1"): (-34.0, -18.0, -16.0, "en")},
        }
        ctc_alt = {
            "top1": ("fdn", "723"), "language": "en", "tot": -25.0, "code_lp": -12.0, "num_lp": -13.0,
            "margin": 12.0, "accepted": False,
            "by_key": {("fdn", "723"): (-25.0, -12.0, -13.0, "en"), ("brr", "1"): (-37.0, -19.0, -18.0, "en")},
        }
        primary = dict(
            self._answer(name, {("fdn", "723"): paper[("fdn", "723")]}, sets=["FON"], numbers=["723"],
                         language="en", name_exact=True, how="name and number", collector_visual=strong),
            _ctc=ctc_pri,
        )
        alternate = dict(
            self._answer(name, paper, sets=["FON"], numbers=["723"], language="en",
                         name_exact=False, how="name", visual=strong),
            collector_conflict=True,
            _ctc=ctc_alt,
        )
        alternate["read"]["name"] = name
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c.lower() != "fon"):
            _, chosen = scan_burst.choose(([name, "R 0723"], primary), (["Adaptive Auiomaton"], alternate))
            self.assertFalse(chosen.get("frame_conflict"))
            self.assertEqual(chosen["read"]["sets"], ["FDN"])
            self.assertEqual(chosen["read"]["numbers"], ["723"])
            self.assertEqual(chosen["proposals"][0]["how"], "name and number")

            # Negative control: if competing real printing number appears on other frame, stay disputed.
            same_set_paper = self._paper(name, ("fdn", "723", ("foil",), False), ("fdn", "1", ("foil",), False))
            rival_alt = dict(alternate, read=dict(alternate["read"], sets=["FDN"], numbers=["1", "723"]))
            with patch.object(capture.scan_printing_review, "paper_for", return_value=same_set_paper):
                _, disputed = scan_burst.choose(([name, "R 0723"], primary), (["Adaptive Auiomaton"], rival_alt))
            self.assertTrue(disputed.get("frame_conflict"))
            self.assertEqual(disputed.get("agreed_name"), name)

    def test_blurry_nonexistent_set_and_number_cannot_dispute_valid_exact_frame(self):
        name = "Solemn Simulacrum"
        paper = self._paper(name, ("dsc", "253", ("nonfoil",), False), ("c20", "251", ("nonfoil",), False))
        strong = {"confidence": "strong", "names": [name], "corners": CORNERS}
        primary = self._answer(name, {("dsc", "253"): paper[("dsc", "253")]}, sets=["DSC"], numbers=["253"],
                               language="en", nonfoil=True, finish_mark_near_number=True,
                               name_exact=True, how="name and number")
        primary["read"]["finish_confirmed"] = True
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c.lower() in {"dsc", "c20"}):
            # Both blurry title (name_exact=False) and sharp title (name_exact=True) with bogus unknown set
            # and non-printing number cannot cause false frames-conflict against a valid exact frame.
            for exact_title in (False, True):
                blurry = self._answer(name, paper, sets=["DSCO"], numbers=["283"], language="en",
                                      name_exact=exact_title, how="name", visual=strong)
                blurry["read"]["name"] = name
                for frames, expected in ((((name, primary), (["Solemn Sintulacrunt"], blurry)), "primary"),
                                         (((["Solemn Sintulacrunt"], blurry), (name, primary)), "alternate")):
                    with self.subTest(exact_title=exact_title, expected=expected):
                        _, chosen = scan_burst.choose(*frames)
                        self.assertFalse(chosen.get("frame_conflict"))
                        self.assertEqual(chosen["selected_frame"], expected)
                        self.assertEqual((chosen["read"]["sets"], chosen["read"]["numbers"]), (["DSC"], ["253"]))
                        self.assertTrue(chosen["read"].get("finish_confirmed"))

            # Negative controls: known set code or real printing number of the card still conflict.
            for bad_kw in (dict(sets=["C20"], numbers=["283"]), dict(sets=["DSCO"], numbers=["251"])):
                rival = self._answer(name, paper, language="en", how="name", visual=strong,
                                     **({"name_exact": False} | bad_kw))
                rival["read"]["name"] = name
                with self.subTest(bad_kw=bad_kw):
                    _, disputed = scan_burst.choose(([name, "R 0253", "DSC • EN"], primary), ([], rival))
                    self.assertTrue(disputed.get("frame_conflict"))
                    self.assertEqual(disputed.get("agreed_name"), name)

    def test_frames_conflict_preserves_agreed_name_when_strong_art_confirms_name(self):
        name = "Adaptive Automaton"
        paper = self._paper(name, ("fdn", "723", ("foil",), False), ("brr", "1", ("nonfoil", "foil"), False))
        strong = {"confidence": "strong", "names": [name], "corners": CORNERS}
        first = self._answer(name, {("fdn", "723"): paper[("fdn", "723")]}, sets=["FDN"], numbers=["723"],
                             language="en", name_exact=True, how="name and number")
        second = self._answer(name, {("brr", "1"): paper[("brr", "1")]}, sets=["BRR"], numbers=["1"],
                              language="en", name_exact=False, how="name", visual=strong)
        second["read"]["name"] = name
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(scan.cards, "has_set", return_value=True):
            _, review = scan_burst.choose(([name, "R 0723", "FDN ★ EN"], first), (["Adaptive Auiomaton"], second))
            self.assertTrue(review["frame_conflict"])
            self.assertEqual(review["agreed_name"], name)
            self.assertIn(f"Both frames read {name}", review["message"])

            weak = self._answer(name, {("brr", "1"): paper[("brr", "1")]}, sets=["BRR"], numbers=["1"],
                                language="en", name_exact=False, how="name and number")
            weak["read"]["name"] = name
            _, no_art = scan_burst.choose(([name, "R 0723", "FDN ★ EN"], first), (["Adaptive Auiomaton"], weak))
            self.assertTrue(no_art["frame_conflict"])
            self.assertNotIn("agreed_name", no_art)

    def test_choose_preserves_corners_from_both_frames_across_outcomes(self):
        name = "Solemn Simulacrum"
        paper = self._paper(name, ("dsc", "253", ("nonfoil",), False), ("c20", "251", ("nonfoil",), False))
        pri_c = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
        alt_c = [[0.15, 0.12], [0.85, 0.12], [0.85, 0.88], [0.15, 0.88]]
        out_c = [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]
        self.assertEqual(scan_burst.frame_corners({"visual": {"corners": pri_c}}), pri_c)
        self.assertEqual(scan_burst.frame_corners({"collector_visual": {"corners": alt_c}}), alt_c)
        self.assertEqual(scan_burst.frame_corners({"collector_outline": out_c}), out_c)
        self.assertIsNone(scan_burst.frame_corners({}))

        first = self._answer(name, {("dsc", "253"): paper[("dsc", "253")]}, sets=["DSC"], numbers=["253"],
                             language="en", name_exact=True, how="name and number",
                             collector_visual={"confidence": "strong", "names": [name], "corners": pri_c})
        second = self._answer(name, paper, language="en", name_exact=True, how="name",
                              visual={"confidence": "strong", "names": [name], "corners": alt_c})
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)):
            _, chosen = scan_burst.choose(([name, "R 0253", "DSC • EN"], first), ([name], second))
            self.assertEqual(chosen["_burst_corners"], (pri_c, alt_c))

            # Frame conflict and name conflict both preserve both frames' corners.
            other_paper = self._paper("Llanowar Elves", ("fdn", "227", ("nonfoil",), False))
            rival = self._answer("Llanowar Elves", other_paper, sets=["FDN"], numbers=["227"],
                                 language="en", name_exact=True, how="name and number")
            rival["collector_outline"] = out_c
            _, frame_diff = scan_burst.choose(([name, "R 0253", "DSC • EN"], first), (["Llanowar Elves"], rival))
            self.assertTrue(frame_diff.get("frame_conflict"))
            self.assertEqual(frame_diff["_burst_corners"], (pri_c, out_c))

            rival_conflict = dict(rival, name_conflict=True)
            _, named = scan_burst.choose(([name, "R 0253", "DSC • EN"], first), (["Llanowar Elves"], rival_conflict))
            self.assertTrue(named.get("frame_conflict"))
            self.assertEqual(named["selected_frame"], "alternate")
            self.assertEqual(named["_burst_corners"], (pri_c, out_c))
