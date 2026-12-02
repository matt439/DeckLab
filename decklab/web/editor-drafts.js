/* The editor's drafts (split from editor.js, E11-S46): re-applying an edit's changes onto a newer
version of the deck (reapplyList, reapplyFields, rebase), and keeping the edit on this device as a
draft (draftKey, queueDraft, saveDraft, draftRecord, draftStored, readDraft, removeDraft), with timeWords for the
banner that brings one back. Loaded right after editor.js, in the same global scope: these functions
use its constants and helpers (copyList, tally, lineKey, norm, `editor`, ...) when they're called. */
"use strict";

const DRAFT_STORAGE_UNREADABLE = Symbol("draft storage unavailable");

// --------------------------------------------------------------- re-applying

/** latest with the changes from base to mine on top: each printing's copies go up or down by what
 * changed here (a card added here that the latest version lacks is added). A printing the latest
 * version changed too gets a note, as does a take-out that can't be made in full. {lists, notes}. */
function reapplyList(base, mine, latest) {
  const result = copyList(latest);
  const before = tally(base);
  const after = tally(mine);
  const theirs = tally(latest);
  const notes = [];
  for (const key of new Set([...before.keys(), ...after.keys()])) {
    const b = before.get(key);
    const a = after.get(key);
    const delta = (a ? a.qty : 0) - (b ? b.qty : 0);
    const categoryEdits = a && b ? a.lines.flatMap((line, i) => {
      const previous = b.lines[i];
      return previous && (previous.category || "") !== (line.category || "") ? [line.category || ""] : [];
    }) : [];
    if (!delta && !categoryEdits.length) continue;
    const { section, line } = a || b;
    const was = b ? b.qty : 0;
    const now = theirs.has(key) ? theirs.get(key).qty : 0;
    const lines = result[section] || (result[section] = []);
    const same = lines.filter((l) => lineKey(l) === lineKey(line));
    const where = `${line.name} (${printingText(line)}${section === "Deck" ? "" : `, ${sectionWords(section)}`})`;
    let take = 0;
    if (delta > 0) {
      if (same.length) same[0].qty = Math.min(MAX_COPIES, same[0].qty + delta);
      else placeLine(lines, newLine({ ...line, qty: Math.min(MAX_COPIES, delta) }));
    } else if (delta < 0) {
      take = -delta;
      for (const l of same) {
        const n = Math.min(take, l.qty);
        l.qty -= n;
        take -= n;
      }
      if (take > 0) {
        notes.push(`${where}: you took out ${-delta}, but the latest version had ` +
          `${-delta - take === 0 ? "none" : `only ${-delta - take}`} of it.`);
      }
      result[section] = lines.filter((l) => l.qty > 0);
    }
    if (categoryEdits.length) {
      const remaining = result[section].filter(l => lineKey(l) === lineKey(line));
      if (a.lines.length === 1 && b.lines.length === 1 && theirs.get(key)?.lines.length === 1 && remaining.length === 1) {
        const [category] = categoryEdits, [current] = remaining;
        if ((current.category || "") !== (b.line.category || "") && (current.category || "") !== category) {
          notes.push(`${where}: the category changed in the latest version too. Your draft keeps ${category || "no category"}.`);
        }
        current.category = category || null;
      } else {
        notes.push(`${where}: check your category edit (${[...new Set(categoryEdits)].map(category => category || "no category").join(", ")}). The original row could not be matched to one saved row.`);
      }
    }
    if (delta && !take && now !== was) {
      // Both changed this printing: say what the sum came to, so it isn't a surprise in the review.
      const total = copies((result[section] || []).filter((l) => lineKey(l) === lineKey(line)));
      notes.push(`${where}: the latest version has ${now} (${was || "none"} when you opened it); with your ` +
        `${delta > 0 ? "+" : "−"}${Math.abs(delta)} it's ${total ? total : "taken out"} now.`);
    }
  }
  for (const name of Object.keys(result)) if (!result[name].length) delete result[name];
  return { lists: result, notes };
}

/** latest's fields with the ones changed here (from base to mine) put back. {fields, notes}. */
function reapplyFields(base, mine, latest) {
  const fields = { ...latest };
  const notes = [];
  for (const key of EDIT_FIELDS) {
    if (norm(key, mine[key]) === norm(key, base[key])) continue;
    if (norm(key, latest[key]) !== norm(key, base[key]) && norm(key, latest[key]) !== norm(key, mine[key])) {
      notes.push(`${FIELD_WORDS[key]}: the latest version says ${fieldValueWords(key, latest[key])}; ` +
        `yours, ${fieldValueWords(key, mine[key])}, is kept.`);
    }
    fields[key] = mine[key];
  }
  return { fields, notes };
}

/** Make view (the latest /api/deck/edit answer) the editor's file, with mine's changes from base
 * re-applied on top. Returns notes about anything that couldn't be re-applied exactly. */
function rebase(ed, view, mine, base) {
  const latest = view.lists[ed.version];
  let lists;
  let notes = [];
  if (typeof editorHasLinkedPromotion === "function" && editorHasLinkedPromotion(mine, base)) {
    lists = copyList(mine.lists); // The linked pair is reconciled together below, without quantity deltas.
  } else {
    ({ lists, notes } = reapplyList(base.lists, mine.lists, latest || {}));
  }
  const latestFields = pickFields(view.fields);
  const f = reapplyFields(pickFields(base.fields), { ...latestFields, ...mine.fields }, latestFields);
  // Keep edited notes when the latest save also changed them.
  const latestProse = proseOf(view);
  const prose = { ...latestProse };
  const was = base.prose?.notes || "", now = mine.prose?.notes;
  if (typeof now === "string" && now !== was) {
    if (latestProse.notes !== was && latestProse.notes !== now) notes.push("Notes changed in the latest version too. Your draft keeps your edits.");
    prose.notes = now;
  }
  Object.assign(ed, {
    view, sha256: view.sha256, title: view.title, kind: view.kind, sections: view.sections,
    brackets: view.brackets || [], hasFileList: latest != null,
    base: { lists: copyList(latest || {}), fields: latestFields, prose: latestProse },
    lists, fields: f.fields, removed: [], accRows: null, prose, markCurrent: !!(mine.markCurrent && view.changed_on),
  });
  restoreEditorKit(ed, mine);
  if (typeof rebaseEditorConsidering === "function") rebaseEditorConsidering(ed, view, mine, base, notes);
  return [...notes, ...f.notes];
}


// ------------------------------------------------------------------ drafts

function draftHasPrivateSubstitutionEdit(draft) {
  const text = draft?.prose?.substitutes;
  return typeof text === "string" && text !== (draft.base?.prose?.substitutes || "");
}

/** Preserve the original private draft before its retired field is omitted from the editor. */
function recoverPrivateEditorDraft(ed, opts, draft) {
  const profile = state.profile, key = draftKey(ed), device = local.get(key);
  const message = el("p", { class: "form-error", role: "status" });
  const resume = el("button", { type: "button", class: "btn btn-primary", text: "Download original draft and resume",
    onclick: () => {
      if (!resume.isConnected || editor || ed.entryHash !== location.hash || ed.entryToken !== routeToken
          || profile !== state.profile || ed.profile !== state.profile?.id) return;
      if (local.get(key) !== device) {
        message.textContent = "This draft changed in another tab. Reopen the editor to recover the latest copy.";
        return;
      }
      try {
        downloadJsonFile({ format_version: 1, profile: ed.profile, id: ed.id, version: ed.version,
          ...(opts.keptDraft ? { kept: opts.kept?.draft || { content: draft } } : { device: draft }) }, "decklab-deck-draft.json");
      } catch (_) {
        message.textContent = "The original draft could not be downloaded. It is still available to recover.";
        return;
      }
      restoreEditor(ed, opts, draft);
      if (opts.keptDraft) saveDraft(ed);
    } });
  add(clear($("#main")), [crumb(deckHref(ed.id), ed.title), el("h1", { text: "Recover your private draft" }),
    el("p", { text: "This draft contains an edit to the old substitution notes. Download the original draft to keep that edit. The editor resumes your other changes." }),
    el("div", { class: "actions" }, resume, el("a", { class: "btn", href: deckHref(ed.id), text: "Leave draft for later" })), message]);
}

function draftKey(ed) {
  const where = ed.space && ed.space !== HOME_SPACE ? `${ed.space}.` : "";
  return ed.mode === "new" ? `draft.${ed.profile}.new.${where}${ed.from || "scratch"}` : `draft.${ed.profile}.${ed.id}.${ed.version}`;
}

function queueDraft() {
  clearTimeout(editor.draftTimer);
  const ed = editor;
  // Undoing the final change must clear its earlier draft before clean navigation can proceed.
  if (!isDirty()) { saveDraft(ed); return; }
  editor.draftTimer = setTimeout(() => saveDraft(ed), DRAFT_DELAY);
}

/** Keep the changes on this device; false means the current work is only safe in this open editor. */
function saveDraft(ed) {
  if (!ed || ed !== editor) return false;
  if (ed.leaving) return true;
  clearTimeout(ed.draftTimer);
  if (ed.pendingDraftKey && !removeDraft(ed)) return false;
  if (!isDirty()) {
    const removed = removeDraft(ed);
    if (removed) draftStored(ed, true);
    return removed;
  }
  // keptDraftMark (editor-kept-drafts.js): which draft kept for later this is, on this device only.
  const key = draftKey(ed), current = local.get(key, DRAFT_STORAGE_UNREADABLE);
  const expected = observeDeviceDraft(ed, key, current);
  if (current === DRAFT_STORAGE_UNREADABLE || current !== expected) {
    draftStored(ed, false, current !== DRAFT_STORAGE_UNREADABLE);
    return false;
  }
  const mark = typeof keptDraftMark === "function" ? keptDraftMark(ed) : {};
  const value = JSON.stringify({ ...draftRecord(ed), ...mark });
  const saved = local.set(key, value);
  if (saved) ed.deviceDrafts.set(key, value);
  draftStored(ed, saved);
  return saved;
}

/** The draft saveDraft keeps on this device, and Save draft for later keeps on the PC (editor-kept-drafts.js). */
function draftRecord(ed) {
  return {
    v: 1, saved: Date.now(), sha256: ed.sha256 || null,
    base: { lists: sendList(ed.base.lists), fields: ed.base.fields, prose: ed.base.prose || null, ...editorConsideringBase(ed) },
    lists: keepList(ed.lists), fields: ed.fields, addSection: ed.addSection, ...editorConsideringSnapshot(ed), ...editorKitSnapshot(ed),
    prose: ed.prose || null, markCurrent: !!ed.markCurrent };
}

function draftStored(ed, saved, conflict = false) {
  const failed = !saved;
  if (!!ed.draftFailed === failed && !!ed.draftConflict === conflict && !(saved && ed.draftRemoveFailed)) return;
  ed.draftFailed = failed;
  ed.draftConflict = conflict;
  if (saved) ed.draftRemoveFailed = false;
  if (ed === editor && ed.dom && ed.dom.banners) drawBanners();
}

function draftObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function draftEnvelope(draft) {
  return draft?.v === 1 && draftObject(draft.lists) && draftObject(draft.fields) && draftObject(draft.base);
}

/** Help can download a readable envelope even when the editor cannot restore its content. */
function readRecoveryDraft(ed, value = local.get(draftKey(ed))) {
  try {
    const draft = JSON.parse(value || "null");
    return draftEnvelope(draft) ? draft : null;
  } catch (e) {
    return null;
  }
}

function readableEditorDraft(draft, ed) {
  const textFields = ["title", "archetype", ...KIT_FIELDS];
  const fields = value => draftObject(value) && textFields.every(key => value[key] == null || typeof value[key] === "string");
  const lines = value => Array.isArray(value) && value.every(line => draftObject(line)
    && typeof line.name === "string" && Number.isSafeInteger(line.qty) && line.qty > 0
    && ["set", "number", "finish", "category"].every(key => line[key] == null || typeof line[key] === "string"));
  const lists = value => draftObject(value)
    && Object.entries(value).every(([section, rows]) => SECTION_ORDER.includes(section) && lines(rows));
  return draft && Number.isFinite(draft.saved) && lists(draft.lists) && lists(draft.base.lists)
    && fields(draft.fields) && fields(draft.base.fields)
    && (ed.mode !== "new" || draft.fields.kind == null || Object.hasOwn(OFFERED_SECTIONS, draft.fields.kind))
    && (draft.considering == null || lines(draft.considering))
    && (draft.base.considering == null || lines(draft.base.considering));
}

/** Keep the value this editor opened or wrote, so background saves never claim a later tab's draft. */
function observeDeviceDraft(ed, key, value) {
  const drafts = ed.deviceDrafts ||= new Map();
  if (!drafts.has(key)) drafts.set(key, value === DRAFT_STORAGE_UNREADABLE ? null : value);
  return drafts.get(key);
}

function readDraft(ed) {
  const key = draftKey(ed), value = local.get(key, DRAFT_STORAGE_UNREADABLE);
  const draft = value === DRAFT_STORAGE_UNREADABLE ? null : readRecoveryDraft(ed, value);
  const readable = readableEditorDraft(draft, ed);
  observeDeviceDraft(ed, key, readable ? value : null);
  return readable ? draft : null;
}

function removeDraft(ed) {
  const keys = new Set([draftKey(ed), ed.pendingDraftKey].filter(Boolean));
  const removed = [...keys].map(key => {
    const current = local.get(key, DRAFT_STORAGE_UNREADABLE);
    if (current === DRAFT_STORAGE_UNREADABLE) return false;
    if (current !== observeDeviceDraft(ed, key, current)) return true; // this editor's stored version is already gone
    if (!local.remove(key)) return false;
    ed.deviceDrafts.set(key, null);
    return true;
  }).every(Boolean);
  if (removed) ed.pendingDraftKey = null;
  if (!!ed.draftRemoveFailed !== !removed) {
    ed.draftRemoveFailed = !removed;
    if (ed === editor && ed.dom && ed.dom.banners) drawBanners();
  }
  return removed;
}

/** "2:31 pm today", "9:05 am yesterday" or "28 Sep, 2:31 pm". */
function timeWords(ms) {
  const d = new Date(ms);
  const clock = d.toLocaleTimeString(LOCALE, { hour: "numeric", minute: "2-digit" }).replace(/\s/g, " ");
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((day(new Date()) - day(d)) / 86400000);
  if (days === 0) return `${clock} today`;
  if (days === 1) return `${clock} yesterday`;
  return `${d.getDate()} ${d.toLocaleDateString(LOCALE, { month: "short" })}, ${clock}`;
}
