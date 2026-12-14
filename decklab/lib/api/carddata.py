"""The card data's state: the background update (update_cards), the 503
that everything needing card data raises until the index can be loaded
(_require_cards), and GET /api/status.

UPDATE lives here only: the server reads api.carddata.UPDATE, and tests
patch it here.
"""
import datetime
import json
import math
import threading
import traceback
from pathlib import Path

from decklab.lib import card_freshness, cards, config, currency, inventory, pricing_setting, shops

from . import common
from .common import ApiError, _public

# What the background card update is doing, for status() and the 503 message.
# The server's update thread changes it through update_cards().
UPDATE = {"running": False, "error": None}
_update_lock = threading.Lock()

# What reading a missing, cut-off, damaged or out-of-date card index can raise.
_INDEX_ERRORS = cards.INDEX_ERRORS
_last_index_error = [None]      # the last reason logged, so a missing index is logged once


def update_cards(force=False, log=None):
    """Run cards.update(), then load the index and the exchange rate, so the
    first page doesn't wait for them. While it runs, status() says updating.
    Returns False without doing anything if an update is already running.
    Any error is logged and kept for status() rather than raised."""
    log = log or common._log
    with _update_lock:
        if UPDATE["running"]:
            return False
        UPDATE["running"] = True
    try:
        cards.update(force=force, log=log)
        cards.info()
        try:
            cards.usd_to_aud()
        except RuntimeError as e:        # offline with no cached rate: prices wait
            log(f"No USD->{currency.code()} rate yet: {e}")
        UPDATE["error"] = None
    except Exception as e:              # a background thread: keep it for status()
        UPDATE["error"] = _public(e)
        log("Card data update failed:\n" + traceback.format_exc())
    finally:
        UPDATE["running"] = False
    return True


def _index_info():
    """(cards.info(), None) when the card index can be loaded, else (None, a
    plain reason). The full error goes to the server log, once per reason."""
    try:
        return cards.info(), None
    except _INDEX_ERRORS as e:
        if isinstance(e, FileNotFoundError):
            reason = "There's no card data on the PC yet"
        elif isinstance(e, RuntimeError):
            reason = "The card data on the PC is in an older format and needs rebuilding"
        else:
            reason = "The card data on the PC can't be read (it may be damaged) and needs rebuilding"
        detail = f"{type(e).__name__}: {e}"
        if _last_index_error[0] != detail:
            _last_index_error[0] = detail
            common._log("Card data is being downloaded and indexed for this first start."
                        if isinstance(e, FileNotFoundError) and UPDATE["running"] else
                        f"The card index can't be loaded: {detail}")
        return None, reason


def _require_cards(*, tag_wait=False):
    """Raise ApiError 503 until the card index can be loaded. The message is
    for the person holding the phone; the details are in the server log."""
    info, reason = _index_info()
    if info is not None:
        return
    recovery = _card_recovery()
    extra = {"reason": "card_data"} if tag_wait else {}
    if UPDATE["running"]:
        raise ApiError(503, "The card data is still being downloaded from Scryfall and indexed "
                            "(the first start takes a few minutes). Try again shortly." + recovery, **extra)
    if UPDATE["error"]:
        raise ApiError(503, "There's no card data yet: the last download from Scryfall failed. "
                            "Deck Lab tries again by itself; the server log on the PC says what "
                            "went wrong." + recovery, **extra)
    raise ApiError(503, f"{reason}. Deck Lab gets it from Scryfall when it starts; the server log "
                        f"on the PC says more." + recovery, **extra)


def _named_admin():
    """True for a request naming an admin profile (not a script naming nobody, nor a member)."""
    from . import guard
    try:
        viewer = guard.viewer()
    except ApiError:
        viewer = None
    return bool(viewer) and viewer.get("role") == "admin"


def _card_recovery():
    """Fixed local instructions only to a named admin; never a raw index/update error."""
    if not _named_admin():
        return ""
    return (" On the server PC run python -m decklab.lib.cards update; see "
            "decklab/data/logs/server.log (or the configured server log).")


def _cached_rate(code=None):
    """{"rate", "date"} of the USD rate in the configured currency (lib/currency) cached on disk,
    or None. Never fetches: status() must answer at once. USD needs no rate: 1, dated today as
    cards.usd_to_aud() dates it, so readers that need a dated rate (the variant buying summary) work."""
    code = code or currency.code()
    if code == "USD":
        return {"rate": 1.0, "date": datetime.date.today().isoformat()}
    try:
        data = json.loads(Path(cards.fx_file(code)).read_text(encoding="utf-8"))
        if data.get("to", "AUD") != code:
            return None
        rate, date = data["rate"], data["date"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if isinstance(rate, (int, float)) and math.isfinite(rate) and isinstance(date, str):
        return {"rate": rate, "date": date}
    return None


def add_buying_estimates(rows):
    """Attach a dated, per-copy estimate when both the printing price and local FX cache exist."""
    try:
        code = currency.code()
        rate = _cached_rate(code)
        if not rate or type(rate["rate"]) not in (int, float) or not math.isfinite(rate["rate"]) or rate["rate"] <= 0:
            return
        price_date = cards.price_date()
        if any(datetime.date.fromisoformat(day).isoformat() != day for day in (price_date, rate["date"])):
            return
    except Exception:  # an unreadable cache never prevents reviewing the purchase quantities
        return
    for row in rows:
        try:
            cheapest = cards.cheapest_usd(row["name"])
            if cheapest is None:
                continue
            usd, set_code, number, finish = cheapest
            if type(usd) not in (int, float) or not math.isfinite(usd) or usd < 0:
                continue
            amount = usd * rate["rate"]
            if not math.isfinite(amount) or finish not in ("nonfoil", "foil", "etched") or not all(
                    isinstance(v, str) and 0 < len(v) <= 500 for v in (set_code, number)):
                continue
            row["estimate"] = {"aud": round(amount, 2), "set": set_code, "collector_number": number, "finish": finish,
                               "price_date": price_date, "rate": rate["rate"], "rate_date": rate["date"],
                               **currency.tag(code)}
        except Exception:  # one damaged printing must leave estimates for the other cards available
            continue


def _freshness(info, code):
    """E11-S85, for a named admin: {"stale", "warning"}, card_freshness's judgement of the loaded
    index's Scryfall date and the day the rate was last fetched; None to anyone else, or while there's
    no index (the 503s and the footer already say so). The warning is one fixed sentence."""
    if info is None or not _named_admin():
        return None
    bulk = info.get("bulk") if isinstance(info, dict) else None
    needed = code != "USD"
    try:
        found = card_freshness.judge((bulk or {}).get("default_cards") if isinstance(bulk, dict) else None,
                                     card_freshness.fx_fetched_on(code) if needed else None,
                                     datetime.date.today(), fx_needed=needed)
    except Exception:       # noqa: BLE001 (status must answer; the judge reads only small files)
        return None
    return {"stale": found["stale"], "warning": found["warning"]}


def _pending_deliveries():
    """Count of home orders with a pending component, only for viewers who may see home records."""
    from . import guard
    if not guard.sees_home_records():
        return None
    try:
        inv = inventory.current()
        return sum(1 for order in inv.orders
                   if order.error is None and any(c.status == "pending" for c in order.components))
    except Exception:       # noqa: BLE001 (status must answer even while inventory is unavailable)
        return None


def status():
    """GET /api/status: whether the card data is ready, and the cached rate.

    cards.error says why the index can't be loaded (None when it can), and
    update_error why the last background update failed. fx is the cached USD rate in the configured
    currency, and pricing what Settings says about the prices (E11-S53), None while config.json
    can't be read (the footer still answers, in the default currency). cards.freshness is a named
    admin's warning that the card data or the rate stopped refreshing (_freshness, E11-S85), else
    None. config holds only the
    source file's ready/missing/unreadable state and fixed guidance, never profile diagnostics."""
    info, error = _index_info()
    try:
        settings = pricing_setting.settings()     # config.json with Settings' saved choice over it
    except Exception:
        settings = None
    code = currency.code(settings) if settings is not None else currency.DEFAULT
    answer = {
        "config": config.source_status(),
        "cards": {
            "ready": info is not None,
            "built_at": info["built_at"] if info else None,
            "price_date": (cards.price_date() or None) if info else None,
            "error": error,
            "help": _card_recovery().strip() if info is None else None,
            "freshness": _freshness(info, code),
        },
        "updating": UPDATE["running"],
        "update_error": UPDATE["error"],
        "fx": _cached_rate(code),
        "pricing": pricing(code, settings) if settings is not None else None,
    }
    pending = _pending_deliveries()
    if pending is not None:
        answer["pending_deliveries"] = pending
    return answer


def pricing(code=None, settings=None):
    """What Settings says about the prices (E11-S53): the currency estimates are in and the
    price-check shops the nightly snapshot reads: Settings' Prices panel's choice, else config.json's.
    settings: pricing_setting.settings()'s (read when not given)."""
    code = code or currency.code()
    return {"currency": code, "symbol": currency.symbol(code), "currency_default": code == currency.DEFAULT,
            "shops": [{"key": adapter.key, "name": adapter.name} for adapter in shops.enabled_adapters(settings)]}
