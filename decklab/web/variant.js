/* Deck Lab's page: tests of changes (simulation wave 3's R15, forge-trial/sim-wave3-contract.md
section 11.6): the test page (#/variant?test=<id>), the editor's "Test this change" row and sheet,
and the deck page's "Tests of changes" list. Every class here starts with "vt-".

New tests compare the saved list with the editor proposal in paired 1v1 games against
the format's standard outside opponents. Earlier named-opponent, field, and custom-sample
results retain their tested lists and per-opponent evidence. */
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
  const focused = document.activeElement;
  const hadFocus = page.host.contains(focused);
  const held = hadFocus ? focused.getAttribute("data-vt-focus") : null;
  const open = [".vt-tested-list", ".vt-how"].filter(selector => page.host.querySelector(selector)?.open);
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
  const back = crumb(`${deckHref(base.id, "target")}&tab=analysis&part=tests`, base.title || "Deck analysis");
  back.querySelector("a").setAttribute("data-vt-focus", "deck");
  clear(page.host);
  add(page.host, [
    back,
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
  for (const selector of open) {
    const detail = page.host.querySelector(selector);
    if (detail) detail.open = true;
  }
  if (focusPage) afterRender();
  if (hadFocus) {
    const target = held && [...page.host.querySelectorAll("[data-vt-focus]")]
      .find(control => control.getAttribute("data-vt-focus") === held && !control.disabled);
    if (target) target.focus({ preventScroll: true });
    else {
      const heading = page.host.querySelector(".vt-live h2") || page.host.querySelector(".vt-words");
      heading?.setAttribute("tabindex", "-1");
      heading?.focus();
    }
  }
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
    vtDraw(page, data, !timer);
  } catch (e) {
    if (!current()) return;
    if (e.status === 403 || e.status === 404) {
      page.data = null;
      setTitle("Test of a change");
      if (page.problem) page.problem.textContent = "";
      if (page.announcer) page.announcer.textContent = "";
      clear(page.host).append(loadFailed("This test", e, () => vtRefresh(page)));
      return;
    }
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

/** The card counts stored with the tested proposal. Older results may only have the change summary. */
function vtTestedList(test) {
  const cards = test?.variant?.cards;
  if (!Array.isArray(cards?.Main) || !cards.Main.length) return null;
  const sections = [["Commander", cards.Commander], ["Main deck", cards.Main]];
  const valid = row => Array.isArray(row) && row.length === 2 && Number.isSafeInteger(row[0])
    && row[0] > 0 && typeof row[1] === "string" && row[1].trim();
  if (sections.some(([, rows]) => !Array.isArray(rows) || !rows.every(valid))) return null;
  return el("details", { class: "vt-tested-list" },
    el("summary", { text: "Tested proposed list", "data-vt-focus": "tested-list" }),
    sections.filter(([, rows]) => rows.length).map(([title, rows]) => el("section", {},
      el("h3", { text: title }), el("ul", {}, rows.map(([count, name]) => el("li", { text: `${count} × ${name}` }))))));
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
    data.status === "queued" ? el("p", { text: job.ahead ? `${plural(job.ahead, "run")} ahead of it.`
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
    vtTestedList(data.test),
    mayStopRuns(job) ? el("div", { class: "actions" },
      el("button", { type: "button", class: "btn btn-danger vt-stop", "data-vt-focus": "stop", disabled: page.stopBusy,
        text: "Stop", onclick: (event) => vtStop(page, event.currentTarget) })) : null);
}

async function vtStop(page, trigger = null) {
  if (page.stopBusy || page.token !== routeToken || !vtLive(page.data) || !mayStopRuns(page.data?.job)
      || (trigger && !trigger.isConnected)) return;
  const profile = state.profile?.id;
  const handle = page.data.job?.stop_handle;
  const current = () => page.token === routeToken && state.profile?.id === profile;
  page.stopBusy = true;
  try {
    const answer = await ask("Stop this test?",
      ["The games already played are kept, and the result shows them (\"Stopped early\")."],
      [{ text: "Stop the test", kind: "danger", value: "stop" }, { text: "Keep playing", value: "keep" }]);
    if (answer !== "stop" || !current() || !vtLive(page.data) || !mayStopRuns(page.data?.job)) return;
    if (page.data.job?.stop_handle !== handle) {
      toast("This run changed while you were confirming. Check its current progress before stopping.");
      return;
    }
    const data = await apiWrite("/api/variant/stop", { test: page.test, ...(handle ? { stop_handle: handle } : {}) });
    if (!current()) return;
    vtDraw(page, data);
  } catch (e) {
    if (current()) toast(e.message);
  } finally {
    page.stopBusy = false;
    const stop = page.host?.querySelector(".vt-stop");
    if (stop && current() && mayStopRuns(page.data?.job)) stop.disabled = false;
  }
}

function vtHowItWorks(data) {
  const t = data.test || {};
  const looks = t.looks || [];
  const last = looks[looks.length - 1];
  const items = [el("li", { text: "Forge reuses the game seeds for both lists. The paired estimate uses games with matching game numbers and starting order." })];
  if (t.outcome === "stopped") items.push(el("li", { text: "It was stopped before its next check: the result shows the games played so far." }));
  else if (last && last.decision === "not_settled") items.push(el("li", { text: `It played the most games it plays (${thousands(last.games_per_opponent)} a deck) without a clear answer.` }));
  else if (last) items.push(el("li", { text: `It stopped at a planned check (${thousands(last.games_per_opponent)} games a deck).` }));
  const shares = (data.opponents || []).filter(o => !o.dropped && !o.shared_evidence && o.paired?.n > 0)
    .map(o => o.paired.saved_share).filter(Number.isFinite);
  if (shares.length) {
    const share = shares.reduce((a, b) => a + b, 0) / shares.length;
    items.push(el("li", { text: share > 0
      ? `Pairing the games saved about ${pctShort(share)} of the games a test of two separate runs would need, on average across matchups with an estimate.`
      : "On average, pairing left the estimated range as wide or wider across the matchups with an estimate." }));
  } else {
    items.push(el("li", { text: "Pairing savings are still unknown for these matchups." }));
  }
  const m = t.starter_mismatch || {};
  if (m.of && m.games > 0.01 * m.of) {
    items.push(el("li", { class: "vt-warn", text: `${thousands(m.games)} of ${thousands(m.of)} matching game numbers had different or unknown starters and were excluded.` }));
  }
  return el("details", { class: "vt-how" },
    el("summary", { text: "How this test works", "data-vt-focus": "how" }), el("ul", {}, items));
}

function vtVerdictPanel(page, data) {
  const t = data.test || {};
  const looks = t.looks || [];
  const kind = VT_KINDS[data.verdict] || "info";
  const field = data.field;
  const one = !field && (data.opponents || []).length === 1 ? (data.opponents[0].paired || null) : null;
  const numbers = field || one;
  // Play more: to the next check, from a stopped test too, until the last check a test makes.
  const planned = Math.max(0, ...looks.filter((l) => !l.stopped).map((l) => l.games_per_opponent));
  const canMore = data.may_extend === true && !data.error && t.outcome !== "error"
    && (t.needs_recheck || t.outcome === "stopped" || looks.length > 0)
    && planned < 1600;
  return el("section", { class: `vt-panel vt-verdict vt-${kind}` },
    el("h2", { class: "vt-words", text: data.words || (data.status === "none" ? "This test hasn't played yet" : "No verdict yet") }),
    data.error ? el("p", { class: "vt-error", text: data.error }) : null,
    numbers && numbers.delta != null ? [vtDiffBar(numbers.delta, numbers.low, numbers.high, { span: vtSpan(data) }),
      vtAxis(vtSpan(data))] : null,
    data.margin ? el("p", { class: "sub", text: `"Makes little difference" means within ${Math.round(data.margin * 100)} points of win rate` +
      (vtPopular(t) ? " against popular decks." : typeof t.against === "string" ? " against the field." : " against one deck.") }) : null,
    vtTestedList(t),
    vtHowItWorks(data),
    el("div", { class: "actions vt-actions" },
      canMore ? el("button", { type: "button", class: "btn btn-primary", text: "Simulate more games", "data-run": true,
        "data-vt-focus": "more", disabled: page.moreBusy, onclick: event => vtMore(page, event.currentTarget) }) : null,
      vtMayEdit(data) ? el("button", { type: "button", class: "btn", text: "Back to the editor", "data-vt-focus": "edit",
        onclick: (event) => vtEditorHandoff(page, data, event.currentTarget) }) : null,
      vtMayEdit(data) && vtChangeWords(t.variant?.changes).length
        ? el("button", { type: "button", class: "btn", text: "Review tested change in editor", "data-vt-focus": "apply",
        onclick: (event) => vtSaveChange(page, data, event.currentTarget) }) : null));
}

async function vtMore(page, trigger) {
  if (page.moreBusy || !trigger?.isConnected || !page.host?.contains(trigger) || !runsAllowed()) return;
  const profile = state.profile?.id;
  const current = () => page.token === routeToken && state.profile?.id === profile;
  page.moreBusy = true; trigger.disabled = true;
  try {
    const data = await apiWrite("/api/variant/more", { test: page.test });
    if (current()) vtDraw(page, data);
  } catch (e) {
    if (current()) toast(e.message);
  } finally {
    page.moreBusy = false;
    const more = page.host.querySelector('[data-vt-focus="more"]');
    if (current() && more) {
      delete more.dataset.runBlocked;
      more.disabled = false;
      syncRunControls(more);
    }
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
      const head = o.base_key && !popular ? el("a", { href: `#/matchup?key=${o.base_key}`, text: name,
        "data-vt-focus": `opponent:${o.base_key}` }) : el("span", { text: name });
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
          p.delta != null ? `${vtPoints(p.delta)} points (${vtPoints(p.low)} to ${vtPoints(p.high)})` : "No difference estimate yet",
          p.same != null ? `same outcome and length in ${pctShort(p.same)} of pairs` : null].filter(Boolean).join(" · ") }));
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

function vtMayEdit(data) { return data.may_edit === true && data.test?.base?.version !== "owned" && !!vtDeckKind(data.test?.base?.id); }

/** "Review tested change in editor" prepares a local editor draft. */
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
  const version = "target";
  const kind = vtDeckKind(base.id);
  const key = `draft.${profile}.${base.id}.${version}`;
  const read = () => api(`/api/deck/edit?id=${encodeURIComponent(base.id)}`);
  const permitted = view => view?.id === base.id && view.kind === kind && view.editable === true
    && view.may_save === true && view.lists?.[version] != null;
  const sameBase = view => !apply || !/^[a-f0-9]{64}$/.test(base.card_sha || "")
    || view.forge_lists?.[version] === base.card_sha;
  const changedList = "The current deck differs from the tested list. Open the editor to review your change.";
  page.handoffBusy = true; trigger.disabled = true;
  try {
    let view = await read();
    if (!current()) return;
    if (!permitted(view)) { toast("This deck can't be saved by you now. Reopen its page to check the available actions."); return; }
    if (!sameBase(view)) { toast(changedList); return; }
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
        if (!sameBase(view)) { toast(changedList); return; }
      }
      if (local.get(key) !== previous) { toast("Your draft changed. Open the editor to review it before replacing it."); return; }
      const lists = vtApplyChange(view.lists[version], (t.variant || {}).changes || {}, t.variant?.cards);
      const stored = local.set(key, JSON.stringify({ v: 1, saved: Date.now(), sha256: view.sha256, starting: false,
        base: { lists: view.lists[version], fields: pickFields(view.fields) },
        lists, fields: pickFields(view.fields), addSection: "Deck" }));
      if (!stored) { toast("The tested change couldn't be kept on this device. Open the editor to make the change."); return; }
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
  const removedRows = new Map();
  let removedCommander = false;
  for (const [qty, name] of changes.remove || []) {
    let left = qty;
    for (const section of ["Commander", "Deck"]) {
      for (const line of out[section] || []) {
        if (left && front(line.name) === name) {
          const take = Math.min(left, line.qty);
          if (section === "Commander" && take) removedCommander = true;
          if (!removedRows.has(name)) removedRows.set(name, []);
          removedRows.get(name).push({ ...line, qty: take });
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
    const lines = out[section] || (out[section] = []);
    // When a card trades sections, move its original printing and double-faced name with it.
    for (const removed of removedRows.get(name) || []) {
      const take = Math.min(qty, removed.qty);
      if (take) lines.push({ ...removed, qty: take });
      removed.qty -= take;
      qty -= take;
    }
    if (!qty) return;
    const line = lines.find(l => front(l.name) === name);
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

function variantTestsVisible(data) {
  const s = data && data.summary;
  return !!s && !s.read_only && /^(?:[^/]+\/)?(?:casual|commander)\//.test(s.id);
}

function variantEditLink(data) {
  if (!variantTestsVisible(data) || !state.profile || !canEditDeck(data.summary)) return null;
  return el("a", { class: "btn", href: editHref(data.summary.id, data.version), text: "Test a proposed change" });
}

/** Saved change tests, including paired results for earlier deck revisions. */
function variantTestsSection(data) {
  if (!variantTestsVisible(data)) return null;
  const s = data.summary;
  const version = data.version === "owned" ? "owned" : "target";
  const body = el("div", { class: "vt-tests-body" }, loadingBox("Loading tests of changes…", { small: true }));
  const section = el("section", { id: "sec-tests", class: "vt-tests", "aria-labelledby": "h-tests" },
    el("h2", { id: "h-tests", class: "sr-only", text: "Saved change tests" }), body);
  const token = routeToken, viewer = state.profile?.id;
  const current = () => token === routeToken && viewer === state.profile?.id && section.isConnected;
  const read = () => api(`/api/variants?id=${encodeURIComponent(s.id)}&version=${version}`).then((answer) => {
    if (!current()) return;
    clear(body);
    const tests = answer.tests || [];
    if (!tests.length) {
      body.append(emptyBox("No tests of changes yet."));
      return;
    }
    body.append(el("ul", { class: "vt-test-list" }, tests.map(test => vtTestItem(test, test.version || version))));
  }).catch((e) => {
    if (!current()) return;
    if (e.status === 501) section.remove();
    else clear(body).append(loadFailed("The tests", e, () => {
      if (!current()) return;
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
    el("a", { href, class: "vt-test-link" }, el("span", { class: "link-label", text: basis }),
      swapResult({ changes: t.changes, delta: t.delta, low: t.low, high: t.high,
      verdict: t.verdict, gamesText: facts.filter(Boolean).join(" · ") })),
    freshnessBadge(t.when, { size: "row" }), saved);
}


// ------------------------------------------------------------------ the editor's Test row and sheet

/** Forge compares card names and quantities within each playable section. */
function vtTally(sections, section) {
  const out = new Map();
  for (const line of sections?.[section] || []) out.set(line.name, (out.get(line.name) || 0) + line.qty);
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
  if (ed.space && (!state.profile || ed.space !== ownSpace())) return { show: false };
  const changed = section => !vtSameTally(vtTally(ed.lists, section), vtTally(ed.base.lists, section));
  const mainChanged = changed("Commander") || changed("Deck");
  const sideChanged = changed("Sideboard");
  if (!mainChanged) return sideChanged ? { show: true, ok: false, why: VT_SIDEBOARD } : { show: false };
  const kind = currentKind();
  if (mainCount(ed.lists, kind) !== mainCount(ed.base.lists, kind)) return { show: true, ok: false, why: VT_SIZE };
  if (sectionCount(ed.lists, ["Commander"]) !== sectionCount(ed.base.lists, ["Commander"])) {
    return { show: true, ok: false, why: "Keep the same number of commanders to test a change" };
  }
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
function vtDraftChanges(ed, section) {
  const before = vtTally(ed.base.lists, section);
  const after = vtTally(ed.lists, section);
  const remove = [], added = [];
  for (const [name, n] of before) if (n > (after.get(name) || 0)) remove.push([n - (after.get(name) || 0), name]);
  for (const [name, n] of after) if (n > (before.get(name) || 0)) added.push([n - (before.get(name) || 0), name]);
  return { remove, add: added };
}

/** Two cards trading sections within the same list change who starts in the command zone. */
function vtDraftChips(ed) {
  const commander = vtDraftChanges(ed, "Commander"), main = vtDraftChanges(ed, "Deck");
  if (!commander.remove.length && !commander.add.length) return vtChips(main);
  return el("div", {}, el("h3", { text: "Commander change" }), vtChips(commander),
    main.remove.length || main.add.length ? [el("h3", { text: "Main deck change" }), vtChips(main)] : null);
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

function closeVariantTestSheets() {
  for (const sheet of vtTestSheets) sheet.close();
}

function vtOpenTestSheet() {
  const ed = editor;
  if (!ed || !vtTestState(ed).ok) return;
  const sheet = openSheet("Simulate this change", { wide: true, onClose: () => vtTestSheets.delete(sheet) });
  vtTestSheets.add(sheet);
  sheet.dialog.classList.add("vt-sheet");
  const token = routeToken, hash = location.hash;
  const current = () => !sheet.closed && sheet.dialog.isConnected && editor === ed && routeToken === token && location.hash === hash &&
    state.profile?.id === ed.profile;
  const kind = currentKind();
  const baseline = editorSavedForgeFingerprint(ed);
  const proposal = sendList(ed.lists), signature = listSignature(proposal), changes = vtDraftChips(ed);
  let estimate = null, mode = null, starting = false, unconfirmed = false;
  sheet.beforeDismiss = () => !starting;
  const opponents = el("p", { class: "sub" });
  const howHost = el("div", { class: "vt-sheet-part" });
  const problem = el("p", { class: "vt-error", role: "status", tabindex: "-1", hidden: true });
  add(sheet.body, [changes,
    el("h3", { text: "Standard outside opponents" }), opponents,
    howHost, problem]);
  const ready = () => baseline && !starting && !unconfirmed && estimate?.available === true && estimate.opponents > 0;
  sheetActions(sheet, [{ text: "Start", kind: "primary", value: "start", onclick: start, disabled: true },
    { text: "Cancel", value: "cancel", onclick: () => sheet.dismiss() }]);
  const startButton = sheet.foot.querySelector('[data-action="start"]');
  const cancelButton = sheet.foot.querySelector('[data-action="cancel"]');
  startButton.setAttribute("data-run", "");
  const syncStart = () => {
    if (!startButton.isConnected) return;
    delete startButton.dataset.runBlocked;
    startButton.disabled = !ready();
    cancelButton.disabled = starting;
    syncRunControls(startButton);
  };

  const showProblem = (text, waiting = false) => {
    problem.textContent = text || "";
    problem.hidden = !text;
    problem.classList.toggle("vt-error", !waiting);
  };
  function drawHow(est) {
    const times = est || {};
    const maxAhead = (times.max && times.max.ahead) || 1600;
    const selected = mode || times.default || (kind === "commander" ? "quick" : "ahead");
    // The run vocabulary (MU-05): Quick look or Settle it, each with its one time estimate.
    const options = [
      { id: "quick", title: "Quick look", sub: `${thousands((times.max && times.max.quick) || 200)} games a deck: a first idea.`,
        time: vtMinutes(times.quick, false) },
      { id: "ahead", title: "Settle it", sub: `Plays until it's clear whether the change helps (up to ` +
        `${thousands(maxAhead)} games a deck).`, time: vtMinutes(times.ahead, true) },
    ];
    clear(howHost).append(runChoiceControl(options, selected, (value) => { mode = value; }, { label: "How long to play" }).node);
  }
  async function refresh() {
    estimate = null;
    opponents.textContent = "";
    showProblem("Checking opponents…", true);
    syncStart();
    try {
      const answer = await api(`/api/variant/estimate?id=${encodeURIComponent(ed.id)}&version=${ed.version}&against=${VT_POPULAR}`);
      if (!current()) return;
      if (answer?.against !== VT_POPULAR || !Number.isSafeInteger(answer.opponents) || answer.opponents < 0
          || ((answer.available || answer.sample != null) && !/^sample:[a-f0-9]{12}$/.test(answer.sample || ""))) {
        throw new Error("The PC did not confirm the standard outside opponents.");
      }
      estimate = answer;
      if (answer.available && answer.opponents > 0) {
        const distinct = answer.distinct_matchups != null && answer.distinct_matchups < answer.opponents
          ? ` (${plural(answer.distinct_matchups, "distinct matchup")})` : "";
        opponents.textContent = `Both lists play the same 1v1 games against ${plural(answer.opponents, "deck")}${distinct}.`;
        showProblem(baseline ? null : "Reopen the editor to load the saved list for this test.");
      } else showProblem(answer.problem || "No standard outside opponents are available for this test.");
      drawHow(answer);
    } catch (e) {
      if (!current()) return;
      showProblem(e.message || "Couldn't check these opponents.");
      problem.append(" ", el("button", { type: "button", class: "btn btn-quiet btn-inline", text: "Try again",
        onclick: () => { if (current()) refresh(); } }));
    } finally {
      if (current()) syncStart();
    }
  }
  drawHow(null);
  refresh();
  async function start() {
    if (!current() || !startButton.isConnected || !ready() || !runsAllowed()) return;
    if (editorSavedForgeFingerprint(ed) !== baseline || listSignature(ed.lists) !== signature) {
      estimate = null;
      showProblem("The draft changed after you opened this test. Reopen the test to review the latest draft.");
      syncStart();
      problem.focus();
      return;
    }
    const focused = document.activeElement === startButton;
    starting = true;
    syncStart();
    showProblem(null);
    try {
      const selected = estimate;
      const answer = await apiWrite("/api/variant/run", { id: ed.id, version: ed.version, list: proposal,
        against: VT_POPULAR, expected_card_sha: baseline, expected_sample: selected.sample,
        mode: mode || selected.default || (kind === "commander" ? "quick" : "ahead") });
      const id = answer?.test?.test;
      if (!/^[a-f0-9]{64}$/.test(id || "")) throw new ApiError(0, "Missing test receipt.");
      if (typeof syncRunsPill === "function") syncRunsPill(true);     // runs-pill.js: the top bar's run activity
      if (!current()) return;
      clear(sheet.body).append(el("p", { text: "Your test was submitted. Its page tracks progress while you keep editing." }), changes);
      sheetActions(sheet, [{ text: "Keep editing", kind: "primary", onclick: () => sheet.close() },
        { text: "See the test", onclick: () => {
          if (current()) { sheet.close(); location.hash = `#/variant?test=${id}`; }
        } }]);
    } catch (e) {
      unconfirmed = !Number.isInteger(e.status) || e.status < 400 || e.status >= 500;
      if (unconfirmed && typeof syncRunsPill === "function") syncRunsPill(true);
      if (current()) {
        if (unconfirmed) {
          showProblem("The PC could not confirm whether the test started. Check Active and unfinished runs before starting it again.");
          if (typeof runActivityButton === "function") problem.append(" ", runActivityButton());
        } else {
          if (e.status === 409) estimate = null;
          showProblem(e.message);
        }
      }
    } finally {
      starting = false;
      if (current()) {
        syncStart();
        const active = document.activeElement;
        if (focused && (active === startButton || active === document.body || !active?.isConnected)) {
          const focus = startButton.isConnected ? (startButton.disabled ? problem : startButton) : sheet.foot.querySelector("button");
          focus?.focus({ preventScroll: true });
        }
      }
    }
  }
}
