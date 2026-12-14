/* Find collection substitutes for a missing card and try one in the current draft. */
"use strict";

const SWAP_SECTIONS = ["Deck", "Sideboard"];      // where a missing card may be swapped (lib/decks/swaps.py)

function swapsAvailableFor(line) {
  const ed = editor;
  if (!ed || ed.mode !== "edit" || ed.version !== "target" || !seesInventory(ed.space)) return false;
  const found = findLine(line.uid);
  if (!found || !SWAP_SECTIONS.includes(found.section)) return false;
  const name = resolvedLineName(line);
  if (["Commander", "Companion"].some(section => ed.lists[section]?.some(other => resolvedLineName(other) === name))) return false;
  const a = currentAvailability();
  const row = a && (a.rows || []).find((r) => r.name === name);
  return Boolean(row && swapSectionShortage(ed.lists, found.section, name, row.missing) > 0);
}

/** "Creature, red, mana value 3–5" (a land: "Land, red and green"). */
function swapLooksFor(entry) {
  const type = entry.type ? entry.type[0].toUpperCase() + entry.type.slice(1) : "Card";
  const colours = entry.colours.length ? entry.colours.map((c) => COLOUR_WORDS[c]).join(" and ") : "colourless";
  const mv = entry.type === "land" ? null : `mana value ${Math.max(0, entry.mv - 1)}–${entry.mv + 1}`;
  return [type, colours, mv].filter(Boolean).join(", ");
}

/** A candidate's facts: "3 mana · 2 free", "1 here, 2 on the way", or "Basic land". */
function swapCandidateMeta(c) {
  if (c.basic) return "Basic land";
  const copies = c.here === c.free ? `${c.free} free` : !c.here ? `${c.free} on the way` : `${c.here} here, ${c.free - c.here} on the way`;
  return c.card && c.card.type_line && /\bLand\b/.test(c.card.type_line) ? copies : `${num(c.card ? c.card.cmc : 0)} mana · ${copies}`;
}

/** One candidate row shared by editor swaps, deck substitutes, never-cast replacements, dual lands and bracket fixes. */
function swapCandidateRow(c, { viewerGroup, caption = undefined, meta = swapCandidateMeta(c), note = c.note?.text,
  showIncoming = !c.basic && !c.here, extra = null, action = null, rowClass = "swap-row" } = {}) {
  return el("li", { class: rowClass },
    cardRow(c.card, { name: c.name, meta, viewerGroup,
      chips: showIncoming ? [status("info", "On the way")] : [], caption }),
    note ? el("p", { class: "sub swap-note", text: note }) : null,
    extra, action);
}

/** Trailing count line when extra matching candidates were trimmed. */
function swapMoreLine(more, singular = "more card fits", pluralWord = "more cards fit", tail = "these are the closest.") {
  return more ? el("p", { class: "sub", text: `${plural(more, singular, pluralWord)}; ${tail}` }) : null;
}

/** The stand-ins sheet for a line of the proposed edit. */
async function openSwapSheet(uid) {
  const ed = editor;
  const found = ed && findLine(uid);
  if (!found || !SWAP_SECTIONS.includes(found.section) || ed.version !== "target" || !seesInventory(ed.space)) return;
  const name = resolvedLineName(found.line);
  const hash = location.hash, profile = state.profile && state.profile.id;
  const signature = listSignature(ed.lists);
  const here = () => editor === ed && !ed.leaving && ed.version === "target" && location.hash === hash
    && (state.profile && state.profile.id) === profile && seesInventory(ed.space)
    && signature === listSignature(ed.lists) && findLine(uid)?.line === found.line;
  const sheet = openSheet({ title: `Substitute cards for ${name}`, side: true });
  sheet.dialog.classList.add("swap-sheet");
  // Asked again in place by Try again, with the list as it is then.
  const ask = async () => {
    clear(sheet.body).append(loadingBox("Looking through your cards…"));
    let answer, entry;
    try {
      answer = await apiWrite("/api/deck/swaps", { id: ed.id, list: sendList(ed.lists), card: name });
      entry = Array.isArray(answer?.cards) && answer.cards.find(row => row.name === name);
      if (!entry || !Array.isArray(entry.candidates)) throw new ApiError(200, "No substitute results were returned for this card.");
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      if (here() && !sheet.closed) clear(sheet.body).append(loadFailed("Substitute cards", e, () => { if (here() && !sheet.closed) ask(); }));
      return;
    }
    if (!here() || sheet.closed) return;          // a late answer: the editor, the page or the person changed
    const missing = swapSectionShortage(ed.lists, found.section, entry.name, entry.missing);
    if (!missing) {
      clear(sheet.body).append(emptyBox("This section has enough copies for the current edit.", null, { live: true }));
      return;
    }
    drawSwapSheet(sheet, found, entry, answer, here, missing);
  };
  await ask();
}

function drawSwapSheet(sheet, {line, section}, entry, answer, current, missing) {
  const price = entry.aud_each != null
    ? `Buying it: about ${ansMoney(entry.aud_each, answer)} each${answer.price_date ? ` (prices of ${answer.price_date})` : ""}.` : null;
  const rows = entry.candidates.map((c) => {
    const n = Math.min(line.qty, c.max_qty, missing);
    return swapCandidateRow(c, { viewerGroup: "editor-swaps", caption: `${c.name} for ${entry.name}`,
      action: el("button", { type: "button", class: "btn swap-use", "aria-label": `Use ${n} ${c.name} for ${entry.name}`,
        text: `Use ${n}`, onclick: () => { if (!sheet.closed && current()) { sheet.close(); applySwap(line.uid, entry, c, n); } } }) });
  });
  add(clear(sheet.body), [
    el("p", { class: "sub swap-head", text: `${plural(missing, "copy", "copies")} missing · ${swapLooksFor(entry)}` }),
    el("p", { class: "sub", text: lineCaption(line, section) }),
    rows.length ? el("p", { class: "sub", text: "Try a substitute in your proposed edit, then compare it with the saved list." }) : null,
    price ? el("p", { class: "sub", text: price }) : null,
    rows.length ? el("ul", { class: "swap-list" }, rows) : el("div", { class: "empty swap-none" },
      el("p", { text: "No free card fits (the same type, a shared colour, mana value within 1)." }),
      el("button", { type: "button", class: "btn", text: "Search My collection",
        onclick: () => { if (!sheet.closed && current()) { sheet.close(); searchCollectionFor({...entry, section}, answer); } } })),
    swapMoreLine(entry.more)]);
}

/** The Add panel's My collection, in the missing card's type and colours (else the deck's). */
function searchCollectionFor(entry, answer) {
  const ed = editor;
  if (!ed) return;
  ed.addSection = entry.section;
  focusSearch();
  const ac = ed.ac;
  if (!ac) return;
  ac.mode = "collection";
  ac.colors = new Set(entry.colours.length ? entry.colours : answer.colours || []);
  ac.type = entry.type && FIND_TYPES.some(([value]) => value === entry.type) ? entry.type : "";
  ac.mv = "";
  ac.filtersOpen = true;
  drawAddTo();
  refilter(ac);
}

/** Replace copies on this line, keeping its section and category and the replacement printing. */
function applySwap(uid, entry, c, n) {
  const ed = editor;
  const found = ed && findLine(uid);
  if (!found || ed.version !== "target" || !SWAP_SECTIONS.includes(found.section)
      || resolvedLineName(found.line) !== entry.name || !Number.isInteger(n) || n < 1) return;
  const { line, section, index } = found;
  const qty = Math.min(n, line.qty, c.max_qty, swapSectionShortage(ed.lists, section, entry.name, entry.missing));
  if (!Number.isInteger(qty) || qty < 1) return;
  if (line.qty > qty) line.qty -= qty;
  else ed.lists[section].splice(index, 1);
  const lines = ed.lists[section] || (ed.lists[section] = []);
  const d = c.default;
  const into = lines.find(l => resolvedLineName(l) === c.name && l.qty + qty <= MAX_COPIES
    && (l.category || "") === (line.category || "") && (l.set || "") === (d?.set || "")
    && (l.number || "") === (d?.number || "") && (l.finish || "nonfoil") === (d?.finish || "nonfoil"));
  if (into) {
    into.qty += qty;
    ed.flash = into.uid;
  } else {
    const added = newLine({ qty, name: c.name, set: d?.set, number: d?.number, finish: d?.finish,
      category: line.category, card: c.card });
    placeLine(lines, added);
    ed.flash = added.uid;
  }
  syncSections();
  changed();
  const after = ed.snap;
  showToast(`${qty} ${c.name} proposed for ${qty} ${line.name}.`, { undo: () => {
    // Only while nothing has changed since: then it's the last step Ctrl+Z would take back.
    if (editor !== ed) return;
    if (ed.snap === after && undoLast()) toast("Swap undone.");
    else toast("Other changes came after the swap: Ctrl+Z steps back through them, or change it by hand.");
  } });
}

/** #/edit?…&v=target&swap=<name> and &tab=notes: what the deck page's links open (deck-swaps.js). */
async function openSwapsFromRoute(params, id) {
  const ed = editor;
  const swap = params.get("swap"), tab = params.get("tab");
  if (!ed || ed.mode !== "edit" || ed.id !== id || (!swap && tab !== "notes")) return;
  const previousHash = location.hash, canonicalHash = editHref(ed.id, ed.version);
  history.replaceState(history.state, "", canonicalHash);
  canonicalEditorPaneHash(ed, previousHash, canonicalHash);
  if (tab === "notes") {
    ed.tab = "notes";
    drawMain();
  }
  if (!swap || ed.version !== "target") return;
  const section = params.get("swapSection"), key = params.get("swapLine");
  const sections = SWAP_SECTIONS.filter(s => !section || section === s);
  const matches = sections.flatMap(s => ed.lists[s] || []).filter(l => (l.name === swap || resolvedLineName(l) === swap)
    && (key === null || swapLineKey(l) === key));
  if (!matches.length) {
    if (key !== null) toast(`That printing and category of ${swap} isn't in this section of the ${listName("target", true)}.`);
    else if (section) toast(`${swap} isn't in that section of the ${listName("target", true)}.`);
    else toast(`${swap} isn't in the ${listName("target", true)} any more.`);
    return;
  }
  if (matches.length === 1) { openSwapSheet(matches[0].uid); return; }
  const token = routeToken, profile = state.profile, draft = snapshot(ed);
  const options = matches.map(line => {
    const found = findLine(line.uid);
    return { text: `Line ${found.index + 1} · ${lineCaption(line, found.section)}`, value: line.uid };
  });
  const uid = await ask(`Which line of ${swap}?`, ["Choose the line to replace in your proposed edit."],
    [{ text: "Cancel", value: null }, ...options]);
  if (uid && editor === ed && !ed.leaving && ed.version === "target" && routeToken === token && state.profile === profile
      && location.hash === canonicalHash && snapshot(ed) === draft && matches.includes(findLine(uid)?.line)) openSwapSheet(uid);
}
