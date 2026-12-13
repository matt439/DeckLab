/* Retry one physical audit copy. Only observed text and the counted row stay in the open sheet. */
"use strict";

/** Only the most recent physical presentation owns the camera's Undo button. Results may arrive later. */
function colScanRememberCapture(ctx, source) {
  ctx.lastCapture = ctx.captures.get(source) || colScanAcceptCapture(ctx, source);
}

function colScanBindCapture(ctx, source, card, printing) {
  const capture = ctx.captures?.get(source);
  if (capture) {
    if (capture.state === "discarded") return;
    capture.state = card ? "counted" : "needs-check";
  }
  if (ctx.nameOnly && source && card) {
    ctx.deckCaptures ||= new WeakMap();
    const captures = ctx.deckCaptures.get(card) || new Map();
    captures.set(source, printing || null);
    ctx.deckCaptures.set(card, captures);
  } else if (source && card) {
    ctx.printingCaptures ||= new WeakMap();
    const sources = ctx.printingCaptures.get(card) || new Set();
    sources.add(source);
    ctx.printingCaptures.set(card, sources);
    printing = colScanCopyPrinting(card);
  }
  if (source && ctx.finishCapture?.source === source) {
    if (card && printing?.finish) {
      ctx.finishCapture.card = card;
      ctx.finishCapture.printing = colScanCopyPrinting(printing);
    } else ctx.finishCapture = null;
  }
  if (ctx.lastCapture && ctx.lastCapture.source === source) {
    ctx.lastCapture.card = card;
    ctx.lastCapture.printing = printing || null;
  }
}

function colScanUndoCardName(ctx, capture) {
  if (capture.card) return capture.card.name;
  const entry = ctx.unsure.find(e => e.source === capture.source);
  return entry?.footer?.name || "";
}

function colScanDropUnresolved(ctx, entry) {
  ctx.unsure.splice(ctx.unsure.indexOf(entry), 1);
  colScanClearPhoto(ctx, entry);
  if (ctx.currentUnsure === entry) { ctx.currentUnsure = null; clear(ctx.result); }
  if (ctx.resolving === entry) {
    ctx.seq++; ctx.lookingUpName = false; ctx.resolving = null;
    ctx.name.value = "";
  }
  if (ctx.latestRetry === entry) colScanShowLiveRetry(ctx, null);
}

function colScanUndoCapture(ctx, capture) {
  if (!capture || ctx.lastCapture !== capture || !colScanVisible(ctx) || ctx.sheet.body.hidden ||
      ctx.picking || ctx.retryOpening || ctx.cameraReview?.panel) return false;
  const {source, card, printing} = capture;
  const waiting = ctx.unsure.find(e => e.source === source);
  const counted = card && ctx.pending.includes(card);
  const withdrawn = ctx.live?.withdraw?.(source);
  if (!waiting && !counted && !withdrawn) return false;
  colScanDiscardCapture(ctx, source);
  ctx.live?.debug?.review(source, "undone", card, printing);
  ctx.firstLiveChecks?.delete(source);
  ctx.lastCapture = null;
  if (waiting) colScanDropUnresolved(ctx, waiting);
  if (counted) {
    if (ctx.last === card) { ctx.last = null; clear(ctx.result); }
    takeScanCard(ctx, card, printing, source);
  }
  drawScanUnsure(ctx); drawScanFoot(ctx);
  return true;
}

function colScanFooterEvidence(answer, knownName) {
  const read = answer.read;
  const verified = deckScanPrintingSuggestion(read, answer.proposals || []);
  const name = knownName || verified?.name || (read?.name_exact && read.name) || colScanStampedName(answer);
  if (!name) return null;
  const evidence = {name};
  if (read?.numbers?.length === 1) evidence.number = read.numbers[0];
  if (read?.sets?.length === 1) evidence.set = read.sets[0];
  const finish = colScanMarkedFinish(read);
  if (finish) {
    evidence[finish] = true;
    if (read.finish_confirmed === true) evidence.finish_confirmed = true;
  }
  if (read?.language) evidence.language = read.language;
  return evidence;
}

function colScanTrackCopy(ctx, card, printing, source, evidence, choices = []) {
  if (!ctx.reads || printing?.finish) return null;
  // The pending count groups by name. Remember the observation for each physical copy separately.
  ctx.retryCopies ||= new WeakMap();
  const copies = ctx.retryCopies.get(card) || [];
  const capture = ctx.captures.get(source) || colScanAcceptCapture(ctx, source || `Scan ${ctx.nextPhoto + 1}`);
  capture.state = "counted";
  const entry = {id: capture.id, capture, card, printing, source: capture.source, footer: {...evidence, name: card.name},
    choices: choices.filter(p => p.set).slice(0, COL_SCAN_CHOICES).map(colScanProposal)};
  if (!source) colScanBindCapture(ctx, entry.source, card, printing);
  copies.push(entry);
  ctx.retryCopies.set(card, copies);
  return entry;
}

function colScanForgetCopy(ctx, entry) {
  if (!entry) return;
  colScanClearPhoto(ctx, entry);
  const copies = ctx.retryCopies?.get(entry.card);
  const index = copies?.indexOf(entry) ?? -1;
  if (index >= 0) copies.splice(index, 1);
  if (ctx.latestRetry === entry) colScanShowLiveRetry(ctx, null);
}

function colScanRetryExists(ctx, entry) {
  return entry && (entry.card ? ctx.pending.includes(entry.card) && ctx.retryCopies?.get(entry.card)?.includes(entry)
    : ctx.unsure.includes(entry));
}

/** Each parked capture still needs a slot in case recognition cannot identify it. */
function colScanCanReopenCheck(ctx) {
  const waiting = ctx.live?.waiting?.(ctx.lastLiveSettled) || 0;
  return ctx.unsure.length + waiting < COL_SCAN_UNSURE_MAX;
}

function colScanRetryLabel(entry) {
  return [entry.source || `Photo ${entry.id}`, entry.footer?.name].filter(Boolean).join(" · ");
}

function colScanCloseupLabel(entry) {
  if (!entry?.footer || entry.printing || entry.needsFinish || (entry.footer.set && entry.footer.number)) return "";
  return entry.footer.set && !entry.footer.number ? "Read number close-up" : "Read set close-up";
}

/** A fresh whole-card view can read an obscured collector panel while independently checking the title. */
function colScanTiltField(ctx, entry) {
  const footer = entry?.footer;
  if (ctx.nameOnly || !footer?.name || entry.card || entry.needsFinish || entry.frameConflict ||
      entry.collectorConflict || entry.stampCheck || entry.symbolState === "unmarked" ||
      (footer.set && footer.number)) return "";
  return footer.set ? "collector number" : footer.number ? "set code" : "set code and collector number";
}

function colScanRetryControls(ctx, entry) {
  if (!ctx.reads || !entry) return null;
  const tilt = Boolean(colScanTiltField(ctx, entry));
  const button = (label, footer) => el("button", {type: "button", class: footer ? "btn btn-primary" : "btn",
    text: label, "aria-haspopup": ctx.live?.canReview ? null : "dialog", onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget, ctx.live?.active)) return;
      const review = ctx.cameraReview;
      if (ctx.cameraReview?.panel) colScanLeaveCameraReview(ctx, false);
      retryAuditPhoto(ctx, entry, footer, review, tilt && !footer);
    }});
  const closeup = ctx.audit && colScanCloseupLabel(entry);
  return el("div", {class: "actions col-scan-retry-actions"}, button(tilt ? "Tilt and rescan" : "Retry card", false),
    closeup ? button(closeup, true) : null);
}

function colScanReviewAction(ctx, entry) {
  if (entry.card) return "Check optional printing";
  if (entry.needsFinish || entry.finishCandidates?.length) return "Choose finish";
  if (ctx.nameOnly || !(entry.agreedName || (!entry.frameConflict && entry.footer?.name))) return "Identify card";
  if (entry.footer?.number && !entry.footer.set) return "Check set code";
  if (entry.footer?.set && !entry.footer.number) return "Check collector number";
  return "Check printing";
}

function colScanReviewPrompt(ctx, entry) {
  if (entry.frameConflict) return entry.message;
  if (entry.finishCandidates?.length) return entry.finishCandidates[0].name;
  if (entry.stampCheck && (entry.card || (!ctx.nameOnly && entry.footer?.name)))
    return entry.card ? "The name is counted. " + entry.stampCheck : entry.footer.name + " · " + entry.stampCheck;
  if (entry.card) return entry.printing ? "The name is counted. Choose the finish if you want to record it."
    : "The name is counted. You can check this copy’s printing or continue scanning.";
  if (entry.needsFinish) {
    const printing = entry.proposals.find(colScanStrong);
    return [printing.name, printing.set.toUpperCase() + " " + printing.collector_number, printing.set_name].filter(Boolean).join(" · ");
  }
  if (!entry.footer?.name || ctx.nameOnly) return entry.proposals.length
    ? "Choose the name on your card, or type it below." : "Type the name printed at the top of your card.";
  if (entry.footer?.number && !entry.footer.set)
    return `${entry.footer.name} · #${entry.footer.number}. Match the set on your card.`;
  if (entry.footer?.set && !entry.footer.number)
    return `${entry.footer.name} · ${entry.footer.set.toUpperCase()}. Match the collector number.`;
  return entry.footer.name + " · Swipe to find your printing.";
}

/** The latest card's disclosure can only correct the presentation named on that card. */
function colScanDisplayedRetry(ctx, candidate) {
  const source = ctx.feedback.latestToggle?.dataset.source;
  if (!source || ctx.feedback.outcome.hidden || !ctx.live.canReview) return null;
  const matches = entry => (entry.source || `Photo ${entry.id}`) === source;
  if (colScanRetryExists(ctx, candidate) && matches(candidate)) return candidate;
  const required = ctx.unsure.find(matches);
  if (required) return required;
  if (ctx.retryCopies) {
    for (const card of ctx.pending) {
      const optional = ctx.retryCopies.get(card)?.find(matches);
      if (optional) return optional;
    }
  }
  return null;
}

function colScanShowLiveRetry(ctx, entry = ctx.latestRetry) {
  if (!ctx.feedback) return;
  ctx.latestRetry = entry;
  const live = Boolean(ctx.live?.active);
  const visible = live ? colScanDisplayedRetry(ctx, entry) : ctx.audit && colScanRetryExists(ctx, entry) ? entry : null;
  const showFooter = colScanCloseupLabel(visible);
  let caption = "";
  if (live && visible) {
    caption = [colScanReviewAction(ctx, visible), visible.source || `Photo ${visible.id}`].join(" · ");
  }
  if (ctx.liveRetryEntry === visible && ctx.retryShownFooter === showFooter && ctx.liveRetryCaption === caption) return;
  ctx.liveRetryNode?.remove();
  ctx.liveRetryNode = null;
  ctx.liveRetryEntry = visible; ctx.retryShownFooter = showFooter; ctx.liveRetryCaption = caption;
  if (visible) {
    if (live) {
      const source = visible.source || `Photo ${visible.id}`;
      const shortSource = source.replace(/^Live card (\d+)$/, "#$1");
      const brief = colScanReviewAction(ctx, visible) + " · " + shortSource;
      const current = control => !ctx.cameraReview && ctx.liveRetryEntry === visible &&
        ctx.feedback.latestToggle?.dataset.source === source && !ctx.feedback.outcome.hidden &&
        colScanRetryExists(ctx, visible) && colScanControlHere(ctx, control, true);
      const edit = el("button", {type: "button", class: "btn col-scan-live-review", "aria-label": caption,
        onclick: event => {
          if (current(event.currentTarget)) colScanOpenCameraReview(ctx, visible);
        }}, el("span", {class: "col-scan-review-full", text: caption}), el("span", {class: "col-scan-review-brief", text: brief}));
      const tilt = Boolean(colScanTiltField(ctx, visible));
      const retry = el("button", {type: "button", class: "btn col-scan-retry-feed", text: (tilt ? "Tilt and rescan " : "Retry ") + shortSource,
        "aria-label": (tilt ? "Tilt and rescan " : "Retry scan of ") + colScanRetryLabel(visible), onclick: event => {
          if (current(event.currentTarget)) retryAuditPhoto(ctx, visible, false, null, tilt);
        }});
      ctx.liveRetryNode = el("div", {class: "col-scan-on-feed"}, edit, retry);
    } else ctx.liveRetryNode = el("div", {class: "col-scan-live-retry"}, el("strong", {text: colScanRetryLabel(visible)}),
      colScanRetryControls(ctx, visible));
    if (live) ctx.feedback.corrections.insertBefore(ctx.liveRetryNode, ctx.feedback.corrections.firstChild);
    else ctx.feedback.indicators.append(ctx.liveRetryNode);
  }
}

function colScanUpdateTray(ctx, cards) {
  const button = ctx.trayButton;
  button.hidden = !ctx.live?.canReview;
  if (button.hidden) return;
  const required = ctx.unsure.length;
  const queued = ctx.live.waiting?.(ctx.lastLiveSettled) || 0;
  const total = cards + required + queued;
  const optional = ctx.pending.reduce((n, card) => n + (ctx.retryCopies?.get(card)?.length || 0), 0);
  if (!ctx.trayCount) {
    ctx.trayCount = el("span", {class: "col-scan-tray-count"});
    ctx.trayCheck = el("small", {class: "col-scan-tray-check"});
    button.append(ctx.trayCount, ctx.trayCheck);
  }
  ctx.trayCount.textContent = `Review ${total}`;
  ctx.trayCheck.textContent = required ? `${required} to check` : optional ? `${optional} optional` : "";
  ctx.trayCheck.hidden = !required && !optional;
  const counted = `${cards} ${ctx.audit ? "counted" : "pending"}`;
  const detail = [counted, `${required} to check`, optional && plural(optional, "optional printing"),
    queued && `${queued} awaiting recognition`].filter(Boolean).join(" · ");
  button.setAttribute("aria-label", `Review ${plural(total, "scanned card")}. ${detail}`);
  const review = ctx.cameraReview;
  if (review?.batchPanel) {
    review.headline.textContent = detail;
    const firstPass = colScanFirstPassSummary(ctx);
    review.telemetry.textContent = firstPass;
    review.telemetry.hidden = !firstPass;
    review.finish.disabled = Boolean(ctx.busy || ctx.picking || (!ctx.audit && (required || (!cards && !queued))));
    for (const [entry, row] of review.checkRows) {
      if (!colScanRetryExists(ctx, entry)) {
        row.remove();
        review.checkRows.delete(entry);
      }
    }
    review.checks.hidden = !review.checkRows.size;
  }
}

/** The tray borrows the counted-row editors, so corrections apply to the same physical batch. */
function colScanDrawTray(ctx, review) {
  const heading = el("h3", {tabindex: "-1", text: "Scanned cards"});
  review.headline = el("p", {class: "col-scan-batch-headline"});
  review.telemetry = el("p", {class: "sub col-scan-batch-telemetry", hidden: true});
  review.summary = el("div", {class: "col-scan-batch-summary", role: "status"}, review.headline, review.telemetry);
  review.checkRows = new Map();
  const checks = review.checks = el("ul", {class: "col-scan-list col-scan-batch-checks"});
  const addCheck = entry => {
    const label = colScanRetryLabel(entry);
    const action = el("button", {type: "button", class: "btn", text: `Check ${label}`, onclick: event => {
      if (ctx.cameraReview !== review || !colScanControlHere(ctx, event.currentTarget)) return;
      if (!colScanRetryExists(ctx, entry)) return;
      colScanLeaveCameraReview(ctx, false);
      colScanOpenCameraReview(ctx, entry, true);
    }});
    const instruction = colScanReviewAction(ctx, entry);
    const row = el("li", {class: "col-scan-check"}, action, el("span", {class: "sub", text: instruction}));
    review.checkRows.set(entry, row);
    checks.append(row);
  };
  ctx.unsure.forEach(addCheck);
  ctx.pending.forEach(card => ctx.retryCopies?.get(card)?.forEach(addCheck));
  checks.hidden = !review.checkRows.size;
  const scroll = el("div", {class: "col-scan-batch-scroll"}, heading, review.summary, checks);
  const panel = review.batchPanel = review.panel = el("section", {class: "col-scan-batch-review",
    "aria-label": "Review scanned cards"}, scroll);
  review.finish = el("button", {type: "button", class: "btn btn-primary",
    text: ctx.audit ? "Finish audit" : "Review import", onclick: event => {
      if (ctx.cameraReview !== review || review.finish.disabled || !colScanControlHere(ctx, event.currentTarget)) return;
      colScanLeaveCameraReview(ctx, false);
      // Release the parked queue, then hand all its results to the ordinary review or import preview.
      ctx.live.finish(() => {
        if (!colScanVisible(ctx)) return false;
        reviewScan(ctx);
        return true;
      });
    }});
  ctx.workspace.parentNode.insertBefore(panel, ctx.workspace);
  ctx.workspace.hidden = true;
  ctx.sheet.dialog.classList.add("col-scan-reviewing");
  ctx.sheet.foot.classList.add("col-scan-batch-footer");
  review.places = [
    ...colScanReviewPlaces(scroll, [ctx.message, ctx.counted]),
    ...colScanReviewPlaces(panel, [ctx.sheet.foot]),
  ];
  clear(ctx.message);
  ctx.counted.hidden = ctx.list.hidden = false;
  drawScanPending(ctx);
  heading.focus();
  scroll.scrollTop = 0;
  ctx.sheet.body.scrollTop = 0;
}

function colScanReviewPlaces(panel, nodes) {
  return nodes.map(node => {
    const place = document.createTextNode("");
    node.parentNode.insertBefore(place, node);
    panel.append(node);
    return [place, node];
  });
}

/** A required check belongs to the numbered photo, even if another one is already queued. */
function colScanPromptForCapture(ctx, source) {
  if (!ctx.live?.canReview || !colScanVisible(ctx) || colScanDeferReviewEnabled()) return;
  const result = source && ctx.unsure.find(entry => entry.source === source);
  if (result) result.promptPending = true;
  // A read may finish while the collector is already choosing or reviewing something else.
  if (ctx.cameraReview || ctx.retryOpening || ctx.picking || ctx.cameraSession?.choosing ||
      ctx.feedback?.latestToggle?.getAttribute("aria-expanded") === "true" ||
      ctx.live.element.classList.contains("col-scan-show-settings")) return;
  const entry = result || ctx.unsure.find(row => row.promptPending);
  if (entry) colScanOpenCameraReview(ctx, entry);
}

function colScanCameraNames(ctx, entry) {
  const expected = colScanExpectedArtPrintings(ctx, entry);
  if (expected.length) {
    const select = colScanSelect(ctx, false, entry.proposals, entry, entry.source);
    const name = expected[0].canonical_name;
    return el("div", {class: "col-scan-choices", role: "group", "aria-label": "Expected printings"},
      ...expected.map(choice => el("button", {type: "button", class: "btn col-scan-pick",
        text: colScanLabel(choice, ctx.audit?.mode),
        onclick: event => {
          if (!colScanControlHere(ctx, event.currentTarget) || ctx.cameraReview?.entry !== entry) return;
          select(choice, event.currentTarget);
        }})),
      el("button", {type: "button", class: "btn btn-quiet", text: "Other printings…", onclick: event => {
        if (!colScanControlHere(ctx, event.currentTarget) || ctx.cameraReview?.entry !== entry) return;
        ctx.name.value = name;
        findScanName(ctx, event.currentTarget, true);
      }}));
  }
  const names = new Set(entry.proposals.map(p => p.canonical_name || p.name));
  return el("div", {class: "col-scan-choices", role: "group", "aria-label": "Card names"}, [...names].map(name =>
    el("button", {type: "button", class: "btn col-scan-pick", text: name, onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget) || ctx.cameraReview?.entry !== entry) return;
      if (ctx.nameOnly) {
        const proposal = entry.proposals.find(p => (p.canonical_name || p.name) === name);
        colScanSelect(ctx, false, entry.proposals, entry, entry.source)(proposal, event.currentTarget);
      } else {
        ctx.name.value = name;
        findScanName(ctx, event.currentTarget, true);
      }
    }})));
}

function colScanCameraFinish(ctx, entry) {
  const printing = entry.proposals.find(colScanStrong);
  const select = colScanSelect(ctx, false, entry.proposals, entry, entry.source);
  const group = el("div", {class: "actions col-scan-finish-options col-scan-finish-choices", role: "group", "aria-label": "Finish of this copy"});
  const supported = row => (row?.finishes || []).filter(f => Object.hasOwn(COL_FINISH_WORDS, f));
  function show(finishes, recorded = false) {
    clear(group);
    for (const finish of new Set(finishes)) {
      const text = (recorded ? "Confirm recorded finish · " : "") + COL_FINISH_WORDS[finish];
      group.append(el("button", {type: "button", class: "btn col-scan-pick", text,
        onclick: event => select({...printing, finishes, finish, recordedFinishesOnly: recorded, explicitFinish: true}, event.currentTarget)}));
    }
  }
  function unavailable() {
    show(supported(printing), printing.recordedFinishesOnly);
    group.append(el("span", {role: "status", text: "The catalogue finishes for this printing are unavailable."}),
      el("button", {type: "button", class: "btn", text: "Retry finish lookup", onclick: event => {
        if (colScanControlHere(ctx, event.currentTarget)) load();
      }}));
  }
  async function load() {
    const current = () => ctx.cameraReview?.entry === entry && colScanVisible(ctx) && ctx.result.contains(group);
    clear(group).append(el("span", {role: "status", text: "Looking up finishes for this printing…"}));
    try {
      const finishes = await colScanLookupFinishes(printing);
      if (!current()) return;
      if (!finishes.length) throw Error();
      const choice = colScanFinishForChoice(entry, {...printing, finishes}, ctx.audit ? entry.stackFinish : ctx.defaults?.finish);
      if (choice && ctx.typed.hidden)
        select({...printing, finishes, finish: choice, recordedFinishesOnly: false, explicitFinish: true}, group);
      if (current()) show(finishes);
    } catch (_) {
      if (current()) unavailable();
    }
  }
  const finishes = supported(printing);
  if (finishes.length && !printing.recordedFinishesOnly) show(finishes);
  else unavailable();
  return group;
}

/** Park later captures after the current read, for either the batch tray or one physical copy. */
async function colScanOpenCameraReview(ctx, entry = null, fromBatch = false, retryNote = "") {
  if (ctx.cameraReview || ctx.retryOpening || !ctx.live?.canReview ||
      (entry && !colScanRetryExists(ctx, entry))) return;
  ctx.feedback.closeLatest?.();
  const review = ctx.cameraReview = {entry, fromBatch};
  const current = () => ctx.cameraReview === review && colScanHere(ctx) && !document.hidden && location.hash === ctx.route &&
    !ctx.cameraSession?.choosing && !ctx.live.element.classList.contains("col-scan-show-settings") &&
    // The batch can open its printing picker over the parked camera.
    (colScanVisible(ctx) || (review.panel && ctx.picking && !ctx.auditReview && !ctx.sheet.body.hidden));
  review.loan = await ctx.live.pauseForRetry(current, false);
  if (!review.loan || !current() || !ctx.live.canReview || (entry && !colScanRetryExists(ctx, entry))) {
    if (ctx.cameraReview === review) ctx.cameraReview = null;
    review.loan?.resume(); return;
  }
  if (!entry) { colScanDrawTray(ctx, review); return; }
  delete entry.promptPending;
  const name = entry.agreedName || (!entry.frameConflict && (ctx.reviewPhotos?.get(entry)?.name || entry.footer?.name || entry.card?.name));
  const needsName = !entry.card && !entry.needsFinish && (ctx.nameOnly || !name);
  const finishPrompt = Boolean(entry.needsFinish || entry.finishCandidates?.length);
  const promptKind = finishPrompt ? "finish" : needsName ? "identify" : "printing";
  const heading = el("h3", {tabindex: "-1", text: [colScanReviewAction(ctx, entry), entry.source || `Photo ${entry.id}`].join(" · ")});
  const panel = review.panel = el("section", {class: "col-scan-card-review", "data-prompt": promptKind,
    "aria-label": "Check captured card"}, heading);
  const backToBatch = el("button", {type: "button", class: "btn btn-quiet", text: fromBatch ? "Back to batch" : "View batch", onclick: event => {
    if (ctx.cameraReview !== review || !colScanControlHere(ctx, event.currentTarget)) return;
    colScanLeaveCameraReview(ctx, false);
    colScanOpenCameraReview(ctx);
  }});
  const camera = ctx.live.previewSlot.parentNode;
  camera.classList.add("col-scan-editing");
  camera.append(panel);
  // Mark each control's original place. Audit and intake order these fields differently.
  review.places = colScanReviewPlaces(panel, [ctx.message, ctx.result, ctx.typed]);
  const source = entry.source || `Photo ${entry.id}`;
  const prompt = colScanReviewPrompt(ctx, entry);
  if ((entry.needsFinish || entry.finishCandidates?.length) && !retryNote)
    clear(ctx.message).append(el("p", {class: "sub col-scan-card-identity", text: prompt}));
  else colScanSay(ctx, retryNote ? "warn" : "info", [retryNote, prompt].filter(Boolean).join(" "));
  clear(ctx.result);
  ctx.seq++; ctx.lookingUpName = false;
  ctx.last = entry.card || null;
  ctx.currentUnsure = ctx.resolving = entry.card ? null : entry;
  ctx.name.value = "";
  ctx.typed.hidden = !needsName;
  if (ctx.typedLabel) ctx.typedLabel.textContent = needsName && entry.proposals.length
    ? "Or type a card's name" : "Type the card's name";
  if (entry.card) {
    ctx.result.append(colScanCorrectName(ctx, entry.card, {printingSuggestion: entry.printing}, source, entry.choices || [], entry));
  } else if (entry.needsFinish) {
    ctx.result.append(colScanCameraFinish(ctx, entry));
  } else if (needsName) {
    if (entry.proposals.length) ctx.result.append(colScanCameraNames(ctx, entry));
  } else ctx.result.append(...colScanFinishFirst(ctx, entry, [colScanCameraPrintings(ctx, entry, name)]));
  // Keep the decision first. Batch navigation and the saved image remain available afterwards.
  const actions = finishPrompt ? el("details", {class: "col-scan-more-tools col-scan-more-actions"}, el("summary", {text: "More options"})) : panel;
  if (actions !== panel) panel.append(actions);
  const retry = colScanRetryControls(ctx, entry);
  if (retry && colScanTiltField(ctx, entry)) panel.insertBefore(retry, ctx.result);
  else if (retry) actions.append(retry);
  if (!entry.card) {
    review.changeName = el("button", {type: "button", class: "btn btn-quiet", text: "Change card name", hidden: needsName,
      onclick: event => {
        if (ctx.cameraReview !== review || !colScanControlHere(ctx, event.currentTarget)) return;
        ctx.typed.hidden = false;
        if (ctx.typedLabel) ctx.typedLabel.textContent = "Type the card's name";
        panel.dataset.prompt = "identify";
        ctx.name.focus();
      }});
    actions.append(review.changeName);
  }
  const photo = colScanPhotoActions(ctx, entry, true);
  if (photo) actions.append(photo);
  if (entry.card) actions.append(colScanKeepCount(ctx, entry));
  panel.append(el("div", {class: "actions col-scan-review-links"}, backToBatch));
  drawScanFoot(ctx);
  heading.focus();
  ctx.sheet.body.scrollTop = 0;
}

function colScanLeaveCameraReview(ctx, focus = true) {
  const review = ctx.cameraReview;
  if (!review) return;
  ctx.cameraReview = null;
  if (review.panel) {
    // Returning the camera can resume queued captures immediately. Release the
    // retained-photo read first so it cannot block or count one of those captures.
    if (ctx.captureRead?.previous === review.entry) {
      const {controller, capture} = ctx.captureRead;
      controller.abort();
      if (capture.state === "reading") capture.state = "needs-check";
      ctx.captureRead = null;
      ctx.busy = false;
    }
    if (ctx.lookingUpName || colScanRetryExists(ctx, review.entry)) clear(ctx.message);
    ctx.seq++; ctx.lookingUpName = false;
    ctx.name.value = "";
    ctx.currentUnsure = ctx.resolving = ctx.last = null;
    clear(ctx.result);
    for (const [place, node] of review.places) place.replaceWith(node);
    ctx.sheet.foot.classList.remove("col-scan-batch-footer");
    if (ctx.typedLabel) ctx.typedLabel.textContent = ctx.reads ? "Or type a card's name" : "Type a card's name";
    // The tray grouped partial scans together. Restore their per-copy controls when the list next appears.
    if (review.batchPanel) ctx.pendingRedraw = true;
    if (review.entry) review.panel.parentNode.classList.remove("col-scan-editing");
    review.panel.remove(); ctx.typed.hidden = false;
    ctx.workspace.hidden = false;
    ctx.sheet.dialog.classList.remove("col-scan-reviewing");
    if (colScanHere(ctx)) { drawScanUnsure(ctx); drawScanFoot(ctx); }
  }
  review.loan?.resume();
  if (focus && !review.fromBatch) colScanPromptForCapture(ctx);
  if (focus && colScanVisible(ctx)) {
    if (review.fromBatch && ctx.live?.canReview && !colScanRetryExists(ctx, review.entry)) {
      colScanOpenCameraReview(ctx);
      return;
    }
    const next = ctx.trayButton?.isConnected && !ctx.trayButton.hidden ? ctx.trayButton :
      ctx.live.element.querySelector("button:not([hidden]):not([disabled])");
    next?.focus({preventScroll: true});
    ctx.sheet.body.scrollTop = 0;
  }
}

/** Keep the section decision next to its source photo, above even a long list of printings. */
function colScanPhotoActions(ctx, entry, focused = false) {
  const photo = colScanPhotoPreview(ctx, entry, focused);
  const frame = ctx.reviewPhotos?.get(entry);
  if (photo) colScanGuardPhotoThumb(photo, frame);
  const recognize = entry.readFailed && photo && !ctx.grid?.running && (focused || !ctx.live?.active)
    ? colScanRecognizeButton(ctx, [entry]) : null;
  const setLookup = frame?.photo && photo ? scanSetLookupControl({space: ctx.space,
    mode: ctx.audit ? "audit" : "collection", label: "Identify the set in this photo",
    photo: () => colScanPhotoBase64(frame.photo), corners: () => frame.corners,
    current: () => colScanVisible(ctx) && ctx.reviewPhotos?.get(entry) === frame}) : null;
  const exclude = !focused && ctx.audit?.mode === "section";
  if (!exclude && !recognize && !setLookup) return photo;
  return el("div", {class: "col-scan-photo-actions"}, photo, recognize, setLookup,
    exclude ? colScanDiscardButton(ctx, entry) : null);
}

/** Re-read the failed presentations in place, using the same bytes and capture identities. */
function colScanRecognizeButton(ctx, entries) {
  const label = entries.length === 1 ? "Retry saved photo" : "Retry all " + entries.length + " failed photos";
  const button = el("button", {type: "button", class: "btn", text: label, disabled: ctx.busy || ctx.picking,
    onclick: async () => {
      if (!colScanControlHere(ctx, button) || ctx.retryOpening || ctx.grid?.running) return;
      const review = ctx.cameraReview;
      if (ctx.live?.active && !(review?.panel && entries.length === 1 && review.entry === entries[0])) return;
      for (const entry of entries) {
        const frame = ctx.reviewPhotos?.get(entry);
        if (!frame?.photo || !entry.readFailed || !ctx.unsure.includes(entry)) continue;
        const current = () => colScanVisible(ctx) && ctx.cameraReview === review && ctx.unsure.includes(entry) &&
          ctx.reviewPhotos?.get(entry) === frame;
        if (!current() || ctx.busy || ctx.picking || ctx.grid?.running) break;
        const result = await colScanRead(ctx, entry.capture, () => frame.photo, current, {previous: entry});
        if (result === "failed") break;
        if (review?.entry === entry && ctx.cameraReview === review) {
          const next = ctx.unsure.find(row => row.id === entry.id);
          colScanLeaveCameraReview(ctx, !next);
          if (next) colScanOpenCameraReview(ctx, next, review.fromBatch);
        }
      }
    }});
  return button;
}

function colScanDefer(ctx, entry, control) {
  const review = ctx.cameraReview?.entry === entry;
  if ((!review && ctx.currentUnsure !== entry) || !ctx.unsure.includes(entry) || !colScanControlHere(ctx, control, review)) return;
  ctx.live?.debug?.review(entry.source, "kept");
  delete entry.promptPending;
  if (review) {
    colScanLeaveCameraReview(ctx);
    return;
  }
  ctx.seq++; ctx.lookingUpName = false;
  ctx.currentUnsure = ctx.resolving = null;
  ctx.name.value = "";
  clear(ctx.result);
  colScanShowLiveRetry(ctx, null);
  drawScanUnsure(ctx);
  colScanSay(ctx, "info", `${entry.source || "Photo " + entry.id} is in Check these.`);
  ctx.checks.focus();
}

function colScanDeferButton(ctx, entry) {
  return el("button", {type: "button", class: "btn btn-quiet", text: "Check later", disabled: ctx.busy,
    onclick: event => colScanDefer(ctx, entry, event.currentTarget)});
}

function colScanDiscardUnresolved(ctx, entry, control) {
  const review = ctx.cameraReview?.entry === entry;
  if (!colScanControlHere(ctx, control, review) || !ctx.unsure.includes(entry)) return;
  const focused = document.activeElement === control;
  const reference = entry.source || `photo ${entry.id}`;
  ctx.live?.debug?.review(entry.source, "discarded");
  if (entry.capture) entry.capture.state = "discarded";
  colScanDropUnresolved(ctx, entry);
  ctx.firstLiveChecks?.delete(entry.source);
  if (ctx.lastCapture?.source === entry.source) ctx.lastCapture = null;
  const scope = ctx.audit?.mode === "section" ? "this section count" : ctx.audit ? "this count" : "this batch";
  const message = `Removed ${reference} from ${scope}.`;
  drawScanUnsure(ctx); drawScanFoot(ctx);
  colScanSay(ctx, "info", message);
  if (review) {
    ctx.feedback.removed(reference, message, false);
    colScanLeaveCameraReview(ctx);
  } else if (focused) (ctx.unsure.length ? ctx.checks : ctx.name).focus();
}

function colScanDiscardButton(ctx, entry) {
  const reference = entry.source || `photo ${entry.id}`;
  const text = ctx.audit?.mode === "section" ? "Exclude from this section" : ctx.audit?.mode === "deck" ? "Empty or duplicate photo" : "Discard scan";
  return el("button", {type: "button", class: "btn btn-quiet", disabled: ctx.busy,
    text, "aria-label": `${text} · ${reference}`, onclick: event => colScanDiscardUnresolved(ctx, entry, event.currentTarget)});
}

function colScanKeepCount(ctx, entry) {
  return el("button", {type: "button", class: "btn btn-quiet",
    text: entry.printing ? "Keep counted printing" : "Keep counted name", onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget) || !colScanRetryExists(ctx, entry)) return;
      colScanForgetCopy(ctx, entry);
      if (ctx.cameraReview?.entry === entry) colScanLeaveCameraReview(ctx);
      else if (ctx.last === entry.card) { ctx.last = null; clear(ctx.result); }
      drawScanPending(ctx); drawScanUnsure(ctx);
    }});
}

function colScanEarlierRetries(ctx, card) {
  if (ctx.cameraReview?.batchPanel) return null;
  const copies = ctx.retryCopies?.get(card);
  if (!copies?.length) return null;
  const details = otherScanPrintings(() => el("div", {}, copies.map(entry => el("div", {class: "col-scan-check"},
    el("strong", {text: entry.source + (entry.printing ? " · Choose the finish" : " · Check the printing")}),
    colScanPhotoPreview(ctx, entry), colScanKeepCount(ctx, entry),
    colScanRetryControls(ctx, entry),
    el("button", {type: "button", class: "btn btn-quiet", text: "Adjust this copy", onclick: event => {
      if (!colScanControlHere(ctx, event.currentTarget) || !colScanRetryExists(ctx, entry)) return;
      ctx.seq++; ctx.last = card; ctx.currentUnsure = ctx.resolving = null;
      colScanShowLiveRetry(ctx, entry);
      clear(ctx.result).append(colScanCorrectName(ctx, card, {printingSuggestion: entry.printing}, entry.source, entry.choices || [], entry));
      colScanSay(ctx, "info", `Adjusting ${colScanRetryLabel(entry)}.`);
      ctx.result.querySelector("button")?.focus();
      drawScanUnsure(ctx);
    }})))), `Review ${plural(copies.length, "partial scan")}`);
  details.setAttribute("data-retry-copies", "");
  return details;
}

/** Keep an unresolved scan until new evidence improves it, including a printing awaiting a finish choice. */
function colScanRetryImproves(entry, assessment, answer, next, wholePhoto, tilt = false) {
  if (!assessment.proposals.length) return false;
  if (entry.footer && next && entry.footer.name !== next.name) return false;
  if (answer.read?.sets?.length > 1 || answer.read?.numbers?.length > 1) return false;
  const gain = Boolean(next && ["set", "number"].some(key => next[key] && !entry.footer?.[key]) &&
    ["set", "number"].every(key => !entry.footer?.[key] || !next[key] || next[key] === entry.footer[key]));
  if (tilt) {
    if (next?.name !== entry.footer.name) return false;
    // The fresh photo must independently establish any edition we would accept.
    // Complementary fields from two views can still help the collector choose it.
    if (assessment.sure || assessment.needsFinish) return Boolean(deckScanPrintingSuggestion(answer.read, answer.proposals));
    return gain;
  }
  const known = entry.card?.name || entry.footer?.name;
  const artName = wholePhoto && answer.visual?.names?.[0];
  const sameArt = Boolean(artName && (!known || artName === known));
  if (entry.card) {
    const hit = assessment.suggestion;
    if (hit?.name !== entry.card.name || !assessment.sure)
      return !entry.printing && (gain || sameArt || (wholePhoto && !artName && next?.name === known));
    return !entry.printing || (entry.printing.set === hit.printing.set &&
      entry.printing.collector_number === hit.printing.collector_number && Boolean(hit.printing.finish));
  }
  if (entry.needsFinish) {
    const earlier = entry.proposals.find(colScanStrong), resolved = assessment.proposals.find(colScanStrong);
    return assessment.sure && resolved?.set === earlier?.set && resolved?.collector_number === earlier?.collector_number;
  }
  if (entry.finishCandidates?.length) {
    // A matching illustration alone cannot replace the collector line already read on this copy.
    const inFamily = p => entry.finishCandidates.some(prior =>
      p.set === prior.set && p.collector_number === prior.collector_number);
    if (assessment.sure || assessment.needsFinish) {
      const hit = assessment.proposals.find(colScanStrong);
      return hit && inFamily(hit) && (!entry.chosenFinish || (hit.finishes?.includes(entry.chosenFinish) &&
        (!hit.finish || hit.finish === entry.chosenFinish)));
    }
    return Boolean(assessment.finishCandidates?.length && assessment.finishCandidates.length < entry.finishCandidates.length &&
      assessment.finishCandidates.every(inFamily) &&
      (!entry.chosenFinish || assessment.finishCandidates.some(p => p.finishes.includes(entry.chosenFinish))));
  }
  if (assessment.sure || assessment.needsFinish) return !entry.footer || next?.name === entry.footer.name;
  if (sameArt) return true;
  if (!entry.footer) return Boolean(next || (!entry.proposals.length && assessment.proposals.length));
  return gain && ["set", "number"].every(key => !entry.footer[key] || next[key] === entry.footer[key]);
}

function colScanRetryConflict(entry, answer) {
  const read = answer.read;
  if (!entry.footer || !read) return "";
  const [hit] = answer.proposals;
  const reference = hit?.how === COL_SCAN_REFERENCE_MATCH && deckScanPrintingSuggestion(read, answer.proposals);
  const changes = [];
  for (const [key, readings, label] of [["set", read.sets, "set"], ["number", read.numbers, "collector number"]]) {
    const before = entry.footer[key];
    const other = before && readings?.find(value => value.toUpperCase() !== before.toUpperCase());
    if (other) changes.push(`the ${label} as ${other} (previously ${before})`);
    else if (before && reference && !readings?.length && !colScanMatchesPrintedDetail(hit, key, before))
      changes.push(`a printing that disagrees with the earlier ${label} ${before}`);
  }
  return changes.join(" and ");
}

function colScanClearDisputedMarks(ctx, entry, read) {
  const loseFinish = read?.foil_conflict;
  const loseLanguage = read?.language_conflict && (entry.language || entry.footer?.language || entry.finishCandidates?.length);
  if (!loseFinish && !loseLanguage) return;
  if (loseFinish) {
    if (entry.footer) { delete entry.footer.foil; delete entry.footer.nonfoil; delete entry.footer.finish_confirmed; }
    delete entry.finish_confirmed;
    entry.foil = false; entry.nonfoil = false; entry.foil_conflict = true;
  }
  if (loseLanguage) {
    if (entry.footer) delete entry.footer.language;
    entry.language = "";
    if (entry.finishCandidates?.length) {
      delete entry.finishCandidates;
      delete entry.chosenFinish;
      entry.message = "The language readings disagree. Check the printing on this copy.";
    }
  }
  if (!entry.proposals) return;
  for (const p of entry.proposals) {
    if (loseLanguage) p.language = "";
    if (loseFinish) p.finish = "";
  }
  // The current result's buttons captured the old finish. The checklist will render fresh choices.
  if (ctx.currentUnsure === entry) {
    ctx.currentUnsure = ctx.resolving = null;
    clear(ctx.result);
  }
}

/** Combine observations only after the caller has established this is the same copy. */
function colScanMergeRetryMarks(entry, answer, requireBoundFinish = false) {
  const priorRead = colScanMarkedFinish(entry.footer) ? entry.footer : entry;
  const previous = colScanMarkedFinish(priorRead);
  const read = answer.read;
  const marked = colScanMarkedFinish(read);
  const oldEdition = entry.finishEdition;
  const retryHit = deckScanPrintingSuggestion(read, answer.proposals);
  const sameEdition = !oldEdition || (retryHit?.name === oldEdition.name &&
    retryHit.printing.set === oldEdition.set && retryHit.printing.collector_number === oldEdition.collector_number);
  const priorConfirmed = priorRead.finish_confirmed === true && sameEdition && (!requireBoundFinish || Boolean(oldEdition));
  // A new view of a disputed copy still needs the collector to settle its finish.
  if (entry.foil_conflict && read) {
    answer = {...answer, read: {...read, foil: false, nonfoil: false, finish_confirmed: false, foil_conflict: true}};
  } else if (previous && read && !read.foil_conflict) {
    if (marked && marked !== previous)
      answer = {...answer, read: {...read, foil: false, nonfoil: false, finish_confirmed: false, foil_conflict: true}};
    else if (oldEdition && retryHit && !sameEdition)
      answer = {...answer, read: {...read, finish_confirmed: false}};
    else if (!marked || (priorConfirmed && read.finish_confirmed !== true))
      answer = {...answer, read: {...read, [previous]: true, finish_confirmed: priorConfirmed}};
  }
  const previousLanguage = entry.footer?.language || entry.language;
  if (read && previousLanguage && !read.language_conflict && previousLanguage !== read.language) {
    const language = read.language ? "" : previousLanguage;
    answer = {...answer, read: {...answer.read, language, language_conflict: Boolean(read.language)},
      proposals: answer.proposals.map(p => ({...p, language}))};
  }
  return answer;
}

async function retryAuditPhoto(ctx, entry, footerOnly, review = null, guided = false) {
  const current = () => colScanHere(ctx) && !ctx.auditReview && location.hash === ctx.route && colScanRetryExists(ctx, entry);
  if (!current() || !colScanVisible(ctx) || ctx.cameraReview || ctx.retryOpening || ctx.picking || (!ctx.live?.active && ctx.busy) ||
      (footerOnly && (!entry.footer || entry.printing || entry.needsFinish))) return;
  ctx.feedback.closeLatest?.();
  const label = colScanRetryLabel(entry), source = entry.source || `Photo ${entry.id}`;
  const tiltField = guided && colScanTiltField(ctx, entry);
  if (guided && !tiltField) return;
  const finishTilt = tiltField ? ctx.live?.debug?.beginTilt?.(source) : null;
  let tiltOutcome = "cancelled", tiltPrinting;
  ctx.retryOpening = true;
  let request, borrowed, retryNote = "";
  const interrupt = () => request?.controller.abort();
  const visibility = () => { if (document.hidden) interrupt(); };
  try {
    borrowed = await ctx.live?.pauseForRetry(current);
    if (!current() || !colScanVisible(ctx)) return;
    const photo = await colScanRetryPhoto(ctx, {footer: footerOnly, name: entry.footer?.name || "",
      evidence: entry.footer, tiltField, source, current, borrowed, interrupt});
    if (!photo || !current() || !colScanVisible(ctx)) return;
    if (tiltField && ctx.reviewPhotos?.get(entry)?.photo === photo) {
      tiltOutcome = "unchanged";
      retryNote = "That is the saved photo. Take a fresh view of the same copy.";
      colScanSay(ctx, "warn", retryNote);
      return;
    }
    if (!footerOnly && !colScanCanReplacePhoto(ctx, entry, photo)) {
      tiltOutcome = "failed";
      retryNote = "This replacement photo needs more space. Review another card, then retry this copy.";
      colScanSay(ctx, "warn", retryNote);
      return;
    }
    const capture = entry.capture || ctx.captures.get(source);
    if (!capture || capture.state === "discarded") return;
    ctx.picking = true;
    const stateBefore = capture.state, attempt = ++capture.attempt;
    capture.state = "reading";
    colScanRecordFinishChoice(ctx, source, false);
    const reading = () => ctx.captureRead === request && !request.controller.signal.aborted && current() && colScanVisible(ctx)
      && capture.attempt === attempt && capture.state === "reading";
    request = {current: reading, controller: new AbortController(), capture, attempt, stateBefore};
    ctx.captureRead = request;
    window.addEventListener("pagehide", interrupt);
    document.addEventListener("visibilitychange", visibility);
    colScanPhotoDisabled(ctx); drawScanFoot(ctx);
    colScanSay(ctx, "info", "Reading " + label + " again…");
    let answer = await colScanReadRequest({space: ctx.space, ...(ctx.audit ? {audit: true} : {}), photo,
      ...(footerOnly ? {footer: entry.footer} : {})}, {retryBusy: true, signal: request.controller.signal, current: reading});
    if (!reading()) return;
    if (answer?.ok !== true || answer.space !== ctx.space || !Array.isArray(answer.proposals) ||
        answer.proposals.some(p => !p?.name || !p.set || !p.collector_number)) throw Error("The retry could not be confirmed.");
    if (tiltField && answer.unread) throw Error(answer.message || "The new photo could not be read.");
    // A deck retry can be identifying an unresolved name or explicitly checking a counted copy's printing.
    if (!ctx.nameOnly || entry.card) {
      answer = await colScanCompleteFinishes(answer, request.controller.signal);
      if (!reading()) return;
    }
    if (footerOnly) {
      const frame = ctx.reviewPhotos?.get(entry);
      const comparison = frame?.name === entry.footer.name ? frame.answer : null;
      const state = comparison?.symbol_state || entry.symbolState;
      if (state === "unmarked") answer = {...answer, symbol_state: state,
        unmarked_choices: comparison?.symbol_state ? comparison.unmarked_choices || [] : entry.unmarkedChoices};
    }
    let next = colScanFooterEvidence(answer, footerOnly ? entry.footer.name : null);
    const conflict = colScanRetryConflict(entry, answer);
    const missingTitle = tiltField && !answer.read?.name_exact;
    const changedTitle = tiltField && answer.read?.name_exact && answer.read.name !== entry.footer.name;
    const disputed = Boolean(tiltField && (colScanDisputed(answer) || answer.collector_conflict || changedTitle ||
      answer.read?.sets?.length > 1 || answer.read?.numbers?.length > 1));
    const sameCopy = entry.footer && next?.name === entry.footer.name && !missingTitle &&
      !colScanDisputed(answer) && !disputed && !conflict;
    if (sameCopy) {
      answer = colScanMergeRetryMarks(entry, answer, Boolean(tiltField));
      next = colScanFooterEvidence(answer, next.name);
    }
    const assessment = colScanAssess(ctx, answer, entry.stackFinish);
    const improved = !conflict && !disputed && !missingTitle &&
      colScanRetryImproves(entry, assessment, answer, next, !footerOnly, Boolean(tiltField));
    // Compare with the original family first. Disputed marks still need clearing when the retry is weaker.
    if (sameCopy) colScanClearDisputedMarks(ctx, entry, answer.read);
    if (!improved) {
      const different = (changedTitle && answer.read.name) || (!footerOnly && entry.footer && next &&
        entry.footer.name !== next.name && next.name);
      tiltOutcome = different || disputed || conflict ? "conflict" : "unchanged";
      const action = entry.card ? "Use Correct this scan to change the counted name." : "Use Find by name to change it.";
      const note = different ? `Retry read ${different}. The earlier scan of ${entry.footer.name} was kept. ${action}`
        : conflict ? `Retry read ${conflict}. The earlier scan was kept. Use ${entry.card ? "Choose printing" : "Find by name"} to confirm the physical copy.`
        : disputed ? "The new view has conflicting readings. Check the printing on this copy."
        : missingTitle ? "The tilted view did not confirm the title. The earlier scan was kept."
        : "Retry did not confirm more detail. The earlier scan was kept.";
      if ((different || conflict) && entry.card) {
        ctx.seq++; ctx.last = entry.card; ctx.currentUnsure = ctx.resolving = null;
        clear(ctx.result).append(colScanCorrectName(ctx, entry.card, {printingSuggestion: entry.printing},
          entry.source, entry.choices || [], entry));
      }
      colScanShowLiveRetry(ctx, entry);
      retryNote = note;
      colScanSay(ctx, "warn", note); ctx.feedback.result("partial", label + " · " + note, source, entry.card);
      return;
    }
    ctx.seq++;
    let result;
    if (entry.card) {
      const card = entry.card, printing = assessment.sure ? assessment.suggestion?.printing : null;
      entry.footer = {...entry.footer, ...next};
      entry.stampCheck = answer.stamp_check;
      if (answer.read?.finish_confirmed) entry.finishEdition = colScanFinishEdition(answer);
      entry.choices = colScanMergeChoices(answer.proposals, entry.choices || []).slice(0, COL_SCAN_CHOICES).map(colScanProposal);
      if (printing) {
        countDeckScanPrinting(card, entry.printing, -1);
        countDeckScanPrinting(card, printing, 1);
        entry.printing = printing;
        colScanBindCapture(ctx, source, card, printing);
        if (printing.finish) colScanForgetCopy(ctx, entry);
      }
      ctx.currentUnsure = ctx.resolving = null;
      ctx.last = card;
      const details = printing ? colPrinting(printing) : [entry.footer.set, entry.footer.number].filter(Boolean).join(" ");
      ctx.lastLabel = [card.name, details].filter(Boolean).join(" · ");
      if (!footerOnly && !printing?.finish) colScanHoldPhoto(ctx, entry, photo, answer.visual?.corners);
      clear(ctx.result).append(colScanCorrectName(ctx, card, {printingSuggestion: entry.printing}, entry.source,
        entry.choices, printing?.finish ? null : entry));
      colScanSay(ctx, printing?.finish ? "info" : "warn", "Updated this copy: " + ctx.lastLabel +
        (printing ? "." : ". Check its printing."));
      drawScanPending(ctx); drawScanUnsure(ctx);
      colScanShowLiveRetry(ctx, printing?.finish ? null : entry);
      result = "added";
    } else {
      result = drawScanResult(ctx, answer, source, entry, footerOnly ? null : photo);
      if (tiltField) {
        tiltOutcome = result === "added" ? "resolved" : "partial";
        if (result === "added") tiltPrinting = colScanCopyPrinting(ctx.last);
        else if (assessment.needsFinish) tiltPrinting = colScanCopyPrinting(assessment.proposals[0]);
      }
    }
    const cue = colScanReadFeedback(ctx, answer, result, source);
    ctx.feedback.result(cue.status, cue.label, source, ctx.last, cue.printing);
  } catch (error) {
    if (!request?.controller.signal.aborted && current() && colScanVisible(ctx)) {
      tiltOutcome = "failed";
      retryNote = error.message + " The earlier scan was kept.";
      colScanSay(ctx, "warn", retryNote);
      ctx.feedback.result("failed", label + " · Retry failed. The earlier scan was kept.", source);
    }
  } finally {
    finishTilt?.(tiltOutcome, entry.footer?.name, tiltPrinting);
    // The replacement read gets the server before the remaining physical pile.
    borrowed?.resume();
    ctx.retryOpening = false;
    if (request) {
      const {capture, attempt, stateBefore} = request;
      if (capture.state === "reading" && capture.attempt === attempt) capture.state = stateBefore;
      window.removeEventListener("pagehide", interrupt);
      document.removeEventListener("visibilitychange", visibility);
      if (ctx.captureRead === request) ctx.captureRead = null;
      ctx.picking = false;
    }
    if (colScanHere(ctx) && !ctx.auditReview) {
      drawScanUnsure(ctx); drawScanFoot(ctx);
      if (borrowed?.retake && ctx.live?.canReview && colScanVisible(ctx)) {
        if ((review?.entry === entry || ctx.unsure.includes(entry)) && colScanRetryExists(ctx, entry))
          colScanOpenCameraReview(ctx, entry, review?.fromBatch, retryNote);
        else colScanPromptForCapture(ctx, source);
      }
      if (request && colScanVisible(ctx) && !ctx.live?.active && !ctx.grid?.active)
        ctx.feedback.indicators.scrollIntoView?.({block: "nearest"});
    }
  }
}

function colScanCloseupPrompt(evidence) {
  const {set, number} = evidence || {};
  if (number && !set) return {title: "Rescan set code", subject: "set code", capture: "Capture set text",
    instruction: "Frame just the set code. Deck Lab already has collector number #" + number + "."};
  if (set && !number) return {title: "Rescan collector number", subject: "collector number", capture: "Capture collector number",
    instruction: "Frame just the collector number. Deck Lab already has the set code " + set.toUpperCase() + "."};
  return {title: "Rescan set and collector number", subject: "set code and collector number", capture: "Capture collector text",
    instruction: "Frame the set code and collector number together."};
}

function colScanTiltPrompt(field) {
  return {title: "Tilt and rescan", capture: "Capture tilted card",
    instruction: `Keep the same copy in view. Tilt it slightly to move glare off the ${field}, then hold still with all four corners in the guide.`};
}

/** Retake one copy on the active feed. Its normal queue and detector stay parked until the replacement read settles. */
function colScanInlineRetry({ctx, footer, source, name, evidence, tiltField, current, interrupt}, pause, camera) {
  return new Promise(resolve => {
    const prompt = footer ? colScanCloseupPrompt(evidence) : tiltField ? colScanTiltPrompt(tiltField) : null;
    const status = el("p", {role: "status", "aria-atomic": "true"});
    const captureText = prompt?.capture || "Capture card";
    const capture = el("button", {type: "button", class: "btn btn-primary", text: captureText,
      "aria-label": captureText + " for " + source});
    const cancel = el("button", {type: "button", class: "btn", text: "Cancel retry"});
    const heading = el("strong", {tabindex: "-1", text: "Retry " + [source, name].filter(Boolean).join(" · ")});
    const previousCard = camera.heldSource && camera.heldSource !== source;
    const instruction = prompt && el("p", {text: prompt.instruction, hidden: Boolean(previousCard)});
    const panel = el("section", {class: "col-scan-inline-retry", "aria-label": "Retry this scan"}, heading,
      instruction, status, el("div", {class: "actions"}, capture, cancel));
    const root = ctx.live.element;
    const view = {outline: footer ? null : new ColScanOutline()};
    const removalView = footer && previousCard ? {outline: new ColScanOutline()} : view;
    let lastStamp = camera.lastFrame, lastFrameAt = camera.lastFrameAt, encoding = false, delivered = false, closed = false;
    function say(words) { if (status.textContent !== words) status.textContent = words; }
    function cancelRetry(abort = true) {
      if (closed) return;
      if (delivered && abort) interrupt?.();
      closed = true;
      pause.observe = pause.cancelRetake = null;
      ctx.cancelInlineRetry = null;
      camera.clearOutline(view);
      if (view.qualityCanvas) view.qualityCanvas.width = 0;
      camera.restore();
      const restoreFocus = panel.contains(document.activeElement);
      panel.remove(); root.classList.remove("col-scan-retaking");
      if (restoreFocus && ctx.live.canReview) ctx.trayButton.focus({preventScroll: true});
      resolve(null);
    }
    async function snapshot() {
      if (closed || encoding || delivered || capture.disabled || !current() || !camera.ready() || performance.now() - lastFrameAt > 1200) return;
      encoding = capture.disabled = true;
      camera.glare.clear();
      camera.cues?.clearPrinting();
      try {
        const crop = camera.geometry(view, performance.now(), footer);
        const stillCrop = footer ? crop : colLiveShutterCrop(view.outlineCanvas ||= document.createElement("canvas"),
          camera.video, crop).crop;
        colLiveKeepStill(camera.still, camera.video, stillCrop);
        const captured = {source, at: performance.now()};
        if (!footer) {
          try {
            const frame = colLiveSample(camera.sample, camera.video, crop);
            captured.scene = colLiveTiles(frame); captured.patch = colLiveCardPatch(frame);
          } catch (_) { /* A readable still can be retried without a motion signature. */ }
        }
        const photo = await colScanEncodeCanvas(camera.still, COL_SCAN_QUALITY, {binary: true});
        if (closed || !current()) return;
        pause.captured = captured;
        delivered = true;
        ctx.feedback.capture([source, footer ? "Collector close-up" : "Card retry"].join(" · "));
        camera.guide.dataset.state = "captured";
        say("Photo taken. Remove this card and leave the guide empty while it is read.");
        resolve(photo);
      } catch (_) {
        if (!closed) say("The frame could not be read. Tap capture to try again.");
      } finally {
        encoding = false;
      }
    }
    function observe() {
      if (closed || delivered || encoding) return;
      if (!current()) { cancelRetry(); return; }
      const now = performance.now(), stamp = camera.stamp();
      const fresh = stamp != null && stamp !== lastStamp;
      const waitingForRemoval = previousCard && camera.detector.latched;
      const observing = waitingForRemoval ? removalView : view;
      if (now - lastFrameAt > 1200 && waitingForRemoval) camera.detector.interrupt();
      if (fresh) { lastStamp = stamp; lastFrameAt = now; }
      if (!camera.ready() || now - lastFrameAt > 1200) {
        if (waitingForRemoval) camera.detector.interrupt();
        camera.clearOutline(observing);
        view.cameraHint = null;
        capture.disabled = true; say("Waiting for a new camera frame."); return;
      }
      capture.disabled = false;
      try {
        // A close-up is read as the older card's name. Prove the newer copy
        // left using the same whole-card crop that was used to detect it.
        const crop = camera.geometry(observing, now, footer && !waitingForRemoval);
        const outline = fresh && camera.trackOutline(observing, crop, now, false);
        if (waitingForRemoval) {
          if (fresh) camera.detector.advance(colLiveSample(camera.sample, camera.video, crop), now, () => outline?.guideCorners);
          if (camera.detector.latched) {
            capture.disabled = true;
            say("Remove " + camera.heldSource + " and leave the corners empty before framing " + source + ".");
            return;
          }
        }
        camera.guide.dataset.state = "waiting";
        if (instruction) instruction.hidden = false;
        if (footer) {
          if (waitingForRemoval) camera.geometry(view, now, true);
          say("Hold the text in the guide, then tap " + prompt.capture + ".");
          return;
        }
        if (fresh) colScanObserveRetryHint(view, camera.video, crop, outline, now, camera.glare, camera.cues);
        say(camera.glare.words || view.cameraHint?.shown || "Frame this card " + (crop.sideways ? "with its top to the left" : "upright") +
          ". Tap " + captureText + " when its text is sharp.");
      } catch (_) {
        camera.glare.clear();
        camera.cues?.clearPrinting();
        if (previousCard && camera.detector.latched) { capture.disabled = true; return; }
        say("Hold this card in the guide and tap " + captureText + ".");
      }
    }
    root.classList.add("col-scan-retaking"); camera.tray.append(panel);
    ctx.cancelInlineRetry = pause.cancelRetake = cancelRetry;
    pause.observe = observe;
    capture.addEventListener("click", snapshot);
    cancel.addEventListener("click", () => cancelRetry());
    heading.focus({preventScroll: true});
    observe();
  });
}

/** Acquire one replacement image. The parent retains the counted copy until it accepts that image. */
async function colScanRetryPhoto(ctx, {footer, name, source, evidence, tiltField, current, borrowed, interrupt}) {
  const owner = () => colScanHere(ctx) && !ctx.auditReview && location.hash === ctx.route && current();
  if ((footer && !ctx.audit) || ctx.retryCaptureOpen || ctx.grid?.running || !owner() || !colScanVisible(ctx)) return null;
  ctx.retryCaptureOpen = true;
  try {
    if (borrowed?.retake) return borrowed.stream
      ? await borrowed.retake({ctx, footer, source, name, evidence, tiltField, current, interrupt}) : null;
    return await new Promise(resolve => {
      let live, encoding = false;
      const prompt = footer ? colScanCloseupPrompt(evidence) : tiltField ? colScanTiltPrompt(tiltField) : null;
      const sheet = colOpenSheet(prompt?.title || "Rescan whole card", {
        wide: true, onClose: photo => {
          ctx.retryCaptureSheet = null;
          live.stop();
          resolve(owner() ? photo || null : null);
        }
      });
      ctx.retryCaptureSheet = sheet;
      sheet.dialog.classList.add("card-scan-sheet");
      const here = () => owner() && !document.hidden && !sheet.closed &&
        [...document.querySelectorAll("dialog[open]")].at(-1) === sheet.dialog;
      const label = footer ? "Collector close-up" : "Card retry";
      const captureLabel = [source, label].filter(Boolean).join(" · ");
      const message = el("p", {class: "sub", role: "status"});
      const file = el("input", {type: "file", accept: "image/*", capture: "environment", class: "col-file col-scan-photo"});
      function capture() {
        message.className = "sub";
        message.textContent = captureLabel + " captured.";
        ctx.feedback.capture(captureLabel);
      }
      function failed(reason) {
        message.className = "box box-warn";
        message.textContent = reason;
        ctx.feedback.result("failed", captureLabel + " · " + reason, captureLabel);
      }
      live = colScanLive({isCurrent: here, canScan: () => here() && !encoding, canCapture: () => here() && !encoding,
        captureError: () => failed("The camera image could not be read. Capture this copy again or take a photo."),
        interrupted: () => { message.textContent = "Capture interrupted. Try this copy again."; },
        feedback: {unlock: ctx.feedback.unlock, detected: ctx.feedback.detected, capture},
        submit: (photo, valid) => { if (here() && valid()) sheet.close(photo); },
        retry: footer ? "footer" : tiltField ? "tilt" : "card", captureText: prompt?.capture});
      const fileLabel = footer ? "Take a close-up photo of the " + prompt.subject : "Take a new photo of the whole card";
      file.addEventListener("click", () => {
        if (!here()) return;
        ctx.feedback.unlock();
        // Hand the hardware to the phone's native camera when that input opens it.
        live.stop();
      });
      file.addEventListener("change", async () => {
        const picked = file.files?.[0];
        if (!picked || !here() || encoding) return;
        encoding = true; file.disabled = true;
        capture();
        try {
          const photo = await colScanShrink(picked, {binary: true});
          if (here()) sheet.close(photo);
        } catch (error) {
          if (here()) failed(error.message || "This photo couldn't be read. Try this copy again.");
        } finally {
          encoding = false; file.disabled = false; file.value = ""; live.refresh();
        }
      });
      sheet.body.append(el("p", {text: [source, name].filter(Boolean).join(" · ") || "Retry this copy"}),
        el("p", {text: footer ? prompt.instruction + " Keep the text upright and in focus."
          + (evidence?.set ? "" : " If the card has only a set symbol, cancel the retry and choose its printing in the audit.")
          : prompt?.instruction || "Frame the whole card with the name and collector details in focus."}),
        live.element, el("label", {class: "field col-file-field"}, el("span", {text: fileLabel}), file), message);
      sheetActions(sheet, [{text: "Cancel retry", value: "cancel", onclick: () => sheet.close()}]);
    });
  } finally {
    ctx.retryCaptureOpen = false;
  }
}
