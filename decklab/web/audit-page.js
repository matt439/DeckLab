/* The physical audit entry point. Each target opens its own existing count and review flow. */
"use strict";

function showCardAudits(token) {
  const root = el("div", { class: "audit-page" });
  clear($("#main")).append(root);
  add(root, pageHead({ title: routeH1("audit") }));
  const permitted = () => canAuditCollection();
  if (!permitted()) {
    root.append(el("p", { class: "empty", text: "Choose a profile with audit access to this collection." }));
    return afterRender();
  }
  const space = ownSpace(), profile = state.profile, hash = location.hash;
  const current = () => root.isConnected && profile === state.profile && hash === location.hash &&
    token === routeToken && permitted();
  root.append(el("p", { text: "Check a storage section or a deck box for missing and extra cards. Scanning leaves collection quantities unchanged." }));
  const targets = el("div", { class: "audit-targets" });
  root.append(targets);
  const storage = auditTargetPicker(targets, {
    label: "Storage section", button: "Scan section", help: "Check loose cards by printing and finish.",
    empty: "No storage sections are available to audit.", path: colPath(COL_STORAGE_MAP_API, space),
    choices: data => auditStorageSections(data, space).filter(row => row.auditable !== false).map(row => ({
      label: [`${auditSectionName(row)} (${storageMapCount(row.quantity)})`, storageAuditNeedsReview(row.audit) && "Saved differences"]
        .filter(Boolean).join(" · "), value: row.id,
    })),
    followUp: data => {
      const saved = auditStorageSections(data, space).filter(row => storageAuditNeedsReview(row.audit));
      if (!saved.length) return null;
      return el("section", { class: "audit-saved" }, el("h3", { text: "Saved differences" }),
        el("ul", {}, saved.map(row => el("li", {}, el("a", {
          href: colHash(space, "map") + "&" + new URLSearchParams({ "review-section": row.id }),
          text: `Review ${auditSectionName(row)}`,
        })))));
    },
    address: id => colHash(space, "map") + "&" + new URLSearchParams({ "scan-section": id }),
  }, current);
  const decks = auditTargetPicker(targets, {
    label: "Deck box", button: "Scan deck", help: "Check the packed cards in a built deck, one deck section at a time.",
    empty: "No built deck boxes are available to audit.", path: "/api/decks",
    choices: data => (data.decks || []).filter(libBoxDeckScope).map(deck => ({ label: deck.title, value: deck.id }))
      .sort((a, b) => a.label.localeCompare(b.label)),
    address: id => boxCheckAddress(id, true, true),
  }, current);
  if ((state.may || deriveMay(profile)).spaces?.includes(space)) root.append(el("p", {}, el("a", {
    href: "#/activity?kind=scans", text: "Review or undo a scan-to-add batch" })));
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
  const section = el("section", { class: "panel" }, el("h2", { text: spec.label }), el("p", { class: "sub", text: spec.help }), content);
  parent.append(section);
  async function refresh() {
    if (!current()) return;
    clear(content).append(loadingBox("Loading choices…", { small: true }));
    let data;
    try {
      data = await api(spec.path);
    } catch (error) {
      if (current()) clear(content).append(errorBox(`Couldn't load ${spec.label.toLowerCase()} choices`, error, refresh, null));
      return;
    }
    if (!current()) return;
    const choices = spec.choices(data);
    const followUp = spec.followUp?.(data);
    clear(content);
    if (data.message) content.append(el("p", { class: "box box-info", text: data.message }));
    if (!choices.length) {
      add(content, [el("p", { text: spec.empty }), followUp]);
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
    add(content, [el("div", { class: "audit-choice" }, select, button), followUp]);
  }
  return refresh();
}
