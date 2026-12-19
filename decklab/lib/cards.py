"""Scryfall card data for Deck Lab: bulk download, lookups, roles, prices, images.

Usage (from the repo root):
    python -m decklab.lib.cards update [--force]    download stale bulk files, rebuild the index
    python -m decklab.lib.cards show "Card Name"    print what the index knows about a card
    python -m decklab.lib.cards search TEXT         try the name autocomplete

`update` downloads Scryfall's `default_cards` and `oracle_tags` bulk files into
<data>/scryfall/ when missing or over a week old (--force downloads anyway), then
rebuilds <data>/scryfall/index.json.gz (built by decklab.lib.card_index). It also
refreshes Commander Spellbook combos and Wizards' Commander
announcement check (each isolated so failure never fails the update), recording
Game Changer/ban changes (official_lists.record_changes, E9-S36). Offline runs keep
local files; only missing local copies fail.

From code:
    from decklab.lib import cards
    cards.card("Llanowar Elves")       # exact Scryfall name -> card dict, or None
    cards.resolve("fire")              # "Fire // Ice": any case, or front face alone
    cards.printing("fdn", "227")       # one printing, or None
    cards.by_scryfall_id(uuid)         # (set_code, collector_number, printing) or None
    cards.printing_card("ust", "49a")  # the card a printing is (Un-set variants included)
    cards.search_names("llan", 10)     # autocomplete: prefix matches first
    cards.close_names("Llanowar Elfs") # "did you mean" suggestions
    cards.roles("Fire // Ice")         # {"removal", "burn", "draw"}
    cards.game_changers()              # names with Scryfall's game_changer flag
    cards.tag_members(["extra-turn"])  # {"extra-turn": frozenset of oracle ids}
    cards.cheapest_usd("Thragtusk")    # (0.24, "ncc", "316", "nonfoil")
    cards.price_aud("Thragtusk")       # Price: AUD estimate with rate and dates
    cards.image_path("fdn", "227")     # local .jpg, downloaded on first use
    cards.tokens_for("Hare Apparent")  # ([token entries], [unresolved part names])
    cards.token(oracle_id)             # token, emblem or reminder entry, or None
    cards.token_face("the monarch")    # exact token/reminder face name, or None
    cards.token_face_names()           # every token/emblem/reminder face name, sorted
    cards.token_faces_at("tltr", "H13")# (oracle id, face names) of a token printing

Functions taking a card name accept anything resolve() accepts and raise KeyError
for unknown cards; card() takes exact names only. Multi-face cards keep their front
face's type_line/mana_cost (split cards keep both halves); all faces live in "faces".
Tokens/emblems/reminders are keyed by oracle id. Prices estimate cheapest non-foil
paper USD times Frankfurter's ECB rate; Price.label() shows rate and dates.
"""
import gzip
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.request
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from decklab.lib import card_index, config, currency
# Owned by card_index and re-exported (cards.fold, cards.ROLES, cards.build_index...).
from decklab.lib.card_index import (INDEX_VERSION, MIN_INDEX_VERSION,
                                    ROLE_TAGS, ROLES, build_index, fold)
from decklab.lib.config import USER_AGENT

DATA = config.data_dir()
SCRYFALL_DIR = DATA / "scryfall"
INDEX_FILE = SCRYFALL_DIR / "index.json.gz"
BULK_META_FILE = SCRYFALL_DIR / "bulk.json"   # what was downloaded when, and what the index was built from
FX_FILE = DATA / "fx.json"
IMAGES_DIR = DATA / "images"
_INIT_PATHS = (SCRYFALL_DIR, INDEX_FILE, BULK_META_FILE, FX_FILE, IMAGES_DIR)


def _data_path(current, initial, *parts):
    return current if current != initial else config.data_dir().joinpath(*parts)

BULK_LIST_URL = "https://api.scryfall.com/bulk-data"
FX_URL = "https://api.frankfurter.dev/v1/latest?from=USD&to=AUD"
FX_URL_TEMPLATE = "https://api.frankfurter.dev/v1/latest?from=USD&to={code}"   # another currency (lib/currency)
BULK_TYPES = ("default_cards", "oracle_tags")
MAX_BULK_AGE = timedelta(days=7)
IMAGE_SIZES = ("small", "normal", "small-back", "normal-back",
               "large", "art_crop", "large-back", "art_crop-back")
# Sizes derived from the stored normal URL by swapping /normal/ -> /<size>/.
DERIVED_IMAGE_SIZES = {"large": "normal", "art_crop": "normal", "large-back": "normal-back",
                       "art_crop-back": "normal-back"}
MIN_REQUEST_GAP = 0.1   # seconds between requests (~10/s max)
FX_RETRY_GAP = 300      # seconds between rate fetches while no rate is cached
NETWORK_ERRORS = (OSError, ValueError, http.client.HTTPException)
INDEX_ERRORS = (OSError, EOFError, ValueError, RuntimeError, KeyError, zlib.error)
# LRU-capped image cache (~10,000 cards in both sizes); evicts oldest down to IMAGE_CACHE_KEEP.
IMAGE_CACHE_MAX = 1_000_000_000         # bytes
IMAGE_CACHE_KEEP = 0.9
IMAGE_TOUCH_AGE = 24 * 60 * 60          # seconds: refresh mtime on reuse
# Skip non-standard-back memorabilia and oversized printings when finding cheapest price.
UNPLAYABLE_PRICE_SET_TYPES = {"memorabilia"}
PRICE_FINISHES = (("nonfoil", "usd"), ("foil", "usd_foil"), ("etched", "usd_etched"))


# --- HTTP -----------------------------------------------------------------

_request_lock = threading.Lock()
_last_request = 0.0


def _open_url(url, accept="application/json", timeout=60, headers=None):
    """Open url with the Deck Lab User-Agent, spacing requests MIN_REQUEST_GAP apart.
    headers adds more request headers (a conditional request's If-None-Match)."""
    global _last_request
    with _request_lock:
        wait = _last_request + MIN_REQUEST_GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept,
                                                   **(headers or {})})
    return urllib.request.urlopen(request, timeout=timeout)


def _get_json(url, timeout=60):
    with _open_url(url, timeout=timeout) as response:
        return json.load(response)


class DownloadTooLarge(OSError):
    """A bounded download exceeded the caller's byte limit."""


def _download(url, dest, accept="*/*", timeout=60, headers=None, response_headers=None, max_bytes=None):
    """Stream url to dest through a temp file, so a failed download never leaves
    half a file behind. Returns the number of bytes written. headers adds request
    headers; response_headers, a dict, gets the response's headers. A 304 (Not
    Modified) answer to a conditional request raises urllib.error.HTTPError,
    leaving dest as it was."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=dest.name + ".", suffix=".part")
    try:
        deadline = time.monotonic() + timeout if max_bytes is not None else None
        with os.fdopen(fd, "wb") as out, _open_url(url, accept, timeout=timeout, headers=headers) as response:
            if response_headers is not None:
                response_headers.update(response.headers.items())
            expected = response.headers.get("Content-Length")
            if max_bytes is not None and expected and int(expected) > max_bytes:
                raise DownloadTooLarge("Reference image is too large")
            size = 0
            read = response.read if deadline is None else getattr(response, "read1", response.read)
            while chunk := read(1 << 20):
                size += len(chunk)
                if max_bytes is not None and size > max_bytes:
                    raise DownloadTooLarge("Reference image is too large")
                if deadline is not None and time.monotonic() >= deadline:
                    raise TimeoutError("Reference image download timed out")
                out.write(chunk)
        if expected and int(expected) != size:
            raise OSError(f"{url}: got {size} bytes, expected {expected}")
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return size


def _read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# --- Bulk download ----------------------------------------------------------

def bulk_path(kind):
    return _data_path(SCRYFALL_DIR, _INIT_PATHS[0], "scryfall") / f"{kind}.jsonl.gz"


def _is_stale(kind, meta):
    info = meta.get(kind)
    if not info or not bulk_path(kind).exists():
        return True
    return card_index._now() - datetime.fromisoformat(info["downloaded_at"]) > MAX_BULK_AGE


def _no_data_error(url, error):
    return RuntimeError(f"Couldn't download Scryfall's card data ({url}): {error}. There's no "
                        f"local copy yet, so connect to the internet and run: "
                        f"python -m decklab.lib.cards update")


def download_bulk(force=False, log=print):
    """Download each bulk file that is missing or over a week old (all of them
    with force). Returns the kinds that were downloaded.

    When Scryfall can't be reached or a download is cut off, the local file is
    kept (a failed download never replaces it) and the next update tries
    again. Raises RuntimeError only when a file has no local copy to fall back on."""
    meta_file = _data_path(BULK_META_FILE, _INIT_PATHS[2], "scryfall", "bulk.json")
    meta = _read_json(meta_file, {})
    wanted = [kind for kind in BULK_TYPES if force or _is_stale(kind, meta)]
    for kind in BULK_TYPES:
        if kind not in wanted:
            log(f"{kind}: fresh (Scryfall {meta[kind]['updated_at'][:10]}, "
                f"downloaded {meta[kind]['downloaded_at'][:10]})")
    if not wanted:
        return []

    try:
        listing = {entry["type"]: entry for entry in _get_json(BULK_LIST_URL)["data"]}
    except NETWORK_ERRORS + (KeyError, TypeError) as e:
        if not all(bulk_path(kind).exists() for kind in BULK_TYPES):
            raise _no_data_error(BULK_LIST_URL, e) from e
        log(f"Couldn't reach Scryfall ({e}); keeping the local bulk files.")
        return []

    downloaded = []
    for kind in wanted:
        entry = listing.get(kind) or {}
        old = meta.get(kind, {})
        if (not force and entry.get("updated_at") and old.get("updated_at") == entry["updated_at"]
                and bulk_path(kind).exists()):
            # Scryfall hasn't published anything newer; just restart the clock.
            old["downloaded_at"] = card_index._now().isoformat(timespec="seconds")
            log(f"{kind}: unchanged on Scryfall since {entry['updated_at'][:10]}")
            continue
        uri = entry.get("jsonl_download_uri")
        try:
            if not uri:
                raise ValueError(f"{BULK_LIST_URL} doesn't list a {kind} file")
            log(f"{kind}: downloading {uri}")
            started = time.monotonic()
            size = _download(uri, bulk_path(kind))
        except NETWORK_ERRORS as e:
            if not bulk_path(kind).exists():
                raise _no_data_error(uri or BULK_LIST_URL, e) from e
            log(f"{kind}: download failed ({e}); keeping the local file.")
            continue
        meta[kind] = {"updated_at": entry["updated_at"], "uri": uri,
                      "downloaded_at": card_index._now().isoformat(timespec="seconds")}
        _write_json(meta_file, meta)     # saved per file, in case the next one fails
        log(f"  {size / 1e6:.1f} MB in {time.monotonic() - started:.0f} s")
        downloaded.append(kind)
    _write_json(meta_file, meta)
    return downloaded


def _update_combos(force, log):
    """Commander Spellbook's combo list (decklab.lib.combos), a step of its own:
    it isn't one of BULK_TYPES, and nothing it raises fails the update or keeps
    the card index from being built. Tests patch this out."""
    try:
        from decklab.lib import combos
        combos.update(force=force, log=log)
    except Exception as e:      # noqa: BLE001 (the card index matters more)
        log(f"Combo list: not updated ({type(e).__name__}: {e}); keeping what's on the PC.")


def _update_official_lists(force, log):
    """The newest Commander announcement in Wizards' sitemap
    (decklab.lib.official_lists), a step of its own like _update_combos: nothing
    it raises fails the update. Tests patch this out."""
    try:
        from decklab.lib import official_lists
        official_lists.update(force=force, log=log)
    except Exception as e:      # noqa: BLE001 (the card index matters more)
        log(f"Official lists: not checked ({type(e).__name__}: {e}); keeping the last result.")


def _official_before(log):
    """The Game Changer flags and Commander bans of the index about to be replaced (official_lists.snapshot),
    or None when there's none or it can't be read: then no change is claimed (E9-S36)."""
    index_file = _data_path(INDEX_FILE, _INIT_PATHS[1], "scryfall", "index.json.gz")
    if not index_file.exists():
        return None
    try:
        from decklab.lib import official_lists
        return official_lists.read_snapshot(index_file)
    except Exception as e:      # noqa: BLE001 (the new index matters more)
        log(f"Game Changers and Commander bans: the old index can't be read ({type(e).__name__}), "
            f"so no change is claimed.")
        return None


def _record_official_changes(old_flags, index, log):
    """Keep what changed in the Game Changer flags and Commander bans (official_lists.record_changes). A
    failure is logged and never fails the update."""
    if old_flags is None:
        return
    try:
        from decklab.lib import official_lists
        official_lists.record_changes(old_flags, index, log)
    except Exception as e:      # noqa: BLE001 (the update itself has succeeded)
        log(f"Game Changers and Commander bans: the change wasn't kept ({type(e).__name__}: {e}); "
            f"the card data update still succeeded.")


def write_index(index, path=None):
    path = _data_path(INDEX_FILE, _INIT_PATHS[1], "scryfall", "index.json.gz") if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6) as f:
        json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def update(force=False, log=print):
    """Download stale bulk files, then rebuild the index if it's missing or
    older than them. Returns True when the index was rebuilt. The combo list
    and the official lists' check come after the index (they don't need it),
    so their downloads never hold it up."""
    downloaded = download_bulk(force, log)
    try:
        return _update_index(force, downloaded, log)
    finally:
        _update_combos(force, log)
        _update_official_lists(force, log)


def _update_index(force, downloaded, log):
    """update()'s index step: rebuild the index if it's missing or older than
    the bulk files. Returns True when it was rebuilt."""
    global _index
    index_file = _data_path(INDEX_FILE, _INIT_PATHS[1], "scryfall", "index.json.gz")
    meta_file = _data_path(BULK_META_FILE, _INIT_PATHS[2], "scryfall", "bulk.json")
    meta = _read_json(meta_file, {})
    bulk_dates = {kind: meta.get(kind, {}).get("updated_at", "unknown") for kind in BULK_TYPES}
    # Older indexes remain readable. Refresh cached printing details once so the
    # scanner has face illustrations, printing languages and verified promo treatments.
    stamp = {"version": INDEX_VERSION, "illustration_ids": True, "printing_languages": True,
             "datestamped_prereleases": True, **bulk_dates}
    if not force and not downloaded and index_file.exists() and meta.get("index") == stamp:
        try:
            _get()          # an index that's damaged on disk is rebuilt, not kept
        except INDEX_ERRORS as e:
            log(f"The index can't be read ({e}); rebuilding it.")
        else:
            log(f"Index is up to date ({index_file}).")
            return False

    log("Building the index...")
    started = time.monotonic()
    old_flags = _official_before(log)       # read before the index is overwritten (E9-S36)
    index = build_index(bulk_path("default_cards"), bulk_path("oracle_tags"), bulk_dates, log)
    write_index(index, index_file)
    meta["index"] = stamp
    _write_json(meta_file, meta)
    _index = None     # the next lookup loads the new index
    _record_official_changes(old_flags, index, log)

    n_printings = sum(len(numbers) for numbers in index["printings"].values())
    log(f"Index: {len(index['cards']):,} cards, {n_printings:,} printings, "
        f"{index_file.stat().st_size / 1e6:.1f} MB, built in {time.monotonic() - started:.0f} s")
    for role, info in index["roles"].items():
        in_index = sum(1 for c in index["cards"].values() if role in c["roles"])
        log(f"  {role:<13} tag {info['tag']:<13} {info['oracle_cards']:>6,} oracle cards "
            f"({in_index:,} names in the index)")
    changers = sum(1 for c in index["cards"].values() if c["game_changer"])
    log(f"  game changers: {changers}")
    makers = sum(1 for c in index["cards"].values() if "tokens" in c or "token_names" in c)
    log(f"  tokens, emblems and reminders: {len(index['tokens']):,} ({makers:,} cards make some)")
    return True


# --- Loading and lookups ----------------------------------------------------

@dataclass
class _Loaded:
    data: dict            # the index as stored
    by_key: dict          # fold(name) -> exact name, plus front faces of multi-face cards
    search_keys: list     # (fold(name), name, has a paper printing), sorted by name
    search_words: list    # for each search key: (its words joined by spaces, the words), see _words
    token_by_face: dict = field(default_factory=dict)   # fold(token face or full name) -> exact name
    token_names: list = field(default_factory=list)     # every token face and full name, sorted
    paper_set_headers: dict = field(default_factory=dict, repr=False, compare=False)  # lazily populated per index
    close_cache: dict = field(default_factory=dict, repr=False, compare=False)  # bounded close_names cache per index
    close_keys: dict = field(default_factory=dict, repr=False, compare=False)   # cached by_key views for difflib
    by_id: dict | None = field(default=None, repr=False, compare=False)         # lazily built Scryfall id -> (set, number)


_CLOSE_CACHE_MAX = 512
_close_lock = threading.Lock()


_index = None
_index_lock = threading.Lock()

_WORD_RE = re.compile(r"[^\W_]+")


def _prepare(data):
    cards = data["cards"]
    by_key = {}
    for name in cards:                  # full names first, so a face never hides a card
        by_key.setdefault(fold(name), name)
    for name, card in cards.items():
        if " // " in name and card.get("faces"):
            by_key.setdefault(fold(card["faces"][0]["name"]), name)
    search_keys = [(fold(name), name, card["paper"]) for name, card in cards.items()]
    search_words = []
    for key, _, _ in search_keys:
        words = tuple(_words(key))
        search_words.append((" ".join(words), words))
    names = set()
    for entry in data.get("tokens", {}).values():
        names.update(entry["face_names"])
        names.add(entry["name"])
    token_names = sorted(names)
    token_by_face = {}
    for name in token_names:
        token_by_face.setdefault(fold(name), name)
    return _Loaded(data, by_key, search_keys, search_words, token_by_face, token_names)


def _words(folded):
    """The words of fold()ed text, apostrophes dropped ("lim-dul's vault":
    lim, duls, vault), so "ajanis" and "ajani's" are the same word."""
    return _WORD_RE.findall(folded.replace("'", ""))


def _starts_words(typed, words):
    """True if each typed word starts one of words, in order, not
    necessarily next to each other ("llan elv", "jace sculptor")."""
    i = 0
    for word in words:
        if word.startswith(typed[i]):
            i += 1
            if i == len(typed):
                return True
    return False


def _read_index(path):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"No card index at {path}. Run: python -m decklab.lib.cards update")
    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    version = data.get("version")
    if type(version) is not int or not (MIN_INDEX_VERSION <= version <= INDEX_VERSION):
        raise RuntimeError(f"{path} is an older index format. Run: python -m decklab.lib.cards update")
    return _prepare(data)


def load(path=None):
    """(Re)load the index from path; lookups use it from then on. Returns the index data."""
    global _index
    path = _data_path(INDEX_FILE, _INIT_PATHS[1], "scryfall", "index.json.gz") if path is None else Path(path)
    loaded = _read_index(path)
    with _index_lock:
        _index = loaded
    return loaded.data


def _get():
    """The loaded index, reading INDEX_FILE on first use."""
    global _index
    if _index is None:
        with _index_lock:
            if _index is None:
                _index = _read_index(_data_path(INDEX_FILE, _INIT_PATHS[1], "scryfall", "index.json.gz"))
    return _index


def info():
    """When the data was built and pulled, and the role tag counts."""
    data = _get().data
    return {"built_at": data["built_at"], "bulk": data["bulk"], "roles": data["roles"],
            "cards": len(data["cards"]), "tokens": len(data["tokens"])}


def card(name):
    """The card with this exact Scryfall name, or None. Treat the dict as read-only."""
    return _get().data["cards"].get(name)


def resolve(name):
    """Return the exact Scryfall name for name, or None if there's no such card.

    Accepts any case, missing accents, curly quotes, a multi-face card's front
    face alone ("fire" -> "Fire // Ice") and the doubled names Scryfall gives
    reversible printings ("Ghalta, Primal Hunger // Ghalta, Primal Hunger")."""
    loaded = _get()
    if name in loaded.data["cards"]:
        return name
    key = fold(name)
    if key in loaded.by_key:
        return loaded.by_key[key]
    # "A // B // C": accept it if some leading part is a card and every part
    # after it is a face (or the name) of that same card.
    parts = key.split(" // ")
    for i in range(len(parts) - 1, 0, -1):
        head = loaded.by_key.get(" // ".join(parts[:i]))
        if head is None:
            continue
        entry = loaded.data["cards"][head]
        faces = {fold(head)} | {fold(face["name"]) for face in entry.get("faces", [])}
        if all(part in faces for part in parts[i:]):
            return head
    return None


def _require(name):
    exact = resolve(name)
    if exact is None:
        raise KeyError(f"Unknown card: {name!r}")
    return _get().data["cards"][exact]


def printing(set_code, collector_number):
    """The printing with this set code and collector number, or None."""
    set_code, number = set_code.lower(), str(collector_number)
    entry = _get().data["printings"].get(set_code, {}).get(number)
    return None if entry is None else dict(entry, set=set_code, collector_number=number)


def by_scryfall_id(scryfall_id):
    """(set_code, collector_number, printing_dict) for this Scryfall printing id, or None."""
    if not isinstance(scryfall_id, str):
        return None
    key = scryfall_id.strip().lower()
    if not key:
        return None
    loaded = _get()
    index = loaded.by_id
    if index is None:
        with _index_lock:
            index = loaded.by_id
            if index is None:
                index = {entry["id"].strip().lower(): (s, n)
                         for s, nums in loaded.data["printings"].items()
                         for n, entry in nums.items()
                         if isinstance(entry.get("id"), str) and entry["id"].strip()}
                loaded.by_id = index
    hit = index.get(key)
    if hit is None:
        return None
    set_code, number = hit
    return set_code, number, dict(loaded.data["printings"][set_code][number], set=set_code, collector_number=number)


def has_set(code):
    """Whether the catalogue has printings in this set."""
    return code.lower() in _get().data["printings"]


def additional_paper_sets(known_codes):
    """Public set metadata for paper printings outside a caller's installed catalogue."""
    loaded = _get()
    groups = loaded.data["printings"]
    wanted = groups.keys() - known_codes
    # A refresh replaces the entire _Loaded object. Both positive and digital-only
    # lookups stay cached for this generation, including across registry updates.
    with _index_lock:
        headers = loaded.paper_set_headers
        for code in wanted - headers.keys():
            paper = (p for p in groups[code].values() if not p.get("digital") and "paper" in (p.get("games") or ()))
            first = min(paper, key=lambda p: p.get("released_at") or "9999-12-31", default=None)
            headers[code] = ({"name": first.get("set_name") or code.upper(),
                              "set_type": first.get("set_type") or "",
                              "released_at": first.get("released_at")} if first else None)
        return {code: dict(headers[code]) for code in wanted if headers[code] is not None}


def printing_card(set_code, collector_number):
    """The card fields of the card a printing is, or None for an unknown
    printing or one that isn't a card you put in a deck (a token, an art card).

    Usually that's card(name). It differs for Un-set cards printed in several
    versions under one name: printing_card("ust", "49a") is that version of
    Very Cryptic Command, with its own text and roles."""
    p = printing(set_code, collector_number)
    if p is None:
        return None
    data = _get().data
    name = resolve(p["name"])       # a reversible printing is named "X // X"
    if name is not None and data["cards"][name]["oracle_id"] == p["oracle_id"]:
        return data["cards"][name]
    return data["variants"].get(p["oracle_id"])


def printings(name):
    """Every printing of a card (all games and finishes), newest first."""
    return [printing(s, n) for s, n in _require(name)["printings"]]


def is_paper_printing(printing):
    return printing is not None and not printing["digital"] and "paper" in printing["games"]


def named_printing_keys(exact):
    """Printing keys for a physical card name, including variants with different rules."""
    main = card(exact)
    if not main:
        return []
    found = list(main["printings"])
    for variant in _get().data["variants"].values():
        if variant["name"] == exact:
            found.extend(variant["printings"])
    return found


def token(oracle_id):
    """The token, emblem or reminder with this oracle id (a copy, plus "id"), or None.

    Its fields: name, kind ("token", "emblem", "reminder" or "helper"), layout,
    type_line (every face's), power, toughness and colors (the front face's),
    keywords, text, faces (each face of a double-faced, reversible or flip
    card, else []), face_names, image ([set, number] of a printing with a
    picture, or None) and printings (paper only, newest first)."""
    entry = _get().data["tokens"].get(oracle_id)
    return None if entry is None else dict(entry, id=oracle_id)


def tokens_for(name):
    """(token entries, unresolved part names): what a card makes, from
    Scryfall's links between cards and tokens. A name is unresolved when
    several tokens share its name and type line and the link doesn't say
    which. ([], []) for an unknown card or one that makes nothing."""
    exact = resolve(name)
    if exact is None:
        return [], []
    found = _get().data["cards"][exact]
    entries = [token(oracle_id) for oracle_id in found.get("tokens", [])]
    return [entry for entry in entries if entry is not None], list(found.get("token_names", []))


def token_face(name):
    """The exact Scryfall name of a token, emblem or reminder face (or of a
    double-faced one's full name) matching name loosely, or None."""
    return _get().token_by_face.get(fold(name))


def token_face_names():
    """Every token, emblem and reminder face name, plus double-faced ones' full names, sorted."""
    return list(_get().token_names)


def token_faces_at(set_code, collector_number):
    """(oracle id, face names) of the printing with this set code and
    collector number, or None when it isn't a token, emblem or reminder."""
    data = _get().data
    entry = data["printings"].get(str(set_code).lower(), {}).get(str(collector_number))
    if entry is None or entry["oracle_id"] not in data["tokens"]:
        return None
    return entry["oracle_id"], list(data["tokens"][entry["oracle_id"]]["face_names"])


def search_names(text, limit=20, paper_only=True):
    """Card names for autocomplete. Names that start with text come first,
    then names with a word starting with it, then names whose words start
    with the words typed, in order ("llan elv" finds Llanowar Elves, "jace
    sculptor" Jace, the Mind Sculptor, "fire/ice" Fire // Ice), then any
    other name containing it; alphabetical within each group. paper_only
    skips digital-only cards."""
    key = fold(text)
    if not key:
        return []
    typed = _words(key)
    loaded = _get()
    starts, word_starts, in_order, others = [], [], [], []
    for (folded, name, paper), (joined, words) in zip(loaded.search_keys, loaded.search_words):
        if paper_only and not paper:
            continue
        pos = folded.find(key)
        if pos == 0:
            starts.append(name)
        elif pos > 0 and folded[pos - 1] in " -":
            word_starts.append(name)
        elif typed and typed[0] in joined and _starts_words(typed, words):
            in_order.append(name)
        elif pos > 0:
            others.append(name)
    return (sorted(starts) + sorted(word_starts) + sorted(in_order) + sorted(others))[:limit]


def card_names(paper_only=True):
    """Every card name, in the index's order (paper_only skips digital-only cards): the editor's finder
    browses these when only filters are given."""
    return [name for _, name, paper in _get().search_keys if paper or not paper_only]


def close_names(text, limit=3, paper_only=True):
    """Card names that look like text, for "did you mean" after a name that
    isn't a card: search_names' matches first, then close misspellings
    ("Llanowar Elfs" -> "Llanowar Elves"; difflib, about 0.1 s)."""
    loaded = _get()
    folded = fold(text)
    cache_key = (folded, limit, bool(paper_only))
    with _close_lock:
        cached = loaded.close_cache.pop(cache_key, None)
        if cached is not None:
            loaded.close_cache[cache_key] = cached
            return list(cached)
    found = search_names(text, limit, paper_only)
    if len(found) < limit and folded:
        import difflib
        paper_flag = bool(paper_only)
        with _close_lock:
            pair = loaded.close_keys.get(paper_flag)
        if pair is None:
            cards_map = loaded.data["cards"]
            # by_key has the full names and multi-face cards' front faces ("murderous rider").
            keys = {key: name for key, name in loaded.by_key.items() if cards_map[name]["paper"] or not paper_flag}
            pair = (keys, list(keys))
            with _close_lock:
                loaded.close_keys.setdefault(paper_flag, pair)
        keys, key_list = pair
        for key in difflib.get_close_matches(folded, key_list, n=limit, cutoff=0.75):
            if keys[key] not in found:
                found.append(keys[key])
    result = tuple(found[:limit])
    with _close_lock:
        loaded.close_cache.pop(cache_key, None)
        while len(loaded.close_cache) >= _CLOSE_CACHE_MAX:
            loaded.close_cache.pop(next(iter(loaded.close_cache)))
        loaded.close_cache[cache_key] = result
    return list(result)


def roles(name):
    """The set of ROLES a card has (from Scryfall oracle tags, including child tags)."""
    return set(_require(name)["roles"])


def game_changers():
    """Names of the cards Scryfall flags as Commander Game Changers, sorted."""
    return sorted(name for name, c in _get().data["cards"].items() if c["game_changer"])


_tag_cache = {}         # (path, mtime_ns, size) -> {slug: frozenset of oracle ids}
_tag_lock = threading.Lock()


def tag_members(slugs, path=None, missing_ok=False):
    """{slug: frozenset of oracle ids} for any Scryfall oracle tags, each
    with the cards of every tag below it, as the roles are counted.

    Compare the ids with a card's "oracle_id". Reads the oracle_tags bulk file
    (path, by default the downloaded one) once for all the slugs asked for,
    and keeps the answers in memory until the file changes, a slug the file
    doesn't have included (so asking for it again doesn't read the file
    again). Raises KeyError for a slug the file doesn't have, unless
    missing_ok, which leaves it out of the answer instead; and OSError
    (FileNotFoundError) when there's no tag file."""
    path = Path(path) if path is not None else bulk_path("oracle_tags")
    stat = path.stat()
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    slugs = list(dict.fromkeys(slugs))
    with _tag_lock:
        known = _tag_cache.get(key, {})
        missing = [slug for slug in slugs if slug not in known]
        if missing:
            tags, by_slug = card_index._read_tag_tree(path)
            known = dict(known)
            for slug in missing:        # None: the file has no such tag
                known[slug] = (frozenset(card_index._tag_closure(tags, by_slug[slug]))
                               if slug in by_slug else None)
            _tag_cache.clear()          # an older version of the file isn't needed again
            _tag_cache[key] = known
    unknown = [slug for slug in slugs if known[slug] is None]
    if unknown and not missing_ok:
        raise KeyError(f"No oracle tag {', '.join(map(repr, unknown))} in {path}")
    return {slug: known[slug] for slug in slugs if known[slug] is not None}


def tag_branches(slug, path=None):
    """(the oracle ids tagged with slug itself, {child slug: frozenset of
    oracle ids}) for the tags directly below a Scryfall oracle tag, each
    child with every tag below it (as tag_members counts them). Reads and
    caches the file as tag_members does (the answers share its cache, under
    ("branches", slug)); raises KeyError for a slug the file doesn't have and
    OSError when there's no tag file."""
    path = Path(path) if path is not None else bulk_path("oracle_tags")
    stat = path.stat()
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    cache_key = ("branches", slug)
    with _tag_lock:
        known = _tag_cache.get(key, {})
        if cache_key not in known:
            tags, by_slug = card_index._read_tag_tree(path)
            if slug not in by_slug:
                raise KeyError(f"No oracle tag {slug!r} in {path}")
            slug_of = {tag_id: s for s, tag_id in by_slug.items()}
            children, direct = tags[by_slug[slug]]
            branches = {slug_of[child]: frozenset(card_index._tag_closure(tags, child))
                        for child in children if child in slug_of}
            known = dict(known)
            known[cache_key] = (frozenset(direct), branches)
            _tag_cache.clear()
            _tag_cache[key] = known
    direct, branches = known[cache_key]
    return direct, dict(branches)


def price_date():
    """The date Scryfall's prices in the index were pulled (default_cards updated_at)."""
    return _get().data["bulk"].get("default_cards", "")[:10]

# Owned FX & image cache state (patched directly on cards by tests and read via runtime in card_media.py).
_fx = None              # the rate in use: {"rate", "date", "fetched_on"}
_fx_tried_on = None     # the day of the last network attempt
_fx_tried_at = None     # time.monotonic() of the last network attempt
_fx_code = currency.DEFAULT     # the currency _fx and the attempts above are for
_fx_lock = threading.Lock()

_image_bytes = {}       # IMAGES_DIR -> bytes of images in it, counted on the first download
_image_bytes_lock = threading.Lock()

# Prices, image cache helpers, and CLI live in card_media.py; keep them exported here.
from decklab.lib.card_media import (  # noqa: E402, F401
    Price,
    _count_image,
    _image_files,
    _safe_part,
    _show,
    _token_words,
    cheapest_usd,
    fx_file,
    image_cache_path,
    image_path,
    image_source,
    main,
    price_aud,
    price_aud_printing,
    printing_usd,
    usd_to_aud,
)


if __name__ == "__main__":
    sys.exit(main())
