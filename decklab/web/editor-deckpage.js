/* Actions and save confirmation on the deck page. */
"use strict";

// --------------------------------------------------------- on the deck page

/** Edit this collection's deck, try a proposal against a visible saved deck, or copy a product deck.
 * Quick edit uses the same saved-versus-proposed comparison and change test as the full editor. */
function deckActions(data) {
  const s = data.summary;
  if (!s.read_only && canEditDeck(s)) {
    if (deckNeedsMainCards(data) && s.status !== "built") {
      return el("div", { class: "deck-actions" },
        el("a", { class: "btn btn-primary", href: editHref(s.id, data.version), text: "Add cards" }));
    }
    return el("div", { class: "deck-actions" },
      el("a", { class: "btn btn-primary", href: editHref(s.id, "target"), text: "Edit cards" }));
  }
  if (!s.read_only) {
    if (!state.profile) return null;
    return el("div", { class: "deck-actions" },
      el("a", { class: "btn", href: editHref(s.id, data.version), text: "Try a change",
        title: "Try cards in a draft and compare them with the saved list." }));
  }
  if (!createTargets().length) return null;
  return el("div", { class: "deck-actions deck-actions-wide" },
    el("a", { class: "btn btn-primary", text: "Save as a new deck",
      title: s.id.startsWith("pairing/") ? "Pairings stay as they are" : "Product decks stay as they came",
      href: newDeckHref().replace(/^#\/new(\?|$)/, (_, q) => `#/new?from=${encodeURIComponent(s.id)}${q ? "&" : ""}`) }));
}


/** The box at the top of the deck page after a save (state.saved), once. */
function savedBox(id) {
  const saved = state.saved;
  if (!saved || saved.hash !== location.hash || saved.profile && saved.profile !== state.profile?.id) return null;
  const a = saved.answer;
  const created = !!a.created;
  const box = el("section", { class: "box box-good saved-box", "aria-labelledby": "saved-title", tabindex: "-1" });
  const dismiss = el("button", { type: "button", class: "btn btn-quiet sheet-close", "aria-label": "Close this box", text: "×",
    onclick: () => { state.saved = null; box.remove(); } });
  const others = a.warnings || [];
  add(box, [
    el("div", { class: "saved-head" },
      el("h2", { id: "saved-title", text: created ? `${a.title} is created` : a.changed === false ? "Nothing needed saving" : `${a.title} is saved` }),
      dismiss),
    created ? el("p", { text: `Saved in Deck Lab as ${a.id}. Change it any time with Edit.` })
      : a.changed === false ? el("p", { text: "The deck already had these lists and details, so nothing was saved." })
        : el("p", { text: a.marked ? "The deck has your changes. Cards and Analysis use the saved list."
          : "Saved in Deck Lab: the deck has your changes to its details." }),
    a.after_save_test ? saved.testNotice = el("p", { class: "sub", role: "status", text: a.after_save_test.text }) : null,
    // E3-S37: the popular-decks run after the save, with the deck's Testing tab (its popular-decks part).
    a.after_save_popular ? el("p", { class: "sub", role: "status" },
      saved.popularNotice = el("span", { text: a.after_save_popular.text }), " ",
      el("a", { href: `${deckHref(id, "target")}&tab=analysis&part=gauntlet`, text: "Popular decks view" })) : null,
    // Added from a precon (precon-add.js, addPrecon): its cards went into the collection in the same save.
    a.precon ? el("p", { text: a.precon.cards
      ? `With it, ${plural(a.precon.cards, "card")} from the ${a.precon.name} precon went into ${a.precon.whose}.`
      : `The ${a.precon.name} precon had only plain basic lands for ${a.precon.whose}, so no cards were added.` }) : null,
    a.precon && Number.isSafeInteger(a.precon.tokens) && a.precon.tokens > 0 ? el("p", { text:
      `${plural(a.precon.tokens, "token card")} also added as unconfirmed rows. Check their printings and reverse faces on the Tokens page.` }) : null,
    a.precon?.tokens_uncertain ? el("p", { class: "box box-warn", text:
      "The token addition count was not confirmed. Check the Tokens page before adding any again." }) : null,
    a.marked ? el("p", { class: "sub", text: `The deck now says “Decklist changed in Deck Lab on ${a.marked}”, so the write-up under the list can be brought up to date later.` }) : null,
    others.length ? el("details", { class: "more" }, el("summary", { text: `Worth a look (${others.length})` }),
      el("ul", { class: "sources-list" }, others.map((w) => el("li", { text: w })))) : null]);
  if (a.precon?.filing) add(box, [colFilingSavedBox(saved, box)]);
  if (a.precon?.trials) add(box, [ptrTrialsPart(a.precon.trials)]);     // precon-trial.js (E3-S39)
  return box;
}
