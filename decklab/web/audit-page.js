/* The Scan tab. Physical checks and new acquisitions lead to their own review flows. */
"use strict";

function showCardAudits(token) {
  const root = el("div", { class: "audit-page" });
  clear($("#main")).append(root);
  add(root, pageHead({ title: routeH1("audit") }));
  const space = ownSpace(), profile = state.profile, hash = location.hash;
  const audit = canAuditCollection(space), intake = canScanNewCopies(space);
  if (!audit && !intake) {
    root.append(el("p", { class: "empty", text: "Choose a profile with scanning access to this collection." }));
    return afterRender();
  }
  const current = () => root.isConnected && profile === state.profile && space === ownSpace() && hash === location.hash &&
    token === routeToken && canAuditCollection(space);
  const targets = el("div", { class: "audit-targets" });
  const savedDifferences = el("div", {});
  root.append(targets);
  const decks = audit && auditTargetPicker(targets, {
    task: "Check a deck box", icon: "decks", loading: "deck box choices",
    empty: "No built deck boxes are available to audit.", path: "/api/decks",
    choices: data => (data.decks || []).filter(libBoxDeckScope).sort((a, b) => a.title.localeCompare(b.title))
      .map(deck => el("a", { class: "audit-target-link", href: boxCheckAddress(deck.id, true, true) },
        el("span", { class: "audit-target-name", text: deck.title }), libColours(deck)?.pips(20))),
  }, current);
  const storage = audit && auditTargetPicker(targets, {
    task: "Check a storage section", icon: "collection", loading: "storage sections and saved differences",
    empty: "No storage sections are available to audit.", path: colPath(COL_STORAGE_MAP_API, space),
    statusHost: savedDifferences,
    choices: data => auditStorageChoices(auditStorageSections(data, space), space),
    followUp: data => {
      const saved = auditStorageSections(data, space).filter(row => storageAuditNeedsReview(row.audit));
      if (saved.length) savedDifferences.append(el("section", { class: "audit-saved" }, el("h2", { text: "Saved differences" }),
        el("ul", {}, saved.map(row => el("li", {}, el("a", {
          href: colHash(space, "map") + "&" + new URLSearchParams({ "review-section": row.id }),
          text: `Review ${auditSectionName(row)}`,
        }))))));
    },
  }, current);
  root.append(savedDifferences);
  if (intake) {
    targets.append(el("a", { class: "scan-task scan-intake", href: colHash(space, "find", { open: "scan" }) },
      shellIcon("scan"), el("strong", { text: "Add new copies" })));
    root.append(el("p", {}, el("a", { href: "#/activity?kind=scans", text: "Review or undo a scan-to-add batch" })));
  }
  afterRender();
  return Promise.all([storage, decks]);
}

function auditStorageSections(data, space) {
  return data.space === space && (data.can_audit ?? data.editable) === true ? data.sections || [] : [];
}

function auditSectionName(row) {
  return [...new Set([row.container, row.place, row.label].filter(Boolean))].join(" · ");
}

function auditStorageChoices(sections, space) {
  const groups = new Map();
  for (const row of sections) {
    if (row.auditable === false) continue;
    const parts = [...new Set([row.container, row.place].filter(part => part && part !== row.label))];
    const key = JSON.stringify(parts);
    if (!groups.has(key)) groups.set(key, el("div", { class: "audit-target-group" },
      parts.length ? el("h2", { text: parts.join(" · ") }) : null));
    const count = storageMapCount(row.quantity), review = storageAuditNeedsReview(row.audit) && "Saved differences";
    groups.get(key).append(el("a", { class: "audit-target-link", "data-colour": row.colour,
      href: colHash(space, "map") + "&" + new URLSearchParams({ "scan-section": row.id }),
      "aria-label": [auditSectionName(row), count, review].filter(Boolean).join(", ") },
      el("span", { class: "col-map-swatch", "aria-hidden": true }),
      el("span", { class: "audit-target-name" }, row.label,
        review ? el("small", { class: "col-map-needs-review", text: review }) : null),
      el("span", { class: "col-map-section-count", text: count })));
  }
  return [...groups.values()];
}

async function auditTargetPicker(parent, spec, current) {
  const content = el("div", { class: "audit-choices", onclick: event => {
    if (!current()) event.preventDefault();
  } });
  const status = spec.statusHost || content;
  const section = el("details", { class: "scan-task" },
    el("summary", {}, shellIcon(spec.icon), el("strong", { text: spec.task })), content);
  parent.append(section);
  async function refresh() {
    if (!current()) return;
    clear(status).append(loadingBox(`Loading ${spec.loading}…`, { small: true }));
    let data;
    try {
      data = await api(spec.path);
    } catch (error) {
      if (current()) clear(status).append(errorBox(`Couldn't load ${spec.loading}`, error, refresh, null));
      return;
    }
    if (!current()) return;
    const choices = spec.choices(data);
    clear(status);
    spec.followUp?.(data);
    if (data.message) content.append(el("p", { class: "box box-info", text: data.message }));
    content.append(...(choices.length ? choices : [el("p", { text: spec.empty })]));
  }
  return refresh();
}
