/* Session-only evidence for individual unresolved copies. Edition comparisons run
 * one at a time alongside ordinary recognition and only offer reviewed choices. */
"use strict";

const COL_SCAN_REVIEW_CHARS = 64 * 1024 * 1024; // 48 MiB of JPEGs encoded as base64.
const COL_SCAN_IMAGE_CHARS = 4 * Math.ceil(COL_SCAN_MAX / 3);
const COL_SCAN_BUSY_DELAYS = [350, 1000, 2500, 4000]; // allow another scanner's OCR or cold comparison to finish

/** Keep the camera copy and its request body fixed across retries, including any diagnostic capture reference. */
async function colScanReadRequest(body, {printing = false, retryBusy = false, signal, current, onRetry}) {
  const path = printing ? "/api/collection/scan/printings" : "/api/collection/scan";
  const multipart = !printing && colScanSupportsMultipart() && colScanIsBlob(body.photo) &&
    (!body.alternate_photo || colScanIsBlob(body.alternate_photo));
  let jsonBody = body;
  if (!multipart && (colScanIsBlob(body.photo) || colScanIsBlob(body.alternate_photo))) {
    jsonBody = {...body, ...(colScanIsBlob(body.photo) ? {photo: await colScanPhotoBase64(body.photo)} : {}),
      ...(colScanIsBlob(body.alternate_photo) ? {alternate_photo: await colScanPhotoBase64(body.alternate_photo)} : {})};
  }
  let busyRetries = 0, retriedConnection = false;
  for (let attempt = 1; ; attempt++) {
    if (signal.aborted || !current()) throw Error("This scan is no longer open.");
    let delay;
    try {
      return await apiWrite(path, multipart ? colScanMultipartBody(body) : jsonBody, "POST", {signal});
    } catch (error) {
      if (!retryBusy || signal.aborted || !current()) throw error;
      if (error.status === 429 && busyRetries < COL_SCAN_BUSY_DELAYS.length) {
        delay = COL_SCAN_BUSY_DELAYS[busyRetries++];
      } else if (!retriedConnection && [0, 408, 502, 503, 504, 522, 524].includes(error.status)) {
        retriedConnection = true;
        delay = 1000;
      } else throw error;
      onRetry?.({status: error.status, attempt: attempt + 1, delayMs: delay});
    }
    await new Promise(resolve => {
      const done = () => {
        clearTimeout(timer);
        signal.removeEventListener("abort", done);
        resolve();
      };
      const timer = setTimeout(done, delay);
      signal.addEventListener("abort", done, {once: true});
    });
  }
}

function colScanCanHoldPhoto(ctx, outstanding = 0, reservedPhotoBytes = outstanding * COL_SCAN_IMAGE_CHARS) {
  const frames = ctx.reviewPhotos;
  if ((frames?.size || 0) + outstanding >= COL_SCAN_UNSURE_MAX) return false;
  let size = reservedPhotoBytes + COL_SCAN_IMAGE_CHARS;
  for (const frame of frames?.values() || []) size += colScanPhotoChars(frame.photo);
  return size <= COL_SCAN_REVIEW_CHARS;
}

function colScanPhotoRoomHint(ctx, outstanding, reservedPhotoBytes) {
  if (ctx.unsure.length >= COL_SCAN_UNSURE_MAX)
    return `Check these holds ${COL_SCAN_UNSURE_MAX} photos. Resolve or discard one before taking another photo.`;
  if (colScanCanHoldPhoto(ctx, outstanding, reservedPhotoBytes)) return "";
  // The camera already explains when it is waiting for in-flight reads. Their final pictures may need no room.
  if (outstanding && colScanCanHoldPhoto(ctx)) return "";
  if (ctx.nameOnly && [...(ctx.reviewPhotos?.keys() || [])].some(entry => entry.card))
    return "Choose Keep counted names and continue to release their optional printing photos.";
  return "Review a captured card to free photo space, then continue scanning.";
}

/** A deck needs names. Release optional checks together while keeping all required identifications and observed editions. */
function colScanUpdateKeepNames(ctx) {
  if (!ctx.nameOnly || !ctx.feedback) return;
  const optional = ctx.pending.some(card => ctx.retryCopies?.get(card)?.length);
  if (!optional) { ctx.keepNames?.remove(); return; }
  const live = ctx.live?.active, grid = ctx.grid?.active;
  const button = ctx.keepNames ||= el("button", {type: "button", class: "btn",
    text: "Keep counted names and continue", title: "Finish all optional printing checks and release their photos.",
    onclick: event => {
      const control = event.currentTarget;
      if (!colScanControlHere(ctx, control, ctx.live?.active || ctx.grid?.running) || ctx.retryOpening || ctx.cameraReview) return;
      const focused = document.activeElement === control;
      const copies = ctx.pending.flatMap(card => ctx.retryCopies?.get(card) || []);
      if (copies.some(entry => entry.card === ctx.last)) { ctx.last = null; clear(ctx.result); }
      for (const entry of copies) colScanForgetCopy(ctx, entry);
      drawScanPending(ctx); drawScanUnsure(ctx);
      colScanSay(ctx, "info", `Kept the counted names and identified printings for ${plural(copies.length, "copy", "copies")}.`);
      ctx.grid?.continueAfterReview();
      if (focused) {
        const next = ctx.live?.active ? ctx.live.element.querySelector(".col-scan-camera-controls button:not([disabled]):not([hidden])")
          : ctx.grid?.active ? ctx.grid.actions.querySelector("button:not([disabled]):not([hidden])") : ctx.input;
        (next || ctx.checks).focus({preventScroll: true});
      }
    }});
  button.disabled = Boolean(ctx.picking || ctx.cameraReview || ctx.retryOpening || (ctx.busy && !live && !ctx.grid?.running));
  // A stalled camera shows the way forward beside the guide. Keep its regular view clear while space remains.
  const host = grid ? ctx.grid.actions : live && !colScanCanHoldPhoto(ctx) ? ctx.feedback.corrections : ctx.feedback.element;
  if (button.parentNode !== host) host.append(button);
}

function colScanCanReplacePhoto(ctx, entry, photo) {
  const photos = ctx.reviewPhotos;
  if (!photos?.has(entry) && photos?.size >= COL_SCAN_UNSURE_MAX) return false;
  let size = colScanPhotoChars(photo);
  for (const [other, frame] of photos || []) if (other !== entry) size += colScanPhotoChars(frame.photo);
  return size <= COL_SCAN_REVIEW_CHARS;
}

/** Finish audit temporarily detaches the capture workspace while the collector reviews the count. */
function colScanComparisonPanels(ctx) {
  return (ctx.auditReview ? ctx.workspace : ctx.sheet.body).querySelectorAll(".col-scan-compare-photo");
}

function colScanClearPhoto(ctx, entry) {
  if (entry === null) return;
  const photos = ctx.reviewPhotos;
  if (!photos) return;
  const release = (key, frame) => {
    photos.delete(key);
    frame.request?.abort();
    frame.photo = "";
    frame.observer?.disconnect();
    if (frame.thumbUrl?.startsWith("blob:")) URL.revokeObjectURL(frame.thumbUrl);
    if (frame.fullUrl) URL.revokeObjectURL(frame.fullUrl);
    frame.preview?.querySelector("img")?.removeAttribute("src");
    frame.preview?.remove();
    for (const panel of colScanComparisonPanels(ctx)) {
      if (panel.scanPhoto !== frame) continue;
      const parent = panel.parentNode;
      panel.releaseUnmarkedChoices?.();
      panel.remove();
      for (const sibling of parent.children) sibling.updateRankedDuplicates?.();
    }
  };
  if (entry === undefined) {
    for (const [key, frame] of photos) release(key, frame);
  } else if (photos.has(entry)) release(entry, photos.get(entry));
}

function colScanHoldPhoto(ctx, entry, photo, corners, previous = null) {
  const old = ctx.reviewPhotos?.get(previous);
  if (!photo && old) { photo = old.photo; corners = old.corners; }
  if (previous) colScanClearPhoto(ctx, previous);
  if (!entry || !photo || !colScanVisible(ctx)) return;
  colScanClearPhoto(ctx, entry);
  (ctx.reviewPhotos ||= new Map()).set(entry, {photo, corners});
}

function colScanPhotoBlob(photo) {
  if (colScanIsBlob(photo)) return photo;
  if (typeof Uint8Array.fromBase64 === "function") return new Blob([Uint8Array.fromBase64(photo)], {type: "image/jpeg"});
  const raw = atob(photo), bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Blob([bytes], {type: "image/jpeg"});
}

/** Decode only a visible row, keeping a small thumbnail between redraws. */
async function colScanLoadThumbnail(frame, image) {
  let bitmap, canvas;
  try {
    bitmap = await createImageBitmap(colScanPhotoBlob(frame.photo));
    if (!frame.photo) return;
    canvas = colScanCanvas(bitmap.width, bitmap.height, 176);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await colScanJpeg(canvas);
    if (frame.photo) frame.thumbUrl = URL.createObjectURL(blob);
  } catch (_) {
    if (frame.photo) frame.thumbUrl = colScanIsBlob(frame.photo) ? URL.createObjectURL(frame.photo)
      : "data:image/jpeg;base64," + frame.photo;
  } finally {
    bitmap?.close();
    if (canvas) canvas.width = canvas.height = 1;
  }
  if (frame.photo && !frame.preview.open) image.setAttribute("src", frame.thumbUrl);
}

function colScanPhotoPreview(ctx, entry, focused = false) {
  const frame = ctx.reviewPhotos?.get(entry);
  if (!frame) return null;
  if (frame.preview) {
    // The single-card panel borrows this same node from the list until it closes.
    if (!focused && ctx.cameraReview?.panel?.contains(frame.preview)) return null;
    return frame.preview;
  }
  const label = entry.source || "Photo " + entry.id;
  const image = el("img", {alt: "Captured image of " + label, loading: "lazy", decoding: "async"});
  const caption = el("span", {text: "View captured photo"});
  const preview = frame.preview = el("details", {class: "col-scan-source-photo"}, el("summary", {}, image, caption));
  if (typeof IntersectionObserver !== "function") {
    image.setAttribute("src", colScanIsBlob(frame.photo)
      ? (frame.thumbUrl ||= URL.createObjectURL(frame.photo)) : "data:image/jpeg;base64," + frame.photo);
    return preview;
  }
  frame.observer = new IntersectionObserver(entries => {
    if (!frame.photo || !frame.observer || !entries.some(hit => hit.isIntersecting)) return;
    frame.observer.disconnect();
    frame.observer = null;
    // The input is already bounded by the scanner's 3000px cap. Decode only
    // one full input at a time, even when scrolling many new rows into view.
    ctx.thumbnailWork = (ctx.thumbnailWork || Promise.resolve()).then(() => {
      if (frame.photo) return colScanLoadThumbnail(frame, image);
    });
  });
  frame.observer.observe(preview);
  preview.addEventListener("toggle", () => {
    if (!frame.photo) return;
    caption.textContent = preview.open ? "Reduce captured photo" : "View captured photo";
    if (preview.open) {
      frame.fullUrl ||= URL.createObjectURL(colScanPhotoBlob(frame.photo));
      image.setAttribute("src", frame.fullUrl);
    } else {
      if (frame.thumbUrl) image.setAttribute("src", frame.thumbUrl);
      else image.removeAttribute("src");
      if (frame.fullUrl) URL.revokeObjectURL(frame.fullUrl);
      frame.fullUrl = null;
    }
  });
  return preview;
}

/** Show both the printing and physical finish when a visual candidate is chosen. */
function colScanVisualFinishes(printings) {
  return printings.flatMap(p => (p.finishes || []).filter(f => Object.hasOwn(COL_FINISH_WORDS, f))
    .map(finish => ({...p, finish, explicitFinish: true})));
}

function colScanComparisonEvidence(p) {
  const footer = p.footer_match ? "Collector text matches" :
    p.footer_part === "set" ? "Set code matches" : p.footer_part === "number" ? "Collector number matches" : "";
  const cues = p.set_model_cues || [];
  const catalogue = p.catalogue_cues || [];
  const conflicting = p.conflicting_set_cues || [];
  return [footer, cues.includes("code") && "Set lettering looks similar",
    cues.includes("symbol") && "Expansion symbol looks similar",
    cues.includes("reprint") && "Same artwork · check for a reprint mark",
    catalogue.includes("code") && "Lettering resembles this set’s catalogue code",
    catalogue.includes("symbol") && "Symbol resembles this set’s catalogue icon",
    conflicting.includes("code") && "The lettering suggests this edition. The symbol suggests another.",
    conflicting.includes("symbol") && "The symbol suggests this edition. The lettering suggests another.",
    p.image_match && "Printing details look similar"].filter(Boolean).join(" · ");
}

function colScanEditionLabel(p) {
  const code = p.set.toUpperCase(), printing = code + " " + p.collector_number;
  return p.set_name && p.set_name.toUpperCase() !== code ? p.set_name + " · " + printing : printing;
}

function colScanUnmarkedRows(rows) {
  return Array.isArray(rows) ? rows.filter(p => (p?.canonical_name || p?.name) && p.set && p.collector_number &&
    Array.isArray(p.finishes) && p.finishes.some(f => Object.hasOwn(COL_FINISH_WORDS, f))) : [];
}

function colScanUnmarkedButtons(printings, select) {
  return el("div", {class: "col-scan-unmarked-actions"}, colScanVisualFinishes(printings).map(choice => {
    const code = choice.set.toUpperCase(), finish = COL_FINISH_WORDS[choice.finish];
    return el("button", {type: "button", class: "btn col-scan-pick col-scan-unmarked-pick",
      "aria-label": "Choose " + colScanEditionLabel(choice) + " · " + finish,
      onclick: event => select(choice, event.currentTarget)},
    colScanCandidateImage(choice), el("span", {}, el("strong", {text: "Choose " + (choice.set_name || code)}),
      el("small", {text: code + " " + choice.collector_number + " · " + finish})));
  }));
}

function colScanCompareChoices(ctx, entry, name, printings = []) {
  return colScanComparePhoto(ctx, entry, name, (hits, unmarked) => {
    const apply = colScanSelect(ctx, false, hits, entry);
    const select = (choice, control) => apply({...choice, language: choice.language || entry?.language || ""}, control);
    if (unmarked) return colScanUnmarkedButtons(hits, select);
    return el("div", {}, hits.map(p => {
      const edition = colScanEditionLabel(p);
      const finishes = colScanVisualFinishes([p]).map(choice => el("button", {
        type: "button", class: "btn btn-quiet col-scan-pick", onclick: event => select(choice, event.currentTarget)
      }, el("span", {class: "sr-only", text: edition + " "}), COL_FINISH_WORDS[choice.finish]));
      return el("div", {class: "col-scan-photo-edition"}, colScanCandidateImage(p), el("div", {},
        el("strong", {text: edition}),
        el("div", {class: "sub", text: colScanComparisonEvidence(p)}), el("div", {class: "actions"}, finishes)));
    }));
  }, printings);
}

/** Only editions actually printed for this name are offered, with an explicit choice even for one. */
function colScanUnmarkedChoices(name, choices) {
  const heading = el("summary", {});
  const hint = el("p", {class: "sub"});
  const list = el("div", {class: "col-scan-unmarked-actions"});
  const family = el("details", {class: "col-scan-unmarked", hidden: true}, heading, hint, list);
  let lastRows, lastState;
  family.updateChoices = (rows, state) => {
    if (rows === lastRows && state === lastState) return;
    const confirmed = state === "unmarked";
    if (confirmed && state !== lastState) family.open = true;
    else if (!confirmed && lastState === "unmarked") family.open = false;
    heading.textContent = confirmed ? "Editions without a set symbol" : "No set symbol on this card?";
    const sets = new Map();
    for (const row of colScanUnmarkedRows(rows)) {
      if ((row.canonical_name || row.name) !== name) continue;
      if (!sets.has(row.set)) sets.set(row.set, []);
      sets.get(row.set).push(row);
    }
    const clue = sets.has("lea") && sets.has("leb") ? "Alpha has more rounded corners than Beta." +
      (sets.has("2ed") ? " Unlimited has a white border." : "") :
      "Compare the border, corners and copyright line, then choose the edition and finish.";
    hint.textContent = (confirmed ? "The type line appears unmarked. " : state === "uncertain" ?
      "The symbol could not be read in the photo. Use these choices if the physical card has no symbol. " : "") + clue;
    lastState = state;
    if (rows === lastRows) return;
    lastRows = rows;
    family.hidden = !sets.size;
    clear(list);
    for (const variants of sets.values()) {
      if (variants.length === 1) list.append(choices(variants, true));
      else list.append(otherScanPrintings(() => choices(variants, true),
        [variants[0].set_name || variants[0].set.toUpperCase(), plural(variants.length, "printing", "printings")].join(" · ")));
    }
  };
  return family;
}

function colScanQueueComparison(ctx, entry, name, again = false) {
  const frame = ctx.reviewPhotos?.get(entry);
  if (!ctx.printingReview || !frame || !name || entry.needsFinish || entry.printing) return;
  if (frame.name === name && (!again || frame.queued || frame.request)) return;
  if (frame.name !== name) {
    frame.request?.abort();
    frame.answer = null;
  }
  frame.name = name;
  frame.retryBusy = !again;
  frame.queued = true;
  frame.error = "";
  colScanRefreshComparison(ctx, frame);
  colScanRunComparisons(ctx);
}

function colScanRefreshComparison(ctx, frame) {
  for (const panel of colScanComparisonPanels(ctx))
    if (panel.scanPhoto === frame) panel.refreshComparison();
}

/** Suppress a catalogue button only when its printing and finish can be picked
 * in the adjacent photo results. Opening the full catalogue still shows every choice. */
function colScanHideRankedDuplicates(ctx, group, entry, options) {
  group.updateRankedDuplicates = () => {
    const panel = [...(group.parentNode?.children || [])].find(node => node.comparisonEntry === entry);
    const hits = panel?.rankedPrintings || [];
    const buttons = [...group.children];
    options.forEach((p, i) => {
      const finish = !p.explicitFinish && p.finishes?.includes(ctx.defaults.finish) ? ctx.defaults.finish : p.finish || "nonfoil";
      buttons[i].hidden = hits.some(hit => hit.set === p.set && hit.collector_number === p.collector_number &&
        hit.finishes.includes(finish));
    });
    group.hidden = buttons.length > 0 && buttons.every(button => button.hidden);
  };
  // The group and its comparison panel share a parent only after this render completes.
  Promise.resolve().then(group.updateRankedDuplicates);
}

async function colScanRunComparisons(ctx) {
  const worker = ctx.cameraSession || ctx;
  if (worker.comparing) return;
  worker.comparing = true;
  try {
    while (colScanHere(ctx) && location.hash === ctx.route && !document.hidden) {
      const next = [...(ctx.reviewPhotos || [])].find(([, frame]) => frame.queued);
      if (!next) return;
      const [entry, frame] = next, name = frame.name;
      const request = new AbortController();
      // An accepted comparison belongs to this retained photo, even while another target is open.
      // Only the active batch starts the next queued photo.
      const current = () => !request.signal.aborted && frame.name === name && ctx.reviewPhotos?.get(entry) === frame &&
        !ctx.sheet.closed && (ctx.cameraSession ? ctx.cameraSession.permitted(ctx) : ctx.current()) &&
        location.hash === ctx.route && !document.hidden && colScanRetryExists(ctx, entry);
      frame.request = request;
      frame.queued = false;
      colScanRefreshComparison(ctx, frame);
      try {
        const photo = await colScanPhotoBase64(frame.photo);
        if (!current()) continue;
        const answer = await colScanReadRequest({space: ctx.space, name, photo,
          ...(ctx.audit ? {audit: true} : {}), ...(frame.corners ? {corners: frame.corners} : {})},
        {printing: true, retryBusy: frame.retryBusy, signal: request.signal, current});
        if (!current()) continue;
        if (answer?.ok !== true || answer.space !== ctx.space || answer.name !== name || !Array.isArray(answer.proposals)
            || answer.proposals.some(p => (p?.canonical_name || p?.name) !== name || !p.set || !p.collector_number ||
              !Array.isArray(p.finishes) || !p.finishes.some(f => Object.hasOwn(COL_FINISH_WORDS, f)))) {
          throw Error("The printing comparison could not be confirmed.");
        }
        frame.answer = answer;
      } catch (error) {
        if (current()) frame.error = error.message || "The comparison failed. Choose the printing manually.";
      } finally {
        frame.request = null;
        if (current()) colScanRefreshComparison(ctx, frame);
      }
    }
  } finally {
    worker.comparing = false;
    const active = ctx.cameraSession?.active;
    if (active?.printingReview && active !== ctx) colScanRunComparisons(active);
  }
}

/** Every view of this copy shows the same ranked candidates. Choosing one records the copy. */
function colScanComparePhoto(ctx, entry, name, choices, printings = []) {
  if (!name || entry?.needsFinish || entry?.printing) return null;
  const manual = entry?.unmarkedChoices?.filter(p => (p.canonical_name || p.name) === name) || [];
  const candidates = manual.length ? manual : printings.filter(p => p.unmarked_candidate);
  const family = colScanUnmarkedChoices(name, choices);
  const initialState = manual.length ? entry.symbolState : undefined;
  family.updateChoices(candidates, initialState);
  const frame = ctx.reviewPhotos?.get(entry);
  if (!ctx.printingReview || !frame) return family.hidden ? null : family;
  const results = el("div", {});
  const status = el("p", {class: "sub", role: "status"});
  const button = el("button", {type: "button", class: "btn", text: "Compare printings with photo", onclick: () => {
    if (colScanControlHere(ctx, button) && colScanVisible(ctx) && ctx.reviewPhotos?.get(entry) === frame &&
        colScanRetryExists(ctx, entry)) colScanQueueComparison(ctx, entry, name, true);
  }});
  const panel = el("div", {class: "col-scan-compare-photo"}, status, results, button);
  panel.scanPhoto = frame;
  panel.comparisonEntry = entry;
  panel.releaseUnmarkedChoices = () => {
    family.updateChoices(candidates, initialState);
    if (!family.hidden) panel.parentNode.insertBefore(family, panel);
  };
  panel.refreshComparison = () => {
    const same = name === frame.name, answer = same && frame.answer;
    button.disabled = Boolean(same && (frame.request || frame.queued));
    button.hidden = Boolean(answer?.proposals?.length && !answer.more_references && !answer.references_unavailable && !frame.error);
    button.textContent = answer?.references_unavailable ? "Retry missing printing references" :
      answer?.more_references ? "Compare more printing references" : "Compare printings with photo";
    status.textContent = button.disabled ? (frame.queued ? "Printing comparison queued." : "Comparing the set symbol and collector details…")
      : (same && frame.error) || answer?.message || "";
    clear(results);
    panel.rankedPrintings = answer?.proposals || [];
    // A new comparison can rule out the initial title-only candidates using the artwork.
    const unmarked = Array.isArray(answer?.unmarked_choices) ? answer.unmarked_choices : answer?.symbol_state ? [] : candidates;
    const state = answer?.symbol_state || initialState;
    family.updateChoices(unmarked, state);
    if (family.hidden) family.remove();
    else if (family.parentNode !== panel) panel.insertBefore(family, results);
    const hits = state === "unmarked" && !family.hidden
      ? panel.rankedPrintings.filter(p => !unmarked.some(row => row?.set === p.set && row.collector_number === p.collector_number))
      : panel.rankedPrintings;
    if (hits.length) results.append(choices(hits.slice(0, COL_SCAN_VISIBLE_EDITIONS)));
    const remaining = hits.length - COL_SCAN_VISIBLE_EDITIONS;
    if (remaining > 0) results.append(otherScanPrintings(() => choices(hits.slice(COL_SCAN_VISIBLE_EDITIONS)),
      `Show ${plural(remaining, "more photo match", "more photo matches")}`));
    for (const sibling of panel.parentNode?.children || []) sibling.updateRankedDuplicates?.();
  };
  panel.refreshComparison();
  return panel;
}
