/* "Commanders we could build" (E9-S28, lib/api/commander_candidates.py):
 * the space's free legendary creatures (and other cards that may be a commander) ranked by how much of a
 * Commander deck the rest of the free pool covers in each one's colours, counted by the Command Zone
 * template's role targets (ramp, card advantage, targeted and mass disruption), best first. Opening one shows
 * its coverage and the next step. Open Available cards by role to ask for card names and counts
 * (GET /api/commanders/candidate). It also offers New deck from it (the new-deck editor with it as the commander, in this
 * space, for a viewer who may add decks there) and See EDHREC ideas (deck-edhrec.js's sheet, asked for
 * this commander and space only when opened). E9-S28's third slice: pairs of commanders (partners, a
 * commander and its Background, and the other pairings the Commander checks know) rank with the single
 * candidates by the same figure, opened as one with both commanders; and a commander every copy of which a
 * built deck or a product kept intact holds is listed apart, after the free ones, naming the deck holding it
 * (the server's words: a deck the viewer may not see is "one of the home decks"). Nothing here changes
 * anything. */
"use strict";

/** Open the ranking for the Collection page's space (any viewer the page loaded for: it sees the inventory). */
function openCommanderCandidates(cv) {
  if (!colActive(cv) || cv.busy) return null;
  const sheet = colOpenSheet("Commanders we could build", { wide: true });
  return commanderCandidatesSheet(cv.space, sheet, () => colActive(cv));
}

function commanderCandidatesSheet(space, sheet, here, onChoose = null) {
  const whose = colWhose(space);
  const ctx = { space, sheet, here, onChoose, whose, seq: 0, detail: null,
    profile: state.profile, token: routeToken, composing: false };
  ctx.intro = el("p", { class: "sub", text: `Role coverage uses ${whose} and expected deliveries.` });
  ctx.input = el("input", { type: "search", class: "search-input", maxlength: 150, autocomplete: "off",
    "aria-label": "Find a commander by name", placeholder: "Find a commander by name" });
  ctx.search = el("form", { class: "actions", role: "search" }, ctx.input,
    el("button", { type: "submit", class: "btn", text: "Find commander" }));
  const queue = () => {
    if (!candidatesHere(ctx) || ctx.detail) return;
    stopCandidateRead(ctx);
    ctx.ranking = null;
    clear(ctx.area);
    clear(ctx.message);
    if (!ctx.composing) ctx.timer = setTimeout(() => rankCandidates(ctx), 250);
  };
  ctx.input.addEventListener("compositionstart", () => { ctx.composing = true; queue(); });
  ctx.input.addEventListener("compositionend", () => { ctx.composing = false; queue(); });
  ctx.input.addEventListener("input", event => {
    if (!event.isComposing) queue();
  });
  ctx.search.addEventListener("submit", event => {
    event.preventDefault();
    rankCandidates(ctx);
  });
  sheet.dialog.addEventListener("close", () => stopCandidateRead(ctx));
  ctx.message = el("div", { class: "col-sheet-message", role: "status", "aria-live": "polite" });
  ctx.area = el("div", { class: "ccand-area" });
  ctx.back = { text: "← Back to the ranking", value: "back", onclick: () => backToCandidates(ctx) };
  sheet.heading.setAttribute("tabindex", "-1");
  add(sheet.body, [ctx.intro, ctx.search, ctx.message, ctx.area]);
  sheetActions(sheet, [{ text: "Close", value: "close", onclick: () => sheet.close() }]);
  sheet.heading.focus({ preventScroll: true });
  rankCandidates(ctx);
  return ctx;
}

function candidatesHere(ctx) {
  return ctx.profile === state.profile && ctx.token === routeToken && seesInventory(ctx.space) && ctx.here()
    && !ctx.sheet.closed && ctx.sheet.dialog.isConnected && ctx.sheet.dialog.getAttribute("open") !== null;
}

function stopCandidateRead(ctx) {
  clearTimeout(ctx.timer);
  ctx.timer = null;
  ctx.request?.abort();
  ctx.request = null;
  return ++ctx.seq;
}

async function requestCandidates(ctx, path, show, fail) {
  const seq = stopCandidateRead(ctx);
  const request = ctx.request = new AbortController();
  const here = () => seq === ctx.seq && candidatesHere(ctx);
  try {
    const answer = await api(path, { signal: request.signal, wakeHop: false });
    if (here()) show(answer);
  } catch (error) {
    if (here()) fail(error);
  } finally {
    if (ctx.request === request) ctx.request = null;
  }
}

async function rankCandidates(ctx) {
  if (!candidatesHere(ctx) || ctx.detail || ctx.composing) return;
  ctx.ranking = null;
  clear(ctx.area);
  clear(ctx.message).append(loadingBox("Ranking commanders…"));
  const params = new URLSearchParams();
  if (ctx.space !== HOME_SPACE) params.set("space", ctx.space);
  ctx.query = (ctx.input.value || "").trim();
  if (ctx.query) params.set("q", ctx.query);
  await requestCandidates(ctx, `/api/commanders/candidates?${params}`, answer => {
    if (answer?.space !== ctx.space || !Array.isArray(answer.candidates) ||
        (answer.held != null && !Array.isArray(answer.held))) {
      throw new ApiError(0, "The server didn't return this collection's commander ranking.");
    }
    ctx.ranking = answer;
    clear(ctx.message);
    drawCandidates(ctx, answer);
  }, error => clear(ctx.message).append(loadFailed("The commander ranking", error, () => {
    if (!candidatesHere(ctx)) return;
    ctx.input.focus();
    rankCandidates(ctx);
  })));
}

/** "75% of the role targets · 30 of 40", with a meter. */
function candidateShare(c, ranking) {
  if (ranking?.tags_available === false) return el("span", { class: "pcov-share-words", text: "Role coverage unavailable" });
  const pct = Math.round((c.share || 0) * 100);
  return el("span", { class: "pcov-share" },
    el("span", { class: "pcov-share-words", text: `${pct}% of the role targets · ${num(c.covered)} of ${num(c.of)}` }),
    el("span", { class: "meter", "aria-hidden": "true" }, el("span", { style: `width: ${pct}%` })));
}

function candidateShort(c) {
  return c.short && c.short.length ? `Short of ${c.short.join(", ").toLowerCase()}` : "Every counted role at its target";
}

/** The template's source line: its title, episode date and when its figures were checked. */
function candidateSource(source) {
  if (!source) return null;
  return el("p", { class: "result-count" }, "Role targets: ",
    el("a", { href: source.url, target: "_blank", rel: "noopener", text: source.title }),
    ` (${source.episode_date}; figures checked ${source.checked}). Basic lands fill the lands, so lands don't count towards the share.`);
}

/** The decks holding a held candidate, in the server's words: "Elf Stompy and one of the home decks". */
function candidateHolders(c) {
  const decks = (c.held_by || []).map(h => h.title);
  return decks.length ? `in ${decks.join(" and ")}` : "held";
}

/** One row of the ranking (or of the held list): a button opening it. */
function candidatePick(ctx, c) {
  const pair = c.kind === "pair";
  const words = [plural(c.cards, "other covered card"), plural(c.lands, "non-basic land"),
    pair ? `together by ${c.pairing}` : c.partner && c.partner.length ? `has ${c.partner.join(", ")}` : null,
    c.colour_choice ? "Pregame colour choice" : null,
    c.kind === "held" ? candidateHolders(c) : candidateFaces(c)
      .map(f => `${pair ? f.name + ": " : ""}${candidateStock(f, ctx.ranking?.inventory_stale)}`).join(" · ")];
  return el("li", { class: pair ? "ccand-pair" : c.kind === "held" ? "ccand-held" : null },
    el("button", { type: "button", class: "pcov-pick", onclick: event => {
      if (ctx.area.contains(event.currentTarget)) openCandidate(ctx, c, event.currentTarget);
    } },
      el("span", { class: "pcov-pick-words" }, el("strong", {}, c.name, " ", colourPips(c.colours || [])),
        el("small", { text: words.filter(Boolean).join(" · ") })),
      candidateShare(c, ctx.ranking),
      ctx.ranking?.tags_available === false ? null : el("small", { class: "pcov-missing", text: candidateShort(c) })));
}

/** What the pair caps left out, or null. */
function candidatePairsNote(pairs) {
  if (!pairs || (!pairs.left_out && !pairs.untried)) return null;
  return el("p", { class: "result-count", text: [
    pairs.left_out ? `${plural(pairs.left_out, "more pair")} of the ${num(pairs.found)} found aren't listed.` : null,
    pairs.untried ? `${plural(pairs.untried, "card")} that may pair weren't tried as one of a pair, to keep this quick.` : null,
  ].filter(Boolean).join(" ") });
}

function drawCandidates(ctx, answer) {
  const list = answer.candidates || [];
  const held = answer.held || [];
  const rankingNotes = [candidatePairsNote(answer.pairs), candidateSource(answer.source)].filter(Boolean);
  add(clear(ctx.area), [
    candidateCoverageNotice(answer),
    answer.tags_available === false ? el("p", { class: "box box-warn",
      text: "Role tags are unavailable in the card data. Update the card data on the PC to check the role targets." }) : null,
    list.length ? el("ol", { class: "pcov-list" }, list.map((c) => candidatePick(ctx, c)))
      : emptyBox(ctx.query ? `No available commander matches “${ctx.query}”.`
        : `No card that may be a commander has a copy free in ${ctx.whose}.`, null, { live: true }),
    answer.total > list.length ? el("p", { class: "result-count",
      text: ctx.query ? `Showing ${num(list.length)} of ${num(answer.total)} matches.` : `The best ${num(list.length)} of ${num(answer.total)}.` }) : null,
    held.length ? el("section", { class: "ccand-held-list" },
      el("h3", { text: "Held in decks or products" }),
      el("p", { class: "sub", text: "To use one of these commanders, review where its copies are held." }),
      el("ol", { class: "pcov-list" }, held.map((c) => candidatePick(ctx, c))),
      answer.held_total > held.length ? el("p", { class: "result-count", text: `${num(held.length)} of ${num(answer.held_total)} held.` }) : null) : null,
    rankingNotes.length ? el("details", { class: "more" }, el("summary", { text: "About this ranking" }), rankingNotes) : null]);
}

function candidateCoverageNotice(answer) {
  if (answer?.inventory_stale) return el("p", { class: "box box-warn",
    text: "Last recorded collection counts. Current coverage couldn't be checked." });
  if (answer?.collection_incomplete) return el("p", { class: "box box-warn",
    text: "Collection coverage is incomplete. Treat the counts as estimates." });
  return null;
}

function backToCandidates(ctx) {
  if (!candidatesHere(ctx) || !ctx.detail) return;
  stopCandidateRead(ctx);
  ctx.detail = null;
  ctx.intro.hidden = false;
  ctx.search.hidden = false;
  ctx.sheet.heading.textContent = "Commanders we could build";
  sheetActions(ctx.sheet, [{ text: "Close", value: "close", onclick: () => ctx.sheet.close() }]);
  if (ctx.rankingNodes) ctx.area.replaceChildren(...ctx.rankingNodes);
  else rankCandidates(ctx);
  (ctx.rankingResult?.isConnected ? ctx.rankingResult : ctx.input).focus({ preventScroll: true });
  ctx.sheet.body.scrollTop = ctx.rankingScroll || 0;
  ctx.rankingNodes = null;
  ctx.rankingResult = null;
}

/** "#/new?kind=commander&commander=…" in the candidate's space, or null when the viewer may not add decks there. */
function candidateNewDeckHref(ctx, c) {
  if (!createTargets().some((t) => t.space === ctx.space)) return null;
  const names = c.names || [c.name];
  const params = new URLSearchParams({ kind: "commander", commander: names[0] });
  if (names[1]) params.set("partner", names[1]);
  if (ctx.space !== HOME_SPACE) params.set("space", ctx.space);
  return `#/new?${params}`;
}

function candidateFaces(c) { return c.faces || [c]; }

function candidateStock(face, stale = false) {
  const words = [];
  if (face.free > 0) words.push(`${num(face.free)} ${stale ? "recorded free" : "free now"}`);
  if (face.incoming > 0) words.push(face.free > 0 ? `${num(face.incoming)} on the way` : `On the way (${num(face.incoming)})`);
  return words.join(" · ") || (stale ? "None recorded free" : "None free now");
}

function candidateStart(ctx, c) {
  const href = candidateNewDeckHref(ctx, c);
  if (!href) return null;
  const here = event => candidatesHere(ctx) && ctx.detail === c && ctx.area.contains(event.currentTarget)
    && createTargets().some(target => target.space === ctx.space);
  return ctx.onChoose ? el("button", { type: "button", class: "btn btn-primary",
      text: c.kind === "pair" ? "Use as commanders" : "Use as commander",
      onclick: event => { if (here(event)) ctx.onChoose(c); } })
    : el("a", { class: "btn btn-primary", href, text: "New deck from it",
      onclick: event => { if (!here(event)) event.preventDefault(); } });
}

function candidateIdeas(ctx, c) {
  return el("button", { type: "button", class: "btn btn-quiet", text: "See EDHREC ideas…",
    onclick: event => {
      if (!candidatesHere(ctx) || ctx.detail !== c || !ctx.area.contains(event.currentTarget)) return;
      const [commander, commander2 = null] = c.names || [c.name];
      openEdhrecSheet(null, { commander, commander2, space: ctx.space });
    } });
}

/** The candidate's free cards by name, asked once it's opened. */
async function loadCandidateCards(ctx, c) {
  if (!candidatesHere(ctx) || ctx.detail !== c) return;
  clear(ctx.cards).append(loadingBox("Finding its covered cards…"));
  const names = c.names || [c.name];
  const params = new URLSearchParams({ name: names[0] });
  if (names[1]) params.set("partner", names[1]);
  if (ctx.space !== HOME_SPACE) params.set("space", ctx.space);
  await requestCandidates(ctx, `/api/commanders/candidate?${params}`, answer => {
    if (answer?.space !== ctx.space || !Array.isArray(answer.categories) ||
        (Array.isArray(answer.names)
          ? answer.names.length !== names.length || answer.names.some((name, i) => name !== names[i])
          : answer.name !== names.join(" and "))) {
      throw new ApiError(0, "The server didn't return this commander's card options.");
    }
    drawCandidateCards(ctx, answer);
  }, error => clear(ctx.cards).append(loadFailed("Its card options", error, () => {
    if (!candidatesHere(ctx) || ctx.detail !== c) return;
    ctx.area.querySelector(".ccand-card-options")?.querySelector("summary")?.focus();
    loadCandidateCards(ctx, c);
  })));
}

/** One list of free cards: a heading with its count (and target), the cards, and how many more aren't listed. */
function candidateCardGroup(heading, rows, more, words, stale) {
  return el("section", { class: "ccand-group" }, el("h3", {}, heading, " ", el("small", { class: "sub", text: words })),
    rows.length ? el("div", {}, rows.map((r) => cardRow(r.card || null, { name: r.name, caption: r.name,
      meta: candidateStock(r, stale), viewerGroup: "commander-candidate" })))
      : el("p", { class: "sub", text: "No cards listed for this group." }),
    more ? el("p", { class: "result-count", text: `${plural(more, "more card")} not listed.` }) : null);
}

function drawCandidateCards(ctx, answer) {
  const stale = answer.inventory_stale;
  const tagsAvailable = answer.tags_available ?? ctx.ranking?.tags_available;
  const groups = answer.categories.map(p => {
    let words;
    if (!p.in_coverage) words = `${plural(p.count, "covered non-basic land")}. Basics fill the rest.`;
    else if (tagsAvailable === false || p.count == null) words = "Role coverage unavailable";
    else words = `${num(p.count)} of ${num(p.target)}${p.short ? `, ${num(p.target - p.count)} short` : ""}`;
    return candidateCardGroup(p.label, p.cards || [], p.more, words, stale);
  });
  const others = answer.others || { cards: [], more: 0, count: 0 };
  add(clear(ctx.cards), [
    candidateCoverageNotice(answer),
    el("p", { class: "sub", text: "Coverage includes recorded free copies and incoming copies. A card in two categories appears in both." }),
    answer.colour_choice ? el("p", { class: "sub", text: "Your pregame colour choice may change which cards fit." }) : null,
    groups,
    candidateCardGroup("Other covered cards", others.cards || [], others.more,
      `${num(others.count || 0)} for the deck's plan or for other roles`, stale)]);
}

/** One candidate: its card, each template category's free cards beside its target, and what else fits. */
function openCandidate(ctx, c, result = null) {
  if (!candidatesHere(ctx) || ctx.detail) return;
  stopCandidateRead(ctx);
  ctx.rankingScroll = ctx.sheet.body.scrollTop;
  ctx.rankingNodes = [...ctx.area.children];
  ctx.rankingResult = result;
  ctx.detail = c;
  ctx.intro.hidden = true;
  ctx.search.hidden = true;
  ctx.sheet.heading.textContent = c.name;
  clear(ctx.message);
  const tagsKnown = ctx.ranking?.tags_available !== false;
  const numbersKnown = p => p.count != null && (tagsKnown || !p.in_coverage);
  const rows = (c.categories || []).map((p) => el("tr", { class: tagsKnown && p.short ? "ccand-short" : null },
    el("th", { scope: "row", text: p.label }),
    el("td", { class: "num", text: `${p.about ? "about " : ""}${num(p.target)}` }),
    el("td", { class: "num", text: numbersKnown(p) ? num(p.count) : "Not counted" }),
    el("td", { text: numbersKnown(p) ? p.short ? "Short" : p.in_coverage ? "At target" : "Basics fill the rest" : "" })));
  let asked = false;
  ctx.cards = el("div", { class: "ccand-cards" });
  const options = candidateStart(ctx, c);
  const cards = el("details", { class: "more ccand-card-options", ontoggle: event => {
    if (asked || !event.currentTarget.open || ctx.detail !== c || !candidatesHere(ctx)) return;
    asked = true;
    loadCandidateCards(ctx, c);
  } }, el("summary", { text: "Available cards by role" }), ctx.cards);
  add(clear(ctx.area), [
    candidateCoverageNotice(ctx.ranking),
    el("div", { class: "ccand-head" },
      el("div", { class: "ccand-words" },
        el("p", { class: "precon-summary" }, candidateShare(c, ctx.ranking)),
        tagsKnown ? el("p", { text: candidateShort(c) + "." }) : null,
        el("p", { class: "sub", text: `${plural(c.cards, "other covered non-land card")} and ${plural(c.lands, "non-basic land")} in its colours. Counts include incoming copies and count each card name once.` }),
        c.colour_choice ? el("p", { class: "sub", text: "Your pregame colour choice may change which cards fit." }) : null,
        c.kind === "pair" ? el("p", { class: "box box-info", text: `Two commanders together (${c.pairing}), counted over both their colours.` })
          : c.partner && c.partner.length ? el("p", { class: "box box-info", text: `It has ${c.partner.join(" and ")}: its pairs with free cards are rows of their own in the ranking.` }) : null,
        c.kind === "held" ? el("p", { class: "box box-warn", text: `Every copy is ${candidateHolders(c)}.` }) : null,
        options ? el("div", { class: "ccand-actions" }, options) : null),
      el("div", { class: "card-tiles ccand-tile" }, candidateFaces(c).map((f) =>
        cardTile(f.card || null, { name: f.name, viewerGroup: "commander-candidates",
          meta: candidateStock(f, ctx.ranking?.inventory_stale) })))),
    cards,
    el("details", { class: "more" }, el("summary", { text: "Role targets and ideas" }),
      el("table", { class: "data ccand-table" },
        el("thead", {}, el("tr", {}, el("th", { scope: "col", text: "Template category" }), el("th", { scope: "col", class: "num", text: "Target" }),
          el("th", { scope: "col", class: "num", text: "Covered" }), el("th", { scope: "col", text: "" }))),
        el("tbody", {}, rows)),
      el("p", { class: "result-count", text: "Analysis counts roles using Scryfall’s oracle tags. Card advantage counts draw. Targeted disruption counts removal and counterspells, excluding board wipes." }),
      candidateSource(ctx.ranking && ctx.ranking.source), candidateIdeas(ctx, c))]);
  sheetActions(ctx.sheet, [ctx.back]);
  ctx.sheet.heading.focus({ preventScroll: true });
  ctx.sheet.body.scrollTop = 0;
}
