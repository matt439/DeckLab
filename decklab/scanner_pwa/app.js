/* Deck Lab Scanner — Mobile-first iPhone Safari PWA UI, camera/photo capture,
 * spike benchmark telemetry, 10x Jetsam stress test, and lossless ManaBox CSV export. */

export const MANABOX_COLUMNS = [
  "Name",
  "Set code",
  "Set name",
  "Collector number",
  "Foil",
  "Rarity",
  "Quantity",
  "ManaBox ID",
  "Scryfall ID",
  "Purchase price",
  "Misprint",
  "Altered",
  "Condition",
  "Language",
  "Purchase price currency",
];

const FINISH_CYCLE = ["nonfoil", "foil", "etched"];
const FINISH_TO_MANABOX = { nonfoil: "normal", normal: "normal", foil: "foil", etched: "etched" };
const SESSION_STORAGE_KEY = "decklab-scanner-pwa-session-v1";
const THEME_STORAGE_KEY = "decklab-scanner-pwa-theme-v1";
const MAX_CAPTURE_SIDE = 2048;

export function normalizeFinish(value) {
  const key = String(value || "").trim().toLowerCase().replace(/[_-]+/g, " ");
  if (key === "foil" || key === "true" || key === "1" || key === "yes") return "foil";
  if (key === "etched" || key === "etched foil" || key === "foil etched") return "etched";
  return "nonfoil";
}

export function manaboxFinish(value) {
  return FINISH_TO_MANABOX[normalizeFinish(value)] || "normal";
}

export function escapeCsvCell(value) {
  const text = value === null || value === undefined ? "" : String(value);
  if (/[",\r\n]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

export function exportManaboxCsv(items) {
  const lines = [MANABOX_COLUMNS.map(escapeCsvCell).join(",")];
  for (const item of items || []) {
    const qty = Math.max(1, parseInt(item.quantity ?? item.qty ?? 1, 10) || 1);
    const row = [
      String(item.name || "").trim(),
      String(item.set_code || item.set || "").trim().toUpperCase(),
      String(item.set_name || "").trim(),
      String(item.collector_number || item.number || "").trim(),
      manaboxFinish(item.finish ?? item.foil ?? "nonfoil"),
      String(item.rarity || "").trim().toLowerCase(),
      String(qty),
      String(item.manabox_id || "").trim(),
      String(item.scryfall_id || item.id || "").trim(),
      String(item.purchase_price || "").trim(),
      item.misprint ? "true" : "false",
      item.altered ? "true" : "false",
      String(item.condition || "near_mint").trim() || "near_mint",
      String(item.language || item.lang || "en").trim().toLowerCase() || "en",
      String(item.purchase_price_currency || "").trim(),
    ];
    lines.push(row.map(escapeCsvCell).join(","));
  }
  return `${lines.join("\n")}\n`;
}

export const AUTO_CAPTURE_CONFIG = {
  MIN_DETAIL: 10,
  MAX_GLARE: 0.30,
  MAX_MOTION: 13.0,
  STEADY_TICKS_NEEDED: 2,
  UNLATCH_DIFF: 13.0,
  MISS_COOLDOWN_MS: 900,
};

function guideRoi(width, height) {
  const x0 = Math.max(1, Math.floor(width * 0.16));
  const x1 = Math.min(width - 1, Math.ceil(width * 0.84));
  const y0 = Math.max(1, Math.floor(height * 0.10));
  const y1 = Math.min(height - 1, Math.ceil(height * 0.90));
  return { x0, x1, y0, y1 };
}

export function computeFrameSharpness(rgba, width, height) {
  if (!rgba || width < 8 || height < 8) return { detail: 0, glare: 0, lumaMean: 0 };
  const gray = new Uint8Array(width * height);
  for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
    gray[i] = (77 * rgba[p] + 150 * rgba[p + 1] + 29 * rgba[p + 2]) >> 8;
  }
  let energy = 0;
  let glare = 0;
  let lumaSum = 0;
  let count = 0;
  const { x0, x1, y0, y1 } = guideRoi(width, height);
  for (let y = y0; y < y1; y++) {
    const row = y * width;
    for (let x = x0; x < x1; x++) {
      const i = row + x;
      const v = gray[i];
      lumaSum += v;
      if (v >= 246) glare++;
      const lap = Math.abs(gray[i - 1] + gray[i + 1] + gray[i - width] + gray[i + width] - 4 * v);
      const edge = lap / (1 + lap / 192);
      energy += edge * edge;
      count++;
    }
  }
  return {
    detail: count ? Math.sqrt(energy / count) : 0,
    glare: count ? glare / count : 0,
    lumaMean: count ? lumaSum / count : 0,
  };
}

export function extractGuideThumb(rgba, width, height) {
  const { x0, x1, y0, y1 } = guideRoi(width, height);
  const w = Math.max(1, x1 - x0);
  const h = Math.max(1, y1 - y0);
  const out = new Uint8Array(w * h);
  let k = 0;
  for (let y = y0; y < y1; y++) {
    const row = y * width;
    for (let x = x0; x < x1; x++) {
      const p = (row + x) * 4;
      out[k++] = (77 * rgba[p] + 150 * rgba[p + 1] + 29 * rgba[p + 2]) >> 8;
    }
  }
  return out;
}

export function thumbDiff(a, b) {
  if (!a || !b || a.length !== b.length) return 255;
  let sum = 0;
  for (let i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
  return sum / a.length;
}

export function quadCenter(corners) {
  if (!corners || corners.length !== 4) return null;
  let sx = 0, sy = 0;
  for (const [x, y] of corners) { sx += x; sy += y; }
  return [sx / 4, sy / 4];
}

export function quadShift(corners, prevCenter) {
  const c = quadCenter(corners);
  if (!c || !prevCenter) return 0;
  return Math.hypot(c[0] - prevCenter[0], c[1] - prevCenter[1]);
}

export function createAutoState() {
  return {
    latched: false,
    capturedThumb: null,
    lastCardName: "",
    prevThumb: null,
    lastQuadCenter: null,
    steadyTicks: 0,
    steadyDetects: 0,
    cooldownUntil: 0,
  };
}

export function stepDetectorAuto(state, det, roiThumb, nowMs = Date.now()) {
  const next = { ...state };
  if (next.latched) {
    if (!det || !det.found) {
      next.latched = false;
      next.capturedThumb = null;
      next.lastQuadCenter = null;
      next.steadyDetects = 0;
      return { action: "none", hint: "Auto: Show next card", state: next };
    }
    if (roiThumb && next.capturedThumb && thumbDiff(roiThumb, next.capturedThumb) > 11.0) {
      next.latched = false;
      next.capturedThumb = null;
      next.lastQuadCenter = quadCenter(det.corners);
      next.steadyDetects = 1;
      return { action: "none", hint: "Auto: New card detected…", state: next };
    }
    const label = next.lastCardName ? `✓ ${next.lastCardName} — lift or swap card` : "✓ Scanned — lift or swap card";
    return { action: "none", hint: label, state: next };
  }

  if (nowMs < next.cooldownUntil) {
    next.steadyDetects = 0;
    return { action: "none", hint: "Auto: Adjusting…", state: next };
  }
  if (!det || !det.found) {
    next.steadyDetects = 0;
    next.lastQuadCenter = null;
    return { action: "none", hint: "Auto: Point at a Magic card", state: next };
  }

  const center = quadCenter(det.corners);
  const shift = next.lastQuadCenter && center ? Math.hypot(center[0] - next.lastQuadCenter[0], center[1] - next.lastQuadCenter[1]) : 0;
  next.steadyDetects = (next.lastQuadCenter && shift < 0.08) ? next.steadyDetects + 1 : 1;
  next.lastQuadCenter = center;
  if (next.steadyDetects >= 2) {
    next.steadyDetects = 0;
    return { action: "snap", hint: "Auto: Scanning…", state: next };
  }
  return { action: "none", hint: "Auto: Card locked — hold…", state: next };
}

export function stepAutoCapture(state, metrics, thumb, nowMs = Date.now()) {
  const next = { ...state };
  if (next.latched) {
    if (thumbDiff(thumb, next.capturedThumb) > AUTO_CAPTURE_CONFIG.UNLATCH_DIFF) {
      next.latched = false;
      next.capturedThumb = null;
      next.steadyTicks = 0;
      next.prevThumb = thumb;
      return { action: "none", hint: "Auto: Show next card", state: next };
    }
    next.prevThumb = thumb;
    const label = next.lastCardName ? `✓ ${next.lastCardName} — swap card for next` : "✓ Scanned — swap card for next";
    return { action: "none", hint: label, state: next };
  }

  const motion = thumbDiff(thumb, next.prevThumb);
  next.prevThumb = thumb;

  if (nowMs < next.cooldownUntil) {
    next.steadyTicks = 0;
    return { action: "none", hint: "Auto: Center full card in frame", state: next };
  }
  if (metrics.glare >= AUTO_CAPTURE_CONFIG.MAX_GLARE) {
    next.steadyTicks = 0;
    return { action: "none", hint: "Auto: Tilt slightly — glare on card", state: next };
  }
  if (metrics.detail < AUTO_CAPTURE_CONFIG.MIN_DETAIL) {
    next.steadyTicks = 0;
    return { action: "none", hint: "Auto: Hold closer / let camera focus", state: next };
  }
  if (motion >= AUTO_CAPTURE_CONFIG.MAX_MOTION) {
    next.steadyTicks = 0;
    return { action: "none", hint: "Auto: Hold steady…", state: next };
  }

  next.steadyTicks += 1;
  if (next.steadyTicks >= AUTO_CAPTURE_CONFIG.STEADY_TICKS_NEEDED) {
    next.steadyTicks = 0;
    return { action: "snap", hint: "Auto: Scanning…", state: next };
  }
  return { action: "none", hint: "Auto: Holding steady…", state: next };
}

export function mergeScanIntoSession(session, scanItem) {
  const keyOf = (x) => `${x.set}:${x.collector_number}:${normalizeFinish(x.finish)}:${x.lang || "en"}`;
  const targetKey = keyOf(scanItem);
  const next = session.map((row) => ({ ...row }));
  const existingIdx = next.findIndex((row) => keyOf(row) === targetKey);
  if (existingIdx >= 0) {
    next[existingIdx].quantity = (next[existingIdx].quantity || 1) + 1;
    next[existingIdx].candidates = scanItem.candidates || next[existingIdx].candidates;
    return { session: next, activeId: next[existingIdx].uid };
  }
  const uid = `s-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  next.unshift({
    uid,
    name: scanItem.name,
    set: scanItem.set,
    set_name: scanItem.set_name,
    collector_number: scanItem.collector_number,
    finish: normalizeFinish(scanItem.finish),
    finishes: scanItem.finishes || ["nonfoil"],
    rarity: scanItem.rarity || "",
    scryfall_id: scanItem.scryfall_id || "",
    lang: scanItem.lang || "en",
    quantity: 1,
    candidates: scanItem.candidates || [],
  });
  return { session: next, activeId: uid };
}

// --- Browser UI controller (guarded for Node.js module tests) --------------

if (typeof document !== "undefined") {
  const $ = (id) => document.getElementById(id);
  const ui = {
    enginePill: $("engine-pill"),
    themeToggle: $("theme-toggle"),
    cacheBadge: $("cache-badge"),
    isolationBadge: $("isolation-badge"),
    runtimeMode: $("runtime-mode"),
    reloadBtn: $("reload-engine-btn"),
    clearCacheBtn: $("clear-cache-btn"),
    loadProgressBar: $("load-progress-bar"),
    loadStatusText: $("load-status-text"),
    modelTimings: $("model-timings"),
    tDetect: $("t-detect"),
    tEmbedSearch: $("t-embed-search"),
    tPpocr: $("t-ppocr"),
    tSetSym: $("t-set-sym"),
    tFoilDot: $("t-foil-dot"),
    tTotal: $("t-total"),
    stressBtn: $("stress-btn"),
    stressStatus: $("stress-status"),
    focusBar: $("focus-bar"),
    focusLabel: $("focus-label"),
    stage: $("camera-stage"),
    video: $("camera-video"),
    previewPhoto: $("preview-photo"),
    overlayCanvas: $("overlay-canvas"),
    cardGuide: $("card-guide"),
    guideHint: $("guide-hint"),
    placeholder: $("camera-placeholder"),
    cameraToggleBtn: $("camera-toggle-btn"),
    snapBtn: $("snap-btn"),
    autoCaptureToggle: $("auto-capture-toggle"),
    cameraFileInput: $("camera-file-input"),
    libraryFileInput: $("library-file-input"),
    captureNote: $("capture-note"),
    resultConfidence: $("result-confidence"),
    resultEmpty: $("result-empty"),
    resultBody: $("result-body"),
    resultName: $("result-name"),
    resultPrinting: $("result-printing"),
    resultFinishBtn: $("result-finish-btn"),
    resultEvidence: $("result-evidence"),
    resultCandidates: $("result-candidates"),
    sessionSummary: $("session-summary"),
    exportCsvBtn: $("export-csv-btn"),
    copyCsvBtn: $("copy-csv-btn"),
    clearSessionBtn: $("clear-session-btn"),
    sessionEmpty: $("session-empty"),
    sessionList: $("session-list"),
    toast: $("toast"),
  };

  const appState = {
    worker: null,
    reqSeq: 1,
    pending: new Map(),
    engineReady: false,
    busy: false,
    stressRunning: false,
    stream: null,
    meterTimer: null,
    meterCanvas: document.createElement("canvas"),
    detectCanvas: document.createElement("canvas"),
    captureCanvas: document.createElement("canvas"),
    autoLoopRunning: false,
    lastFrame: null, // { rgba: Uint8Array, width, height, source }
    lastScan: null,
    activeSessionUid: null,
    scanTimingsHistory: [],
    session: [],
    // Auto-capture settle/latch state
    meterBusy: false,
    autoState: createAutoState(),
    flashTimer: null,
  };

  function setGuideHint(text) {
    if (ui.guideHint) ui.guideHint.textContent = text;
  }

  function resetAutoCapture() {
    appState.autoState = createAutoState();
    setGuideHint(ui.autoCaptureToggle.checked ? "Auto: Show card in frame" : "Align full card inside frame");
  }

  function flashGuideGood() {
    if (!ui.cardGuide) return;
    ui.cardGuide.classList.add("flash-good");
    clearTimeout(appState.flashTimer);
    appState.flashTimer = setTimeout(() => ui.cardGuide.classList.remove("flash-good"), 480);
  }

  let toastTimer = null;
  function showToast(msg) {
    ui.toast.textContent = msg;
    ui.toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { ui.toast.hidden = true; }, 2600);
  }

  function applyTheme(theme) {
    if (theme === "dark" || theme === "light") {
      document.documentElement.dataset.theme = theme;
      try { localStorage.setItem(THEME_STORAGE_KEY, theme); } catch (_) { /* ignore */ }
    }
  }

  function initTheme() {
    try {
      const saved = localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "dark" || saved === "light") document.documentElement.dataset.theme = saved;
    } catch (_) { /* ignore */ }
    ui.themeToggle.addEventListener("click", () => {
      const cur = document.documentElement.dataset.theme;
      const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      const isDark = cur === "dark" || (!cur && prefersDark);
      applyTheme(isDark ? "light" : "dark");
    });
  }

  function loadSession() {
    try {
      const raw = localStorage.getItem(SESSION_STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      if (Array.isArray(parsed)) appState.session = parsed;
    } catch (_) { appState.session = []; }
  }

  function saveSession() {
    try { localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(appState.session)); } catch (_) { /* ignore */ }
  }

  function setEnginePill(text, cls) {
    ui.enginePill.textContent = text;
    ui.enginePill.className = `pill ${cls}`;
  }

  function updateActionButtons() {
    ui.snapBtn.disabled = !appState.engineReady || !appState.stream || appState.busy || appState.stressRunning;
    ui.stressBtn.disabled = !appState.engineReady || !appState.lastFrame || appState.busy || appState.stressRunning;
    const hasRows = appState.session.length > 0;
    ui.exportCsvBtn.disabled = !hasRows;
    ui.copyCsvBtn.disabled = !hasRows;
    ui.clearSessionBtn.disabled = !hasRows;
  }

  function workerCall(payload, transfer = []) {
    const id = appState.reqSeq++;
    return new Promise((resolve, reject) => {
      appState.pending.set(id, { resolve, reject });
      appState.worker.postMessage({ ...payload, id }, transfer);
    });
  }

  function spawnWorker() {
    if (appState.worker) appState.worker.terminate();
    appState.pending.clear();
    appState.worker = new Worker("./worker.js", { type: "module" });
    appState.worker.onmessage = (event) => {
      const msg = event.data || {};
      if (msg.type === "progress") {
        const pct = Math.min(100, Math.round((msg.step / Math.max(1, msg.total)) * 100));
        ui.loadProgressBar.style.width = `${pct}%`;
        ui.loadStatusText.textContent = `${msg.label} (${msg.step}/${msg.total})`;
        return;
      }
      const waiter = appState.pending.get(msg.id);
      if (!waiter) return;
      appState.pending.delete(msg.id);
      if (msg.type === "error") waiter.reject(new Error(msg.message));
      else waiter.resolve(msg);
    };
    appState.worker.onerror = (err) => {
      setEnginePill("Worker error", "pill-crit");
      ui.loadStatusText.textContent = `Worker crashed: ${err.message || "unknown error"}`;
      for (const { reject } of appState.pending.values()) reject(new Error(err.message || "Worker error"));
      appState.pending.clear();
    };
  }

  async function bootEngine() {
    appState.engineReady = false;
    updateActionButtons();
    const isolated = Boolean(window.crossOriginIsolated);
    ui.isolationBadge.textContent = isolated ? "COOP/COEP: OK" : "COOP/COEP: Off (1T)";
    ui.isolationBadge.className = `pill ${isolated ? "pill-good" : "pill-warn"}`;
    setEnginePill("Loading models…", "pill-warn");
    ui.loadProgressBar.style.width = "4%";
    ui.loadStatusText.textContent = "Starting sequential model loader…";
    ui.modelTimings.innerHTML = "";

    spawnWorker();
    try {
      const res = await workerCall({ type: "init", mode: ui.runtimeMode.value });
      ui.loadProgressBar.style.width = "100%";
      ui.cacheBadge.textContent = `Cache: ${res.cacheSummary || "cold"}`;
      ui.cacheBadge.className = `pill ${res.cacheSummary === "warm" ? "pill-good" : "pill-muted"}`;

      ui.modelTimings.innerHTML = "";
      for (const m of res.modelTimings || []) {
        const chip = document.createElement("span");
        chip.className = `chip ${m.cached ? "chip-good" : ""}`;
        const mb = (m.bytes / (1024 * 1024)).toFixed(1);
        chip.textContent = `${m.name} ${m.ms}ms · ${mb}M${m.cached ? " ✓" : ""}`;
        ui.modelTimings.appendChild(chip);
      }
      if (res.ready) {
        appState.engineReady = true;
        setEnginePill(`Ready (${res.effectiveMode})`, "pill-good");
        ui.loadStatusText.textContent = `6 ONNX models ready in ${res.totalLoadMs} ms (${res.cacheSummary} cache, ${res.effectiveMode})`;
      } else {
        setEnginePill("Models skipped", "pill-warn");
        ui.loadStatusText.textContent = res.note || "Models unavailable in this build.";
      }
    } catch (err) {
      setEnginePill("Load failed", "pill-crit");
      ui.loadStatusText.textContent = String(err.message || err);
    }
    updateActionButtons();
  }

  function renderTimings(timings) {
    if (!timings) return;
    ui.tDetect.textContent = timings.detect_ms != null ? `${timings.detect_ms} ms` : "—";
    ui.tEmbedSearch.textContent = timings.embed_search_ms != null ? `${timings.embed_search_ms} ms` : "—";
    ui.tPpocr.textContent = timings.ppocr_ms != null ? `${timings.ppocr_ms} ms` : "—";
    ui.tSetSym.textContent = timings.set_sym_ms != null ? `${timings.set_sym_ms} ms` : "—";
    ui.tFoilDot.textContent = timings.foil_dot_ms != null ? `${timings.foil_dot_ms} ms` : "—";
    if (timings.total_ms != null) {
      appState.scanTimingsHistory.push(timings.total_ms);
      if (appState.scanTimingsHistory.length > 30) appState.scanTimingsHistory.shift();
      const avg = Math.round(appState.scanTimingsHistory.reduce((a, b) => a + b, 0) / appState.scanTimingsHistory.length);
      ui.tTotal.textContent = `${timings.total_ms} ms (avg ${avg})`;
    }
  }

  function drawQuadOverlay(corners, srcW, srcH, found) {
    const canvas = ui.overlayCanvas;
    const rect = ui.overlayCanvas.getBoundingClientRect();
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.max(1, Math.round(rect.width * dpr));
    canvas.height = Math.max(1, Math.round(rect.height * dpr));
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!corners || corners.length !== 4 || !srcW || !srcH) return;
    // Map contained media coordinates onto canvas.
    const scale = Math.min(canvas.width / srcW, canvas.height / srcH);
    const ox = (canvas.width - srcW * scale) / 2;
    const oy = (canvas.height - srcH * scale) / 2;
    ctx.beginPath();
    corners.forEach(([nx, ny], idx) => {
      const px = ox + nx * srcW * scale;
      const py = oy + ny * srcH * scale;
      if (idx === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.closePath();
    ctx.lineWidth = 3 * dpr;
    ctx.strokeStyle = found ? "#22c55e" : "#f59e0b";
    ctx.fillStyle = found ? "rgba(34, 197, 94, 0.10)" : "rgba(245, 158, 11, 0.10)";
    ctx.fill();
    ctx.stroke();
  }

  function renderLatestResult(scan) {
    appState.lastScan = scan;
    if (!scan || !scan.found) {
      ui.resultConfidence.textContent = scan ? "No match" : "Waiting";
      ui.resultConfidence.className = `pill ${scan ? "pill-warn" : "pill-muted"}`;
      ui.resultEmpty.hidden = false;
      ui.resultEmpty.textContent = (scan && scan.reason) || "Snap a card or choose a photo to inspect exact printing.";
      ui.resultBody.hidden = true;
      return;
    }
    ui.resultEmpty.hidden = true;
    ui.resultBody.hidden = false;
    const confCls = scan.confidence === "exact" ? "pill-good" : (scan.confidence === "high" ? "pill-accent" : "pill-warn");
    ui.resultConfidence.textContent = scan.confidence;
    ui.resultConfidence.className = `pill ${confCls}`;
    ui.resultName.textContent = scan.name;
    ui.resultPrinting.textContent = `${scan.set.toUpperCase()} #${scan.collector_number} · ${scan.set_name} · ${scan.lang.toUpperCase()}`;

    const mbFin = manaboxFinish(scan.finish);
    ui.resultFinishBtn.textContent = mbFin;
    ui.resultFinishBtn.dataset.finish = mbFin;

    ui.resultEvidence.innerHTML = "";
    const ev = scan.evidence || {};
    const chips = [];
    if (ev.artScore) chips.push([`Art ${ev.artScore.toFixed(2)}${ev.artStrong ? " ★" : ""}`, ev.artStrong ? "chip-good" : ""]);
    if (ev.ctcTop) chips.push([`CTC ${ev.ctcTop[0].toUpperCase()} #${ev.ctcTop[1]}${ev.ctcAccepted ? " ✓" : ""}`, ev.ctcAccepted ? "chip-good" : ""]);
    if (ev.codeText) chips.push([`OCR "${ev.codeText.trim()}"`, ""]);
    if (ev.numText) chips.push([`Num "${ev.numText.trim()}"`, ""]);
    if (ev.codeModel) chips.push([`Code ${ev.codeModel.label.toUpperCase()} ${Math.round(ev.codeModel.confidence * 100)}%`, "chip-accent"]);
    if (ev.symbolModel) chips.push([`Sym ${ev.symbolModel.label} ${Math.round(ev.symbolModel.confidence * 100)}%`, "chip-accent"]);
    if (ev.foilMark === "dot") chips.push(["Dot • nonfoil", "chip-good"]);
    else if (ev.foilMark === "star") chips.push([`Star ★ foil${ev.foilStar5 != null ? ` (s5=${ev.foilStar5})` : ""}`, "chip-accent"]);
    else chips.push(["Finish: inferred", ""]);
    for (const [text, cls] of chips) {
      const el = document.createElement("span");
      el.className = `chip ${cls}`;
      el.textContent = text;
      ui.resultEvidence.appendChild(el);
    }

    ui.resultCandidates.innerHTML = "";
    for (const cand of (scan.candidates || []).slice(0, 8)) {
      const btn = document.createElement("button");
      btn.type = "button";
      const active = cand.set === scan.set && cand.collector_number === scan.collector_number;
      btn.className = `cand-btn ${active ? "active" : ""}`;
      btn.textContent = `${cand.set.toUpperCase()} #${cand.collector_number}`;
      btn.title = `${cand.name} — ${cand.set_name} (${cand.reasons ? cand.reasons.join(", ") : ""})`;
      btn.addEventListener("click", () => swapLatestCandidate(cand));
      ui.resultCandidates.appendChild(btn);
    }
  }

  function swapLatestCandidate(cand) {
    if (!appState.lastScan || !appState.lastScan.found) return;
    const prev = appState.lastScan;
    const updated = {
      ...prev,
      name: cand.name,
      set: cand.set,
      collector_number: cand.collector_number,
      set_name: cand.set_name,
      scryfall_id: cand.scryfall_id,
      rarity: cand.rarity,
      finishes: cand.finishes || prev.finishes,
      lang: cand.lang || prev.lang,
    };
    const row = appState.session.find((r) => r.uid === appState.activeSessionUid);
    if (row) {
      row.name = updated.name;
      row.set = updated.set;
      row.set_name = updated.set_name;
      row.collector_number = updated.collector_number;
      row.scryfall_id = updated.scryfall_id;
      row.rarity = updated.rarity;
      row.finishes = updated.finishes;
      saveSession();
      renderSession();
    }
    renderLatestResult(updated);
    showToast(`Swapped to ${cand.set.toUpperCase()} #${cand.collector_number}`);
  }

  function cycleFinish(current) {
    const idx = FINISH_CYCLE.indexOf(normalizeFinish(current));
    return FINISH_CYCLE[(idx + 1) % FINISH_CYCLE.length];
  }

  function renderSession() {
    const totalCopies = appState.session.reduce((acc, r) => acc + (r.quantity || 1), 0);
    ui.sessionSummary.textContent = `${totalCopies} card${totalCopies === 1 ? "" : "s"} · ${appState.session.length} unique`;
    ui.sessionEmpty.hidden = appState.session.length > 0;
    ui.sessionList.innerHTML = "";
    for (const row of appState.session) {
      const li = document.createElement("li");
      li.className = "session-item";

      const meta = document.createElement("div");
      meta.className = "session-meta";
      const title = document.createElement("div");
      title.className = "session-title";
      title.textContent = row.name;
      const sub = document.createElement("div");
      sub.className = "session-sub";
      const setSpan = document.createElement("span");
      setSpan.textContent = `${row.set.toUpperCase()} #${row.collector_number} · ${row.set_name}`;
      sub.appendChild(setSpan);

      const finBtn = document.createElement("button");
      finBtn.type = "button";
      const mbFin = manaboxFinish(row.finish);
      finBtn.className = "finish-pill";
      finBtn.style.minHeight = "24px";
      finBtn.style.padding = "2px 8px";
      finBtn.style.fontSize = "0.68rem";
      finBtn.dataset.finish = mbFin;
      finBtn.textContent = mbFin;
      finBtn.title = "Tap to toggle normal / foil / etched";
      finBtn.addEventListener("click", () => {
        row.finish = cycleFinish(row.finish);
        saveSession();
        renderSession();
        if (appState.activeSessionUid === row.uid && appState.lastScan) {
          appState.lastScan.finish = row.finish;
          renderLatestResult(appState.lastScan);
        }
      });
      sub.appendChild(finBtn);

      if (row.candidates && row.candidates.length > 1) {
        const sel = document.createElement("select");
        sel.className = "select-sm";
        sel.style.minHeight = "24px";
        sel.style.fontSize = "0.68rem";
        sel.setAttribute("aria-label", `Printing for ${row.name}`);
        for (const c of row.candidates.slice(0, 8)) {
          const opt = document.createElement("option");
          opt.value = `${c.set}::${c.collector_number}`;
          opt.textContent = `${c.set.toUpperCase()} #${c.collector_number}`;
          if (c.set === row.set && c.collector_number === row.collector_number) opt.selected = true;
          sel.appendChild(opt);
        }
        sel.addEventListener("change", () => {
          const picked = row.candidates.find((c) => `${c.set}::${c.collector_number}` === sel.value);
          if (!picked) return;
          row.set = picked.set;
          row.set_name = picked.set_name;
          row.collector_number = picked.collector_number;
          row.scryfall_id = picked.scryfall_id;
          row.rarity = picked.rarity;
          saveSession();
          renderSession();
        });
        sub.appendChild(sel);
      }

      meta.appendChild(title);
      meta.appendChild(sub);

      const ctrl = document.createElement("div");
      ctrl.className = "session-ctrl";
      const dec = document.createElement("button");
      dec.type = "button"; dec.className = "qty-btn"; dec.textContent = "−";
      dec.setAttribute("aria-label", `Decrease quantity of ${row.name}`);
      dec.addEventListener("click", () => {
        if ((row.quantity || 1) > 1) row.quantity--;
        else appState.session = appState.session.filter((r) => r.uid !== row.uid);
        saveSession();
        renderSession();
      });
      const qty = document.createElement("span");
      qty.className = "qty-num"; qty.textContent = String(row.quantity || 1);
      const inc = document.createElement("button");
      inc.type = "button"; inc.className = "qty-btn"; inc.textContent = "+";
      inc.setAttribute("aria-label", `Increase quantity of ${row.name}`);
      inc.addEventListener("click", () => {
        row.quantity = (row.quantity || 1) + 1;
        saveSession();
        renderSession();
      });
      const del = document.createElement("button");
      del.type = "button"; del.className = "qty-btn"; del.textContent = "×";
      del.setAttribute("aria-label", `Remove ${row.name}`);
      del.addEventListener("click", () => {
        appState.session = appState.session.filter((r) => r.uid !== row.uid);
        saveSession();
        renderSession();
      });
      ctrl.append(dec, qty, inc, del);

      li.append(meta, ctrl);
      ui.sessionList.appendChild(li);
    }
    updateActionButtons();
  }

  async function processRgbaFrame(rgba, width, height, { addToSession = true, source = "camera" } = {}) {
    if (!appState.engineReady) {
      showToast("Models not ready yet.");
      return null;
    }
    appState.busy = true;
    appState.lastFrame = { rgba: new Uint8Array(rgba), width, height, source };
    updateActionButtons();
    try {
      const copy = new Uint8Array(rgba);
      const res = await workerCall(
        { type: "scan", buffer: copy.buffer, width, height },
        [copy.buffer],
      );
      const scan = res.result;
      if (scan.webgpuFallbacks && scan.webgpuFallbacks.length) {
        setEnginePill(`Ready (webgpu + wasm)`, "pill-good");
        ui.enginePill.title = `WASM fallback: ${scan.webgpuFallbacks.join(", ")}`;
      }
      renderTimings(scan.timings);
      drawQuadOverlay(scan.corners, width, height, scan.found);
      if (scan.found && addToSession) {
        const merged = mergeScanIntoSession(appState.session, scan);
        appState.session = merged.session;
        appState.activeSessionUid = merged.activeId;
        saveSession();
        renderSession();
      }
      renderLatestResult(scan);
      ui.stressStatus.textContent = `Frame ready (${width}×${height}). Tap to run 10× back-to-back Jetsam stress test.`;
      return scan;
    } catch (err) {
      showToast(`Scan error: ${err.message || err}`);
      return null;
    } finally {
      appState.busy = false;
      updateActionButtons();
    }
  }

  async function snapFromCamera() {
    if (!appState.stream || !ui.video.videoWidth) return null;
    const vw = ui.video.videoWidth, vh = ui.video.videoHeight;
    const scale = Math.min(1, MAX_CAPTURE_SIDE / Math.max(vw, vh));
    const cw = Math.max(1, Math.round(vw * scale));
    const ch = Math.max(1, Math.round(vh * scale));
    appState.captureCanvas.width = cw;
    appState.captureCanvas.height = ch;
    const ctx = appState.captureCanvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(ui.video, 0, 0, cw, ch);
    const imgData = ctx.getImageData(0, 0, cw, ch);
    ui.previewPhoto.hidden = true;
    return await processRgbaFrame(imgData.data, cw, ch, { addToSession: true, source: "camera" });
  }

  async function decodeFileToRgba(file) {
    let source, sw, sh;
    if (typeof createImageBitmap === "function") {
      source = await createImageBitmap(file);
      sw = source.width; sh = source.height;
    } else {
      const url = URL.createObjectURL(file);
      try {
        source = await new Promise((resolve, reject) => {
          const img = new Image();
          img.onload = () => resolve(img);
          img.onerror = () => reject(new Error("Could not decode image"));
          img.src = url;
        });
        sw = source.naturalWidth; sh = source.naturalHeight;
      } finally {
        URL.revokeObjectURL(url);
      }
    }
    const scale = Math.min(1, MAX_CAPTURE_SIDE / Math.max(sw, sh));
    const cw = Math.max(1, Math.round(sw * scale));
    const ch = Math.max(1, Math.round(sh * scale));
    appState.captureCanvas.width = cw;
    appState.captureCanvas.height = ch;
    const ctx = appState.captureCanvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(source, 0, 0, cw, ch);
    if (typeof source.close === "function") source.close();
    const imgData = ctx.getImageData(0, 0, cw, ch);
    return { rgba: imgData.data, width: cw, height: ch, previewUrl: appState.captureCanvas.toDataURL("image/jpeg", 0.82) };
  }

  async function handlePhotoFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    stopCamera();
    for (let i = 0; i < files.length; i++) {
      ui.captureNote.textContent = `Scanning photo ${i + 1}/${files.length}: ${files[i].name}`;
      try {
        const decoded = await decodeFileToRgba(files[i]);
        ui.previewPhoto.src = decoded.previewUrl;
        ui.previewPhoto.hidden = false;
        ui.placeholder.hidden = true;
        await processRgbaFrame(decoded.rgba, decoded.width, decoded.height, { addToSession: true, source: "photo" });
      } catch (err) {
        showToast(`Failed on ${files[i].name}: ${err.message || err}`);
      }
    }
    ui.captureNote.textContent = `Processed ${files.length} photo${files.length === 1 ? "" : "s"}.`;
  }

  function startFocusMeter() {
    clearInterval(appState.meterTimer);
    appState.meterCanvas.width = 160;
    appState.meterCanvas.height = 224;
    const mCtx = appState.meterCanvas.getContext("2d", { willReadFrequently: true });
    appState.meterTimer = setInterval(() => {
      if (!appState.stream || !ui.video.videoWidth || appState.stressRunning) return;
      mCtx.drawImage(ui.video, 0, 0, 160, 224);
      const data = mCtx.getImageData(0, 0, 160, 224).data;
      const metrics = computeFrameSharpness(data, 160, 224);
      const pct = Math.min(100, Math.round((metrics.detail / 45) * 100));
      ui.focusBar.style.width = `${pct}%`;
      const qualityText = metrics.glare >= AUTO_CAPTURE_CONFIG.MAX_GLARE
        ? "Glare"
        : (metrics.detail >= AUTO_CAPTURE_CONFIG.MIN_DETAIL ? "Sharp" : "Soft");
      ui.focusLabel.textContent = `${Math.round(metrics.detail)} · ${qualityText}`;
    }, 200);
  }

  async function runAutoDetectLoop() {
    if (appState.autoLoopRunning) return;
    appState.autoLoopRunning = true;
    const dCtx = appState.detectCanvas.getContext("2d", { willReadFrequently: true });
    try {
      while (ui.autoCaptureToggle.checked && appState.stream) {
        if (!appState.engineReady || appState.busy || appState.stressRunning || !ui.video.videoWidth) {
          await new Promise((r) => setTimeout(r, 80));
          continue;
        }
        const vw = ui.video.videoWidth, vh = ui.video.videoHeight;
        const sc = Math.min(1, 640 / Math.max(vw, vh));
        const dw = Math.max(1, Math.round(vw * sc)), dh = Math.max(1, Math.round(vh * sc));
        appState.detectCanvas.width = dw;
        appState.detectCanvas.height = dh;
        dCtx.drawImage(ui.video, 0, 0, dw, dh);
        const img = dCtx.getImageData(0, 0, dw, dh);
        const roiThumb = extractGuideThumb(img.data, dw, dh);
        const copy = new Uint8Array(img.data);
        let det;
        try {
          const res = await workerCall({ type: "detect", buffer: copy.buffer, width: dw, height: dh }, [copy.buffer]);
          det = res.result;
        } catch (err) {
          showToast(`Auto-detect error: ${err.message || err}`);
          await new Promise((r) => setTimeout(r, 400));
          continue;
        }
        if (!ui.autoCaptureToggle.checked || !appState.stream) break;
        drawQuadOverlay(det.corners, dw, dh, appState.autoState.latched);
        const step = stepDetectorAuto(appState.autoState, det, roiThumb, Date.now());
        appState.autoState = step.state;
        setGuideHint(step.hint);
        if (step.action === "snap") {
          const scan = await snapFromCamera();
          if (scan && scan.found) {
            appState.autoState.latched = true;
            appState.autoState.capturedThumb = roiThumb;
            appState.autoState.lastCardName = scan.name || "";
            setGuideHint(`✓ ${scan.name} — lift or swap card`);
            flashGuideGood();
            showToast(`Auto-scanned: ${scan.name}`);
          } else {
            appState.autoState.latched = false;
            appState.autoState.steadyDetects = 0;
            appState.autoState.cooldownUntil = Date.now() + 350;
            setGuideHint("Auto: Center full card in frame");
          }
        }
        await new Promise((r) => setTimeout(r, 40));
      }
    } finally {
      appState.autoLoopRunning = false;
    }
  }

  async function startCamera() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("Live camera unavailable in this browser; use photo picker.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
      appState.stream = stream;
      ui.video.srcObject = stream;
      await ui.video.play();
      ui.previewPhoto.hidden = true;
      ui.placeholder.hidden = true;
      ui.cameraToggleBtn.textContent = "Stop Camera";
      const track = stream.getVideoTracks()[0];
      const settings = track && track.getSettings ? track.getSettings() : {};
      ui.captureNote.textContent = settings.width
        ? `Camera active: ${settings.width}×${settings.height}`
        : "Camera active";
      const vw = ui.video.videoWidth || settings.width;
      const vh = ui.video.videoHeight || settings.height;
      if (ui.stage && vw && vh) ui.stage.style.aspectRatio = `${vw} / ${vh}`;
      resetAutoCapture();
      startFocusMeter();
      if (ui.autoCaptureToggle.checked) runAutoDetectLoop();
    } catch (err) {
      showToast(`Camera permission failed: ${err.message || err}`);
    }
    updateActionButtons();
  }

  function stopCamera() {
    clearInterval(appState.meterTimer);
    if (appState.stream) {
      for (const t of appState.stream.getTracks()) t.stop();
      appState.stream = null;
      ui.video.srcObject = null;
    }
    ui.cameraToggleBtn.textContent = "Start Camera";
    if (ui.stage) ui.stage.style.aspectRatio = "";
    resetAutoCapture();
    if (ui.previewPhoto.hidden) ui.placeholder.hidden = false;
    updateActionButtons();
  }

  async function runStressTest() {
    if (!appState.engineReady || !appState.lastFrame || appState.stressRunning) return;
    appState.stressRunning = true;
    updateActionButtons();
    const { rgba, width, height } = appState.lastFrame;
    const runs = 10;
    const times = [];
    try {
      for (let i = 1; i <= runs; i++) {
        ui.stressStatus.textContent = `Running stress pass ${i}/${runs}…`;
        const copy = new Uint8Array(rgba);
        const res = await workerCall({ type: "scan", buffer: copy.buffer, width, height }, [copy.buffer]);
        const ms = res.result.timings.total_ms;
        times.push(ms);
        renderTimings(res.result.timings);
        const avg = Math.round(times.reduce((a, b) => a + b, 0) / times.length);
        ui.stressStatus.textContent = `Stress ${i}/${runs} · last ${ms} ms · avg ${avg} ms`;
      }
      const avg = Math.round(times.reduce((a, b) => a + b, 0) / times.length);
      const min = Math.min(...times), max = Math.max(...times);
      const heap = performance.memory
        ? ` · heap ${Math.round(performance.memory.usedJSHeapSize / (1024 * 1024))} MiB`
        : "";
      ui.stressStatus.textContent = `PASS 10/10 · avg ${avg} ms (min ${min}, max ${max})${heap}`;
      showToast(`10× Stress Test passed! Avg ${avg} ms/card`);
    } catch (err) {
      ui.stressStatus.textContent = `Stress test failed at pass ${times.length + 1}: ${err.message || err}`;
      showToast("Stress test interrupted");
    } finally {
      appState.stressRunning = false;
      updateActionButtons();
    }
  }

  async function exportOrShareCsv() {
    if (!appState.session.length) return;
    const csv = exportManaboxCsv(appState.session);
    const stamp = new Date().toISOString().slice(0, 10);
    const filename = `decklab-scan-${stamp}.csv`;
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    try {
      if (typeof File === "function" && navigator.canShare) {
        const file = new File([blob], filename, { type: "text/csv;charset=utf-8" });
        if (navigator.canShare({ files: [file] })) {
          await navigator.share({ files: [file], title: "Deck Lab Scanner (ManaBox CSV)" });
          showToast("Shared ManaBox CSV");
          return;
        }
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
    }
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast(`Downloaded ${filename}`);
  }

  function wireEvents() {
    ui.reloadBtn.addEventListener("click", () => bootEngine());
    ui.runtimeMode.addEventListener("change", () => bootEngine());
    ui.clearCacheBtn.addEventListener("click", async () => {
      try {
        if (appState.worker) await workerCall({ type: "clear-cache" });
        showToast("Cleared model & lookup cache");
        bootEngine();
      } catch (err) {
        showToast(`Cache clear failed: ${err.message || err}`);
      }
    });
    ui.cameraToggleBtn.addEventListener("click", () => (appState.stream ? stopCamera() : startCamera()));
    ui.snapBtn.addEventListener("click", () => snapFromCamera());
    ui.autoCaptureToggle.addEventListener("change", () => {
      resetAutoCapture();
      if (ui.autoCaptureToggle.checked && appState.stream) runAutoDetectLoop();
    });
    ui.stressBtn.addEventListener("click", () => runStressTest());
    ui.cameraFileInput.addEventListener("change", (e) => {
      handlePhotoFiles(e.target.files);
      e.target.value = "";
    });
    ui.libraryFileInput.addEventListener("change", (e) => {
      handlePhotoFiles(e.target.files);
      e.target.value = "";
    });
    ui.resultFinishBtn.addEventListener("click", () => {
      if (!appState.lastScan || !appState.lastScan.found) return;
      const nextFin = cycleFinish(appState.lastScan.finish);
      appState.lastScan.finish = nextFin;
      const row = appState.session.find((r) => r.uid === appState.activeSessionUid);
      if (row) {
        row.finish = nextFin;
        saveSession();
        renderSession();
      }
      renderLatestResult(appState.lastScan);
    });
    ui.exportCsvBtn.addEventListener("click", () => exportOrShareCsv());
    ui.copyCsvBtn.addEventListener("click", async () => {
      if (!appState.session.length) return;
      try {
        await navigator.clipboard.writeText(exportManaboxCsv(appState.session));
        showToast("Copied ManaBox CSV to clipboard");
      } catch (_) {
        showToast("Clipboard unavailable — use Export / Share CSV");
      }
    });
    ui.clearSessionBtn.addEventListener("click", () => {
      appState.session = [];
      appState.activeSessionUid = null;
      saveSession();
      renderSession();
      showToast("Cleared scan session");
    });
  }

  initTheme();
  loadSession();
  wireEvents();
  renderSession();
  bootEngine();
}
