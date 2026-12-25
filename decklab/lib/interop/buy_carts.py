"""Multi-deck missing-card deduplication and vendor buy-cart exports.

Zero-DB module: computes physical missing card counts across one or more decks
against an optional read-only collection overlay, and formats TCGplayer,
Cardmarket, Card Kingdom, and plain-text buy lists.
"""
from urllib.parse import quote

from decklab.lib import cards, decks
from decklab.lib.cards import fold


BUY_CART_VENDORS = ("tcgplayer", "cardmarket", "cardkingdom", "text")
MAX_TCGPLAYER_URL_LENGTH = 2000
TCGPLAYER_MASS_ENTRY_URL = "https://www.tcgplayer.com/massentry"
CARDMARKET_WANTS_URL = "https://www.cardmarket.com/en/Magic/Wants"
CARDKINGDOM_BUILDER_URL = "https://www.cardkingdom.com/builder"

_PLAYABLE_SECTIONS = {s.lower(): s for s in decks.SECTIONS}
_PLAYABLE_SECTIONS.update({"main": "Deck", "mainboard": "Deck"})
_SAFE_INDEX_ERRORS = getattr(cards, "INDEX_ERRORS", (OSError, ValueError, RuntimeError, KeyError)) + (
    FileNotFoundError,
    RuntimeError,
    KeyError,
    AttributeError,
)


def _iter_decks(decks_sections):
    """Yield (deck_id, sections_dict) from a single sections dict or iterable of decks."""
    if not decks_sections:
        return
    if isinstance(decks_sections, dict):
        # Could be a single sections dict {"Deck": [...]} or {"id": ..., "sections": ...}.
        if "sections" in decks_sections and isinstance(decks_sections["sections"], dict):
            yield str(decks_sections.get("id") or "deck"), decks_sections["sections"]
        else:
            yield "deck", decks_sections
        return
    for idx, entry in enumerate(decks_sections, 1):
        if isinstance(entry, dict) and isinstance(entry.get("sections"), dict):
            yield str(entry.get("id") or f"deck-{idx}"), entry["sections"]
        elif isinstance(entry, (tuple, list)) and len(entry) == 2 and isinstance(entry[1], dict):
            yield str(entry[0]), entry[1]
        elif isinstance(entry, dict):
            yield f"deck-{idx}", entry


def _line_parts(item):
    if isinstance(item, dict):
        qty = int(item.get("quantity") if item.get("quantity") is not None else item.get("qty", 1))
        name = str(item.get("name") or "").strip()
        set_code = item.get("set") or item.get("set_code") or None
        number = item.get("number") or item.get("collector_number") or None
    else:
        qty = int(getattr(item, "quantity", 1))
        name = str(getattr(item, "name", "")).strip()
        set_code = getattr(item, "set", None) or getattr(item, "set_code", None) or None
        number = getattr(item, "number", None) or getattr(item, "collector_number", None) or None
    if qty < 1 or not name:
        return None
    set_code = str(set_code).strip().lower() if set_code else None
    number = str(number).strip() if number else None
    return qty, name, set_code, number


def _resolve_safe(name):
    try:
        return cards.resolve(name)
    except _SAFE_INDEX_ERRORS:
        return None


def _cheapest_eur(exact):
    """Cheapest paper EUR price for exact card name (v5 index), or None if unavailable."""
    try:
        all_printings = cards.printings(exact)
    except _SAFE_INDEX_ERRORS:
        return None
    best_nonfoil = None
    best_foil = None
    unplayable = getattr(cards, "UNPLAYABLE_PRICE_SET_TYPES", {"memorabilia"})
    for p in all_printings:
        if not isinstance(p, dict):
            continue
        if p.get("digital") or "paper" not in (p.get("games") or ()):
            continue
        if p.get("oversized") or p.get("set_type") in unplayable:
            continue
        eur = p.get("eur")
        if eur is not None and (best_nonfoil is None or eur < best_nonfoil):
            best_nonfoil = eur
        eur_foil = p.get("eur_foil")
        if eur_foil is not None and (best_foil is None or eur_foil < best_foil):
            best_foil = eur_foil
    return best_nonfoil if best_nonfoil is not None else best_foil


def _card_estimates(name, preferred_set, preferred_number):
    """Return (est_usd, est_eur, resolved_set, resolved_number)."""
    exact = _resolve_safe(name)
    if exact is None:
        return None, None, preferred_set, preferred_number
    est_usd = None
    out_set = preferred_set
    out_num = preferred_number
    try:
        cheapest = cards.cheapest_usd(exact)
    except _SAFE_INDEX_ERRORS:
        cheapest = None
    if cheapest is not None:
        usd, c_set, c_num, _finish = cheapest
        est_usd = round(float(usd), 2)
        if not out_set:
            out_set = c_set
            out_num = c_num
    eur = _cheapest_eur(exact)
    est_eur = round(float(eur), 2) if eur is not None else None
    return est_usd, est_eur, out_set, out_num


def compute_missing(decks_sections, collection_by_name=None, *, ignore_basics=False):
    """Deduplicate physical card demand across selected decks against owned copies.

    Each owned physical copy counts once across all selected decks. Basic lands are
    included by default unless ignore_basics=True.
    """
    owned_map = {}
    for raw_name, raw_qty in (collection_by_name or {}).items():
        try:
            qty = max(int(raw_qty), 0)
        except (TypeError, ValueError):
            continue
        if qty:
            raw_text = str(raw_name)
            canon = _resolve_safe(raw_text) or raw_text
            key = fold(canon)
            owned_map[key] = owned_map.get(key, 0) + qty

    demand = {}
    for deck_id, sections in _iter_decks(decks_sections):
        for raw_section, lines in (sections or {}).items():
            if str(raw_section).strip().lower() not in _PLAYABLE_SECTIONS or not lines:
                continue
            for item in lines:
                parts = _line_parts(item)
                if parts is None:
                    continue
                qty, raw_name, set_code, number = parts
                exact = _resolve_safe(raw_name) or raw_name
                key = fold(exact)
                if ignore_basics and key in decks._BASIC_KEYS:
                    continue
                row = demand.get(key)
                if row is None:
                    row = {
                        "name": exact,
                        "needed": 0,
                        "set": set_code,
                        "collector_number": number,
                        "decks": [],
                    }
                    demand[key] = row
                row["needed"] += qty
                if deck_id not in row["decks"]:
                    row["decks"].append(deck_id)
                if not row["set"] and set_code:
                    row["set"] = set_code
                    row["collector_number"] = number

    missing = []
    for key, row in sorted(demand.items(), key=lambda pair: (pair[1]["name"].casefold(), pair[1]["name"])):
        owned = owned_map.get(key, 0)
        short = max(row["needed"] - owned, 0)
        if short <= 0:
            continue
        est_usd, est_eur, out_set, out_num = _card_estimates(row["name"], row["set"], row["collector_number"])
        missing.append({
            "name": row["name"],
            "needed": row["needed"],
            "owned": owned,
            "short": short,
            "set": out_set,
            "collector_number": out_num,
            "decks": row["decks"],
            "est_usd": est_usd,
            "est_eur": est_eur,
        })

    total_missing = sum(item["short"] for item in missing)
    est_total_usd = round(sum(item["est_usd"] * item["short"] for item in missing if item["est_usd"] is not None), 2)
    est_total_eur = round(sum(item["est_eur"] * item["short"] for item in missing if item["est_eur"] is not None), 2)
    return {
        "missing": missing,
        "total_missing_copies": total_missing,
        "est_total_usd": est_total_usd,
        "est_total_eur": est_total_eur,
    }


def _cart_items(missing_items):
    if isinstance(missing_items, dict) and "missing" in missing_items:
        missing_items = missing_items["missing"]
    out = []
    for item in missing_items or ():
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            raw_qty = next(
                (item[k] for k in ("short", "quantity", "qty", "needed") if item.get(k) is not None),
                0,
            )
            set_code = item.get("set") or item.get("set_code") or None
            number = item.get("collector_number") or item.get("number") or None
        else:
            name = str(getattr(item, "name", "")).strip()
            raw_qty = getattr(item, "quantity", 0)
            set_code = getattr(item, "set", None) or None
            number = getattr(item, "number", None) or None
        qty = int(raw_qty)
        if qty < 1 or not name:
            continue
        set_code = str(set_code).strip().upper() if set_code else None
        number = str(number).strip() if number else None
        out.append((qty, name, set_code, number))
    return out


def _tcgplayer_line(qty, name, set_code, number):
    if set_code and number:
        return f"{qty} {name} [{set_code}] {number}"
    if set_code:
        return f"{qty} {name} [{set_code}]"
    return f"{qty} {name}"


def _tcgplayer_url(lines):
    if not lines:
        return TCGPLAYER_MASS_ENTRY_URL, False
    prefix = f"{TCGPLAYER_MASS_ENTRY_URL}?c="
    sep = "||"
    encoded_parts = []
    current_len = len(prefix)
    truncated = False
    for line in lines:
        part = quote(line, safe="")
        added = (len(sep) if encoded_parts else 0) + len(part)
        if current_len + added > MAX_TCGPLAYER_URL_LENGTH:
            truncated = True
            break
        encoded_parts.append(part)
        current_len += added
    if not encoded_parts:
        return TCGPLAYER_MASS_ENTRY_URL, True
    return prefix + sep.join(encoded_parts), truncated


def export_buy_cart(missing_items, vendor):
    """Export missing items for tcgplayer, cardmarket, cardkingdom, or plain text."""
    vendor_key = str(vendor or "").strip().lower()
    if vendor_key not in BUY_CART_VENDORS:
        raise ValueError(f"Unsupported vendor {vendor!r}; expected one of {BUY_CART_VENDORS}")
    entries = _cart_items(missing_items)
    total_copies = sum(qty for qty, _, _, _ in entries)
    url_truncated = False

    if vendor_key == "tcgplayer":
        lines = [_tcgplayer_line(qty, name, set_code, number) for qty, name, set_code, number in entries]
        url, url_truncated = _tcgplayer_url(lines)
    elif vendor_key == "cardmarket":
        lines = [
            f"{qty} {name} ({set_code})" if set_code else f"{qty} {name}"
            for qty, name, set_code, _number in entries
        ]
        url = CARDMARKET_WANTS_URL
    elif vendor_key == "cardkingdom":
        lines = [f"{qty} {name}" for qty, name, _set_code, _number in entries]
        url = CARDKINGDOM_BUILDER_URL
    else:
        lines = [f"{qty} {name}" for qty, name, _set_code, _number in entries]
        url = None

    content = "\n".join(lines) + ("\n" if lines else "")
    return {
        "vendor": vendor_key,
        "filename": f"buylist-{vendor_key}.txt",
        "mime": "text/plain; charset=utf-8",
        "content": content,
        "url": url,
        "url_truncated": url_truncated,
        "item_count": len(lines),
        "total_copies": total_copies,
    }
