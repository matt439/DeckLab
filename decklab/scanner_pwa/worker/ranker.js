/* Candidate printing lookup and evidence ranker for Deck Lab Scanner. */

import { footerIdentity, printedIdentity } from "./ctc.js";

export const BLANK_ILLUSTRATION = "8cef2ecb-4c23-4af8-940e-86a381e92330";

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

function unpackPrinting(db, rowIdx) {
  const row = db.rows[rowIdx], setCode = row[1];
  return {
    name: db.names[row[0]], set: setCode, collector_number: row[2], finishes: decodeFinishes(row[3]),
    finish_mask: row[3], scryfall_id: row[4], illustration_id: row[5] >= 0 ? db.illustrations[row[5]] : "",
    set_name: row[6] || (db.sets && Object.hasOwn(db.sets, setCode) ? db.sets[setCode] : "") || setCode.toUpperCase(), rarity: row[7] || "", lang: row[8] || "en",
  };
}

export const getPrintingsForName = (db, name) => {
  const k = foldName(name);
  const hits = db?.by_name && Object.hasOwn(db.by_name, k) ? db.by_name[k] : null;
  return Array.isArray(hits) ? hits.map((i) => unpackPrinting(db, i)) : [];
};

export const getPrintingsForIllus = (db, idxMap, id) => {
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
