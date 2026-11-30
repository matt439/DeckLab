/* Deck Lab's page: tests of changes (simulation wave 3's R15, forge-trial/sim-wave3-contract.md
section 11.6): the test page (#/variant?test=<id>), the editor's "Test this change" row and sheet,
and the deck page's "Tests of changes" list. Every class here starts with "vt-".

A test plays a changed version of a list on its saved list's own games (the same shuffles), so only
games where the change mattered differ, and says whether the change is better, worse or makes little
difference: against one deck, against the field (every other deck of the format), or against popular
decks (the standard or a saved gauntlet sample, E3-S30: the page then adds the difference by colour, number
of colours, style and tier, saying it covers those sampled opponents only). The server works
everything out (GET /api/variant, /api/variants, /api/variant/estimate); the page shows it.

- The test page: while the test plays, its progress, the next check, a bar per opponent, the time left,
  the live difference range (dashed: wider while games are still being played) and Stop, but no verdict
  words; once it's over, the verdict sentence, each opponent's difference bar, "How this test works",
  and Play more, Back to the editor and Save this change (which asks before replacing another draft).
  It asks again every POLL_MS while the test waits or plays, and stops asking once its page is left.
  Finished home tests also show buying facts; home admins can separately review missing additions for Shopping.
- The editor (editor-screen.js drawBar calls vtTestRow and vtSyncTestRow): "Test this change" while the
  deck or its commander differs from the saved list and the size is the same; disabled, with the reason,
  for a size change or a sideboard-only change. Below 700 px it's a second row of the bottom bar, full
  width; from 700 px it sits before Save. It opens a sheet: the change as chips, what to test against
  (the field by default; Popular decks once the PC has a gauntlet catalogue), how long (Until it's clear, or a quick look; Quick first for a Commander deck
  or when the worst case passes 30 minutes), each with its time, and Start. #/edit?…&test=change (the deck
  page's Test this swap, E3-S25) opens the sheet as the editor opens (vtOpenTestFromRoute).
- The deck page (deck.js calls variantTestsSection): the tests of the list, newest first; running ones
  with their progress; finished ones as a swap-test result (sim-ui.js swapResult: the change, the difference,
  a verdict pill and its range) with how long ago they played; "saved" when the list today is the tested
  change. */
"use strict";

const VT_KINDS = { better: "good", slightly_better: "good", little_difference: "info", not_settled: "info",
  slightly_worse: "warn", worse: "crit", stopped: "warn", error: "crit" };
const VT_MINUS = "−";
const VT_LIVE = ["queued", "running"];
const VT_SIDEBOARD = "Sideboard changes aren't tested (games are best of one)";
const VT_SIZE = "Keep the same number of cards to test a change";
const VT_POPULAR = "gauntlet";      // the server's "popular decks": the format's standard sample (E3-S30)
const vtTestSheets = new Set();


// ------------------------------------------------------------------ shared words and parts

/** "+2.4", "−0.6" (points of win rate, from a share). */
function vtPoints(x) {
  const v = Math.round(x * 1000) / 10;
  if (v === 0) return "0.0";
  return (v > 0 ? "+" : VT_MINUS) + Math.abs(v).toFixed(1);
}

/** ["−1 Fiery Annihilation", "+1 Rabid Gnaw"] from {"remove": [[qty, name]], "add": [...]}. */
function vtChangeWords(changes) {
  const c = changes || {};
  return [...(c.remove || []).map(([q, n]) => `${VT_MINUS}${q} ${n}`), ...(c.add || []).map(([q, n]) => `+${q} ${n}`)];
}

function vtChips(changes) {
  const words = vtChangeWords(changes);
  return el("ul", { class: "vt-chips", "aria-label": "The change" },
    words.map((w) => el("li", { class: `vt-chip ${w.startsWith("+") ? "vt-chip-add" : "vt-chip-remove"}`, text: w })));
}

/** "about 25-40 minutes", "up to about 1 h 50 min" (worst: the high end only), or null. */
function vtMinutes(range, worst) {
  if (!range) return null;
  const words = (m) => (m >= 60 ? `${Math.floor(m / 60)} h ${Math.round(m % 60)} min` : `${Math.max(1, Math.round(m))} minutes`);
  if (worst) return `up to about ${words(range[1])}`;
  const [lo, hi] = range.map((m) => Math.max(1, Math.round(m)));
  return lo === hi || hi >= 60 ? `about ${words(range[1])}` : `about ${lo}-${hi} minutes`;
}

/** The span either side of 0 that every difference bar on a test page shares (MU-10), so bars can be compared:
 * the widest range end of the field's and every opponent's difference, rounded up to 5 points (at least 5). */
function vtSpan(data) {
  const ends = [];
  const add2 = (x) => { if (x && x.delta != null) ends.push(Math.abs(x.low || 0), Math.abs(x.high || 0), Math.abs(x.delta)); };
  add2(data.field);
  for (const o of data.opponents || []) add2(o.paired);
  for (const rows of Object.values(data.groups || {})) for (const g of rows || []) add2(g);
  if (data.job && data.job.range) add2(data.job.range);
  const widest = Math.max(0.05, ...ends);
  return Math.ceil(widest * 20 - 1e-9) / 20;
}

/** A difference's verdict colour: "good" when its whole range is above 0 (the change helps), "crit" below,
 * "even" across 0. */
function vtDiffKind(low, high) {
  if (low != null && low > 0) return "good";
  if (high != null && high < 0) return "crit";
  return "even";
}

/** The shared scale under the difference bars: "Worse" on the left (red), 0, "Better" on the right (green),
 * with the span's points at each end. */
function vtAxis(span) {
  const points = Math.round(span * 100);
  return el("div", { class: "vt-axis", "aria-hidden": "true" },
    el("span", { class: "vt-axis-worse", text: `${VT_MINUS}${points} · worse` }),
    el("span", { class: "vt-axis-zero", text: "0" }),
    el("span", { class: "vt-axis-better", text: `better · +${points}` }));
}

/** A difference bar centred on 0: the range as a band, the estimate as a tick (dashed: a live range), on the
 * page's shared span (vtSpan), coloured by its verdict (vtDiffKind). */
function vtDiffBar(delta, low, high, { dashed = false, label = "Difference in win rate", span = null } = {}) {
  span = span || Math.max(0.05, Math.abs(low || 0), Math.abs(high || 0));
  const at = (x) => `${50 + (50 * Math.max(-span, Math.min(span, x))) / span}%`;
  const kind = delta == null ? "even" : vtDiffKind(low, high);
  const bar = el("div", { class: `vt-diff vt-diff-${kind}${dashed ? " vt-diff-live" : ""}`, role: "img",
    "aria-label": delta == null ? `${label}: not known yet`
      : `${label}: ${vtPoints(delta)} points (${vtPoints(low)} to ${vtPoints(high)})` },
  el("span", { class: "vt-diff-zero" }));
  if (delta != null && low != null && high != null) {
    bar.append(el("span", { class: "vt-diff-band", style: `left: ${at(low)}; width: calc(${at(high)} - ${at(low)})` }),
      el("span", { class: "vt-diff-tick", style: `left: ${at(delta)}` }));
  }
  return bar;
}

/** Whether a test (its saved "against") is against a popular-decks sample (E3-S30): "gauntlet:<sample id>". */
function vtPopular(test) {
  const a = test && test.against;
  return typeof a === "string" && a.startsWith("gauntlet:");
}

function vtAgainst(test) {
  const a = test && test.against;
  if (vtPopular(test)) return "popular decks";
  if (typeof a === "string") return "the field";
  return (a && (a.title || a.id)) || "another deck";
}

function vtListWords(version) { return listName(version === "owned" ? "owned" : "target", true); }


// ------------------------------------------------------------------ the test page

/** #/variant?test=<id>: one test of a change. */
function showVariant(params, token) {
  const test = (params.get("test") || "").toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(test)) {
    clear($("#main")).append(errorBox("This test couldn't be shown",
      new ApiError(0, "That link isn't a test's address: part of it may be missing."), null));
    afterRender();
    return;
  }
  const page = { token, test, profile: state.profile?.id, host: null, timer: 0, refreshSeq: 0, data: null, phase: null };
  load(`/api/variant?test=${test}`, token, (data) => {
    if (page.profile !== state.profile?.id) return;
    page.host = el("div", { class: "vt-page" });
    // Kept outside the redrawn page: a lost connection, said once and cleared by the next answer, and the
    // test's phase (waiting, playing, done) for a screen reader, said only when it changes.
    page.problem = el("p", { class: "vt-refresh-error", role: "status" });
    page.announcer = el("p", { class: "sr-only", role: "status" });
    $("#main").append(page.problem, page.announcer, page.host);
    vtDraw(page, data, false);  // load handles the initial page focus and scroll.
  }, { title: "This test couldn't be shown" });
}

function vtLive(data) { return Boolean(data && VT_LIVE.includes(data.status)); }

function vtDraw(page, data, focusPage = true) {
  if (page.token !== routeToken || !page.host || !page.host.isConnected) return;
  if (Object.hasOwn(page, "profile") && page.profile !== state.profile?.id) return;
  page.refreshSeq = (page.refreshSeq || 0) + 1;
  page.data = data;
  const t = data.test || {};
  const base = t.base || {};
  setTitle(`Test of a change to ${base.title || "a deck"}`);
  const started = t.created ? new Date(t.created) : null;
  const when = started && !Number.isNaN(started.getTime())
    ? started.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit", hour12: false }) : null;
  const baseId = /^[a-f0-9]{64}$/.test(base.card_sha || "") ? base.card_sha.slice(0, 8) : null;
  const changedId = /^[a-f0-9]{64}$/.test(t.variant?.card_sha || "") ? t.variant.card_sha.slice(0, 8) : null;
  const opponentList = typeof t.against === "object" && t.against?.version ? listName(t.against.version, true) : null;
  clear(page.host);
  add(page.host, [
    crumb(deckHref(base.id, base.version), base.title || "The deck"),
    el("h1", { class: "vt-title", text: `Your change to ${base.title || "the deck"} (${vtListWords(base.version)})` }),
    vtChips((t.variant || {}).changes),
    el("p", { class: "sub vt-by", text: ["Forge simulation · 1v1", `Against ${vtAgainst(t)}${opponentList ? ` (${opponentList})` : ""}`,
      baseId && changedId ? `List ${baseId} → ${changedId}` : null,
      t.by ? `started by ${t.by}${when ? `, ${when}` : ""}` : null]
      .filter(Boolean).join(" · ") }),
    el("div", { class: "vt-grid" },
      vtLive(data) ? vtLivePanel(page, data) : vtVerdictPanel(page, data),
      vtRows(data, vtSpan(data))),
    vtLive(data) ? null : vtGroups(data, vtSpan(data)),
    vtBuyingSection(page, data),
  ]);
  if (focusPage) afterRender();
  vtAnnounce(page, data);
  clearTimeout(page.timer);
  if (vtLive(data)) page.timer = setTimeout(() => vtRefresh(page, { timer: true }), POLL_MS);
}

/** timer: a refresh the page's timer (or its retry) makes: it still counts as use while the test is
 * watched, but never leaves the page for the wake gate. */
async function vtRefresh(page, { timer = false } = {}) {
  if (page.token !== routeToken || !page.host || !page.host.isConnected
      || (Object.hasOwn(page, "profile") && page.profile !== state.profile?.id)) return;
  clearTimeout(page.timer); page.timer = 0;
  const seq = page.refreshSeq = (page.refreshSeq || 0) + 1;
  const current = () => seq === page.refreshSeq && page.token === routeToken && page.host.isConnected
    && (!Object.hasOwn(page, "profile") || page.profile === state.profile?.id);
  try {
    const data = await api(`/api/variant?test=${page.test}`, timer ? { wakeHop: false } : {});
    if (!current()) return;
    if (page.problem) page.problem.textContent = "";
    vtDraw(page, data, !timer || page.host.contains(document.activeElement));
  } catch (e) {
    if (!current()) return;
    const words = "The PC isn't answering, so this may be out of date. Trying again automatically.";
    if (page.problem && page.problem.textContent !== words) page.problem.textContent = words;
    page.timer = setTimeout(() => vtRefresh(page, { timer: true }), POLL_MS * 3);
  }
}


/** Say when the test starts waiting, starts playing and is over, once each (not its game counts). */
function vtAnnounce(page, data) {
  if (!page.announcer) return;
  const live = vtLive(data);
  const phase = live ? (data.status === "queued" ? "Waiting to start the test." : "Playing the test's games.")
    : page.phase ? "The test is over." : "";
  page.phase = live ? data.status : null;
  if (phase && page.announcer.textContent !== phase) page.announcer.textContent = phase;
}

/** Saved test additions against current home inventory; queue intent remains a separate annotation. */
function vtBuyingAllowed() {
  return !!state.profile?.id && ownSpace() === HOME_SPACE && seesHomeInventory(state.may);
}
/** A recorded queue reference: the shop's own AUD listing, never converted (E11-S53), so always A$. */
function vtBuyingMoney(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? listedAud(value) : null;
}
/** The Scryfall estimate, in the estimate's own currency (its `currency`, AUD when absent). */
function vtBuyingEstimate(value, estimate) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? moneyIn(value, ansCurrency(estimate)) : null;
}
function vtBuyingPrinting(row) {
  const printing = row.printing === "exact" || row.set
    ? `${String(row.set || "").toUpperCase()} ${row.collector_number || ""}`.trim() : "any printing";
  return `${printing}${row.finish ? `, ${row.finish}` : ""}`;
}
function vtBuyingCounts(row, available) {
  const values = [row.ready_added, row.incoming_added, row.missing_added];
  if (!available || !values.every(n => Number.isSafeInteger(n) && n >= 0)
      || values.reduce((sum, n) => sum + n, 0) !== row.added) return "Availability unknown.";
  const parts = [];
  if (row.ready_added) parts.push(`${row.ready_added} ready from the collection`);
  if (row.incoming_added) parts.push(`${row.incoming_added} on the way`);
  if (row.missing_added) parts.push(`${row.missing_added} still to find`);
  return parts.join("; ") + ".";
}
function vtBuyingPrice(row) {
  const refs = (Array.isArray(row.references) ? row.references : []).filter(ref => ref && vtBuyingMoney(ref.aud) !== null);
  if (refs.length) return el("ul", { class: "vt-buying-prices", "aria-label": `${row.name}: recorded references` },
    refs.map(ref => el("li", { text: `${vtBuyingMoney(ref.aud)} each at ${ref.shop || "recorded shop"}; `
      + `checked ${ref.checked || "date unavailable"}; ${vtBuyingPrinting(ref)}.` })));
  const estimate = row.estimate, amount = estimate && vtBuyingEstimate(estimate.aud, estimate);
  const dated = estimate && typeof estimate.rate === "number" && Number.isFinite(estimate.rate) && estimate.rate > 0
    && /^\d{4}-\d{2}-\d{2}$/.test(estimate.price_date || "") && /^\d{4}-\d{2}-\d{2}$/.test(estimate.rate_date || "");
  return el("p", { class: "vt-buying-price", text: amount === null || !dated ? "No dated price available."
    : `Cached Scryfall estimate: ${amount} each; ${vtBuyingPrinting(estimate)}. `
      + `Prices ${estimate.price_date}; 1 USD = ${estimate.rate} ${ansCurrency(estimate)} (${estimate.rate_date}).` });
}
function vtBuyingRequests(row, checked) {
  if (!checked) return el("p", { class: "vt-buying-queue", text: "Existing queue requests could not be checked." });
  const rows = Array.isArray(row.queued) ? row.queued : [];
  if (!rows.length) return el("p", { class: "vt-buying-queue", text: "No existing queue request for this card." });
  const states = { ready: "Ready", waiting_for_stock: "Waiting for stock", waiting_for_reprint: "Waiting for a reprint",
    deferred: "Deferred", long_term: "Long term" };
  return el("div", { class: "vt-buying-queue" }, el("p", { text: "Existing queue requests:" }),
    el("ul", {}, rows.map(request => el("li", { text: `${plural(request.quantity, "copy", "copies")}: `
      + `${states[request.state] || "Recorded request"}${request.purpose ? ` for ${request.purpose}` : ""}; `
      + `${vtBuyingPrinting(request)}.` }))),
    el("p", { class: "sub", text: "Queued requests are shown separately from collection and incoming coverage." }));
}
function vtBuyingSection(page, data) {
  const buying = data.buying;
  if (!buying || typeof buying !== "object" || vtLive(data) || !vtBuyingAllowed()) return null;
  const section = el("section", { class: "vt-panel vt-buying", "aria-label": "Buying information for the additions" },
    el("h2", { text: "Buying information for the additions" }));
  if (buying.basis) section.append(el("p", { class: "sub", text: buying.basis }));
  const reasons = [...new Set([buying.availability_problem, buying.queue_problem].filter(Boolean))];
  if (!reasons.length && buying.reason) reasons.push(buying.reason);
  if (reasons.length) section.append(el("div", { class: "vt-buying-problem", role: "status" },
    reasons.map(text => el("p", { text }))));
  const rows = (Array.isArray(buying.rows) ? buying.rows : []).filter(row => typeof row.name === "string"
    && Number.isSafeInteger(row.added) && row.added > 0);
  if (rows.length) section.append(el("ul", { class: "vt-buying-list" }, rows.map(row => {
    return el("li", { class: "vt-buying-row" }, el("h3", { text: `${row.name}: ${plural(row.added, "added copy", "added copies")}` }),
      el("p", { class: "vt-buying-coverage", text: vtBuyingCounts(row, buying.availability_ready) }),
      vtBuyingPrice(row), vtBuyingRequests(row, buying.queue_ready), vtQueueButton(page, data, section, row));
  })));
  const basics = (Array.isArray(buying.basic_added) ? buying.basic_added : []).filter(row => row
    && typeof row.name === "string" && Number.isSafeInteger(row.added) && row.added > 0);
  if (basics.length) section.append(el("p", { class: "vt-buying-basics", text: "Basic land additions: "
    + basics.map(row => `${row.added} ${row.name}`).join(", ") + ". Plain basic lands are assumed available." }));
  const omitted = buying.omitted || {};
  const limits = [["rows", "additional added card names"], ["basic_added", "additional basic land names"],
    ["queued", "additional queue requests"], ["references", "additional recorded price references"]]
    .filter(([key]) => Number.isSafeInteger(omitted[key]) && omitted[key] > 0)
    .map(([key, words]) => `${num(omitted[key])} ${words}`);
  if (limits.length) section.append(el("p", { class: "vt-buying-limit", text: `Summary limit: ${limits.join("; ")} omitted.` }));
  if (!rows.length && !basics.length) section.append(el("p", { class: "vt-buying-empty", text: buying.ready
    ? "This saved test has no card additions to price." : "Buying information could not be checked." }));
  section.append(el("a", { class: "btn btn-quiet", href: "#/shopping", text: "Open Shopping" }));
  if (!buying.ready) {
    const retry = el("button", { type: "button", class: "btn btn-quiet", text: "Check again", onclick: async () => {
      if (retry.disabled || !retry.isConnected || !section.contains(retry) || !page.host?.contains(section) || page.data !== data
          || page.token !== routeToken || page.profile !== state.profile?.id || !vtBuyingAllowed()) return;
      retry.disabled = true;
      await vtRefresh(page);
      if (retry.isConnected) retry.disabled = false;
    } });
    section.append(retry);
  }
  return section;
}

/** Queue intent is an explicit reviewed decision, separate from the saved test and its price evidence. */
function vtQueueAllowed() { return vtBuyingAllowed() && isAdminProfile() && mayDo("orders"); }
function vtQueueButton(page, data, section, row) {
  const facts = data.buying;
  if (!vtQueueAllowed() || data.status !== "done" || !facts?.ready || !facts.availability_ready || !facts.queue_ready
      || !Number.isSafeInteger(row.missing_added) || row.missing_added <= 0 || !Array.isArray(row.queued) || row.queued.length) return null;
  const button = el("button", {type: "button", class: "btn vt-queue-add", text: "Review for Shopping",
    "aria-label": `Review ${row.name} for Shopping`, onclick: () => vtQueueSheet(page, data, section, row, button)});
  return button;
}

function vtQueueSheet(page, data, section, row, trigger) {
  const sourceCurrent = () => page.token === routeToken && page.profile === state.profile?.id && vtQueueAllowed()
    && page.host?.isConnected && page.host.contains(section) && section.contains(trigger) && page.data === data;
  if (!sourceCurrent() || !trigger.isConnected || trigger.disabled || page.queueBusy || (page.queueSheet && !page.queueSheet.closed)) return null;
  const view = {root: page.host, token: page.token, profile: page.profile};
  const sheet = shopTrackQueueSheet(openSheet({title: `Queue ${row.name}`, onClose: () => {
    if (page.queueSheet === sheet) page.queueSheet = null;
    if (sourceCurrent() && trigger.isConnected && !trigger.disabled) trigger.focus({preventScroll: true});
  }}), view);
  page.queueSheet = sheet;
  const context = () => !sheet.closed && sheet.dialog.isConnected && page.queueSheet === sheet
    && page.token === routeToken && page.profile === state.profile?.id && page.host?.isConnected && vtQueueAllowed();
  const current = () => context() && sourceCurrent();
  let choice = {printing: "any", set: "", collector_number: "", finish: "nonfoil"}, review = null, pending = false, picking = false, saving = false;
  const owned = button => current() && !pending && !picking && !button.disabled && button.isConnected && sheet.dialog.contains(button);
  const words = el("p", {class: "sub"}), options = el("div", {class: "actions"});
  const details = el("div", {class: "vt-queue-review"});
  const problem = el("p", {class: "vt-error", role: "alert", hidden: true});
  const printing = el("button", {type: "button", class: "btn", text: "Choose exact printing", onclick: async () => {
    if (!owned(printing)) return;
    picking = true; actions();
    try {
      const picked = await pickPrinting(row.name, {current: choice.printing === "exact"
        ? {set: choice.set, number: choice.collector_number, finish: choice.finish} : null,
      title: `Printing for ${row.name}`, onOpen: picker => shopTrackQueueSheet(picker, view)});
      if (!current()) return;
      if (picked?.set && picked.number && ["nonfoil", "foil", "etched"].includes(picked.finish)) {
        choice = {printing: "exact", set: picked.set, collector_number: String(picked.number), finish: picked.finish};
        reset();
      }
    } catch (error) { if (current()) showProblem(error.message); }
    finally { picking = false; if (current()) actions(); }
  }});
  const any = el("button", {type: "button", class: "btn btn-quiet", text: "Any printing, nonfoil", onclick: () => {
    if (!owned(any)) return;
    choice = {printing: "any", set: "", collector_number: "", finish: "nonfoil"}; reset(); actions();
  }});
  options.append(printing, any);
  sheet.body.append(el("p", {text: "Review the copies still needed for this tested change, then choose whether to add them to Shopping."}),
    words, options, details, problem);
  function showProblem(text) { problem.textContent = text; problem.hidden = false; }
  function reset() {
    review = null; clear(details); problem.hidden = true;
    words.textContent = vtBuyingPrinting(choice);
  }
  function actions() {
    printing.disabled = any.disabled = pending || picking || !!review;
    sheet.body.setAttribute("aria-busy", String(pending || picking));
    const buttons = [{text: pending ? saving ? "Saving..." : "Checking..." : "Review request", kind: "primary", disabled: pending || picking,
      onclick: event => preview(event.currentTarget)}, {text: "Cancel", onclick: () => sheet.close()}];
    if (review) buttons.splice(0, 1,
      {text: pending ? "Saving..." : "Add to Shopping", kind: "primary", disabled: pending,
        onclick: event => save(event.currentTarget)},
      {text: "Change request", disabled: pending, onclick: event => {if (owned(event.currentTarget)) {reset(); actions();}}});
    sheetActions(sheet, buttons);
  }
  async function preview(button) {
    if (!owned(button) || !sheet.foot.contains(button) || review) return;
    pending = true; problem.hidden = true; actions();
    try {
      const answer = await apiWrite("/api/variant/queue/preview", {test: page.test, name: row.name, choice: {...choice}});
      if (!current()) return;
      clear(details);
      if (answer.ready === false) {
        details.append(el("p", {text: answer.reason || "This card already has a queue request. Review it in Shopping."}),
          vtBuyingRequests({name: row.name, queued: answer.existing}, true),
          el("a", {class: "btn", href: "#/shopping", text: "Open Shopping"}));
        if (answer.omitted > 0) details.append(el("p", {text: `${num(answer.omitted)} additional requests omitted.`}));
        return;
      }
      const p = answer.proposal, quantity = Number(p?.quantity);
      if (answer.ready !== true || answer.test !== page.test || answer.name !== row.name || p?.name !== row.name
          || typeof answer.preview !== "string" || !answer.preview || !Number.isSafeInteger(quantity) || quantity <= 0
          || quantity > row.added || p.state !== "ready" || !answer.deck?.id || !Number.isFinite(answer.expires_in)
          || answer.expires_in <= 0 || ["printing", "set", "collector_number", "finish"].some(key => p[key] !== choice[key]))
        throw new Error("The request could not be reviewed. Check again before saving.");
      review = Object.freeze({token: answer.preview, expires: Date.now() + Math.min(answer.expires_in, 600) * 1000,
        proposal: Object.freeze({...p})});
      add(details, [el("h3", {text: "Add this request?"}),
        el("p", {text: `${plural(quantity, "copy", "copies")} of ${p.name}; ${vtBuyingPrinting(p)}; Ready to buy.`}),
        el("p", {}, "For ", el("a", {href: deckHref(answer.deck.id, answer.deck.version), text: answer.deck.title || p.for})),
        el("p", {}, "From ", el("a", {href: `#/variant?test=${page.test}`, text: "this saved test"})),
        el("p", {text: answer.basis || "Current collection, incoming copies and existing queue requests checked."}),
        warningsBox(answer.warnings, "Before buying this printing"),
        el("p", {class: "sub", text: "The request keeps this printing choice. Check a shop's current price and stock before buying."})]);
    } catch (error) { if (current()) {review = null; showProblem(error.message);} }
    finally { pending = false; if (current()) actions(); }
  }
  async function save(button) {
    if (!owned(button) || !sheet.foot.contains(button) || !review) return;
    if (Date.now() >= review.expires) {reset(); showProblem("This review expired. Review the request again."); actions(); return;}
    const accepted = review; review = null; pending = true; saving = true; page.queueBusy = true; problem.hidden = true; actions();
    try {
      const answer = await apiWrite("/api/variant/queue", {preview: accepted.token});
      if (!context()) return;
      if (answer.saved !== true || answer.test !== page.test || answer.name !== row.name
          || answer.quantity !== Number(accepted.proposal.quantity)) throw new Error("The save could not be confirmed.");
      trigger.disabled = true; trigger.textContent = "Added to Shopping";
      clear(sheet.body).append(el("p", {role: "status", text: `${plural(answer.quantity, "copy", "copies")} of ${row.name} added to Shopping.`}),
        el("a", {class: "btn", href: "#/shopping", text: "Open Shopping"}));
      sheetActions(sheet, [{text: "Done", kind: "primary", onclick: () => sheet.close()}]);
      vtRefresh(page);
    } catch (error) {
      if (!current()) return;
      clear(details);
      showProblem(error.status === 409 || error.status === 400 || error.status === 403 ? error.message
        : "The save could not be confirmed. Open Shopping to check before reviewing another request.");
      details.append(el("a", {class: "btn", href: "#/shopping", text: "Open Shopping"}));
    } finally { pending = false; saving = false; page.queueBusy = false; if (current() && sheet.body.contains(problem)) actions(); }
  }
  reset(); actions();
  return sheet;
}

function vtLivePanel(page, data) {
  const job = data.job || {};
  const bar = progressBar("Games played");
  const total = job.total || 0;
  bar.set(total ? (job.done || 0) / total : 0);
  let left = null;
  if (job.done && job.seconds && total > job.done) {
    const minutes = (job.seconds / job.done) * (total - job.done) / 60;
    left = `At most about ${minutes >= 60 ? `${Math.floor(minutes / 60)} h ${Math.round(minutes % 60)} min`
      : `${Math.max(1, Math.round(minutes))} min`} left`;
  }
  const pairs = Object.values(job.pairs || {});
  const live = job.range;
  const aheadWork = runAheadWork({ ...job, status: data.status });
  // Not a live region: it's drawn afresh on every answer; vtAnnounce says what changes.
  return el("section", { class: "vt-panel vt-live" },
    el("div", { class: "vt-live-head" }, el("span", { class: "spinner", "aria-hidden": "true" }),
      el("h2", { text: data.status === "queued" ? "Waiting to start" : "Playing" })),
    data.status === "queued" ? el("p", { text: job.ahead ? `${plural(job.ahead, "test or field run")} ahead of it.`
      : "It starts in a moment." }) : null,
    aheadWork ? el("p", { class: "sub", text: `${capitalise(aheadWork)}.` }) : null,
    bar.node,
    el("p", { class: "vt-count", text: `${thousands(job.done || 0)} of up to ${thousands(total)} games` }),
    job.next_look ? el("p", { text: `Next check at ${thousands(job.next_look)} games a deck` }) : null,
    left ? el("p", { class: "sub", text: left }) : null,
    pairs.length ? el("ul", { class: "vt-minis", "aria-label": "Each opponent" }, pairs.map((p) => {
      const mini = progressBar(`${(p.opponent && (p.opponent.title || p.opponent.id)) || "Opponent"}: games played`);
      mini.set(p.total ? p.done / p.total : 0);
      return el("li", { class: "vt-mini" },
        el("span", { class: "vt-mini-name", text: (p.opponent && (p.opponent.title || p.opponent.id)) || "Opponent" }),
        mini.node, el("span", { class: "vt-mini-n", text: `${thousands(p.done || 0)} / ${thousands(p.total || 0)}` }));
    })) : null,
    live && live.delta != null ? el("div", { class: "vt-live-range" },
      vtDiffBar(live.delta, live.low, live.high, { dashed: true, span: vtSpan(data) }), vtAxis(vtSpan(data)),
      el("p", { class: "sub", text: `Live range: ${vtPoints(live.low)} to ${vtPoints(live.high)} points, wider while games are still being played` }))
      : null,
    mayStopRuns(job) ? el("div", { class: "actions" },
      el("button", { type: "button", class: "btn btn-danger vt-stop", text: "Stop", onclick: () => vtStop(page) })) : null);
}

async function vtStop(page) {
  if (page.token !== routeToken || !vtLive(page.data) || !mayStopRuns(page.data?.job)) return;
  const profile = state.profile?.id;
  const answer = await ask("Stop this test?",
    ["The games already played are kept, and the result shows them (\"Stopped early\")."],
    [{ text: "Stop the test", kind: "danger", value: "stop" }, { text: "Keep playing", value: "keep" }]);
  if (answer !== "stop" || page.token !== routeToken || state.profile?.id !== profile || !vtLive(page.data) ||
      !mayStopRuns(page.data?.job)) return;
  try {
    const data = await apiWrite("/api/variant/stop", { test: page.test });
    if (page.token !== routeToken || state.profile?.id !== profile) return;
    vtDraw(page, data);
  } catch (e) {
    if (page.token !== routeToken || state.profile?.id !== profile) return;
    toast(e.message);
  }
}

function vtHowItWorks(data) {
  const t = data.test || {};
  const looks = t.looks || [];
  const last = looks[looks.length - 1];
  const items = [el("li", { text: "Both versions get the same shuffles (Deck Lab's deck-order patch), so only games where the change mattered differ." })];
  if (t.outcome === "stopped") items.push(el("li", { text: "It was stopped before its next check: the result shows the games played so far." }));
  else if (last && last.decision === "not_settled") items.push(el("li", { text: `It played the most games it plays (${thousands(last.games_per_opponent)} a deck) without a clear answer.` }));
  else if (last) items.push(el("li", { text: `It stopped at a planned check (${thousands(last.games_per_opponent)} games a deck).` }));
  const shares = (data.opponents || []).filter((o) => !o.dropped && !o.shared_evidence)
    .map((o) => o.paired?.saved_share).filter((x) => x != null);
  if (shares.length) {
    const share = shares.reduce((a, b) => a + b, 0) / shares.length;
    items.push(el("li", { text: share > 0
      ? `Pairing the games saved about ${pctShort(share)} of the games a test of two separate runs would need.`
      : "Pairing the games saved nothing here: the change made the games go differently from the start." }));
  } else {
    items.push(el("li", { text: "How much pairing the games saved can't be told yet." }));
  }
  const m = t.starter_mismatch || {};
  if (m.of && m.games > 0.01 * m.of) {
    items.push(el("li", { class: "vt-warn", text: `The two versions didn't get the same games (${thousands(m.games)} of ${thousands(m.of)} had another starter); the comparison is weaker than it should be.` }));
  }
  return el("details", { class: "vt-how" }, el("summary", { text: "How this test works" }), el("ul", {}, items));
}

function vtVerdictPanel(page, data) {
  const t = data.test || {};
  const looks = t.looks || [];
  const last = looks[looks.length - 1];
  const kind = VT_KINDS[data.verdict] || "info";
  const field = data.field;
  const one = !field && (data.opponents || []).length === 1 ? (data.opponents[0].paired || null) : null;
  const numbers = field || one;
  // Play more: to the next check, from a stopped test too, until the last check a test makes.
  const planned = Math.max(0, ...looks.filter((l) => !l.stopped).map((l) => l.games_per_opponent));
  const canMore = !data.error && t.outcome !== "error" && (t.needs_recheck || t.outcome === "stopped" || looks.length > 0)
    && planned < (typeof t.against === "string" ? 1600 : 3200);
  return el("section", { class: `vt-panel vt-verdict vt-${kind}` },
    el("h2", { class: "vt-words", text: data.words || (data.status === "none" ? "This test hasn't played yet" : "No verdict yet") }),
    data.error ? el("p", { class: "vt-error", text: data.error }) : null,
    numbers && numbers.delta != null ? [vtDiffBar(numbers.delta, numbers.low, numbers.high, { span: vtSpan(data) }),
      vtAxis(vtSpan(data))] : null,
    data.margin ? el("p", { class: "sub", text: `"Makes little difference" means within ${Math.round(data.margin * 100)} points of win rate` +
      (vtPopular(t) ? " against popular decks." : typeof t.against === "string" ? " against the field." : " against one deck.") }) : null,
    vtHowItWorks(data),
    el("div", { class: "actions vt-actions" },
      canMore ? el("button", { type: "button", class: "btn btn-primary", text: "Simulate more games", "data-run": true,
        onclick: () => vtMore(page) }) : null,
      vtMayEdit(data) ? el("button", { type: "button", class: "btn", text: "Back to the editor",
        onclick: (event) => vtEditorHandoff(page, data, event.currentTarget) }) : null,
      vtMayEdit(data) ? el("button", { type: "button", class: "btn", text: "Save this change",
        onclick: (event) => vtSaveChange(page, data, event.currentTarget) }) : null));
}

async function vtMore(page) {
  try {
    vtDraw(page, await apiWrite("/api/variant/more", { test: page.test }));
  } catch (e) {
    toast(e.message);
  }
}

function vtRows(data, span = vtSpan(data)) {
  const rows = data.opponents || [];
  if (!rows.length) return null;
  // A popular deck's games are in the gauntlet's own results, which the matchup page doesn't show: no link.
  const popular = vtPopular(data.test);
  return el("section", { class: "vt-rows" },
    el("h2", { text: rows.length === 1 ? "The games" : popular ? "Against each popular deck" : "Against each deck" }),
    el("p", { class: "sub", text: "How much the change moves the win rate against each deck, in points: the band is " +
      "where it probably lies, and every bar uses the same scale." }),
    el("ul", { class: "vt-list" }, rows.map((o) => {
      const p = o.paired || {};
      const ambiguous = popular && o.title && rows.some((other) => other !== o && other.title === o.title);
      const name = ambiguous && o.id ? `${o.title} (${o.id.replace(/^gauntlet:/, "")})` : o.title || o.id || "Opponent";
      const head = o.base_key && !popular ? el("a", { href: `#/matchup?key=${o.base_key}`, text: name }) : el("span", { text: name });
      if (o.dropped) {
        return el("li", { class: "vt-row vt-row-dropped" }, el("div", { class: "vt-row-name" }, head),
          el("p", { class: "sub", text: o.dropped }));
      }
      const games = p.n != null ? plural(p.n, "paired game") : plural(o.games || 0, "saved game");
      return el("li", { class: "vt-row" },
        el("div", { class: "vt-row-name" }, head,
          el("span", { class: "vt-row-n", text: o.shared_evidence ? `${games} · shared matchup` : games })),
        vtDiffBar(p.delta, p.low, p.high, { label: `${name}: difference in win rate`, span }),
        el("p", { class: "sub", text: [
          p.delta != null ? `${vtPoints(p.delta)} points (${vtPoints(p.low)} to ${vtPoints(p.high)})` : "No difference yet",
          p.same != null ? `played out the same in ${pctShort(p.same)} of games` : null].filter(Boolean).join(" · ") }));
    })), vtAxis(span));
}

const VT_GROUPS = [["colour", "By colour"], ["identity_size", "By number of colours"], ["style", "By style"],
  ["tier", "By tier"]];

/** A popular-decks test's difference by group (E3-S30: colour, number of colours, style, tier), each group a
 * row with its opponents, its difference bar on the page's scale and its range, under the caveat that every
 * range covers the sampled opponents only (data.note); null for any other test. */
function vtGroups(data, span = vtSpan(data)) {
  const groups = data.groups;
  if (!groups || !vtPopular(data.test)) return null;
  const row = (g) => {
    const name = g.label || g.key;
    const words = [g.delta != null ? `${vtPoints(g.delta)} points (${vtPoints(g.low)} to ${vtPoints(g.high)})`
      : "No difference yet", g.note || null].filter(Boolean).join(" · ");
    return el("tr", { role: "row" },
      el("th", { scope: "row", role: "rowheader", text: name }),
      el("td", { class: "vt-group-n", role: "cell" }, String(thousands(g.opponents || 0)),
        el("span", { class: "vt-group-unit", "aria-hidden": "true", text: g.opponents === 1 ? " deck" : " decks" })),
      el("td", { class: "vt-group-diff", role: "cell" },
        vtDiffBar(g.delta, g.low, g.high, { label: `${name}: difference in win rate`, span }),
        el("span", { class: "sub", text: words })));
  };
  const parts = VT_GROUPS.filter(([key]) => (groups[key] || []).length).map(([key, title]) => {
    const id = `vt-groups-${key}`;
    const head = el("thead", { role: "rowgroup" }, el("tr", { role: "row" },
      el("th", { scope: "col", role: "columnheader", text: "Group" }),
      el("th", { scope: "col", role: "columnheader", text: "Decks" }),
      el("th", { scope: "col", role: "columnheader", text: "Difference" })));
    // The scale sits under the bars' own column, so its 0 and ends line up with them.
    const foot = el("tfoot", { "aria-hidden": "true" },
      el("tr", {}, el("td", {}), el("td", {}), el("td", {}, vtAxis(span))));
    return el("div", { class: "vt-group" }, el("h3", { id, text: title }),
      el("table", { class: "vt-group-table", role: "table", "aria-labelledby": id }, head,
        el("tbody", { role: "rowgroup" }, groups[key].map(row)), foot));
  });
  if (!parts.length) return null;
  return el("section", { class: "vt-rows vt-groups", "aria-labelledby": "vt-groups-h" },
    el("h2", { id: "vt-groups-h", text: "By group" }),
    el("p", { class: "sub", text: data.note || "Each difference covers these sampled opponents only." }),
    parts);
}

/** A real saved-deck kind, including member IDs. The server's current capability still decides access. */
function vtDeckKind(id) {
  const parts = String(id || "").split("/");
  if (!parts.every(Boolean)) return null;
  const kind = parts.length === 2 ? parts[0] : parts.length === 3 ? parts[1] : null;
  return ["casual", "commander"].includes(kind) ? kind : null;
}

function vtMayEdit(data) { return data.may_edit === true && !!vtDeckKind(data.test?.base?.id); }

/** "Save this change" prepares a local editor draft; it never saves the deck. */
async function vtSaveChange(page, data, trigger) { return vtEditorHandoff(page, data, trigger, true); }

/** Both next actions check fresh editor permission. A late answer or Replace confirmation cannot change
 * a different person's draft, a replacement page/control, or a draft changed while the confirmation waited. */
async function vtEditorHandoff(page, data, trigger, apply = false) {
  const t = data.test || {};
  const base = t.base || {};
  const profile = state.profile?.id, token = routeToken, hash = location.hash;
  const current = () => !!profile && profile === state.profile?.id && page.profile === profile
    && token === routeToken && page.token === token && location.hash === hash && page.data === data
    && !!page.host?.isConnected && !!trigger?.isConnected && page.host.contains(trigger);
  if (!current() || !vtMayEdit(data) || page.handoffBusy) return;
  const version = base.version === "owned" ? "owned" : "target";
  const kind = vtDeckKind(base.id);
  const key = `draft.${profile}.${base.id}.${version}`;
  const read = () => api(`/api/deck/edit?id=${encodeURIComponent(base.id)}`);
  const permitted = view => view?.id === base.id && view.kind === kind && view.editable === true
    && view.may_save === true && view.lists?.[version] != null;
  page.handoffBusy = true; trigger.disabled = true;
  try {
    let view = await read();
    if (!current()) return;
    if (!permitted(view)) { toast("This deck can't be saved by you now. Reopen its page to check the available actions."); return; }
    if (apply) {
      const previous = local.get(key);
      if (previous) {
        const answer = await ask("Replace your unsaved changes?",
          [`Replace your unsaved changes to ${base.title} with this tested change?`],
          [{ text: "Replace them", kind: "primary", value: "replace" }, { text: "Keep my changes", value: "keep" }]);
        if (!current() || answer !== "replace") return;
        view = await read();              // permissions or the saved list can change while the sheet is open
        if (!current()) return;
        if (!permitted(view)) { toast("This deck can't be saved by you now. Reopen its page to check the available actions."); return; }
      }
      if (local.get(key) !== previous) { toast("Your draft changed. Open the editor to review it before replacing it."); return; }
      const lists = vtApplyChange(view.lists[version], (t.variant || {}).changes || {}, t.variant?.cards);
      local.set(key, JSON.stringify({ v: 1, saved: Date.now(), sha256: view.sha256, starting: false,
        base: { lists: view.lists[version], fields: pickFields(view.fields) },
        lists, fields: pickFields(view.fields), addSection: "Deck" }));
    }
    location.hash = editHref(base.id, version);
  } catch (e) {
    if (current()) toast(e.message);
  } finally {
    page.handoffBusy = false;
    if (current()) trigger.disabled = false;
  }
}

/** The current list with the tested change: retain printing rows and untested sections. Saved recipe sections
 * identify Commander additions; a missing removal or ambiguous Commander change cannot silently become a draft. */
function vtApplyChange(sections, changes, recipe = null) {
  const out = {};
  for (const [name, lines] of Object.entries(sections)) out[name] = lines.map((l) => ({ ...l }));
  const front = (n) => n.split(" // ")[0].trim();
  const commander = Array.isArray(recipe?.Commander) ? recipe.Commander : null;
  const commanderCount = (out.Commander || []).reduce((sum, line) => sum + line.qty, 0);
  let removedCommander = false;
  for (const [qty, name] of changes.remove || []) {
    let left = qty;
    for (const section of ["Commander", "Deck"]) {
      for (const line of out[section] || []) {
        if (left && front(line.name) === name) {
          const take = Math.min(left, line.qty);
          if (section === "Commander" && take) removedCommander = true;
          line.qty -= take;
          left -= take;
        }
      }
      if (out[section]) out[section] = out[section].filter((l) => l.qty > 0);
    }
    if (left) throw new Error("The saved list has changed. Open the editor to review this change.");
  }
  if (removedCommander && !commander) throw new Error("This test has no saved Commander section. Open the editor to review this change.");
  const put = (section, qty, name) => {
    if (!qty) return;
    const lines = out[section] || (out[section] = []), line = lines.find(l => front(l.name) === name);
    if (line) line.qty += qty;
    else lines.push({ qty, name });
  };
  for (const [qty, name] of changes.add || []) {
    const wanted = (commander || []).filter(([, n]) => front(n) === name).reduce((sum, [q]) => sum + q, 0);
    const already = (out.Commander || []).filter(l => front(l.name) === name).reduce((sum, l) => sum + l.qty, 0);
    const take = Math.min(qty, Math.max(0, wanted - already));
    put("Commander", take, name);
    put("Deck", qty - take, name);
  }
  if ((out.Commander || []).reduce((sum, line) => sum + line.qty, 0) !== commanderCount) {
    throw new Error("The saved Commander section has changed. Open the editor to review this change.");
  }
  return out;
}


// ------------------------------------------------------------------ the deck page's list

/** The deck page's "Tests of changes" list (under "Against the field"), or null for a deck that can't
 * be edited here (a product deck or pairing). It fills itself in from /api/variants. */
function variantTestsSection(data) {
  const s = data && data.summary;
  if (!s || s.read_only || !/^(?:[^/]+\/)?(?:casual|commander)\//.test(s.id)) return null;
  const version = data.version === "owned" ? "owned" : "target";
  const body = el("div", { class: "vt-tests-body" }, loadingBox("Loading tests of changes…", { small: true }));
  const section = el("section", { id: "sec-tests", class: "vt-tests", "aria-labelledby": "h-tests" },
    el("h2", { id: "h-tests", text: "Tests of changes" }), body);
  const token = routeToken, viewer = state.profile?.id;
  if (new URLSearchParams(location.hash.split("?")[1] || "").get("part") === "tests") {
    setTimeout(() => {
      if (token === routeToken && viewer === state.profile?.id && section.isConnected) jumpTo("sec-tests");
    }, 0);
  }
  const read = () => api(`/api/variants?id=${encodeURIComponent(s.id)}&version=${version}`).then((answer) => {
    clear(body);
    const tests = answer.tests || [];
    if (!tests.length) {
      // The editor's "Test this change" starts one.
      body.append(emptyBox("No tests of changes yet.", canEditDeck(s)
        ? el("a", { class: "btn", href: editHref(s.id, version), text: "Try a change" }) : null));
      return;
    }
    body.append(el("ul", { class: "vt-test-list" }, tests.map(test => vtTestItem(test, version))));
  }).catch((e) => {
    if (e.status === 501) section.remove();
    else clear(body).append(loadFailed("The tests", e, () => {
      if (token !== routeToken || viewer !== state.profile?.id || !section.isConnected) return;
      clear(body).append(loadingBox("Loading tests of changes…", { small: true }));
      read();
    }));
  });
  read();
  return section;
}

/** One test in the deck page's list: while it plays, "Testing: −1 A, +1 B (40%)"; once it's over, the swap-test
 * result (the change, the difference in points, its verdict pill, its range, what it was against and how many
 * games a deck), how long ago it played, and "saved" when the list today is the tested change. */
function vtTestItem(t, version) {
  const href = `#/variant?test=${t.test}`;
  const saved = t.saved ? el("span", { class: "vt-saved", text: "saved" }) : null;
  if (t.running) {
    const words = `Testing: ${vtChangeWords(t.changes).join(", ")}` + (t.total ? ` (${pctShort((t.done || 0) / t.total)})` : "");
    return el("li", { class: "vt-test-item" }, el("a", { href, text: words }), saved);
  }
  const against = t.against === "field" ? "the field" : t.against === "gauntlet" ? "popular decks" : t.against;
  const how = t.needs_recheck ? "needs a new check" : { stopped: "stopped early", error: "couldn't finish" }[t.verdict]
    || (t.delta == null ? "not settled" : null);
  const facts = [`against ${against}`, t.games_per_opponent ? `${thousands(t.games_per_opponent)} games a deck` : null, how];
  const basis = version ? `Forge simulation · 1v1 · ${listName(version)}` : "Forge simulation · 1v1";
  return el("li", { class: "vt-test-item" },
    el("a", { href, class: "vt-test-link" }, el("span", { class: "sub", text: basis }),
      swapResult({ changes: t.changes, delta: t.delta, low: t.low, high: t.high,
      verdict: t.verdict, gamesText: facts.filter(Boolean).join(" · ") })),
    freshnessBadge(t.when, { size: "row" }), saved);
}


// ------------------------------------------------------------------ the editor's Test row and sheet

/** {name: copies} over the sections that play (the deck and the commander), or the sideboard. */
function vtTally(sections, names) {
  const out = new Map();
  for (const name of names) {
    for (const line of (sections && sections[name]) || []) out.set(line.name, (out.get(line.name) || 0) + line.qty);
  }
  return out;
}

function vtSameTally(a, b) {
  if (a.size !== b.size) return false;
  for (const [k, v] of a) if (b.get(k) !== v) return false;
  return true;
}

/** Whether "Test this change" applies to the editor now: {show, ok, why}. */
function vtTestState(ed) {
  if (!ed || ed.mode !== "edit" || !ed.hasFileList) return { show: false };
  const plays = ["Commander", "Deck"];
  const mainChanged = !vtSameTally(vtTally(ed.lists, plays), vtTally(ed.base.lists, plays));
  const sideChanged = !vtSameTally(vtTally(ed.lists, ["Sideboard"]), vtTally(ed.base.lists, ["Sideboard"]));
  if (!mainChanged) return sideChanged ? { show: true, ok: false, why: VT_SIDEBOARD } : { show: false };
  const kind = currentKind();
  if (mainCount(ed.lists, kind) !== mainCount(ed.base.lists, kind)) return { show: true, ok: false, why: VT_SIZE };
  return { show: true, ok: true, why: null };
}

/** The editor Forge panel's Test row (made once; vtSyncTestRow updates it). */
function vtTestRow() {
  const button = el("button", { type: "button", class: "btn vt-test-btn", text: "Test this change", onclick: () => vtOpenTestSheet() });
  const why = el("span", { class: "vt-test-why" });
  const row = el("div", { class: "vt-test-row", hidden: true }, button, why);
  row.vt = { button, why };
  return row;
}

function vtSyncTestRow(row) {
  if (!row || !row.vt) return;
  const found = vtTestState(editor);
  row.hidden = !found.show;
  row.vt.button.disabled = !found.ok;
  row.vt.why.textContent = found.why || "";
  row.vt.why.hidden = !found.why;
  if (found.why) row.vt.button.setAttribute("aria-describedby", "vt-test-why");
  row.vt.why.id = "vt-test-why";
}

/** What the editor's draft changes, by name: {remove: [[qty, name]], add: [...]}. */
function vtDraftChanges(ed) {
  const plays = ["Commander", "Deck"];
  const before = vtTally(ed.base.lists, plays);
  const after = vtTally(ed.lists, plays);
  const remove = [], added = [];
  for (const [name, n] of before) if (n > (after.get(name) || 0)) remove.push([n - (after.get(name) || 0), name]);
  for (const [name, n] of after) if (n > (before.get(name) || 0)) added.push([n - (before.get(name) || 0), name]);
  return { remove, add: added };
}

/** #/edit?…&test=change: what the deck page's "Test this swap" opens (deck-swaps.js testReplacementSwap),
 * the editor with the swap as its draft and this sheet open, or the reason it can't be tested. The address
 * loses test=, so going back or reloading doesn't open it again. */
function vtOpenTestFromRoute(params, id) {
  const ed = editor;
  if (params.get("test") !== "change" || !ed || ed.mode !== "edit" || ed.id !== id || ed.entryHash !== location.hash) return;
  const previousHash = location.hash, canonicalHash = editHref(ed.id, ed.version);
  history.replaceState(history.state, "", canonicalHash);
  canonicalEditorPaneHash(ed, previousHash, canonicalHash);
  const found = vtTestState(ed);
  if (found.ok) vtOpenTestSheet();
  else toast(found.why || "This draft makes no change to test.");
}

/** The Testing page can hand this editor a saved non-standard sample, scoped to this deck and list. */
function vtSavedSampleChoice(ed) {
  const { path, params } = parseHash();
  const sample = params.get("gsample");
  if (path === "edit" && params.get("id") === ed.id && params.get("v") === ed.version &&
      GT_SAMPLE_RE.test(sample)) return `${VT_POPULAR}:${sample}`;
  return null;
}

function closeVariantTestSheets() {
  for (const sheet of vtTestSheets) sheet.close();
}

async function vtOpenTestSheet() {
  const ed = editor;
  if (!ed || !vtTestState(ed).ok) return;
  const sheet = openSheet("Simulate this change", { wide: true, onClose: () => vtTestSheets.delete(sheet) });
  vtTestSheets.add(sheet);
  sheet.dialog.classList.add("vt-sheet");
  const token = routeToken, hash = location.hash;
  const current = () => !sheet.closed && sheet.dialog.isConnected && editor === ed && routeToken === token && location.hash === hash &&
    state.profile?.id === ed.profile;
  const kind = currentKind();
  const savedSample = vtSavedSampleChoice(ed);
  const sampleCaption = el("span", { text: "Saved popular-deck sample" });
  const pick = { against: savedSample || "field", mode: null, estimate: null };
  let preferredChecked = Boolean(savedSample), explicitOpponent = false;
  const againstHost = el("div", { class: "vt-sheet-part" });
  const howHost = el("div", { class: "vt-sheet-part" });
  const problem = el("p", { class: "vt-error", role: "status", hidden: true });
  add(sheet.body, [vtChips(vtDraftChanges(ed)),
    el("h3", { text: "Test against" }), againstHost,
    howHost, problem, runsAllowed() ? null : el("p", { class: "run-blocked", text: runGate().why })]);
  let library = state.library;
  if (!library) {
    try {
      library = cacheLibrary(await api("/api/decks"));
      if (!library || !current()) return;
    } catch (e) {
      // Not an empty library: say so, with Try again (the sheet opened afresh), and no Start.
      if (!current()) return;
      clear(sheet.body).append(loadFailed("The decks to test against", e, () => {
        if (current()) { sheet.close(); vtOpenTestSheet(); }
      }));
      sheetActions(sheet, [{ text: "Cancel", onclick: () => sheet.close() }]);
      return;
    }
  }
  const others = (library.decks || []).filter((d) => !d.error && d.id !== ed.id && (d.kind === "commander") === (kind === "commander")
    && !d.id.startsWith(BOX_PREFIX));
  const select = el("select", { id: "vt-against", "aria-label": "The deck to test against",
    onchange: () => selectAgainst(select.value) },
  others.map((d) => el("option", { value: d.id, text: d.title })));
  const radio = (name, value, text, checked, choose) => el("label", { class: "vt-choice" },
    el("input", { type: "radio", name, value, checked: checked || null, onclick: choose, onchange: choose }), el("span", {}, text));
  // The standard sample is offered when its estimate says it's available. The handed-off sample stays
  // visible when unavailable so its estimate can explain the problem.
  let field = { opponents: 0, available: true }, popular = null;
  function size(estimate) {
    const decks = plural(estimate.opponents, "deck");
    return estimate.distinct_matchups != null && estimate.distinct_matchups < estimate.opponents
      ? `${decks}, ${plural(estimate.distinct_matchups, "distinct matchup")}` : decks;
  }
  const named = (value) => value !== "field" && value !== VT_POPULAR && value !== savedSample;
  let asked = 0, fieldAsked = 0, starting = false;
  const sampleReady = () => pick.estimate?.available && pick.estimate.against === savedSample && pick.estimate.opponents > 0;
  const canStart = () => runsAllowed() && !starting && (preferredChecked || explicitOpponent)
    && (pick.against !== "field" || field.available)
    && (pick.against !== savedSample || sampleReady());
  sheetActions(sheet, [{ text: "Start", kind: "primary", value: "start", onclick: start, disabled: !canStart() },
    { text: "Cancel", onclick: () => sheet.close() }]);
  const startButton = sheet.foot.querySelector('[data-action="start"]');
  const syncStart = () => { startButton.disabled = !canStart(); };

  function selectAgainst(value) {
    // Activating the already-selected radio is a choice too. A changed radio can fire both events.
    if (explicitOpponent && pick.against === value) return;
    explicitOpponent = true;
    pick.against = value;
    select.disabled = !named(value);
    refresh();
  }

  function drawAgainst() {
    const choose = (value) => () => selectAgainst(value);
    add(clear(againstHost), [
      popular ? radio("vt-against", VT_POPULAR, `Against popular decks (${size(popular)})`,
        pick.against === VT_POPULAR, choose(VT_POPULAR)) : null,
      savedSample ? radio("vt-against", savedSample, sampleCaption, pick.against === savedSample, choose(savedSample)) : null,
      radio("vt-against", "field", field.available ? `Household field (${size(field)})` : "Household field (unavailable)",
        pick.against === "field", choose("field")),
      others.length ? radio("vt-against", "deck", "One deck:", named(pick.against),
        () => selectAgainst(select.value)) : null,
      others.length ? select : null]);
    select.disabled = !named(pick.against);
    const fieldInput = againstHost.querySelector('input[value="field"]');
    if (fieldInput && !field.available) fieldInput.disabled = true;
  }
  async function estimateFor(against) {
    const fieldRequest = against === "field" ? ++fieldAsked : 0;
    const est = await api(`/api/variant/estimate?id=${encodeURIComponent(ed.id)}&version=${ed.version}` +
      `&against=${encodeURIComponent(against)}`);
    if (fieldRequest && fieldRequest === fieldAsked && current()) {
      field = est;
      drawAgainst();
    }
    return est;
  }
  const showProblem = (text, waiting = false) => {
    problem.textContent = text || "";
    problem.hidden = !text;
    problem.classList.toggle("vt-error", !waiting);
  };
  // With a saved sample selected first, still fill in the field's own choice.
  if (savedSample) estimateFor("field").catch(() => {});
  // Asked once as the sheet opens: whether popular decks can be offered at all (a catalogue built on the PC).
  estimateFor(VT_POPULAR).then((est) => {
    if (!current() || !est?.available || !est.opponents) return;
    popular = est;
    if (!savedSample && !explicitOpponent) {
      pick.against = VT_POPULAR;
      drawAgainst();
      refresh();
      return;
    }
    drawAgainst();
  }).catch(() => {}).finally(() => {
    if (current()) { preferredChecked = true; syncStart(); }
  });
  function drawHow(est) {
    const times = est || {};
    const maxAhead = (times.max && times.max.ahead) || 1600;
    if (!pick.mode) pick.mode = times.default || (kind === "commander" ? "quick" : "ahead");
    // The run vocabulary (MU-05): Quick look or Settle it, each with its one time estimate.
    const options = [
      { id: "quick", title: "Quick look", sub: `${thousands((times.max && times.max.quick) || 200)} games a deck: a first idea.`,
        time: vtMinutes(times.quick, false) },
      { id: "ahead", title: "Settle it", sub: `Plays until it's clear whether the change helps (up to ` +
        `${thousands(maxAhead)} games a deck).`, time: vtMinutes(times.ahead, true) },
    ];
    clear(howHost).append(runChoiceControl(options, pick.mode, (mode) => { pick.mode = mode; }, { label: "How long to play" }).node);
  }
  async function refresh() {
    const against = pick.against, request = ++asked;
    const selected = () => current() && request === asked;
    pick.estimate = null;
    showProblem(against === savedSample ? "Checking the saved sample…" : null, true);
    syncStart();
    try {
      const est = await estimateFor(against);
      if (!selected()) return;
      pick.estimate = est;
      showProblem(null);
      if (against === "field" && !est.available) {
        if (!explicitOpponent) {
          const fallback = popular ? VT_POPULAR : others[0]?.id;
          if (fallback) { pick.against = fallback; drawAgainst(); refresh(); return; }
        }
        showProblem(est.problem || "The household field is unavailable.");
      } else if (against === savedSample) {
        sampleCaption.textContent = sampleReady() ? `Saved popular-deck sample (${size(est)})`
          : "Saved popular-deck sample";
        if (!sampleReady()) showProblem(est.problem || "This saved sample is unavailable.");
      } else if (against === VT_POPULAR && !est.available) {
        showProblem(est.problem || "There are no popular decks to test against.");
      }
      drawHow(est);
    } catch (e) {
      if (!selected()) return;
      if (against === savedSample) showProblem(e.message || "Couldn't check the saved sample.");
      drawHow(null);
    } finally {
      if (selected()) syncStart();
    }
  }
  drawAgainst();
  drawHow(null);
  refresh();
  async function start() {
    if (!current() || !startButton.isConnected || !canStart()) return;
    const against = named(pick.against) ? { id: pick.against, version: "target" } : pick.against;
    starting = true;
    syncStart();
    showProblem(null);
    try {
      const answer = await apiWrite("/api/variant/run", { id: ed.id, version: ed.version, list: sendList(ed.lists),
        against, mode: pick.mode || "ahead" });
      const id = answer.test && answer.test.test;
      if (typeof syncRunsPill === "function") syncRunsPill(true);     // runs-pill.js: the top bar's run activity
      if (!current()) return;
      clear(sheet.body).append(el("p", { text: "The test has started. It goes on while you keep editing, and its page shows how it's going." }),
        vtChips(vtDraftChanges(ed)));
      sheetActions(sheet, [{ text: "Keep editing", kind: "primary", onclick: () => sheet.close() },
        id ? { text: "See the test", onclick: () => {
          if (current()) { sheet.close(); location.hash = `#/variant?test=${id}`; }
        } } : null]);
    } catch (e) {
      if (current()) showProblem(e.message);
    } finally {
      starting = false;
      if (current()) syncStart();
    }
  }
}
