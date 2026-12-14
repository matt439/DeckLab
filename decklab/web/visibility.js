/* Who sees what: the viewer's own Public/Private switches. The server offers only categories whose
complete public readers are ready, and enforces ownership and readiness again on every flip. */
"use strict";

const VISIBILITY_WORDS = {
  collection: ["Collection and tokens", "Shows your collection and physical token cards. Purchases, deliveries and raw imports stay private."],
  decks: ["Decks", "Shows each deck’s list and write-up, including its archived Alternative cards and any substitution notes previously shared with the current list. Your write-up can mention cards you own or ordered. Only your collection can read the original archive text and saved availability tables."],
  games: ["Game history", "Public lets others download historical games involving your space. Hidden opponent decks stay anonymous, and sideboard plans stay private. Choosing Private changes future downloads."],
  accessories: ["Sleeves, deck boxes and playmats", "Shows these accessories and their pictures. A private holder deck stays anonymous."],
};

const PUBLIC_AUDIENCE = "Public gives read-only access to everyone signed in to Deck Lab and to visitors on the home network, even without a chosen profile. Away from home, sign-in is required.";
const PREVIEW_UNKNOWN = "Deck Lab couldn't work out what this would show just now. You can still make it Public.";
const PREVIEW_COUNTS = {
  collection: ["collection_rows", "collection_cards", "token_rows", "token_cards"],
  decks: ["decks"], games: ["games"], accessories: ["kit_rows", "kit_pictures"],
};
const VISIBILITY_READ = { wakeHop: false, cache: "no-store" };

function visibilityPreviewReady(thing, data) {
  const validCount = value => Number.isSafeInteger(value) && value >= 0;
  return data?.available === true && PREVIEW_COUNTS[thing].every(key => validCount(data.counts?.[key]))
    && (thing !== "decks" || (!data.counts.unreadable_decks && validCount(data.more_mentions)
      && Array.isArray(data.mentions) && data.mentions.every(deck => typeof deck?.title === "string")));
}

/** What Public readers would get, in the owner's own counts (GET /api/visibility/preview). */
function visibilityPreviewLines(thing, data) {
  if (!visibilityPreviewReady(thing, data)) {
    return [data?.available === false && typeof data.message === "string" && data.message ? data.message : PREVIEW_UNKNOWN];
  }
  const n = key => data.counts[key];
  if (thing === "collection") {
    return [`${plural(n("collection_cards"), "collection card")} (${plural(n("collection_rows"), "printing")}) and ` +
      `${plural(n("token_cards"), "token card")}.`];
  }
  if (thing === "games") return [`${plural(n("games"), "game")} involving your decks.`];
  if (thing === "accessories") {
    return [`${plural(n("kit_rows"), "accessory", "accessories")} (sleeves, deck boxes and playmats), ` +
      `${num(n("kit_pictures"))} with pictures.`];
  }
  const lines = [`${plural(n("decks"), "deck")}, each write-up as written.`];
  const mentions = data.mentions;
  if (mentions.length) {
    const more = data.more_mentions ? ` and ${num(data.more_mentions)} more` : "";
    lines.push(`These write-ups mention orders or purchases: ${mentions.map((d) => d.title).join(", ")}${more}.`);
  } else {
    lines.push("No deck's write-up mentions orders or purchases.");
  }
  return lines;
}

/** The confirm sheet before a switch turns Public; true only on Confirm. A failed preview still offers it. */
async function confirmPublic(row, label, profile, stillOnSwitch, onReady = null) {
  let data = null;
  try {
    const answer = await api(`/api/visibility/preview?owner=${encodeURIComponent(row.owner)}&thing=${encodeURIComponent(row.thing)}`,
      VISIBILITY_READ);
    if (answer?.profile === profile.id && answer.owner === row.owner && answer.thing === row.thing) data = answer;
  } catch (error) {
    data = null;
  }
  if (!stillOnSwitch()) return false;
  onReady?.();
  const words = VISIBILITY_WORDS[row.thing];
  const previewKnown = visibilityPreviewReady(row.thing, data);
  const choice = await new Promise((resolve) => {
    const sheet = colOpenSheet(`Make ${label.toLowerCase()} Public?`, {
      onClose: (result) => resolve(result == null ? null : result),
    });
    sheet.body.append(el("p", {}, el("strong", { text: PUBLIC_AUDIENCE })));
    if (previewKnown) sheet.body.append(...visibilityPreviewLines(row.thing, data).map((text) => el("p", { text })));
    if (words) sheet.body.append(el("p", { text: words[1] }));
    sheet.body.append(el("p", { text: "Choose Private to remove this read access later." }));
    if (!previewKnown) sheet.body.append(el("div", { class: "note note-warn", role: "alert" },
      el("strong", { text: "Preview unavailable. " }),
      ...visibilityPreviewLines(row.thing, data).map((text) => el("p", { text }))));
    sheetActions(sheet, [
      { text: "Keep private", value: "cancel", onclick: () => sheet.close("cancel") },
      { text: previewKnown ? "Make public" : "Make public without preview", kind: "primary", value: "confirm",
        onclick: () => sheet.close(stillOnSwitch() ? "confirm" : "cancel") },
    ]);
    sheet.foot.querySelector('[data-action="cancel"]')?.focus();
  });
  return choice === "confirm";
}

function validVisibility(data, profile) {
  return data?.profile === (profile?.id ?? null) && Array.isArray(data.switches) &&
    data.switches.every(row => typeof row?.owner === "string" && typeof row.thing === "string" && typeof row.public === "boolean");
}

async function showVisibility(params, token) {
  setTitle("Who sees what");
  const profile = state.profile, hash = location.hash;
  const main = clear($("#main"));
  main.append(loadingBox("Loading your sharing settings…"));
  const current = () => token === routeToken && state.profile === profile && location.hash === hash;
  try {
    const data = await api("/api/visibility", { cache: "no-store" });
    if (!current()) return;
    if (!validVisibility(data, profile)) throw new Error("Deck Lab couldn't verify this profile’s sharing settings.");
    drawVisibility(data, token);
  } catch (error) {
    if (!current()) return;
    clear(main).append(errorBox("Who sees what couldn't be loaded", error));
  }
  afterRender();
}

function visibilityMatch(a, b) { return a.owner === b.owner && a.thing === b.thing; }

/** Refresh the shell after accepting a save or a fresh check. Optional reads never leave this page. */
async function refreshSharingShell(current, profile) {
  const [me, roster] = await Promise.allSettled([api("/api/me", VISIBILITY_READ), api("/api/profiles", VISIBILITY_READ)]);
  if (!current()) return;
  if (me.status === "fulfilled" && me.value?.profile === profile.id && me.value.may) state.may = me.value.may;
  if (roster.status === "fulfilled" && Array.isArray(roster.value?.profiles) && Array.isArray(roster.value?.admins)) {
    keepRoster(roster.value);
  }
  drawShell();
}

function drawVisibility(data, token, feedback = null) {
  const profile = state.profile, hash = location.hash;
  const main = clear($("#main"));
  const switches = data.switches.filter(row => Object.hasOwn(VISIBILITY_WORDS, row.thing));
  add(main, pageHead({ title: "Who sees what" }));
  const heading = main.querySelector("h1");
  const current = () => token === routeToken && state.profile === profile && location.hash === hash && heading.isConnected;
  const target = feedback && switches.find(row => visibilityMatch(row, feedback.row));
  if (feedback && !target) {
    main.append(el("p", { class: "sub", role: "status", text: "This sharing switch is no longer available." }));
    heading.setAttribute("tabindex", "-1");
    heading.focus({ preventScroll: true });
  }
  if (!switches.length) {
    main.append(emptyBox("This profile has no sharing switches."));
    return current;
  }
  const shared = switches.filter((row) => row.public).length;
  const categories = el("div", { class: "settings-parts" });
  let locked = false;
  const lock = value => {
    locked = value;
    for (const button of categories.querySelectorAll("[data-public]")) button.disabled = value;
  };
  const accept = (saved, row, notice) => {
    invalidateLibrary();
    const rendered = drawVisibility(saved, token, { row, notice });
    void refreshSharingShell(rendered, profile);
  };

  function checkSavedSharing(row, status) {
    status.textContent = "The save could not be confirmed. Check the current setting before changing sharing again.";
    const check = el("button", { type: "button", class: "btn", "data-visibility-check": "true", text: "Check saved sharing",
      onclick: async () => {
        if (!current() || check.disabled) return;
        check.disabled = true;
        status.textContent = "Checking your sharing settings…";
        try {
          const saved = await api("/api/visibility", VISIBILITY_READ);
          if (!current()) return;
          if (!validVisibility(saved, profile)) throw new Error("Sharing settings could not be checked.");
          accept(saved, row, "current");
        } catch (error) {
          if (!current()) return;
          status.textContent = "Your sharing settings could not be checked. Try checking again.";
          check.disabled = false;
          check.focus({ preventScroll: true });
        }
      } });
    status.after(check);
    check.focus({ preventScroll: true });
  }

  async function change(row, label, value, group, status, button) {
    if (!profile || !current() || locked || !group.isConnected || row.public === value) return;
    lock(true);
    if (value) {
      status.textContent = "Working out what this would show…";
      const confirmed = await confirmPublic(row, label, profile, current, () => { status.textContent = ""; });
      if (!current()) return;
      if (!confirmed) {
        status.textContent = "";
        lock(false);
        button.focus({ preventScroll: true });
        return;
      }
    }
    status.textContent = "Saving…";
    let saved;
    try {
      saved = await apiWrite("/api/visibility", { profile: profile.id, owner: row.owner, thing: row.thing, public: value }, "PUT");
    } catch (error) {
      if (!current()) return;
      if ([400, 403, 409, 422].includes(error.status)) {
        status.textContent = `Couldn't save: ${error.message}`;
        lock(false);
        button.focus({ preventScroll: true });
      } else checkSavedSharing(row, status);
      return;
    }
    if (!current()) return;
    if (!validVisibility(saved, profile) || !saved.switches.some(item => visibilityMatch(row, item) && item.public === value)) {
      checkSavedSharing(row, status);
      return;
    }
    accept(saved, row, "saved");
    toast(`Saved as ${value ? "Public" : "Private"}.`);
  }

  main.append(
    el("p", { class: "sub" }, el("strong", { text: shared
      ? `${num(shared)} of ${plural(switches.length, "category", "categories")} public` : "All categories private" })),
    el("p", { class: "sub", id: "public-audience", text: PUBLIC_AUDIENCE }), categories);
  for (const row of switches) {
    const words = VISIBILITY_WORDS[row.thing];
    const label = words[0];
    const id = `visibility-${row.owner}-${row.thing}`;
    const scope = `${id}-scope`;
    const status = el("p", { class: "sub", role: "status", "aria-live": "polite",
      text: target === row && feedback.notice === "current" ? `Current setting: ${row.public ? "Public" : "Private"}.` : "" });
    const group = el("div", { class: "segmented", role: "group", "aria-labelledby": id, "aria-describedby": `${scope} public-audience` });
    for (const [value, text] of [[false, "Private"], [true, "Public"]]) {
      group.append(el("button", { type: "button", text, "data-public": String(value),
        "aria-pressed": String(row.public === value),
        onclick: event => change(row, label, value, group, status, event.currentTarget) }));
    }
    categories.append(el("section", { class: "panel settings-part", "data-visibility-owner": row.owner,
      "data-visibility-thing": row.thing }, el("h2", { id, text: label }),
      el("p", { class: "sub", id: scope, text: words[1] }), group, status));
    if (target === row) group.querySelector(`[data-public="${row.public}"]`).focus({ preventScroll: true });
  }
  return current;
}
