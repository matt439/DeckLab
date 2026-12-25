/* Deck Lab Simulator: Buy & Export subtab panel. */
"use strict";

(() => {
  const { el, api, toast, formatMoney } = window.DeckLab;
  const panels = (window.DeckLabDecksPanels = window.DeckLabDecksPanels || {});

  panels.renderExportSubtab = function (ctx, deck) {
    const { ui, loadAnalysis, refreshBuylist, renderWorkspace } = ctx;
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
          const warnNote = res.warnings?.length ? ` (${res.warnings.length} warning(s))` : "";
          toast(`Loaded read-only collection (${res.overlay.total_copies.toLocaleString()} copies)${warnNote}.`);
          await Promise.all([loadAnalysis(deck.id), refreshBuylist()]);
          renderWorkspace();
        } catch (err) { toast(err.message, { error: true }); }
        finally { e.target.value = ""; }
      },
    });
    const ovBox = el("div", { class: "dl-panel", style: "margin-bottom:16px;" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Read-Only ManaBox Collection Overlay"),
        ui.overlay ? el("button", {
          type: "button",
          class: "btn btn-sm btn-danger",
          onclick: async () => {
            try {
              await api("/api/overlay", { method: "DELETE" });
              ui.overlay = null;
              toast("Cleared collection overlay.");
              await Promise.all([loadAnalysis(deck.id), refreshBuylist()]);
              renderWorkspace();
            } catch (err) { toast(err.message, { error: true }); }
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

    const validBuyIds = [...ui.buyDeckIds].filter((id) => ui.decks.some((d) => d.id === id));
    const vendorBtns = el("div", { class: "dl-row", style: "margin:10px 0;" }, [
      ["tcgplayer", "TCGplayer Mass Entry"],
      ["cardmarket", "Cardmarket Wants"],
      ["cardkingdom", "Card Kingdom Builder"],
      ["text", "Copy Missing Text"],
    ].map(([vendor, label]) => el("button", {
      type: "button",
      class: vendor === "tcgplayer" ? "btn btn-primary btn-sm" : "btn btn-sm",
      disabled: !validBuyIds.length,
      onclick: async () => {
        try {
          const res = await api("/api/buylist/export", {
            method: "POST",
            json: { deck_ids: validBuyIds, vendor, ignore_basics: ui.ignoreBasics },
          });
          const text = res.content ?? res.text ?? "";
          const count = res.item_count ?? res.count ?? 0;
          if (!count) {
            toast("No missing cards to export.");
            return;
          }
          if (text) await navigator.clipboard.writeText(text);
          if (res.url_truncated) {
            toast(`Copied ${count} lines for ${label} (URL was truncated — paste the full list from clipboard).`);
          } else {
            toast(`Copied ${count} lines for ${label}.`);
          }
          if (res.url) {
            const win = window.open(res.url, "_blank", "noopener");
            if (!win) toast(`Popup blocked — paste the copied ${label} list directly on their site.`);
          }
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
      const allMissing = ui.buylist.missing || [];
      const rows = allMissing.slice(0, 150).map((m) => el("tr", {}, [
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
      if (allMissing.length > 150) {
        blPanel.appendChild(el("p", { class: "dl-muted", style: "margin-top:8px;" }, `Showing first 150 of ${allMissing.length} missing cards (vendor exports include all ${allMissing.length}).`));
      }
    }
    wrap.appendChild(blPanel);
    return wrap;
  };
})();
