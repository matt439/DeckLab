/* Retry one physical audit copy. Only observed text and the counted row stay in the open sheet. */
"use strict";

function colScanFooterEvidence(answer, knownName) {
  const read = answer.read;
  const verified = deckScanPrintingSuggestion(read, answer.proposals || []);
  const name = knownName || verified?.name || (read?.name_exact && read.name);
  if (!name) return null;
  const evidence = {name};
  if (read?.numbers?.length === 1) evidence.number = read.numbers[0];
  if (read?.sets?.length === 1) evidence.set = read.sets[0];
  if (read?.foil) evidence.foil = true;
  if (read?.language) evidence.language = read.language;
  return evidence;
}

function colScanTrackCopy(ctx, card, printing, source, evidence, choices = []) {
  if (!ctx.reads || printing?.finish) return null;
  // The pending count groups by name. Remember the observation for each physical copy separately.
  ctx.retryCopies ||= new WeakMap();
  const copies = ctx.retryCopies.get(card) || [];
  const entry = {card, printing, source: source || `Scan ${++ctx.nextPhoto}`, footer: {...evidence, name: card.name},
    choices: choices.filter(p => p.set).slice(0, COL_SCAN_CHOICES).map(colScanProposal)};
  copies.push(entry);
  ctx.retryCopies.set(card, copies);
  return entry;
}

function colScanForgetCopy(ctx, entry) {
  if (!entry) return;
  if (ctx.reviewFrame?.entry === entry) colScanClearPhoto(ctx);
  const copies = ctx.retryCopies?.get(entry.card);
  const index = copies?.indexOf(entry) ?? -1;
  if (index >= 0) copies.splice(index, 1);
  if (ctx.latestRetry === entry) colScanShowLiveRetry(ctx, null);
}

function colScanRetryExists(ctx, entry) {
  return entry && (entry.card ? ctx.pending.includes(entry.card) && ctx.retryCopies?.get(entry.card)?.includes(entry)
    : ctx.unsure.includes(entry));
}

function colScanRetryLabel(entry) {
  return [entry.source || `Photo ${entry.id}`, entry.footer?.name].filter(Boolean).join(" · ");
}

function colScanCloseupLabel(entry) {
  if (!entry?.footer || entry.printing || entry.needsFinish) return "";
  return entry.footer.set && !entry.footer.number ? "Read number close-up" : "Read set close-up";
}

function colScanRetryControls(ctx, entry) {
  if (!ctx.audit || !ctx.reads || !entry) return null;
  const button = (label, footer) => el("button", {type: "button", class: footer ? "btn btn-primary" : "btn",
    text: label, "aria-haspopup": "dialog", onclick: event => {
      if (colScanControlHere(ctx, event.currentTarget, true)) retryAuditPhoto(ctx, entry, footer);
    }});
  const closeup = colScanCloseupLabel(entry);
  return el("div", {class: "actions col-scan-retry-actions"}, button("Retry card", false),
    closeup ? button(closeup, true) : null);
}

/** Keep the latest partial's actions beside its cue, including while the live camera is running. */
function colScanShowLiveRetry(ctx, entry = ctx.latestRetry) {
  if (!ctx.feedback || !ctx.audit) return;
  ctx.latestRetry = entry;
  const visible = colScanRetryExists(ctx, entry) ? entry : null;
  const showFooter = colScanCloseupLabel(visible);
  if (ctx.liveRetryEntry === visible && ctx.retryShownFooter === showFooter) return;
  ctx.liveRetryNode?.remove();
  ctx.liveRetryEntry = visible; ctx.retryShownFooter = showFooter;
  if (visible) {
    ctx.liveRetryNode = el("div", {class: "col-scan-live-retry"}, el("strong", {text: colScanRetryLabel(entry)}),
      colScanRetryControls(ctx, entry));
    ctx.feedback.indicators.append(ctx.liveRetryNode);
  }
}

function colScanEarlierRetries(ctx, card) {
  const copies = ctx.retryCopies?.get(card);
  if (!copies?.length) return null;
  const details = otherScanPrintings(() => el("div", {}, copies.map(entry => el("div", {class: "col-scan-check"},
    el("strong", {text: entry.source + (entry.printing ? " · Choose the finish" : " · Check the printing")}),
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
function colScanRetryImproves(entry, assessment, answer, next, wholePhoto) {
  if (!assessment.proposals.length) return false;
  if (entry.footer && next && entry.footer.name !== next.name) return false;
  if (answer.read?.sets?.length > 1 || answer.read?.numbers?.length > 1) return false;
  const gain = Boolean(next && ["set", "number"].some(key => next[key] && !entry.footer?.[key]) &&
    ["set", "number"].every(key => !entry.footer?.[key] || !next[key] || next[key] === entry.footer[key]));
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
  if (assessment.sure || assessment.needsFinish) return !entry.footer || next?.name === entry.footer.name;
  if (sameArt) return true;
  if (!entry.footer) return Boolean(next || (!entry.proposals.length && assessment.proposals.length));
  return gain && ["set", "number"].every(key => !entry.footer[key] || next[key] === entry.footer[key]);
}

function colScanRetryConflict(entry, read) {
  if (!entry.footer || !read) return "";
  const changes = [];
  for (const [key, readings, label] of [["set", read.sets, "set"], ["number", read.numbers, "collector number"]]) {
    const before = entry.footer[key];
    const other = before && readings?.find(value => value.toUpperCase() !== before.toUpperCase());
    if (other) changes.push(`the ${label} as ${other} (previously ${before})`);
  }
  return changes.join(" and ");
}

async function retryAuditPhoto(ctx, entry, footerOnly) {
  const current = () => colScanHere(ctx) && !ctx.auditReview && location.hash === ctx.route && colScanRetryExists(ctx, entry);
  if (!current() || !colScanVisible(ctx) || ctx.retryOpening || ctx.picking || (!ctx.live?.active && ctx.busy) ||
      (footerOnly && (!entry.footer || entry.printing || entry.needsFinish))) return;
  const label = colScanRetryLabel(entry), source = entry.source || `Photo ${entry.id}`;
  ctx.retryOpening = true;
  let request;
  const interrupt = () => request?.controller.abort();
  const visibility = () => { if (document.hidden) interrupt(); };
  try {
    const photo = await colScanRetryPhoto(ctx, {footer: footerOnly, name: entry.footer?.name || "",
      evidence: entry.footer, source, current});
    if (!photo || !current() || !colScanVisible(ctx)) return;
    ctx.picking = true;
    const reading = () => ctx.captureRead === request && !request.controller.signal.aborted && current() && colScanVisible(ctx);
    request = {current: reading, controller: new AbortController()};
    ctx.captureRead = request;
    window.addEventListener("pagehide", interrupt);
    document.addEventListener("visibilitychange", visibility);
    colScanPhotoDisabled(ctx); drawScanFoot(ctx);
    colScanSay(ctx, "info", "Reading " + label + " again…");
    let answer = await apiWrite("/api/collection/scan", {space: ctx.space, audit: true, photo,
      ...(footerOnly ? {footer: entry.footer} : {})}, "POST", {signal: request.controller.signal});
    if (!reading()) return;
    if (answer?.ok !== true || answer.space !== ctx.space || !Array.isArray(answer.proposals) ||
        answer.proposals.some(p => !p?.name || !p.set || !p.collector_number)) throw Error("The retry could not be confirmed.");
    const next = colScanFooterEvidence(answer, footerOnly ? entry.footer.name : null);
    // A star observed on this copy still establishes foil if the second full-card photo misses it.
    if (!footerOnly && entry.footer?.foil && next?.name === entry.footer.name &&
        ["set", "number"].every(key => !entry.footer[key] || !next[key] || entry.footer[key] === next[key])) {
      answer = {...answer, read: {...answer.read, foil: true}};
    }
    const assessment = colScanAssess(ctx, answer, entry.stackFinish);
    const conflict = colScanRetryConflict(entry, answer.read);
    if (conflict || !colScanRetryImproves(entry, assessment, answer, next, !footerOnly)) {
      const different = !footerOnly && entry.footer && next && entry.footer.name !== next.name;
      const action = entry.card ? "Use Correct this scan to change the counted name." : "Use Find by name to change it.";
      const note = different ? `Retry read ${next.name}. The earlier scan of ${entry.footer.name} was kept. ${action}`
        : conflict ? `Retry read ${conflict}. The earlier scan was kept. Use ${entry.card ? "Choose printing" : "Find by name"} to confirm the physical copy.`
        : "Retry did not confirm more detail. The earlier scan was kept.";
      if ((different || conflict) && entry.card) {
        ctx.seq++; ctx.last = entry.card; ctx.currentUnsure = ctx.resolving = null;
        clear(ctx.result).append(colScanCorrectName(ctx, entry.card, {printingSuggestion: entry.printing},
          entry.source, entry.choices || [], entry));
      }
      colScanShowLiveRetry(ctx, entry);
      colScanSay(ctx, "warn", note); ctx.feedback.result("partial", label + " · " + note, source);
      return;
    }
    ctx.seq++;
    let result;
    if (entry.card) {
      const card = entry.card, printing = assessment.sure ? assessment.suggestion?.printing : null;
      entry.footer = {...entry.footer, ...next};
      entry.choices = colScanMergeChoices(answer.proposals, entry.choices || []).slice(0, COL_SCAN_CHOICES).map(colScanProposal);
      if (printing) {
        countDeckScanPrinting(card, entry.printing, -1);
        countDeckScanPrinting(card, printing, 1);
        entry.printing = printing;
        if (printing.finish) colScanForgetCopy(ctx, entry);
      }
      ctx.currentUnsure = ctx.resolving = null;
      ctx.last = card;
      const details = printing ? colPrinting(printing) : [entry.footer.set, entry.footer.number].filter(Boolean).join(" ");
      ctx.lastLabel = [card.name, details].filter(Boolean).join(" · ");
      if (!footerOnly) colScanHoldPhoto(ctx, printing ? null : entry, photo, answer.visual?.corners);
      else if (printing && ctx.reviewFrame?.entry === entry) colScanClearPhoto(ctx);
      clear(ctx.result).append(colScanCorrectName(ctx, card, {printingSuggestion: entry.printing}, entry.source,
        entry.choices, printing?.finish ? null : entry));
      colScanSay(ctx, printing?.finish ? "info" : "warn", "Updated this copy: " + ctx.lastLabel +
        (printing ? "." : ". Check its printing."));
      drawScanPending(ctx); drawScanUnsure(ctx);
      colScanShowLiveRetry(ctx, printing?.finish ? null : entry);
      result = "added";
    } else {
      result = drawScanResult(ctx, answer, source, entry, footerOnly ? null : photo);
    }
    const cue = colScanReadFeedback(ctx, answer, result, source);
    ctx.feedback.result(cue.status, cue.label, source);
  } catch (error) {
    if (!request?.controller.signal.aborted && current() && colScanVisible(ctx)) {
      colScanSay(ctx, "warn", error.message + " The earlier scan was kept.");
      ctx.feedback.result("failed", label + " · Retry failed. The earlier scan was kept.", source);
    }
  } finally {
    ctx.retryOpening = false;
    if (request) {
      window.removeEventListener("pagehide", interrupt);
      document.removeEventListener("visibilitychange", visibility);
      if (ctx.captureRead === request) ctx.captureRead = null;
      ctx.picking = false;
      if (colScanHere(ctx) && !ctx.auditReview) {
        drawScanUnsure(ctx); drawScanFoot(ctx);
        if (colScanVisible(ctx) && !ctx.live?.active && !ctx.grid?.active) {
          ctx.feedback.indicators.scrollIntoView?.({block: "nearest"});
        }
      }
    }
  }
}
