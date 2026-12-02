"""Build decks' "Which printing?": the printings a pulled card can be, and Finish building's record.

A built deck's Printings in box line (lib/decks/printings.py) says which physical printing of its
cards went in its box. The plan offers, for each card a deck pulls from storage, the collection's
printings of it whose copies can still be recorded (annotate). Only one possible printing in
storage can be chosen automatically. Finish building takes the person's choices (picks) and
writes the line in the same save as the rest (record): the copies the deck keeps, the recorded
printings it receives from other boxes and the choices for storage pulls. A storage pull left
unchosen isn't recorded.
"""
from collections import Counter, defaultdict
import hashlib
import json

from decklab.lib import cards, decks, inventory
from decklab.lib.decks import printings

from .common import ApiError, _keys

MAX_PICKS = printings.MAX_LINES


def _label(key):
    return printings.PrintingLine(1, "", *key).label()


def _choices(p, reconciling):
    """Recordable storage copies and the number of physically possible printings per name."""
    snapshot = inventory.current()
    owned = printings.capacity(snapshot.collection(p.space).rows, printings.canonical)
    recorded, blocked = Counter(), Counter()
    for holder in p.in_use:
        effective = Counter()
        for (_, *key), copies in holder.recorded.items():
            effective[tuple(key)] += copies
        recorded.update(effective)
        if holder.recorded_stale and holder.id not in reconciling:
            # A box outside the save keeps its raw line. The final write refuses additional
            # reservations beyond capacity, even if the older line cannot locate a copy.
            try:
                lines = printings.printings(decks.parsed_stored(snapshot.deck(holder.id)))
            except decks.DeckFileError:
                continue  # The final cap ignores unreadable lines too.
            blocked.update(printings.totals({holder.id: lines}) - effective)
    out, possible = {}, Counter()
    for key, (name, copies) in owned.items():
        unrecorded = copies - recorded[key]
        if unrecorded > 0:
            possible[name] += 1
        free = unrecorded - blocked[key]
        if free > 0:
            out.setdefault(name, []).append((key, free))
    return out, possible


def annotate(answer, p):
    """Add printing_choices to each deck of the plan: {name: {"options": [{set, set_name,
    collector_number, finish, label, free}], "only": the one printing storage can hold, else None}}
    for the cards it pulls from storage (not basic lands). set_name is blank when the card data
    doesn't know the printing."""
    changing = {item["id"] for item in answer.get("completion", {}).get("decks", [])}
    reconciling = {item["id"] for item in answer["decks"]
                   if "reconciled_printings" in item and item["id"] in changing}
    try:
        choices, possible = _choices(p, reconciling)
    except Exception:           # the choice is optional: a plan without it still packs
        choices, possible = {}, Counter()
    for item in answer["decks"]:
        offered = {}
        for step in item.get("steps", []):
            if not step.get("storage"):
                continue
            name = cards.resolve(step["name"]) or step["name"]
            found = sorted(choices.get(name, []))
            if not found:
                continue
            options = [{"set": key[0], "set_name": (cards.printing(key[0], key[1]) or {}).get("set_name") or "",
                        "collector_number": key[1], "finish": key[2], "label": _label(key), "free": free}
                       for key, free in found]
            only = options[0] if possible[name] == 1 else None
            offered[step["name"]] = {"options": options, "only": only}
        item["printing_choices"] = offered
    return answer


def reconcile(plan, pool):
    """Keep effective box records during a repack and identify the exact copies being transferred.

    Donors keep printings in box order. Each released copy can be recorded by one recipient.
    """
    donors = {move["from"] for deck in plan["decks"] for step in deck.get("steps", [])
              for move in step.get("transfers", [])}
    held = {holder.id: holder for holder in pool.in_use if holder.recorded_stale or holder.id in donors}
    released = defaultdict(Counter)
    for deck in plan["decks"]:
        holder = held.get(deck["id"])
        if holder is None or not (holder.recorded or holder.recorded_stale):
            continue
        keep = {step["name"]: step["keep"] for step in deck["steps"]}
        if holder.recorded_stale:
            # A stale record can't identify a physical copy. Keep only valid records on the
            # reviewed repack, using the same quantities the pool used to offer the transfers.
            effective = [printings.PrintingLine(count, *key) for key, count in holder.recorded.items()]
            kept = printings.trim(effective, keep)
            deck["reconciled_printings"] = printings.format_printings(kept)
        else:
            parsed = decks.parsed_stored(inventory.current().deck(holder.id))
            kept = printings.trim(printings.printings(parsed), keep)
        if holder.id not in donors:
            continue
        available = holder.recorded.copy()
        for line in kept:
            available[(printings.canonical(line.name), *line.key)] -= line.quantity
        for (name, *key), quantity in available.items():
            if quantity > 0:
                released[holder.id, name][tuple(key)] = quantity

    for deck in plan["decks"]:
        for step in deck.get("steps", []):
            for move in step.get("transfers", []):
                remaining = move["quantity"]
                copies = released.get((move["from"], step["name"]), {})
                for key, count in copies.items():
                    take = min(count, remaining)
                    if take:
                        move.setdefault("printings", []).append({
                            "set": key[0], "collector_number": key[1], "finish": key[2],
                            "quantity": take, "label": _label(key)})
                        copies[key] -= take
                        remaining -= take
                    if not remaining:
                        break
                if move.get("printings"):
                    # A revised selection can redistribute a donor's printings at the same quantity.
                    # Keep tick ids bounded even when a box contained hundreds of printings.
                    identity = sorted((row["set"], row["collector_number"], row["finish"], row["quantity"])
                                      for row in move["printings"])
                    move["printing_key"] = hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def picks(value, plan):
    """{deck id: [PrintingLine]} from the request's printings ({deck id: [{name, set,
    collector_number, finish, quantity}]}), each a card that deck pulls and one of the printings
    the plan offered it, at most the copies it pulls. Together the picks can use only
    the available copies of each printing."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ApiError(400, "printings must map deck ids to the printings chosen")
    by_id = {item["id"]: item for item in plan["decks"]}
    by_printing = Counter()
    out = {}
    for deck_id, chosen in value.items():
        item = by_id.get(deck_id)
        if item is None:
            raise ApiError(400, "printings may name only the decks in this plan")
        if not isinstance(chosen, list) or len(chosen) > MAX_PICKS:
            raise ApiError(400, f"Each deck's printings must be a list of at most {MAX_PICKS}")
        pulled = {step["name"]: step["storage"] for step in item.get("steps", []) if step.get("storage")}
        offered = item.get("printing_choices", {})
        lines, counted = [], Counter()
        for pick in chosen:
            if not isinstance(pick, dict):
                raise ApiError(400, "Each printing must be {name, set, collector_number, finish, quantity}")
            _keys(pick, ("name", "set", "collector_number", "finish", "quantity"))
            name, qty = pick["name"], pick["quantity"]
            if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
                raise ApiError(400, "A printing's quantity must be a whole number")
            if not qty:
                continue
            options = offered.get(name, {}).get("options", []) if isinstance(name, str) else []
            option = next((o for o in options if (o["set"], o["collector_number"], o["finish"])
                           == (pick["set"], pick["collector_number"], pick["finish"])), None)
            if option is None:
                raise ApiError(409, f"{name} isn't offered in that printing any more. Refresh the plan and choose again.")
            counted[name] += qty
            if counted[name] > pulled.get(name, 0):
                raise ApiError(400, f"More copies of {name} were chosen than this deck pulls from storage")
            key = (option["set"], option["collector_number"], option["finish"])
            by_printing[key] += qty
            if by_printing[key] > option["free"]:
                raise ApiError(400, f"You chose {by_printing[key]} copies of {name} ({option['label']}). "
                                    f"Storage has {option['free']}.")
            lines.append(printings.PrintingLine(qty, cards.resolve(name) or name, *key))
        if lines:
            out[deck_id] = printings.merged(lines)
    return out


def record(parsed, deck, chosen):
    """Keep the box's prior records that still fit beside incoming transfers and storage picks."""
    steps = deck.get("steps", [])
    if "reconciled_printings" in deck:
        kept = printings.parse_printings(deck["reconciled_printings"])
    else:
        try:
            kept = printings.trim(printings.printings(parsed), {step["name"]: step["keep"] for step in steps})
        except printings.DeckFileError:
            kept = []
    transfers = [printings.PrintingLine(row["quantity"], step["name"], row["set"], row["collector_number"], row["finish"])
                 for step in steps for move in step.get("transfers", []) for row in move.get("printings", [])]
    lines = printings.trim(printings.merged(kept + transfers + list(chosen)), printings.held_counts(parsed))
    if len(lines) > printings.MAX_LINES or any(line.quantity > printings.MAX_QUANTITY for line in lines):
        raise ApiError(400, f"{deck['title']}'s box would exceed the limit of {printings.MAX_LINES} recorded printings "
                            f"or {printings.MAX_QUANTITY} copies per printing. Review the box records before building.")
    printings.set_printings(parsed, lines)
