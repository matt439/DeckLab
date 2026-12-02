/* One packing checklist per collector. Only the freshly computed plan supplies physical tasks. */
"use strict";

const packChecklistWrites = new Map();

function packChecklistWritable(view) {
  return canPackCollection(view.space) && !view.checklist?.conflict && !view.checklist?.review;
}

function packChecklistSession(record) {
  if (!record) return null;
  if (record.space !== ownSpace() || !Number.isSafeInteger(record.revision) || record.revision < 0) {
    throw new Error("The packing checklist could not be read.");
  }
  return { revision: record.revision, stored: record.checklist, reviewRequired: record.review_required === true,
    queued: null, busy: false };
}

/** A resume always goes through a new preview. Discard old physical choices if anything changed. */
function packAcceptChecklistPlan(view, data, previousPlanKey = view.data?.plan_key) {
  const session = view.checklist;
  if (!session) return;
  const saved = session.resume;
  session.resume = null;
  if (saved && !session.reviewRequired && data.plan_key && data.plan_key === saved.plan_key) {
    view.restoredTicks = saved.ticks;
    view.buildKit = structuredClone(saved.kit || {});
    view.boxPrintings = {};
    for (const deck of data.decks) {
      const chosen = {};
      for (const row of saved.printings?.[deck.id] || []) {
        const option = deck.printing_choices?.[row.name]?.options.find(o =>
          o.set === row.set && o.collector_number === row.collector_number && o.finish === row.finish);
        if (option) (chosen[row.name] ||= []).push({ ...option, quantity: row.quantity });
      }
      view.boxPrintings[deck.id] = chosen;
    }
    session.resumed = true;
  } else if (saved || (data.plan_key && previousPlanKey && data.plan_key !== previousPlanKey
      && session.recipe === JSON.stringify(view.selected.map(packSelectedChoice)))) {
    view.restoredTicks = [];
    view.buildKit = {};
    view.boxPrintings = {};
    session.review = true;
  }
  session.recipe = JSON.stringify(view.selected.map(packSelectedChoice));
}

function packChecklistSnapshot(view) {
  if (!view.selected.length) return null;
  const decks = view.selected.map(packSelectedChoice);
  const kit = {};
  for (const deck of view.data.completion?.decks || []) {
    if (deck.kit?.editable && view.buildKit?.[deck.id]) kit[deck.id] = { ...view.buildKit[deck.id] };
  }
  const printings = packPrintingsBody(view, view.data);
  return { decks, plan_key: view.data.plan_key, ticks: packCheckedIds(view),
    ...(Object.keys(kit).length ? { kit } : {}), ...(Object.keys(printings).length ? { printings } : {}) };
}

/** Capture the actual settled choices now. A queued write can finish after leaving the route. */
function packSaveChecklist(view, clear = false) {
  const s = view.checklist, p = view.progress;
  if (!s) { p?.pending.clear(); return; }
  if (!p || !assemblyActive(view) || view.hash !== location.hash || !packChecklistWritable(view)
      || !view.data || view.previewing || (view.selected.length && !view.data.plan_key)) return;
  const checklist = clear ? null : packChecklistSnapshot(view);
  s.queued = { checklist, serial: p.serial };
  s.resumed = false;
  // One writer per page coalesces rapid edits. A second device must use the revision it read.
  return packFlushChecklist(view);
}

function packFlushChecklist(view) {
  const s = view.checklist;
  if (s.busy) return s.savingPromise;
  if (s.conflict || !s.queued || view.profile !== state.profile?.id || !canPackCollection(view.space)) return;
  const key = JSON.stringify([view.profile, view.space]);
  const saving = s.savingPromise = packWriteChecklistQueue(view);
  packChecklistWrites.set(key, saving);
  const settled = () => { if (packChecklistWrites.get(key) === saving) packChecklistWrites.delete(key); };
  saving.then(settled, settled);
  return saving;
}

async function packWriteChecklistQueue(view) {
  const s = view.checklist, p = view.progress;
  s.busy = p.busy = true;
  p.error = null;
  if (assemblyActive(view)) packProgress(view);
  try {
    while (s.queued && view.profile === state.profile?.id && canPackCollection(view.space)) {
      const current = s.queued;
      s.queued = null;
      try {
        const answer = await apiWrite("/api/assembly/checklist", { expect: s.revision, checklist: current.checklist });
        if (view.profile !== state.profile?.id || !canPackCollection(view.space)) return;
        if (answer.space !== ownSpace() || !Number.isSafeInteger(answer.revision) || answer.revision < s.revision) {
          throw new Error("The checklist save could not be confirmed.");
        }
        s.revision = answer.revision;
        s.stored = answer.checklist;
        for (const [id, edit] of p.pending) {
          if (edit.serial <= current.serial) p.pending.delete(id);
        }
      } catch (error) {
        s.queued ||= current;
        s.conflict = error.status === 409;
        p.error = error.message;
        break;
      }
    }
  } finally {
    s.busy = p.busy = false;
    if (assemblyActive(view)) packProgress(view);
  }
}

function packChecklistNotice(view) {
  const node = view.progressNote, s = view.checklist, p = view.progress;
  if (!node || !s || !p) return;
  const sameSaved = s.stored && JSON.stringify(s.stored.decks.map(packSelectedChoice)) === s.recipe;
  const status = s.conflict ? "conflict" : s.review ? "review" : p.error ? "error" : p.busy ? "saving"
    : s.resumed ? "resumed" : sameSaved ? "saved" : "";
  const key = JSON.stringify([status, p.error]);
  if (s.notice === key) return;
  s.notice = key;
  const hadActionFocus = document.activeElement !== node && node.contains(document.activeElement);
  clear(node);
  node.hidden = !status;
  if (!status) return;
  const words = { conflict: p.error || "The checklist changed on another device.",
    review: "The packing plan changed. Review the current choices and check the physical cards again.",
    error: "Your checklist hasn’t been saved. " + (p.error || ""), saving: "Saving checklist…",
    resumed: "Your saved packing checklist is open.", saved: "Packing checklist saved." };
  node.append(el("span", { class: "sub", text: words[status] }));
  const current = button => assemblyActive(view) && view.hash === location.hash && s.notice === key
    && node.contains(button) && button.isConnected && !view.previewing && !view.saving && !view.reviewing;
  const action = (label, run) => {
    const button = el("button", { type: "button", class: "btn btn-quiet", text: label,
      onclick: () => { if (current(button)) run(); } });
    node.append(button);
  };
  if (s.conflict) action("Reopen saved checklist", () => {
    if (location.hash === "#/assembly") route(); else location.hash = "#/assembly";
  });
  else if (s.review) action("Use updated checklist", () => {
    s.review = false;
    packSaveChecklist(view);
  });
  else if (p.error) action("Retry", () => packFlushChecklist(view));
  if (hadActionFocus) {
    const target = node.querySelector("button") || node;
    if (target === node) node.setAttribute("tabindex", "-1");
    target.focus({ preventScroll: true });
  }
}
