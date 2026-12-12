"""Run the local detector replay against the motion rows the camera records."""
import base64
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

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

    def check_camera_recording(self, start_recording, expected_action, pending_surface=False, prior_capture=False,
                               between_copies="await frames(mat, 6);"):
        ui = debug_ui.scan_ui
        scenario = ui.FIXTURE + debug_ui.live_ui.CAMERA + debug_ui.RECORDING + r"""
          const ctx = open();
          apiWrite = async () => ({...ELVES, proposals: [{...ELVES.proposals[0], finishes: ['nonfoil']}]});
        """ + start_recording + r"""
          await frames(mat, 9); await frames(card, 6);
        """ + between_copies + r"""
          await frames(card, 6);
          clickText(ctx.live.element, 'Stop camera'); await flush();
          console.log(JSON.stringify(download(ctx)));
        """
        capture = subprocess.run([NODE, ui.RUNNER], input=json.dumps([str(ui.WEB), scenario, True]),
                                 text=True, encoding="utf-8", capture_output=True, timeout=15, check=False)
        self.assertEqual(capture.returncode, 0, capture.stderr)
        recording = json.loads(capture.stdout.splitlines()[0])
        start = next(row for row in recording["motion"] if row["action"] == expected_action)
        self.assertTrue(start.get("autoStart"))
        if pending_surface:
            self.assertEqual(len(base64.b64decode(start["emptyCandidate"])), 35)
            self.assertGreaterEqual(start["surfaceSamples"], 1)
            self.assertIsNone(start.get("luma"))
        if prior_capture:
            self.assertEqual(len(base64.b64decode(start["verifiedSurface"])), 140)
        first = 2 if prior_capture else 1
        self.assertEqual([item["source"] for item in recording["captures"]], [f"Live card {first}", f"Live card {first + 1}"])
        removal_frames = [row for row in recording["motion"] if row.get("state") == "clear"]
        self.assertTrue(removal_frames)
        self.assertTrue(all("guideCorners" in row for row in removal_frames),
                        "Record the preview's fresh outline even when removal detection did not request it.")
        frame_count = sum(row["action"] == "frame" for row in recording["motion"])
        self.assertGreaterEqual(frame_count, 3)
        result = self.run_replay(recording)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"{frame_count}/{frame_count} recorded states matched", result.stdout)
        self.assertIn("Auto-captures: 2", result.stdout)

    def test_replay_recording_opened_from_camera_settings(self):
        self.check_camera_recording("await start(ctx); beginRecording(ctx);", "snapshot")

    def test_replay_when_a_cancelled_older_copy_retry_observes_removal(self):
        self.check_camera_recording("await start(ctx); beginRecording(ctx);", "snapshot", between_copies="""
          drawScanResult(ctx,GHALTA,'Photo 1',null,'earlier');
          const retry = retryAuditPhoto(ctx,ctx.unsure[0],false);
          await flush();
          const panel = ctx.live.element.querySelector('.col-scan-inline-retry');
          await frames(mat,6);
          assert(!ctx.live.holdingCard);
          clickText(panel,'Cancel retry'); await retry; await flush();
          foot(ctx,'camera').click();
        """)

    def test_replay_recording_that_starts_the_camera(self):
        self.check_camera_recording("clickText(ctx.sheet.body, 'Record scans'); await flush();", "reset")

    def test_replay_snapshot_while_the_initial_surface_is_settling(self):
        self.check_camera_recording("""
          await ctx.live.start(); await frames(mat, 1);
          clickText(ctx.live.element, 'Record scans');
        """, "snapshot", pending_surface=True)

    def test_recording_started_with_a_remembered_empty_surface(self):
        self.check_camera_recording("""
          await start(ctx); await frames(card, 8);
          const surface = mat.map((_, i) => Math.floor(i / 40) < 17 ? 230 : i % 40 < 23 ? 160 : 185);
          await frames(surface, 20);
          beginRecording(ctx);
        """, "snapshot", prior_capture=True)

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

    def test_automatic_start_reports_an_out_of_guide_card(self):
        quad = [[-1, -1], [41, -1], [41, 58], [-1, 58]]
        result = self.run_replay({"format": "decklab-scan-debug", "version": 2, "motion": [
            {"ms": 0, "action": "reset", "autoStart": True},
            {**frame(30, CARD, "align"), "guideCorners": quad}]})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1/1 recorded states matched", result.stdout)
        self.assertIn("Waiting for card alignment: 1", result.stdout)

    def test_recorded_focus_wait_uses_each_frames_text_quality(self):
        result = self.replay([
            {"ms": 0, "action": "reset", "luma": MAT},
            *[dict(frame(ms, CARD, "steady"), textIssue="blur") for ms in (90, 180, 270, 360)],
            frame(450, CARD, "capture"), frame(540, CARD, "clear"),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("6/6 recorded states matched", result.stdout)
        self.assertIn("at 450.0 ms", result.stdout)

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

    def test_snapshot_preserves_handheld_removal_and_requires_a_new_card(self):
        tiles = bytes(80 + 40 * ((i // 5 + i % 5) % 2) for i in range(35))
        texture = bytes(tiles[(y // 8) * 5 + x // 8] for y in range(56) for x in range(40))
        surface = base64.b64encode(texture).decode("ascii")
        signature = base64.b64encode(tiles).decode("ascii")
        result = self.replay([
            {"ms": 0, "action": "snapshot", "luma": MAT, "latched": True,
             "capturedScene": base64.b64encode(bytes([205]) * 35).decode("ascii"),
             "surfaceAge": 850, "surfaceSamples": 9, "surfaceOutlines": 1},
            frame(100, surface, "waiting"),
            {"ms": 200, "action": "snapshot", "luma": MAT, "clearedScene": signature},
            *[frame(ms, surface, "waiting") for ms in (201, 301, 401, 501)],
            {"ms": 600, "action": "snapshot", "luma": MAT, "latched": True, "capturedScene": signature},
            *[frame(ms, surface, "clear") for ms in range(610, 1800, 100)],
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("17/17 recorded states matched", result.stdout)
        self.assertIn("Auto-captures: 0", result.stdout)
        self.assertIn("Waiting for an outlined card after the surface changed: 4 frames.", result.stdout)
        self.assertIn("Too little change or detail: 0.", result.stdout)

    def test_legacy_removal_inference_only_applies_to_a_snapshot_from_before_signatures(self):
        surface = base64.b64encode(bytes(60 + x * 2 for _ in range(56) for x in range(40))).decode("ascii")
        snapshot = {"ms": 0, "action": "snapshot", "luma": MAT, "latched": True}
        frames = [frame(ms, surface, "clear") for ms in range(10, 910, 100)]
        legacy = self.replay([snapshot, *frames, frame(910, surface, "waiting"),
                              {"ms": 1000, "action": "latch"},
                              *[frame(ms, surface, "clear") for ms in range(1010, 2010, 100)]])
        self.assertEqual(legacy.returncode, 0, legacy.stderr)
        self.assertIn("20/20 recorded states matched", legacy.stdout)
        self.assertIn("Replay infers its removal", legacy.stdout)
        current = self.replay([{**snapshot, "capturedScene": None}, *frames, frame(910, surface, "clear"),
                               frame(1010, MAT, "clear"), frame(1110, MAT, "waiting")])
        self.assertEqual(current.returncode, 0, current.stderr)
        self.assertIn("12/12 recorded states matched", current.stdout)
        self.assertNotIn("Replay infers its removal", current.stdout)

    def test_handheld_burst_uses_the_preview_corners_saved_with_the_anchor_and_frame(self):
        # Moving the fine stripes one pixel changes the raw motion reading. The same
        # higher-resolution outline and tile means still locate the settled card.
        def striped(offset):
            pixels = bytes((35 if (x + offset) % 2 else 105) if 5 <= x <= 34 and y <= 46 else 195
                           for y in range(56) for x in range(40))
            return base64.b64encode(pixels).decode("ascii")

        # The top edge is visible only in the preview's wider search region.
        quad = [[5, -1], [34, -1], [34, 46], [5, 46]]
        anchor = {"ms": 0, "action": "snapshot", "luma": MAT, "anchor": striped(0),
                  "samples": 3, "stableAge": 200, "outlineSettling": True, "anchorGuideCorners": quad}
        result = self.replay([anchor, {**frame(75, striped(1), "capture"), "guideCorners": quad}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1/1 recorded states matched", result.stdout)
        self.assertIn("Auto-captures: 1", result.stdout)
        without_outline = self.replay([anchor, frame(75, striped(1), "steady")])
        self.assertEqual(without_outline.returncode, 0, without_outline.stderr)
        self.assertIn("1/1 recorded states matched", without_outline.stdout)

    def test_snapshot_and_latch_preserve_the_patch_of_a_card_sliding_off_the_guide(self):
        # A checkerboard card moves toward the bottom-right corner over a darker surface.
        # Its whole-guide signature changes while the fine pattern is still visible.
        def render(left, top, background):
            return bytes(60 + 80 * (((x - left) // 4 + (y - top) // 4) % 2)
                         if left <= x < left + 20 and top <= y < top + 28 else background
                         for y in range(56) for x in range(40))

        original = render(8, 12, 205)
        clipped = base64.b64encode(render(20, 28, 25)).decode("ascii")
        coarse = bytes((sum(original[(y + j) * 40 + x + i] for j in range(8) for i in range(8)) + 32) // 64
                       for y in range(0, 56, 8) for x in range(0, 40, 8))
        patch = bytes(original[y * 40 + x] for y in range(12, 40, 4) for x in range(8, 28, 4))
        signatures = {"capturedScene": base64.b64encode(coarse).decode("ascii"),
                      "capturedPatch": base64.b64encode(patch).decode("ascii")}
        snapshot = {"ms": 0, "action": "snapshot", "luma": MAT, "latched": True}
        latch = {"ms": 1, "action": "latch", **signatures}
        frames = [frame(ms, clipped, "clear") for ms in range(10, 1010, 100)]
        for start in [[{**snapshot, **signatures}], [{"ms": 0, "action": "reset", "luma": MAT}, latch],
                      [snapshot, latch]]:
            result = self.replay([*start, *frames])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("10/10 recorded states matched", result.stdout)
        without_patch = self.replay([{**snapshot, "capturedScene": signatures["capturedScene"]}, *frames])
        self.assertEqual(without_patch.returncode, 0, without_patch.stderr)
        self.assertIn("Card removed: 1", without_patch.stdout)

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
        invalid = self.replay([{"ms": 0, "action": "reset", "autoStart": True, "confirmedEmpty": True}])
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("confirmed empty guide needs a frame", invalid.stderr)
        invalid = self.replay([{"ms": 0, "action": "snapshot", "verifiedSurface": MAT}])
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("full grayscale verified surface", invalid.stderr)

    def test_debug_recording_tracks_response_ms_prev_steady_and_frame_issue(self):
        ui = debug_ui.scan_ui
        scenario = ui.FIXTURE + debug_ui.live_ui.CAMERA + debug_ui.RECORDING + r"""
          const ctx = open();
          let seq = 0, glareOnFrame = false;
          colLiveTextQuality = () => ({
            score: 12, hash: ++seq, title: 6, footer: 6, issue: '',
            glareRegions: glareOnFrame ? [{field: 'title', corners: [[.1,.1],[.4,.1],[.4,.2],[.1,.2]]}] : [],
          });
          apiWrite = async () => {
            now += 100;
            // A mid-flight repeated request() must not overwrite initial request_ms or reset response_ms timing.
            ctx.live.debug.request('Live card 1');
            now += 145;
            return {...ELVES, proposals: [{...ELVES.proposals[0], finishes: ['nonfoil']}]};
          };
          await start(ctx);
          beginRecording(ctx);
          // Snapshot mid-settle directly to verify prevSteady serialization.
          const mid = new ColScanLiveDetector();
          mid.reset(mat, true, true);
          mid.advance(card, now);
          now += 30;
          ctx.live.debug.snapshot(mid);
          await frames(card, 1);
          // Frame 2 has glare while session.best from frame 1 is clean -> records frameIssue without holding textIssue.
          glareOnFrame = true;
          await frames(card, 1);
          glareOnFrame = false;
          await frames(card, 4);
          // A repeated request() lookup on the same source must not overwrite initial request_ms.
          now += 500;
          ctx.live.debug.request('Live card 1');
          clickText(ctx.live.element, 'Stop camera'); await flush();
          console.log(JSON.stringify(download(ctx)));
        """
        capture = subprocess.run([NODE, ui.RUNNER], input=json.dumps([str(ui.WEB), scenario, True]),
                                 text=True, encoding="utf-8", capture_output=True, timeout=15, check=False)
        self.assertEqual(capture.returncode, 0, capture.stderr)
        recording = json.loads(capture.stdout.splitlines()[0])
        snaps = [row for row in recording["motion"] if row["action"] == "snapshot"]
        snap = snaps[-1]
        self.assertIn("prevSteady", snap)
        self.assertEqual(len(base64.b64decode(snap["prevSteady"]["luma"])), 2240)
        self.assertGreaterEqual(snap["prevSteady"]["age"], 0)
        self.assertEqual(len(recording["captures"]), 1)
        cap = recording["captures"][0]
        self.assertIsInstance(cap.get("request_ms"), int)
        self.assertLess(cap["request_ms"], cap["ms"] + 50)
        self.assertEqual(cap.get("response_ms"), 245)
        self.assertTrue(any(row.get("frameIssue") == "glare" for row in recording["motion"] if row["action"] == "frame"))
        # Drop our synthetic mid-settle snapshot before running replay_scan_detector on the real session trace.
        recording["motion"].remove(snap)
        result = self.run_replay(recording)
        self.assertEqual(result.returncode, 0, result.stderr)
