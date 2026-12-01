/* Commander timing and spells that wait for coloured mana in the draw and mana model. */
"use strict";

function practiceCommanderPanel(result, r) {
  if (result.kind !== "commander") return null;
  const root = el("section", { class: "panel", "aria-labelledby": "h-practice-commanders" },
    el("h3", { id: "h-practice-commanders", text: "Commander timing" }),
    el("p", { class: "sub", text: "Simulation estimate: the earliest affordable first cast under the model's fixed casting choices. This isn't advice about when to play a commander; no opponent, commander tax or recasts are modelled." }));
  if (!r.commanders?.length) {
    root.append(el("p", { text: "Commander timing couldn't be checked for this list." }));
    return root;
  }
  for (const row of r.commanders) root.append(el("h4", {}, cardLink({ name: row.name })),
    el("div", { class: "tiles" }, tile("Average first turn", num(row.average_turn, 2), "among games with a cast"),
      tile(`Not by turn ${result.turns}`, pct(row.never), "of all simulated games")),
    numbersTable("First cast by turn", ["Turn", "Cast by then"], (row.by_turn || []).map(turn => [String(turn.turn), pct(turn.chance)])));
  return root;
}

function practiceCastability(r) {
  const rows = (r.castability || []).filter(row => row.blocked_turns > 0).slice(0, 5);
  return el("details", { class: "more practice-castability" }, el("summary", { text: "Spells the mana fails most" }),
    el("p", { class: "sub", text: "Simulation estimate, highest colour-wait share first. Each spell name counts once per turn held with enough total mana; only unpayable colours count as a wait. Average wait counts blocked turns in games with a wait. Commanders waiting in the command zone are separate." }),
    rows.length ? el("ul", { class: "sources-list" }, rows.map(row => el("li", {}, cardLink({ name: row.name }),
      `: ${pct(row.blocked_share)} — ${thousands(row.blocked_turns)} of ${thousands(row.enough_mana_turns)} turns held with enough mana; ` +
      `${num(row.average_wait, 2)} blocked turns on average in ${plural(row.games_waited, "game")} with a wait.`)))
      : el("p", { text: r.castability ? "No held spell had a measured colour wait in these games." : "Per-spell colour waits weren't measured in this result." }));
}
