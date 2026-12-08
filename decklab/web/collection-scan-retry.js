/* Retry one physical audit copy. Only observed text and the counted row stay in the open sheet. */
"use strict";

/** Only the most recent physical presentation owns the camera's Undo button. Results may arrive later. */
function colScanRememberCapture(ctx, source) {
  ctx.lastCapture = {source, card: null, printing: null};
}

function colScanBindCapture(ctx, source, card, printing) {
  if (ctx.nameOnly && source && card) {
    ctx.deckCaptures ||= new WeakMap();
    const captures = ctx.deckCaptures.get(card) || new Map();
    captures.set(source, printing || null);
    ctx.deckCaptures.set(card, captures);
  } else if (source && card && ctx.audit?.mode === "section") {
    ctx.storageCaptures ||= new WeakMap();
    const sources = ctx.storageCaptures.get(card) || new Set();
    sources.add(source);
    ctx.storageCaptures.set(card, sources);
    printing = colScanCopyPrinting(card);
  }
  if (source && ctx.finishCapture?.source === source) {
    if (card && printing?.finish) {
      ctx.finishCapture.card = card;
      ctx.finishCapture.printing = colScanCopyPrinting(printing);
    } else ctx.finishCapture = null;
  }
  if (ctx.lastCapture && ctx.lastCapture.source === source) {
    ctx.lastCapture.card = card;
    ctx.lastCapture.printing = printing || null;
  }
}

function colScanUndoLabel(ctx) {
  const capture = ctx.lastCapture;
  if (!capture || (capture.card && !ctx.pending.includes(capture.card))) return "";
  const entry = ctx.unsure.find(e => e.source === capture.source) || ctx.skippedEntries?.find(e => e.source === capture.source);
  return [capture.source, capture.card?.name || entry?.footer?.name].filter(Boolean).join(" · ");
}

function colScanDropUnresolved(ctx, entry, keepPhoto = false) {
  ctx.unsure.splice(ctx.unsure.indexOf(entry), 1);
  if (!keepPhoto) colScanClearPhoto(ctx, entry);
  if (ctx.currentUnsure === entry) { ctx.currentUnsure = null; clear(ctx.result); }
  if (ctx.resolving === entry) {
    ctx.seq++; ctx.lookingUpName = false; ctx.resolving = null;
    ctx.name.value = "";
  }
  if (ctx.latestRetry === entry) colScanShowLiveRetry(ctx, null);
}

function colScanUndoCapture(ctx, capture) {
  if (!capture || ctx.lastCapture !== capture || !colScanVisible(ctx) || ctx.sheet.body.hidden ||
      ctx.picking || ctx.retryOpening || ctx.cameraReview) return false;
  const {source, card, printing} = capture;
  const waiting = ctx.unsure.find(e => e.source === source);
  const skipped = ctx.skippedEntries?.find(e => e.source === source);
  const counted = card && ctx.pending.includes(card);
  const withdrawn = ctx.live?.withdraw?.(source);
  if (!waiting && !skipped && !counted && !withdrawn) return false;
  ctx.firstLiveChecks?.delete(source);
  ctx.lastCapture = null;
  if (waiting) colScanDropUnresolved(ctx, waiting);
  if (skipped) {
    colScanClearPhoto(ctx, skipped);
    ctx.skippedEntries.splice(ctx.skippedEntries.indexOf(skipped), 1);
    ctx.skipped = ctx.skippedEntries.length;
  }
  if (counted) {
    if (ctx.last === card) { ctx.last = null; clear(ctx.result); }
    takeScanCard(ctx, card, printing, source);
  }
  drawScanUnsure(ctx); drawScanFoot(ctx);
  return true;
}

function colScanFooterEvidence(answer, knownName) {
  const read = answer.read;
  const verified = deckScanPrintingSuggestion(read, answer.proposals || []);
  const name = knownName || verified?.name || (read?.name_exact && read.name);
  if (!name) return null;
  const evidence = {name};
  if (read?.numbers?.length === 1) evidence.number = read.numbers[0];
  if (read?.sets?.length === 1) evidence.set = read.sets[0];
  const finish = colScanMarkedFinish(read);
  if (finish) evidence[finish] = true;
  if (read?.language) evidence.language = read.language;
  return evidence;
}

function colScanTrackCopy(ctx, card, printing, source, evidence, choices = []) {
  if (!ctx.reads || printing?.finish) return null;
  // The pending count groups by name. Remember the observation for each physical copy separately.
  ctx.retryCopies ||= new WeakMap();
  const copies = ctx.retryCopies.get(card) || [];
  const entry = {card, printing, source: source || `Scan ${++ctx.nextPhoto}`, footer: {...evidence, name: card.name},
    choices: choices.filter(p => p.set).slice(0, COL_SCAN_CHOICES).map(colScanProposal)};
  if (!source) colScanBindCapture(ctx, entry.source, card, printing);
  copies.push(entry);
  ctx.retryCopies.set(card, copies);
  return entry;
}

function colScanForgetCopy(ctx, entry) {
  if (!entry) return;
  colScanClearPhoto(ctx, entry);
  const copies = ctx.retryCopies?.get(entry.card);
  const index = copies?.indexOf(entry) ?? -1;
  if (index >= 0) copies.splice(index, 1);
  if (ctx.latestRetry === entry) colScanShowLiveRetry(ctx, null);
}

function colScanRetryExists(ctx, entry) {
  return entry && (entry.card ? ctx.pending.includes(entry.card) && ctx.retryCopies?.get(entry.card)?.includes(entry)
    : ctx.unsure.includes(entry));
}

/** Each parked capture still needs a slot in case recognition cannot identify it. */
function colScanCanReopenCheck(ctx) {
  const waiting = ctx.live?.waiting?.(ctx.lastLiveSettled) || 0;
  return ctx.unsure.length + waiting < COL_SCAN_UNSURE_MAX;
}

function colScanRetryLabel(entry) {
  return [entry.source || `Photo ${entry.id}`, entry.footer?.name].filter(Boolean).join(" · ");
}

function colScanCloseupLabel(entry) {
  if (!entry?.footer || entry.printing || entry.needsFinish || (entry.footer.set && entry.footer.number)) return "";
  return entry.footer.set && !entry.footer.number ? "Read number close-up" : "Read set close-up";
}

function colScanRetryControls(ctx, entry) {
  if (!ctx.reads || !entry || (!ctx.audit && !ctx.live?.canReview)) return null;
  const button = (label, footer) => el("button", {type: "button", class: footer ? "btn btn-primary" : "btn",
    text: label, "aria-haspopup": "dialog", onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget, ctx.live?.active)) return;
      if (ctx.cameraReview?.panel) colScanLeaveCameraReview(ctx, false);
      retryAuditPhoto(ctx, entry, footer);
    }});
  const closeup = ctx.audit && colScanCloseupLabel(entry);
  return el("div", {class: "actions col-scan-retry-actions"}, button("Retry card", false),
    closeup ? button(closeup, true) : null);
}

function colScanReviewAction(ctx, entry) {
  if (entry.card) return "Check optional printing";
  if (entry.needsFinish) return "Choose finish";
  if (!entry.proposals.length || ctx.nameOnly || entry.proposals[0].how === "illustration") return "Identify card";
  if (entry.footer?.number && !entry.footer.set) return "Check set code";
  if (entry.footer?.set && !entry.footer.number) return "Check collector number";
  return "Check printing";
}

function colScanReviewPrompt(ctx, entry) {
  if (entry.frameConflict) return entry.message;
  if (entry.card) return entry.printing ? "The name is counted. Choose the finish if you want to record it."
    : "The name is counted. You can check this copy’s printing or continue scanning.";
  if (entry.needsFinish) return "Look at this copy and choose its finish.";
  if (!entry.proposals.length) return "Enter the name printed at the top of this card.";
  if (ctx.nameOnly || entry.proposals[0].how === "illustration") return "Choose the name printed at the top of this card.";
  if (entry.footer?.number && !entry.footer.set)
    return `The number read was ${entry.footer.number}. Look for the short set code at the bottom of the card and choose the matching printing.`;
  if (entry.footer?.set && !entry.footer.number)
    return `Set ${entry.footer.set} was read. Check the collector number at the bottom of the card and choose the matching printing.`;
  return "Compare the set symbol or printed collector details with the editions below. You can also search by set name.";
}

/** The latest card's disclosure can only correct the presentation named on that card. */
function colScanDisplayedRetry(ctx, candidate) {
  const source = ctx.feedback.latestToggle?.dataset.source;
  if (!source || ctx.feedback.outcome.hidden || !ctx.live.canReview) return null;
  const matches = entry => (entry.source || `Photo ${entry.id}`) === source;
  if (colScanRetryExists(ctx, candidate) && matches(candidate)) return candidate;
  const required = ctx.unsure.find(matches);
  if (required) return required;
  if (ctx.retryCopies) {
    for (const card of ctx.pending) {
      const optional = ctx.retryCopies.get(card)?.find(matches);
      if (optional) return optional;
    }
  }
  return null;
}

function colScanShowLiveRetry(ctx, entry = ctx.latestRetry) {
  if (!ctx.feedback) return;
  ctx.latestRetry = entry;
  const live = Boolean(ctx.live?.active);
  const visible = live ? colScanDisplayedRetry(ctx, entry) : ctx.audit && colScanRetryExists(ctx, entry) ? entry : null;
  const showFooter = colScanCloseupLabel(visible);
  let caption = "";
  if (live && visible) {
    caption = [colScanReviewAction(ctx, visible), visible.source || `Photo ${visible.id}`].join(" · ");
  }
  if (ctx.liveRetryEntry === visible && ctx.retryShownFooter === showFooter && ctx.liveRetryCaption === caption) return;
  ctx.liveRetryNode?.remove();
  ctx.liveRetryNode = null;
  ctx.liveRetryEntry = visible; ctx.retryShownFooter = showFooter; ctx.liveRetryCaption = caption;
  if (visible) {
    if (live) {
      const source = visible.source || `Photo ${visible.id}`;
      const shortSource = source.replace(/^Live card (\d+)$/, "#$1");
      const brief = colScanReviewAction(ctx, visible) + " · " + shortSource;
      const current = control => !ctx.cameraReview && ctx.liveRetryEntry === visible &&
        ctx.feedback.latestToggle?.dataset.source === source && !ctx.feedback.outcome.hidden &&
        colScanRetryExists(ctx, visible) && colScanControlHere(ctx, control, true);
      const edit = el("button", {type: "button", class: "btn col-scan-live-review", "aria-label": caption,
        onclick: event => {
          if (current(event.currentTarget)) colScanOpenCameraReview(ctx, visible);
        }}, el("span", {class: "col-scan-review-full", text: caption}), el("span", {class: "col-scan-review-brief", text: brief}));
      const retry = el("button", {type: "button", class: "btn col-scan-retry-feed", text: "Retry " + shortSource,
        "aria-label": "Retry scan of " + colScanRetryLabel(visible), "aria-haspopup": "dialog", onclick: event => {
          if (current(event.currentTarget)) retryAuditPhoto(ctx, visible, false);
        }});
      ctx.liveRetryNode = el("div", {class: "col-scan-on-feed"}, edit, retry);
    } else ctx.liveRetryNode = el("div", {class: "col-scan-live-retry"}, el("strong", {text: colScanRetryLabel(visible)}),
      colScanRetryControls(ctx, visible));
    if (live) ctx.feedback.corrections.insertBefore(ctx.liveRetryNode, ctx.feedback.corrections.firstChild);
    else ctx.feedback.indicators.append(ctx.liveRetryNode);
  }
}

function colScanUpdateTray(ctx, cards) {
  const button = ctx.trayButton;
  button.hidden = !ctx.live?.canReview;
  if (button.hidden) return;
  const required = ctx.unsure.length + (ctx.skippedEntries?.length || 0);
  const queued = ctx.live.waiting?.(ctx.lastLiveSettled) || 0;
  const total = cards + required + queued;
  const optional = ctx.pending.reduce((n, card) => n + (ctx.retryCopies?.get(card)?.length || 0), 0);
  if (!ctx.trayCount) {
    ctx.trayCount = el("span", {class: "col-scan-tray-count"});
    ctx.trayCheck = el("small", {class: "col-scan-tray-check"});
    button.append(ctx.trayCount, ctx.trayCheck);
  }
  ctx.trayCount.textContent = `Review ${total}`;
  ctx.trayCheck.textContent = required ? `${required} to check` : optional ? `${optional} optional` : "";
  ctx.trayCheck.hidden = !required && !optional;
  const counted = `${cards} ${ctx.audit ? "counted" : "pending"}`;
  const detail = [counted, `${required} to check`, optional && plural(optional, "optional printing"),
    queued && `${queued} awaiting recognition`].filter(Boolean).join(" · ");
  button.setAttribute("aria-label", `Review ${plural(total, "scanned card")}. ${detail}`);
  const review = ctx.cameraReview;
  if (review?.batchPanel) {
    review.summary.textContent = [detail, colScanFirstPassSummary(ctx)].filter(Boolean).join(". ");
    review.finish.disabled = Boolean(ctx.busy || ctx.picking || ctx.unsure.length ||
      (!ctx.audit && !cards && !queued));
    for (const [entry, row] of review.checkRows) {
      if (!colScanRetryExists(ctx, entry) && !ctx.skippedEntries?.includes(entry)) {
        row.remove();
        review.checkRows.delete(entry);
      }
    }
  }
}

/** The tray borrows the counted-row editors, so corrections apply to the same physical batch. */
function colScanDrawTray(ctx, review) {
  const heading = el("h3", {tabindex: "-1", text: "Scanned cards"});
  review.summary = el("p", {class: "sub", role: "status"});
  review.checkRows = new Map();
  const checks = el("ul", {class: "col-scan-list"});
  const addCheck = (entry, skipped) => {
    const label = colScanRetryLabel(entry);
    const action = el("button", {type: "button", class: "btn", text: `Check ${label}`, onclick: event => {
      if (ctx.cameraReview !== review || !colScanControlHere(ctx, event.currentTarget)) return;
      if (skipped) {
        const i = ctx.skippedEntries.indexOf(entry);
        if (i < 0 || !colScanCanReopenCheck(ctx)) return;
        ctx.unsure.push(...ctx.skippedEntries.splice(i, 1));
        ctx.skipped = ctx.skippedEntries.length;
      }
      if (!colScanRetryExists(ctx, entry)) return;
      colScanLeaveCameraReview(ctx, false);
      colScanOpenCameraReview(ctx, entry, true);
    }, disabled: skipped && !colScanCanReopenCheck(ctx)});
    const instruction = action.disabled ? "Resolve another check to reopen this skipped photo."
      : skipped ? "Skipped photo" : colScanReviewAction(ctx, entry);
    const row = el("li", {class: "col-scan-check"}, action, el("span", {class: "sub", text: instruction}));
    review.checkRows.set(entry, row);
    checks.append(row);
  };
  ctx.unsure.forEach(entry => addCheck(entry, false));
  ctx.skippedEntries?.forEach(entry => addCheck(entry, true));
  ctx.pending.forEach(card => ctx.retryCopies?.get(card)?.forEach(entry => addCheck(entry, false)));
  const panel = review.batchPanel = review.panel = el("section", {class: "col-scan-batch-review",
    "aria-label": "Review scanned cards"}, heading, review.summary, checks);
  review.finish = el("button", {type: "button", class: "btn btn-primary",
    text: ctx.audit ? "Finish audit" : "Review import", onclick: event => {
      if (ctx.cameraReview !== review || review.finish.disabled || !colScanControlHere(ctx, event.currentTarget)) return;
      colScanLeaveCameraReview(ctx, false);
      // Release the parked queue, then hand all its results to the ordinary review or import preview.
      ctx.live.finish(() => {
        if (!colScanVisible(ctx)) return false;
        reviewScan(ctx);
        return true;
      });
    }});
  ctx.workspace.parentNode.insertBefore(panel, ctx.workspace);
  ctx.workspace.hidden = true;
  ctx.sheet.dialog.classList.add("col-scan-reviewing");
  review.places = colScanReviewPlaces(panel, [ctx.message, ctx.counted]);
  panel.append(review.finish);
  clear(ctx.message);
  ctx.counted.hidden = ctx.list.hidden = false;
  drawScanPending(ctx);
  heading.focus();
  ctx.sheet.body.scrollTop = 0;
}

function colScanReviewPlaces(panel, nodes) {
  return nodes.map(node => {
    const place = document.createTextNode("");
    node.parentNode.insertBefore(place, node);
    panel.append(node);
    return [place, node];
  });
}

/** Park later captures after the current read, for either the batch tray or one physical copy. */
async function colScanOpenCameraReview(ctx, entry = null, fromBatch = false) {
  if (ctx.cameraReview || ctx.retryOpening || !ctx.live?.canReview ||
      (entry && !colScanRetryExists(ctx, entry))) return;
  ctx.feedback.closeLatest?.();
  const review = ctx.cameraReview = {entry, fromBatch};
  const current = () => ctx.cameraReview === review && colScanHere(ctx) && !document.hidden && location.hash === ctx.route;
  review.loan = await ctx.live.pauseForRetry(current, false);
  if (!review.loan || !current() || !ctx.live.canReview || (entry && !colScanRetryExists(ctx, entry))) {
    if (ctx.cameraReview === review) ctx.cameraReview = null;
    review.loan?.resume(); return;
  }
  if (!entry) { colScanDrawTray(ctx, review); return; }
  const name = ctx.reviewPhotos?.get(entry)?.name || entry.footer?.name || entry.card?.name;
  const heading = el("h3", {tabindex: "-1", text: colScanRetryLabel(entry)});
  const panel = review.panel = el("section", {class: "col-scan-card-review", "aria-label": "Check captured card"}, heading);
  panel.append(el("button", {type: "button", class: "btn btn-quiet", text: "Back to batch", onclick: event => {
    if (ctx.cameraReview !== review || !colScanControlHere(ctx, event.currentTarget)) return;
    colScanLeaveCameraReview(ctx, false);
    colScanOpenCameraReview(ctx);
  }}));
  const camera = ctx.live.previewSlot.parentNode;
  camera.classList.add("col-scan-editing");
  camera.append(panel);
  // Mark each control's original place. Audit and intake order these fields differently.
  const needsName = !entry.card && !entry.proposals.length && !name;
  review.places = colScanReviewPlaces(panel, needsName ? [ctx.message, ctx.typed, ctx.result] : [ctx.message, ctx.result, ctx.typed]);
  const source = entry.source || `Photo ${entry.id}`;
  colScanSay(ctx, "info", colScanReviewPrompt(ctx, entry));
  clear(ctx.result);
  ctx.seq++; ctx.lookingUpName = false;
  ctx.last = entry.card || null;
  ctx.currentUnsure = ctx.resolving = entry.card ? null : entry;
  ctx.name.value = "";
  ctx.typed.hidden = Boolean(entry.card);
  if (entry.card) {
    ctx.result.append(colScanCorrectName(ctx, entry.card, {printingSuggestion: entry.printing}, source, entry.choices || [], entry));
  } else {
    const options = entry.needsFinish ? entry.proposals.filter(colScanStrong) : entry.proposals;
    if (entry.needsFinish) ctx.result.append(colScanChoices(ctx, options, false, entry.proposals, entry));
    else {
      const compare = !ctx.nameOnly && colScanCompareChoices(ctx, entry, name);
      if (options.length || entry.footer?.name) ctx.result.append(...colScanReviewChoices(ctx, options, false, entry.proposals, entry, "", compare ? [compare] : []));
      else if (compare) ctx.result.append(compare);
    }
  }
  const retry = colScanRetryControls(ctx, entry);
  if (retry) panel.append(retry);
  const photo = colScanPhotoActions(ctx, entry, true);
  if (photo) panel.append(photo);
  if (entry.card) panel.append(colScanKeepCount(ctx, entry));
  else panel.append(el("div", {class: "actions"}, colScanSkipButton(ctx, entry, true),
    ctx.audit && ctx.audit.mode !== "section" ? colScanSkipButton(ctx, entry, false) : null));
  drawScanFoot(ctx);
  heading.focus();
  ctx.sheet.body.scrollTop = 0;
}

function colScanLeaveCameraReview(ctx, focus = true) {
  const review = ctx.cameraReview;
  if (!review) return;
  ctx.cameraReview = null;
  if (review.panel) {
    // Returning the camera can resume queued captures immediately. Release the
    // retained-photo read first so it cannot block or count one of those captures.
    if (ctx.captureRead?.previous === review.entry) {
      ctx.captureRead.controller.abort();
      ctx.captureRead = null;
      ctx.busy = false;
    }
    if (ctx.lookingUpName || colScanRetryExists(ctx, review.entry)) clear(ctx.message);
    ctx.seq++; ctx.lookingUpName = false;
    ctx.name.value = "";
    ctx.currentUnsure = ctx.resolving = ctx.last = null;
    clear(ctx.result);
    for (const [place, node] of review.places) place.replaceWith(node);
    // The tray grouped partial scans together. Restore their per-copy controls when the list next appears.
    if (review.batchPanel) ctx.pendingRedraw = true;
    if (review.entry) review.panel.parentNode.classList.remove("col-scan-editing");
    review.panel.remove(); ctx.typed.hidden = false;
    ctx.workspace.hidden = false;
    ctx.sheet.dialog.classList.remove("col-scan-reviewing");
    if (colScanHere(ctx)) { drawScanUnsure(ctx); drawScanFoot(ctx); }
  }
  review.loan?.resume();
  if (focus && colScanVisible(ctx)) {
    if (review.fromBatch && ctx.live?.canReview && !colScanRetryExists(ctx, review.entry)) {
      colScanOpenCameraReview(ctx);
      return;
    }
    const next = ctx.trayButton?.isConnected && !ctx.trayButton.hidden ? ctx.trayButton :
      ctx.live.element.querySelector("button:not([hidden]):not([disabled])");
    next?.focus({preventScroll: true});
    ctx.sheet.body.scrollTop = 0;
  }
}

/** Keep the section decision next to its source photo, above even a long list of printings. */
function colScanPhotoActions(ctx, entry, focused = false) {
  const photo = colScanPhotoPreview(ctx, entry, focused);
  const recognize = entry.readFailed && photo && !ctx.grid?.running && (focused || !ctx.live?.active)
    ? colScanRecognizeButton(ctx, [entry]) : null;
  const frame = ctx.reviewPhotos?.get(entry);
  const setLookup = frame?.photo && photo ? scanSetLookupControl({space: ctx.space,
    mode: ctx.audit ? "audit" : "collection", label: "Identify the set in this photo",
    photo: () => frame.photo, corners: () => frame.corners,
    current: () => colScanVisible(ctx) && ctx.reviewPhotos?.get(entry) === frame}) : null;
  if (ctx.audit?.mode !== "section" && !recognize && !setLookup) return photo;
  return el("div", {class: "col-scan-photo-actions"}, photo, recognize, setLookup,
    ctx.audit?.mode === "section" ? colScanSkipButton(ctx, entry, false) : null);
}

/** Re-read the failed presentations in place, using the same bytes and capture identities. */
function colScanRecognizeButton(ctx, entries) {
  const label = entries.length === 1 ? "Retry saved photo" : "Retry all " + entries.length + " failed photos";
  const button = el("button", {type: "button", class: "btn", text: label, disabled: ctx.busy || ctx.picking,
    onclick: async () => {
      if (!colScanControlHere(ctx, button) || ctx.retryOpening || ctx.grid?.running) return;
      const review = ctx.cameraReview;
      if (ctx.live?.active && !(review?.panel && entries.length === 1 && review.entry === entries[0])) return;
      for (const entry of entries) {
        const frame = ctx.reviewPhotos?.get(entry);
        if (!frame?.photo || !entry.readFailed || !ctx.unsure.includes(entry)) continue;
        const current = () => colScanVisible(ctx) && ctx.cameraReview === review && ctx.unsure.includes(entry) &&
          ctx.reviewPhotos?.get(entry) === frame;
        if (!current() || ctx.busy || ctx.picking || ctx.grid?.running) break;
        const result = await colScanRead(ctx, () => frame.photo, current, entry.source || `Photo ${entry.id}`, "", null, entry);
        if (result === "failed") break;
        if (review?.entry === entry && ctx.cameraReview === review) colScanLeaveCameraReview(ctx);
      }
    }});
  return button;
}

function colScanSkipButton(ctx, entry, revisit) {
  const reference = entry.source || `photo ${entry.id}`;
  const section = ctx.audit?.mode === "section";
  const exclude = section ? "Exclude from this section" : "Empty or duplicate photo";
  return el("button", {type: "button", class: "btn btn-quiet", disabled: ctx.busy,
    text: revisit ? "Skip this photo" : exclude,
    "aria-label": revisit ? `Skip ${reference}` : section ? `Exclude ${reference} from this section`
      : `Exclude ${reference} as an empty or duplicate photo`, onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget) || !ctx.unsure.includes(entry)) return;
      const focused = document.activeElement === event.currentTarget;
      colScanDropUnresolved(ctx, entry, Boolean(ctx.audit && revisit));
      if (ctx.audit && revisit) {
        (ctx.skippedEntries ||= []).push(entry);
        ctx.skipped = ctx.skippedEntries.length;
      } else {
        ctx.firstLiveChecks?.delete(entry.source);
        if (ctx.lastCapture?.source === entry.source) ctx.lastCapture = null;
      }
      drawScanUnsure(ctx); drawScanFoot(ctx);
      colScanSay(ctx, "info", ctx.audit && revisit ? `Skipped ${reference}. Identify it in review before saving the audit.` :
        section ? `Excluded ${reference} from this section count.` : `Skipped ${reference}. No card was added for it.`);
      if (ctx.cameraReview?.entry === entry) {
        if (revisit) ctx.feedback.result("skipped", reference, reference);
        else ctx.feedback.removed(reference, `Excluded ${reference} from ${section ? "this section count" : "this batch"}.`, false);
        colScanLeaveCameraReview(ctx);
      }
      else if (focused) (ctx.unsure.length ? ctx.checks : ctx.name).focus();
    }});
}

function colScanKeepCount(ctx, entry) {
  return el("button", {type: "button", class: "btn btn-quiet",
    text: entry.printing ? "Keep counted printing" : "Keep counted name", onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget) || !colScanRetryExists(ctx, entry)) return;
      colScanForgetCopy(ctx, entry);
      if (ctx.cameraReview?.entry === entry) colScanLeaveCameraReview(ctx);
      else if (ctx.last === entry.card) { ctx.last = null; clear(ctx.result); }
      drawScanPending(ctx); drawScanUnsure(ctx);
    }});
}

function colScanEarlierRetries(ctx, card) {
  if (ctx.cameraReview?.batchPanel) return null;
  const copies = ctx.retryCopies?.get(card);
  if (!copies?.length) return null;
  const details = otherScanPrintings(() => el("div", {}, copies.map(entry => el("div", {class: "col-scan-check"},
    el("strong", {text: entry.source + (entry.printing ? " · Choose the finish" : " · Check the printing")}),
    colScanPhotoPreview(ctx, entry), colScanKeepCount(ctx, entry),
    colScanRetryControls(ctx, entry),
    el("button", {type: "button", class: "btn btn-quiet", text: "Adjust this copy", onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget) || !colScanRetryExists(ctx, entry)) return;
      ctx.seq++; ctx.last = card; ctx.currentUnsure = ctx.resolving = null;
      colScanShowLiveRetry(ctx, entry);
      clear(ctx.result).append(colScanCorrectName(ctx, card, {printingSuggestion: entry.printing}, entry.source, entry.choices || [], entry));
      colScanSay(ctx, "info", `Adjusting ${colScanRetryLabel(entry)}.`);
      ctx.result.querySelector("button")?.focus();
      drawScanUnsure(ctx);
    }})))), `Review ${plural(copies.length, "partial scan")}`);
  details.setAttribute("data-retry-copies", "");
  return details;
}

/** Keep an unresolved scan until new evidence improves it, including a printing awaiting a finish choice. */
function colScanRetryImproves(entry, assessment, answer, next, wholePhoto) {
  if (!assessment.proposals.length) return false;
  if (entry.footer && next && entry.footer.name !== next.name) return false;
  if (answer.read?.sets?.length > 1 || answer.read?.numbers?.length > 1) return false;
  const gain = Boolean(next && ["set", "number"].some(key => next[key] && !entry.footer?.[key]) &&
    ["set", "number"].every(key => !entry.footer?.[key] || !next[key] || next[key] === entry.footer[key]));
  const known = entry.card?.name || entry.footer?.name;
  const artName = wholePhoto && answer.visual?.names?.[0];
  const sameArt = Boolean(artName && (!known || artName === known));
  if (entry.card) {
    const hit = assessment.suggestion;
    if (hit?.name !== entry.card.name || !assessment.sure)
      return !entry.printing && (gain || sameArt || (wholePhoto && !artName && next?.name === known));
    return !entry.printing || (entry.printing.set === hit.printing.set &&
      entry.printing.collector_number === hit.printing.collector_number && Boolean(hit.printing.finish));
  }
  if (entry.needsFinish) {
    const earlier = entry.proposals.find(colScanStrong), resolved = assessment.proposals.find(colScanStrong);
    return assessment.sure && resolved?.set === earlier?.set && resolved?.collector_number === earlier?.collector_number;
  }
  if (assessment.sure || assessment.needsFinish) return !entry.footer || next?.name === entry.footer.name;
  if (sameArt) return true;
  if (!entry.footer) return Boolean(next || (!entry.proposals.length && assessment.proposals.length));
  return gain && ["set", "number"].every(key => !entry.footer[key] || next[key] === entry.footer[key]);
}

function colScanRetryConflict(entry, answer) {
  const read = answer.read;
  if (!entry.footer || !read) return "";
  const [hit] = answer.proposals;
  const reference = hit?.how === COL_SCAN_REFERENCE_MATCH && deckScanPrintingSuggestion(read, answer.proposals);
  const changes = [];
  for (const [key, readings, label] of [["set", read.sets, "set"], ["number", read.numbers, "collector number"]]) {
    const before = entry.footer[key];
    const other = before && readings?.find(value => value.toUpperCase() !== before.toUpperCase());
    if (other) changes.push(`the ${label} as ${other} (previously ${before})`);
    else if (before && reference && !readings?.length && !colScanMatchesPrintedDetail(hit, key, before))
      changes.push(`a printing that disagrees with the earlier ${label} ${before}`);
  }
  return changes.join(" and ");
}

function colScanClearDisputedMarks(ctx, entry, read) {
  const loseFinish = read?.foil_conflict;
  const loseLanguage = read?.language_conflict && (entry.language || entry.footer?.language);
  if (!loseFinish && !loseLanguage) return;
  if (loseFinish) {
    if (entry.footer) { delete entry.footer.foil; delete entry.footer.nonfoil; }
    entry.foil = false; entry.nonfoil = false; entry.foil_conflict = true;
  }
  if (loseLanguage) {
    if (entry.footer) delete entry.footer.language;
    entry.language = "";
  }
  if (!entry.proposals) return;
  for (const p of entry.proposals) {
    if (loseLanguage) p.language = "";
    if (loseFinish) p.finish = "";
  }
  // The current result's buttons captured the old finish. The checklist will render fresh choices.
  if (ctx.currentUnsure === entry) {
    ctx.currentUnsure = ctx.resolving = null;
    clear(ctx.result);
  }
}

/** Combine observations only after the caller has established this is the same copy. */
function colScanMergeRetryMarks(ctx, entry, answer) {
  const previous = colScanMarkedFinish(entry.footer) || colScanMarkedFinish(entry);
  const read = answer.read;
  const marked = colScanMarkedFinish(read);
  // Missing text on a following photo cannot break a disagreement.
  if (entry.foil_conflict && read && !marked && !previous) {
    answer = {...answer, read: {...read, foil_conflict: true}};
  } else if (previous && read && !read.foil_conflict) {
    if (marked && marked !== previous)
      answer = {...answer, read: {...read, foil: false, nonfoil: false, foil_conflict: true}};
    else if (!marked)
      answer = {...answer, read: {...read, [previous]: true}};
  }
  const previousLanguage = entry.footer?.language || entry.language;
  if (read && previousLanguage && !read.language_conflict && previousLanguage !== read.language) {
    const language = read.language ? "" : previousLanguage;
    answer = {...answer, read: {...answer.read, language, language_conflict: Boolean(read.language)},
      proposals: answer.proposals.map(p => ({...p, language}))};
  }
  colScanClearDisputedMarks(ctx, entry, answer.read);
  return answer;
}

async function retryAuditPhoto(ctx, entry, footerOnly) {
  const current = () => colScanHere(ctx) && !ctx.auditReview && location.hash === ctx.route && colScanRetryExists(ctx, entry);
  if (!current() || !colScanVisible(ctx) || ctx.cameraReview || ctx.retryOpening || ctx.picking || (!ctx.live?.active && ctx.busy) ||
      (footerOnly && (!entry.footer || entry.printing || entry.needsFinish))) return;
  ctx.feedback.closeLatest?.();
  const label = colScanRetryLabel(entry), source = entry.source || `Photo ${entry.id}`;
  ctx.retryOpening = true;
  let request, borrowed;
  const interrupt = () => request?.controller.abort();
  const visibility = () => { if (document.hidden) interrupt(); };
  try {
    borrowed = await ctx.live?.pauseForRetry(current);
    if (!current() || !colScanVisible(ctx)) return;
    const photo = await colScanRetryPhoto(ctx, {footer: footerOnly, name: entry.footer?.name || "",
      evidence: entry.footer, source, current, borrowed});
    if (!photo || !current() || !colScanVisible(ctx)) return;
    if (!footerOnly && !colScanCanReplacePhoto(ctx, entry, photo)) {
      colScanSay(ctx, "warn", "This replacement photo needs more space. Review another card, then retry this copy.");
      return;
    }
    ctx.picking = true;
    const reading = () => ctx.captureRead === request && !request.controller.signal.aborted && current() && colScanVisible(ctx);
    request = {current: reading, controller: new AbortController()};
    ctx.captureRead = request;
    window.addEventListener("pagehide", interrupt);
    document.addEventListener("visibilitychange", visibility);
    colScanPhotoDisabled(ctx); drawScanFoot(ctx);
    colScanSay(ctx, "info", "Reading " + label + " again…");
    let answer = await colScanReadRequest({space: ctx.space, ...(ctx.audit ? {audit: true} : {}), photo,
      ...(footerOnly ? {footer: entry.footer} : {})}, {retryBusy: true, signal: request.controller.signal, current: reading});
    if (!reading()) return;
    if (answer?.ok !== true || answer.space !== ctx.space || !Array.isArray(answer.proposals) ||
        answer.proposals.some(p => !p?.name || !p.set || !p.collector_number)) throw Error("The retry could not be confirmed.");
    if (footerOnly) {
      const frame = ctx.reviewPhotos?.get(entry);
      const comparison = frame?.name === entry.footer.name ? frame.answer : null;
      const state = comparison?.symbol_state || entry.symbolState;
      if (state === "unmarked") answer = {...answer, symbol_state: state,
        unmarked_choices: comparison?.symbol_state ? comparison.unmarked_choices || [] : entry.unmarkedChoices};
    }
    let next = colScanFooterEvidence(answer, footerOnly ? entry.footer.name : null);
    const conflict = colScanRetryConflict(entry, answer);
    if (entry.footer && next?.name === entry.footer.name && !answer.frame_conflict && !conflict) {
      // A dispute supersedes the earlier observation, even when this retry adds no printing detail.
      answer = colScanMergeRetryMarks(ctx, entry, answer);
      next = colScanFooterEvidence(answer, next.name);
    }
    const assessment = colScanAssess(ctx, answer, entry.stackFinish);
    if (conflict || !colScanRetryImproves(entry, assessment, answer, next, !footerOnly)) {
      const different = !footerOnly && entry.footer && next && entry.footer.name !== next.name;
      const action = entry.card ? "Use Correct this scan to change the counted name." : "Use Find by name to change it.";
      const note = different ? `Retry read ${next.name}. The earlier scan of ${entry.footer.name} was kept. ${action}`
        : conflict ? `Retry read ${conflict}. The earlier scan was kept. Use ${entry.card ? "Choose printing" : "Find by name"} to confirm the physical copy.`
        : "Retry did not confirm more detail. The earlier scan was kept.";
      if ((different || conflict) && entry.card) {
        ctx.seq++; ctx.last = entry.card; ctx.currentUnsure = ctx.resolving = null;
        clear(ctx.result).append(colScanCorrectName(ctx, entry.card, {printingSuggestion: entry.printing},
          entry.source, entry.choices || [], entry));
      }
      colScanShowLiveRetry(ctx, entry);
      colScanSay(ctx, "warn", note); ctx.feedback.result("partial", label + " · " + note, source, entry.card);
      return;
    }
    ctx.seq++;
    let result;
    if (entry.card) {
      const card = entry.card, printing = assessment.sure ? assessment.suggestion?.printing : null;
      entry.footer = {...entry.footer, ...next};
      entry.choices = colScanMergeChoices(answer.proposals, entry.choices || []).slice(0, COL_SCAN_CHOICES).map(colScanProposal);
      if (printing) {
        countDeckScanPrinting(card, entry.printing, -1);
        countDeckScanPrinting(card, printing, 1);
        entry.printing = printing;
        colScanBindCapture(ctx, source, card, printing);
        if (printing.finish) colScanForgetCopy(ctx, entry);
      }
      ctx.currentUnsure = ctx.resolving = null;
      ctx.last = card;
      const details = printing ? colPrinting(printing) : [entry.footer.set, entry.footer.number].filter(Boolean).join(" ");
      ctx.lastLabel = [card.name, details].filter(Boolean).join(" · ");
      if (!footerOnly && !printing?.finish) colScanHoldPhoto(ctx, entry, photo, answer.visual?.corners);
      clear(ctx.result).append(colScanCorrectName(ctx, card, {printingSuggestion: entry.printing}, entry.source,
        entry.choices, printing?.finish ? null : entry));
      colScanSay(ctx, printing?.finish ? "info" : "warn", "Updated this copy: " + ctx.lastLabel +
        (printing ? "." : ". Check its printing."));
      drawScanPending(ctx); drawScanUnsure(ctx);
      colScanShowLiveRetry(ctx, printing?.finish ? null : entry);
      result = "added";
    } else {
      result = drawScanResult(ctx, answer, source, entry, footerOnly ? null : photo);
    }
    const cue = colScanReadFeedback(ctx, answer, result, source);
    ctx.feedback.result(cue.status, cue.label, source, ctx.last, cue.printing);
  } catch (error) {
    if (!request?.controller.signal.aborted && current() && colScanVisible(ctx)) {
      colScanSay(ctx, "warn", error.message + " The earlier scan was kept.");
      ctx.feedback.result("failed", label + " · Retry failed. The earlier scan was kept.", source);
    }
  } finally {
    // The replacement read gets the server before the remaining physical pile.
    borrowed?.resume();
    ctx.retryOpening = false;
    if (request) {
      window.removeEventListener("pagehide", interrupt);
      document.removeEventListener("visibilitychange", visibility);
      if (ctx.captureRead === request) ctx.captureRead = null;
      ctx.picking = false;
    }
    if (colScanHere(ctx) && !ctx.auditReview) {
      drawScanUnsure(ctx); drawScanFoot(ctx);
      if (request && colScanVisible(ctx) && !ctx.live?.active && !ctx.grid?.active)
        ctx.feedback.indicators.scrollIntoView?.({block: "nearest"});
    }
  }
}

function colScanCloseupPrompt(evidence) {
  const {set, number} = evidence || {};
  if (number && !set) return {title: "Rescan set code", subject: "set code", capture: "Capture set text",
    instruction: "Frame just the set code. Deck Lab already has collector number #" + number + "."};
  if (set && !number) return {title: "Rescan collector number", subject: "collector number", capture: "Capture collector number",
    instruction: "Frame just the collector number. Deck Lab already has the set code " + set.toUpperCase() + "."};
  return {title: "Rescan set and collector number", subject: "set code and collector number", capture: "Capture collector text",
    instruction: "Frame the set code and collector number together."};
}

/** Acquire one replacement image. The parent retains the counted copy until it accepts that image. */
async function colScanRetryPhoto(ctx, {footer, name, source, evidence, current, borrowed}) {
  const owner = () => colScanHere(ctx) && !ctx.auditReview && location.hash === ctx.route && current();
  if ((footer && !ctx.audit) || ctx.retryCaptureOpen || ctx.grid?.running || !owner() || !colScanVisible(ctx)) return null;
  ctx.retryCaptureOpen = true;
  try {
    return await new Promise(resolve => {
      let live, encoding = false;
      const prompt = footer ? colScanCloseupPrompt(evidence) : null;
      const sheet = colOpenSheet(prompt?.title || "Rescan whole card", {
        wide: true, onClose: photo => {
          ctx.retryCaptureSheet = null;
          live.stop();
          resolve(owner() ? photo || null : null);
        }
      });
      ctx.retryCaptureSheet = sheet;
      sheet.dialog.classList.add("card-scan-sheet");
      const here = () => owner() && !document.hidden && !sheet.closed &&
        [...document.querySelectorAll("dialog[open]")].at(-1) === sheet.dialog;
      const label = footer ? "Collector close-up" : "Card retry";
      const captureLabel = [source, label].filter(Boolean).join(" · ");
      const message = el("p", {class: "sub", role: "status"});
      const file = el("input", {type: "file", accept: "image/*", capture: "environment", class: "col-file col-scan-photo"});
      function capture() {
        message.className = "sub";
        message.textContent = captureLabel + " captured.";
        ctx.feedback.capture(captureLabel);
      }
      function failed(reason) {
        message.className = "box box-warn";
        message.textContent = reason;
        ctx.feedback.result("failed", captureLabel + " · " + reason, captureLabel);
      }
      live = colScanLive({isCurrent: here, canScan: () => here() && !encoding, canCapture: () => here() && !encoding,
        captureError: () => failed("The camera image could not be read. Capture this copy again or take a photo."),
        interrupted: () => { message.textContent = "Capture interrupted. Try this copy again."; },
        feedback: {unlock: ctx.feedback.unlock, detected: ctx.feedback.detected, capture},
        submit: (photo, valid) => { if (here() && valid()) sheet.close(photo); },
        retry: footer ? "footer" : "card", retrySource: source, borrowed, captureText: prompt?.capture});
      const fileLabel = footer ? "Take a close-up photo of the " + prompt.subject : "Take a new photo of the whole card";
      file.addEventListener("click", () => {
        if (!here()) return;
        ctx.feedback.unlock();
        // Hand the hardware to the phone's native camera when that input opens it.
        live.stop();
        borrowed?.stop();
      });
      file.addEventListener("change", async () => {
        const picked = file.files?.[0];
        if (!picked || !here() || encoding) return;
        encoding = true; file.disabled = true;
        capture();
        try {
          const photo = await colScanShrink(picked);
          if (here()) sheet.close(photo);
        } catch (error) {
          if (here()) failed(error.message || "This photo couldn't be read. Try this copy again.");
        } finally {
          encoding = false; file.disabled = false; file.value = ""; live.refresh();
        }
      });
      sheet.body.append(el("p", {text: [source, name].filter(Boolean).join(" · ") || "Retry this copy"}),
        el("p", {text: footer ? prompt.instruction + " Keep the text upright and in focus."
          + (evidence?.set ? "" : " If the card has only a set symbol, cancel the retry and choose its printing in the audit.")
          : "Frame the whole card with the name and collector details in focus."}),
        live.element, el("label", {class: "field col-file-field"}, el("span", {text: fileLabel}), file), message);
      sheetActions(sheet, [{text: "Cancel retry", value: "cancel", onclick: () => sheet.close()}]);
      if (borrowed?.stream) live.start();
    });
  } finally {
    ctx.retryCaptureOpen = false;
  }
}
