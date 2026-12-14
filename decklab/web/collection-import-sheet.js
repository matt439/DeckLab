/* Collection upload and staged scan review over the same preview and import API. */
"use strict";

/** Export locations link to the source app; no export or external request happens here. */
function colImportHelp(cv, sheet) {
  const sources = [
    ["ManaBox", "Collection tab → top-right menu → export CSV; a binder can be exported from its own menu.", "https://manabox.app/guides/collection/import-export/"],
    ["Moxfield", "Open Collection and use its Export CSV control, rather than a deck export.", "https://moxfield.com/help"],
    ["Deckbox", "Open your Inventory and use Export for a collection CSV.", "https://deckbox.org/help/exports_and_imports"],
    ["Archidekt", "Open Collection and choose Export with quantity, name, set code and collector number included.", "https://archidekt.com/"],
    ["Dragon Shield", "Open the collection folder and use its export option for a CSV.", "https://mtg.dragonshield.com/"],
    ["Delver Lens", "Use Export's CSV/site preset with set and collector number; see Exporting to sites in its tutorial.", "https://www.delverlab.com/"],
    ["TCGplayer", "Account → Settings → Sharing: choose CSV and identifying output columns, then share/export the collection list.", "https://help.tcgplayer.com/hc/en-us/articles/115010308788-Choosing-Your-Settings"]
  ];
  const guide = el("p", {class: "col-import-guide", role: "status"});
  const picker = el("select", {"aria-label": "Export source", onchange: () => {
    clear(guide);
    const source = sources.find(([name]) => name === picker.value);
    if (source) guide.append(source[1], " ", el("a", {href: source[2], target: "_blank",
      rel: "noopener noreferrer", text: `${source[0]} help`}));
  }}, el("option", {value: "", text: "Choose an app"}), sources.map(([name]) => el("option", {value: name, text: name})));
  return el("details", {class: "col-import-help"}, el("summary", {text: "Where to export, or start a CSV"}),
    el("label", {class: "field"}, el("span", {text: "Export source"}), picker), guide,
    el("p", {class: "sub", text: "Keep the card name, quantity, set code, collector number and finish. A name-only list needs its set and number first. Use Add a card to choose a printing. Unknown condition and language stay blank. Spending and location columns are ignored."}),
    el("button", {type: "button", class: "btn", text: "Download blank collection CSV", onclick: event => {
      if (sheet.closed || !event.currentTarget.isConnected || !colActive(cv)) return;
      const url = URL.createObjectURL(new Blob([COL_FIELDS.join(",") + "\n"], {type: "text/csv;charset=utf-8"}));
      const link = el("a", {href: url, download: "decklab-collection-template.csv"});
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }}));
}

/** Decode losslessly so identical uploads have identical import history, including a UTF-8 BOM. */
async function readImportFile(file) {
  const bytes = await (typeof file.arrayBuffer === "function" ? file.arrayBuffer() : new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("The file couldn't be read."));
    reader.readAsArrayBuffer(file);
  }));
  try {
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
  } catch {
    throw new Error("This file isn't valid UTF-8. Export or save a UTF-8 copy and try again.");
  }
}

/** Review either an uploaded collection file or the rows just captured in the scan sheet. */
function openImportSheet(cv, scanned = null, {history = true} = {}) {
  if (!colActive(cv) || cv.busy || !cv.editable) return null;
  const title = scanned ? "Add scanned copies to the collection?" : `Import cards into ${colWhose(cv.space)}`;
  const sheet = colOpenSheet(title, { wide: true, history });
  const ctx = { cv, sheet, scanned, preview: null, busy: false, seq: 0 };
  sheet.beforeDismiss = () => !ctx.busy;
  ctx.message = el("div", { class: "col-sheet-message", role: "status", "aria-live": "polite" });
  ctx.area = el("div", { class: "col-import-preview" });
  if (scanned) {
    const audits = el("button", {type: "button", class: "btn", text: "Open audits", onclick: () => {
      if (!colImportHere(ctx) || ctx.busy) return;
      if (ctx.openAudit) ctx.openAudit();
      else sheet.discardScanThen?.(() => { location.hash = "#/audit?mode=audit"; });
    }});
    sheet.body.append(el("div", {class: "box box-info"}, el("p", {text:
      "Scan to add increases the quantity you own. To check cards already in a deck or storage section, open an audit."}), audits),
      ctx.message, ctx.area);
    return ctx;
  }
  const input = el("input", { id: `col-file-${sheet.heading.id}`, type: "file", accept: ".csv,.txt,text/csv,text/plain",
    class: "col-file" });
  ctx.input = input;
  input.addEventListener("change", async () => {
    if (ctx.busy) return;
    const selection = ++ctx.seq;
    ctx.source = null;
    ctx.preview = null;
    clear(ctx.area);
    clear(ctx.message);
    sheetActions(sheet, [{ text: "Cancel", onclick: () => sheet.dismiss() }]);
    const file = input.files && input.files[0];
    if (!file) return;
    if (file.size > COL_IMPORT_MAX) {
      clear(ctx.area);
      clear(ctx.message).append(el("div", { class: "box box-warn", role: "alert" },
        el("p", { text: "That file is more than 4 MB (about 20,000 rows of cards), too big to import at once. Check it's the right export, or split it into smaller files." })));
      return;
    }
    let text;
    try { text = await readImportFile(file); }
    catch (e) {
      if (selection === ctx.seq && !sheet.closed && colActive(cv)) clear(ctx.message).append(el("div", { class: "box box-crit", role: "alert" }, el("p", { text: e.message })));
      return;
    }
    if (selection !== ctx.seq || sheet.closed || !colActive(cv)) return;
    previewImport(ctx, file.name, text);
  });
  sheet.body.append(
    el("label", { class: "field col-file-field", for: input.id }, el("span", { text: "Collection file (.csv or .txt)" }), input,
      el("small", { class: "field-hint", text: "Include the exact printing, e.g. 4 Lightning Bolt (M11) 149. Review the cards before importing." })),
    ctx.message, ctx.area, colImportHelp(cv, sheet));
  sheetActions(sheet, [{ text: "Cancel", value: "cancel", onclick: () => sheet.dismiss() }]);
  return ctx;
}

/** Review the frozen CSV in the owning collection. Keep the draft for Back and recovery. */
function reviewScannedAdditions(ctx) {
  if (!ctx.pending.length || !colScanVisible(ctx) || ctx.live?.waiting()) return null;
  const cv = ctx.cv, text = colScanCsv(ctx.pending);
  const d = new Date();
  const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  if (!ctx.cameraSession) ctx.sheet.close();
  const importing = openImportSheet(cv, colScanCopy(ctx.pending), {history: !ctx.cameraSession});
  if (importing) {
    importing.scanDraft = ctx;
    importing.scanStartedAt = ctx.scanStartedAt;
    if (ctx.cameraSession) ctx.cameraSession.importing(ctx, importing);
    else guardScanBatch(importing.sheet, () => colActive(cv) && !importing.sheet.closed,
      () => scanBatchDescription(importing.scanned, "card"), () => importing.busy);
    previewImport(importing, `scan-${day}.csv`, text, ctx.scanStartedAt);
  }
  return importing;
}

/** The import sheet's way back to a scan's pending list, to fix it (null for a file's import). */
function colScanBack(importing) {
  if (!importing.scanned) return null;
  return { text: "Back to the scanned list", value: "back", onclick: event => {
    if (importing.busy || !colImportHere(importing) || !importing.sheet.foot.contains(event.currentTarget)) return;
    importing.sheet.close();
    if (!importing.scanDraft?.cameraSession) {
      const scan = openScanSheet(importing.cv, importing.scanned, importing.scanStartedAt);
      if (scan) {
        scan.unconfirmedImport = importing.scanDraft?.unconfirmedImport;
        scan.matchedImport = importing.scanDraft?.matchedImport;
      }
    }
  } };
}

/** Send the file's text for a preview and show it. */
async function previewImport(ctx, filename, text, scanStartedAt = null, previousRepeats = null) {
  const cv = ctx.cv;
  if (ctx.busy || !colImportHere(ctx)) return;
  const seq = ++ctx.seq;
  const focused = document.activeElement;
  const source = ctx.source = { filename, text, scanStartedAt };
  const matched = ctx.scanDraft?.matchedImport;
  const attempt = ctx.scanDraft?.unconfirmedImport;
  const checkSource = attempt?.source || source;
  const baseline = attempt?.repeats || previousRepeats;
  ctx.preview = null;
  ctx.confirmExisting = null;
  clear(ctx.area);
  if (!attempt && matched && matched.additionalText !== text) {
    showMatchedScanImport(ctx, matched);
    return;
  }
  clear(ctx.message).append(loadingBox(baseline ? "Checking import history…" :
    ctx.scanned ? "Checking scanned cards…" : `Reading ${filename}…`));
  sheetActions(ctx.sheet, [colImportBack(ctx)]);
  async function read(input) {
    const preview = await apiWrite("/api/collection/import/preview", {space: cv.space, filename: input.filename, text: input.text,
      ...(ctx.scanned ? {scanned: true} : {})});
    if (!preview?.token || !preview.sha256 || !preview.adds || !Array.isArray(preview.rows) || !Array.isArray(preview.problems)) {
      throw new Error("Deck Lab didn't receive a complete import preview. Preview the file again.");
    }
    if (preview.repeat_imports !== undefined && (!Array.isArray(preview.repeat_imports) ||
        !preview.repeat_imports.every(item => typeof item?.name === "string" && item.name))) {
      throw new Error("The import history could not be checked.");
    }
    return preview;
  }
  const current = () => seq === ctx.seq && colImportHere(ctx);
  try {
    let preview = await read(checkSource);
    if (!current()) return;
    if (baseline && !Array.isArray(preview.repeat_imports)) throw new Error("The import history could not be checked.");
    const repeats = preview.repeat_imports || [];
    if (baseline && repeats.some(item => !baseline.includes(colImportHistoryKey(item)))) {
      if (attempt) {
        delete ctx.scanDraft.unconfirmedImport;
        const found = ctx.scanDraft.matchedImport = {source:checkSource, repeats};
        showMatchedScanImport(ctx, found);
        return;
      }
      clear(ctx.message).append(el("p", { class: "box box-info", role: "status",
        text: "A new matching upload is in the import history. Check the current collection before importing these copies again." }));
      add(ctx.area, [colRepeatImportWarning(repeats)]);
      if (ctx.scanned) {
        const view = el("a", {href: colHash(cv.space), target: "_blank", rel: "noopener", text: "View collection in a new tab"});
        ctx.area.append(el("p", {}, view));
        sheetActions(ctx.sheet, [colImportBack(ctx)]);
        view.focus();
        return;
      }
      sheetActions(ctx.sheet, [{ text: "Close", onclick: () => ctx.sheet.dismiss() },
        { text: "View collection", kind: "primary", onclick: () => {
          if (!colImportHere(ctx)) return;
          invalidateLibrary();
          ctx.sheet.close();
          colReload(cv);
        } }]);
      ctx.sheet.foot.querySelector(".btn-primary")?.focus();
      return;
    }
    // Back can change the CSV. Check the submitted bytes first and review
    // the edits against that same collection revision before enabling Add.
    if (checkSource.text !== text || checkSource.filename !== filename) {
      const checkedSha = preview.sha256;
      preview = await read(source);
      if (!current()) return;
      if (preview.sha256 !== checkedSha) throw new Error("The collection changed. Check import history again.");
    }
    if (attempt) delete ctx.scanDraft.unconfirmedImport;
    if (matched && matched.additionalText !== text) { showMatchedScanImport(ctx, matched); return; }
    if (!colImportDraftMatches(ctx)) return;
    ctx.preview = preview;
    clear(ctx.message);
    drawImportPreview(ctx);
    if (document.activeElement === focused || document.activeElement === document.body) {
      const summary = ctx.area.querySelector(".col-import-summary");
      if (summary) { summary.setAttribute("tabindex", "-1"); summary.focus(); }
    }
  } catch (error) {
    if (seq !== ctx.seq || !colImportHere(ctx)) return;
    clear(ctx.message).append(el("div", { class: "box box-crit", role: "alert" }, el("p", { text: error.message })));
    sheetActions(ctx.sheet, [colImportBack(ctx), colImportRetry(ctx, baseline)]);
    ctx.sheet.foot.querySelector(".btn-primary")?.focus();
  }
}

function colImportHere(ctx) {
  return !ctx.sheet.closed && colActive(ctx.cv) && ctx.cv.editable && canEditSpace(ctx.cv.space)
    && (!ctx.scanDraft?.cameraSession || colScanHere(ctx.scanDraft));
}

function colImportDraftMatches(ctx) {
  if (!ctx.scanDraft?.cameraSession || (!ctx.scanDraft.unsure.length && ctx.source?.text === colScanCsv(ctx.scanDraft.pending))) return true;
  ctx.preview = null;
  clear(ctx.area);
  clear(ctx.message).append(el("p", {class:"box box-warn", role:"alert",
    text:"The scanned list changed. Go back and review the current copies."}));
  sheetActions(ctx.sheet, [colImportBack(ctx)]);
  return false;
}

/** A matching save stays with the physical batch across Back. Only an edited
 * list explicitly confirmed as additional copies may continue to a new preview. */
function showMatchedScanImport(ctx, matched) {
  const source = ctx.source, draft = ctx.scanDraft;
  const edited = matched.source.text !== source.text;
  const here = event => colImportHere(ctx) && !ctx.busy && ctx.source === source &&
    ctx.sheet.foot.contains(event.currentTarget) && draft.matchedImport === matched && colImportDraftMatches(ctx);
  const view = el("a", {href:colHash(ctx.cv.space), target:"_blank", rel:"noopener", text:"View collection in a new tab"});
  clear(ctx.message).append(el("p", {class:"box box-info", role:"status",
    text:"A new matching upload is in the import history. Check the collection for the copies you submitted."}));
  add(clear(ctx.area), [colRepeatImportWarning(matched.repeats), el("p", {}, view)]);
  sheetActions(ctx.sheet, [colImportBack(ctx), edited ? {
    text:"My edited list contains only additional copies", kind:"primary", onclick:event => {
      if (!here(event)) return;
      matched.additionalText = source.text;
      previewImport(ctx, source.filename, source.text, source.scanStartedAt);
    }
  } : {
    text:"Finish this Add batch", kind:"primary", onclick:event => {
      if (!here(event)) return;
      ctx.sheet.close();
      invalidateLibrary();
      const refresh = () => { if (colActive(ctx.cv)) colReload(ctx.cv); };
      if (draft.cameraSession) draft.cameraSession.savedImport(draft, refresh);
      if (!document.querySelector("dialog[open]")) refresh();
    }
  }]);
  view.focus();
}

function colImportHistoryKey(item) {
  return JSON.stringify([item.name, item.imported_at, item.imported_by]);
}

function colImportRetry(ctx, repeats = null) {
  const source = ctx.source;
  if (!source) return null;
  return { text: repeats ? "Check import history" : "Preview again", kind: "primary", onclick: event => {
    if (event.currentTarget.isConnected && ctx.source === source) {
      previewImport(ctx, source.filename, source.text, source.scanStartedAt, repeats);
    }
  } };
}

function colImportBack(ctx) {
  return colScanBack(ctx) || {text: "Cancel", value: "cancel", onclick: () => ctx.sheet.dismiss()};
}

function colImportPrinting(row) {
  return colPrinting(row) + (row.finish === "nonfoil" ? " · Non-foil" : "");
}

/** Each source line keeps its exact printing and quantity together at phone widths. */
function colImportPreviewTable(sources, showLine = true) {
  return el("div", {class: "col-import-table", role: "region", "aria-label": "Card import preview", tabindex: 0},
    el("table", {class: "data"}, el("thead", {}, el("tr", {},
      showLine ? el("th", {scope: "col", class: "col-import-line", text: "Line"}) : null,
      el("th", {scope: "col", text: "Card and printing"}), el("th", {scope: "col", text: "Qty"}))),
    el("tbody", {}, sources.map(({row, line, problem}) => el("tr", {class: problem !== null ? "col-problem" : null},
      showLine ? el("td", {text: String(line ?? "–")}) : null,
      el("td", {}, el("strong", {text: row.name || "Name not recorded"}),
        el("span", {text: colImportPrinting(row)}), el("small", {text: colRowFacts(row)}),
        problem !== null ? el("span", {text: problem || "Problem row"}) : null),
      el("td", {class: "num", text: String(row.quantity ?? "–")}))))));
}

function drawImportPreview(ctx) {
  const p = ctx.preview;
  if (ctx.scanned) return drawScannedAdditions(ctx, p);
  const problems = p.problems || [];
  const bad = new Map(problems.map((x) => [x.line, x.message || "Problem row"]));
  const rows = p.rows || [];
  const adds = p.adds || { rows: 0, cards: 0 };
  const skip = rows.filter((r) => bad.has(r.line)).length || problems.length;
  const count = `${plural(adds.cards || 0, "card")} to add`;
  clear(ctx.area);
  add(ctx.area, [
    colRepeatImportWarning(p.repeat_imports),
    el("p", { class: "col-import-summary" }, `${p.format ? `Read as ${p.format}. ` : ""}${count}, in ${plural(adds.rows || 0, "row")}.`,
      p.dropped_basics ? ` ${plural(p.dropped_basics, "plain basic land")} left out (they aren't recorded).` : ""),
    problems.length ? el("div", { class: "box box-warn col-import-problems" },
      el("h3", { text: `${plural(problems.length, "problem")}` }),
      el("ul", {}, problems.map((x) => el("li", { text: x.line ? `Line ${x.line}: ${x.message}` : x.message })))) : null,
    rows.length ? colImportPreviewTable(rows.map(row => ({row, line: row.line, problem: bad.get(row.line) ?? null}))) : null]);
  const cards = adds.cards || 0;
  const actions = [colImportBack(ctx)];
  if (cards > 0 && !problems.length) {
    actions.push({ text: `Import ${plural(cards, "card")}`, kind: "primary", value: "import", onclick: () => applyImport(ctx, false) });
  } else if (cards > 0) {
    actions.push({ text: `Skip ${plural(skip, "row")} with problems and import ${plural(cards, "card")}`, kind: "primary",
      value: "import", onclick: () => applyImport(ctx, true) });
    ctx.area.append(el("p", {class: "sub", text: "Or fix the file and choose it again to import every row."}));
  } else {
    ctx.area.append(emptyBox("There's nothing in this file to add.",
      ctx.input ? el("button", { type: "button", class: "btn", text: "Choose another file",
        onclick: () => { if (!ctx.busy && !ctx.sheet.closed) ctx.input.click(); } }) : null));
  }
  sheetActions(ctx.sheet, actions);
}

function drawScannedAdditions(ctx, p) {
  const count = p.adds.cards, changes = p.scan_changes;
  const ready = Array.isArray(changes) && changes.length === p.adds.rows && changes.every(row =>
    row && Number.isSafeInteger(row.before_quantity) && row.before_quantity >= 0
      && Number.isSafeInteger(row.after_quantity) && row.after_quantity > row.before_quantity && Array.isArray(row.changed_fields))
    && changes.reduce((n, row) => n + row.after_quantity - row.before_quantity, 0) === count;
  const back = colImportBack(ctx);
  ctx.confirmExisting = null;
  clear(ctx.area);
  if (!ready) {
    ctx.area.append(el("p", {class: "box box-warn", text: "The collection changes could not be checked. Please go back to the scanned list or preview again."}));
    sheetActions(ctx.sheet, [back, colImportRetry(ctx)]);
    return;
  }
  const overlap = changes.filter(row => row.before_quantity > 0);
  const extra = overlap.reduce((n, row) => n + row.after_quantity - row.before_quantity, 0);
  add(ctx.area, [colRepeatImportWarning(p.repeat_imports), el("p", {class: "col-import-summary", text:
    `${plural(count, "copy", "copies")} to add to ${colWhose(ctx.cv.space)}.`
    + (p.dropped_basics ? ` ${plural(p.dropped_basics, "plain basic land")} left out.` : "")}),
    p.problems.length ? el("div", {class: "box box-warn"}, el("p", {text:
      "These rows cannot be added. You can go back to the scanned list to fix them."}),
      el("ul", {}, p.problems.map(issue => el("li", {text: issue.message})))) : null,
    changes.length ? el("ul", {class: "col-import-source-list", "aria-label": "Owned quantities after adding"}, changes.map(row =>
      el("li", {}, el("strong", {text: row.name}), el("span", {text: colImportPrinting(row)}),
        el("span", {text: `${row.before_quantity} owned → ${row.after_quantity} after adding`}),
        row.changed_fields.length ? el("small", {text: `Adding these copies also changes the recorded ${row.changed_fields.join(", ")}.`}) : null))) : null]);
  const actions = () => sheetActions(ctx.sheet, [back, count ? {
    text: (p.problems.length ? `Skip ${plural(p.problems.length, "problem row")} and add ` : "Add ")
      + `${plural(count, "copy", "copies")} to collection`,
    kind: "primary", value: "import", disabled: !!overlap.length && !ctx.confirmExisting?.checked,
    onclick: event => {
      if (ctx.preview === p && ctx.sheet.foot.contains(event.currentTarget)) applyImport(ctx, !!p.problems.length);
    }
  } : null]);
  if (overlap.length) {
    const confirm = ctx.confirmExisting = el("input", {type: "checkbox", onchange: () => {
      if (colImportHere(ctx) && !ctx.busy && ctx.preview === p) actions();
    }});
    ctx.area.append(el("div", {class: "box box-warn"},
      el("p", {text: `${plural(extra, "scanned copy", "scanned copies")} will increase quantities for ${plural(overlap.length, "printing")} you already own.`}),
      el("label", {class: "choice"}, confirm, "These are additional physical copies.")));
  }
  actions();
}

/** Only the successful import knows how many physical copies were saved. The scan's clock
 * includes setup, recognition, corrections, review, retries and the write itself. */
function colScanImportRate(startedAt, answer) {
  const copies = answer.added?.cards;
  const elapsed = Date.now() - startedAt;
  if (!Number.isFinite(startedAt) || !(elapsed > 0) || answer.ok !== true ||
      !Number.isSafeInteger(copies) || copies < 1) return "";
  const perHour = copies * 3600000 / elapsed;
  const pace = perHour < 1 ? "under 1 saved copy" : plural(Math.round(perHour), "saved copy", "saved copies");
  return ` Scan to import took ${durationWords(elapsed / 1000)} (${pace}/hour).`;
}

async function applyImport(ctx, skipProblems) {
  const cv = ctx.cv;
  if (ctx.busy || !ctx.preview?.sha256 || !colImportHere(ctx)) return;
  if (ctx.scanned && (!colImportDraftMatches(ctx) || ctx.scanDraft?.unconfirmedImport ||
      (ctx.scanDraft?.matchedImport && ctx.scanDraft.matchedImport.additionalText !== ctx.source?.text) ||
      [...document.querySelectorAll("dialog[open]")].at(-1) !== ctx.sheet.dialog || document.hidden)) return;
  if (ctx.scanned && (!ctx.sheet.foot.querySelector('[data-action="import"]') || ctx.confirmExisting && !ctx.confirmExisting.checked)) return;
  const reviewed = ctx.preview, selection = ctx.seq;
  const here = () => colImportHere(ctx) && selection === ctx.seq && ctx.preview === reviewed;
  const body = { space: cv.space, token: reviewed.token, sha256: reviewed.sha256 };
  if (ctx.confirmExisting?.checked) body.confirm_existing = true;
  if (skipProblems) body.skip_problems = true;
  const controls = [...ctx.sheet.foot.querySelectorAll("button"), ctx.sheet.dialog.querySelector(".sheet-close"), ctx.input]
    .filter(Boolean).map(control => ({ control, disabled: control.disabled }));
  const trigger = document.activeElement;
  ctx.busy = true;
  for (const { control } of controls) control.disabled = true;
  clear(ctx.message).append(loadingBox("Importing…"));
  let answer;
  try {
    answer = await apiWrite("/api/collection/import/apply", body);
    if (answer?.ok !== true || typeof answer.sha256 !== "string" || !answer.sha256.trim() ||
        !Number.isSafeInteger(answer.added?.cards) || answer.added.cards < 1 ||
        !Number.isSafeInteger(answer.added.rows) || answer.added.rows < 0 ||
        (ctx.scanned && (answer.added.cards !== reviewed.adds.cards || answer.added.rows > reviewed.adds.rows))) {
      throw new ApiError(0, "Deck Lab didn't receive the saved import details.");
    }
  } catch (error) {
    if (!here()) return;
    const status = error?.status;
    const uncertain = !Number.isInteger(status) || status === 0 || status === 408 || status >= 500 || (status >= 200 && status < 300);
    const stale = status === 410 || (status === 409 && (error.data?.repreview_required || error.data?.sha256));
    if (uncertain || stale) {
      ctx.preview = null;
      clear(ctx.area);
      const repeats = uncertain ? (reviewed.repeat_imports || []).map(colImportHistoryKey) : null;
      if (uncertain && ctx.scanDraft) ctx.scanDraft.unconfirmedImport = {source: ctx.source, repeats};
      sheetActions(ctx.sheet, [colImportBack(ctx), colImportRetry(ctx, repeats)]);
      ctx.sheet.foot.querySelector(".btn-primary")?.focus();
    }
    clear(ctx.message).append(el("p", { class: "box box-crit", role: "alert",
      text: uncertain ? "The import could not be confirmed. Check import history before trying again." : error.message }));
    return;
  } finally {
    ctx.busy = false;
    for (const { control, disabled } of controls) if (control.isConnected) control.disabled = disabled;
    if (trigger?.isConnected && document.activeElement === document.body) trigger.focus();
  }
  const current = here();
  ctx.sheet.close();
  cv.rows = null;
  cv.sha256 = answer.sha256;
  invalidateLibrary();
  const added = answer.added;
  const words = `Imported ${plural(added.cards, "card")} (${plural(added.rows, "row")}).`
    + (answer.skipped ? ` ${plural(answer.skipped, "row")} with problems skipped.` : "")
    + colScanImportRate(ctx.source?.scanStartedAt, answer);
  const refresh = () => {
    if (colActive(cv) && !document.querySelector("dialog[open]"))
      colReload(cv, words, colFilingSnapshot(answer, cv), true, !!ctx.scanned);
  };
  if (current && ctx.scanDraft?.cameraSession) ctx.scanDraft.cameraSession.savedImport(ctx.scanDraft, refresh);
  if (current && !document.querySelector("dialog[open]")) refresh();
  else if (state.profile?.id === cv.profile) toast(words);
}
