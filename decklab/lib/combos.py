"""Commander Spellbook's named two- and three-card combos, for the Commander checks (E9-S23;
design in decklab/design/commander-sources.md).

Usage (from the repo root):
    python -m decklab.lib.cards update [--force]    also refreshes the combo list

`cards.update()` calls update() here as a step of its own: it downloads
Commander Spellbook's public export (variants.json.gz, about 30 MB) into
decklab/data/combos/ when it's missing or more than MAX_BULK_AGE old (or with
--force), asking only for a newer file than the one on the PC (If-None-Match
and If-Modified-Since). A failed download keeps the old file. The export is
then reduced to separate two_card.json and three_card.json lists. Both keep only
Commander-legal named pieces (one copy each, no template or unreleased pieces).
The three-card list loads lazily, never raises the counted bracket and has no
early-game flag. A held two-card recipe with only a spare piece is not listed twice;
a third piece producing a new result remains a distinct recipe.

No decklist is ever sent anywhere: the public list is downloaded and matched
here, on the PC. Spellbook also offers to look up a submitted decklist; Deck
Lab doesn't use that.

From code:

    from decklab.lib import combos
    combos.find(commander_ids, deck_ids)   # {"timestamp", "version", "matches": [combo]}
    combos.find(commander_ids, deck_ids, near=True)  # one card away: each match + "missing" (E9-S25)
    combos.bracket_floor(combo)            # 1, 4 or 5: what the combo means for the bracket

A combo is {"id", "url", "cards": [{"oracle_id", "name", "must_be_commander"}],
"results": [Spellbook's result names, standalone ones first], "class",
"standalone"}. class is the most serious of its results, one of CLASSES.
standalone is False when every result needs something more to be useful (a
payoff: Gravecrawler + Phyrexian Altar loops, but does nothing alone).
Spellbook marks "Mass Land Denial" and "Lock" as helper results in every
combo, so those two describe the combo whatever their status: a lock needs
no payoff, and a combo that destroys lands counts as mass land denial.
find() raises ComboListError when the list can't be read: the checks then say
combos weren't checked, never that none were found.

The list's credit and link are in decklab/lib/stats/constants.py SOURCES
("commander-spellbook"). Its data has no stated licence; Spellbook's API
guidelines ask for credit and a link back.
"""
import gzip
import json
import os
import tempfile
import threading
import time
import urllib.error
from datetime import datetime
from pathlib import Path

from decklab.lib import card_index, cards, config
from decklab.lib.config import DATA

_INIT_COMBOS_DIR = DATA / "combos"
COMBOS_DIR = _INIT_COMBOS_DIR
_INIT_EXPORT_FILE = COMBOS_DIR / "variants.json.gz"
EXPORT_FILE = _INIT_EXPORT_FILE               # Spellbook's export, as downloaded
_INIT_META_FILE = COMBOS_DIR / "meta.json"
META_FILE = _INIT_META_FILE                   # when it was downloaded, its ETag and Last-Modified
_INIT_TWO_CARD_FILE = COMBOS_DIR / "two_card.json"
TWO_CARD_FILE = _INIT_TWO_CARD_FILE           # what the checks read


def _path(current, initial, name):
    return current if current != initial else config.data_dir() / "combos" / name


def _export_file():
    return _path(EXPORT_FILE, _INIT_EXPORT_FILE, "variants.json.gz")


def _meta_file():
    return _path(META_FILE, _INIT_META_FILE, "meta.json")


def _two_card_file():
    return _path(TWO_CARD_FILE, _INIT_TWO_CARD_FILE, "two_card.json")
EXPORT_URL = "https://json.commanderspellbook.com/variants.json.gz"
COMBO_URL = "https://commanderspellbook.com/combo/{id}/"
FORMAT = 2                  # two_card.json's layout; a file of another one is reduced again
                            # (2: locks and mass land denial from every result, more wins)
DOWNLOAD_TIMEOUT = 120      # seconds without data before a download gives up
CHUNK = 1 << 20             # characters read from the export at a time
MAX_VALUE = 64 << 20        # characters: one value in the export bigger than this is damage
MAX_MALFORMED = 0.05        # more than this share of combos unreadable: the export is bad

# The result classes, most serious first. A combo's class is its most serious
# result's (its standalone results', when it has some, plus any lock or mass
# land denial result).
CLASSES = ("mass_land_denial", "win", "infinite", "lock", "draw", "near_infinite", "other")


class ComboListError(ValueError):
    """A reduced combo list is missing, damaged or in an older layout."""


def three_path(two_card=None):
    """Separate lazily read sibling, including when a fixture overrides the two-card path."""
    return Path(two_card or _two_card_file()).with_name("three_card.json")


# --- Reducing the export -----------------------------------------------------

def result_class(name):
    """The class of one of Spellbook's result names ("Infinite creature ETB": infinite)."""
    text = " ".join(str(name).lower().split())
    if "mass land denial" in text:
        return "mass_land_denial"
    if "win the game" in text or ("loses the game" in text and ("opponent" in text or "player" in text)):
        return "win"
    if "exile" in text and ("opponent's library" in text or "opponents' libraries" in text
                            or "all libraries" in text):
        return "win"        # Helm of Obedience + Rest in Peace: nothing left to draw
    if text.startswith("you control") and "opponent" in text and "each of their turns" in text:
        return "lock"       # Mindslaver + Academy Ruins
    if text.startswith(("infinite ", "infinitely ")):
        return "infinite"
    if text == "lock" or text.endswith(" lock"):
        return "lock"
    if text.startswith("draw the game"):
        return "draw"
    if text.startswith("near-infinite"):
        return "near_infinite"
    return "other"


def _most_serious(classes):
    return min(classes, key=CLASSES.index, default="other")


def _reduce_variant(variant, pieces_count=2):
    """One export entry as a two-card combo, or None when it isn't one. Raises
    KeyError, TypeError or ValueError for an entry that can't be read."""
    if variant.get("status", "OK") != "OK" or variant.get("spoiler") is True:
        return None
    uses, requires = variant["uses"], variant["requires"]
    if not isinstance(uses, list) or not isinstance(requires, list):
        raise TypeError("uses and requires must be lists")
    if len(uses) != pieces_count or requires or variant["legalities"]["commander"] is not True:
        return None
    pieces = []
    for use in uses:
        if type(use["quantity"]) is not int or use["quantity"] != 1:
            return None
        card = use["card"]
        oracle_id, name = card["oracleId"], card["name"]
        if not (isinstance(oracle_id, str) and oracle_id and isinstance(name, str) and name):
            raise ValueError("a card without an oracle id or name")
        zones = use.get("zoneLocations") or []
        # "C" alone: it works only from the command zone. "C" beside other
        # zones (a hand, the battlefield) means it works from either.
        pieces.append({"oracle_id": oracle_id, "name": name,
                       "must_be_commander": use.get("mustBeCommander") is True or list(zones) == ["C"]})
    if len({piece["oracle_id"] for piece in pieces}) != pieces_count:
        return None
    results = []            # (name, status): S standalone, C contextual, H helper
    for produced in variant["produces"]:
        feature = produced["feature"]
        if not isinstance(feature["name"], str):
            raise ValueError("a result without a name")
        results.append((feature["name"], feature.get("status")))
    if not results:
        return None
    standalone = any(status == "S" for _, status in results)
    order = {"S": 0, "C": 1}
    names = list(dict.fromkeys(name for name, status in sorted(results, key=lambda r: order.get(r[1], 2))))
    classes = {result_class(name) for name, status in results if status == "S" or not standalone}
    # Spellbook marks "Mass Land Denial" and "Lock" as helper results
    # everywhere, so they count whatever their status.
    classes |= {result_class(name) for name, _ in results} & {"mass_land_denial", "lock"}
    combo_id = variant["id"]
    if not isinstance(combo_id, str) or not combo_id:
        raise ValueError("a combo without an id")
    return {"id": combo_id, "url": COMBO_URL.format(id=combo_id), "cards": pieces, "results": names,
            "class": _most_serious(classes), "standalone": standalone}


def _open_export(path):
    """The export as text: gzipped as downloaded, or plain JSON."""
    with open(path, "rb") as f:
        magic = f.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, encoding="utf-8")


def _stream_export(path, each):
    """Read the export without loading all 700 MB of it: every entry of its
    "variants" list goes to each(entry) as it's read, and the other top-level
    fields are returned (except "aliases", which isn't needed)."""
    decoder = json.JSONDecoder()
    top = {}
    with _open_export(path) as f:
        buf, pos, eof = "", 0, False

        def more():
            nonlocal buf, pos, eof
            chunk = f.read(CHUNK)
            if not chunk:
                eof = True
                return False
            buf, pos = buf[pos:] + chunk, 0
            if len(buf) > MAX_VALUE:
                raise ValueError("a value in the combo export is too large; the file may be damaged")
            return True

        def peek():
            nonlocal pos
            while True:
                while pos < len(buf) and buf[pos] in " \t\r\n":
                    pos += 1
                if pos < len(buf) or not more():
                    return buf[pos] if pos < len(buf) else ""

        def expect(char):
            nonlocal pos
            if peek() != char:
                raise ValueError(f"the combo export isn't in the expected layout (expected {char!r})")
            pos += 1

        def value():
            nonlocal pos
            peek()
            while True:
                try:
                    found, end = decoder.raw_decode(buf, pos)
                except json.JSONDecodeError:
                    if not more():
                        raise
                    continue
                if end == len(buf) and not eof and more():
                    continue        # a number at the end of a chunk may go on in the next
                pos = end
                return found

        expect("{")
        while peek() != "}":
            key = value()
            if not isinstance(key, str):
                raise ValueError("the combo export isn't in the expected layout")
            expect(":")
            if key == "variants":
                expect("[")
                while peek() != "]":
                    each(value())
                    if peek() == ",":
                        pos += 1
                expect("]")
            elif key == "aliases":
                value()
            else:
                top[key] = value()
            if peek() == ",":
                pos += 1
        expect("}")
    return top


def _write_reduced(dest, kept, seen, timestamp, version, started, pieces, log):
    data = {"format": FORMAT, "source": EXPORT_URL, "timestamp": timestamp,
            "version": version if isinstance(version, str) else None, "count": len(kept),
            "combos": kept}
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f"{dest.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    standalone = sum(1 for c in kept if c["standalone"])
    commander = sum(1 for c in kept if any(p["must_be_commander"] for p in c["cards"]))
    log(f"Combo list: {len(kept):,} {'two' if pieces == 2 else 'three'}-card combos of {seen[0]:,} ({standalone:,} standalone, "
        f"{commander:,} needing a commander; list of {timestamp[:10]}, version {version}), "
        f"reduced in {time.monotonic() - started:.0f} s")
    if seen[1]:
        log(f"  {seen[1]:,} entries couldn't be read and were left out")
    return len(kept)


def _reduce_export_both(export, dest2, dest3, log=print):
    """Stream the public export once to write both two_card.json and three_card.json."""
    kept2, kept3, seen = [], [], [0, 0]

    def each(variant):
        seen[0] += 1
        try:
            if not isinstance(variant, dict):
                raise TypeError("an entry that isn't an object")
            uses = variant.get("uses")
            if isinstance(uses, list) and len(uses) == 2:
                combo = _reduce_variant(variant, 2)
                if combo is not None:
                    kept2.append(combo)
            elif isinstance(uses, list) and len(uses) == 3:
                combo = _reduce_variant(variant, 3)
                if combo is not None:
                    kept3.append(combo)
        except (KeyError, TypeError, ValueError, AttributeError):
            seen[1] += 1

    started = time.monotonic()
    top = _stream_export(Path(export), each)
    timestamp, version = top.get("timestamp"), top.get("version")
    if not isinstance(timestamp, str) or not timestamp:
        raise ValueError("the combo export has no timestamp, so its date is unknown")
    if seen[1] > MAX_MALFORMED * max(seen[0], 1):
        raise ValueError(f"{seen[1]:,} of the combo export's {seen[0]:,} entries can't be read")
    if not kept2:
        raise ValueError(f"the combo export's {seen[0]:,} entries hold no two-card combos")
    _write_reduced(Path(dest2), kept2, seen, timestamp, version, started, 2, log)
    _write_reduced(Path(dest3), kept3, seen, timestamp, version, started, 3, log)
    return len(kept2), len(kept3)


def reduce_export(export=None, dest=None, log=print, *, pieces=2):
    """Reduce the public export to one requested piece count, leaving dest intact on damage.
    A validated empty triple list is meaningful; the longstanding pair list must be nonempty."""
    if pieces not in (2, 3):
        raise ValueError("Reduce two or three named pieces")
    export = Path(export or _export_file())
    dest = Path(dest or (_two_card_file() if pieces == 2 else three_path()))
    kept, seen = [], [0, 0]       # combos; [entries, unreadable entries]

    def each(variant):
        seen[0] += 1
        try:
            if not isinstance(variant, dict):
                raise TypeError("an entry that isn't an object")
            combo = _reduce_variant(variant, pieces)
        except (KeyError, TypeError, ValueError, AttributeError):
            seen[1] += 1
            return
        if combo is not None:
            kept.append(combo)

    started = time.monotonic()
    top = _stream_export(export, each)
    timestamp, version = top.get("timestamp"), top.get("version")
    if not isinstance(timestamp, str) or not timestamp:
        raise ValueError("the combo export has no timestamp, so its date is unknown")
    if seen[1] > MAX_MALFORMED * max(seen[0], 1):
        raise ValueError(f"{seen[1]:,} of the combo export's {seen[0]:,} entries can't be read")
    if not kept and pieces == 2:
        raise ValueError(f"the combo export's {seen[0]:,} entries hold no two-card combos")
    return _write_reduced(dest, kept, seen, timestamp, version, started, pieces, log)


# --- Downloading -------------------------------------------------------------

def _now():
    return card_index._now()


def _fresh(meta):
    try:
        downloaded = datetime.fromisoformat(meta["downloaded_at"])
    except (KeyError, TypeError, ValueError):
        return False
    return _export_file().exists() and _now() - downloaded <= cards.MAX_BULK_AGE


def _needs_reducing(meta):
    export_file, two_file = _export_file(), _two_card_file()
    if not export_file.exists():
        return False
    if not two_file.exists() or two_file.stat().st_mtime < export_file.stat().st_mtime:
        return True
    extra = three_path()
    return (meta.get("format") != FORMAT or meta.get("three_format") != FORMAT
            or not extra.exists() or extra.stat().st_mtime < export_file.stat().st_mtime)


def update(force=False, log=print):
    """Download the export when it's missing or over MAX_BULK_AGE old (always
    with force), then reduce it when it changed. A failed download keeps the
    local files. Returns True when two_card.json was rewritten."""
    export_file, meta_file, two_file = _export_file(), _meta_file(), _two_card_file()
    meta = cards._read_json(meta_file, {})
    if not isinstance(meta, dict):
        meta = {}
    if not force and _fresh(meta):
        log(f"combos: fresh (downloaded {meta['downloaded_at'][:10]})")
    else:
        headers = {"Accept-Encoding": "gzip"}
        if not force and export_file.exists():
            if meta.get("etag"):
                headers["If-None-Match"] = meta["etag"]
            if meta.get("last_modified"):
                headers["If-Modified-Since"] = meta["last_modified"]
        got = {}
        try:
            log(f"combos: downloading {EXPORT_URL}")
            started = time.monotonic()
            size = cards._download(EXPORT_URL, export_file, accept="application/json",
                                   timeout=DOWNLOAD_TIMEOUT, headers=headers, response_headers=got)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code != 304:
                log(f"combos: download failed ({e}); keeping the local file.")
            else:
                meta["downloaded_at"] = _now().isoformat(timespec="seconds")   # restart the clock
                cards._write_json(meta_file, meta)
                log("combos: unchanged on Commander Spellbook")
        except cards.NETWORK_ERRORS as e:
            log(f"combos: download failed ({e}); keeping the local file." if export_file.exists()
                else f"combos: download failed ({e}); combos can't be checked until it works.")
        else:
            got = {k.lower(): v for k, v in got.items()}
            meta = {"uri": EXPORT_URL, "downloaded_at": _now().isoformat(timespec="seconds"),
                    "etag": got.get("etag"), "last_modified": got.get("last-modified"), "size": size}
            cards._write_json(meta_file, meta)
            log(f"  {size / 1e6:.1f} MB in {time.monotonic() - started:.0f} s")
    if not _needs_reducing(meta):
        if two_file.exists():
            log(f"Combo list is up to date ({two_file}).")
        return False
    try:
        _reduce_export_both(export_file, two_file, three_path(), log)
    except (OSError, EOFError, ValueError, gzip.BadGzipFile) as e:
        log(f"Combo list: the export can't be reduced ({type(e).__name__}: {e}); "
            f"keeping the old list." if two_file.exists() else
            f"Combo list: the export can't be reduced ({type(e).__name__}: {e}).")
        return False
    try:
        data = load()
        meta.update(format=FORMAT, three_format=FORMAT, timestamp=data["timestamp"], version=data["version"])
        cards._write_json(meta_file, meta)
    except ComboListError as e:
        log(f"Combo list: {e}")
    return True


# --- Reading and matching ----------------------------------------------------

_cache = {"key": None, "data": None}
_three_cache = {"key": None, "data": None}
_cache_lock = threading.Lock()


def _check(data, pieces_count=2):
    """The list, checked, plus "by_oracle": {oracle id: [combo index]}."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("it's in an older or unknown layout; run python -m decklab.lib.cards update")
    timestamp, combos = data.get("timestamp"), data.get("combos")
    if not isinstance(timestamp, str) or not timestamp or not isinstance(combos, list):
        raise ValueError("it has no date or no combos")
    by_oracle = {}
    for i, combo in enumerate(combos):
        pieces = combo.get("cards") if isinstance(combo, dict) else None
        if (not isinstance(pieces, list) or len(pieces) != pieces_count
                or not all(isinstance(p, dict) and isinstance(p.get("oracle_id"), str)
                           and isinstance(p.get("name"), str) for p in pieces)
                or combo.get("class") not in CLASSES or not isinstance(combo.get("standalone"), bool)
                or not isinstance(combo.get("results"), list) or not isinstance(combo.get("url"), str)):
            raise ValueError(f"combo {i + 1} can't be read")
        if pieces_count == 3 and (len({piece["oracle_id"] for piece in pieces}) != 3
                or any(not piece["oracle_id"] or not piece["name"] or type(piece.get("must_be_commander")) is not bool for piece in pieces)
                or any(not isinstance(result, str) or not result for result in combo["results"])):
            raise ValueError(f"three-card combo {i + 1} can't be read")
        for piece in pieces:
            by_oracle.setdefault(piece["oracle_id"], []).append(i)
    return {"timestamp": timestamp, "version": data.get("version"), "combos": combos,
            "by_oracle": by_oracle}


def load(path=None, *, pieces=2):
    """One reduced piece count (separate lazy caches, refreshed when its file changes).
    Raises ComboListError when it's missing or can't be read."""
    path = Path(path or (_two_card_file() if pieces == 2 else three_path()))
    cache = _cache if pieces == 2 else _three_cache
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        with _cache_lock:
            if cache["key"] == key:
                return cache["data"]
        with open(path, encoding="utf-8") as fh:
            data = _check(json.load(fh), pieces)
    except FileNotFoundError:
        raise ComboListError("Commander Spellbook's combo list isn't on the PC yet "
                             "(python -m decklab.lib.cards update downloads it)") from None
    except (OSError, ValueError) as e:
        raise ComboListError(f"Commander Spellbook's combo list ({path.name}) can't be read: {e}") from None
    with _cache_lock:
        cache.update(key=key, data=data)
    return data


def bracket_floor(combo):
    """The lowest Commander Bracket a deck holding both pieces fits, by this
    combo alone: 5 for one that destroys lands (mass land denial, standalone
    or not, since Spellbook marks it a helper result everywhere), 4 for a lock
    or a standalone infinite or game-ending one (none in Brackets 1-3), else 1.
    Draws, near-infinites and other combos needing a payoff raise nothing."""
    if len(combo.get("cards", (None, None))) != 2:
        return 1       # Three-card findings never participate in the counted minimum.
    if combo["class"] == "mass_land_denial":
        return 5
    if combo["class"] == "lock":
        return 4
    if not combo["standalone"]:
        return 1
    return 4 if combo["class"] in ("infinite", "win") else 1


def _sort_key(combo):
    return (-bracket_floor(combo), CLASSES.index(combo["class"]), [p["name"] for p in combo["cards"]])


def find(commander_ids, deck_ids, path=None, near=False, *, pieces=2):
    """The two-card combos whose pieces are both among these oracle ids: the
    Commander section's, and the rest of the main deck's (Companion and Deck;
    never the Sideboard). A piece that must be the commander counts only in
    commander_ids. Returns {"timestamp", "version", "matches": [combo]}, most
    serious first. Raises ComboListError when the list can't be read.

    near=True (E9-S25) finds the combos one card away instead: exactly one
    piece in the deck (by the same rule) and the other not, each match a copy
    of the combo plus "missing", the index (0 or 1) of the piece to add. A
    missing piece that must be the commander is left out (adding a card never
    makes it the commander), and so is one whose card is already in the deck in
    the wrong place (a commander-only piece in the 99). Colour identity and the
    ban list are card data, checked by the caller (stats/commander.py)."""
    if near and pieces != 2:
        raise ValueError("One card away is only the two-card list")
    data = load(path, pieces=pieces)
    commander_ids = set(commander_ids)
    present = commander_ids | set(deck_ids)
    matches, seen = [], set()
    for oracle_id in present:
        for i in data["by_oracle"].get(oracle_id, ()):
            if i in seen:
                continue
            seen.add(i)
            combo = data["combos"][i]
            held = [p["oracle_id"] in (commander_ids if p["must_be_commander"] else present)
                    for p in combo["cards"]]
            if not near:
                if all(held):
                    matches.append(combo)
                continue
            if sum(held) != 1:
                continue
            missing = held.index(False)
            piece = combo["cards"][missing]
            if piece["must_be_commander"] or piece["oracle_id"] in present:
                continue
            matches.append(dict(combo, missing=missing))
    matches.sort(key=_sort_key)
    return {"timestamp": data["timestamp"], "version": data["version"], "matches": matches}


def find_three(commander_ids, deck_ids, path=None, *, two_card=None):
    """Complete named triples, leaving out a two-card recipe with only a spare piece.

    Suppress only when the held pair already produces every named result and has
    the same standalone capability. A payoff creating a new result is not spare.
    No early-turn flag or counted bracket inference is made for triples.
    """
    commander_ids, deck_ids = tuple(commander_ids), tuple(deck_ids)
    found = find(commander_ids, deck_ids, path or three_path(two_card), pieces=3)
    if not found["matches"]:
        return found
    pairs = [
        ({piece["oracle_id"] for piece in pair["cards"]}, set(pair["results"]), pair["standalone"])
        for pair in find(commander_ids, deck_ids, two_card)["matches"]
    ]
    kept = []
    for combo in found["matches"]:
        ids = {piece["oracle_id"] for piece in combo["cards"]}
        results = set(combo["results"])
        spare = any(p_ids < ids and results <= p_results and (p_standalone or not combo["standalone"])
                    for p_ids, p_results, p_standalone in pairs)
        if not spare:
            kept.append(combo)
    return {**found, "matches": kept}
