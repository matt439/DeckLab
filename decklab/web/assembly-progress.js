/* Physical task checks in the collector's current packing checklist. */
"use strict";

let packingProgressView = null;

function packProgressOwner(view) {
  return Boolean(view.profile && view.profile === state.profile?.id && view.progress?.profile === view.profile);
}

/** Renames reset physical confirmations, including a title-only change or a return to an old id.
 * Keep zero-generation task ids unchanged; only the relevant donor affects a transfer task. */
function packTaskPlace(view, where, task) {
  const participant = (view.data?.decks || []).find(item => `${item.id}:${item.version}` === where);
  const version = participant?.rename_version || 0;
  const donor = task.startsWith("move|") ? task.slice(task.lastIndexOf("|") + 1) : null;
  const donorVersion = donor ? view.data?.rename_versions?.[donor] || 0 : 0;
  const assembly = participant?.assembly_key || "";
  const donorAssembly = donor ? view.data?.assembly_keys?.[donor] || "" : "";
  if (assembly || donorAssembly) return [where, version, donorVersion, assembly, donorAssembly];
  return version || donorVersion ? [where, version, donorVersion] : where;
}

function packCheckedIds(view) {
  return [...new Set((view.ticks || []).filter(tick => tick.done).map(tick => tick.id))];
}

function wirePackTicks(view) {
  if (!view.progress) {
    packingProgressView = view;
    view.progress = { profile: view.profile, loaded: true, busy: false, error: null,
      pending: new Map(), serial: 0, edits: new Map() };
  }
  const checked = new Set(view.restoredTicks ?? packCheckedIds(view));
  view.restoredTicks = null;
  view.ticks = Array.from(view.results.querySelectorAll("[data-pack-tick]")).map(node => {
    const deck = node.closest("[data-pack-deck]");
    const count = Number(node.getAttribute("data-pack-count")) || 1;
    const task = node.getAttribute("data-pack-tick");
    const where = packTaskPlace(view, deck?.getAttribute("data-pack-deck") || "plan", task);
    const id = JSON.stringify([where, task, count, node.getAttribute("data-pack-context") || ""]);
    // tile: a required card task. optional: a token's tick, which looks the same (pictured) but
    // nothing that counts or waits for card tasks ever reads it as one.
    const classes = (node.getAttribute("class") || "").split(" ");
    const optional = classes.includes("pack-tick-optional");
    const tile = classes.includes("pack-tick") ? node.closest(".card-tile") : null;
    const pictured = tile || (optional ? node.closest(".card-tile") : null);
    const tick = { id, node, tile, pictured, optional, count, done: false };
    tick.set = done => {
      tick.done = done;
      if (pictured) {
        node.setAttribute("aria-pressed", String(done));
        pictured.classList.toggle("is-ticked", done);
      } else node.checked = done;
    };
    node.addEventListener(pictured ? "click" : "change", () => {
      if (!packTickEditable(view) || !node.isConnected || !view.results.contains(node)) {
        tick.set(tick.done);
        return;
      }
      packQueueTicks(view, [{ id, done: pictured ? !tick.done : Boolean(node.checked) }]);
    });
    tick.set(checked.has(id));
    return tick;
  });
  view.progress.scope = JSON.stringify(view.ticks.map(t => t.id).sort());
  packProgress(view);
}

function packTickEditable(view) {
  return assemblyActive(view) && view.hash === location.hash && packProgressOwner(view) && packChecklistWritable(view)
    && !view.saving && !view.reviewing && !view.previewing && !view.builtMessage;
}

function packTickControls(view) {
  const editable = packTickEditable(view);
  const ticks = view.ticks || [];
  for (const tick of ticks) tick.node.disabled = !editable;
  const clearButton = view.bar?.node.querySelector(".pack-clear");
  if (clearButton) clearButton.disabled = !editable || !ticks.some(tick => tick.done);
}

function packQueueTicks(view, changes) {
  if (!packTickEditable(view)) return;
  const p = view.progress;
  const changed = new Map(changes.map(({ id, done }) => [id, done]));
  for (const tick of view.ticks) {
    if (!changed.has(tick.id)) continue;
    tick.set(changed.get(tick.id));
    p.pending.set(tick.id, { serial: ++p.serial });
    p.edits.set(tick.id, p.serial);
  }
  packSaveChecklist(view);
  packProgress(view);
}

/** Undo a clear on the same plan while preserving subsequent individual edits. */
function packClearTicks(view) {
  if (!packTickEditable(view)) return;
  const were = packCheckedIds(view);
  if (!were.length) return;
  const progress = view.progress, scope = progress.scope, plan = view.data;
  packQueueTicks(view, were.map(id => ({ id, done: false })));
  const cleared = new Map(were.map(id => [id, progress.edits.get(id)]));
  showToast(`Cleared ${plural(were.length, "tick")}.`, { undo: () => {
    if (!packTickEditable(view) || view.data !== plan || progress.scope !== scope) return;
    const unchanged = were.filter(id => progress.edits.get(id) === cleared.get(id));
    if (unchanged.length) packQueueTicks(view, unchanged.map(id => ({ id, done: true })));
  } });
}

/** One named deck/list's card actions. Kit and token checkboxes keep their own checks. */
function packBulkControl(view, deck) {
  const ver = packVersionLabel(deck.version);
  const button = el("button", { type: "button", class: "btn pack-bulk-tick", text: "Tick all card checks",
    disabled: true, "aria-label": `${deck.title}${ver ? ` (${ver})` : ""}: tick all card checks` });
  const note = el("p", { class: "sub pack-bulk-scope" });
  const node = el("div", { class: "pack-bulk" }, note, button);
  const group = { deck, data: view.data, scope: null, node, button, note };
  view.bulk.push(group);
  button.addEventListener("click", () => packBulkTicks(view, group));
  return node;
}

function packBulkTasks(view, group) {
  const panel = group.node.closest("[data-pack-deck]");
  return [...new Map((view.ticks || []).filter(t => t.tile && t.node.closest("[data-pack-deck]") === panel)
    .map(t => [t.id, t])).values()];
}

function packBulkCurrent(view, group) {
  return Boolean(packTickEditable(view) && group.node.isConnected
    && view.bulk?.includes(group) && view.data === group.data && view.data?.decks.includes(group.deck)
    && group.scope === view.progress.scope && view.progress.loaded && !view.progress.error);
}

function packBulkProgress(view) {
  for (const group of view.bulk || []) {
    const ticks = packBulkTasks(view, group), p = view.progress;
    if (group.scope === null && p) group.scope = p.scope;
    group.node.hidden = !ticks.length;
    const ver = packVersionLabel(group.deck.version);
    const scopeText = group.deck.build_scope && group.deck.build_scope.mode !== "all"
      ? ` ${packScopeWords(group.deck)}.` : "";
    group.note.textContent = `${ver ? `${ver}: ` : ""}${plural(ticks.length, "card check")} `
      + `(${plural(ticks.reduce((sum, t) => sum + t.count, 0), "card")}).${scopeText}`;
    const remaining = ticks.some(t => !t.done);
    group.button.textContent = remaining ? "Tick all card checks" : "All card checks ticked";
    group.button.disabled = !remaining || !packBulkCurrent(view, group) || p.busy || Boolean(p.pending.size);
  }
}

/** Patch only newly checked tasks; Undo preserves pre-existing checks and subsequent individual edits. */
function packBulkTicks(view, group) {
  const p = view.progress;
  if (!packBulkCurrent(view, group) || p.busy || p.pending.size) return;
  const ids = packBulkTasks(view, group).filter(t => !t.done).map(t => t.id);
  if (!ids.length) return;
  packQueueTicks(view, ids.map(id => ({ id, done: true })));
  const changed = new Map(ids.map(id => [id, p.edits.get(id)]));
  showToast(`Ticked ${plural(ids.length, "card check")} for ${group.deck.title}.`, { undo: () => {
    // Sorting replaces controls but keeps the same plan, logical deck and physical task scope.
    const active = (view.bulk || []).find(item => item.data === group.data && item.scope === group.scope
      && item.deck.id === group.deck.id && item.deck.version === group.deck.version);
    if (!active || !packBulkCurrent(view, active)) return;
    const current = new Set(packBulkTasks(view, active).map(t => t.id));
    const undo = [...changed].filter(([id, serial]) => current.has(id) && p.edits.get(id) === serial);
    if (undo.length) packQueueTicks(view, undo.map(([id]) => ({ id, done: false })));
  } });
}
