/* Tokens add/edit and conflict sheets. Loaded after tokens.js, which owns the shared
 * fields, details parser, physical-row helpers and page state. Classic globals remain
 * available to the Tokens page and its other callers. */
"use strict";

// ----------------------------------------------------- the add and edit sheet

/** Add a token card, or edit one ({row}: a GET row). sha256: the list's, as the caller loaded it (left
 * out: it's fetched first, with the face names). faceNames: Scryfall's token face names, for suggestions;
 * keywords: those a details part may list (the GET's), for the "Read as" lines (TOK_KEYWORDS without them).
 * onSaved(answer, words) gets the save's answer; onLatest(latest) the list as it is now, when a
 * conflict's changes are discarded. Returns the sheet. */
function openTokenSheet({ row = null, rows = null, sha256, faceNames, keywords, onSaved, onLatest, onRemove = null, onZoom = null,
  space = HOME_SPACE, audit = null, usesComplete = true } = {}) {
  const editing = Boolean(row);
  const sheet = colOpenSheet(editing ? tokLabel(row) : "Add a token card", { wide: true });
  const ctx = { sheet, row, editing, sha256, onSaved, onLatest, busy: false, inputs: {}, space, audit,
    profile: state.profile, token: routeToken, usesComplete,
    names: faceNames || [], keywords: keywords && keywords.length ? keywords : TOK_KEYWORDS, base: row ? tokBase(row) : null, rows };
  sheet.beforeDismiss = () => !ctx.busy;
  sheet.heading.setAttribute("tabindex", "-1");
  ctx.form = el("form", { class: "tok-form", novalidate: true,
    onsubmit: (event) => { event.preventDefault(); saveTokenFromSheet(ctx); } });
  ctx.message = el("div", { class: "tok-sheet-message", role: "status", "aria-live": "polite" });
  const fields = tokFields(ctx, row);
  let review = null;
  if (audit) {
    ctx.inputs.quantity.value = "";
    const field = ctx.inputs.quantity.closest("label");
    field.querySelector("span").textContent = "Total owned token cards";
    review = el("div", {},
      el("p", { class: "box box-info",
        text: "Check both faces of the physical token card and enter your verified total across all locations. If you have zero copies, use Remove." }),
      field);
  }
  add(ctx.form, [ctx.message, editing ? tokSheetSummary(ctx, row, onZoom) : null, review || fields]);
  sheet.body.append(ctx.form);
  // Editing: Save, and Remove at the bottom (the sheet's × closes it); adding: Cancel and Save.
  sheetActions(sheet, [
    editing ? null : { text: "Cancel", value: "cancel", onclick: () => sheet.dismiss() },
    { text: "Save", kind: "primary", value: "save", onclick: () => saveTokenFromSheet(ctx) },
    editing && onRemove ? { text: "Remove…", kind: "danger btn-quiet", value: "remove", onclick: () => {
      if (ctx.busy || !tokSheetHere(ctx)) return;
      sheet.close(); onRemove();
    } } : null]);
  if (audit) ctx.inputs.quantity.focus();
  else if (!editing) ctx.inputs.front.focus();
  return sheet;
}

/** The top of an edit sheet: the card's pictures (with Zoom), and which decks it's used for. */
function tokSheetSummary(ctx, row, onZoom) {
  const { token, example } = tokTileParts(row);
  const pics = [token.img, token.back_img].filter((u) => typeof u === "string" && u.startsWith("/img/"));
  const uses = row.uses || [];
  const leave = (event) => {
    if (ctx.busy || !tokSheetHere(ctx)) event.preventDefault();
    else ctx.sheet.close();
  };
  return el("div", { class: "tok-sheet-top" },
    pics.length ? el("div", { class: "tok-sheet-pics" },
      el("button", { type: "button", class: "tok-sheet-zoom", "aria-label": `Zoom: ${tokLabel(row)}`,
        disabled: onZoom ? null : true, onclick: () => {
          if (ctx.busy || !tokSheetHere(ctx)) return;
          ctx.sheet.close(); onZoom?.();
        } },
      pics.map((src) => el("img", { src, alt: "", width: 100, height: 140, loading: "lazy",
        onerror: (event) => { event.currentTarget.hidden = true; } }))),
      example ? el("p", { class: "result-count", text: "Example art: the printing isn't recorded." }) : null) : null,
    el("div", { class: "tok-sheet-uses" },
      (row.shared || []).length ? el("p", { class: "box box-warn tok-shared", text: tokSharedWords(row) }) : null,
      (row.packed || []).length ? el("p", { class: "tok-packed", text: `Packed in ${row.packed.map((h) =>
        `${h.title}${h.quantity > 1 ? ` ×${h.quantity}` : ""}`).join(", ")}` }) : null,
      el("h3", { text: uses.length ? "Used for" : ctx.usesComplete ? "Not used by a deck" : "Deck use couldn't be checked" }),
      uses.length && !ctx.usesComplete ? el("p", { class: "note", text: "The deck-use list may be incomplete." }) : null,
      uses.length ? el("ul", {}, uses.map((use) => {
        const face = use.side === "back" ? row.back : row.front;
        const holder = use.deck || use.link ? el("a", { href: tokHolderHref(use.deck, use.link), text: use.title, onclick: leave }) : use.title;
        return el("li", {}, `${use.token} in `, holder,
          face && row.back ? ` (${face} side)` : null,
          use.state && use.state !== "ready" ? [" ", tokenStateChip(use.state)] : null);
      })) : null));
}

/** "Only 2 cards, used by 3 built decks: A, B and C. They can't all have one packed." or, when a deck packs
 * more than one, "Only 2 cards, but built decks pack 3: A ×2 and B." (the API's "shared"). */
function tokSharedWords(row) {
  const and = (words) => words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}` : words[0];
  const counts = row.shared.map((h) => h.quantity || 1);
  if (counts.every((n) => n === 1)) {
    return `Only ${plural(row.quantity, "card")}, used by ${plural(row.shared.length, "built deck")}: `
      + `${and(row.shared.map((h) => h.title))}. They can't all have one packed.`;
  }
  return `Only ${plural(row.quantity, "card")}, but built decks pack ${num(counts.reduce((a, b) => a + b, 0))}: `
    + `${and(row.shared.map((h) => `${h.title}${(h.quantity || 1) > 1 ? ` ×${h.quantity}` : ""}`))}.`;
}

const TOK_COLOUR_CHIPS = [["W", "white", "White"], ["U", "blue", "Blue"], ["B", "black", "Black"],
  ["R", "red", "Red"], ["G", "green", "Green"], ["C", "colourless", "Colourless"]];

/** Structured face details (P/T, WUBRG/C colour chips, abilities, optional extra note) synced to one
 * backing details string so existing saved rows round-trip cleanly without hand-typing semicolons. */
function tokDetailsEditor(ctx, key, label, initialValue, id) {
  const hidden = el("input", { id: id(key), type: "hidden", value: initialValue });
  const pt = el("input", { id: id(`${key}-pt`), type: "text", class: "tok-pt-input", maxlength: 16,
    autocomplete: "off", placeholder: "e.g. 1/1" });
  const abilities = el("input", { id: id(`${key}-abilities`), type: "text", maxlength: 180,
    autocomplete: "off", placeholder: "e.g. flying, lifelink" });
  const extra = el("input", { id: id(`${key}-extra`), type: "text", maxlength: 200,
    autocomplete: "off", placeholder: "Optional note (e.g. colour unconfirmed)" });
  const colours = new Set();
  let colourless = false;
  const chipGroup = el("div", { class: "tok-color-chips", role: "group", "aria-label": `${label} colour` });
  const syncChips = () => {
    for (const button of chipGroup.children) {
      const name = button.dataset.colour;
      button.setAttribute("aria-pressed", String(name === "colourless" ? colourless : !colourless && colours.has(name)));
    }
  };
  const writeValue = () => {
    const selected = colourless ? [] : colours.size ? TOK_COLOURS.filter((c) => colours.has(c)) : null;
    hidden.value = tokFormatDetails({ pt: pt.value, colours: selected, abilities: abilities.value, extra: extra.value });
  };
  const syncFrom = (raw) => {
    const text = String(raw || "");
    hidden.value = text;
    const facts = tokReadDetails(text, ctx.keywords);
    pt.value = facts.pt || "";
    colours.clear();
    colourless = Array.isArray(facts.colours) && facts.colours.length === 0;
    if (Array.isArray(facts.colours)) facts.colours.forEach((c) => colours.add(c));
    abilities.value = [...facts.has, ...facts.lacks.map((k) => `no ${k}`)].join(", ");
    const unknowns = facts.unknown.map((a) => ({ pt: "P/T unknown", colors: "colour unknown", keywords: "abilities unknown" })[a]);
    extra.value = [...unknowns, ...facts.extra].filter(Boolean).join("; ");
    syncChips();
  };
  for (const [code, name, words] of TOK_COLOUR_CHIPS) {
    chipGroup.append(el("button", { type: "button", class: "tok-color-chip tok-sheet-mutate", "data-colour": name,
      "aria-pressed": "false", "aria-label": words, title: words, onclick: () => {
        if (name === "colourless") { colourless = !colourless; if (colourless) colours.clear(); }
        else { colourless = false; if (colours.has(name)) colours.delete(name); else colours.add(name); }
        syncChips();
        writeValue();
      } }, el("span", { class: `id-pip id-pip-${code.toLowerCase()}`, "aria-hidden": "true", text: code })));
  }
  for (const input of [pt, abilities, extra]) input.addEventListener("input", writeValue);
  syncFrom(initialValue);
  const setDisabled = (disabled) => {
    hidden.disabled = disabled;
    pt.disabled = abilities.disabled = extra.disabled = disabled;
    for (const button of chipGroup.children) button.disabled = disabled;
  };
  const fieldset = el("fieldset", { class: "tok-details-group" },
    el("legend", { text: label }), hidden,
    el("div", { class: "tok-details-row" },
      el("label", { class: "field tok-field-pt", for: pt.id }, el("span", { text: "P/T" }), pt),
      el("div", { class: "field tok-field-colour" }, el("span", { text: "Colour" }), chipGroup)),
    el("label", { class: "field", for: abilities.id }, el("span", { text: "Abilities" }), abilities),
    el("label", { class: "field", for: extra.id }, el("span", { text: "Other details" }), extra));
  return { fieldset, hidden, syncFrom, setDisabled };
}

function tokFields(ctx, row) {
  const id = (key) => `tok-${key}-${ctx.sheet.heading.id}`;
  const listId = id("names");
  ctx.datalist = el("datalist", { id: listId }, ctx.names.map((name) => el("option", { value: name })));
  const value = (key) => row && row[key] != null ? String(row[key]) : "";
  const text = (key, extra = {}) => el("input", { id: id(key), type: "text", maxlength: TOK_LIMITS[key],
    value: value(key), autocomplete: "off", ...extra });
  const nameInput = (key) => text(key, { list: listId, autocapitalize: "words", spellcheck: "false" });
  const frontDetails = tokDetailsEditor(ctx, "front_details", "Front details", value("front_details"), id);
  const backDetails = tokDetailsEditor(ctx, "back_details", "Back details", value("back_details"), id);
  ctx.detailEditors = { front_details: frontDetails, back_details: backDetails };
  const finish = el("select", { id: id("finish") }, [["", "Not recorded"], ["nonfoil", "Non-foil"], ["foil", "Foil"],
    ["etched", "Etched"]].map(([v, t]) => el("option", { value: v, text: t })));
  finish.value = value("finish");
  const quantity = el("input", { id: id("quantity"), type: "number", inputmode: "numeric", min: 1, max: 9999, step: 1,
    value: row ? String(row.quantity) : "1" });
  ctx.inputs = { front: nameInput("front"), back: nameInput("back"), front_details: frontDetails.hidden,
    back_details: backDetails.hidden, quantity,
    set: text("set", { autocapitalize: "none", spellcheck: "false", placeholder: "e.g. tltr" }),
    front_collector_number: text("front_collector_number", { autocapitalize: "none", spellcheck: "false" }),
    back_collector_number: text("back_collector_number", { autocapitalize: "none", spellcheck: "false" }),
    finish, notes: el("textarea", { id: id("notes"), rows: 3, maxlength: TOK_LIMITS.notes, autocomplete: "off" }) };
  ctx.inputs.notes.value = value("notes");
  ctx.suggest = {};
  for (const key of ["front", "back"]) {
    ctx.suggest[key] = el("div", { class: "tok-suggest", "aria-live": "polite" });
    ctx.inputs[key].addEventListener("blur", () => tokOfferName(ctx, key));
  }
  const single = el("input", { id: id("single"), type: "checkbox", class: "tok-single-box",
    onchange: () => tokSingleChanged(ctx) });
  single.checked = Boolean(row && (row.single_sided || (!row.back && new RegExp(TOK_SINGLE, "i").test(row.notes || ""))));
  ctx.inputs.single = single;
  const field = (key, label, input, ...after) => el("label", { class: `field tok-field-${key}`, for: input.id },
    el("span", { text: label }), input, ...after);
  const printing = el("details", { class: "tok-printing-fields", open: Boolean(row && (row.set || row.finish ||
    row.front_collector_number || row.back_collector_number)) },
    el("summary", { text: "Printing (optional)" }),
    el("div", { class: "tok-fields" },
      field("set", "Set code", ctx.inputs.set),
      field("finish", "Finish", finish),
      field("front_collector_number", "Front collector number", ctx.inputs.front_collector_number),
      field("back_collector_number", "Back collector number", ctx.inputs.back_collector_number)));
  const grid = el("div", { class: "tok-fields" },
    el("div", { class: "field tok-field-front" }, el("label", { for: ctx.inputs.front.id, text: "Front: token name" }),
      ctx.inputs.front, ctx.suggest.front),
    el("div", { class: "field tok-field-back" }, el("label", { for: ctx.inputs.back.id, text: "Back: token name" }),
      ctx.inputs.back, ctx.suggest.back),
    el("div", { class: "tok-sides" },
      el("button", { type: "button", class: "btn tok-sheet-mutate", text: "Swap front and back",
        onclick: () => tokSwap(ctx) }),
      el("label", { class: "tok-check", for: single.id }, single, el("span", { text: "Single-sided (checked)" }))),
    frontDetails.fieldset,
    backDetails.fieldset,
    el("p", { id: id("details-help"), class: "field-hint tok-help",
      text: "The names are just the token's name (Angel, not White Angel 4/4 flying). Leave details blank if you haven't checked." }),
    field("quantity", "Quantity", quantity),
    field("notes", "Notes", ctx.inputs.notes));
  tokSingleChanged(ctx, true);
  return el("div", { class: "tok-sheet-fields" }, ctx.datalist, grid, printing);
}

/** "Did you mean Spirit?" under a name typed in a slightly different way, with a one-tap fix. */
function tokOfferName(ctx, key) {
  const box = ctx.suggest[key];
  clear(box);
  const input = ctx.inputs[key];
  const split = tokSplitDescription(input.value, ctx.names);
  if (split) {
    const detailsKey = `${key}_details`;
    box.append(el("button", { type: "button", class: "btn btn-quiet tok-sheet-mutate",
      text: `Use ${split.name}, with "${split.details}" in ${key === "back" ? "Back" : "Front"} details`,
      onclick: () => { input.value = split.name; ctx.detailEditors[detailsKey].syncFrom(split.details);
        clear(box); input.focus(); } }));
    return;
  }
  const better = tokSuggest(input.value, ctx.names);
  if (!better) return;
  box.append(el("button", { type: "button", class: "btn btn-quiet tok-sheet-mutate", text: `Did you mean ${better}?`,
    onclick: () => { input.value = better; clear(box); input.focus(); } }));
}

function tokSwap(ctx) {
  const i = ctx.inputs;
  if (i.single.checked || !i.back.value.trim()) {
    tokProblem(ctx, i.single.checked ? "single" : "back", i.single.checked
      ? "A verified single-sided token has no back face to swap."
      : "Record the back face before swapping.");
    return;
  }
  for (const [a, b] of [["front", "back"], ["front_details", "back_details"],
    ["front_collector_number", "back_collector_number"]]) {
    [i[a].value, i[b].value] = [i[b].value, i[a].value];
  }
  ctx.detailEditors.front_details.syncFrom(i.front_details.value);
  ctx.detailEditors.back_details.syncFrom(i.back_details.value);
  for (const key of ["front", "back"]) clear(ctx.suggest[key]);
}

/** Notes without "single-sided verified" (and the "; " that joined it): "printing unconfirmed". */
function tokDropSingle(notes) {
  return String(notes || "").replace(new RegExp(TOK_SINGLE, "gi"), "")
    .replace(/\s*;\s*(?:;\s*)+/g, "; ").replace(/^\s*;\s*|\s*;\s*$/g, "").replace(/\s{2,}/g, " ").trim();
}

/** The single-sided box: ticked, the back is cleared and the notes say "single-sided verified"; unticked,
 * the back can be typed again and those words come off the notes, whoever wrote them (a back with them
 * fails tokens --check). first: drawing the sheet, when the notes are left as they are. */
function tokSingleChanged(ctx, first = false) {
  const i = ctx.inputs;
  const single = Boolean(i.single.checked);
  const back = [i.back, i.back_details, i.back_collector_number];
  if (single) {
    if (!first) ctx.priorBack = back.map(input => input.value);
    for (const input of back) input.value = "";
    clear(ctx.suggest.back);
    if (!new RegExp(TOK_SINGLE, "i").test(i.notes.value)) {
      i.notes.value = [i.notes.value.trim(), TOK_SINGLE].filter(Boolean).join("; ");
    }
  } else if (!first) {
    if (new RegExp(TOK_SINGLE, "i").test(i.notes.value)) i.notes.value = tokDropSingle(i.notes.value);
    if (ctx.priorBack) back.forEach((input, index) => { input.value = ctx.priorBack[index]; });
    ctx.priorBack = null;
  }
  for (const input of back) input.disabled = single;
  ctx.detailEditors?.back_details.setDisabled(single);
  if (!first) ctx.detailEditors?.back_details.syncFrom(i.back_details.value);
}

function tokSheetBusy(ctx, busy) {
  ctx.busy = busy;
  ctx.form.setAttribute("aria-busy", String(busy));
  ctx.sheet.dialog.setAttribute("aria-busy", String(busy));
  if (busy) {
    ctx.disabled = ["input", "select", "textarea", "button"].flatMap(tag =>
      [...ctx.sheet.dialog.querySelectorAll(tag)].map(control => [control, control.disabled]));
    for (const [control] of ctx.disabled) control.disabled = true;
  } else {
    for (const [control, wasDisabled] of ctx.disabled) control.disabled = wasDisabled;
    ctx.disabled = null;
  }
}

function tokSheetHere(ctx) {
  return !ctx.sheet.closed && ctx.sheet.dialog.getAttribute("open") !== null && ctx.token === routeToken &&
    ctx.profile && ctx.profile === state.profile && canEditSpace(ctx.space) && (!ctx.audit || ctx.audit.here());
}

function tokProblem(ctx, key, words) {
  clear(ctx.message).append(el("div", { class: "box box-warn", role: "alert" }, el("p", { text: words })));
  const input = ctx.inputs[key];
  if (input) {
    input.closest("details")?.setAttribute("open", "");
    input.focus();
  }
  return null;
}

/** The form as a save's row, or null (with the problem said) when it can't be saved. */
function tokFormRow(ctx) {
  const value = (key) => String(ctx.inputs[key].value || "").replace(/\s+/g, " ").trim();
  const row = Object.fromEntries(TOK_FIELDS.map((key) => [key, key === "quantity" ? "" : value(key)]));
  row.set = row.set.toLowerCase();
  for (const key of ["front_collector_number", "back_collector_number"]) row[key] = row[key].replace(/\s+/g, "");
  const quantityText = value("quantity");
  const quantity = Number(quantityText);
  if (!row.front) return tokProblem(ctx, "front", "Give the front face's name, like “Zombie” or “The Monarch”.");
  if (quantityText === "" || !Number.isInteger(quantity) || quantity < 1 || quantity > 9999) {
    return tokProblem(ctx, "quantity", "The quantity is the number of physical cards: a whole number from 1 to 9999.");
  }
  if (ctx.audit) return { ...ctx.base, quantity };
  if (row.set && !/^[a-z0-9]{2,8}$/.test(row.set)) {
    return tokProblem(ctx, "set", "The set code is 2 to 8 letters or digits, like “tltr” (or leave it blank).");
  }
  row.quantity = quantity;
  return row;
}

async function saveTokenFromSheet(ctx) {
  if (ctx.busy || !tokSheetHere(ctx) || !ctx.sheet.body.contains(ctx.form)) return;
  const row = tokFormRow(ctx);
  if (!row) return;
  const body = { action: ctx.editing ? "edit" : "add", row };
  if (ctx.editing) body.base = ctx.base;
  if (ctx.sha256 === undefined) {
    tokSheetBusy(ctx, true);
    try {
      const data = await tokReadForSave(ctx);
      if (!tokSheetHere(ctx)) return;
      ctx.sha256 = data.sha256;
      if (!ctx.names.length && data.face_names) ctx.names = data.face_names;
    } catch (error) {
      if (tokSheetHere(ctx)) tokProblem(ctx, null, error.message);
      return;
    } finally {
      tokSheetBusy(ctx, false);
    }
  }
  await tokSend(ctx, { ...body, sha256: ctx.sha256 });
}

async function tokReadForSave(ctx) {
  const data = await api(tokPath(ctx.space), { wakeHop: false, cache: "no-store" });
  if (!tokViewMatches(data, ctx.space) || data.inventory_stale ||
      !(data.sha256 === null || typeof data.sha256 === "string" && /^[a-f0-9]{64}$/.test(data.sha256))) {
    throw new Error("The current tokens list couldn't be checked. Try again when it is available.");
  }
  return data;
}

/** Send a save; on success close the sheet and hand on the answer. A card that's already listed asks
 * what to do; a list changed meanwhile offers to re-apply. */
async function tokSend(ctx, body) {
  if (ctx.busy || !tokSheetHere(ctx)) return;
  tokSheetBusy(ctx, true);
  clear(ctx.message).append(loadingBox("Saving…"));
  let answer;
  try {
    answer = await apiWrite("/api/tokens/save", tokBody(ctx, body));
    if (answer?.saved !== true || answer.data != null && !tokViewMatches(answer.data, ctx.space)) {
      throw new ApiError(0, "Deck Lab didn't receive the saved token details.");
    }
  } catch (error) {
    if (!tokSheetHere(ctx)) return;
    const status = error.status;
    if (!Number.isInteger(status) || status === 0 || status >= 500 || status >= 200 && status < 300 ||
        status === 409 && error.data?.latest && !tokViewMatches(error.data.latest, ctx.space)) {
      showTokenUnconfirmed(ctx, body);
      return;
    }
    if (ctx.audit && error.status === 409 && (error.data?.latest || error.data?.same_row)) {
      ctx.sheet.heading.textContent = "The tokens list needs another review";
      clear(ctx.sheet.body).append(el("p", { text: "Open the current token record and verify its total before saving." }));
      sheetActions(ctx.sheet, [{ text: "Review current tokens", kind: "primary", onclick: () => {
        if (!tokSheetHere(ctx) || ctx.busy) return;
        ctx.sheet.close();
        if (error.data.latest) ctx.onLatest?.(error.data.latest);
        else ctx.audit.refresh();
      } }]);
      ctx.sheet.heading.focus();
      return;
    }
    if (error.status === 409 && error.data && error.data.same_row) { showTokenSameRow(ctx, error, body); return; }
    if (error.status === 409 && error.data && error.data.latest) { showTokenConflict(ctx, error, body); return; }
    clear(ctx.message).append(el("div", { class: "box box-crit", role: "alert" }, el("p", { text: error.message })));
    return;
  } finally {
    tokSheetBusy(ctx, false);
  }
  invalidateLibrary();
  if (!tokSheetHere(ctx)) return;
  const label = tokLabel(body.row || body.base);
  const words = `${label} ${body.action === "add" ? "added" : "saved"}.`;
  ctx.sheet.close();
  if (!ctx.onSaved) toast(words);
  else ctx.onSaved(answer, words);
}

function showTokenUnconfirmed(ctx, body) {
  const { sheet } = ctx;
  clear(sheet.body).append(ctx.message);
  const close = { text: "Close", onclick: () => sheet.dismiss() };
  const check = { text: "Check the tokens list", kind: "primary", onclick: async () => {
    if (!tokSheetHere(ctx) || ctx.busy) return;
    tokSheetBusy(ctx, true);
    clear(ctx.message).append(loadingBox("Checking the tokens list…"));
    try {
      const latest = await tokReadForSave(ctx);
      if (!tokSheetHere(ctx)) return;
      if (latest.sha256 === body.sha256) {
        clear(ctx.message).append(el("p", { class: "box box-info",
          text: "The tokens list is unchanged. Review the submitted values before retrying this save." }),
          el("p", { text: `${tokLabel(body.row)} ×${body.row.quantity}` }));
        sheetActions(sheet, [close, { text: "Retry this save", kind: "primary", onclick: () => tokSend(ctx, body) }]);
      } else {
        clear(ctx.message).append(el("p", { class: "box box-info",
          text: "The tokens list has changed. Open the current list and check the physical copies before adding or editing again." }));
        sheetActions(sheet, [close, { text: "Open current tokens", kind: "primary", onclick: () => {
          if (!tokSheetHere(ctx) || ctx.busy) return;
          sheet.close();
          invalidateLibrary();
          if (ctx.onLatest) ctx.onLatest(latest);
          else ctx.audit?.refresh();
        } }]);
      }
    } catch (error) {
      if (tokSheetHere(ctx)) {
        clear(ctx.message).append(el("p", { class: "box box-crit", role: "alert", text: error.message }));
        sheetActions(sheet, [close, check]);
      }
    } finally {
      tokSheetBusy(ctx, false);
      if (tokSheetHere(ctx)) sheet.foot.querySelector(".btn-primary")?.focus();
    }
  } };
  clear(ctx.message).append(el("p", { class: "box box-warn", role: "alert",
    text: "The save could not be confirmed. Check the tokens list before trying again." }));
  sheetActions(sheet, [close, check]);
  sheet.foot.querySelector(".btn-primary")?.focus();
}

/** The card is already listed: add to that card's quantity, or (when either card isn't fully known, so
 * they may differ) keep this one apart. The page never merges rows by itself. */
function showTokenSameRow(ctx, error, body) {
  const same = error.data.same_row;
  if (!same.row?.front || !Number.isInteger(Number(same.row.quantity)) || Number(same.row.quantity) < 1) {
    tokProblem(ctx, null, "The matching token card couldn't be checked. Open the current list before changing its quantity.");
    ctx.sheet.heading.focus();
    return;
  }
  const other = tokBase(same.row);
  const allowed = typeof same.separate_allowed === "boolean" ? same.separate_allowed
    : !tokKnown(other) || !tokKnown(tokBase(body.row));
  const n = Number(body.row.quantity);
  const buttons = [];
  const choose = (event, next) => {
    if (ctx.busy || !tokSheetHere(ctx) || !event.currentTarget.isConnected) return;
    if (ctx.sheet.body.contains(ctx.form)) {
      const row = tokFormRow(ctx);
      if (!row) return;
      if (!tokSameRow(row, body.row)) {
        tokProblem(ctx, null, "The token details changed. Choose Save to review the updated card.");
        ctx.sheet.foot.querySelector('[data-action="save"]')?.focus();
        return;
      }
    }
    return tokSend(ctx, next);
  };
  if (body.action === "add") {
    buttons.push(el("button", { type: "button", class: "btn btn-primary tok-sheet-mutate", text: `Add ${n} to that card`,
      onclick: event => choose(event, { action: "edit", sha256: body.sha256, base: other,
        row: { ...other, quantity: Number(other.quantity) + n } }) }));
  }
  if (allowed) {
    buttons.push(el("button", { type: "button", class: "btn tok-sheet-mutate", text: "Keep it as a separate card",
      onclick: event => choose(event, { ...body, separate: true }) }));
  }
  clear(ctx.message).append(el("div", { class: "box box-warn", role: "alert" },
    el("p", { text: error.message }),
    !allowed && body.action !== "add"
      ? el("p", { text: "Change that card's quantity instead, then remove this one." }) : null,
    buttons.length ? el("div", { class: "actions" }, buttons) : null));
  (buttons[0] || ctx.sheet.heading).focus();
}

function showTokenConflict(ctx, error, body) {
  const latest = error.data.latest;
  const conflict = error.data.conflict || {};
  const sheet = ctx.sheet;
  sheet.heading.textContent = tokConflictTitle(conflict);
  clear(sheet.body).append(ctx.message);
  clear(ctx.message);
  sheet.heading.focus();
  const discard = { text: "Discard my changes", kind: "discard", value: "discard",
    onclick: () => {
      if (!tokSheetHere(ctx) || ctx.busy) return;
      sheet.close(); ctx.onLatest?.(latest);
    } };
  const resend = (next) => {
    if (!tokSheetHere(ctx) || ctx.busy) return;
    ctx.sha256 = latest.sha256;
    ctx.rows = latest.rows || null;     // a further conflict is judged against this list
    if (latest.face_names && latest.face_names.length) ctx.names = latest.face_names;
    clear(sheet.body).append(ctx.message);
    sheetActions(sheet, [{ text: "Saving…", kind: "primary", value: "saving", disabled: true }]);
    return tokSend(ctx, { ...next, sha256: latest.sha256 }).then(() => {
      // Another error (not a conflict, which draws this again): its message shows; let the sheet be left.
      if (tokSheetHere(ctx) && sheet.foot.querySelector('[data-action="saving"]')) {
        sheetActions(sheet, [{ text: "Close", onclick: () => sheet.dismiss() }, discard]);
      }
    });
  };
  sheet.body.append(el("div", { class: "box box-warn" }, el("p", { text: error.message })),
    el("p", { text: "Nothing was saved. Your changes are still here." }));
  if (body.action === "add") {
    sheet.body.append(el("p", { text: "Load the latest list and your new token card is added to it." }));
    sheetActions(sheet, [{ text: "Load the latest and re-apply my changes", kind: "primary", onclick: () => resend(body) }, discard]);
    return;
  }
  const where = tokLocate(latest.rows, body.base, conflict, ctx.rows);
  if (where.state === "gone") {
    // Removed: adding is offered only as an explicit add of these values, never as a quiet re-save.
    const quantity = Number(body.row.quantity);
    sheet.body.append(el("p", { text: "It has been removed from the list since you opened it, so there's nothing left to edit." }),
      el("p", { text: `If you still have it, add it as a new card with your values (${tokLabel(body.row)} ×${quantity}). Otherwise discard your changes.` }));
    sheetActions(sheet, [{ text: `Add ${tokLabel(body.row)} ×${quantity} as a new card`, kind: "primary", onclick: () => {
      ctx.editing = false;
      const { base, ...rest } = body;
      resend({ ...rest, action: "add" });
    } }, discard]);
    return;
  }
  if (where.state === "unsure") {
    sheet.body.append(el("p", { text: "It was changed since you opened it, and which card in the list it is now can't be told for sure, so your changes can't be put back on top. Discard them, then edit the right card in the list as it is now." }));
    sheetActions(sheet, [{ ...discard, kind: "primary" }]);
    return;
  }
  const theirs = where.row;
  if (where.state === "changed") {
    sheet.body.append(el("p", { text: `This card was changed meanwhile: ${tokChangedWords(body.base, tokBase(theirs))}.` }));
  }
  // My changes go on top of the row as it is now, field by field; where we both changed a field, I choose.
  const { row, clashes } = rebaseFields(tokBase(body.row), body.base, tokBase(theirs), TOK_FIELDS);
  const next = () => ({ ...body, row: { ...row, quantity: Number(row.quantity) }, base: tokBase(theirs) });
  ctx.base = tokBase(theirs);
  if (!clashes.length) {
    sheet.body.append(el("p", { text: "Load the latest and your changes are put back on top of it, field by field." }));
    sheetActions(sheet, [{ text: "Load the latest and re-apply my changes", kind: "primary", onclick: () => resend(next()) }, discard]);
    return;
  }
  sheet.body.append(el("p", { text: "You both changed these. Choose which to keep:" }));
  clashes.forEach((clash, n) => {
    const name = `tok-clash-${sheet.heading.id}-${n}`;
    const option = (which, value, checked) => el("label", { class: "tok-choice" },
      el("input", { type: "radio", name, value: which, checked, onchange: () => { row[clash.key] = value; } }),
      el("span", { text: `${which === "mine" ? "Yours" : "Theirs"}: ${value === "" ? "(blank)" : value}` }));
    sheet.body.append(el("fieldset", { class: "tok-clash" }, el("legend", { text: TOK_FIELD_WORDS[clash.key] }),
      option("mine", clash.mine, true), option("theirs", clash.theirs, false)));
  });
  sheetActions(sheet, [{ text: "Save with these choices", kind: "primary", onclick: () => resend(next()) }, discard]);
}
