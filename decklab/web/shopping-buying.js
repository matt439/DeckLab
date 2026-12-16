/* Read-only buying views over Shopping's pinned answer and its current local queue.
 * Queue writes still belong to shopping.js; every redraw uses their saved rows. */
"use strict";

/** Reference research belongs on the row even when there is no card image. */
function shopReference(row, {queue = false} = {}) {
  const price = shopPrice(row);
  if (!price) return null;
  return el("span", {class: "shop-reference"},
    queue ? el("span", {class: "shop-reference-summary"},
      el("span", {class: "shop-reference-title", text: "Reference price "}),
      el("strong", {class: "shop-reference-amount", text: listedAud(Number(row.listed_aud))}),
      row.listed_at ? el("span", {class: "shop-reference-shop", text: ` at ${row.listed_at}`}) : null)
      : el("span", {text: `Reference price ${price}`}),
    shopChecked(row.checked));
}

/** Resolve against current queue rows after Add, Edit, Move or Remove, never stale row numbers. */
function shopMissingQueue(item, queue) {
  const key = name => String(name || "").trim().toLocaleLowerCase();
  const names = new Set([item.name, item.card?.name, ...(item.queue || []).map(row => row.name)].map(key));
  names.delete("");
  return queue.filter(row => !row.is_token && (names.has(key(row.card?.name)) || names.has(key(row.name))));
}

function shopQueuedCopies(queued) {
  return queued.reduce((sum, entry) => sum + (Number(entry.quantity) || 0), 0);
}

/** A card's matching queue rows, one small line each: copies, state, what for, printing and research. */
function shopQueuedList(queued) {
  return queued.length ? el("ul", {class: "shop-missing-queue"}, queued.map(entry => el("li", {},
    el("span", {text: [queued.length > 1 ? `${entry.quantity} queued` : null, shopQueueStateLabel(entry.state),
      entry.deck?.title || entry.for, shopPrinting(entry)].filter(Boolean).join(" · ")}),
    shopReference(entry),
    entry.in_stock === "no" && !shopSnapshotHasLiveStock(entry) ? status("warn", "Out of stock when checked") : null)))
    : null;
}

/** Group copies of the current queue into Ready to buy and Later without changing saved row identifiers. */
function shopQueueGroups(rows, view, {headings = true} = {}) {
  const groups = [
    ["ready", "Ready to buy", rows.filter(row => shopQueueBucket(row.state) === "ready")],
    ["later", "Later", rows.filter(row => shopQueueBucket(row.state) !== "ready")],
  ];
  return shopQueuePresentation(groups.filter(([, , list]) => list.length), view, {headings});
}

/** Recorded reference price/date facts on a queue row. Live stock snapshots supersede static in-stock flags
 * so a row never shows contradictory "Out of stock when checked" beside a live "Back in stock" snapshot. */
function shopQueueResearch(row) {
  const price = shopReference(row, {queue: true}), shop = shopQueueShop(row);
  const checked = String(row.checked || "").trim();
  const hasLive = shopSnapshotHasLiveStock(row);
  const staticStock = !hasLive && ["yes", "no"].includes(row.in_stock) ? row.in_stock : null;
  if (!price && !shop && !checked && !staticStock) {
    return hasLive ? null
      : el("span", {class: "shop-reference shop-queue-research shop-queue-research-empty"}, el("span", {text: "Not checked at a shop yet"}));
  }
  return el("span", {class: "shop-reference shop-queue-research"}, price,
    !price && shop ? el("span", {text: `Recorded at ${shop}`}) : null,
    !price ? [shopChecked(row.checked), el("small", {text: "Reference price not recorded."})] : null,
    staticStock === "no" ? status("warn", "Out of stock when checked")
      : staticStock === "yes" ? el("span", {text: "In stock when checked"})
      : !hasLive ? el("span", {text: "Stock not recorded"}) : null);
}

function shopQueueShop(row) { return String(row.listed_at || "").trim(); }

/** Only the pinned answer's queue contributes shop names and counts; no library or research reads. */
function shopChoices(view) {
  const rows = view.data.to_buy || [];
  const shops = [...new Set(rows.map(shopQueueShop).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const choice = (value, text, list) => ({value, text, rows: list.length,
    cards: list.reduce((sum, row) => sum + (Number(row.quantity) || 0), 0)});
  return [choice("all", "All queue rows", rows),
    ...shops.map(shop => choice(`shop:${shop}`, shop, rows.filter(row => shopQueueShop(row) === shop))),
    choice("unchecked", "Not checked at any shop", rows.filter(row => !shopQueueShop(row)))];
}

function shopNormalizeChoice(view) {
  if (!(view.data.to_buy || []).length || !shopChoices(view).some(choice => choice.value === view.shopChoice)) view.shopChoice = "all";
}

function shopMatches(view, row) {
  const chosen = view.shopChoice || "all";
  return chosen !== "all" && shopQueueShop(row) === (chosen === "unchecked" ? "" : chosen.slice(5));
}

/** Matching marks existing rows. Reveal any matching Later deck group through its existing Show all path. */
function shopApplyMatches(view) {
  if (!view.root || !shopQueueActive(view)) return;
  shopNormalizeChoice(view);
  const chosen = view.shopChoice;
  if (chosen !== "all") {
    const keys = new Set((view.data.to_buy || []).filter(row => shopQueueBucket(row.state) !== "ready" && shopMatches(view, row))
      .map(row => row.deck ? row.deck.id : row.for || ""));
    for (const group of view.root.querySelectorAll("[data-long-key]"))
      if (keys.has(group.getAttribute("data-long-key"))) group.querySelector(".shop-long-more")?.click();
  }
  for (const row of view.root.querySelectorAll("[data-shop-queue]")) {
    const match = chosen !== "all" && row.getAttribute("data-shop-name") === (chosen === "unchecked" ? "" : chosen.slice(5));
    if (match) row.setAttribute("data-shop-match", "true"); else row.removeAttribute("data-shop-match");
    const words = row.querySelector(".shop-match-words");
    if (words) words.textContent = match ? "Matches selected shop." : "";
  }
  for (const radio of view.root.querySelectorAll(".shop-store-radio")) radio.checked = radio.value === chosen;
  clear(view.matchSlot);
  if (chosen === "all") return;
  const words = chosen === "unchecked" ? "Marking rows not checked at any shop" : `Marking ${chosen.slice(5)} rows`;
  view.matchSlot.append(el("button", {type: "button", class: "filter-chip shop-clear-match", text: `${words} \u00d7`,
    "aria-label": `${words}. Clear shop matching`, onclick: event => {
      if (!event.currentTarget.isConnected || !shopQueueActive(view)) return;
      view.shopChoice = "all";
      shopApplyMatches(view);
      Array.from(view.root.querySelectorAll(".shop-store-radio")).find(radio => radio.value === "all")?.focus({preventScroll: true});
    }}));
}

/** One shop's current queue, coalescing only identical requested cards/printings without changing the rows. */
function shopCopyList(view, shop) {
  if (!shop) return null;
  return shopCopyRows((view.data.to_buy || []).filter(row => shopQueueShop(row) === shop));
}

/** Queue-shaped rows as copy text ("<quantity> <name>", exact printings with set, number and finish), or null. */
function shopCopyRows(rows) {
  const entries = new Map();
  let cards = 0;
  for (const row of rows) {
    const name = String(row.card?.name || row.name || "").trim(), quantity = Number(row.quantity);
    const exact = row.printing === "exact", finish = row.finish || "";
    if (!name || /[\u0000-\u001f\u007f]/.test(name) || !Number.isSafeInteger(quantity) || quantity < 1
        || !["any", "exact"].includes(row.printing) || !["", "nonfoil", "foil", "etched"].includes(finish)
        || exact && (!row.set || !row.collector_number || !finish)) return null;
    const printing = exact ? ` (${String(row.set).toUpperCase()}) ${row.collector_number} [${finish}]`
      : finish ? ` [${finish}]` : "";
    const text = name + printing, key = JSON.stringify([Boolean(row.is_token), name, row.printing,
      exact ? String(row.set).toUpperCase() : "", exact ? String(row.collector_number) : "", finish]);
    if (!entries.has(key)) entries.set(key, {text, quantity: 0});
    entries.get(key).quantity += quantity;
    cards += quantity;
    if (!Number.isSafeInteger(cards)) return null;
  }
  return cards ? {cards, text: [...entries.values()].map(item => `${item.quantity} ${item.text}`).join("\n") + "\n"} : null;
}

/** Copy the current queue rows with a reference from this shop. */
async function shopCopyShop(view, shop, button) {
  const owned = () => button?.isConnected && shopQueueActive(view) && seesHomeInventory(state.may);
  if (!owned() || button.disabled || view.busy || view.stale) return;
  const listFor = () => shopCopyList(view, shop);
  const list = listFor(), revision = view.data.queue_revision;
  if (!list) { toast("That shop's list isn't available. Refresh Shopping and check its rows."); return; }
  const current = () => owned() && !view.busy && !view.stale && view.data.queue_revision === revision
    && listFor()?.text === list.text;
  button.disabled = true;
  try {
    if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
    await navigator.clipboard.writeText(list.text);
    if (current()) toast(`${plural(list.cards, "card")} copied for ${shop}.`);
  } catch (error) {
    if (!current()) return;
    const sheet = shopTrackQueueSheet(openSheet({title: `Copy ${shop}'s list`, wide: true, onClose: () => {
      if (owned() && !document.querySelector("dialog[open]")) button.focus({preventScroll: true});
    }}), view);
    sheet.shopCopy = shop;
    sheet.queueBusy = () => { if (!current()) sheet.close(); };
    const area = el("textarea", {readonly: "", rows: 12, class: "export-copy shop-copy-text",
      "aria-label": `List for ${shop}`, spellcheck: "false"});
    area.value = list.text;
    sheet.body.append(el("p", {text: "Select and copy the list below."}),
      el("p", {class: "sub", text: `${plural(list.cards, "card")} across Ready to buy and Later. ` +
        "Exact printing requests include the set, collector number and finish."}), area);
    sheetActions(sheet, [{text: "Close", onclick: () => sheet.close()}]);
    area.focus(); area.select();
  } finally {
    if (owned()) button.disabled = false;
  }
}

/** A redraw closes a frozen copy fallback; only its former focus may move to the current shop control. */
function shopCloseCopySheets(view) {
  for (const sheet of [...shopQueueSheets]) {
    if (sheet.queueView !== view || !sheet.shopCopy || sheet.closed) continue;
    const focused = document.activeElement, restore = sheet.dialog.contains(focused);
    sheet.close();
    if (restore) Promise.resolve().then(() => {
      const active = document.activeElement;
      if (!shopQueueActive(view) || !seesHomeInventory(state.may)
          || active?.isConnected && active !== document.body && active !== focused) return;
      const button = Array.from(view.root.querySelectorAll(".shop-store-copy"))
        .find(candidate => candidate.dataset.copyShop === sheet.shopCopy);
      (button || view.root.querySelector(".shop-store-radio"))?.focus({preventScroll: true});
    });
  }
}

/** One read-only top By shop filter/copy control marks canonical rows across every saved category, including long-term. */
function shopByShop(view) {
  shopCloseCopySheets(view);
  if (!seesHomeInventory(state.may) || !(view.data.to_buy || []).length) return null;
  shopNormalizeChoice(view);
  const choices = shopChoices(view);
  // E11-S53: a household whose config.json turns every price-check shop off gets no daily snapshot.
  const off = typeof view.data.shops_off === "string" ? " No price-check shop is set up, so there's no daily shop snapshot." : "";
  return el("section", {class: "shop-by-shop-bar", "aria-labelledby": "shop-by-shop"},
    el("div", {class: "shop-by-shop-head"}, el("h3", {id: "shop-by-shop", text: "By shop"}),
      el("p", {class: "sub", text: `Mark queue rows last seen at a shop (Ready to buy and Later). Check the shop before ordering.${off}`})),
    el("fieldset", {class: "shop-store-choices"}, el("legend", {class: "sr-only", text: "Mark queue rows by shop"}),
      choices.map((choice, index) => {
        const radio = el("input", {type: "radio", class: "shop-store-radio", name: "shopping-shop", value: choice.value,
          id: `shop-choice-${index}`, "data-shop-choice": choice.value, onchange: event => {
            if (!event.currentTarget.checked || !event.currentTarget.isConnected || !shopQueueActive(view)) return;
            if (!shopChoices(view).some(item => item.value === choice.value)) return;
            view.shopChoice = choice.value;
            shopApplyMatches(view);
          }});
        radio.checked = choice.value === view.shopChoice;
        const copy = choice.value.startsWith("shop:") ? el("button", {type: "button", class: "btn btn-quiet shop-store-copy",
          text: "Copy list", "aria-label": `Copy this shop's list for ${choice.text}`, "data-copy-shop": choice.text,
          title: "Copy all Ready to buy and Later rows last seen at this shop.",
          onclick: event => shopCopyShop(view, choice.text, event.currentTarget)}) : null;
        return el("div", {class: "shop-store-row"},
          el("label", {class: "shop-store-choice", for: radio.id}, radio,
            el("span", {class: "shop-store-name", text: choice.text}),
            el("span", {class: "shop-store-counts", text: `${plural(choice.rows, "row")} \u00b7 ${plural(choice.cards, "card")}`})), copy);
      })));
}
