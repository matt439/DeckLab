"""Pricing estimates, Scryfall image caching, and CLI for decklab.lib.cards.

All patchable paths, limits, and mutable caches remain owned by cards.py and
are read/updated through runtime so existing callers and test patches use one binding.
"""
import argparse
import os
import sys
import threading
import time
from dataclasses import dataclass
from datetime import date

from decklab.lib import cards as runtime, currency


# --- Prices -----------------------------------------------------------------

def cheapest_usd(name):
    """(usd, set, collector_number, finish) of the card's cheapest paper printing,
    or None when no printing has a USD price.

    The cheapest non-foil price wins, as AGENTS.md asks. Only when no printing
    has a non-foil price is the cheapest foil or etched one used (about 110
    cards, e.g. Ajani, Inspiring Leader, printed only in foil). Skips digital,
    oversized and memorabilia printings (see UNPLAYABLE_PRICE_SET_TYPES)."""
    all_printings = runtime._get().data["printings"]
    best = {}       # finish -> (usd, set, number, finish)
    for set_code, number in runtime._require(name)["printings"]:
        p = all_printings[set_code][number]
        if (p["digital"] or "paper" not in p["games"]
                or p["oversized"] or p["set_type"] in runtime.UNPLAYABLE_PRICE_SET_TYPES):
            continue
        for finish, key in runtime.PRICE_FINISHES:
            usd = p[key]
            if usd is not None and (finish not in best or usd < best[finish][0]):
                best[finish] = (usd, set_code, number, finish)
    if "nonfoil" in best:
        return best["nonfoil"]
    others = [best[f] for f in ("foil", "etched") if f in best]
    return min(others) if others else None


def fx_file(code=None):
    """Where the rate for code (default: the configured currency) is cached: fx.json for AUD, as
    always, else fx-<code>.json beside it, so changing the setting never reads another's rate."""
    code = code or currency.code()
    base = runtime._data_path(runtime.FX_FILE, runtime._INIT_PATHS[3], "fx.json")
    return base if code == "AUD" else base.with_name(f"fx-{code.lower()}.json")


def usd_to_aud(code=None):
    """(rate, rate_date): code's currency (default: configured currency) per USD from Frankfurter.
    USD returns (1.0, today). Cached daily in fx_file(code); falls back to cache offline, or raises
    RuntimeError with nothing cached (retrying after FX_RETRY_GAP seconds)."""
    today = date.today().isoformat()
    code = code or currency.code()
    if code == "USD":
        return 1.0, today
    path = fx_file(code)
    url = runtime.FX_URL if code == "AUD" else runtime.FX_URL_TEMPLATE.format(code=code)
    with runtime._fx_lock:
        if runtime._fx_code != code:            # the setting changed: start again for the new currency
            runtime._fx, runtime._fx_tried_on, runtime._fx_tried_at, runtime._fx_code = None, None, None, code
        cached = runtime._fx or runtime._read_json(path, None)
        if not isinstance(cached, dict) or cached.get("to", "AUD") != code:
            cached = None
        if cached is None:
            due = runtime._fx_tried_at is None or time.monotonic() - runtime._fx_tried_at >= runtime.FX_RETRY_GAP
        else:
            due = cached.get("fetched_on") != today and runtime._fx_tried_on != today
        if due:
            runtime._fx_tried_on, runtime._fx_tried_at = today, time.monotonic()
            try:
                data = runtime._get_json(url, timeout=15)
                cached = {"rate": float(data["rates"][code]), "date": data["date"],
                          "fetched_on": today, "source": url}
                if code != "AUD":
                    cached["to"] = code
                runtime._write_json(path, cached)
            except runtime.NETWORK_ERRORS + (KeyError, TypeError) as e:
                if cached is None:
                    raise RuntimeError(f"No USD->{code} rate: {e}, and nothing cached in {path}") from e
        if cached is None:
            raise RuntimeError(f"No USD->{code} rate: the last try failed and nothing is cached in "
                               f"{path}; trying again within {runtime.FX_RETRY_GAP // 60} minutes")
        runtime._fx = cached
    return cached["rate"], cached["date"]


@dataclass
class Price:
    """An estimate for one card in the configured currency (AUD unless set; the field names are
    older than the setting), with what's needed to label it as one."""
    name: str
    aud: float              # usd x rate, rounded to cents
    usd: float              # Scryfall's USD price for the printing and finish below
    rate: float             # currency per USD
    rate_date: str          # ECB reference date of the rate
    price_date: str         # date Scryfall's prices were pulled
    set: str                # the printing that was priced
    collector_number: str
    finish: str = "nonfoil"     # foil or etched only when no non-foil price exists
    currency: str = "AUD"       # lib/currency's code the estimate is in

    def label(self):
        finish = "" if self.finish == "nonfoil" else f" {self.finish}"
        return (f"~{currency.symbol(self.currency)}{self.aud:.2f} est. (US${self.usd:.2f}{finish}, {self.set.upper()} "
                f"{self.collector_number}, Scryfall {self.price_date}; 1 USD = {self.rate} {self.currency}, "
                f"ECB {self.rate_date})")


def price_aud(name, rate=None, code=None):
    """Estimate (Price) for the card's cheapest paper printing in code (default configured), or None."""
    cheapest = cheapest_usd(name)
    if cheapest is None:
        return None
    usd, set_code, number, finish = cheapest
    code = code or currency.code()
    rate, rate_date = rate if rate is not None else runtime.usd_to_aud(code)
    return Price(runtime.resolve(name), round(usd * rate, 2), usd, rate, rate_date,
                 runtime.price_date(), set_code, number, finish, code)


def printing_usd(set_code, collector_number, finish="nonfoil"):
    """Scryfall's USD price of this exact printing and finish (blank: non-foil), or None."""
    key = dict(runtime.PRICE_FINISHES).get(finish or "nonfoil")
    if not (key and set_code and collector_number):
        return None
    p = runtime.printing(set_code, collector_number)
    return p.get(key) if p else None


def price_aud_printing(set_code, collector_number, finish="nonfoil", rate=None, code=None):
    """Estimate (Price) for this exact printing and finish, or None without a USD price."""
    usd = printing_usd(set_code, collector_number, finish)
    if usd is None:
        return None
    code = code or currency.code()
    rate, rate_date = rate if rate is not None else runtime.usd_to_aud(code)
    printed = runtime.printing_card(set_code, collector_number)
    return Price(printed["name"] if printed else "", round(usd * rate, 2), usd, rate, rate_date,
                 runtime.price_date(), set_code.lower(), str(collector_number), finish or "nonfoil", code)


# --- Images -----------------------------------------------------------------

_WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(10)}

# One lock per image path. Without it, concurrent requests asking for the same new image
# both download it, and on Windows the second os.replace() fails while the
# first file is open to be sent (WinError 5).
_image_locks = {}
_image_locks_lock = threading.Lock()


def _safe_part(text):
    """Make text safe as one path component: letters, digits and '-' stay, any
    other character becomes _<hex> (so '.', '/' and '\\' can't escape the
    folder), and Windows device names like "con" (Conflux) get a trailing _."""
    safe = "".join(ch if (ch.isascii() and ch.isalnum()) or ch == "-" else f"_{ord(ch):x}"
                   for ch in text)
    return safe + "_" if safe.lower() in _WINDOWS_RESERVED else safe


def _image_files():
    """[(modified time, size, path)] of every image in the cache."""
    out = []
    images_dir = runtime._data_path(runtime.IMAGES_DIR, runtime._INIT_PATHS[4], "images")
    for path in images_dir.glob("*/*/*.jpg"):
        try:
            stat = path.stat()
        except OSError:
            continue
        out.append((stat.st_mtime, stat.st_size, path))
    return out


def _count_image(path):
    """Add a new image to the cache's size; past IMAGE_CACHE_MAX, delete the
    images used least recently (never path) until it's under IMAGE_CACHE_KEEP of it."""
    images_dir = runtime._data_path(runtime.IMAGES_DIR, runtime._INIT_PATHS[4], "images")
    with runtime._image_bytes_lock:
        total = runtime._image_bytes.get(images_dir)
        if total is None:
            total = sum(size for _, size, _ in _image_files())      # path included
        else:
            try:
                total += path.stat().st_size
            except OSError:
                pass
        if total > runtime.IMAGE_CACHE_MAX:
            files = sorted(_image_files(), key=lambda f: f[0])
            total = sum(size for _, size, _ in files)
            for _, size, old in files:
                if total <= runtime.IMAGE_CACHE_MAX * runtime.IMAGE_CACHE_KEEP:
                    break
                if old == path:
                    continue
                try:
                    old.unlink()
                except OSError:         # being sent right now (Windows): leave it
                    continue
                total -= size
        runtime._image_bytes[images_dir] = total


def image_source(p, size):
    """The Scryfall URL of a printing's (p, as printing() gives it) image of size, or None: the
    stored URL, or for a size in DERIVED_IMAGE_SIZES the stored one's with its folder swapped."""
    base = runtime.DERIVED_IMAGE_SIZES.get(size)
    if base is None:
        return p.get("image_" + size) or None
    url = p.get("image_" + base) or ""
    folder = "/" + base.removesuffix("-back") + "/"
    if folder not in url:
        return None
    return url.replace(folder, "/" + size.removesuffix("-back") + "/", 1)


def image_cache_path(set_code, collector_number, size):
    """Expected cache location, without looking up or downloading an image."""
    if size not in runtime.IMAGE_SIZES:
        raise ValueError(f"size must be one of {runtime.IMAGE_SIZES}, not {size!r}")
    images_dir = runtime._data_path(runtime.IMAGES_DIR, runtime._INIT_PATHS[4], "images")
    set_code = str(set_code).lower()
    collector_number = str(collector_number)
    return images_dir / size / _safe_part(set_code) / (_safe_part(collector_number) + ".jpg")


def image_path(set_code, collector_number, size="normal", *, timeout=None, max_bytes=None):
    """Local path of a printing's image (small/normal/large/art_crop, optionally -back), downloaded
    from Scryfall the first time. None when Scryfall has no image; KeyError for an
    unknown printing. The cache is capped at IMAGE_CACHE_MAX bytes."""
    if size not in runtime.IMAGE_SIZES:
        raise ValueError(f"size must be one of {runtime.IMAGE_SIZES}, not {size!r}")
    p = runtime.printing(set_code, collector_number)
    if p is None:
        raise KeyError(f"Unknown printing: {set_code} {collector_number}")
    url = image_source(p, size)
    if not url:
        return None
    path = image_cache_path(p["set"], p["collector_number"], size)
    with _image_locks_lock:
        lock = _image_locks.setdefault(path, threading.Lock())
    if not lock.acquire(timeout=-1 if timeout is None else timeout):
        raise TimeoutError("Another request is fetching this reference image")
    try:
        try:
            age = time.time() - path.stat().st_mtime
        except FileNotFoundError:
            # Explicit scanner reviews visit several references under a short time budget.
            options = {} if timeout is None else {"timeout": timeout}
            if max_bytes is not None:
                options["max_bytes"] = max_bytes
            runtime._download(url, path, accept="image/*", **options)
            _count_image(path)
        else:
            if age > runtime.IMAGE_TOUCH_AGE:       # keep images in use away from the cap's clean-up
                try:
                    os.utime(path)
                except OSError:
                    pass
    finally:
        lock.release()
    return path


# --- Command line -----------------------------------------------------------

def _token_words(t):
    """"Rabbit (Token Creature — Rabbit 1/1 W)", or "The Monarch (reminder)"."""
    if t["kind"] != "token":
        return f"{t['name']} ({t['kind']})"
    words = [t["type_line"]]
    if t["power"] is not None:
        words.append(f"{t['power']}/{t['toughness']}")
    if t["colors"]:
        words.append("".join(t["colors"]))
    return f"{t['name']} ({' '.join(words)})"


def _show(name):
    exact = runtime.resolve(name)
    if exact is None:
        print(f"No card named {name!r}.")
        suggestions = runtime.search_names(name, 8)
        if suggestions:
            print("Did you mean: " + "; ".join(suggestions))
        return 1
    c = runtime.card(exact)
    print(f"{c['name']}  {c['mana_cost']}  (mana value {c['cmc']:g})")
    print(c["type_line"])
    if c["oracle_text"]:
        print(c["oracle_text"])
    if c["power"] is not None:
        print(f"{c['power']}/{c['toughness']}")
    print(f"Colours: {''.join(c['colors']) or 'colourless'}   "
          f"Identity: {''.join(c['color_identity']) or 'colourless'}   Layout: {c['layout']}")
    if c["keywords"]:
        print("Keywords: " + ", ".join(c["keywords"]))
    if c["produced_mana"]:
        print("Produces: " + "".join(c["produced_mana"]))
    print("Roles: " + (", ".join(c["roles"]) or "none"))
    print(f"Commander: {c['commander_legality']}   Game Changer: {'yes' if c['game_changer'] else 'no'}"
          f"   Paper: {'yes' if c['paper'] else 'no (digital only)'}")
    print(f"Printings: {len(c['printings'])}")
    made, unresolved = runtime.tokens_for(exact)
    if made or unresolved:
        print("Makes: " + ", ".join([_token_words(t) for t in made]
                                    + [f"{n} (several tokens have this name)" for n in unresolved]))
    cheapest = cheapest_usd(exact)
    if cheapest is None:
        print("Price: no USD price for a paper printing")
    else:
        try:
            print("Price: " + price_aud(exact).label())
        except RuntimeError as e:
            usd, set_code, number, finish = cheapest
            print(f"Price: US${usd:.2f} {finish} ({set_code.upper()} {number}); no {currency.code()} rate: {e}")
    return 0


def main(argv=None):
    sys.stdout.reconfigure(errors="replace")    # card text has characters a cp1252 pipe can't show
    parser = argparse.ArgumentParser(prog="python -m decklab.lib.cards",
                                     description="Scryfall card data for Deck Lab.")
    commands = parser.add_subparsers(dest="command", required=True)
    up = commands.add_parser("update", help="download stale bulk files and rebuild the index")
    up.add_argument("--force", action="store_true", help="download the bulk files even if fresh")
    show = commands.add_parser("show", help="print a card")
    show.add_argument("name")
    search = commands.add_parser("search", help="autocomplete a card name")
    search.add_argument("text")
    search.add_argument("--limit", type=int, default=20)
    args = parser.parse_args(argv)

    try:
        if args.command == "update":
            runtime.update(force=args.force)
            try:        # the rate too, so the stopped-refreshing warning's one command fixes both (E11-S85)
                rate, rate_date = runtime.usd_to_aud()
                print(f"Exchange rate: 1 USD = {rate} {currency.code()} (ECB rate of {rate_date}).")
            except RuntimeError as e:
                print(f"No exchange rate yet: {e}", file=sys.stderr)
            return 0
        if args.command == "show":
            return _show(args.name)
        for name in runtime.search_names(args.text, args.limit):
            print(name)
        return 0
    except (RuntimeError, FileNotFoundError) as e:     # no data yet, or offline with none
        print(e, file=sys.stderr)
        return 1
