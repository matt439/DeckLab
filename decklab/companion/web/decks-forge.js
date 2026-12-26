/* Deck Lab Simulator: Forge Testing subtab panel. */
"use strict";

(() => {
  const { el, api, toast } = window.DeckLab;
  const panels = (window.DeckLabDecksPanels = window.DeckLabDecksPanels || {});

  function parseQty(val) {
    const n = Number.parseInt(val, 10);
    return Number.isFinite(n) && n >= 1 ? Math.min(99, n) : 1;
  }

  function renderRunsTable(ctx, deckId) {
    const { ui, loadForgeData } = ctx;
    const runs = (ui.forgeRuns || []).filter((r) => !deckId || r.deck_id === deckId);
    if (!runs.length) {
      return el("p", { class: "dl-muted" }, "No Forge runs recorded for this deck yet.");
    }
    return el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", {}, "Mode"),
        el("th", {}, "Status"),
        el("th", {}, "Headline Result"),
        el("th", {}, "Started"),
        el("th", {}, ""),
      ])),
      el("tbody", {}, runs.map((run) => {
        const sum = run.summary || {};
        let headline = sum.phase || "";
        if (run.status === "running" && run.progress) {
          headline = `${run.progress.phase} (${run.progress.done}/${run.progress.total})`;
        } else if (sum.win_rate != null) {
          headline = `${(sum.win_rate * 100).toFixed(1)}% win rate (${sum.games || 0} games)`;
        } else if (sum.verdict_text) {
          headline = sum.verdict_text;
        } else if (sum.win_share != null) {
          headline = `${(sum.win_share * 100).toFixed(1)}% 4P win share (${sum.games || 0} pods)`;
        } else if (sum.error) {
          headline = sum.error;
        }
        const pillCls = run.status === "done" ? "dl-pill-good" : run.status === "error" ? "dl-pill-crit" : "dl-pill-warn";
        const isExpanded = ui.expandedForgeRunId === run.id;
        let action = null;
        if (run.status === "running") {
          const isStopping = run.progress?.phase === "Stopping...";
          const stopBtn = el("button", {
            type: "button",
            class: "btn btn-sm btn-danger",
            disabled: isStopping,
            onclick: async () => {
              stopBtn.disabled = true;
              stopBtn.textContent = "Stopping…";
              try {
                await api(`/api/forge/runs/${encodeURIComponent(run.id)}/stop`, { method: "POST", json: {} });
                toast("Stopping Forge run…");
                loadForgeData(deckId, { fromPoll: true });
              } catch (err) {
                toast(err.message, { error: true });
                stopBtn.disabled = false;
                stopBtn.textContent = "Stop";
              }
            },
          }, isStopping ? "Stopping…" : "Stop");
          action = stopBtn;
        } else if (run.status === "done") {
          action = el("button", {
            type: "button",
            class: `btn btn-sm${isExpanded ? " btn-primary" : ""}`,
            "aria-expanded": isExpanded ? "true" : "false",
            onclick: () => {
              if (ui.expandedForgeRunId === run.id) {
                ui.expandedForgeRunId = null;
                const detailSlot = document.getElementById("dl-forge-detail-slot");
                if (detailSlot) detailSlot.replaceChildren();
                panels.updateForgeRunsTable(ctx);
              } else if (typeof panels.loadForgeRunDetail === "function") {
                ui.expandedForgeRunId = run.id;
                panels.updateForgeRunsTable(ctx);
                panels.loadForgeRunDetail(ctx, run.id);
              }
            },
          }, isExpanded ? "Hide" : "Details");
        }
        return el("tr", {}, [
          el("td", {}, el("strong", {}, `${run.kind}${run.preset ? ` (${run.preset})` : ""}`)),
          el("td", {}, el("span", { class: `dl-pill ${pillCls}` }, run.status)),
          el("td", {}, headline),
          el("td", { class: "num dl-muted" }, (run.started_at || "").replace("T", " ").slice(0, 16)),
          el("td", {}, action),
        ]);
      })),
    ]));
  }

  panels.updateForgeRunsTable = function (ctx) {
    const slot = document.getElementById("dl-forge-runs-slot");
    if (!slot) return false;
    slot.replaceChildren(renderRunsTable(ctx, ctx.ui.selectedId));
    return true;
  };

  panels.renderForgeSubtab = function (ctx, deck) {
    const { ui, loadForgeData, renderWorkspace } = ctx;
    const wrap = el("div");
    const info = ui.forgeInfo || {};
    if (!info.ready) {
      wrap.appendChild(el("div", { class: "dl-notice" }, [
        el("strong", {}, "Forge Simulation Pack not ready. "),
        info.problem || "Install Forge + Java 21 JRE in 1 click from Setup & Add-ons.",
        " ",
        el("button", {
          type: "button",
          class: "btn btn-sm btn-primary",
          style: "margin-left:8px;",
          onclick: () => window.dispatchEvent(new CustomEvent("decklab:open-addons")),
        }, "Open Setup & Add-ons"),
      ]));
    }

    const modeTabs = el("div", { class: "dl-row", style: "margin-bottom:14px;" }, [
      ["gauntlet", "Gauntlet Benchmark"],
      ["variant", "Paired A/B Swap Test"],
      ["pod", "4-Player Commander Pod"],
    ].map(([id, label]) => el("button", {
      type: "button",
      class: `btn btn-sm${ui.forgeMode === id ? " btn-primary" : ""}`,
      onclick: () => { ui.forgeMode = id; renderWorkspace(); },
    }, label)));
    wrap.appendChild(modeTabs);

    if (ui.forgeMode === "gauntlet") {
      const presets = Object.values(info.presets || {
        quick: { id: "quick", label: "Quick check", opponents: 6, games_per_opponent: 30, description: "6 opponents × 30 games" },
        standard: { id: "standard", label: "Standard gauntlet", opponents: 20, games_per_opponent: 100, description: "20 opponents × 100 games" },
      });
      wrap.appendChild(el("div", { class: "dl-preset-grid" }, presets.map((p) => el("button", {
        type: "button",
        class: `dl-preset-card${ui.forgePreset === p.id ? " is-selected" : ""}`,
        onclick: () => { ui.forgePreset = p.id; renderWorkspace(); },
      }, [
        el("div", { class: "dl-row", style: "justify-content:space-between;" }, [
          el("strong", {}, p.label),
          p.id === info.recommended_preset ? el("span", { class: "dl-pill dl-pill-accent" }, "Recommended") : null,
        ]),
        el("div", { class: "dl-muted", style: "margin-top:4px;" }, `${p.opponents} opponents × ${p.games_per_opponent} games — ${p.description}`),
      ]))));
      const runGauntletBtn = el("button", {
        type: "button",
        class: "btn btn-primary",
        disabled: !info.ready,
        onclick: async () => {
          runGauntletBtn.disabled = true;
          try {
            await api("/api/forge/runs", { method: "POST", json: { deck_id: deck.id, kind: "gauntlet", preset: ui.forgePreset } });
            toast("Started Forge Gauntlet run.");
            await loadForgeData(deck.id);
          } catch (err) {
            toast(err.message, { error: true });
            runGauntletBtn.disabled = !info.ready;
          }
        },
      }, "Run Gauntlet");
      wrap.appendChild(runGauntletBtn);
    } else if (ui.forgeMode === "variant") {
      const rows = el("div", { style: "display:flex; flex-direction:column; gap:8px; margin-bottom:12px;" },
        ui.swaps.map((sw, idx) => el("div", { class: "dl-row" }, [
          el("span", { class: "dl-pill dl-pill-crit" }, "Out"),
          el("input", {
            type: "number",
            min: "1",
            max: "99",
            class: "dl-qty-input",
            value: String(parseQty(sw.outQty)),
            "aria-label": "Quantity to cut",
            style: "width:60px;",
            oninput: (e) => { sw.outQty = parseQty(e.target.value); },
            onchange: (e) => { sw.outQty = parseQty(e.target.value); e.target.value = String(sw.outQty); },
          }),
          el("input", {
            type: "text",
            value: sw.outName,
            placeholder: "Card to cut (exact name)",
            style: "flex:1;",
            oninput: (e) => { sw.outName = e.target.value; },
          }),
          el("span", { class: "dl-pill dl-pill-good" }, "In"),
          el("input", {
            type: "number",
            min: "1",
            max: "99",
            class: "dl-qty-input",
            value: String(parseQty(sw.inQty)),
            "aria-label": "Quantity to add",
            style: "width:60px;",
            oninput: (e) => { sw.inQty = parseQty(e.target.value); },
            onchange: (e) => { sw.inQty = parseQty(e.target.value); e.target.value = String(sw.inQty); },
          }),
          el("input", {
            type: "text",
            value: sw.inName,
            placeholder: "Card to add (exact name)",
            style: "flex:1;",
            oninput: (e) => { sw.inName = e.target.value; },
          }),
          ui.swaps.length > 1 ? el("button", {
            type: "button",
            class: "btn btn-quiet btn-sm",
            onclick: () => { ui.swaps.splice(idx, 1); renderWorkspace(); },
          }, "✕") : null,
        ])));
      wrap.appendChild(rows);
      const runVariantBtn = el("button", {
        type: "button",
        class: "btn btn-primary",
        disabled: !info.ready,
        onclick: async () => {
          const remove = ui.swaps.filter((s) => s.outName.trim()).map((s) => [parseQty(s.outQty), s.outName.trim()]);
          const add = ui.swaps.filter((s) => s.inName.trim()).map((s) => [parseQty(s.inQty), s.inName.trim()]);
          runVariantBtn.disabled = true;
          try {
            await api("/api/forge/runs", {
              method: "POST",
              json: { deck_id: deck.id, kind: "variant", preset: ui.forgePreset, remove, add },
            });
            toast("Started paired A/B swap test.");
            await loadForgeData(deck.id);
          } catch (err) {
            toast(err.message, { error: true });
            runVariantBtn.disabled = !info.ready;
          }
        },
      }, "Run Paired A/B Test");
      wrap.appendChild(el("div", { class: "dl-row" }, [
        el("button", {
          type: "button",
          class: "btn btn-sm",
          onclick: () => { ui.swaps.push({ outQty: 1, outName: "", inQty: 1, inName: "" }); renderWorkspace(); },
        }, "+ Add Swap Row"),
        runVariantBtn,
      ]));
    } else {
      const opps = (info.pod_opponents || []).filter((o) => o.id !== deck.id);
      const picks = [0, 1, 2].map((seat) => {
        const sel = el("select", {
          style: "flex:1;",
          onchange: (e) => { ui.podOpponents[seat] = e.target.value; },
        }, [
          el("option", { value: "" }, `Auto-fill Seat ${seat + 2} from starter gauntlet`),
          ...opps.map((o) => el("option", { value: o.id, selected: ui.podOpponents[seat] === o.id }, `${o.title} (${o.source})`)),
        ]);
        return sel;
      });
      const gamesSel = el("select", {
        onchange: (e) => { ui.podGames = Number(e.target.value); },
      }, [16, 32, 64, 128].map((g) => el("option", { value: g, selected: ui.podGames === g }, `${g} pod games`)));
      const podAllowed = deck.format === "commander" || deck.format === "brawl";
      wrap.appendChild(el("div", { class: "dl-row", style: "margin-bottom:12px;" }, picks));
      const runPodBtn = el("button", {
        type: "button",
        class: "btn btn-primary",
        disabled: !info.ready || !podAllowed,
        onclick: async () => {
          runPodBtn.disabled = true;
          try {
            await api("/api/forge/runs", {
              method: "POST",
              json: {
                deck_id: deck.id,
                kind: "pod",
                games: Number(gamesSel.value),
                pod_opponents: picks.map((s) => s.value).filter(Boolean),
              },
            });
            toast("Started 4-player Commander pod.");
            await loadForgeData(deck.id);
          } catch (err) {
            toast(err.message, { error: true });
            runPodBtn.disabled = !info.ready || !podAllowed;
          }
        },
      }, "Launch 4-Player Pod");
      wrap.appendChild(el("div", { class: "dl-row" }, [
        gamesSel,
        runPodBtn,
      ]));
    }

    // Runs history & results table (targeted update slot so 2s polling preserves inputs above).
    wrap.appendChild(el("h3", { style: "margin:20px 0 8px;" }, "Simulation Runs"));
    wrap.appendChild(el("div", { id: "dl-forge-runs-slot" }, renderRunsTable(ctx, deck.id)));
    const detailSlot = el("div", { id: "dl-forge-detail-slot" });
    if (ui.expandedForgeRunId && ui.forgeRuns.some((r) => r.id === ui.expandedForgeRunId)) {
      const cached = ui.forgeRunDetails && ui.forgeRunDetails[ui.expandedForgeRunId];
      if (cached && typeof panels.renderForgeRunDetail === "function") {
        detailSlot.appendChild(panels.renderForgeRunDetail(ctx, cached));
      }
    }
    wrap.appendChild(detailSlot);
    return wrap;
  };
})();
