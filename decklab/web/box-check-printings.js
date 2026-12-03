/* Check box's "Which printing?" (lib/api/box_check_printings.py): for each card the box holds that the
 * collection has in two or more printings, which of them are in this box. The choices are local until Save
 * check date, which saves them to the deck's Printings in box line in the same save as the date. A card left
 * as "Not recorded" (or at 0) records nothing; the deck page's Printings in box… changes them later too. */
"use strict";

/** The deck's validated offers, {name: {held, recorded, options}}, or {} (no picker) when they're malformed. */
function boxCheckPrintingOffers(meta) {
  const offers = meta?.printings;
  if (!offers || typeof offers !== "object" || Array.isArray(offers)) return {};
  const whole = (n, max = 9999) => Number.isSafeInteger(n) && n >= 0 && n <= max;
  const text = (s) => typeof s === "string" && s.length > 0 && s.length <= 300 && !/[\u0000-\u001f\u007f]/.test(s);
  const out = {};
  for (const [name, offer] of Object.entries(offers)) {
    if (!text(name) || !offer || !whole(offer.held) || offer.held < 1 || !whole(offer.recorded) || offer.recorded > offer.held
        || !Array.isArray(offer.options) || offer.options.length < 2 || offer.options.length > 100) continue;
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
function boxCheckPrintingSummary(changes, note = "Save check date saves these to the deck's Printings in box in the same save.") {
  const names = Object.keys(changes || {});
  if (!names.length) return null;
  return el("section", { class: "box-check-printings-review" }, el("h4", { text: "Printings to record" }),
    el("ul", {}, names.map((name) => el("li", { text: name + ": " + (changes[name].length
      ? changes[name].map((p) => p.set.toUpperCase() + " " + p.collector_number + (p.finish === "nonfoil" ? "" : " " + p.finish)
        + (p.quantity > 1 ? " ×" + p.quantity : "")).join(", ") : "not recorded") }))),
    el("p", { class: "sub", text: note }));
}
