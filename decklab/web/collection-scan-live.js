/* Capture on tap, or detect a settled card against a calibrated background.
 * Cropped stills go through the same one-photo review flow in capture order. */
"use strict";

const COL_LIVE_WIDTH = 40, COL_LIVE_HEIGHT = 56;
const COL_LIVE_QUEUE = 3;  // One recognition request plus two stills, held only in this session.

function colScanLiveCrop(width, height, sideways = width > height) {
  const ratio = sideways ? 88 / 63 : 63 / 88;
  const h = Math.max(1, Math.round(0.88 * Math.min(height, width / ratio)));
  const w = Math.max(1, Math.round(h * ratio));
  return {x: Math.round((width - w) / 2), y: Math.round((height - h) / 2), width: w, height: h, sideways};
}

/** A close-up of the collector text in its reading orientation. */
function colScanFooterCrop(width, height) {
  const w = Math.max(1, Math.round(Math.min(width, height * 3.5) * .9));
  const h = Math.max(1, Math.round(w / 3.5));
  return {x: Math.round((width - w) / 2), y: Math.round((height - h) / 2), width: w, height: h, sideways: false};
}

/** Pixel differences after allowing a small overall shift from camera auto-exposure. */
function colLiveDifference(a, b) {
  let shift = 0;
  for (let i = 0; i < a.length; i++) shift += a[i] - b[i];
  shift = Math.max(-32, Math.min(32, shift / a.length));
  let sum = 0, changed = 0;
  for (let i = 0; i < a.length; i++) {
    const delta = Math.abs(a[i] - b[i] - shift);
    sum += delta;
    if (delta > 17) changed++;
  }
  return {mean: sum / a.length, fraction: changed / a.length};
}

function colLiveDetail(frame) {
  let edges = 0;
  for (let y = 1; y < COL_LIVE_HEIGHT; y++) {
    for (let x = 1; x < COL_LIVE_WIDTH; x++) {
      const i = y * COL_LIVE_WIDTH + x;
      edges += Math.abs(frame[i] - frame[i - 1]) + Math.abs(frame[i] - frame[i - COL_LIVE_WIDTH]);
    }
  }
  return edges / (2 * (COL_LIVE_HEIGHT - 1) * (COL_LIVE_WIDTH - 1));
}

/** A plain surface in a different position can also signal that the guide is clear. */
function colLivePlainFrame(frame) {
  let min = 255, max = 0;
  for (const pixel of frame) {
    min = Math.min(min, pixel); max = Math.max(max, pixel);
    if (max - min > 20) return false;
  }
  return true;
}

class ColScanLiveDetector {
  reset(emptyLuma = null) {
    this.empty = emptyLuma?.slice();
    this.latched = false;
    this.clearSince = null;
    this.anchor = null;
    this.keepFrame = false;
  }

  interrupt() {
    this.clearSince = this.anchor = null;
  }

  advance(frame, now) {
    this.keepFrame = false;
    if (!this.empty) {
      // Rotation changes the guide. A held card cannot become the new background.
      if (!colLivePlainFrame(frame)) this.clearSince = null;
      else if (this.clearSince === null) this.clearSince = now;
      else if (now - this.clearSince >= 450) { this.reset(frame); return "waiting"; }
      return "calibrate";
    }
    const background = colLiveDifference(frame, this.empty);
    const empty = background.fraction <= 0.10 && background.mean < 10;
    if (this.latched) {
      // With a handheld phone the original background can move out of view.
      // Require a longer clear interval for this gesture to ignore momentary blur.
      if (!empty && !colLivePlainFrame(frame)) this.clearSince = null;
      else if (this.clearSince === null) this.clearSince = now;
      else if (now - this.clearSince >= (empty ? 80 : 450)) this.latched = false;
      return this.latched ? "clear" : "waiting";
    }
    const detail = colLiveDetail(frame);
    if (empty || background.fraction < 0.20 || detail < 2.5 || colLivePlainFrame(frame)) {
      this.anchor = null;
      return "waiting";
    }
    const movement = this.anchor && colLiveDifference(frame, this.anchor);
    if (!movement || movement.mean > 6 || movement.fraction > 0.12) {
      this.anchor = frame.slice();
      this.stableSince = now;
      this.samples = 0;
      this.bestDetail = -1;
    }
    this.samples++;
    // When the tiny motion samples look equally sharp, keep the later full-size frame for autofocus.
    if (detail >= this.bestDetail * 0.98) {
      this.keepFrame = true;
      this.bestDetail = Math.max(detail, this.bestDetail);
    }
    if (this.samples >= 3 && now - this.stableSince >= 160) {
      this.latched = true;
      this.clearSince = this.anchor = null;
      return "capture";
    }
    return "steady";
  }
}

/** Return the card to reading orientation on both the motion sample and the uploaded still. */
function colLiveDrawCard(context, video, crop, width, height) {
  if (crop.sideways) {
    // In the preview the title points left. Turn that edge into the top of the output.
    context.setTransform(0, 1, -1, 0, width, 0);
    context.drawImage(video, crop.x, crop.y, crop.width, crop.height, 0, 0, height, width);
    context.resetTransform();
  } else {
    context.drawImage(video, crop.x, crop.y, crop.width, crop.height, 0, 0, width, height);
  }
}

function colLiveSample(sample, video, crop) {
  const context = sample.getContext("2d", {willReadFrequently: true});
  colLiveDrawCard(context, video, crop, sample.width, sample.height);
  const rgba = context.getImageData(0, 0, sample.width, sample.height).data;
  const luma = new Uint8Array(sample.width * sample.height);
  for (let i = 0; i < luma.length; i++) {
    const k = i * 4;
    luma[i] = (77 * rgba[k] + 150 * rgba[k + 1] + 29 * rgba[k + 2]) >> 8;
  }
  return luma;
}

function colLiveKeepStill(canvas, video, crop) {
  const scale = Math.min(1, COL_SCAN_SIDE / Math.max(crop.width, crop.height));
  const width = Math.max(1, Math.round((crop.sideways ? crop.height : crop.width) * scale));
  const height = Math.max(1, Math.round((crop.sideways ? crop.width : crop.height) * scale));
  if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
  colLiveDrawCard(canvas.getContext("2d"), video, crop, width, height);
}

function colLiveRelease(stream) {
  for (const track of stream?.getTracks() || []) track.stop();
}

/** The page owns each accepted still. Keep permission requests, streams and callbacks local to this sheet. */
function colScanLive({isCurrent, canScan, canCapture, captureError, interrupted, submit, onStart, onChange, feedback,
  retry = null, borrowed = null, captureText = "Capture card"}) {
  const start = el("button", {type: "button", class: "btn", text: "Start live camera"});
  const end = el("button", {type: "button", class: "btn", hidden: true, text: "Stop camera"});
  const footer = retry === "footer";
  const shutter = el("button", {type: "button", class: "btn btn-primary", hidden: true,
    text: captureText});
  const autoCapture = el("button", {type: "button", class: "btn", text: "Start auto-capture", hidden: true});
  const camera = el("select", {}, el("option", {value: "", text: "Automatic camera"}));
  const picker = el("label", {class: "field", hidden: true}, el("span", {text: "Camera"}), camera);
  const cardPosition = el("select", {}, el("option", {value: "auto", text: "Fit camera frame"}),
    el("option", {value: "upright", text: "Upright"}), el("option", {value: "sideways", text: "Sideways"}));
  const positionField = el("label", {class: "field", hidden: true}, el("span", {text: "Card position"}), cardPosition);
  if (borrowed) cardPosition.value = borrowed.position;
  const video = el("video", {muted: true, autoplay: true, playsinline: true, "aria-label": "Live card preview"});
  video.muted = true;
  const guide = el("span", {class: "col-scan-live-guide", "aria-hidden": "true"});
  const snap = el("span", {class: "col-scan-live-snap", hidden: true, "aria-hidden": "true", text: "✓"});
  const preview = el("div", {class: "col-scan-live-frame", hidden: true}, video, guide, snap);
  const placement = el("p", {class: "sub", hidden: true});
  const status = el("p", {class: "col-scan-live-status", role: "status", "aria-atomic": "true"});
  const previewSlot = el("div", {class: "col-scan-camera-preview"}, preview);
  const controls = el("div", {class: "actions col-scan-camera-controls"}, shutter, autoCapture, end);
  const cameraView = el("div", {class: "col-scan-camera-view"}, status, previewSlot, controls);
  const root = el("section", {class: "col-scan-live", "aria-label": "Live camera"},
    start, cameraView, placement, picker, positionField);
  const devices = navigator.mediaDevices;
  let run = null, presentation = 0;
  const here = () => root.isConnected && !document.hidden && isCurrent();
  const current = session => run === session && here();
  const say = words => { if (status.textContent !== words) status.textContent = words; };
  const manualHint = "Manual capture. Tap Capture card for each card, or clear the outline and choose Start auto-capture.";
  const autoHint = "Auto-capture is on. Hold one card still in the outline.";
  const unsupported = window.isSecureContext === false
    ? "Live camera needs HTTPS or localhost. You can still take a photo."
    : !devices?.getUserMedia ? "Live camera is unavailable in this browser. You can still take a photo." : "";

  function releaseCamera(session) {
    session.track?.removeEventListener("ended", session.ended);
    if (!session.usingBorrowed) colLiveRelease(session.stream);
    session.stream = null;
    video.srcObject = null;
    session.sample.width = session.still.width = 0;
    snap.hidden = true;
    end.hidden = shutter.hidden = preview.hidden = autoCapture.hidden = picker.hidden = true;
    placement.hidden = positionField.hidden = true;
  }

  function stop(reason = "Camera stopped.", pageHidden = document.hidden) {
    const session = run;
    if (!session) return;
    const restoreFocus = here() && (root.contains(document.activeElement) || session.returnFocus);
    run = null;
    session.pause?.cancel();
    clearInterval(session.timer);
    window.removeEventListener("pagehide", session.leave);
    document.removeEventListener("visibilitychange", session.visibility);
    releaseCamera(session);
    const remaining = session.queue.map(item => item.label);
    session.queue.length = 0;
    start.hidden = false; camera.disabled = false;
    if (remaining.length && pageHidden) {
      interrupted(remaining);
      say(reason + " Interrupted captures need checking.");
    } else say(remaining.length ? reason + " Present again: " + remaining.join(", ") + "." : reason);
    onChange?.();
    if (restoreFocus) start.focus();
  }

  function setAutoCapture(session, detector) {
    session.detector = detector;
    autoCapture.textContent = detector ? "Stop auto-capture" : "Start auto-capture";
  }

  function geometry(session) {
    const w = video.videoWidth, h = video.videoHeight;
    if (!w || !h) return null;
    const sideways = !footer && (cardPosition.value === "sideways" || (cardPosition.value !== "upright" && w > h));
    if (session.w !== w || session.h !== h || session.crop?.sideways !== sideways) {
      session.w = w; session.h = h;
      session.crop = footer ? colScanFooterCrop(w, h) : colScanLiveCrop(w, h, sideways);
      placement.textContent = footer ? "Bring the bottom of the card close enough to fill the guide. Keep the text left to right and move back slightly if it blurs."
        : sideways ? "Fill the guide with the top of the card pointing left."
        : "Fill the guide with the card upright.";
      placement.hidden = false;
      positionField.hidden = footer;
      preview.style.setProperty("--col-live-ratio", String(w / h));
      const c = session.crop;
      guide.style.left = (100 * c.x / w) + "%"; guide.style.top = (100 * c.y / h) + "%";
      guide.style.width = (100 * c.width / w) + "%"; guide.style.height = (100 * c.height / h) + "%";
      session.detector?.reset();
    }
    return session.crop;
  }

  function frameReady(session) {
    return session.playing && session.track.readyState === "live" && !session.track.muted
      && !video.paused && video.readyState >= video.HAVE_CURRENT_DATA && video.videoWidth > 0 && video.videoHeight > 0;
  }

  function focusStop(...controls) {
    if (controls.includes(document.activeElement)) end.focus({preventScroll: true});
  }

  function hasRoom(session) {
    return !session.pause && session.queue.length < (retry ? 1 : COL_LIVE_QUEUE) && canCapture(session.queue.length);
  }

  function finishing(session) {
    say(`${session.draining} Reading ${plural(session.queue.length, "remaining card")}…`);
  }

  function finishCamera(reason) {
    if (!run || !here()) return;
    if (!run.queue.length) { stop(reason); return; }
    if (run.draining) return;
    run.draining = reason;
    run.returnFocus = root.contains(document.activeElement);
    releaseCamera(run);
    finishing(run);
  }

  async function readQueue(session) {
    if (session.reading) return;
    session.reading = true;
    const valid = () => current(session);
    try {
      while (valid() && session.queue.length) {
        const {label, image} = session.queue[0];
        const photo = await image;
        if (!valid()) return;
        if (photo) await submit(photo, valid, label);
        else captureError(label, "The camera image could not be encoded. Identify this card or scan it again.");
        if (!valid()) return;
        session.queue.shift();
        if (session.draining && session.queue.length) finishing(session);
      }
    } finally {
      session.reading = false;
      if (run === session && (!valid() || session.draining)) stop(session.draining || undefined);
      else session.pause?.ready();
    }
  }

  function capture(session) {
    // toBlob snapshots this call's pixels before the still canvas is reused for the next card.
    const label = retry ? (footer ? "Collector close-up" : "Card retry") : "Live card " + (++presentation);
    session.queue.push({label, image: colScanEncodeCanvas(session.still).catch(() => null)});
    session.lastCapture = performance.now();
    focusStop(camera);
    camera.disabled = shutter.disabled = true;
    guide.dataset.state = "captured";
    snap.hidden = false;
    feedback.capture(label);
    say(retry ? label + " captured." : label + " captured. Move it aside for the next card.");
    readQueue(session);
  }

  function tick(session) {
    if (run !== session) return;
    if (!snap.hidden && performance.now() - session.lastCapture >= 550) snap.hidden = true;
    if (session.pause) {
      if (session.pause.current()) return;
      session.pause.cancel();
    }
    if (!here()) { stop(); return; }
    if (!session.playing || session.draining) return;
    if (session.track.readyState === "ended") { session.ended(); return; }
    if (!frameReady(session)) {
      // A stalled or muted stream cannot prove that the card was removed.
      session.detector?.interrupt();
      focusStop(autoCapture, shutter);
      autoCapture.disabled = shutter.disabled = true;
      say("Waiting for a camera image. If it stays blank, restart the camera or take a photo.");
      return;
    }
    camera.disabled = session.reading;
    autoCapture.disabled = !session.detector && !canScan();
    try {
      const crop = geometry(session);
      const room = hasRoom(session);
      shutter.disabled = !room || performance.now() - session.lastCapture < 350;
      const shutterLabel = session.detector?.latched ? "Capture next card" : captureText;
      if (shutter.textContent !== shutterLabel) shutter.textContent = shutterLabel;
      if (!room) {
        // Keep watching for the card to leave while recognition catches up.
        if (session.detector?.latched) session.detector.advance(colLiveSample(session.sample, video, crop), performance.now());
        else session.detector?.interrupt();
        say(session.queue.length ? "Hold the next card. Waiting for a reading slot." : "Check the waiting cards to continue scanning.");
        return;
      }
      if (!session.detector) {
        if (!shutter.disabled) {
          guide.dataset.state = "waiting";
          say(retry ? (footer ? "When the text is sharp, tap " + captureText + "." : "Tap Capture card to retry this copy.") : manualHint);
        }
        return;
      }
      const frame = colLiveSample(session.sample, video, crop);
      const state = session.detector.advance(frame, performance.now());
      if (session.detector.keepFrame) colLiveKeepStill(session.still, video, crop);
      if (state === "capture") { capture(session); return; }
      guide.dataset.state = state === "clear" ? "captured" : state;
      say(state === "clear" ? (performance.now() - session.lastCapture < 2000
        ? "Move the card out. When ready, show the next card."
        : "Aim at a plain surface until ready, or tap Capture next card for the new copy.")
        : state === "calibrate" ? "Guide changed. Aim at a plain surface until ready."
        : state === "steady" ? "Hold still for auto-capture."
          : "Ready for the next card. Hold it in the guide for auto-capture.");
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  }

  async function showDevices(session) {
    if (borrowed?.stream || !devices.enumerateDevices) return;
    try {
      const cameras = (await devices.enumerateDevices()).filter(d => d.kind === "videoinput" && d.deviceId);
      if (!current(session) || session.draining) return;
      const chosen = session.track.getSettings?.().deviceId;
      clear(camera).append(el("option", {value: "", text: "Automatic camera"}));
      cameras.forEach((d, i) => camera.append(el("option", {value: d.deviceId, text: d.label || ("Camera " + (i + 1))})));
      camera.value = cameras.some(d => d.deviceId === chosen) ? chosen : "";
      picker.hidden = cameras.length < 2;
    } catch (_) { /* Browsers can grant video while withholding device enumeration. */ }
  }

  async function begin() {
    if (run || !here() || !canScan() || unsupported) return;
    const session = {playing: false, reading: false, lastCapture: -Infinity, queue: [], sample: document.createElement("canvas"),
      still: document.createElement("canvas"), stream: null};
    run = session;
    setAutoCapture(session, null);
    session.sample.width = COL_LIVE_WIDTH; session.sample.height = COL_LIVE_HEIGHT;
    session.leave = () => { if (run === session) stop("Camera stopped.", true); };
    session.visibility = () => { if (document.hidden) session.leave(); };
    session.ended = () => {
      if (run !== session) return;
      camera.value = "";
      finishCamera("The camera disconnected. Start the camera again or take a photo.");
    };
    window.addEventListener("pagehide", session.leave);
    document.addEventListener("visibilitychange", session.visibility);
    start.hidden = true; end.hidden = false;
    end.focus();
    guide.dataset.state = "waiting"; say("Opening the camera…");
    session.timer = setInterval(() => tick(session), 90);
    feedback.unlock(); onChange?.();
    try {
      const selection = camera.value ? {deviceId: {exact: camera.value}} : {facingMode: {ideal: "environment"}};
      // Preserve collector text on a 4K webcam or phone. The detector samples only a tiny guide.
      const loan = borrowed?.stream;
      session.usingBorrowed = Boolean(loan);
      const stream = loan || await devices.getUserMedia({audio: false, video: {...selection,
        width: {ideal: 3840}, height: {ideal: 2160}, frameRate: {ideal: 15}, focusMode: {ideal: "continuous"}}});
      if (!current(session)) {
        if (!loan) colLiveRelease(stream);
        if (run === session) stop();
        return;
      }
      session.stream = stream;
      session.track = stream.getVideoTracks().find(track => track.readyState === "live");
      if (!session.track) { session.ended(); return; }
      session.track.addEventListener("ended", session.ended);
      video.srcObject = stream; preview.hidden = false;
      await video.play();
      if (!current(session)) { if (run === session) stop(); return; }
      session.playing = true;
      shutter.hidden = false; autoCapture.hidden = Boolean(retry); autoCapture.disabled = shutter.disabled = true;
      tick(session);
      onStart?.(); showDevices(session);
      const body = root.closest(".sheet-body");
      if (body && root.getBoundingClientRect().top < body.getBoundingClientRect().top)
        root.scrollIntoView({block: "start"});
    } catch (error) {
      if (run === session) {
        if (error?.name !== "NotAllowedError") camera.value = "";
        stop(error?.name === "NotAllowedError"
          ? "Camera access was declined. Allow it in your browser or take a photo."
          : "The camera couldn't be opened. Check that it is connected and available, or take a photo.");
      }
    }
  }

  start.addEventListener("click", begin);
  end.addEventListener("click", () => {
    finishCamera("Camera stopped.");
    if (borrowed) { borrowed.stop(); borrowed = null; }
  });
  camera.addEventListener("change", () => { if (run && !run.reading && !run.pause && here()) { stop(); begin(); } });
  cardPosition.addEventListener("change", () => { if (run) tick(run); });
  shutter.addEventListener("click", () => {
    if (!run || run.draining || !here() || !frameReady(run) || !hasRoom(run)
        || performance.now() - run.lastCapture < 350) return;
    try {
      colLiveKeepStill(run.still, video, geometry(run));
      if (run.detector) { run.detector.latched = true; run.detector.interrupt(); }
      capture(run);
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  });
  autoCapture.addEventListener("click", () => {
    if (retry || !run || run.pause || !here() || !frameReady(run)) return;
    if (run.detector) {
      setAutoCapture(run, null);
      tick(run);
      return;
    }
    if (!canScan()) return;
    try {
      const crop = geometry(run);
      if (!crop) return;
      const detector = new ColScanLiveDetector();
      detector.reset(colLiveSample(run.sample, video, crop));
      setAutoCapture(run, detector);
      say(autoHint);
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  });
  if (unsupported) { start.disabled = true; say(unsupported); }
  /** Let captured cards finish in order, then lend the running camera to a one-copy retry. */
  function pauseForRetry(ownerCurrent) {
    const session = run;
    if (!session) return null;
    if (!session.stream && !session.queue.length) { stop(); return null; }
    return new Promise(resolve => {
      function resume() {
        if (run !== session || session.pause !== pause) return;
        session.pause = null;
        // The retry card can still fill the old guide. Wait for it to be removed.
        if (session.detector) {
          session.detector.latched = true; session.detector.interrupt();
        }
      }
      const pause = {current: ownerCurrent, cancel() { resume(); resolve(null); }, ready() {
        if (!session.queue.length && !session.draining) {
          resolve({get stream() { return run === session && session.track?.readyState === "live" ? session.stream : null; },
            position: cardPosition.value, resume,
            stop() { if (run === session) stop("Camera stopped."); }});
        }
      }};
      session.pause = pause;
      if (session.queue.length) say("Finishing captured cards…");
      pause.ready();
    });
  }

  return {element: root, previewSlot, start: begin, stop, pauseForRetry, finishQueued() {
    if (!run?.queue.length || !here()) return false;
    finishCamera("Camera stopped.");
    return true;
  }, refresh: () => { start.disabled = Boolean(unsupported) || !canScan(); },
    get active() { return Boolean(run); }};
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
async function colScanRetryPhoto(ctx, {footer, name, source, evidence, current}) {
  const owner = () => colScanHere(ctx) && !ctx.auditReview && location.hash === ctx.route && current();
  if (!ctx.audit || ctx.retryCaptureOpen || ctx.grid?.running || !owner() || !colScanVisible(ctx)) return null;
  ctx.retryCaptureOpen = true;
  let borrowed;
  try {
    borrowed = await ctx.live?.pauseForRetry(owner);
    if (!owner() || !colScanVisible(ctx)) return null;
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
        feedback: {unlock: ctx.feedback.unlock, capture},
        submit: (photo, valid) => { if (here() && valid()) sheet.close(photo); },
        retry: footer ? "footer" : "card", borrowed, captureText: prompt?.capture});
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
      if (borrowed) live.start();
    });
  } finally {
    borrowed?.resume();
    ctx.retryCaptureOpen = false;
  }
}
