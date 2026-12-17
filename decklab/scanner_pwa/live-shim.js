/* Minimal browser-only shim for running Deck Lab's verbatim household live camera
 * modules (camera-stream, collection-scan-outline, collection-scan-quality,
 * collection-scan-cues, collection-scan-live) inside the zero-PC Scanner PWA. */
"use strict";

const STORE = "decklab-scanner-pwa:";
const COL_SCAN_SIDE = 3000;
const COL_SCAN_SMALL_SIDE = 2000;
const COL_SCAN_QUALITY = 0.85;
const COL_SCAN_MAX = 4 * 1024 * 1024;
const COL_SCAN_IMAGE_CHARS = 4 * Math.ceil(COL_SCAN_MAX / 3);

function setProps(node, props) {
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key === "class") node.setAttribute("class", value);
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else if (key === "style" && node.style) node.style.cssText = String(value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
}

function add(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false || child === "") continue;
    node.append(typeof Node !== "undefined" && child instanceof Node ? child : String(child));
  }
  return node;
}

function el(tag, props, ...children) {
  const node = document.createElement(tag);
  setProps(node, props);
  return add(node, children);
}

function svgEl(tag, props, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  setProps(node, props);
  return add(node, children);
}

function clear(node) {
  node.replaceChildren();
  return node;
}

function plural(n, one, many) {
  const count = Number.isFinite(Number(n)) ? String(n) : "?";
  return `${count} ${n === 1 ? one : (many || one + "s")}`;
}

const local = {
  get(key, onFailure = null) {
    try { return window.localStorage.getItem(STORE + key); }
    catch (_) { return onFailure; }
  },
  set(key, value) {
    try { window.localStorage.setItem(STORE + key, value); return true; }
    catch (_) { return false; }
  },
  remove(key) {
    try { window.localStorage.removeItem(STORE + key); return true; }
    catch (_) { return false; }
  },
};

function colScanCanvas(width, height, longSide) {
  const scale = Math.min(1, longSide / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  return canvas;
}

function colScanPhotoChars(photo) {
  if (!photo) return 0;
  return typeof photo === "string" ? photo.length : 4 * Math.ceil((photo.size || 0) / 3);
}

function colScanJpeg(canvas, quality = COL_SCAN_QUALITY) {
  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => {
      if (blob) resolve(blob);
      else reject(new Error("That photo couldn't be encoded. Try again."));
    }, "image/jpeg", quality);
  });
}

async function colScanPhotoBase64(photo) {
  if (!photo || typeof photo === "string") return photo || "";
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("That photo couldn't be read. Try again."));
    reader.readAsDataURL(photo);
  });
  return url.slice(url.indexOf(",") + 1);
}

/** Encode captured still canvas as a compact JPEG Blob so queued cards stay tiny in iOS RAM. */
async function colScanEncodeCanvas(canvas, quality = COL_SCAN_QUALITY, {binary = false} = {}) {
  const {width, height} = canvas;
  let blob = await colScanJpeg(canvas, quality);
  if (blob.size > COL_SCAN_MAX && Math.max(width, height) > COL_SCAN_SMALL_SIDE) {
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
  if (blob.size > COL_SCAN_MAX) throw new Error("Captured photo exceeded 4 MiB.");
  if (binary && typeof Blob === "function" && blob instanceof Blob) return blob;
  return colScanPhotoBase64(blob);
}

function colScanWarmScanner() { /* ONNX models warm up in worker.js. */ }
function colScanDebug() { return null; }
function colScanLuma64() { return ""; }
function colScanInlineRetry() { return null; }

const COL_SCAN_CAMERA_HINTS = {
  dark: "Light the card from the side so the name and bottom line are visible.",
  blur: "Steady the phone. If the text stays blurry, move back a little.",
  clipped: "Move back slightly so all four card edges stay in view.",
  movement: "Rest the card on a table and steady the phone.",
};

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
  if (state === "waiting" && session.detector) {
    const opening = !session.seenLitGuide && !Number.isFinite(session.lastCapture);
    if (!opening && (!session.detector.empty || session.detector.atBackground)) return null;
    let lit = 0;
    for (const value of frame) {
      if (value > 45 && ++lit > frame.length * 0.015) {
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
  let delay = 650;
  if (!words) delay = 240;
  else if (textIssue) delay = 140;
  else if (words === COL_SCAN_CAMERA_HINTS.movement) delay = 2000;
  if (now - hint.since >= delay) hint.shown = words;
}

function colScanObserveRetryHint(view, video, guide, outline, now, cues = null) {
  const inGuide = outline?.guideCorners && colLiveInGuide(outline.guideCorners);
  if (!inGuide) cues?.observePrinting(outline?.quad, null, false);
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
        cues?.observePrinting(outline.quad, quality, false);
        issue = quality.issue;
      } catch (_) {
        cues?.clearPrinting();
      }
      words = COL_SCAN_CAMERA_HINTS[issue] || null;
    }
  } else cues?.clearPrinting();
  colScanObserveHint(view, words, now, issue);
}

function colScanMovementPrompt(session, state, ready, retry, now, frame, corners) {
  const captured = Number.isFinite(session.lastCapture);
  if (state !== "align") session.alignSince = null;
  if (state === "clear") {
    session.cameraHint = null;
    session.holdUntil = 0;
    const clearState = retry || !captured || session.rearmAfterRetry;
    if (!clearState && now - session.lastCapture >= 1800) {
      return {state: "wait-clear", words: "Clear the corners to scan next."};
    }
    return {state: "clear", words: clearState ? "Move the previous card out. Leave the corners empty." :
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
  const ambient = el("canvas", {class: "col-scan-camera-ambient", "aria-hidden": "true"});
  const railEmpty = el("div", {class: "col-scan-rail-empty", "aria-hidden": "true"},
    el("strong", {text: "Scan session"}),
    el("p", {text: "Place a card inside the corners. Scanned cards appear here."}));
  const tray = el("div", {class: "col-scan-camera-tray"}, railEmpty, modeSlot, shutter);
  const rightTools = hudActions || settings;
  controls.append(end, topCenter, rightTools);
  if (printingCue) cameraView.append(ambient, previewSlot, controls, printingCue, status, tray);
  else cameraView.append(ambient, previewSlot, controls, status, tray);
  return {cameraView, modeSlot, targetSlot, hudCount, tray, ambient};
}
