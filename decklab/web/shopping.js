/* What to buy groups ready and waiting queue copies, calculated shortages and shop research.
 * Orders & deliveries owns orders already placed, their receipts, follow-ups and history.
 * Card pictures open the viewer over their own delivery or queue list. */
"use strict";

const SHOPPING_STATES = {
  ready: "Ready to buy", waiting_for_stock: "Waiting for stock",
  waiting_for_reprint: "Waiting for reprint", deferred: "Deferred", long_term: "Long-term plan",
  pending: "On the way", partial: "Part received", received: "Received",
  cancelled: "Cancelled", ordered: "Ordered", preordered: "Preordered",
};
const SHOP_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const SHOP_SMALL_WORDS = new Set(["a", "an", "and", "at", "for", "in", "of", "on", "the", "to"]);
const SHOP_STRIP = 8;                   // pictures on a delivery card (6 on a phone)
const SHOP_LONG_TERM_SHOWN = 12;        // a long-term deck group's cards before "Show all"
const SHOP_QUEUE_STATES = ["ready", "waiting_for_stock", "waiting_for_reprint", "deferred", "long_term"];
const shopQueueSheets = new Set();

function shopTrackQueueSheet(sheet, view) {
  for (const old of shopQueueSheets) if (old.closed) shopQueueSheets.delete(old);
  sheet.queueView = view;
  shopQueueSheets.add(sheet);
  sheet.dialog.addEventListener("close", () => shopQueueSheets.delete(sheet));
  return sheet;
}

/** Queue sheets, including their printing picker, belong to the person and page that opened them. */
function shopCloseQueueSheets(view = null) {
  for (const sheet of [...shopQueueSheets].reverse()) {
    if (view && sheet.queueView !== view) continue;
    sheet.close();
    shopQueueSheets.delete(sheet);
  }
}

function showShopping(token) {
  return load("/api/shopping", token, drawShopping, { title: "Shopping couldn't be loaded" });
}

/** "5 Oct" ("5 Oct 2025" in another year) for a YYYY-MM-DD date; the text as it is otherwise. */
function shopDay(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  if (!m) return iso || "";
  const year = Number(m[1]), now = new Date().getFullYear();
  return `${Number(m[3])} ${SHOP_MONTHS[Number(m[2]) - 1]}${year === now ? "" : ` ${year}`}`;
}

/** Words of an order id's topic in title case: "a-night-in-the-woods" -> "A Night in the Woods". */
function shopTitleCase(words) {
  return words.map((w, i) => (i && SHOP_SMALL_WORDS.has(w) ? w : capitalise(w))).join(" ");
}

/** An order's topic: its product's name, else its id after the date with the seller's own words taken off the
 * front ("2026-01-05-ebay-goblins" from eBay -> "Goblins"); "" when nothing is left ("2026-01-08-examplegames"). */
function shopTopic(order) {
  const product = (order.components || []).find((c) => c.kind === "product" && c.label);
  if (product) return product.label;
  const seller = String(order.seller || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const words = String(order.id || "").replace(/^\d{4}-\d{2}-\d{2}-/, "").replace(/^product-/, "").split("-").filter(Boolean);
  while (seller && words.length && words[0].length >= 2 && seller.includes(words[0])) words.shift();
  return words.length ? shopTitleCase(words) : "";
}

/** "eBay · Goblins", "Example Games", or the topic alone when the seller isn't recorded. */
function shopOrderTitle(order) {
  const topic = shopTopic(order);
  if (!order.seller) return topic || "Order";
  return topic ? `${order.seller} · ${topic}` : order.seller;
}

/** "3 cards", "13 token cards", "100 cards in the product": what a component holds, in plain words. */
function shopUnits(component) {
  if (component.kind === "tokens") return plural(component.quantity, "token card");
  return plural(component.quantity, "card");
}

/** A state worth a chip on a delivery (the section already says "On the way"): part received (a neutral outline:
 * a delivery state isn't accent, visual-design.md section 6 question 2), preordered. */
function shopOrderChip(order) {
  if (order.status === "partial") return status("outline", "Part received");
  const product = (order.components || []).find((c) => c.kind === "product" && c.status === "pending");
  return product && product.product_status === "preordered" ? status("info", "Preordered") : null;
}

/** The pictures strip of a delivery: up to 8 of its cards (6 on a phone, by CSS, so a rotation needs no
 * redraw), each opening the viewer over the strip, then "+N" for the copies not shown, which opens the whole
 * list. A wide screen shows 7 and "+N" when there are more than 8 printings, a phone 5 and "+N" past 6; each
 * "+N" counts the copies after the pictures shown on that screen. */
function shopStrip(order, items) {
  const wideShown = items.length > SHOP_STRIP ? SHOP_STRIP - 1 : items.length;
  const narrowShown = items.length > SHOP_STRIP - 2 ? SHOP_STRIP - 3 : items.length;
  const group = `delivery-${order.id}`;
  const copies = (list) => list.reduce((sum, { item }) => sum + (Number(item.quantity) || 1), 0);
  const all = copies(items);
  const thumbs = items.slice(0, wideShown).map(({ item, component }, n) => {
    const card = item.card || null;
    const label = `${item.quantity > 1 ? `${item.quantity} × ` : ""}${item.name}`;
    const node = el("button", { type: "button", class: "shop-thumb", title: label, "aria-label": label,
      "aria-haspopup": "dialog", onclick: (e) => (card ? openCard(card, e.currentTarget) : shopContents(order)) },
      // The name is always under the picture, so a picture still loading (or one that can't) shows a word tile,
      // never an empty grey box.
      el("span", { class: "shop-thumb-text", "aria-hidden": "true", text: frontName(item.name) }),
      card && card.img_small
        ? el("img", { src: card.img_small, alt: "", loading: "lazy", decoding: "async", width: 61, height: 85,
          onerror: (e) => e.currentTarget.remove() }) : null,
      item.quantity > 1 ? el("span", { class: "shop-thumb-qty", "aria-hidden": "true", text: `×${item.quantity}` }) : null);
    if (card) viewerItem(node, card, group, `${label} · ${shopUnits(component)} in ${shopOrderTitle(order)}`);
    return el("li", { class: n >= narrowShown ? "shop-wide-only" : null }, node);
  });
  const more = (shown, cls) => el("li", { class: cls }, el("button", { type: "button", class: "shop-thumb shop-thumb-more",
    "aria-label": `Show all ${plural(all, "card")} on the way`, "aria-haspopup": "dialog",
    onclick: () => shopContents(order) }, `+${copies(items.slice(shown))}`));
  if (narrowShown < items.length) thumbs.push(more(narrowShown, "shop-narrow-only"));
  if (wideShown < items.length) thumbs.push(more(wideShown, "shop-wide-only"));
  return el("ul", { class: "shop-strip", "aria-label": "Cards in this delivery" }, thumbs);
}

/** Lead with the pending copies counted by the strip; the rest of a part-received order stays available. */
function shopContents(order) {
  const sheet = openSheet({ title: shopOrderTitle(order), wide: true });
  const group = `contents-${order.id}`;
  const components = (order.components || []).filter(c => c.items?.length);
  const other = components.some(c => c.status !== "pending")
    ? el("details", {class: "shop-other-parts"}, el("summary", {text: "Other parts of this order"})) : null;
  if (other) sheet.body.append(el("h3", {text: "On the way"}));
  for (const component of components) {
    add(component.status === "pending" ? sheet.body : other, [
      components.length > 1 ? el(other ? "h4" : "h3", { class: "shop-contents-head", text: shopComponentWords(component) }) : null,
      el("div", { class: "shop-contents" }, component.items.map((item) => {
        const printing = [item.set && item.set.toUpperCase(), item.collector_number,
          item.finish && item.finish !== "nonfoil" ? capitalise(item.finish) : null].filter(Boolean).join(" ");
        return cardRow(item.card || null, { qty: item.quantity, name: item.name,
          meta: item.card ? (printing || item.card.type_line) : undefined,
          unknownMeta: component.kind === "tokens" ? "Token card" : printing || "No card data",
          viewerGroup: group, caption: `${item.quantity} in ${shopOrderTitle(order)}` });
      }))]);
  }
  if (other) sheet.body.append(other);
  sheetActions(sheet, [{ text: "Close", onclick: () => sheet.close() }]);
  return sheet;
}

/** One component in words: "15 cards", "13 token cards", "Goblin Horde: 100 cards", with its arrival. */
function shopComponentWords(component) {
  const what = component.kind === "product" && component.label
    ? `${component.label}: ${shopUnits(component)}` : capitalise(shopUnits(component));
  if (component.status === "received") return `${what} · arrived ${shopDay(component.received_on)}`;
  if (component.status === "cancelled") return `${what} · cancelled`;
  return what;
}

/** A compact delivery row opens its existing contents, checks and actions in place. */
function shopDelivery(order, checks, view = null) {
  const components = order.components || [];
  const pending = components.filter((c) => c.status === "pending");
  const items = pending.flatMap((component) => (component.items || []).map((item) => ({ item, component })));
  const pictured = items.find(({item, component}) => item.card?.img_small && (component.kind === "tokens"
    || (item.set && item.collector_number && item.card.img_small ===
      `/img/${item.set.toLowerCase()}/${encodeURIComponent(item.collector_number)}/small`)));
  const thumbnail = el("span", {class: "shop-delivery-thumb"}, shellIcon("shopping"), pictured
    ? el("img", {src: pictured.item.card.img_small, alt: pictured.item.name, width: 34, height: 44,
      loading: "lazy", decoding: "async", onerror: event => event.currentTarget.remove()}) : null);
  const total = pending.reduce((sum, c) => sum + (c.quantity || 0), 0);
  const kinds = new Set(pending.map((c) => c.kind));
  const words = kinds.size === 1 && kinds.has("tokens") ? plural(total, "token card") : plural(total, "card");
  const receive = pending.length && mayDo("receipts");
  const href = `#/receipt?order=${encodeURIComponent(order.id)}`;
  const keyHint = receive && view ? `shop-receive-key-${encodeURIComponent(order.id)}` : null;
  const delivery = el("details", { class: "panel shop-delivery" },
    el("summary", { class: "shop-delivery-summary", "aria-keyshortcuts": null,
      "aria-describedby": keyHint, onkeydown: (event) => shopReceiveKey(view, order, event) }, el("h3", {},
      thumbnail, el("span", {class: "shop-delivery-identity"}, el("span", { class: "shop-delivery-head" },
        el("span", { class: "shop-delivery-title", text: shopOrderTitle(order) }), shopOrderChip(order)),
      el("span", { class: "sub shop-delivery-meta", text: [order.ordered_on ? `Ordered ${shopDay(order.ordered_on)}` : "Order date not recorded", words]
        .join(" · ") })))),
    el("div", { class: "shop-delivery-body" },
    keyHint ? el("span", { class: "sr-only shop-receive-description", id: keyHint,
      text: "Enter or Space expands or collapses the row." }) : null,
    items.length ? shopStrip(order, items) : null,
    components.length > 1 ? el("ul", { class: "shop-parts" }, components.map((c) => el("li", { text: shopComponentWords(c) }))) : null,
    order.notes ? el("p", { class: "shop-notes", text: order.notes, title: order.notes }) : null,
    checks.length ? shopChecks(checks) : null,
    el("div", { class: "actions" },
      receive ? el("a", { class: "btn btn-secondary", href, text: "Receive delivery" })
        : el("a", { class: "btn btn-quiet", href, text: "Delivery details" }),
      receive && view ? el("span", { class: "shop-receive-hint", "aria-hidden": "true", hidden: true,
        title: "With this delivery row focused, press R to receive it." }, el("kbd", { text: "R" })) : null,
      shopOrderEditButton(order, view))));
  const summary = delivery.querySelector(".shop-delivery-summary");
  summary.keyboardDelivery = {view, order, hint: delivery.querySelector(".shop-receive-hint"),
    description: delivery.querySelector(".shop-receive-description")};
  return delivery;
}

/** R opens only the focused live delivery row; native Enter/Space keep their disclosure behavior. */
function shopReceiveKey(view, order, event) {
  if (!keyboardCharactersEnabled() || event.defaultPrevented || event.isComposing || event.repeat || event.ctrlKey || event.metaKey || event.altKey
      || String(event.key || "").toLowerCase() !== "r") return;
  const summary = event.currentTarget;
  if (!view || !shopQueueActive(view) || view.busy || view.stale || !summary?.isConnected
      || event.target !== summary || document.activeElement !== summary || !view.root.contains(summary)) return;
  const current = (view.data.orders || []).find((item) => item.id === order.id);
  if (current !== order || !mayDo("receipts") || !(current.components || []).some((part) => part.status === "pending")) return;
  event.preventDefault();
  location.hash = `#/receipt?order=${encodeURIComponent(current.id)}`;
}

/** The checks to make when a delivery arrives. Open on a wide screen; folded on a phone ("Check when it
 * arrives · 2"), so the deliveries stay short there and what to buy is near the top (the receipt page shows the
 * checks again). */
function shopChecks(checks) {
  const narrow = typeof matchMedia === "function" && matchMedia("(max-width: 599px)").matches;
  return el("details", { class: "shop-checks", open: !narrow },
    el("summary", {}, el("span", { text: "Check when it arrives" }),
      checks.length > 1 ? el("span", { class: "shop-checks-count", text: ` · ${checks.length}` }) : null),
    el("ul", {}, checks.map((check) => el("li", { text: check.text }))));
}

/** In-page links for the selected task. A count is part of its link, never a separate hit target. */
function shopJumps(parts) {
  const shown = parts.filter((p) => p.count);
  if (shown.length < 2) return null;
  const mainIds = new Set(["shop-on-the-way", "shop-to-buy", "shop-waiting", "shop-decks", "shop-missing-cards"]);
  const primary = shown.filter((p) => mainIds.has(p.id));
  const secondary = shown.filter((p) => !mainIds.has(p.id));
  const list = (items, className) => el("ul", { class: className }, items.map((p) => el("li", {},
    el("a", { href: `#${p.id}`, onclick: (e) => {
      e.preventDefault();
      if (!e.currentTarget.isConnected) return;
      const target = document.getElementById(p.id);
      if (target) {
        const details = target.closest("details");
        if (details) details.open = true;
        target.setAttribute("tabindex", "-1");
        target.focus({ preventScroll: true });
        target.scrollIntoView({ block: "start" });
      }
    } }, el("span", { class: "shop-jump-label", text: p.label }),
    p.number > 1 ? ["\u00a0", el("span", { class: "shop-jump-count", text: String(p.number) })] : null))));
  return el("nav", { class: "shop-jumps", "aria-label": "Parts of this page" },
    primary.length ? list(primary, "shop-jump-primary") : null,
    secondary.length ? (primary.length
      ? el("details", { class: "shop-jump-more" }, el("summary", { text: "More sections" }), list(secondary, "shop-jump-secondary"))
      : list(secondary, "shop-jump-secondary")) : null);
}

/** A follow-up left open on a delivery that has arrived: what to check, where it came from, and Done. */
function shopFollowUp(check, order) {
  const title = order ? shopOrderTitle(order) : check.seller || "Delivery";
  const component = order && (order.components || []).find((c) => c.id === check.component_id);
  const row = el("li", { class: "shop-followup" },
    el("div", { class: "shop-followup-text" },
      el("p", { text: check.text }),
      el("p", { class: "sub" }, el("a", { href: `#/receipt?order=${encodeURIComponent(check.order_id)}`, text: title }),
        component && component.received_on ? ` · arrived ${shopDay(component.received_on)}` : "")),
    mayDo("orders") ? el("button", { type: "button", class: "btn", text: "Done",
      "aria-label": `Done: ${check.text}`, onclick: () => shopDone(check, row) }) : null);
  return row;
}

/** The follow-ups marked Done whose Undo time hasn't run out: one toast and one timer for all of them, so a
 * second Done never takes the first one's Undo away. */
let shopPendingDone = null;

/** Done on a follow-up: it leaves the list at once, with Undo for 8 seconds (ui.js showToast); the check is
 * marked done (POST /api/shopping/check) when that time is up, unless Undo was pressed. Dones pressed while
 * the toast is up join it ("2 checks marked done."), restart its time, and Undo puts them all back. The focus
 * moves to the next follow-up's Done (else the previous one's, else the toast's Undo), and back to the row's
 * Done when Undo restores it. Returns {commit, cancel} for this row. */
function shopDone(check, row) {
  const list = row.parentNode;
  const visible = () => Array.from(list.children).filter((n) => !n.hidden);
  const before = visible(), at = before.indexOf(row);
  let phase = "waiting";
  row.hidden = true;
  const button = (node) => node && node.querySelector("button");
  const restore = () => {
    row.hidden = false;
    shopFollowUpsCount(list);
  };
  const work = {
    row,
    cancel() { if (phase !== "waiting") return; phase = "cancelled"; restore(); },
    async commit() {
      if (phase !== "waiting") return;
      phase = "sent";
      try {
        await apiWrite("/api/shopping/check", { order: check.order_id, component: check.component_id, check: check.text });
        row.remove();
        shopFollowUpsCount(list);
      } catch (error) {
        restore();
        toast(`That check couldn't be marked done: ${error.message}`);
      }
    },
  };
  const batch = shopPendingDone || { works: [], timer: null };
  shopPendingDone = batch;
  batch.works.push(work);
  clearTimeout(batch.timer);
  batch.timer = setTimeout(() => {
    if (shopPendingDone === batch) shopPendingDone = null;
    batch.works.forEach((w) => w.commit());
  }, UNDO_MS);
  const words = batch.works.length > 1 ? `${batch.works.length} checks marked done.` : "Check marked done.";
  showToast(words, { undo: () => {
    clearTimeout(batch.timer);
    if (shopPendingDone === batch) shopPendingDone = null;
    batch.works.forEach((w) => w.cancel());
    const first = button(batch.works[0].row);
    if (first && first.isConnected) first.focus();
  } });
  shopFollowUpsCount(list);
  const next = before[at + 1] || before[at - 1];
  const undo = document.getElementById("toast-undo");
  const target = button(next) || (undo && undo.querySelector("button"));
  if (target) target.focus();
  return work;
}

/** Keeps the Follow-ups heading's count in step with the rows still shown (none for a single one), and hides
 * the section when none are left. */
function shopFollowUpsCount(list) {
  const section = list && list.closest ? list.closest("section") : null;
  if (!section) return;
  const left = Array.from(list.children).filter((n) => !n.hidden).length;
  section.hidden = !left;
  const count = section.querySelector(".shop-count");
  if (count) {
    count.textContent = String(left);
    count.setAttribute("aria-label", `${left} items`);
    count.hidden = left <= 1;
  }
}

/** The printing a queued card asks for, in words: "Any printing", "Exact: FDN 2 foil". */
function shopPrinting(card) {
  const finish = card.finish && card.finish !== "nonfoil" ? card.finish : "";
  if (card.printing !== "exact") return finish ? `Any printing, ${finish}` : "Any printing";
  return `Exact: ${[card.set && card.set.toUpperCase(), card.collector_number, finish].filter(Boolean).join(" ")}`;
}

/** A dated retailer reference observation, never a claim of live stock. null without one. */
function shopPrice(card) {
  if (card.listed_aud === "" || card.listed_aud == null) return null;
  const amount = Number(card.listed_aud);
  if (!Number.isFinite(amount)) return null;
  return `${listedAud(amount)}${card.listed_at ? ` at ${card.listed_at}` : ""}`;
}

/** A queued card as a row: its picture, copies, what it's for and which printing, a chip for a state that
 * isn't "ready", the reference price at the end. A deck link sits outside the card-viewer button. */
function shopQueueRow(card, group, showFor = true, view = null, showLongTerm = false, grouped = false) {
  const price = shopPrice(card);
  const chips = [!grouped && card.state && card.state !== "ready" && (showLongTerm || card.state !== "long_term") ? status("warn", SHOPPING_STATES[card.state]) : null,
    !view && card.in_stock === "no" && price ? status("plain", "Out of stock when checked") : null].filter(Boolean);
  const deck = showFor ? card.deck : null;
  const reason = grouped && ["waiting_for_stock", "waiting_for_reprint"].includes(card.state) ? SHOPPING_STATES[card.state]
    : grouped && !SHOP_QUEUE_STATES.includes(card.state) ? `State: ${card.state || "not recorded"}` : null;
  const meta = [showFor && !deck && card.for ? card.for : null, shopPrinting(card), reason].filter(Boolean).join(" · ");
  const row = cardRow(card.card || null, { qty: card.quantity, name: card.name, meta, unknownMeta: meta, chips,
    aside: null, viewerGroup: group, caption: shopQueueCaption(card) });
  const metaNode = row.querySelector("small");
  if (metaNode) add(clear(metaNode), [showFor && !deck && card.for ? `${card.for} \u00b7 ` : null,
    shopPrintingMeta(card), reason ? ` \u00b7 ${reason}` : null]);
  if (row.matches("button")) row.setAttribute("aria-label", `${card.name}, ${plural(card.quantity, "copy", "copies")}`);
  const move = view && mayDo("orders") && view.data.queue_revision && card.queue_row
    ? shopQueueMove(card, view) : null;
  const reprints = reprintInfo(card), snapshot = shopSnapshotLine(card, view), need = shopQueueNeedNote(card, view);
  const history = snapshot ? shopHistoryButton(card, view) : null;   // E5-S29, shopping-history.js
  if (history) snapshot.append(history);
  return view || deck || move || price || reprints || snapshot || need ? el("div", { class: `shop-queue-row${shopSnapshotBack(card) ? " shop-queue-back" : ""}`,
    "data-shop-queue": view ? String(card.queue_row || "") : null, "data-shop-name": view ? shopQueueShop(card) : null,
    "data-shop-match": view && shopMatches(view, card) ? "true" : null }, row,
    need, view ? shopQueueResearch(card) : price ? shopReference(card) : null, snapshot,
    view ? el("span", { class: "sr-only shop-match-words", text: shopMatches(view, card) ? "Matches selected shop." : "" }) : null,
    deck ? el("a", { class: "shop-queue-deck", href: deckHref(deck.id) }, shopDeckSwatch(deck), deck.title) : null, reprints, move) : row;
}

/** Move controls stay outside the card viewer. Only the existing purchase state changes. */
function shopQueueMove(card, view) {
  const error = el("div", { class: "form-error", role: "alert", hidden: true });
  const menu = menuButton("Move", SHOP_QUEUE_STATES.filter((key) => key !== card.state).map((key) => ({
    label: SHOPPING_STATES[key], onclick: () => shopMoveQueue(card, key, view, error),
  })), { aria: `Move ${card.name} to another category`, buttonClass: "btn btn-quiet shop-category-move" });
  const button = menu.querySelector(".menu-button");
  button.setAttribute("data-queue-row", card.queue_row);
  button.addEventListener("click", () => shopQueueMenuPosition(button, menu.querySelector(".menu")));
  const details = el("button", { type: "button", class: "btn btn-quiet shop-queue-edit shop-queue-write",
    "data-queue-row": card.queue_row, text: "Details…", "aria-label": `Change ${card.name}`,
    onclick: () => shopQueueSheet(view, card) });
  button.disabled = details.disabled = Boolean(view.busy || view.stale);
  button.setAttribute("class", `${button.getAttribute("class")} shop-queue-write`);
  return el("div", { class: "shop-queue-actions" }, el("div", { class: "actions" }, menu, details, shopMarketTargetButton(card, view)), error);
}

/** All queue writes share one revision and one pending request, including Move. */
function shopQueueBusy(view, busy) {
  view.busy = busy;
  view.root.querySelectorAll(".shop-queue-write").forEach((button) => { button.disabled = busy || view.stale; });
  for (const sheet of shopQueueSheets) {
    if (sheet.queueView !== view) continue;
    if (sheet.queueBusy) { sheet.queueBusy(); continue; }
    sheet.dialog.querySelectorAll("button").forEach((button) => {
      if (["Save", "Add card", "Remove…", "Remove card"].includes(button.textContent)) button.disabled = busy || view.stale;
    });
  }
  refreshKeyboardHints();
}

/** An order sheet previewing or saving: its primary action (just redrawn by the sheet's actions()) shows a
 * spinner and words, and the sheet says it's busy, so the greyed form doesn't look frozen. */
function shopSheetBusy(sheet, busyNow, words) {
  if (busyNow) sheet.body.setAttribute("aria-busy", "true");
  else sheet.body.removeAttribute("aria-busy");
  const primary = busyNow ? [...sheet.foot.querySelectorAll(".btn-primary")].pop() : null;
  if (primary) busy(primary, words);
}

function shopQueueActive(view) {
  return view.root.isConnected && view.token === routeToken && state.profile && state.profile.id === view.profile;
}

/** Quantity and notes can change without replacing a row's printing or research. */
function shopQueueSheet(view, card = null) {
  if (!shopQueueActive(view) || view.busy || view.stale) return null;
  const sheet = shopTrackQueueSheet(openSheet({ title: card ? card.name : "Add a card to the purchase queue" }), view);
  const form = el("form", { class: "shop-queue-form" });
  const inputs = {};
  const field = (key, label, tag = "input", props = {}, children = []) => {
    const input = el(tag, { id: `shop-${key}-${sheet.heading.id}`, "data-queue-field": key, ...props }, children);
    inputs[key] = input;
    form.append(el("label", { class: "field", for: input.id }, el("span", { text: label }), input));
    return input;
  };
  let printing = null, nameSeq = 0, timer = null;
  const alive = () => !sheet.closed && shopQueueActive(view);
  if (!card) {
    const names = el("datalist", { id: `shop-names-${sheet.heading.id}` });
    const name = field("name", "Card name", "input", { type: "text", required: true, maxlength: 150,
      autocomplete: "off", autocapitalize: "none", spellcheck: "false", list: names.id });
    const searchHint = el("p", { class: "field-hint", role: "status", hidden: true });
    form.append(names, searchHint);
    name.addEventListener("input", () => {
      clearTimeout(timer);
      const seq = ++nameSeq, query = name.value.trim();
      printing = null;
      sayPrinting();
      clear(names);
      if (query.length < 2) return;
      timer = setTimeout(async () => {
        if (!alive()) return;
        try {
          const answer = await api(`/api/cards/search?q=${encodeURIComponent(query)}&limit=8`);
          if (alive() && seq === nameSeq && name.value.trim() === query)
            add(names, (answer.cards || []).map((item) => el("option", { value: item.name })));
          if (alive() && seq === nameSeq) searchHint.hidden = true;
        } catch (failure) {
          // Save still checks the entered name; say the suggestions are missing, as Record an order does.
          if (alive() && seq === nameSeq) {
            searchHint.textContent = `Card search couldn't load: ${failure.message}. You can still enter its full name.`;
            searchHint.hidden = false;
          }
        }
      }, 180);
    });
  } else form.append(el("p", { class: "sub", text: [card.for, shopPrinting(card)].filter(Boolean).join(" · ") }));
  field("quantity", "Copies", "input", { type: "number", inputmode: "numeric", min: 1, max: 9999,
    step: 1, required: true, value: card ? card.quantity : 1 });
  if (!card) {
    const category = field("state", "Category", "select", {}, SHOP_QUEUE_STATES.map((key) =>
      el("option", { value: key, text: SHOPPING_STATES[key] })));
    category.value = "ready";
    const deck = field("deck", "For deck", "select", {}, [el("option", { value: "", text: "Not for a deck" }),
      ...(view.data.queue_decks || []).map((item) => el("option", { value: item.id, text: item.title }))]);
    deck.value = "";
  }
  const notes = field("notes", "Notes", "input", { type: "text", maxlength: 2000 });
  notes.value = card ? card.notes || "" : "";
  const printingWords = el("p", { class: "field-hint" });
  const bonusWords = el("p", { class: "note note-warn shop-bonus-warning", role: "status", hidden: true });
  function sayPrinting() {
    printingWords.textContent = printing
      ? `Exact: ${printing.set.toUpperCase()} ${printing.number} ${printing.finish}` : "Any printing, nonfoil";
    const exact = printing || (card?.printing === "exact" ? {set: card.set, number: card.collector_number, finish: card.finish} : null);
    const products = exact && typeof exact.set === "string" && typeof exact.number === "string"
      && seesHomeInventory(state.may) && Array.isArray(view.data.bonus_printings)
      ? view.data.bonus_printings.filter(row => row && row.set === exact.set.toLowerCase()
        && row.collector_number === exact.number && row.finish === exact.finish && Array.isArray(row.products))
        .flatMap(row => row.products).filter(name => typeof name === "string" && name) : [];
    bonusWords.textContent = [...new Set(products)].map(name => `Expected as the bonus card in ${name}.`).join(" ");
    bonusWords.hidden = !products.length;
  }
  sayPrinting();
  if (!card) form.append(el("div", { class: "field" }, el("span", { text: "Printing" }), printingWords,
    el("div", { class: "actions" },
      el("button", { type: "button", class: "btn", text: "Choose exact printing…", onclick: async () => {
        const name = inputs.name.value.trim();
        if (!name || view.busy) { inputs.name.focus(); return; }
        const picked = await pickPrinting(name, { current: printing, title: `Printing for ${name}`,
          onOpen: (picker) => shopTrackQueueSheet(picker, view) });
        if (alive() && inputs.name.value.trim() === name && picked && picked.set) { printing = picked; sayPrinting(); }
      } }),
      el("button", { type: "button", class: "btn btn-quiet", text: "Any printing", onclick: () => { printing = null; sayPrinting(); } }))));
  form.append(bonusWords);
  const error = el("div", { class: "form-error", role: "alert", hidden: true });
  sheet.queueError = error;
  form.append(error);
  sheet.body.append(form);
  const submit = async () => {
    if (!alive() || view.busy || view.stale) return;
    const quantity = Number(inputs.quantity.value);
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 9999) {
      error.textContent = "Copies must be a whole number from 1 to 9999."; error.hidden = false; inputs.quantity.focus(); return;
    }
    let values = { quantity, notes: notes.value };
    if (!card) {
      const name = inputs.name.value.trim();
      if (!name) { error.textContent = "Enter a card name."; error.hidden = false; inputs.name.focus(); return; }
      const deck = (view.data.queue_decks || []).find((item) => item.id === inputs.deck.value);
      values = { ...values, name, state: inputs.state.value, for: deck ? deck.title : "",
        source: deck ? `magic/decks/${deck.id}.md` : "", printing: printing ? "exact" : "any",
        set: printing ? printing.set : "", collector_number: printing ? printing.number : "",
        finish: printing ? printing.finish : "nonfoil" };
    }
    await shopSaveQueue(view, sheet, error, card ? { action: "edit", row: card.queue_row, values }
      : { action: "add", values }, card);
  };
  form.addEventListener("submit", (event) => { event.preventDefault(); submit(); });
  sheetActions(sheet, [card ? { text: "Remove…", kind: "danger btn-quiet", onclick: () => shopRemoveQueueSheet(view, card, sheet) } : null,
    { text: "Cancel", onclick: () => sheet.close() }, { text: card ? "Save" : "Add card", kind: "primary", onclick: submit }]);
  (inputs.name || inputs.quantity).focus();
  return sheet;
}

function shopRemoveQueueSheet(view, card, parentSheet) {
  if (!shopQueueActive(view) || view.busy || view.stale) return null;
  const sheet = shopTrackQueueSheet(openSheet({ title: `Remove ${card.name}?` }), view);
  const reason = el("input", { type: "text", id: `shop-reason-${sheet.heading.id}`, "data-queue-field": "reason",
    maxlength: 2000, required: true });
  const error = el("div", { class: "form-error", role: "alert", hidden: true });
  sheet.queueError = error;
  add(sheet.body, [el("p", { text: `Remove ${card.quantity} ${card.quantity === 1 ? "copy" : "copies"} from the purchase queue.` }),
    el("label", { class: "field", for: reason.id }, el("span", { text: "Reason" }), reason), error]);
  sheetActions(sheet, [{ text: "Cancel", onclick: () => sheet.close() },
    { text: "Remove card", kind: "danger btn-primary", onclick: async () => {
      if (!reason.value.trim()) { error.textContent = "Enter a reason for removing this card."; error.hidden = false; reason.focus(); return; }
      const saved = await shopSaveQueue(view, sheet, error,
        { action: "remove", row: card.queue_row, reason: reason.value.trim() }, card);
      if (saved) {
        parentSheet?.close();
        const addButton = view.root.querySelector(".shop-queue-add");
        if (addButton && shopQueueActive(view)) addButton.focus({ preventScroll: true });
      }
    } }]);
  reason.focus();
  return sheet;
}

/** Save before changing the page. Structural changes re-number rows in the returned revision's order. */
async function shopSaveQueue(view, sheet, error, body, card) {
  if (sheet.closed || !shopQueueActive(view) || view.busy || view.stale) return false;
  const row = card && card.queue_row, expect = view.data.queue_revision;
  shopQueueBusy(view, true);
  sheet.dialog.querySelectorAll("button").forEach((button) => { button.disabled = true; });
  // The sheet's one primary action shows the wait in words, so the form doesn't just go grey.
  const pressed = [...sheet.foot.querySelectorAll(".btn-primary")].pop() || null;
  if (pressed) busy(pressed, body.action === "remove" ? "Removing…" : "Saving…");
  sheet.body.setAttribute("aria-busy", "true");
  error.hidden = true;
  let focusAfter = null;
  try {
    const answer = await apiWrite("/api/shopping/queue", { ...body, expect });
    if (!shopQueueActive(view)) { shopCloseQueueSheets(view); return false; }
    const queue = view.data.to_buy;
    shopQueueNeedForget(queue, card);              // E5-S37: a changed card's marks wait for the next read
    if (body.action === "remove") queue.splice(row - 1, 1);
    else if (body.action === "edit") {
      // A corrected identity may change token/playable classification. Metadata-only
      // edits retain positive token evidence while the card cache is unavailable.
      if (["name", "set", "collector_number", "finish"].some(key => (card[key] || "") !== (answer.item[key] || "")))
        delete card.is_token;
      Object.assign(card, answer.item);
      shopQueueNeedForget(queue, card);
      if (Object.hasOwn(answer, "reprints")) card.reprints = answer.reprints;
      if (Object.hasOwn(answer, "shop_snapshot")) card.shop_snapshot = answer.shop_snapshot;
      if (Object.hasOwn(answer, "shop_snapshots")) card.shop_snapshots = answer.shop_snapshots;
    }
    else {
      const item = { ...answer.item, card: answer.item.card || null, deck: (view.data.queue_decks || []).find((deck) =>
        answer.item.source === `magic/decks/${deck.id}.md`) || null };
      if (Object.hasOwn(answer, "reprints")) item.reprints = answer.reprints;
      shopQueueNeedForget(queue, item);
      queue.push(item);
      if (item.state === "long_term") view.expanded.add(item.deck ? item.deck.id : item.for || "");
    }
    queue.forEach((item, index) => { item.queue_row = index + 1; });
    view.data.queue_revision = answer.revision;
    view.redraw();
    sheet.close();
    focusAfter = body.action === "edit" ? Array.from(view.root.querySelectorAll(".shop-queue-edit"))
      .find((button) => Number(button.dataset.queueRow) === row) : view.root.querySelector(".shop-queue-add");
    const savedWords = body.action === "remove" ? `${card.name} removed from the purchase queue.`
      : body.action === "edit" ? `${card.name} updated.` : `${answer.item.name} added to the purchase queue.`;
    toast(savedWords + (Array.isArray(answer.warnings) ? " " + answer.warnings.filter(word => typeof word === "string").join(" ") : ""));
    return true;
  } catch (failure) {
    if (!shopQueueActive(view)) { shopCloseQueueSheets(view); return false; }
    if (sheet.closed) return false;
    view.stale = failure.status === 409;
    const boxes = view.stale ? [...shopQueueSheets].filter((open) => open.queueView === view)
      .map((open) => open.queueError).filter(Boolean) : [error];
    for (const box of boxes) {
      const refresh = el("button", { type: "button", class: "btn btn-quiet", text: "Refresh Shopping",
        onclick: () => { shopCloseQueueSheets(); route(); } });
      clear(box).append(el("p", { text: `The purchase queue couldn't be saved: ${failure.message}` }), refresh);
      box.hidden = false;
      if (box === error) refresh.focus();
    }
    return false;
  } finally {
    // Back to its words first: the enabling below goes by each button's text.
    if (pressed) unbusy(pressed);
    sheet.body.removeAttribute("aria-busy");
    shopQueueBusy(view, false);
    if (!sheet.closed) sheet.dialog.querySelectorAll("button").forEach((button) => {
      button.disabled = view.stale && (button.textContent === "Save" || button.textContent === "Add card" || button.textContent === "Remove card");
    });
    if (focusAfter && shopQueueActive(view)) shopQueueFocus(focusAfter);
  }
}

/** Serialise moves on this page; a conflict leaves the row in place until Shopping is refreshed. */
async function shopMoveQueue(card, next, view, error) {
  if (view.busy || view.stale || !shopQueueActive(view) || next === card.state) return;
  shopQueueBusy(view, true);
  error.hidden = true;
  const buttons = view.root.querySelectorAll(".shop-category-move");
  buttons.forEach((button) => { button.disabled = true; });
  let retry = null, focusAfter = null;
  try {
    const answer = await apiWrite("/api/shopping/queue", { row: card.queue_row, state: next, expect: view.data.queue_revision });
    if (!shopQueueActive(view)) return;
    card.state = next;
    if (Object.hasOwn(answer, "reprints")) card.reprints = answer.reprints;
    if (Object.hasOwn(answer, "shop_snapshot")) card.shop_snapshot = answer.shop_snapshot;
    if (Object.hasOwn(answer, "shop_snapshots")) card.shop_snapshots = answer.shop_snapshots;
    view.data.queue_revision = answer.revision;
    if (next === "long_term") view.expanded.add(card.deck ? card.deck.id : card.for || "");
    view.redraw();
    focusAfter = Array.from(view.root.querySelectorAll(".shop-category-move"))
      .find((button) => Number(button.dataset.queueRow) === card.queue_row);
    toast(`${card.name} moved to ${SHOPPING_STATES[next]}.`);
  } catch (failure) {
    if (!shopQueueActive(view)) return;
    view.stale = failure.status === 409;
    retry = el("button", { type: "button", class: "btn btn-quiet", text: "Refresh Shopping", onclick: () => route() });
    clear(error).append(el("p", { text: `The card couldn't be moved: ${failure.message}` }),
      retry);
    error.hidden = false;
  } finally {
    shopQueueBusy(view, false);
    if (view.root.isConnected) {
      view.root.querySelectorAll(".shop-category-move").forEach((button) => { button.disabled = Boolean(view.stale); });
      if (retry) shopQueueFocus(retry);
      else if (focusAfter && shopQueueActive(view)) shopQueueFocus(focusAfter);
    }
  }
}

/** A deck's player in words: the home profile who plays it, "Either of you" for both. */
function shopPlayer(player) {
  if (player === "either") return "Either of you";
  const found = (state.profiles || []).find((p) => (p.space || HOME_SPACE) === HOME_SPACE && p.plays_as === player);
  return found ? found.name : null;
}

/** A deck still missing cards: a link to its Cards tab filtered to the missing ones. How many are missing is
 * plain words (an idea deck missing cards is normal, not an error); chips only for what's worth noticing,
 * always under the name: copies on the way, copies in the long-term plan. */
function shopDeckMissing(deck, planned, identity) {
  const meta = [deck.kind === "commander" ? "Commander" : "60-card", shopPlayer(deck.player)].filter(Boolean).join(" · ");
  const chips = [deck.on_the_way ? status("info", `${deck.on_the_way} on the way`) : null,
    planned ? status("good", `${planned} in the long-term plan`) : null].filter(Boolean);
  return el("li", {}, el("a", { class: "shop-deck", href: `${deckHref(deck.id)}&tab=cards&filter=missing` },
    el("span", { class: "shop-deck-cover", "aria-hidden": "true" }, shellIcon("decks"), shopDeckSwatch(identity)),
    el("span", { class: "shop-deck-body" }, el("strong", { class: "shop-deck-title", text: deck.title }),
      el("small", { text: meta }), chips.length ? el("span", { class: "chips" }, chips) : null),
    el("span", { class: "shop-deck-shortage", text: `${deck.missing} missing` })));
}

/** The decks still missing cards in two groups: the ones built or being built, then the ideas. */
function shopDecksMissing(decks, planned, choices) {
  const identities = new Map(choices.map(d => [d.id, d]));
  const groups = [["Built and being built", decks.filter((d) => d.status !== "idea")],
    ["Ideas", decks.filter((d) => d.status === "idea")]].filter(([, list]) => list.length);
  return groups.map(([words, list]) => el("div", { class: "shop-deck-group" },
    el("h3", { text: words }),
    el("ul", { class: "shop-decks" }, list.map(deck =>
      shopDeckMissing(deck, planned.get(deck.id), identities.get(deck.id))))));
}

/** The long-term plan as groups by deck, each its cards as rows (12 at first, then "Show all"). */
function shopLongTerm(rows, view = null) {
  const groups = new Map();
  for (const row of rows) {
    const key = row.deck ? row.deck.id : row.for || "";
    if (!groups.has(key)) groups.set(key, { deck: row.deck, name: row.deck ? row.deck.title : row.for || "Not for a deck yet", rows: [] });
    groups.get(key).rows.push(row);
  }
  return [...groups.entries()].map(([key, group]) => {
    const copies = group.rows.reduce((sum, r) => sum + (r.quantity || 0), 0);
    const list = view ? shopQueuePresentation([["long_term", "Long-term", []]], view, {showFor: false, group: "long-term", headings: false})
      : el("div", { class: "shop-rows" });
    let shownCount = 0;
    const draw = (all) => {
      const shown = all ? group.rows : group.rows.slice(0, SHOP_LONG_TERM_SHOWN);
      if (view) list.appendQueueRows(shown.slice(shownCount));
      else add(list, shown.slice(shownCount).map((r) => shopQueueRow(r, "long-term", false)));
      shownCount = shown.length;
    };
    const expanded = view && view.expanded.has(key);
    draw(expanded);
    const more = !expanded && group.rows.length > SHOP_LONG_TERM_SHOWN
      ? el("button", { type: "button", class: "btn btn-quiet btn-inline shop-long-more", text: `Show all ${group.rows.length}`,
        onclick: (e) => {
          if (view && (!e.currentTarget.isConnected || !shopQueueActive(view))) return;
          if (view) view.expanded.add(key); draw(true); e.currentTarget.remove();
        } }) : null;
    return el("div", { class: "shop-group", "data-long-key": key },
      el("h3", {}, group.deck ? el("a", { href: deckHref(group.deck.id) }, shopDeckSwatch(group.deck), group.name) : group.name,
        el("span", { class: "shop-group-count", text: ` · ${plural(copies, "card")}` })),
      list, more);
  });
}

/** A past order in the history, with any matching items beside its delivery details. */
function shopPastOrder(order, view, matches = []) {
  const total = (order.components || []).reduce((sum, c) => sum + (c.quantity || 0), 0);
  return el("li", { class: "shop-past" },
    el("a", { href: `#/receipt?order=${encodeURIComponent(order.id)}` },
      el("strong", { text: shopOrderTitle(order) }),
      el("small", { text: [order.ordered_on ? shopDay(order.ordered_on) : null, plural(total, "card")].filter(Boolean).join(" · ") }),
      matches.map(({ item, component }) => el("small", { class: "shop-past-match",
        text: `${num(item.quantity)} × ${item.name} · ${SHOPPING_STATES[component.status]}` }))),
    order.status === "cancelled" ? status("plain", "Cancelled") : null, shopOrderEditButton(order, view));
}

/** Search the recorded names, including both faces of a paired token, in the loaded history. */
function shopOrderHistory(orders, view) {
  const results = el("ul", { class: "shop-pasts", id: "shop-past-orders" });
  const feedback = el("p", { class: "sub", role: "status", "aria-atomic": "true" });
  const search = el("input", { type: "search", id: "shop-past-search", autocomplete: "off",
    "aria-controls": "shop-past-orders", oninput: redraw });
  const reset = el("button", { type: "button", class: "btn btn-quiet", text: "Clear search", onclick: () => {
    search.value = "";
    search.focus();
    redraw();
  } });

  function redraw() {
    const query = search.value.trim().toLowerCase();
    const rows = [];
    for (const order of orders) {
      const matches = [];
      if (query) {
        for (const component of order.components || []) {
          for (const item of component.items || []) {
            if (item.name.toLowerCase().includes(query)) matches.push({ item, component });
          }
        }
        if (!matches.length) continue;
      }
      rows.push(shopPastOrder(order, view, matches));
    }
    reset.hidden = !search.value;
    feedback.textContent = query ? (rows.length ? `${plural(rows.length, "matching order")}` : "No matching orders.") : "";
    add(clear(results), rows);
  }

  redraw();
  return el("details", { class: "shop-history" },
    el("summary", { text: `Order history · ${plural(orders.length, "order")}` }),
    el("div", { class: "shop-past-filter" },
      el("label", { class: "field", for: "shop-past-search" }, el("span", { text: "Search by card or token name" }), search),
      reset),
    feedback, results);
}

/** A section with its heading, a count when there's more than one thing in it, and one line saying what it is. */
function shopSection(id, title, count, description, ...content) {
  return el("section", { class: "shop-section", "aria-labelledby": id },
    el("div", { class: "shop-section-head" }, el("h2", { id, text: title }),
      count > 1 ? el("span", { class: "shop-count", text: String(count), "aria-label": `${count} items` }) : null),
    description ? el("p", { class: "shop-description", text: description }) : null, content);
}

function shopTaskLinks(task, waiting) {
  return el("nav", { class: "segmented shop-tasks", "aria-label": "Shopping tasks" },
    el("a", { href: "#/shopping?view=buy", "aria-current": task === "buy" ? "page" : null, text: "What to buy" }),
    el("a", { href: "#/shopping?view=orders", "aria-current": task === "orders" ? "page" : null,
      "aria-label": waiting ? `Orders & deliveries, ${plural(waiting, "order")} on the way` : null },
    "Orders & deliveries", waiting ? el("span", { class: "shop-task-count", "aria-hidden": "true", text: String(waiting) }) : null));
}

function drawShopping(data) {
  if (typeof noteDeliveries === "function") noteDeliveries(data);     // the top bar's badge (shell.js)
  if (!data.to_buy) data.to_buy = [];
  const task = parseHash().params.get("view") === "orders" ? "orders" : "buy";
  const view = { data, expanded: new Set(), queuePresentations: [], queueOrder: "state", busy: false, stale: false, root: null, redraw: null,
    token: routeToken, profile: state.profile && state.profile.id };
  view.addButton = mayDo("orders") && data.queue_revision ? el("button", { type: "button",
    class: "btn btn-primary shop-queue-add shop-queue-write",
    "aria-label": "Add card to the purchase queue", onclick: () => shopQueueSheet(view) },
    el("span", {class: "shop-queue-add-label", text: "Add card"})) : null;
  view.addHome = view.addButton ? el("span", {class: "shop-add-home"}, view.addButton) : null;
  const queue = data.to_buy || [], orders = data.orders || [], checks = data.checks || [];
  const waiting = orders.filter((order) => (order.components || []).some((c) => c.status === "pending"));
  const history = orders.filter((order) => !waiting.includes(order));
  const followUps = checks.filter((check) => check.status === "received");
  const onArrival = (order) => checks.filter((check) => check.order_id === order.id && check.status === "pending");
  const decks = data.decks_missing || [];
  const emptyCombined = el("div", { class: "shop-empty-combined" });
  const pageEmpty = el("div", { class: "empty shop-empty" }, el("p", { text: "Nothing is ready to buy." }),
    el("a", { class: "btn", href: "#/wishlist", text: "Open your wishlist" }), emptyCombined);
  const buySlot = el("div", { class: "shop-queue-slot" });
  const deckSlot = el("div", { class: "shop-queue-slot" });
  const longSlot = el("div", { class: "shop-long-slot" });
  const missingSlot = el("div", { class: "shop-buying-slot shop-missing-slot" });
  const storeSlot = el("details", { class: "shop-research" });
  const matchSlot = el("div", { class: "shop-match-slot", role: "status", "aria-live": "polite" });
  view.matchSlot = matchSlot;
  const jumpSlot = el("div");

  // Keep delivery, Undo and history nodes across queue redraws.
  const main = [
    shopSection("shop-on-the-way", "On the way", waiting.length, null,
      waiting.length ? [el("div", { class: "shop-deliveries" }, waiting.map((order) => shopDelivery(order, onArrival(order), view))),
        typeof shopStorageFill === "function" ? shopStorageFill(view) : null]
        : emptyBox("Nothing is on the way.")),
    followUps.length ? shopSection("shop-follow-ups", "Follow-ups", followUps.length,
      "Checks left open on deliveries that have arrived.",
      el("ul", { class: "shop-followups" }, followUps.map((check) => shopFollowUp(check, orders.find((o) => o.id === check.order_id))))) : null,
    history.length ? shopOrderHistory(history, view) : null,
  ];
  const sideNode = el("div", { class: "shop-side shop-detail-pane" }, matchSlot, buySlot, longSlot, missingSlot, deckSlot, storeSlot);
  // Redraw only buying controls and their counts. Deliveries and pending follow-up Undo keep their nodes.
  view.redraw = () => {
    shopReturnQueueAdd(view);
    view.queueControls = view.queueAddSlot = null;
    view.queuePresentations = [];
    shopNormalizeChoice(view);
    const ready = queue.filter((card) => card.state === "ready");
    const waitingIntent = queue.filter((card) => !["ready", "long_term"].includes(card.state));
    const later = queue.filter((card) => card.state === "long_term");
    const planned = new Map();
    for (const row of later) if (row.deck) planned.set(row.deck.id, (planned.get(row.deck.id) || 0) + (row.quantity || 0));
    clear(buySlot);
    if (ready.length) buySlot.append(shopSection("shop-to-buy", "Ready to buy", ready.length,
      "Shared purchase queue copies ready to order.",
      shopQueueControls(view), shopQueueGroups(ready, view)));
    clear(deckSlot);
    if (decks.length) deckSlot.append(shopSection("shop-decks", "Decks still missing cards", decks.length,
      "Open a deck to review its shortages and decide what to buy.", shopDecksMissing(decks, planned, data.queue_decks || [])));
    clear(longSlot);
    if (waitingIntent.length || later.length) longSlot.append(shopSection("shop-waiting", "Waiting / later", waitingIntent.length + later.length,
      "Shared queue copies waiting for stock, a reprint or a later purchase.",
      !ready.length && waitingIntent.length ? shopQueueControls(view) : null,
      waitingIntent.length ? shopQueueGroups(waitingIntent, view) : null,
      later.length ? el("div", { class: "shop-later" }, el("h3", { id: "shop-long-term", text: "Long-term plan" }),
        shopLongTerm(later, view)) : null));
    const combined = typeof shopCombinedSection === "function" ? shopCombinedSection(view) : null;   // shopping-combined.js
    clear(missingSlot); add(missingSlot, [shopMissingCards(view), combined]);
    const research = task === "buy" ? [shopByShop(view), shopBaskets(view)].filter(Boolean) : [];
    clear(storeSlot); storeSlot.hidden = !research.length;
    if (research.length) add(storeSlot, [el("summary", { text: "Shop research and baskets" }), research]);
    clear(jumpSlot);
    const missing = data.missing_cards;
    const missingShown = missing && (!missing.ready || (missing.rows || []).length || (missing.errors || []).length || (missing.warnings || []).length);
    // A combined calculation counts as content after a choice; until then the empty state offers the entry.
    const chosen = combined && shopCombinedChosen(view);
    const hasBuying = Boolean(queue.length || decks.length || missingShown || chosen || research.length);
    sideNode.hidden = task !== "buy" || !hasBuying;
    pageEmpty.hidden = task !== "buy" || hasBuying;
    clear(emptyCombined); if (combined && !pageEmpty.hidden) add(emptyCombined, [shopCombinedStart(view)]);
    const jumps = shopJumps(task === "orders" ? [
      { id: "shop-on-the-way", label: "On the way", count: waiting.length, number: waiting.length },
      { id: "shop-follow-ups", label: "Follow-ups", count: followUps.length, number: followUps.length },
    ] : [
      { id: "shop-to-buy", label: "Ready to buy", count: ready.length, number: ready.length },
      { id: "shop-waiting", label: "Waiting / later", count: waitingIntent.length + later.length, number: 0 },
      { id: "shop-decks", label: "Decks missing cards", count: decks.length, number: decks.length },
      { id: "shop-missing-cards", label: "Missing cards", count: missingShown, number: (missing?.rows || []).length },
      { id: "shop-combined", label: "Combined shortages", count: combined && hasBuying ? 1 : 0, number: 0 },
      { id: "shop-by-shop", label: "By shop", count: queue.length, number: 0 },
      { id: "shop-baskets", label: "Baskets", count: Boolean(data.baskets) && seesHomeInventory(state.may), number: 0 },
    ]);
    if (jumps) jumpSlot.append(jumps);
    shopApplyMatches(view);
  };
  view.redraw();
  const layout = el("div", { class: "shop-layout" },
    el("div", { class: "shop-main shop-list-pane", hidden: task !== "orders" }, main), sideNode);
  const layoutSlot = el("div");
  if (pageEmpty.hidden) layoutSlot.append(layout);
  const root = el("div", { class: "shop-page" },
    pageHead({ title: routeH1("shopping"),
      primary: task === "buy" ? view.addHome : isAdminProfile() && mayDo("orders") && data.queue_revision
        ? el("button", { type: "button", class: "btn btn-primary shop-order-add shop-queue-write",
          text: "Record an order", onclick: () => shopOrderSheet(view) }) : null,
      more: [{ label: routeFor("wishlist").label, href: "#/wishlist" }, { label: "Refresh", onclick: () => route() }] }),
    shopTaskLinks(task, waiting.length),
    warningsBox(data.warnings, "Some shopping records need attention"),
    jumpSlot,
    pageEmpty,
    layoutSlot);
  view.root = root;
  $("#main").append(root);
  const redraw = view.redraw;
  view.redraw = () => {
    redraw();
    if (!pageEmpty.hidden) layout.remove();
    else if (!layout.parentNode) layoutSlot.append(layout);
    shopSyncQueueControls(view);
    if (task === "orders") registerShoppingKeyboardHelp(view);
  };
  if (task === "orders") registerShoppingKeyboardHelp(view);
  shopSyncQueueControls(view);
  shopWatchQueueDensity(view);
  return view;
}
