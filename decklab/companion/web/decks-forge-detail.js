/* Deck Lab Simulator: Forge run detail view (gauntlet, paired swap, 4-player pod). */
"use strict";

(() => {
  const { el, api, toast } = window.DeckLab;
  const panels = (window.DeckLabDecksPanels = window.DeckLabDecksPanels || {});

  function ensureDetailState(ui) {
    if (!ui.forgeRunDetails) ui.forgeRunDetails = {};
    if (ui.forgeDetailSeq == null) ui.forgeDetailSeq = 0;
    if (ui.expandedForgeRunId === undefined) ui.expandedForgeRunId = null;
  }

  function fmtPct(val, digits = 1) {
    if (val == null || Number.isNaN(Number(val))) return "—";
    return `${(Number(val) * 100).toFixed(digits)}%`;
  }

  function fmtPts(val, digits = 1) {
    if (val == null || Number.isNaN(Number(val))) return "—";
    const pts = Number(val) * 100;
    const abs = Math.abs(pts).toFixed(digits);
    if (abs === (0).toFixed(digits)) return `${abs} pts`;
    return `${pts > 0 ? "+" : "−"}${abs} pts`;
  }

  function ciBar(low, high, value, { min = 0, max = 1, ref = 0.5, color = "var(--accent)" } = {}) {
    if (low == null || high == null || Number.isNaN(Number(low)) || Number.isNaN(Number(high))) {
      return el("span", { class: "dl-muted" }, "—");
    }
    const span = max - min || 1;
    const pos = (v) => Math.max(0, Math.min(100, ((Number(v) - min) / span) * 100));
    const left = pos(low);
    const right = pos(high);
    const width = Math.max(2, right - left);
    const refLeft = pos(ref);
    const children = [
      el("span", {
        style: `position:absolute; left:${refLeft}%; top:-2px; bottom:-2px; width:1px; background:var(--border-strong);`,
      }),
      el("span", {
        style: `position:absolute; left:${left}%; width:${width}%; top:2px; bottom:2px; border-radius:999px; background:${color}; opacity:0.65;`,
      }),
    ];
    if (value != null && !Number.isNaN(Number(value))) {
      children.push(el("span", {
        style: `position:absolute; left:calc(${pos(value)}% - 3px); top:1px; width:6px; height:6px; border-radius:50%; background:${color};`,
      }));
    }
    return el("div", {
      style: "position:relative; height:8px; min-width:92px; max-width:160px; border-radius:999px; background:var(--track);",
      "aria-hidden": "true",
    }, children);
  }

  function closeButton(ctx) {
    return el("button", {
      type: "button",
      class: "btn btn-sm btn-quiet",
      onclick: () => {
        ctx.ui.expandedForgeRunId = null;
        const slot = document.getElementById("dl-forge-detail-slot");
        if (slot) slot.replaceChildren();
        if (typeof panels.updateForgeRunsTable === "function") panels.updateForgeRunsTable(ctx);
      },
    }, "Close");
  }

  function renderKpi(label, val, sub) {
    return el("div", { class: "dl-kpi" }, [
      el("div", { class: "dl-kpi-label" }, label),
      el("div", { class: "dl-kpi-val" }, String(val)),
      sub ? el("div", { class: "dl-kpi-sub" }, sub) : null,
    ]);
  }

  function renderCardstatsTable(cardstats) {
    const rows = Array.isArray(cardstats?.rows) ? cardstats.rows : [];
    const cmdRows = Array.isArray(cardstats?.commander) ? cardstats.commander : [];
    if (!rows.length && !cmdRows.length) return null;

    const all = [
      ...cmdRows.map((c) => ({ ...c, isCommander: true, qty: 1 })),
      ...rows,
    ];
    return el("div", { style: "margin-top:16px;" }, [
      el("h4", { style: "margin:0 0 8px;" }, "Per-Card Forge Impact"),
      el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", {}, "Card"),
          el("th", { class: "dl-num-col" }, "Qty"),
          el("th", { class: "dl-num-col" }, "Drawn / Cast"),
          el("th", { class: "dl-num-col" }, "Avg Turn"),
          el("th", { class: "dl-num-col" }, "WR Seen"),
          el("th", { class: "dl-num-col" }, "Impact"),
          el("th", {}, "Verdict"),
        ])),
        el("tbody", {}, all.map((r) => {
          const share = r.isCommander ? r.cast_share : r.drawn_share;
          const avgTurn = r.isCommander ? r.avg_first_turn : r.avg_turn;
          const wrSeen = r.isCommander ? r.wr_cast : (r.basis === "early" ? r.wr_early : r.wr_drawn);
          const diffVal = r.shrunk ?? r.diff?.value;
          const verdict = r.verdict || (r.land ? "land" : "—");
          const vCls = verdict === "more" ? "dl-pill-good" : verdict === "less" ? "dl-pill-crit" : "";
          return el("tr", {}, [
            el("td", {}, r.isCommander ? el("strong", {}, `${r.name} (Cmdr)`) : r.name),
            el("td", { class: "dl-num-col" }, String(r.qty ?? "—")),
            el("td", { class: "dl-num-col" }, fmtPct(share, 0)),
            el("td", { class: "dl-num-col" }, avgTurn != null ? Number(avgTurn).toFixed(1) : "—"),
            el("td", { class: "dl-num-col" }, fmtPct(wrSeen?.value)),
            el("td", { class: "dl-num-col" }, fmtPts(diffVal)),
            el("td", {}, el("span", { class: `dl-pill ${vCls}` }, verdict)),
          ]);
        })),
      ])),
    ]);
  }

  function renderGauntletDetail(run, detail) {
    const sum = run.summary || {};
    const overall = detail.overall || {};
    const tally = detail.tally || sum.tally || {};
    const rate = overall.rate ?? sum.win_rate;
    const low = overall.low ?? sum.ci_low;
    const high = overall.high ?? sum.ci_high;
    const games = detail.games ?? overall.games ?? sum.games ?? 0;
    const played = detail.played ?? sum.played_opponents ?? 0;
    const totalOpps = detail.of ?? sum.total_opponents ?? 0;
    const tallyText = `${tally.ahead || 0} ahead · ${tally.even || 0} even · ${tally.behind || 0} behind`;

    const children = [
      el("div", { class: "dl-kpis" }, [
        renderKpi("Win Rate", fmtPct(rate), `${games} games`),
        renderKpi("95% CI", low != null && high != null ? `${fmtPct(low)} – ${fmtPct(high)}` : "—", ciBar(low, high, rate)),
        renderKpi("Opponents", totalOpps ? `${played} / ${totalOpps}` : String(played), tallyText),
      ]),
    ];

    const opponents = Array.isArray(detail.opponents) ? detail.opponents : [];
    if (opponents.length) {
      children.push(el("h4", { style: "margin:4px 0 8px;" }, "Opponent Matchups"));
      children.push(el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", {}, "Opponent"),
          el("th", {}, "Tier"),
          el("th", { class: "dl-num-col" }, "Games"),
          el("th", {}, "W-L-D / Verdict"),
          el("th", { class: "dl-num-col" }, "Win Rate"),
          el("th", {}, "95% CI"),
        ])),
        el("tbody", {}, opponents.map((o) => {
          const rVal = o.rate?.value ?? null;
          const rLow = o.rate?.low ?? null;
          const rHigh = o.rate?.high ?? null;
          const wld = (o.wins != null && o.losses != null)
            ? `${o.wins}-${o.losses}-${o.draws || 0}`
            : (o.verdict || (o.not_meaningful ? "Not meaningful" : (o.problem || "—")));
          const barColor = rLow != null && rLow > 0.5 ? "var(--good)" : rHigh != null && rHigh < 0.5 ? "var(--crit)" : "var(--accent)";
          return el("tr", {}, [
            el("td", {}, el("strong", {}, o.title || o.id || "Unknown")),
            el("td", {}, o.tier ? el("span", { class: "dl-pill" }, o.tier) : "—"),
            el("td", { class: "dl-num-col" }, String(o.games ?? 0)),
            el("td", {}, wld),
            el("td", { class: "dl-num-col" }, fmtPct(rVal)),
            el("td", {}, el("div", { class: "dl-row", style: "flex-wrap:nowrap;" }, [
              ciBar(rLow, rHigh, rVal, { color: barColor }),
              el("span", { class: "dl-muted", style: "font-size:0.75rem; white-space:nowrap;" }, rLow != null && rHigh != null ? `${fmtPct(rLow, 0)}–${fmtPct(rHigh, 0)}` : ""),
            ])),
          ]);
        })),
      ])));
    } else {
      children.push(el("p", { class: "dl-muted" }, "No per-opponent matchup breakdown was recorded for this run."));
    }

    const cs = detail.cardstats || detail.card_stats || detail.cards || null;
    const csTable = cs ? renderCardstatsTable(cs) : null;
    if (csTable) children.push(csTable);

    const notes = [detail.note, ...(Array.isArray(detail.notes) ? detail.notes : [])].filter(Boolean);
    if (notes.length) {
      children.push(el("p", { class: "dl-muted", style: "margin:10px 0 0; font-size:0.8rem;" }, notes.join(" ")));
    }
    return el("div", {}, children);
  }

  function renderVariantDetail(ctx, run, detail) {
    const sum = run.summary || {};
    const changes = detail.variant?.changes || {};
    const remove = Array.isArray(sum.remove) && sum.remove.length ? sum.remove : (changes.remove || []);
    const add = Array.isArray(sum.add) && sum.add.length ? sum.add : (changes.add || []);
    const looks = Array.isArray(detail.looks) ? detail.looks : [];
    const lastLook = looks.length ? looks[looks.length - 1] : {};
    const delta = sum.delta ?? lastLook.delta;
    const ciLow = sum.ci_low ?? lastLook.low;
    const ciHigh = sum.ci_high ?? lastLook.high;
    const verdict = sum.verdict || detail.outcome || detail.decision || "—";
    const verdictText = sum.verdict_text || "";
    const maxAbs = Math.max(0.1, Math.abs(Number(ciLow) || 0), Math.abs(Number(ciHigh) || 0), Math.abs(Number(delta) || 0)) * 1.15;
    const barColor = ciLow != null && ciLow > 0 ? "var(--good)" : ciHigh != null && ciHigh < 0 ? "var(--crit)" : "var(--accent)";

    const swapBadges = el("div", { class: "dl-row", style: "margin-bottom:12px;" }, [
      ...remove.map(([qty, name]) => el("span", { class: "dl-pill dl-pill-crit" }, `−${qty} ${name}`)),
      ...add.map(([qty, name]) => el("span", { class: "dl-pill dl-pill-good" }, `+${qty} ${name}`)),
    ]);

    const children = [
      swapBadges,
      verdictText ? el("div", { class: "dl-notice", style: "margin-bottom:12px;" }, verdictText) : null,
      el("div", { class: "dl-kpis" }, [
        renderKpi("Verdict", String(verdict).replaceAll("_", " "), detail.games_per_opponent ? `${detail.games_per_opponent} games / opp` : ""),
        renderKpi("Delta", fmtPts(delta), "Variant minus base"),
        renderKpi("95% CI", ciLow != null && ciHigh != null ? `${fmtPts(ciLow)} to ${fmtPts(ciHigh)}` : "—", ciBar(ciLow, ciHigh, delta, { min: -maxAbs, max: maxAbs, ref: 0, color: barColor })),
      ]),
    ];

    if (run.status === "done" && remove.length && add.length) {
      if (!ctx.ui.appliedForgeRunIds) ctx.ui.appliedForgeRunIds = new Set();
      const alreadyApplied = ctx.ui.appliedForgeRunIds.has(run.id);
      const applyBtn = el("button", {
        type: "button",
        class: "btn btn-primary btn-sm",
        disabled: alreadyApplied,
        onclick: async () => {
          const outList = remove.map(([q, n]) => `−${q} ${n}`).join(", ");
          const inList = add.map(([q, n]) => `+${q} ${n}`).join(", ");
          if (!confirm(`Apply this swap to the deck?\n\nOut: ${outList}\nIn: ${inList}`)) return;
          applyBtn.disabled = true;
          try {
            await api(`/api/forge/runs/${encodeURIComponent(run.id)}/apply`, { method: "POST", json: {} });
            ctx.ui.appliedForgeRunIds.add(run.id);
            applyBtn.textContent = "Swap Applied";
            toast("Applied swap to deck.");
            await ctx.loadDecks();
          } catch (err) {
            toast(err.message, { error: true });
            applyBtn.disabled = false;
          }
        },
      }, alreadyApplied ? "Swap Applied" : "Apply Swap to Deck");
      children.push(el("div", { class: "dl-row", style: "margin-bottom:14px;" }, [applyBtn]));
    }

    if (looks.length) {
      children.push(el("h4", { style: "margin:4px 0 8px;" }, "Sequential Looks"));
      children.push(el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { class: "dl-num-col" }, "Games / Opp"),
          el("th", { class: "dl-num-col" }, "Delta"),
          el("th", {}, "95% CI"),
          el("th", { class: "dl-num-col" }, "z"),
          el("th", { class: "dl-num-col" }, "Bound"),
          el("th", {}, "Decision"),
          el("th", {}, "Type"),
        ])),
        el("tbody", {}, looks.map((lk) => el("tr", {}, [
          el("td", { class: "dl-num-col" }, String(lk.games_per_opponent ?? "—")),
          el("td", { class: "dl-num-col" }, fmtPts(lk.delta)),
          el("td", {}, lk.low != null && lk.high != null ? `${fmtPts(lk.low)} to ${fmtPts(lk.high)}` : "—"),
          el("td", { class: "dl-num-col" }, lk.z != null ? Number(lk.z).toFixed(2) : "—"),
          el("td", { class: "dl-num-col" }, lk.bound != null ? Number(lk.bound).toFixed(2) : "—"),
          el("td", {}, String(lk.decision || "—").replaceAll("_", " ")),
          el("td", {}, el("span", { class: "dl-pill" }, lk.stopped ? "Stopped" : lk.interim ? "Interim" : "Final")),
        ]))),
      ])));
    }
    return el("div", {}, children);
  }

  function renderPodDetail(run, detail) {
    const sum = run.summary || {};
    const podSummary = detail.summary || {};
    const byDeck = podSummary.by_deck || {};
    const rawSides = Array.isArray(detail.sides) && detail.sides.length ? detail.sides : (sum.sides || []);
    const sides = rawSides.map((s) => ({ ...s, ...(byDeck[s.id] || {}) }));

    const children = [
      el("div", { class: "dl-kpis" }, [
        renderKpi("Pod Games", String(detail.completed ?? sum.games ?? 0), `${podSummary.counted ?? 0} counted`),
        renderKpi("Draws", String(podSummary.draws ?? 0), `${podSummary.clock_stops ?? 0} clock stops`),
        renderKpi("AI Timeouts", String(podSummary.ai_timeouts ?? 0), `${podSummary.failed_batches ?? 0} failed batches`),
      ]),
    ];

    if (sides.length) {
      children.push(el("h4", { style: "margin:4px 0 8px;" }, "Seat Breakdown"));
      children.push(el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", {}, "Seat"),
          el("th", {}, "Deck"),
          el("th", { class: "dl-num-col" }, "Wins"),
          el("th", { class: "dl-num-col" }, "Pods"),
          el("th", { class: "dl-num-col" }, "Win Share"),
          el("th", {}, "95% Wilson CI"),
        ])),
        el("tbody", {}, sides.map((s, idx) => {
          const ci = Array.isArray(s.range) ? s.range : [null, null];
          const barColor = ci[0] != null && ci[0] > 0.25 ? "var(--good)" : ci[1] != null && ci[1] < 0.25 ? "var(--crit)" : "var(--accent)";
          return el("tr", {}, [
            el("td", {}, `Seat ${idx + 1}`),
            el("td", {}, el("strong", {}, s.title || s.id || "Unknown")),
            el("td", { class: "dl-num-col" }, String(s.wins ?? "—")),
            el("td", { class: "dl-num-col" }, String(s.pods ?? podSummary.counted ?? "—")),
            el("td", { class: "dl-num-col" }, fmtPct(s.rate)),
            el("td", {}, el("div", { class: "dl-row", style: "flex-wrap:nowrap;" }, [
              ciBar(ci[0], ci[1], s.rate, { min: 0, max: 1, ref: 0.25, color: barColor }),
              el("span", { class: "dl-muted", style: "font-size:0.75rem; white-space:nowrap;" }, ci[0] != null && ci[1] != null ? `${fmtPct(ci[0], 0)}–${fmtPct(ci[1], 0)}` : ""),
            ])),
          ]);
        })),
      ])));
    } else {
      children.push(el("p", { class: "dl-muted" }, "No seat breakdown was recorded for this pod run."));
    }

    if (detail.note) {
      children.push(el("p", { class: "dl-muted", style: "margin:10px 0 0; font-size:0.8rem;" }, detail.note));
    }
    return el("div", {}, children);
  }

  panels.renderForgeRunDetail = function (ctx, run) {
    ensureDetailState(ctx.ui);
    if (!run) return null;
    const detail = run.detail && typeof run.detail === "object" ? run.detail : null;
    const kindLabel = run.kind === "gauntlet"
      ? "Gauntlet Details"
      : run.kind === "variant"
        ? "Paired A/B Swap Details"
        : run.kind === "pod"
          ? "4-Player Pod Details"
          : "Run Details";
    const stamp = (run.started_at || "").replace("T", " ").slice(0, 16);

    let body;
    if (!detail) {
      body = el("p", { class: "dl-muted" }, "Detailed results file is not available for this run.");
    } else if (run.kind === "gauntlet") {
      body = renderGauntletDetail(run, detail);
    } else if (run.kind === "variant") {
      body = renderVariantDetail(ctx, run, detail);
    } else if (run.kind === "pod") {
      body = renderPodDetail(run, detail);
    } else {
      body = el("p", { class: "dl-muted" }, "Unsupported run kind.");
    }

    return el("div", { class: "dl-panel", style: "margin-top:14px;" }, [
      el("div", { class: "dl-panel-head" }, [
        el("div", {}, [
          el("h3", { style: "margin:0;" }, `${kindLabel}${run.preset ? ` (${run.preset})` : ""}`),
          stamp ? el("div", { class: "dl-muted", style: "font-size:0.8rem;" }, `Started ${stamp}`) : null,
        ]),
        closeButton(ctx),
      ]),
      body,
    ]);
  };

  panels.loadForgeRunDetail = async function (ctx, runId) {
    const { ui } = ctx;
    ensureDetailState(ui);
    const slot = () => document.getElementById("dl-forge-detail-slot");
    if (!runId) {
      ui.expandedForgeRunId = null;
      const target = slot();
      if (target) target.replaceChildren();
      return;
    }

    ui.expandedForgeRunId = runId;
    ui.forgeDetailSeq += 1;
    const seq = ui.forgeDetailSeq;
    const targetNow = slot();
    if (targetNow) {
      const cached = ui.forgeRunDetails[runId];
      if (cached) {
        targetNow.replaceChildren(panels.renderForgeRunDetail(ctx, cached));
      } else {
        targetNow.replaceChildren(el("div", { class: "dl-panel", style: "margin-top:14px;" }, [
          el("div", { class: "dl-panel-head" }, [
            el("h3", { style: "margin:0;" }, "Loading Run Details…"),
            closeButton(ctx),
          ]),
          el("p", { class: "dl-muted" }, "Fetching saved simulation results…"),
        ]));
      }
    }

    try {
      const res = await api(`/api/forge/runs/${encodeURIComponent(runId)}`);
      if (seq !== ui.forgeDetailSeq || ui.expandedForgeRunId !== runId) return;
      const run = res.run || res;
      ui.forgeRunDetails[runId] = run;
      const target = slot();
      if (target) target.replaceChildren(panels.renderForgeRunDetail(ctx, run));
    } catch (err) {
      if (seq !== ui.forgeDetailSeq || ui.expandedForgeRunId !== runId) return;
      toast(err.message, { error: true });
      const target = slot();
      if (target) {
        target.replaceChildren(el("div", { class: "dl-panel", style: "margin-top:14px;" }, [
          el("div", { class: "dl-panel-head" }, [
            el("h3", { style: "margin:0;" }, "Run Details Unavailable"),
            closeButton(ctx),
          ]),
          el("div", { class: "dl-notice dl-notice-crit" }, err.message || "Could not load run details."),
        ]));
      }
    }
  };
})();
