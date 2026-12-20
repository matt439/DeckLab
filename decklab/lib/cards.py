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

# Owned HTTP rate-limit state (patched directly on cards by tests and read via runtime in cards_sync.py).
_request_lock = threading.Lock()
_last_request = 0.0

from decklab.lib.cards_sync import (  # noqa: E402, F401
    _open_url,
    _get_json,
    DownloadTooLarge,
    _download,
    _read_json,
    _write_json,
    bulk_path,
    _is_stale,
    _no_data_error,
    download_bulk,
    _update_combos,
    _update_official_lists,
    _official_before,
    _record_official_changes,
    write_index,
    update,
    _update_index,
)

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
