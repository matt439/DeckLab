/* Correct a deck's recorded physical build from a reviewed box check: preview, then one confirmed save. */
"use strict";

function boxRepairCounts(rows) {
  return Array.isArray(rows) && rows.every(row => row && typeof row.name === "string" && Number.isSafeInteger(row.quantity) && row.quantity > 0);
}

function boxRepairPrintingsMatch(actual, expected) {
  const keys = choices => Object.keys(choices || {}).sort();
  if (JSON.stringify(keys(actual)) !== JSON.stringify(keys(expected))) return false;
  const lines = picks => picks.map(p => JSON.stringify([p?.set, p?.collector_number, p?.finish, p?.quantity])).sort();
  return keys(expected).every(name => Array.isArray(actual[name]) && JSON.stringify(lines(actual[name])) === JSON.stringify(lines(expected[name])));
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
  const parts = [el("h4", { text: "The corrected box record" }),
    el("p", { text: `${plural(answer.card_count, "card")} packed in this box. Based on the ${listName(answer.version)}.` })];
  for (const section of BOX_CHECK_SECTIONS) {
    const rows = answer.sections[section]; if (!rows?.length) continue;
    parts.push(el("section", {}, el("h5", { text: section }),
      el("ul", { class: "box-repair-rows" }, rows.map(row => el("li", { text: row.quantity + " x " + packBoxRowWords(row) })))));
  }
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
  return parts;
}

/** The offer inside the difference review. options: host, here(), busy(value), payload(), saved(answer). */
function boxRepairOffer(deck, evidence, review, options) {
  let preview = null, pending = false, reloadRequired = false;
  const error = el("p", { class: "form-error", role: "alert", tabindex: "-1" }), body = el("div");
  const live = event => options.here() && !pending && !reloadRequired && event?.currentTarget?.isConnected
    && options.host.contains(event.currentTarget);
  const busy = value => { pending = value; options.busy(value); draw(); };
  const restoreFocus = (owned, target) => {
    if (owned && target?.isConnected && (!document.activeElement?.isConnected || document.activeElement === document.body)) {
      target.focus();
    }
  };
  const requireReload = () => { reloadRequired = true; options.stale?.(); };
  function draw() {
    const buttons = [];
    if (!reloadRequired) {
      if (!preview) buttons.push(el("button", { type: "button", class: "btn btn-secondary box-repair-preview", disabled: pending,
        text: pending ? "Working out the corrected box…" : "Preview corrected box", onclick: ask }));
      else buttons.push(el("button", { type: "button", class: "btn btn-primary box-repair-save", disabled: pending,
        text: pending ? "Saving the corrected box…" : "Save corrected box", onclick: save }),
      el("button", { type: "button", class: "btn btn-quiet", disabled: pending, text: "Don't correct", onclick: event => {
        if (!live(event)) return;
        const owned = document.activeElement === event.currentTarget;
        preview = null; clear(body); error.textContent = ""; draw();
        restoreFocus(owned, options.host.querySelector(".box-repair-preview"));
      } }));
    }
    clear(options.host).append(el(options.scanned ? "h3" : "h4", { text: options.scanned ? "Keep the box as scanned" : "Correct the recorded box" }),
      el("p", { class: "sub", text: "Preview which cards this box will reserve. Save the corrected contents if they match the physical box." }),
      body, el("div", { class: "actions" }, buttons), error);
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
      const answer = await apiWrite("/api/deck/box-repair", { ...options.payload(), confirm: true, result_sha256: preview.result_sha256 });
      invalidateLibrary();
      if (answer?.saved !== true || answer.id !== deck.id || answer.result_sha256 !== preview.result_sha256
          || typeof answer.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(answer.sha256) || boxCheckDate(answer.checked_on) === null
          || !boxRepairPrintingsMatch(answer.printings, preview.printings))
        throw new ApiError(0, "The save could not be confirmed.");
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
        const uncertain = failure.status === 0 || failure.status >= 500 || (failure.status >= 200 && failure.status < 300);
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
