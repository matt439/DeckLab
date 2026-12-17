"""EDHREC's commonly played cards for a commander (E9-S07), marked in the deck's own space.

Usage (from the repo root):
    python -m decklab.lib.edhrec <deck-id> [--page PAGE] [--refresh] [--no-prices] [--all]

EDHREC publishes each commander's page as JSON at
https://json.edhrec.com/pages/commanders/<slug>.json (checked on SHAPE_CHECKED; a
commander it has no page for answers 403). The slug is the commander's name
as EDHREC writes it in its addresses (commander_slug): the front face of a
two-faced card, accents dropped, lowercase, apostrophes and commas removed and
every other run of non-letters a hyphen; two commanders (partners, a
Background) are both slugs joined, in alphabetical order first and, when
EDHREC has no page for that, the other order. For a pair, the order EDHREC
doesn't use answers 200 with only {"redirect": "/commanders/<its slug>"}
(checked on SHAPE_CHECKED with Thrasios and Tymna, and Wilson and Raised by
Giants): that's kept like a page (redirect_slug) and its slug followed.

A commander's page can also be narrowed (page=): EDHREC's budget and expensive
pages, its Commander Brackets pages (exhibition, core, upgraded, optimized,
cedh) and its theme pages, each at .../commanders/<slug>/<page>.json, the
address its site uses (edhrec.com/commanders/<slug>/<page>; the JSON layout is
assumed to be the commander page's, not checked live). The themes offered are
the commander page's own "panels" -> "taglinks" (reduce_page's "themes"), so
only a theme EDHREC lists for that commander is ever asked for; any other page
is UnknownPage. A narrowed page EDHREC hasn't got is NoPage, remembered as the
commander page's is.

fetch() keeps each page, reduced to its card lists, in decklab/data/edhrec/
<slug>.json with the time it was fetched, and fetches again only when that
copy is more than MAX_AGE old (or with refresh=True, which still waits
MIN_REFRESH since the last fetch). Every request waits MIN_GAP after the one
before, sends Deck Lab's User-Agent and gives up after TIMEOUT. A failed fetch
keeps the older copy (the answer says it's out of date and why), isn't tried
again for RETRY_AFTER, and with no copy raises EdhrecError, which the page
shows as a plain message: nothing else on the page depends on it. No decklist
is ever sent: only the commander's name is in the address.

ideas() marks each card for the deck's space: in the deck already (its
Planned list), on its Considering list, free (a copy no built deck or intact
product holds, beyond what the Planned list needs), in use (owned, but every
copy is held: the decks holding it are never named), or to buy, with its AUD
estimate (pool.compare's price: the cheapest non-foil paper printing). EDHREC
lists only cards within the commander's colour identity and legal in
Commander; ideas() checks both again against Scryfall's data and leaves out
anything that isn't, so a stale or odd page never suggests one. Basic lands
are left out (every deck has plenty).

EDHREC's data is its own: the answer credits it and links to the commander's
page (AGENTS.md: "Commander deck ideas: EDHREC").
"""
import argparse
import json
import os
import re
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

from decklab.lib import cards, config, source_health

# When the page shapes the docstring describes (the commander page's JSON, a pair's redirect) were last
# compared with EDHREC's live answers by hand. decklab.lib.stats.reviewed says when that's due again
# (E11-S71): after checking, set this and fix whatever changed.
SHAPE_CHECKED = "2026-10-28"

CACHE = None                        # the cache folder; None: config.DATA / "edhrec" (tests point it elsewhere)
PAGE_URL = "https://json.edhrec.com/pages/commanders/{slug}.json"
SITE_URL = "https://edhrec.com/commanders/{slug}"
USER_AGENT = config.USER_AGENT + " EDHREC ideas"
FORMAT = 2                          # the cached file's layout; another one is fetched again (2: "themes")
MAX_AGE = timedelta(days=7)         # a copy older than this is fetched again
NO_PAGE_AGE = timedelta(days=1)     # how long "EDHREC has no page" is believed
MIN_REFRESH = timedelta(hours=1)    # refresh=True doesn't fetch a copy younger than this
RETRY_AFTER = 300                   # seconds: a failed fetch isn't tried again sooner
MIN_GAP = 1.0                       # seconds between two requests to EDHREC
TIMEOUT = 20                        # seconds
MAX_BYTES = 8 << 20                 # a page bigger than this is refused
MAX_CARDS = 600                     # cards kept from one page
MAX_THEMES = 60                     # themes kept from one page
# The narrowed pages every commander may have (page=), in the order offered: (page, label, group).
FIXED_PAGES = (("budget", "Budget", "budget"), ("expensive", "Expensive", "budget"),
               ("exhibition", "Exhibition (bracket 1)", "bracket"), ("core", "Core (bracket 2)", "bracket"),
               ("upgraded", "Upgraded (bracket 3)", "bracket"), ("optimized", "Optimized (bracket 4)", "bracket"),
               ("cedh", "cEDH (bracket 5)", "bracket"))

_lock = threading.Lock()            # one fetch at a time: a second asker waits and reads the copy it made
_failed = {}                        # slug -> time.monotonic() of its last failed fetch
_last_request = 0.0


class EdhrecError(RuntimeError):
    """EDHREC couldn't be reached (or sent something unreadable) and nothing is cached."""


class NoPage(EdhrecError):
    """EDHREC has no page for this commander (or pair)."""


class NotCommander(ValueError):
    """The deck isn't a Commander deck with a commander."""


class UnknownPage(ValueError):
    """A narrowed page (page=) that isn't budget, expensive, a bracket or one of the commander's themes."""


def _cache_dir():
    return CACHE if CACHE is not None else config.DATA / "edhrec"


def _now():
    return datetime.now(timezone.utc)


# --- Slugs -------------------------------------------------------------------

def name_slug(name):
    """EDHREC's slug of one card name: "Atraxa, Praetors' Voice" -> "atraxa-praetors-voice"."""
    front = str(name).split(" // ")[0]
    plain = unicodedata.normalize("NFKD", front).encode("ascii", "ignore").decode("ascii").lower()
    plain = re.sub(r"['’,.]", "", plain)
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def commander_slugs(names):
    """The slugs to try for one or two commanders, the likeliest first."""
    parts = [name_slug(name) for name in names if name_slug(name)]
    if not parts:
        return []
    if len(parts) == 1:
        return parts
    ordered = sorted(parts)
    return list(dict.fromkeys(["-".join(ordered), "-".join(reversed(ordered))]))


# --- Fetching and the cache ---------------------------------------------------

def _get(slug):
    """EDHREC's page for slug as parsed JSON. NoPage for a commander it has no page for (403, 404);
    EdhrecError for anything else that goes wrong."""
    return _request(PAGE_URL.format(slug=slug), slug)


JSON_ROOT = "https://json.edhrec.com/pages/"
_JSON_PATH = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*(?:/[a-z0-9]+(?:[-_][a-z0-9]+)*)*\.json")


def get_json(path):
    """Any page of EDHREC's JSON site as parsed JSON, such as "commanders/year.json" or
    "average-decks/<slug>/core.json" (the gauntlet's sources, lib/gauntlet/edhrec_source.py),
    asked for as politely as a commander page: the same User-Agent, MIN_GAP, TIMEOUT and
    MAX_BYTES. Nothing is cached here. NoPage for a page EDHREC hasn't got (403, 404);
    EdhrecError for anything else, a path that isn't a plain lowercase .json path included."""
    if not isinstance(path, str) or len(path) > 300 or not _JSON_PATH.fullmatch(path):
        raise EdhrecError(f"{path!r} isn't an EDHREC page Deck Lab would ask for")
    return _request(JSON_ROOT + path, path)


def _request(url, what):
    """The JSON at url (one of EDHREC's), what naming it in NoPage's words."""
    global _last_request
    wait = _last_request + MIN_GAP - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_request = time.monotonic()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            data = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code in (403, 404):
            raise NoPage(f"EDHREC has no page for {what}") from None
        source_health.record("edhrec", False)
        raise EdhrecError(f"EDHREC answered {e.code}") from None
    except (urllib.error.URLError, OSError) as e:
        source_health.record("edhrec", False)
        reason = getattr(e, "reason", None) or e
        raise EdhrecError(f"EDHREC couldn't be reached ({reason})") from None
    if len(data) > MAX_BYTES:
        source_health.record("edhrec", False)
        raise EdhrecError("EDHREC's page was too big to read")
    try:
        parsed = json.loads(data)
    except ValueError:
        source_health.record("edhrec", False)
        raise EdhrecError("EDHREC sent a page Deck Lab can't read") from None
    source_health.record("edhrec", True)
    return parsed


_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def redirect_slug(page):
    """The commander slug EDHREC's {"redirect": "/commanders/<slug>"} page points to, None for any other
    page, or "" for a redirect Deck Lab can't follow (treated as no page)."""
    if not isinstance(page, dict) or "redirect" not in page:
        return None
    match = re.fullmatch(r"/?commanders/([^/?#]+)/?", page["redirect"]) if isinstance(page["redirect"], str) else None
    slug = match.group(1) if match else ""
    return slug if _SLUG.fullmatch(slug) and len(slug) <= 200 else ""


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def reduce_page(page, slug, fetched):
    """The parts of EDHREC's page Deck Lab keeps: {"format", "slug", "url", "commander", "decks",
    "fetched", "lists": [{"header", "cards": [{"name", "decks", "of", "synergy"}]}]}. EdhrecError
    for a page without the card lists."""
    try:
        body = page["container"]["json_dict"]
        lists = body["cardlists"]
        if not isinstance(lists, list):
            raise TypeError
    except (KeyError, TypeError):
        raise EdhrecError("EDHREC's page has no card lists Deck Lab can read") from None
    card = body.get("card") if isinstance(body.get("card"), dict) else {}
    header = page.get("header") if isinstance(page.get("header"), str) else ""
    out, kept = [], 0
    for group in lists:
        if not isinstance(group, dict) or not isinstance(group.get("cardviews"), list):
            continue
        rows = []
        for view in group["cardviews"]:
            name = view.get("name") if isinstance(view, dict) else None
            if not isinstance(name, str) or not name.strip() or kept >= MAX_CARDS:
                continue
            decks_with, of = _number(view.get("num_decks")), _number(view.get("potential_decks"))
            rows.append({"name": name.strip()[:200], "decks": decks_with, "of": of,
                         "synergy": round(view["synergy"], 4) if _number(view.get("synergy")) is not None else None})
            kept += 1
        if rows:
            title = group.get("header") if isinstance(group.get("header"), str) else "Cards"
            out.append({"header": title.strip()[:80] or "Cards", "cards": rows})
    if not out:
        raise EdhrecError("EDHREC's page lists no cards")
    return {"format": FORMAT, "slug": slug, "url": SITE_URL.format(slug=slug),
            "commander": re.sub(r"\s*\(Commander\)\s*$", "", header)[:200] or None,
            "decks": _number(card.get("num_decks")), "fetched": fetched.isoformat(timespec="seconds"),
            "lists": out, "themes": _themes(page)}


def _themes(page):
    """The commander's themes from its page's "panels" -> "taglinks": [{"slug", "name", "decks"}], at most
    MAX_THEMES, each a plain slug that isn't one of FIXED_PAGES; [] when the page has none."""
    panels = page.get("panels") if isinstance(page.get("panels"), dict) else {}
    links = panels.get("taglinks") if isinstance(panels.get("taglinks"), list) else []
    fixed = {key for key, _, _ in FIXED_PAGES}
    out, seen = [], set()
    for link in links:
        if not isinstance(link, dict) or len(out) >= MAX_THEMES:
            continue
        slug, name = link.get("slug"), link.get("value")
        if not (isinstance(slug, str) and _SLUG.fullmatch(slug) and len(slug) <= 80 and slug not in fixed
                and slug not in seen and isinstance(name, str) and name.strip()):
            continue
        seen.add(slug)
        out.append({"slug": slug, "name": name.strip()[:80], "decks": _number(link.get("count"))})
    return out


def _file_stem(slug):
    """A slug's cache file name: a narrowed page's "<commander>/<page>" as "<commander>--<page>" (a plain
    slug never has two hyphens together, so the two never meet)."""
    return slug.replace("/", "--")


def _path(slug):
    return _cache_dir() / f"{_file_stem(slug)}.json"


def _read(slug):
    """The cached copy for slug, or None."""
    try:
        kept = json.loads(_path(slug).read_text(encoding="utf-8"))
        if kept.get("format") != FORMAT or kept.get("slug") != slug:
            return None
        datetime.fromisoformat(kept["fetched"])
        return kept
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _write(slug, kept):
    folder = _cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=_file_stem(slug) + ".", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(kept, f, ensure_ascii=False)
        os.replace(tmp, _path(slug))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _age(kept):
    return _now() - datetime.fromisoformat(kept["fetched"])


def _one(slug, refresh):
    """(copy, note) for one slug: the cached copy while it's young enough, else a new fetch, else the
    older copy with a note saying why it wasn't refreshed. Callers hold _lock."""
    kept = _read(slug)
    if kept is not None:
        limit = (NO_PAGE_AGE if kept.get("missing") else MAX_AGE) if not refresh else MIN_REFRESH
        if _age(kept) < limit:
            return kept, None
    failed = _failed.get(slug)
    if failed is not None and time.monotonic() - failed < RETRY_AFTER:
        if kept is not None:
            return kept, "EDHREC couldn't be reached a few minutes ago, so this is the copy from before."
        raise EdhrecError("EDHREC couldn't be reached a few minutes ago; try again later.")
    fetched = _now()
    try:
        page = _get(slug)
        target = redirect_slug(page)
        if target == "":
            raise NoPage(f"EDHREC sent {slug} somewhere Deck Lab can't follow")
        if target:
            made = {"format": FORMAT, "slug": slug, "redirect": target, "fetched": fetched.isoformat(timespec="seconds")}
        else:
            made = reduce_page(page, slug, fetched)
    except NoPage:
        _failed.pop(slug, None)
        made = {"format": FORMAT, "slug": slug, "missing": True, "fetched": fetched.isoformat(timespec="seconds")}
    except EdhrecError as e:
        _failed[slug] = time.monotonic()
        if kept is not None and not kept.get("missing"):
            return kept, f"{e}, so this is the copy from before."
        raise
    else:
        _failed.pop(slug, None)
    try:
        _write(slug, made)
    except OSError:
        pass                        # not kept: it's fetched again next time
    return made, None


def page_choices(themes):
    """The narrowed pages offered with a commander page's themes: [{"page", "label", "group" (budget,
    bracket or theme), "decks" (a theme's, else None)}], FIXED_PAGES first."""
    return ([{"page": key, "label": label, "group": group, "decks": None} for key, label, group in FIXED_PAGES]
            + [{"page": t["slug"], "label": t["name"], "group": "theme", "decks": t.get("decks")}
               for t in themes or []])


def fetch(commanders, refresh=False, page=None):
    """EDHREC's lists for the commander names (one, or two together): reduce_page's dict plus
    "stale" (None, or why it's an older copy), "page" (page, or "") and "themes" (the commander page's,
    whichever page this is). page narrows it (see the module's docstring): UnknownPage for one the
    commander page doesn't offer. NoPage when EDHREC has no page for them (or not that narrowed one);
    EdhrecError when it can't be reached and nothing is cached."""
    slugs = commander_slugs(commanders)
    if not slugs:
        raise NoPage("The commander has no name EDHREC could know it by")
    tried = set()
    with _lock:
        base = None
        for slug in slugs:
            hops = 0
            while slug not in tried and hops < 3:     # a redirect is followed, but never round in circles
                tried.add(slug)
                kept, note = _one(slug, refresh)
                if kept.get("redirect"):
                    slug, hops = kept["redirect"], hops + 1
                    continue
                if not kept.get("missing"):
                    base = dict(kept, stale=note, page="", themes=kept.get("themes") or [])
                break
            if base is not None:
                break
        if base is None:
            raise NoPage(f"EDHREC has no page for {' and '.join(commanders)}")
        if not page:
            return base
        if page not in {choice["page"] for choice in page_choices(base["themes"])}:
            raise UnknownPage(f"EDHREC offers no {page!r} page for {' and '.join(commanders)}.")
        # The narrowed page: a redirect from it (EDHREC sending it back to the commander page) is no page.
        kept, note = _one(f"{base['slug']}/{page}", refresh)
        if kept.get("missing") or kept.get("redirect"):
            raise NoPage(f"EDHREC has no {page} page for {' and '.join(commanders)}")
        return dict(kept, stale=note, page=page, themes=base["themes"])
