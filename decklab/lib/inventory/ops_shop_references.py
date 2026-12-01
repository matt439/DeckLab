"""One CAS-checked audited review of queue references."""
from decklab.lib import shop_references, shop_reference_source, shops
from decklab.lib.state import Conflict, Invalid

from . import Summary, register
from .model import QUEUE_FIELDS

MAX_ROWS = 100
CHANGED = "Shopping changed meanwhile. Reload it and review the references again."
SOURCE_CHANGED = "The saved shop reading or household preference changed. Nothing was saved; prepare a fresh review."


def rows_of(inv):
    if inv.watchlist.error or inv.watchlist.csv_error:
        raise Invalid("The purchase queue needs checking before its prices can be changed")
    return [{key: row.text(key) for key in QUEUE_FIELDS} for row in inv.watchlist.rows]


def plan(inv, *, expect, requests, source=None):
    """Validate all requests before constructing any changed rows."""
    if inv.revision != expect:
        raise Conflict(CHANGED)
    if not isinstance(requests, (list, tuple)) or not 1 <= len(requests) <= MAX_ROWS:
        raise Invalid(f"Review 1 to {MAX_ROWS} queue rows at once")
    source = shop_reference_source.context(fresh=True) if source is None else source
    rows = rows_of(inv)
    changes, seen = [], set()
    for request in requests:
        required = {"row", "receipt", "shop"}
        if not isinstance(request, dict) or set(request) != required:
            raise Invalid("Use the row and source receipt from the current price review")
        number = request["row"]
        if type(number) is not int or not 1 <= number <= len(rows) or number in seen:
            raise Conflict(CHANGED)
        seen.add(number)
        row = rows[number - 1]
        if not isinstance(request["receipt"], str) or len(request["receipt"]) != 64:
            raise Invalid("Use the source receipt from the current Shopping page")
        if not isinstance(request["shop"], str):
            raise Invalid("Use the shop from the current Shopping page")
        adapter = source["adapters"].get(request["shop"])
        if adapter is None:
            raise Conflict(SOURCE_CHANGED)
        check = {**row, "is_token": shops._rows.is_token(row)}
        quote = shop_references.observation(check, source["data"].get(adapter.key), adapter,
                   preference=source["preference"], confirm_printing=shop_reference_source.confirm_printing)
        digest, new = quote["receipt"], quote["fields"]
        old = {key: row[key] for key in shop_references.FIELDS}
        detail = {"printing": quote["printing"], "source": quote["source"]}
        if digest != request["receipt"]:
            raise Conflict(SOURCE_CHANGED)
        changes.append({"row": number, "name": row["name"], "old": old, "new": new, **detail})
    return changes


@register("watchlist.reference_review")
def apply_review(inv, *, expect, requests, repo="."):
    from .orders import set_queue
    try:
        changes = plan(inv, expect=expect, requests=requests)
    except shop_references.Unconfirmed as error:
        raise Conflict(str(error)) from None
    except ValueError as error:
        raise Invalid(str(error)) from None
    after = inv
    for change in changes:
        after, _ = set_queue(after, select=f"#{change['row']}", values=change["new"], repo=repo)
    changed = sum(change["old"] != change["new"] for change in changes)
    text = f"Update {changed} purchase queue reference observations from saved shop readings"
    return after, Summary(text, {"changed": changed}, extra={"review": changes})
