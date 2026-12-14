/* One responsive purchase-queue list across phone and desktop: no dual-DOM reparenting. */
"use strict";

/** Optional server colours are the deck's Planned/library identity; missing data is not colourless. */
function shopDeckSwatch(deck) {
  const colors = deck?.colors;
  if (!Array.isArray(colors) || !colors.every(color => typeof color === "string" && /^[WUBRG]$/.test(color))) return null;
  return deckColourPieces(colors)?.swatch() || null;
}

/** A saved calendar day, not a timestamp guessed from a price or a card-data update. */
function shopCheckDay(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const day = new Date(`${value}T12:00:00`);
  return !Number.isNaN(day.getTime()) && day.getFullYear() === Number(value.slice(0, 4))
    && day.getMonth() + 1 === Number(value.slice(5, 7)) && day.getDate() === Number(value.slice(8, 10)) ? day : null;
}

/** Keep dated reference checks explicit and honest. */
function shopChecked(value, {compact = false, now = Date.now()} = {}) {
  if (!value) return el("span", {class: "shop-checked-unknown", text: "Check date not recorded"});
  const day = shopCheckDay(value), today = new Date(now);
  today.setHours(23, 59, 59, 999);
  const words = `Recorded check date: ${value}`;
  const badge = !compact && day && day.getTime() <= today.getTime() && typeof freshnessBadge === "function"
    ? freshnessBadge(day, {verb: "checked", byDate: true, size: "casual", now,
      staleWords: `checked ${simDay(day, false, now)}`}) : null;
  return el(day ? "time" : "span", {class: "shop-checked", datetime: day ? value : null, title: words},
    badge || (compact ? value : day && day.getTime() <= today.getTime() ? `Checked ${value}` : words));
}

/** Printing intent is spoken once in full; the neutral finish pill sits beside it. */
function shopPrintingIntent(card) { return shopPrinting(card) + (card.finish === "nonfoil" ? ", nonfoil" : ""); }

function shopPrintingMeta(card) {
  const exact = card.printing === "exact";
  return el("span", {class: "shop-printing-meta"}, el("span", {class: "sr-only", text: shopPrintingIntent(card)}),
    el("span", {class: "shop-printing-visual", "aria-hidden": "true"},
      exact ? el("span", {class: "shop-exact-tag", text: `EXACT ${String(card.set || "").toUpperCase()}`}) : "Any printing",
      exact && card.collector_number ? el("span", {text: card.collector_number}) : null,
      finishChip(card.finish), card.finish && !["foil", "etched"].includes(card.finish) ? el("span", {text: card.finish === "nonfoil" ? "Nonfoil" : card.finish}) : null));
}

/** The full saved intent/evidence belongs in the viewer, rather than in a long button name. */
function shopQueueCaption(card) {
  const liveStock = shopSnapshotHasLiveStock(card);
  return [card.deck?.title || card.for ? `For ${card.deck?.title || card.for}` : null,
    shopQueueStateLabel(card.state),
    `Requested printing: ${shopPrintingIntent(card)}`,
    shopPrice(card) ? `Reference price ${shopPrice(card)}` : "Reference price not recorded",
    card.checked ? `Recorded check date: ${card.checked}` : "Check date not recorded",
    liveStock ? null : card.in_stock === "yes" ? "In stock when checked" : card.in_stock === "no" ? "Out of stock when checked" : "Stock not recorded",
    card.notes || null].filter(Boolean).join(". ");
}

/** One compact responsive list for phone and desktop, preserving row identity and write guards. */
function shopQueuePresentation(groups, view, {showFor = true, group = "to-buy", headings = true} = {}) {
  const holder = el("div", {class: "shop-queue-presentation", tabindex: "-1", role: "group",
    "aria-label": group === "long-term" ? "Later" : "Purchase queue"});
  const container = el("div", {class: headings ? "shop-queue-groups" : "shop-rows"});
  const destinations = [];
  for (const [key, title, rows] of groups) {
    const list = headings ? el("div", {class: "shop-rows"}) : container;
    if (headings) container.append(el("section", {class: "shop-queue-group", "data-queue-group": key},
      el("h3", {}, title, el("span", {class: "shop-group-count", text: ` \u00b7 ${plural(rows.length, "row")}`})), list));
    destinations.push({rows, list});
  }
  const addRows = (rows, destination = destinations[0]) => {
    for (const card of rows) {
      const node = shopQueueRow(card, group, showFor, view, false, headings);
      const trigger = node.querySelector(".card-row");
      if (trigger?.matches("div")) trigger.setAttribute("tabindex", "-1");
      destination.list.append(node);
    }
  };
  for (const destination of destinations) addRows(destination.rows, destination);
  holder.append(container);
  holder.appendQueueRows = addRows;
  return holder;
}

/** Focus a newly saved row's visible control and scroll it cleanly into view. */
function shopQueueFocus(button) {
  button.scrollIntoView?.({block: "nearest"});
  button.focus({preventScroll: true});
}
