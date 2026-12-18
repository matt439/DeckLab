/* Deck Lab Scanner — Offline-capable zero-PC MTG printing & foil scanner PWA,
 * wiring Deck Lab's live camera engine (colScanLive) to the
 * 6-model local ONNX WASM 1T Web Worker, ManaBox CSV export, and Collection/Deck Audit. */

import {
  MANABOX_COLUMNS,
  escapeCsvCell,
  manaboxFinish,
  normalizeFinish,
  normalizeManaboxCondition,
} from "./audit-engine.js";
import {
  BATCH_PRESETS,
  buildBatchZipBundle,
  createBatchStore,
  cropCardAndFooterRgba,
  encodeRgbaToJpegBytes,
} from "./batch-export.js";

export { MANABOX_COLUMNS, escapeCsvCell, manaboxFinish, normalizeFinish };

const FINISH_CYCLE = ["nonfoil", "foil", "etched"];
const CONFIDENCE_RANK = { exact: 4, high: 3, review: 2, low: 1 };
const SESSION_STORAGE_KEY = "decklab-scanner-pwa-session-v1";
const BATCH_LABEL_STORAGE_KEY = "decklab-scanner-pwa-batch-label-v1";
const THEME_STORAGE_KEY = "decklab-scanner-pwa-theme-v1";
const MODE_STORAGE_KEY = "decklab-scanner-pwa-mode-v1";
const MAX_CAPTURE_SIDE = 2048;

export function exportManaboxCsv(items) {
  const lines = [MANABOX_COLUMNS.map(escapeCsvCell).join(",")];
  for (const item of items || []) {
    const qty = Math.max(1, parseInt(item.quantity ?? item.qty ?? 1, 10) || 1);
    const row = [
      String(item.name || "").trim(), String(item.set_code || item.set || "").trim().toUpperCase(),
      String(item.set_name || "").trim(), String(item.collector_number || item.number || "").trim(),
      manaboxFinish(item.finish ?? item.foil ?? "nonfoil"), String(item.rarity || "").trim().toLowerCase(),
      String(qty), String(item.manabox_id || "").trim(), String(item.scryfall_id || item.id || "").trim(),
      String(item.purchase_price || "").trim(), item.misprint ? "true" : "false", item.altered ? "true" : "false",
      normalizeManaboxCondition(item.condition),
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
    uid, name: scanItem.name, set: scanItem.set, set_name: scanItem.set_name,
    collector_number: scanItem.collector_number, finish: normalizeFinish(scanItem.finish),
    finishes: scanItem.finishes || ["nonfoil"], rarity: scanItem.rarity || "",
    scryfall_id: scanItem.scryfall_id || "", lang: scanItem.lang || "en",
    quantity: 1, candidates: scanItem.candidates || [],
  });
  return { session: next, activeId: uid, quantity: 1 };
}

export function cleanShareMime(mime) {
  return String(mime || "").split(";")[0].trim() || "text/plain";
}

/** Pick the stronger recognition result between a live presentation's primary and alternate stills. */
export function pickBetterScan(primary, alternate) {
  if (!primary) return alternate || null;
  if (!alternate) return primary;
  if (Boolean(primary.found) !== Boolean(alternate.found)) return primary.found ? primary : alternate;
  if (!primary.found) return primary;
  const pConf = CONFIDENCE_RANK[primary.confidence] || 0, aConf = CONFIDENCE_RANK[alternate.confidence] || 0;
  if (pConf !== aConf) return aConf > pConf ? alternate : primary;
  const pCtc = primary.evidence?.ctcAccepted ? 1 : 0, aCtc = alternate.evidence?.ctcAccepted ? 1 : 0;
  if (pCtc !== aCtc) return aCtc > pCtc ? alternate : primary;
  return Number(alternate.evidence?.artScore || 0) > Number(primary.evidence?.artScore || 0) ? alternate : primary;
}

export function requestShellRefresh(controller, { timeoutMs = 15000 } = {}) {
  if (!controller || typeof controller.postMessage !== "function") {
    return Promise.resolve({ ok: true, skipped: true });
  }
  if (typeof MessageChannel !== "function") {
    controller.postMessage({ type: "REFRESH_SHELL_CACHE" });
    return Promise.resolve({ ok: true, skipped: true });
  }
  return new Promise((resolve) => {
    const channel = new MessageChannel();
    let settled = false;
    const finish = (result) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      channel.port1.onmessage = null;
      channel.port1.close?.();
      resolve(result);
    };
    const timer = setTimeout(() => finish({ ok: false, timedOut: true, error: "Shell refresh timed out" }), timeoutMs);
    channel.port1.onmessage = (event) => {
      const data = event?.data || {};
      finish({ ...data, ok: Boolean(data.ok) });
    };
    try {
      controller.postMessage({ type: "REFRESH_SHELL_CACHE" }, [channel.port2]);
    } catch (err) {
      finish({ ok: false, error: String(err?.message || err) });
    }
  });
}

// --- Browser UI controller (guarded for Node.js module tests) --------------

if (typeof document !== "undefined") {
  const $ = (id) => document.getElementById(id);
  const ui = {
    enginePill: $("engine-pill"), themeToggle: $("theme-toggle"), modeScanBtn: $("mode-scan-btn"),
    modeAuditBtn: $("mode-audit-btn"), modeScanBadge: $("mode-scan-badge"), modeAuditBadge: $("mode-audit-badge"),
    bootBanner: $("boot-banner"), bootProgressBar: $("boot-progress-bar"), bootStatusText: $("boot-status-text"),
    scanWorkspace: $("scan-workspace"), scanLiveSlot: $("scan-live-slot"), liveSheet: $("live-sheet"),
    liveCameraMount: $("live-camera-mount"), cameraFileInput: $("camera-file-input"), libraryFileInput: $("library-file-input"),
    captureNote: $("capture-note"), previewPhoto: $("preview-photo"), resultConfidence: $("result-confidence"),
    resultEmpty: $("result-empty"), resultBody: $("result-body"), resultName: $("result-name"),
    resultPrinting: $("result-printing"), resultFinishBtn: $("result-finish-btn"), candidatesWrap: $("candidates-wrap"),
    resultCandidates: $("result-candidates"), sessionCard: $("session-card"), sessionSummary: $("session-summary"),
    exportBatchBtn: $("export-batch-btn"), batchLabelInput: $("batch-label-input"), batchLabelPresets: $("batch-label-presets"),
    exportCsvBtn: $("export-csv-btn"), copyCsvBtn: $("copy-csv-btn"), clearSessionBtn: $("clear-session-btn"),
    sessionEmpty: $("session-empty"), sessionList: $("session-list"), auditWorkspace: $("audit-workspace"),
    auditLiveHost: $("audit-live-host"), auditRoot: $("audit-root"), refreshCacheBtn: $("refresh-cache-btn"), toast: $("toast"),
  };

  const appState = {
    mode: "scan", worker: null, reqSeq: 1, pending: new Map(), engineReady: false, swReady: false, busy: false,
    decodeCanvas: document.createElement("canvas"), lastScan: null, activeSessionUid: null, session: [],
    batchStore: createBatchStore(), batchLabel: "",
    live: null, liveFeedback: null, captureHistory: new Map(), latestCaptureLabel: "",
    audit: null, activeAuditContainerId: null, activeAuditEntryId: null, lastCameraMode: "",
  };

  let toastTimer = null;
  const showToast = (msg) => {
    ui.toast.textContent = msg; ui.toast.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { ui.toast.hidden = true; }, 2600);
  };
  const storeGet = (k, fallback = null) => { try { return localStorage.getItem(k); } catch (_) { return fallback; } };
  const storeSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* ignore */ } };
  const totalSessionCopies = () => appState.session.reduce((acc, r) => acc + (r.quantity || 1), 0);
  const saveSession = () => storeSet(SESSION_STORAGE_KEY, JSON.stringify(appState.session));
  const cycleFinish = (cur) => FINISH_CYCLE[(FINISH_CYCLE.indexOf(normalizeFinish(cur)) + 1) % FINISH_CYCLE.length];
  const setEnginePill = (text, cls) => { ui.enginePill.textContent = text; ui.enginePill.className = `pill ${cls}`; };
  const syncReadyBadge = () => { if (appState.engineReady) setEnginePill(appState.swReady ? "Offline Ready" : "Ready", "pill-good"); };

  function initTheme() {
    const saved = storeGet(THEME_STORAGE_KEY);
    if (saved === "dark" || saved === "light") document.documentElement.dataset.theme = saved;
    ui.themeToggle.addEventListener("click", () => {
      const cur = document.documentElement.dataset.theme;
      const prefersDark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
      const next = cur === "dark" || (!cur && prefersDark) ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      storeSet(THEME_STORAGE_KEY, next);
    });
  }

  function initBatchControls() {
    appState.batchLabel = storeGet(BATCH_LABEL_STORAGE_KEY, "") || "";
    if (ui.batchLabelInput) {
      ui.batchLabelInput.value = appState.batchLabel;
      ui.batchLabelInput.addEventListener("input", () => {
        appState.batchLabel = ui.batchLabelInput.value.trim();
        storeSet(BATCH_LABEL_STORAGE_KEY, appState.batchLabel);
      });
    }
    if (ui.batchLabelPresets) {
      ui.batchLabelPresets.replaceChildren(...BATCH_PRESETS.map((p) => {
        const opt = document.createElement("option");
        opt.value = p;
        return opt;
      }));
    }
    appState.batchStore.init().then(() => renderSession());
  }

  function batchKeyOf(row) {
    return `${String(row?.set || "").toLowerCase()}:${String(row?.collector_number || "")}:${normalizeFinish(row?.finish)}:${String(row?.lang || "en").toLowerCase()}`;
  }

  function recordBatchCapture(scan, frame, sourceLabel = "") {
    const id = `b-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
    const found = Boolean(scan?.found);
    const entry = {
      id, capturedAt: new Date().toISOString(), source: String(sourceLabel || ""),
      found, confidence: found ? String(scan.confidence || "low") : "failed",
      name: found ? String(scan.name || "") : "", set: found ? String(scan.set || "").toLowerCase() : "",
      set_name: found ? String(scan.set_name || "") : "", collector_number: found ? String(scan.collector_number || "") : "",
      finish: found ? normalizeFinish(scan.finish) : "nonfoil", finishes: found ? (scan.finishes || ["nonfoil"]) : [],
      rarity: found ? String(scan.rarity || "").toLowerCase() : "", scryfall_id: found ? String(scan.scryfall_id || "") : "",
      lang: found ? String(scan.lang || "en").toLowerCase() : "en",
      candidates: found ? (scan.candidates || []) : [], evidence: scan?.evidence || null,
      reason: found ? "" : String(scan?.reason || "No card identified."), manual: false, userEdited: false,
    };
    const savePromise = (async () => {
      let cardJpeg = null, footerJpeg = null;
      if (frame?.rgba && frame.width && frame.height) {
        try {
          const crops = cropCardAndFooterRgba(frame.rgba, frame.width, frame.height, scan?.corners || null);
          if (crops.card) cardJpeg = await encodeRgbaToJpegBytes(crops.card.rgba, crops.card.width, crops.card.height, 0.78);
          if (crops.footer) footerJpeg = await encodeRgbaToJpegBytes(crops.footer.rgba, crops.footer.width, crops.footer.height, 0.85);
        } catch (_) { /* Keep metadata even if canvas JPEG encode fails. */ }
      }
      await appState.batchStore.add({ id, entry, cardJpeg, footerJpeg });
      renderSession();
    })();
    appState.batchStore.track(savePromise);
    return id;
  }

  function loadSession() {
    try { const parsed = JSON.parse(storeGet(SESSION_STORAGE_KEY, "[]") || "[]"); if (Array.isArray(parsed)) appState.session = parsed; }
    catch (_) { appState.session = []; }
  }

  function registerServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("./sw.js", { scope: "./" })
      .then(() => navigator.serviceWorker.ready)
      .then(() => { appState.swReady = true; syncReadyBadge(); })
      .catch(() => { /* Private browsing or unsupported SW still works online. */ });
  }

  function syncModeBadges() {
    const copies = totalSessionCopies();
    if (ui.modeScanBadge) { ui.modeScanBadge.textContent = copies > 0 ? String(copies) : ""; ui.modeScanBadge.hidden = copies <= 0; }
    const auditBadge = appState.audit?.getBadgeText?.() || "";
    if (ui.modeAuditBadge) { ui.modeAuditBadge.textContent = auditBadge; ui.modeAuditBadge.hidden = !auditBadge; }
  }

  function setMode(nextMode, { persist = true } = {}) {
    const mode = nextMode === "audit" ? "audit" : "scan";
    const changed = appState.mode !== mode;
    if (appState.live?.active && changed) appState.live.stop();
    appState.mode = mode;
    if (persist) storeSet(MODE_STORAGE_KEY, mode);
    const isAudit = mode === "audit";
    ui.modeScanBtn?.setAttribute("aria-selected", String(!isAudit));
    ui.modeAuditBtn?.setAttribute("aria-selected", String(isAudit));
    if (ui.scanWorkspace) ui.scanWorkspace.hidden = isAudit;
    if (ui.auditWorkspace) ui.auditWorkspace.hidden = !isAudit;
    const host = isAudit ? ui.auditLiveHost : ui.scanLiveSlot;
    if (host && ui.liveSheet && ui.liveSheet.parentNode !== host) host.append(ui.liveSheet);
    if (changed) {
      appState.latestCaptureLabel = "";
      appState.activeAuditEntryId = null;
      appState.liveFeedback?.resetForSession?.();
    }
    if (!isAudit) appState.live?.targetSlot?.replaceChildren?.();
    updateLiveCounts(); syncModeBadges();
  }

  function updateActionButtons() {
    const hasRows = appState.session.length > 0;
    const hasBatch = appState.batchStore.counts().total > 0;
    if (ui.exportBatchBtn) ui.exportBatchBtn.disabled = !(hasRows || hasBatch);
    ui.exportCsvBtn.disabled = ui.copyCsvBtn.disabled = !hasRows;
    ui.clearSessionBtn.disabled = !(hasRows || hasBatch);
    appState.live?.refresh?.(); updateLiveCounts(); syncModeBadges();
  }

  function updateLiveCounts(lastSettled = "") {
    const pending = appState.live ? appState.live.waiting(lastSettled) : 0;
    if (appState.mode === "audit" && appState.activeAuditContainerId && appState.audit) {
      const { counted, expected } = appState.audit.getActiveCounts(appState.activeAuditContainerId);
      appState.live?.setCount?.(counted, pending, { audit: true, expected });
      appState.liveFeedback?.updateDoneCount?.(counted, pending, { audit: true, expected });
      return;
    }
    const copies = totalSessionCopies();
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
        ui.bootProgressBar.style.width = `${Math.min(100, Math.round((msg.step / Math.max(1, msg.total)) * 100))}%`;
        ui.bootStatusText.textContent = `${msg.label} (${msg.step}/${msg.total})…`;
        return;
      }
      const waiter = appState.pending.get(msg.id);
      if (!waiter) return;
      appState.pending.delete(msg.id);
      if (msg.type === "error") waiter.reject(new Error(msg.message));
      else waiter.resolve(msg);
    };
    appState.worker.onerror = (err) => {
      setEnginePill("Error", "pill-crit");
      ui.bootStatusText.textContent = `Scanner worker failed: ${err.message || "unknown error"}`;
      for (const { reject } of appState.pending.values()) reject(new Error(err.message || "Worker error"));
      appState.pending.clear();
    };
  }

  async function bootEngine() {
    appState.engineReady = false; ui.bootBanner.hidden = false; updateActionButtons();
    setEnginePill("Loading…", "pill-warn"); ui.bootProgressBar.style.width = "4%";
    ui.bootStatusText.textContent = "Preparing on-device scanner (caches locally for offline use)…";
    spawnWorker();
    try {
      const res = await workerCall({ type: "init" });
      ui.bootProgressBar.style.width = "100%";
      if (res.ready) { appState.engineReady = true; syncReadyBadge(); ui.bootBanner.hidden = true; }
      else { setEnginePill("Unavailable", "pill-warn"); ui.bootStatusText.textContent = res.note || "Scanner models unavailable in this build."; }
    } catch (err) {
      setEnginePill("Load failed", "pill-crit");
      ui.bootStatusText.textContent = String(err.message || err);
    }
    updateActionButtons();
  }

  function renderLatestResult(scan) {
    appState.lastScan = scan;
    if (!scan || !scan.found) {
      ui.resultConfidence.textContent = scan ? "No match" : "Waiting";
      ui.resultConfidence.className = `pill ${scan ? "pill-warn" : "pill-muted"}`;
      ui.resultEmpty.hidden = false;
      ui.resultEmpty.textContent = (scan && scan.reason) || "Start the live camera or pick a photo to identify a card.";
      ui.resultBody.hidden = true;
      return;
    }
    ui.resultEmpty.hidden = true; ui.resultBody.hidden = false;
    const [confLabel, confCls] = ({ exact: ["Exact", "pill-good"], high: ["High", "pill-accent"] })[scan.confidence] || ["Check", "pill-warn"];
    ui.resultConfidence.textContent = confLabel; ui.resultConfidence.className = `pill ${confCls}`;
    ui.resultName.textContent = scan.name;
    ui.resultPrinting.textContent = `${scan.set.toUpperCase()} #${scan.collector_number} · ${scan.set_name} · ${(scan.lang || "en").toUpperCase()}`;
    const mbFin = manaboxFinish(scan.finish);
    ui.resultFinishBtn.textContent = mbFin; ui.resultFinishBtn.dataset.finish = mbFin;
    const cands = (scan.candidates || []).slice(0, 8);
    ui.candidatesWrap.hidden = cands.length <= 1;
    ui.resultCandidates.replaceChildren(...cands.map((cand) => window.el("button", {
      type: "button", class: `cand-btn${cand.set === scan.set && cand.collector_number === scan.collector_number ? " active" : ""}`,
      text: `${cand.set.toUpperCase()} #${cand.collector_number}`, title: `${cand.name} — ${cand.set_name}`,
      onclick: () => swapCandidateForUid(appState.activeSessionUid, cand),
    })));
  }

  function swapCandidateForUid(uid, cand) {
    if (!cand) return null;
    const patch = {
      name: cand.name, set: cand.set, set_name: cand.set_name,
      collector_number: cand.collector_number, scryfall_id: cand.scryfall_id, rarity: cand.rarity,
    };
    const row = appState.session.find((r) => r.uid === uid);
    if (row) {
      const oldKey = batchKeyOf(row);
      Object.assign(row, patch); if (cand.finishes) row.finishes = cand.finishes;
      appState.batchStore.updateByFilter((e) => e.found && batchKeyOf(e) === oldKey, { ...patch, userEdited: true });
      saveSession(); renderSession();
    }
    if (appState.lastScan?.found && uid === appState.activeSessionUid) {
      const updated = { ...appState.lastScan, ...patch, finishes: cand.finishes || appState.lastScan.finishes, lang: cand.lang || appState.lastScan.lang };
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
      const oldKey = batchKeyOf(row);
      row.finish = nextFin;
      appState.batchStore.updateByFilter((e) => e.found && batchKeyOf(e) === oldKey, { finish: nextFin, userEdited: true });
      saveSession(); renderSession();
    }
    if (appState.lastScan?.found && uid === appState.activeSessionUid) { appState.lastScan.finish = nextFin; renderLatestResult(appState.lastScan); }
    return nextFin;
  }

  function renderSession() {
    const el = window.el, totalCopies = totalSessionCopies();
    const bc = appState.batchStore.counts();
    const summaryBits = [`${totalCopies} card${totalCopies === 1 ? "" : "s"}`, `${appState.session.length} unique`];
    if (bc.failed > 0) summaryBits.push(`${bc.failed} unread`);
    if (bc.crops > 0) summaryBits.push(`${bc.crops} crop${bc.crops === 1 ? "" : "s"}`);
    ui.sessionSummary.textContent = summaryBits.join(" · ");
    ui.sessionEmpty.hidden = appState.session.length > 0 || bc.total > 0;
    ui.sessionList.replaceChildren(...appState.session.map((row) => {
      const mbFin = manaboxFinish(row.finish);
      const subParts = [
        el("span", { text: `${row.set.toUpperCase()} #${row.collector_number} · ${row.set_name}` }),
        el("button", {
          type: "button", class: "finish-pill session-pill-sm", "data-finish": mbFin,
          text: mbFin, title: "Tap to toggle normal / foil / etched", onclick: () => toggleFinishForUid(row.uid),
        }),
      ];
      if (row.candidates?.length > 1) {
        const sel = el("select", {
          class: "select-sm session-select-sm", "aria-label": `Printing for ${row.name}`,
          onchange: () => { const p = row.candidates.find((c) => `${c.set}::${c.collector_number}` === sel.value); if (p) swapCandidateForUid(row.uid, p); },
        }, ...row.candidates.slice(0, 8).map((c) => el("option", {
          value: `${c.set}::${c.collector_number}`, text: `${c.set.toUpperCase()} #${c.collector_number}`,
          selected: c.set === row.set && c.collector_number === row.collector_number,
        })));
        sel.value = `${row.set}::${row.collector_number}`;
        subParts.push(sel);
      }
      const changeQty = (d) => {
        const key = batchKeyOf(row);
        if (d === 0 || (row.quantity || 1) + d <= 0) {
          appState.session = appState.session.filter((r) => r.uid !== row.uid);
          if (d === 0) appState.batchStore.removeAllMatching((e) => e.found && batchKeyOf(e) === key);
          else appState.batchStore.removeLastMatching((e) => e.found && batchKeyOf(e) === key);
        } else {
          row.quantity = (row.quantity || 1) + d;
          if (d > 0) {
            appState.batchStore.add({
              entry: {
                capturedAt: new Date().toISOString(), source: "Manual +1", found: true, confidence: "exact",
                name: row.name, set: row.set, set_name: row.set_name, collector_number: row.collector_number,
                finish: row.finish, finishes: row.finishes || ["nonfoil"], rarity: row.rarity || "",
                scryfall_id: row.scryfall_id || "", lang: row.lang || "en", candidates: [], evidence: null,
                reason: "", manual: true, userEdited: true,
              },
            });
          } else {
            appState.batchStore.removeLastMatching((e) => e.found && batchKeyOf(e) === key);
          }
        }
        saveSession(); renderSession();
      };
      return el("li", { class: "session-item" },
        el("div", { class: "session-meta" }, el("div", { class: "session-title", text: row.name }), el("div", { class: "session-sub" }, ...subParts)),
        el("div", { class: "session-ctrl" },
          el("button", { type: "button", class: "qty-btn", text: "−", "aria-label": `Decrease quantity of ${row.name}`, onclick: () => changeQty(-1) }),
          el("span", { class: "qty-num", text: String(row.quantity || 1) }),
          el("button", { type: "button", class: "qty-btn", text: "+", "aria-label": `Increase quantity of ${row.name}`, onclick: () => changeQty(1) }),
          el("button", { type: "button", class: "qty-btn", text: "×", "aria-label": `Remove ${row.name}`, onclick: () => changeQty(0) }),
        ),
      );
    }));
    updateActionButtons();
  }

  async function decodeBlobToRgba(blobOrFile, { preview = false } = {}) {
    let source = null, sw = 0, sh = 0;
    if (typeof createImageBitmap === "function") {
      try { source = await createImageBitmap(blobOrFile, { imageOrientation: "from-image" }); sw = source.width; sh = source.height; }
      catch (_) { source = null; }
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
      } finally { URL.revokeObjectURL(url); }
    }
    try {
      const scale = Math.min(1, MAX_CAPTURE_SIDE / Math.max(sw, sh));
      const cw = Math.max(1, Math.round(sw * scale)), ch = Math.max(1, Math.round(sh * scale));
      appState.decodeCanvas.width = cw; appState.decodeCanvas.height = ch;
      const ctx = appState.decodeCanvas.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(source, 0, 0, cw, ch);
      return {
        rgba: new Uint8Array(ctx.getImageData(0, 0, cw, ch).data), width: cw, height: ch,
        previewUrl: preview ? appState.decodeCanvas.toDataURL("image/jpeg", 0.82) : null,
      };
    } finally { source?.close?.(); }
  }

  async function runWorkerScan(rgba, width, height) {
    const copy = new Uint8Array(rgba);
    const res = await workerCall({ type: "scan", buffer: copy.buffer, width, height }, [copy.buffer]);
    return res.result;
  }

  async function runPhotoBatch(fileList, { preview = false, onProgress, onScan, onDone }) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    if (!appState.engineReady) { showToast("Scanner is still loading…"); return; }
    if (appState.live?.active) appState.live.stop();
    appState.busy = true; updateActionButtons();
    try {
      for (let i = 0; i < files.length; i++) {
        onProgress?.(`Scanning photo ${i + 1}/${files.length}: ${files[i].name}`);
        try {
          const decoded = await decodeBlobToRgba(files[i], { preview });
          if (preview && decoded.previewUrl) { ui.previewPhoto.src = decoded.previewUrl; ui.previewPhoto.hidden = false; }
          onScan?.(await runWorkerScan(decoded.rgba, decoded.width, decoded.height), files[i], null, decoded);
        } catch (err) {
          onScan?.(null, files[i], err);
          showToast(`Failed on ${files[i].name}: ${err.message || err}`);
        }
      }
      onDone?.(files.length);
    } finally { appState.busy = false; updateActionButtons(); }
  }

  function handlePhotoFiles(fileList) {
    return runPhotoBatch(fileList, {
      preview: true,
      onProgress: (msg) => { ui.captureNote.textContent = msg; },
      onScan: (scan, file, _err, decoded) => {
        if (!scan) return;
        recordBatchCapture(scan, decoded, file?.name || "Photo");
        if (scan.found) {
          const merged = mergeScanIntoSession(appState.session, scan);
          appState.session = merged.session; appState.activeSessionUid = merged.activeId;
          saveSession(); renderSession();
        }
        renderLatestResult(scan);
      },
      onDone: (n) => { ui.captureNote.textContent = `Processed ${n} photo${n === 1 ? "" : "s"}.`; },
    });
  }

  function handleAuditPhotoFiles(containerId, fileList) {
    if (!appState.audit) return;
    let recorded = 0, skipped = 0, missed = 0;
    return runPhotoBatch(fileList, {
      onProgress: (msg) => appState.audit.setPhotoNote(msg),
      onScan: (scan, file) => {
        if (scan?.found) {
          const res = appState.audit.recordScan(containerId, scan, { label: file.name });
          if (res?.skippedBasic) skipped++; else if (res?.entry) recorded++;
        } else { missed++; }
      },
      onDone: (n) => {
        const bits = [`${recorded} audited`];
        if (skipped) bits.push(`${skipped} basic${skipped === 1 ? "" : "s"} skipped`);
        if (missed) bits.push(`${missed} unreadable`);
        const summary = `Processed ${n} photo${n === 1 ? "" : "s"}: ${bits.join(" · ")}.`;
        appState.audit.setPhotoNote(summary); showToast(summary);
      },
    });
  }

  /** Obsidian live-camera tray feedback wired to camera/cues.js & camera/live.js. */
  function createPwaLiveFeedback({ onUndo, onToggleFinish, onPickPrinting, onLeaveCopy, onDone }) {
    const el = window.el;
    const latestState = el("small", { class: "col-scan-latest-state" });
    const latestName = el("strong", { class: "col-scan-latest-name" });
    const latestDetail = el("small", { class: "col-scan-latest-detail" });
    const qtyBadge = el("span", { class: "col-scan-qty-badge", hidden: true });
    const latestToggle = el("button", {
      type: "button", class: "col-scan-latest-toggle", hidden: true, "aria-expanded": "false",
      onclick: () => { if (!latestToggle.hidden) disclose(latestToggle.getAttribute("aria-expanded") !== "true"); },
    }, el("span", { class: "col-scan-latest-copy" }, latestState, latestName, latestDetail), qtyBadge);
    const latestReading = el("span", { class: "col-scan-latest-reading", hidden: true });
    const undoBtn = el("button", { type: "button", class: "btn col-scan-undo", hidden: true, text: "Undo", onclick: () => onUndo?.() });
    const latestRow = el("div", { class: "col-scan-latest-row", hidden: true }, latestReading, latestToggle, undoBtn);
    const finishBtn = el("button", { type: "button", class: "btn col-scan-finish", hidden: true, text: "Finish: normal", onclick: () => onToggleFinish?.() });
    const printingSelect = el("select", { class: "pwa-tray-printing", hidden: true, "aria-label": "Swap printing", onchange: () => onPickPrinting?.(printingSelect.value) });
    const removal = el("p", { class: "col-scan-removal", role: "status", hidden: true });
    const indicators = el("div", { class: "col-scan-indicators" }, latestRow, finishBtn, printingSelect, removal);
    const doneButton = el("button", { type: "button", class: "btn col-scan-tray-button", text: "Done", onclick: () => onDone?.() });

    const audioOwner = {}; window.colScanAudioRetain?.(audioOwner);
    const pendingReads = [];
    let liveCues = null, waitingResult = null;
    const fineDesktop = window.matchMedia?.("(hover: hover) and (pointer: fine)").matches
      && !window.matchMedia?.("(any-pointer: coarse)").matches;
    const isRecognized = (card) => Boolean(card && card.found !== false && card.name);
    const syncLatestRow = () => { latestRow.hidden = latestToggle.hidden && latestReading.hidden && undoBtn.hidden; };
    const shortTag = (src) => { const m = /^Live card (\d+)$/.exec(src || ""); return m ? `#${m[1]}` : (src || ""); };

    function syncReading() {
      if (!pendingReads.length) { latestReading.hidden = true; latestReading.textContent = ""; }
      else {
        const short = shortTag(pendingReads[pendingReads.length - 1]);
        latestReading.textContent = pendingReads.length > 1 ? `Reading ${short}… (${pendingReads.length} in flight)` : `Reading ${short}…`;
        latestReading.hidden = false;
      }
      syncLatestRow();
    }

    function dropPending(label) { const idx = pendingReads.indexOf(label); if (idx >= 0) { pendingReads.splice(idx, 1); syncReading(); } }

    function syncUndoButton(label) {
      if (!label) { undoBtn.hidden = true; syncLatestRow(); return; }
      const m = /^Live card (\d+)$/.exec(label);
      undoBtn.textContent = m ? `Undo #${m[1]}` : "Undo"; undoBtn.hidden = false;
      undoBtn.classList.toggle("col-scan-undo-queued", !latestToggle.hidden && label !== latestToggle.dataset.source);
      syncLatestRow();
    }

    function syncCorrectionControls(card) {
      if (!isRecognized(card)) { finishBtn.hidden = printingSelect.hidden = true; return; }
      finishBtn.textContent = `Finish: ${manaboxFinish(card.finish)} (tap to change)`; finishBtn.hidden = false;
      const cands = (card.candidates || []).slice(0, 8);
      printingSelect.replaceChildren(...cands.map((c) => {
        const opt = document.createElement("option");
        opt.value = `${c.set}::${c.collector_number}`;
        opt.textContent = `${c.set.toUpperCase()} #${c.collector_number} — ${c.set_name}`;
        if (c.set === card.set && c.collector_number === card.collector_number) opt.selected = true;
        return opt;
      }));
      printingSelect.hidden = cands.length <= 1;
    }

    function disclose(expanded) {
      const wasOpen = latestToggle.getAttribute("aria-expanded") === "true";
      indicators.classList.toggle("col-scan-show-corrections", expanded);
      latestToggle.setAttribute("aria-expanded", String(expanded));
      if (expanded) liveCues?.clearSnap();
      if (wasOpen && !expanded) {
        if (waitingResult) { const next = waitingResult; waitingResult = null; showResult(next); }
        Promise.resolve().then(() => onLeaveCopy?.());
      }
    }

    function showResult({ status, source, scan, quantity = 0, message = "", stateLabel = "", detailText = "" }) {
      removal.hidden = true;
      const numTag = shortTag(source);
      latestToggle.dataset.source = source || ""; latestToggle.hidden = false;
      latestState.textContent = stateLabel || (
        status === "added" ? `✓ Added ${numTag}`.trim() : status === "review" ? `? Check ${numTag}`.trim() : `! Failed ${numTag}`.trim()
      );
      if (isRecognized(scan)) {
        latestName.textContent = scan.name;
        latestDetail.textContent = detailText || `${scan.set.toUpperCase()} #${scan.collector_number} · ${manaboxFinish(scan.finish)}`;
      } else {
        latestName.textContent = message || "No card identified";
        latestDetail.textContent = "Try holding steady or adjusting light";
      }
      latestDetail.hidden = false;
      window.colScanUpdateQtyBadge?.(qtyBadge, quantity, quantity >= 2);
      const cue = status === "added" && quantity >= 2 ? "duplicate" : window.colScanNormalizeCue?.(status) || status;
      window.colScanSetData?.(latestRow, "state", status);
      window.colScanPulseElement?.(latestRow, cue);
      syncCorrectionControls(scan); syncUndoButton(appState.latestCaptureLabel); syncLatestRow();
    }

    return {
      indicators, doneButton, latestToggle,
      attachCues(next) { liveCues = next || null; },
      unlock() { return window.colScanAudioUnlock?.(); },
      closeLatest() { disclose(false); },
      resetForSession() {
        pendingReads.length = 0; waitingResult = null; latestToggle.hidden = true; delete latestToggle.dataset.source;
        removal.hidden = true; removal.textContent = ""; window.colScanUpdateQtyBadge?.(qtyBadge, 0);
        disclose(false); syncReading(); syncUndoButton("");
      },
      detected() {
        if (!fineDesktop && !document.hidden && typeof navigator.vibrate === "function" && window.colScanVibrateEnabled?.()) {
          try { navigator.vibrate(25); } catch (_) { /* ignore */ }
        }
      },
      ready() { liveCues?.clearSnap(); liveCues?.pulse("ready"); window.colScanAudioCue?.("ready"); },
      capture(label) {
        removal.hidden = true; if (label && !pendingReads.includes(label)) pendingReads.push(label);
        syncReading(); syncUndoButton(label);
        liveCues?.showSnap(window.colScanSnapText?.(label) || "✓ Captured");
        liveCues?.pulse("capture"); window.colScanAudioCue?.("capture");
      },
      notice(source, text) {
        if (source) dropPending(source);
        syncUndoButton(appState.latestCaptureLabel);
        removal.textContent = text; removal.hidden = false; syncLatestRow();
      },
      result(status, source, scan, quantity = 0, message = "", meta = null) {
        if (source) dropPending(source);
        const visualCue = status === "added" && quantity >= 2 ? "duplicate" : (window.colScanNormalizeCue?.(status) || status);
        if (status === "review" || status === "failed") liveCues?.clearSnap();
        if (status === "review" || status === "failed" || status === "added") liveCues?.pulse(visualCue);
        const payload = { status, source, scan, quantity, message, stateLabel: meta?.stateLabel || "", detailText: meta?.detailText || "" };
        if (latestToggle.getAttribute("aria-expanded") === "true" && latestToggle.dataset.source !== source) waitingResult = payload;
        else showResult(payload);
        window.colScanAudioCue?.(status);
      },
      removed(source, text) {
        if (source) dropPending(source);
        if (waitingResult?.source === source) waitingResult = null;
        if (latestToggle.dataset.source === source) {
          latestToggle.hidden = true; delete latestToggle.dataset.source;
          window.colScanUpdateQtyBadge?.(qtyBadge, 0); disclose(false);
        }
        syncUndoButton(""); removal.textContent = text; removal.hidden = false;
      },
      refreshLatestControls(card, auditMeta = null) {
        if (latestToggle.hidden || !isRecognized(card)) return;
        latestName.textContent = card.name;
        if (auditMeta) {
          latestState.textContent = auditMeta.stateLabel; latestDetail.textContent = auditMeta.detailText;
          window.colScanSetData?.(latestRow, "state", auditMeta.status);
          window.colScanPulseElement?.(latestRow, auditMeta.status);
        } else {
          latestDetail.textContent = `${card.set.toUpperCase()} #${card.collector_number} · ${manaboxFinish(card.finish)}`;
        }
        syncCorrectionControls(card);
      },
      updateDoneCount(copies, pending, opts = null) {
        if (opts?.audit) {
          doneButton.textContent = opts.expected > 0
            ? `Done · ${copies}/${opts.expected}` : (copies + pending > 0 ? `Done · ${copies + pending}` : "Done");
          return;
        }
        doneButton.textContent = copies + pending > 0 ? `Done · ${copies + pending}` : "Done";
      },
      dispose() { window.colScanAudioRelease?.(audioOwner); },
    };
  }

  function handleLiveUndo() {
    const label = appState.latestCaptureLabel;
    if (!label) return;
    const entry = appState.captureHistory.get(label);
    const finishUndo = (msg) => {
      appState.captureHistory.delete(label); appState.latestCaptureLabel = "";
      appState.liveFeedback?.removed(label, msg); updateLiveCounts();
    };
    if (appState.live?.withdraw?.(label)) { finishUndo(`${label} withdrawn.`); return; }
    if (entry?.mode === "audit" && entry.entryId && appState.audit) {
      appState.audit.undoScan(entry.containerId, entry.entryId);
      if (appState.activeAuditEntryId === entry.entryId) appState.activeAuditEntryId = null;
      finishUndo(`Removed ${entry.name || "card"} from audit.`);
      return;
    }
    if (entry?.batchEntryId) {
      appState.batchStore.remove(entry.batchEntryId).then(() => renderSession());
    }
    const row = entry?.uid ? appState.session.find((r) => r.uid === entry.uid) : null;
    if (row) {
      if ((row.quantity || 1) > 1) row.quantity--;
      else appState.session = appState.session.filter((r) => r.uid !== entry.uid);
      saveSession(); renderSession();
      finishUndo(`Removed ${row.name}.`);
      return;
    }
    finishUndo("Capture cleared.");
  }

  function startLiveAuditForContainer(containerId) {
    if (appState.live?.draining) {
      showToast("Finishing remaining scanned cards…");
      return;
    }
    const meta = appState.audit?.getContainerMeta(containerId);
    if (!meta) return;
    if (appState.mode !== "audit") setMode("audit");
    appState.activeAuditContainerId = containerId; appState.activeAuditEntryId = null; appState.latestCaptureLabel = "";
    appState.liveFeedback?.resetForSession?.();
    if (appState.live?.targetSlot) {
      appState.live.targetSlot.replaceChildren(
        window.el("span", { class: "scan-target-badge" },
          window.el("span", { class: "scan-target-badge-text", text: `${meta.type === "deck" ? "Deck" : "Binder"} · ${meta.name}` })),
      );
    }
    updateLiveCounts(); appState.live?.start?.();
  }

  function handleLiveScanResult(runMode, auditCid, label, scan, feedback, frame = null) {
    if (runMode === "audit" && auditCid && appState.audit) {
      if (!scan.found) {
        appState.captureHistory.set(label, { mode: "audit", containerId: auditCid, state: "failed" });
        feedback.result("failed", label, scan, 0, scan.reason || "No card identified.");
        return;
      }
      const res = appState.audit.recordScan(auditCid, scan, { label });
      if (res?.skippedBasic) {
        appState.captureHistory.set(label, { mode: "audit", containerId: auditCid, state: "skipped" });
        if (appState.latestCaptureLabel === label) appState.latestCaptureLabel = "";
        feedback.notice(label, `Skipped plain basic (${scan.name})`);
      } else if (res?.entry) {
        appState.activeAuditEntryId = res.entry.id;
        appState.captureHistory.set(label, { mode: "audit", containerId: auditCid, state: "recorded", entryId: res.entry.id, name: res.entry.name });
        const tray = appState.audit.describeEntryForTray(res.entry, label);
        feedback.result(tray.status, label, { ...res.entry, found: true }, 0, "", tray);
      }
      return;
    }
    const batchEntryId = recordBatchCapture(scan, frame, label);
    if (scan.found) {
      const merged = mergeScanIntoSession(appState.session, scan);
      appState.session = merged.session; appState.activeSessionUid = merged.activeId;
      appState.captureHistory.set(label, { mode: "scan", state: "added", uid: merged.activeId, batchEntryId });
      saveSession(); renderSession(); renderLatestResult(scan);
      feedback.result(scan.confidence === "low" ? "review" : "added", label, scan, merged.quantity);
    } else {
      appState.captureHistory.set(label, { mode: "scan", state: "failed", batchEntryId });
      renderLatestResult(scan);
      feedback.result("failed", label, scan, 0, scan.reason || "No card identified.");
    }
  }

  function mountLiveCamera() {
    if (typeof window.colScanLive !== "function" || !ui.liveCameraMount) return;
    const lease = typeof window.createScannerCameraLease === "function" ? window.createScannerCameraLease() : null;
    const applyAuditTrayEdit = (updated) => {
      if (!updated || !appState.audit) return;
      feedback.refreshLatestControls({ ...updated, found: true }, appState.audit.describeEntryForTray(updated, updated.label));
      updateLiveCounts();
    };
    const displayedCapture = () => {
      const src = feedback.latestToggle.dataset.source;
      return src ? appState.captureHistory.get(src) : null;
    };
    const feedback = createPwaLiveFeedback({
      onUndo: handleLiveUndo,
      onToggleFinish: () => {
        const shown = displayedCapture();
        if (shown?.mode === "audit" || (appState.mode === "audit" && !shown)) {
          const cid = shown?.containerId || appState.activeAuditContainerId;
          const entryId = shown?.entryId || appState.activeAuditEntryId;
          if (cid && entryId && appState.audit) applyAuditTrayEdit(appState.audit.cycleEntryFinish(cid, entryId));
          return;
        }
        const uid = shown?.uid || appState.activeSessionUid;
        if (toggleFinishForUid(uid)) {
          const card = appState.session.find((r) => r.uid === uid) || appState.lastScan;
          if (card) feedback.refreshLatestControls(card);
        }
      },
      onPickPrinting: (val) => {
        const shown = displayedCapture();
        if (shown?.mode === "audit" || (appState.mode === "audit" && !shown)) {
          const cid = shown?.containerId || appState.activeAuditContainerId;
          const entryId = shown?.entryId || appState.activeAuditEntryId;
          if (cid && entryId && appState.audit) applyAuditTrayEdit(appState.audit.swapEntryPrinting(cid, entryId, val));
          return;
        }
        const uid = shown?.uid || appState.activeSessionUid;
        const row = appState.session.find((r) => r.uid === uid);
        const updated = swapCandidateForUid(uid, row?.candidates?.find((c) => `${c.set}::${c.collector_number}` === val));
        if (updated) feedback.refreshLatestControls(updated);
      },
      onLeaveCopy: () => appState.live?.resumeReads?.(),
      onDone: () => appState.live?.finish?.(() => {
        if (appState.mode === "audit" && appState.activeAuditContainerId && appState.audit) appState.audit.openReview(appState.activeAuditContainerId);
        else ui.sessionCard?.scrollIntoView?.({ behavior: "smooth", block: "start" });
        return true;
      }),
    });
    appState.liveFeedback = feedback;

    const live = window.colScanLive({
      isCurrent: () => true, canScan: () => true,
      canCapture: (outstanding) => appState.engineReady && outstanding < 25,
      captureWaitReason: () => (!appState.engineReady ? "Loading scanner…" : ""),
      acquireCamera: lease?.acquire, feedback,
      onStart: () => {
        ui.previewPhoto.hidden = true;
        if (appState.lastCameraMode && appState.lastCameraMode !== appState.mode) feedback.resetForSession();
        appState.lastCameraMode = appState.mode;
        if (appState.mode === "scan") { live.targetSlot?.replaceChildren?.(); appState.activeAuditEntryId = null; }
        updateLiveCounts();
      },
      onBatchStopped: () => {
        if (appState.mode === "audit" && appState.activeAuditContainerId && appState.audit) {
          const { counted } = appState.audit.getActiveCounts(appState.activeAuditContainerId);
          if (counted > 0 || appState.audit.getActiveContainerId() === appState.activeAuditContainerId) {
            appState.audit.openReview(appState.activeAuditContainerId); return true;
          }
        }
        return false;
      },
      onChange: () => updateLiveCounts(),
      onCapture: (label) => {
        appState.latestCaptureLabel = label;
        appState.captureHistory.set(label, { mode: appState.mode, containerId: appState.activeAuditContainerId, state: "reading" });
        updateLiveCounts();
      },
      onSettled: (label) => updateLiveCounts(label),
      captureError: (label, msg) => {
        appState.captureHistory.set(label, { mode: appState.mode, state: "failed" });
        feedback.result("failed", label, null, 0, msg || "Could not encode frame.");
      },
      interrupted: (labels) => {
        for (const label of labels || []) {
          appState.captureHistory.delete(label);
          feedback.result("failed", label, null, 0, "Interrupted before reading finished.");
        }
      },
      submit: async (bestBlob, ownsRead, label, alternateBlob) => {
        if (!appState.engineReady) return "failed";
        const captured = appState.captureHistory.get(label);
        const runMode = captured?.mode || appState.mode;
        const auditCid = captured?.mode ? captured.containerId : appState.activeAuditContainerId;
        appState.busy = true; updateActionButtons();
        try {
          const best = await decodeBlobToRgba(bestBlob);
          if (!ownsRead()) return "aborted";
          let scan = await runWorkerScan(best.rgba, best.width, best.height);
          let winningFrame = best;
          if (ownsRead() && alternateBlob && (!scan.found || scan.confidence !== "exact")) {
            try {
              const alt = await decodeBlobToRgba(alternateBlob);
              if (!ownsRead()) return "aborted";
              const altScan = await runWorkerScan(alt.rgba, alt.width, alt.height);
              const picked = pickBetterScan(scan, altScan);
              if (picked === altScan) { scan = altScan; winningFrame = alt; }
            } catch (_) { /* Keep primary scan if alternate decode/inference fails. */ }
          }
          if (!ownsRead()) return "aborted";
          handleLiveScanResult(runMode, auditCid, label, scan, feedback, winningFrame);
          updateLiveCounts(label);
          return "ok";
        } catch (err) {
          if (ownsRead()) feedback.result("failed", label, null, 0, String(err?.message || err));
          return "failed";
        } finally { appState.busy = false; updateActionButtons(); }
      },
    });

    live.element.querySelector("video")?.setAttribute("webkit-playsinline", "");
    live.tray.append(feedback.indicators, feedback.doneButton);
    ui.liveCameraMount.replaceChildren(live.element);
    appState.live = live; updateLiveCounts();
  }

  async function shareOrDownloadFile(content, filename, mime = "text/csv;charset=utf-8", title = "Deck Lab Scanner") {
    const blob = new Blob([content], { type: mime });
    const shareMime = cleanShareMime(mime);
    try {
      if (typeof File === "function" && typeof navigator.share === "function" && typeof navigator.canShare === "function") {
        const file = new File([blob], filename, { type: shareMime });
        if (navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], title }); showToast(`Shared ${filename}`); return; }
      }
    } catch (err) { if (err?.name === "AbortError") return; }
    const url = URL.createObjectURL(blob);
    const a = Object.assign(document.createElement("a"), { href: url, download: filename });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    showToast(`Downloaded ${filename}`);
  }

  async function copyText(text, okMsg = "Copied to clipboard") {
    try { await navigator.clipboard.writeText(text); showToast(okMsg); }
    catch (_) { showToast("Clipboard unavailable — use Share / Export"); }
  }

  async function initAuditModule() {
    if (!ui.auditRoot) return;
    try {
      const mod = await import("./audit-ui.js");
      appState.audit = mod.createAuditController({
        root: ui.auditRoot, onStartLiveAudit: startLiveAuditForContainer, onScanPhotos: handleAuditPhotoFiles,
        onStateChange: () => { syncModeBadges(); updateLiveCounts(); }, showToast, shareOrDownloadFile, copyText,
      });
      syncModeBadges();
      if (storeGet(MODE_STORAGE_KEY) === "audit" && appState.audit.hasLoadedCsv()) setMode("audit", { persist: false });
    } catch (err) { ui.auditRoot.textContent = `Audit module unavailable: ${err?.message || err}`; }
  }

  function wireEvents() {
    ui.modeScanBtn?.addEventListener("click", () => setMode("scan"));
    ui.modeAuditBtn?.addEventListener("click", () => setMode("audit"));
    ui.refreshCacheBtn?.addEventListener("click", async () => {
      ui.refreshCacheBtn.disabled = true;
      try {
        if (navigator.onLine === false) {
          showToast("Offline — kept existing cached scanner data.");
          return;
        }
        showToast("Refreshing offline scanner data…");
        const controller = navigator.serviceWorker?.controller || null;
        if (controller) {
          const shell = await requestShellRefresh(controller);
          if (!shell.ok && !shell.timedOut) {
            showToast("Offline — kept existing cached scanner data.");
            return;
          }
        }
        if (appState.worker) await workerCall({ type: "clear-cache" });
        await bootEngine();
      } catch (err) {
        showToast(`Refresh failed: ${err.message || err}`);
      } finally {
        ui.refreshCacheBtn.disabled = false;
      }
    });
    ui.cameraFileInput.addEventListener("change", (e) => { handlePhotoFiles(e.target.files); e.target.value = ""; });
    ui.libraryFileInput.addEventListener("change", (e) => { handlePhotoFiles(e.target.files); e.target.value = ""; });
    ui.resultFinishBtn.addEventListener("click", () => toggleFinishForUid(appState.activeSessionUid));
    ui.exportBatchBtn?.addEventListener("click", async () => {
      ui.exportBatchBtn.disabled = true;
      try {
        await appState.batchStore.flush();
        const records = appState.batchStore.list();
        const entries = records.length
          ? records.map((r) => r.entry)
          : appState.session.flatMap((row) => Array.from({ length: row.quantity || 1 }, () => ({
            found: true, confidence: "exact", name: row.name, set: row.set, set_name: row.set_name,
            collector_number: row.collector_number, finish: row.finish, finishes: row.finishes || ["nonfoil"],
            rarity: row.rarity || "", scryfall_id: row.scryfall_id || "", lang: row.lang || "en",
            candidates: row.candidates || [], evidence: null, reason: "", manual: false, userEdited: false,
          })));
        if (!entries.length) return;
        const cropsById = new Map(records.map((r) => [r.id, { cardJpeg: r.cardJpeg, footerJpeg: r.footerJpeg }]));
        const label = ui.batchLabelInput ? ui.batchLabelInput.value.trim() : appState.batchLabel;
        const { filename, bytes } = buildBatchZipBundle(entries, cropsById, { label });
        await shareOrDownloadFile(bytes, filename, "application/zip", "Deck Lab Audit Batch");
      } catch (err) {
        showToast(`Batch export failed: ${err?.message || err}`);
      } finally {
        updateActionButtons();
      }
    });
    ui.exportCsvBtn.addEventListener("click", () => {
      if (!appState.session.length) return;
      shareOrDownloadFile(exportManaboxCsv(appState.session), `decklab-scan-${new Date().toISOString().slice(0, 10)}.csv`,
        "text/csv;charset=utf-8", "Deck Lab Scanner (ManaBox CSV)");
    });
    ui.copyCsvBtn.addEventListener("click", () => {
      if (appState.session.length) copyText(exportManaboxCsv(appState.session), "Copied ManaBox CSV to clipboard");
    });
    ui.clearSessionBtn.addEventListener("click", () => {
      appState.session = []; appState.activeSessionUid = null; appState.captureHistory.clear(); appState.latestCaptureLabel = "";
      appState.batchStore.clear().then(() => renderSession());
      saveSession(); renderSession(); showToast("Cleared scan session");
    });
  }

  initTheme(); loadSession(); initBatchControls(); mountLiveCamera(); wireEvents();
  renderSession(); initAuditModule(); registerServiceWorker(); bootEngine();
}
