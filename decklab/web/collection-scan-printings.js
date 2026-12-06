/* Physical printing evidence and per-copy printing corrections during a card audit. */
"use strict";

/** Numbered captures are kept apart from quantities entered by hand. Each option removes one physical copy. */
function colScanDeckRemovalOptions(ctx, card) {
  const captures = ctx.deckCaptures?.get(card) || new Map();
  const retries = new Map((ctx.retryCopies?.get(card) || []).map(entry => [entry.source, entry]));
  const remaining = new Map((card.printingSuggestions || []).map(p => [colKey(p), {...p}]));
  const options = [];
  let withoutSource = card.quantity - captures.size;
  function option(source, printing, retry) {
    const detail = printing ? [printing.set.toUpperCase(), printing.collector_number].join(" ") +
      " · " + (COL_FINISH_WORDS[printing.finish] || "Finish unchecked")
      : [retry?.footer?.set, retry?.footer?.number].filter(Boolean).join(" ") || "Printing unrecorded";
    options.push({source, printing, retry, label: [source, detail].filter(Boolean).join(" · ")});
  }
  for (const [source, printing] of captures) {
    option(source, printing, retries.get(source));
    if (printing) {
      const group = remaining.get(colKey(printing));
      if (group) group.quantity--;
    }
  }
  for (const group of remaining.values()) {
    if (group.quantity > 0) { option("", group); withoutSource -= group.quantity; }
  }
  if (withoutSource > 0) option("", null);
  return options;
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
  function chooseCopy(options) {
    const picker = el("select", {"aria-label": `Copy of ${identity} to remove`},
      el("option", {value: "", text: "Choose a copy"}), options.map((o, i) => el("option", {value: String(i), text: o.label})));
    picker.value = "";
    const remove = el("button", {type: "button", class: "btn", text: "Remove selected copy", disabled: true,
      onclick: event => { if (picker.value !== "") removeCopies(event, false, options[Number(picker.value)]); }});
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
    clear(choice).append(picker, remove, el("button", {type: "button", class: "btn btn-quiet", text: "Cancel",
      onclick: () => { syncBulk(); one.focus(); }}));
    one.hidden = true; choice.hidden = false; picker.focus();
  }
  function removeCopies(event, all, selected) {
    const button = event.currentTarget, index = ctx.pending.indexOf(card);
    if (index < 0 || ctx.busy || !colScanHere(ctx) || !ctx.list.contains(button) ||
        (ctx.audit && !colScanControlHere(ctx, button)) || (all && (!more.open || card.quantity < 2))) return;
    const focused = document.activeElement === button, removed = all ? card.quantity : 1;
    if (ctx.nameOnly && !all) {
      if (!selected) {
        const options = colScanDeckRemovalOptions(ctx, card);
        const distinct = options.some(o => o.retry || colKey(o.printing || {}) !== colKey(options[0].printing || {}));
        if (options.length > 1 && distinct) return chooseCopy(options);
        selected = options.at(-1);
      }
      if (selected?.source && ctx.lastCapture?.source === selected.source) ctx.lastCapture = null;
      takeScanCard(ctx, card, selected?.printing, selected?.source);
    } else {
      colScanSetQuantity(card, card.quantity - removed, ctx);
      if (!card.quantity) ctx.pending.splice(index, 1);
      drawScanPending(ctx);
    }
    if (ctx.last === card) { ctx.last = null; clear(ctx.result); }
    const from = ctx.audit?.mode === "section" ? "this section count" : "this batch";
    const capture = selected?.source ? ` (${selected.source})` : "";
    ctx.correctionStatus.textContent = `Removed ${plural(removed, "copy", "copies")} of ${identity}${capture} from ${from}.`;
    ctx.correctionStatus.hidden = false;
    if (focused) {
      if (card.quantity) colScanFocusEditor(ctx, card, "remove");
      else ctx.counted.focus({preventScroll: true});
    }
  }
  const one = el("button", {type: "button", class: "btn", text: "Remove one copy",
    "aria-label": `Remove one copy of ${identity} from this batch`, "data-scan-editor": "remove",
    onclick: event => removeCopies(event, false)});
  const all = el("button", {type: "button", class: "btn btn-quiet", onclick: event => removeCopies(event, true)});
  const more = el("details", {class: "col-scan-more-actions"}, el("summary", {text: "More actions",
    "aria-label": `More actions for ${identity}`}), all);
  function syncBulk() {
    returnPhoto();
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
        colScanSetQuantity(card, count, ctx);
        if (ctx.nameOnly && ctx.last === card) { ctx.last = null; clear(ctx.result); }
        syncBulk();
      }
      qty.value = String(card.quantity); updateScanCount(ctx);
    }});
  return {qty, remove: [one, choice, more]};
}

function colScanStrong(printing) {
  return printing?.how === "name and number" || printing?.how === "art and number";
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

/** Evidence for one photo. A number-only match or a fallback nonfoil finish isn't an observation. */
function deckScanPrintingSuggestion(read, printings) {
  if (!read?.sets?.length || !read.numbers?.length) return null;
  // With a set on the card this confidence also covers a validated OCR spelling correction.
  const exact = printings.filter(colScanStrong);
  if (exact.length !== 1 || !read.numbers.includes(exact[0].collector_number)) return null;
  const { name, canonical_name, set, collector_number, finishes = [] } = exact[0];
  const finish = finishes.length === 1 ? finishes[0] : read.foil && finishes.includes("foil") ? "foil" : "";
  return {name: canonical_name || name, printing: {set, collector_number, finish}};
}

/** Retain only printing proposal metadata, never photo bytes or raw OCR lines. */
function colScanProposal(source) {
  const fields = ["name", "canonical_name", "set", "collector_number", "set_name", "finish", "language", "how", "owned", "printingSuggestion", "similar_art", "img_small", "expectedHere"];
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
  const suggestion = ctx.nameOnly && !answer.frame_conflict ? deckScanPrintingSuggestion(answer.read, printings) : null;
  const textChoices = ctx.nameOnly ? [...new Set(printings.map(p => p.canonical_name || p.name))].map(name =>
    suggestion && name === suggestion.name ? {name, printingSuggestion: suggestion.printing} : {name}) :
    sectionScanFinishes(ctx, colSectionPrintingChoices(ctx, printings, answer.read?.name), answer.read, stackFinish);
  let sure = ctx.nameOnly ? textChoices.length === 1 && printings.every(p => p.how === "name" || colScanStrong(p))
    && (printings.some(colScanStrong) || (answer.read?.name_exact && answer.read.name === textChoices[0].name))
    : colScanStrong(textChoices[0]) && textChoices.filter(colScanStrong).length === 1 &&
      (ctx.audit?.mode !== "section" || !answer.read || Boolean(deckScanPrintingSuggestion(answer.read, printings)));
  if (answer.frame_conflict) sure = false;
  const needsFinish = sure && ctx.audit?.mode === "section" && !textChoices[0]?.finish;
  const fromArt = sure ? [] : visualNames.filter(name => !(answer.read?.name_exact && name === answer.read.name))
    .map(name => ({name, how: "illustration"}));
  const textFirst = answer.read?.name_exact || printings.some(colScanStrong);
  const otherChoices = ctx.nameOnly ? textChoices.filter(p => !fromArt.some(v => v.name === p.name)) : textChoices;
  const candidates = textFirst ? [...otherChoices, ...fromArt] : [...fromArt, ...otherChoices];
  const proposals = candidates.slice(0, COL_SCAN_CHOICES).map(colScanProposal);
  if (needsFinish) sure = false;
  const message = answer.frame_conflict ? (answer.message || "The frames disagree. Check the captured card before counting this copy.")
    : needsFinish ? `Read ${colScanLabel(proposals[0])}. Choose its finish.`
    : ctx.nameOnly && proposals.length ? "Check which card this is." : answer.message || "The card couldn't be read.";
  return {printings, suggestion, candidates, proposals, sure, needsFinish, message};
}

/** Amend the latest deck copy's printing or retract just that copy for a name correction. */
function colScanCorrectName(ctx, card, proposal, source, printings, retry = null) {
  const seq = ctx.seq;
  source = retry?.source || source;
  let recorded = proposal.printingSuggestion;
  const current = control => seq === ctx.seq && ctx.last === card && ctx.pending.includes(card) &&
    colScanVisible(ctx) && colScanControlHere(ctx, control);
  const store = (set, number, finish) => {
    if (!set || !number || !Object.hasOwn(COL_FINISH_WORDS, finish)) return;
    countDeckScanPrinting(card, recorded, -1);
    recorded = {set, collector_number: number, finish};
    countDeckScanPrinting(card, recorded, 1);
    colScanBindCapture(ctx, source, card, recorded);
    colScanForgetCopy(ctx, retry);
    ctx.lastLabel = card.name + " · " + set.toUpperCase() + " " + number + " · " + COL_FINISH_WORDS[finish];
    drawScanPending(ctx);
    ctx.feedback?.result("confirmed", ctx.lastLabel);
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
        picked = await pickPrinting(card.name, {title: "Printing of this " + card.name, exact: true, wakeHop: false,
          current: recorded && {set: recorded.set, number: recorded.collector_number, finish: recorded.finish},
          onOpen: sheet => { picker = sheet; colSheets.add(sheet); }});
      } finally {
        ctx.picking = false;
        if (picker) colSheets.delete(picker);
      }
      if (!current(choose)) return;
      if (picked?.set) store(picked.set, picked.number, picked.finish);
      if (choose.isConnected && !picked?.set) choose.focus({preventScroll: true});
    }});
  const correct = el("button", { type: "button", class: "btn btn-quiet", text: "Correct this scan", onclick: event => {
    if (!current(event.currentTarget)) return;
    const fromCamera = Boolean(ctx.cameraReview?.panel);
    if (!fromCamera) ctx.live?.stop();
    const entry = {id: ++ctx.nextPhoto, source, proposals: [{name: card.name}], message: "Check this card's name."};
    if (retry) colScanHoldPhoto(ctx, entry, null, null, retry);
    colScanForgetCopy(ctx, retry);
    takeScanCard(ctx, card, recorded, source); ctx.last = null;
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
  const artChoice = p => {
    const label = p.set.toUpperCase() + " " + p.collector_number;
    const finishes = p.finishes.filter(f => Object.hasOwn(COL_FINISH_WORDS, f));
    return el("div", {class: "actions"}, colScanCandidateImage(p), el("strong", {text: label}),
      colScanComparisonEvidence(p),
      finishes.map(f => el("button", {type: "button", class: "btn", text: COL_FINISH_WORDS[f],
        "aria-label": label + " " + COL_FINISH_WORDS[f], onclick: event => {
          if (!current(event.currentTarget)) return;
          if (!ctx.cameraReview?.panel) ctx.live?.stop();
          store(p.set, p.collector_number, f);
        }})));
  };
  const compare = similar.length ? otherScanPrintings(() => el("div", {},
    el("p", {class: "sub", text: "Check the set and collector number, then choose the finish of this copy."}),
    similar.map(artChoice)), similar.every(p => p.similar_art) ? "Compare similar art" : "Check possible printings") : null;
  const edition = recorded && !recorded.finish && printings.find(p =>
    p.set === recorded.set && p.collector_number === recorded.collector_number && p.finishes?.length);
  const finishChoices = edition && el("div", {class: "actions"},
    edition.finishes.filter(f => Object.hasOwn(COL_FINISH_WORDS, f)).map(finish => el("button", {
      type: "button", class: "btn", text: COL_FINISH_WORDS[finish], onclick: event => {
        if (current(event.currentTarget)) store(edition.set, edition.collector_number, finish);
      }})));
  return el("div", {}, finishChoices, el("div", {class: "actions"}, choose, correct), compare,
    !recorded && colScanComparePhoto(ctx, retry, card.name, hits => el("div", {}, hits.map(artChoice))));
}

function colScanCandidateImage(p) {
  return p.img_small?.startsWith("/img/") ? el("img", {src: p.img_small, alt: "", width: 56, height: 78,
    loading: "lazy", decoding: "async"}) : null;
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

/** Buttons for printings: each adds its card (replacing the one just added, when instead), with choices (the
 * printings offered, these by default) as its pending row's printing choices. */
function colScanChoices(ctx, printings, instead, choices = printings, unsure = null, source = "") {
  const seq = ctx.seq, replaced = ctx.last;
  const options = sectionScanChoices(ctx, printings);
  const group = el("div", { class: "col-scan-choices", role: "group", "aria-label": ctx.nameOnly ? "Card names" : "Printings" }, options.map((p) =>
    el("button", { type: "button", class: "btn btn-quiet col-scan-pick", onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget) || (unsure ? !ctx.unsure.includes(unsure) : seq !== ctx.seq)) return;
      const focused = document.activeElement === event.currentTarget;
      if (!ctx.nameOnly && p.how === "illustration") {
        if (!unsure) return;
        ctx.resolving = unsure;
        ctx.name.value = p.name;
        findScanName(ctx, event.currentTarget, true);
        return;
      }
      if (instead && replaced) {
        if (ctx.last !== replaced || !ctx.pending.includes(replaced)) return;
      }
      const current = unsure ? ctx.currentUnsure === unsure : true;
      const selected = addScanCard(ctx, p, choices, instead ? replaced : null, unsure?.source || source);
      if (!selected) return;
      if (current) {ctx.last = selected; clear(ctx.result);}
      if (unsure) {
        ctx.unsure.splice(ctx.unsure.indexOf(unsure), 1);
        if (ctx.currentUnsure === unsure) ctx.currentUnsure = null;
        if (ctx.resolving === unsure) ctx.resolving = null;
        if (ctx.nameOnly) {
          const evidence = unsure.footer?.name === selected.name ? unsure.footer : null;
          const source = unsure.source || `Photo ${unsure.id}`;
          const retry = colScanTrackCopy(ctx, selected, p.printingSuggestion, source, evidence);
          colScanHoldPhoto(ctx, retry, null, null, unsure);
          if (current) {
            ctx.result.append(colScanCorrectName(ctx, selected, p, source, [], retry));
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
        ctx.feedback?.result("partial", "Counted " + label + " · " + check);
      } else {
        ctx.feedback?.result(ctx.audit ? "confirmed" : "added", label);
      }
      if (ctx.cameraReview?.entry === unsure) colScanLeaveCameraReview(ctx);
      else if (focused) (unsure && ctx.unsure.length ? ctx.checks : ctx.name).focus();
    } }, colScanCandidateImage(p), el("span", {}, [colScanLabel(p, ctx.audit?.mode), p.set_name, p.owned ? `${num(p.owned)} listed` : "",
      p.how === "illustration" ? "Suggested by artwork" : "", p.similar_art ? "Similar art · check set and number" : "",
      p.expectedHere ? "Recorded in this section" : "", colScanComparisonEvidence(p)]
      .filter(Boolean).join(" · ")))));
  if (ctx.reviewPhotos?.has(unsure) && !ctx.nameOnly) colScanHideRankedDuplicates(ctx, group, unsure, options);
  return group;
}
