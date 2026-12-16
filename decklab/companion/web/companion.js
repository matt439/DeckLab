/* Deck Lab companion shell: state, API helpers, theme, mana symbols, printing picker, and routing. */
"use strict";

// Helpers expected by /shared/symbols.js when loaded after companion.js.
function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "dataset") Object.assign(node.dataset, value);
    else if (key.startsWith("on") && typeof value === "function") node[key] = value;
    else if (value === true) node.setAttribute(key, "");
    else node.setAttribute(key, String(value));
  }
  const list = Array.isArray(children) ? children : [children];
  for (const child of list.flat(Infinity)) {
    if (child == null || child === false) continue;
    node.appendChild(typeof child === "string" || typeof child === "number"
      ? document.createTextNode(String(child))
      : child);
  }
  return node;
}

function symbolWords(sym) {
  const map = { W: "white", U: "blue", B: "black", R: "red", G: "green", C: "colorless" };
  const s = String(sym || "").toUpperCase();
  if (map[s]) return map[s];
  if (/^\d+$/.test(s)) return `${s} generic`;
  return s;
}

function pip(symbol, small = false) {
  const raw = String(symbol || "").toUpperCase();
  const cls = ["dl-pip", /^[WUBRGC]$/.test(raw) ? `dl-pip-${raw}` : "", small ? "sym-small" : ""].filter(Boolean).join(" ");
  return el("span", { class: cls, "aria-hidden": "true" }, raw);
}

window.DeckLab = (() => {
  const CURRENCY_SYMBOLS = { USD: "$", EUR: "€", GBP: "£", AUD: "A$", CAD: "C$" };
  const state = {
    tab: "decks",
    status: null,
    currency: "USD",
    theme: "system",
    pollTimer: null,
  };

  function applyTheme(choice) {
    state.theme = choice || "system";
    const resolved = state.theme === "system"
      ? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")
      : state.theme;
    document.documentElement.dataset.theme = resolved;
    const icon = document.getElementById("theme-icon");
    if (icon) icon.textContent = resolved === "dark" ? "☾" : "☀";
  }

  function toast(message, { error = false } = {}) {
    const region = document.getElementById("toast-region");
    if (!region) return;
    const node = el("div", { class: `dl-toast${error ? " is-err" : ""}` }, message);
    region.appendChild(node);
    setTimeout(() => node.remove(), error ? 5000 : 3200);
  }

  async function api(path, opts = {}) {
    const init = { method: opts.method || "GET", headers: { ...(opts.headers || {}) } };
    if (opts.json !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(opts.json);
    } else if (opts.body !== undefined) {
      init.body = opts.body;
    }
    const res = await fetch(path, init);
    const ct = res.headers.get("Content-Type") || "";
    const data = ct.includes("application/json") ? await res.json() : await res.text();
    if (!res.ok) {
      const msg = (data && data.error) ? data.error : `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return data;
  }

  function formatMoney(amount, code = state.currency) {
    if (amount == null || Number.isNaN(Number(amount))) return "—";
    const sym = CURRENCY_SYMBOLS[code] || `${code} `;
    return `${sym}${Number(amount).toFixed(2)}`;
  }

  function manaCostNode(cost) {
    const wrap = el("span", { class: "dl-mana-cost" });
    if (!cost) return wrap;
    if (typeof window.renderSymbols === "function") {
      for (const part of window.renderSymbols(cost, { small: true })) {
        wrap.appendChild(typeof part === "string" ? document.createTextNode(part) : part);
      }
    } else {
      wrap.textContent = cost;
    }
    return wrap;
  }

  function setDot(id, { ready, busy, error, title }) {
    const node = document.getElementById(id);
    if (!node) return;
    node.className = "dl-dot" + (busy ? " is-busy" : ready ? " is-ready" : error ? " is-err" : "");
    if (title) node.title = title;
  }

  function updateHeaderAndBanner(status) {
    if (!status) return;
    state.status = status;
    const settings = status.settings || {};
    state.currency = settings.currency || "USD";
    const curSel = document.getElementById("currency-select");
    if (curSel && curSel.value !== state.currency) curSel.value = state.currency;
    applyTheme(settings.theme || "system");

    const addons = status.addons || {};
    const sf = addons.scryfall || {};
    const fg = addons.forge || {};
    const sc = addons.scanner || {};
    const sfTask = sf.task || {};
    const fgTask = fg.task || {};
    const scTask = sc.task || {};

    setDot("dot-scryfall", {
      ready: sf.ready,
      busy: sfTask.state === "running",
      error: sfTask.state === "error",
      title: sf.ready ? `Scryfall ready (${sf.cards.toLocaleString()} cards)` : "Scryfall card data not downloaded",
    });
    setDot("dot-forge", {
      ready: fg.ready,
      busy: fgTask.state === "running",
      error: fgTask.state === "error",
      title: fg.ready ? "Forge simulation engine ready" : (fg.problem || "Forge Pack not installed"),
    });
    setDot("dot-scanner", {
      ready: sc.ready,
      busy: scTask.state === "running",
      error: scTask.state === "error",
      title: sc.ready ? "Precision Scanner ready" : "Scanner models / OCR not configured",
    });

    const banner = document.getElementById("scryfall-banner");
    const progWrap = document.getElementById("banner-progress");
    const progFill = document.getElementById("banner-progress-fill");
    const progPct = document.getElementById("banner-progress-pct");
    const btn = document.getElementById("banner-download-btn");
    const title = document.getElementById("banner-title");
    const msg = document.getElementById("banner-msg");

    if (banner) {
      const running = sfTask.state === "running";
      const show = !sf.ready || running;
      banner.hidden = !show;
      if (show) {
        if (running) {
          title.textContent = "Downloading Scryfall card data…";
          msg.textContent = sfTask.message || "Working in the background; you can keep using Deck Lab.";
          progWrap.hidden = false;
          progFill.style.width = `${sfTask.pct || 5}%`;
          progPct.textContent = `${sfTask.pct || 5}%`;
          btn.hidden = true;
        } else {
          title.textContent = sfTask.state === "error"
            ? "Scryfall card data download failed"
            : "Scryfall card data needed for full analysis & scanning";
          msg.textContent = sfTask.error || "Download the local card index once to unlock curves, legality, prices, and scanning.";
          progWrap.hidden = true;
          btn.hidden = false;
        }
      }
    }

    const anyBusy = [sfTask, fgTask, scTask].some((t) => t.state === "running");
    if (anyBusy && !state.pollTimer) {
      state.pollTimer = setInterval(() => refreshStatus({ quiet: true }), 1800);
    } else if (!anyBusy && state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  async function refreshStatus({ quiet = false } = {}) {
    try {
      const data = await api("/api/status");
      const wasReady = Boolean(state.status?.addons?.scryfall?.ready);
      updateHeaderAndBanner(data);
      if (!wasReady && data.addons?.scryfall?.ready) {
        window.dispatchEvent(new CustomEvent("decklab:cards-ready"));
      }
      window.dispatchEvent(new CustomEvent("decklab:status", { detail: data }));
      return data;
    } catch (err) {
      if (!quiet) toast(err.message, { error: true });
      return null;
    }
  }

  function switchTab(tab, { pushHash = true } = {}) {
    state.tab = tab === "scanner" ? "scanner" : "decks";
    for (const btn of document.querySelectorAll(".dl-nav-tab")) {
      const active = btn.dataset.tab === state.tab;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-current", active ? "page" : "false");
    }
    document.getElementById("view-decks").hidden = state.tab !== "decks";
    document.getElementById("view-scanner").hidden = state.tab !== "scanner";
    if (pushHash) {
      const target = `#${state.tab}`;
      if (window.location.hash !== target) history.replaceState(null, "", target);
    }
    window.dispatchEvent(new CustomEvent("decklab:tab", { detail: { tab: state.tab } }));
  }

  async function openPrintingPicker(cardName, onPick, { candidates = [] } = {}) {
    const dialog = document.getElementById("printing-modal");
    const titleEl = document.getElementById("printing-modal-title");
    const body = document.getElementById("printing-modal-body");
    titleEl.textContent = `Choose Printing — ${cardName}`;
    body.replaceChildren(el("p", { class: "dl-muted" }, "Loading printings…"));
    dialog.showModal();

    let allPrintings = [];
    try {
      const data = await api(`/api/cards/printings?name=${encodeURIComponent(cardName)}`);
      allPrintings = data.printings || [];
    } catch (err) {
      if (!candidates.length) {
        body.replaceChildren(el("div", { class: "dl-notice dl-notice-crit" }, err.message));
        return;
      }
    }

    const filterInput = el("input", {
      type: "search",
      placeholder: "Filter by set code, set name, or collector #…",
      style: "width:100%; margin-bottom:12px;",
    });
    const listWrap = el("div", { class: "dl-table-wrap" });

    function renderRows(query) {
      const q = (query || "").trim().toLowerCase();
      const source = allPrintings.length ? allPrintings : candidates;
      const filtered = source.filter((p) => {
        if (!q) return true;
        return [p.set || p.set_code, p.set_name, p.collector_number, p.released_at]
          .some((v) => String(v || "").toLowerCase().includes(q));
      });
      const tbody = el("tbody", {}, filtered.slice(0, 80).map((p) => {
        const sc = String(p.set || p.set_code || "").toUpperCase();
        const cn = String(p.collector_number || "");
        const price = p.usd != null ? formatMoney(p.usd, "USD") : "—";
        return el("tr", {}, [
          el("td", {}, el("strong", {}, `${sc} #${cn}`)),
          el("td", {}, p.set_name || ""),
          el("td", { class: "num" }, p.released_at || ""),
          el("td", {}, (p.finishes || ["nonfoil"]).join(", ")),
          el("td", { class: "dl-num-col" }, price),
          el("td", {}, el("button", {
            type: "button",
            class: "btn btn-sm btn-primary",
            onclick: () => {
              dialog.close();
              onPick({
                name: p.name || cardName,
                set_code: sc.toLowerCase(),
                set_name: p.set_name || "",
                collector_number: cn,
                scryfall_id: p.scryfall_id || "",
                finishes: p.finishes || ["nonfoil", "foil"],
              });
            },
          }, "Select")),
        ]);
      }));
      listWrap.replaceChildren(el("table", { class: "dl-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", {}, "Set & #"),
          el("th", {}, "Edition"),
          el("th", {}, "Released"),
          el("th", {}, "Finishes"),
          el("th", { class: "dl-num-col" }, "USD"),
          el("th", {}, ""),
        ])),
        tbody,
      ]));
    }

    filterInput.addEventListener("input", () => renderRows(filterInput.value));
    renderRows("");
    body.replaceChildren(filterInput, listWrap);
  }

  function bindGlobalEvents() {
    for (const btn of document.querySelectorAll(".dl-nav-tab")) {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    }

    const curSel = document.getElementById("currency-select");
    if (curSel) {
      curSel.addEventListener("change", async () => {
        try {
          await api("/api/settings", { method: "PATCH", json: { currency: curSel.value } });
          state.currency = curSel.value;
          window.dispatchEvent(new CustomEvent("decklab:currency", { detail: { currency: state.currency } }));
          toast(`Currency set to ${state.currency}`);
        } catch (err) {
          toast(err.message, { error: true });
        }
      });
    }

    const themeBtn = document.getElementById("theme-toggle");
    if (themeBtn) {
      themeBtn.addEventListener("click", async () => {
        const cur = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        applyTheme(cur);
        try {
          await api("/api/settings", { method: "PATCH", json: { theme: cur } });
        } catch {
          // keep local visual preference even if offline
        }
      });
    }

    const dlBtn = document.getElementById("banner-download-btn");
    if (dlBtn) {
      dlBtn.addEventListener("click", async () => {
        try {
          await api("/api/addons/scryfall", { method: "POST", json: {} });
          toast("Started downloading Scryfall card data in background.");
          refreshStatus({ quiet: true });
        } catch (err) {
          toast(err.message, { error: true });
        }
      });
    }

    for (const closeBtn of document.querySelectorAll("[data-close-dialog]")) {
      closeBtn.addEventListener("click", () => {
        const d = document.getElementById(closeBtn.dataset.closeDialog);
        if (d) d.close();
      });
    }

    function applyHash() {
      const h = (window.location.hash || "").toLowerCase();
      if (h.startsWith("#scanner")) {
        switchTab("scanner", { pushHash: false });
        if (h === "#scanner-qr") {
          window.dispatchEvent(new CustomEvent("decklab:open-qr"));
        }
      } else {
        switchTab("decks", { pushHash: false });
      }
    }

    window.addEventListener("hashchange", applyHash);
    applyHash();
  }

  document.addEventListener("DOMContentLoaded", async () => {
    applyTheme("system");
    bindGlobalEvents();
    await refreshStatus({ quiet: true });
    window.dispatchEvent(new CustomEvent("decklab:ready"));
  });

  return {
    el,
    api,
    toast,
    state,
    formatMoney,
    manaCostNode,
    refreshStatus,
    switchTab,
    openPrintingPicker,
  };
})();
