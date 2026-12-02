/* Deck Lab's editor: Paste/replace and Start from workflows (E11-S37), and a new deck started from a
 * commander (#/new?kind=commander&commander=<name>: Commanders we could build's New deck from it, E9-S28).
 * Loaded directly after editor-cards.js and editor-edhrec.js. These functions use the editor state,
 * list/draft helpers and sheets from editor.js, changed() from editor-screen.js,
 * Deck details from editor-details.js, and Add controls from editor-cards.js.
 * Shared state and viewport listeners stay in their existing owners.
 */
"use strict";

// ------------------------------------------------------------------ pasting

/** Lists with sections' lines merged in (the same printing in the same section goes on one line), as a copy. */
function mergedLists(lists, sections) {
  const out = copyList(lists);
  for (const [name, lines] of Object.entries(sections)) {
    const section = name === "Commander" && currentKind() !== "commander" ? "Deck" : name;
    const into = out[section] || (out[section] = []);
    for (const line of lines) {
      const same = into.find((l) => lineKey(l) === lineKey(line));
      if (same) same.qty = Math.min(MAX_COPIES, same.qty + line.qty);
      else placeLine(into, newLine(line));
    }
  }
  return out;
}

/** The pasted sections as the whole list (Replace). */
function replacedLists(sections) {
  return mergedLists({}, sections);
}

function openDeckLinkImport(fallbackText = "") {
  const ed = editor;
  if (!editorKeyboardCurrent(ed) || ed.saving || ed.asking || ed.leaving) return null;
  const sheet = openSheet("Import a deck link", {wide: true});
  const owner = editorImportOwner(ed, sheet);
  const input = el("input", {id: "deck-import-url", type: "url", maxlength: "500", autocomplete: "off",
    spellcheck: "false", autocapitalize: "off"});
  const result = el("p", {class: "form-error", "aria-live": "polite"});
  const review = el("button", {type: "submit", class: "btn btn-primary", text: "Review the deck"});
  const paste = el("button", {type: "button", class: "btn", text: "Paste a list", onclick: event => {
    if (!editorImportHere(owner, event.currentTarget)) return;
    sheet.close();
    openPaste(fallbackText ? {text: fallbackText} : null);
  }});
  const form = el("form", {id: "deck-import-link", novalidate: true},
    el("label", {class: "field", for: input.id}, el("span", {text: "Public Moxfield or Archidekt deck URL"}), input),
    result);
  let sequence = 0;
  input.addEventListener("input", () => {
    sequence += 1;
    result.textContent = "";
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!editorImportHere(owner, review)) return;
    const link = input.value.trim(), request = ++sequence;
    if (!link) {
      result.textContent = "Paste a link to the deck first.";
      return;
    }
    result.textContent = "";
    busy(review, "Reading deck…");
    try {
      const answer = await apiWrite("/api/decklist/parse", {link, context: editorImportContext(ed)});
      if (!editorImportHere(owner) || sequence !== request) return;
      sheet.close();
      openPaste({text: answer.source_text, title: "Review imported list", answer});
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (editorImportHere(owner) && sequence === request) result.textContent = error.message;
    } finally {
      if (review.isConnected) unbusy(review);
    }
  });
  review.setAttribute("form", "deck-import-link");
  sheet.body.append(form);
  sheet.foot.append(el("button", {type: "button", class: "btn", text: "Cancel", onclick: () => sheet.close()}), paste, review);
  input.focus();
  return sheet;
}

function openPaste(seed = null) {
  const ed = editor;
  if (!editorKeyboardCurrent(ed) || ed.saving || ed.asking || ed.leaving) return null;
  const seeded = seed && typeof seed.text === "string" ? seed : null;
  const sheet = openSheet(seeded?.title || "Paste a list", { wide: true });
  const owner = editorImportOwner(ed, sheet);
  const area = el("textarea", { id: "paste-text", class: "paste-area", rows: 9, spellcheck: "false",
    autocapitalize: "off", autocomplete: "off",
    placeholder: "Deck\n4 Llanowar Elves (FDN) 227\n2 Lightning Bolt\n9 Forest\n\nSideboard\n2 Negate (FDN) 47" });
  const result = el("div", { class: "paste-result", "aria-live": "polite" }), choiceHost = el("div", {class: "paste-choices"});
  let parsed = null, choices = null, parseSequence = 0;
  let mode = "add";
  const has = Object.values(ed.lists).some((lines) => lines.length);
  sheet.body.append(el("label", { class: "field", for: "paste-text" },
    el("span", { text: seeded?.answer ? "Imported list text" : "Text from Arena, MTGO, Moxfield or ManaBox" }), area));
  if (!seeded?.answer && !seeded?.check) sheet.body.append(el("button", {type: "button", class: "btn btn-quiet", text: "Import a deck link…",
    onclick: event => {
      if (!editorImportHere(owner, event.currentTarget)) return;
      sheet.close();
      openDeckLinkImport(area.value);
    }}));
  sheet.body.append(choiceHost, result);
  const checkButton = el("button", { type: "button", class: "btn btn-primary", text: "Check the list" });
  const applyButton = el("button", { type: "button", class: "btn btn-primary", hidden: true });
  sheet.foot.append(el("button", { type: "button", class: "btn", text: "Cancel", onclick: () => sheet.close() }),
    checkButton, applyButton);
  area.addEventListener("input", () => {
    parseSequence += 1;
    if (!parsed) return;
    parsed = null; choices = null; clear(choiceHost);
    applyButton.hidden = true;
    checkButton.hidden = false;
    clear(result);
  });

  async function check() {
    if (!editorImportHere(owner, checkButton)) return;
    if (!area.value.trim()) {
      clear(result).append(el("p", { class: "form-error", text: "Paste or type a list first." }));
      return;
    }
    busy(checkButton, "Checking…");
    const written = area.value, request = ++parseSequence;
    try {
      const answer = await apiWrite("/api/decklist/parse", { text: written, context: editorImportContext(ed) });
      if (!editorImportHere(owner) || request !== parseSequence || written !== area.value) return;
      presentParsed(answer);
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      if (editorImportHere(owner) && request === parseSequence)
        clear(result).append(el("div", { class: "box box-crit" }, el("p", { text: `The list couldn't be read: ${e.message}` })));
    } finally {
      unbusy(checkButton);
    }
  }

  function presentParsed(answer) {
    parsed = answer;
    choices = editorImportChoices(ed, parsed.sections, parsed);
    drawEditorImportChoices(choiceHost, choices, () => { if (editorImportHere(owner)) drawParsed(); });
    drawParsed();
  }

  function fixLine(u, name, control) {
    if (!editorImportHere(owner, control)) return;
    const rows = area.value.replace(/\r\n?/g, "\n").split("\n");
    const row = rows[u.line - 1] || "";
    rows[u.line - 1] = row.includes(u.name) ? row.replace(u.name, name) : `${u.qty} ${name}`;
    area.value = rows.join("\n");
    parsed = null; choices = null; clear(choiceHost);
    check();
  }

  function drawParsed() {
    if (!editorImportHere(owner) || !parsed) return;
    const p = parsed;
    updateEditorImportMarks(choices, mode);
    const selected = editorImportSections(choices);
    const selectedCards = Object.values(selected).flat().reduce((n, line) => n + line.qty, 0);
    const after = mode === "replace" ? replacedLists(selected) : mergedLists(ed.lists, selected);
    const diff = listChanges(ed.lists, after);
    const modeSwitch = has && p.count.lines ? el("div", { class: "segmented", role: "group", "aria-label": "What to do with the list" },
      [["add", "Add to the list"], ["replace", "Replace the list"]].map(([key, label]) => el("button", { type: "button",
        "aria-pressed": String(mode === key), onclick: event => { if (editorImportHere(owner, event.currentTarget)) {mode = key; drawParsed();} } }, label))) : null;
    const shown = diff.slice(0, 40);
    const kinds = diff.reduce((m, c) => { m[changeKind(c)] = (m[changeKind(c)] || 0) + 1; return m; }, {});
    const summary = [kinds.added ? `${kinds.added} added` : "", kinds.removed ? `${kinds.removed} taken out` : "",
      kinds.changed ? `${kinds.changed} changed` : ""].filter(Boolean).join(" · ");
    add(clear(result), [
      p.count.lines ? null : el("p", {}, status("warn", "Nothing to add"), " No line of the list names a card Deck Lab knows."),
      p.unknown.length ? el("div", { class: "box box-crit" },
        el("h3", { text: `Not card names Deck Lab knows (${p.unknown.length}): left out` }),
        el("ul", {}, p.unknown.map((u) => el("li", {},
          el("span", { text: `Line ${u.line}: ${u.text}. ` }),
          u.suggestions.length
            ? ["Did you mean ", u.suggestions.map((s, i) => [i ? " or " : "",
              el("button", { type: "button", class: "chip-btn", text: s, onclick: event => fixLine(u, s, event.currentTarget) })]), "?"]
            : "No close match: check the spelling.")))) : null,
      p.errors.length ? el("div", { class: "box box-warn" },
        el("h3", { text: `Lines that aren't cards (${p.errors.length}): skipped` }),
        el("ul", {}, p.errors.map((e) => el("li", { text: `Line ${e.line}: ${e.text}. ${capitalise(e.error)}.` })))) : null,
      p.warnings.length ? warningsBox(p.warnings, "Notes") : null,
      modeSwitch,
      summary ? el("p", { class: "paste-summary" }, el("b", { text: summary })) : null,
      diff.length ? el("ul", { class: "review-list paste-diff" }, shown.map((c) => el("li", { class: `review-${changeKind(c)}` },
        el("span", { class: "review-mark", "aria-hidden": "true", text: { added: "+", removed: "−", changed: "~" }[changeKind(c)] }),
        changeWords(c)))) : p.count.lines ? el("p", { class: "sub", text: "The list already has these cards." }) : null,
      diff.length > shown.length ? el("p", { class: "sub", text: `and ${diff.length - shown.length} more changes` }) : null]);
    applyButton.hidden = !selectedCards || (!diff.length && mode === "add");
    checkButton.hidden = !!p.count.lines;
    applyButton.textContent = mode === "replace" ? "Replace the list" : `Add ${plural(selectedCards, "card")}`;
    applyButton.className = "btn btn-primary" + (mode === "replace" ? " btn-danger" : "");
  }

  checkButton.addEventListener("click", check);
  applyButton.addEventListener("click", event => {
    if (!parsed || !choices || !editorImportHere(owner, event.currentTarget)) return;
    const selected = editorImportSections(choices);
    const left = parsed.unknown.length;
    const n = Object.values(selected).flat().reduce((total, line) => total + line.qty, 0);
    if (!n) return;
    if (mode === "replace") replaceLines(selected);
    else mergeLines(selected);
    sheet.close();
    // The toast's Undo takes back this paste only: after any later change it would undo that instead.
    const before = ed.history[ed.history.length - 1];
    const after = ed.snap;
    showToast((mode === "replace" ? `Replaced the list with ${plural(n, "card")}` : `Added ${plural(n, "card")}`) +
      (left ? `; ${plural(left, "line")} with unknown names left out.` : "."), { undo: () => {
      if (editor === ed && ed.snap === after && ed.history[ed.history.length - 1] === before) undoLast();
      else toast("Other changes came after the paste, so it can't be undone on its own: Ctrl+Z takes changes back one at a time.");
    } });
  });
  if (seeded) area.value = seeded.text;
  area.focus();
  if (seeded?.answer) presentParsed(seeded.answer);
  else if (seeded?.check) check();
  return sheet;
}

/** Add lines to the list: the same printing in the same section goes on one line. */
function mergeLines(sections) {
  const ed = editor;
  ed.lists = mergedLists(ed.lists, sections);
  return afterBulkChange(sections);
}

/** The list becomes these sections. */
function replaceLines(sections) {
  const ed = editor;
  ed.lists = replacedLists(sections);
  ed.removed = [];
  return afterBulkChange(sections);
}

function afterBulkChange(sections) {
  const ed = editor;
  ed.lastAdded = null;
  syncSections();
  if (ed.dom.addTo) drawAddTo();
  changed();
  return Object.values(sections).reduce((n, lines) => n + lines.reduce((m, l) => m + l.qty, 0), 0);
}


// --------------------------------------------------------------- starting from

/** A new Commander deck started from a commander (E9-S28's New deck from it): the card goes in the Commander
 * section as one change (one Undo step, kept in the draft), titled with its name when the title is empty.
 * A draft of a new deck already holding cards is kept as it is, and says why the commander wasn't added.
 * The route has already consumed commander= so reloading restores the draft. */
async function startFromCommander(name, partner = null, keptRead = null) {
  const ed = editor, initial = ed.snap;
  const current = () => editorKeyboardCurrent(ed) && ed.mode === "new" && ed.snap === initial
    && !ed.saving && !ed.asking && !ed.leaving && !document.querySelector("dialog[open]");
  await keptRead;
  if (!current()) return false;
  const names = partner && partner !== name ? [name, partner] : [name];
  if (ed.notice || ed.kept?.draft || isDirty() || Object.values(ed.lists).some(list => list.length)) {
    const already = names.every((n) => (ed.lists.Commander || []).some((l) => l.name === n));
    if (!already) toast(`Your unsaved new deck is still here, so ${names.join(" and ")} ${names.length > 1 ? "weren't" : "wasn't"} added. Save or discard it, then start from the commander again.`);
    return false;
  }
  const found = [];
  for (const n of names) {
    let answer;
    try {
      answer = await api(`/api/cards/search?q=${encodeURIComponent(n)}&limit=20&detail=1`, { wakeHop: false });
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      if (current()) toast(`${n} couldn't be looked up: ${e.message}`);
      return false;
    }
    if (!current()) return false;
    const card = Array.isArray(answer?.cards) ? answer.cards.find(c => c?.name === n) : null;
    if (!card) { toast(`${n} isn't a card Deck Lab knows. Add the commander with the search.`); return false; }
    found.push(card);
  }
  if (ed.fields.kind !== "commander") setField("kind", "commander", false);
  if (!norm("title", ed.fields.title)) {
    const both = names.map((n) => n.split(" // ")[0].split(",")[0]).join(" and ");
    ed.fields.title = names.length > 1 && both.length <= 100 ? both : name.split(" // ")[0];
  }
  if (found.length === 1) {
    ed.addSection = "Commander";
    addCard(found[0], "Commander");
  } else {
    // A pair (E9-S28's third slice): both commanders go in as one change, one Undo step.
    const lines = ed.lists.Commander || (ed.lists.Commander = []);
    for (const c of found) {
      const d = c.default;
      placeLine(lines, newLine({ qty: 1, name: c.name, set: d && d.set, number: d && d.number,
        finish: d ? d.finish : "nonfoil", card: cardData(c) }));
    }
    ed.addSection = "Deck";
    syncSections();
    changed();
    toast(`${names.join(" and ")} are the commanders. New cards go to ${sectionTitle("Deck")} now.`);
  }
  drawDetails();
  return true;
}

/** The starting choices share the usual editor, import review and collection readers. */
function startFromPart() {
  const ed = editor;
  const inventory = seesInventory(ed.space);
  const act = (name, action) => el("button", {type: "button", class: "btn", text: name,
    onclick: event => { if (editorKeyboardCurrent(ed) && event.currentTarget.isConnected) action(); } });
  return el("div", { class: "empty edit-start" },
    el("div", { class: "actions" },
      act("Start empty", openEditorSearchDock),
      act("Import a list", () => openPaste({text: "", title: "Import a list"})),
      inventory && createTargets().some(target => target.space === ed.space)
        ? act("Build from my cards", () => openEditorCollectionStarter(ed)) : null),
    el("details", {class: "more"}, el("summary", {text: "Other ways to start"}),
      el("div", {class: "actions"},
        act("Copy another deck’s planned list", openDeckStart),
        act("Use a published precon list", openPreconStart),
        inventory && ed.space === ownSpace() ? el("a", {class: "btn", text: "I own this precon",
          href: ownedPreconHref(ed.space)}) : null),
      inventory ? el("p", {class: "sub", text: "Use a published list to start a draft and test the saved deck in Analysis. Record an owned precon to add its cards to your collection."}) : null));
}

function openEditorCollectionStarter(ed) {
  if (!editorKeyboardCurrent(ed) || ed.mode !== "new" || ed.from || ed.saving || ed.asking || ed.leaving
      || !seesInventory(ed.space) || Object.values(ed.lists).some(lines => lines.length)
      || !createTargets().some(target => target.space === ed.space)) return null;
  const sheet = colOpenSheet("Build from my cards"), owner = editorImportOwner(ed, sheet), initial = ed.snap;
  const choose = (text, action) => el("button", {type: "button", class: "btn", text, onclick: event => {
    if (!editorImportHere(owner, event.currentTarget) || ed.snap !== initial) return;
    sheet.close();
    action();
  }});
  sheet.body.append(el("p", {class: "sub", text: `Find a starting list using copies recorded in ${colWhose(ed.space)}.`}),
    el("div", {class: "actions"},
      choose("Find cards to add", () => openEditorSearchDock("collection")),
      ed.fields.kind === "commander" ? choose("Find commanders", () => openEditorCommanderCandidates(ed)) : null,
      choose("Find precons I can build", () => openCoverageSheet({space: ed.space, profile: ed.profile,
        token: owner.token, root: owner.page}))));
  return sheet;
}

/** Choose in the current editor so a title or other draft details stay in place. */
function openEditorCommanderCandidates(ed) {
  if (!editorKeyboardCurrent(ed) || ed.mode !== "new" || ed.fields.kind !== "commander" || ed.from
      || Object.values(ed.lists).some(lines => lines.length) || !seesInventory(ed.space)
      || !createTargets().some(target => target.space === ed.space)) return null;
  const sheet = colOpenSheet("Commanders we could build", { wide: true });
  const owner = editorImportOwner(ed, sheet), initial = ed.snap;
  const ownsReply = () => editorImportHere(owner, null, true, false) && ed.snap === initial;
  return commanderCandidatesSheet(ed.space, sheet, ownsReply, candidate => {
    if (!editorImportHere(owner) || ed.snap !== initial) return;
    const faces = candidateFaces(candidate);
    sheet.close();
    if (!norm("title", ed.fields.title)) {
      const names = faces.map(face => face.name.split(" // ")[0]);
      ed.fields.title = (names.length === 1 ? names[0] : names.map(n => n.split(",")[0]).join(" and ")).slice(0, 100);
    }
    ed.addSection = "Deck";
    mergeLines({ Commander: faces.map(face => ({ qty: 1, name: face.name, card: face.card })) });
    drawDetails();
  });
}

/** A sheet with a search box and a list of choices drawn by find(text) → Promise<[{label, sub, value}]>.
 * words: what it says while it looks ("Looking for precons…"), what failed ("The precons", for loadFailed),
 * none (nothing at all) and noMatch(text) (nothing for that search). */
function choiceSheet(title, placeholder, words, find, onPick) {
  const ed = editor;
  if (!editorKeyboardCurrent(ed) || ed.saving || ed.asking || ed.leaving) return null;
  let seq = 0, pick = 0, timer = 0, listRequest, sourceRequest;
  const clearRequests = () => {
    clearTimeout(timer);
    listRequest?.abort();
    sourceRequest?.abort();
  };
  const sheet = colOpenSheet(title, { wide: true, onClose: clearRequests });
  const owner = editorImportOwner(ed, sheet), initial = ed.snap;
  const here = (sequence, control = null) => sequence === seq && ed.snap === initial && editorImportHere(owner, control);
  const input = el("input", { type: "search", class: "search-input", placeholder, "aria-label": placeholder, autocomplete: "off" });
  const list = el("ul", { class: "choice-list", "aria-live": "polite" });
  const error = el("div", {class: "form-error", role: "alert"});
  const run = async () => {
    const mine = ++seq;
    if (!here(mine)) return;
    clearRequests();
    const request = listRequest = new AbortController();
    clear(list).append(el("li", {}, loadingBox(words.looking, { small: true })));
    const q = input.value.trim();
    let items;
    try {
      items = await find(q, request.signal);
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      if (here(mine)) clear(list).append(el("li", {}, loadFailed(words.what, e, () => run())));
      return;
    }
    if (!here(mine)) return;
    clear(list).append(...(items.length ? items.map((item) => el("li", {}, el("button", { type: "button", class: "choice-item",
      onclick: async event => {
        const button = event.currentTarget;
        if (!here(mine, button)) return;
        const selection = ++pick;
        sourceRequest?.abort();
        const request = sourceRequest = new AbortController();
        const current = () => selection === pick && here(mine) && button.isConnected;
        const focused = document.activeElement === button;
        error.textContent = "";
        busy(button, "Loading…");
        try {
          if (await onPick(item.value, current, request.signal)) sheet.close();
        } catch (e) {
          if (!(e instanceof ApiError)) throw e;
          if (current()) error.textContent = e.message;
        } finally {
          if (button.isConnected) {
            unbusy(button);
            if (focused && current() && document.activeElement === document.body) button.focus();
          }
        }
      } },
    el("b", { text: item.label }), item.sub ? el("small", { text: item.sub }) : null)))
      : [el("li", {}, q ? emptyBox(words.noMatch(q), el("button", { type: "button", class: "btn btn-quiet", text: "Clear the search",
        onclick: () => { input.value = ""; clearTimeout(timer); run(); input.focus(); } }))
        : emptyBox(words.none))]));
  };
  input.addEventListener("input", () => {
    seq++;
    clearRequests();
    error.textContent = "";
    clear(list);
    timer = setTimeout(run, 250);
  });
  sheet.body.append(input, error, list);
  sheetActions(sheet, [{ text: "Cancel", onclick: () => sheet.close() }]);
  input.focus();
  run();
  return sheet;
}

/** A former trial bookmark opens the ordinary list picker after the editor has restored its drafts. */
async function openBookmarkedPreconStart(keptRead) {
  const ed = editor;
  await keptRead;
  if (!editorKeyboardCurrent(ed) || ed.saving || ed.asking || ed.leaving
      || document.querySelector("dialog[open]")) return;
  if (ed.notice || ed.kept?.draft || isDirty()) {
    toast("Review your existing new-deck draft before starting another deck.");
    return;
  }
  openPreconStart();
}

/** Put the validated published list into the editor draft. */
function openPreconStart() {
  const ed = editor;
  return choiceSheet("Use a published precon list", "Search precons, e.g. Goblins", { looking: "Looking for precons…", what: "The precons",
    none: "No precons found.", noMatch: (q) => `No precons have “${q}” in their name.` }, async (q, signal) => {
    const a = await api(`/api/precons${q ? `?q=${encodeURIComponent(q)}` : ""}`, { signal, wakeHop: false });
    if (!Array.isArray(a?.decks)) throw new ApiError(0, "The published precon choices could not be read.");
    return a.decks.map((d) => ({ label: d.name, sub: [d.set_name || d.code?.toUpperCase(), d.type, d.released].filter(Boolean).join(" · "),
      value: d }));
  }, async (deck, here, signal) => {
    const p = await api(`/api/precons/list?file=${encodeURIComponent(deck.file)}`, { signal, wakeHop: false });
    if (!here()) return false;
    const sections = Object.values(p?.lists || {});
    if (!["casual", "commander"].includes(p?.kind) || typeof p.title !== "string" || !p.title.trim() ||
        !sections.every(lines => Array.isArray(lines) && lines.every(line =>
          typeof line?.name === "string" && Number.isSafeInteger(line.qty) && line.qty > 0)) ||
        !sections.some(lines => lines.length > 0)) {
      throw new ApiError(0, "Deck Lab did not receive the complete published list.");
    }
    if (!norm("title", ed.fields.title)) ed.fields.title = p.title;
    if (!ed.from && p.kind && p.kind !== ed.fields.kind) setField("kind", p.kind, false);
    const n = mergeLines(p.lists);
    drawDetails();
    toast(`Started from ${deck.name}: ${plural(n, "card")}.`);
    return true;
  });
}

/** "Another deck": any deck in the library; its planned list goes into the new deck (it stays as it is). */
function openDeckStart() {
  return choiceSheet("Copy another deck’s planned list", "Search decks", { looking: "Looking for decks…", what: "The decks",
    none: "No decks yet.", noMatch: (q) => `No decks have “${q}” in their title.` }, async (q, signal) => {
    const library = state.library || await api("/api/decks", { signal, wakeHop: false });
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return (library.decks || []).filter((d) => words.every((w) => d.title.toLowerCase().includes(w)))
      .slice(0, 40).map((d) => ({ label: d.title, sub: d.format || FORMAT_WORDS[d.kind] || "", value: d }));
  }, async (deck, here, signal) => {
    const view = await api(`/api/deck/edit?id=${encodeURIComponent(deck.id)}`, { signal, wakeHop: false });
    if (!here()) return false;
    const n = mergeLines(view.lists.target || {});
    toast(`Started from ${deck.title}: ${plural(n, "card")}.`);
    return true;
  });
}
