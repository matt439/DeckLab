/* Candidate printing lookup and evidence ranker for Deck Lab Scanner. */

import { footerIdentity, printedIdentity } from "./ctc.js";
import { unmarkedPrintingKeys } from "./absence.js";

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

const STAMPED_REPRINTS = new Set(["plst", "mb1", "fmb1", "mb2", "mbc"]);

export function rankCandidatePrintings({
  artCandidates, titleMatchName, ctcResult, greedyCode, greedyNumber,
  setVotes, setObserved, setStates, foilResult, printingsDb, illusIndex, registry,
}) {
  const poolMap = new Map(), artIllus = new Map(), artName = new Map(), illusMatchScore = new Map();
  const add = (p, matchScore = 0) => {
    const k = `${p.set}:${p.collector_number}`;
    if (!poolMap.has(k)) poolMap.set(k, p);
    if (matchScore > 0) illusMatchScore.set(k, Math.max(illusMatchScore.get(k) || 0, matchScore));
  };
  for (const c of artCandidates || []) {
    const safeScore = Number.isFinite(c?.score) ? c.score : 0;
    if (c?.illustration_id) {
      artIllus.set(c.illustration_id, Math.max(artIllus.get(c.illustration_id) || 0, safeScore));
      getPrintingsForIllus(printingsDb, illusIndex, c.illustration_id).forEach((p) => add(p, safeScore));
    }
    if (c?.name) {
      const fn = foldName(c.name);
      artName.set(fn, Math.max(artName.get(fn) || 0, safeScore));
      getPrintingsForName(printingsDb, c.name).forEach((p) => add(p, 0));
    }
  }
  if (titleMatchName) getPrintingsForName(printingsDb, titleMatchName).forEach((p) => add(p, 0));
  if (!poolMap.size) return null;
  const codeVotes = new Set(setVotes?.code || []), symVotes = new Set(setVotes?.symbol || []);
  const hasPositiveCue = Boolean(ctcResult?.accepted || codeVotes.size || symVotes.size);
  const primaryIllus = artCandidates?.length === 1 ? (artCandidates[0].illustration_id || "") : "";
  const unmarkedKeys = (setStates?.symbol === "absent" && !hasPositiveCue)
    ? unmarkedPrintingKeys(Array.from(poolMap.values()), primaryIllus, registry)
    : new Set();
  const observedCodeLabel = String(setObserved?.code?.label || "").toLowerCase();
  const ctcTop = ctcResult?.top1, normNum = (v) => String(v || "").toLowerCase().replace(/^0+(?=\d)/, "");
  const scored = Array.from(poolMap.values(), (p) => {
    const k = `${p.set}:${p.collector_number}`;
    let score = p.lang === "en" ? 0.5 : 0; const reasons = [];
    const artSc = Math.max(artIllus.get(p.illustration_id) || 0, illusMatchScore.get(k) || 0);
    const nameSc = artName.get(foldName(p.name)) || 0;
    if (artSc > 0) { score += 40 * artSc; reasons.push(`art:${artSc.toFixed(2)}`); }
    else if (nameSc > 0) { score += 16 * nameSc; reasons.push(`name:${nameSc.toFixed(2)}`); }
    if (titleMatchName && foldName(p.name) === foldName(titleMatchName)) { score += 12; reasons.push("title"); }
    const [words, fNum] = footerIdentity(p.set, p.collector_number, registry);
    const fNorm = normNum(fNum), [prtSet, prtNum] = printedIdentity(p.set, p.collector_number);
    if (ctcTop && words.includes(ctcTop[0]) && fNorm === normNum(ctcTop[1])) {
      score += ctcResult.accepted ? 65 : 22;
      reasons.push(ctcResult.accepted ? "ctc-accepted" : "ctc-top");
    } else {
      if (greedyCode && words.includes(greedyCode.toLowerCase())) { score += 18; reasons.push("ocr-code"); }
      if (greedyNumber && fNorm === normNum(greedyNumber)) { score += 18; reasons.push("ocr-num"); }
    }
    const codeMatch = (codeVotes.has(p.set) || codeVotes.has(prtSet))
      && (!registry || !observedCodeLabel || words.includes(observedCodeLabel));
    if (codeVotes.size && codeMatch) { score += 24; reasons.push("code-cnn"); }
    if (symVotes.has(p.set) || symVotes.has(prtSet)) { score += 20; reasons.push("sym-cnn"); }
    else if (unmarkedKeys.has(k)) { score += 20; reasons.push("sym-absent"); }
    const obsFin = foilResult?.finish || "unknown";
    if (obsFin !== "unknown") score += p.finishes.includes(obsFin) ? 4 : -8;
    const isStamped = STAMPED_REPRINTS.has(p.set);
    const isExactSet = p.set === prtSet;
    const isExactNum = normNum(p.collector_number) === normNum(fNum) && String(p.collector_number).toLowerCase() === String(prtNum).toLowerCase();
    const isPromoSet = Boolean(registry && Object.hasOwn(registry, p.set) && registry[p.set]?.set_type === "promo");
    // Deterministic tie-breaker: prefer original canonical printings over The List / stamped / suffix-stripped promo twins.
    const tieRank = (isStamped ? 1 : 0) * 100 + (isExactSet ? 0 : 20) + (isPromoSet ? 10 : 0) + (isExactNum ? 0 : 5);
    return { printing: p, score, tieRank, reasons };
  }).sort((a, b) => (b.score - a.score) || (a.tieRank - b.tieRank));
  const top = scored[0].printing;
  const tiedTop = scored.length > 1 && Math.abs(scored[0].score - scored[1].score) < 1e-6 && scored[0].tieRank === scored[1].tieRank;
  let chosenFinish;
  if (foilResult && foilResult.finish !== "unknown" && top.finishes.includes(foilResult.finish)) chosenFinish = foilResult.finish;
  else if (top.finishes.includes("nonfoil") && foilResult?.finish !== "foil") chosenFinish = "nonfoil";
  else if (foilResult?.finish === "foil") chosenFinish = top.finishes.includes("foil") ? "foil" : (top.finishes.includes("etched") ? "etched" : top.finishes[0]);
  else chosenFinish = top.finishes[0] || "nonfoil";
  const baseConf = ctcResult?.accepted ? "exact" : (scored[0].score >= 55 ? "high" : (scored[0].score >= 30 ? "review" : "low"));
  const confidence = (tiedTop && (baseConf === "exact" || baseConf === "high")) ? "review" : baseConf;
  return {
    ...top, finish: chosenFinish, lang: (ctcResult?.accepted && ctcResult.language) || top.lang || "en",
    confidence,
    reasons: scored[0].reasons,
    candidates: scored.slice(0, 12).map((s) => ({ ...s.printing, score: Math.round(s.score * 10) / 10, reasons: s.reasons })),
  };
}
