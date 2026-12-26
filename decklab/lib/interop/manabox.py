"""Lossless ManaBox CSV export and tolerant collection/deck CSV parser.

Zero-DB module: depends only on stdlib and decklab.lib.cards (gracefully tolerating
an unloaded or v4 Scryfall card index).
"""
import csv
import io
import re

from decklab.lib import cards
from decklab.lib.cards import fold


MANABOX_COLUMNS = (
    "Name",
    "Set code",
    "Set name",
    "Collector number",
    "Foil",
    "Rarity",
    "Quantity",
    "ManaBox ID",
    "Scryfall ID",
    "Purchase price",
    "Misprint",
    "Altered",
    "Condition",
    "Language",
    "Purchase price currency",
)

_FINISH_TO_INTERNAL = {
    "": "nonfoil",
    "normal": "nonfoil",
    "nonfoil": "nonfoil",
    "non-foil": "nonfoil",
    "non foil": "nonfoil",
    "false": "nonfoil",
    "no": "nonfoil",
    "0": "nonfoil",
    "foil": "foil",
    "true": "foil",
    "yes": "foil",
    "1": "foil",
    "prerelease foil": "foil",
    "pre-release foil": "foil",
    "promo foil": "foil",
    "etched": "etched",
    "etched foil": "etched",
    "foil etched": "etched",
    "foil_etched": "etched",
    "etched_foil": "etched",
    "foiletched": "etched",
    "etchedfoil": "etched",
}
_FINISH_TO_MANABOX = {"nonfoil": "normal", "foil": "foil", "etched": "etched"}

_CONDITION_TO_MANABOX = {
    "": "near_mint",
    "m": "mint",
    "mint": "mint",
    "nm": "near_mint",
    "near mint": "near_mint",
    "nearmint": "near_mint",
    "ex": "excellent",
    "excellent": "excellent",
    "gd": "good",
    "good": "good",
    "lp": "light_played",
    "light played": "light_played",
    "lightplayed": "light_played",
    "lightly played": "light_played",
    "lightlyplayed": "light_played",
    "slightly played": "light_played",
    "sp": "light_played",
    "good (lightly played)": "light_played",
    "mp": "played",
    "moderately played": "played",
    "moderatelyplayed": "played",
    "pl": "played",
    "played": "played",
    "hp": "played",
    "heavily played": "played",
    "heavilyplayed": "played",
    "heavy played": "played",
    "dmg": "poor",
    "damaged": "poor",
    "poor": "poor",
    "po": "poor",
}

_LANGUAGES = {
    "en": "en", "english": "en",
    "es": "es", "spanish": "es",
    "fr": "fr", "french": "fr",
    "de": "de", "german": "de",
    "it": "it", "italian": "it",
    "pt": "pt", "portuguese": "pt", "portuguese (brazil)": "pt",
    "ja": "ja", "jp": "ja", "japanese": "ja",
    "ko": "ko", "kr": "ko", "korean": "ko",
    "ru": "ru", "russian": "ru",
    "zhs": "zhs", "cn": "zhs", "chinese": "zhs", "simplified chinese": "zhs", "chinese simplified": "zhs",
    "zht": "zht", "tw": "zht", "traditional chinese": "zht", "chinese traditional": "zht",
    "he": "he", "hebrew": "he",
    "la": "la", "latin": "la",
    "grc": "grc", "ancient greek": "grc",
    "ar": "ar", "arabic": "ar",
    "sa": "sa", "sanskrit": "sa",
    "ph": "ph", "phyrexian": "ph",
    "qya": "qya", "quenya": "qya",
}

_HEADER_ALIASES = {
    "setcode": "set code",
    "setname": "set name",
    "collectornumber": "collector number",
    "scryfallid": "scryfall id",
    "manaboxid": "manabox id",
    "purchaseprice": "purchase price",
    "purchasepricecurrency": "purchase price currency",
    "cardname": "card name",
    "cardnumber": "card number",
    "editioncode": "edition code",
    "editionname": "edition name",
    "productname": "product name",
    "simplename": "simple name",
    "totalquantity": "total quantity",
    "bindername": "binder name",
    "bindertype": "binder type",
    "foldername": "folder name",
    "tradequantity": "trade quantity",
    "pricebought": "price bought",
}

_SAFE_INDEX_ERRORS = getattr(cards, "INDEX_ERRORS", (OSError, ValueError, RuntimeError, KeyError)) + (
    FileNotFoundError,
    RuntimeError,
    KeyError,
    AttributeError,
)
_DELIM_RE = re.compile(r'^"?sep=([,;\t])"?$', re.IGNORECASE)


def _norm_header(header):
    text = " ".join(str(header or "").replace("\ufeff", "").strip().lower().replace("_", " ").replace("-", " ").split())
    return _HEADER_ALIASES.get(text, text)


def _norm_finish(value):
    if isinstance(value, bool):
        return "foil" if value else "nonfoil"
    key = " ".join(str(value or "").strip().lower().replace("_", " ").replace("-", " ").split())
    return _FINISH_TO_INTERNAL.get(key, "nonfoil")


def _manabox_finish(value):
    return _FINISH_TO_MANABOX[_norm_finish(value)]


def _norm_condition(value):
    key = " ".join(str(value or "").strip().lower().replace("_", " ").replace("-", " ").split())
    return _CONDITION_TO_MANABOX.get(key, "near_mint")


def _norm_language(value):
    key = " ".join(str(value or "").strip().lower().split())
    if not key:
        return "en"
    return _LANGUAGES.get(key, key)


def _norm_bool(value):
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("true", "yes", "1", "y")


def _item_get(item, *keys, default=""):
    if isinstance(item, dict):
        for key in keys:
            if key in item and item[key] is not None:
                return item[key]
        return default
    for key in keys:
        val = getattr(item, key, None)
        if val is not None:
            return val
    return default


def _lookup_printing(set_code, collector_number, lookup=None):
    if not set_code or not collector_number:
        return None
    code = str(set_code).strip().lower()
    num = str(collector_number).strip()
    if lookup is not None:
        if callable(lookup):
            return lookup(code, num)
        if isinstance(lookup, dict):
            return lookup.get((code, num)) or lookup.get((code.upper(), num))
        return None
    try:
        return cards.printing(code, num)
    except _SAFE_INDEX_ERRORS:
        return None


def _lookup_scryfall_id(scryfall_id):
    if not scryfall_id:
        return None
    finder = getattr(cards, "by_scryfall_id", None)
    if not callable(finder):
        return None
    try:
        return finder(str(scryfall_id).strip())
    except _SAFE_INDEX_ERRORS:
        return None


def _cards_index_loaded():
    """Return True if cards index is readable without error, else False."""
    try:
        cards.resolve("Forest")
        return True
    except _SAFE_INDEX_ERRORS:
        return False


def _resolve_name_safe(name):
    if not name:
        return None
    try:
        return cards.resolve(name)
    except _SAFE_INDEX_ERRORS:
        return None


def export_manabox_csv(items, lookup=None):
    """Export card items to an official 15-column UTF-8 ManaBox CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(MANABOX_COLUMNS)
    for item in items:
        name = str(_item_get(item, "name", "Name", default="")).strip()
        set_code = str(_item_get(item, "set_code", "set", "Set code", default="")).strip()
        set_name = str(_item_get(item, "set_name", "Set name", default="")).strip()
        number = str(_item_get(item, "collector_number", "number", "Collector number", default="")).strip()
        raw_finish = _item_get(item, "finish", "foil", "Foil", default="nonfoil")
        rarity = str(_item_get(item, "rarity", "Rarity", default="")).strip().lower()
        raw_qty = _item_get(item, "quantity", "qty", "Quantity", default=1)
        manabox_id = str(_item_get(item, "manabox_id", "ManaBox ID", default="")).strip()
        scryfall_id = str(_item_get(item, "scryfall_id", "Scryfall ID", default="")).strip()
        purchase_price = str(_item_get(item, "purchase_price", "Purchase price", default="")).strip()
        misprint = _norm_bool(_item_get(item, "misprint", "Misprint", default=False))
        altered = _norm_bool(_item_get(item, "altered", "Altered", default=False))
        condition = _norm_condition(_item_get(item, "condition", "Condition", default="near_mint"))
        language = _norm_language(_item_get(item, "language", "Language", default="en"))
        currency = str(_item_get(item, "purchase_price_currency", "Purchase price currency", default="")).strip()

        if raw_qty in ("", None):
            qty = 1
        else:
            try:
                qty = int(raw_qty)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Quantity must be a positive integer, got {raw_qty!r}") from exc
            if qty < 1:
                raise ValueError(f"Quantity must be >= 1, got {qty!r}")

        if (not name or not set_name or not scryfall_id) and set_code and number:
            printing = _lookup_printing(set_code, number, lookup=lookup)
            if isinstance(printing, dict):
                name = name or str(printing.get("name") or "").strip()
                set_name = set_name or str(printing.get("set_name") or "").strip()
                scryfall_id = scryfall_id or str(printing.get("id") or "").strip()
                rarity = rarity or str(printing.get("rarity") or "").strip().lower()
        elif scryfall_id and (not name or not set_code or not number):
            found = _lookup_scryfall_id(scryfall_id)
            if found is not None:
                p_set, p_num, p_dict = found
                set_code = set_code or str(p_set or "").strip()
                number = number or str(p_num or "").strip()
                if isinstance(p_dict, dict):
                    name = name or str(p_dict.get("name") or "").strip()
                    set_name = set_name or str(p_dict.get("set_name") or "").strip()
                    rarity = rarity or str(p_dict.get("rarity") or "").strip().lower()

        writer.writerow([
            name,
            set_code.upper(),
            set_name,
            number,
            _manabox_finish(raw_finish),
            rarity,
            qty,
            manabox_id,
            scryfall_id,
            purchase_price,
            "true" if misprint else "false",
            "true" if altered else "false",
            condition,
            language,
            currency,
        ])
    return buf.getvalue()


def _decode_raw(raw):
    if isinstance(raw, bytes):
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw.decode("latin-1", errors="replace")
    if isinstance(raw, str):
        return raw.lstrip("\ufeff")
    raise TypeError(f"Expected bytes or str, got {type(raw).__name__}")


def _detect_layout(names):
    if ({"name", "set code", "collector number", "quantity"} <= names
            or {"name", "scryfall id", "quantity"} <= names):
        return "manabox"
    if {"count", "name", "edition"} <= names:
        return "moxfield"
    if {"quantity", "name", "edition code"} <= names:
        return "archidekt"
    if {"quantity", "card name", "set code"} <= names:
        return "dragonshield"
    has_name = bool(names.intersection({"name", "card name", "product name", "simple name"}))
    has_qty = bool(names.intersection({"quantity", "count", "qty", "total quantity"}))
    if has_name and (has_qty or "scryfall id" in names or "set code" in names or "set" in names):
        return "generic"
    return None


def _open_csv(text):
    lines = text.splitlines(keepends=True)
    if not lines:
        return None, None, 0
    first = lines[0].rstrip("\r\n").lstrip(" \ufeff")
    if first.endswith(" ") and not first.startswith("sep="):
        first = first.strip()
    m = _DELIM_RE.fullmatch(first)
    offset = 1 if m else 0
    csv_text = "".join(lines[offset:])
    delims = [m.group(1)] if m else [",", ";", "\t"]
    last_error = None
    for delim in delims:
        reader = csv.DictReader(io.StringIO(csv_text, newline=""), delimiter=delim)
        try:
            headers = reader.fieldnames or []
        except csv.Error as exc:
            last_error = exc
            continue
        names = {_norm_header(h) for h in headers if h is not None}
        layout = _detect_layout(names)
        if layout is not None:
            return layout, reader, offset
    if last_error is not None:
        raise ValueError(f"Could not read CSV: {last_error}") from None
    raise ValueError("Unrecognized CSV header: expected ManaBox, Moxfield, Archidekt, or Dragon Shield columns.")


def _extract_row(values, layout):
    get = values.get
    if layout == "manabox":
        name = get("name", "")
        set_code = get("set code", "")
        set_name = get("set name", "")
        number = get("collector number", "")
        finish = get("foil") or get("finish", "")
        qty = get("quantity", "")
        rarity = get("rarity", "")
        manabox_id = get("manabox id", "")
        scryfall_id = get("scryfall id", "")
        purchase_price = get("purchase price", "")
        currency = get("purchase price currency", "")
        misprint = get("misprint", "")
        altered = get("altered", "")
        condition = get("condition", "")
        language = get("language", "")
    elif layout == "moxfield":
        name = get("name", "")
        set_code = get("edition", "")
        set_name = get("edition name", "")
        number = get("collector number", "")
        finish = get("foil") or get("finish", "")
        qty = get("count") or get("quantity", "")
        rarity = get("rarity", "")
        manabox_id = ""
        scryfall_id = get("scryfall id", "")
        purchase_price = get("purchase price", "")
        currency = get("purchase price currency", "")
        misprint = get("misprint", "")
        altered = get("alter") or get("altered", "")
        condition = get("condition", "")
        language = get("language", "")
    elif layout == "archidekt":
        name = get("name", "")
        set_code = get("edition code", "")
        set_name = get("edition name", "")
        number = get("collector number", "")
        finish = get("finish") or get("foil", "")
        qty = get("quantity", "")
        rarity = get("rarity", "")
        manabox_id = ""
        scryfall_id = get("scryfall id", "")
        purchase_price = get("purchase price", "")
        currency = get("purchase price currency", "")
        misprint = get("misprint", "")
        altered = get("altered", "")
        condition = get("condition", "")
        language = get("language", "")
    elif layout == "dragonshield":
        name = get("card name", "")
        set_code = get("set code", "")
        set_name = get("set name", "")
        number = get("card number") or get("collector number", "")
        finish = get("printing") or get("foil") or get("finish", "")
        qty = get("quantity", "")
        rarity = get("rarity", "")
        manabox_id = ""
        scryfall_id = get("scryfall id", "")
        purchase_price = get("price bought") or get("purchase price", "")
        currency = get("purchase price currency", "")
        misprint = get("misprint", "")
        altered = get("altered", "")
        condition = get("condition", "")
        language = get("language", "")
    else:
        name = get("name") or get("card name") or get("product name") or get("simple name", "")
        set_code = get("set code") or get("set") or get("edition code") or get("edition", "")
        set_name = get("set name") or get("edition name", "")
        number = get("collector number") or get("card number") or get("number", "")
        finish = get("foil") or get("finish") or get("printing", "")
        qty = get("quantity") or get("count") or get("qty") or get("total quantity") or "1"
        rarity = get("rarity", "")
        manabox_id = get("manabox id", "")
        scryfall_id = get("scryfall id", "")
        purchase_price = get("purchase price", "")
        currency = get("purchase price currency", "")
        misprint = get("misprint", "")
        altered = get("altered") or get("alter", "")
        condition = get("condition", "")
        language = get("language", "")
    extras = {}
    if get("binder name"):
        extras["binder_name"] = get("binder name")
    if get("binder type"):
        extras["binder_type"] = get("binder type")
    if get("folder name"):
        extras["folder_name"] = get("folder name")
    return {
        "name": name,
        "set_code": set_code.lower(),
        "set_name": set_name,
        "collector_number": number,
        "finish": _norm_finish(finish),
        "rarity": rarity.lower(),
        "raw_qty": qty,
        "manabox_id": manabox_id,
        "scryfall_id": scryfall_id,
        "purchase_price": purchase_price,
        "purchase_price_currency": currency,
        "misprint": _norm_bool(misprint),
        "altered": _norm_bool(altered),
        "condition": _norm_condition(condition),
        "language": _norm_language(language),
        **extras,
    }


def parse_manabox_csv(raw, lookup=None):
    """Parse a ManaBox (or Moxfield/Archidekt/Dragon Shield) CSV into normalized items.

    Accepts bytes or str (UTF-8 BOM, cp1252/Latin-1, sep=,/;/'\\t' directives).
    Resolves rows by Scryfall ID first, then (set_code, collector_number), then name,
    tolerating an unloaded or v4 Scryfall card index gracefully.
    """
    text = _decode_raw(raw)
    if not text.strip():
        return {"items": [], "by_name": {}, "warnings": [], "total_copies": 0, "unique_cards": 0}
    layout, reader, offset = _open_csv(text)
    if reader is None:
        return {"items": [], "by_name": {}, "warnings": [], "total_copies": 0, "unique_cards": 0}

    index_ready = _cards_index_loaded() if lookup is None else True
    items = []
    by_name = {}
    warnings = []
    total_copies = 0

    for raw_row in reader:
        line_num = reader.line_num + offset
        values = {_norm_header(k): (v or "").strip() for k, v in raw_row.items() if k is not None}
        if not any(values.values()):
            continue
        parsed = _extract_row(values, layout)
        raw_qty = parsed.pop("raw_qty")
        try:
            qty = int(raw_qty)
            if qty < 1:
                raise ValueError
        except (TypeError, ValueError):
            warnings.append(f"Row {line_num}: invalid quantity {raw_qty!r} for {parsed['name'] or 'unknown card'}; skipped.")
            continue

        resolved = False
        # 1. Resolve via Scryfall ID first.
        if parsed["scryfall_id"] and lookup is None:
            found = _lookup_scryfall_id(parsed["scryfall_id"])
            if found is not None:
                p_set, p_num, p_dict = found
                parsed["set_code"] = str(p_set or parsed["set_code"]).lower()
                parsed["collector_number"] = str(p_num or parsed["collector_number"])
                if isinstance(p_dict, dict):
                    raw_name = str(p_dict.get("name") or parsed["name"]).strip()
                    if " // " in raw_name:
                        canon = _resolve_name_safe(raw_name)
                        parsed["name"] = canon if canon else raw_name
                    else:
                        parsed["name"] = raw_name
                    parsed["set_name"] = parsed["set_name"] or str(p_dict.get("set_name") or "").strip()
                    parsed["rarity"] = parsed["rarity"] or str(p_dict.get("rarity") or "").strip().lower()
                resolved = True

        # 2. Fall back to (set_code, collector_number).
        if not resolved and parsed["set_code"] and parsed["collector_number"]:
            printing = _lookup_printing(parsed["set_code"], parsed["collector_number"], lookup=lookup)
            if isinstance(printing, dict):
                raw_name = str(printing.get("name") or parsed["name"]).strip()
                if " // " in raw_name:
                    canon = _resolve_name_safe(raw_name)
                    parsed["name"] = canon if canon else raw_name
                else:
                    parsed["name"] = raw_name
                parsed["set_name"] = parsed["set_name"] or str(printing.get("set_name") or "").strip()
                parsed["scryfall_id"] = parsed["scryfall_id"] or str(printing.get("id") or "").strip()
                parsed["rarity"] = parsed["rarity"] or str(printing.get("rarity") or "").strip().lower()
                resolved = True

        # 3. Fall back to card name resolution.
        if not resolved and parsed["name"]:
            exact = _resolve_name_safe(parsed["name"])
            if exact is not None:
                parsed["name"] = exact
                resolved = True

        if not parsed["name"]:
            warnings.append(f"Row {line_num}: missing card name; skipped.")
            continue
        if index_ready and not resolved and lookup is None:
            warnings.append(f"Row {line_num}: couldn't match {parsed['name']!r} in card index; kept raw row.")

        parsed["quantity"] = qty
        items.append(parsed)
        key = fold(parsed["name"])
        by_name[key] = by_name.get(key, 0) + qty
        total_copies += qty

    return {
        "items": items,
        "by_name": by_name,
        "warnings": warnings,
        "total_copies": total_copies,
        "unique_cards": len(by_name),
    }
