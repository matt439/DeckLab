/* Deck Lab's page: the top bar's global search (E11-S31; visual-design.md 3.2 and 3.3).

One search from any page, over GET /api/search?q=: the decks the viewer may see, the viewer's own collection
(with free and in-use counts, as the Collection page counts them) and every other Scryfall card, in that order,
about 5 of each with a See all (Decks: the library filtered by title; In your collection: the Collection page's
search; Other cards: the card viewer over up to 50 matches). The server leaves out what the viewer may not
see, so nothing here filters or names anything itself. To a viewer who may see the space's inventory, a card
result also says its deck use in short form ("in 2 decks · 1 free", E1-S29); a basic land's "in decks not tracked".

  A search field before the avatar in the lab from 1000 px and the casual header from 600 px (300 px on the
  iPad in portrait, 16 px text so iOS doesn't zoom), its results in a panel under it; under 600 px, and on a
  phone on its side, a search icon that opens the same search as a sheet.
  `/` (outside text fields, menus and dialogs, with single-character shortcuts on) goes to it on every page
  but the Editor, where `/` stays the existing alias of F (find a card to add).
  Typing waits GS_DEBOUNCE ms; an answer to older text, another person or a closed search is dropped.
  ArrowDown from the field goes into the results, ArrowUp/ArrowDown move through them, Enter in the field
  opens the first result, Escape closes the results.

Loaded after shell.js, which calls setUpGlobalSearch() at start, drawGlobalSearch() when a profile is chosen,
syncGlobalSearch() on every route and hides #global-search on the "Who are you?" screen. Nothing runs at load.
*/
"use strict";

const GS_DEBOUNCE = 200;              // ms of typing pause before asking the server
const GS_SEE_ALL = 50;                // the card viewer's See all
// The field: the lab from 1000 px and the casual header from 600 px. Narrower, and on a phone on its side (the
// lab's top bar under 1000 px, with no room beside its nav pills), the icon and the sheet. shell.css matches it.
const GS_FIELD_QUERY = "(min-width: 1000px), (min-width: 600px) and (min-height: 501px), (min-width: 600px) and (orientation: portrait)";
const GS_ICON = "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM20 20l-4.8-4.8";
let gsWired = false, gsBar = null, gsSheet = null;

function gsIcon() {
  return svgEl("svg", { class: "icon icon-search", viewBox: "0 0 24 24", width: 22, height: 22, "aria-hidden": "true",
    focusable: "false" }, svgEl("path", { d: GS_ICON }));
}

/** True on the pages where `/` belongs to the page (the Editor and a new deck's). */
function gsPageOwnsSlash(path = parseHash().path) { return path === "edit" || path === "new"; }

/** One search box: the field, a status line for screen readers and the results. inSheet: the phone's sheet. */
function gsBox(inSheet) {
  const id = inSheet ? "gs-sheet" : "gs-bar";
  const input = el("input", { type: "search", class: "gs-input", id: `${id}-input`, autocomplete: "off", spellcheck: "false",
    enterkeyhint: "search", placeholder: "Search decks and cards", "aria-label": "Search decks and cards",
    "aria-controls": `${id}-results`, maxlength: "100" });
  const hint = el("span", { class: "kbd gs-kbd", text: "/", "aria-hidden": "true", hidden: true });
  const status = el("p", { class: "sr-only", role: "status", "aria-live": "polite" });
  const results = el("div", { class: "gs-results", id: `${id}-results`, hidden: true });
  const form = el("form", { class: "gs-form", role: "search", onsubmit: (e) => { e.preventDefault(); gsFirst(box); } },
    gsIcon(), input, hint);
  const box = { inSheet, input, hint, status, results, form, root: el("div", { class: "gs-box" }, form, status, results),
    owner: state.profile, timer: 0, sequence: 0, expanded: false, answer: null, request: null, browsing: null,
    composing: false };
  input.addEventListener("compositionstart", () => {
    box.composing = true;
    gsDiscard(box);
  });
  input.addEventListener("compositionend", () => { box.composing = false; gsTyped(box); });
  input.addEventListener("input", e => { if (!box.composing && !e.isComposing) gsTyped(box); });
  input.addEventListener("keydown", (e) => gsFieldKey(box, e));
  input.addEventListener("focus", () => gsFocus(box));
  results.addEventListener("keydown", (e) => gsResultsKey(box, e));
  return box;
}

// ------------------------------------------------------------------ set up

/** Wire the top bar's search once, at start (shell.js setUpShell). */
function setUpGlobalSearch() {
  if (gsWired) return;
  const host = byId("global-search");
  if (!host) return;
  gsWired = true;
  gsBar = gsBox(false);
  const open = el("button", { type: "button", class: "gs-open", "aria-label": "Search decks and cards",
    "aria-haspopup": "dialog", onclick: e => openGlobalSearchSheet(e.currentTarget) }, gsIcon());
  host.append(gsBar.root, open);
  document.addEventListener("keydown", gsSlash);
  // Keep the result available to receive focus when its card viewer closes.
  const leaveBar = (e) => {
    // Retry removes its own button before this click bubbles up to the document.
    if (!e.composedPath?.().includes(gsBar.root) && !gsBar.root.contains(e.target) && !e.target.closest?.(".viewer")) {
      gsShow(gsBar, false);
    }
  };
  document.addEventListener("focusin", leaveBar);
  document.addEventListener("click", leaveBar);
}

/** Show the search for the profile chosen (shell.js drawShell). */
function drawGlobalSearch() {
  const host = byId("global-search");
  if (!host) return;
  host.hidden = !state.profile;
  if (gsBar && gsBar.owner !== state.profile) {
    gsBar.input.value = "";
    gsDiscard(gsBar);
    gsBar.owner = state.profile;
  }
  syncGlobalSearch();
}

/** On every route (shell.js syncShell): close the results, and say what `/` does on this page in the
 * keyboard help (nothing on the Editor's pages, where it stays the Editor's). */
function syncGlobalSearch() {
  if (gsBar) gsShow(gsBar, false);
  const host = byId("global-search");
  if (!host || !gsBar || !state.profile) return;
  const profile = state.profile.id;
  registerKeyboardHelp(host, () => gsPageOwnsSlash() ? [] : [{ keys: ["/"], label: "Search decks and cards",
    characters: true, scope: "On every page but the Editor, outside text fields, menus and dialogs." }],
  { profile, current: () => state.profile?.id === profile && !host.hidden,
    refresh: (enabled) => {
      const on = enabled && !gsPageOwnsSlash();
      gsBar.hint.hidden = !on;
      keyboardCharacterKeys(gsBar.input, ["/"], on);
    } });
}

/** A route change drops in-flight search and results. Locking the shell forgets the text as well. */
function closeGlobalSearch(reset = false) {
  if (gsBar) {
    if (reset) {
      gsBar.owner = null;
      gsBar.input.value = "";
    }
    gsBar.composing = false;
    gsDiscard(gsBar);
  }
  if (gsSheet) {
    const sheet = gsSheet;
    gsSheet = null;
    gsDiscard(sheet.box);
    sheet.close();
  }
}

function gsHere(box) {
  return Boolean(box.owner && box.owner === state.profile && box.root.isConnected &&
    (box.inSheet ? gsSheet?.box === box && gsSheet.dialog.getAttribute("open") !== null : !byId("global-search")?.hidden));
}

function gsDiscard(box) {
  box.sequence++;
  clearTimeout(box.timer);
  box.timer = 0;
  box.request?.abort();
  box.request = null;
  box.answer = null;
  clear(box.results);
  box.status.textContent = "";
  gsShow(box, false);
}

function gsFocus(box) {
  const text = box.input.value.trim();
  if (gsHere(box) && text && !box.composing && !box.request && !box.timer &&
      (!box.results.children.length || box.answer && box.answerEpoch !== state.libraryEpoch)) {
    gsTyped(box);
  } else gsShow(box, Boolean(text));
}

function gsShow(box, on = box.expanded) {
  box.expanded = Boolean(on); // Remember an explicit dismissal even while the answer is pending.
  if (!box.expanded) gsEndBrowse(box, true);
  // No aria-expanded: a search field (role searchbox) may not carry it, and the results aren't a listbox, so the
  // field isn't a combobox either; the status line says what was found (E11-S55).
  box.results.hidden = !box.expanded || !box.results.children.length;
  box.status.hidden = !box.expanded;
}

// ------------------------------------------------------------------ keys

/** `/` from anywhere but a text field, a menu, a dialog or the Editor: the search. */
function gsSlash(e) {
  if (e.key !== "/" || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.repeat || e.isComposing || e.keyCode === 229
      || !state.profile || !keyboardCharactersEnabled() || keyboardEditing(e.target) || keyboardDialog()
      || keyboardMenuOpen() || gsPageOwnsSlash()) return;
  const host = byId("global-search");
  if (!host || host.hidden || !gsBar) return;
  e.preventDefault();
  focusGlobalSearch();
}

/** The field in the top bar, or the sheet on a phone. */
function focusGlobalSearch() {
  if (typeof window.matchMedia === "function" && !window.matchMedia(GS_FIELD_QUERY).matches) return openGlobalSearchSheet();
  gsBar.input.focus();
  if (gsBar.input.select) gsBar.input.select();
  gsFocus(gsBar);
  return gsBar;
}

function gsItems(box) { return Array.from(box.results.querySelectorAll(".gs-pick")).filter((item) => !item.disabled); }

function gsFieldKey(box, e) {
  if (!gsHere(box) || box.composing || e.isComposing || e.keyCode === 229) return;
  if (e.key === "ArrowDown") {
    const first = gsItems(box)[0];
    if (first) { e.preventDefault(); gsShow(box, true); first.focus(); }
  } else if (e.key === "Escape" && !box.inSheet && box.expanded) {
    e.preventDefault(); gsShow(box, false);
  }
}

function gsResultsKey(box, e) {
  if (!gsHere(box) || e.isComposing || e.keyCode === 229) return;
  const items = gsItems(box), at = items.indexOf(document.activeElement);
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const next = at + (e.key === "ArrowDown" ? 1 : -1);
    if (next < 0) box.input.focus();
    else if (items[Math.min(next, items.length - 1)]) items[Math.min(next, items.length - 1)].focus();
  } else if (e.key === "Escape" && !box.inSheet) {
    e.preventDefault(); box.input.focus(); gsShow(box, false);
  }
}

/** Enter in the field: the first result (after the answer to this text has come). */
function gsFirst(box) {
  if (!gsHere(box) || box.composing) return;
  const first = box.answer?.q === box.input.value.trim() ? gsItems(box).find(item => item.matches(".gs-item")) : null;
  if (first) first.click();
}

// --------------------------------------------------------------- asking

function gsTyped(box) {
  gsDiscard(box);
  const seq = box.sequence, text = box.input.value.trim();
  gsShow(box, Boolean(text));
  box.status.textContent = text ? "Searching…" : "";
  if (text && gsHere(box)) box.timer = setTimeout(() => {
    box.timer = 0;
    gsAsk(box, text, seq);
  }, GS_DEBOUNCE);
}

/** Ask for text; draw the answer only while it's still this box's text, person and open search. */
async function gsAsk(box, text, seq) {
  const current = () => seq === box.sequence && gsHere(box) && box.input.value.trim() === text;
  if (!current()) return;
  const request = box.request = new AbortController();
  const retry = (words) => el("button", { type: "button", class: "gs-all gs-pick", text: words, onclick: () => {
    if (!current()) return;
    box.input.focus();
    gsTyped(box);
  } });
  let answer;
  try {
    answer = await api(`/api/search?q=${encodeURIComponent(text)}`, { signal: request.signal, wakeHop: false });
    if (!gsAnswer(answer, text)) throw new Error("The search response was incomplete.");
  } catch (error) {
    if (!current()) return;
    box.answer = null;
    clear(box.results).append(el("p", { class: "gs-note", text: error.message || "The search didn't work." }), retry("Try again"));
    box.status.textContent = "The search didn't work.";
    gsShow(box);
    return;
  } finally {
    if (box.request === request) box.request = null;
  }
  if (!current()) return;
  box.answer = answer;
  box.answerEpoch = state.libraryEpoch;
  gsDraw(box, answer, retry);
  gsShow(box);
}

function gsAnswer(answer, text) {
  return answer?.q === text && Array.isArray(answer.groups) && answer.groups.every(group =>
    group && ["decks", "collection", "cards"].includes(group.id) && Array.isArray(group.items)
      && group.items.every(item => item && typeof item === "object"));
}

// ---------------------------------------------------------------- drawing

function gsDraw(box, answer, retry) {
  const groups = answer.groups.filter((g) => g.items.length || g.error);
  clear(box.results);
  if (!groups.length) {
    box.results.append(el("p", { class: "gs-note", text: `Nothing matches “${answer.q}”.` }));
    box.status.textContent = "No results.";
    return;
  }
  const stale = Boolean(answer.inventory_stale) && groups.some(group => group.id === "collection" && group.items.length
    || group.id === "cards" && group.items.some(item => item.free != null));
  if (stale) box.results.append(el("p", { class: "gs-note", text: "Last recorded collection counts." }));
  for (const group of groups) {
    const headId = `${box.input.id}-${group.id}`;
    const part = el("section", { class: `gs-group gs-${group.id}`, "aria-labelledby": headId },
      el("h3", { class: "gs-head", id: headId, text: group.label }));
    if (group.error) {
      part.append(el("p", { class: "gs-note", text: group.error }));
      if (group.retry) part.append(retry("Retry card search"));
    }
    if (group.items.length) part.append(el("ul", { class: "gs-list" }, group.items.map((item) => el("li", {}, gsItem(box, group, item, stale)))));
    if (group.more) {
      part.append(gsSeeAll(box, group, answer.q));
      if (group.id === "cards" && group.total > GS_SEE_ALL) {
        part.append(el("p", { class: "gs-note", text: "Refine your search to find more specific matches." }));
      }
    }
    box.results.append(part);
  }
  const found = groups.filter((g) => g.items.length);
  const unavailable = groups.filter((g) => g.error).map((g) => g.label);
  const total = found.reduce((n, g) => n + g.items.length, 0);
  box.status.textContent = (total ? `${plural(total, "result")}: ${found.map((g) => g.label).join(", ")}.` : "No results.")
    + (unavailable.length ? ` Unavailable: ${unavailable.join(", ")}.` : "")
    + (stale ? " Collection counts are from the last recorded snapshot." : "");
}

/** A result: a deck opens its page; a card opens the card viewer. */
function gsItem(box, group, item, stale) {
  if (group.id === "decks") {
    const meta = [item.format || item.kind, item.status].filter(Boolean).join(" · ");
    return el("a", { class: "gs-item gs-pick", href: deckHref(item.id), onclick: e => gsDone(box, e) },
      el("span", { class: "gs-name link-label", text: item.title }), meta ? el("span", { class: "gs-meta", text: meta }) : null);
  }
  const freeLabel = item.free_estimated ? "estimated free" : stale ? "free" : "free now";
  const available = item.free != null ? `${num(item.free)} ${freeLabel}` : null;
  const meta = group.id === "collection" ? gsCounts(item, available)
    : [item.card?.type_line, gsDeckCount(item), available].filter(Boolean).join(" · ");
  return el("button", { type: "button", class: "gs-item gs-pick gs-card", disabled: item.card ? null : true,
    "aria-haspopup": item.card ? "dialog" : null,
    onclick: (e) => {
      if (!item.card || !gsHere(box) || !e.currentTarget.isConnected) return;
      gsEndBrowse(box, true);
      openCard(item.card, e.currentTarget, {inventorySpace: ownSpace()});
    } },
  cardRowThumb(item.card), el("span", { class: "gs-copy" },
    el("span", { class: item.card ? "gs-name inspect-label" : "gs-name", text: item.name }),
    meta ? el("span", { class: "gs-meta", text: meta }) : null));
}

/** Deck use can be absent, complete, or a lower bound from the lists that could be read. */
function gsDeckCount(item) {
  if (item.basic === true) return "in decks not tracked";
  if (item.decks_complete === false) return item.decks > 0 ? `in at least ${plural(item.decks, "deck")}` : "deck check incomplete";
  if (item.decks > 0) return `in ${plural(item.decks, "deck")}`;
  return item.decks === 0 && item.decks_complete === true ? "in no decks" : "";
}

/** Collection matches lead with the available copies, keeping missing values distinct from measured zeroes. */
function gsCounts(item, available) {
  const owned = item.owned != null ? `${num(item.owned)} owned` : null;
  const parts = [available ?? owned, item.decks == null && item.in_use > 0 ? `${num(item.in_use)} held` : null,
    item.incoming > 0 ? `${num(item.incoming)} on the way` : null,
    gsDeckCount(item)];
  return parts.filter(Boolean).join(" · ");
}

/** A group's See all. The Collection page's search also matches rules text, so its link names no count. */
function gsSeeAll(box, group, q) {
  const words = group.id === "collection" ? "See all in Collection"
    : group.capped ? `See all ${group.total}+` : `See all ${group.total}`;
  if (group.id === "decks") {
    return el("a", { class: "gs-all gs-pick link-label", href: `#/library?${new URLSearchParams({ all: "1", q })}`, onclick: e => gsDone(box, e),
      text: words });
  }
  if (group.id === "collection") {
    const params = new URLSearchParams({ q });
    if (group.space && group.space !== ownSpace()) params.set("space", group.space);
    return el("a", { class: "gs-all gs-pick link-label", href: `#/collection?${params}`, onclick: e => gsDone(box, e), text: words });
  }
  const browse = group.total > GS_SEE_ALL ? `Browse first ${GS_SEE_ALL} of ${group.total}${group.capped ? "+" : ""}` : words;
  return el("button", { type: "button", class: "gs-all gs-pick",
    onclick: (e) => gsAllCards(box, e.currentTarget, q) }, el("span", { class: "inspect-label", text: browse }));
}

/** Other cards' See all: the card viewer over up to GS_SEE_ALL of them. */
async function gsAllCards(box, trigger, q) {
  if (!gsHere(box) || box.browsing || !trigger.isConnected || box.results.hidden) return;
  const browse = box.browsing = { trigger, request: new AbortController() };
  const current = () => box.browsing === browse && gsHere(box) && trigger.isConnected
    && !box.results.hidden && box.input.value.trim() === q;
  trigger.setAttribute("aria-busy", "true");
  trigger.setAttribute("aria-disabled", "true");
  try {
    const answer = await api(`/api/search?${new URLSearchParams({ q, group: "cards", limit: String(GS_SEE_ALL) })}`,
      { signal: browse.request.signal, wakeHop: false });
    if (!current()) return;
    if (!gsAnswer(answer, q)) throw new Error("The card catalogue response was incomplete.");
    const items = answer.groups.find(group => group.id === "cards")?.items || [];
    const found = items.map(item => item.card).filter(Boolean);
    if (found.length) openCardViewer(found, 0, { trigger, inventorySpace: ownSpace() });
    else toast("No catalogue cards are available for this search.");
  } catch (error) {
    if (current()) toast(error.message || "The cards couldn't be loaded.");
  } finally {
    if (box.browsing === browse) gsEndBrowse(box);
  }
}

function gsEndBrowse(box, abort = false) {
  const browse = box.browsing;
  if (!browse) return;
  box.browsing = null;
  if (abort) browse.request.abort();
  browse.trigger.removeAttribute("aria-busy");
  browse.trigger.removeAttribute("aria-disabled");
}

/** A result followed: the bar's results close (a route change does too); the sheet closes itself on a link. */
function gsDone(box, event) {
  if (!gsHere(box) || !event.currentTarget.isConnected) {
    event.preventDefault();
    return;
  }
  if (!box.inSheet) gsShow(box, false);
}

// ------------------------------------------------------------------ sheet

/** The phone's search: the same box in a sheet, its field focused. */
function openGlobalSearchSheet(trigger = byId("global-search")?.querySelector(".gs-open")) {
  if (!state.profile || byId("global-search")?.hidden) return null;
  if (gsSheet && !gsSheet.closed) { gsSheet.box.input.focus(); return gsSheet; }
  const box = gsBox(true);
  const sheet = openSheet("Search", { body: [box.root], onClose: () => {
    gsDiscard(box);
    if (gsSheet !== sheet) return;
    gsSheet = null;
    if (box.owner === state.profile && trigger?.isConnected && !byId("global-search")?.hidden) {
      trigger.focus({ preventScroll: true });
    }
  } });
  sheet.dialog.classList.add("gs-sheet");
  sheet.box = box;
  gsSheet = sheet;
  box.input.focus();
  return sheet;
}
