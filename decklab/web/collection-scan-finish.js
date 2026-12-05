/* Storage counts compare set, collector number and physical finish. A printing
 * can be identified while its foil treatment is still unknown. */
"use strict";

function sectionStackFinishField(ctx) {
  if (ctx.audit?.mode !== "section") return null;
  ctx.stackFinish = el("select", {"aria-label": "Finish of this stack"},
    el("option", {value: "", text: "Mixed or unknown — check each finish"}),
    Object.entries(COL_FINISH_WORDS).map(([value, words]) => el("option", {value, text: words})));
  ctx.stackFinish.value = "";
  ctx.stackFinishField = el("label", {class: "field"}, el("span", {text: "Finish of this stack"}), ctx.stackFinish);
  return ctx.stackFinishField;
}

/** Apply a stack choice only when supported. A star or a single possible finish
 * takes precedence. An expected row alone never establishes a treatment. */
function sectionScanFinishes(ctx, printings, read, stackFinish = ctx.stackFinish?.value || "") {
  if (ctx.audit?.mode !== "section") return printings;
  return printings.map(p => {
    const finishes = p.finishes?.filter(finish => Object.hasOwn(COL_FINISH_WORDS, finish)) || [];
    if (!finishes.length) {
      // A supplemental expected row has no catalog metadata. Offer its recorded
      // finish for explicit confirmation. Find by name gets full catalog choices.
      const recorded = (p.expectedFinishes || [p.finish]).filter(finish => Object.hasOwn(COL_FINISH_WORDS, finish));
      return {...p, finish: "", finishes: recorded};
    }
    let finish = "";
    if (finishes.length === 1) finish = finishes[0];
    else if (read?.foil && finishes.includes("foil")) finish = "foil";
    else if (finishes.includes(stackFinish)) finish = stackFinish;
    return {...p, finishes, finish};
  });
}

/** The click chooses both the printing and the physical finish. One unresolved
 * photo still has only one place in the batch, however many buttons it offers. */
function sectionScanChoices(ctx, printings) {
  if (ctx.audit?.mode !== "section") return printings;
  return printings.flatMap(p => p.finish || p.how === "illustration" ? [p] : (p.finishes || []).map(finish => ({...p, finish})));
}
