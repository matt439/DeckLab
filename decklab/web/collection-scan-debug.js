/* One opt-in recording in this scan sheet. Transfer and download are explicit actions. */
"use strict";

const COL_SCAN_DIAGNOSTIC_BODY_MAX = 8 * 1024 * 1024;
const COL_SCAN_DIAGNOSTIC_TRACE_MAX = 24 * 1024;
const COL_SCAN_SERVER_BATCH_LIMIT = 20;
const COL_SCAN_LOCAL_BATCH_LIMIT = 100;

function colScanLuma64(frame) {
  return frame ? btoa(String.fromCharCode(...frame)) : undefined;
}

function colScanDiagnosticJsonBytes(value) {
  return new TextEncoder().encode(JSON.stringify(value)).length;
}

function colScanBoundTrace(summary) {
  const trace = summary.diagnostics;
  if (!trace?.length || colScanDiagnosticJsonBytes(trace) <= COL_SCAN_DIAGNOSTIC_TRACE_MAX) return summary;
  let room = COL_SCAN_DIAGNOSTIC_TRACE_MAX - 2;
  const keep = entry => {
    const bytes = colScanDiagnosticJsonBytes(entry) + 1;
    if (bytes > room) return false;
    room -= bytes;
    return true;
  };
  // Always try to retain the final decision, with as many earlier steps as fit before it.
  const final = trace.at(-1), keepFinal = keep(final);
  const selected = trace.slice(0, -1).filter(keep);
  if (keepFinal) selected.push(final);
  return {...summary, diagnostics: selected, diagnostics_abbreviated: true};
}

function colScanServerRecording(report) {
  const captures = report.captures.map(({photo, alternate_photo, images_omitted, ...entry}) => entry);
  return {...report, transfer: "server", captures};
}

function colScanDebugIdentity(card, printing = card) {
  return {name: card?.canonical_name || card?.name, set: printing?.set,
    collector_number: printing?.collector_number, finish: printing?.finish};
}

function colScanDebugEnabled() {
  if (typeof state !== "undefined" && (typeof isAdminProfile === "function"
      ? Boolean(state?.profile && isAdminProfile()) : state?.profile?.role === "admin")) return true;
  try {
    const hash = location.hash || "";
    const hashQuery = hash.includes("?") ? hash.slice(hash.indexOf("?") + 1) : "";
    if (new URLSearchParams(location.search || "").get("debug") === "1"
        || new URLSearchParams(hashQuery).get("debug") === "1") return true;
    const store = globalThis.localStorage || window?.localStorage;
    if (store?.getItem?.("decklab_scan_debug") === "1") return true;
  } catch (_) { /* storage or URL unavailable */ }
  return false;
}

function colScanDebug({space, current = () => true, ownerCurrent = current, onStart, onChange} = {}) {
  const canSend = () => space === HOME_SPACE && typeof globalThis.crypto?.getRandomValues === "function" &&
    (canScanNewCopies(space) || canAuditCollection(space));
  const info = el("p", {class: "sub", text: canSend()
    ? "Record up to 20 scans in 10 minutes. During recording, Deck Lab holds the original scan photos on the server. Send diagnostics to PC saves the photos, camera decisions and scan results together."
    : "Record up to 100 card scans in 10 minutes. The private download includes card photos, camera decisions and scan results."});
  const status = el("p", {class: "sub", role: "status", "aria-atomic": "true", hidden: true});
  const control = (label, action, hidden = true, extra = "") => el("button", {type: "button", class: extra ? "btn " + extra : "btn", text: label, hidden,
    onclick({currentTarget: button}) {
      if (!current()) return;
      const focused = document.activeElement === button;
      action();
      // Camera startup and the phone settings panel may already have moved focus.
      if (focused && button.hidden && current() && (document.activeElement === button || document.activeElement === document.body))
        [record, end, send, save].find(next => !next.hidden && !next.disabled)?.focus({preventScroll: true});
    }});
  const record = control("Record scans", begin, false, "btn-quiet col-scan-diag-record");
  const end = control("Stop recording", () => finishCaptures("manual"));
  const send = control("Send diagnostics to PC", sendDiagnostics);
  const save = control("Download scan recording", download);
  const forget = control("Discard recording", discard);
  const details = el("details", {class: "col-scan-diag-details"}, el("summary", {text: "Diagnostics"}),
    info, el("div", {class: "actions"}, end, send, save, forget), status);
  const element = el("section", {class: "col-scan-debug", "aria-label": "Scan diagnostics", hidden: !colScanDebugEnabled()}, details, record);

  let report = null, started = 0, timer, imageChars = 0, lastSample = -Infinity, sampledSearch = false, sampledCorners = false;
  let session, sending, reviewRevision = 0, sentRevision;
  const requestTimes = new Map();
  const open = () => Boolean(report && report.duration_ms === undefined);
  const active = () => open() && !report.capture_end_reason;
  const elapsed = () => Math.max(0, Math.round(performance.now() - started));
  const captureFor = source => open() && ownerCurrent() && report.captures.find(c => c.source === source);
  const pendingCount = () => report.captures.filter(c => !c.outcome && !c.error).length;

  function draw(words = "") {
    const hasReport = Boolean(report);
    record.hidden = hasReport;
    end.hidden = !active();
    send.hidden = !session || open() || !canSend();
    send.disabled = Boolean(sending) || sentRevision === reviewRevision;
    save.hidden = !hasReport || active();
    forget.hidden = !hasReport;
    forget.textContent = hasReport && sentRevision !== undefined ? "Clear local recording" : "Discard recording";
    status.hidden = !words;
    status.textContent = words;
    details.open = hasReport || Boolean(words);
  }

  function discard() {
    clearTimeout(timer);
    sending?.abort();
    sending = undefined;
    session = undefined;
    requestTimes.clear();
    report = null;
    draw();
    onChange?.("idle");
  }

  function deadline(delay, action) {
    clearTimeout(timer);
    const owner = report;
    const id = setTimeout(() => { if (report === owner && timer === id) action(); }, delay);
    timer = id;
  }

  function begin() {
    if (report || !current()) return;
    started = performance.now();
    lastSample = -Infinity;
    sampledSearch = sampledCorners = false;
    imageChars = 0;
    reviewRevision = 0;
    sentRevision = undefined;
    requestTimes.clear();
    session = canSend() ? Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),
      byte => byte.toString(16).padStart(2, "0")).join("") : undefined;
    report = {format: "decklab-scan-debug", version: 2, events: [], dropped_events: 0,
      motion: [], dropped_motion: 0, samples: [], captures: []};
    deadline(10 * 60 * 1000, () => finishCaptures("time-limit"));
    draw("Recording. Scan your cards, then choose Stop recording.");
    onStart?.();
    if (active()) onChange?.("recording");
  }

  function event(type, details = {}) {
    if (!(active() && current()) && !captureFor(details.source)) return;
    if (report.events.length >= 160) {
      // Keep the build and starting camera state alongside the most recent decisions.
      const firstTransient = report.events.findIndex(e => e.type !== "session" && e.type !== "camera");
      report.events.splice(Math.max(0, firstTransient), 1);
      report.dropped_events++;
    }
    report.events.push({...details, ms: elapsed(), type});
  }

  // Retain the initial detector snapshot and its contiguous input sequence for replay.
  function motion(action, details = {}, at = performance.now()) {
    if (!active() || !current()) return;
    if (report.motion.length === 1200) { report.dropped_motion++; return; }
    report.motion.push({...details, ms: at - started, action});
  }

  function snapshot(d) {
    if (!d) { motion("off"); return; }
    const now = performance.now();
    motion("snapshot", {autoStart: true, luma: colScanLuma64(d.empty), anchor: colScanLuma64(d.anchor), latched: d.latched,
      samples: d.samples, stableAge: d.anchor ? now - d.stableSince : undefined,
      prevSteady: d.prevSteady ? {luma: colScanLuma64(d.prevSteady.frame), age: now - d.prevSteady.now,
        guideCorners: d.prevSteady.guideCorners} : undefined,
      capturedScene: colScanLuma64(d.capturedScene) ?? null, clearedScene: colScanLuma64(d.clearedScene),
      capturedPatch: colScanLuma64(d.capturedPatch), emptyCandidate: colScanLuma64(d.emptyCandidate),
      verifiedSurface: colScanLuma64(d.verifiedSurface),
      anchorGuideCorners: d.anchor ? d.anchorGuideCorners : undefined,
      surfaceAge: d.surfaceSince == null ? undefined : now - d.surfaceSince, outlineSettling: d.outlineSettling,
      surfaceSamples: d.surfaceSince == null ? undefined : d.surfaceSamples,
      surfaceOutlines: d.surfaceSince == null ? undefined : d.surfaceOutlines,
      clearAge: d.clearSince == null ? undefined : now - d.clearSince}, now);
  }

  function sample(details, makePhoto, outlineInput) {
    if (!active() || !current()) return;
    const ms = elapsed(), samples = report.samples;
    // A quick auto-capture may finish before the ordinary sampling interval.
    // Retain the first search, the first detected border and the capture tick.
    if (ms - lastSample < 1500 && details.state !== "capture" &&
        !(outlineInput && !sampledSearch) && !(outlineInput?.corners && !sampledCorners)) return;
    lastSample = ms;
    // Retain the latest views of the presented card if it is taken out again.
    let replace = samples.findIndex(frame => frame.background);
    if (samples.length === 3 && replace < 0 && details.background) return;
    // Keep an outlined view of the card when a later frame only shows the play surface.
    if (replace < 0 && !outlineInput?.corners) replace = samples.findIndex(frame => !frame.outline_input?.corners);
    const entry = {...details, ms};
    try {
      const url = makePhoto(), prefix = "data:image/jpeg;base64,";
      if (url?.startsWith(prefix) && url.length > prefix.length && url.length <= prefix.length + 192 * 1024)
        entry.photo = url.slice(prefix.length);
    } catch (_) { /* A camera switch can interrupt the JPEG snapshot. */ }
    if (!entry.photo) {
      event("sample-unavailable");
      if (!outlineInput) return;
      // Keep a usable recognition input alongside grayscale-only detector samples.
      if (samples.length === 3 && samples.filter(frame => frame.photo).length === 1 && samples[Math.max(0, replace)].photo)
        replace = samples.findIndex(frame => !frame.photo);
    }
    if (outlineInput) {
      try {
        entry.outline_input = {...outlineInput, luma: btoa(String.fromCharCode(...outlineInput.luma))};
        sampledSearch = true;
        sampledCorners ||= Boolean(outlineInput.corners);
      } catch (_) {
        event("outline-sample-unavailable");
        if (!entry.photo) return;
      }
    }
    if (samples.length === 3) samples.splice(Math.max(0, replace), 1);
    samples.push(entry);
  }

  function capture(source, details = {}) {
    const limit = session ? COL_SCAN_SERVER_BATCH_LIMIT : COL_SCAN_LOCAL_BATCH_LIMIT;
    if (!active() || !current() || !source || report.captures.length >= limit || captureFor(source)) return;
    report.captures.push({...details, ms: elapsed(), source});
    if (report.captures.length === limit) finishCaptures("capture-limit");
    else draw(`Recording · ${plural(report.captures.length, "scan")} captured. Choose Stop recording when finished.`);
  }

  function request(source) {
    const capture = captureFor(source);
    if (!capture) return {};
    if (!capture.outcome && !capture.error && capture.request_ms === undefined) {
      requestTimes.set(source, performance.now());
      capture.request_ms = elapsed();
    }
    return {diagnostics: true, ...(session && canSend()
      ? {recording: {id: session, capture: report.captures.indexOf(capture) + 1}} : {})};
  }

  function images(source, photo, alternate) {
    const capture = captureFor(source);
    if (!capture || capture.error || capture.outcome || capture.photo || capture.images_omitted) return;
    // Reserve room for the detector trace, guide samples and results in the 64 MiB replay file.
    const chars = colScanPhotoChars(photo) + colScanPhotoChars(alternate);
    if (imageChars + chars > 48 * 1024 * 1024) { capture.images_omitted = true; return; }
    imageChars += chars;
    const owner = report;
    const store = (field, value) => {
      if (!value) return;
      if (!colScanIsBlob(value)) { capture[field] = value; return; }
      colScanPhotoBase64(value).then(encoded => {
        if (report === owner && !capture.images_omitted) capture[field] = encoded;
      }).catch(() => {});
    };
    store("photo", photo);
    store("alternate_photo", alternate);
  }

  function recognition(source, summary) {
    const capture = captureFor(source);
    if (!capture || capture.error || capture.outcome) return;
    const startedAt = requestTimes.get(source);
    if (startedAt != null) {
      capture.response_ms = Math.max(0, Math.round(performance.now() - startedAt));
      requestTimes.delete(source);
    }
    capture.recognition = colScanBoundTrace(summary);
  }

  function choices(source, proposals) {
    const capture = captureFor(source);
    if (capture) capture.shown_choices = proposals.map(p => ({...colScanDebugIdentity(p), how: p.how}));
  }

  function appendReview(capture, detail) {
    const entries = capture.review ||= [];
    if (entries.length >= 8) entries.shift();
    entries.push({ms: elapsed(), ...detail});
    const alreadySent = sentRevision === reviewRevision;
    reviewRevision++;
    if (alreadySent) draw("Recording updated with your review. Send diagnostics again to include it.");
  }

  function review(source, action, card, printing) {
    const capture = ownerCurrent() && report?.captures.find(c => c.source === source);
    if (capture) appendReview(capture, {action, ...colScanDebugIdentity(card, printing)});
  }

  function firstRead(source, review) {
    const capture = ownerCurrent() && report?.captures.find(c => c.source === source);
    if (capture && !capture.storage_review) capture.storage_review = review;
  }

  function finishChoice(source, review) {
    const capture = ownerCurrent() && report?.captures.find(c => c.source === source);
    if (capture?.storage_review !== "finish_first") return;
    capture.storage_review = review;
    appendReview(capture, {action: "finish-question", outcome: review});
  }

  function beginTilt(source) {
    const recording = report;
    const capture = ownerCurrent() && recording?.captures.find(c => c.source === source);
    if (!capture) return;
    const startMs = elapsed();
    let finished = false;
    return (outcome, name, printing) => {
      if (finished || report !== recording || !ownerCurrent()) return;
      finished = true;
      appendReview(capture, {action: "guided-tilt", outcome, duration_ms: elapsed() - startMs,
        ...colScanDebugIdentity({name}, printing)});
    };
  }

  function outcome(source, summary) {
    settle(source, "outcome", summary);
  }

  function error(source, details) {
    settle(source, "error", details);
  }

  function settle(source, field, details) {
    const capture = captureFor(source);
    if (!capture || capture.outcome || capture.error) return;
    const startedAt = requestTimes.get(source);
    if (startedAt != null && capture.response_ms === undefined) {
      capture.response_ms = Math.max(0, Math.round(performance.now() - startedAt));
    }
    requestTimes.delete(source);
    capture[field] = details;
    if (report.capture_end_reason) waitingForResults();
  }

  function waitingForResults() {
    const pending = pendingCount();
    if (!pending) { stop(report.capture_end_reason); return; }
    draw(`Waiting for ${plural(pending, "scan result")}. Download now to save the results available so far.`);
  }

  function finishCaptures(reason) {
    if (!active()) return;
    if (!ownerCurrent()) { discard(); return; }
    report.capture_end_reason = reason;
    report.capture_end_ms = elapsed();
    deadline(45000, () => stop("recognition-timeout"));
    waitingForResults();
    if (open()) onChange?.("finishing");
  }

  function stop(reason = "stopped") {
    if (!open()) return;
    if (!ownerCurrent()) { discard(); return; }
    clearTimeout(timer);
    report.duration_ms = elapsed();
    report.end_reason = reason;
    const pending = pendingCount();
    const omitted = report.captures.filter(c => c.images_omitted).length;
    draw(`Recording ready · ${plural(report.captures.length, "scan")} captured.` +
      (pending ? ` Recognition was unfinished for ${plural(pending, "scan")}.` : "") +
      (omitted ? ` The phone download omits photos for ${plural(omitted, "scan")} because of its size limit.` : ""));
    onChange?.("ready");
  }

  async function sendDiagnostics() {
    if (!session || open() || !current() || !canSend() || sending || sentRevision === reviewRevision) return;
    const owner = report, revision = reviewRevision, controller = new AbortController();
    sending = controller;
    draw("Sending diagnostics to the Deck Lab PC…");
    try {
      const recording = colScanServerRecording(owner), data = {space, session, recording};
      if (colScanDiagnosticJsonBytes({profile: state.profile?.id, ...data}) > COL_SCAN_DIAGNOSTIC_BODY_MAX)
        throw new Error("This recording is too large to send. Download it or record a smaller batch.");
      const answer = await apiWrite("/api/collection/scan-diagnostics", data, "POST", {signal: controller.signal});
      if (report !== owner || !ownerCurrent()) return;
      if (answer?.ok !== true || typeof answer.id !== "string" || !answer.id || answer.captures !== recording.captures.length ||
          !Number.isInteger(answer.with_photos) || answer.with_photos < 0 || answer.with_photos > answer.captures)
        throw new Error("The PC did not confirm that it saved the recording.");
      sentRevision = revision;
      const saved = answer.captures ? `Diagnostics saved. ${answer.with_photos} of ${answer.captures} scans have server photos.`
        : "Camera diagnostics saved. No cards were captured.";
      draw(`${saved} Recording ID ${answer.id}.` +
        (sentRevision !== reviewRevision ? " Send again to include your latest review." : ""));
    } catch (error) {
      if (report === owner && ownerCurrent()) draw(error?.message || "The diagnostics could not be sent. Try again.");
    } finally {
      if (sending === controller) {
        sending = undefined;
        send.disabled = sentRevision === reviewRevision;
      }
    }
  }

  function download() {
    if (!report || active() || !current()) return;
    let url;
    try {
      const snapshot = open() ? {...report, duration_ms: elapsed(), end_reason: "download-before-results"} : report;
      url = URL.createObjectURL(new Blob([JSON.stringify(snapshot)], {type: "application/json"}));
      const stamp = new Date().toISOString().replace(/[:.]/g, "-");
      const link = el("a", {href: url, download: "decklab-scan-debug-" + stamp + ".json"});
      document.body.append(link);
      try { link.click(); } finally { link.remove(); }
      draw(open() ? `Partial download requested. Waiting for ${plural(pendingCount(), "scan result")}. Download again when ready.`
        : "Download requested. You can download this recording again until you discard it or close the scan.");
    } catch (_) {
      draw("The download could not start. Keep the scan open and try Download scan recording again.");
    } finally {
      if (url) setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  }

  return {element, get active() { return active(); }, owns: source => Boolean(captureFor(source)),
    event, motion, snapshot, sample, capture, request, images, recognition, choices, review, firstRead, finishChoice,
    beginTilt, outcome, error, stop, discard};
}
