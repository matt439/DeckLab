/* Deck Lab Simulator workspace: library sidebar, state loaders, and subtab wiring.
 * Panel renderers live in decks-import.js, decks-analysis.js, decks-forge.js, and decks-export.js. */
"use strict";

(() => {
  const { el, api, toast, state } = window.DeckLab;
  const panels = (window.DeckLabDecksPanels = window.DeckLabDecksPanels || {});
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
    draftDeckText: null,
    search: "",
    forgeInfo: null,
    forgeMode: "gauntlet",
    forgePreset: null,
    forgeRuns: [],
    forgePoll: null,
    expandedForgeRunId: null,
    forgeRunDetails: {},
    appliedForgeRunIds: new Set(),
    forgeDetailSeq: 0,
    cardSearch: "",
    cardFilter: "all",
    cardSort: "section",
    podOpponents: ["", "", ""],
    podGames: 16,
    swaps: [{ outQty: 1, outName: "", inQty: 1, inName: "" }],
    overlay: null,
    buyDeckIds: new Set(),
    ignoreBasics: false,
    buylist: null,
    analysisError: null,
    analysisSeq: 0,
    forgeSeq: 0,
    buylistSeq: 0,
  };

  function root() { return document.getElementById("view-decks"); }

  function selectDeck(deckId, { subtab, resetBuy = false } = {}) {
    ui.selectedId = deckId || null;
    ui.editingList = false;
    ui.draftDeckText = null;
    ui.analysis = null;
    ui.analysisError = null;
    ui.forgeRuns = [];
    ui.expandedForgeRunId = null;
    ui.forgeRunDetails = {};
    if (subtab) ui.subtab = subtab;
    if (resetBuy && ui.selectedId) ui.buyDeckIds = new Set([ui.selectedId]);
  }

  async function loadDecks({ selectFirst = false } = {}) {
    try {
      const [deckRes, ovRes] = await Promise.all([api("/api/decks"), api("/api/overlay")]);
      ui.decks = deckRes.decks || [];
      ui.overlay = ovRes.overlay || null;
      const aliveIds = new Set(ui.decks.map((d) => d.id));
      for (const id of [...ui.buyDeckIds]) {
        if (!aliveIds.has(id)) ui.buyDeckIds.delete(id);
      }
      if (selectFirst || (ui.selectedId && !aliveIds.has(ui.selectedId))) {
        selectDeck(ui.decks[0]?.id || null);
      }
      if (!ui.selectedId && ui.decks.length) selectDeck(ui.decks[0].id);
      if (ui.selectedId && ui.buyDeckIds.size === 0) ui.buyDeckIds.add(ui.selectedId);
      if (!ui.selectedId && ui.forgePoll) {
        clearInterval(ui.forgePoll);
        ui.forgePoll = null;
      }
      render();
      if (ui.selectedId) {
        await Promise.all([loadAnalysis(ui.selectedId), loadForgeData(ui.selectedId)]);
        if (ui.subtab === "export") refreshBuylist();
      } else {
        ui.buylist = null;
      }
    } catch (err) {
      toast(err.message, { error: true });
    }
  }

  async function loadAnalysis(deckId) {
    if (!deckId) return;
    const seq = ++ui.analysisSeq;
    ui.analysisError = null;
    try {
      const url = `/api/decks/${encodeURIComponent(deckId)}/analysis?currency=${encodeURIComponent(state.currency)}&check_legality=${ui.checkLegality ? 1 : 0}`;
      const res = await api(url);
      if (seq !== ui.analysisSeq || deckId !== ui.selectedId) return;
      ui.analysis = res;
      if (!ui.editingList) renderWorkspace();
    } catch (err) {
      if (seq !== ui.analysisSeq || deckId !== ui.selectedId) return;
      ui.analysisError = err.message || "Could not analyze deck.";
      toast(ui.analysisError, { error: true });
      if (!ui.editingList) renderWorkspace();
    }
  }

  async function loadForgeData(deckId, { fromPoll = false } = {}) {
    const seq = ++ui.forgeSeq;
    try {
      const [info, runs] = await Promise.all([
        api("/api/forge/info"),
        api(deckId ? `/api/forge/runs?deck_id=${encodeURIComponent(deckId)}` : "/api/forge/runs"),
      ]);
      if (seq !== ui.forgeSeq || deckId !== ui.selectedId) return;
      ui.forgeInfo = info;
      if (!ui.forgePreset) ui.forgePreset = info.recommended_preset || "quick";
      ui.forgeRuns = runs.runs || [];
      const running = ui.forgeRuns.some((r) => r.status === "running");
      if (running && !ui.forgePoll) {
        ui.forgePoll = setInterval(() => loadForgeData(ui.selectedId, { fromPoll: true }), 2000);
      } else if (!running && ui.forgePoll) {
        clearInterval(ui.forgePoll);
        ui.forgePoll = null;
      }
      if (ui.subtab === "forge") {
        if (fromPoll && typeof panels.updateForgeRunsTable === "function" && panels.updateForgeRunsTable(ctx)) {
          return;
        }
        renderWorkspace();
      }
    } catch (err) {
      if (!fromPoll && seq === ui.forgeSeq && deckId === ui.selectedId) {
        toast(err.message || "Could not load Forge runs.", { error: true });
      }
    }
  }

  async function refreshBuylist() {
    const seq = ++ui.buylistSeq;
    const ids = [...ui.buyDeckIds].filter((id) => ui.decks.some((d) => d.id === id));
    if (!ids.length) {
      ui.buylist = null;
      if (ui.subtab === "export") renderWorkspace();
      return;
    }
    try {
      const res = await api("/api/buylist", {
        method: "POST",
        json: { deck_ids: ids, ignore_basics: ui.ignoreBasics },
      });
      if (seq !== ui.buylistSeq) return;
      ui.buylist = res;
      if (ui.subtab === "export") renderWorkspace();
    } catch (err) {
      if (seq !== ui.buylistSeq) return;
      toast(err.message, { error: true });
    }
  }

  const ctx = { ui, FORMATS, selectDeck, loadDecks, loadAnalysis, loadForgeData, refreshBuylist, renderWorkspace };
  const openImportModal = () => panels.openImportModal(ctx);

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
        el("h2", { style: "margin:0;" }, "My Decks"),
        el("button", { type: "button", class: "btn btn-sm btn-primary", onclick: openImportModal }, "+ Import"),
      ]),
      el("div", { style: "margin-bottom:10px;" }, searchIn),
      listBox,
    ]);
    renderSidebarList(listBox);
    return panel;
  }

  function renderSidebarList(target) {
    const listBox = target || document.getElementById("dl-deck-list");
    if (!listBox) return;
    const q = ui.search.trim().toLowerCase();
    const filtered = ui.decks.filter((d) => !q || d.title.toLowerCase().includes(q) || d.format.toLowerCase().includes(q));
    if (!filtered.length) {
      listBox.replaceChildren(el("p", { class: "dl-muted" }, ui.decks.length ? "No matching decks." : "No decks yet. Click + Import to add your first deck."));
      return;
    }
    listBox.replaceChildren(...filtered.map((d) => el("button", {
      type: "button",
      class: `dl-deck-item${d.id === ui.selectedId ? " is-selected" : ""}`,
      "aria-current": d.id === ui.selectedId ? "true" : null,
      onclick: async () => {
        selectDeck(d.id);
        renderSidebarList();
        renderWorkspace();
        await Promise.all([loadAnalysis(d.id), loadForgeData(d.id)]);
        if (ui.subtab === "export") refreshBuylist();
      },
    }, [
      el("span", { class: "dl-deck-item-title" }, d.title),
      el("span", { class: "dl-deck-item-meta" }, [
        el("span", { class: "dl-pill" }, d.format),
        el("span", { class: "num" }, `${d.card_count} cards`),
      ]),
    ])));
  }

  function renderWorkspace() {
    const slot = document.getElementById("dl-deck-workspace");
    if (!slot) return;
    const analysisForSelected = ui.analysis?.deck?.id === ui.selectedId ? ui.analysis : null;
    const deck = analysisForSelected?.deck || ui.decks.find((d) => d.id === ui.selectedId);
    if (!deck) {
      const sampleBtn = el("button", {
        type: "button",
        class: "btn",
        onclick: async () => {
          sampleBtn.disabled = true;
          try {
            const res = await api("/api/decks", { method: "POST", json: { sample: true } });
            selectDeck(res.deck.id, { subtab: "analysis", resetBuy: true });
            toast("Loaded sample Commander deck.");
            await loadDecks();
          } catch (err) {
            toast(err.message, { error: true });
            sampleBtn.disabled = false;
          }
        },
      }, "Load Sample Commander Deck");
      slot.replaceChildren(el("div", { class: "dl-panel" }, [
        el("h2", {}, "Welcome to Deck Lab Simulator"),
        el("p", { class: "dl-muted" }, "Paste a decklist, import from Moxfield or Archidekt, or load the built-in sample Commander deck to run analysis, Forge simulations, and multi-deck buy lists."),
        el("div", { class: "dl-row" }, [
          el("button", { type: "button", class: "btn btn-primary", onclick: openImportModal }, "Import Deck"),
          sampleBtn,
        ]),
      ]));
      return;
    }

    const deleteBtn = el("button", {
      type: "button",
      class: "btn btn-sm btn-danger",
      onclick: async () => {
        if (!confirm(`Delete "${deck.title}"?`)) return;
        deleteBtn.disabled = true;
        try {
          await api(`/api/decks/${encodeURIComponent(deck.id)}`, { method: "DELETE" });
          ui.buyDeckIds.delete(deck.id);
          selectDeck(null);
          ui.buylist = null;
          toast("Deck deleted.");
          await loadDecks({ selectFirst: true });
        } catch (err) {
          toast(err.message, { error: true });
          deleteBtn.disabled = false;
        }
      },
    }, "Delete Deck");
    const head = el("div", { class: "dl-panel-head" }, [
      el("div", {}, [
        el("h1", { style: "margin:0;" }, deck.title),
        el("div", { class: "dl-muted" }, `${deck.format.toUpperCase()} • ${deck.card_count} cards`),
      ]),
      deleteBtn,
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
    if (ui.subtab === "analysis") content = panels.renderAnalysisSubtab(ctx, deck, analysisForSelected);
    else if (ui.subtab === "forge") content = panels.renderForgeSubtab(ctx, deck);
    else content = panels.renderExportSubtab(ctx, deck);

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
  });
  window.addEventListener("decklab:cards-ready", () => {
    if (ui.selectedId) loadAnalysis(ui.selectedId);
  });
})();
