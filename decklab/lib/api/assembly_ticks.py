"""Semantic task identities for the private packing checklist."""
import copy
import hashlib
import json

from decklab.lib.state import rules
from .common import ApiError, _CONTROL_RE

MAX_ID = 1000
TOKEN_TASK_FIELDS = ("front", "back", "set", "front_collector_number", "back_collector_number",
                     "finish", "quantity", "front_details", "back_details")


def token_packing_keys(result, rows):
    """A copy with bounded per-need identities for the physical token cards a tick pulls.

    A need may match many long-detail rows. Hash those facts once on the server rather
    than making an unbounded browser task id. Display prose, row positions and notes do
    not change a physical task; printing, pairing, details, quantity and used face do.
    Sorting all ready/check candidates preserves the identity when inventory is reordered.
    A stand-in tick pulls only the first suggested card, as assemblyTokenTasks does.
    Counters and dice are read-only reminders, outside these token-card tick identities.
    """
    answer = copy.deepcopy(result)
    for need in answer.get("needs", []):
        state = need.get("state")
        candidates = (need.get("cards") or []) if state in ("ready", "check") else (
            (need.get("stand_ins") or [])[:1] if state == "differs" else [])
        physical = []
        for candidate in candidates:
            index = candidate.get("row")
            row = rows[index] if isinstance(index, int) and 0 <= index < len(rows) else candidate
            facts = [row.get(field, "") for field in TOKEN_TASK_FIELDS]
            facts[TOKEN_TASK_FIELDS.index("quantity")] = int(row.get("quantity") or 0)
            physical.append(json.dumps([candidate.get("side"), facts], ensure_ascii=False, separators=(",", ":")))
        identity = [need.get(field) for field in ("key", "name", "kind", "state", "pt")]
        identity += [sorted(need.get(field) or []) for field in ("colors", "keywords")]
        payload = json.dumps([identity, sorted(physical)], ensure_ascii=False, separators=(",", ":"))
        need["packing_key"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return answer


def task_ids(values):
    """Bounded semantic ids, kept only in the collector's private checklist."""
    if not isinstance(values, list) or len(values) > rules.MAX_PACKING_TASKS:
        raise ApiError(400, f"Choose at most {rules.MAX_PACKING_TASKS} packing tasks")
    for value in values:
        if not isinstance(value, str) or not value or len(value) > MAX_ID or _CONTROL_RE.search(value):
            raise ApiError(400, f"Each packing task needs text of at most {MAX_ID} characters")
        try:
            value.encode("utf-8")
        except UnicodeError:
            raise ApiError(400, "Each packing task must be valid Unicode text") from None
    return list(dict.fromkeys(values))
