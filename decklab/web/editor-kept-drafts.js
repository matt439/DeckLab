/* Drafts kept for later on the PC (E2-S16): the editor's ▾ menu (the full editor's, and the Quick
edit's, which shows only while there's a draft to keep) has Save draft for later, which sends this
editor's draft (draftRecord, the one this device keeps too) to /api/deck/draft, private to the profile;
a new deck's, which has no id yet, goes to /api/deck/new-draft, one per space and deck it copies.
Opening the same deck and list (or starting a new deck there) on another device as the same profile
offers it (keptDraftBanner): who kept it and when, which saved revision of the deck it started from,
whether it or this device's unsaved changes are newer, and Resume draft or Discard draft. Every write sends
the draft's revision, so a device that read an older one is refused and asked again rather than
overwriting it.
Saving the deck clears a kept draft this editor resumed or kept (discardKeptAfterSave), and this
device's own draft remembers which kept draft it is (keptDraftMark), so that holds after the editor is
closed and opened again.

Only a saved deck the profile may save, or a new deck, has one (not a product deck or a read-only one;
the server refuses a new deck's in a space the profile can't add decks to), and a server without the
drafts' migration answers that they aren't available: then nothing here shows and the editor keeps its
drafts on this device only, as before. Loaded right after editor-drafts.js; the other editor scripts
call these through typeof checks. */
"use strict";

/** Whether this editor's list can have a draft kept for later. */
function keptDraftsApply(ed) {
  if (!ed || ed.readOnly) return false;
  return ed.mode === "new" || (ed.mode === "edit" && !!ed.id && !!ed.sha256);
}

/** Where this editor's kept draft is: {path (to write it), read (its URL), body}. A new deck's is its space's, and the deck it
 * copies'; ed.kept.at holds the one read, so every write goes where the draft shown came from. */
function keptDraftAt(ed) {
  if (ed.mode === "new") {
    const body = { space: ed.space, ...(ed.from ? { source: ed.from } : {}) };
    return { path: "/api/deck/new-draft", body,
      read: `/api/deck/new-draft?space=${encodeURIComponent(ed.space)}${ed.from ? `&source=${encodeURIComponent(ed.from)}` : ""}` };
  }
  return { path: "/api/deck/draft", body: { id: ed.id, version: ed.version },
    read: `/api/deck/draft?id=${encodeURIComponent(ed.id)}&version=${encodeURIComponent(ed.version)}` };
}

function keptHere(ed) {
  return editor === ed && !ed.leaving && ed.entryToken === routeToken && ed.profile === state.profile?.id;
}

function validKeptReply(answer, at, profile) {
  if (typeof answer?.available !== "boolean" || answer.inventory_stale ||
      (answer.profile !== undefined && answer.profile !== profile)) return false;
  const where = at.body;
  const matches = where.id ? answer.id === where.id && answer.version === where.version
    : answer.space === where.space && answer.source === (where.source || null);
  return matches && (!answer.available || (Number.isSafeInteger(answer.revision) && answer.revision >= 0
    && (answer.draft === null || (typeof answer.draft?.saved_at === "string" && answer.draft.content))));
}

async function readKeptDraft(ed, at) {
  const answer = await api(at.read, { wakeHop: false });
  if (!validKeptReply(answer, at, ed.profile)) throw new Error("The draft kept for later could not be verified.");
  return answer;
}

/** ed.kept, the kept draft as this editor knows it: null (none offered here), {loading: true, mark}, or
 * {revision, draft (the API's, or null), deckRevision, ours (the revision this editor kept or resumed,
 * or null), resumed, at (keptDraftAt's)}. carried: the state a resume hands to the editor it starts.
 * mark: this device's draft's keptDraftMark, when the editor brought one back. after: a save's discard still being sent,
 * read only once it has settled, so the draft it publishes is never offered again. */
function loadKeptDraft(ed, carried, { mark = null, after = null } = {}) {
  const shown = !!(ed.kept && ed.kept.draft);
  ed.kept = null;
  if (!keptDraftsApply(ed)) return null;
  if (carried) {
    ed.kept = carried;
    return null;
  }
  mark = mark && Number.isInteger(mark.revision) && mark.revision > 0 ? { revision: mark.revision, resumed: !!mark.resumed } : null;
  const at = keptDraftAt(ed);
  ed.kept = { loading: true, mark, at };
  // Redraw only when a banner appears or goes: with nothing kept, the editor is drawn as it was.
  // The Quick edit's ▾ shows only while there's a draft to keep, so its bar is drawn again too.
  const redraw = () => {
    if (!keptHere(ed) || !ed.dom) return;
    if (ed.dom.banners && (shown || (ed.kept && ed.kept.draft))) drawBanners();
    if (ed.quick && ed.dom.barParts && ed.dom.barParts.saveMore) drawBar();
  };
  const read = () => keptHere(ed) ? readKeptDraft(ed, at) : null;
  return (after ? Promise.resolve(after).then(read) : read())
    .then((answer) => {
      if (!answer || !keptHere(ed) || !ed.kept || ed.kept.at !== at) return;
      // Still the revision this device kept or resumed: it's this editor's own, as before it was closed.
      const ours = mark && answer.draft && answer.revision === mark.revision ? mark.revision : null;
      ed.kept = answer.available ? keptFrom(answer, ours, ours !== null && mark.resumed, at) : null;
      redraw();
    })
    .catch(() => {
      // A draft kept for later is extra: if it can't be read, the editor works as it did without one.
      if (!keptHere(ed) || !ed.kept || ed.kept.at !== at) return;
      ed.kept = null;
      redraw();
    });
}

function keptFrom(answer, ours, resumed, at) {
  return { revision: answer.revision, draft: answer.draft || null, deckRevision: answer.deck_revision || null,
    ours, resumed: !!resumed, at };
}

/** What saveDraft adds to this device's draft: {kept: {revision, resumed}} when it is the kept draft this
 * editor kept or resumed (or the editor brought that mark back and is still reading), else nothing. */
function keptDraftMark(ed) {
  const k = ed && ed.kept;
  if (!k) return {};
  if (k.loading) return k.mark ? { kept: { ...k.mark } } : {};
  return typeof k.ours === "number" && k.ours === k.revision ? { kept: { revision: k.ours, resumed: !!k.resumed } } : {};
}

/** "iPad", "Windows PC", ...: shown with a kept draft, so the other device can tell where it came from. */
function keptDeviceName() {
  const agent = (typeof navigator !== "undefined" && navigator.userAgent) || "";
  const touch = typeof navigator !== "undefined" && navigator.maxTouchPoints > 1;
  if (/iPad/.test(agent) || (/Macintosh/.test(agent) && touch)) return "iPad";
  if (/iPhone/.test(agent)) return "iPhone";
  if (/Android/.test(agent)) return "Android";
  if (/Windows/.test(agent)) return "Windows PC";
  if (/Macintosh/.test(agent)) return "Mac";
  if (/Linux/.test(agent)) return "Linux";
  return "";
}

/** Explain a stale draft's starting revision before the user picks it up. */
function keptOlderRevisionWords(started, now) {
  const at = started?.revision ? `revision ${started.revision}` : null;
  return `It started from ${at || "an earlier save"} of the deck${now ? `, which is at revision ${now} now` : ""}: ` +
    "resuming puts its changes on top of the latest version, for you to check before saving.";
}

/** Which is newer: the kept draft, or the unsaved changes this device brought back (or has open). */
function keptNewerWords(ed, savedMs) {
  const n = ed.notice;
  const local = n && (n.kind === "draft" || n.kind === "draft-changed") ? n.saved : null;
  if (local) {
    return savedMs > local ? `It's newer than the unsaved changes on this device, from ${timeWords(local)}.`
      : `The unsaved changes on this device, from ${timeWords(local)}, are newer.`;
  }
  return ed.dirty ? "This editor has unsaved changes of its own: resuming replaces them." : null;
}

/** Disclose a kept draft on request. A resumed draft still explains what Save will publish. */
function keptDraftBanner(ed, open = false) {
  const k = ed && ed.kept;
  if (!k || k.loading || !k.draft) return null;
  const d = k.draft;
  const savedMs = Date.parse(d.saved_at);
  const kept = `Kept${d.device ? ` on ${d.device}` : ""} at ${timeWords(savedMs)}.`;
  const discard = el("button", { type: "button", class: "btn btn-discard", text: k.ours === k.revision
    ? "Discard draft on every device" : "Discard draft", onclick: () => discardKeptDraft(ed) });
  if (k.ours === k.revision) {
    if (!k.resumed) return null;
    return el("div", { class: "box box-info banner", role: "status" },
      el("h2", { text: "You picked up the draft kept for later" }),
      el("p", { text: `${kept} ${ed.mode === "new" ? "Creating the deck" : "Saving the deck"} publishes it and clears it from your other devices.` }),
      el("div", { class: "actions" }, discard));
  }
  const newer = keptNewerWords(ed, savedMs);
  return el("details", { class: "more edit-kept-offer", "data-revision": k.revision, open },
    el("summary", { text: ed.mode === "new" ? "A new deck kept for later" : "A draft kept for later" }),
    el("p", { class: "sub", text: ed.mode === "edit" && !d.started?.current
      ? `${kept} ${keptOlderRevisionWords(d.started, k.deckRevision)}` : kept }),
    newer ? el("p", { class: "sub", text: newer }) : null,
    el("div", { class: "actions" },
      el("button", { type: "button", class: "btn", text: "Resume draft", onclick: () => resumeKeptDraft(ed) }),
      discard));
}

/** The ▾ menu's item: keep this editor's unsaved changes for later, for another device. */
function keptDraftMenu(ed) {
  if (!keptDraftsApply(ed) || !ed.kept || ed.kept.loading || !ed.dirty) return [];
  return [{ text: "Save draft for later", onclick: () => keepDraftForLater(ed) }];
}

function keptContentKey(content) {
  const { deck_revision: _revision, ...data } = content;
  return JSON.stringify(data, (_, value) => value && typeof value === "object" && !Array.isArray(value)
    ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])) : value);
}

function keptWriteMatch(answer, k, draft) {
  return answer.available && answer.revision === k.revision + 1 &&
    (draft ? answer.draft?.content && keptContentKey(answer.draft.content) === keptContentKey(draft) : answer.draft === null);
}

async function keptWriteReply(ed, k, draft, device) {
  const here = () => keptHere(ed) && ed.kept === k;
  try {
    const answer = await apiWrite(k.at.path, { ...k.at.body, expect: k.revision, draft, ...(draft ? { device } : {}) });
    if (validKeptReply(answer, k.at, ed.profile) && keptWriteMatch(answer, k, draft)) return answer;
  } catch (e) {
    if (e.status && e.status < 500 && (e.status < 200 || e.status >= 300)) throw e;
  }
  // A lost acknowledgement can follow a committed write. Check its receipt instead of sending it again.
  if (!here()) return null;
  try {
    const latest = await readKeptDraft(ed, k.at);
    if (!here()) return null;
    if (keptWriteMatch(latest, k, draft)) return latest;
    if (latest.available) {
      const same = latest.revision === k.revision;
      ed.kept = keptFrom(latest, same ? k.ours : null, same && k.resumed, k.at);
      drawBanners();
    }
  } catch (_) { /* the last known revision and this editor's work are still available */ }
  if (keptHere(ed)) toast("The draft change could not be confirmed. Check the kept draft before trying it again.");
  return null;
}

async function keepDraftForLater(ed) {
  if (!keptHere(ed) || ed.keptBusy || ed.committing || !keptDraftsApply(ed) || !ed.kept || ed.kept.loading) return;
  ed.keptBusy = true;
  try { await writeKeptDraft(ed); }
  finally { ed.keptBusy = false; }
}

async function writeKeptDraft(ed, retried = false) {
  if (!keptHere(ed) || !ed.kept || ed.kept.loading) return;
  saveDraft(ed);                      // this device keeps it too
  const k = ed.kept, draft = structuredClone(draftRecord(ed));
  let answer;
  try {
    answer = await keptWriteReply(ed, k, draft, keptDeviceName());
  } catch (e) {
    if (!keptHere(ed) || ed.kept !== k) return;
    // Renamed since this editor opened: the editor's own sheet for that, never "another draft".
    if (e.status === 409 && e.data && e.data.conflict && e.data.conflict.reason === "renamed"
        && typeof renamedEditorConflict === "function"
        && renamedEditorConflict(openDeckRetirementSheet({ title: "This deck has been renamed" }), e)) return;
    if (e.status !== 409 || retried) return toast(e.message);
    // Another device kept or discarded one since this editor looked: show it, and ask before replacing it.
    let latest;
    try { latest = await readKeptDraft(ed, k.at); }
    catch (_) { if (keptHere(ed)) toast("The current kept draft could not be checked."); return; }
    if (!keptHere(ed) || ed.kept !== k || !latest.available) return;
    const refreshed = ed.kept = keptFrom(latest, null, false, k.at);
    drawBanners();
    const other = refreshed.draft;
    const choice = await ask("Another draft was kept for later", [
      other ? `It was kept${other.device ? ` on ${other.device}` : ""} at ${timeWords(Date.parse(other.saved_at))}. ` +
        "Saving yours replaces it on every device." : "It was discarded since. Saving yours keeps it for later again."],
    [{ value: "replace", text: "Save mine for later", kind: "danger" }, { value: "keep", text: "Leave it", kind: "primary" }]);
    if (choice === "replace" && keptHere(ed) && ed.kept === refreshed) return writeKeptDraft(ed, true);
    return;
  }
  if (!answer || !keptHere(ed) || ed.kept !== k) return;
  ed.kept = keptFrom(answer, answer.revision, false, k.at);
  saveDraft(ed);                      // and this device's draft remembers it's the kept one
  drawBanners();
  toast(ed.mode === "new" ? `Kept for later. Start a new deck on another device as ${state.profile.name} to pick it up.`
    : `Kept for later. Open this deck on another device as ${state.profile.name} to pick it up.`);
}

async function resumeKeptDraft(ed) {
  const k = ed.kept;
  if (!keptHere(ed) || ed.keptBusy || ed.committing || !k?.draft) return;
  ed.keptBusy = true;
  try { await loadResumeKeptDraft(ed, k); }
  finally { ed.keptBusy = false; }
}

function resumableKeptDraft(content) {
  const sections = lists => lists && typeof lists === "object" && !Array.isArray(lists)
    && Object.values(lists).every(lines => Array.isArray(lines) && lines.every(line => line && typeof line.name === "string"));
  return content?.v === 1 && sections(content.lists) && sections(content.base?.lists) && !!content.fields && !!content.base.fields;
}

async function loadResumeKeptDraft(ed, k) {
  const snap = ed.snap;
  const here = () => keptHere(ed) && ed.kept === k && ed.snap === snap;
  if (ed.dirty) {
    const choice = await ask("Use the draft kept for later?", [
      "The unsaved changes in this editor are replaced by it. This device's own draft is replaced too."],
    [{ value: "resume", text: "Use the kept draft", kind: "danger" }, { value: "keep", text: "Keep this device's", kind: "primary" }]);
    if (choice !== "resume" || !here()) return;
  }
  let latest, view = ed.view;
  try {
    latest = await readKeptDraft(ed, k.at);
    if (!here()) return;
    if (!latest.available || latest.revision !== k.revision || !latest.draft) {
      ed.kept = latest.available ? keptFrom(latest, null, false, k.at) : null;
      drawBanners();
      const offer = ed.dom.banners.querySelector(".edit-kept-offer");
      if (offer) { offer.setAttribute("open", ""); offer.querySelector("summary")?.focus(); }
      toast("The kept draft changed. Review the current version before resuming.");
      return;
    }
    if (!resumableKeptDraft(latest.draft.content)) {
      toast("This draft could not be opened. Recover its file from Help.");
      return;
    }
    if (ed.mode === "edit" && latest.deck_sha256 && latest.deck_sha256 !== ed.sha256) {
      view = await api(`/api/deck/edit?id=${encodeURIComponent(ed.id)}`, { wakeHop: false });
      if (!here()) return;
      if (view?.id !== ed.id || !view.sha256 || view.may_save === false || view.inventory_stale) {
        throw new Error("The latest deck could not be verified.");
      }
    }
  } catch (_) {
    if (here()) toast("The current kept draft or deck could not be checked. Try Resume draft again.");
    return;
  }
  if (ed.dirty && draftHasPrivateSubstitutionEdit(latest.draft.content) && !saveDraft(ed)) {
    toast("This browser could not keep your current edits. Save them before recovering the older draft.");
    return;
  }
  clearTimeout(ed.checkTimer);
  clearTimeout(ed.draftTimer);
  ed.leaving = true;
  const kept = keptFrom(latest, latest.revision, true, k.at);
  const options = { view, keptDraft: latest.draft.content, kept, deviceDrafts: ed.deviceDrafts };
  if (ed.mode === "new") {
    startEditor({ ...options, mode: "new", kind: ed.kind, from: ed.from });
  } else {
    startEditor({ ...options, mode: "edit", version: ed.version });
  }
  if (editor) saveDraft(editor);       // recovery may first offer a private download
}

async function discardKeptDraft(ed) {
  const k = ed.kept;
  if (!keptHere(ed) || ed.keptBusy || ed.committing || !k?.draft) return;
  ed.keptBusy = true;
  try { await deleteKeptDraft(ed, k); }
  finally { ed.keptBusy = false; }
}

async function deleteKeptDraft(ed, k) {
  const choice = await ask("Discard the draft kept for later?", [
    "It's removed from every device you use. The changes open in this editor stay as they are. This can't be undone."],
  [{ value: "discard", text: "Discard it", kind: "danger" }, { value: "keep", text: "Keep it", kind: "primary" }]);
  if (choice !== "discard" || !keptHere(ed) || ed.kept !== k) return;
  try {
    const answer = await keptWriteReply(ed, k, null);
    if (!answer || !keptHere(ed) || ed.kept !== k) return;
    ed.kept = keptFrom(answer, null, false, k.at);
    saveDraft(ed);                    // this device's draft is no longer the kept one
    drawBanners();
    toast("The draft kept for later is discarded.");
  } catch (e) {
    if (!keptHere(ed) || ed.kept !== k) return;
    toast(e.message);
    if (e.status === 409) loadKeptDraft(ed);
  }
}

/** After a save: the kept draft this editor resumed or kept is published, so it goes from every device.
 * A newer one kept elsewhere since is left alone (its revision differs), and a failure never fails the save.
 * The save never waits for it: doSave hands it to the editor it starts, which reads its kept draft only
 * once this has settled. null when there's none to clear. */
function discardKeptAfterSave(ed) {
  const k = ed && ed.kept;
  if (!k || !k.draft || k.ours !== k.revision) return null;      // nothing to wait for
  return apiWrite(k.at.path, { ...k.at.body, expect: k.revision, draft: null })
    .catch(() => null);           // left for the other device to offer or discard
}
