/* Constrained CTC decoder, set-crop localization, and calibrated set classification
 * (ports of decklab/lib/scan/set_crops.py + decklab/lib/scan/set_model.py). */

import { clamp } from "../geometry.js";
import { connectedComponentsStats, medianOf } from "./footer.js";

export const CODE_LP_FLOOR = -8.0, NUM_LP_FLOOR = -9.0, SINGLE_TOT_FLOOR = -18.0, SINGLE_MARGIN = 5.0;
export const LANGUAGES = {
  EN: "en", DE: "de", FR: "fr", IT: "it", ES: "es", SP: "es", PT: "pt",
  JP: "ja", JA: "ja", KO: "ko", KR: "ko", RU: "ru", CS: "zhs", CT: "zht",
};

const SEPS_CODE = ["", "·", " ", "-", ".", "*", "O", "I", "A", "E"];
const RARITY_PREFIXES = ["C", "U", "R", "M", "L", "S", "P"];
const NEG_INF = -1e18;

const rgbDist = (rgba, p, bg) => Math.max(Math.abs(rgba[p] - bg[0]), Math.abs(rgba[p + 1] - bg[1]), Math.abs(rgba[p + 2] - bg[2]));

export function percentileSorted(sorted, pct) {
  if (!sorted.length) return 0;
  const idx = clamp((pct / 100) * (sorted.length - 1), 0, sorted.length - 1);
  const lo = Math.floor(idx), hi = Math.min(sorted.length - 1, lo + 1);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
}

export function rgbaToGray(rgba, w, h) {
  const gray = new Uint8Array(w * h);
  for (let i = 0, p = 0; i < gray.length; i++, p += 4) gray[i] = (77 * rgba[p] + 150 * rgba[p + 1] + 29 * rgba[p + 2]) >> 8;
  return gray;
}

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
  let fams;
  if (f.printing_families && Object.hasOwn(f.printing_families, num)) {
    fams = f.printing_families[num];
  } else if (Object.hasOwn(f, "general_families")) {
    fams = f.general_families;
  } else if (Object.hasOwn(f, "families")) {
    fams = f.families;
  } else {
    fams = f.status === "uncertain" ? [code] : [];
  }
  const words = (Array.isArray(fams) ? fams : []).map((w) => String(w).toLowerCase()).filter(Boolean);
  if (row.set_type === "promo" && words.includes(row.parent) && /[ps]$/i.test(num) && /^\d+$/.test(num.slice(0, -1))) {
    num = num.slice(0, -1);
  }
  if (!words.length) {
    return f.status === "uncertain" ? [[code], num] : [[], num];
  }
  return [words, num];
}

function numberStrings(codePrt, numPrt, setSizes) {
  const upper = String(numPrt || "").toUpperCase();
  const lead = upper.match(/^(\d+)(.*)$/);
  const cands = new Set();
  if (!lead) {
    cands.add(upper);
    for (const r of RARITY_PREFIXES) { cands.add(`${r} ${upper}`); cands.add(`${r}${upper}`); cands.add(`${upper} ${r}`); }
    return Array.from(cands);
  }
  const digits = lead[1], suffix = lead[2];
  for (const nf of new Set([digits.padStart(4, "0") + suffix, digits.padStart(3, "0") + suffix, upper])) {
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

export function locateCodeBox(rgba, w, h) {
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

export function locateSymbolBox(rgba, w, h, minEdge = 8, maxHeight = 88) {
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

export function classifySetScores(scores, metas, absenceCapable = new Set()) {
  const absentSet = absenceCapable instanceof Set ? absenceCapable : new Set(absenceCapable || []);
  const votes = {}, observed = {}, states = Object.fromEntries(Object.keys(metas).map((k) => [k, "unreadable"]));
  for (const [task, ranked] of Object.entries(scores || {})) {
    const meta = metas[task];
    if (!ranked?.length || !meta) continue;
    const [label, confidence] = ranked[0];
    if (absentSet.has(task)) {
      const absenceThreshold = meta.min_absence_confidence ?? 1;
      if (label === "_absent" && absenceThreshold < 1 && confidence >= absenceThreshold) states[task] = "absent";
      continue;
    }
    if (label === "_unreadable" || label === "_absent" || meta.min_confidence === 1 || confidence < meta.min_confidence) continue;
    states[task] = "present";
    observed[task] = { label, confidence, catalogue_matches: meta.catalogue_matches?.[label] || [] };
    let aliases = meta.aliases?.[label] || [];
    if (task === "code" && !meta.catalogue_sha256 && !aliases.length) aliases = [label.toLowerCase()];
    if (aliases.length) votes[task] = aliases;
  }
  if (states.symbol === "unreadable" && states.code === "absent"
      && absentSet.has("symbol") && absentSet.has("code") && scores?.symbol?.length) {
    const [label, confidence] = scores.symbol[0];
    const symMeta = metas.symbol;
    const isSpecial = label === "_unreadable" || label === "_absent";
    if (symMeta && (isSpecial || confidence < symMeta.min_confidence) && (symMeta.min_absence_confidence ?? 1) < 1) {
      states.symbol = "absent";
      observed.symbol = { label, confidence, catalogue_matches: [], absence_basis: "clear_type_line_and_legacy_footer" };
    }
  }
  return { votes, states, observed };
}
