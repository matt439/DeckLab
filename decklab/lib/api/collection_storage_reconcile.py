"""Plan storage audit choices against the locked physical inventory. Counts refer to loose copies."""
from collections import defaultdict

from decklab.lib import cards, inventory
from decklab.lib.inventory import rules
from decklab.lib.inventory.model import CardRow
from decklab.lib.state.collection_audits import token_key

from . import collection_storage_sections as sections
from .collection_edit import _picture_key, _printing_problem
from .common import ApiError


def _new_location(section, divider, destination):
    # The default container can already file this printing in the selected
    # divider. Otherwise use a qualified, round-trippable location.
    for location in ("", ", ".join(filter(None, (section["container"], section["place"])))):
        try:
            location = rules.clean_location(location)
        except ValueError:
            continue
        if destination(location, divider)["id"] == section["id"]:
            return location
    return None


def _plan_rows(snapshot, space, setup, section, differences):
    sources = defaultdict(list)
    for row in snapshot.collection(space).rows:
        sources[_picture_key(row)].append(row)
    for row in snapshot.token_set(space).rows:
        sources[token_key(row)].append(row)
    listed = {row["key"]: row for row in section["rows"]}
    locations = snapshot.locations_of(space)
    destination, _ = sections._filing(setup["storage"], {section["id"]})
    options = {}
    new_locations = {}
    for diff in differences:
        key = diff.get("key")
        if not key:
            continue
        token = key.startswith("token-")
        matches = sources.get(key, [])
        owned = sum(row.qty for row in matches)
        new = owned + diff["observed"] - diff["expected"]
        existing = listed.get(key, {})
        blocked = None
        if diff["expected"] != existing.get("quantity", 0):
            blocked = "The recorded loose count changed. Count this section again."
        elif diff.get("estimated") or existing.get("estimated"):
            blocked = "The loose quantity is an estimate. Confirm the printings packed in deck boxes first."
        elif not token and len(matches) > 1:
            blocked = "Several collection rows share this printing key. Review the collection rows first."
        elif token and len(matches) != 1:
            blocked = "The token count does not identify one physical token row. Review the token copies."
        elif not 0 <= new < 2**31:
            blocked = "This change would put the owned quantity outside the supported range."
        elif not token and key not in listed:
            divider = sections._divider(cards.card(diff["name"]))
            if matches:
                location = locations.get(rules.ident(matches[0]), "")
                if destination(location, divider)["id"] != section["id"]:
                    blocked = "This printing is filed elsewhere. Check its storage location before changing the total."
            else:
                location = _new_location(section, divider, destination)
                if location is None:
                    blocked = "This printing belongs under a different storage divider. Check where it is filed."
                else:
                    new_locations[key] = location
        options[key] = {"owned": owned, "next_owned": new, "blocked": blocked}
    return options, sources, new_locations


def review_options(snapshot, space, setup, section, differences):
    """Show the quantity change and any obstacle for each exact difference."""
    return _plan_rows(snapshot, space, setup, section, differences)[0]


def _adjust(rows, counts, key):
    for row in rows:
        quantity = counts.get(key(row))
        if quantity is None:
            yield row
        elif quantity:
            yield row.replace(quantity=quantity)


def _loose(snapshot, space, setup, section):
    with inventory.pinned(snapshot):
        found, excluded = sections.build(space, setup, {section["id"]})
    return ({(s["id"], row["key"]): (row["quantity"], row["estimated"])
             for s in found for row in s["rows"]}, excluded)


def apply_choices(snapshot, space, setup, section, differences, choices):
    """Return the proposed inventory with only the scanned differences applied."""
    if snapshot.stale or not setup["ready"] or not section["auditable"]:
        raise ApiError(409, "Reload this section before accepting a storage count.")
    wanted = {key for key, choice in choices.items() if choice == "scanned"}
    if not wanted:
        return snapshot
    options, sources, new_locations = _plan_rows(snapshot, space, setup, section, differences)
    if wanted - options.keys():
        raise ApiError(409, "Identify the exact printing or token row before changing its owned quantity.")
    after = snapshot
    new_cards = []
    locations = {}
    card_counts, token_counts = {}, {}
    expected, excluded = _loose(snapshot, space, setup, section)
    for diff in differences:
        key = diff.get("key")
        if key not in wanted:
            continue
        option = options[key]
        if option["blocked"]:
            raise ApiError(409, f"{diff['name']}: {option['blocked']}")
        qty = option["next_owned"]
        if key.startswith("token-"):
            token_counts[key] = qty
        elif key in sources:
            card_counts[key] = qty
        else:
            printing = cards.printing(diff["set"], diff["collector_number"])
            if (not printing or _printing_problem(printing, diff)
                    or cards.resolve(printing["name"]) != cards.resolve(diff["name"])):
                raise ApiError(409, "The printing details changed. Check the card again.")
            row = CardRow.make(name=printing["name"], set=diff["set"], collector_number=diff["collector_number"],
                               finish=diff["finish"], quantity=qty)
            new_cards.append(row)
            locations[rules.ident(row)] = new_locations[key]
        identity = (section["id"], key)
        if diff["observed"]:
            expected[identity] = (diff["observed"], False)
        else:
            expected.pop(identity, None)
    if card_counts or new_cards:
        after = after.with_collection(space, [*_adjust(after.collection(space).rows, card_counts, _picture_key), *new_cards])
        if locations:
            after = after.with_locations(space, {**after.locations_of(space), **locations})
    if token_counts:
        after = after.with_tokens(space, _adjust(after.token_set(space).rows, token_counts, token_key))
    # Allocating remaining printings to built decks can move holds between
    # printings. Rebuild on a non-cacheable snapshot before saving anything.
    preview = after.replace(revision=snapshot.revision + inventory.PREVIEW)
    actual, new_excluded = _loose(preview, space, setup, section)
    if actual != expected or new_excluded != excluded:
        raise ApiError(409, "These changes would also affect packed cards, estimated printings or another section. "
                       "Check the recorded locations and box printings before accepting those counts.")
    return after
