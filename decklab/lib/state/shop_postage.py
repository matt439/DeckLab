"""Validate retained postage settings from migration 0021 for the database check."""
import re
from decimal import Decimal, InvalidOperation

from . import Invalid

FIELDS = ("postage_aud", "free_over_aud")
KEY = re.compile(r"[a-z][a-z0-9_-]{0,39}")
AMOUNT = re.compile(r"\d{1,4}(?:\.\d{1,2})?")
MAX_SHOPS = 20


def amount(value, what):
    """A money amount as "12.50" text, or None for unknown (None or blank)."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise Invalid(f"{what} must be an amount in AUD such as 8.50, or blank when unknown")
    text = str(value).strip()
    if not text:
        return None
    if not AMOUNT.fullmatch(text):
        raise Invalid(f"{what} must be an amount in AUD from 0 to 9999.99, with at most two decimal places")
    try:
        return f"{Decimal(text).quantize(Decimal('0.01'))}"
    except InvalidOperation:
        raise Invalid(f"{what} must be an amount in AUD") from None


def normalize(value):
    """Return the saved form, independent of currently configured shops."""
    if isinstance(value, dict) and set(value) == {"v", "shops"}:
        if value.get("v") != 1:
            raise Invalid("Unknown postage record version")
        value = value["shops"]
    if not isinstance(value, dict):
        raise Invalid("shops must be an object of each shop's postage")
    if len(value) > MAX_SHOPS:
        raise Invalid(f"At most {MAX_SHOPS} shops' postage can be saved")
    out = {}
    for key in sorted(value):
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise Invalid("A shop key must be lowercase letters, digits, - or _")
        rules = value[key]
        if not isinstance(rules, dict) or set(rules) - set(FIELDS):
            raise Invalid(f"{key}'s postage must be an object of postage_aud and free_over_aud")
        shown = {field: amount(rules.get(field), field) for field in FIELDS}
        if any(item is not None for item in shown.values()):
            out[key] = shown
    return {"v": 1, "shops": out}
