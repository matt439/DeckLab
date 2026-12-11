"""Offline exact-printing comparisons retain rival editions and genuine exposure identity."""
import unittest
from unittest.mock import patch

from decklab.lib.scan_printing_verifier import verify


FIRST = "1" * 64
SECOND = "2" * 64
ORIGINAL = ("c19", "165")
LIST = ("plst", "C19-165")
BOOSTER = ("mb1", "32")
OTHER = ("fic", "302")


def view(code="c19", number="165", *, frame=FIRST, **observations):
    return {"frame_sha256": frame, "fields": {"code": {"value": code}, "number": {"value": number}},
            **observations}


def stamp(state="absent", frame=FIRST):
    supported, excluded = ("c19/165", "plst/C19-165") if state == "absent" else ("plst/C19-165", "c19/165")
    return {"field": "planeswalker_stamp", "state": state, "frame_sha256": frame,
            "supports": [supported], "excludes": [excluded]}


class TestPrintingVerifier(unittest.TestCase):
    def decide(self, *observations, paper=None, name="Farseek", **options):
        if paper is None:
            paper = {ORIGINAL: {"illustration_id": "old"}, OTHER: {"illustration_id": "new"}}
        return verify(name, observations, {}, paper=paper, **options)

    def test_unique_number_and_code_are_bound_to_one_exposure(self):
        result = self.decide(view(number="0165"), view())
        self.assertEqual("c19/165", result["reader_edition"])
        self.assertEqual("c19/165", result["edition"])
        self.assertEqual([FIRST], result["exposures"])
        for obs in [(view(number=""), view(code="", frame=SECOND)),
                    (view(), view(code="", number="", frame=SECOND)),
                    (view(number=""), view(code=""))]:
            with self.subTest(obs=obs):
                self.assertIsNone(self.decide(*obs)["edition"])

    def test_a_printed_label_or_orphaned_crop_cannot_propose(self):
        for name, frame, reason in ((None, FIRST, "no-accepted-name"),
                                    ("Farseek", "", "missing-source-exposure")):
            result = self.decide(view(frame=frame), name=name)
            self.assertIsNone(result["edition"])
            self.assertIn(reason, result["reasons"])

    def test_contradictions_survive_later_views_that_omit_a_disputed_field(self):
        for obs, reason in ((view(native={"sets": ["FIC"]}), "code-conflict"),
                            (view(native={"numbers": ["302"]}), "number-conflict"),
                            (view(native={"conflict": True}), "original-read-conflict")):
            with self.subTest(reason=reason):
                result = self.decide(obs, view(number="", frame=SECOND), baseline="c19/165")
                self.assertIsNone(result["edition"])
                self.assertIn(reason, result["reasons"])
        for frame in (FIRST, SECOND):
            handoff = self.decide(view(), view("fic", "302", frame=frame))
            self.assertIsNone(handoff["edition"])
            self.assertIn("code-conflict", handoff["reasons"])

    def test_farseek_false_intake_is_vetoed_even_without_an_alternative_edition(self):
        illustration = view("", "", strong_illustrations=["old"])
        numerator_lost = view("", "")
        numerator_lost["fields"]["number"]["text"] = "/302 U"
        for obs, reason in ((illustration, "artwork-conflict"), (numerator_lost, "denominator-only"),
                            (view(), "baseline-footer-conflict")):
            with self.subTest(reason=reason):
                result = self.decide(obs, baseline="fic/302")
                self.assertIsNone(result["edition"])
                self.assertIn(reason, result["reasons"])
        self.assertEqual("fic/302", self.decide(view("", ""), baseline="fic/302")["edition"])

    def test_a_second_view_places_a_bare_number_after_the_slash(self):
        full = view("fic", "302")
        full["fields"]["number"]["text"] = "302 U"
        for frame in (FIRST, SECOND):
            denominator = view("fic", "", frame=frame)
            denominator["fields"]["number"]["text"] = "/302 U"
            for baseline in (None, "fic/302"):
                result = self.decide(full, denominator, baseline=baseline)
                self.assertIsNone(result["edition"])
                self.assertIn("denominator-only", result["reasons"])
        full["fields"]["number"]["text"] = "302/302 U"
        self.assertEqual("fic/302", self.decide(full, denominator, baseline="fic/302")["edition"])

    def test_complete_catalogue_includes_list_mystery_booster_and_unknown_illustrations(self):
        paper = {ORIGINAL: {"illustration_id": "old"}, LIST: {"illustration_id": "old"},
                 BOOSTER: {}, OTHER: {"illustration_id": "new"}}
        # No printing has a reference image, and the Booster uses an unrelated number.
        result = self.decide(view(strong_illustrations=["old"]), paper=paper)
        self.assertEqual(["c19/165", "mb1/32", "plst/C19-165"], result["candidates"])
        self.assertIsNone(result["edition"])
        # A compared List sibling cannot speak for a Mystery Booster's similar stamp.
        marked = self.decide(view(stamp=stamp("present")), paper=paper)
        self.assertEqual(["mb1/32", "plst/C19-165"], marked["candidates"])
        self.assertIsNone(marked["edition"])

    @patch("decklab.lib.cards.has_set", return_value=False)
    def test_junk_code_cannot_veto_a_baseline_with_the_same_number_or_supply_a_new_edition(self, _):
        noise = view("sllde", "165", native={"sets": ["C19"], "numbers": ["165"]})
        retained = self.decide(noise, baseline="c19/165")
        self.assertEqual("c19/165", retained["edition"])
        self.assertIn("unrecognized-code-ignored", retained["reasons"])
        self.assertIsNone(retained["reader_edition"])
        self.assertIsNone(self.decide(noise)["edition"])
        handoff = self.decide(view(), view("sllde", "", frame=SECOND), baseline="c19/165")
        self.assertIsNone(handoff["edition"])
        for obs in (view("sllde", "302"), view("sllde", ""), view("fic", "165"),
                    view("sllde", "165", strong_illustrations=["new"])):
            with self.subTest(obs=obs):
                self.assertIsNone(self.decide(obs, baseline="c19/165")["edition"])
        # The set is known globally even if the true printing is missing from
        # this name's paper catalogue. The verifier must preserve this dispute.
        known = verify("Farseek", [view("xyz", "165")], {"xyz": {"footer": {"families": ["xyz"]}}},
                       paper={ORIGINAL: {}}, baseline="c19/165")
        self.assertIsNone(known["edition"])

    def test_printed_labels_and_a_different_cards_artwork_veto_baseline_and_reader(self):
        for obs, reason in ((view(visible_card=False), "unconfirmed-card"),
                            (view(artwork_name_conflict=True), "artwork-name-conflict")):
            for baseline in (None, "c19/165"):
                with self.subTest(reason=reason, baseline=baseline):
                    result = self.decide(obs, baseline=baseline)
                    self.assertEqual("c19/165", result["reader_edition"])
                    self.assertIsNone(result["edition"])
                    self.assertIn(reason, result["reasons"])

    def test_positive_unmatched_crown_can_veto_a_plain_only_catalogue(self):
        mark = dict(stamp("present"), kind="unmatched_planeswalker_stamp", supports=[])
        for baseline in (None, "c19/165"):
            result = self.decide(view(stamp=mark), baseline=baseline)
            self.assertEqual("c19/165", result["reader_edition"])
            self.assertIsNone(result["edition"])
            self.assertIn("unmatched-planeswalker-stamp", result["reasons"])
        for invalid in (dict(mark, state="absent"), dict(mark, frame_sha256=SECOND)):
            self.assertEqual("c19/165", self.decide(view(stamp=invalid))["edition"])

    def test_unreadable_missing_orthogonal_or_opposing_stamp_refs_keep_both_siblings(self):
        paper = {ORIGINAL: {}, LIST: {}}
        for observed in ({}, stamp("unreadable"), stamp(frame=SECOND), dict(stamp(), supports=[]),
                         dict(stamp(), field="other"), dict(stamp(), excludes=["c19/165"])):
            with self.subTest(observed=observed):
                result = self.decide(view(stamp=observed), paper=paper)
                self.assertEqual(["c19/165", "plst/C19-165"], result["candidates"])
                self.assertIsNone(result["edition"])
        for state, edition in (("present", "plst/C19-165"), ("absent", "c19/165")):
            result = self.decide(view(stamp=stamp(state)), paper=paper)
            self.assertEqual(edition, result["edition"])
            self.assertIsNone(result["reader_edition"])

    def test_missing_original_does_not_promote_a_copy_with_a_borrowed_footer(self):
        paper = {LIST: {}}
        result = self.decide(view(), paper=paper)
        self.assertEqual("plst/C19-165", result["reader_edition"])
        self.assertIsNone(result["edition"])
        self.assertIn("unverified-reprint", result["reasons"])
        result = self.decide(view(), paper=paper, baseline="c19/165")
        self.assertIsNone(result["edition"])
        self.assertIn("baseline-outside-catalogue", result["reasons"])
        prerelease = ("pc19", "165s")
        registry = {"pc19": {"set_type": "promo", "parent": "c19", "footer": {"families": ["C19"]}}}
        result = verify("Farseek", [view()], registry, paper={prerelease: {}})
        self.assertEqual("pc19/165s", result["reader_edition"])
        self.assertIsNone(result["edition"])

    def test_repeated_stamps_on_derived_crops_do_not_verify_the_other_exposure(self):
        paper = {ORIGINAL: {}, LIST: {}}
        seen = view(stamp=stamp())
        result = self.decide(seen, seen, view(frame=SECOND), paper=paper)
        self.assertIsNone(result["edition"])
        self.assertIn("incomplete-stamp-evidence", result["reasons"])
        other = view(frame=SECOND, stamp=stamp(frame=SECOND))
        self.assertEqual("c19/165", self.decide(seen, other, paper=paper)["edition"])
        switched = view(frame=SECOND, stamp=stamp("present", frame=SECOND))
        result = self.decide(seen, switched, paper=paper)
        self.assertIsNone(result["edition"])
        self.assertIn("stamp-conflict", result["reasons"])

    def test_art_cannot_promote_unknown_illustration_left_after_eliminating_others(self):
        registry = {"alt": {"footer": {"families": ["C19"]}}}
        alt = ("alt", "165")
        paper = {ORIGINAL: {}, alt: {"illustration_id": "other"}}
        first = view(strong_illustrations=["old"])
        result = verify("Farseek", [first], registry, paper=paper)
        self.assertIsNone(result["edition"])
        self.assertIn("unknown-illustration", result["reasons"])
        paper[ORIGINAL] = {"illustration_id": "old"}
        result = verify("Farseek", [first, view(frame=SECOND)], registry, paper=paper)
        self.assertIsNone(result["edition"])
        self.assertIn("incomplete-artwork-evidence", result["reasons"])
        self.assertEqual("c19/165", verify("Farseek", [first], registry, paper=paper)["edition"])
