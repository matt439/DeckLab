/* Unmarked-edition (_absent) detection and printing-eligibility helpers
 * (ports of decklab/lib/scan/set_footer_absence.py, set_crops.py type context,
 * and set_model.py unmarked-printing rules). Pure ES module, Node-importable. */

import { applyHomography, clamp, computeHomography, warpPerspectiveRgba } from "../geometry.js";
import { connectedComponentsStats, medianOf } from "./footer.js";
import { printedIdentity } from "./ctc.js";

export const STAMPED_REPRINTS = new Set(["mb1", "fmb1", "mb2", "mbc"]);

export const EARLY_NAMES = {
  lea: "Limited Edition Alpha",
  leb: "Limited Edition Beta",
  "2ed": "Unlimited Edition",
  "3ed": "Revised Edition",
  "4ed": "Fourth Edition",
  "5ed": "Fifth Edition",
  fbb: "Foreign Black Border",
  "4bb": "Fourth Edition Foreign Black Border",
  sum: "Summer Magic / Edgar",
  ced: "Collectors' Edition",
  cei: "Intl. Collectors' Edition",
};

export function mayReproduceFront(setCode, collectorNumber) {
  const code = String(setCode || "").toLowerCase();
  const num = String(collectorNumber || "");
  if (code === "mb2" && /^\d+$/.test(num)) {
    const n = Number(num);
    if (n >= 1 && n <= 264) return false;
  }
  return STAMPED_REPRINTS.has(code);
}

function sameArt(p, illustration) {
  if (!illustration) return true;
  const known = [];
  for (const field of ["illustration_id", "illustration_id_back", "illustration_id_front_alt"]) {
    if (p?.[field]) known.push(p[field]);
  }
  return !known.length || known.includes(illustration);
}

export function unmarkedPrintingKeys(candidates, artIllustrationId = "", registry = null) {
  const sets = registry || {};
  const illustration = artIllustrationId || "";
  const found = new Set();
  const unmarkedIllus = new Set();
  const list = Array.isArray(candidates) ? candidates : [];
  for (const p of list) {
    if (!p) continue;
    const [code] = printedIdentity(p.set, p.collector_number);
    if (!sameArt(p, illustration) || (code === "5ed" && p.lang === "zhs")) continue;
    if (STAMPED_REPRINTS.has(code)) continue;
    const sym = Object.hasOwn(sets, code) ? sets[code]?.symbol : null;
    if (Object.hasOwn(EARLY_NAMES, code) || sym?.can_be_absent === true) {
      found.add(`${p.set}:${p.collector_number}`);
      if (p.illustration_id) unmarkedIllus.add(p.illustration_id);
    }
  }
  for (const p of list) {
    if (!p) continue;
    if (mayReproduceFront(p.set, p.collector_number) && p.illustration_id
        && unmarkedIllus.has(p.illustration_id) && sameArt(p, illustration)) {
      found.add(`${p.set}:${p.collector_number}`);
    }
  }
  return found;
}

// --- Shared pure-JS image helpers (Gaussian blur, median blur, Sobel, resize) ---

function polyArea(pts) {
  let sum = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x0, y0] = pts[i], [x1, y1] = pts[(i + 1) % pts.length];
    sum += x0 * y1 - x1 * y0;
  }
  return Math.abs(sum) / 2;
}

function percentileFloat(values, pct) {
  if (!values.length) return 0;
  const sorted = Float32Array.from(values).sort();
  const idx = clamp((pct / 100) * (sorted.length - 1), 0, sorted.length - 1);
  const lo = Math.floor(idx), hi = Math.min(sorted.length - 1, lo + 1);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
}

function medianFloat(values) {
  if (!values.length) return 0;
  const sorted = Float32Array.from(values).sort();
  const mid = sorted.length >> 1;
  return sorted.length % 2 ? sorted[mid] : 0.5 * (sorted[mid - 1] + sorted[mid]);
}

function rgbaRectToGrayF32(rgba, srcW, x0, y0, x1, y1) {
  const w = x1 - x0, h = y1 - y0, out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) {
    const rowOff = (y0 + y) * srcW + x0;
    for (let x = 0; x < w; x++) {
      const p = (rowOff + x) * 4;
      out[y * w + x] = 0.299 * rgba[p] + 0.587 * rgba[p + 1] + 0.114 * rgba[p + 2];
    }
  }
  return out;
}

function gaussianKernel(radius, sigma) {
  const k = new Float32Array(2 * radius + 1);
  let sum = 0;
  const denom = 2 * sigma * sigma;
  for (let i = -radius; i <= radius; i++) {
    const v = Math.exp(-(i * i) / denom);
    k[i + radius] = v;
    sum += v;
  }
  for (let i = 0; i < k.length; i++) k[i] /= sum;
  return k;
}

function gaussianBlurF32(src, w, h, radius, sigma) {
  const k = gaussianKernel(radius, sigma);
  const tmp = new Float32Array(w * h), out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) {
    const row = y * w;
    for (let x = 0; x < w; x++) {
      let acc = 0;
      for (let i = -radius; i <= radius; i++) {
        acc += src[row + clamp(x + i, 0, w - 1)] * k[i + radius];
      }
      tmp[row + x] = acc;
    }
  }
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let acc = 0;
      for (let i = -radius; i <= radius; i++) {
        acc += tmp[clamp(y + i, 0, h - 1) * w + x] * k[i + radius];
      }
      out[y * w + x] = acc;
    }
  }
  return out;
}

function gaussianBlurRgba(rgba, w, h, radius, sigma) {
  const k = gaussianKernel(radius, sigma);
  const tmp = new Float32Array(w * h * 3), out = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let r = 0, g = 0, b = 0;
      for (let i = -radius; i <= radius; i++) {
        const wgt = k[i + radius], p = (y * w + clamp(x + i, 0, w - 1)) * 4;
        r += rgba[p] * wgt; g += rgba[p + 1] * wgt; b += rgba[p + 2] * wgt;
      }
      const d = (y * w + x) * 3;
      tmp[d] = r; tmp[d + 1] = g; tmp[d + 2] = b;
    }
  }
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let r = 0, g = 0, b = 0;
      for (let i = -radius; i <= radius; i++) {
        const wgt = k[i + radius], s = (clamp(y + i, 0, h - 1) * w + x) * 3;
        r += tmp[s] * wgt; g += tmp[s + 1] * wgt; b += tmp[s + 2] * wgt;
      }
      const d = (y * w + x) * 4;
      out[d] = clamp(Math.round(r), 0, 255);
      out[d + 1] = clamp(Math.round(g), 0, 255);
      out[d + 2] = clamp(Math.round(b), 0, 255);
      out[d + 3] = 255;
    }
  }
  return out;
}

function medianBlurU8(src, w, h, radius) {
  const out = new Uint8Array(w * h);
  const win = 2 * radius + 1, target = (win * win) >> 1;
  const hist = new Int32Array(256);
  for (let y = 0; y < h; y++) {
    hist.fill(0);
    for (let dy = -radius; dy <= radius; dy++) {
      const sy = clamp(y + dy, 0, h - 1) * w;
      for (let dx = -radius; dx <= radius; dx++) hist[src[sy + clamp(dx, 0, w - 1)]]++;
    }
    for (let x = 0; x < w; x++) {
      if (x > 0) {
        const remX = clamp(x - radius - 1, 0, w - 1);
        const addX = clamp(x + radius, 0, w - 1);
        for (let dy = -radius; dy <= radius; dy++) {
          const sy = clamp(y + dy, 0, h - 1) * w;
          hist[src[sy + remX]]--;
          hist[src[sy + addX]]++;
        }
      }
      let acc = 0, med = 0;
      for (let v = 0; v < 256; v++) { acc += hist[v]; if (acc > target) { med = v; break; } }
      out[y * w + x] = med;
    }
  }
  return out;
}

function sobelMagnitude(gray, w, h) {
  const out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) {
    const y0 = clamp(y - 1, 0, h - 1) * w, y1 = y * w, y2 = clamp(y + 1, 0, h - 1) * w;
    for (let x = 0; x < w; x++) {
      const x0 = clamp(x - 1, 0, w - 1), x2 = clamp(x + 1, 0, w - 1);
      const gx = -gray[y0 + x0] + gray[y0 + x2] - 2 * gray[y1 + x0] + 2 * gray[y1 + x2] - gray[y2 + x0] + gray[y2 + x2];
      const gy = -gray[y0 + x0] - 2 * gray[y0 + x] - gray[y0 + x2] + gray[y2 + x0] + 2 * gray[y2 + x] + gray[y2 + x2];
      out[y1 + x] = Math.hypot(gx, gy);
    }
  }
  return out;
}

function resizeRgbaArea(rgba, srcW, sx0, sy0, sx1, sy1, dstW, dstH) {
  const out = new Uint8Array(dstW * dstH * 4);
  const sw = sx1 - sx0, sh = sy1 - sy0;
  if (sw <= 0 || sh <= 0) return out;
  const xScale = sw / dstW, yScale = sh / dstH;
  for (let dy = 0; dy < dstH; dy++) {
    const fy0 = sy0 + dy * yScale, fy1 = sy0 + (dy + 1) * yScale;
    const iy0 = Math.max(sy0, Math.floor(fy0)), iy1 = Math.min(sy1 - 1, Math.ceil(fy1) - 1);
    for (let dx = 0; dx < dstW; dx++) {
      const fx0 = sx0 + dx * xScale, fx1 = sx0 + (dx + 1) * xScale;
      const ix0 = Math.max(sx0, Math.floor(fx0)), ix1 = Math.min(sx1 - 1, Math.ceil(fx1) - 1);
      let r = 0, g = 0, b = 0, wt = 0;
      for (let sy = iy0; sy <= iy1; sy++) {
        const wy = Math.min(fy1, sy + 1) - Math.max(fy0, sy);
        if (wy <= 0) continue;
        for (let sx = ix0; sx <= ix1; sx++) {
          const wx = Math.min(fx1, sx + 1) - Math.max(fx0, sx);
          if (wx <= 0) continue;
          const w = wx * wy, p = (sy * srcW + sx) * 4;
          r += rgba[p] * w; g += rgba[p + 1] * w; b += rgba[p + 2] * w; wt += w;
        }
      }
      const o = (dy * dstW + dx) * 4;
      if (wt > 0) { out[o] = Math.round(r / wt); out[o + 1] = Math.round(g / wt); out[o + 2] = Math.round(b / wt); }
      out[o + 3] = 255;
    }
  }
  return out;
}

function sampleCardRect(rgba, srcW, srcH, cardToSrc, [l, t, r, b], outW, outH) {
  const native = [[l, t], [r, t], [r, b], [l, b]].map(([x, y]) => applyHomography(cardToSrc, x, y));
  const h = computeHomography([[0, 0], [outW, 0], [outW, outH], [0, outH]], native);
  return h ? { rgba: warpPerspectiveRgba(rgba, srcW, srcH, h, outW, outH, true), native } : null;
}

// --- Frame visibility guard (set_crops._absence_frame_visible) ---

function railWidth(band, rows, cols) {
  const first = new Float32Array(rows);
  for (let r = 0; r < rows; r++) {
    let found = 18;
    const base = r * cols;
    for (let c = 0; c < cols - 1; c++) {
      if (band[base + c] > 26 && band[base + c + 1] > 26) { found = c; break; }
    }
    first[r] = found;
  }
  const p10 = percentileFloat(first, 10);
  const p50 = percentileFloat(first, 50);
  const p90 = percentileFloat(first, 90);
  return (p90 - p10) <= 2 ? p50 : 0;
}

export function hasEvenCardBorder(rgba, srcW, srcH, corners) {
  if (!rgba || srcW <= 0 || srcH <= 0 || !Array.isArray(corners) || corners.length !== 4) return false;
  const tw = 200, th = 280;
  const h = computeHomography([[0, 0], [tw, 0], [tw, th], [0, th]], corners.map(([x, y]) => [x * srcW, y * srcH]));
  if (!h) return false;
  const thumb = warpPerspectiveRgba(rgba, srcW, srcH, h, tw, th, true);
  const ch = [[], [], []];
  const collect = (x0, y0, x1, y1) => {
    for (let y = y0; y < y1; y++) {
      for (let x = x0; x < x1; x++) {
        const p = (y * tw + x) * 4;
        ch[0].push(thumb[p]); ch[1].push(thumb[p + 1]); ch[2].push(thumb[p + 2]);
      }
    }
  };
  collect(0, 28, 2, th - 28);
  collect(tw - 2, 28, tw, th - 28);
  collect(20, 0, tw - 20, 2);
  collect(20, th - 2, tw - 20, th);
  const border = [medianFloat(ch[0]), medianFloat(ch[1]), medianFloat(ch[2])];
  const bMax = Math.max(...border), bMin = Math.min(...border), bMean = (border[0] + border[1] + border[2]) / 3;
  if (bMax - bMin > 24 || (bMean > 70 && bMean < 190)) return false;
  const edgeDev = new Float32Array(ch[0].length);
  for (let i = 0; i < edgeDev.length; i++) {
    edgeDev[i] = Math.max(Math.abs(ch[0][i] - border[0]), Math.abs(ch[1][i] - border[1]), Math.abs(ch[2][i] - border[2]));
  }
  if (percentileFloat(edgeDev, 95) > 18) return false;
  const dist = (x, y) => {
    const p = (y * tw + x) * 4;
    return Math.max(Math.abs(thumb[p] - border[0]), Math.abs(thumb[p + 1] - border[1]), Math.abs(thumb[p + 2] - border[2]));
  };
  const leftBand = new Float32Array(169 * 18), rightBand = new Float32Array(169 * 18);
  for (let y = 50; y < 219; y++) {
    const r = y - 50;
    for (let x = 0; x < 18; x++) {
      leftBand[r * 18 + x] = dist(x, y);
      rightBand[r * 18 + x] = dist(tw - 1 - x, y);
    }
  }
  const topBand = new Float32Array(120 * 18), botBand = new Float32Array(120 * 18);
  for (let x = 40; x < 160; x++) {
    const r = x - 40;
    for (let y = 0; y < 18; y++) {
      topBand[r * 18 + y] = dist(x, y);
      botBand[r * 18 + y] = dist(x, th - 1 - y);
    }
  }
  const widths = [railWidth(leftBand, 169, 18), railWidth(rightBand, 169, 18), railWidth(topBand, 120, 18)];
  const wMin = Math.min(...widths), wMax = Math.max(...widths);
  if (wMin >= 5.5 && wMax <= 10 && (wMax - wMin) <= 2) return true;
  const bottom = railWidth(botBand, 120, 18);
  const wMed = medianFloat(widths);
  return wMin >= 8.5 && wMax <= 13.5 && (wMax - wMin) <= 3 && bottom >= 8.5 && bottom <= 15 && Math.abs(bottom - wMed) <= 3.5;
}

export function isAbsenceFrameVisible(srcW, srcH, corners, rgba = null) {
  if (!Array.isArray(corners) || corners.length !== 4 || srcW <= 0 || srcH <= 0) return false;
  const pts = corners.map(([x, y]) => [x * srcW, y * srcH]);
  if (pts.every(([x, y]) => x >= 2 && y >= 2 && x <= srcW - 2 && y <= srcH - 2)) return true;
  // Guide-cropped whole card: corners lie within 1.5% of image corners with ~63:88 aspect.
  const full = [[0, 0], [srcW, 0], [srcW, srcH], [0, srcH]];
  let minMaxOff = Infinity;
  for (let shift = 0; shift < 4; shift++) {
    let m = 0;
    for (let i = 0; i < 4; i++) {
      const f = full[(i + shift) % 4];
      m = Math.max(m, Math.abs(pts[i][0] - f[0]) / srcW, Math.abs(pts[i][1] - f[1]) / srcH);
    }
    if (m < minMaxOff) minMaxOff = m;
  }
  if (minMaxOff > 0.015) return false;
  const nw = Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]);
  const nh = Math.hypot(pts[3][0] - pts[0][0], pts[3][1] - pts[0][1]);
  if (!(nh > 0 && Math.abs(nw / nh - 0.716) <= 0.025)) return false;
  if (rgba) return hasEvenCardBorder(rgba, srcW, srcH, corners);
  return true;
}

// --- Legacy footer absence patch (set_footer_absence.patch) ---

export function detectLegacyFooterPatch(rgba, srcW, srcH, cardToSrc) {
  if (!rgba || !cardToSrc || srcW <= 0 || srcH <= 0) return null;
  const left = 32, top = 1240, width = 750, height = 136;
  const native = [[left, top], [left + width, top], [left + width, top + height], [left, top + height]]
    .map(([x, y]) => applyHomography(cardToSrc, x, y));
  for (const [x, y] of native) {
    if (!Number.isFinite(x) || !Number.isFinite(y) || x < 1 || y < 1 || x >= srcW - 1 || y >= srcH - 1) return null;
  }
  if (polyArea(native) < width * height * 0.18) return null;
  const h = computeHomography([[0, 0], [width, 0], [width, height], [0, height]], native);
  if (!h) return null;
  const panel = warpPerspectiveRgba(rgba, srcW, srcH, h, width, height, true);

  const ch = [[], [], []];
  for (let y = height - 5; y < height; y++) {
    for (let x = 0; x < 310; x++) {
      const p = (y * width + x) * 4;
      ch[0].push(panel[p]); ch[1].push(panel[p + 1]); ch[2].push(panel[p + 2]);
    }
  }
  const border = [medianOf(ch[0]), medianOf(ch[1]), medianOf(ch[2])];
  const bMax = Math.max(...border), bMin = Math.min(...border), bMean = (border[0] + border[1] + border[2]) / 3;
  if (bMax - bMin > 32 || (bMean > 72 && bMean < 178)) return null;

  const delta = new Float32Array(width * height);
  for (let i = 0, p = 0; i < delta.length; i++, p += 4) {
    delta[i] = Math.max(Math.abs(panel[p] - border[0]), Math.abs(panel[p + 1] - border[1]), Math.abs(panel[p + 2] - border[2]));
  }
  const bottom = [], strengths = [], band = new Float32Array(height), smoothed = new Float32Array(height);
  for (const bx of [12, 95, 180, 290]) {
    for (let y = 0; y < height; y++) {
      const vals = delta.subarray(y * width + bx, y * width + bx + 38);
      band[y] = medianFloat(vals);
    }
    for (let y = 0; y < height; y++) {
      let sum = 0;
      for (let k = -2; k <= 2; k++) { const yy = y + k; if (yy >= 0 && yy < height) sum += band[yy]; }
      smoothed[y] = sum / 5;
    }
    let at = 0, bestT = -Infinity;
    for (let i = 0; i < 52; i++) {
      const t = smoothed[72 + i] - smoothed[80 + i];
      if (t > bestT) { bestT = t; at = i; }
    }
    if (bestT >= 15 && smoothed[Math.min(at + 88, height - 3)] <= 31) {
      bottom.push(at + 76);
      strengths.push(bestT);
    }
  }
  if (bottom.length < 3 || Math.max(...bottom) - Math.min(...bottom) > 8 || medianOf(strengths) < 20) return null;

  const edge = Math.trunc(medianOf(bottom));
  const cy0 = Math.max(0, edge - 85), cy1 = Math.min(height, edge - 15), cx0 = 115, cx1 = 720;
  if (cy1 <= cy0) return null;
  const cw = cx1 - cx0, chH = cy1 - cy0;
  const credit = rgbaRectToGrayF32(panel, width, cx0, cy0, cx1, cy1);
  const creditBlur = gaussianBlurF32(credit, cw, chH, 4, 2);
  const creditMask = new Uint8Array(cw * chH);
  for (let i = 0; i < creditMask.length; i++) if (Math.abs(credit[i] - creditBlur[i]) > 22) creditMask[i] = 1;
  const letterCount = connectedComponentsStats(creditMask, cw, chH)
    .filter((s) => s.w >= 2 && s.w <= 31 && s.h >= 5 && s.h <= 27 && s.area >= 9).length;
  if (letterCount < 5) return null;

  const sy0 = Math.max(0, edge - 22), sy1 = Math.min(height, edge - 5), sx0 = 18, sx1 = 117;
  if (sy1 <= sy0) return null;
  const sw = sx1 - sx0, sh = sy1 - sy0;
  const slot = rgbaRectToGrayF32(panel, width, sx0, sy0, sx1, sy1);
  const visible = gaussianBlurF32(slot, sw, sh, 2, 1);
  const visBlur = gaussianBlurF32(visible, sw, sh, 4, 2);
  const visDetail = new Float32Array(sw * sh);
  for (let i = 0; i < visDetail.length; i++) visDetail[i] = Math.abs(visible[i] - visBlur[i]);
  if (percentileFloat(visDetail, 91) > 19) return null;
  if (percentileFloat(slot, 90) - percentileFloat(slot, 10) < 3 || medianFloat(slot) > 237) return null;

  return resizeRgbaArea(panel, width, 8, Math.max(0, edge - 45), 162, Math.min(height, edge + 7), 128, 48);
}

// --- Unmarked symbol context patch (set_crops._type_context) ---

function findLineRows(view, vw, vh, x0L, x1L, x0R, x1R) {
  const starts = 40, nStarts = 74, hMin = 52, nH = 44;
  const pairs = [];
  for (const [xa, xb] of [[x0L, x1L], [x0R, x1R]]) {
    const sw = xb - xa;
    const gray = rgbaRectToGrayF32(view, vw, xa, 0, xb, vh);
    const change = new Float32Array(Math.max(0, vh - 2));
    const diffs = new Float32Array(sw);
    for (let y = 0; y < vh - 2; y++) {
      for (let x = 0; x < sw; x++) diffs[x] = Math.abs(gray[(y + 2) * sw + x] - gray[y * sw + x]);
      change[y] = medianFloat(diffs);
    }
    const mat = new Float32Array(nStarts * nH);
    for (let r = 0; r < nStarts; r++) {
      const s = starts + r;
      for (let c = 0; c < nH; c++) {
        const up = change[s], lo = change[s + hMin + c], wk = Math.min(up, lo);
        if (wk >= 23) mat[r * nH + c] = wk + 0.15 * (up + lo);
      }
    }
    pairs.push(mat);
  }
  const [near, far] = pairs;
  const nearby = new Float32Array(nStarts * nH);
  for (let r = 0; r < nStarts; r++) {
    const r0 = Math.max(0, r - 14), r1 = Math.min(nStarts - 1, r + 14);
    for (let c = 0; c < nH; c++) {
      const c0 = Math.max(0, c - 4), c1 = Math.min(nH - 1, c + 4);
      let mx = 0;
      for (let rr = r0; rr <= r1; rr++) for (let cc = c0; cc <= c1; cc++) if (far[rr * nH + cc] > mx) mx = far[rr * nH + cc];
      nearby[r * nH + c] = mx;
    }
  }
  let bestVal = 0, bestR = -1, bestC = -1;
  for (let r = 0; r < nStarts; r++) {
    for (let c = 0; c < nH; c++) {
      const idx = r * nH + c, common = Math.min(near[idx], nearby[idx]);
      if (common > 0) {
        const sc = common + 0.12 * (near[idx] + nearby[idx]);
        if (sc > bestVal) { bestVal = sc; bestR = r; bestC = c; }
      }
    }
  }
  if (bestR < 0) return null;
  const leftTop = starts + bestR, leftPair = [leftTop, leftTop + hMin + bestC];
  let farVal = -1, farR = bestR, farC = bestC;
  for (let r = Math.max(0, bestR - 14); r <= Math.min(nStarts - 1, bestR + 14); r++) {
    for (let c = Math.max(0, bestC - 4); c <= Math.min(nH - 1, bestC + 4); c++) {
      const v = far[r * nH + c];
      if (v > farVal) { farVal = v; farR = r; farC = c; }
    }
  }
  const rightTop = starts + farR, rightPair = [rightTop, rightTop + hMin + farC];
  return [leftPair, rightPair];
}

function findTypeTextEnd(panel, pw, x0, y0, x1, y1) {
  const tw = x1 - x0, th = y1 - y0;
  const grayF = rgbaRectToGrayF32(panel, pw, x0, y0, x1, y1);
  const blurred = gaussianBlurF32(grayF, tw, th, 3, 1);
  const blurU8 = new Uint8Array(tw * th);
  for (let i = 0; i < blurU8.length; i++) blurU8[i] = clamp(Math.round(blurred[i]), 0, 255);
  const med = medianBlurU8(blurU8, tw, th, 8);
  const mask = new Uint8Array(tw * th);
  for (let i = 0; i < mask.length; i++) if (Math.abs(blurU8[i] - med[i]) > 25) mask[i] = 1;
  const letters = connectedComponentsStats(mask, tw, th)
    .filter((s) => s.w >= 3 && s.w <= 46 && s.h >= 13 && s.h <= 53 && s.area >= 14 && s.x > 4)
    .map((s) => [s.x, s.x + s.w, s.y + s.h]);
  let bestLen = 0, bestEnd = null;
  for (const [lx, , base] of letters) {
    if (lx >= 125) continue;
    const row = letters.filter(([s, , b]) => s >= lx && Math.abs(b - base) <= 6).sort((a, b) => a[0] - b[0]);
    if (row.filter(([s]) => s <= lx + 200).length < 3) continue;
    const run = [];
    for (const [s, e] of row) {
      if (run.length && s - run[run.length - 1] > 120) break;
      run.push(e);
    }
    if (run.length >= 3) {
      const end = Math.max(...run);
      if (run.length > bestLen || (run.length === bestLen && (bestEnd === null || end > bestEnd))) {
        bestLen = run.length;
        bestEnd = end;
      }
    }
  }
  return bestEnd;
}

function isClearPaper(panel, pw, stockBox, slotBox) {
  const texture = ([x0, y0, x1, y1]) => {
    const rw = x1 - x0, rh = y1 - y0, crop = new Uint8Array(rw * rh * 4);
    for (let y = 0; y < rh; y++) {
      const s = ((y0 + y) * pw + x0) * 4;
      crop.set(panel.subarray(s, s + rw * 4), y * rw * 4);
    }
    const smooth = gaussianBlurRgba(crop, rw, rh, 5, 1.6);
    const gray = rgbaRectToGrayF32(smooth, rw, 0, 0, rw, rh);
    return { smooth, grad: sobelMagnitude(gray, rw, rh), w: rw, h: rh };
  };
  const adj = texture(stockBox), scn = texture(slotBox);
  if (!adj.w || !scn.w) return false;
  const ch = [[], [], []];
  for (let i = 0; i < adj.smooth.length; i += 4) { ch[0].push(adj.smooth[i]); ch[1].push(adj.smooth[i + 1]); ch[2].push(adj.smooth[i + 2]); }
  const bg = [medianOf(ch[0]), medianOf(ch[1]), medianOf(ch[2])];
  const scCh = [[], [], []];
  for (let i = 0; i < scn.smooth.length; i += 4) { scCh[0].push(scn.smooth[i]); scCh[1].push(scn.smooth[i + 1]); scCh[2].push(scn.smooth[i + 2]); }
  const scMed = [medianOf(scCh[0]), medianOf(scCh[1]), medianOf(scCh[2])];
  if (Math.max(Math.abs(scMed[0] - bg[0]), Math.abs(scMed[1] - bg[1]), Math.abs(scMed[2] - bg[2])) > 29) return false;

  const contrast = new Float32Array(scn.w * scn.h);
  for (let i = 0, p = 0; i < contrast.length; i++, p += 4) {
    contrast[i] = Math.max(Math.abs(scn.smooth[p] - bg[0]), Math.abs(scn.smooth[p + 1] - bg[1]), Math.abs(scn.smooth[p + 2] - bg[2]));
  }
  const variation = new Float32Array(adj.w * adj.h);
  for (let i = 0, p = 0; i < variation.length; i++, p += 4) {
    variation[i] = Math.max(Math.abs(adj.smooth[p] - bg[0]), Math.abs(adj.smooth[p + 1] - bg[1]), Math.abs(adj.smooth[p + 2] - bg[2]));
  }
  if (percentileFloat(contrast, 98) > Math.min(98, 28 + 1.95 * percentileFloat(variation, 95))) return false;
  if (percentileFloat(scn.grad, 98) > Math.min(98, 22 + 1.9 * percentileFloat(adj.grad, 98))) return false;

  const ink = new Uint8Array(scn.w * scn.h);
  for (let i = 0; i < ink.length; i++) if (contrast[i] > 65 && scn.grad[i] > 95) ink[i] = 1;
  if (connectedComponentsStats(ink, scn.w, scn.h).some((s) => s.area >= 4)) return false;

  for (let part = 0; part < 4; part++) {
    const px0 = Math.floor((part * scn.w) / 4), px1 = Math.floor(((part + 1) * scn.w) / 4);
    if (px1 <= px0) continue;
    let total = 0, white = 0, dark = 0;
    for (let y = 0; y < scn.h; y++) for (let x = px0; x < px1; x++) {
      const p = (y * scn.w + x) * 4;
      const mn = Math.min(scn.smooth[p], scn.smooth[p + 1], scn.smooth[p + 2]);
      const mx = Math.max(scn.smooth[p], scn.smooth[p + 1], scn.smooth[p + 2]);
      total++;
      if (mn > 237) white++;
      if (mx < 15) dark++;
    }
    if (white / total > 0.18 || dark / total > 0.35) return false;
  }
  return medianFloat(scn.grad) >= 0.22 * medianFloat(adj.grad);
}

export function inspectUnmarkedSymbolContext(rgba, srcW, srcH, cardToSrc, region = [680, 705, 974, 930]) {
  if (!rgba || !cardToSrc || srcW <= 0 || srcH <= 0) return { located: false, patch: null };
  const left = 40, right = 975, upper = region[1], lower = region[3];
  const vw = right - left, vh = lower - upper;
  const view = sampleCardRect(rgba, srcW, srcH, cardToSrc, [left, upper, right, lower], vw, vh);
  if (!view) return { located: false, patch: null };
  const sides = findLineRows(view.rgba, vw, vh, 110, 300, 610, 785);
  if (!sides) return { located: false, patch: null };
  const [near, far] = sides;
  const frameAt = (x, idx) => upper + near[idx] + ((far[idx] - near[idx]) * (x - 245)) / 492.5;
  const frame = [[left, frameAt(left, 0)], [right, frameAt(right, 0)], [right, frameAt(right, 1)], [left, frameAt(left, 1)]];
  const targetToFrame = computeHomography([[0, 34], [vw, 34], [vw, 104], [0, 104]], frame);
  if (!targetToFrame) return { located: false, patch: null };
  const native = [[0, 0], [vw, 0], [vw, 139], [0, 139]]
    .map(([x, y]) => applyHomography(targetToFrame, x, y))
    .map(([x, y]) => applyHomography(cardToSrc, x, y));
  for (const [x, y] of native) {
    if (!Number.isFinite(x) || !Number.isFinite(y) || x < 1 || y < 1 || x > srcW - 2 || y > srcH - 2) {
      return { located: false, patch: null };
    }
  }
  const hL = Math.hypot(native[3][0] - native[0][0], native[3][1] - native[0][1]);
  const hR = Math.hypot(native[2][0] - native[1][0], native[2][1] - native[1][1]);
  if (Math.min(hL, hR) < 42) return { located: false, patch: null };
  const panelToSrc = computeHomography([[0, 0], [vw, 0], [vw, 139], [0, 139]], native);
  if (!panelToSrc) return { located: false, patch: null };
  const panel = warpPerspectiveRgba(rgba, srcW, srcH, panelToSrc, vw, 140, true);

  const borders = [];
  for (const [y0, y1] of [[4, 30], [109, 136]]) {
    let bestStr = -1, bestIdx = 0;
    const xStart = 845 - left, xEnd = 936 - left;
    const colVals = new Float32Array(y1 - y0);
    for (let x = xStart; x < xEnd; x++) {
      for (let y = y0; y < y1; y++) {
        const p0 = (y * vw + x) * 4, p1 = (y * vw + x + 3) * 4;
        colVals[y - y0] = Math.max(Math.abs(panel[p1] - panel[p0]), Math.abs(panel[p1 + 1] - panel[p0 + 1]), Math.abs(panel[p1 + 2] - panel[p0 + 2]));
      }
      const m = medianFloat(colVals);
      if (m > bestStr) { bestStr = m; bestIdx = x - xStart; }
    }
    if (bestStr < 23) return { located: false, patch: null };
    borders.push(845 + bestIdx);
  }
  if (Math.abs(borders[0] - borders[1]) > 42) return { located: false, patch: null };
  const boundary = Math.max(borders[0], borders[1]);
  const textEndRel = findTypeTextEnd(panel, vw, 65 - left, 41, 620 - left, 98);
  if (textEndRel === null) return { located: false, patch: null };
  if (!isClearPaper(panel, vw, [575 - left, 48, 708 - left, 91], [744 - left, 48, boundary - 2 - left, 91])) {
    return { located: true, patch: null };
  }
  const textEnd = textEndRel + 65;
  const ctxH = 95, ctxRgba = new Uint8Array(vw * ctxH * 4);
  ctxRgba.set(panel.subarray(22 * vw * 4, 117 * vw * 4));
  const blurredCtx = gaussianBlurRgba(ctxRgba, vw, ctxH, 3, 0.9);
  const bounds = [textEnd - 31, textEnd + 4, 710, boundary, 960];
  const widths = [32, 18, 94, 16];
  const out = new Uint8Array(160 * 96 * 4);
  let dx = 0;
  for (let i = 0; i < widths.length; i++) {
    const sx0 = clamp(bounds[i] - left, 0, vw - 1), sx1 = clamp(bounds[i + 1] - left, sx0 + 1, vw);
    const seg = resizeRgbaArea(blurredCtx, vw, sx0, 0, sx1, ctxH, widths[i], 96);
    for (let y = 0; y < 96; y++) out.set(seg.subarray(y * widths[i] * 4, (y + 1) * widths[i] * 4), (y * 160 + dx) * 4);
    dx += widths[i];
  }
  return { located: true, patch: out };
}

export function detectUnmarkedSymbolPatch(rgba, srcW, srcH, cardToSrc, region = [680, 705, 974, 930]) {
  return inspectUnmarkedSymbolContext(rgba, srcW, srcH, cardToSrc, region).patch;
}
