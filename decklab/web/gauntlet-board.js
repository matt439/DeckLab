/* The Testing page's "Popular decks" view (E3-S35): every deck the viewer may see, each its standing against its
format's standard sample of popular decks (GET /api/gauntlet/board: E3-S33's headline and E3-S34's out-of-date
states, worked out from saved games only), best first, each with Details (its deck page's Analysis tab, at the
popular-decks part) and its own Play of the standard sample. Not a rating, and kept apart from Rankings.

The Testing page's views (matchups-overview.js drawMatchups and drawHome): Popular decks (the default), Matchups and
Rankings, kept in the address (?view=) and on this device (HOME_VIEW_KEY). drawHome hands its section to gbDraw for
Popular decks, the list watcher's checks to gbRefresh, and a pause to gbCancel.

The board's read is single-flight with a deadline, and dropped when the page, the profile or the view has moved on.
It reads again when a run starts or ends (the watcher's running list), every GB_POLL_MS while a row plays, and on a
view or format change. Opening a row's Play confirmation reads that list's estimate on demand. A board read
that starts redraws only when nothing of its format is on screen yet, and a redraw puts the keyboard focus back on
the same row's Details or Play (or its Details when its Play has gone: it's playing now).

Under the rows, one muted line says when the popular decks list was built (E3-S43, gtBuiltLine).

Loaded after gauntlet.js (coverage, older results and run estimates) and sim-ui.js (figures and dates).
*/
"use strict";

const GB_VIEWS = ["popular", "matchups", "rankings"];
const GB_FORMAT_KEY = "testing.popularFormat";   // local storage: the board's format
const GB_FORMATS = [["commander", "Commander"], ["constructed", "60-card"]];
const GB_SOURCES = { commander: "EDHREC averages and precons", constructed: "Forge's own precons and duels" };
const GB_POLL_MS = 30000;        // how often the board is read again while a row plays
const GB_DEADLINE_MS = 30000;    // a cold board may take a while on the PC

/** The view the Testing page opens on: the address's ?view=, else the one chosen last on this device, else
 * Popular decks. */
function gbInitialView(params) {
  const asked = params && params.get("view");
  if (GB_VIEWS.includes(asked)) return asked;
  const kept = local.get(HOME_VIEW_KEY);
  return GB_VIEWS.includes(kept) ? kept : "popular";
}

/** Keep the chosen view in the address (without the one-shot play sheet's a, av, b and bv) and on this device. */
function gbWriteView(mode) {
  local.set(HOME_VIEW_KEY, mode);
  if (typeof history !== "undefined" && history.replaceState) history.replaceState(history.state, "", `#/matchups?view=${mode}`);
}

function gbFormatWords(format) { return (GB_FORMATS.find(([f]) => f === format) || GB_FORMATS[0])[1]; }

/** True while the view's board is still the one on screen for this route and profile. */
function gbHere(view) {
  return view.mode === "popular" && view.token === routeToken && view.profile === state.profile?.id &&
    !!view.gbHost && view.gbHost.isConnected;
}

/** Draw Popular decks into drawHome's section: the format control in head, then the board. */
function gbDraw(section, view, head, library) {
  view.token ??= routeToken; view.profile ??= state.profile?.id;
  if (view.gbEntries && view.gbRevision !== library.decks_revision) {
    gbCancel(view);
    view.gbEntries.clear();
  }
  view.gbRevision = library.decks_revision;
  view.gbSummaries = new Map((library.decks || []).map(deck => [deck.id, deck]));
  view.gbEntries ||= new Map();
  if (!GB_FORMATS.some(([f]) => f === view.gbFormat)) {
    const kept = local.get(GB_FORMAT_KEY);
    view.gbFormat = GB_FORMATS.some(([f]) => f === kept) ? kept : GB_FORMATS[0][0];
  }
  head.append(el("div", { class: "segmented gb-format", role: "group", "aria-label": "Format" },
    GB_FORMATS.map(([format, words]) => el("button", { type: "button", text: words,
      "aria-pressed": String(format === view.gbFormat), onclick: (e) => {
        if (view.token !== routeToken || view.profile !== state.profile?.id) return;
        view.gbFormat = format; local.set(GB_FORMAT_KEY, format);
        for (const b of e.currentTarget.parentNode.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === e.currentTarget));
        gbRefresh(view, null, { force: true });
      } }))));
  view.gbHost = el("div", { class: "gb" });
  section.append(view.gbHost);
  gbDrawEntry(view, view.gbEntries.get(view.gbFormat) || { answer: null, error: null });
  gbRefresh(view);
}

/** The runs waiting or playing, as one string: it changes when a run starts or ends, not as games are played. */
function gbRunning(fresh) {
  return JSON.stringify((fresh && fresh.running || []).map((r) => `${r.id || r.link || r.title || ""}|${r.status || ""}`));
}

/** Read the board again when it's needed: forced, never read, a run started or ended (fresh: the list watcher's
 * answer), or a row playing and GB_POLL_MS gone. One read at a time; a later need reads again after it. */
async function gbRefresh(view, fresh = null, { force = false } = {}) {
  if (fresh) {
    const running = gbRunning(fresh);
    if (view.gbRunningSeen !== undefined && view.gbRunningSeen !== running) force = true;
    view.gbRunningSeen = running;
  }
  if (!gbHere(view)) return;
  const format = view.gbFormat;
  const entry = view.gbEntries.get(format) || { answer: null, error: null, asked: 0 };
  view.gbEntries.set(format, entry);
  // Switch the visible rows and their actions together with the pressed format, even on a cache hit.
  if (view.gbHost.dataset.format !== format) gbDrawEntry(view, entry);
  if (view.gbRequest) {
    const other = view.gbRequest.format !== format;
    view.gbAgain ||= force || other;
    return;
  }
  const playing = (entry.answer?.rows || []).some((r) => r.playing);
  if (!(force || !entry.asked || (playing && Date.now() - entry.asked >= GB_POLL_MS))) return;
  const controller = new AbortController();
  let rejectRead;
  const cancelled = new Promise((resolve, reject) => { rejectRead = reject; });
  const request = { format, token: view.token, profile: view.profile, cancelled: false, timedOut: false,
    abort(timedOut = false) {
      if (request.cancelled) return;
      request.cancelled = true; request.timedOut = timedOut; controller.abort();
      rejectRead(new Error(timedOut ? "The PC took too long to answer." : "Read cancelled."));
    } };
  const deadline = setTimeout(() => request.abort(true), GB_DEADLINE_MS);
  view.gbRequest = request; entry.asked = Date.now(); entry.loading = true;
  try {
    const answer = await Promise.race([api(`/api/gauntlet/board?format=${encodeURIComponent(format)}`,
      { signal: controller.signal }), cancelled]);
    if (request.token !== routeToken || request.profile !== state.profile?.id || request.cancelled) return;
    if (!answer || answer.format !== format) throw new Error("The PC answered for a different format. Try again.");
    entry.answer = answer; entry.error = null;
  } catch (error) {
    if (request.cancelled && !request.timedOut) entry.asked = 0;
    if (request.token !== routeToken || request.profile !== state.profile?.id || (request.cancelled && !request.timedOut)) return;
    entry.error = request.timedOut ? new ApiError(503, "The PC took too long to answer.") : error;
  } finally {
    clearTimeout(deadline);
    entry.loading = false;
    if (view.gbRequest === request) {
      view.gbRequest = null;
      if (gbHere(view)) {
        if (view.gbAgain || view.gbFormat !== format) { view.gbAgain = false; gbRefresh(view, null, { force: true }); }
        else { gbDrawEntry(view, entry); gbSchedule(view, entry); }
      }
    }
  }
}

/** While a row plays, read again in GB_POLL_MS. */
function gbSchedule(view, entry) {
  clearTimeout(view.gbTimer);
  view.gbTimer = null;
  if (!(entry.answer?.rows || []).some((r) => r.playing)) return;
  view.gbTimer = setTimeout(() => { view.gbTimer = null; gbRefresh(view); }, GB_POLL_MS);
}

/** Stop reading: the view, the page or the profile changed, or the list watcher paused. */
function gbCancel(view) {
  clearTimeout(view.gbTimer);
  view.gbTimer = null;
  view.gbAgain = false;
  if (view.gbRequest) { const request = view.gbRequest; view.gbRequest = null; request.abort(); }
}

/** The board for the entry's format: loading, why it failed (with Try again), or the rows. */
function gbDrawEntry(view, entry) {
  const host = view.gbHost;
  if (!host) return;
  host.dataset.format = view.gbFormat;
  const a = entry.answer, words = gbFormatWords(view.gbFormat);
  const failed = entry.error ? loadFailed("Popular decks", entry.error,
    () => gbRefresh(view, null, { force: true })) : null;
  const focused = host.contains(document.activeElement) ? document.activeElement.dataset.focus : null;
  const draw = () => {
    clear(host);
    if (!a || a.format !== view.gbFormat) {
      host.append(failed || loadingBox(`Loading popular ${words} decks…`)); return;
    }
    add(host, [failed, gbBoard(view, a, words)]);
  };
  typeof keepPlace === "function" ? keepPlace(draw) : draw();
  if (focused) gbFocus(host, focused);
}

/** Put the focus back on the control a redraw replaced (data-focus "details:<id>" or "play:<id>"), else on the
 * same row's Details. */
function gbFocus(host, key) {
  const find = (k) => [...host.querySelectorAll("[data-focus]")].find((n) => n.dataset.focus === k);
  const control = find(key);
  const again = control && !control.disabled ? control : find(key.replace(/^play:/, "details:"));
  if (again) again.focus({ preventScroll: true });
}

/** The answer: the words over it, its notes and one row a deck; no Play all. */
function gbBoard(view, a, words) {
  if (a.state === "no_catalogue") {
    return emptyBox("Popular decks aren't set up on this PC yet.",
      a.build_command ? el("pre", { class: "gb-command", text: a.build_command }) : null);
  }
  const size = a.sample?.size || 0;
  const rows = a.rows || [], notes = a.notes || [];
  const scope = `Forge · ${words} · 1v1 · ${plural(size, "sampled opponent")}`;
  view.gbHelpOpen ||= new Set();
  return el("div", { class: "gb-board" },
    el("p", { class: "gb-scope", text: scope }),
    el("details", { class: "gb-help", open: view.gbHelpOpen.has(a.format), ontoggle: e => {
      const help = e.currentTarget;
      if (help.isConnected) help.open ? view.gbHelpOpen.add(a.format) : view.gbHelpOpen.delete(a.format);
    } }, el("summary", { "data-focus": `scope:${a.format}`,
      text: notes.length ? `How to read results · ${plural(notes.length, "note")}` : "How to read results" }),
      el("p", { class: "sub gb-intro", text: `Opponents come from ${GB_SOURCES[a.format] || GB_SOURCES.commander}. ` +
        "Forge balances games going first and second, then gives each eligible distinct matchup equal weight. " +
        "The estimated range is a 95% confidence interval for the average win rate against the sampled opponents." }),
      notes.map(text => el("p", { class: "gt-small gb-note", text }))),
    rows.length ? el("ul", { class: "gb-rows", "aria-label": `${words} decks against popular decks` },
      rows.map((row) => gbRow(view, row)))
      : emptyBox(`No ${words} decks to test yet.`),
    gtBuiltLine(a.catalogue, "gb-built"));
}

/** Deck art comes from this viewer's library. A missing summary or image keeps the same-sized deck icon. */
function gbDeckArt(summary) {
  const thumb = deckArtThumb(summary || {}, summary ? libColours(summary) : null, "deck-row-art gb-art");
  thumb.append(shellIcon("decks"));
  return thumb;
}

/** The visible reading order supplies the accessible text too, including a genuinely unavailable interval. */
function gbFigure(figure) {
  const interval = simRange(figure);
  return [el("p", { class: "gb-average" },
    el("strong", { class: "gb-value sim-num", text: `${simPoints(figure.rate)}%` }), " Average win rate"),
    el("p", { class: "gb-range" }, "Estimated range ",
      el("span", { class: interval ? "sim-num" : null, text: interval ? `${interval}%` : "unavailable" }))];
}

function gbMeasured(figure, opponents, games, partial) {
  const hasRate = figure?.rate != null;
  const shortSample = hasRate && partial;
  const ratedGames = figure?.rated_games == null ? "games" : gamesWords(figure.rated_games);
  const exclusions = hasRate && figure.rated_matchups < figure.played_matchups
    ? `Win rate uses ${ratedGames} from ${figure.rated_matchups} of ${figure.played_matchups} played matchups.` : null;
  const coverage = metaWords(shortSample ? null : opponents, games);
  return [shortSample ? status("warn", `Partly tested · ${opponents}`) : null,
    hasRate ? gbFigure(figure) : [status("warn", "No usable win rate"),
      el("p", { class: "gb-state", text: gtRateUnavailable({ overall: figure }) })],
    exclusions ? el("p", { class: "gb-meta", text: exclusions }) : null,
    coverage ? el("p", { class: "gb-meta", text: coverage }) : null];
}

function gbHistory(row) {
  const before = row.state === "stale_list" ? row.before : null;
  const old = row.older, method = !before && GT_OLDER_WITH[old?.reason];
  const result = el("div", { class: "gb-score gb-score-historical" },
    status("warn", row.state === "stale_list" || old?.earlier ? "Earlier list" : "Earlier test"));
  if (before) {
    const coverage = before.played != null && before.of != null ? gtOpponentCoverage({ ...before, overall: before }) : null;
    return add(result, gbMeasured(before, coverage, before.games == null ? null : gtGamesCoverage(before.games, before.entry_games),
      coverage && before.played < before.of));
  }
  if (!method) return add(result, [el("p", { class: "gb-meta", text: gtOlderReason(old) || "Earlier results are unavailable." })]);
  const o = old.overall, unit = o?.matchups ? "catalogue entries" : "opponents";
  const coverage = old.opponents == null ? null : old.of ? `${old.opponents} of ${old.of} ${unit}`
    : plural(old.opponents, o?.matchups ? "catalogue entry" : "opponent", unit);
  const distinct = o?.matchups ? `${plural(o.played_matchups, "distinct matchup")} played` : null;
  result.append(el("p", { class: "gb-meta", text: method }));
  return add(result, gbMeasured(o, metaWords(coverage, distinct), o?.games == null ? null : gtGamesCoverage(o.games, o.entry_games),
    old.opponents != null && old.opponents < old.of));
}

/** Full charts and individual opponents are on the linked deck page. */
function gbScore(row) {
  if (row.state === "stale_list" || row.state === "stale_older") return gbHistory(row);
  if (row.state === "unreadable") return el("p", { class: "gb-state", text: row.problem || "Forge can't read this list." });
  const o = row.overall;
  if (o?.rate == null && !row.games && !row.played) return el("p", { class: "gb-state", text: "Untested" });
  return el("div", { class: "gb-score" },
    gbMeasured(o, gtOpponentCoverage(row), gtGamesCoverage(row.games, o?.entry_games), row.state === "partial"));
}

function gbRow(view, row) {
  const d = row.deck || {};
  const stamp = row.state === "stale_list" ? row.before?.updated : row.state === "stale_older" ? row.older?.updated : row.updated;
  const date = gtWhen(stamp);
  const play = gbPlayButton(view, row);
  const testFirst = row.state === "untested" && play;
  const details = el("a", { class: testFirst ? "btn btn-quiet" : "btn",
    href: `${deckHref(d.id, "target")}&tab=analysis&part=gauntlet`, text: "Details",
    "aria-label": `Details: ${d.title}`, "data-focus": `details:${d.id}` });
  const controls = el("div", { class: "gb-controls" },
    el("div", { class: "gb-actions actions" }, gbPlaying(row), testFirst ? [play, details] : [details, play]));
  syncRunControls(controls);
  return el("li", { class: "gb-row", "data-deck": d.id, "data-state": row.state },
    el("div", { class: "gb-name" }, gbDeckArt(view.gbSummaries?.get(d.id)),
      el("div", {}, el("h3", { class: "gb-title", text: d.title }),
        el("div", { class: "gb-list gb-meta" }, listName(d.version || "target"),
          date ? el("span", { "aria-hidden": "true", text: "·" }) : null,
          date ? el("time", { datetime: stamp, title: simDay(new Date(stamp), true), text: `Tested ${date}` }) : null,
          row.trial || d.trial ? ptrNotOwnedChip() : null))),
    el("div", { class: "gb-result" }, gbScore(row),
      (row.notes || []).map(text => el("p", { class: "gt-small gb-note", text }))),
    controls);
}

/** A row's run waiting or playing, in words naming nobody. */
function gbPlaying(row) {
  const p = row.playing;
  if (!p) return null;
  if (!p.standard) return el("span", { class: "gb-playing", text: "Playing another sample" });
  return el("span", { class: "gb-playing" }, p.status === "queued" ? "Waiting to play"
    : simNumbers(`Playing: ${thousands(p.done || 0)} of ${thousands(p.total || 0)} games`));
}

/** Play the standard sample, only when the viewer may start runs and nothing of this list waits or plays. */
function gbPlayButton(view, row) {
  if (row.playing || row.state === "unreadable" || !row.deck?.card_sha) return null;
  const text = row.state === "untested" ? "Test deck" : "Review run estimate";
  return el("button", { type: "button", class: row.state === "untested" ? "btn" : "btn btn-quiet", text,
    "data-run": "", "aria-label": `${text}: ${row.deck.title}`,
    "data-focus": `play:${row.deck.id}`, onclick: () => gbPlay(view, row) });
}

/** Plan just this row, using the deck's standard sample and the time estimates from its Testing tab. */
function gbPlay(view, row) {
  if (!gbHere(view) || !runGate().may) return;
  const format = view.gbFormat, deck = row.deck, controller = new AbortController();
  let budget;
  const sheet = colOpenSheet(`Play ${shortTitle(deck.title)} against popular decks?`, { onClose(choice) {
    controller.abort();
    if (choice === "play" && budget && gbHere(view) && format === view.gbFormat && runGate().may)
      gbStart(view, deck, budget);
  } });
  const here = () => !sheet.closed && sheet.dialog.isConnected && gbHere(view) && view.gbFormat === format;
  const cancel = el("button", { type: "button", class: "btn", text: "Cancel", onclick: () => sheet.close() });
  sheet.foot.append(cancel);
  async function estimate() {
    if (!here()) return;
    clear(sheet.body).append(loadingBox("Checking remaining games and time…"));
    try {
      const answer = await api(gtUrl({ id: deck.id, version: "target" }), { signal: controller.signal });
      if (!here()) return;
      clear(sheet.body);
      if (answer.deck?.card_sha !== deck.card_sha || gtPlaying(answer)) {
        sheet.body.append(el("p", { text: gtPlaying(answer) ? "A run for this list is already waiting or playing."
          : "This list changed. Close this sheet to review its updated row." }));
        gbRefresh(view, null, { force: true });
        return;
      }
      const plan = answer.budgets?.[answer.default_budget];
      if (!answer.is_standard || !Number.isSafeInteger(plan?.new_games) || plan.new_games < 0) {
        sheet.body.append(el("p", { text: "An estimate for the standard sample is unavailable." }),
          el("a", { href: `${deckHref(deck.id, "target")}&tab=analysis&part=gauntlet`, text: "View deck testing details" }));
        return;
      }
      add(sheet.body, gtRunTime(answer, answer.default_budget));
      if (plan.new_games > 0) {
        budget = answer.default_budget;
        sheet.foot.insertBefore(el("button", { type: "button", class: "btn btn-primary", text: "Play",
          onclick: () => sheet.close("play") }), cancel);
      } else cancel.textContent = "Close";
    } catch (e) {
      if (here()) clear(sheet.body).append(loadFailed("The run estimate", e, estimate));
    }
  }
  estimate();
}

async function gbStart(view, deck, budget) {
  try {
    await apiWrite("/api/gauntlet/run", { id: deck.id, version: "target", expected_card_sha: deck.card_sha, budget });
    if (typeof syncRunsPill === "function") syncRunsPill(true);
  } catch (e) {
    if (gbHere(view)) toast(e.message || String(e));
  }
  if (gbHere(view)) gbRefresh(view, null, { force: true });
}
