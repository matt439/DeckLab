/* Deck Lab's page: card-size printing (E4-S25), from the deck page's More menu.

Print proxies: a sheet of 63 × 88 mm pictures of the Planned list's missing copies (one per copy), for
playing the planned deck at home before every card has arrived. It reads the Planned list's owned rows, so
it's offered only to a viewer who sees the deck's space's inventory, and it notes the stand-in (the deck's
saved markers for the Planned list) each proxy covers. Nothing is written.

printCardSheet is the shared part: it shows a .print-sheet once its pictures have loaded, prints it and
takes it away again, and cardSizePages lays card-size pieces out nine to a page (a box label can use them
too).
*/
"use strict";

const PRINT_WAIT_MS = 15000;         // the longest a sheet waits for its pictures before printing anyway
const CARDS_PER_PAGE = 9;            // 3 × 3 cards of 63 × 88 mm fit A4 and US Letter inside a 6 mm margin
let activeCardPrint = null;

/** The decklist, its play sheet and the copies missing for this plan. */
function openDeckExportSheet(data) {
  const profile = state.profile, token = routeToken, hash = location.hash;
  const sheet = trackDeckExportSheet(openSheet({ title: "Export & print", onClose: () => {
    if (activeCardPrint && !activeCardPrint.current()) activeCardPrint.cancel();
  } }));
  const current = () => !sheet.closed && sheet.dialog.isConnected && state.profile === profile
    && routeToken === token && location.hash === hash && deckScreen?.data === data;
  const notice = el("p", { class: "sub deck-export-status", role: "status", "data-deck-export-status": "" });
  const report = message => { if (current()) notice.textContent = message; };
  const button = (label, action, kind = "") => el("button", { type: "button", class: `btn ${kind}`.trim(), text: label,
    onclick: event => { if (current() && sheet.dialog.contains(event.currentTarget)) action(event.currentTarget); } });
  add(sheet.body, [
    el("div", { class: "actions" }, button("Copy decklist", trigger => copyDeck(data, {}, trigger, current), "btn-primary"),
      button("Download decklist", trigger => downloadDeck(data, trigger))),
    notice,
    el("details", { class: "more" }, el("summary", { text: "Printing and other formats" }),
      el("div", { class: "actions" },
        button("Copy with categories", trigger => copyDeck(data, { categories: true }, trigger, current)),
        button("Print play sheet", () => printDeck(data, current, report)),
        button("Download play sheet", trigger => downloadPlaySheet(data, trigger)),
        offersProxies(data) ? button("Print missing-card proxies", () => printProxies(data, current, report)) : null,
        offersBoxLabel(data) ? button("Print box label", () => printBoxLabel(data, current, report)) : null))]);
  return sheet;
}

/** Wait for an actual decoded image. An error may still allow the ordinary image to load. */
function waitForPrintPicture(image, fallback, signal) {
  return new Promise(resolve => {
    const ready = () => {
      image.removeEventListener("load", ready);
      image.removeEventListener("error", failed);
      signal.removeEventListener("abort", unavailable);
      resolve();
    };
    const unavailable = () => {
      if (image.isConnected) fallback?.replace();
      ready();
    };
    const failed = () => {
      if (fallback?.normal && image.getAttribute("src") !== fallback.normal) image.setAttribute("src", fallback.normal);
      else unavailable();
    };
    image.addEventListener("load", ready);
    image.addEventListener("error", failed);
    signal.addEventListener("abort", unavailable);
    if (image.complete) image.naturalWidth > 0 ? ready() : failed();
  });
}

/** Prepare a printable sheet, allowing one deadline for its pictures and their fallbacks. */
async function printCardSheet(sheet, current = () => true, { pictures = new Map(), report } = {}) {
  if (!current()) return;
  activeCardPrint?.cancel();
  document.querySelector(".print-sheet")?.remove();
  const controller = new AbortController();
  let timer;
  const job = { current, cancel: () => {
    if (activeCardPrint === job) activeCardPrint = null;
    window.removeEventListener("afterprint", job.cancel);
    clearTimeout(timer);
    sheet.remove();
    controller.abort();
  } };
  activeCardPrint = job;
  document.body.append(sheet);
  const images = [...sheet.querySelectorAll("img")].filter(image => !image.complete || !image.naturalWidth);
  if (images.length) {
    timer = setTimeout(() => controller.abort(), PRINT_WAIT_MS);
    await Promise.all(images.map(image => waitForPrintPicture(image, pictures.get(image), controller.signal)));
    clearTimeout(timer);
  }
  if (activeCardPrint !== job) return;
  if (!sheet.isConnected || !current()) { job.cancel(); return; }
  window.addEventListener("afterprint", job.cancel, { once: true });
  report?.("");
  try {
    window.print();
  } catch {
    job.cancel();
    if (current()) (report || toast)("Your browser couldn't open the print dialog. Try printing the sheet again.");
  }
}

/** pieces (card-size elements) as printed pages of CARDS_PER_PAGE, each its own page. */
function cardSizePages(pieces) {
  const pages = [];
  for (let i = 0; i < pieces.length; i += CARDS_PER_PAGE) {
    pages.push(el("div", {class: "card-page"}, pieces.slice(i, i + CARDS_PER_PAGE)));
  }
  return pages;
}

/** The proxies a Planned list's answer (/api/deck, version target, with owned rows) needs: one entry per
 * missing copy, in the list's order, each {name, card, face: 0|1, covers}, where covers is the stand-in
 * that copy replaces ("Physical marker", "any card") or null. A card with a back picture of its own gets its
 * back too, right after the front. null when the answer has no owned rows (the inventory isn't the
 * viewer's). */
function proxyCopies(target) {
  if (!Array.isArray(target?.owned?.rows)) return null;
  const sections = target.sections || {};
  const groups = deckSectionOrder(sections).map(section => ({ lines: (sections[section] || [])
    .map(line => ({ ...line, name: resolvedLineName(line) })) }));
  const marks = lineMarks(groups, cardMarks(target));
  const standins = deckStandinsOf(target);
  const covering = new Map();          // name -> the stand-ins left to cover, one entry per copy
  for (const row of (standins && standins.version === "target" ? standins.rows : []) || []) {
    const left = covering.get(row.for) || [];
    for (let i = 0; i < row.qty; i++) left.push(row.using || "any card");
    covering.set(row.for, left);
  }
  const copies = [];
  for (const {lines} of groups) {
    for (const line of lines) {
      const mark = marks.get(line);
      for (let i = 0; i < (mark ? mark.missing : 0); i++) {
        const covers = (covering.get(line.name) || []).shift() || null;
        copies.push({name: line.name, card: line.card || null, face: 0, covers});
        if (line.card && hasBackPicture(line.card)) copies.push({name: line.name, card: line.card, face: 1, covers});
      }
    }
  }
  return copies;
}

/** One proxy, using the large picture when possible. The ordinary image and card text are fallbacks. */
function proxyPiece(copy, pictures) {
  const picture = copy.card ? facePicture(copy.card, copy.face) : null;
  const local = typeof picture === "string" && picture.startsWith("/img/") ? picture : null;
  if (!local) return proxyText(copy);
  const large = viewerLargeUrl(local);
  const image = el("img", { src: large || local, loading: "eager", alt: copy.face ? `${copy.name} (back)` : copy.name });
  const frame = el("div", { class: "proxy-card" }, image);
  pictures.set(image, { normal: large ? local : null, replace: () => frame.replaceWith(proxyText(copy)) });
  return frame;
}

function proxyText(copy) {
  const card = copy.card || {};
  const faces = card.faces?.length ? card.faces : [card];
  // Split and Adventure faces share one physical side. Double-sided cards already have a proxy for each side.
  const printed = hasBackPicture(card) ? [faces[copy.face]] : faces;
  return el("div", {class: "proxy-card proxy-text"}, printed.map(face => {
    const stats = face.power != null && face.toughness != null ? `${face.power}/${face.toughness}`
      : face.loyalty != null ? `Loyalty ${face.loyalty}` : face.defense != null ? `Defense ${face.defense}` : "";
    return [el("p", {class: "proxy-name"}, el("strong", {text: face.name || copy.name}), face.mana_cost ? ` ${face.mana_cost}` : ""),
      face.type_line ? el("p", {class: "proxy-type", text: face.type_line}) : null,
      face.oracle_text ? el("p", {class: "proxy-rules", text: face.oracle_text}) : null,
      stats ? el("p", {class: "proxy-stats", text: stats}) : null];
  }));
}

/** The sheet's first page: what it is, how to print it, and each proxy in print order with the stand-in it
 * covers. */
function proxyIntro(target, copies) {
  const fronts = copies.filter((c) => !c.face).length;
  const entries = [];
  copies.forEach((copy, i) => {
    const words = `${copy.name}${copy.face ? " (back)" : ""}`;
    const last = entries.at(-1);
    if (last && last.words === words && last.covers === copy.covers) last.to = i + 1;
    else entries.push({from: i + 1, to: i + 1, words, covers: copy.covers});
  });
  const coming = (target.owned.rows || []).reduce((n, r) => n + rowLabels(r).on_the_way.reduce((m, [, q]) => m + q, 0), 0);
  return el("section", {class: "proxy-intro"},
    el("h1", {text: `${target.summary.title}: proxies`}),
    el("p", {text: `${plural(fronts, "missing copy", "missing copies")} of the Planned list, ` +
      `${plural(copies.length, "card", "cards")} to cut out. For home games only.`}),
    el("p", {class: "print-warning", text: "Print at 100% (actual size, not fit to page): each card is 63 × 88 mm."}),
    coming ? el("p", {text: `${plural(coming, "copy is", "copies are")} on the way and not printed.`}) : null,
    el("ul", {class: "proxy-list"}, entries.map((e) => el("li", {text:
      `${e.to > e.from ? `${e.from}–${e.to}` : e.from}. ${e.words}` +
      (e.covers ? `: covers the physical placeholder (${e.covers})` : "")}))));
}

/** Print the Planned list's missing copies at card size. */
async function printProxies(data, owns = () => true, report = toast) {
  const space = data.summary.space || deckSpaceOf(data.summary.id);
  const token = routeToken, profile = state.profile, hash = location.hash;
  const current = () => routeToken === token && state.profile === profile && location.hash === hash
    && seesInventory(space) && owns();
  if (!current()) return;
  if (data.version !== "target" || !deckAvailabilityConfirmed(data.owned)) {
    report("Check the Planned list's availability before using the missing-card quantities.");
    return;
  }
  const copies = proxyCopies(data);
  if (copies === null) { report("The Planned list's availability isn't ready to print."); return; }
  if (!copies.length) { report("Nothing in the Planned list is missing."); return; }
  report(`Getting ${plural(copies.length, "card", "cards")} ready to print…`);
  const pictures = new Map();
  const sheet = el("article", {class: "print-sheet proxy-sheet"},
    proxyIntro(data, copies), cardSizePages(copies.map(copy => proxyPiece(copy, pictures))));
  await printCardSheet(sheet, current, { pictures, report });
}

/** Offer proxies when the viewer may see confirmed shortages in this collection. */
function offersProxies(data) {
  const s = data.summary;
  if (data.version !== "target" || !Array.isArray(data.owned?.rows) || !seesInventory(s.space || deckSpaceOf(s.id))) return false;
  return deckAvailabilityConfirmed(data.owned) && (data.owned.totals?.missing || 0) > 0;
}
