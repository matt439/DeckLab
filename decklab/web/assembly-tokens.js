/* Build decks' tokens: always optional. Nothing here counts towards finishing: the ticks are class
 * pack-tick-optional (assembly-progress.js's tick.optional), never
 * the card tasks' pack-tick. Each kind of token a deck makes is a picture tile with its name and at most one short
 * line; the viewer shows the full caption. A saved tick identifies the physical token alternatives. */
"use strict";

const PACK_TOKEN_HINT = "Bring the token cards you want to use. Markers work too.";
const PACK_TOKEN_GROUPS = [["own", null], ["reminder", "Reminders"], ["opponent", "For your opponent"]];

/** "Zombie / Zombie Knight ×8 (Zombie side only, can be sleeved)": a token card and the face this deck
 * uses, and with faces (tokFacesUsed of the deck's needs) whether it needs the other side too:
 * "(Zombie side; both sides used)". */
function assemblyTokenCard(card, faces = null) {
  const face = card.side === "back" ? card.back : card.front;
  const sides = tokSides(card, faces);
  const side = !card.back || !face ? ""
    : sides === "both sides used" ? ` (${face} side; both sides used)` : sides ? ` (${sides})` : ` (${face} side)`;
  return `${card.back ? `${card.front} / ${card.back}` : card.front} ×${card.quantity}${side}`;
}

/** What a need's tile shows: {token (for tokenTile), example (its pictures aren't this card's printing)}. The
 * card's own pictures, else the token's own or example art; card is null for a need with no card. */
function assemblyTokenPicture(need, card) {
  if (card && (card.img || card.back_img)) {
    return { token: { front: card.front, back: card.back || null, img: card.img, back_img: card.back_img },
      example: Boolean(card.example_art) };
  }
  const back = card?.back || null;
  const usedBack = Boolean(back && card.side === "back");
  const used = card ? (usedBack ? back : card.front) : need.name;
  const art = tokFold(used) === tokFold(need.name) ? need.image || need.example || null : null;
  return { token: { front: card ? card.front : need.name, back, img: usedBack ? null : art, back_img: usedBack ? art : null },
    example: Boolean(art) };
}

/** One token need as what its tile says: {group, name, qty, short, caption, picture, tick}, tick {key, context}
 * or null: what's missing or on the way is never a tick. Nothing is reserved: two decks may want the same card
 * (assemblySharedTokens). */
function assemblyTokenItem(need, faces, identity) {
  const cards = need.cards || [], standIns = need.stand_ins || [];
  const theirs = need.side === "opponent" ? "For your opponent: " : "";
  const key = `token|${need.key || need.name}`;
  const item = { group: need.side === "opponent" ? "opponent" : need.kind === "reminder" ? "reminder" : "own",
    name: need.name, qty: null, short: null, tick: null };
  const face = card => card.back ? `${card.side === "back" ? card.back : card.front} side` : null;
  const packed = need.in_use || [];
  const holders = [...new Set(packed.flatMap(row => row.decks || []))];
  let card = null;
  if ((need.state === "ready" || need.state === "check") && cards.length) {
    card = cards[0];
    Object.assign(item, { qty: card.quantity, short: face(card), tick: { key, context: need.packing_key || cards.map(identity) },
      caption: `${theirs}Grab ${cards.map(c => assemblyTokenCard(c, faces)
        + (need.state === "ready" && c.verdict === "check" ? " (details not recorded)" : "")).join(" or ")} for ${need.name}`
        + (need.state === "check" ? " (details not recorded)" : "") });
  } else if (need.state === "differs" && standIns.length) {
    card = standIns[0];
    Object.assign(item, { qty: card.quantity, short: "Stand-in", tick: { key, context: need.packing_key || identity(card) },
      caption: `${theirs}Stand-in for ${need.name}: ${card.back ? `${card.front} / ${card.back}` : card.front} ×${card.quantity}`
        + ` (${card.why && card.why.length ? `${card.why[0]}; ` : ""}${tokSides(card, faces) ? `${tokSides(card, faces)}; ` : ""}tell your opponent)` });
  } else if (need.state === "incoming") {
    const count = `${need.on_the_way || 0} on the way`;
    Object.assign(item, { short: count, caption: `${theirs}${packed.length ? need.name : `No ${need.name} token yet`}: ${count}` });
  } else if (packed.length) {
    Object.assign(item, { short: "Packed elsewhere", caption: `${theirs}No ${need.name} token card is free to pack.` });
  } else {
    Object.assign(item, { short: "No card available", caption: `${theirs}No ${need.name} token card is available to pack.` });
  }
  if (packed.length) {
    item.caption = `${item.caption.replace(/\.$/, "")}. Already packed ${holders.length ? `in ${holders.join(", ")}` : "elsewhere"}.`;
  }
  item.picture = assemblyTokenPicture(need, card);
  if (item.picture.example) item.caption = `${item.caption.replace(/\.$/, "")}. Example art: printing not recorded.`;
  return item;
}

/** A deck's token tiles' words. The step shows the deck's own first, then reminders, then those the cards' text
 * gives only to the opponent (E7-S23, approximate; one that may be either player's stays with the deck's own). */
function assemblyTokenItems(tokens, rows = []) {
  const identity = card => {
    const row = rows?.[card.row] || card;
    return [card.side, ...["front", "back", "set", "front_collector_number", "back_collector_number",
      "finish", "quantity", "front_details", "back_details"].map(key => row[key] ?? "")];
  };
  const faces = tokFacesUsed(tokens.needs);
  return (tokens.needs || []).map(need => assemblyTokenItem(need, faces, identity));
}

/** A token as a tile that opens in the viewer over group, with its long words as the caption. A token has no rules
 * text to miss, so the viewer doesn't say any is unavailable. type: the viewer's type line; view: a deck's plan, whose
 * big view (packOpenCard) shows its task and tick as a card's. */
function assemblyViewerTile(token, example, group, caption, opts, { type = null, view = null } = {}) {
  const card = { ...tokViewerCard(token, type, example), oracle_text: undefined, no_image: "No picture of this token." };
  const tile = tokenTile(token, { sizes: PACK_TILE_SIZES, ...opts, opensDialog: true,
    onclick: event => view ? packOpenCard(view, event.currentTarget) : openCard(card, event.currentTarget) });
  const open = tile.querySelector(".card-tile-open");
  if (view) packRegisterCard(view, tile, card, caption, group);
  else viewerItem(open, card, group, caption);
  return tile;
}

function assemblyTokenTile(item, view) {
  const theirs = item.group === "opponent" ? "For your opponent: " : "";
  const tick = item.tick ? el("button", { type: "button", class: "tile-tick pack-tick-optional", "aria-pressed": "false",
    "aria-label": `${theirs}${item.name}: done`, "data-pack-tick": item.tick.key, "data-pack-count": 1,
    "data-pack-context": JSON.stringify(item.tick.context) }) : null;
  const tile = assemblyViewerTile(item.picture.token, item.picture.example, "pack-tokens", item.caption, {
    name: item.name, qty: item.qty, meta: item.short, state: tick,
    label: `${theirs}${[item.name, item.short].filter(Boolean).join(", ")}` },
  { type: item.group === "reminder" ? "Reminder" : null, view });
  if (!item.tick) tile.classList.add("is-missing");
  return tile;
}

/** The Tokens step's content: one sentence, the tiles, and what to check by hand folded away; a short line
 * when they can't be worked out. tokens: the deck's deck_tokens result, or null when there's none. */
function assemblyTokenTasks(tokens, rows = [], view = null) {
  if (!tokens) return null;
  if (tokens.unavailable || tokens.error) return [el("p", { class: "sub assembly-pending", text: tokens.unavailable || tokens.error })];
  const items = assemblyTokenItems(tokens, rows);
  const others = [...(tokens.copies || []), ...(tokens.unlisted || [])];
  const groups = PACK_TOKEN_GROUPS.map(([key, title]) => {
    const tiles = items.filter(item => item.group === key).map(item => assemblyTokenTile(item, view));
    if (!tiles.length) return null;
    const grid = el("div", { class: "card-tiles pack-token-tiles" }, tiles);
    return title ? el("div", { class: "pack-token-group" }, el("h4", { text: title }), grid) : grid;
  });
  return [items.length ? el("p", { class: "sub", text: PACK_TOKEN_HINT }) : null, ...groups,
    others.length ? el("details", { class: "pack-fold" }, el("summary", { text: `Check by hand (${plural(others.length, "card")})` }),
      el("p", { class: "sub", text: `May make copies or tokens Scryfall doesn't link: ${others.join(", ")}` })) : null];
}

/** One coverage estimate across the selected decks for plans without a take-along list. */
function assemblyCounterDetails(counters) {
  if (!counters) return null;
  const needs = counters.needs || [];
  if (!needs.length && !counters.error) return null;
  return el("section", { class: "pack-counters" }, el("h3", { text: "Counters and dice" }),
    counters.note ? el("p", { class: "sub", text: counters.note }) : null,
    counters.error ? el("p", { class: "sub assembly-pending", text: counters.error }) : null,
    needs.length ? el("ul", { class: "token-counters" }, needs.map(need => el("li", { class: "token-counter" },
      el("b", { text: need.name }), " ", diceCoverChip(need.cover),
      el("small", { class: "token-need-made", text: `Used by ${need.decks.map(deck =>
        `${deck.title}${deck.sideboard_only ? " (sideboard only)" : ""}`).join(", ")}` }),
      need.cover?.words ? el("small", { class: "token-need-cover", text: need.cover.words }) : null))) : null,
    !counters.error && counters.owned?.ready === false
      ? el("p", { class: "sub", text: counters.owned.words }) : null,
    counters.details ? el("details", { class: "pack-fold" }, el("summary", { text: "About this estimate" }),
      el("p", { class: "sub", text: counters.details })) : null);
}

/** "Shared tokens": the token cards two or more of these decks want (token_plan), hidden when there are
 * none. One card shows one face at a time. */
function assemblySharedTokenDecks(item, decks) {
  const users = new Map();
  for (const wanted of item.wanted_by || []) {
    if (!users.has(wanted.deck)) users.set(wanted.deck, { title: wanted.title, sides: new Set() });
    users.get(wanted.deck).sides.add(wanted.side);
  }
  const titles = [...users.values()].map(user => user.title);
  return el("ul", {}, [...users].map(([id, {title, sides}]) => {
    const label = titles.indexOf(title) === titles.lastIndexOf(title) ? title : `${title} (${id})`;
    const face = !item.back ? null : sides.has("front") && sides.has("back") ? "both faces"
      : sides.has("back") ? `back: ${item.back}` : sides.has("front") ? `front: ${item.front}` : null;
    return el("li", {}, el("a", { href: deckHref(id, decks.get(id)), text: label }), face ? ` · ${face}` : null);
  }));
}

function assemblySharedTokens(data) {
  const plan = data.token_plan || [];
  if (!plan.length) return null;
  const decks = new Map((data.decks || []).map(deck => [deck.id, deck.version]));
  return el("section", { class: "assembly-tokens" }, el("h3", { text: "Shared tokens" }),
    data.token_plan_note ? el("p", { class: "sub", text: data.token_plan_note }) : null,
    el("ul", { class: "pack-plain" }, plan.map(item => {
      const row = data.tokens?.[item.row];
      const quantity = Number.isInteger(item.available) ? `${plural(item.available, "copy", "copies")} available to these decks`
        : `${plural(item.quantity, "copy", "copies")} recorded`;
      return el("li", {}, el("b", { text: tokLabel(item) }), ` · ${quantity}`,
        row?.set ? ` · ${tokPrinting(row)}` : null, assemblySharedTokenDecks(item, decks));
    })));
}

/** Token rows that can't be read: folded to one line, as it never stops anything. */
function assemblyTokenProblems(problems) {
  if (!problems || !problems.length) return null;
  return el("details", { class: "box box-warn pack-token-problems" },
    el("summary", { text: `Some token rows can't be read (${problems.length})` }),
    el("ul", {}, problems.map(problem => el("li", { text: problem }))));
}

function assemblyTakeAlongTick(row) {
  const node = assemblyTick(row.title, 1, row.context, row.task);
  node.querySelector("input").setAttribute("class", "pack-tick-optional pack-takealong-tick");
  node.append(...row.lines.map(text => el("p", { class: "sub pack-takealong-detail", text })));
  return node;
}

function assemblyTakeAlongHere(view, data, model, button) {
  const owner = view.takeAlong;
  try {
    return assemblyActive(view) && view.hash === location.hash && canPackCollection()
      && view.data === data && data.take_along === model && model.available === true
      && owner?.model === model && owner.button === button && owner.data === data && owner.profile === state.profile
      && owner.main === document.getElementById("main") && owner.main?.isConnected && owner.main.contains(view.root)
      && view.root.parentNode === owner.rootParent && owner.section.parentNode === view.results
      && JSON.stringify(model) === owner.facts && JSON.stringify(view.selected.map(packSelectedChoice)) === owner.recipe
      && button.isConnected && button.parentNode === owner.actions && !button.hidden && !owner.actions.hidden
      && owner.section.contains(owner.actions) && owner.section.open && !owner.section.hidden && !view.results.hidden
      && !button.disabled && !view.previewing && !view.saving && !view.reviewing
      && !document.querySelector("dialog[open]");
  } catch (_) { return false; }
}

function printAssemblyTakeAlong(view, data, model, button) {
  if (!assemblyTakeAlongHere(view, data, model, button)) return;
  const rows = [...model.decks, ...model.counters];
  const marked = row => (view.ticks || []).some(tick => tick.optional && tick.done
    && tick.node.getAttribute("data-pack-tick") === row.task
    && tick.node.getAttribute("data-pack-context") === JSON.stringify(row.context));
  const list = items => el("ul", {}, items.map(row => el("li", {},
    el("b", { text: `${marked(row) ? "[x]" : "[ ]"} ${row.title}` }),
    ...row.lines.map(text => el("p", { text })))));
  const sheet = el("article", { class: "print-sheet pack-takealong-print" },
    el("h1", { text: "Take-along list" }),
    el("p", { text: "Optional packing reminders for the selected built decks." }),
    el("h2", { text: "Decks" }), list(model.decks),
    model.counters.length ? [el("h2", { text: "Counters and dice" }),
      model.counter_note ? el("p", { text: model.counter_note }) : null, list(model.counters)] : null,
    model.counter_error ? el("p", { text: model.counter_error }) : null,
    model.playmats.length ? [el("h2", { text: "Playmats" }),
      el("p", { text: model.playmats.join("; ") })] : null,
    model.playmats_error ? el("p", { text: model.playmats_error }) : null);
  if (!rows.length || !assemblyTakeAlongHere(view, data, model, button)) return;
  document.querySelector(".print-sheet")?.remove();
  document.body.append(sheet);
  window.addEventListener("afterprint", () => sheet.remove(), { once: true });
  window.print();
}

/** One consistent optional disclosure for tokens, counters, playmats and built-deck take-along checks. */
function assemblyOptionalExtras(view, data) {
  const model = data.take_along;
  view.takeAlong = null;
  const hasTakeAlong = Boolean(model?.available);
  const counters = hasTakeAlong ? null : assemblyCounterDetails(data.counters);
  const section = el("details", { class: `panel pack-extra pack-optional-extras${hasTakeAlong ? " pack-takealong" : ""}` },
    el("summary", { text: "Tokens, counters & kit (optional)" }));
  if (hasTakeAlong) {
    const button = el("button", { type: "button", class: "btn", text: "Print take-along list" });
    const actions = el("div", { class: "actions" }, button);
    add(section, [
      el("p", { class: "sub", text: "Tick the decks and accessories you want to take with you." }),
      actions,
      el("h3", { text: "Decks" }), el("ul", { class: "pack-list" }, model.decks.map(assemblyTakeAlongTick)),
      ...(model.counters.length ? [el("h3", { text: "Counters and dice" }),
        model.counter_note ? el("p", { class: "sub", text: model.counter_note }) : null,
        el("ul", { class: "pack-list" }, model.counters.map(assemblyTakeAlongTick))] : []),
      model.counter_error ? el("p", { class: "sub assembly-pending", text: model.counter_error }) : null,
      model.playmats.length ? el("p", { class: "sub", text: `Playmats to remember: ${model.playmats.join("; ")}` }) : null,
      model.playmats_error ? el("p", { class: "sub assembly-pending", text: model.playmats_error }) : null]);
    view.takeAlong = { model, data, button, actions, section, profile: state.profile,
      main: document.getElementById("main"), rootParent: view.root.parentNode, facts: JSON.stringify(model),
      recipe: JSON.stringify(view.selected.map(packSelectedChoice)) };
    button.addEventListener("click", () => printAssemblyTakeAlong(view, data, model, button));
  } else if (model && model.reason) {
    section.append(el("p", { class: "sub pack-takealong-unavailable", text: model.reason }));
  }
  add(section, [counters, assemblySharedTokens(data), assemblyTokenProblems(data.token_problems),
    data.token_note ? el("p", { class: "sub", text: data.token_note }) : null,
    el("div", { class: "actions" }, el("a", { class: "btn", href: "#/tokens", text: "Manage token cards" }))]);
  return section;
}
