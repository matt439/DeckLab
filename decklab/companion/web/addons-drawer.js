/* Setup & Add-ons Slide-Over Drawer: Scryfall card data and Forge Simulation Pack. */
"use strict";

(() => {
  const { el, api, toast, state, refreshStatus } = window.DeckLab;

  let drawerDirty = false;
  let detailsOpen = false;
  let lastFocus = null;

  function openDrawer() {
    lastFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    document.getElementById("drawer-backdrop").hidden = false;
    const drawer = document.getElementById("addons-drawer");
    drawer.hidden = false;
    document.documentElement.classList.add("dl-drawer-open");
    renderDrawer({ force: true });
    const closeBtn = document.getElementById("addons-close");
    if (closeBtn) closeBtn.focus();
    refreshStatus({ quiet: true });
  }

  function closeDrawer() {
    drawerDirty = false;
    document.getElementById("drawer-backdrop").hidden = true;
    document.getElementById("addons-drawer").hidden = true;
    document.documentElement.classList.remove("dl-drawer-open");
    if (lastFocus && lastFocus.isConnected) {
      try { lastFocus.focus(); } catch { /* ignore */ }
    }
    lastFocus = null;
  }

  function trapDrawerFocus(e) {
    if (e.key !== "Tab") return;
    const drawer = document.getElementById("addons-drawer");
    if (!drawer || drawer.hidden) return;
    const focusables = [...drawer.querySelectorAll('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])')]
      .filter((node) => node.offsetParent !== null);
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey && (document.activeElement === first || !drawer.contains(document.activeElement))) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (document.activeElement === last || !drawer.contains(document.activeElement))) {
      e.preventDefault();
      first.focus();
    }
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

  function updateDrawerInPlace() {
    const st = state.status?.addons || {};
    const sf = st.scryfall || {};
    const fg = st.forge || {};
    const sfSlot = document.getElementById("dl-sf-task-slot");
    const fgSlot = document.getElementById("dl-fg-task-slot");
    if (sfSlot) sfSlot.replaceChildren(...[taskBlock(sf.task)].filter(Boolean));
    if (fgSlot) fgSlot.replaceChildren(...[taskBlock(fg.task)].filter(Boolean));
    const sfPill = document.getElementById("dl-sf-pill");
    if (sfPill) {
      sfPill.className = `dl-pill ${sf.ready ? "dl-pill-good" : "dl-pill-warn"}`;
      sfPill.textContent = sf.ready ? "Ready" : "Not downloaded";
    }
    const fgPill = document.getElementById("dl-fg-pill");
    if (fgPill) {
      fgPill.className = `dl-pill ${fg.ready ? "dl-pill-good" : "dl-pill-warn"}`;
      fgPill.textContent = fg.ready ? "Ready" : "Optional";
    }
    const sfSummary = document.getElementById("dl-sf-summary");
    if (sfSummary) {
      sfSummary.textContent = sf.ready
        ? `${(sf.cards || 0).toLocaleString()} cards indexed • Prices dated ${sf.price_date || "recent"}`
        : "Required for mana curves, 11-format legality, Commander brackets, and market prices.";
    }
    const fgSummary = document.getElementById("dl-fg-summary");
    if (fgSummary) {
      fgSummary.textContent = fg.ready
        ? `Forge detected (${fg.workers || 2} workers • ${fg.has_prebuilt_simjar ? "prebuilt simjar ready" : fg.has_jdk ? "JDK available" : "JRE mode"})`
        : (fg.problem || "Install Deck Lab Forge, Java 21 JRE, and starter gauntlet decks in one click.");
    }
    const sfBtn = document.getElementById("dl-sf-action-btn");
    if (sfBtn) {
      sfBtn.disabled = sf.task?.state === "running";
      sfBtn.textContent = sf.ready ? "Refresh Card Data" : "Download Card Data";
    }
    const fgBtn = document.getElementById("dl-fg-action-btn");
    if (fgBtn) {
      fgBtn.disabled = fg.task?.state === "running";
      fgBtn.textContent = fg.ready ? "Re-check / Build Starter Gauntlet" : "1-Click Install Forge Pack";
    }
  }

  function renderDrawer({ force = false } = {}) {
    const body = document.getElementById("addons-drawer-body");
    if (!body) return;
    if (!force && document.getElementById("dl-sf-task-slot")) {
      updateDrawerInPlace();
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
        el("span", { id: "dl-sf-pill", class: `dl-pill ${sf.ready ? "dl-pill-good" : "dl-pill-warn"}` }, sf.ready ? "Ready" : "Not downloaded"),
      ]),
      el("p", { id: "dl-sf-summary", class: "dl-muted" }, sf.ready
        ? `${(sf.cards || 0).toLocaleString()} cards indexed • Prices dated ${sf.price_date || "recent"}`
        : "Required for mana curves, 11-format legality, Commander brackets, and market prices."),
      el("div", { class: "dl-row" }, [
        el("button", {
          id: "dl-sf-action-btn",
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
        el("span", { id: "dl-fg-pill", class: `dl-pill ${fg.ready ? "dl-pill-good" : "dl-pill-warn"}` }, fg.ready ? "Ready" : "Optional"),
      ]),
      el("p", { id: "dl-fg-summary", class: "dl-muted" }, fg.ready
        ? `Forge detected (${fg.workers || 2} workers • ${fg.has_prebuilt_simjar ? "prebuilt simjar ready" : fg.has_jdk ? "JDK available" : "JRE mode"})`
        : (fg.problem || "Install Deck Lab Forge, Java 21 JRE, and starter gauntlet decks in one click.")),
      el("div", { class: "dl-row", style: "margin-bottom:10px;" }, [
        el("button", {
          id: "dl-fg-action-btn",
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
      else trapDrawerFocus(e);
    });
  });
  window.addEventListener("decklab:open-addons", openDrawer);
  window.addEventListener("decklab:status", () => {
    if (!document.getElementById("addons-drawer")?.hidden) renderDrawer();
  });
})();
