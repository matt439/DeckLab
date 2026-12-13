/* A physical scan session owns one camera and one modal. Each mode and audit target
 * keeps its own scan context, including pending photos, hand counts and undo history. */
"use strict";

// A target opens synchronously through the existing deck or storage scan constructor.
// Only the context constructed by that call joins the session.
let constructingScanCamera = null;

function openScanCamera({space, current, initialMode = "add", cv = null, initialAudit = null, onClosed}) {
  if (!current() || !state.profile || space !== ownSpace() ||
      !(canScanNewCopies(space) || canAuditCollection(space)) || (initialAudit && !canAuditCollection(space))) return null;
  const profile = state.profile, token = routeToken, hash = location.hash;
  if (cv && !cv.scannerCurrent) {
    const source = cv;
    cv = {...source, scannerCurrent: () => colActive(source) && profile === state.profile &&
      location.hash === hash && canScanNewCopies(space)};
  }
  const camera = createScannerCameraLease();
  const audioOwner = {};
  colScanAudioRetain(audioOwner);
  colScanAudioUnlock();
  const batches = new Map();
  let active, picker, generation = 0, waiting, closed = false, leaving = false, refreshCollection, importSheet;
  const here = () => !closed && profile === state.profile && token === routeToken && hash === location.hash &&
    space === ownSpace() && current() && (canScanNewCopies(space) || canAuditCollection(space));
  const session = {get active() { return active; }, get choosing() { return Boolean(picker || waiting); },
    acquireCamera: camera.acquire, here, permitted, selectAdd, chooseAudit, choose, hasOtherWork, discardBatch,
    attach, changed, importing, savedImport, leaveFor, reviewBox, restartSavedAudit,
    boxExtraLimit:(id, section) => batches.get(JSON.stringify(["box", id]))?.editor?.extraLimit(section),
    makeSheet: (title, opts) => shell.create(title, opts)};
  const shell = createCameraSessionSheet({onDismiss, onBatchClose, onClose});
  shell.native.dialog.classList.add("card-scan-sheet");

  function permitted(ctx) {
    if (!here()) return false;
    return ctx.neutral || (ctx.audit ? canAuditCollection(space) : canScanNewCopies(space)) && ctx.current();
  }
  function attached(ctx, allowReview = false) {
    return ctx === active && here() && !ctx.sheet.body.hidden &&
      !ctx.sheet.closed && !ctx.sheet.confirmingDiscard?.() && (allowReview || !ctx.auditReview) &&
      [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog;
  }
  function attachedAction(ctx) { return !document.hidden && attached(ctx); }
  function work(ctx) {
    if (ctx.saved) return false;
    if (ctx.boxReview) return true;
    return !ctx.neutral && !ctx.usedForBox && (ctx.pending.length || ctx.unsure.length || ctx.captureRead || ctx.live?.waiting() ||
      ctx.audit?.manualDescription?.());
  }
  function hasOtherWork() { return [...batches.values()].some(ctx => ctx !== active && work(ctx)); }
  function batchLabel(ctx) {
    if (!permitted(ctx)) return "Unavailable scan target";
    return ctx.audit?.sessionLabel || [ctx.audit?.deckTitle, ctx.audit?.title].filter(Boolean).join(" · ") || "Add new cards";
  }
  function discardBatch(ctx, opts = {}) {
    if (document.hidden || !attached(ctx, true) || picker || waiting) return;
    const scope = {
      title: opts.title || `Discard ${batchLabel(ctx)}?`,
      ...(opts.body ? {body: opts.body} : {}),
      ...(opts.retainLabel ? {retainLabel: opts.retainLabel} : {}),
      discardLabel: opts.discardLabel || (hasOtherWork() ? "Discard this batch" : "Discard batch"),
    };
    if (ctx.sheet.beforeDismiss?.(scope) !== false) ctx.sheet.close();
  }
  function removePicker() {
    if (!picker) return;
    picker.overlay.remove();
    picker.base.forEach(node => { node.inert = false; });
    picker = null;
  }
  function returnToBatch(ctx, mode = "add") {
    const button = ctx.targetButton || ctx.modeButtons?.querySelector(`[data-scan-mode="${mode}"]`);
    button?.focus({preventScroll:true});
    // An in-flight read can settle while the target picker has the focus.
    colScanPromptForCapture(ctx);
  }
  function cancel() {
    generation++;
    waiting = null;
    removePicker();
    if (!active || !here()) return;
    if (active.neutral) {
      if (canScanNewCopies(space)) selectAdd();
      else shell.native.close();
    } else returnToBatch(active, "audit");
  }
  function onDismiss() {
    if (!here()) return true;
    // Back from the import preview returns to the same camera batch. Keeping one
    // history entry also lets a successful save close both sheets in one step.
    if (importSheet?.dialog.open) { importSheet.dismiss(); return false; }
    if (picker || waiting) {
      if (active?.neutral) return true;
      cancel(); return false;
    }
    // An obsolete batch cannot present its own discard prompt. Ask from a
    // still-permitted batch before closing the user's unsaved work.
    if (!permitted(active)) {
      if (active.busy) return false;
      if (!restoreOtherBatch(active, false)) return true;
    }
    const scope = hasOtherWork() ? {
      title: "Discard all scan batches?", label: "Discard all batches",
      notice: "Closing clears unsaved cards and counts from " +
        [...batches.values()].filter(work).map(batchLabel).join(", ") + ".",
      discard: () => shell.native.close(),
    } : undefined;
    return active?.sheet.beforeDismiss?.(scope) !== false;
  }
  function onClose() {
    closed = true;
    generation++;
    waiting = null;
    removePicker();
    for (const ctx of batches.values()) shell.dispose(ctx.sheet);
    batches.clear();
    colScanAudioRelease(audioOwner);
    if (refreshCollection) queueMicrotask(refreshCollection);
    onClosed?.();
  }
  function onBatchClose(sheet) {
    const ctx = [...batches.values()].find(row => row.sheet === sheet);
    if (ctx === active && !leaving && here() && restoreOtherBatch(ctx)) return;
    shell.native.close();
  }
  function restoreOtherBatch(ctx, start = true) {
    const next = [...batches.values()].find(row => row !== ctx && work(row) && permitted(row));
    if (!next) return false;
    batches.delete(ctx.sessionKey);
    shell.dispose(ctx.sheet);
    activate(next, start && next.resumeCamera === true);
    return true;
  }
  function makeContext(key, open) {
    const previous = constructingScanCamera;
    constructingScanCamera = session;
    try {
      const ctx = open();
      if (ctx) { ctx.sessionKey = key; batches.set(key, ctx); }
      return ctx;
    } finally { constructingScanCamera = previous; }
  }
  function restartSavedAudit(open) {
    const previous = active;
    if (!previous?.saved || !attached(previous, true) || !permitted(previous) || previous.busy || document.hidden) return;
    const fresh = makeContext(previous.sessionKey, open);
    if (!fresh) return;
    activate(fresh);
    shell.dispose(previous.sheet);
  }
  function attach(ctx) {
    ctx.cameraSession = session;
    const mode = ctx.modeButtons = el("div", {class:"scan-mode-switch", role:"group", "aria-label":"Scan mode"});
    const addMode = canScanNewCopies(space), auditMode = canAuditCollection(space);
    function action(name, label, pressed, click) {
      return el("button", {type:"button", "data-scan-mode":name, "aria-pressed":String(pressed), text:label,
        onclick: () => { if (attachedAction(ctx) && !picker) click(); }});
    }
    const auditSelected = ctx.neutral ? initialMode === "audit" || !addMode : Boolean(ctx.audit);
    if (addMode) mode.append(action("add", "Add", !auditSelected, selectAdd));
    if (auditMode) mode.append(action("audit", "Audit", auditSelected, chooseAudit));
    if (ctx.audit && !ctx.neutral) {
      const label = ctx.audit.sessionLabel || [ctx.audit.deckTitle, ctx.audit.title].filter(Boolean).join(" · ");
      ctx.targetButton = el("button", {type:"button", class:"scan-target-button", "data-scan-target":"",
        text:label, "aria-label":"Change audit target, " + label,
        onclick: () => { if (attachedAction(ctx) && !picker) chooseAudit(); }});
    } else if (!ctx.neutral) {
      ctx.targetBadge = el("span", {class:"scan-target-badge", text:"Add to collection"});
    }
    ctx.modeFallback = el("div", {class:"scan-mode-fallback"});
    ctx.sheet.body.insertBefore(ctx.modeFallback, ctx.sheet.body.firstChild);
    positionControls(ctx);
  }
  function positionControls(ctx) {
    if (ctx.boxReview) return;
    const live = ctx.live?.active;
    const modeHost = live && ctx.live.modeSlot ? ctx.live.modeSlot : ctx.modeFallback;
    if (ctx.modeButtons.parentNode !== modeHost) modeHost.append(ctx.modeButtons);
    if (ctx.targetButton) {
      const targetHost = live && ctx.live.targetSlot ? ctx.live.targetSlot : ctx.modeFallback;
      if (ctx.targetButton.parentNode !== targetHost) targetHost.append(ctx.targetButton);
    } else if (ctx.targetBadge) {
      if (live && ctx.live.targetSlot) {
        if (ctx.targetBadge.parentNode !== ctx.live.targetSlot) ctx.live.targetSlot.append(ctx.targetBadge);
      } else ctx.targetBadge.remove();
    }
    ctx.modeFallback.hidden = Boolean(live || ctx.grid?.active || ctx.neutral);
  }
  function changed(ctx) {
    if (ctx !== active || !ctx.modeFallback) return;
    positionControls(ctx);
    if (waiting && !ctx.busy && !ctx.live?.waiting()) {
      const operation = waiting;
      queueMicrotask(() => { if (waiting === operation) transition(operation); });
    }
  }
  function activate(ctx, start = true) {
    active = ctx;
    shell.show(ctx.sheet);
    positionControls(ctx);
    if (ctx.pending && !ctx.auditReview) drawScanFoot(ctx);
    if (ctx.printingReview) colScanRunComparisons(ctx);
    if (start && permitted(ctx) && !document.hidden) ctx.live?.start(Boolean(ctx.resumeAfterCapture));
  }
  function transition(operation) {
    if (operation !== waiting || operation.id !== generation || !attached(active)) return;
    if (active.busy || active.live?.waiting()) return;
    let ctx = batches.get(operation.key);
    if (ctx && !permitted(ctx)) { problem("This scan target is no longer available."); return; }
    if (ctx) operation.refresh?.(ctx);
    if (!ctx) {
      try { ctx = makeContext(operation.key, operation.open); }
      catch (_) { problem("This scan target could not be opened. Choose it again."); return; }
    }
    if (!ctx) { problem("This scan target could not be opened. Choose it again."); return; }
    waiting = null;
    removePicker();
    if (ctx === active) { returnToBatch(ctx); return; }
    const previous = active;
    ctx.usedForBox = false;
    // Keep the same hardware through the synchronous handoff, including a pending permission prompt.
    const release = camera.hold();
    try {
      const wasRunning = Boolean(previous.live?.active);
      const cameraFailure = previous.neutral && previous.cameraFailed &&
        previous.live.element.querySelector(".col-scan-live-status")?.textContent;
      // The parked form keeps its typed name. Retire the old lookup so returning
      // to this batch cannot leave a spinner or accept its late response.
      if (previous.nameRequest != null && previous.nameRequest === previous.seq) {
        previous.seq++;
        previous.nameRequest = null;
        previous.lookingUpName = false;
        clear(previous.message);
      }
      previous.resumeCamera = wasRunning;
      previous.resumeAfterCapture = previous.live?.holdingCard;
      previous.live?.stop();
      activate(ctx, wasRunning || previous.boxReview || (previous.neutral === true && !previous.cameraFailed));
      if (cameraFailure && ctx.reads) colScanSay(ctx, "warn", cameraFailure);
      if (previous.neutral) { batches.delete(previous.sessionKey); shell.dispose(previous.sheet); }
    } finally { release(); }
  }
  // The full-box editor is another view in this session. Its detached controls
  // keep hand edits intact while a section scanner is on screen.
  function reviewBox(capture, deck, receive) {
    if (capture !== active || !capture.auditReview || !permitted(capture) || capture.busy || document.hidden ||
        capture.sheet.body.hidden || !capture.sheet.body.isConnected ||
        [...document.querySelectorAll("dialog[open]")].at(-1) !== capture.sheet.dialog) return;
    const key = JSON.stringify(["box", deck.id]);
    let box = batches.get(key);
    function retireUsed() {
      for (const [id, ctx] of batches) {
        if (ctx.usedForBox === key) { batches.delete(id); shell.dispose(ctx.sheet); }
      }
    }
    if (!box) {
      const label = deck.title + " · Review box";
      const sheet = shell.create(label, {onClose:retireUsed});
      box = {sheet, boxReview:true, sessionKey:key, audit:{sessionLabel:label}, current:() => ownBoxDeck(deck.id),
        busy:false, saved:false, boxSaved() { box.saved = true; retireUsed(); }};
      guardScanBatch(sheet, () => active === box && permitted(box), () => box.saved ? "" : "Closing clears this box count.",
        () => box.busy, () => "Return to review");
      batches.set(key, box);
    }
    capture.backFromAuditReport();
    capture.usedForBox = key;
    activate(box, false);
    receive(box);
  }
  function choose(descriptor) {
    if (!canAuditCollection(space) || !descriptor?.key || !descriptor.open) return;
    colScanAudioUnlock();
    schedule(descriptor);
  }
  function schedule(descriptor) {
    // A lookup may finish in a background tab. Keep the selected batch ready;
    // activate() starts a camera only while the document is visible.
    if (!attached(active)) return;
    waiting = {id:++generation, ...descriptor};
    active.feedback?.closeLatest(); // Release the selected copy so accepted reads can drain in this draft.
    if (active.busy || active.live?.waiting()) showWait("Finishing the cards already captured…");
    transition(waiting);
  }
  function showPanel() {
    if (picker) return picker.panel;
    const panel = el("section", {class:"scan-target-panel", role:"region", "aria-label":"Scan options"});
    const overlay = el("div", {class:"scan-target-overlay"}, panel);
    const inner = active.sheet.body.parentNode;
    const base = [...inner.children].filter(node => !node.inert);
    base.forEach(node => { node.inert = true; });
    inner.append(overlay);
    picker = {overlay, panel, base};
    return panel;
  }
  function showWait(message) {
    const panel = showPanel();
    clear(panel).append(el("p", {role:"status", text:message}),
      el("button", {class:"btn", type:"button", text:"Cancel", onclick:cancel}));
    panel.querySelector("button").focus({preventScroll:true});
  }
  function problem(message) {
    waiting = null;
    const panel = showPanel();
    const buttons = el("div", {class:"actions"},
      canScanNewCopies(space) ? el("button", {class:"btn", type:"button", text:"Try Add again", onclick:selectAdd}) : null,
      canAuditCollection(space) ? el("button", {class:"btn", type:"button", text:"Choose an audit", onclick:chooseAudit}) : null,
      el("button", {class:"btn", type:"button", text:"Close", onclick:() => active.neutral ? shell.native.close() : cancel()}));
    clear(panel).append(el("p", {role:"alert", text:message}), buttons);
    buttons.querySelector("button").focus({preventScroll:true});
  }
  function chooseAudit() {
    if (!attachedAction(active) || !canAuditCollection(space)) return;
    colScanAudioUnlock();
    const id = ++generation;
    waiting = null;
    const panel = showPanel();
    const owns = () => id === generation && picker?.panel === panel && attached(active);
    clear(panel);
    drawScannerAuditTargets(panel, {space, current:owns, cancel, choose:target => { if (owns()) choose(target); }});
  }
  async function selectAdd() {
    if (!attachedAction(active) || !canScanNewCopies(space)) return;
    colScanAudioUnlock();
    const id = ++generation;
    const owns = () => here() && id === generation && canScanNewCopies(space);
    waiting = null;
    if (active.sessionKey === "add") { removePicker(); returnToBatch(active); return; }
    if (!cv && !batches.has("add")) {
      if (!active.neutral) showWait("Opening your collection…");
      try {
        const loaded = await loadScannerAddView(space, owns);
        if (!owns()) return;
        if (!loaded) { problem("The collection is unavailable."); return; }
        cv = loaded;
      } catch (error) { if (owns()) problem(error?.message || "The collection could not be loaded."); return; }
    }
    if (owns()) schedule({key:"add", open:() => openScanSheet(cv)});
  }
  function importing(ctx, form) {
    importSheet = form.sheet;
    importSheet.dialog.addEventListener("close", () => {
      if (importSheet === form.sheet) importSheet = null;
    }, {once:true});
    form.openAudit = () => {
      if (form.busy || form.sheet.closed || !here()) return;
      form.sheet.close();
      if (!form.sheet.dialog.open && active === ctx) chooseAudit();
    };
  }
  function savedImport(ctx, refresh) {
    // An acquisition that successfully saved is never restored when returning from an audit.
    if (active !== ctx || !here()) return;
    refreshCollection = hasOtherWork() && ctx.cv.kind !== "scan" ? refresh : null;
    onBatchClose(ctx.sheet);
  }
  async function leaveFor(action) {
    const owner = active;
    const owns = () => here() && active === owner && !owner.sheet.closed &&
      [...document.querySelectorAll("dialog[open]")].at(-1) === owner.sheet.dialog;
    if (!owns()) return;
    if (hasOtherWork()) {
      const choice = await askCollectionChoice("Leave the scanner?", [
        "Leaving clears unsaved cards and counts from " +
          [...batches.values()].filter(ctx => ctx !== owner && work(ctx)).map(batchLabel).join(", ") + "."], [
        {text:"Stay here", value:"stay"}, {text:"Discard other batches and leave", value:"leave", kind:"discard"}]);
      if (choice !== "leave" || !owns()) return;
    }
    leaving = true;
    try { await action(); } finally { leaving = false; }
  }

  if (initialAudit) {
    const ctx = makeContext(initialAudit.sessionKey, () => openAuditScan(initialAudit));
    if (!ctx) { shell.native.close(); return null; }
    activate(ctx);
  } else if (initialMode !== "audit" && cv && canScanNewCopies(space)) {
    const ctx = makeContext("add", () => openScanSheet(cv));
    if (!ctx) { shell.native.close(); return null; }
    activate(ctx);
  } else {
    // The empty viewfinder never submits an image. Ask for the camera while loading
    // the collection or choosing an audit, and transfer it to the selected batch.
    const ctx = {neutral:true, sessionKey:"preview", current:here};
    const sheet = ctx.sheet = shell.create("Scan", {onClose:() => {
      ctx.live.stop(); ctx.live.debug?.discard(); ctx.feedback.close();
    }});
    ctx.feedback = colScanFeedback(false);
    ctx.live = colScanLive({isCurrent:() => active === ctx && here(), canScan:() => true, canCapture:() => false,
      captureWaitReason:() => initialMode === "audit" ? "Choose what to audit." : "Opening your collection…",
      onChange:() => { if (!ctx.live?.active) ctx.cameraFailed = true; changed(ctx); },
      feedback:ctx.feedback, acquireCamera:camera.acquire, scanMode:"preview", interrupted:() => {}});
    const inputs = el("div", {class:"col-scan-inputs"}, ctx.live.element);
    sheet.body.append(el("div", {class:"col-scan-workspace"}, inputs));
    batches.set(ctx.sessionKey, ctx);
    attach(ctx);
    activate(ctx);
    if (initialMode === "audit" || !canScanNewCopies(space)) chooseAudit();
    else selectAdd();
  }
  return session;
}
