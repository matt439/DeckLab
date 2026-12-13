/* Physical printing evidence and per-copy printing corrections during a card audit. */
"use strict";

const COL_SCAN_REFERENCE_MATCH = "collector detail and reference";

/** Apply a reviewed reduction to the selected captures and hand counts only. */
function colScanSetQuantity(card, count, ctx, removals) {
  const removed = card.quantity - count;
  if (removed <= 0) {
    if (removed < 0) colScanChangeManual(card, {manual: "typed", printing: ctx.nameOnly ? null : card}, -removed);
    card.quantity = count;
    return true;
  }
  const options = colScanReductionOptions(ctx, card);
  const same = (a, b) => a.source === b.source && a.manual === b.manual && a.origin === b.origin &&
    colKey(a.printing || {}) === colKey(b.printing || {});
  if (removals) {
    const available = [...options];
    let total = 0;
    for (const item of removals) {
      const i = available.findIndex(option => same(option, item));
      if (i < 0 || !Number.isSafeInteger(item.quantity) || item.quantity <= 0 || item.quantity > available[i].quantity) return false;
      total += item.quantity;
      available.splice(i, 1);
    }
    if (total !== removed) return false;
  } else {
    if (count > 0 && colScanDistinctCopies(options)) return false;
    removals = [];
    let left = removed;
    for (const option of options.reverse()) {
      const quantity = Math.min(left, option.quantity);
      removals.push({...option, quantity});
      left -= quantity;
      if (!left) break;
    }
    if (left) return false;
  }
  for (const option of removals) {
    const {source, printing, quantity} = option;
    if (source) {
      colScanDiscardCapture(ctx, source);
      ctx.feedback?.clearCounted?.(card, source);
      ctx.deckCaptures?.get(card)?.delete(source);
      ctx.printingCaptures?.get(card)?.delete(source);
      colScanForgetCopy(ctx, option.retry);
      if (ctx.finishCapture?.source === source) ctx.finishCapture = null;
      if (ctx.lastCapture?.source === source) ctx.lastCapture = null;
    }
    if (option.manual) colScanChangeManual(card, option, -quantity);
    if (ctx.nameOnly) countDeckScanPrinting(card, printing, -quantity);
  }
  card.quantity = count;
  if (!count) {
    ctx.feedback?.clearCounted?.(card);
    ctx.deckCaptures?.delete(card);
    ctx.printingCaptures?.delete(card);
    ctx.retryCopies?.delete(card);
  }
  return true;
}

function takeScanCard(ctx, card, printing, source) {
  ctx.feedback?.clearCounted?.(card, source);
  if (source) {
    ctx.deckCaptures?.get(card)?.delete(source);
    ctx.printingCaptures?.get(card)?.delete(source);
    colScanForgetCopy(ctx, ctx.retryCopies?.get(card)?.find(entry => entry.source === source));
  }
  card.quantity -= 1;
  if (ctx.finishCapture?.card === card && (ctx.finishCapture.source === source || !card.quantity)) ctx.finishCapture = null;
  countDeckScanPrinting(card, printing, -1);
  if (!card.quantity) ctx.pending.splice(ctx.pending.indexOf(card), 1);
  drawScanPending(ctx);
}

/** Identify numbered scans and unnumbered copies when correcting one physical card. */
function colScanReductionOptions(ctx, card) {
  const captures = ctx.nameOnly ? ctx.deckCaptures?.get(card) || [] :
    [...(ctx.printingCaptures?.get(card) || [])].map(source => [source, card]);
  const retries = new Map((ctx.retryCopies?.get(card) || []).map(entry => [entry.source, entry]));
  const options = [];
  function option(source, printing, quantity, retry) {
    const detail = printing ? [printing.set.toUpperCase(), printing.collector_number].join(" ") +
      " · " + (COL_FINISH_WORDS[printing.finish] || "Finish unchecked")
      : [retry?.footer?.set, retry?.footer?.number].filter(Boolean).join(" ") || "Printing unrecorded";
    options.push({source, printing, quantity, retry, label: [source, detail].filter(Boolean).join(" · ")});
  }
  for (const [source, printing] of captures) option(source, printing, 1, retries.get(source));
  options.push(...colScanManualOptions(ctx, card));
  const remaining = new Map((ctx.nameOnly ? card.printingSuggestions || [] : [card]).map(p => [colKey(p), {...p}]));
  let withoutSource = card.quantity;
  for (const entry of options) {
    withoutSource -= entry.quantity;
    const group = entry.printing && remaining.get(colKey(entry.printing));
    if (group) group.quantity -= entry.quantity;
  }
  for (const group of remaining.values()) {
    if (group.quantity > 0) { option("", group, group.quantity); withoutSource -= group.quantity; }
  }
  if (withoutSource > 0) option("", null, withoutSource);
  return options;
}

function colScanDistinctCopies(options) {
  const [first] = options;
  return options.length > 1 && options.some(o => o.retry || o.manual !== first.manual ||
    o.origin !== first.origin || colKey(o.printing || {}) !== colKey(first.printing || {}));
}

/** Choose a physical copy before changing its finish. The rest of the group keeps its count and printing. */
function colScanCountedFinish(ctx, card) {
  const editions = ctx.nameOnly ? card.printingSuggestions || [] : [card];
  const finishesFor = printing => printing ? colScanFinishOptions(ctx, card, printing).filter(f => f !== printing.finish) : [];
  if (!editions.some(printing => finishesFor(printing).length)) return null;
  const name = card.name;
  const identity = ctx.nameOnly ? name : colScanLabel(card, "section");
  const change = el("button", {type: "button", class: "btn", text: "Change one copy’s finish",
    "aria-label": `Change one copy’s finish for ${identity}`, "aria-expanded": "false", "data-scan-editor": "copy-finish"});
  const panel = el("fieldset", {class: "field", hidden: true});
  function close() {
    panel.hidden = true; clear(panel);
    change.setAttribute("aria-expanded", "false"); change.focus();
  }
  change.addEventListener("click", () => {
    if (!colScanControlHere(ctx, change)) return;
    if (!panel.hidden) { close(); return; }
    let copies = colScanReductionOptions(ctx, card).filter(copy => finishesFor(copy.printing).length);
    if (!ctx.nameOnly && copies.length > 1 && !colScanDistinctCopies(copies))
      copies = [copies.find(copy => copy.source !== ctx.lastCapture?.source) || copies[0]];
    if (!copies.length) return;
    const actions = el("div", {class: "actions"});
    function choose(copy) {
      clear(actions);
      for (const finish of finishesFor(copy?.printing)) {
        const button = el("button", {type: "button", class: "btn", text: COL_FINISH_WORDS[finish], onclick: () => {
          if (!colScanControlHere(ctx, button)) return;
          const displayedFinish = ctx.finishCapture?.printing.finish;
          const corrected = colScanChangeOneFinish(ctx, card, copy.printing, finish, copy.source, copy);
          if (!corrected) return;
          const edition = copy.printing.set.toUpperCase() + " " + copy.printing.collector_number;
          const displayed = ctx.finishCapture;
          if (displayed?.card === corrected && displayed.printing.finish !== displayedFinish) {
            const result = [displayed.source, name, edition, COL_FINISH_WORDS[finish]].join(" · ");
            ctx.feedback.result("confirmed", result, displayed.source, corrected, displayed.printing);
            colScanSay(ctx, "info", result);
          }
          drawScanPending(ctx);
          ctx.correctionStatus.textContent = [copy.source, name, edition,
            "One copy changed to " + COL_FINISH_WORDS[finish] + "."].filter(Boolean).join(" · ");
          ctx.correctionStatus.hidden = false;
          if (!ctx.editors.has(corrected) && !ctx.editors.has(card)) {
            ctx.pendingPage = Math.floor(ctx.pending.indexOf(corrected) / COL_SCAN_PAGE_SIZE);
            drawScanPending(ctx);
          }
          const row = ctx.editors.get(corrected) || ctx.editors.get(card);
          const target = row?.querySelector('[data-scan-editor="copy-finish"]') || row?.querySelector('[data-scan-editor="remove"]');
          (target || ctx.counted).focus();
        }});
        actions.append(button);
      }
    }
    clear(panel).append(el("legend", {text: "Finish of one copy"}));
    let picker;
    if (copies.length > 1) {
      picker = el("select", {"aria-label": `Which copy of ${name}?`}, el("option", {value: "", text: "Choose a copy"}),
        copies.map((copy, i) => el("option", {value: String(i), text: copy.label})));
      picker.value = "";
      picker.addEventListener("change", () => choose(picker.value === "" ? null : copies[Number(picker.value)]));
      panel.append(picker);
    } else {
      panel.append(el("span", {text: copies[0].label}));
      choose(copies[0]);
    }
    panel.append(actions, el("button", {type: "button", class: "btn btn-quiet", text: "Cancel", onclick: close}));
    panel.hidden = false; change.setAttribute("aria-expanded", "true");
    (picker || actions.querySelector("button")).focus();
  });
  return [change, panel];
}

/** "Other printings…": the shared printing picker (GET /api/cards/printings, counting the visitor's own space's
 * copies, which is the space scanned into); the printing and finish picked become the card's. */
async function colScanOther(ctx, card, trigger) {
  if (ctx.busy || ctx.picking || !colScanHere(ctx)) return;
  const focused = document.activeElement === trigger;
  const tray = ctx.cameraReview?.batchPanel;
  if (!tray) ctx.live?.stop();
  ctx.picking = true;
  let picker, picked;
  try {
    picked = await pickPrinting(card.name, { title: `${card.name}: printing`, exact: true, wakeHop: false, collectionPrintings: true,
      current: { set: card.set, number: card.collector_number, finish: card.finish },
      onOpen: (sheet) => { picker = sheet; colSheets.add(sheet); } });
  } finally {
    ctx.picking = false;
    if (picker) colSheets.delete(picker);
    // Backgrounding stops the camera and returns the row to the batch while its picker stays open.
    if (tray && !ctx.cameraReview && colScanVisible(ctx)) {
      colScanPhotoDisabled(ctx);
      drawScanFoot(ctx);
    }
  }
  // A basic land's "Any printing" isn't a printing to add; a card taken out meanwhile stays out.
  if (!colScanVisible(ctx) || !ctx.pending.includes(card)) return;
  if (picked?.set && Object.hasOwn(COL_FINISH_WORDS, picked.finish)) {
    const finish = picked.finish;
    const finishes = Array.isArray(picked.finish_choices) && picked.finish_choices.length ? picked.finish_choices : null;
    colScanSetPrinting(ctx, card, { name: card.name, set: picked.set, collector_number: picked.number,
      set_name: picked.set_name || "", finish, finishes, owned: picked.owned || 0,
      ...(picked.img_small ? {img_small: picked.img_small} : {}) }, true);
  }
  if (focused && colScanVisible(ctx)) colScanFocusEditor(ctx, ctx.pending.includes(card) ? card : colScanSame(ctx, card), "other");
}

function colScanPendingRemoval(ctx) {
  const removal = ctx.list.querySelector("[data-scan-removal]");
  if (!removal) return false;
  colScanSay(ctx, "warn", "Choose the copies to remove or cancel the quantity change first.");
  (removal.querySelector("select") || removal.querySelector("input"))?.focus();
  return true;
}

/** Corrections edit only this grouped count in the open batch. */
function colScanCountControls(ctx, card, identity) {
  const choice = el("div", {class: "actions", hidden: true});
  let photoPlace;
  function returnPhoto() {
    if (photoPlace?.photo.parentNode === choice) {
      if (photoPlace.marker.parentNode) photoPlace.marker.replaceWith(photoPlace.photo);
      else photoPlace.photo.remove();
    }
    photoPlace?.marker.remove();
    photoPlace = null;
  }
  function chooseCopies(options, removed) {
    const cancel = el("button", {type: "button", class: "btn btn-quiet", text: "Cancel",
      onclick: () => { syncBulk(); one.focus(); }});
    one.hidden = true; choice.hidden = false;
    choice.setAttribute("data-scan-removal", "");
    if (removed > 1) {
      const fields = colScanRemovalFields(options, removed, identity);
      const apply = el("button", {type: "button", class: "btn", text: "Remove selected copies", onclick: event => {
        if (!colScanControlHere(ctx, apply)) return;
        const selected = fields.read();
        if (selected) removeCopies(event, removed, selected);
      }});
      clear(choice).append(fields.element, apply, cancel);
      fields.element.querySelector("input").focus();
      return;
    }
    const picker = el("select", {"aria-label": `Copy of ${identity} to remove`},
      el("option", {value: "", text: "Choose a copy"}), options.map((o, i) => el("option", {value: String(i), text: o.label})));
    picker.value = "";
    const remove = el("button", {type: "button", class: "btn", text: "Remove selected copy", disabled: true,
      onclick: event => {
        if (picker.value !== "") removeCopies(event, 1, [{...options[Number(picker.value)], quantity: 1}]);
      }});
    picker.addEventListener("change", () => {
      returnPhoto();
      remove.disabled = picker.value === "";
      const entry = !remove.disabled && options[Number(picker.value)]?.retry;
      const photo = entry && colScanPhotoPreview(ctx, entry);
      if (photo) {
        const marker = document.createTextNode("");
        photo.parentNode?.insertBefore(marker, photo);
        photoPlace = {marker, photo};
        choice.append(photo);
      }
    });
    clear(choice).append(picker, remove, cancel);
    picker.focus();
  }
  function removeCopies(event, removed, selected) {
    const button = event.currentTarget, index = ctx.pending.indexOf(card);
    if (index < 0 || !ctx.list.contains(button) || !colScanControlHere(ctx, button) ||
        removed <= 0 || removed > card.quantity) return;
    const focused = document.activeElement === button;
    const count = card.quantity - removed;
    if (count && !selected) {
      const options = colScanReductionOptions(ctx, card);
      if (colScanDistinctCopies(options)) return chooseCopies(options, removed);
    }
    if (!colScanSetQuantity(card, count, ctx, selected)) return;
    if (!count) ctx.pending.splice(index, 1);
    drawScanPending(ctx);
    if (ctx.last === card) { ctx.last = null; clear(ctx.result); }
    const from = ctx.audit?.mode === "section" ? "this section count" : "this batch";
    const capture = selected?.length === 1 && selected[0].source ? ` (${selected[0].source})` : "";
    ctx.correctionStatus.textContent = `Removed ${plural(removed, "copy", "copies")} of ${identity}${capture} from ${from}.`;
    ctx.correctionStatus.hidden = false;
    if (focused) {
      if (card.quantity) colScanFocusEditor(ctx, card, "remove");
      else ctx.counted.focus({preventScroll: true});
    }
  }
  const one = el("button", {type: "button", class: "btn", text: "Remove one copy",
    "aria-label": `Remove one copy of ${identity} from this batch`, "data-scan-editor": "remove",
    onclick: event => removeCopies(event, 1)});
  const all = el("button", {type: "button", class: "btn btn-quiet", onclick: event => removeCopies(event, card.quantity)});
  const more = el("details", {class: "col-scan-more-actions"}, el("summary", {text: "More actions",
    "aria-label": `More actions for ${identity}`}), all);
  function syncBulk() {
    returnPhoto();
    choice.removeAttribute("data-scan-removal");
    choice.hidden = true; one.hidden = false;
    more.hidden = card.quantity < 2;
    if (more.hidden) more.open = false;
    all.textContent = `Remove all ${num(card.quantity)} copies`;
    all.setAttribute("aria-label", `Remove all ${num(card.quantity)} copies of ${identity} from this batch`);
  }
  syncBulk();
  const qty = el("input", {type: "number", class: "col-qty-input", inputmode: "numeric", min: 1,
    max: ctx.audit ? Number.MAX_SAFE_INTEGER : 999, step: 1, value: String(card.quantity), "aria-label": `Copies of ${identity}`,
    onchange: () => {
      if (!colScanControlHere(ctx, qty)) return;
      const count = Number(qty.value);
      if (colScanCount(ctx, count) && count !== card.quantity) {
        syncBulk();
        if (count < card.quantity) {
          const removed = card.quantity - count;
          qty.value = String(card.quantity);
          removeCopies({currentTarget: qty}, removed);
          return;
        }
        colScanSetQuantity(card, count, ctx);
      }
      qty.value = String(card.quantity); updateScanCount(ctx);
    }});
  return {qty, remove: [one, choice, more]};
}

function colScanStrong(printing) {
  return printing?.how === "name and number" || printing?.how === "art and number" ||
    printing?.how === COL_SCAN_REFERENCE_MATCH;
}

function colScanUnmarkedConflict(answer) {
  if (answer.symbol_state !== "unmarked") return "";
  const exact = (answer.proposals || []).filter(colScanStrong);
  if (exact.length !== 1) return "";
  const hit = exact[0], name = hit.canonical_name || hit.name;
  const possible = colScanUnmarkedRows(answer.unmarked_choices).filter(p => (p.canonical_name || p.name) === name);
  if (!possible.length || possible.some(p => p.set === hit.set && p.collector_number === hit.collector_number)) return "";
  return `The collector text suggests ${colScanEditionLabel(hit)}. The symbol area appears unmarked. Choose the printing.`;
}

function colScanFooterFilter(ctx, entry, name) {
  const first = entry?.footer?.name === name ? entry.footer : {};
  const frame = ctx.reviewPhotos?.get(entry);
  const later = frame?.name === name ? frame.answer?.matched_footer : null;
  const number = value => String(value || "").toLowerCase().replace(/^0+(?=\d)/, "");
  if ((first.set && later?.set && first.set.toLowerCase() !== later.set.toLowerCase()) ||
      (first.number && later?.number && number(first.number) !== number(later.number))) return "";
  return [(first.set || later?.set)?.toUpperCase(), first.number || later?.number].filter(Boolean).join(" ");
}

/** Rank partial text only among printings of the same card. It cannot establish the printing. */
function colScanRankFooter(printings, footer) {
  if (!footer?.name || !(footer.set || footer.number) ||
      !printings.every(p => p.set && (p.canonical_name || p.name) === footer.name)) return printings;
  const number = value => String(value || "").toLowerCase().replace(/^0+(?=\d)/, "");
  function rank(p) {
    if (colScanStrong(p)) return 0;
    const setMatch = footer.set && p.set.toLowerCase() === footer.set.toLowerCase();
    const numberMatch = footer.number && number(p.collector_number) === number(footer.number);
    if (setMatch && numberMatch) return 1;
    if (p.similar_art) return 2;
    if (setMatch || numberMatch) return 3;
    return 4;
  }
  return [...printings].sort((a, b) => rank(a) - rank(b));
}

/** Put this section's recorded editions within reach when reading a name did not settle its printing. */
function colSectionPrintingChoices(ctx, printings, name) {
  if (ctx.audit?.mode !== "section" || !name) return printings;
  const candidates = [...printings];
  for (const row of ctx.audit.rows || []) {
    if (row.manual || (row.canonical_name || row.name) !== name || !row.set || !row.collector_number) continue;
    const match = candidates.findIndex(p => p.set === row.set && p.collector_number === row.collector_number);
    if (match >= 0) {
      const p = candidates[match];
      candidates[match] = {...p, expectedHere: true, expectedFinishes: [...new Set([...(p.expectedFinishes || []), row.finish])]};
    } else candidates.push({name: row.name, canonical_name: name, set: row.set, collector_number: row.collector_number,
      finish: "", finishes: null, expectedHere: true, expectedFinishes: [row.finish], how: "name"});
  }
  const rank = p => colScanStrong(p) ? 0 : p.similar_art ? 1 : p.expectedHere ? 2 : 3;
  return candidates.sort((a, b) => rank(a) - rank(b));
}

/** Expected section printings for a single visual-only match, ready for 1-tap confirmation. */
function colScanExpectedArtPrintings(ctx, entry) {
  if (ctx.audit?.mode !== "section" || !entry?.proposals?.length) return [];
  if (!entry.proposals.every(p => p.how === "illustration")) return [];
  const names = [...new Set(entry.proposals.map(p => p.canonical_name || p.name).filter(Boolean))];
  if (names.length !== 1) return [];
  const [name] = names;
  const seen = new Set(), expected = [];
  for (const row of ctx.audit.rows || []) {
    if (row.manual || (row.canonical_name || row.name) !== name || !row.set || !row.collector_number) continue;
    const finish = Object.hasOwn(COL_FINISH_WORDS, row.finish) ? row.finish : "";
    if (!finish) continue;
    const key = [row.set, row.collector_number, finish].join("|");
    if (seen.has(key)) continue;
    seen.add(key);
    expected.push({name: row.name || name, canonical_name: name, set: row.set, collector_number: row.collector_number,
      finish, finishes: [finish], expectedHere: true, explicitFinish: true, recordedFinishesOnly: true});
  }
  return expected;
}

function colScanMatchesPrintedDetail(printing, key, value) {
  const values = key === "set" ? printing.footer_codes || [printing.set] : [printing.footer_number || printing.collector_number];
  return values.some(v => v.toLowerCase() === value.toLowerCase());
}

/** A unique edition can come from the footer or a partial footer confirmed against a printing reference. */
function deckScanPrintingSuggestion(read, printings) {
  const exact = printings.filter(colScanStrong);
  if (!read || exact.length !== 1) return null;
  const hit = exact[0], { name, canonical_name, set, collector_number, finishes = [] } = hit;
  if (hit.how === COL_SCAN_REFERENCE_MATCH) {
    if ((read.sets?.length || 0) + (read.numbers?.length || 0) !== 1) return null;
    const matches = read.sets?.length ? colScanMatchesPrintedDetail(hit, "set", read.sets[0])
      : colScanMatchesPrintedDetail(hit, "number", read.numbers[0]);
    if (!matches) return null;
  } else if (!read.sets?.length ||
      !read.numbers?.some(n => n === collector_number || colScanMatchesPrintedDetail(hit, "number", n))) return null;
  const finish = colScanObservedFinish(read, finishes);
  return {name: canonical_name || name, printing: {set, collector_number, finish}};
}

/** Retain only printing proposal metadata, never photo bytes or raw OCR lines. */
function colScanProposal(source) {
  const fields = ["name", "canonical_name", "set", "collector_number", "set_name", "finish", "language", "how", "owned", "printingSuggestion", "similar_art", "img_small", "expectedHere", "recordedFinishesOnly", "unmarked_candidate"];
  return {...Object.fromEntries(fields.filter(key => Object.hasOwn(source, key)).map(key => [key, source[key]])),
    finishes: Array.isArray(source.finishes) ? [...source.finishes] : null};
}

/** Keep earlier choices for the same physical copy alongside the retry's best matches. */
function colScanMergeChoices(latest, earlier) {
  const seen = new Set();
  return [...latest, ...earlier].filter(p => {
    const key = JSON.stringify([p.canonical_name || p.name, p.set, p.collector_number, p.finish]);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function colScanDisputed(answer) {
  return answer.frame_conflict || answer.name_conflict;
}

/** Stamped alternatives can leave the edition open after the art and footer identified the name. */
function colScanStampedName(answer) {
  if (!answer.stamp_check || colScanDisputed(answer) || answer.collector_conflict) return "";
  const printings = answer.proposals || [];
  const name = printings[0]?.canonical_name || printings[0]?.name;
  return name && printings.filter(colScanStrong).length > 1 &&
    printings.every(p => (p.canonical_name || p.name) === name) &&
    (!answer.read?.name || answer.read.name === name) &&
    (answer.visual?.names || []).every(n => n === name) ? name : "";
}

/** One answer: the one printing read with its name is added (the others offered instead); else the choices to
 * pick from (reprints sharing the number read are all "name and number", so none of them is certain). */
function colScanAssess(ctx, answer, stackFinish) {
  const printings = answer.proposals || [];
  const visualNames = [...new Set((answer.visual?.names || []).filter(name => typeof name === "string" && name))];
  if (ctx.nameOnly && answer.frame_conflict && answer.agreed_name &&
      printings.some(p => (p.canonical_name || p.name) === answer.agreed_name)) {
    const names = [{name: answer.agreed_name}];
    return {printings, candidates: names, proposals: names, suggestion: null, sure: true, needsFinish: false,
      message: answer.message};
  }
  // A deck counts names. Consider every proposed printing before bounding the choices shown.
  const unmarkedConflict = colScanUnmarkedConflict(answer);
  const observed = !colScanDisputed(answer) && !unmarkedConflict ? deckScanPrintingSuggestion(answer.read, printings) : null;
  const suggestion = ctx.nameOnly ? observed : null;
  if (suggestion) {
    const hit = printings.find(p => p.set === suggestion.printing.set && p.collector_number === suggestion.printing.collector_number);
    colScanRememberFinishes(ctx, suggestion.printing, hit?.finishes);
  }
  const textChoices = ctx.nameOnly ? [...new Set(printings.map(p => p.canonical_name || p.name))].map(name => {
    const hit = suggestion && name === suggestion.name
      ? printings.find(p => p.set === suggestion.printing.set && p.collector_number === suggestion.printing.collector_number && p.img_small) : null;
    const img_small = (hit || printings.find(p => (p.canonical_name || p.name) === name && p.img_small))?.img_small;
    return {name, ...(img_small ? {img_small} : {}), ...(suggestion && name === suggestion.name ? {printingSuggestion: suggestion.printing} : {})};
  }) :
    sectionScanFinishes(ctx, colSectionPrintingChoices(ctx, printings, answer.read?.name),
      answer.read?.finish_confirmed ? {...answer.read, finishEdition: colScanFinishEdition(answer)} : answer.read, stackFinish);
  let sure = ctx.nameOnly ? textChoices.length === 1 && printings.every(p => p.how === "name" || colScanStrong(p))
    && (printings.some(colScanStrong) || (answer.read?.name_exact && answer.read.name === textChoices[0].name))
    : !unmarkedConflict && colScanStrong(textChoices[0]) && textChoices.filter(colScanStrong).length === 1 &&
      (Boolean(observed) || (textChoices[0].how !== COL_SCAN_REFERENCE_MATCH &&
        (ctx.audit?.mode !== "section" || !answer.read)));
  if (colScanDisputed(answer)) sure = false;
  const needsFinish = sure && !textChoices[0]?.finish && (ctx.audit?.mode === "section" ||
    (!ctx.audit && Array.isArray(textChoices[0]?.finishes)));
  const knownName = (answer.read?.name_exact && answer.read.name) || colScanStampedName(answer);
  const fromArt = sure ? [] : visualNames.filter(name => name !== knownName)
    .map(name => ({name, how: "illustration"}));
  const textFirst = answer.read?.name_exact || printings.some(colScanStrong);
  const otherChoices = ctx.nameOnly ? textChoices.filter(p => !fromArt.some(v => v.name === p.name)) : textChoices;
  const candidates = textFirst ? [...otherChoices, ...fromArt] : [...fromArt, ...otherChoices];
  const proposals = candidates.slice(0, COL_SCAN_CHOICES).map(colScanProposal);
  if (needsFinish) sure = false;
  const finishCandidates = colScanFinishCandidates(ctx, answer);
  const message = finishCandidates.length ? "Choose finish for " + finishCandidates[0].name + "." :
    colScanDisputed(answer) ? (answer.message || "The frames disagree. Check the captured card before counting this copy.")
    : unmarkedConflict || (needsFinish ? `Read ${colScanLabel(proposals[0])}. Choose its finish.`
    : ctx.nameOnly && proposals.length ? "Check which card this is." : answer.message || "The card couldn't be read.");
  return {printings, suggestion, candidates, proposals, sure, needsFinish, message, finishCandidates};
}

/** Amend the latest deck copy's printing or retract just that copy for a name correction. */
function colScanCorrectName(ctx, card, proposal, source, printings, retry = null) {
  const seq = ctx.seq;
  source = retry?.source || source;
  let recorded = proposal.printingSuggestion;
  const numbered = ctx.deckCaptures?.get(card)?.has(source);
  const currentPrinting = () => numbered ? ctx.deckCaptures.get(card)?.get(source) : recorded;
  const current = control => seq === ctx.seq && ctx.last === card && ctx.pending.includes(card) &&
    (!numbered || ctx.deckCaptures.get(card)?.has(source)) && colScanVisible(ctx) && colScanControlHere(ctx, control);
  const store = (set, number, finish, finishes) => {
    if (!set || !number || !Object.hasOwn(COL_FINISH_WORDS, finish)) return;
    countDeckScanPrinting(card, currentPrinting(), -1);
    recorded = {set, collector_number: number, finish};
    colScanRememberFinishes(ctx, recorded, finishes);
    countDeckScanPrinting(card, recorded, 1);
    colScanBindCapture(ctx, source, card, recorded);
    ctx.live?.debug?.review(source, "printing", card, recorded);
    colScanForgetCopy(ctx, retry);
    ctx.lastLabel = card.name + " · " + set.toUpperCase() + " " + number + " · " + COL_FINISH_WORDS[finish];
    drawScanPending(ctx);
    ctx.feedback?.result("confirmed", ctx.lastLabel, source, card, recorded);
    colScanSay(ctx, "info", "Printing for this copy: " + ctx.lastLabel + ".");
    if (ctx.cameraReview?.entry === retry) colScanLeaveCameraReview(ctx);
  };
  const choose = el("button", {type: "button", class: "btn", text: "Choose printing", "aria-haspopup": "dialog",
    onclick: async () => {
      if (!current(choose)) return;
      if (!ctx.cameraReview?.panel) ctx.live?.stop();
      ctx.picking = true;
      let picker, picked;
      try {
        const observed = currentPrinting();
        picked = await pickPrinting(card.name, {title: "Printing of this " + card.name, exact: true, wakeHop: false, collectionPrintings: true,
          initialFilter: colScanFooterFilter(ctx, retry, card.name),
          current: observed && {set: observed.set, number: observed.collector_number, finish: observed.finish},
          onOpen: sheet => { picker = sheet; colSheets.add(sheet); }});
      } finally {
        ctx.picking = false;
        if (picker) colSheets.delete(picker);
      }
      if (!current(choose)) return;
      if (picked?.set) store(picked.set, picked.number, picked.finish, picked.finish_choices);
      if (choose.isConnected && !picked?.set) choose.focus({preventScroll: true});
    }});
  const correct = el("button", { type: "button", class: "btn btn-quiet", text: "Correct this scan", onclick: event => {
    if (!current(event.currentTarget)) return;
    if (!colScanCanReopenCheck(ctx)) {
      colScanSay(ctx, "warn", "Resolve another check before correcting this card's name.");
      return;
    }
    const fromCamera = Boolean(ctx.cameraReview?.panel);
    if (!fromCamera) ctx.live?.stop();
    const capture = retry?.capture || ctx.captures.get(source) || colScanAcceptCapture(ctx, source);
    const entry = {id: capture.id, capture, source, proposals: [{name: card.name}], message: "Check this card's name."};
    if (retry) colScanHoldPhoto(ctx, entry, null, null, retry);
    colScanForgetCopy(ctx, retry);
    ctx.live?.debug?.review(source, "reopened", card, currentPrinting());
    takeScanCard(ctx, card, currentPrinting(), source); ctx.last = null;
    colScanBindCapture(ctx, source, null, null);
    ctx.unsure.push(entry); ctx.currentUnsure = ctx.resolving = entry;
    colScanShowLiveRetry(ctx, entry);
    clear(ctx.result).append(colScanChoices(ctx, entry.proposals, false, entry.proposals, entry));
    drawScanUnsure(ctx); drawScanFoot(ctx);
    ctx.name.value = "";
    colScanSay(ctx, "info", "Type the name on this card or confirm the original name.");
    if (fromCamera) {
      colScanLeaveCameraReview(ctx, false);
      colScanOpenCameraReview(ctx, entry);
    } else ctx.name.focus();
  } });
  // A collector number without a set, and a reproduced footer on The List, can
  // still narrow the choices without supplying an observed edition.
  const observed = retry?.footer;
  const agrees = p => (observed?.set || observed?.number) &&
    (!observed.set || p.set.toUpperCase() === observed.set.toUpperCase()) &&
    (!observed.number || p.collector_number === observed.number);
  const similar = printings.filter(p => (p.similar_art || (!recorded && (colScanStrong(p) || agrees(p)))) && (p.canonical_name || p.name) === card.name &&
    p.finishes?.some(finish => Object.hasOwn(COL_FINISH_WORDS, finish))).slice(0, 2);
  const selectPhoto = (p, control) => {
    if (!current(control)) return;
    if (!ctx.cameraReview?.panel) ctx.live?.stop();
    store(p.set, p.collector_number, p.finish, p.finishes);
  };
  const artChoice = p => {
    const label = colScanEditionLabel(p);
    const finishes = p.finishes.filter(f => Object.hasOwn(COL_FINISH_WORDS, f));
    return el("div", {class: "actions"}, colScanCandidateImage(p), el("strong", {text: label}),
      colScanComparisonEvidence(p),
      finishes.map(f => el("button", {type: "button", class: "btn", text: COL_FINISH_WORDS[f],
        "aria-label": label + " " + COL_FINISH_WORDS[f], onclick: event => selectPhoto({...p, finish: f}, event.currentTarget)})));
  };
  const compare = similar.length ? otherScanPrintings(() => el("div", {},
    el("p", {class: "sub", text: "Check the set and collector number, then choose the finish of this copy."}),
    similar.map(artChoice)), similar.every(p => p.similar_art) ? "Compare similar art" : "Check possible printings") : null;
  const edition = recorded && !recorded.finish && printings.find(p =>
    p.set === recorded.set && p.collector_number === recorded.collector_number && p.finishes?.length);
  const finishChoices = edition && el("div", {class: "actions"},
    edition.finishes.filter(f => Object.hasOwn(COL_FINISH_WORDS, f)).map(finish => el("button", {
      type: "button", class: "btn", text: COL_FINISH_WORDS[finish], onclick: event => {
        if (current(event.currentTarget)) store(edition.set, edition.collector_number, finish, edition.finishes);
      }})));
  const cameraStrip = retry && !recorded && ctx.cameraReview?.entry === retry
    ? colScanCameraPrintings(ctx, retry, card.name, null, selectPhoto) : null;
  return el("div", {}, finishChoices, cameraStrip, el("div", {class: "actions"}, cameraStrip ? null : choose, correct), compare,
    !recorded && colScanComparePhoto(ctx, retry, card.name,
      (hits, unmarked) => unmarked ? colScanUnmarkedButtons(hits, selectPhoto) : el("div", {}, hits.map(artChoice)), printings));
}

function colScanCandidateImage(p) {
  if (!p?.img_small?.startsWith("/img/")) return null;
  const img = el("img", {src: p.img_small, alt: "", width: 56, height: 78, loading: "lazy", decoding: "async"});
  img.addEventListener("error", () => { img.hidden = true; }, {once: true});
  return img;
}

/** Keep broken or missing captured-photo previews from wrapping alt text across cramped lines. */
function colScanGuardPhotoThumb(photo, frame) {
  const img = photo?.querySelector?.("summary")?.querySelector?.("img");
  if (!img || img.dataset.photoGuarded) return;
  img.dataset.photoGuarded = "1";
  img.classList.add("col-scan-photo-thumb");
  const fallback = el("span", {class: "col-scan-photo-empty", "aria-hidden": "true", hidden: true});
  const showFallback = (permanent = true) => {
    if (permanent) {
      img.classList.remove("col-scan-photo-pending");
      img.hidden = true;
    } else {
      img.classList.add("col-scan-photo-pending");
      img.hidden = false;
    }
    if (!fallback.isConnected) img.parentNode?.insertBefore(fallback, img);
    fallback.hidden = false;
  };
  const showImage = () => {
    if (img.naturalWidth === 0) { showFallback(true); return; }
    img.classList.remove("col-scan-photo-pending");
    img.hidden = false;
    fallback.hidden = true;
  };
  const sync = () => {
    if (!frame?.photo || (img.complete && img.getAttribute("src") && img.naturalWidth === 0)) showFallback(true);
    else if (!img.getAttribute("src") || !img.complete) showFallback(false);
    else showImage();
  };
  img.addEventListener("error", () => showFallback(true));
  img.addEventListener("load", showImage);
  photo.addEventListener("toggle", sync);
  sync();
}

/** Start with this capture's candidates. The full paper catalogue extends the same swipeable row. */
function colScanCameraPrintings(ctx, entry, name, catalogue = null, savePrinting = null) {
  const review = ctx.cameraReview;
  const candidates = entry.proposals || entry.choices || [];
  const save = savePrinting || colScanSelect(ctx, false, candidates, entry, entry.source);
  const tiles = new Map();
  const editionKey = p => p.set + " " + p.collector_number;
  const strip = el("div", {class: "col-scan-printing-strip", role: "group", "aria-label": "Printings of " + name});
  const filter = el("input", {type: "search", "aria-label": "Filter printings by set or number",
    placeholder: "Filter by set or number", hidden: true});
  const note = el("span", {class: "sub", role: "status"});
  const reload = el("button", {type: "button", class: "btn btn-quiet", text: "Load all printings", hidden: true,
    onclick: event => { if (colScanControlHere(ctx, event.currentTarget)) load(); }});
  const finishes = el("div", {class: "col-scan-strip-finish", role: "group", "aria-label": "Choose finish", hidden: true});
  const browse = el("div", {class: "col-scan-printing-browser"}, strip, filter, note, reload);
  const root = el("div", {class: "col-scan-camera-printings"}, browse, finishes);
  const current = () => review === ctx.cameraReview && ctx.result.contains(root) && colScanHere(ctx) && location.hash === ctx.route;
  if (!ctx.nameOnly) {
    const compare = colScanCompareChoices(ctx, entry, name, catalogue || candidates);
    if (compare) {
      const panel = el("details", {}, el("summary", {text: "Compare with captured photo"}), compare);
      panel.addEventListener("toggle", () => {
        if (!panel.open || !current()) return;
        const frame = ctx.reviewPhotos?.get(entry);
        if (frame && (frame.name !== name || (!frame.answer && !frame.request && !frame.queued && !frame.error)))
          colScanQueueComparison(ctx, entry, name);
      });
      browse.append(panel);
    }
  }

  let pendingPrinting, loadingCatalogue = false;
  function showBrowse(button) {
    pendingPrinting = null;
    finishes.hidden = true;
    browse.hidden = false;
    const next = button || strip.querySelector("button:not([hidden])") || (reload.hidden ? review.panel.querySelector("h3") : reload);
    next?.focus({preventScroll: true});
  }
  function showFinishes(p, button) {
    pendingPrinting = p;
    const focus = finishes.hidden || finishes.contains(document.activeElement);
    const missingCatalogue = p.recordedFinishesOnly || !p.finishes.length;
    const waiting = loadingCatalogue && missingCatalogue;
    browse.hidden = true;
    const heading = waiting ? "Checking available finishes…" : p.finishes.length ? "Choose finish" : "Finishes unavailable";
    clear(finishes).append(el("strong", {text: colScanEditionLabel(p) + " · " + heading, role: "status"}),
      el("div", {class: "actions col-scan-finish-choices"}, p.finishes.map(finish => el("button", {type: "button", class: "btn", disabled: waiting,
        text: (p.recordedFinishesOnly ? "Confirm recorded finish · " : "") + COL_FINISH_WORDS[finish],
        onclick: event => {
          if (!waiting && current() && colScanControlHere(ctx, event.currentTarget))
            save({...p, finish, explicitFinish: true}, event.currentTarget);
        }}))),
      el("button", {type: "button", class: "btn btn-quiet", text: "Change printing", onclick: event => {
        if (current() && colScanControlHere(ctx, event.currentTarget)) showBrowse(button);
      }}));
    if (!waiting && missingCatalogue)
      finishes.append(el("button", {type: "button", class: "btn btn-quiet", text: "Retry finish lookup",
        onclick: event => { if (current() && colScanControlHere(ctx, event.currentTarget)) load(); }}));
    finishes.hidden = false;
    if (focus) finishes.querySelector("button:not(:disabled)")?.focus({preventScroll: true});
  }

  function choose(p, button, control) {
    if (!p || !current()) return;
    const finish = !p.recordedFinishesOnly && colScanFinishForChoice({...entry.footer, ...entry}, p,
      ctx.audit ? entry.stackFinish : ctx.defaults?.finish);
    if (finish && colScanControlHere(ctx, control)) save({...p, finish, explicitFinish: true}, control);
    else showFinishes(p, button);
  }

  function add(rows, fullCatalogue = false) {
    for (const row of rows) {
      if (!row.set || !row.collector_number || (row.canonical_name || row.name || name) !== name) continue;
      const key = editionKey(row), existing = tiles.get(key);
      const catalogued = !row.recordedFinishesOnly && (fullCatalogue || Boolean(row.finishes?.length));
      if (existing && !existing.printing.recordedFinishesOnly && !catalogued) continue;
      const supported = [...new Set(row.finishes || [])].filter(f => Object.hasOwn(COL_FINISH_WORDS, f));
      const allowed = supported.filter(f => !ctx.audit?.unlisted?.listed.has(colKey({...row, finish: f})));
      if (ctx.audit?.unlisted?.excluded.has(name) || (supported.length && !allowed.length)) {
        existing?.button.remove();
        tiles.delete(key);
        continue;
      }
      const p = {...existing?.printing, ...row, name, canonical_name: name, finishes: allowed,
        language: row.language || entry.language || "", set_name: row.set_name || existing?.printing.set_name || "",
        recordedFinishesOnly: !catalogued,
        img_small: row.img_small || existing?.printing.img_small};
      const button = existing?.button || el("button", {type: "button", class: "btn col-scan-printing-tile",
        onclick: event => {
          const tile = event.currentTarget;
          if (colScanControlHere(ctx, tile)) choose(tiles.get(key)?.printing, tile, tile);
        }});
      const label = colScanEditionLabel(p);
      button.setAttribute("aria-label", "Choose " + label);
      // Keep the original button in place as its picture and catalogue metadata arrive.
      clear(button).append(...[colScanCandidateImage(p), el("strong", {text: p.set.toUpperCase() + " " + p.collector_number}),
        p.set_name && p.set_name.toUpperCase() !== p.set.toUpperCase() ? el("small", {text: p.set_name}) : null].filter(Boolean));
      if (!existing) strip.append(button);
      tiles.set(key, {printing: p, label, button});
    }
    filter.hidden = tiles.size < 9;
  }
  function filterTiles() {
    const normalize = value => value.toLowerCase().replace(/\b0+(?=\d)/g, "");
    const words = normalize(filter.value).trim().split(/\s+/).filter(Boolean);
    let visible = 0;
    for (const {label, button} of tiles.values()) {
      button.hidden = !words.every(word => normalize(label).includes(word));
      if (!button.hidden) visible++;
    }
    strip.scrollLeft = 0;
    note.textContent = visible ? "" : "No matching printings.";
  }
  filter.addEventListener("input", filterTiles);

  async function load() {
    loadingCatalogue = true;
    reload.hidden = true;
    note.textContent = "Loading printings…";
    if (pendingPrinting) showFinishes(pendingPrinting, tiles.get(editionKey(pendingPrinting)).button);
    try {
      const answer = await api("/api/printings?name=" + encodeURIComponent(name), {wakeHop: false});
      if (!current()) return;
      if (answer.name !== name || !Array.isArray(answer.printings)) throw Error();
      add(answer.printings, true);
      if (filter.value) filterTiles();
      else note.textContent = tiles.size ? "" : "No paper printings available.";
    } catch (_) {
      if (current()) { note.textContent = "Couldn’t load all printings."; reload.hidden = false; }
    } finally {
      loadingCatalogue = false;
      if (pendingPrinting && current()) {
        const selected = tiles.get(editionKey(pendingPrinting));
        if (!selected) showBrowse();
        else if (pendingPrinting.recordedFinishesOnly || !pendingPrinting.finishes.length ||
            pendingPrinting.finishes.join() !== selected.printing.finishes.join()) {
          if (ctx.typed.hidden) choose(selected.printing, selected.button, finishes);
          else showFinishes(selected.printing, selected.button);
        }
      }
    }
  }
  const matched = ctx.reviewPhotos?.get(entry)?.answer?.proposals || [];
  add([...matched, ...candidates]);
  if (catalogue) add(catalogue, true);
  else load();
  return root;
}

/** Count or retract one photo's printing separately from the editable total for its card name. */
function countDeckScanPrinting(card, printing, change) {
  if (!printing) return;
  const suggestions = card.printingSuggestions || [];
  const match = suggestions.find(suggestion => suggestion.set === printing.set
    && suggestion.collector_number === printing.collector_number && suggestion.finish === printing.finish);
  if (match) {
    match.quantity += change;
    if (match.quantity === 0) suggestions.splice(suggestions.indexOf(match), 1);
  } else if (change > 0) {
    card.printingSuggestions = [...suggestions, {...printing, quantity: 1}];
  }
}

/** Apply a shortcut or catalogue selection to precisely the physical copy being reviewed. */
function colScanSelect(ctx, instead, choices, unsure, source) {
  const seq = ctx.seq, replaced = ctx.last;
  const originalFinish = replaced?.finish;
  return (p, control, resolvedByFinish = false) => {
    if (!colScanControlHere(ctx, control) || (unsure ? !ctx.unsure.includes(unsure) : seq !== ctx.seq)) return;
    const focused = document.activeElement === control;
    if (!ctx.nameOnly && p.how === "illustration") {
      if (!unsure) return;
      ctx.resolving = unsure;
      ctx.name.value = p.name;
      findScanName(ctx, control, true);
      return;
    }
    let replacement = instead ? replaced : null;
    if (replacement && !ctx.nameOnly && source) {
      replacement = ctx.pending.find(row => ctx.printingCaptures?.get(row)?.has(source));
      if (!replacement) return;
    }
    if (replacement && ((ctx.last !== replaced && ctx.last !== replacement) || !ctx.pending.includes(replacement))) return;
    const current = unsure ? ctx.currentUnsure === unsure : true;
    const picked = replacement && ctx.audit?.mode === "section" && replacement.finish !== originalFinish &&
      !p.explicitFinish && p.finishes?.includes(replacement.finish) ? {...p, finish: replacement.finish, explicitFinish: true} : p;
    const captureSource = unsure?.source || source || (ctx.nameOnly && unsure ? `Photo ${unsure.id}` : "");
    const selected = addScanCard(ctx, picked, choices, replacement, captureSource);
    if (!selected) return;
    if (unsure?.finishCandidates?.length) colScanRecordFinishChoice(ctx, unsure.source, resolvedByFinish);
    if (!captureSource && !unsure && !instead)
      colScanChangeManual(selected, {manual: "typed", printing: ctx.nameOnly ? p.printingSuggestion : selected}, 1);
    ctx.live?.debug?.review(captureSource, replacement ? "replaced" : "identified", selected, ctx.nameOnly ? p.printingSuggestion : selected);
    if (current) {ctx.last = selected; clear(ctx.result);}
    if (unsure) {
      ctx.unsure.splice(ctx.unsure.indexOf(unsure), 1);
      if (ctx.currentUnsure === unsure) ctx.currentUnsure = null;
      if (ctx.resolving === unsure) ctx.resolving = null;
      if (ctx.nameOnly) {
        const evidence = unsure.footer?.name === selected.name ? unsure.footer : null;
        const retry = colScanTrackCopy(ctx, selected, p.printingSuggestion, captureSource, evidence);
        if (retry && evidence && unsure.finishEdition) retry.finishEdition = unsure.finishEdition;
        if (retry && evidence && unsure.stampCheck) retry.stampCheck = unsure.stampCheck;
        if (retry && unsure.unmarkedChoices) {
          retry.unmarkedChoices = unsure.unmarkedChoices;
          retry.symbolState = unsure.symbolState;
        }
        colScanHoldPhoto(ctx, retry, null, null, unsure);
        if (current) {
          ctx.result.append(colScanCorrectName(ctx, selected, p, captureSource, [], retry));
          colScanShowLiveRetry(ctx, retry);
        }
        drawScanPending(ctx);
      } else colScanClearPhoto(ctx, unsure);
      drawScanUnsure(ctx); drawScanFoot(ctx);
    }
    const label = colScanLabel(selected, ctx.audit?.mode);
    colScanSay(ctx, "info", `${ctx.audit ? "Counted" : "Added"} ${label}.`);
    const printing = p.printingSuggestion;
    if (ctx.nameOnly && !printing?.finish) {
      const check = printing ? colPrinting(printing) + " · Choose the finish." : "Choose the printing and finish.";
      ctx.feedback?.result("partial", "Counted " + label + " · " + check, captureSource, selected);
    } else {
      ctx.feedback?.result(ctx.audit ? "confirmed" : "added", label, captureSource, selected,
        ctx.nameOnly ? printing : selected);
    }
    if (ctx.cameraReview?.entry === unsure) colScanLeaveCameraReview(ctx);
    else if (focused) (unsure && ctx.unsure.length ? ctx.checks : ctx.name).focus();
  };
}

function colScanChoices(ctx, printings, instead, choices = printings, unsure = null, source = "") {
  const select = colScanSelect(ctx, instead, choices, unsure, source);
  const options = sectionScanChoices(ctx, printings);
  const group = el("div", { class: "col-scan-choices", role: "group", "aria-label": ctx.nameOnly ? "Card names" : "Printings" }, options.map((p) =>
    el("button", { type: "button", class: "btn btn-quiet col-scan-pick", onclick: event => select(p, event.currentTarget) }, colScanCandidateImage(p), el("span", {}, [colScanLabel(p, ctx.audit?.mode), p.set_name, p.owned ? `${num(p.owned)} listed` : "",
      p.how === "illustration" ? "Suggested by artwork" : "", p.similar_art ? "Similar art · check set and number" : "",
      p.expectedHere ? "Recorded in this section" : "", colScanComparisonEvidence(p)]
      .filter(Boolean).join(" · ")))));
  if (ctx.reviewPhotos?.has(unsure) && !ctx.nameOnly) colScanHideRankedDuplicates(ctx, group, unsure, options);
  return group;
}

/** A short, directly selectable list, with the complete catalogue reachable before the first edition. */
function colScanReviewChoices(ctx, printings, instead, choices, unsure, source = "", before = []) {
  const draw = rows => colScanChoices(ctx, rows, instead, choices, unsure, source);
  const name = printings[0]?.canonical_name || printings[0]?.name || unsure?.footer?.name;
  const oneCard = !ctx.nameOnly && name && printings.every(p => p.set && (p.canonical_name || p.name) === name);
  if (!oneCard) {
    const visible = [...before, draw(printings.slice(0, COL_SCAN_CHOICES))];
    if (printings.length > COL_SCAN_CHOICES) visible.push(otherScanPrintings(() => draw(printings.slice(COL_SCAN_CHOICES)),
      ctx.nameOnly ? "Other card names…" : "Other printings…"));
    return visible;
  }
  const editions = new Set(printings.map(p => p.set + " " + p.collector_number));
  // A typed-name lookup already supplied its entire catalogue; keep a short result directly selectable.
  if (editions.size <= COL_SCAN_VISIBLE_EDITIONS && !unsure) return [...before, draw(printings)];
  const first = new Set([...editions].slice(0, COL_SCAN_VISIBLE_EDITIONS));
  const select = colScanSelect(ctx, instead, choices, unsure, source);
  const unlisted = ctx.audit?.unlisted;
  const eligible = row => !unlisted || (!unlisted.excluded.has(name) &&
    !unlisted.listed.has(colKey({set: row.set, collector_number: row.number, finish: row.finish})));
  const search = el("button", {type: "button", class: "btn col-scan-search-printings", text: "Search all printings", "aria-haspopup": "dialog",
    onclick: async () => {
      if (!colScanControlHere(ctx, search)) return;
      if (!ctx.cameraReview?.panel) ctx.live?.stop();
      const section = ctx.audit?.mode === "section";
      const recorded = instead ? (!ctx.nameOnly && source ?
        ctx.pending.find(row => ctx.printingCaptures?.get(row)?.has(source)) : ctx.last) : null;
      const stackFinish = section ? unsure?.stackFinish ?? ctx.stackFinish?.value : ctx.defaults?.finish;
      const preferred = unsure?.finish_confirmed ? (printing, finishes) => colScanFinishForChoice(unsure,
        {name, set: printing.set, collector_number: printing.number, finishes}, stackFinish)
        : colScanObservedFinish(unsure, Object.keys(COL_FINISH_WORDS), stackFinish);
      ctx.picking = true;
      let picker, picked;
      try {
        picked = await pickPrinting(name, {title: "Printings of " + name, exact: true, wakeHop: false, collectionPrintings: true,
          initialFilter: colScanFooterFilter(ctx, unsure, name), allowFinish: eligible,
          current: recorded && {set: recorded.set, number: recorded.collector_number, finish: recorded.finish},
          preferredFinish: preferred,
          onOpen: sheet => { picker = sheet; colSheets.add(sheet); }});
      } finally {
        ctx.picking = false;
        if (picker) colSheets.delete(picker);
      }
      if (!colScanControlHere(ctx, search)) return;
      if (!picked?.set || !picked.number || !Object.hasOwn(COL_FINISH_WORDS, picked.finish) || !eligible(picked)) {
        search.focus({preventScroll: true}); return;
      }
      const original = choices.find(p => p.set === picked.set && p.collector_number === picked.number);
      select({...original, name: original?.name || name, canonical_name: name, set: picked.set,
        collector_number: picked.number, set_name: picked.set_name || original?.set_name || "",
        finishes: picked.finish_choices, finish: picked.finish, explicitFinish: true, owned: picked.owned || 0,
        language: original?.language || unsure?.language || printings[0]?.language || ""}, search);
    }});
  const visible = [search, ...before, draw(printings.filter(p => first.has(p.set + " " + p.collector_number)))];
  if (editions.size > first.size) visible.push(otherScanPrintings(() =>
    draw(printings.filter(p => !first.has(p.set + " " + p.collector_number)))));
  return visible;
}

/** A grouped reduction keeps all observations until the collector accounts for every removed copy. */
function colScanRemovalFields(options, required, identity) {
  const element = el("fieldset", {class: "field"},
    el("legend", {text: `Choose ${plural(required, "copy", "copies")} of ${identity} to remove`}));
  const fields = options.map(option => {
    const label = `Copies to remove from ${option.label}`;
    const input = el("input", {type: "number", inputmode: "numeric", class: "col-qty-input",
      min: 0, max: option.quantity, step: 1, value: "0", "aria-label": label});
    element.append(el("label", {class: "col-map-count-row"}, el("span", {text: option.label}),
      el("small", {text: `${num(option.quantity)} counted`}), input));
    return {option, input};
  });
  const problem = el("p", {class: "box box-warn", role: "alert", hidden: true});
  element.append(problem);
  function invalid(input, message) {
    problem.textContent = message;
    problem.hidden = false;
    input.focus();
    return null;
  }
  return {element, read() {
    const removals = [];
    let total = 0;
    for (const {option, input} of fields) {
      const value = input.value.trim(), quantity = Number(value);
      if (!/^\d+$/.test(value) || !Number.isSafeInteger(quantity) || quantity > option.quantity)
        return invalid(input, `Enter a whole number from 0 to ${num(option.quantity)} for ${option.label}.`);
      if (quantity) removals.push({...option, quantity});
      total += quantity;
    }
    if (total !== required)
      return invalid(fields[0].input, `Choose exactly ${plural(required, "copy", "copies")} to remove. ${num(total)} selected.`);
    problem.hidden = true;
    return removals;
  }};
}

function colScanBatchThumb(card, offered, omitWhenEmpty = false) {
  const src = offered?.img_small || card.img_small;
  if (!src?.startsWith("/img/")) {
    return omitWhenEmpty ? null : el("span", {class: "col-scan-batch-thumb col-scan-batch-thumb-empty", "aria-hidden": "true"});
  }
  const box = el("span", {class: "col-scan-batch-thumb", "aria-hidden": "true"});
  const img = el("img", {src, alt: "", width: 40, height: 56, loading: "lazy", decoding: "async"});
  img.addEventListener("error", () => {
    if (omitWhenEmpty) box.remove();
    else { img.remove(); box.classList.add("col-scan-batch-thumb-empty"); }
  }, {once: true});
  box.append(img);
  return box;
}

function colScanBatchDetails(ctx, card, fields) {
  const details = el("details", {class: "col-scan-batch-more"}, el("summary", {text: "More details"}),
    el("div", {class: "col-scan-batch-more-fields"}, fields));
  if (ctx.openDetails?.has(card)) details.open = true;
  details.addEventListener("toggle", () => {
    const open = ctx.openDetails ||= new WeakSet();
    if (details.open) open.add(card); else open.delete(card);
  });
  return details;
}

/** Card-first batch row: thumbnail, bold identity, inline quantity/finish controls, and collapsible secondary fields. */
function colScanPendingRow(ctx, card, identity) {
  const {qty, remove} = colScanCountControls(ctx, card, identity);
  const [removeOne, removeChoice, removeMore] = remove;
  if (ctx.nameOnly) {
    const recorded = (card.printingSuggestions || []).map(p => `${p.quantity} × ${p.set.toUpperCase()} ${p.collector_number} · ${COL_FINISH_WORDS[p.finish] || "Finish unchecked"}`);
    const finishParts = colScanCountedFinish(ctx, card);
    return el("li", {class: "col-scan-line col-scan-batch-item"},
      colScanBatchThumb(card, null, true),
      el("div", {class: "col-scan-batch-main"},
        el("div", {class: "col-scan-batch-head"},
          el("div", {class: "col-scan-what"}, card.name,
            recorded.length ? el("small", {class: "col-held", text: recorded.join(" · ")}) : null,
            colScanEarlierRetries(ctx, card))),
        el("div", {class: "col-scan-batch-controls"}, qty, finishParts?.[0] || null, removeOne, removeMore),
        finishParts?.[1] || null, removeChoice));
  }
  if (!card.choices) card.choices = [];
  const offered = card.choices.find(c => c.set === card.set && c.collector_number === card.collector_number);
  const knownFinishes = offered?.finishes?.filter(value => Object.hasOwn(COL_FINISH_WORDS, value));
  const finishes = knownFinishes?.length ? knownFinishes : ctx.audit?.unlisted ? [card.finish] : Object.keys(COL_FINISH_WORDS);
  const finish = el("select", { "aria-label": `Finish of ${identity}`, "data-scan-editor": "finish",
    onchange: () => {
      if (!colScanControlHere(ctx, finish) || !finishes.includes(finish.value)) { finish.value = card.finish; return; }
      colScanEdit(ctx, card, { finish: finish.value });
    } },
    finishes.map(value => el("option", { value, text: COL_FINISH_WORDS[value] })));
  finish.value = card.finish;
  const condition = el("select", { "aria-label": `Condition of ${identity}`, "data-scan-editor": "condition",
    onchange: () => { if (colScanControlHere(ctx, condition)) colScanEdit(ctx, card, {condition: condition.value}); } },
    COL_CONDITIONS.map(([value, , text]) => el("option", { value, text })));
  condition.value = card.condition;
  // Language: as read off the card, else not recorded (blank, never assumed English).
  const languages = COL_LANGUAGES.some(([v]) => v === card.language) ? COL_LANGUAGES : [...COL_LANGUAGES, [card.language, card.language]];
  const language = el("select", { "aria-label": `Language of ${identity}`, "data-scan-editor": "language",
    onchange: () => { if (colScanControlHere(ctx, language)) colScanEdit(ctx, card, {language: language.value}); } },
    languages.map(([value, text]) => el("option", { value, text: value ? `${text} (${value})` : text })));
  language.value = card.language;
  const printing = colScanPrinting(ctx, card, identity);
  const other = ctx.audit?.unlisted ? null : el("button", { type: "button", class: "btn btn-quiet", text: "Other printings…",
    "aria-label": `Other printings of ${identity}`, "data-scan-editor": "other",
    onclick: event => { if (colScanControlHere(ctx, event.currentTarget)) colScanOther(ctx, card, event.currentTarget); } });
  const section = ctx.audit?.mode === "section";
  const finishParts = section ? colScanCountedFinish(ctx, card) : null;
  const setName = offered?.set_name && offered.set_name.toUpperCase() !== String(card.set).toUpperCase() ? offered.set_name : "";
  const metaText = [setName, !ctx.audit && card.condition, !ctx.audit && card.language?.toUpperCase()].filter(Boolean).join(" · ");
  const scope = "Printing for every copy in this row";
  const printingField = section ? el("div", {class: "field", role: "group", "aria-label": scope},
    el("span", {class: "sub", text: scope}), el("div", {class: "actions"}, printing, other))
    : el("div", {class: "field"}, el("span", {text: "Printing"}), el("div", {class: "actions"}, printing, other));
  const moreFields = ctx.audit ? [printingField] : [printingField,
    el("label", {class: "field"}, el("span", {text: "Condition"}), condition),
    el("label", {class: "field"}, el("span", {text: "Language"}), language)];
  return el("li", {class: "col-scan-line col-scan-batch-item"},
    colScanBatchThumb(card, offered),
    el("div", {class: "col-scan-batch-main"},
      el("div", {class: "col-scan-batch-head"},
        el("span", {class: "col-scan-what", text: section ? colScanLabel(card, "section") :
          `${card.name} (${String(card.set).toUpperCase()} ${card.collector_number})`}),
        metaText ? el("small", {class: "sub col-scan-batch-meta", text: metaText}) : null),
      el("div", {class: "col-scan-batch-controls"}, qty, section ? (finishParts?.[0] || null) : finish, removeOne, removeMore),
      finishParts?.[1] || null, removeChoice,
      colScanBatchDetails(ctx, card, moreFields)));
}
