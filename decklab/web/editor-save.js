/* Deck Lab's editor: checking the draft and saving it (Milestone 4).

Loaded after editor.js, editor-screen.js, editor-details.js, editor-lines.js and editor-cards.js and
before editor-deckpage.js (then matchups.js and the page's other scripts, core.js to app.js). It uses
editor.js's constants, `editor`, the list and field model, rebase(), drafts and sheets, editor-lines.js's
sectionTitle and drawLines, and editor-screen.js's drawing (drawEditor, drawBanners, drawBar, changed), its question before
discarding (askDiscardChanges) and its words and buttons for a deck deleted since it was loaded (GONE_TITLE,
GONE_WORDS, goneActions, goneFrom).

Checks: each change goes to /api/deck/check after a short pause, for the deck rules' warnings, what
blocks a save, a Commander deck's bracket and the owned-vs-needed preview. The running card count is
worked out on the page, so it follows every tap at once.

Saving: Save (or Ctrl/Cmd+S) checks the draft and, when nothing blocks it and the deck hasn't changed
since, POSTs /api/deck/save (or /api/decks for a new deck) and stays in the editor. The
review sheet (what changes, the warnings and what saving does) comes up only for blocks, a deck that
changed since, or an error. "Save & view deck" (the split button's menu) opens the deck afterwards,
with a box saying what was saved (savedBox, in editor-deckpage.js). The write-up (the Notes tab) and "Mark write-up as
current" go with the same save (prose, mark_current). A 409 means the deck changed after it was loaded (or was
deleted): the page offers to load the latest version and re-apply the changes made here (per-card
quantity differences by section and printing, and the header fields changed), or to discard them
(discardChanges, which only editor-screen.js's askDiscardChanges calls, once the person has said so).
*/
"use strict";

const CHECK_DELAY = 450;        // ms after the last change before the draft is checked

/** Async writes/reloads stay with their original page, frame, profile and optional review sheet. */
function editorWriteOwner(ed, sheet = null) {
  const token = routeToken, page = ed?.dom?.page, frame = JSON.stringify([ed?.id, ed?.version, ed?.space, ed?.mode]);
  return () => !!(ed && editor === ed && !ed.leaving && !ed.readOnly && ed.profile === state.profile?.id
    && token === routeToken && page === ed.dom?.page && (!page || page.isConnected)
    && frame === JSON.stringify([ed.id, ed.version, ed.space, ed.mode])
    && (!sheet || !sheet.closed && (!sheet.dialog || sheet.dialog.isConnected && keyboardDialog() === sheet.dialog)));
}

/** Compare the proposed list on this device with a fresh read of the saved list. The source
 * may have changed since this draft started, including on a second device. */
async function compareEditorLists(ed) {
  const sheet = openSheet("Compare lists", { wide: true });
  const frame = keyboardEditorFrame(ed), proposed = sendList(ed.lists);
  const current = () => editorKeyboardCurrent(ed) && !ed.leaving && keyboardEditorFrame(ed) === frame
    && !sheet.closed && keyboardDialog() === sheet.dialog;
  sheetActions(sheet, [{ text: "Keep editing", kind: "primary", onclick: () => sheet.close() }]);
  async function loadSaved() {
    if (!current()) return;
    const retrying = sheet.body.contains(document.activeElement);
    const progress = loadingBox("Loading the saved list…");
    progress.setAttribute("tabindex", "-1");
    clear(sheet.body).append(progress);
    if (retrying) progress.focus({ preventScroll: true });
    let comparison;
    try {
      comparison = await apiWrite("/api/deck/check", { id: ed.id, lists: { target: proposed }, compare_lists: true });
      if (!proposalComparisonValid(comparison)) throw new Error("The saved list comparison couldn't be read. Try again.");
    } catch (e) {
      if (current()) {
        const progressFocused = document.activeElement === progress;
        clear(sheet.body).append(errorBox("Couldn't load the saved list", e, loadSaved, null));
        if (progressFocused) sheet.body.querySelector("button")?.focus({ preventScroll: true });
      }
      return;
    }
    if (!current()) return;
    const { saved, mana, sha256, status } = comparison;
    const cards = listChanges(saved, proposed), categories = categoryChanges(saved, proposed);
    const progressFocused = document.activeElement === progress;
    clear(sheet.body);
    if (sha256 !== ed.sha256) sheet.body.append(el("p", { class: "box box-warn",
      text: "The deck changed since this draft started. The comparison uses the latest saved list. Reload the editor to reapply your draft before testing it." }));
    if (cards.some(card => card.section !== "Sideboard")) {
      add(sheet.body, [proposalManaChanges(mana.saved, mana.proposed)]);
    }
    if (cards.length) sheet.body.append(proposalDifferences(cards));
    if (categories.length) sheet.body.append(el("h3", { text: "Changed categories" }),
      el("ul", {}, categories.map(c => el("li", { text: `${c.section} · ${categoryChangeWords(c)}` }))));
    if (!cards.length && !categories.length) sheet.body.append(el("p", { text: listSignature(saved) === listSignature(proposed)
      ? "The two lists match." : "The card quantities, printings and categories match. The lines are arranged differently." }));
    if (status === "built") sheet.body.append(el("p", { class: "sub",
      text: "The cards recorded in the box stay reserved until you confirm a physical change." }));
    const canCreate = () => createTargets().some(t => t.space === ownSpace());
    const test = sha256 === ed.sha256 && vtTestState(ed);
    if (test?.why) sheet.body.append(el("p", { class: "sub", text: test.why }));
    const simulate = test?.show ? el("button", { type: "button", class: "btn", text: "Test this change",
      disabled: !test.ok, "aria-haspopup": "dialog",
      onclick: () => { if (current() && test.ok) { sheet.close(); vtOpenTestSheet(); } } }) : null;
    const separate = canCreate() ? el("button", { type: "button", class: "btn", text: "Keep as separate idea",
      onclick: () => { if (current() && canCreate()) nameProposedIdea(ed, proposed, sheet, current, canCreate); } }) : null;
    if (simulate || separate) sheet.body.append(el("div", { class: "actions" }, simulate, separate));
    if (progressFocused) {
      sheet.heading.setAttribute("tabindex", "-1");
      sheet.heading.focus({ preventScroll: true });
    }
  }
  await loadSaved();
}

function proposalComparisonValid(comparison) {
  const record = value => value && typeof value === "object" && !Array.isArray(value);
  const stats = value => value === null || (record(value) && Number.isFinite(value.lands)
    && (value.average === null || Number.isFinite(value.average)) && record(value.land_sources)
    && Object.keys(COLOUR_WORDS).every(colour => Number.isFinite(value.land_sources[colour])));
  return typeof comparison?.sha256 === "string" && record(comparison.saved)
    && Object.values(comparison.saved).every(lines => Array.isArray(lines) && lines.every(line => record(line)
      && typeof line.name === "string" && Number.isSafeInteger(line.qty) && line.qty > 0
      && [line.set, line.number, line.finish, line.category].every(field => field == null || typeof field === "string")))
    && record(comparison.mana) && stats(comparison.mana.saved) && stats(comparison.mana.proposed);
}

/** The narrow layout places both amounts under their card. Keep the table's header associations. */
function proposalDifferences(cards) {
  const columns = ["Section", "Card", "Saved list", "Proposed edit"];
  const cell = (label, count, printing) => el("td", { class: "num", role: "cell" },
    el("span", { text: String(count) }),
    printing && printing !== "Any printing" ? el("small", { class: "compare-difference-printing", text: ` ${printing}` }) : null,
    el("span", { class: "proposal-side-label", "aria-hidden": "true", text: label }));
  const rows = cards.map(c => el("tr", { role: "row" }, el("td", { role: "cell", text: c.section }),
    el("th", { scope: "row", role: "rowheader", text: c.name }),
    cell(columns[2], c.before, c.from), cell(columns[3], c.after, c.to)));
  return el("table", { class: "data proposal-differences", role: "table" },
    el("caption", { class: "sr-only", text: "Changes to cards and printings" }),
    el("thead", { role: "rowgroup" }, el("tr", { role: "row" }, columns.map(
      (label, i) => el("th", { scope: "col", role: "columnheader", class: i >= 2 ? "num" : null, text: label })))),
    el("tbody", { role: "rowgroup" }, rows));
}

function proposalManaChanges(saved, proposed) {
  if (!saved || !proposed) return el("p", { class: "sub", text: "Mana changes couldn't be worked out for one of these lists." });
  const average = stats => stats.average === null ? "no spells" : num(stats.average);
  const changes = [saved.lands !== proposed.lands ? `Lands ${saved.lands} to ${proposed.lands}` : null,
    saved.average !== proposed.average ? `average mana value ${average(saved)} to ${average(proposed)}` : null].filter(Boolean);
  for (const colour of Object.keys(COLOUR_WORDS)) {
    const before = saved.land_sources[colour], after = proposed.land_sources[colour];
    if (Number.isFinite(before) && Number.isFinite(after) && before !== after) {
      changes.push(`${COLOUR_WORDS[colour]} land sources ${num(before)} to ${num(after)}`);
    }
  }
  return changes.length ? el("p", { class: "note proposal-mana", text: capitalise(changes.join(" · ")) }) : null;
}

/** Reuse ordinary deck creation with the proposed cards and their format. A separate idea
 * carries no physical assignments or private draft metadata from the source. */
function nameProposedIdea(ed, proposed, sheet, current, canCreate) {
  sheet.heading.textContent = "Keep as separate idea";
  const input = el("input", { type: "text", maxlength: MAX_TITLE, required: true, autocomplete: "off" });
  const error = el("p", { class: "form-error", role: "alert" });
  const fields = { status: "idea" };
  const archetype = norm("archetype", ed.fields.archetype);
  if (archetype) fields.archetype = archetype;
  if (ed.kind === "commander" && ed.fields.target_bracket) fields.target_bracket = ed.fields.target_bracket;
  let saving = false;
  async function create() {
    if (!current() || !canCreate() || saving) return;
    const title = input.value.trim();
    if (!title) { error.textContent = "Enter a title for the new idea."; input.focus(); return; }
    saving = true;
    const submit = sheet.foot.querySelector('[data-action="create"]');
    busy(submit, "Creating…");
    input.disabled = true;
    sheet.beforeDismiss = () => !saving;
    let answer;
    try {
      answer = await apiWrite("/api/decks", { space: ownSpace(), from: ed.id, from_version: "target",
        title, fields, lists: { target: proposed } });
    } catch (e) {
      saving = false;
      if (current()) { unbusy(submit); input.disabled = false; error.textContent = e.message; input.focus(); }
      return;
    }
    if (!current()) return;
    invalidateLibrary();
    sheet.beforeDismiss = null;
    sheet.heading.textContent = "Separate idea saved";
    const link = el("a", { href: deckHref(answer.id, "target"), text: answer.title });
    clear(sheet.body).append(el("p", {}, link,
      " is in Decks. Your proposed edit is still open here."));
    sheetActions(sheet, [{ text: "Keep editing", onclick: () => sheet.close() }]);
    link.focus();
  }
  clear(sheet.body).append(el("p", { text: "Create a new deck idea in your collection with the proposed card list." }),
    el("form", { onsubmit: e => { e.preventDefault(); create(); } }, el("label", {}, "Deck title", input), error));
  sheetActions(sheet, [{ text: "Create idea", kind: "primary", value: "create", onclick: create },
    { text: "Keep editing", onclick: () => { if (!saving) sheet.close(); } }]);
  input.focus();
}


// Checking ---------------------------------------------------------------------------

/** The request body for /api/deck/check, /api/deck/save and /api/decks (with the title added). */
function draftBody() {
  const ed = editor;
  if (ed.mode === "new") {
    const body = { lists: { target: sendList(ed.lists) }, fields: newDeckFields() };
    if (ed.from) body.from = ed.from;
    else body.kind = ed.fields.kind;
    if (ed.space && ed.space !== HOME_SPACE) body.space = ed.space;
    return body;
  }
  const body = { id: ed.id, sha256: ed.sha256 };
  if (listChanged()) body.lists = { target: sendList(ed.lists) };
  if (editorConsideringSupported(ed) && editorConsideringChanged(ed)) {
    (body.lists || (body.lists = {})).considering = ed.considering.map(sendLine);
  }
  const fields = changedFields();
  includeEditorKitRows(ed, fields, body);
  if (Object.keys(fields).length) body.fields = fields;
  const prose = changedProse();
  if (Object.keys(prose).length) body.prose = prose;
  if (ed.markCurrent) body.mark_current = true;
  // Taking every card out of a deck is a block until the person says it's meant ("Empty the deck anyway").
  if (ed.confirmEmpty && body.lists?.target && !Object.keys(body.lists.target).length) {
    body.confirm_empty = true;
  }
  return body;
}

/** {section: [uid]} in the order a body's list sends them, to find the line a block is about. */
function sentUids(body) {
  const list = body.lists?.target;
  const out = {};
  if (body.lists?.considering) out.considering = editor.considering.map(l => l.uid);
  if (!list) return out;
  for (const section of Object.keys(list)) out[section] = editor.lists[section].map((l) => l.uid);
  return out;
}

function scheduleCheck(delay = CHECK_DELAY) {
  const ed = editor;
  ed.checkSeq += 1;              // a reply for the previous draft cannot repaint this one
  ed.checking = true;
  showRowAvailability(null);
  drawCheckingState();
  clearTimeout(ed.checkTimer);
  ed.checkTimer = setTimeout(() => runCheck(ed), delay);
}

/** Check the draft now; the answer, or null (an error, or a newer check replaced it: then info.superseded
 * is set). */
async function runCheck(ed = editor, info = {}) {
  if (!ed || editor !== ed) return null;
  const token = routeToken;
  clearTimeout(ed.checkTimer);
  const seq = ++ed.checkSeq;
  const body = draftBody();
  const sent = sentUids(body);
  ed.checking = true;
  drawCheckingState();
  try {
    const answer = await apiWrite("/api/deck/check", body);
    if (editor === ed && seq !== ed.checkSeq) info.superseded = true;
    if (editor !== ed || seq !== ed.checkSeq || token !== routeToken || ed.profile !== state.profile?.id || ed.leaving) return null;
    const wasChanged = ed.check && ed.check.file_changed;
    const wasGone = !!ed.gone;
    Object.assign(ed, { check: answer, sent, checkError: null, checking: false, gone: null });
    fillCards(answer, sent);
    if (answer.brackets && answer.brackets.length && !ed.brackets.length) {
      ed.brackets = answer.brackets;
      const select = document.getElementById("f-target_bracket");
      if (select) for (const option of select.options) {
        const b = ed.brackets.find((x) => String(x.number) === option.value);
        if (b) option.textContent = `${b.number}: ${b.name}`;
      }
    }
    drawCheck();
    drawBar();
    markRows();
    syncGameChangerChips(ed);       // the pickers' chips follow the bracket this check brought (E9-S30)
    if (Boolean(answer.file_changed) !== Boolean(wasChanged) || wasGone) drawBanners();
    return answer;
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    if (editor === ed && seq !== ed.checkSeq) info.superseded = true;
    if (editor !== ed || seq !== ed.checkSeq || token !== routeToken || ed.profile !== state.profile?.id || ed.leaving) return null;
    const wasGone = !!ed.gone;
    // A deck deleted since it was loaded: the banner says so, with what can be done.
    Object.assign(ed, { checkError: e, checking: false, gone: goneFrom(e) });
    drawCheck();
    drawBar();
    if (wasGone !== !!ed.gone) drawBanners();
    return null;
  }
}

/** Lines that came without card data (a precon's, a draft's) take it from the check's answer, which has the
 * lists as they'd be saved, line for line as sent. */
function fillCards(answer, sent) {
  const ed = editor;
  fillEditorConsideringCards(answer, sent);
  const lists = answer.lists?.target;
  if (!lists) return;
  let filled = false;
  for (const [section, uids] of Object.entries(sent || {})) {
    if (!Array.isArray(uids)) continue;
    (uids || []).forEach((uid, i) => {
      const found = findLine(uid);
      const line = found && found.line;
      const answered = (lists[section] || [])[i];
      if (line && !line.card && answered && answered.card && answered.name === line.name) {
        line.card = answered.card;
        filled = true;
      }
    });
  }
  if (filled) { drawLines(); drawStats(); drawEditorHeaderIdentity(ed); }
}

/** The availability of the list being edited, from the last check (null while there's none). */
function currentAvailability() {
  const ed = editor;
  const a = ed && ed.check;
  if (!a || ed.checkError) return null;
  return a.availability ? a.availability.target : a.owned;
}

function drawCheckingState() {
  const ed = editor;
  const label = ed.dom.check && ed.dom.check.querySelector(".checking-now");
  if (label) label.hidden = !ed.checking;
  if (!ed.check) drawBar();
}

function drawCheck() {
  const ed = editor;
  const host = ed.dom.check;
  if (!host) return;
  showRowAvailability(null);
  clear(host);
  const a = ed.check;
  host.append(el("h2", { id: "h-check", class: ed.dom.panes?.wide ? "edit-pane-heading" : ed.dom.sideBody ? "sr-only" : null }, "Checks",
    el("span", { class: "checking-now sub", hidden: !ed.checking || null }, el("span", { class: "spinner spinner-small", "aria-hidden": "true" }), "checking")));
  if (ed.gone) {
    host.append(el("p", { class: "sub", text: "Not checked: this deck was deleted since you opened it (see the note at the top)." }),
      el("div", { class: "actions" }, el("button", { type: "button", class: "btn", text: "Check again", onclick: () => runCheck() })));
    return;
  }
  if (ed.checkError) {
    host.append(el("div", { class: "box box-crit" },
      el("p", { text: `The deck couldn't be checked: ${ed.checkError.message}` }),
      el("div", { class: "actions" }, el("button", { type: "button", class: "btn", text: "Check again", onclick: () => runCheck() }))));
    return;
  }
  if (!a) {
    host.append(loadingBox("Checking the deck…"));
    return;
  }
  const title = typedTitleProblem();
  const blocks = [...(title ? [{ field: "title", problem: title }] : []), ...a.blocks];
  if (a.file_changed) blocks.unshift({ problem: "This deck changed after you opened it. Use the notice above to load the latest version and re-apply your changes." });
  const version = ed.mode === "new" ? "target" : ed.version;
  const availability = currentAvailability();
  const empty = emptyList();
  if (blocks.length) {
    host.append(blocksBox(blocks, () => { editor.confirmEmpty = true; runCheck(); }));
  } else {
    const summary = empty ? "Nothing to check yet." : a.warnings.length || availability?.totals.missing
      ? "No blocking list problems." : availability
        && availability.availability_confirmed !== false && !a.inventory_stale
        && !availability.provisional_box ? "Every card is here or on the way, and the list follows the deck-building rules."
        : "The list follows the deck-building rules.";
    host.append(el("p", { class: "check-summary", text: summary }));
  }
  if (!empty && a.warnings.length) {
    host.append(el("div", { class: "box" },
      el("h3", { text: `${plural(a.warnings.length, "advisory", "advisories")} about the list` }),
      warningList(a)));
  }
  if (!empty && availability && (a.inventory_stale || availability.availability_confirmed === false
    || availability.provisional_box || availability.totals.missing)) {
    host.append(ownedPreview(availability, version, a.inventory_stale));
  }
  if (a.bracket) host.append(bracketBox(a.bracket));
  showRowAvailability(availability);
  drawSideTabs();
}

/** Each row's one badge, when its card isn't simply owned and free: "2 missing" (and, in its tooltip, the decks
 * holding copies), or "On the way". Nothing for a card that's here. */
function showRowAvailability(availability) {
  const ed = editor;
  if (!ed || !ed.dom.lines) return;
  if (ed.check?.inventory_stale || (availability?.availability_confirmed === false && !availability.provisional_box)) {
    availability = null;
  }
  for (const row of ed.dom.lines.querySelectorAll(".edit-row[data-uid]")) {
    const previous = row.querySelector(".edit-availability");
    if (previous) previous.remove();
    const found = findLine(Number(row.dataset.uid));
    const supply = found && availability && availability.rows.find((r) => r.name === resolvedLineName(found.line));
    if (!supply) continue;
    const held = supply.in_use_elsewhere.reduce((n, [, qty]) => n + qty, 0);
    const where = supply.in_use_elsewhere.map(([deck, qty]) => `${qty} in use in ${deck}`).join("; ");
    let badge = null;
    if (supply.missing > 0 && availability.provisional_box) {
      badge = status("warn", `${supply.missing} possibly missing`);
      badge.title = "Some copies are counted in a box that still needs a physical check.";
    } else if (supply.missing > 0) {
      badge = status("warn", held && supply.missing <= held ? `${supply.missing} in other decks` : `${supply.missing} missing`);
      badge.title = [`${supply.missing} missing for this list`, where].filter(Boolean).join("; ");
    } else if (supply.on_the_way > 0 && supply.owned - supply.on_the_way - held < supply.need) {
      badge = status("info", "On the way");
      badge.title = (supply.on_the_way_from || []).map(([from, qty]) => `${qty}${from ? ` from ${from}` : " on the way"}`).join("; ");
    }
    if (!badge) continue;
    badge.setAttribute("class", `${badge.getAttribute("class")} edit-availability`);
    const slot = row.querySelector(".edit-badge-slot") || row;
    slot.append(badge);
  }
}

/** The check's warnings and the exact names of affected cards. */
function checkWarnings(a) {
  const warnings = a.warnings || [];
  const cards = Array.isArray(a.warning_cards) && a.warning_cards.length === warnings.length ? a.warning_cards : null;
  return warnings.map((text, i) => ({ text,
    names: (cards && Array.isArray(cards[i]) ? cards[i] : []).filter((n) => typeof n === "string") }));
}

/** Each warning links to the affected cards. The review closes its sheet before jumping. */
function warningList(a, onJump) {
  const warnings = checkWarnings(a);
  const item = (w) => {
    const names = w.names.filter((name) => rowsNamed(name).length);
    return el("li", {}, w.text, names.length ? el("span", { class: "warn-jumps" },
      el("span", { class: "warn-jumps-label", text: "Show in the list:" }),
      names.map((name) => el("button", { type: "button", class: "chip-btn warn-jump", "aria-label": `Show ${name} in the list`,
        onclick: () => { if (onJump) onJump(); jumpToCard(name); } }, name))) : null);
  };
  return el("ul", { class: "warn-list" }, warnings.map(item));
}

/** The rows on the page for a card name, in the order they're shown. */
function rowsNamed(name) {
  const ed = editor;
  if (!ed || !ed.dom.lines) return [];
  return [...ed.dom.lines.querySelectorAll(".edit-row[data-uid]")].filter((row) => {
    const found = findLine(Number(row.dataset.uid));
    return found && (found.line.name === name || resolvedLineName(found.line) === name);
  });
}

/** Show a card's row: scroll to it, light it up and put the focus on its printing chip. A second jump to
 * the same card goes on to its next row (a card on two lines, or in the deck and the sideboard). */
function jumpToCard(name) {
  const rows = rowsNamed(name);
  if (!rows.length) {
    toast(`${name} isn't in the list any more.`);
    return;
  }
  const ed = editor;
  const at = ed.jumped && ed.jumped.name === name ? (ed.jumped.at + 1) % rows.length : 0;
  ed.jumped = { name, at };
  const row = rows[at];
  row.scrollIntoView({ block: "center" });
  row.classList.remove("flash");
  void row.offsetWidth;            // start the animation again
  row.classList.add("flash");
  const chip = row.querySelector(".chip-btn");
  if (chip) chip.focus({ preventScroll: true });
}

/** What stops a save. confirmEmpty: what "Empty the deck anyway" does, for the block that asks for it. */
function blocksBox(blocks, confirmEmpty) {
  const asks = confirmEmpty && blocks.some((b) => b.confirm === "confirm_empty");
  return el("div", { class: "box box-crit" },
    el("h3", { class: "box-head", text: `${plural(blocks.length, "problem")} ${blocks.length === 1 ? "blocks" : "block"} saving` }),
    el("ul", {}, blocks.map((b) => el("li", {},
      b.field ? `${FIELD_WORDS[b.field] || b.field}: ` : b.list === "considering" ? "Considering: " : b.section ? `${b.section}: ` : "", b.problem))),
    asks ? el("div", { class: "actions" }, el("button", { type: "button", class: "btn btn-danger",
      text: "Empty the deck anyway", onclick: confirmEmpty })) : null);
}

/** Mark the rows a block is about (the check's index is the line's place in what was sent), then the
 * rows a warning about this list names ("warning_cards"), each with what it says. */
function markRows() {
  const ed = editor;
  markEditorConsideringRows();
  if (!ed.dom.lines) return;
  for (const row of ed.dom.lines.querySelectorAll(".edit-row.is-blocked, .edit-row.is-warned")) {
    row.classList.remove("is-blocked", "is-warned");
    row.querySelectorAll(".edit-block, .edit-warn").forEach((p) => p.remove());
  }
  if (!ed.check) return;
  const list = ed.mode === "new" ? "target" : ed.version;
  for (const b of ed.check.blocks) {
    if (b.list !== list || !b.section || b.index == null) continue;
    const uid = (ed.sent[b.section] || [])[b.index];
    const row = uid && ed.dom.lines.querySelector(`.edit-row[data-uid="${uid}"]`);
    if (!row) continue;
    row.classList.add("is-blocked");
    row.append(el("p", { class: "edit-block", text: b.problem }));
  }
  for (const w of checkWarnings(ed.check)) {
    for (const name of new Set(w.names)) {
      for (const row of rowsNamed(name)) {
        row.classList.add("is-warned");
        row.append(el("p", { class: "edit-warn", text: w.text }));
      }
    }
  }
}

/** The Checks panel's bracket box (E9-S38): each thing said once, in its own sentence. The label may end in
 * its own brackets ("Bracket 1 or 2 (theme and intent decide)"), so the target is a sentence of its own, and
 * "No Game Changers." is left to the server's reason when that already says it. */
function bracketBox(b) {
  const gcs = b.game_changers || [];
  const reasons = b.reasons || [];
  const label = String(b.label || "").replace(/\.$/, "");
  const saysNone = reasons.some((r) => /^no game changers\b/i.test(String(r)));
  return el("div", { class: "box" },
    el("h3", { text: "Commander bracket" }),
    el("p", {}, el("b", { text: "The list fits: " }), `${label || "Unknown"}.`,
      b.target ? ` Target bracket: ${b.target}.` : ""),
    gcs.length ? el("p", { class: "sub" }, `Game Changers (${gcs.length}): `, gcs.map((g) => g.name).join(", "), ".")
      : saysNone ? null : el("p", { class: "sub", text: "No Game Changers." }),
    reasons.map((r) => el("p", { class: "sub", text: r })));
}

function ownedPreview(o, version = "target", inventoryStale = false) {
  const t = o.totals;
  const missing = o.rows.filter((r) => r.missing > 0).sort((a, b) => b.missing - a.missing || a.name.localeCompare(b.name));
  const coming = o.rows.filter((r) => r.labels && r.labels.on_the_way && r.labels.on_the_way.length).length;
  if (inventoryStale) return el("div", { class: "box box-warn" },
    el("h3", { text: "Collection availability is out of date" }),
    el("p", { text: `Last saved collection counts showed ${plural(t.missing, "missing copy", "missing copies")} for this draft.` }));
  if (o.provisional_box) return el("div", { class: "box box-warn" },
    el("h3", { text: "Provisional availability" }),
    el("p", { text: "Some copies are counted in a box that still needs a physical check." }),
    missing.length ? el("details", { class: "more" },
      el("summary", { text: `${plural(t.missing, "copy", "copies")} possibly missing` }),
      el("ul", { class: "sources-list" }, missing.map(r => el("li", { text: `${r.missing} × ${r.name}` })))) : null);
  if (o.availability_confirmed === false) return el("div", { class: "box box-warn" },
    el("h3", { text: "Collection availability needs checking" }),
    el("p", { text: "Current collection coverage could not be confirmed for this draft." }));
  if (!o.rows.length) {
    return el("div", { class: "box" }, el("h3", { text: "Owned vs needed" }),
      el("p", { class: "sub", text: "Only basic lands so far: they aren't counted." }));
  }
  return el("div", { class: "box" },
    el("h3", { text: "Physical copies for this list" }),
    el("p", {}, t.missing
      ? [status("warn", `${t.missing} missing`), ` ${plural(t.missing, "copy", "copies")} still to get` +
        (o.price_error || t.aud_missing == null ? "." : `, about ${ansMoney(t.aud_missing, o)} at the cheapest printings (estimate).`)]
      : [status("good", "Covered"), " Every card is available now or on the way after allowing for other built decks."],
    coming ? ` ${plural(coming, "card")} counted as on the way.` : ""),
    missing.length ? el("details", { class: "more" }, el("summary", { text: `What's missing (${missing.length})` }),
      el("ul", { class: "sources-list" }, missing.map((r) => {
        // deck-prices.js's, when the page loaded it (a page or test may load this file without it)
        const listed = !o.price_error && typeof listedPriceWords === "function" ? listedPriceWords(r, o) : null;
        return el("li", { text: `${r.missing} ${r.name}` +
          (r.aud_each != null ? ` (about ${moneyIn(r.aud_each, ansCurrency(o))} each)` : "") + (listed ? `; ${listed}` : "") });
      }))) : null,
    o.price_error ? el("p", { class: "price-note", text: `No ${editorPriceCode(o)} estimates: ${o.price_error}` })
      : el("p", { class: "price-note", text: `${editorPriceSign(o)} are estimates: Scryfall's US prices of ${o.price_date} × 1 USD = ${o.rate} ${ansCurrency(o)} (ECB rate of ${o.rate_date}).` }));
}

/** The table note's currency (E11-S53): the answer's, or with no prices the configured one; AUD reads as before. */
function editorPriceCode(o) { return typeof o.currency === "string" ? o.currency : priceCurrency(); }
function editorPriceSign(o) { return ansSign(o); }


// ------------------------------------------------------------------- saving

/** Zero removes a row on leaving its quantity input. A keyboard save can leave that input focused. */
function finishSaveQuantity(ed) {
  const input = document.activeElement;
  if (ed.dom.lines?.contains(input) && input.matches(".qty-input") && !input.editorComposing && typedQty(input.value) === 0) {
    input.blur();
  }
}

/** Save (the bar, Ctrl/Cmd+S): check the draft, then save at once and stay in the editor, unless something
 * blocks it, the deck changed since, or the check failed: the review sheet says so then. viewAfter: open
 * the deck once it's saved ("Save & view deck"). */
async function saveNow({ viewAfter = false } = {}) {
  const ed = editor;
  if (!ed || ed.readOnly || ed.saving || ed.committing || ed.promoting || ed.asking || ed.leaving || ed.profile !== state.profile?.id
    || ed.consideringUnavailable || ed.promotionUnavailable) return;
  const current = editorWriteOwner(ed);
  ed.viewAfter = viewAfter;
  const button = ed.dom.barParts && ed.dom.barParts.save;
  // Saving until the save itself has answered: a second Ctrl+S meanwhile would send the old sha again.
  ed.saving = true;
  refreshKeyboardHints();
  if (button) busy(button, ed.mode === "new" ? "Creating…" : "Saving…");
  try {
    let answer = null;
    finishSaveQuantity(ed);
    // A check replaced by a newer one (a quantity typed while it ran) isn't a failed check: check again.
    for (let tries = 0; tries < 3 && editor === ed; tries += 1) {
      const info = {};
      answer = await runCheck(ed, info);
      if (!current() || ed.asking) return;
      const seq = ed.checkSeq;
      finishSaveQuantity(ed);
      if (seq !== ed.checkSeq) { answer = null; info.superseded = true; }
      if (answer || !info.superseded) break;
    }
    if (!current()) return;
    if (button) unbusy(button);
    const title = ed.mode === "new" ? titleProblem() : null;
    if (!answer || answer.file_changed || answer.blocks.length || title || editorPromotionReviewNeeded(ed)) {
      reviewSave(answer);
      return;
    }
    const c = answer.changes;
    if (ed.mode === "edit" && !c.decklist && !c.categories && !c.considering && !c.fields.length && !(c.prose || []).length && !c.marker) {
      if (viewAfter) { ed.leaving = !isDirty(); location.hash = deckHref(ed.id, ed.version); return; }
      toast(`Nothing to save: the ${listName(ed.version, true)} and the details are as saved.`);
      return;
    }
    await doSave(null, button, { viewAfter });
  } finally {
    ed.saving = false;
    if (current()) {
      if (button?.dataset.busy) unbusy(button);
      // Checks redraw these retained controls while saving is still true. Restore their live state
      // after blocked/failed/stale reviews too, without waiting for another draft edit.
      drawBar();
    }
  }
}

/** The review sheet: what changes, the blocks, the warnings and what saving does. answer: a check's that
 * saveNow already has (else it checks again). */
async function reviewSave(answer = undefined) {
  const ed = editor;
  if (ed.readOnly) return;
  const sheet = openSheet(ed.mode === "new" ? "Create this deck?" : `Save ${ed.title}?`, { wide: true });
  const current = editorWriteOwner(ed, sheet);
  sheet.body.append(loadingBox("Checking the deck…"));
  sheetActions(sheet, [{ text: "Keep editing", onclick: () => sheet.close() }]);
  if (answer === undefined) answer = await runCheck(ed);
  if (!current()) return;
  if (!answer && ed.gone) {
    // The deck was deleted since it was loaded: nothing to save into.
    showConflict(sheet, { message: ed.gone.message, data: { conflict: ed.gone.conflict } });
    return;
  }
  if (!answer) {
    if (ed.checkError && renamedEditorConflict(sheet, ed.checkError)) return;
    clear(sheet.body).append(el("div", { class: "box box-crit" }, el("p", {
      text: `The deck couldn't be checked, so it can't be saved yet: ${ed.checkError ? ed.checkError.message : "try again."}` })));
    sheetActions(sheet, [{ text: "Try again", kind: "primary", onclick: () => { sheet.close(); reviewSave(); } },
      { text: "Keep editing", onclick: () => sheet.close() }]);
    return;
  }
  drawReview(sheet, answer);
}

/** A new deck's header fields as the review lists them ([label, words]): what creating it writes. */
function newDeckFacts() {
  const f = editor.fields;
  const kitShown = holdsKit(f.status) && mayDo("see_accessories");     // a member's deck too (E8-S25)
  return [["Title", norm("title", f.title) || "(none yet)"], ["Format", KIND_WORDS[f.kind]],
    ["Status", STATUS_WORDS[f.status]],
    ["Archetype", norm("archetype", f.archetype) || "not set"],
    kitShown ? ["Sleeves", kitName("sleeves", f.sleeves) || "not set"] : null,
    kitShown ? ["Deck box", kitName("deck_box", f.deck_box) || "not set"] : null,
    f.kind === "commander" ? ["Target bracket", fieldValueWords("target_bracket", f.target_bracket)] : null]
    .filter(Boolean);
}

function drawReview(sheet, a) {
  const ed = editor;
  const body = clear(sheet.body);
  const who = state.profile.name;
  const isNew = ed.mode === "new";
  const blocks = [...a.blocks];
  if (isNew) {
    const problem = titleProblem();
    if (problem) blocks.unshift({ field: "title", problem });
  }
  // What changes: the cards, then the header.
  const reference = ed.base.lists;
  const cardChanges = listChanges(reference, ed.lists);
  // A Sleeves or Deck box line a person-space profile can't see isn't named (taking a deck apart clears it).
  const fieldChanges = isNew ? [] : Object.entries(changedFields())
    .filter(([k]) => mayDo("see_accessories") || !KIT_FIELDS.includes(k)).map(([k, v]) => fieldChangeWords(k, v));
  const proseChanges = isNew ? [] : (a.changes.prose || []);
  const marker = !isNew && !!a.changes.marker;
  // The lines' own categories (E2-S24): a change of them alone is a save, though not a decklist change.
  const categoryEdits = isNew ? [] : categoryChanges(reference, ed.lists);
  // A draft with blocks isn't applied, so its changes can read as none: show the blocks then.
  const nothing = !isNew && !a.blocks.length && !a.changes.decklist && !a.changes.categories && !a.changes.fields.length
    && !proseChanges.length && !marker && !a.changes.considering;
  if (a.file_changed) {
    body.append(el("div", { class: "box box-warn" },
      el("h3", { text: "This deck changed after you opened it" }),
      el("p", { text: "A save from here would be refused. Load the latest version and your changes are put back on top of it; then save again. Or discard your changes and take the latest version as it is." })));
    sheetActions(sheet, [
      { text: "Load the latest and re-apply my changes", kind: "primary", onclick: (e) => reapplyLatest(sheet, null, e.currentTarget) },
      { text: "Discard my changes", kind: "discard", onclick: () => askDiscardChanges(sheet) },
      { text: "Keep editing", onclick: () => sheet.close() }]);
    return;
  }
  if (nothing) {
    body.append(el("p", {}, status("plain", "Nothing to save"),
      ` The ${listName(ed.version, true)} and the details are the same as in the saved deck.`));
    sheetActions(sheet, [{ text: "Keep editing", kind: "primary", onclick: () => sheet.close() }]);
    return;
  }
  // The reason a disabled Save cannot proceed must lead even a long change list.
  if (blocks.length) {
    body.append(blocksBox(blocks, () => {
      ed.confirmEmpty = true;
      sheet.close();
      reviewSave();
    }));
  }
  const title = isNew ? norm("title", ed.fields.title) : null;
  if (isNew) {
    body.append(el("dl", { class: "review-facts" },
      newDeckFacts().map(([k, v]) => el("div", {}, el("dt", { text: k }), el("dd", { text: v })))));
  }
  let counts = a.counts && a.counts[isNew ? "target" : ed.version];
  if (isNew && !ed.from) {
    const lines = Object.entries(ed.lists).flatMap(([section, list]) => list.map((l) => [section, l]));
    if (!lines.length) counts = null;         // "No cards yet" says it
    body.append(lines.length
      ? el("details", { class: "more" }, el("summary", { text: `The list (${plural(lines.length, "line")})` }),
        el("ul", { class: "review-list" }, lines.map(([section, l]) => el("li", { class: "review-added" },
          el("span", { class: "review-mark", "aria-hidden": "true", text: "+" }),
          `${l.qty} ${l.name}` + (l.set ? ` (${printingText(l)})` : "") + (section !== "Deck" ? ` (${sectionWords(section)})` : "")))))
      : el("p", { text: "No cards yet: you can add them after it's created." }));
  } else if (cardChanges.length) {
    const heading = isNew ? `Changes from ${ed.view.title}:` : "Changes to the planned list:";
    body.append(el("h3", { text: heading }));
    const bySection = new Map();
    for (const c of cardChanges) {
      if (!bySection.has(c.section)) bySection.set(c.section, []);
      bySection.get(c.section).push(c);
    }
    for (const [section, list] of bySection) {
      add(body, [bySection.size > 1 || section !== "Deck" ? el("h4", { class: "review-section", text: sectionTitle(section) }) : null,
        el("ul", { class: "review-list" }, list.map((c) => el("li", { class: `review-${changeKind(c)}` },
          el("span", { class: "review-mark", "aria-hidden": "true", text: { added: "+", removed: "−", changed: "~" }[changeKind(c)] }),
          changeWords(c))))]);
    }
  } else if (isNew) {
    body.append(el("p", { text: `The list is ${ed.view.title}'s, unchanged.` }));
  }
  if (categoryEdits.length) {
    body.append(el("h3", { text: "Changes to your categories:" }),
      el("ul", { class: "review-list" }, categoryEdits.map((c) => el("li", { class: "review-changed" },
        el("span", { class: "review-mark", "aria-hidden": "true", text: "~" }), categoryChangeWords(c)))));
  }
  editorConsideringReview(body, a);
  const promotionAck = editorPromotionReview(body, a, sheet);
  if (proseChanges.length || marker) {
    body.append(el("h3", { text: "Changes to the write-up:" }),
      el("ul", { class: "review-list" },
        proseChanges.length ? el("li", { class: "review-changed" },
          el("span", { class: "review-mark", "aria-hidden": "true", text: "~" }), "Notes") : null,
        marker ? el("li", { class: "review-removed" }, el("span", { class: "review-mark", "aria-hidden": "true", text: "−" }),
          "The “Decklist changed” line: the write-up is current") : null));
  }
  if (fieldChanges.length) {
    body.append(el("h3", { text: "Changes to the details:" }),
      el("ul", { class: "review-list" }, fieldChanges.map((t) => el("li", { class: "review-changed" },
        el("span", { class: "review-mark", "aria-hidden": "true", text: "~" }), t))));
  }
  if (counts) {
    const kind = currentKind();          // counts.main is the Deck, plus the commander of a Commander deck
    body.append(el("p", { class: "sub", text: `After saving: ${plural(counts.main, "card")}` +
      (kind === "commander" ? " with the commander" : " in the deck") +
      (counts.sideboard ? `, ${counts.sideboard} in the sideboard` : "") + "." }));
  }
  if (a.warnings.length) {
    const list = warningList(a, () => sheet.close());
    body.append(el("div", { class: "box box-warn" },
      el("h3", { text: `Worth a look first (${a.warnings.length})` }),
      el("p", { class: "sub", text: "These don't stop the save." }),
      a.warnings.length > 4 ? el("details", { class: "more" }, el("summary", { text: "Show them" }), list) : list));
  }
  const slug = isNew ? slugOf(title || "") : null;
  const space = isNew ? (editor.space || HOME_SPACE) : HOME_SPACE;
  const newId = slug ? (space !== HOME_SPACE ? `${space}/` : "") + `${ed.fields.kind}/${slug}` : null;
  body.append(el("div", { class: "what-saving-does" },
    el("h3", { text: "Saving" }),
    el("ul", { class: "sources-list" },
      el("li", { text: !isNew ? `Saves ${ed.title} in Deck Lab. Only the parts Deck Lab looks after change; the write-up around them stays as it is.`
        : newId ? `Creates the deck ${newId} in Deck Lab with this list and its details.`
          : "Creates the deck in Deck Lab with this title, list and details." }),
      !isNew && a.changes.decklist && !marker ? el("li", { text: "Adds a line saying the list changed in Deck Lab today, so the write-up (the Notes tab) can be brought up to date later." }) : null,
      el("li", { text: `The change is kept in the deck's history, under your name (${who}).` }))));
  sheetActions(sheet, [
    { text: isNew ? "Create" : "Save", kind: "primary", disabled: blocks.length > 0 || promotionAck, value: "save",
      onclick: (e) => doSave(sheet, e.currentTarget, { viewAfter: !!ed.viewAfter }) },
    { text: "Keep editing", onclick: () => sheet.dismiss() }]);
}

/** Save the draft. sheet: the review sheet it was asked from, or null (saved straight from the bar). After a
 * save the editor reloads the saved deck in place with a toast, or with viewAfter opens the deck page. */
async function doSave(sheet, button, { viewAfter = false } = {}) {
  const ed = editor;
  const current = editorWriteOwner(ed, sheet);
  if (!current() || ed.committing || ed.asking || ed.consideringUnavailable || ed.promotionUnavailable
    || ed.promoting || editorPromotionReviewNeeded(ed)) return;
  if (ed.keptBusy) { toast("Wait for the kept draft check before saving this deck."); return; }
  const page = ed.dom.page, focus = document.activeElement, beforeDismiss = sheet?.beforeDismiss;
  const body = ed.mode === "new" ? { title: norm("title", ed.fields.title), ...draftBody() } : draftBody();
  // The pre-save check stays editable. Once the submitted list is frozen, keep edits out
  // until the server replies with the list that will replace this editor.
  ed.committing = true;
  page?.setAttribute("inert", "");
  if (sheet) {
    sheet.beforeDismiss = () => false;
    sheet.body.setAttribute("inert", "");
  }
  if (button) busy(button, "Saving…");
  let answer, failure;
  try {
    answer = await apiWrite(ed.mode === "new" ? "/api/decks" : "/api/deck/save", body);
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    failure = e;
  } finally {
    if (ed.undo) await Promise.race([ed.undo.promise, sleep(1500)]);
    ed.committing = false;
    page?.removeAttribute("inert");
    if (sheet) {
      sheet.beforeDismiss = beforeDismiss;
      sheet.body.removeAttribute("inert");
    }
    if (button) unbusy(button);
    if (!sheet && current() && document.activeElement === document.body && page?.contains(focus)) {
      focus.focus({ preventScroll: true });
    }
  }
  if (failure) {
    if (!current()) return;
    const e = failure;
    if (!sheet) {
      // Saved from the bar: the review sheet says what went wrong.
      sheet = openSheet(ed.mode === "new" ? "Create this deck?" : `Save ${ed.title}?`, { wide: true });
    }
    if (e.status === 409 && ed.mode === "edit") return showConflict(sheet, e);
    const blocks = e.data && e.data.blocks;
    clear(sheet.body).append(el("div", { class: "box box-crit" },
      el("h3", { text: ed.mode === "new" && e.status === 409 ? "That title is taken" : "It wasn't saved" }),
      el("p", { text: e.message + (e.status && !blocks && e.status !== 409 ? ` (error ${e.status})` : "") }),
      blocks ? el("ul", {}, blocks.map((b) => el("li", { text: b.problem }))) : null));
    sheetActions(sheet, [
      e.status >= 500 || e.status === 0 ? { text: "Try again", kind: "primary", onclick: () => { sheet.close(); saveNow({ viewAfter }); } } : null,
      { text: "Keep editing", kind: e.status >= 500 || e.status === 0 ? "" : "primary", onclick: () => {
        sheet.close();
        if (ed.mode === "new" && e.status === 409) { const t = document.getElementById("f-title"); if (t) t.focus(); }
      } }]);
    if (blocks) { ed.check = { warnings: [], ...(ed.check || {}), blocks }; drawCheck(); markRows(); drawBar(); }
    return;
  }
  // A stale save response belongs to the page and profile that requested it.
  if (!current()) {
    ed.confirmedSave = answer;
    return;
  }
  invalidateLibrary();               // the library's counts changed
  // The draft kept for later that this editor resumed or kept is published now: gone from every device.
  // Never waited for: the editor started below reads its kept draft once the discard has settled.
  const published = typeof discardKeptAfterSave === "function" ? discardKeptAfterSave(ed) : null;
  const removed = removeDraft(ed);
  if (removed && viewAfter) {
    ed.leaving = true;
    toast("");                          // an older note would cover the box about the save
    const hash = deckHref(answer.id, ed.mode === "new" ? "target" : ed.version);
    state.saved = { hash, answer, version: ed.version, mode: ed.mode, profile: ed.profile };
    state.scroll.delete(hash);          // open the deck at the top, where the box about the save is
    if (sheet) sheet.close();
    location.hash = hash;
    return;
  }
  // Stay in the editor, on the saved deck. When this browser couldn't remove the old draft, continue from
  // the save's exact answer without replaying the old draft or saving again; cleanup is retried before any
  // later draft or navigation.
  const oldKey = removed ? null : ed.pendingDraftKey || draftKey(ed);
  if (sheet) sheet.close();
  const version = ed.mode === "new" ? "target" : ed.version;
  const created = ed.mode === "new";
  const keep = { side: ed.side, look: ed.look, tab: ed.tab, detailsOpen: ed.detailsOpen };
  history.replaceState(history.state, "", editHref(answer.id, version));
  clearTimeout(ed.checkTimer);
  clearTimeout(ed.draftTimer);
  ed.leaving = true;
  startEditor({ mode: "edit", view: answer.deck, version, restoreDraft: false, pendingDraftKey: oldKey,
    keptAfter: published, deviceDrafts: ed.deviceDrafts });
  Object.assign(editor, keep);
  drawEditor();
  if (!removed) {
    toast("The deck was saved in Deck Lab. This browser couldn't remove its old draft; the saved version is open below.");
    return;
  }
  const words = created ? `${answer.title} is created.` : answer.changed === false ? "Nothing needed saving." : `Saved ${answer.title}.`;
  showToast(words, { undoText: "View deck", undo: () => { location.hash = deckHref(answer.id, version); } });
}

function showConflict(sheet, error) {
  if (renamedEditorConflict(sheet, error)) return;
  const c = (error.data && error.data.conflict) || {};
  if (c.reason === "deleted") {
    // Nothing to load and re-apply onto: the deck was deleted.
    // The check's 409 (or a save's) leads here too; the editor's banner says the same.
    const ed = editor;
    if (ed && !ed.gone) {
      ed.gone = { message: error.message, conflict: c };
      drawBanners();
    }
    sheet.heading.textContent = GONE_TITLE;
    clear(sheet.body).append(
      el("div", { class: "box box-warn" }, el("p", { text: error.message.replace(/ Your changes weren't saved\.$/, "") })),
      el("p", { text: `Nothing was saved. ${GONE_WORDS}` }));
    sheetActions(sheet, [...goneActions(sheet), { text: "Keep editing", onclick: () => sheet.close() }]);
    return;
  }
  sheet.heading.textContent = "The deck changed after you opened it";
  clear(sheet.body).append(
    el("div", { class: "box box-warn" }, el("p", { text: error.message.replace(/ Your changes weren't saved\.$/, "") })),
    el("p", { text: "Nothing was saved. Your changes are still in this open editor." }),
    el("p", { text: "Load the latest version and your changes are put back on top of it (what you added, took out or changed, card by card, and the details you changed). You'll see the result before saving again." }));
  sheetActions(sheet, [
    { text: "Load the latest and re-apply my changes", kind: "primary", onclick: (e) => reapplyLatest(sheet, error, e.currentTarget) },
    { text: "Discard my changes", kind: "discard", onclick: () => askDiscardChanges(sheet) }]);
}

async function reapplyLatest(sheet, error, button) {
  const ed = editor;
  const current = editorWriteOwner(ed, sheet);
  if (!current()) return;
  if (button) busy(button, "Loading the latest...");
  let view;
  try {
    view = await api(`/api/deck/edit?id=${encodeURIComponent(ed.id)}`);
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    if (button) unbusy(button);
    if (!current()) return;
    toast(`The latest version couldn't be loaded: ${e.message}`);
    return;
  }
  if (!current()) return;
  if (view.id !== ed.id) {
    if (!sheet) sheet = openDeckRetirementSheet({ title: "This deck has been renamed" });
    renamedEditorConflict(sheet, new ApiError(409, "This deck was renamed while the latest version was loading.",
      { canonical_id: view.id, conflict: { reason: "renamed" } }));
    return;
  }
  if (!view.editable) {
    if (sheet) sheet.close();
    toast(view.why_not || "This deck can't be edited any more.");
    return;
  }
  const mine = { lists: ed.lists, fields: ed.fields, ...editorKitSnapshot(ed),
    prose: ed.prose, markCurrent: ed.markCurrent, ...editorConsideringSnapshot(ed) };
  const notes = rebase(ed, view, mine, ed.base);
  ed.notice = { kind: "reapplied", why: error ? error.message : null, notes };
  ed.check = null;
  if (sheet) sheet.close();
  syncSections();
  drawEditor();
  changed({ list: false });
  saveDraft(ed);
  window.scrollTo(0, 0);
  $("#main").focus({ preventScroll: true });
  return true;
}

/** Drop the changes made here and load the deck as it's saved now. sheet: the one asking, or null. */
function discardChanges(sheet) {
  const ed = editor;
  if (!removeDraft(ed)) return;
  ed.leaving = true;
  if (sheet) sheet.close();
  toast("Your changes were discarded: this is the deck as it is now.");
  route();
}
