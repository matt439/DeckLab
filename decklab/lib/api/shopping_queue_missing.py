"""Compatibility endpoints for clients that still request a single deck's queue review."""
from . import shopping_queue_combined as combined
from .common import _keys, _parse_body


def review_missing(body):
    data = _parse_body(body)
    _keys(data, ("profile", "deck"))
    combined._authorized(data)
    review = combined.review_decks([data["deck"]])
    review["deck"] = review.pop("decks")[0]
    if review["ready"]:
        del review["for"]
        for row in review["rows"]:
            del row["decks"]
    return review


def add_many(profile, data, expect):
    result = combined.add_combined(profile, {**data, "decks": [data["deck"]]}, expect)
    result["action"] = "add_many"
    result["deck"] = result.pop("decks")[0]
    del result["for"]
    return result
