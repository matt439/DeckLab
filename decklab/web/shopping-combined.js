/* Shopping's combined shortages (E5-S28): choose two or more home decks, then see what to buy so all
 * of them can be built at once (GET /api/shopping/combined), each card with its matching purchase queue rows
 * (any purpose or state, from Shopping's current local queue). A home admin's Queue these… opens the reviewed
 * queue sheet (deck-queue-missing.js's openQueueCombinedSheet): the shortfall less the copies already queued
 * for any chosen deck, saved as one change with "for" naming the decks. After that save Shopping reloads with
 * the same decks chosen (shopCombinedCarry). Otherwise the choice and its answer live on Shopping's view, so a
 * local queue redraw keeps them; navigation and reload start again. A late answer checks its original view,
 * route and profile before drawing. */
"use strict";

const SHOP_COMBINED_MIN = 2, SHOP_COMBINED_MAX = 12;
/** The decks chosen when Queue these saved: the reloaded Shopping (same profile) chooses them again, once. */
let shopCombinedCarry = null;

/** The decks offered: Shopping's visible home decks, each with its own shortfall when it has one. */
function shopCombinedChoices(view) {
  const missing = new Map((view.data.decks_missing || []).map(deck => [deck.id, deck]));
  return (view.data.queue_decks || []).map(deck => ({...deck, missing: missing.get(deck.id)?.missing || 0,
    status: missing.get(deck.id)?.status || null}));
}

function shopCombinedState(view) {
  if (!view.combined) {
    view.combined = {chosen: [], result: null, error: null, busy: false};
    const carry = shopCombinedCarry;
    shopCombinedCarry = null;
    if (carry && carry.profile === view.profile && carry.chosen.length >= SHOP_COMBINED_MIN) {
      const offered = new Set(shopCombinedChoices(view).map(deck => deck.id));
      const ids = carry.chosen.filter(id => offered.has(id));
      if (ids.length >= SHOP_COMBINED_MIN) Promise.resolve().then(() => shopCombinedLoad(view, ids));
    }
  }
  return view.combined;
}

/** True when this viewer may queue the combined list: a home admin with the queue's revision. */
function shopCombinedQueueOffered(view) {
  return isAdminProfile() && mayDo("orders") && Boolean(view.data.queue_revision);
}

/** Queue these…: the reviewed sheet; a save reloads Shopping with the same decks chosen. */
function shopCombinedQueue(view) {
  const combined = shopCombinedState(view);
  const result = combined.result;
  if (!shopQueueActive(view) || view.busy || view.stale || !result || !result.ready) return null;
  return openQueueCombinedSheet(result.decks || [], () => {
    if (!shopQueueActive(view)) return;
    shopCombinedCarry = {profile: view.profile, chosen: [...combined.chosen]};
    route();
  }, view);
}

/** The section under Missing cards across decks; absent with fewer than two decks to choose from. */
function shopCombinedSection(view) {
  const choices = shopCombinedChoices(view);
  if (choices.length < SHOP_COMBINED_MIN) return null;
  const combined = shopCombinedState(view);
  const content = el("div", {class: "shop-combined-content"});
  const choose = el("button", {type: "button", class: "btn btn-primary shop-combined-choose",
    text: combined.chosen.length ? "Change decks…" : "Choose decks…", onclick: () => shopCombinedSheet(view)});
  content.append(el("div", {class: "actions"}, choose, shopCompareButton(view)));
  if (combined.busy) content.append(loadingBox("Working out what to buy…", {small: true}));
  else if (combined.error) content.append(loadFailed("What to buy for these decks", combined.error,
    () => shopCombinedLoad(view, combined.chosen)));
  else if (combined.result) add(content, [shopCombinedResult(combined.result, view)]);
  add(content, [shopCompareContent(view)]);
  return shopSection("shop-combined", "Combined shortages", 0,
    "Build these Planned lists together. Each physical copy goes into one selected deck. Incoming copies reduce what you need to buy.", content);
}

/** Tick two or more decks, then Show what to buy. */
function shopCombinedSheet(view) {
  if (!shopQueueActive(view)) return null;
  const combined = shopCombinedState(view);
  const chosen = new Set(combined.chosen);
  const sheet = shopTrackQueueSheet(openSheet({title: "Enough to build these decks together?"}), view);
  sheet.body.append(el("p", {text: `Tick ${SHOP_COMBINED_MIN} to ${SHOP_COMBINED_MAX} decks to build at the same time.`}));
  const count = el("p", {class: "field-hint shop-combined-count", role: "status"});
  const list = el("div", {class: "shop-combined-choices"});
  const show = () => {
    const ids = [...chosen];
    if (ids.length < SHOP_COMBINED_MIN || ids.length > SHOP_COMBINED_MAX) {
      // A primary that can't act yet moves focus to what's in the way: the first deck left to tick.
      const box = Array.from(list.querySelectorAll("input")).find(input => input.checked === (ids.length > SHOP_COMBINED_MAX));
      if (box) box.focus();
      return;
    }
    sheet.close();
    shopCombinedLoad(view, ids);
  };
  const sync = () => {
    const n = chosen.size, ready = n >= SHOP_COMBINED_MIN && n <= SHOP_COMBINED_MAX;
    count.textContent = n < SHOP_COMBINED_MIN ? `${plural(n, "deck")} ticked: tick at least ${SHOP_COMBINED_MIN}.`
      : n > SHOP_COMBINED_MAX ? `${plural(n, "deck")} ticked: at most ${SHOP_COMBINED_MAX}.` : `${plural(n, "deck")} ticked.`;
    sheetActions(sheet, [{text: "Cancel", onclick: () => sheet.close()},
      {text: "Show what to buy", kind: "primary", value: "show", onclick: show}]);
    const primary = sheet.foot.querySelector(".btn-primary");
    if (!ready) primary.setAttribute("aria-disabled", "true");
  };
  shopCombinedChecklist(view, list, chosen, sync);
  sheet.body.append(list, count);
  sync();
  return sheet;
}

function shopCombinedChecklist(view, list, chosen, sync) {
  for (const deck of shopCombinedChoices(view)) {
    const input = el("input", {type: "checkbox", value: deck.id, "data-combined-deck": deck.id});
    input.checked = chosen.has(deck.id);
    input.addEventListener("change", () => {
      if (input.checked) chosen.add(deck.id); else chosen.delete(deck.id);
      sync();
    });
    list.append(el("label", {class: "choice"}, input, el("span", {text: deck.title}),
      deck.missing ? el("small", {text: ` · ${plural(deck.missing, "card")} missing on its own`}) : null));
  }
}

/** Ask for the combined answer and draw it, unless Shopping has moved on meanwhile. */
async function shopCombinedLoad(view, ids) {
  if (!shopQueueActive(view)) return;
  const combined = shopCombinedState(view);
  combined.chosen = [...ids];
  combined.result = combined.error = null;
  combined.busy = true;
  const ask = combined.request = {};
  // Show what to buy and Retry act from a control the redraw replaces: focus moves to the new Change decks….
  shopCombinedRedraw(view, true);
  let result = null, error = null;
  try {
    result = await api(`/api/shopping/combined?decks=${encodeURIComponent(ids.join(","))}`);
  } catch (e) {
    error = e;
  }
  if (combined.request !== ask || !shopQueueActive(view)) return;
  combined.busy = false;
  combined.result = result;
  combined.error = error;
  shopCombinedRedraw(view, shopCombinedOwnsFocus());
}

/** True while focus is still on this section's controls (or was lost with a replaced one): not elsewhere. */
function shopCombinedOwnsFocus() {
  const active = document.activeElement;
  if (!active || active === document.body || !active.isConnected) return true;
  return Boolean(active.closest && (active.closest(".shop-combined-content") || active.closest(".shop-combined-start")));
}

/** Redraw Shopping and, when the section had focus, put it on the redrawn Choose/Change decks… button. */
function shopCombinedRedraw(view, keepFocus) {
  view.redraw();
  if (!keepFocus) return;
  const target = (view.root || document.body).querySelector(".shop-combined-choose");
  if (target && target.isConnected) target.focus();
}

/** True once decks are chosen: only then does the section count as Shopping's content (an empty page
 * keeps its own empty state, with shopCombinedStart's button, until a choice is made). */
function shopCombinedChosen(view) {
  return Boolean(view.combined?.chosen.length || view.compare);
}

/** The empty page's way into the combined calculation. */
function shopCombinedStart(view) {
  if (shopCombinedChoices(view).length < SHOP_COMBINED_MIN) return null;
  return el("div", {class: "shop-combined-start-line"},
    el("p", {text: "Check combined shortages. Each physical copy goes into one selected deck."}),
    el("div", {class: "actions"}, el("button", {type: "button", class: "btn btn-primary shop-combined-start",
      text: "Choose decks…", onclick: () => shopCombinedSheet(view)}), shopCompareButton(view)));
}

/** A deck's Cards tab, filtered to Missing only when that deck misses something on its own (a card
 * short only because the chosen decks share it isn't in the deck's own Missing filter). */
function shopCombinedDeckHref(deck) {
  return `${deckHref(deck.id)}&tab=cards${deck.missing_alone > 0 ? "&filter=missing" : ""}`;
}

/** The result leads, followed by the chosen decks and one row per card still to buy. */
function shopCombinedResult(result, view) {
  const out = [];
  const decks = result.decks || [];
  const selected = el("p", {class: "shop-combined-decks"}, "For ", ...decks.flatMap((deck, i) => [
    i ? (i === decks.length - 1 ? " and " : ", ") : null,
    el("a", {href: shopCombinedDeckHref(deck), text: deck.title})]).filter(Boolean), ".");
  if (!result.ready) {
    out.push(el("div", {class: "note note-warn", role: "status"},
      el("p", {text: "These decks could not be counted together."}),
      el("ul", {class: "shop-count-errors"}, (result.errors || []).map(error => el("li", {},
        error.id ? el("a", {href: deckHref(error.id), text: error.title || error.id}) : null,
        el("span", {text: `${error.id ? ": " : ""}${error.message}`}))))));
    if ((result.warnings || []).length) add(out, [warningsBox(result.warnings, "The home card pool needs review")]);
    return [...out, selected];
  }
  const totals = result.totals || {};
  const pack = el("a", {class: "btn", href: `#/assembly?decks=${encodeURIComponent(decks.map(deck => deck.id).join(","))}`,
    text: "Pack these decks"});
  if (!(result.rows || []).length) {
    out.push(emptyBox(totals.on_the_way
      ? `Nothing to buy. Wait for ${plural(totals.on_the_way, "incoming copy", "incoming copies")} before building these decks together.`
      : "Nothing to buy. These decks can all be built at the same time.", pack));
    return [...out, selected];
  }
  const extra = (totals.copies || 0) - (totals.copies_alone || 0);
  out.push(el("p", {class: "shop-combined-totals"},
    el("strong", {text: `${plural(totals.copies, "copy", "copies")} to buy`}),
    ` of ${plural(totals.cards, "card")}` + (extra > 0
      ? `, ${extra} more than the decks miss one at a time (${totals.copies_alone}), because they need the same copies.`
      : "."),
    totals.on_the_way ? el("span", {class: "chips"}, status("info", `${totals.on_the_way} on the way counted`)) : null));
  out.push(selected, el("div", {class: "actions shop-combined-queue-line"}, pack,
    view && shopCombinedQueueOffered(view)
      ? el("button", {type: "button", class: "btn shop-combined-queue shop-queue-write", text: "Review combined queue…",
        disabled: view.busy || view.stale, onclick: () => shopCombinedQueue(view)}) : null));
  const queue = (view && view.data.to_buy) || [];
  out.push(el("div", {class: "shop-missing-rows shop-combined-rows"}, result.rows.map(item => shopCombinedRow(item, queue))));
  return out;
}

function shopCombinedRow(item, queue = []) {
  const queued = shopMissingQueue(item, queue);
  const competing = item.missing - (item.missing_alone || 0);
  const incoming = (item.on_the_way || []).reduce((sum, source) => sum + source.copies, 0);
  const freeNow = Math.max(0, item.need - item.missing - incoming);
  const inputs = [`${item.need} wanted`, `${freeNow} available now`];
  if (incoming) inputs.push(`${incoming} incoming`);
  const row = cardRow(item.card || null, {name: item.name, meta: null, aside: null, viewerGroup: "shopping-combined"});
  row.querySelector(".name").append(
    el("strong", {class: "shop-combined-shortage"}, el("span", {text: item.missing}),
      item.missing === 1 ? " copy to buy" : " copies to buy"),
    el("small", {class: "shop-combined-inputs"}, inputs.map((value, i) =>
      el("span", {}, i ? " · " : "", value))),
    el("small", {text: queued.length
      ? `${plural(shopQueuedCopies(queued), "copy", "copies")} in purchase queue` : "Not queued"}));
  const wants = el("ul", {class: "shop-missing-decks", "aria-label": "Decks needing this card"},
    (item.decks || []).map(deck => el("li", {},
      el("a", {href: shopCombinedDeckHref(deck)}, el("span", {class: "shop-missing-deck-label"}, deck.title,
        el("span", {class: "shop-missing-count", text: ` ×${deck.need}`}))))));
  const chips = [competing > 0 ? status("warn", `${competing} more because the decks share it`) : null,
    item.lent_out ? status("warn", `${item.lent_out} lent out`) : null,
    ...(item.on_the_way || []).map(way => status("info", `${way.copies} on the way (${way.source})`))].filter(Boolean);
  const held = (item.held_elsewhere || []).length ? el("small", {class: "shop-combined-held",
    text: "Held by " + item.held_elsewhere.map(h => `${h.title} ×${h.copies}`).join(", ")}) : null;
  return el("article", {class: "shop-missing-card shop-combined-card", "data-combined-card": item.name}, row,
    el("details", {class: "shop-missing-details"},
      el("summary", {text: "Decks and available copies", "aria-label": `Decks and available copies for ${item.name}`}),
      wants, el("div", {class: "shop-missing-facts"}, chips), shopQueuedList(queued), held));
}
