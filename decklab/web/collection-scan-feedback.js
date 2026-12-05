/* The capture cue means the physical card can move. The result arrives separately after recognition. */
"use strict";

function colScanFeedback(audit) {
  const captured = el("p", {class: "col-scan-captured", role: "status", hidden: true});
  const outcome = el("p", {class: "col-scan-outcome", role: "status", hidden: true});
  const sound = el("input", {type: "checkbox", checked: true});
  sound.checked = true;
  const Audio = window.AudioContext || window.webkitAudioContext;
  let audio = null;
  const indicators = el("div", {class: "col-scan-indicators"}, captured, outcome);
  const element = el("div", {class: "col-scan-feedback"}, indicators,
    Audio ? el("label", {class: "check"}, sound, " Sound cues") : null);

  // Mobile browsers require a user gesture before audio can play. Unlock on the
  // camera/file control itself, before any permissions prompt or image decoding.
  function unlock() {
    if (!sound.checked || !Audio) return;
    try {
      audio ||= new Audio();
      if (audio.state !== "running") audio.resume().catch(() => {});
    } catch (_) { /* Reading and visual feedback still work. */ }
  }
  function cue(frequency, duration) {
    if (!sound.checked || audio?.state !== "running") return;
    try {
      const tone = audio.createOscillator(), level = audio.createGain(), now = audio.currentTime;
      tone.frequency.value = frequency;
      level.gain.setValueAtTime(0.08, now);
      level.gain.exponentialRampToValueAtTime(0.001, now + duration);
      tone.connect(level); level.connect(audio.destination);
      tone.onended = () => { tone.disconnect(); level.disconnect(); };
      tone.start(now); tone.stop(now + duration);
    } catch (_) { /* Audio output can vanish when devices disconnect. */ }
  }
  sound.addEventListener("change", unlock);
  return {element, indicators, unlock,
    capture(label) {
      captured.hidden = false;
      captured.textContent = label + " captured. You can move the card.";
      cue(560, 0.06);
    },
    result(status, label) {
      outcome.hidden = false;
      outcome.dataset.state = status;
      const action = status === "confirmed" ? "✓ Printing confirmed" : status === "added" ? audit ? "✓ Counted" : "✓ Staged to add"
        : status === "review" ? "? Check this card" : "! Scan failed";
      outcome.textContent = action + " · " + label;
      cue(status === "added" || status === "confirmed" ? 880 : 320, 0.16);
    },
    close() { audio?.close().catch(() => {}); audio = null; },
  };
}
