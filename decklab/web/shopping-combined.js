/* Plan purchases from the current lists in one collection. Quantities are review choices on
 * this page. Only the separate queue, checklist and order reviews can write records. */
"use strict";

const SHOP_COMBINED_MAX = 12;
let shopPurchaseCopyPending = null;

function shopCombinedState(view) {
  return view.combined ||= {chosen: [], result: null, error: null, busy: false, quantities: new Map()};
}

/** Keep an active quantity input focused when queue metadata redraws the buying pane. */
function shopCombinedQuantityFocus(view) {
  const focused = document.activeElement;
  const name = focused?.getAttribute("data-buy-quantity");
  if (!name || !view.root?.contains(focused)) return null;
  return () => {
    const active = document.activeElement;
    if (!shopQueueActive(view) || focused.isConnected
        || active?.isConnected && active !== document.body) return;
    [...view.root.querySelectorAll("[data-buy-quantity]")]
      .find(input => input.getAttribute("data-buy-quantity") === name)?.focus({preventScroll: true});
  };
}

function shopCombinedChecklist(view, seed = []) {
  if (!shopQueueActive(view)) return null;
  const {chosen, result} = shopCombinedState(view);
  const single = chosen.length === 1 && (result?.decks?.find(deck => deck.id === chosen[0])
    || view.data.shopping_decks?.find(deck => deck.id === chosen[0]));
  const {checklist_cards: cards = [], ...summary} = single || {};
  const deck = single ? {summary, version: "target", sections: {cards}} : null;
  return openUpgradeChecklist(() => shopQueueActive(view), deck, seed);
}

function shopCombinedSection(view) {
  const combined = shopCombinedState(view);
  view.syncPurchaseReview = null;
  const choices = view.data.shopping_decks || [];
  const choose = choices.length ? el("button", {type: "button",
    class: "btn shop-combined-choose" + (combined.chosen.length ? "" : " btn-primary"),
    text: combined.chosen.length ? "Change decks…" : "Choose decks…", onclick: () => shopCombinedSheet(view)}) : null;
  const result = combined.result;
  const unconfirmed = result?.counts_confirmed === false;
  const check = !combined.busy && (!choices.length || combined.error || result?.ready === false || unconfirmed)
    ? el("button", {type: "button", class: `btn shop-combined-check${unconfirmed ? " btn-primary" : ""}`, text: "Check copies at home…",
    onclick: event => {
      if (!event.currentTarget.isConnected || !shopQueueActive(view)) return;
      shopCombinedChecklist(view);
    }}) : null;
  const pendingBanner = view.home && view.waitingCount && !combined.chosen.length && !combined.busy && !combined.error && !result
    ? el("div", {class: "box box-info shop-pending-banner"},
        el("p", {text: `${plural(view.waitingCount, "delivery", "deliveries")} on the way.`}),
        el("a", {class: "btn btn-quiet", href: shopTaskHref("orders", parseHash().params), text: "Open Orders & deliveries"}))
    : null;
  const content = el("div", {class: "shop-combined-content"},
    pendingBanner,
    el("div", {class: "actions"}, choose));
  if (combined.busy) content.append(loadingBox("Working out what to buy…", {small: true}));
  else if (combined.error) content.append(loadFailed("What to buy for these decks", combined.error,
    () => shopCombinedLoad(view, combined.chosen)));
  else if (result) add(content, [shopCombinedResult(result, view, check)]);
  else if (!choices.length) content.append(emptyBox("Add a deck to calculate what it needs.",
    el("a", {class: "btn", href: "#/library", text: "Open Decks"})));
  if (check && !result) content.append(check);
  return shopSection("shop-combined", "Cards to buy", 0,
    choices.length && !combined.chosen.length ? "Choose the decks you want to build together." : null, content);
}

/** Use the sheet's history entry for the chosen decks so Refresh and Back restore the right list. */
function shopCombinedAddress(ids, sheet, view) {
  const hash = "#/shopping?" + (ids.length === 1 ? "deck=" : "decks=") + encodeURIComponent(ids.join(","));
  if (hash === location.hash || typeof history === "undefined" || !history.replaceState) return;
  const state = {...history.state};
  if (sheet.entry && state.sheet === sheet.entry.token) delete state.sheet;
  history.replaceState(state, "", hash);
  const params = parseHash().params;
  for (const link of view.tasks?.querySelectorAll("[data-shop-task]") || []) {
    link.setAttribute("href", shopTaskHref(link.dataset.shopTask, params));
  }
}

function shopCombinedSheet(view) {
  if (!shopQueueActive(view)) return null;
  const combined = shopCombinedState(view);
  const chosen = new Set(combined.chosen);
  const choices = view.data.shopping_decks || [];
  const offered = new Set(choices.map(deck => deck.id));
  for (const id of chosen) if (!offered.has(id)) chosen.delete(id);
  const sheet = shopTrackQueueSheet(openSheet({title: "Choose decks"}), view);
  const list = el("div", {class: "shop-combined-choices"});
  const filtered = el("p", {class: "sub", role: "status"});
  const search = choices.length > 6 ? el("input", {type: "search", autocomplete: "off", oninput: () => {
    const query = search.value.trim().toLocaleLowerCase();
    let visible = 0;
    for (const row of list.children) {
      row.hidden = !row.textContent.toLocaleLowerCase().includes(query);
      if (!row.hidden) visible++;
    }
    filtered.textContent = visible ? "" : "No decks match that search.";
  }}) : null;
  const count = el("p", {class: "field-hint shop-combined-count", role: "status"});
  add(sheet.body, [el("p", {text: `Each recorded copy counts once across the decks you choose (up to ${SHOP_COMBINED_MAX}).`}),
    search ? el("label", {class: "field"}, el("span", {text: "Search decks"}), search) : null, filtered, list, count]);
  sheetActions(sheet, [{text: "Cancel", onclick: () => sheet.close()},
    {text: "Show what to buy", kind: "primary", onclick: event => {
      if (!event.currentTarget.isConnected || !shopQueueActive(view) || chosen.size < 1 || chosen.size > SHOP_COMBINED_MAX) return;
      const ids = [...chosen];
      if (combined.result?.ready && combined.result.counts_confirmed !== false
          && ids.length === combined.chosen.length && ids.every((id, i) => id === combined.chosen[i])) {
        sheet.close();
        return;
      }
      shopCombinedAddress(ids, sheet, view);
      sheet.close();
      shopCombinedLoad(view, ids);
    }}]);
  const confirm = sheet.foot.querySelector(".btn-primary");
  function update() {
    count.textContent = chosen.size > SHOP_COMBINED_MAX ? `Choose at most ${SHOP_COMBINED_MAX} decks.` : `${plural(chosen.size, "deck")} selected.`;
    confirm.disabled = chosen.size < 1 || chosen.size > SHOP_COMBINED_MAX;
  }
  for (const deck of choices) {
    const box = el("input", {type: "checkbox", value: deck.id, "data-combined-deck": deck.id,
      onchange: () => { if (box.checked) chosen.add(deck.id); else chosen.delete(deck.id); update(); }});
    box.checked = chosen.has(deck.id);
    const meta = [deck.status ? (STATUS_WORDS[deck.status] || capitalise(deck.status)) : null,
      deck.kind === "commander" ? "Commander" : deck.kind === "casual" ? "60-card" : null].filter(Boolean).join(" · ");
    list.append(el("label", {class: "choice shop-combined-choice"}, box,
      el("span", {class: "shop-combined-choice-text"},
        el("span", {class: "shop-combined-choice-title", text: deck.title}),
        meta ? el("small", {class: "sub shop-combined-choice-meta", text: meta}) : null)));
  }
  update();
  return sheet;
}

async function shopCombinedLoad(view, ids, focus = true) {
  if (!shopQueueActive(view)) return;
  const combined = shopCombinedState(view);
  combined.chosen = [...ids];
  combined.result = combined.error = null;
  combined.busy = true;
  combined.quantities.clear();
  const request = combined.request = {};
  combined.copySheet?.close();
  const redraw = () => view.root.querySelector('[aria-labelledby="shop-combined"]')?.replaceWith(shopCombinedSection(view));
  redraw();
  if (focus) view.root.querySelector(".shop-combined-choose")?.focus();
  try {
    const result = await api(`/api/shopping/combined?decks=${encodeURIComponent(ids.join(","))}`, {wakeHop: false});
    if (combined.request !== request || !shopQueueActive(view)) return;
    combined.result = result;
    if (result.decks?.length === ids.length) combined.chosen = result.decks.map(deck => deck.id);
    for (const row of result.rows || []) if (row.missing > 0) combined.quantities.set(row.name, String(row.missing));
  } catch (error) {
    if (combined.request !== request || !shopQueueActive(view)) return;
    combined.error = error;
  }
  combined.busy = false;
  const focused = document.activeElement === view.root.querySelector(".shop-combined-choose");
  redraw();
  if (focused) view.root.querySelector(".shop-combined-choose")?.focus();
}

function shopCombinedDeckHref(deck) {
  return deckHref(deck.id) + "&tab=cards";
}

function shopCombinedResult(result, view, check) {
  const decks = result.decks || [], rows = result.rows || [], totals = result.totals || {};
  const forDecks = el("p", {class: "shop-combined-decks"}, "For ",
    ...decks.flatMap((deck, i) => [i ? (i === decks.length - 1 ? " and " : ", ") : null,
      el("a", {href: shopCombinedDeckHref(deck), text: deck.title})]).filter(Boolean), ".");
  if (!result.ready) return [forDecks, el("div", {class: "note note-warn", role: "status"},
    el("p", {text: "The selected lists could not be counted."}),
    el("ul", {class: "shop-count-errors"}, (result.errors || []).map(error => el("li", {},
      error.id ? el("a", {href: deckHref(error.id), text: error.title || error.id}) : null,
      el("span", {text: (error.id ? " · " : "") + error.message}))))),
    warningsBox(result.warnings, "The collection needs review"), check];
  const needed = totals.copies || 0;
  const confirmed = result.counts_confirmed !== false;
  const summary = !confirmed ? el("p", {class: "shop-combined-totals", role: "status",
    text: "These counts are estimates. Check the physical copies before buying."})
    : !needed || totals.on_the_way ? el("p", {class: "shop-combined-totals", role: "status"},
    !needed ? el("strong", {text: "Nothing to buy."}) : null,
    totals.on_the_way ? ` ${plural(totals.on_the_way, "copy is", "copies are")} on the way. Wait for delivery before packing those copies.` : null) : null;
  const pack = confirmed && canPackCollection() ? el("a", {class: !needed && !totals.on_the_way ? "btn btn-primary" : "btn",
    href: "#/assembly?decks=" + encodeURIComponent(decks.map(deck => deck.id).join(",")),
    text: decks.length === 1 ? "Pack this deck" : "Pack these decks"}) : null;
  const review = confirmed && needed ? shopCombinedReview(view, result, pack) : null;
  const estimate = rows.find(row => row.estimate)?.estimate;
  const estimateDetails = estimate?.rate && estimate.rate_date && estimate.price_date
    ? el("details", {class: "more"}, el("summary", {text: "How prices were estimated"}),
      el("p", {class: "sub", text: `Scryfall prices from ${estimate.price_date}. The cheapest nonfoil printing is used when priced, otherwise the cheapest foil or etched printing.`}),
      ansCurrency(estimate) === "USD" ? null : el("p", {class: "sub", text:
        `1 USD = ${num(estimate.rate, 4)} ${ansCurrency(estimate)} (ECB rate of ${estimate.rate_date}).`})) : null;
  const toBuy = rows.filter(row => row.missing > 0);
  const covered = rows.filter(row => row.missing <= 0);
  return [summary, warningsBox(result.warnings, "Check the physical copies"), forDecks, check, review?.actions,
    !needed && pack && !totals.on_the_way ? pack : null,
    toBuy.length ? el("div", {class: "shop-missing-rows shop-combined-rows"},
      toBuy.map(row => shopCombinedRow(row, view, review?.update, confirmed))) : null,
    covered.length ? el("div", {class: "shop-combined-incoming"},
      el("h3", {text: "Already on the way"}),
      el("div", {class: "shop-missing-rows shop-combined-rows"},
        covered.map(row => shopCombinedRow(row, view, review?.update, confirmed)))) : null,
    !needed && pack && totals.on_the_way ? shopMoreBuyingActions([pack]) : null, estimateDetails];
}

function shopCombinedRow(item, view, onChange, confirmed) {
  const queued = view.home ? shopMissingQueue(item, view.data.to_buy) : [];
  const incoming = (item.on_the_way || []).reduce((n, source) => n + source.copies, 0);
  const available = Math.max(0, item.need - item.missing - incoming);
  const row = cardRow(item.card || null, {name: item.name, meta: null, aside: null, viewerGroup: "shopping-combined"});
  const facts = [`${item.need} needed`, confirmed ? `${available} available now` : `About ${available} available now`];
  if (incoming) facts.push(`${incoming} incoming`);
  if (queued.length) facts.push(`${shopQueuedCopies(queued)} on purchase queue (still to buy)`);
  if (!confirmed && item.missing) facts.push(`${item.missing} may still be needed`);
  row.querySelector(".name").append(el("small", {class: "shop-combined-inputs", text: facts.join(" · ")}));
  const estimate = item.estimate;
  const unit = Number(estimate?.aud);
  const price = estimate?.aud != null && Number.isFinite(unit)
    ? `About ${ansMoney(unit, estimate)} each · ${[estimate.set?.toUpperCase(), estimate.collector_number,
        estimate.finish, estimate.price_date].filter(Boolean).join(" ")}`
    : "Cheapest-printing estimate unavailable";
  const qty = !item.missing || !onChange ? null : el("input", {type: "number", inputmode: "numeric", min: 0, max: item.missing,
    step: 1, required: true, value: view.combined.quantities.get(item.name), "aria-label": `Copies to buy of ${item.name}`,
    "data-buy-quantity": item.name,
    oninput: event => {
      if (!event.currentTarget.isConnected || !shopQueueActive(view)) return;
      view.combined.quantities.set(item.name, event.currentTarget.value);
      const copySheet = view.combined.copySheet;
      if (copySheet && !copySheet.matchesPurchaseList()) copySheet.close();
      onChange();
    }});
  const held = (item.held_elsewhere || []).map(h => `${h.title} ×${h.copies}`).join(", ");
  return el("article", {class: "shop-missing-card shop-combined-card", "data-combined-card": item.name}, row,
    qty ? el("label", {class: "shop-combined-quantity"}, "Copies to buy", qty) : null,
    item.missing ? el("small", {class: "sub shop-combined-estimate", text: price}) : null,
    el("details", {class: "shop-missing-details"},
      el("summary", {text: "Decks and available copies", "aria-label": `Decks and available copies for ${item.name}`}),
      el("ul", {class: "shop-missing-decks"}, (item.decks || []).map(deck => el("li", {},
        el("a", {href: shopCombinedDeckHref(deck)}, el("span", {class: "link-label", text: deck.title}),
          el("span", {class: "shop-missing-count", text: ` ×${deck.need}` }))))),
      held ? el("small", {text: "Held by " + held}) : null,
      ...(item.on_the_way || []).map(source => el("small", {text: `${source.copies} on the way (${source.source})`})),
      shopQueuedList(queued)));
}

function shopMoreBuyingActions(actions, note = null) {
  return el("details", {class: "more shop-buying-actions"}, el("summary", {text: "More buying actions"}),
    el("div", {class: "actions"}, actions), note);
}

function shopCombinedQuantities(view, result) {
  const rows = [];
  for (const row of result.rows) {
    if (row.missing <= 0) continue;
    const raw = view.combined.quantities.get(row.name), quantity = Number(raw);
    if (!raw?.trim() || !Number.isSafeInteger(quantity) || quantity < 0 || quantity > row.missing) return null;
    if (quantity > 0) rows.push({name: row.name, quantity, estimate: row.estimate});
  }
  return rows;
}

function shopCombinedReview(view, result, pack) {
  const status = el("p", {class: "shop-combined-review-total", role: "status"});
  const chosen = () => shopCombinedQuantities(view, result);
  const action = (text, kind, fn) => el("button", {type: "button", class: "btn " + kind, text, onclick: event => {
    const button = event.currentTarget;
    const selected = chosen();
    if (!button.isConnected || button.disabled || !shopQueueActive(view) || !selected?.length) return;
    fn(selected, button);
  }});
  const copy = action("Copy list", "btn-primary shop-combined-copy", (rows, button) => shopCopyPurchaseList(view, result, rows, button));
  const checklist = action("Check selected copies…", "shop-combined-check-selected", rows => {
    shopCombinedChecklist(view, rows.flatMap(row => Array(row.quantity).fill(row.name)));
  });
  const checklistLimit = el("small", {class: "sub", text: `The private checklist holds up to ${UPGRADE_MAX_COPIES} copies.`});
  const writer = view.home && mayDo("orders") && Boolean(view.data.queue_revision);
  const queue = writer ? action("Review queue…", "shop-combined-queue shop-queue-write", rows => {
    if (!view.busy && !view.stale) openQueueCombinedSheet(result.decks, () => {
      if (shopQueueActive(view)) route();
    }, view, Object.fromEntries(rows.map(row => [row.name, row.quantity])));
  }) : null;
  const order = writer ? action("Record ordered cards…", "shop-queue-write", rows => {
    if (!view.busy && !view.stale) shopOrderSheet(view, rows.map(({name, quantity}) => ({name, quantity})));
  }) : null;
  function update() {
    const rows = chosen();
    const copies = rows?.reduce((n, row) => n + row.quantity, 0) || 0;
    let cost = 0, priced = 0, currency;
    for (const {estimate, quantity} of rows || []) {
      if (estimate?.aud == null || !Number.isFinite(Number(estimate.aud))) continue;
      cost += Number(estimate.aud) * quantity;
      priced += quantity;
      currency = estimate;
    }
    const selection = `${plural(copies, "copy", "copies")} ${copies === result.totals.copies ? "to buy" : "selected"}`;
    const price = priced ? ` · About ${ansMoney(cost, currency)}`
      + (priced === copies ? "" : ` for ${plural(priced, "priced copy", "priced copies")}`)
      : copies ? " · Price estimates unavailable" : "";
    status.textContent = rows ? `${selection}${price}.` : "Enter a whole number from zero to the missing quantity for each card.";
    copy.disabled = !copies || shopPurchaseCopyPending !== null;
    checklist.disabled = !copies || copies > UPGRADE_MAX_COPIES;
    checklistLimit.hidden = copies <= UPGRADE_MAX_COPIES;
    for (const button of [queue, order]) if (button) button.disabled = !copies || view.busy || view.stale;
  }
  view.syncPurchaseReview = update;
  update();
  shopPurchaseCopyPending?.then(() => {
    if (copy.isConnected && shopQueueActive(view)) update();
  });
  const more = shopMoreBuyingActions([pack, queue, checklist], checklistLimit);
  return {update, actions: el("div", {class: "shop-combined-review"}, status,
    el("div", {class: "actions"}, copy, order), more)};
}

/** Serialize clipboard writes so an earlier selection cannot replace a later copy. */
async function shopCopyPurchaseList(view, result, rows, button) {
  if (shopPurchaseCopyPending) return;
  const textOf = choices => choices.map(row => `${row.quantity} ${row.name}`).join("\n");
  const text = textOf(rows);
  const current = () => shopQueueActive(view) && view.combined.result === result
    && textOf(shopCombinedQuantities(view, result) || []) === text;
  const copyHadFocus = document.activeElement === button;
  const focusCopy = () => {
    if (current() && !document.querySelector("dialog[open]")) {
      view.root.querySelector(".shop-combined-copy")?.focus({preventScroll: true});
    }
  };
  let done;
  shopPurchaseCopyPending = new Promise(resolve => { done = resolve; });
  view.syncPurchaseReview?.();
  try {
    await navigator.clipboard.writeText(text);
    if (current()) toast("Purchase list copied.");
  } catch (_) {
    if (!current()) return;
    const sheet = shopTrackQueueSheet(openSheet({title: "Copy purchase list", onClose: () => {
      if (view.combined.copySheet === sheet) view.combined.copySheet = null;
      focusCopy();
    }}), view);
    view.combined.copySheet = sheet;
    sheet.matchesPurchaseList = current;
    const area = el("textarea", {readonly: true, rows: 10, "aria-label": "Purchase list to copy", class: "export-copy"});
    area.value = text;
    sheet.body.append(el("p", {text: "Select and copy these cards."}), area);
    sheetActions(sheet, [{text: "Done", kind: "primary", onclick: () => sheet.close()}]);
    area.focus(); area.select();
  } finally {
    shopPurchaseCopyPending = null;
    done();
    if (shopQueueActive(view)) view.syncPurchaseReview?.();
    if (copyHadFocus && (document.activeElement === document.body || !document.activeElement?.isConnected)) focusCopy();
  }
}
