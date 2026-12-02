"""Owner-only Public/Private controls. Readiness matches the page's offered switches."""
from decklab.lib import permissions, state, visibility
from decklab.lib.state import visibility as values

from . import common, guard, settings
from .common import ApiError

OWNER_ONLY = "Only the owner can change who sees this."
NOT_READY = "This Public switch isn't available yet."


def controls(profile, snapshot=None):
    return permissions.visibility_controls(profile, vis=guard.visibility() if snapshot is None else snapshot,
                                           ready=visibility.READY_THINGS)


def view():
    """GET /api/visibility: this viewer's ready switches from the available state store."""
    profile = guard.viewer()
    if not controls(profile, {}):
        return _view(profile, {})
    # Owners use this read to check a save. The public-reader fallback can
    # conservatively hide data during an outage without proving a switch changed.
    with common.state_errors():
        snapshot = state.store().visibility()
    return _view(profile, snapshot)


def _view(profile, snapshot=None):
    return {"profile": profile["id"] if profile else None, "switches": controls(profile, snapshot)}


def _message(owner, thing, public):
    return values.message(owner, thing, public)


def change(body):
    """PUT /api/visibility: one owner-authorised flip, one change set, no member CLI."""
    data = common._parse_body(body, limit=common.MAX_BODY)
    common._keys(data, {"profile", "owner", "thing", "public"})
    profile = settings._writer(data)
    owner, thing, public = data.get("owner"), data.get("thing"), data.get("public")
    # Ownership comes before validation/readiness: a forged owner gets the same
    # refusal for hidden and absent owners, naming neither a space nor a person.
    owned = {(r["owner"], r["thing"]) for r in permissions.visibility_controls(profile, ready=values.THINGS)}
    if not isinstance(owner, str) or not isinstance(thing, str) or (owner, thing) not in owned:
        raise ApiError(403, OWNER_ONLY)
    if thing not in visibility.READY_THINGS:
        raise ApiError(409, NOT_READY)
    with common.state_errors():
        values.switch(owner, thing, public)
        snapshot = state.store().visibility_set(owner, thing, public, settings._web_actor(profile),
                                                _message(owner, thing, public))
    visibility.replace(snapshot)
    return _view(profile, snapshot)
