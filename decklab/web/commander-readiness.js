/* The Commander pregame conversation, from the displayed list's existing stats.
 * These are detected cards and a declared aim, never a certificate of power level. */
"use strict";

function commanderDatesStale(data) {
  return (data.dates_stale === undefined ? data.stale : data.dates_stale) !== false;
}

function commanderDataNeedsReview(br) {
  const data = br.data || {};
  return commanderDatesStale(data) || data.official_unknown !== false
    || !!data.cards_older_than_announcement || !!data.rules_older_than_announcement;
}

function commanderDataNote(br) {
  const data = br.data || {};
  return el("div", { class: "commander-data" },
    el("p", { class: "sub", text: `Scryfall card data (Game Changers and ban list): ${data.cards_date || "date unknown"}. ` +
      `Community effect tags: ${data.tags_date || "date unknown"}. ` +
      `Commander Spellbook's two-card combos: ${data.combos_date || "date unknown"}.` }),
    commanderDatesStale(data) ? el("p", { class: "sub", text: "These checks may be out of date. " +
      `A data date is unknown, in the future or more than ${data.max_age_days || 7} days old; check the current lists before playing.` }) : null,
    ...officialNotes(data));
}

/** Keep the data's age visible on the disclosure even while the dates and sources are folded. */
function commanderDataDisclosure(br, ...notes) {
  const stale = commanderDataNeedsReview(br);
  return el("details", { class: "more commander-about" },
    el("summary", { text: stale ? "About these checks (data may be out of date)" : "About these checks" }), ...notes,
    commanderDataNote(br));
}

/** What Wizards' latest Commander announcement says about these checks (bracket.data, E9-S24): announced
 * after the card data, after the bracket rules, or unknown. Never says the lists are current. */
function officialNotes(data) {
  const notes = [];
  const a = data.official_announcement;
  const link = (text) => a && a.url ? el("a", { href: a.url, target: "_blank", rel: "noopener", text }) : text;
  if (a && a.date && data.official_unknown === false) notes.push(el("p", { class: "sub" }, "Wizards' latest Commander announcement: ", link(a.date),
    data.official_checked ? ` (last checked ${data.official_checked}).` : "."));
  if (a && data.cards_older_than_announcement) notes.push(el("p", { class: "sub" }, "Wizards announced a Commander change on ",
    link(a.date), `, after this card data (${data.cards_date || "date unknown"}); update the card data.`));
  if (a && data.rules_older_than_announcement) notes.push(el("p", { class: "sub" }, "Deck Lab's bracket rules are older than Wizards' ",
    link(`${a.date} announcement`), ", so they may be out of date."));
  if (data.official_unknown !== false) notes.push(el("p", { class: "sub", text: "The date of Wizards' latest Commander announcement is unknown " +
    `(${data.official_checked ? `last checked ${data.official_checked}` : "never checked"}), so these checks can't say they're current.` }));
  return notes;
}

/** The combo list's answer (bracket.combos): checked, with its date, or null when it couldn't be read
 * (or the server is older than the check). Not checked is never "none found". */
function comboCheck(br) {
  const c = br && br.combos;
  if (!c || c.checked !== true || !Array.isArray(c.matches)) return null;
  return { matches: c.matches, date: (c.list_date || "").slice(0, 10) || "an unknown date" };
}

/** One two-card combo: its pieces as card links joined with " + ", what it does in short, whether it needs
 * a payoff or counts for the bracket, and a link to it on Commander Spellbook. */
function comboItem(m, group) {
  const item = el("li", {});
  (m.names || []).forEach((name, i) => {
    if (i) item.append(" + ");
    item.append(cardLink({ name }, group, { inline: true }));
  });
  item.append(`${comboWords(m)} `,
    el("a", { href: m.url, target: "_blank", rel: "noopener", text: "Commander Spellbook" }));
  return item;
}

/** What a two-card combo does in short and whether it needs a payoff or counts for the bracket, after its
 * pieces (": Infinite damage, Infinite lifegain, …. None in Brackets 1-3."). */
function comboWords(m) {
  const results = m.results || [];
  const what = results.slice(0, 2).join(", ") + (results.length > 2 ? ", …" : "");
  // Spellbook calls a lock's "Lock" a helper result, but a lock needs nothing more.
  const note = m.floor === 5 ? " Counts as mass land denial." : m.raises_floor ? " None in Brackets 1-3."
    : m.standalone === false && m.class !== "lock" && m.class !== "mass_land_denial" ? " Needs a payoff." : "";
  return `${what ? `: ${what}.` : "."}${note}`;
}

/** What the two-card combo check found, for What opponents will face, (unlabelled, under its own check
 * line) the Commander rules in Analysis and (item drawing each combo as text) the printed play sheet. */
function comboFindings(br, group, labelled = true, item = (m) => comboItem(m, group)) {
  const check = comboCheck(br);
  const line = (text) => el("p", {}, labelled ? el("b", { text: "Two-card combos: " }) : null,
    labelled ? text : text[0].toUpperCase() + text.slice(1));
  if (!check) return line("not checked (combo list unavailable).");
  if (!check.matches.length) return line(`none found in Commander Spellbook's two-card combos (list of ${check.date}).`);
  return el("div", {},
    line(`the list holds both pieces of ${check.matches.length === 1 ? "this combo" : `these ${check.matches.length} combos`} ` +
      `(Commander Spellbook's two-card combos, list of ${check.date}).`),
    el("ul", { class: "commander-combos" }, check.matches.map(item)));
}

/** Informative complete triples; never folded into the counted floor or an early-game hint. */
function threeComboFindings(commander, group, { print = false, level = 4 } = {}) {
  const result = commander?.three_card_combos;
  const part = el("section", {class: "commander-three-combos"}, el(`h${level}`, {text: "Three-card combos"}),
    el("p", {class: "sub", text: "These findings never raise the minimum bracket. No early-combo timing is judged."}));
  if (!result || result.checked !== true || !Array.isArray(result.matches)) {
    part.append(el("p", {text: "Three-card combos weren't checked (combo data unavailable or incomplete)."}));
    return part;
  }
  const matches = result.matches.slice(0, 25);
  const total = Number.isSafeInteger(result.total) && result.total >= matches.length ? result.total : matches.length;
  const date = (result.list_date || "").slice(0, 10) || "date unknown";
  part.append(el("p", {class: "sub", text: total ? `${num(total)} complete three-card combos found; showing ${matches.length} (cached list: ${date}).`
    : `No complete three-card combos found in the checked list (cached list: ${date}).`}));
  if (matches.length) part.append(el("ul", {class: "commander-combos"}, matches.map(match => print
    ? el("li", {text: `${(match.names || []).join(" + ")}${comboWords({...match, floor: 1, raises_floor: false})}`})
    : comboItem({...match, floor: 1, raises_floor: false}, group))));
  return part;
}

/** The shown list's pregame facts (E9-S05), or null when its Commander checks weren't loaded: the stats'
 * commander part (k) and bracket answer (br), the effect groups, those found, cards without data, the combo
 * check, the combos raising the floor and the lead sentence's words. The page and the printed play sheet
 * (commanderPrintPart) both read it. */
function commanderTableFacts(data) {
  const k = data.stats && data.stats.commander, br = k && k.bracket;
  if (!br) return null;
  const groups = [["Game Changers", br.game_changers, "Game Changer"],
    ["Mass land denial", br.mass_land_denial, "mass land denial card"],
    ["Extra turns", br.extra_turns, "extra-turn card"]];
  const found = groups.filter(([, list]) => list && list.length);
  const unknown = br.unknown_cards || [...new Set((data.stats.unresolved || [])
    .filter((u) => u.section !== "Sideboard").map((u) => u.name))];
  const combos = comboCheck(br);
  const raising = combos ? combos.matches.filter((m) => m.raises_floor) : [];
  const incomplete = groups.some(([, list]) => list == null) || unknown.length > 0 || !combos;
  const target = data.summary.target_bracket;
  const aboveAim = Number.isInteger(target) && Number.isInteger(br.minimum) && br.minimum > target;
  let lead = target ? `Aims for Bracket ${target}` : "No target bracket set";
  // A combo's floor is never called a requirement: whether it's intended isn't checked. cards_minimum is the
  // minimum without the combos (an older server without it: the whole minimum, worded as before).
  const bar = target || 1;
  const cardsMinimum = typeof br.cards_minimum === "number" ? Math.min(br.cards_minimum, br.minimum) : br.minimum;
  if (cardsMinimum > bar) lead += `; the cards found require at least Bracket ${cardsMinimum}`;
  if (br.minimum > Math.max(cardsMinimum, bar) && raising.length) {
    lead += `${cardsMinimum > bar ? ", and" : ";"} ${raising.length === 1 ? "a two-card combo it holds puts" : "the two-card combos it holds put"} ` +
      `it at Bracket ${br.minimum} or higher, unless ${raising.length === 1 ? "the combo isn't" : "they aren't"} intended`;
  }
  if (!found.length && !raising.length) lead += incomplete ? ": the card checks are incomplete."
    : combos.matches.length ? ": no Game Changers, extra turns or mass land denial found; the two-card combos it holds don't raise the bracket."
      : ": no Game Changers, extra turns, mass land denial or two-card combos found.";
  else lead += ".";
  return { k, br, groups, found, unknown, combos, raising, target, aboveAim, lead, incomplete, cardsMinimum, tutors: tutorFacts(br) };
}

/** The bracket answer's tutors (E9-S29): null when the answer has none (an older server), else whether
 * they were counted and the distinct names found. They inform only: the lead and the bracket don't move. */
function tutorFacts(br) {
  const t = br && br.tutors;
  if (!t || typeof t !== "object") return null;
  if (t.checked !== true) return { checked: false, names: [] };
  return { checked: true, names: [...new Set((Array.isArray(t.cards) ? t.cards : []).map((c) => c.name))] };
}

/** The tutors' line for What opponents will face and the printout: none found, not counted, or the
 * names, each drawn by name(). */
function tutorLine(tutors, name) {
  const line = el("p", {}, el("b", { text: "Tutors: " }));
  if (!tutors.checked) line.append("not counted (tutor tag data unavailable).");
  else if (!tutors.names.length) line.append("none found in the checked cards.");
  else {
    tutors.names.forEach((n, i) => { if (i) line.append(", "); line.append(name(n)); });
    line.append(".");
  }
  return line;
}

/** What Wizards' official bracket text says about tutors at the target bracket (E9-S29, bracket.tutor_rules):
 * the wording Deck Lab keeps, quoted with its date, or that it isn't known. Null for an older server's answer.
 * It informs only, like the count: the text sets no number today, so nothing warns. */
function tutorRulesText(br, target) {
  const r = br && br.tutor_rules;
  if (!r || typeof r !== "object") return null;
  if (r.known !== true) return `What Wizards' bracket text says about tutors isn't known: ${r.reason || "it can't be read"}.`;
  const entry = (Array.isArray(r.brackets) ? r.brackets : []).find((b) => b && b.number === target) || null;
  const where = entry ? ` at Bracket ${target}` : "";
  let text = entry && Number.isInteger(entry.limit) ? `Wizards' bracket text allows at most ${entry.limit} tutors${where}.`
    : `Wizards' bracket text sets no limit on tutors${where}.`;
  text += ` Its update of ${r.date} says: “${r.says}”`;
  if (entry && entry.says) text += ` Bracket ${target} players expect “${entry.says}”.`;
  return `${text} (Wording read ${r.read_on}.)`;
}

const TUTOR_NOTE = "Tutors are cards that search the library for a card; searches for lands only aren't counted, " +
  "and tutors don't change the bracket here.";

/** A spoken summary for the printed play sheet, with the cards and floor-raising combos named. */
function commanderTableSentence(facts) {
  const sentence = el("p", { class: "commander-table-summary", text: facts.lead });
  for (const [label, list] of facts.found) {
    sentence.append(" ", label, ": ");
    const unique = [...new Map(list.map((entry) => [entry.name, entry])).values()];
    unique.forEach((entry, i) => {
      if (i) sentence.append(", ");
      sentence.append(entry.name);
    });
    sentence.append(".");
  }
  if (facts.raising.length) {
    sentence.append(" Holds both pieces of ", facts.raising.length === 1 ? "a two-card combo" : "two-card combos", ": ");
    facts.raising.forEach((m, i) => {
      if (i) sentence.append(", ");
      (m.names || []).forEach((piece, j) => {
        if (j) sentence.append(" + ");
        sentence.append(piece);
      });
    });
    sentence.append(".");
  }
  if (facts.tutors && facts.tutors.names.length) {
    sentence.append(" Tutors: ");
    facts.tutors.names.forEach((n, i) => {
      if (i) sentence.append(", ");
      sentence.append(n);
    });
    sentence.append(".");
  }
  return sentence;
}

const COMMANDER_CHECK_LIMITS = "Named two- and three-card combos from Commander Spellbook's list are checked, and the list can miss some. " +
  "Three-card findings never raise the minimum bracket. Combos of four or more cards, combos needing a card that isn't named, intent to take multiple extra turns (e.g. recursion or copy loops), " +
  "how quickly the deck wins and your intent aren't checked. " +
  "Agree on the game with the table; these card checks alone don't establish a bracket.";

function commanderCheckIssue(data, facts, rules, effects) {
  const k = data.stats?.commander;
  const broken = k?.ok === false;
  let heading, bracketOnly = false;
  if (broken) heading = "Deck rules need attention before play";
  else if (!facts) heading = "Commander checks are unavailable";
  else if (commanderRulesIncomplete(data.stats)) heading = "Deck rules are only partly checked";
  else if (facts.incomplete || !Number.isInteger(facts.br.minimum)) {
    heading = "Bracket checks are incomplete";
    bracketOnly = true;
  } else return null;
  const issue = el("div", { class: "box box-warn" }, el("h3", { class: "box-head", text: heading }));
  if (broken && k.problems?.length) issue.append(el("p", { text: k.problems[0] }));
  if (broken && (!facts || facts.incomplete)) issue.append(el("p", { text: "The bracket checks are also incomplete." }));
  issue.append(el("a", { class: "btn btn-secondary", text: bracketOnly ? "Review bracket findings" : "Review rules",
    href: versionHref(data, data.version, { tab: "analysis" }),
    onclick: event => {
      if (event.button > 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (bracketOnly) {
        effects.open = true;
        const summary = effects.querySelector("summary");
        summary.focus({ preventScroll: true });
        summary.scrollIntoView();
        return;
      }
      if (rules) rules.open = true;
      openDeckTab("analysis", { to: k ? "h-commander" : "sec-stats" });
    } }));
  return issue;
}

function commanderMinimumLabel(br, incomplete) {
  if (!Number.isInteger(br?.minimum)) return "Unknown";
  if (incomplete) return br.minimum > 1 ? `At least Bracket ${br.minimum}` : "Partly checked";
  return br.label || `Bracket ${br.minimum} or higher`;
}

function commanderBracketSummary(data, facts) {
  const target = data.summary.target_bracket, br = facts?.br;
  const floor = el("dd", { text: commanderMinimumLabel(br, facts?.incomplete) });
  if (facts?.raising.length && br.minimum > facts.cardsMinimum) {
    floor.append(el("p", { class: "sub",
      text: `Assumes the two-card ${facts.raising.length === 1 ? "combo is" : "combos are"} intended. Cards alone give a minimum of Bracket ${facts.cardsMinimum}.` }));
  }
  if (facts?.aboveAim) {
    floor.append(el("div", {}, status("warn", "Above the declared aim")));
  }
  if (br && commanderDataNeedsReview(br)) floor.append(el("p", { class: "sub", text: "Commander data may be out of date." }));
  return el("dl", { class: "commander-brackets" },
    el("div", {}, el("dt", { text: "Declared bracket aim" }), el("dd", { text: target ? `Bracket ${target}` : "No target set" })),
    el("div", {}, el("dt", { text: "Detected minimum" }), floor));
}

function commanderEffectsSummary(facts) {
  const counts = facts.found.map(([, list, label]) => plural(new Set(list.map(card => card.name)).size, label));
  if (facts.tutors?.names.length) counts.push(plural(facts.tutors.names.length, "tutor"));
  if (facts.combos?.matches.length) counts.push(plural(facts.combos.matches.length, "two-card combo"));
  return el("summary", { id: "commander-effects" }, el("span", {}, "What opponents will face",
    counts.length ? el("span", { class: "sub commander-effect-counts", text: counts.join(" · ") }) : null));
}

function commanderReadiness(data, rulesPanel = null) {
  if (data.summary.kind !== "commander") return null;
  const heading = el("h2", { id: "h-commander-table", text: "At the Commander table" });
  const section = el("section", { class: "deck-section analysis-card commander-readiness", "aria-labelledby": "h-commander-table" }, heading);
  const facts = commanderTableFacts(data);
  const rules = rulesPanel ? el("details", { class: "more commander-rules" }, el("summary", { text: "Commander rules" }), rulesPanel) : null;
  if (!facts) {
    add(section, [commanderCheckIssue(data, facts, rules), commanderBracketSummary(data, facts), rules, commanderNightPart(data, facts)]);
    return section;
  }
  const { k, br, groups, unknown, target } = facts;
  const effects = el("details", { id: "commander-pregame", class: "more" }, commanderEffectsSummary(facts));
  if (unknown.length) effects.append(el("p", { class: "sub", text: `Cards without data: ${unknown.join(", ")}.` }));
  for (const [label, list] of groups) {
    effects.append(el("div", {}, el("p", {}, el("b", { text: `${label}: ` }),
      list == null ? "not checked (effect data unavailable)." : list.length ? null : "none found in the checked cards."),
      cardNames(list, "commander-readiness", { distinct: true })));
  }
  if (br.fast_mana_game_changers?.length) {
    effects.append(el("div", {}, el("p", {}, el("b", { text: "Permanent fast mana (Game Changers): " })),
      cardNames(br.fast_mana_game_changers, "commander-readiness", { distinct: true })));
  }
  if (facts.tutors) effects.append(tutorLine(facts.tutors, (name) => cardLink({ name }, "commander-readiness", { inline: true })));
  effects.append(comboFindings(br, "commander-readiness"));
  effects.append(threeComboFindings(k, "commander-readiness", { level: 4 }));
  const about = commanderDataDisclosure(br, el("p", { class: "sub", text: COMMANDER_CHECK_LIMITS }));
  about.id = "commander-check-sources";
  about.append(el("p", { class: "sub", text: "Mass land denial means removing or locking down many lands. " +
    (facts.tutors ? `${TUTOR_NOTE} ` : "") + "Community tags can miss cards or flag effects you don't intend to use." }));
  const tutorRules = tutorRulesText(br, target);
  if (tutorRules) about.append(el("p", { class: "sub tutor-rules", text: tutorRules }));
  if (target === 2) about.append(el("p", { class: "sub", text: "Bracket 2 (Battlecruiser) aims for a straightforward, social game with time to develop; " +
    "expect around eight turns before a win or loss. At most one extra-turn card can fit, with no intent to take multiple extra turns." }));
  const source = data.stats.sources && data.stats.sources["wizards-commander"];
  if (source) about.append(el("p", {}, el("a", { href: source.url, target: "_blank", rel: "noopener", text: "Commander brackets and Game Changers" })));
  const fixes = facts.aboveAim ? bracketFixesPart(data) : null;
  add(section, [commanderCheckIssue(data, facts, rules, effects), commanderBracketSummary(data, facts), effects,
    rules, commanderNightPart(data, facts),
    fixes ? el("details", { class: "more" }, el("summary", { text: "Review bracket cuts" }), fixes) : null, about]);
  return section;
}

/** The printed play sheet's At the table (E9-S27), for a Commander deck only: the pregame sentence, what
 * opponents will face and the two-card combos the shown list holds, as plain text from the facts the page
 * already loaded, with the card data's dates. Never fetches; facts that weren't loaded are said to be so.
 * Nothing here reads the inventory (the one-card-away combos are left out). */
function commanderPrintPart(data) {
  if (data.summary.kind !== "commander") return [];
  const heading = el("h2", { text: "At the table" });
  const facts = commanderTableFacts(data);
  if (!facts) return [heading, el("p", { class: "print-warning", text: "The Commander checks weren't loaded, so this sheet " +
    "can't say what opponents will face. Check the list before naming a bracket." })];
  const { k, groups, unknown } = facts;
  const parts = [heading, commanderTableSentence(facts)];
  if (k.ok === false) parts.push(el("p", { class: "print-warning", text: "Deck rules need attention before this list can be played." }));
  else if (commanderRulesIncomplete(data.stats)) parts.push(el("p", { class: "print-warning", text: "Deck rules were only partly checked." }));
  if (k.unchecked?.length) parts.push(el("ul", {}, k.unchecked.map(text => el("li", { text }))));
  if (k.notes?.length) parts.push(el("ul", {}, k.notes.map(text => el("li", { text }))));
  if (unknown.length) parts.push(el("p", { text: `Cards without data: ${unknown.join(", ")}. The checks are incomplete.` }));
  for (const [label, list] of groups) parts.push(el("p", {}, el("b", { text: `${label}: ` }),
    list == null ? "not checked (effect data unavailable)."
      : list.length ? `${[...new Set(list.map((entry) => entry.name))].join(", ")}.` : "none found in the checked cards."));
  if (facts.br.fast_mana_game_changers?.length) {
    parts.push(el("p", {}, el("b", { text: "Permanent fast mana (Game Changers): " }),
      `${[...new Set(facts.br.fast_mana_game_changers.map((entry) => entry.name))].join(", ")}.`));
  }
  if (facts.tutors) parts.push(tutorLine(facts.tutors, (name) => name), el("p", { text: TUTOR_NOTE }));
  const rules = tutorRulesText(facts.br, facts.target);
  if (rules) parts.push(el("p", { class: "tutor-rules", text: rules }));
  // Each combo as text: on paper there's no viewer or link to follow.
  parts.push(comboFindings(facts.br, null, true, (m) => el("li", { text: `${(m.names || []).join(" + ")}${comboWords(m)}` })));
  parts.push(threeComboFindings(k, null, {print: true, level: 3}));
  parts.push(el("p", { text: COMMANDER_CHECK_LIMITS }), commanderDataNote(facts.br));
  return parts;
}
