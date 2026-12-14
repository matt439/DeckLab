/* The capture cue means the physical card can move. The result arrives separately after recognition. */
"use strict";

/** A live capture contributes once to its target's first-pass workload. */
function colScanRecordFirstRead(ctx, source, review) {
  if ((ctx.audit && ctx.audit.mode !== "section") || !/^Live card \d+$/.test(source)) return;
  ctx.firstLiveChecks ||= new Map();
  if (ctx.firstLiveChecks.has(source)) return;
  ctx.firstLiveChecks.set(source, review);
  ctx.live?.debug?.firstRead?.(source, review);
}

function colScanRecordFinishChoice(ctx, source, resolved) {
  if (ctx.firstLiveChecks?.get(source) !== "finish_first") return;
  const review = resolved ? "finish_only" : "printing_check";
  ctx.firstLiveChecks.set(source, review);
  ctx.live?.debug?.finishChoice?.(source, review);
}

function colScanFirstPassSummary(ctx) {
  const total = ctx.firstLiveChecks?.size;
  if (!total) return "";
  const counts = {automatic: 0, printing_check: 0, finish_only: 0, finish_first: 0};
  for (const review of ctx.firstLiveChecks.values()) counts[review]++;
  const percent = thousands(100 * counts.printing_check / total, {maximumFractionDigits: 1});
  return ["First pass", plural(total, "live scan"), plural(counts.printing_check, "printing check") + ` (${percent}%)`,
    plural(counts.finish_only, "finish-only prompt"), counts.finish_first && plural(counts.finish_first,
      "finish choice pending", "finish choices pending")].filter(Boolean).join(" · ");
}

/** Expected scannable and hand-counted totals for an active audit target, or null when not supplied. */
function colScanExpectedCounts(ctx) {
  const rows = ctx.audit && !ctx.audit.unlisted && Array.isArray(ctx.audit.rows) ? ctx.audit.rows : null;
  if (!rows) return null;
  let cards = 0, manual = 0;
  for (const row of rows) {
    const qty = Number(row.quantity) || 0;
    if (row.manual) manual += qty;
    else cards += qty;
  }
  return {cards, manual};
}

function colScanTraySummary(ctx, cards, required, queued, optional) {
  const expected = colScanExpectedCounts(ctx);
  const total = cards + required + queued;
  const button = ctx.audit && expected && expected.cards > 0 ? `Review ${cards}/${expected.cards}` : `Review ${total}`;
  const counted = !ctx.audit ? `${cards} pending`
    : !expected ? `${cards} counted`
    : expected.cards > 0 ? `${cards} of ${expected.cards} expected` + (cards > expected.cards ? ` (${cards - expected.cards} over)` : "")
    : `${cards} counted · 0 expected`;
  const detail = [counted, expected?.manual ? `${expected.manual} by hand` : "",
    `${required} to check`, optional && plural(optional, "optional printing"),
    queued && `${queued} awaiting recognition`].filter(Boolean).join(" · ");
  return {button, detail, aria: `Review ${plural(total, "scanned card")}. ${detail}`};
}

/** Counting a deck copy by name and identifying its physical printing are separate outcomes. */
function colScanReadFeedback(ctx, answer, result, source) {
  const label = (...parts) => [source, ...parts].filter(Boolean).join(" · ");
  // The pending list keeps quantities and editions. The catalog response supplies the thumbnail.
  const displayPrinting = card => {
    const image = answer.proposals.find(p => p.set === card.set && p.collector_number === card.collector_number)?.img_small;
    return {...colScanCopyPrinting(card), img_small: image};
  };
  const counted = result === "added";
  if (answer.frame_conflict && counted && ctx.nameOnly)
    return {status: "partial", label: label("Counted " + ctx.last.name, "The frames disagree on the printing.")};
  if (colScanDisputed(answer)) return {status: "review", label: label(ctx.currentUnsure?.message || "Check which card was captured.")};
  if (!counted && ctx.currentUnsure?.finishCandidates?.length)
    return {status: "review", label: label(ctx.currentUnsure.message)};
  const conflict = colScanUnmarkedConflict(answer);
  if (conflict) return {status: counted && ctx.nameOnly ? "partial" : "review",
    label: label(counted && ctx.nameOnly ? "Counted " + ctx.last.name : "", conflict)};
  if (!ctx.audit) return {status: result, label: label(counted ? ctx.lastLabel : ctx.currentUnsure?.message || "Identify this card."),
    printing: counted ? displayPrinting(ctx.last) : null};
  const read = answer.read;
  const observed = deckScanPrintingSuggestion(read, answer.proposals);
  const printing = counted && !ctx.nameOnly ? ctx.last : ctx.currentUnsure?.needsFinish && observed
    ? {...observed.printing, finish: ""} : observed?.printing;
  const name = (counted && ctx.last?.name) || observed?.name || (read?.name_exact && read.name) || colScanStampedName(answer);
  const details = printing ? [printing.set.toUpperCase() + " " + printing.collector_number,
    COL_FINISH_WORDS[printing.finish]].filter(Boolean).join(" · ") :
    [read?.sets?.length === 1 && "Set read as " + read.sets[0], read?.numbers?.length === 1 && "Number read as " + read.numbers[0]]
      .filter(Boolean).join(" · ");
  if (counted && printing?.finish) return {status: "added", label: label(name, details), printing: displayPrinting(printing)};
  if (!counted && !name && answer.visual?.names?.length)
    return {status: "review", label: label("Artwork suggests " + answer.visual.names[0] + ". Check the card name.")};
  if (!answer.proposals.length && !name && !read?.sets?.length && !read?.numbers?.length) {
    return {status: "failed", label: label(answer.unread && answer.message || "No card identified. Retry this card or enter its name.")};
  }
  const checks = [];
  if (!name) checks.push("Check the card name.");
  if (!printing) {
    const missing = [];
    if (!read?.sets?.length) missing.push("set code");
    if (!read?.numbers?.length) missing.push("collector number");
    checks.push(answer.stamp_check || (missing.length ? "Unread " + missing.join(" and ") + "." : "Confirm the printing."));
  } else if (!printing.finish) checks.push("Choose the finish.");
  if (!checks.length) return {status: "review", label: label(name, ctx.currentUnsure?.message || "Check this card.")};
  return {status: "partial", label: label(counted ? "Counted " + name : name, details, checks.join(" "))};
}

function colScanFeedback(audit, onResult, onLeaveCopy) {
  const captured = el("p", {class: "col-scan-captured", role: "status", "aria-atomic": "true", hidden: true});
  const outcome = el("p", {class: "col-scan-outcome", role: "status", "aria-atomic": "true", hidden: true});
  const latestState = el("small", {class: "col-scan-latest-state"});
  const latestName = el("strong", {class: "col-scan-latest-name"});
  const latestDetail = el("small", {class: "col-scan-latest-detail"});
  const latestText = el("span", {class: "col-scan-latest-copy"}, latestState, latestName, latestDetail);
  const qtyBadge = el("span", {class: "col-scan-qty-badge", hidden: true});
  const latestToggle = el("button", {type: "button", class: "col-scan-latest-toggle",
    hidden: true, "aria-expanded": "false", onclick: () => {
      if (!latestToggle.hidden) disclose(latestToggle.getAttribute("aria-expanded") !== "true");
    }}, latestText, qtyBadge);
  const latestReading = el("span", {class: "col-scan-latest-reading", hidden: true});
  const latestRow = el("div", {class: "col-scan-latest-row", hidden: true}, latestReading, latestToggle);
  const resultRow = el("div", {class: "col-scan-outcome-row"}, outcome);
  const corrections = el("div", {class: "col-scan-live-actions"}, latestRow);
  const removal = el("p", {class: "col-scan-removal", role: "status", tabindex: "-1", hidden: true});
  const pendingReads = [];
  const audioOwner = {};
  colScanAudioRetain(audioOwner);
  const soundEnabled = colScanSoundEnabled();
  const sound = el("input", {type: "checkbox", checked: soundEnabled});
  sound.checked = soundEnabled;
  const hasAudio = colScanAudioSupported();
  const fineDesktop = typeof window.matchMedia === "function"
    && window.matchMedia("(hover: hover) and (pointer: fine)").matches
    && !window.matchMedia("(any-pointer: coarse)").matches;
  const vibration = typeof navigator.vibrate === "function" && !fineDesktop
    ? el("input", {type: "checkbox", checked: colScanVibrateEnabled()}) : null;
  if (vibration) {
    vibration.checked = colScanVibrateEnabled();
    vibration.addEventListener("change", () => colScanSetVibrateEnabled(vibration.checked));
  }
  let liveCues = null;
  let outcomeCard = null, waitingResult = null;
  const indicators = el("div", {class: "col-scan-indicators"}, captured, resultRow, corrections, removal);
  const test = el("button", {type: "button", class: "btn btn-quiet", text: "Test sound", disabled: !soundEnabled,
    onclick: async () => { await unlock(); colScanAudioCue("added"); }});
  const cueControls = hasAudio || vibration ? el("div", {class: "actions col-scan-sound"},
    hasAudio ? el("label", {class: "check"}, sound, " Sound cues") : null, hasAudio ? test : null,
    vibration ? el("label", {class: "check"}, vibration, " Vibrate on detection") : null) : null;
  const element = el("div", {class: "col-scan-feedback"}, indicators, cueControls);

  function syncLatestRow() {
    latestRow.hidden = latestToggle.hidden && latestReading.hidden && !latestRow.querySelector(".col-scan-undo");
  }

  function syncReading() {
    if (!pendingReads.length) {
      latestReading.hidden = true;
      latestReading.textContent = "";
    } else {
      const active = pendingReads[pendingReads.length - 1];
      const numbered = /^Live card (\d+)$/.exec(active);
      const short = numbered ? "#" + numbered[1] : active;
      latestReading.textContent = pendingReads.length > 1
        ? `Reading ${short}… (${pendingReads.length} in flight)`
        : `Reading ${short}…`;
      latestReading.hidden = false;
    }
    syncLatestRow();
  }

  function dropPending(predicate) {
    let changed = false;
    for (let i = pendingReads.length - 1; i >= 0; i--) {
      if (predicate(pendingReads[i])) { pendingReads.splice(i, 1); changed = true; }
    }
    if (changed) syncReading();
  }

  function syncSoundControls() {
    const enabled = colScanSoundEnabled();
    sound.checked = enabled;
    test.disabled = !enabled;
  }
  const unsubscribeAudio = colScanOnAudioChange(syncSoundControls);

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
      // Let an explicit Review or Retry take ownership before resuming the camera.
      if (onLeaveCopy) Promise.resolve().then(onLeaveCopy);
    }
  }

  function showLatest(source, status, name, detail, edition, quantity = 0, pulseQty = false) {
    latestToggle.dataset.source = source;
    latestToggle.hidden = false;
    latestState.textContent = status;
    latestName.textContent = name;
    latestDetail.textContent = detail;
    latestDetail.hidden = !detail;
    colScanUpdateQtyBadge(qtyBadge, quantity, pulseQty);
    latestToggle.setAttribute("aria-label", [status, name, detail, "Scan controls"].filter(Boolean).join(" · "));
    syncLatestRow();
    const oldImage = latestToggle.querySelector("img");
    if (oldImage && edition && oldImage.dataset.set === edition.set &&
        oldImage.dataset.number === String(edition.collector_number)) return;
    oldImage?.remove();
    if (edition?.img_small) {
      const image = colScanCandidateImage(edition);
      if (image) {
        image.setAttribute("class", "col-scan-latest-image col-scan-latest-thumb");
        image.classList.add("col-scan-latest-image", "col-scan-latest-thumb");
        image.dataset.set = edition.set;
        image.dataset.number = edition.collector_number;
        image.addEventListener("error", () => image.remove(), {once: true});
        latestToggle.insertBefore(image, latestText);
      }
    }
  }

  function clearLatest() {
    latestToggle.hidden = true;
    delete latestToggle.dataset.source;
    colScanUpdateQtyBadge(qtyBadge, 0);
    colScanClearData(latestRow, "state");
    colScanClearData(latestRow, "cue");
    colScanClearData(latestRow, "pulse");
    syncLatestRow();
    disclose(false);
  }

  function focusTrayAction() {
    const review = indicators.closest(".col-scan-camera-view")?.querySelector(".col-scan-tray-button");
    if (!latestToggle.hidden) latestToggle.focus({preventScroll: true});
    else if (review && !review.hidden) review.focus({preventScroll: true});
    else if (!removal.hidden) removal.focus({preventScroll: true});
  }

  function unlock() {
    return colScanAudioUnlock();
  }
  function close() {
    unsubscribeAudio();
    colScanAudioRelease(audioOwner);
    liveCues = null;
  }
  sound.addEventListener("change", () => {
    colScanSetSoundEnabled(sound.checked);
    if (sound.checked) unlock();
  });
  return {element, indicators, cueControls, outcome, resultRow, corrections, latestRow, latestReading, latestToggle, syncLatestRow,
    attachCues(next) { liveCues = next || null; },
    updateQty(source, quantity, pulse = true) {
      if (latestToggle.hidden || (source && latestToggle.dataset.source !== source)) return;
      colScanUpdateQtyBadge(qtyBadge, quantity, pulse);
      if (pulse && quantity >= 2) colScanPulseElement(latestRow, "duplicate");
    },
    unlock,
    ready() {
      liveCues?.clearSnap();
      liveCues?.pulse("ready");
      colScanAudioCue("ready");
    },
    closeLatest: () => disclose(false),
    detected() {
      if (!vibration?.checked || document.hidden) return;
      try { navigator.vibrate(25); } catch (_) { /* Browser or device policy may disable vibration. */ }
    },
    capture(label, instruction = "You can move the card.") {
      removal.hidden = true;
      captured.hidden = false;
      captured.dataset.source = label;
      delete captured.dataset.settled;
      colScanPulseElement(captured, "capture");
      clear(captured).append(el("strong", {text: label + " captured"}), el("span", {class: "col-scan-capture-help", text: ". " + instruction}));
      if (label && !pendingReads.includes(label)) pendingReads.push(label);
      syncReading();
      liveCues?.showSnap(colScanSnapText(label));
      liveCues?.pulse("capture");
      colScanAudioCue("capture");
    },
    removed(source, text, focus) {
      const belongs = label => label === source || label?.startsWith(source + " · ");
      dropPending(belongs);
      if (belongs(waitingResult?.source)) waitingResult = null;
      if (belongs(captured.dataset.source)) captured.hidden = true;
      if (!outcome.dataset.source || belongs(outcome.dataset.source)) {
        outcome.hidden = true;
        onResult?.();
      }
      if (belongs(latestToggle.dataset.source)) clearLatest();
      removal.hidden = false;
      removal.textContent = text;
      if (focus) focusTrayAction();
    },
    clearCounted(card, source) {
      if (waitingResult && waitingResult.card === card && (!source || source === waitingResult.source)) waitingResult = null;
      if (outcome.hidden || card !== outcomeCard || (source && source !== outcome.dataset.source)) return;
      if (captured.dataset.source === outcome.dataset.source) captured.hidden = true;
      outcome.hidden = true; outcomeCard = null;
      const focused = indicators.contains(document.activeElement) && latestToggle.getAttribute("aria-expanded") === "true";
      onResult?.();
      clearLatest();
      if (focused) focusTrayAction();
    },
    result(status, label, source, card, printing) {
      if (source) dropPending(item => item === source || source.startsWith(item + " · "));
      const visualCue = status === "added" && card?.quantity >= 2 ? "duplicate" : colScanNormalizeCue(status);
      if (source && (source === captured.dataset.source || captured.dataset.source?.startsWith(source + " · "))) {
        captured.dataset.settled = "true";
        colScanPulseElement(captured, visualCue);
      }
      if (status === "review" || status === "partial" || status === "failed") {
        liveCues?.clearSnap();
        liveCues?.pulse(visualCue);
      }
      const result = {status, label, source, card, printing};
      // The active read can finish while an earlier copy's correction controls are open.
      if (latestToggle.getAttribute("aria-expanded") === "true" && latestToggle.dataset.source !== source)
        waitingResult = result;
      else showResult(result);
      colScanAudioCue(status);
    },
    close, focusTrayAction,
  };

  function showResult({status, label, source, card, printing}) {
    outcome.hidden = false;
    outcomeCard = card;
    outcome.dataset.source = source || "";
    outcome.dataset.state = status;
    const action = status === "partial" ? "◐ Partial scan" : status === "confirmed" ? "✓ Printing confirmed" :
      status === "added" ? audit ? "✓ Card counted" : "✓ Staged to add"
      : status === "review" ? "? Check this card" : "! Scan failed";
    const numbered = /^Live card (\d+)$/.exec(source || "");
    if (numbered && status === "added" && label.startsWith(source + " · ")) {
      const brief = (audit ? "✓ Counted #" : "✓ Staged #") + numbered[1];
      clear(outcome).append(el("strong", {class: "col-scan-outcome-brief", text: brief}),
        el("strong", {class: "col-scan-outcome-full", text: action + " · " + source}), label.slice(source.length));
    } else clear(outcome).append(el("strong", {text: action}), " · " + label);
    const compactStatus = status === "added" ? audit ? "✓ Counted" : "✓ Staged" : action;
    const statusLine = [compactStatus, numbered ? "#" + numbered[1] : source].filter(Boolean).join(" ");
    const message = source && label.startsWith(source + " · ") ? label.slice(source.length + 3) : label;
    const edition = printing?.set ? printing : card?.set ? card : null;
    const [first, ...rest] = message.split(" · ");
    const name = card?.name || first || action;
    let detail = card?.name && first !== card.name && first !== "Counted " + card.name ? message : rest.join(" · ");
    if (edition && (status === "added" || status === "confirmed")) {
      detail = [edition.set.toUpperCase() + " " + edition.collector_number, COL_FINISH_WORDS[edition.finish]]
        .filter(Boolean).join(" · ");
    }
    const quantity = (status === "added" || status === "confirmed") && card?.quantity >= 2 ? card.quantity : 0;
    const rowCue = status === "added" && quantity >= 2 ? "duplicate" : colScanNormalizeCue(status);
    showLatest(source || "", statusLine, name, detail, edition, quantity, quantity >= 2);
    colScanSetData(latestRow, "state", status);
    colScanPulseElement(latestRow, rowCue);
    onResult?.(source, card, printing);
  }
}

/** Bind the button to the presentation the collector saw, even if OCR finishes out of order. */
function colScanDrawUndo(ctx) {
  if (!ctx.feedback?.corrections) return;
  const capture = ctx.live?.active && ctx.lastCapture;
  colScanDrawEarlierCaptures(ctx, capture);
  const available = capture && (!capture.card || ctx.pending.includes(capture.card));
  let button = ctx.captureUndo;
  if (button && (!available || button.capture !== capture)) {
    const focused = document.activeElement === button;
    button.remove();
    ctx.captureUndo = button = null;
    ctx.feedback.syncLatestRow?.();
    if (focused && ctx.live?.active) ctx.feedback.focusTrayAction();
  }
  if (!available) return;
  const text = `Undo ${capture.source.replace(/^Live card /, "#")}`;
  if (!button) {
    button = ctx.captureUndo = el("button", {type: "button", class: "btn col-scan-undo", text, onclick: event => {
        const control = event.currentTarget;
        if (capture !== ctx.lastCapture || !colScanControlHere(ctx, control, ctx.live?.active)) return;
        const focused = document.activeElement === control;
        const name = [capture.source, colScanUndoCardName(ctx, capture)].filter(Boolean).join(" · ");
        if (colScanUndoCapture(ctx, capture)) {
          const scope = ctx.audit?.mode === "section" ? "this section count" : ctx.audit ? "this count" : "this batch";
          ctx.feedback.removed(capture.source, `${name} removed from ${scope}.`, focused && ctx.live?.active && colScanVisible(ctx));
        }
      }});
    button.capture = capture;
    (ctx.feedback.latestRow || ctx.feedback.corrections).append(button);
  }
  ctx.feedback.syncLatestRow?.();
  // A newer capture may still be in the queue while an earlier result is being corrected.
  // Move the control visually so focus stays on the same button as its result arrives.
  const latest = ctx.feedback.latestToggle;
  button.classList.toggle("col-scan-undo-queued", !latest.hidden && capture.source !== latest.dataset.source);
  button.setAttribute("aria-label", [text, colScanUndoCardName(ctx, capture)].filter(Boolean).join(" · "));
}

/** Select a particular queued presentation; a read that finishes must never select its neighbour. */
function colScanDrawEarlierCaptures(ctx, latest) {
  const sources = (ctx.live?.queuedSources || []).filter(source =>
    source !== latest?.source && ctx.captures?.get(source)?.state === "reading");
  let group = ctx.earlierCaptures;
  if (!sources.length) {
    if (group) {
      const focused = group.contains(document.activeElement);
      group.remove();
      ctx.earlierCaptures = null;
      if (focused && ctx.live?.active) ctx.feedback.focusTrayAction();
    }
    return;
  }
  if (!group) {
    const select = el("select", {"aria-label": "Earlier capture to withdraw"},
      el("option", {value: "", text: "Choose an earlier capture"}));
    const withdraw = el("button", {type: "button", class: "btn", text: "Withdraw", disabled: true, onclick: event => {
      const source = select.value;
      if (ctx.lastCapture?.source === source || ctx.captures.get(source)?.state !== "reading" ||
          ctx.cameraReview?.panel || ctx.retryOpening || !colScanControlHere(ctx, event.currentTarget, true)) return;
      if (!ctx.live.withdraw(source)) return;
      colScanDiscardCapture(ctx, source);
      ctx.live.debug?.review(source, "undone");
      ctx.firstLiveChecks?.delete(source);
      ctx.feedback.removed(source, source + " withdrawn.", false);
      if (group.isConnected) select.focus();
      else if (ctx.captureUndo?.isConnected) ctx.captureUndo.focus({preventScroll: true});
    }});
    select.addEventListener("change", () => { withdraw.disabled = !select.value; });
    group = ctx.earlierCaptures = el("div", {class: "actions col-scan-earlier-captures", role: "group",
      "aria-label": "Withdraw an earlier capture"}, select, withdraw);
    ctx.feedback.corrections.append(group);
  }
  const select = group.querySelector("select"), selected = select.value;
  const remaining = new Set(sources);
  for (const option of select.querySelectorAll("option")) {
    if (option.value && !remaining.delete(option.value)) option.remove();
  }
  for (const source of remaining) select.append(el("option", {value: source, text: source}));
  select.value = sources.includes(selected) ? selected : "";
  group.querySelector("button").disabled = !select.value;
}

function colScanOwnsCountedCapture(ctx, card, source) {
  return (ctx.nameOnly ? ctx.deckCaptures : ctx.printingCaptures)?.get(card)?.has(source);
}

/** Manual duplicates inherit the displayed read's edition and keep their origin after the next read. */
function colScanShowCopies(ctx, source, card) {
  colScanDrawUndo(ctx);
  const previous = ctx.copyStepper;
  const available = ctx.live?.active && card && /^Live card \d+$/.test(source) && colScanOwnsCountedCapture(ctx, card, source);
  const printing = available && (ctx.nameOnly ? ctx.deckCaptures?.get(card)?.get(source) : colScanCopyPrinting(card));
  if (available && previous?.source === source && previous.card === card &&
      colKey(previous.printing || {}) === colKey(printing || {})) {
    colScanDrawCopies(ctx);
    return;
  }
  previous?.group.remove();
  ctx.copyStepper = null;
  if (!available) return;
  const identity = [card.name, printing?.set && colPrinting(printing), printing?.finish === "nonfoil" && COL_FINISH_WORDS.nonfoil,
    source].filter(Boolean).join(" · ");
  const count = el("span", {role: "status", "aria-atomic": "true"});
  const button = (text, label, delta) => el("button", {type: "button", class: "btn", text,
    "aria-label": label + identity, onclick: event => change(delta, event.currentTarget)});
  const minus = button("−1", "Remove one copy of ", -1), plus = button("+1", "Add one identical copy of ", 1);
  const number = source.replace("Live card ", "#");
  const group = el("div", {class: "col-scan-copy-stepper", role: "group", "aria-label": "Copies of " + identity},
    minus, el("div", {class: "col-scan-copy-label"}, el("small", {text: number}), count), plus);
  const target = ctx.copyStepper = {source, card, printing, count, group, minus, plus, copies: 1};
  ctx.feedback.corrections.insertBefore(group, ctx.feedback.corrections.firstChild);
  colScanDrawCopies(ctx);

  function change(delta, control) {
    if (ctx.copyStepper !== target || control.disabled || !ctx.live?.active || ctx.retryOpening || ctx.cameraReview ||
        !colScanOwnsCountedCapture(ctx, card, source) || !colScanControlHere(ctx, control, true)) return;
    if (delta < 0 && target.copies === 1) {
      ctx.firstLiveChecks?.delete(source);
      const focused = document.activeElement === control;
      if (ctx.lastCapture?.source === source) ctx.lastCapture = null;
      if (ctx.last === card) { ctx.last = null; clear(ctx.result); }
      colScanDiscardCapture(ctx, source);
      takeScanCard(ctx, card, printing, source);
      ctx.feedback.removed(source, `${identity} removed from this ${ctx.audit ? "count" : "batch"}.`, focused);
      return;
    }
    if (!colScanCount(ctx, card.quantity + delta)) return;
    if (!colScanChangeManual(card, {manual: "duplicate", origin: source, printing}, delta)) {
      colScanDrawCopies(ctx);
      return;
    }
    card.quantity += delta;
    if (ctx.nameOnly) countDeckScanPrinting(card, printing, delta);
    drawScanPending(ctx);
  }
}

function colScanDrawCopies(ctx) {
  const target = ctx.copyStepper;
  if (!target) return;
  if (!ctx.live?.active || !colScanOwnsCountedCapture(ctx, target.card, target.source)) {
    target.group.remove();
    ctx.copyStepper = null;
    return;
  }
  const disabled = Boolean(ctx.picking || ctx.cameraReview || ctx.retryOpening);
  const duplicates = colScanManualOptions(ctx, target.card).find(group => group.manual === "duplicate" &&
    group.origin === target.source && colKey(group.printing || {}) === colKey(target.printing || {}));
  target.copies = 1 + (duplicates?.quantity || 0);
  target.minus.disabled = disabled;
  target.plus.disabled = disabled || target.card.quantity >= (ctx.audit ? Number.MAX_SAFE_INTEGER : 999);
  const previousLabel = target.count.textContent;
  const label = plural(target.copies, "copy", "copies");
  if (previousLabel !== label) {
    target.count.textContent = label;
    if (previousLabel) ctx.feedback.updateQty?.(target.source, target.card.quantity, true);
  }
}

/** A finish correction belongs to the displayed recognition result. Undo belongs to the latest presentation. */
function colScanDrawFinish(ctx) {
  const feedback = ctx.feedback;
  if (!feedback?.resultRow) return;
  const capture = ctx.finishCapture;
  const available = ctx.audit && capture?.printing?.finish && ctx.pending.includes(capture.card) &&
    !feedback.outcome.hidden && feedback.outcome.dataset.source === capture.source;
  const alternatives = available ? colScanFinishOptions(ctx, capture.card, capture.printing)
    .filter(finish => finish !== capture.printing.finish) : [];
  const previous = ctx.finishAction;
  const disabled = Boolean(ctx.picking || ctx.cameraReview || ctx.retryOpening || (ctx.busy && !ctx.live?.active));
  const version = alternatives.length ? [colKey(capture.printing), ...alternatives].join("|") : "";
  if (previous && version && previous.version === version && previous.capture === capture && previous.card === capture.card) {
    previous.control.disabled = disabled;
    return;
  }
  previous?.control.remove();
  ctx.finishAction = null;
  if (!alternatives.length) return;

  const {source, card} = capture;
  const printing = {...capture.printing};
  const edition = printing.set.toUpperCase() + " " + printing.collector_number;
  const where = source.replace(/^(?:Live card|Photo) (\d+)$/, "#$1");
  const action = alternatives.length === 1 ? "Mark " + COL_FINISH_WORDS[alternatives[0]].toLowerCase() : "Change finish";
  const label = action + " · " + where;
  const attrs = {class: "col-scan-finish", disabled, "aria-label": [label, source, card.name, edition].join(" · ")};
  function change(event, finish) {
    const control = event.currentTarget;
    if (control.tagName === "SELECT") control.value = "";
    if (ctx.finishAction?.control !== control || ctx.finishCapture !== capture || capture.card !== card ||
        colKey(capture.printing) !== colKey(printing) || !alternatives.includes(finish) || ctx.cameraReview ||
        ctx.retryOpening || !colScanControlHere(ctx, control, ctx.live?.active)) return;
    const focused = document.activeElement === control;
    const showingCard = ctx.last === card && !ctx.busy && !ctx.resolving && !ctx.lookingUpName;
    const corrected = colScanChangeOneFinish(ctx, card, printing, finish, source);
    if (!corrected) return;
    const updated = {...printing, finish};
    const details = [source, corrected.name, edition, COL_FINISH_WORDS[finish]].join(" · ");
    feedback.result("confirmed", details, source, corrected, updated);
    drawScanPending(ctx);
    if (showingCard) colScanSay(ctx, "info", details);
    if (focused) ctx.finishAction?.control.focus({preventScroll: true});
  }
  const control = alternatives.length === 1
    ? el("button", {...attrs, class: "btn col-scan-finish", type: "button", text: label,
        onclick: event => change(event, alternatives[0])})
    : el("select", {...attrs, onchange: event => change(event, event.currentTarget.value)},
        el("option", {value: "", text: label}), alternatives.map(value => el("option", {value, text: COL_FINISH_WORDS[value]})));
  ctx.finishAction = {capture, card, version, control};
  feedback.resultRow.append(control);
}

const COL_SCAN_CAMERA_HINTS = {
  glare: "Tilt the card slightly to move the reflection off the lettering.",
  dark: "Light the card from the side so the name and bottom line are visible.",
  blur: "Steady the phone. If the text stays blurry, move back a little.",
  clipped: "Move back slightly so all four card edges stay in view.",
  movement: "Rest the card on a table and steady the phone.",
};

/** These outlines are in sensor coordinates, like the tracked card rim. Each fresh
 * measurement replaces the last. The shutter and selected stills never depend on them. */
function colScanGlareOverlay() {
  const labels = {title: "card name", symbol: "set symbol area", collector: "collector text"};
  const fields = Object.keys(labels).map(field => {
    const edge = svgEl("polygon", {"vector-effect": "non-scaling-stroke"});
    const mark = svgEl("polygon", {"vector-effect": "non-scaling-stroke"});
    return {field, edge, mark, seen: false, group: svgEl("g", {"data-field": field, hidden: true}, edge, mark)};
  });
  const element = svgEl("svg", {class: "col-scan-glare-overlay", viewBox: "0 0 1000 1000",
    preserveAspectRatio: "none", "aria-hidden": "true", hidden: true}, fields.map(f => f.group));
  let words = "";
  function observe(regions = []) {
    const shown = [];
    for (const f of fields) {
      const region = regions.find(r => r.field === f.field);
      if (region && f.seen) {
        const points = region.corners.map(([x, y]) => Math.round(x*1000) + "," + Math.round(y*1000)).join(" ");
        f.edge.setAttribute("points", points);
        f.mark.setAttribute("points", points);
        f.group.removeAttribute("hidden");
        shown.push(labels[f.field]);
      } else if (f.seen) {
        f.group.setAttribute("hidden", "");
        f.edge.removeAttribute("points");
        f.mark.removeAttribute("points");
      }
      f.seen = Boolean(region);
    }
    if (shown.length) element.removeAttribute("hidden");
    else if (words) element.setAttribute("hidden", "");
    if (shown.length > 1 && shown[0] === "card name") shown[0] = "name";
    const last = shown.pop();
    const area = shown.length ? shown.join(", ") + " and " + last : last;
    words = area ? "Glare over the " + area + ". Tilt the card slightly." : "";
  }
  return {element, observe, clear: () => observe(), get words() { return words; }};
}

function colScanFrameHint(session, state, frame, corners) {
  if (state === "steady") {
    if (session.textIssue === "focus") return null;
    return COL_SCAN_CAMERA_HINTS[session.textIssue] || COL_SCAN_CAMERA_HINTS.movement;
  }
  if (state === "align" && corners?.length === 4) {
    if (corners.some(([x, y]) => x < 0 || x >= COL_LIVE_WIDTH || y < 0 || y >= COL_LIVE_HEIGHT))
      return "Move back until all four card edges fit inside the corners.";
    const [a, b, c, d] = corners;
    if (Math.hypot(b[0] - a[0] + c[0] - d[0], b[1] - a[1] + c[1] - d[1]) < COL_LIVE_WIDTH)
      return "Move closer so the card fills the corners.";
    return "Hold the phone parallel to the card so all four edges are visible.";
  }
  // On opening the camera, even the first learned "background" can be a card
  // too dark to outline. Once a usable view has arrived, keep the ordinary
  // empty mat quiet. A few bright letters suffice for the finer text check.
  if (state === "waiting" && session.detector) {
    const opening = !session.seenLitGuide && !Number.isFinite(session.lastCapture);
    if (!opening && (!session.detector.empty || session.detector.atBackground)) return null;
    let lit = 0;
    for (const value of frame) {
      if (value > 45 && ++lit > frame.length * .015) {
        session.seenLitGuide = true;
        return null;
      }
    }
    if (opening || !colLivePlainFrame(frame)) return COL_SCAN_CAMERA_HINTS.dark;
  }
  return null;
}

function colScanObserveHint(session, words, now, textIssue) {
  const hint = session.cameraHint ||= {};
  if (words !== hint.candidate) {
    hint.candidate = words;
    hint.since = now;
  }
  // Give ordinary handheld movement time to settle before asking someone to
  // put the card down. A measured problem with the lettering can be shown sooner.
  let delay = 650;
  if (!words) delay = 240;
  else if (textIssue) delay = 140;
  else if (words === COL_SCAN_CAMERA_HINTS.movement) delay = 2000;
  if (now - hint.since >= delay) hint.shown = words;
}

/** A manual whole-card retry has a shutter throughout. Use the same frame
 * checks to help the collector decide when to tap it. */
function colScanObserveRetryHint(view, video, guide, outline, now, glare, cues = null) {
  const inGuide = outline?.guideCorners && colLiveInGuide(outline.guideCorners);
  if (!inGuide) {
    glare.clear();
    cues?.observePrinting(outline?.quad, null, false);
  }
  if (view.hintSampleAt != null && now - view.hintSampleAt < 180) return;
  view.hintSampleAt = now;
  let words = null, issue;
  if (outline?.guideCorners) {
    if (!inGuide) {
      words = colScanFrameHint(view, "align", null, outline.guideCorners);
    } else {
      const crop = colOutlineStillCrop(video, guide, outline.quad);
      view.qualityCanvas ||= document.createElement("canvas");
      try {
        const quality = colLiveTextQuality(view.qualityCanvas, video, crop, [], outline.quad);
        glare.observe(quality.glareRegions);
        cues?.observePrinting(outline.quad, quality, false);
        issue = quality.issue;
      } catch (_) {
        glare.clear();
        cues?.clearPrinting();
      } // A failed preview measurement still leaves the manual shutter available.
      words = COL_SCAN_CAMERA_HINTS[issue] || null;
    }
  } else cues?.clearPrinting();
  colScanObserveHint(view, words, now, issue);
}

/** The detector can lose an edge for a frame while the phone moves. Keep the
 * physical instruction readable without delaying a capture or a release. */
function colScanMovementPrompt(session, state, ready, retry, now, frame, corners) {
  const captured = Number.isFinite(session.lastCapture);
  if (state !== "align") session.alignSince = null;
  if (state === "clear") {
    session.cameraHint = null;
    session.holdUntil = 0;
    const clear = retry || !captured || session.rearmAfterRetry;
    if (!clear && now - session.lastCapture >= 1800) {
      return {state: "wait-clear", words: "Clear the corners to scan next."};
    }
    return {state: "clear", words: clear ? "Move the previous card out. Leave the corners empty." :
      "Move card out for next."};
  }
  if (state === "waiting" && !ready) {
    session.cameraHint = null;
    return {state, words: "Leave the corners empty for a moment."};
  }
  if (state === "steady") session.holdUntil = now + 350;
  if (frame) colScanObserveHint(session, colScanFrameHint(session, state, frame, corners), now,
    state === "steady" && session.textIssue && session.textIssue !== "focus");
  const hint = session.cameraHint?.shown;
  if (hint) return {state: ready ? "ready" : state, words: hint};
  if (now < session.holdUntil) return {state: "steady", words: "Hold still until the check mark."};
  if (state === "align") {
    session.alignSince ??= now;
    if (now - session.alignSince >= 200) return {state, words: "Fit all four card edges inside the corners."};
  }
  const card = retry ? "this card" : captured ? "the next card" : "a card";
  const words = "Place " + card + " inside the corners" + (session.crop?.sideways ? ", top to the left." : ", upright.");
  return {state: ready ? "ready" : state === "align" ? "waiting" : state, words};
}

/** The sensor image, top tools and bottom tray have separate layout areas. A
 * close-up retry borrows the stream and only needs its dedicated shutter. */
function colScanCameraChrome(retry, status, previewSlot, shutter, settings, end, hudActions = null, printingCue = null) {
  const controls = el("div", {class: "actions col-scan-camera-controls"});
  const cameraView = el("div", {class: "col-scan-camera-view"});
  if (retry) {
    controls.append(shutter, settings, end);
    if (printingCue) cameraView.append(status, previewSlot, printingCue, controls);
    else cameraView.append(status, previewSlot, controls);
    return {cameraView};
  }
  for (const button of [end, settings]) {
    const label = el("span", {class: "col-scan-camera-label", text: button.textContent});
    clear(button).append(label);
  }
  end.setAttribute("aria-label", "Stop camera");
  const modeSlot = el("div", {class: "col-scan-mode-slot"});
  const targetSlot = el("div", {class: "col-scan-target-slot"});
  const hudCount = el("span", {class: "col-scan-hud-count", hidden: true, "aria-live": "off"});
  const topCenter = el("div", {class: "col-scan-top-center"}, targetSlot, hudCount);
  // Only the unused margins of mismatched sensor/screen ratios need a soft fill.
  // Sample the same playing video at low resolution; no additional camera/decoder.
  const ambient = el("canvas", {class: "col-scan-camera-ambient", "aria-hidden": "true"});
  const tray = el("div", {class: "col-scan-camera-tray"}, modeSlot, shutter);
  const rightTools = hudActions || settings;
  controls.append(end, topCenter, rightTools);
  if (printingCue) cameraView.append(ambient, previewSlot, controls, printingCue, status, tray);
  else cameraView.append(ambient, previewSlot, controls, status, tray);
  return {cameraView, modeSlot, targetSlot, hudCount, tray, ambient};
}
