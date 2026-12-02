"""Viewer-scoped, read-only download of archived human games and sideboard plans.

Either participating collection may publish a duel. A pod belongs to its
recording collection. Deck lists have their own visibility switch. Notes,
counter details, pod player names and external commander labels stay with the
space that recorded the game. A sideboard plan belongs to its deck's space.
"""
import copy
from collections import Counter
from datetime import date, datetime, timezone

from decklab.lib import permissions, state, visibility
from decklab.lib.state import pods, rules
from . import guard
from .common import ApiError, _keys, state_errors
from .library import check_deck_id


def _text(value, label, limit=2000, required=False):
    if (not isinstance(value, str) or len(value) > limit
            or any(ord(c) < 32 and c not in "\n\t" for c in value)):
        raise ApiError(400, f"{label} must be text of at most {limit} characters")
    value = value.strip()
    if required and not value:
        raise ApiError(400, f"Enter {label.lower()}")
    return value


def _integer(value, label, maximum=99):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ApiError(400, f"{label} must be a whole number from 0 to {maximum}")
    return value


def _validate_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        raise ValueError("missing recorded decklist")
    check_deck_id(snapshot["id"], require_space=False)
    if snapshot["version"] not in ("target", "owned"):
        raise ValueError("unknown recorded list version")
    _text(snapshot["title"], "Deck title", 500, required=True)
    sections = snapshot["sections"]
    if not isinstance(sections, dict) or not sections.get("Deck"):
        raise ValueError("missing recorded main deck")
    for section, lines in sections.items():
        _text(section, "Section", 80, required=True)
        if not isinstance(lines, list):
            raise ValueError("invalid recorded deck section")
        for line in lines:
            if not isinstance(line, dict) or type(line.get("qty")) is not int or line["qty"] < 1:
                raise ValueError("invalid recorded card quantity")
            _text(line["name"], "Card name", 300, required=True)
            for key in ("set", "number"):
                if line.get(key) is not None:
                    _text(line[key], "Printing", 80)
            if line.get("finish") not in ("nonfoil", "foil", "etched"):
                raise ValueError("invalid recorded card finish")
    if snapshot["sha256"] != rules.record_sha({k: snapshot[k] for k in ("id", "version", "sections")}):
        raise ValueError("recorded decklist hash does not match its cards")


def _validate_record(kind, record):
    rules.play_id(record["id"])
    if record["version"] != 1:
        raise ValueError("unknown play record version")
    if type(record.get("revision")) is not int or record["revision"] < 1:
        raise ValueError("missing revision")
    for field in ("created_on", "updated_on"):
        datetime.fromisoformat(record[field])
    _text(record["updated_by"], "Saved by", 80, required=True)
    _text(record["notes"], "Notes")
    if "space" in record and not isinstance(record["space"], str):
        raise ValueError("invalid recording space")
    rules.record_deck_ids(kind, record)
    if kind == "games" and pods.mode(record) == "pod":
        if type(record["version"]) is not int:
            raise ValueError("invalid pod record version")
        for seat in record["seats"]:
            if seat["type"] == "deck":
                _validate_snapshot(seat["deck"])
    elif kind == "games":
        date.fromisoformat(record["date"])
        if record["result"] not in ("a", "b", "draw") or len(record["sides"]) != 2:
            raise ValueError("invalid recorded result")
        for side in record["sides"]:
            if rules.is_removed_deck(side):
                continue
            _validate_snapshot(side)
            _text(side["player"], "Player name", 80, required=True)
            _integer(side["mulligans"], "Mulligans", 20)
    else:
        _validate_snapshot(record["deck"])
        if not rules.is_removed_deck(record["opponent"]):
            _validate_snapshot(record["opponent"])
        expected = _plan_moves(record["deck"], record["out"], record["in"])
        if any(record[key] != expected[key] for key in ("out", "in", "after")):
            raise ValueError("recorded sideboard result does not match its moves")
    if kind == "games" and "counter" in record:
        seat_ids = [seat["seat_id"] for seat in record["seats"]] if pods.mode(record) == "pod" else ["a", "b"]
        _validate_counter(record["counter"], seat_ids)


def _validate_counter(value, ids):
    if value is None:
        return
    if not isinstance(value, dict) or set(value) != {"duration_seconds", "seats"}:
        raise ApiError(400, "Counter details need a length and the game's seats")
    seconds = value["duration_seconds"]
    if seconds is not None and (type(seconds) is not int or not 0 <= seconds <= 172800):
        raise ApiError(400, "A counter game's length is whole seconds, at most two days")
    rows = value["seats"]
    if not isinstance(rows, list) or len(rows) != len(ids):
        raise ApiError(400, "Counter details must match the game's seats")
    for row, seat_id in zip(rows, ids):
        if (not isinstance(row, dict) or set(row) != {"seat_id", "final_life", "out_reason", "out_order"}
                or row["seat_id"] != seat_id):
            raise ApiError(400, "Counter details must match the game's seats")
        life, reason, order = row["final_life"], row["out_reason"], row["out_order"]
        if life is not None and (type(life) is not int or not -999 <= life <= 999):
            raise ApiError(400, "Final life is a whole number from -999 to 999")
        if reason is not None and reason not in ("life", "poison", "commander", "conceded", "chosen"):
            raise ApiError(400, "Choose a known reason a player was out")
        if order is not None and (type(order) is not int or not 1 <= order <= len(ids)):
            raise ApiError(400, "Out order is a whole number within this game's players; simultaneous outs may share one")


def _moves(value, label, available):
    if not isinstance(value, list) or len(value) > 100:
        raise ApiError(400, f"{label} must be a list of at most 100 cards")
    result = Counter()
    for item in value:
        if not isinstance(item, dict):
            raise ApiError(400, f"Bad {label.lower()} card")
        _keys(item, ("name", "qty"))
        name = item["name"]
        if not isinstance(name, str) or name not in available:
            raise ApiError(400, f"A {label.lower()} card is not in its source section")
        count = _integer(item["qty"], "Copies")
        if count < 1:
            raise ApiError(400, "Moved quantities must be positive")
        result[name] += count
        if result[name] > available[name]:
            raise ApiError(400, f"Only {available[name]} {name} available to move {label.lower()}")
    return [{"name": name, "qty": qty} for name, qty in sorted(result.items())]


def _transfer(source, target, moves):
    for move in moves:
        remaining = move["qty"]
        for line in source:
            if line["name"] == move["name"] and remaining:
                count = min(remaining, line["qty"])
                target.append({**line, "qty": count})
                line["qty"] -= count
                remaining -= count
    source[:] = [line for line in source if line["qty"]]


def _plan_moves(deck, out, into):
    def counts(section):
        quantities = Counter()
        for line in deck["sections"].get(section, ()):
            quantities[line["name"]] += line["qty"]
        return quantities

    outgoing = _moves(out, "Out", counts("Deck"))
    incoming = _moves(into, "In", counts("Sideboard"))
    total = sum(x["qty"] for x in outgoing)
    if not total or total != sum(x["qty"] for x in incoming):
        raise ApiError(400, "Move the same positive number of cards in and out")
    if {x["name"] for x in outgoing} & {x["name"] for x in incoming}:
        raise ApiError(400, "A card cannot move both in and out in the same plan")
    after = copy.deepcopy(deck["sections"])
    after.setdefault("Sideboard", [])
    _transfer(after["Deck"], after["Sideboard"], outgoing)
    _transfer(after["Sideboard"], after["Deck"], incoming)
    return {"out": outgoing, "in": incoming, "after": after}


def _deck_space(deck_id):
    """A deck id's space, None when it can't be read."""
    return permissions._deck_space(deck_id) if isinstance(deck_id, str) else None


def _recording_space(record):
    """The space that recorded a game, whose date, result and notes they are: its stored
    "space", or for a game saved before E10-S32 a home side's (games were recorded on home's
    page then), else its first side's; None when no side can be read."""
    space = record.get("space")
    if isinstance(space, str):
        return space
    found = [_deck_space(side.get("id")) for side in record.get("sides") or () if isinstance(side, dict)]
    found = [space for space in found if space]
    return permissions.HOME if permissions.HOME in found else (found[0] if found else None)


def _owner_ids(kind, record):
    """The deck ids whose spaces see a record (permissions.sees_play_record): a game's sides,
    a sideboard plan's deck only (decision G: a plan belongs to its deck's space). [] for a
    record that can't be read."""
    if kind == "sideboards":
        try:
            deck_id = record["deck"]["id"]
        except (KeyError, TypeError):
            return []
        return [deck_id] if isinstance(deck_id, str) else []
    return _readable_ids(kind, record) if isinstance(record, dict) else []


def _sees_record(kind, record, profile, script=False):
    public = guard.public_spaces("games") if kind == "games" else frozenset()
    return permissions.sees_play_record(profile, _owner_ids(kind, record), script=script, public=public)


def _view(kind, record, profile, script=False):
    """Project a stored record under the current game and deck visibility rules."""
    if not profile and script:
        return record
    own = permissions._space_of(profile) if profile else None
    sees = guard.deck_reader(profile)
    out = copy.deepcopy(record)
    if kind == "sideboards":
        opponent = record["opponent"]
        if not rules.is_removed_deck(opponent) and not sees(opponent["id"]):
            out["opponent"] = {"hidden": True, "title": guard.hidden_deck(opponent["id"])}
        return out
    private = _recording_space(record) == own
    if pods.mode(record) == "pod":
        for index, seat in enumerate(out["seats"]):
            if not private:
                seat["player"] = f"Player {index + 1}"
                if seat["type"] == "external":
                    seat["commander"] = ""
            if seat["type"] == "deck" and not sees(seat["deck"]["id"]):
                seat["deck"] = {"hidden": True, "title": guard.hidden_deck(seat["deck"]["id"])}
    else:
        for i, side in enumerate(out["sides"]):
            if rules.is_removed_deck(side):
                continue
            if not sees(side["id"]):
                out["sides"][i] = {"hidden": True, "title": guard.hidden_deck(side["id"]),
                                   "player": side.get("player"), "mulligans": side.get("mulligans")}
            elif _deck_space(side["id"]) != own:
                for key in ("plan_id", "plan_sha256"):
                    side.pop(key, None)
    if not private:
        out["notes"] = ""
        out.pop("counter", None)
        out.pop("space", None)
        out["updated_by"] = "someone"
    return out


def _readable_ids(kind, record):
    """Deck ids on a stored record, or an empty list when they cannot be read."""
    try:
        return [d for d in rules.record_deck_ids(kind, record) if isinstance(d, str)]
    except (AttributeError, KeyError, TypeError, state.Invalid):
        return []


def _history_time(value):
    parsed = datetime.fromisoformat(value)
    # Older offsetless timestamps use the same UTC clock as the record writer.
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _history_order(record):
    """Newest first when reversed, with same-day games ordered by when they were recorded."""
    created = _history_time(record["created_on"])
    updated = _history_time(record["updated_on"])
    if record["kind"] == "games":
        return date.fromisoformat(record["date"]), created, updated
    return updated, created


def play_history_download():
    """Download saved records as this viewer sees them, using the switches at download time."""
    viewer, script = guard.viewer(), guard.script()
    with state_errors():
        switches, records = state.store().play_history_snapshot()
    answer = {"version": 1, "games": [], "pods": [], "sideboards": [], "warnings": []}
    with visibility.pinned():
        visibility.replace(switches)
        for record in records:
            kind = record["kind"]
            if not _sees_record(kind, record, viewer, script):
                continue
            try:
                _validate_record(kind, record)
                shown = _view(kind, record, viewer, script)
            except (ApiError, AttributeError, KeyError, TypeError, ValueError, state.Invalid):
                # A validation error may quote a card or deck hidden from this reader.
                answer["warnings"].append("A saved record could not be read and was omitted.")
                continue
            bucket = "pods" if kind == "games" and pods.mode(record) == "pod" else kind
            answer[bucket].append(shown)
    for bucket in ("games", "pods", "sideboards"):
        answer[bucket].sort(key=_history_order, reverse=True)
    return answer
