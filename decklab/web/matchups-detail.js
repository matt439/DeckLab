/* One saved matchup, the pair page: its verdict (matchups-results.js) and the pair's earlier results.
Loaded after matchups.js and matchups-overview.js and before matchups-results.js and matchups-cards.js.
The classic scripts share helpers; resultPart is called only once the page is running. */
"use strict";

// ------------------------------------------------------------ one matchup

// A matchup page that can't be drawn: its error, and the way back to Matchups (asking again can't help
// with a bad address or a matchup that isn't there, so errorBox leaves "Try again" out for those).
const MATCHUP_ERROR = { title: "This matchup couldn't be opened", back: ["#/library", "Back to Decks"] };

function showMatchup(params, token) {
  const q = new URLSearchParams();
  // asked: the two decks when the page was opened by them (Stop then answers from deck a's side too).
  let asked = null;
  if (params.get("key")) {
    // A key is 64 hex digits: anything else is a link copied wrong, so say so in plain words.
    if (!/^[0-9a-f]{64}$/i.test(params.get("key"))) {
      clear($("#main")).append(errorBox(MATCHUP_ERROR.title,
        new ApiError(0, "That link isn't a matchup's address: part of it may be missing."), null, MATCHUP_ERROR.back));
      afterRender();
      return;
    }
    q.set("key", params.get("key").toLowerCase());
  } else {
    asked = { a: addressDeckId(params.get("a")), av: params.get("av") === "owned" ? "owned" : "target",
      b: addressDeckId(params.get("b")), bv: params.get("bv") === "owned" ? "owned" : "target" };
    for (const [name, value] of Object.entries(asked)) q.set(name, value);
  }
  q.set("profile", state.profile.id);
  // The card names this page links to the viewer are its two decks' (loadPairExtras), never the last deck
  // page's left over.
  state.cards = new Map();
  // updates: the route's refresh control; history: the pair's earlier results, null until known.
  const page = { token, url: `/api/matchup?${q}`, asked, data: null, updates: null, history: null,
    refreshStatus: matchupRefreshStatus() };
  load(page.url, token, (data) => { drawMatchup(page, data); follow(page); loadPairExtras(page); }, MATCHUP_ERROR);
}

/** What the page reads once after its first answer, then draws itself again with: the pair's other saved
 * results (MU-m1, from /api/matchups) and its two decks' cards (from /api/deck: their lists today), so the card
 * names in its tables open the card viewer, a swipe going through each table. A deck that can't be read leaves
 * its names as plain text. */
async function loadPairExtras(page) {
  const sides = (page.data && page.data.sides) || [];
  const history = api("/api/matchups").then((answer) => answer.results || [], () => []);
  const decks = Promise.all(sides.map((side) => side.id
    ? api(`/api/deck?id=${encodeURIComponent(side.id)}&version=target&omit=matchups`).catch(() => null)
    : null));
  const [results, answers] = await Promise.all([history, decks]);
  if (page.token !== routeToken || page.closed) return;
  page.history = results;
  const cards = new Map();
  for (const answer of answers) {
    for (const lines of Object.values((answer && answer.sections) || {})) {
      for (const line of lines) {
        if (line.card && !cards.has(line.card.name)) cards.set(line.card.name, line.card);
      }
    }
  }
  state.cards = cards;
  redrawMatchup(page);
}

/** Draw the page again for its last answer, preserving scroll position. */
function redrawMatchup(page) {
  if (!page.data) return;
  const y = window.scrollY;
  replaceMatchupContent($("#main"), () => drawMatchup(page, page.data));
  window.scrollTo(0, y);
}

/** The pair's saved results other than the one shown (any lists, versions or engine), newest first; null
 * until they're known. */
function pairHistory(page, data) {
  if (!page.history) return null;
  const [a, b] = data.sides;
  const key = pairKey(a.id, b.id);
  return page.history.filter((item) => item.key !== data.key && item.format === data.format && item.sides
    && pairKey(item.sides[0].id, item.sides[1].id) === key);
}

/** Draw the whole matchup page for this answer (follow() keeps up with any updates). */
function drawMatchup(page, data) {
  page.data = data;
  const main = clear($("#main"));
  const [a, b] = data.sides;
  setTitle(`${a.title} vs ${b.title}`);
  const commander = data.format === "Commander";
  const r = data.result;
  const history = pairHistory(page, data);
  // A newer result of the same two lists (today's engine): this one's an earlier engine's.
  const shas = [a.card_sha, b.card_sha].sort().join("|");
  const newer = r && earlierEngine(r) && history
    ? history.find((item) => !earlierEngine(item) && item.sides.map((s) => s.card_sha).sort().join("|") === shas) || null
    : null;
  // "Earlier engine" only while it's the exception: today's engine has results elsewhere, none of this pair.
  const tags = [];
  if (r && earlierEngine(r) && history && anyTodaysEngine(page.history) && !history.some((item) => !earlierEngine(item))) {
    tags.push(status("plain", "Earlier engine"));
  }
  const sideNotes = data.sides.map((side) => {
    const bits = [side.version === "owned" ? listName("owned", true) : null, side.current === false ? "earlier revision" : null].filter(Boolean);
    return bits.length ? `${side.title} (${bits.join(", ")})` : null;
  }).filter(Boolean);
  add(main, [
    crumb(deckHref(a.id) + "&tab=analysis&part=matchups", `${a.title} · Analysis`),
    el("header", { class: "mu-head" },
      el("h1", {}, sideTitle(a), el("span", { class: "mu-vs-word", text: " vs " }), sideTitle(b)),
      el("p", { class: "mu-meta-line" }, el("span", { text: metaWords("Forge simulation", commander ? "Commander · 1v1 · 40 life" : "60-card · 1v1 · 20 life",
        r ? gamesWords(r.games) : null, r?.forge_version ? `Forge ${r.forge_version}` : null) }), tags),
      sideNotes.length ? el("p", { class: "sub", text: sideNotes.join(" · ") }) : null),
    page.refreshStatus.node,
    forgeBox(data.forge),
    data.error ? markedBox("crit", "h2", "The last run didn't work", el("p", { text: data.error }),
      { id: "mu-error", role: "alert" }) : null,
    noticeBox(data)]);
  // An active run notes its progress via the top-bar run activity control.
  let run = null;
  if (isLive(data)) {
    const liveNote = markedBox("info", "h2", "Forge is playing this matchup",
      el("p", { text: "Check the run activity control in the top bar for live progress or to stop it. Saved results update here once finished." }),
      { id: "h-live", role: "status" });
    if (r) {
      add(main, [liveNote,
        note("The result below is what was saved before this run. It's updated when the run ends.")]);
    } else {
      run = liveNote;
    }
  } else if (!r) {
    run = el("h2", { id: "h-not-played", text: "No saved Forge duel for these lists." });
  }
  // One layout for the result: the verdict, its folded reading and the earlier results in one column; the two
  // decks beside them from 1,600 px (under the verdict before that), the page capped at a readable width.
  main.append(el("div", { class: "mu-pair-body" },
    run ? el("div", { class: "mu-pair-run" }, run) : null,
    r ? resultPart(data, { newer }) : null,
    el("section", { class: "mu-decks", "aria-label": "The two decks" },
      el("div", { class: "mu-sides" }, data.sides.map((s, i) => sideBox(s, i)))),
    earlierResults(history, data, !r) || (!r ? earlierBox(data) : null)));
}

/** The pair's other results, folded (MU-m1: a pair page never hides them). null when there are none. */
function earlierResults(history, data, open = false) {
  if (!history || !history.length) return null;
  return el("details", { class: "more mu-earlier-results", open: open || null },
    el("summary", { text: `Earlier results of these decks (${history.length})` }),
    el("ul", { class: "mu-list" }, history.map((item) => resultRow(item))));
}

function sideBox(side, i) {
  const words = metaWords(SIDE_KIND_WORDS[side.kind] || "", side.version === "owned" ? listName("owned", true) : "",
    side.card_count ? `${side.card_count} cards` : "");
  const chips = aiChips(side.ai, side.current === false);
  return el("div", { class: "mu-side" },
    el("span", { class: "mu-side-label", text: `Deck ${i + 1}` }),
    el("a", { class: "mu-side-title", href: deckHref(side.id, side.version), text: side.title }),
    words ? el("span", { class: "sub", text: capitalise(words) }) : null,
    chips.length ? el("span", { class: "chips" }, chips) : null,
    pilotNote(side),
    autoProfileNote(side));
}

/** The AI pilot a deck was played with when it isn't Forge's Default profile (side.pilot.words, wave 3: e.g.
 * "Forge's AI plays it with the Reckless profile and the team-pump fix"); null for the default pilot. */
function pilotNote(side) {
  const words = side.pilot && side.pilot.words;
  return words ? el("span", { class: "sub mu-pilot", text: `${words}.` }) : null;
}

/** A deck Forge's AI played with its auto-profile on (side.auto_profile, and it changes how the AI plays it):
 * say so; null when it's off or not known (plain Forge doesn't say, nor did runs before wave 2). Forge's rule
 * is an average mana value over 3 that counts each different nonland card once and rounds down, so 4 or more
 * (cli.AUTO_PROFILE_WHY). */
function autoProfileNote(side) {
  if (side.auto_profile !== true) return null;
  return el("span", { class: "sub mu-auto-profile", text: `${AUTO_PROFILE_WORDS}: Forge does that for a deck ` +
    "whose nonland cards average 4 mana or more (counting each different card once and rounding down)." });
}

/** Not played with today's engine yet, but played with an earlier one (data.earlier, newest first): links
 * to those results, which more games won't add to; null when there are none. The play box shows it until the
 * pair's other results are known (pairHistory). */
function earlierBox(data) {
  const keys = data.earlier || [];
  if (!keys.length) return null;
  const links = keys.length === 1 ? el("a", { href: keyHref(keys[0]), text: "see that result" })
    : ["see results ", keys.map((key, n) => [n ? ", " : null,
      el("a", { href: keyHref(key), text: String(n + 1), "aria-label": `earlier result ${n + 1}` })])];
  return el("p", { class: "sub mu-earlier" },
    `These two lists were played with ${keys.length === 1 ? "an earlier engine" : "earlier engines"} (`, links,
    ").");
}

/** The last run's notice (stopped, or batches that failed); null when there's none. The server's
 * notice about a stopped run always starts "Stopped" (a run stopped while it was still waiting, or
 * before any game finished, leaves no saved run to tell by). */
function noticeBox(data) {
  if (!data.notice) return null;
  const stopped = data.notice.startsWith("Stopped");
  return markedBox(stopped ? "info" : "warn", "h2", stopped ? "The last run was stopped" : "Part of the last run failed",
    el("p", { text: data.notice }), { id: "mu-notice", role: "status" });
}

/** Redraw the page where the reader is. When focus was on a control inside #main that vanished, move it to what's new (focusNews). */
function show(page, data) {
  const focused = document.activeElement;
  const lost = focused && focused !== $("#main") && $("#main").contains(focused);
  const y = window.scrollY;
  const keptFocus = replaceMatchupContent($("#main"), () => drawMatchup(page, data));
  window.scrollTo(0, y);
  if (lost && !keptFocus) focusNews();
}

/** Give the focus to the first of NEWS_IDS on the page (the notice of a stopped run, the result...),
 * without scrolling, so a keyboard or screen reader user goes on from there and hears it. */
function focusNews() {
  const target = NEWS_IDS.map((id) => document.getElementById(id)).find(Boolean);
  if (!target) return;
  target.setAttribute("tabindex", "-1");
  target.focus({ preventScroll: true });
}

/** Follow this matchup at full speed while playing and gently while idle, including runs started
 * from another device. Unchanged idle answers preserve expanded result details. */
function follow(page) {
  if (page.updates || page.token !== routeToken) return;
  page.updates = watchMatchupUpdates({ token: page.token, host: () => $("#main"), url: page.url,
    active: () => isLive(page.data), interval: POLL_MS, view: page.refreshStatus,
    onFresh(answer) {
      if (JSON.stringify(answer) !== JSON.stringify(page.data)) show(page, answer);
    },
    onLost(error) {
      if ([403, 404].includes(error.status)) {
        page.closed = true;
        page.updates.stop();
        state.cards = new Map();
        clear($("#main")).append(errorBox(MATCHUP_ERROR.title, error, null, MATCHUP_ERROR.back));
      }
    },
  });
}
