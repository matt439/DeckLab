/* The finish bar presents checklist progress; only packMarkBuilt saves assembled lists. */
"use strict";

let packFinishSerial = 0;

/** A bar is owned by one rendered plan, outside the later-starting results containing block. */
function packClearBar(view) {
  view.bar?.node.remove();
  view.bar = null;
}

function packBuildBar(view) {
  const copies = el("strong", { class: "pack-copy-figure" });
  const meter = el("progress", { class: "pack-copy-meter", "aria-hidden": "true" });
  const cards = el("div", { class: "pack-copy-progress", "aria-hidden": "true" },
    copies, el("span", { class: "pack-copy-label", text: "card copies pulled" }), meter);
  const other = el("span", { class: "pack-other-progress", "aria-hidden": "true" });
  const spoken = el("span", { class: "pack-progress-long sr-only" });
  const state = el("span", { class: "pack-progress-state" });
  const progress = el("div", { class: "pack-progress" }, spoken, cards, other, state);
  const finish = view.finish;
  const action = finish?.button ? el("div", { class: "pack-finish-action" }, finish.button, finish.message) : null;
  if (finish && !finish.button) progress.append(finish.message);
  const bar = actionBar({ status: progress, actions: [action,
    el("button", { type: "button", class: "btn btn-quiet pack-clear", text: "Clear", "aria-label": "Clear ticks",
      title: "Clear ticks", onclick: () => packClearTicks(view) })] });
  bar.node.classList.add("pack-bar");
  bar.progress = { copies, meter, cards, other, spoken, state };
  return bar;
}

/** Ticks still being saved that finishing waits for: a token's never does, as tokens are optional. */
function packUnsavedTicks(view) {
  const optional = new Set((view.ticks || []).filter(t => t.optional).map(t => t.id));
  return [...(view.progress?.pending.keys() || [])].filter(id => !optional.has(id)).length;
}

/** Checklist progress that couldn't be read, or card or kit ticks that couldn't be saved. A failed save of
 * token ticks alone leaves its Retry beside the ticks, without holding the finish back. */
function packProgressFailed(view) {
  const p = view.progress;
  return Boolean(p?.error && (!p.pending.size || packUnsavedTicks(view)));
}

/** Same ordered completion messages as the checklist, with a current focus destination when blocked. */
function packFinishAdvice(view, cards) {
  const completion = view.data.completion, count = completion.decks.length;
  const advice = (text, target = null) => ({ text, target });
  if (view.saving) return advice("Marking built.");
  if (view.previewing) return advice("Updating the plan.");
  if (view.builtMessage) return advice(view.builtMessage);
  if (!count) return advice(completion.reason || "These lists are already marked built.");
  if (!completion.can_mark_built) return advice(completion.reason || "This plan can't be marked built yet.");
  if (view.finishError) return advice("Refresh the plan before trying again.", view.finish.error.querySelector("button"));
  if (view.checklist?.conflict) return advice("Reopen your saved checklist before marking these decks built.", view.progressNote.querySelector("button"));
  if (view.checklist?.review) return advice("Review the updated checklist before marking these decks built.", view.progressNote.querySelector("button"));
  if (packProgressFailed(view)) return advice("Save your checklist before marking these decks built.", view.progressNote.querySelector("button"));
  if (!view.progress?.loaded) return advice("Loading your checklist.");
  if ((view.checklist?.busy && !view.progress.pending.size) || packUnsavedTicks(view)) return advice("Saving your checklist.");
  if (cards.every(t => t.done)) return advice("Cards checked. Mark the assembled lists as built when you're ready.");
  return advice("Check off the remaining cards, then mark the assembled lists as built here.", cards.find(t => !t.done)?.node);
}

function packFinishCurrent(view, button) {
  return packSwitcherHere(view) && view.finish?.button === button && view.finish.data === view.data
    && button.isConnected && view.bar?.node.contains(button) && !document.querySelector("dialog[open]");
}

/** A blocked primary only reveals existing guidance. The original predicate/save path owns readiness. */
function packFinishClick(view, button) {
  if (!packFinishCurrent(view, button) || view.reviewing) return;
  if (packCanFinish(view)) { packMarkBuilt(view); return; }
  const advice = packFinishAdvice(view, (view.ticks || []).filter(t => t.tile));
  const target = advice.target;
  if (target && (view.ticks || []).some(t => t.tile && !t.done && t.node === target)) {
    packSwitcherRevealTask(view, target);
    return;
  }
  // Resolve Retry/Refresh fresh, without activating it. Loading/saving use the retained reason.
  const focus = target?.isConnected && view.root.contains(target) && !target.disabled ? target : view.finish.message;
  if (!packFinishCurrent(view, button) || !focus.isConnected) return;
  focus.focus({ preventScroll: true });
  focus.scrollIntoView({ block: "nearest" });
}

/** Update retained nodes, so saving never replaces a focused reason, primary, or meter.
 * ticks: those "All packed." needs, so never a token's. */
function packUpdateBar(view, ticks, cards, other) {
  const sum = list => list.reduce((total, tick) => total + tick.count, 0);
  const pulled = sum(cards.filter(t => t.done)), total = sum(cards), done = other.filter(t => t.done).length;
  const progress = view.bar.progress;
  progress.cards.hidden = !cards.length;
  progress.copies.textContent = cards.length ? `${pulled} / ${total}` : "";
  if (cards.length) {
    progress.meter.setAttribute("max", total);
    progress.meter.setAttribute("value", pulled);
  } else {
    progress.meter.removeAttribute("max"); progress.meter.removeAttribute("value");
  }
  progress.other.hidden = !other.length;
  progress.other.textContent = other.length ? `${done} of ${plural(other.length, "other step")}` : "";
  progress.spoken.textContent = [cards.length ? `Pulled ${pulled} of ${plural(total, "card")}` : null,
    other.length ? `${done} of ${plural(other.length, "other step")}` : null].filter(Boolean).join(" · ");
  const ready = Boolean(view.data?.ready);
  progress.state.textContent = ticks.length && ticks.every(t => t.done)
    ? (ready ? "All packed." : "Available cards checked.")
    : !view.ticks?.length ? "Nothing to tick in this plan." : "";
  packStepsProgress(view);
  if (!view.finish) return;
  view.finish.message.textContent = packFinishAdvice(view, cards).text;
  if (view.finish.button) {
    view.finish.button.disabled = false;
    view.finish.button.setAttribute("aria-disabled", String(!packCanFinish(view)));
    view.finish.button.textContent = view.saving ? "Marking built." : view.finish.label;
  }
}

/* Native <details> step disclosures with a live done checkmark badge (no auto-folding). */
function packInitSteps(view) {
  view.stepState = { data: null, records: [], saved: new Map(), disposed: false };
}

function packStepsHere(view) {
  return packSwitcherHere(view) && view.stepState && !view.stepState.disposed && view.stepState.data === view.data;
}

function packStepsStart(view, data) {
  const ctx = view.stepState;
  if (!ctx || ctx.disposed) return;
  ctx.saved = data ? new Map(ctx.records.map(step => [step.key, step.node.open])) : new Map();
  ctx.data = data;
  ctx.records = [];
}

function packRegisterStep(view, deck, kind, number, node) {
  const ctx = view.stepState;
  const key = JSON.stringify([deck.id, deck.version, kind]);
  const step = { key, data: view.data, deck, node, number,
    summary: node.querySelector("summary"), body: node.querySelector(".pack-step-body"),
    badge: node.querySelector(".pack-step-n"), spoken: node.querySelector(".pack-step-spoken"),
    done: false };
  node.open = ctx.saved.has(key) ? ctx.saved.get(key) : number !== null;
  ctx.records.push(step);
}

function packStepsProgress(view) {
  if (!packStepsHere(view)) return;
  for (const step of view.stepState.records) {
    if (!step.node.isConnected || !view.results.contains(step.node)) continue;
    const ticks = (view.ticks || []).filter(tick => step.body.contains(tick.node));
    const done = ticks.length > 0 && ticks.every(tick => tick.done);
    if (step.number !== null && !done && step.done && !step.node.open) step.node.open = true;
    step.done = done;
    step.node.classList.toggle("is-done", done);
    step.badge.textContent = done || step.number === null ? "" : String(step.number);
    step.spoken.textContent = `${step.number === null ? "Optional step" : `Step ${step.number}`}${done ? ", done" : ""}. `;
  }
}

function packExpandStep(view, target) {
  if (!packStepsHere(view)) return;
  const step = view.stepState.records.find(item => item.body.contains(target));
  if (step && step.node.isConnected && !step.node.open) step.node.open = true;
}

function packStepTargetShown(view, target) {
  const step = view.stepState?.records.find(item => item.body.contains(target));
  return !step || Boolean(step.node.isConnected && step.node.open);
}

function packDisposeSteps(view) {
  if (!view.stepState) return;
  view.stepState.disposed = true;
  view.stepState.records = [];
  view.stepState.saved.clear();
}
