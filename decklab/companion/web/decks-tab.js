/* Deck Lab Simulator workspace: library sidebar, import modal, List & Analysis, Forge Testing, Buy & Export. */
"use strict";

(() => {
  const { el, api, toast, state, formatMoney, manaCostNode } = window.DeckLab;
  const FORMATS = [
    ["commander", "Commander"], ["standard", "Standard"], ["pioneer", "Pioneer"],
    ["modern", "Modern"], ["pauper", "Pauper"], ["legacy", "Legacy"],
    ["vintage", "Vintage"], ["brawl", "Brawl"], ["limited", "Limited"],
    ["cube", "Cube"], ["casual", "Casual"],
  ];

  const ui = {
    decks: [],
    selectedId: null,
    subtab: "analysis",
    analysis: null,
    checkLegality: true,
    editingList: false,
    search: "",
    forgeInfo: null,
    forgeMode: "gauntlet",
    forgePreset: "quick",
    forgeRuns: [],
    forgePoll: null,
    swaps: [{ outQty: 1, outName: "", inQty: 1, inName: "" }],
    overlay: null,
    buyDeckIds: new Set(),
    ignoreBasics: false,
    buylist: null,
  };

  function root() { return document.getElementById("view-decks"); }

  async function loadDecks({ selectFirst = false } = {}) {
    try {
      const [deckRes, ovRes] = await Promise.all([api("/api/decks"), api("/api/overlay")]);
      ui.decks = deckRes.decks || [];
      ui.overlay = ovRes.overlay || null;
      if (selectFirst || (ui.selectedId && !ui.decks.some((d) => d.id === ui.selectedId))) {
        ui.selectedId = ui.decks[0]?.id || null;
      }
      if (!ui.selectedId && ui.decks.length) ui.selectedId = ui.decks[0].id;
      if (ui.selectedId && ui.buyDeckIds.size === 0) ui.buyDeckIds.add(ui.selectedId);
      render();
      if (ui.selectedId) {
        await Promise.all([loadAnalysis(ui.selectedId), loadForgeData(ui.selectedId)]);
      }
    } catch (err) {
      toast(err.message, { error: true });
    }
  }

  async function loadAnalysis(deckId) {
    if (!deckId) return;
    try {
      const url = `/api/decks/${encodeURIComponent(deckId)}/analysis?currency=${encodeURIComponent(state.currency)}&check_legality=${ui.checkLegality ? 1 : 0}`;
      ui.analysis = await api(url);
      renderWorkspace();
    } catch (err) {
      toast(err.message, { error: true });
    }
  }

  async function loadForgeData(deckId) {
    try {
      const [info, runs] = await Promise.all([
        api("/api/forge/info"),
        api(deckId ? `/api/forge/runs?deck_id=${encodeURIComponent(deckId)}` : "/api/forge/runs"),
      ]);
      ui.forgeInfo = info;
      if (!ui.forgePreset && info.recommended_preset) ui.forgePreset = info.recommended_preset;
      ui.forgeRuns = runs.runs || [];
      const running = ui.forgeRuns.some((r) => r.status === "running");
      if (running && !ui.forgePoll) {
        ui.forgePoll = setInterval(() => loadForgeData(ui.selectedId), 2000);
      } else if (!running && ui.forgePoll) {
        clearInterval(ui.forgePoll);
        ui.forgePoll = null;
      }
      if (ui.subtab === "forge") renderWorkspace();
    } catch {
      // ignore background poll hiccups
    }
  }

  async function refreshBuylist() {
    const ids = [...ui.buyDeckIds].filter((id) => ui.decks.some((d) => d.id === id));
    if (!ids.length) {
      ui.buylist = null;
      if (ui.subtab === "export") renderWorkspace();
      return;
    }
    try {
      ui.buylist = await api("/api/buylist", {
        method: "POST",
        json: { deck_ids: ids, ignore_basics: ui.ignoreBasics, currency: state.currency },
      });
      if (ui.subtab === "export") renderWorkspace();
    } catch (err) {
      toast(err.message, { error: true });
    }
  }

  function openImportModal() {
    const dialog = document.getElementById("import-modal");
    const body = document.getElementById("import-modal-body");
    let mode = "paste";

    const titleIn = el("input", { type: "text", placeholder: "Optional deck title (auto-detected if blank)" });
    const fmtSel = el("select", {}, FORMATS.map(([val, label]) => el("option", { value: val }, label)));
    const pasteArea = el("textarea", {
      rows: 10,
      placeholder: "Commander\n1 Ghalta, Primal Hunger\n\nDeck\n1 Sol Ring\n1 Llanowar Elves\n…",
    });
    const urlIn = el("input", { type: "url", placeholder: "https://moxfield.com/decks/... or https://archidekt.com/decks/..." });
    const csvArea = el("textarea", { rows: 8, placeholder: "Paste ManaBox CSV export or choose a .csv file below…" });
    const csvFile = el("input", {
      type: "file",
      accept: ".csv,text/csv",
      onchange: async (e) => {
        const f = e.target.files?.[0];
        if (!f) return;
        csvArea.value = await f.text();
        if (!titleIn.value) titleIn.value = f.name.replace(/\.csv$/i, "");
      },
    });

    const modeContent = el("div");
    const tabs = el("div", { class: "dl-subtabs" });

    function drawMode() {
      tabs.replaceChildren(
        ...[
          ["paste", "Paste Decklist"],
          ["url", "Moxfield / Archidekt URL"],
          ["csv", "ManaBox CSV"],
        ].map(([id, label]) => el("button", {
          type: "button",
          class: `dl-subtab${mode === id ? " is-active" : ""}`,
          onclick: () => { mode = id; drawMode(); },
        }, label)),
      );
      if (mode === "paste") {
        modeContent.replaceChildren(el("div", { class: "dl-field" }, [
          el("label", {}, "Decklist text (Moxfield, Archidekt, Arena, MTGO, ManaBox)"),
          pasteArea,
        ]));
      } else if (mode === "url") {
        modeContent.replaceChildren(el("div", { class: "dl-field" }, [
          el("label", {}, "Public or unlisted deck URL"),
          urlIn,
          el("span", { class: "dl-muted" }, "If a site blocks automated requests, export as text and use Paste Decklist."),
        ]));
      } else {
        modeContent.replaceChildren(
          el("div", { class: "dl-field" }, [el("label", {}, "Choose ManaBox CSV file"), csvFile]),
          el("div", { class: "dl-field" }, [el("label", {}, "Or paste CSV content"), csvArea]),
        );
      }
    }
    drawMode();

    const submitBtn = el("button", {
      type: "button",
      class: "btn btn-primary",
      onclick: async () => {
        submitBtn.disabled = true;
        try {
          const payload = { title: titleIn.value.trim(), format: fmtSel.value };
          if (mode === "paste") payload.deck_text = pasteArea.value;
          else if (mode === "url") payload.source_url = urlIn.value.trim();
          else payload.manabox_csv = csvArea.value;
          const res = await api("/api/decks", { method: "POST", json: payload });
          dialog.close();
          ui.selectedId = res.deck.id;
          ui.buyDeckIds = new Set([res.deck.id]);
          ui.subtab = "analysis";
          toast(`Imported "${res.deck.title}"`);
          await loadDecks();
        } catch (err) {
          toast(err.message, { error: true });
        } finally {
          submitBtn.disabled = false;
        }
      },
    }, "Import Deck");

    const sampleBtn = el("button", {
      type: "button",
      class: "btn",
      onclick: async () => {
        try {
          const res = await api("/api/decks", { method: "POST", json: { sample: true } });
          dialog.close();
          ui.selectedId = res.deck.id;
          ui.buyDeckIds = new Set([res.deck.id]);
          toast(`Loaded sample deck "${res.deck.title}"`);
          await loadDecks();
        } catch (err) {
          toast(err.message, { error: true });
        }
      },
    }, "Load Sample Commander Deck");

    body.replaceChildren(
      tabs,
      el("div", { class: "dl-row", style: "margin-bottom:12px;" }, [
        el("div", { class: "dl-field", style: "flex:2; margin:0;" }, [el("label", {}, "Deck Title"), titleIn]),
        el("div", { class: "dl-field", style: "flex:1; margin:0;" }, [el("label", {}, "Format"), fmtSel]),
      ]),
      modeContent,
      el("div", { class: "dl-row", style: "justify-content:space-between; margin-top:16px;" }, [
        sampleBtn,
        submitBtn,
      ]),
    );
    dialog.showModal();
  }

  function renderSidebar() {
    const searchIn = el("input", {
      type: "search",
      value: ui.search,
      placeholder: "Filter decks…",
      style: "width:100%;",
      oninput: (e) => { ui.search = e.target.value; renderSidebarList(); },
    });
    const listBox = el("div", { id: "dl-deck-list", class: "dl-deck-list" });
    const panel = el("aside", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h2", {}, "Decks"),
        el("button", { type: "button", class: "btn btn-primary btn-sm", onclick: openImportModal }, "+ Import"),
      ]),
      searchIn,
      listBox,
    ]);
    setTimeout(renderSidebarList, 0);
    return panel;
  }

  function renderSidebarList() {
    const box = document.getElementById("dl-deck-list");
    if (!box) return;
    const q = ui.search.trim().toLowerCase();
    const visible = ui.decks.filter((d) => !q || d.title.toLowerCase().includes(q) || d.format.includes(q));
    if (!visible.length) {
      box.replaceChildren(
        el("p", { class: "dl-muted", style: "margin:12px 0;" },
          ui.decks.length ? "No decks match that filter." : "No decks yet. Import a list or load the sample deck."),
        !ui.decks.length ? el("button", {
          type: "button",
          class: "btn btn-accent",
          style: "width:100%;",
          onclick: async () => {
            const res = await api("/api/decks", { method: "POST", json: { sample: true } });
            ui.selectedId = res.deck.id;
            ui.buyDeckIds = new Set([res.deck.id]);
            toast("Loaded sample Commander deck.");
            await loadDecks();
          },
        }, "Try Sample Commander Deck") : null,
      );
      return;
    }
    box.replaceChildren(...visible.map((d) => el("button", {
      type: "button",
      class: `dl-deck-item${d.id === ui.selectedId ? " is-selected" : ""}`,
      onclick: async () => {
        ui.selectedId = d.id;
        ui.editingList = false;
        renderSidebarList();
        await Promise.all([loadAnalysis(d.id), loadForgeData(d.id)]);
      },
    }, [
      el("span", { class: "dl-deck-item-title" }, d.title),
      el("span", { class: "dl-deck-item-meta" }, [
        el("span", { class: "dl-pill" }, d.format),
        el("span", { class: "num" }, `${d.card_count} cards`),
      ]),
    ])));
  }

  function renderAnalysisSubtab(deck, data) {
    const wrap = el("div");
    if (ui.editingList) {
      const area = el("textarea", { rows: 16, style: "font-family:var(--font-mono); font-size:0.85rem;" });
      area.value = deck.deck_text || "";
      wrap.appendChild(el("div", { class: "dl-field" }, [
        el("label", {}, "Edit decklist text"),
        area,
      ]));
      wrap.appendChild(el("div", { class: "dl-row" }, [
        el("button", {
          type: "button",
          class: "btn btn-primary",
          onclick: async () => {
            try {
              await api(`/api/decks/${encodeURIComponent(deck.id)}`, {
                method: "PATCH",
                json: { deck_text: area.value },
              });
              ui.editingList = false;
              toast("Deck list saved.");
              await loadDecks();
            } catch (err) {
              toast(err.message, { error: true });
            }
          },
        }, "Save Changes"),
        el("button", { type: "button", class: "btn btn-quiet", onclick: () => { ui.editingList = false; renderWorkspace(); } }, "Cancel"),
      ]));
      return wrap;
    }

    if (!data) {
      wrap.appendChild(el("p", { class: "dl-muted" }, "Analyzing deck…"));
      return wrap;
    }

    const fmtSel = el("select", {
      onchange: async (e) => {
        try {
          await api(`/api/decks/${encodeURIComponent(deck.id)}`, { method: "PATCH", json: { format: e.target.value } });
          await loadDecks();
        } catch (err) {
          toast(err.message, { error: true });
        }
      },
    }, FORMATS.map(([val, label]) => el("option", { value: val, selected: deck.format === val }, label)));

    const legChk = el("input", {
      type: "checkbox",
      checked: ui.checkLegality,
      onchange: () => { ui.checkLegality = legChk.checked; loadAnalysis(deck.id); },
    });

    wrap.appendChild(el("div", { class: "dl-row", style: "margin-bottom:14px; justify-content:space-between;" }, [
      el("div", { class: "dl-row" }, [
        el("label", { class: "dl-muted" }, "Format:"),
        fmtSel,
        el("label", { class: "dl-row", style: "cursor:pointer; font-size:0.875rem;" }, [legChk, "Check format legality"]),
      ]),
      el("button", { type: "button", class: "btn btn-sm", onclick: () => { ui.editingList = true; renderWorkspace(); } }, "Edit List"),
    ]));

    if (!data.cards_ready) {
      wrap.appendChild(el("div", { class: "dl-notice" }, data.message || "Download Scryfall card data to unlock full analysis."));
    } else {
      const rules = data.rules || {};
      const st = data.stats || {};
      const mv = data.market_value || {};
      const lands = st.lands || {};
      const bracket = st.commander?.bracket;

      if (rules.legal) {
        wrap.appendChild(el("div", { class: "dl-notice dl-notice-good" }, `Legal in ${deck.format}.`));
      } else if (rules.problems?.length) {
        wrap.appendChild(el("div", { class: "dl-notice dl-notice-crit" }, [
          el("strong", {}, `${deck.format} legality issues (${rules.problems.length}): `),
          rules.problems.slice(0, 5).join(" • "),
        ]));
      }

      const landVerdict = lands.verdict ? `${lands.effective} / rec ${lands.recommended} (${lands.verdict})` : `${lands.effective || 0}`;
      wrap.appendChild(el("div", { class: "dl-kpis" }, [
        el("div", { class: "dl-kpi" }, [
          el("div", { class: "dl-kpi-label" }, "Cards"),
          el("div", { class: "dl-kpi-val" }, String(st.counts?.main ?? deck.card_count)),
          el("div", { class: "dl-kpi-sub" }, st.counts?.sideboard ? `+ ${st.counts.sideboard} sideboard` : "Main deck"),
        ]),
        el("div", { class: "dl-kpi" }, [
          el("div", { class: "dl-kpi-label" }, "Avg Mana Value"),
          el("div", { class: "dl-kpi-val" }, st.curve?.average_mv != null ? Number(st.curve.average_mv).toFixed(2) : "—"),
          el("div", { class: "dl-kpi-sub" }, `${st.curve?.creatures || 0} creatures / ${st.curve?.noncreatures || 0} spells`),
        ]),
        el("div", { class: "dl-kpi" }, [
          el("div", { class: "dl-kpi-label" }, "Karsten Lands"),
          el("div", { class: "dl-kpi-val" }, String(lands.effective ?? "—")),
          el("div", { class: "dl-kpi-sub" }, landVerdict),
        ]),
        el("div", { class: "dl-kpi" }, [
          el("div", { class: "dl-kpi-label" }, `Est. Value (${mv.currency || state.currency})`),
          el("div", { class: "dl-kpi-val" }, formatMoney(mv.total, mv.currency || state.currency)),
          el("div", { class: "dl-kpi-sub" }, mv.price_date ? `Scryfall ${mv.price_date}` : "Cheapest printing"),
        ]),
        bracket ? el("div", { class: "dl-kpi" }, [
          el("div", { class: "dl-kpi-label" }, "Commander Bracket"),
          el("div", { class: "dl-kpi-val" }, `B${bracket.minimum}`),
          el("div", { class: "dl-kpi-sub" }, bracket.label || ""),
        ]) : null,
      ]));

      // Mana curve chart
      const buckets = st.curve?.buckets || [];
      const maxBucket = Math.max(1, ...buckets.map((b) => b.total || 0));
      wrap.appendChild(el("div", { class: "dl-panel", style: "margin-bottom:16px;" }, [
        el("div", { class: "dl-panel-head" }, [
          el("h3", {}, "Mana Curve"),
          el("span", { class: "dl-muted" }, "Blue = creatures • Orange = noncreatures"),
        ]),
        el("div", { class: "dl-curve" }, buckets.map((b) => {
          const totalH = Math.round(((b.total || 0) / maxBucket) * 86);
          const crH = b.total ? Math.round(((b.creatures || 0) / b.total) * totalH) : 0;
          const otH = Math.max(0, totalH - crH);
          return el("div", { class: "dl-curve-col" }, [
            el("span", { class: "dl-curve-num" }, String(b.total || 0)),
            el("div", { class: "dl-curve-bars", style: `height:${Math.max(2, totalH)}px` }, [
              otH ? el("div", { class: "dl-curve-other", style: `height:${otH}px` }) : null,
              crH ? el("div", { class: "dl-curve-creatures", style: `height:${crH}px` }) : null,
            ]),
            el("span", { class: "dl-curve-mv" }, b.mv),
          ]);
        })),
      ]));

      // Commander combos & game changers
      const combos = bracket?.combos?.matches || [];
      if (combos.length || (bracket?.game_changers?.length)) {
        wrap.appendChild(el("div", { class: "dl-panel", style: "margin-bottom:16px;" }, [
          el("h3", {}, "Commander Signals"),
          bracket.game_changers?.length ? el("p", { class: "dl-muted" },
            `Game Changers (${bracket.game_changers.length}): ${bracket.game_changers.map((c) => c.name).join(", ")}`) : null,
          combos.length ? el("ul", { style: "padding-left:18px; margin-top:6px;" },
            combos.slice(0, 8).map((c) => el("li", { style: "margin-bottom:4px; font-size:0.875rem;" }, [
              el("strong", {}, (c.names || []).join(" + ")),
              ` — ${(c.results || []).slice(0, 2).join(", ")}`,
            ]))) : null,
        ]));
      }
    }

    // Card table
    const meta = data.card_meta || {};
    const ownership = data.ownership || {};
    const sections = deck.sections || {};
    const rows = [];
    for (const sec of ["Commander", "Companion", "Deck", "Sideboard"]) {
      const list = sections[sec] || [];
      if (!list.length) continue;
      rows.push(el("tr", {}, el("td", { colspan: data.has_overlay ? 5 : 4, style: "background:var(--surface-2); font-weight:700;" }, `${sec} (${list.reduce((a, b) => a + b.quantity, 0)})`)));
      for (const item of list) {
        const cm = meta[item.name] || {};
        const own = ownership[item.name];
        const ownBadge = !data.has_overlay ? null : (own && own.owned >= own.needed
          ? el("span", { class: "dl-pill dl-pill-good" }, `Owned (${own.owned})`)
          : own && own.owned > 0
            ? el("span", { class: "dl-pill dl-pill-warn" }, `${own.owned}/${own.needed}`)
            : el("span", { class: "dl-pill" }, "Missing"));
        rows.push(el("tr", {}, [
          el("td", { class: "dl-num-col" }, String(item.quantity)),
          el("td", {}, [
            el("strong", {}, item.name),
            item.set ? el("span", { class: "dl-muted", style: "margin-left:6px;" }, `${item.set.toUpperCase()} ${item.number || ""}`) : null,
          ]),
          el("td", {}, manaCostNode(cm.mana_cost)),
          el("td", { class: "dl-num-col" }, cm.unit_price != null ? formatMoney(cm.unit_price, data.market_value?.currency || state.currency) : "—"),
          data.has_overlay ? el("td", {}, ownBadge) : null,
        ]));
      }
    }

    wrap.appendChild(el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { class: "dl-num-col" }, "Qty"),
        el("th", {}, "Card"),
        el("th", {}, "Cost"),
        el("th", { class: "dl-num-col" }, "Price"),
        data.has_overlay ? el("th", {}, "Collection") : null,
      ])),
      el("tbody", {}, rows),
    ])));
    return wrap;
  }

  function renderForgeSubtab(deck) {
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
      wrap.appendChild(el("button", {
        type: "button",
        class: "btn btn-primary",
        disabled: !info.ready,
        onclick: async () => {
          try {
            await api("/api/forge/runs", { method: "POST", json: { deck_id: deck.id, kind: "gauntlet", preset: ui.forgePreset } });
            toast("Started Forge Gauntlet run.");
            await loadForgeData(deck.id);
          } catch (err) { toast(err.message, { error: true }); }
        },
      }, "Run Gauntlet"));
    } else if (ui.forgeMode === "variant") {
      const rows = el("div", { style: "display:flex; flex-direction:column; gap:8px; margin-bottom:12px;" },
        ui.swaps.map((sw, idx) => el("div", { class: "dl-row" }, [
          el("span", { class: "dl-pill dl-pill-crit" }, "Out"),
          el("input", {
            type: "text",
            value: sw.outName,
            placeholder: "Card to cut (exact name)",
            style: "flex:1;",
            oninput: (e) => { sw.outName = e.target.value; },
          }),
          el("span", { class: "dl-pill dl-pill-good" }, "In"),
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
      wrap.appendChild(el("div", { class: "dl-row" }, [
        el("button", {
          type: "button",
          class: "btn btn-sm",
          onclick: () => { ui.swaps.push({ outQty: 1, outName: "", inQty: 1, inName: "" }); renderWorkspace(); },
        }, "+ Add Swap Row"),
        el("button", {
          type: "button",
          class: "btn btn-primary",
          disabled: !info.ready,
          onclick: async () => {
            const remove = ui.swaps.filter((s) => s.outName.trim()).map((s) => [s.outQty || 1, s.outName.trim()]);
            const add = ui.swaps.filter((s) => s.inName.trim()).map((s) => [s.inQty || 1, s.inName.trim()]);
            try {
              await api("/api/forge/runs", {
                method: "POST",
                json: { deck_id: deck.id, kind: "variant", preset: ui.forgePreset, remove, add },
              });
              toast("Started paired A/B swap test.");
              await loadForgeData(deck.id);
            } catch (err) { toast(err.message, { error: true }); }
          },
        }, "Run Paired A/B Test"),
      ]));
    } else {
      const opps = (info.pod_opponents || []).filter((o) => o.id !== deck.id);
      const picks = [0, 1, 2].map((seat) => el("select", { style: "flex:1;" }, [
        el("option", { value: "" }, `Auto-fill Seat ${seat + 2} from starter gauntlet`),
        ...opps.map((o) => el("option", { value: o.id }, `${o.title} (${o.source})`)),
      ]));
      const gamesSel = el("select", {}, [16, 32, 64, 128].map((g) => el("option", { value: g }, `${g} pod games`)));
      wrap.appendChild(el("div", { class: "dl-row", style: "margin-bottom:12px;" }, picks));
      wrap.appendChild(el("div", { class: "dl-row" }, [
        gamesSel,
        el("button", {
          type: "button",
          class: "btn btn-primary",
          disabled: !info.ready || deck.format !== "commander",
          onclick: async () => {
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
            } catch (err) { toast(err.message, { error: true }); }
          },
        }, "Launch 4-Player Pod"),
      ]));
    }

    // Runs history & results table
    wrap.appendChild(el("h3", { style: "margin:20px 0 8px;" }, "Simulation Runs"));
    if (!ui.forgeRuns.length) {
      wrap.appendChild(el("p", { class: "dl-muted" }, "No Forge runs recorded for this deck yet."));
    } else {
      wrap.appendChild(el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", {}, "Mode"),
          el("th", {}, "Status"),
          el("th", {}, "Headline Result"),
          el("th", {}, "Started"),
          el("th", {}, ""),
        ])),
        el("tbody", {}, ui.forgeRuns.map((run) => {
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
          return el("tr", {}, [
            el("td", {}, el("strong", {}, `${run.kind}${run.preset ? ` (${run.preset})` : ""}`)),
            el("td", {}, el("span", { class: `dl-pill ${pillCls}` }, run.status)),
            el("td", {}, headline),
            el("td", { class: "num dl-muted" }, (run.started_at || "").replace("T", " ").slice(0, 16)),
            el("td", {}, run.status === "running" ? el("button", {
              type: "button",
              class: "btn btn-sm btn-danger",
              onclick: async () => {
                await api(`/api/forge/runs/${encodeURIComponent(run.id)}/stop`, { method: "POST", json: {} });
                toast("Stopping Forge run…");
                loadForgeData(deck.id);
              },
            }, "Stop") : null),
          ]);
        })),
      ])));
    }
    return wrap;
  }

  function renderExportSubtab(deck) {
    const wrap = el("div");
    const formats = [
      ["manabox", "ManaBox"],
      ["moxfield", "Moxfield"],
      ["archidekt", "Archidekt"],
      ["arena", "MTG Arena"],
      ["forge", "Forge (.dck)"],
    ];
    wrap.appendChild(el("div", { class: "dl-panel", style: "margin-bottom:16px;" }, [
      el("h3", {}, "Export This Deck"),
      el("p", { class: "dl-muted" }, "1-click copy or download in your favorite tool's native format."),
      el("div", { class: "dl-row" }, formats.map(([id, label]) => el("div", { class: "dl-row", style: "gap:4px;" }, [
        el("button", {
          type: "button",
          class: "btn btn-sm",
          onclick: async () => {
            try {
              const res = await api(`/api/decks/${encodeURIComponent(deck.id)}/export?format=${id}&json=1`);
              await navigator.clipboard.writeText(res.content);
              toast(`Copied ${label} decklist to clipboard.`);
            } catch (err) { toast(err.message, { error: true }); }
          },
        }, `Copy ${label}`),
        el("a", {
          class: "btn btn-sm btn-quiet",
          href: `/api/decks/${encodeURIComponent(deck.id)}/export?format=${id}`,
          download: "",
        }, "↓"),
      ]))),
    ]));

    // Read-only ManaBox collection overlay
    const ovInput = el("input", {
      type: "file",
      accept: ".csv,text/csv",
      hidden: true,
      onchange: async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        try {
          const text = await file.text();
          const res = await api("/api/overlay", { method: "POST", json: { filename: file.name, csv: text } });
          ui.overlay = res.overlay;
          toast(`Loaded read-only collection (${res.overlay.total_copies.toLocaleString()} copies).`);
          await Promise.all([loadAnalysis(deck.id), refreshBuylist()]);
          renderWorkspace();
        } catch (err) { toast(err.message, { error: true }); }
      },
    });
    const ovBox = el("div", { class: "dl-panel", style: "margin-bottom:16px;" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Read-Only ManaBox Collection Overlay"),
        ui.overlay ? el("button", {
          type: "button",
          class: "btn btn-sm btn-danger",
          onclick: async () => {
            await api("/api/overlay", { method: "DELETE" });
            ui.overlay = null;
            toast("Cleared collection overlay.");
            await Promise.all([loadAnalysis(deck.id), refreshBuylist()]);
            renderWorkspace();
          },
        }, "Clear Overlay") : null,
      ]),
      ui.overlay
        ? el("p", { class: "dl-muted" }, `Loaded ${ui.overlay.filename}: ${ui.overlay.total_copies.toLocaleString()} copies across ${ui.overlay.unique_cards.toLocaleString()} unique cards.`)
        : el("p", { class: "dl-muted" }, "Drop in your ManaBox CSV export to see owned card badges and automatically subtract cards you already own from your buy list."),
      ovInput,
      el("button", { type: "button", class: "btn btn-sm", onclick: () => ovInput.click() }, ui.overlay ? "Replace Collection CSV…" : "Choose ManaBox Collection CSV…"),
    ]);
    wrap.appendChild(ovBox);

    // Multi-deck deduplicated missing buy list
    const deckChecks = el("div", { class: "dl-row", style: "margin-bottom:10px;" }, ui.decks.map((d) => {
      const cb = el("input", {
        type: "checkbox",
        checked: ui.buyDeckIds.has(d.id),
        onchange: () => {
          if (cb.checked) ui.buyDeckIds.add(d.id); else ui.buyDeckIds.delete(d.id);
          refreshBuylist();
        },
      });
      return el("label", { class: "dl-row", style: "cursor:pointer; font-size:0.875rem; margin-right:10px;" }, [cb, d.title]);
    }));

    const basicsCb = el("input", {
      type: "checkbox",
      checked: ui.ignoreBasics,
      onchange: () => { ui.ignoreBasics = basicsCb.checked; refreshBuylist(); },
    });

    const vendorBtns = el("div", { class: "dl-row", style: "margin:10px 0;" }, [
      ["tcgplayer", "TCGplayer Mass Entry"],
      ["cardmarket", "Cardmarket Wants"],
      ["cardkingdom", "Card Kingdom Builder"],
      ["text", "Copy Missing Text"],
    ].map(([vendor, label]) => el("button", {
      type: "button",
      class: vendor === "tcgplayer" ? "btn btn-primary btn-sm" : "btn btn-sm",
      onclick: async () => {
        try {
          const res = await api("/api/buylist/export", {
            method: "POST",
            json: { deck_ids: [...ui.buyDeckIds], vendor, ignore_basics: ui.ignoreBasics },
          });
          const text = res.content ?? res.text ?? "";
          const count = res.item_count ?? res.count ?? 0;
          if (text) await navigator.clipboard.writeText(text);
          toast(`Copied ${count} lines for ${label}.`);
          if (res.url) window.open(res.url, "_blank", "noopener");
        } catch (err) { toast(err.message, { error: true }); }
      },
    }, label)));

    const blPanel = el("div", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Multi-Deck Missing Buy List"),
        el("label", { class: "dl-row", style: "cursor:pointer; font-size:0.85rem;" }, [basicsCb, "Skip basic lands"]),
      ]),
      deckChecks,
      vendorBtns,
    ]);

    if (ui.buylist) {
      blPanel.appendChild(el("p", { class: "dl-muted" },
        `${ui.buylist.total_missing_copies} missing copies • Est. ${formatMoney(ui.buylist.est_total_usd, "USD")}` +
        (ui.buylist.est_total_eur ? ` / ${formatMoney(ui.buylist.est_total_eur, "EUR")}` : "")));
      const rows = (ui.buylist.missing || []).slice(0, 150).map((m) => el("tr", {}, [
        el("td", { class: "dl-num-col" }, String(m.short)),
        el("td", {}, m.name),
        el("td", { class: "dl-num-col" }, `${m.owned}/${m.needed}`),
        el("td", { class: "dl-num-col" }, m.est_usd != null ? formatMoney(m.est_usd * m.short, "USD") : "—"),
      ]));
      blPanel.appendChild(el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { class: "dl-num-col" }, "Buy"),
          el("th", {}, "Card"),
          el("th", { class: "dl-num-col" }, "Owned / Needed"),
          el("th", { class: "dl-num-col" }, "Est. USD"),
        ])),
        el("tbody", {}, rows),
      ])));
    }
    wrap.appendChild(blPanel);
    return wrap;
  }

  function renderWorkspace() {
    const slot = document.getElementById("dl-deck-workspace");
    if (!slot) return;
    const deck = ui.analysis?.deck || ui.decks.find((d) => d.id === ui.selectedId);
    if (!deck) {
      slot.replaceChildren(el("div", { class: "dl-panel" }, [
        el("h2", {}, "Welcome to Deck Lab Simulator"),
        el("p", { class: "dl-muted" }, "Paste a decklist, import from Moxfield or Archidekt, or load the built-in sample Commander deck to run analysis, Forge simulations, and multi-deck buy lists."),
        el("div", { class: "dl-row" }, [
          el("button", { type: "button", class: "btn btn-primary", onclick: openImportModal }, "Import Deck"),
          el("button", {
            type: "button",
            class: "btn",
            onclick: async () => {
              const res = await api("/api/decks", { method: "POST", json: { sample: true } });
              ui.selectedId = res.deck.id;
              ui.buyDeckIds = new Set([res.deck.id]);
              toast("Loaded sample Commander deck.");
              await loadDecks();
            },
          }, "Load Sample Commander Deck"),
        ]),
      ]));
      return;
    }

    const head = el("div", { class: "dl-panel-head" }, [
      el("div", {}, [
        el("h1", { style: "margin:0;" }, deck.title),
        el("div", { class: "dl-muted" }, `${deck.format.toUpperCase()} • ${deck.card_count} cards`),
      ]),
      el("button", {
        type: "button",
        class: "btn btn-sm btn-danger",
        onclick: async () => {
          if (!confirm(`Delete "${deck.title}"?`)) return;
          await api(`/api/decks/${encodeURIComponent(deck.id)}`, { method: "DELETE" });
          ui.analysis = null;
          ui.selectedId = null;
          toast("Deck deleted.");
          await loadDecks({ selectFirst: true });
        },
      }, "Delete Deck"),
    ]);

    const subtabs = el("div", { class: "dl-subtabs" }, [
      ["analysis", "List & Analysis"],
      ["forge", "Forge Testing"],
      ["export", "Buy & Export"],
    ].map(([id, label]) => el("button", {
      type: "button",
      class: `dl-subtab${ui.subtab === id ? " is-active" : ""}`,
      onclick: () => {
        ui.subtab = id;
        renderWorkspace();
        if (id === "forge") loadForgeData(deck.id);
        if (id === "export") refreshBuylist();
      },
    }, label)));

    let content;
    if (ui.subtab === "analysis") content = renderAnalysisSubtab(deck, ui.analysis);
    else if (ui.subtab === "forge") content = renderForgeSubtab(deck);
    else content = renderExportSubtab(deck);

    slot.replaceChildren(el("div", { class: "dl-panel" }, [head, subtabs, content]));
  }

  function render() {
    const container = root();
    if (!container) return;
    container.replaceChildren(el("div", { class: "dl-split" }, [
      renderSidebar(),
      el("section", { id: "dl-deck-workspace" }),
    ]));
    renderWorkspace();
  }

  window.addEventListener("decklab:ready", () => loadDecks({ selectFirst: true }));
  window.addEventListener("decklab:currency", () => {
    if (ui.selectedId) loadAnalysis(ui.selectedId);
    if (ui.subtab === "export") refreshBuylist();
  });
  window.addEventListener("decklab:cards-ready", () => {
    if (ui.selectedId) loadAnalysis(ui.selectedId);
  });
})();
