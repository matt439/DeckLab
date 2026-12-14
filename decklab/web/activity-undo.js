/* One explicitly reviewed inverse inventory edit. Audit display rows are never write authority. */
"use strict";

const ACTIVITY_UNDO_FIELDS = {
  collection: ["name", "set", "collector_number", "finish", "quantity", "condition", "language", "notes"],
  tokens: ["front", "back", "set", "front_collector_number", "back_collector_number", "finish", "quantity", "front_details", "back_details", "notes"],
  wishlist: ["name", "set", "number", "notes", "source"],
  accessory: ["id", "kind", "owner", "brand", "name", "colour", "notes", "link", "image_source", "capacity"],
  watchlist: ["name", "set", "collector_number", "finish", "quantity", "for", "printing",
    "listed_aud", "listed_at", "in_stock", "checked", "notes", "state", "source", "buy_under_aud"],
};
const ACTIVITY_UNDO_EDITABLE = {
  collection: ["quantity", "condition", "language", "notes"],
  tokens: ["quantity", "notes"],
  wishlist: ["set", "number", "notes", "source"],
  accessory: ["brand", "name", "colour", "notes", "link", "image_source", "capacity"],
  watchlist: [...ACTIVITY_UNDO_FIELDS.watchlist],
};
const ACTIVITY_UNDO_ACCESSORY_QUANTITY_FIELDS = [...ACTIVITY_UNDO_FIELDS.accessory, "quantity"];
const ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS = ["id", "kind", "owner", "brand", "name", "colour", "notes", "link", "image_source", "quantity", "capacity", "image", "crop"];
const ACTIVITY_UNDO_PHOTO_RECORD_ACTION = "accessory_photo_record_update";
const ACTIVITY_UNDO_PHOTO_RECORD_FIELDS = ["kind", "quantity", ...ACTIVITY_UNDO_EDITABLE.accessory, "crop"];
const ACTIVITY_UNDO_MIXED_ENDPOINT = "/api/activity/mixed-undo";
const ACTIVITY_UNDO_WATCHLIST_CHANGES = ["updated", "added", "removed"];
const ACTIVITY_UNDO_WATCHLIST_WORDS = {
  name: "Name", set: "Set", collector_number: "Collector number", finish: "Finish", quantity: "Quantity",
  for: "For deck", printing: "Printing preference", listed_aud: "Reference price (AUD)", listed_at: "Listed at",
  in_stock: "In stock", checked: "Checked", notes: "Notes", state: "Purchase state", source: "Source",
  buy_under_aud: "AUD market target per copy",
};
const ACTIVITY_UNDO_TOKEN_WORDS = {
  front: "Front", back: "Back", set: "Set", front_collector_number: "Front collector number",
  back_collector_number: "Back collector number", finish: "Finish", quantity: "Quantity (physical cards)",
  front_details: "Front details", back_details: "Back details", notes: "Notes",
};
const ACTIVITY_UNDO_ACCESSORY_KINDS = { sleeves: "Sleeves", deck_box: "Deck box", playmat: "Playmat" };
const AU_AUDIT = "Saving creates one new audited change; the original change stays in Activity.";

// ------------------------------------------------------------- shared helpers

function auObj(value, keys) { return Boolean(value && typeof value === "object" && !Array.isArray(value) && (!keys || Object.keys(value).sort().join(",") === (typeof keys === "string" ? keys : [...keys].sort().join(",")))); }
function auSha(value) { return typeof value === "string" && /^[a-f0-9]{64}$/.test(value); }
function auStr(value) { return typeof value === "string" && Boolean(value.trim()); }
function auInt(value, min = 1, max = Number.MAX_SAFE_INTEGER) { return Number.isSafeInteger(value) && value >= min && value <= max; }
function auEvery(list, fn) { if (!Array.isArray(list)) return false; for (let i = 0; i < list.length; i++) if (!(i in list) || !fn(list[i], i)) return false; return true; }
function auRows(data, min, max, fn) { return auInt(data.row_count, min, max) && Array.isArray(data.rows) && data.rows.length === data.row_count && auEvery(data.rows, fn); }
function auFields(fields, current, restored, changed, ordered = false) {
  if (!changed.length || !Array.isArray(fields) || fields.length !== changed.length) return false;
  const seen = new Set();
  return auEvery(fields, (item, i) => auObj(item, "after,before,field")
    && (ordered ? item.field === changed[i] : changed.includes(item.field) && !seen.has(item.field) && Boolean(seen.add(item.field)))
    && item.before === current[item.field] && item.after === restored[item.field]);
}
function auSameRow(actual, expected, fields) { return fields.every(f => actual[f] === expected[f]); }
function auText(value) { return value === "" || value == null ? "Not recorded" : String(value); }
function auKindText(value) { return ACTIVITY_UNDO_ACCESSORY_KINDS[value]; }
function auKindCount(row) { return row.quantity + " " + (row.kind === "sleeves" ? (row.quantity === "1" ? "individual sleeve" : "individual sleeves") : (row.quantity === "1" ? "item" : "items")); }
function auTokenLabel(row) { return row.back ? row.front + " / " + row.back : row.front; }
function auWarn(text) { return el("p", { class: "box box-warn", text }); }
function auSub(text) { return el("p", { class: "sub", text }); }
function auKv(pairs) { return el("dl", { class: "kv-list" }, pairs.map(([l, v, c]) => el("div", {}, el("dt", { text: l }), el("dd", { class: c || null, text: v })))); }
function auRowKv(row, fields, { words = {}, literal = [], format = null } = {}) {
  return auKv(fields.map(f => [words[f] || (f === "number" ? "collector number" : f.replaceAll("_", " ")), format ? format(f, row) : auText(row[f]), literal.includes(f) ? "activity-undo-note" : null]));
}
function auDiffs(items, words, literal, format = (_, v) => auText(v)) {
  return items.map(f => el("p", {}, el("b", { text: (words[f.field] || f.field) + ": " }),
    el("span", { class: literal.includes(f.field) ? "activity-undo-note" : null, text: format(f.field, f.before) }), " → ",
    el("span", { class: literal.includes(f.field) ? "activity-undo-note" : null, text: format(f.field, f.after) })));
}
function auMatched(list, expected, keyFn, checkRow) {
  if (!Array.isArray(list) || list.length !== expected.size) return false;
  const seen = new Set();
  return auEvery(list, item => { const k = keyFn(item); return Boolean(k != null && expected.has(k) && !seen.has(k) && checkRow(item, expected.get(k)) && seen.add(k)); }) && seen.size === expected.size;
}
function auPanel(title, ...body) { return el("section", { class: "panel" }, el("h3", { text: title }), ...body); }
function auPanels(items, build) { return el("div", { class: "panels" }, items.map(build)); }
function auBatchCard(title, ...body) { return el("section", { class: "panel activity-undo-batch-row" }, el("h4", { text: title }), ...body); }
function auAccRow(row, fields, words, allLiteral = false) {
  return auRowKv(row, fields.filter(f => f !== "owner"), { words, literal: allLiteral ? fields : ["notes", "link", "image_source"],
    format: (f, r) => f === "kind" ? auKindText(r.kind) : allLiteral && f === "quantity" ? auKindCount(r) : auText(r[f]) });
}
function auPhotoFrames(pairs, renderBody) {
  return pairs.map(([title, row]) => { const box = el("span", { class: "acc-thumb acc-thumb-fill" });
    return { box, crop: row.crop, label: title + " on the current photo", panel: el("figure", { class: "panel" }, ...renderBody(title, row, box)) }; });
}
function auRowSection(body, listed, rows, batchIntro, singleTitle, renderRow, singleRow) {
  body.append(...(listed ? [auSub(batchIntro), auPanels(rows, i => auBatchCard(i.label, renderRow(i)))] : [auPanel(singleTitle, renderRow(singleRow))]));
}

// --------------------------------------------------------------- row checks

function activityUndoRow(row, kind) {
  const fields = ACTIVITY_UNDO_FIELDS[kind];
  return Boolean(fields && ["collection", "tokens", "wishlist", "accessory"].includes(kind)) && auObj(row, fields)
    && fields.every(f => f === "quantity" ? auInt(row[f], 1, 9999) : typeof row[f] === "string")
    && Boolean((row.name || row.front || "").trim());
}
function activityUndoBatchKey(key, row = null) {
  const fields = ["set", "collector_number", "finish"];
  if (!auObj(key, "collector_number,finish,set")
      || fields.some(f => typeof key[f] !== "string" || !key[f] || row && key[f] !== row[f])) return null;
  return JSON.stringify(fields.map(f => key[f]));
}
function activityUndoWatchlistRow(row) {
  const fields = ACTIVITY_UNDO_FIELDS.watchlist, legacy = fields.filter(f => f !== "buy_under_aud");
  return auObj(row) && [fields, legacy].some(schema => auObj(row, schema))
    && legacy.every(f => typeof row[f] === "string")
    && (!Object.hasOwn(row, "buy_under_aud") || row.buy_under_aud === "" || typeof row.buy_under_aud === "string" && /^\d{1,9}\.\d{2}$/.test(row.buy_under_aud))
    && /^[1-9][0-9]*$/.test(row.quantity) && Boolean(row.name.trim());
}
function activityUndoAccessoryUrl(value, limit) {
  return typeof value === "string" && [...value].length <= limit && !/[\u0000\ud800-\udfff]/u.test(value)
    && (value === "" || /^https?:\/\/[^\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/iu.test(value));
}
function activityUndoAccessoryCapacity(row) {
  return typeof row?.capacity === "string" && (row.capacity === "" || row.kind === "deck_box" && /^[1-9][0-9]{0,3}(?![\s\S])/.test(row.capacity));
}
function activityUndoAccessoryQuantity(value) { return typeof value === "string" && /^(?:0|[1-9][0-9]{0,3})(?![\s\S])/.test(value); }
function activityUndoAccessoryCount(row) {
  return auObj(row, ACTIVITY_UNDO_ACCESSORY_QUANTITY_FIELDS)
    && activityUndoRow(Object.fromEntries(ACTIVITY_UNDO_FIELDS.accessory.map(f => [f, row[f]])), "accessory")
    && activityUndoAccessoryQuantity(row.quantity) && activityUndoAccessoryCapacity(row);
}
function activityUndoAccessoryCrop(value) {
  if (value === "") return [0, 0, 1, 1];
  if (typeof value !== "string" || !/^(?:0|1|0\.\d{1,4})(?:,(?:0|1|0\.\d{1,4})){3}(?![\s\S])/.test(value)) return null;
  const parts = value.split(",").map(Number), [x, y, w, h] = parts;
  return w >= .02 && h >= .02 && x + w <= 1.00005 && y + h <= 1.00005
    && parts.map(n => n.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")).join(",") === value ? parts : null;
}
function activityUndoAccessoryPhotoRow(row) {
  return auObj(row, ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS)
    && ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS.every(f => typeof row[f] === "string" && !/[\u0000\ud800-\udfff]/u.test(row[f]))
    && activityUndoAccessoryCount(Object.fromEntries(ACTIVITY_UNDO_ACCESSORY_QUANTITY_FIELDS.map(f => [f, row[f]])))
    && row.id.length <= 40 && /^[a-z0-9]+(?:-[a-z0-9]+)*(?![\s\S])/.test(row.id)
    && ["sleeves", "deck_box", "playmat"].includes(row.kind) && ["jpg", "png", "webp"].some(ext => row.image === row.id + "." + ext)
    && activityUndoAccessoryCrop(row.crop) !== null && activityUndoAccessoryUrl(row.link, 500) && activityUndoAccessoryUrl(row.image_source, 2000);
}
function activityUndoAccessoryPhoto(photo, row) {
  return auObj(photo, "name,sha256,size,version") && photo.name === row.image && auInt(photo.size, 1, 4 * 1024 * 1024)
    && typeof photo.sha256 === "string" && /^[a-f0-9]{64}(?![\s\S])/.test(photo.sha256)
    && typeof photo.version === "string" && /^[a-f0-9]{8}(?![\s\S])/.test(photo.version);
}
function activityUndoAccessoryStock(row) {
  return auObj(row, ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS)
    && ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS.every(f => typeof row[f] === "string")
    && activityUndoRow(Object.fromEntries(ACTIVITY_UNDO_FIELDS.accessory.map(f => [f, row[f]])), "accessory")
    && activityUndoAccessoryQuantity(row.quantity) && row.image === "" && row.crop === "" && activityUndoAccessoryCapacity(row);
}
function activityUndoAccessoryScope(space, profile) { return auStr(profile) && (space === "home" || space === profile); }
function activityUndoAuditVersion(value) {
  return typeof value === "string" && /^[1-9][0-9]{0,18}$/.test(value) && (value.length < 19 || value <= "9223372036854775807");
}

// ----------------------------------------------------------- evidence checks

function activityUndoBatchEvidence(data) {
  const stock = data.action === "batch_update", keys = new Set();
  const allowed = stock ? ACTIVITY_UNDO_EDITABLE.collection : ["condition", "language", "notes"];
  let quantityChanged = false;
  return ["batch_metadata", "batch_update"].includes(data.action) && data.kind === "collection"
    && auObj(data, "action,available,expect,id,kind,label,row_count,rows,space")
    && auRows(data, 2, 50, item => {
      if (!auObj(item, "current,fields,key,label,restored") || !auStr(item.label)
          || !activityUndoRow(item.current, "collection") || !activityUndoRow(item.restored, "collection")) return false;
      const key = activityUndoBatchKey(item.key, item.current);
      if (!key || keys.has(key)) return false;
      keys.add(key);
      const changed = ACTIVITY_UNDO_FIELDS.collection.filter(f => item.current[f] !== item.restored[f]);
      quantityChanged ||= changed.includes("quantity");
      return !changed.some(f => !allowed.includes(f)) && auFields(item.fields, item.current, item.restored, changed);
    }) && stock === quantityChanged;
}

function activityUndoPhysicalBatchEvidence(data) {
  const adding = data.action === "batch_add", flag = adding ? "physical_confirmation_required" : "reason_required", keys = new Set();
  return ["batch_add", "batch_remove"].includes(data.action) && data.kind === "collection" && data[flag] === true
    && auObj(data, ["action", "available", "expect", "id", "kind", "label", flag, "row_count", "rows", "space"])
    && auRows(data, 2, 50, item => {
      const row = adding ? item?.restored : item?.current;
      const key = auObj(item, "current,key,label,restored") && item[adding ? "current" : "restored"] === null
        && auStr(item.label) && activityUndoRow(row, "collection") ? activityUndoBatchKey(item.key, row) : null;
      return Boolean(key && !keys.has(key) && keys.add(key));
    });
}

function activityUndoCollectionEvidence(data) {
  const keys = "action,available,expect,id,kind,label,location_transfer,physical_confirmation_required,reason_required,row_count,rows,space";
  const seen = new Set(); let reason = false, confirmation = false;
  if (!auObj(data, keys) || data.kind !== "collection" || data.action !== "collection_change_restore"
      || data.label !== `Complete collection change (${plural(data.row_count, "row")})`
      || typeof data.reason_required !== "boolean" || typeof data.physical_confirmation_required !== "boolean") return false;
  const ok = auRows(data, 1, 50, item => {
    if (!auObj(item, "current,key,label,restored")
        || item.current !== null && !activityUndoRow(item.current, "collection")
        || item.restored !== null && !activityUndoRow(item.restored, "collection")) return false;
    const row = item.current || item.restored, key = activityUndoBatchKey(item.key, row);
    if (!row || !key || seen.has(key) || item.restored && !activityUndoBatchKey(item.key, item.restored)
        || item.label !== `${row.name} (${row.set.toUpperCase()} ${row.collector_number}, ${row.finish})`
        || item.current && item.restored && auSameRow(item.current, item.restored, ACTIVITY_UNDO_FIELDS.collection)) return false;
    seen.add(key);
    const renamed = item.current && item.restored && item.current.name !== item.restored.name;
    reason ||= Boolean(item.current && (!item.restored || renamed));
    confirmation ||= Boolean(item.restored && (!item.current || renamed));
    return true;
  });
  if (!ok || reason !== data.reason_required || confirmation !== data.physical_confirmation_required) return false;
  const added = data.rows.filter(r => r.current && !r.restored), deleted = data.rows.filter(r => !r.current && r.restored);
  const transfer = data.location_transfer;
  return added.length === 1 && deleted.length === 1
    ? auObj(transfer, "from,location,to") && activityUndoBatchKey(transfer.from) === activityUndoBatchKey(added[0].key)
      && activityUndoBatchKey(transfer.to) === activityUndoBatchKey(deleted[0].key)
      && typeof transfer.location === "string" && transfer.location.length <= 40
      && !/[\x00-\x1f\x7f-\x9f\u2028\u2029]/.test(transfer.location)
      && transfer.location.trim().replace(/\s+/g, " ") === transfer.location
    : transfer === null;
}

function activityUndoWishlistEvidence(data, profile) {
  const adding = data.action === "wishlist_add", removing = data.action === "wishlist_remove", updating = data.action === "wishlist_update";
  const moved = removing && Object.hasOwn(data, "moved"), later = adding && Object.hasOwn(data, "later");
  const keys = ["action", "available", "current", "expect", "id", "kind", "label", "profile", "restored",
    ...(updating ? ["fields"] : []), ...(moved ? ["moved"] : []), ...(later ? ["later"] : [])];
  if ((!adding && !removing && !updating) || moved && !auInt(data.moved, 1, 50) || later && !auInt(data.later, 1, 200)
      || data.profile !== profile || !auStr(profile) || !auObj(data, keys)) return false;
  const rows = adding ? [data.restored] : removing ? [data.current] : [data.current, data.restored];
  if (rows.some(row => !activityUndoRow(row, "wishlist") || Boolean(row.set) !== Boolean(row.number)
      || row.set && (!/^[a-z0-9]{2,8}$/.test(row.set) || [...row.number].length > 16 || /[\u0000-\u001f\u007f]/.test(row.number)))
      || data.label !== rows[0].name) return false;
  if (adding) return data.current === null;
  if (removing) return data.restored === null;
  return data.current.name === data.restored.name
    && auFields(data.fields, data.current, data.restored, ACTIVITY_UNDO_EDITABLE.wishlist.filter(f => data.current[f] !== data.restored[f]));
}

function activityUndoAccessoryEvidence(data, space, profile) {
  if (!activityUndoAccessoryScope(space, profile)) return false;
  if (data.action === ACTIVITY_UNDO_PHOTO_RECORD_ACTION || data.action === "accessory_crop_update") {
    const combo = data.action === ACTIVITY_UNDO_PHOTO_RECORD_ACTION;
    const keys = "action,available,current,expect,fields,id,kind,label,photo,photo_confirmation_required," + (combo ? "record_confirmation_required," : "") + "restored";
    if (!auObj(data, keys) || data.photo_confirmation_required !== true || combo && data.record_confirmation_required !== true
        || !activityUndoAccessoryPhotoRow(data.current) || !activityUndoAccessoryPhotoRow(data.restored)
        || data.current.owner !== space || data.restored.owner !== space || data.current.id !== data.restored.id
        || data.current.image !== data.restored.image || data.current.crop === data.restored.crop
        || data.label !== data.current.name || !activityUndoAccessoryPhoto(data.photo, data.current)) return false;
    if (!combo) return ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS.every(f => f === "crop" || data.current[f] === data.restored[f])
      && auFields(data.fields, data.current, data.restored, ["crop"], true);
    const changed = ACTIVITY_UNDO_PHOTO_RECORD_FIELDS.filter(f => data.current[f] !== data.restored[f]);
    return changed.length >= 2 && changed.includes("crop") && auFields(data.fields, data.current, data.restored, changed, true);
  }
  const removing = data.action === "accessory_remove", adding = data.action === "accessory_add";
  const counting = data.action === "accessory_stock_update", retyping = data.action === "accessory_kind_update";
  const correcting = data.action === "accessory_record_update", recorded = counting || retyping || correcting, stock = removing || adding;
  const row = adding ? data.restored : data.current, flag = removing ? "reason_required" : adding ? "confirmation_required" : "fields";
  const extra = counting ? ["stock_confirmation_required"] : retyping ? ["kind_confirmation_required"] : correcting ? ["record_confirmation_required"] : [];
  if ((!stock && !recorded && data.action !== "accessory_update")
      || !auObj(data, ["action", "available", "current", "expect", "id", "kind", "label", "restored", flag, ...extra])
      || (stock ? !activityUndoAccessoryStock(row) : recorded ? !activityUndoAccessoryCount(data.current) || !activityUndoAccessoryCount(data.restored)
        : !activityUndoRow(data.current, "accessory") || !activityUndoRow(data.restored, "accessory"))
      || (stock ? [row] : [data.current, data.restored]).some(i => !activityUndoAccessoryUrl(i.link, 500) || !activityUndoAccessoryUrl(i.image_source, 2000))
      || !stock && [data.current, data.restored].some(i => !activityUndoAccessoryCapacity(i))
      || !row.id.trim() || !["sleeves", "deck_box", "playmat"].includes(row.kind) || row.owner !== space || data.label !== row.name) return false;
  if (removing) return data.reason_required === true && data.restored === null;
  if (adding) return data.confirmation_required === true && data.current === null;
  if (counting && data.stock_confirmation_required !== true
      || retyping && (data.kind_confirmation_required !== true || data.current.kind === data.restored.kind
        || !["sleeves", "deck_box", "playmat"].includes(data.restored.kind) || data.current.quantity !== data.restored.quantity)
      || correcting && (data.record_confirmation_required !== true || !["sleeves", "deck_box", "playmat"].includes(data.restored.kind)
        || data.current.kind === data.restored.kind || data.current.quantity === data.restored.quantity)
      || ["id", "owner", ...(!retyping && !correcting ? ["kind"] : [])].some(f => data.current[f] !== data.restored[f])) return false;
  const allowed = [...(correcting || retyping ? ["kind"] : []), ...ACTIVITY_UNDO_EDITABLE.accessory, ...(counting || correcting ? ["quantity"] : [])];
  const changed = allowed.filter(f => data.current[f] !== data.restored[f]);
  return (correcting || counting === changed.includes("quantity") && retyping === changed.includes("kind"))
    && auFields(data.fields, data.current, data.restored, changed);
}

function activityUndoWatchlistEvidence(data) {
  if (data.kind !== "watchlist" || data.space !== "home") return false;
  const ids = new Set(), keys = new Set();
  const qkey = r => JSON.stringify(["name", "printing", "set", "collector_number", "finish", "for"].map(f => r[f]));
  const takeId = id => auInt(id) && !ids.has(id) && Boolean(ids.add(id));
  const takeKey = r => { const k = qkey(r); return !keys.has(k) && Boolean(keys.add(k)); };
  if (["watchlist_remove", "watchlist_add"].includes(data.action)) {
    const removing = data.action === "watchlist_remove";
    return auObj(data, ["action", "available", "expect", "id", "kind", "label", ...(removing ? ["reason_required"] : []), "row_count", "rows", "space"])
      && (!removing || data.reason_required === true)
      && data.label === data.row_count + (removing ? " added" : " removed") + " purchase-queue row" + (data.row_count > 1 ? "s" : "")
      && auRows(data, 1, 50, item => auObj(item) && auStr(item.label) && (removing
        ? auObj(item, "current,label,watch_row_id") && takeId(item.watch_row_id) && activityUndoWatchlistRow(item.current)
        : auObj(item, "label,restored") && activityUndoWatchlistRow(item.restored) && takeKey(item.restored)));
  }
  if (data.action === "watchlist_mixed") {
    const c = data.counts;
    if (!auObj(data, ["action", "available", "counts", "expect", "id", "kind", "label", ...(c?.added ? ["reason_required"] : []), "row_count", "rows", "space"])
        || !auObj(c, "added,removed,updated") || ACTIVITY_UNDO_WATCHLIST_CHANGES.some(k => !auInt(c[k], 0))
        || ACTIVITY_UNDO_WATCHLIST_CHANGES.filter(k => c[k] > 0).length < 2 || c.added > 0 && data.reason_required !== true
        || c.updated + c.added + c.removed !== data.row_count || data.label !== "Changes to " + data.row_count + " purchase-queue rows") return false;
    const order = ACTIVITY_UNDO_WATCHLIST_CHANGES.flatMap(k => Array(c[k]).fill(k));
    return auRows(data, 2, 50, (item, i) => {
      if (!auObj(item) || item.change !== order[i] || !auStr(item.label)) return false;
      if (item.change === "removed") return auObj(item, "change,label,restored") && activityUndoWatchlistRow(item.restored) && takeKey(item.restored);
      if (!takeId(item.watch_row_id) || !activityUndoWatchlistRow(item.current)) return false;
      if (item.change === "added") return auObj(item, "change,current,label,watch_row_id");
      return auObj(item, "change,current,fields,label,restored,watch_row_id") && activityUndoWatchlistRow(item.restored)
        && auFields(item.fields, item.current, item.restored, ACTIVITY_UNDO_FIELDS.watchlist.filter(f => item.current[f] !== item.restored[f]), true);
    });
  }
  return auObj(data, "action,available,expect,id,kind,label,row_count,rows,space") && data.action === "watchlist_update"
    && data.label === "Updates to " + data.row_count + " purchase-queue row" + (data.row_count > 1 ? "s" : "")
    && auRows(data, 1, 50, item => auObj(item, "current,fields,label,restored,watch_row_id") && takeId(item.watch_row_id) && auStr(item.label)
      && activityUndoWatchlistRow(item.current) && activityUndoWatchlistRow(item.restored)
      && auFields(item.fields, item.current, item.restored, ACTIVITY_UNDO_FIELDS.watchlist.filter(f => item.current[f] !== item.restored[f]), true));
}

function activityUndoTokenEditEvidence(data) {
  const ids = new Set();
  return data.action === "token_batch_update" && data.kind === "tokens"
    && auObj(data, "action,available,expect,id,kind,label,row_count,rows,space")
    && data.label === "Updates to " + data.row_count + " token-card row" + (data.row_count > 1 ? "s" : "")
    && auRows(data, 1, 50, item => auObj(item, "current,fields,label,restored,token_row_id")
      && auInt(item.token_row_id) && !ids.has(item.token_row_id) && Boolean(ids.add(item.token_row_id))
      && activityUndoRow(item.current, "tokens") && activityUndoRow(item.restored, "tokens") && item.label === auTokenLabel(item.current)
      && auFields(item.fields, item.current, item.restored, ACTIVITY_UNDO_FIELDS.tokens.filter(f => item.current[f] !== item.restored[f]), true));
}

function activityUndoTokenEvidence(data) {
  if (data.action === "token_batch_update") return activityUndoTokenEditEvidence(data);
  if (data.action === "token_batch_add") {
    return data.kind === "tokens" && data.physical_confirmation_required === true && data.identity_policy === "fresh_id" && data.packing_restored === false
      && auObj(data, "action,available,cards,expect,id,identity_policy,kind,label,packing_restored,physical_confirmation_required,row_count,rows,space")
      && data.label === data.row_count + " deleted token-card row" + (data.row_count === 1 ? "" : "s")
      && auRows(data, 1, 50, i => auObj(i, "label,restored") && activityUndoRow(i.restored, "tokens") && i.label === auTokenLabel(i.restored))
      && data.cards === data.rows.reduce((s, i) => s + i.restored.quantity, 0);
  }
  const ids = new Set();
  return data.action === "token_batch_remove" && data.kind === "tokens" && data.reason_required === true
    && auObj(data, "action,available,cards,expect,id,kind,label,reason_required,row_count,rows,space")
    && data.label === data.row_count + " added token-card row" + (data.row_count === 1 ? "" : "s")
    && auRows(data, 1, 50, i => auObj(i, "current,label,token_row_id") && auInt(i.token_row_id) && !ids.has(i.token_row_id)
      && Boolean(ids.add(i.token_row_id)) && activityUndoRow(i.current, "tokens") && i.label === auTokenLabel(i.current))
    && data.cards === data.rows.reduce((s, i) => s + i.current.quantity, 0);
}

function activityUndoProductKitEvidence(data, space, profile) {
  const files = new Set(), fields = ["sleeves", "deck_box"];
  return data.kind === "product_kit" && data.action === "product_kit_restore" && space === "home" && auStr(profile)
    && auObj(data, "action,available,expect,id,kind,kit_confirmation_required,label,row_count,rows")
    && data.kit_confirmation_required === true && data.label === "Complete product-kit change"
    && auRows(data, 1, 50, row => auObj(row, "current,file,restored,title") && typeof row.file === "string"
      && /^[a-z0-9]+(?:-[a-z0-9]+)*\.csv$/.test(row.file) && !files.has(row.file) && auStr(row.title)
      && ![row.current, row.restored].some(side => !auObj(side, "deck_box,sleeves")
        || fields.some(f => typeof side[f] !== "string" || side[f] && !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(side[f])))
      && !fields.every(f => row.current[f] === row.restored[f]) && Boolean(files.add(row.file)));
}

function activityUndoOrderFact(order, identity) {
  if (order === null) return true;
  const ids = new Set();
  return auObj(order, "audit_notes,components,id,notes,ordered_on,seller,sources") && order.id === identity
    && ["id", "seller", "ordered_on", "notes", "audit_notes"].every(k => typeof order[k] === "string")
    && auEvery(order.sources, s => typeof s === "string")
    && Array.isArray(order.components) && order.components.length >= 1 && order.components.length <= 2000
    && auEvery(order.components, part => {
      if (!auObj(part)) return false;
      const product = part.kind === "product";
      const keys = ["id", "kind", "status", "received_on", "checks", "verified_checks", "rows", ...(product ? ["product", "name", "format", "product_status"] : [])];
      if (!auObj(part, keys) || !auStr(part.id) || ids.has(part.id)
          || !["cards", "tokens", "product"].includes(part.kind) || !["pending", "received", "cancelled"].includes(part.status)
          || typeof part.received_on !== "string"
          || [part.checks, part.verified_checks].some(items => !auEvery(items, i => typeof i === "string"))
          || !Array.isArray(part.rows) || !part.rows.length || part.rows.length > 2000) return false;
      ids.add(part.id);
      if (product && (typeof part.product !== "string" || [part.name, part.format].some(v => v !== null && typeof v !== "string")
          || !["ordered", "preordered", "owned", "cancelled"].includes(part.product_status))) return false;
      return auEvery(part.rows, row => {
        if (!auObj(row) || Object.values(row).some(v => typeof v !== "string")) return false;
        const fields = ACTIVITY_UNDO_FIELDS[part.kind === "tokens" ? "tokens" : "collection"], cols = Object.keys(row);
        if (product ? !["name", "set", "collector_number", "finish", "quantity"].every(k => cols.includes(k))
            || cols.some(k => ![...fields, "section", "deck", "rarity", "in_play_boosters"].includes(k))
          : cols.sort().join(",") !== [...fields].sort().join(",")) return false;
        return /^\d+$/.test(row.quantity) && /[1-9]/.test(row.quantity);
      });
    });
}

function activityUndoOrderQueueEvidence(data, space, profile) {
  return auObj(data, "action,available,current,expect,id,kind,label,order_id,queue,queue_count,reason_required,restored,row_count,source_action,space")
    && data.kind === "order_queue" && space === "home" && data.space === "home" && profile === state.profile?.id
    && auStr(profile) && isAdminProfile() && mayDo("orders") && seesHomeInventory(state.may)
    && data.action === "order_queue_restore" && data.reason_required === true && auStr(data.order_id)
    && ["added", "removed", "state"].includes(data.source_action) && auInt(data.row_count, 2, 2000) && auInt(data.queue_count, 1, 50)
    && activityUndoOrderFact(data.current, data.order_id) && activityUndoOrderFact(data.restored, data.order_id)
    && (data.current === null) === (data.source_action === "removed") && (data.restored === null) === (data.source_action === "added")
    && Boolean(data.queue) && data.queue.kind === "watchlist" && data.queue.row_count === data.queue_count
    && Boolean(activityUndoEvidence(data.queue, data.id, "home", profile)) && data.label === "recorded order and its purchase-queue intent";
}

function activityUndoMixedEvidence(data, space) {
  const trading = data.action === "trade_undo", importing = data.action === "import_undo";
  const keys = ["action", "available", "cards", "collection", "components", "expect", "id", "kind", "label", "products",
    "reason_required", ...(trading ? ["returned", "returned_cards"] : []), "space", "tokens", "uploads"];
  const partOk = (part, kind) => auObj(part, "reduced,removed") && auEvery(part.removed, r => activityUndoRow(r, kind))
    && auEvery(part.reduced, i => auObj(i, "current,restored") && activityUndoRow(i.current, kind) && activityUndoRow(i.restored, kind) && i.restored.quantity < i.current.quantity);
  if (!auObj(data, keys) || data.space !== space || data.reason_required !== true || !["import_undo", "receipt_undo", "trade_undo"].includes(data.action)
      || !auInt(data.cards, 0) || !partOk(data.collection, "collection") || !partOk(data.tokens, "tokens")
      || !Array.isArray(data.components) || !Array.isArray(data.products) || !auEvery(data.uploads, auStr)) return false;
  if (trading) {
    const r = data.returned;
    return auObj(r, "added,raised") && auEvery(r.added, x => activityUndoRow(x, "collection"))
      && auEvery(r.raised, i => auObj(i, "current,restored") && activityUndoRow(i.current, "collection") && activityUndoRow(i.restored, "collection") && i.restored.quantity > i.current.quantity)
      && Boolean(r.added.length || r.raised.length) && auInt(data.returned_cards)
      && !data.uploads.length && !data.components.length && !data.products.length && !data.tokens.removed.length && !data.tokens.reduced.length;
  }
  if (importing !== Boolean(data.uploads.length) || importing === Boolean(data.components.length)
      || importing && (data.products.length || data.tokens.removed.length || data.tokens.reduced.length)) return false;
  return auEvery(data.components, i => auObj(i, "checks,component,corrected,kind,order,received_on")
      && ["order", "component", "kind", "received_on"].every(f => typeof i[f] === "string") && i.order && i.component
      && auEvery(i.checks, c => typeof c === "string") && (i.corrected === null || auObj(i.corrected, "ordered,received") && auInt(i.corrected.ordered) && auInt(i.corrected.received)))
    && auEvery(data.products, i => auObj(i, "intact,product,status") && ["ordered", "preordered"].includes(i.status) && ["yes", "no"].includes(i.intact) && auStr(i.product));
}

function activityUndoEvidence(data, id, space, profile = state.profile?.id) {
  if (data && (Object.hasOwn(data, "read_only") || !["token_add", "token_batch_add"].includes(data.action)
      && (Object.hasOwn(data, "identity_policy") || Object.hasOwn(data, "packing_restored")))) return null;
  if (!data || data.available !== true || data.id !== id || !auSha(data.expect) || !auStr(data.label)) return null;
  const byKind = { wishlist: () => activityUndoWishlistEvidence(data, profile), accessory: () => activityUndoAccessoryEvidence(data, space, profile),
    product_kit: () => activityUndoProductKitEvidence(data, space, profile), order_queue: () => activityUndoOrderQueueEvidence(data, space, profile),
    mixed: () => activityUndoMixedEvidence(data, space), watchlist: () => activityUndoWatchlistEvidence(data) };
  if (byKind[data.kind]) return byKind[data.kind]() ? data : null;
  if (data.space !== space || !["collection", "tokens"].includes(data.kind)) return null;
  if (data.action === "collection_change_restore") return activityUndoCollectionEvidence(data) ? data : null;
  if (["token_batch_update", "token_batch_add", "token_batch_remove"].includes(data.action)) return activityUndoTokenEvidence(data) ? data : null;
  if (["batch_metadata", "batch_update"].includes(data.action)) return activityUndoBatchEvidence(data) ? data : null;
  if (["batch_add", "batch_remove"].includes(data.action)) return activityUndoPhysicalBatchEvidence(data) ? data : null;
  if (data.action === "token_add") {
    return data.kind === "tokens" && data.physical_confirmation_required === true && data.current === null
      && data.identity_policy === "fresh_id" && data.packing_restored === false && activityUndoRow(data.restored, "tokens")
      && data.label === auTokenLabel(data.restored)
      && auObj(data, "action,available,current,expect,id,identity_policy,kind,label,packing_restored,physical_confirmation_required,restored,space") ? data : null;
  }
  if (data.action === "add") {
    return data.kind === "collection" && data.physical_confirmation_required === true && data.current === null
      && activityUndoRow(data.restored, "collection")
      && auObj(data, "action,available,current,expect,id,kind,label,physical_confirmation_required,restored,space") ? data : null;
  }
  if (!activityUndoRow(data.current, data.kind)) return null;
  if (data.action === "remove") {
    if (data.reason_required !== true || data.restored !== null || Object.hasOwn(data, "fields")) return null;
    if (data.kind === "tokens") return auInt(data.token_row_id) && auObj(data, "action,available,current,expect,id,kind,label,reason_required,restored,space,token_row_id") ? data : null;
    return auObj(data, "action,available,current,expect,id,kind,label,reason_required,restored,space") ? data : null;
  }
  if (["action", "reason_required", "physical_confirmation_required", "rows", "row_count", "token_row_id"].some(k => Object.hasOwn(data, k))
      || !activityUndoRow(data.restored, data.kind)) return null;
  const changed = ACTIVITY_UNDO_FIELDS[data.kind].filter(f => data.current[f] !== data.restored[f]);
  return !changed.some(f => !ACTIVITY_UNDO_EDITABLE[data.kind].includes(f)) && auFields(data.fields, data.current, data.restored, changed) ? data : null;
}

// ------------------------------------------------------------ receipt checks

function activityUndoWatchlistReceipt(answer, preview) {
  if (!answer || answer.saved !== true || answer.source_id !== preview.id || answer.expect !== preview.expect
      || answer.kind !== "watchlist" || answer.space !== "home" || answer.action !== preview.action
      || answer.row_count !== preview.row_count || !auSha(answer.sha256) || !auStr(answer.revision) || !auStr(answer.summary)) return false;
  const base = ["action", "expect", "kind", "revision", "row_count", "saved", "sha256", "source_id", "space", "summary"];
  const sameW = (row, wanted) => activityUndoWatchlistRow(row) && auSameRow(row, wanted, ACTIVITY_UNDO_FIELDS.watchlist);
  if (preview.action === "watchlist_mixed") {
    const by = c => preview.rows.filter(i => i.change === c), updated = by("updated"), added = by("added"), removed = by("removed");
    const known = new Set([...updated, ...added].map(i => i.watch_row_id)), fresh = new Set();
    return auObj(answer, [...base, "new_rows", "removed_watch_row_ids", "restored_rows"])
      && answer.restored_rows?.length === updated.length && auEvery(answer.restored_rows, (item, i) => auObj(item, "row,watch_row_id") && item.watch_row_id === updated[i].watch_row_id && sameW(item.row, updated[i].restored))
      && answer.removed_watch_row_ids?.length === added.length && auEvery(answer.removed_watch_row_ids, (id, i) => id === added[i].watch_row_id)
      && answer.new_rows?.length === removed.length && auEvery(answer.new_rows, (item, i) => auObj(item, "row,watch_row_id") && auInt(item.watch_row_id)
        && !known.has(item.watch_row_id) && !fresh.has(item.watch_row_id) && Boolean(fresh.add(item.watch_row_id)) && sameW(item.row, removed[i].restored));
  }
  if (preview.action === "watchlist_remove") {
    return auObj(answer, [...base, "removed_watch_row_ids"]) && answer.removed_watch_row_ids?.length === preview.row_count
      && auEvery(answer.removed_watch_row_ids, (id, i) => id === preview.rows[i].watch_row_id);
  }
  if (!auObj(answer, [...base, "restored_rows"]) || !Array.isArray(answer.restored_rows) || answer.restored_rows.length !== preview.row_count) return false;
  if (preview.action === "watchlist_add") {
    const seen = new Set();
    return auEvery(answer.restored_rows, (item, i) => auObj(item, "row,watch_row_id") && auInt(item.watch_row_id)
      && !seen.has(item.watch_row_id) && Boolean(seen.add(item.watch_row_id)) && sameW(item.row, preview.rows[i].restored));
  }
  return auMatched(answer.restored_rows, new Map(preview.rows.map(i => [i.watch_row_id, i.restored])),
    item => auObj(item, "row,watch_row_id") ? item.watch_row_id : null, (item, row) => sameW(item.row, row));
}

function activityUndoReceipt(answer, preview) {
  if (!answer || answer.saved !== true || answer.source_id !== preview.id || answer.expect !== preview.expect
      || answer.kind !== preview.kind || !auStr(answer.summary)) return false;
  const base = ["action", "expect", "kind", "revision", "row_count", "saved", "sha256", "source_id", "space", "summary"];
  if (preview.kind === "mixed") {
    const counts = { removed_rows: preview.collection.removed.length, restored_rows: preview.collection.reduced.length,
      components: preview.components.length, products: preview.products.length,
      ...(preview.action === "trade_undo" ? { returned_rows: preview.returned.added.length + preview.returned.raised.length, returned_cards: preview.returned_cards } : {}) };
    return answer.space === preview.space && answer.action === preview.action && answer.cards === preview.cards
      && auStr(answer.revision) && Object.entries(counts).every(([k, v]) => answer[k] === v);
  }
  if (preview.kind === "order_queue") {
    return auObj(answer, "action,expect,kind,order,order_id,queue,revision,saved,source_id,space,summary")
      && answer.space === "home" && answer.action === preview.action && answer.order_id === preview.order_id && auStr(answer.revision)
      && activityUndoOrderFact(answer.order, preview.order_id) && JSON.stringify(answer.order) === JSON.stringify(preview.restored)
      && answer.queue?.revision === answer.revision && activityUndoWatchlistReceipt(answer.queue, preview.queue);
  }
  if (preview.kind === "product_kit") {
    return answer.action === "product_kit_restore" && answer.row_count === preview.row_count
      && auObj(answer, "action,expect,kind,revision,row_count,rows,saved,sha256,source_id,summary")
      && auSha(answer.sha256) && activityUndoAuditVersion(answer.revision) && answer.rows?.length === preview.rows.length
      && auEvery(answer.rows, (row, i) => auObj(row, "current,file,restored,title") && row.file === preview.rows[i].file && row.title === preview.rows[i].title
        && ["current", "restored"].every(side => auObj(row[side], "deck_box,sleeves") && ["sleeves", "deck_box"].every(f => row[side][f] === preview.rows[i][side][f])));
  }
  if (preview.kind === "watchlist") return activityUndoWatchlistReceipt(answer, preview);
  if (preview.kind === "accessory") {
    const removing = preview.action === "accessory_remove", adding = preview.action === "accessory_add";
    const photoAction = ["accessory_crop_update", ACTIVITY_UNDO_PHOTO_RECORD_ACTION].includes(preview.action);
    const counted = ["accessory_stock_update", "accessory_kind_update", "accessory_record_update"].includes(preview.action);
    const keys = ["action", "expect", "kind", "restored", "revision", "saved", "sha256", "source_id", "summary",
      ...(removing ? ["removed_id"] : adding ? ["added_id"] : photoAction ? ["photo"] : [])];
    return answer.action === preview.action && auObj(answer, keys) && auSha(answer.sha256) && activityUndoAuditVersion(answer.revision)
      && (photoAction ? activityUndoAccessoryPhotoRow(answer.restored) && activityUndoAccessoryPhoto(answer.photo, answer.restored)
          && auSameRow(answer.restored, preview.restored, ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS) && ["name", "size", "sha256", "version"].every(f => answer.photo[f] === preview.photo[f])
        : removing ? answer.restored === null && answer.removed_id === preview.current.id
        : adding ? answer.added_id === preview.restored.id && activityUndoAccessoryStock(answer.restored) && auSameRow(answer.restored, preview.restored, ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS)
        : counted ? activityUndoAccessoryCount(answer.restored) && auSameRow(answer.restored, preview.restored, ACTIVITY_UNDO_ACCESSORY_QUANTITY_FIELDS)
        : activityUndoRow(answer.restored, "accessory") && auSameRow(answer.restored, preview.restored, ACTIVITY_UNDO_FIELDS.accessory));
  }
  if (preview.kind === "wishlist") {
    const removing = preview.action === "wishlist_remove";
    const keys = ["action", "expect", "kind", "profile", "restored", "revision", "saved", "sha256", "source_id", "summary", ...(removing ? ["removed_name"] : [])];
    return answer.action === preview.action && answer.profile === preview.profile && auObj(answer, keys) && auSha(answer.sha256) && activityUndoAuditVersion(answer.revision)
      && (removing ? answer.restored === null && answer.removed_name === preview.current?.name
        : activityUndoRow(answer.restored, "wishlist") && auSameRow(answer.restored, preview.restored, ACTIVITY_UNDO_FIELDS.wishlist));
  }
  if (preview.action === "collection_change_restore") {
    return auObj(answer, "action,expect,kind,locations_sha256,row_count,rows,saved,sha256,source_id,space,summary")
      && answer.space === preview.space && answer.action === preview.action && answer.row_count === preview.row_count
      && auSha(answer.sha256) && auSha(answer.locations_sha256) && answer.rows?.length === preview.row_count
      && auEvery(answer.rows, (item, i) => {
        const w = preview.rows[i];
        return auObj(item, "key,row") && activityUndoBatchKey(item.key) === activityUndoBatchKey(w.key)
          && (w.restored === null ? item.row === null : activityUndoRow(item.row, "collection") && auSameRow(item.row, w.restored, ACTIVITY_UNDO_FIELDS.collection));
      });
  }
  if (answer.space !== preview.space || !auSha(answer.sha256) || !auStr(answer.revision)) return false;
  if (preview.action === "token_batch_update") {
    return auObj(answer, [...base, "restored_rows"]) && answer.action === preview.action && answer.row_count === preview.row_count
      && auMatched(answer.restored_rows, new Map(preview.rows.map(i => [i.token_row_id, i.restored])),
        item => auObj(item, "row,token_row_id") ? item.token_row_id : null, (item, row) => activityUndoRow(item.row, "tokens") && auSameRow(item.row, row, ACTIVITY_UNDO_FIELDS.tokens));
  }
  if (!(preview.action === "remove" && preview.kind === "tokens") && Object.hasOwn(answer, "removed_token_row_id")) return false;
  if (preview.action === "token_batch_remove") {
    return auObj(answer, [...base, "removed_token_row_ids", "restored"]) && answer.action === preview.action
      && answer.row_count === preview.row_count && answer.restored === null && answer.removed_token_row_ids?.length === preview.row_count
      && auEvery(answer.removed_token_row_ids, (rid, i) => rid === preview.rows[i].token_row_id);
  }
  if (Object.hasOwn(answer, "removed_token_row_ids")) return false;
  if (preview.action === "batch_remove") {
    return answer.action === "batch_remove" && answer.row_count === preview.row_count && answer.restored === null
      && !["restored_rows", "added_key", "removed_key"].some(f => Object.hasOwn(answer, f))
      && auMatched(answer.removed_keys, new Map(preview.rows.map(i => [activityUndoBatchKey(i.key), true])), raw => activityUndoBatchKey(raw), () => true);
  }
  if (Object.hasOwn(answer, "removed_keys")) return false;
  if (["batch_metadata", "batch_update", "batch_add"].includes(preview.action)) {
    return answer.action === preview.action && answer.row_count === preview.row_count && !["restored", "added_key", "removed_key"].some(f => Object.hasOwn(answer, f))
      && auMatched(answer.restored_rows, new Map(preview.rows.map(i => [activityUndoBatchKey(i.key), i.restored])),
        item => auObj(item, "key,row") && activityUndoRow(item.row, "collection") ? activityUndoBatchKey(item.key, item.row) : null,
        (item, row) => auSameRow(item.row, row, ACTIVITY_UNDO_FIELDS.collection));
  }
  if (preview.action === "token_batch_add") {
    const ids = answer.added_token_row_ids;
    return auObj(answer, [...base, "added_token_row_ids", "restored_rows"]) && answer.action === "token_batch_add" && answer.row_count === preview.row_count
      && ids?.length === preview.row_count && auEvery(ids, r => auInt(r)) && new Set(ids).size === ids.length
      && answer.restored_rows?.length === preview.row_count
      && auEvery(answer.restored_rows, (row, i) => activityUndoRow(row, "tokens") && auSameRow(row, preview.rows[i].restored, ACTIVITY_UNDO_FIELDS.tokens));
  }
  if (["added_token_row_ids", "row_count", "restored_rows"].some(f => Object.hasOwn(answer, f))) return false;
  if (preview.action === "token_add") {
    return auObj(answer, "action,added_token_row_id,expect,kind,restored,revision,saved,sha256,source_id,space,summary")
      && answer.action === "token_add" && auInt(answer.added_token_row_id) && activityUndoRow(answer.restored, "tokens") && auSameRow(answer.restored, preview.restored, ACTIVITY_UNDO_FIELDS.tokens);
  }
  if (Object.hasOwn(answer, "added_token_row_id")) return false;
  if (preview.action === "add") {
    return preview.kind === "collection" && answer.action === "add" && !Object.hasOwn(answer, "removed_key")
      && activityUndoRow(answer.restored, "collection") && auSameRow(answer.restored, preview.restored, ACTIVITY_UNDO_FIELDS.collection)
      && activityUndoBatchKey(answer.added_key, preview.restored) !== null;
  }
  if (preview.action === "remove") {
    if (answer.action !== "remove" || Object.hasOwn(answer, "added_key") || answer.restored !== null) return false;
    return preview.kind === "tokens"
      ? !Object.hasOwn(answer, "removed_key") && auInt(answer.removed_token_row_id) && answer.removed_token_row_id === preview.token_row_id
      : preview.kind === "collection" && activityUndoBatchKey(answer.removed_key, preview.current) !== null;
  }
  return !["action", "removed_key", "added_key"].some(f => Object.hasOwn(answer, f))
    && activityUndoRow(answer.restored, preview.kind) && auSameRow(answer.restored, preview.restored, ACTIVITY_UNDO_FIELDS[preview.kind]);
}

// ------------------------------------------------------------ sheet plumbing

function activityUndoRemovalReason(value) {
  if (typeof value !== "string" || [...value].length > 200) return null;
  const reason = value.replace(/\p{Cf}/gu, "").replace(/[\p{White_Space}\u001c-\u001f]+/gu, " ").trim();
  return reason && !/[\u0000-\u001f\u007f]/.test(reason) ? reason : null;
}

function activityUndoOwner(ctx) {
  const view = ctx.view;
  return view.undoCtx === ctx && ctx.profile === state.profile?.id && ctx.space === ownSpace()
    && ctx.token === routeToken && view.token === ctx.token && view.profile === ctx.profile
    && ctx.hash === location.hash && view.hash === ctx.hash && JSON.stringify(view.filter) === ctx.filterSignature
    && view.days === ctx.root && ctx.root.isConnected && view.seq === ctx.seq;
}

function activityUndoButton(view, change) {
  if (change.undo && Object.hasOwn(change.undo, "read_only")) return null;
  if (change.undo?.review !== true || !auInt(change.id)) return null;
  const id = change.id, root = view.days;
  const endpoint = { wishlist: "/api/activity/wishlist-undo", accessory: "/api/activity/accessory-undo",
    product_kit: "/api/activity/product-kit-undo", mixed: ACTIVITY_UNDO_MIXED_ENDPOINT }[change.undo.kind] || "/api/activity/undo";
  const button = el("button", { type: "button", class: "btn btn-secondary activity-review-undo", text: "Review undo", onclick: () => {
    if (view.undoBusy || view.undoRefreshNeeded || view.undoCtx || view.older?.disabled || root !== view.days || !root.isConnected
        || !button.isConnected || !root.contains(button) || view.token !== routeToken || view.profile !== state.profile?.id
        || view.hash !== location.hash || document.querySelector("dialog[open]")) return;
    openActivityUndo(view, id, endpoint);
  } });
  return button;
}

/** Verify one current image, then display both recorded crops from its same local bytes. */
function activityUndoPhotoPreview(ctx, frames, changed) {
  const preview = ctx.preview, signature = JSON.stringify(preview), controller = new AbortController();
  const photo = { ready: false, failed: false, url: null, images: [] }; let active = true;
  const current = () => active && ctx.current() && ctx.preview === preview && JSON.stringify(preview) === signature;
  const release = () => {
    if (!active) return;
    active = false; controller.abort(); photo.ready = false;
    for (const img of photo.images) { img.onload = img.onerror = null; img.removeAttribute("src"); }
    for (const frame of frames) for (const clip of frame.box.querySelectorAll(".acc-crop")) clip.style.visibility = "hidden";
    if (photo.url !== null) { URL.revokeObjectURL(photo.url); photo.url = null; }
  };
  ctx.photoRelease = release;
  photo.valid = () => current() && photo.ready && !photo.failed && photo.url !== null && photo.images.length === 2
    && photo.images.every(img => img.isConnected && ctx.sheet.body.contains(img) && img.src === photo.url
      && (!img.currentSrc || img.currentSrc === photo.url) && img.complete && img.naturalWidth > 0 && img.naturalHeight > 0);
  const load = frame => new Promise((resolve, reject) => {
    const img = el("img", { alt: frame.label, decoding: "async" }), [x, y, w, h] = activityUndoAccessoryCrop(frame.crop);
    Object.assign(img.style, { width: `${100 / w}%`, height: `${100 / h}%`, left: `${-100 * x / w}%`, top: `${-100 * y / h}%` });
    const clipped = el("span", { class: "acc-crop", style: "visibility: hidden" }, img); frame.box.append(clipped); photo.images.push(img);
    const loaded = () => {
      if (!current() || img.src !== photo.url || !img.complete || !img.naturalWidth || !img.naturalHeight) return reject(Error("The photo did not decode."));
      const ratio = w * img.naturalWidth / (h * img.naturalHeight);
      clipped.style.aspectRatio = String(ratio); clipped.classList.toggle("acc-crop-tall", ratio < 1); resolve();
    };
    const decoding = typeof img.decode === "function";
    img.onload = () => { if (!decoding) loaded(); }; img.onerror = () => reject(Error("The photo did not load.")); img.src = photo.url;
    if (decoding) Promise.resolve(img.decode()).then(loaded, reject); else if (img.complete) loaded();
  });
  Promise.resolve().then(async () => {
    if (!current()) return release();
    const meta = preview.photo, mime = { jpg: "image/jpeg", png: "image/png", webp: "image/webp" }[meta.name.split(".").at(-1)];
    const url = accImgSrc("/accessory-img/" + encodeURIComponent(meta.name) + "?v=" + meta.version);
    const response = await fetch(url, { method: "GET", cache: "no-store", credentials: "same-origin", mode: "same-origin", redirect: "error",
      signal: controller.signal, headers: { Accept: mime, "X-Deck-Lab-Viewer": ctx.profile } });
    if (!current()) return release();
    if (!response.ok || response.status !== 200 || response.redirected || response.headers.get("ETag") !== '"' + meta.sha256 + '"'
        || response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== mime
        || response.headers.get("Content-Length") !== String(meta.size) || !response.body?.getReader) throw Error("The current photo could not be verified.");
    const reader = response.body.getReader(), chunks = []; let size = 0;
    try {
      for (let part = await reader.read(); !part.done; part = await reader.read()) {
        if (!current()) return release();
        if (!(part.value instanceof Uint8Array)) throw Error("The photo stream could not be checked.");
        if ((size += part.value.byteLength) > meta.size || size > 4 * 1024 * 1024) { controller.abort(); throw Error("The photo is too large."); }
        chunks.push(part.value);
      }
    } finally { reader.releaseLock?.(); }
    const blob = size === meta.size ? new Blob(chunks, { type: mime }) : null;
    if (!blob || blob.size !== meta.size) throw Error("The photo blob could not be checked.");
    if (!current()) return release();
    const objectUrl = URL.createObjectURL(blob);
    if (typeof objectUrl !== "string" || !objectUrl.startsWith("blob:")) throw Error("The photo preview could not be created.");
    photo.url = objectUrl; await Promise.all(frames.map(load));
    if (!current()) return release();
    if (photo.images[0].naturalWidth !== photo.images[1].naturalWidth || photo.images[0].naturalHeight !== photo.images[1].naturalHeight) throw Error("The photo views disagree.");
    for (const frame of frames) for (const clip of frame.box.querySelectorAll(".acc-crop")) clip.style.visibility = "";
    photo.ready = true; changed();
  }).catch(() => { if (current()) { photo.failed = true; release(); changed(); } else release(); });
  return photo;
}

function openActivityUndo(view, id, endpoint = "/api/activity/undo") {
  if (!["/api/activity/undo", "/api/activity/wishlist-undo", "/api/activity/accessory-undo", "/api/activity/product-kit-undo", ACTIVITY_UNDO_MIXED_ENDPOINT].includes(endpoint)) return null;
  const ctx = { view, id, endpoint, root: view.days, seq: view.seq, profile: state.profile?.id, space: ownSpace(), token: routeToken,
    hash: location.hash, filter: { ...view.filter }, filterSignature: JSON.stringify(view.filter),
    pending: false, saved: false, needsRefresh: false, refreshing: false, refreshed: false, preview: null };
  view.undoCtx = ctx; view.undoBusy = true;
  const sheet = ctx.sheet = colOpenSheet("Review undo", { wide: true, onClose: () => {
    ctx.previewRequest?.abort(); ctx.photoRelease?.();
    if (!activityUndoOwner(ctx) || ctx.pending) return;
    if (ctx.saved || ctx.needsRefresh) activityUndoAfterClose(ctx); else { view.undoCtx = null; view.undoBusy = false; }
  } });
  sheet.beforeDismiss = () => !ctx.pending;
  ctx.current = () => activityUndoOwner(ctx) && ctx.endpoint === endpoint && !sheet.closed;
  ctx.here = () => ctx.current() && [...document.querySelectorAll("dialog[open]")].at(-1) === sheet.dialog;
  const fetchPreview = () => {
    ctx.previewRequest?.abort();
    const request = ctx.previewRequest = new AbortController(), focused = document.activeElement;
    const current = () => ctx.current() && ctx.previewRequest === request && !request.signal.aborted;
    clear(sheet.body).append(loadingBox("Checking whether this change can be undone…"));
    sheetActions(sheet, [{ text: "Cancel", onclick: () => sheet.close() }]);
    if (focused && !focused.isConnected) { sheet.heading.setAttribute("tabindex", "-1"); sheet.heading.focus({ preventScroll: true }); }
    api(endpoint + "?" + new URLSearchParams({ id }), { signal: request.signal, wakeHop: false, cache: "no-store" }).then(data => {
      if (!current()) return;
      if (data?.available === false && data.id === id && typeof data.reason === "string") {
        clear(sheet.body).append(el("p", { text: "Undo is not available for this change." }), auSub(data.reason));
        return sheetActions(sheet, [{ text: "Close", onclick: () => sheet.close() }]);
      }
      const preview = activityUndoEvidence(data, id, ctx.space, ctx.profile);
      const expected = { wishlist: "/api/activity/wishlist-undo", accessory: "/api/activity/accessory-undo", product_kit: "/api/activity/product-kit-undo", mixed: ACTIVITY_UNDO_MIXED_ENDPOINT }[preview?.kind] || "/api/activity/undo";
      if (!preview || endpoint !== expected) throw new Error("The Undo preview could not be checked.");
      ctx.preview = preview; activityUndoRender(ctx);
    }).catch(failure => {
      if (!current()) return;
      clear(sheet.body).append(errorBox("The Undo preview couldn't be loaded", failure, () => { if (ctx.here()) fetchPreview(); }, null));
      sheetActions(sheet, [{ text: "Close", onclick: () => sheet.close() }]);
    });
  };
  fetchPreview(); return sheet;
}

/** Shared form controller: reason input, confirmation checkboxes, photo check, optimistic save and focus ownership. */
function activityUndoMountForm(ctx, { reason = null, checks = [], photoFrames = null, photoStatus = null,
    strictApiError = false, failSuffix = " Reload Activity before reviewing another Undo." } = {}) {
  const { sheet, preview, endpoint } = ctx, signature = JSON.stringify(preview), profile = state.profile;
  const locked = () => ctx.pending || ctx.saved || ctx.needsRefresh;
  const stillValid = () => ctx.here() && state.profile === profile && ctx.preview === preview
    && JSON.stringify(preview) === signature && Boolean(activityUndoEvidence(preview, ctx.id, ctx.space, ctx.profile));
  let reasonInput = null, acceptedReason = "", reviewedReason = null, photo = null;
  if (reason) {
    const id = "activity-undo-reason-" + sheet.heading.id;
    reasonInput = el("input", { id, type: "text", maxlength: reason.max || 400, autocomplete: "off",
      "aria-label": reason.aria || null, "aria-describedby": reason.hint ? id + "-hint" : null });
    const normalized = reason.hint ? el("p", { class: "sub", role: "status", "aria-live": "polite" }) : null;
    add(sheet.body, [el("label", { class: "field", for: id }, el("span", { text: reason.label }), reasonInput),
      reason.hint ? el("p", { class: "field-hint", id: id + "-hint", text: reason.hint }) : null, normalized]);
    const onInput = () => {
      if (!stillValid() || locked() || !reasonInput.isConnected || !sheet.body.contains(reasonInput)) { reasonInput.value = acceptedReason; return; }
      const changed = reasonInput.value !== acceptedReason;
      if (!changed && sheet.foot.querySelector(".btn-primary")) return;
      acceptedReason = reasonInput.value; reviewedReason = activityUndoRemovalReason(acceptedReason);
      if (normalized) normalized.textContent = reviewedReason ? "Reason to be saved: " + reviewedReason : "Enter a nonblank reason of at most 200 characters.";
      error.textContent = ""; actions();
      if (changed && document.activeElement === reasonInput) reasonInput.scrollIntoView?.({ block: "nearest" });
    };
    reasonInput.addEventListener("input", onInput); reasonInput.addEventListener("change", onInput);
  }
  const boxes = checks.map((spec, index) => {
    const id = `activity-undo-check-${index}-${sheet.heading.id}`;
    const input = el("input", { id, type: "checkbox", disabled: spec.needsPhoto ? true : null }); input.checked = false;
    sheet.body.append(el("label", { class: "choice", for: id }, input, el("span", { text: spec.label })));
    const box = { spec, input, checked: false };
    input.addEventListener("change", () => {
      if (!stillValid() || locked() || !input.isConnected || !sheet.body.contains(input) || spec.needsPhoto && !photo?.valid()) { input.checked = box.checked; return; }
      box.checked = input.checked === true; input.checked = box.checked; error.textContent = ""; actions();
    });
    return box;
  });
  const error = el("p", { class: "form-error", role: "alert", tabindex: "-1" });
  sheet.body.append(error);
  const ready = () => !ctx.pending && (!reason || Boolean(reviewedReason)) && boxes.every(b => b.checked && (!b.spec.needsPhoto || photo?.valid())) && (!photoFrames || Boolean(photo?.valid()));
  function actions() {
    if (reasonInput) reasonInput.disabled = locked();
    for (const b of boxes) { b.input.checked = b.checked; b.input.disabled = locked() || Boolean(b.spec.needsPhoto && !photo?.valid()); }
    sheetActions(sheet, ctx.saved
      ? [{ text: "Done", kind: "primary", onclick: e => { if (stillValid() && e.currentTarget.isConnected) sheet.close(); } }]
      : ctx.needsRefresh
        ? [{ text: "Reload Activity", kind: "primary", onclick: e => { if (stillValid() && e.currentTarget.isConnected) sheet.close(); } }, { text: "Close", onclick: () => sheet.close() }]
        : [{ text: "Cancel", disabled: ctx.pending, onclick: () => sheet.close() },
          { text: ctx.pending ? "Saving Undo…" : "Save Undo", kind: "primary", disabled: !ready(), onclick: save }]);
  }
  async function save(event) {
    if (!stillValid() || locked() || ctx.endpoint !== endpoint || !event?.currentTarget?.isConnected || !sheet.foot.contains(event.currentTarget)) return;
    if (reason && (!reasonInput.isConnected || !sheet.body.contains(reasonInput) || reasonInput.value !== acceptedReason
        || !reviewedReason || activityUndoRemovalReason(reasonInput.value) !== reviewedReason)) {
      error.textContent = "Enter and review a nonblank reason of at most 200 characters before saving Undo."; return;
    }
    for (const b of boxes) {
      if (!b.input.isConnected || !sheet.body.contains(b.input) || !b.checked || b.input.checked !== true || b.spec.needsPhoto && !photo?.valid()) {
        if (b.spec.error) error.textContent = b.spec.error; return;
      }
    }
    const trigger = document.activeElement;
    const focusOwned = () => document.activeElement === trigger || document.activeElement === document.body || !document.activeElement?.isConnected;
    const payload = { id: ctx.id, expect: preview.expect, ...(reason ? { reason: reviewedReason } : {}) };
    for (const b of boxes) payload[b.spec.field] = true;
    ctx.pending = true; error.textContent = ""; actions();
    try {
      const answer = await apiWrite(endpoint, payload);
      if (preview.kind !== "wishlist") invalidateLibrary();
      if (!activityUndoReceipt(answer, preview)) throw new Error("The Undo result could not be confirmed.");
      if (!activityUndoOwner(ctx) || state.profile !== profile) return;
      ctx.saved = true;
      if (ctx.current()) {
        const msg = el("p", { role: "status", tabindex: "-1", text: "Undo saved as a new change. " + answer.summary });
        sheet.body.append(msg); actions(); if (stillValid() && focusOwned()) msg.focus();
      }
    } catch (failure) {
      if (preview.kind !== "wishlist") invalidateLibrary();
      if (!activityUndoOwner(ctx) || state.profile !== profile) return;
      ctx.needsRefresh = true;
      error.textContent = (strictApiError ? (failure instanceof ApiError ? failure.message : "The Undo result could not be confirmed.")
        : (failure.status ? failure.message : "The Undo result could not be confirmed.")) + failSuffix;
      if (ctx.current() && stillValid() && focusOwned()) error.focus();
    } finally {
      ctx.pending = false;
      if (activityUndoOwner(ctx) && state.profile === profile) { if (ctx.current()) actions(); else activityUndoAfterClose(ctx); }
    }
  }
  actions();
  if (photoFrames) {
    const photoCtx = { ...ctx, current: () => ctx.current() && state.profile === profile && ctx.preview === preview && JSON.stringify(preview) === signature };
    photo = activityUndoPhotoPreview(photoCtx, photoFrames, () => {
      if (!photoCtx.current()) return;
      if (photo.failed) {
        for (const b of boxes) if (b.spec.needsPhoto) b.checked = b.input.checked = false;
        ctx.needsRefresh = true; photoStatus.node.textContent = photoStatus.fail;
        if (photoStatus.failError) error.textContent = photoStatus.failError;
      } else photoStatus.node.textContent = photoStatus.ok;
      actions();
    });
    ctx.photoRelease = photoCtx.photoRelease;
  }
}

// ------------------------------------------------------------- body builders

function activityUndoWatchlistBody(body, preview) {
  const literal = ["notes", "source"], where = r => [r.printing === "exact" ? "Printing exact" : "Printing any", r.for ? "for " + r.for : "", r.state].filter(Boolean).join(" · ");
  const whole = r => auRowKv(r, ACTIVITY_UNDO_FIELDS.watchlist.filter(f => Object.hasOwn(r, f)), { words: ACTIVITY_UNDO_WATCHLIST_WORDS, literal });
  if (preview.action === "watchlist_mixed") {
    const { updated, added, removed } = preview.counts;
    const parts = [
      updated && "restores the recorded values of " + (updated === 1 ? "the row it updated" : "all " + plural(updated, "row") + " it updated"),
      added && "removes " + (added === 1 ? "the row it added" : "all " + plural(added, "row") + " it added"),
      removed && "adds " + (removed === 1 ? "the row it removed back to the queue as a new row, near where it was" : "all " + plural(removed, "row") + " it removed back to the queue, each as a new row near where it was"),
    ].filter(Boolean);
    const group = (c, one, many) => { const items = preview.rows.filter(i => i.change === c);
      return items.length ? [el("h4", { text: items.length === 1 ? one : many }), auPanels(items, i => auBatchCard(i.label, ...(c === "updated" ? [auSub(where(i.current)), ...auDiffs(i.fields, ACTIVITY_UNDO_WATCHLIST_WORDS, literal)] : [whole(c === "added" ? i.current : i.restored)])))] : []; };
    return body.append(auWarn("Undo reverses this whole change together: it " + parts.join("; it ") + "."),
      auSub(AU_AUDIT + " Each row is checked again when you save, against the queue as it is now. Nothing is ordered, bought or cancelled."),
      auSub("Review all " + plural(preview.row_count, "purchase-queue row") + " below. There is no partial selection."),
      ...group("updated", "Updated row: recorded values to restore", "Updated rows: recorded values to restore"),
      ...group("added", "Added row to remove", "Added rows to remove"), ...group("removed", "Removed row to add back", "Removed rows to add back"));
  }
  if (["watchlist_remove", "watchlist_add"].includes(preview.action)) {
    const removing = preview.action === "watchlist_remove", one = preview.row_count === 1, many = plural(preview.row_count, "purchase-queue row");
    return body.append(auWarn(removing ? (one ? "Undo removes the purchase-queue row this change added." : "Undo removes all " + many + " this change added. Every added row will be removed together.")
        : one ? "Undo adds the purchase-queue row this change removed back to the queue, as a new row, near where it was." : "Undo adds all " + many + " this change removed back to the queue, each as a new row, near where it was."),
      auSub(AU_AUDIT + (removing ? " Each row is checked again when you save." : " Each row is checked again when you save, against the queue as it is now.") + " Nothing is ordered, bought or cancelled."),
      auSub(one ? "Review the " + (removing ? "current" : "recorded") + " row below." : "Review every " + (removing ? "current" : "recorded") + " row below. There is no partial selection."),
      auPanels(preview.rows, i => auBatchCard(i.label, whole(removing ? i.current : i.restored))));
  }
  body.append(auSub(preview.row_count === 1 ? "Review the purchase-queue row below. Its recorded values will be restored in one new audited change; the original change stays in Activity."
      : "Review all " + plural(preview.row_count, "purchase-queue row") + " below. Their recorded values will be restored together in one new audited change; the original change stays in Activity."),
    auSub("Each row is checked again when you save. Nothing is ordered, bought or removed."),
    auPanels(preview.rows, i => auBatchCard(i.label, auSub(where(i.current)), ...auDiffs(i.fields, ACTIVITY_UNDO_WATCHLIST_WORDS, literal))));
}

function activityUndoOrderQueueBody(ctx) {
  const { sheet, preview } = ctx, orderPanel = order => {
    if (order === null) return auSub("No recorded order");
    const panel = el("div", {}, el("p", { text: `${order.id} · ${auText(order.seller)} · ${auText(order.ordered_on)}` }),
      ...[order.notes, order.audit_notes, ...order.sources].filter(Boolean).map(w => el("p", { class: "activity-undo-note", text: w })));
    for (const part of order.components) {
      const details = el("details", {}, el("summary", { text: `${part.id} · ${part.kind} · ${part.status} · ${plural(part.rows.length, "recorded row")}` }),
        part.product ? el("p", { text: `${part.name || part.product} · ${part.product_status}${part.format ? ` · ${part.format}` : ""}` }) : null);
      for (const row of part.rows) {
        const name = part.kind === "tokens" ? auTokenLabel(row) : row.name;
        const printing = (part.kind === "tokens" ? [row.set, row.front_collector_number, row.back_collector_number, row.finish] : [row.set, row.collector_number, row.finish]).filter(Boolean).join(" ");
        details.append(el("p", { text: `${row.quantity} × ${name} · ${printing || "Printing not confirmed"}${row.section ? ` · ${row.section}` : ""}${row.deck ? ` · ${row.deck}` : ""}` }));
        if (part.kind !== "tokens") details.append(auSub(`Condition: ${auText(row.condition)} · Language: ${auText(row.language)}`));
        if (part.kind === "product") for (const [f, lbl] of [["section", "Section"], ["deck", "Product deck"], ["rarity", "Rarity"], ["in_play_boosters", "In play boosters"]])
          if (Object.hasOwn(row, f)) details.append(auSub(`${lbl}: ${auText(row[f])}`));
        for (const n of [row.notes, row.front_details, row.back_details].filter(Boolean)) details.append(el("p", { class: "activity-undo-note", text: n }));
      }
      for (const n of [...part.checks.map(t => "Check on arrival: " + t), ...part.verified_checks.map(t => "Already checked: " + t)]) details.append(el("p", { class: "activity-undo-note", text: n }));
      panel.append(details);
    }
    return panel;
  };
  clear(sheet.body).append(
    auWarn("Restore this recorded order and its purchase-queue intent together in one new audited change. Every row is checked again when you save; the original stays in Activity."),
    auSub("Contact the shop separately to change an order with them."),
    auPanels([["Current order", preview.current], ["Restored by Undo", preview.restored]], ([title, order]) => el("section", { class: "panel" }, el("h4", { text: title }), orderPanel(order))));
  for (const item of preview.queue.rows) {
    const qRow = row => row ? auRowKv(row, ACTIVITY_UNDO_FIELDS.watchlist.filter(f => Object.hasOwn(row, f)), { words: ACTIVITY_UNDO_WATCHLIST_WORDS, literal: ACTIVITY_UNDO_FIELDS.watchlist }) : auSub("No queue row");
    sheet.body.append(auBatchCard(item.label, el("h5", { text: "Current queue" }), qRow(item.current), el("h5", { text: "Queue restored by Undo" }), qRow(item.restored)));
  }
  activityUndoMountForm(ctx, { strictApiError: true, failSuffix: " Reload Activity before another review.",
    reason: { label: "Reason for this complete recorded correction (required)", aria: "Reason for restoring the complete order and queue", max: 200 } });
}

function activityUndoMixedBody(ctx) {
  const { sheet, preview } = ctx, importing = preview.action === "import_undo", trading = preview.action === "trade_undo";
  const copies = n => n + (n === 1 ? " copy" : " copies");
  const printing = r => `${r.name} (${r.set.toUpperCase()} ${r.collector_number}, ${r.finish})`;
  const facts = r => `Condition ${auText(r.condition)} · Language ${auText(r.language)}${r.notes ? " · Notes: " + r.notes : ""}`;
  const list = (title, items) => items.length ? el("section", { class: "panel" }, el("h3", { text: title }),
    el("ul", { class: "activity-undo-mixed-list" }, ...items.map(i => el("li", { class: "activity-undo-mixed-row" }, ...i)))) : null;
  clear(sheet.body).append(el("h3", { text: preview.label }),
    auWarn(importing ? "Save Undo takes every card this import added back out of the collection: " + copies(preview.cards) + " in all. The uploaded file stays kept as a record of what was sent."
      : trading ? "Save Undo reverses this trade: it takes the " + copies(preview.cards) + " that came in back out of the collection and puts back the " + copies(preview.returned_cards) + " that left, as they were."
      : "Save Undo puts these order parts back on order, as if the delivery hadn't been received, and takes out the " + copies(preview.cards) + " and token cards it added. Their arrival checks come back to do again."),
    auSub("Every row below is undone together, with no partial selection. If anything here changes before you save, nothing is saved. " + AU_AUDIT));
  add(sheet.body, [
    list("Order parts going back on order", preview.components.map(i => [el("strong", { text: `Order ${i.order}: ${i.component} (${i.kind})` }),
      el("span", { class: "sub", text: ` received ${auText(i.received_on)}${i.checks.length ? " · checks to do again: " + i.checks.join("; ") : ""}${i.corrected ? ` · its rows corrected on arrival go back as ordered (${i.corrected.received} → ${i.corrected.ordered}${i.corrected.ordered === 1 ? " row)" : " rows)"}` : ""}` })])),
    list("Products going back on order", preview.products.map(i => [el("strong", { text: i.product }), el("span", { class: "sub", text: ` back to ${i.status}${i.intact === "yes" ? " (it was kept intact)" : ""}` })])),
    trading && list("Cards that left, coming back", preview.returned.added.map(r => [el("strong", { text: `${printing(r)} × ${r.quantity}` }), el("span", { class: "sub activity-undo-note", text: " " + facts(r) })])),
    trading && list("Collection rows going back to more copies", preview.returned.raised.map(i => [el("strong", { text: `${printing(i.current)}: ${i.current.quantity} → ${i.restored.quantity}` }), el("span", { class: "sub activity-undo-note", text: " " + facts(i.restored) })])),
    list(trading ? "Cards that came in, to remove" : "Collection rows to remove", preview.collection.removed.map(r => [el("strong", { text: `${printing(r)} × ${r.quantity}` }), el("span", { class: "sub activity-undo-note", text: " " + facts(r) })])),
    list("Collection rows going back to fewer copies", preview.collection.reduced.map(i => [el("strong", { text: `${printing(i.current)}: ${i.current.quantity} → ${i.restored.quantity}` }), el("span", { class: "sub activity-undo-note", text: " " + facts(i.restored) })])),
    list("Token cards to remove", preview.tokens.removed.map(r => [el("strong", { text: `${auTokenLabel(r)} × ${r.quantity}` })])),
    list("Token cards going back to fewer cards", preview.tokens.reduced.map(i => [el("strong", { text: `${auTokenLabel(i.current)}: ${i.current.quantity} → ${i.restored.quantity}` })])),
    list("Upload kept", preview.uploads.map(name => [el("span", { text: name })])),
  ]);
  activityUndoMountForm(ctx, { reason: { label: `Why undo this ${importing ? "import" : trading ? "trade" : "receipt"}? (required)`,
    hint: trading ? "Up to 200 characters. Enter why this trade should be reversed."
      : "Up to 200 characters. Enter why these cards should come back out of the collection." } });
}

function activityUndoRender(ctx) {
  const { sheet, preview } = ctx;
  if (preview.kind === "order_queue") return activityUndoOrderQueueBody(ctx);
  if (preview.kind === "mixed") return activityUndoMixedBody(ctx);
  if (preview.kind === "product_kit") {
    const kit = s => auKv([["Sleeves", s.sleeves || "None assigned", "activity-undo-note"], ["Deck box", s.deck_box || "None assigned", "activity-undo-note"]]);
    clear(sheet.body).append(
      auWarn(`Review all ${plural(preview.row_count, "owned intact product")}. Every sleeves and deck-box assignment shown restores together as one new audited change. There is no partial selection.`),
      auSub("Saving checks each kit assignment against this collection’s accessories, available boxes and current product records. Check the physical kit with each product before confirming. Cards, packed tokens, photos and every deck stay as they are."),
      auSub("Changes that also touched decks are reviewed through Deck History and a separate product-kit check. This action restores product-only kit records; the original change stays in Activity."),
      auPanels(preview.rows, r => el("section", { class: "panel activity-undo-product-kit" },
        el("h3", { text: r.title }), auSub(r.file), el("h4", { text: "Current kit" }), kit(r.current), el("h4", { text: "Restored by Undo" }), kit(r.restored))));
    return activityUndoMountForm(ctx, { strictApiError: true, checks: [{ field: "confirm_kit",
      label: "I confirm all restored sleeves and deck-box assignments shown match the physical kit with these intact products." }] });
  }
  if (preview.action === "collection_change_restore") {
    const rowKv = r => r === null ? auSub("No row") : auRowKv(r, ACTIVITY_UNDO_FIELDS.collection, { literal: ["notes"] });
    clear(sheet.body).append(
      auWarn("Review this complete collection change. Every row below is restored together in one new audited change; the original stays in Activity. There is no partial selection."),
      auSub("Physical cards and their use in built decks and intact products are checked again when you save. A printing being free is never assumed."),
      auSub(preview.location_transfer
        ? "The current storage location follows the replacement back to the restored printing: " + (preview.location_transfer.location || "Not recorded") + ". Other current rows keep their locations. No historical location is restored."
        : "Current rows keep their storage locations. Restored deleted rows start without a location; removed rows lose theirs. No historical location is restored."),
      auPanels(preview.rows, i => auBatchCard(i.label, el("h5", { text: "Current" }), rowKv(i.current), el("h5", { text: "Restored by Undo" }), rowKv(i.restored))));
    return activityUndoMountForm(ctx, { strictApiError: true,
      reason: preview.reason_required ? { label: "Reason for removing or replacing these recorded cards (required)", aria: "Reason for undoing the complete collection change", max: 200 } : null,
      checks: preview.physical_confirmation_required ? [{ field: "confirm_owned",
        label: "I confirm I still physically own every historical identity and every deleted copy shown above. Fewer copies need the Collection editor." }] : [] });
  }
  if (preview.action === ACTIVITY_UNDO_PHOTO_RECORD_ACTION) {
    const w = { id: "Record ID", kind: "Kind", quantity: "Recorded count", image_source: "Image-source URL", link: "Product link", image: "Current image file", capacity: "Box capacity", crop: "Crop coordinates" };
    const lbls = Object.fromEntries(ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS.map(f => [f, w[f] || capitalise(f)]));
    const frames = auPhotoFrames([["Current record and crop", preview.current], ["Restored record and crop", preview.restored]],
      (title, row, box) => [el("h3", { text: title }), box, auAccRow(row, ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS, lbls, true)]);
    const status = el("p", { class: "sub", role: "status", "aria-live": "polite", text: "Checking the current photo before reviewing both crops." }), row = preview.restored;
    clear(sheet.body).append(
      auWarn("Undo restores this whole recorded correction and crop together on the photo saved now. It cannot recover an earlier photo. Both views use the same verified current bytes; the photo and all kit assignments are kept."),
      auSub("Review both complete records. The restored count replaces this record's current total; sleeves count individual sleeves, boxes and playmats count items. If the facts differ from what you own, cancel and use Sleeves & boxes. Kind changes require an unused record and are checked again when saving."),
      auSub("Saved links restore as literal text. An image-source URL is not verified against the current photo. Saving creates one new audited change and keeps the original in Activity."),
      status, el("div", { class: "panels activity-undo-photos" }, frames.map(f => f.panel)));
    return activityUndoMountForm(ctx, { strictApiError: true, photoFrames: frames,
      photoStatus: { node: status, ok: "Both crops use the verified current photo. Review every restored detail and both crop views.", fail: "The current photo could not be verified. Reload Activity before reviewing this correction again." },
      checks: [{ field: "confirm_photo", needsPhoto: true, label: "I have checked both views and want this recorded crop on the current photo." },
        { field: "confirm_record", label: row.quantity === "0"
          ? `I confirm this zero-quantity reference record should have all the restored details and be ${auKindText(row.kind)}.`
          : `I confirm all restored details and the full count of ${auKindCount(row)} still physically owned as ${auKindText(row.kind)}.` }] });
  }
  const a = preview.action, acc = preview.kind === "accessory", tok = preview.kind === "tokens";
  const accessoryCounting = acc && a === "accessory_stock_update", accessoryRetyping = acc && a === "accessory_kind_update";
  const accessoryCorrecting = acc && a === "accessory_record_update", accessoryCropping = acc && a === "accessory_crop_update";
  const accessoryRemoving = acc && a === "accessory_remove", accessoryAdding = acc && a === "accessory_add";
  const queueRemoving = preview.kind === "watchlist" && (a === "watchlist_remove" || a === "watchlist_mixed" && preview.reason_required === true);
  const batchRemoving = a === "batch_remove", tokenBatchRemoving = tok && a === "token_batch_remove";
  const removing = batchRemoving || tokenBatchRemoving || accessoryRemoving || queueRemoving || a === "remove";
  const tokenBatch = tok && a === "token_batch_add", tokenAdding = tokenBatch || tok && a === "token_add";
  const batchAdding = a === "batch_add", adding = batchAdding || accessoryAdding || tokenAdding || a === "add";
  const words = { quantity: accessoryCounting ? (preview.current.kind === "sleeves" ? "Recorded quantity (individual sleeves)" : "Recorded quantity (items)") : accessoryCorrecting ? "Recorded quantity" : "Quantity",
    condition: "Condition", language: "Language", notes: "Notes", source: "Source", set: "Set", number: "Collector number", brand: "Brand", name: "Name", colour: "Colour",
    link: "Product link", image_source: "Recorded image source", capacity: "Box capacity (sleeved cards)", image: "Photo", crop: "Photo crop",
    ...(accessoryRetyping || accessoryCorrecting ? { kind: "Accessory kind" } : {}) };
  const form = { checks: [] };
  clear(sheet.body).append(el("h3", { text: preview.label }));
  if (preview.kind === "wishlist" && ["wishlist_add", "wishlist_remove"].includes(a)) {
    const restoring = a === "wishlist_add", row = restoring ? preview.restored : preview.current;
    add(sheet.body, [
      auWarn(restoring ? "Save Undo restores this entry to your wishlist." : "Save Undo removes this entry from your wishlist."),
      auSub("Review its saved printing, notes and source below. " + AU_AUDIT),
      Number.isInteger(preview.moved) ? auSub(`${preview.moved}${preview.moved === 1 ? " other entry moved" : " other entries moved"} along to make room for it, and ${preview.moved === 1 ? "goes" : "go"} back to ${preview.moved === 1 ? "its" : "their"} earlier place. Your list keeps its order.`) : null,
      Number.isInteger(preview.later) ? auSub(`${preview.later}${preview.later === 1 ? " later change" : " later changes"} to your wishlist ${preview.later === 1 ? "stays" : "stay"} as ${preview.later === 1 ? "it is" : "they are"}. The entry goes back to its old place.`) : null,
      auPanel(restoring ? "Historical wishlist entry to restore" : "Current wishlist entry to remove", auRowKv(row, ACTIVITY_UNDO_FIELDS.wishlist, { literal: ["notes", "source"] }))]);
  } else if (accessoryCropping) {
    const frames = auPhotoFrames([["Current crop", preview.current], ["Restored crop", preview.restored]],
      (title, row, box) => [el("h4", { text: title }), auSub(row.crop ? "Recorded crop: " + row.crop : "Whole current photo"), box]);
    const status = el("p", { class: "sub", role: "status", "aria-live": "polite", text: "Checking the current photo before you review its crops." });
    sheet.body.append(auWarn("This restores only the recorded crop on the photo saved now. It cannot recover an earlier photo. Both views below use the same verified current photo; the photo itself, stock and kit stay as they are."),
      auSub(auKindText(preview.current.kind) + " · " + auKindCount(preview.current)), status, el("div", { class: "panels activity-undo-photos" }, frames.map(f => f.panel)));
    form.photoFrames = frames;
    form.photoStatus = { node: status, ok: "Both views use the verified current photo. Review the crop you want to restore.",
      fail: "The current photo could not be verified. No crop review is available.", failError: "Reload Activity before reviewing this crop again." };
    form.checks.push({ field: "confirm_photo", needsPhoto: true, label: "I have checked both views and want this crop on the current photo.",
      error: "Wait for the verified current photo, then confirm both crop views before saving Undo." });
  } else if (preview.kind === "watchlist" && !queueRemoving) {
    activityUndoWatchlistBody(sheet.body, preview);
  } else if (a === "token_batch_update") {
    const one = preview.row_count === 1;
    const printing = r => [r.set ? r.set.toUpperCase() + " " + [r.front_collector_number, r.back_collector_number].filter(Boolean).join("/") : "Printing not recorded", r.finish || "finish not recorded", plural(r.quantity, "physical card")].join(" · ");
    sheet.body.append(
      auSub(one ? "Review the token-card row below. Its recorded values will be restored in one new audited change; the original change stays in Activity."
        : "Review all " + plural(preview.row_count, "token-card row") + " below. Their recorded values will be restored together in one new audited change; the original change stays in Activity. There is no partial selection."),
      auSub((one ? "The row is" : "Each row is") + " checked again when you save, with the packed token cards in deck boxes and products. The list follows the restored values. No token card is added or removed."),
      auPanels(preview.rows, i => auBatchCard(i.label, auSub(printing(i.current)), ...auDiffs(i.fields, ACTIVITY_UNDO_TOKEN_WORDS, ["front_details", "back_details", "notes"]))));
  } else if (["batch_update", "batch_metadata"].includes(a)) {
    const stock = a === "batch_update";
    if (stock) sheet.body.append(auWarn("Review the current and restored copy counts. Recorded quantities are checked again against cards in use when you save."));
    sheet.body.append(auSub("Review all " + plural(preview.row_count, "printing")
        + (stock ? " below. Their recorded quantities and metadata will be restored together in one new audited change; the original change stays in Activity."
          : " below. Their condition, language or notes will be restored together in one new audited change; the original change stays in Activity.")),
      auPanels(preview.rows, i => auBatchCard(i.label, auSub(`${i.key.set.toUpperCase()} ${i.key.collector_number} · ${i.key.finish}`), ...auDiffs(i.fields, words, ["notes"]))));
  } else if (removing) {
    if (queueRemoving) {
      activityUndoWatchlistBody(sheet.body, preview);
      const one = (a === "watchlist_mixed" ? preview.counts.added : preview.row_count) === 1;
      form.reason = { label: one ? "Reason for removing this added purchase-queue row (required)" : "Reason for removing all these added purchase-queue rows (required)",
        hint: "Up to 200 characters. Enter why " + (one ? "this row" : "these rows") + " should come off the purchase queue." };
    } else {
      const listed = batchRemoving || tokenBatchRemoving, copies = listed ? preview.rows.reduce((s, i) => s + i.current.quantity, 0) : preview.current.quantity;
      const warning = accessoryRemoving ? `Undo removes this entire accessory record, including its recorded quantity of ${auKindCount(preview.current)}.`
        : batchRemoving ? `Undo removes all ${plural(copies, "recorded copy", "recorded copies")} across all ${plural(preview.row_count, "printing")}. Every added row will be removed together.`
        : tokenBatchRemoving ? `Undo removes all ${plural(copies, "physical token card")}${preview.row_count === 1 ? " recorded in this added row." : ` recorded in these ${preview.row_count} added rows. Every added row will be removed together.`}${preview.rows.some(i => i.current.back.trim()) ? " Each front/back pair is one physical card." : ""}`
        : tok ? `Undo removes all ${plural(preview.current.quantity, "physical token card")} recorded in this row.${preview.current.back.trim() ? " Each front/back pair is one physical card." : ""}`
        : `Undo removes all ${plural(preview.current.quantity, "recorded copy", "recorded copies")} of this printing from the collection. The entire added row will be removed.`;
      sheet.body.append(auWarn(warning), auSub(AU_AUDIT + " " + (accessoryRemoving ? "Only an unused added record without a photo can be removed here. Deck and product references are checked again when you save; kit and photos stay as they are."
        : listed ? "The rows and their physical uses are checked again when you save." : "The row and its physical uses are checked again when you save.")));
      const rowOf = r => accessoryRemoving ? auAccRow(r, ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS, words) : auRowKv(r, ACTIVITY_UNDO_FIELDS[preview.kind], { literal: ["notes", "link", "image_source"] });
      auRowSection(sheet.body, listed, preview.rows, "Review every current row below. There is no partial selection.",
        accessoryRemoving ? "Current accessory record to remove" : tok ? "Current token-card row to remove" : "Current row to remove", i => rowOf(i.current || i), preview.current);
      form.reason = {
        label: accessoryRemoving ? "Reason for removing this added accessory record (required)"
          : tok ? (tokenBatchRemoving ? "Reason for removing all these added token-card rows (required)" : "Reason for removing this added token-card row (required)")
          : batchRemoving ? "Reason for removing all these added rows (required)" : "Reason for removing this added row (required)",
        hint: accessoryRemoving ? "Up to 200 characters. Enter why this entire record should be removed from Sleeves & boxes."
          : tok ? "Up to 200 characters. Enter why these physical token cards should be removed from the recorded tokens."
          : "Up to 200 characters. Enter why these copies should be removed from the collection.",
      };
    }
  } else if (accessoryAdding) {
    const row = preview.restored, zero = row.quantity === "0";
    add(sheet.body, [
      auWarn(zero ? "Restore this zero-quantity reference record. No owned items are added." : `Undo restores all ${auKindCount(row)} in this historical accessory record, in addition to the quantities already recorded in Sleeves & boxes.`),
      auSub("Saving creates one new audited change; the original audit stays in Activity. No photo or kit assignments are restored. Recorded image-source URLs restore as text; no photo is recovered."),
      zero ? null : auSub("Confirm only if the entire quantity is still physically owned in addition to the existing records. If you own fewer, cancel and use Sleeves & boxes to add the actual quantity."),
      auPanel("Historical accessory record to restore", auAccRow(row, ACTIVITY_UNDO_ACCESSORY_STOCK_FIELDS, words))]);
    form.checks.push({ field: "confirm_restore", error: "Review and confirm this historical accessory record before saving Undo.",
      label: zero ? "I confirm this zero-quantity accessory record should be restored." : `I confirm all ${auKindCount(row)} are still physically owned in addition to the quantities already recorded.` });
  } else if (tokenAdding || adding) {
    const rows = (tokenBatch || batchAdding) ? preview.rows.map(i => i.restored) : [preview.restored];
    const total = rows.reduce((s, r) => s + r.quantity, 0);
    if (tokenAdding) {
      const cards = plural(total, "physical token card"), where = tokenBatch && preview.row_count !== 1 ? ` recorded in these ${preview.row_count} deleted rows` : " recorded in this deleted row";
      sheet.body.append(
        auWarn(`Undo restores all ${cards}${where}${tokenBatch ? ", each as a new token-card row." : ", as a new token-card row."}${rows.some(r => r.back) ? " Each front/back pair is one physical card." : ""}`),
        auSub("Confirm only if you still physically have the whole recorded quantity. If you have fewer, cancel and add the cards you have on the Tokens page."),
        auSub((tokenBatch ? "Each restored row gets a new record; the deleted ones aren't brought back." : "The restored row gets a new record; the deleted one isn't brought back.") + " Earlier packing isn't reconnected: deck boxes and products keep their packed token cards as they are now. " + AU_AUDIT));
      auRowSection(sheet.body, tokenBatch, preview.rows, "Review every historical row below. All of them restore together; there is no partial selection.",
        "Historical token-card row to restore", i => auRowKv(i.restored || i, ACTIVITY_UNDO_FIELDS.tokens, { literal: ["front_details", "back_details", "notes"] }), preview.restored);
      form.checks.push({ field: "confirm_owned", error: "Confirm that every recorded copy is still physically owned before saving Undo.",
        label: `I confirm I still physically have all ${cards}${tokenBatch && preview.row_count !== 1 ? ` recorded in these ${preview.row_count} rows.` : " recorded in this row."}` });
    } else {
      const scope = batchAdding ? " across all " + plural(preview.row_count, "printing") : " of this printing";
      sheet.body.append(
        auWarn(`Undo restores all ${plural(total, "recorded copy", "recorded copies")}${scope}, with the historical condition, language and notes shown below.`),
        auSub("Confirm only if you still physically own the entire recorded quantity. If you own fewer copies, cancel and use Collection to record the copies you still own."), auSub(AU_AUDIT));
      auRowSection(sheet.body, batchAdding, preview.rows, "Review every historical row below. All printings restore together; there is no partial selection.",
        "Historical row to restore", i => auRowKv(i.restored || i, ACTIVITY_UNDO_FIELDS.collection, { literal: ["notes"] }), preview.restored);
      form.checks.push({ field: "confirm_owned", error: "Confirm that every recorded copy is still physically owned before saving Undo.",
        label: `I confirm all ${plural(total, "recorded copy", "recorded copies")}${scope} are still physically owned.` });
    }
  } else {
    const identity = accessoryCorrecting ? [] : preview.kind === "wishlist" ? ["name", ...["set", "number"].filter(f => !preview.fields?.some(i => i.field === f))]
      : ACTIVITY_UNDO_FIELDS[preview.kind].filter(f => !ACTIVITY_UNDO_EDITABLE[preview.kind].includes(f) && f !== "owner" && !(accessoryRetyping && f === "kind"));
    const details = key => accessoryCorrecting
      ? auAccRow(key === "before" ? preview.current : preview.restored, ACTIVITY_UNDO_ACCESSORY_QUANTITY_FIELDS, words, true)
      : preview.fields.map(field => el("p", {}, el("b", { text: words[field.field] + ": " }),
          el("span", { class: ["notes", "source", "link", "image_source"].includes(field.field) ? "activity-undo-note" : null,
            text: accessoryRetyping && field.field === "kind" ? auKindText(field[key]) : auText(field[key]) })));
    add(sheet.body, [
      auSub(acc ? "Review the recorded accessory details this Undo will restore. Saving creates one new audited change and retains the current photo and kit; the original change stays in Activity. A restored image-source URL is not checked against the current photo."
        : "Review the current row and the values this Undo will restore. " + AU_AUDIT),
      acc && preview.fields.some(f => f.field === "capacity") ? auSub("Recorded box capacity is in sleeved cards. Fit warnings may change; kit assignments stay as they are.") : null,
      identity.length ? auRowKv(preview.current, identity, { format: (f, r) => acc && f === "kind" ? auKindText(r.kind) : auText(r[f]) }) : null,
      auPanels([["Current", "before"], ["Restored by Undo", "after"]], ([title, key]) => auPanel(title, details(key),
        accessoryRetyping ? el("p", { text: "Recorded quantity: " + auKindCount(key === "before" ? preview.current : preview.restored) + "." }) : null))]);
    if (accessoryCounting || accessoryRetyping || accessoryCorrecting) {
      const row = preview.restored, zero = row.quantity === "0", count = auKindCount(row), kind = auKindText(row.kind);
      const spec = accessoryCounting ? { field: "confirm_stock", error: "Review and confirm the entire recorded accessory count before saving Undo.",
          warn: `Undo replaces this record's current quantity with ${count}. This is the whole recorded count, not an additional quantity. Sleeve shortages and box availability warnings may change; photos and kit assignments stay as they are.`,
          sub: zero ? "The zero-quantity reference record is kept. No owned items are added." : "Confirm only if this record should show the entire quantity you still physically own. Sleeves count individual sleeves, loose ones included. If the count differs, cancel and use Sleeves & boxes to record the actual quantity.",
          label: zero ? "I confirm this accessory record should show zero owned items." : `I confirm this record should show a total of ${count} still physically owned.` }
        : accessoryRetyping ? { field: "confirm_kind", error: "Review and confirm the accessory kind and whole recorded count before saving Undo.",
          warn: `Undo changes the recorded classification from ${auKindText(preview.current.kind)} to ${kind}. The number stays ${row.quantity}; review its units on both sides. Current photos and kit assignments stay as they are. Only an unused record can change kind here; references are checked again when you save.`,
          sub: zero ? "This remains a zero-quantity reference record. No owned items are added." : "Confirm the kind and whole count still match the accessories you own. Sleeves count individual sleeves, loose ones included; boxes and playmats count items. If either differs, cancel and use Sleeves & boxes to record the actual kind and quantity.",
          label: zero ? `I confirm this zero-quantity reference record should be classified as ${kind}.` : `I confirm this record describes all ${count} still physically owned as ${kind}.` }
        : { field: "confirm_record", error: "Review and confirm the whole recorded correction before saving Undo.",
          warn: "Undo restores this whole recorded correction together. Review both complete records, including kind and count. The restored quantity replaces this record's current total. Current photos, crop and kit assignments stay as they are. Only an unused record can be recovered here; references are checked again when you save.",
          sub: zero ? "The restored entry is a zero-quantity reference record. No owned items are added." : "Confirm the restored kind and entire count still match the accessories you own. Sleeves count individual sleeves, loose ones included; boxes and playmats count items. If any facts differ, cancel and use Sleeves & boxes to record the actual details.",
          label: zero ? `I confirm this zero-quantity reference record should be ${kind}.` : `I confirm the full restored count of ${count} is still physically owned as ${kind}.` };
      sheet.body.append(auWarn(spec.warn), auSub(spec.sub));
      form.checks.push({ field: spec.field, error: spec.error, label: spec.label });
    }
  }
  activityUndoMountForm(ctx, form);
}

// ------------------------------------------------------------ list refresh

/** A bounded refresh keeps the filter and loaded page depth; old rows stay until every read succeeds. */
async function activityUndoRefresh(ctx) {
  if (!activityUndoOwner(ctx) || ctx.refreshing || ctx.pending) return;
  const view = ctx.view, limit = Math.max(1, view.loadedPages || 1), pages = []; ctx.refreshing = true;
  clear(view.note).append(el("span", { class: "spinner spinner-small", "aria-hidden": "true" }), " Updating Activity…");
  try {
    let cursor = null;
    for (let i = 0; i < limit; i++) {
      const data = await api(activityPath(view.filter, cursor), { wakeHop: false, cache: "no-store" });
      if (!activityUndoOwner(ctx)) return;
      if (!data || !Array.isArray(data.changes) || !(data.next === null || auInt(data.next)) || typeof data.everything !== "boolean"
          || data.changes.some(c => !c || !auInt(c.id) || !Array.isArray(c.rows) || !Number.isFinite(new Date(c.at).getTime()))) throw new Error("The refreshed Activity could not be checked.");
      pages.push(data); cursor = data.next; if (cursor === null) break;
    }
    if (!activityUndoOwner(ctx)) return;
    if (document.querySelector("dialog[open]")) return activityUndoReloadNote(ctx);
    const oldRoot = view.days, oldPeople = view.peopleRow, oldEmpty = view.empty;
    const anchor = oldRoot.querySelector('[data-activity-id="' + ctx.id + '"]'), offset = anchor?.getBoundingClientRect().top;
    const active = document.activeElement, focusId = oldRoot.contains(active) ? active.closest(".activity-change")?.getAttribute("data-activity-id") : null;
    const kept = { days: view.days, peopleRow: view.peopleRow, people: view.people, cards: view.cards, lastDay: view.lastDay,
      lastList: view.lastList, shown: view.shown, empty: view.empty, next: view.next, everything: view.everything, loadedPages: view.loadedPages };
    try {
      Object.assign(view, { days: el("div", { class: "activity-days" }), peopleRow: el("nav", { class: "activity-filter", "aria-label": "Whose changes" }),
        people: new Map(), cards: Object.assign({}, ...pages.map(p => p.cards || {})), lastDay: null, lastList: null, shown: 0, empty: null, next: cursor, everything: pages[0].everything, loadedPages: pages.length });
      const changes = pages.flatMap(p => p.changes);
      if (new Set(changes.map(c => c.id)).size !== changes.length) throw new Error("Activity repeated a change.");
      activityAppend(view, changes); if (!view.shown) view.empty = activityEmpty(view);
    } catch (failure) { Object.assign(view, kept); throw failure; }
    ctx.refreshed = true; view.undoCtx = null; view.undoBusy = false; view.undoRefreshNeeded = false;
    oldRoot.replaceWith(view.days); oldPeople.replaceWith(view.peopleRow); oldEmpty?.remove();
    if (view.empty) view.days.parentNode.insertBefore(view.empty, view.older.parentNode);
    view.older.hidden = !view.next; clear(view.note).append("Activity is up to date.");
    const fresh = view.days.querySelector('[data-activity-id="' + ctx.id + '"]');
    if (fresh && offset !== undefined) window.scrollBy?.(0, fresh.getBoundingClientRect().top - offset); else if (!fresh) view.days.querySelector("h2")?.scrollIntoView?.({ block: "nearest" });
    const focus = focusId && view.days.querySelector('[data-activity-id="' + focusId + '"]');
    if (focus) focus.focus({ preventScroll: true }); else if (focusId && !fresh) { const h = view.days.querySelector("h2") || view.note; h.setAttribute("tabindex", "-1"); h.focus({ preventScroll: true }); }
  } catch (failure) { if (activityUndoOwner(ctx)) activityUndoReloadNote(ctx, failure.message); } finally { ctx.refreshing = false; }
}
function activityUndoReloadNote(ctx, message = "Reload Activity before reviewing another Undo.") {
  if (!activityUndoOwner(ctx)) return;
  const view = ctx.view; view.undoRefreshNeeded = true;
  clear(view.note).append(message, " ", el("button", { type: "button", class: "btn", text: "Reload Activity", onclick: e => { if (activityUndoOwner(ctx) && e.currentTarget.isConnected && view.note.contains(e.currentTarget)) activityUndoRefresh(ctx); } }));
}
function activityUndoAfterClose(ctx) {
  if (!activityUndoOwner(ctx) || ctx.pending || ctx.refreshed || ctx.refreshing) return;
  const entry = ctx.sheet.entry, stop = () => { window.removeEventListener("popstate", landed); window.removeEventListener("hashchange", stop); };
  const landed = () => { stop(); if (!activityUndoOwner(ctx) || entry && (history.state?.sheet === entry.token || history.state?.pos !== entry.pos - 1)) return; activityUndoReloadNote(ctx); activityUndoRefresh(ctx); };
  if (!entry || entry.fromHistory || history.state?.sheet !== entry.token) landed(); else { window.addEventListener("popstate", landed); window.addEventListener("hashchange", stop); }
}
