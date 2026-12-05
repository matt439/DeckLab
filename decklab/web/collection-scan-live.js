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

class ColScanLiveDetector {
  reset(emptyLuma) {
    this.empty = emptyLuma.slice();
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
    const background = colLiveDifference(frame, this.empty);
    const empty = background.fraction <= 0.10 && background.mean < 10;
    if (this.latched) {
      if (!empty) this.clearSince = null;
      else if (this.clearSince === null) this.clearSince = now;
      else if (now - this.clearSince >= 80) this.latched = false;
      return this.latched ? "clear" : "waiting";
    }
    const detail = colLiveDetail(frame);
    if (empty || background.fraction < 0.20 || detail < 2.5) {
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
function colScanLive({isCurrent, canScan, canCapture, captureError, interrupted, submit, onStart, onChange, feedback}) {
  const start = el("button", {type: "button", class: "btn", text: "Start live camera"});
  const end = el("button", {type: "button", class: "btn", hidden: true, text: "Stop camera"});
  const shutter = el("button", {type: "button", class: "btn btn-primary", hidden: true, text: "Capture card"});
  const autoCapture = el("button", {type: "button", class: "btn", text: "Start auto-capture", hidden: true});
  const camera = el("select", {}, el("option", {value: "", text: "Automatic camera"}));
  const picker = el("label", {class: "field", hidden: true}, el("span", {text: "Camera"}), camera);
  const cardPosition = el("select", {}, el("option", {value: "auto", text: "Fit camera frame"}),
    el("option", {value: "upright", text: "Upright"}), el("option", {value: "sideways", text: "Sideways"}));
  const positionField = el("label", {class: "field", hidden: true}, el("span", {text: "Card position"}), cardPosition);
  const video = el("video", {muted: true, autoplay: true, playsinline: true, "aria-label": "Live card preview"});
  video.muted = true;
  const guide = el("span", {class: "col-scan-live-guide", "aria-hidden": "true"});
  const preview = el("div", {class: "col-scan-live-frame", hidden: true}, video, guide);
  const placement = el("p", {class: "sub", hidden: true});
  const status = el("p", {class: "sub", role: "status"});
  const root = el("section", {class: "col-scan-live", "aria-label": "Live camera"},
    start, preview, placement, status, el("div", {class: "actions"}, shutter, autoCapture, end), picker, positionField);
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
    colLiveRelease(session.stream);
    session.stream = null;
    video.srcObject = null;
    session.sample.width = session.still.width = 0;
    end.hidden = shutter.hidden = preview.hidden = autoCapture.hidden = picker.hidden = true;
    placement.hidden = positionField.hidden = true;
  }

  function stop(reason = "Camera stopped.", pageHidden = document.hidden) {
    const session = run;
    if (!session) return;
    const restoreFocus = here() && (root.contains(document.activeElement) || session.returnFocus);
    run = null;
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
    const sideways = cardPosition.value === "sideways" || (cardPosition.value !== "upright" && w > h);
    if (session.w !== w || session.h !== h || session.crop?.sideways !== sideways) {
      session.w = w; session.h = h;
      session.crop = colScanLiveCrop(w, h, sideways);
      placement.textContent = sideways ? "Fill the guide with the top of the card pointing left."
        : "Fill the guide with the card upright.";
      placement.hidden = positionField.hidden = false;
      preview.style.setProperty("--col-live-ratio", String(w / h));
      const c = session.crop;
      guide.style.left = (100 * c.x / w) + "%"; guide.style.top = (100 * c.y / h) + "%";
      guide.style.width = (100 * c.width / w) + "%"; guide.style.height = (100 * c.height / h) + "%";
      setAutoCapture(session, null);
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
    return session.queue.length < COL_LIVE_QUEUE && canCapture(session.queue.length);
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
    }
  }

  function capture(session) {
    // toBlob snapshots this call's pixels before the still canvas is reused for the next card.
    const label = "Live card " + (++presentation);
    session.queue.push({label, image: colScanEncodeCanvas(session.still).catch(() => null)});
    session.lastCapture = performance.now();
    focusStop(autoCapture, camera);
    autoCapture.disabled = camera.disabled = shutter.disabled = true;
    guide.dataset.state = "captured";
    feedback.capture(label);
    say(label + " captured. Move it aside for the next card.");
    readQueue(session);
  }

  function tick(session) {
    if (run !== session) return;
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
    autoCapture.disabled = camera.disabled = session.reading;
    try {
      const crop = geometry(session);
      const room = hasRoom(session);
      shutter.disabled = !room || session.detector?.latched || performance.now() - session.lastCapture < 350;
      if (!room && !session.detector?.latched) {
        say(session.queue.length ? "Hold the next card. Waiting for a reading slot." : "Resolve entries in Check these to continue.");
        return;
      }
      if (!session.detector) {
        if (!shutter.disabled) {
          guide.dataset.state = "waiting";
          say(manualHint);
        }
        return;
      }
      const frame = colLiveSample(session.sample, video, crop);
      const state = session.detector.advance(frame, performance.now());
      if (session.detector.keepFrame) colLiveKeepStill(session.still, video, crop);
      if (state === "capture") { capture(session); return; }
      guide.dataset.state = state === "clear" ? "captured" : state;
      say(state === "clear" ? "Captured. Clear the outline for the next card."
        : state === "steady" ? "Hold still for auto-capture."
          : autoHint);
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  }

  async function showDevices(session) {
    if (!devices.enumerateDevices) return;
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
      const stream = await devices.getUserMedia({audio: false, video: {...selection,
        width: {ideal: 3840}, height: {ideal: 2160}, frameRate: {ideal: 15}, focusMode: {ideal: "continuous"}}});
      if (!current(session)) { colLiveRelease(stream); if (run === session) stop(); return; }
      session.stream = stream;
      session.track = stream.getVideoTracks().find(track => track.readyState === "live");
      if (!session.track) { session.ended(); return; }
      session.track.addEventListener("ended", session.ended);
      video.srcObject = stream; preview.hidden = false;
      await video.play();
      if (!current(session)) { if (run === session) stop(); return; }
      session.playing = true;
      autoCapture.hidden = shutter.hidden = false; autoCapture.disabled = shutter.disabled = true;
      tick(session);
      onStart?.(); showDevices(session);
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
  end.addEventListener("click", () => finishCamera("Camera stopped."));
  camera.addEventListener("change", () => { if (run && !run.reading && here()) { stop(); begin(); } });
  cardPosition.addEventListener("change", () => { if (run) tick(run); });
  shutter.addEventListener("click", () => {
    if (!run || run.draining || !here() || !frameReady(run) || !hasRoom(run)
        || run.detector?.latched || performance.now() - run.lastCapture < 350) return;
    try {
      colLiveKeepStill(run.still, video, geometry(run));
      if (run.detector) { run.detector.latched = true; run.detector.interrupt(); }
      capture(run);
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  });
  autoCapture.addEventListener("click", () => {
    if (!run || run.reading || !here() || !canScan() || !frameReady(run)) return;
    if (run.detector) {
      setAutoCapture(run, null);
      tick(run);
      return;
    }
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
  return {element: root, stop, finishQueued() {
    if (!run?.queue.length || !here()) return false;
    finishCamera("Camera stopped.");
    return true;
  }, refresh: () => { start.disabled = Boolean(unsupported) || !canScan(); },
    get active() { return Boolean(run); }};
}
