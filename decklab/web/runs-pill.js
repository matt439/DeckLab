/* Visible Forge work and starter-private recovery, shared by the shell and deck Analysis. */
"use strict";

const RUNS_PILL_BUSY_MS = 4000;         // how often it asks while a run plays
const RUNS_PILL_IDLE_MS = 45000;        // ... and while none does (to find runs started elsewhere)
const RUNS_PILL_FIRST_MS = 1500;        // a page's first ask waits this long, so the page's own reads go first
const RUNS_LAB_QUERY = "(min-width: 1000px)";   // the details are a popover here, a sheet below it
const runsPill = { timer: 0, request: null, running: [], listening: false, at: 0, profile: null,
  button: null, details: null, stopping: false, unfinished: [], recoveryAvailable: true, recoveryAt: null,
  recoveryRequest: null, recoveryAction: null, recoveryMessage: null };

/** Bring the activity up to date and keep it asking (shell.js, on every route; force: ask now, as after a Start).
 * Details left open on another page close. */
function syncRunsPill(force = false) {
  if (!state.profile) { stopRunsPill(); return; }
  if (!runsPill.listening) {
    document.addEventListener("visibilitychange", runsPillVisibility);
    runsPill.listening = true;
  }
  if (runsPill.profile !== state.profile.id) {          // another person: what they may see starts afresh
    if (typeof resetRunRecovery === "function") resetRunRecovery();
    clearTimeout(runsPill.timer);
    runsPill.timer = 0;
    if (runsPill.request && runsPill.request.abort) runsPill.request.abort();
    runsPill.request = null;
    runsPill.profile = state.profile.id;
    runsPill.running = [];
    runsPill.at = 0;
    closeRunDetails(false);
  }
  if (runsPill.details && runsPill.details.hash !== location.hash) closeRunDetails(false);
  drawRunsPill();
  if (force) askRunsPill();
  else if (!runsPill.request && Date.now() - runsPill.at > RUNS_PILL_BUSY_MS) {
    // Soon, not at once: the page's own reads go first.
    clearTimeout(runsPill.timer);
    runsPill.timer = setTimeout(askRunsPill, RUNS_PILL_FIRST_MS);
    if (runsPill.timer && runsPill.timer.unref) runsPill.timer.unref();
  } else if (!runsPill.timer && !runsPill.request) scheduleRunsPill();
}

/** Stop asking and hide the activity (the Who screen). */
function stopRunsPill() {
  if (typeof resetRunRecovery === "function") resetRunRecovery();
  if (typeof stopChangeSignals === "function") stopChangeSignals(true);
  clearTimeout(runsPill.timer);
  runsPill.timer = 0;
  if (runsPill.request && runsPill.request.abort) runsPill.request.abort();
  runsPill.request = null;
  runsPill.running = [];
  if (runsPill.listening) {
    document.removeEventListener("visibilitychange", runsPillVisibility);
    runsPill.listening = false;
  }
  drawRunsPill();
}

function runsPillVisibility() {
  if (document.visibilityState === "hidden") {
    if (typeof resetRunRecovery === "function") resetRunRecovery(false);
    if (typeof stopChangeSignals === "function") stopChangeSignals();
    clearTimeout(runsPill.timer);
    runsPill.timer = 0;
    if (runsPill.request && runsPill.request.abort) runsPill.request.abort();
  } else if (state.profile) {
    if (typeof pollRunRecovery === "function") pollRunRecovery(true);
    if (typeof pollChangeSignals === "function") pollChangeSignals(true);
    askRunsPill();
  }
}

function scheduleRunsPill() {
  clearTimeout(runsPill.timer);
  runsPill.timer = 0;
  if (!state.profile || document.visibilityState === "hidden") return;
  runsPill.timer = setTimeout(askRunsPill, runsPill.running.length ? RUNS_PILL_BUSY_MS : RUNS_PILL_IDLE_MS);
  if (runsPill.timer && runsPill.timer.unref) runsPill.timer.unref();     // (under Node, in the tests: never holds it open)
}

async function askRunsPill() {
  clearTimeout(runsPill.timer);
  runsPill.timer = 0;
  if (!state.profile || document.visibilityState === "hidden") return;
  if (typeof pollChangeSignals === "function") pollChangeSignals();
  if (typeof pollRunRecovery === "function") pollRunRecovery();
  const profile = state.profile.id;
  if (runsPill.request && runsPill.request.abort) runsPill.request.abort();
  const controller = typeof AbortController === "function" ? new AbortController() : {};
  runsPill.request = controller;
  try {
    const answer = await api("/api/matchups?running=1", { signal: controller.signal, poll: true });
    if (runsPill.request !== controller || state.profile?.id !== profile) return;
    runsPill.request = null;
    noteRuns(answer.running);
  } catch (e) {
    if (runsPill.request !== controller || state.profile?.id !== profile) return;
    runsPill.request = null;                   // the PC isn't answering: it keeps what it showed, and asks again
    scheduleRunsPill();
  }
}

/** The runs waiting or playing (an /api/matchups answer's "running", from its own ask or a Matchups page's): draw
 * the activity and ask again in a while. */
function noteRuns(running) {
  if (typeof pollChangeSignals === "function") pollChangeSignals();
  if (typeof pollRunRecovery === "function") pollRunRecovery();
  runsPill.running = Array.isArray(running) ? running : [];
  runsPill.at = Date.now();
  drawRunsPill();
  if (!runsPill.request) scheduleRunsPill();
}

/** A run's name: "Boros Burn vs Dimir Control", or the title supplied for a multi-game test. */
function runsPillName(run) {
  return run.sides ? `${sideShort(run.sides[0])} vs ${sideShort(run.sides[1])}` : run.title || "a run of many matchups";
}

function hasRunActivity() {
  return Boolean(state.profile && (runsPill.running.length || runsPill.unfinished.length
    || runsPill.recoveryAvailable === false || runsPill.recoveryMessage));
}

/** Analysis and the phone's More sheet can both open the controls when a narrow top bar hides its icon. */
function runActivityButton() {
  const button = el("button", {type: "button", "data-run-activity": "", class: "btn btn-secondary",
    "aria-haspopup": "dialog", "aria-controls": "run-details", "aria-expanded": "false", text: "Active and unfinished runs",
    onclick: () => openRunDetails(button)});
  button.hidden = !hasRunActivity();
  return button;
}

/** Show the activity icon while any run plays or waits (nothing otherwise), and bring open details up to date. */
function drawRunsPill() {
  const host = document.getElementById("shell-status");
  if (!host) return;
  const runs = state.profile ? runsPill.running : [];
  const available = hasRunActivity();
  const more = document.getElementById("tabbar")?.querySelector(".tab-more");
  if (more) {
    more.classList.toggle("has-run", available);
    more.setAttribute("aria-label", runs.length ? "More destinations, simulations active"
      : available ? "More destinations, unfinished-run recovery" : "More destinations");
  }
  for (const button of document.querySelectorAll("[data-run-activity]")) button.hidden = !available;
  if (!available) {
    closeRunDetails(false);
    host.replaceChildren();
    host.hidden = true;
    runsPill.button = null;
    return;
  }
  host.hidden = false;
  const playing = runs.some((r) => r.status === "running");
  let button = runsPill.button;
  if (!button || button.parentNode !== host) {
    button = el("button", { type: "button", class: "run-activity", "aria-expanded": "false", "aria-controls": "run-details",
      onclick: () => (runsPill.details ? closeRunDetails(true) : openRunDetails()) },
    el("span", { class: "activity-ring", "aria-hidden": "true" }),
    el("span", { class: "run-activity-label", "aria-hidden": "true" }));
    runsPill.button = button;
    host.replaceChildren(button);
  }
  const label = button.querySelector(".run-activity-label");
  if (label) label.textContent = runs.length ? plural(runs.length, "run") : "Runs";
  const name = runs.some(run => run.kind === "crosscheck")
    ? (playing ? "Simulations are running: show progress" : "A simulation is waiting: show progress")
    : playing ? "Forge is playing: show progress" : runs.length ? "A Forge run is waiting: show progress"
      : "Unfinished-run recovery: show details";
  button.setAttribute("aria-label", name);
  button.setAttribute("title", name);
  button.setAttribute("class", `run-activity${playing ? "" : " is-waiting"}`);
  fillRunDetails();
}

/** The details' parts: each run playing, the runs waiting and the starter’s recovery offers. */
function runDetailsParts(runs) {
  const playing = runs.filter((r) => r.status === "running");
  const waiting = runs.filter((r) => r.status !== "running");
  const named = runs.length > 1;
  return [
    playing.map((run) => runEntry(run, named)),
    waiting.length ? el("section", { class: "run-waiting", "aria-label": "Waiting to play" },
      el("h3", { class: "run-waiting-head", text: playing.length ? "Waiting" : "Waiting to play" }),
      el("ul", { class: "run-waiting-list" }, waiting.map((run) => el("li", {},
        !run.hidden && run.link ? el("a", {class: "run-waiting-name", href: run.link, text: runsPillName(run),
          "data-focus": `${run.key}:open`}) : el("span", {class: "run-waiting-name", text: runsPillName(run)}),
        el("span", { class: "run-waiting-ahead", text: metaWords(
          run.ahead > 0 ? `${plural(run.ahead, "run")} ahead` : "next", runAheadWork(run)) }),
        runStop(run, named))))) : null,
    typeof runRecoveryParts === "function" ? runRecoveryParts() : null];
}

/** One run playing: "Forge playing: A vs B" (its status line), its progress ring and "game 37 of 200", about how
 * long is left (once a tenth of it has played, as the pair page says it), a link to its page and Stop. */
function runEntry(run, named) {
  const p = run.sides ? runProgress(run) : { done: run.done || 0, total: run.total || 0, approx: false };
  const share = p.total ? p.done / p.total : 0;
  const left = run.eta_s != null && p.total && p.done >= p.total / 10 ? runLeftWords(run.eta_s) : null;
  const total = `${p.approx ? "~" : ""}${thousands(p.total || 0)}`;
  return el("div", { class: "run-entry" },
    progressRing(share, `Games played: ${thousands(p.done)} of ${total}`),
    el("div", { class: "run-entry-words" },
      el("p", { class: "run-summary", role: "status" }, el("b", { text: run.kind === "crosscheck" ? "Playing: " : "Forge playing: " }), runsPillName(run)),
      el("p", { class: "run-count" }, "game ", el("span", { class: "sim-num", text: thousands(p.done) }), " of ",
        el("span", { class: "sim-num", text: total }), left ? ` · about ${left} left` : null)),
    el("div", { class: "run-entry-actions" },
      !run.hidden && run.link ? el("a", { class: "btn btn-quiet btn-inline", href: run.link, text: "Open it",
        "data-focus": `${run.key}:open`, onclick: () => closeRunDetails(false) }) : null,
      runStop(run, named)));
}

/** A run's Stop, for a viewer the server lets stop it (mayStopRuns: its may_stop), or null. Named "Stop the Forge
 * run" (with the run's name when the details list more than one). While its question is open the details don't
 * redraw, so the answer still finds its button. */
function runStop(run, named) {
  if (!run.key || !["queued", "running"].includes(run.status) || !mayStopRuns(run)) return null;
  const label = run.kind === "crosscheck" ? "Stop the simulator check" : "Stop the Forge run";
  const button = el("button", { type: "button", class: "btn run-stop", "data-focus": `${run.key}:stop`,
    "aria-label": named ? `${label}: ${runsPillName(run)}` : label,
    onclick: async () => {
      runsPill.stopping = true;
      try { await stopListedRun(run, button); } finally { runsPill.stopping = false; fillRunDetails(); }
    } },
  el("span", { class: "run-stop-glyph", "aria-hidden": "true" }), "Stop");
  return button;
}

async function stopListedRun(run, button) {
  const profile = state.profile?.id, token = routeToken, key = run.key;
  const handle = !run.hidden && run.stop_handle ? { stop_handle: run.stop_handle } : {};
  const here = () => state.profile?.id === profile && routeToken === token && button.isConnected &&
    ["queued", "running"].includes(run.status) && mayStopRuns(run);
  if (!profile || !here()) return;
  const answer = await ask("Stop this run?", [run.title || "A run of many matchups", "Every game that finished is kept."],
    [{ value: "stop", text: "Stop it", kind: "danger" }, { value: "keep", text: "Keep playing", kind: "primary" }]);
  if (answer !== "stop" || !here()) return;
  busy(button, "Stopping...");
  try {
    if (!run.hidden && run.kind === "crosscheck") {
      await apiWrite("/api/crosscheck/stop", { test: key.slice("crosscheck:".length), ...handle });
    } else await apiWrite("/api/matchup/stop", { key, ...handle });
    if (!here()) return;
    if (typeof syncRunsPill === "function") syncRunsPill(true);
    matchupRefresh?.refresh();
  } catch (error) {
    if (here()) {
      toast(`It couldn't be stopped: ${error.message}`);
      if (error.status === 409) syncRunsPill(true);
    }
  } finally {
    if (here()) unbusy(button);
  }
}

/** About how long is left, from forge's estimate in seconds: "under a minute", "6 min", "1 h 20 min". */
function runLeftWords(seconds) {
  const m = Math.round(seconds / 60);
  if (m < 1) return "under a minute";
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
}

/** A progress ring (role="progressbar"): its track in --ring-track and the share played as an accent arc. */
function progressRing(share, label) {
  const n = Math.round(Math.max(0, Math.min(1, share || 0)) * 100);
  return el("span", { class: "run-ring", role: "progressbar", "aria-label": label, "aria-valuemin": 0,
    "aria-valuemax": 100, "aria-valuenow": n },
  svgEl("svg", { viewBox: "0 0 24 24", "aria-hidden": "true", focusable: "false" },
    svgEl("circle", { class: "run-ring-track", cx: 12, cy: 12, r: 9.5 }),
    svgEl("circle", { class: "run-ring-arc", cx: 12, cy: 12, r: 9.5, pathLength: 100, "stroke-dasharray": `${n} 100` })));
}

/** Open the details: a popover under the icon from 1,000 px, which closes on Escape, a click elsewhere or a new
 * page (not on a click in Stop's question over it, nor on the Escape that closes that question); below that a
 * sheet. */
function openRunDetails(button = runsPill.button) {
  if (!button || runsPill.details) return;
  const lab = button === runsPill.button && typeof window.matchMedia === "function" && window.matchMedia(RUNS_LAB_QUERY).matches;
  button.setAttribute("aria-expanded", "true");
  if (lab) {
    const body = el("div", { class: "run-details-body" });
    const node = el("section", { class: "run-details run-popover", id: "run-details", "aria-label": "Simulation runs" }, body);
    button.parentNode.append(node);
    const keys = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented || runsPill.stopping) return;
      if (e.target && e.target.closest && e.target.closest("dialog")) return;
      e.preventDefault();
      closeRunDetails(true);
    };
    const outside = (e) => {
      const target = e.target;
      if (node.contains(target) || button.contains(target)) return;
      if (target && target.closest && target.closest("dialog")) return;
      closeRunDetails(false);
    };
    document.addEventListener("keydown", keys);
    document.addEventListener("pointerdown", outside, true);
    runsPill.details = { body, button, hash: location.hash, close() {
      node.remove();
      document.removeEventListener("keydown", keys);
      document.removeEventListener("pointerdown", outside, true);
    } };
  } else {
    const sheet = openSheet("Simulation runs", { onClose: () => {
      if (runsPill.details && runsPill.details.sheet === sheet) { runsPill.details = null; detailsClosed(button, false); }
    } });
    sheet.dialog.setAttribute("id", "run-details");
    sheet.dialog.setAttribute("class", `${sheet.dialog.getAttribute("class")} run-details run-sheet`);
    runsPill.details = { body: sheet.body, sheet, button, hash: location.hash, close() { sheet.close(); } };
  }
  fillRunDetails();
}

/** Put the runs into open details (not while a Stop's question is open); they close once nothing runs. A link or
 * button that had the focus gets it back in the new parts (each has a data-focus), or the first one does when
 * it's gone, so a keyboard user isn't thrown out on every ask. */
function fillRunDetails() {
  const details = runsPill.details;
  if (!details || runsPill.stopping || runsPill.recoveryAction?.details === details) return;
  const runs = state.profile ? runsPill.running : [];
  if (!hasRunActivity()) {
    closeRunDetails(false); return;
  }
  const focused = document.activeElement;
  const held = focused && focused !== details.body && details.body.contains(focused)
    ? focused.getAttribute("data-focus") || "" : null;
  details.body.replaceChildren();
  add(details.body, runDetailsParts(runs));
  if (held == null) return;
  const parts = [...details.body.querySelectorAll("[data-focus]")];
  const again = parts.find((n) => n.getAttribute("data-focus") === held) || parts[0];
  if (again) again.focus({ preventScroll: true });
}

/** Close the details (refocus: give the icon the focus back, as after Escape). */
function closeRunDetails(refocus) {
  const details = runsPill.details;
  if (!details) return;
  runsPill.details = null;
  details.close();
  detailsClosed(details.button, refocus);
}

function detailsClosed(button, refocus) {
  if (!button) return;
  button.setAttribute("aria-expanded", "false");
  if (refocus && button.isConnected) button.focus({ preventScroll: true });
}
