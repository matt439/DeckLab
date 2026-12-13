/* One native dialog and Back entry for the scanner. A parked batch keeps its
 * original form, pending reviews and event handlers outside the document. */
"use strict";

function createCameraSessionSheet({onDismiss, onBatchClose, onClose}) {
  const batches = new Map();
  let visible = null, serial = 0;
  const native = colOpenSheet("Scan", {wide: true, onClose: result => {
    try { onClose?.(result); }
    finally { for (const sheet of [...batches.keys()]) dispose(sheet); }
  }});
  const {dialog} = native;
  const prefix = native.heading.id;
  const close = dialog.querySelector(".sheet-close");
  native.beforeDismiss = () => onDismiss ? onDismiss(visible) : visible?.beforeDismiss?.();

  function create(title, opts = {}) {
    const heading = el("h2", {id: prefix + "-batch-" + ++serial, text: title});
    const body = el("div", {class: "sheet-body"});
    const foot = el("div", {class: "sheet-foot"});
    const inner = el("div", {class: "sheet-inner"}, el("div", {class: "sheet-head"}, heading), body, foot);
    const sheet = {
      dialog, heading, body, foot, closed: false, result: null,
      get entry() { return native.entry; },
      dismiss() { if (sheet === visible && !sheet.closed) native.dismiss(); },
      close(result) {
        if (sheet !== visible || sheet.closed) return;
        if (result !== undefined) sheet.result = result;
        onBatchClose(sheet, sheet.result);
      },
    };
    batches.set(sheet, {inner, onClose: opts.onClose});
    return sheet;
  }

  function show(sheet) {
    const batch = batches.get(sheet);
    if (!batch || native.closed || visible === sheet) return;
    const restoreFocus = dialog.contains(document.activeElement);
    visible = sheet;
    // Move the original Close button so Escape, header, backdrop and browser
    // Back all use the same native dismissal and history handling.
    sheet.heading.parentNode.append(close);
    dialog.replaceChildren(batch.inner);
    dialog.classList.toggle("sheet-confirm", Boolean(sheet.confirmingDiscard?.()));
    dialog.setAttribute("aria-labelledby", sheet.heading.id);
    if (restoreFocus) close.focus({preventScroll: true});
  }

  function dispose(sheet) {
    const batch = batches.get(sheet);
    if (!batch) return;
    batches.delete(sheet);
    sheet.closed = true;
    if (visible === sheet) visible = null;
    batch.inner.remove();
    batch.onClose?.(sheet.result);
  }

  return {native, create, show, dispose};
}
