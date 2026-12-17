"""Pure set-resolution helpers for set-model coverage audits and scene evaluation."""
from datetime import date

from decklab.lib import cards


def _index_sets(registry):
    """Supplement an installed registry from the public index, including newly indexed sets."""
    try:
        extra = cards.additional_paper_sets(registry.keys())
    except (OSError, RuntimeError, ValueError, EOFError, KeyError):
        return {}
    source = {"catalogue_source": "local_index"} if registry else {}
    return {code: {**row, **source, "footer": {"status": "uncertain"}} for code, row in extra.items()}


def _catalogue_row(code, row, today):
    item = {
        "code": code,
        "name": row["name"],
        "set_type": row.get("set_type") or "",
        **{key: row[key] for key in ("release_status", "released_at", "catalogue_source") if row.get(key)},
    }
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
        return -len(reasons[code]), entries[code]["name"].casefold(), code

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
    return {
        "catalogue": public,
        "cues": {cue: states.get(cue, "unreadable") for cue in ("code", "symbol")},
        "suggestions": [{"code": code, "reasons": reasons[code]} for code in sorted(reasons, key=order)],
        "observed": observations,
        "catalogue_matches": [
            {"code": row["code"], "reasons": matches[row["code"]]}
            for row in public if row["code"] in matches
        ],
    }


def _visible_footer(code, entries):
    """A printed code can designate multiple products including conventionally marked tokens."""
    return {key for key, row in entries.items() if code in row.get("footer", {}).get("families", ())}
