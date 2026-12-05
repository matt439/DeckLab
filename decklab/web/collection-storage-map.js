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
    if (requested && cv.editable && canPackCollection(space)) {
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
  return Boolean(audit && (audit.needs_review || audit.mismatch_rows || audit.extra));
}

function storageMapAuditStatus(audit) {
  if (!audit) return ["Never audited"];
  const comparison = audit.current === null ? "Current counts unavailable"
    : audit.current === false ? "Changed since audit" : null;
  if (storageAuditNeedsReview(audit)) return ["Needs review", comparison].filter(Boolean);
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
  const text = !items.length && storageAuditNeedsReview(ctx.data?.section.audit) ? "Keep for later" : "Close";
  const actions = [{ text, value: "close", onclick: () => ctx.sheet.dismiss(), disabled: ctx.busy }, ...items];
  sheetActions(ctx.sheet, actions.filter(Boolean).map(action => ({ ...action, onclick: event => {
    if (storageMapSheetHere(ctx) && !ctx.busy && event.currentTarget.isConnected && ctx.sheet.foot.contains(event.currentTarget)
        && [...document.querySelectorAll("dialog[open]")].at(-1) === ctx.sheet.dialog) action.onclick(event.currentTarget);
  } })));
}

function storageMapReport(ctx, message, kind = "warn") {
  clear(ctx.status);
  if (message) ctx.status.append(el("p", { class: `box box-${kind}`, role: "status", text: message }));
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
    if (resume && data.ready && data.editable && data.expect === resume.expect) {
      drawStorageMapCountReview(ctx, resume.review, resume.canEdit);
      storageMapReport(ctx, "The section is unchanged. Review your retained count before saving.", "info");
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
    storageMapReport(ctx, error.message, "crit");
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
  const { section, rows, ready, editable, expect, message } = ctx.data;
  const canAudit = ready && editable && ctx.cv.editable && section.auditable !== false && expect && Array.isArray(rows);
  const canScan = ctx.cv.editable && section.auditable !== false && Array.isArray(rows) &&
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
    ctx.cv.editable && trigger.isConnected && ctx.content.contains(trigger);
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
  const current = () => storageMapCheckHere(ctx, trigger) && ctx.data === data;
  const rows = data.rows.map(row => ({ ...row, manual: row.key.startsWith("token-") }));
  const instructions = ["Check each loose card's printing and finish against the card in your hand.",
    "Set basic lands aside. Deck Lab does not track how many are loose."];
  if (rows.some(row => row.manual)) instructions.push("Count printed token cards by hand, checking both faces of each physical card.");
  if (rows.some(row => row.estimated)) instructions.push("Some expected counts are estimates because the printing held elsewhere is uncertain.");
  const review = data.ready && data.editable && data.expect
    ? (observations, capture) => reviewStorageMapScan(ctx, data, observations, capture) : null;
  startCardAudit({ title: [data.section.container, data.section.place, data.section.label].filter((part, index, all) =>
    part && all.indexOf(part) === index).join(" · "), instructions: instructions.join(" "), mode: "section",
    space: data.space, scan: data.scan, excludedNames: data.excluded_names, rows, current, review });
}

function storageMapAuditHistory(ctx, audit) {
  if (!audit) return el("p", { text: "This section has never been audited." });
  const when = new Date(audit.audited_at);
  const date = audit.audited_at && Number.isFinite(when.valueOf())
    ? el("time", { datetime: audit.audited_at, text: COL_STORAGE_MAP_DATE.format(when) }) : "Date unavailable";
  return el("section", { class: "col-map-history" },
    el("h3", { tabindex: "-1" }, "Last audited ", date),
    storageAuditNeedsReview(audit) ? el("p", { class: "col-map-needs-review", text: "Needs review" }) : null,
    audit.current === false ? el("p", { class: "box box-warn", text: "The expected contents have changed since this audit." }) : null,
    audit.current === null ? el("p", { class: "box box-info", text: "Current counts are unavailable for comparison." }) : null,
    storageMapAuditSummary(audit),
    storageMapPrintingSwaps(audit.differences),
    storageMapDifferenceList(audit.differences, ctx),
    storageMapUnidentified(audit),
    storageAuditNeedsReview(audit) ? storageMapFollowUp() : null);
}

function storageMapAuditSummary(audit, partial = false) {
  const found = `${storageMapCount(audit.observed)} counted · ${storageMapCount(audit.expected)} expected`;
  if (!storageAuditNeedsReview(audit)) return el("p", { text: partial ? found :
    `${found}. The count matched${audit.estimated ? " the estimates shown" : ""}.` });
  const changes = [
    audit.missing ? `${storageMapCount(audit.missing)} missing` : null,
    audit.surplus ? `${storageMapCount(audit.surplus)} over the listed counts` : null,
    audit.extra ? `${storageMapCount(audit.extra)} unlisted` : null,
  ].filter(Boolean);
  return el("p", { text: `${found}. ${changes.length ? changes.join(" · ") + "." : "Differences found."}` });
}

function storageMapRowPrinting(row) {
  if (row.manualLabel) return row.manualLabel;
  if (!row.set) return row.description || colPrinting(row);
  const finish = row.finish === "nonfoil" ? "Non-foil" : null;
  return [colPrinting(row), finish, row.description].filter(Boolean).join(" · ");
}

function storageMapRowIdentity(row) {
  return el("span", {}, el("strong", { text: row.name }),
    el("span", { class: "sub", text: [storageMapRowPrinting(row), row.location].filter(Boolean).join(" · ") }));
}

function storageMapPrintingSwaps(rows = []) {
  const short = new Set(rows.filter(row => row.set && !row.manualLabel && row.expected > row.observed).map(row => row.name));
  const names = [...new Set(rows.filter(row => row.set && !row.manualLabel && row.observed > row.expected &&
    short.has(row.name)).map(row => row.name))];
  if (!names.length) return null;
  return el("div", { class: "box box-info" }, el("strong", { text: "Check the printing and finish" }),
    el("p", { text: "These cards show extra copies of one printing or finish and missing copies of another. Compare the set, collector number and foil treatment on the physical cards." }),
    el("ul", {}, names.map(name => el("li", { text: name }))));
}

function storageMapExpected(row) {
  return `${thousands(row.quantity)} expected${row.estimated ? " (estimate)" : ""}`;
}

function storageMapDifferenceList(rows, ctx) {
  if (!rows?.length) return null;
  return el("ul", { class: "col-map-differences" }, rows.map(row => {
    const correction = ctx?.cv.editable && storageAuditCorrectionKind(row);
    const printing = storageMapRowPrinting(row);
    const label = correction === "token" ? "Review token copies" : "Review collection copies";
    return el("li", {},
      el("span", {}, el("strong", { text: row.name }),
        printing ? el("span", { class: "sub", text: printing }) : null),
      el("span", {}, el("strong", { text: row.expected > row.observed ? `Short ${num(row.expected - row.observed)}` :
        `${num(row.observed - row.expected)} extra` }),
        el("span", { class: "sub", text: `${row.expected} expected${row.estimated ? " (estimate)" : ""} · ${row.observed} counted` })),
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
  drawStorageMapCountReview(ctx, review);
}

function drawStorageMapCountReview(ctx, review, canEdit = true) {
  storageMapReport(ctx, null);
  const heading = el("h3", { text: "Review your count", tabindex: "-1" });
  add(clear(ctx.content), [heading, ...storageMapReviewContent(review.audit, 0, true)]);
  storageMapSheetActions(ctx, canEdit ? { text: "Edit count", value: "edit", onclick: () => editStorageMapAudit(ctx) } : null,
    { text: "Save audit", value: "save", kind: "primary", onclick: () => saveStorageMapAudit(ctx, review, { canEdit }) });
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
    differences: [...differences, ...unlisted.map(row => ({ ...row, expected: 0, observed: row.quantity }))] };
  return { counts, extra, unlisted, audit };
}

function storageMapReviewContent(audit, skipped, canSave) {
  return [storageMapAuditSummary(audit, Boolean(skipped)), storageMapPrintingSwaps(audit.differences),
    storageMapDifferenceList(audit.differences), storageMapUnidentified(audit),
    audit.estimated ? el("p", { class: "sub", text: "Some expected counts are estimates. Check which printings are held elsewhere before correcting inventory." }) : null,
    skipped ? el("p", { class: "box box-warn", text: `${plural(skipped, "photo")} skipped. Identify the skipped photos to save the audit.` }) : null,
    canSave ? el("p", { class: "sub", text: storageAuditNeedsReview(audit) ?
      "Save audit records what you found. You can then review each difference against your owned copies." :
      "Save audit records this count for the section." }) : null];
}

function storageMapUnidentified(audit) {
  if (!audit.unidentified_extra) return null;
  return el("p", { class: "sub", text: plural(audit.unidentified_extra, "unidentified copy", "unidentified copies") });
}

function reviewStorageMapScan(ctx, data, { scanned, manualCounts, skipped }, capture) {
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
  const canSave = review && !skipped && unlisted.size <= 2000;
  return {
    content: [status, ...(review ? storageMapReviewContent(review.audit, skipped, canSave) : []),
      !review || unlisted.size > 2000 ? el("p", { class: "box box-warn",
        text: "This audit has too many counted copies or unlisted printings. Check your counts." }) : null],
    save: canSave ? () => saveStorageMapAudit(ctx, review, { capture, status }) : null,
  };
}

async function saveStorageMapAudit(ctx, review, { capture, status = ctx.status, canEdit = !capture }) {
  const { cv, id } = ctx, data = ctx.data;
  const controls = capture?.sheet || ctx.sheet;
  const here = () => storageMapSheetHere(ctx) && ctx.data === data && !controls.closed &&
    controls.dialog.getAttribute("open") !== null && status.isConnected;
  if (!here() || ctx.busy) return;
  const say = (message, kind = "warn") => clear(status).append(el("p", { class: `box box-${kind}`, role: "status", text: message }));
  ctx.busy = true;
  if (capture) capture.busy = true;
  say("Saving audit…", "info");
  for (const button of controls.foot.querySelectorAll("button")) button.disabled = true;
  const { counts, extra, unlisted } = review;
  try {
    const answer = await apiWrite(COL_STORAGE_MAP_API, { space: cv.space, section: id, expect: data.expect,
      counts: Object.fromEntries(counts), extra, ...(unlisted.length ? { unlisted: unlisted.map(row =>
        ({ set: row.set, collector_number: row.collector_number, finish: row.finish, quantity: row.quantity })) } : {}) });
    if (!here()) return;
    if (answer?.section?.id !== id || !answer.section.audit) throw new ApiError(0, "The audit could not be confirmed.");
    ctx.busy = false;
    if (capture) capture.busy = false;
    ctx.saved = true;
    ctx.data = { ...data, section: answer.section, expect: answer.expect || null };
    syncStorageMapSection(cv, answer.section);
    drawStorageMapDetail(ctx);
    storageMapReport(ctx, storageAuditNeedsReview(answer.section.audit) ?
      "Audit saved. Review the differences below to correct any collection records." : "Audit saved.", "good");
    const focusHistory = () => { if (storageMapSheetHere(ctx)) ctx.content.querySelector(".col-map-history h3")?.focus(); };
    if (capture) {
      capture.afterClose = focusHistory;
      controls.close();
    } else focusHistory();
  } catch (error) {
    if (!here()) return;
    ctx.busy = false;
    if (capture) capture.busy = false;
    const uncertain = error.status === 0 || error.status >= 500 || (error.status >= 200 && error.status < 300);
    if (error.status === 409 || uncertain) {
      if (capture) capture.auditLocked = true;
      const resume = uncertain ? { expect: data.expect, review, canEdit } : null;
      say(uncertain ? "The audit save could not be confirmed. Reload this section to check." :
        `${error.message} Reload this section to start a new count.`);
      const reload = { text: "Reload section", value: "reload", kind: "primary", onclick: () => {
        if (!here() || ctx.busy || [...document.querySelectorAll("dialog[open]")].at(-1) !== controls.dialog) return;
        ctx.auditOpen = true;
        if (capture) {
          capture.afterClose = () => { if (storageMapSheetHere(ctx)) loadStorageMapSection(ctx, resume); };
          controls.close();
        } else loadStorageMapSection(ctx, resume);
      } };
      if (capture) sheetActions(controls, [{ text: "Done", value: "done", onclick: () => {
        if (here() && !ctx.busy) controls.close();
      } }, reload]);
      else storageMapSheetActions(ctx, reload);
      if (!document.activeElement?.isConnected || document.activeElement === document.body) {
        controls.foot.querySelector('[data-action="reload"]')?.focus();
      }
    } else {
      say(error.message, "crit");
      for (const button of controls.foot.querySelectorAll("button")) button.disabled = false;
    }
  }
}
