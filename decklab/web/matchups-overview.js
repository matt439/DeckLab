/* Historical Forge duels, run progress and cross-device refresh for deck Analysis and saved results. */
"use strict";

// ------------------------------------------------------ updates across devices

const embeddedMatchupWatchers = new Set();

/** Called by routing before leaving a page (including switching profiles). */
function stopMatchupRefresh() {
  if (matchupRefresh) matchupRefresh.stop();
  for (const watcher of embeddedMatchupWatchers) watcher.stop();
}

/** Only a lost connection is shown (MU-13: no "Last checked" line or Refresh button, as the pages ask again by
 * themselves): a banner that says so, and says when it's back. Frequent successful checks aren't announced. */
function matchupRefreshStatus() {
  const problem = el("p", { class: "mu-refresh-error", role: "status" });
  let failed = false;
  return {
    node: el("div", { class: "mu-refresh" }, problem),
    busy() {},
    fresh() {
      problem.textContent = failed ? "Connected again. Results are up to date." : "";
      failed = false;
    },
    lost(error) {
      failed = true;
      problem.textContent = `Matchup updates aren't available. Trying again automatically. ${error.message}`;
    },
  };
}

/** One request at a time, while visible. Idle pages still discover other devices' runs. Focus,
 * reconnecting and Safari's page restoration check immediately; leaving cancels reads and listeners.
 * Hold around writes so a read begun before Start/Stop cannot replace that write's newer answer. */
function watchMatchupUpdates({ token, host, url, active, interval = POLL_MS * LIST_POLL, view, onFresh, onLost, onPause = null, embedded = false }) {
  if (!embedded) matchupRefresh?.stop();
  let timer = null, request = null, failures = 0, stopped = false, held = 0, hidden = false, wakeAfterAbort = false;
  const present = () => !stopped && token === routeToken && host().isConnected;
  const visible = () => !hidden && document.visibilityState !== "hidden";
  const cancelTimer = () => { clearTimeout(timer); timer = null; };
  const cancelRequest = () => { if (request) request.abort(); };
  function schedule() {
    cancelTimer();
    if (!present()) { stop(); return; }
    if (!visible() || held || request) return;
    const base = active() ? interval : IDLE_MATCHUP_POLL_MS;
    timer = setTimeout(refresh, Math.min(30000, base * Math.min(MAX_BACKOFF, failures + 1)));
  }
  async function refresh() {
    cancelTimer();
    if (!present()) { stop(); return; }
    if (!visible() || held) return;
    if (request) { wakeAfterAbort ||= request.signal.aborted; return; }
    const controller = new AbortController();
    request = controller;
    view.busy(true);
    let timedOut = false;
    const deadline = setTimeout(() => { timedOut = true; controller.abort(); }, 12000);
    try {
      const answer = await api(url, { signal: controller.signal, poll: !active() });     // idle: not use
      if (!present() || controller.signal.aborted || held) return;
      await onFresh(answer, { signal: controller.signal });
      if (!present() || controller.signal.aborted || held) return;
      failures = 0;
      view.fresh();
    } catch (error) {
      if (!present() || (controller.signal.aborted && !timedOut) || held) return;
      failures += 1;
      const failure = timedOut ? new Error("The PC took too long to answer. Check the home-network connection.") : error;
      view.lost(failure);
      if (onLost) onLost(failure);
    } finally {
      clearTimeout(deadline);
      if (request === controller) request = null;
      view.busy(false);
      if (wakeAfterAbort) { wakeAfterAbort = false; refresh(); }
      else schedule();
    }
  }
  function wake() { if (visible()) refresh(); }
  function visibility() {
    if (!visible()) { cancelTimer(); cancelRequest(); if (onPause) onPause(); }
    else wake();
  }
  function hide() { hidden = true; cancelTimer(); cancelRequest(); if (onPause) onPause(); }
  function restore() { hidden = false; wake(); }
  function stop() {
    stopped = true;
    if (onPause) onPause();
    cancelTimer();
    cancelRequest();
    document.removeEventListener("visibilitychange", visibility);
    window.removeEventListener("focus", wake);
    window.removeEventListener("online", wake);
    window.removeEventListener("pagehide", hide);
    window.removeEventListener("pageshow", restore);
    if (matchupRefresh === control) matchupRefresh = null;
    embeddedMatchupWatchers.delete(control);
  }
  const control = {
    stop, refresh,
    hold() { held += 1; cancelTimer(); cancelRequest(); },
    release() { held = Math.max(0, held - 1); schedule(); },
  };
  document.addEventListener("visibilitychange", visibility);
  window.addEventListener("focus", wake);
  window.addEventListener("online", wake);
  window.addEventListener("pagehide", hide);
  window.addEventListener("pageshow", restore);
  if (embedded) embeddedMatchupWatchers.add(control);
  else matchupRefresh = control;
  // A deck section is constructed just before it is attached to the page.
  timer = setTimeout(schedule, 0);
  return control;
}

/** Refreshing a list must keep keyboard focus and any expanded statistics in place. */
function replaceMatchupContent(host, draw, fallbackFocus = null) {
  const label = (node) => node.getAttribute("data-refresh-key") || `${node.tagName}|${node.getAttribute("href") || ""}|${node.textContent}`;
  const focused = document.activeElement;
  const inside = focused && host.contains(focused);
  const key = inside ? label(focused) : null;
  const href = inside ? focused.getAttribute("href") : null;
  const disclosureKey = detail => { const summary = detail.querySelector("summary"); return summary && label(summary); };
  const opened = new Set([...host.querySelectorAll("details[open]")].map(disclosureKey));
  draw();
  for (const detail of host.querySelectorAll("details")) {
    if (opened.has(disclosureKey(detail))) detail.open = true;
  }
  if (inside) {
    const next = [...host.querySelectorAll("a, button, select, summary, [tabindex]")]
      .find((node) => !node.disabled && !node.hidden && label(node) === key)
      || (href && [...host.querySelectorAll("a")].find(node => node.getAttribute("href") === href));
    const target = next || fallbackFocus || host.querySelector("h2, h3") || host;
    if (!next) target.setAttribute("tabindex", "-1");
    target.focus({ preventScroll: true });
    return !!next;
  }
  return false;
}


// ---------------------------------------------------------------- pairs

/** The pair a result is of, whatever its lists, versions or order: its two decks (a pairing's halves in
 * either order are one deck). */
function pairKey(idA, idB) { return [sameDeckId(idA), sameDeckId(idB)].sort().join("|"); }

/** How well a result stands for its pair (the matrix's decks are their planned lists): both planned lists
 * first, then today's lists with today's engine, then today's lists. */
function resultRank(item) {
  const current = item.sides.every((s) => s.current !== false);
  const planned = item.sides.every((s) => (s.version || "target") === "target");
  return (planned ? 4 : 0) + (current ? 2 : 0) + (current && !earlierEngine(item) ? 1 : 0);
}

/** Whether any result was played with today's engine: until one is, "Earlier engine" is the normal case, so
 * rows carry no tag for it and one line above the list says so instead (allEarlierLine). */
function anyTodaysEngine(results) { return (results || []).some((item) => !earlierEngine(item)); }

const ENGINE_NOTE_KEY = "matchups.engineNoteSeen";

/** Whether this viewer has dismissed the note about results played with an earlier engine (on this device). */
function engineNoteDismissed() { return local.get(ENGINE_NOTE_KEY) === "1"; }

/** The note above a list of results that were all played with an earlier engine, said once: it has "Got it",
 * after which it isn't shown again on this device (the matrix, the deck pages and the pair pages). null when
 * any result is today's engine's, or once dismissed. */
function allEarlierLine(results) {
  if (!(results || []).length || anyTodaysEngine(results) || engineNoteDismissed()) return null;
  const node = el("div", { class: "note mu-all-earlier", role: "note" },
    el("p", { text: "Every result here was played with an earlier version of Forge." }),
    el("button", { type: "button", class: "btn btn-quiet btn-inline", text: "Got it", onclick: () => {
      local.set(ENGINE_NOTE_KEY, "1");
      node.remove();
    } }));
  return node;
}

/** Results that mean nothing (a commander never cast) go last, then best first: [{value, muted}]. */
function byBestFirst(x, y) {
  return (x.muted - y.muted) || ((y.value ?? -1) - (x.value ?? -1));
}

/** A result from one deck's side: {item, me, them, rate, href}. rate is that deck's win rate (the other side's
 * is 1 - the first's, which differs only by the rare draws and timeouts); href opens the pair from its side
 * when the page can (today's lists and engine), else the result by its key. */
function fromSide(item, deckId) {
  const [a, b] = item.sides;
  const flip = sameDeckId(a.id) !== sameDeckId(deckId) && sameDeckId(b.id) === sameDeckId(deckId);
  const me = flip ? b : a, them = flip ? a : b;
  const w = item.winrate || {};
  const rate = !flip ? w : { value: w.value == null ? null : 1 - w.value, low: w.high == null ? null : 1 - w.high,
    high: w.low == null ? null : 1 - w.low };
  const href = flip && itemHref(item) === matchupHref(a, b) ? matchupHref(b, a) : itemHref(item);
  return { item, me, them, rate, href };
}

/** A win rate's edge in a word or two, from that deck's side: "Big favourite", "Underdog", "About even". */
function edgeWords(value) {
  if (value == null) return null;
  if (value >= 0.8) return "Big favourite";
  if (value >= 0.6) return "Favourite";
  if (value > 0.55) return "Slight edge";
  if (value >= 0.45) return "About even";
  if (value > 0.4) return "Slight underdog";
  if (value > 0.2) return "Underdog";
  return "Big underdog";
}


// ------------------------------------------------------------------- rows

/** A row's names: "Boros Burn vs Dimir Control", or "vs Dimir Control" on the first deck's own page
 * (against); with no b, a's title alone (a multi-game test’s row, jobRow). */
function rowNames(a, b, against) {
  return against
    ? el("span", { class: "mu-names" }, el("span", { class: "mu-vs-word", text: "vs " }), sideTitle(b))
    : el("span", { class: "mu-names" }, el("span", { class: "mu-first", text: sideTitle(a) }),
      b ? [el("span", { class: "mu-vs-word", text: " vs " }), sideTitle(b)] : null);
}

/** A saved result as a row: both decks (or "vs the opponent" from a deck's side: against), its compact range
 * bar and inline win-rate figure (sim-ui.js), and one line: the edge in words, games, who (a person only) and how
 * long ago (a freshness badge, plain words while it's fresh). Tags only for what's worth noticing: results that
 * mean nothing, a list that has changed since (the badge's "retest: changed since"), and "Earlier engine"
 * (neutral) when engineTag is set (the caller's: today's engine has results elsewhere and the pair has no newer
 * one). deckId: the deck whose side the row is from (default: the result's first). */
function resultRow(item, { against = false, deckId = null, engineTag = false } = {}) {
  const side = fromSide(item, deckId || item.sides[0].id);
  const muted = !!item.not_meaningful;
  const tags = [];
  if (muted) tags.push(status("crit", "Not meaningful"));
  // From a deck's side, a list changed since is the usual case: the row is faded with a dashed edge, as the
  // matrix's cells are, and one key line above the list says what that means (olderKey); its title and the
  // words a screen reader reads say which list. Elsewhere the freshness badge says "retest: changed since".
  const olderWords = [side.me.current === false ? "this list has changed since" : null,
    side.them.current === false ? "the opponent's list has changed since" : null].filter(Boolean).join("; ");
  if (engineTag && earlierEngine(item)) tags.push(status("plain", "Earlier engine"));
  const value = side.rate.value;
  const olderRow = against && !!olderWords;
  const what = `${sideTitle(side.me)}'s win rate`;
  return el("li", {}, el("a", { class: `mu-row${olderRow ? " is-older" : ""}`, href: side.href,
    title: olderRow ? capitalise(olderWords) : null },
    olderRow ? el("span", { class: "sr-only", text: `${capitalise(olderWords)}. ` }) : null,
    rowNames(side.me, side.them, against),
    against && side.me.version === "owned" ? el("span", { class: "sub", text: "Tested archived Alternative list" }) : null,
    el("span", { class: "mu-barline" },
      rangeBar(side.rate, { compact: true, muted, decorative: true }),
      el("span", { class: "mu-pct" }, winRateFigure(side.rate, { what, barred: true, rangeLabel: "95% range" }))),
    el("span", { class: "mu-meta" },
      el("span", { text: metaWords(muted ? null : edgeWords(value), gamesWords(item.games), personName(item.by)) }),
      freshnessBadge(item.updated, { size: "row", compact: true, changed: !against && !!olderWords }), tags)));
}

/** The one key line above a deck's results when any row is faded (resultRow's against rows); null otherwise.
 * items: [{item, deckId}]. */
function olderKey(items) {
  const any = items.some(({ item, deckId }) => {
    const side = fromSide(item, deckId || item.sides[0].id);
    return side.me.current === false || side.them.current === false;
  });
  return any ? el("p", { class: "legend mu-older-key" }, el("span", { class: "mu-key-swatch is-older", "aria-hidden": "true" }),
    "Faded: one of the lists has changed since those games") : null;
}

/** A matchup waiting or being played, as a row with its progress (marked at its planned checks). A field
 * run or a variant test (wave 3's coordinators: no sides) is a row with its title, linking to its own page. */
function runningRow(run, { against = false } = {}) {
  if (!run.sides) return jobRow(run);
  const [a, b] = run.sides;
  const waiting = run.status === "queued";
  const bar = checkBar("Games played", "span");
  const p = runProgress(run);
  bar.set(p.done, p.total, p.checks);
  const wins = run.wins || [0, 0];
  const how = MODE_UNTIL[run.mode] ? MODE_UNTIL[run.mode].split(":")[0] : null;
  // One line of words (with who started it), so a wrapped line never starts with a separator.
  const words = waiting
    ? metaWords(run.ahead > 0 ? `${plural(run.ahead, "run")} ahead of it` : "Starting...", runAheadWork(run), personName(run.by))
    : metaWords(run.waiting || `${thousands(p.done)} of ${p.approx ? "~" : ""}${thousands(p.total)} games`,
      run.waiting ? null : `${wins[0]}-${wins[1]} so far`, how, personName(run.by) && `started by ${run.by}`);
  // After the waiting sentence: why it's slower than its estimate (E3-S26).
  const fallback = runFallback(run);
  return el("li", {}, el("a", { class: "mu-row", href: itemHref(run) },
    rowNames(a, b, against),
    bar.node,
    el("span", { class: "mu-meta" }, status("info", waiting ? "Waiting" : "Playing"),
      el("span", { text: words }), fallback ? el("span", { class: "mu-fallback", text: fallback }) : null)));
}

/** One deck benchmark, paired test, pod or simulator cross-check in progress. */
function jobRow(run) {
  const waiting = run.status === "queued";
  const bar = progressBar("Games played", "span");
  bar.set(run.total ? run.done / run.total : 0);
  const words = metaWords(waiting ? (run.ahead > 0 ? `${plural(run.ahead, "run")} ahead of it` : "Starting...")
    : `${thousands(run.done || 0)} of ${thousands(run.total || 0)} games`, runAheadWork(run),
    personName(run.by) && `started by ${run.by}`);
  const link = !run.hidden && run.link;
  return el("li", {}, el(link ? "a" : "div", { class: "mu-row", href: link || null },
    rowNames({ title: run.title || "A run of many matchups" }, null, false),
    bar.node,
    el("span", { class: "mu-meta" }, status("info", waiting ? "Waiting" : "Playing"), el("span", { text: words })),
    run.hidden ? el("div", { class: "actions" }, listedRunStop(run)) : null));
}

/** Anonymous admin rows have no deck page to open. Their opaque job key can still stop the run. */
function listedRunStop(run) {
  if (!run.key || !["queued", "running"].includes(run.status) || !mayStopRuns(run)) return null;
  const button = el("button", { type: "button", class: "btn btn-danger runs-pill-stop", text: "Stop",
    "aria-label": `Stop: ${run.title || "this run"}`, onclick: () => stopListedRun(run, button) });
  return button;
}


/** Forge isn't ready on the PC (not installed, no Java): say so. When it is, but the card log isn't (a
 * Java without the JDK's tools, or a Forge version the card log hasn't been checked with), a short note
 * says per-card stats are off and why. null when both are ready (or an older server doesn't say). */
function forgeBox(forge) {
  if (!forge) return null;
  if (forge.ready === false) {
    if (forge.installed === false) return markedBox("info", "h2", "Simulations are optional", [
      el("p", {text: "Forge isn't installed. Collection and deck analysis remain available. Saved simulation results still show."}),
      el("p", {text: "To enable simulations, the server's operator can follow SELF-HOSTING.md step 8."})]);
    return markedBox("warn", "h2", "Forge isn't ready on the PC",
      el("p", { text: (forge.problem || "Forge can't be started.") + " Saved results still show, but no new games can be played until it's fixed." }));
  }
  const log = forge.card_log;
  if (!log || log.ready !== false) return null;
  return el("p", { class: "mu-cardlog-off" }, status("warn", "Per-card stats are off"), " ",
    (log.problem || "The card log can't be used on this PC.") + " Games still play as usual, without per-card numbers.");
}


// ------------------------------------------------------------ deck page

/** From GET /api/matchups: a function (deck id) -> "1 result", "2 results" (saved results with that
 * list in them, either side) or "". For a Beginner Box half's links to its pairings. */
function resultCounts(answer) {
  const counts = new Map();
  for (const item of answer.results || []) {
    for (const id of new Set(item.sides.map((side) => sameDeckId(side.id)))) counts.set(id, (counts.get(id) || 0) + 1);
  }
  return (id) => {
    const n = counts.get(sameDeckId(id)) || 0;
    return n ? plural(n, "result") : "";
  };
}

/** Group saved Forge duels by opponent. Keep earlier lists and engine versions reachable by key. */
function deckResultParts(m, version) {
  const results = m.results || [];
  const byOpponent = new Map();
  for (const item of results) {
    const key = sameDeckId(item.sides[1].id);
    const entry = byOpponent.get(key) || { latest: null, all: [] };
    entry.all.push(item);
    const rank = entry.latest ? resultRank(item) - resultRank(entry.latest) : 1;
    // The best kind of result; of equally good ones, the newest.
    if (rank > 0 || (rank === 0 && String(item.updated || "") > String(entry.latest.updated || ""))) entry.latest = item;
    byOpponent.set(key, entry);
  }
  const entries = [...byOpponent.values()].map((e) => ({ ...e, value: (e.latest.winrate || {}).value,
    muted: !!e.latest.not_meaningful })).sort(byBestFirst);
  const earlier = entries.flatMap((e) => e.all.filter((item) => item !== e.latest));
  const engines = anyTodaysEngine(results);
  return [
    entries.length ? [
      el("p", { class: "sub", text: `This ${version}'s win rate against each deck, best first.` }),
      allEarlierLine(results),
      olderKey(entries.map((e) => ({ item: e.latest, deckId: null }))),
      el("ul", { class: "mu-list" }, entries.map((e) =>
        resultRow(e.latest, { against: true, engineTag: engines && !e.all.some((item) => !earlierEngine(item)) }))),
      earlier.length ? el("details", { class: "more mu-earlier-results" },
        el("summary", { text: `Earlier results (${earlier.length})` }),
        el("ul", { class: "mu-list" }, earlier.map((item) => resultRow(item, { against: true, engineTag: engines })))) : null]
      : emptyBox(`No matchups played with this ${version} yet.`)];
}

/** The deck page's one line about this list's games played with an earlier engine, when none were played with
 * today's (so the AI checks and the per-card numbers below have nothing to count yet); null otherwise. Said
 * once here, in place of a sentence in each part. */
function earlierEngineLine(m) {
  const ai = m.ai || {};
  const other = Number(ai.other_engine_games) || Number((m.cards || {}).other_engine_games) || 0;
  if (!other || Number(ai.games) > 0) return null;
  return el("p", { class: "sub mu-earlier-engine", text: `This list's ${gamesWords(other)} were all played with an ` +
    "earlier version of Forge's engine, so the checks below wait for games with today's." });
}

/** What this list's games with an earlier engine showed that today's haven't checked yet: {commander: true}
 * when its commander was never cast in them (the server's ai.other_engine_commander_unplayable, forge.list_ai);
 * null when there's nothing to say, or today's games have been counted. */
function earlierFlags(m) {
  const ai = m.ai || {};
  if (Number(ai.games) >= NEVER_CAST_GAMES || ai.commander_unplayable) return null;
  if (ai.other_engine_commander_unplayable) return { commander: true };
  return null;
}
