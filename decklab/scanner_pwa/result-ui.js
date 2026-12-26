/* Latest-scan result inspector, batch capture recording, and live/photo outcome
 * routing extracted from app.js for headroom. Pure ES module, Node-importable. */

import { normalizeFinish } from "./audit-engine.js";
import {
  BATCH_PRESETS,
  cropCardAndFooterRgba,
  encodeRgbaToJpegBytes,
} from "./batch-export.js";
import { mergeScanIntoSession } from "./session-ui.js";

const BATCH_LABEL_STORAGE_KEY = "decklab-scanner-pwa-batch-label-v1";
const MAX_CAPTURE_SIDE = 2048;

export function batchKeyOf(row) {
  return `${String(row?.set || "").toLowerCase()}:${String(row?.collector_number || "")}:${normalizeFinish(row?.finish)}:${String(row?.lang || "en").toLowerCase()}`;
}

export function formatUnmarkedBadge(scan) {
  if (scan?.setStates?.symbol === "absent") return "Unmarked edition";
  return "";
}

export function createResultInspector({
  ui,
  appState,
  storeGet,
  storeSet,
  saveSession,
  renderSession,
  renderLatestResult,
  updateActionButtons,
  updateLiveCounts,
  workerCall,
  showToast,
}) {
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
    const gen = appState.sessionGen || 0;
    appState.batchStore.add({ id, entry, cardJpeg: null, footerJpeg: null });
    if (frame?.rgba && frame.width && frame.height) {
      const savePromise = (async () => {
        let cardJpeg = null, footerJpeg = null;
        try {
          const crops = cropCardAndFooterRgba(frame.rgba, frame.width, frame.height, scan?.corners || null);
          if (crops.card) cardJpeg = await encodeRgbaToJpegBytes(crops.card.rgba, crops.card.width, crops.card.height, 0.78);
          if (crops.footer) footerJpeg = await encodeRgbaToJpegBytes(crops.footer.rgba, crops.footer.width, crops.footer.height, 0.85);
        } catch (_) { /* Keep metadata even if canvas JPEG encode fails. */ }
        if ((appState.sessionGen || 0) !== gen) return;
        await appState.batchStore.setCrops?.(id, cardJpeg, footerJpeg);
        renderSession();
      })();
      appState.batchStore.track(savePromise);
    }
    return id;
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
    if (!files.length || appState.busy) return;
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
    if (entry?.batchEntryId) appState.batchStore.remove(entry.batchEntryId).then(() => renderSession());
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
      feedback.result(scan.confidence === "low" || scan.confidence === "review" ? "review" : "added", label, scan, merged.quantity);
    } else {
      appState.captureHistory.set(label, { mode: "scan", state: "failed", batchEntryId });
      renderLatestResult(scan);
      feedback.result("failed", label, scan, 0, scan.reason || "No card identified.");
    }
  }

  return {
    initBatchControls,
    decodeBlobToRgba,
    runWorkerScan,
    handlePhotoFiles,
    handleAuditPhotoFiles,
    handleLiveUndo,
    handleLiveScanResult,
  };
}
