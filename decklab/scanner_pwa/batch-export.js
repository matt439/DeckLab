/* Deck Lab Scanner — Pure ES module Audit Batch Capture & ZIP Exporter.
 * Zero external dependencies, Node.js-testable: perspective-rectified card & footer
 * crops, IEEE 802.3 CRC32 + STORE ZIP writer, IndexedDB storage with in-memory
 * fallback, and full-evidence batch.json manifest generation. */

export const BATCH_SCHEMA_VERSION = 1;
export const BATCH_DB_NAME = "decklab-scanner-batch-v1";
const BATCH_STORE_NAME = "items";

export const BATCH_PRESETS = Object.freeze([
  "creatures-w", "creatures-u", "creatures-b", "creatures-r", "creatures-g",
  "creatures-multi", "creatures-colorless",
  "spells-w", "spells-u", "spells-b", "spells-r", "spells-g",
  "spells-multi", "spells-colorless",
  "lands-mono", "lands-multi-w", "lands-multi-u", "lands-multi-b", "lands-multi-r",
  "lands-colorless", "tokens",
]);

const CARD_OUT_W = 420;
const CARD_OUT_H = 586;
const FOOTER_OUT_W = 420;
const FOOTER_OUT_H = 126;
const FOOTER_RECT = [0.01, 0.895, 0.52, 0.995];
const FALLBACK_MAX_SIDE = 640;

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);

// --- Perspective homography & RGBA warping ----------------------------------

function solve8x8(A, b) {
  const n = 8;
  const M = A.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < n; col++) {
    let pivot = col;
    for (let r = col + 1; r < n; r++) {
      if (Math.abs(M[r][col]) > Math.abs(M[pivot][col])) pivot = r;
    }
    if (Math.abs(M[pivot][col]) < 1e-12) return null;
    if (pivot !== col) { const tmp = M[col]; M[col] = M[pivot]; M[pivot] = tmp; }
    const diag = M[col][col];
    for (let j = col; j <= n; j++) M[col][j] /= diag;
    for (let r = 0; r < n; r++) {
      if (r === col) continue;
      const f = M[r][col];
      if (!f) continue;
      for (let j = col; j <= n; j++) M[r][j] -= f * M[col][j];
    }
  }
  return M.map((row) => row[n]);
}

export function computeHomography(srcPts, dstPts) {
  if (!Array.isArray(srcPts) || !Array.isArray(dstPts) || srcPts.length !== 4 || dstPts.length !== 4) return null;
  const A = [];
  const b = [];
  for (let i = 0; i < 4; i++) {
    const [sx, sy] = srcPts[i];
    const [dx, dy] = dstPts[i];
    if (!Number.isFinite(sx) || !Number.isFinite(sy) || !Number.isFinite(dx) || !Number.isFinite(dy)) return null;
    A.push([sx, sy, 1, 0, 0, 0, -dx * sx, -dx * sy]);
    b.push(dx);
    A.push([0, 0, 0, sx, sy, 1, -dy * sx, -dy * sy]);
    b.push(dy);
  }
  const sol = solve8x8(A, b);
  return sol ? [sol[0], sol[1], sol[2], sol[3], sol[4], sol[5], sol[6], sol[7], 1] : null;
}

function applyHomography(h, x, y) {
  const w = h[6] * x + h[7] * y + h[8];
  if (!Number.isFinite(w) || Math.abs(w) < 1e-12) return [0, 0];
  return [(h[0] * x + h[1] * y + h[2]) / w, (h[3] * x + h[4] * y + h[5]) / w];
}

function sampleBilinearClamped(rgba, w, h, sx, sy, out, dstOff) {
  const cx = clamp(sx, 0, w - 1);
  const cy = clamp(sy, 0, h - 1);
  const x0 = Math.floor(cx), y0 = Math.floor(cy);
  const x1 = x0 + 1 < w ? x0 + 1 : x0;
  const y1 = y0 + 1 < h ? y0 + 1 : y0;
  const fx = cx - x0, fy = cy - y0;
  const w00 = (1 - fx) * (1 - fy), w10 = fx * (1 - fy), w01 = (1 - fx) * fy, w11 = fx * fy;
  const p00 = (y0 * w + x0) * 4, p10 = (y0 * w + x1) * 4;
  const p01 = (y1 * w + x0) * 4, p11 = (y1 * w + x1) * 4;
  out[dstOff] = Math.round(rgba[p00] * w00 + rgba[p10] * w10 + rgba[p01] * w01 + rgba[p11] * w11);
  out[dstOff + 1] = Math.round(rgba[p00 + 1] * w00 + rgba[p10 + 1] * w10 + rgba[p01 + 1] * w01 + rgba[p11 + 1] * w11);
  out[dstOff + 2] = Math.round(rgba[p00 + 2] * w00 + rgba[p10 + 2] * w10 + rgba[p01 + 2] * w01 + rgba[p11 + 2] * w11);
  out[dstOff + 3] = 255;
}

export function warpPerspectiveRgba(rgba, srcW, srcH, h, outW, outH) {
  const out = new Uint8Array(outW * outH * 4);
  for (let y = 0; y < outH; y++) {
    const py = y + 0.5;
    const rowOff = y * outW * 4;
    for (let x = 0; x < outW; x++) {
      const px = x + 0.5;
      const denom = h[6] * px + h[7] * py + h[8];
      const sx = denom ? (h[0] * px + h[1] * py + h[2]) / denom - 0.5 : 0;
      const sy = denom ? (h[3] * px + h[4] * py + h[5]) / denom - 0.5 : 0;
      sampleBilinearClamped(rgba, srcW, srcH, sx, sy, out, rowOff + x * 4);
    }
  }
  return out;
}

function resizeRgbaBilinear(rgba, srcW, srcH, dstW, dstH) {
  const out = new Uint8Array(dstW * dstH * 4);
  const xr = srcW / dstW, yr = srcH / dstH;
  for (let y = 0; y < dstH; y++) {
    const sy = (y + 0.5) * yr - 0.5;
    const rowOff = y * dstW * 4;
    for (let x = 0; x < dstW; x++) {
      sampleBilinearClamped(rgba, srcW, srcH, (x + 0.5) * xr - 0.5, sy, out, rowOff + x * 4);
    }
  }
  return out;
}

function validCorners(corners) {
  if (!Array.isArray(corners) || corners.length !== 4) return false;
  return corners.every((p) => Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]));
}

export function cropCardAndFooterRgba(rgba, width, height, corners, opts = {}) {
  const cardW = opts.cardW || CARD_OUT_W;
  const cardH = opts.cardH || CARD_OUT_H;
  const footerW = opts.footerW || FOOTER_OUT_W;
  const footerH = opts.footerH || FOOTER_OUT_H;
  const maxFallback = opts.fallbackMaxSide || FALLBACK_MAX_SIDE;
  if (!rgba || !width || !height) return { card: null, footer: null };

  if (validCorners(corners)) {
    const dstCard = corners.map(([x, y]) => [x * width, y * height]);
    const cardHmat = computeHomography([[0, 0], [cardW, 0], [cardW, cardH], [0, cardH]], dstCard);
    if (cardHmat) {
      const cardRgba = warpPerspectiveRgba(rgba, width, height, cardHmat, cardW, cardH);
      const [fl, ft, fr, fb] = FOOTER_RECT;
      const footerCardPts = [
        [fl * cardW, ft * cardH], [fr * cardW, ft * cardH],
        [fr * cardW, fb * cardH], [fl * cardW, fb * cardH],
      ];
      const footerSrcPts = footerCardPts.map(([x, y]) => applyHomography(cardHmat, x, y));
      const footerHmat = computeHomography([[0, 0], [footerW, 0], [footerW, footerH], [0, footerH]], footerSrcPts);
      const footerRgba = footerHmat ? warpPerspectiveRgba(rgba, width, height, footerHmat, footerW, footerH) : null;
      return {
        card: { rgba: cardRgba, width: cardW, height: cardH },
        footer: footerRgba ? { rgba: footerRgba, width: footerW, height: footerH } : null,
      };
    }
  }

  const scale = Math.min(1, maxFallback / Math.max(width, height));
  const dw = Math.max(1, Math.round(width * scale));
  const dh = Math.max(1, Math.round(height * scale));
  const fallbackRgba = (dw === width && dh === height) ? new Uint8Array(rgba) : resizeRgbaBilinear(rgba, width, height, dw, dh);
  return { card: { rgba: fallbackRgba, width: dw, height: dh }, footer: null };
}

export async function encodeRgbaToJpegBytes(rgba, width, height, quality = 0.78) {
  if (!rgba || !width || !height || typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  const clamped = rgba instanceof Uint8ClampedArray ? rgba : new Uint8ClampedArray(rgba.buffer, rgba.byteOffset, rgba.byteLength);
  ctx.putImageData(new ImageData(clamped, width, height), 0, 0);
  if (typeof canvas.toBlob === "function") {
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    if (blob) return new Uint8Array(await blob.arrayBuffer());
  }
  const dataUrl = canvas.toDataURL("image/jpeg", quality);
  const idx = dataUrl.indexOf(",");
  if (idx < 0) return null;
  const bin = atob(dataUrl.slice(idx + 1));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

// --- Pure-JS CRC32 & STORE ZIP writer ---------------------------------------

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
    table[i] = c >>> 0;
  }
  return table;
})();

export function crc32(bytes) {
  let c = 0xFFFFFFFF;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

function dosDateTime(date = new Date()) {
  const d = date instanceof Date && !Number.isNaN(date.getTime()) ? date : new Date();
  const year = clamp(d.getFullYear(), 1980, 2107) - 1980;
  const dosDate = (year << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
  const dosTime = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
  return { dosTime, dosDate };
}

export function buildZip(entries, date = new Date()) {
  const enc = new TextEncoder();
  const { dosTime, dosDate } = dosDateTime(date);
  const prepared = [];
  let localTotal = 0;
  let centralTotal = 0;

  for (const item of entries || []) {
    const nameBytes = enc.encode(String(item.name || ""));
    const dataBytes = typeof item.data === "string"
      ? enc.encode(item.data)
      : (item.data instanceof Uint8Array ? item.data : new Uint8Array(item.data || 0));
    const crc = crc32(dataBytes);
    const offset = localTotal;
    localTotal += 30 + nameBytes.length + dataBytes.length;
    centralTotal += 46 + nameBytes.length;
    prepared.push({ nameBytes, dataBytes, crc, offset });
  }

  const out = new Uint8Array(localTotal + centralTotal + 22);
  const view = new DataView(out.buffer);
  let pos = 0;

  for (const p of prepared) {
    view.setUint32(pos, 0x04034b50, true);      // Local file header signature
    view.setUint16(pos + 4, 20, true);          // Version needed (2.0)
    view.setUint16(pos + 6, 0x0800, true);      // UTF-8 filename flag
    view.setUint16(pos + 8, 0, true);           // Compression: STORE
    view.setUint16(pos + 10, dosTime, true);
    view.setUint16(pos + 12, dosDate, true);
    view.setUint32(pos + 14, p.crc, true);
    view.setUint32(pos + 18, p.dataBytes.length, true);
    view.setUint32(pos + 22, p.dataBytes.length, true);
    view.setUint16(pos + 26, p.nameBytes.length, true);
    view.setUint16(pos + 28, 0, true);          // Extra length
    pos += 30;
    out.set(p.nameBytes, pos); pos += p.nameBytes.length;
    out.set(p.dataBytes, pos); pos += p.dataBytes.length;
  }

  const centralOffset = pos;
  for (const p of prepared) {
    view.setUint32(pos, 0x02014b50, true);      // Central directory header signature
    view.setUint16(pos + 4, 20, true);          // Version made by
    view.setUint16(pos + 6, 20, true);          // Version needed
    view.setUint16(pos + 8, 0x0800, true);      // UTF-8 flag
    view.setUint16(pos + 10, 0, true);          // Compression: STORE
    view.setUint16(pos + 12, dosTime, true);
    view.setUint16(pos + 14, dosDate, true);
    view.setUint32(pos + 16, p.crc, true);
    view.setUint32(pos + 20, p.dataBytes.length, true);
    view.setUint32(pos + 24, p.dataBytes.length, true);
    view.setUint16(pos + 28, p.nameBytes.length, true);
    view.setUint16(pos + 30, 0, true);          // Extra length
    view.setUint16(pos + 32, 0, true);          // Comment length
    view.setUint16(pos + 34, 0, true);          // Disk start
    view.setUint16(pos + 36, 0, true);          // Internal attrs
    view.setUint32(pos + 38, 0, true);          // External attrs
    view.setUint32(pos + 42, p.offset, true);   // Relative offset of local header
    pos += 46;
    out.set(p.nameBytes, pos); pos += p.nameBytes.length;
  }

  view.setUint32(pos, 0x06054b50, true);        // End of central directory signature
  view.setUint16(pos + 4, 0, true);             // Disk number
  view.setUint16(pos + 6, 0, true);             // Central dir start disk
  view.setUint16(pos + 8, prepared.length, true);
  view.setUint16(pos + 10, prepared.length, true);
  view.setUint32(pos + 12, centralTotal, true);
  view.setUint32(pos + 16, centralOffset, true);
  view.setUint16(pos + 20, 0, true);            // Comment length
  return out;
}

// --- Batch manifest & ZIP bundle builder ------------------------------------

export function formatBatchFilename(label, date = new Date()) {
  const slug = String(label || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48) || "scan-batch";
  const stamp = (date instanceof Date && !Number.isNaN(date.getTime()) ? date : new Date()).toISOString().slice(0, 10);
  return `decklab-batch-${slug}-${stamp}.zip`;
}

function cloneCandidates(cands) {
  if (!Array.isArray(cands)) return [];
  return cands.slice(0, 8).map((c) => ({
    name: String(c?.name || "").trim(),
    set: String(c?.set || "").trim().toLowerCase(),
    set_name: String(c?.set_name || "").trim(),
    collector_number: String(c?.collector_number || "").trim(),
    scryfall_id: String(c?.scryfall_id || "").trim(),
    rarity: String(c?.rarity || "").trim().toLowerCase(),
    ...(Array.isArray(c?.finishes) ? { finishes: c.finishes.slice(0, 4) } : {}),
    ...(c?.lang ? { lang: String(c.lang).trim().toLowerCase() } : {}),
  }));
}

export function buildBatchManifest(entries, { label = "", createdAt = new Date().toISOString() } = {}) {
  const list = Array.isArray(entries) ? entries : [];
  let recognizedCount = 0;
  let failedCount = 0;
  let withCropsCount = 0;

  const items = list.map((raw, idx) => {
    const seq = idx + 1;
    const found = Boolean(raw?.found);
    if (found) recognizedCount++; else failedCount++;
    const cardCrop = raw?.cardCrop || null;
    const footerCrop = raw?.footerCrop || null;
    if (cardCrop || footerCrop) withCropsCount++;
    return {
      seq,
      id: String(raw?.id || `b-${seq}`),
      capturedAt: String(raw?.capturedAt || createdAt),
      source: String(raw?.source || ""),
      found,
      confidence: found ? String(raw?.confidence || "low") : "failed",
      name: String(raw?.name || "").trim(),
      set: String(raw?.set || "").trim().toLowerCase(),
      set_name: String(raw?.set_name || "").trim(),
      collector_number: String(raw?.collector_number || "").trim(),
      finish: String(raw?.finish || "nonfoil").trim().toLowerCase() || "nonfoil",
      finishes: Array.isArray(raw?.finishes) ? raw.finishes.slice(0, 4) : [],
      rarity: String(raw?.rarity || "").trim().toLowerCase(),
      scryfall_id: String(raw?.scryfall_id || "").trim(),
      lang: String(raw?.lang || "en").trim().toLowerCase() || "en",
      candidates: cloneCandidates(raw?.candidates),
      evidence: raw?.evidence && typeof raw.evidence === "object" ? { ...raw.evidence } : null,
      reason: String(raw?.reason || ""),
      manual: Boolean(raw?.manual),
      userEdited: Boolean(raw?.userEdited),
      cardCrop,
      footerCrop,
    };
  });

  return {
    schemaVersion: BATCH_SCHEMA_VERSION,
    exportedAt: String(createdAt),
    batchLabel: String(label || "").trim(),
    summary: {
      totalCaptures: items.length,
      recognizedCount,
      failedCount,
      withCropsCount,
    },
    items,
  };
}

export function buildBatchZipBundle(entries, cropsById = new Map(), opts = {}) {
  const now = opts.date instanceof Date ? opts.date : new Date();
  const createdAt = opts.createdAt || now.toISOString();
  const label = String(opts.label || "").trim();
  const getCrop = (id) => (cropsById instanceof Map ? cropsById.get(id) : cropsById?.[id]) || null;

  const zipEntries = [];
  const enriched = (entries || []).map((raw, idx) => {
    const seq = idx + 1;
    const tag = String(seq).padStart(3, "0");
    const crop = getCrop(raw?.id);
    let cardCrop = null;
    let footerCrop = null;
    if (crop?.cardJpeg?.length) {
      cardCrop = `crops/${tag}-card.jpg`;
      zipEntries.push({ name: cardCrop, data: crop.cardJpeg });
    }
    if (crop?.footerJpeg?.length) {
      footerCrop = `crops/${tag}-footer.jpg`;
      zipEntries.push({ name: footerCrop, data: crop.footerJpeg });
    }
    return { ...raw, cardCrop, footerCrop };
  });

  const manifest = buildBatchManifest(enriched, { label, createdAt });
  const manifestJson = `${JSON.stringify(manifest, null, 2)}\n`;
  const allEntries = [{ name: "batch.json", data: manifestJson }, ...zipEntries];
  const bytes = buildZip(allEntries, now);
  return { filename: formatBatchFilename(label, now), bytes, manifest };
}

// --- IndexedDB batch store with in-memory fallback --------------------------

function openBatchDb() {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open(BATCH_DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(BATCH_STORE_NAME)) {
          db.createObjectStore(BATCH_STORE_NAME, { keyPath: "id" });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch (_) {
      resolve(null);
    }
  });
}

function idbTx(db, mode, fn) {
  if (!db) return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(BATCH_STORE_NAME, mode);
      const store = tx.objectStore(BATCH_STORE_NAME);
      const req = fn(store);
      tx.oncomplete = () => resolve(req?.result ?? true);
      tx.onerror = () => resolve(null);
      tx.onabort = () => resolve(null);
    } catch (_) {
      resolve(null);
    }
  });
}

export function createBatchStore() {
  let db = null;
  let initialized = false;
  let orderCounter = 0;
  const mem = new Map();
  const inFlight = new Set();

  const track = (promise) => {
    const p = Promise.resolve(promise).finally(() => inFlight.delete(p));
    inFlight.add(p);
    return p;
  };

  function sortedRecords() {
    return Array.from(mem.values()).sort((a, b) => (a.order || 0) - (b.order || 0));
  }

  return {
    async init() {
      if (initialized) return;
      initialized = true;
      db = await openBatchDb();
      if (!db) return;
      const rows = await idbTx(db, "readonly", (s) => s.getAll());
      if (Array.isArray(rows)) {
        for (const row of rows) {
          if (row && row.id) {
            mem.set(row.id, row);
            if ((row.order || 0) > orderCounter) orderCounter = row.order;
          }
        }
      }
    },

    add(record) {
      const id = String(record?.id || record?.entry?.id || `b-${Date.now().toString(36)}-${++orderCounter}`);
      const stored = {
        id,
        order: ++orderCounter,
        entry: { ...(record?.entry || {}), id },
        cardJpeg: record?.cardJpeg || null,
        footerJpeg: record?.footerJpeg || null,
      };
      mem.set(id, stored);
      return track(idbTx(db, "readwrite", (s) => s.put(stored)));
    },

    update(id, patch) {
      const cur = mem.get(id);
      if (!cur || !patch) return Promise.resolve(false);
      const next = { ...cur, entry: { ...cur.entry, ...patch, id } };
      mem.set(id, next);
      return track(idbTx(db, "readwrite", (s) => s.put(next)));
    },

    updateByFilter(predicate, patch) {
      const updates = [];
      for (const rec of mem.values()) {
        if (predicate(rec.entry)) {
          const next = { ...rec, entry: { ...rec.entry, ...patch, id: rec.id } };
          mem.set(rec.id, next);
          updates.push(next);
        }
      }
      if (!updates.length) return Promise.resolve(0);
      return track(idbTx(db, "readwrite", (s) => { for (const u of updates) s.put(u); })).then(() => updates.length);
    },

    remove(id) {
      if (!mem.delete(id)) return Promise.resolve(false);
      return track(idbTx(db, "readwrite", (s) => s.delete(id)));
    },

    removeLastMatching(predicate) {
      const list = sortedRecords();
      for (let i = list.length - 1; i >= 0; i--) {
        if (predicate(list[i].entry)) {
          const id = list[i].id;
          mem.delete(id);
          return track(idbTx(db, "readwrite", (s) => s.delete(id)));
        }
      }
      return Promise.resolve(false);
    },

    removeAllMatching(predicate) {
      const ids = [];
      for (const rec of mem.values()) if (predicate(rec.entry)) ids.push(rec.id);
      if (!ids.length) return Promise.resolve(0);
      for (const id of ids) mem.delete(id);
      return track(idbTx(db, "readwrite", (s) => { for (const id of ids) s.delete(id); })).then(() => ids.length);
    },

    list() {
      return sortedRecords();
    },

    clear() {
      mem.clear();
      orderCounter = 0;
      return track(idbTx(db, "readwrite", (s) => s.clear()));
    },

    track,

    async flush() {
      while (inFlight.size > 0) await Promise.all(Array.from(inFlight));
    },

    counts() {
      let recognized = 0, failed = 0, crops = 0;
      for (const rec of mem.values()) {
        if (rec.entry?.found) recognized++; else failed++;
        if (rec.cardJpeg?.length || rec.footerJpeg?.length) crops++;
      }
      return { total: mem.size, recognized, failed, crops };
    },
  };
}
