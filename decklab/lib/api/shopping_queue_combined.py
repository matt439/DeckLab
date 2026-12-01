"""Review selected buying quantities and add them to the home queue in one audited change.

The complete shortage and existing queue are rechecked against the reviewed inventory revision.
An identical request raises the existing row, preserving its state. A single deck keeps its source
link. Requests for several decks name the decks together in their purpose and record their IDs.
"""
import contextlib

from decklab.lib import cards, config, inventory
from decklab.lib.inventory import paths
from decklab.lib.inventory.queue_many import MAX_ROWS
from decklab.lib.shops.rows import is_token

from . import guard, shopping_combined
from .carddata import _require_cards
from .common import DATABASE_DOWN, MAX_NAME, ApiError, _keys, _parse_body, _public
from .saving import inventory_write_lock
from .settings import _web_actor, _writer

STATES = ("ready", "long_term")
SEPARATOR = " + "
CHANGED = "The decks, the collection or the purchase queue changed since this review. Review what to buy again."


def names_title(value, title):
    """True when a row's "for" is the deck's title or a decks-together label naming it."""
    title = title.strip().casefold()
    if not title or not value.strip():
        return False
    return value.strip().casefold() == title or any(
        part.strip().casefold() == title for part in value.split(SEPARATOR))


def _authorized(data):
    profile = _writer(data)
    guard.require(profile, "orders.edit")
    guard.require_sees_home_records(profile)
    return profile


def label(titles):
    """The "for" of a decks-together row: the chosen decks' titles, sorted, joined by " + "."""
    return SEPARATOR.join(sorted(titles, key=lambda title: (title.casefold(), title)))


def _ids(value):
    if (not isinstance(value, list) or not all(isinstance(item, str) and "," not in item for item in value)):
        raise ApiError(400, f"decks must list {shopping_combined.MIN_DECKS} to {shopping_combined.MAX_DECKS} deck ids")
    return shopping_combined._chosen(",".join(value))


def _queued_for(inv, chosen):
    """{casefolded card name: copies} the queue already holds for any chosen deck, in every state.
    Each row counts once, however many chosen decks it names."""
    ids = {deck["id"] for deck in chosen}
    queued = {}
    for row in inv.watchlist.rows:
        item = {key: row.text(key) for key in ("name", "set", "collector_number", "source", "for")}
        if is_token(item):
            continue
        mine = any(names_title(item["for"], deck["title"]) for deck in chosen)
        found = paths.classify(item["source"]) if item["source"] and not mine else None
        if found is not None and found[0] == "deck":
            space, kind, slug = found[1]
            source_id = f"{kind}/{slug}" if space == paths.HOME else f"{space}/{kind}/{slug}"
            mine = inventory.resolve_deck_id(source_id, inv) in ids
        if mine:
            key = (cards.resolve(item["name"]) or item["name"]).casefold()
            queued[key] = queued.get(key, 0) + int(row.text("quantity") or 0)
    return queued


def _joins(inv, for_label):
    joins = {}
    for row in inv.watchlist.rows:
        if (row.text("printing"), row.text("set"), row.text("collector_number"), row.text("finish"),
                row.text("for")) == ("any", "", "", "nonfoil", for_label):
            joins[row.text("name")] = row.text("state")
    return joins


def _reason(answer):
    parts = [error.get("title", "") + (": " if error.get("title") else "") + error["message"]
             for error in answer.get("errors", [])]
    return " ".join([*parts, *answer.get("warnings", [])]).strip() or "These decks could not be counted together."


def _proposal(ids):
    """The review from the pinned snapshot: {ready, decks, for, rows, totals, revision} or
    {ready: False, decks, reason}."""
    inv = inventory.current()
    if inv.stale:
        raise ApiError(409, "Current inventory is unavailable. Reload and review when it is available.")
    answer = shopping_combined._combined(ids)
    chosen = [{"id": deck["id"], "title": deck["title"]} for deck in answer["decks"]]
    if not answer["ready"]:
        return {"ready": False, "decks": chosen, "reason": _reason(answer)}
    for_label = label([deck["title"] for deck in chosen])
    queued = _queued_for(inv, chosen)
    joins = _joins(inv, for_label)
    rows = []
    for card in answer["rows"]:
        if card["missing"] <= 0 or is_token({"name": card["name"]}):
            continue
        already = queued.get(card["name"].casefold(), 0)
        copies = max(card["missing"] - already, 0)
        rows.append({"name": card["name"], "missing": card["missing"], "queued": already, "copies": copies,
                     "joins": (joins.get(card["name"]) or None) if copies else None,
                     "decks": [deck["title"] for deck in card["decks"]]})
    rows.sort(key=lambda row: (row["copies"] == 0, row["name"].casefold()))
    adding = [row for row in rows if row["copies"]]
    return {"ready": True, "decks": chosen, "for": for_label, "rows": rows, "revision": inv.revision,
            "warnings": answer.get("warnings", []),
            "totals": {"cards": len(adding), "copies": sum(row["copies"] for row in adding)}}


def _values(row, review, state):
    ids = ", ".join(deck["id"] for deck in review["decks"])
    values = {"name": row["name"], "quantity": str(row["copies"]), "state": state, "for": review["for"],
              "printing": "any", "set": "", "collector_number": "", "finish": "nonfoil"}
    if len(review["decks"]) == 1:
        return {**values, "source": f"magic/decks/{ids}.md"}
    return {**values, "source": "", "notes": f"Decks built together: {ids}"}


def review_combined(body):
    """POST /api/shopping/queue/combined {profile, decks}: the review, nothing written."""
    data = _parse_body(body)
    _keys(data, ("profile", "decks"))
    _authorized(data)
    return review_decks(data["decks"])


def review_decks(decks):
    ids = _ids(decks)
    _require_cards()
    try:
        with contextlib.nullcontext() if inventory.is_pinned() else inventory.pinned():
            review = _proposal(ids)
    except ApiError:
        raise
    except inventory.Unavailable:
        raise ApiError(503, DATABASE_DOWN, reason="database") from None
    except (inventory.StateError, ValueError, OSError) as error:
        raise ApiError(400, "What to buy could not be reviewed: " + _public(error)) from None
    if review["ready"]:
        from .shopping import _card_for
        cache = {}
        for row in review["rows"]:
            row["card"] = _card_for(row["name"], cache=cache)
        review["states"] = list(STATES)
        review["max_rows"] = MAX_ROWS
    return review


def _reviewed(value):
    """The [(name, copies, joins)] the viewer reviewed, each card once."""
    if not isinstance(value, list) or not value:
        raise ApiError(400, "Supply the cards from the queue review")
    seen, result = set(), []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"name", "copies", "joins"}:
            raise ApiError(400, "Each reviewed card needs exactly its name, copies and joins")
        name, copies, joins = item["name"], item["copies"], item["joins"]
        if not isinstance(name, str) or not name or len(name) > MAX_NAME:
            raise ApiError(400, f"Give each card's name, of at most {MAX_NAME} characters")
        if type(copies) is not int or copies < 1:
            raise ApiError(400, "Each card's copies must be a positive whole number")
        if joins is not None and (not isinstance(joins, str) or not joins or len(joins) > 40):
            raise ApiError(400, "Each card's joins must be the review's state of the row it raises, or null")
        if name.casefold() in seen:
            raise ApiError(400, f"{name} is listed twice")
        seen.add(name.casefold())
        result.append((name, copies, joins))
    return sorted(result, key=lambda pair: pair[0].casefold())


def reviewed_selection(data):
    """Keep the complete reviewed list for conflict detection and the buyer's subset for the write."""
    reviewed = _reviewed(data["cards"])
    limits = {name: copies for name, copies, _ in reviewed}
    selected = data.get("selected", limits)
    if isinstance(selected, list):
        if not all(isinstance(name, str) and name in limits for name in selected) or len(set(selected)) != len(selected):
            raise ApiError(400, "Select different cards from the review")
        selected = {name: limits[name] for name in selected}
    if not isinstance(selected, dict) or not selected:
        raise ApiError(400, "Select one or more different cards from the review")
    if len(selected) > MAX_ROWS:
        raise ApiError(400, f"Select up to {MAX_ROWS} different cards per queue change")
    for name, copies in selected.items():
        if name not in limits or type(copies) is not int or not 1 <= copies <= limits[name]:
            raise ApiError(400, "Select a whole number up to the reviewed copies for each card")
    return reviewed, selected


def selected_rows(review, reviewed, selected, changed):
    if not review["ready"]:
        raise inventory.Conflict(changed)
    adding = [row for row in review["rows"] if row["copies"]]
    found = sorted(((row["name"], row["copies"], row["joins"]) for row in adding), key=lambda card: card[0].casefold())
    if found != reviewed:
        raise inventory.Conflict(changed)
    return [{**row, "copies": selected[row["name"]]} for row in adding if row["name"] in selected]


class _CombinedQueue:
    """The reviewed cards, checked again from the snapshot the change is made on."""
    kind = "watchlist.add_many"

    def __init__(self, ids, state, reviewed, selected):
        self.ids, self.state, self.reviewed = ids, state, reviewed
        self.selected = selected
        self.params = {"decks": list(ids), "state": state, "cards": [[name, selected[name], joins]
                       for name, _, joins in reviewed if name in selected]}
        self.rows = self.review = None

    def run(self, inv):
        if inv.stale:
            raise inventory.Conflict(CHANGED)
        with inventory.pinned(inv):
            try:
                review = _proposal(self.ids)
            except ApiError as error:
                if error.status != 404:
                    raise
                raise inventory.Conflict(CHANGED) from None
        self.rows, self.review = selected_rows(review, self.reviewed, self.selected, CHANGED), review
        values = [_values(row, review, self.state) for row in self.rows]
        return inventory.Op("watchlist.add_many", {"rows": values, "repo": str(config.REPO)}).run(inv)


def add_combined(profile, data, expect):
    """save_queue_state's add_combined, after its authorization and revision-shape checks."""
    state = data["state"]
    if not isinstance(state, str) or state not in STATES:
        raise ApiError(400, "state must be ready (To buy) or long_term (Long-term)")
    ids = _ids(data["decks"])
    reviewed, selected = reviewed_selection(data)
    _require_cards()
    operation = _CombinedQueue(ids, state, reviewed, selected)
    try:
        inv = inventory.current()
        if inv.revision != expect:
            raise ApiError(409, CHANGED)
        with inventory_write_lock():
            after, _ = inventory.apply(operation, _web_actor(profile), "Queue selected cards from the buying list",
                                       expected_revision=expect)
    except ApiError:
        raise
    except inventory.Unavailable:
        raise ApiError(503, DATABASE_DOWN, reason="database") from None
    except inventory.Conflict:
        raise ApiError(409, CHANGED) from None
    except (inventory.Invalid, ValueError) as error:
        raise ApiError(400, f"The purchase queue couldn't be changed: {_public(error)}") from None
    rows = operation.rows or []
    return {"saved": True, "action": "add_combined", "revision": after.revision, "state": state,
            "decks": [deck["id"] for deck in operation.review["decks"]], "for": operation.review["for"],
            "cards": len(rows), "copies": sum(row["copies"] for row in rows)}
