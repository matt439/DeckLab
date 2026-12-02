/* Dice and counters (E7-S24): the Tokens page's panel listing a space's owned dice and counters, kept apart
 * from its token cards, with an add/edit sheet for the space's token editors (GET /api/dice, POST
 * /api/dice/save), and the deck page's words for whether they cover a need (tokenCountersPart's cover).
 * Loaded after tokens.js and tokens-edit.js, whose page state (view, tokensActive) it reads. */
"use strict";

const DICE_SIZES = ["d4", "d6", "d8", "d10", "d12", "d20", "spindown"];
const DICE_SIZE_WORDS = { spindown: "Spindown (d20)" };
const DICE_COVER_CHIPS = { named: ["good", "Covered"], generic: ["info", "Any-kind stands in"],
  none: ["warn", "Not covered"] };

/** The dice API's address for a space: home's has no ?space=. */
function dicePath(space) {
  return !space || space === HOME_SPACE ? "/api/dice" : `/api/dice?space=${encodeURIComponent(space)}`;
}

/** "d20 (red)", "poison counter", "counter (any kind)": a row as the panel names it. */
function diceLabel(row) {
  const words = row.type === "die" ? (row.size === "spindown" ? "spindown d20" : row.size || "die")
    : row.kind ? `${row.kind} counter` : "counter (any kind)";
  return row.design ? `${words}, ${row.design}` : words;
}

/** The deck page's chip for a counter need's cover (dice_cover.py's state). */
function diceCoverChip(cover) {
  if (!cover || !DICE_COVER_CHIPS[cover.state]) return null;
  const [kind, words] = DICE_COVER_CHIPS[cover.state];
  return el("span", { class: `status status-${kind} dice-cover dice-cover-${cover.state}`, text: words });
}

/** The Tokens page's Dice and counters panel, loaded on its own so the token cards never wait for it. Returns the
 * panel's section; view: the Tokens page's (space, canEdit, profile, token). */
function diceTokensPanel(view) {
  const box = { view, data: null, busy: false, seq: 0 };
  box.list = el("div", { class: "dice-list" });
  box.message = el("div", { class: "dice-message", role: "status", "aria-live": "polite" });
  box.add = view.canEdit ? el("button", { type: "button", class: "btn dice-mutate", text: "Add a die or counter",
    disabled: true, onclick: () => openDiceSheet(box) }) : null;
  box.root = el("section", { class: "panel dice-panel", "aria-labelledby": "dice-title" },
    el("div", { class: "dice-head" }, el("h2", { id: "dice-title", text: "Dice and counters" }), box.add),
    el("p", { class: "sub", text: "Owned dice and counters, apart from the token cards. A die or a counter with no kind stands for any kind on the deck pages." }),
    box.message, box.list);
  box.list.append(loadingBox("Loading dice and counters…", { small: true }));
  loadDice(box);
  return box.root;
}

function diceActive(box) {
  return box.root.isConnected && tokensActive(box.view);
}

function validDiceList(box, data) {
  return data?.space === box.view.space && typeof data.ready === "boolean" &&
    (data.sha256 === null || typeof data.sha256 === "string") && Array.isArray(data.rows) && Array.isArray(data.problems)
    && data.rows.every(row => row && ["type", "size", "kind", "design", "notes"].every(field => typeof row[field] === "string"));
}

function diceEditable(box) {
  return box.view.canEdit && canEditSpace(box.view.space) && box.data?.ready &&
    !box.data.inventory_stale && !box.data.problems.length;
}

async function diceRead(box) {
  const data = await api(dicePath(box.view.space), { wakeHop: false, cache: "no-store" });
  if (!validDiceList(box, data)) throw new Error("Deck Lab couldn't verify the dice and counters for this collection.");
  return data;
}

async function loadDice(box) {
  const seq = ++box.seq;
  const focused = document.activeElement;
  const wasFocused = box.list.contains(focused);
  try {
    const data = await diceRead(box);
    if (seq !== box.seq || !diceActive(box)) return;
    drawDice(box, data);
    if (wasFocused && (document.activeElement === document.body || document.activeElement === focused)) diceFocus(box);
  } catch (error) {
    if (seq !== box.seq || !diceActive(box)) return;
    box.data = null;
    clear(box.list).append(loadFailed("The dice and counters", error, () => loadDice(box)));
    if (box.add) box.add.disabled = true;
    if (wasFocused) box.list.querySelector("button")?.focus();
  }
}

function drawDice(box, data) {
  box.data = data;
  const rows = data.rows;
  if (box.add) box.add.disabled = !diceEditable(box) || box.busy;
  clear(box.list);
  if (!data.ready) {
    box.list.append(el("p", { class: "box box-info dice-not-ready",
      text: "Dice and counters can't be recorded yet: Deck Lab's database needs an update first (migration 0020, on the PC). The token cards work as before." }));
    return;
  }
  add(box.list, [data.inventory_stale ? el("p", { class: "box box-info", text: "Last recorded dice and counters. Reload before making changes." }) : null,
    warningsBox(data.problems, "Some dice or counters can't be read")]);
  if (!rows.length) {
    if (!data.problems.length && !data.inventory_stale) box.list.append(emptyBox("No dice or counters recorded yet."));
    return;
  }
  const items = Number.isSafeInteger(data.items) ? plural(data.items, "item") : "item count unavailable";
  box.list.append(el("p", { class: "result-count", text: `${plural(rows.length, "kind")}, ${items}` }),
    el("ul", { class: "dice-rows" }, rows.map((row) => el("li", { class: "dice-row", "data-key": row.key },
      el("span", { class: "dice-row-name" }, el("b", { text: diceLabel(row) }),
        Number.isSafeInteger(row.quantity) ? ` ×${num(row.quantity)}` : " · Quantity unavailable",
        row.notes ? el("small", { class: "sub", text: ` · ${row.notes}` }) : null),
      diceEditable(box) ? el("button", { type: "button", class: "btn btn-quiet dice-mutate", text: "Edit",
        "aria-label": `Edit ${diceLabel(row)}`, onclick: () => openDiceSheet(box, row) }) : null))));
}

function setDiceBusy(box, busyNow) {
  box.busy = busyNow;
  for (const control of box.root.querySelectorAll(".dice-mutate")) control.disabled = busyNow || !diceEditable(box);
}

function diceFocus(box, index = null) {
  const actions = box.list.querySelectorAll(".dice-mutate");
  const button = index === null ? box.add || actions[0] : actions[index] || actions[actions.length - 1] || box.add;
  const heading = box.root.querySelector("#dice-title");
  if (button && !button.disabled) button.focus();
  else if (heading) { heading.setAttribute("tabindex", "-1"); heading.focus(); }
}

/** The six values the server names a row by. */
function diceBase(row) {
  return { type: row.type, size: row.size, kind: row.kind, design: row.design, quantity: String(row.quantity), notes: row.notes };
}

/** Add a die or counter, or edit one ({row}: a GET row), in a sheet. */
function openDiceSheet(box, row = null) {
  if (!diceActive(box) || box.busy || !diceEditable(box)) return null;
  const editing = Boolean(row);
  const expect = box.data.sha256;
  const sheet = colOpenSheet(editing ? diceLabel(row) : "Add a die or counter");
  sheet.beforeDismiss = () => !box.busy;
  const id = (key) => `dice-${key}-${sheet.heading.id}`;
  const message = el("div", { class: "dice-sheet-message", role: "status", "aria-live": "polite" });
  const type = el("select", { id: id("type") }, [["die", "Die"], ["counter", "Counter"]].map(([value, text]) =>
    el("option", { value, text, selected: (row ? row.type : "die") === value || null })));
  const size = el("select", { id: id("size") }, DICE_SIZES.map((value) =>
    el("option", { value, text: DICE_SIZE_WORDS[value] || value, selected: (row ? row.size : "d6") === value || null })));
  const kind = el("input", { id: id("kind"), type: "text", maxlength: 30, autocomplete: "off", value: row ? row.kind : "",
    placeholder: "+1/+1, poison, loyalty… (blank: any kind)" });
  const design = el("input", { id: id("design"), type: "text", maxlength: 60, autocomplete: "off", value: row ? row.design : "",
    placeholder: "e.g. red, glass beads" });
  const quantity = el("input", { id: id("quantity"), type: "number", min: 0, max: 9999, step: 1, inputmode: "numeric",
    value: row ? String(row.quantity) : "1" });
  const notes = el("input", { id: id("notes"), type: "text", maxlength: 200, autocomplete: "off", value: row ? row.notes : "" });
  const field = (input, words) => el("label", { class: "field", for: input.id }, el("span", { text: words }), input);
  const sizeField = field(size, "Size");
  const kindField = field(kind, "Counter kind");
  const show = () => { sizeField.hidden = type.value !== "die"; kindField.hidden = type.value !== "counter"; };
  type.addEventListener("change", show);
  show();
  const form = el("form", { class: "dice-form", novalidate: true, onsubmit: (event) => { event.preventDefault(); save(); } },
    message, field(type, "Type"), sizeField, kindField, field(design, "Colour or design"), field(quantity, "Quantity"),
    field(notes, "Notes"));
  sheet.body.append(form);
  const values = () => ({ type: type.value, size: type.value === "die" ? size.value : "",
    kind: type.value === "counter" ? kind.value.trim() : "", design: design.value.trim(),
    quantity: quantity.value.trim(), notes: notes.value.trim() });
  async function save() {
    if (box.busy || sheet.closed || !diceActive(box)) return;
    const body = { action: editing ? "edit" : "add", sha256: expect, row: values() };
    if (editing) body.base = diceBase(row);
    await diceWrite(box, body, sheet, message, editing ? "Saved." : "Added.");
  }
  sheetActions(sheet, [
    editing ? null : { text: "Cancel", value: "cancel", onclick: () => sheet.close() },
    { text: "Save", kind: "primary", value: "save", onclick: save },
    editing ? { text: "Remove…", kind: "danger btn-quiet", value: "remove", onclick: () => {
      if (box.busy || sheet.closed) return;
      sheet.close();
      removeDice(box, row, expect);
    } } : null]);
  type.focus();
  return sheet;
}

function removeDice(box, row, expect) {
  if (!diceActive(box) || box.busy || !diceEditable(box)) return;
  const sheet = colOpenSheet(`Remove ${diceLabel(row)} ×${row.quantity}?`);
  sheet.beforeDismiss = () => !box.busy;
  const message = el("div", { role: "status", "aria-live": "polite" });
  const input = el("input", { id: `dice-reason-${sheet.heading.id}`, type: "text", maxlength: 200, autocomplete: "off",
    placeholder: "e.g. lost, traded" });
  sheet.body.append(message, el("p", { text: "For a partial loss, use Edit to lower the quantity (0 keeps the row)." }),
    el("label", { class: "field", for: input.id }, el("span", { text: "Reason (optional)" }), input));
  sheetActions(sheet, [
    { text: "Keep it", value: "keep", onclick: () => sheet.dismiss() },
    { text: "Remove", kind: "danger", value: "remove", onclick: () => {
      const body = { action: "remove", sha256: expect, base: diceBase(row) };
      if (input.value.trim()) body.reason = input.value.trim();
      diceWrite(box, body, sheet, message, `${diceLabel(row)} removed.`, row.index);
    } }]);
  input.focus();
}

function diceBusySheet(box, sheet, message, text) {
  const focus = document.activeElement;
  const controls = ["button", "select", "input"].flatMap(tag => [...sheet.dialog.querySelectorAll(tag)])
    .map(node => ({ node, disabled: node.disabled }));
  setDiceBusy(box, true);
  for (const { node } of controls) node.disabled = true;
  clear(message).append(loadingBox(text, { small: true }));
  return () => {
    setDiceBusy(box, false);
    for (const { node, disabled } of controls) node.disabled = disabled;
    if (focus?.isConnected && document.activeElement === document.body) focus.focus();
  };
}

/** POST one reviewed write. An uncertain or stale write checks the current list before allowing another save. */
async function diceWrite(box, body, sheet, message, done, index = null) {
  if (!diceActive(box) || box.busy || !diceEditable(box) || sheet.closed || sheet.diceChecking) return;
  const release = diceBusySheet(box, sheet, message, "Saving…");
  let answer;
  try {
    const space = box.view.space;
    answer = await apiWrite("/api/dice/save", space !== HOME_SPACE ? { ...body, space } : body);
    if (answer?.saved !== true || !validDiceList(box, answer.data) || answer.data.inventory_stale) {
      throw new ApiError(0, "Deck Lab didn't receive the saved dice and counters.");
    }
  } catch (error) {
    if (sheet.closed || !diceActive(box)) return;
    const uncertain = error.status === 0 || error.status >= 500 || (error.status >= 200 && error.status < 300);
    const changed = error.status === 409 && validDiceList(box, error.data?.latest) && error.data.latest.sha256 !== body.sha256;
    clear(message).append(el("p", { class: "box box-crit", role: "alert",
      text: uncertain ? "The save could not be confirmed. Check the current dice and counters before trying again." : error.message }));
    if (uncertain || changed) {
      const original = [...sheet.foot.children];
      sheet.diceChecking = true;
      sheetActions(sheet, [{ text: "Close", onclick: () => sheet.dismiss() },
        { text: "Check current dice and counters", kind: "primary", onclick: () =>
          checkDiceWrite(box, body.sha256, sheet, message, original) }]);
      sheet.foot.querySelector(".btn-primary")?.focus();
    }
    return;
  } finally {
    release();
  }
  if (!sheet.closed && diceActive(box)) {
    sheet.close();
    drawDice(box, answer.data);
    clear(box.message).append(el("p", { text: done }));
    diceFocus(box, answer.index ?? index);
    toast(done);
  }
}

async function checkDiceWrite(box, expected, sheet, message, original) {
  if (!diceActive(box) || box.busy || !box.view.canEdit || !canEditSpace(box.view.space) || sheet.closed) return;
  const release = diceBusySheet(box, sheet, message, "Checking the current list…");
  let data;
  try {
    data = await diceRead(box);
    if (data.inventory_stale || !data.ready || data.problems.length) {
      throw new Error("Current dice and counters are unavailable. Try again when the inventory is ready.");
    }
  } catch (error) {
    if (diceActive(box) && !sheet.closed) clear(message).append(el("p", { class: "box box-crit", role: "alert", text: error.message }));
    return;
  } finally {
    release();
  }
  if (!diceActive(box) || sheet.closed) return;
  drawDice(box, data);
  if (data.sha256 !== expected) {
    sheet.close();
    clear(box.message).append(el("p", { text: "Check the current list before making another change." }));
    diceFocus(box);
    return;
  }
  sheet.diceChecking = false;
  clear(sheet.foot).append(...original);
  clear(message).append(el("p", { text: "The list is unchanged. Review your entry before saving." }));
  (sheet.foot.querySelector(".btn-primary") || sheet.foot.querySelector(".btn-danger"))?.focus();
}
