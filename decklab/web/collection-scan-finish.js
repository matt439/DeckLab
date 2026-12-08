/* Storage counts compare set, collector number and physical finish. A printing
 * can be identified while its foil treatment is still unknown. */
"use strict";

function sectionStackFinishField(ctx) {
  if (ctx.audit?.mode !== "section") return null;
  ctx.stackFinish = el("select", {"aria-label": "Finish of this stack"},
    el("option", {value: "", text: "Mixed or unknown"}),
    Object.entries(COL_FINISH_WORDS).map(([value, words]) => el("option", {value, text: words})));
  ctx.stackFinish.value = "";
  ctx.stackFinishField = el("label", {class: "field"}, el("span", {text: "Finish of this stack"}), ctx.stackFinish);
  ctx.stackFinishSlot = el("div", {}, ctx.stackFinishField);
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
  if (read?.foil_conflict || (read?.foil && read?.nonfoil)) return "";
  const marked = colScanMarkedFinish(read);
  // A star marks a premium treatment. It cannot distinguish foil from etched.
  const compatible = marked === "foil" ? finishes.filter(f => f === "foil" || f === "etched") :
    marked === "nonfoil" ? finishes.filter(f => f === "nonfoil") : finishes;
  if (compatible.length === 1) return compatible[0];
  return compatible.includes(stackFinish) ? stackFinish : "";
}

/** Apply a stack choice only when supported. A printed mark or a single possible
 * finish takes precedence. An expected row alone never establishes a treatment. */
function sectionScanFinishes(ctx, printings, read, stackFinish = ctx.stackFinish?.value || "") {
  if (!ctx.audit && (read?.foil || read?.nonfoil || read?.foil_conflict)) {
    // The retry may have supplied the edition while an earlier frame supplied the mark.
    return printings.map(p => {
      if (!p.finishes?.length) return p;
      const finish = colScanObservedFinish(read, p.finishes, ctx.defaults?.finish);
      return finish === p.finish ? p : {...p, finish, owned: null};
    });
  }
  if (ctx.audit?.mode !== "section") return printings;
  return printings.map(p => {
    const finishes = p.finishes?.filter(finish => Object.hasOwn(COL_FINISH_WORDS, finish)) || [];
    if (!finishes.length) {
      // A supplemental expected row has no catalog metadata. Offer its recorded
      // finish for explicit confirmation. Find by name gets full catalog choices.
      const recorded = (p.expectedFinishes || [p.finish]).filter(finish => Object.hasOwn(COL_FINISH_WORDS, finish));
      return {...p, finish: "", finishes: recorded, recordedFinishesOnly: true};
    }
    const finish = colScanObservedFinish(read, finishes, stackFinish);
    return {...p, finishes, finish};
  });
}

/** The click chooses both the printing and the physical finish. One unresolved
 * photo still has only one place in the batch, however many buttons it offers. */
function sectionScanChoices(ctx, printings) {
  if (ctx.audit && ctx.audit.mode !== "section") return printings;
  return printings.flatMap(p => p.finish || p.how === "illustration" || (!ctx.audit && !p.finishes?.length) ? [p] :
    (p.finishes || []).map(finish => ({...p, finish, explicitFinish: true})));
}

function colScanCopyPrinting(row) {
  return {set: row.set, collector_number: row.collector_number, finish: row.finish};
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
  const sources = [...(ctx.storageCaptures?.get(card) || [])];
  if (card.quantity > sources.length) sources.push("");
  return sources;
}

/** Change the treatment of this one observed copy without changing the count of physical cards. */
function colScanChangeOneFinish(ctx, card, printing, nextFinish, source = "") {
  if ((ctx.sheet && (!colScanVisible(ctx) || ctx.sheet.body.hidden)) || printing?.finish === nextFinish ||
      !colScanFinishOptions(ctx, card, printing).includes(nextFinish)) return null;
  const corrected = {...colScanCopyPrinting(printing), finish: nextFinish};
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
    const captures = ctx.storageCaptures?.get(card);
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
  // A manual duplicate moved to a different finish. The numbered camera copy keeps its finish.
  const stepper = ctx.copyStepper;
  if (!source && stepper?.card === card && stepper.copies > 1 && colKey(stepper.printing || {}) === colKey(printing)) {
    stepper.copies--;
    colScanDrawCopies(ctx);
  }
  colScanBindCapture(ctx, source, destination, corrected);
  return destination;
}
