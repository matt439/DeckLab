"""Precon coverage (E1-S24): MTGJSON's published precons (lib/precons.py) ranked
by how much of each one a space's free pool already covers, to pick the next
deck to build with the fewest purchases.

A precon's coverage is the share of its cards, plain basics left out (as the
pool leaves them out everywhere), that have a copy free for a new deck: owned
or on the way, less what built decks and intact products hold
(pool.free_copies). Every section counts, commander and sideboard included;
the display commander (the box's window card) doesn't.

Ranking every precon needs every precon's list, and fetching MTGJSON's deck
files one by one would be about 1,800 requests (and 0.2-0.7 MB each). So the
lists are kept here in a compact index, INDEX in precons' cache folder
(gitignored), with each deck's card counts and the published lines needed to recheck its printings:

    {"version": 2, "archive_at": <when the archive was last read>,
     "failed_at": {<file>: <last failed individual read>},
     "decks": {<file>: {"at": <when read>, "cards": [[name, count], ...], "total": cards,
                       "lines": [<LINE_FIELDS in order>, ...], "source_complete": <readable>,
                       "checked_build": <card index build>, "list_complete": <editor-valid>}}}

It's filled from MTGJSON's AllDeckFiles archive (ARCHIVE_URL, one download of
about 150 MB, streamed and never saved), read again after ARCHIVE_TTL. A
deck listed since then, or one released in the last RECENT_DAYS (MTGJSON
fills a new set's lists in over its first weeks), is read on its own
(DECK_URL, or the copy Add a precon cached) once its entry is older than
precons.TTL, up to SINGLES a refresh. A refresh runs in a background thread
(one at a time) started by the ranking when something is due; meanwhile the
ranking shows the decks already read, and says how many there are. A failed
refresh isn't tried again for RETRY_AFTER. Nothing here writes to the repo.

    from decklab.lib import pool, precon_coverage
    precon_coverage.rank(pool.load_pool("user2"), kind="commander")   # {"decks", "date", "status"}

Command line (from the repo root; the first slice of E1-S24, read only):

    python -m decklab.lib.precons coverage [--space S] [--format commander|casual] [--limit N]
        the precons best covered by the space's free pool, best first (--limit 0 prints all; it reads the lists
        first when the index needs it, in the foreground)
"""
import argparse
import http.client
import json
import lzma
import tarfile
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, timedelta

from decklab.lib import cards, config, decks, precons

INDEX = "coverage.json"
VERSION = 2
LINE_FIELDS = ("section", "name", "count", "set", "number", "finish", "full_art")
ARCHIVE_URL = "https://mtgjson.com/api/v5/AllDeckFiles.tar.xz"
ARCHIVE_TTL = 30 * 24 * 60 * 60     # seconds: published precon lists rarely change once complete
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024   # AllDeckFiles.tar.xz was 147.5 MB on 2026-10-28
ARCHIVE_TIMEOUT = 120               # seconds per socket operation of the archive's download
RECENT_DAYS = 120                   # a deck released since (or not yet): its list is read again after precons.TTL
SINGLES = 60                        # decks read on their own in one refresh
PAUSE = 0.2                         # seconds between them, to be gentle with MTGJSON
RETRY_AFTER = 60 * 60               # seconds after a failed refresh before another
SAVE_EVERY = 25                     # decks read on their own between saves of the index
FORMATS = ("commander", "casual")

_lock = threading.Lock()            # the index in memory, _state and the index's file
_state = {"running": False, "failed": None, "error": None}
_kept = {}                          # path -> ((mtime_ns, size), index)
_needs = {}                         # (file, at, card index build) -> canonical non-basic counts


def _path():
    return precons._cache_dir() / INDEX


def _empty():
    return {"version": VERSION, "archive_at": None, "decks": {}}


def _stamp(path):
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _index():
    """The index (see the module's docstring), read from its file once a change of it; an
    empty one when there's none or it can't be read."""
    path = _path()
    with _lock:
        key = _stamp(path)
        kept = _kept.get(path)
        if kept and (key is None or kept[0] == key):
            return kept[1]
        if key is None:
            return _empty()
        try:
            index = json.loads(path.read_text(encoding="utf-8"))
            if not (isinstance(index, dict) and index.get("version") in (1, VERSION)
                    and isinstance(index.get("decks"), dict)):
                raise ValueError("not an index")
            if index["version"] == 1:
                # Keep the previous counts available while refreshing the missing printing details.
                index.update(version=VERSION, archive_at=None)
        except (OSError, ValueError):
            index = _empty()
        _kept[path] = (key, index)
        return index


def _save(index):
    """Write index as the index's file (and keep it in memory). Callers hold _lock."""
    path = _path()
    previous = _stamp(path)
    data = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        _kept[path] = (_stamp(path), index)
    except OSError:
        _kept[path] = (previous, index)    # use the refreshed index until the old file changes


def _entry(data, now):
    """A deck's index entry from its MTGJSON data: every readable card of its boards (not the
    display commander), counted by name."""
    counts = Counter()
    read = precons.cards_of(data)
    for line in read["lines"]:
        counts[line["name"]] += line["count"]
    return {"at": now, "cards": sorted([name, n] for name, n in counts.items()),
            "total": sum(counts.values()), "source_complete": not read["problems"],
            "lines": [[line[field] for field in LINE_FIELDS] for line in read["lines"]]}


def _recent(deck, today):
    return not deck["released"] or deck["released"] >= (today - timedelta(days=RECENT_DAYS)).isoformat()


def _due(index, listed, now, today):
    """Missing and due recent decks, with previously failed reads behind work still to try."""
    have = index["decks"]
    failed = index.get("failed_at", {})
    due = [d["file"] for d in listed if "lines" not in have.get(d["file"], {})
           or (_recent(d, today) and now - have[d["file"]].get("at", 0) >= precons.TTL)]
    return sorted(due, key=lambda file: failed.get(file, 0))


def _archive_due(index, now):
    return not index.get("archive_at") or now - index["archive_at"] >= ARCHIVE_TTL


def _refresh_due(index, listed, now, today, card_build):
    entries = (index["decks"].get(deck["file"], {}) for deck in listed)
    return (_archive_due(index, now) or _due(index, listed, now, today)
            or any(entry.get("source_complete") and entry.get("checked_build") != card_build for entry in entries))


def _validate_lists(index, listed, card_build):
    from decklab.lib.api.precons import _published_draft

    for deck in listed:
        entry = index["decks"].get(deck["file"])
        if not entry or not entry.get("source_complete") or entry.get("checked_build") == card_build:
            continue
        lines = [dict(zip(LINE_FIELDS, row)) for row in entry["lines"]]
        _, problems = _published_draft(deck, {"lines": lines, "problems": []})
        # Readers can still hold the previous entry while the refresh runs.
        index["decks"][deck["file"]] = {**entry, "checked_build": card_build, "list_complete": not problems}


def _open_archive():
    """The archive's download, as a file object (the tests replace it)."""
    request = urllib.request.Request(ARCHIVE_URL, headers={"User-Agent": config.USER_AGENT})
    return urllib.request.urlopen(request, timeout=ARCHIVE_TIMEOUT)


class _Capped:
    """A file object read up to limit bytes, then an error (a stream has no size to check first)."""

    def __init__(self, raw, limit):
        self.raw, self.left = raw, limit

    def read(self, size=-1):
        data = self.raw.read(size if size is not None and size >= 0 else self.left + 1)
        self.left -= len(data)
        if self.left < 0:
            raise precons.PreconError(f"MTGJSON's deck archive is bigger than {MAX_ARCHIVE_BYTES // (1024 * 1024)} MB")
        return data


def _read_archive(files, now):
    """{file: entry} for the listed files the archive holds, streamed member by member."""
    found = {}
    response = _open_archive()
    try:
        with tarfile.open(fileobj=_Capped(response, MAX_ARCHIVE_BYTES), mode="r|xz") as archive:
            for member in archive:
                name = member.name.rsplit("/", 1)[-1]
                file = name[:-5] if name.endswith(".json") else None
                if file not in files or not member.isfile() or member.size > precons.MAX_DECK_BYTES:
                    continue
                handle = archive.extractfile(member)
                try:
                    data = json.loads(handle.read()).get("data")
                except (ValueError, AttributeError):
                    continue
                if isinstance(data, dict):
                    found[file] = _entry(data, now)
    finally:
        close = getattr(response, "close", None)
        if close:
            close()
    return found


def _read_one(file, now):
    """One deck's entry: from the copy Add a precon cached while it's fresh, else fetched (and
    not kept: the index is what's kept)."""
    path = precons._cache_dir() / "decks" / f"{file}.json"
    try:
        if now - path.stat().st_mtime < precons.TTL:
            data = json.loads(path.read_text(encoding="utf-8")).get("data")
            if isinstance(data, dict):
                return _entry(data, now)
    except (OSError, ValueError, AttributeError):
        pass
    raw = json.loads(precons._fetch(precons.DECK_URL.format(file), precons.MAX_DECK_BYTES))
    data = raw.get("data") if isinstance(raw, dict) else None
    if not isinstance(data, dict):
        raise ValueError(f"MTGJSON's file for {file} isn't a deck")
    return _entry(data, now)


_FAILURES = (OSError, ValueError, EOFError, lzma.LZMAError, tarfile.TarError, urllib.error.URLError,
             http.client.HTTPException, precons.PreconError)


def _down(error):
    """Whether error says MTGJSON can't be reached at all, not just that one file is wrong: a
    connection failure or a server error. An HTTPError is an OSError too, but a 4xx answer (a
    deck's file missing) is about that one file, so the other decks are still read."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code >= 500
    return isinstance(error, (OSError, http.client.HTTPException))


def refresh(listed=None, now=None, today=None):
    """Bring the index up to date for listed (deck_list()'s decks; read when None): the archive
    when it's due, then up to SINGLES due decks on their own. Returns the problems met, in words
    (a deck that couldn't be read is left as it was, and tried again next time)."""
    now = time.time() if now is None else now
    today = date.today() if today is None else today
    listed = precons.deck_list()["decks"] if listed is None else listed
    card_build = cards.info()["built_at"]
    problems = []
    index = _index()
    files = {d["file"] for d in listed}
    failed = {file: at for file, at in index.get("failed_at", {}).items() if file in files}
    index = {**index, "decks": dict(index["decks"]), "failed_at": failed}
    if _archive_due(index, now):
        try:
            read = _read_archive(files, now)
            index["decks"].update(read)
            for file in read:
                failed.pop(file, None)
            index["archive_at"] = now
        except _FAILURES as e:
            problems.append(f"MTGJSON's deck archive couldn't be read ({precons._text(str(e), 300) or type(e).__name__})")
        with _lock:
            _save(dict(index, decks=dict(index["decks"]), failed_at=dict(failed)))
    for n, file in enumerate(_due(index, listed, now, today)[:SINGLES]):
        if n:
            time.sleep(PAUSE)
        try:
            index["decks"][file] = _read_one(file, now)
            failed.pop(file, None)
        except _FAILURES as e:
            failed[file] = now
            problems.append(f"{file} couldn't be read ({precons._text(str(e), 300) or type(e).__name__})")
            if _down(e):
                break                       # MTGJSON is down: the rest would fail the same way
        if n % SAVE_EVERY == SAVE_EVERY - 1:
            with _lock:
                _save(dict(index, decks=dict(index["decks"]), failed_at=dict(failed)))
    _validate_lists(index, listed, card_build)
    with _lock:
        _save(index)
    return problems


def _start(work):
    """Run work in a daemon thread (the tests run it straight away)."""
    threading.Thread(target=work, name="precon-coverage", daemon=True).start()


def ensure(listed, index=None, now=None, today=None, card_build=None):
    """Start a background refresh when the index needs one and none is running or resting
    after a failure. Returns whether one is running."""
    now = time.time() if now is None else now
    today = date.today() if today is None else today
    index = _index() if index is None else index
    card_build = cards.info()["built_at"] if card_build is None else card_build
    with _lock:
        resting = _state["failed"] is not None and time.monotonic() - _state["failed"] < RETRY_AFTER
        if _state["running"] or resting or not _refresh_due(index, listed, now, today, card_build):
            return _state["running"]
        _state["running"] = True

    def work():
        try:
            problems = refresh(listed)
        except Exception as e:      # a background thread has no caller to tell: kept for the page
            problems = [f"The precon lists couldn't be read ({type(e).__name__})"]
        with _lock:
            _state.update(running=False, error=problems[0] if problems else None,
                          failed=time.monotonic() if problems else None)

    try:
        _start(work)
    except RuntimeError:            # no thread could be started: tried again by the next ranking
        with _lock:
            _state["running"] = False
    with _lock:
        return _state["running"]


def _canonical(name):
    """The exact Scryfall name (as the pool counts it), or the name as MTGJSON wrote it."""
    if decks.is_basic_land(name):
        return name
    return cards.resolve(name) or name


def _need(file, entry, card_build):
    """Copies of each non-basic card the deck lists, by canonical name (kept per entry)."""
    key = (file, entry.get("at"), card_build)
    need = _needs.get(key)
    if need is None:
        need = Counter()
        for name, count in entry.get("cards", []):
            name = _canonical(name)
            if not decks.is_basic_land(name):
                need[name] += count
        if len(_needs) > 20000:
            _needs.clear()
        _needs[key] = need
    return need


def kind_of(deck):
    """"commander" for a Commander precon, else "casual" (the format the ranking filters by)."""
    return "commander" if deck["type"] == "Commander Deck" else "casual"


def coverage(need, free):
    """(cards, covered) of a Counter of needed cards against free copies."""
    return sum(need.values()), sum(min(n, free.get(name, 0)) for name, n in need.items())


def rank(p, kind=None, deck_type=None, background=True):
    """The listed precons the index has read, showing complete lists before partial coverage:
    {"date" (MTGJSON's build), "decks": [deck_list() entry plus "kind", "cards" (non-basic
    cards), "covered", "free_now", "on_the_way", "missing", "share" (covered / cards)], "types" (the deck types of
    that format), "status": {"listed", "indexed" (of those, the decks read), "updating", "error"
    (the last refresh's first problem, or None), "read_at" (when the archive was read)}}. kind: "commander" or
    "casual" (None: both); deck_type: one of precons.TYPES (None: every one). background: start
    a refresh when one is due. PreconError when MTGJSON's deck list can't be had."""
    from decklab.lib import pool

    listed = precons.deck_list()
    card_build = cards.info()["built_at"]
    updating = ensure(listed["decks"], card_build=card_build) if background else False
    index = _index()
    free = pool.free_copies(p, separate_arrivals=True)
    physical = pool.physical_free_copies(p, free)
    rows, types = [], set()
    shown = [d for d in listed["decks"] if kind in (None, kind_of(d))]
    for d in shown:
        types.add(d["type"])
        entry = index["decks"].get(d["file"])
        if deck_type not in (None, d["type"]) or entry is None:
            continue
        need = _need(d["file"], entry, card_build)
        total, covered = coverage(need, free)
        if total:
            _, free_now = coverage(need, physical)
            complete = False if entry.get("source_complete") is False else None
            if entry.get("checked_build") == card_build:
                complete = entry.get("list_complete")
            rows.append({**d, "kind": kind_of(d), "cards": total, "covered": covered, "missing": total - covered,
                         "free_now": free_now, "on_the_way": covered - free_now, "list_complete": complete,
                         "share": round(covered / total, 4)})
    rows.sort(key=lambda r: (r["released"], r["name"]), reverse=True)
    rows.sort(key=lambda r: (r["list_complete"] is not True, -r["covered"] / r["cards"], r["missing"]))
    with _lock:
        error = _state["error"]
    return {"date": listed["date"], "decks": rows, "types": sorted(types),
            "status": {"listed": len(shown), "indexed": sum(1 for d in shown if d["file"] in index["decks"]),
                       "updating": updating, "error": error,
                       "read_at": index.get("archive_at")}}


def main(argv=None):
    import sys

    from decklab.lib import inventory, pool, spaces
    from decklab.lib.inventory import entry
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="python -m decklab.lib.precons coverage",
                                     description="Precons ranked by how much of each the space's free pool covers.")
    parser.add_argument("--space", default=spaces.HOME, help="whose pool: home (default) or a person's space")
    parser.add_argument("--format", choices=FORMATS, dest="kind", help="only Commander or only 60-card precons")
    parser.add_argument("--limit", type=int, default=20, help="how many to print (default 20; 0 prints all)")
    args = parser.parse_args(argv)
    if args.limit < 0:
        parser.error("--limit can't be negative")
    try:
        listed = precons.deck_list()["decks"]
        now = time.time()
        index = _index()
        if _refresh_due(index, listed, now, date.today(), cards.info()["built_at"]):
            print("Reading MTGJSON's precon lists (the first time downloads about 150 MB)...", flush=True)
            for problem in refresh(listed):
                print(f"  {problem}")
        with entry.command():       # the venv, and one inventory snapshot for the command
            result = rank(pool.load_pool(args.space), args.kind, background=False)
    except (precons.PreconError, inventory.Unavailable) as e:
        print(e, file=sys.stderr)
        return 2
    except (spaces.SpaceNotFound, FileNotFoundError, RuntimeError, ValueError) as e:
        print(e, file=sys.stderr)   # an unknown space, no card index yet, an unreadable pool
        return 1
    for d in result["decks"][:args.limit or None]:
        released = f", {d['released'][:4]}" if d["released"] else ""
        print(f"{d['share']:5.0%}  {d['covered']:3}/{d['cards']:<3} {d['name']} "
              f"({d['set_name'] or d['code'].upper()}, {d['type']}{released})")
    status = result["status"]
    print(f"{status['indexed']} of {status['listed']} precons' lists read; MTGJSON's lists of "
          f"{result['date'] or 'an unknown date'}.")
    return 0
