/* Deck Lab Simulator: List & Analysis subtab panel. */
"use strict";

(() => {
  const { el, api, toast, state, formatMoney, manaCostNode } = window.DeckLab;
  const panels = (window.DeckLabDecksPanels = window.DeckLabDecksPanels || {});

  panels.renderAnalysisSubtab = function (ctx, deck, data) {
    const { ui, FORMATS, loadDecks, loadAnalysis, renderWorkspace } = ctx;
    const wrap = el("div");
    if (ui.editingList) {
      const area = el("textarea", {
        rows: 16,
        style: "font-family:var(--font-mono); font-size:0.85rem;",
        oninput: (e) => { ui.draftDeckText = e.target.value; },
      });
      area.value = ui.draftDeckText != null ? ui.draftDeckText : (deck.deck_text || "");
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
              ui.draftDeckText = null;
              toast("Deck list saved.");
              await loadDecks();
            } catch (err) {
              toast(err.message, { error: true });
            }
          },
        }, "Save Changes"),
        el("button", { type: "button", class: "btn btn-quiet", onclick: () => { ui.editingList = false; ui.draftDeckText = null; renderWorkspace(); } }, "Cancel"),
      ]));
      return wrap;
    }

    if (!data) {
      if (ui.analysisError) {
        wrap.appendChild(el("div", { class: "dl-notice dl-notice-crit" }, ui.analysisError));
      } else {
        wrap.appendChild(el("p", { class: "dl-muted" }, "Analyzing deck…"));
      }
      return wrap;
    }

    const fmtSel = el("select", {
      onchange: async (e) => {
        const nextFmt = e.target.value;
        const prevFmt = deck.format;
        try {
          await api(`/api/decks/${encodeURIComponent(deck.id)}`, { method: "PATCH", json: { format: nextFmt } });
          await loadDecks();
        } catch (err) {
          e.target.value = prevFmt;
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

    if (ui.analysisError) {
      wrap.appendChild(el("div", { class: "dl-notice dl-notice-crit" }, ui.analysisError));
    }

    if (!data.cards_ready) {
      wrap.appendChild(el("div", { class: "dl-notice" }, data.message || "Download Scryfall card data to unlock full analysis."));
    } else {
      const rules = data.rules || {};
      const st = data.stats || {};
      const mv = data.market_value || {};
      const lands = st.lands || {};
      const bracket = st.commander?.bracket;

      if (mv.warning) {
        wrap.appendChild(el("div", { class: "dl-notice" }, mv.warning));
      }
      if (rules.legal && !st.unresolved?.length) {
        wrap.appendChild(el("div", { class: "dl-notice dl-notice-good" },
          ui.checkLegality
            ? `Legal in ${deck.format}.`
            : `Deck construction rules passed (format legality check disabled).`));
      } else if (rules.problems?.length) {
        wrap.appendChild(el("div", { class: "dl-notice dl-notice-crit" }, [
          el("strong", {}, `${deck.format} legality issues (${rules.problems.length}): `),
          rules.problems.slice(0, 5).join(" • "),
        ]));
      }
      const warnings = [...(st.warnings || []), ...(rules.warnings || [])];
      if (st.unresolved?.length) {
        warnings.unshift(`Unrecognized cards (${st.unresolved.length}): ${st.unresolved.slice(0, 8).map((u) => (typeof u === "string" ? u : u.name)).join(", ")}`);
      }
      if (warnings.length) {
        wrap.appendChild(el("div", { class: "dl-notice" }, warnings.join(" • ")));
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

      if (typeof panels.renderAnalysisExtras === "function") {
        const extras = panels.renderAnalysisExtras(ctx, data);
        if (extras) wrap.appendChild(extras);
      }
    }

    if (typeof panels.renderCardTable === "function") {
      wrap.appendChild(panels.renderCardTable(ctx, deck, data));
      return wrap;
    }

    // Fallback card table when decks-analysis-panels.js is not loaded.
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
  };
})();
