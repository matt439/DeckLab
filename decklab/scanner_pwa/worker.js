/* Deck Lab Scanner — ES Module Web Worker ONNX Runtime Web inference engine.
 * Pure TypedArray image preprocessing (zero opencv.js), sequential 6-model loader
 * with Cache API + DecompressionStream("gzip"), constrained CTC decoder, calibrated
 * set/symbol classifiers, and foil star vs nonfoil dot geometry analyzer. */

export const SCENE_SIZE = 640, WINDOW_SIZE = 256, MIN_ORIENTATION = 0.5, MIN_CARD_EDGE = 60;
export const REVIEW_SCORE = 0.60, STRONG_SCORE = 0.75, STRONG_MARGIN = 0.08;
export const BLANK_ILLUSTRATION = "8cef2ecb-4c23-4af8-940e-86a381e92330";
export const CODE_LP_FLOOR = -8.0, NUM_LP_FLOOR = -9.0, SINGLE_TOT_FLOOR = -18.0, SINGLE_MARGIN = 5.0;
export const LANGUAGES = {
  EN: "en", DE: "de", FR: "fr", IT: "it", ES: "es", SP: "es", PT: "pt",
  JP: "ja", JA: "ja", KO: "ko", KR: "ko", RU: "ru", CS: "zhs", CT: "zht",
};

const SEPS_CODE = ["", "·", " ", "-", ".", "*", "O", "I", "A", "E"];
const RARITY_PREFIXES = ["C", "U", "R", "M", "L", "S", "P"];
const CACHE_NAME = "decklab-scanner-pwa-v1";
const NEG_INF = -1e18;

const state = {
  ort: null, manifest: null, mode: "wasm-1t", effectiveMode: "wasm-1t",
  sessions: {}, metas: {}, alphabet: [], catalogue: null, webgpuFallbacks: new Set(),
  arts: null, searchMask: null, printings: null, illusIndex: null, ready: false,
};

export function foldName(text) {
  return String(text || "").replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"')
    .normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/\s*\/\/\s*/g, " // ")
    .trim().replace(/\s+/g, " ").toLowerCase();
}

export function decodeFinishes(mask) {
  const out = [];
  if (mask & 1) out.push("nonfoil");
  if (mask & 2) out.push("foil");
  if (mask & 4) out.push("etched");
  return out.length ? out : ["nonfoil"];
}

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);

function percentileSorted(sorted, pct) {
  if (!sorted.length) return 0;
  const idx = clamp((pct / 100) * (sorted.length - 1), 0, sorted.length - 1);
  const lo = Math.floor(idx), hi = Math.min(sorted.length - 1, lo + 1);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
}

function medianOf(arr) {
  if (!arr.length) return 0;
  const c = Array.from(arr).sort((a, b) => a - b), m = c.length >> 1;
  return c.length % 2 ? c[m] : 0.5 * (c[m - 1] + c[m]);
}

function disposeTensor(t) {
  try { if (t && typeof t.dispose === "function") t.dispose(); } catch (_) { /* noop */ }
}

// --- Pure TypedArray perspective geometry & resampling ---------------------

export function computeHomography(srcQuad, dstQuad) {
  const a = Array.from({ length: 8 }, () => new Float64Array(9));
  for (let i = 0; i < 4; i++) {
    const [x, y] = srcQuad[i], [u, v] = dstQuad[i];
    const r0 = a[2 * i], r1 = a[2 * i + 1];
    r0[0] = x; r0[1] = y; r0[2] = 1; r0[6] = -x * u; r0[7] = -y * u; r0[8] = u;
    r1[3] = x; r1[4] = y; r1[5] = 1; r1[6] = -x * v; r1[7] = -y * v; r1[8] = v;
  }
  for (let col = 0; col < 8; col++) {
    let pivot = col, best = Math.abs(a[col][col]);
    for (let r = col + 1; r < 8; r++) if (Math.abs(a[r][col]) > best) { best = Math.abs(a[r][col]); pivot = r; }
    if (best < 1e-12) return null;
    if (pivot !== col) { const t = a[col]; a[col] = a[pivot]; a[pivot] = t; }
    const pRow = a[col], div = pRow[col];
    for (let j = col; j <= 8; j++) pRow[j] /= div;
    for (let r = 0; r < 8; r++) {
      if (r === col || !a[r][col]) continue;
      const f = a[r][col];
      for (let j = col; j <= 8; j++) a[r][j] -= f * pRow[j];
    }
  }
  return new Float64Array([a[0][8], a[1][8], a[2][8], a[3][8], a[4][8], a[5][8], a[6][8], a[7][8], 1]);
}

export function invert3x3(m) {
  const [a, b, c, d, e, f, g, h, i] = m;
  const c00 = e * i - f * h, c01 = -(d * i - f * g), c02 = d * h - e * g;
  const c10 = -(b * i - c * h), c11 = a * i - c * g, c12 = -(a * h - b * g);
  const c20 = b * f - c * e, c21 = -(a * f - c * d), c22 = a * e - b * d;
  const det = a * c00 + b * c01 + c * c02;
  if (Math.abs(det) < 1e-12) return null;
  const k = 1 / det;
  return new Float64Array([c00 * k, c10 * k, c20 * k, c01 * k, c11 * k, c21 * k, c02 * k, c12 * k, c22 * k]);
}

export function applyHomography(h, x, y) {
  const d = h[6] * x + h[7] * y + h[8];
  return Math.abs(d) < 1e-12 ? [0, 0] : [(h[0] * x + h[1] * y + h[2]) / d, (h[3] * x + h[4] * y + h[5]) / d];
}

function sampleRgbaAt(rgba, srcW, srcH, sx, sy, out, o, copyAlpha = false) {
  const maxX = srcW - 1, maxY = srcH - 1;
  sx = clamp(sx, 0, maxX); sy = clamp(sy, 0, maxY);
  const x0 = sx | 0, y0 = sy | 0, x1 = x0 < maxX ? x0 + 1 : maxX, y1 = y0 < maxY ? y0 + 1 : maxY;
  const fx = sx - x0, fy = sy - y0;
  const w00 = (1 - fx) * (1 - fy), w10 = fx * (1 - fy), w01 = (1 - fx) * fy, w11 = fx * fy;
  const i00 = (y0 * srcW + x0) * 4, i10 = (y0 * srcW + x1) * 4;
  const i01 = (y1 * srcW + x0) * 4, i11 = (y1 * srcW + x1) * 4;
  out[o] = (rgba[i00] * w00 + rgba[i10] * w10 + rgba[i01] * w01 + rgba[i11] * w11 + 0.5) | 0;
  out[o + 1] = (rgba[i00 + 1] * w00 + rgba[i10 + 1] * w10 + rgba[i01 + 1] * w01 + rgba[i11 + 1] * w11 + 0.5) | 0;
  out[o + 2] = (rgba[i00 + 2] * w00 + rgba[i10 + 2] * w10 + rgba[i01 + 2] * w01 + rgba[i11 + 2] * w11 + 0.5) | 0;
  out[o + 3] = copyAlpha ? ((rgba[i00 + 3] * w00 + rgba[i10 + 3] * w10 + rgba[i01 + 3] * w01 + rgba[i11 + 3] * w11 + 0.5) | 0) : 255;
}

export function warpPerspectiveRgba(rgba, srcW, srcH, dstToSrcH, dstW, dstH, borderReplicate = true) {
  const out = new Uint8Array(dstW * dstH * 4);
  const [h0, h1, h2, h3, h4, h5, h6, h7, h8] = dstToSrcH;
  const maxX = srcW - 1, maxY = srcH - 1;
  for (let dy = 0; dy < dstH; dy++) {
    const rowOff = dy * dstW * 4, ay = h1 * dy + h2, by = h4 * dy + h5, cy = h7 * dy + h8;
    for (let dx = 0; dx < dstW; dx++) {
      const denom = h6 * dx + cy;
      if (Math.abs(denom) < 1e-12) continue;
      const sx = (h0 * dx + ay) / denom, sy = (h3 * dx + by) / denom, o = rowOff + dx * 4;
      if (!borderReplicate && (sx < 0 || sx > maxX || sy < 0 || sy > maxY)) { out[o + 3] = 255; continue; }
      sampleRgbaAt(rgba, srcW, srcH, sx, sy, out, o, false);
    }
  }
  return out;
}

export function resizeRgbaBilinear(rgba, srcW, srcH, dstW, dstH) {
  if (srcW === dstW && srcH === dstH) return rgba instanceof Uint8Array ? rgba : new Uint8Array(rgba);
  const out = new Uint8Array(dstW * dstH * 4);
  const xr = srcW / dstW, yr = srcH / dstH;
  for (let y = 0; y < dstH; y++) {
    const sy = (y + 0.5) * yr - 0.5, rowOff = y * dstW * 4;
    for (let x = 0; x < dstW; x++) sampleRgbaAt(rgba, srcW, srcH, (x + 0.5) * xr - 0.5, sy, out, rowOff + x * 4, false);
  }
  return out;
}

export function sampleDetectorWindow(sceneRgba, width, height, centerX, centerY, side) {
  const out = new Uint8Array(WINDOW_SIZE * WINDOW_SIZE * 4);
  const step = side / WINDOW_SIZE;
  for (let row = 0; row < WINDOW_SIZE; row++) {
    const sy = (row - WINDOW_SIZE / 2) * step + centerY, rowOff = row * WINDOW_SIZE * 4;
    for (let col = 0; col < WINDOW_SIZE; col++) {
      sampleRgbaAt(sceneRgba, width, height, (col - WINDOW_SIZE / 2) * step + centerX, sy, out, rowOff + col * 4, true);
    }
  }
  return out;
}

function cardHomography(corners, srcW, srcH, cw, ch) {
  return computeHomography([[0, 0], [cw, 0], [cw, ch], [0, ch]], corners.map(([x, y]) => [x * srcW, y * srcH]));
}

function sampleCardRect(rgba, srcW, srcH, cardToSrc, [l, t, r, b], outW, outH) {
  const srcPts = [[l, t], [r, t], [r, b], [l, b]].map(([x, y]) => applyHomography(cardToSrc, x, y));
  const h = computeHomography([[0, 0], [outW, 0], [outW, outH], [0, outH]], srcPts);
  return h ? { rgba: warpPerspectiveRgba(rgba, srcW, srcH, h, outW, outH, true), h, srcPts } : null;
}

const rgbDist = (rgba, p, bg) => Math.max(Math.abs(rgba[p] - bg[0]), Math.abs(rgba[p + 1] - bg[1]), Math.abs(rgba[p + 2] - bg[2]));

export function isUsableQuad(quad, orientation, width, height) {
  if (!Number.isFinite(orientation) || orientation < MIN_ORIENTATION || !quad || quad.length !== 4) return false;
  for (const [x, y] of quad) {
    if (!Number.isFinite(x) || !Number.isFinite(y) || x < -0.15 * width || x > 1.15 * width || y < -0.15 * height || y > 1.15 * height) return false;
  }
  const edges = quad.map(([x, y], i) => [quad[(i + 1) % 4][0] - x, quad[(i + 1) % 4][1] - y]);
  for (let i = 0; i < 4; i++) if (edges[i][0] * edges[(i + 1) % 4][1] - edges[i][1] * edges[(i + 1) % 4][0] <= 0) return false;
  const lens = edges.map(([dx, dy]) => Math.hypot(dx, dy));
  return Math.min(lens[0] + lens[2], lens[1] + lens[3]) / 2 >= MIN_CARD_EDGE;
}

function rgbaToGray(rgba, w, h) {
  const gray = new Uint8Array(w * h);
  for (let i = 0, p = 0; i < gray.length; i++, p += 4) gray[i] = (77 * rgba[p] + 150 * rgba[p + 1] + 29 * rgba[p + 2]) >> 8;
  return gray;
}

function floodComponent(mask, w, h, start, visited, queue) {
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

function connectedComponentsStats(mask, w, h) {
  const visited = new Uint8Array(w * h), queue = new Int32Array(w * h), stats = [];
  for (let i = 0; i < mask.length; i++) if (mask[i] && !visited[i]) stats.push(floodComponent(mask, w, h, i, visited, queue));
  return stats;
}

// --- Constrained CTC decoder (exact port of decklab/lib/scan_ctc.py) -------

const logAdd = (a, b) => {
  const m = a > b ? a : b;
  return m <= NEG_INF / 2 ? NEG_INF : m + Math.log1p(Math.exp(-Math.abs(a - b)));
};

export function batchCtcLogprob(logProbs, steps, vocab, targetsList) {
  const out = new Float64Array(targetsList.length);
  if (!targetsList.length) return out;
  if (!steps) { out.fill(-1e9); return out; }
  for (let k = 0; k < targetsList.length; k++) {
    const target = targetsList[k], len = target.length;
    if (!len || steps < len) { out[k] = -1e9; continue; }
    const states = 2 * len + 1, ext = new Int32Array(states), skip2 = new Uint8Array(states);
    for (let i = 0; i < len; i++) ext[2 * i + 1] = target[i];
    for (let s = 2; s < states; s++) if (ext[s] !== 0 && ext[s] !== ext[s - 2]) skip2[s] = 1;
    let dp = new Float64Array(states).fill(NEG_INF), next = new Float64Array(states);
    dp[0] = logProbs[0]; dp[1] = logProbs[ext[1]];
    for (let t = 1; t < steps; t++) {
      const base = t * vocab;
      next.fill(NEG_INF);
      for (let s = 0; s < states; s++) {
        let prev = dp[s];
        if (s >= 1) prev = logAdd(prev, dp[s - 1]);
        if (s >= 2 && skip2[s]) prev = logAdd(prev, dp[s - 2]);
        if (prev > NEG_INF / 2) next[s] = prev + logProbs[base + ext[s]];
      }
      const tmp = dp; dp = next; next = tmp;
    }
    out[k] = logAdd(dp[states - 1], dp[Math.max(0, states - 2)]);
  }
  return out;
}

export function greedyDecode(logProbs, steps, vocab, alphabet) {
  let text = "", last = 0;
  for (let t = 0; t < steps; t++) {
    const base = t * vocab;
    let bestIdx = 0, bestVal = logProbs[base];
    for (let c = 1; c < vocab; c++) if (logProbs[base + c] > bestVal) { bestVal = logProbs[base + c]; bestIdx = c; }
    if (bestIdx && bestIdx !== last && bestIdx < alphabet.length) text += alphabet[bestIdx];
    last = bestIdx;
  }
  return text;
}

export function printedIdentity(setCode, number) {
  const code = String(setCode || "").toLowerCase(), num = String(number || "");
  if (code === "plst" && num.includes("-")) {
    const i = num.indexOf("-");
    return [num.slice(0, i).toLowerCase(), num.slice(i + 1)];
  }
  return [code, num];
}

export function footerIdentity(setCode, number, registry) {
  let [code, num] = printedIdentity(setCode, number);
  const row = registry && Object.hasOwn(registry, code) ? registry[code] : null;
  if (!row || !row.footer) return [[code], num];
  const f = row.footer;
  const fams = (f.printing_families && Object.hasOwn(f.printing_families, num) && f.printing_families[num]) || f.general_families || f.families || [code];
  const words = fams.map((w) => String(w).toLowerCase());
  if (row.set_type === "promo" && words.includes(row.parent) && /[ps]$/i.test(num) && /^\d+$/.test(num.slice(0, -1))) {
    num = num.slice(0, -1);
  }
  return [words.length ? words : [code], num];
}

function numberStrings(codePrt, numPrt, setSizes) {
  const digits = numPrt.replace(/\D/g, ""), suffix = numPrt.slice(digits.length).toUpperCase();
  const cands = new Set();
  if (!digits) return [numPrt.toUpperCase()];
  for (const nf of new Set([digits.padStart(4, "0") + suffix, digits.padStart(3, "0") + suffix, numPrt.toUpperCase()])) {
    cands.add(nf);
    for (const r of RARITY_PREFIXES) { cands.add(`${r} ${nf}`); cands.add(`${r}${nf}`); cands.add(`${nf} ${r}`); }
  }
  if (!suffix) {
    const numVal = parseInt(digits, 10);
    const totals = setSizes && Object.hasOwn(setSizes, codePrt) && Array.isArray(setSizes[codePrt]) ? setSizes[codePrt] : [];
    for (const total of totals) {
      if (numVal > total) continue;
      const totStr = total >= 100 ? String(total).padStart(3, "0") : String(total);
      for (const nf of [digits.padStart(3, "0"), digits.replace(/^0+/, "") || "0"]) {
        cands.add(`${nf}/${totStr}`);
        for (const r of ["C", "U", "R", "M"]) cands.add(`${nf}/${totStr} ${r}`);
      }
    }
  }
  return Array.from(cands);
}

function encodeStrings(strings, charToIdx) {
  const out = [];
  for (const text of strings) {
    const seq = [];
    let ok = true;
    for (const ch of text) { const idx = charToIdx.get(ch); if (idx === undefined) { ok = false; break; } seq.push(idx); }
    if (ok && seq.length) out.push(seq);
  }
  return out;
}

export function scoreLogprobs(codeLps, numLps, alphabet, paperList, registry = null, opts = {}) {
  if (!codeLps.length || !numLps.length || !paperList.length || !alphabet.length) return null;
  const charToIdx = new Map(alphabet.map((ch, i) => [ch, i])), setSizes = opts.setSizes || {};
  const allLangs = Object.keys(LANGUAGES).sort();
  const fastLangs = ["EN", ...allLangs.filter((t) => opts.hintLanguage && LANGUAGES[t] === opts.hintLanguage && t !== "EN")];
  const buildRows = (langTokens) => {
    const rows = [], seen = new Set();
    for (const p of paperList) {
      const [words, rawNum] = footerIdentity(p.set, p.collector_number, registry);
      const fNum = rawNum.toLowerCase().replace(/^0+(?=\d)/, "");
      for (const pCode of new Set(words.filter(Boolean))) {
        const keyStr = `${pCode}\0${fNum}`; if (seen.has(keyStr)) continue; seen.add(keyStr);
        const numIdxs = encodeStrings(numberStrings(pCode, fNum, setSizes), charToIdx);
        if (!numIdxs.length) continue;
        const codeByLang = new Map();
        for (const tok of langTokens) {
          const idxs = encodeStrings(SEPS_CODE.map((sep) => `${pCode.toUpperCase()}${sep}${tok}`), charToIdx);
          if (idxs.length) codeByLang.set(LANGUAGES[tok], [...(codeByLang.get(LANGUAGES[tok]) || []), ...idxs]);
        }
        if (codeByLang.size) rows.push({ key: [pCode, fNum], keyStr, numIdxs, codeByLang });
      }
    }
    return rows;
  };
  const scorePass = (rows) => {
    const uCodes = [], uCm = new Map(), uNums = [], uNm = new Map(), meta = [];
    const intern = (arr, map, seq) => { const k = seq.join(","); let i = map.get(k); if (i === undefined) { i = arr.length; map.set(k, i); arr.push(seq); } return i; };
    for (const row of rows) {
      const ciByLang = new Map();
      for (const [lang, seqs] of row.codeByLang) ciByLang.set(lang, seqs.map((s) => intern(uCodes, uCm, s)));
      meta.push({ key: row.key, keyStr: row.keyStr, ciByLang, ni: row.numIdxs.map((s) => intern(uNums, uNm, s)) });
    }
    if (!uCodes.length || !uNums.length) return new Map();
    const maxBatch = (lps, list) => {
      const best = new Float64Array(list.length).fill(-1e9);
      for (const lp of lps) { const sc = batchCtcLogprob(lp.data, lp.steps, lp.vocab, list); for (let i = 0; i < sc.length; i++) if (sc[i] > best[i]) best[i] = sc[i]; }
      return best;
    };
    const cb = maxBatch(codeLps, uCodes), nb = maxBatch(numLps, uNums), byKey = new Map();
    for (const m of meta) {
      let bn = -1e9, bestC = -1e9, bestLang = "";
      for (const i of m.ni) if (nb[i] > bn) bn = nb[i];
      for (const [lang, ci] of m.ciByLang) {
        let sc = -1e9; for (const i of ci) if (cb[i] > sc) sc = cb[i];
        if (sc > bestC) { bestC = sc; bestLang = lang; }
      }
      const tot = bestC + bn, prev = byKey.get(m.keyStr);
      if (!prev || tot > prev.tot) byKey.set(m.keyStr, { key: m.key, tot, codeLp: bestC, numLp: bn, language: bestLang });
    }
    return byKey;
  };
  const rows = buildRows(fastLangs); if (!rows.length) return null;
  const byKey = scorePass(rows); if (!byKey.size) return null;
  let bestCodeLp = -1e9;
  for (const v of byKey.values()) if (v.codeLp > bestCodeLp) bestCodeLp = v.codeLp;
  if (bestCodeLp < CODE_LP_FLOOR) {
    const rem = allLangs.filter((t) => !fastLangs.includes(t));
    if (rem.length) for (const [k, v] of scorePass(buildRows(rem))) if (!byKey.has(k) || v.tot > byKey.get(k).tot) byKey.set(k, v);
  }
  const ranked = Array.from(byKey.values()).sort((a, b) => b.tot - a.tot);
  const top = ranked[0], margin = top.tot - (ranked.length > 1 ? ranked[1].tot : -1e9);
  const accepted = top.codeLp >= CODE_LP_FLOOR && top.numLp >= NUM_LP_FLOOR && top.tot >= SINGLE_TOT_FLOOR && margin >= SINGLE_MARGIN;
  return { top1: top.key, language: top.language, tot: top.tot, codeLp: top.codeLp, numLp: top.numLp, margin, accepted, ranked: ranked.slice(0, 8) };
}

// --- Set crop localization & calibrated classification (scan_set_crops + scan_set_model) ---

function locateCodeBox(rgba, w, h) {
  const gray = rgbaToGray(rgba, w, h), sorted = Uint8Array.from(gray).sort();
  const floor = percentileSorted(sorted, 20), ceil = percentileSorted(sorted, 98.5);
  if (floor > 125 || ceil - floor < 30) return null;
  const thresh = floor + 0.49 * (ceil - floor), ink = new Uint8Array(w * h);
  for (let i = 0; i < gray.length; i++) if (gray[i] > thresh) ink[i] = 1;
  const boxes = connectedComponentsStats(ink, w, h)
    .filter((s) => s.area >= 3 && s.w < 100 && s.h < 35).map((s) => [s.x, s.y, s.x + s.w, s.y + s.h]);
  const letters = boxes.filter((b) => b[3] - b[1] >= 7 && b[3] - b[1] <= 25);
  const regMed = (x0, y0, x1, y1) => {
    const vals = [];
    for (let y = Math.max(0, y0); y < Math.min(h, y1); y++) for (let x = Math.max(0, x0); x < Math.min(w, x1); x++) vals.push(gray[y * w + x]);
    return medianOf(vals);
  };

  let strictBest = null;
  for (const [x, y, , bottom] of letters) {
    const lh = bottom - y;
    if (x < 17 || x > 85 || y + lh / 2 <= 44 || y + lh / 2 >= 100) continue;
    const row = boxes.filter((b) => b[0] >= x && Math.abs((b[1] + b[3] - y - bottom) / 2) <= lh * 0.32).sort((a, b) => a[0] - b[0]);
    for (let idx = 1; idx < Math.min(7, row.length - 1); idx++) {
      const prev = row[idx - 1], dot = row[idx], next = row[idx + 1], dotH = dot[3] - dot[1];
      if (dotH < 0.12 * lh || dotH > 0.85 * lh || dot[2] - dot[0] > 1.02 * lh) continue;
      if (dot[0] - prev[2] < 0.12 * lh || dot[0] - prev[2] > 1.25 * lh || next[0] - dot[2] < 0 || next[0] - dot[2] > 1.15 * lh || next[3] - next[1] < 0.65 * lh) continue;
      const word = row.slice(0, idx);
      if (word.some((b, i) => b[3] - b[1] < 0.62 * lh || (i > 0 && b[0] - word[i - 1][2] > 0.72 * lh)) || prev[2] - x < 1.1 * lh || prev[2] - x > 7 * lh) continue;
      const top = Math.min(...word.map((b) => b[1])), low = Math.max(...word.map((b) => b[3]));
      if (regMed(x - 3, top - 3, prev[2] + 3, low + 3) > 160) continue;
      const prec = letters.some((b) => x - b[2] >= 0 && x - b[2] <= 0.7 * lh && Math.abs(b[1] - y) <= 0.3 * lh) ? 1 : 0;
      const sc = Math.abs(x + 15 - 64) + 0.48 * Math.abs(y + lh / 2 + 1265 - 1338) + 50 * prec;
      if (!strictBest || sc < strictBest.sc) strictBest = { sc, box: [x, top, prev[2], low] };
    }
  }
  let anchorBest = null;
  for (const [x, y, , bottom] of letters) {
    const lh = bottom - y;
    if (x < 18 || x > 80 || y + lh / 2 <= 24 || y + lh / 2 >= 64 || lh < 9 || lh > 23) continue;
    const upper = letters.filter((b) => Math.abs(b[1] - y) <= 0.3 * lh && Math.abs(b[3] - bottom) <= 0.3 * lh);
    if (Math.min(...upper.map((b) => b[0])) !== x || upper.filter((b) => b[0] > x && b[0] < x + 6 * lh).length < 2) continue;
    const lower = letters.filter((b) => b[1] - y >= 1.12 * lh && b[1] - y <= 2.1 * lh && b[3] - b[1] >= 0.65 * lh && b[3] - b[1] <= 1.3 * lh).sort((a, b) => a[0] - b[0]);
    for (let i = 0; i < lower.length - 1; i++) {
      const lang = lower[i], last = lower[i + 1];
      if (lang[0] - x < 2.8 * lh || lang[0] - x > 9 * lh || last[0] - lang[2] < 0 || last[0] - lang[2] > 0.6 * lh || Math.abs(last[1] - lang[1]) > 0.24 * lh) continue;
      if (lower.some((b) => b[0] < lang[0] && b[3] - b[1] >= 0.85 * lh && lang[0] - b[2] >= 0 && lang[0] - b[2] < 0.7 * lh)) continue;
      let end = Math.round(lang[0] - 1.62 * lh), top = Math.min(lang[1], last[1]), low = Math.max(lang[3], last[3]);
      const vis = lower.filter((b) => b[0] >= x - 0.3 * lh && b[2] <= end + 0.3 * lh);
      if (!vis.length || regMed(x, top, end, low) > 130) continue;
      const sc = Math.abs(x + 15 - 64) + Math.abs((top + low) / 2 + 1265 - 1340);
      top = Math.min(top, ...vis.map((b) => b[1])); end = Math.max(end, ...vis.map((b) => b[2])); low = Math.max(low, ...vis.map((b) => b[3]));
      if (!anchorBest || sc < anchorBest.sc) anchorBest = { sc, box: [x, top, end, low] };
    }
  }
  if (anchorBest && (!strictBest || strictBest.box[0] - anchorBest.box[0] > 0.5 * (strictBest.box[3] - strictBest.box[1]))) return anchorBest.box;
  return strictBest ? strictBest.box : null;
}

function locateSymbolBox(rgba, w, h, minEdge = 8, maxHeight = 88) {
  const leftW = Math.min(150, w), gray = new Int16Array(h * leftW);
  for (let y = 0; y < h; y++) for (let x = 0; x < leftW; x++) {
    const p = (y * w + x) * 4;
    gray[y * leftW + x] = (77 * rgba[p] + 150 * rgba[p + 1] + 29 * rgba[p + 2]) >> 8;
  }
  const edges = new Float64Array(Math.max(0, h - 2)), diff = new Int16Array(leftW);
  for (let y = 0; y < h - 2; y++) {
    for (let x = 0; x < leftW; x++) diff[x] = Math.abs(gray[(y + 2) * leftW + x] - gray[y * leftW + x]);
    diff.sort(); edges[y] = diff[leftW >> 1];
  }
  let top = 50, topVal = -1, bottom = 108, botVal = -1;
  for (let y = 50; y < Math.min(106, edges.length); y++) if (edges[y] > topVal) { topVal = edges[y]; top = y; }
  for (let y = top + 58; y < Math.min(top + 95, edges.length); y++) if (edges[y] > botVal) { botVal = edges[y]; bottom = y; }
  if (Math.min(topVal, botVal) < minEdge) return null;
  const cy = (top + bottom) >> 1;
  const paper = [new Float64Array(h), new Float64Array(h), new Float64Array(h)];
  for (let y = 0; y < h; y++) {
    const c = [[], [], []];
    for (let x = 60; x < Math.min(119, w); x++) { const p = (y * w + x) * 4; c[0].push(rgba[p]); c[1].push(rgba[p + 1]); c[2].push(rgba[p + 2]); }
    for (let k = 0; k < 3; k++) paper[k][y] = medianOf(c[k]);
  }
  const y0 = Math.max(0, cy - 18), y1 = Math.min(h, cy + 18), spanY = Math.max(1, y1 - y0);
  const bg = paper.map((ch) => medianOf(ch.slice(y0, y1)));
  const cols = new Uint8Array(Math.min(250, w));
  for (let x = 0; x < cols.length; x++) {
    let hit = 0; for (let y = y0; y < y1; y++) if (rgbDist(rgba, (y * w + x) * 4, bg) > 42) hit++;
    if (hit / spanY > 0.15) cols[x] = 1;
  }
  const dil = new Uint8Array(cols.length), closed = new Uint8Array(cols.length);
  for (let x = 0; x < cols.length; x++) for (let k = -2; k <= 2; k++) if (cols[clamp(x + k, 0, cols.length - 1)]) { dil[x] = 1; break; }
  for (let x = 0; x < cols.length; x++) { closed[x] = 1; for (let k = -2; k <= 2; k++) if (!dil[clamp(x + k, 0, cols.length - 1)]) { closed[x] = 0; break; } }
  const runs = [];
  for (let x = 0; x < closed.length; ) { if (!closed[x]) { x++; continue; } const s = x; while (x < closed.length && closed[x]) x++; runs.push([s, x]); }
  for (let i = runs.length - 1; i >= 0; i--) {
    const [rx, right] = runs[i];
    if (right < 171 || right > 250 || right - rx < 15 || right - rx > 155) continue;
    let firstY = -1, lastY = -1;
    for (let y = top + 4; y < Math.min(h, bottom - 3); y++) {
      if (Math.max(Math.abs(paper[0][y] - bg[0]), Math.abs(paper[1][y] - bg[1]), Math.abs(paper[2][y] - bg[2])) >= 45) continue;
      let hit = 0; for (let x = rx; x < right; x++) if (rgbDist(rgba, (y * w + x) * 4, bg) > 42) hit++;
      if (hit / (right - rx) > 0.075) { if (firstY < 0) firstY = y; lastY = y; }
    }
    if (firstY >= 0 && lastY - firstY + 1 >= 12 && lastY - firstY + 1 <= maxHeight) return [rx, firstY, right, lastY + 1];
  }
  return null;
}

export function softmaxTemperature(logits, labels, temperature) {
  let maxL = -Infinity, sum = 0;
  for (let i = 0; i < logits.length; i++) if (logits[i] > maxL) maxL = logits[i];
  const weights = new Float64Array(logits.length);
  for (let i = 0; i < logits.length; i++) { weights[i] = Math.exp((logits[i] - maxL) / temperature); sum += weights[i]; }
  return labels.map((lbl, i) => [lbl, sum ? weights[i] / sum : 0]).sort((a, b) => b[1] - a[1]);
}

export function bindCatalogue(meta, registry, task) {
  if (!registry || !registry.sets) return meta;
  const aliases = {}, tentative = {};
  for (const [code, rec] of Object.entries(registry.sets)) {
    const cue = task === "symbol" ? rec.symbol : rec.footer;
    if (!cue) continue;
    for (const fam of cue.families || []) {
      const label = task === "symbol" ? registry.symbol_assets?.[fam]?.label : String(fam).toLowerCase();
      if (label) { aliases[label] = aliases[label] || []; if (!aliases[label].includes(code)) aliases[label].push(code); }
    }
    if (task === "code" && cue.status === "uncertain") (tentative[code] ||= new Set()).add(code);
  }
  if (task === "symbol" && registry.catalogue_icons) {
    for (const icon of Object.values(registry.catalogue_icons)) {
      if (!icon?.label) continue;
      for (const code of icon.sets || []) if (registry.sets[code]?.symbol?.status === "uncertain") (tentative[icon.label] ||= new Set()).add(code);
    }
  }
  const filteredAliases = {};
  for (const [lbl, vals] of Object.entries(meta.aliases || {})) {
    const allowed = new Set(aliases[lbl] || []);
    filteredAliases[lbl] = vals.filter((c) => allowed.has(c));
  }
  const catalogueMatches = {};
  for (const [lbl, setVals] of Object.entries(tentative)) catalogueMatches[lbl] = Array.from(setVals).sort();
  return { ...meta, aliases: filteredAliases, catalogue_matches: catalogueMatches };
}

export function classifySetScores(scores, metas) {
  const votes = {}, observed = {}, states = Object.fromEntries(Object.keys(metas).map((k) => [k, "unreadable"]));
  for (const [task, ranked] of Object.entries(scores)) {
    const meta = metas[task];
    if (!ranked?.length || !meta) continue;
    const [label, confidence] = ranked[0];
    if (label === "_unreadable" || label === "_absent" || meta.min_confidence === 1 || confidence < meta.min_confidence) continue;
    states[task] = "present";
    observed[task] = { label, confidence, catalogue_matches: meta.catalogue_matches?.[label] || [] };
    let aliases = meta.aliases?.[label] || [];
    if (task === "code" && !meta.catalogue_sha256 && !aliases.length) aliases = [label.toLowerCase()];
    if (aliases.length) votes[task] = aliases;
  }
  return { votes, states, observed };
}

// --- Foil star ★ vs nonfoil dot • geometry (exact port of scan_printing_footer.py) ---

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

// --- Candidate printing lookup & ranker ------------------------------------

function unpackPrinting(db, rowIdx) {
  const row = db.rows[rowIdx], setCode = row[1];
  return {
    name: db.names[row[0]], set: setCode, collector_number: row[2], finishes: decodeFinishes(row[3]),
    finish_mask: row[3], scryfall_id: row[4], illustration_id: row[5] >= 0 ? db.illustrations[row[5]] : "",
    set_name: row[6] || (db.sets && Object.hasOwn(db.sets, setCode) ? db.sets[setCode] : "") || setCode.toUpperCase(), rarity: row[7] || "", lang: row[8] || "en",
  };
}

const getPrintingsForName = (db, name) => {
  const k = foldName(name);
  const hits = db?.by_name && Object.hasOwn(db.by_name, k) ? db.by_name[k] : null;
  return Array.isArray(hits) ? hits.map((i) => unpackPrinting(db, i)) : [];
};
const getPrintingsForIllus = (db, idxMap, id) => {
  const idx = id && idxMap ? idxMap.get(id) : undefined;
  return idx === undefined ? [] : (db.by_illustration[idx] || []).map((i) => unpackPrinting(db, i));
};

export function rankCandidatePrintings({ artCandidates, titleMatchName, ctcResult, greedyCode, greedyNumber, setVotes, foilResult, printingsDb, illusIndex, registry }) {
  const poolMap = new Map(), artIllus = new Map(), artName = new Map();
  const add = (p) => { const k = `${p.set}:${p.collector_number}`; if (!poolMap.has(k)) poolMap.set(k, p); };
  for (const c of artCandidates || []) {
    if (c.illustration_id) { artIllus.set(c.illustration_id, Math.max(artIllus.get(c.illustration_id) || 0, c.score)); getPrintingsForIllus(printingsDb, illusIndex, c.illustration_id).forEach(add); }
    if (c.name) { const fn = foldName(c.name); artName.set(fn, Math.max(artName.get(fn) || 0, c.score)); getPrintingsForName(printingsDb, c.name).forEach(add); }
  }
  if (titleMatchName) getPrintingsForName(printingsDb, titleMatchName).forEach(add);
  if (!poolMap.size) return null;
  const codeVotes = new Set(setVotes?.code || []), symVotes = new Set(setVotes?.symbol || []);
  const ctcTop = ctcResult?.top1, normNum = (v) => String(v || "").toLowerCase().replace(/^0+(?=\d)/, "");
  const scored = Array.from(poolMap.values(), (p) => {
    let score = p.lang === "en" ? 0.5 : 0; const reasons = [];
    const artSc = artIllus.get(p.illustration_id) || 0, nameSc = artName.get(foldName(p.name)) || 0;
    if (artSc > 0) { score += 40 * artSc; reasons.push(`art:${artSc.toFixed(2)}`); }
    else if (nameSc > 0) { score += 16 * nameSc; reasons.push(`name:${nameSc.toFixed(2)}`); }
    if (titleMatchName && foldName(p.name) === foldName(titleMatchName)) { score += 12; reasons.push("title"); }
    const [words, fNum] = footerIdentity(p.set, p.collector_number, registry), fNorm = normNum(fNum), [prtSet] = printedIdentity(p.set, p.collector_number);
    if (ctcTop && words.includes(ctcTop[0]) && fNorm === normNum(ctcTop[1])) { score += ctcResult.accepted ? 65 : 22; reasons.push(ctcResult.accepted ? "ctc-accepted" : "ctc-top"); }
    else {
      if (greedyCode && words.includes(greedyCode.toLowerCase())) { score += 18; reasons.push("ocr-code"); }
      if (greedyNumber && fNorm === normNum(greedyNumber)) { score += 18; reasons.push("ocr-num"); }
    }
    if (codeVotes.has(p.set) || codeVotes.has(prtSet)) { score += 24; reasons.push("code-cnn"); }
    if (symVotes.has(p.set) || symVotes.has(prtSet)) { score += 20; reasons.push("sym-cnn"); }
    const obsFin = foilResult?.finish || "unknown";
    if (obsFin !== "unknown") score += p.finishes.includes(obsFin) ? 4 : -8;
    return { printing: p, score, reasons };
  }).sort((a, b) => b.score - a.score);
  const top = scored[0].printing;
  let chosenFinish = "nonfoil";
  if (foilResult && foilResult.finish !== "unknown" && top.finishes.includes(foilResult.finish)) chosenFinish = foilResult.finish;
  else if (top.finishes.length === 1) chosenFinish = top.finishes[0];
  else if (foilResult?.finish === "foil") chosenFinish = top.finishes.includes("foil") ? "foil" : (top.finishes.includes("etched") ? "etched" : top.finishes[0]);
  return {
    ...top, finish: chosenFinish, lang: (ctcResult?.accepted && ctcResult.language) || top.lang || "en",
    confidence: ctcResult?.accepted ? "exact" : (scored[0].score >= 55 ? "high" : (scored[0].score >= 30 ? "review" : "low")),
    reasons: scored[0].reasons, candidates: scored.slice(0, 12).map((s) => ({ ...s.printing, score: Math.round(s.score * 10) / 10, reasons: s.reasons })),
  };
}

// --- Caching, DecompressionStream("gzip"), and Sequential Model Loader -----

async function fetchCachedBytes(url, sha256 = "") {
  const versioned = sha256 ? `${url}?v=${sha256.slice(0, 12)}` : url;
  const cache = typeof caches !== "undefined" ? await caches.open(CACHE_NAME).catch(() => null) : null;
  if (cache) {
    const hit = await cache.match(versioned);
    if (hit?.ok) return { bytes: new Uint8Array(await hit.arrayBuffer()), fromCache: true };
  }
  const resp = await fetch(versioned, { cache: "no-cache" });
  if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ${url}`);
  const buf = await resp.arrayBuffer();
  if (cache) {
    try {
      await cache.put(versioned, new Response(buf, {
        status: 200,
        headers: { "Content-Type": resp.headers.get("Content-Type") || "application/octet-stream" },
      }));
    } catch (_) { /* private mode */ }
  }
  return { bytes: new Uint8Array(buf), fromCache: false };
}

async function decodeMaybeGzipJson(bytes) {
  if (bytes.length < 2 || bytes[0] !== 0x1f || bytes[1] !== 0x8b) return JSON.parse(new TextDecoder("utf-8").decode(bytes));
  if (typeof DecompressionStream !== "function") throw new Error("Browser lacks DecompressionStream('gzip').");
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return JSON.parse(await new Response(stream).text());
}

async function loadOrtRuntime(manifest, mode) {
  const cfg = manifest.ort || {};
  const url = mode === "webgpu" ? (cfg.esm_url || cfg.wasm_esm_url) : (cfg.wasm_esm_url || cfg.esm_url);
  let ort;
  try { ort = await import(url); } catch (err) {
    if (cfg.esm_url && url !== cfg.esm_url) ort = await import(cfg.esm_url); else throw err;
  }
  const api = ort.default?.InferenceSession ? ort.default : ort;
  if (cfg.wasm_base) api.env.wasm.wasmPaths = cfg.wasm_base;
  api.env.wasm.simd = true; api.env.wasm.proxy = false;
  const isolated = typeof self !== "undefined" && Boolean(self.crossOriginIsolated);
  if (mode === "wasm-mt" && isolated) {
    api.env.wasm.numThreads = Math.min(4, Math.max(2, navigator.hardwareConcurrency || 2));
    state.effectiveMode = `wasm-${api.env.wasm.numThreads}t`;
  } else {
    api.env.wasm.numThreads = 1;
    state.effectiveMode = mode === "webgpu" ? "webgpu" : "wasm-1t";
  }
  return api;
}

async function createSessionSafe(ort, bytes, mode) {
  const opts = { graphOptimizationLevel: "all", executionMode: "sequential", enableMemPattern: true, enableCpuMemArena: true };
  if (mode === "webgpu") {
    try { return await ort.InferenceSession.create(bytes, { ...opts, executionProviders: ["webgpu", "wasm"] }); } catch (_) { /* fallback */ }
  }
  return await ort.InferenceSession.create(bytes, { ...opts, executionProviders: ["wasm"] });
}

async function runSessionSafe(key, feeds) {
  const sess = state.sessions[key];
  try {
    return await sess.run(feeds);
  } catch (err) {
    if (state.mode !== "webgpu" || state.webgpuFallbacks.has(key) || !state.manifest?.models?.[key]) throw err;
    state.webgpuFallbacks.add(key);
    try { await sess?.release?.(); } catch (_) { /* noop */ }
    const entry = state.manifest.models[key];
    const { bytes } = await fetchCachedBytes(`./${entry.path}`, entry.sha256);
    state.sessions[key] = await createSessionSafe(state.ort, bytes, "wasm-1t");
    return await state.sessions[key].run(feeds);
  }
}

async function initEngine(mode, post) {
  state.ready = false; state.mode = mode || "wasm-1t"; state.webgpuFallbacks = new Set();
  for (const s of Object.values(state.sessions)) try { await s.release?.(); } catch (_) { /* noop */ }
  state.sessions = {};
  const tStart = performance.now();
  const manifestResp = await fetch("./assets/manifest.json", { cache: "no-cache" });
  if (!manifestResp.ok) throw new Error(`Missing assets/manifest.json (HTTP ${manifestResp.status}). Run scripts/build_scanner_pwa_assets.py first.`);
  const manifest = await manifestResp.json(); state.manifest = manifest;
  const modelTimings = []; let cachedCount = 0, fetchedCount = 0, step = 0;
  const report = (label, extra = {}) => post({ type: "progress", step: ++step, total: 10, label, ...extra });
  const cacheSummary = () => (cachedCount && !fetchedCount ? "warm" : (cachedCount ? "partial" : "cold"));
  const loadAsset = async (entry, name, label, parseJson = true) => {
    const t0 = performance.now(), { bytes, fromCache } = await fetchCachedBytes(`./${entry.path}`, entry.sha256);
    fromCache ? cachedCount++ : fetchedCount++;
    const data = parseJson ? await decodeMaybeGzipJson(bytes) : bytes;
    const ms = Math.round(performance.now() - t0);
    if (name) { modelTimings.push({ name, ms, cached: fromCache, bytes: bytes.byteLength }); report(label, { name, ms, cached: fromCache }); }
    return { data, fromCache, bytes };
  };

  if (manifest.data?.printings) {
    state.printings = (await loadAsset(manifest.data.printings, "printings", "Loaded printings lookup")).data;
    state.illusIndex = new Map(state.printings.illustrations.map((id, i) => [id, i]));
  }
  if (manifest.models_skipped || !manifest.models?.detector) {
    post({
      type: "ready", ready: false, modelsSkipped: true, effectiveMode: state.mode,
      totalLoadMs: Math.round(performance.now() - tStart), modelTimings, cacheSummary: cacheSummary(),
      note: "This build ran with --skip-models. Rebuild without --skip-models to bundle the 6 ONNX models.",
    });
    return;
  }
  const tOrt = performance.now(); state.ort = await loadOrtRuntime(manifest, state.mode);
  report(`Initialized ORT Web (${state.effectiveMode})`, { name: "ort", ms: Math.round(performance.now() - tOrt) });
  if (manifest.data.arts) {
    state.arts = (await loadAsset(manifest.data.arts, "arts", "Loaded arts gallery")).data.rows;
    state.searchMask = new Float32Array(state.arts.length).fill(1);
  }
  if (manifest.data.ppocr_dict) state.alphabet = (await loadAsset(manifest.data.ppocr_dict, null, "")).data.alphabet || [];
  if (manifest.data.catalogue) state.catalogue = (await loadAsset(manifest.data.catalogue, null, "")).data;
  report("Loaded PP-OCRv5 dict & set catalogue");
  // Strictly sequential 6-model load to minimize peak WASM RAM on iOS Safari.
  for (const key of ["detector", "embed", "search", "ppocr", "code", "symbol"]) {
    const entry = manifest.models[key]; if (!entry) continue;
    const t0 = performance.now(), { bytes, fromCache } = await fetchCachedBytes(`./${entry.path}`, entry.sha256);
    fromCache ? cachedCount++ : fetchedCount++;
    state.sessions[key] = await createSessionSafe(state.ort, bytes, state.mode);
    if (entry.meta_path) {
      const mRes = await fetchCachedBytes(`./${entry.meta_path}`, entry.meta_sha256);
      state.metas[key] = bindCatalogue(await decodeMaybeGzipJson(mRes.bytes), state.catalogue, key);
    }
    const ms = Math.round(performance.now() - t0);
    modelTimings.push({ name: key, ms, cached: fromCache, bytes: bytes.byteLength });
    report(`Loaded ${key}.onnx (${ms} ms)`, { name: key, ms, cached: fromCache });
  }
  state.ready = true;
  post({ type: "ready", ready: true, modelsSkipped: false, effectiveMode: state.effectiveMode, totalLoadMs: Math.round(performance.now() - tStart), modelTimings, cacheSummary: cacheSummary() });
}

// --- Full 6-model inference pipeline on one RGBA frame ---------------------

async function runDetectorPass(sceneRgba, sceneW, sceneH, cx, cy, side) {
  const win = sampleDetectorWindow(sceneRgba, sceneW, sceneH, cx, cy, side);
  const tWin = new state.ort.Tensor("uint8", win, [WINDOW_SIZE, WINDOW_SIZE, 4]);
  const out = await runSessionSafe("detector", { window: tWin });
  disposeTensor(tWin);
  const [n0, n1, n2, n3] = state.sessions.detector.outputNames;
  const q = out[n0].data, up = out[n1].data, mid = out[n2].data, edge = Number(out[n3].data[0]);
  const sc = side / WINDOW_SIZE, ox = cx - side / 2, oy = cy - side / 2;
  const quad = [[q[0] * sc + ox, q[1] * sc + oy], [q[2] * sc + ox, q[3] * sc + oy], [q[4] * sc + ox, q[5] * sc + oy], [q[6] * sc + ox, q[7] * sc + oy]];
  const res = { quad, orientation: Math.hypot(up[0], up[1]) / 4, midpoint: [mid[0] * sc + ox, mid[1] * sc + oy], shortEdge: edge * sc };
  for (const t of Object.values(out)) disposeTensor(t);
  return res;
}

function runBilinearBgr(rgba, w, h) {
  const resizedW = Math.max(1, Math.ceil((48 * w) / h));
  const scaled = resizeRgbaBilinear(rgba, w, h, resizedW, 48);
  const gray = rgbaToGray(scaled, resizedW, 48);
  const invert = medianOf(gray) < 128;
  const bgr = new Uint8Array(resizedW * 48 * 3);
  for (let i = 0, p = 0, b = 0; i < gray.length; i++, p += 4, b += 3) {
    const r = invert ? 255 - scaled[p] : scaled[p];
    const g = invert ? 255 - scaled[p + 1] : scaled[p + 1];
    const bl = invert ? 255 - scaled[p + 2] : scaled[p + 2];
    bgr[b] = bl; bgr[b + 1] = g; bgr[b + 2] = r;
    if (invert) gray[i] = 255 - gray[i];
  }
  const variants = [bgr], sorted = Uint8Array.from(gray).sort();
  const p2 = percentileSorted(sorted, 2), p98 = percentileSorted(sorted, 98);
  if (p98 - p2 >= 20 && p98 - p2 < 130) {
    const stretched = new Uint8Array(bgr.length), gain = 235 / (p98 - p2);
    for (let i = 0; i < bgr.length; i++) stretched[i] = clamp(Math.round((bgr[i] - p2) * gain + 10), 0, 255);
    variants.push(stretched);
  }
  return { variants, resizedW };
}

async function runPpocrLine(rgba, w, h) {
  const { variants, resizedW } = runBilinearBgr(rgba, w, h);
  const paddedW = Math.max(320, resizedW), plane = 48 * paddedW;
  const sess = state.sessions.ppocr, outName = sess.outputNames[0], lps = [];
  for (const v of variants) {
    const tensor = new Float32Array(3 * plane);
    for (let y = 0; y < 48; y++) for (let x = 0; x < resizedW; x++) {
      const s = (y * resizedW + x) * 3, d = y * paddedW + x;
      tensor[d] = v[s] / 127.5 - 1; tensor[plane + d] = v[s + 1] / 127.5 - 1; tensor[2 * plane + d] = v[s + 2] / 127.5 - 1;
    }
    const tIn = new state.ort.Tensor("float32", tensor, [1, 3, 48, paddedW]);
    const res = await runSessionSafe("ppocr", { x: tIn }); disposeTensor(tIn);
    const probs = res[state.sessions.ppocr.outputNames[0]], [, steps, vocab] = probs.dims, logData = new Float64Array(steps * vocab);
    for (let i = 0; i < logData.length; i++) { const p = probs.data[i]; logData[i] = Math.log(p < 1e-12 ? 1e-12 : (p > 1 ? 1 : p)); }
    disposeTensor(probs); lps.push({ data: logData, steps, vocab });
  }
  return lps;
}

function locateCollectorLines(rgba, srcW, srcH, corners) {
  const CW = 800, CH = 1117, PL = 38, PT = 1026, PR = 166, PB = 1100, pw = PR - PL, ph = PB - PT;
  const cardToSrc = cardHomography(corners, srcW, srcH, CW, CH);
  if (!cardToSrc) return null;
  const fp = [[PL, PT], [PR, PT], [PR, PB], [PL, PB]].map(([x, y]) => applyHomography(cardToSrc, x, y));
  const natW = Math.max(Math.hypot(fp[1][0] - fp[0][0], fp[1][1] - fp[0][1]), Math.hypot(fp[2][0] - fp[3][0], fp[2][1] - fp[3][1]));
  const natH = Math.max(Math.hypot(fp[3][0] - fp[0][0], fp[3][1] - fp[0][1]), Math.hypot(fp[2][0] - fp[1][0], fp[2][1] - fp[1][1]));
  const sc = Math.min(5, Math.max(1, natW / pw, natH / ph)), outW = Math.ceil(pw * sc), outH = Math.ceil(ph * sc);
  const panelSample = sampleCardRect(rgba, srcW, srcH, cardToSrc, [PL, PT, PR, PB], outW, outH);
  if (!panelSample) return null;
  const panel = panelSample.rgba, gray = rgbaToGray(resizeRgbaBilinear(panel, outW, outH, pw, ph), pw, ph);
  const edges = new Float64Array(ph), energy = new Float64Array(ph), rowMeds = new Float64Array(ph);
  for (let y = 0; y < ph; y++) {
    let s = 0; for (let x = 13; x < 53; x++) s += Math.abs(gray[y * pw + x + 1] - gray[y * pw + x]);
    edges[y] = s / 40;
    const vals = []; for (let x = 15; x < Math.min(110, pw); x++) vals.push(gray[y * pw + x]);
    rowMeds[y] = medianOf(vals);
  }
  for (let y = 0; y < ph; y++) { let s = 0; for (let k = -4; k <= 4; k++) if (y + k >= 0 && y + k < ph) s += edges[y + k]; energy[y] = s / 9; }
  const rows = [];
  for (let y = Math.round(CH * 0.929) - PT; y < Math.round(CH * 0.954) - PT; y++) if (y >= 10 && y + 20 < ph) rows.push(y);
  const dark = rows.filter((y) => rowMeds[y] < 130 && rowMeds[y + 20] < 130), pool = dark.length ? dark : rows;
  let top = pool[0] || 18, bestE = -1;
  for (const y of pool) if (energy[y] + energy[y + 20] > bestE) { bestE = energy[y] + energy[y + 20]; top = y; }
  const sx = outW / pw, sy = outH / ph;
  const crop = (y0, y1, wPx) => {
    const py0 = clamp(Math.round(y0 * sy), 0, outH - 1), py1 = clamp(Math.round(y1 * sy), py0 + 1, outH);
    const pwPx = clamp(Math.round(wPx * sx), 1, outW), ch = py1 - py0, out = new Uint8Array(pwPx * ch * 4);
    for (let r = 0; r < ch; r++) out.set(panel.subarray((py0 + r) * outW * 4, ((py0 + r) * outW + pwPx) * 4), r * pwPx * 4);
    return { rgba: out, w: pwPx, h: ch };
  };
  const proj = (l, t, r, b) => [[l, t], [r, t], [r, b], [l, b]].map(([x, y]) => applyHomography(cardToSrc, x, y));
  return {
    cardToSrc,
    number: { ...crop(top - 10, top + 11, PR - PL), sourceQuad: proj(PL, top - 10 + PT, PR, top + 11 + PT) },
    code: { ...crop(top + 10, top + 31, 149 - PL), sourceQuad: proj(PL, top + 10 + PT, 149, top + 31 + PT) },
  };
}

async function runSetClassifiers(rgba, srcW, srcH, corners) {
  const cardToSrc = cardHomography(corners, srcW, srcH, 1000, 1395);
  if (!cardToSrc) return { votes: {}, states: {}, observed: {} };
  const scores = {};
  const tasks = [["code", [[15, 1265, 240, 1370]], 128, 48], ["symbol", [[680, 705, 974, 930], [680, 1100, 974, 1325]], 160, 96]];
  for (const [task, regions, outW, outH] of tasks) {
    const sess = state.sessions[task], meta = state.metas[task];
    if (!sess || !meta) continue;
    for (const [rl, rt, rr, rb] of regions) {
      const rw = rr - rl, rh = rb - rt, win = sampleCardRect(rgba, srcW, srcH, cardToSrc, [rl, rt, rr, rb], rw, rh);
      const box = win && (task === "code" ? locateCodeBox(win.rgba, rw, rh) : locateSymbolBox(win.rgba, rw, rh));
      if (!box) continue;
      const [bx, by, br, bb] = box, bw = br - bx, bh = bb - by;
      const sc = task === "code" ? Math.min(110 / bw, 30 / bh) : Math.min(88 / bw, 57 / bh);
      const sw = clamp(Math.round((bw + 2) * sc), 1, outW), sh = clamp(Math.round((bh + 2) * sc), 1, outH);
      const markSample = sampleCardRect(rgba, srcW, srcH, cardToSrc, [rl + bx - 1, rt + by - 1, rl + br + 1, rt + bb + 1], sw, sh);
      if (!markSample) continue;
      const mark = markSample.rgba, bCh = [[], [], []];
      const pushPx = (x, y) => { const p = (y * sw + x) * 4; bCh[0].push(mark[p]); bCh[1].push(mark[p + 1]); bCh[2].push(mark[p + 2]); };
      for (let x = 0; x < sw; x++) { pushPx(x, 0); pushPx(x, sh - 1); }
      for (let y = 0; y < sh; y++) { pushPx(0, y); pushPx(sw - 1, y); }
      const plane = outW * outH, tensor = new Float32Array(3 * plane), ox = (outW - sw) >> 1, oy = (outH - sh) >> 1;
      for (let c = 0; c < 3; c++) tensor.fill(medianOf(bCh[c]) / 255, c * plane, (c + 1) * plane);
      for (let y = 0; y < sh; y++) for (let x = 0; x < sw; x++) {
        const p = (y * sw + x) * 4, d = (oy + y) * outW + (ox + x);
        tensor[d] = mark[p] / 255; tensor[plane + d] = mark[p + 1] / 255; tensor[2 * plane + d] = mark[p + 2] / 255;
      }
      const tIn = new state.ort.Tensor("float32", tensor, [1, 3, outH, outW]);
      const res = await runSessionSafe(task, { image: tIn }); disposeTensor(tIn);
      const logits = res.logits || res[state.sessions[task].outputNames[0]];
      scores[task] = softmaxTemperature(logits.data, meta.labels, meta.temperature);
      disposeTensor(logits); break;
    }
  }
  return classifySetScores(scores, state.metas);
}

function measureFoilSeparator(rgba, srcW, srcH, corners, codeSourceQuad, codeText) {
  const unknown = { finish: "unknown", mark: "none", confidence: "low", metrics: null };
  if (!corners || !codeSourceQuad) return unknown;
  const CW = 1700, CH = 2375, PL = Math.round(CW * 0.015), PT = Math.round(CH * 0.907), PW = Math.round(CW * 0.53), PH = CH - PT;
  const cardToSrc = cardHomography(corners, srcW, srcH, CW, CH);
  const panelSample = cardToSrc && sampleCardRect(rgba, srcW, srcH, cardToSrc, [PL, PT, PL + PW, PT + PH], PW, PH);
  const srcToPanel = panelSample && invert3x3(panelSample.h);
  if (!srcToPanel) return unknown;
  const gray = rgbaToGray(panelSample.rgba, PW, PH);
  let lo = 255, hi = 0;
  for (let i = 0; i < gray.length; i++) { if (gray[i] < lo) lo = gray[i]; if (gray[i] > hi) hi = gray[i]; }
  if (hi > lo) { const s = 255 / (hi - lo); for (let i = 0; i < gray.length; i++) gray[i] = clamp(Math.round((gray[i] - lo) * s), 0, 255); }
  if (medianOf(gray) < 128) for (let i = 0; i < gray.length; i++) gray[i] = 255 - gray[i];
  const pts = codeSourceQuad.map(([x, y]) => applyHomography(srcToPanel, x, y));
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const left = clamp(Math.floor(Math.min(...xs)) - 3, 0, PW - 1), top = clamp(Math.floor(Math.min(...ys)) - 3, 0, PH - 1);
  const right = clamp(Math.ceil(Math.max(...xs)) + 3, left + 1, PW), bottom = clamp(Math.ceil(Math.max(...ys)) + 3, top + 1, PH);
  const rw = right - left, rh = bottom - top;
  if (rh < 14 || rh > 75 || rw < 2.5 * rh || rw > 11 * rh) return unknown;
  const crop = new Uint8Array(rw * rh);
  for (let y = 0; y < rh; y++) crop.set(gray.subarray((top + y) * PW + left, (top + y) * PW + right), y * rw);
  return analyzeSeparatorRow(crop, rw, rh, { codeText });
}

function parseGreedyFields(codeText, numText) {
  const cm = String(codeText || "").trim().toUpperCase().match(/^([A-Z0-9]{2,5})(?:[^A-Z0-9]|$)/);
  let code = cm ? cm[1].toLowerCase() : "";
  if (code.length === 5 && code.endsWith("en")) code = code.slice(0, -2);
  const nm = String(numText || "").trim().toUpperCase().match(/^(?:[CURMSL]\s*)?([0-9]{1,4})(?=[\s/.,]|[CURMSL]$|$)/);
  return { code, number: nm ? (nm[1].replace(/^0+/, "") || "0") : "" };
}

async function detectCardOnly(rgba, width, height) {
  if (!state.ready) return { found: false, corners: null, detect_ms: 0, fallbacks: [] };
  const t0 = performance.now();
  const maxSide = Math.max(width, height);
  const sc = maxSide > SCENE_SIZE ? SCENE_SIZE / maxSide : 1;
  const sceneW = Math.max(1, Math.round(width * sc)), sceneH = Math.max(1, Math.round(height * sc));
  const scene = sc < 1 ? resizeRgbaBilinear(rgba, width, height, sceneW, sceneH) : rgba;
  const pass1 = await runDetectorPass(scene, sceneW, sceneH, sceneW / 2, sceneH / 2, SCENE_SIZE);
  let det = null;
  if (Number.isFinite(pass1.shortEdge) && pass1.shortEdge > 0 && Number.isFinite(pass1.midpoint[0])) {
    const pass2 = await runDetectorPass(scene, sceneW, sceneH, pass1.midpoint[0], pass1.midpoint[1], Math.max(64, (pass1.shortEdge * (88 / 63)) / 0.6));
    if (isUsableQuad(pass2.quad, pass2.orientation, sceneW, sceneH)) det = pass2;
  }
  return {
    found: Boolean(det),
    corners: det ? det.quad.map(([x, y]) => [x / sceneW, y / sceneH]) : null,
    detect_ms: Math.round(performance.now() - t0),
    fallbacks: Array.from(state.webgpuFallbacks),
  };
}

async function scanFrame(rgba, width, height) {
  if (!state.ready) throw new Error("Scanner models are not loaded yet.");
  const timings = {}, tAll = performance.now();
  // Stage 1: Resize scene <= 640px & 2-pass detector.onnx.
  const t0 = performance.now(), sc = SCENE_SIZE / Math.max(width, height);
  const sceneW = Math.max(1, Math.round(width * sc)), sceneH = Math.max(1, Math.round(height * sc));
  const scene = resizeRgbaBilinear(rgba, width, height, sceneW, sceneH);
  const pass1 = await runDetectorPass(scene, sceneW, sceneH, sceneW / 2, sceneH / 2, SCENE_SIZE);
  let det = null;
  if (Number.isFinite(pass1.shortEdge) && pass1.shortEdge > 0 && Number.isFinite(pass1.midpoint[0])) {
    const pass2 = await runDetectorPass(scene, sceneW, sceneH, pass1.midpoint[0], pass1.midpoint[1], Math.max(64, (pass1.shortEdge * (88 / 63)) / 0.6));
    if (isUsableQuad(pass2.quad, pass2.orientation, sceneW, sceneH)) det = pass2;
  }
  timings.detect_ms = Math.round(performance.now() - t0);
  if (!det) return { found: false, reason: "No card detected in frame.", timings: { ...timings, total_ms: Math.round(performance.now() - tAll) } };

  // Stage 2: embed.onnx + search.onnx -> top artwork candidates.
  const t1 = performance.now();
  const tScene = new state.ort.Tensor("uint8", scene, [sceneH, sceneW, 4]);
  const tQuad = new state.ort.Tensor("float32", new Float32Array(det.quad.flat()), [4, 2]);
  const embOut = await runSessionSafe("embed", { scene: tScene, quad: tQuad });
  disposeTensor(tScene); disposeTensor(tQuad);
  const embTensor = embOut[state.sessions.embed.outputNames[0]], tMask = new state.ort.Tensor("float32", state.searchMask, [state.searchMask.length]);
  const searchOut = await runSessionSafe("search", { embeddings: embTensor, mask: tMask });
  disposeTensor(embTensor); disposeTensor(tMask);
  const [idxKey, scKey] = state.sessions.search.outputNames;
  const topIdxs = Array.from(searchOut[idxKey].data, Number), topScores = Array.from(searchOut[scKey].data, Number);
  for (const t of Object.values(searchOut)) disposeTensor(t);
  const artStrong = topScores.length >= 2 && topScores[0] >= STRONG_SCORE && (topScores[0] - topScores[1]) >= STRONG_MARGIN;
  const cutoff = Math.max(REVIEW_SCORE, (topScores[0] || 0) - STRONG_MARGIN), artCandidates = [];
  if (topScores[0] >= REVIEW_SCORE && state.arts[topIdxs[0]]?.[1] !== BLANK_ILLUSTRATION) {
    for (let i = 0; i < (artStrong ? 1 : Math.min(5, topIdxs.length)); i++) {
      const row = state.arts[topIdxs[i]], score = topScores[i];
      if (row && score >= cutoff && row[1] !== BLANK_ILLUSTRATION) artCandidates.push({ name: row[0], illustration_id: row[1], set: row[2], collector_number: row[3], face: row[4], layout: row[5], score });
    }
  }
  const corners = det.quad.map(([x, y]) => [x / sceneW, y / sceneH]);
  timings.embed_search_ms = Math.round(performance.now() - t1);

  // Stage 3: PP-OCRv5 on collector rows (+ title strip fallback) & constrained CTC.
  const t2 = performance.now(), lines = locateCollectorLines(rgba, width, height, corners);
  let codeText = "", numText = "", titleText = "", titleMatchName = "", ctcResult = null;
  if (lines && state.sessions.ppocr) {
    const codeLps = await runPpocrLine(lines.code.rgba, lines.code.w, lines.code.h);
    const numLps = await runPpocrLine(lines.number.rgba, lines.number.w, lines.number.h);
    codeText = greedyDecode(codeLps[0].data, codeLps[0].steps, codeLps[0].vocab, state.alphabet);
    numText = greedyDecode(numLps[0].data, numLps[0].steps, numLps[0].vocab, state.alphabet);
    if (!artStrong && lines.cardToSrc) {
      const ts = sampleCardRect(rgba, width, height, lines.cardToSrc, [40, 36, 648, 128], 320, 48);
      if (ts) {
        const tLps = await runPpocrLine(ts.rgba, 320, 48);
        titleText = greedyDecode(tLps[0].data, tLps[0].steps, tLps[0].vocab, state.alphabet).trim();
        const titleKey = foldName(titleText);
        const hits = state.printings?.by_name && Object.hasOwn(state.printings.by_name, titleKey) ? state.printings.by_name[titleKey] : null;
        if (Array.isArray(hits) && hits.length) titleMatchName = state.printings.names[state.printings.rows[hits[0]][0]];
      }
    }
    const candidatePaper = [], seen = new Set();
    for (const nm of [...artCandidates.map((c) => c.name), ...(titleMatchName ? [titleMatchName] : [])]) {
      for (const p of getPrintingsForName(state.printings, nm)) { const k = `${p.set}:${p.collector_number}`; if (!seen.has(k)) { seen.add(k); candidatePaper.push(p); } }
    }
    if (candidatePaper.length) ctcResult = scoreLogprobs(codeLps, numLps, state.alphabet, candidatePaper, state.catalogue?.sets || null, { setSizes: state.printings.set_sizes });
  }
  timings.ppocr_ms = Math.round(performance.now() - t2);

  // Stage 4-6: code/symbol CNNs, foil star/dot geometry, candidate ranker.
  const t3 = performance.now(), setClass = await runSetClassifiers(rgba, width, height, corners);
  timings.set_sym_ms = Math.round(performance.now() - t3);
  const t4 = performance.now(), foilResult = measureFoilSeparator(rgba, width, height, corners, lines?.code.sourceQuad, codeText);
  timings.foil_dot_ms = Math.round(performance.now() - t4);
  const t5 = performance.now(), greedy = parseGreedyFields(codeText, numText);
  const ranked = rankCandidatePrintings({
    artCandidates, titleMatchName, ctcResult, greedyCode: greedy.code, greedyNumber: greedy.number,
    setVotes: setClass.votes, foilResult, printingsDb: state.printings, illusIndex: state.illusIndex, registry: state.catalogue?.sets || null,
  });
  timings.rank_ms = Math.round(performance.now() - t5); timings.total_ms = Math.round(performance.now() - tAll);
  if (!ranked) return { found: false, corners, reason: "Card outline detected, but artwork and title matched no paper printing.", debug: { codeText, numText, titleText }, timings };
  return {
    found: true, corners, ...ranked, webgpuFallbacks: Array.from(state.webgpuFallbacks),
    evidence: {
      artScore: artCandidates[0] ? Math.round(artCandidates[0].score * 1000) / 1000 : 0, artStrong, codeText, numText, titleText,
      ctcAccepted: Boolean(ctcResult?.accepted), ctcTop: ctcResult?.top1 || null,
      codeModel: setClass.observed.code || null, symbolModel: setClass.observed.symbol || null,
      foilMark: foilResult.mark, foilFinish: foilResult.finish, foilStar5: foilResult.metrics ? Math.round(foilResult.metrics.star5 * 1000) / 1000 : null,
    },
    timings,
  };
}

// --- Web Worker message dispatch (guarded so Node.js tests can import cleanly) ---

const IS_WORKER = typeof self !== "undefined" && typeof self.postMessage === "function" && typeof window === "undefined";
if (IS_WORKER) {
  self.onmessage = async (event) => {
    const msg = event.data || {}, id = msg.id;
    try {
      if (msg.type === "init") await initEngine(msg.mode || "wasm-1t", (p) => self.postMessage({ ...p, id }));
      else if (msg.type === "detect") self.postMessage({ type: "detect-result", id, result: await detectCardOnly(new Uint8Array(msg.buffer), msg.width, msg.height) });
      else if (msg.type === "scan") self.postMessage({ type: "scan-result", id, result: await scanFrame(new Uint8Array(msg.buffer), msg.width, msg.height) });
      else if (msg.type === "clear-cache") self.postMessage({ type: "cache-cleared", id, cleared: typeof caches !== "undefined" ? await caches.delete(CACHE_NAME) : false });
    } catch (error) {
      self.postMessage({ type: "error", id, message: String(error?.message || error) });
    }
  };
}
