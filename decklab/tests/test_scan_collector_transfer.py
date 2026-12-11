"""Collector-line recovery follows each physical exposure through the normal scanner."""
import unittest
from unittest.mock import patch

from decklab.lib import scan, scan_burst, scan_collector_transfer as transfer
from decklab.lib.api import collection_scan


class CollectorTransferTests(unittest.TestCase):
    def setUp(self):
        self.name = "Solemn Simulacrum"
        self.paper = {key: dict(name=self.name, set=key[0], collector_number=key[1],
                                illustration_id=art, finishes=["nonfoil", "foil"])
                      for key, art in ((("dsc", "253"), "a"), (("c20", "253"), "b"))}
        self.visual = dict(confidence="strong", names=[self.name], corners=[[0, 0], [1, 0], [1, 1], [0, 1]],
                           front_illustration_id="a", top_illustration_id="a", top_name=self.name)
        self.enterContext(patch.object(transfer.scan_printing_review, "paper_for", return_value=self.paper))
        self.registry = {code: {"footer": {"families": [code]}} for code in ("dsc", "c20", "plst")}
        self.enterContext(patch.object(transfer.scan_set_model, "catalogue", return_value=self.registry))
        self.enterContext(patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)))
        self.reader = self.enterContext(patch("decklab.lib.scan_collector_line.read",
                                              return_value={"set": "dsc", "number": "253", "language": "en"}))

    def frame(self, *, sets=(), numbers=(), visual=None, **flags):
        read = dict(name=self.name, name_exact=True, sets=list(sets), numbers=list(numbers),
                    foil=False, language="", **flags)
        proposals = [scan._proposal(p, self.name, "name", read) for p in self.paper.values()]
        return [self.name], dict(read=read, proposals=proposals, message="Check the printing.",
                                 collector_visual=self.visual if visual is None else visual)

    def recover(self, frame):
        return transfer.recover([b"card"], [frame], frame, lambda _: None)

    def test_normal_single_image_recovers_edition_without_claiming_finish(self):
        frame = self.frame(numbers=["253"], nonfoil=True, finish_confirmed=True, finish_mark_near_number=True)
        with patch.object(collection_scan, "_recognize", return_value=frame), \
                patch.object(transfer.scan_capture_printing, "refine", side_effect=lambda _, a: a), \
                patch.object(collection_scan, "_unmarked_review", return_value={}):
            result = collection_scan.recognize_capture((b"card", "jpg"))
        self.assertEqual(scan_burst._editions(result), {("dsc", "253")})
        self.assertEqual(result["read"]["sets"], ["DSC"])
        self.assertEqual(result["read"]["language"], "en")
        self.assertFalse(result["read"].get("finish_confirmed"))
        self.assertNotIn("collector_visual", result)
        self.assertEqual(self.reader.call_args.args, (b"card", self.visual["corners"], self.paper, self.registry))
        self.assertTrue(callable(self.reader.call_args.kwargs["on_unresolved"]))

    def test_reference_from_a_verified_fraction_keeps_only_the_number_in_burst_evidence(self):
        frame = self.frame(numbers=["253"])
        def read(photo, corners, paper, registry, *, on_unresolved):
            return on_unresolved([["253/287 U", "D5C • EN"]], paper, registry)
        self.reader.side_effect = read
        with patch.object(transfer.scan_collector_fraction, "resolve", return_value={
                "set": "dsc", "number": "253", "language": "en", "set_inferred_from_fraction": True}):
            _, result = self.recover(frame)
        self.assertEqual(result["proposals"][0]["how"], scan.REFERENCE_MATCH)
        self.assertEqual(result["read"]["sets"], [])
        self.assertEqual(result["read"]["numbers"], ["253"])
        self.assertFalse(result["read"]["set_near_number"])
        self.assertTrue(result["read"]["set_inferred_from_fraction"])

    def test_fraction_requires_identical_unknown_word_in_original_and_localized_reads(self):
        self.paper["m21", "215"] = dict(self.paper["dsc", "253"], set="m21", collector_number="215")
        self.registry["m21"] = {"footer": {"families": ["m21"], "status": "own"}}
        self.enterContext(patch.object(scan.cards, "has_set", return_value=False))
        self.enterContext(patch.object(transfer.scan_collector_fraction, "cached_sizes", return_value={"m21": 274}))
        def localized(photo, corners, paper, registry, *, on_unresolved=None):
            return on_unresolved([["215/274 U", "H21 • EN"]], paper, registry) if on_unresolved else {}
        self.reader.side_effect = localized
        for word, number, language, disputed in (("H21", "215", "en", False), ("N21", "215", "en", False),
                                                 ("C20", "215", "en", False), ("H21", "216", "en", False),
                                                 ("H21", "215", "fr", False), ("H21", "215", "en", True)):
            with self.subTest(word=word, number=number, language=language, disputed=disputed):
                frame = self.frame(sets=[word], numbers=[number], language_conflict=disputed)
                frame[1]["read"]["language"] = language
                result = self.recover(frame)
                if (word, number, language, disputed) == ("H21", "215", "en", False):
                    self.assertEqual(scan_burst._editions(result[1]), {("m21", "215")})
                    self.assertEqual(result[1]["read"]["damaged_set_word"], "h21")
                    self.assertEqual(result[1]["read"]["sets"], [])
                    self.assertEqual(result[1]["proposals"][0]["how"], scan.REFERENCE_MATCH)
                elif language == "fr":
                    self.assertTrue(result[1]["read"]["language_conflict"])
                    self.assertEqual(result[1]["read"]["language"], "")
                    self.assertFalse(scan_burst._editions(result[1]))
                else:
                    self.assertIs(result, frame)

    def test_conflicting_original_fields_or_unseen_art_cannot_add_an_edition(self):
        for frame in (self.frame(sets=["C20"]), self.frame(numbers=["253", "73"]), self.frame(visual={}),
                      self.frame(visual=dict(self.visual, front_illustration_id="other")),
                      (["/253"], self.frame()[1])):
            with self.subTest(frame=frame):
                self.assertIs(self.recover(frame), frame)
        self.reader.return_value = {"conflict": True}
        frame = self.frame()
        self.assertIs(self.recover(frame), frame)

    def test_known_stamped_reprint_remains_an_explicit_choice_with_no_cached_reference(self):
        self.paper["plst", "DSC-253"] = dict(self.paper["dsc", "253"], set="plst", collector_number="DSC-253")
        _, answer = self.recover(self.frame())
        self.assertEqual(scan_burst._editions(answer), {("dsc", "253"), ("plst", "DSC-253")})
        self.assertIn("stamp_check", answer)
        del self.paper["dsc", "253"]
        original = self.frame()
        self.assertIs(self.recover(original), original)

    def test_localized_conflict_vetoes_an_earlier_number_only_intake_match(self):
        frame = self.frame(numbers=["253"])
        frame[1]["proposals"][0]["how"] = "name and number"
        for fields in ({"conflict": True}, {"set": "dsc", "number": "251", "language": "en"}):
            with self.subTest(fields=fields):
                self.reader.return_value = fields
                _, result = self.recover(frame)
                self.assertTrue(result["collector_conflict"])
                self.assertFalse(scan_burst._editions(result))
                self.assertEqual(result["read"]["numbers"], [])
                self.assertEqual(result["read"]["name"], self.name)

    def test_language_dispute_survives_a_burst_with_no_recovered_printing(self):
        first, second = self.frame(), self.frame()
        first[1]["read"]["language"] = "fr"
        original = scan_burst.choose(first, second)
        _, answer = transfer.recover((b"one", b"two"), (first, second), original, lambda _: None)
        self.assertTrue(answer["read"]["language_conflict"])
        self.assertEqual(answer["read"]["language"], "")
        self.assertFalse(scan_burst._editions(answer))

    def test_two_localized_reads_keep_the_same_stamped_family_for_review(self):
        self.paper["plst", "DSC-253"] = dict(self.paper["dsc", "253"], set="plst", collector_number="DSC-253")
        frames = self.frame(), self.frame()
        original = scan_burst.choose(*frames)
        _, answer = transfer.recover((b"one", b"two"), frames, original, lambda _: None)
        self.assertEqual(answer["read"]["sets"], ["DSC"])
        self.assertEqual(scan_burst._editions(answer), {("dsc", "253"), ("plst", "DSC-253")})
        self.assertIn("stamp_check", answer)

    def test_different_localized_editions_do_not_restore_a_number_only_count_from_either_frame(self):
        primary = self.frame(numbers=["253"])
        primary[1]["proposals"][0]["how"] = "name and number"
        alternate = self.frame(visual=dict(self.visual, front_illustration_id="b"))
        fields = ({"set": "dsc", "number": "253"}, {"set": "c20", "number": "253"})
        for frames, observed in (((primary, alternate), fields), ((alternate, primary), fields[::-1])):
            with self.subTest(primary=frames[0] is primary):
                original = scan_burst.choose(*frames)
                self.assertEqual(scan_burst._editions(original[1]), {("dsc", "253")})
                self.reader.side_effect = observed
                _, answer = transfer.recover((b"one", b"two"), frames, original, lambda _: None)
                self.assertFalse(scan_burst._editions(answer))
                self.assertTrue(answer["collector_conflict"])

    def test_already_identified_edition_skips_reread(self):
        frame = self.frame(sets=["DSC"], numbers=["253"])
        frame[1]["proposals"][0]["how"] = "name and number"
        self.assertIs(self.recover(frame), frame)
        self.reader.assert_not_called()

    def test_missing_footer_mapping_for_a_sibling_keeps_printing_open(self):
        del self.registry["c20"]
        frame = self.frame()
        self.assertIs(self.recover(frame), frame)
        self.reader.assert_not_called()

    def test_missing_true_printing_never_turns_a_different_front_into_the_only_match(self):
        self.registry.update(m15={"footer": {"families": ["m15"]}}, ps14={"footer": {"families": ["m15"]}})
        ordinary = dict(self.paper["dsc", "253"], set="m15", collector_number="1", illustration_id="ordinary")
        promo = dict(ordinary, set="ps14", illustration_id="promo")
        self.reader.return_value = {"set": "m15", "number": "1", "language": "en"}
        for remaining, pictured in ((promo, "ordinary"), (ordinary, "promo"), (ordinary, None)):
            self.paper.clear()
            self.paper[remaining["set"], "1"] = remaining
            visual = dict(self.visual, confidence="review", front_illustration_id=None, top_illustration_id=pictured)
            frame = self.frame(visual=visual)
            self.assertIs(self.recover(frame), frame)
        self.paper["m15", "1"] = dict(ordinary, illustration_id=None)
        frame = self.frame(visual=dict(self.visual, front_illustration_id="ordinary"))
        self.assertIs(self.recover(frame), frame)

    def test_native_match_to_other_catalogue_set_needs_its_visible_source_row(self):
        self.registry["ps14"] = {"footer": {"families": ["m15", "prm"]}}
        self.registry["m15"] = {"footer": {"families": ["m15"]}}
        self.paper.clear()
        self.paper["ps14", "1"] = dict(name=self.name, set="ps14", collector_number="1", finishes=["foil"])
        for printed, expected in (("M15", set()), ("PRM", {("ps14", "1")})):
            frame = self.frame(sets=[printed], numbers=["1"])
            frame[1]["proposals"][0]["how"] = "name and number"
            with self.subTest(printed=printed), patch.object(collection_scan, "_read_frame", return_value=frame), \
                    patch.object(collection_scan, "_unmarked_review", return_value={}):
                result = collection_scan.recognize_capture((b"card", "jpg"))
                self.assertEqual(scan_burst._editions(result), expected)
                self.assertEqual(result["read"]["name"], self.name)

    def test_native_pair_on_provisional_art_obeys_partial_rival_in_localized_view(self):
        self.registry["c17"] = {"footer": {"families": ["c17"]}}
        self.paper["c17", "227"] = dict(self.paper["dsc", "253"], set="c17", collector_number="227")
        lines = ["R 0227", "C17 • EN"]
        _, answer = self.frame(visual=dict(self.visual, confidence="review"))
        answer["read"] = dict(scan.read_lines(lines), name=None, name_exact=False)
        for strip in (["C20 • EN"], ["/227 C"], []):
            with self.subTest(strip=strip):
                def localized(photo, corners, paper, registry, *, native):
                    self.assertEqual(native, {"set": "c17", "number": "227", "language": "en"})
                    return transfer.scan_collector_line_match.parse_views([strip], paper, registry, native=native)

                self.reader.side_effect = localized
                original = lines, answer
                result = self.recover(original)
                if strip:
                    self.assertIs(result, original)
                else:
                    self.assertEqual(scan_burst._editions(result[1]), {("c17", "227")})
                    self.assertFalse(result[1]["read"]["name_exact"])

    def test_single_photo_can_identify_a_printing_under_disagreeing_finish_marks(self):
        lines = ["R 0253", "DSC ★ EN", "DSC • EN"]
        _, answer = self.frame(visual=dict(self.visual, confidence="review", front_illustration_id=None))
        raw = dict(scan.read_lines(lines), name=None, name_exact=False)
        self.assertTrue(raw["foil_conflict"])
        self.reader.side_effect = lambda photo, corners, paper, registry, *, native: (
            transfer.scan_collector_line_match.parse_views([["DSC EN"]], paper, registry, native=native))
        self.enterContext(patch.object(transfer.scan_capture_printing, "refine", side_effect=lambda _, a: a))
        self.enterContext(patch.object(collection_scan, "_unmarked_review", return_value={}))
        for earlier_conflict in (True, False):
            frame = lines, dict(answer, read=dict(raw, foil_conflict=earlier_conflict))
            with self.subTest(earlier_conflict=earlier_conflict), \
                    patch.object(collection_scan, "_recognize", return_value=frame):
                result = collection_scan.recognize_capture((b"photo", "jpg"))
                self.assertEqual(scan_burst._editions(result), {("dsc", "253")})
                self.assertEqual(result["proposals"][0]["how"], "art and number")
                self.assertTrue(result["read"]["foil_conflict"])
                self.assertFalse(result["read"].get("finish_confirmed"))
                self.assertFalse(result["read"]["foil"] or result["read"].get("nonfoil"))

    def test_burst_needs_both_distinct_exposures_to_identify_same_edition(self):
        review = dict(self.visual, confidence="review", front_illustration_id=None)
        first, second = self.frame(visual=review, foil_conflict=True), self.frame(visual=review)
        for _, answer in (first, second):
            answer["read"].update(name=None, name_exact=False)
        original = first[0], dict(first[1], selected_frame="primary")
        good = {"set": "dsc", "number": "253"}
        for other in ({}, {"set": "c20", "number": "253"}, good):
            self.reader.side_effect = [good, other]
            second[1]["collector_visual"] = dict(review, top_illustration_id="b" if other.get("set") == "c20" else "a")
            result = transfer.recover((b"first", b"second"), (first, second), original, lambda _: None)
            if other == good:
                self.assertEqual(scan_burst._editions(result[1]), {("dsc", "253")})
                self.assertFalse(result[1]["read"].get("finish_confirmed"))
                self.assertTrue(result[1]["read"]["foil_conflict"])
            else:
                self.assertIs(result, original)
