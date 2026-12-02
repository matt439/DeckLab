"""Precon coverage (E1-S24): MTGJSON's published
precons ranked by how much of each one the space's free pool covers
(lib/precon_coverage.py), one precon's missing cards with their estimated AUD
cost, and a new idea deck started from its list. Imported when first needed,
by feature_routes.dispatch.

    GET  /api/precons/coverage?space=<id>&format=<f>&type=<t>&limit=<n>   coverage_view(): the ranking
    GET  /api/precons/coverage/deck?file=<f>&space=<id>                    coverage_deck(): one precon's missing cards
    POST /api/precons/start                                                start_deck(body): a new idea deck from its list

Both reads are the space's inventory's (guard.require_sees_inventory: the
Collection page's 403, "That collection isn't public.", for a space the
viewer may not see or that doesn't exist). Free copies are pool.free_copies':
owned or on the way, less what built decks and intact products hold; no
answer names the decks holding them. The missing cards are priced as a deck's
owned-vs-needed table prices them (pool.compare: the cheapest non-foil paper
printing's USD price at the ECB rate, with the rate and dates).

Starting a deck is POST /api/decks's path (saving.plan_new_deck and
write_new_deck: deck.create on the space, a free name, a list every new deck
may have), with status idea and the precon's list as Add a precon would make
it (api/precons.published_list). Starting the idea only saves its list.
"""
import csv
from collections import Counter

from decklab.lib import cards, currency, decks, inventory, pool, precon_coverage, precons, spaces

from . import guard, saving
from . import precons as add
from .carddata import _require_cards
from .collection import _integer, space_param
from .common import ApiError, _keys, _parse_body, _public
from .library import visible_unresolved, visible_warnings
from .settings import _writer

LIMIT = 60
MAX_LIMIT = 200


def _pool(space):
    """The space's pool, or 409 as the Collection page answers an unreadable one."""
    try:
        return pool.load_pool() if space == spaces.HOME else pool.load_pool(space)
    except (ValueError, OSError, csv.Error) as error:
        if space == spaces.HOME and not guard.sees_home_records():
            raise ApiError(409, "The collection couldn't be read.") from None
        raise ApiError(409, f"The collection couldn't be read: {_public(error)}") from None


def _collection_incomplete(stock, names=None):
    """Whether the counts are estimates, without signalling private source problems."""
    if inventory.pinned_stale() or visible_warnings(stock) or visible_unresolved(stock.unresolved):
        return True
    sees = guard.deck_reader()
    records = guard.sees_home_records()
    held = Counter()
    for holder in stock.in_use:
        if (holder.why == "intact product" and not records) or not sees(holder.id):
            continue
        for name, count in holder.cards.items():
            if names is None or name in names:
                if holder.provisional:
                    return True
                held[name] += count
    # An order can cover a purchase need but can't already cover an item reserved in a physical box.
    return any(qty > stock.owned.get(name, 0) - sum(n for _, n in stock.on_the_way.get(name, []))
               for name, qty in held.items())


def _may_start(space):
    profile = guard.viewer()
    return guard.sees_deck({"space": space}, profile) and \
        guard.allowed(profile, "deck.create", {"space": space})


def coverage_view(space=None, format=None, type=None, limit=None):
    """GET /api/precons/coverage: {"space", "date" (MTGJSON's build), "decks" (the best covered
    first, at most limit: precon_coverage.rank's), "total" (how many matched), "types" (the deck
    types of that format, for the filter), "status" (rank's: how many lists are read, whether
    more are being read, the last problem), "may_start" (whether this viewer may start a deck
    in the space)}. format: commander or casual (blank: both); type: one of MTGJSON's paper
    deck types. 403 as the Collection page for a space the viewer may not see; 502 when
    MTGJSON's list can't be had and nothing is cached."""
    space = space_param(space)
    guard.require_sees_inventory(space)
    kind = format or None
    if kind not in (None, *precon_coverage.FORMATS):
        raise ApiError(400, "format must be commander or casual")
    deck_type = type or None
    if deck_type is not None and deck_type not in precons.TYPES:
        raise ApiError(400, "type must be one of MTGJSON's paper deck types")
    limit = _integer(limit, "limit", LIMIT, MAX_LIMIT)
    _require_cards()
    p = _pool(space)
    try:
        ranked = precon_coverage.rank(p, kind, deck_type)
    except precons.PreconError as e:
        raise ApiError(502, _public(e)) from None
    return {"space": space, "date": ranked["date"], "decks": ranked["decks"][:limit],
            "total": len(ranked["decks"]), "types": ranked["types"], "status": ranked["status"],
            "collection_incomplete": _collection_incomplete(p), "may_start": _may_start(space)}


def _sections(read, kind):
    """{section: [DeckLine]} of a precon's readable lines (a casual deck's commander is in its Deck)."""
    sections = {}
    for line in read["lines"]:
        section = line["section"] if kind == "commander" or line["section"] != "Commander" else "Deck"
        sections.setdefault(section, []).append(decks.DeckLine(line["count"], line["name"]))
    return sections


def _card(name):
    from .card_lookup import _card_json, _shown_printing
    exact = cards.resolve(name)
    card = cards.card(exact) if exact else None
    return _card_json(card, _shown_printing(card)) if card else None


def coverage_deck(file=None, space=None):
    """GET /api/precons/coverage/deck: {"space", "deck" (its /api/precons entry), "kind", "title" (a
    suggested deck title), "cards", "covered", "free_now", "on_the_way", "incoming_cards"
    (copies needed from incoming orders), "share" (as the ranking counts them), "missing"
    ([{"name", "need", "free", "missing", "aud_each", "aud_missing", "priced_printing", "card"}],
    the dearest first, unpriced last), "totals" ({"missing", "aud_missing", "unpriced"}),
    "held_cards" (physical copies elsewhere that count towards the list's shortage), "rate",
    "rate_date", "price_date", "price_error" (pool.compare's), "problems" (issues in the published
    deck list), "may_start" (whether this viewer has permission to create an idea)}.
    403 as coverage_view; 404 for a deck MTGJSON doesn't list; 502 when its list can't be had."""
    space = space_param(space)
    guard.require_sees_inventory(space)
    entry = add._entry(file)
    read = precons.cards_of(add._source_data(entry))
    draft, problems = add._published_draft(entry, read)
    sections = _sections(read, draft["kind"])
    stock = _pool(space)
    result = pool.compare(sections, stock, prices=True, separate_arrivals=True)
    total = sum(r["need"] for r in result["rows"])
    covered = sum(min(r["need"], r["available"]) for r in result["rows"])
    free_now = 0
    incoming, held = [], []
    for row in result["rows"]:
        here = max(0, row["available"] - row["on_the_way"])
        free_now += min(row["need"], here)
        needed_incoming = min(row["need"], row["available"]) - min(row["need"], here)
        if needed_incoming:
            incoming.append({"name": row["name"], "quantity": needed_incoming})
        held_needed = max(0, min(row["need"], row["owned"] - row["on_the_way"]) - here)
        if held_needed:
            held.append({"name": row["name"], "quantity": held_needed})
    missing = [{"name": r["name"], "need": r["need"], "free": r["available"], "missing": r["missing"],
                "aud_each": r["aud_each"], "aud_missing": r["aud_missing"], "priced_printing": r["priced_printing"],
                "card": _card(r["name"])} for r in result["rows"] if r["missing"]]
    missing.sort(key=lambda r: (r["aud_missing"] is None, -(r["aud_missing"] or 0), r["name"]))
    return {"space": space, "deck": entry, "kind": draft["kind"], "title": draft["title"],
            "cards": total, "covered": covered,
            "free_now": free_now, "on_the_way": covered - free_now, "incoming_cards": incoming, "held_cards": held,
            "collection_incomplete": _collection_incomplete(stock, {r["name"] for r in result["rows"]}),
            "list_complete": not problems,
            "share": round(covered / total, 4) if total else None, "missing": missing,
            "totals": {k: result["totals"][k] for k in ("missing", "aud_missing", "unpriced")},
            "rate": result["rate"], "rate_date": result["rate_date"], "price_date": result["price_date"],
            **currency.tag_of(result),
            "price_error": result["price_error"], "problems": problems, "may_start": _may_start(space)}


def _list_source(entry):
    """The Notes' last sentence: "The list is MTGJSON's, from Wizards' published list: <url>." (or its
    other source, or none)."""
    source = entry["source"]
    return ("The list is MTGJSON's"
            + ((f", from Wizards' published list: {source}" if precons.from_wizards(source) else f", from {source}")
               if source else "") + ".")


def _notes(entry, author):
    released = f", released {entry['released']}" if entry["released"] else ""
    return (f"Started in Deck Lab on {add._added_on()} by {author} from the {entry['name']} precon's list "
            f"({entry['set_name'] or entry['code'].upper()}, {entry['type']}{released}), to build from the "
            "collection; none of its cards were added to the collection. " + _list_source(entry))


def start_deck(body):
    """POST /api/precons/start {"profile", "file", "title", "space"?}: a new idea deck in the space
    with the precon's list (as Add a precon makes it: its own printings, plain basics as "20
    Forest"), through POST /api/decks's path (deck.create: 403; a taken name: 409 with
    "conflict"; a list a new deck can't have: 400 with "problems"). Returns POST /api/decks's
    answer. Nothing goes into the collection."""
    data = _parse_body(body)
    profile = _writer(data)
    _keys(data, ("profile", "file", "title"), ("space",))
    space = space_param(data.get("space"))
    # The rules plan_new_deck asks again, first: nothing of the space is read for someone who can't.
    saving.require_sees_space(space, profile)
    guard.require(profile, "deck.create", {"space": space})
    entry, built = add.published_list(data["file"])
    request = {"title": data["title"], "kind": built["kind"], "space": space, "fields": {"status": "idea"},
               "lists": {"target": built["sections"]}}
    plan = saving.plan_new_deck(request, profile, notes=_notes(entry, profile["name"]))
    return saving.write_new_deck(plan)
