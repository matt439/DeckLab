/* Count the physical box, confirm an older Alternative record or review discrepancies. */
"use strict";

const BOX_CHECK_SECTIONS = ["Commander", "Companion", "Deck", "Sideboard"];
const pausedBoxChecks = new Map();
const boxCheckAuditOffersCache = new Map();

function boxCheckAddress(id, focused = false, scan = false) {
  const encoded = encodeURIComponent(id);
  return focused === true ? `#/box-review?id=${encoded}${scan ? "&scan=1" : ""}` : `#/assembly?deck=${encoded}&version=target`;
}

/** This route reviews one box independently of the packing checklist. */
function showBoxReview(id, token) {
  const back = ["#/library", "Decks"];
  const unavailable = (crumb, message) => add(clear($("#main")), [pageHead({ crumb, title: "Review box" }),
    el("p", { class: "empty", text: message })]);
  if (!ownBoxDeck(id)) {
    unavailable(back, "Box review is available for built decks in your own collection.");
    return afterRender();
  }
  const query = new URLSearchParams({ id });
  return load(`/api/deck/box-check?${query}`, token, data => {
    const selectedId = data.selections?.[0]?.id || id;
    if (!ownBoxDeck(selectedId)) {
      unavailable(back, "Box review is available for built decks in your own collection.");
      return;
    }
    const deck = data.decks?.find(item => item.id === selectedId);
    const deckBack = [deckHref(selectedId), deck?.title || "Deck"];
    if (deck?.completion?.status !== "built") {
      unavailable(deckBack, "This deck has no built box to review.");
      return;
    }
    const root = el("div", { class: "box-check-page" });
    $("#main").append(root);
    add(root, pageHead({ crumb: deckBack, title: "Review box" }));
    const view = { token, hash: location.hash, profile: state.profile?.id, root, data,
      selected: [{ id: selectedId, version: "target" }] };
    const body = el("div"), progress = el("span"), bar = actionBar({ status: progress });
    bar.node.classList.add("box-check-bar");
    root.append(body, bar.node);
    const check = packReviewBoxCheck(view, deck, { body, foot: bar.node.querySelector(".actions"), progress,
      scan: parseHash().params.get("scan") === "1", close: () => { location.hash = deckBack[0]; },
      reload: () => { window.scrollTo(0, 0); showBoxReview(selectedId, token); } });
    if (parseHash().params.get("scan") === "1") check.scanMainDeck?.();
  }, { title: "Couldn't load the box", back });
}

function retireDepartedBoxChecks() {
  const profile = canAuditCollection() ? state.profile : null;
  for (const [id, draft] of pausedBoxChecks) if (draft.profile !== profile) pausedBoxChecks.delete(id);
  for (const [id, entry] of boxCheckAuditOffersCache) if (entry.profile !== profile) boxCheckAuditOffersCache.delete(id);
}

function packBoxCheckEvidence(deck) {
  const meta = deck.box_check, physical = packTakeApartContents(deck.take_apart);
  const hash = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  if (!meta || !physical || typeof meta.editable !== "boolean" || !hash(meta.expect) || !hash(meta.recipe_sha256)
      || meta.expect !== physical.sha256 || !(meta.checked_on === null || boxCheckDate(meta.checked_on))
      || !(meta.why_not === null || typeof meta.why_not === "string")) return null;
  for (const rows of Object.values(physical.sections)) {
    const identities = new Set();
    for (const row of rows) {
      const key = JSON.stringify([row.kind, row.name, row.for]);
      if (row.quantity > 9999 || identities.has(key)) return null;
      identities.add(key);
    }
  }
  if (deck.id) boxCheckAuditOffersCache.set(deck.id, { profile: state.profile, offers: boxCheckPrintingOffers(meta, true) });
  return { meta, physical };
}

function packBoxCheckDraftFor(deck) {
  const draft = pausedBoxChecks.get(deck.id);
  return draft?.profile === state.profile && canAuditCollection() ? draft : null;
}

function packBoxCheckCanResume(deck, evidence) {
  const draft = packBoxCheckDraftFor(deck);
  if (!draft) return false;
  if (evidence === undefined) evidence = packBoxCheckEvidence(deck);
  if (!evidence || draft.recipe !== evidence.meta.recipe_sha256 || draft.editable !== evidence.meta.editable) return false;
  if (/^[a-f0-9]{64}$/.test(draft.resumeKey || "") || /^[a-f0-9]{64}$/.test(evidence.meta.resume_key || "")) {
    return draft.resumeKey === evidence.meta.resume_key;
  }
  return draft.expect === evidence.meta.expect;
}

function packBoxCheckProgressReady(view) {
  const progress = view.progress;
  return progress?.loaded && packChecklistWritable(view) && !progress.busy && !progress.pending.size && !progress.error;
}

function packBoxCheckButton(view, deck) {
  if (!deck.box_check || deck.completion?.status !== "built" || !ownBoxDeck(deck.id)) return null;
  const data = view.data, recipe = JSON.stringify(view.selected.map(packSelectedChoice));
  const button = el("button", { type: "button", class: "btn pack-box-check", "data-box-check-deck": deck.id, onclick: () => {
      if (!assemblyActive(view) || view.hash !== location.hash || view.data !== data || !data.decks.includes(deck)
          || !button.isConnected || !view.results.contains(button) || view.previewing || view.reviewing || view.saving
          || view.boxCheckRefresh?.data === data || document.querySelector("dialog[open]")
          || recipe !== JSON.stringify(view.selected.map(packSelectedChoice))) return;
      if (!packBoxCheckProgressReady(view)) {
        view.message.textContent = "Save or review your packing checklist before opening a box check."; return;
      }
      packReviewBoxCheck(view, deck);
    } });
  packBoxCheckButtonText(button, deck);
  return button;
}

function packBoxCheckButtonText(button, deck) {
  const resume = packBoxCheckCanResume(deck);
  button.textContent = resume ? "Resume box check" : "Count by hand";
  button.setAttribute("aria-label", deck.title + (resume ? ": resume box check" : ": count packed cards by hand"));
}

function packBoxRowWords(row) {
  return (row.name || "Unnamed physical placeholder") + (row.kind === "marker" ? " (marked for " + row.for + ")" : "");
}

function boxCheckSectionLabel(section) {
  return section === "Deck" ? "Main deck" : section;
}

/** Count physical placeholders explicitly, so a scanned card is never assigned a stand-in role by name. */
function boxSectionAuditRows(rows) {
  return rows.map(({ physical }) => physical.kind === "marker"
    ? { key: JSON.stringify([physical.name, physical.for]), name: packBoxRowWords(physical), manual: true, quantity: physical.quantity }
    : { name: physical.name, quantity: physical.quantity });
}

function boxSectionStage1PrintingDiffs(section, rows, scanned, offers) {
  if (!offers || !scanned?.length) return [];
  const expectedByName = new Map();
  for (const { physical } of rows) {
    if (physical.kind !== "marker" && physical.name && !physical.basic) {
      expectedByName.set(physical.name, (expectedByName.get(physical.name) || 0) + physical.quantity);
    }
  }
  const sectionOffers = {}, evidence = new Map(), observed = new Map();
  for (const row of scanned) {
    if (!row.printingSuggestions?.length) continue;
    const name = row.canonical_name || row.name;
    if (!Object.hasOwn(offers, name)) continue;
    const offer = offers[name];
    const inSection = expectedByName.get(name) || 0;
    if (inSection !== offer.held) {
      const unowned = row.printingSuggestions.some(p => !offer.options.some(o => p.set === o.set &&
        p.collector_number === o.collector_number && (!p.finish || p.finish === o.finish)));
      const outsideRecorded = offer.recorded === offer.held && row.printingSuggestions.some(p =>
        !offer.options.some(o => o.recorded > 0 && p.set === o.set && p.collector_number === o.collector_number &&
          (!p.finish || p.finish === o.finish)));
      if (!unowned && !outsideRecorded) continue;
    }
    sectionOffers[name] = offer;
    observed.set(name, (observed.get(name) || 0) + row.quantity);
    const list = evidence.get(name) || [];
    list.push({ section, counted: row.quantity, printingSuggestions: row.printingSuggestions });
    evidence.set(name, list);
  }
  return Object.keys(sectionOffers).length ? boxAuditPrintingDifferences(sectionOffers, evidence, {}, observed) : [];
}

function startBoxSectionScan(section, rows, { space, deckId, deckTitle, scan, current, useCount, maxExtras, reviewInCamera, nested, auditOffers }) {
  const label = boxCheckSectionLabel(section);
  const auditRows = boxSectionAuditRows(rows);
  const ctx = startCardAudit({ title: `Scan ${label}`, deckTitle, space, mode: "deck", scan, rows: auditRows, current,
    sessionKey: deckId && JSON.stringify(["deck", deckId, section]), sessionLabel: [deckTitle, label].filter(Boolean).join(" · "),
    instructions: `Count only ${label.toLowerCase()} cards. Set tokens aside.`
      + (auditRows.some(row => row.manual) ? " Count marked placeholders by hand." : ""),
    tips: ["The box check compares card names and quantities."],
    persistence: "Use this count for the section. After counting the box, choose Review scan findings to keep the current or scanned value for each difference.",
    review({ scanned, manualCounts, unresolved }, capture) {
      if (unresolved) return {};
      const counts = new Map();
      for (const row of scanned) {
        const name = row.canonical_name || row.name;
        counts.set(name, (counts.get(name) || 0) + row.quantity);
      }
      const markers = new Map(manualCounts.map(([row, quantity]) => [row.key, quantity]));
      const markerKey = row => JSON.stringify([row.name, row.for]);
      if (manualCounts.some(([row, count]) => count > 0 && !rows.some(({ physical }) =>
          physical.kind === "marker" && markerKey(physical) === row.key))) {
        return { message: "A counted placeholder is no longer in this box record. Recheck its hand count before continuing." };
      }
      const quantities = rows.map(({ physical }) => {
        if (physical.kind === "marker") return markers.get(markerKey(physical));
        const quantity = counts.get(physical.name) || 0;
        counts.delete(physical.name);
        return quantity;
      });
      const extra = [...counts].map(([name, quantity]) => ({ section, name, quantity }));
      const limit = capture.cameraSession?.boxExtraLimit(deckId, section) ?? maxExtras;
      if (extra.length > limit || quantities.some(quantity => !Number.isInteger(quantity) || quantity > 9999)
          || extra.some(row => row.quantity > 9999)) return { message: "These counts exceed what a box check can record. Review the quantities and extras." };
      const printings = scanned.filter(row => row.printingSuggestions?.length);
      const cached = deckId ? boxCheckAuditOffersCache.get(deckId) : null;
      const offers = auditOffers || (cached?.profile === state.profile ? cached.offers : null);
      const printingDiffs = boxSectionStage1PrintingDiffs(section, rows, printings, offers);
      return { label: "Use this count", printingDiffs, save: () => {
        if (!current()) return;
        if (reviewInCamera) useCount(quantities, extra, printings, capture);
        else if (nested || capture.cameraSession?.hasOtherWork()) {
          capture.auditReview = false;
          useCount(quantities, extra, printings);
          capture.sheet.close();
        } else {
          capture.auditReview = false;
          boxCollectionAfterSheet(capture.sheet, current, () => useCount(quantities, extra, printings));
        }
      } };
    },
  });
  if (ctx) ctx.refreshBoxSection = (latestRows, options) => {
    rows = latestRows;
    useCount = options.useCount; maxExtras = options.maxExtras; reviewInCamera = options.reviewInCamera;
    if (options.auditOffers) auditOffers = options.auditOffers;
    ctx.refreshAuditTarget(boxSectionAuditRows(rows));
  };
  return ctx;
}

/** Each deficit/excess belongs to its original physical row; explicit extras never net against it. */
function packBoxDifferences(expected, rows, extras) {
  const missing = [], extra = [];
  for (let index = 0; index < expected.length; index++) {
    const { section, physical } = expected[index], difference = rows[index].quantity - physical.quantity;
    if (difference) (difference < 0 ? missing : extra).push({ section, kind: physical.kind, name: physical.name,
      for: physical.for, quantity: Math.abs(difference) });
  }
  for (const row of extras) extra.push({ section: row.section, kind: "card", name: row.name, for: null, quantity: row.quantity });
  return { missing, extra, expected_cards: expected.reduce((sum, row) => sum + row.physical.quantity, 0),
    found_cards: rows.reduce((sum, row) => sum + row.quantity, 0) + extras.reduce((sum, row) => sum + row.quantity, 0) };
}

/** Match misplaced playing cards across sections once. A placeholder has its own physical role. */
function boxCheckMoveList(review) {
  const spare = review.extra.map(row => ({ ...row }));
  const steps = [];
  const copies = (row, quantity) => `${num(quantity)} × ${packBoxRowWords(row)}`;
  for (const missing of review.missing) {
    let needed = missing.quantity;
    for (const row of spare) {
      if (!needed) break;
      if (!row.quantity || row.kind !== "card" || missing.kind !== "card" || row.name !== missing.name
          || row.section === missing.section) continue;
      const moved = Math.min(row.quantity, needed);
      steps.push(`Move ${copies(row, moved)} from ${boxCheckSectionLabel(row.section)} to ${boxCheckSectionLabel(missing.section)}.`);
      row.quantity -= moved;
      needed -= moved;
    }
    if (needed) steps.push(`Find ${copies(missing, needed)} for ${boxCheckSectionLabel(missing.section)}.`);
  }
  for (const row of spare) {
    if (row.quantity) steps.push(`Take ${copies(row, row.quantity)} out of ${boxCheckSectionLabel(row.section)}.`);
  }
  return el("ul", {}, steps.map(text => el("li", { text })));
}

/** Count the named physical cards, including named stand-ins and newly found cards. */
function packBoxPrintingCounts(expected, rows, extras) {
  const counts = new Map();
  const count = (name, quantity) => { if (name) counts.set(name, (counts.get(name) || 0) + quantity); };
  expected.forEach(({ physical }, index) => count(physical.name, rows[index].quantity));
  extras.forEach(row => count(row.name, row.quantity));
  return counts;
}

function packBoxPrintingConflicts(counts, printings, countLabel = "found") {
  const conflicts = [];
  for (const [name, picks] of Object.entries(printings)) {
    const chosen = picks.reduce((total, pick) => total + pick.quantity, 0), found = counts.get(name) || 0;
    if (chosen > found) conflicts.push(`${name}: printings chosen for ${plural(chosen, "copy", "copies")}, ${countLabel} ${found}.`);
  }
  return conflicts;
}

function packBoxReceipt(answer, deck, evidence, review) {
  const encode = rows => {
    if (!Array.isArray(rows) || rows.some(row => !row || Object.keys(row).sort().join(",") !== "for,kind,name,quantity,section")) return null;
    return rows.map(row => JSON.stringify([row.section, row.kind, row.name, row.for, row.quantity])).sort().join("\n");
  };
  const confirmsBox = evidence.meta.provisional === true && !review.missing.length && !review.extra.length;
  return answer && typeof answer.saved === "boolean" && answer.id === deck.id && Number.isSafeInteger(answer.revision)
    && answer.revision >= 0 && typeof answer.sha256 === "string" && /^[a-f0-9]{64}$/.test(answer.sha256)
    && (answer.saved ? answer.sha256 !== evidence.meta.expect : answer.sha256 === evidence.meta.expect)
    // Chosen printings or the first confirmation can make a same-day count a real save.
    && (answer.printings_changed === undefined ? !review.printings : typeof answer.printings_changed === "boolean"
      && (!answer.printings_changed || Boolean(review.printings) && answer.saved))
    && (answer.box_confirmed === true) === confirmsBox && (!confirmsBox || answer.saved)
    && (answer.saved ? answer.checked_on !== evidence.meta.checked_on || answer.printings_changed === true || confirmsBox
      : answer.checked_on === evidence.meta.checked_on)
    && answer.recipe_sha256 === evidence.meta.recipe_sha256 && boxCheckDate(answer.checked_on) !== null
    && answer.expected_cards === review.expected_cards && answer.found_cards === review.found_cards
    && encode(answer.missing) !== null && encode(answer.missing) === encode(review.missing)
    && encode(answer.extra) !== null && encode(answer.extra) === encode(review.extra);
}

function packReviewBoxCheck(view, deck, page = null) {
  const evidence = packBoxCheckEvidence(deck), recipe = JSON.stringify(view.selected.map(packSelectedChoice));
  const data = view.data, root = view.root, seq = view.seq, original = JSON.stringify([deck.box_check, deck.take_apart]);
  const expected = [], extras = [], controls = [], repairButtons = [], acceptedValues = new WeakMap();
  const printingOffers = boxCheckPrintingOffers(evidence?.meta), printingControls = new Map();
  const auditOffers = boxCheckPrintingOffers(evidence?.meta, true);
  const printingOfferKey = JSON.stringify(auditOffers);
  const recordedPrintingCounts = new Map(Object.entries(printingOffers).map(([name, offer]) => [name, offer.held]));
  const draft = packBoxCheckDraftFor(deck);
  const returning = packBoxCheckCanResume(deck, evidence) ? draft : null;
  const scannedSections = new Set(returning?.scannedSections || []);
  const scannedPrintings = new Map(returning?.scannedPrintings || []);
  const confirmedScanPrintings = new Map(returning?.printingOffers === printingOfferKey ? returning.confirmedScanPrintings : []);
  if (draft) pausedBoxChecks.delete(deck.id);
  const choices = new Map(returning && returning.expect === evidence?.meta.expect && returning.printingOffers === printingOfferKey
    ? returning.choices : []);
  let resolution = null;
  let leavingForRepair = false, editorReading = false, sourceSha = evidence?.meta.expect;
  let stage = "edit", pending = false, saved = false, repaired = false, needsRefresh = false, refreshed = false, review = null;
  if (!page) { view.reviewing = true; packProgress(view); }
  const ctx = page ? { sheet: page, token: view.token, profile: view.profile } : openAssemblySheet(view, "Count " + deck.title + " by hand", { wide: true, onClose: () => {
    if (!owner()) return;
    if (leavingForRepair) { view.reviewing = false; view.boxCheckRefresh = null; packProgress(view); return; }
    const trigger = [...view.results.querySelectorAll(".pack-box-check")].find(node => node.dataset.boxCheckDeck === deck.id);
    if (trigger) packBoxCheckButtonText(trigger, deck);
    if (saved || needsRefresh) afterClose();
    else if (!pending) { view.reviewing = false; packProgress(view); }
  } });
  if (!page) ctx.sheet.dialog.classList.add("box-check-sheet");
  if (!page) ctx.sheet.beforeDismiss = () => !editorReading;
  const owner = () => assemblyActive(view) && ctx.token === routeToken && ctx.profile === state.profile?.id
    && view.hash === location.hash && view.root === root && view.data === data && view.seq === seq && data.decks.includes(deck)
    && recipe === JSON.stringify(view.selected.map(packSelectedChoice)) && canAuditCollection(deckSpaceOf(deck.id))
    && original === JSON.stringify([deck.box_check, deck.take_apart]);
  const current = () => owner() && (page !== null || assemblySheetHere(ctx));
  const here = () => current() && [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog;
  const actionable = (event, part = ctx.sheet.body) => here() && !pending && !saved && !needsRefresh && !editorReading
    && event?.currentTarget?.isConnected && part.contains(event.currentTarget);
  const error = el("p", { class: "form-error", role: "alert", tabindex: "-1" });
  const editing = el("div"), reviewing = el("div", { hidden: true }), editorChoices = el("div", { class: "box-editor-choices" });
  const scanControls = evidence?.meta.editable && evidence.meta.scan && page ? el("details", { open: page.scan === true },
    el("summary", { text: "Scan box by section" }),
    el("p", { class: "sub", text: "Scan the sections with cards, including any unrecorded sideboard or companion. Review and use each count to fill the rows below." })) : null;
  const printingReview = scanControls ? el("section", { hidden: true }) : null;
  const printingStatus = recordedPrintingCounts.size ? el("p", { class: "sub", role: "status", hidden: true }) : null;
  let printingReviewKey = "";
  const guidance = page ? el("div", { class: "box-check-guidance" },
    el("p", { text: page.scan && scanControls
      ? "Scan the box to find missing, extra or misplaced cards. You can also enter or correct counts below."
      : "Tick a card when every copy matches. Enter the actual count if it differs, or 0 if the card is missing." }),
    draft && !returning ? el("p", { class: "box box-info", text: "The box changed since your saved count. Start a fresh count below." }) : null,
    returning?.stage === "edit" ? el("p", { class: "box box-info", text: "Your paused count is ready to continue." }) : null,
    evidence?.meta.provisional ? el("p", { class: "sub", text: "These contents were estimated from an older deck list. A matching count confirms what’s in the box." }) : null)
    : el("div", {}, el("p", { text: "Count the cards and physical placeholders in the box, then review any differences against the packed record." }),
    el("p", { class: "sub", text: "Card art represents names only. Save check date records the date and any printings you choose. Counts and differences stay in this review, with an option to resume them in this tab." }),
    ...(evidence?.meta.provisional ? [el("p", { text: "This box was inferred from the older Alternative list. A matching count confirms its contents." })] : []),
    el("p", { class: "sub", hidden: !Object.keys(printingOffers).length, text: "Where you own multiple printings, choose which you found in the box to record them with the date." }),
    el("p", { class: "sub", text: "Every count starts unreviewed. Tick a tile to fill its full recorded quantity, or enter a whole count. Use 0 when none were found." }));
  ctx.sheet.body.append(guidance, editing, reviewing, error);
  if (scanControls) editing.append(scanControls);
  if (printingStatus) editing.append(printingStatus);
  if (printingReview) editing.append(printingReview);
  function local(input, valid = () => true, onChange = () => {}) {
    acceptedValues.set(input, input.value);
    const changed = () => {
      if (!here() || stage !== "edit" || pending || saved || needsRefresh || !input.isConnected || !editing.contains(input) || !valid()) input.value = acceptedValues.get(input);
      else if (input.value !== acceptedValues.get(input)) {
        // A native blur can emit change after input already accepted this value. Keep the
        // footer stable so that focusing Review does not replace its pending click target.
        acceptedValues.set(input, input.value); onChange(input); error.textContent = ""; syncTicks(); actions();
      }
    };
    input.addEventListener("input", changed); input.addEventListener("change", changed); controls.push(input); return input;
  }
  const quantity = (input, minimum) => /^\d+$/.test(input.value.trim()) && Number.isSafeInteger(Number(input.value))
    && Number(input.value) >= minimum && Number(input.value) <= 9999 ? Number(input.value) : null;
  function snapshot() {
    if (extras.length > 200) return null;
    const rows = [];
    for (const row of expected) {
      const found = quantity(row.input, 0);
      if (found === null || !row.input.isConnected || !editing.contains(row.input)) return null;
      rows.push({ section: row.section, row: row.index, quantity: found });
    }
    const extraRows = [], seen = new Set();
    for (const row of extras) {
      const name = row.name.value, found = quantity(row.input, 1), section = row.section.value;
      const key = JSON.stringify([section, name]);
      if (found === null || !name || name !== name.trim() || /[\u0000-\u001f\u007f]/.test(name)
          || !BOX_CHECK_SECTIONS.includes(section) || seen.has(key)
          || [row.name, row.input, row.section].some(input => !input.isConnected || !editing.contains(input))) return null;
      seen.add(key); extraRows.push({ section, name, quantity: found });
    }
    const printings = boxCheckPrintingChanges(printingControls.values(), confirmedScanPrintings);
    if (printings === null) return null;
    const hasPrintings = Object.keys(printings).length > 0;
    return { rows, extras: extraRows, ...(hasPrintings ? { printings } : {}),
      printingConflicts: hasPrintings ? packBoxPrintingConflicts(packBoxPrintingCounts(expected, rows, extraRows), printings) : [],
      fixedPrintingConflicts: packBoxPrintingConflicts(recordedPrintingCounts, printings, "recorded"),
      ...packBoxDifferences(expected, rows, extraRows) };
  }
  function syncTicks() {
    for (const row of expected) {
      row.tick.checked = quantity(row.input, 0) === row.physical.quantity;
      acceptedValues.set(row.tick, row.tick.checked);
    }
  }
  function lock() {
    for (const control of controls) control.disabled = pending || saved || needsRefresh || stage !== "edit";
    for (const row of expected) row.tick.disabled = pending || saved || needsRefresh || stage !== "edit";
    for (const button of repairButtons) button.disabled = pending || needsRefresh || leavingForRepair || editorReading;
    const resolutionLocked = stage !== "review" || pending || saved || needsRefresh || leavingForRepair || editorReading;
    for (const field of resolution?.fields || []) field.disabled = resolutionLocked;
    resolution?.bulk?.update({ disabled: resolutionLocked });
  }
  function keepCount() {
    const editingCount = stage === "edit";
    pausedBoxChecks.set(deck.id, { expect: sourceSha, recipe: evidence.meta.recipe_sha256,
      resumeKey: evidence.meta.resume_key, profile: state.profile, editable: evidence.meta.editable,
      stage: editingCount ? "edit" : "review",
      rows: editingCount ? expected.map(row => ({ quantity: row.input.value })) : review.rows,
      extras: editingCount ? extras.map(row => ({ section: row.section.value, name: row.name.value, quantity: row.input.value })) : review.extras,
      choices: [...choices], printingOffers: printingOfferKey, printingValues: [...printingControls.values()].map(control =>
        [control.name, { counts: control.usesCounts(), values: control.inputs.map(input => input.value) }]),
      scannedSections: [...scannedSections], scannedPrintings: [...scannedPrintings], confirmedScanPrintings: [...confirmedScanPrintings] });
  }
  // A fresh box snapshot may reorder, add or remove physical rows. Preserve the
  // observations by physical identity, leaving new rows open for a hand check.
  ctx.keepForRefresh = latest => {
    keepCount();
    if (packBoxCheckCanResume(deck, latest)) return [];
    const previous = pausedBoxChecks.get(deck.id);
    const identity = (section, physical) => JSON.stringify([section, physical.kind, physical.name, physical.for]);
    const byRow = new Map(expected.map(row => [identity(row.section, row.physical), row]));
    const rows = BOX_CHECK_SECTIONS.flatMap(section => (latest.physical.sections[section] || []).map(physical => {
      const key = identity(section, physical), row = byRow.get(key);
      byRow.delete(key);
      if (row) return {quantity:row.input.value};
      if (physical.kind === "card") {
        const matches = previous.extras.filter(extra => extra.section === section && extra.name === physical.name);
        if (matches.length === 1 && /^[1-9]\d*$/.test(matches[0].quantity)) {
          previous.extras.splice(previous.extras.indexOf(matches[0]), 1);
          return {quantity:matches[0].quantity};
        }
      }
      return {quantity:physical.kind === "card" && scannedSections.has(section) ? "0" : ""};
    }));
    const warnings = [];
    for (const {section, physical, input} of byRow.values()) {
      if (!(Number(input.value) > 0)) continue;
      if (physical.kind === "marker") {
        warnings.push(`${boxCheckSectionLabel(section)}: ${input.value} × ${packBoxRowWords(physical)}`);
      } else {
        const extra = previous.extras.find(row => row.section === section && row.name === physical.name);
        if (extra && /^[1-9]\d*$/.test(extra.quantity)) extra.quantity = String(Number(extra.quantity) + Number(input.value));
        else previous.extras.push({section, name:physical.name, quantity:input.value});
      }
    }
    Object.assign(previous, {rows, recipe:latest.meta.recipe_sha256, resumeKey:latest.meta.resume_key,
      expect:latest.meta.expect, stage:"edit", choices:[], confirmedScanPrintings:[], printingValues:[]});
    return warnings;
  };
  function requireBoxReload() {
    keepCount();
    needsRefresh = true;
    view.boxCheckRefresh = { data };
  }
  function leaveForRepair(go) {
    if (page) {
      const leave = () => {
        leavingForRepair = true; lock();
        if (!repaired) keepCount();
        go(page.returnHash || view.hash);
      };
      if (page.leaveScan) page.leaveScan(leave);
      else leave();
      return;
    }
    leavingForRepair = true; lock();
    boxCollectionAfterSheet(ctx.sheet, () => owner() && leavingForRepair, () => {
      if (!repaired) keepCount();
      go(boxCheckAddress(deck.id));
    });
  }
  function differences() {
    const changed = Boolean(review.missing.length || review.extra.length);
    const counts = boxAuditCountDifferences(expected, review);
    const printDiffs = boxAuditPrintingDifferences(auditOffers, currentPrintingEvidence(),
      review.printings, packBoxPrintingCounts(expected, review.rows, review.extras));
    const diffs = [...counts, ...printDiffs];
    const choose = evidence.meta.editable && diffs.length > 0;
    const missingTotal = review.missing.reduce((sum, row) => sum + row.quantity, 0);
    const extraTotal = review.extra.reduce((sum, row) => sum + row.quantity, 0);
    resolution = null;
    add(clear(reviewing), [
      el(page ? "h2" : "h3", { text: !changed && !diffs.length ? "Box count matches" : "Review differences", tabindex: "-1" }),
      auditSummaryBanner({ observed: review.found_cards, expected: review.expected_cards,
        missing: missingTotal, extra: extraTotal, printing: printDiffs.length, expectedLabel: "recorded" }),
      !choose ? el("p", { class: "sub", text: evidence.meta.provisional && !changed
        ? "Confirm box contents saves the matching physical record, today's date and any printings you chose."
        : "Accept & save check date records today's check and any printings you chose." }) : null]);
    const printingSummary = !choose && boxCheckPrintingSummary(review.printings);
    if (printingSummary) reviewing.append(printingSummary);
    if (!choose && review.printingConflicts.length) reviewing.append(el("div", { class: "box box-warn", role: "alert" },
      el("p", { text: "To save a check with these counts, go back and check the printing quantities." }),
      el("ul", {}, review.printingConflicts.map(text => el("li", { text })))));
    if (!choose && review.fixedPrintingConflicts.length) reviewing.append(el("div", { class: "box box-warn", role: "alert" },
      el("p", { text: "The chosen printings exceed the recorded box count. Adjust the printing quantities or preview the corrected box." }),
      el("ul", {}, review.fixedPrintingConflicts.map(text => el("li", { text })))));
    let records = reviewing;
    if (choose) {
      resolveBoxDifferences(diffs);
      records = el("details", { class: "box-check-observations" }, el("summary", { text: "Find cards and review related records" }));
      reviewing.append(records);
    }
    if ((!page || changed) && canPackCollection(deckSpaceOf(deck.id))) records.append(el("p", { class: "sub",
      text: "Review collection copies to verify the total you own, or review the deck list to change what you plan to play. You can resume this count after either review." }));
    repairButtons.length = 0;
    for (const [key, label] of [["missing", "Missing"], ["extra", "Extra"]]) {
      if (page && !review[key].length) continue;
      records.append(el("section", {}, el(page ? "h3" : "h4", { text: label }), review[key].length ? el("ul", {}, review[key].map(row => {
        const item = el("li", {}, el("span", { text: row.section + ": " + row.quantity + " x " + packBoxRowWords(row) }));
        if (row.name === null) item.append(el("p", { class: "sub", text: "Identify this physical placeholder first. Look up the physical card in Collection once you know what it is." }));
        else if (boxCollectionDifference(deck, evidence, row, key)) {
          const button = el("button", { type: "button", class: "btn btn-secondary box-collection-open", text: "Review collection copies",
            "aria-label": "Review collection copies: " + row.name + " (" + row.section + ", " + key + ")", onclick: event => {
              if (!here() || pending || needsRefresh || leavingForRepair || editorReading || !event.currentTarget.isConnected || !reviewing.contains(event.currentTarget)
                  || !review[key].includes(row) || JSON.stringify(snapshot()) !== JSON.stringify(review)) return;
              const difference = boxCollectionDifference(deck, { meta: { ...evidence.meta, expect: sourceSha } }, row, key);
              if (!difference) return;
              leaveForRepair(returnHash => boxCollectionNavigate(difference, returnHash));
            } });
          repairButtons.push(button); item.append(button);
        }
        if (boxEditorObservation(deck, evidence, row, key)) {
          const button = el("button", { type: "button", class: "btn btn-secondary box-editor-open", text: "Review a deck list",
            "aria-label": "Review a deck list: " + row.name + " (" + row.section + ", " + key + ")", onclick: event => {
              if (!here() || pending || needsRefresh || leavingForRepair || editorReading || !event.currentTarget.isConnected || !reviewing.contains(event.currentTarget)
                  || !review[key].includes(row) || JSON.stringify(snapshot()) !== JSON.stringify(review)) return;
              boxEditorChoices(deck, { meta: { ...evidence.meta, expect: sourceSha } }, row, key, {
                host: editorChoices, sourceSha: () => sourceSha,
                here: () => here() && !pending && !needsRefresh && !leavingForRepair && ["review", "saved"].includes(stage)
                  && editorChoices.isConnected && reviewing.contains(editorChoices) && JSON.stringify(snapshot()) === JSON.stringify(review),
                busy: editorBusy, leave: leaveForRepair });
            } });
          repairButtons.push(button); item.append(button);
        }
        return item;
      })) : el("p", { text: "None recorded in this review." })));
    }
    clear(editorChoices); records.append(editorChoices);
    if (!evidence.meta.editable) reviewing.append(el("p", { class: "sub", text: evidence.meta.why_not || "You cannot save a check date for this deck." }));
  }
  function offerRepair(host, selected) {
    boxRepairOffer(deck, evidence, selected, { host,
      primaryHere: control => ctx.sheet.foot.contains(control),
      setPrimary: primary => {
        if (stage !== "review" || !resolution || !host.isConnected || !reviewing.contains(host)) return;
        resolution.primary = primary;
        actions();
      },
      here: () => here() && !pending && !needsRefresh && !leavingForRepair && !repaired && ["review", "saved"].includes(stage)
        && host.isConnected && reviewing.contains(host) && JSON.stringify(snapshot()) === JSON.stringify(review),
      busy: editorBusy,
      payload: () => ({ id: deck.id, expect: sourceSha, recipe_sha256: evidence.meta.recipe_sha256,
        rows: selected.rows, extras: selected.extras, ...(selected.printings ? { printings: selected.printings } : {}) }),
      saved: answer => { repaired = true; saved = true; stage = "saved"; sourceSha = answer.sha256; page?.boxSaved?.();
        view.boxCheckRefresh = { data }; if (current()) actions(); },
      stale: () => { if (current()) { requireBoxReload(); actions(); } } });
  }
  function editorBusy(value) {
    editorReading = value;
    page?.saving?.(value);
    if (current()) actions();
  }
  function resolveBoxDifferences(diffs) {
    const counted = !page?.scan && !scannedSections.size;
    const result = el("div"), progress = el("p", { class: "box-check-choice-status", role: "status" });
    const keys = new Set(diffs.map(diff => diff.key));
    for (const key of choices.keys()) if (!keys.has(key)) choices.delete(key);
    for (const diff of diffs) if (diff.disabledReason && choices.get(diff.key) === "scanned") choices.delete(diff.key);
    const fields = [], byKey = new Map();
    const canResolve = () => here() && stage === "review" && !pending && !saved && !needsRefresh && !leavingForRepair && !editorReading
      && JSON.stringify(snapshot()) === JSON.stringify(review);
    const blockedCount = diffs.filter(diff => Boolean(diff.disabledReason)).length;
    const bulk = auditBulkControls({
      acceptLabel: counted ? "Accept all counted" : "Accept all scanned",
      blockedCount, canAccept: diffs.length > blockedCount, hasChoices: choices.size > 0,
      onAcceptAll: () => {
        if (!canResolve()) return;
        for (const diff of diffs) if (!diff.disabledReason) choices.set(diff.key, "scanned");
        error.textContent = ""; syncRadios(); refresh();
      },
      onKeepAll: () => {
        if (!canResolve()) return;
        for (const diff of diffs) choices.set(diff.key, "current");
        error.textContent = ""; syncRadios(); refresh();
      },
      onClear: () => {
        if (!canResolve()) return;
        choices.clear(); error.textContent = ""; syncRadios(); refresh();
      },
    });
    resolution = { fields, bulk };
    function makeField(diff, kind) {
      const field = auditDifferenceChoice({ label: diff.label ?? diff.name,
        detail: diff.detail ?? "Printings in box", current: diff.current, scanned: diff.scanned,
        counted, kind, beforeLabel: "Recorded", disabledReason: diff.disabledReason, selected: choices.get(diff.key), onChoose: side => {
          if (!canResolve() || !field.isConnected || !reviewing.contains(field)) return;
          if (diff.disabledReason && side === "scanned") return;
          choices.set(diff.key, side);
          error.textContent = "";
          refresh();
        } });
      fields.push(field); byKey.set(diff.key, field);
      return field;
    }
    const missingDiffs = diffs.filter(diff => !diff.currentLines && diff.current > diff.scanned);
    const extraDiffs = diffs.filter(diff => !diff.currentLines && diff.scanned > diff.current);
    const printingDiffs = diffs.filter(diff => Boolean(diff.currentLines));
    const sumDelta = list => list.reduce((sum, diff) => sum + Math.abs(diff.current - diff.scanned), 0);
    const panel = el("section", { class: "panel" },
      el("h3", { text: "Choose a count for each difference" }),
      el("p", { class: "sub", text: "Choose the value to record for each card in the box." }),
      bulk.node, progress,
      missingDiffs.length ? auditDifferenceGroup(`Missing (${num(sumDelta(missingDiffs))})`, missingDiffs.map(d => makeField(d, "missing"))) : null,
      extraDiffs.length ? auditDifferenceGroup(`Extra (${num(sumDelta(extraDiffs))})`, extraDiffs.map(d => makeField(d, "extra"))) : null,
      printingDiffs.length ? auditDifferenceGroup(`Printing & finish differences (${num(printingDiffs.length)})`, printingDiffs.map(d => makeField(d, "printing"))) : null,
      result);
    reviewing.append(panel);
    function syncRadios() {
      for (const [key, field] of byKey) {
        const picked = choices.get(key) || null;
        for (const input of field.querySelectorAll('input[type="radio"]')) input.checked = input.value === picked;
      }
    }
    function refresh() {
      clear(result);
      bulk.update({ hasChoices: choices.size > 0, canAccept: diffs.length > blockedCount, blockedCount });
      resolution.primary = { text: "Preview chosen values", kind: "primary", disabled: true };
      const remaining = diffs.filter(diff => !choices.has(diff.key)).length;
      progress.textContent = remaining ? `Choose a value for ${plural(remaining, "remaining difference")}.` : "Every difference has a choice.";
      const selected = boxAuditResult(expected, review, diffs, choices);
      if (!selected) { actions(); return; }
      if (selected.printingConflicts.length) {
        result.append(el("p", { class: "box box-warn", role: "alert",
          text: selected.printingConflicts.join(" ") + " Change a choice or go back to adjust the printing quantities." }));
        actions(); return;
      }
      if (selected.moves.missing.length || selected.moves.extra.length) {
        result.append(el("h4", { text: "Bring the physical box to your chosen counts" }), boxCheckMoveList(selected.moves));
      }
      if (selected.missing.length || selected.extra.length) {
        const host = el("div", { class: "box-repair" });
        result.append(host); offerRepair(host, selected);
      } else {
        const summary = boxCheckPrintingSummary(selected.printings);
        if (summary) result.append(summary);
        result.append(el("p", { class: "sub", text: "The chosen quantities match the current box record. Save when the physical box matches your choices." }));
        resolution.primary = { text: summary ? "Save printings and check date" : "Accept & save check date", kind: "primary",
          onclick: event => save(event, selected) };
      }
      actions();
    }
    refresh();
  }
  function reviewedAction() {
    if (resolution) return { ...resolution.primary, disabled: resolution.primary.disabled || pending || editorReading };
    const confirm = evidence.meta.provisional && !review.missing.length && !review.extra.length;
    return { text: pending ? "Saving check date." : confirm ? "Confirm box contents" : "Accept & save check date", kind: "primary",
      disabled: pending || editorReading || !evidence.meta.editable || review.fixedPrintingConflicts.length > 0
        || review.printingConflicts.length > 0, onclick: save };
  }
  function hasBoxWork() {
    return Boolean(expected.some(row => row.input.value !== "") || extras.length > 0 || scannedSections.size > 0
      || stage === "review" || choices.size > 0
      || Object.keys(boxCheckPrintingChanges(printingControls.values(), confirmedScanPrintings) || {}).length > 0);
  }
  function declineBoxAudit(event) {
    if (pending || editorReading || !here()) return;
    if (page?.discardBox) { pausedBoxChecks.delete(deck.id); page.discardBox(); return; }
    if (!hasBoxWork()) { pausedBoxChecks.delete(deck.id); ctx.sheet.close(); return; }
    confirmDeclineAudit({
      title: "Decline this box audit?",
      body: "No counts or changes will be saved.",
      trigger: event?.currentTarget,
      here: () => current() && !pending && !editorReading && !saved,
      onConfirm: () => { pausedBoxChecks.delete(deck.id); ctx.sheet.close(); },
    });
  }
  function actions() {
    lock();
    if (stage === "edit") updatePrintingChoices();
    const canPauseEditing = page && evidence && stage === "edit" && !needsRefresh &&
      (expected.some(row => row.input.value !== "") || extras.length > 0 || scannedSections.size > 0 ||
        Object.keys(boxCheckPrintingChanges(printingControls.values(), confirmedScanPrintings) || {}).length > 0);
    if (page) {
      const counted = expected.filter(row => quantity(row.input, 0) !== null).length;
      const status = evidence && stage === "edit" && expected.length
        ? `${counted} of ${plural(expected.length, "entry", "entries")} counted` : "";
      if (page.progress.textContent !== status) page.progress.textContent = status;
    }
    sheetActions(ctx.sheet, [saved ? { text: "Done", kind: "primary", onclick: event => { if (here() && event.currentTarget.isConnected) ctx.sheet.close(); } }
      : needsRefresh ? { text: page ? "Reload box" : "Reload plan", kind: "primary", onclick: event => {
        if (here() && !pending && event.currentTarget.isConnected) (page?.reload || ctx.sheet.close)();
      } } : evidence && stage === "review" ? reviewedAction()
        : evidence ? { text: scannedSections.size ? "Review scan findings" : page ? "Review count" : "Review differences",
          kind: "primary", disabled: pending || !snapshot(), onclick: event => {
          if (!actionable(event, ctx.sheet.foot) || stage !== "edit") return;
          review = snapshot(); if (!review) return;
          stage = "review"; guidance.hidden = true; editing.hidden = true; reviewing.hidden = false; differences(); error.textContent = ""; actions();
          reviewing.querySelector(page ? "h2" : "h3").focus();
        } } : null,
      !saved && !needsRefresh && stage === "review" ? { text: "Back to counts", disabled: pending || editorReading, onclick: event => {
        if (!actionable(event, ctx.sheet.foot)) return;
        stage = "edit"; guidance.hidden = false; editing.hidden = false; reviewing.hidden = true; error.textContent = ""; actions();
        if (page) editing.querySelector("h2")?.focus();
      } } : null,
      canPauseEditing ? { text: "Pause count", kind: "quiet", onclick: event => {
        if (!actionable(event, ctx.sheet.foot) || stage !== "edit") return;
        keepCount(); ctx.sheet.close();
      } } : null,
      !needsRefresh && !repaired && ["review", "saved"].includes(stage) ? { text: page ? "Pause count" : "Keep count for later",
        kind: page ? "quiet" : "", disabled: pending || editorReading,
        onclick: event => {
          if (!here() || pending || editorReading || leavingForRepair || !event.currentTarget.isConnected
              || !ctx.sheet.foot.contains(event.currentTarget) || JSON.stringify(snapshot()) !== JSON.stringify(review)) return;
          keepCount(); ctx.sheet.close();
        } } : null,
      !saved ? (evidence
        ? { text: "Decline audit", value: "decline", kind: "discard", disabled: pending || editorReading, onclick: declineBoxAudit }
        : { text: "Close", kind: page ? "quiet" : "", disabled: pending || editorReading,
          onclick: () => { if (!pending && !editorReading) ctx.sheet.close(); } }) : null]);
  }
  function addExtra(event) {
    if (!actionable(event) || stage !== "edit" || extras.length >= 200) return;
    appendExtra().name.focus(); actions();
  }
  function appendExtra(initial = { section: "Deck", name: "", quantity: "" }) {
    const row = {}, alive = () => extras.includes(row);
    row.section = local(el("select", { "aria-label": "Extra card section" }, BOX_CHECK_SECTIONS.map(section => el("option", { value: section, text: section }))), alive);
    row.section.value = initial.section;
    acceptedValues.set(row.section, row.section.value);
    row.name = local(el("input", { type: "text", maxlength: 200, autocomplete: "off", value: initial.name, "aria-label": "Extra card exact canonical name" }), alive);
    row.input = local(el("input", { type: "number", inputmode: "numeric", min: 1, max: 9999, step: 1,
      value: String(initial.quantity), "aria-label": "Extra physical quantity" }), alive);
    row.node = el("div", { class: "panel" }, el("label", { class: "field" }, el("span", { text: "Section" }), row.section),
      el("label", { class: "field" }, el("span", { text: "Exact canonical card name" }), row.name),
      el("label", { class: "field" }, el("span", { text: "Physical quantity" }), row.input),
      el("button", { type: "button", class: "btn btn-sm", text: "Remove extra", onclick: event => {
        if (!actionable(event) || stage !== "edit" || !alive()) return;
        extras.splice(extras.indexOf(row), 1); row.node.remove(); actions();
      } }));
    extras.push(row); extraFields.append(row.node);
    return row;
  }
  function setLocalValue(input, value) {
    input.value = String(value);
    acceptedValues.set(input, input.value);
  }
  function setCount(row, value) {
    setLocalValue(row.input, value);
  }
  function currentPrintingEvidence() {
    const evidenceByName = new Map();
    for (const [section, scanned] of scannedPrintings) {
      for (const { name, quantity: counted, printingSuggestions } of scanned) {
        const regular = expected.find(row => row.section === section && row.physical.kind !== "marker" && row.physical.name === name);
        if (regular?.physical.basic || /^(?:Snow-Covered )?(?:Plains|Island|Swamp|Mountain|Forest|Wastes)$/.test(name)) continue;
        const extra = extras.find(row => row.section.value === section && row.name.value === name);
        if (!Object.hasOwn(auditOffers, name) && (!extra || expected.some(row => row.physical.name === name))) continue;
        const input = regular?.input || extra?.input;
        if (!input || quantity(input, 0) !== counted) continue;
        if (!evidenceByName.has(name)) evidenceByName.set(name, []);
        evidenceByName.get(name).push({ section, counted, printingSuggestions });
      }
    }
    return evidenceByName;
  }
  function sayPrintingStatus(text) {
    printingStatus.hidden = false;
    printingStatus.textContent = text;
  }
  function updatePrintingChoices(restored) {
    if (!printingControls.size) return;
    const observed = packBoxPrintingCounts(expected, expected.map(row => ({ quantity: quantity(row.input, 0) || 0 })),
      extras.map(row => ({ name: row.name.value, quantity: quantity(row.input, 1) || 0 })));
    const evidenceByName = currentPrintingEvidence(), suggestions = [], recheck = [];
    for (const [name, control] of printingControls) {
      const held = observed.get(name) || 0;
      const scan = evidenceByName.get(name);
      const signature = scan ? JSON.stringify([held, scan]) : null;
      const lastChoice = restored?.get(name);
      if (lastChoice) {
        control.setHeld(held, setLocalValue, lastChoice.counts);
        control.inputs.forEach((input, index) => setLocalValue(input, lastChoice.values[index]));
      }
      const confirmed = confirmedScanPrintings.get(name);
      if (confirmed && confirmed.signature !== signature) {
        control.inputs.forEach((input, index) => setLocalValue(input, confirmed.previous[index]));
        confirmedScanPrintings.delete(name);
        recheck.push(name);
      }
      control.setHeld(held, setLocalValue);
      if (scan) suggestions.push({ name, held, signature, rows: scan.flatMap(row => row.printingSuggestions) });
    }
    if (recheck.length && printingStatus) sayPrintingStatus(`Review printing choices again for ${recheck.join(", ")}. The scan or count changed.`);
    if (printingReview) drawScannedPrintings(suggestions);
  }
  function drawScannedPrintings(suggestions) {
    const key = JSON.stringify(suggestions);
    if (key === printingReviewKey) return;
    printingReviewKey = key;
    printingReview.hidden = !suggestions.length;
    clear(printingReview);
    if (!suggestions.length) return;
    printingReview.append(el("h2", { text: "Review scanned printings" }),
      el("p", { class: "sub", text: "Check the set, number and finish against the cards. Using the suggestions replaces this card’s printing choices. You can fill in other copies under Record printing." }),
      el("ul", { class: "col-scan-list" }, suggestions.map(({ name, held, signature, rows }) => {
        const { picks, unresolved, descriptions } = boxCheckPrintingScan(printingOffers[name], rows, held);
        const control = printingControls.get(name);
        return el("li", { class: "col-scan-line" },
          el("strong", { class: "col-scan-what", text: name }), el("span", { text: descriptions.join(", ") }),
          unresolved ? el("button", { type: "button", class: "btn btn-quiet", text: "Choose printing or finish",
            "aria-label": `Choose printing or finish for ${name}`, onclick: event => {
              if (!actionable(event) || stage !== "edit" || !printingReview.contains(event.currentTarget)) return;
              const details = control.node.closest("details");
              if (details) details.open = true;
              control.focusTarget()?.focus();
            } }) : null,
          picks.size ? el("button", { type: "button", class: "btn", text: "Use scanned printings",
            "aria-label": `Use scanned printings for ${name}`, onclick: event => {
              if (!actionable(event) || stage !== "edit" || !printingReview.contains(event.currentTarget)) return;
              if (!confirmedScanPrintings.has(name)) {
                confirmedScanPrintings.set(name, { signature, previous: control.inputs.map(input => input.value) });
              }
              control.choose(picks, setLocalValue);
              sayPrintingStatus(`${name} printing choices are ready to review.`);
              actions();
            } }) : null);
      })));
  }
  function clearExtras(section) {
    for (let index = extras.length - 1; index >= 0; index--) {
      const row = extras[index];
      if (section === undefined || row.section.value === section) {
        row.node.remove(); extras.splice(index, 1);
      }
    }
  }
  const applySectionScan = new Map();
  function addSectionScans() {
    const nextScan = new Map();
    const ordered = ["Deck", "Commander", "Companion", "Sideboard"];
    const buttons = ordered.map(section => {
      const label = boxCheckSectionLabel(section), sectionRows = expected.filter(row => row.section === section);
      const total = sectionRows.reduce((sum, row) => sum + row.physical.quantity, 0);
      const carried = el("span", { class: "sub", text: scannedSections.has(section) ? "Count carried over" :
        total ? `${num(total)} expected` : "Only if you find cards here" });
      function openScan() {
        const active = () => current() && stage === "edit" && !pending && !needsRefresh && button.isConnected;
        if (!active()) return;
        if (page?.openSection) return page.openSection(section, 200 - extras.filter(row => row.section.value !== section).length);
        return startBoxSectionScan(section, sectionRows, { space: deckSpaceOf(deck.id), deckId: deck.id,
          deckTitle: deck.title, scan: evidence.meta.scan, current: active, auditOffers,
          maxExtras: 200 - extras.filter(row => row.section.value !== section).length,
          useCount, nested: Boolean(page?.dialog) });
      }
      function useCount(quantities, extra, printings) {
        for (const key of choices.keys()) {
          const [kind, subject] = JSON.parse(key);
          if (kind === "printing" || subject === section) choices.delete(key);
        }
        sectionRows.forEach((row, index) => setCount(row, quantities[index]));
        clearExtras(section); extra.forEach(appendExtra);
        scannedSections.add(section);
        const counted = quantities.reduce((sum, qty) => sum + qty, 0) + extra.reduce((sum, row) => sum + row.quantity, 0);
        carried.textContent = `Last scan ${num(counted)} counted · ${num(total)} expected`;
        scannedPrintings.set(section, printings);
        error.textContent = ""; syncTicks(); actions();
        const next = ordered.find(name => nextScan.has(name) && expected.some(row => row.section === name && quantity(row.input, 0) === null));
        const printing = printingReview && !printingReview.hidden ? printingReview.querySelector("button") : null;
        (nextScan.get(next) || printing || ctx.sheet.foot.querySelector(".btn-primary") || button).focus();
      }
      const button = el("button", { type: "button", class: "btn", text: `Scan ${label}`, onclick: event => {
        if (actionable(event)) openScan();
      } });
      applySectionScan.set(section, useCount);
      if (section === "Deck") ctx.scanMainDeck = openScan;
      controls.push(button);
      if (total) nextScan.set(section, button);
      return el("div", { class: "box-check-scan-choice" }, button, carried);
    });
    scanControls.append(el("div", { class: "actions" }, buttons));
  }
  let extraFields;
  if (!evidence) {
    guidance.hidden = Boolean(page);
    editing.append(el("p", { class: "box box-warn", text: deck.take_apart?.reason || "The recorded physical contents could not be loaded." }));
  }
  else {
    if (evidence.meta.checked_on && !page) editing.append(boxCheckDateNote({ box_checked_on: evidence.meta.checked_on }));
    for (const section of BOX_CHECK_SECTIONS) {
      const rows = evidence.physical.sections[section]; if (!rows?.length) continue;
      const tiles = el("div", { class: page ? "box-check-rows" : "card-tiles" });
      editing.append(el("section", { class: page ? "panel box-check-section" : null },
        el(page ? "h2" : "h3", { text: page && section === "Deck" ? "Main deck" : section, tabindex: page ? "-1" : null }), tiles));
      rows.forEach((physical, index) => {
        const row = { section, index, physical };
        row.input = local(el("input", { type: "number", inputmode: "numeric", min: 0, max: 9999, step: 1, value: "",
          "aria-label": section + ": found physical quantity for " + packBoxRowWords(physical), placeholder: page ? "–" : "Unreviewed" }));
        row.tick = el("input", { type: "checkbox", "aria-label": section + ": all " + physical.quantity + " " + packBoxRowWords(physical) + " found",
          onchange: () => {
            if (!here() || stage !== "edit" || pending || saved || needsRefresh || !row.tick.isConnected || !editing.contains(row.tick)) {
              row.tick.checked = acceptedValues.get(row.tick); return;
            }
            row.tick.checked = Boolean(row.tick.checked); row.input.value = row.tick.checked ? String(physical.quantity) : "";
            acceptedValues.set(row.tick, row.tick.checked); acceptedValues.set(row.input, row.input.value);
            actions();
          } });
        acceptedValues.set(row.tick, false);
        const art = !page && physical.name && data.box_check_cards?.[physical.name];
        const card = art && art.name === physical.name ? art : null;
        const offer = physical.name && !printingControls.has(physical.name) ? printingOffers[physical.name] : null;
        const choice = offer ? boxCheckPrintingControl(physical.name, offer, (input, valid) => local(input, valid, changed => {
          const confirmed = confirmedScanPrintings.get(physical.name);
          if (confirmed) confirmed.previous[choice.inputs.indexOf(changed)] = changed.value;
        })) : null;
        if (choice) printingControls.set(physical.name, choice);
        tiles.append(page ? el("div", { class: "box-check-row" },
          el("label", { class: "choice box-check-name" }, row.tick,
            el("span", { text: `${physical.quantity} × ${packBoxRowWords(physical)}` })),
          el("label", { class: "field box-check-found" }, el("span", { text: "Found" }), row.input),
          choice ? el("details", { class: "box-check-printing-option" }, el("summary", { text: "Record printing" }), choice.node) : null)
          : el("div", {}, cardTile(card, { name: packBoxRowWords(physical), qty: physical.quantity, check: row.tick,
          meta: physical.name ? "Representative art; printing and finish unconfirmed" : "Unnamed physical placeholder" }),
          el("label", { class: "field" }, el("span", { text: "Found (0 means reviewed and missing)" }), row.input),
          choice ? choice.node : null));
        expected.push(row);
      });
    }
    extraFields = el("div");
    editing.append(el("section", {}, page ? null : el("h3", { text: "Extra cards found" }),
      page ? null : el("p", { class: "sub", text: "Use the exact canonical card name; the server checks it before saving. Extras stay separate from missing recorded rows." }),
      extraFields, el("button", { type: "button", class: "btn", text: "Add extra card", onclick: addExtra })));
    if (scanControls) addSectionScans();
    if (!evidence.meta.editable) editing.append(el("p", { class: "sub", text: evidence.meta.why_not || "You cannot save a check date for this deck." }));
    if (page && evidence.meta.checked_on) editing.append(boxCheckDateNote({ box_checked_on: evidence.meta.checked_on }));
  }
  function afterClose() {
    if (pending || refreshed || !owner()) return;
    if (!saved && !needsRefresh) { view.reviewing = false; packProgress(view); return; }
    view.boxCheckRefresh = { data };
    const entry = ctx.sheet.entry;
    const stop = () => { window.removeEventListener("popstate", landed); window.removeEventListener("hashchange", stop); };
    const landed = () => {
      stop();
      if (refreshed || !owner() || entry && (history.state?.sheet === entry.token || history.state?.pos !== entry.pos - 1)) return;
      refreshed = true; view.reviewing = false; view.boxCheckRefresh = null; clearTimeout(view.timer); view.run();
    };
    if (!entry || entry.fromHistory || history.state?.sheet !== entry.token) landed();
    else { window.addEventListener("popstate", landed); window.addEventListener("hashchange", stop); }
  }
  async function save(event, checked = review) {
    if (!actionable(event, ctx.sheet.foot) || editorReading || stage !== "review" || !evidence.meta.editable || !review
        || checked.printingConflicts.length || checked.fixedPrintingConflicts.length
        || JSON.stringify(snapshot()) !== JSON.stringify(review)) return;
    const trigger = document.activeElement;
    const focusOwned = () => document.activeElement === trigger || document.activeElement === document.body || !document.activeElement?.isConnected;
    pending = true; page?.saving?.(true); error.textContent = ""; if (!page) packSaving(view, true); actions();
    try {
      const answer = await boxSaveWithReadback("/api/deck/box-check", { id: deck.id, expect: evidence.meta.expect,
        recipe_sha256: evidence.meta.recipe_sha256, rows: checked.rows, extras: checked.extras,
        ...(checked.printings ? { printings: checked.printings } : {}) },
      receipt => packBoxReceipt(receipt, deck, evidence, checked), owner,
      (meta, fresh) => boxCheckRecorded(meta, fresh.today, evidence.meta, checked));
      invalidateLibrary();
      if (!owner()) return;
      saved = true; stage = "saved"; view.boxCheckRefresh = { data }; page?.boxSaved?.();
      sourceSha = answer.sha256;
      if (current()) {
        const confirmation = el("p", { role: "status", tabindex: "-1", text: answer.readBack
          ? "The box record shows a check on " + answer.checked_on + (checked.printings ? " with the printings you chose." : ".")
          : answer.box_confirmed
          ? "Box contents confirmed on " + answer.checked_on + (answer.printings_changed ? " with the printings you chose." : ".")
          : page && !checked.missing.length && !checked.extra.length ? `Last box check recorded: ${answer.checked_on}${answer.printings_changed ? ", with the printings you chose" : ""}.`
          : "Last box check recorded: " + answer.checked_on
          + ". Contents may have changed since. " + (answer.printings_changed
            ? "The date and the printings chosen were saved; the counts weren't. "
            : "Only the date was saved; ") + "keep this difference review until you are done." });
        reviewing.append(confirmation); actions(); if (here() && focusOwned()) confirmation.focus();
      }
    } catch (failure) {
      invalidateLibrary();
      if (!owner()) return;
      if (failure.status === 400 && current()) {
        stage = "edit"; guidance.hidden = false; editing.hidden = false; reviewing.hidden = true;
        error.textContent = failure.message + " Review the corrected counts and exact card names before saving again.";
      } else {
        requireBoxReload();
        error.textContent = (failure.status ? failure.message : "The box check result could not be confirmed.")
          + (page ? " Reload the box before saving again." : " Reload the plan before saving again.");
      }
      if (here() && focusOwned()) error.focus();
    } finally {
      pending = false; page?.saving?.(false);
      if (owner()) {
        if (!page) packSaving(view, false);
        if (current()) actions();
        else if (ctx.sheet.closed) afterClose();
      }
    }
  }
  if (returning) {
    expected.forEach((row, index) => setCount(row, returning.rows[index].quantity));
    returning.extras.forEach(appendExtra);
    const printingsChanged = returning.printingOffers !== printingOfferKey;
    updatePrintingChoices(printingsChanged ? null : new Map(returning.printingValues));
    const recordChanged = returning.expect !== evidence.meta.expect;
    if (printingsChanged || recordChanged) ctx.sheet.body.insertBefore(el("p", { class: "box box-info", text: [
      recordChanged ? "The deck record changed. The packed checklist still matches." : null,
      printingsChanged ? "Review any printing choices against the current collection." : null,
      "Review the restored count before saving.",
    ].filter(Boolean).join(" ") }), ctx.sheet.body.children[0]);
    syncTicks();
    review = snapshot();
    if (review && returning.stage !== "edit") {
      stage = "review"; guidance.hidden = true; editing.hidden = true; reviewing.hidden = false; differences();
    }
  }
  if (page?.received) {
    stage = "edit";
    guidance.hidden = false; editing.hidden = false; reviewing.hidden = true;
    const { section, quantities, extra, printings } = page.received;
    applySectionScan.get(section)?.(quantities, extra, printings);
  }
  ctx.receiveSection = ({section, quantities, extra, printings}) => {
    if (stage === "edit" && !pending && !saved && !needsRefresh && current()) {
      applySectionScan.get(section)?.(quantities, extra, printings);
    }
  };
  ctx.extraLimit = section => 200 - extras.filter(row => row.section.value !== section).length;
  actions();
  if (stage === "review") reviewing.querySelector(page ? "h2" : "h3").focus();
  return ctx;
}
