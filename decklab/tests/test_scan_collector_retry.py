"""An unresolved burst may recover its edition without inventing another title or finish read."""
import unittest
from contextlib import nullcontext
from unittest.mock import patch

from decklab.lib import scan, scan_collector_retry as retry
from decklab.lib.api import collection_scan


class CollectorRetryTests(unittest.TestCase):
    name = "Solemn Simulacrum"
    corners = [[0, 0], [1, 0], [1, 1], [0, 1]]

    def setUp(self):
        self.paper = {key: dict(set=key[0], collector_number=key[1], name=self.name, finishes=["nonfoil", "foil"])
                      for key in (("dsc", "253"), ("c20", "253"), ("m21", "239"))}
        self.enterContext(patch.object(retry.scan_printing_review, "paper_for", return_value=self.paper))
        self.enterContext(patch.object(retry.scan_set_model, "catalogue", return_value={}))
        self.enterContext(patch.object(scan.cards, "printing", side_effect=lambda *key: self.paper.get(key)))
        self.enterContext(patch.object(collection_scan, "_unmarked_review", return_value={}))
        self.frames = self.enterContext(patch.object(collection_scan, "_read_frame"))
        self.crops = self.enterContext(patch.object(retry.scan_collector_images, "panels"))
        self.ocr = self.enterContext(patch.object(retry, "_observe", side_effect=lambda lines, _: scan.read_lines(lines)))

    def raw(self, lines=(), name=None, **flags):
        read = dict(scan.read_lines(lines), name=name or self.name, name_exact=True)
        proposals = [scan._proposal(p, read["name"], "name", read) for p in self.paper.values()]
        return list(lines), dict(proposals=proposals, read=read, collector_outline=self.corners,
                                 message="Choose the printing.", **flags)

    def run_burst(self, frames, crops, *, denoise=False):
        self.frames.side_effect = frames
        self.crops.side_effect = lambda *_, denoise: ((source, nullcontext(text)) for source, text in crops
                                                      if source != "denoised" or denoise)
        return collection_scan.recognize_capture((b"one", "jpg"), (b"two", "jpg"), denoise_collector=denoise)

    def test_distinguishing_raw_detail_corroborates_the_best_panel_without_another_pass(self):
        raw = self.raw(["DSC EN"])
        answer = self.run_burst([self.raw(), raw], [("primary", ["R 0253", "DSC ★ EN"])])
        choice, = answer["proposals"]
        self.assertEqual((choice["set"], choice["how"]), ("dsc", "name and number"))
        self.assertEqual(answer["read"]["numbers"], ["253"])
        self.assertFalse(answer["read"]["foil"])
        self.assertNotIn("finish_confirmed", answer["read"])
        self.assertEqual(self.ocr.call_count, 1)

    def test_two_independent_localized_reads_can_recover_both_missing_fields(self):
        panel = ["R 0253", "DSC • EN"]
        answer = self.run_burst([self.raw(), self.raw()], [("alternate", panel), ("primary", panel)])
        self.assertEqual(answer["read"]["sets"], ["DSC"])
        self.assertEqual(answer["read"]["numbers"], ["253"])
        self.assertEqual(answer["read"]["language"], "en")
        self.assertEqual(answer["proposals"][0]["language"], "en")
        self.assertNotIn("nonfoil", answer["read"])
        self.assertNotIn("finish_confirmed", answer["read"])
        self.assertEqual(self.ocr.call_count, 2)

    def test_denoised_crop_may_complete_compatible_literal_rows_but_cannot_confirm_a_finish(self):
        raw = self.raw(["DSC ★ EN"])
        crops = [("primary", []), ("alternate", []), ("denoised", ["R 0253", "DSC ★ EN"])]
        self.assertFalse(self.run_burst([raw, raw], crops)["read"]["numbers"])
        answer = self.run_burst([raw, raw], crops, denoise=True)
        self.assertEqual(answer["read"]["sets"], ["DSC"])
        self.assertEqual(answer["read"]["numbers"], ["253"])
        self.assertTrue(answer["read"]["foil"])  # tentative observation from an original
        self.assertNotIn("finish_confirmed", answer["read"])

    def test_a_shared_number_an_unreadable_peer_or_an_absent_printing_cannot_vouch_for_a_swap(self):
        panel = ["R 0253", "DSC EN"]
        for peer, text in (([], panel), (["R 0253"], panel), (["XYZ EN"], ["R 0999", "XYZ EN"])):
            with self.subTest(peer=peer):
                self.ocr.reset_mock()
                answer = self.run_burst([self.raw(), self.raw(peer)], [("primary", text), ("alternate", []),
                                                                       ("denoised", text)])
                self.assertFalse(any(p["how"] == "name and number" for p in answer["proposals"]))
                self.assertEqual(self.ocr.call_count, 2)

    def test_same_art_swap_between_genuine_panels_preserves_name_only(self):
        answer = self.run_burst([self.raw(), self.raw()], [("primary", ["R 0253", "DSC EN"]),
                                                           ("alternate", ["R 0253", "C20 EN"])])
        self.assertTrue(answer["frame_conflict"])
        self.assertTrue(answer["collector_conflict"])
        self.assertEqual(answer["agreed_name"], self.name)
        self.assertFalse(any(p["how"] == "name and number" for p in answer["proposals"]))

    def test_a_second_available_original_still_checks_a_plausible_first_panel(self):
        answer = self.run_burst([self.raw(), self.raw(["DSC EN"])],
                                [("primary", ["R 0253", "DSC EN"]), ("alternate", ["R 0253", "C20 EN"])])
        self.assertTrue(answer["collector_conflict"])
        self.assertEqual(self.ocr.call_count, 2)

    def test_a_rival_raw_fraction_can_veto_a_newly_read_edition(self):
        other = self.raw(["DSC EN"])
        other[0].append("239/274")
        answer = self.run_burst([self.raw(), other], [("primary", ["R 0253", "DSC EN"])])
        self.assertTrue(answer["collector_conflict"])

    def test_preexisting_name_or_collector_conflict_never_reads_a_derived_panel(self):
        for frames in ((self.raw(), self.raw(name="Sol Ring")),
                       (self.raw(collector_conflict=True), self.raw(collector_conflict=True))):
            with self.subTest(frames=frames):
                self.crops.reset_mock()
                answer = self.run_burst(frames, [])
                self.assertTrue(answer.get("frame_conflict") or answer.get("collector_conflict"))
                self.crops.assert_not_called()

    def test_shared_stamp_footer_preserves_its_manual_choice(self):
        self.paper["pdsc", "253s"] = dict(self.paper["dsc", "253"], set="pdsc", collector_number="253s")
        panel = ["R 0253", "DSC • EN"]
        answer = self.run_burst([self.raw(), self.raw()], [("primary", panel), ("alternate", panel)])
        self.assertEqual({p["set"] for p in answer["proposals"]}, {"dsc", "pdsc"})
        self.assertIn("stamp_check", answer)
        self.assertNotIn("finish_confirmed", answer["read"])

    def test_untitled_alternate_frame_can_corroborate_exact_title_burst_and_optional_conflict_disputes(self):
        untitled = ([], dict(self.raw()[1], read=dict(scan.read_lines([]), name=None, name_exact=False),
                             proposals=[]))
        panel = ["R 0253", "DSC • EN"]
        answer = self.run_burst([self.raw(), untitled], [("primary", panel), ("alternate", panel)])
        choice, = answer["proposals"]
        self.assertEqual((choice["set"], choice["collector_number"], choice["how"]), ("dsc", "253", "name and number"))
        with patch.object(retry.scan_collector_line, "_optional_lines", return_value=["R 0254", "DSC • EN"]):
            disputed = self.run_burst([self.raw(), self.raw()], [("primary", panel), ("alternate", panel)])
        self.assertTrue(disputed["collector_conflict"])
        self.assertFalse(any(p["how"] == "name and number" for p in disputed["proposals"]))
