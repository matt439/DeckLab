/* One opt-in recording in this scan sheet. Transfer and download are explicit actions. */
"use strict";

const COL_SCAN_DIAGNOSTIC_BODY_MAX = 8 * 1024 * 1024;
const COL_SCAN_DIAGNOSTIC_PHOTO_ROOM = 768 * 1024;
const COL_SCAN_DIAGNOSTIC_TRACE_MAX = 24 * 1024;

function colScanDiagnosticJsonBytes(value) {
  return new TextEncoder().encode(JSON.stringify(value)).length;
}

function colScanDiagnosticBytes(recording, space) {
  return colScanDiagnosticJsonBytes({profile: state.profile?.id, space, recording});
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

function colScanCompactRecording(report, space) {
  const captures = report.captures.map(({photo, alternate_photo, ...entry}) => {
    if (photo) Object.assign(entry, {images_omitted: true, images_omitted_reason: "compact"});
    if (entry.recognition?.diagnostics?.length)
      entry.recognition = {...entry.recognition, diagnostics: undefined, diagnostics_omitted_reason: "compact"};
    return entry;
  });
  const snapshot = {...report, transfer: "compact", captures};
  let room = COL_SCAN_DIAGNOSTIC_BODY_MAX - colScanDiagnosticBytes(snapshot, space);
  if (room < COL_SCAN_DIAGNOSTIC_PHOTO_ROOM) {
    // Preserve every outcome, review and shown choice. Abbreviate verbose OCR and server candidate lists first.
    for (const entry of captures) {
      const read = entry.recognition;
      if (!read) continue;
      const lines = read.lines?.length > 16 ? [...read.lines.slice(0, 8), ...read.lines.slice(-8)] : read.lines;
      entry.recognition = {...read, lines: lines?.map(line => line.slice(0, 160)), proposals: read.proposals?.slice(0, 12),
        unmarked_choices: read.unmarked_choices?.slice(0, 12), detail_abbreviated: true};
    }
    room = COL_SCAN_DIAGNOSTIC_BODY_MAX - colScanDiagnosticBytes(snapshot, space);
  }
  if (room < 0) throw new Error("This recording is too large to send. Download it or record a smaller batch.");

  const priority = c => c.review?.length ? 2 : c.error || c.outcome?.result === "review" ? 1 : 0;
  const inOrder = report.captures.map((capture, index) => ({capture, index}))
    .sort((a, b) => priority(b.capture) - priority(a.capture));
  const selectedPhotoSize = ({capture}) => {
    const photo = capture.recognition?.selected_frame === "alternate" ? capture.alternate_photo || capture.photo : capture.photo;
    return photo ? photo.length + 128 : Infinity;
  };
  const firstPhoto = inOrder.find(item => selectedPhotoSize(item) <= room);
  const photoRoom = firstPhoto ? Math.max(COL_SCAN_DIAGNOSTIC_PHOTO_ROOM, selectedPhotoSize(firstPhoto)) : 0;
  for (const {capture, index} of inOrder) {
    const trace = capture.recognition?.diagnostics;
    if (!trace?.length) continue;
    const cost = colScanDiagnosticJsonBytes(trace) + 32;
    if (cost > room - photoRoom) continue;
    captures[index].recognition.diagnostics = trace;
    delete captures[index].recognition.diagnostics_omitted_reason;
    room -= cost;
  }

  let included = 0;
  for (const {capture, index} of inOrder) {
    const {photo, alternate_photo: alternate} = capture;
    if (included >= 8 || !photo) continue;
    const keepPair = alternate && photo.length + alternate.length + 160 <= room;
    const selectedAlternate = alternate && !keepPair && capture.recognition?.selected_frame === "alternate";
    const retained = selectedAlternate ? alternate : photo;
    if (retained.length + 128 > room) continue;
    const entry = captures[index];
    delete entry.images_omitted;
    delete entry.images_omitted_reason;
    entry.photo = retained;
    room -= retained.length + 128; // Base64 bytes and room for the added JSON fields.
    if (keepPair) {
      entry.alternate_photo = alternate;
      room -= alternate.length + 32;
    } else if (selectedAlternate) {
      entry.photo_source = "alternate";
      entry.primary_omitted_reason = "compact";
    } else if (alternate) entry.alternate_omitted_reason = "compact";
    included++;
  }
  return snapshot;
}

function colScanDebugIdentity(card, printing = card) {
  return {name: card?.canonical_name || card?.name, set: printing?.set,
    collector_number: printing?.collector_number, finish: printing?.finish};
}

function colScanDebug({space, current = () => true, ownerCurrent = current, onStart, onChange} = {}) {
  const canSend = () => space === HOME_SPACE && (canScanNewCopies(space) || canAuditCollection(space));
  const info = el("p", {class: "sub", text: "Record up to 100 card scans in 10 minutes. The private file includes card photos, small grayscale images extending just outside the guide, camera decisions and scan results."});
  const transferInfo = el("p", {class: "sub", hidden: !canSend(), text: "Send scan results and selected card photos directly to the Deck Lab PC after recording."});
  const status = el("p", {class: "sub", role: "status", "aria-atomic": "true", hidden: true});
  const control = (label, action, hidden = true) => el("button", {type: "button", class: "btn", text: label, hidden,
    onclick({currentTarget: button}) {
      if (!current()) return;
      const focused = document.activeElement === button;
      action();
      // Camera startup and the phone settings panel may already have moved focus.
      if (focused && button.hidden && current() && (document.activeElement === button || document.activeElement === document.body))
        [record, end, send, save].find(next => !next.hidden && !next.disabled)?.focus({preventScroll: true});
    }});
  const record = control("Record scans", begin, false);
  const end = control("Stop recording", () => finishCaptures("manual"));
  const send = control("Send diagnostics to PC", sendDiagnostics);
  const save = control("Download scan recording", download);
  const forget = control("Discard recording", discard);
  const element = el("section", {class: "col-scan-debug", "aria-label": "Scan diagnostics"},
    info, transferInfo, el("div", {class: "actions"}, record, end, send, save, forget), status);

  let report = null, started = 0, timer, imageChars = 0, lastSample = -Infinity, sampledSearch = false, sampledCorners = false;
  let sending, reviewRevision = 0, sentRevision;
  const open = () => Boolean(report && report.duration_ms === undefined);
  const active = () => open() && !report.capture_end_reason;
  const elapsed = () => Math.max(0, Math.round(performance.now() - started));
  const captureFor = source => open() && ownerCurrent() && report.captures.find(c => c.source === source);
  const pendingCount = () => report.captures.filter(c => !c.outcome && !c.error).length;

  function draw(words = "") {
    record.hidden = Boolean(report);
    end.hidden = !active();
    transferInfo.hidden = !canSend();
    send.hidden = !report || open() || !canSend();
    send.disabled = Boolean(sending) || sentRevision === reviewRevision;
    save.hidden = !report || active();
    forget.hidden = !report;
    forget.textContent = report && sentRevision !== undefined ? "Clear local recording" : "Discard recording";
    status.hidden = !words;
    status.textContent = words;
  }

  function discard() {
    clearTimeout(timer);
    sending?.abort();
    sending = undefined;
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
    if (!active() || !current() || !source || report.captures.length >= 100 || captureFor(source)) return;
    report.captures.push({...details, ms: elapsed(), source});
    if (report.captures.length === 100) finishCaptures("capture-limit");
    else draw(`Recording · ${plural(report.captures.length, "scan")} captured. Choose Stop recording when finished.`);
  }

  function images(source, photo, alternate) {
    const capture = captureFor(source);
    if (!capture || capture.error || capture.outcome || capture.photo || capture.images_omitted) return;
    // Reserve room for the detector trace, guide samples and results in the 64 MiB replay file.
    const chars = (photo?.length || 0) + (alternate?.length || 0);
    if (imageChars + chars > 48 * 1024 * 1024) { capture.images_omitted = true; return; }
    imageChars += chars;
    if (photo) capture.photo = photo;
    if (alternate) capture.alternate_photo = alternate;
  }

  function recognition(source, summary) {
    const capture = captureFor(source);
    if (capture && !capture.error && !capture.outcome) capture.recognition = colScanBoundTrace(summary);
  }

  function choices(source, proposals) {
    const capture = captureFor(source);
    if (capture) capture.shown_choices = proposals.map(p => ({...colScanDebugIdentity(p), how: p.how}));
  }

  function review(source, action, card, printing) {
    const capture = ownerCurrent() && report?.captures.find(c => c.source === source);
    if (!capture) return;
    const entries = capture.review ||= [];
    if (entries.length >= 8) entries.shift();
    entries.push({ms: elapsed(), action, ...colScanDebugIdentity(card, printing)});
    const alreadySent = sentRevision === reviewRevision;
    reviewRevision++;
    if (alreadySent) draw("Recording updated with your review. Send diagnostics again to include it.");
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
      (omitted ? ` The image limit left out the photos for ${plural(omitted, "scan")}.` : ""));
    onChange?.("ready");
  }

  async function sendDiagnostics() {
    if (!report || open() || !current() || !canSend() || sending || sentRevision === reviewRevision) return;
    const owner = report, revision = reviewRevision, controller = new AbortController();
    sending = controller;
    draw("Sending diagnostics to the Deck Lab PC…");
    try {
      const recording = colScanCompactRecording(owner, space);
      const answer = await apiWrite("/api/collection/scan-diagnostics", {space, recording}, "POST", {signal: controller.signal});
      if (report !== owner || !ownerCurrent()) return;
      if (answer?.ok !== true || typeof answer.id !== "string" || !answer.id)
        throw new Error("The PC did not confirm that it saved the recording.");
      sentRevision = revision;
      draw(`Diagnostics saved on the Deck Lab PC. Recording ID ${answer.id}.` +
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
    event, motion, sample, capture, images, recognition, choices, review, outcome, error, stop, discard};
}
