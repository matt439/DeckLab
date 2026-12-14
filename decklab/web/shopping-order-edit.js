/* Correct an order's record or a pending component. Every change has its
 * own preview; the server-issued token is the only input accepted by Save. */
"use strict";

function shopMayEditOrder(view) {
  return !!view && isAdminProfile() && mayDo("orders") && seesHomeInventory(state.may)
    && typeof view.data.queue_revision === "string" && !!view.data.queue_revision;
}

function shopOrderEditButton(order, view) {
  if (!shopMayEditOrder(view)) return null;
  return el("button", {type: "button", class: "btn btn-quiet shop-order-edit shop-queue-write",
    text: "Edit order…", "aria-label": `Edit ${shopOrderTitle(order)}`,
    onclick: () => shopOrderEditSheet(order, view)});
}

/** The record may be corrected after arrival; checks can change only while pending. */
function shopOrderEditSheet(order, view) {
  if (!shopMayEditOrder(view) || !shopQueueActive(view) || view.busy || view.stale) return null;
  const inputs = {}, form = el("form", {class: "shop-order-form"});
  const original = {seller: order.seller || "", ordered_on: order.ordered_on || "", notes: order.notes || ""};
  const changed = () => Object.fromEntries(Object.keys(original).filter(key => inputs[key].value !== original[key]).map(key =>
    [key, inputs[key].value]));
  const edit = shopOrderChangeSheet(order, view, "Edit order", form, () => {
    const values = changed();
    if (!Object.keys(values).length) throw new Error("No order details have changed.");
    return {action: "record", values};
  });
  const changeCheck = (component, number = null) => {
    if (Object.keys(changed()).length) {
      edit.problem("Save or undo the order details before changing arrival checks.");
      return;
    }
    shopOrderCheckSheet(order, component, view, number);
  };
  const changeComponent = (component, extra = false) => {
    if (Object.keys(changed()).length) {
      edit.problem("Save or undo the order details before changing a component.");
      return;
    }
    if (extra) shopOrderExtraSheet(order, component, view);
    else if (component.kind === "product") shopOrderProductSheet(order, component, view);
  };
  const destructiveChange = (component = null) => {
    if (Object.keys(changed()).length) {
      edit.problem("Save or undo the order details before cancelling a part or removing the order.");
      return;
    }
    if (component) shopOrderCancelSheet(order, component, view);
    else shopOrderRemoveSheet(order, view);
  };
  const field = (where, key, label, tag, props) => {
    const input = el(tag, {id: `change-${key}-${edit.sheet.heading.id}`, "data-order-change-field": key, ...props});
    inputs[key] = input;
    where.append(el("label", {class: "field", for: input.id}, el("span", {text: label}), input));
    return input;
  };
  const grid = el("div", {class: "shop-order-grid"});
  field(grid, "seller", "Seller (if known)", "input", {type: "text", maxlength: 200, value: order.seller || ""});
  field(grid, "ordered_on", "Order date (if known)", "input", {type: "date", value: order.ordered_on || ""});
  form.append(el("p", {class: "sub", text: shopOrderTitle(order)}), grid);
  const notes = field(form, "notes", "Delivery notes", "input", {type: "text", maxlength: 2000});
  notes.value = order.notes || "";
  for (const component of order.components || []) {
    if (component.status !== "pending") continue;
    const checks = component.checks || [];
    form.append(el("section", {class: "shop-order-section", "data-order-check-component": component.id},
      el("h3", {text: shopComponentWords(component)}),
      el("p", {class: "sub", text: checks.length ? "Checks on arrival" : "No arrival checks recorded."}),
      checks.length ? el("ol", {}, checks.map((text, index) => el("li", {},
        el("span", {text}), " ", el("button", {type: "button", class: "btn btn-quiet",
          text: "Withdraw…", "aria-label": `Withdraw check ${index + 1}: ${text}`,
          onclick: () => changeCheck(component, index + 1)})))) : null,
      el("div", {class: "actions"},
        el("button", {type: "button", class: "btn btn-quiet", text: "Add check…",
          onclick: () => changeCheck(component)}),
        component.kind === "product" && component.edit_product
          ? el("button", {type: "button", class: "btn btn-quiet", text: "Correct product…",
            onclick: () => changeComponent(component)}) : null,
        ["cards", "product"].includes(component.kind) && typeof component.extra_copies === "boolean"
          ? el("button", {type: "button", class: "btn btn-quiet", text: component.extra_copies ? "Unmark additional copies…" : "Confirm additional copies…",
            onclick: () => changeComponent(component, true)}) : null,
        ["cards", "tokens", "product"].includes(component.kind) ? el("button", {type: "button", class: "btn btn-quiet",
          text: "Cancel part…", "aria-label": `Cancel part ${component.id}`, onclick: () => destructiveChange(component)}) : null)));
  }
  const received = (order.components || []).some(component => component.status === "received");
  form.append(el("section", {class: "shop-order-section"}, el("h3", {text: "Recorded by mistake?"}),
    el("p", {class: "field-hint", text: received ? "An order cannot be removed once any part has been received."
      : "Remove an order recorded by mistake. Recorded fulfilled quantities return to To buy in the same change."}),
    el("button", {type: "button", class: "btn btn-danger btn-quiet", text: "Remove order…", disabled: received,
      "data-order-locked": received ? "true" : "false", onclick: () => destructiveChange()})));
  edit.bind();
  return edit.sheet;
}

function shopOrderCancelSheet(order, component, view) {
  if (!shopMayEditOrder(view) || !shopQueueActive(view) || view.busy || view.stale || component.status !== "pending"
      || !["cards", "tokens", "product"].includes(component.kind)) return null;
  return shopOrderEndSheet(order, view, component);
}

function shopOrderRemoveSheet(order, view) {
  if (!shopMayEditOrder(view) || !shopQueueActive(view) || view.busy || view.stale
      || (order.components || []).some(component => component.status === "received")) return null;
  return shopOrderEndSheet(order, view);
}

/** Cancellation keeps its record; removal is for an order entered by mistake. */
function shopOrderEndSheet(order, view, component = null) {
  const removing = !component, form = el("form", {class: "shop-order-form"});
  const reason = el("input", {type: "text", maxlength: 2000, required: true, "data-order-change-field": "reason"});
  const restore = removing ? null : el("input", {type: "checkbox", checked: true, "data-order-change-field": "restore_queue"});
  const edit = shopOrderChangeSheet(order, view, removing ? "Remove order" : "Cancel order part", form, () => {
    if (!reason.value.trim()) throw new Error(removing ? "Enter why this order should be removed." : "Enter why this part is being cancelled.");
    return removing ? {action: "remove", reason: reason.value.trim()}
      : {action: "cancel", component: component.id, reason: reason.value.trim(), restore_queue: restore.checked};
  }, {saveText: removing ? "Remove order" : "Cancel part", saveKind: "danger btn-primary",
    busyText: removing ? "Removing…" : "Cancelling…", retainResult: true});
  reason.id = `order-reason-${edit.sheet.heading.id}`;
  form.append(el("p", {text: shopOrderTitle(order)}),
    el("p", {text: removing ? "Remove this record, its parts and any never-received product. Its cards will stop counting as on the way."
      : `${shopComponentWords(component)} will be kept as cancelled and will stop counting as on the way.`}),
    el("label", {class: "field", for: reason.id}, el("span", {text: "Reason"}), reason));
  if (restore) form.append(el("label", {class: "choice"}, restore,
    el("span", {text: "Put this part's recorded fulfilled quantities back on To buy."})));
  else form.append(el("p", {text: "Its recorded fulfilled quantities will return to To buy in the same change."}));
  form.append(el("p", {class: "field-hint", text: "Preview shows the exact queue rows affected. Older orders without fulfilment records need a manual queue review; no quantities are guessed."}));
  edit.bind();
  return edit.sheet;
}

/** A check is a separate operation, so it cannot also save unfinished record edits. */
function shopOrderCheckSheet(order, component, view, number = null) {
  if (!shopMayEditOrder(view) || !shopQueueActive(view) || view.busy || view.stale || component.status !== "pending") return null;
  const form = el("form", {class: "shop-order-form"});
  const input = number === null ? el("input", {type: "text", maxlength: 2000, "data-order-change-field": "check"}) : null;
  const edit = shopOrderChangeSheet(order, view, number === null ? "Add arrival check" : "Withdraw arrival check", form, () => {
    if (number !== null) return {action: "checks", component: component.id, withdraw: [number]};
    const text = input.value.trim();
    if (!text) throw new Error("Enter the check to add.");
    return {action: "checks", component: component.id, add: [text]};
  });
  form.append(el("p", {text: `${shopOrderTitle(order)} · ${shopComponentWords(component)}`}));
  if (input) {
    input.id = `arrival-check-${edit.sheet.heading.id}`;
    form.append(el("label", {class: "field", for: input.id}, el("span", {text: "Check on arrival"}), input));
  } else {
    form.append(el("p", {text: `Check ${number}: ${component.checks[number - 1]}`}),
      el("p", {class: "field-hint", text: "Withdraw a check added by mistake. The receipt verifies checks when the delivery arrives."}));
  }
  edit.bind();
  return edit.sheet;
}

/** Share request, stale-state and picker lifecycle across every order correction. */
function shopOrderChangeSheet(order, view, title, form, values, options = {}) {
  const expect = view.data.queue_revision;
  const sheet = shopTrackQueueSheet(openSheet({title, wide: true, onClose: () => {
    sequence++; preview = null; if (picker) picker.close();
    if (saved || refreshOnClose) setTimeout(refreshOrders, 0);
  }}), view);
  const previewBox = el("div", {class: "shop-order-preview", hidden: true, "aria-live": "polite"});
  const error = el("div", {class: "form-error", role: "alert", tabindex: "-1", hidden: true});
  const acceptedControls = new WeakMap();
  let preview = null, previewBody = "", sequence = 0, busyNow = false, applying = false,
    picking = false, picker = null, saved = false, refreshed = false, refreshOnClose = false;
  const alive = () => !sheet.closed && shopQueueActive(view) && shopMayEditOrder(view);
  const available = () => alive() && !saved && !busyNow && !picking && !view.busy && !view.stale;
  const payload = () => ({expect, order: order.id, ...values()});
  const problem = words => {error.textContent = words; error.hidden = false; error.focus();};
  sheet.beforeDismiss = () => !applying;
  sheet.queueError = error;
  function actions() {
    sheet.dialog.querySelector(".sheet-close").disabled = applying;
    if (saved) {sheetActions(sheet, [{text: "Done", kind: "primary", onclick: () => sheet.close()}]); shopSheetBusy(sheet, false); return;}
    sheetActions(sheet, [{text: "Cancel", disabled: busyNow || picking, onclick: () => sheet.close()},
      preview ? {text: "Back to edit", disabled: busyNow || view.busy, onclick: () => {
        invalidate(); error.hidden = true;
        (form.querySelector("input") || form.querySelector("textarea") || form.querySelector("select") || sheet.heading).focus();
      }} : null,
      {text: preview ? options.saveText || "Save change" : "Preview change", kind: preview ? options.saveKind || "primary" : "primary", disabled: busyNow || picking || view.busy || view.stale,
        onclick: () => preview ? save() : review()}]);
    shopSheetBusy(sheet, busyNow, preview ? options.busyText || "Saving…" : "Previewing…");
  }
  function invalidate() {
    if (saved) return;
    sequence++; preview = null; previewBody = "";
    previewBox.hidden = true; form.hidden = false; actions();
  }
  sheet.queueBusy = () => {
    for (const tag of ["input", "textarea", "button", "select"])
      form.querySelectorAll(tag).forEach(control => {control.disabled = busyNow || picking || view.busy || view.stale || control.dataset.orderLocked === "true";});
    actions();
  };
  function setBusy(value) {busyNow = value; shopQueueBusy(view, value);}
  function refreshOrders() {
    if (refreshed || !shopQueueActive(view)) return;
    refreshed = true; shopCloseQueueSheets(view); route();
  }
  function conflictRefresh(unconfirmed = false) {
    if (!view.stale) return;
    refreshOnClose = true;
    if (unconfirmed) error.append(el("button", {type: "button", class: "btn btn-quiet", text: "Check current order",
      onclick: event => checkCurrentOrder(event.currentTarget)}));
    error.append(el("button", {type: "button", class: "btn btn-quiet", text: "Refresh Shopping",
      onclick: () => {if (alive() && !busyNow) refreshOrders();}}));
  }
  async function checkCurrentOrder(button) {
    if (!alive() || busyNow || view.busy || !view.stale || !button.isConnected) return;
    setBusy(true); button.disabled = true;
    try {
      const fresh = await api("/api/shopping", {wakeHop: false});
      if (!alive()) return;
      if (fresh?.inventory_stale || !fresh?.queue_revision || !Array.isArray(fresh.orders)) throw new Error("The current orders are unavailable.");
      if (fresh.queue_revision === expect && fresh.orders.some(item => item.id === order.id)) {
        view.stale = false; refreshOnClose = false;
        problem("The order is unchanged. Preview the retained change again before saving.");
      } else {
        problem("Shopping has changed. Refresh Shopping to inspect the latest orders before making another change.");
        conflictRefresh();
      }
    } catch (failure) {
      if (alive()) {problem(`The current order couldn't be checked: ${failure.message}`); conflictRefresh(true);}
    } finally {setBusy(false);}
  }
  async function review() {
    if (!available()) return;
    let body;
    try {body = payload();} catch (failure) {problem(failure.message); return;}
    const original = JSON.stringify(body), seq = ++sequence;
    preview = null; previewBody = ""; error.hidden = true; setBusy(true);
    try {
      const answer = await apiWrite("/api/shopping/order/change/preview", body);
      if (!alive() || seq !== sequence || original !== JSON.stringify(payload())) return;
      if (!answer.preview || answer.revision !== expect) throw new Error("The preview was incomplete. Preview the change again.");
      preview = answer.preview; previewBody = original;
      clear(previewBox).append(shopOrderChangePreview(answer, body, false));
      previewBox.hidden = false; form.hidden = true; previewBox.querySelector("h3").focus();
    } catch (failure) {
      if (alive()) {
        if (failure.status === 409) view.stale = true;
        problem(`The change couldn't be previewed: ${failure.message}`); conflictRefresh();
      }
    } finally {if (alive()) setBusy(false); else shopQueueBusy(view, false);}
  }
  async function save() {
    if (!available() || !preview) return;
    try {
      if (previewBody !== JSON.stringify(payload())) {invalidate(); problem("The change was edited. Preview it again before saving."); return;}
    } catch (failure) {invalidate(); problem(failure.message); return;}
    const token = preview, signedBody = JSON.parse(previewBody);
    let unconfirmed = false;
    error.hidden = true; applying = true; setBusy(true);
    try {
      const answer = await apiWrite("/api/shopping/order/change/apply", {preview: token});
      unconfirmed = true;
      if (answer?.saved !== true) throw new Error("No saved receipt");
      unconfirmed = false;
      invalidateLibrary();
      if (!alive()) {
        refreshOrders();
        return;
      }
      preview = null;
      if (options.retainResult) {
        const result = shopOrderChangePreview(answer, signedBody, true);
        saved = true; error.hidden = true; form.hidden = true; previewBox.hidden = false;
        clear(previewBox).append(result);
        actions(); result.querySelector("h3").focus(); return;
      }
      toast("Order updated.");
      refreshOrders();
    } catch (failure) {
      unconfirmed ||= !failure.status || failure.status === 408 || failure.status >= 500 ||
        (failure.status >= 200 && failure.status < 300);
      if (unconfirmed) invalidateLibrary();
      if (alive()) {
        invalidate(); if (failure.status === 409 || unconfirmed) view.stale = true;
        problem(unconfirmed
          ? "The save couldn't be confirmed. Check the current order before making another change."
          : `The change couldn't be saved: ${failure.message}. ${view.stale ? "Refresh Shopping before making another change." : "Preview it again before saving."}`);
        conflictRefresh(unconfirmed);
      } else if (unconfirmed || failure.status === 409) refreshOrders();
    } finally {applying = false; setBusy(false);}
  }
  sheet.body.append(form, previewBox, error);
  form.addEventListener("submit", event => {event.preventDefault(); review();});
  return {sheet, problem, alive, available, invalidate, async printing(name, current) {
    if (!available()) return null;
    invalidate(); picking = true; sheet.queueBusy();
    try {
      const picked = await pickPrinting(name, {current, title: `Ordered printing of ${name}`, onOpen: opened => {
        picker = shopTrackQueueSheet(opened, view);
        if (!alive()) picker.close();
      }});
      return alive() && !view.stale ? picked : null;
    } catch (failure) {
      if (alive()) problem(`The printing picker couldn't open: ${failure.message}`);
      return null;
    } finally {picker = null; picking = false; if (alive()) sheet.queueBusy();}
  }, bind() {
    for (const tag of ["input", "textarea", "select"]) for (const input of form.querySelectorAll(tag)) {
      if (acceptedControls.has(input)) continue;
      const value = () => ["checkbox", "radio"].includes(input.getAttribute("type")) ? Boolean(input.checked) : input.value;
      acceptedControls.set(input, value());
      const changed = () => {
        const next = value();
        if (next === acceptedControls.get(input)) return;
        acceptedControls.set(input, next); invalidate();
      };
      input.addEventListener("input", changed); input.addEventListener("change", changed);
    }
    actions(); sheet.heading.focus();
  }};
}

function shopOrderExtraSheet(order, component, view) {
  if (!shopMayEditOrder(view) || !shopQueueActive(view) || view.busy || view.stale || component.status !== "pending"
      || !["cards", "product"].includes(component.kind) || typeof component.extra_copies !== "boolean") return null;
  const undo = component.extra_copies, form = el("form", {class: "shop-order-form"});
  const edit = shopOrderChangeSheet(order, view, undo ? "Unmark additional copies" : "Confirm additional copies", form,
    () => ({action: "extra_copies", component: component.id, undo}));
  form.append(el("p", {text: `${shopOrderTitle(order)} · ${shopComponentWords(component)}`}),
    el("p", {text: undo ? "Remove the confirmation that this delivery contains additional physical copies. Deck Lab will again check whether these cards may already have been added to the collection."
      : "Confirm that this delivery contains additional physical copies, beyond copies already in the collection. Only confirm this when these are more cards, rather than the same cards already added to the collection."}),
    el("p", {class: "field-hint", text: "This changes how pending cards count as on the way. It does not receive the delivery or add cards to the collection."}));
  edit.bind();
  return edit.sheet;
}

/** Quote stored product fields without trimming unknown details or list columns. */
function shopProductCSV(product) {
  const quote = value => {
    const text = String(value ?? "");
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  return [product.columns, ...product.rows.map(row => product.columns.map(key => row[key]))]
    .map(row => row.map(quote).join(",")).join("\n");
}

function shopOrderProductSheet(order, component, view) {
  if (!shopMayEditOrder(view) || !shopQueueActive(view) || view.busy || view.stale || component.status !== "pending"
      || component.kind !== "product" || !component.edit_product) return null;
  const product = component.edit_product, inputs = {}, displayed = {};
  const form = el("form", {class: "shop-order-form"});
  const edit = shopOrderChangeSheet(order, view, "Correct product", form, () => {
    const values = Object.fromEntries(["name", "format", "status", "notes"]
      .filter(key => inputs[key].value !== displayed[key]).map(key => [key, inputs[key].value]));
    const body = {action: "product", component: component.id, values};
    if (inputs.csv.value !== displayed.csv) {
      if (!inputs.csv.value.trim()) throw new Error("Keep a complete product card list, including its basic lands.");
      body.csv = inputs.csv.value;
    }
    if (!Object.keys(values).length && !("csv" in body)) throw new Error("No product details have changed.");
    return body;
  });
  const field = (where, key, label, tag, value, props = {}, children = []) => {
    const input = el(tag, {id: `product-${key}-${edit.sheet.heading.id}`, "data-order-product-field": key, ...props}, children);
    input.value = value;
    inputs[key] = input; displayed[key] = input.value;
    where.append(el("label", {class: "field", for: input.id}, el("span", {text: label}), input));
  };
  form.append(el("p", {text: `${shopOrderTitle(order)} · ${shopComponentWords(component)}`}));
  const grid = el("div", {class: "shop-order-grid"});
  field(grid, "name", "Product name", "input", product.name || "", {type: "text", maxlength: 200});
  field(grid, "format", "Format (optional)", "input", product.format || "", {type: "text", maxlength: 200});
  field(grid, "status", "Status", "select", product.status, {},
    [el("option", {value: "ordered", text: "Ordered"}), el("option", {value: "preordered", text: "Preordered"})]);
  form.append(grid);
  field(form, "notes", "Product notes", "textarea", product.notes || "", {rows: 2, maxlength: 2000});
  field(form, "csv", "Product's complete card list (CSV)", "textarea", shopProductCSV(product), {rows: 8, maxlength: 1000000});
  form.append(el("p", {class: "field-hint", text: "Correct the whole published list, including basic lands. Keep section and deck columns for a product played as decks. Token cards are recorded after inspection on arrival."}),
    el("p", {class: "field-hint", text: "This changes the pending product. Review its resulting list before saving."}));
  edit.bind();
  return edit.sheet;
}

/** Confirmation shows every resulting recorded field, including blank unknowns. */
function shopOrderComponentPreview(component) {
  const box = el("section", {}, el("h4", {text: `Component: ${component.id}`}));
  if (typeof component.extra_copies === "boolean") box.append(el("p", {text: component.extra_copies
    ? "Confirmed as additional physical copies beyond cards already in the collection."
    : "Not confirmed as additional copies; cards already in the collection will be checked."}));
  if (component.product) {
    const details = el("dl", {});
    for (const [key, label] of [["name", "Product name"], ["format", "Format"], ["status", "Status"], ["notes", "Product notes"]])
      details.append(el("dt", {text: label}), el("dd", {text: component.product[key] || "Not recorded"}));
    box.append(details);
  }
  const rows = component.product ? component.product.rows : component.rows;
  if (Array.isArray(rows)) for (const [index, row] of rows.entries()) {
    const details = el("dl", {});
    for (const [key, value] of Object.entries(row)) details.append(el("dt", {text: key.replace(/_/g, " ")}),
      el("dd", {text: value === "" || value === null || value === undefined ? "Not recorded" : String(value)}));
    box.append(el("h4", {text: `Row ${index + 1}`}), details);
  }
  return box;
}

function shopOrderChangePreview(answer, body = null, saved = false) {
  const record = answer.record || {}, box = el("div", {}, el("h3", {tabindex: "-1", text: saved
    ? answer.removed ? "Order removed" : "Order change saved" : "Confirm this change"}),
    el("p", {text: answer.summary}), el("p", {text: answer.order}));
  if (body?.reason) box.append(el("p", {text: `Reason: ${body.reason}`}));
  box.append(el("dl", {}, el("dt", {text: "Seller"}), el("dd", {text: record.seller || "Not recorded"}),
    el("dt", {text: "Order date"}), el("dd", {text: record.ordered_on ? shopDay(record.ordered_on) : "Not recorded"}),
    el("dt", {text: "Delivery notes"}), el("dd", {text: record.notes || "None recorded"})));
  if ((answer.changes || []).length) box.append(el("ul", {}, answer.changes.map(text => el("li", {text}))));
  if (answer.component) box.append(answer.action === "cancel" || body?.action === "cancel"
    ? el("p", {text: `Part ${answer.component.id}: cancelled`}) : shopOrderComponentPreview(answer.component));
  const queue = answer.queue_restoration;
  if (queue) {
    const restored = queue.restored || [], offered = queue.offered || [];
    box.append(el("h4", {text: saved ? "Returned to To buy" : "Queue quantities to return"}));
    if (restored.length) box.append(el("ul", {}, restored.map(row => el("li", {text:
      `${row.quantity} x ${row.name}${row.for ? ` for ${row.for}` : ""} · ${shopPrinting(row)}${row.state ? ` · ${SHOPPING_STATES[row.state] || row.state}` : ""}`}))));
    else box.append(el("p", {text: offered.length ? "No queue quantities will be returned with this choice." : "No recorded queue quantities are available to return."}));
    if (offered.length && !restored.length) box.append(el("h4", {text: "Recorded fulfilled quantities left off the queue"}),
      el("ul", {}, offered.map(row => el("li", {text: `${row.quantity} x ${row.name}${row.for ? ` for ${row.for}` : ""} · ${shopPrinting(row)}`}))));
    if (queue.known === false) box.append(el("p", {class: "note note-warn", text: "This order has no complete fulfilment record. Review To buy manually; no quantities are guessed."}));
    if ((queue.warnings || []).length) add(box, [warningsBox(queue.warnings, saved ? "Queue needs review" : "Check the queue restoration")]);
  }
  for (const part of answer.checks || []) {
    if ((answer.components || []).some(component => component.id === part.component)) continue;
    box.append(el("h4", {text: `Checks on arrival: ${part.component}`}),
    part.checks.length ? el("ol", {}, part.checks.map(text => el("li", {text}))) : el("p", {text: "No checks recorded."}));
  }
  if ((answer.warnings || []).length) add(box, [warningsBox(answer.warnings, saved ? "Saved, with notes" : "Check before saving")]);
  return box;
}
