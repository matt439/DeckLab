/* One opt-in recording in this scan sheet. Only Download creates a file. */
"use strict";

function colScanDebug({current = () => true, onStart, onChange} = {}) {
  const info = el("p", {class: "sub", text: "Record one attempt to diagnose a missed scan or misplaced outline. The file includes pictures inside the guide, small grayscale images extending just outside it, camera decisions and the result. Download it here to share it."});
  const status = el("p", {class: "sub", role: "status", "aria-atomic": "true", hidden: true});
  const control = (label, action, hidden = true) => el("button", {type: "button", class: "btn", text: label, hidden,
    onclick({currentTarget: button}) {
      const focused = document.activeElement === button;
      action();
      // Camera startup and the phone settings panel may already have moved focus.
      if (focused && button.hidden && current() && (document.activeElement === button || document.activeElement === document.body))
        [record, end, save].find(next => !next.hidden)?.focus({preventScroll: true});
    }});
  const record = control("Record next scan", begin, false);
  const end = control("Stop recording", () => stop("manual"));
  const save = control("Download scan recording", download);
  const forget = control("Discard recording", discard);
  const element = el("section", {class: "col-scan-debug", "aria-label": "Scan diagnostics"},
    info, el("div", {class: "actions"}, record, end, save, forget), status);

  let report = null, started = 0, timer, lastSample = -Infinity, sampledSearch = false, sampledCorners = false;
  const active = () => Boolean(report && report.duration_ms === undefined);
  const elapsed = () => Math.max(0, Math.round(performance.now() - started));
  const ownCapture = source => active() && current() && source && report.captures[0]?.source === source;

  function draw(words = "") {
    record.hidden = Boolean(report);
    end.hidden = !active();
    save.hidden = !report || active();
    forget.hidden = !report;
    status.hidden = !words;
    status.textContent = words;
  }

  function discard() {
    clearTimeout(timer);
    report = null;
    draw();
    onChange?.("idle");
  }

  function deadline(delay, reason) {
    clearTimeout(timer);
    const owner = report;
    timer = setTimeout(() => { if (report === owner) stop(reason); }, delay);
  }

  function begin() {
    if (report || !current()) return;
    started = performance.now();
    lastSample = -Infinity;
    sampledSearch = sampledCorners = false;
    report = {format: "decklab-scan-debug", version: 1, events: [], dropped_events: 0,
      motion: [], dropped_motion: 0, samples: [], captures: []};
    deadline(30000, "no-capture-timeout");
    draw("Recording for up to 30 seconds. Scan one card as usual using auto-capture or Capture card.");
    onStart?.();
    if (active()) onChange?.("recording");
  }

  function event(type, details = {}) {
    if (!active() || !current()) return;
    if (report.events.length >= 160) { report.events.shift(); report.dropped_events++; }
    report.events.push({...details, ms: elapsed(), type});
  }

  // Retain the initial detector snapshot and its contiguous input sequence for replay.
  function motion(action, details = {}, at = performance.now()) {
    if (!active() || !current() || report.captures.length) return;
    if (report.motion.length === 400) { report.dropped_motion++; return; }
    report.motion.push({...details, ms: at - started, action});
  }

  function sample(details, makePhoto, outlineInput) {
    if (!active() || !current() || report.captures.length) return;
    const ms = elapsed(), samples = report.samples;
    // A quick auto-capture may finish before the ordinary sampling interval.
    // Retain the first search, the first detected border and the capture tick.
    if (ms - lastSample < 1500 && details.state !== "capture" &&
        !(outlineInput && !sampledSearch) && !(outlineInput?.corners && !sampledCorners)) return;
    lastSample = ms;
    // Retain the latest views of the presented card if it is taken out again.
    let replace = samples.findIndex(frame => frame.background);
    if (samples.length === 3 && replace < 0 && details.background) return;
    // Manual capture has no calibrated background. Keep at least one frame
    // showing the reported outline if the collector moves the card away.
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
    if (!active() || !current() || !source || report.captures.length) return;
    report.captures.push({...details, ms: elapsed(), source});
    deadline(45000, "recognition-timeout");
    draw("Captured. Waiting for this scan’s recognition result.");
  }

  function images(source, photo, alternate) {
    if (!ownCapture(source)) return;
    const capture = report.captures[0];
    // These are the base64 payloads already bounded by the camera's upload limit.
    if (photo) capture.photo = photo;
    if (alternate) capture.alternate_photo = alternate;
  }

  function recognition(source, summary) {
    if (ownCapture(source)) report.captures[0].recognition = summary;
  }

  function outcome(source, summary) {
    if (!ownCapture(source)) return;
    report.captures[0].outcome = summary;
    stop("recognition-finished");
  }

  function error(source, details) {
    if (!ownCapture(source)) return;
    report.captures[0].error = details;
    stop("scan-error");
  }

  function stop(reason = "stopped") {
    if (!active()) return;
    if (!current()) { discard(); return; }
    clearTimeout(timer);
    report.duration_ms = elapsed();
    report.end_reason = reason;
    const capture = report.captures[0];
    draw(capture?.outcome || capture?.error ? "Scan recording ready to download."
      : capture ? "Recording ready. Recognition had not finished."
      : "Recording ready. No card was captured during this attempt.");
    onChange?.("ready");
  }

  function download() {
    if (!report || active() || !current()) return;
    let url;
    try {
      url = URL.createObjectURL(new Blob([JSON.stringify(report)], {type: "application/json"}));
      const stamp = new Date().toISOString().replace(/[:.]/g, "-");
      const link = el("a", {href: url, download: "decklab-scan-debug-" + stamp + ".json"});
      document.body.append(link);
      try { link.click(); } finally { link.remove(); }
      draw("Download requested. You can download this recording again until you discard it or close the scan.");
    } catch (_) {
      draw("The download could not start. Keep the scan open and try Download scan recording again.");
    } finally {
      if (url) setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  }

  return {element, get active() { return active(); }, get source() { return report?.captures[0]?.source; },
    event, motion, sample, capture, images, recognition, outcome, error, stop, discard};
}
