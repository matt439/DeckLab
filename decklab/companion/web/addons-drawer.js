/* Setup & Add-ons Slide-Over Drawer: Scryfall data, Forge Pack, Scanner Models, Set-Model ZIP, LAN & Local TLS. */
"use strict";

(() => {
  const { el, api, toast, state, refreshStatus } = window.DeckLab;

  function openDrawer() {
    document.getElementById("drawer-backdrop").hidden = false;
    document.getElementById("addons-drawer").hidden = false;
    renderDrawer();
    refreshStatus({ quiet: true });
  }

  function closeDrawer() {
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

  function renderDrawer() {
    const body = document.getElementById("addons-drawer-body");
    if (!body) return;
    const status = state.status;
    if (!status) {
      body.replaceChildren(el("p", { class: "dl-muted" }, "Loading status…"));
      return;
    }

    const addons = status.addons || {};
    const sf = addons.scryfall || {};
    const fg = addons.forge || {};
    const sc = addons.scanner || {};
    const settings = status.settings || {};
    const lan = status.lan || {};

    // 1. Scryfall Card Data
    const scryfallCard = el("div", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Scryfall Card Data"),
        el("span", { class: `dl-pill ${sf.ready ? "dl-pill-good" : "dl-pill-warn"}` }, sf.ready ? "Ready" : "Not downloaded"),
      ]),
      el("p", { class: "dl-muted" }, sf.ready
        ? `${(sf.cards || 0).toLocaleString()} cards indexed • Prices dated ${sf.price_date || "recent"}`
        : "Required for mana curves, format legality, market prices, and card scanning."),
      el("div", { class: "dl-row" }, [
        el("button", {
          type: "button",
          class: "btn btn-primary btn-sm",
          disabled: sf.task?.state === "running",
          onclick: async () => {
            await api("/api/addons/scryfall", { method: "POST", json: { force: false } });
            toast("Started Scryfall card data update.");
            refreshStatus({ quiet: true });
          },
        }, sf.ready ? "Refresh Card Data" : "Download Card Data"),
      ]),
      taskBlock(sf.task),
    ]);

    // 2. Forge Simulation Pack
    const forgeDirIn = el("input", { type: "text", value: settings.forge_dir || fg.forge_dir || "", placeholder: "C:\\Tools\\forge-decklab" });
    const forgeJavaIn = el("input", { type: "text", value: settings.forge_java || fg.java || "", placeholder: "Auto-detected Java 21+ path" });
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
            await api("/api/addons/forge", { method: "POST", json: {} });
            toast("Started Forge Pack installer in background.");
            refreshStatus({ quiet: true });
          },
        }, fg.ready ? "Re-check / Build Starter Gauntlet" : "1-Click Install Forge Pack"),
      ]),
      el("details", {}, [
        el("summary", { class: "dl-muted", style: "cursor:pointer; margin-bottom:8px;" }, "Advanced: custom local Forge / Java paths"),
        el("div", { class: "dl-field" }, [el("label", {}, "Forge folder"), forgeDirIn]),
        el("div", { class: "dl-field" }, [el("label", {}, "Java 21+ executable"), forgeJavaIn]),
        el("button", {
          type: "button",
          class: "btn btn-sm",
          onclick: async () => {
            await api("/api/settings", { method: "PATCH", json: { forge_dir: forgeDirIn.value.trim(), forge_java: forgeJavaIn.value.trim() } });
            toast("Saved Forge paths.");
            refreshStatus({ quiet: true });
          },
        }, "Save Paths"),
      ]),
      taskBlock(fg.task),
    ]);

    // 3. Precision Scanner Pack + Set-Models ZIP
    const setZipFile = el("input", {
      type: "file",
      accept: ".zip",
      hidden: true,
      onchange: async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        const form = new FormData();
        form.append("file", file, file.name);
        try {
          await api("/api/addons/set-model", { method: "POST", body: form });
          toast("Installed set-code & symbol model bundle.");
          refreshStatus({ quiet: true });
        } catch (err) { toast(err.message, { error: true }); }
      },
    });
    const scannerCard = el("div", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Precision Scanner Models"),
        el("span", { class: `dl-pill ${sc.ready ? "dl-pill-good" : "dl-pill-warn"}` }, sc.ready ? "Ready" : "Setup"),
      ]),
      el("p", { class: "dl-muted" },
        `OCR: ${sc.ocr?.available ? sc.ocr.engine : "unavailable"} • ` +
        `Artwork ML: ${sc.artwork_model ? "installed" : "not installed"} • ` +
        `Collector OCR: ${sc.collector_model ? "installed" : "not installed"} • ` +
        `Set bundle: ${sc.set_model_installed ? "installed" : "not installed"}`),
      el("div", { class: "dl-row" }, [
        el("button", {
          type: "button",
          class: "btn btn-primary btn-sm",
          disabled: sc.task?.state === "running",
          onclick: async () => {
            await api("/api/addons/scanner", { method: "POST", json: {} });
            toast("Downloading artwork & collector models…");
            refreshStatus({ quiet: true });
          },
        }, "1-Click Install Scanner Models"),
        setZipFile,
        el("button", {
          type: "button",
          class: "btn btn-sm",
          onclick: () => setZipFile.click(),
        }, "Install set-models ZIP…"),
      ]),
      taskBlock(sc.task),
    ]);

    // 4. Phone on Wi-Fi (LAN & Local HTTPS)
    const lanChk = el("input", {
      type: "checkbox",
      checked: Boolean(settings.lan_enabled),
      onchange: async () => {
        await api("/api/settings", { method: "PATCH", json: { lan_enabled: lanChk.checked } });
        toast(lanChk.checked ? "LAN Phone Mode enabled (binding 0.0.0.0)." : "LAN Phone Mode disabled (localhost only).");
        setTimeout(() => refreshStatus({ quiet: true }), 400);
      },
    });
    const tlsChk = el("input", {
      type: "checkbox",
      checked: Boolean(settings.tls_enabled),
      disabled: !lan.tls?.ready,
      onchange: async () => {
        await api("/api/settings", { method: "PATCH", json: { tls_enabled: tlsChk.checked } });
        toast(tlsChk.checked ? "Local HTTPS enabled. Open the HTTPS URL on your phone." : "Local HTTPS disabled.");
        setTimeout(() => refreshStatus({ quiet: true }), 400);
      },
    });

    const lanCard = el("div", { class: "dl-panel" }, [
      el("div", { class: "dl-panel-head" }, [
        el("h3", {}, "Phone on Wi-Fi (LAN & HTTPS)"),
        el("span", { class: `dl-pill ${settings.lan_enabled ? "dl-pill-good" : ""}` }, settings.lan_enabled ? "LAN On" : "Localhost Only"),
      ]),
      el("label", { class: "dl-row", style: "cursor:pointer; margin-bottom:8px;" }, [
        lanChk,
        el("span", {}, `Allow phones on Wi-Fi (${lan.lan_ip || "LAN"}:${lan.port || 8644})`),
      ]),
      el("label", { class: "dl-row", style: "cursor:pointer; margin-bottom:10px;" }, [
        tlsChk,
        el("span", {}, "Use local self-signed HTTPS (enables live phone browser viewfinder)"),
      ]),
      el("button", {
        type: "button",
        class: "btn btn-sm",
        onclick: async () => {
          try {
            const res = await api("/api/tls/generate", { method: "POST", json: {} });
            toast(res.ok ? `Generated self-signed cert via ${res.tool}.` : res.error, { error: !res.ok });
            await refreshStatus({ quiet: true });
          } catch (err) { toast(err.message, { error: true }); }
        },
      }, lan.tls?.ready ? "Regenerate Self-Signed Cert" : "Generate Self-Signed Cert"),
      el("p", { class: "dl-muted", style: "margin-top:8px; margin-bottom:0; font-size:0.78rem;" },
        `Data folder: ${status.data_dir || ""}`),
    ]);

    body.replaceChildren(scryfallCard, forgeCard, scannerCard, lanCard);
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("addons-btn")?.addEventListener("click", openDrawer);
    document.getElementById("addons-close")?.addEventListener("click", closeDrawer);
    document.getElementById("drawer-backdrop")?.addEventListener("click", closeDrawer);
  });
  window.addEventListener("decklab:open-addons", openDrawer);
  window.addEventListener("decklab:status", () => {
    if (!document.getElementById("addons-drawer")?.hidden) renderDrawer();
  });
})();
