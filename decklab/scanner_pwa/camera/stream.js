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
