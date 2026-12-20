/* Connected-component helpers and foil star (★) vs nonfoil dot (•) footer geometry
 * (port of decklab/lib/scan/eval/printing_footer.py). */

export function medianOf(arr) {
  if (!arr.length) return 0;
  const c = Array.from(arr).sort((a, b) => a - b), m = c.length >> 1;
  return c.length % 2 ? c[m] : 0.5 * (c[m - 1] + c[m]);
}

export function floodComponent(mask, w, h, start, visited, queue) {
  let head = 0, tail = 0, minX = start % w, maxX = minX, minY = (start / w) | 0, maxY = minY;
  queue[tail++] = start; visited[start] = 1;
  const cells = [];
  while (head < tail) {
    const idx = queue[head++], cx = idx % w, cy = (idx / w) | 0;
    cells.push(idx);
    if (cx < minX) minX = cx; if (cx > maxX) maxX = cx;
    if (cy < minY) minY = cy; if (cy > maxY) maxY = cy;
    for (let oy = -1; oy <= 1; oy++) {
      const ny = cy + oy; if (ny < 0 || ny >= h) continue;
      for (let ox = -1; ox <= 1; ox++) {
        const nx = cx + ox; if (nx < 0 || nx >= w) continue;
        const nIdx = ny * w + nx;
        if (mask[nIdx] && !visited[nIdx]) { visited[nIdx] = 1; queue[tail++] = nIdx; }
      }
    }
  }
  return { x: minX, y: minY, w: maxX - minX + 1, h: maxY - minY + 1, maxY, area: cells.length, cells };
}

export function connectedComponentsStats(mask, w, h) {
  const visited = new Uint8Array(w * h), queue = new Int32Array(w * h), stats = [];
  for (let i = 0; i < mask.length; i++) if (mask[i] && !visited[i]) stats.push(floodComponent(mask, w, h, i, visited, queue));
  return stats;
}

function hullSolidity(mask, w, h) {
  const pts = [];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (mask[y * w + x]) pts.push([x, y]);
  if (pts.length < 4) return 0;
  pts.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]));
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower = [], upper = [];
  for (const p of pts) { while (lower.length >= 2 && cross(lower.at(-2), lower.at(-1), p) <= 0) lower.pop(); lower.push(p); }
  for (let i = pts.length - 1; i >= 0; i--) { const p = pts[i]; while (upper.length >= 2 && cross(upper.at(-2), upper.at(-1), p) <= 0) upper.pop(); upper.push(p); }
  const hull = lower.slice(0, -1).concat(upper.slice(0, -1));
  if (hull.length < 3) return 0;
  let hullPixels = 0;
  for (let y = 0; y < h; y++) {
    let minX = w, maxX = -1;
    for (let i = 0; i < hull.length; i++) {
      const [x1, y1] = hull[i], [x2, y2] = hull[(i + 1) % hull.length];
      if (y1 === y2) { if (y === y1) { minX = Math.min(minX, x1, x2); maxX = Math.max(maxX, x1, x2); } }
      else if ((y >= y1 && y <= y2) || (y >= y2 && y <= y1)) { const ix = x1 + ((y - y1) * (x2 - x1)) / (y2 - y1); minX = Math.min(minX, ix); maxX = Math.max(maxX, ix); }
    }
    if (maxX >= minX) { const lo = Math.max(0, Math.ceil(minX - 1e-9)), hi = Math.min(w - 1, Math.floor(maxX + 1e-9)); if (hi >= lo) hullPixels += hi - lo + 1; }
  }
  return hullPixels ? Math.min(1, pts.length / hullPixels) : 0;
}

export function dotMetrics(mask, w, h) {
  if (Math.min(w, h) < 8 || w / h < 0.58 || w / h > 1.60) return null;
  const pts = [];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (mask[y * w + x]) pts.push([x + 0.5, y + 0.5]);
  const n = pts.length; if (n < 45) return null;
  let mx = 0, my = 0, cxx = 0, cyy = 0, cxy = 0;
  for (const [x, y] of pts) { mx += x; my += y; }
  mx /= n; my /= n;
  for (const [x, y] of pts) { const dx = x - mx, dy = y - my; cxx += dx * dx; cyy += dy * dy; cxy += dx * dy; }
  cxx = cxx / n + 1 / 12; cyy = cyy / n + 1 / 12; cxy /= n;
  const tr = cxx + cyy, disc = Math.sqrt(Math.max(0, (cxx - cyy) ** 2 + 4 * cxy * cxy));
  const a = 2 * Math.sqrt(Math.max(1e-6, (tr + disc) / 2)), b = 2 * Math.sqrt(Math.max(1e-6, (tr - disc) / 2));
  if (a / b > 1.85) return null;
  const theta = 0.5 * Math.atan2(2 * cxy, cxx - cyy), cosT = Math.cos(theta), sinT = Math.sin(theta);
  let common = 0, union = 0, edges = 0, centerInked = 0;
  const boundary = [], cx0 = Math.floor(w / 3), cy0 = Math.floor(h / 3);
  const cx1 = Math.max(cx0 + 1, Math.floor((2 * w) / 3)), cy1 = Math.max(cy0 + 1, Math.floor((2 * h) / 3));
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const inked = mask[y * w + x] !== 0, dx = x + 0.5 - mx, dy = y + 0.5 - my;
    const u = dx * cosT + dy * sinT, v = -dx * sinT + dy * cosT, inEll = (u / a) ** 2 + (v / b) ** 2 <= 1;
    if (inked && inEll) common++; if (inked || inEll) union++;
    if (!inked) continue;
    if (x >= cx0 && x < cx1 && y >= cy0 && y < cy1) centerInked++;
    const deg = (x + 1 >= w || !mask[y * w + x + 1] ? 1 : 0) + (x - 1 < 0 || !mask[y * w + x - 1] ? 1 : 0)
      + (y + 1 >= h || !mask[(y + 1) * w + x] ? 1 : 0) + (y - 1 < 0 || !mask[(y - 1) * w + x] ? 1 : 0);
    if (deg) { edges += deg; boundary.push([Math.atan2(v, u), Math.hypot(u / a, v / b)]); }
  }
  let star5 = 0;
  const meanR = boundary.length ? boundary.reduce((s, [, r]) => s + r, 0) / boundary.length : 0;
  if (meanR) {
    let c5 = 0, s5 = 0;
    for (const [phi, r] of boundary) { c5 += (r - meanR) * Math.cos(5 * phi); s5 += (r - meanR) * Math.sin(5 * phi); }
    star5 = Math.hypot(c5, s5) / (boundary.length * meanR);
  }
  return { iou: union ? common / union : 0, solidity: hullSolidity(mask, w, h), circ: edges ? (64 * n) / (Math.PI * edges * edges) : 0, star5, center: centerInked / ((cx1 - cx0) * (cy1 - cy0)) };
}

export const isCompactDot = (m) => Boolean(m && m.iou >= 0.85 && m.solidity >= 0.88 && m.circ >= 0.72 && m.star5 <= 0.048 && m.center >= 0.70);
const rejectDarkShape = (m) => !m || m.iou < 0.85 || m.solidity < 0.92 || m.star5 > 0.045 || m.center < 0.70;

function stripTopBleed(ink, w, h, maxFrac = 0.45) {
  if (h < 10) return ink;
  const visited = new Uint8Array(w * h), queue = new Int32Array(w * h), out = Uint8Array.from(ink);
  for (let sx = 0; sx < w; sx++) {
    if (!ink[sx] || visited[sx]) continue;
    const comp = floodComponent(ink, w, h, sx, visited, queue);
    if (comp.maxY < maxFrac * h) for (const idx of comp.cells) out[idx] = 0;
  }
  return out;
}

export function analyzeSeparatorRow(gray, w, h, opts = {}) {
  const pixels = w * h, unknown = { finish: "unknown", mark: "none", confidence: "low", metrics: null };
  if (pixels < 100) return unknown;
  const hist = new Int32Array(256);
  for (let i = 0; i < pixels; i++) hist[gray[i]]++;
  let acc = 0, dark = 0, light = 255, gotDark = false;
  for (let v = 0; v < 256; v++) { acc += hist[v]; if (!gotDark && acc >= 0.05 * pixels) { dark = v; gotDark = true; } if (acc >= 0.80 * pixels) { light = v; break; } }
  if (light - dark < 75) return unknown;

  const passingDot = [], starHits = [];
  let darkRejected = false, bestDot = null, bestStar = null;
  for (const frac of [0.30, 0.35, 0.45, 0.55, 0.60]) {
    const level = dark + frac * (light - dark), rawInk = new Uint8Array(pixels);
    for (let i = 0; i < pixels; i++) if (gray[i] < level) rawInk[i] = 1;
    const ink = stripTopBleed(rawInk, w, h), colOcc = new Uint8Array(w);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (ink[y * w + x]) colOcc[x] = 1;
    const runs = [];
    for (let x = 0; x < w; ) {
      if (!colOcc[x]) { x++; continue; }
      const lo = x; while (x < w && colOcc[x]) x++; const hi = x;
      let first = h, last = -1;
      for (let y = 0; y < h; y++) for (let cx = lo; cx < hi; cx++) if (ink[y * w + cx]) { if (y < first) first = y; if (y + 1 > last) last = y + 1; break; }
      if (last > first) runs.push({ lo, hi, first, last, h: last - first, cx: (lo + hi) / 2, cy: (first + last) / 2 });
    }
    if (runs.length < 3) continue;
    const tall = runs.filter((r) => r.h >= 0.55 * Math.max(...runs.map((x) => x.h)));
    if (tall.length < 2) continue;
    const letterH = medianOf(tall.map((r) => r.h));
    const sepCands = runs.map((r, i) => (i > 0 && i < runs.length - 1 && r.h < 0.68 * letterH ? i : -1)).filter((i) => i >= 0);
    if (sepCands.length !== 1) continue;
    const sepIdx = sepCands[0], leftRuns = runs.slice(0, sepIdx), sep = runs[sepIdx], rightRuns = runs.slice(sepIdx + 1);
    if (!leftRuns.length || !rightRuns.length || [...leftRuns, ...rightRuns].some((r) => r.h < 0.62 * letterH || r.h > 1.25 * letterH)) continue;
    if (leftRuns[leftRuns.length - 1].hi - leftRuns[0].lo < 1.5 * letterH || rightRuns[rightRuns.length - 1].hi - rightRuns[0].lo < 0.8 * letterH) continue;
    if (sep.lo - leftRuns[leftRuns.length - 1].hi < 1 || rightRuns[0].lo - sep.hi < 1 || sep.h < 0.22 * letterH || sep.h > 0.68 * letterH) continue;
    const lr = leftRuns[leftRuns.length - 1], rr = rightRuns[0];
    const expMid = rr.cx > lr.cx ? lr.cy + ((rr.cy - lr.cy) * (sep.cx - lr.cx)) / (rr.cx - lr.cx) : (lr.cy + rr.cy) / 2;
    if (Math.abs(sep.cy - expMid) > 0.16 * letterH) continue;

    const gw = sep.hi - sep.lo, gh = sep.last - sep.first, glyph = new Uint8Array(gw * gh);
    for (let gy = 0; gy < gh; gy++) glyph.set(ink.subarray((sep.first + gy) * w + sep.lo, (sep.first + gy) * w + sep.hi), gy * gw);
    const m = dotMetrics(glyph, gw, gh);
    if (sep.h <= 0.55 * letterH && isCompactDot(m)) { passingDot.push({ frac, width: gw }); bestDot = m; }
    else {
      if (frac <= 0.35 && Math.min(gw, gh) >= 7 && rejectDarkShape(m)) darkRejected = true;
      if (m && m.center >= 0.45 && (m.star5 >= 0.055 || (m.solidity < 0.84 && m.iou < 0.84) || (m.star5 >= 0.045 && m.solidity < 0.88))) {
        starHits.push(m); if (!bestStar || m.star5 > bestStar.star5) bestStar = m;
      }
    }
  }
  const fracs = passingDot.map((p) => p.frac), widths = passingDot.map((p) => p.width);
  if (!darkRejected && passingDot.length >= 2 && fracs.includes(0.45) && (fracs.includes(0.35) || fracs.includes(0.55))
      && (!fracs.includes(0.60) || fracs.includes(0.55)) && Math.max(...widths) <= 1.5 * Math.min(...widths)) {
    return { finish: "nonfoil", mark: "dot", confidence: "high", metrics: bestDot };
  }
  const ocrStar = typeof opts.codeText === "string" && /[A-Z0-9]{2,5}\s*[*★☆]\s*[A-Z]{2}\b/i.test(opts.codeText);
  if (starHits.length >= 2 || (starHits.length >= 1 && (darkRejected || ocrStar)) || (ocrStar && darkRejected)) {
    return { finish: "foil", mark: "star", confidence: starHits.length >= 2 ? "high" : "medium", metrics: bestStar };
  }
  return { finish: "unknown", mark: "none", confidence: "low", metrics: bestStar || bestDot };
}
