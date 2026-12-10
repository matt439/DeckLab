"use strict";

// Keep OCR evidence and candidate printings. Collection quantities, account identifiers
// and URLs in the ordinary API response do not belong in a portable camera recording.
function colScanDebugRecognition(answer) {
  const printings = rows => Array.isArray(rows) ? rows.slice(0, 36).map(p =>
    ({name: p?.name, set: p?.set, collector_number: p?.collector_number, how: p?.how,
      finish: p?.finish, finishes: p?.finishes})) : null;
  const read = answer?.read, visual = answer?.visual;
  return {ok: answer?.ok, unread: answer?.unread, message: answer?.message, lines: answer?.lines,
    read: read && {name: read.name, name_exact: read.name_exact, sets: read.sets, numbers: read.numbers,
      language: read.language, language_conflict: read.language_conflict, foil: read.foil,
      nonfoil: read.nonfoil, finish_confirmed: read.finish_confirmed, foil_conflict: read.foil_conflict},
    selected_frame: answer?.selected_frame, frame_conflict: answer?.frame_conflict,
    agreed_name: answer?.agreed_name, visual: visual && {names: visual.names, corners: visual.corners, confidence: visual.confidence},
    symbol_state: answer?.symbol_state,
    proposal_count: answer?.proposals?.length, proposals: printings(answer?.proposals),
    unmarked_choices: printings(answer?.unmarked_choices), diagnostics: answer?.diagnostics,
    recording_saved: answer?.recording_saved};
}

/** All capture paths use the existing one-photo recognition route and the same pending batch. */
async function colScanRead(ctx, photoBytes, current, source = "", singlePhoto = "", alternate = null, previous = null,
    stackFinish = previous?.stackFinish ?? ctx.stackFinish?.value ?? "") {
  if (ctx.busy || !ctx.reads || !current()) return "failed";
  if (!previous && ctx.unsure.length >= COL_SCAN_UNSURE_MAX) {
    const action = ctx.audit ? "Identify a photo, choose Keep for review, or discard it" : "Resolve or discard some";
    colScanSay(ctx, "warn", `Check these holds ${COL_SCAN_UNSURE_MAX} photos. ${action} before taking another photo.`);
    return "failed";
  }
  const seq = ++ctx.seq;
  const read = {current, controller: new AbortController(), previous};
  // A collector can discard one recording and start another while this read is queued or retrying.
  const recording = () => {
    const debug = ctx.live?.debug;
    return source && !previous && debug?.owns(source) ? debug : null;
  };
  let stage = "image";
  ctx.captureRead = read;
  ctx.lookingUpName = false;
  ctx.busy = true;
  ctx.input.disabled = true;
  ctx.currentUnsure = ctx.resolving = ctx.last = null;
  clear(ctx.result);
  drawScanUnsure(ctx); drawScanFoot(ctx);
  clear(ctx.message).append(loadingBox(previous ? "Retrying " + source + " from its saved photo…" : "Reading the card…"));
  let photo;
  try {
    photo = await photoBytes();
    if (!current() || !colScanHere(ctx, seq)) return "failed";
    stage = "request";
    recording()?.event("request", {source, alternate: Boolean(alternate)});
    let answer = await colScanReadRequest({space: ctx.space, photo, ...(alternate ? {alternate_photo: alternate} : {}),
      ...(ctx.audit ? {audit: true} : {}), ...recording()?.request(source)},
    {retryBusy: Boolean(previous || ctx.live?.active), signal: read.controller.signal, current: () => current() && colScanHere(ctx, seq),
      onRetry: details => recording()?.event("request-retry", {source, ...details})});
    if (!current() || !colScanHere(ctx, seq)) return "failed";
    stage = "response";
    if (answer?.ok !== true || answer.space !== ctx.space || !Array.isArray(answer.proposals)
        || answer.proposals.some(p => !p?.name || !p.set || !p.collector_number)
        || (answer.selected_frame != null && !(answer.selected_frame === "primary" || (alternate && answer.selected_frame === "alternate")))) {
      throw new Error("The card could not be confirmed for this collection. Scan it again.");
    }
    recording()?.recognition(source, colScanDebugRecognition(answer));
    if (previous && answer.unread) throw Error(answer.message || "Photo recognition is unavailable.");
    if (previous && !answer.frame_conflict) answer = colScanMergeRetryMarks(ctx, previous, answer);
    const selectedPhoto = answer.selected_frame === "alternate" ? alternate : photo;
    if (ctx.live?.active && !previous) ctx.lastLiveSettled = source;
    stage = "review";
    const result = drawScanResult(ctx, answer, source || (ctx.audit ? singlePhoto : ""), previous, read.forgetPhoto ? null : selectedPhoto, stackFinish);
    const feedback = colScanReadFeedback(ctx, answer, result, source || singlePhoto);
    ctx.feedback.result(feedback.status, feedback.label, source || singlePhoto, ctx.last, feedback.printing);
    recording()?.outcome(source, {status: feedback.status, result, label: feedback.label});
    return result;
  } catch (error) {
    if (current() && colScanHere(ctx, seq)) {
      const debug = recording();
      if (debug) {
        const match = /\b([a-z0-9-]+\.js)(?:\?v=[\w.-]+)?(:\d+:\d+)\b/i.exec(error?.stack || "");
        const file = match ? match[1] + match[2] : undefined;
        debug.error(source, {stage, name: error?.name, message: error?.message, status: error?.status, file});
      }
      colScanSay(ctx, "crit", error.message);
      if (previous) {
        previous.message = error.message;
        ctx.feedback.result("failed", source + " · " + error.message, source);
      } else if ((ctx.live?.active && source) || (singlePhoto && ctx.audit))
        colScanLiveFailure(ctx, source || singlePhoto, error.message, read.forgetPhoto ? null : photo, stackFinish);
      else ctx.feedback.result("failed", error.message);
    }
    return "failed";
  } finally {
    if (ctx.captureRead === read) ctx.captureRead = null;
    if (seq === ctx.seq) {
      ctx.busy = false; ctx.input.disabled = false; ctx.input.value = "";
      if (colScanHere(ctx)) {
        if (!previous && !current()) {
          clear(ctx.message);
          if (ctx.audit && singlePhoto && location.hash === ctx.route) {
            const entry = {id: ++ctx.nextPhoto, source: singlePhoto, message: "Photo interrupted. Identify this card or discard the capture.", proposals: []};
            ctx.unsure.push(entry);
            colScanShowLiveRetry(ctx, entry);
            ctx.feedback.result("review", singlePhoto + " was interrupted.");
          }
        }
        drawScanUnsure(ctx); drawScanFoot(ctx);
      }
    }
  }
}
