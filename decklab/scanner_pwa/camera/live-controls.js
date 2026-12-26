/* Focus, zoom, device-picker, and camera-settings panel helpers extracted from
 * live.js for headroom. Shared via classic script globals and
 * window.DeckLabLiveControls. */
"use strict";

function colLiveFormatFocusVal(val, step) {
  if (!Number.isFinite(val)) return "";
  return step >= 1 ? String(Math.round(val)) : Number(val).toFixed(step >= 0.1 ? 1 : 2);
}

/** Build focus, camera-picker, position, manual, and zoom controls for the live camera sheet. */
function colScanLiveControls({
  previewSlot,
  settings,
  end,
  root,
  getRun,
  here,
  geometry,
  tick,
  onChange,
  onInterrupt,
  onClearOutline,
  onZoomPersisted,
}) {
  let cameraView = null;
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
  const placement = el("p", {class: "sub", hidden: true});
  const settingsHeading = el("h3", {text: "Camera settings", hidden: true});
  const back = el("button", {type: "button", class: "btn col-scan-settings-back", text: "Back to camera", hidden: true});

  const zoomCtrl = typeof colScanZoomControls === "function" ? colScanZoomControls({
    previewSlot, isHere: () => Boolean(getRun()?.playing && here()),
    onZoomChange: (nextZoom, {persist = true} = {}) => {
      const session = getRun();
      if (!session?.playing) return;
      session.zoom = nextZoom;
      if (persist && session.cameraKey && typeof colLiveSaveZoomPref === "function") {
        colLiveSaveZoomPref(session.cameraKey, nextZoom);
      }
      onZoomPersisted?.(nextZoom);
      geometry(session);
      if (back.hidden && !session.draining) tick(session);
    },
  }) : null;

  const settingsPanel = el(
    "div",
    {class: "col-scan-camera-preferences"},
    settingsHeading, back, placement, picker, focusField, zoomCtrl?.settingsField, positionField, manualOption,
  );

  function closeSettings(focus = true) {
    if (back.hidden) return false;
    settingsHeading.hidden = back.hidden = true;
    root.classList.remove("col-scan-show-settings");
    if (cameraView) cameraView.inert = false;
    settings.setAttribute("aria-expanded", "false");
    if (focus) (settings.checkVisibility?.() === false ? end : settings).focus({preventScroll: true});
    if (focus) onChange?.();
    return true;
  }

  settings.addEventListener("click", () => {
    const session = getRun();
    if (!session?.playing || !here()) return;
    zoomCtrl?.collapse?.();
    onInterrupt?.(session);
    session.detectionState = null; session.best = session.second = null;
    onClearOutline?.(session);
    if (cameraView) cameraView.inert = true;
    settings.setAttribute("aria-expanded", "true");
    root.classList.add("col-scan-show-settings");
    settingsHeading.hidden = back.hidden = false; back.focus({preventScroll: true});
  });
  back.addEventListener("click", () => closeSettings());
  settingsPanel.addEventListener("keydown", event => {
    if (event.key === "Escape" && closeSettings()) { event.preventDefault(); event.stopPropagation(); }
  });

  function queueFocusApply(session, pref, prevPref = null) {
    if (!session?.track || typeof colLiveApplyTrackFocus !== "function") return;
    session.pendingFocus = { pref, prevPref };
    if (session.focusApplying) return;
    session.focusApplying = true;
    (async () => {
      try {
        while (session.pendingFocus && getRun() === session && session.track) {
          const { pref: next, prevPref: fallback } = session.pendingFocus;
          session.pendingFocus = null;
          const res = await colLiveApplyTrackFocus(session.track, next);
          if (res && res.ok === false && getRun() === session) {
            const revert = fallback || { manual: false, distance: null };
            const isManual = Boolean(revert.manual);
            focusLock.checked = isManual;
            focusSliderRow.hidden = Boolean(!session.focusCaps?.hasRange || !isManual);
            if (session.focusCaps?.hasRange && Number.isFinite(revert.distance)) {
              focusRange.value = String(revert.distance);
              focusValue.textContent = colLiveFormatFocusVal(revert.distance, session.focusCaps.step);
            }
            if (typeof colLiveSaveFocusPref === "function") colLiveSaveFocusPref(session.focusKey, revert);
          } else if (typeof colLiveSaveFocusPref === "function") {
            colLiveSaveFocusPref(session.focusKey, next);
          }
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
      focusValue.textContent = colLiveFormatFocusVal(initDist, caps.step);
    }
    const isManual = Boolean(saved?.manual);
    focusLock.checked = isManual;
    focusSliderRow.hidden = !(caps.hasRange && isManual);
    focusField.hidden = false;
    if (isManual) queueFocusApply(session, {manual: true, distance: caps.hasRange ? Number(focusRange.value) : null});
  }

  function applyFocus(isManual) {
    const session = getRun();
    if (!session?.focusCaps || (isManual && !session.focusCaps.hasRange && !focusLock.checked)) return;
    const prevPref = (typeof colLiveLoadFocusPref === "function" ? colLiveLoadFocusPref(session.focusKey) : null)
      || { manual: false, distance: null };
    const dist = session.focusCaps.hasRange ? Number(focusRange.value) : null;
    focusLock.checked = isManual;
    focusSliderRow.hidden = !(session.focusCaps.hasRange && isManual);
    if (session.focusCaps.hasRange) focusValue.textContent = colLiveFormatFocusVal(dist, session.focusCaps.step);
    const pref = {manual: isManual, distance: dist};
    queueFocusApply(session, pref, prevPref);
  }
  focusLock.addEventListener("change", () => applyFocus(focusLock.checked));
  focusRange.addEventListener("input", () => { if (getRun()?.focusCaps?.hasRange) applyFocus(true); });

  async function showDevices(session, devices, isCurrentSession) {
    if (!devices?.enumerateDevices) return;
    try {
      const cameras = (await devices.enumerateDevices()).filter(d => d.kind === "videoinput" && d.deviceId);
      if (!isCurrentSession(session) || session.draining) return;
      const chosen = session.track.getSettings?.().deviceId;
      clear(camera).append(el("option", {value: "", text: "Automatic camera"}));
      cameras.forEach((d, i) => camera.append(el("option", {value: d.deviceId, text: d.label || ("Camera " + (i + 1))})));
      camera.value = cameras.some(d => d.deviceId === chosen) ? chosen : "";
      picker.hidden = cameras.length < 2;
    } catch (_) { /* Browsers can grant video while withholding device enumeration. */ }
  }

  return {
    manual, manualOption, camera, picker, focusField, cardPosition, positionField, placement,
    back, zoomCtrl, settingsPanel,
    closeSettings, syncFocusControls, showDevices,
    attachCameraView(view) { cameraView = view; },
    hideAll() { picker.hidden = focusField.hidden = placement.hidden = positionField.hidden = manualOption.hidden = true; },
  };
}

if (typeof window !== "undefined") {
  window.DeckLabLiveControls = { colLiveFormatFocusVal, colScanLiveControls };
}
