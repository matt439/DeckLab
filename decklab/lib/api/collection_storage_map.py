"""Private Collection storage map and physical section audits."""
from contextlib import nullcontext
import re

from decklab.lib import cards, decks, inventory, state, storage_setting
from decklab.lib.state import collection_audits as audits

from . import collection_storage_reconcile as reconcile, collection_storage_sections as sections, guard
from .carddata import _require_cards
from .collection import scan_flag, space_choices, space_param
from .collection_edit import FINISHES, _picture_key, _printing_problem
from .common import NUMBER_RE, SET_RE, ApiError, _flag, _keys, _parse_body, state_errors
from .settings import _web_actor, _writer

MAX_BODY = 3 * 1024 * 1024
MAX_UNLISTED = 2000
_ID = re.compile(r"[0-9a-f]{64}")
_EXPECT = re.compile(r"(0|[1-9][0-9]{0,15}):([0-9a-f]{64})")
_STALE = "The expected cards in this section have changed. Open it again to check the latest list."
_UNPLACED = "Use Storage setup or the Card list to assign these cards to a storage section before auditing them."
_PRINTING = ("set", "collector_number", "finish")
_CARD_DISPLAY = ("name", *_PRINTING)
_EVIDENCE_FIELDS = (*_CARD_DISPLAY, "key", "estimated", "description", "location", "manualLabel", "token")
_UNLISTED = "Choose an exact paper card printing and finish for each named unlisted card."


def _private(space, profile):
    # Household participants share the home count. Publishing a collection does not publish its audits.
    if not guard.allowed(profile, "cards.audit", space) or not guard.sees_inventory(space, profile):
        raise ApiError(403, guard.COLLECTION_HIDDEN)


def _section_id(ident):
    if not isinstance(ident, str) or not _ID.fullmatch(ident):
        raise ApiError(400, "Open a storage section from the map.")
    return ident


def _section(found, ident, *, stale=False):
    for section in found:
        if section["id"] == ident:
            return section
    if stale:
        raise state.Conflict(_STALE)
    raise ApiError(404, "That storage section couldn't be found. Return to the map to see the current sections.")


def _digest(space, section):
    # The key already identifies both token faces. Labels and the token fields used by the
    # correction link do not change existing expectation receipts.
    rows = [{k: v for k, v in row.items() if k not in ("manualLabel", "token")} for row in section["rows"]]
    return sections.digest([1, space, section["id"], section["container"], section["place"], rows])


def _historical_differences(differences, rows):
    if all("key" in row for row in differences):
        return differences
    # The original result stored display fields only. A unique exact current playing row
    # proves its edit key; a token display name does not prove the physical pair.
    def display(row):
        return tuple(row[field] for field in _CARD_DISPLAY)

    exact = {}
    for row in rows:
        identity = display(row)
        exact[identity] = row["key"] if identity not in exact and "token" not in row else None
    return [{**row, "key": exact[display(row)]} if "key" not in row and exact.get(display(row)) else row
            for row in differences]


def _decision_key(row, index):
    # Old records can identify only a display row. Its position is bound to this audit revision.
    return row.get("key") or f"legacy-{index}"


def _public(space, section, saved, *, detail=False, fresh=True):
    answer = {key: value for key, value in section.items() if key != "rows"}
    if saved is None:
        return {**answer, "audit": None}
    comparable = fresh and section["auditable"]
    audit = {key: saved[key] for key in ("audited_at", "revision", "expected", "observed", "mismatch_rows",
                                        "extra", "missing", "surplus")}
    audit["current"] = saved["digest"] == _digest(space, section) if comparable else None
    if audit["current"]:
        audit["estimated"] = any(row["estimated"] for row in section["rows"])
    unidentified = saved["extra"] - audits.identified_extra(saved["differences"])
    unidentified_choice = next((row["choice"] for row in saved["differences"] if row.get("key") == audits.UNIDENTIFIED), None)
    audit["needs_review"] = bool((unidentified and not unidentified_choice)
                                 or any(not row.get("choice") for row in saved["differences"]))
    if detail:
        differences = [row for row in saved["differences"] if row.get("key") != audits.UNIDENTIFIED]
        differences = _historical_differences(differences, section["rows"]) if comparable else differences
        audit["differences"] = [{**row, "decision_key": _decision_key(row, i)} if "key" not in row and audit["current"]
                                else row for i, row in enumerate(differences)]
        audit["unidentified_extra"] = unidentified
        if unidentified_choice:
            audit["unidentified_choice"] = unidentified_choice
    return {**answer, "audit": audit}


def view(space=None, section=None):
    """GET /api/collection/storage-map, with an optional section ID for the count sheet."""
    space = space_param(space)
    viewer = guard.viewer()
    _private(space, viewer)
    ident = _section_id(section) if section is not None else None
    with state_errors(), nullcontext() if inventory.is_pinned() else inventory.pinned():
        saved = state.store().collection_audits(space)
        setup = storage_setting.read(space, seed=False)
        found, excluded = sections.build(space, setup, saved["sections"])
        ready = saved["ready"] and setup["ready"]
        stale = inventory.pinned_stale()
    fresh = setup["ready"] and not stale
    # The page uses editable for collection and storage setup controls, independently of audit writes.
    result = {"space": space, "spaces": space_choices(), "editable": guard.allowed(viewer, "collection.edit", space),
              "can_audit": True, "ready": ready and not stale}
    if not ready:
        result["message"] = "Deck Lab's database needs updating before you can record an audit."
    elif stale:
        result["message"] = "Deck Lab is showing its last available collection. Reload before recording an audit."
    if ident is None:
        result["containers"] = [{"name": container["name"], "sections": container["sections"], "capacity": container["capacity"]}
                                for container in setup["storage"]["containers"]]
        result.update(sections=[_public(space, item, saved["sections"].get(item["id"]), fresh=fresh) for item in found],
                      excluded=excluded)
        if any(row["estimated"] for item in found for row in item["rows"]):
            result["notice"] = "Some counts are estimated where Deck Lab can't identify exactly which copies are in deck boxes."
        return result
    selected = _section(found, ident)
    summary = saved["sections"].get(ident)
    recordable = result["ready"] and selected["auditable"]
    version = summary["revision"] if summary else 0
    result.update(section=_public(space, selected, summary, detail=True, fresh=fresh), rows=selected["rows"],
                  editable=result["editable"] and recordable, can_reconcile=recordable,
                  expect=f"{version}:{_digest(space, selected)}" if recordable else None)
    # The comparison needs fresh loose counts. Only recording an audit needs its history table.
    if fresh and selected["auditable"]:
        result["scan"] = scan_flag()
        result["excluded_names"] = sorted(decks.BASIC_LANDS)
    if not selected["auditable"]:
        result["message"] = selected.get("message", _UNPLACED)
    return result


def _number(value):
    return type(value) is int and 0 <= value <= audits.MAX_COUNT


def _unlisted(value):
    if not isinstance(value, list) or len(value) > MAX_UNLISTED:
        raise ApiError(400, f"Enter up to {MAX_UNLISTED:,} named unlisted printings.")
    result = {}
    for item in value:
        if not isinstance(item, dict):
            raise ApiError(400, _UNLISTED)
        _keys(item, (*_PRINTING, "quantity"))
        if not all(isinstance(item[field], str) for field in _PRINTING):
            raise ApiError(400, _UNLISTED)
        row = {field: item[field].strip() for field in _PRINTING}
        row["set"] = row["set"].lower()
        if (not SET_RE.fullmatch(row["set"]) or not NUMBER_RE.fullmatch(row["collector_number"])
                or row["finish"] not in FINISHES):
            raise ApiError(400, _UNLISTED)
        if not _number(item["quantity"]) or item["quantity"] == 0:
            raise ApiError(400, "Enter a positive whole count for each named unlisted printing.")
        key = _picture_key(row)
        if key in result:
            raise ApiError(400, "Combine the counts for each unlisted printing and finish into one entry.")
        result[key] = {**row, "key": key, "expected": 0, "observed": item["quantity"], "estimated": False}
    return result


def _named_differences(unlisted):
    if unlisted:
        _require_cards()
    for row in unlisted.values():
        set_code, number = row["set"], row["collector_number"]
        printing = cards.printing(set_code, number)
        if printing is None or cards.printing_card(set_code, number) is None or _printing_problem(printing, row):
            raise ApiError(400, _UNLISTED)
        name = cards.resolve(printing["name"])
        if name is None:
            raise ApiError(400, _UNLISTED)
        if name in decks.BASIC_LANDS:
            raise ApiError(400, "Set basic lands aside. Their loose copies are outside this audit.")
        yield {**row, "name": name}


def _count_result(selected, counts, extra, unlisted, digest):
    rows = selected["rows"]
    if counts.keys() != {row["key"] for row in rows}:
        raise ApiError(400, "Enter the observed count for every listed row in this section.")
    if not counts.keys().isdisjoint(unlisted):
        raise ApiError(400, "Enter a listed printing's count on its existing row.")
    differences = []
    missing = surplus = 0
    for row in rows:
        expected, observed = row["quantity"], counts[row["key"]]
        if observed != expected:
            difference = {field: row[field] for field in _EVIDENCE_FIELDS if field in row}
            differences.append({**difference, "expected": expected, "observed": observed})
            missing += max(0, expected - observed)
            surplus += max(0, observed - expected)
    differences.extend(_named_differences(unlisted))
    extra += sum(row["observed"] for row in unlisted.values())
    return {"digest": digest, "expected": selected["quantity"], "observed": sum(counts.values()) + extra,
            "extra": extra, "missing": missing, "surplus": surplus, "mismatch_rows": len(differences),
            "differences": differences}


def _observations(data):
    counts, extra = data["counts"], data["extra"]
    if not isinstance(counts, dict) or not _number(extra) or not all(_number(count) for count in counts.values()):
        raise ApiError(400, "Enter observed counts as whole numbers of zero or more.")
    return counts, extra, _unlisted(data.get("unlisted", []))


def _selected_section(snapshot, setup, space, ident, *, retain):
    if not setup["ready"]:
        raise audits.MissingSchema(audits.MIGRATE)
    if snapshot.stale:
        raise state.Conflict("Reload the storage section when the current collection is available.")
    with inventory.pinned(snapshot):
        found, _ = sections.build(space, setup, {ident} if retain else ())
    return _section(found, ident, stale=True)


def _choices(value):
    if not isinstance(value, dict) or any(not isinstance(v, str) or v not in ("current", "scanned")
                                          for v in value.values()):
        raise ApiError(400, "Choose the current or scanned count for each difference you want to resolve.")
    return value


def _choice_receipt(profile, space, ident, expect, saved, summary, choices, options, snapshot):
    # If a reviewed removal also removes row details, a subsequent metadata edit must require a new review.
    scanned = {key for key, value in choices.items() if value == "scanned"}
    affected = []
    if scanned:
        for row in snapshot.collection(space).rows:
            if _picture_key(row) in scanned:
                affected.append(row.as_dict())
        for row in snapshot.token_set(space).rows:
            if audits.token_key(row) in scanned:
                affected.append(row.as_dict())
    return sections.digest([1, profile["id"], space, ident, expect, saved, summary, choices,
                            {key: options[key] for key in choices}, affected])


def _review_options(snapshot, space, setup, selected, summary, choices):
    differences = summary["differences"]
    remaining = [row for row in differences if "choice" not in row]
    options = reconcile.review_options(snapshot, space, setup, selected, remaining)
    unknown = summary["extra"] - audits.identified_extra(differences)
    if unknown and not any(row.get("key") == audits.UNIDENTIFIED for row in differences):
        options[audits.UNIDENTIFIED] = {
            "owned": None, "next_owned": None,
            "blocked": "Identify these cards by printing and finish in a new count before changing owned copies."}
    for index, row in enumerate(differences):
        if not row.get("key") and not row.get("choice"):
            options[_decision_key(row, index)] = {
                "owned": None, "next_owned": None,
                "blocked": "This older count did not identify the physical printing. Recount this row to change its owned copies."}
    if choices.keys() - options.keys():
        raise ApiError(400, "Choose only unresolved differences from this audit.")
    for key, choice in choices.items():
        if choice == "scanned" and options[key]["blocked"]:
            raise ApiError(409, options[key]["blocked"])
    return options, remaining


def _save_choices(summary, choices):
    differences = summary["differences"]
    unknown = summary["extra"] - audits.identified_extra(differences)
    summary["differences"] = [{**row, "choice": choices[_decision_key(row, i)]} if _decision_key(row, i) in choices else row
                              for i, row in enumerate(differences)]
    if audits.UNIDENTIFIED in choices:
        summary["differences"].append({"key": audits.UNIDENTIFIED, "name": "Unidentified copies",
                                       "set": "", "collector_number": "", "finish": "",
                                       "expected": 0, "observed": unknown, "choice": "current"})
        summary["mismatch_rows"] += 1


def _dismiss_revision(value):
    if type(value) is int and 0 <= value < audits.MAX_COUNT:
        return value
    expect = _EXPECT.fullmatch(value) if isinstance(value, str) else None
    if expect:
        return int(expect[1])
    raise ApiError(400, "Open the section again before dismissing its saved audit.")


def _dismiss(profile, space, data):
    ident = _section_id(data["section"])
    version = _dismiss_revision(data["expect"])
    with state_errors():
        try:
            store = state.store()
            store.collection_audit_delete(space, ident, version, _web_actor(profile),
                                          "Dismiss a collection storage audit")
            with nullcontext() if inventory.is_pinned() else inventory.pinned():
                setup = storage_setting.read(space, seed=False)
                stale = inventory.pinned_stale()
                found, _ = sections.build(space, setup, ())
                selected = next((item for item in found if item["id"] == ident), None)
                active = selected is not None
                if not active:
                    retained, _ = sections.build(space, setup, {ident})
                    selected = next((item for item in retained if item["id"] == ident), None)
        except audits.MissingSchema:
            raise ApiError(409, audits.MIGRATE, reason="migration") from None
    if selected is None:
        selected = {"id": ident, "label": "Removed storage section", "container": None, "place": None,
                    "colour": None, "auditable": False, "quantity": 0, "token_quantity": 0, "rows": []}
    fresh = setup["ready"] and not stale
    recordable = active and fresh and selected["auditable"]
    return {"section": _public(space, selected, None, detail=True, fresh=fresh),
            "rows": selected["rows"],
            "expect": f"0:{_digest(space, selected)}" if recordable else None}


def record(body):
    """Preview, record or dismiss a section count and the individual differences the collector has resolved."""
    data = _parse_body(body, MAX_BODY)
    profile = _writer(data)
    space = space_param(data.get("space"))
    _private(space, profile)
    prior = _flag(data, "saved")
    preview = _flag(data, "preview")
    dismiss = _flag(data, "dismiss")
    if dismiss:
        if not prior:
            raise ApiError(400, "Only a saved audit can be dismissed.")
        _keys(data, ("profile", "section", "expect", "saved", "dismiss"), ("space",))
        return _dismiss(profile, space, data)
    required = ("profile", "section", "expect") + (() if prior else ("counts", "extra"))
    optional = ("space", "saved", "decisions", "receipt", "preview", "dismiss") + (() if prior else ("unlisted",))
    _keys(data, required, optional)
    ident = _section_id(data["section"])
    expect = _EXPECT.fullmatch(data["expect"]) if isinstance(data["expect"], str) else None
    if not expect:
        raise ApiError(400, "Open the section again before recording its count.")
    version = int(expect[1])
    choices = _choices(data.get("decisions", {}))
    if prior and not preview and not choices:
        raise ApiError(400, "Choose a difference to resolve.")
    if choices and not preview and (not isinstance(data.get("receipt"), str) or not _ID.fullmatch(data["receipt"])):
        raise ApiError(400, "Preview your choices before saving them.")
    observations = None if prior else _observations(data)
    selected = None
    plan = None

    def review(snapshot, setup, previous=None):
        nonlocal selected, plan
        selected = _selected_section(snapshot, setup, space, ident, retain=version > 0)
        current = _digest(space, selected)
        if not selected["auditable"] or current != expect[2]:
            raise state.Conflict(_STALE)
        if prior:
            if previous is None or previous["digest"] != current:
                raise state.Conflict("This saved count is out of date. Count the section again before applying choices.")
            summary = {key: previous[key] for key in audits.SUMMARY}
            summary["differences"] = _historical_differences(summary["differences"], selected["rows"])
        else:
            summary = _count_result(selected, *observations, current)
        if not preview and not choices:
            return summary

        options, remaining = _review_options(snapshot, space, setup, selected, summary, choices)
        receipt = _choice_receipt(profile, space, ident, data["expect"], prior, summary, choices, options, snapshot)
        if not preview and receipt != data["receipt"]:
            raise state.Conflict("The reviewed collection changes have changed. Preview your choices again.")

        updated = reconcile.apply_choices(snapshot, space, setup, selected, remaining, choices)
        if preview:
            plan = {"section_id": ident, "expect": data["expect"], "options": options, "receipt": receipt}
            return
        if "scanned" in choices.values():
            selected = _selected_section(updated.replace(revision=snapshot.revision + inventory.PREVIEW),
                                         setup, space, ident, retain=True)
            summary["digest"] = _digest(space, selected)
        _save_choices(summary, choices)
        return summary, updated

    with state_errors():
        try:
            store = state.store()
            if preview:
                saved = store.collection_audits(space)
                if not saved["ready"]:
                    raise audits.MissingSchema(audits.MIGRATE)
                previous = saved["sections"].get(ident)
                if (previous["revision"] if previous else 0) != version:
                    raise state.Conflict(audits.CHANGED)
                review(inventory.current(), storage_setting.read(space, seed=False), previous)
                return plan
            args = (space, ident, version, review, _web_actor(profile))
            if choices:
                saved = store.collection_audit_record(*args, "Reconcile a collection storage audit",
                                                      reconcile=True, resolve_saved=prior)
            else:
                saved = store.collection_audit_record(*args, "Record a collection storage audit")
        except audits.MissingSchema:
            raise ApiError(409, audits.MIGRATE, reason="migration") from None
    return {"section": _public(space, selected, saved, detail=True), "rows": selected["rows"],
            "expect": f"{saved['revision']}:{saved['digest']}"}
