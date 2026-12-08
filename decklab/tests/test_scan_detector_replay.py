"""Run the local detector replay against the motion rows the camera records."""
import base64
import json
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from decklab.tests import test_scan_debug_capture_ui as debug_ui


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "replay_scan_detector.cjs"
NODE = shutil.which("node")
MAT = base64.b64encode(bytes([205]) * 2240).decode("ascii")
CARD = base64.b64encode(bytes([35, 105]) * 1120).decode("ascii")


def frame(ms, image, state):
    return {"ms": ms, "action": "frame", "luma": image, "state": state}


@unittest.skipUnless(NODE, "Node.js is not installed")
class ScanDetectorReplayTests(unittest.TestCase):
    def run_replay(self, recording):
        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder) / "recording.json"
            filename.write_text(json.dumps(recording), encoding="utf-8")
            return subprocess.run([NODE, SCRIPT, filename], text=True, encoding="utf-8", capture_output=True,
                                  timeout=10, check=False)

    def replay(self, motion):
        return self.run_replay({"format": "decklab-scan-debug", "version": 1, "motion": motion})

    def test_replay_the_live_camera_controls_download(self):
        ui = debug_ui.scan_ui
        scenario = ui.FIXTURE + debug_ui.live_ui.CAMERA + debug_ui.RECORDING + r"""
          const ctx = open();
          apiWrite = async () => ELVES;
          await start(ctx);
          beginRecording(ctx);
          await frames(mat, 2); await frames(card, 6);
          clickText(ctx.live.element, 'Stop camera'); await flush();
          console.log(JSON.stringify(download(ctx)));
        """
        capture = subprocess.run([NODE, ui.RUNNER], input=json.dumps([str(ui.WEB), scenario, True]),
                                 text=True, encoding="utf-8", capture_output=True, timeout=15, check=False)
        self.assertEqual(capture.returncode, 0, capture.stderr)
        recording = json.loads(capture.stdout.splitlines()[0])
        self.assertEqual(len(recording["captures"]), 1)
        frame_count = sum(row["action"] == "frame" for row in recording["motion"])
        self.assertGreaterEqual(frame_count, 3)
        result = self.run_replay(recording)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"{frame_count}/{frame_count} recorded states matched", result.stdout)
        self.assertIn("Auto-captures: 1", result.stdout)

    def test_capture_then_latch_and_clear_reports_state_disagreement(self):
        result = self.replay([
            {"ms": 0, "action": "reset", "luma": MAT}, frame(5, MAT, "waiting"),
            frame(90, CARD, "steady"), frame(180, CARD, "steady"), frame(270, CARD, "steady"),
            frame(360, CARD, "clear"), frame(450, MAT, "clear"), frame(540, MAT, "waiting"),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("6/7 recorded states matched", result.stdout)
        self.assertIn("270.0 ms: recorded steady, replayed capture", result.stdout)
        self.assertIn("Auto-captures: 1", result.stdout)
        self.assertIn("Card removed: 1", result.stdout)

    def test_replay_outline_uses_lossless_detector_input_when_manual_capture_is_idle(self):
        width, height = 100, 140
        frame = bytes(24 if 18 <= x < 82 and 25 <= y < 115 else 200
                      for y in range(height) for x in range(width))
        observed = {"width": width, "height": height, "luma": base64.b64encode(frame).decode("ascii"), "corners": None}
        recording = {"format": "decklab-scan-debug", "version": 1, "motion": [], "samples": [{"outline_input": observed}]}
        result = self.run_replay(recording)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Outline sample 1 (100 × 140 pixels): recorded none; replayed (", result.stdout)
        observed["width"] = 4000
        invalid = self.run_replay(recording)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("Invalid outline sample dimensions", invalid.stderr)

    def test_snapshot_preserves_in_progress_stability_and_removal(self):
        result = self.replay([
            {"ms": 0, "action": "snapshot", "luma": MAT, "anchor": CARD, "latched": False,
             "samples": 2, "stableAge": 120.0}, frame(40, CARD, "capture"),
            {"ms": 41, "action": "latch"}, frame(42, CARD, "clear"),
            {"ms": 50, "action": "snapshot", "luma": MAT, "latched": True, "clearAge": 50},
            frame(81, MAT, "waiting"),
            {"ms": 90, "action": "reset"}, frame(100, MAT, "calibrate"), {"ms": 150, "action": "off"},
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("4/4 recorded states matched", result.stdout)
        self.assertIn("Waiting for empty-guide calibration: 1", result.stdout)

    def test_white_card_border_keeps_its_edge_over_a_dark_cast_shadow(self):
        width, height = 100, 140
        pixels = bytearray([120]) * (width * height)
        # Simulate a 71 x 99 card raised above the mat, with a shadow offset by five pixels.
        for left, top, right, bottom, gray in [(20, 25, 91, 124, 60), (15, 20, 86, 119, 235),
                                                (19, 24, 82, 115, 90)]:
            for y in range(top, bottom):
                pixels[y * width + left:y * width + right] = bytes([gray]) * (right - left)
        corners = [(15, 20), (85, 20), (85, 118), (15, 118)]
        observed = {"width": width, "height": height, "luma": base64.b64encode(pixels).decode("ascii"),
                    "corners": corners}
        result = self.run_replay({"format": "decklab-scan-debug", "version": 1,
                                  "samples": [{"outline_input": observed}]})
        self.assertEqual(result.returncode, 0, result.stderr)
        points = re.findall(r"\(([\d.]+), ([\d.]+)\)", result.stdout.rsplit("replayed ", 1)[1])
        self.assertEqual(len(points), 4)
        for (x, y), (expected_x, expected_y) in zip(points, corners):
            self.assertAlmostEqual(float(x), expected_x, delta=2)
            self.assertAlmostEqual(float(y), expected_y, delta=2)

    def test_unsupported_input_does_not_pass_as_a_detector_result(self):
        no_capture = self.replay([])
        self.assertEqual(no_capture.returncode, 0, no_capture.stderr)
        self.assertIn("no recorded motion samples", no_capture.stdout)
        broken = self.replay([{"ms": 0, "action": "reset"}, frame(10, "ABCD", "calibrate")])
        self.assertNotEqual(broken.returncode, 0)
        self.assertIn("full grayscale motion sample", broken.stderr)
