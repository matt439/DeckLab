/* Deck exports, the play guide, simulation tools and their saved results. */
"use strict";

/** The text saved with this deck or revision. It may contain a list, substitution notes, or both. */
function legacyAlternativeSection(archive, { id = null, open = false, drafts = false } = {}) {
  if (!archive && !open) return null;
  return el("details", { id, class: "more legacy-alternative", open: open || null },
    el("summary", { text: archive && archive.list == null ? "Archived substitution notes" : "Archived Alternative list" }),
    archive?.list != null ? el("pre", { text: archive.list }) : null,
    archive?.substitutes ? [archive.list != null ? el("h3", { text: "Substitution notes" }) : null,
      el("pre", { text: archive.substitutes })] : null,
    archive ? null : el("p", { text: "No archived list or substitution notes are available here." }),
    drafts && state.profile ? el("a", { href: "#/help", text: "Recover an unsaved deck draft in Help" }) : null);
}

function matchesReadiness(deck, filter) {
  if (!filter) return true;
  // Its collection isn't the visitor's to see: no readiness filter matches it, "unknown" included, since
  // "unknown" is for counts that couldn't be worked out, not counts that are hidden.
  if (!("missing" in deck)) return false;
  const missing = deck.missing && deck.missing.target;
  const waiting = deck.on_the_way && deck.on_the_way.target;
  const known = !deck.error && missing != null && waiting != null && deck.availability_confirmed?.target !== false;
  return filter === "unknown" ? !known : known && (filter === "ready" ? deck.card_count !== 0 && missing === 0 && waiting === 0
    : filter === "waiting" ? missing === 0 && waiting > 0 : missing > 0);
}

function exportedDeck(data, {categories = false, missing = false} = {}) {
  if (missing) {
    if (!seesInventory(data.summary.space || deckSpaceOf(data.summary.id)) || !deckAvailabilityConfirmed(data.owned)) return "";
    return (data.owned?.rows || []).filter(row => row.missing > 0)
      .map(row => `${row.missing} ${row.name}\n`).join("");
  }
  const blocks = Object.entries(data.sections).filter(([, lines]) => lines.length).map(([section, lines]) =>
    [section, ...lines.map(l => `${l.qty} ${l.name}${l.set ? ` (${l.set.toUpperCase()})${l.number ? ` ${l.number}` : ""}` : ""}`
      + (l.finish === "foil" ? " *F*" : l.finish === "etched" ? " *E*" : "")
      + (categories && l.category ? ` #${l.category}` : ""))].join("\n"));
  return blocks.length ? blocks.join("\n\n") + "\n" : "";
}

const deckExportSheets = new Set();

function trackDeckExportSheet(sheet) {
  for (const old of deckExportSheets) if (old.closed) deckExportSheets.delete(old);
  deckExportSheets.add(sheet);
  sheet.dialog.addEventListener("close", () => deckExportSheets.delete(sheet));
  return sheet;
}

function closeDeckExportSheets() {
  for (const sheet of [...deckExportSheets].reverse()) sheet.close();
  deckExportSheets.clear();
}

function deckExportStatus(trigger, text) {
  const status = trigger?.closest("dialog")?.querySelector("[data-deck-export-status]");
  if (status) status.textContent = text;
  else if (text) toast(text);
}

function downloadDeck(data, trigger = null) {
  const text = exportedDeck(data);
  if (!text) { deckExportStatus(trigger, "This list has no cards to export."); return; }
  deckDownloadFile(text, "text/plain;charset=utf-8", `${data.summary.id.replaceAll("/", "-")}-${data.version}.txt`,
    trigger, "The decklist couldn't be downloaded. Try Copy decklist instead.");
}

function deckDownloadFile(text, contentType, filename, trigger, failure = "The file couldn't be downloaded. Try again.") {
  deckExportStatus(trigger, "");
  let url, link;
  try {
    url = URL.createObjectURL(new Blob([text], {type: contentType}));
    link = el("a", {href: url, download: filename});
    document.body.append(link);
    link.click();
  } catch (_) {
    if (url) URL.revokeObjectURL(url);
    deckExportStatus(trigger, failure);
    return;
  } finally {
    link?.remove();
  }
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

let deckCopyWrite = null;

/** The newest requested format writes after any pending clipboard action. Refusals offer manual copy. */
async function copyDeck(data, options = {}, trigger = null, owns = () => true) {
  const text = exportedDeck(data, options), profile = state.profile, token = routeToken, hash = location.hash;
  const main = document.getElementById("main");
  const dialog = trigger ? trigger.closest("dialog") : keyboardDialog();
  const current = () => owns() && (!trigger || trigger.isConnected)
    && profile === state.profile && token === routeToken && hash === location.hash
    && main?.isConnected && document.getElementById("main") === main && exportedDeck(data, options) === text;
  const foreground = () => current() && keyboardDialog() === dialog;
  if (!foreground()) return;
  if (!text) { deckExportStatus(trigger, "This list has no cards to export."); return; }
  deckExportStatus(trigger, "");
  const previous = deckCopyWrite;
  let done;
  const pending = new Promise(resolve => { done = resolve; });
  deckCopyWrite = pending;
  const latest = () => deckCopyWrite === pending && foreground();
  const what = options.missing ? "Missing cards" : options.categories ? "Decklist with categories" : "Decklist";
  try {
    if (previous) await previous;
    if (!latest()) return;
    await navigator.clipboard.writeText(text);
    if (latest()) deckExportStatus(trigger, what + " copied.");
  } catch (_) {
    if (!latest()) return;
    const area = el("textarea", {"aria-label": what + " to copy", readonly: true, rows: 14, class: "export-copy", spellcheck: "false"});
    area.value = text;
    const instruction = options.missing ? `Select and copy the missing quantities for ${data.summary.title} (${listName(data.version)}).`
      : "Select and copy this list. Finish marks are kept.";
    const sheet = trackDeckExportSheet(openSheet({
      title: options.missing ? "Copy missing cards" : options.categories ? "Copy the decklist with categories" : "Copy the decklist",
      body: [el("p", {class: "sub", text: instruction}), area],
      onClose: () => {
        const focused = document.activeElement;
        if (trigger && current() && (!focused?.isConnected || focused === document.body)) trigger.focus({preventScroll: true});
      },
    }));
    sheetActions(sheet, [{text: "Done", kind: "primary", onclick: () => sheet.close()}]);
    area.focus(); area.select();
  } finally {
    if (deckCopyWrite === pending) deckCopyWrite = null;
    done();
  }
}

/** The common text play sheet; it never attaches to the page or reads further records. */
function playSheet(data) {
  const version = listName(data.version);
  const sheet = el("article", {class: "print-sheet"}, el("h1", {text: data.summary.title}),
    el("p", {text: version}), el("pre", {text: exportedDeck(data)}));
  const standins = deckStandinsOf(data);
  if ((standins?.rows || []).length || (standins?.warnings || []).length) {
    sheet.append(el("h2", {text: "Physical placeholders"}));
    if (standins.rows?.length) sheet.append(el("ul", {}, standins.rows.map(row =>
      el("li", {text: `${row.qty} x ${deckStandinWords(row)}`}))));
    for (const text of standins.warnings || []) sheet.append(el("p", {class: "print-warning", text}));
  }
  // commander-readiness.js: a Commander deck's At the table, from the facts the page loaded (E9-S27).
  if (typeof commanderPrintPart === "function") sheet.append(...commanderPrintPart(data));
  const guide = data.guide;
  if (guide?.changed_on) sheet.append(el("p", {class: "print-warning", text:
    `Guide needs review: the list changed on ${guide.changed_on}. Check its advice against this list.`}));
  if (data.legacy_alternative?.list && guide?.sections?.length) sheet.append(el("p", {
    text: "Older guide notes may refer to the archived Alternative list." }));
  for (const part of guide?.sections || []) sheet.append(el("h2", {text: part.title}), guideMarkdown(part.markdown));
  return sheet;
}

function printDeck(data, owns = () => true, report) {
  const standins = deckStandinsOf(data);
  const current = () => owns() && standins === deckStandinsOf(data);
  return printCardSheet(playSheet(data), current, { report });
}

/** Serialize only the print builder's text structure, without links, pictures or active attributes. */
function playSheetMarkup(node) {
  const escaped = value => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  if (node.nodeType === 3) return escaped(node.textContent);
  const tag = (node.tagName || "").toLowerCase();
  if (["script","style","iframe","object","embed"].includes(tag)) return "";
  if (["img","svg"].includes(tag)) return escaped(node.getAttribute("alt") || node.getAttribute("aria-label") || "");
  const content = Array.from(node.childNodes || []).map(playSheetMarkup).join("");
  if (tag === "br" || tag === "hr") return `<${tag}>`;
  return ["article","section","div","span","h1","h2","h3","h4","p","pre","ul","ol","li","b","strong","em","i","blockquote","dl","dt","dd","table","thead","tbody","tr","th","td"].includes(tag)
    ? `<${tag}>${content}</${tag}>` : content;
}

function savedPlaySheet(data, when = new Date()) {
  const sheet = playSheet(data);
  const saved = el("p", {text: `Saved ${when.toISOString()}. This copy may be out of date; check Deck Lab before using it.`});
  return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    + '<title>Deck Lab play sheet</title><style>body{font:1rem/1.5 system-ui,sans-serif;max-width:50rem;margin:1rem auto;padding:0 1rem;overflow-wrap:anywhere}pre{white-space:pre-wrap}h1,h2{line-height:1.2}</style></head><body>'
    + playSheetMarkup(saved) + playSheetMarkup(sheet) + '</body></html>\n';
}

function downloadPlaySheet(data, trigger) {
  const name = `${data.summary.id.replaceAll("/", "-")}-${data.version}-play-sheet.html`;
  deckDownloadFile(savedPlaySheet(data), "text/html;charset=utf-8", name, trigger,
    "The play sheet couldn't be downloaded. Try Print play sheet instead.");
}

/** A pattern that finds the deck's card names (state.cards) in text, longest first, as whole words; null
 * when there are no cards. The guide's links and deck.js's key cards use it. */
function cardNamePattern() {
  if (typeof state === "undefined" || !state.cards || !state.cards.size) return null;
  return cardNamesPattern(state.cards.keys());
}

/** cardNamePattern's pattern for any card names (the library's detail pane, which has no state.cards). */
function cardNamesPattern(cardNames) {
  const names = [...new Set(cardNames)].sort((a, b) => b.length - a.length);
  if (!names.length) return null;
  const escape = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?<![\\p{L}\\p{N}])(?:${names.map(escape).join("|")})(?![\\p{L}\\p{N}])`, "gu");
}

/** Text of the play guide with the deck's card names as links that open the viewer (the "guide" group, so a
 * swipe goes through the cards the guide names, each once), drawn as text links, and mana symbols ({T}, {G})
 * drawn. */
function guideCardText(text) {
  const symbols = (part) => (typeof renderSymbols === "function" ? renderSymbols(part, {small: true}) : [part]);
  const pattern = cardNamePattern();
  if (!pattern) return symbols(text);
  const parts = []; let from = 0;
  for (const match of text.matchAll(pattern)) {
    parts.push(...symbols(text.slice(from, match.index)), cardLink({name: match[0]}, "guide", {inline: true}));
    from = match.index + match[0].length;
  }
  parts.push(...symbols(text.slice(from))); return parts.filter((p) => p !== "");
}


// ------------------------------------------------------- Deck tests

/** Keep the two everyday actions together. Optional tests and older evidence open in place. */
function deckTestsDisclosure(data, screen) {
  const details = el("details", { class: "more deck-tests analysis-card" }, el("summary", { text: "Deck tests" }));
  const half = data.summary.id.startsWith(BOX_PREFIX), defaultPart = half ? "matchups" : "gauntlet";
  const token = routeToken, viewer = state.profile;
  const here = () => token === routeToken && viewer === state.profile && deckScreen === screen
    && screen.view.tab === "analysis" && details.isConnected;
  const partChanged = (part, open) => {
    if (!here() || !details.open) return;
    if (open) screen.view.part = part;
    else if (screen.view.part === part) screen.view.part = defaultPart;
    deckAddress(screen);
  };
  let loaded = false, advanced, changes, duels, closed = false, advancedClosed = false;
  screen.rememberTestPart = part => {
    if (advanced?.open) partChanged(part, true);
  };
  screen.resumeTests = () => {
    if (!here() || !details.open || !advanced?.open) return;
    if (!screen.view.part) partChanged("advanced", true);
    screen.resumePod?.();
    screen.resumeCrosscheck?.();
  };
  screen.loadTests = () => {
    if (!here() || !details.open) return;
    if (!loaded) {
      loaded = true;
      const edit = variantEditLink(data);
      const pod = deckPodLink(data), crosscheck = crosscheckSection(data);
      if (pod || crosscheck) {
        const summary = el("summary", { text: pod ? "Four-player and XMage tests" : "XMage cross-check" });
        advanced = screen.advancedTests = el("details", { class: "more deck-other-tests", id: "sec-advanced" },
          summary, pod, crosscheck);
        // Let native activation keep focus on the summary. Reveal the heading after it opens.
        summary.addEventListener("click", () => {
          if (advanced.open) return;
          requestAnimationFrame(() => {
            if (here() && details.open && advanced.open)
              (pod || crosscheck).querySelector("h2")?.scrollIntoView({ block: "nearest" });
          });
        });
        advanced.addEventListener("toggle", () => {
          if (!here() || !details.open) return;
          if (advanced.open) {
            if (!["pod", "crosscheck"].includes(screen.view.part)) partChanged("advanced", true);
            if (advancedClosed) screen.resumeTests();
          } else if (ADVANCED_DECK_TEST_PARTS.includes(screen.view.part)) {
            partChanged(screen.view.part, false);
          }
          advancedClosed = !advanced.open;
        });
      }
      if (variantTestsVisible(data)) changes = deckTestHistory("Saved change tests", () => variantTestsSection(data),
        open => partChanged("tests", open));
      if (!half) duels = deckTestHistory("Saved one-on-one matchups", () => deckMatchupsPart(data),
        open => partChanged("matchups", open));
      add(details, [el("div", { class: "actions" }, edit, runActivityButton()), gauntletSection(data),
        changes?.node, duels?.node, half ? deckMatchupsPart(data) : null, advanced]);
    }
    const part = screen.view.part;
    if (part === "tests") changes?.open();
    if (part === "matchups") duels?.open();
    if (ADVANCED_DECK_TEST_PARTS.includes(part)) {
      if (!advanced || (part !== "advanced" && !advanced.querySelector(`#${deckPartId(part)}`)))
        partChanged(advanced ? "advanced" : defaultPart, true);
      if (advanced) advanced.open = true;
    }
  };
  screen.tests = details;
  details.addEventListener("toggle", () => {
    if (!here()) return;
    if (details.open) {
      if (!DECK_TEST_PARTS.includes(screen.view.part)) partChanged(advanced?.open ? "advanced" : defaultPart, true);
      if (closed) screen.resumeTests();
      if (!loaded) screen.loadTests();
    } else if (DECK_TEST_PARTS.includes(screen.view.part)) {
      delete screen.view.part;
      deckAddress(screen);
    }
    closed = !details.open;
  });
  return details;
}

/** A bookmarked result opens its history immediately. Other visits defer the read. */
function deckTestHistory(label, makeSection, onToggle) {
  const node = el("details", { class: "more" }, el("summary", { text: label }));
  let loaded = false;
  const load = () => {
    if (!node.open || loaded || !node.isConnected) return;
    loaded = true;
    add(node, [makeSection()]);
  };
  node.addEventListener("toggle", () => { load(); onToggle(node.open); });
  return { node, open() { node.open = true; load(); } };
}

/** Saved Forge duels, including earlier lists. A Beginner Box half links to its playable pairings. */
function deckMatchupsPart(data) {
  const s = data.summary;
  const section = el("section", {class: "deck-section deck-mu", id: "sec-matchups", "aria-labelledby": "h-matchups"},
    el("h2", {id: "h-matchups", class: "sr-only", text: "Matchups"}));
  if (s.id.startsWith(BOX_PREFIX)) {
    const counts = api("/api/matchups").then(resultCounts);
    section.append(note("A Beginner Box half is never played on its own, so Forge plays its pairings instead."),
      pairingLinks(s.id, "Matchups for its pairings:", counts));
    return section;
  }
  const content = el("div", {class: "mu-deck-content"});
  const url = `/api/deck?id=${encodeURIComponent(s.id)}&version=${data.version}`;
  const token = routeToken;
  const updates = matchupRefreshStatus();
  section.append(content);
  let m = data.matchups;
  const place = (change) => typeof keepPlace === "function" ? keepPlace(change) : change();
  const draw = () => place(() => drawDeckMatchups(content, data, m, load));
  let watching = false;
  const watch = () => {
    if (watching) return;
    watching = true;
    section.append(updates.node);
    watchMatchupUpdates({token, host: () => section, url, view: updates,
      active: () => (m?.running || []).length > 0,
      onLost(error) {
        if (token === routeToken && [403, 404].includes(error.status)) route();
      },
      onFresh(fresh) {
        if (JSON.stringify(fresh.matchups) === JSON.stringify(m)) return;
        m = data.matchups = fresh.matchups;
        replaceMatchupContent(content, draw);
      }});
  };
  // Fetch the list's matchups (again, for Try again) and draw them.
  function load() {
    if (token !== routeToken) return;
    clear(content).append(loadingBox("Loading this list's matchups…"));
    api(url).then((fresh) => {
      if (token !== routeToken) return;
      m = data.matchups = fresh.matchups;
      draw();
      watch();
    }).catch((e) => {
      if (token !== routeToken) return;
      if ([403, 404].includes(e.status)) { route(); return; }
      place(() => clear(content).append(loadFailed("This list's matchups", e, load)));
    });
  }
  if ("matchups" in data) {
    draw();
    watch();
  } else {
    load();
  }
  return section;
}


/** Draw the Matchups tab's content from m (/api/deck's "matchups"; null when the server couldn't load them,
 * then retry, when given, fetches them again),
 * with the matchup screens' pieces (matchups-overview.js deckResultParts, earlierEngineLine, earlierFlags;
 * matchups.js aiLimitsParts; matchups-cards.js deckCardStats; matchups-results.js pilotFlag). */
function drawDeckMatchups(host, data, m, retry = null) {
  const s = data.summary;
  clear(host);
  if (!m) {
    host.append(loadFailed("Forge's results", null, retry));
    return;
  }
  const version = data.versions.length > 1 ? listName(data.version, true) : "list";
  const running = m.running || [];
  const flag = pilotFlag(m.ai, s.title, {deckPage: true});
  const otherLine = earlierEngineLine(m);
  const earlier = earlierFlags(m);
  add(host, [
    forgeBox(m.forge),
    flag,
    running.length ? el("section", {class: "deck-mu-part", "aria-labelledby": "h-mu-running"},
      el("h2", {id: "h-mu-running", text: "Playing now"}),
      el("ul", {class: "mu-list"}, running.map((r) => runningRow(r, {against: true})))) : null,
    el("section", {class: "deck-mu-part", "aria-labelledby": "h-mu-results"},
      el("h2", {id: "h-mu-results", text: "Simulated 1v1 matchups"}),
      el("p", {class: "sub", text: "Saved Forge duels against other decks."}),
      deckResultParts(m, version)),
    otherLine,
    // Folded, unless the earlier games found something to warn about.
    m.ai ? el("details", {class: "more deck-mu-ai", open: earlier ? true : null},
      el("summary", {text: "What Forge's AI can't play"}),
      aiLimitsParts(m.ai, s.title, {deckPage: true, otherSaid: !!otherLine, earlier})) : null,
    deckCardStats(m, version, {otherSaid: !!otherLine, data}),
    deckDevelopmentPart(data)]);
}
