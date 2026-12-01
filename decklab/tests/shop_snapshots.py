"""Synthetic shop listings, snapshot envelopes and purchase queue rows."""
from decklab.lib import shops
from decklab.lib.shops import gamesportal

AT = "2026-11-01T02:00:00+11:00"
GP_AT = "2026-11-01T02:30:00+11:00"


def listing(price="1.25", stock=2, finish="nonfoil", set_code="fdn", number="227"):
    return {"price": price, "stock": stock, "finish": finish, "set": set_code, "number": number,
            "condition": "Regular", "url": f"{shops.SITE}/cards/X/{set_code.upper()}/{number}"}


def entry(*items, status="ok", at=AT, **extra):
    return {"status": status, "at": at, "listings": list(items), **extra}


def mtgmate(cards):
    return {"version": 1, "shop": "MTGMate", "site": shops.SITE, "fetched_at": AT, "started_at": AT, "cards": cards}


def games_portal(cards):
    return {"version": 1, "shop": gamesportal.SHOP, "site": gamesportal.SITE, "fetched_at": GP_AT,
            "started_at": GP_AT, "cards": cards}


def row(name, number, **extra):
    return {"queue_row": number, "name": name, "quantity": "1", "state": "ready", "for": "Otters", "printing": "any",
            "set": "", "collector_number": "", "finish": "", **extra}
