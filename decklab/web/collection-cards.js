/* Collection row editing, printing choices and conflict recovery; shared with collection.js. */
"use strict";

/** Ask before removing a row, with an optional reason (it goes into the change history). Resolves with
 * {reason} or null. */
function askRemoveCollectionRow(row, title) {
  return askCollectionReduction(row, null, title);
}

async function removeCollectionRow(cv, row) {
  if (!colActive(cv) || cv.busy || !cv.editable) return;
  let reviewedSha = cv.sha256;
  const choice = await askRemoveCollectionRow(row);
  if (!choice || !colActive(cv) || cv.busy) return;
  let target = row;
  let confirmation = null;
  for (;;) {
    const seq = ++cv.seq;
    setCollectionBusy(cv, true);
    clear(cv.message).append(loadingBox(`Removing ${target.name}…`));
    try {
      await colEnsureRows(cv);
      if (!colActive(cv) || seq !== cv.seq) return;
      const body = { space: cv.space, sha256: reviewedSha || cv.sha256, action: "remove",
        row: { ...colBase(target), quantity: Number(target.quantity) },
        original: { set: target.set, collector_number: target.collector_number, finish: target.finish } };
      if (choice.reason) body.reason = choice.reason;
      if (confirmation) body.confirm_in_use = confirmation;
      const answer = await apiWrite("/api/collection/save", body);
      if (!colActive(cv) || seq !== cv.seq) return;
      colChanged(cv, answer, `${target.name} removed.`);
      return;
    } catch (error) {
      if (!colActive(cv) || seq !== cv.seq) return;
      setCollectionBusy(cv, false);
      if (error.status === 409 && error.data?.in_use && error.data.confirm_in_use) {
        const proceed = await askCollectionInUse(error.data.in_use, "remove");
        if (!proceed || !colActive(cv) || seq !== cv.seq) { if (colActive(cv)) colSay(cv, "Nothing removed."); return; }
        confirmation = error.data.confirm_in_use;
        continue;
      }
      if (error.status !== 409 || !error.data || !Array.isArray(error.data.rows)) {
        colSay(cv, error.message);
        return;
      }
      cv.sha256 = error.data.sha256;
      colTakeRows(cv, error.data);
      if (cv.kind === "rows") drawColRowList(cv);
      const now = cv.rows.find((r) => colKey(r) === colKey(target));
      if (!now) { colSay(cv, "Already removed: someone removed it since you opened the list."); return; }
      const changed = !colSameRow(colBase(now), colBase(target));
      clear(cv.message);
      const again = await askCollectionChoice("The collection changed after you opened it", [error.message,
        changed ? `${now.name} was changed meanwhile: ${colChangedWords(colBase(target), colBase(now))}.` : "That row is still there as it was.",
        "Nothing was removed yet."],
      [{ text: `Remove ${now.name} ×${now.quantity} as it is now`, kind: "primary", value: "again" }, { text: "Keep it", value: null }]);
      if (again !== "again" || !colActive(cv)) return;
      target = now;
      reviewedSha = error.data.sha256;
      confirmation = null;
    }
  }
}


// ------------------------------------------------------ the add and edit sheet

/** Add a card, or edit a row (row: a rows answer's row). The name comes with suggestions; the printing
 * is picked from a strip of the card's printings (GET /api/printings, with their pictures), then its
 * finish. Editing, Remove sits at the bottom. opts.name: the name a new card starts with. */
function openCollectionSheet(cv, row = null, opts = {}) {
  if (!colActive(cv) || cv.busy || !cv.editable || opts.repair && !opts.repair.here() ||
      opts.audit && !opts.audit.here()) return null;
  const editing = Boolean(row);
  const sheet = colOpenSheet(editing ? row.name : "Add a card", { wide: true });
  const ctx = { cv, sheet, row, editing, base: row ? colBase(row) : null, busy: false, printings: [], chosen: -1, nameSeq: 0,
    printSeq: 0, suggestTimer: 0, stripFilter: "", boxRepair: opts.repair || null, audit: opts.audit || null,
    editSha: editing ? cv.sha256 : null, addHash: location.hash };
  sheet.beforeDismiss = () => !ctx.busy;
  ctx.form = el("form", { class: "col-form", novalidate: true,
    onsubmit: (event) => { event.preventDefault(); saveCollectionSheet(ctx); } });
  ctx.message = el("div", { class: "col-sheet-message", role: "status", "aria-live": "polite" });
  ctx.form.append(ctx.message, colFields(ctx, row || (opts.name ? { name: opts.name } : null)));
  sheet.body.append(ctx.form);
  boxCollectionEditorNote(ctx);
  if (ctx.audit) {
    ctx.inputs.name.setAttribute("readonly", "");
    ctx.inputs.quantity.value = "";
    ctx.inputs.quantity.setAttribute("aria-label", "Total owned copies of this printing");
    ctx.form.querySelector(".col-field-quantity").querySelector("label").textContent = "Total owned copies";
    if (editing) {
      ctx.details.hidden = true;
      ctx.location.input.disabled = true;
    }
    sheet.body.insertBefore(el("p", { class: "box box-info", text: editing
      ? "Enter your verified total across all locations. If you have zero copies, use Remove after checking other locations."
      : "Add this exact printing and finish only after checking all locations. Enter your verified total owned copies." }), ctx.form);
  }
  // Editing: Save, and Remove at the bottom (the sheet's × closes it); adding: Cancel and Add.
  sheetActions(sheet, [
    editing ? null : { text: "Cancel", value: "cancel", onclick: () => sheet.close() },
    { text: editing ? "Save" : "Add", kind: "primary", value: "save", onclick: () => saveCollectionSheet(ctx) },
    ctx.boxRepair ? { text: "Review listed copies", onclick: () => {
      if (!ctx.busy && !sheet.closed && colEditorHere(ctx)) boxCollectionAfterSheet(sheet, () => colEditorHere(ctx),
        () => openCopiesSheet(cv, name, { repair: ctx.boxRepair }));
    } } : null,
    editing ? { text: "Remove…", kind: "danger btn-quiet", value: "remove", onclick: () => {
      if (ctx.boxRepair || ctx.audit) {
        if (!ctx.busy && !sheet.closed && colEditorHere(ctx)) boxCollectionAfterSheet(sheet, () => colEditorHere(ctx),
          () => removeCollectionRow(cv, row));
      } else { sheet.close(); removeCollectionRow(cv, row); }
    } } : null]);
  const name = row ? row.name : opts.name;
  if (name) loadColPrintings(ctx, name, row || ctx.audit?.printing);
  else colFillFinishes(ctx);
  (editing || name ? ctx.inputs.quantity : ctx.inputs.name).focus();
  return ctx;
}

function colEditorHere(ctx) {
  return (!ctx.boxRepair || ctx.boxRepair.here()) && (!ctx.audit || ctx.audit.here());
}

function colFields(ctx, row) {
  const id = (key) => `col-${key}-${ctx.sheet.heading.id}`;
  const value = (key) => row && row[key] != null ? String(row[key]) : "";
  ctx.datalist = el("datalist", { id: id("names") });
  const name = el("input", { id: id("name"), type: "text", maxlength: 150, value: value("name"), autocomplete: "off",
    list: id("names"), spellcheck: "false", autocapitalize: "words", placeholder: "Start typing a card name" });
  const quantity = el("input", { id: id("quantity"), class: "col-qty-input", type: "number", inputmode: "numeric", min: 1,
    max: 9999, step: 1, value: ctx.row ? String(ctx.row.quantity) : "1", "aria-label": "Copies" });
  const step = (by) => { quantity.value = String(Math.min(9999, Math.max(1, (parseInt(quantity.value, 10) || 0) + by))); };
  const language = el("select", { id: id("language") }, COL_LANGUAGES.map(([v, t]) => el("option", { value: v, text: v ? `${t} (${v})` : t })));
  language.value = value("language");
  const languageNow = value("language");
  if (languageNow && !COL_LANGUAGES.some(([o]) => o === languageNow)) {
    language.append(el("option", { value: languageNow, text: `${languageNow} (as recorded)` }));
    language.value = languageNow;
  }
  // A condition written by hand that isn't one of the choices stays as it is.
  const conditionNow = value("condition");
  const conditions = COL_CONDITIONS.some(([v]) => v === conditionNow) ? COL_CONDITIONS
    : [...COL_CONDITIONS, [conditionNow, conditionNow, "As recorded"]];
  const condition = colSegmented(conditions, conditionNow, null, "Condition");
  ctx.finishBox = el("div", { class: "col-finish" });
  ctx.strip = el("div", { class: "col-strip-area" }, el("p", { class: "sub", text: "Choose the card first." }));
  ctx.picture = el("div", { class: "col-sheet-picture" });
  ctx.inputs = { name, quantity, condition, language,
    notes: el("input", { id: id("notes"), type: "text", maxlength: Math.max(COL_NOTES_MAX, value("notes").length),
      value: value("notes"), autocomplete: "off" }) };
  ctx.printingNote = el("small", { class: "field-hint", "aria-live": "polite" });
  name.addEventListener("input", () => {
    colResetPrintings(ctx);
    colSuggestNames(ctx);
  });
  name.addEventListener("change", () => loadColPrintings(ctx, name.value));
  const field = (key, label, input, ...after) => el("label", { class: `field col-field-${key}`, for: input.id },
    el("span", { text: label }), input, ...after);
  ctx.details = el("details", { class: "col-copy-details" },
    el("summary", { text: "Condition, language, notes & location" }),
    el("div", { class: "col-copy-fields" },
      el("div", { class: "field col-field-condition" }, el("span", { text: "Condition" }), condition),
      field("language", "Language", language),
      field("notes", "Notes", ctx.inputs.notes),
      colLocationField(ctx, ctx.row, id)));
  return el("div", { class: "col-fields" }, ctx.datalist, ctx.picture,
    el("div", { class: "col-field-name col-name-row" },
      field("name", "Card name", name),
      el("button", { type: "button", class: "btn col-sheet-mutate", text: "Find its printings",
        onclick: () => loadColPrintings(ctx, name.value) })),
    el("div", { class: "field col-field-printing", role: "group", "aria-labelledby": id("printing-label") },
      el("span", { id: id("printing-label"), text: "Printing" }), ctx.strip, ctx.printingNote),
    el("div", { class: "field col-field-finish" }, el("span", { text: "Finish" }), ctx.finishBox),
    el("div", { class: "field col-field-quantity" }, el("label", { for: quantity.id, text: "Copies" }),
      el("div", { class: "stepper col-stepper" },
        el("button", { type: "button", class: "step", "aria-label": "One fewer", onclick: () => step(-1) }, "−"),
        quantity,
        el("button", { type: "button", class: "step", "aria-label": "One more", onclick: () => step(1) }, "+"))),
    ctx.details);
}

/** Card names for the name box (the editor's search), a moment after typing stops. */
function colSuggestNames(ctx) {
  clearTimeout(ctx.suggestTimer);
  const seq = ++ctx.nameSeq;
  clear(ctx.datalist);
  const q = ctx.inputs.name.value.trim();
  if (q.length < 2) return;
  ctx.suggestTimer = setTimeout(async () => {
    try {
      const answer = await api(`/api/cards/search?q=${encodeURIComponent(q)}&limit=8`);
      if (seq !== ctx.nameSeq || ctx.sheet.closed || !colEditorHere(ctx)) return;
      clear(ctx.datalist).append(...(answer.cards || []).map((c) => el("option", { value: c.name })));
    } catch (e) { /* suggestions are a help only; the printing lookup says what's wrong */ }
  }, 200);
}

function colResetPrintings(ctx) {
  ++ctx.printSeq;
  ctx.printLookupName = "";
  ctx.printingName = "";
  ctx.chosen = -1;
  ctx.printings = [];
  ctx.printingsCapped = false;
  clear(ctx.strip).append(el("p", { class: "sub", text: ctx.inputs.name.value.trim()
    ? "Find the card's printings to choose your copy." : "Choose the card first." }));
  clear(ctx.picture);
  ctx.printingNote.textContent = "";
  colFillFinishes(ctx);
}

/** A printings answer as [{set, set_name, collector_number, finishes, released, img_small}], whichever shape
 * it came in (GET /api/printings, or the editor's /api/cards/printings with a row per finish). */
function colPrintingList(answer) {
  const out = [];
  for (const p of (answer && answer.printings) || []) {
    const number = p.collector_number ?? p.number;
    const finishes = Array.isArray(p.finishes) ? p.finishes : p.finish ? [p.finish] : ["nonfoil"];
    const same = out.find((o) => o.set === p.set && o.collector_number === number);
    if (same) { for (const f of finishes) if (!same.finishes.includes(f)) same.finishes.push(f); continue; }
    out.push({ set: p.set, set_name: p.set_name || "", collector_number: number, finishes: [...finishes],
      released: p.released || "", img_small: p.img_small || null });
  }
  return out;
}

/** Look up a name's printings and draw the strip (keeping a row's own when editing). */
async function loadColPrintings(ctx, typed, keep = null) {
  if (ctx.busy || ctx.sheet.closed || !colActive(ctx.cv) || !colEditorHere(ctx)) return;
  const name = String(typed || "").trim();
  // Tabbing or clicking the lookup button from the name field can also fire change.
  if (name && ctx.printLookupName === name) return;
  colResetPrintings(ctx);
  if (!name) return;
  ctx.printLookupName = name;
  const seq = ctx.printSeq;
  const currentLookup = () => seq === ctx.printSeq && ctx.inputs.name.value.trim() === name
    && !ctx.sheet.closed && colActive(ctx.cv) && colEditorHere(ctx);
  clear(ctx.strip).append(loadingBox("Looking up its printings…"));
  let answer;
  try {
    try {
      answer = await api(`/api/printings?name=${encodeURIComponent(name)}`);
    } catch (e) {
      if (!currentLookup()) return;
      // An older server has only the editor's printing picker.
      if (!(e instanceof ApiError) || e.status !== 404 || /card/i.test(e.message)) throw e;
      answer = await api(`/api/cards/printings?name=${encodeURIComponent(name)}`);
    }
  } catch (error) {
    if (!currentLookup()) return;
    ctx.printLookupName = "";
    const recorded = ctx.row;
    if (recorded?.name === name && recorded.set && recorded.collector_number && !ctx.boxRepair && !ctx.audit) {
      const picture = ctx.cv.pictures[colKey(recorded)];
      ctx.printingName = name;
      ctx.printings = [{ set: recorded.set, collector_number: recorded.collector_number, set_name: "as recorded",
        finishes: [recorded.finish], img_small: picture?.img_small }];
      ctx.chosen = 0;
      drawColStrip(ctx);
      colFillFinishes(ctx, recorded.finish);
      ctx.printingNote.textContent = "Using the recorded printing. Find its printings to choose another.";
      return;
    }
    // A name that isn't a card's (400, 404) is an empty answer; anything else failed, and may work again.
    const unknown = error instanceof ApiError && (error.status === 400 || error.status === 404);
    clear(ctx.strip).append(unknown ? el("p", { class: "sub", text: "No printings found. Check the spelling." })
      : loadFailed("Its printings", error, () => loadColPrintings(ctx, ctx.inputs.name.value, keep)));
    ctx.printingNote.textContent = ctx.boxRepair ? "Close this review and search Collection for the exact card manually."
      : unknown ? error.message : "";
    return;
  }
  if (!currentLookup()) return;
  if (ctx.boxRepair && !boxCollectionPrintings(answer, ctx.boxRepair.difference.name)) {
    ctx.printLookupName = "";
    clear(ctx.strip).append(el("p", { class: "sub", text: "The exact card name couldn't be checked. Close this sheet and search Collection manually." }));
    return;
  }
  if (answer.name && answer.name !== ctx.inputs.name.value) ctx.inputs.name.value = answer.name;   // Scryfall's exact name
  ctx.printingName = ctx.inputs.name.value.trim();
  ctx.printings = colPrintingList(answer);
  ctx.printingsCapped = (answer.total || 0) > (answer.printings || []).length;
  ctx.printLookupName = ctx.printings.length ? ctx.printingName : "";
  const current = ctx.audit?.printing || keep || (ctx.row && ctx.row.name === answer.name ? ctx.row : null);
  if (!ctx.boxRepair && current && current.set && !ctx.printings.some((p) => p.set === current.set && p.collector_number === current.collector_number)) {
    if (!ctx.audit || ctx.editing) ctx.printings.unshift({ set: current.set, set_name: "as recorded",
      collector_number: current.collector_number, finishes: [current.finish || "nonfoil"], released: "", img_small: null });
  }
  if (ctx.audit) {
    const printing = ctx.audit.printing;
    ctx.printings = ctx.printings.filter(p => p.finishes.includes(printing.finish) &&
      colKey({ ...p, finish: printing.finish }) === printing.key).map(p => ({ ...p, finishes: [printing.finish] }));
  }
  const at = current ? ctx.printings.findIndex((p) => p.set === current.set && p.collector_number === current.collector_number) : -1;
  ctx.chosen = at >= 0 ? at : ctx.printings.length === 1 ? 0 : -1;
  if (ctx.boxRepair && (!ctx.editing || at < 0)) ctx.chosen = -1;
  ctx.stripFilter = "";
  drawColStrip(ctx);
  colFillFinishes(ctx, current ? current.finish : null);
}

/** The printings as a strip of small pictures (the chosen one ticked), a "Find a set" box when there are
 * many, and "Bigger pictures…" (cards-ui.js pickPrinting). */
function drawColStrip(ctx, { focusChosen = false, revealChosen = true } = {}) {
  const name = ctx.inputs.name.value.trim();
  const seq = ctx.printSeq;
  const terms = tokFold(ctx.stripFilter).split(/\s+/).filter(Boolean);
  const shown = ctx.printings.map((p, i) => [p, i]).filter(([p, i]) => {
    const label = tokFold(`${p.set} ${p.set_name} ${p.collector_number}`);
    return i === ctx.chosen || terms.every(term => label.includes(term));
  });
  const tiles = shown.map(([p, i]) => {
    const words = `${String(p.set).toUpperCase()} ${p.collector_number}`;
    return el("button", { type: "button", class: "col-strip-tile", "aria-pressed": String(i === ctx.chosen),
      title: p.set_name || null, "aria-label": `${words}${p.set_name ? `, ${p.set_name}` : ""}${p.released ? `, ${String(p.released).slice(0, 4)}` : ""}`,
      onclick: event => {
        if (seq !== ctx.printSeq || !event.currentTarget.isConnected || ctx.busy || ctx.sheet.closed ||
            !colActive(ctx.cv) || !colEditorHere(ctx)) return;
        ctx.chosen = i;
        drawColStrip(ctx, { focusChosen: document.activeElement === event.currentTarget });
        colFillFinishes(ctx);
      } },
      el("span", { class: "col-strip-pic" }, p.img_small ? el("img", { src: p.img_small, alt: "", loading: "lazy", decoding: "async", width: 73, height: 102 })
        : el("span", { class: "col-strip-none", text: words })),
      el("span", { class: "col-strip-words", text: words }),
      p.released ? el("small", { text: String(p.released).slice(0, 4) }) : null);
  });
  const filter = ctx.printings.length > COL_STRIP_FILTER ? el("input", { type: "search", class: "col-strip-find",
    placeholder: "Find a set", "aria-label": "Find a set", value: ctx.stripFilter, autocomplete: "off",
    oninput: (e) => {
      const { value, selectionStart, selectionEnd, selectionDirection } = e.target;
      ctx.stripFilter = value;
      drawColStrip(ctx, { revealChosen: false });
      const again = ctx.strip.querySelector(".col-strip-find");
      if (again) { again.focus({ preventScroll: true }); again.setSelectionRange(selectionStart, selectionEnd, selectionDirection); }
    } }) : null;
  const showBig = (ctx.printings.length > 1 || ctx.printingsCapped) && !ctx.audit;
  add(clear(ctx.strip), [
    filter || showBig ? el("div", { class: "col-strip-tools" }, filter,
      showBig ? el("button", { type: "button", class: "btn col-sheet-mutate", text: "Bigger pictures…",
        onclick: () => { if (seq === ctx.printSeq) colPickBig(ctx, name); } }) : null) : null,
    ctx.printings.length ? el("div", { class: "col-strip", role: "group", "aria-label": `Printings of ${name}` }, tiles)
      : emptyBox("No printings found. Check the card's name.", el("button", { type: "button", class: "btn",
        text: "Change the name", onclick: () => { if (!ctx.sheet.closed) ctx.inputs.name.focus(); } }))]);
  const chosen = ctx.strip.querySelector('[aria-pressed="true"]');
  if (focusChosen) chosen?.focus({ preventScroll: true });
  if (revealChosen) chosen?.scrollIntoView?.({ block: "nearest", inline: "center" });
  colSheetPicture(ctx);
}

/** The bigger printing picker (cards-ui.js pickPrinting): its choice becomes the strip's. */
async function colPickBig(ctx, name) {
  if (ctx.busy || ctx.sheet.closed || !colActive(ctx.cv) || !colEditorHere(ctx)) return;
  const seq = ctx.printSeq;
  const p = ctx.printings[ctx.chosen];
  const finish = ctx.finishBox.querySelector('[aria-pressed="true"]');
  let picker, picked;
  try {
    picked = await pickPrinting(name, { exact: true,
      current: p ? { set: p.set, number: p.collector_number, finish: finish ? finish.dataset.value : "nonfoil" } : null,
      onOpen: sheet => { picker = sheet; colSheets.add(sheet); } });
  } finally { if (picker) colSheets.delete(picker); }
  if (!picked || !picked.set || seq !== ctx.printSeq || ctx.sheet.closed || !colActive(ctx.cv) || !colEditorHere(ctx)) return;
  let at = ctx.printings.findIndex((o) => o.set === picked.set && o.collector_number === picked.number);
  if (at < 0) {
    ctx.printings.unshift({ set: picked.set, set_name: picked.set_name || "", collector_number: picked.number,
      finishes: picked.finish_choices?.length ? picked.finish_choices : [picked.finish || "nonfoil"],
      released: picked.released || "", img_small: picked.img_small || null });
    at = 0;
  }
  ctx.chosen = at;
  drawColStrip(ctx, { focusChosen: true });
  colFillFinishes(ctx, picked.finish);
}

/** The chosen printing's picture at the top of the sheet, with Zoom (the card viewer). */
function colSheetPicture(ctx) {
  const p = ctx.printings[ctx.chosen];
  clear(ctx.picture);
  if (!p || !p.img_small) return;
  const card = ctx.row && ctx.cv.pictures[colKey(ctx.row)] && p.set === ctx.row.set && p.collector_number === ctx.row.collector_number
    ? ctx.cv.pictures[colKey(ctx.row)] : null;
  const shown = card || { name: ctx.inputs.name.value.trim(), type_line: p.set_name || "", mana_cost: "",
    img_small: p.img_small, img: p.img_small.replace(/\/small$/, "/normal") };
  ctx.picture.append(el("button", { type: "button", class: "col-sheet-pic", "aria-haspopup": "dialog",
    "aria-label": `Zoom: ${shown.name}`, onclick: (e) => openCard(shown, e.currentTarget) },
  el("img", { src: p.img_small, alt: "", width: 146, height: 204 })));
}

/** The chosen printing's finishes, as a segmented choice. */
function colFillFinishes(ctx, keep = null) {
  const chosen = ctx.printings[ctx.chosen];
  colSyncSaveButton(ctx);
  const now = ctx.finishBox.querySelector('[aria-pressed="true"]');
  const wanted = keep || (now ? now.dataset.value : null);
  clear(ctx.finishBox);
  // The Finish field shows once there's a printing to have it in.
  if (ctx.finishBox.parentNode) ctx.finishBox.parentNode.hidden = !chosen;
  if (!chosen) return;
  const value = ctx.boxRepair ? keep && chosen.finishes.includes(keep) ? keep : "" : chosen.finishes.includes(wanted) ? wanted : chosen.finishes[0];
  ctx.finishBox.append(colSegmented(chosen.finishes.map((f) => [f, COL_FINISH_WORDS[f] || f]), value, null, "Finish"));
}

function colSyncSaveButton(ctx) {
  const save = ctx.sheet.foot.querySelector('[data-action="save"]');
  const waitingPick = !ctx.busy && ctx.printings.length > 1 && !ctx.printings[ctx.chosen]
    && ctx.printingName === ctx.inputs.name.value.trim();
  if (save) save.disabled = ctx.busy || !ctx.printings[ctx.chosen] || ctx.printingName !== ctx.inputs.name.value.trim();
  if (ctx.printingNote) {
    const prompt = `Choose a printing above to enable ${ctx.editing ? "Save" : "Add"}.`;
    if (waitingPick && !ctx.printingNote.textContent) ctx.printingNote.textContent = prompt;
    else if (!waitingPick && ctx.printingNote.textContent === prompt) ctx.printingNote.textContent = "";
  }
}

function colSheetBusy(ctx, busy) {
  ctx.busy = busy;
  ctx.form.setAttribute("aria-busy", String(busy));
  const fields = ctx.form.querySelector(".col-fields");
  if (busy) fields?.setAttribute("inert", "");
  else fields?.removeAttribute("inert");
  for (const control of ctx.form.querySelectorAll(".col-sheet-mutate")) control.disabled = busy;
  for (const button of ctx.sheet.foot.querySelectorAll("button")) button.disabled = busy;
  colSyncSaveButton(ctx);
}

function colProblem(ctx, key, words) {
  clear(ctx.message).append(el("div", { class: "box box-warn", role: "alert" }, el("p", { text: words })));
  const target = key === "printing" ? ctx.strip.querySelector("button") : ctx.inputs[key];
  if (target) target.focus();
  return null;
}

/** The sheet as a save's row, or null (with the problem said) when it can't be saved. */
function colFormRow(ctx) {
  const i = ctx.inputs;
  const text = (input) => String(input.value || "").replace(/\s+/g, " ").trim();
  const name = text(i.name);
  if (!name) return colProblem(ctx, "name", "Give the card's name.");
  const chosen = ctx.printings[ctx.chosen];
  if (!chosen || ctx.printingName !== i.name.value.trim()) {
    return colProblem(ctx, ctx.printings.length ? "printing" : "name",
      ctx.printings.length ? "Choose the printing you have." : "Find the card's printings first (Find its printings).");
  }
  const quantityText = text(i.quantity);
  const quantity = Number(quantityText);
  if (quantityText === "" || !Number.isInteger(quantity) || quantity < 1 || quantity > 9999) {
    return colProblem(ctx, "quantity", "The quantity is the number of copies: a whole number from 1 to 9999.");
  }
  const finish = ctx.finishBox.querySelector('[aria-pressed="true"]');
  if (ctx.boxRepair && (!finish || !chosen.finishes.includes(finish.dataset.value)))
    return colProblem(ctx, "printing", "Choose the finish on the physical card before saving its total.");
  const row = { name, set: String(chosen.set).toLowerCase(), collector_number: String(chosen.collector_number),
    finish: (finish && finish.dataset.value) || chosen.finishes[0] || "nonfoil", quantity, condition: i.condition.value || "",
    language: i.language.value, notes: String(i.notes.value || "").trim() };
  if (ctx.boxRepair && name !== ctx.boxRepair.difference.name) return colProblem(ctx, "name", "Keep the exact reviewed card name. Close this sheet to search for another card.");
  if (ctx.boxRepair && !ctx.editing && (ctx.cv.rows || []).some(owned => colKey(owned) === colKey(row)))
    return colProblem(ctx, "printing", "This printing is already listed. Use Review listed copies and select its row to enter the total owned quantity.");
  if (ctx.audit) {
    if (colKey(row) !== ctx.audit.printing.key) return colProblem(ctx, "printing", "Choose the exact printing from this audit.");
    const listed = ctx.cv.rows?.find(owned => colKey(owned) === ctx.audit.printing.key);
    if (ctx.editing ? !listed || !colSameRow(colBase(listed), ctx.base) : listed) {
      return colProblem(ctx, "quantity", "The listed copies have changed. Close this sheet and review the current row.");
    }
    if (ctx.editing) return { ...ctx.base, quantity };
  }
  return row;
}

async function saveCollectionSheet(ctx) {
  if (ctx.busy || ctx.sheet.closed || !colEditorHere(ctx)) return;
  if (!ctx.editing && (!ctx.form.isConnected || !colAddReady(ctx))) return;
  const row = colFormRow(ctx);
  if (!row) return;
  const body = { action: ctx.editing ? "edit" : "add", row };
  const location = colLocationToSend(ctx);
  if (location !== undefined) {
    body.location = location;
    if (ctx.editing) body.expected_location = ctx.location.start;
  }
  if (ctx.editing) body.original = { set: ctx.row.set, collector_number: ctx.row.collector_number, finish: ctx.row.finish };
  colSheetBusy(ctx, true);
  try {
    await colEnsureRows(ctx.cv);
    if (ctx.sheet.closed || !colEditorHere(ctx)) return;
    await colSend(ctx, body);
  } catch (error) {
    if (!ctx.sheet.closed && (body.action !== "add" || colAddHere(ctx)))
      clear(ctx.message).append(el("div", { class: "box box-crit", role: "alert" }, el("p", { text: error.message })));
  } finally {
    if (!ctx.sheet.closed && !ctx.addSave?.done && !ctx.addSave?.stale) colSheetBusy(ctx, false);
  }
}

/** Add belongs to its original route and top sheet; stale native controls never start another add. */
function colAddHere(ctx, trigger = null) {
  return ctx.addHash === location.hash && !ctx.sheet.closed && colActive(ctx.cv) && colEditorHere(ctx)
    && [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog
    && (!trigger || trigger.isConnected && !trigger.disabled && ctx.sheet.foot.contains(trigger));
}

function colAddReady(ctx, trigger = null) {
  return !ctx.addSave?.pending && !ctx.addSave?.done && !ctx.addSave?.stale && !ctx.addSave?.reviewing && colAddHere(ctx, trigger);
}

/** A lost reply may follow a saved addition. Retry uses the same copy-count revision. */
function showUnconfirmedCollectionAdd(ctx, body, attempt, sha256) {
  const { cv, sheet, message } = ctx;
  attempt.uncertain = true;
  attempt.reviewing = true;
  if (cv.kind !== "rows") cv.rows = null;
  invalidateLibrary();
  const current = trigger => ctx.addSave === attempt && colAddHere(ctx, trigger);
  let checked = false;
  async function refreshRows(here) {
    const revision = cv.rowsRevision;
    const data = await api(colPath("/api/collection/rows", cv.space), { wakeHop: false });
    if (!here()) return false;
    if (cv.rowsRevision !== revision || data?.space !== cv.space || data.inventory_stale || data.editable === false ||
        !Array.isArray(data.rows) || !data.sha256) throw new Error("The current collection could not be checked.");
    cv.sha256 = data.sha256;
    colTakeRows(cv, data);
    if (cv.kind === "rows") drawColRowList(cv);
    checked = true;
    return true;
  }
  sheet.beforeDismiss = () => {
    if (ctx.busy || ctx.addSave?.pending) return false;
    if (!checked && current() && cv.kind === "rows") {
      const here = () => colActive(cv) && location.hash === ctx.addHash;
      colSay(cv, "The addition could not be confirmed. Check the recorded copies before adding again.");
      refreshRows(here).catch(() => {
        if (here()) colSay(cv, "These are the last loaded copies. Reload the Card list to check the addition before adding again.");
      });
    }
    return true;
  };
  const close = { text: "Close", value: "close", onclick: () => sheet.dismiss() };
  const openRows = { text: "Open Card list", kind: "primary", value: "open-rows", onclick: event => {
    if (!current(event.currentTarget)) return;
    sheet.close();
    const hash = colHash(cv.space, "rows");
    if (location.hash === hash) route(); else location.hash = hash;
  } };
  sheet.heading.textContent = "Check the addition";
  clear(sheet.body).append(el("p", { text: `${body.row.quantity} × ${body.row.name} (${colPrinting(body.row)}) may already have been added. Check the recorded copies before trying again.` }), message);
  clear(message);
  sheetActions(sheet, [close, { text: "Check recorded copies", kind: "primary", value: "check-add", onclick: async event => {
    const trigger = event.currentTarget;
    if (!current(trigger)) return;
    trigger.disabled = true;
    clear(message).append(loadingBox("Checking the current collection…"));
    try {
      if (!await refreshRows(current)) return;
      const listed = cv.rows.find(row => colKey(row) === colKey(body.row));
      clear(message).append(el("p", { text: `${plural(Number(listed?.quantity || 0), "copy", "copies")} recorded now for this printing and finish.` }));
      if (cv.sha256 !== sha256) {
        message.append(el("p", { text: "The collection has changed. Review the recorded copies and recent changes before adding again." }));
        sheetActions(sheet, [close, openRows]);
      } else {
        sheetActions(sheet, [close, { text: "Retry this addition", kind: "primary", value: "retry-add", onclick: event => {
          if (!current(event.currentTarget)) return;
          attempt.reviewing = false;
          sheetActions(sheet, [{ text: "Saving…", value: "saving", disabled: true }]);
          colSend(ctx, body, sha256);
        } }]);
      }
      sheet.foot.querySelector('[data-action="retry-add"]')?.focus();
      sheet.foot.querySelector('[data-action="open-rows"]')?.focus();
    } catch (error) {
      if (current()) clear(message).append(el("p", { class: "box box-warn", role: "alert",
        text: "The current collection could not be checked. Try again when it is available." }));
    } finally {
      if (current() && trigger.isConnected) trigger.disabled = false;
    }
  } }]);
  sheet.foot.querySelector('[data-action="check-add"]')?.focus();
}

/** Send a save; on success close the sheet and show the new list. A list changed meanwhile offers to
 * put the change back on top of the latest one. */
async function colSend(ctx, body, reviewedSha = body.action === "edit" ? ctx.editSha : null) {
  const cv = ctx.cv;
  if (ctx.sheet.closed || !colActive(cv) || !colEditorHere(ctx)) return;
  if (body.action === "add" && !colAddReady(ctx)) return;
  body = await colReductionReason(ctx, body);
  if (!body || ctx.sheet.closed || !colActive(cv) || !colEditorHere(ctx)) return;
  if (body.action === "add" && !colAddReady(ctx)) return;
  const requestHash = location.hash;
  const requestSha = reviewedSha || cv.sha256;
  const addSave = body.action === "add" ? { pending: true, done: false, stale: false,
    uncertain: Boolean(ctx.addSave?.uncertain) } : null;
  if (addSave) ctx.addSave = addSave;
  clear(ctx.message).append(loadingBox("Saving…"));
  try {
    const answer = await apiWrite("/api/collection/save", { space: cv.space, sha256: requestSha, ...body });
    if (addSave && (!answer?.sha256 || !Array.isArray(answer.rows))) throw new ApiError(200, "Incomplete collection response");
    if (addSave) addSave.done = true;
    const what = `${body.row.name} (${colPrinting(body.row)})`;
    const words = answer.merged ? `${what}: added to the row already listed.`
      : `${what} ${body.action === "add" ? "added" : "saved"}.`;
    if (addSave && (location.hash !== requestHash || !colAddHere(ctx))) {
      cv.rows = null; invalidateLibrary();
      if (state.profile?.id === cv.profile) toast(words);
      return;
    }
    if (!colEditorHere(ctx)) return;
    const filing = body.action === "add" ? colFilingSnapshot(answer, cv, "add") : null;
    ctx.sheet.close();
    colChanged(cv, answer, words, filing);
  } catch (error) {
    if (addSave && (location.hash !== requestHash || !colAddHere(ctx))) {
      addSave.stale = true; cv.rows = null; invalidateLibrary();
      return;
    }
    if (ctx.sheet.closed || !colActive(cv) || !colEditorHere(ctx)) return;
    if (addSave && (addSave.uncertain || !error.status || error.status >= 500 || (error.status >= 200 && error.status < 300))) {
      showUnconfirmedCollectionAdd(ctx, body, addSave, requestSha);
      return;
    }
    if (error.status === 409 && error.data?.in_use && error.data.confirm_in_use) {
      const proceed = await askCollectionInUse(error.data.in_use, body.action);
      if (!proceed || ctx.sheet.closed || !colActive(cv) || !colEditorHere(ctx)) {
        if (!ctx.sheet.closed) clear(ctx.message).append(el("p", { text: "Nothing saved." }));
        return;
      }
      return colSend(ctx, { ...body, confirm_in_use: error.data.confirm_in_use }, reviewedSha);
    }
    if (error.status === 409 && error.data && Array.isArray(error.data.rows)) { showCollectionConflict(ctx, error, body); return; }
    clear(ctx.message).append(el("div", { class: "box box-crit", role: "alert" }, el("p", { text: error.message })));
  } finally {
    if (addSave) addSave.pending = false;
  }
}

function showCollectionConflict(ctx, error, body) {
  const cv = ctx.cv;
  const sheet = ctx.sheet;
  cv.sha256 = error.data.sha256;
  colTakeRows(cv, error.data);
  if (cv.kind === "rows" && colActive(cv)) drawColRowList(cv);
  sheet.heading.textContent = "The collection changed after you opened it";
  clear(sheet.body).append(ctx.message);
  clear(ctx.message);
  const discard = { text: "Discard my changes", kind: "discard", value: "discard", onclick: () => sheet.close() };
  if (ctx.audit) {
    sheet.body.append(el("p", { text: "The collection changed. Close this sheet and check the current copies before entering a fresh total." }));
    sheetActions(sheet, [{ ...discard, text: "Review current copies", kind: "primary" }]);
    return;
  }
  if (ctx.boxRepair) {
    sheet.body.append(el("p", { text: "Review the current listed copies before entering a total. Re-applying an old total could count copies twice or overwrite a newer count." }));
    sheetActions(sheet, [{ text: "Review listed copies", kind: "primary", onclick: () => {
      if (!sheet.closed && colEditorHere(ctx)) boxCollectionAfterSheet(sheet, () => colEditorHere(ctx),
        () => openCopiesSheet(cv, body.row.name, { repair: ctx.boxRepair }));
    } }, discard]);
    return;
  }
  const resend = (next, trigger = null) => {
    if (next.action === "add" && !colAddReady(ctx, trigger)) return Promise.resolve();
    if (next.action === "edit" && (ctx.busy || sheet.closed || !colActive(cv)
        || !trigger?.isConnected || trigger.disabled || !sheet.foot.contains(trigger))) return Promise.resolve();
    clear(sheet.body).append(ctx.message);
    sheetActions(sheet, [{ text: "Saving…", kind: "primary", value: "saving", disabled: true }]);
    if (next.action === "edit") colSheetBusy(ctx, true);
    return colSend(ctx, next, error.data.sha256).finally(() => {
      if (next.action === "edit" && !sheet.closed) colSheetBusy(ctx, false);
      if (!sheet.closed && !ctx.addSave?.pending && !ctx.addSave?.done && !ctx.addSave?.stale && sheet.foot.querySelector('[data-action="saving"]')) {
        sheetActions(sheet, [next.action === "edit"
          ? { text: "Try again", kind: "primary", onclick: event => resend(next, event.currentTarget) }
          : { text: "Close", onclick: () => sheet.close() }, discard]);
      }
    });
  };
  sheet.body.append(el("div", { class: "box box-warn" }, el("p", { text: error.message })),
    el("p", { text: "Nothing was saved. Your changes are still here." }));
  if (body.action === "add") {
    sheet.body.append(el("p", { text: "Load the latest list and your card is added to it." }));
    sheetActions(sheet, [{ text: "Load the latest and add my card", kind: "primary", onclick: event => resend(body, event.currentTarget) }, discard]);
    return;
  }
  const theirs = cv.rows.find((r) => colKey(r) === colKey(body.original));
  if (!theirs) {
    sheet.body.append(el("p", { text: "It has been removed from the list since you opened it, so there's nothing left to edit." }),
      el("p", { text: `If you still have it, add it as a new card (${body.row.name} ×${body.row.quantity}). Otherwise discard your changes.` }));
    sheetActions(sheet, [{ text: `Add ${body.row.name} ×${body.row.quantity} as a new card`, kind: "primary", onclick: event => {
      if (!colAddReady(ctx, event.currentTarget)) return;
      ctx.editing = false;
      resend({ action: "add", row: body.row, ...(Object.hasOwn(body, "location") ? { location: body.location } : {}) }, event.currentTarget);
    } }, discard]);
    return;
  }
  const base = ctx.base || colBase(theirs);
  const now = colBase(theirs);
  if (!colSameRow(base, now)) sheet.body.append(el("p", { text: `This card was changed meanwhile: ${colChangedWords(base, now)}.` }));
  // My changes go on top of the row as it is now, field by field; where we both changed a field, I choose.
  const mine = colBase(body.row);
  const keys = [...COL_FIELDS];
  if (Object.hasOwn(body, "location")) {
    if (!error.data.locations?.ready) {
      sheet.body.append(el("p", { text: "Review the listed copies to check the current storage location before saving." }));
      sheetActions(sheet, [{ ...discard, text: "Review listed copies", kind: "primary" }]);
      return;
    }
    mine.location = body.location;
    now.location = colLocationOf(cv, theirs);
    keys.push("location");
  }
  const { row, clashes } = rebaseFields(mine, { ...base, location: body.expected_location }, now, keys);
  const next = () => {
    ctx.base = now;
    return { action: "edit", row: { ...colBase(row), quantity: Number(row.quantity) },
      original: { set: theirs.set, collector_number: theirs.collector_number, finish: theirs.finish },
      ...(Object.hasOwn(body, "reason") ? { reason: body.reason } : {}),
      ...(row.location !== undefined && row.location !== now.location ? { location: row.location, expected_location: now.location } : {}) };
  };
  if (!clashes.length) {
    sheet.body.append(el("p", { text: "Load the latest and your changes are put back on top of it, field by field." }));
    sheetActions(sheet, [{ text: "Load the latest and re-apply my changes", kind: "primary",
      onclick: event => resend(next(), event.currentTarget) }, discard]);
    return;
  }
  sheet.body.append(el("p", { text: "You both changed these. Choose which to keep:" }));
  clashes.forEach((clash, n) => {
    const name = `col-clash-${sheet.heading.id}-${n}`;
    const option = (which, value, checked) => el("label", { class: "col-choice" },
      el("input", { type: "radio", name, value: which, checked, onchange: () => { row[clash.key] = value; } }),
      el("span", { text: `${which === "mine" ? "Yours" : "Theirs"}: ${value === "" ? "(blank)" : value}` }));
    sheet.body.append(el("fieldset", { class: "col-clash" }, el("legend", {
      text: clash.key === "location" ? "Storage location" : COL_FIELD_WORDS[clash.key] }),
      option("mine", clash.mine, true), option("theirs", clash.theirs, false)));
  });
  sheetActions(sheet, [{ text: "Save with these choices", kind: "primary", onclick: event => resend(next(), event.currentTarget) }, discard]);
}
