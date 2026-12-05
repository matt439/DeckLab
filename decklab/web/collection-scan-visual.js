/* The optional printing check reuses only the latest eligible whole-card photo in the open sheet. */
"use strict";

function colScanClearPhoto(ctx) {
  ctx.printingRequest?.abort();
  ctx.reviewFrame = null;
  for (const panel of ctx.sheet.body.querySelectorAll(".col-scan-compare-photo")) panel.remove();
}

function colScanHoldPhoto(ctx, entry, photo, corners, previous = null) {
  if (photo) {
    colScanClearPhoto(ctx);
    if (entry && ctx.printingReview && colScanVisible(ctx)) ctx.reviewFrame = {entry, photo, corners};
  } else if (previous && ctx.reviewFrame?.entry === previous) {
    if (entry) ctx.reviewFrame.entry = entry;
    else colScanClearPhoto(ctx);
  }
}

/** Show both the printing and physical finish when a visual candidate is chosen. */
function colScanVisualFinishes(printings) {
  return printings.flatMap(p => (p.finishes || []).filter(f => Object.hasOwn(COL_FINISH_WORDS, f))
    .map(finish => ({...p, finish, explicitFinish: true})));
}

function colScanComparisonEvidence(p) {
  return [p.footer_match && "Collector text matches", p.image_match && "Printing details look similar"].filter(Boolean).join(" · ");
}

function colScanCompareChoices(ctx, entry, name) {
  return colScanComparePhoto(ctx, entry, name, hits =>
    colScanChoices(ctx, colScanVisualFinishes(hits), false, hits, entry));
}

/** A match ranks choices for an explicitly named card. Only clicking a choice records a copy. */
function colScanComparePhoto(ctx, entry, name, choices) {
  if (!entry || !name || ctx.reviewFrame?.entry !== entry) return null;
  const results = el("div", {});
  const status = el("p", {class: "sub", role: "status"});
  const button = el("button", {type: "button", class: "btn", text: "Compare printings with photo", onclick: async () => {
    if (!colScanControlHere(ctx, button) || !colScanVisible(ctx) || ctx.reviewFrame?.entry !== entry) return;
    ctx.printingRequest?.abort();
    const seq = ctx.seq, controller = new AbortController();
    ctx.printingRequest = controller;
    const current = () => !controller.signal.aborted && ctx.reviewFrame?.entry === entry && ctx.seq === seq
      && colScanVisible(ctx) && ctx.sheet.body.contains(button) && colScanRetryExists(ctx, entry);
    button.disabled = true;
    clear(results);
    status.textContent = "Comparing the set symbol and collector details…";
    try {
      const {photo, corners} = ctx.reviewFrame;
      const answer = await apiWrite("/api/collection/scan/printings", {space: ctx.space, name, photo,
        ...(ctx.audit ? {audit: true} : {}), ...(corners ? {corners} : {})}, "POST", {signal: controller.signal});
      if (!current()) return;
      if (answer?.ok !== true || answer.space !== ctx.space || answer.name !== name || !Array.isArray(answer.proposals)
          || answer.proposals.some(p => (p?.canonical_name || p?.name) !== name || !p.set || !p.collector_number ||
            !Array.isArray(p.finishes) || !p.finishes.some(f => Object.hasOwn(COL_FINISH_WORDS, f)))) {
        throw Error("The printing comparison could not be confirmed.");
      }
      status.textContent = answer.message || (answer.proposals.length ? "Check the printing and choose its finish."
        : "No matching reference pictures were available. Choose the printing manually.");
      button.textContent = answer.more_references ? "Compare more printing references" : "Compare printings with photo";
      if (answer.proposals.length) results.append(choices(answer.proposals));
    } catch (error) {
      if (current()) status.textContent = error.message || "The comparison failed. Choose the printing manually.";
    } finally {
      if (ctx.printingRequest === controller) ctx.printingRequest = null;
      button.disabled = false;
    }
  }});
  return el("div", {class: "col-scan-compare-photo"}, button, status, results);
}
