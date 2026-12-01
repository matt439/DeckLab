"""Pure home-space audit visibility and summary helpers."""
from decklab.lib import permissions


def own_space(scope, profiles, me):
    """Name a member's space as theirs; home remains shared."""
    if scope == "all":
        space = (profiles.get(me) or {}).get("space") if me else None
    else:
        space = scope.get("space")
    return space if isinstance(space, str) and space and space != permissions.HOME else None


def home_viewer(scope, profiles, me):
    """Existing kit/packing visibility, including an unnamed local script."""
    if scope == "all":
        return me is None or ((profiles.get(me) or {}).get("space") or permissions.HOME) == permissions.HOME
    return scope["space"] == permissions.HOME


def commander_night_row(row, scope, profiles, me):
    """Only a home viewer sees that household notes changed, never their raw content."""
    if scope == "all":
        allowed = me is None or (me in profiles and permissions.sees_commander_night(profiles[me]))
    else:
        allowed = scope.get("space") == permissions.HOME
    if not allowed:
        return None
    after = row.get("after")
    cleared = row.get("op") == "DELETE" or (isinstance(after, dict) and after.get("content") is None)
    return {"table": "commander_night", "op": row.get("op"),
            "summary": "Commander-night notes cleared" if cleared else "Commander-night notes updated"}


def shop_postage_row(row, scope, profiles, me):
    """Home's record readers only (E5-S27), as Shopping; never the amounts."""
    if scope == "all":
        allowed = me is None or (me in profiles and permissions.sees_home_records(profiles[me]))
    else:
        allowed = scope.get("space") == permissions.HOME
    if not allowed:
        return None
    return {"table": "shop_postage", "op": row.get("op"), "summary": "Shops' postage updated"}


def pricing_setting_row(row, scope, profiles, me):
    """Home's record readers only (E11-S53), as Settings' Prices panel; never the currency or shops."""
    if scope == "all":
        allowed = me is None or (me in profiles and permissions.sees_home_records(profiles[me]))
    else:
        allowed = scope.get("space") == permissions.HOME
    if not allowed:
        return None
    return {"table": "pricing_setting", "op": row.get("op"), "summary": "Price settings updated"}


def space_storage_row(row, spaces):
    """A space's storage setup (E8-S25): only that space's own people (spaces: scope_spaces', None
    for a script naming nobody), as its collection rows; never a container's name or sections."""
    record = row.get("after") if isinstance(row.get("after"), dict) else row.get("before")
    key = row.get("key") if isinstance(row.get("key"), dict) else {}
    space = (record or {}).get("space_id") or key.get("space_id")
    if not isinstance(space, str) or not space or (spaces is not None and space not in spaces):
        return None
    return {"table": "space_storage", "op": row.get("op"), "summary": "Storage setup updated"}


def collection_audit_row(row, spaces):
    """A physical count's evidence stays in its collection's audit view."""
    space = (row.get("key") or {}).get("space_id")
    if not isinstance(space, str) or not space or (spaces is not None and space not in spaces):
        return None
    if any(record and record.get("space_id") != space for record in (row.get("before"), row.get("after"))):
        return None
    op = row.get("op")
    return {"table": "collection_section_audit", "op": op,
            "summary": "Collection audit removed" if op == "DELETE" else "Collection audit recorded"}


def field_policy_row(row, scope, profiles, me):
    """HOME only, before generic admin handling; never relay rules or proof data."""
    if scope == "all":
        allowed = me is None or (me in profiles and permissions.sees_home_records(profiles[me]))
    else:
        allowed = scope.get("space") == permissions.HOME
    if not allowed:
        return None
    record = row.get("after") or row.get("before")
    fmt = record.get("format") if isinstance(record, dict) else None
    label = fmt if type(fmt) is str and fmt in ("Constructed", "Commander") else "Home"
    verb = "removed" if row.get("op") == "DELETE" else "updated"
    return {"table": "field_policy", "op": row.get("op"),
            "summary": f"{label} field membership {verb}"}


def kit_scopes(row, profiles):
    if "_kit_scopes" in row:
        return row["_kit_scopes"]
    # In-memory stores have one roster and no membership history. A shared key
    # cannot establish a reader if that id also names a personal collection.
    scopes = []
    for side in (row.get("before"), row.get("after")):
        if not side:
            continue
        owner = side.get("owner")
        if not isinstance(owner, str):
            scopes.append(None)
            continue
        space = (profiles.get(owner) or {}).get("space")
        if owner == "home" or owner == "shared" and space != "shared":
            space = "home"
        elif owner == "shared":
            space = None
        scopes.append((space, owner) if space else None)
    return scopes


def reads_accessory(row, profile, profiles):
    if not profile:
        return False
    scopes = kit_scopes(row, profiles)
    if not scopes:
        return False
    for recorded in scopes:
        if not recorded or recorded[0] != permissions._space_of(profile):
            return False
        space, owner = recorded
        if (space, owner) == ("home", "shared"):
            continue
        if (space, owner) == ("home", "home"):
            if not permissions.is_collector(profile):
                return False
        elif owner != profile.get("id"):
            return False
    return True


def visibility_row(row, scope, profiles, me):
    """A switch's audit words belong only to its space; accessory flips to their kit owner's space.
    Public switches never make their own Activity rows public."""
    records = [r for r in (row.get("before"), row.get("after")) if isinstance(r, dict) and r]
    if not records:
        return None
    kit = kit_scopes(row, profiles) if any(r.get("thing") == "accessories" for r in records) else []
    for index, record in enumerate(records):
        owner, thing = record.get("owner"), record.get("thing")
        if not isinstance(owner, str) or thing not in ("collection", "decks", "games", "accessories"):
            return None
        # A kit flip belongs to its owner's space: home's for the shared and home kit, a member's own (E8-S25).
        space = (kit[index][0] if kit[index] else None) if thing == "accessories" else owner
        if scope != "all" and scope["space"] != space:
            return None
    record = records[-1]
    owner, thing = record["owner"], record["thing"]
    if thing == "accessories":
        who = {("home", "home"): "the home", ("home", "shared"): "the shared"}.get(
            kit[-1], f"{(profiles.get(owner) or {}).get('name', owner)}'s")
        target = f"{who} sleeves, deck boxes and playmats"
    else:
        who = "the home" if owner == permissions.HOME else "your"
        if owner != permissions.HOME and owner != own_space(scope, profiles, me):
            name = next((p["name"] for p in profiles.values() if p.get("space") == owner), owner)
            who = f"{name}'s"
        target = f"{who} {thing}"
    state = "private" if row.get("op") == "DELETE" else "public"
    return f"Made {target} {state}"
