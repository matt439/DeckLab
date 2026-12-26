/* Deck Lab Simulator: deck import modal (paste, URL, ManaBox CSV). */
"use strict";

(() => {
  const { el, api, toast } = window.DeckLab;
  const panels = (window.DeckLabDecksPanels = window.DeckLabDecksPanels || {});

  panels.openImportModal = function (ctx) {
    const { ui, FORMATS, loadDecks, selectDeck } = ctx;
    const dialog = document.getElementById("import-modal");
    const body = document.getElementById("import-modal-body");
    let mode = "paste";
    const errBox = el("div", { class: "dl-notice dl-notice-crit", role: "alert", hidden: true });
    function showErr(msg) {
      errBox.textContent = msg || "";
      errBox.hidden = !msg;
    }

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
        showErr("");
        const payload = { title: titleIn.value.trim(), format: fmtSel.value };
        if (mode === "paste") {
          if (!pasteArea.value.trim()) { showErr("Paste a decklist before importing."); return; }
          payload.deck_text = pasteArea.value;
        } else if (mode === "url") {
          if (!urlIn.value.trim()) { showErr("Enter a Moxfield or Archidekt deck URL."); return; }
          payload.source_url = urlIn.value.trim();
        } else {
          if (!csvArea.value.trim()) { showErr("Choose a ManaBox CSV file or paste CSV text."); return; }
          payload.manabox_csv = csvArea.value;
        }
        submitBtn.disabled = true;
        sampleBtn.disabled = true;
        try {
          const res = await api("/api/decks", { method: "POST", json: payload });
          dialog.close();
          if (typeof selectDeck === "function") {
            selectDeck(res.deck.id, { subtab: "analysis", resetBuy: true });
          } else {
            ui.selectedId = res.deck.id;
            ui.editingList = false;
            ui.draftDeckText = null;
            ui.analysis = null;
            ui.analysisError = null;
            ui.forgeRuns = [];
            ui.expandedForgeRunId = null;
            ui.buyDeckIds = new Set([res.deck.id]);
            ui.subtab = "analysis";
          }
          const noteSuffix = res.notes?.length ? ` (${res.notes.length} note(s))` : "";
          toast(`Imported "${res.deck.title}"${noteSuffix}`);
          await loadDecks();
        } catch (err) {
          showErr(err.message);
          toast(err.message, { error: true });
        } finally {
          submitBtn.disabled = false;
          sampleBtn.disabled = false;
        }
      },
    }, "Import Deck");

    const sampleBtn = el("button", {
      type: "button",
      class: "btn",
      onclick: async () => {
        showErr("");
        submitBtn.disabled = true;
        sampleBtn.disabled = true;
        try {
          const res = await api("/api/decks", { method: "POST", json: { sample: true } });
          dialog.close();
          if (typeof selectDeck === "function") {
            selectDeck(res.deck.id, { subtab: "analysis", resetBuy: true });
          } else {
            ui.selectedId = res.deck.id;
            ui.editingList = false;
            ui.draftDeckText = null;
            ui.analysis = null;
            ui.analysisError = null;
            ui.forgeRuns = [];
            ui.expandedForgeRunId = null;
            ui.buyDeckIds = new Set([res.deck.id]);
            ui.subtab = "analysis";
          }
          toast(`Loaded sample deck "${res.deck.title}"`);
          await loadDecks();
        } catch (err) {
          showErr(err.message);
          toast(err.message, { error: true });
        } finally {
          submitBtn.disabled = false;
          sampleBtn.disabled = false;
        }
      },
    }, "Load Sample Commander Deck");

    body.replaceChildren(
      errBox,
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
  };
})();
