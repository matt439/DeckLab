/* Locate four card edges in a small upright camera sample. Coordinates come from the
 * current video frame; the alignment guide only limits the region to search.
 * Pure quad/edge geometry helpers live in outline-geom.js. */
"use strict";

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

/** Preserve broad features of a surface already seen between two captures.
 * The 4x4 averages tolerate refocusing that makes a tabletop grain look printed. */
function colLiveSurfaceSignature(frame) {
  const tiles = new Uint8Array(10 * 14);
  for (let top = 0; top < COL_LIVE_HEIGHT; top += 4) for (let left = 0; left < COL_LIVE_WIDTH; left += 4) {
    let sum = 0;
    for (let y = top; y < top + 4; y++)
      for (let x = left; x < left + 4; x++) sum += frame[y * COL_LIVE_WIDTH + x];
    tiles[top / 4 * 10 + left / 4] = Math.round(sum / 16);
  }
  return tiles;
}

function colLiveReturnedToSurface(frame, known) {
  if (!known) return false;
  const current = colLiveSurfaceSignature(frame);
  // Handheld framing can shift several tiles. Compare at least 70% of the
  // guide and require matching contrast as well as similar brightness.
  for (let dy = -3; dy <= 3; dy++) for (let dx = -2; dx <= 2; dx++) {
    const left = Math.max(0, -dx), right = Math.min(10, 10 - dx);
    const top = Math.max(0, -dy), bottom = Math.min(14, 14 - dy);
    const count = (right - left) * (bottom - top);
    if (count < .7 * known.length) continue;
    let a = 0, b = 0, aa = 0, bb = 0, ab = 0, diff = 0;
    for (let y = top; y < bottom; y++) for (let x = left; x < right; x++) {
      const v = current[y * 10 + x], w = known[(y + dy) * 10 + x + dx];
      a += v; b += w; aa += v*v; bb += w*w; ab += v*w;
      diff += Math.abs(v - w);
    }
    const varianceA = aa - a*a/count, varianceB = bb - b*b/count;
    const covariance = ab - a*b/count;
    const meanShift = Math.abs(a - b), diffEnergy = varianceA + varianceB - 2*covariance;
    const scale = Math.sqrt(Math.max(0, varianceA * varianceB));
    if (Math.min(varianceA, varianceB) >= 12*12*count &&
        ((meanShift <= 32 * count && covariance >= .90 * scale && diffEnergy <= 24*24*count) ||
         (meanShift <= 48 * count && covariance >= .92 * scale && diffEnergy <= 30*30*count))) return true;
    // A low-texture gradient-lit surface has too little variance for correlation
    // yet fails the flat-frame gate. Match it directly when both views stay smooth.
    if (Math.max(varianceA, varianceB) < 12*12*count && diff <= 10 * count &&
        Math.abs(a - b) <= 10 * count) return true;
  }
  return false;
}

/** Return the card to reading orientation on both the motion sample and the uploaded still. */
function colLiveDrawCard(context, video, crop, width, height) {
  if (crop.sideways) {
    // In the preview the title points left. Turn that edge into the top of the output.
    context.setTransform(0, 1, -1, 0, width, 0);
    context.drawImage(video, crop.x, crop.y, crop.width, crop.height, 0, 0, height, width);
    context.resetTransform();
  } else {
    context.drawImage(video, crop.x, crop.y, crop.width, crop.height, 0, 0, width, height);
  }
}

/** Rasterize only one upright sub-rectangle (x0, y0, w, h) from the video crop onto canvas. */
function colLiveDrawCardRegion(context, video, crop, width, height, x0, y0, w, h) {
  if (crop.sideways) {
    const sx = crop.x + y0 * crop.width / height, sw = h * crop.width / height;
    const sy = crop.y + (width - x0 - w) * crop.height / width, sh = w * crop.height / width;
    context.setTransform(0, 1, -1, 0, width, 0);
    context.drawImage(video, sx, sy, sw, sh, y0, width - x0 - w, h, w);
    context.resetTransform();
  } else {
    const sx = crop.x + x0 * crop.width / width, sw = w * crop.width / width;
    const sy = crop.y + y0 * crop.height / height, sh = h * crop.height / height;
    context.drawImage(video, sx, sy, sw, sh, x0, y0, w, h);
  }
}

/** Compare the interior in card coordinates when the rim tracks a moving hand.
 * Keep enough spatial detail to distinguish different cards with the same frame. */
function colLiveAlignedInterior(frame, corners) {
  const [tl, tr, br, bl] = corners, tiles = new Int16Array(8 * 10).fill(-1);
  let valid = 0, total = 0;
  for (let row = 0; row < 10; row++) {
    const sums = new Float64Array(8), counts = new Uint8Array(8);
    for (let sy = 0; sy < 3; sy++) {
      const v = .08 + .84 * (row + (sy + .5) / 3) / 10;
      const x0 = tl[0] + v*(bl[0]-tl[0]), y0 = tl[1] + v*(bl[1]-tl[1]);
      const dx = tr[0] + v*(br[0]-tr[0]) - x0, dy = tr[1] + v*(br[1]-tr[1]) - y0;
      for (let sample = 0; sample < 24; sample++) {
        const u = .08 + .84 * (sample + .5) / 24;
        const fx = x0 + u*dx, fy = y0 + u*dy;
        if (fx < 0 || fx > COL_LIVE_WIDTH - 1 || fy < 0 || fy > COL_LIVE_HEIGHT - 1) continue;
        const ix = Math.min(COL_LIVE_WIDTH - 2, Math.floor(fx));
        const iy = Math.min(COL_LIVE_HEIGHT - 2, Math.floor(fy));
        const wx = fx - ix, wy = fy - iy, at = iy * COL_LIVE_WIDTH + ix;
        const top = (1 - wx) * frame[at] + wx * frame[at + 1];
        const bot = (1 - wx) * frame[at + COL_LIVE_WIDTH] + wx * frame[at + COL_LIVE_WIDTH + 1];
        const col = Math.floor(sample / 3);
        sums[col] += (1 - wy) * top + wy * bot;
        counts[col]++;
      }
    }
    for (let col = 0; col < 8; col++) {
      if (counts[col] < 5) continue;
      const value = Math.round(sums[col] / counts[col]);
      tiles[row*8+col] = value;
      total += value;
      valid++;
    }
  }
  if (valid < 56) return null;
  const average = total / valid;
  let contrast = 0;
  for (let i = 0; i < tiles.length; i++) if (tiles[i] >= 0) contrast += Math.abs(tiles[i] - average);
  return contrast >= 10 * valid ? tiles : null;
}

function colLiveAlignedDifference(a, b) {
  const left = [], right = [];
  for (let i = 0; i < a.length; i++) {
    if (a[i] >= 0 && b[i] >= 0) { left.push(a[i]); right.push(b[i]); }
  }
  return left.length >= 56 ? colLiveDifference(left, right) : null;
}

/** Check whether a settling frame still shows the same card as a reference frame. */
function colLiveAnchorMatch(ref, refCorners, refGuideCorners, refTiles,
    frame, corners, guideCorners, tiles, outlineFirst, clearedScene) {
  const movement = colLiveDifference(frame, ref);
  if (movement.mean <= 6 && movement.fraction <= .12 && !clearedScene)
    return {ok: true, outline: false, corners, refCorners, tiles, refTiles};
  corners ??= colLiveCardCorners(frame, guideCorners, outlineFirst);
  if (corners && refCorners === undefined)
    refCorners = colLiveCardCorners(ref, refGuideCorners, outlineFirst);
  let ok = false;
  if (corners && refCorners) {
    // A low-resolution edge can snap between the rim and printed panel (moving
    // both corners on that side slightly) while the card itself stays steady.
    const offsets = corners.map(([x, y], i) => Math.hypot(x - refCorners[i][0], y - refCorners[i][1]));
    const maxOffset = Math.max(...offsets);
    ok = maxOffset <= 6.5 || (maxOffset <= 10 && offsets.filter(d => d <= 5).length >= 3);
  }
  if (ok) {
    refTiles ??= colLiveTiles(ref);
    tiles ??= colLiveTiles(frame);
    const coarse = colLiveDifference(refTiles, tiles);
    ok = (coarse.mean <= 8 && coarse.fraction <= .12) ||
      (coarse.mean <= 10 && coarse.fraction <= .18 && colLiveTileCorrelation(refTiles, tiles) >= .96);
    if (!ok) {
      const previous = colLiveAlignedInterior(ref, refCorners);
      const current = previous && colLiveAlignedInterior(frame, corners);
      const registered = current && colLiveAlignedDifference(previous, current);
      ok = Boolean(registered && registered.mean <= 7.5 && registered.fraction <= .10);
    }
  }
  return {ok, outline: ok, corners, refCorners, tiles, refTiles};
}

function colLiveInGuide(corners) {
  // A visible card can span the guide from top to bottom (or side to side)
  // while the wider camera search still sees its physical ends. Keep a
  // measured side crossing the guide, and reject a rim surrounding it entirely.
  const inside = (x,y) => x >= 0 && y >= 0 && x < COL_LIVE_WIDTH && y < COL_LIVE_HEIGHT;
  if (!corners.some(([x, y], i) => {
    const [nx, ny] = corners[(i + 1) % 4];
    return inside(x, y) || inside((x + nx) / 2, (y + ny) / 2);
  })) return false;
  // Compare the average directions of the horizontal and vertical sides.
  // A rotation preserves right angles. A strong shear can line up four edges
  // in a scene while compressing the collector text.
  const [a, b, c, d] = corners;
  const wx = b[0] - a[0] + c[0] - d[0], wy = b[1] - a[1] + c[1] - d[1];
  const hx = d[0] - a[0] + c[0] - b[0], hy = d[1] - a[1] + c[1] - b[1];
  const doubleWidth = Math.hypot(wx, wy);
  // Below half the guide width, a four-edge patch in the mat resembles a
  // distant card and the camera gets little detail for the title or footer.
  return doubleWidth >= COL_LIVE_WIDTH && Math.abs(wx * hx + wy * hy) <= .30 * doubleWidth * Math.hypot(hx, hy);
}

function colLiveTileCorrelation(a, b) {
  let sumA = 0, sumB = 0;
  for (let i = 0; i < a.length; i++) { sumA += a[i]; sumB += b[i]; }
  const meanA = sumA / a.length, meanB = sumB / b.length;
  let aa = 0, bb = 0, ab = 0;
  for (let i = 0; i < a.length; i++) {
    const x = a[i] - meanA, y = b[i] - meanB;
    aa += x * x; bb += y * y; ab += x * y;
  }
  return Math.min(aa, bb) >= a.length * 100 ? ab / Math.sqrt(aa * bb) : 0;
}

function colLiveSample(sample, video, crop, rawOut = null) {
  const sw = crop.sideways ? crop.height : crop.width;
  const sh = crop.sideways ? crop.width : crop.height;
  const luma = new Uint8Array(sample.width * sample.height);
  if (typeof sample.toDataURL === "function" && typeof document?.createElement === "function" && Math.max(sw / sample.width, sh / sample.height) > 3) {
    const scale = sample.width <= 64 ? 4 : 2;
    const dw = sample.width * scale, dh = sample.height * scale;
    const down = sample._down ||= document.createElement("canvas");
    if (down.width !== dw || down.height !== dh) { down.width = dw; down.height = dh; }
    const ctx = down.getContext("2d", {willReadFrequently: true});
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    colLiveDrawCard(ctx, video, crop, dw, dh);
    const rgba = ctx.getImageData(0, 0, dw, dh).data, area = scale * scale;
    if (rawOut) { rawOut.rgba = rgba; rawOut.dw = dw; rawOut.dh = dh; }
    for (let y = 0; y < sample.height; y++) {
      for (let x = 0; x < sample.width; x++) {
        let sum = 0;
        for (let sy = 0; sy < scale; sy++) {
          let k = ((y * scale + sy) * dw + x * scale) * 4;
          for (let sx = 0; sx < scale; sx++, k += 4) sum += 77 * rgba[k] + 150 * rgba[k + 1] + 29 * rgba[k + 2];
        }
        luma[y * sample.width + x] = sum / (256 * area);
      }
    }
    return luma;
  }
  const context = sample.getContext("2d", {willReadFrequently: true});
  colLiveDrawCard(context, video, crop, sample.width, sample.height);
  const rgba = context.getImageData(0, 0, sample.width, sample.height).data;
  for (let i = 0; i < luma.length; i++) {
    const k = i * 4;
    luma[i] = (77 * rgba[k] + 150 * rgba[k + 1] + 29 * rgba[k + 2]) >> 8;
  }
  return luma;
}

/** Area-average the upright motion guide crop from an already-readback outline RGBA buffer. */
function colLiveSubsampleRgba(rgba, dw, dh, region, crop, width, height) {
  let dx0, dxSpan, dy0, dySpan;
  if (region.sideways) {
    dx0 = ((region.y + region.height - crop.y - crop.height) / region.height) * dw;
    dxSpan = (crop.height / region.height) * dw;
    dy0 = ((crop.x - region.x) / region.width) * dh;
    dySpan = (crop.width / region.width) * dh;
  } else {
    dx0 = ((crop.x - region.x) / region.width) * dw;
    dxSpan = (crop.width / region.width) * dw;
    dy0 = ((crop.y - region.y) / region.height) * dh;
    dySpan = (crop.height / region.height) * dh;
  }
  const luma = new Uint8Array(width * height);
  for (let y = 0; y < height; y++) {
    const y0 = dy0 + (y / height) * dySpan, y1 = dy0 + ((y + 1) / height) * dySpan;
    const iy0 = Math.max(0, Math.floor(y0)), iy1 = Math.min(dh - 1, Math.ceil(y1) - 1);
    for (let x = 0; x < width; x++) {
      const x0 = dx0 + (x / width) * dxSpan, x1 = dx0 + ((x + 1) / width) * dxSpan;
      const ix0 = Math.max(0, Math.floor(x0)), ix1 = Math.min(dw - 1, Math.ceil(x1) - 1);
      let sum = 0, weight = 0;
      for (let sy = iy0; sy <= iy1; sy++) {
        const wy = Math.min(y1, sy + 1) - Math.max(y0, sy);
        if (wy <= 0) continue;
        for (let sx = ix0; sx <= ix1; sx++) {
          const wx = Math.min(x1, sx + 1) - Math.max(x0, sx);
          if (wx <= 0) continue;
          const w = wx * wy, k = (sy * dw + sx) * 4;
          sum += w * (77 * rgba[k] + 150 * rgba[k + 1] + 29 * rgba[k + 2]);
          weight += w;
        }
      }
      luma[y * width + x] = weight > 0 ? sum / (256 * weight) : 0;
    }
  }
  return luma;
}

/** Share one high-resolution GPU readback between the 100-wide outline search and 40x56 motion sample. */
function colOutlineFrameAndSample(canvas, sample, video, crop, observe) {
  const region = colOutlineRegion(video, crop);
  const sampleHeight = Math.round(100 * (region.sideways ? region.width / region.height : region.height / region.width));
  const rsw = region.sideways ? region.height : region.width;
  const rsh = region.sideways ? region.width : region.height;
  if (typeof canvas.toDataURL !== "function" || typeof document?.createElement !== "function" ||
      Math.max(rsw / 100, rsh / sampleHeight) <= 3 ||
      crop.x < region.x || crop.y < region.y ||
      crop.x + crop.width > region.x + region.width || crop.y + crop.height > region.y + region.height) {
    return null;
  }
  const probe = canvas.getContext?.("2d", {willReadFrequently: true});
  if (!probe || typeof probe.drawImage !== "function" || probe.drawImage.length < 3) return null;
  if (canvas.width !== 100) canvas.width = 100;
  if (canvas.height !== sampleHeight) canvas.height = sampleHeight;
  const raw = {};
  const outlineLuma = colLiveSample(canvas, video, region, raw);
  if (!raw.rgba) return null;
  const frame = colLiveSubsampleRgba(raw.rgba, raw.dw, raw.dh, region, crop, sample.width, sample.height);
  const quad = colOutlineCorners(outlineLuma, 100, sampleHeight);
  observe?.(outlineLuma, 100, sampleHeight, quad, region);
  return {frame, quad: colOutlineToVideo(quad, region, 100, sampleHeight, video)};
}

/** Convert an upright, bordered search region back into normalized video coordinates. */
function colOutlineFrame(canvas, video, crop, observe) {
  const region = colOutlineRegion(video, crop);
  if (canvas.width !== 100) canvas.width = 100;
  const sampleHeight = Math.round(100 * (region.sideways ? region.width / region.height : region.height / region.width));
  if (canvas.height !== sampleHeight) canvas.height = sampleHeight;
  const luma = colLiveSample(canvas, video, region);
  const quad = colOutlineCorners(luma, canvas.width, canvas.height);
  observe?.(luma, canvas.width, canvas.height, quad, region);
  return colOutlineToVideo(quad, region, canvas.width, canvas.height, video);
}

/** Require successive fresh observations. Short losses under glare keep one presentation. */
class ColScanOutline {
  constructor() {
    this.interrupt();
    this.announced = false;
  }
  interrupt() {
    this.last = this.visible = this.missingSince = null;
  }
  update(corners, now, detected) {
    if (!corners) {
      this.missingSince ??= now;
      if (now - this.missingSince >= 160) {
        this.last = null;
        this.visible = null;
      }
      if (now - this.missingSince >= 400) this.announced = false;
    } else {
      this.missingSince = null;
      const xs = corners.map((p) => p[0]), ys = corners.map((p) => p[1]);
      const quadSpan = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
      const tol = Math.max(0.04, Math.min(0.12, 0.25 * quadSpan));
      const agrees = this.last?.every(([x, y], i) => Math.hypot(x - corners[i][0], y - corners[i][1]) < tol);
      this.last = corners;
      if (agrees) {
        this.visible = corners;
        if (!this.announced) { this.announced = true; detected?.(); }
      } else this.visible = null;
    }
    return this.visible;
  }
}
