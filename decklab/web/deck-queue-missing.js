/* Review the selected buying quantities against existing home queue rows before writing. */
"use strict";

const QUEUE_MISSING_STATES = [["ready", "Ready to buy"], ["long_term", "Long-term"]];
const QUEUE_MISSING_JOINS = { ready: "Ready to buy", waiting_for_stock: "Waiting for stock",
  waiting_for_reprint: "Waiting for a reprint", deferred: "Deferred", long_term: "Long-term" };

function queueMissingJoins(state) {
  return QUEUE_MISSING_JOINS[state] || state;
}

/** quantities gives the desired total for each card selected on the buying list. */
function openQueueCombinedSheet(decks, onSaved, view, quantities) {
  const ctx = { decks: decks.map(deck => deck.id), state: "ready", answer: null, seq: 0, onSaved, view,
    quantities: quantities && new Map(Object.entries(quantities)) };
  const title = `Queue cards for ${decks.map(deck => deck.title).join(" + ")}`;
  ctx.sheet = shopTrackQueueSheet(openSheet(title, { wide: true }), ctx.view);
  ctx.current = () => !ctx.sheet.closed && ctx.sheet.dialog.isConnected && shopQueueActive(ctx.view);
  ctx.sheet.dialog.classList.add("queue-missing-sheet");
  ctx.message = el("div", { role: "status", "aria-live": "polite" });
  ctx.area = el("div", { class: "queue-missing-area" });
  add(ctx.sheet.body, [ctx.message, ctx.area]);
  loadQueueMissing(ctx);
  return ctx;
}

async function loadQueueMissing(ctx) {
  if (!ctx.current()) return;
  const seq = ++ctx.seq;
  clear(ctx.area);
  clear(ctx.message).append(loadingBox("Counting the missing cards…"));
  sheetActions(ctx.sheet, [{ text: "Close", value: "close", onclick: () => ctx.sheet.close() }]);
  try {
    const answer = await apiWrite("/api/shopping/queue/combined", { decks: ctx.decks });
    if (seq !== ctx.seq || !ctx.current()) return;
    ctx.answer = answer;
    add(clear(ctx.message), [warningsBox(answer.warnings, "Check these quantities before buying")]);
    drawQueueMissing(ctx);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (seq !== ctx.seq || !ctx.current()) return;
    clear(ctx.message).append(loadFailed("The missing cards", error, error.status === 403 || error.status === 404 ? null : () => loadQueueMissing(ctx)));
  }
}

function drawQueueMissing(ctx) {
  const a = ctx.answer;
  clear(ctx.area);
  if (!a.ready) {
    ctx.area.append(el("p", {class: "box box-warn", text: a.reason || "The missing cards could not be counted."}));
    return;
  }
  const selected = Object.create(null);
  const visible = [];
  for (const row of a.rows) {
    const requested = ctx.quantities ? ctx.quantities.get(row.name) : row.missing;
    if (!Number.isInteger(requested) || requested < 1) continue;
    const copies = Math.min(row.copies, Math.max(0, requested - row.queued));
    if (copies) selected[row.name] = copies;
    const meta = [copies ? plural(copies, "copy", "copies") + " to add" : "Nothing to add",
      row.queued ? `${num(row.queued)} already queued` : null,
      copies && row.joins ? `joins existing row (${queueMissingJoins(row.joins)})` : null].filter(Boolean).join(" · ");
    visible.push(el("li", {class: "queue-missing-row"},
      cardRow(row.card || null, {name: row.name, meta, viewerGroup: "shopping-queue-review", caption: row.name})));
  }
  ctx.selected = selected;
  const copies = Object.values(selected).reduce((sum, quantity) => sum + quantity, 0);
  if (visible.length) ctx.area.append(el("ul", {class: "card-list"}, visible));
  if (!copies) {
    ctx.area.append(emptyBox("These decks need no additional queue entries for your selection."));
    return;
  }
  if (Object.keys(selected).length > a.max_rows) {
    ctx.area.append(el("p", {class: "box box-warn",
      text: `A queue change handles up to ${a.max_rows} different cards. Choose fewer cards on the buying list.`}));
    return;
  }
  const states = el("div", {class: "segmented queue-missing-state", role: "group", "aria-label": "Queue them as"},
    QUEUE_MISSING_STATES.map(([key, words]) => el("button", {type: "button", "aria-pressed": String(ctx.state === key),
      text: words, onclick: () => { ctx.state = key; drawQueueMissing(ctx); }})));
  add(ctx.area, [el("div", {class: "toolbar"}, el("span", {text: "Queue them as"}), states),
    el("p", {class: "sub", text: "New rows request any nonfoil printing. Record an order after you buy the cards."})]);
  const words = QUEUE_MISSING_STATES.find(([key]) => key === ctx.state)[1];
  sheetActions(ctx.sheet, [
    {text: "Cancel", value: "cancel", onclick: () => ctx.sheet.close()},
    {text: `Queue ${plural(copies, "copy", "copies")} (${words})`, value: "save", kind: "primary",
      onclick: event => saveQueueMissing(ctx, event.currentTarget)}]);
}

async function saveQueueMissing(ctx, button) {
  if (!ctx.current() || !button.isConnected || button.disabled || !Object.keys(ctx.selected).length) return;
  const a = ctx.answer;
  const cards = a.rows.filter((r) => r.copies > 0).map((r) => ({ name: r.name, copies: r.copies, joins: r.joins || null }));
  const controls = ctx.area.querySelectorAll("button");
  for (const control of controls) control.disabled = true;
  busy(button, "Queueing…");
  try {
    const saved = await apiWrite("/api/shopping/queue", {action: "add_combined", expect: a.revision,
      decks: ctx.decks, state: ctx.state, cards, selected: ctx.selected});
    if (!ctx.current()) return;
    ctx.sheet.close("saved");
    toast(`Queued ${plural(saved.copies, "copy", "copies")} of ${plural(saved.cards, "card")} for ${saved.for}.`);
    if (ctx.onSaved) ctx.onSaved(saved);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (!ctx.current()) return;
    unbusy(button);
    clear(ctx.message).append(el("p", { class: "box box-warn", text: error.message }));
    if (error.status === 409) {
      sheetActions(ctx.sheet, [
        { text: "Close", value: "close", onclick: () => ctx.sheet.close() },
        { text: "Review again", value: "review", kind: "primary", onclick: () => loadQueueMissing(ctx) }]);
    } else for (const control of controls) control.disabled = false;
  }
}
