"""GET /api/cards/rulings?name=<name>[&set=<code>&number=<number>]: Scryfall rulings (E1-S25;
decklab/lib/rulings.py downloads and reads them). Rulings are public card data, so every viewer gets the
same answer, as /api/cards/search's.
"""
from decklab.lib import rulings

from .card_details import _lookup_card


def card_rulings(name=None, set=None, number=None):
    """{"name" (exact), "available" (False while the PC has no rulings file yet), "updated" (Scryfall's date
    of the file, or None), "rulings": [{"date", "source" ("wotc", "scryfall" or ""), "text"}], oldest first}.
    A printing disambiguates same-name versions. Invalid names or printing fields get 400, an unknown card
    or mismatched printing gets 404, and missing card data gets 503."""
    card, _ = _lookup_card(name, set, number)
    found, updated = rulings.for_card_with_date(card)
    return {"name": card["name"], "available": found is not None, "updated": updated,
            "rulings": found or []}
