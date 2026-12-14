/* Accessory sheet dialogs and local device photos.
 * The add/edit sheet keeps its draft until an explicit atomic row-and-picture Save. */
"use strict";

const accessorySheets = new Set();
const accessoryDialogs = new Set();
const ACC_PHOTO_MAX = 4 * 1024 * 1024;
const ACC_PHOTO_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

function closeAccessorySheets() {
  for (const ctx of [...accessorySheets]) accDisposeSheet(ctx);
  for (const sheet of [...accessoryDialogs]) sheet.close();
}

/** Track the picker, its Add/Edit child, details and confirmation dialogs together. */
function openAccessoryDialog(title, options = {}) {
  if (title && typeof title === "object") { options = title; title = options.title || ""; }
  const sheet = openSheet(title, { ...options, onClose: result => {
    accessoryDialogs.delete(sheet);
    if (options.onClose) options.onClose(result);
  } });
  sheet.accessoryProfile = state.profile?.id;
  sheet.accessoryToken = routeToken;
  const close = sheet.close.bind(sheet);
  sheet.close = result => { sheet.accessoryClosing = true; close(result); };
  accessoryDialogs.add(sheet);
  return sheet;
}

function accDialogHere(sheet) {
  return !sheet.closed && !sheet.accessoryClosing && sheet.dialog.isConnected
    && sheet.accessoryProfile === state.profile?.id && sheet.accessoryToken === routeToken;
}

function askAccessoryChoice(title, paragraphs, choices) {
  return new Promise(resolve => {
    const sheet = openAccessoryDialog(title, { onClose: result => resolve(result == null ? null : result) });
    sheet.body.append(...paragraphs.map(text => el("p", { text })));
    sheetActions(sheet, choices.map(choice => ({ ...choice, onclick: () => {
      if (accDialogHere(sheet)) sheet.close(choice.value);
    } })));
    sheet.foot.querySelector(".btn-primary")?.focus();
  });
}

function accSheetHere(ctx) {
  return !ctx.cancelled && accDialogHere(ctx.sheet)
    && ctx.profile === state.profile?.id && ctx.token === routeToken && mayDo("accessories");
}

function accDisposeSheet(ctx) {
  if (!ctx || ctx.cancelled) return;
  ctx.cancelled = true;
  ctx.photoSeq = (ctx.photoSeq || 0) + 1;
  const reader = ctx.photoReader;
  ctx.photoReader = null;
  if (reader) { try { reader.abort(); } catch (_) {} }
  ctx.pic = null;
  if (ctx.photoInput) ctx.photoInput.value = "";
  accessorySheets.delete(ctx);
}

function accPhotoControls(ctx) {
  const input = ctx.photoInput = el("input", { type: "file", class: "acc-sheet-mutate",
    accept: "image/jpeg,image/png,image/webp", "aria-label": "Photo from this device",
    onchange: event => accReadPhoto(ctx, event.currentTarget.files?.[0]) });
  return el("label", { class: "field" }, el("span", { text: "Photo from this device" }), input,
    el("small", { class: "field-hint", text: "Choose from photos or your camera. JPG, PNG or WebP, up to 4 MiB. Saved when you choose Save." }));
}

/** A device photo stays in this sheet until Save; no filename, path or photo goes to a server here. */
async function accReadPhoto(ctx, file) {
  if (!accSheetHere(ctx) || ctx.busy || !file) return;
  const extension = String(file.name || "").split(".").at(-1).toLowerCase();
  const inferred = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp" }[extension];
  const type = String(file.type || inferred || "").toLowerCase();
  const problem = !Number.isFinite(file.size) || file.size <= 0 ? "Choose a picture that isn't empty."
    : file.size > ACC_PHOTO_MAX ? "That photo is larger than 4 MiB. Choose a smaller JPG, PNG or WebP picture."
      : !ACC_PHOTO_TYPES.has(type) ? "Choose a JPG, PNG or WebP picture." : null;
  if (problem) {
    ctx.photoInput.value = "";
    clear(ctx.message).append(el("p", { class: "form-error", role: "alert", text: problem }));
    return;
  }
  const sequence = ctx.photoSeq = (ctx.photoSeq || 0) + 1;
  accSheetBusy(ctx, true);
  clear(ctx.message).append(loadingBox("Reading the photo on this device…"));
  let reader;
  try {
    const result = await new Promise((resolve, reject) => {
      reader = ctx.photoReader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("The photo couldn't be read. Choose it again or try another picture."));
      reader.onabort = () => reject(new Error("Reading the photo was cancelled."));
      reader.readAsDataURL(file);
    });
    if (!accSheetHere(ctx) || sequence !== ctx.photoSeq) return;
    const match = typeof result === "string" && /^data:[^,]*;base64,([A-Za-z0-9+/]+={0,2})$/.exec(result);
    if (!match || match[1].length > Math.ceil(ACC_PHOTO_MAX / 3) * 4) {
      throw new Error("The photo couldn't be read as a picture of at most 4 MiB. Choose it again or try another picture.");
    }
    ctx.pic = { mode: "upload", crop: "", upload: match[1], preview_url: `data:${type};base64,${match[1]}` };
    ctx.touched.add("crop");
    clear(ctx.message).append(el("p", { text: "Photo chosen. Choose Save to keep it." }));
  } catch (error) {
    if (accSheetHere(ctx) && sequence === ctx.photoSeq) {
      clear(ctx.message).append(el("p", { class: "form-error", role: "alert", text: error.message }));
    }
  } finally {
    if (ctx.photoReader === reader) ctx.photoReader = null;
    if (sequence === ctx.photoSeq) ctx.photoInput.value = "";
    if (accSheetHere(ctx) && sequence === ctx.photoSeq) { accSheetBusy(ctx, false); drawPicture(ctx); }
  }
}

function drawPicture(ctx) {
  if (!accSheetHere(ctx)) return;
  const pic = ctx.pic;
  const row = ctx.row;
  clear(ctx.picture);
  const action = (text, onclick) => el("button", { type: "button", class: "btn btn-quiet acc-sheet-mutate", text,
    onclick: () => { if (accSheetHere(ctx) && !ctx.busy) onclick(); } });
  if (pic.mode === "upload") {
    ctx.picture.append(el("figure", { class: "acc-preview" },
      accessoryThumb({ image_url: pic.preview_url, label: "" }, null, { localPreview: true }),
      el("figcaption", { class: "sub", text: "The photo chosen on this device" })),
    el("div", { class: "acc-picture-actions" },
      action("Use a different picture", () => {
        ctx.pic = accKeptPicture(row);
        drawPicture(ctx);
        ctx.photoInput?.focus();
      }),
      action("Save without a picture", () => { ctx.pic = accKeptPicture(null); drawPicture(ctx); saveFromSheet(ctx); })));
  } else if (pic.mode === "keep") {
    ctx.picture.append(el("figure", { class: "acc-preview" },
      accessoryThumb({ ...row, image_url: accWithCrop(row.image_url, pic.crop) }, null),
      add(el("figcaption", { class: "sub" }, "The picture saved now"),
        [accLink(row) ? [" · ", accLink(row)] : null])),
    el("div", { class: "acc-picture-actions" },
      action("Replace picture", () => {
        ctx.message.textContent = "Choose a photo from this device above.";
        ctx.photoInput?.focus();
      }),
      action("Remove picture", () => { ctx.pic = accKeptPicture(null); drawPicture(ctx); })));
  } else {
    add(ctx.picture, [el("p", { class: "sub acc-no-picture", text: "Choose a photo from this device, or save without a picture." }),
      row && row.image_url ? action("Keep the saved picture", () => { ctx.pic = accKeptPicture(row); drawPicture(ctx); }) : null]);
  }
  accSheetBusy(ctx, ctx.busy);
}

function accSheetBusy(ctx, busy) {
  ctx.busy = busy;
  ctx.form.setAttribute("aria-busy", String(busy));
  for (const control of ctx.form.querySelectorAll(".acc-sheet-mutate")) control.disabled = busy;
  for (const button of ctx.sheet.foot.querySelectorAll("button")) button.disabled = busy || button.dataset.blocked === "true";
}
