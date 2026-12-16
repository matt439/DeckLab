/* Deck Lab's page: what every screen uses. The shared word tables and the page's one `state`, the
helpers for elements, storage, numbers and deck ids, the page-error box and the toast, and the API
calls with the loading, "card data isn't ready" and error states around them.

Plain JavaScript with no build step and nothing loaded from the internet. The
Python server (decklab/server.py) serves the page's scripts with index.html
and the stylesheets, and every number on the page comes from its JSON API (the
decklab/lib/api package): the page only lays the answers out.

The page's scripts are classic scripts sharing one scope, all deferred, loaded in this order: the
editor's (editor.js first), matchups.js, matchups-cards.js, then this file, library.js, deck.js,
stats.js, practice.js and app.js (app.js's header says what each holds). Every file after this one
uses its helpers, and so do the editor's, matchups.js and matchups-cards.js once the page is
running. It uses nothing from them at load; at run time load() calls app.js's route(),
afterRender() and showFooter().

Every write (POST, PUT) goes through apiWrite(), which sends the headers the server's write check
wants (JSON and "X-Deck-Lab: 1") and, for a POST, the profile making the change.
*/
"use strict";

const RETRY_SECONDS = 15;           // how often to retry while the card data isn't ready
const STORE = "decklab.";           // prefix of every storage key
const LOCALE = "en-AU";            // date and number presentation stays the same for this install
const BOX_PREFIX = "product/fdn-beginner-box/";     // ids of the ten Beginner Box halves
const SHELL_TOP = 56;               // px of the sticky top bar (48 on a phone): shell.css's --shell-top
const NAV_SPACE = 60 + SHELL_TOP;   // px at the top of a deck page under the top bar and its sticky section nav
const STATUS_WORDS = { idea: "Idea", building: "Building", built: "Built" };
/** Whether a deck of this status may hold sleeves and a deck box: one being built or built, never an idea
 * (lib/decks HOLDER_STATUSES). */
function holdsKit(status) { return status === "building" || status === "built"; }
const FORMAT_WORDS = { casual: "60-card", commander: "Commander", product: "Products" };
const COLOUR_WORDS = { W: "white", U: "blue", B: "black", R: "red", G: "green", C: "colourless" };
const POLL_MS = 1000;           // how often to ask how a practice run or a matchup is getting on

const HOME_SPACE = "home";      // the shared pool's space (lib/spaces.py); a person's space is their profile id
const HOME_KINDS = ["casual", "commander", "product", "pairing"];   // first parts of a home deck id

const state = {
  profiles: [],           // GET /api/profiles: the visitor's own space's profiles, plus public spaces' by name (E10-S38)
  admins: [],             // GET /api/profiles' admins: their display names only, for "Ask Alex" wording (adminWords)
  profile: null,          // {id, name, role, space, collector} for this visit
  me: null,               // GET /api/me: {profile, name, remote, may}
  may: null,              // what this visitor may change (permissions.summary on the server); see mayDo()
  remote: false,          // over the tunnel: the login picks the profile, and there's no switching
  forcedTheme: null,      // ?theme= for screenshots
  simulations: null,      // GET /api/simulations for this visitor (version.js renderSimulations)
  status: null,           // the last GET /api/status answer (version.js renderVersionStatus)
  library: null,          // the last /api/decks answer, for re-filtering without a fetch
  cards: new Map(),       // card name -> card data, for the deck on screen
  scroll: new Map(),      // hash -> scroll position, restored when coming back
  practiceSetup: {},      // kind -> the practice games last shown (play, draw, multiplayer)
  saved: null,            // {hash, answer}: the save just made (editor-save.js), shown once on its deck page
                          // (editor-deckpage.js)
  colNotice: null,        // collection.js: what a change said, for the view drawn again after it
  crumb: null,            // {href, label}: this page's way back (crumb()), shown in the phone's top bar too
  firstRender: true,
};
let routeToken = 0;       // bumped on every route change, so a slow answer can't draw over a newer page
const libraryAnswerOwners = new WeakMap();

/** All saved-data changes invalidate the same cache group; an old in-flight answer cannot refill it. */
function invalidateLibrary() {
  state.library = null; state.libraryGauntlet = null;
  state.libraryEpoch = (state.libraryEpoch || 0) + 1;
}

function cacheLibrary(answer) {
  if (!answer) { invalidateLibrary(); return null; }
  const owner = answer && libraryAnswerOwners.get(answer);
  if (owner && owner.profile !== state.profile) return null;
  if (owner?.unverified) return answer;       // existing stale-data UI may show it, but it never becomes a fresh cache
  if (owner && owner.epoch !== (state.libraryEpoch || 0)) return null;
  state.library = answer;
  return answer;
}

function noteRevisions(answer, options = {}) {
  if (typeof changesNoteRevisions === "function") changesNoteRevisions(answer, options);
}


// ------------------------------------------------------------------ helpers

function $(selector) { return document.querySelector(selector); }

/** An element: el("a", {href: "#", class: "x", text: "hi"}, child, ...). Text is
 * always set as text, never parsed as HTML (names come from files and Scryfall). */
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  setProps(node, props);
  return add(node, children);
}

/** An SVG element, the same way. */
function svgEl(tag, props, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  setProps(node, props);
  return add(node, children);
}

function setProps(node, props) {
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key === "class") node.setAttribute("class", value);
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    // Through the style object, never a style="" attribute: the page's Content-Security-Policy
    // (style-src 'self', lib/server_http.py) drops an attribute's styles but allows these (E11-S63).
    else if (key === "style" && node.style) node.style.cssText = String(value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
}

function add(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false || child === "") continue;
    node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

function clear(node) { node.replaceChildren(); return node; }

function storage(kind) {
  // Storage can be blocked (private windows, headless runs): never let that break the page.
  return {
    get(key, onFailure = null) { try { return window[kind].getItem(STORE + key); } catch (e) { return onFailure; } },
    set(key, value) { try { window[kind].setItem(STORE + key, value); return true; } catch (e) { return false; } },
    remove(key) { try { window[kind].removeItem(STORE + key); return true; } catch (e) { return false; } },
  };
}
const local = storage("localStorage");
const session = storage("sessionStorage");

/** 22 -> "22", 14.5 -> "14.5", 24.657 -> "24.66". */
function num(x, digits = 2) {
  if (x == null || Number.isNaN(x)) return "?";
  if (Number.isInteger(x)) return String(x);
  return x.toFixed(digits).replace(/0+$/, "").replace(/\.$/, "");
}

/** The configured currency (config.json's "currency", E11-S53; /api/status's pricing): "AUD" until it's read. */
function priceCurrency() {
  const pricing = typeof state !== "undefined" && state && state.status && state.status.pricing;
  return pricing && typeof pricing.currency === "string" ? pricing.currency : "AUD";
}

/** Its sign in amounts: "A$" for AUD, "€" for EUR, else the code and a space. */
function priceSymbol() {
  const pricing = typeof state !== "undefined" && state && state.status && state.status.pricing;
  return pricing && typeof pricing.symbol === "string" && pricing.symbol ? pricing.symbol : "A$";
}

function aud(x) { return x == null ? "no price" : `${priceSymbol()}${x.toFixed(2)}`; }

/** The currency an API answer's estimates are in (E11-S53): its `currency`, which the server sends only when it
 * isn't AUD, so a missing one is AUD (never priceCurrency(): a stale status mustn't relabel an AUD answer). */
function ansCurrency(a) { return a && typeof a.currency === "string" && a.currency ? a.currency : "AUD"; }

/** An amount in a given currency: "A$1.20" for AUD, the configured sign for it ("€1.20"), else "SEK 1.20". */
function moneyIn(x, code) {
  if (x == null) return "no price";
  const sign = code === "AUD" ? "A$" : code === priceCurrency() ? priceSymbol() : `${code} `;
  return `${sign}${x.toFixed(2)}`;
}

/** An API answer's amount in that answer's own currency (ansCurrency), never the status's: a page that keeps an
 * answer across a Settings change, or reads a new answer before its status poll, still labels it rightly. */
function ansMoney(x, a) { return moneyIn(x, ansCurrency(a)); }

/** The sign of an answer's currency, for headings: "A$", the configured sign when it's that one ("€"), else "SEK". */
function ansSign(a) {
  const code = ansCurrency(a);
  return code === "AUD" ? "A$" : code === priceCurrency() ? priceSymbol().trim() : code;
}

/** "Estimates in AUD: Scryfall's cheapest non-foil printing at 1 USD = 1.4237 AUD (ECB rate of …), prices pulled …."
 * in the answer's currency (ansCurrency). */
function estimateRateWords(a) {
  const code = ansCurrency(a);
  return `Estimates in ${code}: Scryfall's cheapest non-foil printing at 1 USD = ${num(a.rate, 4)} ${code} (ECB rate of ${a.rate_date}), prices pulled ${a.price_date}.`;
}

/** A shop's own listing, postage or queue reference price: always the shop's AUD, never converted, so "A$"
 * whatever the configured currency (E11-S53: MTGMate and Games Portal list in AUD). */
function listedAud(x) { return x == null ? "no price" : `A$${x.toFixed(2)}`; }

function plural(n, one, many) { return `${num(n)} ${n === 1 ? one : (many || one + "s")}`; }

/** A line of facts joined by "·" that wraps cleanly: each fact stays whole, and a line never starts with a "·"
 * (each fact carries its dot in front, and the one that starts a line has it clipped off: components.css
 * .fact-line). cls: the line's own class; parts: strings or nodes. */
function factLine(cls, parts) {
  return el("span", { class: `fact-line ${cls || ""}`.trim() }, el("span", { class: "fact-line-in" },
    parts.filter((p) => p != null && p !== "").map((part, i) =>
      // The first fact's dot is always clipped: an empty one of the same width keeps the words clean.
      el("span", { class: "fact" }, el("span", { class: "fact-sep", "aria-hidden": "true", text: i ? " · " : "" }), part))));
}

/** {text, count} naming tokens and reminders on one line, each name once: "Raccoon token", "Dragon or Treasure
 * tokens, The Monarch" (joiner "or"), "Dragon and Treasure tokens" (joiner "and"). The token names share one
 * "tokens"; an emblem or a reminder is named by itself; past three names the rest are counted in words
 * ("and 2 more"), never "+2", which reads like a counter. count is how many different names there are. */
function tokenNamesWords(tokenNames, otherNames, joiner) {
  const once = (list) => Array.from(new Set(list || []));
  const tokens = once(tokenNames), others = once(otherNames).filter((n) => !tokens.includes(n));
  const join = (list) => list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} ${joiner} ${list[list.length - 1]}`;
  const keepT = tokens.slice(0, 3), keepO = others.slice(0, 3 - keepT.length);
  const extra = tokens.length + others.length - keepT.length - keepO.length;
  const groups = keepT.length ? [`${join(keepT)} ${tokens.length > 1 ? "tokens" : "token"}`] : [];
  groups.push(...keepO);
  return { text: groups.join(", ") + (extra ? ` and ${extra} more` : ""), count: tokens.length + others.length };
}

/** 0.8563 -> "85.6%"; tiny and nearly-certain chances say so rather than round to 0 or 100. */
function pct(x, digits = 1) {
  if (x == null || Number.isNaN(x)) return "?";
  const v = x * 100;
  const step = 10 ** -digits;
  if (v > 0 && v < step / 2) return `<${step.toFixed(digits)}%`;
  if (v < 100 && v >= 100 - step / 2) return `>${(100 - step).toFixed(digits)}%`;
  return `${v.toFixed(digits)}%`;
}

/** A chance as a whole percentage, for chart caps and table cells: "86%", "<1%", ">99%". */
function pctShort(x) { return pct(x, 0); }

function thousands(n, options) { return Number(n).toLocaleString(LOCALE, options); }

function capitalise(text) { return text ? text[0].toUpperCase() + text.slice(1) : text; }

function status(kind, text) { return el("span", { class: `status status-${kind}`, text }); }

function sleep(ms) { return new Promise((resolve) => setTimeout(resolve, ms)); }

/** A progress bar: {node, set(share)}, share from 0 to 1. label names it for screen readers; tag is
 * "span" for one inside a link. */
function progressBar(label, tag = "div") {
  const fill = el("span", { class: "progress-fill" });
  const node = el(tag, { class: "progress", role: "progressbar", "aria-label": label,
    "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": 0 }, fill);
  return {
    node,
    set(share) {
      const n = Math.round(Math.max(0, Math.min(1, share || 0)) * 100);
      fill.style.width = `${n}%`;
      node.setAttribute("aria-valuenow", String(n));
    },
  };
}

// Beginner Box pairings: "pairing/<half>+<half>", where a half is the last part of its id
// ("product/fdn-beginner-box/cats" -> "cats"). Either order names the same 40 cards.

/** The pairing of two halves, by their ids. */
function pairingId(halfA, halfB) {
  const part = (id) => id.split("/").pop();
  return `pairing/${part(halfA)}+${part(halfB)}`;
}

/** A deck id from the address bar, where a "+" typed into it reads as a space. */
function addressDeckId(id) {
  return id && id.startsWith("pairing/") ? id.replace(/ /g, "+") : id;
}

/** A pairing's two half names (["cats", "vampires"]), or null for any other deck id. */
function pairingHalves(id) {
  id = addressDeckId(id);
  return id && id.startsWith("pairing/") ? id.slice("pairing/".length).split("+") : null;
}

/** A deck id to compare with another: a pairing's halves in one order. */
function sameDeckId(id) {
  const halves = pairingHalves(id);
  return halves ? `pairing/${[...halves].sort().join("+")}` : id;
}

function deckHref(id, version) {
  return `#/deck?id=${encodeURIComponent(id)}&v=${version || "target"}`;
}

function note(...paragraphs) {
  return el("div", { class: "note" }, el("div", {}, paragraphs.map((p) => el("p", {}, p))));
}

function dismissibleWarning(box, label = "Dismiss warning", onDismiss = null) {
  box.classList.add("warning-dismissible");
  box.append(el("button", { type: "button", class: "btn btn-quiet warning-dismiss",
    "aria-label": label, title: label, onclick: () => {
      box.hidden = true;
      onDismiss?.();
    } }, typeof uiIcon === "function" ? uiIcon("close", 16) : "×"));
  return box;
}

function warningsBox(warnings, title) {
  if (!warnings || !warnings.length) return null;
  return dismissibleWarning(el("div", { class: "box box-warn" }, el("h2", { text: title }),
    el("ul", {}, warnings.map((w) => el("li", { text: w })))));
}

/** Put my changes to a row (mine, from base) on top of someone else's (theirs), field by field over keys:
 * a field only I changed takes mine, one only they changed takes theirs, and one we both changed
 * differently is a clash to choose ({key, mine, theirs}). Values compare as text. Used by the
 * Accessories and Tokens pages when a save meets a newer list. */
function rebaseFields(mine, base, theirs, keys) {
  const row = {}, clashes = [];
  for (const key of keys) {
    const m = String(mine[key] ?? ""), b = String(base[key] ?? ""), t = String(theirs[key] ?? "");
    if (m === b) row[key] = t;
    else {
      row[key] = m;
      if (t !== b && t !== m) clashes.push({ key, mine: m, theirs: t });
    }
  }
  return { row, clashes };
}

function sourceLink(sources, id) {
  const s = sources && sources[id];
  if (!s) return null;
  return el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", text: s.title });
}

/** Call draw(width) now and whenever host's width changes (charts are drawn to fit). */
function fitWidth(host, draw) {
  let last = 0;
  const redraw = () => {
    const width = Math.floor(host.clientWidth);
    if (width > 0 && width !== last) { last = width; draw(width); }
  };
  redraw();
  if ("ResizeObserver" in window) new ResizeObserver(redraw).observe(host);
}


// ------------------------------------------------- spaces and permissions

/** Every space: home first, then each person's (a profile whose space isn't home), by name. */
function spaceList() {
  const people = state.profiles.filter((p) => p.space && p.space !== HOME_SPACE)
    .map((p) => ({ id: p.space, name: p.name }))
    .filter((s, i, all) => all.findIndex((t) => t.id === s.id) === i);
  return sortSpaces([{ id: HOME_SPACE, name: "Home" }, ...people]);
}

/** Spaces in the one order every page uses: home first, then each person's by name. */
function sortSpaces(spaces) {
  const name = (s) => (s.id === HOME_SPACE ? "" : String(s.name || s.id));
  return [...spaces].sort((a, b) => (a.id === HOME_SPACE ? -1 : b.id === HOME_SPACE ? 1 : name(a).localeCompare(name(b))));
}

/** The spaces whose collection and tokens the visitor may see (seesInventory), home first. */
function seenSpaces() {
  return spaceList().filter((s) => seesInventory(s.id));
}

/** Who to ask for what only an admin does: "Alex" (GET /api/profiles' admins, the one name a member is told,
 * E10-S38), "Alex or Sam" for two, else "an admin". */
function adminWords() {
  const names = (state.admins || []).filter(Boolean);
  if (!names.length) return "an admin";
  return names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}`;
}

/** "Home", or the person's name ("Jordan") for their space. */
function spaceName(id) {
  if (!id || id === HOME_SPACE) return "Home";
  const found = spaceList().find((s) => s.id === id);
  return found ? found.name : capitalise(id);
}

/** A deck's space from its id: "jordan/casual/elves" -> "jordan"; a home id ("casual/elves") -> "home". */
function deckSpaceOf(id) {
  const first = String(id || "").split("/")[0];
  return !first || HOME_KINDS.includes(first) ? HOME_SPACE : first;
}

/** The visitor's own space: a person's, or home. */
function ownSpace() {
  return (state.profile && state.profile.space) || HOME_SPACE;
}

/**
 * Temporary permissions while /api/me is unavailable. Home collection writes need the
 * collector flag from the server's roster. Server administration is a separate role.
 */
function deriveMay(profile) {
  const admin = profile?.role === "admin";
  const own = profile ? profile.space || HOME_SPACE : null;
  const collector = Boolean(own && (own === HOME_SPACE ? profile.collector === true : own === profile.id));
  const homeOrders = admin && collector && own === HOME_SPACE;
  return { admin, runs: true, accessories: collector, receipts: homeOrders, products: homeOrders, orders: homeOrders,
    see_accessories: collector, see_inventory: own ? [own] : [], see_home_records: own === HOME_SPACE,
    spaces: collector ? [own] : [], deck_spaces: collector ? [own] : [],
    audit_spaces: profile?.id && (collector || own === HOME_SPACE && profile.shared_audits === true) ? [own] : [],
    create: collector ? [{ space: own, player: null }] : [] };
}

/** True when the visitor may see a space's collection and tokens (/api/me's "may".see_inventory).
 * Without an answer yet, nothing is hidden. */
function seesInventory(space) {
  const seen = state.may ? state.may.see_inventory : null;
  return !Array.isArray(seen) || seen.includes(space || HOME_SPACE);
}

/** Use the capability supplied for this action, including for an administrator. */
function mayDo(key) {
  const may = state.may;
  if (!may) return true;
  if (key === "see_accessories") return may.see_accessories !== false;
  if (key === "accessories") return may.accessories === true && may.see_accessories !== false;
  return Boolean(may[key]);
}

/** The spaces in which the current collector can change the collection and tokens. */
function canEditSpace(space) {
  const may = state.may;
  return !may || (may.spaces || []).includes(space || HOME_SPACE);
}

/** Scan-to-add starts in the signed-in collector's own inventory. */
function canScanNewCopies(space = ownSpace(), profile = state.profile, may = state.may) {
  return Boolean(profile?.id) && space === (profile.space || HOME_SPACE)
    && (may || deriveMay(profile)).spaces?.includes(space) === true;
}

/** Packing always uses the signed-in collector's own editable space. */
function canPackCollection(space = ownSpace()) {
  return Boolean(state.profile?.id) && space === ownSpace() && canEditSpace(space);
}

/** A home participant can audit the shared physical cards. Older servers only support collector audits. */
function canAuditCollection(space = ownSpace(), profile = state.profile, may = state.may) {
  if (!profile?.id || space !== (profile.space || HOME_SPACE)) return false;
  const capabilities = may || deriveMay(profile);
  return (capabilities.audit_spaces ?? capabilities.spaces ?? []).includes(space);
}

/** A physical box audit belongs to an ordinary deck in the viewer's space. */
function ownBoxDeck(id) {
  if (typeof id !== "string" || !canAuditCollection(deckSpaceOf(id))) return false;
  const localId = ownSpace() === HOME_SPACE ? id : id.slice(ownSpace().length + 1);
  return /^(casual|commander)\/[^/]+$/.test(localId);
}

/** True when the visitor may change a deck: a library summary, a deck page's summary or an editor view
 * ({space, read_only}). Products and pairings are never changed in place. Each collector edits the decks of their own space. */
function canEditDeck(deck) {
  if (!deck || deck.read_only) return false;
  const may = state.may;
  if (!may) return true;
  const space = deck.space || deckSpaceOf(deck.id);
  return (may.deck_spaces || []).includes(space);
}

/** canEditDeck for a deck known only by its id: looked up in the last library answer. */
function canEditDeckId(id) {
  if (!state.may) return true;
  const deck = state.library && (state.library.decks || []).find((d) => d.id === id);
  return deck ? canEditDeck(deck) : false;
}

/** Collection targets from /api/me for creating a deck. */
function createTargets() {
  const may = state.may;
  if (!may) return spaceList().map((s) => ({ space: s.id, player: null }));
  return may.create || [];
}


// ------------------------------------------------- routes, names, titles

/* Every page's one name (decklab/UI-REVIEW.md 2.2), and where it sits: the routes table drives the top bar and
the phone's tab bar (shell.js), the crumbs, document.title and who sees which page. A route is
  {path, label (in the nav), h1 (the page heading), title (the tab title), icon (shell.js's ICONS),
   nav: "main" (the top bar and the phone's tab bar) | "more" (the More menu and sheet) | "account" (the avatar
   menu and phone's More sheet), task (group label in More),
   visible(profile, may) (absent: everyone), parent (a child page's parent route)}.
Pages refine the tab title with their subject (setTitle). */
const ROUTES = [
  { path: "library", label: "Decks", h1: "Decks", title: "Decks", icon: "decks", nav: "main" },
  { path: "collection", label: "Collection", h1: "Collection", title: "Collection", icon: "collection", nav: "main" },
  { path: "audit", label: "Scan", h1: "Scan tools", title: "Scan", icon: "scan", nav: "main",
    visible: (profile, may) => canAuditCollection(profile?.space || HOME_SPACE, profile, may)
      || canScanNewCopies(profile?.space || HOME_SPACE, profile, may) },
  { path: "shopping", label: "Shopping", h1: "Shopping", title: "Shopping", icon: "shopping", nav: "main",
    visible: profile => Boolean(profile) },
  { path: "activity", label: "Changes & undo", h1: "Changes & undo", title: "Changes & undo", icon: "activity", nav: "more" },
  { path: "help", label: "Help", h1: "Help", title: "Help", icon: "help", nav: "more" },
  { path: "visibility", label: "Who sees what", h1: "Who sees what", title: "Who sees what", icon: "visibility", nav: "account",
    visible: (profile, may) => Boolean(profile) && Boolean(may && may.visibility && may.visibility.length) },
  { path: "settings", label: "Administration", h1: "Administration", title: "Administration", icon: "settings", nav: "account",
    visible: (profile, may) => isAdminProfile(profile, may) },
  // Child pages: reached from a page above, never from the nav.
  { path: "assembly", label: "Pack decks", h1: "Pack decks", title: "Pack decks", parent: "collection" },
  { path: "tokens", label: "Tokens", h1: "Tokens", title: "Tokens", parent: "collection" },
  { path: "accessories", label: "Sleeves & boxes", h1: "Sleeves & boxes", title: "Sleeves & boxes", parent: "collection" },
  { path: "deck", label: "Deck", h1: "Deck", title: "Deck", parent: "library" },
  { path: "box-review", label: "Review box", h1: "Review box", title: "Review box", parent: "deck" },
  { path: "edit", label: "Edit deck", h1: "Edit deck", title: "Edit deck", parent: "deck" },
  { path: "new", label: "New deck", h1: "New deck", title: "New deck", parent: "library" },
  { path: "history", label: "History", h1: "History", title: "Deck history", parent: "deck" },
  { path: "compare", label: "Compare decks", h1: "Compare decks", title: "Compare decks", parent: "library" },
  { path: "variant", label: "Test of a change", h1: "Test of a change", title: "Test of a change", parent: "deck" },
  { path: "receipt", label: "Receive delivery", h1: "Receive delivery", title: "Receive delivery", parent: "shopping" },
  { path: "matchup", label: "Matchup", h1: "Matchup", title: "Matchup", parent: "deck" },
  { path: "forge-pods", label: "Simulate a four-player pod", h1: "Four-player Commander simulations",
    title: "Four-player Commander simulations", parent: "deck" },
];

/** The route of a path ("library", "deck", ...); the library's for an unknown one, as route() shows it. */
function routeFor(path) {
  return ROUTES.find((r) => r.path === path) || ROUTES[0];
}

/** The route a page belongs to in the nav: itself for a top-level page, else its nearest parent with a place
 * in the nav (a deck page is under Decks, a receipt under Shopping). */
function routeSection(path) {
  let route = routeFor(path);
  for (let step = 0; !route.nav && route.parent && step < 5; step += 1) route = routeFor(route.parent);
  return route;
}

/** True when the visitor may see a route (its visible() with the profile chosen and /api/me's "may"). */
function routeVisible(route, profile = state.profile, may = state.may) {
  return !route.visible || Boolean(route.visible(profile, may));
}

/** The routes of one nav group ("main", "more", "account") that the visitor sees, in order. */
function navRoutes(group, profile = state.profile, may = state.may) {
  return ROUTES.filter((r) => r.nav === group && routeVisible(r, profile, may));
}

/** A route's heading ("Build decks"), for the pages' h1. */
function routeH1(path) { return routeFor(path).h1; }

/** Whether a "may" lets its visitor see home's records: the shared queue, orders and receipts
 * ("may".see_home_records, the home profiles only, E10-S29; an older server's answer by see_inventory). */
function seesHomeInventory(may) {
  if (may && typeof may.see_home_records === "boolean") return may.see_home_records;
  if (!state.profile || ownSpace() !== HOME_SPACE) return false;
  const seen = may?.see_inventory;
  return !Array.isArray(seen) || seen.includes(HOME_SPACE);
}

/** True for an admin profile (config.json's role); with no roles at all, by /api/me's "may" as before. The role
 * decides wherever the page is opened, as the server's checks do (lib/permissions.py). */
function isAdminProfile(profile = state.profile, may = state.may) {
  if (profile && profile.role) return profile.role === "admin";
  return !may || Boolean(may.admin);
}

/** Each run's server answer decides Stop: its starter, a participant's space, or an admin. Older answers
 * without a per-run decision retain the admin-only fallback. The server rechecks every stop. */
function mayStopRuns(run = null, profile = state.profile, may = state.may) {
  if (!profile) return false;
  return typeof run?.may_stop === "boolean" ? run.may_stop : isAdminProfile(profile, may);
}

/** The tab title, "Boros Burn – Deck Lab" (just "Deck Lab" for none); the phone's top bar shows it too. */
function setTitle(text) {
  document.title = text ? `${text} – Deck Lab` : "Deck Lab";
  const shown = document.getElementById("topbar-title");
  if (shown) shown.textContent = text || "Deck Lab";
}

/** The behavior for a scrollIntoView or scrollTo the page makes itself: "smooth", or "auto" (a jump) when the
 * device asks for reduced motion (E11-S55). */
function scrollBehaviour() {
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
}

/* Current deck plans and older recorded lists share these names in history, boxes and simulation evidence. */
const LIST_NAME = { target: "Planned list", owned: "Alternative list" };

/** The name for a saved list version; lower: "planned list", inside a sentence. */
function listName(version, lower = false) {
  const name = LIST_NAME[version] || LIST_NAME.target;
  return lower ? name[0].toLowerCase() + name.slice(1) : name;
}

/** A child page's way back, top left: "← Shopping", "← Boros Burn" (named after the parent). The phone's top
 * bar shows the same link (shell.js), so the page's own copy is hidden there. */
function crumb(href, label) {
  state.crumb = { href, label };
  if (typeof syncShellBack === "function") syncShellBack();
  return el("nav", { class: "crumbs shell-crumb", "aria-label": "Breadcrumb" },
    el("a", { href }, typeof uiIcon === "function" ? uiIcon("arrowLeft", 16) : null, el("span", { text: label })));
}

/** A page's head: an optional crumb ([href, label]), the h1 and a one-line description, then one primary
 * action and the rest in a "More" menu (menuButton's items). Returns the nodes to add. */
function pageHead({ crumb: back = null, title, description = null, primary = null, more = null, id = null, badge = null } = {}) {
  const extra = (more || []).filter(Boolean);
  return [
    back ? crumb(back[0], back[1]) : null,
    el("div", { class: "page-head page-head-actions" },
      el("div", {}, badge ? el("div", { class: "page-head-title" }, el("h1", { id, text: title }), badge)
        : el("h1", { id, text: title }), description ? el("p", { text: description }) : null),
      primary || extra.length ? el("div", { class: "actions page-head-buttons" }, primary,
        extra.length ? menuButton("More", extra) : null) : null),
  ];
}

/** Text entry owns its keys, including descendants of an editable region. A nearer contenteditable=false
 * boundary restores ordinary controls; native text inputs still own their editing keys there. */
function keyboardEditing(target) {
  if (target && target.isContentEditable) return true;
  for (let node = target; node; node = node.parentNode) {
    if (/^(INPUT|SELECT|TEXTAREA)$/.test((node.tagName || node.tag || "").toUpperCase())) return true;
    const editable = node.getAttribute && node.getAttribute("contenteditable");
    if (editable != null) return editable.toLowerCase() !== "false";
  }
  return false;
}

let keyboardLastDialog = null;
document.addEventListener("focusin", (event) => {
  for (let node = event.target; node; node = node.parentNode) {
    if ((node.tagName || node.tag || "").toUpperCase() === "DIALOG" && (node.open || node.getAttribute("open") !== null)) {
      keyboardLastDialog = node; return;
    }
  }
});

/** The native dialog which owns focus (the top layer). Remember focus order for BODY restoration: a
 * reusable viewer may have opened above a sheet which is later in DOM order. */
function keyboardDialog() {
  const dialogs = Array.from(document.querySelectorAll("dialog")).filter((node) => node.isConnected
    && (node.open || node.getAttribute("open") !== null));
  for (let node = document.activeElement; node; node = node.parentNode) {
    if (dialogs.includes(node)) { keyboardLastDialog = node; return node; }
  }
  if (dialogs.includes(keyboardLastDialog)) return keyboardLastDialog;
  return dialogs[dialogs.length - 1] || null;
}

/** A menu in a hidden ancestor or closed dialog does not own keys. */
function keyboardShown(node) {
  if (!node || !node.isConnected) return false;
  for (let at = node; at; at = at.parentNode) {
    if (at.hidden) return false;
    if ((at.tagName || at.tag || "").toUpperCase() === "DIALOG" && !at.open && at.getAttribute("open") === null) return false;
  }
  return true;
}

/** The two shared menu implementations use the same keyboard boundary. A body-mounted overflow menu
 * remembers its anchor so a menu opened by a dialog belongs to that dialog too. */
function keyboardMenuOwns(menu) {
  if (!keyboardShown(menu) || (menu.keyboardAnchor && (!menu.keyboardAnchor.isConnected || menu.keyboardAnchor.disabled
      || menu.keyboardAnchor.getAttribute("aria-disabled") === "true"))) return false;
  const dialog = keyboardDialog();
  return !dialog || dialog.contains(menu) || Boolean(menu.keyboardAnchor && dialog.contains(menu.keyboardAnchor));
}

function keyboardMenuOpen() {
  const menus = new Set([...document.querySelectorAll("[role=menu]"), ...document.querySelectorAll("[data-popover]")]);
  return Array.from(menus).some(keyboardMenuOwns);
}

const keyboardMenuButtons = new WeakSet();

/** After a menu choice returns focus here, held Enter/Space must not reopen it. */
function keyboardMenuButton(button) {
  if (keyboardMenuButtons.has(button)) return;
  keyboardMenuButtons.add(button);
  button.addEventListener("keydown", (event) => {
    if (!event.repeat || (event.key !== "Enter" && event.key !== " ") || event.defaultPrevented
        || event.isComposing || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey
        || !button.isConnected || button.disabled || !button.contains(event.target) || keyboardEditing(event.target)) return;
    const dialog = keyboardDialog();
    if (!dialog || dialog.contains(button)) event.preventDefault();
  });
}

let menuSeq = 0;

/** A button that opens a menu of actions under it ("More ▾", a row's "⋯"). items: {label, href} links and
 * {label, onclick} buttons ({danger, current} optional), and "sep" for a line between groups. Esc, a click
 * outside and choosing an item close it; the arrow keys move through it. aria names a button whose label
 * is only a symbol. */
function menuButton(label, items, { aria = null, buttonClass = "btn btn-secondary" } = {}) {
  const id = `menu-${++menuSeq}`;
  const menu = el("div", { class: "menu", id, role: "menu", hidden: true },
    items.filter(Boolean).map((item) => {
      if (item === "sep") return el("div", { class: "menu-sep", role: "separator" });
      const props = { role: "menuitem", class: item.danger ? "menu-danger" : null, text: item.label,
        "aria-current": item.current ? "page" : null };
      return item.href ? el("a", { ...props, href: item.href, onclick: () => closeMenus() })
        : el("button", { ...props, type: "button", onclick: (event) => {
          closeMenus(); if (button.isConnected) button.focus(); item.onclick(event);
        } });
    }));
  const button = el("button", { type: "button", class: `${buttonClass} menu-button`, "aria-haspopup": "menu",
    "aria-expanded": "false", "aria-controls": id, "aria-label": aria },
    label, el("span", { class: "menu-caret", "aria-hidden": "true" }));
  return el("span", { class: "menu-wrap" }, wireMenu(button, menu), menu);
}

/** Shared keyboard handler for both popover menus (wireMenu) and overflow menus (openMenu):
 * ArrowDown, ArrowUp, Home, End, Escape, Tab, skipping disabled/hidden items and ignoring modifiers or edits. */
function menuKeyNavigate(menu, event, { items, onClose, tabCloses = true, onTabOut = null, preventScroll = false }) {
  if (!keyboardMenuOwns(menu) || !menu.contains(event.target) || keyboardEditing(event.target)
      || event.defaultPrevented || event.isComposing || event.keyCode === 229
      || event.altKey || event.ctrlKey || event.metaKey || (event.shiftKey && event.key !== "Tab")) return;
  // A held activation must not choose again when the menu returns focus to its button. Navigation may repeat.
  if (event.repeat && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); return; }
  if (event.key === "Tab") {
    if (tabCloses) onClose(false);
    else if (onTabOut) onTabOut();
    return;
  }
  if (event.key === "Escape") { event.preventDefault(); onClose(true); return; }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  const list = items();
  if (!list.length) return;
  const at = list.indexOf(document.activeElement);
  const next = event.key === "Home" ? 0
    : event.key === "End" ? list.length - 1
      : event.key === "ArrowDown" ? (at < 0 ? 0 : (at + 1) % list.length)
        : (at < 0 ? list.length - 1 : (at - 1 + list.length) % list.length);
  event.preventDefault();
  list[next].focus(preventScroll ? { preventScroll: true } : undefined);
}

/** Open a popover from its button. Action menus use arrows, Home and End between items. A panel of ordinary
 * controls (the account panel) follows native tab order until focus leaves it. */
function wireMenu(button, menu) {
  function closeAfterTab(event) {
    if (!menu.hidden && !menu.contains(event.relatedTarget)) closeMenus();
  }
  menu.setAttribute("data-popover", "");
  keyboardMenuButton(button);
  button.addEventListener("click", () => {
    const dialog = keyboardDialog();
    if (!button.isConnected || button.disabled || button.getAttribute("aria-disabled") === "true"
        || !menu.isConnected || (dialog && !dialog.contains(button))) return;
    const opening = menu.hidden;
    closeMenus();
    if (!opening) return;
    menu.hidden = false;
    keepInWindow(menu);
    button.setAttribute("aria-expanded", "true");
    const eligible = (item) => keyboardShown(item) && !item.disabled && item.getAttribute("aria-disabled") !== "true"
      && (!item.getClientRects || item.getClientRects().length > 0);
    const first = Array.from(menu.querySelectorAll("[role=menuitem]")).find(eligible)
      || Array.from(menu.querySelectorAll("button")).find(eligible) || Array.from(menu.querySelectorAll("a")).find(eligible);
    if (first && first.focus) first.focus();
  });
  menu.addEventListener("keydown", (event) => {
    if (!button.isConnected) return;
    menuKeyNavigate(menu, event, {
      // An item a stylesheet hides at this width takes no focus.
      items: () => [...menu.querySelectorAll("[role=menuitem]")].filter((item) => !item.disabled
        && item.getAttribute("aria-disabled") !== "true" && (!item.getClientRects || item.getClientRects().length > 0)),
      onClose: (refocus) => { closeMenus(); if (refocus) button.focus(); },
      tabCloses: menu.getAttribute("role") === "menu",
      onTabOut: () => menu.addEventListener("focusout", closeAfterTab, { once: true }),
    });
  });
  return button;
}

/** Shift an open menu sideways so it stays 8 px inside the window (a More at the right end of a row would
 * otherwise run off the edge). Its CSS place is kept; only a translate is added. */
function keepInWindow(menu) {
  if (!menu.style || !menu.getBoundingClientRect || !document.documentElement) return;
  menu.style.translate = "";
  const box = menu.getBoundingClientRect(), width = document.documentElement.clientWidth;
  if (!(width > 0) || !(box.width > 0)) return;
  const shift = box.right > width - 8 ? Math.max(width - 8 - box.right, 8 - box.left) : box.left < 8 ? 8 - box.left : 0;
  if (shift) menu.style.translate = `${Math.round(shift)}px 0`;
}

/** Close every open popover menu. */
function closeMenus() {
  for (const menu of document.querySelectorAll("[data-popover]")) {
    if (typeof menu.closePopover === "function") { menu.closePopover(); continue; }
    if (menu.hidden) continue;
    menu.hidden = true;
    for (const button of document.querySelectorAll(`[aria-controls="${menu.id}"]`)) {
      button.setAttribute("aria-expanded", "false");
    }
  }
}

// A click anywhere but in an open menu or on its own button closes it; so does Esc. Only a popover's own
// button is left to its handler (which opens or closes it): other things with aria-haspopup, such as card
// rows and tiles that open the card viewer, close an open menu like any other click.
// On a touch screen the tap that closes a menu does only that: it isn't also a tap on whatever was under the
// finger (a deck tile, a link), which the person couldn't see was there. A mouse click goes on through.
document.addEventListener("click", (event) => {
  const target = event.target;
  if (target && target.closest && (target.closest("[data-popover]") || opensPopover(target.closest("[aria-controls]")))) return;
  const open = [...document.querySelectorAll("[data-popover]")].some((menu) => !menu.hidden);
  closeMenus();
  if (open && coarsePointer()) { event.preventDefault(); event.stopPropagation(); }
}, true);

/** True on a touch screen (the primary pointer is a finger). */
function coarsePointer() {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(pointer: coarse)").matches;
}

/** True when button is the button of a popover menu (wireMenu's): its aria-controls names a [data-popover]. */
function opensPopover(button) {
  if (!button) return false;
  const menu = document.getElementById(button.getAttribute("aria-controls"));
  return Boolean(menu && menu.getAttribute("data-popover") !== null);
}
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || event.defaultPrevented || event.isComposing || event.keyCode === 229
      || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || keyboardEditing(event.target)) return;
  const menu = Array.from(document.querySelectorAll("[data-popover]")).find(keyboardMenuOwns);
  if (!menu) return;
  const anchor = document.querySelector(`[aria-controls="${menu.id}"]`);
  closeMenus();
  if (anchor && anchor.isConnected) anchor.focus();
  event.preventDefault();
});


// ------------------------------------------------- history entries: Back closes

/** A new history entry at the same address, at the next place (app.js entryPos), marked with mark ({cardViewer}
 * or {sheet}), so a phone's Back closes what opened it instead of leaving the page. Returns the entry's place, or
 * null where history can't take one. A mark left on the entry this one starts from is dropped. The page's only
 * pushState: everything else replaces. */
function pushHistoryEntry(mark) {
  if (typeof history === "undefined" || typeof history.pushState !== "function") return null;
  const here = typeof entryPos === "function" ? entryPos() : history.length - 1;
  const now = history.state && typeof history.state === "object" ? history.state : {};
  const { cardViewer, sheet, ...rest } = now;
  history.pushState({ ...rest, pos: here + 1, ...mark }, "");
  return here + 1;
}

// The open sheets that have a history entry, oldest first: {token, pos, close, done, fromHistory}.
const sheetEntries = [];
let sheetEntrySeq = 0;
let sheetBackWired = false;

/** Gives an opening sheet (openSheet's, the phone's More sheet) a history entry, so Back closes it; close() is
 * how to close it. Returns the entry for releaseSheetEntry, or null without history. An entry a closed sheet left
 * behind (it closed and something else opened before Back could step off it) is reused rather than stacked. */
function pushSheetEntry(close) {
  if (typeof history === "undefined" || typeof history.pushState !== "function") return null;
  if (!sheetBackWired && typeof window !== "undefined" && window.addEventListener) {
    sheetBackWired = true;
    // Back (or Forward) onto an earlier place closes the sheets opened after it, the newest first.
    window.addEventListener("popstate", () => {
      const s = history.state;
      const pos = s && typeof s === "object" && typeof s.pos === "number" ? s.pos : -1;
      for (const entry of [...sheetEntries].reverse()) {
        if (entry.pos > pos && !entry.done) { entry.fromHistory = true; entry.close(); }
      }
      const current = history.state;
      const liveSheet = current?.sheet && sheetEntries.some(entry => entry.token === current.sheet && !entry.done);
      if (current?.sheet && !liveSheet) {
        const { sheet, ...rest } = current;
        history.replaceState(rest, ""); // A closed historical mark is a page again, not a reusable live sheet.
      }
      if (!liveSheet && !current?.cardViewer && typeof editorSheetHistoryLanded === "function") editorSheetHistoryLanded(current?.pos);
    });
  }
  const entry = { token: ++sheetEntrySeq, pos: null, close, done: false, fromHistory: false };
  const now = history.state && typeof history.state === "object" ? history.state : null;
  if (now && now.sheet && typeof now.pos === "number" && !sheetEntries.some((e) => e.token === now.sheet)) {
    history.replaceState({ ...now, sheet: entry.token }, "");
    entry.pos = now.pos;
  } else {
    entry.pos = pushHistoryEntry({ sheet: entry.token });
  }
  if (entry.pos == null) return null;
  sheetEntries.push(entry);
  return entry;
}

/** A sheet with an entry has closed. Closed by Back, there's nothing more to do; closed any other way, Back steps
 * off its entry, unless the page has already moved on (a link in it, a save that went to another page). */
function releaseSheetEntry(entry) {
  if (!entry || entry.done) return;
  entry.done = true;
  sheetEntries.splice(sheetEntries.indexOf(entry), 1);
  if (entry.fromHistory) return;
  setTimeout(() => {
    if (history.state && history.state.sheet === entry.token) history.back();
  }, 0);
}

/** A link inside a sheet with an entry: the sheet's entry becomes the link's page (location.replace), so Back
 * from there goes to the page under the sheet, not to the sheet's entry first. Call it from the dialog's click. */
function sheetLinkClick(event, entry, close) {
  if (!entry || entry.done || event.defaultPrevented || event.button > 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
  const link = event.target && event.target.closest ? event.target.closest("a[href^='#']") : null;
  if (!link || link.target || !(history.state && history.state.sheet === entry.token)) return;
  event.preventDefault();
  entry.fromHistory = true;           // its entry is taken over, not stepped off
  close();
  location.replace(link.getAttribute("href"));
}


// ------------------------------------------------------------ errors, toast

function showPageError(error) {
  const failure = pageFailure(error);
  const detail = el("p", { text: failure.message });
  const box = el("div", { class: "box box-crit" },
    el("h2", { text: "Something went wrong on this page" }),
    detail,
    el("div", { class: "actions" }, el("button", { type: "button", class: "btn", text: "Reload the page",
      onclick: () => location.reload() })));
  const errors = $("#page-errors");
  while (errors.children.length >= 3) errors.children[0].remove();
  errors.append(box);
  if (failure.reference) failure.sent.then(sent => {
    if (!sent && detail.isConnected) detail.textContent += " This reference is only on this device; keep it for the admin.";
  });
}

/** A masked browser/cross-origin report has no information linking it to our page code.
 * Keep it in the console; real exceptions and reports with a source still use the page panel. */
function opaqueWindowError(event) {
  return /^Script error\.?$/i.test((event.message || "").trim())
    && !event.filename && !event.lineno && !event.colno && !event.error;
}

window.addEventListener("error", (event) => {
  if (opaqueWindowError(event)) {
    console.warn("Browser reported an opaque script error; no page source was supplied.", event);
    return;
  }
  showPageError(event.error);
});
window.addEventListener("unhandledrejection", (event) => {
  showPageError(event.reason);
});

let toastTimer = 0;
function toast(message) {
  // One visible toast at a time: clear any active undo toast when a plain toast replaces it.
  const undo = document.getElementById("toast-undo");
  if (undo) { clearTimeout(undo.timer); clear(undo); }
  const box = $("#toast");
  if (!box) return;
  box.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.textContent = ""; }, 5000);
}


// --------------------------------------------------------------------- API

class ApiError extends Error {
  /** data: the whole error answer, for its extra keys ("blocks", "conflict"). */
  constructor(status, message, data) { super(message); this.status = status; this.data = data || null; }
}

/** The JSON answer of a Deck Lab API call; ApiError(status, message) otherwise. Every call names the
 * profile chosen (X-Deck-Lab-Viewer), so on the home network the server answers with what that profile
 * sees: its own and the shared sleeves, deck boxes and playmats (through the tunnel the login decides).
 * options.poll: true for a call a timer makes (not the viewer): it's marked X-Deck-Lab-Poll: 1, so the
 * server doesn't count it as use and a PC that sleeps when idle may sleep (wake-on-request).
 * options.wakeHop: false for a call that counts as use but must stay on the page (a watched run's
 * refresh), or a function that checks whether a read still belongs to the current view. Only a read
 * the viewer made (no poll, not aborted, method GET or HEAD) that can't reach the PC may open the page
 * through the wake gate; a write never does (its draft stays on the page). */
async function api(path, options = {}) {
  let response;
  const method = String(options.method || "GET").toUpperCase();
  const cacheOwner = {profile: state.profile, epoch: state.libraryEpoch || 0};
  const revisionOwner = typeof changeRequestOwner === "function" ? changeRequestOwner() : null;
  const viewer = state.profile ? { "X-Deck-Lab-Viewer": state.profile.id } : {};
  const { poll, wakeHop, binary, ...fetchOptions } = options;
  const marked = poll === true ? { "X-Deck-Lab-Poll": "1" } : {};
  try {
    response = await fetch(path, { ...fetchOptions,
      headers: { Accept: "application/json", ...viewer, ...marked, ...(options.headers || {}) } });
  } catch (e) {
    const aborted = (e && e.name === "AbortError") || Boolean(options.signal && options.signal.aborted);
    const method = String(options.method || "GET").toUpperCase();
    const read = method === "GET" || method === "HEAD";
    const mayWake = typeof wakeHop === "function" ? wakeHop : undefined;
    if (!aborted && read && poll !== true && wakeHop !== false && await openWakeGate(mayWake)) {
      throw new ApiError(0, WAKING_MESSAGE);
    }
    throw new ApiError(0, "The Deck Lab server can't be reached. Check that it's running on the PC " +
      "and that this device is on the home network.");
  }
  if (binary === true && response.ok) return response.blob();
  let data = null;
  try { data = await response.json(); } catch (e) { /* not JSON: handled below */ }
  if (!response.ok) {
    throw new ApiError(response.status, (data && data.error) || `The server answered ${response.status}.`, data);
  }
  if (data === null) throw new ApiError(response.status, "The server's answer wasn't JSON.");
  const epoch = state.libraryEpoch || 0;
  const observed = revisionOwner && typeof changesFromHeader === "function" ? changesFromHeader(response, revisionOwner, method, poll === true) : null;
  if (/^\/api\/decks(?:\?|$)/.test(path) && data && typeof data === "object") {
    if (cacheOwner.epoch === epoch || observed === "current") cacheOwner.epoch = state.libraryEpoch || 0;
    cacheOwner.unverified = observed === "unknown";
    libraryAnswerOwners.set(data, cacheOwner);
  }
  return data;
}

/** A write to the Deck Lab API: JSON with the header the server's write check needs (so another web
 * page open on the phone can't make changes), and for a POST the profile making the change. options:
 * api()'s poll and wakeHop. */
function apiWrite(path, body, method = "POST", options = {}) {
  const multipart = typeof FormData === "function" && body instanceof FormData;
  const data = !multipart && method === "POST" ? { profile: state.profile && state.profile.id, ...body } : body;
  const { poll, wakeHop, signal } = options || {};
  const headers = multipart ? { Accept: "application/json", "X-Deck-Lab": "1" }
    : { Accept: "application/json", "Content-Type": "application/json", "X-Deck-Lab": "1" };
  return api(path, {
    method,
    headers,
    body: multipart ? data : JSON.stringify(data),
    ...(poll === undefined ? {} : { poll }),
    ...(wakeHop === undefined ? {} : { wakeHop }),
    ...(signal === undefined ? {} : { signal }),
  });
}

/** Waiting: a spinner and words ending in "…" ("Loading…", "Working out the plan…"). small: the inline
 * size, for a part of a page or a sheet rather than the whole page. */
function loadingBox(text, { small = false } = {}) {
  return el("p", { class: small ? "loading loading-small" : "loading", role: "status" },
    el("span", { class: small ? "spinner spinner-small" : "spinner", "aria-hidden": "true" }), text || "Loading…");
}

/** An empty list: one line, and at most the one action that fills it (an element, or null). live: the
 * list emptied because of a search or a filter the viewer just changed, so say so. */
function emptyBox(line, action = null, { live = false } = {}) {
  return el("div", { class: "empty", role: live ? "status" : null }, el("p", { text: line }), action);
}

/** A pane with nothing chosen yet: one quiet line ("Pick a card to see its copies."). */
function noneSelected(line) {
  return el("p", { class: "none-selected", text: line });
}

/** A part of a page (not the page itself) that couldn't be loaded: one line saying what, the server's
 * reason, and Try again when retry is given. Announced. */
function loadFailed(what, error, retry = null) {
  const failure = error ? pageFailure(error) : null;
  const reason = failure ? ` ${failure.message}${error.status ? ` (error ${error.status})` : ""}` : "";
  return el("div", { class: "note note-crit load-failed", role: "alert" },
    el("p", { text: `${what} couldn't be loaded.${reason}` }),
    retry ? el("button", { type: "button", class: "btn", text: "Try again", onclick: () => retry() }) : null);
}

/** Fetch path and hand the answer to draw(); a list of paths is fetched at once, and draw() gets the
 * list of answers. Shows a loading state; while the card data isn't ready (503) it says so and retries;
 * any other error shows the server's message (errorBox), the database being down included (a 503 with
 * reason "database": waiting for the card data wouldn't help). token: the route it's for. title and back
 * (errorBox's) are for that error. back can choose the link from the error. current optionally checks
 * that the viewer and address still match. */
async function load(path, token, draw, { title = "This page couldn't be loaded", back, cardWaitAction, current } = {}) {
  const main = $("#main");
  const isCurrent = () => token === routeToken && (!current || current());
  const read = (url) => current ? api(url, { wakeHop: isCurrent }) : api(url);
  clear(main).append(loadingBox());
  let waited = false;
  for (;;) {
    try {
      const data = Array.isArray(path) ? await Promise.all(path.map(read)) : await read(path);
      if (!isCurrent()) return;
      clear(main);
      draw(data);
      afterRender();
      if (waited) showFooter();       // the card data has arrived: say so at the bottom too
      return;
    } catch (e) {
      if (!isCurrent()) return;
      if (!(e instanceof ApiError)) throw e;
      if (e.status === 503 && e.data?.reason !== "database") {
        waited = true;
        const waking = e.data?.reason === "waking";
        await waitForCards(main, waking ? WAKING_MESSAGE : e.message, token,
          waking ? "Deck Lab is waking up" : e.data?.reason === "off" ? "Deck Lab is off" : "The card data isn't ready yet",
          e.data?.reason === "card_data" ? cardWaitAction?.() : null);
        if (!isCurrent()) return;
        continue;
      }
      clear(main).append(errorBox(title, e, route, typeof back === "function" ? back(e) : back));
      afterRender();
      return;
    }
  }
}

/** An error in place of a page: the message, "Try again" (retry; none when it's null, or when loading
 * the page again can't help: a bad address, 400, or something that isn't there, 404; another retry,
 * like Deck Lab's start-up, is always offered), and a way back: back is [href, words], or null for none
 * (the default when retry is null: the box is in a sheet or a part of a page, so there's nowhere to go back to). */
function errorBox(title, error, retry = route, back = retry === null ? null : ["#/library", "Back to the library"]) {
  const code = error.status ? ` (error ${error.status})` : "";
  const again = retry && (retry !== route || (error.status !== 400 && error.status !== 404));
  const way = back ? el("a", { class: again ? "btn" : "btn btn-primary", href: back[0], text: back[1] }) : null;
  return el("div", { class: "box box-crit", role: "alert" },
    el("h2", { class: "box-head", text: title }),
    el("p", { text: pageFailure(error).message + code }),
    again || way ? el("div", { class: "actions" },
      again ? el("button", { type: "button", class: "btn btn-primary", text: "Try again", onclick: () => retry() }) : null,
      way) : null);
}

/** What the page says while the PC is asleep and being woken (a 503 with reason "waking" from the off
 * page's Worker, wake-on-request). */
const WAKING_MESSAGE = "Deck Lab is waking up. This usually takes under a minute.";

/** The wake gate on the home network (config.json's "wake" "gate", sent in /api/status to home
 * pages), kept on the device so it's known even when the PC no longer answers. Called with each real
 * /api/status answer: one without a gate forgets the stored one. */
function rememberWakeGate(gate) {
  if (typeof gate === "string" && /^https?:\/\//.test(gate)) local.set("wakeGate", gate);
  else local.remove("wakeGate");
}

/** How long the gate has to answer /__status before the page gives up on it. */
const WAKE_GATE_TIMEOUT_MS = 3000;

/** When something the viewer did can't reach the PC at home, it's probably asleep: open the same page
 * through the wake gate, which wakes the PC and comes back. Only when the gate answers /__status (a CORS
 * read it allows only from the PC's own origin) naming this page's origin as the PC it sends back to, so
 * a stale or foreign gate never takes the page anywhere. Timer polls never do this (an open tab must let
 * the PC sleep), nor twice within a minute. Resolves true when it's on its way to the gate. */
async function openWakeGate(current = () => true) {
  const gate = local.get("wakeGate");
  if (!gate || navigator.onLine === false || !current()) return false;
  let url;
  try { url = new URL(gate); } catch (e) { return false; }
  if (url.origin === location.origin) return false;
  const tried = Number(session.get("wakeGateTried") || 0);
  if (Date.now() - tried < 60000) return false;
  const controller = new AbortController();
  const deadline = setTimeout(() => controller.abort(), WAKE_GATE_TIMEOUT_MS);
  try {
    const answer = await fetch(url.origin + "/__status", { mode: "cors", cache: "no-store", signal: controller.signal });
    if (!answer.ok) return false;
    const status = await answer.json();
    if (!status || typeof status.pc !== "string" || status.pc !== location.origin) return false;
  } catch (e) {
    return false;
  } finally {
    clearTimeout(deadline);
  }
  if (!current()) return false;
  session.set("wakeGateTried", String(Date.now()));
  location.assign(url.origin + location.pathname + location.search + location.hash);
  return true;
}

/** Show why the card data isn't ready (or, with reason "off" from the off page's Worker, that Deck Lab
 * isn't running at home; with "waking", that the PC is being woken), count down, and resolve when it's
 * time to retry. */
function waitForCards(main, message, token, title = "The card data isn't ready yet", action = null) {
  return new Promise((resolve) => {
    let left = RETRY_SECONDS;
    const counter = el("span", { text: String(left) });
    let timer = 0;
    const done = () => { clearInterval(timer); resolve(); };
    clear(main).append(el("div", { class: "box box-info", role: "status" },
      el("h2", { text: title }),
      el("p", { text: message }),
      el("p", {}, "Trying again in ", counter, " seconds."),
      el("div", { class: "actions" }, el("button", { type: "button", class: "btn", text: "Try now", onclick: done }), action)));
    timer = setInterval(() => {
      if (token !== routeToken) return done();
      left -= 1;
      counter.textContent = String(Math.max(left, 0));
      if (left <= 0) done();
    }, 1000);
  });
}
