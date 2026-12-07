/* Locate four card edges in a small upright camera sample. Coordinates come from the
 * current video frame; the alignment guide only limits the region to search. */
"use strict";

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
function colOutlineHasBorder(luma, width, height, corners) {
  const pixel = (x, y) => luma[Math.max(0, Math.min(height - 1, Math.round(y))) * width +
    Math.max(0, Math.min(width - 1, Math.round(x)))];
  let lighter = 0, darker = 0;
  for (let side = 0; side < 4; side++) {
    const [ax, ay] = corners[side], [bx, by] = corners[(side + 1) % 4];
    const dx = bx - ax, dy = by - ay, length = Math.hypot(dx, dy);
    const nx = -dy / length, ny = dx / length;
    for (let i = 0; i < 20; i++) {
      const t = .04 + .92 * (i + .5) / 20, x = ax + t * dx, y = ay + t * dy;
      const inside = pixel(x + 2*nx, y + 2*ny) + pixel(x + 3*nx, y + 3*ny);
      const outside = pixel(x - 2*nx, y - 2*ny) + pixel(x - 3*nx, y - 3*ny);
      lighter += Number(inside - outside > 24);
      darker += Number(outside - inside > 24);
    }
  }
  return Math.max(lighter, darker) >= 51;
}

function colOutlineCorners(luma, width, height) {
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
      // Prefer the complete outer frame to the smaller boxes printed inside a card.
      const score = edges.reduce((sum, n) => sum + n, 0) / 4 + .55 * w * h / (width * height) - .6 * shape;
      candidates.push({score, corners});
    }
  }
  candidates.sort((a, b) => b.score - a.score);
  const strongest = candidates[0]?.corners;
  // A thin card border has two close sets of edges. Refine the strongest
  // rectangle within seven sample pixels; a different shape elsewhere on the
  // mat should not become a detection when that rectangle fails its border check.
  for (const {corners} of candidates) {
    if (corners.every((p, i) => length(strongest[i], p) <= 7) && colOutlineHasBorder(luma, width, height, corners)) return corners;
  }
  return null;
}

/** Convert an upright, bordered search region back into normalized video coordinates. */
function colOutlineFrame(canvas, video, crop) {
  const scale = Math.min(1.12, video.videoWidth / crop.width, video.videoHeight / crop.height);
  const width = Math.round(crop.width * scale), height = Math.round(crop.height * scale);
  const region = {width, height, x: (video.videoWidth - width) / 2, y: (video.videoHeight - height) / 2,
    sideways: crop.sideways};
  if (canvas.width !== 100) canvas.width = 100;
  const sampleHeight = Math.round(100 * (crop.sideways ? width / height : height / width));
  if (canvas.height !== sampleHeight) canvas.height = sampleHeight;
  const quad = colOutlineCorners(colLiveSample(canvas, video, region), canvas.width, canvas.height);
  return quad?.map(([x, y]) => {
    const u = x / canvas.width, v = y / canvas.height;
    return [(region.x + width * (crop.sideways ? v : u)) / video.videoWidth,
      (region.y + height * (crop.sideways ? 1 - u : v)) / video.videoHeight];
  });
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
      this.last = null;
      this.missingSince ??= now;
      if (now - this.missingSince >= 160) this.visible = null;
      if (now - this.missingSince >= 400) this.announced = false;
    } else {
      this.missingSince = null;
      const agrees = this.last?.every(([x, y], i) => Math.hypot(x - corners[i][0], y - corners[i][1]) < .12);
      this.last = corners;
      if (agrees) {
        this.visible = corners;
        if (!this.announced) { this.announced = true; detected?.(); }
      } else this.visible = null;
    }
    return this.visible;
  }
}
