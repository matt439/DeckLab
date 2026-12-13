"""Collector text retained in the other whole-card frame can expose a copy change."""

import threading
import time
from unittest import mock

from decklab.lib import access, feature_routes, scan, scan_burst, scan_capture_printing, scan_collector_line, scan_ctc
from decklab.lib import scan_focus, scan_image, scan_printing_footer, scan_printing_review, scan_tesseract_card
from decklab.lib import scan_trace, scan_visual, scan_vlm, scan_vlm_resolve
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


class BurstCornerHandoffTests(collection.CollectionEditTestCase):
    def test_burst_passes_both_frame_corners_to_vlm_and_strips_internal_fields(self):
        pri_corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
        alt_corners = ((0.12, 0.11), (0.88, 0.11), (0.88, 0.89), (0.12, 0.89))
        hit = {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227",
               "illustration_id": "art-fdn", "face": 0, "layout": "normal", "score": 0.91}
        visual_pri = {"confidence": "strong", "corners": pri_corners, "orientation": 0.94, "candidates": [hit]}
        visual_alt = {"confidence": "strong", "corners": alt_corners, "orientation": 0.92, "candidates": [hit]}
        seen = {}

        def fake_escalate(primary, alternate, answer, *, corners_fn=None):
            seen["burst_corners"] = answer.get("_burst_corners")
            return dict(answer, _internal_scratch=True)

        with mock.patch.object(collection_scan, "OCR", return_value=["Unreadable"]), \
                mock.patch.object(scan_focus, "rectified_title", return_value=[]), \
                mock.patch.object(scan_visual, "available", return_value=True), \
                mock.patch.object(scan_visual, "identify", side_effect=[visual_pri, visual_alt]), \
                mock.patch.object(scan_printing_footer, "evidence", return_value={}), \
                mock.patch.object(scan_printing_review, "available", return_value=False), \
                mock.patch.object(scan_printing_review, "confirm_partial", return_value=None), \
                mock.patch.object(scan_vlm, "enabled", return_value=True), \
                mock.patch.object(scan_vlm_resolve, "escalate", side_effect=fake_escalate):
            answer = collection_scan.recognize_capture((b"frame-1", "jpg"), (b"frame-2", "jpg"))

        self.assertEqual(seen["burst_corners"], (pri_corners, alt_corners))
        self.assertFalse(any(k.startswith("_") for k in answer))
        self.assertNotIn("orientation", answer.get("visual", {}))
        described = collection_scan.describe_capture(dict(answer, _burst_corners=(pri_corners, alt_corners)))
        self.assertFalse(any(k.startswith("_") for k in described))

    def test_finish_recheck_discovered_corners_are_forwarded_in_burst_corners(self):
        alt_corners = ((0.14, 0.1), (0.86, 0.1), (0.86, 0.9), (0.14, 0.9))
        lines = ["Llanowar Elves", "C 0227", "FDN EN"]
        first = (lines, scan.propose(lines))
        second = (["Llanowar Elves"], scan.propose(["Llanowar Elves"]))
        seen = {}

        def fake_recheck(photos, f1, f2, result, *, corners_for_photo):
            self.assertEqual(corners_for_photo(photos[1]), alt_corners)
            return result

        def fake_escalate(primary, alternate, answer, *, corners_fn=None):
            seen["burst_corners"] = answer.get("_burst_corners")
            return answer

        with mock.patch.object(collection_scan, "_read_frame", side_effect=[first, second]), \
                mock.patch.object(scan_capture_printing, "recheck_burst_finish", side_effect=fake_recheck), \
                mock.patch.object(collection_scan, "_corners_for_photo", return_value=alt_corners), \
                mock.patch.object(collection_scan.scan_collector_retry, "recover", side_effect=lambda *a, **k: a[3]), \
                mock.patch.object(collection_scan.scan_collector_transfer, "recover", side_effect=lambda *a, **k: a[2]), \
                mock.patch.object(scan_printing_review, "unmarked_choices", return_value=[]), \
                mock.patch.object(scan_vlm, "enabled", return_value=True), \
                mock.patch.object(scan_vlm_resolve, "escalate", side_effect=fake_escalate):
            answer = collection_scan.recognize_capture((b"p1", "jpg"), (b"p2", "jpg"))

        self.assertEqual(seen["burst_corners"], (None, alt_corners))
        self.assertNotIn("_burst_corners", answer)


class LinuxVisualFirstTests(collection.CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.photo = scan_image.png(["FDN EN"], scale=2)
        self.corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
        self.hit = {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227",
                    "illustration_id": "art-fdn", "face": 0, "layout": "normal", "score": 0.92}

    def test_linux_skips_whole_tesseract_when_visual_finds_strong_single_card(self):
        whole = mock.Mock(return_value=["Llanowar Elves", "C 0227", "FDN • EN"])
        strong = {"confidence": "strong", "corners": self.corners, "orientation": 0.95, "candidates": [self.hit]}
        with mock.patch.object(collection_scan, "OCR", scan.ocr), \
                mock.patch.object(scan, "platform_engines", return_value=("tesseract",)), \
                mock.patch.dict(scan.ENGINES, tesseract=whole), \
                mock.patch.object(scan_tesseract_card, "focused_lines", return_value=["Unreadable footer"]), \
                mock.patch.object(scan_focus, "rectified_title", return_value=["Llanowar Elves"]), \
                mock.patch.object(scan_visual, "available", return_value=True), \
                mock.patch.object(scan_visual, "identify", return_value=strong), \
                mock.patch.object(scan_printing_footer, "evidence", return_value={}), \
                mock.patch.object(scan_printing_review, "available", return_value=False):
            lines, answer = collection_scan._recognize(self.photo, "png")

        whole.assert_not_called()
        self.assertEqual(lines[0], "Llanowar Elves")
        self.assertEqual(answer["read"]["name"], "Llanowar Elves")
        self.assertEqual(answer["collector_visual"]["orientation"], 0.95)

    def test_linux_falls_back_to_whole_tesseract_when_visual_is_absent_or_review(self):
        review = {"confidence": "review", "corners": self.corners, "orientation": 0.88, "candidates": [self.hit]}
        for visual_result in (None, review):
            whole = mock.Mock(return_value=["Llanowar Elves", "C 0227", "FDN • EN"])
            with self.subTest(visual=bool(visual_result)), \
                    mock.patch.object(collection_scan, "OCR", scan.ocr), \
                    mock.patch.object(scan, "platform_engines", return_value=("tesseract",)), \
                    mock.patch.dict(scan.ENGINES, tesseract=whole), \
                    mock.patch.object(scan_tesseract_card, "focused_lines", return_value=None), \
                    mock.patch.object(scan_focus, "rectified_title", return_value=[]), \
                    mock.patch.object(scan_visual, "available", return_value=True), \
                    mock.patch.object(scan_visual, "identify", return_value=visual_result), \
                    mock.patch.object(scan_printing_footer, "evidence", return_value={}), \
                    mock.patch.object(scan_printing_review, "available", return_value=False):
                _, answer = collection_scan._recognize(self.photo, "png")
            whole.assert_called_once()
            self.assertEqual(answer["proposals"][0]["set"], "fdn")

    def test_windows_preserves_whole_ocr_before_visual(self):
        order = []

        def fake_windows(_path):
            order.append("whole")
            return ["Llanowar Elves", "C 0227", "FDN • EN"]

        def fake_visual(*_a, **_k):
            order.append("visual")

        with mock.patch.object(collection_scan, "OCR", scan.ocr), \
                mock.patch.object(scan, "platform_engines", return_value=("windows", "tesseract")), \
                mock.patch.dict(scan.ENGINES, windows=fake_windows), \
                mock.patch.object(scan_focus, "_write_strips", return_value=False), \
                mock.patch.object(scan_focus.scan_scene_text, "is_flat_label", return_value=False), \
                mock.patch.object(scan_focus, "rectified_title", return_value=[]), \
                mock.patch.object(scan_visual, "available", return_value=True), \
                mock.patch.object(scan_visual, "identify", side_effect=fake_visual), \
                mock.patch.object(scan_printing_footer, "evidence", return_value={}), \
                mock.patch.object(scan_printing_review, "available", return_value=False):
            _, answer = collection_scan._recognize(self.photo, "png")

        self.assertEqual(order, ["whole"])
        self.assertEqual(answer["proposals"][0]["set"], "fdn")


class ScanWarmApiTests(collection.CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self._reset_warm()
        self.addCleanup(self._reset_warm)

    @staticmethod
    def _reset_warm():
        with collection_scan._warm_lock:
            collection_scan._warm_inflight = False
            collection_scan._warm_last = None

    def test_route_is_registered_as_cards_audit_post(self):
        gets, posts = feature_routes.route_tables()
        self.assertNotIn(("collection", "scan-warm"), gets)
        self.assertEqual(posts[("collection", "scan-warm")],
                         (collection_scan.warm_scanner, collection_scan.MAX_WARM_BODY))
        self.assertEqual(feature_routes.ACCESS[("POST", "collection/scan-warm")], "cards-audit")

    def test_warm_enforces_space_auth_and_body_validation(self):
        with mock.patch.object(collection_scan, "_start_warm") as starter:
            with access.using(None), access.viewing(None), access.answering(False):
                self.assertApiError(403, collection_scan.warm_scanner, b'{"space":"home"}')
                self.assertApiError(403, self.call, collection_scan.warm_scanner, "nobody", space="home")
            with access.using(None), access.viewing("user1"), access.answering(False):
                self.assertApiError(403, self.call, collection_scan.warm_scanner, "matt", space="home")
            with self.as_("user2"):
                self.assertApiError(403, self.call, collection_scan.warm_scanner, "user2", space="home")
            with self.as_("user1"):
                self.assertApiError(403, self.call, collection_scan.warm_scanner, "user1", space="user2")
            with self.as_("matt"):
                self.assertApiError(403, self.call, collection_scan.warm_scanner, "matt", space="user2")
                self.assertApiError(400, self.call, collection_scan.warm_scanner, "matt", space="home", extra=1)
                self.assertApiError(400, self.call, collection_scan.warm_scanner, "matt", space="home", audit="yes")
            starter.assert_not_called()

            with self.as_("matt"):
                self.assertEqual(self.call(collection_scan.warm_scanner, "matt", space="home"),
                                 {"ok": True, "warming": True})
            with self.as_("user1"):
                self.assertEqual(self.call(collection_scan.warm_scanner, "user1", space="home"),
                                 {"ok": True, "warming": True})
            with self.as_("user2"):
                self.assertEqual(self.call(collection_scan.warm_scanner, "user2", space="user2", audit=True),
                                 {"ok": True, "warming": True})
            self.assertEqual(starter.call_count, 3)

    def test_warm_returns_immediately_and_deduplicates_within_cooldown(self):
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()
        calls = []

        def slow_warm():
            calls.append(1)
            started.set()
            release.wait(timeout=3)
            finished.set()

        with mock.patch.object(collection_scan, "_warm_scan_models", side_effect=slow_warm):
            t0 = time.monotonic()
            answer = self.call(collection_scan.warm_scanner, "matt", space="home")
            elapsed = time.monotonic() - t0
            self.assertEqual(answer, {"ok": True, "warming": True})
            self.assertLess(elapsed, 1.0)
            self.assertTrue(started.wait(timeout=2))

            # Second ping while warm is inflight (or inside cooldown) is deduplicated.
            self.assertEqual(self.call(collection_scan.warm_scanner, "matt", space="home"),
                             {"ok": True, "warming": True})
            release.set()
            self.assertTrue(finished.wait(timeout=2))
            for _ in range(100):
                with collection_scan._warm_lock:
                    if not collection_scan._warm_inflight:
                        break
                time.sleep(0.01)
            self.assertEqual(self.call(collection_scan.warm_scanner, "matt", space="home"),
                             {"ok": True, "warming": True})
            self.assertEqual(len(calls), 1)

            # After cooldown expires, a fresh warm-up starts cleanly.
            started.clear()
            finished.clear()
            with collection_scan._warm_lock:
                collection_scan._warm_last = time.monotonic() - collection_scan.WARM_COOLDOWN_S - 1.0
            self.assertEqual(self.call(collection_scan.warm_scanner, "matt", space="home"),
                             {"ok": True, "warming": True})
            self.assertTrue(finished.wait(timeout=2))
            self.assertEqual(len(calls), 2)

    def test_warm_models_degrades_safely_on_errors_and_missing_vlm_warm(self):
        with mock.patch.object(scan_visual, "warm", side_effect=RuntimeError("no gpu")), \
                mock.patch.object(scan_collector_line, "warm", side_effect=OSError("bad onnx")), \
                mock.patch.object(scan_ctc, "warm", side_effect=OSError("bad set list")), \
                mock.patch.object(scan_vlm, "enabled", return_value=True):
            # Must never raise when individual models fail or scan_vlm.warm is absent.
            collection_scan._warm_scan_models()

        warm_fn = mock.Mock(return_value=True)
        with mock.patch.object(scan_visual, "warm", return_value=True) as vis, \
                mock.patch.object(scan_collector_line, "warm", return_value=True) as col, \
                mock.patch.object(scan_ctc, "warm", return_value=True) as ctc, \
                mock.patch.object(scan_vlm, "enabled", return_value=True), \
                mock.patch.object(scan_vlm, "warm", warm_fn, create=True):
            collection_scan._warm_scan_models()
        vis.assert_called_once()
        col.assert_called_once()
        ctc.assert_called_once()
        warm_fn.assert_called_once()
