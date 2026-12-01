"""A collector's resumable plan. Packing a box still needs its own reviewed save."""
import csv
from contextlib import nullcontext
import hashlib
import json
import re

from decklab.lib import inventory, state
from decklab.lib.state import packing_checklist

from . import assembly, assembly_completion, assembly_printings, guard
from .assembly_ticks import task_ids
from .common import ApiError, _keys, _parse_body, _public, state_errors
from .settings import _writer

MAX_BODY = 2 * 1024 * 1024
PLAN_CHANGED = "The packing plan changed. Review the current plan before saving progress."


def plan_key(plan):
    """Bind progress to this viewer's actual packing tasks, independent of other collections."""
    facts = {key: plan.get(key) for key in ("space", "selections", "counts_confirmed", "ready", "storage_locations",
                                           "storage_order", "take_along")}
    facts["decks"] = []
    for deck in plan["decks"]:
        item = {key: deck.get(key) for key in ("id", "version", "rename_version", "assembly_key", "steps",
                                              "basics", "returns", "standins", "kit", "printing_choices",
                                              "finishes", "completion")}
        if "reconciled_printings" in deck:
            item["reconciled_printings"] = deck["reconciled_printings"]
        item["tokens"] = [need.get("packing_key") for need in (deck.get("tokens") or {}).get("needs", [])]
        facts["decks"].append(item)
    return hashlib.sha256(json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _owner():
    profile = guard.viewer()
    if profile is None:
        raise ApiError(403, "Choose your profile to use your packing checklist.")
    return profile, assembly.packing_space(profile)


def checklist_view():
    profile, space = _owner()
    with state_errors():
        try:
            saved = state.store().packing_checklist(profile["id"], space)
        except packing_checklist.MissingSchema:
            raise ApiError(503, packing_checklist.MIGRATE) from None
        content = saved["checklist"]
        if content and any(deck["version"] == "owned" for deck in content["decks"]):
            # Sideboard quantities and priorities belonged to the old list.
            # Recover the deck selection and require a fresh physical review.
            selected = [{"id": deck["id"], "version": "target"} if deck["version"] == "owned" else deck
                        for deck in content["decks"]]
            saved = {**saved, "review_required": True,
                     "checklist": {"decks": selected, "plan_key": content["plan_key"], "ticks": []}}
        elif content and (content["ticks"] or content.get("kit") or content.get("printings")):
            # Tick identities can include a kit label. Its owner can withdraw access to that kit.
            # Keep the recipe recoverable, and send only still-permitted progress to the browser.
            try:
                _checked(content, profile)
            except ApiError as error:
                if error.status not in (400, 403, 404, 409):
                    raise
                saved = {**saved, "review_required": True,
                         "checklist": {"decks": content["decks"], "plan_key": content["plan_key"], "ticks": []}}
    return {"space": space, **saved}


def _checked(content, profile):
    if content is None:
        return None
    if not isinstance(content, dict):
        raise ApiError(400, "Give the packing checklist or null to clear it.")
    _keys(content, ("decks", "ticks", "plan_key"), ("kit", "printings"))
    if not isinstance(content["plan_key"], str) or not re.fullmatch("[a-f0-9]{64}", content["plan_key"]):
        raise ApiError(400, "Give the packing key from the current preview.")
    ticks = task_ids(content["ticks"])
    if not content["decks"]:
        raise ApiError(400, "Select a deck or clear the packing checklist.")
    # A stale or forged selection can never establish physical progress on a different recipe.
    with nullcontext() if inventory.is_pinned() else inventory.pinned():
        try:
            current = assembly._preview(content["decks"], profile=profile)
        except (ValueError, OSError, csv.Error) as error:
            raise ApiError(409, f"The packing plan couldn't be read: {_public(error)}") from None
        if current["plan_key"] != content["plan_key"]:
            raise ApiError(409, PLAN_CHANGED)
        if inventory.pinned_stale():
            raise state.Unavailable("The collection could not be read.")
        out = {"decks": current["selections"], "ticks": ticks, "plan_key": current["plan_key"]}
        if "kit" in content:
            out["kit"] = assembly_completion._kit_fields(current, content["kit"], profile)
        if "printings" in content:
            chosen = assembly_printings.picks(content["printings"], current)
            out["printings"] = {
                deck_id: [{"name": line.name, "set": line.set, "collector_number": line.number,
                           "finish": line.finish, "quantity": line.quantity} for line in lines]
                for deck_id, lines in chosen.items()}
        return out


def save_checklist(body):
    profile, space = _owner()
    data = _parse_body(body, MAX_BODY)
    _keys(data, ("profile", "expect", "checklist"))
    if _writer(data)["id"] != profile["id"]:
        raise ApiError(403, "You can only save your own packing checklist.")
    with state_errors():
        content = _checked(data["checklist"], profile)
        try:
            saved = state.store().packing_checklist_put(profile["id"], space, data["expect"], content)
        except packing_checklist.MissingSchema:
            raise ApiError(503, packing_checklist.MIGRATE) from None
    return {"space": space, **saved}
