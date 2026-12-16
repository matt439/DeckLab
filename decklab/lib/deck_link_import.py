"""Read public provider decklists as text for the editor's ordinary import review."""
import http.client
import json
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from decklab.lib import accessory_fetch, config, decks
from decklab.lib.api.common import MAX_QTY, ApiError


MAX_LINK = 500
MAX_RESPONSE = 4 * 1024 * 1024
MAX_ROWS = 800
FETCH_SECONDS = 10
_slots = threading.BoundedSemaphore(3)
_moxfield_path = re.compile(r"/decks/([A-Za-z0-9_-]{1,60})(?:/primer)?/?")
_archidekt_path = re.compile(r"/decks/([0-9]{1,12})(?:/[^/]+)?/?")
_control = re.compile(r"[\x00-\x1f\x7f]")
_set = re.compile(r"[A-Za-z0-9]{2,8}")
_number = re.compile(r"[^\s*#(][^\s*#]{0,29}")
_boards = {"commanders": "Commander", "companions": "Companion", "mainboard": "Deck", "sideboard": "Sideboard"}

_unsupported = "Paste the address of a public Moxfield or Archidekt deck."
_private = "That deck isn't public or couldn't be found."
_unavailable = "The deck provider couldn't supply this list. Try again or paste its text export."

_MOXFIELD_FORMATS = {
    "commander": "commander",
    "commanderprecons": "commander",
    "edh": "commander",
    "standard": "standard",
    "pioneer": "pioneer",
    "modern": "modern",
    "legacy": "legacy",
    "vintage": "vintage",
    "pauper": "pauper",
    "pauperedh": "pauper",
    "brawl": "brawl",
    "standardbrawl": "brawl",
    "historicbrawl": "brawl",
    "limited": "limited",
    "draft": "limited",
    "sealed": "limited",
    "cube": "cube",
    "kitchentable": "casual",
    "casual": "casual",
    "none": "casual",
}
_ARCHIDEKT_FORMATS = {
    1: "standard",
    2: "modern",
    3: "commander",
    4: "legacy",
    5: "vintage",
    6: "pauper",
    7: "casual",
    11: "commander",
    12: "commander",
    13: "brawl",
    15: "pioneer",
    17: "pauper",
    20: "brawl",
}


class FetchResult(tuple):
    """2-tuple (text, notes) for existing callers, plus dict-style metadata access."""

    def __new__(cls, text, notes, meta):
        obj = super().__new__(cls, (text, notes))
        obj._meta = dict(meta)
        return obj

    def __getitem__(self, key):
        if isinstance(key, str):
            return self._meta[key]
        return super().__getitem__(key)

    def get(self, key, default=None):
        return self._meta.get(key, default)

    def __contains__(self, key):
        if isinstance(key, str):
            return key in self._meta
        return super().__contains__(key)

    def keys(self):
        return self._meta.keys()

    def to_dict(self):
        return dict(self._meta)


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _provider_label(endpoint, provider=None):
    if provider:
        return provider
    try:
        host = urlsplit(endpoint).netloc.lower()
    except ValueError:
        return "The deck provider"
    if host.endswith("moxfield.com"):
        return "Moxfield"
    if host.endswith("archidekt.com"):
        return "Archidekt"
    return "The deck provider"


def _is_private_403(headers, body_head):
    """True only when a 403 is clearly an app-level private-deck JSON refusal, not WAF/Cloudflare."""
    lowered = {str(k).lower(): str(v).lower() for k, v in (headers or {}).items()}
    if "cf-ray" in lowered or "cf-mitigated" in lowered or "cloudflare" in lowered.get("server", ""):
        return False
    ctype = lowered.get("content-type", "")
    if "json" in ctype and body_head:
        text = body_head.decode("utf-8", errors="replace").lower()
        if "private" in text or "not public" in text:
            return True
    return False


def _source(link):
    if not isinstance(link, str) or len(link) > MAX_LINK or _control.search(link):
        raise ApiError(400, _unsupported)
    try:
        parts = urlsplit(link.strip())
    except ValueError:
        raise ApiError(400, _unsupported) from None
    if parts.scheme == "https":
        host = parts.netloc.lower()
        if host in {"moxfield.com", "www.moxfield.com"} and (match := _moxfield_path.fullmatch(parts.path)):
            return "Moxfield", f"https://api2.moxfield.com/v3/decks/all/{match[1]}"
        if host in {"archidekt.com", "www.archidekt.com"} and (match := _archidekt_path.fullmatch(parts.path)):
            return "Archidekt", f"https://archidekt.com/api/decks/{match[1]}/"
    raise ApiError(400, _unsupported)


def _download(endpoint, provider=None):
    """Fetch only the reconstructed endpoint, using checked sockets with a total deadline."""
    if not _slots.acquire(blocking=False):
        raise ApiError(503, "Deck Lab is already reading other deck links. Try again in a moment.")
    watch = accessory_fetch._Watch(time.monotonic() + FETCH_SECONDS)
    try:
        opener = build_opener(ProxyHandler({}), _NoRedirects(), accessory_fetch._WatchedHttps(watch))
        request = Request(endpoint, headers={"Accept": "application/json", "User-Agent": config.USER_AGENT})
        with opener.open(request, timeout=watch.socket_timeout()) as response:
            length = response.headers.get("Content-Length", "")
            if length.isascii() and length.isdecimal() and (len(length) > 10 or int(length) > MAX_RESPONSE):
                raise ApiError(502, _unavailable)
            raw = response.read(MAX_RESPONSE + 1)
            if watch.expired or len(raw) > MAX_RESPONSE:
                raise ApiError(502, _unavailable)
        data = json.loads(raw)
    except HTTPError as error:
        code = error.code
        headers = getattr(error, "headers", None) or {}
        body_head = b""
        try:
            body_head = error.read(2048) or b""
        except (OSError, http.client.HTTPException, ValueError):
            body_head = b""
        finally:
            error.close()
        if code in (401, 404):
            raise ApiError(404, _private) from None
        if code == 403:
            if _is_private_403(headers, body_head):
                raise ApiError(404, _private) from None
            label = _provider_label(endpoint, provider)
            raise ApiError(
                502,
                f"{label} blocked the automated request (HTTP 403). "
                f"Export the deck as text from {label} and paste it instead.",
            ) from None
        raise ApiError(502, _unavailable) from None
    except (ApiError, URLError, OSError, http.client.HTTPException, ValueError, RecursionError):
        raise ApiError(502, _unavailable) from None
    finally:
        watch.stop()
        _slots.release()
    if not isinstance(data, dict):
        raise ApiError(502, _unavailable)
    return data


def _category(tags, notes):
    first = None
    for value in tags:
        try:
            tag = decks.clean_category(value)
        except ValueError:
            notes.add("Some source categories use names Deck Lab can't keep.")
            continue
        if tag and not first:
            first = tag
        elif tag and tag != first:
            notes.add("When a card has several categories, its first supported category is kept.")
            break
    return first


def _line(name, qty, set_code, number, finish, category, notes):
    if not isinstance(name, str) or not 1 <= len(name) <= 160 or _control.search(name) or "#" in name:
        return None
    if type(qty) is not int or not 1 <= qty <= MAX_QTY:
        return None
    if not isinstance(set_code, str) or not _set.fullmatch(set_code):
        set_code = None
    if not set_code or not isinstance(number, str) or _control.search(number) or not _number.fullmatch(number):
        number = None
    marker = "".join(ch for ch in str(finish).lower() if ch.isascii() and ch.isalpha())
    finish = {"foil": "foil", "etched": "etched", "etchedfoil": "etched", "foiletched": "etched"}.get(marker, "nonfoil")
    try:
        return decks.format_line(decks.DeckLine(qty, name, set_code, number, finish, category))
    except ValueError:
        notes.add("Some source rows couldn't be represented as decklist text.")
        return None


def _entries(value, container):
    if not isinstance(value, container) or len(value) > MAX_ROWS:
        raise ApiError(502, _unavailable)
    return value


def _clean_title(value):
    if not isinstance(value, str):
        return None
    cleaned = " ".join(_control.sub(" ", value).split())
    return cleaned[:160] if cleaned else None


def _normalize_format(value):
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    compact = re.sub(r"[\s_-]+", "", raw.lower())
    return _MOXFIELD_FORMATS.get(compact, raw.lower())


def _moxfield_meta(data):
    return _clean_title(data.get("name")), _normalize_format(data.get("format"))


def _archidekt_meta(data):
    title = _clean_title(data.get("name"))
    raw_fmt = data.get("deckFormat")
    if type(raw_fmt) is int:
        fmt = _ARCHIDEKT_FORMATS.get(raw_fmt)
    else:
        fmt = _normalize_format(data.get("format"))
    return title, fmt


def _moxfield(data, notes):
    if "visibility" not in data:
        raise ApiError(502, _unavailable)
    if data["visibility"] not in ("public", "unlisted"):
        raise ApiError(404, _private)
    boards = _entries(data.get("boards"), dict)
    author_tags = data.get("authorTags")
    author_tags = author_tags if isinstance(author_tags, dict) else {}
    for board, definition in boards.items():
        if not isinstance(definition, dict):
            continue
        raw = definition.get("cards")
        if not raw:
            continue
        section = _boards.get(board)
        if not section:
            notes.add("Extra boards such as tokens and maybeboard are left out.")
            if board != "maybeboard":
                continue
            section = "Considering"
        for key, row in _entries(raw, dict).items():
            if not isinstance(row, dict) or not isinstance(row.get("card"), dict):
                yield section, None
                continue
            card = row["card"]
            category = _category(_moxfield_tags(author_tags, key, row), notes)
            parts = row.get("printingData")
            if not parts:
                parts = [{**card, "quantity": row.get("quantity"), "finish": row.get("finish"),
                          "isFoil": row.get("isFoil")}]
            for part in _entries(parts, list):
                if not isinstance(part, dict):
                    yield section, None
                    continue
                finish = part.get("finish") or ("foil" if part.get("isFoil") else "nonfoil")
                yield section, _line(card.get("name"), part.get("quantity"), part.get("set"), part.get("cn"),
                                     finish, category, notes)


def _moxfield_tags(author_tags, key, row):
    """Moxfield groups tags by card identity; use any inline tag list first."""
    tags = row.get("tags")
    if isinstance(tags, list):
        return tags
    for ident in (key, row["card"].get("uniqueCardId"), row["card"].get("id"), row["card"].get("scryfall_id")):
        tags = author_tags.get(ident) if isinstance(ident, str) else None
        if isinstance(tags, list):
            return tags
    return []


def _archidekt(data, notes):
    if "private" not in data or "unlisted" not in data:
        raise ApiError(502, _unavailable)
    if data["private"] is not False or data["unlisted"] is not False:
        raise ApiError(404, _private)
    categories = {row["name"]: row for row in _entries(data.get("categories"), list) if isinstance(row, dict)
                  and isinstance(row.get("name"), str)}
    for row in _entries(data.get("cards"), list):
        if not isinstance(row, dict) or not isinstance(row.get("card"), dict):
            yield "Deck", None
            continue
        tags = row.get("categories")
        tags = [tag for tag in tags if isinstance(tag, str)] if isinstance(tags, list) else []
        primary = categories.get(tags[0], {}) if tags else {}
        # Command-zone and sideboard memberships identify a section even when
        # an ordinary category appears first. For other non-deck categories,
        # keep only rows whose main category is included in the deck, capturing
        # maybeboard/considering lines separately.
        if row.get("companion") is True:
            section = "Companion"
        elif any(categories.get(tag, {}).get("isPremier") is True for tag in tags):
            section = "Commander"
        elif any(tag.lower() == "sideboard" for tag in tags):
            section = "Sideboard"
        elif primary.get("includedInDeck") is False:
            notes.add("Extra boards such as tokens and maybeboard are left out.")
            if any(tag.lower() in {"maybeboard", "considering"} for tag in tags):
                section = "Considering"
            else:
                continue
        else:
            section = "Deck"
        labels = [tag for tag in tags if tag.lower() not in {"commander", "companion", "sideboard", "maybeboard", "considering"}
                  and not categories.get(tag, {}).get("isPremier")
                  and categories.get(tag, {}).get("includedInDeck") is not False]
        card = row["card"]
        oracle, edition = card.get("oracleCard"), card.get("edition")
        name = oracle.get("name") if isinstance(oracle, dict) else None
        set_code = edition.get("editioncode") if isinstance(edition, dict) else None
        yield section, _line(name, row.get("quantity"), set_code, card.get("collectorNumber"),
                             row.get("modifier"), _category(labels, notes), notes)


def _build_result(link):
    provider, endpoint = _source(link)
    data = _download(endpoint)
    notes = set()
    if provider == "Moxfield":
        title, fmt = _moxfield_meta(data)
        rows = _moxfield(data, notes)
    else:
        title, fmt = _archidekt_meta(data)
        rows = _archidekt(data, notes)
    sections = {}
    considering = []
    skipped = 0
    for count, (section, line) in enumerate(rows, 1):
        if count > MAX_ROWS:
            raise ApiError(413, "That deck has too many rows to import from a link.")
        if line is None:
            skipped += 1
        elif section == "Considering":
            considering.append(line)
        else:
            sections.setdefault(section, []).append(line)
    if not sections:
        raise ApiError(422, "That deck didn't contain any readable cards. Try a text export.")
    if skipped:
        notes.add(f"Deck Lab couldn't read {skipped} source card row(s).")
    groups = ["\n".join([section, *sections[section]]) for section in decks.SECTIONS if section in sections]
    text = "\n\n".join(groups) + "\n"
    sorted_notes = sorted(notes)
    return {
        "text": text,
        "notes": sorted_notes,
        "provider": provider,
        "title": title,
        "format": fmt,
        "considering": considering,
    }


def fetch_details(link):
    """Return decklist text, notes and provider metadata (title, format, considering)."""
    return _build_result(link)


def fetch(link):
    """Return (text, notes) as a FetchResult that also exposes title/format/considering by key."""
    details = _build_result(link)
    return FetchResult(details["text"], details["notes"], details)
