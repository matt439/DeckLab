/* Analysis' opening-hand and mana model. The disclosure shows cached results or starts
   the model on request. The model runs on the selected list, independent of inventory. */
"use strict";

function ordinal(n) {
  const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return `${n}${s}`;
}

/** "2, 3 or 4" */
function orList(items) {
  return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} or ${items[items.length - 1]}`;
}

/** Opening the model is explicit even when Analysis was reached from the deck's Cards tab. */
function practiceSection(data) {
  const body = el("div", { class: "practice" });
  const section = el("details", { class: "deck-section more", id: "sec-practice" },
    el("summary", { text: "Opening hands and land drops" }), body);
  const current = deckAnalysisOwner(section, data);
  let loaded = false;
  section.addEventListener("toggle", () => {
    if (!section.open || loaded || !current()) return;
    loaded = true;
    if (data.summary.id.startsWith(BOX_PREFIX)) {
      body.append(note("A Beginner Box half is played with another half. Choose a pairing to check its opening hands and mana."),
        pairingLinks(data.summary.id, "Choose a pairing:"));
    } else if (data.practice?.status === "done") {
      drawPractice(body, data.practice.result, data);
    } else if (data.practice?.status === "error") {
      practiceError(body, data, current, new ApiError(0, data.practice.error), data.practice.retryable !== false);
    } else {
      runPractice(body, data, current, false);
    }
  });
  return section;
}

/** Ask for the result until it's there, showing progress meanwhile. retry: start a failed run again. */
async function runPractice(body, data, current, retry) {
  if (!current()) return;
  const base = `/api/goldfish?id=${encodeURIComponent(data.summary.id)}&version=${data.version}`;
  const progress = practiceProgress();
  // Each change to the part keeps the reader's place below it (keepPlace).
  keepPlace(() => clear(body).append(progress.node));
  let url = base + (retry ? "&retry=1" : "");
  let poll = false;
  for (;;) {
    let answer;
    try {
      answer = await api(url, { poll });
    } catch (e) {
      if (current()) keepPlace(() => practiceError(body, data, current, e));
      return;
    }
    if (!current()) return;
    if (answer.status === "done") {
      keepPlace(() => drawPractice(body, answer.result, data));
      return;
    }
    if (answer.status === "error") {
      keepPlace(() => practiceError(body, data, current, new ApiError(0, answer.error), answer.retryable !== false));
      return;
    }
    keepPlace(() => progress.update(answer));
    poll = true;
    url = base;             // the next asks join the run this one started
    await sleep(POLL_MS);
    if (!current()) return;
  }
}

function practiceProgress() {
  const title = el("h3", { text: "Getting the practice games ready…" });
  const bar = progressBar("Practice games played");
  const setBar = bar.set;
  // The count changes on every answer, so it isn't announced; the title is, only when it changes.
  const text = el("p", { text: "Asking the PC…" });
  const phase = el("p", { class: "sr-only", role: "status" });
  const announce = () => { if (phase.textContent !== title.textContent) phase.textContent = title.textContent; };
  const node = el("div", { class: "box box-info practice-running" },
    el("div", { class: "practice-running-head" }, el("span", { class: "spinner", "aria-hidden": "true" }), title),
    phase, bar.node, text,
    el("p", { class: "sub", text: "Deck Lab saves the result for this list." }));
  return {
    node,
    update(answer) {
      const { done, total } = answer.progress || {};
      if (answer.queued && answer.ahead > 0) {
        title.textContent = "Waiting for another simulation";
        const n = answer.ahead;
        text.textContent = `${plural(n, "other run")} ${n === 1 ? "is" : "are"} ahead of this one; ` +
          `it starts as soon as ${n === 1 ? "that's" : "they're"} done.`;
        setBar(0);
      } else if (total) {
        title.textContent = "Playing practice games…";
        text.textContent = `${thousands(done)} of ${thousands(total)} games played.`;
        setBar(done / total);
      } else {
        title.textContent = "Playing practice games…";
        text.textContent = "Starting…";
      }
      announce();
    },
  };
}

function practiceError(body, data, current, error, retryable = true) {
  const code = error.status ? ` (error ${error.status})` : "";
  let action = null;
  if (retryable) {
    action = el("button", { type: "button", class: "btn btn-primary", text: "Try again",
      onclick: () => runPractice(body, data, current, true) });
  } else if (canEditDeck(data.summary)) {
    action = el("a", { class: "btn btn-primary", href: editHref(data.summary.id, data.version), text: "Edit cards" });
  }
  clear(body).append(el("div", { class: "box box-crit", role: "alert" },
    el("h3", { text: "The practice games couldn't be played" }),
    el("p", { text: error.message + code }),
    action ? el("div", { class: "actions" }, action) : null));
}

/** A setup's button: its name, and a few words under it (a Commander deck's two-player games are 1v1). */
function setupButton(setup, kind, onclick) {
  const oneVsOne = kind === "commander" ? "1v1, " : "";
  const sub = { multiplayer: "3 or more players", play: `${oneVsOne}you go first`, draw: `${oneVsOne}you go second` };
  return el("button", { type: "button", onclick, "aria-label": [setup.label, sub[setup.id]].filter(Boolean).join(", ") },
    el("span", { class: "setup-main", text: setup.label }),
    sub[setup.id] ? el("span", { class: "setup-sub", text: sub[setup.id] }) : null);
}

function drawPractice(body, result, data) {
  const setups = result.setups;
  const ids = setups.map((s) => s.id);
  const remembered = state.practiceSetup[result.kind];
  const panels = el("div", { class: "panels" });
  const setupText = el("p", { class: "sub setup-text" });
  const buttons = setups.map((s) => setupButton(s, result.kind, () => choose(s.id)));
  function choose(id) {
    state.practiceSetup[result.kind] = id;
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(ids[i] === id)));
    setupText.textContent = setups.find((s) => s.id === id).text.replace(/\s*\(CR [^)]*\)/g, "");
    clear(panels).append(...setupPanels(result, result.results[id]));
    if (body.isConnected) drawCharts();
  }
  add(clear(body), [
    warningsBox(result.warnings, "About these practice games"),
    el("p", { class: "sub", text: `Deck Lab draw and mana model · ${listName(data.version)} · ${thousands(result.games)} games per setup, first ${result.turns} turns played alone.` }),
    el("div", { class: "setup-pick" },
      el("div", { class: "segmented", role: "group", "aria-label": "Which practice games to show" }, buttons)),
    setupText,
    panels,
    practiceIntro(result, ...practiceAbout(result))]);
  choose(ids.includes(remembered) ? remembered : ids[0]);
}

function setupPanels(result, r) {
  return [mulliganPanel(r), stuckPanel(r), landDropPanel(r), practiceCommanderPanel(result, r)].filter(Boolean);
}

/** A figure with a short unit, a name and one sentence saying what it means. */
function statRow(value, unit, name, sentence) {
  return el("li", {},
    el("div", { class: "stat-figure" }, el("span", { class: "stat-value", text: value }),
      unit ? el("span", { class: "stat-unit", text: unit }) : null),
    el("div", { class: "stat-words" }, el("b", { text: name }), el("p", { text: sentence })));
}

// Opening hands -----------------------------------------------------------------

function mulliganPanel(r) {
  const m = r.mulligans;
  const free = m.free_rate != null;
  const kept7 = (m.kept.find((k) => k.cards === 7) || { share: 0 }).share;
  const tiles = [
    tile("Keepable 7-card hands", pct(kept7), free ? "of games (including free mulligan)" : "of games, without mulliganing"),
    free ? tile("Kept fewer than 7", pct(1 - kept7), "of games: mulligans that cost a card")
      : tile("Mulligans", pct(m.rate), "of games"),
    free ? tile("Took the free mulligan", pct(m.free_rate), "of games: a new 7 at no cost") : null,
  ].filter(Boolean);
  return el("section", { class: "panel", "aria-labelledby": "h-mulligans" },
    el("h3", { id: "h-mulligans", text: "Opening hands" }),
    el("div", { class: "tiles" }, tiles));
}

// Mana screw and flood ----------------------------------------------------------

function stuckPanel(r) {
  const s = r.stuck;
  const f = r.flood;
  const c = r.colours;
  const rows = [];
  if (s.games != null) {
    rows.push(statRow(pct(s.games), "of games", "Stuck on lands",
      `On turn ${orList(s.turns)} you had no land to play while holding a spell one more land would have cast.`));
  }
  if (f.turns != null) {
    rows.push(statRow(pct(f.turns), `of turns ${f.from_turn} to ${f.to_turn}`, "Flooded",
      "Your hand had no spells left, only lands or nothing, so there was nothing to spend mana on."));
  }
  if (c?.by_turn?.length && c.screw_turns != null) {
    rows.push(statRow(pct(c.screw_turns), "of turns", "Colour screw",
      "Enough total mana for a spell in hand, but missing a needed colour."));
  }
  return el("section", { class: "panel", "aria-labelledby": "h-stuck" },
    el("h3", { id: "h-stuck", text: "Mana screw and flood" }),
    el("ul", { class: "stat-rows" }, rows),
    el("p", { class: "sub" }, `Missed land drops: ${num(s.missed_drops)} of turns 1 to ${s.missed_turns} on average.`,
      f.games != null ? ` Games flooded on ${f.game_turns} or more turns: ${pct(f.games)}.` : ""));
}

// Key turn land drops -----------------------------------------------------------

function landDropPanel(r) {
  const onTime = r.land_drops.on_time;
  const mana = r.land_drops.mana;
  const turns = [2, 3, 4, 5].filter((t) => onTime[t - 1] && mana[t - 1]);
  const chart = el("div", { class: "chart" });
  const detail = el("div", { class: "chart-detail", "aria-live": "polite" },
    noneSelected("Tap or point at a turn for its numbers."));
  const groups = turns.map((t) => ({
    label: `Turn ${t}`,
    values: [onTime[t - 1].chance, mana[t - 1].chance],
    aria: `Turn ${t}: ${ordinal(t)} land from hand ${pct(onTime[t - 1].chance)}, ${t} or more mana ` +
      `${pct(mana[t - 1].chance)}`,
  }));
  let active = -1;
  const show = (i) => {
    active = i;
    const t = turns[i];
    const m = mana[t - 1];
    for (const g of chart.querySelectorAll(".col")) g.classList.toggle("active", Number(g.dataset.i) === i);
    add(clear(detail), [
      el("p", {}, el("b", { text: `Turn ${t}` })),
      el("p", { text: `${pct(onTime[t - 1].chance)} of games played their ${ordinal(t)} land from hand by turn ${t}.` }),
      el("p", { text: `${pct(m.chance)} had at least ${t} mana, counting ramp (${num(m.average)} mana on average).` })]);
  };
  chartJobs.push([chart, (width) => {
    drawChanceColumns(chart, groups, width, { classes: ["seg-1", "seg-2"], onPick: show,
      label: "Land drops on time, turns 2 to 5" });
    if (active >= 0) show(active);
  }]);
  return el("section", { class: "panel", "aria-labelledby": "h-drops" },
    el("h3", { id: "h-drops", text: "Land drops on time" }),
    el("ul", { class: "legend", "aria-label": "Legend" },
      el("li", {}, el("span", { class: "swatch", style: "background: var(--series-1)" }),
        "Nth land by turn N, from hand"),
      el("li", {}, el("span", { class: "swatch", style: "background: var(--series-2)" }),
        "At least N mana on turn N, with ramp")),
    chart,
    detail);
}

/** Columns of chances (0 to 1) in groups of one column per series, on a 0-100% scale. */
function drawChanceColumns(host, groups, width, { classes, onPick, label }) {
  const series = Math.max(...groups.map((g) => g.values.length));
  const height = 216;
  const m = { top: 22, right: 4, bottom: 28, left: 40 };
  const plotW = width - m.left - m.right;
  const plotH = height - m.top - m.bottom;
  const ticks = [0.25, 0.5, 0.75, 1];
  const y = (v) => m.top + plotH * (1 - Math.max(0, Math.min(1, v)));
  const base = y(0);
  const band = plotW / groups.length;
  const gap = 2;
  const barW = Math.max(6, Math.min(24, (band * 0.74 - gap * (series - 1)) / series));
  const svg = svgEl("svg", { width, height, viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": label });
  for (const v of ticks) {
    svg.append(svgEl("line", { class: "grid", x1: m.left, x2: width - m.right, y1: y(v), y2: y(v) }),
      svgEl("text", { class: "axis-text", x: m.left - 8, y: y(v) + 4, "text-anchor": "end", text: `${Math.round(v * 100)}%` }));
  }
  svg.append(svgEl("text", { class: "axis-text", x: m.left - 8, y: base + 4, "text-anchor": "end", text: "0%" }));
  groups.forEach((g, i) => {
    const cx = m.left + band * (i + 0.5);
    const total = g.values.length * barW + (g.values.length - 1) * gap;
    const col = svgEl("g", { class: "col", "data-i": i, tabindex: 0, role: "button", "aria-label": g.aria });
    col.append(svgEl("rect", { class: "hover-band", x: cx - band / 2 + 1, y: m.top - 18, width: band - 2,
      height: plotH + 18 + 24, rx: 6 }));
    g.values.forEach((v, k) => {
      if (v == null) return;
      const x = cx - total / 2 + k * (barW + gap);
      const top = y(v);
      if (v > 0) {
        col.append(svgEl("path", { d: columnPath(x, top, barW, Math.max(base - top, 1), 4),
          class: (g.classes && g.classes[k]) || classes[k] }));
      }
      col.append(svgEl("text", { class: "cap-text", x: x + barW / 2, y: top - 6, "text-anchor": "middle",
        text: pctShort(v).replace("%", "") }));
    });
    col.append(svgEl("text", { class: "axis-text", x: cx, y: base + 18, "text-anchor": "middle", text: g.label }));
    col.addEventListener("pointerenter", () => onPick(i));
    col.addEventListener("click", () => onPick(i));
    col.addEventListener("focus", () => onPick(i));
    col.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(i); } });
    svg.append(col);
  });
  svg.append(svgEl("line", { class: "base", x1: m.left, x2: width - m.right, y1: base, y2: base }));
  host.replaceChildren(svg);
}

// Commander timing --------------------------------------------------------------

function practiceCommanderPanel(result, r) {
  if (result.kind !== "commander") return null;
  const root = el("section", { class: "panel", "aria-labelledby": "h-practice-commanders" },
    el("h3", { id: "h-practice-commanders", text: "Commander timing" }),
    el("p", { class: "sub", text: "Simulation estimate: earliest affordable first cast under the model's fixed casting choices. No opponent, commander tax or recasts are modelled." }));
  if (!r.commanders?.length) {
    root.append(el("p", { text: "Commander timing couldn't be checked for this list." }));
    return root;
  }
  for (const row of r.commanders) {
    root.append(el("h4", {}, cardLink({ name: row.name })),
      el("div", { class: "tiles" },
        tile("Average first turn", num(row.average_turn, 2), "among games with a cast"),
        tile(`Not by turn ${result.turns}`, pct(row.never), "of all simulated games")));
  }
  return root;
}

// Model notes -------------------------------------------------------------------

function practiceIntro(result, ...more) {
  const games = thousands(result.games);
  const d = result.deck;
  const lands = `${d.cards} cards, ${plural(d.lands, "land")}` +
    (d.spell_lands ? ` and ${plural(d.spell_lands, "spell // land card")}` : "");
  const what = result.kind === "commander"
    ? `${games} practice games of each kind below (multiplayer, and 1v1 on the play and on the draw)`
    : `${games} practice games on the play and ${games} on the draw`;
  return explain("How the practice games work",
    `Deck Lab played ${what} with this deck (${lands}), each for its first ${result.turns} turns alone (no opponent).`,
    "The simulated player keeps 7-card hands with 2 to 5 lands (3 to 5 on a free multiplayer mulligan), plays a land each turn if able, and casts its most expensive affordable spells. " +
      (result.kind === "commander" ? "The commander is cast from the command zone as soon as it fits. " : "") +
      "Card draw, Treasure and cost reductions aren't counted.",
    ...more);
}

function practiceAbout(result) {
  const margin = 196 * Math.sqrt(0.25 / result.games);
  const took = `Worked out in ${num(result.seconds)} s` +
    (result.saved === false ? "; not saved on the PC." : " and saved on the PC.");
  return [el("p", { class: "sub" }, `${thousands(result.games)} games per setup, ${result.turns} turns each, seed ${result.seed}. ${took}`),
    el("p", { class: "sub" }, `For a per-game chance near 50%, the approximate 95% sampling margin is ±${num(margin, 1)} percentage points.`)];
}
