"""The library's popular-decks line (E3-S36, design/visual-design.md 4.1 and 4.2): GET /api/library/gauntlet,
each visible deck's Planned list against its format's standard sample of popular decks, read from cached results.
A library request never starts a test.

    library_gauntlet_view()
                        {"formats": {"commander" | "constructed": {"state": "ok" | "no_catalogue" | "error",
                                                                   "size": the standard sample's decks or None}},
                         "decks": {deck id: {"format", "state",
                                             "overall": {rate, low, high, optional evidence counts and rate_unavailable}
                                                        or None, "played",
                                             "of", "games", "updated", "before": {rate, low, high, updated} or None,
                                             "older": {reason, opponents, of, overall, updated, earlier} or None,
                                             "trial": True for a trial deck (E3-S39: "Not owned")}},
                         "notes": [gauntlet_board.STILL_LOOKING?], "error": None or NO_NUMBERS}

Each viewer sees only decks their space can read. A format whose numbers can't be worked out
is "error" (and the answer's error NO_NUMBERS): its decks are left out, never shown as untested.
"""
import traceback

from . import common, forge_runs, gauntlet_board, gauntlet_page

FORMATS = ("commander", "constructed")
NO_NUMBERS = "The popular-decks numbers can't be worked out on the PC now."
FIELDS = ("state", "overall", "played", "of", "games", "updated", "before", "older", "trial")


def library_gauntlet_view():
    """GET /api/library/gauntlet: see the module docstring (200 always)."""
    out = {"formats": {}, "decks": {}, "notes": [], "error": None}
    try:
        forge = forge_runs._forge_module()
        g = gauntlet_page._gauntlet(forge)
        seen = forge_runs._Seen()
    except Exception:
        common._log(f"The library's popular-decks numbers can't be worked out:\n{traceback.format_exc()}")
        out["formats"] = {fmt: {"state": "error", "size": None} for fmt in FORMATS}
        out["error"] = NO_NUMBERS
        return out
    for fmt in FORMATS:
        try:
            standard, rows, notes = gauntlet_board.standing(fmt, forge, g, seen)
        except Exception:
            common._log(f"The library's {fmt} popular-decks numbers can't be worked out:\n{traceback.format_exc()}")
            out["formats"][fmt] = {"state": "error", "size": None}
            out["error"] = NO_NUMBERS
            continue
        if standard is None:
            out["formats"][fmt] = {"state": "no_catalogue", "size": None}
            continue
        out["formats"][fmt] = {"state": "ok", "size": len(standard.get("decks") or ()) or None}
        for row in rows:
            out["decks"][row["deck"]["id"]] = {"format": fmt, **{k: row.get(k) for k in FIELDS}}
        out["notes"] += [n for n in notes if n not in out["notes"]]
    return out
