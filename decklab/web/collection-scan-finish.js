/* Storage counts compare set, collector number and physical finish. A printing
 * can be identified while its foil treatment is still unknown. */
"use strict";

const COL_STACK_FINISH_CYCLE = ["", "nonfoil", "foil"];

function sectionStackFinishField(ctx) {
  if (ctx.audit?.mode !== "section") return null;
  ctx.stackFinish = el("select", {"aria-label": "Finish of this stack"},
    el("option", {value: "", text: "Mixed or unknown"}),
    Object.entries(COL_FINISH_WORDS).map(([value, words]) => el("option", {value, text: words})));
  ctx.stackFinish.value = "";
  ctx.stackFinishField = el("label", {class: "field"}, el("span", {text: "Finish of this stack"}), ctx.stackFinish);
  ctx.stackFinishSlot = el("div", {}, ctx.stackFinishField);
  const chip = ctx.stackFinishChip = el("button", {type: "button", class: "btn col-scan-stack-finish-chip",
    "aria-pressed": "false", "data-finish": "mixed"});
  const sync = ctx.syncStackFinishChip = () => {
    const value = ctx.stackFinish.value || "";
    const label = value ? COL_FINISH_WORDS[value] || value : "Mixed";
    chip.textContent = "Finish: " + label;
    chip.setAttribute("aria-pressed", String(Boolean(value)));
    chip.setAttribute("aria-label", "Finish of this stack: " + label + ". Tap to change.");
    colScanSetData(chip, "finish", value || "mixed");
    chip.disabled = Boolean(ctx.stackFinish.disabled);
  };
  chip.addEventListener("click", () => {
    if (chip.disabled) return;
    const current = ctx.stackFinish.value || "";
    const index = COL_STACK_FINISH_CYCLE.indexOf(current);
    ctx.stackFinish.value = COL_STACK_FINISH_CYCLE[(index + 1) % COL_STACK_FINISH_CYCLE.length];
    sync();
  });
  ctx.stackFinish.addEventListener("change", sync);
  sync();
  return ctx.stackFinishSlot;
}

/** A missing mark is common on camera. Only a positively identified star or dot is evidence. */
function colScanMarkedFinish(read) {
  if (!read || read.foil_conflict || (read.foil && read.nonfoil)) return "";
  if (read.foil === true) return "foil";
  if (read.nonfoil === true) return "nonfoil";
  return "";
}

function colScanObservedFinish(read, finishes, stackFinish = "") {
  if (!finishes?.length) return "";
  // The catalogue settles the treatment of an identified single-finish edition.
  // A noisy star or dot only matters when that edition actually offers a choice.
  if (finishes.length === 1) return Object.hasOwn(COL_FINISH_WORDS, finishes[0]) ? finishes[0] : "";
  if (read?.foil_conflict || (read?.foil && read?.nonfoil)) return "";
  const marked = colScanMarkedFinish(read);
  // A star can indicate foil or etched. Even a weak mark can flag a
  // contradiction, but only a verified mark can settle a choice of finishes.
  const compatible = marked === "foil" ? finishes.filter(f => f === "foil" || f === "etched") :
    marked === "nonfoil" ? finishes.filter(f => f === "nonfoil") : finishes;
  if (stackFinish && finishes.includes(stackFinish)) return compatible.includes(stackFinish) ? stackFinish : "";
  if (compatible.length === 1 && read?.finish_confirmed === true) return compatible[0];
  return "";
}

/** The verified glyph belongs to the edition identified in that image. */
function colScanFinishEdition(answer) {
  if (!answer.read?.finish_confirmed || !colScanMarkedFinish(answer.read) || colScanDisputed(answer)) return null;
  const strong = (answer.proposals || []).filter(colScanStrong);
  if (strong.length !== 1) return null;
  const [printing] = strong;
  return {name: printing.canonical_name || printing.name, set: printing.set, collector_number: printing.collector_number};
}

function colScanFinishForChoice(read, printing, stackFinish) {
  const edition = read?.finishEdition;
  if (read?.finish_confirmed && (edition?.name !== (printing.canonical_name || printing.name) ||
      edition?.set !== printing.set || edition?.collector_number !== printing.collector_number))
    read = {...read, finish_confirmed: false};
  return colScanObservedFinish(read, printing.finishes, stackFinish);
}

/** Only the catalogue row for this exact edition can fill missing scan metadata. */
async function colScanLookupFinishes(printing, signal) {
  const name = printing.canonical_name || printing.name;
  const answer = await api("/api/printings?name=" + encodeURIComponent(name), {wakeHop: false, signal});
  const row = answer.name === name && answer.printings?.find(p =>
    p.set === printing.set && p.collector_number === printing.collector_number);
  return [...new Set(row?.finishes || [])].filter(f => Object.hasOwn(COL_FINISH_WORDS, f));
}

/** Complete a known edition before counting or showing a finish question. */
async function colScanCompleteFinishes(answer, signal) {
  const exact = answer.proposals.filter(colScanStrong);
  if (colScanDisputed(answer) || exact.length !== 1 || exact[0].finishes?.length !== 0) return answer;
  const printing = exact[0];
  try {
    const finishes = await colScanLookupFinishes(printing, signal);
    if (finishes.length) return {...answer, proposals: answer.proposals.map(p => p === printing ? {...p, finishes} : p)};
  } catch (_) { /* The collector can retry the catalogue lookup from review. */ }
  return answer;
}

/** Apply catalogue, observed and collector-supplied evidence to this copy. */
function sectionScanFinishes(ctx, printings, read, stackFinish = ctx.stackFinish?.value || "") {
  if (!ctx.audit && (ctx.live?.active || read)) {
    // The catalogue's default finish is useful for manual entry. It says
    // nothing about which physical copy was just presented to the camera.
    return printings.map(p => {
      if (!Array.isArray(p.finishes)) return p;
      if (!p.finishes.length) return {...p, finish: "", owned: null};
      const finish = colScanFinishForChoice(read, p, ctx.defaults?.finish);
      return finish === p.finish ? p : {...p, finish, owned: null};
    });
  }
  if (ctx.audit?.mode !== "section") return printings;
  return printings.map(p => {
    const finishes = p.finishes?.filter(finish => Object.hasOwn(COL_FINISH_WORDS, finish)) || [];
    if (!finishes.length) {
      // A supplemental expected row has no catalog metadata. Offer its recorded
      // finish for explicit confirmation. Find by name gets full catalog choices.
      const recorded = (p.expectedFinishes || []).filter(finish => Object.hasOwn(COL_FINISH_WORDS, finish));
      return {...p, finish: "", finishes: recorded, recordedFinishesOnly: Boolean(recorded.length)};
    }
    const finish = colScanFinishForChoice(read, {...p, finishes}, stackFinish);
    return {...p, finishes, finish};
  });
}

/** The click chooses both the printing and the physical finish. One unresolved
 * photo still has only one place in the batch, however many buttons it offers. */
function sectionScanChoices(ctx, printings) {
  if (ctx.audit && ctx.audit.mode !== "section") return printings;
  return printings.flatMap(p => p.finish || p.how === "illustration" || (!ctx.audit && !Array.isArray(p.finishes)) ? [p] :
    (p.finishes || []).map(finish => ({...p, finish, explicitFinish: true})));
}

/** A physical finish can distinguish members of a fully read collector-line family. */
function colScanFinishCandidates(ctx, answer) {
  const read = answer.read, rows = answer.proposals || [];
  if (ctx.nameOnly || ctx.audit?.unlisted || colScanDisputed(answer) || answer.collector_conflict || read?.language_conflict ||
      answer.symbol_state === "unmarked" || read?.sets?.length !== 1 || read.numbers?.length !== 1) return [];
  const name = (read.name_exact && read.name) || colScanStampedName(answer);
  const exact = rows.filter(colScanStrong);
  if (!name || exact.length < 2 ||
      rows.some(p => (p.canonical_name || p.name) !== name || (!colScanStrong(p) && p.how !== "name")) ||
      answer.visual?.names?.some(other => other !== name)) return [];
  if (exact.some(p => !p.set || !p.collector_number || !Array.isArray(p.finishes) || !p.finishes.length ||
      p.finishes.some(f => !Object.hasOwn(COL_FINISH_WORDS, f)))) return [];
  if (new Set(exact.map(p => p.set + "/" + p.collector_number)).size !== exact.length) return [];
  const matchesLine = p => colScanMatchesPrintedDetail(p, "set", read.sets[0]) &&
    colScanMatchesPrintedDetail(p, "number", read.numbers[0]);
  if (!exact.some(matchesLine) || (!answer.stamp_check && !exact.every(matchesLine))) return [];
  if (!Object.keys(COL_FINISH_WORDS).some(f => exact.some(p => p.finishes.includes(f)) &&
      exact.some(p => !p.finishes.includes(f)))) return [];
  return exact.map(colScanProposal);
}

/** One manual answer belongs to one numbered copy. Shared finishes still require a printing. */
function colScanFinishFirst(ctx, entry, alternatives) {
  const family = entry?.finishCandidates;
  if (!family?.length) return alternatives;
  const select = colScanSelect(ctx, false, entry.proposals, entry, entry.source);
  const group = el("div", {class: "actions col-scan-finish-options col-scan-finish-choices", role: "group", "aria-label": "Finish of this copy"});
  const matching = el("div", {class: "col-scan-choices", role: "group", "aria-label": "Matching printings", hidden: true});
  const hint = el("p", {class: "sub", role: "status", hidden: true});
  const buttons = new Map();
  const choose = (p, finish, control, resolvedByFinish = false) => select({...p, finish, explicitFinish: true,
    owned: finish === p.finish ? p.owned : null}, control, resolvedByFinish);
  function syncPrompt(directOpen = false) {
    if (ctx.cameraReview?.entry === entry && ctx.cameraReview.panel)
      ctx.cameraReview.panel.dataset.prompt = !matching.hidden || directOpen ? "printing" : "finish";
  }
  function showChoices(finish, matches) {
    for (const [value, button] of buttons) button.setAttribute("aria-pressed", String(value === finish));
    hint.textContent = entry.stampCheck || "Choose the printing that matches this copy.";
    hint.hidden = false;
    matching.hidden = false;
    syncPrompt();
    clear(matching);
    const pick = p => {
      const choice = {...p, finish, explicitFinish: true};
      return el("button", {type: "button", class: "btn col-scan-pick",
        onclick: event => choose(p, finish, event.currentTarget)},
      colScanCandidateImage(p), el("span", {text: [colScanLabel(choice, ctx.audit?.mode), p.set_name].filter(Boolean).join(" · ")}));
    };
    matching.append(...matches.slice(0, COL_SCAN_CHOICES).map(pick));
    if (matches.length > COL_SCAN_CHOICES) matching.append(otherScanPrintings(
      () => el("div", {class: "col-scan-choices"}, matches.slice(COL_SCAN_CHOICES).map(pick)), "More matching printings…"));
  }
  for (const [finish, label] of Object.entries(COL_FINISH_WORDS)) {
    const matches = family.filter(p => p.finishes.includes(finish));
    if (!matches.length) continue;
    const button = el("button", {type: "button", class: "btn col-scan-pick", text: label, "aria-pressed": "false",
      onclick: event => {
        if (!colScanControlHere(ctx, event.currentTarget) || !ctx.unsure.includes(entry)) return;
        if (matches.length === 1) {
          choose(matches[0], finish, event.currentTarget, true);
          return;
        }
        colScanRecordFinishChoice(ctx, entry.source, false);
        updateScanCount(ctx);
        entry.chosenFinish = finish;
        showChoices(finish, matches);
        matching.querySelector("button")?.focus();
      }});
    group.append(button);
    buttons.set(finish, button);
  }
  if (entry.chosenFinish) showChoices(entry.chosenFinish, family.filter(p => p.finishes.includes(entry.chosenFinish)));
  const direct = el("details", {class: "col-scan-direct-printing"}, el("summary", {text: "Choose the printing directly"}),
    entry.stampCheck ? el("p", {class: "sub", text: entry.stampCheck}) : null, ...alternatives);
  direct.addEventListener("toggle", () => syncPrompt(direct.open));
  return [el("div", {class: "col-scan-finish-prompt"}, el("p", {class: "sub", text: "Which finish does this copy have?"}), group, hint, matching),
    direct];
}

function colScanCopyPrinting(row) {
  return {set: row.set, collector_number: row.collector_number, finish: row.finish};
}

// Manual quantities have no photograph. Keep a single entry for each origin and edition,
// including when a collector enters a very large count. Only quantities and editions leave the draft.
const colScanManualGroups = new WeakMap();

function colScanChangeManual(card, {manual, origin = "", printing}, delta) {
  const groups = colScanManualGroups.get(card) || [];
  // A printing-specific row supplies its own edition, including after a row-wide printing change.
  const edition = !card.set && printing?.set ? colScanCopyPrinting(printing) : null;
  const match = groups.find(g => g.manual === manual && g.origin === origin && colKey(g.printing || {}) === colKey(edition || {}));
  if (match) {
    if (match.quantity + delta < 0) return false;
    match.quantity += delta;
    if (!match.quantity) groups.splice(groups.indexOf(match), 1);
  } else {
    if (delta <= 0) return false;
    groups.push({manual, origin, printing: edition, quantity: delta});
    colScanManualGroups.set(card, groups);
  }
  return true;
}

function colScanManualOptions(ctx, card) {
  return (colScanManualGroups.get(card) || []).map(group => {
    const printing = ctx.nameOnly ? group.printing : colScanCopyPrinting(card);
    const detail = printing ? printing.set.toUpperCase() + " " + printing.collector_number + " · " +
      (COL_FINISH_WORDS[printing.finish] || "Finish unchecked") : "Printing unrecorded";
    const label = (group.manual === "duplicate" ? "Duplicate of " + group.origin : "Hand count") + " · " + detail;
    return {...group, source: "", printing, retry: null, label};
  });
}

/** A deck groups by name. Keep only the catalog finish codes for identified editions in this open audit. */
function colScanRememberFinishes(ctx, printing, finishes) {
  if (!ctx.nameOnly || !printing?.set || !printing.collector_number || !Array.isArray(finishes)) return;
  const supported = [...new Set(finishes.filter(f => Object.hasOwn(COL_FINISH_WORDS, f)))];
  if (supported.length) (ctx.deckFinishChoices ||= new Map()).set(colKey({...printing, finish: ""}), supported);
}

function colScanFinishOptions(ctx, card, printing) {
  if (!card || !printing || !Object.hasOwn(COL_FINISH_WORDS, printing.finish) || !ctx.pending.includes(card) ||
      !ctx.audit || ctx.audit.unlisted) return [];
  let finishes;
  if (ctx.nameOnly) {
    if (!card.printingSuggestions?.some(p => p.quantity > 0 && colKey(p) === colKey(printing))) return [];
    finishes = ctx.deckFinishChoices?.get(colKey({...printing, finish: ""}));
  } else if (ctx.audit.mode === "section" && colKey(card) === colKey(printing)) {
    finishes = card.choices?.find(p => p.set === card.set && p.collector_number === card.collector_number && !p.recordedFinishesOnly)?.finishes;
  }
  return finishes?.includes(printing.finish) ? finishes.filter(f => Object.hasOwn(COL_FINISH_WORDS, f)) : [];
}

function colScanStorageFinishSources(ctx, card) {
  const sources = [...(ctx.printingCaptures?.get(card) || [])];
  if (card.quantity > sources.length) sources.push("");
  return sources;
}

/** Change the treatment of this one observed copy without changing the count of physical cards. */
function colScanChangeOneFinish(ctx, card, printing, nextFinish, source = "", copy) {
  if ((ctx.sheet && (!colScanVisible(ctx) || ctx.sheet.body.hidden)) || printing?.finish === nextFinish ||
      !colScanFinishOptions(ctx, card, printing).includes(nextFinish)) return null;
  const corrected = {...colScanCopyPrinting(printing), finish: nextFinish};
  if (copy?.manual && !colScanManualOptions(ctx, card).some(group => group.manual === copy.manual &&
      group.origin === copy.origin && colKey(group.printing || {}) === colKey(printing))) return null;
  let destination = card;
  if (ctx.nameOnly) {
    const counted = card.printingSuggestions.find(p => colKey(p) === colKey(printing));
    const matching = [...(ctx.deckCaptures?.get(card) || [])].filter(([, p]) => p && colKey(p) === colKey(printing));
    if (source ? !matching.some(([label]) => label === source) : counted.quantity <= matching.length) return null;
    countDeckScanPrinting(card, printing, -1);
    countDeckScanPrinting(card, corrected, 1);
  } else {
    const sources = colScanStorageFinishSources(ctx, card);
    if (!source && !sources.includes("")) source = sources.find(label => label !== ctx.lastCapture?.source) || sources[0];
    if (!sources.includes(source)) return null;
    const other = colScanSame(ctx, {...card, finish: nextFinish});
    if (other && !Number.isSafeInteger(other.quantity + 1)) return null;
    const captures = ctx.printingCaptures?.get(card);
    captures?.delete(source);
    if (other) {
      destination = other;
      destination.quantity++;
      colScanAddChoices(destination, card.choices);
      if (!--card.quantity) ctx.pending.splice(ctx.pending.indexOf(card), 1);
    } else if (card.quantity === 1) card.finish = nextFinish;
    else {
      card.quantity--;
      destination = {...card, finish: nextFinish, quantity: 1, choices: []};
      colScanAddChoices(destination, card.choices);
      ctx.pending.splice(ctx.pending.indexOf(card) + 1, 0, destination);
    }
  }
  if (ctx.last === card && (ctx.finishCapture?.source === source || !ctx.pending.includes(card))) ctx.last = destination;
  if (copy?.manual) {
    colScanChangeManual(card, copy, -1);
    colScanChangeManual(destination, {...copy, printing: corrected}, 1);
    colScanDrawCopies(ctx);
  }
  colScanBindCapture(ctx, source, destination, corrected);
  return destination;
}
