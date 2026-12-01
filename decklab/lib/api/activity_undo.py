"""Review eligible collection/token updates, insertions and deletions from original audit rows.

The request supplies only a source change id and its opaque review receipt. The
inventory backend reads the complete original change and rechecks it under its
normal write lock. Activity's projected or capped rows never authorize a write.
"""
import re

from decklab.lib import inventory, permissions, spaces
from decklab.lib.inventory import files, rules

from . import activity, guard, saving
from .common import ApiError, DATABASE_DOWN, _keys, _parse_body
from .settings import _writer

NO_CHANGE = "No undoable change at that ID."
UNSUPPORTED = "This change cannot be undone here. Supported Undo covers single-row edits, unheld nonbasic collection additions, unheld verified token additions, verified collection and token-card deletions and batches of 2-50 unheld nonbasic collection or token-card additions, collection or token-card deletions or positive quantity/condition/language/notes updates, or token-card value updates, purchase-queue updates, additions or removals of 1-50 rows."
CHANGED = "The change can no longer be undone safely. Reload Activity and review it again."
UNCONFIRMED = "The undo result could not be confirmed. Reload Activity before trying again."
SHA = re.compile(r"[a-f0-9]{64}")
MUTABLE = {"collection": ("quantity", "condition", "language", "notes"), "tokens": ("quantity", "notes")}
TABLE_KIND = {"collection_card": "collection", "token_card": "tokens"}
BATCH_ACTIONS = ("batch_metadata", "batch_update", "batch_add", "batch_remove")


def _space(profile):
    if profile:
        return permissions._space_of(profile)
    if guard.script():
        return spaces.HOME
    raise ApiError(404, NO_CHANGE)


def _id(value):
    number = activity._number(value, "id", "a change set ID (a whole number above 0)")
    if number is None or number >= 10 ** 18:
        raise ApiError(400, "id must be a change set ID (a whole number above 0)")
    return number


def review_hint(change, shown, profile):
    """A Review undo affordance, never an eligibility claim or authority to apply.

    Check the original global row total, not how many rows Activity projected for
    this viewer. An unsupported one-row update can still explain itself on review.
    """
    rows = change.get("rows") or ()
    total = change.get("total", len(rows))
    from . import product_kit_undo
    if (product_kit := product_kit_undo.hint(change, shown, profile)) is not None:
        return product_kit
    from . import activity_order_queue_undo
    if (order := activity_order_queue_undo.hint(change, shown, profile)) is not None:
        return order
    from . import activity_mixed_undo
    mixed = activity_mixed_undo.hint(change, shown, profile)
    if mixed is not None:
        return mixed
    from . import activity_collection_undo
    if (collection := activity_collection_undo.hint(change, shown, profile)) is not None:
        return collection
    from . import activity_watchlist_undo
    if (queue := activity_watchlist_undo.hint(change, shown, profile)) is not None:
        return queue
    if profile:
        from . import wishlist_undo as wishlist_moved
        if (moved := wishlist_moved.hint(change, shown, profile)) is not None:
            return moved
        from . import activity_token_edit_undo
        if (edits := activity_token_edit_undo.hint(change, shown, profile, _space(profile))) is not None:
            return edits
        if type(total) is int and 2 <= total <= 50 and len(rows) == total and not change.get("groups") \
                and not change.get("more") and shown.get("id") == change.get("id") \
                and all(isinstance(row, dict) and row.get("table") == "token_card"
                        and all(image.get("space_id") == _space(profile) for image in (row.get("before"), row.get("after"))
                                if isinstance(image, dict)) for row in rows) \
                and {row.get("op") for row in rows} in ({"INSERT", "UPDATE"}, {"DELETE", "UPDATE"}) \
                and guard.allowed(profile, "tokens.edit", _space(profile)):
            return {"review": True}
    if total == 1 and len(rows) == 1 and not change.get("more") and not change.get("groups") and profile \
            and shown.get("id") == change.get("id"):
        row = rows[0]
        from decklab.lib.inventory import accessory_undo
        if guard.allowed(profile, "accessories.edit"):
            try:
                accessory_undo.source_record(rows, guard.accessory_owners(profile))
            except (accessory_undo.UndoMissing, accessory_undo.UndoUnsupported):
                pass
            else:
                return {"review": True, "kind": "accessory"}
        from decklab.lib.state import wishlist_undo
        try:
            wishlist_undo.source_record(rows, profile.get("id"))
        except wishlist_undo.UndoMissing:
            pass
        else:
            if permissions.sees_wishlist(profile, profile["id"]) and guard.allowed(profile, "wishlist.edit", profile["id"]):
                return {"review": True, "kind": "wishlist"}
    if type(total) is int and total >= 2 and rows and not change.get("groups") \
            and len(rows) + (change.get("more") or 0) == total \
            and (all(_token_deletion(row) for row in rows) or all(_token_insertion(row) for row in rows)):
        # 2-50 deleted token cards restore together, and 2-50 added ones are removed together;
        # a larger change's review says why it can't.
        space = _space(profile)
        if shown.get("id") == change.get("id") and guard.allowed(profile, "tokens.edit", space) \
                and all((row["before"] or row["after"]).get("space_id") == space for row in rows):
            return {"review": True}
        return None
    if type(total) is int and 2 <= total <= 50 and len(rows) == total and not change.get("more") and not change.get("groups"):
        space = _space(profile)
        if shown.get("id") == change.get("id") and guard.allowed(profile, "collection.edit", space) \
                and all(isinstance(row, dict) and row.get("table") == "collection_card"
                        and (row.get("op") == "INSERT" and row.get("before") is None and isinstance(row.get("after"), dict)
                             and row["after"].get("space_id") == space
                             or isinstance(row.get("before"), dict) and row["before"].get("space_id") == space
                             and (row.get("op") == "UPDATE" and isinstance(row.get("after"), dict) and row["after"].get("space_id") == space
                                  or row.get("op") == "DELETE" and row.get("after") is None)) for row in rows) \
                and len({row["op"] for row in rows}) == 1:
            return {"review": True}
        return None
    if change.get("total", len(rows)) != 1 or len(rows) != 1 or change.get("more") or change.get("groups"):
        return None
    row = rows[0]
    kind = TABLE_KIND.get(row.get("table"))
    before, after = row.get("before"), row.get("after")
    token_insert = row.get("table") == "token_card" and isinstance(after, dict) \
        and type(after.get("id")) is int and 1 <= after["id"] < 10 ** 18 \
        and type(after.get("position")) is int and after["position"] >= 0 and row.get("key") == {"id": after["id"]}
    insertion = (row.get("table") == "collection_card" or token_insert) and row.get("op") == "INSERT" and before is None
    token_deletion = row.get("table") == "token_card" and isinstance(before, dict) \
        and type(before.get("id")) is int and 1 <= before["id"] < 10 ** 18 \
        and type(before.get("position")) is int and before["position"] >= 0 and row.get("key") == {"id": before["id"]}
    deletion = (row.get("table") == "collection_card" or token_deletion) and row.get("op") == "DELETE" \
        and after is None and isinstance(before, dict)
    if not kind or not deletion and (not isinstance(after, dict) or not insertion and (row.get("op") != "UPDATE" or not isinstance(before, dict))):
        return None
    space = _space(profile)
    if not insertion and before.get("space_id") != space or not deletion and after.get("space_id") != space \
            or not guard.allowed(profile, kind + ".edit", space) or shown.get("id") != change.get("id"):
        return None
    return {"review": True}


def _token_deletion(row):
    before = row.get("before") if isinstance(row, dict) else None
    return isinstance(before, dict) and row.get("table") == "token_card" and row.get("op") == "DELETE" \
        and row.get("after") is None and type(before.get("id")) is int and 1 <= before["id"] < 10 ** 18 \
        and type(before.get("position")) is int and before["position"] >= 0 and row.get("key") == {"id": before["id"]}


def _token_insertion(row):
    after = row.get("after") if isinstance(row, dict) else None
    return isinstance(after, dict) and row.get("table") == "token_card" and row.get("op") == "INSERT" \
        and row.get("before") is None and type(after.get("id")) is int and 1 <= after["id"] < 10 ** 18 \
        and type(after.get("position")) is int and after["position"] >= 0 and row.get("key") == {"id": after["id"]}


def _refused(error):
    from decklab.lib.inventory import undo, undo_token_batch
    from decklab.lib.inventory import undo_collection_changes
    if isinstance(error, undo_collection_changes.Refused):
        return ApiError(400, str(error))    # fixed words, after complete original ownership
    if isinstance(error, undo_token_batch.Refused):
        return ApiError(400, str(error))    # counts and fixed reasons only, after the ownership pass
    if isinstance(error, undo.UndoMissing):
        return ApiError(404, NO_CHANGE)
    if isinstance(error, inventory.Unavailable):
        return ApiError(503, DATABASE_DOWN, reason="database")
    if isinstance(error, undo.UndoConflict):
        return _changed(error.label)
    if isinstance(error, inventory.Conflict):
        return ApiError(409, CHANGED)
    if isinstance(error, inventory.Invalid):
        return ApiError(400, UNSUPPORTED)
    return None


def _changed(label=None):
    if isinstance(label, str) and 0 < len(label) <= 500 and not any(ord(character) < 32 or ord(character) == 127 for character in label):
        return ApiError(409, "Cannot undo " + label + ": " + CHANGED, conflicts=[{"label": label, "reason": CHANGED}])
    return ApiError(409, CHANGED)


def _review(change_id, profile):
    space = _space(profile)
    try:
        plan = inventory.undo_review(change_id, space)
    except (inventory.Invalid, inventory.Conflict, inventory.Unavailable) as error:
        raise _refused(error) from None
    # The complete source's visibility was checked before any eligibility or receipt.
    kind = plan.get("kind")
    if kind == "order_queue":
        from . import activity_order_queue_undo
        try:
            return activity_order_queue_undo.check(plan, change_id, space, profile)
        except (inventory.Invalid, inventory.Conflict, inventory.Unavailable) as error:
            raise _refused(error) from None
    if kind == "watchlist":
        from . import activity_watchlist_undo
        return activity_watchlist_undo.check(plan, change_id, space, profile)
    if kind not in MUTABLE or plan.get("space") != space or plan.get("change_id") != change_id:
        raise ApiError(503, UNCONFIRMED)
    guard.require_space_write(profile, kind + ".edit", space)
    return plan


def _token_fact(raw):
    """A historical token row checked as the single restore checks it, or 503."""
    try:
        checked = rules.token_page_row(raw)
        if set(raw) != set(rules.TOKEN_FIELDS) or type(raw["quantity"]) is not int \
                or {**checked, "quantity": int(checked["quantity"])} != raw:
            raise ValueError("Unconfirmed historical row")
        rules.validate_token_row(checked, "Token review", incoming=True)
        if not rules.token_known(raw):
            raise ValueError("Unconfirmed physical printing")
        for key, value in raw.items():
            if key != "quantity":
                value.encode("utf-8", errors="strict")
                if any(ord(char) < 32 or ord(char) == 127 for char in value):
                    raise ValueError("Unconfirmed historical text")
    except (ValueError, KeyError, TypeError, AttributeError, UnicodeError):
        raise ApiError(503, UNCONFIRMED) from None
    return dict(raw)


def _token_batch_project(plan):
    from decklab.lib.inventory import undo_token_batch as batch
    count, rows = plan.get("row_count"), plan.get("rows")
    if plan.get("kind") != "tokens" or type(count) is not int or not 1 <= count <= 50 \
            or not isinstance(rows, list) or len(rows) != count or "current" in plan \
            or plan.get("identity_policy") != batch.IDENTITY_POLICY \
            or plan.get("physical_confirmation_required") is not True or plan.get("packing_restored") is not False \
            or not isinstance(plan.get("expect"), str) or not SHA.fullmatch(plan["expect"]) \
            or plan.get("label") != f"{count} deleted token-card row{'s' if count != 1 else ''}":
        raise ApiError(503, UNCONFIRMED)
    shown, ids = [], set()
    for item in rows:
        rid = item.get("row_change_id") if isinstance(item, dict) else None
        if type(rid) is not int or not 1 <= rid < 10 ** 18 or rid in ids or not isinstance(item.get("restore"), dict):
            raise ApiError(503, UNCONFIRMED)
        ids.add(rid)
        restored = _token_fact(item["restore"])
        if item.get("label") != rules.token_label(restored):
            raise ApiError(503, UNCONFIRMED)
        shown.append({"label": item["label"], "restored": restored})
    cards = sum(item["restored"]["quantity"] for item in shown)
    if type(plan.get("cards")) is not int or plan["cards"] != cards:
        raise ApiError(503, UNCONFIRMED)
    return {"available": True, "id": plan["change_id"], "expect": plan["expect"], "kind": "tokens", "space": plan["space"],
            "label": plan["label"], "action": batch.ACTION, "row_count": count, "rows": shown, "cards": cards,
            "identity_policy": batch.IDENTITY_POLICY, "physical_confirmation_required": True, "packing_restored": False}


def _token_current(raw):
    """A current token row as the single added-row removal projects it, or 503."""
    if not isinstance(raw, dict) or set(raw) != set(rules.TOKEN_FIELDS) or type(raw.get("quantity")) is not int \
            or not 1 <= raw["quantity"] <= 9999 or any(not isinstance(raw[key], str) for key in raw if key != "quantity") \
            or not raw["front"].strip():
        raise ApiError(503, UNCONFIRMED)
    return dict(raw)


def _token_batch_remove_project(plan):
    from decklab.lib.inventory import undo_token_batch_remove as batch
    count, rows = plan.get("row_count"), plan.get("rows")
    if plan.get("kind") != "tokens" or type(count) is not int or not 1 <= count <= 50 \
            or not isinstance(rows, list) or len(rows) != count or plan.get("reason_required") is not True \
            or not isinstance(plan.get("expect"), str) or not SHA.fullmatch(plan["expect"]) \
            or plan.get("label") != f"{count} added token-card row{'s' if count != 1 else ''}":
        raise ApiError(503, UNCONFIRMED)
    shown, sources, ids = [], set(), set()
    for item in rows:
        source = item.get("row_change_id") if isinstance(item, dict) else None
        rid = item.get("token_row_id") if isinstance(item, dict) else None
        if any(type(value) is not int or not 1 <= value < 10 ** 18 for value in (source, rid)) or source in sources or rid in ids:
            raise ApiError(503, UNCONFIRMED)
        sources.add(source)
        ids.add(rid)
        current = _token_current(item.get("current"))
        if item.get("label") != rules.token_label(current):
            raise ApiError(503, UNCONFIRMED)
        shown.append({"label": item["label"], "token_row_id": rid, "current": current})
    cards = sum(item["current"]["quantity"] for item in shown)
    if type(plan.get("cards")) is not int or plan["cards"] != cards:
        raise ApiError(503, UNCONFIRMED)
    return {"available": True, "id": plan["change_id"], "expect": plan["expect"], "kind": "tokens", "space": plan["space"],
            "label": plan["label"], "action": batch.ACTION, "row_count": count, "rows": shown, "cards": cards,
            "reason_required": True}


def _project(plan):
    if plan.get("kind") == "order_queue":
        from . import activity_order_queue_undo
        return activity_order_queue_undo.project(plan)
    if plan.get("action") == "collection_change_restore":
        from . import activity_collection_undo
        return activity_collection_undo.project(plan)
    from decklab.lib.inventory import undo_token_batch, undo_token_batch_remove, undo_token_delete
    if plan.get("kind") == "watchlist" or plan.get("action") == "watchlist_update":
        from . import activity_watchlist_undo
        return activity_watchlist_undo.project(plan)
    from . import activity_token_edit_undo
    if plan.get("action") == activity_token_edit_undo.ACTION:
        return activity_token_edit_undo.project(plan)
    if plan.get("action") == undo_token_batch.ACTION:
        return _token_batch_project(plan)
    if plan.get("action") == undo_token_batch_remove.ACTION:
        return _token_batch_remove_project(plan)
    if plan.get("action") == undo_token_delete.ACTION:
        rid = plan.get("row_change_id")
        if plan.get("kind") != "tokens" or "read_only" in plan or plan.get("current") is not None \
                or type(rid) is not int or not 1 <= rid < 10 ** 18 \
                or plan.get("identity_policy") != undo_token_delete.IDENTITY_POLICY \
                or plan.get("physical_confirmation_required") is not True or plan.get("packing_restored") is not False \
                or not isinstance(plan.get("restore"), dict) or set(plan["restore"]) != set(rules.TOKEN_FIELDS) \
                or not isinstance(plan.get("expect"), str) or not SHA.fullmatch(plan["expect"]) \
                or not isinstance(plan.get("label"), str) or plan["label"] != rules.token_label(plan["restore"]):
            raise ApiError(503, UNCONFIRMED)
        try:
            raw = plan["restore"]
            checked = rules.token_page_row(raw)
            if type(raw["quantity"]) is not int or {**checked, "quantity": int(checked["quantity"])} != raw:
                raise ValueError("Unconfirmed historical row")
            rules.validate_token_row(checked, "Token review", incoming=True)
            if not rules.token_known(raw):
                raise ValueError("Unconfirmed physical printing")
            for key, value in raw.items():
                if key != "quantity":
                    value.encode("utf-8", errors="strict")
                    if any(ord(char) < 32 or ord(char) == 127 for char in value):
                        raise ValueError("Unconfirmed historical text")
        except (ValueError, KeyError, TypeError, UnicodeError):
            raise ApiError(503, UNCONFIRMED) from None
        return {"available": True, "id": plan["change_id"], "expect": plan["expect"], "kind": "tokens",
                "space": plan["space"], "label": plan["label"], "action": undo_token_delete.ACTION,
                "current": None, "restored": dict(raw), "identity_policy": undo_token_delete.IDENTITY_POLICY,
                "physical_confirmation_required": True, "packing_restored": False}
    if plan.get("action") in BATCH_ACTIONS:
        return _batch_project(plan)
    kind = plan["kind"]
    columns = rules.FIELDS if kind == "collection" else rules.TOKEN_FIELDS
    current, restored = plan.get("current"), plan.get("restore")
    removing = plan.get("action") == "remove"
    adding = plan.get("action") == "add"
    if not (current is None if adding else isinstance(current, dict)) \
            or not (restored is None if removing else isinstance(restored, dict)) \
            or removing and (kind not in MUTABLE or plan.get("reason_required") is not True) \
            or adding and (kind != "collection" or plan.get("physical_confirmation_required") is not True) \
            or not isinstance(plan.get("expect"), str) \
            or not SHA.fullmatch(plan["expect"]) or not isinstance(plan.get("label"), str) or not plan["label"].strip():
        raise ApiError(503, UNCONFIRMED)
    rows = []
    for source in (restored,) if adding else (current,) if removing else (current, restored):
        row = {}
        for key in columns:
            value = source.get(key)
            if key == "quantity":
                if type(value) is not int or not 1 <= value <= 9999:
                    raise ApiError(503, UNCONFIRMED)
            elif not isinstance(value, str):
                raise ApiError(503, UNCONFIRMED)
            row[key] = value
        rows.append(row)
    if removing:
        extra = {}
        if kind == "tokens":
            rid = plan.get("token_row_id")
            if type(rid) is not int or not 1 <= rid < 10 ** 18 or plan.get("key") != {"id": rid}:
                raise ApiError(503, UNCONFIRMED)
            extra["token_row_id"] = rid
        return {"available": True, "id": plan["change_id"], "expect": plan["expect"], "kind": kind, "space": plan["space"],
                "label": plan["label"], "action": "remove", "reason_required": True, "current": rows[0], "restored": None, **extra}
    if adding:
        return {"available": True, "id": plan["change_id"], "expect": plan["expect"], "kind": kind, "space": plan["space"],
                "label": plan["label"], "action": "add", "physical_confirmation_required": True, "current": None, "restored": rows[0]}
    current, restored = rows
    changed = [key for key in columns if current[key] != restored[key]]
    if not changed or set(changed) - set(MUTABLE[kind]):
        raise ApiError(503, UNCONFIRMED)
    fields = [{"field": key, "before": current[key], "after": restored[key]} for key in MUTABLE[kind] if key in changed]
    return {"available": True, "id": plan["change_id"], "expect": plan["expect"], "kind": kind, "space": plan["space"],
            "label": plan["label"], "fields": fields, "current": current, "restored": restored}


def _batch_project(plan):
    if plan.get("kind") != "collection" or type(plan.get("row_count")) is not int or not 2 <= plan["row_count"] <= 50 \
            or not isinstance(plan.get("rows"), list) or len(plan["rows"]) != plan["row_count"] \
            or not isinstance(plan.get("label"), str) or not plan["label"].strip():
        raise ApiError(503, UNCONFIRMED)
    rows, keys, ids = [], set(), set()
    quantity_changed = False
    adding = plan["action"] == "batch_add"
    removing = plan["action"] == "batch_remove"
    if adding and plan.get("physical_confirmation_required") is not True or removing and plan.get("reason_required") is not True:
        raise ApiError(503, UNCONFIRMED)
    for item in plan["rows"]:
        if not isinstance(item, dict) or type(item.get("row_change_id")) is not int or item["row_change_id"] < 1:
            raise ApiError(503, UNCONFIRMED)
        projected = _project({"kind": "collection", "space": plan["space"], "change_id": plan["change_id"],
                              "expect": plan["expect"], "label": item.get("label"),
                              "current": item.get("current"), "restore": item.get("restore"),
                              **({"action": "add", "physical_confirmation_required": True} if adding else {}),
                              **({"action": "remove", "reason_required": True} if removing else {})})
        key = rules.ident(projected["restored"] if adding else projected["current"])
        raw_key = item.get("key")
        if not isinstance(raw_key, dict) or set(raw_key) != {"space_id", "set_code", "collector_number", "finish"} \
                or raw_key != {"space_id": plan["space"], "set_code": key[0], "collector_number": key[1], "finish": key[2]} \
                or key in keys or item["row_change_id"] in ids \
                or not adding and not removing and any(field["field"] not in MUTABLE["collection"] for field in projected["fields"]):
            raise ApiError(503, UNCONFIRMED)
        if not adding and not removing:
            quantity_changed = quantity_changed or projected["current"]["quantity"] != projected["restored"]["quantity"]
        keys.add(key)
        ids.add(item["row_change_id"])
        rows.append({"key": dict(zip(("set", "collector_number", "finish"), key)), "label": projected["label"],
                     "current": projected["current"], "restored": projected["restored"],
                     **({} if adding or removing else {"fields": projected["fields"]})})
    if not adding and not removing and (plan["action"] == "batch_update") != quantity_changed:
        raise ApiError(503, UNCONFIRMED)
    return {"available": True, "id": plan["change_id"], "expect": plan["expect"], "kind": "collection", "space": plan["space"],
            "label": plan["label"], "action": plan["action"], "row_count": len(rows), "rows": rows,
            **({"physical_confirmation_required": True} if adding else {}), **({"reason_required": True} if removing else {})}


def _restored(after, plan):
    from decklab.lib.inventory import undo
    kind, space = plan["kind"], plan["space"]
    sheet = after.collection(space) if kind == "collection" else after.token_set(space)
    try:
        actual = undo.restored_row(after, plan)
    except (inventory.Invalid, inventory.Conflict, ValueError, TypeError, KeyError):
        raise ApiError(503, UNCONFIRMED) from None
    if actual != plan["restore"]:
        raise ApiError(503, UNCONFIRMED)
    return sheet, actual


def undo_view(id=None):
    """GET /api/activity/undo?id=N: owner-only original-row review, with no write."""
    change_id, profile = _id(id), guard.viewer()
    try:
        return _project(_review(change_id, profile))
    except ApiError as error:
        if error.status == 400:
            # UNSUPPORTED, or a token batch's own refusal naming only counts and fixed reasons.
            return {"available": False, "id": change_id, "reason": error.message}
        raise


def apply_undo(body):
    """POST {profile,id,expect}: one new audited undo, never a history rewrite."""
    data = _parse_body(body)
    _keys(data, ("profile", "id", "expect"), ("reason", "confirm_owned"))
    profile, change_id = _writer(data), _id(data["id"])
    plan = _review(change_id, profile)  # hidden/missing is resolved before malformed or stale receipt errors
    _project(plan)
    if plan.get("kind") == "order_queue":
        from . import activity_order_queue_undo
        return activity_order_queue_undo.apply(data, plan, profile, change_id, _refused, _changed)
    if plan.get("kind") == "watchlist":
        from . import activity_watchlist_undo
        return activity_watchlist_undo.apply(data, plan, profile, change_id, _refused, _changed)
    if plan.get("action") == "collection_change_restore":
        from . import activity_collection_undo
        return activity_collection_undo.apply(data, plan, profile, change_id, _refused)
    from decklab.lib.inventory import undo_token_batch, undo_token_batch_remove, undo_token_delete
    token_batch = plan.get("action") == undo_token_batch.ACTION
    token_adding = token_batch or plan.get("action") == undo_token_delete.ACTION
    token_removing = plan.get("action") == undo_token_batch_remove.ACTION
    removing = token_removing or plan.get("action") in ("remove", "batch_remove")
    adding = token_adding or plan.get("action") in ("add", "batch_add")
    if adding:
        if data.get("confirm_owned") is not True:
            raise ApiError(400, "Confirm that you still physically own every recorded copy before restoring these copies.")
    elif "confirm_owned" in data:
        raise ApiError(400, "Physical ownership confirmation is accepted only when restoring a deleted collection or token-card row.")
    reason = None
    if removing:
        from decklab.lib.inventory import undo
        try:
            reason = undo.removal_reason(data.get("reason"))
        except inventory.Invalid as error:
            raise ApiError(400, str(error)) from None
    elif "reason" in data:
        raise ApiError(400, "A reason is accepted only when Undo removes an added collection or token row.")
    if not isinstance(data["expect"], str) or not SHA.fullmatch(data["expect"]):
        raise ApiError(400, "expect must be the full review receipt from Undo")
    if data["expect"] != plan["expect"]:
        raise _changed(plan["label"])
    op = inventory.Op("inventory.undo", {"change_id": change_id, "space": plan["space"], "expect": data["expect"],
                                         **({"reason": reason} if removing else {}),
                                         **({"confirm_owned": True} if adding else {})})
    after, summary = saving.apply_op(op, profile, f"Undo activity change {change_id}", _refused,
                                     **({"reason": reason} if removing else {}))
    from . import activity_token_edit_undo
    if plan.get("action") == activity_token_edit_undo.ACTION:
        return activity_token_edit_undo.saved(after, plan, data["expect"], summary)
    extra, counts = summary.extra or {}, summary.counts or {}
    if plan.get("action") in BATCH_ACTIONS:
        if not summary.changed or type(counts.get("undo")) is not int or counts["undo"] != 1 \
                or extra.get("undo_of") != change_id or extra.get("kind") != "collection" or extra.get("space") != plan["space"] \
                or extra.get("action") != plan["action"] or type(extra.get("row_count")) is not int \
                or extra["row_count"] != plan["row_count"] \
                or extra.get("row_change_ids") != [item["row_change_id"] for item in plan["rows"]]:
            raise ApiError(503, UNCONFIRMED)
        if adding:
            expected = {"added_rows": plan["row_count"], "bumped_rows": 0, "skipped_basics": 0,
                        "cards": sum(item["restore"]["quantity"] for item in plan["rows"])}
            if extra.get("confirmed_owned") is not True or counts.get("merged") is not False \
                    or any(type(counts.get(key)) is not int or counts[key] != value for key, value in expected.items()):
                raise ApiError(503, UNCONFIRMED)
        elif removing:
            if type(counts.get("edited")) is not int or counts["edited"] != 0 \
                    or type(counts.get("removed")) is not int or counts["removed"] != plan["row_count"] or extra.get("undo_reason") != reason:
                raise ApiError(503, UNCONFIRMED)
        elif type(counts.get("edited")) is not int or counts["edited"] != plan["row_count"] \
                or type(counts.get("removed")) is not int or counts["removed"] != 0:
            raise ApiError(503, UNCONFIRMED)
        from decklab.lib.inventory import undo
        try:
            actual = undo.removed_keys(after, plan) if removing else undo.restored_rows(after, plan)
        except Exception:
            raise ApiError(503, UNCONFIRMED) from None
        return {"saved": True, "source_id": change_id, "expect": data["expect"], "kind": "collection", "space": plan["space"],
                "action": plan["action"], "row_count": plan["row_count"],
                **({"removed_keys": actual, "restored": None} if removing else {"restored_rows": actual}),
                "sha256": files.rendered_sha256(after.collection(plan["space"])), "revision": after.revision, "summary": summary.text}
    if token_batch:
        return _token_batch_added(after, plan, data["expect"], summary)
    if token_removing:
        return _token_batch_removed(after, plan, data["expect"], summary, reason)
    if token_adding:
        return _token_added(after, plan, data["expect"], summary)
    if not summary.changed or type(counts.get("undo")) is not int or counts["undo"] != 1 \
            or extra.get("undo_of") != change_id or extra.get("kind") != plan["kind"] or extra.get("space") != plan["space"] \
            or extra.get("row_change_id") != plan["row_change_id"]:
        raise ApiError(503, UNCONFIRMED)
    if removing and (extra.get("action") != "remove" or extra.get("undo_reason") != reason):
        raise ApiError(503, UNCONFIRMED)
    if removing and plan["kind"] == "tokens":
        if type(extra.get("removed_token_row_id")) is not int or extra["removed_token_row_id"] != plan["token_row_id"] \
                or not isinstance(plan.get("token_rows_after"), list) or type(counts.get("cards")) is not int:
            raise ApiError(503, UNCONFIRMED)
    if adding:
        expected = {"added_rows": 1, "bumped_rows": 0, "skipped_basics": 0, "cards": plan["restore"]["quantity"]}
        if extra.get("action") != "add" or extra.get("confirmed_owned") is not True or counts.get("merged") is not False \
                or any(type(counts.get(key)) is not int or counts[key] != value for key, value in expected.items()):
            raise ApiError(503, UNCONFIRMED)
    sheet, restored = _restored(after, plan)
    if removing and plan["kind"] == "tokens" and counts["cards"] != sum(row.qty for row in sheet.rows):
        raise ApiError(503, UNCONFIRMED)
    result = {"saved": True, "source_id": change_id, "expect": data["expect"], "kind": plan["kind"], "space": plan["space"],
              "sha256": files.rendered_sha256(sheet), "revision": after.revision, "restored": restored, "summary": summary.text}
    if removing:
        if plan["kind"] == "tokens":
            result.update(action="remove", removed_token_row_id=plan["token_row_id"])
        else:
            result.update(action="remove", removed_key={key: plan["current"][key] for key in ("set", "collector_number", "finish")})
    elif adding:
        result.update(action="add", added_key={key: plan["restore"][key] for key in ("set", "collector_number", "finish")})
    return result


def _token_added(after, plan, expect, summary):
    """The saved receipt of a deleted token card restored under a fresh id: the backend's
    transaction-local proof named the new id, and the actual row there is the reviewed one."""
    extra, counts, space = summary.extra or {}, summary.counts or {}, plan["space"]
    rid = extra.get("added_token_row_id")
    if not summary.changed or type(counts.get("undo")) is not int or counts["undo"] != 1 \
            or type(counts.get("added_rows")) is not int or counts["added_rows"] != 1 \
            or extra.get("undo_of") != plan["change_id"] or extra.get("kind") != "tokens" or extra.get("space") != space \
            or extra.get("row_change_id") != plan["row_change_id"] or extra.get("action") != plan["action"] \
            or extra.get("confirmed_owned") is not True or "token_restore" in extra \
            or type(rid) is not int or not 1 <= rid < 10 ** 18 or rid == plan["proof"]["deleted_id"] \
            or any(item["id"] == rid for item in plan["proof"]["stock"]):
        raise ApiError(503, UNCONFIRMED)
    sheet = after.token_set(space)
    found = [row.as_dict() for row in sheet.rows if row.id == rid]
    if len(found) != 1 or {**found[0], "quantity": int(found[0]["quantity"])} != plan["restore"] \
            or type(counts.get("cards")) is not int or counts["cards"] != sum(row.qty for row in sheet.rows):
        raise ApiError(503, UNCONFIRMED)
    return {"saved": True, "source_id": plan["change_id"], "expect": expect, "kind": "tokens", "space": space,
            "action": plan["action"], "added_token_row_id": rid, "restored": dict(plan["restore"]),
            "sha256": files.rendered_sha256(sheet), "revision": after.revision, "summary": summary.text}


def _token_batch_added(after, plan, expect, summary):
    """The saved receipt of deleted token cards restored together under fresh ids: the backend's
    transaction-local proof named every new id, and the actual row at each is the reviewed one."""
    extra, counts, space, count = summary.extra or {}, summary.counts or {}, plan["space"], plan["row_count"]
    ids, proof = extra.get("added_token_row_ids"), plan["proof"]
    if not summary.changed or type(counts.get("undo")) is not int or counts["undo"] != 1 \
            or type(counts.get("added_rows")) is not int or counts["added_rows"] != count \
            or extra.get("undo_of") != plan["change_id"] or extra.get("kind") != "tokens" or extra.get("space") != space \
            or extra.get("action") != plan["action"] or extra.get("row_count") != count \
            or extra.get("row_change_ids") != [item["row_change_id"] for item in plan["rows"]] \
            or extra.get("confirmed_owned") is not True or "token_restore" in extra \
            or not isinstance(ids, list) or len(ids) != count \
            or any(type(rid) is not int or not 1 <= rid < 10 ** 18 or rid in proof["deleted_ids"]
                   or any(item["id"] == rid for item in proof["stock"]) for rid in ids) or len(set(ids)) != count:
        raise ApiError(503, UNCONFIRMED)
    sheet = after.token_set(space)
    for rid, item in zip(ids, plan["rows"]):
        found = [row.as_dict() for row in sheet.rows if row.id == rid]
        if len(found) != 1 or {**found[0], "quantity": int(found[0]["quantity"])} != item["restore"]:
            raise ApiError(503, UNCONFIRMED)
    if type(counts.get("cards")) is not int or counts["cards"] != sum(row.qty for row in sheet.rows):
        raise ApiError(503, UNCONFIRMED)
    return {"saved": True, "source_id": plan["change_id"], "expect": expect, "kind": "tokens", "space": space,
            "action": plan["action"], "row_count": count, "added_token_row_ids": list(ids),
            "restored_rows": [dict(item["restore"]) for item in plan["rows"]],
            "sha256": files.rendered_sha256(sheet), "revision": after.revision, "summary": summary.text}


def _token_batch_removed(after, plan, expect, summary, reason):
    """The saved receipt of added token cards removed together: the backend's transaction-local
    proof named every removed id, none is left and every survivor is as reviewed."""
    from decklab.lib.inventory.undo_tokens import ordered_rows
    extra, counts, space, count = summary.extra or {}, summary.counts or {}, plan["space"], plan["row_count"]
    ids, proof = extra.get("removed_token_row_ids"), plan["proof"]
    if not summary.changed or type(counts.get("undo")) is not int or counts["undo"] != 1 \
            or type(counts.get("removed_rows")) is not int or counts["removed_rows"] != count \
            or extra.get("undo_of") != plan["change_id"] or extra.get("kind") != "tokens" or extra.get("space") != space \
            or extra.get("action") != plan["action"] or extra.get("row_count") != count \
            or extra.get("row_change_ids") != [item["row_change_id"] for item in plan["rows"]] \
            or extra.get("undo_reason") != reason or "token_remove" in extra \
            or ids != [item["token_row_id"] for item in plan["rows"]]:
        raise ApiError(503, UNCONFIRMED)
    sheet = after.token_set(space)
    try:
        remaining = ordered_rows(sheet)
    except ValueError:
        raise ApiError(503, UNCONFIRMED) from None
    if remaining != [row for row in proof["stock"] if row["id"] not in set(ids)] \
            or type(counts.get("cards")) is not int or counts["cards"] != sum(row.qty for row in sheet.rows):
        raise ApiError(503, UNCONFIRMED)
    return {"saved": True, "source_id": plan["change_id"], "expect": expect, "kind": "tokens", "space": space,
            "action": plan["action"], "row_count": count, "removed_token_row_ids": list(ids), "restored": None,
            "sha256": files.rendered_sha256(sheet), "revision": after.revision, "summary": summary.text}
