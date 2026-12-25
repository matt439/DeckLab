/* Setup & Add-ons Slide-Over Drawer: Scryfall card data and Forge Simulation Pack. */
"use strict";

(() => {
  const { el, api, toast, state, refreshStatus } = window.DeckLab;

  let drawerDirty = false;
  let detailsOpen = false;

  function openDrawer() {
    document.getElementById("drawer-backdrop").hidden = false;
    document.getElementById("addons-drawer").hidden = false;
    renderDrawer({ force: true });
    refreshStatus({ quiet: true });
  }

  function closeDrawer() {
    drawerDirty = false;
    document.getElementById("drawer-backdrop").hidden = true;
    document.getElementById("addons-drawer").hidden = true;
  }

  function taskBlock(task) {
    if (!task || task.state === "idle") return null;
    if (task.state === "running") {
      return el("div", { style: "margin-top:8px;" }, [
        el("div", { class: "dl-progress-wrap", style: "width:100%;" }, [
          el("div", { class: "dl-progress-bar", style: "flex:1;" },
            el("div", { class: "dl-progress-fill", style: `width:${task.pct || 5}%` })),
          el("span", {}, `${task.pct || 5}%`),
        ]),
        el("div", { class: "dl-muted", style: "margin-top:4px; font-size:0.8rem;" }, task.message || "Working…"),
      ]);
    }
    if (task.state === "error") {
      return el("div", { class: "dl-notice dl-notice-crit", style: "margin-top:8px; margin-bottom:0;" }, task.error || task.message);
    }
    return el("div", { class: "dl-muted", style: "margin-top:6px;" }, task.message);
  }

  function renderDrawer({ force = false } = {}) {
    const body = document.getElementById("addons-drawer-body");
    if (!body) return;
    if (!force && drawerDirty) {
      const sfSlot = document.getElementById("dl-sf-task-slot");
      const fgSlot = document.getElementById("dl-fg-task-slot");
      const st = state.status?.addons || {};
      if (sfSlot) sfSlot.replaceChildren(...[taskBlock(st.scryfall?.task)].filter(Boolean));
      if (fgSlot) fgSlot.replaceChildren(...[taskBlock(st.forge?.task)].filter(Boolean));
      return;
    }
    const status = state.status;
    if (!status) {
      body.replaceChildren(el("p", { class: "dl-muted" }, "Loading status…"));
      return;
    }

    const addons = status.addons || {};
    const sf = addons.scryfall || {};
    const fg = addons.forge || {};
    const settings = status.settings || {};

    // 1. Scryfall Card Data
    const scryfallCard = el("div", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Scryfall Card Data"),
        el("span", { class: `dl-pill ${sf.ready ? "dl-pill-good" : "dl-pill-warn"}` }, sf.ready ? "Ready" : "Not downloaded"),
      ]),
      el("p", { class: "dl-muted" }, sf.ready
        ? `${(sf.cards || 0).toLocaleString()} cards indexed • Prices dated ${sf.price_date || "recent"}`
        : "Required for mana curves, 11-format legality, Commander brackets, and market prices."),
      el("div", { class: "dl-row" }, [
        el("button", {
          type: "button",
          class: "btn btn-primary btn-sm",
          disabled: sf.task?.state === "running",
          onclick: async () => {
            try {
              await api("/api/addons/scryfall", { method: "POST", json: { force: false } });
              toast("Started Scryfall card data update.");
              refreshStatus({ quiet: true });
            } catch (err) { toast(err.message, { error: true }); }
          },
        }, sf.ready ? "Refresh Card Data" : "Download Card Data"),
      ]),
      el("div", { id: "dl-sf-task-slot" }, taskBlock(sf.task)),
    ]);

    // 2. Forge Simulation Pack
    const forgeDirIn = el("input", {
      type: "text",
      value: settings.forge_dir || fg.forge_dir || "",
      placeholder: "C:\\Tools\\forge-decklab",
      oninput: () => { drawerDirty = true; },
    });
    const forgeJavaIn = el("input", {
      type: "text",
      value: settings.forge_java || fg.java || "",
      placeholder: "Auto-detected Java 21+ path",
      oninput: () => { drawerDirty = true; },
    });
    const advDetails = el("details", {
      open: detailsOpen,
      ontoggle: (e) => { detailsOpen = Boolean(e.target.open); },
    }, [
      el("summary", { class: "dl-muted", style: "cursor:pointer; margin-bottom:8px;" }, "Advanced: custom local Forge / Java paths"),
      el("div", { class: "dl-field" }, [el("label", {}, "Forge folder"), forgeDirIn]),
      el("div", { class: "dl-field" }, [el("label", {}, "Java 21+ executable"), forgeJavaIn]),
      el("button", {
        type: "button",
        class: "btn btn-sm",
        onclick: async () => {
          try {
            await api("/api/settings", { method: "PATCH", json: { forge_dir: forgeDirIn.value.trim(), forge_java: forgeJavaIn.value.trim() } });
            drawerDirty = false;
            toast("Saved Forge paths.");
            refreshStatus({ quiet: true });
          } catch (err) { toast(err.message, { error: true }); }
        },
      }, "Save Paths"),
    ]);
    const forgeCard = el("div", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Forge Simulation Pack"),
        el("span", { class: `dl-pill ${fg.ready ? "dl-pill-good" : "dl-pill-warn"}` }, fg.ready ? "Ready" : "Optional"),
      ]),
      el("p", { class: "dl-muted" }, fg.ready
        ? `Forge detected (${fg.workers || 2} workers • ${fg.has_prebuilt_simjar ? "prebuilt simjar ready" : fg.has_jdk ? "JDK available" : "JRE mode"})`
        : (fg.problem || "Install Deck Lab Forge, Java 21 JRE, and starter gauntlet decks in one click.")),
      el("div", { class: "dl-row", style: "margin-bottom:10px;" }, [
        el("button", {
          type: "button",
          class: "btn btn-primary btn-sm",
          disabled: fg.task?.state === "running",
          onclick: async () => {
            try {
              await api("/api/addons/forge", { method: "POST", json: {} });
              toast("Started Forge Pack installer in background.");
              refreshStatus({ quiet: true });
            } catch (err) { toast(err.message, { error: true }); }
          },
        }, fg.ready ? "Re-check / Build Starter Gauntlet" : "1-Click Install Forge Pack"),
      ]),
      advDetails,
      el("div", { id: "dl-fg-task-slot" }, taskBlock(fg.task)),
    ]);

    // 3. Local-only info
    const localCard = el("div", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Local-Only Storage"),
        el("span", { class: "dl-pill dl-pill-good" }, "127.0.0.1"),
      ]),
      el("p", { class: "dl-muted" }, "Runs strictly on this PC with no open LAN ports, no database server, and no cloud account."),
      el("p", { class: "dl-muted", style: "margin-bottom:0; font-size:0.78rem; word-break:break-all;" },
        `Data folder: ${status.data_dir || ""}`),
    ]);

    body.replaceChildren(scryfallCard, forgeCard, localCard);
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("addons-btn")?.addEventListener("click", openDrawer);
    document.getElementById("addons-close")?.addEventListener("click", closeDrawer);
    document.getElementById("drawer-backdrop")?.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !document.getElementById("addons-drawer")?.hidden) closeDrawer();
    });
  });
  window.addEventListener("decklab:open-addons", openDrawer);
  window.addEventListener("decklab:status", () => {
    if (!document.getElementById("addons-drawer")?.hidden) renderDrawer();
  });
})();
