/* The Tokens page's "Scan token cards…" (E7-S32): photograph one token card at a time with the phone's camera (the
 * file input's capture), shrink the photo as the Collection page's Scan cards does (collection-scan.js colScanShrink)
 * and send it to POST /api/tokens/scan, which reads it on the PC and answers the token, emblem or reminder faces it
 * may be (nothing is written, no photo kept). A face read with a printing that has it, or a face read alone, goes
 * straight onto the pending list; otherwise the visitor picks one, or types the token's name (checked against
 * Scryfall's face names, the GET's face_names). Each pending card has its front (a face name), a back that stays
 * blank, "not recorded", until it's chosen or typed (never inferred: a double-faced printing's other face is only
 * offered as a button), "Single-sided (checked)" for a blank back, its copies, and a printing only when the photo read
 * one or one is chosen from those offered ("Not recorded" otherwise). Details and finish are never asked: they stay
 * blank. Cards that are the same front, back and printing join. "Review" shows the list; "Add" sends it to
 * POST /api/tokens/scan/add as one change, each row kept apart from any row already naming that card (the page never
 * merges rows). A list changed since keeps the pending cards and asks to add them again to the list as it is now.
 * Only where the visitor may change the tokens (view.canEdit), and every answer is checked against the page that
 * asked (tokensActive). When the view says this server can't read photos (scan.available false, collection-scan.js
 * scanAvailable), the sheet says so and offers only the typed name. */
"use strict";

const TOK_SCAN_CHOICES = 8;             // printing choices shown before expanding the list
const TOK_SCAN_MAX = 50;                // rows added at once (the server's token_ops.MAX_BATCH)
const TOK_SCAN_MAX_COPIES = 9999;         // physical copies on one token row
const TOK_SCAN_OFF = "Photos can't be read on this server, so type each token's name instead.";

/** Open the sheet over the Tokens page's view (where the visitor may change its tokens). Returns its context, or null. */
function openTokenScan(view, pending = []) {
  if (!tokensActive(view) || view.busy || !view.canEdit) return null;
  const sheet = colOpenSheet(view.space === HOME_SPACE ? "Scan token cards" : `Scan token cards into ${spaceName(view.space)}'s tokens`,
    { wide: true, onClose: () => {
      forgetSetPhoto(); document.removeEventListener("visibilitychange", forgetHidden);
      window.removeEventListener("pagehide", forgetSetPhoto); ctx.readAbort?.abort();
    } });
  const id = (key) => `tok-scan-${key}-${sheet.heading.id}`;
  const ctx = { view, sheet, owner: state.profile, pending: tokScanCopy(pending), busy: false, seq: 0, last: null, reviewing: false,
    names: (view.data && view.data.face_names) || [], reads: scanAvailable(view.data) };
  function forgetSetPhoto() {
    ctx.photoRead = null;
    ctx.result?.querySelector(".scan-set-lookup")?.remove();
  }
  function forgetHidden() { if (document.hidden) forgetSetPhoto(); }
  document.addEventListener("visibilitychange", forgetHidden);
  window.addEventListener("pagehide", forgetSetPhoto);
  guardScanBatch(sheet, () => tokScanHere(ctx), () => scanBatchDescription(ctx.pending, "token card"),
    () => ctx.reviewing && ctx.busy, () => (ctx.reviewing ? "Return to review" : "Keep scanning"));
  ctx.input = el("input", { id: id("photo"), type: "file", accept: "image/*", capture: "environment", class: "col-file col-scan-photo" });
  ctx.input.addEventListener("change", () => {
    const file = ctx.input.files && ctx.input.files[0];
    if (file) scanTokenPhoto(ctx, file);
  });
  ctx.listId = id("names");
  const datalist = el("datalist", { id: ctx.listId }, ctx.names.map((name) => el("option", { value: name })));
  ctx.name = el("input", { id: id("name"), type: "text", list: ctx.listId, autocomplete: "off", spellcheck: "false",
    autocapitalize: "words", placeholder: "e.g. Treasure" });
  ctx.name.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); addTypedToken(ctx); }
  });
  ctx.message = el("div", { class: "tok-sheet-message", role: "status", "aria-live": "polite" });
  ctx.result = el("div", { class: "col-scan-result" });
  ctx.list = el("ul", { class: "col-scan-list tok-scan-pending" });
  ctx.picking = el("div", { class: "tokens-scan" },
    ctx.reads ? el("p", { text: "Photograph one token card at a time, filling the frame with it. Each photo is read on the PC and "
      + "never kept. Nothing is added until you review the list." })
      : el("p", { class: "box box-warn tok-scan-off", text: TOK_SCAN_OFF }),
    ctx.reads ? el("label", { class: "field col-file-field tok-scan-photo-field", for: ctx.input.id },
      el("span", { text: "Take a photo of a token card" }), ctx.input) : null,
    ctx.result, scanSetLookupControl({space: view.space, mode: "token", label: "Identify a set without adding a token",
      current: () => tokScanEditing(ctx) && !document.hidden}),
    el("div", { class: "col-scan-typed" },
      el("label", { class: "field", for: ctx.name.id }, el("span", { text: ctx.reads ? "Or type a token's name" : "Type a token's name" }), ctx.name),
      el("button", { type: "button", class: "btn", text: "Add it", onclick: () => addTypedToken(ctx) })),
    el("h3", { text: "To add" }), ctx.list);
  ctx.review = el("div", { hidden: true });
  sheet.body.append(datalist, ctx.message, ctx.picking, ctx.review);
  drawTokenScanPending(ctx);
  return ctx;
}

function tokScanSay(ctx, kind, text) {
  clear(ctx.message);
  if (text) ctx.message.append(el("p", { class: `box box-${kind}`, role: kind === "info" ? null : "alert", text }));
}

function tokScanHere(ctx, seq) {
  return !ctx.sheet.closed && ctx.sheet.dialog.getAttribute("open") !== null &&
    state.profile === ctx.owner && ctx.view.canEdit && tokensActive(ctx.view) && (seq === undefined || seq === ctx.seq);
}

function tokScanEditing(ctx, control = null) {
  return !ctx.busy && !ctx.reviewing && !ctx.sheet.body.hidden && tokScanHere(ctx) && (!control || ctx.list.contains(control));
}

/** Send one photo and show what it was read as. */
async function scanTokenPhoto(ctx, file) {
  if (!ctx.reads || !tokScanEditing(ctx)) return;
  const seq = ++ctx.seq;
  const fromPhoto = document.activeElement === ctx.input;
  ctx.busy = true;
  const read = ctx.readAbort = new AbortController();
  const review = ctx.sheet.foot.querySelector('[data-action="review"]');
  if (review) review.disabled = true;
  ctx.picking.setAttribute("inert", "");
  ctx.input.disabled = true;
  ctx.last = null;
  ctx.photoRead = document.hidden ? null : read;
  clear(ctx.result);
  clear(ctx.message).append(loadingBox("Reading the token card…"));
  try {
    const photo = await colScanShrink(file);
    if (!tokScanHere(ctx, seq)) return;
    const answer = await apiWrite("/api/tokens/scan", tokBody(ctx.view, { photo }), "POST", { signal: read.signal });
    if (!tokScanHere(ctx, seq)) return;
    if (answer?.ok !== true || answer.space !== ctx.view.space || !Array.isArray(answer.proposals) ||
        answer.proposals.some(p => !p || typeof p.front !== "string" || !p.front || typeof p.set !== "string" ||
          typeof p.collector_number !== "string" || !Array.isArray(p.faces) ||
          p.faces.some(face => typeof face !== "string"))) {
      throw new Error("The token photo could not be read. Try another photo or type its name.");
    }
    drawTokenScanResult(ctx, answer);
    if (ctx.photoRead === read && !document.hidden) {
      ctx.result.append(scanSetLookupControl({space: ctx.view.space, mode: "token", photo: () => photo,
        label: "Identify the set in this photo",
        current: () => tokScanHere(ctx, seq) && tokScanEditing(ctx) && !document.hidden}));
    }
  } catch (error) {
    if (tokScanHere(ctx, seq)) tokScanSay(ctx, "crit", error.message);
  } finally {
    if (ctx.photoRead === read) ctx.photoRead = null;
    if (ctx.readAbort === read) ctx.readAbort = null;
    if (seq === ctx.seq) {
      ctx.busy = false;
      ctx.input.disabled = false;
      ctx.input.value = "";
      ctx.picking.removeAttribute("inert");
      if (review?.isConnected && tokScanHere(ctx, seq)) drawTokenScanFoot(ctx);
    }
    if (fromPhoto && tokScanHere(ctx, seq) && !ctx.sheet.body.hidden &&
        (!document.activeElement || document.activeElement === document.body || document.activeElement === ctx.input)) {
      (ctx.result.querySelector(".col-scan-pick") || ctx.input).focus();
    }
  }
}

/** "Fish (TBLB 7)", or "Treasure (printing not read)". */
function tokScanLabel(p) {
  return p.set ? `${p.front} (${String(p.set).toUpperCase()} ${p.collector_number})` : `${p.front} (printing not read)`;
}

/** One answer: a face read with a printing that has it, or read alone, is added (the others offered instead); else the
 * choices to pick from (a printing whose faces aren't the name read, or reprints of the face sharing the number). */
function drawTokenScanResult(ctx, answer) {
  const proposals = answer.proposals || [];
  clear(ctx.result);
  if (!proposals.length) {
    tokScanSay(ctx, "warn", answer.message || "The token card couldn't be read.");
    ctx.result.append(el("p", { class: "sub", text: "Type its name below, or take the photo again closer and sharper." }));
    ctx.name.focus();
    return;
  }
  const [first, second] = proposals;
  const sure = first.how === "name and number" ? second?.how !== "name and number" : first.how === "name" && !second;
  ctx.last = sure ? addScanToken(ctx, first, proposals) : null;
  tokScanSay(ctx, sure ? "info" : "warn", sure ? `Added ${tokScanLabel(first)} to the batch.` : answer.message);
  const others = sure ? proposals.slice(1) : proposals;
  if (!others.length) return;
  const seq = ctx.seq;
  const choices = rows => el("div", { class: "col-scan-choices", role: "group", "aria-label": "Token cards" }, rows.map(p =>
      el("button", { type: "button", class: "btn btn-quiet col-scan-pick", onclick: event => {
        if (!tokScanEditing(ctx) || !tokScanHere(ctx, seq) || !ctx.result.contains(event.currentTarget)) return;
        if (sure && ctx.last) takeScanToken(ctx, ctx.last);
        ctx.last = addScanToken(ctx, p, proposals);
        clear(ctx.result);
        tokScanSay(ctx, "info", `Added ${tokScanLabel(p)} to the batch.`);
        ctx.name.focus();
      } }, tokScanLabel(p))));
  ctx.result.append(el("p", { class: "sub", text: sure ? "Not that one? Choose instead:" : "Choose which this card is:" }),
    choices(others.slice(0, TOK_SCAN_CHOICES)));
  if (others.length > TOK_SCAN_CHOICES) ctx.result.append(otherScanPrintings(() => choices(others.slice(TOK_SCAN_CHOICES))));
}

/** The exact face name typed (any case or accents), or null; any name when the face names aren't to hand. */
function tokScanName(ctx, typed) {
  const text = String(typed || "").trim();
  if (!text) return null;
  if (!ctx.names.length) return text;
  const found = ctx.names.find((name) => tokFold(name) === tokFold(text));
  return found ? found.split(" // ")[0] : null;
}

/** "'Tresure' isn't a token, emblem or reminder name. Did you mean Treasure?" */
function tokScanUnknown(ctx, typed) {
  const hint = tokSuggest(typed, ctx.names);
  return `"${String(typed).trim()}" isn't a token, emblem or reminder name.${hint ? ` Did you mean ${hint}?` : ""}`;
}

/** A typed name: checked against the face names and added with no printing. */
function addTypedToken(ctx) {
  const typed = ctx.name.value.trim();
  if (!tokScanEditing(ctx) || !typed) return;
  const front = tokScanName(ctx, typed);
  if (!front) { tokScanSay(ctx, "warn", tokScanUnknown(ctx, typed)); return; }
  ctx.seq++;          // an answer still on its way doesn't replace this
  clear(ctx.result);
  ctx.last = addScanToken(ctx, { front, faces: [front], set: "", collector_number: "", set_name: "" });
  tokScanSay(ctx, "info", `Added ${front} to the batch.`);
  ctx.name.value = "";
  ctx.name.focus();
}

/** Pending cards copied, each with its own printing choices. */
function tokScanCopy(pending) {
  return pending.map((card) => ({ ...card, faces: [...(card.faces || [])], choices: (card.choices || []).map((c) => ({ ...c, faces: [...c.faces] })) }));
}

/** Add printings to a pending card's choices, each once: only printings with its front face. */
function tokScanAddChoices(card, printings) {
  for (const p of printings || []) {
    if (!p || !p.set || !(p.faces || []).some((f) => tokFold(f) === tokFold(card.front))) continue;
    const existing = card.choices.find((c) => c.set === p.set && c.collector_number === p.collector_number);
    if (existing) {
      if (p.img_small && !existing.img_small) existing.img_small = p.img_small;
      continue;
    }
    card.choices.push({ set: p.set, collector_number: p.collector_number, set_name: p.set_name || "", faces: [...p.faces],
      ...(p.img_small ? { img_small: p.img_small } : {}) });
  }
}

/** Another pending card of the same front, back and printing, if any: the server's same card (its single-sided tick
 * only goes in the row's notes, so it doesn't make another). */
function tokScanSame(ctx, card) {
  return ctx.pending.find((c) => c !== card && c.front === card.front && c.back === card.back && c.set === card.set
    && c.collector_number === card.collector_number) || null;
}

/** Join a card's copies to the same one listed: single-sided stays ticked only when both were (every copy checked). */
function tokScanMerge(same, card) {
  same.quantity += card.quantity;
  same.single = Boolean(same.single) && Boolean(card.single);
  if (card.img_small && !same.img_small) same.img_small = card.img_small;
  tokScanAddChoices(same, card.choices);
}

/** Put a token card on the pending list (one more copy when it's there), its back blank and not single-sided. */
function addScanToken(ctx, p, choices = [p]) {
  const card = { front: p.front, back: "", single: false, set: p.set || "", collector_number: p.set ? p.collector_number : "",
    faces: p.set ? [...p.faces] : [], ...(p.img_small ? { img_small: p.img_small } : {}), quantity: 1, choices: [] };
  tokScanAddChoices(card, [p, ...choices]);
  const same = tokScanSame(ctx, card);
  if (same) {
    tokScanMerge(same, card);
    drawTokenScanPending(ctx);
    return same;
  }
  ctx.pending.push(card);
  drawTokenScanPending(ctx);
  return card;
}

/** After a change to a pending card, join it to the same one already listed; the list is drawn again either way. */
function tokScanJoin(ctx, card, field, control) {
  const focused = document.activeElement === control;
  if (ctx.last === card) {
    ctx.last = null;
    clear(ctx.result);
  }
  const same = tokScanSame(ctx, card);
  if (same) {
    tokScanMerge(same, card);
    ctx.pending.splice(ctx.pending.indexOf(card), 1);
    if (ctx.last === same) {
      ctx.last = null;
      clear(ctx.result);
    }
  }
  drawTokenScanPending(ctx);
  if (focused) tokScanFocusEditor(ctx, same || card, field);
}

function tokScanFocusEditor(ctx, card, field) {
  const row = ctx.editors.get(card);
  (row?.querySelector(`[data-token-scan-editor="${field}"]`) ||
    row?.querySelector('[data-token-scan-editor="back"]') || ctx.name).focus();
}

function takeScanToken(ctx, card) {
  if (card.quantity > 1) card.quantity -= 1;
  else ctx.pending.splice(ctx.pending.indexOf(card), 1);
  drawTokenScanPending(ctx);
}

/** What stops a pending card being added, or null: a name that isn't a face, or a printing without its front. */
function tokScanProblem(ctx, card) {
  if (!Number.isSafeInteger(card.quantity) || card.quantity < 1 || card.quantity > TOK_SCAN_MAX_COPIES) {
    return `Each line needs a whole number from 1 to ${num(TOK_SCAN_MAX_COPIES)}. Add a larger count in separate batches.`;
  }
  if (!tokScanName(ctx, card.front)) return tokScanUnknown(ctx, card.front);
  if (card.back && !tokScanName(ctx, card.back)) return tokScanUnknown(ctx, card.back);
  if (card.set && card.faces.length && !card.faces.some((f) => tokFold(f) === tokFold(card.front))) {
    return `${String(card.set).toUpperCase()} ${card.collector_number} is ${card.faces.join(" / ")}, not ${card.front}.`;
  }
  return null;
}

/** A pending card's printing: "Not recorded", or one of the printings offered for its front. */
function tokScanPrinting(ctx, card, identity) {
  const at = card.set ? String(card.choices.findIndex((c) => c.set === card.set && c.collector_number === card.collector_number)) : "";
  const select = el("select", { "aria-label": `Printing of ${identity}`, "data-token-scan-editor": "printing", onchange: () => {
    if (!tokScanEditing(ctx, select)) { select.value = at; return; }
    const c = card.choices[parseInt(select.value, 10)];
    card.set = c ? c.set : "";
    card.collector_number = c ? c.collector_number : "";
    card.faces = c ? [...c.faces] : [];
    card.img_small = c?.img_small || "";
    if (tokScanOtherFace(card)) card.single = false;
    tokScanJoin(ctx, card, "printing", select);
  } }, el("option", { value: "", text: "Printing not recorded" }),
  card.choices.map((c, i) => el("option", { value: String(i),
    text: [`${String(c.set).toUpperCase()} ${c.collector_number}`, c.set_name && c.set_name.toUpperCase() !== String(c.set).toUpperCase()
      ? c.set_name : null].filter(Boolean).join(" · ") })));
  select.value = at === "-1" ? "" : at;
  return select;
}

/** Remove the imaged face by position. Some physical cards repeat its name on the reverse. */
function tokScanOtherFace(card) {
  const front = card.faces.findIndex(face => tokFold(face) === tokFold(card.front));
  return front < 0 ? null : card.faces.find((_face, index) => index !== front) || null;
}

/** A pending card's back: blank (not recorded) unless typed, or chosen from its printing's other face. */
function tokScanBack(ctx, card, identity) {
  const input = el("input", { type: "text", list: ctx.listId, autocomplete: "off", spellcheck: "false", value: card.back,
    placeholder: "Back: not recorded", "aria-label": `Back of ${identity}`, "data-token-scan-editor": "back", onchange: () => {
      if (!tokScanEditing(ctx, input)) return;
      const typed = input.value.trim();
      card.back = typed ? (tokScanName(ctx, typed) || typed) : "";
      if (card.back) card.single = false;
      tokScanJoin(ctx, card, "back", input);
    } });
  const other = tokScanOtherFace(card);
  const single = el("input", { type: "checkbox", "aria-label": `${identity} is single-sided (checked)`,
    "data-token-scan-editor": "single", onchange: () => {
    if (!tokScanEditing(ctx, single)) return;
    card.single = single.checked;
    tokScanJoin(ctx, card, "single", single);
  } });
  single.checked = Boolean(card.single);
  return [input,
    other && !card.back ? el("button", { type: "button", class: "btn btn-quiet", text: `Back: ${other}`, "aria-label": `Back of ${identity} is ${other}`,
      onclick: event => {
        if (!tokScanEditing(ctx, event.currentTarget)) return;
        card.back = other; card.single = false;
        tokScanJoin(ctx, card, "back", event.currentTarget);
      } }) : null,
    card.back || other ? null : el("label", { class: "tok-scan-single" }, single, " Single-sided (checked)")];
}

/** The pending list, each card with its front, back, printing and copies, then the sheet's Review. */
function drawTokenScanPending(ctx) {
  clear(ctx.list);
  ctx.editors = new Map();
  const fronts = new Map();
  for (const card of ctx.pending) fronts.set(card.front, (fronts.get(card.front) || 0) + 1);
  ctx.pending.forEach((card) => {
    const identity = fronts.get(card.front) === 1 ? card.front : `${tokScanLabel(card)}, ${card.back ? `back ${card.back}` : "back unrecorded"}`;
    const qty = el("input", { type: "number", class: "col-qty-input", inputmode: "numeric", min: 1, max: TOK_SCAN_MAX_COPIES, step: 1,
      value: String(card.quantity), "aria-label": `Copies of ${identity}`, "data-token-scan-editor": "copies",
      onchange: () => {
        if (!tokScanEditing(ctx, qty)) return;
        card.quantity = Number(qty.value);
        tokScanJoin(ctx, card, "copies", qty);
      } });
    const problem = tokScanProblem(ctx, card);
    const offered = card.set ? card.choices.find((c) => c.set === card.set && c.collector_number === card.collector_number) : null;
    const remove = el("button", { type: "button", class: "btn btn-quiet", text: "Remove", "aria-label": `Remove ${identity} from the list`,
      "data-token-scan-editor": "remove", onclick: event => {
        if (!tokScanEditing(ctx, event.currentTarget)) return;
        const index = ctx.pending.indexOf(card), focused = document.activeElement === event.currentTarget;
        ctx.pending.splice(index, 1);
        if (ctx.last === card) { ctx.last = null; clear(ctx.result); }
        drawTokenScanPending(ctx);
        if (focused) tokScanFocusEditor(ctx, ctx.pending[Math.min(index, ctx.pending.length - 1)], "remove");
      } });
    const row = el("li", { class: "col-scan-line col-scan-batch-item" },
      colScanBatchThumb(card, offered, true),
      el("div", { class: "col-scan-batch-main" },
        el("div", { class: "col-scan-batch-head" }, el("span", { class: "col-scan-what", text: tokScanLabel(card) })),
        el("div", { class: "col-scan-batch-controls" },
          tokScanPrinting(ctx, card, identity), ...tokScanBack(ctx, card, identity), qty, remove),
        problem ? el("p", { class: "box box-warn", role: "alert", text: problem }) : null));
    ctx.editors.set(card, row);
    ctx.list.append(row);
  });
  if (!ctx.pending.length) ctx.list.append(el("li", { class: "sub", text: "Nothing yet." }));
  if (ctx.pending.length > TOK_SCAN_MAX) {
    ctx.list.append(el("li", { class: "box box-warn", role: "alert",
      text: `At most ${TOK_SCAN_MAX} lines can be added at once: remove some, and add them afterwards.` }));
  }
  drawTokenScanFoot(ctx);
}

function drawTokenScanFoot(ctx) {
  const cards = ctx.pending.reduce((n, c) => n + c.quantity, 0);
  const blocked = ctx.pending.some((card) => tokScanProblem(ctx, card)) || ctx.pending.length > TOK_SCAN_MAX;
  const review = ctx.sheet.foot.querySelector('[data-action="review"]');
  const label = `Review ${plural(cards, "token card")}`;
  if (review && cards) {
    // A quantity change can arrive on blur before the click on Review.
    review.textContent = label;
    review.disabled = blocked;
    return;
  }
  sheetActions(ctx.sheet, [{ text: "Cancel", value: "cancel", onclick: () => ctx.sheet.dismiss() },
    cards ? { text: label, kind: "primary", value: "review", disabled: blocked,
      onclick: () => reviewTokenScan(ctx) } : null]);
}

/** The rows POST /api/tokens/scan/add takes: a printing's number for the back only when the back is its other face. */
function tokScanRows(ctx) {
  return ctx.pending.map((card) => {
    const front = tokScanName(ctx, card.front), back = card.back ? tokScanName(ctx, card.back) : "";
    const backOnPrinting = back && card.set && tokFold(tokScanOtherFace(card)) === tokFold(back);
    return { front, back, set: card.set, front_collector_number: card.set ? card.collector_number : "",
      back_collector_number: backOnPrinting ? card.collector_number : "", quantity: card.quantity, single_sided: !back && Boolean(card.single) };
  });
}

/** Review: the cards as they'll be added, and which are already listed (each is kept as a row of its own). */
function reviewTokenScan(ctx, note = null) {
  if (ctx.busy || ctx.unconfirmed || ctx.sheet.body.hidden || !tokScanHere(ctx) || !ctx.pending.length) return;
  if (ctx.pending.length > TOK_SCAN_MAX || ctx.pending.some((card) => tokScanProblem(ctx, card))) return;
  ctx.result.querySelector(".scan-set-lookup")?.remove();
  ctx.reviewing = true;
  ctx.picking.hidden = true;
  ctx.review.hidden = false;
  const listed = (ctx.view.data && ctx.view.data.rows) || [];
  const rows = tokScanRows(ctx);
  const copies = rows.reduce((n, row) => n + row.quantity, 0);
  ctx.reviewed = { sha256: ctx.view.data.sha256, rows, copies };
  clear(ctx.review).append(
    el("p", { text: `These ${plural(copies, "token card")} are added as one change. `
      + "Details and finish aren't recorded; a blank back stays to check unless you ticked it single-sided." }),
    el("ul", { class: "col-scan-list" }, rows.map((r) => {
      const same = listed.some((row) => tokFold(row.front) === tokFold(r.front) && tokFold(row.back) === tokFold(r.back));
      return el("li", {}, `${r.back ? `${r.front} / ${r.back}` : r.front} ×${r.quantity}`,
        r.set ? ` (${r.set.toUpperCase()} ${r.front_collector_number})` : "",
        r.single_sided ? " · single-sided" : "",
        same ? el("span", { class: "sub", text: " · already listed: added as a row of its own" }) : null);
    })));
  if (note) tokScanSay(ctx, "warn", note);
  else clear(ctx.message);
  sheetActions(ctx.sheet, [{ text: "Back to the list", value: "back", onclick: () => backToTokenScan(ctx) },
    { text: `Add ${plural(copies, "token card")}`, kind: "primary", value: "add",
      onclick: () => addTokenScan(ctx) }]);
  ctx.sheet.foot.querySelector('[data-action="add"]').focus();
}

function backToTokenScan(ctx) {
  if (ctx.busy || ctx.unconfirmed || ctx.sheet.body.hidden || !tokScanHere(ctx)) return;
  ctx.reviewed = null;
  ctx.reviewing = false;
  ctx.review.hidden = true;
  ctx.picking.hidden = false;
  clear(ctx.message);
  drawTokenScanPending(ctx);
  ctx.name.focus();
}

function tokScanCurrentList(ctx, data) {
  return data?.space === ctx.view.space && !data.inventory_stale && Array.isArray(data.rows) &&
    (data.sha256 === null || typeof data.sha256 === "string" && data.sha256.length > 0);
}

function tokScanWriteBusy(ctx, busy) {
  ctx.busy = busy;
  if (state.profile === ctx.owner && tokensActive(ctx.view)) setTokensBusy(ctx.view, busy);
  ctx.sheet.dialog.setAttribute("aria-busy", String(busy));
  for (const button of ctx.sheet.foot.querySelectorAll("button")) button.disabled = busy;
}

/** Add exactly the token rows and version shown in the review. */
async function addTokenScan(ctx) {
  if (ctx.busy || ctx.unconfirmed || ctx.sheet.body.hidden || !ctx.reviewed || !tokScanHere(ctx)) return;
  const view = ctx.view, seq = ++ctx.seq;
  const reviewed = ctx.reviewed;
  tokScanWriteBusy(ctx, true);
  clear(ctx.message).append(loadingBox("Adding the token cards…"));
  let answer;
  try {
    answer = await apiWrite("/api/tokens/scan/add", tokBody(view, { sha256: reviewed.sha256, rows: reviewed.rows }));
  } catch (error) {
    if (!tokScanHere(ctx, seq)) return;
    if (error.status === 409 && tokScanCurrentList(ctx, error.data?.latest)) {
      tokScanWriteBusy(ctx, false);
      tokShow(view, error.data.latest, "This is the tokens list as it is now.");
      reviewTokenScan(ctx, `${error.message} Check the list and add them again.`);
      return;
    }
    if (error.status >= 400 && error.status < 500) {
      tokScanSay(ctx, "crit", error.message);
      return;
    }
  } finally {
    tokScanWriteBusy(ctx, false);
  }
  if (!tokScanHere(ctx, seq)) return;
  if (answer?.saved !== true || answer.added?.rows !== reviewed.rows.length ||
      answer.added?.cards !== reviewed.copies || (answer.data !== null && !tokScanCurrentList(ctx, answer.data))) {
    ctx.unconfirmed = reviewed;
    tokScanCheckFoot(ctx, "Deck Lab could not confirm the add. Check the current tokens before trying again.");
    return;
  }
  ctx.sheet.close();
  tokShow(view, answer.data, `Added ${plural(reviewed.copies, "token card")}.`, answer.warnings, "add");
}

function tokScanCheckFoot(ctx, message, changed = false) {
  tokScanSay(ctx, "warn", message);
  sheetActions(ctx.sheet, [changed
    ? { text: "View current tokens", kind: "primary", value: "close", onclick: () => ctx.sheet.close() }
    : { text: "Check current tokens", kind: "primary", value: "check", onclick: () => checkTokenScanAdd(ctx) }]);
  ctx.sheet.foot.querySelector("button").focus();
}

async function checkTokenScanAdd(ctx) {
  if (ctx.busy || !ctx.unconfirmed || ctx.sheet.body.hidden || !tokScanHere(ctx)) return;
  const seq = ++ctx.seq;
  const read = ctx.readAbort = new AbortController();
  tokScanWriteBusy(ctx, true);
  clear(ctx.message).append(loadingBox("Checking current tokens…"));
  let latest;
  try {
    latest = await api(tokPath(ctx.view.space), { wakeHop: false, cache: "no-store", signal: read.signal });
  } catch {
    // A failed check gives no evidence about the original write.
  } finally {
    if (ctx.readAbort === read) ctx.readAbort = null;
    tokScanWriteBusy(ctx, false);
  }
  if (!tokScanHere(ctx, seq)) return;
  if (!tokScanCurrentList(ctx, latest)) {
    tokScanCheckFoot(ctx, "Deck Lab could not check the current tokens. Try checking again.");
    return;
  }
  tokShow(ctx.view, latest, "This is the tokens list as it is now.");
  if (latest.sha256 !== ctx.unconfirmed.sha256) {
    tokScanCheckFoot(ctx, "The tokens list changed. Compare these reviewed copies with the current list before adding them again.", true);
    return;
  }
  ctx.unconfirmed = null;
  reviewTokenScan(ctx, "The current tokens still match your review. You can check this batch and add it.");
}
