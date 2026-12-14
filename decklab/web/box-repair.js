/* Correct a deck's recorded physical build from a reviewed box check: preview, then one confirmed save. */
"use strict";

/** Physical rows are addressed by their section-local recipe index. An unlisted
 * extra remains its own observation even when it has the name of a placeholder. */
function boxAuditCountDifferences(expected, review) {
  const diffs = [];
  expected.forEach(({ section, physical }, index) => {
    const current = physical.quantity, scanned = review.rows[index].quantity;
    if (current !== scanned) diffs.push({
      key: JSON.stringify(["count", section, review.rows[index].row, current, scanned]),
      index, label: packBoxRowWords(physical), detail: boxCheckSectionLabel(section), current, scanned,
    });
  });
  review.extras.forEach(({ section, name, quantity }, index) => diffs.push({
    key: JSON.stringify(["extra", section, name, quantity]),
    extraIndex: index, label: name, detail: boxCheckSectionLabel(section), current: 0, scanned: quantity,
  }));
  return diffs;
}

/** Construct the chosen record from a copy. The scan itself stays available for
 * rechecking, and every preview and save uses the same section/row identifiers. */
function boxAuditResult(expected, review, diffs, choices) {
  const rows = review.rows.map(row => ({ ...row })), extras = [...review.extras];
  const printings = { ...review.printings };
  const moves = { missing: [], extra: [] };
  for (const diff of diffs) {
    const side = choices.get(diff.key);
    if ((side !== "current" && side !== "scanned") || (side === "scanned" && diff.disabledReason)) return null;
    if (diff.currentLines) {
      printings[diff.name] = side === "current" ? diff.currentLines : diff.scannedLines;
    } else if (side === "current") {
      if (diff.extraIndex !== undefined) {
        const { section, name, quantity } = extras[diff.extraIndex];
        moves.extra.push({ section, name, kind: "card", quantity });
        extras[diff.extraIndex] = null;
      } else {
        const { section, physical } = expected[diff.index];
        moves[diff.current > diff.scanned ? "missing" : "extra"].push({
          ...physical, section, quantity: Math.abs(diff.current - diff.scanned),
        });
        rows[diff.index].quantity = diff.current;
      }
    }
  }
  const selectedExtras = extras.filter(Boolean);
  const result = packBoxDifferences(expected, rows, selectedExtras);
  // With no box repair the current printing choices are already on the deck.
  // During a repair retain_printings needs the explicit choice for freed copies.
  if (!result.missing.length && !result.extra.length) {
    for (const diff of diffs) if (diff.currentLines && choices.get(diff.key) === "current") delete printings[diff.name];
  }
  return { ...result, rows, extras: selectedExtras, moves,
    ...(Object.keys(printings).length ? { printings } : {}),
    printingConflicts: packBoxPrintingConflicts(packBoxPrintingCounts(expected, rows, selectedExtras), printings, "selected"),
    fixedPrintingConflicts: [],
  };
}

function boxRepairCounts(rows) {
  return Array.isArray(rows) && rows.every(row => row && typeof row.name === "string" && Number.isSafeInteger(row.quantity) && row.quantity > 0);
}

function boxRepairPrintingsMatch(actual, expected) {
  const keys = choices => Object.keys(choices || {}).sort();
  if (JSON.stringify(keys(actual)) !== JSON.stringify(keys(expected))) return false;
  const lines = picks => picks.map(p => JSON.stringify([p?.set, p?.collector_number, p?.finish, p?.quantity])).sort();
  return keys(expected).every(name => Array.isArray(actual[name]) && JSON.stringify(lines(actual[name])) === JSON.stringify(lines(expected[name])));
}

/** After a lost receipt, only a fresh read of this auditor's box can confirm the
 * intended outcome. A read never resubmits the count. */
async function boxSaveWithReadback(path, payload, valid, owner, matches) {
  try {
    const answer = await apiWrite(path, payload);
    if (!valid(answer)) throw new ApiError(0, "The save could not be confirmed.");
    return answer;
  } catch (failure) {
    if (!owner() || (failure.status >= 400 && failure.status < 500)) throw failure;
    try {
      const fresh = await api("/api/deck/box-check?" + new URLSearchParams({ id: payload.id }), { wakeHop: false });
      if (owner()) {
        const box = fresh.decks?.find(item => item.id === payload.id && item.completion?.status === "built");
        const meta = box && packBoxCheckEvidence(box)?.meta;
        if (meta?.editable && boxCheckDate(meta.checked_on) && matches(meta, fresh)) {
          return { readBack: true, sha256: meta.expect, checked_on: meta.checked_on };
        }
      }
    } catch { /* The caller keeps the review available for a fresh comparison. */ }
    throw failure;
  }
}

function boxCheckRecorded(meta, today, original, checked) {
  if (meta.checked_on !== today || meta.recipe_sha256 !== original.recipe_sha256 || original.provisional
      || !/^[a-f0-9]{64}$/.test(original.resume_key) || meta.resume_key !== original.resume_key) return false;
  const offers = boxCheckPrintingOffers(meta, true);
  const recorded = {};
  for (const name of Object.keys(checked.printings || {})) {
    if (!Object.hasOwn(offers, name)) return false;
    recorded[name] = offers[name].options.filter(option => option.recorded).map(option => ({
      set: option.set, collector_number: option.collector_number, finish: option.finish, quantity: option.recorded,
    }));
  }
  return boxRepairPrintingsMatch(recorded, checked.printings);
}

/** A preview answer about exactly this review, or null. */
function boxRepairPreviewValid(answer, deck, evidence, review) {
  const hash = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  const names = values => Array.isArray(values) && values.every(value => typeof value === "string" && value);
  return answer?.preview === true && answer.id === deck.id && answer.recipe_sha256 === evidence.meta.recipe_sha256
    && hash(answer.result_sha256) && answer.sections && typeof answer.sections === "object"
    && Object.keys(answer.sections).every(section => BOX_CHECK_SECTIONS.includes(section) && Array.isArray(answer.sections[section]))
    && Number.isSafeInteger(answer.card_count) && answer.card_count === review.found_cards
    && boxRepairCounts(answer.freed) && boxRepairCounts(answer.held) && names(answer.tokens?.cards)
    && boxRepairPrintingsMatch(answer.printings, review.printings)
    && [answer.printings_to_check, answer.tokens.no_longer_made, answer.tokens.newly_made]
      .every(values => values == null || names(values)) ? answer : null;
}

function boxRepairPreviewParts(answer) {
  const ver = packVersionLabel(answer.version);
  const parts = [el("h4", { text: "The corrected box record" }),
    el("p", { text: `${plural(answer.card_count, "card")} packed in this box.${ver ? ` Based on the ${ver}.` : ""}` })];
  const freed = answer.freed.map(row => row.quantity + " " + row.name).join(", ");
  const held = answer.held.map(row => row.quantity + " " + row.name).join(", ");
  parts.push(el("p", { text: freed ? "Free for other decks again: " + freed + "." : "No cards are freed for other decks." }),
    el("p", { text: held ? "Now held by this deck: " + held + "." : "No more cards are held by this deck." }));
  const short = answer.held.filter(row => row.short > 0);
  if (short.length) parts.push(el("p", { class: "note note-warn", text: "The collection records fewer copies than the built decks would now hold: "
    + short.map(row => row.short + " more " + row.name).join(", ") + ". Review collection copies after saving if these cards are yours." }));
  if (answer.pool_unknown) parts.push(el("p", { class: "note note-warn", text: "Current collection availability could not be confirmed." }));
  if (answer.printings_to_check?.length) parts.push(el("p", { class: "note note-warn",
    text: "Recheck exact printings for " + answer.printings_to_check.join(", ") + ". Saving clears the printing assignments that the count cannot confirm." }));
  const printings = boxCheckPrintingSummary(answer.printings, "Save corrected box records these with the corrected contents and check date.");
  if (printings) parts.push(printings);
  const tokens = answer.tokens;
  parts.push(el("p", { class: "sub", text: (tokens.cards.length ? "Packed token cards stay as recorded: " + tokens.cards.join("; ") + "."
    : tokens.recorded ? "This deck records no packed token cards; that stays as it is." : "This deck has no packed token cards recorded; that stays as it is.")
    + " Change them on the deck page if the box holds different ones." }));
  if (tokens.no_longer_made?.length) parts.push(el("p", { class: "sub", text: "The corrected cards no longer make: " + tokens.no_longer_made.join(", ") + "." }));
  if (tokens.newly_made?.length) parts.push(el("p", { class: "sub", text: "The corrected cards now also make: " + tokens.newly_made.join(", ") + "." }));
  parts.push(el("p", { class: "sub", text: "Saving updates the recorded contents, the check date and which cards this box reserves." }));
  const sections = BOX_CHECK_SECTIONS.flatMap(section => {
    const rows = answer.sections[section];
    if (!rows?.length) return [];
    return [el("section", {}, el("h5", { text: section }),
      el("ul", { class: "box-repair-rows" }, rows.map(row => el("li", { text: row.quantity + " x " + packBoxRowWords(row) }))))];
  });
  if (sections.length) {
    parts.push(el("details", { class: "box-repair-list" },
      el("summary", { text: `Show full corrected box list (${plural(answer.card_count, "card")})` }),
      ...sections));
  }
  return parts;
}

/** The offer inside the difference review. options: host, here(), busy(value), payload(), saved(answer). */
function boxRepairOffer(deck, evidence, review, options) {
  let preview = null, pending = false, reloadRequired = false;
  const error = el("p", { class: "form-error", role: "alert", tabindex: "-1" }), body = el("div");
  const live = event => options.here() && !pending && !reloadRequired && event?.currentTarget?.isConnected
    && (options.host.contains(event.currentTarget) || options.primaryHere(event.currentTarget));
  const busy = value => { pending = value; options.busy(value); draw(); };
  const restoreFocus = (owned, target) => {
    if (owned && target?.isConnected && (!document.activeElement?.isConnected || document.activeElement === document.body)) {
      target.focus();
    }
  };
  const requireReload = () => { reloadRequired = true; options.stale?.(); };
  function draw() {
    const primary = preview
      ? { text: pending ? "Saving the corrected box…" : "Save corrected box", value: "save-box-repair", onclick: save }
      : { text: pending ? "Working out the corrected box…" : "Preview corrected box", value: "preview-box-repair", onclick: ask };
    clear(options.host).append(el("h4", { text: "Selected box record" }),
      el("p", { class: "sub", text: "Preview which cards this box will reserve. Save the corrected contents when they match the physical box." }),
      body, error);
    options.setPrimary({ ...primary, kind: "primary", disabled: pending || reloadRequired });
  }
  async function ask(event) {
    if (!live(event)) return;
    const owned = document.activeElement === event.currentTarget;
    error.textContent = ""; busy(true);
    try {
      const answer = boxRepairPreviewValid(await apiWrite("/api/deck/box-repair", options.payload()), deck, evidence, review);
      if (!answer) throw new Error("The corrected box couldn't be worked out. Try the preview again.");
      if (!options.here()) return;
      const parts = boxRepairPreviewParts(answer);
      clear(body).append(...parts);
      preview = answer;
    } catch (failure) {
      if (options.here()) {
        error.textContent = failure.message || "The corrected box couldn't be worked out.";
        if (failure.status === 409) requireReload();
      }
    } finally {
      busy(false);
      const heading = preview && body.querySelector("h4");
      if (heading) heading.setAttribute("tabindex", "-1");
      restoreFocus(owned, heading || error);
    }
  }
  async function save(event) {
    if (!live(event) || !preview) return;
    const owned = document.activeElement === event.currentTarget;
    error.textContent = ""; busy(true);
    try {
      const payload = { ...options.payload(), confirm: true, result_sha256: preview.result_sha256 };
      const answer = await boxSaveWithReadback("/api/deck/box-repair", payload, receipt =>
        receipt?.saved === true && receipt.id === deck.id && receipt.result_sha256 === preview.result_sha256
        && typeof receipt.sha256 === "string" && /^[a-f0-9]{64}$/.test(receipt.sha256) && boxCheckDate(receipt.checked_on) !== null
        && boxRepairPrintingsMatch(receipt.printings, preview.printings),
      options.here, meta => meta.expect === preview.deck_sha256 && meta.expect !== payload.expect);
      invalidateLibrary();
      if (!options.here()) { busy(false); return; }
      pending = false; options.busy(false);
      const notice = el("p", { role: "status", tabindex: "-1", class: "box-repair-saved",
        text: "The recorded box now matches this check, and the check date is " + answer.checked_on + "." });
      clear(options.host).append(notice);
      restoreFocus(owned, notice);
      options.saved(answer);
      return;
    } catch (failure) {
      invalidateLibrary();
      if (options.here()) {
        const uncertain = !failure.status || failure.status >= 500 || (failure.status >= 200 && failure.status < 300);
        error.textContent = uncertain ? "The save could not be confirmed. Reload before trying again."
          : (failure.message || "The corrected box couldn't be saved.") + (failure.status === 409 ? " Reload before checking again." : "");
        if (uncertain || failure.status === 409) requireReload();
      }
    }
    busy(false);
    restoreFocus(owned, error);
  }
  draw();
}
