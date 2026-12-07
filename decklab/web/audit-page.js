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
  const current = () => root.isConnected && profile === state.profile && hash === location.hash &&
    token === routeToken && canAuditCollection(space);
  const targets = el("div", { class: "audit-targets" });
  const savedDifferences = el("div", {});
  root.append(targets);
  const decks = audit && auditTargetPicker(targets, {
    task: "Check a deck box", label: "Deck box", button: "Scan deck", help: "Compare the cards in a built deck with its box record.",
    empty: "No built deck boxes are available to audit.", path: "/api/decks",
    choices: data => (data.decks || []).filter(libBoxDeckScope).map(deck => ({ label: deck.title, value: deck.id }))
      .sort((a, b) => a.label.localeCompare(b.label)),
    address: id => boxCheckAddress(id, true, true),
  }, current);
  const storage = audit && auditTargetPicker(targets, {
    task: "Check a storage section", label: "Storage section", button: "Scan section", help: "Count loose cards by printing and finish.",
    empty: "No storage sections are available to audit.", path: colPath(COL_STORAGE_MAP_API, space),
    statusHost: savedDifferences, statusLabel: "storage sections and saved differences",
    choices: data => auditStorageSections(data, space).filter(row => row.auditable !== false).map(row => ({
      label: [`${auditSectionName(row)} (${storageMapCount(row.quantity)})`, storageAuditNeedsReview(row.audit) && "Saved differences"]
        .filter(Boolean).join(" · "), value: row.id,
    })),
    followUp: data => {
      const saved = auditStorageSections(data, space).filter(row => storageAuditNeedsReview(row.audit));
      if (saved.length) savedDifferences.append(el("section", { class: "audit-saved" }, el("h2", { text: "Saved differences" }),
        el("ul", {}, saved.map(row => el("li", {}, el("a", {
          href: colHash(space, "map") + "&" + new URLSearchParams({ "review-section": row.id }),
          text: `Review ${auditSectionName(row)}`,
        }))))));
    },
    address: id => colHash(space, "map") + "&" + new URLSearchParams({ "scan-section": id }),
  }, current);
  root.append(savedDifferences);
  if (intake) {
    targets.append(el("a", { class: "scan-task scan-intake", href: colHash(space, "find", { open: "scan" }),
      "aria-labelledby": "scan-intake-title", "aria-describedby": "scan-intake-help" },
      el("strong", { id: "scan-intake-title", text: "Add new copies" }),
      el("span", { id: "scan-intake-help", class: "sub", text: "Review newly acquired cards, then add them to your collection." })));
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

async function auditTargetPicker(parent, spec, current) {
  const content = el("div", { "aria-live": "polite" });
  const status = spec.statusHost || content, label = spec.statusLabel || spec.label.toLowerCase() + " choices";
  const section = el("details", { class: "scan-task" },
    el("summary", {}, el("strong", { text: spec.task }), el("span", { class: "sub", text: spec.help })), content);
  parent.append(section);
  async function refresh() {
    if (!current()) return;
    clear(status).append(loadingBox(`Loading ${label}…`, { small: true }));
    let data;
    try {
      data = await api(spec.path);
    } catch (error) {
      if (current()) clear(status).append(errorBox(`Couldn't load ${label}`, error, refresh, null));
      return;
    }
    if (!current()) return;
    const choices = spec.choices(data);
    clear(status);
    spec.followUp?.(data);
    if (data.message) content.append(el("p", { class: "box box-info", text: data.message }));
    if (!choices.length) {
      content.append(el("p", { text: spec.empty }));
      return;
    }
    const select = el("select", { "aria-label": spec.label }, el("option", { value: "", text: `Choose a ${spec.label.toLowerCase()}…` }),
      choices.map(({ value, label }) => el("option", { value, text: label })));
    select.value = choices.length === 1 ? choices[0].value : "";
    const button = el("button", { type: "button", class: "btn btn-primary", text: spec.button, disabled: !select.value,
      onclick: () => {
        if (current() && button.isConnected && choices.some(item => item.value === select.value)) location.hash = spec.address(select.value);
      } });
    select.addEventListener("change", () => { button.disabled = !select.value; });
    content.append(el("div", { class: "audit-choice" }, select, button));
  }
  return refresh();
}
