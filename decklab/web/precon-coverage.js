/* "Precons we could build" (E1-S24, lib/api/precon_coverage.py): MTGJSON's published
 * precons ranked by how much of each the space's free pool already covers (copies not held by built decks or
 * intact products, plain basics left out), best first, filtered by format and kind of deck. Opening one shows
 * its missing cards with their estimated AUD cost (with the rate and the dates it was pulled), and
 * "Start a deck from it" makes a new idea deck with its list (POST /api/precons/start: deck.create, as
 * POST /api/decks), then opens it. Nothing here changes the collection.
 *
 * While MTGJSON's lists are still being read (the first time, a download of about 150 MB on the PC), the
 * ranking shows the precons read so far and asks again every PCOV_POLL_MS while the sheet is open. */
"use strict";

const PCOV_POLL_MS = 5000;
const PCOV_FORMATS = [["", "All"], ["commander", "Commander"], ["casual", "60-card"]];

/** Open the ranking for the calling page's readable inventory. */
function openCoverageSheet(cv) {
  if (!colActive(cv) || cv.busy) return null;
  return coverageSheet(cv.space, () => colActive(cv));
}

function coverageSheet(space, here) {
  if (!here() || !seesInventory(space)) return null;
  const whose = colWhose(space);
  const ctx = { space, here, profile: state.profile, seq: 0, timer: null, detail: null, format: "", type: "", busy: false };
  const sheet = colOpenSheet("Precons we could build", { wide: true, onClose: () => stopCoverageRead(ctx) });
  ctx.sheet = sheet;
  sheet.heading.setAttribute("tabindex", "-1");
  ctx.message = el("div", { class: "col-sheet-message", role: "status", "aria-live": "polite" });
  ctx.area = el("div", { class: "pcov-area" });
  ctx.formats = el("div", { class: "segmented pcov-formats", role: "group", "aria-label": "Format" });
  ctx.typeSelect = el("select", { id: `pcov-type-${sheet.heading.id}` });
  ctx.typeSelect.addEventListener("change", () => {
    if (!coverageOpen(ctx) || ctx.detail || ctx.type === ctx.typeSelect.value) return;
    ctx.type = ctx.typeSelect.value;
    rankPrecons(ctx, { changed: true });
  });
  ctx.filters = el("div", { class: "pcov-filters" },
    el("p", { class: "sub", text: `Ranked by how much of each list ${whose} and expected deliveries cover. Counts exclude plain basics and held copies.` }),
    ctx.formats,
    el("label", { class: "field pcov-type", for: ctx.typeSelect.id }, el("span", { text: "Kind of deck" }), ctx.typeSelect));
  ctx.back = { text: "← Back to the ranking", value: "back", onclick: () => backToRanking(ctx) };
  drawCoverageFormats(ctx);
  add(sheet.body, [ctx.filters, ctx.message, ctx.area]);
  sheetActions(sheet, [{ text: "Close", value: "close", onclick: () => sheet.close() }]);
  rankPrecons(ctx);
  return ctx;
}

function drawCoverageFormats(ctx) {
  ctx.formats.append(...PCOV_FORMATS.map(([value, words]) => el("button", { type: "button", text: words, "data-format": value,
    "aria-pressed": String(ctx.format === value), onclick: () => {
      if (!coverageOpen(ctx) || ctx.detail || ctx.format === value) return;
      ctx.format = value;
      ctx.type = "";
      ctx.typeSelect.value = "";
      for (const button of ctx.formats.querySelectorAll("button")) {
        button.setAttribute("aria-pressed", String(button.dataset.format === value));
      }
      rankPrecons(ctx, { changed: true });
    } })));
}

function coverageParams(ctx, extra = {}) {
  const params = new URLSearchParams(extra);
  if (ctx.space !== HOME_SPACE) params.set("space", ctx.space);
  return params;
}

function coverageOpen(ctx) {
  return !ctx.sheet.closed && ctx.sheet.dialog.getAttribute("open") !== null && ctx.here()
    && state.profile === ctx.profile && seesInventory(ctx.space);
}

function stopCoverageRead(ctx) {
  clearTimeout(ctx.timer);
  ctx.timer = null;
  ctx.request?.abort();
}

function coverageRead(ctx) {
  stopCoverageRead(ctx);
  ctx.request = new AbortController();
  return ctx.request.signal;
}

function coverageAlive(ctx, seq) {
  return seq === ctx.seq && coverageOpen(ctx);
}

async function rankPrecons(ctx, { poll = false, changed = false } = {}) {
  if (!coverageOpen(ctx) || ctx.detail) return;
  const signal = coverageRead(ctx);
  const seq = ++ctx.seq;
  const retryFocused = ctx.message.contains(document.activeElement);
  if (retryFocused) ctx.sheet.heading.focus({ preventScroll: true });
  if (changed) {
    ctx.ranking = null;
    clear(ctx.area);
  }
  if (!poll) clear(ctx.message).append(loadingBox("Ranking precons…"));
  try {
    const params = coverageParams(ctx);
    if (ctx.format) params.set("format", ctx.format);
    if (ctx.type) params.set("type", ctx.type);
    const answer = await api(`/api/precons/coverage?${params}`, { poll, signal, wakeHop: false });
    if (!coverageAlive(ctx, seq) || ctx.detail) return;
    if (answer?.space !== ctx.space || !Array.isArray(answer.decks)) {
      throw new Error("The precon ranking couldn't be verified for this collection.");
    }
    ctx.ranking = answer;
    clear(ctx.message);
    drawRanking(ctx, answer);
    if (answer.status && answer.status.updating) ctx.timer = setTimeout(() => rankPrecons(ctx, { poll: true }), PCOV_POLL_MS);
  } catch (error) {
    if (!coverageAlive(ctx, seq)) return;
    clear(ctx.message).append(loadFailed("The precon ranking", error, () => rankPrecons(ctx)));
    if (retryFocused && document.activeElement === ctx.sheet.heading) ctx.message.querySelector("button")?.focus();
  }
}

/** "82% · 41 of 50 cards", with a meter. */
function coverageShare(d) {
  const pct = Math.round((d.share || 0) * 100);
  return el("span", { class: "pcov-share" },
    el("span", { class: "pcov-share-words", text: `${pct}% · ${num(d.covered)} of ${plural(d.cards, "card")} covered for planning` }),
    el("span", { class: "meter", "aria-hidden": "true" }, el("span", { style: `width: ${pct}%` })));
}

function coverageStock(d) {
  if (!Number.isSafeInteger(d.free_now)) return "";
  return [d.inventory_stale ? "Last recorded" : null,
    `${num(d.free_now)} ${d.inventory_stale ? "free" : "free now"}`,
    d.on_the_way > 0 ? `${num(d.on_the_way)} on the way` : null].filter(Boolean).join(" · ");
}

function coverageShortage(d) {
  if (d.missing) return `${plural(d.missing, "card")} to find${d.list_complete === false ? " in the readable list" : ""}`;
  if (d.list_complete === false) return "The full published list couldn’t be verified";
  if (d.collection_incomplete || d.list_complete !== true) return "Counted copies covered · review the full list";
  return d.on_the_way ? "Covered when deliveries arrive" : "Recorded copies cover this list";
}

function coveragePick(ctx, file) {
  return [...ctx.area.querySelectorAll(".pcov-pick")].find(button => button.dataset.preconFile === file);
}

function drawRanking(ctx, answer) {
  const active = document.activeElement;
  const focused = ctx.area.contains(active) ? active?.dataset?.preconFile : null;
  const scroll = ctx.sheet.body.scrollTop;
  const types = answer.types || [];
  clear(ctx.typeSelect).append(el("option", { value: "", text: "Any kind" }),
    ...types.map((t) => el("option", { value: t, text: t, selected: t === ctx.type || null })));
  ctx.typeSelect.value = types.includes(ctx.type) ? ctx.type : "";
  const status = answer.status || {};
  const decks = answer.decks || [];
  add(clear(ctx.area), [
    answer.collection_incomplete ? el("p", {class: "box box-warn", text: "Some collection records couldn’t be counted. Check physical copies before buying or packing cards."}) : null,
    status.updating ? el("p", { class: "box box-info" }, el("span", { class: "spinner spinner-small", "aria-hidden": "true" }),
      ` Reading MTGJSON's precon lists: ${num(status.indexed || 0)} of ${num(status.listed || 0)} read so far. The ranking fills in as they arrive.`) : null,
    !status.updating && status.error ? el("p", { class: "box box-warn", text: `Some lists couldn't be read: ${status.error}. They're tried again later.` }) : null,
    decks.length ? el("ol", { class: "pcov-list" }, decks.map((d) => el("li", {},
      el("button", { type: "button", class: "pcov-pick", "data-precon-file": d.file, onclick: event => {
        if (ctx.area.contains(event.currentTarget)) openCoveragePrecon(ctx, d);
      } },
        el("span", { class: "pcov-pick-words" }, el("strong", { text: d.name }),
          el("small", { text: [d.set_name || d.code.toUpperCase(), d.type, d.released ? String(d.released).slice(0, 4) : null].filter(Boolean).join(" · ") })),
        coverageShare(d),
        el("small", { class: "pcov-missing", text: [coverageStock({ ...d, inventory_stale: answer.inventory_stale }),
          coverageShortage({ ...d, collection_incomplete: answer.collection_incomplete || Boolean(answer.inventory_stale) })]
          .filter(Boolean).join(" · ") })))))
      : status.updating ? null : emptyBox(ctx.format || ctx.type ? "No precon of that kind has a list read yet." : "No precon lists have been read yet.", null, { live: true }),
    answer.total > decks.length ? el("p", { class: "result-count", text: `The best ${num(decks.length)} of ${num(answer.total)}.` }) : null,
    el("p", { class: "result-count", text: `Lists from MTGJSON${answer.date ? ` (updated ${answer.date})` : ""}, most from Wizards' published lists.` })]);
  ctx.sheet.body.scrollTop = scroll;
  if (focused) (coveragePick(ctx, focused) || ctx.sheet.heading).focus({ preventScroll: true });
}

function backToRanking(ctx) {
  if (!coverageOpen(ctx) || ctx.busy) return;
  const file = ctx.detail?.deck.file;
  ctx.detail = null;
  ctx.filters.hidden = false;
  ctx.sheet.heading.textContent = "Precons we could build";
  sheetActions(ctx.sheet, [{ text: "Close", value: "close", onclick: () => ctx.sheet.close() }]);
  if (ctx.ranking) drawRanking(ctx, ctx.ranking);
  ctx.sheet.body.scrollTop = ctx.rankingScroll || 0;
  (coveragePick(ctx, file) || ctx.sheet.heading).focus({ preventScroll: true });
  rankPrecons(ctx);
}

async function openCoveragePrecon(ctx, deck) {
  if (!coverageOpen(ctx) || ctx.busy) return;
  const signal = coverageRead(ctx);
  const seq = ++ctx.seq;
  if (!ctx.detail) ctx.rankingScroll = ctx.sheet.body.scrollTop;
  ctx.detail = { deck };
  ctx.filters.hidden = true;
  clear(ctx.area);
  ctx.sheet.heading.textContent = deck.name;
  ctx.sheet.heading.focus({ preventScroll: true });
  ctx.sheet.body.scrollTop = 0;
  clear(ctx.message).append(loadingBox(`Reading ${deck.name}…`));
  sheetActions(ctx.sheet, [ctx.back]);
  try {
    const answer = await api(`/api/precons/coverage/deck?${coverageParams(ctx, { file: deck.file })}`,
      { signal, wakeHop: false });
    if (!coverageAlive(ctx, seq) || !ctx.detail || ctx.detail.deck !== deck) return;
    if (answer?.deck?.file !== deck.file || answer.space !== ctx.space || !Array.isArray(answer.missing)) {
      throw new Error("The published list couldn't be verified for this collection.");
    }
    ctx.detail = { deck, answer };
    clear(ctx.message);
    drawCoveragePrecon(ctx);
  } catch (error) {
    if (!coverageAlive(ctx, seq)) return;
    clear(ctx.message).append(loadFailed(deck.name, error, () => openCoveragePrecon(ctx, deck)));
    if (document.activeElement === ctx.sheet.heading) ctx.message.querySelector("button")?.focus();
  }
}

/** The rate and dates the estimates were made with (AGENTS.md: prices in AUD, or the configured currency, with the date pulled). */
function coverageRate(p) {
  if (p.price_error) return `No prices: ${p.price_error}`;
  return estimateRateWords(p);
}

function drawCoveragePrecon(ctx) {
  const { deck, answer: p } = ctx.detail;
  const d = p.deck || deck;
  const totals = p.totals || {};
  const canStart = p.may_start && p.list_complete !== false;
  const titleInput = el("input", { id: `pcov-title-${ctx.sheet.heading.id}`, type: "text", maxlength: "100", value: p.title });
  ctx.titleInput = titleInput;
  ctx.titleNote = el("p", { class: "field-problem precon-title-note", role: "status" });
  const missing = p.missing || [];
  add(clear(ctx.area), [
    el("p", { class: "sub precon-meta", text: [d.set_name || d.code.toUpperCase(), d.type, d.released ? `released ${d.released}` : null].filter(Boolean).join(" · ") }),
    el("p", { class: "precon-summary" }, coverageShare(p)),
    coverageStock(p) ? el("p", {class: "sub", text: coverageStock(p)}) : null,
    p.collection_incomplete ? el("p", {class: "box box-warn", text: "Some collection records couldn’t be counted. Check physical copies before buying or packing cards."}) : null,
    missing.length ? el("p", {}, el("b", { text: `${plural(totals.missing || 0, "card")} to find` }),
      totals.aud_missing != null ? `, about ${ansMoney(totals.aud_missing, p)} to buy` : "",
      totals.unpriced && totals.unpriced.length ? ` (${plural(totals.unpriced.length, "card")} with no price)` : "", ".")
      : el("p", { class: p.collection_incomplete || p.list_complete !== true ? "sub" : "box box-good",
        text: `${coverageShortage({...p, missing: 0})}.` }),
    p.incoming_cards?.length ? el("details", {class: "more"}, el("summary", {text: "Copies needed from deliveries"}),
      el("ul", {}, p.incoming_cards.map(row => el("li", {text: `${num(row.quantity)} × ${row.name}`})))) : null,
    p.held_cards?.length ? el("details", {class: "more"}, el("summary", {text: "Matching copies held elsewhere"}),
      el("ul", {}, p.held_cards.map(row => el("li", {text: `${num(row.quantity)} × ${row.name}`})))) : null,
    missing.length ? el("p", { class: "sub pcov-rate", text: coverageRate(p) }) : null,
    p.problems?.length ? el("details", { class: "box box-warn" },
      el("summary", { text: `${plural(p.problems.length, "problem")} with the published list` }),
      el("ul", {}, p.problems.map(problem => el("li", { text: problem })))) : null,
    canStart ? el("label", { class: "field precon-title", for: titleInput.id }, el("span", { text: "New deck's title" }), titleInput) : null,
    canStart ? ctx.titleNote : null,
    canStart ? el("p", { class: "sub", text: "Save an idea to edit the list or test it in Analysis." })
      : el("p", { class: "box box-info", text: p.list_complete === false
        ? "A complete published list is required to start this deck idea." : "You can't start decks here." }),
    missing.length ? el("details", { class: "more precon-section" }, el("summary", { text: "Missing cards" }),
      el("div", { class: "card-tiles precon-tiles" }, missing.map((c) => cardTile(c.card || null, { qty: c.missing, name: c.name,
        meta: [`${num(c.missing)} of ${num(c.need)} still to find`, c.aud_each != null ? `~${ansMoney(c.aud_each, p)} each` : "no price"],
        viewerGroup: "precon-coverage", caption: `${c.missing} ${c.name}${c.aud_missing != null ? ` · ~${ansMoney(c.aud_missing, p)}` : ""}` })))) : null,
    canEditSpace(ctx.space) ? el("details", { class: "more" }, el("summary", { text: "Add the physical precon" }),
      el("p", { class: "sub", text: "Review its copies to add them to your collection." }),
      el("a", { class: "btn btn-quiet", href: ownedPreconHref(ctx.space, d.file), text: "I own this precon" })) : null]);
  sheetActions(ctx.sheet, [ctx.back,
    canStart ? { text: "Start a deck from it", kind: "primary", value: "start", onclick: () => startCoverageDeck(ctx) } : null]);
}

function canStartCoverage(ctx, detail) {
  return coverageOpen(ctx) && ctx.detail === detail && detail?.answer?.may_start
    && detail.answer.list_complete !== false && createTargets().some(target => target.space === ctx.space);
}

function coverageStartActions(ctx) {
  sheetActions(ctx.sheet, [ctx.back,
    { text: "Start a deck from it", kind: "primary", value: "start", onclick: () => startCoverageDeck(ctx) }]);
}

function busyCoverageStart(ctx, words) {
  const sheet = ctx.sheet, focused = document.activeElement, beforeDismiss = sheet.beforeDismiss;
  const controls = [...sheet.foot.querySelectorAll("button"), sheet.dialog.querySelector(".sheet-close"), ctx.titleInput]
    .filter(Boolean).map(node => ({ node, disabled: node.disabled }));
  ctx.busy = true;
  sheet.beforeDismiss = () => !ctx.busy && beforeDismiss?.() !== false;
  for (const { node } of controls) node.disabled = true;
  clear(ctx.message).append(loadingBox(words));
  return () => {
    ctx.busy = false;
    sheet.beforeDismiss = beforeDismiss;
    for (const { node, disabled } of controls) if (node.isConnected) node.disabled = disabled;
    if (focused?.isConnected && document.activeElement === document.body) focused.focus();
  };
}

async function startCoverageDeck(ctx) {
  const detail = ctx.detail;
  if (ctx.busy || !canStartCoverage(ctx, detail) || ctx.startUnconfirmed?.detail === detail) return;
  const title = ctx.titleInput.value.trim(), slug = slugOf(title);
  if (!slug) {
    ctx.titleNote.textContent = "Give the deck a title with letters or digits.";
    ctx.titleInput.focus();
    return;
  }
  const kind = detail.answer.kind;
  if (!["casual", "commander"].includes(kind)) return;
  const id = `${ctx.space === HOME_SPACE ? "" : ctx.space + "/"}${kind}/${slug}`;
  const requestHash = location.hash;
  const current = () => canStartCoverage(ctx, detail) && requestHash === location.hash;
  const release = busyCoverageStart(ctx, `Starting ${title}…`);
  let answer, titleConflict = false;
  try {
    answer = await apiWrite("/api/precons/start", { space: ctx.space, file: detail.answer.deck.file, title });
    if (answer?.created !== true || answer.id !== id) throw new ApiError(0, "The saved idea could not be verified.");
  } catch (error) {
    if (!current()) return;
    const status = error.status;
    if (status === 0 || status >= 500 || (status >= 200 && status < 300)) {
      const attempt = ctx.startUnconfirmed = { detail, id, current };
      clear(ctx.message).append(el("p", { class: "box box-warn", role: "alert",
        text: "The idea could not be confirmed. Check for the saved deck before trying again." }));
      sheetActions(ctx.sheet, [ctx.back, { text: "Check saved idea", kind: "primary",
        onclick: () => checkCoverageDeck(ctx, attempt) }]);
      ctx.sheet.foot.querySelector(".btn-primary")?.focus();
    } else {
      const data = error.data || {};
      const problems = data.problems || (data.blocks || []).map(block => ({ message: block.problem }));
      add(clear(ctx.message), [el("div", { class: "box box-crit", role: "alert" }, el("p", { text: error.message }),
        problems.length ? el("ul", {}, problems.slice(0, 20).map(problem => el("li", { text: problem.message }))) : null)]);
      titleConflict = status === 409 && Boolean(data.conflict);
    }
    return;
  } finally {
    release();
    if (titleConflict && current()) ctx.titleInput.focus();
  }
  invalidateLibrary();
  if (!current()) return;
  ctx.sheet.close();
  const hash = deckHref(answer.id, "target");
  state.saved = { hash, profile: state.profile?.id, version: "target", mode: "new", answer };
  state.scroll.delete(hash);
  toast("");
  location.hash = hash;
}

async function checkCoverageDeck(ctx, attempt) {
  if (ctx.busy || ctx.startUnconfirmed !== attempt || !attempt.current()) return;
  const release = busyCoverageStart(ctx, "Checking for the saved deck…");
  let saved;
  try {
    saved = await api(`/api/deck?id=${encodeURIComponent(attempt.id)}&omit=matchups`, { wakeHop: false, cache: "no-store" });
    if (saved?.summary?.id !== attempt.id) throw new Error("The collection's deck could not be verified.");
  } catch (error) {
    if (!attempt.current()) return;
    if (error.status === 404) {
      ctx.startUnconfirmed = null;
      clear(ctx.message).append(el("p", { class: "box box-info", text: "Deck Lab found no saved deck for this idea. Review the title before trying again." }));
      coverageStartActions(ctx);
      ctx.sheet.foot.querySelector(".btn-primary")?.focus();
    } else {
      clear(ctx.message).append(loadFailed("The deck check", error));
    }
    return;
  } finally {
    release();
  }
  if (!attempt.current()) return;
  invalidateLibrary();
  clear(ctx.message).append(el("p", { class: "box box-info", text: "A deck with this title is in the collection. Check its list before starting another idea." }));
  sheetActions(ctx.sheet, [ctx.back, { text: "Open the saved deck", kind: "primary", onclick: () => {
    if (!attempt.current() || ctx.busy) return;
    ctx.sheet.close();
    location.hash = deckHref(attempt.id, "target");
  } }]);
  ctx.sheet.foot.querySelector(".btn-primary")?.focus();
}
