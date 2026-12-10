/* A physical count against the deck or storage section as it was when scanning started. */
"use strict";

const CARD_AUDIT_TEMPORARY = "Closing clears the counted cards and this difference report.";
let auditChoiceGroup = 0;

/** One physical difference, with an independent, keyboard-operable choice for its saved value. */
function auditDifferenceChoice({label, detail, current, scanned, selected, onChoose, disabledReason, counted = false}) {
  const group = "audit-difference-" + ++auditChoiceGroup;
  const source = counted ? "counted" : "scanned";
  function option(key, action, value, disabled = false) {
    const input = el("input", {type: "radio", name: group, value: key, checked: selected === key, disabled,
      "aria-describedby": disabled ? group + "-reason" : null,
      onchange: () => { if (input.checked && !input.disabled) onChoose(key); }});
    return el("label", {class: "audit-difference-option"}, input,
      el("span", {}, action, " ", el("strong", {text: typeof value === "number" ? num(value) : value})));
  }
  let delta;
  if (Number.isSafeInteger(current) && Number.isSafeInteger(scanned) && current !== scanned) {
    delta = num(Math.abs(scanned - current)) + (scanned > current ? " more " : " fewer ") + source;
  }
  const description = detail || delta ? group + "-detail" : null;
  return el("fieldset", {class: "audit-difference", "aria-describedby": description},
    el("legend", {text: label}),
    description ? el("p", {id: description, class: "sub audit-difference-detail"}, detail, detail && delta ? " · " : "", delta) : null,
    el("div", {class: "audit-difference-options"},
      option("current", "Keep current", current), option("scanned", "Accept " + source, scanned, Boolean(disabledReason))),
    disabledReason ? el("p", {id: group + "-reason", class: "sub", text: disabledReason}) : null);
}

function cardAuditLabel(row, mode) {
  if (row.manualLabel) return row.manualLabel;
  if (mode === "deck" || row.manual) return row.canonical_name || row.name;
  return [row.name, colPrinting(row), row.finish === "nonfoil" ? "Non-foil" : ""].filter(Boolean).join(" · ");
}

function cardAuditKey(row, mode) {
  if (row.manual) return JSON.stringify(["manual", row.key || row.name]);
  return mode === "deck" ? row.canonical_name || row.name : colKey(row);
}

/** Equal totals can hide a swap. Compare each physical identity before adding up differences. */
function cardAuditCounts(target, expected, scanned, manualCounts) {
  const { mode } = target;
  const counts = new Map();
  const excludedNames = new Set(target.excludedNames);
  const outside = new Map();
  function entry(row) {
    const key = cardAuditKey(row, mode);
    if (!counts.has(key)) counts.set(key, { row, key, label: cardAuditLabel(row, mode), expected: 0, observed: 0, estimated: false });
    return counts.get(key);
  }
  for (const row of expected) {
    const item = entry(row);
    item.expected += row.quantity;
    if (row.estimated) item.estimated = true;
  }
  for (const row of scanned) {
    const name = row.canonical_name || row.name;
    if (excludedNames.has(name)) outside.set(name, (outside.get(name) || 0) + row.quantity);
    else entry(row).observed += row.quantity;
  }
  for (const [row, observed] of manualCounts) entry(row).observed += observed;

  const result = { expected: 0, observed: 0, missing: [], extra: [], estimated: false, outside };
  for (const item of counts.values()) {
    result.expected += item.expected;
    result.observed += item.observed;
    if (item.estimated) result.estimated = true;
    if (item.expected > item.observed) result.missing.push(item);
    if (item.observed > item.expected) result.extra.push(item);
  }
  return result;
}

function startCardAudit(target) {
  if (!target.current()) return null;
  let expected, fields = [], group;
  function updateFields(rows) {
    expected = rows.map(row => ({ ...row }));
    const manual = expected.filter(row => row.manual);
    if (target.mode === "section") manual.push({ key: "unlisted-tokens", name: "Unlisted token cards", manual: true, quantity: 0 });
    const previous = new Map(fields.map(({ row, input }) => [cardAuditKey(row, target.mode), { row, value: input.value }]));
    const keys = new Set(manual.map(row => cardAuditKey(row, target.mode)));
    for (const [key, { row, value }] of previous) {
      if (!keys.has(key) && Number(value) > 0) manual.push({ ...row, quantity: 0 });
    }
    fields = manual.map(row => makeField(row, previous.get(cardAuditKey(row, target.mode))?.value ??
      (row.quantity === 0 ? "0" : "")));
  }
  function makeField(row, value) {
    const label = cardAuditLabel(row, target.mode);
    const input = el("input", { type: "text", inputmode: "numeric", autocomplete: "off", class: "col-qty-input",
      value, "aria-label": `Counted for ${label}` });
    return { row, input, node: el("label", { class: "field" },
      el("span", { text: label }), el("span", { class: "sub", text: `${num(row.quantity)} expected` }), input) };
  }
  updateFields(target.rows);
  const tips = [...(target.tips || [])];
  if (target.review) tips.push(target.persistence || "Review the count before saving the audit.");
  const ctx = openAuditScan({ ...target, tips, notice: target.review ? null : CARD_AUDIT_TEMPORARY, finish, manualDescription: () =>
    fields.some(({ input, row }) => input.value.trim() !== (row.quantity === 0 ? "0" : ""))
      ? "Closing clears your hand counts." : "" });
  if (ctx) {
    drawFields();
    ctx.refreshAuditTarget = rows => {
      ctx.audit.rows = rows;
      updateFields(rows);
      drawFields();
    };
  }
  return ctx;

  function drawFields() {
    group?.remove();
    if (!fields.length) return;
    const onlyUnlisted = fields.length === 1 && fields[0].row.key === "unlisted-tokens";
    group = el(onlyUnlisted ? "details" : "section", {},
      el(onlyUnlisted ? "summary" : "h3", { text: onlyUnlisted ? "Found a token card?" : "Count by hand" }),
      el("p", { class: "sub", text: target.mode === "section" ? "Check both faces of each printed token. Enter a count for each, including zero."
        : "Set marked placeholders aside. Enter the number you found for each, including zero." }),
      fields.map(field => field.node));
    ctx.countsPanel.append(group);
  }

  function finish(scanned, unresolved, capture) {
    const manualCounts = [];
    for (const { row, input } of fields) {
      const value = input.value.trim();
      if (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value))) {
        colScanSay(capture, "warn", `Enter a whole count for ${cardAuditLabel(row, target.mode)}, including zero.`);
        const group = input.closest("details");
        if (group) group.open = true;
        input.focus();
        return;
      }
      manualCounts.push([row, Number(value)]);
    }
    const result = cardAuditCounts(target, expected, scanned, manualCounts);
    if (!Number.isSafeInteger(result.observed)) {
      colScanSay(capture, "warn", "The total is too large. Check the counts you entered.");
      return;
    }
    const review = target.review?.({ scanned, manualCounts, result, unresolved }, capture);
    showCardAuditResult(capture, result, unresolved, review, edits => {
      for (const { item, count, removals } of edits) {
        if (item.row.manual) {
          fields.find(field => cardAuditKey(field.row, target.mode) === item.key).input.value = String(count);
        } else {
          updateCardAuditObservation(capture, item, count, removals);
        }
      }
      drawScanPending(capture);
      reviewScan(capture);
    });
  }
}

/** A hand recount changes the observation. Only copies actually read retain printing evidence. */
function updateCardAuditObservation(ctx, item, count, removals) {
  const card = ctx.pending.find(row => cardAuditKey(row, ctx.audit.mode) === item.key);
  if (!card) {
    const row = item.row;
    const added = ctx.nameOnly ? { name: row.canonical_name || row.name } :
      { name: row.name, canonical_name: row.canonical_name || row.name, set: row.set,
        collector_number: row.collector_number, finish: row.finish, language: "", condition: "", choices: [] };
    if (!ctx.nameOnly) colScanAddChoices(added, [row]);
    added.quantity = count;
    colScanChangeManual(added, {manual: "typed", printing: ctx.nameOnly ? null : added}, count);
    ctx.pending.push(added);
  } else {
    colScanSetQuantity(card, count, ctx, removals);
    if (count === 0) ctx.pending.splice(ctx.pending.indexOf(card), 1);
  }
  // A correction to the last counted copy invalidates its old one-photo replacement action.
  ctx.last = null;
  clear(ctx.result);
}

function cardAuditDifferences(title, items) {
  if (!items.length) return null;
  const quantity = items.reduce((sum, item) => sum + Math.abs(item.expected - item.observed), 0);
  return el("section", {}, el("h3", { text: `${title} (${num(quantity)})` }),
    el("ul", { class: "col-scan-list" }, items.map(item => el("li", { class: "col-scan-line" },
      el("strong", { class: "col-scan-what", text: item.label }),
      el("span", { text: `${num(item.expected)} expected${item.estimated ? " (estimate)" : ""} · ${num(item.observed)} counted` }),
      el("strong", { text: item.expected > item.observed ? `Short ${num(item.expected - item.observed)}` : `${num(item.observed - item.expected)} extra` })))));
}

function cardAuditReviewChecks(ctx) {
  ctx.seq++; ctx.lookingUpName = false;
  ctx.name.value = "";
  ctx.currentUnsure = ctx.resolving = null;
  clear(ctx.result);
  drawScanUnsure(ctx);
  drawScanFoot(ctx);
  ctx.checks.focus();
  ctx.checks.scrollIntoView({block: "start"});
}

function showCardAuditResult(ctx, result, unresolved, review, apply) {
  const { sheet } = ctx;
  const controls = [...sheet.body.children];
  const beforeDismiss = sheet.beforeDismiss;
  ctx.auditReview = true;
  const heading = el("h3", { text: review ? "Review your count" : "Audit results", tabindex: "-1" });
  const noDiff = !result.missing.length && !result.extra.length;
  const here = event => ctx.auditReview && !ctx.auditLocked && !ctx.busy && colScanHere(ctx) && !sheet.body.hidden &&
    event.currentTarget.isConnected && sheet.dialog.contains(event.currentTarget) &&
    [...document.querySelectorAll("dialog[open]")].at(-1) === sheet.dialog;
  const restoreCapture = () => {
    ctx.auditReview = false;
    ctx.backFromAuditReport = null;
    sheet.beforeDismiss = beforeDismiss;
    sheet.body.replaceChildren(...controls);
    colScanSay(ctx, "", "");
    colScanPhotoDisabled(ctx);
    drawScanFoot(ctx);
  };
  ctx.backFromAuditReport = restoreCapture;
  const content = review?.content ?? [
    el("p", { text: `${num(result.observed)} counted · ${num(result.expected)} expected` }),
    el("p", { class: "sub", text: ctx.audit.persistence || CARD_AUDIT_TEMPORARY }),
    unresolved ? el("p", { class: "box box-warn", text: `Provisional count with ${plural(unresolved, "unresolved photo")}. Only identified cards and hand counts are included.` }) : null,
    result.estimated ? el("p", { class: "sub", text: "Some expected loose counts are estimates because the copies held elsewhere are uncertain." }) : null,
    noDiff ? el("p", { class: unresolved || result.estimated ? "box box-info" : "box box-good",
      text: unresolved || result.estimated ? "The counted quantities match the expected quantities shown." : "All expected cards accounted for. No extras." }) : null,
    cardAuditDifferences("Missing", result.missing), cardAuditDifferences("Extra", result.extra),
    review?.message ? el("p", { class: "box box-warn", text: review.message }) : null];
  clear(sheet.body);
  add(sheet.body, [heading,
    !noDiff ? el("button", { type: "button", class: "btn btn-secondary", text: "Recount differences",
      onclick: event => {
        if (here(event)) editCardAuditDifferences(ctx, [...result.missing, ...result.extra], here,
          edits => { restoreCapture(); apply(edits); }, () => { restoreCapture(); reviewScan(ctx); });
      } }) : null,
    ...content, result.outside.size ? el("section", {}, el("h3", { text: "Outside this audit" }),
      el("p", { class: "sub", text: "Loose quantities are unknown for these basic lands." }),
      el("ul", {}, [...result.outside].map(([name, qty]) => el("li", { text: `${num(qty)} × ${name}` })))) : null]);
  sheet.beforeDismiss = warning => !ctx.busy && beforeDismiss?.(warning) !== false;
  let next;
  if (unresolved) {
    next = { text: "Review unidentified photos",
      value: "checks", kind: "primary", onclick: event => {
        if (!here(event)) return;
        restoreCapture();
        cardAuditReviewChecks(ctx);
      } };
  } else if (review?.save) {
    next = { text: review.label || "Save audit", value: "save-audit", kind: "primary", onclick: event => {
      if (here(event) && !ctx.unsure.length) review.save();
    } };
  } else if (!review) {
    next = { text: "Close report", value: "done", onclick: event => {
      if (here(event)) ctx.cameraSession ? ctx.cameraSession.discardBatch(ctx) : sheet.dismiss();
    } };
  }
  sheetActions(sheet, [
    { text: "Back to scanning", value: "back", kind: next?.kind ? undefined : "primary", onclick: event => {
      if (!here(event)) return;
      restoreCapture();
      if (ctx.pending.length) {
        ctx.counted.focus({preventScroll: true});
        ctx.counted.scrollIntoView({block: "start"});
      } else sheet.foot.querySelector('[data-action="finish"]')?.focus();
    } },
    next,
  ]);
  sheet.body.scrollTop = 0;
  heading.focus();
}

function editCardAuditDifferences(ctx, items, here, apply, cancel) {
  const { sheet } = ctx;
  const entries = items.sort((a, b) => a.label.localeCompare(b.label)).map(item => {
    const input = el("input", { type: "text", inputmode: "numeric", autocomplete: "off", class: "col-qty-input",
      value: String(item.observed), "aria-label": `Recount ${item.label}` });
    const node = el("li", {}, el("label", { class: "col-map-count-row" },
      el("strong", { text: item.label }), el("span", { class: "col-map-expected",
        text: `${num(item.expected)} expected${item.estimated ? " (estimate)" : ""} · ${num(item.observed)} counted` }), input));
    const card = !item.row.manual && ctx.pending.find(row => cardAuditKey(row, ctx.audit.mode) === item.key);
    let picker, requested;
    function removalFields() {
      const count = Number(input.value), required = item.observed - count;
      if (requested === required) return picker;
      requested = required;
      picker?.element.remove();
      picker = null;
      if (card && Number.isSafeInteger(count) && count > 0 && required > 0) {
        const options = colScanReductionOptions(ctx, card);
        if (colScanDistinctCopies(options)) {
          picker = colScanRemovalFields(options, required, item.label);
          node.append(picker.element);
        }
      }
      return picker;
    }
    input.addEventListener("input", removalFields);
    return {item, input, node, removalFields};
  });
  const heading = el("h3", { text: "Recount differences", tabindex: "-1" });
  const problem = el("p", { class: "box box-warn", role: "alert", hidden: true });
  clear(sheet.body).append(heading, el("p", { text: "Count these cards again and enter how many you found. Use 0 for a card you didn’t find." }),
    el("ul", { class: "col-map-counts" }, entries.map(entry => entry.node)), problem);
  sheetActions(sheet, [{ text: "Cancel", value: "cancel-recount", onclick: event => { if (here(event)) cancel(); } },
    { text: "Review corrected counts", value: "review-recount", kind: "primary", onclick: event => {
      if (!here(event)) return;
      problem.hidden = true;
      const edits = [];
      for (const { item, input, removalFields } of entries) {
        const value = input.value.trim(), count = Number(value);
        if (!/^\d+$/.test(value) || !Number.isSafeInteger(count)) {
          problem.hidden = false;
          problem.textContent = `Enter a whole count for ${item.label}, including zero.`;
          input.focus();
          return;
        }
        if (count !== item.observed) {
          const picker = removalFields(), removals = picker?.read();
          if (picker && !removals) return;
          edits.push({item, count, removals});
        }
      }
      apply(edits);
    } }]);
  heading.focus();
}
