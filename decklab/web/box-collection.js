/* Sheet-close transition helper shared by collection, scanner and storage audits. */
"use strict";

/** Close first, then wait for this exact sheet entry to land before another route or sheet. */
function boxCollectionAfterSheet(sheet, guard, go) {
  const entry = sheet.entry;
  let done = false, closed = false;
  const stop = () => {
    window.removeEventListener("popstate", landed); window.removeEventListener("hashchange", abandoned);
    sheet.dialog.removeEventListener("close", afterClose);
  };
  const finish = () => {
    if (done) return;
    done = true; stop();
    if (guard() && !document.querySelector("dialog[open]")) go();
  };
  const abandoned = () => { done = true; stop(); };
  const landed = () => {
    if (!guard() || entry && (history.state?.sheet === entry.token || history.state?.pos !== entry.pos - 1)) { abandoned(); return; }
    finish();
  };
  function afterClose() {
    if (closed || !sheet.closed) return;
    closed = true;
    if (!guard()) { abandoned(); return; }
    if (!entry || entry.fromHistory || history.state?.sheet !== entry.token) landed();
    else { window.addEventListener("popstate", landed); window.addEventListener("hashchange", abandoned); }
  }
  sheet.dialog.addEventListener("close", afterClose);
  sheet.close();
  afterClose();
}

/* Compatibility shims for collection.js / collection-cards.js callers (no in-memory box handoff). */
function boxCollectionConsume() {}
function boxCollectionNotice() { return el("div", { hidden: true }); }
function boxCollectionRows() { return true; }
function boxCollectionPrintings() { return true; }
function boxCollectionEditorNote() {}
