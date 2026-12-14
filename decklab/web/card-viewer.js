/* Deck Lab's page: the card viewer, a card shown big (decklab/UI-REVIEW.md DK-7 and the owner's request:
"make it easier to view large cards and swipe between them on mobile").

openCardViewer(items, start, opts) shows a list of cards one at a time: on a phone the picture fills the
screen on a dark background, and a swipe left or right (it follows the finger, then snaps: past a fifth
of the width, or a flick) goes to the next or previous card, with "3 / 15" under it. On a wider screen the
card is in the middle with Previous and Next beside it, and the arrow keys (Home and End too) do the same;
Escape closes. A double-faced card has Flip, which shows its back's picture. The card's rules text is a
panel: beside the picture from 1,000 px, behind the Text button on smaller screens. Under the words are the
card's Scryfall rulings, dated and folded away (GET /api/cards/rulings). Above its links, a Game Changer chip and
a fold of the known two-card combos it is a piece of (E9-S37, card-viewer-details.js viewerCombosPart, GET
/api/cards/combos: public card data, no deck or space).
Wherever it's opened, the panel under the list's own chips names the decks of the page's space (the deck page's or
editor's deck's, the Collection page's, else the viewer's own) which hold or want the card, built decks first,
and its free copies there (E1-S29, GET /api/cards/decks),
only for a viewer who may see that space's inventory (viewerUseSpace); a basic land's line says its copies in
decks aren't tracked, as the Card list's In decks column does.
On portrait touch screens Text overlays the picture instead of shrinking it; each new opening starts closed. The cards either side
are already drawn, and the next two are fetched ahead, so a swipe never waits for its picture.

It's a modal <dialog> (the page behind it can't be reached), focus goes to Close and back to whatever
opened it, and it adds a history entry while it's open, so a phone's Back button closes it (the entry
carries its place, history.state.pos, as app.js's entryPos() wants). prefers-reduced-motion: cards change
without sliding.

openCard(card, trigger) is the one-card case every page uses: when trigger was marked with cards-ui.js
viewerItem (cardTile and cardRow do it with opts.viewerGroup), the viewer opens over the trigger's whole
group instead, in page order (the deck page's decklist is the reference: deck.js deckCardRow).

Loaded after core.js; it uses symbols.js, cards-ui.js's viewerGroup, deck.js's manaCost and app.js's
entryPos at run time. app.js's start() calls setUpDialog(). Nothing runs at load.
*/
"use strict";

const VIEWER_SHARE = 0.2;       // a drag past this share of the width turns the card
const VIEWER_FLICK = 0.45;      // px per ms: a flick turns it even when shorter
const VIEWER_SLOP = 10;         // px a press moves before it's a drag
const VIEWER_MS = 240;          // how long a card takes to slide in (the CSS transition's time)
// The card's picture is drawn up to 976 px wide (cards-ui.css .viewer-frame): the large image (672 px wide) for
// most screens, the normal one (488 px) where that's enough.
const VIEWER_SIZES = "(max-width: 599px) 100vw, min(976px, 72vh)";
let viewerDom = null;           // the viewer's elements, made the first time it opens
let viewerState = null;         // the open viewer: its items, the card shown, the drag going on, ...
let viewerTextOpen = false;     // Text stays open from card to card within this opening
let viewerSeq = 0;              // each opening's own mark on its history entry (history.state.cardViewer)
const viewerRulings = new Map(); // card and printing query -> the promise of its ruling answer
const viewerUses = new Map();    // space + card name -> the promise of its decks' answer, for one opening (viewerUsePart)


/** The card overlay every page uses: card big, or card's viewer group (cards-ui.js viewerItem) when trigger
 * belongs to one. trigger gets the focus back afterwards. */
function openCard(card, trigger, opts = {}) {
  if (!card) return null;
  const group = viewerGroup(trigger && typeof trigger.closest === "function" ? trigger.closest("[data-viewer]") : null);
  if (group && group.items[group.index].card === card) return openCardViewer(group.items, group.index, { ...opts, trigger });
  return openCardViewer([card], 0, { ...opts, trigger });
}

/** Shows items (cards, or {card, caption}) in the viewer, starting at items[start]. opts: trigger (what gets
 * the focus back; default the focused element), caption(card, index) (a line for the text panel, for items
 * without their own). Opening it while it's open shows the new list in the same viewer. */
function openCardViewer(items, start = 0, opts = {}) {
  const list = (items || []).map((item) => (item && item.card ? item : item ? { card: item, caption: null } : null))
    .filter((item) => item && item.card);
  if (!list.length) return null;
  const dom = viewerDom || (viewerDom = buildViewer());
  const open = Boolean(viewerState && dom.dialog.open);
  if (!open) {
    viewerTextOpen = false;         // A newly opened list starts with the full picture,
    viewerUses.clear();             // and asks afresh which decks use its cards (a save may have changed them).
  }
  viewerState = {
    items: list, index: Math.max(0, Math.min(list.length - 1, Number(start) || 0)), face: 0,
    caption: typeof opts.caption === "function" ? opts.caption : null,
    trigger: open ? viewerState.trigger : opts.trigger || document.activeElement,
    history: !opts.address && open ? viewerState.history : false, token: open ? viewerState.token : 0,
    commander: opts.commander ?? viewerCommanderContext(), address: opts.address || null,
    profile: state.profile, inventorySpace: opts.inventorySpace || null,
    fromHistory: false, drag: null, settling: false, dragEnded: 0, pressTarget: null,
  };
  resetViewerTrack();
  dom.dialog.classList.toggle("show-text", viewerTextOpen);
  dom.textBtn.setAttribute("aria-pressed", String(viewerTextOpen));
  drawViewer();
  if (!dom.dialog.open) {
    if (typeof dom.dialog.showModal === "function") dom.dialog.showModal();
    else dom.dialog.setAttribute("open", "");
    document.body.classList.add("has-card-dialog");
    if (!opts.address) pushViewerEntry();
  }
  dom.close.focus({ preventScroll: true });
  return viewerState;
}

function closeViewer() {
  if (!viewerDom?.dialog.open) return;
  const closing = viewerState;
  viewerDom.dialog.close();
  // The native close event runs later. Remember the focus the browser returned synchronously.
  if (closing) closing.focusAfterClose = document.activeElement;
}

/** app.js's start(): Back on a phone closes the viewer (its history entry, pushViewerEntry). Only the open
 * viewer's own entry keeps it open: an entry an earlier opening left behind (closed with Close or Escape,
 * then Forward; or a reload or a restored tab on it) loses its mark when the page lands on it, so it can
 * never stop Back from closing a later viewer. */
function setUpDialog() {
  forgetViewerEntry();
  window.addEventListener("popstate", () => {
    if (!viewerState || !viewerDom || !viewerDom.dialog.open) { forgetViewerEntry(); return; }
    if (history.state && history.state.cardViewer === viewerState.token) return;
    viewerState.fromHistory = true;
    closeViewer();
  });
}

/** Takes the viewer's mark off this history entry (its place, pos, stays). */
function forgetViewerEntry() {
  const now = typeof history !== "undefined" ? history.state : null;
  if (!now || typeof now !== "object" || !now.cardViewer || typeof history.replaceState !== "function") return;
  const { cardViewer, ...rest } = now;
  history.replaceState(rest, "");
}

/** A history entry for the open viewer, at the next place (app.js entryPos), so Back closes it. */
function pushViewerEntry() {
  if (pushHistoryEntry({ cardViewer: viewerSeq + 1 }) == null) return;     // core.js
  viewerState.token = ++viewerSeq;
  viewerState.history = true;
}


// ------------------------------------------------------------------ drawing

function buildViewer() {
  const d = {};
  const arrow = (points) => svgEl("svg", { viewBox: "0 0 24 24", width: 28, height: 28, "aria-hidden": "true" },
    svgEl("path", { d: points, fill: "none", stroke: "currentColor", "stroke-width": 2.4, "stroke-linecap": "round", "stroke-linejoin": "round" }));
  d.title = el("h2", { id: "viewer-title", class: "viewer-title" });
  d.flip = el("button", { type: "button", class: "viewer-btn viewer-flip", "aria-pressed": "false", hidden: true,
    onclick: () => flipViewer() }, "Flip");
  d.textBtn = el("button", { type: "button", class: "viewer-btn viewer-text-btn", "aria-pressed": "false",
    "aria-controls": "viewer-text", onclick: () => toggleViewerText() }, "Rules");
  d.close = el("button", { type: "button", class: "viewer-btn viewer-close", "aria-label": "Close", onclick: () => closeViewer() },
    arrow("M6 6l12 12M18 6L6 18"));
  d.prev = el("button", { type: "button", class: "viewer-nav viewer-prev", "aria-label": "Previous card",
    onclick: () => stepViewer(-1) }, arrow("M15 5l-7 7 7 7"));
  d.next = el("button", { type: "button", class: "viewer-nav viewer-next", "aria-label": "Next card",
    onclick: () => stepViewer(1) }, arrow("M9 5l7 7-7 7"));
  d.count = el("p", { class: "viewer-count" });
  // What the list's tile said about the card (deck.js: "Missing", "1 on the way"), always in sight under the
  // counter, so a missing card doesn't look owned once it's big. Build decks puts its tick and printing here too.
  d.marks = el("div", { class: "viewer-marks" });
  d.hint = el("p", { class: "viewer-swipe-hint", text: "Swipe left or right" });
  // Which of the space's decks hold or want the card, and its free copies (viewerUsePart): a row of its own
  // under Previous, the counter and Next (cards-ui.css), so a long line never runs under the buttons.
  d.use = el("div", { class: "viewer-use", role: "region", "aria-label": "Deck use and availability", tabindex: "0" });
  d.use.hidden = true;
  d.foot = el("div", { class: "viewer-foot" }, d.count, d.hint, d.marks);
  d.live = el("p", { class: "sr-only", "aria-live": "polite" });
  d.slides = [-1, 0, 1].map((at) => el("figure", { class: "viewer-slide", "data-at": String(at) }));
  d.track = el("div", { class: "viewer-track" }, d.slides);
  d.stage = el("div", { class: "viewer-stage" }, d.track);
  d.words = el("div");
  d.text = el("section", { id: "viewer-text", class: "viewer-text", "aria-label": "Card text and rulings", tabindex: "-1" });
  d.dialog = el("dialog", { class: "viewer", "aria-labelledby": "viewer-title" },
    el("header", { class: "viewer-head" }, d.title, d.flip, d.textBtn, d.close),
    d.stage, d.prev, d.next, d.foot, d.use, d.text, d.live);
  document.body.append(d.dialog);

  d.dialog.addEventListener("cancel", (e) => { e.preventDefault(); closeViewer(); });    // Escape
  d.dialog.addEventListener("close", viewerClosed);
  d.dialog.addEventListener("keydown", viewerKey);
  // Should the focus ever leave the dialog (to the page's body), the keys still move the cards.
  document.addEventListener("keydown", (e) => {
    if (d.dialog.open && !(e.target && typeof d.dialog.contains === "function" && d.dialog.contains(e.target))) viewerKey(e);
  });
  // A tap on the dark space around the card closes it; on the card, or just after a swipe, it doesn't.
  d.dialog.addEventListener("click", (e) => {
    if (!viewerState) return;
    const target = viewerState.pressTarget || e.target;
    viewerState.pressTarget = null;
    if (Date.now() - viewerState.dragEnded < 400) return;
    if (target === d.dialog || target === d.stage || target === d.track || d.slides.includes(target)) closeViewer();
  });
  // A swipe may start anywhere but a button or a link: on the card, on its words (beside it on a wide screen,
  // under it on a phone) or on the dark space around them, which is most of a wide screen. The dialog takes the
  // pointer once it moves sideways, and a press that moves up or down scrolls the words as before.
  d.dialog.addEventListener("pointerdown", viewerPointerDown);
  d.dialog.addEventListener("pointermove", viewerPointerMove);
  d.dialog.addEventListener("pointerup", viewerPointerUp);
  d.dialog.addEventListener("pointercancel", viewerPointerUp);
  d.dialog.addEventListener("lostpointercapture", viewerPointerUp);
  return d;
}

function drawViewer() {
  const s = viewerState, d = viewerDom, n = s.items.length, item = s.items[s.index], card = item.card;
  const focused = document.activeElement;
  d.dialog.classList.toggle("is-single", n < 2);
  d.title.textContent = card.name;
  d.count.textContent = n > 1 ? `${s.index + 1} / ${n}` : "";
  const atStart = s.index === 0, atEnd = s.index === n - 1;
  // Enable the destination before handing off focus. It may have been disabled on the previous card.
  if (!atStart) d.prev.disabled = false;
  if (!atEnd) d.next.disabled = false;
  if ((atStart && focused === d.prev) || (atEnd && focused === d.next)) {
    const target = n === 1 ? d.close : focused === d.prev ? d.next : d.prev;
    target.focus({ preventScroll: true });
  }
  d.prev.disabled = atStart;
  d.next.disabled = atEnd;
  const back = hasBackPicture(card);
  if (!back) s.face = 0;
  if ((!back && focused === d.flip) || d.stage.contains(focused) || focused === d.use) {
    d.close.focus({ preventScroll: true });
  } else if (focused !== d.text && d.text.contains(focused)) {
    d.text.focus({ preventScroll: true });
  }
  fillSlide(d.slides[0], s.items[s.index - 1], 0, false);
  fillSlide(d.slides[2], s.items[s.index + 1], 0, false);
  drawViewerFace(back);
  add(clear(d.text), card.tokenCard ? [d.words] :
    [d.words, viewerRulingsPart(card), viewerCopiesPart(card), viewerReferencePart(card), viewerCombosPart(card)]);
  // A control in the marks keeps the focus from card to card when it's still there, else Close takes it.
  const held = d.marks.contains(document.activeElement) ? document.activeElement : null;
  const marks = typeof item.status === "function" ? item.status() || [] : [];
  add(clear(d.marks), marks);
  d.marks.hidden = !marks.length;
  if (held) (held.isConnected ? held : d.close).focus({ preventScroll: true });
  viewerUsePart(d.use, card.tokenCard ? null : card);
  d.text.scrollTop = 0;
  d.live.textContent = n > 1 ? `Card ${s.index + 1} of ${n}: ${card.name}` : "";
  // The cards two away too, so a quick run of swipes never waits.
  if (typeof Image === "function") {
    for (const at of [2, -2]) {
      const ahead = s.items[s.index + at];
      const url = ahead && facePicture(ahead.card, 0);
      if (url) {
        const img = new Image(); img.decoding = "async";
        const set = viewerSrcset(url);
        if (set) { img.sizes = VIEWER_SIZES; img.srcset = set; }
        img.src = url;
      }
    }
  }
}

function drawViewerFace(hasBack) {
  const s = viewerState, d = viewerDom, item = s.items[s.index], card = item.card;
  d.flip.hidden = !hasBack;
  d.flip.setAttribute("aria-pressed", String(s.face === 1));
  d.flip.setAttribute("aria-label", s.face === 1 ? "Show the front" : "Show the back");
  fillSlide(d.slides[1], item, s.face, true);
  add(clear(d.words), cardTextParts(card, s.face, item.caption || (s.caption ? s.caption(card, s.index) : null)));
}

/** True when the card's back has a picture of its own (a transform or modal double-faced card). */
function hasBackPicture(card) {
  const faces = card && card.faces;
  return Boolean(faces && faces.length > 1 && faces[1].img && faces[1].img !== faces[0].img);
}

/** The large image of a Deck Lab picture address ("/img/fdn/227/normal" -> ".../large"; the back's too), or
 * null for any other address. */
function viewerLargeUrl(url) {
  return typeof url === "string" && /^\/img\/[^/]+\/[^/]+\/normal(-back)?$/.test(url)
    ? url.replace(/\/normal(-back)?$/, "/large$1") : null;
}

/** The srcset that offers the large image beside the normal one, or "" when there's no large one. */
function viewerSrcset(url) {
  const large = viewerLargeUrl(url);
  return large ? `${url} 488w, ${large} 672w` : "";
}

/** The picture of face (0 the front, 1 the back when it has its own), or null. */
function facePicture(card, face) {
  const faces = card.faces || [];
  if (face === 1 && hasBackPicture(card)) return faces[1].img;
  return card.img || (faces[0] && faces[0].img) || null;
}

/** One of the three slides: item's picture (the small one shows at once, the normal one over it when it
 * comes), or its words when it has no picture (card.no_image: what to say then, for a card with no text to read). Only the middle one (current) is read out. */
function fillSlide(slide, item, face, current) {
  clear(slide);
  if (current) slide.removeAttribute("aria-hidden");
  else slide.setAttribute("aria-hidden", "true");
  if (!item) return;
  const card = item.card;
  const url = facePicture(card, face);
  if (!url) {
    add(slide, [el("div", { class: "viewer-frame viewer-wordcard" }, cardTextParts(card, face, null)),
      current ? el("p", { class: "viewer-status", role: "status", text: card.no_image || "No image is available. You can still read the card text." }) : null]);
    return;
  }
  const f = face === 1 ? card.faces[1] : card.faces && card.faces.length ? card.faces[0] : card;
  const small = face === 1 ? f.img_small : card.img_small || (card.faces && card.faces[0] && card.faces[0].img_small);
  const img = el("img", { class: "viewer-img", alt: current ? `${f.name || card.name}: ${f.type_line || card.type_line || "card"}` : "",
    width: 488, height: 680, decoding: "async", draggable: "false" });
  const frame = el("div", { class: "viewer-frame is-loading",
    style: small ? `background-image: url(${JSON.stringify(small)})` : null }, img);
  const status = current ? el("p", { class: "viewer-status", role: "status" }) : null;
  const retry = current ? el("button", { type: "button", class: "btn viewer-retry", hidden: true, text: "Retry image" }) : null;
  add(slide, [frame, status, retry]);
  loadViewerImage({ img, frame, status, retry }, url);
}

/** Loads url into a slide's picture. A newer load of the same picture makes this one's answer count for
 * nothing, so an old failure never covers a new face. */
function loadViewerImage(parts, url) {
  const { img, frame, status, retry } = parts;
  const request = {};
  img.viewerRequest = request;
  frame.classList.add("is-loading");
  frame.classList.remove("is-failed");
  if (retry && !retry.hidden) {
    retry.setAttribute("aria-disabled", "true");
    status.textContent = "Retrying the image…";
  }
  const finished = (loaded) => {
    if (img.viewerRequest !== request || !img.isConnected) return;
    frame.classList.remove("is-loading");
    frame.classList.toggle("is-failed", !loaded);
    if (!retry) return;
    status.textContent = loaded ? "" : "The image couldn't load. You can still read the card text.";
    if (loaded && document.activeElement === retry) viewerDom.close.focus({ preventScroll: true });
    retry.removeAttribute("aria-disabled");
    retry.hidden = loaded;
  };
  img.onload = () => finished(true);
  img.onerror = () => finished(false);
  if (retry) retry.onclick = () => {
    if (!retry.hidden && retry.getAttribute("aria-disabled") !== "true") loadViewerImage(parts, url);
  };
  // The large picture where the screen can show it (srcset), the normal one otherwise. A retry sets both again.
  const set = viewerSrcset(url);
  img.srcset = "";
  if (set) { img.sizes = VIEWER_SIZES; img.srcset = set; }
  img.src = url;
}

/** The card's words: its caption, then each face's name and cost (a one-face card's name is the viewer's
 * title already, so its cost ends the type line), type line, rules text with its symbols, and power and
 * toughness, loyalty or defense. */
function cardTextParts(card, face, caption) {
  const faces = card.faces && card.faces.length ? card.faces : [card];
  const many = faces.length > 1;
  const flips = hasBackPicture(card);         // a face of its own on each side: say which one the picture is
  return [
    caption ? el("div", { class: "viewer-caption" }, caption) : null,
    faces.map((f, i) => {
      const numbers = [];
      if (f.power != null && f.toughness != null) numbers.push(`Power / toughness: ${f.power} / ${f.toughness}`);
      if (f.loyalty != null) numbers.push(`Starting loyalty: ${f.loyalty}`);
      if (f.defense != null) numbers.push(`Defense: ${f.defense}`);
      const cost = manaCost(f.mana_cost);
      const shown = flips && i === face;
      // A one-face card's name is the viewer's title: its cost goes at the end of the type line.
      return el("div", { class: "viewer-face" + (shown ? " is-shown" : "") },
        many ? el("h3", { class: "viewer-face-name" },
          el("span", {}, f.name || `Face ${i + 1}`, shown ? el("span", { class: "viewer-shown-tag", text: "Shown" }) : null), cost)
          : null,
        el("p", { class: "viewer-type" }, el("span", { text: f.type_line || card.type_line || "" }), many ? null : cost),
        f.oracle_text === undefined ? null
          : f.oracle_text == null ? el("p", { class: "oracle", text: "Card text isn't available in this copy of the card data." })
            : f.oracle_text ? oracleParagraphs(f.oracle_text) : el("p", { class: "oracle", text: "No rules text." }),
        numbers.length ? el("p", { class: "viewer-numbers", text: numbers.join(" · ") }) : null);
    })];
}


/** The shown printing's Scryfall rulings under its words (E1-S25), folded away until opened. */
function viewerRulingsPart(card) {
  const box = el("div", { class: "viewer-rulings" });
  if (!card?.name) return box;
  const query = viewerCardQuery(card).toString();
  const read = async (event) => {
    if (event && !event.currentTarget.isConnected) return;
    const fromRetry = Boolean(event && box.contains(document.activeElement));
    if (event) {
      clear(box).append(el("p", { class: "viewer-rulings-note", role: "status", text: "Checking rulings…" }));
      if (fromRetry) {
        box.setAttribute("tabindex", "-1");
        box.focus({ preventScroll: true });
      }
    }
    let answer = viewerRulings.get(query);
    if (!answer) {
      answer = api(`/api/cards/rulings?${query}`, { wakeHop: false }).then((data) => {
        if (typeof data?.available !== "boolean" || !Array.isArray(data.rulings) ||
            data.rulings.some(ruling => typeof ruling?.text !== "string")) throw new Error();
        if (!data.available) viewerRulings.delete(query);
        return data;
      }).catch((error) => {
        viewerRulings.delete(query);
        return { error };
      });
      viewerRulings.set(query, answer);
    }
    const data = await answer;
    if (!box.isConnected) return;
    const retry = !data.available && data.error?.status !== 404
      ? el("button", { class: "btn", type: "button", text: "Try rulings again", onclick: read }) : null;
    add(clear(box), [viewerRulingsParts(data), retry]);
    if (fromRetry && document.activeElement === box) {
      (retry || box.querySelector("summary") || viewerDom.text).focus({ preventScroll: true });
    }
  };
  read();
  return box;
}

/** What viewerRulingsPart shows for the server's answer (or {error}). */
function viewerRulingsParts(data) {
  if (data.error) {
    return data.error.status === 404 ? null
      : el("p", { class: "viewer-rulings-note", text: "Rulings couldn't load." });
  }
  if (!data.available) return el("p", { class: "viewer-rulings-note", text: "Rulings aren't available yet." });
  const list = data.rulings || [];
  if (!list.length) return null;
  const source = (r) => (r.source === "wotc" ? "Wizards of the Coast" : r.source === "scryfall" ? "Scryfall" : null);
  return el("details", { class: "viewer-rulings-fold" },
    el("summary", {}, `Rulings (${list.length})`),
    el("ol", { class: "viewer-rulings-list" }, list.map((r) => el("li", { class: "viewer-ruling" },
      el("p", { class: "viewer-ruling-meta" }, r.date ? el("time", { datetime: r.date, text: r.date }) : null,
        r.date && source(r) ? " · " : null, source(r)),
      String(r.text || "").split("\n").filter((line) => line.trim())
        .map((line) => el("p", { class: "viewer-ruling-text" }, renderSymbols(line)))))),
    el("p", { class: "viewer-rulings-note" }, "From Scryfall", data.updated ? `, ${data.updated}` : "", "."));
}


// ------------------------------------------------------------- deck use

/** The space whose decks the use line names: the deck page's or editor's deck's, the Collection page's
 * (colSpace), else the page's own space parameter or the viewer's own space (E1-S29: the line shows from every
 * page), and only while the viewer may see that space's inventory (core.js seesInventory, the server's R6d);
 * null otherwise, which asks nothing. */
function viewerUseSpace() {
  if (typeof parseHash !== "function") return null;         // app.js
  if (viewerState && viewerState.profile !== state.profile) return null;
  const { path, params } = parseHash();
  const id = params.get("id");
  const pageSpace = (path === "deck" || path === "edit") && id ? deckSpaceOf(id)
    : path === "collection" ? (typeof colSpace === "function" ? colSpace(params) : params.get("space") || ownSpace())
      : params.get("space") || ownSpace();
  const space = viewerState?.inventorySpace || pageSpace;
  return space && seesInventory(space) ? space : null;
}

/** Fills box with card's use line when the server's answer comes (each card is asked once an opening); only
 * the card still shown gets it, so a quick swipe never shows another card's decks. */
function viewerUsePart(box, card) {
  clear(box);
  box.hidden = true;
  box.classList.remove("is-loading");
  const token = box.useToken = {};
  const space = viewerUseSpace(), name = card && card.name;
  if (!space || !name) return;
  // Keep the line's room while the answer loads (unseen), so the card isn't drawn smaller once it comes.
  box.textContent = "\u00a0";
  box.classList.add("is-loading");
  box.hidden = false;
  const key = `${space}\n${name}`;
  let answer = viewerUses.get(key);
  if (!answer) {
    const query = new URLSearchParams({ name });
    if (space !== HOME_SPACE) query.set("space", space);
    answer = api(`/api/cards/decks?${query}`, { wakeHop: false }).then((data) => {
      if (data?.space && data.space !== space) throw new Error();
      if (data?.inventory_stale && viewerUses.get(key) === answer) viewerUses.delete(key);
      return data;
    }).catch((e) => {
      if (viewerUses.get(key) === answer) viewerUses.delete(key);
      return { error: e };
    });
    viewerUses.set(key, answer);
  }
  answer.then((data) => {
    if (box.useToken !== token || !viewerState || viewerUseSpace() !== space) return;
    const content = viewerUseContent(data);
    clear(box);
    box.classList.remove("is-loading");
    if (content && space !== ownSpace()) box.append(el("p", {text: `${spaceName(space)} collection`}));
    if (content) add(box, content);
    box.hidden = !content;
    box.scrollTop = 0;
  });
}

/** The availability and deck rows already permitted by /api/cards/decks. A refused or missing card has no panel. */
function viewerUseContent(data) {
  const message = text => el("p", {text});
  if (!data || data.error) {
    const status = data && data.error ? data.error.status : 404;
    return status === 403 || status === 404 ? null : [message("Which decks use this card couldn't load.")];
  }
  if (data.basic) return [message("Basic land: its copies in decks aren't tracked.")];
  if (!Array.isArray(data.holds) || !Array.isArray(data.wants) ||
      ![data.owned, data.incoming, data.free].every(Number.isFinite)) return [message("Which decks use this card couldn't load.")];
  const stale = Boolean(data.inventory_stale);
  const parts = stale ? ["Last recorded"] : [];
  if (data.free_estimated === true) parts.push(`${num(data.free)} estimated free`);
  else if (data.owned || data.free) parts.push(`${num(data.free)} ${stale ? "free" : "free now"}`);
  else if (!data.incoming) parts.push("None recorded in this collection");
  if (data.incoming) parts.push(`${num(data.incoming)} on the way`);
  const content = [el("p", {class: "viewer-availability", text: parts.join(" · ")})];
  const row = (deck, verb) => el("li", {},
    deck.id ? el("a", { class: "viewer-use-deck", href: deckHref(deck.id), text: deck.title,
      onclick: (e) => {
        if (e.defaultPrevented || e.button > 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        if (viewerState) viewerState.fromHistory = true;
        forgetViewerEntry();
        closeViewer();
      } }) : el("span", { text: deck.title }),
    el("span", {class: "viewer-use-quantity", text: ` ${verb} ${num(deck.copies)}`}));
  const rows = [...data.holds.map(deck => row(deck, "holds")), ...data.wants.map(deck => row(deck, "wants"))];
  if (rows.length) {
    content.push(el("p", {class: "viewer-use-title", id: "viewer-use-title"}, shellIcon("decks"), "In decks"),
      el("ul", {class: "viewer-use-list", role: "list", "aria-labelledby": "viewer-use-title"}, rows));
  } else if (data.decks_complete === true && !data.more) content.push(message("In no decks"));
  if (data.more) content.push(message("Additional decks use this card."));
  if (data.decks_complete === false) content.push(message("Deck check incomplete"));
  return content;
}


// ----------------------------------------------------------------- moving

function reducedMotion() {
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** The next (dir 1) or previous (-1) card, sliding in unless motion is reduced. */
function stepViewer(dir) {
  const s = viewerState;
  if (!s || s.settling) return;
  const to = s.index + dir;
  if (to < 0 || to >= s.items.length) return;
  settleViewer(dir);
}

function goViewer(index) {
  const s = viewerState;
  if (!s || s.settling || index === s.index || index < 0 || index >= s.items.length) return;
  s.index = index;
  s.face = 0;
  drawViewer();
}

function resetViewerTrack() {
  viewerDom.track.classList.remove("is-settling", "is-dragging");
  viewerDom.track.style.transform = "";
}

/** Ends a move: the track slides to the card dir away (0: back to this one), then the slides are drawn
 * again around the new card with the track back in place, so nothing jumps. */
function settleViewer(dir) {
  const s = viewerState, track = viewerDom.track;
  const done = () => {
    if (viewerState !== s) return;
    resetViewerTrack();
    s.settling = false;
    if (dir) { s.index += dir; s.face = 0; drawViewer(); }
  };
  if (reducedMotion()) { done(); return; }
  s.settling = true;
  track.classList.add("is-settling");
  track.style.transform = `translateX(${-dir * 100}%)`;
  setTimeout(done, VIEWER_MS);
}

function flipViewer() {
  const s = viewerState;
  if (!s || !hasBackPicture(s.items[s.index].card)) return;
  s.face = s.face === 1 ? 0 : 1;
  drawViewerFace(true);
}

function toggleViewerText() {
  viewerTextOpen = !viewerTextOpen;
  viewerDom.dialog.classList.toggle("show-text", viewerTextOpen);
  viewerDom.textBtn.setAttribute("aria-pressed", String(viewerTextOpen));
  // Open: to the words. Closed: back to the button, as the panel's display:none would drop the focus.
  if (viewerTextOpen) viewerDom.text.focus({ preventScroll: true });
  else viewerDom.textBtn.focus({ preventScroll: true });
}

function viewerKey(e) {
  const dialog = viewerDom && viewerDom.dialog;
  if (!viewerState || viewerState.items.length < 2 || !dialog || !dialog.isConnected || keyboardDialog() !== dialog || keyboardMenuOpen()
      || e.defaultPrevented || e.isComposing || e.keyCode === 229 || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey
      || (e.target && e.target.isConnected === false) || keyboardEditing(e.target)) return;
  if ((e.key === "Home" || e.key === "End") && (viewerDom.text.contains(e.target) || viewerDom.use.contains(e.target))) return;
  const moves = { ArrowRight: () => stepViewer(1), ArrowLeft: () => stepViewer(-1),
    Home: () => goViewer(0), End: () => goViewer(viewerState.items.length - 1) };
  if (!moves[e.key]) return;
  e.preventDefault();
  moves[e.key]();
}

// A swipe: the track follows the finger sideways (a press that moves up or down first is left alone), with
// resistance past the first and last cards; let go, and it turns the card or springs back.
function viewerPointerDown(e) {
  const s = viewerState;
  if (!s || s.settling || s.items.length < 2 || e.button > 0 || e.isPrimary === false) return;
  s.pressTarget = null;
  if (viewerDom.use.contains(e.target)) return; // scrolling deck use stays in its own region
  // A press on a button or a link is theirs.
  for (let n = e.target; n && n !== viewerDom.dialog; n = n.parentNode) {
    if (/^(BUTTON|A|INPUT|SELECT|TEXTAREA|SUMMARY)$/.test(n.tagName || "")) return;
  }
  // With a mouse, a drag on the words selects them; only a finger or a pen turns the card from there.
  if (e.pointerType === "mouse" && typeof viewerDom.text.contains === "function" && viewerDom.text.contains(e.target)) return;
  // Remember the original hit: capture retargets a plain tap to the dialog too.
  s.pressTarget = e.target;
  // Capture touch on the whole dialog from the start, including the space beside the image.
  // Vertical gestures can still scroll the text or be cancelled by the browser.
  if (e.pointerType === "touch" || e.pointerType === "pen") {
    try { viewerDom.dialog.setPointerCapture(e.pointerId); } catch (err) { /* pointer already gone */ }
  }
  s.drag = { id: e.pointerId, x: e.clientX, y: e.clientY, dx: 0, mode: null, lastX: e.clientX, lastT: e.timeStamp, v: 0 };
}

function viewerPointerMove(e) {
  const s = viewerState, g = s && s.drag;
  if (!g || e.pointerId !== g.id) return;
  const dx = e.clientX - g.x, dy = e.clientY - g.y;
  if (!g.mode) {
    if (Math.abs(dx) < VIEWER_SLOP && Math.abs(dy) < VIEWER_SLOP) return;
    g.mode = Math.abs(dx) > Math.abs(dy) ? "x" : "y";
    if (g.mode === "x") {
      try { viewerDom.dialog.setPointerCapture(g.id); } catch (err) { /* the pointer is gone already */ }
      viewerDom.track.classList.add("is-dragging");
    }
  }
  if (g.mode !== "x") return;
  if (e.cancelable) e.preventDefault();
  const dt = e.timeStamp - g.lastT;
  if (dt > 0) g.v = 0.7 * ((e.clientX - g.lastX) / dt) + 0.3 * g.v;
  g.lastX = e.clientX;
  g.lastT = e.timeStamp;
  const edge = (dx > 0 && s.index === 0) || (dx < 0 && s.index === s.items.length - 1);
  g.dx = edge ? dx / 3 : dx;
  viewerDom.track.style.transform = `translateX(${g.dx}px)`;
}

function viewerPointerUp(e) {
  const s = viewerState, g = s && s.drag;
  if (!g || e.pointerId !== g.id) return;
  // A touch is captured by the picture under the finger at first; the dialog taking it over
  // (viewerPointerDown/viewerPointerMove) makes the picture lose it, which bubbles here and isn't the end of the drag.
  if (e.type === "lostpointercapture" && e.target !== viewerDom.dialog) return;
  s.drag = null;
  if (g.mode !== "x") return;
  viewerDom.track.classList.remove("is-dragging");
  s.dragEnded = Date.now();
  const width = viewerDom.stage.clientWidth || 1;
  const dir = g.dx < 0 ? 1 : -1;
  const to = s.index + dir;
  // A flick counts when it's fast, recent and the same way as the drag.
  const flick = Math.abs(g.v) > VIEWER_FLICK && Math.sign(g.v) === -dir && e.timeStamp - g.lastT < 100;
  const far = Math.abs(g.dx) > width * VIEWER_SHARE || flick;
  settleViewer(e.type === "pointerup" && far && to >= 0 && to < s.items.length ? dir : 0);
}

function viewerClosed() {
  const s = viewerState;
  if (!s || viewerDom.dialog?.open) return;
  viewerState = null;
  document.body.classList.remove("has-card-dialog");
  resetViewerTrack();
  for (const slide of viewerDom.slides) clear(slide);       // stop any picture still loading
  if (s.history && !s.fromHistory && history.state && history.state.cardViewer === s.token) history.back();
  // If the next page control already received focus, completing the close must leave it there.
  if ((s.focusAfterClose === undefined || document.activeElement === s.focusAfterClose)
      && s.trigger?.isConnected && typeof s.trigger.focus === "function") s.trigger.focus({ preventScroll: true });
  finishCardAddress(s);
}
