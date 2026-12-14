/* The intended list stays saved while the packing recipe chooses physical sideboard copies. */
"use strict";

function packSelectedChoice(item) {
  return { id: item.id, version: item.version,
    ...(item.sideboard != null ? { sideboard: { ...item.sideboard } } : {}),
    ...(Array.isArray(item.prefer) ? { prefer: [...item.prefer] } : {}) };
}

function packScopeCurrent(view, picked, node) {
  return packChooserCanChange(view, node) && view.selected.includes(picked);
}

/** A recipe always includes the full main deck; choose whole sideboard or main deck only. */
function packSideboardChoice(view, choice, picked) {
  if (String(choice.id).startsWith("product/") || String(choice.id).startsWith("pairing/")) return null;
  const rows = picked && choice.sideboards?.[picked.version];
  if (!rows?.length) return null;
  const intended = rows.reduce((sum, row) => sum + row.quantity, 0);
  const chosen = picked.sideboard;
  const custom = Boolean(chosen && Object.keys(chosen).length);
  const count = chosen ? Object.values(chosen).reduce((sum, qty) => sum + qty, 0) : intended;
  const mode = custom ? "custom" : chosen ? "main" : "all";
  const options = [["all", "Main deck + sideboard"], ["main", "Main deck only"]];
  if (custom) options.push(["custom", `Custom sideboard (${count} of ${intended})`]);
  const select = el("select", { "aria-label": `${choice.title}: cards to assemble`,
    "data-pack-id": choice.id, "data-pack-control": "scope" },
    options.map(([value, text]) => el("option", { value, text, selected: value === mode })));
  select.value = mode;
  const node = el("div", { class: "pack-sideboard-choice" },
    el("label", { class: "field" }, el("span", { text: "Cards to assemble" }), select));
  select.addEventListener("change", () => {
    if (!packScopeCurrent(view, picked, node)) return;
    if (select.value === "all") delete picked.sideboard;
    else if (select.value === "main") picked.sideboard = {};
    else return;
    delete picked.prefer;
    packChanged(view);
  });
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

function deckAssemblySection(data) {
  const summary = data.summary, space = summary.space || deckSpaceOf(summary.id);
  if (!("owned" in data) || !seesInventory(space) || /^(product|pairing)\//.test(summary.id)) return null;
  const info = data.assembled || summary.assembled;
  const packed = info || summary.status === "built";
  if (!packed) return deckStandinsSection(data);
  const review = info && canAuditCollection(space);
  const checkAddress = review ? boxCheckAddress(summary.id, true) : null;
  return el("section", { class: "deck-section deck-assembly", "aria-label": "Physically assembled cards" },
    el("h2", { text: "Packed in this box" }),
    info ? el("p", { text: assembledCountWords(info) }) : null,
    info?.provisional ? el("p", { class: "sub", text: "This count came from an older deck list. Check the cards in the box to confirm it." }) : null,
    boxCheckDateNote(data),
    info?.changed ? el("p", { class: "sub", text: "The recorded contents differ from the saved deck list." }) : null,
    checkAddress ? el("div", { class: "actions" },
      el("a", { class: "btn", href: checkAddress, text: "Review box" })) : null,
    deckStandinsSection(data, true),
    remainingIntentPart(info?.remaining, "Saved deck list cards outside the box"),
    deckPrintingsSection(data));
}
