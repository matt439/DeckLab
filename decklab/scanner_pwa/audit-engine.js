/* Deck Lab Scanner — Pure ES module ManaBox Collection & Deck Audit Engine.
 * Zero DOM dependencies, immutable state transitions, RFC-4180 CSV parser,
 * strict 7-token ManaBox condition normalization, cross-container reconciliation,
 * and lossless 15-column ManaBox CSV / deck .txt exporters. */

export const VALID_MANABOX_CONDITIONS = Object.freeze([
  "mint", "near_mint", "excellent", "good", "light_played", "played", "poor",
]);
export const PLAIN_BASICS = new Set(["plains", "island", "swamp", "mountain", "forest"]);

export const MANABOX_COLUMNS = Object.freeze([
  "Name", "Set code", "Set name", "Collector number", "Foil", "Rarity",
  "Quantity", "ManaBox ID", "Scryfall ID", "Purchase price", "Misprint",
  "Altered", "Condition", "Language", "Purchase price currency",
]);

function mapGroups(groups) {
  const m = new Map();
  for (const [val, keys] of groups) for (const k of keys.split("|")) m.set(k, val);
  return m;
}

const CONDITION_MAP = mapGroups([
  ["mint", "m|mint"],
  ["near_mint", "|nm|near mint|nearmint"],
  ["excellent", "ex|excellent"],
  ["good", "gd|good"],
  ["light_played", "lp|light played|lightplayed|lightly played|lightlyplayed|slightly played|sp|good (lightly played)"],
  ["played", "mp|moderately played|moderatelyplayed|pl|played|hp|heavily played|heavilyplayed|heavy played"],
  ["poor", "dmg|damaged|poor|po"],
]);
const FINISH_MAP = mapGroups([
  ["nonfoil", "|normal|nonfoil|non foil|false|no|0"],
  ["foil", "foil|true|yes|1|prerelease foil|pre release foil|promo foil"],
  ["etched", "etched|etched foil|foil etched|foiletched|etchedfoil"],
]);
const FINISH_TO_MANABOX = new Map([["nonfoil", "normal"], ["foil", "foil"], ["etched", "etched"]]);
const LANGUAGE_MAP = mapGroups([
  ["en", "en|english"], ["es", "es|spanish"], ["fr", "fr|french"], ["de", "de|german"],
  ["it", "it|italian"], ["pt", "pt|portuguese|portuguese (brazil)"], ["ja", "ja|jp|japanese"],
  ["ko", "ko|kr|korean"], ["ru", "ru|russian"],
  ["zhs", "zhs|cn|chinese|simplified chinese|chinese simplified"],
  ["zht", "zht|tw|traditional chinese|chinese traditional"],
  ["he", "he|hebrew"], ["la", "la|latin"], ["grc", "grc|ancient greek"],
  ["ar", "ar|arabic"], ["sa", "sa|sanskrit"], ["ph", "ph|phyrexian"], ["qya", "qya|quenya"],
]);
const HEADER_ALIASES = new Map([
  ["setcode", "set code"], ["setname", "set name"], ["collectornumber", "collector number"],
  ["scryfallid", "scryfall id"], ["manaboxid", "manabox id"], ["purchaseprice", "purchase price"],
  ["purchasepricecurrency", "purchase price currency"], ["bindername", "binder name"],
  ["bindertype", "binder type"], ["foldername", "folder name"],
]);
const DELIM_DIRECTIVE_RE = /^"?sep=([,;\t])"?$/i;
let scanIdCounter = 0;

const setOwn = (obj, k, v) => Object.defineProperty(obj, k, { value: v, enumerable: true, writable: true, configurable: true });
const hasOwn = (obj, k) => Boolean(obj) && typeof obj === "object" && Object.hasOwn(obj, k);
const getContainer = (st, id) => (hasOwn(st?.containers, id) ? st.containers[id] || null : null);
const cmpAlpha = (a, b) => a.localeCompare(b, undefined, { sensitivity: "base" }) || a.localeCompare(b);
const str = (v) => String(v ?? "").trim();
const normKey = (v) => str(v).toLowerCase().replace(/[_-]+/g, " ").replace(/\s+/g, " ");
const pushMap = (map, k, v) => { const a = map.get(k); if (a) a.push(v); else map.set(k, [v]); };
const normalizeBool = (v) => (typeof v === "boolean" ? v : ["true", "yes", "1", "y"].includes(str(v).toLowerCase()));
const normalizeLang = (v) => { const k = str(v).toLowerCase().replace(/\s+/g, " "); return k ? (LANGUAGE_MAP.get(k) || k) : "en"; };
export const normalizeFinish = (v) => (typeof v === "boolean" ? (v ? "foil" : "nonfoil") : (FINISH_MAP.get(normKey(v)) || "nonfoil"));
export const manaboxFinish = (v) => FINISH_TO_MANABOX.get(normalizeFinish(v)) || "normal";
const normalizeHeader = (h) => { const k = normKey(String(h ?? "").replace(/\ufeff/g, "")); return HEADER_ALIASES.get(k) || k; };
export const escapeCsvCell = (v) => { const t = v === null || v === undefined ? "" : String(v); return /[",\r\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
const formatPrinting = (it) => [str(it?.set).toUpperCase(), str(it?.collector_number) ? `#${str(it.collector_number)}` : "", manaboxFinish(it?.finish)].filter(Boolean).join(" ");
const printingKey = (set, num, fin) => `${str(set).toLowerCase()}\0${str(num).toLowerCase()}\0${normalizeFinish(fin)}`;
const isSkippedExpected = (it, skip) => Boolean(skip) && isPlainBasic(it?.name);
const isSkippedScan = (e, skip) => Boolean(skip) && isPlainBasic(e?.name);
const frontFace = (folded) => { const i = folded.indexOf(" // "); return i >= 0 ? folded.slice(0, i) : folded; };
const namesMatch = (a, b) => Boolean(a && b) && (a === b || (a.includes(" // ") !== b.includes(" // ") && frontFace(a) === frontFace(b)));
const createNameIndex = () => ({ full: new Map(), front: new Map() });
function indexCardName(idx, folded, val) {
  if (!folded) return;
  pushMap(idx.full, folded, val);
  if (folded.includes(" // ")) pushMap(idx.front, frontFace(folded), val);
}
function lookupCardName(idx, folded) {
  if (!folded) return [];
  const out = [...(idx.full.get(folded) || [])];
  if (folded.includes(" // ")) out.push(...(idx.full.get(frontFace(folded)) || []));
  else out.push(...(idx.front.get(folded) || []));
  return out;
}

export function cloneCandidates(cands) {
  if (!Array.isArray(cands)) return [];
  return cands.slice(0, 8).map((c) => ({
    name: str(c?.name), set: str(c?.set).toLowerCase(), set_name: str(c?.set_name),
    collector_number: str(c?.collector_number), scryfall_id: str(c?.scryfall_id), rarity: str(c?.rarity).toLowerCase(),
    ...(Array.isArray(c?.finishes) ? { finishes: c.finishes.slice(0, 4) } : {}),
    ...(c?.lang ? { lang: normalizeLang(c.lang) } : {}),
  }));
}

export function isPlainBasic(name) { return PLAIN_BASICS.has(str(name).toLowerCase()); }
export function foldCardName(name) {
  return String(name ?? "").replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"')
    .normalize("NFKD").replace(/\p{M}/gu, "").replace(/\s*\/\/\s*/g, " // ").trim().replace(/\s+/g, " ").toLowerCase();
}
export function normalizeManaboxCondition(value) { return CONDITION_MAP.get(normKey(value)) || "near_mint"; }

// --- RFC-4180 CSV parser ----------------------------------------------------

function parseRfc4180Rows(text, delim) {
  const rows = [];
  let row = [], field = "", inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"') { if (i + 1 < text.length && text[i + 1] === '"') { field += '"'; i++; } else inQuotes = false; }
      else field += ch;
      continue;
    }
    if (ch === '"' && !field.length) inQuotes = true;
    else if (ch === delim) { row.push(field); field = ""; }
    else if (ch === "\r" || ch === "\n") {
      if (ch === "\r" && i + 1 < text.length && text[i + 1] === "\n") i++;
      row.push(field); rows.push(row); row = []; field = "";
    } else field += ch;
  }
  if (field.length || row.length) { row.push(field); rows.push(row); }
  return rows;
}

function detectDelimiter(csvBody, forced) {
  if (forced) return forced;
  const br = csvBody.search(/\r?\n|\r/), first = br >= 0 ? csvBody.slice(0, br) : csvBody;
  for (const d of [",", ";", "\t"]) {
    const h = new Set((parseRfc4180Rows(first, d)[0] || []).map(normalizeHeader));
    if (h.has("name") && (h.has("set code") || h.has("collector number") || h.has("scryfall id") || h.has("quantity"))) return d;
  }
  return ",";
}

export function parseManaboxCollectionCsv(csvText) {
  const raw = String(csvText ?? "").replace(/^\ufeff/, "");
  const empty = (w) => ({ containers: [], totalCopies: 0, hasPlainBasics: false, sourceFormat: "unknown", warnings: [w] });
  if (!raw.trim()) return empty("CSV is empty.");

  let body = raw, lineOffset = 1, forced = null;
  const br = raw.search(/\r?\n|\r/), sep = DELIM_DIRECTIVE_RE.exec((br >= 0 ? raw.slice(0, br) : raw).trim());
  if (sep) { forced = sep[1]; lineOffset = 2; body = br >= 0 ? raw.slice(br + (raw[br] === "\r" && raw[br + 1] === "\n" ? 2 : 1)) : ""; }
  const rows = parseRfc4180Rows(body, detectDelimiter(body, forced));
  if (!rows.length) return empty("CSV has no header row.");

  const colIdx = new Map();
  rows[0].map(normalizeHeader).forEach((h, i) => { if (h && !colIdx.has(h)) colIdx.set(h, i); });
  if (!colIdx.has("name")) return empty("Unrecognized ManaBox CSV header: missing Name column.");

  const isFull = colIdx.has("binder name") && colIdx.has("binder type");
  const containerMap = new Map(), warnings = [];
  let totalCopies = 0, hasPlainBasics = false;
  const cell = (row, col) => { const i = colIdx.get(col); return i !== undefined && i < row.length ? str(row[i]) : ""; };

  for (let r = 1; r < rows.length; r++) {
    const row = rows[r];
    if (!row.some((v) => str(v) !== "")) continue;
    const rowNum = r + lineOffset, name = cell(row, "name");
    if (!name) { warnings.push(`Row ${rowNum}: missing card name; skipped.`); continue; }
    const rawQty = colIdx.has("quantity") ? cell(row, "quantity") : "1";
    const qty = /^\d+$/.test(rawQty) ? parseInt(rawQty, 10) : NaN;
    if (!Number.isInteger(qty) || qty < 1) { warnings.push(`Row ${rowNum}: invalid quantity "${rawQty}" for "${name}"; skipped.`); continue; }

    const type = (isFull && cell(row, "binder type").toLowerCase() === "deck") ? "deck" : "binder";
    const cName = isFull ? (cell(row, "binder name") || "Main Binder") : "Main Binder";
    const cid = `${type}::${cName}`;
    let bucket = containerMap.get(cid);
    if (!bucket) { bucket = { id: cid, name: cName, type, expected: [], mergeMap: new Map(), expectedKeys: new Set(), totalExpected: 0 }; containerMap.set(cid, bucket); }

    const set = cell(row, "set code").toLowerCase(), collector_number = cell(row, "collector number");
    const rawFin = cell(row, "foil") || cell(row, "finish");
    const rawCond = cell(row, "condition");
    if (rawFin && !FINISH_MAP.has(normKey(rawFin))) warnings.push(`Row ${rowNum}: unrecognized finish "${rawFin}" for "${name}"; treated as nonfoil.`);
    if (rawCond && !CONDITION_MAP.has(normKey(rawCond))) warnings.push(`Row ${rowNum}: unrecognized condition "${rawCond}" for "${name}"; treated as near_mint.`);
    const finish = normalizeFinish(rawFin);
    const condition = normalizeManaboxCondition(rawCond);
    const lang = normalizeLang(cell(row, "language")), foldedName = foldCardName(name);
    const misprint = normalizeBool(cell(row, "misprint"));
    const altered = normalizeBool(cell(row, "altered"));
    const manabox_id = cell(row, "manabox id");
    const purchase_price = cell(row, "purchase price");
    const purchase_price_currency = cell(row, "purchase price currency");
    const baseKey = (set && collector_number)
      ? `${set}\0${collector_number.toLowerCase()}\0${finish}\0${condition}\0${lang}`
      : `\0${foldedName}\0${finish}\0${condition}\0${lang}`;
    const mergeKey = `${baseKey}\0${manabox_id}\0${purchase_price}\0${purchase_price_currency}\0${misprint ? 1 : 0}\0${altered ? 1 : 0}`;

    if (isPlainBasic(name)) hasPlainBasics = true;
    totalCopies += qty;
    bucket.totalExpected += qty;

    const ex = bucket.mergeMap.get(mergeKey);
    if (ex) {
      ex.quantity += qty;
      for (const [k, c] of [["set_name", "set name"], ["scryfall_id", "scryfall id"]]) if (!ex[k]) ex[k] = cell(row, c);
      if (!ex.rarity) ex.rarity = cell(row, "rarity").toLowerCase();
    } else {
      const baseExpKey = `${set}:${collector_number}:${finish}:${lang}`;
      const fullKey = bucket.expectedKeys.has(baseExpKey) ? `${baseExpKey}:${bucket.expected.length}` : baseExpKey;
      bucket.expectedKeys.add(fullKey);
      const item = {
        key: fullKey, name, foldedName, set, set_name: cell(row, "set name"),
        collector_number, finish, rarity: cell(row, "rarity").toLowerCase(), quantity: qty,
        manabox_id, scryfall_id: cell(row, "scryfall id"),
        purchase_price, purchase_price_currency,
        misprint, altered,
        signed: normalizeBool(cell(row, "signed")), proxy: normalizeBool(cell(row, "proxy")), condition, lang, added: cell(row, "added"),
      };
      bucket.mergeMap.set(mergeKey, item); bucket.expected.push(item);
    }
  }
  const containers = Array.from(containerMap.values(), ({ id, name, type, expected, totalExpected }) => ({ id, name, type, expected, totalExpected }))
    .sort((a, b) => (a.type !== b.type ? (a.type === "deck" ? -1 : 1) : cmpAlpha(a.name, b.name)));
  return { containers, totalCopies, hasPlainBasics, sourceFormat: isFull ? "full-collection" : "single-binder", warnings };
}

// --- Core 2-pass matching (shared by live classification & reconciliation) --

function matchScannedAgainstExpected(expectedList, scannedList, skipBasics) {
  const activeExpected = expectedList.filter((e) => !isSkippedExpected(e, skipBasics));
  const rem = activeExpected.map((e) => e.quantity || 0);
  const byPrint = new Map();
  const byName = createNameIndex();
  for (let i = 0; i < activeExpected.length; i++) {
    const exp = activeExpected[i];
    pushMap(byPrint, printingKey(exp.set, exp.collector_number, exp.finish), i);
    indexCardName(byName, exp.foldedName, i);
  }
  const exactPick = new Int32Array(scannedList.length).fill(-1);
  const mismatchPick = new Int32Array(scannedList.length).fill(-1);

  for (let i = 0; i < scannedList.length; i++) {
    const entry = scannedList[i];
    if (isSkippedScan(entry, skipBasics)) continue;
    const hits = byPrint.get(printingKey(entry.set, entry.collector_number, entry.finish));
    if (!hits) continue;
    const needName = !entry.set || !entry.collector_number;
    let pick = -1;
    for (const j of hits) {
      const exp = activeExpected[j];
      if (rem[j] <= 0 || (needName && !namesMatch(exp.foldedName, entry.foldedName))) continue;
      if (exp.lang === entry.lang) { pick = j; break; }
      if (pick < 0) pick = j;
    }
    if (pick >= 0) { rem[pick]--; exactPick[i] = pick; }
  }
  for (let i = 0; i < scannedList.length; i++) {
    if (exactPick[i] >= 0 || isSkippedScan(scannedList[i], skipBasics)) continue;
    const entry = scannedList[i];
    const exactHits = byName.full.get(entry.foldedName) || [];
    let pick = -1;
    for (const j of exactHits) if (rem[j] > 0) { pick = j; break; }
    if (pick < 0) {
      for (const j of lookupCardName(byName, entry.foldedName)) {
        if (rem[j] > 0 && namesMatch(activeExpected[j].foldedName, entry.foldedName)) { pick = j; break; }
      }
    }
    if (pick >= 0) { rem[pick]--; mismatchPick[i] = pick; }
  }
  return { activeExpected, rem, exactPick, mismatchPick };
}

// --- Audit state & pure mutations -------------------------------------------

export function createAuditState(parsedCsv, { fileName = "", skipBasics } = {}) {
  const containers = {}, containerOrder = [];
  for (const c of Array.isArray(parsedCsv?.containers) ? parsedCsv.containers : []) {
    containerOrder.push(c.id);
    setOwn(containers, c.id, {
      id: c.id, name: c.name, type: c.type === "deck" ? "deck" : "binder",
      expected: (c.expected || []).map((r) => ({ ...r })),
      scanned: [], startedAt: null, completedAt: null, checkedFixes: {},
    });
  }
  return {
    version: 1, fileName: str(fileName), importedAt: new Date().toISOString(),
    skipBasics: skipBasics !== undefined ? Boolean(skipBasics) : !parsedCsv?.hasPlainBasics,
    containers, containerOrder,
  };
}

export function getContainerExpectedTotal(auditState, containerId) {
  const c = getContainer(auditState, containerId);
  return c ? c.expected.reduce((n, it) => n + (isSkippedExpected(it, auditState.skipBasics) ? 0 : (it.quantity || 0)), 0) : 0;
}

function buildOtherNamesByCard(auditState, excludeId, skipBasics) {
  const idx = createNameIndex();
  for (const cid of auditState.containerOrder || []) {
    const other = cid === excludeId ? null : getContainer(auditState, cid);
    if (!other) continue;
    for (const exp of other.expected) if (!isSkippedExpected(exp, skipBasics)) indexCardName(idx, exp.foldedName, other.name);
  }
  return idx;
}

function classifyContainerEntries(auditState, containerId, scannedList, skipBasics) {
  const container = getContainer(auditState, containerId);
  if (!container) return [];
  const { activeExpected, exactPick, mismatchPick } = matchScannedAgainstExpected(container.expected, scannedList, skipBasics);
  const otherNames = buildOtherNamesByCard(auditState, containerId, skipBasics);
  const overCounts = new Map();
  return scannedList.map((raw, i) => {
    const e = { ...raw, status: "unlisted", detail: "", otherContainers: [], expectedKey: null };
    if (isSkippedScan(e, skipBasics)) return { ...e, detail: "Skipped plain basic" };
    if (exactPick[i] >= 0) return { ...e, status: "matched", expectedKey: activeExpected[exactPick[i]].key };
    if (mismatchPick[i] >= 0) {
      const exp = activeExpected[mismatchPick[i]];
      return { ...e, status: "printing_mismatch", detail: `Expected ${formatPrinting(exp)}`, expectedKey: exp.key };
    }
    const others = Array.from(new Set(lookupCardName(otherNames, e.foldedName))).sort(cmpAlpha);
    if (others.length) return { ...e, status: "moved", otherContainers: others, detail: `Listed in ${others.join(", ")}` };
    const matchedExp = activeExpected.find((exp) => namesMatch(exp.foldedName, e.foldedName));
    if (matchedExp) {
      const n = (overCounts.get(matchedExp.foldedName) || 0) + 1; overCounts.set(matchedExp.foldedName, n);
      return { ...e, status: "over", detail: `Extra copy (+${n} over expected)` };
    }
    return { ...e, status: "unlisted", detail: "Not in ManaBox export" };
  });
}

function replaceContainer(auditState, containerId, nextContainer) {
  const containers = {};
  for (const cid of auditState.containerOrder) setOwn(containers, cid, cid === containerId ? nextContainer : auditState.containers[cid]);
  return { ...auditState, containers };
}
const activeScannedCount = (c, skip) => c.scanned.reduce((n, s) => n + (isSkippedScan(s, skip) ? 0 : 1), 0);

export function recordAuditScan(auditState, containerId, scan, { label = "", manual = false } = {}) {
  const container = getContainer(auditState, containerId);
  if (!container) return { state: auditState, entry: null, skippedBasic: false, counted: 0, expectedTotal: 0 };
  const expectedTotal = getContainerExpectedTotal(auditState, containerId), name = str(scan?.name);
  if (auditState.skipBasics && !manual && isPlainBasic(name)) {
    return { state: auditState, entry: null, skippedBasic: true, counted: activeScannedCount(container, auditState.skipBasics), expectedTotal };
  }
  const rawEntry = {
    id: `sc-${Date.now().toString(36)}-${++scanIdCounter}`, label: String(label || ""), name, foldedName: foldCardName(name),
    set: str(scan?.set || scan?.set_code).toLowerCase(), set_name: str(scan?.set_name),
    collector_number: str(scan?.collector_number || scan?.number), finish: normalizeFinish(scan?.finish ?? scan?.foil),
    rarity: str(scan?.rarity).toLowerCase(), scryfall_id: str(scan?.scryfall_id),
    lang: normalizeLang(scan?.lang || scan?.language), candidates: cloneCandidates(scan?.candidates),
    status: "unlisted", detail: "", otherContainers: [], expectedKey: null, manual: Boolean(manual),
  };
  const nextScanned = classifyContainerEntries(auditState, containerId, [...container.scanned, rawEntry], auditState.skipBasics);
  const nextContainer = { ...container, scanned: nextScanned, startedAt: container.startedAt || new Date().toISOString() };
  const state = replaceContainer(auditState, containerId, nextContainer);
  return { state, entry: nextScanned[nextScanned.length - 1], skippedBasic: false, counted: activeScannedCount(nextContainer, state.skipBasics), expectedTotal };
}

export function undoAuditScan(auditState, containerId, entryId) {
  const c = getContainer(auditState, containerId);
  if (!c || !c.scanned.length) return auditState;
  const idx = entryId ? c.scanned.findIndex((e) => e.id === entryId) : c.scanned.length - 1;
  if (idx < 0) return auditState;
  const remaining = [...c.scanned.slice(0, idx), ...c.scanned.slice(idx + 1)];
  const scanned = classifyContainerEntries(auditState, containerId, remaining, auditState.skipBasics);
  return replaceContainer(auditState, containerId, {
    ...c, scanned, startedAt: scanned.length ? c.startedAt : null, completedAt: scanned.length ? c.completedAt : null,
  });
}

export function updateAuditScanEntry(auditState, containerId, entryId, patch) {
  const c = getContainer(auditState, containerId);
  if (!c || !entryId || !patch || typeof patch !== "object") return auditState;
  const idx = c.scanned.findIndex((e) => e.id === entryId);
  if (idx < 0) return auditState;
  const cur = c.scanned[idx], nextName = patch.name !== undefined ? str(patch.name) : cur.name;
  const updated = {
    ...cur, name: nextName, foldedName: foldCardName(nextName),
    set: patch.set !== undefined ? str(patch.set).toLowerCase() : cur.set,
    set_name: patch.set_name !== undefined ? str(patch.set_name) : cur.set_name,
    collector_number: patch.collector_number !== undefined ? str(patch.collector_number) : cur.collector_number,
    finish: patch.finish !== undefined ? normalizeFinish(patch.finish) : cur.finish,
    scryfall_id: patch.scryfall_id !== undefined ? str(patch.scryfall_id) : cur.scryfall_id,
    rarity: patch.rarity !== undefined ? str(patch.rarity).toLowerCase() : cur.rarity,
    lang: patch.lang !== undefined ? normalizeLang(patch.lang) : cur.lang,
  };
  const nextList = c.scanned.map((e, i) => (i === idx ? updated : e));
  return replaceContainer(auditState, containerId, { ...c, scanned: classifyContainerEntries(auditState, containerId, nextList, auditState.skipBasics) });
}

export function markMissingAsFound(auditState, containerId, expectedKey) {
  const c = getContainer(auditState, containerId);
  if (!c || !expectedKey) return auditState;
  const hit = reconcileContainerLocal(c, auditState.skipBasics).missing.find((m) => m.expected.key === expectedKey);
  const exp = hit ? hit.expected : c.expected.find((e) => e.key === expectedKey);
  return exp ? recordAuditScan(auditState, containerId, { ...exp, candidates: [] }, { label: "Manual", manual: true }).state : auditState;
}

export function resetContainerAudit(auditState, containerId) {
  const c = getContainer(auditState, containerId);
  return c ? replaceContainer(auditState, containerId, { ...c, scanned: [], startedAt: null, completedAt: null, checkedFixes: {} }) : auditState;
}

export function toggleFixChecked(auditState, containerId, fixId) {
  const c = getContainer(auditState, containerId);
  if (!c || !fixId) return auditState;
  const nextChecked = {};
  for (const [k, v] of Object.entries(c.checkedFixes || {})) if (v) setOwn(nextChecked, k, true);
  if (hasOwn(nextChecked, fixId)) delete nextChecked[fixId]; else setOwn(nextChecked, fixId, true);
  return replaceContainer(auditState, containerId, { ...c, checkedFixes: nextChecked });
}

export function setAuditSkipBasics(auditState, skipBasics) {
  if (!auditState || typeof auditState !== "object") return auditState;
  const nextSkip = Boolean(skipBasics), containers = {};
  for (const cid of auditState.containerOrder || []) {
    const c = getContainer(auditState, cid);
    if (c) setOwn(containers, cid, { ...c, scanned: classifyContainerEntries(auditState, cid, c.scanned, nextSkip) });
  }
  return { ...auditState, skipBasics: nextSkip, containers };
}

// --- Reconciliation (single container & cross-container) --------------------

function reconcileContainerLocal(container, skipBasics) {
  const { activeExpected, rem, exactPick, mismatchPick } = matchScannedAgainstExpected(container.expected, container.scanned, skipBasics);
  const expectedTotal = activeExpected.reduce((acc, e) => acc + (e.quantity || 0), 0);
  const matchedIds = activeExpected.map(() => []), mismatchMap = new Map(), extraMap = new Map();
  const isChecked = (id) => Boolean(hasOwn(container.checkedFixes, id) && container.checkedFixes[id]);
  let countedTotal = 0;

  for (let i = 0; i < container.scanned.length; i++) {
    const s = container.scanned[i];
    if (isSkippedScan(s, skipBasics)) continue;
    countedTotal++;
    if (exactPick[i] >= 0) { matchedIds[exactPick[i]].push(s.id); continue; }
    if (mismatchPick[i] >= 0) {
      const exp = activeExpected[mismatchPick[i]], mKey = `${mismatchPick[i]}\0${printingKey(s.set, s.collector_number, s.finish)}`;
      const prev = mismatchMap.get(mKey), id = `mm:${exp.key}:${exp.condition}->${s.set}:${s.collector_number}:${s.finish}`;
      if (prev) prev.count++;
      else mismatchMap.set(mKey, { id, expected: exp, scanned: s, count: 1, detail: `Expected ${formatPrinting(exp)} (scanned ${formatPrinting(s)})`, checked: isChecked(id) });
      continue;
    }
    const eKey = `${s.foldedName}\0${printingKey(s.set, s.collector_number, s.finish)}\0${s.lang || "en"}`;
    const prev = extraMap.get(eKey), id = `ex:${s.set}:${s.collector_number}:${s.finish}:${s.foldedName}`;
    if (prev) prev.extraCount++; else extraMap.set(eKey, { id, scanned: s, extraCount: 1, alsoIn: [], checked: isChecked(id) });
  }
  const matched = [], missing = [];
  for (let i = 0; i < activeExpected.length; i++) {
    const exp = activeExpected[i];
    if (matchedIds[i].length) matched.push({ expected: exp, count: matchedIds[i].length, scannedIds: matchedIds[i] });
    if (rem[i] > 0) {
      const id = `ms:${exp.key}:${exp.condition}${(!exp.set && !exp.collector_number) ? `:${exp.foldedName}` : ""}`;
      missing.push({ id, expected: exp, missingCount: rem[i], foundIn: [], checked: isChecked(id) });
    }
  }
  const mismatches = Array.from(mismatchMap.values()), extras = Array.from(extraMap.values());
  const fixCount = mismatches.length + missing.length + extras.length;
  return { containerId: container.id, name: container.name, type: container.type, expectedTotal, countedTotal, matched, mismatches, missing, extras, clean: fixCount === 0, fixCount };
}

function reconcileLocals(auditState) {
  const locals = [];
  for (const cid of Array.isArray(auditState?.containerOrder) ? auditState.containerOrder : []) {
    const c = getContainer(auditState, cid);
    if (c) locals.push(reconcileContainerLocal(c, auditState.skipBasics));
  }
  const extraByCard = createNameIndex(), missingByCard = createNameIndex();
  for (const loc of locals) {
    for (const ex of loc.extras) indexCardName(extraByCard, ex.scanned.foldedName, { id: loc.containerId, name: loc.name });
    for (const ms of loc.missing) indexCardName(missingByCard, ms.expected.foldedName, { id: loc.containerId, name: loc.name });
  }
  const others = (list, excl) => Array.from(new Set((list || []).filter((x) => x.id !== excl).map((x) => x.name))).sort(cmpAlpha);
  for (const loc of locals) {
    for (const ms of loc.missing) ms.foundIn = others(lookupCardName(extraByCard, ms.expected.foldedName), loc.containerId);
    for (const ex of loc.extras) ex.alsoIn = others(lookupCardName(missingByCard, ex.scanned.foldedName), loc.containerId);
  }
  return locals;
}

export function reconcileContainer(auditState, containerId) {
  const target = getContainer(auditState, containerId);
  if (!target) return { containerId: String(containerId || ""), name: "", type: "binder", expectedTotal: 0, countedTotal: 0, matched: [], mismatches: [], missing: [], extras: [], clean: true, fixCount: 0 };
  return reconcileLocals(auditState).find((l) => l.containerId === containerId) || reconcileContainerLocal(target, auditState.skipBasics);
}

export function reconcileAll(auditState) {
  const locals = reconcileLocals(auditState);
  let totalExpected = 0, totalCounted = 0, auditedContainers = 0, totalFixes = 0;
  const missingIdx = createNameIndex(), extraList = [], moveMap = new Map();
  for (const loc of locals) {
    totalExpected += loc.expectedTotal;
    totalCounted += loc.countedTotal;
    if (loc.countedTotal > 0) { auditedContainers++; totalFixes += loc.fixCount; }
    for (const ms of loc.missing) indexCardName(missingIdx, ms.expected.foldedName, { cid: loc.containerId, name: loc.name, rem: ms.missingCount, exp: ms.expected });
    for (const ex of loc.extras) extraList.push({ cid: loc.containerId, name: loc.name, rem: ex.extraCount, s: ex.scanned });
  }
  for (const ex of extraList) {
    for (const ms of lookupCardName(missingIdx, ex.s.foldedName)) {
      if (ex.rem <= 0) break;
      if (ms.rem <= 0 || ms.cid === ex.cid) continue;
      const count = Math.min(ex.rem, ms.rem); ex.rem -= count; ms.rem -= count;
      const k = `${ms.exp.foldedName}\0${ms.name}\0${ex.name}\0${ex.s.set}\0${ex.s.collector_number}\0${ex.s.finish}`, prev = moveMap.get(k);
      if (prev) prev.count += count;
      else moveMap.set(k, { name: ex.s.name || ms.exp.name, fromContainer: ms.name, toContainer: ex.name, count, set: ex.s.set, collector_number: ex.s.collector_number, finish: ex.s.finish });
    }
  }
  return { containers: locals, totalExpected, totalCounted, auditedContainers, totalContainers: locals.length, movedBetweenContainers: Array.from(moveMap.values()), totalFixes };
}

// --- Lossless ManaBox CSV / Deck .txt / Fix Checklist Exporters -------------

function formatManaboxCsvRows(rows) {
  const merged = new Map();
  for (const it of rows) {
    const qty = Math.max(1, parseInt(it.quantity ?? 1, 10) || 1);
    const cols = [
      str(it.name), str(it.set).toUpperCase(), str(it.set_name), str(it.collector_number),
      manaboxFinish(it.finish), str(it.rarity).toLowerCase(), "", str(it.manabox_id),
      str(it.scryfall_id), str(it.purchase_price), it.misprint ? "true" : "false",
      it.altered ? "true" : "false", normalizeManaboxCondition(it.condition), normalizeLang(it.lang), str(it.purchase_price_currency),
    ];
    const sig = cols.join("\0"), prev = merged.get(sig);
    if (prev) prev.qty += qty; else merged.set(sig, { cols, qty });
  }
  const lines = [MANABOX_COLUMNS.map(escapeCsvCell).join(",")];
  for (const { cols, qty } of merged.values()) { cols[6] = String(qty); lines.push(cols.map(escapeCsvCell).join(",")); }
  return `${lines.join("\n")}\n`;
}

const extraToRow = (ex) => ({
  ...ex.scanned, quantity: ex.extraCount, manabox_id: "", purchase_price: "",
  purchase_price_currency: "", misprint: false, altered: false, condition: "near_mint", lang: ex.scanned.lang || "en",
});

function verifiedRowsForContainer(auditState, containerId) {
  const c = getContainer(auditState, containerId), scanById = new Map((c?.scanned || []).map((s) => [s.id, s]));
  const rec = reconcileContainer(auditState, containerId), rows = [];
  for (const m of rec.matched) {
    const sid = m.expected.scryfall_id || (m.scannedIds || []).map((id) => scanById.get(id)?.scryfall_id).find(Boolean) || "";
    rows.push({ ...m.expected, quantity: m.count, scryfall_id: sid, condition: normalizeManaboxCondition(m.expected.condition) });
  }
  for (const mm of rec.mismatches) {
    const e = mm.expected, s = mm.scanned;
    const samePrinting = Boolean(e.set) && e.set === s.set && e.collector_number.toLowerCase() === s.collector_number.toLowerCase();
    rows.push({
      ...e, name: s.name || e.name, set: s.set,
      set_name: samePrinting ? (s.set_name || e.set_name) : (s.set_name || str(s.set).toUpperCase()),
      collector_number: s.collector_number,
      finish: s.finish, rarity: s.rarity || e.rarity,
      scryfall_id: samePrinting ? (s.scryfall_id || e.scryfall_id) : s.scryfall_id,
      manabox_id: samePrinting ? e.manabox_id : "", quantity: mm.count,
      condition: normalizeManaboxCondition(e.condition), lang: e.lang || s.lang || "en",
    });
  }
  for (const ex of rec.extras) rows.push(extraToRow(ex));
  if (c && auditState.skipBasics) {
    for (const e of c.expected) {
      if (isSkippedExpected(e, true)) rows.push({ ...e, condition: normalizeManaboxCondition(e.condition) });
    }
  }
  return rows;
}

export function exportReconciledBinderCsv(auditState, containerId) { return formatManaboxCsvRows(verifiedRowsForContainer(auditState, containerId)); }
export function exportExtrasCsv(auditState, containerId) { return formatManaboxCsvRows(reconcileContainer(auditState, containerId).extras.map(extraToRow)); }

export function exportReconciledDeckTxt(auditState, containerId) {
  const rows = verifiedRowsForContainer(auditState, containerId);
  if (!rows.length) return "";
  const merged = new Map();
  for (const r of rows) {
    const k = `${foldCardName(r.name)}\0${printingKey(r.set, r.collector_number, r.finish)}`, prev = merged.get(k);
    if (prev) prev.quantity += r.quantity; else merged.set(k, { ...r });
  }
  const sorted = Array.from(merged.values()).sort((a, b) => cmpAlpha(a.name, b.name) || a.set.localeCompare(b.set) || a.collector_number.localeCompare(b.collector_number));
  return `${sorted.map((r) => {
    const setPart = r.set ? (r.collector_number ? ` (${r.set.toUpperCase()}) ${r.collector_number}` : ` (${r.set.toUpperCase()})`) : "";
    return `${r.quantity} ${r.name}${setPart}${r.finish === "foil" ? " *F*" : r.finish === "etched" ? " *E*" : ""}`;
  }).join("\n")}\n`;
}

export function buildFixChecklist(auditState, containerId) {
  const rec = reconcileContainer(auditState, containerId), items = [];
  for (const mm of rec.mismatches) {
    items.push({ id: mm.id, kind: "mismatch", title: mm.expected.name, checked: mm.checked,
      action: `Change printing: ${mm.count > 1 ? `${mm.count}x ` : ""}${formatPrinting(mm.expected)} -> ${formatPrinting(mm.scanned)}` });
  }
  for (const ex of rec.extras) {
    const moved = ex.alsoIn.length > 0;
    items.push({ id: ex.id, kind: moved ? "moved" : "extra", title: ex.scanned.name, checked: ex.checked,
      action: moved ? `Moved from ${ex.alsoIn.join(", ")}: ${ex.extraCount}x ${formatPrinting(ex.scanned)}`
        : `Add ${ex.extraCount}x ${formatPrinting(ex.scanned)} to ${rec.name}` });
  }
  for (const ms of rec.missing) {
    const moved = ms.foundIn.length > 0;
    items.push({ id: ms.id, kind: moved ? "moved" : "missing", title: ms.expected.name, checked: ms.checked,
      action: moved ? `Found in ${ms.foundIn.join(", ")}: move or remove ${ms.missingCount}x ${formatPrinting(ms.expected)}`
        : `Remove ${ms.missingCount}x ${formatPrinting(ms.expected)} (not found)` });
  }
  return items;
}

export function formatFixChecklistText(auditState, containerId) {
  if (!getContainer(auditState, containerId)) return "";
  const rec = reconcileContainer(auditState, containerId), checklist = buildFixChecklist(auditState, containerId);
  const header = `Deck Lab Audit — ${rec.name} (${rec.type === "deck" ? "Deck" : "Binder"})`;
  if (rec.clean && rec.countedTotal > 0) return `${header}\nVerified: ${rec.countedTotal}/${rec.expectedTotal} — 100% Match (no fixes needed)\n`;
  return `${[header, `Verified: ${rec.countedTotal}/${rec.expectedTotal} · ${checklist.length} fix${checklist.length === 1 ? "" : "es"}`,
    ...checklist.map((it) => `[${it.checked ? "x" : " "}] ${it.title} — ${it.action}`)].join("\n")}\n`;
}

// --- Compact localStorage JSON round-trip -----------------------------------

const EXP_OPT = [["sn", "set_name"], ["r", "rarity"], ["mid", "manabox_id"], ["sid", "scryfall_id"], ["pp", "purchase_price"], ["ppc", "purchase_price_currency"], ["ad", "added"]];
const EXP_FLAGS = [["mp", "misprint"], ["al", "altered"], ["sg", "signed"], ["px", "proxy"]];
const SCAN_OPT = [["lb", "label"], ["sn", "set_name"], ["r", "rarity"], ["sid", "scryfall_id"]];

function compactExpected(e) {
  const o = { n: e.name, s: e.set, cn: e.collector_number, q: e.quantity };
  for (const [s, f] of EXP_OPT) if (e[f]) o[s] = e[f];
  for (const [s, f] of EXP_FLAGS) if (e[f]) o[s] = 1;
  if (e.finish !== "nonfoil") o.f = e.finish;
  if (e.condition !== "near_mint") o.c = e.condition;
  if (e.lang && e.lang !== "en") o.l = e.lang;
  if (e.key && e.key !== `${e.set}:${e.collector_number}:${e.finish}:${e.lang}`) o.k = e.key;
  return o;
}
function expandExpected(e) {
  const name = str(e.n ?? e.name), set = str(e.s ?? e.set).toLowerCase(), collector_number = str(e.cn ?? e.collector_number);
  const finish = normalizeFinish(e.f ?? e.finish), lang = normalizeLang(e.l ?? e.lang);
  return {
    key: str(e.k) || `${set}:${collector_number}:${finish}:${lang}`, name, foldedName: foldCardName(name), set, set_name: str(e.sn ?? e.set_name),
    collector_number, finish, rarity: str(e.r ?? e.rarity).toLowerCase(), quantity: Math.max(1, parseInt(e.q ?? e.quantity ?? 1, 10) || 1),
    manabox_id: str(e.mid ?? e.manabox_id), scryfall_id: str(e.sid ?? e.scryfall_id), purchase_price: str(e.pp ?? e.purchase_price),
    purchase_price_currency: str(e.ppc ?? e.purchase_price_currency), misprint: Boolean(e.mp ?? e.misprint), altered: Boolean(e.al ?? e.altered),
    signed: Boolean(e.sg ?? e.signed), proxy: Boolean(e.px ?? e.proxy), condition: normalizeManaboxCondition(e.c ?? e.condition), lang, added: str(e.ad ?? e.added),
  };
}
function compactScan(s) {
  const o = { id: s.id, n: s.name, s: s.set, cn: s.collector_number };
  for (const [k, f] of SCAN_OPT) if (s[f]) o[k] = s[f];
  if (s.finish !== "nonfoil") o.f = s.finish;
  if (s.lang && s.lang !== "en") o.l = s.lang;
  if (s.manual) o.m = 1;
  return o;
}
function expandScan(s) {
  const name = str(s.n ?? s.name);
  return {
    id: String(s.id || `sc-${Date.now().toString(36)}-${++scanIdCounter}`), label: String(s.lb ?? s.label ?? ""),
    name, foldedName: foldCardName(name), set: str(s.s ?? s.set).toLowerCase(), set_name: str(s.sn ?? s.set_name),
    collector_number: str(s.cn ?? s.collector_number), finish: normalizeFinish(s.f ?? s.finish),
    rarity: str(s.r ?? s.rarity).toLowerCase(), scryfall_id: str(s.sid ?? s.scryfall_id), lang: normalizeLang(s.l ?? s.lang),
    candidates: cloneCandidates(s.cand ?? s.candidates), status: "unlisted", detail: "", otherContainers: [], expectedKey: null, manual: Boolean(s.m ?? s.manual),
  };
}
export function serializeAuditState(auditState) {
  if (!auditState || typeof auditState !== "object" || auditState.version !== 1) return "";
  const containers = {};
  for (const cid of auditState.containerOrder || []) {
    const c = getContainer(auditState, cid);
    if (!c) continue;
    const checked = Object.keys(c.checkedFixes || {}).filter((k) => hasOwn(c.checkedFixes, k) && c.checkedFixes[k]);
    const packed = { id: c.id, name: c.name, type: c.type, expected: c.expected.map(compactExpected), scanned: c.scanned.map(compactScan) };
    if (c.startedAt) packed.startedAt = c.startedAt; if (c.completedAt) packed.completedAt = c.completedAt;
    if (checked.length) packed.checkedFixes = checked;
    setOwn(containers, cid, packed);
  }
  return JSON.stringify({
    version: 1, fileName: str(auditState.fileName), importedAt: str(auditState.importedAt),
    skipBasics: Boolean(auditState.skipBasics), containerOrder: Array.isArray(auditState.containerOrder) ? [...auditState.containerOrder] : [], containers,
  });
}
export function deserializeAuditState(jsonString) {
  if (typeof jsonString !== "string" || !jsonString.trim()) return null;
  try {
    const raw = JSON.parse(jsonString);
    if (!raw || typeof raw !== "object" || Array.isArray(raw) || raw.version !== 1) return null;
    if (!Array.isArray(raw.containerOrder) || !raw.containers || typeof raw.containers !== "object" || Array.isArray(raw.containers)) return null;
    const containers = {}, containerOrder = [];
    for (const cid of raw.containerOrder) {
      const c = typeof cid === "string" && hasOwn(raw.containers, cid) ? raw.containers[cid] : null;
      if (!c || typeof c !== "object" || typeof c.name !== "string" || !Array.isArray(c.expected) || !Array.isArray(c.scanned)) return null;
      const checkedFixes = {};
      if (Array.isArray(c.checkedFixes)) { for (const fid of c.checkedFixes) if (typeof fid === "string" && fid) setOwn(checkedFixes, fid, true); }
      else if (c.checkedFixes && typeof c.checkedFixes === "object") { for (const [fid, val] of Object.entries(c.checkedFixes)) if (val) setOwn(checkedFixes, fid, true); }
      containerOrder.push(cid);
      setOwn(containers, cid, {
        id: cid, name: c.name, type: c.type === "deck" ? "deck" : "binder",
        expected: c.expected.map(expandExpected), scanned: c.scanned.map(expandScan),
        startedAt: typeof c.startedAt === "string" ? c.startedAt : null, completedAt: typeof c.completedAt === "string" ? c.completedAt : null, checkedFixes,
      });
    }
    const hydrated = { version: 1, fileName: str(raw.fileName), importedAt: str(raw.importedAt), skipBasics: Boolean(raw.skipBasics), containers, containerOrder };
    for (const cid of containerOrder) hydrated.containers[cid].scanned = classifyContainerEntries(hydrated, cid, hydrated.containers[cid].scanned, hydrated.skipBasics);
    return hydrated;
  } catch (_) { return null; }
}
