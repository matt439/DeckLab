/* Record a placed order on Shopping. Preview and confirmation use the same guarded
 * inventory operation as the command line; only its server-issued preview can save. */
"use strict";

const SHOP_ORDER_FIELDS = ["name", "set", "collector_number", "finish", "quantity", "condition", "language", "notes"];

/** Read quoted CSV, including commas, newlines and escaped quotes inside a field. */
function shopOrderCSV(text) {
  const rows = [], row = []; let value = "", quoted = false;
  text = String(text).replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  for (let at = 0; at <= text.length; at++) {
    const char = text[at];
    if (char === '"') {
      if (quoted && text[at + 1] === '"') { value += '"'; at++; }
      else if (quoted || !value) quoted = !quoted;
      else throw new Error("A quote must start a CSV field.");
    } else if (!quoted && (char === "," || char === "\n" || char === undefined)) {
      row.push(value); value = "";
      if (char !== ",") { if (row.some(part => part.trim())) rows.push([...row]); row.length = 0; }
    } else if (char !== undefined) value += char;
  }
  if (quoted) throw new Error("A quoted CSV field isn't closed.");
  if (rows.length < 2) throw new Error("Paste a header and at least one card row.");
  const columns = rows.shift().map(part => part.trim().toLowerCase());
  if (new Set(columns).size !== columns.length) throw new Error("The CSV has a repeated column.");
  return rows.map((parts, index) => {
    if (parts.length !== columns.length) throw new Error(`CSV row ${index + 2} has ${parts.length} fields; expected ${columns.length}.`);
    return Object.fromEntries(columns.map((key, n) => [key, parts[n].trim()]));
  });
}

/** Plain lists may omit printing: its row then asks for one before previewing. */
function shopOrderCards(text) {
  if (/(?:^|,)\s*"?name"?\s*(?:,|$)/i.test(text.split(/\r?\n/)[0])) {
    return shopOrderCSV(text).map(row => {
      if (!row.name) throw new Error("Every card row needs a name.");
      return Object.fromEntries(SHOP_ORDER_FIELDS.map(key => [key, row[key] || (key === "finish" ? "nonfoil" : "")]));
    });
  }
  return text.split(/\r?\n/).map(line => line.trim()).filter(Boolean).map((line, index) => {
    const match = /^(\d+)\s*x?\s+(.+?)(?:\s+\(([a-zA-Z0-9]+)\)\s+([a-zA-Z0-9-]+)(?:\s+(nonfoil|foil|etched))?)?$/.exec(line);
    if (!match) throw new Error(`Line ${index + 1}: use a quantity then a card name, such as 2 Llanowar Elves.`);
    return {name: match[2], set: (match[3] || "").toLowerCase(), collector_number: match[4] || "",
      finish: match[5] || "nonfoil", quantity: match[1], condition: "", language: "", notes: ""};
  });
}

function shopOrderToday() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

/** The existing sheet lifecycle closes this form and its pickers on profile or route changes. */
function shopOrderSheet(view, reviewed = []) {
  if (!isAdminProfile() || !mayDo("orders") || !seesHomeInventory(state.may)
      || !shopQueueActive(view) || view.busy || view.stale || !view.data.queue_revision) return null;
  const originalView = view;
  const sheet = shopTrackQueueSheet(openSheet({title: "Record an order", wide: true, onClose: () => {
    if (view.stale) {
      setTimeout(() => { if (shopQueueActive(view) && !document.querySelector("dialog[open]")) route(); }, 0);
    } else if (view !== originalView && shopQueueActive(view)) view.root.querySelector(".shop-order-add")?.focus();
  }}), view);
  const form = el("form", {class: "shop-order-form"}), inputs = {}, selections = [];
  const cards = reviewed.map(({name, quantity}) => ({
    name, quantity, set: "", collector_number: "", finish: "", condition: "", language: "", notes: "",
  }));
  const cardList = el("div", {class: "shop-order-cards"});
  const error = el("div", {class: "form-error", role: "alert", tabindex: "-1", hidden: true});
  const previewBox = el("div", {class: "shop-order-preview", hidden: true, "aria-live": "polite"});
  let preview = null, sequence = 0, busyNow = false, nameTimer = null, nameSequence = 0, referenceTyped = false;
  let unconfirmed = "", recorded = "";
  let queueRevision = view.data.queue_revision, busyWords = "";
  const alive = () => !sheet.closed && sheet.dialog.getAttribute("open") !== null && shopQueueActive(view);
  sheet.orderError = error;
  const field = (where, key, label, tag = "input", props = {}, children = []) => {
    const input = el(tag, {id: `order-${key}-${sheet.heading.id}`, "data-order-field": key, ...props}, children);
    inputs[key] = input;
    where.append(el("label", {class: "field", for: input.id}, el("span", {text: label}), input));
    input.addEventListener("input", invalidate);
    input.addEventListener("change", invalidate);
    return input;
  };
  const problem = (words, focus = null) => { error.textContent = words; error.hidden = false; if (focus) focus.focus(); };
  const invalid = (words, control) => Object.assign(new Error(words), {control});
  function invalidate() {
    sequence++; preview = null;
    if (!previewBox.hidden) { previewBox.hidden = true; form.hidden = false; actions(); }
  }
  function actions() {
    sheetActions(sheet, [{text: "Cancel", disabled: busyNow, onclick: () => sheet.close()},
      preview ? {text: "Edit order", disabled: busyNow, onclick: () => { invalidate(); error.hidden = true; reference.focus(); }} : null,
      recorded ? {text: "Review recorded order", kind: "primary", onclick: () => leaveOrderSheet(`#/receipt?order=${encodeURIComponent(recorded)}`)} :
      unconfirmed ? {text: "Check saved order", kind: "primary", disabled: busyNow, onclick: event => refreshQueue(event.currentTarget)} :
      view.stale ? {text: "Refresh Shopping", kind: "primary", disabled: busyNow, onclick: event => refreshQueue(event.currentTarget)} :
      {text: preview ? "Save order" : "Preview order", kind: "primary", disabled: busyNow,
        onclick: () => preview ? save() : review()}]);
    shopSheetBusy(sheet, busyNow, busyWords);
  }
  const metadata = el("div", {class: "shop-order-grid"});
  field(metadata, "seller", "Seller (if known)", "input", {type: "text", maxlength: 200});
  field(metadata, "ordered_on", "Order date (if known)", "input", {type: "date"});
  const reference = field(metadata, "id", "Order reference", "input", {type: "text", required: true, maxlength: 100,
    value: `${shopOrderToday()}-order`, autocapitalize: "none", spellcheck: "false"});
  reference.addEventListener("input", () => {referenceTyped = true;});
  const suggestReference = () => {
    if (!referenceTyped) reference.value = `${inputs.ordered_on.value || shopOrderToday()}-${inputs.seller.value.toLowerCase()
      .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "order"}`;
  };
  inputs.seller.addEventListener("input", suggestReference);
  inputs.ordered_on.addEventListener("input", suggestReference);
  form.append(metadata);

  const singles = el("section", {class: "shop-order-section"}, el("h3", {text: "Cards"}));
  if (cards.length) singles.append(el("p", {class: "field-hint",
    text: "Choose the printing you ordered for each card. Adjust the copies or remove cards you left out."}));
  const finder = el("div", {class: "shop-order-search"});
  const names = el("datalist", {id: `order-names-${sheet.heading.id}`});
  const name = field(finder, "card_name", "Find a card", "input", {type: "text", maxlength: 150, autocomplete: "off",
    autocapitalize: "none", spellcheck: "false", list: names.id});
  const qty = field(finder, "card_quantity", "Copies", "input", {type: "number", inputmode: "numeric", min: 1,
    max: 9999, step: 1, value: 1});
  name.addEventListener("input", () => {
    clearTimeout(nameTimer); const seq = ++nameSequence, query = name.value.trim(); clear(names);
    if (query.length < 2) return;
    nameTimer = setTimeout(async () => {
      try {
        const result = await api(`/api/cards/search?q=${encodeURIComponent(query)}&limit=8`);
        if (alive() && seq === nameSequence && query === name.value.trim())
          add(names, (result.cards || []).map(card => el("option", {value: card.name})));
      } catch (failure) { if (alive() && seq === nameSequence) problem(`Card search couldn't load: ${failure.message}. You can still enter its full name.`); }
    }, 180);
  });
  finder.append(el("button", {type: "button", class: "btn", text: "Choose printing and add…", onclick: async event => {
    if (!alive() || busyNow) return;
    const trigger = event.currentTarget;
    const wanted = name.value.trim(), quantity = Number(qty.value);
    if (!wanted) return problem("Enter a card name.", name);
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 9999) return problem("Copies must be a whole number from 1 to 9999.", qty);
    const picked = await pickPrinting(wanted, {title: `Ordered printing of ${wanted}`, exact: true,
      onOpen: picker => shopTrackQueueSheet(picker, view)});
    if (!alive() || name.value.trim() !== wanted) return;
    if (!picked) {trigger.focus(); return;}
    if (!picked.set) return problem("Choose the printing that was ordered, including for basic lands.");
    cards.push({name: wanted, set: picked.set, collector_number: picked.number, finish: picked.finish,
      quantity, condition: "", language: "", notes: ""});
    invalidate(); drawCards(); name.value = ""; qty.value = "1"; error.hidden = true; name.focus();
  }}));
  const paste = el("details", {class: "shop-order-paste"}, el("summary", {text: "Paste a card list"}));
  const text = field(paste, "cards_text", "Cards to add", "textarea", {rows: 4, maxlength: 250000,
    placeholder: "2 Llanowar Elves\n1 Sol Ring (CMM) 396 nonfoil"});
  paste.append(el("p", {class: "field-hint", text: "Use quantity and name on each line, optionally (SET) collector-number finish. Or paste CSV headed name,set,collector_number,finish,quantity,condition,language,notes. Unknown condition and language stay blank."}),
    el("button", {type: "button", class: "btn", text: "Add pasted cards", onclick: () => {
      if (!alive() || busyNow) return;
      try {
        const added = shopOrderCards(text.value);
        if (!added.length) throw new Error("Paste at least one card.");
        const first = cards.length;
        cards.push(...added); text.value = ""; invalidate(); drawCards(); error.hidden = true;
        cardControl(first, added[0].set ? "quantity" : "printing")?.focus();
      } catch (failure) { problem(failure.message, text); }
    }}));
  const cardOptions = el("details", {class: "shop-order-options"},
    el("summary", {text: "Arrival checks and extra copies"}));
  field(cardOptions, "cards_checks", "Check these cards on arrival (one per line)", "textarea", {rows: 2, maxlength: 4000});
  const extraCards = field(cardOptions, "cards_extra", "These are additional copies of printings already owned", "input", {type: "checkbox"});
  cardOptions.append(el("p", {class: "field-hint", text: "Only tick this when these are more physical copies, rather than cards already added to the collection."}));
  singles.append(cardList, finder, names, paste, cardOptions);
  form.append(singles);

  const cardControl = (index, field) => cardList.querySelector(`[data-order-card-${field}="${index}"]`);
  function drawCards() {
    cardOptions.hidden = !cards.length;
    clear(cardList);
    const counts = new Map();
    for (const {name} of cards) counts.set(name, (counts.get(name) || 0) + 1);
    cards.forEach((card, index) => {
      const printing = card.set ? `${card.set.toUpperCase()} ${card.collector_number} · ${card.finish}` : "";
      const label = counts.get(card.name) > 1 ? `${card.name}, line ${index + 1}${printing ? `, ${printing}` : ""}` : card.name;
      const quantity = el("input", {type: "number", inputmode: "numeric", min: 1, max: 9999, value: card.quantity,
        "aria-label": `Copies of ${label}`, "data-order-card-quantity": index, oninput: () => {card.quantity = quantity.value; invalidate();}});
      cardList.append(el("div", {class: "shop-order-card"}, el("div", {}, el("strong", {text: card.name}),
        el("small", {text: printing || "Choose the ordered printing"}),
        card.notes ? el("small", {text: card.notes}) : null), quantity,
        el("button", {type: "button", class: "btn btn-quiet", text: "Printing…", "aria-label": `Printing of ${label}`,
          "data-order-card-printing": index, onclick: async () => {
            if (!alive() || busyNow) return;
            const picked = await pickPrinting(card.name, {current: {set: card.set, number: card.collector_number, finish: card.finish},
              exact: true, onOpen: picker => shopTrackQueueSheet(picker, view)});
            if (!alive() || !cards.includes(card)) return;
            if (picked?.set) {
              Object.assign(card, {set: picked.set, collector_number: picked.number, finish: picked.finish});
              invalidate(); drawCards();
            }
            cardControl(cards.indexOf(card), "printing")?.focus();
          }}), el("button", {type: "button", class: "btn btn-quiet", text: "Remove", "aria-label": `Remove ${label} from this order`,
          "data-order-card-remove": index, onclick: () => {
            if (!alive() || busyNow || !cards.includes(card)) return;
            const removed = cards.indexOf(card);
            cards.splice(removed, 1); invalidate(); drawCards();
            (cardControl(Math.min(removed, cards.length - 1), "remove") || name).focus();
          }})));
    });
  }

  const tokens = el("details", {class: "shop-order-section"}, el("summary", {text: "Token or reminder singles"}));
  field(tokens, "tokens_csv", "Token card list (CSV)", "textarea", {rows: 4, maxlength: 250000,
    placeholder: "front,back,set,front_collector_number,back_collector_number,finish,quantity,front_details,back_details,notes"});
  tokens.append(el("p", {class: "field-hint", text: "Each row is one physical card: keep its front/back pairing and count physical copies. Leave unknown printings and characteristics blank. Tokens are inspected when the delivery arrives."}));
  field(tokens, "tokens_checks", "Check these tokens on arrival (one per line)", "textarea", {rows: 2, maxlength: 4000});
  form.append(tokens);

  const product = el("details", {class: "shop-order-section"}, el("summary", {text: "A sealed product"}));
  // E6-S29: fill the product's list from MTGJSON (GET /api/precons/product), its expected bonus card
  // in the extras section with an arrival check, so decks count it as on the way.
  const published = el("div", {class: "shop-order-find"});
  const publishedQuery = field(published, "product_find", "Fill from a published list (optional)", "input",
    {type: "search", maxlength: 100, autocomplete: "off", placeholder: "A product or set name"});
  const publishedResults = el("div", {class: "shop-order-published", hidden: true});
  const publishedNote = el("div", {class: "shop-order-published-note", "aria-live": "polite"});
  const publishedStatus = el("p", {class: "field-hint", "aria-live": "polite", hidden: true});
  let filled = null, publishedSeq = 0;
  const reportPublished = words => {publishedStatus.textContent = words; publishedStatus.hidden = !words;};
  published.append(el("button", {type: "button", class: "btn", text: "Find", onclick: () => findPublished()}), publishedStatus);
  publishedQuery.addEventListener("input", () => {
    publishedSeq++; clear(publishedResults); publishedResults.hidden = true; reportPublished("");
  });
  publishedQuery.addEventListener("keydown", event => { if (event.key === "Enter") { event.preventDefault(); findPublished(); } });
  product.append(published, publishedResults, publishedNote,
    el("p", {class: "field-hint", text: "Fills the card list from MTGJSON, with any bonus card the box is expected to hold, so decks count it as on the way."}));
  async function findPublished() {
    if (!alive() || busyNow) return;
    const q = publishedQuery.value.trim(), seq = ++publishedSeq;
    if (!q) return problem("Enter words from the product's name.", publishedQuery);
    reportPublished("");
    error.hidden = true; clear(publishedResults).append(el("p", {class: "field-hint", text: "Looking…"})); publishedResults.hidden = false;
    try {
      const answer = await api(`/api/precons?${new URLSearchParams({q, products: "1"})}`, {wakeHop: false});
      if (!alive() || seq !== publishedSeq) return;
      clear(publishedResults);
      if (!(answer.decks || []).length) publishedResults.append(el("p", {class: "field-hint", text: "MTGJSON lists nothing matching that."}));
      for (const deck of answer.decks || []) publishedResults.append(el("button", {type: "button", class: "btn btn-quiet",
        "data-order-published": deck.file, text: [deck.name, deck.set_name || deck.code.toUpperCase(), deck.type, deck.released].filter(Boolean).join(" · "),
        onclick: event => fillPublished(deck, true, event.currentTarget)}));
      if (answer.more) publishedResults.append(el("p", {class: "field-hint", text: "More match: add words to narrow it."}));
    } catch (failure) {
      if (alive() && seq === publishedSeq) { publishedResults.hidden = true; problem(`MTGJSON's lists couldn't be read: ${failure.message}`); }
    }
  }
  async function fillPublished(deck, bonus, trigger, fromBonus = false) {
    if (!alive() || busyNow) return;
    const listed = inputs.product_csv.value;
    if (fromBonus && listed !== filled?.csv) {
      reportPublished("The product list was edited. Change the bonus card in the CSV, or choose a published list again.");
      return;
    }
    const seq = ++publishedSeq; error.hidden = true;
    reportPublished(`Reading ${deck.name}…`);
    try {
      const params = new URLSearchParams(bonus ? {file: deck.file} : {file: deck.file, bonus: "0"});
      const answer = await api(`/api/precons/product?${params}`, {wakeHop: false});
      if (!alive() || seq !== publishedSeq) return;
      reportPublished("");
      if (busyNow || form.hidden) return;
      if (inputs.product_csv.value !== listed) {
        reportPublished("The product list changed while the published list was loading. Your edits are still here.");
        return;
      }
      const preserveFocus = document.activeElement === trigger;
      const previous = filled || {};
      const replace = (key, value, before) => { if (!inputs[key].value.trim() || inputs[key].value.trim() === before) inputs[key].value = value; };
      replace("product_stem", answer.stem, previous.stem);
      replace("product_name", answer.name, previous.name);
      replace("product_format", answer.format, previous.format);
      inputs.product_csv.value = answer.csv;
      const checks = inputs.product_checks.value.split(/\r?\n/).map(line => line.trim())
        .filter(line => line && !(previous.checks || []).includes(line));
      inputs.product_checks.value = [...checks, ...answer.checks].join("\n");
      // Left out by choice (the tick off): the preview then doesn't offer the bonus card back, while the list is unchanged.
      const csv = inputs.product_csv.value;
      filled = {stem: answer.stem, name: answer.name, format: answer.format, checks: answer.checks, csv,
        withoutBonus: !bonus && (answer.bonus || []).length ? csv : null};
      publishedResults.hidden = true; invalidate();
      clear(publishedNote).append(el("p", {text: `Filled from MTGJSON's ${answer.deck.name}.`}));
      let nextFocus = inputs.product_csv;
      if ((answer.bonus || []).length) {
        const tick = el("input", {type: "checkbox", checked: bonus || null, "data-order-bonus": deck.file,
          onchange: () => {
            const requested = tick.checked;
            tick.checked = bonus;
            fillPublished(deck, requested, tick, true);
          }});
        publishedNote.append(el("label", {class: "shop-order-bonus"}, tick, el("span", {text:
          `Include its bonus card: ${answer.bonus.map(item => `${item.card.count} ${item.words}`).join(", ")}. MTGJSON lists it in every box; confirm it on arrival.`})));
        if (fromBonus) nextFocus = tick;
      }
      const notes = [...(answer.varies || []).map(words => `Only in some editions, not added: ${words}`),
        ...(answer.random || []).map(words => `Random, not added: ${words}`),
        ...(answer.other || []).map(words => `Not a card: ${words}`), ...(answer.left_out || []).map(words => `Not listed: ${words}`)];
      if (notes.length) publishedNote.append(el("ul", {class: "field-hint"}, notes.map(words => el("li", {text: words}))));
      if (preserveFocus) nextFocus.focus();
    } catch (failure) {
      if (alive() && seq === publishedSeq) {
        reportPublished("");
        if (!busyNow && !form.hidden) problem(`That list couldn't be filled: ${failure.message}`);
      }
    }
  }
  const productGrid = el("div", {class: "shop-order-grid"});
  field(productGrid, "product_stem", "Product reference", "input", {type: "text", maxlength: 100, placeholder: "fdc-goblin-horde"});
  field(productGrid, "product_name", "Product name", "input", {type: "text", maxlength: 200});
  field(productGrid, "product_format", "Format (optional)", "input", {type: "text", maxlength: 200, placeholder: "Commander precon (100 cards)"});
  const productStatus = field(productGrid, "product_status", "Status", "select", {},
    [el("option", {value: "ordered", text: "Ordered"}), el("option", {value: "preordered", text: "Preordered"})]);
  productStatus.value = "ordered"; product.append(productGrid);
  field(product, "product_csv", "Product's card list (CSV)", "textarea", {rows: 4, maxlength: 1000000,
    placeholder: "name,set,collector_number,finish,quantity,section,deck"});
  product.append(el("p", {class: "field-hint", text: "Include every playable card and basic land. The optional section and deck columns identify its decks; a card the box holds beyond them (a bonus card) has section extras. Product token cards are recorded after inspection on arrival."}));
  field(product, "product_checks", "Check this product on arrival (one per line)", "textarea", {rows: 2, maxlength: 4000});
  const extraProduct = field(product, "product_extra", "This product contains additional copies of printings already owned", "input", {type: "checkbox"});
  const deliveryNotes = el("details", {class: "shop-order-section"}, el("summary", {text: "Delivery notes"}));
  field(deliveryNotes, "notes", "Notes for this delivery", "input", {type: "text", maxlength: 2000});
  form.append(product, deliveryNotes);

  const queue = el("details", {class: "shop-order-section"},
    el("summary", {text: "Apply this order to the purchase queue"}));
  const queueRows = el("div", {class: "shop-order-queue-rows"});
  queue.append(el("p", {class: "field-hint", text: "Tick only rows this order covers and enter how many copies to take off the queue."}), queueRows);
  const refreshNotice = el("div", {class: "note", role: "status", tabindex: "-1", hidden: true});
  form.append(refreshNotice, queue);
  function drawQueue(rows) {
    // Queue row numbers are positions. Reuse a choice only for the same inventory queue_key.
    const key = card => JSON.stringify([card.name, card.printing, card.set, card.collector_number, card.finish, card.for]);
    const previous = new Map(selections.filter(item => item.checked.checked).map(item => [key(item.card), item]));
    const changes = [];
    selections.length = 0;
    clear(queueRows);
    queue.hidden = !rows.length;
    for (const card of rows) {
      const checked = el("input", {type: "checkbox", "data-order-fulfils": card.queue_row, onchange: invalidate});
      const quantity = el("input", {type: "number", min: 1, max: card.quantity, value: card.quantity,
        "aria-label": `Queued copies of ${card.name} fulfilled`, "data-order-fulfils-quantity": card.queue_row, oninput: invalidate});
      const old = previous.get(key(card));
      if (old) {
        previous.delete(key(card));
        if (old.card.quantity === card.quantity && old.card.state === card.state) {
          checked.checked = true;
          quantity.value = old.quantity.value;
        } else {
          changes.push(`${card.name} · ${card.for || "Purchase queue"} · ${shopPrintingIntent(card)} — ${old.quantity.value} selected before, now ${card.quantity} queued (${SHOPPING_STATES[card.state] || card.state}). Select again if covered.`);
        }
      }
      selections.push({card, checked, quantity});
      queueRows.append(el("div", {class: "shop-order-queue"}, el("label", {}, checked,
        el("span", {}, el("strong", {text: card.name}), el("small", {text: [card.for, shopPrintingIntent(card), `${card.quantity} queued`].filter(Boolean).join(" · ")}))), quantity));
    }
    for (const {card, quantity} of previous.values())
      changes.push(`${card.name} · ${card.for || "Purchase queue"} · ${shopPrintingIntent(card)}: the row for ${quantity.value} selected copies is no longer in the queue.`);
    return changes;
  }
  drawQueue(view.data.to_buy || []);
  drawCards();
  sheet.body.append(form, previewBox, error);
  form.addEventListener("submit", event => {event.preventDefault(); review();});
  sheet.dialog.addEventListener("close", () => {clearTimeout(nameTimer); sequence++;});

  function payload() {
    if (text.value.trim()) throw invalid("Add the pasted cards before previewing the order.", text);
    if (name.value.trim()) throw invalid("Choose a printing and add the card before previewing the order.", name);
    if (!inputs.id.value.trim()) throw invalid("Enter an order reference.", inputs.id);
    for (const [index, card] of cards.entries()) {
      if (!card.set || !card.collector_number) throw invalid(`Choose the ordered printing of ${card.name}.`,
        cardList.querySelector(`[data-order-card-printing="${index}"]`));
      if (!Number.isInteger(Number(card.quantity)) || Number(card.quantity) < 1 || Number(card.quantity) > 9999)
        throw invalid(`Copies of ${card.name} must be a whole number from 1 to 9999.`,
          cardList.querySelector(`[data-order-card-quantity="${index}"]`));
    }
    const lines = key => inputs[key].value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
    const body = {expect: queueRevision, record: {id: inputs.id.value.trim(), seller: inputs.seller.value.trim(),
      ordered_on: inputs.ordered_on.value, notes: inputs.notes.value.trim()}, fulfils: [], extra_copies: []};
    if (cards.length) body.cards = {rows: cards.map(card => ({...card, quantity: Number(card.quantity)})), checks: lines("cards_checks")};
    if (inputs.tokens_csv.value.trim()) body.tokens = {csv: inputs.tokens_csv.value, checks: lines("tokens_checks")};
    if (inputs.product_stem.value.trim() || inputs.product_csv.value.trim() || inputs.product_name.value.trim()) {
      body.product = {stem: inputs.product_stem.value.trim(), status: productStatus.value,
        csv: inputs.product_csv.value, checks: lines("product_checks")};
      if (inputs.product_name.value.trim()) body.product.name = inputs.product_name.value.trim();
      if (inputs.product_format.value.trim()) body.product.format = inputs.product_format.value.trim();
      if (filled && filled.withoutBonus && filled.withoutBonus === inputs.product_csv.value) body.product.skip_bonus = true;
    }
    if (!body.cards && !body.tokens && !body.product) throw invalid("Add cards, token singles or a product to this order.", name);
    if (extraCards.checked && body.cards) body.extra_copies.push("cards");
    if (extraProduct.checked && body.product) body.extra_copies.push(body.product.stem);
    for (const {card, checked, quantity} of selections) if (checked.checked) {
      const copies = Number(quantity.value);
      if (!Number.isInteger(copies) || copies < 1 || copies > card.quantity)
        throw invalid(`Fulfilled copies of ${card.name} must be a whole number from 1 to ${card.quantity}.`, quantity);
      body.fulfils.push({row: card.queue_row, quantity: copies});
    }
    return body;
  }
  function setBusy(value, words = "") {
    busyNow = value; busyWords = words; shopQueueBusy(view, value);
    form.querySelectorAll("input").forEach(input => {input.disabled = value;});
    form.querySelectorAll("textarea").forEach(input => {input.disabled = value;});
    form.querySelectorAll("select").forEach(input => {input.disabled = value;});
    form.querySelectorAll("button").forEach(input => {input.disabled = value;});
    actions();
  }
  async function review() {
    if (!alive() || busyNow || view.busy || view.stale || unconfirmed || recorded || !isAdminProfile()) return;
    if (queueRevision !== view.data.queue_revision) {
      view.stale = true; problem("The queue changed while this order was open. Refresh Shopping to review its current rows.");
      actions(); return;
    }
    let body;
    try {body = payload();} catch (failure) {
      const fold = failure.control?.closest("details");
      if (fold) fold.open = true;
      problem(failure.message, failure.control); return;
    }
    const seq = ++sequence, original = JSON.stringify(body); error.hidden = true; setBusy(true, "Previewing…");
    try {
      const answer = await apiWrite("/api/shopping/order/preview", body);
      if (!alive() || seq !== sequence || original !== JSON.stringify(payload())) return;
      if (typeof answer?.preview !== "string" || !answer.preview || typeof answer.order !== "string" || !answer.order) {
        throw new Error("The preview wasn't returned. Preview the order again.");
      }
      preview = {token: answer.preview, order: answer.order, body: original};
      add(clear(previewBox), [bonusOffer(answer), shopOrderPreview(answer, body)]); previewBox.hidden = false; form.hidden = true;
      previewBox.scrollIntoView({block: "start"});
      previewBox.querySelector(".shop-order-confirm")?.querySelector("h3")?.focus({preventScroll: true});
    } catch (failure) {
      if (alive()) {
        if (failure.status === 409) view.stale = true;
        problem(`The order couldn't be previewed: ${failure.message}`, error);
      }
    } finally {if (alive()) setBusy(false); else shopQueueBusy(view, false);}
  }
  /** E6-S29: a product list holding a published deck without its expected bonus card. The server
   * gives the list with it added (extras section) and its arrival check; Add it puts them in the form. */
  function bonusOffer(answer) {
    const missing = answer.bonus_missing;
    if (!missing || !(missing.cards || []).length || typeof missing.csv !== "string") return null;
    return el("div", {class: "note note-warn shop-order-bonus-missing", "data-order-bonus-missing": ""},
      el("p", {text: `This product is expected to come with ${missing.cards.length === 1 ? "a bonus card" : "bonus cards"} its list doesn't have: ${missing.cards.join("; ")}. Without it, decks count it as missing and it isn't added when the product arrives.`}),
      el("button", {type: "button", class: "btn", text: missing.cards.length === 1 ? "Add it to the list" : "Add them to the list", onclick: () => {
        if (!alive() || busyNow) return;
        inputs.product_csv.value = missing.csv;
        const checks = inputs.product_checks.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
        inputs.product_checks.value = [...checks, ...(missing.checks || []).filter(check => !checks.includes(check))].join("\n");
        invalidate(); error.hidden = true; product.open = true; inputs.product_csv.focus();
      }}));
  }
  async function refreshQueue(button) {
    const checking = unconfirmed;
    const mayRefresh = () => alive() && (view.stale || checking === unconfirmed && Boolean(checking)) &&
      isAdminProfile() && seesHomeInventory(state.may) && mayDo("orders");
    if (!mayRefresh() || busyNow || !button.isConnected) return;
    invalidate(); setBusy(true, "Refreshing…");
    try {
      const fresh = await api("/api/shopping", {wakeHop: false});
      if (!mayRefresh()) return;
      if (fresh?.inventory_stale || !fresh?.queue_revision || !Array.isArray(fresh.to_buy) || (checking && !Array.isArray(fresh.orders))) {
        throw new Error("The current shopping records are unavailable.");
      }
      if (checking && fresh.orders.some(order => order.id === checking)) {
        invalidateLibrary();
        unconfirmed = ""; recorded = checking;
        problem(`An order with reference ${recorded} is already recorded. Review its delivery details before making another order.`, error);
        return;
      }
      unconfirmed = "";
      const freshView = drawShopping(fresh);
      const changes = drawQueue(fresh.to_buy);
      view.root.remove();
      view = freshView;
      sheet.queueView = view;
      queueRevision = fresh.queue_revision;
      error.hidden = true;
      refreshNotice.hidden = false;
      const details = changes.length ? "Order details kept. Review these changed queue allocations before previewing again."
        : "Order details and queue selections kept. Preview the order again before saving.";
      refreshNotice.textContent = checking ? `The saved orders have no current record for ${checking}. ${details}` : details;
      if (changes.length) {
        queue.open = !queue.hidden;
        refreshNotice.append(el("ul", {}, changes.map(words => el("li", {text: words}))));
      }
      refreshNotice.focus();
    } catch (failure) {
      if (alive()) problem(`Shopping couldn't be refreshed: ${failure.message}`, error);
    } finally {if (alive()) setBusy(false); else shopQueueBusy(view, false);}
  }

  function leaveOrderSheet(hash = "") {
    // When moving to another page, reuse the form's temporary history entry.
    const replaceForm = hash && sheet.entry && history.state?.sheet === sheet.entry.token;
    if (replaceForm) sheet.entry.fromHistory = true;
    preview = null; sheet.close();
    if (!hash) route();
    else if (replaceForm) location.replace(hash);
    else location.hash = hash;
  }

  async function save() {
    if (!alive() || busyNow || view.busy || view.stale || !preview || !isAdminProfile()) return;
    try {
      if (preview.body !== JSON.stringify(payload())) {invalidate(); problem("The order changed. Preview it again before saving.", error); return;}
    } catch (failure) {invalidate(); problem(failure.message); return;}
    const {token, order} = preview; error.hidden = true; setBusy(true, "Saving…");
    sheet.beforeDismiss = () => false;
    sheet.dialog.querySelector(".sheet-close").disabled = true;
    try {
      const answer = await apiWrite("/api/shopping/order/apply", {preview: token});
      if (answer?.saved !== true || answer.order !== order) throw new ApiError(0, "The save reply could not be verified.");
      invalidateLibrary();
      if (!alive()) return;
      const onOrders = parseHash().params.get("view") === "orders";
      leaveOrderSheet(onOrders ? "" : "#/shopping?view=orders");
      toast("Order recorded under On the way.");
    } catch (failure) {
      if (alive()) {
        invalidate();
        const status = failure.status;
        const uncertain = status === 0 || status >= 500 || (status >= 200 && status < 300);
        if (uncertain) unconfirmed = order;
        if (status === 409) view.stale = true;
        problem(uncertain ? "The order save could not be confirmed. Check the saved orders before trying again."
          : `The order couldn't be saved: ${failure.message}. ${view.stale ? "Refresh Shopping to review the current queue." : "Preview it again before saving."}`, error);
      }
    } finally {
      sheet.beforeDismiss = null;
      sheet.dialog.querySelector(".sheet-close").disabled = false;
      if (alive()) setBusy(false); else shopQueueBusy(view, false);
    }
  }
  actions(); sheet.heading.focus();
  return sheet;
}

/** Display the printing and both faces from the operation the server just previewed. */
function shopOrderContentsPreview(title, component, rows, tokens = false) {
  const section = el("section", {class: "shop-order-content-preview"}, el("h4", {text: title}));
  if (component.format) section.append(el("p", {class: "sub", text: component.format}));
  if (rows?.length) {
    const line = row => {
      const name = tokens ? [row.front, row.back].filter(Boolean).join(" // ") : row.name;
      const numbers = tokens
        ? [row.front_collector_number && `front #${row.front_collector_number}`, row.back_collector_number && `back #${row.back_collector_number}`]
        : [row.collector_number && `#${row.collector_number}`];
      const printing = [row.set?.toUpperCase(), ...numbers].filter(Boolean).join(" ") || "Printing not recorded";
      const details = tokens
        ? [row.front_details && `Front: ${row.front_details}`, row.back_details && `Back: ${row.back_details}`]
        : [row.deck, row.section, row.condition, row.language, row.rarity,
           row.in_play_boosters && `In Play Boosters: ${row.in_play_boosters}`];
      return el("li", {}, el("strong", {text: `${row.quantity} × ${name}`}),
        el("span", {class: "sub", text: [printing, row.finish, ...details, row.notes].filter(Boolean).join(" · ")}));
    };
    section.append(el("ul", {class: "shop-order-contents-list"}, rows.slice(0, 3).map(line)));
    if (rows.length > 3) section.append(el("details", {},
      el("summary", {text: `Show ${plural(rows.length - 3, "more row")}`}),
      el("ul", {class: "shop-order-contents-list"}, rows.slice(3).map(line))));
  }
  if (component.csv) section.append(el("details", {open: !rows?.length}, el("summary", {text: "Original CSV"}),
    el("pre", {class: "shop-order-csv", text: component.csv})));
  return section;
}

/** All effects are reviewable before Save: delivery checks and queue reductions. */
function shopOrderPreview(answer, body) {
  const box = el("div", {class: "shop-order-confirm"}, el("h3", {tabindex: "-1", text: "Confirm this order"}), el("p", {text: answer.summary || "Record this order as on the way."}));
  box.append(el("p", {text: [body.record.id, body.record.seller,
    body.record.ordered_on ? `Ordered ${shopDay(body.record.ordered_on)}` : "Order date not recorded"].filter(Boolean).join(" · ")}));
  if (body.record.notes) box.append(el("p", {text: body.record.notes}));
  if (answer.warnings?.length) box.append(el("ul", {class: "note note-warn"}, answer.warnings.map(warning => el("li", {text: warning}))));
  if (answer.watchlist_reduced?.length) box.append(el("h4", {text: "Purchase queue reductions"}),
    el("ul", {}, answer.watchlist_reduced.map(row => el("li", {text: `${row.name}${row.for ? ` · ${row.for}` : ""}: ${row.quantity} ordered, ${row.left} left queued`}))));
  if (body.cards) box.append(shopOrderContentsPreview("Ordered cards", body.cards, body.cards.rows));
  if (body.tokens) box.append(shopOrderContentsPreview("Token singles", body.tokens, answer.component_rows?.tokens, true));
  if (body.product) box.append(shopOrderContentsPreview(`${body.product.name || body.product.stem} · ${body.product.status}`,
    body.product, answer.component_rows?.product));
  if (body.extra_copies.length) box.append(el("p", {text: `Confirmed additional copies of owned printings: ${body.extra_copies.join(", ")}.`}));
  if (answer.changes && answer.changes.length) box.append(el("ul", {}, answer.changes.map(change => el("li", {text: change}))));
  const checks = (answer.checks || []).flatMap(part => (part.checks || []).map(check => `${part.component}: ${check}`));
  if (checks.length) box.append(el("h4", {text: "Checks on arrival"}), el("ul", {}, checks.map(check => el("li", {text: check}))));
  box.append(el("p", {class: "field-hint", text: "Saving records the order and its queue reductions together. Its cards stay on the way until you receive the delivery."}));
  return box;
}
