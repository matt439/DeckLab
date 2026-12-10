/* The Collection page's "Scan cards…" (E7-S32): photograph one card at a time with the phone's camera (the file
 * input's capture, which works on http and https alike), shrink the photo on a canvas to at most COL_SCAN_SIDE
 * pixels on its long side and send it as a JPEG to POST /api/collection/scan, which reads it on the PC and answers
 * the printings it may be (nothing is written). A card whose name and bottom line (set code and number) name one
 * printing goes straight onto the pending list (with the others offered instead); when only the name or only the
 * bottom line was read, or reprints share the number read, the visitor picks the printing, or types the card's
 * name and picks from its printings (/api/printings). Each pending card's printing can be changed there: a choice of
 * the printings the scan proposed for its name (or the typed name's), and "Other printings…", the shared printing picker
 * (cards-ui.js pickPrinting) for the card's others. Its copies, finish, condition and language can be changed too
 * (condition is never guessed; language is the one read off the card, else not recorded, never assumed English).
 * A change that makes two pending cards the same printing, finish, condition and language joins them. "Review" turns the list into a collection-columns CSV and hands it to the
 * Import cards sheet's preview (collection.js, previewImport), so the scan is added as an import is: previewed,
 * then one change with its raw import kept. Until it's imported the import sheet offers "Back to the scanned
 * list" (colScanBack), which reopens this sheet with the same pending cards. Unresolved photos can be compared
 * with printing references in the open sheet. Only reviewed card data enters the import. Shared with
 * collection.js (openScanSheet, colScanBack). When the view says this server can't read photos (its scan.available
 * is false: no OCR engine on the PC, collection.scan_flag), the sheet says so and offers only the typed name. */
"use strict";

const COL_SCAN_SIDE = 3000;             // preserve the small set and collector text on high-resolution cameras
const COL_SCAN_SMALL_SIDE = 2000;       // retry at the previous upload size when the JPEG exceeds 4 MiB
const COL_SCAN_QUALITY = 0.85;          // JPEG quality of the photo sent
const COL_SCAN_MAX = 4 * 1024 * 1024;   // bytes: the server's limit (collection_scan.MAX_PHOTO)
const COL_SCAN_CHOICES = 8;             // initial choices and retained proposals per unresolved photo
const COL_SCAN_VISIBLE_EDITIONS = 3;    // distinct editions before expanding a printing review
const COL_SCAN_UNSURE_MAX = 50;         // upper bound on unresolved presentations
const COL_AUDIT_UNLISTED_MAX = 2000;    // distinct unlisted printings and finishes in a storage audit
const COL_SCAN_OFF = "Photos can't be read on this server, so type each card's name instead.";

/** Optional batch intake sends each method to its existing editor or review. */
function openCollectionAddSheet(cv) {
  if (!colActive(cv) || cv.busy || !cv.editable || cv.unsupported) return null;
  const profile = state.profile, hash = location.hash;
  const current = () => state.profile === profile && location.hash === hash && colActive(cv)
    && !cv.busy && cv.editable && !cv.unsupported;
  const sheet = colOpenSheet("Add new cards", {wide: true});
  const choose = (text, help, open) => el("li", {},
    el("button", {type: "button", class: "btn", text, "aria-haspopup": "dialog", onclick: event => {
      if (sheet.closed || keyboardDialog() !== sheet.dialog || !current() || !event.currentTarget.isConnected) return;
      boxCollectionAfterSheet(sheet, current, () => open(cv));
    }}), el("span", {class: "lib-start-line", text: help}));
  sheet.body.append(
    el("p", {text: "Use this for newly acquired cards. Saving a batch adds copies to the collection."}),
    el("p", {}, el("a", {href: "#/audit?mode=audit", text: "Audit cards you already own"})),
    el("ul", {class: "lib-start-ways"},
      choose("Scan new copies", scanAvailable(cv.data)
        ? "Use a camera, image files or typed names. Check the printings and review the batch together."
        : "Photo reading is unavailable on this server. Type names and review the batch together.",
        view => openScanCamera({cv:view, space:view.space, current:() => colActive(view)})),
      choose("Import a list", "Preview a collection export, typed list or a saved pending batch.", openImportSheet),
      choose("Add a precon", "Check the published list against the precon you own before adding its cards.", openPreconSheet)));
  sheetActions(sheet, [{text: "Close", value: "cancel", onclick: () => sheet.close()}]);
  return sheet;
}

/** Whether the server can read photos: false only when a view says so (an older server's says nothing). */
function scanAvailable(data) {
  return !(data && data.scan && data.scan.available === false);
}

/** Confirm a user dismissal without replacing the scan form or losing its unsaved inputs. */
function guardScanBatch(sheet, here, describe, saving) {
  const route = location.hash, title = sheet.heading.textContent;
  const beforeDismiss = sheet.beforeDismiss;
  let question, buttons, previous, afterDiscard;
  sheet.confirmingDiscard = () => Boolean(question);
  function keep() {
    afterDiscard = null;
    if (!here() || location.hash !== route) { sheet.close(); return; }
    question.remove(); buttons.remove(); question = null;
    sheet.heading.textContent = title;
    sheet.body.hidden = sheet.foot.hidden = false;
    (previous && sheet.dialog.contains(previous) ? previous : sheet.dialog.querySelector(".sheet-close")).focus();
  }
  sheet.discardScanThen = callback => {
    if (!here() || location.hash !== route || saving?.() || question) return;
    if (!describe()) { sheet.close(); callback(); return; }
    afterDiscard = callback;
    sheet.dismiss();
  };
  sheet.beforeDismiss = (wholeBatchNotice = "") => {
    if (beforeDismiss?.() === false) return false;
    if (!here() || location.hash !== route) return true;
    if (saving?.()) return false;
    if (question) { keep(); return false; }
    const description = wholeBatchNotice || describe();
    if (!description) return true;
    previous = document.activeElement;
    sheet.heading.textContent = "Discard this batch?";
    sheet.body.hidden = sheet.foot.hidden = true;
    const note = el("p", {text: description});
    question = el("div", {class: "sheet-body"}, note);
    const retain = el("button", {type: "button", class: "btn btn-primary", text: "Keep scanning", onclick: keep});
    buttons = el("div", {class: "sheet-foot"}, retain,
      el("button", {type: "button", class: "btn btn-discard", text: "Discard batch", onclick: () => {
        // A photo may have finished while the question was open. Show the updated count first.
        const latest = here() && (wholeBatchNotice || describe());
        if (latest && latest !== note.textContent) { note.textContent = latest; retain.focus(); return; }
        const next = afterDiscard;
        afterDiscard = null;
        const active = here() && location.hash === route && !saving?.();
        sheet.close();
        if (active) next?.();
      }}));
    sheet.body.parentNode.append(question, buttons);
    retain.focus();
    return false;
  };
}

function scanBatchDescription(rows, label, unresolved = 0) {
  const count = rows.reduce((total, row) => total + row.quantity, 0);
  const parts = [count ? plural(count, label) : "", unresolved ? plural(unresolved, "unresolved photo") : ""].filter(Boolean);
  return parts.length ? `This batch contains ${parts.join(" and ")}. Discarding it clears the batch.` : "";
}

/** Open the sheet (where the visitor may change this collection), with the pending cards brought back from
 * the import sheet, if any. Returns its context, or null. */
function openScanSheet(cv, pending = [], scanStartedAt = Date.now()) {
  if (!colActive(cv) || cv.busy || !cv.editable || cv.unsupported) return null;
  return openCardScan(cv, null, pending, scanStartedAt);
}

/** A physical count belongs to the page that supplies its expectation and reviews its observations. */
function openAuditScan(target) {
  if (!state.profile || !target.current() || target.space !== ownSpace()) return null;
  if (target.sessionKey && !constructingScanCamera)
    return openScanCamera({space:target.space, current:target.sessionCurrent || target.current, initialAudit:target})?.active || null;
  return openCardScan(null, target, [], Date.now());
}

/** Reuse exact-printing lookup to identify the extras from a hand count. */
function openStorageAuditUnlisted({ space, rows, excludedNames, initial = [], current, finish }) {
  if (!state.profile || !current() || space !== ownSpace()) return null;
  const listed = new Set(rows.filter(row => !row.key?.startsWith("token-")).map(colKey));
  const excluded = new Set(excludedNames);
  const target = {
    title: "Identify unlisted printings", space, current, scan: { available: false },
    instructions: "Look up the exact printing and finish of each unlisted card. Count unidentified cards separately.",
    unlisted: { listed, excluded },
    finish(pending, _skipped, ctx) {
      if (!Number.isSafeInteger(pending.reduce((total, row) => total + row.quantity, 0))) {
        colScanSay(ctx, "warn", "The total is too large. Check the counts you entered.");
        return;
      }
      const result = pending.map(({ name, set, collector_number, finish, quantity, choices }) =>
        ({ name, set, collector_number, finish, quantity, choices }));
      ctx.afterClose = () => { if (ctx.current()) finish(result); };
      ctx.sheet.close();
    },
  };
  return openCardScan(null, target, initial.map(row => ({ ...row, condition: "", language: "" })), Date.now());
}

function openCardScan(cv, audit, pending, scanStartedAt) {
  const cameraSession = constructingScanCamera;
  const viewer = state.profile, token = routeToken, route = location.hash, space = audit ? audit.space : cv.space;
  const physicalAudit = audit && !audit.unlisted;
  const current = audit ? () => state.profile === viewer && routeToken === token && location.hash === route && audit.current()
    : () => colActive(cv) && cv.profile === viewer.id && cv.space === space && cv.editable && !cv.unsupported && !cv.busy;
  const sheet = (cameraSession ? cameraSession.makeSheet : colOpenSheet)(audit ? audit.title : "Scan new cards to add", { wide: true,
    onClose: () => {
      document.removeEventListener("visibilitychange", refreshOnReturn);
      window.removeEventListener("pagehide", forgetPhoto);
      colScanClearPhoto(ctx);
      ctx.retryCaptureSheet?.close();
      ctx.live?.debug?.discard(); ctx.captureRead?.controller.abort(); ctx.live?.stop(); ctx.grid?.stop(); ctx.feedback?.close();
      ctx.feedbackSize?.disconnect();
      ctx.afterClose?.();
    } });
  if (!audit?.unlisted) sheet.dialog.classList.add("card-scan-sheet");
  const id = (key) => `col-scan-${key}-${sheet.heading.id}`;
  const ctx = { cv, audit, current, sheet, pending: colScanCopy(pending), busy: false, picking: false, seq: 0, last: null,
    reads: scanAvailable(audit ? {scan: audit.scan} : cv.data), defaults: {condition: "", language: "", finish: ""},
    printingReview: (audit ? audit.scan : cv.data?.scan)?.printing_review === true,
    unsure: [], nextPhoto: 0, currentUnsure: null, resolving: null, skipped: 0, auditReview: false, nameOnly: audit?.mode === "deck",
    space, route, scanStartedAt, cameraSession };
  guardScanBatch(sheet, () => colScanHere(ctx), () => audit?.unlisted
    ? (JSON.stringify(ctx.pending) === JSON.stringify(pending) ? "" : "Discarding returns to your previous choice of unlisted printings.")
    : scanBatchDescription(ctx.pending, "card", ctx.unsure.length)
      || (ctx.skipped ? `Discarding this audit clears ${plural(ctx.skipped, "photo")} kept for review.` : audit?.manualDescription?.()));
  ctx.input = el("input", { id: id("photo"), type: "file", accept: "image/*", capture: "environment",
    class: "col-file col-scan-photo" });
  ctx.input.addEventListener("click", () => ctx.feedback?.unlock());
  ctx.input.addEventListener("change", () => {
    const file = ctx.input.files && ctx.input.files[0];
    if (file && colScanControlHere(ctx, ctx.input)) {
      ctx.feedback?.unlock();
      scanPhoto(ctx, file);
    }
  });
  ctx.name = el("input", { id: id("name"), type: "text", autocomplete: "off", spellcheck: "false",
    placeholder: "The card's exact name" });
  ctx.name.addEventListener("input", () => {
    if (!ctx.lookingUpName) return;
    ctx.seq++; ctx.lookingUpName = false;
    clear(ctx.result); clear(ctx.message);
  });
  ctx.name.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); findScanName(ctx); }
  });
  ctx.message = el("div", { class: "col-sheet-message", role: "status", "aria-live": "polite" });
  ctx.result = el("div", { class: "col-scan-result" });
  ctx.list = el("ul", { class: "col-scan-list col-scan-pending" });
  ctx.checkList = el("ul", { class: "col-scan-list col-scan-checks" });
  ctx.checkTitle = el("h3");
  ctx.checkCurrent = el("p", { class: "sub" });
  ctx.checks = el("section", { class: "col-scan-unsure", tabindex: "-1", hidden: true }, ctx.checkTitle, ctx.checkCurrent, ctx.checkList);
  if (ctx.reads) {
    const task = audit?.mode === "deck" ? ["Deck box audit", audit.deckTitle].filter(Boolean).join(" · ")
      : audit ? "Storage audit" : space === HOME_SPACE ? "Home collection" : colWhose(space);
    sheet.heading.parentNode.insertBefore(el("span", {class: "col-scan-task", text: task}), sheet.heading);
    ctx.feedback = colScanFeedback(Boolean(audit), (source, card, printing) => {
      // Corrections belong to the displayed result even while the next card is being read.
      ctx.finishCapture = audit && source && card && printing?.finish ? {source, card,
        printing: {set: printing.set, collector_number: printing.collector_number, finish: printing.finish}} : null;
      colScanDrawFinish(ctx);
      colScanShowCopies(ctx, source, card);
      if (ctx.live?.active) colScanShowLiveRetry(ctx);
    });
    if (typeof ResizeObserver === "function") {
      // A long diagnosis at large text sizes must scroll away to expose the camera and controls.
      const indicators = ctx.feedback.indicators;
      ctx.feedbackSize = new ResizeObserver(() => {
        indicators.classList.toggle("col-scan-pin", indicators.offsetHeight <= sheet.body.clientHeight / 2);
      });
      ctx.feedbackSize.observe(sheet.body);
      ctx.feedbackSize.observe(indicators);
    }
    ctx.feedbackSlot = el("div", {}, ctx.feedback.element);
    ctx.trayButton = el("button", {type: "button", class: "btn col-scan-tray-button", hidden: true,
      onclick: event => {
        if (colScanControlHere(ctx, event.currentTarget, true)) colScanOpenCameraReview(ctx);
      }});
    ctx.feedback.corrections.append(ctx.trayButton);
    ctx.captureIntro = el("p", { text: "Fill the frame with one upright card. Keep the set and number at the bottom in focus." });
    ctx.photoField = el("label", { class: physicalAudit ? "btn col-audit-photo" : "field col-file-field", for: ctx.input.id },
      el("span", {}, "Take a photo", el("span", {class: physicalAudit ? "sr-only" : null, text: " of a card"})), ctx.input);
    ctx.captureHint = el("p", {class: "sub col-scan-tally", hidden: true});
    ctx.feedback.indicators.insertBefore(ctx.captureHint, ctx.feedback.indicators.firstChild);
    ctx.live = colScanLive(colScanCaptureOptions(ctx, "grid"));
    ctx.grid = colScanGrid(colScanCaptureOptions(ctx, "live"));
    const beforeDismiss = sheet.beforeDismiss;
    sheet.beforeDismiss = (wholeBatchNotice = "") => {
      if (ctx.cancelInlineRetry) { ctx.cancelInlineRetry(); return false; }
      if (ctx.cameraReview?.panel) { colScanLeaveCameraReview(ctx); return false; }
      if (ctx.live.closeSettings()) return false;
      if (ctx.live.draining) return beforeDismiss(
        "Cards are still processing. Discarding this batch clears every captured card and unsaved count, including any result that finishes while you decide.");
      if (sheet.confirmingDiscard()) return beforeDismiss();
      if (ctx.live.finishQueued()) return false;
      ctx.live.stop();
      return beforeDismiss(wholeBatchNotice);
    };
    document.addEventListener("visibilitychange", refreshOnReturn);
    window.addEventListener("pagehide", forgetPhoto);
  }
  const typed = ctx.typed = el("div", { class: "col-scan-typed" },
    el("label", { class: "field", for: ctx.name.id }, el("span", { text: ctx.reads ? "Or type a card's name" : "Type a card's name" }), ctx.name),
    el("button", { type: "button", class: "btn", text: ctx.nameOnly ? "Find card" : "Find its printings",
      onclick: event => findScanName(ctx, event.currentTarget) }));
  ctx.purpose = audit ? el("p", {}, audit.instructions, audit.notice ? " " + audit.notice : "") : el("div", {class: "box box-warn"},
      el("p", {text: `Saving this batch increases quantities in ${colWhose(space)}, including printings you already own.`}),
      el("button", {type: "button", class: "btn", text: "Audit cards already recorded", onclick: event => {
        if (!colScanControlHere(ctx, event.currentTarget) || ctx.live?.active || ctx.grid?.active) return;
        if (cameraSession) cameraSession.chooseAudit();
        else sheet.discardScanThen(() => { location.hash = "#/audit?mode=audit"; });
      }}));
  const unavailable = !audit?.unlisted && !ctx.reads ? el("p", {class: "box box-warn col-scan-off", text: COL_SCAN_OFF}) : null;
  let inputs;
  if (physicalAudit) {
    const cues = ctx.feedback?.cueControls, tips = audit.tips || [];
    ctx.auditTips = (ctx.reads || tips.length) ? el("details", {class: "col-audit-tips"},
      el("summary", {text: cues ? "Camera feedback and scanning tips" : "Scanning tips"}),
      cues, ctx.captureIntro, tips.map(text => el("p", {text}))) : null;
    inputs = [sectionStackFinishField(ctx), ctx.reads ? el("div", {class: "col-audit-camera-actions"}, ctx.live.element, ctx.photoField) : null,
      ctx.feedbackSlot, ctx.reads ? colScanBatchTools(ctx, id) : null, ctx.message, ctx.result, typed, ctx.auditTips];
  } else {
    inputs = [ctx.captureIntro, ctx.live?.element, ctx.photoField, ctx.feedbackSlot, typed, ctx.message, ctx.result,
      audit ? null : colScanBatchTools(ctx, id)];
  }
  ctx.setLookup = !audit?.unlisted ? scanSetLookupControl({space, mode: audit ? "audit" : "collection",
    current: () => colScanVisible(ctx) && !ctx.live?.active && !ctx.grid?.active,
    label: "Identify a set without adding a card"}) : null;
  const capture = el("div", {class: "col-scan-inputs"}, ctx.purpose, unavailable, inputs, ctx.setLookup);
  ctx.correctionStatus = el("p", {class: "sub", role: "status", hidden: true});
  ctx.counted = el("div", {tabindex: "-1"},
    el("h3", { text: audit?.unlisted ? "Unlisted printings counted" : audit ? "Counted cards" : "To add" }),
    audit ? el("p", {class: "sub", text: audit.unlisted ? "Check the finish and number of copies for each printing."
      : "To replace a wrong card, choose Remove one copy. Scan the replacement, or use the name field with the camera stopped."
        + (ctx.nameOnly ? "" : " Choose the matching printing.")}) : null,
    ctx.correctionStatus, ctx.list);
  ctx.countsPanel = el("div", {class: "col-scan-counts"}, ctx.checks, ctx.counted);
  ctx.workspace = el("div", {class: "col-scan-workspace"}, capture, ctx.countsPanel);
  sheet.body.append(ctx.workspace);
  cameraSession?.attach(ctx);
  drawScanPending(ctx);
  return ctx;

  function refreshOnReturn() {
    if (document.hidden) { colScanLeaveCameraReview(ctx, false); forgetPhoto(); }
    if (!document.hidden && colScanHere(ctx) && !ctx.auditReview) drawScanUnsure(ctx);
  }
  function forgetPhoto() {
    if (ctx.captureRead) ctx.captureRead.forgetPhoto = true;
    if (ctx.captureRead?.previous) {
      ctx.captureRead.controller.abort();
      clear(ctx.message);
    }
    colScanClearPhoto(ctx);
  }
}

function colScanSay(ctx, kind, text) {
  clear(ctx.message);
  if (text) ctx.message.append(el("p", { class: `box box-${kind}`, role: kind === "info" ? null : "alert", text }));
}

function colScanHere(ctx, seq) {
  return !ctx.sheet.closed && (ctx.cameraSession ? ctx.cameraSession.active === ctx && ctx.cameraSession.permitted(ctx) : ctx.current())
    && (seq === undefined || seq === ctx.seq);
}

function colScanVisible(ctx) {
  // Only a stopped camera may finish its existing queue behind this sheet's own discard question.
  const bodyAvailable = !ctx.sheet.body.hidden || (ctx.live?.draining && ctx.sheet.confirmingDiscard?.());
  return colScanHere(ctx) && !ctx.auditReview && location.hash === ctx.route && !document.hidden && bodyAvailable
    && ctx.sheet.dialog.isConnected && [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog;
}

/** Check the original page both before uploading a crop and before showing its answer. */
function colScanCaptureOptions(ctx, other) {
  const isCurrent = () => colScanVisible(ctx) && (other === "grid" || !ctx.batchPanel?.hidden);
  const canRead = () => isCurrent() && !ctx.busy && !ctx.picking && !ctx[other]?.active && ctx.unsure.length < COL_SCAN_UNSURE_MAX;
  const canScan = () => canRead() && colScanCanHoldPhoto(ctx);
  const onChange = () => {
    if (ctx.captureRead && !ctx.captureRead.current()) ctx.captureRead.controller.abort();
    if (!ctx.live?.active) colScanLeaveCameraReview(ctx, false);
    if (colScanHere(ctx) && !ctx.auditReview) {
      if (!ctx.live?.active && !ctx.grid?.running && ctx.unsure.some(entry => entry.readFailed)) drawScanUnsure(ctx);
      else colScanPhotoDisabled(ctx);
      drawScanFoot(ctx);
    }
    ctx.cameraSession?.changed(ctx);
    colScanPromptForCapture(ctx);
  };
  const canCapture = (outstanding, reservedPhotoBytes) => isCurrent() && !ctx.cameraSession?.choosing && !ctx.picking && !ctx[other]?.active
    && (!ctx.busy || ctx.live?.active) && ctx.unsure.length + outstanding < COL_SCAN_UNSURE_MAX
    && colScanCanHoldPhoto(ctx, outstanding, reservedPhotoBytes);
  const captureWaitReason = (outstanding, reservedPhotoBytes) => ctx.cameraSession?.choosing
    ? "Capture paused while choosing a scan target." : colScanPhotoRoomHint(ctx, outstanding, reservedPhotoBytes);
  return {isCurrent, canScan, canCapture, captureWaitReason, onChange, onStart: onChange, feedback: ctx.feedback, audit: Boolean(ctx.audit), space: ctx.space,
    // Previously accepted images and deadlines still belong to this scan while its retry or printing dialog is open.
    recordingOwner: () => colScanHere(ctx) && location.hash === ctx.route,
    scanMode: ctx.audit?.mode || (ctx.audit ? "audit" : "intake"), acquireCamera:ctx.cameraSession?.acquireCamera,
    getStackFinish: () => ctx.stackFinish?.value || "",
    onCapture: source => { colScanRememberCapture(ctx, source); updateScanCount(ctx); },
    onSettled: source => colScanPromptForCapture(ctx, source),
    onBatchStopped: () => {
      if (!isCurrent() || (!ctx.unsure.length && !ctx.pending.length)) return false;
      // After a stack, keep every unresolved copy's photo and choices together in the list.
      if (ctx.currentUnsure) {
        ctx.currentUnsure = ctx.resolving = null;
        clear(ctx.result);
      }
      colScanShowLiveRetry(ctx, null);
      drawScanUnsure(ctx);
      const section = ctx.unsure.length ? ctx.checks : ctx.counted;
      section.focus({preventScroll: true});
      section.scrollIntoView({block: "start"});
      return true;
    },
    interrupted: (labels, finishes = []) => {
      if (!colScanHere(ctx) || ctx.auditReview || location.hash !== ctx.route) return;
      for (const [index, source] of labels.entries()) {
        if (source !== ctx.lastLiveSettled && !ctx.unsure.some(entry => entry.source === source)) {
          ctx.unsure.push({id: ++ctx.nextPhoto, source, message: "Camera interrupted. Identify this card or discard the capture.",
            stackFinish: finishes[index] || "", proposals: []});
          colScanRecordFirstRead(ctx, source, true);
        }
      }
      drawScanUnsure(ctx); drawScanFoot(ctx);
    },
    captureError: (label, message, stackFinish) => {
      if (isCurrent()) colScanLiveFailure(ctx, label, message || "The image could not be read.", null, stackFinish);
    },
    submit: (photo, current, sourceLabel, alternate = null, stackFinish) => {
      if (!canRead() || !current()) return Promise.resolve("failed");
      return colScanRead(ctx, () => photo, () => current() && isCurrent(), sourceLabel, "", alternate, null, stackFinish);
    }};
}

function colScanPhotoDisabled(ctx) {
  const live = ctx.live?.active, grid = ctx.grid?.active;
  if (ctx.setLookup) {
    ctx.setLookup.hidden = Boolean(live || grid);
    if (ctx.setLookup.hidden && ctx.setLookup.open) ctx.setLookup.open = false;
  }
  if (ctx.stackFinishField) {
    const slot = live ? ctx.live.settingsPanel : ctx.stackFinishSlot;
    if (ctx.stackFinishField.parentNode !== slot) slot.append(ctx.stackFinishField);
    ctx.stackFinishSlot.hidden = Boolean(live || grid);
    ctx.stackFinishField.hidden = Boolean(grid);
    ctx.stackFinish.disabled = Boolean(grid || (!live && ctx.busy));
  }
  ctx.input.disabled = Boolean(ctx.busy || live || grid || ctx.unsure.length >= COL_SCAN_UNSURE_MAX || !colScanCanHoldPhoto(ctx));
  if (ctx.batchToggle) ctx.batchToggle.disabled = Boolean(ctx.busy || ctx.picking || live || grid);
  if (!ctx.photoField) return;
  ctx.captureIntro.hidden = Boolean(live || grid);
  ctx.photoField.hidden = Boolean(live || grid);
  ctx.live.element.hidden = Boolean(grid);
  ctx.grid.element.hidden = Boolean(live);
  ctx.purpose.hidden = Boolean(live || grid);
  if (ctx.auditTips) {
    ctx.auditTips.hidden = Boolean(live || grid);
    const cues = ctx.feedback.cueControls, parent = live || grid ? ctx.feedback.element : ctx.auditTips;
    if (cues && cues.parentNode !== parent) parent.append(cues);
    ctx.batchToggle.hidden = Boolean(live);
  }
  const host = live ? ctx.live.settingsPanel : grid ? ctx.grid.element : ctx.feedbackSlot;
  if (ctx.feedback.element.parentNode !== host) host.append(ctx.feedback.element);
  const indicators = ctx.feedback.indicators;
  const slot = ctx.live.previewSlot;
  const tray = ctx.live.tray || slot.parentNode;
  if (live && indicators.parentNode !== tray) tray.insertBefore(indicators, tray.firstChild);
  if (!live && indicators.parentNode !== ctx.feedback.element) ctx.feedback.element.insertBefore(indicators, ctx.feedback.element.firstChild);
  colScanShowLiveRetry(ctx);
  ctx.counted.hidden = ctx.list.hidden = Boolean((live && !ctx.cameraReview?.batchPanel) || grid);
  if (!ctx.list.hidden && ctx.pendingRedraw) drawScanPending(ctx);
  ctx.live.refresh?.();
  ctx.grid.refresh?.();
}

function colScanControlHere(ctx, node, allowBusy = false) {
  if (!colScanHere(ctx) || ctx.cameraSession?.choosing || document.hidden || location.hash !== ctx.route || ctx.auditReview ||
      (ctx.busy && !allowBusy) || ctx.picking ||
      !node?.isConnected || !ctx.sheet.dialog.contains(node)
      || [...document.querySelectorAll("dialog[open]")].at(-1) !== ctx.sheet.dialog) return false;
  for (let parent = node; parent && parent !== ctx.sheet.dialog; parent = parent.parentNode) {
    if (parent.hidden || parent.getAttribute?.("aria-hidden") === "true") return false;
    const tag = (parent.tagName || parent.tag || "").toLowerCase();
    if (tag === "details" && !parent.open && parent.getAttribute("open") === null) return false;
  }
  return true;
}

/** Nothing is kept implicitly from a pending row or saved beyond this open sheet. */
function colScanDefaults(ctx, id) {
  const controls = ctx.defaultControls = {};
  const heading = el("summary", {text: "Keep settings for the next cards"});
  const field = (key, label, values) => {
    const input = controls[key] = el("select", {id: id(`keep-${key}`), "aria-label": `${label} for the next cards`},
      values.map(([value, words]) => el("option", {value, text: value ? words : "Don't keep a value"})));
    input.value = "";
    return el("label", {class: "field", for: input.id}, el("span", {text: label}), input);
  };
  const status = ctx.defaultsStatus = el("p", {class: "sub", role: "status", text: "No values kept. Existing cards stay as they are."});
  const keep = el("button", {type: "button", class: "btn", text: "Keep for the next cards", onclick: event => {
    if (!colScanControlHere(ctx, event.currentTarget)) return;
    const values = Object.fromEntries(Object.entries(controls).map(([key, input]) => [key, input.value]));
    if (!COL_CONDITIONS.some(([value]) => value === values.condition)
        || !COL_LANGUAGES.some(([value]) => value === values.language)
        || !["", ...Object.keys(COL_FINISH_WORDS)].includes(values.finish)) return;
    ctx.defaults = values;
    const names = [values.condition, values.language, COL_FINISH_WORDS[values.finish]].filter(Boolean);
    heading.textContent = names.length ? `Kept for the next cards: ${names.join(" · ")}` : "Keep settings for the next cards";
    status.textContent = names.length ? `Kept for cards added next in this sheet: ${names.join(" · ")}. Existing cards stay as they are.`
      : "No values kept. Existing cards stay as they are.";
  }});
  const clearKept = el("button", {type: "button", class: "btn btn-quiet", text: "Clear kept settings", onclick: event => {
    if (!colScanControlHere(ctx, event.currentTarget)) return;
    ctx.defaults = {condition: "", language: "", finish: ""};
    for (const input of Object.values(controls)) input.value = "";
    heading.textContent = "Keep settings for the next cards";
    status.textContent = "No values kept. Existing cards stay as they are.";
  }});
  return el("details", {class: "col-scan-defaults"}, heading,
    el("div", {class: "col-scan-default-fields"},
      field("condition", "Condition", COL_CONDITIONS.map(([value, , words]) => [value, words])),
      field("language", "Language", COL_LANGUAGES),
      field("finish", "Finish", [["", ""], ...Object.entries(COL_FINISH_WORDS)])),
    el("div", {class: "actions"}, keep, clearKept), status,
    el("p", {class: "sub", text: "A language read from a card wins over the kept language. A kept finish applies only when the chosen printing lists it. Reopening this sheet clears the kept settings."}));
}

/** Archive metadata, not photos. Each unresolved scan has one current set of choice controls. */
function drawScanUnsure(ctx) {
  colScanPhotoDisabled(ctx);
  ctx.checks.hidden = !ctx.unsure.length;
  ctx.checkTitle.textContent = `Check these (${ctx.unsure.length})`;
  const identity = ctx.nameOnly ? "card" : "printing";
  ctx.checkCurrent.textContent = ctx.currentUnsure ? `The current photo needs a ${identity} choice above.`
    : `Choose a ${identity} or find it by name.`;
  ctx.checkCurrent.textContent += ctx.audit ? " Keep unidentified cards for review. Exclude empty or duplicate captures."
    : " Identify or discard each photo before reviewing the batch.";
  if (!ctx.live?.active && !ctx.grid?.running) {
    const failed = ctx.unsure.filter(entry => entry.readFailed && ctx.reviewPhotos?.has(entry));
    if (failed.length > 1) ctx.checkCurrent.append(" ", colScanRecognizeButton(ctx, failed));
  }
  clear(ctx.checkList);
  for (const entry of ctx.unsure) {
    const current = ctx.currentUnsure === entry;
    const options = entry.needsFinish ? entry.proposals.filter(colScanStrong) : entry.proposals;
    const label = entry.source || `Photo ${entry.id}`;
    const reference = entry.source || `photo ${entry.id}`;
    const compare = !current && colScanCompareChoices(ctx, entry, ctx.reviewPhotos?.get(entry)?.name || entry.footer?.name);
    const find = el("button", {type: "button", class: "btn btn-quiet", text: "Find by name…", disabled: ctx.busy,
      "aria-label": `Find ${reference} by name`, onclick: event => {
        if (!colScanControlHere(ctx, event.currentTarget) || !ctx.unsure.includes(entry)) return;
        ctx.seq++; ctx.lookingUpName = false;
        ctx.live?.stop();
        ctx.currentUnsure = ctx.resolving = entry; ctx.last = null; clear(ctx.result);
        ctx.name.value = entry.proposals[0]?.name || "";
        ctx.result.append(el("p", {class: "sub", text: `Type the name for ${reference}, then choose the ${identity}.`}));
        drawScanUnsure(ctx); ctx.name.focus();
      }});
    ctx.checkList.append(el("li", {class: "col-scan-check", "data-scan-photo": String(entry.id)},
      el("p", {}, el("strong", {text: label}), ": ", entry.message),
      colScanPhotoActions(ctx, entry),
      ...(!current && (options.length || entry.footer?.name) ? colScanReviewChoices(ctx, options, false, entry.proposals, entry, "", compare ? [compare] : []) : [compare]),
      ctx.latestRetry === entry ? null : colScanRetryControls(ctx, entry),
      el("div", {class: "actions"}, find, colScanUnresolvedButton(ctx, entry, true),
        ctx.audit && !ctx.audit.unlisted && ctx.audit.mode !== "section" ? colScanUnresolvedButton(ctx, entry, false) : null)));
  }
}

function colScanCanvas(width, height, longSide) {
  const scale = Math.min(1, longSide / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  return canvas;
}

/** The photo as base64 JPEG bytes, respecting the camera's orientation metadata. */
async function colScanShrink(file) {
  let picture;
  try { picture = await createImageBitmap(file, { imageOrientation: "from-image" }); }
  catch (_) { throw new Error("That photo couldn't be opened. Take it again."); }
  const canvas = colScanCanvas(picture.width, picture.height, COL_SCAN_SIDE);
  try {
    canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
  } finally { picture.close(); }
  try { return await colScanEncodeCanvas(canvas); }
  finally { canvas.width = canvas.height = 1; }
}

async function colScanJpeg(canvas) {
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", COL_SCAN_QUALITY));
  if (!blob) throw new Error("That photo couldn't be made smaller to send. Take it again.");
  return blob;
}

async function colScanEncodeCanvas(canvas) {
  const {width, height} = canvas;
  let blob = await colScanJpeg(canvas);
  if (blob.size > COL_SCAN_MAX && Math.max(width, height) > COL_SCAN_SMALL_SIDE) {
    // The live camera may already be drawing the next card. Use the captured JPEG for this retry.
    const small = colScanCanvas(width, height, COL_SCAN_SMALL_SIDE);
    const still = await createImageBitmap(blob);
    try {
      small.getContext("2d").drawImage(still, 0, 0, small.width, small.height);
      blob = await colScanJpeg(small);
    } finally {
      still.close();
      small.width = small.height = 1;
    }
  }
  if (blob.size > COL_SCAN_MAX) throw new Error("That photo is still more than 4 MiB once made smaller. Take it again.");
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("That photo couldn't be read. Take it again."));
    reader.readAsDataURL(blob);
  });
  return url.slice(url.indexOf(",") + 1);
}

/** Send one photo and show what it was read as. */
async function scanPhoto(ctx, file) {
  if (ctx.live?.active || ctx.grid?.active || !ctx.reads || ctx.busy || !colScanVisible(ctx)) return;
  if (!colScanCanHoldPhoto(ctx)) { colScanSay(ctx, "warn", colScanPhotoRoomHint(ctx)); return; }
  let label = "";
  if (ctx.unsure.length < COL_SCAN_UNSURE_MAX) {
    ctx.photoCount = (ctx.photoCount || 0) + 1;
    label = "Photo " + ctx.photoCount;
    ctx.feedback.capture(label);
  }
  const result = await colScanRead(ctx, () => colScanShrink(file), () => ctx.audit ? colScanVisible(ctx) : colScanHere(ctx), "", label);
  if (label && colScanVisible(ctx) && !ctx.live?.active && !ctx.grid?.active)
    (ctx.result.querySelector(".col-scan-search-printings") || ctx.feedback.indicators).scrollIntoView({block: "nearest"});
  return result;
}

/** A captured live card has already moved. Preserve its place even if the read failed. */
function colScanLiveFailure(ctx, source, message, photo = null, stackFinish = ctx.stackFinish?.value || "") {
  ctx.lastLiveSettled = source;
  colScanRecordFirstRead(ctx, source, true);
  const entry = {id: ++ctx.nextPhoto, source, message, proposals: [], readFailed: true,
    stackFinish};
  ctx.unsure.push(entry);
  colScanHoldPhoto(ctx, entry, photo);
  if (ctx.audit || ctx.live?.canReview) colScanShowLiveRetry(ctx, entry);
  const retry = ctx.reviewPhotos?.has(entry) && (ctx.live?.canReview
    ? "Choose Identify card or Retry scan." : "Retry the saved photo in Check these.");
  ctx.feedback.result("failed", [source, message, retry].filter(Boolean).join(" · "), source);
  drawScanUnsure(ctx); drawScanFoot(ctx);
}

/** "Llanowar Elves (FDN 227 · Foil)". */
function colScanLabel(p, mode) {
  const treatment = (mode === "section" || p.explicitFinish) && p.finish === "nonfoil" ? " · " + COL_FINISH_WORDS.nonfoil : "";
  return p.set ? `${p.name} (${colPrinting(p)}${treatment})` : p.name;
}

function drawScanResult(ctx, answer, source = "", previous = null, photo = null,
    stackFinish = previous?.stackFinish ?? ctx.stackFinish?.value ?? "") {
  ctx.lookingUpName = false;
  ctx.currentUnsure = ctx.resolving = null;
  const assessment = colScanAssess(ctx, answer, stackFinish);
  const {printings, suggestion, message, needsFinish, sure: identified} = assessment;
  let candidates = previous && !identified && !needsFinish && answer.visual?.names?.length
    ? colScanMergeChoices(assessment.candidates, previous.proposals) : assessment.candidates;
  let sure = identified;
  const observed = answer.frame_conflict ? null : colScanFooterEvidence(answer, previous?.footer?.name);
  const footer = previous?.footer ? {...previous.footer, ...observed} : observed;
  if (!sure && !answer.frame_conflict) candidates = colScanRankFooter(candidates, footer);
  const proposals = candidates.slice(0, COL_SCAN_CHOICES).map(colScanProposal);
  const unmarkedRows = colScanUnmarkedRows(answer.unmarked_choices);
  const unmarked = unmarkedRows.length ? {unmarkedChoices: unmarkedRows.map(colScanProposal), symbolState: answer.symbol_state} : {};
  const marked = colScanMarkedFinish(answer.read);
  const agreedName = answer.frame_conflict && printings.some(p => (p.canonical_name || p.name) === answer.agreed_name) && answer.agreed_name;
  const makeEntry = message => ({id: previous?.id ?? ++ctx.nextPhoto, source, message,
    ...(answer.frame_conflict ? {frameConflict: true, agreedName} : {}),
    ...(answer.unread ? {readFailed: true} : {}), stackFinish, footer, needsFinish, proposals,
    foil: marked === "foil", ...(marked === "nonfoil" ? {nonfoil: true} : {}),
    ...(marked && answer.read.finish_confirmed === true ? {finish_confirmed: true, finishEdition: colScanFinishEdition(answer)} : {}),
    ...(answer.read?.foil_conflict ? {foil_conflict: true} : {}),
    ...unmarked,
    language: answer.read?.language_conflict ? "" : answer.read?.language || previous?.language || proposals.find(p => p.language)?.language || ""});
  const remember = entry => {
    if (!previous) colScanRecordFirstRead(ctx, source, true);
    if (previous) ctx.unsure.splice(ctx.unsure.indexOf(previous), 1, entry);
    else ctx.unsure.push(entry);
    ctx.currentUnsure = ctx.resolving = entry;
    return entry;
  };
  let unsure = sure ? null : remember(makeEntry(message));
  if (unsure) {
    colScanHoldPhoto(ctx, unsure, photo, answer.visual?.corners, previous);
    if (!ctx.nameOnly && !answer.frame_conflict && !needsFinish && answer.read?.name_exact)
      colScanQueueComparison(ctx, unsure, answer.read.name);
  }
  colScanShowLiveRetry(ctx, unsure);
  clear(ctx.result);
  if (!proposals.length) {
    colScanSay(ctx, "warn", answer.message || "The card couldn't be read.");
    if (unsure?.footer?.name && !ctx.nameOnly && !answer.frame_conflict) {
      const compare = colScanCompareChoices(ctx, unsure, unsure.footer.name);
      ctx.result.append(...colScanReviewChoices(ctx, [], false, [], unsure, source, compare ? [compare] : []));
      drawScanUnsure(ctx); drawScanFoot(ctx);
      return "review";
    }
    ctx.result.append(el("p", { class: "sub", text: ctx.audit ? "Retry this card in Check these, or find it by name."
      : "Type its name below, or take the photo again closer and sharper." }));
    if (!source) ctx.name.focus();
    drawScanUnsure(ctx); drawScanFoot(ctx);
    return "review";
  }
  ctx.last = sure ? addScanCard(ctx, proposals[0], proposals, null, source) : null;
  if (sure && !ctx.last) {
    sure = false;
    unsure = remember(makeEntry(ctx.audit ? "The count is too large. Check the copies counted."
      : "This printing is at the 999-copy limit. Review a smaller batch; this card is still pending."));
    colScanHoldPhoto(ctx, unsure, photo, answer.visual?.corners, previous);
  }
  if (sure) {
    if (!previous) colScanRecordFirstRead(ctx, source, false);
    if (previous) ctx.unsure.splice(ctx.unsure.indexOf(previous), 1);
    if (previous && !ctx.nameOnly) colScanClearPhoto(ctx, previous);
    ctx.lastLabel = colScanLabel(ctx.last, ctx.audit?.mode);
    if (ctx.nameOnly) ctx.lastLabel += suggestion ? " · " + colPrinting(suggestion.printing) : " · printing unread";
  }
  colScanSay(ctx, sure ? "info" : "warn", sure ? `${ctx.audit ? "Counted" : "Added"} ${ctx.lastLabel}.` : unsure?.message || message);
  const others = needsFinish ? candidates.filter(colScanStrong) : sure ? candidates.slice(1) : candidates;
  if (!previous) ctx.live?.debug?.choices(source, others.slice(0, COL_SCAN_CHOICES));
  drawScanUnsure(ctx); drawScanFoot(ctx);
  if (ctx.nameOnly && sure) {
    const retry = colScanTrackCopy(ctx, ctx.last, suggestion?.printing, source, footer, printings);
    if (retry) Object.assign(retry, unmarked);
    if (retry && answer.read?.finish_confirmed) retry.finishEdition = colScanFinishEdition(answer);
    if (retry && answer.read?.foil_conflict) retry.foil_conflict = true;
    colScanHoldPhoto(ctx, retry, photo, answer.visual?.corners, previous);
    ctx.result.append(colScanCorrectName(ctx, ctx.last, proposals[0], source, printings, retry));
    colScanShowLiveRetry(ctx, retry);
    if (retry) drawScanPending(ctx);
  }
  if (!others.length) return sure ? "added" : "review";
  const compareName = !answer.frame_conflict && footer?.name;
  const compare = !ctx.nameOnly && colScanCompareChoices(ctx, unsure, compareName);
  const prompt = el("p", { class: "sub", text: needsFinish ? "Choose its finish." :
    ctx.nameOnly || others.every(p => p.how === "illustration") ? "Choose the card name:" :
    sure ? "Not that one? Choose the printing instead:" : "Choose its printing:" });
  ctx.result.append(...colScanReviewChoices(ctx, others, sure, proposals, unsure, source, compare ? [compare, prompt] : [prompt]));
  return sure ? "added" : "review";
}

/** Expand the full set only on request, so heavily reprinted cards have a short initial list. */
function otherScanPrintings(draw, label = "Other printings…") {
  const more = el("details", {}, el("summary", {text: label}));
  more.addEventListener("toggle", () => {
    if (more.open && more.children.length === 1) more.append(draw());
  });
  return more;
}

/** A typed name: its printings (an exact name only), to choose from. */
async function findScanName(ctx, trigger = ctx.name, fromArt = false) {
  const name = ctx.name.value.trim();
  if (!colScanControlHere(ctx, trigger)) return;
  if (!name) {
    colScanSay(ctx, "warn", "Enter the card's name.");
    ctx.name.focus();
    return;
  }
  const restoreFocus = document.activeElement === trigger;
  if (!ctx.cameraReview?.panel) ctx.live?.stop();
  const seq = ++ctx.seq;
  ctx.nameRequest = seq;
  ctx.lookingUpName = true;
  const unsure = ctx.resolving && ctx.unsure.includes(ctx.resolving) ? ctx.resolving : null;
  ctx.currentUnsure = unsure;
  clear(ctx.result);
  drawScanUnsure(ctx);
  clear(ctx.message).append(loadingBox(`Finding ${name}…`));
  try {
    const answer = await api(`/api/printings?name=${encodeURIComponent(name)}`, {wakeHop: false});
    if (!colScanHere(ctx, seq) || ctx.name.value.trim() !== name) return;
    let printings = (answer.printings || []).filter((p) => (p.finishes || []).length).map((p) => ({ name: answer.name, canonical_name: answer.name,
      set: p.set, set_name: p.set_name, collector_number: p.collector_number, img_small: p.img_small, language: unsure?.language || "", finishes: [...p.finishes],
      ...(p.unmarked_candidate ? {unmarked_candidate: true} : {}),
      finish: p.finishes.includes("nonfoil") ? "nonfoil" : p.finishes[0] }));
    if (!printings.length) { colScanSay(ctx, "warn", `${answer.name} has no paper printing to ${ctx.audit ? "count" : "add"}.`); return; }
    printings = sectionScanFinishes(ctx, colSectionPrintingChoices(ctx, printings, answer.name),
      unsure, unsure ? unsure.stackFinish || "" : ctx.stackFinish?.value || "");
    if (ctx.audit?.unlisted) {
      const { listed, excluded } = ctx.audit.unlisted;
      if (excluded.has(answer.name)) {
        colScanSay(ctx, "warn", "Loose basic lands are outside this audit.");
        return;
      }
      printings = printings.map(printing => {
        const finishes = printing.finishes.filter(finish => Object.hasOwn(COL_FINISH_WORDS, finish) &&
          !listed.has(colKey({ ...printing, finish })));
        return { ...printing, finishes, finish: finishes[0] };
      }).filter(printing => printing.finishes.length);
      if (!printings.length) {
        colScanSay(ctx, "warn", `Use the listed counts for ${answer.name} in this section.`);
        return;
      }
    }
    colScanSay(ctx, "info", "");
    ctx.last = null;
    if (unsure) {
      if (!unsure.unmarkedChoices?.some(p => p.canonical_name === answer.name)) delete unsure.symbolState;
      unsure.unmarkedChoices = printings.filter(p => p.unmarked_candidate).map(colScanProposal);
    }
    if (ctx.nameOnly) {
      ctx.result.append(colScanChoices(ctx, [{name: answer.name}], false, [], unsure));
    } else if (ctx.cameraReview?.entry === unsure && unsure) {
      colScanQueueComparison(ctx, unsure, answer.name);
      ctx.cameraReview.panel.querySelector("h3").textContent = "Choose printing · " + (unsure.source || `Photo ${unsure.id}`);
      ctx.typed.hidden = true;
      ctx.cameraReview.changeName.hidden = false;
      colScanSay(ctx, "info", answer.name);
      ctx.result.append(colScanCameraPrintings(ctx, unsure, answer.name, colScanRankFooter(printings, unsure.footer)));
    } else {
      if (unsure) colScanQueueComparison(ctx, unsure, answer.name);
      const compare = colScanCompareChoices(ctx, unsure, answer.name, printings);
      printings = colScanRankFooter(printings, unsure?.footer);
      if (fromArt) printings = colScanVisualFinishes(printings);
      const prompt = el("p", { class: "sub", text: `Choose the printing of ${answer.name}:` });
      ctx.result.append(...colScanReviewChoices(ctx, printings, false, printings, unsure, "", compare ? [compare, prompt] : [prompt]));
    }
    ctx.name.value = "";
  } catch (error) {
    if (colScanHere(ctx, seq)) colScanSay(ctx, "warn", error.status === 404
      ? `There's no card named "${name}": check the spelling (the exact name, as printed).` : error.message);
  } finally {
    if (ctx.nameRequest === seq) ctx.nameRequest = null;
    const active = document.activeElement;
    if (restoreFocus && colScanHere(ctx, seq) && colScanVisible(ctx) &&
        (active === trigger || active === document.body || active === ctx.sheet.dialog)) {
      const next = ctx.result.querySelector(".col-scan-printing-tile") ||
        ctx.result.querySelector(".col-scan-search-printings") || ctx.result.querySelector(".col-scan-pick");
      if (next) next.focus();
      else if (!trigger.isConnected && !ctx.typed.hidden) ctx.name.focus();
    }
  }
}

/** Pending cards copied, each with its own printing choices (the import sheet keeps a copy to come back to). */
function colScanCopy(pending) {
  return pending.map((card) => ({ ...card, choices: (card.choices || []).map((c) => ({ ...c })) }));
}

/** Add printings to a pending card's printing choices, each printing once: only its own card's (a scan may
 * propose other cards' printings too), each with the copies listed of its own finish. */
function colScanAddChoices(card, printings) {
  for (const p of printings || []) {
    if (!p || !p.set || (p.name || card.name) !== card.name) continue;
    const finishes = Array.isArray(p.finishes) && p.finishes.length ? [...p.finishes] : null;
    const existing = card.choices.find(c => c.set === p.set && c.collector_number === p.collector_number);
    if (existing) {
      if (finishes && (!existing.finishes?.length || (existing.recordedFinishesOnly && !p.recordedFinishesOnly))) {
        existing.finishes = finishes;
        if (!p.recordedFinishesOnly) delete existing.recordedFinishesOnly;
      }
      continue;
    }
    card.choices.push({ name: card.name, ...(p.canonical_name ? {canonical_name: p.canonical_name} : {}),
      ...(p.recordedFinishesOnly ? {recordedFinishesOnly: true} : {}),
      set: p.set, collector_number: p.collector_number, set_name: p.set_name || "",
      finish: p.finish || "nonfoil", finishes, owned: p.owned || 0 });
  }
}

/** Another pending card of the same printing, finish, condition and language as card, if any. */
function colScanSame(ctx, card) {
  if (ctx.nameOnly) return ctx.pending.find(c => c !== card && c.name === card.name) || null;
  return ctx.pending.find((c) => c !== card && c.set === card.set && c.collector_number === card.collector_number
    && c.finish === card.finish && c.condition === card.condition && c.language === card.language) || null;
}

/** Put a card on the pending list (one more copy when that printing, finish, condition and language is there),
 * with choices (the printings offered with it) as its printing choices. */
function addScanCard(ctx, p, choices = [p], replaced = null, source = "") {
  const kept = ctx.defaults || {};
  const finish = !p.explicitFinish && kept.finish && Array.isArray(p.finishes) && p.finishes.includes(kept.finish) ? kept.finish : p.finish || "nonfoil";
  const card = ctx.nameOnly ? { name: p.canonical_name || p.name, quantity: 1 } :
    { name: p.name, ...(ctx.audit ? { canonical_name: p.canonical_name || p.name } : {}), set: p.set, collector_number: p.collector_number, finish,
    quantity: 1, condition: kept.condition || "", language: ctx.audit ? "" : p.language || kept.language || "", choices: [] };
  if (!ctx.nameOnly) colScanAddChoices(card, [p, ...choices]);
  let same = colScanSame(ctx, card);
  if (ctx.audit?.unlisted && !same && ctx.pending.length >= COL_AUDIT_UNLISTED_MAX) {
    colScanSay(ctx, "warn", `Record up to ${num(COL_AUDIT_UNLISTED_MAX)} unlisted printings and finishes per audit.`);
    return null;
  }
  const total = (same?.quantity || 0) + 1 - (same === replaced && replaced ? 1 : 0);
  if (!colScanCount(ctx, total)) return null;
  if (replaced) { takeScanCard(ctx, replaced, ctx.deckCaptures?.get(replaced)?.get(source), source); same = colScanSame(ctx, card); }
  if (same) {
    same.quantity += 1;
    if (!ctx.nameOnly) colScanAddChoices(same, card.choices);
  } else {
    ctx.pending.push(card);
  }
  const counted = same || card;
  if (ctx.nameOnly) countDeckScanPrinting(counted, p.printingSuggestion, 1);
  colScanBindCapture(ctx, source, counted, p.printingSuggestion);
  drawScanPending(ctx);
  return counted;
}

/** After a change to a pending card, join it to the same one already listed (true, and the list redrawn, when it was). */
function colScanJoin(ctx, card) {
  const same = colScanSame(ctx, card);
  if (!same) return false;
  if (!colScanCount(ctx, same.quantity + card.quantity)) return false;
  same.quantity += card.quantity;
  colScanAddChoices(same, card.choices);
  const sources = ctx.storageCaptures?.get(card);
  if (sources) {
    for (const source of sources) colScanBindCapture(ctx, source, same);
    ctx.storageCaptures.delete(card);
  }
  ctx.pending.splice(ctx.pending.indexOf(card), 1);
  if (ctx.last === card) ctx.last = same;
  if (ctx.lastCapture?.card === card) ctx.lastCapture.card = same;
  drawScanPending(ctx);
  return true;
}

function colScanCount(ctx, quantity) {
  if (ctx.audit) {
    if (Number.isSafeInteger(quantity) && quantity > 0) return true;
    colScanSay(ctx, "warn", "Enter a positive whole number of copies within the supported range.");
    return false;
  }
  if (Number.isInteger(quantity) && quantity >= 1 && quantity <= 999) return true;
  colScanSay(ctx, "warn", "Keep each group between 1 and 999 copies. Nothing was clipped or removed; review a smaller batch.");
  return false;
}

function colScanEdit(ctx, card, changes, choices = []) {
  const active = document.activeElement;
  const field = ctx.editors?.get(card)?.contains(active) ? active?.dataset.scanEditor : null;
  const candidate = {...card, ...changes};
  const same = ctx.pending.find(c => c !== card && c.set === candidate.set && c.collector_number === candidate.collector_number
    && c.finish === candidate.finish && c.condition === candidate.condition && c.language === candidate.language);
  if (!colScanCount(ctx, (same?.quantity || 0) + candidate.quantity)) {
    drawScanPending(ctx);
    if (field) colScanFocusEditor(ctx, card, field);
    return false;
  }
  const displayed = ctx.audit?.mode === "section" && ctx.finishCapture?.card === card &&
    colKey(candidate) !== colKey(card) ? ctx.finishCapture : null;
  if (!displayed && colKey(candidate) !== colKey(card)) ctx.feedback?.clearCounted(card);
  Object.assign(card, changes);
  if (ctx.audit?.mode === "section") {
    for (const capture of [ctx.lastCapture, ctx.finishCapture])
      if (capture?.card === card) capture.printing = colScanCopyPrinting(card);
  }
  colScanAddChoices(card, choices);
  if (!colScanJoin(ctx, card)) drawScanPending(ctx);
  if (displayed) {
    const row = same || card, printing = colScanCopyPrinting(row);
    const label = [displayed.source, row.name, row.set.toUpperCase() + " " + row.collector_number, COL_FINISH_WORDS[row.finish]].join(" · ");
    ctx.feedback.result("confirmed", label, displayed.source, row, printing);
    colScanSay(ctx, "info", label);
  }
  if (field) colScanFocusEditor(ctx, same || card, field);
  return true;
}

/** Make a pending card printing p, keeping its finish when p has it (a picked printing's finish is the one
 * picked), then redraw the list. */
function colScanSetPrinting(ctx, card, p, picked = false) {
  const finish = picked || !p.finishes || !p.finishes.includes(card.finish)
    ? p.finish || (p.finishes && p.finishes[0]) || "nonfoil" : card.finish;
  const name = ctx.audit && p.canonical_name ? {canonical_name: p.canonical_name} : {};
  if (!colScanEdit(ctx, card, {...name, set: p.set, collector_number: p.collector_number, finish}, [p])) return false;
  return true;
}

/** "FDN 227 · Foundations · 4 listed": a printing choice's words (its copies listed only when they're of the
 * card's finish now). */
function colScanChoiceWords(c, card) {
  const code = String(c.set).toUpperCase();
  return [`${code} ${c.collector_number}`, c.set_name && c.set_name.toUpperCase() !== code ? c.set_name : null,
    c.owned && c.finish === card.finish ? `${num(c.owned)} listed` : null].filter(Boolean).join(" · ");
}

/** A pending card's printing: a choice of the printings offered for it (the one it is now among them). */
function colScanPrinting(ctx, card, identity) {
  colScanAddChoices(card, [{ name: card.name, set: card.set, collector_number: card.collector_number, finish: card.finish }]);
  const at = String(card.choices.findIndex((c) => c.set === card.set && c.collector_number === card.collector_number));
  const select = el("select", { class: "col-scan-printing", "aria-label": `Printing of ${identity}`, "data-scan-editor": "printing", onchange: () => {
    const c = card.choices[parseInt(select.value, 10)];
    if (!colScanControlHere(ctx, select) || !c) { select.value = at; return; }
    colScanSetPrinting(ctx, card, c);
  } }, card.choices.map((c, i) => el("option", { value: String(i), text: colScanChoiceWords(c, card) })));
  select.value = at;
  return select;
}

const COL_SCAN_PAGE_SIZE = 24;

/** A long batch keeps all its rows for review/export but only renders the editors for one page. */
function colScanPage(ctx) {
  const count = ctx.pending.length, pages = Math.ceil(count / COL_SCAN_PAGE_SIZE);
  if (pages <= 1) { ctx.pendingPage = null; return ctx.pending; }
  const last = pages - 1, page = Math.min(ctx.pendingPage ?? last, last);
  const label = ctx.nameOnly ? "Counted names to show" : "Pending printings to show";
  const picker = el("select", { "aria-label": label, onchange: () => {
    if (!colScanControlHere(ctx, picker)) { picker.value = String(page); return; }
    const selected = Number(picker.value);
    if (!Number.isInteger(selected) || selected < 0 || selected > last) return;
    ctx.pendingPage = selected === last ? null : selected;
    drawScanPending(ctx);
    ctx.list.querySelector(`[aria-label="${label}"]`)?.focus();
  } }, Array.from({ length: pages }, (_, i) => {
    const start = i * COL_SCAN_PAGE_SIZE, end = Math.min(start + COL_SCAN_PAGE_SIZE, count);
    return el("option", { value: String(i), text: `${start + 1}–${end} of ${count}` });
  }));
  picker.value = String(page);
  ctx.list.append(el("li", { class: "col-scan-page" }, el("label", { class: "field" }, ctx.nameOnly ? "Show names" : "Show printings", picker)));
  return ctx.pending.slice(page * COL_SCAN_PAGE_SIZE, (page + 1) * COL_SCAN_PAGE_SIZE);
}

function colScanFocusEditor(ctx, card, field) {
  const control = ctx.editors.get(card)?.querySelector(`[data-scan-editor="${field}"]`);
  (control || ctx.list.querySelector(".col-scan-page")?.querySelector("select") || ctx.name).focus();
}

/** The visible printing editors. The footer and import always count the whole batch. */
function drawScanPending(ctx) {
  if ((ctx.live?.active && !ctx.cameraReview?.batchPanel) || ctx.grid?.active) {
    ctx.pendingRedraw = true;
    drawScanFoot(ctx);
    return;
  }
  ctx.pendingRedraw = false;
  ctx.counted.classList.toggle("col-audit-empty", Boolean(ctx.audit?.mode && !ctx.pending.length));
  clear(ctx.list);
  ctx.editors = new Map();
  const names = new Map();
  for (const card of ctx.pending) names.set(card.name, (names.get(card.name) || 0) + 1);
  colScanPage(ctx).forEach((card) => {
    let identity = card.name;
    if (names.get(card.name) > 1) {
      const language = card.language ? (COL_LANGUAGES.find(([value]) => value === card.language)?.[1] || card.language) :
        "language unrecorded";
      identity = `${colScanLabel(card)}, ${card.condition || "condition unrecorded"}, ${language}`;
    }
    const {qty, remove} = colScanCountControls(ctx, card, identity);
    if (ctx.nameOnly) {
      const recorded = (card.printingSuggestions || []).map(p => `${p.quantity} × ${p.set.toUpperCase()} ${p.collector_number} · ${COL_FINISH_WORDS[p.finish] || "Finish unchecked"}`);
      const row = el("li", { class: "col-scan-line" }, el("div", {class: "col-scan-what"}, card.name,
        recorded.length ? el("small", {class: "col-held", text: recorded.join(" · ")}) : null,
        colScanEarlierRetries(ctx, card)), qty, colScanCountedFinish(ctx, card), remove);
      ctx.editors.set(card, row); ctx.list.append(row);
      return;
    }
    if (!card.choices) card.choices = [];
    const offered = card.choices.find(c => c.set === card.set && c.collector_number === card.collector_number);
    const knownFinishes = offered?.finishes?.filter(value => Object.hasOwn(COL_FINISH_WORDS, value));
    const finishes = knownFinishes?.length ? knownFinishes : ctx.audit?.unlisted ? [card.finish] : Object.keys(COL_FINISH_WORDS);
    const finish = el("select", { "aria-label": `Finish of ${identity}`, "data-scan-editor": "finish",
      onchange: () => {
        if (!colScanControlHere(ctx, finish) || !finishes.includes(finish.value)) { finish.value = card.finish; return; }
        colScanEdit(ctx, card, { finish: finish.value });
      } },
      finishes.map(value => el("option", { value, text: COL_FINISH_WORDS[value] })));
    finish.value = card.finish;
    const condition = el("select", { "aria-label": `Condition of ${identity}`, "data-scan-editor": "condition",
      onchange: () => { if (colScanControlHere(ctx, condition)) colScanEdit(ctx, card, {condition: condition.value}); } },
      COL_CONDITIONS.map(([value, , text]) => el("option", { value, text })));
    condition.value = card.condition;
    // Language: as read off the card, else not recorded (blank, never assumed English).
    const languages = COL_LANGUAGES.some(([v]) => v === card.language) ? COL_LANGUAGES : [...COL_LANGUAGES, [card.language, card.language]];
    const language = el("select", { "aria-label": `Language of ${identity}`, "data-scan-editor": "language",
      onchange: () => { if (colScanControlHere(ctx, language)) colScanEdit(ctx, card, {language: language.value}); } },
      languages.map(([value, text]) => el("option", { value, text: value ? `${text} (${value})` : text })));
    language.value = card.language;
    const printing = colScanPrinting(ctx, card, identity);
    const other = ctx.audit?.unlisted ? null : el("button", { type: "button", class: "btn btn-quiet", text: "Other printings…",
      "aria-label": `Other printings of ${identity}`, "data-scan-editor": "other",
      onclick: event => { if (colScanControlHere(ctx, event.currentTarget)) colScanOther(ctx, card, event.currentTarget); } });
    const scope = "Printing for every copy in this row";
    const row = el("li", { class: "col-scan-line" },
      el("span", { class: "col-scan-what", text: ctx.audit?.mode === "section" ? colScanLabel(card, "section") :
        `${card.name} (${String(card.set).toUpperCase()} ${card.collector_number})` }),
      ctx.audit?.mode === "section" ? el("div", {class: "field", role: "group", "aria-label": scope},
        el("span", {class: "sub", text: scope}), el("div", {class: "actions"}, printing, other)) : [printing, other],
      qty, ctx.audit?.mode === "section" ? colScanCountedFinish(ctx, card) : finish,
      ...(ctx.audit ? [] : [condition, language]), remove);
    ctx.editors.set(card, row); ctx.list.append(row);
  });
  if (!ctx.pending.length) ctx.list.append(el("li", { class: "sub", text: "Nothing yet." }));
  drawScanFoot(ctx);
}

/** A quantity edit fires change on blur. Keep the pressed button mounted until its click. */
function updateScanCount(ctx) {
  ctx.cameraSession?.changed(ctx);
  colScanDrawUndo(ctx);
  colScanDrawFinish(ctx);
  colScanDrawCopies(ctx);
  colScanUpdateKeepNames(ctx);
  const cards = ctx.pending.reduce((n, c) => n + c.quantity, 0);
  if (ctx.trayButton) colScanUpdateTray(ctx, cards);
  const capturing = ctx.live?.active || ctx.grid?.active;
  if (ctx.downloadBatch) {
    ctx.downloadBatch.hidden = !cards || Boolean(capturing);
    ctx.downloadBatch.disabled = ctx.busy || ctx.picking || ctx.unsure.length > 0;
  }
  if (ctx.captureHint) {
    const roomHint = colScanPhotoRoomHint(ctx);
    const stoppedHint = !capturing && [roomHint, colScanFirstPassSummary(ctx)].filter(Boolean).join(" ");
    ctx.captureHint.hidden = !capturing && !stoppedHint;
    if (capturing) {
      const partials = ctx.nameOnly ? ctx.pending.reduce((n, card) => n + (ctx.retryCopies?.get(card)?.length || 0), 0) : 0;
      const count = ctx.audit ? `${cards} counted` : `${cards} pending`;
      const skipped = ctx.skippedEntries?.length || 0;
      const checks = `${ctx.unsure.length + skipped} to check` + (skipped ? ` (${skipped} kept for review)` : "");
      const prints = partials ? ` · ${plural(partials, "optional printing")}` : "";
      const gridHint = ctx.grid?.active ? ". Finish or discard the images to review." : "";
      ctx.captureHint.textContent = `${count} · ${checks}${prints}${gridHint}`;
    } else ctx.captureHint.textContent = stoppedHint;
  }
  const review = ctx.sheet.foot.querySelector('[data-action="review"]');
  if (review) review.textContent = cards ? `Review ${plural(cards, "card")}` : "Review";
  return cards;
}

function drawScanFoot(ctx) {
  if (ctx.auditReview) return;
  if (ctx.cameraReview?.panel) {
    const {entry} = ctx.cameraReview;
    if (ctx.cameraReview.batchPanel) updateScanCount(ctx);
    const unresolved = ctx.unsure.includes(entry);
    const back = unresolved ? ["Check later", el("span", {class: "sr-only", text: " and continue scanning"})]
      : entry ? "Continue scanning" : "Back to camera";
    sheetActions(ctx.sheet, [unresolved ? {text: "Discard scan", value: "discard-scan", kind: "danger btn-quiet",
      onclick: event => colScanDismissUnresolved(ctx, entry, false, event.currentTarget)} : null, {text: back, value: "camera",
      onclick: () => colScanLeaveCameraReview(ctx)}]);
    return;
  }
  const cards = updateScanCount(ctx);
  const capturing = ctx.live?.active || ctx.grid?.active;
  sheetActions(ctx.sheet, [{ text: "Cancel", value: "cancel", onclick: () => ctx.sheet.dismiss() },
    ctx.audit && ctx.skippedEntries?.length && !ctx.live?.active && !ctx.grid?.running ?
      { text: "Review unidentified photos", value: "skipped",
        disabled: ctx.busy || ctx.picking || ctx.unsure.length >= COL_SCAN_UNSURE_MAX,
        onclick: event => { if (colScanControlHere(ctx, event.currentTarget)) cardAuditReviewSkipped(ctx); } } : null,
    !capturing && (ctx.audit || cards || ctx.unsure.length) ? { text: ctx.audit?.unlisted ? "Use these printings"
      : ctx.audit ? "Finish audit" : cards ? `Review ${plural(cards, "card")}` : "Review",
      kind: "primary", value: ctx.audit ? "finish" : "review",
      disabled: ctx.busy || ctx.picking, onclick: event => {
        if (colScanControlHere(ctx, event.currentTarget) && ctx.sheet.foot.contains(event.currentTarget)) reviewScan(ctx);
      } } : null]);
}

/** One CSV field, quoted when it holds a comma, quote or line break. */
function colScanField(value) {
  const text = String(value ?? "");
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/** The pending list as the collection's own columns (collection_edit's "collection" format). */
function colScanCsv(pending) {
  return [COL_FIELDS.join(","), ...pending.map((c) => COL_FIELDS.map((f) => colScanField(f === "notes" ? "" : c[f])).join(","))]
    .join("\n") + "\n";
}

/** Hand the list to the Import cards sheet's preview: from there it's added as an import is (or taken back). */
function reviewScan(ctx) {
  if (ctx.busy || ctx.picking || ctx.live?.active || ctx.grid?.active || !colScanHere(ctx)
      || (ctx.audit && !colScanVisible(ctx))) return null;
  if (ctx.unsure.length) {
    colScanSay(ctx, "warn", ctx.audit
      ? "For each photo in Check these, identify it, choose Keep for review, or discard it before finishing the audit."
      : `Resolve or discard ${plural(ctx.unsure.length, "photo")} in Check these before Review. Nothing was sent to the import preview.`);
    ctx.checks.focus(); return null;
  }
  if (ctx.audit) {
    if (ctx.nameRequest === ctx.seq) {
      ctx.seq++; ctx.lookingUpName = false;
      clear(ctx.message);
    }
    return ctx.audit.finish(structuredClone(ctx.pending), ctx.skipped, ctx);
  }
  if (!ctx.pending.length) return null;
  const cv = ctx.cv, text = colScanCsv(ctx.pending);
  const d = new Date();
  const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  if (!ctx.cameraSession) ctx.sheet.close();
  const importing = openImportSheet(cv, colScanCopy(ctx.pending), {history: !ctx.cameraSession});
  if (importing) {
    importing.scanStartedAt = ctx.scanStartedAt;
    if (ctx.cameraSession) ctx.cameraSession.importing(ctx, importing);
    else guardScanBatch(importing.sheet, () => colActive(cv) && !importing.sheet.closed,
      () => scanBatchDescription(importing.scanned, "card"), () => importing.busy);
    previewImport(importing, `scan-${day}.csv`, text, ctx.scanStartedAt);
  }
  return importing;
}

/** The import sheet's way back to a scan's pending list, to fix it (null for a file's import). */
function colScanBack(importing) {
  if (!importing.scanned) return null;
  return { text: "Back to the scanned list", value: "back", onclick: () => {
    if (importing.busy || importing.sheet.closed) return;
    importing.sheet.close();
    if (!importing.scanCapture) openScanSheet(importing.cv, importing.scanned, importing.scanStartedAt);
  } };
}

/** Explicit portable checkpoint, using the existing import format; no photos, OCR text or other space's data. */
function downloadScanBatch(ctx) {
  if (ctx.audit || !colScanHere(ctx) || ctx.busy || ctx.picking || ctx.live?.active || ctx.grid?.active || !ctx.pending.length) return;
  if (ctx.unsure.length) {
    colScanSay(ctx, "warn", "Resolve or discard the photos in Check these before downloading. Nothing was downloaded.");
    return;
  }
  let url;
  try {
    url = URL.createObjectURL(new Blob([colScanCsv(ctx.pending)], {type: "text/csv;charset=utf-8"}));
    const link = el("a", {href: url, download: `pending-collection-${new Date().toISOString().slice(0, 10)}.csv`});
    document.body.append(link);
    try { link.click(); } finally { link.remove(); }
    colScanSay(ctx, "info", "Download requested. Check that the CSV is saved before closing. Later, use Import cards in this same collection and review it. Nothing was added now. Don't import it if you add this batch here.");
  } catch (_) {
    colScanSay(ctx, "warn", "The batch couldn't be downloaded. Keep this sheet open and review the cards, or try downloading again.");
  } finally {
    if (url) setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
