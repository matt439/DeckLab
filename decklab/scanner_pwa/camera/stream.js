/* One physical camera per scanner session. The preview and each batch hold their own reference.
 * A short handoff hold covers the interval between stopping one reader and opening the next. */
"use strict";

const colLiveTorchTracks = new WeakSet();

function colLiveTrackTorchSupported(track) {
  if (!track || track.readyState !== "live" || typeof track.applyConstraints !== "function") return false;
  try {
    const caps = typeof track.getCapabilities === "function" ? track.getCapabilities() : null;
    return Boolean(caps && caps.torch === true);
  } catch (_) {
    return false;
  }
}

function colLiveTrackTorchState(track) {
  if (!track || track.readyState !== "live") return false;
  if (colLiveTorchTracks.has(track)) return true;
  try {
    return Boolean(typeof track.getSettings === "function" && track.getSettings()?.torch === true);
  } catch (_) {
    return false;
  }
}

async function colLiveSetTrackTorch(track, on) {
  if (!track || track.readyState !== "live" || typeof track.applyConstraints !== "function") return false;
  const enabled = Boolean(on);
  try {
    await track.applyConstraints({advanced: [{torch: enabled}]});
    if (enabled) colLiveTorchTracks.add(track);
    else colLiveTorchTracks.delete(track);
    return true;
  } catch (_) {
    return false;
  }
}

function colLiveRelease(stream) {
  for (const track of stream?.getTracks() || []) {
    if (colLiveTrackTorchState(track) && typeof track.applyConstraints === "function") {
      colLiveTorchTracks.delete(track);
      try {
        const off = track.applyConstraints({advanced: [{torch: false}]});
        off?.catch?.(() => {});
      } catch (_) { /* Stopping the track still turns the hardware light off. */ }
    } else colLiveTorchTracks.delete(track);
    track.stop();
  }
}

function createScannerCameraLease() {
  let active = null;

  function retain(entry) {
    entry.owners++;
    let released = false;
    return () => {
      if (released) return;
      released = true;
      if (--entry.owners) return;
      if (active === entry) active = null;
      colLiveRelease(entry.stream);
    };
  }

  function acquire(devices, constraints) {
    const deviceId = constraints.video?.deviceId?.exact;
    const track = active?.stream?.getVideoTracks().find(item => item.readyState === "live");
    const sameDevice = !deviceId || deviceId === (track?.getSettings?.().deviceId || active?.deviceId);
    let entry = active;
    if (!entry || !sameDevice || (entry.stream && !track)) {
      entry = {owners: 0, stream: null, deviceId};
      active = entry;
      entry.promise = (async () => {
        try {
          const stream = await devices.getUserMedia(constraints);
          entry.stream = stream;
          // Permission can be granted after the user has closed every owner.
          if (!entry.owners) colLiveRelease(stream);
          return stream;
        } catch (error) {
          if (active === entry) active = null;
          throw error;
        }
      })();
    }
    return {promise: entry.promise, release: retain(entry)};
  }

  return {acquire, hold: () => active ? retain(active) : () => {}};
}

const COL_LIVE_FOCUS_STORAGE_KEY = "decklab-scanner-camera-focus-v1";

function colLiveTrackFocusCapabilities(track) {
  if (!track || track.readyState !== "live" || typeof track.applyConstraints !== "function") return null;
  try {
    const caps = typeof track.getCapabilities === "function" ? track.getCapabilities() : null;
    if (!caps || typeof caps !== "object") return null;
    const modes = Array.isArray(caps.focusMode) ? caps.focusMode : [];
    const dist = caps.focusDistance;
    const hasRange = Boolean(dist && Number.isFinite(dist.min) && Number.isFinite(dist.max) && dist.max > dist.min);
    const supportsManual = modes.includes("manual") || hasRange;
    if (!supportsManual) return null;
    const step = hasRange
      ? (Number.isFinite(dist.step) && dist.step > 0 ? dist.step : Math.max(0.01, (dist.max - dist.min) / 100))
      : 0;
    const settings = typeof track.getSettings === "function" ? (track.getSettings() || {}) : {};
    return {
      supportsManual: true,
      supportsContinuous: modes.includes("continuous"),
      hasRange,
      min: hasRange ? dist.min : 0,
      max: hasRange ? dist.max : 0,
      step,
      currentMode: typeof settings.focusMode === "string" ? settings.focusMode : "",
      currentDistance: Number.isFinite(settings.focusDistance) ? settings.focusDistance : null,
    };
  } catch (_) {
    return null;
  }
}

async function colLiveApplyTrackFocus(track, {manual = false, distance = null} = {}) {
  const caps = colLiveTrackFocusCapabilities(track);
  if (!caps) return {ok: false, manual: Boolean(manual), distance: null};
  try {
    if (manual) {
      const constraint = {focusMode: "manual"};
      let appliedDist = null;
      if (caps.hasRange && Number.isFinite(distance)) {
        appliedDist = Math.min(caps.max, Math.max(caps.min, Number(distance)));
        constraint.focusDistance = appliedDist;
      }
      await track.applyConstraints({advanced: [constraint]});
      return {ok: true, manual: true, distance: appliedDist};
    }
    await track.applyConstraints({advanced: [{focusMode: "continuous"}]});
    return {ok: true, manual: false, distance: null};
  } catch (_) {
    return {ok: false, manual: Boolean(manual), distance: null};
  }
}

function colLiveFocusKey(track) {
  try {
    const id = typeof track?.getSettings === "function" ? track.getSettings()?.deviceId : "";
    return String(id || track?.label || "default");
  } catch (_) {
    return String(track?.label || "default");
  }
}

function colLiveLoadFocusPref(cameraKey) {
  if (!cameraKey || typeof localStorage === "undefined") return null;
  try {
    const raw = JSON.parse(localStorage.getItem(COL_LIVE_FOCUS_STORAGE_KEY) || "{}");
    const entry = raw && typeof raw === "object" && Object.hasOwn(raw, cameraKey) ? raw[cameraKey] : null;
    if (!entry || typeof entry !== "object") return null;
    return {
      manual: Boolean(entry.manual),
      distance: Number.isFinite(entry.distance) ? Number(entry.distance) : null,
    };
  } catch (_) {
    return null;
  }
}

function colLiveSaveFocusPref(cameraKey, pref) {
  if (!cameraKey || !pref || typeof localStorage === "undefined") return false;
  try {
    const raw = JSON.parse(localStorage.getItem(COL_LIVE_FOCUS_STORAGE_KEY) || "{}");
    const map = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
    map[cameraKey] = {
      manual: Boolean(pref.manual),
      distance: Number.isFinite(pref.distance) ? Number(pref.distance) : null,
    };
    localStorage.setItem(COL_LIVE_FOCUS_STORAGE_KEY, JSON.stringify(map));
    return true;
  } catch (_) {
    return false;
  }
}

const COL_LIVE_ZOOM_STORAGE_KEY = "decklab-scanner-camera-zoom-v1";
const COL_LIVE_ZOOM_MIN = 1;
const COL_LIVE_ZOOM_MAX = 3;
const COL_LIVE_ZOOM_STEP = 0.05;
const COL_LIVE_ZOOM_MIN_CARD_WIDTH = 360;

function colLiveZoomStorage() {
  if (typeof localStorage !== "undefined") return localStorage;
  if (typeof window !== "undefined" && window.localStorage) return window.localStorage;
  return null;
}

function colLiveMaxZoom(videoWidth, videoHeight, sideways = videoWidth > videoHeight) {
  const vw = Number(videoWidth), vh = Number(videoHeight);
  if (!Number.isFinite(vw) || !Number.isFinite(vh) || vw <= 0 || vh <= 0) return COL_LIVE_ZOOM_MIN;
  const ratio = sideways ? 88 / 63 : 63 / 88;
  const h = 0.88 * Math.min(vh, vw / ratio);
  const baseShort = sideways ? h : h * ratio;
  const rawMax = baseShort / COL_LIVE_ZOOM_MIN_CARD_WIDTH;
  const stepped = Math.floor(rawMax / COL_LIVE_ZOOM_STEP + 1e-9) * COL_LIVE_ZOOM_STEP;
  return Number(Math.min(COL_LIVE_ZOOM_MAX, Math.max(COL_LIVE_ZOOM_MIN, stepped)).toFixed(2));
}

function colLiveClampZoom(value, maxZoom = COL_LIVE_ZOOM_MAX) {
  const hi = Number.isFinite(maxZoom) && maxZoom > COL_LIVE_ZOOM_MIN
    ? Math.min(COL_LIVE_ZOOM_MAX, maxZoom)
    : COL_LIVE_ZOOM_MIN;
  const num = Number(value);
  if (!Number.isFinite(num)) return COL_LIVE_ZOOM_MIN;
  const clamped = Math.min(hi, Math.max(COL_LIVE_ZOOM_MIN, num));
  const snapped = Math.round(clamped / COL_LIVE_ZOOM_STEP) * COL_LIVE_ZOOM_STEP;
  return Number(Math.min(hi, Math.max(COL_LIVE_ZOOM_MIN, snapped)).toFixed(2));
}

function colLiveFormatZoom(zoom) {
  const val = Number.isFinite(Number(zoom)) ? Number(zoom) : COL_LIVE_ZOOM_MIN;
  const fixed2 = val.toFixed(2);
  return `${fixed2.endsWith("0") ? val.toFixed(1) : fixed2}×`;
}

function colLiveLoadZoomPref(cameraKey) {
  const storage = colLiveZoomStorage();
  if (!cameraKey || !storage) return null;
  try {
    const raw = JSON.parse(storage.getItem(COL_LIVE_ZOOM_STORAGE_KEY) || "{}");
    const val = raw && typeof raw === "object" && !Array.isArray(raw) && Object.hasOwn(raw, cameraKey)
      ? Number(raw[cameraKey])
      : NaN;
    return Number.isFinite(val) ? colLiveClampZoom(val, COL_LIVE_ZOOM_MAX) : null;
  } catch (_) {
    return null;
  }
}

function colLiveSaveZoomPref(cameraKey, zoom) {
  const storage = colLiveZoomStorage();
  if (!cameraKey || !storage) return false;
  try {
    const raw = JSON.parse(storage.getItem(COL_LIVE_ZOOM_STORAGE_KEY) || "{}");
    const map = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
    map[cameraKey] = colLiveClampZoom(zoom, COL_LIVE_ZOOM_MAX);
    storage.setItem(COL_LIVE_ZOOM_STORAGE_KEY, JSON.stringify(map));
    return true;
  } catch (_) {
    return false;
  }
}
