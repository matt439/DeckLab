/* The Activity page: who changed what in Deck Lab's database, newest first (GET /api/activity).
 * The server decides which changes and which of their rows each viewer may see (lib/api/activity.py) and words
 * each change as a plain headline ("User1 received the Example Games order: 16 cards") from those rows alone. The
 * page folds multi-row details and offers filters by kind and person (the server
 * filters, so "Load older" keeps to them), and links to the decks, cards (the card viewer) and orders.
 * Candidate inventory edits can open a server-authorized Undo review; only its explicit save writes. */
"use strict";

const ACTIVITY_VIA = { home: "at home", tunnel: "away" };
const ACTIVITY_SOURCES = { cli: "from the command line", sync: "by a sync", migration: "by an import",
  receipt: "by a receipt", test: "by a test" };
// The kinds a change can be filtered by (activity.py's KINDS), with who sees them as an option.
const ACTIVITY_KINDS = [
  { id: "decks", label: "Decks" },
  { id: "collection", label: "Collection" },
  { id: "scans", label: "Scan-to-add batches" },
  { id: "tokens", label: "Tokens" },
  { id: "shopping", label: "Shopping", visible: () => seesHomeInventory(state.may) },
  { id: "wishlist", label: "Wishlist" },
  { id: "sleeves", label: "Sleeves & boxes", visible: () => mayDo("see_accessories") },
  { id: "games", label: "Games" },
  { id: "settings", label: "Settings" },
];
// Sources whose message Deck Lab wrote from the rows themselves: the headline already says it.
const ACTIVITY_OWN_WORDS = ["web", "receipt"];
// A message that is only a command and an id ("receive 2026-01-05-examplegames", "deck tables casual/burn") says
// less than the headline. The id must have a digit or a slash, so a short note written by hand ("fix typo",
// "tuned sideboard plan") is kept.
const ACTIVITY_COMMAND = /^[a-z]+(?: [a-z]+)? (?=[\w.\/-]*[\d\/])[\w.\/-]+$/;
const ACTIVITY_ORDER_TABLES = ["purchase_order", "order_component", "order_card_item", "order_token_item"];

function showActivity(params, token) {
  const filter = activityFilter(params);
  const owner = state.profile, hash = location.hash;
  return load(activityPath(filter), token, (data) => {
    activityCheckPage(data);
    activityDraw(data, token, filter);
  }, { title: "Changes couldn't be loaded", current: () => owner === state.profile && hash === location.hash });
}

/** The filter the address asks for: {kind, actor}, each null for all (an unknown kind is ignored). */
function activityFilter(params) {
  const kind = params.get("kind");
  const actor = params.get("actor");
  return { kind: ACTIVITY_KINDS.some((k) => k.id === kind) ? kind : null,
    actor: actor && /^[a-z0-9-]{1,40}$/.test(actor) ? actor : null };
}

/** The API address for a filter, after an older change set (before) when given. */
function activityPath(filter, before = null) {
  const query = new URLSearchParams();
  if (before != null) query.set("before", before);
  if (filter.kind) query.set("kind", filter.kind);
  if (filter.actor) query.set("actor", filter.actor);
  const text = query.toString();
  return text ? `/api/activity?${text}` : "/api/activity";
}

/** Accept a complete page before touching the visible list or advancing its cursor. */
function activityCheckPage(data, before = null) {
  const olderId = (id) => Number.isSafeInteger(id) && id > 0 && (before === null || id < before);
  if (!Array.isArray(data?.changes) || (data.next !== null && !olderId(data.next))
      || !data.changes.every((change) => change && olderId(change.id) && (data.next === null || data.next <= change.id)
        && typeof change.at === "string" && Number.isFinite(Date.parse(change.at))
        && Array.isArray(change.rows) && change.rows.every((row) => typeof row?.summary === "string"))
      || new Set(data.changes.map((change) => change.id)).size !== data.changes.length) {
    throw new ApiError(0, "Deck Lab didn't return a usable Activity page.");
  }
}

/** The page's own address for a filter (the chips are links, so Back steps through them). */
function activityHref(filter) {
  const query = new URLSearchParams();
  if (filter.kind) query.set("kind", filter.kind);
  if (filter.actor) query.set("actor", filter.actor);
  const text = query.toString();
  return text ? `#/activity?${text}` : "#/activity";
}

/** The first page: the head, the filters, the changes grouped by day, and "Load older" while there are more. */
function activityDraw(data, token, filter = { kind: null, actor: null }) {
  const view = { token, filter, seq: 0, owner: state.profile, profile: state.profile?.id, hash: location.hash, loadedPages: 1,
    next: data.next, days: el("div", { class: "activity-days" }),
    lastDay: null, lastList: null, shown: 0, empty: null, everything: data.everything,
    cards: { ...(data.cards || {}) }, people: new Map(), peopleRow: null };
  const note = el("p", { class: "activity-note", role: "status", "aria-live": "polite", tabindex: "-1" });
  const older = el("button", { type: "button", class: "btn", text: "Load older" });
  view.older = older; view.note = note;
  older.addEventListener("click", () => activityOlder(view, older, note));
  view.peopleRow = el("nav", { class: "activity-filter", "aria-label": "Whose changes" });
  activityAppend(view, data.changes);
  older.hidden = !view.next;
  // The server scans only so far back per answer, so a first page can be empty with more beyond it.
  if (!view.shown) view.empty = activityEmpty(view);
  add($("#main"), [
    pageHead({ title: filter.kind === "scans" ? "Scan-to-add history" : routeH1("activity") }),
    filter.kind === "scans" ? el("p", {text: "Find the batch by date and time. Choose Review undo to see which copies it added. Older batches are identified by their scan filename."}) : null,
    el("div", { class: "activity-layout" },
      el("details", { class: "activity-filters", open: (filter.actor || (filter.kind && filter.kind !== "scans")) ? true : null },
        el("summary", { text: "Filter changes" }),
        el("div", { class: "activity-filter-options" }, activityKinds(filter), view.peopleRow)),
      el("div", { class: "activity-main" }, view.days, view.empty, el("div", { class: "activity-more" }, older, note)))]);
  return view;
}

/** The kind chips: All, then each kind this viewer can have changes of. */
function activityKinds(filter) {
  const kinds = ACTIVITY_KINDS.filter((k) => !k.visible || k.visible());
  const chip = (kind, label) => el("a", { class: "filter-chip", href: activityHref({ ...filter, kind }),
    "aria-current": filter.kind === kind ? "page" : null, text: label });
  return el("nav", { class: "activity-filter", "aria-label": "Kind of change" },
    el("div", { class: "filter-chips filter-chips-scroll" }, chip(null, "All"),
      kinds.map((k) => chip(k.id, k.label))));
}

/** The person chips: Everyone, then each person among the changes shown so far (the one filtered by stays).
 * Only drawn when there's a choice to make. */
function activityPeople(view) {
  const { filter } = view;
  const people = [...view.people];
  if (people.length < 2 && !filter.actor) return;
  const chip = (actor, label) => el("a", { class: "filter-chip", href: activityHref({ ...filter, actor }),
    "aria-current": filter.actor === actor ? "page" : null, text: label });
  let list = view.peopleRow.querySelector(".filter-chips");
  if (!list) {
    list = el("div", { class: "filter-chips filter-chips-scroll" }, chip(null, "Everyone"));
    view.peopleRow.append(list);
  }
  // Older pages only add people. Keep the existing links, including any that have focus.
  list.append(...people.slice(list.children.length - 1).map(([id, name]) => chip(id, name)));
}

/** What the page says while it shows no change, with the one action that helps: there may be more further
 * back (Load older is right below), or there's none at all, or none of this filter's. */
function activityEmpty(view) {
  const box = el("div", { class: "empty activity-empty" }, el("p", { text: activityNothing(view) }));
  if (activityFiltered(view.filter)) box.append(el("a", { class: "btn", href: "#/activity", text: "Show every change" }));
  return box;
}

/** True for a message that is only a command and an id (ACTIVITY_COMMAND); History hides those too. */
function activityCommandOnly(text) { return ACTIVITY_COMMAND.test(String(text || "").trim()); }

function activityFiltered(filter) { return Boolean(filter.kind || filter.actor); }

function activityNothing(view) {
  const filtered = activityFiltered(view.filter);
  if (view.next) {
    return filtered ? "None of these among the latest changes: Load older looks further back."
      : "None you can see among the latest changes: Load older looks further back.";
  }
  if (view.filter.kind === "scans") return "No saved scan-to-add batches match these filters.";
  if (filtered) return "No changes like these.";
  return view.everything ? "Nothing has changed yet." : "Nothing you can see has changed yet.";
}

/** Add changes (newest first) to the page, continuing the last day shown when they start on it.
 * Returns the first card added, or null. */
function activityAppend(view, changes) {
  let first = null;
  for (const change of changes) {
    const when = new Date(change.at);
    const day = activityDayKey(when);
    if (day !== view.lastDay) {
      view.lastDay = day;
      view.lastList = el("ol", { class: "activity-list" });
      view.days.append(el("section", { class: "activity-day" },
        el("h2", { class: "activity-day-head", text: activityDayName(when) }), view.lastList));
    }
    const card = activityCard(change, when, view);
    first = first || card;
    view.lastList.append(el("li", {}, card));
    view.shown += 1;
    if (change.actor && change.actor_name && !view.people.has(change.actor)) {
      view.people.set(change.actor, capitalise(change.actor_name));
    }
  }
  if (view.filter.actor && !view.people.has(view.filter.actor)) {
    const known = (state.profiles || []).find((p) => p.id === view.filter.actor);
    view.people.set(view.filter.actor, known ? known.name : capitalise(view.filter.actor));
  }
  activityPeople(view);
  if (view.shown && view.empty) {
    view.empty.remove();
    view.empty = null;
  }
  return first;
}

/** Where a change's headline goes: its deck's page, or its order's receipt details; null for none. */
function activityLink(link) {
  if (!link) return null;
  if (link.history) return `#/history?id=${encodeURIComponent(link.history)}`;
  if (link.deck) return link.retired ? `#/history?id=${encodeURIComponent(link.deck)}` : deckHref(link.deck);
  if (link.order && seesHomeInventory(state.may)) return `#/receipt?order=${encodeURIComponent(link.order)}`;
  return null;
}

/** One change: its headline, time, recorded reason and links to the Undo review and affected records. */
function activityCard(change, when, view) {
  const where = change.source === "web" ? ACTIVITY_VIA[change.via] : ACTIVITY_SOURCES[change.source];
  const system = change.actor === "system";
  // A system event can have no affected rows. Its authorised message then describes the event itself.
  const event = system && !change.rows.length ? change.message : null;
  const headline = event || change.headline || `${capitalise(change.actor_name || "someone")} made a change`;
  const href = activityLink(change.link);
  const summaries = change.rows.map((row) => row.summary);
  // A message Deck Lab wrote from the rows (a page's save, a receipt) says what the headline says.
  const message = change.message && change.message !== headline && !ACTIVITY_OWN_WORDS.includes(change.source)
    && change.message !== summaries.join("; ") && !activityCommandOnly(change.message) ? change.message : null;
  const rows = activityRows(change, view, href);
  return el("article", { class: "activity-change", "data-activity-id": change.id, tabindex: "-1" },
    el("h3", { class: "activity-headline" }, href ? el("a", { href, text: headline }) : headline),
    el("p", { class: "activity-meta" },
      el("time", { class: "activity-when", datetime: change.at,
        text: system ? `${when.toLocaleDateString(LOCALE, { day: "numeric", month: "short", year: "numeric" })} · ${activityTime(when)}` : activityTime(when) }),
      where ? el("span", { class: "activity-where", text: where }) : null),
    message ? el("p", { class: "activity-message", text: `“${message}”` }) : null,
    change.reason ? el("p", { class: "activity-reason", text: `Why: ${change.reason}` }) : null,
    activityUndoButton(view, change), rows);
}

/** Keep one linked row immediately available. Fold a larger set so its details don't obscure other changes. */
function activityRows(change, view, headlineHref = null) {
  const rows = change.rows;
  if (!rows.length) return null;
  const cards = [];
  const parts = rows.map((row) => activityRow(row, change, view, cards));
  if (rows.length === 1 && !parts[0].matches("a") && !parts[0].matches("button")) return null;
  if (rows.length === 1 && headlineHref && parts[0].matches("a") && parts[0].getAttribute("href") === headlineHref) return null;
  const list = el("ul", { class: "activity-rows" }, parts.map((part) => el("li", {}, part)));
  return rows.length === 1 ? list : el("details", { class: "activity-detail" },
    el("summary", { text: "Affected records" }), list);
}

/** One row: a card it names opens the card viewer (swiping through the change's cards, those folded away
 * included: cards collects them), a deck links to its page, an order to its receipt details; anything else is
 * its summary in words. */
function activityRow(row, change, view, cards = []) {
  const record = row.after || row.before || {};
  const card = activityRowCard(row, record, view);
  if (card) {
    const index = cards.push({ card, caption: row.summary }) - 1;
    const node = cardRow(card, { qty: null, name: row.summary, meta: null, aside: null, opensDialog: true,
      onclick: (e) => {
        const trigger = e.currentTarget;
        if (view.token !== routeToken || view.hash !== location.hash || view.profile !== state.profile?.id
            || !view.days.isConnected || !view.days.contains(trigger)) return;
        // Activity always shows the viewer's own space, regardless of extra address parameters.
        openCardViewer(cards, index, { trigger, inventorySpace: ownSpace() });
      } });
    return viewerItem(node, card, `activity-${change.id}`, row.summary);
  }
  if (row.table === "deck" && record.id) {
    return el("a", { class: "activity-link", href: row.op === "DELETE" ? `#/history?id=${encodeURIComponent(record.id)}` : deckHref(record.id), text: row.summary });
  }
  const order = row.table === "purchase_order" ? record.id : ACTIVITY_ORDER_TABLES.includes(row.table) ? record.order_id : null;
  if (order && row.op !== "DELETE" && seesHomeInventory(state.may)) {
    return el("a", { class: "activity-link", href: `#/receipt?order=${encodeURIComponent(order)}`, text: row.summary });
  }
  return el("span", { text: row.summary });
}

/** The card data the answer sent for a row that names a card (activity.py's card_key), or null. */
function activityRowCard(row, record, view) {
  if (!["collection_card", "watchlist_item", "wishlist_entry"].includes(row.table) || !record.name) return null;
  return view.cards[`${record.name}|${record.set_code || ""}|${record.collector_number || ""}`] || null;
}

/** The next page, after the oldest change shown; an answer for a page left, or an older click, is dropped.
 * When the button had focus and goes (the end of the trail), focus moves to the first change it
 * added, or to the note, rather than falling back to the top of the page. */
async function activityOlder(view, button, note) {
  const ownsView = () => view.token === routeToken && view.hash === location.hash
    && view.owner === state.profile && button.isConnected;
  if (view.undoBusy || view.undoRefreshNeeded || !view.next || !ownsView()) return;
  const seq = ++view.seq;
  const current = () => ownsView() && view.seq === seq;
  const before = view.next;
  const hadFocus = document.activeElement === button;
  button.disabled = true;
  // The spinner goes when the answer's words replace the note's text.
  note.replaceChildren(el("span", { class: "spinner spinner-small", "aria-hidden": "true" }), " Loading older changes…");
  try {
    const data = await api(activityPath(view.filter, before), { wakeHop: current });
    if (!current()) return;
    activityCheckPage(data, before);
    Object.assign(view.cards, data.cards || {});
    const first = activityAppend(view, data.changes);
    view.loadedPages = (view.loadedPages || 1) + 1;
    view.next = data.next;
    button.hidden = !view.next;
    if (view.empty) view.empty.querySelector("p").textContent = activityNothing(view);
    note.textContent = data.changes.length ? (view.next ? "" : "That's every change.")
      : view.next ? "None you can see in that stretch: Load older looks further back." : "There are no older changes.";
    const stillOwned = document.activeElement === button || !document.activeElement || document.activeElement === document.body;
    if (hadFocus && button.hidden && stillOwned) (first || note).focus({ preventScroll: !first });
  } catch (e) {
    if (!current()) return;
    note.textContent = `Older changes couldn't be loaded: ${e.message}`;
  } finally {
    if (current()) {
      button.disabled = false;
      // Disabling it may have dropped the focus: give it back while the button stays.
      const lost = !document.activeElement || document.activeElement === document.body;
      if (hadFocus && !button.hidden && lost) button.focus({ preventScroll: true });
    }
  }
}

function activityDayKey(when) { return `${when.getFullYear()}-${when.getMonth()}-${when.getDate()}`; }

/** "Today", "Yesterday", or the date in words. */
function activityDayName(when) {
  const today = new Date();
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  if (activityDayKey(when) === activityDayKey(today)) return "Today";
  if (activityDayKey(when) === activityDayKey(yesterday)) return "Yesterday";
  return when.toLocaleDateString(LOCALE, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

function activityTime(when) {
  return when.toLocaleTimeString(LOCALE, { hour: "numeric", minute: "2-digit" }).replace(/\s/g, " ");
}
