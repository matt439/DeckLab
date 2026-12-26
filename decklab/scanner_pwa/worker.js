/* Deck Lab Scanner — ES Module Web Worker ONNX Runtime Web inference engine.
 * Pure TypedArray image preprocessing (zero opencv.js), sequential 6-model loader
 * with Cache API + DecompressionStream("gzip"), constrained CTC decoder, calibrated
 * set/symbol classifiers, and foil star vs nonfoil dot geometry analyzer. */

import {
  clamp,
  computeHomography,
  invert3x3,
  applyHomography,
  sampleRgbaAt,
  warpPerspectiveRgba,
  resizeRgbaBilinear,
} from "./geometry.js";
import {
  CODE_LP_FLOOR,
  NUM_LP_FLOOR,
  SINGLE_TOT_FLOOR,
  SINGLE_MARGIN,
  LANGUAGES,
  batchCtcLogprob,
  greedyDecode,
  printedIdentity,
  footerIdentity,
  scoreLogprobs,
  locateCodeBox,
  locateSymbolBox,
  softmaxTemperature,
  bindCatalogue,
  classifySetScores,
  percentileSorted,
  rgbaToGray,
} from "./worker/ctc.js";
import {
  EARLY_NAMES,
  STAMPED_REPRINTS,
  mayReproduceFront,
  unmarkedPrintingKeys,
  isAbsenceFrameVisible,
  detectLegacyFooterPatch,
  inspectUnmarkedSymbolContext,
  detectUnmarkedSymbolPatch,
} from "./worker/absence.js";
import { analyzeSeparatorRow, dotMetrics, isCompactDot, medianOf } from "./worker/footer.js";
import {
  BLANK_ILLUSTRATION,
  foldName,
  decodeFinishes,
  getPrintingsForName,
  getPrintingsForIllus,
  rankCandidatePrintings,
} from "./worker/ranker.js";

export {
  computeHomography,
  invert3x3,
  applyHomography,
  warpPerspectiveRgba,
  resizeRgbaBilinear,
  BLANK_ILLUSTRATION,
  CODE_LP_FLOOR,
  NUM_LP_FLOOR,
  SINGLE_TOT_FLOOR,
  SINGLE_MARGIN,
  LANGUAGES,
  foldName,
  decodeFinishes,
  batchCtcLogprob,
  greedyDecode,
  printedIdentity,
  footerIdentity,
  scoreLogprobs,
  softmaxTemperature,
  bindCatalogue,
  classifySetScores,
  EARLY_NAMES,
  STAMPED_REPRINTS,
  mayReproduceFront,
  unmarkedPrintingKeys,
  detectLegacyFooterPatch,
  detectUnmarkedSymbolPatch,
  dotMetrics,
  isCompactDot,
  analyzeSeparatorRow,
  rankCandidatePrintings,
};

export const SCENE_SIZE = 640, WINDOW_SIZE = 256, MIN_ORIENTATION = 0.5, MIN_CARD_EDGE = 60;
export const REVIEW_SCORE = 0.60, STRONG_SCORE = 0.75, STRONG_MARGIN = 0.08;

const CACHE_NAME = "decklab-scanner-pwa-v1";

const state = {
  ort: null, manifest: null, mode: "wasm-1t", effectiveMode: "wasm-1t",
  sessions: {}, metas: {}, alphabet: [], catalogue: null,
  arts: null, searchMask: null, printings: null, illusIndex: null, ready: false,
};

function disposeTensor(t) {
  try { if (t && typeof t.dispose === "function") t.dispose(); } catch (_) { /* noop */ }
}

// --- Card-frame sampling & quad validation -----------------------------------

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

// --- Caching, DecompressionStream("gzip"), and Sequential Model Loader -----

async function sha256Hex(bytes) {
  if (!globalThis.crypto?.subtle) return "";
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function fetchCachedBytes(url, sha256 = "") {
  const versioned = sha256 ? `${url}?v=${sha256.slice(0, 12)}` : url;
  const cache = typeof caches !== "undefined" ? await caches.open(CACHE_NAME).catch(() => null) : null;
  if (cache) {
    const hit = await cache.match(versioned);
    if (hit?.ok) {
      const bytes = new Uint8Array(await hit.arrayBuffer());
      if (!sha256 || !globalThis.crypto?.subtle || (await sha256Hex(bytes)) === sha256.toLowerCase()) {
        return { bytes, fromCache: true };
      }
      await cache.delete(versioned).catch(() => {});
    }
  }
  const resp = await fetch(versioned, { cache: "no-cache" });
  if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ${url}`);
  const buf = await resp.arrayBuffer();
  const bytes = new Uint8Array(buf);
  if (sha256 && globalThis.crypto?.subtle) {
    const actual = await sha256Hex(bytes);
    if (actual !== sha256.toLowerCase()) {
      throw new Error(`Checksum mismatch loading ${url} (possible captive portal or corrupted download).`);
    }
  }
  if (cache) {
    try {
      await cache.put(versioned, new Response(buf, {
        status: 200,
        headers: { "Content-Type": resp.headers.get("Content-Type") || "application/octet-stream" },
      }));
    } catch (_) { /* private mode */ }
  }
  return { bytes, fromCache: false };
}

async function pruneStaleCacheEntries(manifest) {
  if (typeof caches === "undefined") return;
  const cache = await caches.open(CACHE_NAME).catch(() => null);
  if (!cache || typeof cache.keys !== "function") return;
  const baseHref = typeof self !== "undefined" && self.location ? self.location.href : "http://localhost/";
  const keep = new Set([new URL("./assets/manifest.json", baseHref).href]);
  const add = (path, sha) => {
    if (!path) return;
    const rel = sha ? `./${path}?v=${sha.slice(0, 12)}` : `./${path}`;
    keep.add(new URL(rel, baseHref).href);
  };
  for (const entry of Object.values(manifest?.data || {})) add(entry?.path, entry?.sha256);
  for (const entry of Object.values(manifest?.models || {})) {
    add(entry?.path, entry?.sha256);
    add(entry?.meta_path, entry?.meta_sha256);
  }
  try {
    const keys = await cache.keys();
    await Promise.all(
      keys.filter((req) => !keep.has(new URL(req.url, baseHref).href)).map((req) => cache.delete(req)),
    );
  } catch (_) { /* noop */ }
}

async function decodeMaybeGzipJson(bytes) {
  if (bytes.length < 2 || bytes[0] !== 0x1f || bytes[1] !== 0x8b) return JSON.parse(new TextDecoder("utf-8").decode(bytes));
  if (typeof DecompressionStream !== "function") throw new Error("Browser lacks DecompressionStream('gzip').");
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return JSON.parse(await new Response(stream).text());
}

async function fetchManifestOfflineSafe() {
  const url = "./assets/manifest.json";
  const cache = typeof caches !== "undefined" ? await caches.open(CACHE_NAME).catch(() => null) : null;
  try {
    const resp = await fetch(url, { cache: "no-cache" });
    if (resp.ok) {
      const text = await resp.text();
      const parsed = JSON.parse(text);
      if (!parsed || parsed.schema !== 1) throw new Error("Invalid manifest schema.");
      return { manifest: parsed, rawText: text, fromNetwork: true };
    }
  } catch (_) { /* offline or captive portal: fall through to valid cached manifest */ }
  if (cache) {
    const hit = await cache.match(url);
    if (hit?.ok) {
      const text = await hit.text();
      const parsed = JSON.parse(text);
      if (parsed && parsed.schema === 1) return { manifest: parsed, rawText: text, fromNetwork: false };
    }
  }
  throw new Error("Could not load assets/manifest.json. Connect once while online to cache the scanner.");
}

async function commitManifestCache(rawText) {
  if (!rawText || typeof caches === "undefined") return;
  const cache = await caches.open(CACHE_NAME).catch(() => null);
  if (!cache) return;
  try {
    await cache.put("./assets/manifest.json", new Response(rawText, { status: 200, headers: { "Content-Type": "application/json" } }));
  } catch (_) { /* private mode */ }
}

async function loadOrtRuntime(manifest) {
  const cfg = manifest.ort || {};
  const rawUrl = cfg.wasm_esm_url;
  const baseHref = typeof self !== "undefined" && self.location ? self.location.href : "";
  const url = baseHref && rawUrl ? new URL(rawUrl, baseHref).href : rawUrl;
  const ort = await import(url);
  const api = ort.default?.InferenceSession ? ort.default : ort;
  if (cfg.wasm_base) {
    api.env.wasm.wasmPaths = baseHref ? new URL(cfg.wasm_base, baseHref).href : cfg.wasm_base;
  }
  api.env.wasm.simd = true;
  api.env.wasm.proxy = false;
  api.env.wasm.numThreads = 1;
  state.effectiveMode = "wasm-1t";
  return api;
}

async function createWasmSession(ort, bytes) {
  return await ort.InferenceSession.create(bytes, {
    graphOptimizationLevel: "all",
    executionMode: "sequential",
    enableMemPattern: true,
    enableCpuMemArena: true,
    executionProviders: ["wasm"],
  });
}

async function initEngine(post) {
  state.ready = false; state.mode = "wasm-1t";
  for (const s of Object.values(state.sessions)) try { await s.release?.(); } catch (_) { /* noop */ }
  state.sessions = {};
  const tStart = performance.now();
  const manifestRes = await fetchManifestOfflineSafe();
  const manifest = manifestRes.manifest; state.manifest = manifest;
  let cachedCount = 0, fetchedCount = 0, step = 0;
  const report = (label) => post({ type: "progress", step: ++step, total: 10, label });
  const cacheSummary = () => (cachedCount && !fetchedCount ? "warm" : (cachedCount ? "partial" : "cold"));
  const loadAsset = async (entry, label, parseJson = true) => {
    const { bytes, fromCache } = await fetchCachedBytes(`./${entry.path}`, entry.sha256);
    fromCache ? cachedCount++ : fetchedCount++;
    const data = parseJson ? await decodeMaybeGzipJson(bytes) : bytes;
    if (label) report(label);
    return { data, fromCache, bytes };
  };

  if (manifest.data?.printings) {
    state.printings = (await loadAsset(manifest.data.printings, "Loading card database")).data;
    state.illusIndex = new Map(state.printings.illustrations.map((id, i) => [id, i]));
  }
  if (manifest.models_skipped || !manifest.models?.detector) {
    if (manifestRes.fromNetwork) await commitManifestCache(manifestRes.rawText);
    post({
      type: "ready", ready: false, modelsSkipped: true, effectiveMode: "wasm-1t",
      totalLoadMs: Math.round(performance.now() - tStart), cacheSummary: cacheSummary(),
      note: "This build ran with --skip-models. Rebuild without --skip-models to bundle the 6 ONNX models.",
    });
    return;
  }
  state.ort = await loadOrtRuntime(manifest);
  report("Initializing scanner engine");
  if (manifest.data.arts) {
    state.arts = (await loadAsset(manifest.data.arts, "Loading artwork gallery")).data.rows;
    state.searchMask = new Float32Array(state.arts.length).fill(1);
  }
  if (manifest.data.ppocr_dict) state.alphabet = (await loadAsset(manifest.data.ppocr_dict, "")).data.alphabet || [];
  if (manifest.data.catalogue) state.catalogue = (await loadAsset(manifest.data.catalogue, "")).data;
  report("Loading set & text data");
  // Strictly sequential 6-model load to minimize peak WASM RAM on iOS Safari.
  const modelLabels = {
    detector: "Loading card detector",
    embed: "Loading artwork matcher",
    search: "Loading artwork index",
    ppocr: "Loading collector reader",
    code: "Loading set code reader",
    symbol: "Loading set symbol reader",
  };
  for (const key of ["detector", "embed", "search", "ppocr", "code", "symbol"]) {
    const entry = manifest.models[key]; if (!entry) continue;
    const { bytes, fromCache } = await fetchCachedBytes(`./${entry.path}`, entry.sha256);
    fromCache ? cachedCount++ : fetchedCount++;
    state.sessions[key] = await createWasmSession(state.ort, bytes);
    if (entry.meta_path) {
      const mRes = await fetchCachedBytes(`./${entry.meta_path}`, entry.meta_sha256);
      state.metas[key] = bindCatalogue(await decodeMaybeGzipJson(mRes.bytes), state.catalogue, key);
    }
    report(modelLabels[key] || `Loading ${key}`);
  }
  if (manifestRes.fromNetwork) await commitManifestCache(manifestRes.rawText);
  await pruneStaleCacheEntries(manifest);
  state.ready = true;
  post({
    type: "ready", ready: true, modelsSkipped: false, effectiveMode: "wasm-1t",
    totalLoadMs: Math.round(performance.now() - tStart), cacheSummary: cacheSummary(),
  });
}

// --- Full 6-model inference pipeline on one RGBA frame ---------------------

async function runDetectorPass(sceneRgba, sceneW, sceneH, cx, cy, side, deps = state) {
  const win = sampleDetectorWindow(sceneRgba, sceneW, sceneH, cx, cy, side);
  const tWin = new deps.ort.Tensor("uint8", win, [WINDOW_SIZE, WINDOW_SIZE, 4]);
  let out = null;
  try {
    out = await deps.sessions.detector.run({ window: tWin });
    const [n0, n1, n2, n3] = deps.sessions.detector.outputNames;
    const q = out[n0].data, up = out[n1].data, mid = out[n2].data, edge = Number(out[n3].data[0]);
    const sc = side / WINDOW_SIZE, ox = cx - side / 2, oy = cy - side / 2;
    const quad = [[q[0] * sc + ox, q[1] * sc + oy], [q[2] * sc + ox, q[3] * sc + oy], [q[4] * sc + ox, q[5] * sc + oy], [q[6] * sc + ox, q[7] * sc + oy]];
    return { quad, orientation: Math.hypot(up[0], up[1]) / 4, midpoint: [mid[0] * sc + ox, mid[1] * sc + oy], shortEdge: edge * sc };
  } finally {
    disposeTensor(tWin);
    if (out) for (const t of Object.values(out)) disposeTensor(t);
  }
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

async function runPpocrLine(rgba, w, h, deps = state) {
  const { variants, resizedW } = runBilinearBgr(rgba, w, h);
  const paddedW = Math.max(320, resizedW), plane = 48 * paddedW;
  const sess = deps.sessions.ppocr, outName = sess.outputNames[0], lps = [];
  for (const v of variants) {
    const tensor = new Float32Array(3 * plane);
    for (let y = 0; y < 48; y++) for (let x = 0; x < resizedW; x++) {
      const s = (y * resizedW + x) * 3, d = y * paddedW + x;
      tensor[d] = v[s] / 127.5 - 1; tensor[plane + d] = v[s + 1] / 127.5 - 1; tensor[2 * plane + d] = v[s + 2] / 127.5 - 1;
    }
    const tIn = new deps.ort.Tensor("float32", tensor, [1, 3, 48, paddedW]);
    let res = null;
    try {
      res = await sess.run({ x: tIn });
      const probs = res[outName], [, steps, vocab] = probs.dims, logData = new Float64Array(steps * vocab);
      for (let i = 0; i < logData.length; i++) { const p = probs.data[i]; logData[i] = Math.log(p < 1e-12 ? 1e-12 : (p > 1 ? 1 : p)); }
      lps.push({ data: logData, steps, vocab });
    } finally {
      disposeTensor(tIn);
      if (res) for (const t of Object.values(res)) disposeTensor(t);
    }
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
  const inBounds = (quad) => quad.every(([x, y]) => x >= 0 && x <= srcW - 1 && y >= 0 && y <= srcH - 1);
  const numQuad = proj(PL, top - 10 + PT, PR, top + 11 + PT);
  const codeQuad = proj(PL, top + 10 + PT, 149, top + 31 + PT);
  if (!inBounds(numQuad) || !inBounds(codeQuad)) return null;
  return {
    cardToSrc,
    number: { ...crop(top - 10, top + 11, PR - PL), sourceQuad: numQuad },
    code: { ...crop(top + 10, top + 31, 149 - PL), sourceQuad: codeQuad },
  };
}

function isWashedOut(rgba, w, h, x0, y0, x1, y1) {
  const bw = x1 - x0, bh = y1 - y0;
  const dy = Math.max(1, Math.floor(bh / 12)), dx = Math.max(1, Math.floor(bw / 12));
  const iy0 = clamp(y0 + dy, 0, h), iy1 = clamp(y1 - dy, 0, h);
  const ix0 = clamp(x0 + dx, 0, w), ix1 = clamp(x1 - dx, 0, w);
  let total = 0, blown = 0;
  for (let y = iy0; y < iy1; y++) {
    for (let x = ix0; x < ix1; x++) {
      const p = (y * w + x) * 4;
      total++;
      if (rgba[p] >= 245 && rgba[p + 1] >= 245 && rgba[p + 2] >= 245) blown++;
    }
  }
  return total > 0 && blown / total >= 0.98;
}

function polyArea(pts) {
  let sum = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x0, y0] = pts[i], [x1, y1] = pts[(i + 1) % pts.length];
    sum += x0 * y1 - x1 * y0;
  }
  return Math.abs(sum) / 2;
}

async function runSetTensor(sess, meta, rgba, outW, outH, deps) {
  const plane = outW * outH, tensor = new Float32Array(3 * plane);
  for (let i = 0, p = 0; i < plane; i++, p += 4) {
    tensor[i] = rgba[p] / 255; tensor[plane + i] = rgba[p + 1] / 255; tensor[2 * plane + i] = rgba[p + 2] / 255;
  }
  const tIn = new deps.ort.Tensor("float32", tensor, [1, 3, outH, outW]);
  let res = null;
  try {
    res = await sess.run({ image: tIn });
    const logits = res.logits || res[sess.outputNames[0]];
    return softmaxTemperature(logits.data, meta.labels, meta.temperature);
  } finally {
    disposeTensor(tIn);
    if (res) for (const t of Object.values(res)) disposeTensor(t);
  }
}

async function runSetClassifiers(rgba, srcW, srcH, corners, deps = state) {
  const cardToSrc = cardHomography(corners, srcW, srcH, 1000, 1395);
  if (!cardToSrc) return { votes: {}, states: {}, observed: {} };
  const scores = {}, absenceCapable = new Set();
  const supportsAbsence = Object.values(deps.metas || {}).some((m) => Array.isArray(m?.labels) && m.labels.includes("_absent"));
  const canCheckAbsence = supportsAbsence && isAbsenceFrameVisible(srcW, srcH, corners, rgba);

  const codeSess = deps.sessions.code, codeMeta = deps.metas.code;
  if (codeSess && codeMeta) {
    const [rl, rt, rr, rb] = [15, 1265, 240, 1370], rw = rr - rl, rh = rb - rt;
    const win = sampleCardRect(rgba, srcW, srcH, cardToSrc, [rl, rt, rr, rb], rw, rh);
    const box = win && locateCodeBox(win.rgba, rw, rh);
    let ran = false;
    if (box) {
      const [bx, by, br, bb] = box, bw = br - bx, bh = bb - by, cx = rl + (bx + br) / 2;
      const p0 = applyHomography(cardToSrc, cx, rt + by), p1 = applyHomography(cardToSrc, cx, rt + bb);
      if (Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) >= 6.5) {
        const sc = Math.min(110 / bw, 30 / bh), sw = clamp(Math.round((bw + 2) * sc), 1, 128), sh = clamp(Math.round((bh + 2) * sc), 1, 48);
        const markSample = sampleCardRect(rgba, srcW, srcH, cardToSrc, [rl + bx - 1, rt + by - 1, rl + br + 1, rt + bb + 1], sw, sh);
        if (markSample) {
          const padded = padMarkPatch(markSample.rgba, sw, sh, 128, 48);
          scores.code = await runSetTensor(codeSess, codeMeta, padded, 128, 48, deps);
          ran = true;
        }
      }
    }
    if (!ran && canCheckAbsence) {
      const legacy = detectLegacyFooterPatch(rgba, srcW, srcH, cardToSrc);
      if (legacy) {
        scores.code = await runSetTensor(codeSess, codeMeta, legacy, 128, 48, deps);
        absenceCapable.add("code");
      }
    }
  }

  const symSess = deps.sessions.symbol, symMeta = deps.metas.symbol;
  if (symSess && symMeta) {
    let blankPatch = null, ranSym = false;
    for (const region of [[680, 705, 974, 930], [680, 1100, 974, 1325]]) {
      if (canCheckAbsence) {
        const ctx = inspectUnmarkedSymbolContext(rgba, srcW, srcH, cardToSrc, region);
        if (ctx.patch) { blankPatch = ctx.patch; continue; }
        if (blankPatch && !ctx.located) continue;
      }
      const [rl, rt, rr, rb] = region, rw = rr - rl, rh = rb - rt;
      const win = sampleCardRect(rgba, srcW, srcH, cardToSrc, region, rw, rh);
      const box = win && locateSymbolBox(win.rgba, rw, rh);
      if (!box) continue;
      const [bx, by, br, bb] = box, bw = br - bx, bh = bb - by;
      const native = [[rl + bx, rt + by], [rl + br, rt + by], [rl + br, rt + bb], [rl + bx, rt + bb]].map(([x, y]) => applyHomography(cardToSrc, x, y));
      if (polyArea(native) < 169 || isWashedOut(win.rgba, rw, rh, bx, by, br, bb)) continue;
      const sc = Math.min(88 / bw, 57 / bh), sw = clamp(Math.round((bw + 2) * sc), 1, 160), sh = clamp(Math.round((bh + 2) * sc), 1, 96);
      const markSample = sampleCardRect(rgba, srcW, srcH, cardToSrc, [rl + bx - 1, rt + by - 1, rl + br + 1, rt + bb + 1], sw, sh);
      if (!markSample) continue;
      const padded = padMarkPatch(markSample.rgba, sw, sh, 160, 96);
      scores.symbol = await runSetTensor(symSess, symMeta, padded, 160, 96, deps);
      ranSym = true;
      break;
    }
    if (!ranSym && blankPatch) {
      scores.symbol = await runSetTensor(symSess, symMeta, blankPatch, 160, 96, deps);
      absenceCapable.add("symbol");
    }
  }
  return classifySetScores(scores, deps.metas, absenceCapable);
}

function padMarkPatch(mark, sw, sh, outW, outH) {
  const bCh = [[], [], []];
  const pushPx = (x, y) => { const p = (y * sw + x) * 4; bCh[0].push(mark[p]); bCh[1].push(mark[p + 1]); bCh[2].push(mark[p + 2]); };
  for (let x = 0; x < sw; x++) { pushPx(x, 0); pushPx(x, sh - 1); }
  for (let y = 0; y < sh; y++) { pushPx(0, y); pushPx(sw - 1, y); }
  const out = new Uint8Array(outW * outH * 4), bg = [medianOf(bCh[0]), medianOf(bCh[1]), medianOf(bCh[2])];
  for (let p = 0; p < out.length; p += 4) { out[p] = bg[0]; out[p + 1] = bg[1]; out[p + 2] = bg[2]; out[p + 3] = 255; }
  const ox = (outW - sw) >> 1, oy = (outH - sh) >> 1;
  for (let y = 0; y < sh; y++) out.set(mark.subarray(y * sw * 4, (y + 1) * sw * 4), ((oy + y) * outW + ox) * 4);
  return out;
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

const SET_LINE_RE = /^([A-Z0-9]{3,6}|[A-Z0-9]{2}(?=\s*[•·*★☆.,:+°»«-]))(?:\s*[•·*★☆.,:+°»«-]{1,3}\s*|\s+[eo]\s+|\s*)([A-Z]{2})\b/;
const SET_LINE_LANGS = new Set(["EN", "DE", "FR", "IT", "ES", "SP", "PT", "JP", "JA", "KO", "KR", "RU", "CS", "CT"]);

export function parseGreedyFields(codeText, numText) {
  const rawCode = String(codeText || "").trim().toUpperCase();
  const splitCode = rawCode.match(/^([A-Z0-9])\s+([A-Z0-9]{2})(?=\s*(?:[•·*★☆.,:+°»«-]|$|\b(?:EN|DE|FR|IT|ES|SP|PT|JP|JA|KO|KR|RU|CS|CT)\b))/);
  let code = "";
  if (splitCode) {
    code = (splitCode[1] + splitCode[2]).toLowerCase();
  } else {
    const cm = rawCode.match(/^([A-Z0-9]{2,6})(?:[^A-Z0-9]|$)/);
    code = cm ? cm[1].toLowerCase() : "";
    if (code.length >= 5 && SET_LINE_LANGS.has(code.slice(-2).toUpperCase())) code = code.slice(0, -2);
    if (code.length > 5) code = code.slice(0, 5);
  }
  const rawNum = String(numText || "").trim().toUpperCase();
  const sl = rawNum.match(SET_LINE_RE);
  if (sl && SET_LINE_LANGS.has(sl[2])) return { code, number: "" };
  const nm = rawNum.match(/^(?:[CURMSLTP]\s*)?([0-9]{1,4})(?=[\s/.,]|[CURMSLTP]$|$)/);
  return { code, number: nm ? (nm[1].replace(/^0+/, "") || "0") : "" };
}

export async function scanFrame(rgba, width, height, deps = state) {
  if (!deps.ready) throw new Error("Scanner models are not loaded yet.");
  const timings = {}, tAll = performance.now();
  // Stage 1: Resize scene <= 640px & 2-pass detector.onnx.
  const t0 = performance.now(), sc = SCENE_SIZE / Math.max(width, height);
  const sceneW = Math.max(1, Math.round(width * sc)), sceneH = Math.max(1, Math.round(height * sc));
  const scene = resizeRgbaBilinear(rgba, width, height, sceneW, sceneH);
  const pass1 = await runDetectorPass(scene, sceneW, sceneH, sceneW / 2, sceneH / 2, SCENE_SIZE, deps);
  let det = null;
  if (Number.isFinite(pass1.shortEdge) && pass1.shortEdge > 0 && Number.isFinite(pass1.midpoint[0])) {
    const pass2 = await runDetectorPass(scene, sceneW, sceneH, pass1.midpoint[0], pass1.midpoint[1], Math.max(64, (pass1.shortEdge * (88 / 63)) / 0.6), deps);
    if (isUsableQuad(pass2.quad, pass2.orientation, sceneW, sceneH)) det = pass2;
  }
  timings.detect_ms = Math.round(performance.now() - t0);
  if (!det) return { found: false, reason: "No card detected in frame.", timings: { ...timings, total_ms: Math.round(performance.now() - tAll) } };

  // Stage 2: embed.onnx + search.onnx -> top artwork candidates.
  const t1 = performance.now();
  const tScene = new deps.ort.Tensor("uint8", scene, [sceneH, sceneW, 4]);
  const tQuad = new deps.ort.Tensor("float32", new Float32Array(det.quad.flat()), [4, 2]);
  let embOut = null, searchOut = null, tMask = null, topIdxs = [], topScores = [];
  try {
    embOut = await deps.sessions.embed.run({ scene: tScene, quad: tQuad });
    const embTensor = embOut[deps.sessions.embed.outputNames[0]];
    tMask = new deps.ort.Tensor("float32", deps.searchMask, [deps.searchMask.length]);
    searchOut = await deps.sessions.search.run({ embeddings: embTensor, mask: tMask });
    const [idxKey, scKey] = deps.sessions.search.outputNames;
    topIdxs = Array.from(searchOut[idxKey].data, Number);
    topScores = Array.from(searchOut[scKey].data, Number);
  } finally {
    disposeTensor(tScene); disposeTensor(tQuad); disposeTensor(tMask);
    if (embOut) for (const t of Object.values(embOut)) disposeTensor(t);
    if (searchOut) for (const t of Object.values(searchOut)) disposeTensor(t);
  }
  const artStrong = topScores.length >= 2 && topScores[0] >= STRONG_SCORE && (topScores[0] - topScores[1]) >= STRONG_MARGIN;
  const cutoff = Math.max(REVIEW_SCORE, (topScores[0] || 0) - STRONG_MARGIN), artCandidates = [];
  if (topScores[0] >= REVIEW_SCORE && deps.arts[topIdxs[0]]?.[1] !== BLANK_ILLUSTRATION) {
    for (let i = 0; i < (artStrong ? 1 : Math.min(5, topIdxs.length)); i++) {
      const row = deps.arts[topIdxs[i]], score = topScores[i];
      if (row && score >= cutoff && row[1] !== BLANK_ILLUSTRATION) artCandidates.push({ name: row[0], illustration_id: row[1], set: row[2], collector_number: row[3], face: row[4], layout: row[5], score });
    }
  }
  const corners = det.quad.map(([x, y]) => [x / sceneW, y / sceneH]);
  timings.embed_search_ms = Math.round(performance.now() - t1);

  // Stage 3: PP-OCRv5 on collector rows (+ title strip fallback) & constrained CTC.
  const t2 = performance.now(), lines = locateCollectorLines(rgba, width, height, corners);
  let codeText = "", numText = "", titleText = "", titleMatchName = "", ctcResult = null;
  if (lines && deps.sessions.ppocr) {
    const codeLps = await runPpocrLine(lines.code.rgba, lines.code.w, lines.code.h, deps);
    const numLps = await runPpocrLine(lines.number.rgba, lines.number.w, lines.number.h, deps);
    const decodeBest = (lps) => {
      for (const lp of lps) {
        const txt = greedyDecode(lp.data, lp.steps, lp.vocab, deps.alphabet).trim();
        if (txt) return txt;
      }
      return "";
    };
    codeText = decodeBest(codeLps);
    numText = decodeBest(numLps);
    if (!artStrong && lines.cardToSrc) {
      const ts = sampleCardRect(rgba, width, height, lines.cardToSrc, [40, 36, 648, 128], 320, 48);
      if (ts) {
        const tLps = await runPpocrLine(ts.rgba, 320, 48, deps);
        for (const lp of tLps) {
          const cand = greedyDecode(lp.data, lp.steps, lp.vocab, deps.alphabet).trim();
          if (!titleText) titleText = cand;
          const titleKey = foldName(cand);
          const hits = deps.printings?.by_name && Object.hasOwn(deps.printings.by_name, titleKey) ? deps.printings.by_name[titleKey] : null;
          if (Array.isArray(hits) && hits.length) {
            titleText = cand;
            titleMatchName = deps.printings.names[deps.printings.rows[hits[0]][0]];
            break;
          }
        }
      }
    }
    const candidatePaper = [], seen = new Set();
    const pushPaper = (p) => { const k = `${p.set}:${p.collector_number}`; if (!seen.has(k)) { seen.add(k); candidatePaper.push(p); } };
    for (const c of artCandidates) {
      if (c.illustration_id) getPrintingsForIllus(deps.printings, deps.illusIndex, c.illustration_id).forEach(pushPaper);
      if (c.name) getPrintingsForName(deps.printings, c.name).forEach(pushPaper);
    }
    if (titleMatchName) getPrintingsForName(deps.printings, titleMatchName).forEach(pushPaper);
    if (candidatePaper.length) ctcResult = scoreLogprobs(codeLps, numLps, deps.alphabet, candidatePaper, deps.catalogue?.sets || null, { setSizes: deps.printings.set_sizes });
  }
  timings.ppocr_ms = Math.round(performance.now() - t2);

  // Stage 4-6: code/symbol CNNs, foil star/dot geometry, candidate ranker.
  const t3 = performance.now(), setClass = await runSetClassifiers(rgba, width, height, corners, deps);
  timings.set_sym_ms = Math.round(performance.now() - t3);
  const t4 = performance.now(), foilResult = measureFoilSeparator(rgba, width, height, corners, lines?.code.sourceQuad, codeText);
  timings.foil_dot_ms = Math.round(performance.now() - t4);
  const t5 = performance.now(), greedy = parseGreedyFields(codeText, numText);
  const ranked = rankCandidatePrintings({
    artCandidates, titleMatchName, ctcResult, greedyCode: greedy.code, greedyNumber: greedy.number,
    setVotes: setClass.votes, setObserved: setClass.observed, setStates: setClass.states, foilResult, printingsDb: deps.printings,
    illusIndex: deps.illusIndex, registry: deps.catalogue?.sets || null,
  });
  timings.rank_ms = Math.round(performance.now() - t5); timings.total_ms = Math.round(performance.now() - tAll);
  if (!ranked) return { found: false, corners, reason: "Card outline detected, but artwork and title matched no paper printing.", debug: { codeText, numText, titleText }, timings };
  return {
    found: true, corners, setStates: setClass.states, ...ranked,
    evidence: {
      artScore: artCandidates[0] ? Math.round(artCandidates[0].score * 1000) / 1000 : 0, artStrong, codeText, numText, titleText,
      ctcAccepted: Boolean(ctcResult?.accepted), ctcTop: ctcResult?.top1 || null,
      codeModel: setClass.observed.code || null, symbolModel: setClass.observed.symbol || null,
      codeState: setClass.states.code || "unreadable", symbolState: setClass.states.symbol || "unreadable",
      foilMark: foilResult.mark, foilFinish: foilResult.finish, foilStar5: foilResult.metrics ? Math.round(foilResult.metrics.star5 * 1000) / 1000 : null,
    },
    timings,
  };
}

// --- Web Worker message dispatch (guarded so Node.js tests can import cleanly) ---

const IS_WORKER = typeof self !== "undefined" && typeof self.postMessage === "function" && typeof window === "undefined";
if (IS_WORKER) {
  let opChain = Promise.resolve();
  const handleWorkerMessage = async (event) => {
    const msg = event.data || {}, id = msg.id;
    try {
      if (msg.type === "init") await initEngine((p) => self.postMessage({ ...p, id }));
      else if (msg.type === "scan") self.postMessage({ type: "scan-result", id, result: await scanFrame(new Uint8Array(msg.buffer), msg.width, msg.height) });
      else if (msg.type === "clear-cache") self.postMessage({ type: "cache-cleared", id, cleared: typeof caches !== "undefined" ? await caches.delete(CACHE_NAME) : false });
      else self.postMessage({ type: "error", id, message: `Unknown worker message type: ${msg.type}` });
    } catch (error) {
      self.postMessage({ type: "error", id, message: String(error?.message || error) });
    }
  };
  self.onmessage = (event) => {
    opChain = opChain.then(() => handleWorkerMessage(event), () => handleWorkerMessage(event));
  };
}
