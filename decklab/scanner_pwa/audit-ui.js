/* Deck Lab Scanner — ManaBox Collection & Deck Audit UI Controller.
 * Mobile-first one-handed iPhone Safari workflow: CSV import, container dashboard,
 * cross-container move awareness, live-camera tray formatting, and smart Binder/Deck sync. */

import {
  parseManaboxCollectionCsv, createAuditState, getContainerExpectedTotal,
  recordAuditScan, undoAuditScan, updateAuditScanEntry, markMissingAsFound,
  resetContainerAudit, toggleFixChecked, setAuditSkipBasics,
  reconcileContainer, reconcileAll, exportReconciledBinderCsv, exportExtrasCsv,
  exportReconciledDeckTxt, buildFixChecklist, formatFixChecklistText,
  serializeAuditState, deserializeAuditState,
} from "./audit-engine.js";

export const AUDIT_STORAGE_KEY = "decklab-scanner-pwa-audit-v1";
export const AUDIT_VIEW_KEY = "decklab-scanner-pwa-audit-view-v1";

const FINISH_CYCLE = ["nonfoil", "foil", "etched"];
const KIND_META = {
  mismatch: ["Mismatch", "pill-warn"],
  moved: ["Moved", "pill-warn"],
  missing: ["Missing", "pill-crit"],
  extra: ["Extra", "pill-accent"],
};

export function displayFinish(finish) {
  const key = String(finish || "").trim().toLowerCase();
  return key === "foil" ? "foil" : key === "etched" ? "etched" : "normal";
}

export function formatPrintingLine(card) {
  if (!card) return "";
  const set = String(card.set || card.set_code || "").trim().toUpperCase();
  const num = String(card.collector_number || "").trim();
  return `${set}${num ? ` #${num}` : ""} · ${displayFinish(card.finish)}`.trim();
}

export function safeFileSlug(name) {
  const slug = String(name || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return slug || "container";
}

/** Map an audit scan entry to its live-camera obsidian tray status, label, and subtitle. */
export function formatAuditTrayOutcome(entry, sourceLabel = "") {
  const m = /^Live card (\d+)$/.exec(sourceLabel || "");
  const numTag = m ? `#${m[1]}` : (sourceLabel || "");
  const printing = formatPrintingLine(entry);
  const detail = String(entry?.detail || "").trim();
  const status = entry?.status || "unlisted";
  if (status === "matched") {
    return { status: "added", stateLabel: `✓ Matched ${numTag}`.trim(), detailText: printing };
  }
  if (status === "printing_mismatch") {
    return { status: "review", stateLabel: `~ Printing differs ${numTag}`.trim(), detailText: detail || printing };
  }
  if (status === "moved") {
    return { status: "review", stateLabel: `⇄ Moved ${numTag}`.trim(), detailText: detail || printing };
  }
  return { status: "review", stateLabel: `+ Extra ${numTag}`.trim(), detailText: detail || printing };
}

/** Pick the primary and secondary CTA buttons for a container card on the dashboard. */
export function containerCtaSpec(rec) {
  const counted = Number(rec?.countedTotal || 0);
  const expected = Number(rec?.expectedTotal || 0);
  if (counted === 0) {
    return { primaryLabel: "Start Audit", primaryAction: "scan", secondaryLabel: "View", secondaryAction: "review" };
  }
  if (expected > 0 && counted < expected) {
    return { primaryLabel: "Resume", primaryAction: "scan", secondaryLabel: "Review & Sync", secondaryAction: "review" };
  }
  return { primaryLabel: "Review & Sync", primaryAction: "review", secondaryLabel: "Scan more", secondaryAction: "scan" };
}

function defaultDiffTab(rec) {
  if (rec.mismatches.length > 0) return "mismatches";
  if (rec.missing.length > 0) return "missing";
  if (rec.extras.length > 0) return "extras";
  return "matched";
}

function h(tag, props = null, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = String(v);
    else if (k === "checked") node.checked = Boolean(v);
    else if (k === "disabled") node.disabled = Boolean(v);
    else if (k === "hidden") node.hidden = Boolean(v);
    else if (k === "value") node.value = String(v);
    else if (k === "open") node.open = Boolean(v);
    else if (k === "style") node.style.cssText = String(v);
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false || child === "") continue;
    node.append(typeof child === "object" ? child : String(child));
  }
  return node;
}

function btn(text, cls, onclick, extra = null) {
  return h("button", { type: "button", class: cls, text, onclick, ...(extra || {}) });
}

function pctWidth(counted, expected) {
  if (expected <= 0) return counted > 0 ? "100%" : "0%";
  return `${Math.min(100, Math.round((counted / expected) * 100))}%`;
}

function progressTone(rec) {
  if (rec.countedTotal <= 0) return "";
  if (rec.clean) return "is-good";
  if (rec.countedTotal > rec.expectedTotal || rec.mismatches.length > 0 || rec.extras.length > 0) return "is-warn";
  return "";
}

function progressTrack(counted, expected, tone = "") {
  return h("div", { class: "progress-track", "aria-hidden": "true" },
    h("div", { class: `progress-fill ${tone}`.trim(), style: `width:${pctWidth(counted, expected)}` }),
  );
}

function typePillFor(type) {
  return h("span", {
    class: `pill ${type === "deck" ? "pill-accent" : "pill-muted"}`,
    text: type === "deck" ? "Deck" : "Binder",
  });
}

function statusPillFor(rec) {
  if (rec.countedTotal === 0) return h("span", { class: "pill pill-muted", text: "Not started" });
  if (rec.clean) return h("span", { class: "pill pill-good", text: "Clean ✓" });
  return h("span", { class: "pill pill-warn", text: `${rec.fixCount} fix${rec.fixCount === 1 ? "" : "es"}` });
}

function todayStamp() {
  return new Date().toISOString().slice(0, 10);
}

/** Build the Audit UI controller bound to #audit-root and app.js callbacks. */
export function createAuditController({
  root, onStartLiveAudit, onScanPhotos, onStateChange, showToast, shareOrDownloadFile, copyText,
}) {
  let auditState = null;
  let activeContainerId = null;
  let activeTab = "mismatches";
  let diffLimit = 100;
  let filterText = "";
  let importError = "";
  let photoNote = "";
  let storageWarned = false;
  let stateRev = 0;
  let cachedSummaryRev = -1;
  let cachedSummary = null;

  function getAllReconciled() {
    if (cachedSummaryRev !== stateRev || !cachedSummary) {
      cachedSummary = auditState ? reconcileAll(auditState) : null;
      cachedSummaryRev = stateRev;
    }
    return cachedSummary;
  }

  function loadPersisted() {
    try {
      const raw = localStorage.getItem(AUDIT_STORAGE_KEY);
      auditState = raw ? deserializeAuditState(raw) : null;
      if (raw && !auditState) showToast?.("Saved audit data was unreadable and has been reset.");
    } catch (_) { auditState = null; }
    try {
      const savedView = localStorage.getItem(AUDIT_VIEW_KEY);
      if (savedView && auditState?.containers?.[savedView]) {
        activeContainerId = savedView;
        activeTab = defaultDiffTab(reconcileContainer(auditState, savedView));
      }
    } catch (_) { activeContainerId = null; }
  }

  function persistState({ replacingCollection = false } = {}) {
    try {
      if (auditState) localStorage.setItem(AUDIT_STORAGE_KEY, serializeAuditState(auditState));
      else localStorage.removeItem(AUDIT_STORAGE_KEY);
      storageWarned = false;
    } catch (_) {
      if (replacingCollection) {
        try { localStorage.removeItem(AUDIT_STORAGE_KEY); } catch (_2) { /* ignore */ }
      }
      if (!storageWarned) {
        storageWarned = true;
        showToast?.("Could not save audit progress to browser storage (quota exceeded).");
      }
    }
  }

  function persistView() {
    try {
      if (activeContainerId) localStorage.setItem(AUDIT_VIEW_KEY, activeContainerId);
      else localStorage.removeItem(AUDIT_VIEW_KEY);
    } catch (_) { /* ignore */ }
  }

  function notifyAndRender() {
    stateRev++;
    render();
    onStateChange?.();
  }

  function makeCsvPickerLabel(labelText, btnClass, replaceConfirm) {
    const input = h("input", { type: "file", accept: ".csv,text/csv", hidden: true });
    input.addEventListener("change", () => {
      const file = input.files?.[0];
      input.value = "";
      if (file) handleCsvFile(file, replaceConfirm);
    });
    return h("label", { class: `${btnClass} file-btn` }, labelText, input);
  }

  async function handleCsvFile(file, confirmReplace = false) {
    try {
      const text = await file.text();
      const parsed = parseManaboxCollectionCsv(text);
      if (!parsed.containers.length || !parsed.totalCopies) {
        importError = parsed.warnings?.[0] || "No cards found in that CSV file.";
        showToast?.(importError);
        render();
        return;
      }
      if (confirmReplace && auditState) {
        const current = reconcileAll(auditState);
        if (current.totalCounted > 0 && typeof window.confirm === "function") {
          if (!window.confirm("Replace current audit progress with this new ManaBox CSV?")) return;
        }
      }
      importError = "";
      filterText = "";
      photoNote = "";
      auditState = createAuditState(parsed, { fileName: file.name || "ManaBox_Collection.csv" });
      activeContainerId = null;
      diffLimit = 100;
      stateRev++;
      persistState({ replacingCollection: true });
      persistView();
      const warnCount = parsed.warnings?.length || 0;
      const warnSuffix = warnCount ? ` (${warnCount} skipped row${warnCount === 1 ? "" : "s"})` : "";
      const n = parsed.containers.length;
      showToast?.(`Loaded ${parsed.totalCopies.toLocaleString()} cards across ${n} container${n === 1 ? "" : "s"}${warnSuffix}`);
      notifyAndRender();
    } catch (err) {
      importError = `Could not read CSV: ${err?.message || err}`;
      showToast?.(importError);
      render();
    }
  }

  function openReview(containerId) {
    if (!auditState?.containers?.[containerId]) return;
    const switched = activeContainerId !== containerId;
    activeContainerId = containerId;
    if (switched) {
      diffLimit = 100;
      activeTab = defaultDiffTab(reconcileContainer(auditState, containerId));
    }
    photoNote = "";
    persistView();
    notifyAndRender();
  }

  function openDashboard() {
    activeContainerId = null;
    photoNote = "";
    persistView();
    notifyAndRender();
  }

  // --- Empty Setup View ---

  function renderImportView() {
    const dropCard = h("section", { class: "card audit-import-card", "aria-label": "Import ManaBox CSV" },
      h("h2", { text: "Audit Your ManaBox Collection" }),
      h("p", {
        class: "audit-hint",
        text: "In ManaBox: Collection → … → Export CSV (exports all binders & built decks at once)",
      }),
      makeCsvPickerLabel("Import ManaBox CSV", "btn btn-primary audit-import-cta", false),
      importError ? h("p", { class: "pill pill-crit", role: "alert", text: importError }) : null,
      h("ul", { class: "audit-how" },
        h("li", { text: "1. Pick a built deck or binder and auto-scan its cards." }),
        h("li", { text: "2. Spot wrong printings, finishes, missing & moved cards live." }),
        h("li", { text: "3. Share replacement CSV (binders) or tick off deck fixes." }),
      ),
    );
    dropCard.addEventListener("dragover", (e) => { e.preventDefault(); dropCard.classList.add("drag-over"); });
    dropCard.addEventListener("dragleave", () => dropCard.classList.remove("drag-over"));
    dropCard.addEventListener("drop", (e) => {
      e.preventDefault();
      dropCard.classList.remove("drag-over");
      const file = e.dataTransfer?.files?.[0];
      if (file) handleCsvFile(file, false);
    });
    return h("div", { class: "audit-stack" }, dropCard);
  }

  // --- Dashboard View ---

  function renderMovedBanner(moved) {
    if (!moved?.length) return null;
    const totalMoved = moved.reduce((acc, m) => acc + (m.count || 1), 0);
    const title = `⇄ ${totalMoved} card${totalMoved === 1 ? "" : "s"} moved between containers`;
    const list = h("ul", { class: "audit-moved-list" },
      ...moved.map((m) => {
        const qtyStr = (m.count || 1) > 1 ? ` ×${m.count}` : "";
        return h("li", {
          text: `${m.name}${qtyStr} (${formatPrintingLine(m)}) — Listed in ${m.fromContainer} → Found in ${m.toContainer}`,
        });
      }),
    );
    return h("details", { class: "audit-moved-banner", open: moved.length <= 4 },
      h("summary", {}, h("span", { text: title }), h("span", { class: "mono-sm", text: `${moved.length} item${moved.length === 1 ? "" : "s"}` })),
      list,
    );
  }

  function renderContainerCard(rec) {
    const id = rec.containerId;
    const cta = containerCtaSpec(rec);
    const over = rec.countedTotal > rec.expectedTotal ? ` (+${rec.countedTotal - rec.expectedTotal})` : "";
    const runAction = (action) => (action === "scan" ? onStartLiveAudit?.(id) : openReview(id));
    return h("article", { class: "card audit-container-card", "data-container-id": id },
      h("div", { class: "audit-row-between" }, typePillFor(rec.type), statusPillFor(rec)),
      h("h3", { class: "audit-container-name", text: rec.name }),
      h("div", { class: "audit-prog-row" },
        progressTrack(rec.countedTotal, rec.expectedTotal, progressTone(rec)),
        h("span", { class: "mono-sm muted", text: `${rec.countedTotal} / ${rec.expectedTotal}${over}` }),
      ),
      h("div", { class: "audit-actions-row" },
        btn(cta.primaryLabel, "btn btn-primary btn-sm", () => runAction(cta.primaryAction)),
        btn(cta.secondaryLabel, "btn btn-sm btn-ghost", () => runAction(cta.secondaryAction)),
      ),
    );
  }

  function renderDashboardView() {
    const summary = getAllReconciled();
    const skipInput = h("input", { type: "checkbox", checked: Boolean(auditState.skipBasics) });
    skipInput.addEventListener("change", () => {
      auditState = setAuditSkipBasics(auditState, skipInput.checked);
      persistState();
      notifyAndRender();
    });

    const listWrap = h("div", { class: "audit-container-list-wrap" });
    const renderFilteredList = () => {
      const query = filterText.trim().toLowerCase();
      const visible = query
        ? summary.containers.filter((c) => c.name.toLowerCase().includes(query) || c.type.includes(query))
        : summary.containers;
      listWrap.replaceChildren(
        visible.length
          ? h("div", { class: "audit-container-list" }, ...visible.map(renderContainerCard))
          : h("section", { class: "card empty-copy", text: `No containers match "${filterText.trim()}".` }),
      );
    };
    renderFilteredList();

    const controls = h("div", { class: "audit-controls" },
      h("label", { class: "audit-check-toggle", title: "Ignore Plains, Island, Swamp, Mountain, and Forest" },
        skipInput, h("span", { text: "Skip plain basics" }),
      ),
    );
    if (summary.containers.length >= 6) {
      const search = h("input", {
        type: "search", class: "audit-filter", placeholder: "Filter decks & binders…",
        "aria-label": "Filter decks and binders", value: filterText,
      });
      search.addEventListener("input", () => {
        filterText = search.value;
        renderFilteredList();
      });
      controls.append(search);
    }

    const totalGood = summary.totalCounted > 0 && summary.totalFixes === 0 && summary.totalCounted >= summary.totalExpected;
    const summaryCard = h("section", { class: "card audit-summary-card", "aria-label": "Audit Overview" },
      h("div", { class: "audit-summary-top" },
        h("div", { style: "min-width:0;flex:1 1 180px" },
          h("div", { class: "audit-file-title", text: auditState.fileName || "ManaBox CSV" }),
          h("div", {
            class: "mono-sm muted",
            text: `${summary.totalCounted.toLocaleString()} / ${summary.totalExpected.toLocaleString()} verified`
              + (summary.totalContainers > 1 ? ` · ${summary.auditedContainers}/${summary.totalContainers} containers` : ""),
          }),
        ),
        makeCsvPickerLabel("Load new CSV", "btn btn-sm btn-ghost", true),
      ),
      progressTrack(summary.totalCounted, summary.totalExpected, totalGood ? "is-good" : ""),
      controls,
    );

    return h("div", { class: "audit-stack" }, summaryCard, renderMovedBanner(summary.movedBetweenContainers), listWrap);
  }

  // --- Review & Sync View ---

  function makePhotoPickerLabel(labelText, btnClass, captureEnv, containerId) {
    const input = h("input", {
      type: "file", accept: "image/*", capture: captureEnv ? "environment" : false, multiple: true, hidden: true,
    });
    input.addEventListener("change", () => {
      const files = Array.from(input.files || []);
      input.value = "";
      if (files.length) onScanPhotos?.(containerId, files);
    });
    return h("label", { class: `${btnClass} file-btn` }, labelText, input);
  }

  function renderBinderSyncCard(rec) {
    const id = rec.containerId;
    const slug = safeFileSlug(rec.name);
    const stamp = todayStamp();
    const extrasCopies = rec.extras.reduce((acc, x) => acc + (x.extraCount || 1), 0);

    const missingCount = rec.missing.reduce((acc, m) => acc + Math.max(0, m.missingCount || 0), 0);
    const confirmPartialReplacement = () => {
      if (missingCount > 0 && typeof window.confirm === "function") {
        return window.confirm(
          `This audit still has ${missingCount} missing/unscanned card${missingCount === 1 ? "" : "s"}. `
          + `Replacing your binder in ManaBox with this CSV will remove them. Export ${rec.countedTotal} verified card(s) anyway?`,
        );
      }
      return true;
    };

    return h("section", { class: "card audit-sync-card", "aria-label": "Sync Binder to ManaBox" },
      h("div", { class: "section-head", style: "margin-bottom:0" },
        h("h2", { text: "Sync Binder to ManaBox" }),
        h("span", { class: "pill pill-muted", text: "Prices & conditions preserved" }),
      ),
      missingCount > 0
        ? h("p", {
          class: "mono-sm",
          text: `Warning: ${missingCount} card${missingCount === 1 ? "" : "s"} missing/unscanned — exporting now omits them from the replacement CSV.`,
        })
        : null,
      h("div", { class: "audit-actions-row" },
        btn("Share / Export Replacement CSV", "btn btn-primary", () => {
          if (!confirmPartialReplacement()) return;
          return shareOrDownloadFile?.(
            exportReconciledBinderCsv(auditState, id), `${slug}-reconciled-${stamp}.csv`,
            "text/csv;charset=utf-8", `${rec.name} (ManaBox CSV)`,
          );
        }),
        btn("Copy CSV", "btn btn-sm", () => {
          if (!confirmPartialReplacement()) return;
          copyText?.(exportReconciledBinderCsv(auditState, id), "Copied replacement ManaBox CSV");
        }),
        btn(
          extrasCopies > 0 ? `Extras-Only CSV (${extrasCopies})` : "Extras-Only CSV",
          "btn btn-sm btn-ghost",
          () => shareOrDownloadFile?.(
            exportExtrasCsv(auditState, id), `${slug}-extras-${stamp}.csv`,
            "text/csv;charset=utf-8", `${rec.name} Extras (ManaBox CSV)`,
          ),
          { disabled: extrasCopies === 0 },
        ),
      ),
      h("p", {
        class: "audit-steps-strip",
        text: "1. Share CSV → 2. In ManaBox open binder → Select All → Delete → 3. Import CSV (prices & conditions preserved)",
      }),
    );
  }

  function renderDeckSyncCard(rec) {
    const id = rec.containerId;
    const slug = safeFileSlug(rec.name);
    const stamp = todayStamp();
    const checklist = buildFixChecklist(auditState, id);
    const checkedCount = checklist.filter((item) => item.checked).length;

    const checklistNode = checklist.length > 0
      ? h("div", { class: "audit-checklist" },
        ...checklist.map((item) => {
          const [kindText, kindCls] = KIND_META[item.kind] || ["Fix", "pill-muted"];
          const cb = h("input", { type: "checkbox", checked: Boolean(item.checked) });
          cb.addEventListener("change", () => {
            auditState = toggleFixChecked(auditState, id, item.id);
            persistState();
            notifyAndRender();
          });
          return h("label", { class: `audit-check-item${item.checked ? " checked" : ""}` },
            cb,
            h("div", { class: "audit-check-body" },
              h("div", { class: "audit-check-head" },
                h("span", { class: `pill ${kindCls}`, text: kindText }),
                h("span", { class: "audit-check-title", text: item.title }),
              ),
              h("span", { class: "audit-check-action", text: item.action }),
            ),
          );
        }),
      )
      : null;

    return h("section", { class: "card audit-sync-card", "aria-label": "Sync Deck to ManaBox" },
      h("div", { class: "section-head", style: "margin-bottom:0" },
        h("h2", { text: "Sync Deck to ManaBox" }),
        checklist.length > 0
          ? h("span", { class: `pill ${checkedCount === checklist.length ? "pill-good" : "pill-warn"}`, text: `${checkedCount}/${checklist.length} done` })
          : h("span", { class: "pill pill-good", text: "All synced" }),
      ),
      checklistNode,
      h("div", { class: "audit-actions-row" },
        btn("Copy Fix Checklist", "btn btn-sm", () => copyText?.(formatFixChecklistText(auditState, id), "Copied fix checklist"),
          { disabled: checklist.length === 0 }),
        btn("Share Deck .txt", `btn btn-sm${rec.clean ? " btn-primary" : ""}`, () => shareOrDownloadFile?.(
          exportReconciledDeckTxt(auditState, id), `${slug}-reconciled-${stamp}.txt`,
          "text/plain;charset=utf-8", `${rec.name} (Deck List)`,
        )),
        btn("Copy Deck .txt", "btn btn-sm btn-ghost", () => copyText?.(exportReconciledDeckTxt(auditState, id), "Copied deck .txt")),
      ),
    );
  }

  function renderDiffInspector(rec) {
    const id = rec.containerId;
    const tabs = [
      ["mismatches", `Fixes / Mismatches (${rec.mismatches.length})`],
      ["missing", `Missing (${rec.missing.length})`],
      ["extras", `Extras (${rec.extras.length})`],
      ["matched", `Matched (${rec.matched.length})`],
    ];
    const tabBar = h("div", { class: "audit-tabs", role: "tablist", "aria-label": "Audit diff sections" },
      ...tabs.map(([key, label]) => btn(label, "audit-tab", () => { activeTab = key; diffLimit = 100; render(); },
        { role: "tab", "aria-selected": String(activeTab === key) })),
    );

    const activeItems = activeTab === "mismatches" ? rec.mismatches
      : activeTab === "missing" ? rec.missing
        : activeTab === "extras" ? rec.extras : rec.matched;
    const shownItems = activeItems.slice(0, diffLimit);
    const remaining = activeItems.length - shownItems.length;
    let rows = [];
    let emptyText = "Nothing here.";
    if (activeTab === "mismatches") {
      emptyText = "No printing or finish mismatches.";
      rows = shownItems.map((item) => h("li", { class: "audit-diff-row" },
        h("div", { class: "audit-diff-info" },
          h("div", { class: "audit-diff-name" },
            h("span", { text: item.expected?.name || item.scanned?.name || "Card" }),
            (item.count || 1) > 1 ? h("span", { class: "pill pill-warn", text: `×${item.count}` }) : null,
          ),
          h("div", { class: "audit-diff-compare" },
            h("span", { class: "is-expected", text: `Expected: ${formatPrintingLine(item.expected)}` }),
            h("span", { class: "is-scanned", text: `Scanned: ${formatPrintingLine(item.scanned)}` }),
          ),
        ),
      ));
    } else if (activeTab === "missing") {
      emptyText = "No missing cards.";
      rows = shownItems.map((item) => {
        const exp = item.expected;
        const foundBadge = item.foundIn?.length ? h("span", { class: "pill pill-warn", text: `Found in ${item.foundIn.join(", ")}` }) : null;
        return h("li", { class: "audit-diff-row" },
          h("div", { class: "audit-diff-info" },
            h("div", { class: "audit-diff-name" },
              h("span", { text: exp.name }),
              (item.missingCount || 1) > 1 ? h("span", { class: "pill pill-crit", text: `×${item.missingCount}` }) : null,
              foundBadge,
            ),
            h("div", { class: "mono-sm muted", text: formatPrintingLine(exp) }),
          ),
          btn("Mark Found", "btn btn-sm", () => {
            auditState = markMissingAsFound(auditState, id, exp.key);
            persistState();
            showToast?.(`Marked ${exp.name} as found`);
            notifyAndRender();
          }),
        );
      });
    } else if (activeTab === "extras") {
      emptyText = "No extra or unlisted cards.";
      rows = shownItems.map((item) => {
        const sc = item.scanned;
        const alsoBadge = item.alsoIn?.length
          ? h("span", { class: "pill pill-warn", text: `Listed in ${item.alsoIn.join(", ")}` })
          : h("span", { class: "pill pill-muted", text: "Unlisted" });
        return h("li", { class: "audit-diff-row" },
          h("div", { class: "audit-diff-info" },
            h("div", { class: "audit-diff-name" },
              h("span", { text: sc.name }),
              h("span", { class: "pill pill-accent", text: `+${item.extraCount || 1}` }),
              alsoBadge,
            ),
            h("div", { class: "mono-sm muted", text: formatPrintingLine(sc) }),
          ),
        );
      });
    } else {
      emptyText = "No matched cards verified yet.";
      rows = shownItems.map((item) => h("li", { class: "audit-diff-row" },
        h("div", { class: "audit-diff-info" },
          h("div", { class: "audit-diff-name" },
            h("span", { text: item.expected.name }),
            h("span", { class: "pill pill-good", text: (item.count || 1) > 1 ? `✓ ×${item.count}` : "✓" }),
          ),
          h("div", { class: "mono-sm muted", text: formatPrintingLine(item.expected) }),
        ),
      ));
    }

    return h("section", { class: "card audit-diff-card", "aria-label": "Audit Diff Inspector" },
      tabBar,
      rows.length ? h("ul", { class: "audit-diff-list" }, ...rows) : h("div", { class: "empty-copy", text: emptyText }),
      remaining > 0 ? btn(`Show more (${remaining} remaining)`, "btn btn-sm btn-ghost", () => { diffLimit += 100; render(); }) : null,
    );
  }

  function renderReviewView() {
    const rec = reconcileContainer(auditState, activeContainerId);
    if (!rec) { activeContainerId = null; return renderDashboardView(); }
    const id = rec.containerId;

    const headCard = h("section", { class: "card audit-review-head", "aria-label": "Container Audit Summary" },
      h("div", { class: "audit-row-between" },
        btn("← All containers", "btn btn-sm btn-ghost", openDashboard),
        h("div", { class: "audit-actions-row" },
          typePillFor(rec.type),
          btn("Reset", "btn btn-sm btn-ghost", () => {
            if (typeof window.confirm === "function" && !window.confirm(`Reset all audit scans for "${rec.name}"?`)) return;
            auditState = resetContainerAudit(auditState, id);
            persistState();
            showToast?.(`Reset audit for ${rec.name}`);
            notifyAndRender();
          }, { disabled: rec.countedTotal === 0 }),
        ),
      ),
      h("div", { class: "audit-row-between" },
        h("h2", { class: "audit-container-name", text: rec.name }),
        statusPillFor(rec),
      ),
      h("div", { class: "audit-prog-row" },
        progressTrack(rec.countedTotal, rec.expectedTotal, progressTone(rec)),
        h("span", { class: "mono-sm muted", text: `${rec.countedTotal} / ${rec.expectedTotal} verified` }),
      ),
      h("div", { class: "audit-actions-row" },
        btn(rec.countedTotal > 0 ? "Continue Scanning" : "Start Scanning", "btn btn-primary", () => onStartLiveAudit?.(id)),
        makePhotoPickerLabel("Camera Photo", "btn btn-sm", true, id),
        makePhotoPickerLabel("Pick Photo(s)", "btn btn-sm btn-ghost", false, id),
      ),
      photoNote ? h("div", { class: "mono-sm muted", text: photoNote }) : null,
    );

    const cleanBanner = rec.clean && rec.countedTotal > 0
      ? h("section", { class: "audit-clean-banner", role: "status" },
        h("strong", { text: "✓ 100% Match — nothing to change in ManaBox!" }),
        h("span", { text: `All ${rec.expectedTotal} expected cards verified with matching printings and finishes.` }),
      )
      : null;

    const syncCard = rec.countedTotal === 0
      ? h("section", { class: "card empty-copy", text: `Tap Start Scanning or pick photos to verify cards in this ${rec.type}.` })
      : rec.type === "binder" ? renderBinderSyncCard(rec) : renderDeckSyncCard(rec);

    return h("div", { class: "audit-stack" }, headCard, cleanBanner, syncCard, renderDiffInspector(rec));
  }

  function render() {
    if (!root) return;
    if (!auditState) root.replaceChildren(renderImportView());
    else if (activeContainerId && auditState.containers?.[activeContainerId]) root.replaceChildren(renderReviewView());
    else root.replaceChildren(renderDashboardView());
  }

  // --- Public API for app.js live-camera & photo integration ---

  loadPersisted();
  render();

  return {
    render,
    hasLoadedCsv: () => Boolean(auditState),
    getActiveContainerId: () => activeContainerId,
    getBadgeText() {
      if (!auditState) return "";
      const summary = getAllReconciled();
      return `${summary.auditedContainers}/${summary.totalContainers}`;
    },
    getContainerMeta(containerId) {
      const c = auditState?.containers?.[containerId];
      return c ? { id: c.id, name: c.name, type: c.type } : null;
    },
    getActiveCounts(containerId) {
      const summary = getAllReconciled();
      const rec = summary?.containers?.find((c) => c.containerId === containerId) || null;
      return {
        counted: rec ? rec.countedTotal : 0,
        expected: auditState?.containers?.[containerId] ? getContainerExpectedTotal(auditState, containerId) : 0,
      };
    },
    recordScan(containerId, scan, opts = {}) {
      if (!auditState?.containers?.[containerId]) return null;
      const res = recordAuditScan(auditState, containerId, scan, opts);
      auditState = res.state;
      if (!res.skippedBasic) persistState();
      notifyAndRender();
      return res;
    },
    undoScan(containerId, entryId) {
      if (!auditState?.containers?.[containerId]) return false;
      auditState = undoAuditScan(auditState, containerId, entryId);
      persistState();
      notifyAndRender();
      return true;
    },
    cycleEntryFinish(containerId, entryId) {
      const cur = auditState?.containers?.[containerId]?.scanned?.find((e) => e.id === entryId);
      if (!cur) return null;
      const nextFinish = FINISH_CYCLE[(FINISH_CYCLE.indexOf(cur.finish) + 1) % FINISH_CYCLE.length];
      auditState = updateAuditScanEntry(auditState, containerId, entryId, { finish: nextFinish });
      persistState();
      notifyAndRender();
      return auditState.containers[containerId]?.scanned?.find((e) => e.id === entryId) || null;
    },
    swapEntryPrinting(containerId, entryId, val) {
      const cur = auditState?.containers?.[containerId]?.scanned?.find((e) => e.id === entryId);
      if (!cur) return null;
      const picked = (cur.candidates || []).find((c) => `${c.set}::${c.collector_number}` === val);
      if (!picked) return null;
      auditState = updateAuditScanEntry(auditState, containerId, entryId, {
        name: picked.name, set: picked.set, set_name: picked.set_name,
        collector_number: picked.collector_number, scryfall_id: picked.scryfall_id, rarity: picked.rarity,
      });
      persistState();
      notifyAndRender();
      return auditState.containers[containerId]?.scanned?.find((e) => e.id === entryId) || null;
    },
    setPhotoNote(text) { photoNote = text || ""; render(); },
    openReview,
    openDashboard,
    describeEntryForTray(entry, sourceLabel) { return formatAuditTrayOutcome(entry, sourceLabel); },
  };
}
