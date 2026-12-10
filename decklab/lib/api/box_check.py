"""Physical card counts and saved box checks for ordinary built decks.

Home and member deck pages can audit their own space's physical copies by name.
An auditor can save a date and explicitly chosen printing details.
"""
from collections import Counter
from datetime import date
import hashlib
import json
import re

from decklab.lib import cards, decks, inventory
from decklab.lib.decks import assembled, boxcheck, printings

from . import assembly_takeapart, collection, deck_aliases, guard
from .carddata import _require_cards
from .commits import _conflict, _deck_file, _parse_file, _stored
from .common import ApiError, _keys, _parse_body, _public
from .saving import _deck_refused, apply_op
from .settings import _writer

SHA = re.compile(r"[a-f0-9]{64}")


def _box_check_today():
    return date.today().isoformat()


def recipe_sha256(version, sections):
    """Bind row indices to these exact canonical names, roles, quantities and section order."""
    value = json.dumps({"version": version, "sections": sections}, ensure_ascii=False,
                       sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def resume_key(deck, stored, recipe):
    """Keep a local count bound to the same box across nonphysical deck edits."""
    value = json.dumps([stored.id, stored.rename_version, assembled.generation(deck), recipe],
                       ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def project(deck, stored, checklist, profile=False):
    """Build-decks metadata after its existing physical-content and inventory guards."""
    if deck is None or stored is None or deck.kind not in decks.KINDS or deck.status != "built":
        return None
    profile = guard.viewer() if profile is False else profile
    if not guard.allowed(profile, "cards.audit", stored.space) or not guard.sees_deck(deck, profile):
        return None
    available = checklist is not None and checklist.get("available") is True
    reason = (checklist.get("reason") if checklist else None) if not available else None
    recipe = recipe_sha256(checklist["version"], checklist["sections"]) if available else None
    return {"expect": stored.sha256, "checked_on": boxcheck.checked_on(deck), "editable": available,
            **({"provisional": True} if available and assembled.provisional(deck) else {}),
            **({"scan": collection.scan_flag()} if available else {}),
            "why_not": reason or (None if available else "You cannot record a box check for this deck."),
            "recipe_sha256": recipe, "resume_key": resume_key(deck, stored, recipe) if available else None}


def box_view(deck_id):
    """GET /api/deck/box-check: the one built box being audited, without the packing plan."""
    from . import box_check_printings
    from .library import _load_pool

    deck_id = deck_aliases.canonical_id(deck_id)
    kind, slug, path = _deck_file(deck_id)
    stored = _stored(deck_id)
    profile = guard.viewer()
    guard.require(profile, "cards.audit", stored.space)
    deck = _parse_file(stored.data, kind, slug, path, stored.id)
    if deck.status != "built":
        raise ApiError(400, "Only a built deck has a physical box to check.")
    _require_cards()
    checklist = assembly_takeapart.project(deck, stored, None, profile)
    item = {"id": deck_id, "title": deck.title, "completion": {"status": deck.status},
            "take_apart": checklist, "box_check": project(deck, stored, checklist, profile)}
    answer = {"decks": [item], "selections": [{"id": deck_id, "version": "target"}], "today": _box_check_today()}
    return box_check_printings.annotate(answer, _load_pool([], stored.space), inventory.current())


def _exact_name(name):
    try:
        exact = assembly_takeapart._name(name)
    except (*cards.INDEX_ERRORS, decks.DeckFileError):
        raise ValueError("Extra cards need exact recognized card names; check the name before recording them.") from None
    if exact != name:
        raise ValueError("Use the card's exact name for extra cards; check capitalization and the full card name.")
    return exact


def checked(data, profile):
    """The guarded, receipt-bound box check a write is about: (stored, deck, version, sections, recipe, result).

    Both the original text and canonical recipe receipts must match before row indices
    are interpreted; result is boxcheck.compare's answer."""
    kind, slug, path = _deck_file(data["id"])
    stored = _stored(data["id"], viewer=profile, action="cards.audit")
    guard.require(profile, "cards.audit", stored.space)
    deck = _parse_file(stored.data, kind, slug, path, stored.id)
    if not isinstance(data["expect"], str) or not SHA.fullmatch(data["expect"]):
        raise ApiError(400, "expect must be the full deck hash from the physical checklist")
    if data["expect"] != stored.sha256:
        raise _conflict(stored.id, deck.title, viewer=profile)
    if deck.status != "built":
        raise ApiError(400, "Only a built deck has a physical box to check.")
    _require_cards()
    try:
        version, sections = physical(deck)
    except (ValueError, decks.DeckFileError) as error:
        raise ApiError(409, "The saved physical build cannot be checked: " + _public(error)) from None
    except cards.INDEX_ERRORS:
        raise ApiError(503, "The local card data cannot be checked. Try again when it is ready.") from None
    recipe = recipe_sha256(version, sections)
    if not isinstance(data["recipe_sha256"], str) or not SHA.fullmatch(data["recipe_sha256"]):
        raise ApiError(400, "recipe_sha256 must be the physical recipe hash from the checklist")
    if data["recipe_sha256"] != recipe:
        raise ApiError(409, "The physical checklist changed. Refresh the plan before saving this box check.")
    try:
        result = boxcheck.compare(sections, data["rows"], data["extras"], canonical_name=_exact_name)
    except (ValueError, decks.DeckFileError) as error:
        raise ApiError(400, _public(error)) from None
    return stored, deck, version, sections, recipe, result


def physical(deck):
    """(version, physical rows) of a built deck's saved physical build, as the take-apart checklist reads it."""
    assembled.get(deck)
    assembled.generation(deck)
    decks.token_cards(deck)  # Match the existing take-apart checklist's physical-metadata validity.
    version = assembled.version(deck)
    return version, assembly_takeapart._physical_rows(deck, assembled.sections(deck), version)


def scan_audit(deck, warnings):
    """An own-space, read-only count sheet for the entire box, independent of the displayed list."""
    if deck is None or deck.status != "built" or deck.kind not in decks.KINDS:
        return None
    if not guard.allowed(guard.viewer(), "cards.audit", deck.space):
        return None
    try:
        _, sections = physical(deck)
    except cards.INDEX_ERRORS:
        warnings.append("The physical deck list could not be read for a scan audit. Check the saved build and card data.")
        return None
    names, markers = Counter(), Counter()
    for rows in sections.values():
        for row in rows:
            if row["name"] is None:
                markers[row["for"]] += row["quantity"]
            else:
                names[row["name"]] += row["quantity"]
    return {"scan": collection.scan_flag(), "rows": [{"name": name, "quantity": qty} for name, qty in sorted(names.items())]
            + [{"name": f"Unspecified stand-in for {target}", "quantity": qty, "manual": True}
               for target, qty in sorted(markers.items())]}


def save_box_check(body):
    """POST /api/deck/box-check {profile,id,expect,recipe_sha256,rows,extras,printings?}.

    rows enumerate every server-derived physical section row exactly once, with the
    observed quantity. extras name additional cards explicitly. Both original text and
    canonical recipe receipts must match before row indices are interpreted. A save
    records Box checked and the printings chosen. A matching count for a provisional
    box confirms its existing physical recipe. Discrepancies are returned for review.
    """
    data = _parse_body(body)
    profile = _writer(data)
    _keys(data, ("profile", "id", "expect", "recipe_sha256", "rows", "extras"), ("printings",))
    stored, deck, _version, sections, recipe, result = checked(data, profile)
    from . import box_check_printings
    picks = box_check_printings.chosen(data.get("printings"))
    box_check_printings.require_observed(picks, sections, data["rows"], data["extras"])
    try:
        checked_on = _box_check_today()
        boxcheck.record_date(deck, checked_on)
        confirmed = assembled.provisional(deck) and not result["missing"] and not result["extra"]
        owned = printings.capacity(inventory.current().collection(stored.space).rows) if picks else {}
        printings_changed = box_check_printings.apply(deck, picks, owned)
        text = decks.render_deck_file(deck)
    except (ValueError, decks.DeckFileError) as error:
        raise ApiError(400, _public(error)) from None
    # A same-day check still verifies its original SHA under the normal write lock.
    # An unchanged deck.save creates neither a row change nor another audit/revision.
    # Printing choices go in the same save, checked as any Printings in box save is.
    params = {"deck_id": stored.id, "text": text, "base_sha256": stored.sha256}
    if picks:
        params["reviewed_printings"] = list(picks)
    if confirmed:
        params["confirm_box"] = True
    op = inventory.Op("deck.save", params)
    what = (f"Confirm the physical box for {deck.title}" if confirmed else
            f"Record a box check and printings in box for {deck.title}" if printings_changed
            else f"Record a box check for {deck.title}")
    after, summary = apply_op(op, profile, what, _deck_refused(stored.id, deck.title, profile, action="cards.audit"))
    held = after.deck(stored.id)
    return {"saved": bool(summary.changed), "id": stored.id, "revision": held.revision, "sha256": held.sha256,
            **({"box_confirmed": True} if confirmed else {}),
            "checked_on": checked_on, "recipe_sha256": recipe, "printings_changed": printings_changed, **result}
