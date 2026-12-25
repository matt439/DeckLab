/* Pure card-outline geometry, edge detection, and crop-mapping helpers
 * extracted from outline.js for headroom. Shared via classic script globals
 * and window.DeckLabOutlineGeom. */
"use strict";

const COL_LIVE_WIDTH = 40, COL_LIVE_HEIGHT = 56;

/** Near-vertical lines in a signed horizontal edge map. Swap x/y for horizontal lines.
 * Vote at the line's midpoint so a slightly tilted edge spans adjacent bins. */
function colOutlineSides(edges, width, height, transpose) {
  const across = transpose ? height : width, along = transpose ? width : height;
  const points = [];
  for (let v = 1; v < along - 1; v++) {
    for (let u = 1; u < across - 1; u++) {
      const sign = edges[transpose ? u * width + v : v * width + u];
      if (sign) points.push([u, v - along / 2, sign]);
    }
  }
  const candidates = [];
  for (let angle = -30; angle <= 30; angle += 3) {
    const slope = Math.tan(angle * Math.PI / 180);
    const rising = new Uint16Array(across), falling = new Uint16Array(across);
    for (const [u, v, sign] of points) {
      const bin = Math.round(u - v * slope);
      if (bin > 0 && bin < across - 1) (sign > 0 ? rising : falling)[bin]++;
    }
    for (let u = 1; u < across - 1; u++) {
      const up = rising[u-1] + rising[u] + rising[u+1], down = falling[u-1] + falling[u] + falling[u+1];
      const score = Math.max(up, down);
      if (score >= along * .28) candidates.push({u, slope, score, sign: up >= down ? 1 : -1});
    }
  }
  candidates.sort((a, b) => b.score - a.score);
  function strongest(low, high) {
    const kept = [];
    for (const c of candidates) {
      if (c.u < low || c.u > high) continue;
      if (kept.some(k => k.sign === c.sign && Math.abs(k.u - c.u) < 5 && Math.abs(k.slope - c.slope) < .18)) continue;
      kept.push(c);
      if (kept.length === 5) break;
    }
    return kept;
  }
  return [strongest(1, across * .58), strongest(across * .42, across - 2)];
}

/** Fraction of the proposed side supported by a nearby edge of consistent polarity. */
function colOutlineSupport(edges, width, a, b, horizontal) {
  let rising = 0, falling = 0;
  const step = horizontal ? width : 1;
  for (let i = 0; i < 20; i++) {
    const t = (i + .5) / 20;
    const x = Math.round(a[0] + (b[0] - a[0]) * t), y = Math.round(a[1] + (b[1] - a[1]) * t);
    const at = y * width + x;
    const e0 = edges[at - step], e1 = edges[at], e2 = edges[at + step];
    rising += Number(e0 > 0 || e1 > 0 || e2 > 0);
    falling += Number(e0 < 0 || e1 < 0 || e2 < 0);
  }
  return Math.max(rising, falling) / 20;
}

/** A physical border usually stays lighter or darker than the surface around
 * most of the perimeter. Unrelated grid lines cross bright and dark squares. */
function colOutlineHasBorder(luma, width, height, corners, gain = 1, continuous = gain > 1) {
  const pixel = (x, y) => luma[Math.max(0, Math.min(height - 1, Math.round(y))) * width +
    Math.max(0, Math.min(width - 1, Math.round(x)))];
  let lighter = 0, darker = 0;
  for (let side = 0; side < 4; side++) {
    const [ax, ay] = corners[side], [bx, by] = corners[(side + 1) % 4];
    const dx = bx - ax, dy = by - ay, length = Math.hypot(dx, dy);
    const nx = -dy / length, ny = dx / length;
    for (let i = 0; i < 20; i++) {
      const t = .04 + .92 * (i + .5) / 20, x = ax + t * dx, y = ay + t * dy;
      const inner = pixel(x + 2*nx, y + 2*ny), next = pixel(x + 3*nx, y + 3*ny);
      const outside = (pixel(x - 2*nx, y - 2*ny) + pixel(x - 3*nx, y - 3*ny)) / 2;
      const light = continuous ? Math.min(inner, next) : (inner + next) / 2;
      const dark = continuous ? Math.max(inner, next) : (inner + next) / 2;
      lighter += Number((light - outside) * gain > 12);
      darker += Number((outside - dark) * gain > 12);
    }
  }
  return Math.max(lighter, darker) >= 51;
}

/** A printed frame can be a much stronger rectangle than the card on a dark mat.
 * When a side runs along the start of a dark rim, look across the rim for its
 * other edge. A dark foreground or a fixed amount of padding cannot locate it. */
function colOutlineOuterEdges(luma, width, height, corners) {
  const cardWidth = (Math.hypot(corners[1][0] - corners[0][0], corners[1][1] - corners[0][1]) +
    Math.hypot(corners[2][0] - corners[3][0], corners[2][1] - corners[3][1])) / 2;
  function pixel(x, y) {
    if (x < 0 || x >= width - 1 || y < 0 || y >= height - 1) return NaN;
    const ix = Math.floor(x), iy = Math.floor(y), at = iy * width + ix, u = x - ix, v = y - iy;
    return (1-v) * ((1-u)*luma[at] + u*luma[at+1]) + v * ((1-u)*luma[at+width] + u*luma[at+width+1]);
  }
  const sides = corners.map(([x, y], side) => {
    const [bx, by] = corners[(side + 1) % 4], dx = bx - x, dy = by - y;
    const length = Math.hypot(dx, dy), nx = dy / length, ny = -dx / length;
    const limit = Math.ceil(cardWidth * (side === 2 ? .12 : .075));
    const strips = [];
    let lightBorder = 0;
    for (let i = 0; i < 20; i++) {
      const t = .08 + .84 * (i + .5) / 20, sx = x + t * dx, sy = y + t * dy;
      const at = d => pixel(sx + d * nx, sy + d * ny);
      const inner = at(-1.5), rim = at(1.5);
      if (inner > 175 && inner - rim > 24 && inner - at(-cardWidth * .1) > 24) lightBorder++;
      if (rim < 142 && inner - rim > 24) {
        const values = [];
        for (let d = 0; d <= limit + 4; d++) values.push(at(d));
        strips.push({t, values, inner});
      }
    }
    let best = 0, offset = 0, tilt = 0, first = 0;
    if (strips.length >= 10) {
      for (let mid = 2; mid <= limit && (!first || mid <= first + 2); mid++) for (const slope of [0, -1, 1, -2, 2, -3, 3]) {
        let votes = 0, score = 0;
        for (const {t, values, inner} of strips) {
          const d = Math.round(mid + (t - .5) * slope);
          if (d < 2 || d > limit) continue;
          const dark = values[d-1], beyond = values[d+1], contrast = Math.abs(beyond - dark);
          if (!Number.isFinite(contrast) || dark > 142 || inner - dark < 20 || contrast < 18) continue;
          if (beyond < dark && values[d-2] - dark > .45 * contrast) continue;
          if (side === 2) {
            if (beyond > dark) {
              const dips = v => Number.isFinite(v) && v < 105 && v < dark + .4 * contrast;
              if (dips(values[d+2]) || dips(values[d+3])) continue;
            } else {
              let minPrior = dark;
              for (let k = 1; k <= d - 2; k++) if (values[k] < minPrior) minPrior = values[k];
              if (dark - minPrior > .35 * contrast && beyond >= minPrior - 15) continue;
            }
          }
          const middle = values[Math.round(d/2)];
          if (middle > 142 || inner - middle < 16) continue;
          votes++;
          score += Math.min(contrast, 105);
        }
        if (votes >= 10) {
          first ||= mid;
          const weighted = side === 2 ? score - Math.abs(slope) * 25 : score;
          if (weighted > best) { best = weighted; offset = mid; tilt = slope; }
        }
      }
    }
    const start = offset - tilt/2, end = offset + tilt/2;
    return {x: x + start*nx, y: y + start*ny, dx: dx + (end-start)*nx, dy: dy + (end-start)*ny,
      lightBorder: lightBorder >= 14, offset};
  });
  const lightSides = sides.filter(side => side.lightBorder);
  if (lightSides.length >= 3 && lightSides.filter(side => !side.offset).length >= 2) return corners;
  return sides.map((b, i) => {
    const a = sides[(i + 3) % 4];
    const t = ((b.x-a.x)*b.dy - (b.y-a.y)*b.dx) / (a.dx*b.dy - a.dy*b.dx);
    const x = a.x + t*a.dx, y = a.y + t*a.dy;
    return x >= 0 && x < width && y >= 0 && y < height ? [x, y] : corners[i];
  });
}

/** Estimate usable contrast from the central 85% of the tones. A reflection
 * can reach white even when most of the card is nearly black. Limit gain so
 * weak sensor noise alone cannot become a supported edge. */
function colOutlineExposure(luma) {
  const histogram = new Uint32Array(256);
  for (const level of luma) histogram[level]++;
  let count = 0, low = 0, high = 255;
  for (let level = 0; level < histogram.length; level++) {
    count += histogram[level];
    if (count < luma.length * .05) low = level + 1;
    if (count >= luma.length * .90) { high = level; break; }
  }
  const span = high - low;
  return span >= 8 && span <= 100 ? {low, gain: Math.min(4, 165 / span)} : null;
}

function colOutlineCorners(luma, width, height) {
  const exposure = colOutlineExposure(luma);
  if (exposure) luma = luma.map(value => Math.min(255, Math.max(0, 20 + (value - exposure.low) * exposure.gain)));
  const dx = new Int8Array(luma.length), dy = new Int8Array(luma.length);
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const at = y * width + x;
      const gx = luma[at+1] - luma[at-1], gy = luma[at+width] - luma[at-width];
      if (Math.abs(gx) >= 18 && Math.abs(gx) >= Math.abs(gy)) dx[at] = Math.sign(gx);
      if (Math.abs(gy) >= 18 && Math.abs(gy) >= Math.abs(gx)) dy[at] = Math.sign(gy);
    }
  }
  const [lefts, rights] = colOutlineSides(dx, width, height, false);
  if (!lefts.length || !rights.length) return null;
  const [tops, bottoms] = colOutlineSides(dy, width, height, true);
  function cross(side, end) {
    const x = (side.u + side.slope * (end.u - height / 2 - end.slope * width / 2)) / (1 - side.slope * end.slope);
    return [x, end.u + end.slope * (x - width / 2)];
  }
  const length = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const candidates = [];
  for (const left of lefts) for (const right of rights) {
    if (right.u - left.u < .34 * width || Math.abs(left.slope - right.slope) > .38) continue;
    for (const top of tops) for (const bottom of bottoms) {
      if (bottom.u - top.u < .34 * height || Math.abs(top.slope - bottom.slope) > .38 ||
          Math.abs((left.slope + right.slope + top.slope + bottom.slope) / 2) > .45) continue;
      const corners = [cross(left, top), cross(right, top), cross(right, bottom), cross(left, bottom)];
      if (corners.some(([x, y]) => x < 1 || x > width-2 || y < 1 || y > height-2)) continue;
      const [tl, tr, br, bl] = corners;
      const w = (length(tl, tr) + length(bl, br)) / 2, h = (length(tl, bl) + length(tr, br)) / 2;
      const shape = Math.abs(Math.log((w / h) / (63 / 88)));
      if (shape > .24) continue;
      const edges = [colOutlineSupport(dy, width, tl, tr, true), colOutlineSupport(dx, width, tr, br, false),
        colOutlineSupport(dy, width, bl, br, true), colOutlineSupport(dx, width, tl, bl, false)];
      if (Math.min(...edges) < .65) continue;
      const score = edges.reduce((sum, n) => sum + n, 0) / 4 + .55 * w * h / (width * height) - .6 * shape;
      candidates.push({score, corners});
    }
  }
  candidates.sort((a, b) => b.score - a.score);
  const strongest = candidates[0]?.corners;
  for (const {corners} of candidates) {
    if (corners.every((p, i) => length(strongest[i], p) <= 7) &&
        colOutlineHasBorder(luma, width, height, corners, 1, Boolean(exposure)))
      return colOutlineOuterEdges(luma, width, height, corners);
  }
  return null;
}

/** Reject flat rectangular background objects (bags, cushions, boxes) whose
 * interior has neither printed edge detail nor tonal variation. */
function colOutlineHasInterior(frame, width, height, corners) {
  const [tl, tr, br, bl] = corners;
  const quadW = (Math.hypot(tr[0] - tl[0], tr[1] - tl[1]) + Math.hypot(br[0] - bl[0], br[1] - bl[1])) / 2;
  const quadH = (Math.hypot(bl[0] - tl[0], bl[1] - tl[1]) + Math.hypot(br[0] - tr[0], br[1] - tr[1])) / 2;
  const cols = Math.max(8, Math.min(32, Math.round(.76 * quadW)));
  const rows = Math.max(10, Math.min(44, Math.round(.76 * quadH)));
  const grid = new Float64Array(cols * rows);
  let sum = 0;
  for (let r = 0; r < rows; r++) {
    const v = .12 + .76 * (r + .5) / rows;
    const x0 = tl[0] + v * (bl[0] - tl[0]), y0 = tl[1] + v * (bl[1] - tl[1]);
    const dx = tr[0] + v * (br[0] - tr[0]) - x0, dy = tr[1] + v * (br[1] - tr[1]) - y0;
    for (let c = 0; c < cols; c++) {
      const u = .12 + .76 * (c + .5) / cols;
      const x = Math.max(0, Math.min(width - 1, Math.round(x0 + u * dx)));
      const y = Math.max(0, Math.min(height - 1, Math.round(y0 + u * dy)));
      const val = frame[y * width + x];
      grid[r * cols + c] = val;
      sum += val;
    }
  }
  const mean = sum / grid.length;
  let edges = 0, mad = 0;
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const v = grid[r * cols + c];
    mad += Math.abs(v - mean);
    if (r > 0) edges += Math.abs(v - grid[(r - 1) * cols + c]);
    if (c > 0) edges += Math.abs(v - grid[r * cols + c - 1]);
  }
  const gain = colOutlineExposure(frame)?.gain || 1;
  return gain * edges / ((rows - 1) * cols + rows * (cols - 1)) >= 8 || gain * mad / grid.length >= 18;
}

function colScanLiveCrop(width, height, sideways = width > height, zoom = 1) {
  const z = Number.isFinite(zoom) && zoom > 1 ? zoom : 1;
  const ratio = sideways ? 88 / 63 : 63 / 88;
  const h = Math.max(1, Math.round((0.88 / z) * Math.min(height, width / ratio)));
  const w = Math.max(1, Math.round(h * ratio));
  return {x: Math.round((width - w) / 2), y: Math.round((height - h) / 2), width: w, height: h, sideways, zoom: z};
}

/** A rim in the preview's wider search area can lie outside the motion guide.
 * Move this frame's still to include it, enlarging only if the card won't fit. */
function colOutlineStillCrop(video, guide, corners) {
  if (!corners) return guide;
  const vw = video.videoWidth, vh = video.videoHeight;
  const xs = corners.map(([x]) => x * vw), ys = corners.map(([,y]) => y * vh);
  const margin = Math.ceil(.02 * (guide.sideways ? guide.height : guide.width));
  const left = Math.max(0, Math.floor(Math.min(...xs)) - margin), right = Math.min(vw, Math.ceil(Math.max(...xs)) + margin);
  const top = Math.max(0, Math.floor(Math.min(...ys)) - margin), bottom = Math.min(vh, Math.ceil(Math.max(...ys)) + margin);
  if (guide.x <= left && guide.x + guide.width >= right && guide.y <= top && guide.y + guide.height >= bottom) return guide;
  const scale = Math.max(1, (right - left) / guide.width, (bottom - top) / guide.height);
  const width = Math.min(vw, Math.ceil(guide.width * scale)), height = Math.min(vh, Math.ceil(guide.height * scale));
  const x = Math.max(0, Math.min(vw - width, Math.round((left + right - width) / 2)));
  const y = Math.max(0, Math.min(vh - height, Math.round((top + bottom - height) / 2)));
  return {x, y, width, height, sideways: guide.sideways};
}

/** Search margin around the upright guide so a rim slightly outside can still be tracked. */
function colOutlineRegion(video, crop) {
  const width = Math.min(video.videoWidth, Math.round(crop.width * 1.26));
  const height = Math.min(video.videoHeight, Math.round(crop.height * 1.26));
  return {width, height, x: (video.videoWidth - width) / 2, y: (video.videoHeight - height) / 2,
    sideways: crop.sideways};
}

/** Convert upright outline coordinates back into normalized video coordinates. */
function colOutlineToVideo(quad, region, canvasWidth, canvasHeight, video) {
  return quad?.map(([x, y]) => {
    const u = x / canvasWidth, v = y / canvasHeight;
    return [(region.x + region.width * (region.sideways ? v : u)) / video.videoWidth,
      (region.y + region.height * (region.sideways ? 1 - u : v)) / video.videoHeight];
  });
}

if (typeof window !== "undefined") {
  window.DeckLabOutlineGeom = {
    COL_LIVE_WIDTH, COL_LIVE_HEIGHT,
    colOutlineSides, colOutlineSupport, colOutlineHasBorder, colOutlineOuterEdges,
    colOutlineExposure, colOutlineCorners, colOutlineHasInterior,
    colScanLiveCrop, colOutlineStillCrop, colOutlineRegion, colOutlineToVideo,
  };
}
