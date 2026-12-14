/* Each person's private Want later card list (rendered as Shopping's Want later tab).
 * A list is private: it shows only the chosen profile's own list, and the server
 * answers 403 to anyone else (lib/api/guard.py's require_sees_wishlist), an admin included.
 * All reads and writes stay tied to the person and page that started them.
 *
 * The list is a grid of card tiles (cards-ui.js cardTile). New additions default to any printing
 * unless explicitly toggled. A tap opens the card's sheet: its picture (Zoom opens the card viewer
 * over the whole list, to swipe through), its notes and optional printing to change ("set"), and
 * Remove at the bottom with an Undo toast that restores the card at its old place.
 * A card your own decks' Planned lists are short of says so (E5-S30's "short_in"). */
"use strict";

const WISH_NOTES_MAX = 2000;        // the store's limits (lib/state/rules.py)
const wishlistSheets = new Set();
let wishlistSession = 0;

/** Keep private notices and pending Undo actions within their account session. */
function clearWishlistNotices() {
  wishlistSession++;
  if (byId("toast")) toast("");
  const undo = byId("toast-undo");
  if (undo) { clearTimeout(undo.timer); clear(undo); }
}

/** Dispose private editing context before changing page or person, including its nested inspection/picker. */
function closeWishlistSheets() {
  for (const ctx of [...wishlistSheets]) ctx.sheet.close();
}

async function showWishlist(token) {
  if (typeof showShoppingWant === "function") {
    return showShoppingWant(token, ownSpace() === HOME_SPACE && seesHomeInventory(state.may));
  }
  const profile = state.profile, hash = location.hash;
  setTitle(`${profile.name}'s want later`);
  const main = clear($("#main"));
  main.append(loadingBox("Loading your want-later list…"));
  const current = () => token === routeToken && state.profile === profile && location.hash === hash;
  try {
    const data = await readWishlist(profile, current);
    if (!current()) return;
    clear(main);
    drawWishlist(data, profile, token);
    afterRender();
  } catch (error) {
    if (!current()) return;
    clear(main).append(errorBox("Your want-later list couldn't be loaded", error));
    afterRender();
  }
}

function wishlistActive(view) {
  return view.token === routeToken && state.profile === view.profile
    && view.root.isConnected;
}

function wishlistPath(profile) {
  return `/api/profiles/${encodeURIComponent(profile.id)}/wishlist`;
}

function validWishlist(profile, data) {
  return data?.profile === profile.id && Array.isArray(data.entries) &&
    data.entries.every(entry => typeof entry?.name === "string");
}

async function readWishlist(profile, wakeHop = false) {
  const data = await api(wishlistPath(profile), { wakeHop, cache: "no-store" });
  if (!validWishlist(profile, data)) throw new ApiError(0, "Deck Lab couldn't verify the wishlist for this profile.");
  return data;
}

function wishlistEntry(data, name) {
  return data.entries.find(entry => entry.name.toLowerCase() === name.toLowerCase());
}

function confirmedWishlist(profile, answer, body) {
  return answer?.saved === true && validWishlist(profile, answer) &&
    Boolean(wishlistEntry(answer, body.name)) === (body.action !== "remove");
}

function drawWishlist(data, profile, token, { host = null, embedded = false } = {}) {
  const root = el("div", { class: "wishlist-page" });
  const view = { root, profile, token, data, busy: false, searchSeq: 0, timer: 0, matches: [] };
  const input = el("input", { id: "wishlist-search", class: "search-input", type: "search",
    placeholder: "Find a card to add", autocomplete: "off", autocorrect: "off", autocapitalize: "none",
    spellcheck: "false", enterkeyhint: "search", maxlength: 100 });
  const exactToggle = el("input", { id: "wishlist-exact-toggle", type: "checkbox" });
  view.input = input;
  view.exactToggle = exactToggle;
  view.searchStatus = el("p", { class: "result-count", role: "status", "aria-live": "polite" });
  view.searchResults = el("ul", { class: "wishlist-search-results", "aria-label": "Matching cards" });
  view.warnings = el("div");
  view.message = el("p", { class: "wishlist-message", role: "status", "aria-live": "polite" });
  view.count = el("h2", { id: "wishlist-cards-title", class: "wishlist-count", tabindex: "-1" });
  view.cards = el("div");
  const search = el("form", { class: "panel wishlist-search", role: "search", "aria-label": "Find a card to add",
    onsubmit: (event) => { event.preventDefault(); clearTimeout(view.timer); searchWishlist(view); } },
    el("label", { class: "field", for: input.id }, el("span", { class: "sr-only", text: "Card name" }), input),
    el("label", { class: "choice wishlist-exact-toggle", for: exactToggle.id },
      exactToggle, el("span", { text: "Choose a specific printing when adding" })),
    view.searchStatus, view.searchResults);
  input.addEventListener("input", () => {
    clearTimeout(view.timer);
    view.searchSeq += 1;
    view.matches = [];
    clear(view.searchResults);
    view.searchStatus.textContent = "";
    if (input.value.trim().length >= 2) view.timer = setTimeout(() => searchWishlist(view), 180);
  });
  add(root, [
    ...(embedded ? [el("p", { class: "shop-description", text: `Private to ${profile.name}. Only you can see this list.` })]
      : pageHead({ title: `${profile.name}'s want later`, description: "Only you can see this list." })),
    view.warnings, search, view.message,
    el("section", { "aria-labelledby": "wishlist-cards-title" }, view.count, view.cards),
  ]);
  (host || $("#main")).append(root);
  updateWishlist(view);
  return view;
}

/** Availability in the profile's own space. An unread count never implies a known empty collection. */
function wishlistAvailability(have) {
  if (!have || have.owned == null || have.on_the_way == null) return "Collection counts unavailable";
  return [have.owned ? `${have.owned} owned` : null, have.on_the_way ? `${have.on_the_way} on the way` : null]
    .filter(Boolean).join(" · ") || "None in your collection yet";
}

/** An entry's source: the deck it names (its title, linked), or a buylist as "Suggested in Goblins upgrades ·
 * 2026-01-11" (plain words: repository paths aren't pages). leave: run before following the link. */
function wishlistSource(entry, leave = null) {
  const source = entry && entry.source;
  if (!source) return null;
  if (entry.source_deck) {
    return el("span", { class: "wishlist-source" }, "From ",
      el("a", { href: deckHref(entry.source_deck.id), text: entry.source_deck.title, onclick: leave }));
  }
  const filename = source.split("/").pop().replace(/\.md$/, "");
  const match = /^(\d{4}-\d{2}-\d{2})-(.+)$/.exec(filename);
  const label = match ? `${capitalise(match[2].replace(/-/g, " "))} · ${match[1]}` : filename;
  return el("span", { class: "wishlist-source", title: source, text: `Suggested in ${label}` });
}

const WISH_SHORT_NAMED = 3;          // decks a "short of this card" line names before "and N more decks"

/** The decks of your own space short of a wished card ("short_in": [{id, title, missing}], most short first);
 * [] when none are, or when it can't be said. */
function wishlistShortDecks(entry) {
  return entry && Array.isArray(entry.short_in) ? entry.short_in.filter((deck) => deck && deck.id && deck.title) : [];
}

/** The "short of this card" sentence's parts: each named deck's [title, " (2 copies)" when more than one], then
 * "N more decks" when there are more than WISH_SHORT_NAMED. */
function wishlistShortParts(decks) {
  const named = decks.slice(0, WISH_SHORT_NAMED);
  const parts = named.map((deck) => ({ deck, copies: deck.missing > 1 ? ` (${deck.missing} copies)` : "" }));
  if (decks.length > named.length) parts.push({ text: plural(decks.length - named.length, "more deck") });
  return parts;
}

/** Joins items as "A", "A and B" or "A, B and C" (each item a list of nodes or strings). */
function wishlistJoin(items) {
  return items.flatMap((item, i) => [i === 0 ? null : i === items.length - 1 ? " and " : ", ", ...item]).filter(Boolean);
}

/** The sentence as text, for the tile's label and chip title: "Mono-Green Elves is short of this card", "A (2 copies)
 * and B are short of this card", "A, B, C and 2 more decks are short of this card". null when no deck is. */
function wishlistShortText(entry) {
  const decks = wishlistShortDecks(entry);
  if (!decks.length) return null;
  const words = wishlistJoin(wishlistShortParts(decks).map((part) => [part.deck ? part.deck.title + part.copies : part.text]));
  return `${words.join("")} ${decks.length === 1 ? "is" : "are"} short of this card`;
}

/** The sheet's line: the same sentence, each named deck linked to its page. leave: run before following a link. */
function wishlistShort(entry, leave = null) {
  const decks = wishlistShortDecks(entry);
  if (!decks.length) return null;
  const items = wishlistShortParts(decks).map((part) => (part.deck
    ? [el("a", { href: deckHref(part.deck.id), text: part.deck.title, onclick: leave }), part.copies]
    : [part.text]));
  return el("p", { class: "wishlist-short" }, ...wishlistJoin(items),
    ` ${decks.length === 1 ? "is" : "are"} short of this card.`);
}

function updateWishlist(view) {
  clear(view.warnings);
  const warning = warningsBox(view.data.warnings, "Some card details aren't available");
  if (warning) view.warnings.append(warning);
  // E5-S30: why the decks short of these cards can't all be said, apart from the card details.
  const short = warningsBox(view.data.short_warnings, "Some decks short of these cards may not be shown");
  if (short) view.warnings.append(short);
  const entries = view.data.entries || [];
  view.count.textContent = plural(entries.length, "card");
  clear(view.cards);
  if (!entries.length) {
    view.cards.append(el("div", { class: "empty" }, el("p", { text: "Your wishlist is empty." })));
  } else {
    view.cards.append(el("div", { class: "card-tiles wishlist-grid" }, entries.map((entry) => wishlistTile(view, entry))));
  }
  drawWishlistSearch(view);
  setWishlistBusy(view, view.busy);
}

/** One wished-for card: its picture, known availability or uncertainty, the deck or buylist it came from, and
 * its notes in the viewer. A tap opens its sheet. */
function wishlistTile(view, entry) {
  const card = entry.card;
  const have = wishlistAvailability(entry.have);
  const shortDecks = wishlistShortDecks(entry), shortText = wishlistShortText(entry);
  const short = shortDecks.length ? status("warn", `Short in ${plural(shortDecks.length, "deck")}`) : null;
  if (short) {
    short.setAttribute("class", `${short.getAttribute("class")} wishlist-short-chip`);
    short.setAttribute("title", `${shortText}.`);
  }
  const tile = cardTile(card || null, { name: entry.name, meta: have,
    chips: [card ? null : status("warn", "Card details unavailable"), short].filter(Boolean),
    label: `${entry.name}${have ? `, ${have}` : ""}${shortText ? `. ${shortText}` : ""}. Wishlist details`,
    opensDialog: true, onclick: () => openWishlistSheet(view, entry) });
  tile.setAttribute("data-name", entry.name);
  const open = tile.querySelector(".card-tile-open");
  if (open) {
    open.setAttribute("class", `${open.getAttribute("class")} wishlist-mutate`);
    // The sheet's Zoom opens the viewer over the whole list, in page order.
    if (card) viewerItem(open, card, "wishlist", [entry.notes, have].filter(Boolean).join(" · ") || null);
  }
  return tile;
}

function setWishlistBusy(view, busy) {
  view.busy = busy;
  view.root.setAttribute("aria-busy", String(busy));
  for (const button of view.root.querySelectorAll(".wishlist-mutate")) {
    button.disabled = busy || Boolean(view.needsRefresh) || button.dataset.present === "true";
  }
}

function focusWishlistEntry(view, name) {
  const tile = [...view.cards.querySelectorAll(".card-tile")].find(item => item.dataset.name === name);
  (tile?.querySelector(".card-tile-open") || view.count).focus({ preventScroll: true });
}

/** A card's sheet: its picture (Zoom), notes, printing and source, Save, and Remove at the bottom. */
function openWishlistSheet(view, entry) {
  if (!wishlistActive(view) || view.busy || view.needsRefresh) return null;
  const ctx = { sheet: null, viewer: null, picker: null,
    printing: entry.set ? { set: entry.set, number: entry.number } : null };
  const sheet = openSheet({ title: entry.name, wide: true, onClose: () => {
    wishlistSheets.delete(ctx);
    if (ctx.picker && !ctx.picker.closed) ctx.picker.close();
    if (ctx.viewer && viewerState === ctx.viewer) closeViewer();
  } });
  ctx.sheet = sheet;
  sheet.beforeDismiss = () => !ctx.waiting;
  wishlistSheets.add(ctx);
  const current = () => wishlistActive(view) && !sheet.closed && sheet.dialog.isConnected;
  const id = (key) => `wish-${key}-${sheet.heading.id}`;
  const notes = el("textarea", { id: id("notes"), rows: 3, maxlength: WISH_NOTES_MAX, text: entry.notes || "" });
  notes.value = entry.notes || "";
  const printingWords = el("span", { class: "wishlist-printing-words" });
  const anyPrinting = el("button", { type: "button", class: "btn btn-quiet", text: "Any printing", onclick: () => {
    if (!current() || ctx.waiting || ctx.checking) return;
    ctx.printing = null;
    sayPrinting();
  } });
  const sayPrinting = () => {
    const exact = Boolean(ctx.printing && ctx.printing.set);
    printingWords.textContent = exact
      ? `${ctx.printing.set.toUpperCase()} ${ctx.printing.number}${ctx.printing.set_name ? ` · ${ctx.printing.set_name}` : ""}`
      : "Any printing (cheapest available)";
    anyPrinting.hidden = !exact;
  };
  sayPrinting();
  const message = el("div", { class: "wishlist-sheet-message", role: "status", "aria-live": "polite" });
  const zoom = (event) => {
    if (!current() || !entry.card) return;
    // Keep the live editor under the viewer, including its unsaved inputs and printing choice.
    // Use the list's group, but return focus to Zoom inside this sheet when inspection ends.
    const tile = [...view.cards.querySelectorAll(".card-tile")].find((t) => t.dataset.name === entry.name);
    const group = viewerGroup(tile && tile.querySelector(".card-tile-open"));
    ctx.viewer = openCardViewer(group ? group.items : [entry.card], group ? group.index : 0, { trigger: event.currentTarget });
  };
  const leave = () => sheet.close();
  add(sheet.body, [el("div", { class: "wishlist-sheet" }, message,
    el("div", { class: "wishlist-sheet-top" },
      entry.card && entry.card.img_small ? el("button", { type: "button", class: "wishlist-sheet-pic", "aria-label": `Zoom: ${entry.name}`, onclick: zoom },
        el("img", { src: entry.card.img_small, alt: "", width: 146, height: 204 })) : null,
      el("div", { class: "wishlist-sheet-facts" },
        entry.card ? el("p", { class: "sub", text: entry.card.type_line }) : null,
        el("p", { text: wishlistAvailability(entry.have) }),
        wishlistShort(entry, leave),
        wishlistSource(entry, leave))),
    el("label", { class: "field", for: notes.id }, el("span", { text: "Notes" }), notes),
    el("div", { class: "field wishlist-printing" }, el("span", { text: "Printing" }),
      el("div", { class: "wishlist-printing-row" }, printingWords,
        el("div", { class: "actions" },
          el("button", { type: "button", class: "btn", text: "Choose…", onclick: async () => {
            if (!current() || ctx.waiting || ctx.checking) return;
            const picked = await pickPrinting(entry.name, { current: ctx.printing ? { ...ctx.printing, finish: "nonfoil" } : null,
              title: `${entry.name}: the printing you'd like`, onOpen: (picker) => { ctx.picker = picker; } });
            ctx.picker = null;
            if (!picked || !current()) return;
            ctx.printing = picked.set ? { set: picked.set, number: picked.number, set_name: picked.set_name } : null;
            sayPrinting();
          } }), anyPrinting))))]);
  const waiting = () => {
    const controls = ["button", "input", "textarea"].flatMap(tag => [...sheet.dialog.querySelectorAll(tag)])
      .map(node => ({node, disabled: node.disabled}));
    const focused = document.activeElement;
    ctx.waiting = true;
    for (const {node} of controls) node.disabled = true;
    return () => {
      ctx.waiting = false;
      for (const {node, disabled} of controls) if (node.isConnected) node.disabled = disabled;
      if (focused?.isConnected && document.activeElement === document.body) focused.focus();
    };
  };
  const check = async () => {
    if (!current() || ctx.waiting || view.busy) return;
    const release = waiting();
    clear(message).append(loadingBox("Checking your wishlist…"));
    try {
      const list = await readWishlist(view.profile);
      if (!current()) return;
      view.data = list;
      updateWishlist(view);
      view.message.textContent = "Current wishlist loaded.";
      const latest = wishlistEntry(list, entry.name);
      if (latest && sameWishlistEntry(latest, entry)) {
        ctx.checking = false;
        clear(message).append(el("p", { class: "box box-info", text: "The saved entry matches the original. Review your edits before saving." }));
        actions();
      } else {
        clear(message).append(el("p", { class: "box box-info",
          text: latest ? "The current entry is ready to review." : "This card is absent from the current wishlist." }));
        sheetActions(sheet, [{ text: latest ? "Open current entry" : "View wishlist", kind: "primary", onclick: () => {
          if (!current() || ctx.waiting) return;
          sheet.close();
          if (latest) openWishlistSheet(view, latest);
          else focusWishlistEntry(view, entry.name);
        } }]);
      }
      sheet.foot.querySelector(".btn-primary")?.focus();
    } catch (error) {
      if (current()) clear(message).append(loadFailed("Your current wishlist", error));
    } finally {
      release();
    }
  };
  const save = async () => {
    if (!current() || ctx.waiting || ctx.checking) return;
    const body = { action: "set", name: entry.name };
    if (notes.value !== (entry.notes || "")) body.notes = notes.value;
    const set = ctx.printing ? ctx.printing.set : "", number = ctx.printing ? ctx.printing.number : "";
    if (set !== (entry.set || "") || number !== (entry.number || "")) { body.set = set; body.number = number; }
    if (Object.keys(body).length === 2) { sheet.close(); return; }
    if (entry.expect) body.expect = entry.expect;
    const release = waiting();
    clear(message).append(loadingBox("Saving…"));
    const done = await changeWishlist(view, body, `${entry.name} saved.`, {inSheet: true}).finally(release);
    if (!current()) return;
    if (done === true) { sheet.close(); focusWishlistEntry(view, entry.name); return; }
    clear(message).append(el("div", { class: "box box-crit", role: "alert" }, el("p", { text: done.error })));
    if (done.refresh) {
      ctx.checking = true;
      sheetActions(sheet, [{ text: "Check current wishlist", kind: "primary", onclick: check }]);
      sheet.foot.querySelector(".btn-primary")?.focus();
    }
  };
  const actions = () => sheetActions(sheet, [
    { text: "Save", kind: "primary", value: "save", onclick: save },
    { text: "Remove", kind: "danger btn-quiet", value: "remove", onclick: () => {
      if (!current() || ctx.waiting || ctx.checking) return;
      sheet.close();
      removeWishlist(view, entry);
    } }]);
  actions();
  return sheet;
}

function sameWishlistEntry(a, b) {
  if (a.expect && b.expect) return a.expect === b.expect;
  return ["name", "set", "number", "notes", "source"].every(field => a[field] === b[field]);
}

/** Remove a card at once, with an Undo toast that adds it back with its notes, printing and source, at the
 * place it had in the list. */
async function removeWishlist(view, entry) {
  const at = (view.data.entries || []).findIndex((e) => e.name === entry.name);
  const session = wishlistSession;
  const body = { action: "remove", name: entry.name };
  if (entry.expect) body.expect = entry.expect;
  const done = await changeWishlist(view, body, `${entry.name} removed.`, { quiet: true });
  if (done !== true || !wishlistActive(view) || session !== wishlistSession || view.data.changed === false) return;
  showToast(`${entry.name} removed from your wishlist.`, { undo: () => undoWishlistRemove(view, entry, at, session) });
}

/** The Undo of a removal. The toast outlives the page, so this sends the add itself, for the profile the
 * removal was made for, and redraws the list only when that page is still showing (and nothing else is
 * being saved there); either way a toast says what happened. */
async function undoWishlistRemove(view, entry, at, session) {
  const current = () => state.profile === view.profile && wishlistSession === session;
  if (!current()) return;
  const body = { profile: view.profile.id, action: "add", name: entry.name };
  if (at >= 0) body.at = at;              // its old place (the store puts it there; past the end appends)
  if (entry.set) { body.set = entry.set; body.number = entry.number; }
  if (entry.notes) body.notes = entry.notes;
  if (entry.source) body.source = entry.source;
  try {
    const answer = await apiWrite(wishlistPath(view.profile), body);
    if (!current()) return;
    if (!confirmedWishlist(view.profile, answer, body)) throw new ApiError(0, "The saved wishlist reply could not be verified.");
    const words = answer.changed === false ? `${entry.name} is already on your wishlist.` : `${entry.name} is back on your wishlist.`;
    if (wishlistActive(view) && !view.busy) {
      view.data = answer;
      updateWishlist(view);
      view.message.textContent = words;
    }
    toast(words);
  } catch (error) {
    if (!current()) return;
    if (wishlistUncertain(error)) {
      if (wishlistActive(view) && !view.busy) offerWishlistRefresh(view, "The undo could not be confirmed.");
      else toast("The undo could not be confirmed. Check your wishlist.");
    } else toast(`${entry.name} couldn't be put back: ${error.message}`);
  }
}

function wishlistUncertain(error) {
  return error.status === 0 || error.status >= 500 || (error.status >= 200 && error.status < 300);
}

function offerWishlistRefresh(view, words) {
  view.needsRefresh = true;
  setWishlistBusy(view, view.busy);
  const refresh = el("button", { type: "button", class: "btn", text: "Check current wishlist", onclick: async () => {
    if (!wishlistActive(view) || !view.needsRefresh || view.busy) return;
    setWishlistBusy(view, true);
    refresh.disabled = true;
    try {
      const data = await readWishlist(view.profile);
      if (!wishlistActive(view)) return;
      view.needsRefresh = false;
      view.data = data;
      updateWishlist(view);
      view.message.textContent = "Current wishlist loaded.";
      view.count.focus({ preventScroll: true });
    } catch (error) {
      if (wishlistActive(view)) offerWishlistRefresh(view, error.message);
    } finally {
      if (wishlistActive(view)) setWishlistBusy(view, false);
    }
  } });
  clear(view.message).append(words, " ", refresh);
}

/** Send one change (body without the profile: add, remove or set); on success show the new list and say
 * words (opts.quiet: no toast, the caller shows its own). Resolves true when it was saved, else
 * {error} with the reason to show. */
async function changeWishlist(view, body, words, opts = {}) {
  if (!wishlistActive(view)) return { error: "This wishlist isn't showing any more. Open it again to make the change." };
  if (view.busy) return { error: "Another change is still being saved. Try again in a moment." };
  if (view.needsRefresh) return { error: "Check the current wishlist before making another change.", refresh: true };
  const trigger = document.activeElement;
  setWishlistBusy(view, true);
  view.message.textContent = body.action === "add" ? `Adding ${body.name}…` : body.action === "remove"
    ? `Removing ${body.name}…` : `Saving ${body.name}…`;
  try {
    const answer = await apiWrite(wishlistPath(view.profile), { profile: view.profile.id, ...body });
    if (!wishlistActive(view)) return { error: "This wishlist isn't showing any more." };
    if (!confirmedWishlist(view.profile, answer, body)) throw new ApiError(0, "The saved wishlist reply could not be verified.");
    // Removing a card halfway down a long list keeps its neighbour in the same place.
    const before = [...view.cards.querySelectorAll(".card-tile")];
    const removed = body.action === "remove" ? before.findIndex((item) => item.dataset.name === body.name) : -1;
    const neighbour = removed >= 0 && (before[removed + 1] || before[removed - 1]);
    const anchor = neighbour && { name: neighbour.dataset.name, top: neighbour.getBoundingClientRect().top };
    view.data = answer;
    view.busy = false;
    updateWishlist(view);
    view.message.textContent = body.action === "remove" && answer.changed === false ? "This card was already off your wishlist." : words;
    if (!opts.quiet) toast(words);
    const next = anchor && [...view.cards.querySelectorAll(".card-tile")].find((item) => item.dataset.name === anchor.name);
    if (next) window.scrollBy(0, next.getBoundingClientRect().top - anchor.top);
    // Repainting removes what had the focus: keep keyboard and screen-reader users on this task.
    if (!trigger || !trigger.isConnected || trigger === document.body) {
      const focus = body.action === "add" && view.matches.length ? view.input
        : (next && next.querySelector(".card-tile-open")) || view.count;
      focus.focus({ preventScroll: true });
    }
    return true;
  } catch (error) {
    const uncertain = wishlistUncertain(error), refresh = uncertain || error.status === 409;
    const message = uncertain ? `The change could not be confirmed. ${error.message}`
      : `The change couldn't be saved: ${error.message}`;
    if (!wishlistActive(view)) return { error: message };
    if (refresh && !opts.inSheet) offerWishlistRefresh(view, message);
    else {
      view.message.textContent = message;
      if (!opts.inSheet) toast(message);
    }
    return { error: message, refresh };
  } finally {
    if (wishlistActive(view)) setWishlistBusy(view, false);
  }
}

async function searchWishlist(view) {
  if (!wishlistActive(view)) return;
  const query = view.input.value.trim(), seq = ++view.searchSeq;
  if (query.length < 2) return;
  view.matches = [];
  clear(view.searchResults);
  view.searchStatus.textContent = "Looking up cards…";
  const current = () => wishlistActive(view) && seq === view.searchSeq && view.input.value.trim() === query;
  try {
    const answer = await api(`/api/cards/search?q=${encodeURIComponent(query)}&limit=8&detail=1`, { wakeHop: false });
    if (!current()) return;
    view.matches = answer.cards || [];
    drawWishlistSearch(view);
    view.searchStatus.textContent = view.matches.length
      ? `${plural(view.matches.length, "matching card")}. Tap a picture to see it big.`
      : "No cards found. Try another name or a shorter spelling.";
  } catch (error) {
    if (current()) view.searchStatus.textContent = `The search didn't work: ${error.message} Try searching again.`;
  }
}

function drawWishlistSearch(view) {
  const saved = new Set((view.data.entries || []).map((entry) => entry.name));
  clear(view.searchResults);
  for (const card of view.matches) {
    const present = saved.has(card.name);
    view.searchResults.append(el("li", { class: "wishlist-search-card" },
      cardRow(card, { qty: null, viewerGroup: "wishlist-search", aside: null }),
      el("button", { type: "button", class: "btn wishlist-mutate",
        text: present ? "Added" : "Add",
        disabled: present || view.busy || view.needsRefresh, "data-present": String(present),
        "aria-label": present ? `${card.name} is already on your wishlist` : `Add ${card.name} to your wishlist`,
        onclick: async () => {
          if (!wishlistActive(view) || view.busy || view.needsRefresh) return;
          const body = { action: "add", name: card.name };
          if (view.exactToggle?.checked) {
            const ctx = { sheet: null };
            const picked = await pickPrinting(card.name, {
              title: `${card.name}: the printing you'd like`,
              onOpen: (picker) => {
                ctx.sheet = picker;
                wishlistSheets.add(ctx);
                picker.dialog.addEventListener("close", () => wishlistSheets.delete(ctx));
              },
            });
            wishlistSheets.delete(ctx);
            if (!picked || !wishlistActive(view)) return;
            if (picked.set) { body.set = picked.set; body.number = picked.number; }
          }
          changeWishlist(view, body, `${card.name} is on your wishlist.`);
        } })));
  }
}
