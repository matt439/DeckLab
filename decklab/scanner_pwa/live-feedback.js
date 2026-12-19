/* Deck Lab Scanner — Live-camera tray feedback controller wired to camera/cues.js & camera/live.js. */

export function createPwaLiveFeedback({
  onUndo,
  onToggleFinish,
  onPickPrinting,
  onLeaveCopy,
  onDone,
  manaboxFinish,
  getLatestCaptureLabel,
}) {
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
    syncCorrectionControls(scan); syncUndoButton(getLatestCaptureLabel?.() || ""); syncLatestRow();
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
      syncUndoButton(getLatestCaptureLabel?.() || "");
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
