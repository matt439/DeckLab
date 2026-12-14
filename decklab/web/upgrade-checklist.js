/* Private, name-only checklists. Copies of the same card group into one row. */
"use strict";

const UPGRADE_CHOICES = { check: "Check at home", set_aside: "Set aside", buy: "Buy" };
const UPGRADE_MAX_COPIES = 200;

function upgradeCardKey(name) {
  return name.normalize("NFC").toLowerCase();
}

function upgradeGroups(rows) {
  const map = new Map();
  for (const row of rows) {
    const key = upgradeCardKey(row.name);
    let group = map.get(key);
    if (!group) {
      group = { key, name: row.name, check: 0, set_aside: 0, buy: 0, total: 0 };
      map.set(key, group);
    }
    group[row.choice]++;
    group.total++;
  }
  return [...map.values()];
}

function upgradeSingleLine(text) {
  return [...text].length <= 150 && !/[\u0000-\u001f\u007f-\u009f\u2028\u2029\ud800-\udfff]/u.test(text);
}

function verifiedChecklist(data, profile, deck) {
  if (!data || (Object.hasOwn(data, "profile") && data.profile !== profile)
      || (Object.hasOwn(data, "deck") && data.deck !== deck)
      || !Number.isSafeInteger(data.revision) || data.revision < 0
      || typeof data.title !== "string" || !upgradeSingleLine(data.title)
      || !Array.isArray(data.rows) || data.rows.length > UPGRADE_MAX_COPIES
      || data.rows.some(row => !row || typeof row.name !== "string" || !row.name.trim()
        || !upgradeSingleLine(row.name) || typeof row.choice !== "string" || !Object.hasOwn(UPGRADE_CHOICES, row.choice))) {
    throw new ApiError(502, "Deck Lab couldn't verify the saved checklist.");
  }
  return data;
}

function sameChecklist(left, right) {
  return left.title === right.title && left.rows.length === right.rows.length &&
    left.rows.every((row, index) => row.name === right.rows[index].name && row.choice === right.rows[index].choice);
}

function upgradeBuyText(rows) {
  const purchases = new Map();
  for (const row of rows) {
    if (row.choice !== "buy") continue;
    const key = upgradeCardKey(row.name);
    const entry = purchases.get(key);
    if (entry) entry.quantity++;
    else purchases.set(key, { name: row.name, quantity: 1 });
  }
  return Array.from(purchases.values(), entry => `${entry.quantity} ${entry.name}`).join("\n");
}

function deckUpgradeChecklistOffered(data) {
  const deck = data.summary, space = deck.space || deckSpaceOf(deck.id);
  return Boolean(state.profile?.id) && /^(casual|commander)$/.test(deck.kind)
    && !/^(product|pairing)\//.test(deck.id) && ownSpace() === space;
}

function openDeckUpgradeChecklist(data, seed = []) {
  if (!deckUpgradeChecklistOffered(data) || deckScreen?.data !== data) return null;
  const screen = deckScreen;
  return openUpgradeChecklist(() => deckScreen === screen, data, seed);
}

function findAndBuyLink(deck = null) {
  if (!state.profile || (deck && (!deckUpgradeChecklistOffered(deck) || deck.summary.trial
      || !deck.versions?.includes("target")))) return null;
  const href = deck ? `#/shopping?deck=${encodeURIComponent(deck.summary.id)}` : "#/shopping";
  return el("a", { class: "btn", href, text: "Find and buy cards" });
}

function checklistButton(currentPage, deck = null) {
  if (!state.profile || (deck && !deckUpgradeChecklistOffered(deck))) return null;
  return el("button", { type: "button", class: "btn btn-quiet", text: "Check copies at home", "aria-haspopup": "dialog",
    onclick: event => {
      if (event.currentTarget.isConnected && currentPage()) openUpgradeChecklist(currentPage, deck);
    } });
}

async function openUpgradeChecklist(currentPage = () => true, deck = null, seed = []) {
  const profile = state.profile, token = routeToken, hash = location.hash;
  const route = parseHash().path;
  if (!profile?.id || (route !== "shopping" && route !== (deck ? "deck" : "library")) || !currentPage()) return null;
  if (deck && !deckUpgradeChecklistOffered(deck)) return null;
  let reading;
  const sheet = colOpenSheet("Check copies at home", {onClose: () => reading?.abort()});
  const deckId = deck?.summary.id ?? null;
  const query = deckId ? `?deck=${encodeURIComponent(deckId)}` : "";
  const path = `/api/profiles/${encodeURIComponent(profile.id)}/deck-checklist${query}`;
  const current = () => !sheet.closed && sheet.dialog.isConnected && sheet.dialog.getAttribute("open") !== null
    && state.profile === profile
    && routeToken === token && location.hash === hash && currentPage();
  const verify = data => verifiedChecklist(data, profile.id, deckId);
  const read = async () => {
    reading = new AbortController();
    return verify(await api(path, {signal: reading.signal, wakeHop: false, cache: "no-store"}));
  };
  const view = { sheet, path, current, deck, profile: profile.id, verify, read, busy: false };
  sheet.heading.setAttribute("tabindex", "-1");
  async function loadChecklist() {
    if (view.busy || !current()) return;
    view.busy = true;
    clear(sheet.body).append(loadingBox("Loading your checklist…"));
    try {
      const saved = await read();
      if (current()) {
        view.busy = false;
        drawUpgradeChecklist(view, saved, seed);
      }
    } catch (error) {
      if (current()) {
        const retry = el("button", { type: "button", class: "btn", text: "Try again", onclick: event => {
          if (sheet.body.contains(event.currentTarget)) loadChecklist();
        } });
        clear(sheet.body).append(loadFailed("Your checklist", error), retry);
        retry.focus({preventScroll: true});
      }
    } finally { view.busy = false; }
  }
  await loadChecklist();
  return sheet;
}

function drawUpgradeChecklist(view, saved, seed = []) {
  const { sheet, path, current, deck } = view;
  const root = el("div", { class: "upgrade-checklist" });
  const here = () => current() && sheet.body.contains(root);
  const active = node => here() && !view.busy && !confirming && sheet.dialog.contains(node);
  let baseline = saved, rows = saved.rows.map(row => ({ ...row })), conflict = false, confirming = false, unconfirmed = null, userEdited = false;
  let returnFocus;
  const title = el("input", { type: "text", value: saved.title, maxlength: 300, autocomplete: "off" });
  const names = el("textarea", { rows: 3, placeholder: "Arcane Signet", spellcheck: "false" });
  const list = el("ul", { class: "upgrade-checklist-rows", "aria-label": "Cards to check" });
  const totals = el("p", { class: "sub", role: "status" });
  const progress = el("p", { class: "sub", role: "status", tabindex: "-1" });
  const message = el("div", { role: "status" });
  const buyList = el("textarea", { readonly: true, rows: 3, spellcheck: "false" });
  const field = (label, control) => el("label", { class: "field" }, el("span", { text: label }), control);
  const buyField = field("Buy list", buyList);
  buyField.hidden = true;
  const addButton = el("button", { type: "button", class: "btn", text: "Add cards", onclick: event => {
    if (active(event.currentTarget) && addNames()) names.focus();
  } });
  const deckPicker = deck ? upgradeDeckCards(deck, active, addCopies) : null;
  const addSummary = el("summary", {text: deck ? "Add more copies" : "Add copies or edit name"});
  const moreCopies = el("details", {class: "more upgrade-checklist-add", open: !rows.length && !seed.length}, addSummary,
    deck && deckPicker ? el("p", {class: "sub", text: `Choose copies from the ${listName(deck.version, true)}.`}) : null,
    deckPicker, deck ? null : field("Deck name (optional)", title), field("Card names, one copy per line", names),
    el("div", {class: "actions"}, addButton));
  const reload = el("button", { type: "button", class: "btn", text: "Reload saved checklist", hidden: true,
    onclick: event => { if (active(event.currentTarget) && conflict) reloadSaved(); } });
  const check = el("button", { type: "button", class: "btn", text: "Check saved checklist", hidden: true,
    onclick: event => { if (active(event.currentTarget) && unconfirmed) checkSaved(); } });
  const copy = el("button", { type: "button", class: "btn", text: "Copy buy list", onclick: copyBuys });
  const save = el("button", { type: "button", class: "btn btn-primary", text: "Save checklist", onclick: saveChanges });
  const close = el("button", { type: "button", class: "btn", text: "Close", onclick: event => {
    if (active(event.currentTarget)) sheet.dismiss();
  } });

  function dirty() {
    return Boolean(names.value.trim()) || title.value.trim() !== baseline.title ||
      rows.length !== baseline.rows.length || rows.some((row, i) =>
        row.name !== baseline.rows[i].name || row.choice !== baseline.rows[i].choice);
  }
  function sync() {
    const counts = { check: 0, set_aside: 0, buy: 0 };
    for (const row of rows) counts[row.choice]++;
    totals.textContent = [["check", "to check"], ["set_aside", "set aside"], ["buy", "to buy"]]
      .filter(([choice]) => counts[choice]).map(([choice, text]) => `${counts[choice]} ${text}`).join(" · ");
    buyList.value = upgradeBuyText(rows);
    copy.hidden = !counts.buy;
    if (!counts.buy) buyField.hidden = true;
    reload.hidden = !conflict;
    check.hidden = !unconfirmed;
    title.disabled = names.disabled = addButton.disabled = view.busy;
    if (deckPicker) deckPicker.disabled = view.busy;
    for (const control of list.querySelectorAll("select,button")) {
      control.disabled = view.busy || control.dataset.atLimit === "true";
    }
    save.disabled = view.busy || conflict || Boolean(unconfirmed) || !dirty();
    check.disabled = reload.disabled = copy.disabled = close.disabled = view.busy;
    progress.textContent = view.busy ? "Working…" : conflict ? "The saved checklist changed on another device. Reloading replaces your edits."
      : unconfirmed ? "Check the saved checklist before trying to save again."
      : dirty() ? (userEdited ? "Unsaved changes" : "Not saved yet") : baseline.revision ? "Checklist saved" : "";
  }
  function applyGroupCounts(group) {
    let first = -1;
    const kept = [];
    for (const row of rows) {
      if (upgradeCardKey(row.name) === group.key) {
        if (first < 0) first = kept.length;
      } else kept.push(row);
    }
    const next = [
      ...Array.from({ length: group.check }, () => ({ name: group.name, choice: "check" })),
      ...Array.from({ length: group.set_aside }, () => ({ name: group.name, choice: "set_aside" })),
      ...Array.from({ length: group.buy }, () => ({ name: group.name, choice: "buy" })),
    ];
    if (first < 0) first = kept.length;
    kept.splice(first, 0, ...next);
    rows = kept;
  }
  function stepGroupChoice(group, field, delta) {
    const other = field === "set_aside" ? "buy" : "set_aside";
    if (delta > 0) {
      if (group[field] >= group.total) return false;
      if (group.check > 0) group.check--;
      else if (group[other] > 0) group[other]--;
      else return false;
      group[field]++;
    } else {
      if (group[field] <= 0) return false;
      group[field]--;
      group.check++;
    }
    applyGroupCounts(group);
    return true;
  }
  function drawRows() {
    clear(list);
    const groups = upgradeGroups(rows);
    for (const [index, group] of groups.entries()) {
      const remaining = group.total > 1 ? el("small", { class: "sub upgrade-checklist-remaining" }) : null;
      const syncRemaining = () => {
        if (remaining) remaining.textContent = group.check ? `${group.check} to check` : "All sorted";
      };
      let controlNode;
      if (group.total === 1) {
        const currentChoice = group.buy ? "buy" : group.set_aside ? "set_aside" : "check";
        const select = el("select", { "aria-label": `Plan for ${group.name}`,
          onchange: event => {
            if (!active(event.currentTarget)) return;
            group.check = select.value === "check" ? 1 : 0;
            group.set_aside = select.value === "set_aside" ? 1 : 0;
            group.buy = select.value === "buy" ? 1 : 0;
            applyGroupCounts(group);
            userEdited = true;
            clear(message); sync();
          } }, Object.entries(UPGRADE_CHOICES).map(([value, text]) => el("option", { value, text })));
        select.value = currentChoice;
        controlNode = select;
      } else {
        const steppers = [];
        const refreshCard = () => {
          syncRemaining();
          for (const item of steppers) item.sync();
        };
        const makeStepper = (field, label) => {
          const minus = el("button", { type: "button", class: "step", text: "−",
            "aria-label": `Fewer ${label.toLowerCase()} for ${group.name}`, "data-step": `${field}:-` });
          const out = el("output", { "aria-label": `${label} copies of ${group.name}`, text: String(group[field]) });
          const plus = el("button", { type: "button", class: "step", text: "+",
            "aria-label": `More ${label.toLowerCase()} for ${group.name}`, "data-step": `${field}:+` });
          const apply = (delta, trigger, fallback) => {
            if (!active(trigger) || !stepGroupChoice(group, field, delta)) return;
            userEdited = true;
            clear(message);
            refreshCard();
            sync();
            if (trigger.disabled && fallback.isConnected && !fallback.disabled) fallback.focus({ preventScroll: true });
          };
          minus.addEventListener("click", () => apply(-1, minus, plus));
          plus.addEventListener("click", () => apply(1, plus, minus));
          return {
            node: el("div", { class: "upgrade-checklist-stepper" },
              el("span", { class: "upgrade-checklist-step-label", text: label }),
              el("div", { class: "stepper" }, minus, out, plus)),
            sync: () => {
              out.textContent = String(group[field]);
              minus.dataset.atLimit = group[field] <= 0 ? "true" : "";
              plus.dataset.atLimit = group[field] >= group.total ? "true" : "";
            },
          };
        };
        steppers.push(makeStepper("set_aside", "Set aside"), makeStepper("buy", "Buy"));
        refreshCard();
        controlNode = el("div", { class: "upgrade-checklist-split" }, steppers.map(item => item.node));
      }
      const remove = el("button", { type: "button", class: "btn btn-quiet upgrade-checklist-remove", text: "Remove",
        "aria-label": group.total > 1 ? `Remove ${group.name} (${group.total} copies)` : `Remove ${group.name}`,
        onclick: event => {
          if (!active(event.currentTarget)) return;
          group.check = group.set_aside = group.buy = 0;
          applyGroupCounts(group);
          userEdited = true;
          clear(message); drawRows(); sync();
          const next = list.children[Math.min(index, list.children.length - 1)]?.querySelector(".upgrade-checklist-remove");
          if (!next) moreCopies.open = true;
          (next || names).focus();
        } });
      list.append(el("li", { class: "upgrade-checklist-card", "data-card-name": group.name,
        "data-card-total": String(group.total) },
        el("div", { class: "upgrade-checklist-card-head" }, el("strong", { text: group.name }),
          group.total > 1 ? el("span", { class: "upgrade-checklist-qty", text: `×${group.total}` }) : null,
          remaining),
        el("div", { class: "upgrade-checklist-controls" }, controlNode, remove)));
    }
  }
  function addNames() {
    const batch = names.value.split(/\r\n?|\n/).map(name => name.trim()).filter(Boolean);
    if (!addCopies(batch)) {
      names.focus();
      return false;
    }
    names.value = "";
    sync();
    return true;
  }
  function addCopies(batch, byUser = true) {
    if (!batch.length || rows.length + batch.length > UPGRADE_MAX_COPIES) {
      message.textContent = "Choose cards to add, up to 200 copies across the checklist.";
      return false;
    }
    if (batch.some(name => !name || !upgradeSingleLine(name))) {
      message.textContent = "Use one name per line, up to 150 characters each, with no tabs or control characters.";
      return false;
    }
    rows.push(...batch.map(name => ({ name, choice: "check" })));
    if (byUser) userEdited = true;
    clear(message); drawRows(); sync();
    return true;
  }
  async function saveChanges(event) {
    if (!active(event.currentTarget) || conflict || unconfirmed || !dirty()) return;
    if (!upgradeSingleLine(title.value.trim())) {
      message.textContent = "Use a deck name of up to 150 characters. Remove any tabs or control characters.";
      moreCopies.open = true;
      title.focus();
      return;
    }
    if (names.value.trim() && !addNames()) {
      moreCopies.open = true;
      names.focus();
      return;
    }
    const attempt = {profile: view.profile, expect: baseline.revision, title: title.value.trim(),
      rows: rows.map(row => ({ ...row }))};
    const revision = attempt.expect + (sameChecklist(baseline, attempt) ? 0 : 1);
    const focus = document.activeElement;
    view.busy = true;
    clear(message); sync();
    try {
      const result = view.verify(await apiWrite(path, attempt));
      if (!here()) return;
      if (result.revision !== revision || !sameChecklist(result, attempt)) {
        throw new ApiError(502, "Deck Lab couldn't verify this checklist save.");
      }
      baseline = result;
      userEdited = false;
      if (!deck) context.textContent = result.title;
    } catch (error) {
      if (!here()) return;
      if (error.status === 409) {
        conflict = true;
        message.textContent = pageFailure(error).message;
      } else if (error.data?.reason !== "migration" &&
          (error.status === 0 || error.status >= 500 || (error.status >= 200 && error.status < 300))) {
        unconfirmed = attempt;
        message.textContent = `Your checklist save couldn't be confirmed. ${pageFailure(error).message}`;
      } else message.textContent = `Your checklist couldn't be saved. ${pageFailure(error).message}`;
    } finally {
      view.busy = false;
      if (here()) {
        sync();
        if (focus === save || document.activeElement === document.body) {
          (unconfirmed ? check : conflict ? reload : save.disabled ? progress : save).focus({preventScroll: true});
        }
      }
    }
  }
  async function checkSaved() {
    const attempt = unconfirmed;
    view.busy = true;
    clear(message); sync();
    try {
      const result = await view.read();
      if (!here()) return;
      if (result.revision < baseline.revision || (result.revision === baseline.revision && !sameChecklist(result, baseline))) {
        throw new ApiError(502, "Deck Lab couldn't verify the latest checklist revision.");
      }
      if (result.revision > baseline.revision) {
        if (sameChecklist(result, attempt)) {
          baseline = result;
          message.textContent = "The earlier change is saved.";
        } else conflict = true;
      } else {
        message.textContent = "The saved checklist is unchanged. Review your edits before saving.";
      }
      unconfirmed = null;
    } catch (error) {
      if (here()) clear(message).append(loadFailed("Your saved checklist", error));
    } finally {
      view.busy = false;
      if (here()) {
        sync();
        (unconfirmed ? check : conflict ? reload : save.disabled ? progress : save).focus({preventScroll: true});
      }
    }
  }
  async function reloadSaved() {
    view.busy = true;
    clear(message); sync();
    try {
      const result = await view.read();
      if (here()) {
        if (result.revision <= baseline.revision) {
          throw new ApiError(502, "Deck Lab couldn't verify the latest checklist revision.");
        }
        view.busy = false;
        drawUpgradeChecklist(view, result);
        sheet.heading.focus({preventScroll: true});
      }
    } catch (error) {
      if (here()) clear(message).append(loadFailed("Your saved checklist", error));
    } finally {
      view.busy = false;
      if (here()) { sync(); reload.focus({preventScroll: true}); }
    }
  }
  async function copyBuys(event) {
    if (!active(event.currentTarget) || !buyList.value) return;
    const text = buyList.value;
    try {
      await navigator.clipboard.writeText(text);
      if (here() && !confirming && buyList.value === text) {
        buyField.hidden = true;
        message.textContent = "Buy list copied.";
      }
    } catch (_) {
      if (!here() || confirming || buyList.value !== text) return;
      buyField.hidden = false;
      buyList.focus(); buyList.select();
      message.textContent = "Buy list selected. Use your device’s Copy action.";
    }
  }
  function edit() { if (here()) { userEdited = true; clear(message); sync(); } }
  title.addEventListener("input", edit);
  names.addEventListener("input", edit);
  const context = el("p", {class: "upgrade-checklist-title", text: deck?.summary.title || saved.title});
  title.addEventListener("input", () => { context.textContent = title.value.trim(); });
  add(root, [context, el("p", {class: "sub", text: "Copies are grouped by card. Save to resume on another device."}),
    totals, list, moreCopies, buyField, progress, message, reload, check]);
  clear(sheet.body).append(root);
  clear(sheet.foot).append(close, copy, save);
  const discardPanel = el("div", { class: "sheet-body", hidden: true },
    el("p", { text: "Close without saving your checklist changes?" }));
  const keepEditing = () => {
    if (!here() || !confirming) return;
    confirming = false; discardPanel.hidden = true; root.hidden = sheet.foot.hidden = false;
    (returnFocus?.isConnected ? returnFocus : addSummary).focus();
  };
  const keep = el("button", { type: "button", class: "btn btn-primary", text: "Keep editing", onclick: keepEditing });
  discardPanel.append(el("div", { class: "actions" }, keep,
    el("button", { type: "button", class: "btn btn-discard", text: "Discard changes", onclick: event => {
      if (here() && confirming && discardPanel.contains(event.currentTarget)) sheet.close();
    } })));
  sheet.body.append(discardPanel);
  sheet.beforeDismiss = () => {
    if (!here()) return true;
    if (view.busy) return false;
    if (confirming) { keepEditing(); return false; }
    if (!userEdited || !dirty()) return true;
    returnFocus = document.activeElement;
    confirming = true; root.hidden = sheet.foot.hidden = true; discardPanel.hidden = false;
    keep.focus(); return false;
  };
  drawRows(); sync();
  if (seed.length) addCopies(seed, false);
}

/** Names and copy counts come from the displayed deck list, independent of collection records. */
function upgradeDeckCards(deck, active, addCopies) {
  const counts = new Map();
  for (const lines of Object.values(deck.sections || {})) {
    for (const { name, qty } of lines) {
      if (name && Number.isSafeInteger(qty) && qty > 0) counts.set(name, (counts.get(name) || 0) + qty);
    }
  }
  if (!counts.size) return null;
  const cards = Array.from(counts).sort(([a], [b]) => a.localeCompare(b));
  const amount = el("input", { type: "number", min: 1, max: 1, step: 1, value: "1", inputmode: "numeric" });
  const choose = el("select", { onchange: () => {
    amount.max = Math.min(counts.get(choose.value) || 1, UPGRADE_MAX_COPIES);
    amount.value = "1";
  } }, el("option", { value: "", text: "Choose a card" }),
  cards.map(([name, qty]) => el("option", { value: name, text: `${name} (${qty})` })));
  const error = el("p", { class: "sub", role: "status" });
  const add = el("button", { type: "button", class: "btn", text: "Add from list", onclick: event => {
    if (!active(event.currentTarget)) return;
    const name = choose.value, qty = Number(amount.value);
    clear(error);
    if (!counts.has(name) || !Number.isSafeInteger(qty) || qty < 1 || qty > Number(amount.max)) {
      error.textContent = "Choose a card and a quantity from its listed copies.";
      (name ? amount : choose).focus();
      return;
    }
    if (addCopies(Array(qty).fill(name))) choose.focus();
  } });
  return el("fieldset", { class: "upgrade-checklist-picker" },
    el("legend", { text: "Add cards from this list" }),
    el("label", { class: "field" }, el("span", { text: "Card" }), choose),
    el("label", { class: "field" }, el("span", { text: "Copies" }), amount),
    add, error);
}
