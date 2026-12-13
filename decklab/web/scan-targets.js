/* Select the physical box being counted while the camera stays on the table. Only
 * the selected kind/target is fetched; returning to another step retires that read. */
"use strict";

function drawScannerAuditTargets(host, { space, current, choose, cancel }) {
  const profile = state.profile, route = location.hash, token = routeToken;
  const owner = () => profile === state.profile && token === routeToken && location.hash === route &&
    canAuditCollection(space) && space === ownSpace();
  let step = 0, done = false;
  const here = seq => !done && seq === step && owner() && current() && host.isConnected;
  function page(title, back) {
    const seq = ++step;
    const heading = el("h3", { text: title, tabindex: "-1" });
    const list = el("div", { class: "scan-target-list" });
    const action = (label, click, props = {}, ...children) => el("button", {
      type: "button", class: "btn scan-target-option", "aria-label": label, ...props,
      onclick: event => {
        if (!document.hidden && here(seq) && host.contains(event.currentTarget) && event.currentTarget.isConnected) click();
      },
    }, ...(children.length ? children : [label]));
    clear(host).append(heading, list, el("div", { class: "actions scan-target-actions" },
      back ? action("Back", back, { class: "btn btn-quiet" }) : null,
      action("Cancel", () => { done = true; cancel(); }, { class: "btn btn-quiet" })));
    heading.focus();
    return { seq, list, action };
  }
  async function load(title, path, back, draw) {
    const { seq, list, action } = page(title, back);
    list.append(loadingBox("Loading…", { small: true }));
    try {
      const data = await api(path);
      if (!here(seq)) return;
      clear(list);
      draw(data, list, action);
    } catch (error) {
      if (!here(seq)) return;
      clear(list).append(el("p", { class: "form-error", role: "alert", text: error.message || "This could not be loaded." }),
        action("Try again", () => load(title, path, back, draw)));
    }
  }
  function select(descriptor) {
    done = true;
    choose(descriptor);
  }
  function kinds() {
    const { list, action } = page("What are you auditing?");
    function option(label, description, icon, open) {
      return action(label, open, {"aria-description": description},
        shellIcon(icon),
        el("span", {class: "scan-target-copy"}, el("strong", {text: label}), el("small", {class: "sub", text: description})));
    }
    list.append(option("Deck box", "Check the cards in a built deck", "decks", decks),
      option("Storage section", "Count the cards behind a divider", "collection", storage));
  }
  function decks() {
    load("Choose a deck box", "/api/decks", kinds, (data, list, action) => {
      const boxes = (data.decks || []).filter(libBoxDeckScope).sort((a, b) => a.title.localeCompare(b.title));
      for (const box of boxes) list.append(action(box.title, () => sections(box.id, box.title), {},
        el("strong", { text: box.title }), libColours(box)?.pips(20)));
      if (!boxes.length) list.append(emptyBox("No built deck boxes are available to audit."));
    });
  }
  function sections(id, title) {
    load("Which part of " + title + "?", "/api/deck/box-check?" + new URLSearchParams({ id }), decks, (data, list, action) => {
      const deck = data.decks?.find(row => row.id === id);
      const evidence = deck?.completion?.status === "built" && ownBoxDeck(id) && packBoxCheckEvidence(deck);
      if (!evidence?.meta.editable || !evidence.meta.scan) throw new Error("This box is unavailable to audit.");
      for (const section of ["Deck", "Commander", "Companion", "Sideboard"]) {
        const label = boxCheckSectionLabel(section);
        const physical = evidence.physical.sections[section] || [];
        const count = physical.reduce((sum, row) => sum + row.quantity, 0);
        list.append(action(label, () => select(scannerBoxTarget(data, deck, evidence, section, owner)), {},
          el("span", { class: "scan-target-copy" }, el("strong", { text: label }),
            el("small", { class: "sub", text: count ? num(count) + " expected" : "Only if you find cards here" }))));
      }
    });
  }
  function storage() {
    load("Choose a storage section", colPath(COL_STORAGE_MAP_API, space), kinds, (data, list, action) => {
      const sections = auditStorageSections(data, space).filter(row => row.auditable !== false);
      for (const [container, rows] of storageMapGroup(sections)) {
        const group = el("section", { class: "audit-target-group" });
        if (container) group.append(el("h4", { text: container }));
        for (const row of rows) {
          const name = auditSectionName(row);
          const context = [row.place !== row.label && row.place, storageMapCount(row.quantity),
            storageAuditNeedsReview(row.audit) && "Saved differences"].filter(Boolean).join(" · ");
          group.append(action(name, () => detail(row.id, name), { class: "btn scan-target-option audit-target-link", "data-colour": row.colour },
            el("span", { class: "col-map-swatch", "aria-hidden": true }),
            el("span", { class: "scan-target-copy" }, el("strong", { text: row.label }),
              context ? el("small", { class: "sub", text: context }) : null)));
        }
        list.append(group);
      }
      if (!sections.length) list.append(emptyBox("No storage sections are available to audit."));
    });
  }
  function detail(id, label = "") {
    load(label ? "Opening " + label : "Loading storage section", colPath(COL_STORAGE_MAP_API, space, new URLSearchParams({ section: id })), storage, data => {
      if (data.space !== space || data.section?.id !== id || data.section.auditable === false ||
          (data.can_audit ?? data.editable) !== true || !Array.isArray(data.rows) || !Array.isArray(data.excluded_names) ||
          typeof data.scan?.available !== "boolean") throw new Error("This section is unavailable to audit.");
      select({ key: JSON.stringify(["section", space, id]), label: auditSectionName(data.section),
        refresh: capture => capture.refreshStorageTarget(data),
        open: () => openScannerStorageSection(data, owner) });
    });
  }
  kinds();
  return () => { done = true; };
}

function scannerBoxTarget(data, deck, evidence, section, owner, maxExtras) {
  const rows = (evidence.physical.sections[section] || []).map((physical, index) => ({ physical, index }));
  const retained = packBoxCheckCanResume(deck, evidence) && packBoxCheckDraftFor(deck);
  const options = {
    deckId: deck.id, deckTitle: deck.title, space: deckSpaceOf(deck.id), scan: evidence.meta.scan, current: owner,
    maxExtras: maxExtras ?? 200 - (retained ? retained.extras.filter(item => item.section !== section).length : 0), reviewInCamera: true,
    useCount(quantities, extra, printings, capture) {
      const session = capture.cameraSession;
      session.reviewBox(capture, deck, box => {
        if (box.editor && box.reviewedMetadata === JSON.stringify(evidence.meta)) {
          box.editor.receiveSection({section, quantities, extra, printings});
        } else drawScannerBoxReview(session, box, data, deck, evidence, owner, {section, quantities, extra, printings});
      });
    },
  };
  return {key:JSON.stringify(["deck", deck.id, section]), label:deck.title + " · " + boxCheckSectionLabel(section),
    open:() => owner() && ownBoxDeck(deck.id) ? startBoxSectionScan(section, rows, options) : null,
    refresh:ctx => ctx.refreshBoxSection(rows, options)};
}

/** Keep the full-box editor and its section drafts in the same camera session. */
function drawScannerBoxReview(session, box, data, deck, evidence, owner, received = null) {
  const {sheet} = box;
  const here = () => owner() && session.active === box && !sheet.closed && sheet.body.isConnected;
  const view = { token:routeToken, hash:location.hash, profile:state.profile.id, root:sheet.body,
    data, selected:[{id:deck.id, version:"target"}] };
  async function reload() {
    clear(sheet.foot);
    clear(sheet.body).append(loadingBox("Reloading box…"));
    try {
      const fresh = await api("/api/deck/box-check?" + new URLSearchParams({id:deck.id}));
      if (!here()) return;
      const updated = fresh.decks?.find(item => item.id === deck.id && item.completion?.status === "built");
      const next = updated && packBoxCheckEvidence(updated);
      if (!next) throw new Error("This box is unavailable to audit.");
      drawScannerBoxReview(session, box, fresh, updated, next, owner);
    } catch (failure) {
      if (here()) clear(sheet.body).append(errorBox("Couldn't reload the box", failure, reload));
    }
  }
  const progress = el("span", {role:"status"});
  const rechecking = Boolean(box.editor);
  const removed = rechecking ? box.editor.keepForRefresh(evidence) : [];
  clear(sheet.body).append(progress);
  if (rechecking) sheet.body.append(el("p", {class:"box box-info",
    text:"The box record changed. Review your observations against its current contents."}),
    ...removed.map(label => el("p", {class:"box box-warn", text:"Recheck this counted placeholder removed from the record: " + label})));
  box.reviewedMetadata = JSON.stringify(evidence.meta);
  box.editor = packReviewBoxCheck(view, deck, Object.assign(sheet, {scan:true, progress, received, reload,
    returnHash:boxCheckAddress(deck.id, true), leaveScan:session.leaveFor, boxSaved:box.boxSaved,
    discardBox:() => session.discardBatch(box, {title:"Decline this box audit?",
      body:"No counts or changes will be saved.", retainLabel:"Return to review", discardLabel:"Decline and discard"}),
    openSection:(section, maxExtras) => session.choose(scannerBoxTarget(data, deck, evidence, section, owner, maxExtras)),
    saving:value => { box.busy = value; }}));
}

/** The scanner can own the section review directly. Its ordinary comparison,
 * preview receipts, save and stale-count recovery all use this section snapshot. */
function openScannerStorageSection(data, owner) {
  if (!owner()) return null;
  const cv = colView(data, data.space, routeToken, "map");
  cv.mapProfile = state.profile;
  cv.mapHash = location.hash;
  cv.mapSections = [];
  const review = (observations, capture, latest) => {
    cv.root = $("#main");
    cv.mapSheet = capture.sheet;
    const ctx = { cv, id: latest.section.id, data: latest, busy: false, auditOpen: true, sheet: capture.sheet, cameraSession: capture.cameraSession,
      content: capture.sheet.body, status: el("div", { class: "col-sheet-message", "aria-live": "polite" }) };
    return reviewStorageMapScan(ctx, latest, observations, capture);
  };
  return startStorageSectionCapture(data, owner, review);
}

/* Switch the scanner's results into the ordinary section detail after save or reload. */
function mountScannerStorageDetail(ctx) {
  if (!ctx.scannerDetail) {
    const guard = ctx.sheet.beforeDismiss;
    ctx.sheet.beforeDismiss = warning => !ctx.busy && ((!warning && ctx.saved) || guard?.(warning) !== false);
    ctx.scannerDetail = true;
  }
  ctx.content = el("div", { class: "col-map-detail" });
  ctx.sheet.body.replaceChildren(ctx.status, ctx.content);
}
