/* Detect a settled card in the camera guide and wait for that copy to leave.
 * Cropped stills go through the same one-photo review flow in capture order. */
"use strict";

const COL_LIVE_QUEUE = 50;              // Each presentation becomes at most one copy.
const COL_LIVE_QUEUE_BYTES = 32 * 1024 * 1024;  // Base64 image payloads held for processing.
const COL_LIVE_TICK_MS = 90;            // Non-overlapping live detector cadence.

/** The page owns each accepted still. Keep permission requests, streams and callbacks local to this sheet. */
function colScanLive({isCurrent, canScan, canCapture, captureWaitReason, captureError, interrupted, submit, onStart, onChange, onCapture, onSettled, onBatchStopped, feedback,
  acquireCamera, captureText = "Capture card"}) {
  const start = el("button", {type: "button", class: "btn", text: "Start live camera"});
  const end = el("button", {type: "button", class: "btn col-scan-stop", hidden: true, text: "Stop camera"});
  const shutter = el("button", {type: "button", class: "btn btn-primary col-scan-shutter", hidden: true,
    text: captureText});
  const emptyGuide = el("button", {type: "button", class: "btn col-scan-empty-guide", hidden: true,
    text: "Guide is empty", title: "Use the empty guide as the background and resume automatic capture."});
  const manual = el("input", {type: "checkbox", class: "col-scan-manual"});
  const manualOption = el("label", {class: "check", hidden: true}, manual, " Show manual capture button");
  const camera = el("select", {}, el("option", {value: "", text: "Automatic camera"}));
  const picker = el("label", {class: "field", hidden: true}, el("span", {text: "Camera"}), camera);
  const focusLock = el("input", {type: "checkbox", class: "col-scan-focus-lock"});
  const focusLockLabel = el("label", {class: "check"}, focusLock, " Lock manual focus");
  const focusRange = el("input", {type: "range", class: "col-scan-focus-range", "aria-label": "Focus distance"});
  const focusValue = el("span", {class: "col-scan-focus-val"});
  const focusSliderRow = el("div", {class: "col-scan-focus-row", hidden: true}, focusRange, focusValue);
  const focusField = el("div", {class: "field col-scan-focus-field", hidden: true},
    el("span", {text: "Focus"}), focusLockLabel, focusSliderRow);
  const cardPosition = el("select", {}, el("option", {value: "auto", text: "Fit camera frame"}),
    el("option", {value: "upright", text: "Upright"}), el("option", {value: "sideways", text: "Sideways"}));
  const positionField = el("label", {class: "field", hidden: true}, el("span", {text: "Card position"}), cardPosition);
  const video = el("video", {muted: true, autoplay: true, playsinline: true, "aria-label": "Live card preview"});
  video.muted = true;
  const guide = el("span", {class: "col-scan-live-guide", "aria-hidden": "true"});
  const polygon = svgEl("polygon", {"vector-effect": "non-scaling-stroke"});
  const outline = svgEl("svg", {class: "col-scan-detected-outline", viewBox: "0 0 1000 1000",
    preserveAspectRatio: "none", "aria-hidden": "true", hidden: true}, polygon);
  const snap = el("span", {class: "col-scan-live-snap", hidden: true, "aria-hidden": "true", text: "✓ Captured"});
  const preview = el("div", {class: "col-scan-live-frame", hidden: true}, video, guide, outline, snap);
  const cues = colScanCues({frame: preview, guide, snap});
  const placement = el("p", {class: "sub", hidden: true});
  const status = el("p", {class: "col-scan-live-status", role: "status", "aria-atomic": "true"});
  const previewSlot = el("div", {class: "col-scan-camera-preview"}, preview);
  const settings = el("button", {type: "button", class: "btn col-scan-camera-settings",
    text: "Settings", "aria-label": "Camera settings", "aria-expanded": "false"});
  const hud = colScanHudActions({settings, isHere: () => Boolean(run?.playing && here()),
    getTrack: () => run?.track, onUnlock: () => feedback.unlock?.()});
  const zoomCtrl = typeof colScanZoomControls === "function" ? colScanZoomControls({
    previewSlot, isHere: () => Boolean(run?.playing && here()),
    onZoomChange: (nextZoom, {persist = true} = {}) => {
      if (!run?.playing) return;
      run.zoom = nextZoom;
      if (persist && run.cameraKey && typeof colLiveSaveZoomPref === "function") colLiveSaveZoomPref(run.cameraKey, nextZoom);
      geometry(run);
      if (back.hidden && !run.draining) tick(run);
    },
  }) : null;
  const settingsHeading = el("h3", {text: "Camera settings", hidden: true});
  const back = el("button", {type: "button", class: "btn col-scan-settings-back", text: "Back to camera", hidden: true});
  const settingsPanel = el("div", {class: "col-scan-camera-preferences"}, settingsHeading, back, placement, picker, focusField, zoomCtrl?.settingsField, positionField, manualOption);
  const {cameraView, targetSlot, hudCount, tray, ambient} = colScanCameraChrome(
    status, previewSlot, shutter, settings, end, hud?.element, cues.printingCue, zoomCtrl?.element);
  hud?.bindGestureUnlock(cameraView);
  tray.append(emptyGuide);
  const root = el("section", {class: "col-scan-live col-scan-main-camera", "aria-label": "Live camera"},
    start, cameraView, settingsPanel);
  const devices = navigator.mediaDevices;
  let run = null, presentation = 0;
  const attached = () => root.isConnected && !document.hidden;
  const here = () => attached() && isCurrent();
  const current = session => run === session && here();
  function interruptDetector(session, action = "interrupt", capturedScene, capturedPatch) {
    session.cameraHint = session.textIssue = null;
    if (!session.detector) return;
    if (action === "latch") session.detector.latch(capturedScene, capturedPatch);
    else session.detector.interrupt();
  }
  const setCount = (cards = 0, pending = 0, opts = {}) => colScanSetHudCount(hudCount, cards, pending, opts);
  let instruction = "";
  function say(words = instruction, state = (words === instruction ? status.dataset.state : "")) {
    const offerEmpty = (state === "captured" || state === "clear" || state === "wait-clear") &&
      run?.detector?.latched &&
      performance.now() - run.lastCapture >= 2000 && !shutter.disabled;
    if (!offerEmpty && !emptyGuide.hidden) focusStop(emptyGuide);
    emptyGuide.hidden = !offerEmpty;
    instruction = words;
    if (status.dataset.state !== state) status.dataset.state = state || "";
    const count = run?.queue.length || 0;
    const progress = count && !run.draining ? " 1 processing" + (count > 1 ? ` · ${count - 1} queued.` : ".") : "";
    if (status.textContent !== words + progress) status.textContent = words + progress;
  }
  const unsupported = window.isSecureContext === false
    ? "Live camera needs HTTPS or localhost. You can still take a photo."
    : !devices?.getUserMedia ? "Live camera is unavailable in this browser. You can still take a photo." : "";

  function clearOutline(session) {
    cues.clearPrinting();
    session.outline?.interrupt();
    outline.setAttribute("hidden", "");
    polygon.removeAttribute("points");
    delete outline.dataset.state;
  }

  function trackOutline(session, crop, now, blocked, precomputed = null) {
    if (!session.outline) return;
    try {
      session.outlineCanvas ||= document.createElement("canvas");
      const quad = session.detector?.atBackground ? null
        : (precomputed ? precomputed.quad : colOutlineFrame(session.outlineCanvas, video, crop));
      const visible = !blocked && session.outline.update(quad, now, feedback.detected);
      if (visible) {
        polygon.setAttribute("points", visible.map(([x, y]) => Math.round(x*1000) + "," + Math.round(y*1000)).join(" "));
        // A reading for a previously queued card never changes the outline on the live preview.
        outline.dataset.state = "detected";
        outline.removeAttribute("hidden");
      } else {
        outline.setAttribute("hidden", "");
        outline.dataset.state = "detected";
      }
      // Map normalized video coordinates into the upright 40×56 motion guide.
      // The preview can see a rim just outside the guide; keep that position.
      const guideCorners = quad?.map(([x, y]) => {
        const u = (x * video.videoWidth - crop.x) / crop.width, v = (y * video.videoHeight - crop.y) / crop.height;
        return [(crop.sideways ? 1 - v : u) * COL_LIVE_WIDTH, (crop.sideways ? u : v) * COL_LIVE_HEIGHT];
      }) || null;
      return {guideCorners, quad};
    } catch (_) {
      // Capture can still work if the optional low-resolution preview analysis fails.
      clearOutline(session);
      session.outline = null;
    }
  }

  function releaseCamera(session) {
    feedback.closeLatest?.();
    closeSettings(false);
    if (ambient) ambient.width = 0;
    session.track?.removeEventListener("ended", session.ended);
    if (session.lease) session.lease.release();
    else colLiveRelease(session.stream);
    session.stream = null;
    if (session.frameCallback != null) video.cancelVideoFrameCallback?.(session.frameCallback);
    video.srcObject = null;
    if (session.sample._down) session.sample._down.width = 0;
    if (session.outlineCanvas?._down) session.outlineCanvas._down.width = 0;
    session.sample.width = session.still.width = 0;
    if (session.alternateStill) session.alternateStill.width = 0;
    if (session.qualityCanvas) session.qualityCanvas.width = 0;
    clearOutline(session);
    if (session.outlineCanvas) session.outlineCanvas.width = 0;
    session.best = session.second = null;
    hud?.setActive(false);
    zoomCtrl?.setActive(false);
    cues.reset();
    feedback.attachCues?.(null);
    end.hidden = shutter.hidden = emptyGuide.hidden = preview.hidden = picker.hidden = focusField.hidden = true;
    placement.hidden = positionField.hidden = manualOption.hidden = true;
  }

  function closeSettings(focus = true) {
    if (back.hidden) return false;
    settingsHeading.hidden = back.hidden = true;
    root.classList.remove("col-scan-show-settings");
    cameraView.inert = false;
    settings.setAttribute("aria-expanded", "false");
    // Rotation can return to the wide layout, where the settings are already inline.
    if (focus) (settings.checkVisibility?.() === false ? end : settings).focus({preventScroll: true});
    if (focus) onChange?.();
    return true;
  }
  settings.addEventListener("click", () => {
    if (!run?.playing || !here()) return;
    zoomCtrl?.collapse?.();
    interruptDetector(run);
    run.detectionState = null; run.best = run.second = null;
    clearOutline(run);
    cameraView.inert = true;
    settings.setAttribute("aria-expanded", "true");
    root.classList.add("col-scan-show-settings");
    settingsHeading.hidden = back.hidden = false; back.focus({preventScroll: true});
  });
  back.addEventListener("click", () => closeSettings());
  settingsPanel.addEventListener("keydown", event => {
    if (event.key === "Escape" && closeSettings()) { event.preventDefault(); event.stopPropagation(); }
  });

  function stop(reason = "Camera stopped.", finished) {
    const session = run;
    if (!session) { if (!root.isConnected) hud?.dispose(); return; }
    const restoreFocus = here() && (root.contains(document.activeElement) || session.returnFocus);
    run = null;
    clearTimeout(session.timer);
    session.timer = null;
    window.removeEventListener("pagehide", session.leave);
    document.removeEventListener("visibilitychange", session.visibility);
    releaseCamera(session);
    if (!root.isConnected) hud?.dispose();
    const remaining = session.queue.map(item => item.label);
    for (const item of session.queue) item.cancelEncoding();
    session.queue.length = 0;
    start.hidden = false; camera.disabled = false;
    if (remaining.length) {
      interrupted(remaining);
      say(reason + " Interrupted captures need checking.");
    } else say(reason);
    onChange?.();
    if (here() && !remaining.length && finished?.()) return;
    const sheetBody = root.closest(".sheet-body");
    if (sheetBody) sheetBody.scrollTop = 0;
    if (restoreFocus && here()) start.focus({preventScroll: true});
  }

  function geometry(session) {
    const w = video.videoWidth, h = video.videoHeight;
    if (!w || !h) return null;
    const sideways = cardPosition.value === "sideways" || (cardPosition.value !== "upright" && w > h);
    const maxZoom = typeof colLiveMaxZoom === "function" ? colLiveMaxZoom(w, h, sideways) : 1;
    const zoom = typeof colLiveClampZoom === "function" ? colLiveClampZoom(session.zoom ?? 1, maxZoom) : 1;
    if (session.w !== w || session.h !== h || session.crop?.sideways !== sideways || session.crop?.zoom !== zoom || session.maxZoom !== maxZoom) {
      clearOutline(session);
      session.w = w; session.h = h; session.maxZoom = maxZoom; session.zoom = zoom;
      session.cameraHint = session.textIssue = null;
      session.crop = colScanLiveCrop(w, h, sideways, zoom);
      zoomCtrl?.configure({maxZoom, zoom});
      placement.textContent = sideways ? "Fill the guide with the top of the card pointing left."
        : "Fill the guide with the card upright.";
      placement.hidden = false;
      positionField.hidden = false;
      preview.style.setProperty("--col-live-ratio", String(w / h));
      const c = session.crop;
      // On short phones the preview can crop empty space outside the guide.
      preview.style.setProperty("--col-live-view-height", String(Math.min(1, c.height / h + .08 / zoom)));
      preview.style.setProperty("--col-live-view-width", String(Math.min(1, c.width / w + .05 / zoom)));
      if (ambient) { ambient.width = 32; ambient.height = Math.max(1, Math.round(32 * h / w)); }
      guide.style.left = (100 * c.x / w) + "%"; guide.style.top = (100 * c.y / h) + "%";
      guide.style.width = (100 * c.width / w) + "%"; guide.style.height = (100 * c.height / h) + "%";
      if (session.detector) {
        // Rotation invalidates the old background. A card already counted
        // before the turn still has to leave before it can count again.
        const held = session.detector.latched || session.waitForRemoval;
        session.detector.reset();
        if (held) interruptDetector(session, "latch");
        session.waitForRemoval = false;
        session.signalReady = true;
        session.detectionState = null;
        session.best = session.second = null;
      }
    }
    return session.crop;
  }

  function frameReady(session) {
    return session.playing && session.track.readyState === "live" && !session.track.muted
      && !video.paused && video.readyState >= video.HAVE_CURRENT_DATA && video.videoWidth > 0 && video.videoHeight > 0;
  }

  function scheduleTick(session) {
    clearTimeout(session.timer);
    session.timer = null;
    if (run !== session) return;
    const delay = session.lastTickStart == null ? COL_LIVE_TICK_MS
      : Math.max(16, COL_LIVE_TICK_MS - Math.max(0, performance.now() - session.lastTickStart));
    session.timer = setTimeout(() => {
      session.timer = null;
      if (run !== session) return;
      tick(session);
      if (run === session) scheduleTick(session);
    }, delay);
  }

  // The UI heartbeat runs even on a frozen camera. Only an actual video frame can
  // contribute to a burst or prove the guide was cleared between identical copies.
  function watchFrames(session) {
    if (!video.requestVideoFrameCallback) return;
    const presented = (_, metadata) => {
      if (run !== session || !session.stream) return;
      session.presentedFrame = metadata.presentedFrames;
      session.frameCallback = video.requestVideoFrameCallback(presented);
      const now = performance.now();
      if (session.playing && !session.ticking &&
          now - (session.lastTickStart ?? -Infinity) >= COL_LIVE_TICK_MS &&
          now - (session.lastTickEnd ?? -Infinity) >= 16) {
        clearTimeout(session.timer);
        session.timer = null;
        tick(session);
        if (run === session) scheduleTick(session);
      }
    };
    session.frameCallback = video.requestVideoFrameCallback(presented);
  }

  function frameStamp(session) {
    if (session.frameCallback != null) return session.presentedFrame;
    const quality = video.getVideoPlaybackQuality?.();
    if (quality?.totalVideoFrames) return quality.totalVideoFrames - quality.droppedVideoFrames;
    return video.webkitDecodedFrameCount || video.currentTime;
  }

  function focusStop(...controls) {
    if (controls.includes(document.activeElement)) end.focus({preventScroll: true});
  }

  function captureWait(session) {
    const count = session.queue.length;
    const processing = "Hold the next card. Wait for the current captures to finish processing.";
    if (count >= COL_LIVE_QUEUE) return processing;
    // Encoding happens asynchronously. Reserve room for the largest supported JPEG
    // from each frame until its actual size is known, including the active read.
    const used = session.queue.reduce((total, item) => total + item.bytes, 0);
    const next = session.detector ? 2 : 1;
    if (used + next * COL_SCAN_IMAGE_CHARS > COL_LIVE_QUEUE_BYTES) return processing;
    const reservedPhotoBytes = session.queue.reduce((total, item) => total + item.reviewBytes, 0);
    if (canCapture(count, reservedPhotoBytes)) return "";
    return captureWaitReason?.(count, reservedPhotoBytes) || (count ? processing : "Check the waiting cards to continue scanning.");
  }

  function finishing(session) {
    say(`${session.draining} Reading ${plural(session.queue.length, "remaining card")}… You can cancel the batch.`);
  }

  function finishCamera(reason, finished) {
    if (!run || !here()) return;
    if (!run.queue.length) { stop(reason, finished); return; }
    if (run.draining) return;
    run.draining = reason;
    run.finished = finished;
    run.returnFocus = root.contains(document.activeElement);
    releaseCamera(run);
    finishing(run);
    onChange?.();
  }

  /** An explicitly withdrawn presentation frees its slot immediately. Keep the detector
   * latched so the same physical card still in the guide cannot reappear as a new copy. */
  function withdraw(source) {
    const session = run;
    if (!session || !here()) return false;
    const index = session.queue.findIndex(item => item.label === source);
    if (index < 0) return false;
    const [item] = session.queue.splice(index, 1);
    item.cancelEncoding();
    onChange?.(); // Abort an in-flight request once its presentation has left the queue.
    if (session.draining && session.queue.length) finishing(session);
    else say();
    return true;
  }

  async function readQueue(session) {
    if (session.reading) return;
    session.reading = true;
    const valid = () => current(session);
    try {
      while (valid() && session.queue.length && feedback.latestToggle?.getAttribute("aria-expanded") !== "true") {
        const item = session.queue[0], label = item.label;
        const ownsRead = () => valid() && session.queue[0] === item;
        session.inFlight = true;
        const [best, alternate] = await item.images;
        if (!ownsRead()) { session.inFlight = false; continue; }
        if (best || alternate) {
          try {
            const result = await submit(best || alternate, ownsRead, label, best ? alternate : null);
            if (result === "failed" && ownsRead()) {
              interrupted([label]);
            }
          } catch (_) {
            // A reader can fail after staging its result. The owner checks whether
            // this presentation already settled before adding a review entry.
            if (ownsRead()) {
              interrupted([label]);
            }
          }
        } else {
          captureError(label, "The camera image could not be encoded. Identify this card or scan it again.");
        }
        session.inFlight = false;
        if (!ownsRead()) continue;
        session.queue.shift();
        onSettled?.(label);
        onChange?.();
        if (session.draining && session.queue.length) finishing(session);
        else say();
      }
    } finally {
      session.inFlight = session.reading = false;
      if (run === session && (!valid() || (session.draining && !session.queue.length))) stop(session.draining || undefined, session.finished);
    }
  }

  function capture(session) {
    cues.clearPrinting();
    hud?.resetLightStreak?.();
    // toBlob snapshots this call's pixels before the still canvas is reused for the next card.
    const label = "Live card " + (++presentation);
    const {best, alternate} = encodePresentation(session, true, COL_LIVE_QUALITY);
    const item = {label, bytes: COL_SCAN_IMAGE_CHARS * (alternate ? 2 : 1), reviewBytes: COL_SCAN_IMAGE_CHARS};
    item.images = new Promise(resolve => {
      item.cancelEncoding = () => resolve([]);
      Promise.all([best, alternate]).then(images => {
        item.bytes = colScanPhotoChars(images[0]) + colScanPhotoChars(images[1]);
        item.reviewBytes = Math.max(colScanPhotoChars(images[0]), colScanPhotoChars(images[1]));
        resolve(images);
      });
    });
    session.queue.push(item);
    session.lastCapture = performance.now();
    const captureState = "clear";
    if (session.outline?.visible) outline.dataset.state = captureState;
    focusStop(camera);
    camera.disabled = shutter.disabled = true;
    colScanSetData(guide, "state", captureState);
    cues.showSnap(colScanSnapText(label));
    onCapture?.(label);
    if (!feedback.attachCues) cues.pulse("capture");
    feedback.capture(label);
    say("Move card out for next.", captureState);
    readQueue(session);
  }

  function tick(session) {
    if (run !== session || session.ticking) return;
    session.ticking = true;
    session.lastTickStart = performance.now();
    try {
      tickStep(session);
    } finally {
      session.ticking = false;
      session.lastTickEnd = performance.now();
    }
  }

  function tickStep(session) {
    if (run !== session) return;
    if (!snap.hidden && performance.now() - session.lastCapture >= 550) cues.clearSnap();
    if (!here()) { stop(); return; }
    if (!session.playing || session.draining) return;
    if (session.track.readyState === "ended") { session.ended(); return; }
    camera.disabled = session.reading;
    if (!back.hidden) return;
    if (feedback.latestToggle?.getAttribute("aria-expanded") === "true") {
      cues.clearPrinting();
      cues.clearSnap();
      guide.dataset.state = "paused";
      say("Scanning paused. Close the card controls to continue.", "paused");
      return;
    }
    if (!frameReady(session)) {
      // A stalled or muted stream cannot prove that the card was removed.
      interruptDetector(session);
      session.detectionState = null;
      clearOutline(session);
      guide.dataset.state = "waiting";
      focusStop(shutter);
      shutter.disabled = true;
      say("Waiting for a camera image. If it stays blank, restart the camera or take a photo.");
      return;
    }
    const now = performance.now(), stamp = frameStamp(session);
    const fresh = stamp != null && stamp !== session.lastFrame;
    if (now - session.lastFrameAt > 1200) {
      // Timers can pause too. A fresh frame after a gap starts a new observation.
      interruptDetector(session);
      session.detectionState = null;
      clearOutline(session);
      if (!fresh) {
        guide.dataset.state = "waiting";
        shutter.disabled = true;
        say("Waiting for a new camera frame. If the preview stays frozen, restart the camera.");
        return;
      }
    }
    if (fresh) { session.lastFrame = stamp; session.lastFrameAt = now; }
    try {
      const crop = geometry(session);
      if (ambient && fresh && (session.ambientAt == null || now - session.ambientAt >= 250)) {
        session.ambientAt = now;
        ambient.getContext("2d")?.drawImage(video, 0, 0, ambient.width, ambient.height);
      }
      const wait = captureWait(session);
      shutter.disabled = Boolean(wait) || now - session.lastCapture < 350;
      let frame, outlineRead = false, observation, precomputedOutline = null, frameQuality, frameQuad;
      function observeGuide() {
        if (!outlineRead) { observation = trackOutline(session, crop, now, wait, precomputedOutline); outlineRead = true; }
        return observation?.guideCorners;
      }
      // Even with a full queue, keep watching for the previous card to leave the guide.
      if (session.detector && fresh && (!wait || session.detector.latched)) {
        if (session.outline && !wait && !session.detector.atBackground) {
          session.outlineCanvas ||= document.createElement("canvas");
          const shared = colOutlineFrameAndSample(session.outlineCanvas, session.sample, video, crop);
          if (shared) {
            frame = shared.frame;
            precomputedOutline = {quad: shared.quad};
          }
        }
        frame ||= colLiveSample(session.sample, video, crop);
        session.textIssue = null;
        session.detectionState = session.detector.advance(frame, now, observeGuide, motionCorners => {
          observeGuide();
          // The motion detector can reject the preview's rim and locate the card
          // elsewhere. Score the same object that actually qualified for capture.
          const usePreview = !motionCorners || motionCorners === observation?.guideCorners;
          const quad = usePreview ? observation?.quad : motionCorners.map(([x, y]) => {
            const u = x / COL_LIVE_WIDTH, v = y / COL_LIVE_HEIGHT;
            return [(crop.x + (crop.sideways ? v : u) * crop.width) / video.videoWidth,
              (crop.y + (crop.sideways ? 1-u : v) * crop.height) / video.videoHeight];
          });
          ({quality: frameQuality} = colLiveObserveSteadyFrame(session, video, crop, frame, quad));
          frameQuad = quad;
          return session.textIssue;
        });
        if (!snap.hidden && (session.detectionState !== "clear" ||
            (session.detector.latched && session.detector.previousCardMayHaveLeft?.(frame)))) {
          cues.clearSnap();
        }
      }
      const label = session.detector?.latched ? "Capture next card" : captureText;
      if (shutter.textContent !== label) {
        shutter.textContent = label;
        if (label !== captureText) shutter.title = "Use this if you have already placed a different card in the corners.";
        else shutter.removeAttribute("title");
      }
      shutter.classList.toggle("col-scan-next-card", Boolean(session.detector?.latched));
      const stalled = session.detector?.latched && now - session.lastCapture >= 2000;
      const hint = session.cameraHint;
      const struggling = !wait && !session.detector?.latched && hint?.shown && hint.shown === hint.candidate &&
        now - hint.since >= 2000;
      const hideShutter = !manual.checked && !stalled && !struggling;
      if (hideShutter && !shutter.hidden) focusStop(shutter);
      shutter.hidden = hideShutter;
      if (wait) {
        if (!session.detector?.latched) interruptDetector(session);
        if (session.detector) session.signalReady = true;
        session.detectionState = null;
        clearOutline(session);
        guide.dataset.state = "waiting";
        say(wait);
        return;
      }
      if (fresh) {
        observeGuide();
        if (session.detector) {
          if (session.detectionState === "steady") hud?.observeLight?.(frame, frameQuality);
          else hud?.resetLightStreak?.();
          if (session.detectionState === "steady" && frameQuad) cues.observePrinting(frameQuad, frameQuality);
          else if (session.detectionState === "align" && observation?.quad) cues.observePrinting(observation.quad, null);
          else cues.clearPrinting();
        }
      }
      const state = session.detectionState;
      if (!state) return;
      if (state === "capture") {
        session.signalReady = true; session.detectionState = "clear";
        capture(session); return;
      }
      const ready = state === "waiting" && !shutter.disabled;
      const prompt = colScanMovementPrompt(session, state, ready, now, frame, observation?.guideCorners);
      const viewState = prompt.state;
      colScanSetData(guide, "state", cues.guideState ? cues.guideState(viewState) : viewState);
      if (ready) cues.clearSnap();
      say(prompt.words, viewState);
      if (session.signalReady && prompt.state === "ready") {
        session.signalReady = false;
        if (!feedback.attachCues) cues.pulse("ready");
        feedback.ready?.();
      }
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  }

  function formatFocusVal(val, step) {
    if (!Number.isFinite(val)) return "";
    return step >= 1 ? String(Math.round(val)) : Number(val).toFixed(step >= 0.1 ? 1 : 2);
  }

  function queueFocusApply(session, pref) {
    if (!session?.track || typeof colLiveApplyTrackFocus !== "function") return;
    session.pendingFocus = pref;
    if (session.focusApplying) return;
    session.focusApplying = true;
    (async () => {
      try {
        while (session.pendingFocus && run === session && session.track) {
          const next = session.pendingFocus;
          session.pendingFocus = null;
          await colLiveApplyTrackFocus(session.track, next);
        }
      } finally {
        session.focusApplying = false;
      }
    })();
  }

  function syncFocusControls(session) {
    const caps = typeof colLiveTrackFocusCapabilities === "function" ? colLiveTrackFocusCapabilities(session.track) : null;
    session.focusCaps = caps;
    if (!caps) { focusField.hidden = true; return; }
    const key = typeof colLiveFocusKey === "function" ? colLiveFocusKey(session.track) : "default";
    session.focusKey = key;
    const saved = typeof colLiveLoadFocusPref === "function" ? colLiveLoadFocusPref(key) : null;
    if (caps.hasRange) {
      focusRange.min = String(caps.min);
      focusRange.max = String(caps.max);
      focusRange.step = String(caps.step);
      const initDist = (saved && Number.isFinite(saved.distance))
        ? Math.min(caps.max, Math.max(caps.min, saved.distance))
        : (Number.isFinite(caps.currentDistance) ? caps.currentDistance : (caps.min + caps.max) / 2);
      focusRange.value = String(initDist);
      focusValue.textContent = formatFocusVal(initDist, caps.step);
    }
    const isManual = Boolean(saved?.manual);
    focusLock.checked = isManual;
    focusSliderRow.hidden = !(caps.hasRange && isManual);
    focusField.hidden = false;
    if (isManual) queueFocusApply(session, {manual: true, distance: caps.hasRange ? Number(focusRange.value) : null});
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

  async function begin(waitForRemoval = false) {
    if (run || !here()) return;
    if (unsupported || !canScan()) return;
    const session = {playing: false, reading: false, lastCapture: -Infinity, queue: [], sample: document.createElement("canvas"),
      still: document.createElement("canvas"), outline: new ColScanOutline(), stream: null,
      detector: new ColScanLiveDetector(), waitForRemoval};
    run = session;
    session.sample.width = COL_LIVE_WIDTH; session.sample.height = COL_LIVE_HEIGHT;
    session.leave = () => { if (run === session) stop("Camera stopped."); };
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
    scheduleTick(session);
    feedback.attachCues?.(cues); feedback.unlock?.(); onChange?.();
    try {
      if (!current(session)) { if (run === session) stop(); return; }
      const selection = camera.value ? {deviceId: {exact: camera.value}} : {facingMode: {ideal: "environment"}};
      const savedPref = camera.value && typeof colLiveLoadFocusPref === "function" ? colLiveLoadFocusPref(camera.value) : null;
      // Preserve collector text on a 4K webcam or phone. The detector samples only a tiny guide.
      const constraints = {audio: false, video: {...selection,
        width: {ideal: 3840}, height: {ideal: 2160}, frameRate: {ideal: 30, min: 15},
        ...(savedPref?.manual ? {} : {focusMode: {ideal: "continuous"}})}};
      if (acquireCamera) session.lease = acquireCamera(devices, constraints);
      const stream = await (session.lease?.promise || devices.getUserMedia(constraints));
      if (!current(session)) {
        if (session.lease) session.lease.release();
        else colLiveRelease(stream);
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
      session.cameraKey = typeof colLiveFocusKey === "function" ? colLiveFocusKey(session.track) : "default";
      const savedZoom = typeof colLiveLoadZoomPref === "function" ? colLiveLoadZoomPref(session.cameraKey) : null;
      session.zoom = Number.isFinite(savedZoom) ? savedZoom : 1;
      feedback.unlock?.();
      hud?.setActive(true, session.track);
      zoomCtrl?.setActive(true);
      syncFocusControls(session);
      say("Opening the viewfinder…", "waiting");
      session.lastFrameAt = performance.now();
      watchFrames(session);
      shutter.hidden = !manual.checked;
      manualOption.hidden = false; shutter.disabled = true;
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

  start.addEventListener("click", () => begin());
  end.addEventListener("click", () => finishCamera("Camera stopped.", onBatchStopped));
  camera.addEventListener("change", () => {
    if (!run || run.reading || !here()) return;
    const held = Boolean(run.detector?.latched);
    stop();
    begin(held);
  });
  cardPosition.addEventListener("change", () => { if (run) tick(run); });
  manual.addEventListener("change", () => { if (run) tick(run); });
  function applyFocus(isManual) {
    if (!run?.focusCaps || (isManual && !run.focusCaps.hasRange && !focusLock.checked)) return;
    const dist = run.focusCaps.hasRange ? Number(focusRange.value) : null;
    focusLock.checked = isManual;
    focusSliderRow.hidden = !(run.focusCaps.hasRange && isManual);
    if (run.focusCaps.hasRange) focusValue.textContent = formatFocusVal(dist, run.focusCaps.step);
    const pref = {manual: isManual, distance: dist};
    if (typeof colLiveSaveFocusPref === "function") colLiveSaveFocusPref(run.focusKey, pref);
    queueFocusApply(run, pref);
  }
  focusLock.addEventListener("change", () => applyFocus(focusLock.checked));
  focusRange.addEventListener("input", () => { if (run?.focusCaps?.hasRange) applyFocus(true); });
  function manualFrameAvailable() {
    return run && !run.draining && !shutter.hidden && back.hidden && feedback.latestToggle?.getAttribute("aria-expanded") !== "true"
      && here() && frameReady(run) && !captureWait(run)
      && performance.now() - run.lastCapture >= 350 && performance.now() - run.lastFrameAt <= 1200;
  }
  emptyGuide.addEventListener("click", () => {
    if (emptyGuide.hidden || !manualFrameAvailable() || !run.detector?.latched ||
        performance.now() - run.lastCapture < 2000) return;
    try {
      const frame = colLiveSample(run.sample, video, geometry(run));
      run.detector.reset(frame, true, true);
      run.best = run.second = null;
      run.signalReady = true; run.detectionState = "waiting";
      clearOutline(run); tick(run);
    } catch (_) { say("Couldn't read the empty guide. Try again when the camera image is steady."); }
  });
  shutter.addEventListener("click", () => {
    if (!manualFrameAvailable()) return;
    try {
      const crop = geometry(run);
      run.best = colLiveShutterCrop(run.outline && (run.outlineCanvas ||= document.createElement("canvas")), video, crop);
      run.second = null;
      colLiveKeepStill(run.still, video, run.best.crop, COL_LIVE_SIDE);
      if (run.detector) {
        let capturedScene, capturedPatch;
        try {
          const frame = colLiveSample(run.sample, video, crop);
          capturedScene = colLiveTiles(frame);
          capturedPatch = colLiveCardPatch(frame);
        }
        catch (_) { /* The captured still can be submitted without a motion signature. */ }
        interruptDetector(run, "latch", capturedScene, capturedPatch);
        run.signalReady = true; run.detectionState = "clear";
      }
      capture(run);
    } catch (_) { stop("The video frame couldn't be read. Restart the camera or take a photo."); }
  });
  if (unsupported) { start.disabled = true; say(unsupported); }

  return {element: root, previewSlot, targetSlot, hudCount, tray, settingsPanel, cues, clearSnap: cues.clearSnap,
    setCount, start: begin, stop, dispose() { hud?.dispose(); }, closeSettings, withdraw,
    resumeReads() { if (run?.queue.length && current(run)) readQueue(run); },
    finish: finished => finishCamera("Camera stopped.", finished), finishQueued() {
    if (!run?.queue.length || !here()) return false;
    finishCamera("Camera stopped.");
    return true;
  }, refresh: () => { start.disabled = Boolean(unsupported) || !canScan(); },
    waiting(lastSettled) {
      const queue = run?.queue;
      return queue?.length ? queue.length - Number(queue[0].label === lastSettled) : 0;
    },
    get queuedSources() { return run?.queue.map(item => item.label) || []; },
    get holdingCard() { return Boolean(run?.detector?.latched); },
    get canReview() { return Boolean(run?.playing && !run.draining); },
    get active() { return Boolean(run); }, get draining() { return Boolean(run?.draining); }};
}
