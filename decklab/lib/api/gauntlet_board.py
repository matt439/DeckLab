"""Cached standard-opponent results for each deck visible in the library.

A row depends on the saved list, opponent sample, game files and run notes. The outer
cache also includes the viewer's visible decks and catalogue revision. When a space
has results from an earlier list, look up at most MAX_WALKS histories per request.
An incomplete or failed history lookup leaves the cache open for a later read.
"""
import threading
import time
import traceback
from collections import OrderedDict

from decklab.lib import decks, inventory, permissions
from decklab.lib.gauntlet import result_figure, trial_excluded, without

from . import common, gauntlet_page, guard
from .library import is_half, viewer_decks_revision

MAX_WALKS = 8
ROW_CACHE = 256
CACHE_S = 600
UNREADABLE = "Forge can't read this list."
NO_ROW = "Its results can't be worked out on the PC now."
STILL_LOOKING = "Some lists' earlier results are still being looked at."
HISTORY_NOTES = (gauntlet_page.gauntlet_before.NO_HISTORY, gauntlet_page.gauntlet_before.NOT_ALL)

_rows = OrderedDict()               # row key -> (fingerprint, time, row)
_answers = {}                       # answer key -> (fingerprint, time, (rows, notes))
_flights = {}                       # answer key -> its build's lock
_lock = threading.Lock()


def _stamp(folder):
    """(count, newest mtime, total size) of the saved results and field notes: changes when a game is saved."""
    count = newest = size = 0
    for pattern in ("*.json", "field/*.json"):
        try:
            paths = list(folder.glob(pattern))
        except OSError:
            continue
        for path in paths:
            try:
                stat = path.stat()
            except OSError:
                continue
            count, newest, size = count + 1, max(newest, stat.st_mtime_ns), size + stat.st_size
    return count, newest, size


def clear_cache():
    """Forget every kept row and answer (tests)."""
    with _lock:
        _rows.clear()
        _answers.clear()
        _flights.clear()


# ============================================================ the rows

def _usable(summary, fmt):
    """True for a library summary the board lists: readable, a Planned list, this format, no half."""
    if summary.get("error") or "target" not in (summary.get("versions") or ()) or is_half(summary):
        return False
    return gauntlet_page._format({"kind": decks.engine_kind(summary)}) == fmt


def _deck(summary, entry):
    return {"id": summary["id"], "title": summary.get("title"), "kind": summary.get("kind"), "version": "target",
            "card_sha": entry["card_sha"] if entry else None}


def _blank(summary, entry, state="untested", problem=None):
    return {"deck": _deck(summary, entry), "trial": bool(summary.get("trial")), "state": state,
            "problem": problem, "overall": None, "played": 0, "of": 0, "games": 0, "updated": None,
            "before": None, "older": None, "notes": []}


def _row_of(summary, entry, fields):
    """A board row from _summary_of's fields."""
    older = fields.get("older")
    notes = [n for n in fields.get("notes") or () if n in HISTORY_NOTES]
    return dict(_blank(summary, entry), state=fields["state"], overall=result_figure(fields.get("overall")),
                played=fields["played"], of=fields["of"], games=fields["games"], updated=fields.get("updated"),
                before=result_figure(fields.get("before"), "updated", "played", "of", "games"),
                older=None if not older else {"reason": older.get("reason"), "opponents": older.get("opponents"),
                                              "of": older.get("of"), "overall": result_figure(older.get("overall"), "games"),
                                              "updated": older.get("updated"), "earlier": bool(older.get("earlier"))},
                notes=notes)


def _space(summary):
    return permissions._deck_space(summary.get("id")) or summary.get("space") or permissions.HOME


def _entries(forge, visible):
    """[(summary, Forge entry or None)] of the visible decks' Planned lists."""
    out = []
    for summary in visible:
        try:
            sections = decks.load_deck(summary["id"], "target")
            entry = forge.entry(summary["id"], "target", summary["title"], decks.engine_kind(summary), sections)
        except Exception:
            common._log(f"The board can't read {summary['id']}:\n{traceback.format_exc()}")
            entry = None
        out.append((summary, entry))
    return out


def _orphans(g, fmt, made, others=()):
    """{space: stamps of the run notes of lists no deck of the space has today} for the spaces in made;
    others: [(summary, entry)] of the spaces' decks the viewer doesn't see (only their lists are used)."""
    noted = getattr(g, "noted", None)
    out = {}
    for space in {_space(s) for s, _ in made}:
        if noted is None:
            out[space] = ()
            continue
        try:
            found = noted(fmt, space)
        except Exception:
            common._log(f"The gauntlet's run notes can't be listed:\n{traceback.format_exc()}")
            found = {}
        today = {e["card_sha"] for s, e in (*made, *others) if e and _space(s) == space}
        out[space] = tuple(sorted((sha, stat) for sha, stat in found.items() if sha not in today))
    return out


def _stamps(g, entry, standard, cat, space):
    """forge.gauntlet.stamps for the row, or None (no stamps: the row isn't kept)."""
    stamps = getattr(g, "stamps", None)
    if stamps is None:
        return None
    try:
        return stamps(entry, standard, cat, space)
    except Exception:
        common._log(f"The gauntlet stamps of {entry['id']} can't be worked out:\n{traceback.format_exc()}")
        return None


def _work_row(forge, g, summary, entry, cat, standard, space, walk):
    """(row, what) of one list: what is "walked" when its history was looked at, "later" when it
    would have been but the bound is used up (walk "later": the row shows as untested), else None.
    walk is "yes", "no" or "later"."""
    has_notes = getattr(g, "has_notes", None)
    what = []

    def before(played):
        if played:
            return False
        own = "older" if has_notes is not None and has_notes(entry, space) else False
        if walk == "no":
            return own
        what.append("walked" if walk == "yes" else "later")
        return True if walk == "yes" else own
    try:
        fields = gauntlet_page._summary_of(forge, g, summary, entry, cat, standard, before=before)
    except Exception:
        common._log(f"The board row of {entry['id']} can't be worked out:\n{traceback.format_exc()}")
        return _blank(summary, entry, "unreadable", NO_ROW), None
    return _row_of(summary, entry, fields), (what or [None])[0]


def _rows_of(forge, g, fmt, cat, standard, made, snapshot, others=()):
    """(rows, notes, keep) of the visible lists, with a summary for each list (keep: False
    when the answer mustn't be cached); inside _held."""
    orphans = _orphans(g, fmt, made, others)
    rows, walks, later, unread = [], 0, False, False
    for summary, entry in made:
        if entry is None:
            rows.append(_blank(summary, None, "unreadable", UNREADABLE))
            continue
        space = _space(summary)
        mine = without(standard, trial_excluded(summary))      # a trial deck's: not its own precon
        stored = _stored(snapshot, summary["id"])
        walkable = bool(orphans.get(space))
        key = (summary["id"], space, entry["card_sha"], stored, (cat or {}).get("sha"), standard["id"], walkable)
        stamps = _stamps(g, entry, mine, cat, space)
        fingerprint = None if stamps is None else (stamps, orphans.get(space) if walkable else None)
        hit = _row_hit(key, fingerprint)
        if hit is not None:
            rows.append(dict(hit, deck=_deck(summary, entry), trial=bool(summary.get("trial"))))
            continue
        walk = "no" if not walkable else "yes" if walks < MAX_WALKS else "later"
        row, what = _work_row(forge, g, summary, entry, cat, mine, space, walk)
        walks += what == "walked"
        if what == "later":
            later = True            # not kept: a later read looks at its history
        elif gauntlet_page.gauntlet_before.NO_HISTORY in row["notes"]:
            unread = True           # not kept: the database may be back on the next read
        elif fingerprint is not None and row["state"] != "unreadable":
            _keep_row(key, fingerprint, row)
        rows.append(row)
    return rows, [STILL_LOOKING] if later else [], not (later or unread)


def _stored(snapshot, deck_id):
    """(revision, text sha256) of a deck text, or None (a product deck, or the snapshot can't say)."""
    try:
        found = snapshot.deck(deck_id) if snapshot is not None else None
    except Exception:
        return None
    return None if found is None else (getattr(found, "revision", None), getattr(found, "sha256", None))


def _row_hit(key, fingerprint):
    if fingerprint is None:
        return None
    with _lock:
        hit = _rows.get(key)
        if hit is None or hit[0] != fingerprint or time.monotonic() - hit[1] >= CACHE_S:
            return None
        _rows.move_to_end(key)
        return hit[2]


def _keep_row(key, fingerprint, row):
    with _lock:
        _rows[key] = (fingerprint, time.monotonic(), row)
        _rows.move_to_end(key)
        while len(_rows) > ROW_CACHE:
            _rows.popitem(last=False)


def _visible(fmt):
    """(the viewer's visible decks of the format, the same spaces' decks of it the viewer doesn't see)."""
    every = [s for s in decks.list_decks() if _usable(s, fmt)]
    visible = guard.visible_decks(every)
    shown, spaces = {s["id"] for s in visible}, {_space(s) for s in visible}
    return visible, [s for s in every if s["id"] not in shown and _space(s) in spaces]


def _built(forge, g, fmt, cat, standard, seen, visible, hidden=()):
    """(rows, notes) for the viewer's visible decks, kept as the module docstring says; hidden: the
    same spaces' decks the viewer doesn't see (for _orphans only)."""
    try:
        snapshot = inventory.current()
    except Exception:
        snapshot = None
    public = frozenset(guard.public_deck_spaces())
    key = (fmt, seen.space, seen.everything, public)
    revision = viewer_decks_revision([*visible, *hidden], snapshot) if snapshot is not None else None
    fingerprint = None if revision is None else (revision, (cat or {}).get("sha"), standard["id"],
                                                 _stamp(g.results_dir()))
    with _lock:
        flight = _flights.setdefault(key, threading.Lock())
    with flight:
        with _lock:
            hit = _answers.get(key)
        if fingerprint is not None and hit and hit[0] == fingerprint and time.monotonic() - hit[1] < CACHE_S:
            return hit[2]
        with gauntlet_page._held(forge):
            made = _entries(forge, visible)
            others = _entries(forge, hidden)
            rows, notes, keep = _rows_of(forge, g, fmt, cat, standard, made, snapshot, others)
        if fingerprint is not None and keep:
            with _lock:
                _answers[key] = (fingerprint, time.monotonic(), (rows, notes))
        return rows, notes


def standing(fmt, forge, g, seen):
    """The standard sample, each visible list's result, and any history lookup notes."""
    try:
        cat = g.catalogue(fmt)
        standard = g.standard(fmt, cat=cat)
    except forge.ForgeError:
        return None, [], []
    if not standard.get("decks"):
        return standard, [], []
    visible, hidden = _visible(fmt)
    if not visible:
        return standard, [], []
    rows, notes = _built(forge, g, fmt, cat, standard, seen, visible, hidden)
    return standard, rows, list(notes)
