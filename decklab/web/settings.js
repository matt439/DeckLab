/* Deck Lab's page: Settings (#/settings, decklab/UI-REVIEW.md 2.2), an admin's page. Who may start Forge
simulations and how many Forge workers the PC uses (GET/PUT /api/simulations, lib/api/simulations.py), Visits
(GET /api/visits, lib/api/visits.py: who has used Deck Lab, when, and the pages they opened), database-maintenance
history (GET /api/settings/maintenance, lib/api/maintenance.py; reading runs no jobs), the currency and price-check shops (settings-pricing.js, E11-S53), and About Deck Lab:
the running server's version, Check for updates, the card data, price provenance and Restart Deck Lab (settings-restart.js).
About also gets one "Reference facts to review" line when a
hand-maintained fact group (bracket rules, Karsten's figures, EDHREC's page layout...) is due a review
(GET /api/settings/reference-facts, lib/api/reference_facts.py, E11-S71); nothing shows when none is. Data sources
(settings-observability.js, GET /api/settings/data-sources, E11-S85) lists each download's last good fetch and failure.

The parts carry the ids version.js fills (renderSimulations, renderVersionStatus): #sim-settings, #sim-mode
(a segmented switch of [data-mode] buttons), #sim-workers, #sim-since; #visits-list (renderVisits); .build-footer
with #build-version and #build-check, #build-checked and #settings-cards. A member who opens the address is told
it's for admins.

Loaded after version.js and before app.js, whose route() calls showSettings(). Nothing here runs at load.
*/
"use strict";

const SIM_MODE_WORDS = [["admins", "Only admins"], ["everyone", "Anyone"], ["paused", "Paused"]];

/** Help shows the available recovery tasks and a reference glossary. Reads start on demand. */
function showTerminology() {
  setTitle(routeFor("help").title);
  const words = [
    ["Idea", "A deck plan. It reserves no cards and has no sleeves or deck box."],
    ["Building", "A deck you are assembling. You can choose its kit, but it reserves no cards yet."],
    ["Built", "A physical deck whose copies are held for it."],
    ["Planned list", "The list you want, including cards you may still need to get."],
    ["Archived Alternative list", "On Cards, read the second list from an older deck. Public readers see the cards and any substitution notes previously shared in the write-up. The deck’s own collection can also read the original text."],
    ["Packed in this box", "The recorded list in a physical deck box. Its copies are held for that deck until its build changes."],
    ["Substitute card", "A card you choose instead of another in a deck list."],
    ["Physical placeholder", "A marker you pack instead of the actual card."],
    ["Pack decks", ["In your ", el("a", { href: "#/collection", text: "Collection" }),
      ", choose Pack decks to see which deck gets each loose copy. For a transfer, check the card and both deck names, then confirm the build once you’ve moved the copy. Reopen Pack decks under the same profile to resume your checklist."]],
    ...(canScanNewCopies() ? [["Scan new copies", ["Open ", el("a", { href: "#/audit", text: "Scan" }),
      " to start the camera in Add. Review the pending printings and confirm the import to add those copies to your collection."]]] : []),
    ["Check physical cards", [canAuditCollection() ? ["Open ", el("a", { href: "#/audit?mode=audit", text: "Audit" }),
      " and select the deck box or storage section you want to count. Present the first card once the location is selected. "] : null,
      "To count loose cards by hand, open the ", el("a", { href: "#/collection?view=map", text: "Collection storage map" }),
      " and choose a section to count. The ", el("a", { href: "#/collection?view=rows", text: "Card list" }),
      " shows current storage use and flags containers over capacity. To check or label a deck box, choose one of your ",
      el("a", { href: "#/library?status=built", text: "built decks" }), " and open Packed in this box on the Cards tab."]],
    ["Check copies at home", "A private checklist for ticking off physical copies, setting them aside and selecting copies to buy."],
    ["Purchase list", ["In ", el("a", { href: "#/shopping", text: "Shopping" }),
      ", choose one or more of your decks. Each available copy counts once. Review the quantities and copy the list. From a deck, Find and buy cards opens Shopping with that deck selected."]],
    ...(seesHomeInventory(state.may) ? [["Orders and deliveries", ["Queueing a card records what you want to buy. Record an order when you place it. Incoming cards cover purchase needs and become available to pack when you receive them in ",
      el("a", { href: "#/shopping?view=orders", text: "Orders & deliveries" }), "."]]] : []),
    ["Availability", "Open Cards to see what the current collection can supply. An older deck may have an Archived availability table on Cards or in History. Its collection can read the quantities, handwritten notes and prices saved at the time."],
    ["Analysis", ["Open a deck in ", el("a", { href: "#/library", text: "Decks" }), " and choose Analysis to check the list and see how often it draws enough lands. You can analyse a deck before you own its cards."]],
    ["Forge gauntlet", "Choose Test in the deck header or Open Forge gauntlet in the Library preview. Review the games per opponent and the estimate, then choose Start Forge gauntlet to test the saved list in 1v1 games against Forge’s standard outside opponents. Deck tests also offers Commander pods and the XMage cross-check."],
    ["Test this change", "Compare an eligible same-size edit with the saved list on the same opponents and games. Review the estimated time before starting. Open Active and unfinished runs in Deck tests to see progress or return to interrupted work."]
  ];
  const main = clear($("#main"));
  const terms = el("section", { class: "panel", "aria-labelledby": "help-terms" },
    el("h2", { id: "help-terms", text: "Deck Lab terms" }),
    el("dl", { class: "kv-list" }, words.map(([term, meaning]) =>
      el("div", {}, el("dt", { text: term }), el("dd", {}, meaning)))));
  const exports = el("details", { class: "panel more", id: "help-recovery" },
    el("summary", { text: "Data recovery & exports" }),
    el("div", { class: "panels" },
      state.profile ? recoverDeckDrafts() : null,
      el("section", { class: "panel", "aria-labelledby": "help-game-history" },
        el("h2", { id: "help-game-history", text: "Game history" }),
        el("p", { text: "Save a copy of the recorded duels, Commander pods and sideboard plans you can see." }),
        gameHistoryDownload()),
      state.profile && ownSpace() === HOME_SPACE ? originalKitNotesDownload() : null));
  add(main, [pageHead({ title: routeH1("help") }), terms, exports]);
  afterRender();
}

function originalKitNotesDownload() {
  const profile = state.profile.id;
  return el("details", { class: "panel more" }, el("summary", { text: "Your original accessory notes" }),
    el("p", { text: "Download notes on accessories that belonged to you before the household kit was combined." }),
    viewerDownload("Download accessory notes (JSON)", "Accessory notes",
      `/api/accessories/original-notes?profile=${encodeURIComponent(profile)}`, data => {
        if (data.version !== 1 || data.profile !== profile || !Array.isArray(data.notes)) {
          throw new Error("Reopen Help under the account that owned the accessories.");
        }
        if (!data.notes.length) return "No original accessory notes were found for this account.";
        downloadJsonFile(data, "decklab-accessory-notes.json");
        return "Download requested.";
      }));
}

/** Renames preserve the deck's collection and format. */
function recoveryDeckScope(id) {
  if (typeof id !== "string") return null;
  const parts = id.split("/");
  if (parts.length < 2 || parts.length > 3 || !["casual", "commander"].includes(parts.at(-2)) ||
      parts.some(part => !part || part.startsWith(".") || /[\\:\u0000-\u001f\u007f]/.test(part))) return null;
  return parts.slice(0, -1).join("/");
}

function verifiedDraftRecovery(ed, answer) {
  const invalid = () => new Error("The draft response could not be verified.");
  if (!answer || typeof answer.available !== "boolean") throw invalid();
  if (answer.profile !== ed.profile) throw new Error("Reopen Help under the account that made the draft.");
  const aliases = answer.aliases ?? [];
  if (ed.mode === "edit") {
    const scope = recoveryDeckScope(ed.id);
    if (!scope || recoveryDeckScope(answer.id) !== scope || answer.version !== ed.version ||
        !Array.isArray(aliases) || new Set(aliases).size !== aliases.length ||
        aliases.some(id => id === answer.id || recoveryDeckScope(id) !== scope)) throw invalid();
    if (answer.id !== ed.id && (answer.requested_id !== ed.id || !aliases.includes(ed.id))) throw invalid();
  } else if (answer.space !== ed.space || answer.source !== ed.from) throw invalid();

  const kept = answer.draft ?? null;
  if (kept !== null && (!answer.available || !draftEnvelope(kept.content))) throw invalid();
  if (answer.available && answer.draft === undefined) throw invalid();
  return { aliases, kept };
}

/** Read a kept draft and the matching device draft under the same profile used by the editor. */
function recoverDeckDrafts() {
  const profile = state.profile, space = ownSpace(), token = routeToken, hash = location.hash;
  const panel = el("section", { class: "panel", "aria-labelledby": "help-drafts" },
    el("h2", { id: "help-drafts", text: "Your deck drafts" }),
    el("p", { text: "Recover your unsaved card lists and notes, including drafts for decks you can no longer edit." }));
  const open = el("button", { type: "button", class: "btn btn-secondary", text: "Recover a deck draft", onclick: choose });
  panel.append(open);
  const current = () => state.profile === profile && routeToken === token && location.hash === hash && panel.isConnected;
  async function choose() {
    if (!current() || !open.isConnected) return;
    open.remove();
    const kind = el("select", {}, [
      ["scratch", "New deck from scratch"], ["target", "Changes to a Planned list"],
      ["owned", "Changes to an Alternative list"], ["copy", "New deck copied from a deck"]
    ].map(([value, text]) => el("option", { value, text })));
    kind.value = "scratch";
    const names = el("datalist", { id: "draft-deck-names" });
    const deck = el("input", { type: "text", list: "draft-deck-names", placeholder: "Choose a deck or paste its Deck Lab link" });
    const which = el("label", { class: "field", hidden: true }, "Original deck", deck);
    const message = el("p", { class: "sub", role: "status" });
    const download = el("button", { type: "button", class: "btn", text: "Download draft (JSON)", onclick: recover });
    const changed = () => {
      which.hidden = kind.value === "scratch";
      message.textContent = "";
    };
    kind.addEventListener("change", changed);
    deck.addEventListener("input", changed);
    panel.append(el("label", { class: "field" }, "Draft to recover", kind), which, names, download, message);
    kind.focus();
    // Suggestions are optional. A pasted link works for a pairing or an older source too.
    try {
      const library = await api(`/api/decks?profile=${encodeURIComponent(profile.id)}`, { wakeHop: false });
      if (current() && Array.isArray(library?.decks)) for (const d of library.decks) {
        if (typeof d?.id === "string" && typeof d.title === "string") names.append(el("option", { value: d.id, label: d.title }));
      }
    } catch (_) { /* The profile-scoped draft endpoint checks the selected source on download. */ }

    async function recover() {
      if (!current() || download.disabled) return;
      const mode = kind.value, input = deck.value.trim();
      let id = input;
      const fragment = input.indexOf("#/");
      if (fragment >= 0) {
        const query = new URLSearchParams(input.slice(fragment + 2).split("?")[1] || "");
        id = addressDeckId(query.get("id") || query.get("from"));
      }
      if (mode !== "scratch" && !id) {
        message.textContent = "Choose the original deck or paste its link.";
        deck.focus();
        return;
      }
      const ed = mode === "copy" || mode === "scratch"
        ? { profile: profile.id, mode: "new", space, from: mode === "copy" ? id : null }
        : { profile: profile.id, mode: "edit", id, version: mode };
      const at = keptDraftAt(ed);
      const focused = document.activeElement === download;
      kind.disabled = deck.disabled = download.disabled = true;
      message.textContent = "Reading your draft…";
      try {
        const answer = await api(at.read, { wakeHop: false });
        if (!current()) return;
        const { aliases, kept } = verifiedDraftRecovery(ed, answer);
        const device = readRecoveryDraft(ed.mode === "edit" ? { ...ed, id: answer.id } : ed);
        const older = ed.mode === "edit" ? aliases.map(id => ({ id, device: readRecoveryDraft({ ...ed, id }) }))
          .filter(row => row.device) : [];
        if (!device && !kept && !older.length) {
          message.textContent = "No draft was found for this choice. A device-only draft is on the browser where you edited it.";
          return;
        }
        downloadJsonFile({ format_version: 1, profile: profile.id, ...at.body, ...(ed.mode === "edit" ? {id: answer.id} : {}),
          device, kept, ...(older.length ? {earlier_addresses: older} : {}) }, "decklab-deck-draft.json");
        message.textContent = "Draft downloaded.";
      } catch (error) {
        if (current()) message.textContent = `Couldn't recover this draft. ${error.message}`;
      } finally {
        if (current()) {
          kind.disabled = deck.disabled = download.disabled = false;
          if (focused && document.activeElement === document.body) download.focus();
        }
      }
    }
  }
  return panel;
}

const SETTINGS_PART_ALIASES = {
  "deck-settings": "household", buying: "prices", postage: "prices",
  people: "members", service: "system",
};

function settingsGroup(part, title, panels) {
  return el("section", { id: `settings-${part}`, class: "settings-group", role: "tabpanel",
    "aria-labelledby": `settings-tab-${part}`, "data-tab": part, hidden: true },
    el("h2", { id: `settings-${part}-title`, class: "sr-only", text: title }),
    el("div", { class: "settings-parts" }, panels));
}

function showSettings(params, token) {
  setTitle(routeFor("settings").title);
  const main = clear($("#main"));
  if (!isAdminProfile()) {
    add(main, [pageHead({ title: routeH1("settings") }),
      el("div", { class: "box box-info" },
        el("p", { text: "Administration is for admins. Your theme is in the menu under your initial, top right." }))]);
    afterRender();
    return;
  }
  const mode = el("div", { class: "segmented", id: "sim-mode", role: "group", "aria-labelledby": "sim-mode-label" },
    SIM_MODE_WORDS.map(([value, text]) => el("button", { type: "button", "data-mode": value, "aria-pressed": "false", text,
      onclick: () => changeSimulations({ mode: value }) })));
  const workers = el("select", { id: "sim-workers", onchange: (event) => {
    const n = Number(event.target.value);
    changeSimulations({ workers: n >= Number(event.target.dataset.max) ? null : n });
  } });
  const check = el("button", { type: "button", class: "btn btn-secondary", id: "build-check", text: "Check for updates",
    onclick: () => showFooter() });
  const groups = [
    ["household", "Household", [
      el("section", { class: "panel settings-part", id: "settings-simulations", "aria-labelledby": "settings-sim-title" },
        el("h3", { id: "settings-sim-title", text: "Simulations" }),
        el("p", { class: "sub", text: "Forge plays matchups and tests changes on the PC. Saved results always show." }),
        el("div", { class: "settings-fields", id: "sim-settings" },
          el("div", { class: "field" }, el("span", { id: "sim-mode-label", text: "Who can start them" }), mode),
          el("label", { class: "field", for: "sim-workers" }, el("span", { text: "Forge workers at once" }), workers),
          el("p", { class: "sub", id: "sim-since" })),
        el("div", { id: "sim-loading" }, loadingBox("Loading the simulations setting…", { small: true }))),
      commanderNightSettings(),
      typeof settingsPricingPanel === "function" ? settingsPricingPanel() : null]],
    ["system", "System", [
      settingsMaintenancePanel(token),
      typeof settingsDataSources === "function" ? settingsDataSources() : null,
      settingsMembersPanel(),
      el("section", { class: "panel settings-part", id: "settings-visits", "aria-labelledby": "settings-visits-title" },
        el("h3", { id: "settings-visits-title", text: "Visits" }),
        el("p", { class: "sub", text: `Who has opened Deck Lab, and which pages. The last ${VISIT_DAYS} days unless it says otherwise.` }),
        el("div", { class: "visits-list", id: "visits-list" }, loadingBox("Loading visits…", { small: true }))),
      el("section", { class: "panel settings-part", id: "settings-about", "aria-labelledby": "settings-about-title" },
        el("h3", { id: "settings-about-title", text: "About Deck Lab" }),
        // Not a live region: the version line is rewritten on every check. The spinner goes with the first answer.
        el("div", { class: "build-footer" }, el("span", { id: "build-version" },
          el("span", { class: "spinner spinner-small", "aria-hidden": "true" }), " Checking the version…")),
        el("p", { class: "sub", id: "build-checked" }),
        el("p", { class: "sub", id: "settings-cards", role: "status" }),
        // Filled only when a hand-maintained fact group is due a review (loadReferenceFacts).
        el("p", { id: "settings-reference", role: "status", hidden: true }),
        el("div", { class: "actions" }, check),
        settingsRestartPart())]],
  ].filter(([, , panels]) => panels.some(Boolean));
  const nav = el("div", { id: "settings-sections", class: "tabs settings-jumps", role: "tablist", "aria-label": "Administration sections" });
  const loaded = { household: false, system: false };
  const loadTab = (tab) => {
    if (loaded[tab]) return;
    loaded[tab] = true;
    if (tab === "household") {
      if (state.simulations) renderSimulations(state.simulations);
      settingsSimulations(token);
      loadCommanderNightSettings(token);
      if (typeof loadPricingSettings === "function") loadPricingSettings(token);
    } else if (tab === "system") {
      if (state.status) renderVersionStatus(state.status);
      loadSettingsMaintenance(token);
      loadSettingsMembers(token);
      loadVisits(token);
      loadReferenceFacts(token);
      loadServerRestart(token);
      showFooter();
    }
  };
  const sections = groups.map(([part, title, panels]) => {
    const group = settingsGroup(part, title, panels);
    const button = el("button", { type: "button", id: `settings-tab-${part}`, role: "tab",
      "aria-controls": group.id, "aria-selected": "false", tabindex: "-1", text: title,
      onclick: () => {
        if (nav.openPart(part)) history.replaceState(history.state, "", `#/settings?part=${part}`);
      } });
    nav.append(button);
    return { part, group, button };
  });
  nav.addEventListener("keydown", (event) => {
    const tabs = sections.map(s => s.button), at = tabs.indexOf(event.target);
    if (at < 0) return;
    const next = event.key === "ArrowRight" ? (at + 1) % tabs.length
      : event.key === "ArrowLeft" ? (at + tabs.length - 1) % tabs.length
      : event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : -1;
    if (next < 0) return;
    event.preventDefault();
    const chosen = sections[next];
    if (nav.openPart(chosen.part, { focusPanel: false })) history.replaceState(history.state, "", `#/settings?part=${chosen.part}`);
    chosen.button.focus();
  });
  const profile = state.profile, profileId = profile?.id;
  // Tab choices and same-page deep links keep every form and any in-flight save in its original panel.
  nav.openPart = (part, { focusPanel = true } = {}) => {
    if (!nav.isConnected || token !== routeToken || state.profile !== profile || profile?.id !== profileId || !isAdminProfile()) return false;
    const resolved = SETTINGS_PART_ALIASES[part] || part;
    const target = resolved ? byId(`settings-${resolved}`) : null;
    const active = target?.closest(".settings-group") || sections[0].group;
    for (const { group, button } of sections) {
      const open = group === active;
      group.hidden = !open;
      button.setAttribute("aria-selected", String(open));
      button.setAttribute("tabindex", open ? "0" : "-1");
    }
    loadTab(active.dataset.tab);
    if (focusPanel && target && active.contains(target)) {
      target.setAttribute("tabindex", "-1");
      target.focus({ preventScroll: true });
      target.scrollIntoView?.({ block: "start" });
    }
    return true;
  };
  add(main, [pageHead({ title: routeH1("settings") }), nav, ...sections.map(section => section.group)]);
  byId("sim-settings").hidden = true;
  afterRender();
  nav.openPart(params?.get("part"));
}

// ------------------------------------------------------- maintenance history

const MAINTENANCE_JOBS = [["dump", "Backup"], ["export", "Export"], ["check", "Integrity check"], ["restore_check", "Restore check"]];
const MAINTENANCE_HEALTH = { success: "Succeeded", failure: "Failed", stale: "Overdue", never: "Never run", unknown: "Outcome unknown" };
const MAINTENANCE_OUTCOMES = { success: "Succeeded", failure: "Failed", unknown: "Outcome unknown" };

function settingsMaintenanceAdmin() {
  return typeof state.profile?.id === "string" && Boolean(state.profile.id) && state.profile.role === "admin" && isAdminProfile();
}

function settingsMaintenancePanel(token) {
  if (!settingsMaintenanceAdmin()) return null;
  const profile = state.profile, profileId = profile.id;
  const button = el("button", { type: "button", class: "btn btn-secondary", id: "settings-maintenance-refresh", text: "Refresh history",
    onclick: () => {
      if (button.isConnected && byId("settings-maintenance-refresh") === button && state.profile === profile && profile.id === profileId && token === routeToken)
        loadSettingsMaintenance(token);
    } });
  return el("section", { class: "panel settings-part", id: "settings-maintenance", "aria-labelledby": "settings-maintenance-title" },
    el("h3", { id: "settings-maintenance-title", text: "Database maintenance" }),
    el("div", { class: "settings-fields", id: "settings-maintenance-content" }, loadingBox("Loading maintenance history…", { small: true })),
    el("p", { class: "sub", text: "Refreshing only reads the nightly jobs' recorded results." }),
    el("div", { class: "actions" }, button));
}

/** The response and its health claims belong only to this connected Settings panel and selected admin. */
async function loadSettingsMaintenance(token) {
  const host = byId("settings-maintenance-content"), profile = state.profile;
  if (!host || !settingsMaintenanceAdmin() || token !== routeToken || parseHash().path !== "settings" || host.maintenanceBusy) return;
  const profileId = profile.id;
  const sequence = host.maintenanceRequest = (host.maintenanceRequest || 0) + 1;
  const button = byId("settings-maintenance-refresh");
  const hadFocus = document.activeElement === button;
  const here = () => host.isConnected && byId("settings-maintenance-content") === host && token === routeToken
    && sequence === host.maintenanceRequest && state.profile === profile && profile.id === profileId && settingsMaintenanceAdmin() && parseHash().path === "settings";
  host.maintenanceBusy = true;
  if (button) button.disabled = true;
  clear(host).append(loadingBox("Loading maintenance history…", { small: true }));
  try {
    const data = await api("/api/settings/maintenance");
    if (!here()) return;
    if (!settingsMaintenanceAnswer(data)) throw new Error("Unverified maintenance history");
    renderSettingsMaintenance(host, data);
  } catch (error) {
    if (!here()) return;
    // An unexpected API/connector error may contain private paths or database details.
    clear(host).append(el("p", { class: "form-error", role: "alert",
      text: "Maintenance history is unavailable. Refresh history to try again." }));
  } finally {
    if (here()) {
      host.maintenanceBusy = false;
      if (button && button.isConnected && byId("settings-maintenance-refresh") === button) {
        button.disabled = false;
        if (hadFocus && (!document.activeElement || document.activeElement === document.body || document.activeElement === button)) button.focus();
      }
    }
  }
}

function settingsMaintenanceDate(value) {
  const match = typeof value === "string" && /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.\d{1,6})?(?:Z|\+00:00)$/.exec(value);
  if (!match) return false;
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  return year > 0 && month >= 1 && month <= 12 && day >= 1 && day <= days[month - 1]
    && hour < 24 && minute < 60 && second < 60 && Number.isFinite(new Date(value).getTime());
}

/** Verify the small public projection before displaying any current-health wording. */
function settingsMaintenanceAnswer(data) {
  const checked = new Date(data?.checked_at).getTime();
  const run = row => row === null || Boolean(row && typeof row === "object"
    && Object.hasOwn(MAINTENANCE_OUTCOMES, row.outcome)
    && [row.started_at, row.finished_at].every(value => value === null || settingsMaintenanceDate(value))
    && (row.outcome === "unknown" || (settingsMaintenanceDate(row.started_at) && settingsMaintenanceDate(row.finished_at)
      && new Date(row.started_at) <= new Date(row.finished_at) && new Date(row.finished_at).getTime() <= checked)));
  return Boolean(data?.available === true && settingsMaintenanceDate(data.checked_at) && data.recent_limit === 5
    && Array.isArray(data.jobs) && data.jobs.length === MAINTENANCE_JOBS.length
    && data.jobs.every((job, index) => job && job.kind === MAINTENANCE_JOBS[index][0]
      && Object.hasOwn(MAINTENANCE_HEALTH, job.health) && ["current", "stale", "never", "unknown"].includes(job.freshness)
      && run(job.latest) && run(job.last_success) && (job.last_success === null || job.last_success.outcome === "success")
      && (job.health !== "success" || (job.latest?.outcome === "success" && job.last_success && job.freshness === "current"))
      && (job.health !== "stale" || (job.latest?.outcome === "success" && job.last_success && job.freshness === "stale"))
      && (job.health !== "failure" || job.latest?.outcome === "failure")
      && (job.latest?.outcome !== "unknown" || job.health === "unknown")
      && (job.health !== "never" || (job.latest === null && job.last_success === null && job.freshness === "never" && !job.recent?.length))
      && Array.isArray(job.recent) && job.recent.length <= data.recent_limit && job.recent.every(row => row !== null && run(row))
      && job.interval && job.interval.unit === (job.kind === "restore_check" ? "days" : "hours")
      && job.interval.source === (job.kind === "restore_check" ? "restore_check_days" : "stale_backup_hours")
      && job.interval.basis === (["dump", "export"].includes(job.kind) ? "finished_at" : "started_at")
      && (!["current", "stale"].includes(job.freshness) || (job.last_success && job.interval.value !== null))
      && (job.interval.value === null || (typeof job.interval.value === "number" && Number.isFinite(job.interval.value) && job.interval.value >= 0))));
}

function settingsMaintenanceWhen(value) {
  return settingsMaintenanceDate(value) ? new Date(value).toLocaleString(LOCALE) : "Date unavailable";
}

/** When a run finished (or started), never an invented date; with both, its start and finish. */
function settingsMaintenanceTime(row, both = false) {
  const when = value => settingsMaintenanceDate(value) ? settingsMaintenanceWhen(value) : "date unavailable";
  return both && row.started_at ? `${when(row.started_at)} to ${when(row.finished_at)}` : when(row.finished_at || row.started_at);
}

function settingsMaintenanceRun(row, both = false) {
  return `${MAINTENANCE_OUTCOMES[row.outcome]}, ${settingsMaintenanceTime(row, both)}`;
}

/** Failed attempts and overdue jobs lead in reading order. Ties keep the API's job order. */
function renderSettingsMaintenance(host, data) {
  clear(host);
  const priority = job => job.health === "failure" ? 0 : job.freshness === "stale" ? 1 : 2;
  for (const [index, job] of [...data.jobs.entries()].sort(([, a], [, b]) => priority(a) - priority(b))) {
    const interval = job.interval, period = interval.value === null ? null : `${interval.value} ${interval.unit}`;
    const health = MAINTENANCE_HEALTH[job.health], latest = job.latest;
    const heading = el("h4", { text: MAINTENANCE_JOBS[index][1] });
    if (job.health === "failure") heading.append(" ", el("span", { class: "chip chip-crit", text: "Failed" }));
    if (job.freshness === "stale") heading.append(" ", el("span", { class: "chip chip-warn", text: "Overdue" }));
    let status = latest ? `${settingsMaintenanceRun(latest)}.` : `${health}.`;
    if (job.health === "failure") status = `Last run: ${settingsMaintenanceTime(latest)}.`;
    if (job.health === "stale") status = `Last run: ${status}`;
    const success = latest?.outcome !== "success" && (latest || job.last_success)
      ? (job.last_success ? `Last success: ${settingsMaintenanceTime(job.last_success)}.` : "No success recorded.") : null;
    const fresh = { current: "last success on time", unknown: "freshness unknown" }[job.freshness];
    const due = period ? `Due every ${period}${job.kind === "export" ? " (the nightly grace period)" : ""}` : "Due interval unknown";
    host.append(el("section", { "data-maintenance-job": job.kind, "data-maintenance-health": job.health },
      heading, el("p", { class: "sub", text: status }),
      success ? el("p", { class: "sub", text: success }) : null,
      el("p", { class: "sub", "data-maintenance-due": "", text: `${due}${fresh ? `; ${fresh}` : ""}.` }),
      job.recent.length ? el("details", {}, el("summary", { text: `Recent runs (${job.recent.length})` }),
        el("ol", {}, job.recent.map(row => el("li", { text: `${settingsMaintenanceRun(row, true)}.` })))) : null));
  }
  host.append(el("p", { class: "sub", text: `History checked: ${settingsMaintenanceWhen(data.checked_at)}.` }));
}

/** Load the simulations setting into its part; a failure is said there, with Try again (loadSimulations
 * itself keeps quiet, since the footer's version check says when Deck Lab can't be reached). */
async function settingsSimulations(token) {
  await loadSimulations();
  const part = byId("sim-loading");
  if (token !== routeToken || !part || !state.profile || state.simulations) return;
  clear(part).append(loadFailed("The simulations setting", state.simulationsError, () => {
    clear(part).append(loadingBox("Loading the simulations setting…", { small: true }));
    settingsSimulations(token);
  }));
}

// -------------------------------------------------------- reference facts

/** About's "Reference facts to review" line (E11-S71): the server's own words, shown only when a group is due.
 * It informs only, so a failed read, a refusal or an answer that isn't the expected shape leaves it hidden. */
async function loadReferenceFacts(token) {
  const host = byId("settings-reference"), profile = state.profile;
  if (!host || !profile || !isAdminProfile()) return;
  let data = null;
  try {
    data = await api("/api/settings/reference-facts");
  } catch (error) { /* quiet: nothing else on Settings depends on it */ }
  if (!host.isConnected || byId("settings-reference") !== host || token !== routeToken || state.profile !== profile) return;
  const line = data && Array.isArray(data.due) && data.due.length && typeof data.line === "string" ? data.line : "";
  host.textContent = line;
  host.hidden = !line;
}

// ----------------------------------------------------------------- visits

const VISIT_DAYS = 30;
const VISIT_CHANNELS = { home: "at home", remote: "from outside the home" };

/** Fetch GET /api/visits and draw it into #visits-list, unless the page has moved on (token). */
async function loadVisits(token) {
  let data;
  try {
    data = await api(`/api/visits?days=${VISIT_DAYS}`);
  } catch (e) {
    const box = byId("visits-list");
    if (box && token === routeToken) clear(box).append(loadFailed("Visits", e, () => {
      clear(box).append(loadingBox("Loading visits…", { small: true }));
      loadVisits(token);
    }));
    return;
  }
  if (token === routeToken) renderVisits(data);
}

/** A page a visitor opened, in words: its route's name, and its deck's title on a deck's pages (a deck the
 * viewer can't see comes with no id and a title such as "one of Jordan's decks"). */
function visitPageName(page) {
  const label = page.route === "play" ? "At the table (retired)" : routeFor(page.route).label;
  if (page.deck) return `${label}: ${page.title || page.deck}`;
  return page.title ? `${label}: ${page.title}` : label;
}

/** "Today 2:05 pm", "Yesterday 9:10 am" or the date in words, for an ISO time. */
function visitWhen(iso) {
  const when = new Date(iso);
  return Number.isNaN(when.getTime()) ? iso : `${activityDayName(when)} ${activityTime(when)}`;
}

/** /api/visits's answer as one block per profile: when last seen and from where, how many days in the window,
 * then the pages opened last and most often. A profile never seen says so. */
function renderVisits(data) {
  const box = byId("visits-list");
  if (!box) return;
  clear(box);
  const days = data.days || VISIT_DAYS;
  for (const person of data.people || []) {
    const facts = person.seen
      ? [`Last seen ${visitWhen(person.last_seen)} ${VISIT_CHANNELS[person.last_channel] || ""}`.trim(),
        `${person.days} of the last ${days} days`, `first seen ${person.first_seen}`]
      : ["Not seen yet"];
    const pages = (title, list, count) => (list.length ? el("p", { class: "visits-pages" },
      el("span", { class: "visits-label", text: `${title}: ` }),
      list.map((p) => (count ? `${visitPageName(p)} (${p.opens})` : visitPageName(p))).join(", ")) : null);
    box.append(el("div", { class: "visits-person", "data-profile": person.profile },
      el("h3", { text: person.name }),
      el("p", { class: "sub", text: facts.join(" · ") }),
      pages("Recently", person.recent || [], false),
      pages("Most opened", person.often || [], true)));
  }
  if (!box.children.length) box.append(emptyBox("No one has been added to Deck Lab yet."));
}
