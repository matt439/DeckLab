"""Store rules for the evidence from a physical collection section count."""
from hashlib import sha256
import json
import re

from ..inventory.rules import TOKEN_ID_FIELDS, token_identity
from . import Invalid, Unavailable

MAX_COUNT = 9_007_199_254_740_991
UNIDENTIFIED = "unidentified"
SUMMARY = ("digest", "expected", "observed", "missing", "surplus", "extra", "mismatch_rows", "differences")
_ROW_TEXT = ("name", "set", "collector_number", "finish")
_ROW_KEYS = {*_ROW_TEXT, "expected", "observed"}
_OPTIONAL_TEXT = ("description", "location", "manualLabel")
_ROW_EXTRAS = {*_OPTIONAL_TEXT, "key", "token", "estimated", "choice"}
INVALID = "The collection audit counts are invalid."
CHANGED = "Someone recorded an audit for this section while it was open. Open the section again."
MIGRATE = "Collection audits need the database's migration 0031 (python -m decklab.db migrate on the PC)."
UNAVAILABLE = "The stored collection audit could not be read."
INDEPENDENT = "A collection audit needs an independent save."
RECONCILIATION_REASON = "Reconciled the collection with the collector's selected physical count."


class MissingSchema(Unavailable):
    """A count cannot be saved before migration 0031."""


def section_key(value):
    if not isinstance(value, str) or not value or len(value) > 200 or not value.isprintable():
        raise Invalid("The collection audit section is invalid.")
    return value


def expectation(value):
    if type(value) is not int or not 0 <= value < MAX_COUNT:
        raise Invalid("The collection audit revision is invalid.")
    return value


def _count(value):
    if type(value) is not int or not 0 <= value <= MAX_COUNT:
        raise Invalid(INVALID)
    return value


def _valid_text(value):
    return isinstance(value, str) and "\0" not in value


def token_key(row):
    """Identify the physical pair consistently in the section and its saved differences."""
    identity = json.dumps(token_identity(row), ensure_ascii=True, separators=(",", ":"))
    return "token-" + sha256(identity.encode()).hexdigest()


def _validate_identity(row):
    key = row.get("key")
    if key == UNIDENTIFIED:
        if (row.keys() != _ROW_KEYS | {"key", "choice"} or row["choice"] != "current"
                or row["name"] != "Unidentified copies" or any(row[field] for field in _ROW_TEXT[1:])
                or row["expected"] != 0 or row["observed"] < 1):
            raise Invalid(INVALID)
        return
    if "choice" in row and (row["choice"] not in ("current", "scanned") or (row["choice"] == "scanned" and not key)):
        raise Invalid(INVALID)
    if "estimated" in row and type(row["estimated"]) is not bool:
        raise Invalid(INVALID)

    if "key" not in row and "token" not in row:
        return  # 0031 initially stored the display fields alone.
    if not _valid_text(key) or not key:
        raise Invalid(INVALID)
    if "token" not in row:
        if key != "|".join(row[field].lower() for field in _ROW_TEXT[1:]):
            raise Invalid(INVALID)
        return
    token = row["token"]
    if (not isinstance(token, dict) or token.keys() != set(TOKEN_ID_FIELDS)
            or not all(_valid_text(value) for value in token.values()) or key != token_key(token)
            or not token["front"] or token["set"] != row["set"] or token["finish"] != row["finish"]
            or token["front_collector_number"] != row["collector_number"]):
        raise Invalid(INVALID)


def _preserve_observations(previous, summary):
    """A decision about a saved count can add a verified identity and choice but cannot rewrite the count."""
    if previous is None or any(previous[field] != summary[field] for field in
                               ("expected", "observed", "missing", "surplus", "extra")):
        raise Invalid(INVALID)
    previous_rows = previous["differences"]
    updated_rows = summary["differences"]
    # Previously these copies existed only in the separate extra total. Keeping
    # their recorded count gives that quantity a decision without inventing a card.
    if not any(row.get("key") == UNIDENTIFIED for row in previous_rows):
        updated_rows = [row for row in updated_rows if row.get("key") != UNIDENTIFIED]
    if len(previous_rows) != len(updated_rows):
        raise Invalid(INVALID)
    for before, after in zip(previous_rows, updated_rows):
        evidence = dict(after)
        if "choice" not in before:
            evidence.pop("choice", None)
        if "key" not in before and "token" not in after:
            evidence.pop("key", None)
        if before != evidence:
            raise Invalid(INVALID)


def reconcile_inventory(space, snapshot, storage, previous, review, *, resolve_saved):
    """Validate the count and its proposed inventory snapshot before either is written."""
    from copy import deepcopy
    from ..inventory import changes, paths

    summary, requested = review(changes.detach(snapshot), storage, deepcopy(previous))
    validate(summary)
    if resolve_saved:
        _preserve_observations(previous, summary)
    after = changes.prepare(snapshot, requested)
    changed = set(changes.changed_paths(snapshot, after))
    if changed - {paths.collection(space), paths.locations(space), paths.tokens(space)}:
        raise Invalid("A storage audit can only correct its own collection, token cards and storage locations.")
    return summary, after if changed else None


def identified_extra(differences):
    """Recognized unlisted copies are a subset of the separate extra total."""
    return sum(row["observed"] for row in differences if row["expected"] == 0 and row.get("key") not in (None, UNIDENTIFIED))


def validate(summary):
    """Check that the differences explain the totals, including unlisted extras."""
    if not isinstance(summary, dict) or summary.keys() != set(SUMMARY):
        raise Invalid(INVALID)
    digest = summary["digest"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise Invalid(INVALID)
    for key in SUMMARY[1:-1]:
        _count(summary[key])
    differences = summary["differences"]
    if not isinstance(differences, list) or len(differences) != summary["mismatch_rows"]:
        raise Invalid(INVALID)
    missing = surplus = listed_expected = 0
    keys = set()
    for row in differences:
        if not isinstance(row, dict) or row.keys() - _ROW_EXTRAS != _ROW_KEYS:
            raise Invalid(INVALID)
        labels = [*(row[key] for key in _ROW_TEXT), *(row.get(key, "") for key in _OPTIONAL_TEXT)]
        if not all(_valid_text(label) for label in labels) or not row["name"]:
            raise Invalid(INVALID)
        expected, observed = _count(row["expected"]), _count(row["observed"])
        if expected == observed:
            raise Invalid(INVALID)
        _validate_identity(row)
        if "key" in row:
            if row["key"] in keys:
                raise Invalid(INVALID)
            keys.add(row["key"])
            if expected == 0:
                continue
        listed_expected += expected
        missing += max(0, expected - observed)
        surplus += max(0, observed - expected)
    unidentified = summary["extra"] - identified_extra(differences)
    if (missing != summary["missing"] or surplus != summary["surplus"] or listed_expected > summary["expected"]
            or unidentified < 0 or any(row.get("key") == UNIDENTIFIED and row["observed"] != unidentified for row in differences)
            or summary["expected"] - missing + surplus + summary["extra"] != summary["observed"]):
        raise Invalid(INVALID)
