"""A shopping list for one or more saved decks in the viewer's own collection.

GET /api/shopping/combined offers the eligible decks. With decks=ID[,ID...] it
counts their lists together against one pool. Incoming copies can cover a purchase
need and are shown separately from copies available to pack. Queued cards never
enter the pool. Home's reviewed queue operation uses the same count.
"""
import contextlib
from collections import Counter

from decklab.lib import decks, inventory, pool, spaces

from . import carddata, common, guard
from .common import DATABASE_DOWN, ApiError, _public
from .library import _find_summary, check_deck_id

MIN_DECKS = 1
MAX_DECKS = 12


def _deck(summary):
    return {key: summary.get(key) for key in ("id", "title", "kind", "status")}


def choices(space, summaries=None):
    """Saved lists from this collection that the viewer can plan to build."""
    source = decks.list_decks(only_space=space) if summaries is None else summaries
    kinds = {(space, kind) for kind in decks.KINDS}
    offered = [_deck(s) for s in source if s.get("space", spaces.HOME) == space
               and spaces.split_deck_id(s["id"])[:2] in kinds
               and not s.get("trial") and not s.get("error")
               and "target" in s.get("versions", []) and guard.sees_deck(s)]
    return sorted(offered, key=lambda d: (d["title"].casefold(), d["id"]))


def combined_view(decks=None):
    """Offer deck choices or return outstanding purchases and deliveries for the selection.

    A counted list stays readable when box records need checking. Its estimates have
    counts_confirmed=False until the reservations support the physical stock count.
    A single selected deck includes the readable planned list as checklist_cards, independent
    of shortages and availability.
    """
    profile = guard.viewer()
    if not profile and not guard.script():
        raise ApiError(403, "Choose your profile to plan purchases for your collection.")
    ids = _chosen(decks) if decks is not None else []
    space = (profile or {}).get("space") or spaces.HOME
    if not profile and ids:
        space = spaces.space_of(ids[0])
    _require_scope(ids, space)
    guard.require_sees_inventory(space, profile)
    try:
        with contextlib.nullcontext() if inventory.is_pinned() else inventory.pinned():
            if inventory.current().stale:
                raise ApiError(503, DATABASE_DOWN, reason="database")
            if not ids:
                return {"space": space, "choices": choices(space)}
            carddata._require_cards()
            answer = _combined(ids, space)
            from .shopping import _card_for
            found = {}
            for row in answer["rows"]:
                row["card"] = _card_for(row["name"], cache=found)
            carddata.add_buying_estimates(row for row in answer["rows"] if row["missing"])
            return answer
    except inventory.Unavailable:
        raise ApiError(503, DATABASE_DOWN, reason="database") from None
    except (inventory.StateError, ValueError, OSError) as error:
        raise ApiError(400, "The shopping list could not be read: " + _public(error)) from None


def _chosen(value):
    if not isinstance(value, str):
        raise ApiError(400, f"Choose between one and {MAX_DECKS} decks.")
    ids = [part.strip() for part in value.split(",")]
    if not all(ids) or len(ids) > MAX_DECKS:
        raise ApiError(400, f"Choose between one and {MAX_DECKS} decks.")
    return [check_deck_id(deck_id) for deck_id in ids]


def _require_scope(ids, space):
    for deck_id in ids:
        if spaces.space_of(deck_id) != space:
            raise guard.no_deck(deck_id)


def _summaries(ids, space):
    _require_scope(ids, space)
    found, seen = [], set()
    for deck_id in ids:
        summary = _find_summary(deck_id)
        actual_space, kind, _ = spaces.split_deck_id(summary["id"])
        if actual_space != space or summary.get("space", spaces.HOME) != space:
            raise guard.no_deck(deck_id)
        if kind not in decks.KINDS or summary.get("trial"):
            raise ApiError(400, "Choose a saved collection deck to plan purchases.")
        if summary["id"] in seen:
            raise ApiError(400, f"{summary['title']} is chosen twice.")
        seen.add(summary["id"])
        found.append(summary)
    return found


def _unavailable(chosen, errors, warnings=()):
    return {"ready": False, "decks": chosen, "rows": [], "errors": errors, "warnings": list(warnings),
            "totals": {"cards": 0, "copies": 0, "on_the_way": 0}}


def _combined(ids, space=spaces.HOME):
    summaries = _summaries(ids, space)
    chosen = [_deck(s) for s in summaries]
    errors, merged, demand = [], {}, {}
    for summary, selected in zip(summaries, chosen):
        deck_id = summary["id"]
        problem = None
        if summary.get("error") or "target" not in summary.get("versions", []):
            problem = "This deck has no readable saved list."
        else:
            try:
                sections = decks.load_deck(deck_id, "target")
                if len(chosen) == 1:
                    selected["checklist_cards"] = [{"name": line.name, "qty": line.quantity}
                                                  for lines in sections.values() for line in lines]
                unknown = {}
                counts = pool._count_sections(sections, "decklist", unknown)
                if unknown:
                    problem = "Unknown cards: " + ", ".join(sorted(unknown))
                else:
                    demand[deck_id] = counts
                    merged.update({(deck_id, section): lines for section, lines in sections.items()})
            except (decks.DeckNotFound, decks.DeckFileError, OSError, UnicodeError) as error:
                common._log(f"Shopping list: {deck_id} could not be read: {error}")
                problem = "This deck could not be read."
        if problem:
            errors.append({"id": deck_id, "title": summary["title"], "message": problem})
    if errors:
        return _unavailable(chosen, errors)
    try:
        supply = pool.load_pool(space)
    except inventory.Unavailable:
        raise
    except Exception as error:  # an unavailable pool must not produce a zero shortage
        common._log(f"Shopping list: the pool could not be read: {error}")
        return _unavailable(chosen, [{"message": "The collection could not be read."}])
    warnings = [_public(value) for value in supply.warnings]
    if supply.unresolved:
        warnings.append("Unknown cards in the collection: " + ", ".join(sorted(supply.unresolved)))
    if warnings:
        return _unavailable(chosen, [{"message": "Check the collection before counting what to buy."}], warnings)

    own = set().union(*(pool.self_ids(deck["id"]) for deck in chosen))
    together = pool.compare(merged, supply, own, prices=False)
    if together["unresolved"]:
        return _unavailable(chosen, [{"message": "Some deck cards could not be recognized. Check the saved lists."}])
    if together.get("provisional_box"):
        warnings.append("Some copies are in boxes awaiting a physical count. Check those boxes before buying.")
    held_totals = Counter()
    for holder in supply.in_use:
        held_totals.update(holder.cards)
    # A pending copy can cover a purchase need, but cannot already be in a box.
    if any(held_totals[row["name"]] > row["owned"] - row["on_the_way"] for row in together["rows"]):
        warnings.append("The collection records fewer physical copies of some selected cards than their boxes reserve. "
                        "Check the collection and boxes before buying.")
    sees = guard.deck_reader()
    rows = []
    for row in together["rows"]:
        name = row["name"]
        waiting = [{"source": source, "copies": copies} for source, copies in pool.row_labels(row)["on_the_way"]]
        if not row["missing"] and not waiting:
            continue
        wanting = [{"id": d["id"], "title": d["title"], "need": demand[d["id"]][name]}
                   for d in chosen if name in demand[d["id"]]]
        held = [{"title": _holder_title(holder, sees), "copies": holder.cards[name]} for holder in supply.in_use
                if holder.id not in own and holder.cards.get(name)]
        rows.append({"name": name, "need": row["need"], "available": row["available"], "missing": row["missing"],
                     "on_the_way": waiting, "held_elsewhere": held,
                     "decks": wanting, "card": None, "estimate": None})
    rows.sort(key=lambda r: (not r["missing"], -len(r["decks"]), -r["missing"], r["name"].casefold()))
    return {"ready": True, "counts_confirmed": not warnings, "decks": chosen, "rows": rows, "errors": [], "warnings": warnings,
            "totals": {"cards": sum(r["missing"] > 0 for r in rows), "copies": sum(r["missing"] for r in rows),
                       "on_the_way": sum(item["copies"] for r in rows for item in r["on_the_way"])}}


def _holder_title(holder, sees):
    from .inventory_views import named_holder
    return holder.title if named_holder(holder.id, sees) else guard.hidden_deck(holder.id)
