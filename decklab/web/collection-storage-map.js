/* The Collection Storage map: expected loose copies, with a separate physical count for each section. */
"use strict";

const COL_STORAGE_MAP_API = "/api/collection/storage-map";
const COL_STORAGE_MAP_DATE = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium", timeStyle: "short" });

function drawCollectionStorageMap(data, space, token, { scanSection, reviewSection } = {}) {
  const requested = reviewSection || scanSection;
  if (requested) history.replaceState(history.state, "", colHash(space, "map"));
  const cv = colView(data, space, token, "map");
  cv.mapProfile = state.profile;
  cv.mapHash = location.hash;
  cv.mapSections = Array.isArray(data.sections) ? [...data.sections] : [];
  cv.mapContent = el("div", { class: "col-map-content" });
  cv.root = el("div", { class: "collection-page col-map-page" }, colHead(cv), cv.mapContent);
  $("#main").append(cv.root);
  if (!cv.unsupported && data.space === space) {
    drawStorageMapContent(cv);
    if (requested && storageMapCanAudit(cv)) {
      const section = cv.mapSections.find(item => item.id === requested && (reviewSection || item.auditable !== false));
      const trigger = [...cv.mapContent.querySelectorAll(".col-map-section")].find(button => button.dataset.section === requested);
      if (section && trigger) openStorageMapSection(cv, section, trigger, { startScan: !reviewSection, auditOpen: Boolean(reviewSection) });
      else cv.message.append(el("p", { class: "box box-warn", text: "That section is no longer available to audit." }));
    } else restoreStorageAuditCorrection(cv);
  }
  colTakeNotice(cv);
  return cv;
}

function storageMapHere(cv) {
  return colActive(cv) && state.profile === cv.mapProfile && location.hash === cv.mapHash;
}

function storageMapCanAudit(cv, data = cv.data) {
  return canAuditCollection(cv.space) && data.space === cv.space && (data.can_audit ?? data.editable) === true;
}

function storageMapCount(quantity) {
  return `${thousands(quantity)} ${quantity === 1 ? "card" : "cards"}`;
}

function storageMapPlace(section) {
  return [section.container, section.place].filter(Boolean).join(" · ");
}

function storageMapGroup(sections) {
  const containers = new Map();
  for (const section of sections) {
    const container = section.container ?? null;
    if (!containers.has(container)) containers.set(container, []);
    containers.get(container).push(section);
  }
  return containers;
}

function storageMapTotal(sections) {
  return sections.reduce((total, section) => total + section.quantity, 0);
}

function drawStorageMapContent(cv) {
  const expanded = {
    rows: new Set([...cv.mapContent.querySelectorAll("details[open][data-map-row]")].map(row => row.dataset.mapRow)),
    empty: new Set([...cv.mapContent.querySelectorAll(".col-map-empty[open]")].flatMap(group =>
      [...group.querySelectorAll("[data-section]")].map(button => button.dataset.section))),
  };
  const content = clear(cv.mapContent);
  const sections = cv.mapSections;
  const groups = storageMapGroup(sections);
  const containers = cv.data.containers ?? [...groups].filter(([name]) => name).map(([name, items]) => ({
    name, sections: [...new Set(items.map(item => item.place).filter(Boolean))],
  }));
  if (!cv.data.ready && !sections.length && !containers.length) {
    content.append(el("p", { class: "box box-info", text: cv.data.message || "The storage map is unavailable." }));
    return;
  }
  const total = storageMapTotal(sections);
  const stale = Boolean(cv.data.inventory_stale);
  const intro = el("section", { class: "panel col-map-overview", "aria-label": "Storage overview" },
    cv.data.message ? el("p", { class: "box box-info", text: cv.data.message }) : null,
    el("div", { class: "col-map-overview-head" },
      el("h2", { text: stale ? "Last recorded loose cards" : "Expected loose cards" }),
      el("strong", { class: "col-map-total", text: storageMapCount(total) })),
    el("p", { class: "sub", text: "Open a section to see its cards." }));
  const unplaced = [];
  for (const { name, sections: places, capacity } of containers) {
    const items = groups.get(name) || [];
    groups.delete(name);
    const rows = places.length ? places : [null];
    intro.append(el("section", { class: "col-map-container" },
      places.length ? el("h3", { text: name }) : null,
      storageMapCapacity(capacity, items, places.length ? null : name, stale), rows.map(place => storageMapRow(cv, name, place,
        items.filter(section => (section.place ?? null) === place), total, expanded))));
    const outside = items.filter(section => !rows.includes(section.place ?? null));
    if (outside.some(section => section.quantity || section.audit)) unplaced.push([`${name} · No section assigned`, outside]);
  }
  if (cv.data.notice) intro.append(el("p", { class: "sub col-map-excluded", text: cv.data.notice }));
  const excluded = cv.data.excluded || [];
  if (excluded.length) intro.append(el("p", { class: "sub col-map-excluded",
    text: "Outside this map · " + excluded.map(item =>
      item.quantity == null ? item.label : `${item.label} (${storageMapCount(item.quantity)})`).join(" · ") }));
  content.append(intro);
  if (!containers.length && !sections.length) {
    content.append(el("p", { class: "box box-info", text: "No storage sections are recorded." }));
  }
  for (const [container, items] of [...unplaced, ...groups]) {
    content.append(el("section", {},
      el("div", { class: "col-map-container-head" }, el("h3", { text: container || "Other locations" }),
        el("span", { class: "sub", text: storageMapCount(storageMapTotal(items)) })), storageMapDividers(cv, items, expanded.empty)));
  }
}

function storageMapCapacity(capacity, sections, label, stale) {
  if (!Number.isSafeInteger(capacity) || capacity < 1) return null;
  const quantity = storageMapTotal(sections);
  const tokens = sections.reduce((sum, section) => sum + (section.token_quantity || 0), 0);
  const incomplete = sections.some(section => section.auditable === false);
  let text = `${incomplete ? "At least" : "About"} ${thousands(quantity)} of ${storageCapacityPlaces(capacity)}`;
  if (tokens) text += `, including ${plural(tokens, "loose token card")}`;
  if (quantity > capacity) text += ` · ${thousands(quantity - capacity)} over capacity`;
  return el("p", { class: quantity > capacity ? "col-map-capacity box box-warn" : "col-map-capacity sub",
    text: [label, stale ? "Last recorded" : null, text].filter(Boolean).join(" · ") });
}

function storageMapRow(cv, container, place, sections, total, expanded) {
  const key = JSON.stringify([container, place]);
  const label = place ?? container;
  const quantity = storageMapTotal(sections);
  const bar = el("span", { class: "col-map-row-bar", "aria-hidden": "true" });
  bar.style.setProperty("--col-map-share", `${total ? quantity / total * 100 : 0}%`);
  const row = { class: "col-map-row", "data-map-row": key };
  if (sections.length === 1 && sections[0].label === label) {
    return el("div", row, storageMapButton(cv, sections[0], bar));
  }
  const title = el("span", { class: "col-map-section-name", text: label });
  const count = el("span", { class: "col-map-section-count", text: storageMapCount(quantity) });
  if (!sections.length) return el("div", row, el("div", { class: "col-map-row-label" }, title, count, bar));
  const pending = sections.filter(section => storageAuditNeedsReview(section.audit)).length;
  return el("details", { ...row, open: expanded.rows.has(key) },
    el("summary", { class: "col-map-row-label" }, title, count,
      pending ? el("span", { class: "col-map-needs-review" }, `Needs review · ${plural(pending, "section")}`) : null,
      bar), storageMapDividers(cv, sections, expanded.empty));
}

function storageMapDividers(cv, sections, openedEmpty) {
  const populated = sections.filter(section => section.quantity > 0 || section.audit);
  const empty = sections.filter(section => section.quantity === 0 && !section.audit);
  const buttons = list => el("ul", { class: "col-map-sections" },
    list.map(section => el("li", {}, storageMapButton(cv, section))));
  if (sections.length === 1) return buttons(sections);
  return [populated.length ? buttons(populated) : null,
    empty.length ? el("details", { class: "col-map-empty", open: empty.some(section => openedEmpty.has(section.id)) },
      el("summary", { text: `Empty sections (${thousands(empty.length)})` }), buttons(empty)) : null];
}

function storageAuditNeedsReview(audit) {
  return Boolean(audit && (audit.needs_review ?? Boolean(audit.mismatch_rows || audit.extra)));
}

function storageMapAuditDiffText(audit) {
  if (!storageAuditNeedsReview(audit)) return "";
  if (audit.current === false) return "Changed since audit";
  const missing = audit.missing || 0, unidentified = audit.unidentified_extra || 0;
  const extra = Math.max(0, (audit.surplus || 0) + (audit.extra || 0) - unidentified);
  return [
    missing ? `${num(missing)} missing` : null,
    extra ? `${num(extra)} extra` : null,
    unidentified ? `${num(unidentified)} unidentified` : null,
  ].filter(Boolean).join(" · ");
}

function storageMapAuditStatus(audit) {
  if (!audit) return ["Never audited"];
  const comparison = audit.current === null ? "Current counts unavailable"
    : audit.current === false ? "Changed since audit" : null;
  if (storageAuditNeedsReview(audit)) {
    const counts = audit.current === false ? null : storageMapAuditDiffText(audit);
    return ["Needs review", counts, comparison].filter(Boolean);
  }
  if (audit.mismatch_rows || audit.extra) return [comparison || "Differences reviewed"];
  return [comparison || (audit.estimated ? "Count matched estimates" : "Count matched")];
}

function storageMapButton(cv, section, bar) {
  const name = el("span", { class: "col-map-section-name", text: section.label });
  const count = el("span", { class: "col-map-section-count", text: storageMapCount(section.quantity) });
  const status = section.audit ? storageMapAuditStatus(section.audit) : [];
  if (section.auditable === false) status.push("Audit unavailable");
  return el("button", { type: "button", class: "col-map-section",
    "data-colour": section.colour, "data-section": section.id,
    "aria-label": [storageMapPlace(section), section.label, count.textContent, ...status].filter(Boolean).join(", "),
    onclick: event => openStorageMapSection(cv, section, event.currentTarget) },
    el("span", { class: "col-map-swatch", "aria-hidden": true }),
    el("span", { class: "col-map-section-text" }, name,
      section.place && section.place !== section.label ? el("span", { class: "sub", text: section.place }) : null),
    el("span", { class: "col-map-section-facts" }, count,
      status.map(text => el("span", { class: text === "Needs review" ? "col-map-needs-review" : "sub", text }))), bar);
}

function storageMapSheetHere(ctx) {
  return storageMapHere(ctx.cv) && !ctx.sheet.closed && ctx.sheet.dialog.getAttribute("open") !== null && ctx.content.isConnected;
}

function openStorageMapSection(cv, section, trigger, { auditOpen = false, startScan = false } = {}) {
  if (!storageMapHere(cv) || cv.busy || cv.mapSheet || !trigger.isConnected ||
      !cv.mapContent.contains(trigger) || !cv.mapSections.includes(section)) return;
  const sheet = colOpenSheet(section.label, { wide: true, onClose: () => {
    cv.mapSheet = null;
    if (!storageMapHere(cv)) return;
    const button = trigger.isConnected ? trigger : [...cv.mapContent.querySelectorAll(".col-map-section")]
      .find(button => button.dataset.section === section.id);
    for (let details = button?.closest("details"); details && cv.mapContent.contains(details);
      details = details.parentNode?.closest("details")) details.setAttribute("open", "");
    button?.focus();
  } });
  cv.mapSheet = sheet;
  const ctx = { cv, sheet, id: section.id, busy: false, auditOpen, startScan,
    status: el("div", { class: "col-sheet-message", "aria-live": "polite" }),
    content: el("div", { class: "col-map-detail" }) };
  sheet.body.append(ctx.status, ctx.content);
  sheet.beforeDismiss = () => !ctx.busy;
  loadStorageMapSection(ctx);
  return ctx;
}

function storageMapSheetActions(ctx, ...items) {
  const flat = items.filter(Boolean);
  const completed = ctx.scannerDetail && ctx.saved && !flat.length;
  const text = !flat.length && storageAuditNeedsReview(ctx.data?.section.audit) ? "Keep for later" : completed ? "Done" : "Close";
  const hasDecline = flat.some(item => item.value === "decline");
  const actions = hasDecline ? flat
    : [{ text, value: "close", onclick: () => completed ? ctx.sheet.close() : ctx.sheet.dismiss(), disabled: ctx.busy }, ...flat];
  sheetActions(ctx.sheet, actions.map(action => ({ ...action, onclick: event => {
    if (storageMapSheetHere(ctx) && !ctx.busy && event.currentTarget.isConnected && ctx.sheet.foot.contains(event.currentTarget)
        && [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog) action.onclick(event.currentTarget);
  } })));
}

function storageMapReport(ctx, message, kind = "warn", reveal = false) {
  clear(ctx.status);
  if (!message) return;
  const box = el("p", { class: `box box-${kind}`, role: "status", text: message });
  ctx.status.append(box);
  if (reveal) box.scrollIntoView?.({ block: "nearest" });
}

function storageMapDetailPath(ctx) {
  return colPath(COL_STORAGE_MAP_API, ctx.cv.space, new URLSearchParams({ section: ctx.id }));
}

async function loadStorageMapSection(ctx, resume = null) {
  clear(ctx.status);
  clear(ctx.content).append(loadingBox("Loading section…", { small: true }));
  storageMapSheetActions(ctx);
  try {
    const data = await api(storageMapDetailPath(ctx));
    if (!storageMapSheetHere(ctx)) return;
    if (data.space !== ctx.cv.space || data.section?.id !== ctx.id) throw new Error("This section is unavailable.");
    ctx.data = data;
    syncStorageMapSection(ctx.cv, data.section);
    if (resume && data.ready && storageMapCanAudit(ctx.cv, data) && data.expect === resume.expect) {
      const { counts, extra, unlisted, audit, counted } = resume.review;
      drawStorageMapCountReview(ctx, { counts, extra, unlisted, audit, counted }, resume.canEdit);
      storageMapReport(ctx, "The section is unchanged. Review your retained count before saving.", "info");
    } else if (resume?.recompare && data.can_reconcile && data.expect) {
      const retained = storageMapRetainedCount(data, resume);
      if (retained) {
        retained.counted = resume.review.counted;
        drawStorageMapCountReview(ctx, retained, false);
        storageMapReport(ctx, "The records changed. Your physical counts are retained. Review the differences and choose again.", "info");
      } else {
        drawStorageMapDetail(ctx);
        storageMapReport(ctx, "The retained total is too large to compare with this section.");
      }
    } else {
      drawStorageMapDetail(ctx);
      if (ctx.startScan) {
        ctx.startScan = false;
        const button = ctx.content.querySelector("[data-section-scan]");
        if (!button) storageMapReport(ctx, data.message || "Scanning is unavailable for this section.");
        else if (storageMapCheckHere(ctx, button) && [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog) {
          scanStorageMapSection(ctx, button);
        }
      } else if (ctx.auditOpen) ctx.content.querySelector(".col-map-history h3, .col-map-contents h3")?.focus();
    }
  } catch (error) {
    if (!storageMapSheetHere(ctx)) return;
    clear(ctx.content);
    storageMapReport(ctx, error.message, "crit", true);
    storageMapSheetActions(ctx, { text: "Try again", value: "retry", onclick: () => loadStorageMapSection(ctx, resume) });
  }
}

function syncStorageMapSection(cv, section) {
  const index = cv.mapSections.findIndex(item => item.id === section.id);
  if (index === -1) return;
  const previous = cv.mapSections[index];
  if (previous.quantity === section.quantity && previous.token_quantity === section.token_quantity &&
      previous.auditable === section.auditable &&
      Boolean(previous.audit) === Boolean(section.audit) &&
      storageMapAuditStatus(previous.audit).join() === storageMapAuditStatus(section.audit).join()) return;
  cv.mapSections[index] = section;
  drawStorageMapContent(cv);
}

function drawStorageMapDetail(ctx) {
  const { section, rows, ready, expect, message } = ctx.data;
  const mayCount = storageMapCanAudit(ctx.cv) && ctx.data.can_audit !== false && section.auditable !== false && Array.isArray(rows);
  const canAudit = mayCount && ready && storageMapCanAudit(ctx.cv, ctx.data) && expect;
  const canScan = mayCount &&
    Array.isArray(ctx.data.excluded_names) && typeof ctx.data.scan?.available === "boolean";
  ctx.sheet.heading.textContent = section.label;
  clear(ctx.content).append(
    el("p", { class: "sub", text: [storageMapPlace(section), `${storageMapCount(section.quantity)} expected`].filter(Boolean).join(" · ") }));
  if (canAudit || canScan || section.audit) {
    const inspection = el("section", { class: "col-map-check" },
      el("h3", { text: "Audit section" }),
      canAudit || canScan ? storageMapCheckOptions(ctx, canAudit, canScan) : null,
      storageMapAuditHistory(ctx, section.audit));
    ctx.content.append(inspection);
  }
  if (Array.isArray(rows)) ctx.content.append(storageMapContents(rows));
  if (message) storageMapReport(ctx, message, "info");
  storageMapSheetActions(ctx);
}

/** The expected locations and loose quantities are useful without starting a count. */
function storageMapContents(rows) {
  const list = el("ul", { class: "col-map-differences" });
  const empty = el("p", { class: "sub", role: "status" });
  const search = rows.length > 1 ? el("input", { type: "search", "aria-label": "Find in this section",
    placeholder: "Card name, printing or location", oninput: event => draw(event.currentTarget.value) }) : null;
  const entries = rows.map(row => ({
    words: tokFold([row.name, storageMapRowPrinting(row), row.location].filter(Boolean).join(" ")),
    labels: [row.name, row.location].filter(Boolean).map(tokFold),
    set: tokFold(row.set),
    numbers: [row.collector_number, row.token?.back_collector_number].filter(Boolean).map(tokFold),
    finish: row.finish,
    line: el("li", {}, storageMapRowIdentity(row), el("span", { class: "sub", text: storageMapExpected(row) })),
  }));
  function draw(query = "") {
    const text = tokFold(query);
    const [, set, hash, number, tail] = /^([a-z0-9]+)(?:\s*(#)\s*|\s+)(\S+)(?:\s+(.+))?$/.exec(text) || [];
    const printing = set && entries.some(entry => entry.set === set &&
      (hash || /^\d/.test(number) || entry.numbers.includes(number)));
    const terms = (printing ? tail || "" : text).split(/\s+/).filter(word => word && word !== "·");
    const matching = entries.filter(entry => {
      if (printing && (entry.set !== set || !entry.numbers.includes(number))) return false;
      // A finish can also be part of a name or location, as in "Etched Champion foil".
      let qualifiers = terms;
      if (!printing && terms.length > 1) {
        if (entry.labels.some(label => label.includes(text))) return true;
        let remaining = ` ${text} `;
        for (const label of entry.labels) remaining = remaining.replace(` ${label} `, " ");
        qualifiers = remaining.trim().split(/\s+/).filter(word => word && word !== "·");
      }
      return qualifiers.every(word => {
        const finish = word.replace("-", "");
        return Object.hasOwn(COL_FINISH_WORDS, finish) ? entry.finish === finish : entry.words.includes(word);
      });
    });
    clear(list).append(...matching.map(entry => entry.line));
    list.hidden = !matching.length;
    empty.textContent = matching.length ? "" : rows.length ? "No cards match that search." : "No cards are expected here.";
  }
  draw();
  return el("section", { class: "col-map-contents" }, el("h3", { text: "Expected cards" }),
    search ? el("label", { class: "field" }, el("span", { text: "Find in this section" }), search) : null,
    list, empty);
}

function storageMapCheckHere(ctx, trigger) {
  return storageMapSheetHere(ctx) && ctx.cv.mapSheet === ctx.sheet && !ctx.busy && !ctx.cv.busy &&
    storageMapCanAudit(ctx.cv) && trigger.isConnected && ctx.content.contains(trigger);
}

function storageMapCheckOptions(ctx, canAudit, canScan) {
  const options = el("div", { class: "col-map-check-options" });
  const addOption = (id, label, description, choose) => {
    const describedBy = `${ctx.sheet.heading.id}-${id}`;
    options.append(el("div", {}, el("button", { type: "button", class: "btn btn-secondary", text: label,
      "data-section-scan": id === "scan" ? "" : null,
      "aria-describedby": describedBy, onclick: event => {
        const trigger = event.currentTarget;
        if (storageMapCheckHere(ctx, trigger) && [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog) {
          ctx.auditOpen = true;
          choose(trigger);
        }
      } }), el("p", { id: describedBy, class: "sub", text: description })));
  };
  if (canAudit) addOption("manual", "Count by hand", "Review your counts and save a dated audit with any differences.",
    () => startStorageMapAudit(ctx));
  if (canScan) addOption("scan", ctx.data.scan.available ? "Scan" : "Look up cards", [
    ctx.data.scan.available ? "Check printings with photos or look them up by name." : "Photo scanning is unavailable. Look up printings by name.",
    canAudit ? "Review and save the count." : "Closing clears this temporary difference report.",
  ].join(" "),
    trigger => scanStorageMapSection(ctx, trigger));
  return options;
}

function scanStorageMapSection(ctx, trigger) {
  const data = ctx.data;
  if (ctx.scannerDetail && ctx.saved) {
    const session = ctx.cameraSession;
    return session.restartSavedAudit(() => openScannerStorageSection(data, session.here));
  }
  const current = () => storageMapCheckHere(ctx, trigger);
  const review = (observations, capture, latest) => {
    ctx.data = latest;
    return reviewStorageMapScan(ctx, latest, observations, capture);
  };
  // Saving redraws the section and retires its scan button. Other batches still
  // belong to this open map sheet and must survive that redraw.
  return startStorageSectionCapture(data, current, review, () => storageMapSheetHere(ctx) && ctx.cv.mapSheet === ctx.sheet);
}

function startStorageSectionCapture(data, current, review, sessionCurrent) {
  const auditRows = source => source.rows.map(row => ({ ...row, manual: row.key.startsWith("token-") }));
  const rows = auditRows(data);
  const instructions = "Check each printing and finish. Set basic lands aside."
    + (rows.some(row => row.manual) ? " Count tokens by hand." : "");
  const tips = ["Deck Lab does not track loose basic land quantities."];
  if (rows.some(row => row.estimated)) tips.push("Some counts are estimates because the printing held elsewhere is uncertain.");
  const title = [...new Set([data.section.container, data.section.place, data.section.label].filter(Boolean))].join(" · ");
  const target = { title, sessionLabel: title, sessionKey: JSON.stringify(["section", data.space, data.section.id]),
    instructions, tips, mode: "section",
    space: data.space, scan: data.scan, excludedNames: data.excluded_names, rows, current, sessionCurrent };
  const reviewCurrent = (observations, capture) => review(observations, capture, data);
  target.review = data.ready && data.expect ? reviewCurrent : null;
  const capture = startCardAudit(target);
  if (capture) capture.refreshStorageTarget = fresh => {
    if (fresh.space !== data.space || fresh.section.id !== data.section.id) return;
    if (fresh.expect === data.expect && fresh.expect) return;
    data = fresh;
    target.review = fresh.ready && fresh.expect ? reviewCurrent : null;
    target.excludedNames = fresh.excluded_names;
    capture.refreshAuditTarget(auditRows(fresh));
  };
  return capture;
}

function storageMapAuditHistory(ctx, audit) {
  if (!audit) return el("p", { text: "This section has never been audited." });
  const needsReview = storageAuditNeedsReview(audit);
  const reconcilable = audit.current === true && ctx.data.can_reconcile && needsReview;
  const canDismiss = needsReview && storageMapCanAudit(ctx.cv, ctx.data) && Boolean(ctx.data.expect);
  const when = new Date(audit.audited_at);
  const date = audit.audited_at && Number.isFinite(when.valueOf())
    ? el("time", { datetime: audit.audited_at, text: COL_STORAGE_MAP_DATE.format(when) }) : "Date unavailable";
  const dismissButton = canDismiss ? el("div", { class: "actions col-map-saved-actions" },
    el("button", { type: "button", class: "btn btn-sm btn-secondary btn-danger", text: "Decline saved audit", onclick: event => {
      const trigger = event.currentTarget, data = ctx.data;
      if (!storageMapCheckHere(ctx, trigger) || [...document.querySelectorAll("dialog[open]")].at(-1) !== ctx.sheet.dialog) return;
      confirmDeclineAudit({
        title: "Decline this saved audit?",
        body: "This removes the saved audit record for this section without changing your collection counts.",
        trigger, here: () => storageMapSheetHere(ctx) && storageMapCanAudit(ctx.cv, ctx.data) && ctx.data === data && !ctx.busy,
        onConfirm: () => dismissSavedStorageAudit(ctx),
      });
    } })) : null;
  return el("section", { class: "col-map-history" },
    el("h3", { tabindex: "-1" }, "Last audited ", date),
    needsReview ? el("p", { class: "col-map-needs-review", text: "Needs review" }) : null,
    audit.current === false ? el("p", { class: "box box-warn", text: "The expected contents have changed since this audit. Count the section again before applying choices." }) : null,
    audit.current === null ? el("p", { class: "box box-info", text: "Current counts are unavailable for comparison." }) : null,
    storageMapAuditSummary(audit),
    storageMapPrintingSwaps(audit.differences),
    reconcilable ? storageMapResolution(ctx, { audit, saved: true }, {}) : storageMapDifferenceGroups(audit.differences, ctx),
    reconcilable ? null : storageMapUnidentified(audit),
    dismissButton,
    !reconcilable && needsReview && ctx.cv.editable ? storageMapFollowUp() : null);
}

async function dismissSavedStorageAudit(ctx) {
  const { cv, id } = ctx, data = ctx.data;
  const here = () => storageMapSheetHere(ctx) && storageMapCanAudit(cv, data) && ctx.data === data && Boolean(data.expect);
  if (!here() || ctx.busy) return;
  ctx.busy = true;
  storageMapReport(ctx, "Declining saved audit…", "info");
  for (const button of ctx.sheet.foot.querySelectorAll("button")) button.disabled = true;
  try {
    const answer = await apiWrite(COL_STORAGE_MAP_API, { space: cv.space, section: id, expect: data.expect, saved: true, dismiss: true });
    if (!here()) return;
    if (answer?.section?.id !== id || answer.section.audit !== null) throw new ApiError(0, "The saved audit could not be declined.");
    ctx.busy = false;
    ctx.data = { ...data, section: answer.section, rows: answer.rows || data.rows, expect: answer.expect ?? null };
    syncStorageMapSection(cv, answer.section);
    drawStorageMapDetail(ctx);
    storageMapReport(ctx, "Saved audit declined and removed.", "good");
  } catch (error) {
    if (!here()) return;
    ctx.busy = false;
    const uncertain = !error.status || error.status >= 500 || (error.status >= 200 && error.status < 300);
    storageMapReport(ctx, error.message, error.status === 409 || uncertain ? "warn" : "crit", true);
    if (error.status === 409 || uncertain) {
      storageMapSheetActions(ctx, { text: "Reload section", value: "reload", kind: "primary", onclick: () => loadStorageMapSection(ctx) });
    } else {
      for (const button of ctx.sheet.foot.querySelectorAll("button")) button.disabled = false;
    }
  }
}

function storageMapAuditSummary(audit, partial = false) {
  const allReviewed = Boolean((audit.mismatch_rows || audit.extra) && !storageAuditNeedsReview(audit));
  let missing = audit.missing || 0;
  const unidentified = audit.unidentified_extra || 0;
  let extra = Math.max(0, (audit.surplus || 0) + (audit.extra || 0) - unidentified);
  if (!allReviewed && !missing && !extra && !unidentified && Array.isArray(audit.differences)) {
    for (const row of audit.differences) {
      if (row.expected > row.observed) missing += row.expected - row.observed;
      else if (row.observed > row.expected) extra += row.observed - row.expected;
    }
  }
  return auditSummaryBanner({
    observed: audit.observed, expected: audit.expected,
    missing: allReviewed ? 0 : missing, extra: allReviewed ? 0 : extra,
    unidentified: allReviewed ? 0 : unidentified,
    estimated: Boolean(audit.estimated), allReviewed, partial,
  });
}

function storageMapRowPrinting(row) {
  if (row.manualLabel) return row.manualLabel;
  if (!row.set) return row.description || colPrinting(row);
  const finish = row.finish === "nonfoil" ? "Non-foil" : null;
  return [colPrinting(row), finish, row.description].filter(Boolean).join(" · ");
}

function storageMapRowIdentity(row) {
  const printing = storageMapRowPrinting(row);
  const detail = [printing && printing !== row.name ? printing : null, row.location].filter(Boolean).join(" · ");
  return el("span", {}, el("strong", { text: row.name }),
    detail ? el("span", { class: "sub", text: detail }) : null);
}

function storageMapPrintingSwaps(rows = []) {
  const byName = new Map();
  for (const row of rows) {
    if (!row.set || row.manualLabel || row.expected === row.observed) continue;
    const entry = byName.get(row.name) || { short: [], extra: [] };
    if (row.expected > row.observed) entry.short.push(row);
    else entry.extra.push(row);
    byName.set(row.name, entry);
  }
  const pairs = [...byName].filter(([, entry]) => entry.short.length && entry.extra.length);
  if (!pairs.length) return null;
  const describe = (list, short) => list.map(row =>
    `${storageMapRowPrinting(row)} (${short ? `short ${num(row.expected - row.observed)}` : `+${num(row.observed - row.expected)} extra`})`).join(", ");
  return el("div", { class: "box box-info" }, el("strong", { text: "Check the printing and finish" }),
    el("p", { text: "These cards show extra copies of one printing or finish and missing copies of another. Compare the set, collector number and foil treatment on the physical cards." }),
    el("ul", {}, pairs.map(([name, { short, extra }]) =>
      el("li", { text: `${name}: ${describe(short, true)} ↔ ${describe(extra, false)}` }))));
}

function storageMapExpected(row) {
  return `${thousands(row.quantity)} expected${row.estimated ? " (estimate)" : ""}`;
}

function storageMapDifferenceGroups(rows, ctx, choose) {
  if (!rows?.length) return null;
  const missing = rows.filter(row => row.key !== "unidentified" && row.expected > row.observed);
  const extra = rows.filter(row => row.key !== "unidentified" && row.observed > row.expected);
  const unidentified = rows.filter(row => row.key === "unidentified");
  const sumDelta = list => list.reduce((sum, row) => sum + Math.abs(row.expected - row.observed), 0);
  return el("div", { class: "audit-diff-groups" },
    missing.length ? auditDifferenceGroup(`Missing (${num(sumDelta(missing))})`, storageMapDifferenceList(missing, ctx, choose)) : null,
    extra.length ? auditDifferenceGroup(`Extra / Unlisted (${num(sumDelta(extra))})`, storageMapDifferenceList(extra, ctx, choose)) : null,
    unidentified.length ? auditDifferenceGroup(`Unidentified copies (${num(sumDelta(unidentified))})`, storageMapDifferenceList(unidentified, ctx, choose)) : null);
}

function storageMapDifferenceList(rows, ctx, choose) {
  if (!rows?.length) return null;
  return el("ul", { class: "col-map-differences" }, rows.map(row => {
    const correction = !row.choice && ctx?.cv.editable && storageAuditCorrectionKind(row);
    const printing = storageMapRowPrinting(row);
    const label = correction === "token" ? "Review token copies" : "Review collection copies";
    const control = !row.choice && choose?.(row);
    const short = row.expected > row.observed;
    const delta = Math.abs(row.expected - row.observed);
    const kind = row.key === "unidentified" ? "unidentified" : short ? "missing" : "extra";
    const chipText = kind === "unidentified" ? `${num(delta)} unidentified` : short ? `Short ${num(delta)}` : `+${num(delta)} extra`;
    return el("li", {},
      control || [el("span", {}, el("strong", { text: row.name }),
        printing && printing !== row.name ? el("span", { class: "sub", text: printing }) : null),
      el("span", { class: "audit-diff-row-counts" },
        auditDiffChip(kind, chipText),
        el("span", { class: "sub audit-diff-compare",
          text: `${num(row.expected)} expected${row.estimated ? " (estimate)" : ""} · ${num(row.observed)} counted` })),
      row.choice ? el("span", { class: "col-map-decision", text: row.choice === "current" ? "Kept current" : "Accepted scanned" }) : null],
      correction ? el("button", { type: "button", class: "btn btn-secondary col-map-correction", text: label,
        "aria-label": `${label}: ${row.name}${printing ? `, ${printing}` : ""}`, onclick: event => {
          if (storageMapCheckHere(ctx, event.currentTarget) && [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog) {
            openStorageAuditCorrection(ctx, row);
          }
        } }) : null);
  }));
}

function storageMapFollowUp() {
  return el("p", { class: "sub",
    text: "If the cards were misplaced, move them back and audit this section again. If the records are wrong, review the copies on the affected row to correct their location or total owned." });
}

function storageMapInput(label) {
  return el("input", { type: "text", inputmode: "numeric", autocomplete: "off", "aria-label": label });
}

function startStorageMapAudit(ctx) {
  const { rows, section } = ctx.data;
  ctx.inputs = rows.map((row, index) => {
    const input = storageMapInput(`Counted for ${row.name}, ${storageMapRowPrinting(row)}`);
    const expected = el("span", { id: `${ctx.sheet.heading.id}-expected-${index}`,
      class: "col-map-expected", text: storageMapExpected(row) });
    input.setAttribute("aria-describedby", expected.id);
    return { row, input, expected };
  });
  ctx.extra = storageMapInput("Unidentified copies");
  ctx.extra.value = "0";
  ctx.unlisted = [];
  ctx.unlistedSummary = el("div", { class: "col-map-unlisted-summary", "aria-live": "polite" });
  const list = el("ul", { class: "col-map-counts" }, ctx.inputs.map(({ row, input, expected }) =>
    el("li", {}, el("label", { class: "col-map-count-row" }, storageMapRowIdentity(row), expected, input))));
  const fill = el("button", { type: "button", class: "btn btn-secondary", text: "Unentered counts match",
    onclick: event => {
      if (!storageMapCheckHere(ctx, event.currentTarget) ||
          [...document.querySelectorAll("dialog[open]")].at(-1) !== ctx.sheet.dialog) return;
      for (const { row, input } of ctx.inputs) if (!input.value.trim()) input.value = String(row.quantity);
      storageMapReport(ctx, "Blank counts filled with the expected quantities. Review your counts before saving.", "info");
    } });
  ctx.form = el("div", { class: "col-map-audit-form" },
    el("p", { class: "col-map-instructions", tabindex: "-1",
      text: `Count the cards in ${section.label} by printing and finish. Enter 0 for missing cards.` }),
    storageMapPlace(section) ? el("p", { class: "sub", text: storageMapPlace(section) }) : null,
    rows.some(row => row.estimated) ? el("p", { class: "sub",
      text: "Some expected counts are estimates because Deck Lab cannot establish exactly which copies are held elsewhere." }) : null,
    rows.length ? [el("div", { class: "actions" }, fill), list] : el("p", { class: "sub", text: "Deck Lab expects this section to be empty." }),
    el("h3", { text: "Unlisted cards" }),
    el("button", { type: "button", class: "btn btn-secondary", text: "Identify unlisted printings",
      onclick: event => identifyStorageMapExtras(ctx, event.currentTarget) }),
    ctx.unlistedSummary,
    el("label", { class: "col-map-count-row col-map-extra" },
      el("span", {}, el("strong", { text: "Unidentified copies" }),
        el("span", { class: "sub", text: "Enter only the unlisted copies you haven’t identified above." })), ctx.extra));
  editStorageMapAudit(ctx);
}

function identifyStorageMapExtras(ctx, trigger) {
  const data = ctx.data, form = ctx.form;
  const current = () => storageMapCheckHere(ctx, trigger) && ctx.data === data && ctx.form === form;
  if (!current() || [...document.querySelectorAll("dialog[open]")].at(-1) !== ctx.sheet.dialog) return;
  openStorageAuditUnlisted({ space: ctx.cv.space, rows: data.rows, excludedNames: data.excluded_names || [],
    initial: ctx.unlisted, current, finish: rows => {
      if (!current()) return;
      ctx.unlisted = rows;
      clear(ctx.unlistedSummary);
      add(ctx.unlistedSummary, [storageMapDifferenceList(rows.map(row =>
        ({ ...row, expected: 0, observed: row.quantity })))]);
      trigger.focus();
    } });
}

function editStorageMapAudit(ctx) {
  storageMapReport(ctx, null);
  clear(ctx.content).append(ctx.form);
  storageMapSheetActions(ctx, { text: "Review count", value: "review", kind: "primary", onclick: () => reviewStorageMapAudit(ctx) });
  ctx.sheet.body.scrollTop = 0;
  ctx.form.querySelector(".col-map-instructions").focus();
}

function storageMapReadCount(input) {
  const value = input.value.trim();
  const quantity = Number(value);
  if (/^\d+$/.test(value) && Number.isSafeInteger(quantity)) return quantity;
  input.focus();
  input.scrollIntoView?.({ block: "nearest" });
  return null;
}

function reviewStorageMapAudit(ctx) {
  const counts = new Map();
  for (const { row, input } of ctx.inputs) {
    const observed = storageMapReadCount(input);
    if (observed === null) return storageMapReport(ctx, "Enter a whole number of zero or more for every printing.");
    counts.set(row.key, observed);
  }
  const extra = storageMapReadCount(ctx.extra);
  if (extra === null) return storageMapReport(ctx, "Enter a whole number of zero or more for unidentified copies.");
  const review = storageMapMakeReview(ctx.data, counts, ctx.unlisted, extra);
  if (!review) return storageMapReport(ctx, "The total is too large. Check the counts you entered.");
  review.counted = true;
  drawStorageMapCountReview(ctx, review);
}

function drawStorageMapCountReview(ctx, review, canEdit = true) {
  storageMapReport(ctx, null);
  const choose = Boolean(ctx.data.can_reconcile && storageAuditNeedsReview(review.audit));
  const heading = el("h3", { text: "Review your count", tabindex: "-1" });
  const parts = storageMapReviewContent(ctx, review, 0, true, { canEdit });
  add(clear(ctx.content), [heading, parts.summary, ...parts.rest]);
  const decline = { text: "Decline audit", value: "decline", kind: "discard", onclick: trigger => {
    confirmDeclineAudit({
      ...auditDeclineOptions(), trigger,
      here: () => storageMapSheetHere(ctx) && !ctx.busy,
      onConfirm: () => { ctx.auditOpen = false; drawStorageMapDetail(ctx); },
    });
  } };
  const saveLater = choose ? { text: "Save for later", value: "save-later",
    onclick: () => saveStorageMapAudit(ctx, review, { canEdit }) } : null;
  const primary = choose
    ? { text: "Preview choices", value: "save", kind: "primary", disabled: true, onclick: () => review.reviewChoices?.() }
    : { text: "Accept & save audit", value: "save", kind: "primary", onclick: () => saveStorageMapAudit(ctx, review, { canEdit }) };
  storageMapSheetActions(ctx, decline,
    canEdit ? { text: "Edit count", value: "edit", onclick: () => editStorageMapAudit(ctx) } : null,
    saveLater, primary);
  heading.focus();
}

function storageMapMakeReview(data, counts, unlisted, extra) {
  const differences = data.rows.flatMap(row => {
    const observed = counts.get(row.key);
    return row.quantity === observed ? [] : [{ ...row, expected: row.quantity, observed }];
  });
  const extraTotal = unlisted.reduce((n, row) => n + row.quantity, extra);
  const observed = [...counts.values()].reduce((n, quantity) => n + quantity, extraTotal);
  if (!Number.isSafeInteger(observed)) return null;
  const audit = { expected: data.section.quantity, observed, mismatch_rows: differences.length,
    extra: extraTotal, unidentified_extra: extra, estimated: data.rows.some(row => row.estimated),
    missing: differences.reduce((n, row) => n + Math.max(0, row.expected - row.observed), 0),
    surplus: differences.reduce((n, row) => n + Math.max(0, row.observed - row.expected), 0),
    differences: [...differences, ...unlisted.map(row => ({ ...row, key: colKey(row), expected: 0, observed: row.quantity }))] };
  return { counts, extra, unlisted, audit };
}

function storageMapReviewContent(ctx, review, unresolved, canSave, controls) {
  const { audit } = review;
  const choose = Boolean(canSave && ctx.data.can_reconcile && storageAuditNeedsReview(audit));
  const summary = unresolved ? auditSummaryBanner({
    observed: audit.observed, expected: audit.expected, missing: audit.missing || 0,
    extra: Math.max(0, (audit.surplus || 0) + (audit.extra || 0) - (audit.unidentified_extra || 0)),
    unidentified: audit.unidentified_extra || 0, unresolved, estimated: Boolean(audit.estimated),
  }) : storageMapAuditSummary(audit, false);
  const rest = [
    storageMapPrintingSwaps(audit.differences),
    choose ? storageMapResolution(ctx, review, controls) : storageMapDifferenceGroups(audit.differences),
    choose ? null : storageMapUnidentified(audit),
    audit.estimated ? el("p", { class: "sub", text: "Some expected counts are estimates. Check which printings are held elsewhere before correcting inventory." }) : null,
    canSave && !choose ? el("p", { class: "sub", text: storageAuditNeedsReview(audit) ?
      "Accept & save audit records what you found. You can then review each difference against your owned copies." :
      "Accept & save audit records this count for the section." }) : null,
  ];
  return { choose, summary, rest };
}

function storageMapUnidentified(audit) {
  if (!audit.unidentified_extra) return null;
  return el("div", { class: "box box-warn" },
    el("strong", { text: plural(audit.unidentified_extra, "unidentified copy", "unidentified copies") }),
    el("p", { class: "sub", text: audit.unidentified_choice === "current" ? "Kept current."
      : "Identify these cards by printing and finish in a count before changing collection totals." }));
}

function reviewStorageMapScan(ctx, data, { scanned, manualCounts, unresolved }, capture) {
  const counts = new Map(data.rows.map(row => [row.key, 0]));
  const excluded = new Set(data.excluded_names);
  const unlisted = new Map();
  let extra = 0;
  for (const row of scanned) {
    if (excluded.has(row.canonical_name || row.name)) continue;
    const key = colKey(row);
    if (counts.has(key)) counts.set(key, counts.get(key) + row.quantity);
    else unlisted.set(key, { ...row, quantity: (unlisted.get(key)?.quantity || 0) + row.quantity });
  }
  for (const [row, observed] of manualCounts) {
    if (counts.has(row.key)) counts.set(row.key, observed);
    else extra += observed;
  }
  const review = storageMapMakeReview(data, counts, [...unlisted.values()], extra);
  const status = el("div", { class: "col-sheet-message", "aria-live": "polite" });
  const canSave = Boolean(review && !unresolved && unlisted.size <= 2000);
  const parts = review ? storageMapReviewContent(ctx, review, unresolved, canSave, { capture, status }) : null;
  const choose = Boolean(parts?.choose);
  return {
    status,
    summary: parts?.summary || null,
    content: [...(parts ? parts.rest : []),
      !review || unlisted.size > 2000 ? el("p", { class: "box box-warn",
        text: "This audit has too many counted copies or unlisted printings. Check your counts." }) : null],
    label: choose ? "Preview choices" : "Accept & save audit",
    saveDisabled: choose,
    saveForLater: canSave && choose ? () => saveStorageMapAudit(ctx, review, { capture, status }) : null,
    save: canSave ? () => (choose ? review.reviewChoices?.() : saveStorageMapAudit(ctx, review, { capture, status })) : null,
  };
}

/** Recompare the same physical observations against a refreshed section. Newly listed
 * identities count as zero unless they were already observed among the extras. */
function storageMapRetainedCount(data, resume) {
  const { review } = resume;
  const observations = new Map();
  resume.rows.forEach(row => observations.set(row.key, { row, quantity: review.counts.get(row.key) }));
  review.unlisted.forEach(row => observations.set(colKey(row), { row, quantity: row.quantity }));
  const counts = new Map();
  data.rows.forEach(row => {
    counts.set(row.key, observations.get(row.key)?.quantity || 0);
    observations.delete(row.key);
  });
  const unlisted = [];
  let extra = review.extra;
  for (const { row, quantity } of observations.values()) {
    if (!quantity) continue;
    if (row.key?.startsWith("token-")) extra += quantity;
    else unlisted.push({ ...row, quantity });
  }
  return storageMapMakeReview(data, counts, unlisted, extra);
}

function reloadStorageMapChoices(ctx, review, { capture, status }) {
  if (capture) return refreshStorageMapScan(ctx, capture, status);
  const resume = review.saved ? null : { expect: ctx.data.expect, review, rows: ctx.data.rows, recompare: true, canEdit: false };
  ctx.auditOpen = true;
  loadStorageMapSection(ctx, resume);
}

/** Keep the same scanner and its observations while fetching a new basis for comparison.
 * A lost acknowledgement gets a read before another save can be offered. */
async function refreshStorageMapScan(ctx, capture, status, attempted = null) {
  const original = ctx.data;
  const here = () => storageMapSheetHere(ctx) && ctx.data === original && !capture.sheet.closed &&
    status.isConnected && capture.sheet.body.contains(status);
  if (!here() || ctx.busy || capture.busy) return;
  capture.auditLocked = true;
  ctx.busy = capture.busy = true;
  try {
    const data = await api(storageMapDetailPath(ctx));
    if (!here()) return;
    if (data.space !== ctx.cv.space || data.section?.id !== ctx.id || !data.ready || !data.expect ||
        !storageMapCanAudit(ctx.cv, data) || !Array.isArray(data.rows) || !Array.isArray(data.excluded_names))
      throw new Error(data.message || "This section is unavailable for comparison.");
    ctx.busy = capture.busy = false;
    const audit = data.section.audit;
    const newer = attempted && audit && (!original.section.audit || audit.revision !== original.section.audit.revision);
    if (newer && storageMapRecordedCount(audit, attempted)) {
      ctx.saved = true;
      capture.saved = true;
      capture.auditReview = false;
      ctx.data = data;
      if (ctx.sheet === capture.sheet) mountScannerStorageDetail(ctx);
      syncStorageMapSection(ctx.cv, data.section);
      drawStorageMapDetail(ctx);
      storageMapReport(ctx, "The recorded audit matches your count and choices.", "good");
      if (ctx.sheet !== capture.sheet) capture.sheet.close();
      return;
    }
    capture.auditLocked = false;
    capture.backFromAuditReport();
    capture.refreshStorageTarget(data);
    reviewScan(capture);
    const message = newer ? `The latest audit recorded ${storageMapCount(audit.observed)} with different counts or choices. Review your retained count before saving.`
      : data.expect === original.expect ? "The section is unchanged. Review your retained count before saving." :
        "The records changed. Your physical counts are retained. Review the differences and choose again.";
    capture.sheet.body.insertBefore(el("p", { class: "box box-info", role: "status", text: message }), capture.sheet.body.firstChild);
  } catch (error) {
    if (!here()) return;
    ctx.busy = capture.busy = false;
    const err = el("p", {class:"box box-warn", role:"status", text:error.message});
    clear(status).append(err);
    err.scrollIntoView?.({ block: "nearest" });
    sheetActions(capture.sheet, [{text:"Reload section", value:"reload", kind:"primary",
      onclick: event => {
        if (event.currentTarget.isConnected && [...document.querySelectorAll("dialog[open]")].at(-1) === capture.sheet.dialog)
          refreshStorageMapScan(ctx, capture, status, attempted);
      }}]);
  }
}

function storageMapRecordedCount(audit, { review, decisions }) {
  const proposed = review.audit;
  if (audit.expected !== proposed.expected || audit.observed !== proposed.observed || audit.extra !== proposed.extra ||
      !Array.isArray(audit.differences) || audit.differences.length !== proposed.differences.length ||
      (audit.unidentified_choice || null) !== (decisions?.unidentified || null)) return false;
  const saved = new Map(audit.differences.map(row => [row.key, row]));
  return proposed.differences.every(row => {
    const recorded = saved.get(row.key);
    return recorded?.expected === row.expected && recorded.observed === row.observed &&
      (recorded.choice || null) === (decisions?.[row.key] || null);
  });
}

function storageMapReviewBody(ctx, review) {
  const body = { space: ctx.cv.space, section: ctx.id, expect: ctx.data.expect };
  if (review.saved) return { ...body, saved: true };
  return { ...body, counts: Object.fromEntries(review.counts), extra: review.extra,
    ...(review.unlisted.length ? { unlisted: review.unlisted.map(row =>
      ({ set: row.set, collector_number: row.collector_number, finish: row.finish, quantity: row.quantity })) } : {}) };
}

/** A receipt covers one explicit choice for each selected difference. A new selection
 * invalidates it, and a reopened audit reads the current section before offering choices. */
function storageMapResolution(ctx, review, controls) {
  const data = ctx.data, sheet = controls.capture?.sheet || ctx.sheet;
  const decisions = review.decisions ||= {};
  const rows = review.audit.differences.map(row =>
    !row.key && row.decision_key ? { ...row, key: row.decision_key } : row);
  if (review.audit.unidentified_extra) rows.push({ key: "unidentified", name: "Unidentified copies",
    expected: 0, observed: review.audit.unidentified_extra, choice: review.audit.unidentified_choice,
    description: "Identify the physical cards by printing and finish in a count to change their owned quantities." });
  const source = storageMapReviewBody(ctx, review);
  const list = el("div");
  const status = el("div", { role: "status", "aria-live": "polite" });
  const selectable = () => options ? rows.filter(row => !row.choice && row.key && Object.hasOwn(options, row.key)) : [];
  const bulk = auditBulkControls({
    acceptLabel: review.counted ? "Accept all counted" : "Accept all scanned",
    disabled: true, canAccept: false, hasChoices: false,
    onAcceptAll: () => {
      if (!actionable() || !options) return;
      for (const row of selectable()) if (!options[row.key].blocked) decisions[row.key] = "scanned";
      changed(); draw();
    },
    onKeepAll: () => {
      if (!actionable() || !options) return;
      for (const row of selectable()) decisions[row.key] = "current";
      changed(); draw();
    },
    onClear: () => {
      if (!actionable()) return;
      for (const key of Object.keys(decisions)) delete decisions[key];
      changed(); draw();
    },
  });
  const next = review.saved ? el("button", { type: "button", class: "btn btn-primary", disabled: true,
    text: "Preview choices", onclick: () => review.reviewChoices() }) : null;
  const panel = el("section", { class: "col-map-resolution" },
    el("h3", { text: "Resolve differences" }),
    el("p", { class: "sub", text: "Choose a quantity for each difference you want to settle. Leave a row unselected to review it later." }),
    bulk.node, list, status, next ? el("div", { class: "actions" }, next) : null);
  let options, receipt, sequence = 0, reading = false;
  const mounted = () => storageMapSheetHere(ctx) && ctx.data === data && !sheet.closed &&
    panel.isConnected && sheet.dialog.contains(panel);
  const actionable = () => mounted() && !ctx.busy && !review.locked && !controls.capture?.auditLocked &&
    storageMapCanAudit(ctx.cv, data) && !controls.capture?.busy &&
    [...document.querySelectorAll("dialog[open]")].at(-1) === sheet.dialog;
  function updateAction() {
    const chosen = Object.keys(decisions).length;
    const button = next || sheet.foot.querySelector('[data-action="save-audit"]') || sheet.foot.querySelector('[data-action="save"]');
    if (button) {
      button.textContent = receipt ? "Accept & apply audit" : "Preview choices";
      button.disabled = Boolean(ctx.busy || reading || !options || !chosen);
    }
    const items = selectable();
    const blockedCount = items.filter(row => Boolean(options[row.key].blocked)).length;
    bulk.update({ hasChoices: chosen > 0, canAccept: items.length > blockedCount, blockedCount, disabled: Boolean(ctx.busy || reading || !options) });
  }
  function changed() {
    sequence++;
    reading = false;
    receipt = null;
    clear(status);
    updateAction();
  }
  function rowImpact(row, option) {
    if (option.blocked || !Number.isSafeInteger(option.owned) || !Number.isSafeInteger(option.next_owned)) return { impact: null, impactTone: "" };
    const base = `Owned total: ${num(option.owned)} → ${num(option.next_owned)}`;
    if (option.next_owned === 0) return { impact: `${base} · Removes ${row.key.startsWith("token-") ? "token" : "printing"} from collection`, impactTone: "warn" };
    if (option.owned === 0) return { impact: `${base} · Adds new holding`, impactTone: "warn" };
    return { impact: base, impactTone: "" };
  }
  function draw() {
    if (!options) { clear(list); updateAction(); return; }
    const groups = storageMapDifferenceGroups(rows, review.saved ? ctx : null, row => {
      if (!row.key || !Object.hasOwn(options, row.key)) return null;
      const option = options[row.key];
      const identity = row.manualLabel || (row.set ? [row.name, storageMapRowPrinting(row)].join(" · ") : row.name);
      const { impact, impactTone } = rowImpact(row, option);
      return auditDifferenceChoice({
        label: identity, detail: row.location || (!row.set && row.description),
        current: row.expected, scanned: row.observed, counted: review.counted,
        kind: row.key === "unidentified" ? "unidentified" : (row.expected > row.observed ? "missing" : "extra"),
        beforeLabel: "Expected", impact, impactTone,
        selected: decisions[row.key], disabledReason: option.blocked,
        onChoose: choice => {
          if (!actionable() || (choice === "scanned" && option.blocked)) return;
          decisions[row.key] = choice;
          changed();
        },
      });
    });
    add(clear(list), [groups]);
    updateAction();
  }
  async function preview(initial) {
    if (!mounted() || reading || (!initial && !actionable())) return;
    const seq = ++sequence;
    const chosen = { ...decisions };
    reading = true;
    clear(status).append(loadingBox(initial ? "Checking which totals can change…" : "Reviewing your choices…", {small: true}));
    updateAction();
    try {
      const answer = await apiWrite(COL_STORAGE_MAP_API, { ...source, preview: true, decisions: initial ? {} : chosen });
      if (!mounted() || seq !== sequence) return;
      if (answer?.section_id !== ctx.id || answer.expect !== source.expect || !answer.options ||
          (!initial && (typeof answer.receipt !== "string" || !answer.receipt))) {
        throw new Error("The section review could not be confirmed.");
      }
      options = answer.options;
      for (const row of rows) {
        if (!row.key || row.choice) continue;
        const option = options[row.key];
        if (!option || (option.blocked != null && typeof option.blocked !== "string") ||
            (!option.blocked && !(Number.isSafeInteger(option.owned) && Number.isSafeInteger(option.next_owned)))) {
          throw new Error("The section review is missing a collection total.");
        }
      }
      clear(status);
      if (initial) {
        reading = false;
        draw();
      } else {
        receipt = answer.receipt;
        const heading = el("h3", { text: "Review your choices", tabindex: "-1" });
        status.append(heading, el("ul", { class: "col-map-choice-preview" }, rows.filter(row => chosen[row.key]).map(row => {
          const option = options[row.key], keep = chosen[row.key] === "current";
          const sourceLabel = review.counted ? "Accept counted " : "Accept scanned ";
          const effect = keep ? "Keep current " + num(row.expected) + " · owned quantity stays the same"
            : sourceLabel + num(row.observed) + " · total owned " + num(option.owned) + " → " + num(option.next_owned);
          const token = row.key.startsWith("token-");
          let holding;
          if (!keep && option.next_owned === 0) holding = token ? "Removes this token row from the collection."
            : "Removes this printing and its recorded storage location from the collection.";
          else if (!keep && option.owned === 0) holding = "Records a new holding in " +
            [...new Set([data.section.container, data.section.place, data.section.label].filter(Boolean))].join(" · ") + ".";
          return el("li", {}, el("strong", { text: row.manualLabel || row.name }),
            row.set && !row.manualLabel ? " · " + storageMapRowPrinting(row) : null,
            el("div", { text: effect }), holding ? el("span", {class: "sub", text: holding}) : null);
        })));
        heading.focus();
      }
    } catch (error) {
      if (!mounted() || seq !== sequence) return;
      receipt = null;
      if (initial) options = null;
      const err = el("div", { class: "box box-warn", role: "alert", tabindex: "-1" },
        el("p", { text: error.message }),
        el("div", { class: "actions" },
          el("button", { type: "button", class: "btn", text: "Retry review", onclick: () => { if (actionable()) preview(initial); } }),
          error.status === 409 ? el("button", { type: "button", class: "btn", text: "Refresh section", onclick: () => {
            if (actionable()) reloadStorageMapChoices(ctx, review, controls);
          } }) : null));
      clear(status).append(err);
      err.scrollIntoView?.({ block: "nearest" });
      if (!initial) err.focus?.({ preventScroll: true });
    } finally {
      if (mounted() && seq === sequence) { reading = false; updateAction(); }
    }
  }
  review.reviewChoices = () => {
    if (!actionable() || reading || !Object.keys(decisions).length) return;
    if (receipt) return saveStorageMapAudit(ctx, review, controls, { decisions: { ...decisions }, receipt });
    return preview(false);
  };
  clear(status).append(loadingBox("Checking which totals can change…", { small: true }));
  Promise.resolve().then(() => preview(true));
  return panel;
}

async function saveStorageMapAudit(ctx, review, { capture, status = ctx.status, canEdit = !capture }, selection = {}) {
  const { cv, id } = ctx, data = ctx.data;
  const controls = capture?.sheet || ctx.sheet;
  const here = () => storageMapSheetHere(ctx) && storageMapCanAudit(cv, data) && ctx.data === data && !controls.closed &&
    controls.dialog.getAttribute("open") !== null && status.isConnected;
  if (!here() || ctx.busy || review.locked || capture?.auditLocked) return;
  const say = (message, kind = "warn", reveal = false) => {
    const box = el("p", { class: `box box-${kind}`, role: "status", text: message });
    clear(status).append(box);
    if (reveal) box.scrollIntoView?.({ block: "nearest" });
  };
  ctx.busy = true;
  if (capture) capture.busy = true;
  say("Saving audit…", "info");
  for (const button of controls.foot.querySelectorAll("button")) button.disabled = true;
  try {
    const answer = await apiWrite(COL_STORAGE_MAP_API, { ...storageMapReviewBody(ctx, review), ...selection });
    if (!here()) return;
    const savedAudit = answer?.section?.audit;
    const decisionsConfirmed = !selection.receipt || (Array.isArray(answer?.rows) && answer.expect &&
      Object.entries(selection.decisions).every(([key, choice]) => key === "unidentified"
        ? savedAudit?.unidentified_choice === choice
        : savedAudit?.differences?.some(row => (row.key || row.decision_key) === key && row.choice === choice)));
    if (answer?.section?.id !== id || !savedAudit || !decisionsConfirmed) {
      throw new ApiError(0, "The audit could not be confirmed.");
    }
    ctx.busy = false;
    if (capture) capture.busy = false;
    ctx.saved = true;
    if (capture) { capture.saved = true; capture.auditReview = false; }
    ctx.data = { ...data, section: answer.section, rows: answer.rows || data.rows, expect: answer.expect || null };
    const cameraSheet = capture && ctx.sheet === capture.sheet;
    if (cameraSheet) mountScannerStorageDetail(ctx);
    syncStorageMapSection(cv, answer.section);
    drawStorageMapDetail(ctx);
    storageMapReport(ctx, selection.receipt ? "Audit choices saved." : storageAuditNeedsReview(answer.section.audit) ?
      "Audit saved. Review the differences below to correct any collection records." : "Audit saved.", "good");
    const focusHistory = () => { if (storageMapSheetHere(ctx)) ctx.content.querySelector(".col-map-history h3")?.focus(); };
    if (capture && !cameraSheet) {
      capture.afterClose = focusHistory;
      controls.close();
    } else focusHistory();
  } catch (error) {
    if (!here()) return;
    ctx.busy = false;
    if (capture) capture.busy = false;
    const uncertain = !error.status || error.status >= 500 || (error.status >= 200 && error.status < 300);
    if (error.status === 409 || uncertain) {
      review.locked = true;
      if (capture) capture.auditLocked = true;
      const canRecompare = error.status === 409 && selection.receipt && !review.saved;
      const resume = canRecompare ? { expect: data.expect, review, rows: data.rows, canEdit: false, recompare: true }
        : uncertain && !review.saved ? { expect: data.expect, review, canEdit } : null;
      say(uncertain ? "The audit save could not be confirmed. Reload this section to check." :
        `${error.message} Reload this section to ${capture || canRecompare ? "review your retained count" : "check the current records"}.`, "warn", true);
      const reload = { text: "Reload section", value: "reload", kind: "primary", onclick: () => {
        if (!here() || ctx.busy || [...document.querySelectorAll("dialog[open]")].at(-1) !== controls.dialog) return;
        ctx.auditOpen = true;
        if (capture) refreshStorageMapScan(ctx, capture, status, uncertain ? { review, decisions: selection.decisions } : null);
        else loadStorageMapSection(ctx, resume);
      } };
      if (capture) sheetActions(controls, [{ text: "Done", value: "done", onclick: () => {
        if (here() && !ctx.busy) controls.close();
      } }, reload]);
      else storageMapSheetActions(ctx, reload);
      if (!document.activeElement?.isConnected || document.activeElement === document.body) {
        controls.foot.querySelector('[data-action="reload"]')?.focus();
      }
    } else {
      say(error.message, "crit", true);
      for (const button of controls.foot.querySelectorAll("button")) button.disabled = false;
    }
  }
}
