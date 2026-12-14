/* Deck Lab's editor: EDHREC ideas as a scope of the Add panel (E9-S07; lib/api/edhrec.py).

Loaded directly after editor-cards.js, whose search shows them: a Commander deck's Add panel (a saved deck's,
or a new one's before its first save) has an "EDHREC ideas" tick under Other card sources. It lists the commander's commonly played
cards from EDHREC (GET /api/deck/edhrec, the deck page's answer, asked once per editor, deck revision,
profile and draft commander), in EDHREC's order, each with its share of decks. The typed name and the colour, type and mana value
filters narrow them here, on the page; cards already in the draft (any section but the sideboard) are left
out. A result adds to the draft's chosen section as a search result does (editor-cards.js pick and addCard:
one change, one Undo step), and nothing is saved until the usual Save.

The ideas are the draft's commander's: its Commander section's one or two cards are sent as commander and
commander2, so a changed or not yet saved commander needs no save first (the marks are still the saved
deck's, worked out on the server). A new deck has no id to send: its commander(s) and the space it's being
made in are sent instead, and the marks count that space's pool with nothing in the deck. A draft with no commander, or more than two, asks nothing and says why. Marks (free, in use, to buy
with its AUD estimate, on the way) come only when the server sent them (a viewer who may see the deck's
space's inventory) and never name a deck. An answer for another deck, revision, profile, route or list, or
one that comes after the search moved on, is ignored. EDHREC's own words for a failure are shown in the
results, and the rest of the editor keeps working. deck-edhrec.js's edhrecSourceLine says where they came
from and when they were fetched. */
"use strict";

const EDHREC_PAGE = 24;         // ideas shown at once (More shows the next)

/** Shared EDHREC helpers used by both editor-edhrec.js and deck-edhrec.js. */
function edhrecFreeNow(card) { return Math.max(0, (card.free || 0) - (card.on_the_way || 0)); }

/** A card EDHREC lists in two categories (Top Cards and its type) is kept once, where it comes first. */
function edhrecUniqueCards(answer) {
  return [...new Map((answer?.groups || []).flatMap((g) => g.cards).map((c) => [c.name, c])).values()];
}

function edhrecRateText(answer, marks) {
  return marks && answer.price_error ? `No prices: ${answer.price_error}`
    : marks && answer.rate != null ? estimateRateWords(answer) : null;
}

/** Shared status descriptor for an EDHREC card (used as text in deck-edhrec.js and chips in editor-edhrec.js). */
function edhrecCardStatus(row, marks, answer = null, { deckLabel = "In deck" } = {}) {
  const parts = [];
  if (row.in_deck || row.status === "in_deck") parts.push({ kind: "plain", text: deckLabel });
  else if (marks && row.status === "free" && edhrecFreeNow(row) > 0) parts.push({ kind: "good", text: `${num(edhrecFreeNow(row))} free now` });
  else if (marks && row.status === "in_use") parts.push({ kind: "plain", text: "Owned, currently held" });
  else if (marks && row.status === "to_buy") parts.push({ kind: "warn",
    text: row.aud_each != null ? `Short · ~${ansMoney(row.aud_each, answer)}` : "Short · no price estimate" });
  if (marks && row.on_the_way) parts.push({ kind: "info", text: `${num(row.on_the_way)} on the way` });
  if (row.considering) parts.push({ kind: "outline", text: "Considering" });
  return parts;
}

function edhrecQueryPath({ id = null, commanders = [], space = null, page = "" } = {}) {
  const parts = [];
  if (id) parts.push(`id=${encodeURIComponent(id)}`);
  if (commanders[0]) parts.push(`commander=${encodeURIComponent(commanders[0])}`);
  if (commanders[1]) parts.push(`commander2=${encodeURIComponent(commanders[1])}`);
  if (!id && space) parts.push(`space=${encodeURIComponent(space)}`);
  if (page) parts.push(`page=${encodeURIComponent(page)}`);
  return `/api/deck/edhrec?${parts.join("&")}`;
}

/** A saved Commander deck (never a product or pairing), or a new deck being made as one. */
function editorEdhrecOffered(ed) {
  if (ed && ed.mode === "new") return Boolean(ed.fields && ed.fields.kind === "commander");
  return Boolean(ed && ed.mode === "edit" && ed.id && !/^(product|pairing)\//.test(ed.id)
    && ed.kind === "commander" && ((ed.fields && ed.fields.kind) || ed.kind) === "commander");
}

/** The draft's commander(s), sorted, to compare with the answer's. */
function editorEdhrecCommanders(ed) {
  return [...new Set(((ed.lists && ed.lists.Commander) || []).map((line) => line.name))].sort();
}

/** What makes shown ideas out of date when the draft changes: the scope offered and the commander. */
function editorEdhrecDraftKey(ed) {
  return JSON.stringify([editorEdhrecOffered(ed), editorEdhrecCommanders(ed)]);
}

/** The answer belongs to one deck revision (or a new deck's space), profile, route, list and draft commander. */
function editorEdhrecKey(ac) {
  const ed = ac.owner;
  return JSON.stringify([ed.mode, ed.mode === "new" ? null : ed.id, ed.mode === "new" ? ed.space || null : null,
    ed.profile, ac.token, ed.sha256 || null, editorSearchScope(ac), editorEdhrecCommanders(ed)]);
}

/** The ideas' address: a saved deck by its id, a new one by the space it's being made in. */
function editorEdhrecPath(ed) {
  const commanders = editorEdhrecCommanders(ed);
  return edhrecQueryPath({ id: ed.mode === "new" ? null : ed.id, commanders, space: ed.mode === "new" ? ed.space : null });
}

/** The Add panel's "EDHREC ideas" tick (null when the deck has none to offer). */
function editorEdhrecToggle(ac) {
  if (!editorEdhrecOffered(ac.owner)) return null;
  return el("label", { class: "choice ac-edhrec", title: "What other decks with this commander commonly play, from EDHREC" },
    el("input", { type: "checkbox", checked: ac.mode === "edhrec" || null, onchange: (e) => {
      ac.mode = e.target.checked ? "edhrec" : "search";
      if (e.target.checked && ac.edhrec === ac.dismissedEdhrecFailure) ac.edhrec = null;
      refilter(ac);
      const again = ac.filters.querySelector(".ac-edhrec input");
      if (again) again.focus();
    } }), "EDHREC ideas");
}

/** The draft changed: when the commander (or the format) did, the ideas shown are looked at again, after the
 * change that did it has finished drawing. */
function editorEdhrecDraftChanged(ac) {
  if (!ac || ac.mode !== "edhrec" || ac.edhrecDraft == null || ac.edhrecDraft === editorEdhrecDraftKey(ac.owner)) return;
  ac.edhrecDraft = null;
  setTimeout(() => {
    if (editorSearchCurrent(ac) && ac.mode === "edhrec") refilter(ac);
  }, 0);
}

/** The server's answer for this editor, asked once (a failure is kept until Try again). */
function editorEdhrecAnswer(ac) {
  const key = editorEdhrecKey(ac);
  if (!ac.edhrec || ac.edhrec.key !== key) {
    const promise = api(editorEdhrecPath(ac.owner));
    promise.catch(() => {});        // whoever waits for it says what went wrong
    ac.edhrec = { key, promise };
  }
  return ac.edhrec;
}

/** The colour, type and mana value filters, as /api/deck/find applies them. */
function editorEdhrecFits(ac, card) {
  if (!card) return !ac.colors.size && !ac.type && ac.mv === "";
  if (ac.colors.size && (card.color_identity || []).some((c) => !ac.colors.has(c))) return false;
  if (ac.type && !String(card.type_line || "").split(" // ")[0].toLowerCase().split(/\s+/).includes(ac.type)) return false;
  if (ac.mv !== "") {
    const mv = Number(ac.mv);
    if (mv === 7 ? !(card.cmc >= 7) : card.cmc !== mv) return false;
  }
  return true;
}

/** Card names in the draft's deck (the commander, companion and 99; not the sideboard). */
function editorEdhrecInDraft(ed) {
  const names = new Set();
  for (const [section, lines] of Object.entries(ed.lists || {})) {
    if (section !== "Sideboard") for (const line of lines || []) names.add(line.name);
  }
  return names;
}

/** One idea as a search result: its card's data, no default printing (Save gives it one), and the idea. */
function editorEdhrecItem(row, marks, answer = null) {
  return { ...(row.card || { type_line: "" }), name: row.name, default: null, edhrec: { row, marks, answer } };
}

/** A result's side: its share of EDHREC's decks, then (with marks) whether a copy is free, all in other
 * decks or to buy, and copies on the way. */
function editorEdhrecSide(c) {
  const { row, marks, answer } = c.edhrec;
  const out = [row.inclusion != null ? el("span", { class: "ac-price", text: `${row.inclusion}% of decks`,
    title: "The share of EDHREC's decks with this commander that play it" }) : null];
  const statuses = edhrecCardStatus({ ...row, in_deck: false }, marks, answer, { deckLabel: "In the saved deck" });
  for (const s of statuses) out.push(el("span", { class: `chip chip-${s.kind}`, text: s.text }));
  return out;
}

/** Where the ideas came from and when, above the results; hidden in the other scopes. */
function drawEditorEdhrecNote(ac, answer = null, inDeck = 0) {
  const note = ac.note;
  if (!note) return;
  if (ac.mode !== "edhrec" || !answer) { clear(note); note.hidden = true; return; }
  const marks = Boolean(answer.marks);
  const rate = edhrecRateText(answer, marks);
  add(clear(note), [
    edhrecSourceLine(answer),
    edhrecSourceWarning(ac, answer),
    marks ? null : el("p", { class: "sub", text: "This deck's collection isn't yours to see, so nothing here says what's owned." }),
    rate ? el("p", { class: "sub", text: rate }) : null,
    inDeck ? el("p", { class: "sub", text: `${plural(inDeck, "idea")} already in this draft ${inDeck === 1 ? "isn't" : "aren't"} listed.` }) : null]);
  note.hidden = false;
}

/** No results: everything's in the draft already, or nothing fits the text and filters. */
function editorEdhrecEmpty(ac) {
  return ac.query ? `No EDHREC ideas with “${ac.query}” in their name fit these filters.`
    : filterCount(ac) ? "No EDHREC ideas fit these filters." : "Every EDHREC idea is in this draft already.";
}

/** editor-cards.js lookUp's EDHREC scope: the answer (asked once), narrowed here to the typed name and the
 * filters, a page at a time. */
async function editorEdhrecLookUp(ac, q, more = false) {
  if (!editorSearchCurrent(ac) || (more && ac.morePending)) return;
  const ed = ac.owner;
  if (!editorEdhrecOffered(ed)) { ac.mode = "search"; refilter(ac); return; }
  const seq = ++ac.seq;
  const draft = editorEdhrecCommanders(ed);
  if (draft.length < 1 || draft.length > 2) {
    // Nothing to ask EDHREC about: the draft names no commander, or more than a pair.
    ac.items = [];
    ac.edhrecDraft = editorEdhrecDraftKey(ed);
    drawEditorEdhrecNote(ac);
    listMessage(ac, draft.length ? `EDHREC ideas are for one commander or a pair, and this draft's Commander section has ${draft.length}.`
      : "Put a commander in the Commander section to see EDHREC's ideas for it.");
    return;
  }
  const scope = editorSearchScope(ac);
  const typed = () => parseQuery(ac.input.value).q;
  const asked = editorEdhrecAnswer(ac);
  ac.edhrecDraft = editorEdhrecDraftKey(ed);       // the commander changing while EDHREC is asked asks again
  if (ac.dismissedEdhrecFailure === asked) return;
  const current = () => editorSearchCurrent(ac) && seq === ac.seq && typed() === q && scope === editorSearchScope(ac)
    && ac.mode === "edhrec" && ac.edhrec === asked && asked.key === editorEdhrecKey(ac);
  if (more) { ac.morePending = true; ac.more.setAttribute("aria-disabled", "true"); }
  if (!ac.items.length) listMessage(ac, "Asking EDHREC…", { kind: "loading" });
  let answer;
  try {
    answer = await asked.promise;
  } catch (e) {
    if (!current()) return;
    ac.items = [];
    ac.edhrecDraft = editorEdhrecDraftKey(ed);     // another commander asks again
    drawEditorEdhrecNote(ac);
    const again = !(e && (e.status === 400 || e.status === 404));
    const row = listMessage(ac, `EDHREC ideas couldn't be loaded. ${(e && e.message) || ""}`.trim(), { kind: "problem",
      action: again ? el("button", { type: "button", class: "btn btn-quiet", text: "Try again", onclick: () => {
        if (!editorSearchCurrent(ac) || ac.mode !== "edhrec") return;
        ac.edhrec = null;
        schedule(ac, 0);
        ac.input.focus({ preventScroll: true });
      } }) : null });
    if (row) dismissibleWarning(row, "Dismiss EDHREC warning", () => {
      if (!editorSearchCurrent(ac) || ac.mode !== "edhrec" || ac.edhrec !== asked || asked.key !== editorEdhrecKey(ac)
          || !row.isConnected || !ac.list.contains(row)) return;
      ac.dismissedEdhrecFailure = asked;
      ac.list.hidden = true;
      ac.live.textContent = ac.liveMessage = "";
    });
    return;
  }
  if (!current()) return;
  ac.edhrecDraft = editorEdhrecDraftKey(ed);
  const marks = Boolean(answer.marks);
  const inDraft = editorEdhrecInDraft(ed);
  const all = edhrecUniqueCards(answer);
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const fits = all.filter((row) => !inDraft.has(row.name) && words.every((w) => row.name.toLowerCase().includes(w))
    && editorEdhrecFits(ac, row.card));
  // More shows the next ideas not shown yet, not a fixed offset: adding one (or an Undo) between pages
  // changes what fits, and an offset would then skip an idea or show one twice.
  const shown = new Set(more ? ac.items.map((c) => c.name) : []);
  const rest = fits.filter((row) => !shown.has(row.name));
  const next = rest.slice(0, EDHREC_PAGE).map((row) => editorEdhrecItem(row, marks, answer));
  if (!more) ac.page = 1;
  ac.items = more ? [...ac.items, ...next] : next;
  ac.guessFrom = -1;
  ac.resultScope = scope;
  ac.query = q;
  ac.count = parseQuery(ac.input.value).n;
  ac.pages = ac.page + (rest.length > next.length ? 1 : 0);
  resetSearchMore(ac);
  ac.active = more ? ac.active : ac.items.length ? 0 : -1;
  drawEditorEdhrecNote(ac, answer, all.filter((row) => inDraft.has(row.name)).length);
  if (ac.pickFirst && ac.items.length && ac.items[0].name.toLowerCase() === q.toLowerCase()) {
    const n = ac.pickCount;
    ac.pickFirst = false;
    ac.pickCount = null;
    drawOptions(ac);
    pick(ac, 0, n);
    return;
  }
  ac.pickFirst = false;
  drawOptions(ac);
}
