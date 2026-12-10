/* Run the browser's auto-capture and card outline detectors on a saved scan debug recording.
 * Usage: node scripts/replay_scan_detector.cjs RECORDING.json */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const camera = vm.createContext({});
for (const file of ["collection-scan-outline.js", "collection-scan-live.js"]) {
  const filename = path.join(__dirname, "../decklab/web", file);
  vm.runInContext(fs.readFileSync(filename, "utf8"), camera, {filename});
}
const {Detector, pixels, findOutline, detail} = vm.runInContext(
  "({Detector: ColScanLiveDetector, pixels: COL_LIVE_WIDTH * COL_LIVE_HEIGHT, findOutline: colOutlineCorners, detail: colLiveDetail})", camera);
const states = ["calibrate", "waiting", "align", "steady", "capture", "clear"];

function corners(value) {
  if (value == null) return value;
  if (!(Array.isArray(value) && value.length === 4 && value.every(point =>
      Array.isArray(point) && point.length === 2 && point.every(Number.isFinite))))
    throw Error("Invalid recorded outline corners.");
  return value;
}

function gray(value, size = pixels, kind = "motion") {
  if (typeof value !== "string" || value.length !== Math.ceil(size / 3) * 4)
    throw Error(`Expected a full grayscale ${kind} sample.`);
  const bytes = Buffer.from(value, "base64");
  if (bytes.length !== size || bytes.toString("base64") !== value)
    throw Error("Invalid grayscale sample encoding.");
  return Uint8Array.from(bytes);
}

function replayOutlines(recording) {
  const samples = recording.samples || [];
  if (!Array.isArray(samples) || samples.length > 3) throw Error("Invalid guide sample count.");
  const report = [];
  for (const [index, sample] of samples.entries()) {
    if (!sample?.outline_input) continue; // Earlier recordings only have the displayed polygon.
    const {width, height, luma} = sample.outline_input;
    if (![width, height].every(n => Number.isSafeInteger(n) && n >= 3 && n <= 256))
      throw Error("Invalid outline sample dimensions.");
    if (sample.outline_input.corners === undefined) throw Error("Missing recorded outline corners.");
    const recorded = corners(sample.outline_input.corners);
    const replayed = findOutline(gray(luma, width * height, "outline"), width, height) || null;
    const describe = quad => quad ? quad.map(([x, y]) => `(${x.toFixed(1)}, ${y.toFixed(1)})`).join(" ") : "none";
    report.push(`Outline sample ${index + 1} (${width} × ${height} pixels): recorded ${describe(recorded)}; replayed ${describe(replayed)}.`);
  }
  return report;
}

function elapsed(value) {
  if (!Number.isFinite(value) || value < 0) throw Error("Invalid detector timing.");
  return value;
}

// Some older recordings start while waiting for a card whose appearance was never saved.
class LegacySnapshotDetector extends Detector {
  initialCapture = true;

  previousCardMayHaveLeft(frame) {
    return this.initialCapture ? detail(frame) < 13 : super.previousCardMayHaveLeft(frame);
  }

  latch(capturedScene, capturedPatch) {
    this.initialCapture = false;
    super.latch(capturedScene, capturedPatch);
  }
}

function restore(row) {
  const legacy = row.action === "snapshot" && row.latched === true &&
    row.capturedScene === undefined && row.outlineSettling === undefined;
  const detector = legacy ? new LegacySnapshotDetector() : new Detector();
  // Older resets with no luma waited for the collector to confirm an empty guide.
  const empty = row.luma == null ? null : gray(row.luma);
  const confirmed = row.action === "reset" && row.confirmedEmpty === true;
  if (confirmed && !empty) throw Error("An explicitly confirmed empty guide needs a frame.");
  detector.reset(empty, row.autoStart === true, confirmed);
  if (row.action === "snapshot") {
    detector.latched = row.latched === true;
    if (row.clearAge != null) detector.clearSince = row.ms - elapsed(row.clearAge);
    if (row.surfaceAge != null) {
      if (!Number.isSafeInteger(row.surfaceSamples) || row.surfaceSamples < 1 ||
          !Number.isSafeInteger(row.surfaceOutlines) || row.surfaceOutlines < 0 || row.surfaceOutlines > row.surfaceSamples)
        throw Error("Invalid handheld removal sample count.");
      detector.surfaceSince = row.ms - elapsed(row.surfaceAge);
      detector.surfaceSamples = row.surfaceSamples;
      detector.surfaceOutlines = row.surfaceOutlines;
    }
    if (row.clearedScene != null) detector.clearedScene = gray(row.clearedScene, 35, "scene");
    if (row.emptyCandidate != null) detector.emptyCandidate = gray(row.emptyCandidate, 35, "scene");
    if (row.capturedScene != null) detector.capturedScene = gray(row.capturedScene, 35, "scene");
    if (row.capturedPatch != null) detector.capturedPatch = gray(row.capturedPatch, 35, "card patch");
    if (row.verifiedSurface != null) detector.verifiedSurface = gray(row.verifiedSurface, 140, "verified surface");
    if (row.anchor != null) {
      detector.anchor = gray(row.anchor);
      detector.anchorGuideCorners = corners(row.anchorGuideCorners);
      detector.outlineSettling = row.outlineSettling === true;
      detector.stableSince = row.ms - elapsed(row.stableAge);
      if (!Number.isSafeInteger(row.samples) || row.samples < 1) throw Error("Invalid stabilization sample count.");
      detector.samples = row.samples;
    }
  }
  return detector;
}

function replay(recording) {
  if (recording?.format !== "decklab-scan-debug" || ![1, 2].includes(recording.version))
    throw Error("Expected a Deck Lab scan debug recording (version 1 or 2).");
  const rows = recording.motion ?? [];
  if (!Array.isArray(rows) || rows.length > 2000) throw Error("Invalid motion trace length.");
  const counts = Object.fromEntries(states.map(state => [state, 0]));
  const captureTimes = [], differences = [];
  let frames = 0, compared = 0, mismatches = 0, background = 0, lowSignal = 0, changedSurface = 0, releases = 0;
  let stabilityRestarts = 0, interrupts = 0, previousFrame = 0, detector = null, legacyCapture = false;
  for (const row of rows) {
    const ms = elapsed(row?.ms);
    switch (row.action) {
      case "snapshot":
      case "reset":
        detector = restore(row);
        if (detector instanceof LegacySnapshotDetector) legacyCapture = true;
        break;
      case "off": detector = null; break;
      case "interrupt":
        if (detector) { detector.interrupt(); interrupts++; }
        break;
      case "latch":
        detector?.latch(row.capturedScene == null ? null : gray(row.capturedScene, 35, "scene"),
          row.capturedPatch == null ? null : gray(row.capturedPatch, 35, "card patch"));
        break;
      case "frame": {
        if (!detector) throw Error("A motion frame precedes its detector's reset or snapshot.");
        if (row.state != null && !states.includes(row.state)) throw Error("Unknown recorded detector state.");
        // A geometry reset can run inside a tick, after that tick sampled its frame timestamp.
        if (ms < previousFrame) throw Error("Motion frame timestamps must be in order.");
        previousFrame = ms;
        const wasLatched = detector.latched, anchor = detector.anchor;
        const state = detector.advance(gray(row.luma), ms, corners(row.guideCorners), () => row.textIssue);
        frames++; counts[state]++;
        if (state === "capture") captureTimes.push(ms);
        if (state === "steady" && anchor && detector.samples === 1) stabilityRestarts++;
        if (state === "waiting") {
          if (wasLatched) releases++;
          else if (detector.atBackground) background++;
          else if (detector.clearedScene) changedSurface++;
          else lowSignal++;
        }
        if (row.state != null) {
          compared++;
          if (state !== row.state) {
            mismatches++;
            if (differences.length < 8) differences.push(`  ${ms.toFixed(1)} ms: recorded ${row.state}, replayed ${state}`);
          }
        }
        break;
      }
      default: throw Error("Unrecognized detector action.");
    }
  }
  const report = [`Replayed ${frames} detector frames. ${compared - mismatches}/${compared} recorded states matched.`, ...differences];
  if (legacyCapture)
    report.push("An older snapshot omitted the captured card. Replay infers its removal from low-detail frames without an outline.");
  if (Number.isSafeInteger(recording.dropped_motion) && recording.dropped_motion > 0)
    report.push(`The recording reached its limit and omitted ${recording.dropped_motion} later detector events.`);
  if (!frames) return [...report, "The detector received no recorded motion samples. Check the recording's camera and capture events."];
  report.push(`Auto-captures: ${captureTimes.length}` + (captureTimes.length
    ? ` (at ${captureTimes.slice(0, 12).map(ms => ms.toFixed(1) + " ms").join(", ")}${captureTimes.length > 12 ? ", …" : ""}).` : "."));
  if (counts.calibrate) report.push(`Waiting for empty-guide calibration: ${counts.calibrate} frames.`);
  report.push(`Waiting for card alignment: ${counts.align} frames. Waiting for removal of a captured card: ${counts.clear}.`,
    `Guide matched the background: ${background} frames. Too little change or detail: ${lowSignal}. Card removed: ${releases}.`,
    `Waiting for an outlined card after the surface changed: ${changedSurface} frames.`,
    `Settling: ${counts.steady} frames. Movement restarted stabilization ${stabilityRestarts} times. Detector interruptions: ${interrupts}.`);
  return report;
}

const usage = "Usage: node scripts/replay_scan_detector.cjs RECORDING.json";
if (process.argv.length === 3 && ["--help", "-h"].includes(process.argv[2])) {
  console.log(usage);
} else if (process.argv.length !== 3) {
  console.error(usage);
  process.exitCode = 2;
} else {
  try {
    const filename = process.argv[2];
    if (fs.statSync(filename).size > 64 * 1024 * 1024) throw Error("Recording exceeds the 64 MiB replay limit.");
    const recording = JSON.parse(fs.readFileSync(filename, "utf8"));
    console.log([...replay(recording), ...replayOutlines(recording)].join("\n"));
  } catch (error) {
    console.error(error instanceof SyntaxError ? "Invalid recording JSON." : error.message);
    process.exitCode = 1;
  }
}
