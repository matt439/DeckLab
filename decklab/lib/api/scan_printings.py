"""On-demand printing suggestions for one collection or audit scan."""
import math
import threading

from decklab.lib import cards, scan_printing_review

from . import collection_scan, guard
from .carddata import _require_cards
from .collection import space_param
from .common import MAX_NAME, ApiError, _flag, _keys, _parse_body
from .settings import _writer

_review_lock = threading.Lock()  # a cold reference cache must not monopolize ordinary scanning


def _corners(value):
    """Four normalized card corners in upright TL, TR, BR, BL order."""
    invalid = "Photo corners must be four ordered points around the card."
    if not isinstance(value, list) or len(value) != 4:
        raise ApiError(400, invalid)
    for point in value:
        if (not isinstance(point, list) or len(point) != 2 or
                any(type(v) not in (int, float) or not -.15 <= v <= 1.15 or not math.isfinite(v) for v in point)):
            raise ApiError(400, invalid)
    for i, (x, y) in enumerate(value):
        bx, by = value[(i + 1) % 4]
        cx, cy = value[(i + 2) % 4]
        if (bx - x) * (cy - by) - (by - y) * (cx - bx) <= 0:
            raise ApiError(400, invalid)
    return value


def compare(body):
    data = _parse_body(body, collection_scan.MAX_SCAN_BODY)
    profile = _writer(data)
    space = space_param(data.get("space"))
    guard.require_space_write(profile, "cards.audit" if data.get("audit") is True else "collection.edit", space)
    _keys(data, ("profile", "photo", "name"), ("space", "audit", "corners"))
    _flag(data, "audit")
    name = data["name"]
    if not isinstance(name, str) or not 0 < len(name.strip()) <= MAX_NAME:
        raise ApiError(400, "Choose the card name before comparing its printings.")
    corners = _corners(data["corners"]) if "corners" in data else None
    photo, _ = collection_scan._photo(data["photo"])
    _require_cards()
    canonical = cards.resolve(name.strip())
    if canonical is None:
        raise ApiError(400, "Choose a known card name before comparing its printings.")
    if not scan_printing_review.available():
        raise ApiError(503, "Printing comparison is unavailable on this server. Choose the printing by eye.")
    if not _review_lock.acquire(blocking=False):
        raise ApiError(429, "Another printing comparison is in progress. Try again in a moment.")
    try:
        answer = scan_printing_review.review(photo, canonical, corners)
    finally:
        _review_lock.release()
    # The comparison ranks public paper printings. The collector observes the
    # finish and the existing workflow applies their choice to the current copy.
    answer["proposals"] = collection_scan._proposals(answer["proposals"], space, count_owned=False)
    if "unmarked_choices" in answer:
        answer["unmarked_choices"] = collection_scan._proposals(answer["unmarked_choices"], space, count_owned=False)
    return {"ok": True, "space": space, **answer}
