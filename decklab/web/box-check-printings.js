/* Check box's "Which printing?" (lib/api/box_check_printings.py): for each card the box holds that the
 * collection has in two or more printings, which of them are in this box. The choices are local until Save
 * check date, which saves them to the deck's Printings in box line in the same save as the date. A card left
 * as "Not recorded" (or at 0) records nothing; the deck page's Printings in box… changes them later too. */
"use strict";

/** The deck's validated offers, {name: {held, recorded, options}}, or {} (no picker) when they're malformed. */
function boxCheckPrintingOffers(meta, includeAudit = false) {
  const raw = meta?.printings;
  const offers = raw == null && includeAudit && meta?.audit_printings ? {} : raw;
  if (!offers || typeof offers !== "object" || Array.isArray(offers)) return {};
  const whole = (n, max = 9999) => Number.isSafeInteger(n) && n >= 0 && n <= max;
  const text = (s) => typeof s === "string" && s.length > 0 && s.length <= 300 && !/[\u0000-\u001f\u007f]/.test(s);
  const out = {};
  const sources = Object.entries(offers);
  const audit = includeAudit && meta.audit_printings;
  if (audit && typeof audit === "object" && !Array.isArray(audit)) {
    sources.push(...Object.entries(audit).filter(([name, offer]) => !Object.hasOwn(offers, name) && offer?.options?.length <= 1));
  }
  for (const [name, offer] of sources) {
    if (!text(name) || !offer || !whole(offer.held) || offer.held < 1 || !whole(offer.recorded) || offer.recorded > offer.held
        || !Array.isArray(offer.options) || (Object.hasOwn(offers, name) && offer.options.length < 2) || offer.options.length > 100) continue;
    const seen = new Set();
    const good = offer.options.every((o) => o && text(o.set) && text(o.collector_number) && ["nonfoil", "foil", "etched"].includes(o.finish)
      && text(o.label) && (o.set_name === "" || text(o.set_name)) && whole(o.free) && whole(o.recorded)
      && !seen.has(o.set + "|" + o.collector_number + "|" + o.finish) && seen.add(o.set + "|" + o.collector_number + "|" + o.finish));
    if (good && offer.options.reduce((sum, o) => sum + o.recorded, 0) === offer.recorded) out[name] = offer;
  }
  return out;
}

/** Use a dropdown for a single copy and counts when the corrected box can hold more.
 * Both sets of registered values can be restored from a paused review. */
function boxCheckPrintingControl(name, offer, register) {
  let held = offer.held, useCounts = held > 1;
  const maxOf = option => Math.max(option.recorded, Math.min(held, option.free));
  const words = (option) => packPrintingName(option)
    + (option.recorded ? " (recorded)" : option.free ? "" : " (all in other boxes)");
  const wrap = el("div", { class: "box-check-printing" });
  const legend = el("p", { class: "box-check-printing-title" }, el("strong", { text: "Which printing?" }), " ",
    el("span", { class: "sub", text: plural(offer.options.length, "printing") + " owned" }));
  wrap.append(legend);
  let select;
  if (offer.held === 1) {
    select = el("select", { "aria-label": name + ": which printing is in the box" },
      el("option", { value: "", text: "Not recorded" }),
      offer.options.map((option, index) => el("option", { value: String(index), text: words(option),
        disabled: !maxOf(option) })));
    const recorded = offer.options.findIndex((option) => option.recorded > 0);
    select.value = recorded >= 0 ? String(recorded) : "";
    register(select, () => !useCounts);
    wrap.append(select);
  }
  const counts = el("div", { hidden: !useCounts }), hint = el("p", { class: "sub" });
  const quantities = offer.options.map(option => {
    const input = register(el("input", { type: "number", inputmode: "numeric", min: 0, step: 1,
      value: String(option.recorded), "aria-label": name + ": copies of " + option.label + " in the box" }), () => useCounts);
    counts.append(el("label", { class: "field box-check-printing-count" }, el("span", { text: words(option) }), input));
    return { option, input };
  });
  counts.append(hint); wrap.append(counts);
  updateCounts();
  function updateCounts() {
    for (const { option, input } of quantities) input.setAttribute("max", maxOf(option));
    hint.textContent = (held > offer.held ? "You found " : "The box holds ") + plural(held, "copy", "copies")
      + ". Leave a printing at 0 when you don't know.";
  }
  function setHeld(observed, setValue, restoreCounts = false) {
    const maximum = Math.max(offer.held, observed);
    if (maximum !== held) { held = maximum; updateCounts(); }
    if (useCounts || (held === 1 && !restoreCounts)) return;
    const selected = select.value === "" ? null : offer.options[Number(select.value)];
    useCounts = true;
    choose(new Map(selected ? [[selected, 1]] : []), setValue);
    select.hidden = true; counts.hidden = false;
  }
  function read() {
    if (!useCounts) {
      if (select.value === "") return [];
      const option = offer.options[Number(select.value)];
      return option && maxOf(option) ? [{ set: option.set, collector_number: option.collector_number,
        finish: option.finish, quantity: 1 }] : null;
    }
    const out = [];
    let total = 0;
    for (const { option, input } of quantities) {
      const value = input.value.trim() === "" ? 0 : Number(input.value);
      if (!/^\d*$/.test(input.value.trim()) || !Number.isSafeInteger(value) || value < 0 || value > maxOf(option)) return null;
      total += value;
      if (value) out.push({ set: option.set, collector_number: option.collector_number, finish: option.finish, quantity: value });
    }
    return total <= held ? out : null;
  }
  function choose(picks, setValue) {
    if (useCounts) {
      for (const { option, input } of quantities) setValue(input, String(picks.get(option) || 0));
      return;
    }
    const option = offer.options.findIndex(option => picks.has(option));
    setValue(select, option < 0 ? "" : String(option));
  }
  const key = (picks) => JSON.stringify(picks.map((p) => [p.set, p.collector_number, p.finish, p.quantity]).sort());
  const before = key(offer.options.filter((o) => o.recorded).map((o) => ({ set: o.set, collector_number: o.collector_number,
    finish: o.finish, quantity: o.recorded })));
  const inputs = [...(select ? [select] : []), ...quantities.map(row => row.input)];
  return { name, node: wrap, inputs, read, choose, setHeld, usesCounts: () => useCounts, focusTarget: () => useCounts ? quantities[0].input : select,
    changed: () => { const picks = read(); return picks !== null && key(picks) !== before; } };
}

/** A scan suggests copies. Match them to current collection offers before asking the user to use them. */
function boxCheckPrintingScan(offer, suggestions, held = offer.held) {
  const picks = new Map(), descriptions = new Map();
  let unresolved = false;
  for (const { set, collector_number, finish, quantity } of suggestions) {
    const matches = offer.options.filter(option => option.set === set && option.collector_number === collector_number
      && (!finish || option.finish === finish));
    const match = matches.length === 1 ? matches[0] : null;
    const finishLabel = finish ? COL_FINISH_WORDS[finish] : match ? `${COL_FINISH_WORDS[match.finish]} proposed` : "finish to check";
    const label = `${set.toUpperCase()} ${collector_number} · ${finishLabel}`;
    descriptions.set(label, (descriptions.get(label) || 0) + quantity);
    if (match) picks.set(match, (picks.get(match) || 0) + quantity);
    else unresolved = true;
  }
  for (const [option, quantity] of picks) {
    if (quantity <= Math.max(option.free, option.recorded)) continue;
    picks.delete(option); unresolved = true;
  }
  if ([...picks.values()].reduce((total, quantity) => total + quantity, 0) > held) {
    picks.clear(); unresolved = true;
  }
  return { picks, unresolved, descriptions: [...descriptions].map(([label, quantity]) => `${quantity} × ${label}`) };
}

/** A deck assigns printings by card name across all of its physical sections. */
function boxAuditPrintingDifferences(offers, evidenceByName, selectedPrintings, observedCounts) {
  const differences = [];
  const linesFor = (offer, counts) => offer.options.filter(option => counts.get(option) > 0).map(option => ({
    set: option.set, collector_number: option.collector_number, finish: option.finish, quantity: counts.get(option),
  }));
  const describe = (lines, total) => {
    const parts = lines.map(line => `${line.quantity} × ${line.set.toUpperCase()} ${line.collector_number} · ${COL_FINISH_WORDS[line.finish] || "finish unconfirmed"}`);
    const unknown = total - lines.reduce((sum, line) => sum + line.quantity, 0);
    if (unknown > 0) parts.push(`${unknown} × printing unrecorded`);
    return parts.join(", ") || "None recorded";
  };
  for (const name of new Set([...Object.keys(offers), ...evidenceByName.keys()])) {
    const offer = Object.hasOwn(offers, name) ? offers[name] : null;
    const observed = observedCounts.get(name) || 0;
    const manual = Object.hasOwn(selectedPrintings || {}, name);
    let suggestions;
    let complete = true;
    if (manual) {
      suggestions = selectedPrintings[name];
    } else {
      // A count without its printing, including a copy counted by hand in another
      // section, cannot establish which previously recorded assignment to replace.
      const sections = evidenceByName.get(name);
      if (!sections?.length || !observed) continue;
      complete = sections.reduce((sum, row) => sum + row.counted, 0) === observed &&
        sections.every(row => row.printingSuggestions.reduce((sum, p) => sum + p.quantity, 0) === row.counted);
      suggestions = sections.flatMap(row => row.printingSuggestions);
    }
    if (suggestions.some(p => !Number.isSafeInteger(p.quantity) || p.quantity < 1 || !p.set || !p.collector_number ||
        (p.finish !== "" && !Object.hasOwn(COL_FINISH_WORDS, p.finish)))) continue;
    const finishKnown = suggestions.every(p => p.finish);
    const unowned = !offer || suggestions.some(p => !offer.options.some(o => p.set === o.set && p.collector_number === o.collector_number &&
      (!p.finish || p.finish === o.finish)));
    const sole = offer?.options.length === 1 && !offer.recorded ? offer.options[0] : null;
    // Surface a blocked informational diff whenever partial or finish-unconfirmed scan
    // evidence conflicts with the recorded or sole-owned printing, rather than dropping it.
    let partialMismatch = false;
    if (!complete || !finishKnown) {
      if (!offer) continue;
      if (unowned) {
        partialMismatch = true;
      } else if (offer.recorded > 0) {
        const used = new Map();
        for (const p of suggestions) {
          const match = offer.options.find(o => o.recorded > 0 && p.set === o.set &&
            p.collector_number === o.collector_number && (!p.finish || p.finish === o.finish));
          if (!match) { partialMismatch = true; break; }
          const next = (used.get(match) || 0) + p.quantity;
          if (next > match.recorded) { partialMismatch = true; break; }
          used.set(match, next);
        }
      } else if (sole) {
        partialMismatch = suggestions.some(p => p.set !== sole.set || p.collector_number !== sole.collector_number ||
          (p.finish && p.finish !== sole.finish));
      }
      if (!partialMismatch) continue;
    }
    const { picks, unresolved } = offer
      ? boxCheckPrintingScan(offer, suggestions, manual ? Math.max(offer.held, observed) : observed)
      : {picks: new Map(), unresolved: true};
    const currentLines = offer ? linesFor(offer, new Map(offer.options.map(option => [option, option.recorded]))) : [];
    let scannedLines = offer && !partialMismatch ? linesFor(offer, picks) : [];
    let disabledReason = "";
    if (unresolved || !offer || partialMismatch) {
      // Retain what was read even when none of those physical copies can be assigned.
      // Count unknown finishes as observations only. The save requires exact identities.
      const byPrinting = new Map();
      for (const { set, collector_number, finish, quantity } of suggestions) {
        const key = JSON.stringify([set, collector_number, finish]);
        const entry = byPrinting.get(key);
        if (entry) entry.quantity += quantity;
        else byPrinting.set(key, {set, collector_number, finish, quantity});
      }
      scannedLines = [...byPrinting.values()];
      if (unowned) disabledReason = "Not in your collection — add it or keep current printing.";
      else if (unresolved) disabledReason = "There are too few available copies of this printing. Check the collection and other deck boxes before accepting it.";
      else if (!finishKnown) disabledReason = "Finish unconfirmed in scan — check the physical finish or keep current printing.";
      else disabledReason = "Only some copies had their printing scanned — scan all copies or record printings manually.";
    }
    if (JSON.stringify(currentLines) === JSON.stringify(scannedLines)) continue;
    if (sole && !manual && !disabledReason) continue;
    const current = describe(currentLines, offer?.held || 0) + (sole
      ? ` (only owned printing: ${sole.set.toUpperCase()} ${sole.collector_number} · ${COL_FINISH_WORDS[sole.finish]})` : "");
    differences.push({ name, key: JSON.stringify(["printing", name, currentLines, scannedLines, disabledReason]),
      current, scanned: describe(scannedLines, observed), currentLines, scannedLines, disabledReason });
  }
  return differences;
}

/** The changed and explicitly confirmed choices, or null while a choice is out of range. */
function boxCheckPrintingChanges(controls, confirmed) {
  const out = {};
  for (const control of controls) {
    if (!control.node.isConnected) return null;
    const picks = control.read();
    if (picks === null) return null;
    if (control.changed() || confirmed?.has(control.name)) out[control.name] = picks;
  }
  return out;
}

/** "Sol Ring: SLD 2807" lines for the review step. */
function boxCheckPrintingSummary(changes, note = "Accept & save check date saves these to the deck's Printings in box in the same save.") {
  const names = Object.keys(changes || {});
  if (!names.length) return null;
  return el("section", { class: "box-check-printings-review" }, el("h4", { text: "Printings to record" }),
    el("ul", {}, names.map((name) => el("li", { text: name + ": " + (changes[name].length
      ? changes[name].map((p) => p.set.toUpperCase() + " " + p.collector_number + (p.finish === "nonfoil" ? "" : " " + p.finish)
        + (p.quantity > 1 ? " ×" + p.quantity : "")).join(", ") : "not recorded") }))),
    el("p", { class: "sub", text: note }));
}
