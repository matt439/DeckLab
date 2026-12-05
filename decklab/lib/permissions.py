"""Read, write and publication permissions for collection and profile records.

The collector manages inventory. Signed-in household participants can count and
reconcile their home's deck boxes and loose storage. Account-private
records keep their original owner. Public switches grant read access only.
Trusted local scripts have the operator access described in api/guard.py.
"""
HOME = "home"

DECK_ACTIONS = ("deck.edit",)
SPACE_ACTIONS = ("collection.edit", "tokens.edit", "storage.edit")
OWN_ACTIONS = ("wishlist.edit", "settings.edit")
ADMIN_ACTIONS = ("receipts.apply", "products.edit", "orders.edit", "pricing.edit")
ACTIONS = (DECK_ACTIONS + SPACE_ACTIONS + OWN_ACTIONS + ADMIN_ACTIONS
           + ("cards.audit", "accessories.edit", "deck.create", "run", "run.start", "run.stop",
              "simulations.edit", "commander_night.edit", "members.edit", "server.restart"))
RUN_MODES = ("everyone", "admins", "paused")    # the simulations setting (lib/api/simulations.py)
RUNS_PAUSED = "Simulations are paused for now, while the PC is busy. Saved results still show; try again later."
RUNS_ADMINS = "Only an admin can start simulations right now. Saved results still show."
RUNS_STOP_ADMINS = "You can stop a run you started or one using a deck from your own collection."
# Refusals to someone outside the home name no space or person (E10-S38, decision C), and the
# simulations ones above no admin (E10-S34, decision F).
ACCESSORIES_PRIVATE = "The sleeves, deck boxes and playmats are private."
COMMANDER_NIGHT_PRIVATE = "Commander-night notes are private."

_ADMIN_WORDS = {"receipts.apply": "receipts", "products.edit": "products", "orders.edit": "orders",
                "pricing.edit": "price settings"}


def _get(target, key, default=None):
    """A deck's fact from a mapping (a library summary) or an object (a DeckFile)."""
    if isinstance(target, dict):
        return target.get(key, default)
    return getattr(target, key, default)


def _space_of(profile):
    return profile.get("space") or HOME


def is_admin(profile, *, script=False):
    """True for an admin profile (by role, wherever it asks from), or for a
    script naming nobody (script: lib/access.py's script()). A profile named on the home
    network has only its own rights there, as through the tunnel."""
    if profile:
        return profile.get("role") == "admin"
    return bool(script)


def sees_commander_night(profile, *, script=False):
    """Household venue notes belong to home, including when an outsider is an admin."""
    return _space_of(profile) == HOME if profile else bool(script)


def is_collector(profile):
    """True for the account managing the collection, as selected from the full roster."""
    if not profile:
        return False
    if _space_of(profile) != HOME:
        return profile.get("id") == _space_of(profile)
    return profile.get("collector") is True


def accessory_owners(profile, *, script=False):
    """Writable collection kit owner keys. None grants an unnamed operator every key."""
    if not profile:
        return None if script else frozenset()
    return frozenset({_space_of(profile)}) if is_collector(profile) else frozenset()


def accessory_readers(profile, *, script=False, public=frozenset()):
    """The owners whose kit may be read: the writable collection plus Public
    owners. Public never adds a write right; a script naming nobody reads all."""
    owners = accessory_owners(profile, script=script)
    return None if owners is None else frozenset(owners) | frozenset(public)


def sees_accessories(profile, *, script=False, public=frozenset()):
    """True when the viewer can read a kit catalog."""
    owners = accessory_readers(profile, script=script, public=public)
    return owners is None or bool(owners)


def owns_profile(profile, owner_id):
    """Personal records belong to the named viewer, even in a shared space."""
    return bool(profile) and isinstance(owner_id, str) and profile.get("id") == owner_id


def sees_wishlist(profile, owner_id, *, script=False):
    """True only when profile is the wishlist's owner (owner_id is its
    profile id): not an admin, not someone else at home, and not a
    request naming nobody, a script's included. script doesn't widen it; it's taken so that the
    callers ask this as they ask the other rules."""
    return owns_profile(profile, owner_id)


def sees_inventory(profile, space, *, script=False, public=frozenset()):
    """True for the viewer's own collection/tokens or a space in public
    (E10-S28); no admin override. A script naming nobody sees every space.
    Home's orders, products, watchlist and receipts remain sees_home_records';
    raw imports are never served by these readers. Activity uses activity_scope
    independently, so public collections never publish their audit trail."""
    spaces = inventory_spaces(profile, script=script, public=public)
    return spaces is None or (isinstance(space, str) and space in spaces)


def inventory_spaces(profile, *, script=False, public=frozenset()):
    """The spaces whose inventory profile sees (sees_inventory): None for
    every space's (a script naming nobody), else a list: the profile's own
    space (an admin's too, E10-S29) plus the supplied public collection spaces.
    A request naming nobody that isn't a script sees only public collections."""
    if not profile:
        return None if script else sorted(public)
    return sorted({_space_of(profile), *public})


def sees_home_records(profile, *, script=False):
    """True when profile may see home's records: the orders, products,
    watchlist, receipts, their checks, and home's pool
    warnings about them (order and product files, status lines). Only a
    home profile (Matt, User1) or a script naming nobody: never anyone
    else, whatever the switches say once home's collection can be public
    (E10-S29)."""
    if not profile:
        return bool(script)
    return _space_of(profile) == HOME


def activity_scope(profile, *, script=False):
    """Which changes of the audit trail the Activity page shows profile:
    "all" only for a script naming nobody; otherwise the viewer's own space
    and profile, with system rows for an admin. Public visibility never widens
    Activity. lib/api/activity.py has each table's rules. None (nothing) for
    any other request naming nobody."""
    if not profile:
        return "all" if script else None
    return {"space": _space_of(profile), "profile": profile["id"], "system": is_admin(profile)}


def sees_play_record(profile, deck_ids, *, script=False, space_of=None, public=frozenset()):
    """True when profile may see a game or sideboard plan whose decks are
    deck_ids (a game's sides, a plan's deck only: E10-S32, a plan belongs
    to its deck's space, so callers pass only its deck): a script naming
    nobody sees every one; anyone else, an admin included, a record naming a
    deck of their own space or a space in public. Callers pass games' public
    switches only for games: sideboard plans and Activity never widen.
    space_of(deck_id) is a deck id's space, None when it
    can't be read (by default lib/spaces.py's split_deck_id); a deck id that
    can't be read, or isn't text, counts only for those who see every one.
    The historical download and Activity both use it, with their own scope."""
    if not profile and script:
        return True
    if space_of is None:
        space_of = _deck_space
    seen = set(public)
    if profile:
        seen.add(_space_of(profile))
    return any(isinstance(d, str) and space_of(d) in seen for d in (deck_ids or ()))


def deck_spaces(profile, *, script=False, public=frozenset()):
    """The spaces whose decks profile sees (sees_deck), sorted: None for
    every space's (a script naming nobody); else its own space plus public
    (the spaces whose decks switch is on: E10-S28, none until it ships),
    or for any other request naming nobody only public. No admin branch:
    an admin by role sees his own space's decks, as anyone does."""
    if not profile:
        return None if script else sorted(public)
    return sorted({_space_of(profile), *public})


def sees_deck(profile, space, *, script=False, public=frozenset(), home_only=False):
    """True when profile may see a deck of space (its id's space; home's
    for a product deck or a pairing): a script naming nobody every deck;
    anyone else a deck of their own space, or of a space in public
    (deck_spaces). home_only is for a deck that never leaves home whatever
    the switches say (the decks of an ordered or preordered product): then
    only a home profile, or a script, sees it. A space that can't be read
    (None) counts only for a script. The one rule every deck reader asks
    (lib/api/guard.py's sees_deck)."""
    if not profile and script:
        return True
    if not isinstance(space, str):
        return False
    if home_only and space == HOME and not (profile and _space_of(profile) == HOME):
        return False
    seen = deck_spaces(profile, script=script, public=public)
    return seen is None or space in seen


def _deck_space(deck_id):
    """A deck id's space, or None when it can't be read (lib/spaces.py's
    space_of would say home, showing a record of unknown owner at home)."""
    from decklab.lib import spaces
    try:
        return spaces.split_deck_id(deck_id)[0]
    except ValueError:
        return None


def _deck_reason(profile, deck):
    if (_get(deck, "space") or HOME) != _space_of(profile):
        return "That deck is in someone else's collection."
    return None if is_collector(profile) else "Only the collection account can change its decks."


def _by_role(profile, action, target, script):
    """reason() for "run.start" and "simulations.edit": by the profile's role, as every rule is,
    except that a script naming nobody passes even while runs are paused (the module
    docstring)."""
    if not profile:
        return None if script else "Choose who you are first."
    admin = profile.get("role") == "admin"
    if action == "simulations.edit":
        return None if admin else "Only an admin can change the simulations setting."
    if target not in RUN_MODES:
        raise ValueError(f"unknown simulations mode {target!r}")
    if target == "paused":
        return RUNS_PAUSED
    if target == "admins" and not admin:
        return RUNS_ADMINS
    return None


def reason(profile, action, target=None, *, script=False):
    """None when profile may do action to target, else why not, in plain
    words. ValueError for an action that isn't in ACTIONS (a mistake in the
    caller, never a refusal)."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    if action == "members.edit":
        return None if profile and profile.get("id") and profile.get("role") == "admin" \
            and _space_of(profile) == HOME else "Member settings are private to a home admin."
    if action == "server.restart":
        return None if profile and profile.get("id") and profile.get("role") == "admin"             and _space_of(profile) == HOME else "Only a home admin can restart Deck Lab."
    if action == "commander_night.edit":
        if not sees_commander_night(profile, script=script):
            return COMMANDER_NIGHT_PRIVATE
        return None if is_admin(profile, script=script) else "Only a home admin can change Commander-night notes."
    if action == "accessories.edit":
        owners = accessory_owners(profile, script=script)
        if owners is None or owners:
            return None
        if not profile:
            return "Choose who you are first."
        return ACCESSORIES_PRIVATE
    if action in ("run.start", "simulations.edit"):
        return _by_role(profile, action, target, script)
    if action == "run.stop":
        if is_admin(profile, script=script):
            return None
        if profile and isinstance(target, dict) and target.get("visible") and (
                target.get("by_id") == profile.get("id") or _space_of(profile) in (target.get("spaces") or [])):
            return None
        return RUNS_STOP_ADMINS if profile else "Choose who you are first."
    if action == "run":
        return None
    if not profile:
        return None if script else "Choose who you are first."
    # A named profile: its own rights, an admin's only in his own space (E10-S29).
    admin = profile.get("role") == "admin"
    if action in ADMIN_ACTIONS:
        if admin and _space_of(profile) == HOME and is_collector(profile):
            return None
        return f"Only an admin can change the {_ADMIN_WORDS[action]}."
    if action in DECK_ACTIONS:
        return _deck_reason(profile, target)
    if action == "deck.create":
        space = _get(target, "space") or HOME
        if space == _space_of(profile) and is_collector(profile):
            return None
        return "You can only add decks to your own collection."
    if action == "cards.audit":
        if profile.get("id") and target == _space_of(profile) and (
                is_collector(profile) or target == HOME and profile.get("shared_audits") is True):
            return None
        return "You can only audit cards in your own collection."
    if action in SPACE_ACTIONS:
        # One collector edits each space; a Public reader never gains this permission.
        what = {"collection.edit": "collection", "tokens.edit": "tokens", "storage.edit": "storage setup"}[action]
        if target == _space_of(profile) and is_collector(profile):
            return None
        return f"You can only change your own {what}."
    # A home admin can set an existing display preference for a profile in that
    # household. The wishlist belongs exclusively to the profile that created it.
    if owns_profile(profile, target) or (
            action == "settings.edit" and admin and _profile_space(target) == _space_of(profile)):
        return None
    return "You can only change your own " + ("wishlist." if action == "wishlist.edit" else "settings.")


def _profile_space(profile_id):
    """The space of the config.json profile profile_id names (lib/profiles.py), None when there's
    no such profile or config.json can't be read (so it matches no space)."""
    from decklab.lib import profiles
    try:
        found = profiles.find(profile_id)
    except (OSError, ValueError):
        return None
    return _space_of(found) if found else None


def can(profile, action, target=None, *, script=False):
    """True when profile may do action to target (see reason)."""
    return reason(profile, action, target, script=script) is None


def visibility_controls(profile, *, vis=None, ready=()):
    """Only this profile's ready switches; an admin has no ownership override.
    A script naming nobody has no personal switches to offer through the page."""
    from decklab.lib.state.visibility import SPACE_THINGS
    if not is_collector(profile):
        return []
    vis = vis or {}
    own = _space_of(profile)
    keys = [(own, thing) for thing in SPACE_THINGS if thing in ready]
    if "accessories" in ready:
        keys += [(owner, "accessories") for owner in sorted(accessory_owners(profile))]
    return [{"owner": owner, "thing": thing, "public": (owner, thing) in vis} for owner, thing in keys]


def summary(profile, *, script=False, space_ids=None, vis=None, ready=()):
    """Page capabilities, scoped to the viewer's configured collection and published reads.
    The home_player and create.player response fields remain null for older clients."""
    if space_ids is None:
        from decklab.lib import spaces
        space_ids = spaces.space_ids()
    space_ids = list(space_ids)
    vis = vis or {}
    public = lambda thing: {owner for owner, kind in vis if kind == thing and owner in space_ids}
    admin = is_admin(profile, script=script)
    owners = accessory_owners(profile, script=script)
    readers = accessory_readers(profile, script=script,
                                public=public("accessories"))
    seen = inventory_spaces(profile, script=script, public=public("collection"))
    out = {"admin": admin, "runs": True, "see_accessories": readers is None or bool(readers),
           "audit_spaces": [s for s in space_ids if can(profile, "cards.audit", s, script=script)],
           "accessories": can(profile, "accessories.edit", script=script),
           "accessory_owners": None if owners is None else sorted(owners),
           "accessory_readers": None if readers is None else sorted(readers),
           "visibility": visibility_controls(profile, vis=vis, ready=ready),
           "see_inventory": None if seen is None else sorted(seen),
           "see_home_records": sees_home_records(profile, script=script),
           **{key: can(profile, action, script=script) for key, action in
              (("receipts", "receipts.apply"), ("products", "products.edit"), ("orders", "orders.edit"))}}
    if not profile:
        if not script:
            return {**out, "spaces": [], "deck_spaces": [], "home_player": None, "create": []}
        return {**out, "spaces": space_ids, "deck_spaces": space_ids, "home_player": None,
                "create": [{"space": s, "player": None} for s in space_ids]}
    own = _space_of(profile)
    mine = [own] if is_collector(profile) and (own == HOME or own in space_ids) else []
    return {**out, "spaces": mine, "deck_spaces": mine, "home_player": None,
            "create": [{"space": own, "player": None}] if mine else []}
