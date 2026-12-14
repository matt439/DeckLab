/* Four-player Commander simulations (E9-S11, E9-S21, E9-S22, E3-S55). A run starts when the player confirms the reviewed pod.
 * Loaded with the matchup scripts; every response belongs to one route, profile and connected page. */
"use strict";

const FP_GAMES = [16, 32, 64, 128];
const FP_KEY = /^[0-9a-f]{64}$/;
const FP_PRECON_QUALIFICATION = "The published precon lineup is awaiting qualification on the installed Forge engine.";

function fpHref(key, deck) {
  return "#/forge-pods?" + new URLSearchParams({ key, ...(deck ? { deck } : {}) });
}

function fpDeckHref(id) { return deckHref(id, "target") + "&tab=analysis&part=pod"; }

function deckPodLink(data) {
  if (data.summary.kind !== "commander") return null;
  const root = el("section", { class: "deck-section", id: "sec-pod", "aria-labelledby": "h-pod" },
    el("h2", { id: "h-pod", text: "Four-player Commander pod" }),
    el("p", { class: "sub", text: "Forge tests this deck against three Commander opponents. Seats rotate between games." }));
  const { params } = parseHash();
  const key = params.get("part") === "pod" ? params.get("pod") : null;
  const open = el("button", { type: "button", class: "btn", text: "Choose a pod", onclick: async () => {
    if (!root.isConnected || open.hidden) return;
    const screen = deckScreen, token = routeToken, profile = state.profile;
    const from = document.activeElement === open ? open : null;
    screen?.rememberTestPart?.("pod");
    open.hidden = true;
    await fpLoad(root, token, key, { id: data.summary.id, version: data.version });
    if (token === routeToken && profile === state.profile && root.isConnected && screen === deckScreen
        && fpInAnalysis(screen)) fpMoveFocus(from, root.querySelector("#fp-choose-heading, .load-failed button"));
  } });
  root.append(open);
  if (params.get("part") === "pod") Promise.resolve().then(() => open.click());
  return root;
}

function fpHere(ctx) {
  return ctx.token === routeToken && ctx.profile === state.profile && ctx.root.isConnected &&
    (ctx.origin ? ctx.screen === deckScreen : ctx.address === location.hash);
}

function fpInAnalysis(screen) {
  return screen?.view.tab === "analysis" && screen.tests?.open !== false && screen.advancedTests?.open !== false;
}

function fpMoveFocus(from, target) {
  if (!from || !target || ![from, document.body].includes(document.activeElement)) return;
  if (target.tagName !== "BUTTON") target.setAttribute("tabindex", "-1");
  target.focus();
}

function fpChoiceKey(deck) { return `${deck.id}|${deck.version || "target"}`; }
function fpPlaying(answer) { return ["queued", "running"].includes(answer?.status); }
function fpSignature(ctx) { return JSON.stringify({ lineup: ctx.lineup, decks: fpSelected(ctx), games: ctx.games }); }
function fpSelected(ctx) { return ctx.lineup ? ctx.selected.slice(0, 1) : ctx.selected; }

function fpBusy(ctx) { return ctx.busy || ctx.reading; }

function fpMatchingSides(sides, expected) {
  return Array.isArray(sides) && sides.length === 4 && expected.length === 4 && sides.every((side, i) =>
    side && fpChoiceKey(side) === fpChoiceKey(expected[i]) && typeof side.title === "string" && side.title
    && FP_KEY.test(side.card_sha || "") && (!expected[i].card_sha || side.card_sha === expected[i].card_sha));
}

function fpReviewPlan(answer, body, sides) {
  const plan = answer?.plan;
  if (!FP_KEY.test(answer?.key || "") || (answer.lineup || "") !== (body.lineup || "")
      || !fpMatchingSides(answer.sides, sides) || plan?.games !== body.games
      || !Number.isInteger(plan.completed) || plan.completed < 0 || !Number.isInteger(plan.remaining)
      || plan.remaining < 0 || plan.completed + plan.remaining !== body.games) {
    throw new Error("The PC did not return a reviewed pod matching your choices. Refresh and check it again.");
  }
  return plan;
}

function fpReadAnswer(answer, key) {
  if (answer?.key !== key || !Array.isArray(answer.sides) || answer.sides.length !== (key ? 4 : 0)) {
    throw new Error("The PC did not return the requested pod. Try refreshing again.");
  }
  return answer;
}

function fpRunConfirmed(answer, attempt) {
  if (answer?.key !== attempt.key || (answer.lineup || "") !== attempt.lineup || !fpMatchingSides(answer.sides, attempt.sides)) return false;
  const saved = answer.result;
  if (saved && (saved.key !== attempt.key || (saved.planned ?? saved.games) !== attempt.games
      || !fpMatchingSides(saved.sides, attempt.sides))) return false;
  if (fpPlaying(answer)) {
    const job = answer.job;
    return job?.total === attempt.games && Number.isInteger(job.done) && job.done >= 0 && job.done <= job.total;
  }
  return answer.status === "done" && !!saved || answer.status === "error" && (!!saved || !!answer.error)
    || answer.status === "stopped" && answer.games === attempt.games;
}

function fpChosen(ctx) {
  return fpSelected(ctx).map(value => (ctx.answer?.choices || []).find(deck => fpChoiceKey(deck) === value));
}
function fpLineup(ctx) { return (ctx.answer?.lineups || []).find(lineup => lineup.id === ctx.lineup); }

/** Only declared target brackets qualify the choices; a detected minimum cannot stand in for one. */
function fpChoiceProblem(ctx) {
  const decks = fpChosen(ctx);
  const lineup = fpLineup(ctx);
  if (ctx.lineup && !lineup) return "This published precon lineup is unavailable. Choose another lineup.";
  if (ctx.origin && !decks.some(deck => deck && fpChoiceKey(deck) === fpChoiceKey(ctx.origin)))
    return "This deck's saved list is unavailable for a new pod.";
  if (decks.some(deck => !deck)) return ctx.lineup ? "Choose a saved Commander deck." : "Choose four Commander decks.";
  if (!lineup && new Set(decks.map(deck => sameDeckId(deck.id))).size !== 4) return "Choose four different decks.";
  const brackets = [...decks.map(deck => deck.target_bracket), ...(lineup ? [lineup.target_bracket] : [])];
  if (brackets.some(value => !Number.isInteger(value) || value < 1 || value > 5)) {
    return lineup ? "Set a target bracket on your saved deck before checking this pod."
      : "Set a target bracket on each chosen deck before checking this pod.";
  }
  if (Math.max(...brackets) - Math.min(...brackets) > 1) return "Choose decks whose target brackets are at most one apart.";
  return null;
}

function fpRunBlocked(ctx) {
  const a = ctx.answer;
  if (a?.simulations?.may_start === false) return a.simulations.why_not || "You cannot start simulations right now.";
  if (a?.forge?.ready === false) return a.forge.problem || "Forge is not ready on the PC.";
  return null;
}

function fpStartProblem(ctx) {
  const blocked = fpRunBlocked(ctx);
  if (blocked) return blocked;
  const a = ctx.answer;
  if (fpPlaying(a)) return "This pod is already waiting or playing.";
  if (ctx.uncertain) return "Refresh the run before starting again; the PC did not confirm the last request.";
  if (fpChoiceProblem(ctx)) return fpChoiceProblem(ctx);
  if (!ctx.plan || ctx.plan.signature !== fpSignature(ctx)) return "Check this pod before starting.";
  if (ctx.plan.remaining === 0) return "This sample already has all its planned games. Change the run size or deck choices, then check again.";
  return null;
}

function fpControls(ctx) {
  const problem = fpChoiceProblem(ctx), blocked = fpRunBlocked(ctx), busy = fpBusy(ctx);
  ctx.check.disabled = busy || !!blocked || !!problem || fpPlaying(ctx.answer) || ctx.uncertain;
  ctx.start.disabled = busy || !!fpStartProblem(ctx);
  ctx.startActions.hidden = !ctx.plan;
  if (ctx.blockedNotice) {
    ctx.blockedNotice.textContent = blocked || "";
    ctx.blockedNotice.hidden = !blocked;
  }
  ctx.reason.textContent = blocked || (ctx.plan || ctx.uncertain ? fpStartProblem(ctx) || "" : problem || "");
  ctx.reason.setAttribute("class", blocked ? "sr-only" : "sub run-blocked");
  ctx.reason.hidden = !ctx.reason.textContent;
  if (!ctx.savedDetail) {
    ctx.selectedControls.forEach((control, i) => { control.disabled = busy || i === ctx.fixedSeat; });
    ctx.lineupControl.disabled = busy;
    ctx.gamesControl.disabled = busy;
  }
  const stop = ctx.live?.querySelector('[data-refresh-key="fp-stop"]');
  if (stop) stop.disabled = busy;
  if (!ctx.plan) clear(ctx.review);
}

function fpInvalidate(ctx) {
  if (!fpHere(ctx) || fpBusy(ctx)) return;
  ctx.plan = null;
  if (!ctx.uncertain) clear(ctx.message);
  fpControls(ctx);
}

function fpPaintLineup(ctx) {
  const precons = !!ctx.lineup;
  let opponent = 0;
  ctx.deckLabels.forEach((label, index) => {
    label.textContent = index === ctx.fixedSeat ? "This deck" : precons && index === 0 ? "Saved Commander deck"
      : ctx.origin ? `Opponent ${++opponent}` : `Deck ${index + 1}`;
  });
  ctx.deckFields.slice(1).forEach(field => { field.hidden = precons; });
  ctx.lineupHelp.textContent = precons
    ? `The saved deck and the precons must be within one target bracket. ${FP_PRECON_QUALIFICATION}`
    : "Choose four different Commander decks you can see. Their declared target brackets must be at most one apart. Targets are aims, not a guarantee of equal power.";
  const lineup = fpLineup(ctx);
  add(clear(ctx.lineupInfo), [lineup ? el("ul", {}, lineup.precons.map(fpLineupDeck)) : null]);
}

function fpForm(ctx) {
  ctx.check = el("button", { type: "button", class: "btn", text: "Check this pod", "aria-describedby": "fp-start-reason",
    onclick: () => fpCheck(ctx) });
  ctx.start = el("button", { type: "button", class: "btn btn-primary", text: "Start", "aria-describedby": "fp-start-reason",
    onclick: () => fpStart(ctx) });
  ctx.blockedNotice = el("p", { class: "note note-warn fp-blocked", role: "status", hidden: true });
  ctx.reason = el("p", { class: "sub run-blocked", id: "fp-start-reason" });
  ctx.review = el("div", { class: "fp-plan", "aria-live": "polite" });
  ctx.message = el("div", { class: "fp-message", role: "status" });
  ctx.startActions = el("div", { class: "actions", hidden: true }, ctx.start);
  const actions = [el("div", { class: "actions" }, ctx.check), ctx.review, ctx.startActions, ctx.reason, ctx.message];
  if (ctx.savedDetail) return el("section", { class: "box fp-chooser", "aria-labelledby": "fp-choose-heading" },
    el("h2", { id: "fp-choose-heading", text: "Resume this pod" }),
    ctx.blockedNotice,
    el("p", { text: `Check the saved lists and remaining games in this ${ctx.games}-game sample before resuming.` }), actions);
  const selectDeck = index => {
    const select = el("select", { class: "fp-deck", id: `fp-deck-${index}`, onchange: () => {
      if (!fpHere(ctx) || select.disabled) return;
      ctx.selected[index] = select.value;
      fpInvalidate(ctx);
    } });
    ctx.selectedControls.push(select);
    const label = el("label", { for: `fp-deck-${index}` });
    ctx.deckLabels.push(label);
    return el("div", { class: "fp-field" }, label, select);
  };
  ctx.lineupControl = el("select", { id: "fp-lineup", onchange: () => {
    if (!fpHere(ctx) || ctx.lineupControl.disabled) return;
    ctx.lineup = ctx.lineupControl.value;
    if (ctx.lineup && ctx.origin && ctx.fixedSeat > 0) {
      const previous = ctx.fixedSeat;
      ctx.selected[previous] = ctx.selected[0];
      ctx.selectedControls[previous].value = ctx.selected[previous];
      ctx.fixedSeat = 0;
      ctx.selected[0] = fpChoiceKey(ctx.origin);
      ctx.selectedControls[0].value = ctx.selected[0];
    }
    fpPaintLineup(ctx);
    fpInvalidate(ctx);
  } });
  ctx.lineupHelp = el("p", { class: "sub" });
  ctx.lineupInfo = el("div", { class: "fp-lineup-info" });
  ctx.deckLabels = [];
  ctx.deckFields = [0, 1, 2, 3].map(selectDeck);
  ctx.gamesControl = el("select", { class: "fp-games", id: "fp-games", onchange: () => {
    if (!fpHere(ctx) || fpBusy(ctx)) return;
    ctx.games = Number(ctx.gamesControl.value);
    fpInvalidate(ctx);
  } }, FP_GAMES.map(games => el("option", { value: String(games), text: `${games} pod games` })));
  ctx.gamesControl.value = String(ctx.games);
  return el("section", { class: "box fp-chooser", "aria-labelledby": "fp-choose-heading" },
    el("h2", { id: "fp-choose-heading", text: "Choose the pod" }),
    ctx.blockedNotice,
    el("div", { class: "fp-field" }, el("label", { for: "fp-lineup", text: "Lineup" }), ctx.lineupControl),
    ctx.lineupHelp, ctx.lineupInfo,
    el("div", { class: "fp-choices" }, ctx.deckFields),
    el("div", { class: "fp-field" }, el("label", { for: "fp-games", text: "How many games?" }), ctx.gamesControl),
    el("p", { class: "sub", text: "Four-player games can take considerably longer than a head-to-head test. The PC stays awake while they play." }),
    actions);
}

function fpUrl(ctx, key = ctx.key) {
  const q = new URLSearchParams();
  if (key) q.set("key", key);
  if (ctx.origin) q.set("deck", ctx.origin.id);
  return "/api/forge/pods" + (q.size ? `?${q}` : "");
}

async function showForgePods(params, token) {
  const root = el("div", { class: "fp-page" });
  clear($("#main")).append(root);
  const back = el("div", { class: "fp-back" }, crumb("#/library", routeFor("library").label));
  add(root, [back, pageHead({ title: "Four-player Commander pod" })]);
  await fpLoad(root, token, params.get("key"), null, back, params.get("deck"));
  if (token === routeToken && root.isConnected) afterRender();
}

async function fpLoad(root, token, key, origin, back = null, returnDeck = null) {
  const ctx = { root, token, profile: state.profile, address: location.hash, origin, back, returnDeck,
    screen: origin ? deckScreen : null, fixedSeat: origin ? 0 : null, savedDetail: !!key && !origin,
    key: key || null, answer: null, selected: [origin ? fpChoiceKey(origin) : "", "", "", ""], games: FP_GAMES[0],
    selectedControls: [], lineup: "", plan: null, busy: false, reading: false, uncertain: false, initialized: false, watcher: null,
    choicesSignature: null, lineupsSignature: null };
  if (ctx.key && !FP_KEY.test(ctx.key)) {
    root.append(errorBox("This pod couldn't be opened", new ApiError(404, "That link is not a pod run's address."), null,
      [origin ? fpDeckHref(origin.id) : "#/library", origin ? "Choose a pod" : "Decks"]));
    return;
  }
  ctx.refresh = matchupRefreshStatus();
  ctx.content = el("div", { class: "fp-content" });
  root.append(ctx.refresh.node, ctx.content);
  if (ctx.screen) ctx.screen.resumePod = () => {
    if (!fpHere(ctx) || !fpInAnalysis(ctx.screen)) return;
    if (ctx.key && ctx.screen.view.part === "pod") fpAddress(ctx, ctx.key);
    ctx.watcher?.refresh();
  };
  ctx.content.append(loadingBox("Loading four-player pods…"));
  await fpRead(ctx);
}

async function fpRead(ctx, trigger = null) {
  if (!fpHere(ctx) || fpBusy(ctx)) return;
  const from = trigger === document.activeElement ? trigger : null;
  ctx.reading = true;
  if (ctx.initialized) fpControls(ctx);
  if (trigger) trigger.disabled = true;
  ctx.watcher?.stop();
  const attempt = ctx.uncertain ? ctx.attempt : null;
  const current = () => fpHere(ctx);
  let requestedKey = attempt?.key || ctx.key;
  const read = key => api(fpUrl(ctx, key), { wakeHop: () => current() && (!ctx.origin || fpInAnalysis(ctx.screen)) });
  try {
    let answer;
    try {
      answer = fpReadAnswer(await read(requestedKey), requestedKey);
      if (attempt && !fpRunConfirmed(answer, attempt)) throw new Error("The run is still unconfirmed on the PC.");
    } catch (error) {
      // After an unconfirmed Start, read that exact run first. A definite missing run permits
      // a fresh read of the chooser, without repeating a write or assuming it started.
      if (!attempt || requestedKey === ctx.key || error.status !== 404 || !current()) throw error;
      requestedKey = ctx.key;
      answer = fpReadAnswer(await read(requestedKey), requestedKey);
    }
    if (!current()) return;
    ctx.uncertain = false;
    ctx.attempt = null;
    ctx.privacyRefused = false;
    if (requestedKey && requestedKey !== ctx.key) fpAddress(ctx, requestedKey);
    if (ctx.message) clear(ctx.message);
    fpAnswer(ctx, answer);
    fpWatch(ctx);
    if (!ctx.origin || fpInAnalysis(ctx.screen)) {
      fpMoveFocus(from, ctx.live.querySelector("h2") || ctx.result.querySelector("h2") || ctx.form.querySelector("h2"));
    }
  } catch (error) {
    if (!current()) return;
    if (attempt && ![403, 404].includes(error.status)) fpWriteFailure(ctx, error, { uncertain: true });
    else fpReadFailure(ctx, error);
    if (!ctx.origin || fpInAnalysis(ctx.screen)) fpMoveFocus(from, (ctx.initialized ? ctx.message : ctx.content).querySelector("button"));
  } finally {
    ctx.reading = false;
    if (current() && ctx.initialized) fpControls(ctx);
  }
}

function fpAddress(ctx, key) {
  ctx.key = key;
  if (ctx.origin) {
    const { path, params } = parseHash();
    if (path !== "deck" || !fpInAnalysis(ctx.screen) || ctx.screen.view.part === "crosscheck") return;
    ctx.screen.view.part = "pod";
    params.set("part", "pod");
    params.set("pod", key);
    ctx.address = "#/deck?" + params;
  } else {
    ctx.address = fpHref(key, ctx.returnDeck);
  }
  history.replaceState(history.state, "", ctx.address);
}

function fpWatch(ctx) {
  ctx.watcher?.stop();
  if (ctx.privacyRefused) return;
  const key = ctx.key;
  ctx.watcher = watchMatchupUpdates({ token: ctx.token, host: () => ctx.root, url: fpUrl(ctx),
    active: () => fpPlaying(ctx.answer), interval: 2000, embedded: !!ctx.origin, view: ctx.refresh,
    onFresh: answer => { if (fpHere(ctx)) fpAnswer(ctx, fpReadAnswer(answer, key)); },
    onLost: error => {
      if (!fpHere(ctx)) return;
      if ([403, 404].includes(error.status)) {
        ctx.watcher?.stop();
        fpReadFailure(ctx, error);
      }
    } });
}

function fpBack(ctx) {
  if (!ctx.back) return;
  const current = new Set((ctx.answer?.choices || []).map(deck => deck.id));
  const ids = (ctx.answer?.sides || []).map(side => side.id).filter(id => current.has(id));
  const id = ids.includes(ctx.returnDeck) ? ctx.returnDeck : ids[0];
  if (id !== ctx.backDeck) {
    ctx.backDeck = id;
    clear(ctx.back).append(id ? crumb(fpDeckHref(id), "Deck analysis") : crumb("#/library", routeFor("library").label));
  }
}

function fpAnswer(ctx, answer) {
  ctx.answer = answer;
  fpBack(ctx);
  if (!ctx.initialized) {
    ctx.initialized = true;
    const games = answer.result?.planned ?? answer.result?.games ?? answer.games ?? answer.plan?.games ?? answer.job?.total ?? answer.default_games;
    if (FP_GAMES.includes(games)) ctx.games = games;
    ctx.form = fpForm(ctx);
    ctx.live = el("div", { class: "fp-live" });
    ctx.result = el("div", { class: "fp-result" });
    ctx.history = el("div", { class: "fp-history" });
    clear(ctx.content).append(ctx.live, ctx.result, ctx.form, ctx.history);
    if (answer.sides?.length === 4) {
      ctx.lineup = answer.lineup || "";
      ctx.selected = ctx.lineup ? [fpChoiceKey(answer.sides[0]), "", "", ""] : answer.sides.map(fpChoiceKey);
      if (ctx.origin) {
        ctx.fixedSeat = Math.max(0, answer.sides.findIndex(side => side.id === ctx.origin.id));
        ctx.selected[ctx.fixedSeat] = fpChoiceKey(ctx.origin);
      }
    }
  }
  const lineups = answer.lineups || [];
  const lineupsSignature = JSON.stringify(lineups);
  if (lineupsSignature !== ctx.lineupsSignature) {
    ctx.lineupsSignature = lineupsSignature;
    if (ctx.lineup) ctx.plan = null;
    if (!ctx.savedDetail) {
      clear(ctx.lineupControl).append(el("option", { value: "", text: "Four saved Commander decks" }),
        ...lineups.map(lineup => el("option", { value: lineup.id, text: `Published precons · ${lineup.title}` })));
      if (ctx.lineup && !fpLineup(ctx)) {
        ctx.lineupControl.append(el("option", { value: ctx.lineup, disabled: true, text: "Saved lineup unavailable" }));
      } else if (!lineups.length) {
        ctx.lineupControl.append(el("option", { disabled: true, text: "Published precon lineup unavailable" }));
      }
      ctx.lineupControl.value = ctx.lineup;
      fpPaintLineup(ctx);
    }
  }
  const choices = answer.choices || [];
  const signature = JSON.stringify(choices);
  if (signature !== ctx.choicesSignature) {
    ctx.choicesSignature = signature;
    ctx.plan = null;
    ctx.selectedControls.forEach((select, i) => {
      clear(select).append(el("option", { value: "", text: "Choose a Commander deck…" }),
        ...choices.map(deck => {
          const title = deck.version === "owned" ? `${deck.title} (${listName(deck.version)})` : deck.title;
          const bracket = deck.target_bracket == null ? "target bracket not set" : `target bracket ${deck.target_bracket}`;
          return el("option", { value: fpChoiceKey(deck), text: `${title} · ${bracket}${deck.public ? " · Public" : ""}` });
        }));
      if (ctx.origin && i === ctx.fixedSeat) ctx.selected[i] = fpChoiceKey(ctx.origin);
      if (!choices.some(deck => fpChoiceKey(deck) === ctx.selected[i])) ctx.selected[i] = "";
      select.value = ctx.selected[i];
    });
  }
  replaceMatchupContent(ctx.live, () => {
    clear(ctx.live);
    if (fpPlaying(answer)) ctx.live.append(fpLivePart(ctx, answer));
    if (!ctx.key && answer.running?.length) ctx.live.append(fpRunningPart(answer.running, ctx.origin?.id));
    if (answer.notice && (!answer.result || fpPlaying(answer))) ctx.live.append(el("p", { class: "note", text: answer.notice }));
    if (answer.error) ctx.live.append(markedBox("crit", "h2", "The last run did not finish", el("p", { text: answer.error })));
  });
  replaceMatchupContent(ctx.result, () => add(clear(ctx.result), [fpResultPart(answer)]));
  replaceMatchupContent(ctx.history, () => add(clear(ctx.history), [fpHistoryPart(answer, ctx.origin?.id)]));
  if (ctx.savedDetail) {
    const saved = answer.result;
    const remaining = answer.plan?.remaining ?? saved?.remaining ?? (ctx.games - (saved?.completed ?? saved?.summary?.pods));
    const canCheck = !saved && FP_GAMES.includes(answer.games) && ["stopped", "error"].includes(answer.status);
    ctx.form.hidden = fpPlaying(answer) || (!canCheck && (!Number.isInteger(remaining) || remaining <= 0));
  }
  fpControls(ctx);
}

function fpBody(ctx) {
  const body = { decks: fpChosen(ctx).map(deck => ({ id: deck.id, version: deck.version || "target" })), games: ctx.games };
  if (ctx.lineup) body.lineup = ctx.lineup;
  return body;
}

function fpPreconSource(deck) {
  if (!deck.source_name) return null;
  if (!/^https:\/\//.test(deck.source_url || "")) return deck.source_name;
  return el("a", { href: deck.source_url, target: "_blank", rel: "noopener noreferrer",
    text: `${deck.source_name} list`, "aria-label": `${deck.source_name} list for ${deck.title}` });
}

function fpLineupDeck(deck) {
  const source = fpPreconSource(deck);
  return el("li", {}, deck.title, source ? [" · ", source] : null);
}

function fpReadFailure(ctx, error) {
  ctx.plan = null;
  ctx.answer = null;
  ctx.initialized = false;
  ctx.selectedControls = [];
  ctx.choicesSignature = null;
  ctx.lineupsSignature = null;
  if ([403, 404].includes(error.status)) {
    // Do not retain a no-longer-visible deck's title, options or reviewed result.
    ctx.privacyRefused = true;
    ctx.selected = ["", "", "", ""];
    ctx.lineup = "";
    ctx.attempt = null;
    ctx.uncertain = false;
  }
  fpBack(ctx);
  const failure = loadFailed("Four-player pods", error, () => fpRead(ctx, failure.querySelector("button")));
  clear(ctx.content).append(failure);
}

function fpWriteFailure(ctx, error, { uncertain = false, stopping = false } = {}) {
  ctx.plan = null;
  ctx.uncertain = uncertain;
  if ([403, 404].includes(error.status)) {
    ctx.watcher?.stop();
    fpReadFailure(ctx, error);
    return;
  }
  const detail = uncertain ? "The PC did not confirm whether the run started. Refresh before starting again. Your choices are kept."
    : stopping ? "Refresh to check the current run before trying to stop it again."
    : "Your choices are kept. Check this pod again before starting.";
  clear(ctx.message).append(el("p", { class: "note note-crit", text: error.message || "The PC could not complete this request." }),
    el("p", { class: "sub", text: detail }),
    el("button", { type: "button", class: "btn", text: "Refresh", onclick: (event) => fpRead(ctx, event.currentTarget) }));
}

async function fpCheck(ctx) {
  if (!fpHere(ctx) || fpBusy(ctx) || fpChoiceProblem(ctx) || fpPlaying(ctx.answer) || ctx.uncertain) return;
  const signature = fpSignature(ctx), body = fpBody(ctx);
  const expected = [...body.decks, ...(fpLineup(ctx)?.precons || [])];
  const from = document.activeElement === ctx.check ? ctx.check : null;
  ctx.screen?.rememberTestPart?.("pod");
  ctx.busy = true;
  ctx.watcher?.hold();
  clear(ctx.message).append(loadingBox("Checking this pod…", { small: true }));
  fpControls(ctx);
  try {
    const answer = await apiWrite("/api/forge/pods/plan", body);
    if (!fpHere(ctx) || signature !== fpSignature(ctx)) return;
    const { completed, remaining, estimated_seconds: estimate } = fpReviewPlan(answer, body, expected);
    if (ctx.savedDetail && answer.key !== ctx.key) throw new Error(
      "The saved lists or Forge engine have changed. Open Deck analysis to choose a new pod.");
    fpAnswer(ctx, answer);
    if (signature !== fpSignature(ctx) || fpChoiceProblem(ctx)) {
      throw new Error("The available decks changed. Choose the pod and check it again.");
    }
    ctx.plan = { key: answer.key, signature, remaining, sides: answer.sides };
    clear(ctx.message);
    clear(ctx.review).append(el("h3", { text: remaining === 0 ? "This sample is complete" : "Ready to start" }),
      el("ul", {}, answer.sides.map(fpLineupDeck)),
      el("p", { text: remaining === 0 ? `All ${ctx.games} planned pod games are already saved. No new games are needed.`
        : completed > 0 ? `${completed} of ${ctx.games} planned pod games are already saved. Start resumes the ${remaining} remaining games, keeping completed games and rotating seats between batches.`
        : `${ctx.games} pod games, with seats rotated between batches. No games have started.` }));
    if (remaining > 0 && fpFinite(estimate) && estimate > 0) {
      ctx.review.append(el("p", { class: "sub",
        text: `About ${durationWords(estimate)} for ${plural(remaining, "remaining game")} with one Forge worker. Timing varies.` }));
    }
  } catch (error) {
    if (fpHere(ctx)) fpWriteFailure(ctx, error);
  } finally {
    if (fpHere(ctx)) {
      ctx.busy = false;
      if (ctx.initialized) fpControls(ctx);
      ctx.watcher?.release();
      if (!ctx.origin || fpInAnalysis(ctx.screen)) fpMoveFocus(from, ctx.initialized
        ? ctx.review.querySelector("h3") || ctx.message.querySelector("button") : ctx.content.querySelector("button"));
    }
  }
}

async function fpStart(ctx) {
  if (!fpHere(ctx) || fpBusy(ctx) || fpStartProblem(ctx)) return;
  const body = { ...fpBody(ctx), expected_key: ctx.plan.key };
  const from = document.activeElement === ctx.start ? ctx.start : null;
  const attempt = { key: body.expected_key, lineup: body.lineup || "", games: body.games, sides: ctx.plan.sides };
  ctx.screen?.rememberTestPart?.("pod");
  ctx.busy = true;
  ctx.attempt = attempt;
  ctx.watcher?.hold();
  clear(ctx.message).append(loadingBox("Starting this pod…", { small: true }));
  fpControls(ctx);
  try {
    const answer = await apiWrite("/api/forge/pods/run", body);
    if (!fpHere(ctx)) return;
    if (!fpRunConfirmed(answer, attempt)) throw new Error("The PC did not confirm the requested pod run.");
    ctx.plan = null;
    ctx.attempt = null;
    fpAddress(ctx, attempt.key);
    clear(ctx.message);
    fpAnswer(ctx, answer);
    if (typeof syncRunsPill === "function") syncRunsPill(true);
  } catch (error) {
    if (fpHere(ctx)) fpWriteFailure(ctx, error, { uncertain: !error.status || error.status >= 500 });
  } finally {
    if (fpHere(ctx)) {
      ctx.busy = false;
      if (ctx.initialized) fpControls(ctx);
      fpWatch(ctx);
      if (!ctx.origin || fpInAnalysis(ctx.screen)) fpMoveFocus(from, ctx.initialized
        ? ctx.message.querySelector("button") || ctx.live.querySelector("h2") || ctx.result.querySelector("h2")
        : ctx.content.querySelector("button"));
    }
  }
}

function fpLivePart(ctx, answer) {
  const job = answer.job || {}, total = job.total || answer.plan?.games || 0, done = job.done || 0;
  const waiting = answer.status === "queued";
  const bar = progressBar("Pod games completed");
  bar.set(total ? done / total : 0);
  const node = el("section", { class: "box", "aria-labelledby": "fp-live-heading" },
    el("h2", { id: "fp-live-heading", text: waiting ? "Waiting to play" : "Playing this pod" }),
    el("p", { text: waiting && job.ahead > 0 ? `${plural(job.ahead, "run")} ahead of this pod.`
      : `${thousands(done)} of ${thousands(total)} pod games completed.` }), bar.node);
  if (job.may_stop && answer.key) node.append(el("button", { type: "button", class: "btn btn-danger", text: "Stop",
    "data-refresh-key": "fp-stop", disabled: fpBusy(ctx), onclick: (event) => fpStop(ctx, answer.key, event.currentTarget) }));
  return node;
}

function fpRunningPart(running, deck) {
  const visible = running.filter(run => !run.hidden && FP_KEY.test((run.key || "").replace(/^pods:/, "")));
  if (!visible.length) return el("div");
  return el("section", { class: "box", "aria-labelledby": "fp-running-heading" },
    el("h2", { id: "fp-running-heading", text: "Pods playing now" }),
    el("ul", { class: "mu-list" }, visible.map(run => el("li", {},
      el("a", { class: "mu-row", href: fpHref(run.key.replace(/^pods:/, ""), deck) },
        rowNames({ title: run.title || "Four-player Commander pod" }, null, false),
        el("span", { class: "sub", text: run.status === "queued" ? "Waiting to play"
          : `${thousands(run.done || 0)} of ${thousands(run.total || 0)} pod games completed` }))))));
}

async function fpStop(ctx, key, trigger) {
  if (!fpHere(ctx) || fpBusy(ctx) || ctx.questionPending || !fpPlaying(ctx.answer) || !ctx.answer.job?.may_stop || ctx.answer.key !== key) return;
  const original = ctx.answer.job, handle = original.stop_handle;
  const from = document.activeElement === trigger ? trigger : null;
  ctx.questionPending = true;
  const question = await ask("Stop this pod run?", ["Every completed pod game is kept."],
    [{ value: "stop", text: "Stop it", kind: "danger" }, { value: "keep", text: "Keep playing", kind: "primary" }]);
  ctx.questionPending = false;
  if (!fpHere(ctx) || fpBusy(ctx)) return;
  if (!ctx.origin || fpInAnalysis(ctx.screen)) {
    fpMoveFocus(from, ctx.live.querySelector('[data-refresh-key="fp-stop"]') || ctx.result.querySelector("h2"));
  }
  if (question !== "stop") return;
  const active = ctx.answer?.job;
  if (!fpPlaying(ctx.answer) || ctx.answer.key !== key || (handle ? active?.stop_handle !== handle : active !== original)) {
    toast("This pod run changed while you were confirming. Check its current progress before stopping.");
    return;
  }
  if (!active?.may_stop) return;
  ctx.busy = true;
  ctx.watcher?.hold();
  fpControls(ctx);
  try {
    const answer = await apiWrite("/api/forge/pods/stop", { key, ...(handle ? { stop_handle: handle } : {}) });
    if (!fpHere(ctx)) return;
    fpAnswer(ctx, fpReadAnswer(answer, key));
    clear(ctx.message);
    if (typeof syncRunsPill === "function") syncRunsPill(true);
  } catch (error) {
    if (fpHere(ctx)) fpWriteFailure(ctx, error, { stopping: true });
  } finally {
    if (fpHere(ctx)) {
      ctx.busy = false;
      if (ctx.initialized) fpControls(ctx);
      ctx.watcher?.release();
      if (!ctx.origin || fpInAnalysis(ctx.screen)) fpMoveFocus(from, ctx.initialized
        ? ctx.message.querySelector("button") || ctx.live.querySelector('[data-refresh-key="fp-stop"]') || ctx.result.querySelector("h2")
        : ctx.content.querySelector("button"));
    }
  }
}

function fpFinite(value) { return typeof value === "number" && Number.isFinite(value); }

function fpSeatBreakdown(deck, seats) {
  if (!deck || !seats) return null;
  return el("section", { class: "fp-seat-results", "aria-labelledby": "fp-seats-heading" },
    el("h3", { id: "fp-seats-heading", text: `${deck.title} by seat` }),
    el("ul", {}, [1, 2, 3, 4].map(seat => {
      const row = seats[seat];
      const words = row?.pods ? `${plural(row.wins, "win")} in ${plural(row.pods, "counted pod")}`
        : "no counted pod games";
      return el("li", { text: metaWords(`Seat ${seat}`, words) });
    })));
}

/** Each pod row uses the same 0–100% scale, with a mark at the four-deck equal share. */
function fpShareRow(title, row, counted) {
  const rate = row.rate, range = row.range;
  const known = counted > 0 && fpFinite(rate) && rate >= 0 && rate <= 1;
  const interval = known && Array.isArray(range) && range.length === 2 && range.every(fpFinite) &&
    range[0] >= 0 && range[0] <= range[1] && range[1] <= 1;
  return el("li", { class: "fp-share" },
    el("div", { class: "fp-share-head" }, el("h3", { text: title }),
      el("strong", { class: "fp-share-value" }, known ? simNumbers(`${simPoints(rate)}%`) : "Share unavailable")),
    known ? el("div", { class: "fp-share-stats" },
      el("span", { class: "fp-share-plot", "aria-hidden": "true" },
        interval ? el("span", { class: "range-band",
          style: `left: ${rangePct(range[0])}; width: ${rangePct(range[1] - range[0])}` }) : null,
        el("span", { class: "range-point", style: `left: ${rangePct(rate)}` })),
      el("span", { class: "sub" }, interval
        ? simNumbers(`Range ${simPoints(range[0])}–${simPoints(range[1])}%`) : "Range unavailable")) : null);
}

function fpResultPart(answer) {
  const result = answer?.result;
  if (!result) return null;
  const summary = result.summary || result;
  const counted = summary.counted;
  const sides = result.sides || answer.sides || result.decks || [];
  const byDeck = summary.by_deck;
  const rows = Array.isArray(byDeck) ? byDeck : byDeck && typeof byDeck === "object"
    ? sides.map(side => ({ ...byDeck[side.id], ...side })) : result.decks || [];
  const planned = result.planned ?? result.games, completed = result.completed ?? summary.pods;
  const hasTotal = Number.isInteger(planned) && planned > 0 && Number.isInteger(completed) && completed >= 0;
  const hasCount = Number.isInteger(counted) && counted >= 0;
  const interrupted = ["stopped", "failed", "error", "interrupted"].includes(result.state);
  const progress = metaWords(interrupted ? (result.state === "stopped" ? "Stopped" : "Run incomplete") : null,
    hasTotal ? `${thousands(completed)} of ${thousands(planned)} games completed` : null,
    hasCount && (!hasTotal || counted !== completed) ? `${thousands(counted)} counted` : null);
  const section = el("section", { class: "box fp-results", "aria-labelledby": "fp-results-heading" },
    el("h2", { id: "fp-results-heading", text: "Pod win shares" }),
    progress ? el("p", { class: "sub fp-completion", text: progress }) : null);
  const details = el("details", { class: "more fp-result-details" }, el("summary", { text: "Result details" }),
    el("p", { text: "Forge simulation · 4-player Commander · Default AI" }));
  if (hasTotal) {
    const remaining = Number.isInteger(result.remaining) ? result.remaining : Math.max(0, planned - completed);
    details.append(el("p", { text: `${plural(remaining, "planned game")} remaining.` }));
  }
  const notice = answer.notice && !fpPlaying(answer) ? el("p", { class: "note", text: answer.notice }) : null;
  if (interrupted && !notice) details.append(el("p", { text: "Completed games are kept. Remaining games have no result." }));
  const qualification = result.lineup || answer.lineup ? el("p", { class: "sub", text: FP_PRECON_QUALIFICATION }) : null;
  if (!hasCount || rows.length !== 4) {
    add(section, [el("p", { text: "This saved result does not have complete win-share statistics." }), notice, qualification, details]);
    return section;
  }
  const shares = el("ul", { class: "fp-shares", role: "list", "aria-label": "Win share by deck" });
  const lists = el("ul");
  let hasPlot = false;
  for (const [index, row] of rows.entries()) {
    const side = sides.find(deck => deck.id === row.id) || sides[index] || row;
    const title = side.title || row.title || `Deck ${index + 1}`;
    const item = fpShareRow(title, row, counted);
    if (item.querySelector(".fp-share-plot")) hasPlot = true;
    shares.append(item);
    const list = side.version === "owned" ? listName("owned") : side.version === "target" ? "Saved list" : "List version unavailable";
    const reference = FP_KEY.test(side.card_sha || "") ? `List ID ${side.card_sha.slice(0, 8)}` : null;
    const wins = Number.isInteger(row.wins) && row.wins >= 0
      ? `${plural(row.wins, "win")} in ${thousands(counted)} counted pods` : "Wins not recorded";
    lists.append(el("li", {}, el("strong", { text: title }), " · ", fpPreconSource(side) || list,
      ` · ${metaWords(reference, wins)}`));
  }
  const axis = hasPlot ? el("div", { class: "fp-share-axis", "aria-hidden": "true" },
    el("span", { class: "fp-axis-scale" },
      el("span", { class: "fp-axis-start", text: "0%" }),
      el("span", { class: "fp-axis-equal", text: "25%" }),
      el("span", { class: "fp-axis-end", text: "100%" })),
    el("span", { class: "fp-axis-spacer" })) : null;
  details.append(el("p", { text: "The dashed mark shows a 25% equal share. Bands show 95% Wilson intervals on a 0–100% scale." }));
  const outcomes = metaWords(
    plural(counted, "counted pod game"),
    Number.isInteger(summary.draws) ? `${plural(summary.draws, "draw")} included` : null,
    Number.isInteger(summary.clock_stops) ? `${plural(summary.clock_stops, "clock stop")} excluded` : null,
    Number.isInteger(summary.failed_batches) ? plural(summary.failed_batches, "failed batch", "failed batches") : null);
  add(details, [outcomes ? el("p", { text: outcomes }) : null, lists,
    answer.lineup || result.lineup ? fpSeatBreakdown(sides[0], byDeck?.[sides[0]?.id]?.by_seat) : null,
    el("p", { class: "sub", text: "These are statistics only. After a Forge AI decision times out, individual games cannot be replayed exactly." })]);
  add(section, [shares, axis, notice, qualification, details]);
  return section;
}

function fpHistoryPart(answer, deck) {
  const results = (answer.results || []).filter(result => FP_KEY.test(result.key || ""));
  if (!results.length) return !answer.key && Array.isArray(answer.results)
    ? emptyBox("No saved pod runs yet.") : null;
  return el("section", { class: "fp-history-list", "aria-labelledby": "fp-history-heading" },
    el("h2", { id: "fp-history-heading", text: "Saved pod runs" }),
    el("ul", { class: "mu-list" }, results.map(result => el("li", {},
      el("a", { class: "mu-row", href: fpHref(result.key, deck) },
        rowNames({ title: (result.sides || result.decks || []).map(deck => deck.title).filter(Boolean).join(" · ") || "Four-player pod" }, null, false),
        el("span", { class: "sub", text: `${thousands(result.summary?.counted || 0)} counted pod games` }))))));
}
