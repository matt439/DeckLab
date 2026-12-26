/* Pure session/CSV helpers and scan-session DOM rendering for Deck Lab Scanner. */

import {
  MANABOX_COLUMNS,
  escapeCsvCell,
  manaboxFinish,
  normalizeFinish,
  normalizeManaboxCondition,
} from "./audit-engine.js";

const CONFIDENCE_RANK = { exact: 4, high: 3, review: 2, low: 1 };

export function exportManaboxCsv(items) {
  const lines = [MANABOX_COLUMNS.map(escapeCsvCell).join(",")];
  for (const item of items || []) {
    const qty = Math.max(1, parseInt(item.quantity ?? item.qty ?? 1, 10) || 1);
    const row = [
      String(item.name || "").trim(), String(item.set_code || item.set || "").trim().toUpperCase(),
      String(item.set_name || "").trim(), String(item.collector_number || item.number || "").trim(),
      manaboxFinish(item.finish ?? item.foil ?? "nonfoil"), String(item.rarity || "").trim().toLowerCase(),
      String(qty), String(item.manabox_id || "").trim(), String(item.scryfall_id || item.id || "").trim(),
      String(item.purchase_price || "").trim(), item.misprint ? "true" : "false", item.altered ? "true" : "false",
      normalizeManaboxCondition(item.condition),
      String(item.language || item.lang || "en").trim().toLowerCase() || "en",
      String(item.purchase_price_currency || "").trim(),
    ];
    lines.push(row.map(escapeCsvCell).join(","));
  }
  return `${lines.join("\n")}\n`;
}

function trimCandidates(list) {
  if (!Array.isArray(list)) return [];
  return list.slice(0, 8).map((c) => ({
    name: c.name, set: c.set, set_name: c.set_name, collector_number: c.collector_number,
    finishes: c.finishes, scryfall_id: c.scryfall_id, rarity: c.rarity, lang: c.lang || "en",
  }));
}

export function mergeScanIntoSession(session, scanItem) {
  const keyOf = (x) => `${String(x?.set || "").toLowerCase()}:${String(x?.collector_number || "")}:${normalizeFinish(x?.finish)}:${String(x?.lang || "en").toLowerCase()}`;
  const targetKey = keyOf(scanItem);
  const next = session.map((row) => ({ ...row }));
  const existingIdx = next.findIndex((row) => keyOf(row) === targetKey);
  if (existingIdx >= 0) {
    next[existingIdx].quantity = (next[existingIdx].quantity || 1) + 1;
    next[existingIdx].candidates = scanItem.candidates ? trimCandidates(scanItem.candidates) : next[existingIdx].candidates;
    return { session: next, activeId: next[existingIdx].uid, quantity: next[existingIdx].quantity };
  }
  const uid = `s-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  next.unshift({
    uid, name: scanItem.name, set: String(scanItem.set || "").toLowerCase(), set_name: scanItem.set_name,
    collector_number: scanItem.collector_number, finish: normalizeFinish(scanItem.finish),
    finishes: scanItem.finishes || ["nonfoil"], rarity: scanItem.rarity || "",
    scryfall_id: scanItem.scryfall_id || "", lang: String(scanItem.lang || "en").toLowerCase(),
    quantity: 1, candidates: trimCandidates(scanItem.candidates),
  });
  return { session: next, activeId: uid, quantity: 1 };
}

export function cleanShareMime(mime) {
  return String(mime || "").split(";")[0].trim() || "text/plain";
}

/** Pick the stronger recognition result between a live presentation's primary and alternate stills. */
export function pickBetterScan(primary, alternate) {
  if (!primary) return alternate || null;
  if (!alternate) return primary;
  if (Boolean(primary.found) !== Boolean(alternate.found)) return primary.found ? primary : alternate;
  if (!primary.found) return primary;
  const pConf = CONFIDENCE_RANK[primary.confidence] || 0, aConf = CONFIDENCE_RANK[alternate.confidence] || 0;
  if (pConf !== aConf) return aConf > pConf ? alternate : primary;
  const pCtc = primary.evidence?.ctcAccepted ? 1 : 0, aCtc = alternate.evidence?.ctcAccepted ? 1 : 0;
  if (pCtc !== aCtc) return aCtc > pCtc ? alternate : primary;
  return Number(alternate.evidence?.artScore || 0) > Number(primary.evidence?.artScore || 0) ? alternate : primary;
}

export function createSessionUi({
  ui,
  appState,
  batchKeyOf,
  cycleFinish,
  totalSessionCopies,
  saveSession,
  updateActionButtons,
  showToast,
}) {
  function renderLatestResult(scan) {
    appState.lastScan = scan;
    if (!scan || !scan.found) {
      ui.resultConfidence.textContent = scan ? "No match" : "Waiting";
      ui.resultConfidence.className = `pill ${scan ? "pill-warn" : "pill-muted"}`;
      ui.resultEmpty.hidden = false;
      ui.resultEmpty.textContent = (scan && scan.reason) || "Start the live camera or pick a photo to identify a card.";
      ui.resultBody.hidden = true;
      return;
    }
    ui.resultEmpty.hidden = true; ui.resultBody.hidden = false;
    const [confLabel, confCls] = ({ exact: ["Exact", "pill-good"], high: ["High", "pill-accent"] })[scan.confidence] || ["Check", "pill-warn"];
    ui.resultConfidence.textContent = confLabel; ui.resultConfidence.className = `pill ${confCls}`;
    ui.resultName.textContent = scan.name;
    ui.resultPrinting.textContent = `${scan.set.toUpperCase()} #${scan.collector_number} · ${scan.set_name} · ${(scan.lang || "en").toUpperCase()}`;
    const mbFin = manaboxFinish(scan.finish);
    ui.resultFinishBtn.textContent = mbFin; ui.resultFinishBtn.dataset.finish = mbFin;
    const cands = (scan.candidates || []).slice(0, 8);
    ui.candidatesWrap.hidden = cands.length <= 1;
    ui.resultCandidates.replaceChildren(...cands.map((cand) => window.el("button", {
      type: "button", class: `cand-btn${cand.set === scan.set && cand.collector_number === scan.collector_number ? " active" : ""}`,
      text: `${cand.set.toUpperCase()} #${cand.collector_number}`, title: `${cand.name} — ${cand.set_name}`,
      onclick: () => swapCandidateForUid(appState.activeSessionUid, cand),
    })));
  }

  function remapCaptureHistoryUid(oldUid, newUid) {
    if (!appState.captureHistory || !oldUid || oldUid === newUid) return;
    for (const hist of appState.captureHistory.values()) {
      if (hist?.uid === oldUid) hist.uid = newUid;
    }
  }

  function swapCandidateForUid(uid, cand) {
    if (!cand) return null;
    const wasActive = uid === appState.activeSessionUid;
    const patch = {
      name: cand.name, set: cand.set, set_name: cand.set_name,
      collector_number: cand.collector_number, scryfall_id: cand.scryfall_id, rarity: cand.rarity,
    };
    let targetRow = appState.session.find((r) => r.uid === uid) || null;
    if (targetRow) {
      const oldKey = batchKeyOf(targetRow);
      Object.assign(targetRow, patch); if (cand.finishes) targetRow.finishes = cand.finishes;
      const newKey = batchKeyOf(targetRow);
      const dup = appState.session.find((r) => r.uid !== uid && batchKeyOf(r) === newKey);
      if (dup) {
        dup.quantity = (dup.quantity || 1) + (targetRow.quantity || 1);
        appState.session = appState.session.filter((r) => r.uid !== uid);
        if (wasActive) appState.activeSessionUid = dup.uid;
        remapCaptureHistoryUid(uid, dup.uid);
        targetRow = dup;
      }
      appState.batchStore.updateByFilter((e) => e.found && batchKeyOf(e) === oldKey, { ...patch, userEdited: true });
      saveSession(); renderSession();
    }
    if (appState.lastScan?.found && wasActive) {
      const updated = { ...appState.lastScan, ...patch, finishes: cand.finishes || appState.lastScan.finishes, lang: cand.lang || appState.lastScan.lang };
      renderLatestResult(updated);
      showToast(`Swapped to ${cand.set.toUpperCase()} #${cand.collector_number}`);
      return updated;
    }
    return targetRow;
  }

  function toggleFinishForUid(uid) {
    const wasActive = uid === appState.activeSessionUid;
    const row = appState.session.find((r) => r.uid === uid);
    const currentFinish = row ? row.finish : appState.lastScan?.finish;
    if (!currentFinish) return null;
    const nextFin = cycleFinish(currentFinish);
    if (row) {
      const oldKey = batchKeyOf(row);
      row.finish = nextFin;
      const newKey = batchKeyOf(row);
      const dup = appState.session.find((r) => r.uid !== uid && batchKeyOf(r) === newKey);
      if (dup) {
        dup.quantity = (dup.quantity || 1) + (row.quantity || 1);
        appState.session = appState.session.filter((r) => r.uid !== uid);
        if (wasActive) appState.activeSessionUid = dup.uid;
        remapCaptureHistoryUid(uid, dup.uid);
      }
      appState.batchStore.updateByFilter((e) => e.found && batchKeyOf(e) === oldKey, { finish: nextFin, userEdited: true });
      saveSession(); renderSession();
    }
    if (appState.lastScan?.found && wasActive) { appState.lastScan.finish = nextFin; renderLatestResult(appState.lastScan); }
    return nextFin;
  }

  function renderSession() {
    const el = window.el, totalCopies = totalSessionCopies();
    const bc = appState.batchStore.counts();
    const summaryBits = [`${totalCopies} card${totalCopies === 1 ? "" : "s"}`, `${appState.session.length} unique`];
    if (bc.failed > 0) summaryBits.push(`${bc.failed} unread`);
    if (bc.crops > 0) summaryBits.push(`${bc.crops} crop${bc.crops === 1 ? "" : "s"}`);
    ui.sessionSummary.textContent = summaryBits.join(" · ");
    ui.sessionEmpty.hidden = appState.session.length > 0 || bc.total > 0;
    ui.sessionList.replaceChildren(...appState.session.map((row) => {
      const mbFin = manaboxFinish(row.finish);
      const subParts = [
        el("span", { text: `${row.set.toUpperCase()} #${row.collector_number} · ${row.set_name}` }),
        el("button", {
          type: "button", class: "finish-pill session-pill-sm", "data-finish": mbFin,
          text: mbFin, title: "Tap to toggle normal / foil / etched", onclick: () => toggleFinishForUid(row.uid),
        }),
      ];
      if (row.candidates?.length > 1) {
        const sel = el("select", {
          class: "select-sm session-select-sm", "aria-label": `Printing for ${row.name}`,
          onchange: () => { const p = row.candidates.find((c) => `${c.set}::${c.collector_number}` === sel.value); if (p) swapCandidateForUid(row.uid, p); },
        }, ...row.candidates.slice(0, 8).map((c) => el("option", {
          value: `${c.set}::${c.collector_number}`, text: `${c.set.toUpperCase()} #${c.collector_number}`,
          selected: c.set === row.set && c.collector_number === row.collector_number,
        })));
        sel.value = `${row.set}::${row.collector_number}`;
        subParts.push(sel);
      }
      const changeQty = (d) => {
        const key = batchKeyOf(row);
        if (d === 0 || (row.quantity || 1) + d <= 0) {
          appState.session = appState.session.filter((r) => r.uid !== row.uid);
          if (appState.activeSessionUid === row.uid) {
            appState.activeSessionUid = null;
            appState.lastScan = null;
            renderLatestResult(null);
          }
          if (d === 0) appState.batchStore.removeAllMatching((e) => e.found && batchKeyOf(e) === key);
          else appState.batchStore.removeLastMatching((e) => e.found && batchKeyOf(e) === key);
        } else {
          row.quantity = (row.quantity || 1) + d;
          if (d > 0) {
            appState.batchStore.add({
              entry: {
                capturedAt: new Date().toISOString(), source: "Manual +1", found: true, confidence: "exact",
                name: row.name, set: row.set, set_name: row.set_name, collector_number: row.collector_number,
                finish: row.finish, finishes: row.finishes || ["nonfoil"], rarity: row.rarity || "",
                scryfall_id: row.scryfall_id || "", lang: row.lang || "en", candidates: [], evidence: null,
                reason: "", manual: true, userEdited: true,
              },
            });
          } else {
            appState.batchStore.removeLastMatching((e) => e.found && batchKeyOf(e) === key);
          }
        }
        saveSession(); renderSession();
      };
      return el("li", { class: "session-item" },
        el("div", { class: "session-meta" }, el("div", { class: "session-title", text: row.name }), el("div", { class: "session-sub" }, ...subParts)),
        el("div", { class: "session-ctrl" },
          el("button", { type: "button", class: "qty-btn", text: "−", "aria-label": `Decrease quantity of ${row.name}`, onclick: () => changeQty(-1) }),
          el("span", { class: "qty-num", text: String(row.quantity || 1) }),
          el("button", { type: "button", class: "qty-btn", text: "+", "aria-label": `Increase quantity of ${row.name}`, onclick: () => changeQty(1) }),
          el("button", { type: "button", class: "qty-btn", text: "×", "aria-label": `Remove ${row.name}`, onclick: () => changeQty(0) }),
        ),
      );
    }));
    updateActionButtons();
  }

  return { renderLatestResult, swapCandidateForUid, toggleFinishForUid, renderSession };
}
