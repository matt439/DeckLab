"""Attach a write receipt to a confirmed current shop reference."""
from decklab.lib import inventory, shop_references, shop_reference_source, shops

from . import guard, shop_prices


def enrich(answer, captured):
    rows = answer.get("to_buy", [])
    if not rows or not guard.allowed(guard.viewer(), "orders.edit"):
        return answer
    preference = shop_prices.preference(captured)
    data = shop_prices.by_shop(captured)
    adapters = {adapter.name: adapter for adapter in shops.enabled_adapters()}
    original = inventory.current().watchlist.rows
    for row in rows:
        number = row.get("queue_row")
        if type(number) is not int or not 1 <= number <= len(original):
            continue
        raw = {key: original[number - 1].text(key) for key in original[number - 1].COLUMNS}
        raw["is_token"] = shops._rows.is_token(raw)
        for snap in row.get("shop_snapshots", []):
            adapter = adapters.get(snap.get("shop"))
            if adapter is None:
                continue
            try:
                quote = shop_references.observation(raw, data.get(adapter.key), adapter, preference=preference,
                                                      confirm_printing=shop_reference_source.confirm_printing)
            except Exception:
                continue                      # optional evidence never breaks the queue
            snap["reference_receipt"] = quote["receipt"]
            snap["shop_key"] = adapter.key
    return answer
