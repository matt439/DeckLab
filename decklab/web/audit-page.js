/* The Scan tab opens the camera. Closing it exposes checks, saved differences and scan activity. */
"use strict";

function showCardAudits(token, params = parseHash().params) {
  const root = el("div", { class: "audit-page" });
  clear($("#main")).append(root);
  const space = ownSpace(), profile = state.profile, hash = location.hash;
  const audit = canAuditCollection(space), intake = canScanNewCopies(space);
  if (!audit && !intake) {
    add(root, pageHead({ title: routeH1("audit") }));
    root.append(el("p", { class: "empty", text: "Choose a profile with scanning access to this collection." }));
    return afterRender();
  }
  const here = () => root.isConnected && profile === state.profile && space === ownSpace() && hash === location.hash && token === routeToken;
  const start = () => {
    if (!here() || document.querySelector("dialog[open]")) return;
    const mayAdd = canScanNewCopies(space), mayAudit = canAuditCollection(space);
    if (!mayAdd && !mayAudit) return;
    const initialMode = mayAudit && (!mayAdd || params.get("mode") === "audit") ? "audit" : "add";
    return openScanCamera({ space, current: here, initialMode, onClosed: () => { if (here()) refresh(); } });
  };
  const reopen = el("button", {type: "button", class: "btn btn-primary", "data-open-scanner": "", text: "Open camera", onclick: start});
  const targets = el("div", { class: "audit-targets" }), savedDifferences = el("div");
  add(root, pageHead({ title: routeH1("audit"), primary: reopen }));
  root.append(targets, savedDifferences);
  if (intake) root.append(el("div", { class: "audit-secondary" },
    el("a", { class: "scan-task scan-task-link scan-activity", href: "#/activity?kind=scans" },
      shellIcon("activity"), el("strong", { text: "Review or undo a scan-to-add batch" }))));
  afterRender();
  let generation = 0;
  function refresh() {
    const seq = ++generation;
    clear(targets); clear(savedDifferences);
    return drawAuditTargets(targets, savedDifferences, space, () => here() && seq === generation && canAuditCollection(space));
  }
  // Fine-pointer desktop PCs open cleanly on Scan tools (Open camera stays one click away)
  // rather than auto-launching a webcam modal; phones and tablets still open straight into the camera.
  const fineDesktop = typeof window.matchMedia === "function"
    && window.matchMedia("(hover: hover) and (pointer: fine)").matches
    && !window.matchMedia("(any-pointer: coarse)").matches;
  if (fineDesktop || !start()) return refresh();
}

function drawAuditTargets(targets, savedDifferences, space, current) {
  const audit = canAuditCollection(space);
  const decks = audit && auditTargetPicker(targets, {
    task: "Check a deck box", icon: "decks", loading: "deck box choices",
    count: n => plural(n, "deck box", "deck boxes"),
    empty: "No built deck boxes are available to audit.", path: "/api/decks",
    choices: data => (data.decks || []).filter(libBoxDeckScope).sort((a, b) => a.title.localeCompare(b.title))
      .map(deck => el("a", { class: "audit-target-link", href: boxCheckAddress(deck.id, true, true) },
        el("span", { class: "audit-target-name", text: deck.title }), libColours(deck)?.pips(20))),
  }, current);
  const storage = audit && auditTargetPicker(targets, {
    task: "Check a storage section", icon: "collection", loading: "storage sections and saved differences",
    count: n => plural(n, "storage section"),
    empty: "No storage sections are available to audit.", path: colPath(COL_STORAGE_MAP_API, space),
    statusHost: savedDifferences,
    choices: data => auditStorageChoices(auditStorageSections(data, space), space),
    followUp: data => {
      const saved = auditStorageSections(data, space).filter(row => storageAuditNeedsReview(row.audit));
      if (saved.length) savedDifferences.append(el("section", { class: "audit-saved" }, el("h2", { text: "Saved differences" }),
        el("ul", {}, saved.map(row => {
          const summary = storageMapAuditDiffText(row.audit);
          return el("li", {}, el("a", {
            href: colHash(space, "map") + "&" + new URLSearchParams({ "review-section": row.id }),
          }, el("span", { text: `Review ${auditSectionName(row)}` }),
            summary ? el("span", { class: "audit-saved-summary", text: summary }) : null));
        }))));
    },
  }, current);
  if (canScanNewCopies(space)) {
    targets.append(el("a", { class: "scan-task scan-task-link scan-intake", href: colHash(space, "find", { open: "scan" }) },
      shellIcon("scan"), el("strong", { text: "Add new copies" })));
  }
  return Promise.all([storage, decks]);
}

/** Acquire the collector's real scan capabilities before offering intake or its import preview. */
async function loadScannerAddView(space, current) {
  const profile = state.profile, token = routeToken, hash = location.hash;
  const owner = () => state.profile === profile && routeToken === token && location.hash === hash && canScanNewCopies(space);
  const requested = () => owner() && current();
  if (!requested()) return null;
  let data;
  try {
    data = await api(colPath("/api/collection", space, {limit: "1"}), {wakeHop: requested});
  } catch (error) {
    if (!requested()) return null;
    throw error;
  }
  if (!requested()) return null;
  if (data?.space !== space || data.editable !== true) {
    throw new Error("Adding new copies requires editing access to your own collection.");
  }
  const cv = colView(data, space, token, "scan");
  cv.root = $("#main");
  cv.scannerCurrent = owner; // The import preview outlives the camera sheet that supplied its rows.
  return cv;
}

function auditStorageSections(data, space) {
  return data.space === space && (data.can_audit ?? data.editable) === true ? data.sections || [] : [];
}

function auditSectionName(row) {
  return [...new Set([row.container, row.place, row.label].filter(Boolean))].join(" · ");
}

function auditStorageChoiceGroups(sections, space) {
  const groups = [];
  for (const [container, rows] of storageMapGroup(sections)) {
    // Undivided rows are the choices themselves and can share one box heading.
    const divided = rows.some(row => row.colour || row.label !== (row.place || container));
    const places = new Map();
    for (const row of rows) {
      const place = divided ? row.place : null;
      if (!places.has(place)) {
        const heading = divided || row.place || rows.length > 1 ? auditSectionName({ container, place }) : "";
        const group = el("div", { class: "audit-target-group" }, heading ? el("h2", { text: heading }) : null);
        places.set(place, group);
        groups.push(group);
      }
      const count = storageMapCount(row.quantity);
      const diffText = storageMapAuditDiffText(row.audit);
      const review = storageAuditNeedsReview(row.audit)
        ? ["Saved differences", diffText].filter(Boolean).join(" · ") : null;
      places.get(place).append(el("a", { class: "audit-target-link", "data-colour": row.colour,
        href: colHash(space, "map") + "&" + new URLSearchParams({ "scan-section": row.id }),
        "aria-label": [auditSectionName(row), count, review].filter(Boolean).join(", ") },
        el("span", { class: "col-map-swatch", "aria-hidden": true }),
        el("span", { class: "audit-target-name" }, row.label,
          review ? el("small", { class: "col-map-needs-review", text: review }) : null),
        el("span", { class: "col-map-section-count", text: count })));
    }
  }
  return groups;
}

function auditStorageChoices(sections, space) {
  const auditable = sections.filter(row => row.auditable !== false);
  const populated = auditable.filter(row => row.quantity > 0 || storageAuditNeedsReview(row.audit));
  const empty = auditable.filter(row => row.quantity === 0 && !storageAuditNeedsReview(row.audit));
  const groups = auditStorageChoiceGroups(populated, space);
  if (empty.length) {
    groups.push(el("details", { class: "audit-empty-sections" },
      el("summary", { text: `Empty sections (${thousands(empty.length)})` }),
      ...auditStorageChoiceGroups(empty, space)));
  }
  return groups;
}

async function auditTargetPicker(parent, spec, current) {
  const content = el("div", { class: "audit-choices", onclick: event => {
    if (!current()) event.preventDefault();
  } });
  const status = el("div");
  const completion = el("p", { class: "sr-only", role: "status" });
  (spec.statusHost || content).append(status);
  content.append(completion);
  const section = el("details", { class: "scan-task" },
    el("summary", {}, shellIcon(spec.icon), el("strong", { text: spec.task })), content);
  parent.append(section);
  async function refresh(retry = false) {
    if (!current()) return;
    const loading = loadingBox(`Loading ${spec.loading}…`, { small: true });
    clear(status).append(loading);
    let data;
    try {
      data = await api(spec.path);
    } catch (error) {
      if (current()) clear(status).append(errorBox(`Couldn't load ${spec.loading}`, error, () => refresh(true), null));
      return;
    }
    if (!current()) return;
    const choices = spec.choices(data);
    spec.followUp?.(data);
    if (data.message) content.append(el("p", { class: "box box-info", text: data.message }));
    content.append(...choices);
    completion.classList.toggle("sr-only", Boolean(choices.length));
    completion.textContent = choices.length
      ? `${spec.count(content.querySelectorAll(".audit-target-link").length)} available to audit.` : spec.empty;
    if (retry && spec.statusHost && !section.open) {
      loading.setAttribute("class", "sr-only");
      loading.textContent = completion.textContent;
      section.addEventListener("toggle", () => { if (section.open) loading.remove(); });
    } else clear(status);
  }
  return refresh();
}
