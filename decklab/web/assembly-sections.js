/* The intended list stays saved while the packing recipe chooses physical sideboard copies. */
"use strict";

function packSelectedChoice(item) {
  return { id: item.id, version: item.version,
    ...(item.sideboard != null ? { sideboard: { ...item.sideboard } } : {}),
    ...(Array.isArray(item.prefer) ? { prefer: [...item.prefer] } : {}) };
}

function packChooseVersion(view, picked, version, node = null) {
  if (node && !packScopeCurrent(view, picked, node)) return;
  if (picked.version === version) return;
  picked.version = version;
  delete picked.sideboard;
  delete picked.prefer;
  view.sideboardChoosing?.delete(picked.id);
  packChanged(view);
}

function packScopeCurrent(view, picked, node) {
  return packChooserCanChange(view, node) && view.selected.includes(picked);
}

/** A recipe always includes the full main deck; sideboard quantities are an explicit final state. */
function packSideboardChoice(view, choice, picked) {
  if (String(choice.id).startsWith("product/") || String(choice.id).startsWith("pairing/")) return null;
  const rows = picked && choice.sideboards?.[picked.version];
  if (!rows?.length) return null;
  const intended = rows.reduce((sum, row) => sum + row.quantity, 0);
  const chosen = picked.sideboard;
  const custom = view.sideboardChoosing?.has(picked.id) || (chosen && Object.keys(chosen).length);
  const mode = custom ? "custom" : chosen ? "main" : "all";
  const select = el("select", { "aria-label": `${choice.title}: cards to assemble`,
    "data-pack-id": choice.id, "data-pack-control": "scope" },
    [["all", "Main deck + whole sideboard"], ["main", "Main deck only"], ["custom", "Choose sideboard cards"]]
      .map(([value, text]) => el("option", { value, text, selected: value === mode })));
  select.value = mode;
  const node = el("div", { class: "pack-sideboard-choice" },
    el("label", { class: "field" }, el("span", { text: "Cards to assemble" }), select));
  select.addEventListener("change", () => {
    if (!packScopeCurrent(view, picked, node)) return;
    view.sideboardChoosing ||= new Set();
    view.sideboardChoosing.delete(picked.id);
    if (select.value === "all") delete picked.sideboard;
    else if (select.value === "main") picked.sideboard = {};
    else {
      view.sideboardChoosing.add(picked.id);
      picked.sideboard = chosen ? { ...chosen } : Object.fromEntries(rows.map(row => [row.name, row.quantity]));
    }
    delete picked.prefer;
    packChanged(view);
  });
  if (mode === "custom") {
    const fields = el("div", { class: "pack-sideboard-quantities" });
    const error = el("p", { class: "form-error", role: "alert" });
    for (const row of rows) {
      const qty = chosen?.[row.name] || 0;
      const input = el("input", { type: "number", min: 0, max: row.quantity, step: 1, value: qty,
        "data-pack-id": choice.id, "data-pack-control": `quantity:${row.name}`,
        "aria-label": `${choice.title}: ${row.name} sideboard copies` });
      input.addEventListener("change", () => {
        if (!packScopeCurrent(view, picked, node)) return;
        const value = String(input.value).trim(), number = Number(value);
        if (!/^\d+$/.test(value) || !Number.isSafeInteger(number) || number > row.quantity) {
          input.value = String(picked.sideboard?.[row.name] || 0);
          error.textContent = `Choose a whole number from 0 to ${row.quantity} for ${row.name}.`;
          return;
        }
        const next = { ...(picked.sideboard || {}) };
        if (number) next[row.name] = number; else delete next[row.name];
        picked.sideboard = next;
        delete picked.prefer;
        view.sideboardChoosing ||= new Set(); view.sideboardChoosing.add(picked.id);
        packChanged(view);
      });
      fields.append(el("label", { class: "field" }, el("span", { text: `${row.name} (of ${row.quantity})` }), input));
    }
    node.append(fields, error);
  }
  const count = chosen ? Object.values(chosen).reduce((sum, qty) => sum + qty, 0) : intended;
  node.append(el("p", { class: "sub", text: `Full main deck + ${count} of ${intended} intended sideboard cards. `
    + "Packed sideboard cards omitted here will be put back. The intended list stays saved." }));
  return node;
}

function packScopeWords(deck) {
  return deck.build_scope?.label || "All listed sections, including any sideboard";
}

/** Unassembled is separate from unavailable: an omitted owned card still belongs to the intention. */
function remainingIntentPart(rows, title = "Still intended for this deck", folded = true) {
  if (!rows?.length) return null;
  const count = rows.reduce((sum, row) => sum + row.remaining, 0);
  const lines = rows.map(row => {
    const notes = [`${row.assembled} assembled`, `${row.remaining} not assembled`];
    if (row.missing) notes.push(`${row.missing} to get`);
    if (row.on_the_way) notes.push(`${row.on_the_way} on the way`);
    if (row.missing === null || row.on_the_way === null) notes.push("availability needs checking");
    return el("li", {}, `${row.intended} x ${row.name} (${row.section}): ${notes.join("; ")}`);
  });
  return el(folded ? "details" : "section", { class: "pack-remaining-intent pack-fold" },
    el(folded ? "summary" : "h3", { text: `${title} (${plural(count, "card")})` }),
    el("p", { class: "sub", text: "These cards remain in this deck's intended list." }),
    el("ul", {}, lines));
}

function assembledCountWords(info) {
  return plural(info.main_count, "main-deck card")
    + (info.sideboard_intended || info.sideboard_count
      ? ` + ${info.sideboard_count} of ${info.sideboard_intended} sideboard` : "");
}

function assembledStateWords(info) {
  return `Packed in this box: ${assembledCountWords(info)}`;
}

function assembledMismatch(info) {
  return info?.changed === true ? `Recorded box differs from the ${listName(info.intended_version, true)}.` : null;
}

/** Whether the box holds the whole intended list. */
function assembledComplete(info) {
  return Boolean(info) && !info.changed && !info.remaining_count
    && (info.sideboard_count || 0) >= (info.sideboard_intended || 0);
}

function deckAssemblySection(data) {
  const summary = data.summary, space = summary.space || deckSpaceOf(summary.id);
  if (!("owned" in data) || !seesInventory(space) || /^(product|pairing)\//.test(summary.id)) return null;
  const info = data.assembled || summary.assembled;
  const audit = data.scan_audit;
  const scan = audit && space === ownSpace();
  const packed = info || scan || summary.status === "built";
  if (!packed) return deckStandinsSection(data);
  const label = typeof offersBoxLabel === "function" && offersBoxLabel(data);
  const review = info && ownSpace() === HOME_SPACE && space === HOME_SPACE && seesHomeInventory(state.may);
  const reviewVersion = data.versions?.includes(info?.version) ? info.version : data.version;
  const token = routeToken, profile = state.profile?.id;
  const current = () => {
    const { path, params } = parseHash();
    return token === routeToken && profile === state.profile?.id && seesInventory(space)
      && deckScreen?.data === data && path === "deck" && addressDeckId(params.get("id")) === summary.id;
  };
  const checkAddress = review ? boxCheckAddress(summary.id, reviewVersion) : null;
  const scanButton = scan ? el("button", { type: "button", class: "btn", text: "Scan for differences", onclick: event => {
    if (!current() || space !== ownSpace() || !event.currentTarget.isConnected) return;
    const rows = audit.rows.map(row => row.manual ? { ...row,
      manualLabel: row.name.replace(/^Unspecified stand-in for /, "Unnamed physical placeholder for ") } : row);
    startCardAudit({ title: `Scan ${summary.title}`, space, mode: "deck", scan: audit.scan, rows,
      current: () => current() && space === ownSpace(),
      followUpText: "Recount the physical cards and check each section of the box. If something is missing, look in storage and other boxes before changing your collection.",
      followUp: checkAddress ? { label: "Check packed cards by hand", run: () => {
        if (!current() || ownSpace() !== HOME_SPACE || !seesHomeInventory(state.may)) return;
        requestBoxCheck(checkAddress, summary.id);
        location.hash = checkAddress;
      } } : null,
      instructions: "Scan the main deck, commanders, companion and sideboard together. "
        + "Set token cards aside. Copies count by physical card name across all printings."
        + (audit.rows.some(row => row.manual) ? " Count unnamed physical placeholders by hand." : "") });
  } }) : null;
  const printLabel = label ? el("button", { type: "button", class: "btn btn-quiet", text: "Print box label", onclick: event => {
    if (current() && event.currentTarget.isConnected) printBoxLabel(data);
  } }) : null;
  return el("section", { class: "deck-section deck-assembly", "aria-label": "Physically assembled cards" },
    el("h2", { text: "Packed in this box" }),
    info ? el("p", { text: `${listName(info.version)} · ${assembledCountWords(info)}` }) : null,
    boxCheckDateNote(data),
    info?.changed ? el("p", { class: "box box-warn", text:
      `The packed cards differ from the ${listName(info.intended_version, true)}.` }) : null,
    deckStandinsSection(data, true),
    remainingIntentPart(info?.remaining, `Still on the ${listName(info?.intended_version, true)}`),
    checkAddress || scanButton ? el("section", {}, el("h3", { text: "Check this box" }),
      el("div", { class: "actions" }, checkAddress ? el("a", { class: "btn", href: checkAddress,
        text: "Check packed cards by hand", onclick: event => {
          if (current() && event.currentTarget.isConnected && !event.defaultPrevented && !event.metaKey && !event.ctrlKey
              && !event.altKey && !event.shiftKey) requestBoxCheck(checkAddress, summary.id);
        } }) : null, scanButton),
      el("p", { class: "sub", text: [review ? "A hand count can record a check date or let you review a correction." : null,
        scan ? "Scanning gives a temporary comparison with the recorded box." : null].filter(Boolean).join(" ") })) : null,
    printLabel ? el("div", { class: "actions" }, printLabel) : null,
    deckPrintingsSection(data));
}
