/* The deck's repeatable Forge 1v1 benchmark against its format's standard outside opponents.
 * Older saved samples can still be read at their original addresses. A live run keeps its
 * progress and Stop control until it finishes. No page read starts games. */
"use strict";

const GT_POLL_MS = 1500;          // how often a gauntlet run's progress is asked for while it waits or plays
const GT_BUDGETS = [50, 100, 200];
const GT_STYLES = { aggro: "Aggro", midrange: "Midrange", control: "Control", combo: "Combo", ramp: "Ramp" };
const GT_TIERS = { core: "Core", upgraded: "Upgraded", precon: "Precons", easy: "Easy", medium: "Medium",
  hard: "Hard", "very hard": "Very hard" };
const GT_SAMPLE_RE = /^sample:[0-9a-f]{12}$/;
const GT_FORMATS = { commander: "Commander", constructed: "60-card" };
const GT_GROUPS = [["colour", "Colour"], ["identity_size", "Colours"], ["style", "Style"], ["tier", "Tier"]];

/** The deck page's Forge gauntlet (id "sec-gauntlet"), or null for a Beginner Box half. */
function gauntletSection(data) {
  const s = data.summary;
  if (s.id.startsWith(BOX_PREFIX)) return null;
  const kindWord = s.kind === "commander" || /(?:^|\/)commander\//.test(s.id || "") ? "Commander" : "60-card";
  const subtitle = el("p", { class: "sub", text: data.version === "owned"
    ? `${listName("owned")} · Popular ${kindWord} decks (1v1)` : `Popular ${kindWord} decks (1v1)` });
  const pollNotice = el("p", { class: "sub", role: "status", hidden: true });
  const content = el("div", { class: "gt-content" }, loadingBox("Loading how this list does against popular decks…"));
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  const named = params.get("gsample");
  const ctx = { section: null, subtitle, content, pollNotice, token: routeToken, profile: state.profile?.id, id: s.id,
    version: data.version, answer: null, sample: named && GT_SAMPLE_RE.test(named) ? named : null, lost: false,
    budget: null, by: "colour", timer: 0, busy: false, asked: 0, history: null, archive: null };
  const history = gtHistoryDisclosure(ctx);
  const section = el("section", { class: "deck-section gt-section", id: "sec-gauntlet", "aria-labelledby": "h-gauntlet" },
    el("h2", { id: "h-gauntlet", text: "Forge gauntlet" }), subtitle, pollNotice, content, history);
  ctx.section = section;
  gtRefresh(ctx);
  return section;
}

/** One aligned disclosure for earlier lists (standard sample) and archived outside test runs. Both read lazily on open. */
function gtHistoryDisclosure(ctx) {
  const historySlot = el("div", { class: "gt-history-slot" });
  const archiveSlot = el("div", { class: "gt-archive-slot" });
  const details = el("details", { class: "more gt-history-disclosure" },
    el("summary", { text: "History & earlier lists", "data-refresh-key": "gt-history-summary" }),
    el("div", { class: "gt-history-sections" }, historySlot, archiveSlot));
  ctx.historyDisclosure = details;
  ctx.historySlot = historySlot;
  ctx.archiveSlot = archiveSlot;
  details.addEventListener("toggle", () => {
    if (!details.open || !gtHere(ctx)) return;
    if (ctx.answer?.catalogue && ctx.answer?.is_standard && !ctx.history) gtHistoryLoad(ctx);
    if (!ctx.archive) gtArchiveLoad(ctx);
  });
  return details;
}

async function gtArchiveLoad(ctx) {
  const profile = ctx.profile;
  if (!gtHere(ctx) || ctx.archive?.loading) return;
  const pending = { loading: true };
  ctx.archive = pending;
  clear(ctx.archiveSlot).append(loadingBox("Loading saved tests…", { small: true }));
  const params = new URLSearchParams({ id: ctx.id, version: ctx.version, archive: "samples" });
  if (profile) params.set("profile", profile);
  try {
    const answer = await api(`/api/gauntlet/history?${params}`);
    if (!gtHere(ctx) || ctx.archive !== pending) return;
    ctx.archive = { answer };
    add(clear(ctx.archiveSlot), [
      el("h3", { class: "gt-history-subhead", text: "Saved outside tests" }),
      answer.samples?.length ? answer.samples.map(sample => gtArchivedSample(ctx, sample))
        : el("p", { class: "sub", text: "No outside test runs are recorded for this deck." })]);
  } catch (error) {
    if (!gtHere(ctx) || ctx.archive !== pending) return;
    ctx.archive = null;
    clear(ctx.archiveSlot).append(loadFailed("Saved outside tests", error, () => gtArchiveLoad(ctx)));
  }
}

/** Keep receipt reads off the benchmark's poll. Only the opened sample reads its exact saved pairs. */
function gtArchiveDetails(ctx, label, query, draw) {
  const profile = state.profile?.id;
  const body = el("div");
  const details = el("details", { class: "more" }, el("summary", { text: label }), body);
  let requested = false;
  async function read() {
    if (!gtHere(ctx) || !details.open || requested || state.profile?.id !== profile) return;
    requested = true;
    clear(body).append(loadingBox("Loading saved tests…", { small: true }));
    const params = new URLSearchParams({ id: ctx.id, version: ctx.version, ...query });
    if (profile) params.set("profile", profile);
    try {
      const answer = await api(`/api/gauntlet/history?${params}`);
      if (gtHere(ctx) && state.profile?.id === profile) add(clear(body), [draw(answer)]);
    } catch (error) {
      if (gtHere(ctx) && state.profile?.id === profile) {
        clear(body).append(loadFailed("Saved outside tests", error, () => { requested = false; read(); }));
      }
    }
  }
  details.addEventListener("toggle", read);
  return details;
}

function gtArchivedSample(ctx, sample) {
  const list = sample.versions.map(v => v === "target" ? (sample.current ? "Current saved list" : "Earlier saved list")
    : listName(v)).join(" / ");
  const kind = sample.sample === "unlabelled" ? "Runs with no recorded sample" :
    sample.standard == null ? "Outside sample" : sample.standard ? "Standard sample" : "Custom sample";
  const label = metaWords(kind, list, `List ID ${sample.list_sha.slice(0, 8)}`, momentWords(sample.when),
    `${gamesWords(sample.games_added)} added`, plural(sample.matchups, "matchup"));
  return gtArchiveDetails(ctx, label, { archive: sample.sample, list_sha: sample.list_sha }, answer =>
    [el("p", { class: "sub", text: metaWords(sample.sample === "unlabelled" ? "Sample ID unrecorded" : sample.sample,
      `List ID ${sample.list_sha}`, plural(sample.runs, "recorded run")) }),
    Object.keys(answer.cards || {}).length ? el("details", { class: "more" }, el("summary", { text: "View tested list" }),
      ...Object.entries(answer.cards).map(([zone, lines]) =>
        el("div", {}, el("strong", { text: zone }), el("ul", {}, lines.map(([n, name]) => el("li", { text: `${n} ${name}` })))))) : null,
    el("p", { class: "sub", text: "Each result includes all saved games for that pair of lists and engine." }),
    el("ul", {}, (answer.opponents || []).map(o => el("li", {}, el("strong", { text: o.title }), " · ",
      metaWords(o.engine ? `Forge ${o.engine}` : "Forge version unrecorded", gamesWords(o.games),
        o.card_sha ? `Opponent list ${o.card_sha.slice(0, 8)}` : null), " · ",
      o.rate ? winRateFigure(o.rate, { what: `Win rate against ${o.title}` }) :
        o.not_meaningful ? "Flagged as unplayable by Forge" : "No balanced win rate"))),
    answer.unavailable ? el("p", { class: "sub", text:
      `Saved results unavailable for ${plural(answer.unavailable, "recorded matchup")}.` }) : null]);
}

function gtHere(ctx) { return ctx.token === routeToken && ctx.profile === state.profile?.id; }
function gtPlaying(a) { return !!a && (a.status === "queued" || a.status === "running"); }

/** Read the standard benchmark or an archived sample named by its original bookmark. */
function gtUrl(ctx) {
  const q = new URLSearchParams({ id: ctx.id, version: ctx.version });
  if (ctx.sample) q.set("sample", ctx.sample);
  if (ctx.profile) q.set("profile", ctx.profile);
  return `/api/gauntlet?${q}`;
}

/** timer: the poll while a run plays, which counts as use but never leaves the page for the wake gate. */
async function gtRefresh(ctx, { timer = false } = {}) {
  clearTimeout(ctx.timer);
  if (!gtHere(ctx) || ctx.busy) return;
  const asked = ++ctx.asked;
  try {
    const answer = await api(gtUrl(ctx), timer ? { wakeHop: false } : {});
    if (!gtHere(ctx) || ctx.busy || asked !== ctx.asked) return;
    gtDraw(ctx, answer);
  } catch (e) {
    if (!gtHere(ctx) || ctx.busy || asked !== ctx.asked) return;
    if (ctx.sample && e && e.status === 404) {
      // The address names a sample that isn't saved (drawn but never played): the standard sample instead.
      Object.assign(ctx, { sample: null, lost: true });
      gtRefresh(ctx);
      return;
    }
    if (timer && gtPlaying(ctx.answer) && (e?.status === 0 || e?.status === 429 || e?.status >= 500)) {
      if (ctx.pollNotice.hidden) {
        ctx.pollNotice.hidden = false;
        ctx.pollNotice.textContent = "Showing the last update while Deck Lab retries the connection.";
      }
      gtSchedule(ctx);
      return;
    }
    ctx.answer = null;
    ctx.pollNotice.hidden = true;
    ctx.pollNotice.textContent = "";
    gtReplace(ctx, () => clear(ctx.content).append(loadFailed("How this list does against popular decks", e,
      () => gtRefresh(ctx))));
    return;
  }
  gtSchedule(ctx);
}

function gtKeepPlace(change) { return typeof keepPlace === "function" ? keepPlace(change) : change(); }

function gtReplace(ctx, draw) {
  gtKeepPlace(() => replaceMatchupContent(ctx.content, draw, ctx.section.querySelector("h2")));
}

function gtSchedule(ctx) {
  clearTimeout(ctx.timer);
  if (!gtHere(ctx) || !gtPlaying(ctx.answer)) return;
  ctx.timer = setTimeout(() => {
    if (gtHere(ctx) && ctx.section.isConnected) gtRefresh(ctx, { timer: true });
  }, GT_POLL_MS);
}

/** The sample in the address: &gsample=<id> for a saved one that isn't the standard sample, nothing otherwise (a
 * sample drawn from the choices isn't saved until it's played, so its id wouldn't come back). */
function gtAddress(ctx, a) {
  if (!gtHere(ctx) || !a.catalogue || typeof parseHash !== "function") return;
  const { path, params } = parseHash();
  if (path !== "deck" || params.get("id") !== ctx.id) return;
  if (ctx.sample) params.set("gsample", ctx.sample); else params.delete("gsample");
  const hash = `#/deck?${params.toString()}`;
  if (hash !== location.hash) history.replaceState(history.state, "", hash);
}

function gtSavedSampleId(a) {
  const sample = a.sample;
  return a.catalogue && sample?.saved && !a.is_standard && GT_SAMPLE_RE.test(sample.id) ? sample.id : null;
}

function gtDraw(ctx, a) {
  const listChanged = ctx.answer?.deck?.card_sha !== a.deck?.card_sha || ctx.answer?.sample?.id !== a.sample?.id;
  if (listChanged) ctx.history = null;
  ctx.answer = a;
  if (a.format && GT_FORMATS[a.format] && ctx.subtitle) {
    const fmt = GT_FORMATS[a.format];
    ctx.subtitle.textContent = ctx.version === "owned"
      ? `${listName("owned")} · Popular ${fmt} decks (1v1)` : `Popular ${fmt} decks (1v1)`;
  }
  if (a.catalogue) ctx.sample = gtSavedSampleId(a);
  ctx.pollNotice.hidden = true;
  ctx.pollNotice.textContent = "";
  gtAnnounce(ctx, a);
  gtAddress(ctx, a);
  gtReplace(ctx, () => gtDrawResults(ctx, a));
  gtSyncHistorySlot(ctx, a);
}

function gtDrawResults(ctx, a) {
  clear(ctx.content);
  if (!a.catalogue) {
    ctx.content.append(el("div", { class: "empty gt-empty" },
      el("p", { text: `There are no popular ${a.format === "commander" ? "Commander" : "60-card"} decks on the PC yet.` }),
      a.build_command
        ? el("p", { class: "sub", text: "Build them once on the PC (it takes a few minutes):" })
        : el("p", { class: "sub", text: "An admin builds them once on the PC." }),
      a.build_command ? el("pre", { class: "gt-command" }, el("code", { text: a.build_command })) : null));
    return;
  }
  if (!ctx.budget) ctx.budget = a.default_budget || "fixed:100";
  const played = (a.games || 0) > 0;
  const stale = !played && (a.before || a.older);
  const canStart = a.is_standard === true;
  add(ctx.content, [
    gtStandardLine(ctx, a),
    // Keep the result and run controls above the optional opponent breakdown.
    played || gtPlaying(a)
      ? el("div", { class: "gt-layout" },
        played ? el("div", { class: "gt-main" }, gtHeadline(a), gtClock(a), gtBeforeLine(a),
          gtOlderLine(a, { note: true })) : null,
        canStart || gtPlaying(a) || a.notice || a.error ? el("div", { class: "gt-side" },
          stale ? [gtBeforeLine(a), gtOlderLine(a)] : null, gtPlayBox(ctx, a)) : null)
      // E3-S34: the list changed, or its results are from an older Forge: the old figure muted, then Play as usual.
      : stale ? el("div", { class: "gt-empty gt-stale" }, gtBeforeLine(a), gtOlderLine(a),
        el("p", { class: "sub", text: `Play ${plural((a.sample || {}).decks || 0, "popular deck")} to test this list ` +
          "with today's Forge." }),
        gtPlayBox(ctx, a))
      : el("div", { class: "empty gt-empty" },
        el("p", { text: "No games against popular decks yet." }),
        gtPlayBox(ctx, a)),
    played ? el("details", { class: "more gt-breakdown" },
      el("summary", { text: "Results by group and opponent" }), gtGroups(ctx, a), gtRows(a))
      : gtWaitingOpponents(a.opponents || []),
    el("details", { class: "more" }, el("summary", { text: "About these opponents" }),
      a.is_standard && a.standard ? el("p", { class: "gt-small", text: `Standard sample · ${plural(a.standard.size, `${GT_FORMATS[a.format] || "Forge"} opponent`)}.` }) : null,
      el("p", { class: "gt-small", text: "Forge's AI plays best-of-one games."
        + (a.deck?.card_sha ? ` List ID ${a.deck.card_sha.slice(0, 8)}.` : "") }),
      a.is_standard ? el("p", { class: "gt-small", text: "Decks of this format use the same opponents so their results compare."
        + (a.standard?.tiers?.length ? ` Opponent tiers are ${a.standard.tiers.map(tier => GT_TIERS[tier] || tier).join(", ")}.` : "") }) : null,
      gtCredit(a), gtBuiltLine(a.catalogue), gtScreening(a.catalogue?.screening))]);
}

/** Whether this is an earlier sample (with Back to the standard sample) or a lost bookmark notice. */
function gtStandardLine(ctx, a) {
  const std = a.standard;
  if (!std) return null;
  if (a.is_standard) {
    return ctx.lost ? el("p", { class: "gt-small gt-standard",
      text: `That sample isn't saved on the PC. Standard sample · ${plural(std.size, `${GT_FORMATS[a.format] || "Forge"} opponent`)}.` }) : null;
  }
  if (gtPlaying(a)) {
    return el("p", { class: "gt-small gt-standard",
      text: "This run uses an earlier opponent sample." });
  }
  return el("p", { class: "gt-small gt-standard" }, "Results for an earlier opponent sample. ",
    el("button", { type: "button", class: "btn btn-quiet btn-inline", text: "Back to the standard sample",
      onclick: () => { Object.assign(ctx, { sample: null, lost: false }); gtRefresh(ctx); } }));
}

/** "Ahead of 3 · even with 6 · behind 3 · not settled against 2" (a count of 0 left out), or null. */
function gtTallyWords(t) {
  const n = t || {};
  const parts = [n.ahead ? `ahead of ${n.ahead}` : null, n.even ? `even with ${n.even}` : null,
    n.behind ? `behind ${n.behind}` : null, n.unsettled ? `not settled against ${n.unsettled}` : null].filter(Boolean);
  return parts.length ? capitalise(parts.join(" · ")) : null;
}

/** "20 popular Commander decks". */
function gtDecksWords(a) { return plural(a.of || 0, `popular ${GT_FORMATS[a.format] || "Forge"} deck`); }

function gtGamesCoverage(games, entryGames) {
  const distinct = `${thousands(games)} distinct game${games === 1 ? "" : "s"}`;
  return entryGames > games ? `${distinct} · ${gamesWords(entryGames)} across catalogue entries`
    : gamesWords(games);
}

function gtOpponentCoverage(a) {
  const o = a.overall;
  const entries = o?.matchups ? "catalogue entries" : "opponents";
  const matchups = o?.matchups ? ` · ${o.played_matchups} of ${o.matchups} distinct matchups` : "";
  return `${a.played} of ${a.of} ${entries}${matchups}`;
}

function gtCoverage(a) {
  return `${gtOpponentCoverage(a)} · ${gtGamesCoverage(a.games, a.overall?.entry_games)}`;
}

/** Why saved games could not produce a strength figure. */
function gtRateUnavailable(a) {
  switch (a.overall?.rate_unavailable) {
    case "not_meaningful": return "Deck Lab flagged a commander as unplayable in every played matchup.";
    case "both_seats": return "A win rate needs games on the play and on the draw against the same opponent.";
    default: return "These games could not produce a win rate.";
  }
}

function gtRateGames(a) { return a.overall?.rated_games ?? a.games; }

function gtRateEvidence(a) {
  const o = a.overall;
  return o?.rated_matchups == null ? null
    : `Win rate uses games from ${o.rated_matchups} of ${o.played_matchups} played matchups.`;
}

/** The headline over the sample's opponents (the view's or the summary's overall, played, of, games, tally and
 * updated): the equal-weight win rate as a hero figure in ink with its range bar and age, how many it's ahead of,
 * even with and behind, and how many are tested so far. Null before any opponent has games. */
function gtHeadline(a, { cls = "gt-headline" } = {}) {
  if (!a.played) return null;
  const o = a.overall;
  if (o?.rate == null) {
    return el("div", { class: cls },
      el("p", { class: "gt-headline-what", text: gtCoverage(a) }),
      el("p", { class: "gt-small", text: gtRateUnavailable(a) }));
  }
  const rate = gtRate(o.rate, o.low, o.high);
  const tally = gtTallyWords(a.tally);
  const decks = gtDecksWords(o.matchups ? { ...a, of: o.matchups } : a);
  const evidence = gtRateEvidence(a);
  return el("div", { class: cls },
    el("div", { class: "gt-figure" },
      winRateFigure(rate, { size: "hero", what: `Win rate against these ${decks}`, games: gtRateGames(a) || null,
        barred: true }),
      freshnessBadge(a.updated)),
    rangeBar(rate, { axis: true, decorative: true }),
    tally ? el("p", { class: "gt-tally", text: tally }) : null,
    o.matchups || evidence ? el("p", { class: "gt-small", text: gtCoverage(a) })
      : a.played < a.of ? el("p", { class: "gt-small", text: `${a.played} of ${a.of} opponents tested so far.` }) : null,
    evidence ? el("p", { class: "gt-small", text: evidence }) : null);
}

// ------------------------------------------------------------------ E3-S51: the clock

/** A turn as said: 8, or 8.5 for a median between two. */
function gtTurn(n) { return Number.isInteger(n) ? String(n) : n.toFixed(1); }

/** One side of a clock ({games, median, low, high}): "wins on turn 8 (7–10)", the middle half in brackets; with
 * fewer games than the server's minimum (median null) its count only, "3 wins, too few for a typical turn". */
function gtClockSide(side, verb, one, many) {
  if (!side || !side.games) return null;
  if (side.median == null) return `${plural(side.games, one, many)}, too few for a typical turn`;
  const middle = side.low != null && side.high != null && side.low !== side.high
    ? ` (${gtTurn(side.low)}–${gtTurn(side.high)})` : "";
  return `${verb} on turn ${gtTurn(side.median)}${middle}`;
}

/** A clock ({won, lost, left_out}) in words: "Wins on turn 8 (7–10), loses on turn 11 (9–12)"; null without a
 * game won or lost. */
function gtClockWords(c) {
  if (!c) return null;
  const parts = [gtClockSide(c.won, "wins", "win"), gtClockSide(c.lost, "loses", "loss", "losses")].filter(Boolean);
  return parts.length ? capitalise(parts.join(", ")) : null;
}

/** What a clock left out: "Left out: 2 draws, 1 timeout and 3 games without a round count."; null for none. */
function gtLeftOutWords(c) {
  const n = (c && c.left_out) || {};
  const parts = [n.draws ? plural(n.draws, "draw") : null, n.timeouts ? plural(n.timeouts, "timeout") : null,
    n.errors ? plural(n.errors, "error") : null,
    n.no_rounds ? `${plural(n.no_rounds, "game")} without a round count` : null].filter(Boolean);
  if (!parts.length) return null;
  const last = parts.pop();
  return `Left out: ${parts.length ? `${parts.join(", ")} and ${last}` : last}.`;
}

/** A clock's line under a group or an opponent, with what it left out: "Wins on turn 7. Left out: 1 draw.";
 * null when it has neither. */
function gtClockLine(c) {
  const text = [gtClockWords(c), gtLeftOutWords(c)].filter(Boolean).map(t => t.endsWith(".") ? t : `${t}.`);
  return text.length ? el("span", { class: "gt-small gt-clock-line", text: text.join(" ") }) : null;
}

/** The overall clock under the headline (E3-S51): the typical turn of games won and of games lost against every
 * sampled opponent, what it counts (the answer's clock_label: "simulated Forge games, 1v1, turns each" for
 * Commander), what was left out and, for Commander, that the gauntlet isn't a four-player pod (clock_note). With
 * every game left out (draws, timeouts, errors) it says no game was won or lost and counts them; null without a
 * game won, lost or left out. */
function gtClock(a) {
  const c = (a.overall || {}).clock;
  const words = gtClockWords(c), left = gtLeftOutWords(c);
  if (!words && !left) return null;
  const about = [words && a.clock_label ? `Median and middle half: ${a.clock_label}.` : null, left];
  return el("div", { class: "gt-clock" },
    el("p", { class: "gt-clock-what", text: words ? `${words}.` : "No game was won or lost, so there's no typical turn." }),
    el("p", { class: "gt-small", text: about.filter(Boolean).join(" ") }),
    a.clock_note ? el("p", { class: "gt-small", text: a.clock_note }) : null);
}

// ------------------------------------------------------------------ E3-S34: kept through a change

// The older results today's keys don't find (the answer's older.reason), in words; catalogue's names a count.
const GT_OLDER = { forge: "Results from an older Forge aren't shown.",
  settings: "Results played with other Forge settings aren't shown.",
  pilot: "Results played with another AI pilot aren't shown.",
  unknown: "Forge's version on the PC can't be confirmed now, so older results can't be matched." };
const GT_OLDER_WITH = { forge: "With the older Forge", settings: "With the other settings", pilot: "With the other pilot" };

/** {rate, low, high} -> "41% (33–49)", or null without a rate. */
function gtFigureWords(f) {
  if (!f || f.rate == null) return null;
  const range = simRange(f);
  return range ? `${simPoints(f.rate)}% (${range})` : `${simPoints(f.rate)}%`;
}

/** A result's time as "2 Nov", or null. */
function gtWhen(when) {
  const d = when ? new Date(when) : null;
  return d && !Number.isNaN(d.getTime()) ? simDay(d) : null;
}

/** A muted range bar (no band: the figure is out of date), beside a badge when given. */
function gtBeforeBar(f, badge = null) {
  const rate = gtRate(f.rate, f.low, f.high);
  return el("div", { class: "gt-before-bar" }, rangeBar(rate, { compact: true, muted: true, decorative: true }), badge);
}

/** The list's figure before its last change (E3-S34), muted and in words: after a re-test "Before this change 41%
 * (33–49) · Now 47% (39–55), same 20 opponents." (and how many moved: ranges that don't overlap); with no games
 * for the new list yet "The list changed since its last test (2 Nov). Before: 41% (33–49)." Null without a before. */
function gtBeforeLine(a) {
  const c = a.compare, b = a.before;
  const then = c && gtFigureWords(c.before), now = c && gtFigureWords(c.now);
  if (c && c.same && then && now) {
    return el("div", { class: "gt-before" },
      el("p", {}, simNumbers(`Before this change ${then} · Now ${now}, same ${plural(c.same, "opponent")}.`)),
      c.moved ? el("p", { class: "gt-small" }, simNumbers(`${plural(c.moved, "opponent")} moved: the two ranges ` +
        "don't overlap.")) : null);
  }
  if (!b) return null;
  const figure = gtFigureWords(b), when = gtWhen(b.updated);
  if ((a.games || 0) > 0 || a.played) {
    return figure ? el("div", { class: "gt-before" },
      el("p", {}, simNumbers(`Before this change ${figure}${when ? ` (${when})` : ""}.`))) : null;
  }
  return el("div", { class: "gt-before" },
    el("p", {}, simNumbers(`The list changed since its last test${when ? ` (${when})` : ""}.` +
      (figure ? ` Before: ${figure}.` : ""))),
    figure ? gtBeforeBar(b, freshnessBadge(b.updated, { changed: true })) : null);
}

function gtOlderReason(o) {
  if (o?.reason !== "catalogue") return GT_OLDER[o?.reason];
  const n = Number(o.opponents) || 0;
  return `${n ? (n === 1 ? "1 opponent's list" : `${thousands(n)} opponents' lists`) : "Some opponents' lists"} changed ` +
    "when popular decks were rebuilt, so their results aren't shown.";
}

/** The list's saved results today's keys don't find (an older Forge, other settings, another pilot, opponents
 * rebuilt), said plainly, with the newest single-engine group's figure muted when there is one; an earlier list's
 * (older.earlier: the list changed too) says the list changed first. note: only the sentence, small, under a
 * headline. Null without any. */
function gtOlderLine(a, { note = false } = {}) {
  const o = a.older;
  const text = gtOlderReason(o);
  if (!text) return null;
  const n = Number(o.opponents) || 0;
  // earlier: an earlier list's results, which today's list has none of yet (the list and Forge both changed).
  const said = o.earlier ? `The list changed since its last test. ${text}` : text;
  if (note) return el("p", { class: "gt-small gt-older" }, simNumbers(said));
  const figure = GT_OLDER_WITH[o.reason] ? gtFigureWords(o.overall) : null, when = gtWhen(o.updated);
  const label = o.earlier && GT_OLDER_WITH[o.reason]
    ? `Before the change, ${GT_OLDER_WITH[o.reason].charAt(0).toLowerCase()}${GT_OLDER_WITH[o.reason].slice(1)}`
    : GT_OLDER_WITH[o.reason];
  return el("div", { class: "gt-before gt-older" }, el("p", {}, simNumbers(said)),
    figure ? el("p", {}, simNumbers(`${label}: ${figure}, ${n} of ${o.of || n} opponents` +
      `${when ? ` (${when})` : ""}.`)) : null,
    figure ? gtBeforeBar(o.overall) : null);
}

// ------------------------------------------------------------------ E3-S50: the figure across saved lists

// A list tested only under keys today's don't find (its older.reason): muted, without a figure.
const GT_HISTORY_OLDER = { forge: "Tested only with an older Forge, so no figure today.",
  settings: "Tested only with other Forge settings, so no figure today.",
  pilot: "Tested only with another AI pilot, so no figure today.",
  catalogue: "Tested only against popular decks since rebuilt, so no figure today.",
  unknown: "Forge's version on the PC can't be confirmed now, so no figure." };

/** The standard sample's Earlier lists (GET /api/gauntlet/history, asked for only when History & earlier lists
 * opens, then kept in ctx.history across redraws): today's list, then up to eight earlier lists with
 * standard-sample results, newest first. Null for another sample or before loading. */
function gtHistory(ctx, a) {
  if (!a?.catalogue || !a.is_standard) return null;
  const h = ctx.history;
  if (!h) {
    if (!ctx.historyDisclosure?.open) return null;
    return el("div", { class: "gt-history" },
      el("button", { type: "button", class: "btn btn-quiet", text: "Reload earlier lists", "data-refresh-key": "gt-history",
        onclick: () => gtHistoryLoad(ctx) }));
  }
  const box = el("div", { class: "gt-history" });
  if (h.loading) {
    const pending = loadingBox("Loading this deck's earlier lists…", { small: true });
    pending.setAttribute("tabindex", "-1"); pending.setAttribute("data-refresh-key", "gt-history");
    box.append(pending);
  } else if (h.error) {
    const failure = loadFailed("The earlier lists", h.error, () => gtHistoryLoad(ctx));
    failure.querySelector("button").setAttribute("data-refresh-key", "gt-history");
    box.append(failure);
  } else {
    add(box, gtHistoryBody(h.answer));
  }
  return box;
}

function gtSyncHistorySlot(ctx, a) {
  if (!ctx.historySlot) return;
  const next = gtHistory(ctx, a);
  replaceMatchupContent(ctx.historySlot, () => add(clear(ctx.historySlot), [next]));
}

async function gtHistoryLoad(ctx) {
  if (!gtHere(ctx) || !ctx.answer?.catalogue || !ctx.answer?.is_standard || ctx.history?.loading) return;
  const q = new URLSearchParams({ id: ctx.id, version: ctx.version });
  if (ctx.profile) q.set("profile", ctx.profile);
  const pending = { loading: true };
  ctx.history = pending;
  gtSyncHistorySlot(ctx, ctx.answer);
  try {
    const answer = await api(`/api/gauntlet/history?${q}`);
    if (!gtHere(ctx) || ctx.history !== pending) return;
    ctx.history = { answer };
  } catch (e) {
    if (!gtHere(ctx) || ctx.history !== pending) return;
    ctx.history = { error: e };
  }
  gtSyncHistorySlot(ctx, ctx.answer);
}

function gtHistoryBody(h) {
  const lists = h.lists || [], steps = h.steps || [];
  const earlier = lists.filter((r) => !r.current);
  const out = [el("h3", { text: "Earlier lists", tabindex: "-1", "data-refresh-key": "gt-history" })];
  if (h.state === "no_catalogue" || !earlier.length) {
    out.push(el("p", { class: "gt-small", text: "No earlier list of this deck has results against the standard sample." }));
  } else {
    out.push(el("p", { class: "gt-small", text: `Each list's figure against the standard sample, newest first ` +
      `(up to ${h.max_lists || 8} earlier lists). A step compares only the opponents both lists were tested against.` }));
    const list = el("ol", { class: "gt-history-list" });
    lists.forEach((row, i) => {
      list.append(gtHistoryRow(row));
      if (steps[i]) list.append(gtHistoryStep(steps[i]));
    });
    out.push(list);
  }
  for (const note of h.notes || []) out.push(el("p", { class: "gt-small gt-history-note", text: note }));
  return out;
}

/** One list: "This list" or "Saved 2 Nov", its figure, range and opponents counted (a muted line without a
 * figure when only older results exist). */
function gtHistoryRow(row) {
  const saved = gtWhen(row.saved);
  const label = row.current ? "This list" : saved ? `Saved ${saved}` : "An earlier list";
  const figure = row.state === "tested" ? gtFigureWords(row) : null;
  const tested = gtWhen(row.updated);
  const words = figure
    ? `${figure} against ${row.played} of ${plural(row.of || 0, "opponent")}${tested ? `, tested ${tested}` : ""}.`
    : row.state === "older" ? (GT_HISTORY_OLDER[(row.older || {}).reason] || GT_HISTORY_OLDER.unknown)
      : "Not tested against the standard sample with today's Forge yet.";
  return el("li", { class: `gt-history-row${figure ? "" : " gt-muted"}` },
    el("p", {}, el("strong", { text: `${label}${row.current && saved ? ` (saved ${saved})` : ""}: ` }), ...simNumbers(words)),
    figure ? gtBeforeBar(row) : null);
}

/** "1 Sol Ring, 3 Forest" with "and 2 more". */
function gtCardWords(cards, more) {
  const words = (cards || []).map(([n, name]) => `${n} ${name}`).join(", ");
  return more ? `${words} and ${more} more` : words;
}

/** The step between two neighbouring lists: the cards added and taken out, then both figures over the same
 * opponents (and how many moved), or why they aren't compared. */
function gtHistoryStep(step) {
  const added = gtCardWords(step.added, step.more_added), removed = gtCardWords(step.removed, step.more_removed);
  const cards = [added ? `Added ${added}` : null, removed ? `Taken out ${removed}` : null].filter(Boolean);
  const c = step.compare;
  const then = c && gtFigureWords(c.before), now = c && gtFigureWords(c.now);
  const compared = then && now
    ? `Same ${plural(c.same, "opponent")}: ${then} before, ${now} after.` +
      (c.moved ? ` ${plural(c.moved, "opponent")} moved (the two ranges don't overlap).` : "")
    : step.uncompared === "no_shared" ? "No opponent tested against both lists, so they aren't compared." : null;
  return el("li", { class: "gt-history-step" },
    el("p", { class: "gt-small", text: cards.length ? cards.join(" · ") : "No played card changed." }),
    compared ? el("p", { class: "gt-small" }, ...simNumbers(compared)) : null);
}

// ------------------------------------------------------------------ the results

/** One group kind at a time (Colour, Colours, Style or Tier), each group's equal-weight rate over its opponents,
 * its range, its opponents and games, and the spread between them; then the caveat. */
function gtGroups(ctx, a) {
  const groups = a.groups || {};
  const kinds = GT_GROUPS.filter(([key]) => (groups[key] || []).length);
  if (!kinds.length) return null;
  if (!kinds.some(([key]) => key === ctx.by)) ctx.by = kinds[0][0];
  const list = el("ul", { class: "gt-groups" });
  const draw = () => clear(list).append(...(groups[ctx.by] || []).map((g) => gtGroupRow(g)));
  const buttons = kinds.map(([key, title]) => el("button", { type: "button", text: title, "aria-pressed": String(key === ctx.by),
    onclick: () => { ctx.by = key; buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(kinds[i][0] === key))); draw(); } }));
  draw();
  return el("div", { class: "gt-groups-part" },
    el("h3", { id: "h-gauntlet-groups", text: "By group" }),
    el("div", { class: "segmented", role: "group", "aria-labelledby": "h-gauntlet-groups" }, buttons),
    list,
    el("p", { class: "sub gt-caveat", text: a.note || "Each range covers these sampled opponents only." }),
    ...(a.notes || []).map((text) => el("p", { class: "gt-small", text })));
}

function gtRate(value, low, high) { return value == null ? null : { value, low, high }; }

function gtScreening(screen) {
  if (!screen) return null;
  const counts = rows => Object.entries(rows || {}).map(([name,n])=>`${name}: ${n}`).join(", ") || "none recorded";
  return el("p", {class:"gt-small",text:`Known AI-screen exclusions: ${screen.ai_excluded}. By colour (overlapping): ${counts(screen.colour)}. ` +
    `By style: ${counts(screen.style)}. Other checks excluded ${screen.other_excluded || 0}; ${screen.unclassified || 0} exclusions have unclassified provenance. These samples reflect what the AI can play.`});
}

function gtGroupRow(g) {
  const rate = gtRate(g.rate, g.low, g.high);
  const what = `Win rate against ${g.label}`;
  const spread = Array.isArray(g.spread) && g.spread[0] != null
    ? `from ${Math.round(g.spread[0] * 100)}% to ${Math.round(g.spread[1] * 100)}% by opponent` : null;
  const thin = g.thin || (g.matchups ?? g.opponents) < 2;
  const opponents = g.matchups ? `${plural(g.opponents, "catalogue entry", "catalogue entries")} · ` +
    plural(g.matchups, "distinct matchup") : plural(g.opponents, "opponent");
  return el("li", { class: thin ? "gt-group gt-muted" : "gt-group" },
    el("span", { class: "gt-name", text: g.label }),
    el("span", { class: "gt-barline" },
      rangeBar(rate, { compact: true, muted: thin, decorative: true }),
      el("span", { class: "gt-pct" }, winRateFigure(rate, { what, barred: true }))),
    el("span", { class: "gt-meta", text: metaWords(opponents, gtGamesCoverage(g.games, g.entry_games), spread, g.note) }),
    gtClockLine(g.clock));
}

/** One row per sampled opponent, hardest first (the server's order: the lowest range first), with where it's from. */
function gtRows(a) {
  const opponents = a.opponents || [];
  const played = opponents.filter((o) => o.games);
  const waiting = opponents.filter((o) => !o.games);
  const hardest = played.find(o => o.rate?.value != null);
  const uses = new Map();
  for (const o of opponents) {
    if (o.key) uses.set(o.key, (uses.get(o.key) || 0) + 1);
  }
  return [
    el("h3", { text: "Against each deck, lowest observed first" }),
    el("ul", { class: "gt-rows" }, played.map((o) => {
      const what = `Win rate against ${o.title}`;
      const chips = [o.not_meaningful ? status("crit", "Not meaningful")
        : !o.rate ? status("warn", "Needs games on the play and on the draw") : null,
        o.stalled?.words ? el("span", {class:"note note-warn",text:o.stalled.words}) : null,
        o.moved ? status("info", "Moved") : null].filter(Boolean);
      const before = gtFigureWords(o.before);
      const shared = uses.get(o.key) > 1 ? `Shared matchup ${o.key.slice(0, 12)}` : null;
      return el("li", { class: o.not_meaningful ? "gt-row gt-muted" : "gt-row" },
        el("span", { class: "gt-name", text: o.title }),
        o.rate ? el("span", { class: "gt-barline" },
          rangeBar(o.rate, { compact: true, muted: o.not_meaningful, decorative: true }),
          el("span", { class: "gt-pct" }, winRateFigure(o.rate, { what, barred: true }))) : null,
        el("span", { class: "gt-meta" },
          deckColourPieces((o.identity || "").split("")).pips(16),
          el("span", { text: metaWords(o === hardest ? "Hardest opponent" : null,
            o.verdict ? capitalise(o.verdict) : null, GT_STYLES[o.style] || o.style,
            GT_TIERS[o.tier] || o.tier, gamesWords(o.games), shared, before ? `Before: ${before}` : null, o.problem) }), chips,
          freshnessBadge(o.updated, { size: "row" })),
        gtClockLine(o.clock), gtSource(o.source));
    })),
    gtWaitingOpponents(waiting)];
}

/** The full set of opponents is available even before the first game. */
function gtWaitingOpponents(rows) {
  if (!rows.length) return null;
  return el("details", { class: "more" },
    el("summary", { text: `Opponents awaiting games (${rows.length})`, "data-refresh-key": "gt-waiting-opponents" }),
    el("ul", {}, rows.map(row => el("li", { text: row.title }))));
}

/** Where a sparring deck is from: EDHREC's average deck (linked, with its rank and deck count), a Wizards precon
 * from MTGJSON, or a deck bundled with Forge. */
function gtSource(src) {
  const s = src || {};
  if (s.kind === "edhrec") {
    const facts = [s.rank != null ? `rank ${thousands(s.rank)}` : null,
      s.decks != null ? `${thousands(s.decks)} decks` : null].filter(Boolean).join(", ");
    return el("span", { class: "gt-source" }, "Average deck from ",
      s.url ? el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", text: "EDHREC" }) : "EDHREC",
      facts ? ` (${facts})` : "");
  }
  if (s.kind === "mtgjson") return el("span", { class: "gt-source", text: "Wizards precon, from MTGJSON" });
  if (s.kind === "forge") return el("span", { class: "gt-source", text: "A deck bundled with Forge" });
  return null;
}

function gtCredit(a) {
  return el("p", { class: "gt-small gt-credit", text: a.credit || "" });
}

/** When the popular decks list was built (E3-S43; c: the answer's catalogue, gauntlet_page.catalogue_stamp):
 * "Popular decks list built 3 November 2026 (1a2b3c4d).", one muted line, with how long ago once it's old. It
 * never asks for a rebuild. Null without a build time. The board (gauntlet-board.js) draws it too. */
function gtBuiltLine(c, cls = "gt-built") {
  const d = c && c.built ? new Date(c.built) : null;
  if (!d || Number.isNaN(d.getTime())) return null;
  const age = c.old && Number.isInteger(c.age_days) ? `, ${ageWords(c.age_days)}` : "";
  return el("p", { class: `gt-small ${cls}`,
    text: `Popular decks list built ${simDay(d, true)}${c.sha ? ` (${c.sha})` : ""}${age}.` });
}

// ------------------------------------------------------------------ choices and play

function gtPlayBox(ctx, a) {
  const box = el("div", { class: "gt-play" });
  if (a.notice) box.append(el("p", { class: "gt-small", text: a.notice }));
  if (a.error) box.append(el("div", { class: "box box-crit" }, el("p", { text: a.error })));
  if (gtPlaying(a)) {
    add(box, gtLive(ctx, a));
    return box;
  }
  if (!a.is_standard) return a.notice || a.error ? box : null;
  const ready = !a.forge || a.forge.ready;
  const none = !a.sample?.decks;
  const disabled = () => !ready || !state.profile || !a.deck?.card_sha || !GT_SAMPLE_RE.test(a.sample?.review_id || a.sample?.id || "")
    || none || gtBudgetComplete(a, ctx.budget);
  const start = el("button", { type: "button", class: "btn btn-primary", text: "Start Forge gauntlet",
    disabled: disabled(), "data-run": true, onclick: () => gtPlay(ctx) });
  const options = GT_BUDGETS.map(n => ({ id: `fixed:${n}`, title: String(n) }));
  const time = el("div", { class: "gt-time-part", "aria-live": "polite" });
  const showTime = () => {
    clear(time).append(...gtRunTime(a, ctx.budget).filter(Boolean));
    if (start.dataset.runBlocked === undefined) start.disabled = disabled();
    else start.dataset.runBlocked = String(disabled());
  };
  const choice = runChoiceControl(options, ctx.budget, (budget) => { ctx.budget = budget; showTime(); },
    { label: "Games per opponent" });
  const allowed = runsAllowed();
  choice.node.hidden = !allowed;
  time.hidden = !allowed;
  showTime();
  add(box, [choice.node,
    none ? el("p", { class: "gt-small", text: "The standard sample has no playable opponents." }) : time,
    ready ? null : el("p", { class: "gt-small", text: (a.forge && a.forge.problem) || "Forge isn't ready on the PC." }),
    el("div", { class: "actions" }, start)]);
  return box;
}

function gtBudgetComplete(a, budget) { return a.budgets?.[budget]?.new_games === 0; }

/** [low, high] minutes in words: "under a minute", "about 3–5 minutes", "about 4–7 hours" (hours from 90 minutes). */
function gtMinutesWords(span) {
  const [low, high] = span.map(Number);
  if (high < 1) return "under a minute";
  if (high >= 90) {
    const a = Math.max(1, Math.round(low / 60)), b = Math.max(a, Math.round(high / 60));
    return a === b ? `about ${a} hour${a === 1 ? "" : "s"}` : `about ${a}–${b} hours`;
  }
  const a = Math.max(1, Math.round(low)), b = Math.max(a, Math.round(high));
  return a === b ? `about ${a} minute${a === 1 ? "" : "s"}` : `about ${a}–${b} minutes`;
}

/** The chosen budget's run time, said plainly above Play ("This run: 20 opponents · 2,000 new games · about 1–2
 * hours."); over the answer's overnight_minutes, that it's an overnight run and the PC is kept awake while it plays. */
function gtRunTime(a, budget) {
  const b = (a.budgets || {})[budget];
  if (!b) return [];
  const decks = plural((a.sample || {}).decks || 0, "opponent");
  if (b.new_games === 0) return [el("p", { class: "gt-time", text: "Nothing new to play: every opponent has these games." })];
  const minutes = Array.isArray(b.minutes) ? b.minutes : null;
  const games = b.new_games ? `${thousands(b.new_games)} new games` : null;
  const overnight = b.overnight || (!!minutes && minutes[1] > ((a.options || {}).overnight_minutes || 120));
  return [el("p", { class: "gt-time" }, "This run: ",
    el("strong", { text: metaWords(decks, games, minutes ? gtMinutesWords(minutes) : "time not yet measured") }), "."),
  overnight ? el("p", { class: "note gt-overnight", text: "That's an overnight run: start it in the evening and " +
    "leave the PC on. Deck Lab keeps the PC awake while it plays." }) : null];
}

/** A run waiting or playing: its progress, who's playing now and Stop. */
function gtLive(ctx, a) {
  const job = a.job || {};
  const pairs = Object.values(job.pairs || {});
  const bar = progressBar("Games against popular decks played");
  bar.set(job.total ? job.done / job.total : 0);
  const playing = pairs.filter((p) => p.playing).map((p) => (p.opponent || {}).title).filter(Boolean);
  const words = a.status === "queued"
    ? metaWords(job.ahead > 0 ? `Waiting: ${plural(job.ahead, "run")} ahead of it` : "Starting…",
      runAheadWork({ ...job, status: a.status }))
    : playing.length ? `Playing: ${playing.join(", ")}` : "Choosing the next decks to play…";
  return [
    el("h3", {}, el("span", { class: "spinner spinner-small", "aria-hidden": "true" }), " Playing popular decks"),
    bar.node,
    el("p", { class: "gt-small" }, status("info", a.status === "queued" ? "Waiting" : "Playing"), " ",
      `${thousands(job.done || 0)} of ${thousands(job.total || 0)} games · ${words}`),
    job.by ? el("p", { class: "gt-small", text: `Started by ${job.by}` }) : null,
    mayStopRuns(job) ? el("div", { class: "actions" }, el("button", { type: "button", class: "btn btn-danger", text: "Stop",
      "data-refresh-key": "gt-stop", onclick: event => gtStop(ctx, event.currentTarget) })) : null];
}

function gtAnnounce(ctx, a) {
  if (!ctx.announcer) {
    ctx.announcer = el("p", { class: "sr-only", role: "status" });
    ctx.section.append(ctx.announcer);
  }
  const phase = a.status === "queued" ? "Waiting to play popular decks." : a.status === "running" ? "Playing popular decks."
    : ctx.phase ? "Finished playing popular decks." : "";
  if (gtPlaying(a) || ctx.phase) ctx.phase = gtPlaying(a) ? a.status : null;
  if (phase && ctx.announcer.textContent !== phase) ctx.announcer.textContent = phase;
}

async function gtWrite(ctx, path, body) {
  const profile = state.profile?.id;
  ctx.busy = true;
  ctx.asked++;
  clearTimeout(ctx.timer);
  try {
    const answer = await apiWrite(path, { id: ctx.id, version: ctx.version, ...body });
    ctx.busy = false;
    if (gtHere(ctx) && state.profile?.id === profile) { gtDraw(ctx, answer); gtSchedule(ctx); }
    if (state.profile?.id === profile && typeof syncRunsPill === "function") syncRunsPill(true);
  } catch (e) {
    ctx.busy = false;
    if (gtHere(ctx) && state.profile?.id === profile) { toast(e.message || String(e)); gtRefresh(ctx); }
  }
}

function gtPlay(ctx) {
  const a = ctx.answer;
  if (!gtHere(ctx) || ctx.busy || !state.profile || !runsAllowed() || !a?.is_standard || gtPlaying(a)
      || !a.sample?.decks || a.forge?.ready === false || !a.deck?.card_sha || gtBudgetComplete(a, ctx.budget)) return;
  const expected = a.sample.review_id || a.sample.id;
  if (!GT_SAMPLE_RE.test(expected || "")) return;
  const body = { budget: ctx.budget, expected_card_sha: a.deck.card_sha, expected_sample: expected };
  return gtWrite(ctx, "/api/gauntlet/run", body);
}

/** Stop asks first, as every Stop does; every game that finished is kept. */
async function gtStop(ctx, trigger = null) {
  if (!gtHere(ctx) || ctx.busy || !gtPlaying(ctx.answer) || !mayStopRuns(ctx.answer?.job)) return null;
  const original = ctx.answer.job, handle = original?.stop_handle;
  const ownedFocus = trigger && trigger === document.activeElement;
  const choice = await ask("Stop playing popular decks?", ["Every game that finished is kept."],
    [{ value: "stop", text: "Stop it", kind: "danger" }, { value: "keep", text: "Keep playing", kind: "primary" }]);
  if (!gtHere(ctx) || ctx.busy) return null;
  const active = ctx.answer?.job;
  const same = gtPlaying(ctx.answer) && (handle ? active?.stop_handle === handle : active === original);
  if (ownedFocus && (!document.activeElement?.isConnected || document.activeElement === document.body)) {
    const next = same && ctx.content.querySelector('[data-refresh-key="gt-stop"]');
    const target = next || ctx.section.querySelector("h2");
    if (!next) target.setAttribute("tabindex", "-1");
    target.focus({ preventScroll: true });
  }
  if (choice !== "stop") return null;
  if (!same) {
    toast("This benchmark changed. Review the current run before stopping it.");
    return null;
  }
  if (!mayStopRuns(active)) return null;
  return gtWrite(ctx, "/api/gauntlet/stop", handle ? { stop_handle: handle } : {});
}
