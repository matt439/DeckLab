"""Collector text retained in the other whole-card frame can expose a copy change."""

import threading
from unittest import mock

from decklab.lib import scan, scan_burst, scan_printing_footer, scan_trace
from decklab.lib.api import collection_scan
from decklab.tests import test_collection_edit as collection


class HandoffTests(collection.CollectionEditTestCase):
    title = "Llanowar Elves"

    def choose(self, lines, weak, reverse=False):
        exact = [self.title, "C 0227", "FDN • EN"]
        pair = ((exact, scan.propose(exact)), (lines, weak))
        return scan_burst.choose(*(reversed(pair) if reverse else pair))[1]

    def test_other_physical_number_withheld_by_normal_reader_blocks_an_edition(self):
        for tail, knows_name in ((["314/280 C"], False), (["314-280'"], True),
                                 (["314", "Wizards of the Coast"], True)):
            weak = scan.propose([self.title] if knows_name else [])
            for reverse in (False, True):
                with self.subTest(tail=tail, reverse=reverse):
                    answer = self.choose([self.title, *tail], weak, reverse)
                    self.assertTrue(answer["frame_conflict"])
                    self.assertEqual(answer.get("agreed_name"), self.title if knows_name else None)
                    self.assertTrue(all(p["how"] == "name" for p in answer["proposals"]))

    def test_years_rules_text_and_uncatalogued_numbers_do_not_dispute_a_printing(self):
        weak = scan.propose([self.title])
        for tail in (["314"], ["314/280 creatures"], ["2020", "Wizards of the Coast"],
                     ["999/999 C"], ["227/300 C"], ["314/280 C", "227/300 C"]):
            with self.subTest(tail=tail):
                result = self.choose([self.title, *tail], weak)
                self.assertNotIn("frame_conflict", result)
                self.assertEqual(result["proposals"][0]["how"], "name and number")

    def test_number_and_rarity_on_an_unidentified_copy_dispute_the_other_frame(self):
        for footer in (["C 0314"], ["0314 C"], ["C", "0314"]):
            weak = scan.propose(footer)
            for reverse in (False, True):
                with self.subTest(footer=footer, reverse=reverse):
                    result = self.choose(footer, weak, reverse)
                    self.assertTrue(result.get("frame_conflict"))
                    self.assertNotIn("agreed_name", result)
                    self.assertTrue(all(p["how"] == "name" for p in result["proposals"]))


class ConcurrentBurstTests(collection.CollectionEditTestCase):
    def test_parallel_burst_runs_both_frames_concurrently_and_merges_traces(self):
        barrier = threading.Barrier(2, timeout=3)

        def fake_ocr(path):
            barrier.wait()
            if path.read_bytes() == b"bad":
                raise scan.OcrUnavailable("timeout")
            return ["Llanowar Elves", "C 0227", "FDN • EN"]

        with mock.patch.object(collection_scan, "OCR", fake_ocr), \
                mock.patch.object(collection_scan, "_DEFAULT_OCR", fake_ocr), \
                mock.patch.object(scan_printing_footer, "evidence", return_value={}), \
                mock.patch.object(collection_scan.scan_printing_review, "available", return_value=False), \
                mock.patch.object(collection_scan.scan_visual, "identify", return_value=None):
            with scan_trace.capture() as trace:
                answer = collection_scan.recognize_capture((b"good-1", "jpg"), (b"good-2", "jpg"))
            self.assertEqual(answer["proposals"][0]["set"], "fdn")
            frames = [entry.get("frame") for entry in trace if entry["stage"] == "frame-result"]
            self.assertEqual(frames, ["primary", "alternate"])

            barrier.reset()
            with scan_trace.capture() as err_trace:
                fallback = collection_scan.recognize_capture((b"bad", "jpg"), (b"good-2", "jpg"))
            self.assertEqual(fallback["selected_frame"], "alternate")
            self.assertTrue(any(e["stage"] == "burst" and e["outcome"] == "primary-unavailable" for e in err_trace))
