/* Deck Lab Simulator: Rich analysis panels and interactive card table. */
"use strict";

(() => {
  const { el, state, formatMoney, manaCostNode } = window.DeckLab;
  const panels = (window.DeckLabDecksPanels = window.DeckLabDecksPanels || {});
  const SECTION_ORDER = ["Commander", "Companion", "Deck", "Sideboard"];
  const STATUS_META = {
    below: { cls: "dl-pill-warn", bar: "is-below", label: "Low" },
    at: { cls: "dl-pill-good", bar: "is-at", label: "On target" },
    above: { cls: "dl-pill-accent", bar: "is-above", label: "High" },
  };

  function fmtNum(val) {
    if (val == null || Number.isNaN(Number(val))) return "—";
    return String(Number(Number(val).toFixed(2)));
  }

  function cardsTitle(cards, limit = 12) {
    if (!Array.isArray(cards) || !cards.length) return "";
    const shown = cards.slice(0, limit).map((c) => (c.qty > 1 ? `${c.qty}x ${c.name}` : c.name));
    const rest = cards.length - shown.length;
    return rest > 0 ? `${shown.join(", ")} (+${rest} more)` : shown.join(", ");
  }

  function titleCase(text) {
    const s = String(text || "");
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : "";
  }

  function colourPips(code) {
    const chars = String(code || "").toUpperCase().split("").filter((c) => /^[WUBRGC]$/.test(c));
    if (!chars.length) return el("span", { class: "dl-muted" }, String(code || "—"));
    return el("span", { class: "dl-mana-cost" }, chars.map((c) => el("span", { class: `dl-pip dl-pip-${c}`, "aria-hidden": "true" }, c)));
  }

  function renderGuidance(st) {
    const items = [];
    const g = st.guidance || {};
    const lands = st.lands || {};
    if (g.note) items.push({ cls: "dl-notice", text: g.note });
    if (lands.verdict_text) {
      const cls = lands.verdict === "ok" ? "dl-notice dl-notice-good"
        : lands.verdict === "low" ? "dl-notice dl-notice-crit" : "dl-notice";
      const extra = lands.formula?.worked ? ` Formula: ${lands.formula.worked}.` : "";
      items.push({ cls, text: `${lands.verdict_text}${extra}` });
    }
    if (lands.rule_of_thumb?.text) {
      items.push({ cls: "dl-guidance-tip dl-muted", text: lands.rule_of_thumb.text });
    }
    if (!items.length) return null;
    return el("div", { class: "dl-guidance-list" }, items.map((it) => el("div", { class: it.cls }, it.text)));
  }

  function renderColourSources(colours) {
    if (!colours) return null;
    const summaries = Array.isArray(colours.colours) ? colours.colours : [];
    if (!summaries.length && !colours.table_note && !colours.land_note) return null;

    const statusBadge = colours.ok === true
      ? el("span", { class: "dl-pill dl-pill-good" }, "All met")
      : colours.ok === false
        ? el("span", { class: "dl-pill dl-pill-crit" }, "Shortfalls")
        : el("span", { class: "dl-pill" }, "Partial");

    const allShorts = [];
    const bodyRows = [];
    for (const s of summaries) {
      const shorts = Array.isArray(s.short) ? s.short : [];
      for (const sc of shorts) allShorts.push({ summary: s, check: sc });
      const shownChecks = shorts.length ? shorts : (s.hardest ? [s.hardest] : []);
      for (const ch of shownChecks) {
        const isShort = ch.ok === false;
        const tipParts = [cardsTitle(ch.cards), ...(ch.notes || [])].filter(Boolean);
        const marginText = ch.margin != null ? (ch.margin >= 0 ? `+${fmtNum(ch.margin)}` : fmtNum(ch.margin)) : "";
        const pill = isShort
          ? el("span", { class: "dl-pill dl-pill-crit" }, `Short ${fmtNum(ch.margin)}`)
          : ch.ok === true
            ? el("span", { class: "dl-pill dl-pill-good" }, `OK ${marginText}`.trim())
            : el("span", { class: "dl-pill" }, "N/A");
        bodyRows.push(el("tr", { class: isShort ? "is-short" : null, title: tipParts.join(" — ") || null }, [
          el("td", {}, el("div", { class: "dl-row" }, [colourPips(s.colours), el("span", {}, titleCase(s.name || s.colours))])),
          el("td", { class: "num" }, [
            el("strong", {}, ch.cost_in_colours || ch.cost || "—"),
            ch.gold ? el("span", { class: "dl-muted", style: "margin-left:6px;" }, "gold +1") : null,
          ]),
          el("td", { class: "dl-num-col" }, ch.turn != null ? `T${ch.turn}` : "—"),
          el("td", { class: "dl-num-col" }, `${fmtNum(ch.have)} / ${ch.needed != null ? fmtNum(ch.needed) : "—"}`),
          el("td", {}, pill),
        ]));
      }
    }

    return el("section", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Colour Sources (Karsten)"),
        el("div", { class: "dl-row" }, [
          el("span", { class: "dl-pill" }, colours.table ? `${colours.table}-card table` : "No table"),
          statusBadge,
        ]),
      ]),
      colours.table_note ? el("div", { class: "dl-notice" }, colours.table_note) : null,
      colours.land_note ? el("div", { class: "dl-notice" }, colours.land_note) : null,
      allShorts.length ? el("div", { class: "dl-pill-row" }, allShorts.map(({ summary, check }) =>
        el("span", { class: "dl-pill dl-pill-crit", title: cardsTitle(check.cards) || null },
          `${summary.colours} ${check.cost_in_colours || check.cost} (T${check.turn}): ${fmtNum(check.have)}/${fmtNum(check.needed)}`),
      )) : null,
      bodyRows.length ? el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table dl-source-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", {}, "Colour"),
          el("th", {}, "Requirement"),
          el("th", { class: "dl-num-col" }, "Turn"),
          el("th", { class: "dl-num-col" }, "Have / Need"),
          el("th", {}, "Status"),
        ])),
        el("tbody", {}, bodyRows),
      ])) : el("p", { class: "dl-muted" }, "No coloured mana requirements found."),
    ]);
  }

  function renderRolesAndTargets(st) {
    const rt = st.role_targets;
    const roles = Array.isArray(st.roles) ? st.roles : [];

    if (rt?.categories?.length) {
      const targetRows = rt.categories.map((cat) => {
        const meta = STATUS_META[cat.status] || { cls: "dl-pill", bar: "is-untracked", label: "Manual" };
        const hasCount = cat.count != null;
        const targetLabel = `${cat.about ? "~" : ""}${cat.target}`;
        const pct = hasCount && cat.target > 0 ? Math.min(100, Math.round((cat.count / cat.target) * 100)) : 0;
        return el("div", { class: "dl-target-row", title: cat.measure || null }, [
          el("div", { class: "dl-target-head" }, [
            el("span", { class: "dl-target-label" }, cat.label || titleCase(cat.category)),
            el("span", { class: "dl-row" }, [
              el("span", { class: "num dl-target-count" }, hasCount ? `${cat.count} / ${targetLabel}` : `Target ${targetLabel}`),
              el("span", { class: `dl-pill ${meta.cls}` }, meta.label),
            ]),
          ]),
          el("div", { class: "dl-target-bar" }, [
            el("div", { class: `dl-target-fill ${meta.bar}`, style: `width:${pct}%` }),
          ]),
        ]);
      });

      const nonzeroRoles = roles.filter((r) => (r.count || 0) > 0);
      return el("section", { class: "dl-panel" }, [
        el("div", { class: "dl-panel-head" }, [
          el("h3", {}, "Roles & Targets"),
          rt.episode ? el("span", { class: "dl-muted" }, `Command Zone #${rt.episode}`) : null,
        ]),
        el("div", { class: "dl-target-list" }, targetRows),
        nonzeroRoles.length ? el("div", { class: "dl-pill-row", style: "margin-top:12px;" }, [
          el("span", { class: "dl-muted" }, "Tagged roles:"),
          ...nonzeroRoles.map((r) => el("span", { class: "dl-pill", title: cardsTitle(r.cards) || null }, `${titleCase(r.role)} ${r.count}`)),
        ]) : null,
      ]);
    }

    if (!roles.length) return null;
    const maxRole = Math.max(1, ...roles.map((r) => r.count || 0));
    const hasAny = roles.some((r) => (r.count || 0) > 0);
    return el("section", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Deck Roles"),
        el("span", { class: "dl-muted" }, "Oracle tags"),
      ]),
      hasAny ? el("div", { class: "dl-target-list" }, roles.map((r) => {
        const pct = Math.round(((r.count || 0) / maxRole) * 100);
        return el("div", { class: "dl-target-row", title: cardsTitle(r.cards) || null }, [
          el("div", { class: "dl-target-head" }, [
            el("span", { class: "dl-target-label" }, titleCase(r.role)),
            el("span", { class: "num dl-target-count" }, String(r.count || 0)),
          ]),
          el("div", { class: "dl-target-bar" }, [
            el("div", { class: "dl-target-fill", style: `width:${pct}%` }),
          ]),
        ]);
      })) : el("p", { class: "dl-muted" }, "No tagged role cards detected."),
    ]);
  }

  function renderAnswers(ans) {
    if (!ans) return null;
    if (!ans.checked) {
      return el("section", { class: "dl-panel" }, [
        el("div", { class: "dl-panel-head" }, [el("h3", {}, "Interaction & Answers")]),
        el("p", { class: "dl-muted" }, ans.reason || "Oracle tags are unavailable for answer coverage."),
      ]);
    }
    const kinds = Array.isArray(ans.kinds) ? ans.kinds : [];
    const gaps = Array.isArray(ans.gaps) ? ans.gaps : [];
    const unchecked = Array.isArray(ans.unchecked) ? ans.unchecked : [];

    const rows = kinds.map((k) => {
      if (!k.checked) {
        return el("tr", { title: k.reason || null }, [
          el("td", {}, k.label || titleCase(k.kind)),
          el("td", { colspan: 6, class: "dl-muted" }, "Not checked"),
        ]);
      }
      const isGap = !k.count;
      const numCell = (group) => el("td", { class: "dl-num-col", title: cardsTitle(group?.cards) || null }, String(group?.count ?? 0));
      return el("tr", { class: isGap ? "is-gap" : null }, [
        el("td", {}, k.label || titleCase(k.kind)),
        el("td", { class: "dl-num-col", title: cardsTitle(k.cards) || null },
          isGap ? el("span", { class: "dl-pill dl-pill-warn" }, "0 gap") : String(k.count)),
        numCell(k.modes?.targeted),
        numCell(k.modes?.mass),
        numCell(k.speeds?.instant),
        numCell(k.speeds?.sorcery),
        numCell(k.speeds?.permanent),
      ]);
    });

    return el("section", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Interaction & Answers"),
        gaps.length ? el("span", { class: "dl-pill dl-pill-warn" }, `${gaps.length} gap${gaps.length === 1 ? "" : "s"}`)
          : el("span", { class: "dl-pill dl-pill-good" }, "All covered"),
      ]),
      gaps.length ? el("div", { class: "dl-pill-row" }, [
        el("span", { class: "dl-muted" }, "No answers for:"),
        ...gaps.map((label) => el("span", { class: "dl-pill dl-pill-warn" }, label)),
      ]) : null,
      rows.length ? el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table dl-source-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", {}, "Target"),
          el("th", { class: "dl-num-col" }, "Total"),
          el("th", { class: "dl-num-col" }, "Single"),
          el("th", { class: "dl-num-col" }, "Mass"),
          el("th", { class: "dl-num-col" }, "Inst."),
          el("th", { class: "dl-num-col" }, "Sorc."),
          el("th", { class: "dl-num-col" }, "Perm."),
        ])),
        el("tbody", {}, rows),
      ])) : null,
      (ans.other?.checked && ans.other.count > 0) || unchecked.length ? el("p", { class: "dl-muted", style: "margin:8px 0 0;" }, [
        ans.other?.checked && ans.other.count > 0
          ? el("span", { title: cardsTitle(ans.other.cards) || null }, `Other removal: ${ans.other.count}`)
          : null,
        ans.other?.checked && ans.other.count > 0 && unchecked.length ? " • " : null,
        unchecked.length ? `Unchecked: ${unchecked.join(", ")}` : null,
      ]) : null,
    ]);
  }

  function renderBreakdowns(st) {
    const types = (Array.isArray(st.types) ? st.types : []).filter((t) => (t.count || 0) > 0);
    const tribeList = Array.isArray(st.tribes?.types) ? st.tribes.types.filter((t) => (t.count || 0) > 0) : [];
    const multiTribes = tribeList.filter((t) => t.count >= 2);
    const shownTribes = (multiTribes.length ? multiTribes : tribeList).slice(0, 14);
    const hiddenTribes = Math.max(0, tribeList.length - shownTribes.length);
    const changelings = st.tribes?.changelings;
    const keywords = (Array.isArray(st.keywords) ? st.keywords : []).filter((k) => (k.count || 0) > 0);
    const shownKw = keywords.slice(0, 16);
    const hiddenKw = keywords.slice(16);

    if (!types.length && !shownTribes.length && !(changelings?.count > 0) && !shownKw.length) return null;

    const group = (label, nodes) => el("div", { class: "dl-breakdown-group" }, [
      el("div", { class: "dl-kpi-label" }, label),
      el("div", { class: "dl-pill-row" }, nodes),
    ]);

    return el("section", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [el("h3", {}, "Types, Tribes & Keywords")]),
      types.length ? group("Card Types", types.map((t) =>
        el("span", { class: "dl-pill dl-pill-accent", title: cardsTitle(t.cards) || null }, `${titleCase(t.type)} ${t.count}`),
      )) : null,
      (shownTribes.length || changelings?.count > 0) ? group("Tribes", [
        ...shownTribes.map((t) => el("span", { class: "dl-pill", title: cardsTitle(t.cards) || null }, `${t.type} ${t.count}`)),
        changelings?.count > 0 ? el("span", { class: "dl-pill dl-pill-accent", title: changelings.note || cardsTitle(changelings.cards) || null }, `Changelings ${changelings.count}`) : null,
        hiddenTribes > 0 ? el("span", { class: "dl-pill" }, `+${hiddenTribes} more`) : null,
      ]) : null,
      shownKw.length ? group("Keywords", [
        ...shownKw.map((k) => el("span", { class: "dl-pill", title: cardsTitle(k.cards) || null }, `${k.keyword} ${k.count}`)),
        hiddenKw.length ? el("span", { class: "dl-pill", title: hiddenKw.slice(0, 20).map((k) => `${k.keyword} (${k.count})`).join(", ") }, `+${hiddenKw.length} more`) : null,
      ]) : null,
    ]);
  }

  panels.renderAnalysisExtras = function (_ctx, data) {
    if (!data?.cards_ready) return null;
    const st = data.stats || {};
    const guidance = renderGuidance(st);
    const gridPanels = [
      renderColourSources(st.colours),
      renderRolesAndTargets(st),
      renderAnswers(st.answers),
      renderBreakdowns(st),
    ].filter(Boolean);
    if (!guidance && !gridPanels.length) return null;
    return el("div", { class: "dl-analysis-extras" }, [
      guidance,
      gridPanels.length ? el("div", { class: "dl-analysis-grid" }, gridPanels) : null,
    ]);
  };

  panels.renderCardTable = function (ctx, deck, data) {
    const ui = ctx.ui;
    if (ui.cardSearch == null) ui.cardSearch = "";
    if (ui.cardFilter == null) ui.cardFilter = "all";
    if (ui.cardSort == null) ui.cardSort = "section";

    const meta = data.card_meta || {};
    const ownership = data.ownership || {};
    const sections = deck.sections || {};
    const currency = data.market_value?.currency || state.currency;
    const hasOverlay = Boolean(data.has_overlay);
    const colSpan = hasOverlay ? 5 : 4;

    const flatItems = [];
    for (const sec of SECTION_ORDER) {
      for (const item of sections[sec] || []) flatItems.push({ sec, item });
    }
    const totalCopies = flatItems.reduce((acc, entry) => acc + (entry.item.quantity || 0), 0);

    const tbody = el("tbody");
    const countNode = el("span", { class: "dl-muted num" });

    function ownershipBadge(name) {
      if (!hasOverlay) return null;
      const own = ownership[name];
      if (own && own.owned >= own.needed) return el("span", { class: "dl-pill dl-pill-good" }, `Owned (${own.owned})`);
      if (own && own.owned > 0) return el("span", { class: "dl-pill dl-pill-warn" }, `${own.owned}/${own.needed}`);
      return el("span", { class: "dl-pill" }, "Missing");
    }

    function cardRow({ sec, item }, showSectionTag) {
      const cm = meta[item.name] || {};
      return el("tr", {}, [
        el("td", { class: "dl-num-col" }, String(item.quantity)),
        el("td", {}, [
          el("strong", {}, item.name),
          item.set ? el("span", { class: "dl-muted", style: "margin-left:6px;" }, `${item.set.toUpperCase()} ${item.number || ""}`.trim()) : null,
          showSectionTag && sec !== "Deck" ? el("span", { class: "dl-pill", style: "margin-left:6px;" }, sec) : null,
        ]),
        el("td", {}, manaCostNode(cm.mana_cost)),
        el("td", { class: "dl-num-col" }, cm.unit_price != null ? formatMoney(cm.unit_price, currency) : "—"),
        hasOverlay ? el("td", {}, ownershipBadge(item.name)) : null,
      ]);
    }

    function updateBody() {
      const q = String(ui.cardSearch || "").trim().toLowerCase();
      const filter = hasOverlay ? ui.cardFilter : "all";
      const sort = ui.cardSort || "section";

      const filtered = flatItems.filter(({ item }) => {
        if (q && !item.name.toLowerCase().includes(q)) return false;
        if (filter === "owned" || filter === "missing") {
          const own = ownership[item.name];
          const isOwned = Boolean(own && own.owned >= own.needed);
          if (filter === "owned" && !isOwned) return false;
          if (filter === "missing" && isOwned) return false;
        }
        return true;
      });

      const shownCopies = filtered.reduce((acc, entry) => acc + (entry.item.quantity || 0), 0);
      countNode.textContent = shownCopies === totalCopies
        ? `${totalCopies} cards`
        : `${shownCopies} / ${totalCopies} cards`;

      const rows = [];
      if (!filtered.length) {
        rows.push(el("tr", {}, el("td", { colspan: colSpan, class: "dl-muted", style: "text-align:center; padding:18px;" }, "No cards match the current filter.")));
      } else if (sort === "section") {
        for (const sec of SECTION_ORDER) {
          const group = filtered.filter((entry) => entry.sec === sec);
          if (!group.length) continue;
          const secTotal = group.reduce((acc, entry) => acc + (entry.item.quantity || 0), 0);
          rows.push(el("tr", {}, el("td", { colspan: colSpan, style: "background:var(--surface-2); font-weight:700;" }, `${sec} (${secTotal})`)));
          for (const entry of group) rows.push(cardRow(entry, false));
        }
      } else {
        const sorted = [...filtered].sort((a, b) => {
          const ma = meta[a.item.name] || {};
          const mb = meta[b.item.name] || {};
          if (sort === "name") return a.item.name.localeCompare(b.item.name);
          if (sort === "qty") return (b.item.quantity - a.item.quantity) || a.item.name.localeCompare(b.item.name);
          if (sort === "mv") return ((ma.cmc ?? 999) - (mb.cmc ?? 999)) || a.item.name.localeCompare(b.item.name);
          if (sort === "price") return ((mb.unit_price ?? -1) - (ma.unit_price ?? -1)) || a.item.name.localeCompare(b.item.name);
          return 0;
        });
        for (const entry of sorted) rows.push(cardRow(entry, true));
      }
      tbody.replaceChildren(...rows);
    }

    const searchInput = el("input", {
      type: "search",
      value: ui.cardSearch,
      placeholder: "Filter cards…",
      "aria-label": "Filter cards by name",
      oninput: (e) => {
        ui.cardSearch = e.target.value;
        updateBody();
      },
    });

    const filterSelect = hasOverlay ? el("select", {
      "aria-label": "Filter by collection ownership",
      onchange: (e) => {
        ui.cardFilter = e.target.value;
        updateBody();
      },
    }, [
      ["all", "All"],
      ["owned", "Owned"],
      ["missing", "Missing"],
    ].map(([val, label]) => el("option", { value: val, selected: ui.cardFilter === val }, label))) : null;

    const sortSelect = el("select", {
      "aria-label": "Sort cards",
      onchange: (e) => {
        ui.cardSort = e.target.value;
        updateBody();
      },
    }, [
      ["section", "Section order"],
      ["name", "Name"],
      ["qty", "Qty"],
      ["mv", "Mana Value"],
      ["price", "Price"],
    ].map(([val, label]) => el("option", { value: val, selected: ui.cardSort === val }, label)));

    updateBody();

    return el("div", {}, [
      el("div", { class: "dl-card-toolbar" }, [
        searchInput,
        filterSelect,
        sortSelect,
        countNode,
      ]),
      el("div", { class: "dl-table-wrap" }, el("table", { class: "dl-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { class: "dl-num-col" }, "Qty"),
          el("th", {}, "Card"),
          el("th", {}, "Cost"),
          el("th", { class: "dl-num-col" }, "Price"),
          hasOverlay ? el("th", {}, "Collection") : null,
        ])),
        tbody,
      ])),
    ]);
  };
})();
