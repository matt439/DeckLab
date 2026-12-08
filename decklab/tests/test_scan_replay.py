"""Captured bytes reach the same recognition code as the web scanner without opening a collection."""

import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import mock

from decklab.lib import scan, scan_replay
from decklab.lib.api import collection_scan as cs
from decklab.tests import test_collection_edit as tce
from decklab.tests import test_collection_scan_api as frames


class ScanReplayTests(tce.CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.box.root / "recording.json"
        self.recording = {"format": "decklab-scan-debug", "version": 1, "events": [], "samples": [], "captures": []}
        self.enterContext(mock.patch.object(cs, "OCR", return_value=frames.ELVES))
        self.enterContext(mock.patch.object(cs.scan_visual, "identify", return_value=None))
        self.enterContext(mock.patch.object(cs, "_owned_counts", side_effect=AssertionError("inventory read")))
        self.enterContext(mock.patch.object(scan, "engine_status", return_value={"engine": "test"}))

    def test_replays_the_original_burst_and_shows_the_phone_error_beside_it(self):
        capture = {"source": "Live card 1", "photo": frames.PHOTO, "alternate_photo": frames.ALTERNATE,
                   "error": {"stage": "response", "message": "test failure"}}
        self.recording["captures"].append(capture)
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        web = self.call(cs.scan_photo, audit=True, photo=frames.PHOTO, alternate_photo=frames.ALTERNATE)
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(scan_replay.main([str(self.path)]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["input"]["kind"], "submitted capture")
        self.assertEqual(result["recorded"]["error"], capture["error"])
        self.assertEqual(result["replay"]["selected_frame"], web["selected_frame"])
        self.assertEqual(result["replay"]["lines"], web["lines"])
        self.assertEqual(result["replay"]["read"], web["read"])
        first, = result["replay"]["proposals"]
        self.assertEqual(first["collector_number"], web["proposals"][0]["collector_number"])
        self.assertEqual(first["finishes"], web["proposals"][0]["finishes"])
        self.assertNotIn("owned", first)
        self.assertNotIn("img_small", first)
        self.assertNotIn(frames.PHOTO, output.getvalue())
        self.assertEqual(self.writes, [])

    def test_preview_only_recording_uses_last_sample_and_allows_selecting_an_earlier_one(self):
        self.recording["samples"] = [{"ms": 10, "photo": frames.PHOTO}, {"ms": 30, "photo": frames.ALTERNATE}]
        latest = scan_replay.replay(self.recording)
        self.assertEqual(latest["input"], {"kind": "lower-resolution camera guide sample", "sample": 2, "ms": 30})
        self.assertEqual(latest["replay"]["read"]["name"], "Llanowar Elves")
        self.recording["samples"].append({"ms": 40, "background": True, "photo": frames.PHOTO})
        self.assertEqual(scan_replay.replay(self.recording)["input"]["sample"], 2)
        for item in self.recording["samples"]:
            item["background"] = True
        self.assertEqual(scan_replay.replay(self.recording)["input"]["sample"], 3)
        self.recording["captures"].append({"source": "Live card 1", "photo": frames.ALTERNATE})
        self.assertEqual(scan_replay.replay(self.recording, 1)["input"]["ms"], 10)
        with self.assertRaisesRegex(ValueError, "outside the recorded range"):
            scan_replay.replay(self.recording, 0)

    def test_manual_replay_uses_a_photo_showing_the_card_even_after_it_was_removed(self):
        outlined = {"corners": [[2, 2], [10, 2], [10, 14], [2, 14]]}
        self.recording["samples"] = [{"ms": 1, "background": False, "photo": frames.PHOTO, "outline_input": outlined},
                                     {"ms": 2, "background": False, "photo": frames.ALTERNATE},
                                     {"ms": 3, "background": False, "outline_input": outlined}]
        self.assertEqual(scan_replay.replay(self.recording)["input"]["sample"], 1)
        self.assertEqual(scan_replay.replay(self.recording, 2)["input"]["sample"], 2)
        with self.assertRaisesRegex(ValueError, "Sample 3 has no guide photo"):
            scan_replay.replay(self.recording, 3)
        self.recording["samples"] = self.recording["samples"][2:]
        self.assertIsNone(scan_replay.replay(self.recording)["input"])

    def test_truncated_card_index_reports_how_to_restore_recognition(self):
        self.recording["captures"] = [{"photo": frames.PHOTO}]
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        with mock.patch.object(scan_replay.cards, "info", side_effect=EOFError), redirect_stderr(StringIO()) as err:
            self.assertEqual(scan_replay.main([str(self.path)]), 1)
        self.assertIn("python -m decklab.lib.cards update", err.getvalue())

    def test_replays_every_submitted_card_in_order_and_can_select_one(self):
        self.recording.update(version=2, captures=[
            {"source": "Live card 1", "error": {"stage": "encode"}},
            {"source": "Live card 2", "photo": frames.PHOTO, "alternate_photo": frames.ALTERNATE},
            {"source": "Live card 3", "images_omitted": True, "outcome": {"status": "review"}},
            {"source": "Invalid upload", "photo": "not base64"},
            {"source": "Live card 4", "photo": frames.ALTERNATE},
        ], samples=[{"ms": 700, "photo": frames.PHOTO}])
        self.path.write_text(json.dumps(self.recording), encoding="utf-8")
        with mock.patch.object(cs, "recognize_capture", wraps=cs.recognize_capture) as recognize:
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(scan_replay.main([str(self.path)]), 0)
            batch = json.loads(output.getvalue())["captures"]
            self.assertEqual([item["recorded"]["source"] for item in batch],
                             [item["source"] for item in self.recording["captures"]])
            self.assertIsNone(batch[0]["input"])
            self.assertEqual(batch[0]["recorded"]["error"], {"stage": "encode"})
            self.assertEqual(batch[1]["replay"]["read"]["name"], "Llanowar Elves")
            self.assertIsNone(batch[2]["replay"])
            self.assertIn("image limit", batch[2]["message"])
            self.assertEqual(batch[2]["recorded"]["outcome"], {"status": "review"})
            self.assertIn("base64", batch[3]["message"])
            self.assertEqual(batch[4]["replay"]["read"]["name"], "Llanowar Elves")
            self.assertEqual(recognize.call_count, 2)
            self.assertEqual(recognize.call_args_list[0].args[:2], (cs._photo(frames.PHOTO), cs._photo(frames.ALTERNATE)))
            self.assertEqual(recognize.call_args_list[1].args[:2], (cs._photo(frames.ALTERNATE), None))
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(scan_replay.main([str(self.path), "--capture", "3"]), 0)
            self.assertIn("image limit", json.loads(output.getvalue())["message"])
            self.assertEqual(recognize.call_count, 2)
            with redirect_stderr(StringIO()) as err:
                self.assertEqual(scan_replay.main([str(self.path), "--capture", "6"]), 1)
            self.assertIn("5 captures", err.getvalue())
            self.assertEqual(scan_replay.replay(self.recording, sample=1)["recorded"], {})

    def test_timeline_survives_when_neither_camera_nor_ocr_received_an_image(self):
        self.recording["events"] = [{"ms": 420, "message": "No fresh frame"}]
        self.recording["captures"].append({"error": {"stage": "encode"}})
        with mock.patch.object(cs, "recognize_capture", side_effect=AssertionError("no frame")):
            report = scan_replay.replay(self.recording)
        self.assertIsNone(report["replay"])
        self.assertEqual(report["events"], self.recording["events"])
        self.assertEqual(report["recorded"]["error"]["stage"], "encode")

    def test_stack_recording_does_not_attribute_a_later_guide_photo_to_its_only_capture(self):
        self.recording.update(version=2, events=[{"ms": 2100, "type": "camera-geometry"}],
                              captures=[{"source": "Live card 1", "error": {"stage": "encode"}}],
                              samples=[{"ms": 3000, "photo": frames.PHOTO}])
        with mock.patch.object(cs, "recognize_capture", wraps=cs.recognize_capture) as recognize:
            result = scan_replay.replay(self.recording)
            self.assertIsNone(result["replay"])
            self.assertEqual(result["recorded"]["source"], "Live card 1")
            self.assertEqual(result["events"], self.recording["events"])
            recognize.assert_not_called()
            sample = scan_replay.replay(self.recording, sample=1)
            self.assertEqual(sample["recorded"], {})
            self.assertEqual(sample["replay"]["read"]["name"], "Llanowar Elves")

    def test_rejects_unknown_versions_and_invalid_photos(self):
        self.path.write_text(json.dumps(self.recording | {"version": 3}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "version 1"):
            scan_replay.load_recording(self.path)
        self.recording["captures"].append({"photo": "not base64"})
        with self.assertRaises(cs.ApiError):
            scan_replay.replay(self.recording)
