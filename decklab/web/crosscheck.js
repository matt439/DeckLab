/* A deliberate second-engine check of saved lists. Opening Analysis reads nothing here until the
   player opens this part; reads never start games. Every response belongs to its original deck,
   page, profile, request and connected controls. Independent scores are never averaged. */
"use strict";

const CC_POLL_MS = 1500;
const CC_GAMES = [10, 20, 50];
const CC_FINGERPRINT = /^[a-f0-9]{64}$/;
const CC_STOP_HANDLE = /^stop:[a-f0-9]{32}$/;

function crosscheckSection(data) {
  const s = data.summary;
  if (s.id.startsWith(BOX_PREFIX)) return null;
  const content = el("div", { class: "cc-content", hidden: true });
  const heading = el("h2", { id: "h-crosscheck", tabindex: "-1", text: "XMage cross-check (1v1)" });
  const section = el("section", { class: "deck-section", id: "sec-crosscheck", "aria-labelledby": "h-crosscheck" }, heading,
    el("p", { class: "sub", text: "Forge and XMage check the same saved lists and report separate scores." }));
  const ctx = { section, content, heading, id: s.id, version: data.version, token: routeToken,
    profile: state.profile, screen: deckScreen, asked: 0, timer: 0, busy: false, answer: null,
    opponent: null, opponentVersion: "target", games: CC_GAMES[0], test: null, uncertain: false, reading: false };
  const params = parseHash().params;
  if (params.get("part") === "crosscheck") ctx.test = params.get("check") || null;
  const open = el("button", { type: "button", class: "btn", text: "Open simulator checks", onclick: read });
  function read() {
    if (!ccHere(ctx) || open.hidden || !ctx.section.contains(open)) return;
    const focus = document.activeElement === open ? "opponent" : null;
    open.hidden = true;
    content.hidden = false;
    if (!ctx.test) ctx.screen?.rememberTestPart?.("crosscheck");
    if (ctx.screen) ctx.screen.resumeCrosscheck = () => {
      if (ctx.busy) ctx.refreshAfterWrite = true;
      else ccRefresh(ctx);
    };
    ccRefresh(ctx, { focus });
  }
  section.append(open, content);
  if (ctx.test) Promise.resolve().then(read);
  return section;
}

function ccHere(ctx) {
  const { path, params } = parseHash();
  return ctx.token === routeToken && ctx.profile === state.profile && ctx.section.isConnected
    && path === "deck" && addressDeckId(params.get("id")) === ctx.id && (params.get("v") || "target") === ctx.version
    && ctx.screen === deckScreen && (!ctx.screen || (ctx.screen.view.tab === "analysis"
      && ctx.screen.tests?.open !== false && ctx.screen.advancedTests?.open !== false));
}

function ccAddress() {
  const [path, query] = location.hash.split("?", 2);
  const params = new URLSearchParams(query);
  for (const key of ["part", "check", "pod"]) params.delete(key);
  params.sort();
  return `${path}?${params}`;
}

function ccCurrent(ctx, address, asked) {
  return ccHere(ctx) && address === ccAddress() && asked === ctx.asked;
}

function ccPlaying(answer) { return answer?.status === "queued" || answer?.status === "running"; }

function ccUrl(ctx, { opponent, opponentVersion, test }) {
  const query = new URLSearchParams({ id: ctx.id, version: ctx.version });
  if (opponent) {
    query.set("opponent", opponent);
    query.set("opponent_version", opponentVersion);
  }
  if (test) query.set("test", test);
  return `/api/crosscheck?${query}`;
}

function ccIdentifies(answer, key) {
  return typeof key === "string" && (answer?.job?.test === key || answer?.result?.id === key || answer?.result?.plan_id === key);
}

function ccValidate(ctx, answer, { opponent, opponentVersion, test } = {}) {
  if (answer?.deck?.id !== ctx.id || answer.deck.version !== ctx.version || !Array.isArray(answer.choices)
      || (opponent && (answer.opponent?.id !== opponent || answer.opponent.version !== opponentVersion))
      || (test && !ccIdentifies(answer, test))
      || (ccPlaying(answer) && (!CC_FINGERPRINT.test(answer.test || "") || answer.job?.test !== answer.test
        || answer.job.status !== answer.status))) {
    throw new ApiError(0, "The server did not return a simulator check for these saved lists.");
  }
}

function ccFocusKey(ctx, fallback = null) {
  const active = document.activeElement;
  if (active && ctx.content.contains(active)) return active.getAttribute("data-cc-focus");
  return !active || active === document.body || !active.isConnected || active.hidden ? fallback : null;
}

function ccFocus(ctx, key, fallback = "refresh") {
  if (!key) return;
  const controls = [...ctx.content.querySelectorAll("[data-cc-focus]")];
  const find = value => controls.find(node => !node.disabled && node.getAttribute("data-cc-focus") === value);
  (find(key) || find(fallback) || ctx.heading).focus({ preventScroll: true });
}

function ccReset(ctx) {
  ctx.opponent = null;
  ctx.opponentVersion = "target";
  ctx.test = null;
  ccBookmark(ctx, null);
}

function ccReadFailed(ctx, error, request, focus) {
  ctx.answer = null;
  const failure = loadFailed("The simulator check", error, () => ccRefresh(ctx));
  failure.querySelector("button")?.setAttribute("data-cc-focus", "refresh");
  if (request.opponent || request.test) failure.append(el("button", { type: "button", class: "btn btn-quiet",
    "data-cc-focus": "reset", text: "Choose an opponent", onclick: () => {
      if (!ccHere(ctx) || !ctx.content.contains(failure)) return;
      ctx.screen?.rememberTestPart?.("crosscheck");
      ccReset(ctx);
      ccRefresh(ctx, { focus: "opponent" });
    } }));
  clear(ctx.content).append(failure);
  ccFocus(ctx, focus);
}

async function ccRefresh(ctx, { timer = false, focus = null } = {}) {
  clearTimeout(ctx.timer);
  if (!ccHere(ctx) || ctx.busy) return;
  const asked = ++ctx.asked, address = ccAddress();
  const request = { opponent: ctx.opponent, opponentVersion: ctx.opponentVersion, test: ctx.test };
  const current = () => ccCurrent(ctx, address, asked) && !ctx.busy;
  const priorFocus = ccFocusKey(ctx, focus);
  ctx.readController?.abort();
  const controller = ctx.readController = new AbortController();
  ctx.reading = true;
  ctx.content.setAttribute("aria-busy", "true");
  if (!ctx.answer) clear(ctx.content).append(loadingBox("Loading the simulator check…"));
  const start = ctx.content.querySelector('[data-cc-focus="start"]');
  if (start) start.disabled = true;
  try {
    const answer = await api(ccUrl(ctx, request), { signal: controller.signal, wakeHop: timer ? false : current });
    if (!current()) return;
    ccValidate(ctx, answer, request);
    ctx.uncertain = false;
    ccAccept(ctx, answer, { focus: ccFocusKey(ctx, priorFocus) });
    ccSchedule(ctx);
  } catch (error) {
    if (current()) ccReadFailed(ctx, error, request, ccFocusKey(ctx, priorFocus));
  } finally {
    if (ctx.readController === controller) {
      ctx.readController = null;
      ctx.reading = false;
      ctx.content.removeAttribute("aria-busy");
    }
  }
}

function ccSchedule(ctx) {
  clearTimeout(ctx.timer);
  if (!ccHere(ctx) || !ccPlaying(ctx.answer)) return;
  ctx.timer = setTimeout(() => { if (ccHere(ctx)) ccRefresh(ctx, { timer: true }); }, CC_POLL_MS);
}

function ccBookmark(ctx, key) {
  if (ctx.confirming || (ctx.screen?.rememberTestPart && ctx.screen.view.part !== "crosscheck")) return;
  const { params } = parseHash();
  if (!key && !params.has("check")) return;
  params.set("part", "crosscheck");
  if (key) params.set("check", key); else params.delete("check");
  if (ctx.screen) ctx.screen.view.part = "crosscheck";
  const hash = `#/deck?${params}`;
  if (hash !== location.hash) history.replaceState(history.state, "", hash);
}

function ccAccept(ctx, answer, { pin = false, focus = null } = {}) {
  const shouldPin = pin || ctx.test || ccPlaying(answer);
  const prior = ctx.answer?.result?.id;
  ctx.answer = answer;
  ctx.test = shouldPin ? (answer.test || answer.result?.id || ctx.test) : null;
  if (ctx.test) ccBookmark(ctx, ctx.test);
  if (answer.opponent) {
    ctx.opponent = answer.opponent.id;
    ctx.opponentVersion = answer.opponent.version;
  }
  ccDraw(ctx, answer, focus, prior === answer.result?.id);
}

function ccDraw(ctx, answer, focus = null, sameResult = true) {
  const playing = ccPlaying(answer), choices = answer.choices;
  const select = el("select", { id: "cc-opponent", "aria-label": "Opponent", disabled: playing,
    "data-cc-focus": "opponent",
    onchange: () => {
      if (!ccHere(ctx) || ctx.busy || playing || !select.isConnected || !ctx.content.contains(select)) return;
      const choice = choices.find((item) => item.id === select.value);
      ctx.screen?.rememberTestPart?.("crosscheck");
      ctx.opponent = choice?.id || null;
      ctx.opponentVersion = choice?.version || "target";
      ctx.test = null;
      ccBookmark(ctx, null);
      ccRefresh(ctx);
    } }, el("option", { value: "", text: "Choose an opponent…" }),
    choices.map((choice) => el("option", { value: choice.id,
      text: choice.title + (choice.version === "owned" ? ` (${listName(choice.version)})` : "") })));
  select.value = ctx.opponent || "";
  const games = el("select", { id: "cc-games", "aria-label": "Games per simulator", disabled: playing, "data-cc-focus": "games",
    onchange: () => {
      const count = Number(games.value);
      if (ccHere(ctx) && !ctx.busy && !playing && ctx.content.contains(games) && CC_GAMES.includes(count)) ctx.games = count;
    } }, CC_GAMES.map((n) => el("option", { value: String(n), text: `${n} games` })));
  games.value = String(ctx.games);
  const reasons = ["forge", "xmage"].map((name) => answer.engines?.[name]).filter((engine) => !engine?.ready)
    .map((engine) => engine?.problem || "A simulator is not ready on the server PC.");
  if (answer.why_not) reasons.push(answer.why_not);
  const start = el("button", { type: "button", class: "btn btn-primary", text: "Run both simulators",
    "data-cc-focus": "start",
    disabled: ctx.uncertain || playing || !answer.ready || !answer.may_start || !answer.opponent,
    onclick: () => { if (start.isConnected && ctx.content.contains(start)) ccStart(ctx); } });
  const refresh = el("button", { type: "button", class: ctx.uncertain ? "btn" : "btn btn-quiet", text: "Refresh check",
    "data-cc-focus": "refresh",
    onclick: () => {
      if (!ccHere(ctx) || !ctx.content.contains(refresh)) return;
      ctx.screen?.rememberTestPart?.("crosscheck");
      ccRefresh(ctx);
    } });
  const parts = [choices.length ? el("div", { class: "cc-controls" },
      el("label", { class: "cc-field", for: "cc-opponent" }, el("span", { text: "Opponent" }), select),
      el("label", { class: "cc-field", for: "cc-games" }, el("span", { text: "Games per simulator" }), games))
      : el("p", { class: "empty", text: "There is no other saved deck of this format you can choose." }),
    reasons.length ? el("div", { class: "box box-info", role: "status" }, reasons.map((text) => el("p", { text }))) : null,
    ccProgress(ctx, answer), el("div", { class: "actions" }, start, refresh),
    answer.result_problem ? el("p", { class: "box box-warn", role: "status", text: answer.result_problem }) : null,
    answer.result ? ccResult(answer.result, answer.note) : null,
    answer.history_problem ? el("p", { class: "box box-warn", role: "status", text: answer.history_problem }) : null,
    ccHistory(ctx, answer)];
  const historyOpen = ctx.content.querySelector(".cc-history")?.open;
  const listsOpen = sameResult && ctx.content.querySelector(".cc-lists")?.open;
  clear(ctx.content);
  add(ctx.content, parts);
  if (historyOpen && ctx.content.querySelector(".cc-history")) ctx.content.querySelector(".cc-history").open = true;
  if (listsOpen && ctx.content.querySelector(".cc-lists")) ctx.content.querySelector(".cc-lists").open = true;
  ccFocus(ctx, focus === "start" && playing ? "stop" : focus);
}

/** Each receipt refers to one pair of frozen lists. A past opponent may since have been retired. */
function ccHistory(ctx, answer) {
  const others = (answer.history || []).filter(row => row.id !== answer.result?.id);
  if (!others.length) return null;
  return el("details", { class: "more cc-history" },
    el("summary", { "data-cc-focus": "history", text: `Other saved checks (${others.length})` }),
    el("ul", {}, others.map(row => {
      const when = momentWords(row.finished);
      const title = [`${row.baseline?.title || "Checked deck"} vs ${row.opponent.title}`, when,
        row.status, row.id.slice(0, 8)].filter(Boolean).join(" · ");
      const button = el("button", { type: "button", class: "btn btn-quiet", text: title,
        "data-cc-focus": `history-${row.id}`,
        disabled: ccPlaying(answer), onclick: () => {
          if (!ccHere(ctx) || ctx.busy || !ctx.content.contains(button)) return;
          ctx.screen?.rememberTestPart?.("crosscheck");
          ctx.test = row.id;
          ccRefresh(ctx);
        } });
      return el("li", {}, button);
    })));
}

function ccProgress(ctx, answer) {
  const job = answer.job;
  if (!job) return null;
  if (ccPlaying(answer)) {
    const progress = Number.isSafeInteger(job.done) && job.done >= 0 && Number.isSafeInteger(job.total) && job.total > 0 && job.done <= job.total
      ? `${job.done} of ${job.total} games processed.` : "Preparing the games…";
    const stop = job.may_stop && CC_STOP_HANDLE.test(job.stop_handle || "") ? el("button", { type: "button",
      class: "btn", "data-cc-focus": "stop", text: "Stop check", disabled: ctx.uncertain,
      onclick: () => { if (ctx.content.contains(stop)) ccStop(ctx, stop); } }) : null;
    return el("div", { class: "box box-info", role: "status" },
      el("p", { text: answer.status === "queued" ? "The simulator check is waiting." : "The simulator check is playing." }),
      job.baseline && job.opponent ? el("p", { text: `${job.baseline.title} vs ${job.opponent.title}` }) : null,
      el("p", { text: progress }), stop);
  }
  if (job.error) return el("p", { class: "box box-warn", role: "status", text: job.error === "stopped"
    ? "The check was stopped. Completed games are kept; unfinished games do not count as losses." : job.error });
  return null;
}

function ccRate(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100 ? `${value.toFixed(1)}%` : "—";
}

function ccRange(counts) {
  const interval = counts?.win_rate_interval;
  return interval && interval.confidence === 0.95 && Number.isFinite(interval.low) && Number.isFinite(interval.high)
    && interval.low >= 0 && interval.high <= 100 && interval.low <= interval.high
    ? `${interval.low.toFixed(1)}–${interval.high.toFixed(1)}%` : "—";
}

function ccResult(result, note) {
  const changed = !!result.has_variant;
  const headings = ["Simulator", "Completed", "Win rate", "95% range", ...(changed ? ["Changed list", "Difference"] : []), "Unfinished"];
  const rows = ["forge", "xmage"].map((name) => {
    const engine = result.engines?.[name] || {}, counts = engine.baseline || {};
    // Cancelled games are a labelled subset of unplayed, not another set of games.
    const unfinished = [counts.failed, counts.timeouts, counts.unplayed].filter(Number.isSafeInteger).reduce((a, b) => a + b, 0);
    const completed = Number.isSafeInteger(counts.completed) ? counts.completed : 0;
    const delta = engine.delta_percentage_points;
    const difference = typeof delta === "number" && Number.isFinite(delta) ? `${delta > 0 ? "+" : ""}${delta.toFixed(1)} points` : "—";
    const values = engine.status === "not-run" ? ["Not run", ...headings.slice(2).map(() => "—")]
      : [String(completed), ccRate(counts.win_rate), ccRange(counts),
        ...(changed ? [ccRate(engine.variant?.win_rate), difference] : []), String(unfinished)];
    return el("tr", { role: "row" }, el("th", { scope: "row", role: "rowheader", text: name === "forge" ? "Forge" : "XMage" }),
      values.map((value, index) => el("td", { role: "cell", class: "num" },
        el("span", { class: "cc-metric", "aria-hidden": "true", text: headings[index + 1] }),
        el("span", { class: "cc-value", text: value }))));
  });
  const opponent = result.decks?.opponent?.title || "the chosen opponent";
  const engineVersions = ["forge", "xmage"].map((name) => {
    const engine = result.engines?.[name], title = name === "forge" ? "Forge" : "XMage";
    return engine?.version ? el("p", { class: "sub", text: `${title} ${engine.version}` }) : null;
  }).filter(Boolean);
  const engineWarnings = ["forge", "xmage"].map((name) => {
    const engine = result.engines?.[name], title = name === "forge" ? "Forge" : "XMage";
    return engine?.missing_cards?.length ? el("p", { class: "box box-warn", text: `${title} does not support: ${engine.missing_cards.join(", ")}.` })
      : engine?.problem ? el("p", { class: "box box-warn", text: `${title}: ${engine.problem}` }) : null;
  }).filter(Boolean);
  const diagnostics = [...engineVersions, note ? el("p", { class: "sub", text: note }) : null].filter(Boolean);
  return el("div", { class: "box cc-result" }, el("h3", { text: `Saved check: ${result.decks?.baseline?.title || "Checked deck"} vs ${opponent}` }),
    el("details", { class: "more cc-lists" }, el("summary", { "data-cc-focus": "lists", text: "Lists tested" }),
      el("ul", {}, Object.entries(result.decks || {}).map(([role, deck]) => {
        const title = deck.title || deck.id;
        const version = role === "variant" ? "Proposed edit" : deck.version === "owned" ? listName("owned") : "Saved list";
        const reference = deck.card_sha ? ` · List ID ${deck.card_sha.slice(0, 8)}` : "";
        return el("li", { text: `${title} · ${version}${reference}` });
      }))),
    result.current === false ? el("p", { class: "box box-warn", text: "A saved list has changed since this check. These results describe the earlier lists." }) : null,
    result.current === null ? el("p", { class: "box box-warn", text: "Deck Lab could not verify whether the saved lists still match this check." }) : null,
    el("div", { class: "cc-table" }, el("table", { class: "data", role: "table" },
      el("caption", { text: "Each simulator’s score" }),
      el("thead", { role: "rowgroup" }, el("tr", { role: "row" },
        headings.map((text, index) => el("th", { scope: "col", role: "columnheader", class: index > 0 ? "num" : null, text })))),
      el("tbody", { role: "rowgroup" }, rows))),
    engineWarnings,
    el("p", { class: "sub", text: result.agreement?.text || "Compare the two scores; agreement does not establish human playing strength." }),
    diagnostics.length ? el("details", { class: "more cc-details" },
      el("summary", { "data-cc-focus": "details", text: "Engine details" }), diagnostics) : null);
}

function ccControls(ctx, disabled) {
  for (const tag of ["button", "select"])
    for (const node of ctx.content.querySelectorAll(tag)) node.disabled = disabled;
}

function ccStarted(answer, body) {
  const { job } = answer;
  return CC_FINGERPRINT.test(job?.test || "") && (answer.test === job.test
    || (answer.result?.id === answer.test && answer.result?.plan_id === job.test))
    && job.games_per_engine === body.games
    && job.baseline?.id === body.id && job.baseline.version === body.version && job.baseline.card_sha === body.expected_card_sha
    && job.opponent?.id === body.opponent && job.opponent.version === body.opponent_version
    && job.opponent.card_sha === body.expected_opponent_card_sha;
}

async function ccWrite(ctx, path, body) {
  if (!ccHere(ctx) || ctx.busy) return;
  const stopping = !!body.test;
  const asked = ++ctx.asked, address = ccAddress();
  const focus = ccFocusKey(ctx);
  ctx.busy = true;
  ctx.readController?.abort();
  ctx.readController = null;
  ctx.reading = false;
  clearTimeout(ctx.timer);
  ccControls(ctx, true);
  ctx.content.setAttribute("aria-busy", "true");
  const progress = el("p", { class: "sub", role: "status", text: stopping ? "Stopping the simulator check…" : "Starting the simulator check…" });
  ctx.content.insertBefore(progress, ctx.content.children[0] || null);
  try {
    const answer = await apiWrite(path, body);
    ctx.busy = false;
    if (!ccCurrent(ctx, address, asked)) return;
    const restore = ccFocusKey(ctx, focus);
    if (stopping && ccIdentifies(answer, body.test) && (answer.deck?.id !== ctx.id || answer.deck.version !== ctx.version)) {
      progress.remove();
      // A check can be read and stopped from the opponent's deck. Re-read that view.
      ccRefresh(ctx, { focus: restore });
      return;
    }
    const request = stopping ? { test: body.test } : { opponent: body.opponent, opponentVersion: body.opponent_version };
    ccValidate(ctx, answer, request);
    if (!stopping && !ccStarted(answer, body)) throw new ApiError(0, "Deck Lab could not confirm which check started.");
    ctx.uncertain = false;
    ccAccept(ctx, answer, { pin: true, focus: restore });
    if (typeof syncRunsPill === "function") syncRunsPill(true);
    ccSchedule(ctx);
  } catch (error) {
    ctx.busy = false;
    if (!ccCurrent(ctx, address, asked)) return;
    // A lost response may follow a successful start. A deliberate refresh can recover it;
    // never automatically resubmit or discard the user's selection.
    const restore = ccFocusKey(ctx, focus);
    if ([403, 404].includes(error.status)) {
      ccReadFailed(ctx, error, ctx, restore);
      return;
    }
    ctx.uncertain = true;
    ccDraw(ctx, ctx.answer, restore);
    ctx.content.insertBefore(el("p", { class: "box box-warn", role: "status",
      text: `${pageFailure(error).message} Refresh this check before trying again.` }),
    ctx.content.children[0] || null);
  } finally {
    if (!ctx.readController) ctx.content.removeAttribute("aria-busy");
    if (ctx.refreshAfterWrite) {
      ctx.refreshAfterWrite = false;
      ccRefresh(ctx);
    }
  }
}

function ccStart(ctx) {
  const answer = ctx.answer;
  if (!ccHere(ctx) || ctx.busy || ctx.reading || ctx.uncertain || ccPlaying(answer) || !answer?.ready || !answer?.may_start || !answer.opponent
      || !CC_FINGERPRINT.test(answer.deck.card_sha) || !CC_FINGERPRINT.test(answer.opponent.card_sha)) return;
  // A recovery read should look for the active check of this pair, never the previously opened receipt.
  ctx.screen?.rememberTestPart?.("crosscheck");
  ctx.test = null;
  ccBookmark(ctx, null);
  return ccWrite(ctx, "/api/crosscheck/run", { id: ctx.id, version: ctx.version,
    opponent: answer.opponent.id, opponent_version: answer.opponent.version, games: ctx.games,
    expected_card_sha: answer.deck.card_sha, expected_opponent_card_sha: answer.opponent.card_sha });
}

async function ccStop(ctx, trigger) {
  if (!ccHere(ctx) || ctx.busy || ctx.uncertain || ctx.confirming || !ccPlaying(ctx.answer) || !ctx.answer.job?.may_stop) return;
  const { test, stop_handle } = ctx.answer.job;
  if (!CC_STOP_HANDLE.test(stop_handle || "")) return;
  ctx.screen?.rememberTestPart?.("crosscheck");
  const address = ccAddress(), ownedFocus = document.activeElement === trigger;
  ctx.confirming = true;
  try {
    const choice = await ask("Stop this simulator check?", ["Completed games are kept. Unfinished games do not count as losses."],
      [{ value: "stop", text: "Stop check", kind: "danger" }, { value: "keep", text: "Keep playing", kind: "primary" }]);
    if (!ccHere(ctx) || address !== ccAddress()) return;
    // Polling can update progress without replacing the specific submission under review.
    const stillPlaying = ccPlaying(ctx.answer) && ctx.answer.job?.may_stop
      && ctx.answer.job.test === test && ctx.answer.job.stop_handle === stop_handle;
    if (ownedFocus && ccFocusKey(ctx, "stop")) ccFocus(ctx, stillPlaying ? "stop" : "refresh");
    if (choice === "stop" && stillPlaying) {
      ctx.confirming = false;
      return ccWrite(ctx, "/api/crosscheck/stop", { test, stop_handle });
    }
  } finally {
    ctx.confirming = false;
  }
}
