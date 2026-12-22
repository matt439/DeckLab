/* Silent-first peripheral visual cues, live printing-visibility overlay, HUD controls,
 * and shared session optional Web Audio engine (respecting the device silent switch). */
"use strict";

const COL_SCAN_PRINTING_BOX = [.045, .39, .926, .973];
const COL_SCAN_PRINTING_LABELS = {
  clear: "Set visible",
  clipped: "Show bottom-left set",
  low: "Focus set code",
};
const COL_SCAN_CUE_MS = {capture: 260, ready: 320, added: 420, duplicate: 520, review: 520, failed: 520};

let colScanSharedAudio = null;
let colScanSharedAudioCtor = null;
let colScanSharedAudioPrimed = false;
let colScanCaptureEnd = 0;
let colScanSoundPref = null;
let colScanVibratePref = null;
const colScanAudioOwners = new Set();
const colScanAudioListeners = new Set();

function colScanSetData(node, name, value) {
  if (!node) return;
  const text = String(value);
  node.setAttribute("data-" + name, text);
  if (node.dataset) node.dataset[name.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = text;
}

function colScanClearData(node, name) {
  if (!node) return;
  node.removeAttribute("data-" + name);
  if (node.dataset) delete node.dataset[name.replace(/-([a-z])/g, (_, c) => c.toUpperCase())];
}

function colScanAudioCtor() {
  return window.AudioContext || window.webkitAudioContext || null;
}

function colScanAudioSupported() {
  return Boolean(colScanAudioCtor());
}

function colScanSoundEnabled() {
  const stored = local.get("scan-sound");
  if (stored === "0") return false;
  if (stored === "1") return true;
  return colScanSoundPref !== false;
}

function colScanVibrateEnabled() {
  const stored = local.get("scan-vibrate");
  if (stored === "0") return false;
  if (stored === "1") return true;
  return colScanVibratePref !== false;
}

function colScanSetVibrateEnabled(enabled) {
  colScanVibratePref = Boolean(enabled);
  local.set("scan-vibrate", colScanVibratePref ? "1" : "0");
}

function colScanNotifyAudio() {
  for (const listener of [...colScanAudioListeners]) {
    try { listener(); } catch (_) { /* A detached listener cannot block other controls. */ }
  }
}

function colScanAudioCloseNow() {
  const current = colScanSharedAudio;
  colScanSharedAudio = null;
  colScanSharedAudioCtor = null;
  colScanSharedAudioPrimed = false;
  colScanCaptureEnd = 0;
  if (current && typeof current.close === "function") {
    try { Promise.resolve(current.close()).catch(() => {}); } catch (_) {}
  }
  colScanNotifyAudio();
}

function colScanSetSoundEnabled(enabled) {
  colScanSoundPref = Boolean(enabled);
  local.set("scan-sound", colScanSoundPref ? "1" : "0");
  if (!colScanSoundPref) colScanAudioCloseNow();
  else colScanNotifyAudio();
}

function colScanAudioDisplayState() {
  if (!colScanSoundEnabled()) return "muted";
  const AudioCtor = colScanAudioCtor();
  if (colScanSharedAudio && colScanSharedAudioCtor === AudioCtor &&
      colScanSharedAudio.state !== "running" && colScanSharedAudio.state !== "closed") {
    return "locked";
  }
  return "ready";
}

function colScanAudioRunning() {
  const AudioCtor = colScanAudioCtor();
  return Boolean(colScanSharedAudio && colScanSharedAudioCtor === AudioCtor && colScanSharedAudio.state === "running");
}

function colScanAudioRetain(owner) {
  if (owner) colScanAudioOwners.add(owner);
}

function colScanAudioRelease(owner) {
  if (owner) colScanAudioOwners.delete(owner);
  if (!colScanAudioOwners.size) colScanAudioCloseNow();
}

function colScanOnAudioChange(listener) {
  colScanAudioListeners.add(listener);
  return () => colScanAudioListeners.delete(listener);
}

function colScanAudioPrime(audio) {
  if (colScanSharedAudioPrimed || !audio || audio.state !== "running" ||
      typeof audio.createBuffer !== "function" || typeof audio.createBufferSource !== "function") return;
  try {
    const buffer = audio.createBuffer(1, 1, 22050);
    const source = audio.createBufferSource();
    source.buffer = buffer;
    source.connect(audio.destination);
    source.start(0);
    colScanSharedAudioPrimed = true;
  } catch (_) { /* Priming is optional when audio output is unavailable. */ }
}

function colScanAudioResume(audio, auto = false) {
  if (!audio || audio.state === "running" || audio.state === "closed" || typeof audio.resume !== "function") {
    if (colScanSharedAudio === audio && audio?.state === "running") colScanAudioPrime(audio);
    colScanNotifyAudio();
    return Promise.resolve();
  }
  if (auto && audio._colResuming) return Promise.resolve();
  audio._colResuming = true;
  try {
    return Promise.resolve(audio.resume()).then(() => {
      audio._colResuming = false;
      if (colScanSharedAudio === audio && audio.state === "running") colScanAudioPrime(audio);
      colScanNotifyAudio();
    }, () => {
      audio._colResuming = false;
      colScanNotifyAudio();
    });
  } catch (_) {
    audio._colResuming = false;
    colScanNotifyAudio();
    return Promise.resolve();
  }
}

/** Unlock or recover the shared session AudioContext inside a user gesture or post-play hook.
 * Never overrides iOS audioSession to bypass the physical silent switch. */
function colScanAudioUnlock() {
  if (!colScanSoundEnabled()) {
    colScanNotifyAudio();
    return Promise.resolve();
  }
  const AudioCtor = colScanAudioCtor();
  if (!AudioCtor) {
    colScanNotifyAudio();
    return Promise.resolve();
  }
  try {
    if (!colScanSharedAudio || colScanSharedAudioCtor !== AudioCtor || colScanSharedAudio.state === "closed") {
      const created = new AudioCtor();
      colScanSharedAudio = created;
      colScanSharedAudioCtor = AudioCtor;
      colScanSharedAudioPrimed = false;
      colScanCaptureEnd = 0;
      if (typeof created.addEventListener === "function") {
        created.addEventListener("statechange", () => {
          if (colScanSharedAudio !== created) return;
          colScanNotifyAudio();
          if (!document.hidden && colScanSoundEnabled() && colScanAudioOwners.size &&
              (created.state === "interrupted" || created.state === "suspended")) {
            colScanAudioResume(created, true);
          }
        });
      }
    }
    return colScanAudioResume(colScanSharedAudio);
  } catch (_) {
    colScanNotifyAudio();
    return Promise.resolve();
  }
}

function colScanAudioCue(status) {
  if (!colScanSoundEnabled() || !colScanAudioRunning()) return;
  const audio = colScanSharedAudio;
  const notes = status === "ready" ? [1040] : status === "capture" ? [640]
    : status === "added" || status === "confirmed" || status === "duplicate" ? [660, 990]
    : status === "failed" ? [240, 240, 240] : [620, 390];
  try {
    const start = status === "capture" ? audio.currentTime : Math.max(audio.currentTime, colScanCaptureEnd);
    const length = status === "capture" ? .065 : .10;
    if (status === "capture") colScanCaptureEnd = start + .12;
    notes.forEach((frequency, index) => {
      const at = start + .13 * index, end = at + length;
      const tone = audio.createOscillator(), level = audio.createGain();
      if ("type" in tone) tone.type = status === "capture" || status === "failed" ? "sine" : "triangle";
      tone.frequency.value = frequency;
      if (typeof level.gain.linearRampToValueAtTime === "function") {
        level.gain.setValueAtTime(.001, at);
        level.gain.linearRampToValueAtTime(.15, at + .006);
        level.gain.exponentialRampToValueAtTime(.001, end);
      } else {
        level.gain.setValueAtTime(.15, at);
        level.gain.exponentialRampToValueAtTime(.001, end);
      }
      tone.connect(level); level.connect(audio.destination);
      tone.onended = () => { tone.disconnect(); level.disconnect(); };
      tone.start(at); tone.stop(end);
    });
  } catch (_) { /* Audio output can vanish when devices disconnect. */ }
}

if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || !colScanAudioOwners.size || !colScanSoundEnabled()) return;
    if (colScanSharedAudio && colScanSharedAudioCtor === colScanAudioCtor() &&
        colScanSharedAudio.state !== "running" && colScanSharedAudio.state !== "closed") {
      colScanAudioResume(colScanSharedAudio, true);
    }
  });
}

function colScanNormalizeCue(status) {
  if (status === "capture" || status === "added" || status === "duplicate" ||
      status === "review" || status === "failed" || status === "ready") return status;
  if (status === "confirmed") return "added";
  if (status === "partial") return "review";
  return "";
}

function colScanPulseElement(node, cue) {
  if (!node) return;
  const normalized = cue ? colScanNormalizeCue(cue) : "";
  const next = node.dataset?.pulse === "a" ? "b" : "a";
  if (normalized) colScanSetData(node, "cue", normalized);
  colScanSetData(node, "pulse", next);
}

function colScanUpdateQtyBadge(badge, quantity, pulse = false) {
  if (!badge) return;
  const count = Number(quantity) || 0;
  if (count >= 2) {
    const text = "×" + count;
    const changed = badge.hidden || badge.textContent !== text;
    badge.textContent = text;
    badge.hidden = false;
    if (pulse || changed) colScanSetData(badge, "pulse", badge.dataset?.pulse === "a" ? "b" : "a");
  } else {
    badge.hidden = true;
    badge.textContent = "";
    colScanClearData(badge, "pulse");
  }
}

/** Map the bottom-left set/collector panel into normalized sensor coordinates on the tracked quad. */
function colScanPrintingCorners(outline) {
  const [left, right, top, bottom] = COL_SCAN_PRINTING_BOX;
  return [[left, top], [right, top], [right, bottom], [left, bottom]].map(([u, v]) =>
    [0, 1].map(i => (1 - v) * ((1 - u) * outline[0][i] + u * outline[1][i]) +
      v * ((1 - u) * outline[3][i] + u * outline[2][i])));
}

function colScanPrintingVisibility(outline, quality, nameOnly = false) {
  if (nameOnly || !Array.isArray(outline) || outline.length !== 4) {
    return {state: "idle", corners: null, label: ""};
  }
  const corners = colScanPrintingCorners(outline);
  const outside = ([x, y]) => x < .015 || x > .985 || y < .015 || y > .985;
  const clipped = outside(outline[3]) || corners.some(outside);
  if (clipped) return {state: "clipped", corners, label: COL_SCAN_PRINTING_LABELS.clipped};
  if (!quality) return {state: "idle", corners: null, label: ""};
  const footer = Number(quality.footer);
  const blurMin = typeof COL_LIVE_BLUR_MIN === "number" ? COL_LIVE_BLUR_MIN : 8;
  if (!Number.isFinite(footer) || footer < blurMin || quality.issue === "blur" || quality.issue === "dark") {
    return {state: "low", corners, label: COL_SCAN_PRINTING_LABELS.low};
  }
  return {state: "clear", corners, label: COL_SCAN_PRINTING_LABELS.clear};
}

function colScanSnapText(label) {
  const numbered = /^Live card (\d+)$/.exec(label || "");
  return numbered ? "✓ Captured #" + numbered[1] : "✓ Captured";
}

/** Silent-first viewfinder flash, capture badge, and live printing-zone visibility cues. */
function colScanCues({frame, guide, snap}) {
  const flash = el("span", {class: "col-scan-cue-flash", "aria-hidden": "true"});
  const zonePoly = svgEl("polygon", {"vector-effect": "non-scaling-stroke"});
  const printingZone = svgEl("svg", {class: "col-scan-printing-zone", viewBox: "0 0 1000 1000",
    preserveAspectRatio: "none", "aria-hidden": "true", "data-state": "idle", hidden: true}, zonePoly);
  const printingDot = el("span", {class: "col-scan-printing-dot", "aria-hidden": "true"});
  const printingText = el("span", {class: "col-scan-printing-text"});
  const printingCue = el("span", {class: "col-scan-printing-cue", "data-state": "idle", hidden: true},
    printingDot, printingText);
  if (frame) {
    if (snap && snap.parentNode === frame) {
      frame.insertBefore(printingZone, snap);
      frame.insertBefore(flash, snap);
    } else {
      frame.append(printingZone, flash);
    }
  }
  const clearGuideStates = new Set(["captured", "clear", "wait-clear"]);
  let pulseTimer = null, pulsePhase = "b", guideCue = "", guidePrevState = "clear";

  function clearFlash() {
    clearTimeout(pulseTimer);
    pulseTimer = null;
    guideCue = "";
    colScanClearData(flash, "cue");
    colScanClearData(flash, "pulse");
  }

  function pulse(status) {
    const cue = colScanNormalizeCue(status);
    if (!cue) return "";
    clearTimeout(pulseTimer);
    pulsePhase = pulsePhase === "a" ? "b" : "a";
    colScanSetData(flash, "cue", cue);
    colScanSetData(flash, "pulse", pulsePhase);
    if (cue === "review" || cue === "failed") {
      const current = guide?.dataset?.state;
      if (guide && (clearGuideStates.has(current) || guideCue)) {
        if (clearGuideStates.has(current)) guidePrevState = current;
        guideCue = cue;
        colScanSetData(guide, "state", cue);
      }
    } else guideCue = "";
    pulseTimer = setTimeout(() => {
      pulseTimer = null;
      const activeCue = guideCue;
      guideCue = "";
      if (activeCue && guide && guide.dataset?.state === activeCue) colScanSetData(guide, "state", guidePrevState);
      colScanClearData(flash, "cue");
      colScanClearData(flash, "pulse");
    }, COL_SCAN_CUE_MS[cue] || 400);
    return cue;
  }

  function guideState(state) {
    if (clearGuideStates.has(state) && guideCue) {
      guidePrevState = state;
      return guideCue;
    }
    guideCue = "";
    return state;
  }

  function clearSnap() {
    if (snap) snap.hidden = true;
  }

  function showSnap(text) {
    if (snap) {
      if (text) snap.textContent = text;
      snap.hidden = false;
    }
  }

  function clearPrinting() {
    colScanSetData(printingZone, "state", "idle");
    printingZone.setAttribute("hidden", "");
    zonePoly.removeAttribute("points");
    colScanSetData(printingCue, "state", "idle");
    if (printingText.textContent) printingText.textContent = "";
    printingCue.hidden = true;
  }

  function observePrinting(outline, quality, nameOnly = false) {
    const info = colScanPrintingVisibility(outline, quality, nameOnly);
    if (info.state === "idle") {
      clearPrinting();
      return "idle";
    }
    zonePoly.setAttribute("points", info.corners.map(([x, y]) => Math.round(x * 1000) + "," + Math.round(y * 1000)).join(" "));
    colScanSetData(printingZone, "state", info.state);
    printingZone.removeAttribute("hidden");
    colScanSetData(printingCue, "state", info.state);
    if (printingText.textContent !== info.label) printingText.textContent = info.label;
    printingCue.hidden = false;
    return info.state;
  }

  function reset() {
    clearFlash();
    clearSnap();
    clearPrinting();
  }

  return {flash, printingZone, printingCue, pulse, guideState, clearSnap, showSnap, observePrinting, clearPrinting, reset};
}

/** Right-side top HUD pills: feature-detected torch, 1-tap sound toggle, and Settings. */
function colScanHudActions({settings, isHere, getTrack, onUnlock}) {
  const torchIcon = svgEl("svg", {viewBox: "0 0 24 24", width: 20, height: 20, "aria-hidden": "true", focusable: "false"},
    svgEl("path", {d: "M13 2 5 14h6l-1 8 9-12h-6l1-8z"}));
  const soundIcon = svgEl("svg", {viewBox: "0 0 24 24", width: 20, height: 20, "aria-hidden": "true", focusable: "false"},
    svgEl("path", {d: "M11 5 6 9H3v6h3l5 4V5z"}),
    svgEl("path", {class: "col-scan-sound-waves", d: "M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"}),
    svgEl("path", {class: "col-scan-sound-mute", d: "m16 9 6 6m0-6-6 6"}));
  const torch = el("button", {type: "button", class: "btn col-scan-torch", hidden: true,
    "aria-label": "Toggle flashlight", "aria-pressed": "false"},
    torchIcon, el("span", {class: "col-scan-camera-label", text: "Toggle flashlight"}));
  const soundToggle = el("button", {type: "button", class: "btn col-scan-sound-toggle", hidden: true,
    "aria-label": "Sound cues", "aria-pressed": String(colScanSoundEnabled()), "data-audio-state": colScanAudioDisplayState()},
    soundIcon, el("span", {class: "col-scan-camera-label", text: "Sound cues"}));
  const element = el("div", {class: "col-scan-hud-actions"}, torch, soundToggle, settings);
  let active = false, torchBusy = false, dimStreak = 0;

  function setTorchNudge(nudged) {
    if (nudged) {
      colScanSetData(torch, "nudge", "low-light");
      torch.setAttribute("aria-label", "Toggle flashlight (low light)");
    } else {
      colScanClearData(torch, "nudge");
      torch.setAttribute("aria-label", "Toggle flashlight");
    }
  }

  function syncAudio() {
    const enabled = colScanSoundEnabled();
    soundToggle.setAttribute("aria-pressed", String(enabled));
    colScanSetData(soundToggle, "audio-state", colScanAudioDisplayState());
    soundToggle.hidden = !active || !colScanAudioSupported();
  }

  let unsubscribe = colScanOnAudioChange(syncAudio);
  function dispose() {
    unsubscribe?.();
    unsubscribe = null;
  }

  soundToggle.addEventListener("click", async () => {
    if (!active || !isHere()) return;
    if (colScanSoundEnabled() && colScanAudioDisplayState() === "locked") {
      await onUnlock?.();
      if (colScanAudioRunning()) { syncAudio(); return; }
      colScanSetSoundEnabled(false);
      return;
    }
    const next = !colScanSoundEnabled();
    colScanSetSoundEnabled(next);
    if (next) onUnlock?.();
  });

  torch.addEventListener("click", async () => {
    const track = getTrack?.();
    if (!active || !isHere() || !track || torchBusy) return;
    const next = !colLiveTrackTorchState(track);
    torchBusy = true;
    try {
      const applied = await colLiveSetTrackTorch(track, next);
      if (applied && active && getTrack?.() === track) {
        torch.setAttribute("aria-pressed", String(next));
        if (next) { dimStreak = 0; setTorchNudge(false); }
      }
    } finally {
      torchBusy = false;
    }
  });

  function setActive(running, track = null) {
    active = Boolean(running);
    torchBusy = false;
    if (active) unsubscribe ||= colScanOnAudioChange(syncAudio);
    syncAudio();
    const supported = active && colLiveTrackTorchSupported(track);
    torch.hidden = !supported;
    torch.setAttribute("aria-pressed", supported ? String(colLiveTrackTorchState(track)) : "false");
    dimStreak = 0;
    setTorchNudge(false);
  }

  function observeLight(frame, quality = null) {
    if (!active || torch.hidden || torch.getAttribute("aria-pressed") === "true" || !frame?.length) {
      dimStreak = 0;
      setTorchNudge(false);
      return;
    }
    let sum = 0;
    for (let i = 0; i < frame.length; i++) sum += frame[i];
    if (quality?.issue === "dark" || sum / frame.length < 105) {
      if (++dimStreak >= 8) setTorchNudge(true);
    } else {
      dimStreak = 0;
      setTorchNudge(false);
    }
  }

  function resetLightStreak() {
    dimStreak = 0;
  }

  function bindGestureUnlock(cameraView) {
    if (!cameraView) return;
    cameraView.addEventListener("pointerdown", event => {
      if (!active || !colScanSoundEnabled()) return;
      if (event.target?.closest?.(".col-scan-sound-toggle")) return;
      if (!colScanAudioRunning()) onUnlock?.();
    });
  }

  return {element, torch, soundToggle, setActive, observeLight, resetLightStreak, syncAudio, bindGestureUnlock, dispose};
}

const COL_SCAN_ZOOM_PRESETS = [1, 1.5, 2, 2.5, 3];

function colScanSetHudCount(hudCount, cards = 0, pending = 0, opts = {}) {
  if (!hudCount) return;
  const total = cards + pending;
  const hasExpected = opts.audit && typeof opts.expected === "number";
  if (!total && !hasExpected) {
    hudCount.hidden = true;
    hudCount.textContent = "";
    colScanClearData(hudCount, "over");
    return;
  }
  if (hasExpected) {
    const over = cards > opts.expected;
    if (over) colScanSetData(hudCount, "over", "true");
    else colScanClearData(hudCount, "over");
    hudCount.textContent = over ? `${cards} / ${opts.expected} (+${cards - opts.expected})`
      : opts.expected > 0 ? `${cards} / ${opts.expected} expected` : "0 expected";
    hudCount.hidden = false;
    return;
  }
  colScanClearData(hudCount, "over");
  hudCount.textContent = cards > 0 ? `${cards} ${opts.audit ? "counted" : "to add"}` : `#${total}`;
  hudCount.hidden = false;
}

/** Floating viewfinder digital-zoom pill, expandable bar, pinch handler, and synced Settings slider. */
function colScanZoomControls({previewSlot, isHere, onZoomChange}) {
  const step = typeof COL_LIVE_ZOOM_STEP === "number" ? COL_LIVE_ZOOM_STEP : 0.05;
  const fmt = z => (typeof colLiveFormatZoom === "function" ? colLiveFormatZoom(z) : `${Number(z || 1).toFixed(1)}×`);
  const clamp = (v, hi) => (typeof colLiveClampZoom === "function"
    ? colLiveClampZoom(v, hi)
    : Math.min(Math.max(1, hi), Math.max(1, Number(v) || 1)));

  const toggle = el("button", {type: "button", class: "btn col-scan-zoom-toggle",
    "aria-expanded": "false", "aria-label": "Digital zoom", text: fmt(1)});
  const presetButtons = COL_SCAN_ZOOM_PRESETS.map(value => {
    const btn = el("button", {type: "button", class: "btn col-scan-zoom-preset",
      "aria-pressed": "false", "data-zoom": String(value), text: `${value}×`});
    btn.addEventListener("click", () => { if (isHere?.()) commit(value, {persist: true}); });
    return {value, button: btn};
  });
  const presetsWrap = el("div", {class: "col-scan-zoom-presets", role: "group", "aria-label": "Zoom presets"},
    ...presetButtons.map(item => item.button));
  const closeBtn = el("button", {type: "button", class: "btn col-scan-zoom-close",
    text: "Done", "aria-label": "Close zoom controls"});
  const barHead = el("div", {class: "col-scan-zoom-bar-head"}, presetsWrap, closeBtn);
  const minusBtn = el("button", {type: "button", class: "btn col-scan-zoom-step",
    text: "−", "aria-label": "Zoom out"});
  const range = el("input", {type: "range", class: "col-scan-zoom-range",
    min: "1", max: "3", step: String(step), value: "1", "aria-label": "Digital zoom"});
  const plusBtn = el("button", {type: "button", class: "btn col-scan-zoom-step",
    text: "+", "aria-label": "Zoom in"});
  const readout = el("span", {class: "col-scan-zoom-val", text: fmt(1)});
  const sliderRow = el("div", {class: "col-scan-zoom-slider-row"}, minusBtn, range, plusBtn, readout);
  const bar = el("div", {class: "col-scan-zoom-bar", hidden: true}, barHead, sliderRow);
  const element = el("div", {class: "col-scan-zoom-control", hidden: true}, toggle, bar);

  const settingsRange = el("input", {type: "range", class: "col-scan-zoom-range",
    min: "1", max: "3", step: String(step), value: "1", "aria-label": "Digital zoom"});
  const settingsVal = el("span", {class: "col-scan-zoom-val", text: fmt(1)});
  const settingsReset = el("button", {type: "button", class: "btn col-scan-zoom-reset",
    text: "1×", "aria-label": "Reset digital zoom to 1x"});
  const settingsRow = el("div", {class: "col-scan-zoom-settings-row"}, settingsRange, settingsVal, settingsReset);
  const settingsField = el("div", {class: "field col-scan-zoom-field", hidden: true},
    el("span", {text: "Digital zoom"}), settingsRow);

  let active = false, expanded = false, maxZoom = 1, zoom = 1, pinch = null;

  function syncUi() {
    const available = active && maxZoom > 1;
    element.hidden = !available;
    settingsField.hidden = !available;
    if (!available) expanded = false;
    const text = fmt(zoom);
    toggle.textContent = text;
    toggle.setAttribute("aria-label", `Digital zoom ${text}`);
    toggle.setAttribute("aria-expanded", String(expanded));
    if (zoom > 1) colScanSetData(toggle, "zoomed", "true");
    else colScanClearData(toggle, "zoomed");
    toggle.hidden = expanded;
    bar.hidden = !expanded;
    for (const input of [range, settingsRange]) {
      input.min = "1";
      input.max = String(maxZoom);
      input.step = String(step);
      input.value = String(zoom);
      input.setAttribute("aria-valuetext", text);
    }
    readout.textContent = text;
    settingsVal.textContent = text;
    minusBtn.disabled = zoom <= 1 + 1e-6;
    plusBtn.disabled = zoom >= maxZoom - 1e-6;
    settingsReset.disabled = zoom <= 1 + 1e-6;
    for (const item of presetButtons) {
      item.button.hidden = item.value > maxZoom + 1e-6;
      item.button.setAttribute("aria-pressed", String(Math.abs(zoom - item.value) < 0.026));
    }
  }

  function commit(nextVal, {persist = true, force = false} = {}) {
    const clamped = clamp(nextVal, maxZoom);
    const changed = Math.abs(clamped - zoom) >= 1e-4;
    zoom = clamped;
    syncUi();
    if (changed || force) onZoomChange?.(zoom, {persist});
  }

  function collapse(focusToggle = false) {
    if (!expanded) return false;
    expanded = false;
    syncUi();
    if (focusToggle && !element.hidden) toggle.focus?.({preventScroll: true});
    return true;
  }

  toggle.addEventListener("click", () => {
    if (!active || maxZoom <= 1 || !isHere?.()) return;
    expanded = true;
    syncUi();
    range.focus?.({preventScroll: true});
  });
  closeBtn.addEventListener("click", () => collapse(true));
  bar.addEventListener("keydown", event => {
    if (event.key === "Escape" && collapse(true)) {
      event.preventDefault?.();
      event.stopPropagation?.();
    }
  });
  minusBtn.addEventListener("click", () => { if (isHere?.()) commit(zoom - 0.1, {persist: true}); });
  plusBtn.addEventListener("click", () => { if (isHere?.()) commit(zoom + 0.1, {persist: true}); });
  settingsReset.addEventListener("click", () => { if (isHere?.()) commit(1, {persist: true}); });
  for (const input of [range, settingsRange]) {
    input.addEventListener("input", () => { if (isHere?.()) commit(Number(input.value), {persist: false}); });
    input.addEventListener("change", () => { if (isHere?.()) commit(Number(input.value), {persist: true, force: true}); });
  }

  function touchDist(touches) {
    const a = touches[0], b = touches[1];
    return Math.hypot(b.clientX - a.clientX, b.clientY - a.clientY);
  }
  if (previewSlot && typeof previewSlot.addEventListener === "function") {
    previewSlot.addEventListener("touchstart", event => {
      if (!active || maxZoom <= 1 || !isHere?.()) { pinch = null; return; }
      if (event.touches?.length === 2) {
        const dist = touchDist(event.touches);
        if (dist >= 10) {
          pinch = {dist, startZoom: zoom};
          event.preventDefault?.();
        }
      }
    }, {passive: false});
    previewSlot.addEventListener("touchmove", event => {
      if (!pinch || event.touches?.length !== 2) return;
      if (!active || maxZoom <= 1 || !isHere?.()) { pinch = null; return; }
      event.preventDefault?.();
      const dist = touchDist(event.touches);
      if (dist >= 1) commit(pinch.startZoom * (dist / pinch.dist), {persist: false});
    }, {passive: false});
    const endPinch = event => {
      if (!pinch) return;
      if ((event.touches?.length || 0) < 2) {
        pinch = null;
        if (active && isHere?.()) onZoomChange?.(zoom, {persist: true});
      }
    };
    previewSlot.addEventListener("touchend", endPinch);
    previewSlot.addEventListener("touchcancel", endPinch);
  }

  function configure({maxZoom: nextMax = 1, zoom: nextZoom = 1} = {}) {
    maxZoom = Number.isFinite(nextMax) && nextMax > 1 ? nextMax : 1;
    zoom = clamp(nextZoom, maxZoom);
    syncUi();
  }

  function setActive(running) {
    active = Boolean(running);
    pinch = null;
    if (!active) { expanded = false; maxZoom = 1; zoom = 1; }
    syncUi();
  }

  syncUi();
  return {element, settingsField, toggle, bar, range, settingsRange, configure, setActive, collapse};
}
