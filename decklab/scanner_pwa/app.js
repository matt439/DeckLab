/* Deck Lab Scanner — Mobile-first iPhone Safari PWA wiring Deck Lab's proven
 * household live camera engine (colScanLive) to the 6-model local ONNX Web Worker
 * and lossless 15-column ManaBox CSV export. */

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
const CONFIDENCE_RANK = { exact: 3, high: 2, low: 1 };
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
  if (/[",\r\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`;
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

export function mergeScanIntoSession(session, scanItem) {
  const keyOf = (x) => `${x.set}:${x.collector_number}:${normalizeFinish(x.finish)}:${x.lang || "en"}`;
  const targetKey = keyOf(scanItem);
  const next = session.map((row) => ({ ...row }));
  const existingIdx = next.findIndex((row) => keyOf(row) === targetKey);
  if (existingIdx >= 0) {
    next[existingIdx].quantity = (next[existingIdx].quantity || 1) + 1;
    next[existingIdx].candidates = scanItem.candidates || next[existingIdx].candidates;
    return { session: next, activeId: next[existingIdx].uid, quantity: next[existingIdx].quantity };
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
  return { session: next, activeId: uid, quantity: 1 };
}

/** Pick the stronger recognition result between a live presentation's primary and alternate stills. */
export function pickBetterScan(primary, alternate) {
  if (!primary) return alternate || null;
  if (!alternate) return primary;
  if (Boolean(primary.found) !== Boolean(alternate.found)) return primary.found ? primary : alternate;
  if (!primary.found) return primary;
  const pConf = CONFIDENCE_RANK[primary.confidence] || 0;
  const aConf = CONFIDENCE_RANK[alternate.confidence] || 0;
  if (pConf !== aConf) return aConf > pConf ? alternate : primary;
  const pCtc = primary.evidence?.ctcAccepted ? 1 : 0;
  const aCtc = alternate.evidence?.ctcAccepted ? 1 : 0;
  if (pCtc !== aCtc) return aCtc > pCtc ? alternate : primary;
  const pArt = Number(primary.evidence?.artScore || 0);
  const aArt = Number(alternate.evidence?.artScore || 0);
  return aArt > pArt ? alternate : primary;
}

// --- Browser UI controller (guarded for Node.js module tests) --------------

if (typeof document !== "undefined") {
  const $ = (id) => document.getElementById(id);
  const ui = {
    enginePill: $("engine-pill"),
    themeToggle: $("theme-toggle"),
    bootBanner: $("boot-banner"),
    bootProgressBar: $("boot-progress-bar"),
    bootStatusText: $("boot-status-text"),
    liveCameraMount: $("live-camera-mount"),
    cameraFileInput: $("camera-file-input"),
    libraryFileInput: $("library-file-input"),
    captureNote: $("capture-note"),
    previewPhoto: $("preview-photo"),
    resultConfidence: $("result-confidence"),
    resultEmpty: $("result-empty"),
    resultBody: $("result-body"),
    resultName: $("result-name"),
    resultPrinting: $("result-printing"),
    resultFinishBtn: $("result-finish-btn"),
    resultEvidence: $("result-evidence"),
    resultCandidates: $("result-candidates"),
    sessionCard: $("session-card"),
    sessionSummary: $("session-summary"),
    exportCsvBtn: $("export-csv-btn"),
    copyCsvBtn: $("copy-csv-btn"),
    clearSessionBtn: $("clear-session-btn"),
    sessionEmpty: $("session-empty"),
    sessionList: $("session-list"),
    cacheBadge: $("cache-badge"),
    isolationBadge: $("isolation-badge"),
    diagSpeedBadge: $("diag-speed-badge"),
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
    toast: $("toast"),
  };

  const appState = {
    worker: null,
    reqSeq: 1,
    pending: new Map(),
    engineReady: false,
    busy: false,
    stressRunning: false,
    decodeCanvas: document.createElement("canvas"),
    lastFrame: null, // { rgba: Uint8Array, width, height, source }
    lastScan: null,
    activeSessionUid: null,
    scanTimingsHistory: [],
    session: [],
    live: null,
    liveFeedback: null,
    captureHistory: new Map(), // label -> { state, uid, scan }
    latestCaptureLabel: "",
  };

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

  function totalSessionCopies() {
    return appState.session.reduce((acc, r) => acc + (r.quantity || 1), 0);
  }

  function setEnginePill(text, cls) {
    ui.enginePill.textContent = text;
    ui.enginePill.className = `pill ${cls}`;
  }

  function updateActionButtons() {
    ui.stressBtn.disabled = !appState.engineReady || !appState.lastFrame || appState.busy || appState.stressRunning;
    const hasRows = appState.session.length > 0;
    ui.exportCsvBtn.disabled = !hasRows;
    ui.copyCsvBtn.disabled = !hasRows;
    ui.clearSessionBtn.disabled = !hasRows;
    appState.live?.refresh?.();
    updateLiveCounts();
  }

  function updateLiveCounts(lastSettled = "") {
    const copies = totalSessionCopies();
    const pending = appState.live ? appState.live.waiting(lastSettled) : 0;
    appState.live?.setCount?.(copies, pending);
    appState.liveFeedback?.updateDoneCount?.(copies, pending);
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
        ui.bootProgressBar.style.width = `${pct}%`;
        const text = `${msg.label} (${msg.step}/${msg.total})`;
        ui.loadStatusText.textContent = text;
        ui.bootStatusText.textContent = text;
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
      const msg = `Worker crashed: ${err.message || "unknown error"}`;
      ui.loadStatusText.textContent = msg;
      ui.bootStatusText.textContent = msg;
      for (const { reject } of appState.pending.values()) reject(new Error(err.message || "Worker error"));
      appState.pending.clear();
    };
  }

  async function bootEngine() {
    appState.engineReady = false;
    ui.bootBanner.hidden = false;
    updateActionButtons();
    const isolated = Boolean(window.crossOriginIsolated);
    ui.isolationBadge.textContent = isolated ? "COOP/COEP: OK" : "COOP/COEP: Off (1T)";
    ui.isolationBadge.className = `pill ${isolated ? "pill-good" : "pill-warn"}`;
    setEnginePill("Loading…", "pill-warn");
    ui.loadProgressBar.style.width = "4%";
    ui.bootProgressBar.style.width = "4%";
    ui.loadStatusText.textContent = "Starting sequential model loader…";
    ui.bootStatusText.textContent = "Loading 6 ONNX models locally…";
    ui.modelTimings.innerHTML = "";

    spawnWorker();
    try {
      const res = await workerCall({ type: "init", mode: ui.runtimeMode.value });
      ui.loadProgressBar.style.width = "100%";
      ui.bootProgressBar.style.width = "100%";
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
        ui.bootBanner.hidden = true;
      } else {
        setEnginePill("Models skipped", "pill-warn");
        const note = res.note || "Models unavailable in this build.";
        ui.loadStatusText.textContent = note;
        ui.bootStatusText.textContent = note;
      }
    } catch (err) {
      setEnginePill("Load failed", "pill-crit");
      ui.loadStatusText.textContent = String(err.message || err);
      ui.bootStatusText.textContent = String(err.message || err);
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
      ui.diagSpeedBadge.textContent = `${timings.total_ms} ms/card`;
    }
  }

  function cycleFinish(current) {
    const idx = FINISH_CYCLE.indexOf(normalizeFinish(current));
    return FINISH_CYCLE[(idx + 1) % FINISH_CYCLE.length];
  }

  function renderLatestResult(scan) {
    appState.lastScan = scan;
    if (!scan || !scan.found) {
      ui.resultConfidence.textContent = scan ? "No match" : "Waiting";
      ui.resultConfidence.className = `pill ${scan ? "pill-warn" : "pill-muted"}`;
      ui.resultEmpty.hidden = false;
      ui.resultEmpty.textContent = (scan && scan.reason) || "Start the live camera or choose a photo to identify a card.";
      ui.resultBody.hidden = true;
      return;
    }
    ui.resultEmpty.hidden = true;
    ui.resultBody.hidden = false;
    const confCls = scan.confidence === "exact" ? "pill-good" : (scan.confidence === "high" ? "pill-accent" : "pill-warn");
    ui.resultConfidence.textContent = scan.confidence;
    ui.resultConfidence.className = `pill ${confCls}`;
    ui.resultName.textContent = scan.name;
    ui.resultPrinting.textContent = `${scan.set.toUpperCase()} #${scan.collector_number} · ${scan.set_name} · ${(scan.lang || "en").toUpperCase()}`;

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
      const chip = document.createElement("span");
      chip.className = `chip ${cls}`;
      chip.textContent = text;
      ui.resultEvidence.appendChild(chip);
    }

    ui.resultCandidates.innerHTML = "";
    for (const cand of (scan.candidates || []).slice(0, 8)) {
      const btn = document.createElement("button");
      btn.type = "button";
      const active = cand.set === scan.set && cand.collector_number === scan.collector_number;
      btn.className = `cand-btn ${active ? "active" : ""}`;
      btn.textContent = `${cand.set.toUpperCase()} #${cand.collector_number}`;
      btn.title = `${cand.name} — ${cand.set_name} (${cand.reasons ? cand.reasons.join(", ") : ""})`;
      btn.addEventListener("click", () => swapCandidateForUid(appState.activeSessionUid, cand));
      ui.resultCandidates.appendChild(btn);
    }
  }

  function swapCandidateForUid(uid, cand) {
    if (!cand) return null;
    const row = appState.session.find((r) => r.uid === uid);
    if (row) {
      row.name = cand.name;
      row.set = cand.set;
      row.set_name = cand.set_name;
      row.collector_number = cand.collector_number;
      row.scryfall_id = cand.scryfall_id;
      row.rarity = cand.rarity;
      if (cand.finishes) row.finishes = cand.finishes;
      saveSession();
      renderSession();
    }
    if (appState.lastScan && appState.lastScan.found && uid === appState.activeSessionUid) {
      const updated = {
        ...appState.lastScan,
        name: cand.name,
        set: cand.set,
        collector_number: cand.collector_number,
        set_name: cand.set_name,
        scryfall_id: cand.scryfall_id,
        rarity: cand.rarity,
        finishes: cand.finishes || appState.lastScan.finishes,
        lang: cand.lang || appState.lastScan.lang,
      };
      renderLatestResult(updated);
      showToast(`Swapped to ${cand.set.toUpperCase()} #${cand.collector_number}`);
      return updated;
    }
    return row;
  }

  function toggleFinishForUid(uid) {
    const row = appState.session.find((r) => r.uid === uid);
    const currentFinish = row ? row.finish : appState.lastScan?.finish;
    if (!currentFinish) return null;
    const nextFin = cycleFinish(currentFinish);
    if (row) {
      row.finish = nextFin;
      saveSession();
      renderSession();
    }
    if (appState.lastScan && appState.lastScan.found && uid === appState.activeSessionUid) {
      appState.lastScan.finish = nextFin;
      renderLatestResult(appState.lastScan);
    }
    return nextFin;
  }

  function renderSession() {
    const totalCopies = totalSessionCopies();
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
      finBtn.addEventListener("click", () => toggleFinishForUid(row.uid));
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
          if (picked) swapCandidateForUid(row.uid, picked);
        });
        sub.appendChild(sel);
      }

      meta.append(title, sub);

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

  async function decodeBlobToRgba(blobOrFile, { preview = false } = {}) {
    let source, sw, sh;
    if (typeof createImageBitmap === "function") {
      try {
        source = await createImageBitmap(blobOrFile, { imageOrientation: "from-image" });
        sw = source.width; sh = source.height;
      } catch (_) {
        source = null;
      }
    }
    if (!source) {
      const url = URL.createObjectURL(blobOrFile);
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
    try {
      const scale = Math.min(1, MAX_CAPTURE_SIDE / Math.max(sw, sh));
      const cw = Math.max(1, Math.round(sw * scale));
      const ch = Math.max(1, Math.round(sh * scale));
      appState.decodeCanvas.width = cw;
      appState.decodeCanvas.height = ch;
      const ctx = appState.decodeCanvas.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(source, 0, 0, cw, ch);
      const imgData = ctx.getImageData(0, 0, cw, ch);
      const previewUrl = preview ? appState.decodeCanvas.toDataURL("image/jpeg", 0.82) : null;
      return { rgba: new Uint8Array(imgData.data), width: cw, height: ch, previewUrl };
    } finally {
      if (typeof source?.close === "function") source.close();
    }
  }

  async function runWorkerScan(rgba, width, height) {
    const copy = new Uint8Array(rgba);
    const res = await workerCall({ type: "scan", buffer: copy.buffer, width, height }, [copy.buffer]);
    return res.result;
  }

  function noteWebgpuFallback(scan) {
    if (scan?.webgpuFallbacks?.length) {
      setEnginePill("Ready (webgpu + wasm)", "pill-good");
      ui.enginePill.title = `WASM fallback: ${scan.webgpuFallbacks.join(", ")}`;
    }
  }

  async function processPhotoFile(file) {
    if (!appState.engineReady) {
      showToast("Models not ready yet.");
      return null;
    }
    appState.busy = true;
    updateActionButtons();
    try {
      const decoded = await decodeBlobToRgba(file, { preview: true });
      ui.previewPhoto.src = decoded.previewUrl;
      ui.previewPhoto.hidden = false;
      appState.lastFrame = { rgba: decoded.rgba, width: decoded.width, height: decoded.height, source: "photo" };
      const scan = await runWorkerScan(decoded.rgba, decoded.width, decoded.height);
      noteWebgpuFallback(scan);
      renderTimings(scan.timings);
      if (scan.found) {
        const merged = mergeScanIntoSession(appState.session, scan);
        appState.session = merged.session;
        appState.activeSessionUid = merged.activeId;
        saveSession();
        renderSession();
      }
      renderLatestResult(scan);
      ui.stressStatus.textContent = `Frame ready (${decoded.width}×${decoded.height}). Tap to run 10× back-to-back Jetsam stress test.`;
      return scan;
    } catch (err) {
      showToast(`Scan error: ${err.message || err}`);
      return null;
    } finally {
      appState.busy = false;
      updateActionButtons();
    }
  }

  async function handlePhotoFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    if (appState.live?.active) appState.live.stop();
    for (let i = 0; i < files.length; i++) {
      ui.captureNote.textContent = `Scanning photo ${i + 1}/${files.length}: ${files[i].name}`;
      try {
        await processPhotoFile(files[i]);
      } catch (err) {
        showToast(`Failed on ${files[i].name}: ${err.message || err}`);
      }
    }
    ui.captureNote.textContent = `Processed ${files.length} photo${files.length === 1 ? "" : "s"}.`;
  }

  /** Obsidian live-camera tray feedback wired to vendor/collection-scan-cues.js & collection-scan-live.js. */
  function createPwaLiveFeedback({ onUndo, onToggleFinish, onPickPrinting, onLeaveCopy, onDone }) {
    const el = window.el;
    const latestState = el("small", { class: "col-scan-latest-state" });
    const latestName = el("strong", { class: "col-scan-latest-name" });
    const latestDetail = el("small", { class: "col-scan-latest-detail" });
    const latestText = el("span", { class: "col-scan-latest-copy" }, latestState, latestName, latestDetail);
    const qtyBadge = el("span", { class: "col-scan-qty-badge", hidden: true });
    const latestToggle = el("button", {
      type: "button",
      class: "col-scan-latest-toggle",
      hidden: true,
      "aria-expanded": "false",
      onclick: () => {
        if (!latestToggle.hidden) disclose(latestToggle.getAttribute("aria-expanded") !== "true");
      },
    }, latestText, qtyBadge);
    const latestReading = el("span", { class: "col-scan-latest-reading", hidden: true });
    const undoBtn = el("button", {
      type: "button",
      class: "btn col-scan-undo",
      hidden: true,
      text: "Undo",
      onclick: () => onUndo?.(),
    });
    const latestRow = el("div", { class: "col-scan-latest-row", hidden: true }, latestReading, latestToggle, undoBtn);

    const finishBtn = el("button", {
      type: "button",
      class: "btn col-scan-finish",
      hidden: true,
      text: "Finish: normal",
      onclick: () => onToggleFinish?.(),
    });
    const printingSelect = el("select", {
      class: "pwa-tray-printing",
      hidden: true,
      "aria-label": "Swap printing",
      onchange: () => onPickPrinting?.(printingSelect.value),
    });
    const removal = el("p", { class: "col-scan-removal", role: "status", hidden: true });
    const indicators = el("div", { class: "col-scan-indicators" }, latestRow, finishBtn, printingSelect, removal);
    const doneButton = el("button", {
      type: "button",
      class: "btn col-scan-tray-button",
      text: "Done",
      onclick: () => onDone?.(),
    });

    const audioOwner = {};
    window.colScanAudioRetain?.(audioOwner);
    const pendingReads = [];
    let liveCues = null;
    let waitingResult = null;
    const fineDesktop = typeof window.matchMedia === "function"
      && window.matchMedia("(hover: hover) and (pointer: fine)").matches
      && !window.matchMedia("(any-pointer: coarse)").matches;

    function syncLatestRow() {
      latestRow.hidden = latestToggle.hidden && latestReading.hidden && undoBtn.hidden;
    }

    function syncReading() {
      if (!pendingReads.length) {
        latestReading.hidden = true;
        latestReading.textContent = "";
      } else {
        const active = pendingReads[pendingReads.length - 1];
        const m = /^Live card (\d+)$/.exec(active);
        const short = m ? `#${m[1]}` : active;
        latestReading.textContent = pendingReads.length > 1
          ? `Reading ${short}… (${pendingReads.length} in flight)`
          : `Reading ${short}…`;
        latestReading.hidden = false;
      }
      syncLatestRow();
    }

    function dropPending(label) {
      const idx = pendingReads.indexOf(label);
      if (idx >= 0) {
        pendingReads.splice(idx, 1);
        syncReading();
      }
    }

    function syncUndoButton(label) {
      if (!label) {
        undoBtn.hidden = true;
        syncLatestRow();
        return;
      }
      const m = /^Live card (\d+)$/.exec(label);
      undoBtn.textContent = m ? `Undo #${m[1]}` : "Undo";
      undoBtn.hidden = false;
      undoBtn.classList.toggle("col-scan-undo-queued", !latestToggle.hidden && label !== latestToggle.dataset.source);
      syncLatestRow();
    }

    function syncCorrectionControls(scan) {
      if (!scan || !scan.found) {
        finishBtn.hidden = true;
        printingSelect.hidden = true;
        return;
      }
      const mbFin = manaboxFinish(scan.finish);
      finishBtn.textContent = `Finish: ${mbFin} (tap to change)`;
      finishBtn.hidden = false;
      printingSelect.replaceChildren();
      const cands = (scan.candidates || []).slice(0, 8);
      if (cands.length > 1) {
        for (const c of cands) {
          const opt = document.createElement("option");
          opt.value = `${c.set}::${c.collector_number}`;
          opt.textContent = `${c.set.toUpperCase()} #${c.collector_number} — ${c.set_name}`;
          if (c.set === scan.set && c.collector_number === scan.collector_number) opt.selected = true;
          printingSelect.appendChild(opt);
        }
        printingSelect.hidden = false;
      } else {
        printingSelect.hidden = true;
      }
    }

    function disclose(expanded) {
      const wasOpen = latestToggle.getAttribute("aria-expanded") === "true";
      indicators.classList.toggle("col-scan-show-corrections", expanded);
      latestToggle.setAttribute("aria-expanded", String(expanded));
      if (expanded) liveCues?.clearSnap();
      if (wasOpen && !expanded) {
        if (waitingResult) {
          const next = waitingResult;
          waitingResult = null;
          showResult(next);
        }
        Promise.resolve().then(() => onLeaveCopy?.());
      }
    }

    function showResult({ status, source, scan, quantity = 0, message = "" }) {
      removal.hidden = true;
      const m = /^Live card (\d+)$/.exec(source || "");
      const numTag = m ? `#${m[1]}` : (source || "");
      const statusLabel = status === "added"
        ? `✓ Added ${numTag}`.trim()
        : status === "review"
          ? `? Check ${numTag}`.trim()
          : `! Failed ${numTag}`.trim();
      latestToggle.dataset.source = source || "";
      latestToggle.hidden = false;
      latestState.textContent = statusLabel;
      if (scan && scan.found) {
        latestName.textContent = scan.name;
        latestDetail.textContent = `${scan.set.toUpperCase()} #${scan.collector_number} · ${manaboxFinish(scan.finish)}`;
        latestDetail.hidden = false;
      } else {
        latestName.textContent = message || "No card identified";
        latestDetail.textContent = "Try holding steady or adjusting light";
        latestDetail.hidden = false;
      }
      window.colScanUpdateQtyBadge?.(qtyBadge, quantity, quantity >= 2);
      const cue = status === "added" && quantity >= 2 ? "duplicate" : window.colScanNormalizeCue?.(status) || status;
      window.colScanSetData?.(latestRow, "state", status);
      window.colScanPulseElement?.(latestRow, cue);
      syncCorrectionControls(scan);
      syncUndoButton(appState.latestCaptureLabel);
      syncLatestRow();
    }

    return {
      indicators,
      doneButton,
      latestToggle,
      attachCues(next) { liveCues = next || null; },
      unlock() { return window.colScanAudioUnlock?.(); },
      closeLatest() { disclose(false); },
      detected() {
        if (fineDesktop || document.hidden || typeof navigator.vibrate !== "function") return;
        if (!window.colScanVibrateEnabled?.()) return;
        try { navigator.vibrate(25); } catch (_) { /* ignore */ }
      },
      ready() {
        liveCues?.clearSnap();
        liveCues?.pulse("ready");
        window.colScanAudioCue?.("ready");
      },
      capture(label) {
        removal.hidden = true;
        if (label && !pendingReads.includes(label)) pendingReads.push(label);
        syncReading();
        syncUndoButton(label);
        liveCues?.showSnap(window.colScanSnapText?.(label) || "✓ Captured");
        liveCues?.pulse("capture");
        window.colScanAudioCue?.("capture");
      },
      result(status, source, scan, quantity = 0, message = "") {
        if (source) dropPending(source);
        const visualCue = status === "added" && quantity >= 2
          ? "duplicate"
          : (window.colScanNormalizeCue?.(status) || status);
        if (status === "review" || status === "failed") {
          liveCues?.clearSnap();
          liveCues?.pulse(visualCue);
        } else if (status === "added") {
          liveCues?.pulse(visualCue);
        }
        const payload = { status, source, scan, quantity, message };
        if (latestToggle.getAttribute("aria-expanded") === "true" && latestToggle.dataset.source !== source) {
          waitingResult = payload;
        } else {
          showResult(payload);
        }
        window.colScanAudioCue?.(status);
      },
      removed(source, text) {
        if (source) dropPending(source);
        if (waitingResult?.source === source) waitingResult = null;
        if (latestToggle.dataset.source === source) {
          latestToggle.hidden = true;
          delete latestToggle.dataset.source;
          window.colScanUpdateQtyBadge?.(qtyBadge, 0);
          disclose(false);
        }
        syncUndoButton("");
        removal.textContent = text;
        removal.hidden = false;
      },
      refreshLatestControls(scan) {
        if (!latestToggle.hidden && scan && scan.found) {
          latestName.textContent = scan.name;
          latestDetail.textContent = `${scan.set.toUpperCase()} #${scan.collector_number} · ${manaboxFinish(scan.finish)}`;
          syncCorrectionControls(scan);
        }
      },
      updateDoneCount(copies, pending) {
        const total = copies + pending;
        doneButton.textContent = total > 0 ? `Done · ${total}` : "Done";
      },
      dispose() {
        window.colScanAudioRelease?.(audioOwner);
      },
    };
  }

  function handleLiveUndo() {
    const label = appState.latestCaptureLabel;
    if (!label) return;
    const entry = appState.captureHistory.get(label);
    if (appState.live?.withdraw?.(label)) {
      appState.captureHistory.delete(label);
      appState.latestCaptureLabel = "";
      appState.liveFeedback?.removed(label, `${label} withdrawn.`);
      updateLiveCounts();
      return;
    }
    if (entry?.uid) {
      const row = appState.session.find((r) => r.uid === entry.uid);
      if (row) {
        const name = row.name;
        if ((row.quantity || 1) > 1) row.quantity--;
        else appState.session = appState.session.filter((r) => r.uid !== entry.uid);
        saveSession();
        renderSession();
        appState.captureHistory.delete(label);
        appState.latestCaptureLabel = "";
        appState.liveFeedback?.removed(label, `Removed ${name}.`);
        return;
      }
    }
    appState.latestCaptureLabel = "";
    appState.liveFeedback?.removed(label, "Capture cleared.");
  }

  function mountLiveCamera() {
    if (typeof window.colScanLive !== "function" || !ui.liveCameraMount) return;
    const lease = typeof window.createScannerCameraLease === "function" ? window.createScannerCameraLease() : null;
    const feedback = createPwaLiveFeedback({
      onUndo: handleLiveUndo,
      onToggleFinish: () => {
        const nextFin = toggleFinishForUid(appState.activeSessionUid);
        if (nextFin && appState.lastScan) feedback.refreshLatestControls(appState.lastScan);
      },
      onPickPrinting: (val) => {
        const row = appState.session.find((r) => r.uid === appState.activeSessionUid);
        const picked = row?.candidates?.find((c) => `${c.set}::${c.collector_number}` === val);
        const updated = swapCandidateForUid(appState.activeSessionUid, picked);
        if (updated) feedback.refreshLatestControls(updated);
      },
      onLeaveCopy: () => appState.live?.resumeReads?.(),
      onDone: () => {
        appState.live?.finish?.(() => {
          ui.sessionCard?.scrollIntoView?.({ behavior: "smooth", block: "start" });
          return true;
        });
      },
    });
    appState.liveFeedback = feedback;

    const live = window.colScanLive({
      isCurrent: () => true,
      canScan: () => !appState.stressRunning,
      canCapture: (outstanding) => appState.engineReady && !appState.stressRunning && outstanding < 25,
      captureWaitReason: () => (!appState.engineReady
        ? "Loading scanner models…"
        : appState.stressRunning ? "Stress test running…" : ""),
      acquireCamera: lease?.acquire,
      feedback,
      audit: false,
      scanMode: "intake",
      space: "pwa",
      onStart: () => {
        ui.previewPhoto.hidden = true;
        updateLiveCounts();
      },
      onChange: () => updateLiveCounts(),
      onCapture: (label) => {
        appState.latestCaptureLabel = label;
        appState.captureHistory.set(label, { state: "reading", uid: null, scan: null });
        updateLiveCounts();
      },
      onSettled: (label) => updateLiveCounts(label),
      captureError: (label, message) => {
        appState.captureHistory.set(label, { state: "failed", uid: null, scan: null });
        feedback.result("failed", label, null, 0, message || "Could not encode frame.");
      },
      interrupted: (labels) => {
        for (const label of labels || []) {
          appState.captureHistory.delete(label);
          feedback.result("failed", label, null, 0, "Interrupted before reading finished.");
        }
      },
      submit: async (bestBlob, ownsRead, label, alternateBlob) => {
        if (!appState.engineReady) return "failed";
        appState.busy = true;
        updateActionButtons();
        try {
          const decodedBest = await decodeBlobToRgba(bestBlob);
          if (!ownsRead()) return "aborted";
          let scan = await runWorkerScan(decodedBest.rgba, decodedBest.width, decodedBest.height);
          let winningFrame = decodedBest;

          // Complementary 2-frame fallback (matches household Deck Lab's best + alternate capture)
          if (ownsRead() && alternateBlob && (!scan.found || scan.confidence !== "exact")) {
            try {
              const decodedAlt = await decodeBlobToRgba(alternateBlob);
              if (!ownsRead()) return "aborted";
              const altScan = await runWorkerScan(decodedAlt.rgba, decodedAlt.width, decodedAlt.height);
              const better = pickBetterScan(scan, altScan);
              if (better === altScan) {
                scan = altScan;
                winningFrame = decodedAlt;
              }
            } catch (_) { /* Keep primary scan if alternate decode/inference fails. */ }
          }
          if (!ownsRead()) return "aborted";

          appState.lastFrame = { rgba: winningFrame.rgba, width: winningFrame.width, height: winningFrame.height, source: label };
          noteWebgpuFallback(scan);
          renderTimings(scan.timings);
          ui.stressStatus.textContent = `Frame ready (${winningFrame.width}×${winningFrame.height}). Tap to run 10× back-to-back Jetsam stress test.`;

          if (scan.found) {
            const merged = mergeScanIntoSession(appState.session, scan);
            appState.session = merged.session;
            appState.activeSessionUid = merged.activeId;
            appState.captureHistory.set(label, { state: "added", uid: merged.activeId, scan });
            saveSession();
            renderSession();
            renderLatestResult(scan);
            const outcome = scan.confidence === "low" ? "review" : "added";
            feedback.result(outcome, label, scan, merged.quantity);
          } else {
            appState.captureHistory.set(label, { state: "failed", uid: null, scan });
            renderLatestResult(scan);
            feedback.result("failed", label, scan, 0, scan.reason || "No card identified.");
          }
          updateLiveCounts(label);
          return "ok";
        } catch (err) {
          if (ownsRead()) {
            feedback.result("failed", label, null, 0, String(err?.message || err));
          }
          return "failed";
        } finally {
          appState.busy = false;
          updateActionButtons();
        }
      },
    });

    const videoEl = live.element.querySelector("video");
    if (videoEl) videoEl.setAttribute("webkit-playsinline", "");
    live.tray.append(feedback.indicators, feedback.doneButton);
    ui.liveCameraMount.replaceChildren(live.element);
    appState.live = live;
    updateLiveCounts();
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
        const res = await runWorkerScan(rgba, width, height);
        const ms = res.timings.total_ms;
        times.push(ms);
        renderTimings(res.timings);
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
    ui.stressBtn.addEventListener("click", () => runStressTest());
    ui.cameraFileInput.addEventListener("change", (e) => {
      handlePhotoFiles(e.target.files);
      e.target.value = "";
    });
    ui.libraryFileInput.addEventListener("change", (e) => {
      handlePhotoFiles(e.target.files);
      e.target.value = "";
    });
    ui.resultFinishBtn.addEventListener("click", () => toggleFinishForUid(appState.activeSessionUid));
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
      appState.captureHistory.clear();
      appState.latestCaptureLabel = "";
      saveSession();
      renderSession();
      showToast("Cleared scan session");
    });
  }

  initTheme();
  loadSession();
  mountLiveCamera();
  wireEvents();
  renderSession();
  bootEngine();
}
