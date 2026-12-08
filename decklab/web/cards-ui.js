/* Deck Lab's page: the shared card pieces (decklab/UI-REVIEW.md 2.3, WP5; decklab/UI-KIT.md says how
to use them). A card tile (cardTile: the picture with its copies, a state slot, foil sheen, name, one meta
line and chips), a card row (cardRow: thumbnail, copies, name and meta, the cost), a token tile
(tokenTile), the viewer groups that let the card viewer (card-viewer.js) swipe between the cards a page
shows, and the shared printing picker (pickPrinting).

A card here is what the API sends for one (lib/api/card_lookup.py _card_json): name, mana_cost, type_line,
oracle_text, img and img_small (Deck Lab's /img/ addresses, or null), faces, power and so on. A piece made
without a card (a name Scryfall doesn't know) is drawn as words only, and opens nothing.

Loaded after core.js; it uses deck.js's cardThumb, manaCost and peekable, card-viewer.js's openCard and
editor.js's openSheet once the page is running. Nothing runs at load.
*/
"use strict";

const CARD_RATIO = 680 / 488;           // a card's height over its width
const TILE_SIZES = "(max-width: 599px) 33vw, (min-width: 2200px) 196px, 180px";   // a .card-tile's picture


// ------------------------------------------------------------ viewer groups

// An element on the page -> {card, caption, status} it shows in the card viewer. Elements marked with the same
// data-viewer group open the viewer over each other, in the order they're on the page.
const viewerCards = new WeakMap();

/** Marks node as showing card in viewer group (a name for the list, such as "deck"): a click that calls
 * openCard(card, node) opens the viewer on it, with the group's other cards a swipe or an arrow key away.
 * caption: a line or two for the viewer's text ("4 copies · FDN 227"). status: a function giving the chips the
 * viewer shows under its counter, always in sight (the tile's "Missing", "1 on the way"), or null. Returns node. */
function viewerItem(node, card, group, caption = null, status = null) {
  if (card && group) {
    viewerCards.set(node, { card, caption, status });
    node.setAttribute("data-viewer", group);
  }
  return node;
}

/** The cards of node's viewer group in page order, and node's place in it: {items, index}, or null when
 * node isn't in a group. Elements that aren't shown (display: none, a folded list) are left out. */
function viewerGroup(node) {
  const group = node && node.getAttribute ? node.getAttribute("data-viewer") : null;
  if (!group || !viewerCards.has(node)) return null;
  const nodes = Array.from(document.querySelectorAll("[data-viewer]")).filter((n) => n.getAttribute("data-viewer") === group
    && viewerCards.has(n) && (n === node || !n.getClientRects || n.getClientRects().length > 0));
  const index = nodes.indexOf(node);
  return index < 0 ? null : { items: nodes.map((n) => viewerCards.get(n)), index };
}


// -------------------------------------------------------------- pictures

/** A card's front name, for one line ("Delver of Secrets // Insectile Aberration" -> "Delver of Secrets"). */
function frontName(name) { return String(name || "").split(" // ")[0]; }

/** A card's picture for a tile: the small image, and the normal one where the tile is drawn bigger than
 * 146 px (sizes, as for <img sizes>). The words under it show while it loads and if it can't. large: an
 * address of a bigger picture (672 px wide) to offer too; if it fails, the small and normal ones are offered
 * instead, and only a failure after that leaves the words. */
function tilePicture(card, sizes, name, large = null) {
  const words = el("span", { class: "card-tile-text" },
    el("b", { text: card ? card.name : name }),
    card && card.mana_cost ? manaCost(card.mana_cost, true) : null,
    card && card.type_line ? el("small", { text: card.type_line }) : null);
  if (!card || !card.img_small) return [words];
  const usual = card.img ? `${card.img_small} 146w, ${card.img} 488w` : null;
  const big = usual && large ? `${usual}, ${large} 672w` : null;
  const img = el("img", { class: "card-tile-img", alt: "", loading: "lazy", decoding: "async", draggable: "false",
    src: card.img_small, srcset: big || usual,
    sizes: card.img ? sizes : null, width: 146, height: Math.round(146 * CARD_RATIO),
    onerror: () => {
      if (big && img.getAttribute("srcset") === big) img.setAttribute("srcset", usual);
      else img.remove();
    } });
  words.setAttribute("aria-hidden", "true");
  return [words, img];
}

/** A finish worth a chip: "Foil", "Etched" (nonfoil, the usual, says nothing). */
function finishChip(finish) {
  if (finish === "foil") return el("span", { class: "chip chip-plain chip-foil", text: "Foil" });
  if (finish === "etched") return el("span", { class: "chip chip-plain chip-foil", text: "Etched" });
  return null;
}


// -------------------------------------------------------------- the tile

/** A meta line's "·"-separated facts as nodes that keep each fact whole: a line that wraps breaks only before a
 * "·" ("FDC 31" / "· Nonfoil"), never inside a fact or after its dot. The words are the same. */
function metaParts(meta) {
  return String(meta).split(" · ").flatMap((part, i) =>
    [i ? " " : null, el("span", { class: "meta-part", text: i ? `· ${part}` : part })]);
}

/** A card as a picture tile (.card-tile). opts:
 *   qty         copies: a ×N badge on the picture when more than 1
 *   name        the words under the picture (default the card's front name; the full name is its title)
 *   meta        one line under the name ("MSC 143 · Nonfoil"), or null
 *   finish      "foil" or "etched": a sheen on the picture and a chip
 *   state       a node for the top-right corner (a tick button, a status badge); it sits outside the open
 *               button, so it may be a button itself
 *   check       opt in to a native checkbox label instead of an open button (a checkbox input node).
 *               This mode uses only static spans; chips must be non-interactive phrasing content.
 *               Inspection belongs in a separate sibling button; state, onclick and viewerGroup are unused.
 *   ticked      true: an accent ring and the picture dimmed (a tile checked off)
 *   unrecorded  words for a dashed frame and a ribbon ("Default picture: printing not recorded")
 *   chips       nodes under the meta line (deck chips, "Condition ?"); show chips only for exceptions
 *   onclick     what a click does (default: the card viewer, over the tile's viewerGroup when given)
 *   opensDialog true when a custom click opens a viewer or details sheet (a printing choice does neither)
 *   viewerGroup the viewer group's name (viewerItem); caption: its viewer caption; viewerStatus: a function
 *               giving the chips the viewer shows under its counter (deck.js: the tile's own, such as "Missing")
 *   label       the open button's accessible name, when the name alone isn't enough
 *   sizes       <img sizes> for the picture (default TILE_SIZES)
 *   large       a bigger picture's address (the /img/ route's "large", 672 px) to offer as well, for a tile
 *               drawn big; the normal one is used when it can't load
 * Without a card (or a picture) the tile shows its name and type in card proportions instead. */
function cardTile(card, opts = {}) {
  const name = opts.name || frontName(card ? card.name : "");
  const dialog = !opts.check && (opts.onclick ? opts.opensDialog : Boolean(card));
  const finish = opts.finish && opts.finish !== "nonfoil" ? opts.finish : null;
  const pic = el("span", { class: "card-tile-pic" }, tilePicture(card, opts.sizes || TILE_SIZES, name, opts.large || null),
    opts.qty > 1 ? el("span", { class: "card-tile-qty", text: `×${opts.qty}` }) : null,
    opts.unrecorded ? el("span", { class: "card-tile-ribbon", text: opts.unrecorded }) : null);
  const words = [pic,
    el("span", { class: dialog ? "card-tile-name inspect-label" : "card-tile-name",
      title: card && card.name !== name ? card.name : null, text: name }),
    opts.meta ? el("span", { class: "card-tile-meta" }, metaParts(opts.meta)) : null];
  const click = opts.check ? null : opts.onclick || (card ? (e) => openCard(card, e.currentTarget) : null);
  const open = opts.check ? el("span", { class: "card-tile-open" }, words) : click
    ? el("button", { type: "button", class: "card-tile-open", "aria-haspopup": dialog ? "dialog" : null,
      "aria-label": opts.label || null, onclick: click }, words)
    : el("div", { class: "card-tile-open" }, words);
  if (!opts.check && card && !opts.onclick && opts.viewerGroup) viewerItem(open, card, opts.viewerGroup, opts.caption || null, opts.viewerStatus || null);
  if (!opts.check && card && card.img) peekable(open, card);
  const chips = [finishChip(finish), ...(opts.chips || [])].filter(Boolean);
  const cls = ["card-tile", finish ? `is-${finish}` : "", opts.unrecorded ? "is-unrecorded" : "",
    opts.ticked ? "is-ticked" : "", card && card.img_small ? "" : "is-text"].filter(Boolean).join(" ");
  return el(opts.check ? "label" : "div", { class: cls },
    open,
    opts.check || opts.state ? el("span", { class: "card-tile-state" }, opts.check || opts.state) : null,
    chips.length ? el(opts.check ? "span" : "div", { class: "card-tile-chips" }, chips) : null);
}


// --------------------------------------------------------------- the row

/** Beside a visible card name, keep the same decorative frame when the art is unavailable. */
function cardRowThumb(card, wide) {
  const fallback = () => el("span", { class: "thumb-missing", "aria-hidden": "true" });
  if (!card?.img_small) return fallback();
  const image = wide ? cardThumb(card, "thumb", 40, wide)
    : el("img", { class: "thumb", alt: "", loading: "lazy", decoding: "async", src: card.img_small, width: 40, height: 56 });
  image.onerror = () => image.replaceWith(fallback());
  return image;
}

/** A card as one row of a list (.card-row): thumbnail, copies, the name with one meta line (and chips),
 * then the aside (the mana cost by default). opts:
 *   qty         copies (shown as a number before the name; .qty-one marks 1); null: no column
 *   name, meta  as cardTile's (meta defaults to the type line; unknownMeta replaces it when there's no card)
 *   chips       nodes after the meta line
 *   aside       the node at the end (default manaCost of the card's cost; null for nothing)
 *   compact     opt in to the 44 px lab row; content can grow beyond that floor
 *   onclick, opensDialog, viewerGroup, caption, viewerStatus   as cardTile's
 *   thumbWide   "<media condition> <width>" where the row's thumbnail is drawn bigger (the deck's picture grid,
 *               "(min-width: 1600px) 220px"): the normal image is offered there (deck.js cardThumb)
 * Without a card it's a plain <div> that opens nothing. */
function cardRow(card, opts = {}) {
  const thumb = cardRowThumb(card, opts.thumbWide);
  const hasQty = opts.qty != null;
  const qty = hasQty ? el("span", { class: "qty" + (opts.qty === 1 ? " qty-one" : ""), text: String(opts.qty) }) : null;
  const meta = opts.meta !== undefined ? opts.meta : card ? card.type_line : opts.unknownMeta || "";
  const dialog = card && (!opts.onclick || opts.opensDialog);
  const title = opts.name || card?.name || "";
  const name = el("span", { class: "name" },
    dialog && typeof title === "string" ? el("span", { class: "inspect-label", text: title }) : title,
    meta ? el("small", { class: card ? null : "unknown", text: meta }) : null,
    opts.chips && opts.chips.length ? el("span", { class: "card-row-chips" }, opts.chips) : null);
  const aside = opts.aside !== undefined ? opts.aside : card ? manaCost(card.mana_cost) : null;
  const cls = "card-row" + (hasQty ? "" : " card-row-noqty") + (opts.compact ? " card-row-compact" : "");
  const parts = [thumb, qty, name, aside || el("span")];
  if (!card) return el("div", { class: cls }, parts);
  const node = el("button", { type: "button", class: cls, "aria-haspopup": dialog ? "dialog" : null,
    onclick: opts.onclick || ((e) => openCard(card, e.currentTarget)) }, parts);
  if (!opts.onclick && opts.viewerGroup) viewerItem(node, card, opts.viewerGroup, opts.caption || null, opts.viewerStatus || null);
  return peekable(node, card);
}


// ------------------------------------------------------------- token tile

/** A token's picture at the normal size: the same /img/ printing as its small one. */
function tokNormal(url) {
  return typeof url === "string" && url.startsWith("/img/") ? url.replace(/\/small$/, "/normal") : null;
}

/** A token or reminder card as a tile: token is {front, back?, img?, back_img?, qty?} (img and back_img
 * Deck Lab's /img/ addresses; anything else isn't loaded), opts as cardTile's (meta: "TM11 5 · 2/2 Ooze").
 * The back, when it has a picture, overlaps the front's corner. The viewer flips between the faces. */
function tokenTile(token, opts = {}) {
  const local = (url) => (typeof url === "string" && url.startsWith("/img/") ? url : null);
  const front = local(token.img), back = local(token.back_img);
  const name = token.back ? `${token.front} // ${token.back}` : token.front;
  const card = { name, type_line: opts.meta || "Token", mana_cost: "", img: tokNormal(front), img_small: front,
    oracle_text: null, faces: token.back ? [{ name: token.front, type_line: "Front", img: tokNormal(front), img_small: front },
      { name: token.back, type_line: "Back", img: tokNormal(back), img_small: back }] : null };
  const tile = cardTile(card, { name: opts.name || name, sizes: "(max-width: 599px) 33vw, 146px", ...opts });
  tile.classList.add("token-tile");
  if (back) {
    tile.querySelector(".card-tile-pic").append(el("img", { class: "card-tile-back", src: back, alt: "",
      loading: "lazy", decoding: "async", width: 60, height: 84, onerror: (e) => e.currentTarget.remove() }));
  }
  return tile;
}


// --------------------------------------------------------- printing picker

/** Lets the person choose one of a card's printings in a sheet: a grid of its pictures with the set's
 * code, number and name, finishes and copies owned (GET /api/cards/printings). opts.current: the
 * {set, number, finish} chosen now (marked); opts.title: the sheet's heading. Resolves with the chosen
 * {set, number, finish, set_name, img_small, img, aud, owned, on_the_way, finish_choices} (aud, owned and
 * on_the_way the finish picked's; finish_choices the printing's finishes) (a basic land's "Any printing" is
 * {set: null, number: null, finish: "nonfoil"}, hidden with opts.exact), or null when the sheet is closed.
 * opts.initialFilter searches for a set or collector number when the sheet opens. opts.collectionPrintings
 * includes collectible paper editions and searches their printed footers. opts.allowFinish(row)
 * limits the offered finishes for callers such as a storage audit. A scan picture with several
 * finishes focuses its finish buttons unless a supported choice is known. A scanner can supply
 * preferredFinish(printing, finishes) when the observed finish is specific to one edition.
 * opts.withCard returns the selected printing's full card details for the editor's viewer.
 * opts.wakeHop can keep an unreachable server from leaving the page. opts.actions adds buttons to
 * the sheet's foot (an editor line's Move and Remove): [{text, value, kind}], resolving with {action: value}. */
function pickPrinting(name, opts = {}) {
  return new Promise(resolve => {
    let chosen = null, request, timer;
    const profile = state.profile, token = routeToken;
    const sheet = openSheet({ title: opts.title || `${name}: printing`, wide: true, onClose: () => {
      request?.abort();
      clearTimeout(timer);
      resolve(chosen);
    } });
    const here = () => !sheet.closed && sheet.dialog.getAttribute("open") !== null &&
      state.profile === profile && token === routeToken;
    if (opts.onOpen) opts.onOpen(sheet);
    const body = el("div", { class: "pp" });
    sheet.body.append(body);
    const selection = opts.withCard ? el("div", { role: "status" }) : null;
    if (selection) sheet.body.append(selection);
    sheet.heading.setAttribute("tabindex", "-1");
    sheetActions(sheet, [{ text: "Cancel", onclick: () => sheet.dismiss() },
      ...(opts.actions || []).map(action => ({ text: action.text, kind: action.kind || "", value: action.value,
        onclick: () => { if (here()) { chosen = { action: action.value }; sheet.close(); } } }))]);
    const pick = async (printing, finish, cardName) => {
      if (!here()) return;
      const { finishes = [], ...fields } = printing;
      const row = finishes.find(option => option.finish === finish);
      if (row && opts.allowFinish && !opts.allowFinish(row)) return;
      const choice = { ...fields, ...row, finish, finish_choices: finishes.map(option => option.finish) };
      if (selection) {
        request?.abort();
        const controller = request = new AbortController();
        const current = () => here() && request === controller && !controller.signal.aborted;
        const query = new URLSearchParams({ name: cardName });
        if (printing.set) { query.set("set", printing.set); query.set("number", printing.number); }
        clear(selection).append(loadingBox("Getting this printing’s card details…"));
        try {
          const { card } = await api(`/api/cards/lookup?${query}`, { signal: controller.signal, wakeHop: false });
          if (!current()) return;
          if (card?.name !== cardName) throw new ApiError(0, "The server returned different card details.");
          const shown = viewerCardQuery(card);
          if (printing.set && (shown.get("set") !== printing.set || shown.get("number") !== printing.number)) {
            throw new ApiError(0, "The server returned a different printing.");
          }
          choice.card = card;
        } catch (error) {
          if (!current()) return;
          clear(selection).append(loadFailed("This printing’s card details", error, () => pick(printing, finish, cardName)));
          selection.querySelector("button").focus();
          return;
        }
      }
      chosen = choice;
      sheet.close();
    };
    const matches = el("div", {});
    const status = el("p", { class: "sub", role: "status" });
    const input = el("input", { type: "search", "aria-label": "Set and collector number",
      placeholder: "Set name, code or number", autocomplete: "off", maxLength: 65 });
    input.value = opts.initialFilter || "";
    const form = el("form", { class: "actions", onsubmit: event => {
      event.preventDefault();
      const query = input.value.trim();
      // A # explicitly requests an exact catalogue key outside the scanner. Ordinary words
      // can include a set's release year. Intake also includes reprints of the same footer.
      const key = !opts.collectionPrintings && /^([a-z0-9]{2,8})\s+#((?!0\d)\d[\w★†-]{0,15})$/i.exec(query);
      load(query, key ? {set: key[1].toLowerCase(), number: key[2]} : null, true);
    } }, input, el("button", { type: "submit", class: "btn", text: "Find printing" }));
    body.append(form, status, matches);
    const load = async (query, exact = null, submitted = false) => {
      if (!here()) return;
      clearTimeout(timer);
      request?.abort();
      if (selection) clear(selection);
      const controller = request = new AbortController();
      const { signal } = controller;
      const trigger = document.activeElement;
      status.textContent = "";
      clear(matches).append(loadingBox("Looking up its printings…"));
      if (trigger && !trigger.isConnected) sheet.heading.focus();
      const focus = document.activeElement;
      const current = () => here() && request === controller && !signal.aborted;
      try {
        const params = new URLSearchParams(exact || (query ? {q: query} : {}));
        if (opts.collectionPrintings) params.set("scope", "collection");
        const path = `/api/cards/printings?name=${encodeURIComponent(name)}${params.size ? "&" + params : ""}`;
        const answer = await api(path, { wakeHop: opts.wakeHop ?? false, signal });
        if (!current()) return;
        const choose = (printing, finish) => pick(printing, finish, answer?.name || name);
        const tiles = printingChoices(answer, name, opts, choose);
        if (exact && answer.printings.some(row => row.set !== exact.set || row.number.toLowerCase() !== exact.number.toLowerCase())) {
          throw new ApiError(0, "The server returned a different printing.");
        }
        const any = !query && answer.basic && !opts.exact ? el("div", { class: "actions" },
          el("button", { type: "button", class: "btn", "aria-pressed": String(Boolean(opts.current && !opts.current.set)),
            onclick: () => choose({ set: null, number: null }, "nonfoil") }, "Any printing")) : null;
        const capped = answer.total > answer.printings.length;
        const count = plural(tiles.length, "printing");
        status.textContent = capped ? `Showing ${count}. Narrow by set or collector number.` : count;
        add(clear(matches), [
          answer.inventory_available === false ? el("p", { class: "note", text: "Collection counts are unavailable." }) : null,
          any,
          tiles.length ? el("div", { class: query ? "pp-grid pp-matches" : "pp-grid" }, tiles) : emptyBox(query || capped
            ? "No matching printings. Try a set name, set code or collector number." : "No paper printings found."),
        ]);
        if (document.activeElement === focus || document.activeElement === document.body) {
          const marked = tiles.find(tile => tile.classList.contains("is-ticked"));
          if (focus === input && !submitted) return;
          if (!submitted && tiles.length > 6) sheet.heading.focus();
          else (marked?.querySelector(".card-tile-open") || tiles[0]?.querySelector(".card-tile-open") ||
            any?.querySelector("button") || input).focus();
        }
      } catch (error) {
        if (!current()) return;
        // A word from the set name plus a number can also look like a literal catalogue key.
        if (exact && error.status === 404) return load(query, null, submitted);
        const problem = loadFailed("Its printings", error, () => load(query, exact, submitted));
        clear(matches).append(problem);
        if ((focus !== input || submitted) && (document.activeElement === focus || document.activeElement === document.body)) {
          problem.querySelector("button").focus();
        }
      }
    };
    input.addEventListener("input", () => {
      clearTimeout(timer);
      request?.abort();
      if (selection) clear(selection);
      clear(matches);
      status.textContent = "Searching…";
      timer = setTimeout(() => load(input.value.trim()), 160);
    });
    load(input.value.trim());
  });
}

function printingChoices(answer, name, {current, allowFinish, preferredFinish, fallbackFinish, collectionPrintings}, pick) {
  if (!Array.isArray(answer?.printings) || answer.printings.some(row =>
    typeof row?.set !== "string" || typeof row.number !== "string" || !["nonfoil", "foil", "etched"].includes(row.finish))) {
    throw new ApiError(0, "The server didn't return usable printing choices.");
  }
  const printings = new Map();
  for (const row of answer.printings) {
    if (allowFinish && !allowFinish(row)) continue;
    const key = `${row.set} ${row.number}`;
    if (!printings.has(key)) printings.set(key, { ...row, finishes: [] });
    printings.get(key).finishes.push(row);
  }
  return [...printings.values()].map(printing => {
    const marked = current?.set === printing.set && current.number === printing.number;
    const currentFinish = marked ? current.finish || (collectionPrintings ? null : "nonfoil") : null;
    const chosen = row => currentFinish === row.finish;
    const suggested = typeof preferredFinish === "function"
      ? preferredFinish(printing, printing.finishes.map(row => row.finish)) : preferredFinish;
    const preferred = [currentFinish, suggested, fallbackFinish]
      .map(finish => printing.finishes.find(row => row.finish === finish)).find(Boolean);
    const first = preferred || printing.finishes.find(row => row.finish === "nonfoil") || printing.finishes[0];
    const key = `${printing.set.toUpperCase()} ${printing.number}`;
    const year = printing.released?.slice(0, 4);
    const words = [key, year].filter(Boolean).join(" · ");
    const have = printing.finishes.reduce((n, row) => n + (row.owned || 0), 0);
    const coming = printing.finishes.reduce((n, row) => n + (row.on_the_way || 0), 0);
    const counts = [have && `${have} owned`, coming && `${coming} on the way`].filter(Boolean).join(" · ");
    const finishes = printing.finishes.length > 1
      ? el("div", { class: "pp-finishes", role: "group", "aria-label": `Finish of ${words}` }, printing.finishes.map(row =>
        el("button", { type: "button", class: "btn btn-quiet", "aria-pressed": String(chosen(row)),
          onclick: () => pick(printing, row.finish) }, capitalise(row.finish), row.owned ? el("small", { text: ` ${row.owned}` }) : null)))
      : null;
    const askFinish = collectionPrintings && finishes && !preferred;
    const action = collectionPrintings && finishes ? (askFinish ? "Choose finish" : `Use ${first.finish}`) : "";
    return cardTile({ name, type_line: printing.set_name, img: printing.img, img_small: printing.img_small }, {
      name: action ? `${key} · ${action}` : words,
      meta: action ? [printing.set_name, year].filter(Boolean).join(" · ") : printing.set_name || null,
      finish: printing.finishes.length === 1 ? first.finish : null,
      ticked: marked, label: [words, printing.set_name, action || capitalise(first.finish), marked ? "Current printing" : null].filter(Boolean).join(", "),
      sizes: "(max-width: 599px) 33vw, 146px",
      chips: [counts ? el("span", { class: "chip chip-info", text: counts }) : null, finishes].filter(Boolean),
      state: marked ? el("span", { class: "card-tile-tick", "aria-hidden": "true" }) : null,
      onclick: () => askFinish ? finishes.querySelector("button").focus() : pick(printing, first.finish),
    });
  });
}
