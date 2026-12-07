/* The capture cue means the physical card can move. The result arrives separately after recognition. */
"use strict";

/** Counting a deck copy by name and identifying its physical printing are separate outcomes. */
function colScanReadFeedback(ctx, answer, result, source) {
  const label = (...parts) => [source, ...parts].filter(Boolean).join(" · ");
  const counted = result === "added";
  if (answer.frame_conflict && counted && ctx.nameOnly)
    return {status: "partial", label: label("Counted " + ctx.last.name, "The frames disagree on the printing.")};
  if (answer.frame_conflict) return {status: "review", label: label(ctx.currentUnsure?.message || "Check which card was captured.")};
  if (!ctx.audit) return {status: result, label: label(counted ? ctx.lastLabel : ctx.currentUnsure?.message || "Identify this card.")};
  const read = answer.read;
  const observed = deckScanPrintingSuggestion(read, answer.proposals);
  const printing = counted && !ctx.nameOnly ? ctx.last : observed?.printing;
  const name = (counted && ctx.last?.name) || observed?.name || (read?.name_exact && read.name);
  const details = printing ? [printing.set.toUpperCase() + " " + printing.collector_number,
    COL_FINISH_WORDS[printing.finish]].filter(Boolean).join(" · ") :
    [read?.sets?.length === 1 && "Set read as " + read.sets[0], read?.numbers?.length === 1 && "Number read as " + read.numbers[0]]
      .filter(Boolean).join(" · ");
  if (counted && printing?.finish) return {status: "added", label: label(name, details), printing};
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
    checks.push(missing.length ? "Unread " + missing.join(" and ") + "." : "Confirm the printing.");
  } else if (!printing.finish) checks.push("Choose the finish.");
  if (!checks.length) return {status: "review", label: label(name, ctx.currentUnsure?.message || "Check this card.")};
  return {status: "partial", label: label(counted ? "Counted " + name : name, details, checks.join(" "))};
}

function colScanFeedback(audit, onResult) {
  const captured = el("p", {class: "col-scan-captured", role: "status", "aria-atomic": "true", hidden: true});
  const outcome = el("p", {class: "col-scan-outcome", role: "status", "aria-atomic": "true", hidden: true});
  const resultRow = el("div", {class: "col-scan-outcome-row"}, outcome);
  const corrections = el("div", {class: "col-scan-live-actions"});
  const removal = el("p", {class: "col-scan-removal", role: "status", tabindex: "-1", hidden: true});
  const sound = el("input", {type: "checkbox", checked: true});
  sound.checked = true;
  const Audio = window.AudioContext || window.webkitAudioContext;
  let audio = null, captureEnd = 0;
  let outcomeCard = null;
  const indicators = el("div", {class: "col-scan-indicators"}, captured, resultRow, corrections, removal);
  const test = el("button", {type: "button", class: "btn btn-quiet", text: "Test sound",
    onclick: async () => { await unlock(); cue("added"); }});
  const soundControls = Audio ? el("div", {class: "actions col-scan-sound"}, el("label", {class: "check"}, sound, " Sound cues"), test) : null;
  const element = el("div", {class: "col-scan-feedback"}, indicators, soundControls);

  // Mobile browsers require a user gesture before audio can play. Unlock on the
  // camera/file control itself, before any permissions prompt or image decoding.
  async function unlock() {
    if (!sound.checked || !Audio) return;
    try {
      audio ||= new Audio();
      if (audio.state !== "running") await audio.resume();
    } catch (_) { /* Reading and visual feedback still work. */ }
  }
  function cue(status) {
    if (!sound.checked || audio?.state !== "running") return;
    const notes = status === "ready" ? [1040] : status === "capture" ? [640] : status === "added" || status === "confirmed" ? [660, 990]
      : status === "failed" ? [240, 240, 240] : [620, 390];
    try {
      const start = status === "capture" ? audio.currentTime : Math.max(audio.currentTime, captureEnd);
      if (status === "capture") captureEnd = start + .12;
      notes.forEach((frequency, index) => {
        const at = start + .13 * index, end = at + .10;
        const tone = audio.createOscillator(), level = audio.createGain();
        tone.frequency.value = frequency;
        level.gain.setValueAtTime(.15, at);
        level.gain.exponentialRampToValueAtTime(.001, end);
        tone.connect(level); level.connect(audio.destination);
        tone.onended = () => { tone.disconnect(); level.disconnect(); };
        tone.start(at); tone.stop(end);
      });
    } catch (_) { /* Audio output can vanish when devices disconnect. */ }
  }
  function close() {
    audio?.close().catch(() => {});
    audio = null; captureEnd = 0;
  }
  sound.addEventListener("change", () => {
    test.disabled = !sound.checked;
    if (sound.checked) unlock(); else close();
  });
  return {element, indicators, soundControls, outcome, resultRow, corrections, unlock, ready: () => cue("ready"),
    capture(label, instruction = "You can move the card.") {
      removal.hidden = true;
      captured.hidden = false;
      captured.dataset.source = label;
      delete captured.dataset.settled;
      clear(captured).append(el("strong", {text: label + " captured"}), el("span", {class: "col-scan-capture-help", text: ". " + instruction}));
      cue("capture");
    },
    removed(source, text, focus) {
      const belongs = label => label === source || label?.startsWith(source + " · ");
      if (belongs(captured.dataset.source)) captured.hidden = true;
      if (!outcome.dataset.source || belongs(outcome.dataset.source)) {
        outcome.hidden = true;
        onResult?.();
      }
      removal.hidden = false;
      removal.textContent = text;
      if (focus) removal.focus({preventScroll: true});
    },
    clearCounted(card, source) {
      if (outcome.hidden || card !== outcomeCard || (source && source !== outcome.dataset.source)) return;
      if (captured.dataset.source === outcome.dataset.source) captured.hidden = true;
      outcome.hidden = true; outcomeCard = null;
      onResult?.();
    },
    result(status, label, source, card, printing) {
      if (source && (source === captured.dataset.source || captured.dataset.source?.startsWith(source + " · "))) {
        captured.dataset.settled = "true";
      }
      outcome.hidden = false;
      outcomeCard = card;
      outcome.dataset.source = source || "";
      outcome.dataset.state = status;
      const action = status === "partial" ? "◐ Partial scan" : status === "confirmed" ? "✓ Printing confirmed" :
        status === "added" ? audit ? "✓ Card counted" : "✓ Staged to add"
        : status === "review" ? "? Check this card" : status === "skipped" ? "Photo skipped" : "! Scan failed";
      clear(outcome).append(el("strong", {text: action}), " · " + label);
      onResult?.(source, card, printing);
      if (status !== "skipped") cue(status);
    },
    close,
  };
}

/** Bind the button to the presentation the collector saw, even if OCR finishes out of order. */
function colScanDrawUndo(ctx) {
  if (!ctx.feedback?.corrections) return;
  const capture = ctx.live?.active && ctx.lastCapture;
  const label = capture && colScanUndoLabel(ctx);
  let button = ctx.captureUndo;
  if (button && (!label || button.capture !== capture)) {
    button.remove();
    ctx.captureUndo = button = null;
  }
  if (!label) return;
  if (!button) {
    button = ctx.captureUndo = el("button", {type: "button", class: "btn col-scan-undo",
      text: "Undo last scan · " + capture.source.replace(/^Live card /, ""), onclick: event => {
        const control = event.currentTarget;
        if (capture !== ctx.lastCapture || !colScanControlHere(ctx, control, ctx.live?.active)) return;
        const focused = document.activeElement === control;
        const name = colScanUndoLabel(ctx);
        if (colScanUndoCapture(ctx, capture)) {
          const scope = ctx.audit?.mode === "section" ? "this section count" : ctx.audit ? "this count" : "this batch";
          ctx.feedback.removed(capture.source, `${name} removed from ${scope}.`, focused && ctx.live?.active && colScanVisible(ctx));
        }
      }});
    button.capture = capture;
    ctx.feedback.corrections.append(button);
  }
  button.setAttribute("aria-label", "Undo last scan · " + label);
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
