/* Detect a settled card in the camera guide and wait for that copy to leave.
 * Cropped stills go through the same one-photo review flow in capture order. */
"use strict";

const COL_LIVE_WIDTH = 40, COL_LIVE_HEIGHT = 56;
const COL_LIVE_QUEUE = 50;              // Each presentation becomes at most one copy.
const COL_LIVE_QUEUE_BYTES = 32 * 1024 * 1024;  // Base64 image payloads held for processing.

/** Pixel differences after allowing a small overall shift from camera auto-exposure. */
function colLiveDifference(a, b) {
  let shift = 0;
  for (let i = 0; i < a.length; i++) shift += a[i] - b[i];
  shift = Math.max(-32, Math.min(32, shift / a.length));
  let sum = 0, changed = 0;
  for (let i = 0; i < a.length; i++) {
    const delta = Math.abs(a[i] - b[i] - shift);
    sum += delta;
    if (delta > 17) changed++;
  }
  return {mean: sum / a.length, fraction: changed / a.length};
}

function colLiveDetail(frame) {
  let edges = 0;
  for (let y = 1; y < COL_LIVE_HEIGHT; y++) {
    for (let x = 1; x < COL_LIVE_WIDTH; x++) {
      const i = y * COL_LIVE_WIDTH + x;
      edges += Math.abs(frame[i] - frame[i - 1]) + Math.abs(frame[i] - frame[i - COL_LIVE_WIDTH]);
    }
  }
  return edges / (2 * (COL_LIVE_HEIGHT - 1) * (COL_LIVE_WIDTH - 1));
}

/** A plain surface in a different position can also signal that the guide is clear. */
function colLivePlainFrame(frame) {
  let min = 255, max = 0;
  for (const pixel of frame) {
    min = Math.min(min, pixel); max = Math.max(max, pixel);
    if (max - min > 20) return false;
  }
  return true;
}

/** Average the 40×56 guide into 5×7 tiles. Fine print can move a pixel in a
 * handheld shot even when the card itself stays in the same position. */
function colLiveTiles(frame, size = 8, left = 0, top = 0) {
  const tiles = new Uint8Array(35);
  for (let i = 0; i < tiles.length; i++) {
    const start = left + i % 5 * size + (top + Math.floor(i / 5) * size) * COL_LIVE_WIDTH;
    let sum = 0;
    for (let y = 0; y < size; y++) {
      const row = start + y * COL_LIVE_WIDTH;
      for (let x = 0; x < size; x++) sum += frame[row + x];
    }
    tiles[i] = Math.round(sum / (size * size));
  }
  return tiles;
}

/** Defocus and exposure can erase edges while preserving the broad arrangement
 * of light and dark. Require a change in both appearance and spatial pattern. */
function colLiveOtherScene(a, b, partial = false) {
  const difference = colLiveDifference(a, b);
  const similarLevels = difference.mean < 15 || difference.fraction < .3;
  if (!partial && similarLevels) return false;
  const average = tiles => tiles.reduce((sum, value) => sum + value, 0) / tiles.length;
  const meanA = average(a), meanB = average(b);
  let aa = 0, bb = 0, ab = 0, distance = 0;
  for (let i = 0; i < a.length; i++) {
    const x = a[i] - meanA, y = b[i] - meanB;
    aa += x*x; bb += y*y; ab += x*y;
    distance += Math.abs(a[i] - b[i]);
  }
  // A small overlap must contain a pattern and have comparable brightness.
  // Two untextured areas alone give little evidence of the same moving card.
  if (partial && (distance > 45 * a.length || Math.min(aa, bb) < 64 * a.length)) return true;
  return !similarLevels && (ab < .65 * Math.sqrt(aa * bb) || Math.min(aa, bb) < a.length * 9);
}

/** A clipped card can lose its outline before it leaves the guide. Compare
 * overlapping portions after a shift of up to eight horizontal or sixteen
 * vertical motion pixels, retaining at least twenty of the 35 tiles. */
function colLiveCardLeft(current, captured) {
  if (!colLiveOtherScene(current, captured)) return false;
  for (let dy = -2; dy <= 2; dy++) for (let dx = -1; dx <= 1; dx++) {
    if (dx === 0 && dy === 0) continue;
    const a = [], b = [];
    for (let y = Math.max(0, -dy); y < Math.min(7, 7 - dy); y++) {
      for (let x = Math.max(0, -dx); x < Math.min(5, 5 - dx); x++) {
        a.push(current[y * 5 + x]);
        b.push(captured[(y + dy) * 5 + x + dx]);
      }
    }
    if (!colLiveOtherScene(a, b, true)) return false;
  }
  return true;
}

// The smaller 4×4 tiles sample the card's interior when the surrounding mat
// dominates what remains of the whole-guide pattern after a turn or slide.
const COL_PATCH_LEFT = 8, COL_PATCH_TOP = 12;
function colLiveCardPatch(frame) {
  return colLiveTiles(frame, 4, COL_PATCH_LEFT, COL_PATCH_TOP);
}

/** Precompute which interior tiles remain visible after each shift or rotation. */
function colLivePatchPoses() {
  const poses = [];
  function addPose(dx, dy, angle) {
    const cos = Math.cos(angle), sin = Math.sin(angle), pairs = [];
    for (let i = 0; i < 35; i++) {
      const x = COL_PATCH_LEFT + 2 + 4*(i % 5) - COL_LIVE_WIDTH/2;
      const y = COL_PATCH_TOP + 2 + 4*Math.floor(i/5) - COL_LIVE_HEIGHT/2;
      const left = Math.round(COL_LIVE_WIDTH/2 - 2 + dx + x*cos - y*sin);
      const top = Math.round(COL_LIVE_HEIGHT/2 - 2 + dy + x*sin + y*cos);
      if (left >= 0 && left <= COL_LIVE_WIDTH-4 && top >= 0 && top <= COL_LIVE_HEIGHT-4)
        pairs.push([i, top * (COL_LIVE_WIDTH + 1) + left]);
    }
    if (pairs.length >= 18) poses.push(pairs);
  }
  for (let degrees = 15; degrees < 360; degrees += 15) addPose(0, 0, degrees * Math.PI/180);
  for (let dx = -20; dx <= 20; dx += 4) for (let dy = -24; dy <= 24; dy += 4)
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) addPose(dx, dy, 0);
  return poses;
}

let colLivePoses;
function colLivePatchVisible(frame, captured) {
  colLivePoses ??= colLivePatchPoses();
  // One summed-area table gives the sum of any 4×4 box in four reads.
  const stride = COL_LIVE_WIDTH + 1, down = 4 * stride;
  const table = new Uint32Array(stride * (COL_LIVE_HEIGHT + 1));
  for (let y = 0; y < COL_LIVE_HEIGHT; y++) {
    let row = 0;
    for (let x = 0; x < COL_LIVE_WIDTH; x++) {
      row += frame[y * COL_LIVE_WIDTH + x];
      const i = y * stride + x + 1;
      table[i + stride] = table[i] + row;
    }
  }
  for (const pose of colLivePoses) {
    let sumA = 0, sumB = 0, aa = 0, bb = 0, error = 0;
    for (const [j, i] of pose) {
      const a = captured[j], b = Math.round((table[i+down+4] - table[i+down] - table[i+4] + table[i]) / 16);
      sumA += a; sumB += b;
      aa += a*a; bb += b*b;
      error += (a-b)*(a-b);
    }
    // Require contrast in both patches and error small relative to their pattern.
    const n = pose.length, variation = Math.min(aa - sumA*sumA/n, bb - sumB*sumB/n);
    if (variation >= 12*12*n && error <= 18*18*n && error <= .25*variation) return true;
  }
  return false;
}

/** At motion resolution, intersecting lines in the scene can outline a steep
 * trapezoid. An upright card held near the guide has similar opposite sides. */
function colLiveCardCorners(frame, guideCorners, allowOuterBorder = false, checkInterior = true) {
  // The preview includes a narrow margin outside the motion sample. A partly
  // clipped corner is usable when most of the measured perimeter still has a
  // consistent inside/outside contrast in the motion pixels themselves.
  // The wider preview already verified this rim on both sides. At the very
  // edge of the motion guide its outside pixels are unavailable to recheck.
  const outer = allowOuterBorder && guideCorners?.some(([x,y]) =>
    x < 3 || x >= COL_LIVE_WIDTH-3 || y < 3 || y >= COL_LIVE_HEIGHT-3);
  const verified = guideCorners && (outer || colOutlineHasBorder(frame, COL_LIVE_WIDTH, COL_LIVE_HEIGHT,
    guideCorners, colOutlineExposure(frame)?.gain));
  const corners = verified ? guideCorners : colOutlineCorners(frame, COL_LIVE_WIDTH, COL_LIVE_HEIGHT);
  if (!corners) return null;
  const sides = corners.map(([x, y], i) => {
    const next = corners[(i + 1) % 4];
    return Math.hypot(x - next[0], y - next[1]);
  });
  return sides.every((length, i) => length >= .64 * sides[(i + 2) % 4]) &&
    (!checkInterior || colOutlineHasInterior(frame, COL_LIVE_WIDTH, COL_LIVE_HEIGHT, corners)) ? corners : null;
}

/** The play surface must still be visible around a weakly outlined foreground
 * object. A new scene can yield a rectangular patch in the difference image. */
function colLiveChangedCard(frame, empty) {
  let border = 0, unchanged = 0;
  const change = frame.map((pixel, i) => {
    const delta = Math.abs(pixel - empty[i]);
    const x = i % COL_LIVE_WIDTH, y = Math.floor(i / COL_LIVE_WIDTH);
    if (x < 2 || x >= COL_LIVE_WIDTH - 2 || y < 2 || y >= COL_LIVE_HEIGHT - 2) {
      border++;
      if (delta <= 16) unchanged++;
    }
    return Math.min(255, 3 * delta);
  });
  const corners = unchanged >= .8 * border && colLiveCardCorners(change, null, false, false);
  return corners && colOutlineHasInterior(frame, COL_LIVE_WIDTH, COL_LIVE_HEIGHT, corners) ? corners : null;
}

/** A physical copy can tilt or clip before it leaves a plain play surface.
 * Blocks with printed detail next to blocks of exposed mat are still occupied. */
function colLiveMayBeOccupied(frame) {
  let plain = 0, printed = 0;
  for (let top = 0; top < COL_LIVE_HEIGHT; top += 8) for (let left = 0; left < COL_LIVE_WIDTH; left += 8) {
    let low = 255, high = 0, across = 0, down = 0;
    for (let y = top + 1; y < top + 8; y++) for (let x = left + 1; x < left + 8; x++) {
      const i = y * COL_LIVE_WIDTH + x, v = frame[i];
      low = Math.min(low, v); high = Math.max(high, v);
      if (Math.abs(v - frame[i - 1]) > 18) across++;
      if (Math.abs(v - frame[i - COL_LIVE_WIDTH]) > 18) down++;
    }
    if (high - low < 18) plain++;
    if (across >= 3 && down >= 3) printed++;
  }
  return plain >= 6 && printed >= 3;
}

class ColScanLiveDetector {
  reset(emptyLuma = null, outlineFirst = emptyLuma == null, confirmedEmpty = false) {
    this.outlineFirst = outlineFirst;
    this.empty = emptyLuma?.slice();
    this.atBackground = Boolean(emptyLuma);
    this.latched = false;
    this.capturedScene = this.capturedPatch = this.capturedDetail = this.clearedScene = this.priorSurface = null;
    this.verifiedSurface = confirmedEmpty && emptyLuma ? colLiveSurfaceSignature(emptyLuma) : null;
    this.interrupt();
  }

  interrupt() {
    this.clearSince = this.surfaceSince = this.anchor = this.prevSteady = this.emptyCandidate = null;
    this.surfaceSamples = this.surfaceOutlines = 0;
    this.anchorCorners = this.anchorTiles = this.anchorGuideCorners = undefined;
    this.outlineSettling = false;
  }

  latch(capturedScene = null, capturedPatch = null, capturedDetail = null) {
    this.latched = true;
    this.capturedScene = capturedScene;
    this.capturedPatch = capturedPatch;
    this.capturedDetail = capturedDetail;
    this.clearedScene = null;
    this.interrupt();
  }

  previousCardMayHaveLeft(frame) {
    return this.capturedScene && colLiveCardLeft(colLiveTiles(frame), this.capturedScene)
      && !(this.capturedPatch && colLivePatchVisible(frame, this.capturedPatch));
  }

  learnSurface(frame, now) {
    const tiles = colLiveTiles(frame);
    const difference = this.emptyCandidate && colLiveDifference(tiles, this.emptyCandidate);
    if (!difference || difference.mean > 5 || difference.fraction > .1) {
      this.emptyCandidate = tiles;
      this.surfaceSince = now;
      this.surfaceSamples = 0;
    }
    if (++this.surfaceSamples >= 3 && now - this.surfaceSince >= 160) {
      this.empty = frame.slice();
      this.verifiedSurface ??= colLiveSurfaceSignature(frame);
      this.atBackground = true;
      this.interrupt();
    }
  }

  settle(frame, now, corners, tiles, guideCorners, inspectFrame) {
    let matches = false;
    if (this.anchor) {
      const res = colLiveAnchorMatch(this.anchor, this.anchorCorners, this.anchorGuideCorners,
        this.anchorTiles, frame, corners, guideCorners, tiles, this.outlineFirst, this.clearedScene);
      ({corners, refCorners: this.anchorCorners, tiles, refTiles: this.anchorTiles} = res);
      matches = res.ok;
      if (res.outline) this.outlineSettling = true;
      if (!matches && this.prevSteady && this.samples >= 2) {
        const prev = this.prevSteady;
        const pRes = colLiveAnchorMatch(prev.frame, prev.corners, prev.guideCorners,
          prev.tiles, frame, corners, guideCorners, tiles, this.outlineFirst, this.clearedScene);
        if (pRes.ok) {
          this.anchor = prev.frame;
          this.anchorGuideCorners = prev.guideCorners;
          this.anchorCorners = pRes.refCorners;
          this.anchorTiles = pRes.refTiles;
          this.stableSince = prev.now;
          this.samples = 1;
          this.outlineSettling = Boolean(this.clearedScene || pRes.outline);
          corners = pRes.corners;
          tiles = pRes.tiles;
          matches = true;
        }
      }
    }
    if (!matches) {
      this.anchor = frame.slice();
      this.anchorGuideCorners = guideCorners;
      this.anchorCorners = corners;
      this.anchorTiles = tiles;
      this.stableSince = now;
      this.samples = 0;
      this.outlineSettling = Boolean(this.clearedScene);
    }
    this.prevSteady = {frame: frame.slice(), now, corners, guideCorners, tiles};
    this.samples++;
    const textIssue = inspectFrame?.(corners);
    if (this.samples >= (this.outlineSettling ? 4 : 3) &&
        now - this.stableSince >= (this.outlineSettling ? 250 : 160)) {
      if (textIssue && now - this.stableSince < 1300) return "steady";
      this.latch(tiles ?? colLiveTiles(frame), colLiveCardPatch(frame), colLiveDetail(frame));
      return "capture";
    }
    return "steady";
  }

  advance(frame, now, observeGuide, inspectFrame) {
    if (!this.empty && !this.outlineFirst) return "calibrate"; // Older manually calibrated recordings.
    const background = this.empty && colLiveDifference(frame, this.empty);
    let empty = Boolean(background && background.fraction <= 0.10 && background.mean < 10);
    this.atBackground = empty;
    let plain = !empty && colLivePlainFrame(frame);
    // Live supplies a lazy measurement so the preview and the motion decision
    // share one search. Recordings can supply its corners directly.
    const measureGuide = () => typeof observeGuide === "function" ? observeGuide() : observeGuide;
    let tiles, corners, weakChange = background && background.fraction < .20;
    // In dim light even a card covering half the guide can change every
    // pixel by less than the background threshold. Require a measured rim
    // that was absent from the learned mat before overriding that decision.
    if (this.outlineFirst && (empty || plain || weakChange) && (!background || background.mean >= 2.5)) {
      const exposure = colOutlineExposure(frame);
      if (exposure && (!background || exposure.gain * background.mean >= 10)) {
        this.atBackground = false;
        corners = colLiveCardCorners(frame, measureGuide(), true);
        if (corners && colLiveInGuide(corners) && (!this.empty ||
            !colOutlineHasBorder(this.empty, COL_LIVE_WIDTH, COL_LIVE_HEIGHT, corners, colOutlineExposure(this.empty)?.gain))) {
          empty = plain = weakChange = false;
        } else this.atBackground = empty;
      }
    }
    if (this.latched) {
      if (empty || plain) {
        this.surfaceSince = null;
        if (this.clearSince === null) this.clearSince = now;
        else if (now - this.clearSince >= (empty ? 80 : 450)) this.latched = false;
      } else {
        this.clearSince = null;
        // A handheld camera may point at a different textured surface between
        // cards. Only a positively outlined card can complete this kind of swap.
        const lostGeometry = this.outlineFirst && !this.capturedScene;
        // After review the card signature can be missing. A return to a
        // previously verified surface still provides positive removal evidence.
        const needsReturn = lostGeometry && Boolean(this.empty);
        const matchedCurrent = colLiveReturnedToSurface(frame, this.verifiedSurface);
        const returned = matchedCurrent || colLiveReturnedToSurface(frame, this.priorSurface);
        const returnedClear = Boolean(returned && this.capturedPatch && !colLivePatchVisible(frame, this.capturedPatch));
        const sharpDrop = Boolean(this.outlineFirst && this.capturedDetail &&
          colLiveDetail(frame) <= Math.min(14, .72 * this.capturedDetail));
        if ((!lostGeometry && !this.previousCardMayHaveLeft(frame) && !returnedClear) ||
            ((needsReturn || (this.outlineFirst && !sharpDrop && colLiveMayBeOccupied(frame))) && !returned))
          this.surfaceSince = null;
        else {
          const seen = colLiveCardCorners(frame, measureGuide(), this.outlineFirst);
          const outlined = seen && (!this.outlineFirst || colLiveInGuide(seen));
          if (this.surfaceSince === null) {
            if (needsReturn && outlined) return "clear"; // Begin and end a return with the rim absent.
            this.surfaceSince = now;
            this.surfaceSamples = this.surfaceOutlines = 0;
          }
          this.surfaceSamples++;
          if (outlined) this.surfaceOutlines++;
          const age = now - this.surfaceSince;
          // A known surface can contain intermittent rectangular edges. Require
          // mostly bare frames over the window; one missed outline cannot release it.
          const bare = needsReturn ? this.surfaceOutlines * 2 < this.surfaceSamples :
            this.surfaceOutlines * 3 <= this.surfaceSamples;
          const minSamples = !lostGeometry && returned ? 4 : 6;
          const minAge = !lostGeometry && returned ? 270 : (needsReturn ? 450 : 900);
          if (this.surfaceSamples >= minSamples && !outlined && bare && age >= minAge) {
            this.latched = false;
            this.clearedScene = colLiveTiles(frame);
            if (matchedCurrent) this.priorSurface = this.verifiedSurface;
            this.verifiedSurface = colLiveSurfaceSignature(frame);
          }
          if (!this.latched || (this.surfaceSamples >= minSamples && age >= (!lostGeometry && returned ? minAge : 900))) this.surfaceSince = null;
        }
      }
      if (!this.latched && this.outlineFirst && !this.empty) this.empty = frame.slice();
      return this.latched ? "clear" : "waiting";
    }
    if (this.clearedScene) {
      // One frame of the original mat can pass through a moving guide.
      // Restore ordinary capture only after the calibrated surface stays in view.
      if (!empty) this.clearSince = null;
      else if (this.clearSince === null) this.clearSince = now;
      else if (now - this.clearSince >= 80) this.clearedScene = null;
    }
    if (empty || weakChange || plain || (!this.outlineFirst && colLiveDetail(frame) < 2.5)) {
      this.anchor = this.prevSteady = null;
      if (plain && !this.empty) this.learnSurface(frame, now);
      return "waiting";
    }
    const guideCorners = measureGuide();
    if (this.outlineFirst) {
      corners ??= colLiveCardCorners(frame, guideCorners, true);
      if (!corners && this.empty && !this.clearedScene) {
        // A low-contrast rim can disappear on patterned mats. Check the shape
        // of the *changed pixels* against the stationary learned surface.
        corners = colLiveChangedCard(frame, this.empty);
      }
      if (!corners || !colLiveInGuide(corners)) {
        this.anchor = this.prevSteady = null;
        if (!this.empty && !corners && !colLiveMayBeOccupied(frame)) this.learnSurface(frame, now);
        else this.emptyCandidate = this.surfaceSince = null;
        return corners ? "align" : "waiting";
      }
      this.emptyCandidate = this.surfaceSince = null;
    }
    if (this.clearedScene) {
      tiles = colLiveTiles(frame);
      const clearedDiff = colLiveDifference(tiles, this.clearedScene);
      if ((!colLiveOtherScene(tiles, this.clearedScene) && !(clearedDiff.mean >= 28 && clearedDiff.fraction >= .5)) ||
          !(corners ??= colLiveCardCorners(frame, guideCorners))) {
        this.anchor = this.prevSteady = null;
        return "waiting";
      }
    }
    return this.settle(frame, now, corners, tiles, guideCorners, inspectFrame);
  }
}

/** The page owns each accepted still. Keep permission requests, streams and callbacks local to this sheet. */
function colScanLive({isCurrent, canScan, canCapture, captureWaitReason, captureError, interrupted, submit, onStart, onChange, onCapture, onSettled, onBatchStopped, feedback, audit,
  scanMode, space, getStackFinish, recordingOwner = isCurrent, retry = null, acquireCamera, captureText = "Capture card"}) {
  const start = el("button", {type: "button", class: audit ? "btn btn-primary" : "btn", text: "Start live camera"});
  const end = el("button", {type: "button", class: "btn col-scan-stop", hidden: true, text: "Stop camera"});
  const footer = retry === "footer";
  const shutter = el("button", {type: "button", class: "btn btn-primary col-scan-shutter", hidden: true,
    text: captureText});
  const emptyGuide = el("button", {type: "button", class: "btn col-scan-empty-guide", hidden: true,
    text: "Guide is empty", title: "Use the empty guide as the background and resume automatic capture."});
  const manual = el("input", {type: "checkbox", class: "col-scan-manual"});
  const manualOption = el("label", {class: "check", hidden: true}, manual, " Show manual capture button");
  const camera = el("select", {}, el("option", {value: "", text: "Automatic camera"}));
  const picker = el("label", {class: "field", hidden: true}, el("span", {text: "Camera"}), camera);
  const cardPosition = el("select", {}, el("option", {value: "auto", text: "Fit camera frame"}),
    el("option", {value: "upright", text: "Upright"}), el("option", {value: "sideways", text: "Sideways"}));
  const positionField = el("label", {class: "field", hidden: true}, el("span", {text: "Card position"}), cardPosition);
  const video = el("video", {muted: true, autoplay: true, playsinline: true, "aria-label": "Live card preview"});
  video.muted = true;
  const guide = el("span", {class: "col-scan-live-guide", "aria-hidden": "true"});
  const polygon = svgEl("polygon", {"vector-effect": "non-scaling-stroke"});
  const outline = svgEl("svg", {class: "col-scan-detected-outline", viewBox: "0 0 1000 1000",
    preserveAspectRatio: "none", "aria-hidden": "true", hidden: true}, polygon);
  const snap = el("span", {class: "col-scan-live-snap", hidden: true, "aria-hidden": "true", text: "✓ Captured"});
  const glare = colScanGlareOverlay();
  const preview = el("div", {class: "col-scan-live-frame", hidden: true}, video, guide, outline, glare.element, snap);
  const cues = colScanCues({frame: preview, guide, snap});
  const placement = el("p", {class: "sub", hidden: true});
  const status = el("p", {class: "col-scan-live-status", role: "status", "aria-atomic": "true"});
  const previewSlot = el("div", {class: "col-scan-camera-preview"}, preview);
  const settings = el("button", {type: "button", class: "btn col-scan-camera-settings",
    text: "Settings", "aria-label": "Camera settings", "aria-expanded": "false"});
  const hud = retry ? null : colScanHudActions({settings, isHere: () => Boolean(run?.playing && here()),
    getTrack: () => run?.track, onUnlock: () => feedback.unlock?.()});
  const back = el("button", {type: "button", class: "btn col-scan-settings-back", text: "Back to camera", hidden: true});
  const settingsPanel = el("div", {class: "col-scan-camera-preferences"}, back, placement, picker, positionField, manualOption);
  const {cameraView, modeSlot, targetSlot, tray, ambient} = colScanCameraChrome(
    retry, status, previewSlot, shutter, settings, end, hud?.element, footer ? null : cues.printingCue);
  hud?.bindGestureUnlock(cameraView);
  if (!retry) tray.append(emptyGuide);
  const root = el("section", {class: "col-scan-live" + (retry ? "" : " col-scan-main-camera"), "aria-label": "Live camera"},
    start, cameraView, settingsPanel);
  const devices = navigator.mediaDevices;
  let run = null, presentation = 0;
  const attached = () => root.isConnected && !document.hidden;
  const here = () => attached() && isCurrent();
  const current = session => run === session && here();
  const debug = retry ? null : colScanDebug({space, current: () => here() && !run?.pause?.cancelRetake, ownerCurrent: () => attached() && recordingOwner(), onStart() {
    closeSettings();
    debug.event("session", {mode: scanMode, pageRevision: PAGE_WEB_REVISION,
      serverRevision: state.status?.build?.web_revision, runningCommit: state.status?.build?.running_commit});
    if (run) debug.event("camera", {instruction, state: status.dataset.state, queue: run.queue.length,
      auto: Boolean(run.detector), ...cameraInfo(run)});
    debug.snapshot(run?.detector);
    if (!run) begin();
  }, onChange(phase) {
    const label = {recording: "Recording…", finishing: "Finishing recording…", ready: "Recording ready", idle: "Settings"}[phase];
    if (phase === "idle") delete settings.dataset.diagnostic;
    else settings.dataset.diagnostic = phase;
    settings.setAttribute("aria-label", "Camera settings" + (phase === "idle" ? "" : " · " + label));
  }});
  if (debug) settingsPanel.append(debug.element);
  function cameraInfo(session) {
    const camera = session.track?.getSettings?.() || {};
    return {videoWidth: video.videoWidth, videoHeight: video.videoHeight, crop: session.crop,
      frameRate: camera.frameRate, facingMode: camera.facingMode, focusMode: camera.focusMode};
  }
  function sampleGuide(session, crop, state, outlineInput) {
    if (!debug?.active) return;
    debug.sample({background: session.detector?.atBackground === true, state,
      crop, videoWidth: session.w, videoHeight: session.h, outline: session.outline?.visible || null}, () => {
      const canvas = session.debugCanvas ||= document.createElement("canvas");
      canvas.width = 320; canvas.height = Math.round(320 * 88 / 63);
      colLiveDrawCard(canvas.getContext("2d"), video, crop, canvas.width, canvas.height);
      return canvas.toDataURL("image/jpeg", .8);
    }, outlineInput);
  }
  function interruptDetector(session, action = "interrupt", capturedScene, capturedPatch) {
    session.cameraHint = session.textIssue = null;
    if (!session.detector) return;
    if (action === "latch") session.detector.latch(capturedScene, capturedPatch);
    else session.detector.interrupt();
    // Repeated waiting ticks can only interrupt once until another frame advances.
    if (debug?.active && (action === "latch" || !session.debugInterrupted))
      debug.motion(action, capturedScene ? {capturedScene: colScanLuma64(capturedScene), capturedPatch: colScanLuma64(capturedPatch)} : {});
    session.debugInterrupted = true;
  }
  let instruction = "";
  function say(words = instruction, state = (words === instruction ? status.dataset.state : "")) {
    const offerEmpty = state === "captured" && !retry && run?.detector?.latched && !run.pause &&
      performance.now() - run.lastCapture >= 2000 && !shutter.disabled;
    if (!offerEmpty && !emptyGuide.hidden) focusStop(emptyGuide);
    emptyGuide.hidden = !offerEmpty;
    if (debug?.active && (words !== instruction || state !== status.dataset.state))
      debug.event("instruction", {words, state});
    instruction = words;
    if (status.dataset.state !== state) status.dataset.state = state || "";
    const count = run?.queue.length || 0;
    const progress = count && !retry && !run.draining ? " 1 processing" + (count > 1 ? ` · ${count - 1} queued.` : ".") : "";
    if (status.textContent !== words + progress) status.textContent = words + progress;
  }
  const unsupported = window.isSecureContext === false
    ? "Live camera needs HTTPS or localhost. You can still take a photo."
    : !devices?.getUserMedia ? "Live camera is unavailable in this browser. You can still take a photo." : "";

  function clearOutline(session) {
    glare.clear();
    cues.clearPrinting();
    session.outline?.interrupt();
    outline.setAttribute("hidden", "");
    polygon.removeAttribute("points");
    delete outline.dataset.state;
  }

  function trackOutline(session, crop, now, blocked) {
    if (!session.outline) return;
    try {
      session.outlineCanvas ||= document.createElement("canvas");
      let input;
      const observe = debug?.active ? (luma, width, height, corners, region) => {
        input = {luma, width, height, corners, region};
      } : null;
      const quad = session.detector?.atBackground ? null : colOutlineFrame(session.outlineCanvas, video, crop, observe);
      const visible = !blocked && session.outline.update(quad, now, feedback.detected);
      if (visible) {
        polygon.setAttribute("points", visible.map(([x, y]) => Math.round(x*1000) + "," + Math.round(y*1000)).join(" "));
        // A reading for a previously queued card never changes the outline on the live preview.
        outline.dataset.state = "detected";
        outline.removeAttribute("hidden");
      } else {
        outline.setAttribute("hidden", "");
        outline.dataset.state = "detected";
      }
      // Map normalized video coordinates into the upright 40×56 motion guide.
      // The preview can see a rim just outside the guide; keep that position.
      const guideCorners = quad?.map(([x, y]) => {
        const u = (x * video.videoWidth - crop.x) / crop.width, v = (y * video.videoHeight - crop.y) / crop.height;
        return [(crop.sideways ? 1 - v : u) * COL_LIVE_WIDTH, (crop.sideways ? u : v) * COL_LIVE_HEIGHT];
      }) || null;
      return {input, guideCorners, quad};
    } catch (_) {
      // Capture can still work if the optional low-resolution preview analysis fails.
      clearOutline(session);
      session.outline = null;
    }
  }

  function releaseCamera(session) {
    feedback.closeLatest?.();
    closeSettings(false);
    if (ambient) ambient.width = 0;
    session.track?.removeEventListener("ended", session.ended);
    if (session.lease) session.lease.release();
    else colLiveRelease(session.stream);
    session.stream = null;
    if (session.frameCallback != null) video.cancelVideoFrameCallback?.(session.frameCallback);
    video.srcObject = null;
    if (session.sample._down) session.sample._down.width = 0;
    if (session.outlineCanvas?._down) session.outlineCanvas._down.width = 0;
    session.sample.width = session.still.width = 0;
    if (session.alternateStill) session.alternateStill.width = 0;
    if (session.qualityCanvas) session.qualityCanvas.width = 0;
    clearOutline(session);
    if (session.outlineCanvas) session.outlineCanvas.width = 0;
    session.best = session.second = null;
    hud?.setActive(false);
    cues.reset();
    feedback.attachCues?.(null);
    end.hidden = shutter.hidden = emptyGuide.hidden = preview.hidden = picker.hidden = true;
    placement.hidden = positionField.hidden = manualOption.hidden = true;
  }

  function closeSettings(focus = true) {
    if (back.hidden) return false;
    back.hidden = true;
    root.classList.remove("col-scan-show-settings");
    cameraView.inert = false;
    settings.setAttribute("aria-expanded", "false");
    // Rotation can return to the wide layout, where the settings are already inline.
    if (focus) (settings.checkVisibility?.() === false ? end : settings).focus({preventScroll: true});
    if (focus) onChange?.();
    return true;
  }
  settings.addEventListener("click", () => {
    if (!run?.playing || !here()) return;
    interruptDetector(run);
    run.detectionState = null; run.best = run.second = null;
    clearOutline(run);
    cameraView.inert = true;
    settings.setAttribute("aria-expanded", "true");
    root.classList.add("col-scan-show-settings");
    back.hidden = false; back.focus({preventScroll: true});
  });
  back.addEventListener("click", () => closeSettings());
  settingsPanel.addEventListener("keydown", event => {
    if (event.key === "Escape" && closeSettings()) { event.preventDefault(); event.stopPropagation(); }
  });

  function stop(reason = "Camera stopped.", finished) {
    const session = run;
    if (!session) { if (!root.isConnected) hud?.dispose(); return; }
    debug?.stop(reason);
    const restoreFocus = here() && (root.contains(document.activeElement) || session.returnFocus);
    run = null;
    session.pause?.cancel();
    clearInterval(session.timer);
    window.removeEventListener("pagehide", session.leave);
    document.removeEventListener("visibilitychange", session.visibility);
    releaseCamera(session);
    if (!root.isConnected) hud?.dispose();
    const remaining = session.queue.map(item => item.label);
    const finishes = session.queue.map(item => item.stackFinish);
    for (const item of session.queue) item.cancelEncoding();
    session.queue.length = 0;
    start.hidden = false; camera.disabled = false;
    if (remaining.length) {
      interrupted(remaining, finishes);
      say(reason + " Interrupted captures need checking.");
    } else say(reason);
    onChange?.();
    if (here() && !remaining.length && finished?.()) return;
    if (restoreFocus && here()) start.focus();
  }

  function geometry(session, now, closeup = footer) {
    const w = video.videoWidth, h = video.videoHeight;
    if (!w || !h) return null;
    const sideways = !closeup && (cardPosition.value === "sideways" || (cardPosition.value !== "upright" && w > h));
    if (session.w !== w || session.h !== h || session.crop?.sideways !== sideways) {
      clearOutline(session);
      session.w = w; session.h = h;
      session.cameraHint = session.textIssue = null;
      session.crop = closeup ? colScanFooterCrop(w, h) : colScanLiveCrop(w, h, sideways);
      if (debug?.active && session === run) debug.event("camera-geometry", cameraInfo(session));
      placement.textContent = closeup ? "Bring the bottom of the card close enough to fill the guide. Keep the text left to right and move back slightly if it blurs."
        : sideways ? "Fill the guide with the top of the card pointing left."
        : "Fill the guide with the card upright.";
      placement.hidden = false;
      positionField.hidden = closeup;
      preview.style.setProperty("--col-live-ratio", String(w / h));
      const c = session.crop;
      // On short phones the preview can crop empty space outside the guide.
      preview.style.setProperty("--col-live-view-height", String(Math.min(1, c.height / h + .08)));
      preview.style.setProperty("--col-live-view-width", String(Math.min(1, c.width / w + .05)));
      if (ambient) { ambient.width = 32; ambient.height = Math.max(1, Math.round(32 * h / w)); }
      guide.style.left = (100 * c.x / w) + "%"; guide.style.top = (100 * c.y / h) + "%";
      guide.style.width = (100 * c.width / w) + "%"; guide.style.height = (100 * c.height / h) + "%";
      if (session.detector) {
        // Rotation invalidates the old background. A card already counted
        // before the turn still has to leave before it can count again.
        const held = session.detector.latched || session.waitForRemoval;
        session.detector.reset();
        if (debug?.active) debug.motion("reset", {autoStart: true}, now);
        if (held) interruptDetector(session, "latch");
        session.waitForRemoval = false;
        session.signalReady = true;
        session.detectionState = null;
        session.best = session.second = null;
      }
    }
    return session.crop;
  }

  function frameReady(session) {
    return session.playing && session.track.readyState === "live" && !session.track.muted
      && !video.paused && video.readyState >= video.HAVE_CURRENT_DATA && video.videoWidth > 0 && video.videoHeight > 0;
  }

  // The UI heartbeat runs even on a frozen camera. Only an actual video frame can
  // contribute to a burst or prove the guide was cleared between identical copies.
  function watchFrames(session) {
    if (!video.requestVideoFrameCallback) return;
    const presented = (_, metadata) => {
      if (run !== session || !session.stream) return;
      session.presentedFrame = metadata.presentedFrames;
      session.frameCallback = video.requestVideoFrameCallback(presented);
    };
    session.frameCallback = video.requestVideoFrameCallback(presented);
  }

  function frameStamp(session) {
    if (session.frameCallback != null) return session.presentedFrame;
    const quality = video.getVideoPlaybackQuality?.();
    if (quality?.totalVideoFrames) return quality.totalVideoFrames - quality.droppedVideoFrames;
    return video.webkitDecodedFrameCount || video.currentTime;
  }

  function focusStop(...controls) {
    if (controls.includes(document.activeElement)) end.focus({preventScroll: true});
  }

  function captureWait(session) {
    const count = session.queue.length;
    const processing = "Hold the next card. Wait for the current captures to finish processing.";
    if (session.pause || count >= (retry ? 1 : COL_LIVE_QUEUE)) return processing;
    // Encoding happens asynchronously. Reserve room for the largest supported JPEG
    // from each frame until its actual base64 size is known, including the active read.
    const used = session.queue.reduce((total, item) => total + item.bytes, 0);
    const next = session.detector && !retry ? 2 : 1;
    if (used + next * COL_SCAN_IMAGE_CHARS > COL_LIVE_QUEUE_BYTES) return processing;
    const reservedPhotoBytes = session.queue.reduce((total, item) => total + item.reviewBytes, 0);
    if (canCapture(count, reservedPhotoBytes)) return "";
    return captureWaitReason?.(count, reservedPhotoBytes) || (count ? processing : "Check the waiting cards to continue scanning.");
  }

  function finishing(session) {
    say(`${session.draining} Reading ${plural(session.queue.length, "remaining card")}… You can cancel the batch.`);
  }

  function finishCamera(reason, finished) {
    if (!run || !here()) return;
    run.pause?.cancelRetake?.();
    if (!run.queue.length) { stop(reason, finished); return; }
    if (run.draining) return;
    run.draining = reason;
    run.finished = finished;
    run.returnFocus = root.contains(document.activeElement);
    releaseCamera(run);
    finishing(run);
    onChange?.();
  }

  /** An explicitly withdrawn presentation frees its slot immediately. Keep the detector
   * latched so the same physical card still in the guide cannot reappear as a new copy. */
  function withdraw(source) {
    const session = run;
    if (!session || !here()) return false;
    const index = session.queue.findIndex(item => item.label === source);
    if (index < 0) return false;
    debug?.error(source, {stage: "withdraw", message: "Capture withdrawn."});
    const [item] = session.queue.splice(index, 1);
    item.cancelEncoding();
    onChange?.(); // Abort an in-flight request once its presentation has left the queue.
    if (session.draining && session.queue.length) finishing(session);
    else say();
    return true;
  }

  async function readQueue(session) {
    if (session.reading) return;
    session.reading = true;
    const valid = () => current(session);
    try {
      while (valid() && session.queue.length && !session.pause && feedback.latestToggle?.getAttribute("aria-expanded") !== "true") {
        const item = session.queue[0], label = item.label;
        const ownsRead = () => valid() && session.queue[0] === item;
        session.inFlight = true;
        const [best, alternate] = await item.images;
        if (!ownsRead()) { session.inFlight = false; continue; }
        if (best || alternate) {
          try {
            const result = await submit(best || alternate, ownsRead, label, best ? alternate : null, item.stackFinish);
            if (result === "failed" && ownsRead()) {
              debug?.error(label, {stage: "submit", message: "The read did not complete."});
              interrupted([label], [item.stackFinish]);
            }
          } catch (error) {
            // A reader can fail after staging its result. The owner checks whether
            // this presentation already settled before adding a review entry.
            if (ownsRead()) {
              debug?.error(label, {stage: "submit", message: error?.message});
              interrupted([label], [item.stackFinish]);
            }
          }
        } else {
          debug?.error(label, {stage: "encode", message: "Both camera images failed to encode."});
          captureError(label, "The camera image could not be encoded. Identify this card or scan it again.", item.stackFinish);
        }
        session.inFlight = false;
        if (!ownsRead()) continue;
        session.queue.shift();
        onSettled?.(label);
        onChange?.();
        if (session.draining && session.queue.length) finishing(session);
        else say();
      }
    } finally {
      session.inFlight = session.reading = false;
      if (run === session && (!valid() || (session.draining && !session.queue.length))) stop(session.draining || undefined, session.finished);
      else session.pause?.ready();
    }
  }

  function capture(session, method) {
    glare.clear();
    cues.clearPrinting();
    // toBlob snapshots this call's pixels before the still canvas is reused for the next card.
    const label = retry ? (footer ? "Collector close-up" : "Card retry") : "Live card " + (++presentation);
    if (debug?.active) debug.capture(label, {method, videoWidth: video.videoWidth, videoHeight: video.videoHeight,
      crop: session.best?.crop ?? session.crop, outline: session.best ? session.best.outline : session.outline?.visible,
      alternateCrop: session.second?.crop, alternateOutline: session.second?.outline,
      imageWidth: session.still.width, imageHeight: session.still.height,
      primaryQuality: session.best?.score, alternateQuality: session.second?.score, queuedAhead: session.queue.length});
    const {best, alternate} = encodePresentation(session, !retry, retry ? COL_SCAN_QUALITY : COL_LIVE_QUALITY);
    const item = {label, stackFinish: getStackFinish?.(), bytes: COL_SCAN_IMAGE_CHARS * (alternate ? 2 : 1), reviewBytes: COL_SCAN_IMAGE_CHARS};
    item.images = new Promise(resolve => {
      item.cancelEncoding = () => resolve([]);
      Promise.all([best, alternate]).then(images => {
        debug?.images(label, images[0] || images[1], images[0] && images[1]);
        item.bytes = (images[0]?.length || 0) + (images[1]?.length || 0);
        item.reviewBytes = Math.max(images[0]?.length || 0, images[1]?.length || 0);
        resolve(images);
      });
    });
    session.queue.push(item);
    session.heldSource = label;
    session.lastCapture = performance.now();
    session.rearmAfterRetry = false;
    if (session.outline?.visible) outline.dataset.state = "captured";
    focusStop(camera);
    camera.disabled = shutter.disabled = true;
    colScanSetData(guide, "state", "captured");
    cues.showSnap();
    onCapture?.(label);
    if (!feedback.attachCues) cues.pulse("capture");
    feedback.capture(label);
    say(retry ? label + " captured." : "Captured. Move the card out.", "captured");
    readQueue(session);
  }

  function tick(session) {
    if (run !== session) return;
    if (!snap.hidden && performance.now() - session.lastCapture >= 550) cues.clearSnap();
    if (session.pause) {
      if (session.pause.current()) { session.pause.observe?.(); return; }
      session.pause.cancel();
    }
    if (!here()) { stop(); return; }
    if (!session.playing || session.draining) return;
    if (session.track.readyState === "ended") { session.ended(); return; }
    camera.disabled = session.reading;
    if (!back.hidden) return;
    if (feedback.latestToggle?.getAttribute("aria-expanded") === "true") {
      glare.clear();
      cues.clearPrinting();
      cues.clearSnap();
      guide.dataset.state = "paused";
      say("Scanning paused. Close the card controls to continue.", "paused");
      return;
    }
    if (!frameReady(session)) {
      // A stalled or muted stream cannot prove that the card was removed.
      interruptDetector(session);
      session.detectionState = null;
      clearOutline(session);
      guide.dataset.state = "waiting";
      focusStop(shutter);
      shutter.disabled = true;
      say("Waiting for a camera image. If it stays blank, restart the camera or take a photo.");
      return;
    }
    const now = performance.now(), stamp = frameStamp(session);
    const fresh = stamp != null && stamp !== session.lastFrame;
    if (now - session.lastFrameAt > 1200) {
      // Timers can pause too. A fresh frame after a gap starts a new observation.
      interruptDetector(session);
      session.detectionState = null;
      clearOutline(session);
      if (!fresh) {
        guide.dataset.state = "waiting";
        shutter.disabled = true;
        say("Waiting for a new camera frame. If the preview stays frozen, restart the camera.");
        return;
      }
    }
    if (fresh) { session.lastFrame = stamp; session.lastFrameAt = now; }
    try {
      const crop = geometry(session, now);
      if (ambient && fresh && (session.ambientAt == null || now - session.ambientAt >= 250)) {
        session.ambientAt = now;
        ambient.getContext("2d")?.drawImage(video, 0, 0, ambient.width, ambient.height);
      }
      const wait = captureWait(session);
      shutter.disabled = Boolean(wait) || now - session.lastCapture < 350;
      let frame, outlineRead = false, observation, glareRegions, frameQuality, frameQuad, frameIssue;
      function observeGuide() {
        if (!outlineRead) { observation = trackOutline(session, crop, now, wait); outlineRead = true; }
        return observation?.guideCorners;
      }
      // Even with a full queue, keep watching for the previous card to leave the guide.
      if (session.detector && fresh && (!wait || session.detector.latched)) {
        frame = colLiveSample(session.sample, video, crop);
        session.textIssue = null;
        session.detectionState = session.detector.advance(frame, now, observeGuide, motionCorners => {
          observeGuide();
          // The motion detector can reject the preview's rim and locate the card
          // elsewhere. Score the same object that actually qualified for capture.
          const usePreview = !motionCorners || motionCorners === observation?.guideCorners;
          const quad = usePreview ? observation?.quad : motionCorners.map(([x, y]) => {
            const u = x / COL_LIVE_WIDTH, v = y / COL_LIVE_HEIGHT;
            return [(crop.x + (crop.sideways ? v : u) * crop.width) / video.videoWidth,
              (crop.y + (crop.sideways ? 1-u : v) * crop.height) / video.videoHeight];
          });
          ({quality: frameQuality, glareRegions, frameIssue} = colLiveObserveSteadyFrame(session, video, crop, frame, quad));
          frameQuad = quad;
          return session.textIssue;
        });
        session.debugInterrupted = false;
        if (debug?.active) {
          // The preview also measures the outline on removal frames where the
          // current detector skips it. Retain that same measurement for replay.
          if (!wait) observeGuide();
          debug.motion("frame", {luma: colScanLuma64(frame), state: session.detectionState,
            guideCorners: observation?.guideCorners, textIssue: session.textIssue || undefined,
            ...(frameIssue && frameIssue !== session.textIssue ? {frameIssue} : {})}, now);
        }
      }
      const label = !retry && session.detector?.latched ? "Capture next card" : captureText;
      if (shutter.textContent !== label) {
        shutter.textContent = label;
        if (label !== captureText) shutter.title = "Use this if you have already placed a different card in the corners.";
        else shutter.removeAttribute("title");
      }
      shutter.classList.toggle("col-scan-next-card", !retry && Boolean(session.detector?.latched));
      const stalled = session.detector?.latched && now - session.lastCapture >= 2000;
      const hint = session.cameraHint;
      const struggling = !wait && !session.detector?.latched && hint?.shown && hint.shown === hint.candidate &&
        now - hint.since >= 2000;
      const hideShutter = !retry && !manual.checked && !stalled && !struggling;
      if (hideShutter && !shutter.hidden) focusStop(shutter);
      shutter.hidden = hideShutter;
      if (wait) {
        if (!session.detector?.latched) interruptDetector(session);
        if (session.detector) session.signalReady = true;
        session.detectionState = null;
        clearOutline(session);
        if (fresh) sampleGuide(session, crop, "blocked");
        guide.dataset.state = "waiting";
        say(wait);
        return;
      }
      if (fresh) {
        observeGuide();
        if (session.detector) {
          if (!session.detector.latched) hud?.observeLight?.(frame);
          glare.observe(session.detectionState === "steady" ? glareRegions : []);
          if (session.detectionState === "steady" && frameQuad) cues.observePrinting(frameQuad, frameQuality, session.nameOnly);
          else if (session.detectionState === "align" && observation?.quad) cues.observePrinting(observation.quad, null, session.nameOnly);
          else cues.clearPrinting();
        }
        sampleGuide(session, crop, session.detectionState || "manual", observation?.input);
      }
      if (footer || retry === "tilt") {
        if (fresh && !footer) colScanObserveRetryHint(session, video, crop, observation, now, glare, cues);
        if (!shutter.disabled) {
          guide.dataset.state = "waiting";
          say(glare.words || session.cameraHint?.shown || "When the text is sharp, tap " + captureText + ".");
        }
        return;
      }
      const state = session.detectionState;
      if (!state) return;
      if (state === "capture") {
        session.signalReady = true; session.detectionState = "clear";
        capture(session, "auto"); return;
      }
      const ready = state === "waiting" && !shutter.disabled;
      const prompt = colScanMovementPrompt(session, state, ready, retry, now, frame, observation?.guideCorners);
      const viewState = glare.words && !ready ? "glare" : prompt.state;
      colScanSetData(guide, "state", cues.guideState ? cues.guideState(viewState) : viewState);
      if (ready) cues.clearSnap();
      say(glare.words || prompt.words, viewState);
      if (session.signalReady && prompt.state === "ready") {
        session.signalReady = false;
        if (!feedback.attachCues) cues.pulse("ready");
        feedback.ready?.();
      }
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  }

  async function showDevices(session) {
    if (!devices.enumerateDevices) return;
    try {
      const cameras = (await devices.enumerateDevices()).filter(d => d.kind === "videoinput" && d.deviceId);
      if (!current(session) || session.draining) return;
      const chosen = session.track.getSettings?.().deviceId;
      clear(camera).append(el("option", {value: "", text: "Automatic camera"}));
      cameras.forEach((d, i) => camera.append(el("option", {value: d.deviceId, text: d.label || ("Camera " + (i + 1))})));
      camera.value = cameras.some(d => d.deviceId === chosen) ? chosen : "";
      picker.hidden = cameras.length < 2;
    } catch (_) { /* Browsers can grant video while withholding device enumeration. */ }
  }

  async function begin(waitForRemoval = false) {
    if (run || !here()) return;
    if (unsupported || !canScan()) {
      debug?.stop(unsupported || captureWaitReason?.(0, 0) || "The scanner is busy. Finish the current review first.");
      return;
    }
    const session = {playing: false, reading: false, lastCapture: -Infinity, queue: [], sample: document.createElement("canvas"),
      still: document.createElement("canvas"), outline: footer ? null : new ColScanOutline(), stream: null,
      detector: footer || retry === "tilt" ? null : new ColScanLiveDetector(), nameOnly: scanMode === "deck" && !retry, waitForRemoval};
    run = session;
    session.sample.width = COL_LIVE_WIDTH; session.sample.height = COL_LIVE_HEIGHT;
    session.leave = () => { if (run === session) stop("Camera stopped."); };
    session.visibility = () => { if (document.hidden) session.leave(); };
    session.ended = () => {
      if (run !== session) return;
      camera.value = "";
      finishCamera("The camera disconnected. Start the camera again or take a photo.");
    };
    window.addEventListener("pagehide", session.leave);
    document.addEventListener("visibilitychange", session.visibility);
    start.hidden = true; end.hidden = false;
    end.focus();
    guide.dataset.state = "waiting"; say("Opening the camera…");
    session.timer = setInterval(() => tick(session), 90);
    feedback.attachCues?.(cues); feedback.unlock?.(); onChange?.();
    try {
      if (!current(session)) { if (run === session) stop(); return; }
      const selection = camera.value ? {deviceId: {exact: camera.value}} : {facingMode: {ideal: "environment"}};
      // Preserve collector text on a 4K webcam or phone. The detector samples only a tiny guide.
      const constraints = {audio: false, video: {...selection,
        width: {ideal: 3840}, height: {ideal: 2160}, frameRate: {ideal: 30, min: 15}, focusMode: {ideal: "continuous"}}};
      if (acquireCamera) session.lease = acquireCamera(devices, constraints);
      const stream = await (session.lease?.promise || devices.getUserMedia(constraints));
      if (!current(session)) {
        if (session.lease) session.lease.release();
        else colLiveRelease(stream);
        if (run === session) stop();
        return;
      }
      session.stream = stream;
      session.track = stream.getVideoTracks().find(track => track.readyState === "live");
      if (!session.track) { session.ended(); return; }
      session.track.addEventListener("ended", session.ended);
      video.srcObject = stream; preview.hidden = false;
      await video.play();
      if (!current(session)) { if (run === session) stop(); return; }
      session.playing = true;
      if (!retry) colScanWarmScanner(space);
      feedback.unlock?.();
      hud?.setActive(true, session.track);
      say(footer ? "Line up the collector text." : "Opening the viewfinder…", "waiting");
      session.lastFrameAt = performance.now();
      watchFrames(session);
      shutter.hidden = !retry && !manual.checked;
      manualOption.hidden = Boolean(retry); shutter.disabled = true;
      tick(session);
      onStart?.(); showDevices(session);
      const body = root.closest(".sheet-body");
      if (body && root.getBoundingClientRect().top < body.getBoundingClientRect().top)
        root.scrollIntoView({block: "start"});
    } catch (error) {
      if (run === session) {
        if (error?.name !== "NotAllowedError") camera.value = "";
        stop(error?.name === "NotAllowedError"
          ? "Camera access was declined. Allow it in your browser or take a photo."
          : "The camera couldn't be opened. Check that it is connected and available, or take a photo.");
      }
    }
  }

  start.addEventListener("click", () => begin());
  end.addEventListener("click", () => finishCamera("Camera stopped.", onBatchStopped));
  camera.addEventListener("change", () => {
    if (!run || run.reading || run.pause || !here()) return;
    const held = Boolean(run.detector?.latched);
    stop();
    begin(held);
  });
  cardPosition.addEventListener("change", () => { if (run) tick(run); });
  manual.addEventListener("change", () => { if (run) tick(run); });
  function manualFrameAvailable() {
    return run && !run.draining && !shutter.hidden && back.hidden && feedback.latestToggle?.getAttribute("aria-expanded") !== "true"
      && here() && frameReady(run) && !captureWait(run)
      && performance.now() - run.lastCapture >= 350 && performance.now() - run.lastFrameAt <= 1200;
  }
  emptyGuide.addEventListener("click", () => {
    if (emptyGuide.hidden || retry || !manualFrameAvailable() || !run.detector?.latched ||
        performance.now() - run.lastCapture < 2000) return;
    try {
      const frame = colLiveSample(run.sample, video, geometry(run));
      run.detector.reset(frame, true, true);
      if (debug?.active) debug.motion("reset", {luma: colScanLuma64(frame), autoStart: true, confirmedEmpty: true});
      run.best = run.second = null;
      run.rearmAfterRetry = false; run.signalReady = true; run.detectionState = "waiting";
      clearOutline(run); tick(run);
    } catch (_) { say("Couldn't read the empty guide. Try again when the camera image is steady."); }
  });
  shutter.addEventListener("click", () => {
    if (!manualFrameAvailable()) return;
    try {
      const crop = geometry(run);
      run.best = colLiveShutterCrop(run.outline && (run.outlineCanvas ||= document.createElement("canvas")), video, crop);
      run.second = null;
      colLiveKeepStill(run.still, video, run.best.crop, retry ? COL_SCAN_SIDE : COL_LIVE_SIDE);
      if (run.detector) {
        let capturedScene, capturedPatch;
        try {
          const frame = colLiveSample(run.sample, video, crop);
          capturedScene = colLiveTiles(frame);
          capturedPatch = colLiveCardPatch(frame);
        }
        catch (_) { /* The captured still can be submitted without a motion signature. */ }
        interruptDetector(run, "latch", capturedScene, capturedPatch);
        run.signalReady = true; run.detectionState = "clear";
      }
      capture(run, "manual");
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  });
  if (unsupported) { start.disabled = true; say(unsupported); }
  /** Let the active read finish, then park later captures while the collector checks one copy. */
  function pauseForRetry(ownerCurrent, borrowCamera = true) {
    const session = run;
    if (!session) return null;
    if (!session.stream && !session.queue.length) { stop(); return null; }
    const heldAtPause = session.detector?.latched;
    return new Promise(resolve => {
      function resume() {
        pause.cancelRetake?.(false);
        if (run !== session || session.pause !== pause) return;
        session.pause = null;
        // A retry can put another copy in the guide. Reviewing the batch alone preserves its last observed state.
        if (session.detector) {
          const removalDuringRetake = heldAtPause && !session.detector.latched;
          if (pause.captured) {
            session.rearmAfterRetry = true;
            session.heldSource = pause.captured.source;
            session.lastCapture = pause.captured.at;
          }
          interruptDetector(session, pause.captured ? "latch" : "interrupt", pause.captured?.scene, pause.captured?.patch);
          // The inline retake observes removal while regular motion recording is paused.
          if (removalDuringRetake && debug?.active) debug.snapshot(session.detector);
          session.signalReady = true;
          session.detectionState = session.detector.latched ? "clear" : null;
        }
        // Returning from review can immediately open a retry for that copy. Allow the
        // replacement pause to take ownership before resuming the rest of the queue.
        Promise.resolve().then(() => {
          if (!current(session) || session.pause) return;
          if (session.queue.length) readQueue(session);
          else if (session.draining) stop(session.draining, session.finished);
        });
      }
      let loanResolved = false;
      const pause = {current: ownerCurrent, cancel() { pause.cancelRetake?.(); resume(); if (!loanResolved) { loanResolved = true; resolve(null); } }, ready() {
        if (!loanResolved && !session.inFlight) {
          loanResolved = true;
          resolve({get stream() { return run === session && session.track?.readyState === "live" ? session.stream : null; },
            resume,
            retake: borrowCamera && session.stream ? options => colScanInlineRetry(options, pause, {
              video, tray, guide, glare, cues, sample: session.sample, still: session.still, geometry, clearOutline, trackOutline,
              ready: () => run === session && !session.draining && frameReady(session),
              stamp: () => frameStamp(session), lastFrame: session.lastFrame, lastFrameAt: session.lastFrameAt,
              detector: session.detector,
              heldSource: session.detector?.latched ? session.heldSource || "Live card " + presentation : null,
              restore() { if (run === session && session.stream) geometry({}, performance.now()); }
            }) : null});
        }
      }};
      session.pause = pause;
      if (!emptyGuide.hidden) { focusStop(emptyGuide); emptyGuide.hidden = true; }
      clearOutline(session);
      cues.clearSnap();
      if (session.inFlight) say("Finishing the current card before review…");
      pause.ready();
    });
  }

  return {element: root, previewSlot, modeSlot, targetSlot, tray, settingsPanel, debug, cues, clearSnap: cues.clearSnap,
    start: begin, stop, dispose() { hud?.dispose(); }, closeSettings, withdraw, pauseForRetry,
    resumeReads() { if (run?.queue.length && !run.pause && current(run)) readQueue(run); },
    finish: finished => finishCamera("Camera stopped.", finished), finishQueued() {
    if (!run?.queue.length || !here()) return false;
    finishCamera("Camera stopped.");
    return true;
  }, refresh: () => { start.disabled = Boolean(unsupported) || !canScan(); },
    waiting(lastSettled) {
      const queue = run?.queue;
      return queue?.length ? queue.length - Number(queue[0].label === lastSettled) : 0;
    },
    get queuedSources() { return run?.queue.map(item => item.label) || []; },
    get holdingCard() { return Boolean(run?.detector?.latched); },
    get canReview() { return Boolean(run?.playing && !run.draining); },
    get active() { return Boolean(run); }, get draining() { return Boolean(run?.draining); }};
}
