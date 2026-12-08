"""Captured bytes reach the same recognition code as the web scanner without opening a collection."""

import json
from contextlib import redirect_stdout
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
        self.assertNotIn("owned", first)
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

    def test_timeline_survives_when_neither_camera_nor_ocr_received_an_image(self):
        self.recording["events"] = [{"ms": 420, "message": "No fresh frame"}]
        self.recording["captures"].append({"error": {"stage": "encode"}})
        with mock.patch.object(cs, "recognize_capture", side_effect=AssertionError("no frame")):
            report = scan_replay.replay(self.recording)
        self.assertIsNone(report["replay"])
        self.assertEqual(report["events"], self.recording["events"])
        self.assertEqual(report["recorded"]["error"]["stage"], "encode")

    def test_rejects_unknown_versions_and_invalid_photos(self):
        self.path.write_text(json.dumps(self.recording | {"version": 2}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "version 1"):
            scan_replay.load_recording(self.path)
        self.recording["captures"].append({"photo": "not base64"})
        with self.assertRaises(cs.ApiError):
            scan_replay.replay(self.recording)
