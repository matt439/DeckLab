"""Automatic printing recovery uses evidence from the same captured card."""
import unittest
from unittest.mock import patch

from decklab.lib import scan, scan_burst, scan_capture_printing as capture
from decklab.lib.api import collection_scan


class CapturePrintingTests(unittest.TestCase):
    def setUp(self):
        self.name = "Solemn Simulacrum"
        self.paper = {key: {"set": key[0], "collector_number": key[1], "name": self.name,
                            "finishes": ["nonfoil", "foil"]} for key in (("dsc", "253"), ("c20", "253"))}
        self.corners = [[0, 0], [1, 0], [1, 1], [0, 1]]
        self.enterContext(patch.object(capture.scan_printing_review, "paper_for", return_value=self.paper))
        self.enterContext(patch.object(capture.scan_set_model, "catalogue", return_value={}))
        self.enterContext(patch.object(capture.scan_focus, "guide_corners", return_value=self.corners))
        self.ocr = self.enterContext(patch.object(capture.scan_printing_footer, "evidence", return_value={}))
        self.reference = self.enterContext(patch.object(capture.scan_printing_review, "confirm_partial", return_value=None))

    def initial(self, sets=(), numbers=()):
        read = dict(name=self.name, name_exact=True, sets=list(sets), numbers=list(numbers), foil=False, language="")
        return dict(read=read, proposals=[scan._proposal(p, self.name, "name", read) for p in self.paper.values()],
                    message="Check the printing.")

    def test_missing_printed_source_keeps_all_remaining_reprints_in_review(self):
        base = self.paper["dsc", "253"]
        listed = dict(base, set="plst", collector_number="DSC-253", finishes=["nonfoil"])
        promo = dict(base, set="pdsc", collector_number="253s", finishes=["foil"])
        registry = {"dsc": {"footer": {"families": ["dsc"]}},
                    "pdsc": {"parent": "dsc", "set_type": "promo", "footer": {"families": ["dsc"]}}}
        for rows, catalogue in (((listed, promo), registry), ((listed,), {})):
            answer = self.initial(["DSC"], ["253"])
            answer["proposals"] = [scan._proposal(row, self.name, "name and number", answer["read"]) for row in rows]
            with self.subTest(rows=len(rows)), patch.object(capture.scan_set_model, "catalogue", return_value=catalogue), \
                    patch.object(scan.cards, "printing") as source:
                for missing in (None, dict(base, digital=True)):
                    source.return_value = missing
                    result = capture.check_missing_source(answer)
                    self.assertTrue(result["collector_conflict"])
                    self.assertEqual([p["how"] for p in result["proposals"]], ["name"] * len(rows))
                source.return_value = base
                self.assertIs(capture.check_missing_source(answer), answer)

    def test_short_rarity_fragment_on_other_frame_needs_an_adjacent_set_line(self):
        self.paper["dsc", "4"] = dict(self.paper["dsc", "253"], collector_number="4")
        winner = self.initial(["DSC"], ["253"])
        winner["proposals"][0]["how"] = "name and number"
        first = ([self.name, "R 0253", "DSC EN"], winner)
        with patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
            for tail, disputed in ((["U4"], False), (["U4."], False), (["U4", "DSC EN"], True), (["R 4"], True)):
                lines = [self.name, *tail]
                read = scan.read_lines(lines)
                second = (lines, self.initial(read["sets"], read["numbers"]))
                for pair in ((first, second), (second, first)):
                    with self.subTest(tail=tail, primary=pair[0][0]):
                        _, result = scan_burst.choose(*pair)
                        self.assertIs(bool(result.get("frame_conflict")), disputed)

    def test_two_measured_panel_dots_after_a_wider_set_code_misread(self):
        dot = {"set": "dsc", "number": "253", "language": "en", "nonfoil": True,
               "finish_mark_near_number": True, "pixel_dot": True}
        frames = ((b"first", "jpg"), (b"second", "jpg"))

        def replay(*, spelling="OSC", raw=None, measured=None, has_set=None, reverse=False):
            uncertain = self.initial([spelling])
            uncertain["read"].update(raw or {})
            reads = ((["title"], uncertain), (["title"], self.initial()))
            panels = (dict(dot, **(measured or {})), dot)
            with patch.object(collection_scan, "_recognize", side_effect=reads[::-1] if reverse else reads), \
                    patch.object(capture, "_panel_evidence", side_effect=panels[::-1] if reverse else panels), \
                    patch.object(collection_scan, "_unmarked_review", return_value={}), \
                    patch.object(scan.cards, "has_set", side_effect=has_set or (lambda c: c.lower() == "dsc")), \
                    patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
                result = collection_scan.recognize_capture(*frames)
            self.assertNotIn("nonfoil_panel", result)
            return result["read"].get("finish_confirmed", False)

        for reverse in (True, False):
            self.assertTrue(replay(reverse=reverse))
        for change in ({"has_set": lambda c: True}, {"has_set": OSError("index unavailable")}, {"spelling": "ABC"},
                       {"measured": {"pixel_dot": False}},
                       {"measured": {"finish_mark_near_number": False}}, {"raw": {"language": "fr"}},
                       {"raw": {"foil": True}}, {"raw": {"foil_conflict": True}}, {"raw": {"numbers": ["251"]}}):
            with self.subTest(change=change):
                self.assertFalse(replay(**change))
        self.paper["pdsc", "253s"] = dict(self.paper["dsc", "253"], set="pdsc", collector_number="253s",
                                           datestamped_prerelease=True, finishes=["foil"])
        self.assertFalse(replay())

    def test_normal_scan_uses_a_straightened_footer_before_review(self):
        initial = self.initial(numbers=["253"])
        self.ocr.return_value = {"set": "dsc", "language": "en", "foil": True}
        with patch.object(collection_scan, "_recognize", return_value=(["first read"], initial)), \
                patch.object(collection_scan, "_unmarked_review", return_value={}):
            result = collection_scan.recognize_capture((b"photo", "jpg"))
        self.assertEqual(result["read"]["sets"], ["DSC"])
        self.assertEqual(result["read"]["numbers"], ["253"])
        [printing] = result["proposals"]
        self.assertEqual((printing["set"], printing["collector_number"], printing["how"], printing["finish"]),
                         ("dsc", "253", "name and number", "foil"))
        self.assertEqual(printing["language"], "en")
        self.reference.assert_not_called()

    def test_code_reread_needs_a_compatible_number_language_and_spelling(self):
        first = {"number": "253", "set": "dsckx", "language": "en"}
        with patch.object(capture.scan_collector_rows, "rectified_code", return_value={"set": "dsc", "language": "en"}) as row, \
                patch.object(capture, "_known_code", side_effect=lambda code, *_: code in ("dsc", "c20")):
            def recover(panel):
                return capture._recover_panel_code(b"photo", self.corners, panel, self.paper, {})
            self.assertEqual(recover(first), {"set": "dsc", "number": "253", "language": "en"})
            self.assertTrue(recover(dict(first, language="fr"))["language_conflict"])
            for change in ({"set": "c20"}, {"number": "100"}, {"foil": True}, {"foil_conflict": True}):
                panel = {**first, **change}
                row.reset_mock()
                self.assertIs(recover(panel), panel)
                row.assert_not_called()
            panel = dict(first, set="xyz")
            self.assertIs(recover(panel), panel)

    def test_paper_printings_that_reproduce_a_footer_still_require_review(self):
        self.paper["plst", "DSC-253"] = dict(self.paper["dsc", "253"], set="plst", collector_number="DSC-253")
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        result = capture.refine(b"photo", self.initial())
        self.assertEqual([p["set"] for p in result["proposals"]], ["dsc", "plst"])
        self.assertTrue(all(p["how"] == "name and number" for p in result["proposals"]))
        self.reference.assert_not_called()

    def test_complete_edition_reads_one_panel_for_a_missing_physical_finish(self):
        for panel, nonfoil, conflict, lang_conflict in (
                ({"set": "dsc", "number": "253", "language": "en", "nonfoil": True}, True, False, False),
                ({"set": "dsc", "number": "253", "language": "fr", "nonfoil": True}, False, False, True),
                ({"set": "dsc", "nonfoil": True}, False, False, False),
                ({"set": "dsc", "number": "999", "nonfoil": True}, False, False, False),
                ({"set": "c20", "number": "253", "nonfoil": True}, False, True, False),
                ({"conflict": True}, False, False, False)):
            with self.subTest(panel=panel), patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
                initial = self.initial(["DSC"], ["253"])
                initial["read"]["language"] = "en"
                initial["proposals"] = [dict(initial["proposals"][0], how="name and number", language="en")]
                self.ocr.reset_mock()
                self.ocr.return_value = panel
                result = capture.refine(b"photo", initial)
                self.assertEqual(bool(result["read"].get("nonfoil")), nonfoil)
                self.assertEqual(bool(result.get("collector_conflict")), conflict)
                self.assertEqual(bool(result["read"].get("language_conflict")), lang_conflict)
                self.assertEqual(result["proposals"][0]["how"], "name" if conflict else "name and number")
                self.ocr.assert_called_once()
                self.assertTrue(self.ocr.call_args.kwargs["first_pass_only"])

    def test_settled_or_disputed_finishes_do_not_add_an_ocr_pass(self):
        for finishes, read in ((["foil"], {}), (["foil", "nonfoil"], {"nonfoil": True, "finish_confirmed": True}),
                               (["foil", "nonfoil"], {"foil_conflict": True})):
            with self.subTest(finishes=finishes, read=read), patch.object(scan.cards, "printing", return_value={"finishes": finishes}):
                initial = self.initial(["DSC"], ["253"])
                initial["read"].update(read)
                initial["proposals"] = [dict(initial["proposals"][0], how="name and number")]
                self.assertIs(capture.refine(b"photo", initial), initial)
                self.ocr.assert_not_called()

    def test_a_tentative_star_checks_the_matching_panel_without_counting_the_crop_as_another_frame(self):
        with patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
            for glyph in ("foil", "nonfoil"):
                initial = self.initial(["DSC"], ["253"])
                initial["read"].update(foil=True, language="en")
                initial["proposals"] = [dict(initial["proposals"][0], how="name and number", finish="foil")]
                self.ocr.return_value = {"set": "dsc", "number": "253", glyph: True}
                result = capture.refine(b"photo", initial)
                self.assertFalse(result["read"].get("finish_confirmed"))
                self.assertIs(bool(result["read"].get("foil_conflict")), glyph == "nonfoil")

    def test_matching_finish_panel_can_read_a_previously_missing_language(self):
        initial = self.initial(["DSC"], ["253"])
        initial["proposals"] = [dict(initial["proposals"][0], how="name and number")]
        self.ocr.return_value = {"set": "dsc", "number": "253", "language": "fr", "foil": True}
        with patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
            result = capture.refine(b"photo", initial)
        self.assertEqual((result["read"]["foil"], result["read"]["language"]), (True, "fr"))
        choice, = result["proposals"]
        self.assertEqual((choice["finish"], choice["language"]), ("foil", "fr"))

    def test_well_read_pair_can_correct_an_unknown_code_with_same_number(self):
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        with patch.object(scan.cards, "has_set", return_value=False):
            result = capture.refine(b"photo", self.initial(["OSC"], ["253"]))
        self.assertEqual(result["read"]["sets"], ["DSC"])
        self.assertEqual(result["proposals"][0]["how"], "name and number")

    def test_earlier_literal_code_can_complement_rectified_number_and_conflicting_language_stays_unknown(self):
        initial = self.initial(["DSC"])
        initial["read"]["language"] = "ja"
        self.ocr.return_value = {"set": "osc", "number": "253", "language": "en"}
        with patch.object(scan.cards, "has_set", return_value=False):
            result = capture.refine(b"photo", initial)
        self.assertEqual(result["read"]["sets"], ["DSC"])
        self.assertEqual(result["proposals"][0]["how"], "name and number")
        self.assertEqual(result["proposals"][0]["language"], "")
        self.assertTrue(result["read"]["language_conflict"])

    def test_no_set_registry_still_checks_for_promo_pack_siblings(self):
        self.paper["pdsc", "253p"] = dict(self.paper["dsc", "253"], set="pdsc", collector_number="253p")
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        for via_art in (False, True):
            initial = self.initial()
            if via_art:
                initial["read"].update(name=None, name_exact=False)
                initial["visual"] = {"confidence": "strong", "names": [self.name]}
            result = capture.check_reprints(capture.refine(b"photo", initial))
            self.assertEqual([p["set"] for p in result["proposals"]], ["dsc", "pdsc"])
            self.assertIn("stamp", result["message"])

    def test_list_reprint_already_in_review_does_not_hide_another_stamped_sibling(self):
        for code, number in (("plst", "DSC-253"), ("mb1", "58"), ("mb2", "233")):
            self.paper[code, number] = dict(self.paper["dsc", "253"], set=code, collector_number=number,
                                           illustration_id="same-art")
        self.paper["dsc", "253"]["illustration_id"] = "same-art"
        self.paper["c20", "253"]["illustration_id"] = "different-art"
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        result = capture.check_reprints(capture.refine(b"photo", self.initial()))
        self.assertEqual([p["set"] for p in result["proposals"]], ["dsc", "plst", "mb1"])
        self.assertIn("stamp", result["message"])

    def test_capture_uses_a_confirmed_nonfoil_mark_to_exclude_a_foil_only_stamped_edition(self):
        base = self.paper["dsc", "253"]
        self.paper["pdsc", "253s"] = dict(base, set="pdsc", collector_number="253s", datestamped_prerelease=True,
                                         finishes=["foil"])
        with patch.object(collection_scan, "_unmarked_review", return_value={}), \
                patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
            def frame(**marks):
                first = self.initial(["DSC"], ["253"])
                first["read"].update(language="en", **marks)
                first["proposals"] = [dict(first["proposals"][0], how="name and number")]
                return [], capture.check_reprints(first)

            dot = dict(nonfoil=True, finish_mark_near_number=True)
            for marks, second, settles in (
                    (dot, dot, True),
                    (dict(dot, finish_confirmed=True), None, True),
                    (dot, None, False),
                    (dict(dot, finish_confirmed=True), {"foil": True}, False),
                    ({"foil": True, "finish_confirmed": True}, None, False)):
                with self.subTest(marks=marks, second=second):
                    frames = [frame(**marks)] + ([frame(**second)] if second is not None else [])
                    with patch.object(collection_scan, "_read_frame", side_effect=frames):
                        result = collection_scan.recognize_capture((b"a", "jpg"), (b"b", "jpg") if second else None)
                    self.assertEqual([p["set"] for p in result["proposals"]], ["dsc"] if settles else ["dsc", "pdsc"])
                    self.assertEqual(result["read"].get("finish_confirmed", False), settles)
                    if settles:
                        self.assertNotIn("stamp_check", result)
                        self.assertEqual(result["proposals"][0]["finish"], "nonfoil")
                    else:
                        self.assertIn("prerelease date stamp", result["stamp_check"])

    def test_stamp_family_with_other_reproduced_fronts_stays_in_review(self):
        base = self.paper["dsc", "253"]
        self.paper["pdsc", "253s"] = dict(base, set="pdsc", collector_number="253s", datestamped_prerelease=True,
                                         finishes=["foil"])
        self.paper["pdsc", "253p"] = dict(base, set="pdsc", collector_number="253p", finishes=[])
        answer = self.initial(["DSC"], ["253"])
        answer["read"].update(language="en", nonfoil=True, finish_confirmed=True)
        answer["proposals"] = [dict(answer["proposals"][0], how="name and number")]
        with patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
            result = capture.check_stamped_finish(capture.check_reprints(answer))
        self.assertEqual([p["collector_number"] for p in result["proposals"]], ["253", "253s", "253p"])
        self.assertIn("stamp", result["stamp_check"])

    def test_missing_finish_on_stamped_pair_rechecks_only_matching_pictured_card(self):
        base = self.paper["dsc", "253"]
        promo = self.paper["pdsc", "253s"] = dict(base, set="pdsc", collector_number="253s",
                                                  datestamped_prerelease=True, finishes=["foil"])
        start = self.initial(["DSC"], ["253"])
        start["read"]["language"] = "en"
        start["proposals"] = [scan._proposal(p, self.name, "name and number", start["read"]) for p in (base, promo)]
        observed = {"set": "dsc", "number": "253", "language": "en"}
        outline = [[.1, .1], [.9, .1], [.9, .9], [.1, .9]]
        for confidence, title, panel, reread in (
                ("strong", self.name, dict(observed, nonfoil=True, finish_mark_near_number=True), True),
                ("strong", self.name, dict(observed, number="130", nonfoil=True), True),
                ("review", self.name, {}, False), ("strong", "Some other card", {}, False)):
            detection = {"confidence": confidence, "candidates": [{"name": title}], "corners": outline}
            with self.subTest(detection=detection, panel=panel), \
                    patch.object(capture.scan_visual, "available", return_value=True), \
                    patch.object(capture.scan_visual, "identify", return_value=detection), \
                    patch.object(capture.scan_visual, "card_name", side_effect=lambda hit: hit["name"]):
                self.ocr.reset_mock()
                self.ocr.side_effect = [observed, panel]
                answer = capture.refine(b"photo", start)
                self.assertEqual(self.ocr.call_count, 2 if reread else 1)
                self.assertEqual(bool(answer["read"].get("nonfoil")), reread and panel.get("number") == "253")
                self.assertEqual(bool(answer.get("collector_conflict")), reread and panel.get("number") != "253")
                self.assertFalse(answer["read"].get("finish_confirmed"))

    def test_dot_does_not_exclude_foil_promo_pack_or_a_suffixed_printing_with_no_prerelease_metadata(self):
        base = self.paper["dsc", "253"]
        answer = self.initial(["DSC"], ["253"])
        answer["read"].update(language="en", nonfoil=True, finish_confirmed=True)
        answer["proposals"] = [dict(answer["proposals"][0], how="name and number")]
        for suffix in ("p", "s"):
            key = ("pdsc", "253" + suffix)
            self.paper[key] = dict(base, set=key[0], collector_number=key[1], set_type="promo", finishes=["foil"])
            with self.subTest(suffix=suffix), patch.object(scan.cards, "printing", side_effect=lambda *k: self.paper.get(k)):
                result = capture.check_stamped_finish(capture.check_reprints(answer))
                self.assertEqual([p["collector_number"] for p in result["proposals"]], ["253", key[1]])
                self.assertEqual(result["stamp_check"], "Check the card for a reprint stamp.")
            del self.paper[key]

    def test_new_literal_identity_clears_an_earlier_frames_stamp_prompt(self):
        earlier = self.initial(["DSC"], ["253"])
        self.paper["pdsc", "253s"] = dict(self.paper["dsc", "253"], set="pdsc", collector_number="253s",
                                         datestamped_prerelease=True)
        earlier["proposals"] = [dict(earlier["proposals"][0], how="name and number")]
        earlier = capture.check_reprints(earlier)
        later = self.initial(["C20"], ["253"])
        later["proposals"] = [dict(later["proposals"][1], how="name and number")]
        result = capture.check_reprints({**earlier, **later})
        self.assertNotIn("stamp_check", result)
        self.assertNotIn("stamp_source", result)

    def test_competing_literal_edition_outside_the_stamp_family_keeps_all_choices(self):
        base = self.paper["dsc", "253"]
        self.paper["pdsc", "253s"] = dict(base, set="pdsc", collector_number="253s", finishes=["foil"])
        answer = self.initial(["DSC"], ["253"])
        answer["read"].update(language="en", nonfoil=True, finish_confirmed=True)
        # Matching number on a different edition doesn't bind its marks to this family.
        answer["proposals"] = [dict(p, how="name and number") for p in answer["proposals"]]
        result = capture.check_reprints(answer)
        self.assertEqual({p["set"] for p in result["proposals"]}, {"dsc", "c20", "pdsc"})
        self.assertIs(capture.check_stamped_finish(result), result)

    def test_foil_only_sibling_keeps_its_photographed_footer_for_the_phone_without_a_registry(self):
        base = self.paper["dsc", "253"]
        base["finishes"] = ["nonfoil"]
        self.paper["pdsc", "253s"] = dict(base, set="pdsc", collector_number="253s", datestamped_prerelease=True,
                                         finishes=["foil"])
        answer = self.initial(["DSC"], ["253"])
        answer["read"].update(language="en", foil=True, finish_confirmed=True)
        answer["proposals"] = [dict(answer["proposals"][0], how="name and number")]
        with patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)), \
                patch.object(collection_scan, "_read_frame", return_value=([], capture.check_reprints(answer))), \
                patch.object(collection_scan, "_unmarked_review", return_value={}):
            result = collection_scan.describe_capture(collection_scan.recognize_capture((b"photo", "jpg")))
        choice, = result["proposals"]
        self.assertEqual((choice["set"], choice["collector_number"]), ("pdsc", "253s"))
        self.assertEqual((choice["footer_codes"], choice["footer_number"]), (["dsc"], "253"))
        self.assertTrue(result["read"]["finish_confirmed"])

    def test_conflicting_real_codes_or_numbers_cannot_settle_the_edition(self):
        self.ocr.return_value = {"set": "dsc", "number": "253"}
        for sets, numbers in ((["C20"], ["253"]), (["DSC"], ["252"])):
            with self.subTest(sets=sets, numbers=numbers), patch.object(scan.cards, "has_set", return_value=True):
                result = capture.refine(b"photo", self.initial(sets, numbers))
                self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))
                self.assertIn("disagree", result["message"])
        self.reference.assert_not_called()

    def test_divided_panel_cannot_confirm_or_seed_a_retry_from_an_earlier_number(self):
        initial = self.initial(numbers=["253"])
        initial["proposals"][0]["how"] = "name and number"
        self.ocr.return_value = {"conflict": True}
        result = capture.refine(b"photo", initial)
        self.assertEqual(result["read"]["numbers"], [])
        self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))
        self.assertIn("disagree", result["message"])
        self.reference.assert_not_called()

    def test_conflicting_marks_stay_unknown_after_another_read_identifies_the_edition(self):
        for conflicts_on_panel in (True, False):
            initial = self.initial(numbers=["253"])
            panel = {"set": "dsc", "language": "en", "foil": True}
            if conflicts_on_panel:
                initial["read"].update(foil=True, language="en")
            source = panel if conflicts_on_panel else initial["read"]
            source.update(language_conflict=True, foil_conflict=True)
            self.ocr.return_value = panel
            with self.subTest(conflicts_on_panel=conflicts_on_panel):
                result = capture.refine(b"photo", initial)
                self.assertEqual(result["read"]["language"], "")
                self.assertFalse(result["read"]["foil"])
                self.assertTrue(result["read"]["language_conflict"])
                self.assertTrue(result["read"]["foil_conflict"])
                choice, = result["proposals"]
                self.assertEqual((choice["set"], choice["language"], choice["finish"]), ("dsc", "", "nonfoil"))

    def test_rectified_ocr_spelling_correction_requires_title_number_and_an_unknown_code(self):
        self.ocr.return_value = {"set": "osc", "number": "253"}
        for existing, how in ((False, "name and number"), (True, "name")):
            with self.subTest(existing=existing), patch.object(scan.cards, "has_set", return_value=existing):
                result = capture.refine(b"photo", self.initial())
                self.assertEqual(result["proposals"][0]["how"], how)
                self.assertEqual(result["read"]["sets"], ["OSC"])
                if not existing:
                    self.assertEqual([p["set"] for p in result["proposals"]], ["dsc"])
        self.reference.assert_not_called()

    def test_guessed_set_spelling_can_be_checked_against_the_detected_panel(self):
        initial = self.initial(sets=["OSC"], numbers=["253"])
        initial["read"].update(language="en", foil=True, foil_asterisk=True)
        initial["proposals"] = [dict(initial["proposals"][0], how="name and number")]
        panel = {"set": "dsc", "number": "253", "language": "en", "nonfoil": True, "pixel_dot": True}
        model_corners = [[.1, .1], [.9, .1], [.9, .9], [.1, .9]]
        with patch.object(scan.cards, "has_set", return_value=False), \
                patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)), \
                patch.object(capture.scan_visual, "available", return_value=True), \
                patch.object(capture.scan_visual, "identify", return_value={"corners": model_corners}):
            self.ocr.return_value = panel
            fixed = capture.refine(b"photo", initial)
            self.assertEqual(self.ocr.call_args.args[2], model_corners)
            self.assertEqual(fixed["read"]["sets"], ["DSC"])
            self.assertTrue(fixed["read"]["nonfoil"])
            self.assertFalse(fixed["read"]["foil_conflict"])
            self.assertEqual(fixed["proposals"][0]["finish"], "nonfoil")
            self.ocr.return_value = {"set": "dsc", "number": "253"}
            unmarked = capture.refine(b"photo", initial)
            self.assertFalse(unmarked["read"]["foil"] or unmarked["read"]["nonfoil"])
            self.ocr.return_value = {"set": "dsc"}
            self.assertIs(capture.refine(b"photo", initial), initial)
            for conflicting in ({"set": "c20", "number": "253"}, {"set": "dsc", "number": "254"}):
                self.ocr.return_value = conflicting
                self.assertTrue(capture.refine(b"photo", initial)["collector_conflict"])
            self.ocr.return_value = panel
            genuine_star = dict(initial, read=dict(initial["read"], foil_asterisk=False))
            self.assertTrue(capture.refine(b"photo", genuine_star)["read"]["foil_conflict"])
            with patch.object(scan.cards, "has_set", return_value=True):
                self.assertIs(capture.refine(b"photo", initial), initial)

    def test_clipped_panel_preserves_literal_disputes_even_when_only_the_finish_was_missing(self):
        initial = self.initial(["DSC"], ["253"])
        initial["proposals"] = [dict(initial["proposals"][0], how="name and number")]
        panel = {"set": "dsc", "number": "253", "language": "en"}
        clipped = [[-.01, 0], [1, 0], [1, 1], [-.01, 1]]
        cases = [({"number": "254"}, panel, "collector_conflict"),
                 ({"set": "c20"}, panel, "collector_conflict"),
                 (panel, {"number": "254"}, "collector_conflict"),
                 (dict(panel, foil=True), dict(panel, nonfoil=True), "foil_conflict"),
                 (dict(panel, language="fr"), dict(panel, nonfoil=True), "language_conflict"),
                 (dict(panel, foil=True), dict(panel, foil=True), "foil")]
        for first, second, expected in cases:
            with self.subTest(first=first, second=second), \
                    patch.object(capture.scan_focus, "guide_corners", side_effect=[self.corners, clipped]), \
                    patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
                self.ocr.side_effect = [first, second]
                result = capture.refine(b"photo", initial)
                self.assertTrue(result.get(expected) or result["read"].get(expected))
                self.assertFalse(result["read"].get("finish_confirmed"))
                if expected == "collector_conflict":
                    self.assertEqual({p["how"] for p in result["proposals"]}, {"name"})
                if expected == "language_conflict":
                    self.assertEqual(result["read"]["language"], "")
                    self.assertFalse(result["read"].get("nonfoil"))

    def test_only_readable_panel_can_supply_one_field_from_the_clipped_outline(self):
        clipped = [[-.01, 0], [1, 0], [1, 1], [-.01, 1]]
        for initial in (self.initial(), self.initial(numbers=["253"])):
            with self.subTest(numbers=initial["read"]["numbers"]), \
                    patch.object(capture.scan_focus, "guide_corners", side_effect=[self.corners, clipped]), \
                    patch.object(capture.scan_collector_rows, "recover", return_value={}):
                self.ocr.side_effect = [{}, {"set": "dsc", "language": "en"}]
                result = capture.refine(b"photo", initial)
                self.assertEqual(result["read"]["sets"], ["DSC"])
                self.assertEqual(result["collector_outline"], clipped)
                if initial["read"]["numbers"]:
                    self.assertEqual(result["proposals"][0]["how"], "name and number")
                else:
                    self.assertEqual(self.reference.call_args.args[-1], clipped)

    def test_rectified_and_whole_card_marks_must_agree_on_the_same_copy(self):
        for earlier, later in (("nonfoil", "foil"), ("foil", "nonfoil")):
            with self.subTest(earlier=earlier):
                initial = self.initial(numbers=["253"])
                initial["read"][earlier] = True
                self.ocr.return_value = {"set": "dsc", later: True}
                result = capture.refine(b"photo", initial)
                self.assertEqual(result["proposals"][0]["how"], "name and number")
                self.assertTrue(result["read"]["foil_conflict"])
                self.assertFalse(result["read"]["foil"] or result["read"]["nonfoil"])

    def test_a_model_name_and_misspelled_code_need_independent_printing_evidence(self):
        initial = self.initial()
        initial["read"].update(name=None, name_exact=False)
        initial["visual"] = {"names": [self.name], "confidence": "strong", "corners": self.corners}
        self.ocr.return_value = {"set": "osc", "number": "253"}
        with patch.object(scan.cards, "has_set", return_value=False):
            unchecked = capture.refine(b"photo", initial)
            self.assertTrue(all(p["how"] == "name" for p in unchecked["proposals"]))
            self.reference.return_value = self.paper["dsc", "253"]
            result = capture.refine(b"photo", initial)
        self.assertEqual(result["proposals"][0]["how"], "art and number")
        self.assertEqual(result["read"]["sets"], ["OSC"])

    def test_reference_confirmation_does_not_invent_a_missing_ocr_field(self):
        self.ocr.return_value = {"number": "253"}
        self.reference.return_value = self.paper["dsc", "253"]
        result = capture.refine(b"photo", self.initial())
        self.assertEqual(result["read"]["sets"], [])
        self.assertEqual(result["proposals"][0]["how"], scan.REFERENCE_MATCH)
        self.assertEqual(result["proposals"][0]["set"], "dsc")

    def test_pending_printing_choices_retain_observed_finish_and_agreed_language(self):
        for old_sets in ([], ["DSC"]):
            with self.subTest(old_sets=old_sets):
                initial = self.initial(old_sets)
                initial["read"]["language"] = "ja"
                for proposal in initial["proposals"]:
                    proposal["language"] = "ja"
                self.ocr.return_value = {"set": "dsc", "language": "en", "foil": True}
                result = capture.refine(b"photo", initial)
                self.assertEqual(result["read"]["sets"], ["DSC"])
                self.assertTrue(result["read"]["foil"])
                self.assertEqual(result["read"]["language"], "")
                self.assertTrue(all((p["how"], p["finish"], p["language"]) == ("name", "foil", "")
                                    for p in result["proposals"]))

    def test_untitled_alternate_frame_can_dispute_a_reference_confirmed_printing(self):
        self.ocr.return_value = {"number": "253"}
        self.reference.return_value = self.paper["dsc", "253"]
        confirmed = ([], capture.refine(b"primary", self.initial()))
        for other_set, conflict in (("DSC", False), ("C20", True)):
            alternate = self.initial([other_set])
            alternate["read"].update(name=None, name_exact=False)
            alternate["proposals"] = []
            for frames in ((confirmed, ([], alternate)), (([], alternate), confirmed)):
                with self.subTest(other_set=other_set), patch.object(scan_burst.cards, "printing", return_value={}):
                    _, result = scan_burst.choose(*frames)
                    self.assertEqual(bool(result.get("frame_conflict")), conflict)

    def test_burst_keeps_mark_disagreements_when_it_selects_a_stronger_printing(self):
        self.ocr.return_value = {"set": "dsc", "number": "253", "foil": True, "language": "en"}
        confirmed = capture.refine(b"photo", self.initial())
        partial = self.initial(numbers=["253"])
        partial["read"].update(foil_conflict=True, language="ja")
        for frames in ((confirmed, partial), (partial, confirmed)):
            with patch.object(scan.cards, "printing", return_value=self.paper["dsc", "253"]):
                _, result = scan_burst.choose(([], frames[0]), ([], frames[1]))
            self.assertNotIn("frame_conflict", result)
            self.assertTrue(result["read"]["language_conflict"])
            self.assertTrue(result["read"]["foil_conflict"])
            self.assertEqual((result["read"]["language"], result["read"]["foil"]), ("", False))
            choice, = result["proposals"]
            self.assertEqual((choice["set"], choice["language"], choice["finish"]), ("dsc", "", "nonfoil"))

    def test_burst_cannot_attach_marks_from_a_disputed_number_to_the_stronger_edition(self):
        self.ocr.return_value = {"set": "dsc", "number": "254", "foil": True, "language": "fr"}
        disputed = capture.refine(b"first", self.initial(numbers=["253"]))
        self.assertTrue(disputed["collector_conflict"])
        edition = self.initial(["DSC"], ["253"])
        edition["proposals"] = [dict(edition["proposals"][0], how="name and number")]
        for frames in ((disputed, edition), (edition, disputed)):
            with patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)):
                _, result = scan_burst.choose(([], frames[0]), ([], frames[1]))
            self.assertFalse(result["read"]["foil"])
            self.assertEqual(result["read"]["language"], "")
            self.assertEqual(result["proposals"][0]["finish"], "nonfoil")

    def test_single_finish_printings_still_check_the_other_physical_frame(self):
        from decklab.lib.api import collection_scan
        first = self.initial(["DSC"], ["253"])
        second = self.initial(["C20"], ["254"])
        for answer in (first, second):
            answer["proposals"] = [dict(answer["proposals"][0], how="name and number")]
        with patch.object(scan.cards, "printing", return_value={"finishes": ["nonfoil"]}), \
                patch.object(collection_scan, "_read_frame", side_effect=[([], first), ([], second)]) as reader:
            _, result = collection_scan._recognize_burst((b"one", "jpg"), (b"two", "jpg"))
        self.assertEqual(reader.call_count, 2)
        self.assertTrue(result["frame_conflict"])

    def test_only_an_independently_identified_name_can_trigger_reference_confirmation(self):
        initial = self.initial(numbers=["253"])
        initial["read"]["name_exact"] = False
        initial["visual"] = {"names": [self.name], "confidence": "review"}
        self.assertIs(capture.refine(b"photo", initial), initial)
        self.ocr.assert_not_called()
        self.reference.assert_not_called()

    def test_review_collector_visual_retries_clipped_guide_only_with_partial_evidence(self):
        vc_corners = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
        gc_corners = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
        paper = {
            ("fdn", "723"): {"set": "fdn", "collector_number": "723", "name": "Adaptive Automaton",
                             "finishes": ["foil"]},
            ("fdn", "250"): {"set": "fdn", "collector_number": "250", "name": "Adaptive Automaton",
                             "finishes": ["nonfoil", "foil"]},
            ("m12", "201"): {"set": "m12", "collector_number": "201", "name": "Adaptive Automaton",
                             "finishes": ["nonfoil", "foil"]},
        }

        def make_answer(current_paper):
            read = dict(name="Adaptive Automaton", name_exact=True, sets=[], numbers=[], foil=False, language="")
            return dict(
                read=read,
                proposals=[scan._proposal(p, "Adaptive Automaton", "name", read) for p in current_paper.values()],
                message="Check the printing.",
                collector_visual={"confidence": "review", "corners": vc_corners},
            )

        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(capture.scan_focus, "guide_corners", return_value=gc_corners) as guide, \
                patch.object(scan.cards, "has_set", side_effect=lambda code: code in {"fdn", "m12"}), \
                patch.object(scan.cards, "printing", side_effect=lambda *key: paper.get(key)):
            # Partial vc evidence ({'number': '723'}) retries guide_corners(allow_clipped=True) and resolves FDN/723.
            self.ocr.side_effect = [{"number": "723"}, {"set": "fon", "number": "723", "language": "en"}]
            result = capture.refine(b"photo", make_answer(paper))
            guide.assert_called_once_with(b"photo", allow_clipped=True)
            self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                             [("fdn", "723", "name and number")])

            # Empty vc evidence ({}) retries guide_corners(allow_clipped=True) and resolves when gc succeeds.
            guide.reset_mock()
            self.ocr.side_effect = [{}, {"set": "fdn", "number": "723", "language": "en"}]
            result = capture.refine(b"photo", make_answer(paper))
            guide.assert_called_once_with(b"photo", allow_clipped=True)
            self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                             [("fdn", "723", "name and number")])

            # Empty gc retry (use_retry=False, no conflict) breaks cleanly without a duplicate printing-panel pass.
            from decklab.lib import scan_trace
            guide.reset_mock()
            self.ocr.side_effect = [{"set": "fon", "language": "en"}, {}]
            with scan_trace.capture() as trace:
                result = capture.refine(b"photo", make_answer(paper))
            guide.assert_called_once_with(b"photo", allow_clipped=True)
            self.assertFalse(result.get("collector_conflict"))
            self.assertEqual(sum(1 for e in trace if e["stage"] == "printing-panel"), 1)

            # Set-only vc evidence resolves when gc retry supplies the matching pair.
            guide.reset_mock()
            self.ocr.side_effect = [{"set": "fon", "language": "en"}, {"set": "fdn", "number": "723", "language": "en"}]
            result = capture.refine(b"photo", make_answer(paper))
            guide.assert_called_once_with(b"photo", allow_clipped=True)
            self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                             [("fdn", "723", "name and number")])

            # Strong visual corners yielding empty evidence also fall back to guide_corners(allow_clipped=True).
            guide.reset_mock()
            strong_answer = make_answer(paper)
            strong_answer["collector_visual"] = {"confidence": "strong", "corners": vc_corners}
            self.ocr.side_effect = [{}, {"set": "fdn", "number": "723", "language": "en"}]
            result = capture.refine(b"photo", strong_answer)
            guide.assert_called_once_with(b"photo", allow_clipped=True)
            self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                             [("fdn", "723", "name and number")])

            # Number-only vc evidence already confirmed by reference does NOT retry guide_corners.
            guide.reset_mock()
            self.ocr.side_effect = [{"number": "723"}]
            self.reference.return_value = paper[("fdn", "723")]
            try:
                result = capture.refine(b"photo", make_answer(paper))
            finally:
                self.reference.return_value = None
            guide.assert_not_called()
            self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                             [("fdn", "723", scan.REFERENCE_MATCH)])

            # Disagreement between vc partial number and gc retry returns collector_conflict.
            guide.reset_mock()
            self.ocr.side_effect = [{"number": "723"}, {"set": "fdn", "number": "250", "language": "en"}]
            result = capture.refine(b"photo", make_answer(paper))
            guide.assert_called_once_with(b"photo", allow_clipped=True)
            self.assertTrue(result.get("collector_conflict"))
            self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))

        # Missing-printing counterfactual: hiding FDN/723 from paper withholds automatic resolution.
        hidden = {k: v for k, v in paper.items() if k != ("fdn", "723")}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=hidden), \
                patch.object(capture.scan_focus, "guide_corners", return_value=gc_corners) as guide, \
                patch.object(scan.cards, "has_set", side_effect=lambda code: code in {"fdn", "m12"}), \
                patch.object(scan.cards, "printing", side_effect=lambda *key: hidden.get(key)):
            self.ocr.side_effect = [{"number": "723"}, {"set": "fon", "number": "723", "language": "en"}]
            result = capture.refine(b"photo", make_answer(hidden))
            guide.assert_called_once_with(b"photo", allow_clipped=True)
            self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))

    def test_clean_read_drops_single_char_unknown_set_noise_only(self):
        paper = {
            ("dsc", "253"): {"set": "dsc", "collector_number": "253", "name": self.name, "finishes": ["nonfoil"]},
            ("dsk", "253"): {"set": "dsk", "collector_number": "253", "name": self.name, "finishes": ["nonfoil"]},
        }
        base = {"numbers": ["253"], "sets": []}
        with patch.object(scan.cards, "has_set", side_effect=lambda code: code in {"dsc", "dsk"}):
            cleaned = capture._clean_read(dict(base, sets=["DSC", "DEC"]), paper, {})
            self.assertEqual(cleaned["sets"], ["DSC"])
            two_known = capture._clean_read(dict(base, sets=["DSC", "DSK"]), paper, {})
            self.assertEqual(two_known["sets"], ["DSC", "DSK"])
            too_far = capture._clean_read(dict(base, sets=["DSC", "XYZ"]), paper, {})
            self.assertEqual(too_far["sets"], ["DSC", "XYZ"])

    def test_clean_panel_corroborated_by_art_overrides_contradicted_number_only_read(self):
        name = "Adaptive Automaton"
        paper = {
            ("fdn", "723"): {"set": "fdn", "collector_number": "723", "name": name,
                             "finishes": ["foil"], "illustration_id": "art-modern"},
            ("brr", "1"): {"set": "brr", "collector_number": "1", "name": name,
                           "finishes": ["nonfoil", "foil"], "illustration_id": "art-retro"},
        }
        read = dict(name=name, name_exact=False, sets=[], numbers=["1"], foil=False, language="")
        initial = dict(read=read, proposals=[scan._proposal(p, name, "name", read) for p in paper.values()],
                       visual={"confidence": "strong", "names": [name], "corners": self.corners,
                               "front_illustration_id": "art-modern"},
                       message="Check the printing.")
        self.ocr.return_value = {"set": "fdn", "number": "723", "language": "en"}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper):
            result = capture.refine(b"photo", initial)
            self.assertFalse(result.get("collector_conflict"))
            self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                             [("fdn", "723", "art and number")])

            # Negative controls: same art on rival number, missing art, or missing target printing stay disputed.
            same_art = {**paper, ("brr", "1"): dict(paper[("brr", "1")], illustration_id="art-modern")}
            with patch.object(capture.scan_printing_review, "paper_for", return_value=same_art):
                self.assertTrue(capture.refine(b"photo", initial).get("collector_conflict"))
            no_art = dict(initial, visual={"confidence": "strong", "names": [name], "corners": self.corners})
            self.assertTrue(capture.refine(b"photo", no_art).get("collector_conflict"))
            hidden = {("brr", "1"): paper[("brr", "1")]}
            with patch.object(capture.scan_printing_review, "paper_for", return_value=hidden), \
                    patch.object(scan.cards, "printing", side_effect=lambda *k: hidden.get(k)):
                self.assertTrue(capture.refine(b"photo", initial).get("collector_conflict"))

    def test_clean_panel_corroborated_by_art_overrides_wrong_card_ocr_number(self):
        name = "Ramos, Dragon Engine"
        paper = {
            ("fdn", "678"): {"set": "fdn", "collector_number": "678", "name": name,
                             "finishes": ["nonfoil"], "illustration_id": "art-ramos"},
        }
        other_card = {"set": "fdn", "collector_number": "676", "name": "Mazemind Tome",
                      "canonical_name": "Mazemind Tome", "finishes": ["nonfoil"]}
        self.ocr.return_value = {"set": "fdn", "number": "678", "language": "en"}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c in {"fdn", "c20"}), \
                patch.object(scan.cards, "printing", side_effect=lambda s, n: other_card if (s, n) == ("fdn", "676") else paper.get((s, n))):
            for prev_set in ("FON", "FDN"):
                read = dict(name=name, name_exact=True, sets=[prev_set], numbers=["676"], foil=False, language="en")
                initial = dict(read=read,
                               proposals=[scan._proposal(other_card, "Mazemind Tome", "number", read),
                                          scan._proposal(paper[("fdn", "678")], name, "name", read)],
                               front_illustration_id="art-ramos",
                               collector_visual={"confidence": "strong", "names": [name], "corners": self.corners,
                                                 "front_illustration_id": "art-ramos"},
                               message="Check the printing.")
                with self.subTest(prev_set=prev_set):
                    result = capture.refine(b"photo", initial)
                    self.assertFalse(result.get("collector_conflict"))
                    self.assertEqual([(p["set"], p["collector_number"], p["how"]) for p in result["proposals"]],
                                     [("fdn", "678", "name and number")])

            # Competing real set code, missing art, or unindexed number must stay disputed.
            read = dict(name=name, name_exact=True, sets=["C20"], numbers=["676"], foil=False, language="en")
            competing = dict(read=read, proposals=[scan._proposal(paper[("fdn", "678")], name, "name", read)],
                             front_illustration_id="art-ramos", message="Check.")
            self.assertTrue(capture.refine(b"photo", competing).get("collector_conflict"))
            read_fdn = dict(read, sets=["FDN"])
            no_art = dict(read=read_fdn, proposals=[scan._proposal(paper[("fdn", "678")], name, "name", read_fdn)],
                          message="Check.")
            self.assertTrue(capture.refine(b"photo", no_art).get("collector_conflict"))
            with patch.object(scan.cards, "printing", side_effect=lambda s, n: paper.get((s, n))):
                missing_row = dict(read=read_fdn,
                                   proposals=[scan._proposal(paper[("fdn", "678")], name, "name", read_fdn)],
                                   front_illustration_id="art-ramos", message="Check.")
                self.assertTrue(capture.refine(b"photo", missing_row).get("collector_conflict"))

    def test_check_number_art_vetoes_contradicted_number_on_strong_visual_without_exact_name(self):
        name = "Adaptive Automaton"
        brr = {"set": "brr", "collector_number": "1", "name": name, "finishes": ["nonfoil"],
               "illustration_id": "art-retro"}
        read = dict(name=None, name_exact=False, sets=[], numbers=["1"], foil=False, language="")
        answer = dict(read=read, proposals=[scan._proposal(brr, name, "art and number", read)],
                      visual={"confidence": "strong", "names": [name], "corners": self.corners,
                              "front_illustration_id": "art-modern"},
                      message="Matched.")
        with patch.object(scan.cards, "printing", return_value=brr):
            vetoed = capture.check_number_art(answer)
        self.assertTrue(vetoed["collector_conflict"])
        self.assertEqual(vetoed["rejected_edition"], ("brr", "1"))
        self.assertEqual(vetoed["read"]["numbers"], [])
        self.assertEqual(vetoed["proposals"][0]["how"], "name")
        self.assertIn(name, vetoed["message"])

    def test_refine_cleans_duplicate_near_match_set_code_on_numbered_title_without_exact_name(self):
        name = "Burnished Hart"
        paper = {("fdn", "250"): {"set": "fdn", "collector_number": "250", "name": name, "finishes": ["nonfoil"]}}
        read = dict(name=name, name_exact=False, sets=["FDN", "FZN"], numbers=["250"], foil=False, language="en")
        initial = dict(read=read, proposals=[scan._proposal(paper[("fdn", "250")], name, "name and number", read)],
                       message="Read Burnished Hart, FDN 250.")
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c == "fdn"), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)):
            result = capture.refine(b"photo", initial)
        self.assertEqual(result["read"]["sets"], ["FDN"])
        self.assertEqual(result["proposals"][0]["how"], "name and number")
        self.ocr.assert_not_called()

    def test_recheck_burst_finish_skips_single_finish_and_reuses_existing_visual_corners(self):
        single = {("fdn", "672"): {"set": "fdn", "collector_number": "672", "name": "Diamond Mare",
                                   "finishes": ["nonfoil"]}}
        read_ast = dict(name="Diamond Mare", name_exact=True, sets=["FDN"], numbers=["672"],
                        foil=True, foil_asterisk=True, language="en")
        ans_single = dict(read=read_ast,
                          proposals=[scan._proposal(single[("fdn", "672")], "Diamond Mare", "name and number", read_ast)],
                          message="Read Diamond Mare, FDN 672.")
        frame_s = (["Diamond Mare"], ans_single)
        with patch.object(capture.scan_printing_review, "paper_for", return_value=single), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: single.get(k)):
            self.assertFalse(collection_scan._needs_finish_recheck(frame_s, frame_s, ans_single))
            calls = []
            out = capture.recheck_burst_finish((b"p1", b"p2"), frame_s, frame_s, frame_s,
                                               corners_for_photo=lambda p: calls.append(p) or self.corners)
            self.assertIs(out, frame_s)
            self.assertEqual(calls, [])

        # Multi-finish card: frame with collector_visual corners skips scan_visual.identify;
        # matching set skips panel re-run too, while missing set reuses collector_visual corners directly.
        multi = {("cmm", "385"): {"set": "cmm", "collector_number": "385", "name": "Foundry Inspector",
                                  "finishes": ["nonfoil", "foil"]}}
        vc = [[0.05, 0.05], [0.95, 0.05], [0.95, 0.95], [0.05, 0.95]]
        r1 = dict(name="Foundry Inspector", name_exact=True, sets=["CMM"], numbers=["385"],
                  foil=False, language="en")
        r2 = dict(name="Foundry Inspector", name_exact=True, sets=[], numbers=["385"],
                  foil=False, language="en")
        f1 = (["Foundry Inspector"], dict(read=r1,
                                          proposals=[scan._proposal(multi[("cmm", "385")], "Foundry Inspector", "name and number", r1)],
                                          collector_visual={"confidence": "strong", "corners": vc},
                                          message="Read."))
        f2 = (["Foundry Inspector"], dict(read=r2,
                                          proposals=[scan._proposal(multi[("cmm", "385")], "Foundry Inspector", "name and number", r2)],
                                          collector_visual={"confidence": "strong", "corners": vc},
                                          message="Read."))
        calls = []
        self.ocr.reset_mock()
        self.ocr.return_value = {"set": "cmm", "number": "385", "language": "en", "nonfoil": True,
                                 "pixel_dot": True, "finish_mark_near_number": True}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=multi), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: multi.get(k)):
            chosen = scan_burst.choose(f1, f2)
            capture.recheck_burst_finish((b"p1", b"p2"), f1, f2, chosen,
                                         corners_for_photo=lambda p: calls.append(p) or self.corners)
        self.assertEqual(calls, [])
        self.ocr.assert_called_once()
        self.assertEqual(self.ocr.call_args.args[0], b"p2")
        self.assertEqual(self.ocr.call_args.args[2], vc)

        # When corners_for_photo must run via collection_scan._recheck_burst_finish, expected_name is passed.
        f_no_vc = (["Foundry Inspector"], dict(read=r1,
                                               proposals=[scan._proposal(multi[("cmm", "385")], "Foundry Inspector", "name and number", r1)],
                                               message="Read."))
        with patch.object(capture.scan_printing_review, "paper_for", return_value=multi), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: multi.get(k)), \
                patch.object(collection_scan.scan_visual, "identify", return_value={"corners": vc}) as vis:
            collection_scan._recheck_burst_finish((b"p1", b"p2"), f_no_vc, f_no_vc, scan_burst.choose(f_no_vc, f_no_vc))
        self.assertTrue(vis.called)
        self.assertTrue(all(call.kwargs.get("expected_name") == "Foundry Inspector" for call in vis.call_args_list))

    def test_unmarked_review_falls_back_to_collector_visual_and_outline_corners(self):
        vc = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
        oc = [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]
        base = {"read": {"name": self.name, "name_exact": True}}
        with patch.object(collection_scan.scan_printing_review, "unmarked_choices", return_value=[{"set": "lea"}]), \
                patch.object(collection_scan.scan_set_model, "inspect", return_value=({}, {})) as inspect:
            collection_scan._unmarked_review(dict(base, collector_visual={"corners": vc}), b"photo")
            self.assertEqual(inspect.call_args.args, (b"photo", vc))
            collection_scan._unmarked_review(dict(base, collector_outline=oc), b"photo")
            self.assertEqual(inspect.call_args.args, (b"photo", oc))

    def test_read_frame_vetoes_art_contradicted_number_before_reprint_twins_expand(self):
        name = "Adaptive Automaton"
        paper = {
            ("brr", "1"): {"set": "brr", "collector_number": "1", "name": name,
                           "finishes": ["nonfoil"], "illustration_id": "art-retro"},
            ("plst", "BRR-1"): {"set": "plst", "collector_number": "BRR-1", "name": name,
                                "finishes": ["nonfoil"], "illustration_id": "art-retro"},
            ("fdn", "723"): {"set": "fdn", "collector_number": "723", "name": name,
                             "finishes": ["foil"], "illustration_id": "art-modern"},
        }
        read = dict(name=name, name_exact=True, sets=[], numbers=["1"], foil=False, language="")
        recognized = dict(read=read, proposals=[scan._proposal(paper[("brr", "1")], name, "name and number", read)],
                          front_illustration_id="art-modern", message="Matched.")
        with patch.object(collection_scan, "_recognize", return_value=([name], recognized)), \
                patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                patch.object(collection_scan.scan_collector_transfer, "recover", side_effect=lambda _p, _f, orig, _i: orig):
            _, result = collection_scan._read_frame(b"photo", "jpg")
        self.assertTrue(result["collector_conflict"])
        self.assertEqual(result["rejected_edition"], ("brr", "1"))
        self.assertNotIn("stamp_check", result)
        self.assertEqual([p["how"] for p in result["proposals"]], ["name"])

    def test_overridden_number_or_set_clears_asterisk_without_copying_stale_marks(self):
        name = "Ramos, Dragon Engine"
        paper = {
            ("fdn", "678"): {"set": "fdn", "collector_number": "678", "name": name,
                             "finishes": ["nonfoil", "foil"], "illustration_id": "art-ramos"},
        }
        other_card = {"set": "fdn", "collector_number": "676", "name": "Mazemind Tome",
                      "canonical_name": "Mazemind Tome", "finishes": ["nonfoil"]}

        def make_initial(**marks):
            read = {"name": name, "name_exact": True, "sets": ["FON"], "numbers": ["676"],
                    "foil": False, "language": "en", **marks}
            return dict(read=read,
                        proposals=[scan._proposal(other_card, "Mazemind Tome", "number", read),
                                   scan._proposal(paper[("fdn", "678")], name, "name", read)],
                        front_illustration_id="art-ramos",
                        collector_visual={"confidence": "strong", "names": [name], "corners": self.corners,
                                          "front_illustration_id": "art-ramos"},
                        message="Check.")

        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "has_set", side_effect=lambda c: c == "fdn"), \
                patch.object(scan.cards, "printing", side_effect=lambda s, n: other_card if (s, n) == ("fdn", "676") else paper.get((s, n))):
            # Asterisk on misread FON 676 cleared by pixel_dot on FDN 678 without false foil_conflict.
            self.ocr.return_value = {"set": "fdn", "number": "678", "language": "en",
                                     "nonfoil": True, "pixel_dot": True, "finish_mark_near_number": True}
            cleared = capture.refine(b"photo", make_initial(foil=True, foil_asterisk=True))
            self.assertFalse(cleared["read"].get("foil_conflict"))
            self.assertFalse(cleared["read"]["foil"])
            self.assertTrue(cleared["read"].get("nonfoil"))

            # Genuine star (foil_asterisk=False) still preserves foil_conflict against pixel_dot.
            conflict = capture.refine(b"photo", make_initial(foil=True, foil_asterisk=False))
            self.assertTrue(conflict["read"].get("foil_conflict"))

            # Stale finish marks on misread FON 676 are not copied onto an unmarked FDN 678 panel.
            self.ocr.return_value = {"set": "fdn", "number": "678", "language": "en"}
            unmarked = capture.refine(b"photo", make_initial(nonfoil=True, finish_mark_near_number=True))
            self.assertFalse(unmarked["read"].get("nonfoil"))
            self.assertFalse(unmarked["read"].get("finish_mark_near_number"))
            self.assertFalse(unmarked["read"].get("foil_conflict"))

        # Unknown 1-char set corrected outside correction path also clears foil_asterisk cleanly.
        self.ocr.return_value = {"set": "dsc", "number": "253", "language": "en",
                                 "nonfoil": True, "pixel_dot": True, "finish_mark_near_number": True}
        initial = self.initial(["OSC"], ["253"])
        initial["read"].update(language="en", foil=True, foil_asterisk=True)
        with patch.object(scan.cards, "has_set", return_value=False):
            fixed = capture.refine(b"photo", initial)
        self.assertEqual(fixed["read"]["sets"], ["DSC"])
        self.assertFalse(fixed["read"].get("foil_conflict"))
        self.assertTrue(fixed["read"].get("nonfoil"))

    def test_merged_finish_marks_preserves_pixel_dot_and_clears_on_conflict(self):
        kept = scan.merged_finish_marks({"nonfoil": True, "pixel_dot": True}, {})
        self.assertTrue(kept["nonfoil"])
        self.assertTrue(kept["pixel_dot"])
        conflicted = scan.merged_finish_marks({"nonfoil": True, "pixel_dot": True}, {"foil": True})
        self.assertTrue(conflicted["foil_conflict"])
        self.assertFalse(conflicted["pixel_dot"])

    def test_refine_records_nonfoil_panel_without_name_exact_for_finish_only_and_visual(self):
        name = "Foundry Inspector"
        paper = {("cmm", "385"): {"set": "cmm", "collector_number": "385", "name": name,
                                  "finishes": ["nonfoil", "foil"]}}
        self.ocr.return_value = {"set": "cmm", "number": "385", "language": "en",
                                 "nonfoil": True, "pixel_dot": True, "finish_mark_near_number": True}
        # Mirrors C01: similar-title match (name_exact=False), finish_only=True.
        read = {"name": name, "name_exact": False, "sets": ["CMM"], "numbers": ["385"], "foil": False, "language": "en"}
        initial = {"read": read, "proposals": [scan._proposal(paper[("cmm", "385")], name, "name and number", read)],
                   "message": "Matched."}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)):
            refined = capture.refine(b"photo", initial)
        self.assertEqual(refined.get("nonfoil_panel"), (name, "cmm", "385", "en"))
        self.assertTrue(refined["read"].get("pixel_dot"))

        # Strong visual match with name_exact=False also records nonfoil_panel.
        vis_read = {"name": None, "name_exact": False, "sets": [], "numbers": [], "foil": False, "language": ""}
        vis_initial = {"read": vis_read, "proposals": [scan._proposal(paper[("cmm", "385")], name, "name", vis_read)],
                       "visual": {"confidence": "strong", "names": [name], "corners": self.corners},
                       "message": "Check."}
        with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)):
            vis_refined = capture.refine(b"photo", vis_initial)
        self.assertEqual(vis_refined.get("nonfoil_panel"), (name, "cmm", "385", "en"))
        self.assertTrue(vis_refined["read"].get("pixel_dot"))

    def test_review_partial_skips_second_pass_only_when_high_orientation_and_empty(self):
        vc = [[0.05, 0.05], [0.95, 0.05], [0.95, 0.95], [0.05, 0.95]]
        alt = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
        for orientation, ev_return, expect_retry in (
            (0.90, {}, False),
            (0.84, {}, True),
            (0.90, {"set": "dsc"}, True),
        ):
            with self.subTest(orientation=orientation, ev=ev_return):
                self.ocr.reset_mock()
                self.ocr.return_value = ev_return
                ans = self.initial(numbers=[])
                ans["visual"] = {"confidence": "strong", "names": [self.name], "corners": vc,
                                 "orientation": orientation}
                with patch.object(capture.scan_focus, "guide_corners", return_value=alt) as guide:
                    capture.refine(b"photo", ans)
                if expect_retry:
                    guide.assert_called_once_with(b"photo", allow_clipped=True)
                    self.assertEqual(self.ocr.call_count, 2)
                else:
                    guide.assert_not_called()
                    self.ocr.assert_called_once()

    def test_recheck_burst_finish_runs_on_early_exit_multi_set_frame_and_preserves_rival_safety(self):
        name = "Traxos, Scourge of Kroog"
        paper = {
            ("dom", "234"): {"set": "dom", "collector_number": "234", "name": name, "finishes": ["nonfoil", "foil"]},
            ("pdom", "234s"): {"set": "pdom", "collector_number": "234s", "name": name,
                               "finishes": ["foil"], "datestamped_prerelease": True},
        }
        vc = [[0.05, 0.05], [0.95, 0.05], [0.95, 0.95], [0.05, 0.95]]
        r_alt = {"name": name, "name_exact": True, "sets": ["DOM"], "numbers": ["234"], "foil": False,
                 "nonfoil": True, "pixel_dot": True, "finish_mark_near_number": True, "language": "en"}
        f_alt = (["Traxos"], {
            "read": r_alt,
            "proposals": [scan._proposal(paper[("dom", "234")], name, "name and number", r_alt),
                          scan._proposal(paper[("pdom", "234s")], name, "name and number", {**r_alt, "foil": True})],
            "nonfoil_panel": (name, "dom", "234", "en"),
            "stamp_check": "Check the artwork for a prerelease date stamp.",
            "stamp_source": ("dom", "234"),
            "message": "Check.",
        })

        def run_case(pri_sets):
            r_pri = {"name": name, "name_exact": True, "sets": pri_sets, "numbers": ["234"],
                     "foil": False, "language": "en"}
            f_pri = (["Traxos"], {
                "read": r_pri,
                "proposals": [scan._proposal(paper[("dom", "234")], name, "name", r_pri)],
                "visual": {"confidence": "strong", "names": [name], "corners": vc},
                "message": "Check.",
            })
            self.ocr.reset_mock()
            self.ocr.return_value = {"set": "dom", "number": "234", "language": "en",
                                     "nonfoil": True, "pixel_dot": True, "finish_mark_near_number": True}
            with patch.object(capture.scan_printing_review, "paper_for", return_value=paper), \
                    patch.object(scan.cards, "printing", side_effect=lambda *k: paper.get(k)), \
                    patch.object(scan.cards, "has_set", side_effect=lambda c: c in ("dom", "cmm")):
                chosen = scan_burst.choose(f_pri, f_alt)
                _, out = capture.recheck_burst_finish((b"p1", b"p2"), f_pri, f_alt, chosen, corners_for_photo=None)
                return capture.check_stamped_finish(out)

        # Mirrors C02: unknown noise token "IM" alongside "DOM" runs panel check, confirms nonfoil, clears pdom/234s.
        fixed = run_case(["DOM", "IM"])
        self.ocr.assert_called_once()
        self.assertTrue(fixed["read"].get("finish_confirmed"))
        self.assertTrue(fixed["read"].get("nonfoil"))
        self.assertNotIn("stamp_check", fixed)
        self.assertEqual([(p["set"], p["collector_number"]) for p in fixed["proposals"]], [("dom", "234")])

        # Known competing set code ("CMM") must NOT be silently dropped or auto-confirmed.
        rival = run_case(["DOM", "CMM"])
        self.assertFalse(rival["read"].get("finish_confirmed"))
        self.assertIn("stamp_check", rival)
