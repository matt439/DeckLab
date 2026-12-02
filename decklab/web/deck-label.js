/* Print a card-size label for a built deck or an owned product kept intact (E8-S21). */
"use strict";

function offersBoxLabel(data) {
  const s = data.summary;
  if (s.id.startsWith("product/")) return seesHomeInventory(state.may) && seesInventory(HOME_SPACE) && Boolean(productBoxLabel(data));
  return s.status === "built" && !s.read_only && !s.id.startsWith("pairing/");
}

/** The server includes the whole product's label only for a reader of home's records. */
function productBoxLabel(data) {
  const label = data.box_label;
  return label?.name && Array.isArray(label.decks) && label.decks.some(deck => deck.id === data.summary.id)
    ? label : null;
}

/** Reserve the last line of a crowded label for the number of additional decks. */
function boxLabelDecks(decks) {
  const limit = 12;
  const overflow = decks.length > limit;
  const names = decks.slice(0, overflow ? limit - 1 : limit).map(deck => deck.title);
  if (overflow) names.push(`and ${decks.length - names.length} more`);
  return el("ul", { class: "box-label-decks" }, names.map(name => el("li", { text: name })));
}

function boxLabelPiece(data, pictures = null) {
  const s = data.summary, product = productBoxLabel(data);
  const identity = deckColourPieces(product ? product.colors : deckPageColours(data));
  const title = product ? product.name : s.title;
  const namedDecks = product && (product.decks.length > 1 || product.decks[0].title !== title);
  return el("div", { class: "box-label" },
    identity ? el("p", { class: "box-label-colours", "aria-label": identity.label },
      identity.colours.map(c => {
        const image = symbolImg(c, { alt: "" });
        pictures?.set(image, { replace: () => image.replaceWith(el("span", { text: c })) });
        return image;
      })) : null,
    el("h1", { class: "box-label-title", text: title }),
    namedDecks ? boxLabelDecks(product.decks) : null);
}

async function printBoxLabel(data, owns = () => true, report) {
  const token = routeToken, profile = state.profile, hash = location.hash;
  const current = () => token === routeToken && profile === state.profile && hash === location.hash
    && deckScreen?.data === data && offersBoxLabel(data) && owns();
  if (!current()) return;
  const pictures = new Map();
  const sheet = el("article", { class: "print-sheet label-sheet" }, cardSizePages([boxLabelPiece(data, pictures)]));
  await printCardSheet(sheet, current, { pictures, report });
}
