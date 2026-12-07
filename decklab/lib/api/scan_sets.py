"""Identify a set or consult its catalogue independently of card, token or inventory identity."""
from datetime import date
from io import BytesIO

from decklab.lib import cards, scan_focus, scan_printing_footer, scan_set_model, scan_visual

from . import collection_scan, guard, scan_printings
from .collection import space_param
from .common import ApiError, _keys, _parse_body
from .settings import _writer


_PERMISSION = {"collection": "collection.edit", "audit": "cards.audit", "token": "tokens.edit"}


def _index_sets(registry):
    """Supplement an installed registry from the public index, including newly indexed sets."""
    try:
        extra = cards.additional_paper_sets(registry.keys())
    except (OSError, RuntimeError, ValueError, EOFError, KeyError):
        return {}
    if registry:
        return {code: {**row, "catalogue_source": "local_index"} for code, row in extra.items()}
    return extra


def _catalogue_row(code, row, today):
    item = {"code": code, "name": row["name"], "set_type": row.get("set_type") or "",
            **{key: row[key] for key in ("release_status", "released_at", "catalogue_source") if row.get(key)}}
    if item.get("released_at") and item.get("release_status") in {None, "announced"}:
        item["release_status"] = "announced" if item["released_at"] > today else "released"
    return item


def result(entries, votes, states, observed=None, *, footer_code=None):
    """Resolve independently observed cues to public set options; leave every choice to the user."""
    today = date.today().isoformat()
    public = [_catalogue_row(code, row, today) for code, row in entries.items()]
    public.sort(key=lambda row: (row["name"].casefold(), row["code"]))
    reasons = {}
    for cue in ("code", "symbol"):
        for code in votes.get(cue, ()):
            if (code in entries and entries[code].get("catalogue_source") != "local_index"
                    and cue not in reasons.setdefault(code, [])):
                reasons[code].append(cue)
    if (states.get("symbol") == "absent" and states.get("code") != "present"
            and not any(votes.get(cue) for cue in ("code", "symbol"))):
        for code, row in entries.items():
            symbol = row.get("symbol", {})
            footer = row.get("footer", {})
            if (symbol.get("can_be_absent") is True
                    and (states.get("code") != "absent" or footer.get("can_be_absent") is True)):
                reasons[code] = ["unmarked"]
    def order(code):
        # Alpha and Beta are familiar alternatives when the symbol region is confirmed blank.
        early = {"lea": 0, "leb": 1}.get(code, 2) if reasons[code] == ["unmarked"] else 2
        return -len(reasons[code]), early, entries[code]["name"].casefold(), code
    observations, matches = {}, {}
    for task in ("code", "symbol"):
        cue = (observed or {}).get(task, {})
        labels = [cue["label"]] if cue.get("label") and states.get(task) == "present" else []
        possible = list(cue.get("catalogue_matches", ())) if labels else []
        if task == "code" and footer_code:
            if footer_code not in labels:
                labels.append(footer_code)
            if footer_code in entries:
                footer = entries[footer_code].get("footer", {})
                if footer.get("status") == "uncertain":
                    possible.append(footer_code)
        if labels:
            observations[task] = {"labels": labels}
        field = "footer" if task == "code" else "symbol"
        for code in dict.fromkeys(possible):
            if code not in reasons and entries.get(code, {}).get(field, {}).get("status") == "uncertain":
                matches.setdefault(code, []).append(task)
    return {"catalogue": public, "cues": {cue: states.get(cue, "unreadable") for cue in ("code", "symbol")},
            "suggestions": [{"code": code, "reasons": reasons[code]} for code in sorted(reasons, key=order)],
            "observed": observations,
            "catalogue_matches": [{"code": row["code"], "reasons": matches[row["code"]]}
                                  for row in public if row["code"] in matches]}


def _visible_footer(code, entries):
    """A printed code can designate multiple products including conventionally marked tokens."""
    return {key for key, row in entries.items() if code in row.get("footer", {}).get("families", ())}


def _corners(photo):
    detection = scan_visual.identify(photo)
    if detection and detection.get("corners"):
        return detection["corners"]
    # A tightly framed token, art card or insert may lack an illustration-index entry.
    # Accept a card-shaped upright guide also supported by the scanner's cropper.
    try:
        from PIL import Image
        with Image.open(BytesIO(photo)) as im:
            x, y, r, b = scan_focus.card_bounds(im)
            if abs((r - x) / (b - y) - .716) <= .035:
                return [[cx / im.width, cy / im.height] for cx, cy in ((x, y), (r, y), (r, b), (x, b))]
    except (ImportError, OSError, ValueError):
        pass
    return None


def lookup(body):
    data = _parse_body(body, collection_scan.MAX_SCAN_BODY)
    profile = _writer(data)
    space = space_param(data.get("space"))
    mode = data.get("mode", "collection")
    permission = _PERMISSION.get(mode) if isinstance(mode, str) else None
    guard.require_space_write(profile, permission or "collection.edit", space)
    _keys(data, ("profile",), ("space", "mode", "photo", "corners"))
    if not permission:
        raise ApiError(400, "Choose the collection, audit or token scanner.")
    corners = scan_printings._corners(data["corners"]) if "corners" in data else None
    photo = collection_scan._photo(data["photo"])[0] if "photo" in data else None
    if corners and photo is None:
        raise ApiError(400, "Photo corners require a photo.")
    registry = scan_set_model.catalogue()
    source = "registry" if registry else "local_index"
    entries = _index_sets(registry) | registry
    if not entries:
        raise ApiError(503, "The paper set catalogue is unavailable. Install the set models or update card data.")
    votes, states, observed = {}, {}, {}
    footer_code = None
    if photo is not None:
        if not scan_printings._review_lock.acquire(blocking=False):
            raise ApiError(429, "Another printing comparison is in progress. Try again in a moment.")
        try:
            if corners is None:
                corners = _corners(photo)
            votes, states, observed = scan_set_model.inspect_details(photo, corners)
            if corners:
                literals = set(entries)
                for row in entries.values():
                    literals.update(row.get("footer", {}).get("families", ()))
                fields = scan_printing_footer.evidence(photo, ({"set": code} for code in literals), corners)
                if fields.get("set") in literals:
                    footer_code = fields["set"]
                    votes["code"] = sorted(set(votes.get("code", ())) | _visible_footer(footer_code, entries))
                    states["code"] = "present"
        finally:
            scan_printings._review_lock.release()
    return {"ok": True, "space": space, "source": source,
            **result(entries, votes, states, observed, footer_code=footer_code)}
