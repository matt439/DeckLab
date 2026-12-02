"""The editor's "My wishlist" ideas (E5-S30): GET /api/deck/wishlist?id=<deck id>, the signed-in
profile's own wishlist cards that fit the deck being edited, for the Add panel's My wishlist tick.

Only the viewer's own list is ever read (a wishlist is private to its owner, E5-S14, E10-S11): a
request naming nobody, a script included, is 403, and nobody can ask for another person's list. A deck
the viewer may not see is the missing deck's 404 (library._find_summary), before anything else. A
new deck's editor sends no id: kind (casual or commander) and space (by default the viewer's own,
checked as a new deck's space is, drafts._new_space) say what it's being made as.

A Commander deck's ideas are the wished cards inside its commander's colour identity and legal in
Commander: commander (and commander2) are the editor's draft commander(s), so a changed commander
needs no save first. draft=1 distinguishes an empty draft Commander section from the saved one.
A Commander deck without available colour identity filters on nothing ("identity" None). A casual deck takes every wished card (ban lists
and legality don't matter there). Basic lands are never offered.

Each card carries its wished printing ("set", "number", "" for none) so a card added keeps it, and,
only for a viewer who may see the deck's space's inventory (guard.sees_inventory), the EDHREC ideas'
marks: "status" (in_deck, free, in_use, on_the_way or to_buy), "free" physical copies, "on_the_way"
and a to-buy card's AUD estimate. No answer names a deck holding a card. Nothing is written.
"""
from collections import Counter

from decklab.lib import cards, currency, decks, inventory, pool, spaces, state

from . import common, drafts, guard
from .card_lookup import _card_json, _pickable, _shown_printing
from .carddata import _INDEX_ERRORS, _require_cards
from .common import ApiError, LINE_FINISHES
from .edhrec import _draft_commanders
from .library import _find_summary, _load_pool, check_deck_id, visible_unresolved

NO_PROFILE = "Choose who you are to see your wishlist."
KINDS = ("casual", "commander")


def _counts(lines):
    out = Counter()
    for line in lines:
        out[cards.resolve(line.name) or line.name] += line.quantity
    return out


def _entry_printing(card, set_code, number):
    """A valid paper preference includes its usable finish. Keep legacy references for display."""
    if set_code or number:
        printing = cards.printing(set_code, number) if set_code and number else None
        if _pickable(printing):
            printed = cards.printing_card(set_code, number)
            finish = next((value for value in LINE_FINISHES if value in printing["finishes"]), None)
            if printed and printed["name"] == card["name"] and finish:
                return {"card": _card_json(printed, printing), "finish": finish}
        return {"card": _card_json(card, _shown_printing(card)), "printing_unavailable": True}
    return {"card": _card_json(card, _shown_printing(card))}


def _suggestion_pool(space, names, exclude, warnings):
    """The ideas remain readable when availability cannot be counted."""
    try:
        stock = _load_pool(warnings, space)
        if (stock is not None and not inventory.pinned_stale() and not warnings
                and not visible_unresolved(stock.unresolved)):
            sees_deck = guard.deck_reader()
            if not any(box.provisional and box.id not in exclude and not names.isdisjoint(box.cards)
                       and sees_deck(box.id) for box in stock.in_use):
                return stock
    except inventory.Unavailable:
        pass
    warnings.append("Collection availability couldn't be checked.")
    return None


def wishlist_ideas_view(deck_id=None, commander=None, commander2=None, space=None, kind=None, draft=None):
    """GET /api/deck/wishlist?id=&commander=&commander2=&space=&kind=&draft=: {"profile", "space", "kind",
    "identity" (WUBRG letters, "" colourless; None when no colour identity filters the list),
    "cards": [{"name", "set", "number", "card", "in_deck", and with marks: "status", "free",
    "on_the_way", "aud_each", "priced_printing"}] in the wishlist's order, "left_out" (how many wished
    cards don't fit), "marks", "rate", "rate_date", "price_date", "price_error", "warnings"}."""
    profile = guard.viewer()
    if profile is None:
        raise ApiError(403, NO_PROFILE)
    if deck_id in (None, ""):
        if kind not in KINDS:
            raise ApiError(400, "kind must be casual or commander for a deck not saved yet")
        space = drafts._new_space({} if space in (None, "") else {"space": space}, profile)
        _require_cards()
        deck = None
    else:
        if space not in (None, "") or kind not in (None, ""):
            raise ApiError(400, "Send id for a saved deck, or kind and space for a deck not saved yet, not both.")
        check_deck_id(deck_id)
        summary = _find_summary(deck_id)            # a hidden deck's 404 first
        space, kind, slug = spaces.split_deck_id(summary["id"])
        if kind not in KINDS:
            raise ApiError(400, "Wishlist ideas are for casual and Commander decks.")
        _require_cards()
        try:
            deck = decks.read_deck_file(decks.find_deck_file(kind, slug, space), space=space)
        except (decks.DeckNotFound, FileNotFoundError):
            raise guard.no_deck(deck_id) from None
        except (decks.DeckFileError, OSError, ValueError) as e:
            raise ApiError(500, f"{summary['id']} can't be read: {common._public(e)}") from None
        deck_id = summary["id"]
    if draft not in (None, "", "1"):
        raise ApiError(400, "draft must be 1 when reviewing a draft Commander section.")
    draft_names = _draft_commanders(commander, commander2)
    with common.state_errors():
        entries = state.store().wishlist(profile["id"])

    identity = None
    identity_unavailable = False
    if kind == "commander":
        names = draft_names or ([cards.resolve(line.name) or line.name for line in deck.target.get("Commander", [])]
                                if deck and draft != "1" else [])
        if names:
            colours = [(cards.card(name) or {}).get("color_identity") for name in names]
            identity_unavailable = any(not isinstance(letters, list) for letters in colours)
            if not identity_unavailable:
                identity = "".join(c for c in "WUBRG" if any(c in letters for letters in colours))
        commanders = set(names)
    else:
        commanders = set()

    warnings = []
    sees = guard.sees_inventory(space)
    wishes = [(entry, cards.resolve(entry["name"])) for entry in entries]
    # Only ordinary decks reach this projection, with their current id from _find_summary.
    exclude = (deck_id,) if deck_id else ()
    p = _suggestion_pool(space, {name for _, name in wishes if name}, exclude, warnings) if sees else None
    planned = _counts(line for section in deck.target.values() for line in section) if deck else Counter()
    free = (pool.physical_free_copies(p, pool.free_copies(p, exclude,
                                                         separate_arrivals=True)) if p is not None else None)
    result = {"profile": profile["id"], "space": space, "kind": kind, "identity": identity, "cards": [],
              "left_out": 0, "marks": p is not None, "rate": None, "rate_date": None, "price_date": None,
              "price_error": None, "warnings": warnings}
    if sees and p is None:
        result["collection_unavailable"] = True
    if identity_unavailable:
        result["identity_unavailable"] = True
    prices = p is not None
    if prices:
        try:
            code = currency.code()      # one read: the rate, each price and the label agree (E11-S53)
            result["rate"], result["rate_date"] = cards.usd_to_aud(code)
            result["price_date"] = cards.price_date()
            result.update(currency.tag(code))      # E11-S53: only when it isn't AUD
        except RuntimeError as e:
            result["price_error"] = common._public(e)
            prices = False
    seen = set()
    for entry, exact in wishes:
        card = cards.card(exact) if exact else None
        if card is None or exact in seen:
            if card is None:
                result["left_out"] += 1
            continue
        seen.add(exact)
        if decks.is_basic_land(exact) or exact in commanders:
            result["left_out"] += 1
            continue
        if kind == "commander" and (
                (identity is not None and set(card.get("color_identity", [])) - set(identity))
                or card.get("commander_legality") in ("banned", "not_legal")):
            result["left_out"] += 1
            continue
        row = {"name": exact, "set": entry.get("set") or "", "number": entry.get("number") or "",
               "in_deck": planned.get(exact, 0) > 0}
        try:
            row.update(_entry_printing(card, row["set"], row["number"]))
        except _INDEX_ERRORS:
            row["card"] = None
            if row["set"] or row["number"]:
                row["printing_unavailable"] = True
        if free is not None:
            spare = max(free.get(exact, 0) - planned.get(exact, 0), 0)
            row["free"] = spare
            row["on_the_way"] = sum(qty for _, qty in p.on_the_way.get(exact, []))
            row["status"] = ("in_deck" if row["in_deck"] else "free" if spare else
                             "in_use" if p.owned.get(exact, 0) > row["on_the_way"] else
                             "on_the_way" if row["on_the_way"] else "to_buy")
            price = (cards.price_aud(exact, rate=(result["rate"], result["rate_date"]), code=code)
                     if prices and row["status"] == "to_buy" else None)
            row["aud_each"] = price.aud if price else None
            row["priced_printing"] = pool._printing_label(price)
        result["cards"].append(row)
    return result
