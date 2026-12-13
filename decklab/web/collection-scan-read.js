"use strict";

// A target owns these small records for its lifetime. Photos are retained separately under the byte limit.
function colScanAcceptCapture(ctx, source, filename) {
  const capture = {id: ++ctx.nextPhoto, source, state: "reading", attempt: 0};
  if (filename) capture.filename = filename;
  if (source) ctx.captures.set(source, capture);
  return capture;
}

function colScanDiscardCapture(ctx, source) {
  const capture = ctx.captures?.get(source);
  if (capture) capture.state = "discarded";
}

function colScanInterruptedCapture(ctx, capture, message, stackFinish) {
  if (capture.state !== "reading") return;
  capture.state = "needs-check";
  capture.attempt++;
  const {id, source} = capture;
  const entry = {id, source, capture, message, stackFinish, proposals: []};
  ctx.unsure.push(entry);
  colScanRecordFirstRead(ctx, source, "printing_check");
  return entry;
}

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
    selected_frame: answer?.selected_frame, frame_conflict: answer?.frame_conflict, name_conflict: answer?.name_conflict,
    collector_conflict: answer?.collector_conflict, stamp_check: answer?.stamp_check,
    agreed_name: answer?.agreed_name, visual: visual && {names: visual.names, corners: visual.corners, confidence: visual.confidence},
    symbol_state: answer?.symbol_state,
    proposal_count: answer?.proposals?.length, proposals: printings(answer?.proposals),
    unmarked_choices: printings(answer?.unmarked_choices), diagnostics: answer?.diagnostics,
    recording_saved: answer?.recording_saved};
}

/** All capture paths use the existing one-photo recognition route and the same pending batch. */
async function colScanRead(ctx, capture, photoBytes, current, {singlePhoto = false, alternate, previous,
    stackFinish = previous?.stackFinish ?? ctx.stackFinish?.value ?? ""} = {}) {
  if (ctx.busy || !ctx.reads || !current()) return "failed";
  if (!previous && ctx.unsure.length >= COL_SCAN_UNSURE_MAX) {
    colScanSay(ctx, "warn", `Check these holds ${COL_SCAN_UNSURE_MAX} photos. Resolve or discard one before taking another photo.`);
    return "failed";
  }
  if (previous ? capture.state !== "needs-check" || !ctx.unsure.includes(previous) : capture.state !== "reading") return "failed";
  const source = capture.source || `Photo ${capture.id}`;
  const seq = ++ctx.seq, attempt = ++capture.attempt;
  capture.state = "reading";
  if (previous) colScanRecordFinishChoice(ctx, source, false);
  const read = {current, controller: new AbortController(), previous, capture, singlePhoto, stackFinish};
  const reading = () => current() && colScanHere(ctx, seq) && !read.controller.signal.aborted
    && capture.attempt === attempt && capture.state === "reading";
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
    if (!reading()) return "failed";
    stage = "request";
    recording()?.event("request", {source, alternate: Boolean(alternate)});
    let answer = await colScanReadRequest({space: ctx.space, photo, ...(alternate ? {alternate_photo: alternate} : {}),
      ...(ctx.audit ? {audit: true} : {}), ...recording()?.request(source)},
    {retryBusy: Boolean(previous || ctx.live?.active), signal: read.controller.signal, current: reading,
      onRetry: details => recording()?.event("request-retry", {source, ...details})});
    if (!reading()) return "failed";
    stage = "response";
    if (answer?.ok !== true || answer.space !== ctx.space || !Array.isArray(answer.proposals)
        || answer.proposals.some(p => !p?.name || !p.set || !p.collector_number)
        || (answer.selected_frame != null && !(answer.selected_frame === "primary" || (alternate && answer.selected_frame === "alternate")))) {
      throw new Error("The card could not be confirmed for this collection. Scan it again.");
    }
    if (!ctx.nameOnly) {
      answer = await colScanCompleteFinishes(answer, read.controller.signal);
      if (!reading()) return "failed";
    }
    recording()?.recognition(source, colScanDebugRecognition(answer));
    if (previous && answer.unread) throw Error(answer.message || "Photo recognition is unavailable.");
    if (previous && !colScanDisputed(answer)) {
      answer = colScanMergeRetryMarks(previous, answer);
      colScanClearDisputedMarks(ctx, previous, answer.read);
    }
    const selectedPhoto = answer.selected_frame === "alternate" ? alternate : photo;
    if (ctx.live?.active && !previous) ctx.lastLiveSettled = source;
    stage = "review";
    const result = drawScanResult(ctx, answer, source, previous, read.forgetPhoto ? null : selectedPhoto, stackFinish, capture);
    const feedback = colScanReadFeedback(ctx, answer, result, source);
    ctx.feedback.result(feedback.status, feedback.label, source, ctx.last, feedback.printing);
    recording()?.outcome(source, {status: feedback.status, result, label: feedback.label,
      storage_review: ctx.firstLiveChecks?.get(source), ...(stackFinish ? {stack_finish: stackFinish} : {})});
    return result;
  } catch (error) {
    if (reading()) {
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
      } else if (ctx.live?.active || singlePhoto) {
        colScanLiveFailure(ctx, source, error.message, read.forgetPhoto ? null : photo, stackFinish);
      } else {
        ctx.feedback.result("failed", source + " · " + error.message, source);
      }
    }
    return "failed";
  } finally {
    if (previous && capture.state === "reading" && capture.attempt === attempt) capture.state = "needs-check";
    if (ctx.captureRead === read) ctx.captureRead = null;
    if (seq === ctx.seq) {
      ctx.busy = false; ctx.input.disabled = false; ctx.input.value = "";
      if (colScanHere(ctx)) {
        if (!previous && !current()) {
          clear(ctx.message);
          if (singlePhoto && location.hash === ctx.route) {
            const entry = colScanInterruptedCapture(ctx, capture, "Photo interrupted. Identify this card or discard the capture.", stackFinish);
            if (entry) {
              colScanShowLiveRetry(ctx, entry);
              ctx.feedback.result("review", source + " was interrupted.", source);
            }
          }
        }
        drawScanUnsure(ctx); drawScanFoot(ctx);
      }
    }
  }
}

function colScanCanvas(width, height, longSide) {
  const scale = Math.min(1, longSide / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  return canvas;
}

/** The photo as JPEG bytes (base64 by default, or binary Blob when options.binary is set). */
async function colScanShrink(file, options = {}) {
  let picture;
  try { picture = await createImageBitmap(file, { imageOrientation: "from-image" }); }
  catch (_) { throw new Error("That photo couldn't be opened. Take it again."); }
  const canvas = colScanCanvas(picture.width, picture.height, COL_SCAN_SIDE);
  try {
    canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
  } finally { picture.close(); }
  try { return await colScanEncodeCanvas(canvas, COL_SCAN_QUALITY, options); }
  finally { canvas.width = canvas.height = 1; }
}

/** Trigger best-effort background server GPU/VLM warm-up when live scanning begins. */
function colScanWarmScanner(space) {
  if (!space || typeof apiWrite !== "function") return;
  try {
    Promise.resolve(apiWrite("/api/collection/scan-warm", {space}, "POST", {wakeHop: false})).catch(() => {});
  } catch (_) { /* Warm-up must never interrupt camera startup. */ }
}

function colScanIsBlob(value) {
  return typeof Blob === "function" && value instanceof Blob;
}

function colScanPhotoChars(photo) {
  if (!photo) return 0;
  return typeof photo === "string" ? photo.length : 4 * Math.ceil((photo.size || 0) / 3);
}

function colScanSupportsMultipart() {
  return typeof FormData === "function" && typeof Blob === "function";
}

async function colScanPhotoBase64(photo) {
  if (!photo || typeof photo === "string") return photo || "";
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("That photo couldn't be read. Take it again."));
    reader.readAsDataURL(photo);
  });
  return url.slice(url.indexOf(",") + 1);
}

function colScanMultipartBody(body) {
  const {photo, alternate_photo, ...rest} = body;
  const meta = {profile: state.profile && state.profile.id, ...rest};
  const form = new FormData();
  form.append("meta", JSON.stringify(meta));
  form.append("photo", photo, "primary.jpg");
  if (alternate_photo && !meta.footer) form.append("alternate_photo", alternate_photo, "alternate.jpg");
  return form;
}

async function colScanJpeg(canvas, quality = COL_SCAN_QUALITY) {
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
  if (!blob) throw new Error("That photo couldn't be made smaller to send. Take it again.");
  return blob;
}

async function colScanEncodeCanvas(canvas, quality = COL_SCAN_QUALITY, {binary = false} = {}) {
  const {width, height} = canvas;
  let blob = await colScanJpeg(canvas, quality);
  if (blob.size > COL_SCAN_MAX && Math.max(width, height) > COL_SCAN_SMALL_SIDE) {
    // The live camera may already be drawing the next card. Use the captured JPEG for this retry.
    const small = colScanCanvas(width, height, COL_SCAN_SMALL_SIDE);
    const still = await createImageBitmap(blob);
    try {
      small.getContext("2d").drawImage(still, 0, 0, small.width, small.height);
      blob = await colScanJpeg(small, quality);
    } finally {
      still.close();
      small.width = small.height = 1;
    }
  }
  if (blob.size > COL_SCAN_MAX) throw new Error("That photo is still more than 4 MiB once made smaller. Take it again.");
  if (binary && colScanSupportsMultipart() && colScanIsBlob(blob)) return blob;
  return colScanPhotoBase64(blob);
}
