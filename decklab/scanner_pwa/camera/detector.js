/* Detect a settled card in the camera guide and wait for that copy to leave.
 * Pure motion/outline state machine loaded before camera/live.js. */
"use strict";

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
        const detVal = colLiveDetail(frame);
        const sharpDrop = Boolean(this.outlineFirst && this.capturedDetail &&
          detVal <= Math.min(14, .72 * this.capturedDetail));
        const bareClear = Boolean(this.outlineFirst && this.capturedScene && sharpDrop && detVal <= 9.5 &&
          !(this.capturedPatch && colLivePatchVisible(frame, this.capturedPatch)) &&
          colLiveOtherScene(colLiveTiles(frame), this.capturedScene));
        if ((!lostGeometry && !this.previousCardMayHaveLeft(frame) && !returnedClear && !bareClear) ||
            ((needsReturn || (this.outlineFirst && !sharpDrop && colLiveMayBeOccupied(frame))) && !returned))
          this.surfaceSince = null;
        else {
          const seen = colLiveCardCorners(frame, measureGuide(), this.outlineFirst);
          const outlined = seen && (!this.outlineFirst || colLiveInGuide(seen));
          if (this.surfaceSince === null) {
            if (outlined) return "clear"; // Never start an unlatch timer while a card rim is still outlined.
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
