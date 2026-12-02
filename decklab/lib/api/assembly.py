"""Plans for assembling several physical decks from one card pool,
with the token cards each deck would grab (lib/tokens)."""
from collections import Counter
import csv
from functools import partial
import traceback

from decklab.lib import accessories, cards, decks, inventory, pool, spaces, tokens
from . import assembly_counters, common, guard
from .assembly_ticks import token_packing_keys
from .assembly_tokens import row_pictures, with_pictures
from .carddata import _require_cards
from .common import ApiError, _keys, _parse_body, _public, _scrub
from .library import _deck_sections
from . import assembly_sections
from .opponents import add_usual_opponents, usual_opponent_ids

MAX_DECKS = 12
OTHER_COLLECTION = "You can only pack decks in your own collection."


TOKEN_UNAVAILABLE = "Token data is being rebuilt; refresh in a minute."
TOKEN_FAILED = "Tokens couldn't be worked out; the server log has the details."
TOKEN_NOTE = tokens.NOTE + " Packing ticks don't reserve or change inventory."
TOKEN_PLAN_NOTE = "Keep these in one pile: one card shows one face at a time."
TOKEN_SOURCE_FAILED = "The token cards couldn't be read."


def _deck_tokens(deck_id, version, sections, inv, inc, held=None):
    """tokens.cached_deck_tokens for one list, as the deck page and the plan
    show it: {"unavailable": ...} while the card index is missing or being
    rebuilt, {"error": ...} (logged) when anything else goes wrong. held is
    what other built decks pack (tokens.reserve.held_elsewhere)."""
    try:
        if held:
            return tokens.cached_deck_tokens(deck_id, version, sections, inv, inc, held)
        return tokens.cached_deck_tokens(deck_id, version, sections, inv, inc)
    except RuntimeError:
        return {"unavailable": TOKEN_UNAVAILABLE}
    except Exception:           # the page still shows; the log has the details
        common._log(f"The tokens of {deck_id} ({version}) couldn't be worked out:\n" + traceback.format_exc())
        return {"error": TOKEN_FAILED}


def _token_sources(space):
    """(owned token cards, pending token rows, failed, dice sources). Tokens are always optional, so a read
    that fails is logged and the plan carries on with no token cards: failed says to show every
    deck's tokens as unavailable rather than as none owned."""
    try:
        inv = tokens.read(space=space)
        incoming = tokens.incoming()[0] if space == spaces.HOME else []
        source = inv, incoming, False
    except Exception:
        common._log("The token cards couldn't be read for the plan:\n" + traceback.format_exc())
        source = tokens.Inventory(), [], True
    return *source, assembly_counters.read_sources(space)


def _participant_tokens(deck_id, version, sections, sources, holds):
    """A participant's "tokens": _deck_tokens with its packing keys and tile pictures. Whatever
    goes wrong here leaves that deck's tokens {"error": ...}, never a plan that can't be built."""
    inv, incoming, failed, _ = sources
    if failed or holds is None or any(hold.get("error") for hold in holds.values()):
        return {"error": TOKEN_FAILED}
    try:
        found = _deck_tokens(deck_id, version, sections, inv, incoming,
                             tokens.reserve.held_elsewhere(holds, deck_id))
        return with_pictures(token_packing_keys(found, inv.rows), inv.rows)
    except Exception:
        common._log(f"The tokens of {deck_id} ({version}) couldn't be shown:\n" + traceback.format_exc())
        return {"error": TOKEN_FAILED}


def _token_summary(participants, sources, holds):
    """The plan's whole-plan token fields, which never stop it: on a failure the lists are empty
    and token_problems says so in one line."""
    inv, _, failed, dice = sources
    answer = {"token_plan": [], "token_plan_note": TOKEN_PLAN_NOTE, "tokens": [], "token_note": TOKEN_NOTE,
              "token_problems": [TOKEN_SOURCE_FAILED] if failed else _scrub(inv.problems)}
    try:
        if holds is not None and not any(hold.get("error") for hold in holds.values()):
            answer["token_plan"] = _token_plan(participants, inv, holds)
        answer["tokens"] = [{**row, "quantity": int(row["quantity"]), "key": str(line), **row_pictures(row)}
                            for row, line in zip(inv.rows, inv.lines)]
    except Exception:
        common._log("The plan's token cards couldn't be listed:\n" + traceback.format_exc())
        answer.update(token_plan=[], tokens=[], token_problems=[TOKEN_SOURCE_FAILED])
    answer["counters"] = assembly_counters.summary(participants, dice)
    return answer


def held_tokens(inv, space=spaces.HOME):
    """Packed holders with private titles redacted for this request, or None on read failure.

    Quantities stay available to public inventory readers; product identities remain home's.
    """
    try:
        found = tokens.reserve.holds(inv, space)
        from . import guard
        from .inventory_views import named_holder
        sees = guard.deck_reader()
        return {holder: hold if named_holder(holder, sees) else
                dict(hold, title=guard.hidden_deck(holder), link=None)
                for holder, hold in found.items()}
    except Exception:
        common._log("The packed token cards couldn't be worked out:\n" + traceback.format_exc())
        return None


def _token_plan(participants, inv, holds):
    """[{row, front, back, quantity, available, wanted_by: [{deck, title, token, side}]}]:
    the owned token cards that two or more of the selected decks would grab
    (a ready or check need's cards, or a differing need's first stand-in, as
    the plan's ticks say), in tokens.csv order. Nothing is shared out."""
    wanted = {}
    for item in participants:
        result = item.get("tokens") or {}
        for need in result.get("needs", []):
            if need["state"] in ("ready", "check"):
                grabbed = need["cards"]
            elif need["state"] == "differs":
                grabbed = [s for s in need["stand_ins"] if not s.get("close")][:1]
            else:
                grabbed = []
            for card in grabbed:
                wanted.setdefault(card["row"], []).append({"deck": item["id"], "title": item["title"],
                                                           "token": need["name"], "side": card["side"]})
    from decklab.lib.tokens.products import holder_id
    selected = {holder_id(item["id"]) for item in participants}
    packed_elsewhere = Counter()
    for holder, hold in holds.items():
        if holder not in selected:
            packed_elsewhere.update(hold["rows"])
    plan = []
    for index in sorted(wanted):
        if len({w["deck"] for w in wanted[index]}) < 2:
            continue
        row = inv.rows[index]
        quantity = int(row["quantity"])
        plan.append({"row": index, "front": row["front"], "back": row["back"], "quantity": quantity,
                     "available": max(0, quantity - packed_elsewhere[index]), "wanted_by": wanted[index]})
    return plan


def _sleeve_notes(participants):
    """[{"sleeves": label, "decks": [{"id", "title"}], "note"}]: the selected decks (and products)
    that are in one accessory's sleeves, one entry per design two or more different holders share. One
    design may sleeve several decks, so this is a note for the table, never a block: their cards look
    alike from the back. A holder is counted once (its kit's holder and title), so two decks of one
    intact product, which are in its one design of sleeves anyway, are one entry and never a note on
    their own. Only decks whose kit the viewer sees count (their "kit" isn't None)."""
    shared = {}
    for item in participants:
        kit = item.get("kit") or {}
        sleeves = kit.get("sleeves")
        if sleeves and sleeves.get("state") == "linked":
            entry = shared.setdefault(sleeves["id"], {"sleeves": sleeves["label"], "decks": []})
            holder = kit.get("holder") or item["id"]
            if all(d["id"] != holder for d in entry["decks"]):
                entry["decks"].append({"id": holder, "title": kit.get("title") or item["title"]})
    out = []
    for entry in shared.values():
        if len(entry["decks"]) < 2:
            continue
        titles = accessories._and(d["title"] for d in entry["decks"])
        entry["note"] = (f"{titles} are {'both' if len(entry['decks']) == 2 else 'all'} in {entry['sleeves']} "
                         f"sleeves: their cards look the same from the back, so keep each deck's cards together.")
        out.append(entry)
    return out


def _kit(summary, sections, inv, usage, owners=None):
    """(sleeves, kit) for a participant: accessories.kit() for the selected
    version's list (a product's for the whole product, as its sleeves cover
    every deck in it; None when it can't be worked out) and its sleeves as
    words: the accessory's label, older free text as written, or "Not
    recorded" ("Not recorded for this product")."""
    missing = "Not recorded for this product" if summary["id"].startswith(("product/", "pairing/")) else "Not recorded"
    try:
        from .accessories import read_kit
        kit = read_kit(summary["id"], sections, inv=inv, usage=usage, owners=owners)
    except Exception:           # the plan still works; the log has the details
        common._log("The assembly plan's accessories couldn't be worked out:\n" + traceback.format_exc())
        return missing, None
    return (kit["sleeves"]["label"] if kit["sleeves"] else missing), kit


def packing_space(profile=False):
    """The collector's editable inventory. An unnamed trusted script uses home."""
    viewer = guard.viewer()
    if profile is False:
        profile = viewer
    elif not guard.script() and (viewer or {}).get("id") != (profile or {}).get("id"):
        raise ApiError(403, OTHER_COLLECTION)
    space = (profile or {}).get("space") or spaces.HOME
    guard.require_space_write(profile, "collection.edit", space)
    return space


def _check_selection_space(deck_id, space):
    # Refuse a foreign id without resolving its list, even when the deck is Public.
    try:
        selected_space, _, _ = spaces.split_deck_id(deck_id)
    except ValueError:
        raise ApiError(400, "Bad deck id") from None
    if selected_space != space or spaces.space_of(inventory.resolve_deck_id(deck_id)) != space:
        raise ApiError(403, OTHER_COLLECTION)


def assembly_view(deck=None, version="target"):
    """GET /api/assembly, optionally preselect a deck and version.

    Each deck in the plan has "sleeves" (words for its sleeves), "kit"
    (accessories.kit() for the selected version; a product's covers the whole
    product) and "sleeves_need" (the kit's need; "need" is card counts),
    all three None for a visitor who may not see the deck's owner's
    accessories (guard.sees_kit). "sleeve_notes" (_sleeve_notes) says which
    selected decks share one design of sleeves: a note, not a block.

    Each deck also has "tokens": tokens.deck_tokens for the selected version
    (see _deck_tokens for when it's {"unavailable"} or {"error"}). The answer
    has "token_plan" (_token_plan: token cards two or more selected decks
    would grab) with "token_plan_note", "tokens" (every owned token card, its
    quantity an int, "key" the line it starts on in tokens.csv and its
    assembly_tokens.row_pictures fields) with "token_note", and "token_problems"
    (tokens.csv rows that can't be read). Tokens are always optional: when they
    can't be read the plan still works, with every deck's tokens {"error"}
    (_token_sources). The card or stand-in a need's tile shows has its pictures,
    and a need with no "image" an "example" (assembly_tokens.with_pictures).

    "cards" is {name: card JSON} for the cards the plan names (_plan_cards),
    for its pictures and the card viewer. Each deck's "finishes" maps exact
    card names to [{finish, quantity}] from that selected list, including
    basics. These describe the list, not physical copies allocated from
    storage, other decks or returns; allocation remains by card name.

    A held_elsewhere row may include optional intact_product {id, title, deck_id}:
    an owned/intact product with a verified readable deck route, never permission to move it.

    Selected participants also carry optional canonical Planned/library "colors" from the
    summary already read, independent of the selected list/physical recipe. None is unknown;
    [] is known colourless. No extra deck or inventory read is made for that decoration.

    A selected built ordinary deck has "take_apart": the current physical snapshot (or
    legacy built list), all sections and installed markers, packed token cards and visible kit.
    It supplies the deck SHA for an ordinary explicit status save; no checklist read changes it.

    "storage_locations" (assembly_locations, E8-S22) says where the cards pulled from storage or
    put back are kept, from this collection's recorded locations.

    The plan and its deck choices use the viewer's own editable collection."""
    space = packing_space()
    if deck:
        _check_selection_space(deck, space)
    _require_cards()
    try:
        # One inventory snapshot: the request's (server_http pins one per request).
        summaries = decks.list_decks(only_space=space)
        opponents = usual_opponent_ids(summaries, include_pairings=space == spaces.HOME)
        pairings = {deck_id: ids for deck_id, ids in opponents.items() if deck_id.startswith("pairing/") and ids}
        if pairings:
            summaries.extend(item for item in decks.beginner_box_pairings() if item["id"] in pairings)
        add_usual_opponents(summaries, opponents)
        choices = [{key: item.get(key) for key in ("id", "title", "versions", "status", "error", "usual_opponents")}
                   for item in summaries if not item.get("trial")]  # trial precons cannot be packed
        for choice in choices:
            choice["sideboards"] = {}
            if choice["id"].startswith(("product/", "pairing/")):
                continue
            for selected_version in choice.get("versions") or []:
                try:
                    choice["sideboards"][selected_version] = assembly_sections.sideboard_choices(
                        decks.load_deck(choice["id"], selected_version))
                except (decks.DeckFileError, decks.DeckNotFound, OSError):
                    pass
        # Older links may name the archived list. Open the current plan; the
        # box check and take-apart projections still use the recorded contents.
        selected = [{"id": deck, "version": "target" if version == "owned" else version}] if deck else []
        answer = _preview(selected)
        answer["choices"] = choices
        answer["usual_opponents"] = pairings
        return answer
    except (ValueError, OSError, csv.Error) as error:
        raise ApiError(409, f"The assembly plan couldn't be read: {_public(error)}") from None


def assembly_preview(body):
    """POST /api/assembly/preview {decks:[{id,version}]}: no files are written."""
    data = _parse_body(body)
    _keys(data, ("decks",), ("profile",))
    from .settings import _writer
    profile = _writer(data) if "profile" in data else guard.viewer()
    try:
        return _preview(data["decks"], profile=profile)
    except (ValueError, OSError, csv.Error) as error:
        raise ApiError(409, f"The assembly plan couldn't be read: {_public(error)}") from None


def _preview(selected, profile=False):
    space = packing_space(profile)
    profile = guard.viewer() if profile is False else profile
    if not inventory.is_pinned():
        with inventory.pinned():
            return _preview_in_space(selected, profile, space)
    return _preview_in_space(selected, profile, space)


def _preview_in_space(selected, profile, space):
    if not isinstance(selected, list) or len(selected) > MAX_DECKS:
        raise ApiError(400, f"Choose up to {MAX_DECKS} decks")
    for choice in selected:
        if not isinstance(choice, dict):
            raise ApiError(400, "Each selected deck needs an id and version")
        _keys(choice, ("id", "version"), ("sideboard", "prefer"))
        _check_selection_space(choice["id"], space)
    _require_cards()
    p, participants, aliases, unresolved = pool.for_space(space), [], set(), {}
    pictured = {}               # a name as a list writes it -> its first line, for the plan's pictures
    selections, recipes = [], {}
    inv = usage = None
    token_sources = _token_sources(space)
    token_holds = held_tokens(token_sources[0], space)
    owners = guard.accessory_readers(profile)
    sees = owners is None or bool(owners)
    if selected and sees:
        inv = accessories.read()
        usage = accessories.holders(inv)
    for choice in selected:
        summary, intended = _deck_sections(choice["id"], choice["version"])
        if summary.get("space", spaces.HOME) != space:
            raise ApiError(403, OTHER_COLLECTION)
        if summary.get("trial"):
            raise ApiError(400, "A trial deck cannot be packed.")
        sections = assembly_sections.recipe(choice, summary, intended)
        normalized = {"id": summary["id"], "version": choice["version"]}
        if "sideboard" in choice:
            normalized["sideboard"] = {name: qty for name, qty in sorted(choice["sideboard"].items()) if qty}
        if "prefer" in choice:
            normalized["prefer"] = choice["prefer"]
        selections.append(normalized)
        recipes[summary["id"]] = sections
        own_ids = pool.self_ids(summary["id"])
        if aliases & own_ids:
            raise ApiError(400, "A physical deck or product half can be selected only once")
        aliases.update(own_ids)
        need = pool._count_sections(sections, summary["title"], unresolved)
        held = Counter()
        for item in p.in_use:
            if item.id in own_ids:
                held.update(item.cards)
        basics, finishes = Counter(), {}
        stored = inventory.current().deck(summary["id"])
        parsed = None
        current_basics = Counter()
        if stored is not None:
            from decklab.lib.decks import assembled
            parsed = decks.parsed_stored(stored)
            for lines in assembled.sections(parsed).values():
                for line in lines:
                    if decks.is_basic_land(line.name):
                        current_basics[line.name] += line.quantity
        for lines in sections.values():
            for line in lines:
                pictured.setdefault(line.name, line)
                name = line.name if decks.is_basic_land(line.name) else cards.resolve(line.name)
                finishes.setdefault(name or line.name, Counter())[line.finish or ""] += line.quantity
                if name and decks.is_basic_land(name):
                    basics[name] += line.quantity
        shown = sees and guard.sees_kit(summary, owners)
        sleeves, kit = _kit(summary, sections, inv, usage, owners) if shown else (None, None)
        from .assembly_takeapart import project as take_apart
        checklist = take_apart(parsed, stored, kit, profile)
        participants.append({"id": summary["id"], "title": summary["title"], "version": choice["version"],
                             "colors": list(summary["colors"]) if isinstance(summary.get("colors"), list) else None,
                             "rename_version": stored.rename_version if stored is not None else 0,
                             "assembly_key": assembly_sections.task_key(parsed, normalized, sections),
                             "build_scope": assembly_sections.scope(sections, intended),
                             "basic_returns": [{"name": name, "quantity": qty}
                                               for name, qty in sorted((current_basics - basics).items())],
                             "sleeves": sleeves, "kit": kit, "sleeves_need": kit["need"] if kit else None,
                             "tokens": _participant_tokens(summary["id"], choice["version"], sections,
                                                           token_sources, token_holds),
                             "need": need, "current": held,
                             "basics": [{"name": name, "quantity": qty}
                                        for name, qty in sorted((basics - current_basics).items())],
                             "finishes": {name: [{"finish": finish, "quantity": qty} for finish, qty in counts.items()]
                                          for name, counts in finishes.items()},
                             "steps": [], "returns": []})
        if checklist is not None:
            participants[-1]["take_apart"] = checklist
            from .box_check import project as box_check
            checked = box_check(parsed, stored, checklist, profile)
            if checked is not None:
                participants[-1]["box_check"] = checked
    from . import assembly_preferences
    selections, priorities = assembly_preferences.normalize(selections, participants)
    from .assembly_markers import plan_standins
    answer = plan_standins(p, participants, aliases, unresolved, profile,
                          partial(plan_counts, priorities=priorities), priorities=priorities)
    answer["space"] = space
    if space == spaces.HOME:
        from .assembly_products import annotate
        answer = annotate(answer, p, inventory.current())
    from . import assembly_printings
    assembly_printings.reconcile(answer, p)
    from . import box_check_printings
    answer = box_check_printings.annotate(answer, p, inventory.current())
    answer["selections"] = selections
    empty_main = [item["title"] for item in answer["decks"] if not recipes[item["id"]].get("Deck")]
    if empty_main:
        answer["ready"] = False
        answer["list_issue"] = "Add main-deck cards to " + ", ".join(empty_main) + " before building."
    from .assembly_intent import project
    for item in answer["decks"]:
        item["returns"].extend(item.pop("basic_returns", []))
        item["build_scope"]["return_count"] = sum(row["quantity"] for row in item["returns"])
        stored = inventory.current().deck(item["id"])
        if stored is not None:
            parsed = decks.parsed_stored(stored)
            intent = project(parsed, p, version=item["version"], sections=recipes[item["id"]],
                             standins=item.get("standins", {}).get("rows", []))
            item["remaining_intent"] = intent["remaining"] if intent else []
    answer["rename_versions"] = {item["id"]: item["rename_version"] for item in participants}
    answer["assembly_keys"] = {item["id"]: item["assembly_key"] for item in participants if item.get("assembly_key")}
    answer["cards"] = _plan_cards(answer, answer["decks"], pictured)
    if any(item.get("box_check") is not None for item in answer["decks"]):
        # Separate representative art: intended printing choices cannot certify the cards in a box.
        names = {row["name"] for item in answer["decks"]
                 for section in item.get("take_apart", {}).get("sections", {}).values()
                 for row in section if row["name"] is not None}
        answer["box_check_cards"] = _plan_cards({"rows": [{"name": name} for name in sorted(names)]}, [], {})
    answer["sleeve_notes"] = _sleeve_notes(participants)
    answer.update(_token_summary(participants, token_sources, token_holds))
    from .assembly_locations import annotate as locate
    locate(answer, inventory.current())
    from .assembly_completion import decorate
    answer = decorate(answer, selections, profile)
    answer = assembly_printings.annotate(answer, p)
    from .assembly_takealong import project as take_along
    answer["take_along"] = take_along(answer, inv, profile, dice=token_sources[3])
    from .assembly_checklist import plan_key
    answer["plan_key"] = plan_key(answer)
    return answer


def _plan_cards(answer, participants, pictured):
    """{name: card JSON} (card_lookup._line_json's "card") for every card the plan names (its rows,
    each deck's returns and basics), in the printing the first list naming it gives, so the packing
    plan can show pictures and open them in the card viewer. A name with no card data is left out."""
    from .card_lookup import _line_json
    by_name = {}
    for written, line in pictured.items():
        exact = cards.resolve(written) or written
        by_name.setdefault(exact, line)
        by_name.setdefault(written, line)
    names = {row["name"] for row in answer["rows"]}
    for item in participants:
        names.update(r["name"] for r in item["returns"])
        names.update(b["name"] for b in item["basics"])
        names.update(row["for"] for row in item.get("standins", {}).get("needs", []))
    out = {}
    for name in sorted(names):
        line = by_name.get(name) or decks.DeckLine(1, name)
        try:
            card = _line_json(line, "Deck", [])["card"]
            if card:
                indexed = cards.card(card["name"])
                # Lands are stored by the mana they make: rainbow lands can have no colour identity.
                card["produced_mana"] = list((indexed or {}).get("produced_mana", []))
        except Exception:       # a picture is never worth failing the plan for
            card = None
        if card:
            out[name] = card
    return out


def plan_counts(p, participants, aliases, unresolved, *, priorities=None):
    """Allocate each physical copy once, keeping existing participant copies first.

    Nonparticipants remain reserved. Released participant cards can move between
    selected decks; leftovers are returned to storage. Incoming copies can only
    cover a wait step, never make a plan ready to assemble now.
    """
    names = set()
    for participant in participants:
        names.update(participant["need"])
        names.update(participant["current"])
    rows, warnings = [], list(p.warnings)
    if inventory.pinned_stale():
        warnings.append("These are the last recorded collection counts. Reconnect before confirming this build.")
    unchecked = {}
    unknown = set(p.unresolved) | set(unresolved)
    for name in sorted(names):
        incoming = sum(qty for _, qty in p.on_the_way.get(name, []))
        owned = max(0, p.owned[name] - incoming)
        holders = [item for item in p.in_use if item.cards[name]]
        all_held = sum(item.cards[name] for item in holders)
        elsewhere = [{"id": item.id, "title": item.title, "quantity": item.cards[name]}
                     for item in holders if item.id not in aliases]
        if all_held > owned:
            warnings.append(f"{name}: built allocations need {all_held} copies but only {owned} are physically owned")
        if not cards.card(name):
            unknown.add(name)
        storage = max(0, owned - all_held)
        from .assembly_preferences import allocate
        allocated = allocate(name, participants, storage, incoming, (priorities or {}).get(name))
        aggregate = {"name": name, "need": 0, "owned_now": owned, "kept": 0, "from_storage": 0,
                     "transfers": [], "waiting": 0, "missing": 0, "held_elsewhere": elsewhere,
                     "incoming_from": [{"source": source, "quantity": qty}
                                       for source, qty in p.on_the_way.get(name, [])]}
        for item, step in zip(participants, allocated["steps"]):
            if step is None:
                continue
            item["steps"].append({**step, "resolved": name not in unknown})
            for key, source in (("need", "need"), ("kept", "keep"), ("from_storage", "storage"),
                                ("waiting", "waiting"), ("missing", "missing")):
                aggregate[key] += step[source]
        aggregate["transfers"] = allocated["transfers"]
        if aggregate["from_storage"] or aggregate["waiting"] or aggregate["missing"]:
            # Kept cards and transfers within the plan can be checked during the repack.
            unchecked.update((holder.id, holder.title) for holder in holders
                             if holder.provisional and holder.id not in aliases)
        for item, quantity in zip(participants, allocated["returns"]):
            if quantity:
                item["returns"].append({"name": name, "quantity": quantity})
        if aggregate["need"]:
            rows.append(aggregate)
    warnings.extend(f"Check the physical count in {title} before relying on its reserved copies."
                    for title in unchecked.values())
    totals = {key: sum(row[key] for row in rows) for key in ("need", "kept", "from_storage", "waiting", "missing")}
    totals["transfers"] = sum(transfer["quantity"] for row in rows for transfer in row["transfers"])
    confirmed = not unknown and not warnings
    return {"decks": [{key: value for key, value in item.items() if key not in ("need", "current")}
                       for item in participants], "rows": rows, "totals": totals,
            "ready": bool(participants) and confirmed and not totals["waiting"] and not totals["missing"],
            "counts_confirmed": confirmed, "unresolved": sorted(unknown), "warnings": _scrub(warnings),
            "note": "Checking cards saves your checklist. Mark as built saves the assembled lists; "
                    "other built decks stay reserved."}
