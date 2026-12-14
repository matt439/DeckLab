/* A physical count against the deck or storage section as it was when scanning started. */
"use strict";

const CARD_AUDIT_TEMPORARY = "Closing clears the counted cards and this difference report.";
let auditChoiceGroup = 0;

/** Semantic exception chip (icon + text, never colour alone). */
function auditDiffChip(kind, text) {
  if (!text) return null;
  const tone = kind === "missing" ? "chip-crit" : kind === "printing" ? "chip-info" : "chip-warn";
  return el("span", {class: `chip ${tone} audit-diff-chip`, text});
}

/** Shared audit summary banner: distinguishes zero-diff matches from swaps and partial counts. */
function auditSummaryBanner({
  observed, expected, missing = 0, extra = 0, printing = 0, unidentified = 0,
  unresolved = 0, estimated = false, allReviewed = false, expectedLabel = "expected", partial = false,
}) {
  const parts = [
    missing ? `${num(missing)} missing` : null,
    extra ? `${num(extra)} extra` : null,
    printing ? (printing === 1 ? "1 printing differs" : `${num(printing)} printings differ`) : null,
    unidentified ? plural(unidentified, "unidentified copy", "unidentified copies") : null,
  ].filter(Boolean);
  const copyDiffs = missing + extra + unidentified;
  const diffTotal = copyDiffs + printing;
  const counts = `${num(observed)} counted · ${num(expected)} ${expectedLabel}`;
  let boxClass, headline, note = null;
  if (unresolved > 0) {
    boxClass = "box box-warn audit-summary";
    headline = ["Provisional count", plural(unresolved, "unresolved photo"), ...parts].join(" · ");
    note = "Identify or discard unresolved photos before accepting this audit.";
  } else if (allReviewed) {
    boxClass = "box box-good audit-summary";
    headline = "All differences reviewed.";
  } else if (!diffTotal) {
    boxClass = partial || estimated ? "box box-info audit-summary" : "box box-good audit-summary";
    headline = partial ? "Count matches so far."
      : expected === 0 ? "Section is empty as expected. No differences."
      : estimated ? `All ${num(expected)} expected cards match the estimates shown. No differences.`
      : `All ${num(expected)} expected cards accounted for. No differences.`;
  } else {
    boxClass = "box box-warn audit-summary";
    const lead = copyDiffs > 0 ? plural(copyDiffs, "card copy differs", "card copies differ") : null;
    headline = [lead, ...parts].filter(Boolean).join(" · ");
  }
  return el("div", {class: boxClass, role: "status"},
    el("p", {class: "audit-summary-head", text: headline}),
    el("p", {class: "audit-summary-counts", text: counts}),
    note ? el("p", {class: "audit-summary-note", text: note}) : null);
}

function auditDifferenceGroup(title, items) {
  if (!items || (Array.isArray(items) && !items.length)) return null;
  return el("section", {class: "audit-diff-group"}, el("h4", {text: title}), items);
}

/** Explicit bulk choice buttons (Accept all / Keep all / Clear) with blocked-item notice. */
function auditBulkControls({
  onAcceptAll, onKeepAll, onClear, blockedCount = 0,
  acceptLabel = "Accept all scanned", canAccept = true, hasChoices = false, disabled = false,
}) {
  const acceptBtn = el("button", {type: "button", class: "btn btn-sm", text: acceptLabel,
    disabled: disabled || !canAccept, onclick: event => onAcceptAll?.(event)});
  const keepBtn = el("button", {type: "button", class: "btn btn-sm", text: "Keep all current",
    disabled, onclick: event => onKeepAll?.(event)});
  const clearBtn = el("button", {type: "button", class: "btn btn-sm", text: "Clear choices",
    disabled: disabled || !hasChoices, hidden: !hasChoices, onclick: event => onClear?.(event)});
  const note = el("p", {class: "sub audit-bulk-note", role: "status"});
  const setNote = blocked => {
    note.textContent = blocked > 0
      ? `${plural(blocked, "blocked difference")} cannot be accepted automatically and will stay unchanged.` : "";
  };
  setNote(blockedCount);
  const node = el("div", {class: "audit-bulk-controls"},
    el("div", {class: "actions"}, acceptBtn, keepBtn, clearBtn), note);
  return {
    node, acceptBtn, keepBtn, clearBtn, note,
    update({hasChoices: chosen = hasChoices, canAccept: accept = canAccept, blockedCount: blocked = blockedCount, disabled: off = disabled} = {}) {
      hasChoices = chosen; canAccept = accept; blockedCount = blocked; disabled = off;
      acceptBtn.disabled = disabled || !canAccept;
      keepBtn.disabled = disabled;
      clearBtn.hidden = !hasChoices;
      clearBtn.disabled = disabled || !hasChoices;
      setNote(blockedCount);
    },
  };
}

function auditDeclineOptions(overrides = {}) {
  const body = overrides.body || "No counts or changes will be saved.";
  const discardLabel = overrides.discardLabel || "Decline and discard";
  return {
    title: overrides.title || "Decline this audit?",
    body, notice: body,
    retainLabel: overrides.retainLabel || "Return to review",
    discardLabel, label: discardLabel,
  };
}

/** Compact confirmation modal for declining/discarding an audit without saving. */
function confirmDeclineAudit({
  title = "Decline this audit?", body = "No counts or changes will be saved.",
  retainLabel = "Return to review", discardLabel = "Decline and discard",
  onConfirm, here, trigger,
}) {
  const hash = location.hash, profile = state.profile;
  const focusBack = trigger || document.activeElement;
  const stillHere = () => location.hash === hash && state.profile === profile && (!here || here());
  let confirmed = false;
  const sheet = openSheet(title, {history: false, onClose: () => {
    if (!confirmed && focusBack?.isConnected) focusBack.focus();
  }});
  sheet.dialog.classList.add("sheet-confirm");
  const paragraphs = Array.isArray(body) ? body : [body];
  add(sheet.body, paragraphs.filter(Boolean).map(text => el("p", {text})));
  sheetActions(sheet, [
    {text: retainLabel, value: "return", kind: "primary", onclick: () => sheet.close(false)},
    {text: discardLabel, value: "decline", kind: "danger", onclick: () => {
      if (!stillHere()) { sheet.close(false); return; }
      confirmed = true;
      sheet.close(true);
      onConfirm?.();
    }},
  ]);
  sheet.foot.querySelector(".btn-primary")?.focus();
  return sheet;
}

/** One physical difference, with an independent, keyboard-operable choice for its saved value. */
function auditDifferenceChoice({
  label, detail, current, scanned, selected, onChoose, disabledReason,
  counted = false, kind, beforeLabel = "Expected", impact, impactTone,
}) {
  const group = "audit-difference-" + ++auditChoiceGroup;
  const source = counted ? "counted" : "scanned";
  const sourceWord = counted ? "Counted" : "Scanned";
  const numeric = Number.isSafeInteger(current) && Number.isSafeInteger(scanned);
  const resolvedKind = kind || (numeric ? (current > scanned ? "missing" : "extra") : "printing");
  const chipText = resolvedKind === "unidentified" ? `${num(scanned)} unidentified`
    : resolvedKind === "printing" ? "Printing differs"
    : numeric && current > scanned ? `Short ${num(current - scanned)}`
    : numeric && scanned > current ? `+${num(scanned - current)} extra` : "";
  const comparison = numeric ? `${beforeLabel} ${num(current)} → ${sourceWord} ${num(scanned)}` : null;
  function option(key, action, value, disabled = false) {
    const input = el("input", {type: "radio", name: group, value: key, checked: selected === key, disabled,
      "aria-describedby": disabled ? group + "-reason" : null,
      onchange: () => { if (input.checked && !input.disabled) onChoose(key); }});
    input.checked = selected === key;
    return el("label", {class: "audit-difference-option"}, input,
      el("span", {}, action, " ", el("strong", {text: typeof value === "number" ? num(value) : value})));
  }
  const metaId = detail || comparison || chipText ? group + "-detail" : null;
  const impactId = impact ? group + "-impact" : null;
  const describedBy = [metaId, impactId].filter(Boolean).join(" ") || null;
  return el("fieldset", {class: "audit-difference", "aria-describedby": describedBy},
    el("legend", {text: label}),
    metaId ? el("div", {id: metaId, class: "audit-difference-meta"},
      auditDiffChip(resolvedKind, chipText),
      detail ? el("span", {class: "sub audit-difference-detail", text: detail}) : null,
      comparison ? el("span", {class: "audit-difference-compare", text: comparison}) : null) : null,
    el("div", {class: "audit-difference-options" + (numeric ? "" : " audit-difference-options-stack")},
      option("current", "Keep current", current), option("scanned", "Accept " + source, scanned, Boolean(disabledReason))),
    impact ? el("p", {id: impactId, class: "audit-difference-impact" + (impactTone === "warn" ? " is-warn" : ""), text: impact}) : null,
    disabledReason ? el("p", {id: group + "-reason", class: "sub audit-difference-reason", text: disabledReason}) : null);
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
    if (!fields.length) { ctx.manualCountsGroup = null; return; }
    const onlyUnlisted = fields.length === 1 && fields[0].row.key === "unlisted-tokens";
    group = el(onlyUnlisted ? "details" : "section", {},
      el(onlyUnlisted ? "summary" : "h3", { text: onlyUnlisted ? "Found a token card?" : "Count by hand" }),
      el("p", { class: "sub", text: target.mode === "section" ? "Check both faces of each printed token. Enter a count for each, including zero."
        : "Set marked placeholders aside. Enter the number you found for each, including zero." }),
      fields.map(field => field.node));
    ctx.manualCountsGroup = group;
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

function cardAuditDifferences(title, items, kind) {
  if (!items.length) return null;
  const quantity = items.reduce((sum, item) => sum + Math.abs(item.expected - item.observed), 0);
  const resolvedKind = kind || (items[0].expected > items[0].observed ? "missing" : "extra");
  return el("section", { class: "audit-diff-group" },
    el("h4", { text: `${title} (${num(quantity)})` }),
    el("ul", { class: "audit-diff-list" }, items.map(item => {
      const short = item.expected > item.observed;
      const delta = Math.abs(item.expected - item.observed);
      return el("li", { class: "audit-diff-row" },
        el("div", { class: "audit-diff-row-main" },
          el("strong", { text: item.label }),
          el("span", { class: "audit-diff-compare",
            text: `${num(item.expected)} expected${item.estimated ? " (estimate)" : ""} · ${num(item.observed)} counted` })),
        el("div", { class: "audit-diff-row-counts" },
          auditDiffChip(resolvedKind, short ? `Short ${num(delta)}` : `+${num(delta)} extra`)));
    })));
}

function cardAuditPrintingDifferences(diffs) {
  if (!diffs?.length) return null;
  return el("section", { class: "audit-diff-group" },
    el("h4", { text: `Printing & finish differences (${num(diffs.length)})` }),
    el("ul", { class: "audit-diff-list" }, diffs.map(diff => el("li", { class: "audit-diff-row" },
      el("div", { class: "audit-diff-row-main" },
        el("strong", { text: diff.name }),
        el("span", { class: "audit-diff-compare", text: `Recorded: ${diff.current} → Scanned: ${diff.scanned}` }),
        diff.disabledReason ? el("span", { class: "sub audit-difference-reason", text: diff.disabledReason }) : null),
      el("div", { class: "audit-diff-row-counts" }, auditDiffChip("printing", "Printing differs"))))));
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
  const missingCount = result.missing.reduce((sum, item) => sum + (item.expected - item.observed), 0);
  const extraCount = result.extra.reduce((sum, item) => sum + (item.observed - item.expected), 0);
  const printingDiffs = review?.printingDiffs || [];
  const noCountDiff = !result.missing.length && !result.extra.length;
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
  sheet.dialog.addEventListener("close", () => { ctx.auditReview = false; }, { once: true });
  const recountBar = !noCountDiff ? el("div", { class: "actions audit-recount-bar" },
    el("button", { type: "button", class: "btn btn-secondary", text: "Recount differences",
      onclick: event => {
        if (here(event)) editCardAuditDifferences(ctx, [...result.missing, ...result.extra], here,
          edits => { restoreCapture(); apply(edits); }, () => { restoreCapture(); reviewScan(ctx); });
      } })) : null;
  const outsideSection = result.outside.size ? el("section", { class: "audit-diff-group" },
    el("h4", { text: "Outside this audit" }),
    el("p", { class: "sub", text: "Loose quantities are unknown for these basic lands." }),
    el("ul", {}, [...result.outside].map(([name, qty]) => el("li", { text: `${num(qty)} × ${name}` })))) : null;
  const bodyParts = review?.content
    ? (review.summary ? [heading, review.status, review.summary, recountBar, ...review.content, outsideSection]
      : [heading, ...review.content, recountBar, outsideSection])
    : [
      heading,
      auditSummaryBanner({ observed: result.observed, expected: result.expected, missing: missingCount,
        extra: extraCount, printing: printingDiffs.length, unresolved, estimated: result.estimated }),
      recountBar,
      el("p", { class: "sub", text: ctx.audit.persistence || CARD_AUDIT_TEMPORARY }),
      result.estimated ? el("p", { class: "sub", text: "Some expected loose counts are estimates because the copies held elsewhere are uncertain." }) : null,
      cardAuditDifferences("Missing", result.missing, "missing"),
      cardAuditDifferences("Extra", result.extra, "extra"),
      cardAuditPrintingDifferences(printingDiffs),
      review?.message ? el("p", { class: "box box-warn", text: review.message }) : null,
      outsideSection,
    ];
  clear(sheet.body);
  add(sheet.body, bodyParts);
  sheet.beforeDismiss = warning => !ctx.busy && beforeDismiss?.(warning) !== false;
  const declineAction = { text: "Decline audit", value: "decline", kind: "discard", onclick: event => {
    if (!here(event)) return;
    const opts = auditDeclineOptions();
    if (ctx.cameraSession) ctx.cameraSession.discardBatch(ctx, opts);
    else confirmDeclineAudit({ ...opts, trigger: event.currentTarget, here: () => ctx.auditReview && !ctx.busy && !sheet.closed,
      onConfirm: () => {
        ctx.auditReview = false;
        ctx.backFromAuditReport = null;
        sheet.beforeDismiss = beforeDismiss;
        sheet.close();
      } });
  } };
  const backAction = { text: "Back to scanning", value: "back", onclick: event => {
    if (!here(event)) return;
    restoreCapture();
    if (ctx.pending.length) {
      ctx.counted.focus({preventScroll: true});
      ctx.counted.scrollIntoView({block: "start"});
    } else sheet.foot.querySelector('[data-action="finish"]')?.focus();
  } };
  let actionsList;
  if (unresolved) {
    actionsList = [declineAction, backAction, { text: "Review unidentified photos",
      value: "checks", kind: "primary", onclick: event => {
        if (!here(event)) return;
        restoreCapture();
        cardAuditReviewChecks(ctx);
      } }];
  } else if (review?.save) {
    actionsList = [
      declineAction,
      backAction,
      review.saveForLater ? { text: "Save for later", value: "save-later", onclick: event => {
        if (here(event) && !ctx.unsure.length) review.saveForLater();
      } } : null,
      { text: review.label || "Accept & save audit", value: "save-audit", kind: "primary",
        disabled: Boolean(review.saveDisabled), onclick: event => {
          if (here(event) && !ctx.unsure.length) review.save();
        } },
    ];
  } else if (!review) {
    actionsList = [
      backAction,
      { text: "Close report", value: "done", kind: "primary", onclick: event => {
        if (!here(event)) return;
        ctx.auditReview = false;
        ctx.backFromAuditReport = null;
        sheet.beforeDismiss = beforeDismiss;
        sheet.close();
      } },
    ];
  } else {
    actionsList = [declineAction, backAction];
  }
  sheetActions(sheet, actionsList);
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
