"""Transaction-local proof for an order lifecycle and its complete queue inverse."""
import json
from dataclasses import replace

from . import Summary
from . import order_queue_models as models
from . import undo_order_queue as order_undo
from .undo import UndoConflict


def restoring(summary):
    return (summary.extra or {}).get("action") == order_undo.ACTION \
        and isinstance((summary.extra or {}).get("order_queue"), dict)


def prepare(before, after, summary):
    """Freeze the reviewed order and queue changes before the database writes them."""
    if not restoring(summary):
        return summary
    extra = dict(summary.extra)
    proof = dict(extra["order_queue"])
    try:
        if before.decks != after.decks or any(getattr(before, field) != getattr(after, field)
                                              for field in order_undo.UNTOUCHED):
            raise ValueError("An unrelated inventory part changed")
        if models.images(after) != proof["order_after"]:
            raise ValueError("An order resource changed outside the reviewed inverse")
    except Exception:
        raise UndoConflict(order_undo.UNCONFIRMED) from None
    proof["expected_order_audit"] = models.audit_delta(proof["order_before"], proof["order_after"])
    extra["order_queue"] = proof
    return replace(summary, extra=extra)


def _order_audit(actual):
    out = []
    for row in actual:
        table = row["table"]
        if table not in models.TABLES:
            continue
        operation = row.get("op")
        old = models.normalized(table, row["before"]) if row.get("before") is not None else None
        new = models.normalized(table, row["after"]) if row.get("after") is not None else None
        image = new if new is not None else old
        if operation not in ("INSERT", "UPDATE", "DELETE") or (old is None) != (operation == "INSERT") \
                or (new is None) != (operation == "DELETE") or row.get("key") != {field: image[field] for field in models.KEYS[table]}:
            raise ValueError("Unexpected order audit effect")
        out.append(json.dumps((table, operation, models.key(table, image), old, new),
                              sort_keys=True, ensure_ascii=False, separators=(",", ":")))
    return sorted(out)


def confirm(before, saved, summary, actual, layout, reason):
    """Actual order/item/queue/deck trigger effects must match the frozen candidate."""
    extra = dict(summary.extra)
    proof = extra.pop("order_queue")
    plan = proof["plan"]
    try:
        if not isinstance(actual, list) or any(not isinstance(row, dict) or row.get("table") not in {*models.TABLES, "watchlist_item"}
                                                for row in actual):
            raise ValueError("An unrelated row was written")
        audit_ids = [row.get("id") for row in actual]
        if any(type(identity) is not int or not 1 <= identity < 2 ** 63 for identity in audit_ids) \
                or len(set(audit_ids)) != len(audit_ids) or any(identity <= max(proof["source_ids"]) for identity in audit_ids):
            raise ValueError("The actual audit rows are not fresh unique transaction effects")
        if reason != extra["undo_reason"] or _order_audit(actual) != proof["expected_order_audit"] \
                or models.images(saved) != proof["order_after"]:
            raise ValueError("The recorded order facts or reason differ from the review")
        if saved.decks != before.decks \
                or any(getattr(before, field) != getattr(saved, field) for field in order_undo.UNTOUCHED):
            raise ValueError("A current deck or unrelated inventory part changed")
        from . import undo_watchlist as updates, undo_watchlist_rows as presence, undo_watchlist_mixed as mixed
        module = {item.__name__: item for item in (updates, presence, mixed)}[proof["queue_module"]]
        permitted = before.replace(orders=saved.orders, payloads=saved.payloads, products=saved.products, status=saved.status)
        queue_audit = [row for row in actual if row["table"] == "watchlist_item"]
        child = proof["queue_summary"]
        if "undo_reason" in child.extra:
            child = replace(child, extra={**child.extra, "undo_reason": reason})
        queue_summary = module.confirm(permitted, saved, child, queue_audit) if module is updates \
            else module.confirm(permitted, saved, child, queue_audit, layout)
    except Exception:
        raise UndoConflict(order_undo.UNCONFIRMED) from None
    receipt = {"order_id": plan["order_id"], "source_action": plan["source_action"], "queue_count": plan["queue_count"],
               "queue_action": plan["queue"]["action"], "queue_summary": queue_summary}
    return Summary(summary.text, summary.counts, summary.changed, {**extra, "order_queue_receipt": receipt})


def confirm_in_transaction(cur, change_set, before, saved, summary):
    proof = summary.extra["order_queue"]
    expected = len(proof["expected_order_audit"]) + proof["plan"]["queue_count"] + len(proof["changed_decks"])
    actual = [{"id": identity, "table": table, "op": operation, "key": key, "before": old, "after": new}
              for identity, table, operation, key, old, new in cur.execute(
                  "select id,table_name,op,row_key,before,after from audit.row_change where change_set_id=%s order by id limit %s",
                  (change_set, expected + 1)).fetchall()]
    layout = [{"id": identity, "position": position} for identity, position in cur.execute(
        "select id,position from watchlist_item order by position,id").fetchall()]
    reason = cur.execute("select reason from audit.change_set where id=%s", (change_set,)).fetchone()
    return confirm(before, saved, summary, actual, layout, reason[0] if reason is not None else None)
