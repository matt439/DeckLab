"""Collection upload detection, conversion and Scryfall matching orchestration.

The HTTP handlers, preview lifecycle and mutable validation limits stay in
collection_edit. Read that module's attributes at call time so existing callers
and test patches retain one owner; importing this module does not read them.
The original parser names remain available through collection_edit.
"""
import csv
import io
import re

from decklab.lib import decks
from decklab.lib.inventory import copy_notes, rules

from .common import ApiError, _public
from . import collection_import_formats as vendors

ACCEPTED = ("ManaBox, Moxfield, Deckbox, Deck Lab collection columns, Archidekt, Dragon Shield, "
            "Delver Lens's supported CSV presets, TCGplayer CSV, or a plain text list of qty Name (SET) number lines")
_HEADER_ALIASES = {"setcode": "set code", "setname": "set name", "cardname": "card name", "cardnumber": "card number",
                   "collectornumber": "collector number", "editioncode": "edition code", "editionname": "edition name",
                   "productname": "product name", "productid": "product id", "productline": "product line",
                   "simplename": "simple name", "totalquantity": "total quantity", "foldername": "folder name",
                   "tradequantity": "trade quantity"}


def _norm(header):
    text = " ".join(str(header or "").replace("﻿", "").strip().lower().replace("_", " ").split())
    return _HEADER_ALIASES.get(text, text)


def detect(headers):
    """The FORMATS name of an upload's header row, or None."""
    names = {_norm(h) for h in headers}
    if {"name", "set", "collector number", "finish", "quantity"} <= names:
        return "collection"
    if {"name", "set code", "collector number", "quantity"} <= names:
        return "manabox"
    if {"count", "name", "edition", "card number"} <= names:
        return "deckbox"
    if {"count", "name", "edition", "collector number"} <= names:
        return "moxfield"
    return vendors.detect(names)


def _condition(value, fmt):
    word = " ".join(str(value or "").strip().lower().replace("_", " ").replace("-", " ").split())
    if not word:
        return ""
    if fmt == "collection" and value.strip().upper() in owner.CONDITIONS:
        return value.strip().upper()
    return owner._CONDITION_FORMAT.get(fmt, {}).get(word) or owner._CONDITION_WORDS.get(word, "")


def _language(value):
    word = str(value or "").strip().lower()
    return owner._LANGUAGE_WORDS.get(word, "") if word else ""


def _finish(value, fmt):
    word = str(value or "").strip().lower()
    if fmt == "collection":
        return {"normal": "nonfoil", "non-foil": "nonfoil", "foil etched": "etched", "foil_etched": "etched"}.get(word, word)
    if word in ("", "normal", "nonfoil", "non-foil", "false", "no", "0"):
        return "nonfoil"
    if word in ("etched", "etched foil", "foil etched"):
        return "etched"
    if word in ("foil", "true", "yes", "1", "pre-release foil", "prerelease foil", "promo foil"):
        return "foil"
    return word


def _too_many_rows():
    return ApiError(400, f"That file has more than {owner.MAX_IMPORT_ROWS:,} rows of cards, and an import is limited to "
                         f"{owner.MAX_IMPORT_ROWS:,}: split it into smaller files and import each one.")


def _checked(row, set_name, problem=None):
    if problem is not None:
        pass
    elif not re.fullmatch(r"\d{1,4}", row["quantity"]) or not 1 <= int(row["quantity"]) <= owner.MAX_QUANTITY:
        problem = f"quantity {row['quantity']!r} isn't a whole number from 1 to {owner.MAX_QUANTITY}"
    elif row["finish"] not in owner.FINISHES:
        problem = f"unknown finish {row['finish']!r}"
    elif row["set"] and not owner.SET_RE.fullmatch(row["set"]):
        problem = f"unknown set code {row['set']!r}"
    elif row["collector_number"] and not owner.NUMBER_RE.fullmatch(row["collector_number"]):
        problem = f"unknown collector number {row['collector_number']!r}"
    elif len(row["name"]) > owner.MAX_NAME or any(owner._CONTROL_RE.search(v) for v in (*row.values(), set_name or "")):
        problem = "a field has a control character (a tab or line break inside a cell, say), or the name is too long"
    elif row["notes"].startswith(owner.FORMULA_STARTS):
        problem = "the notes start with = + - or @, which a spreadsheet would run as a formula"
    else:
        quantity = int(row["quantity"])
        row["quantity"] = str(quantity)
        if copy_notes.counts_exceed_quantity(row, quantity):
            problem = "The notes count more copies than this row contains."
    for key in ("condition", "language", "notes"):
        limit = owner.MAX_TEXT[key]
        if key == "notes":
            limit = copy_notes.note_limit(row[key], row["quantity"], limit)
            if len(row[key]) > limit and copy_notes.has_counts(row[key], row["quantity"]):
                problem = problem or "The notes are too long to keep their counted copy details. Shorten the prose before importing."
        row[key] = row[key][:limit]
    return row, problem


def _source_rows(text, fmt, reader, line_offset=0):
    """[(line, row, set_name, problem)] of an upload in fmt: collection.csv's
    columns as text, before Scryfall matching. ApiError 400 for more than
    MAX_IMPORT_ROWS rows (reading stops at the first one over)."""
    out = []
    for raw in reader:
        line = reader.line_num + line_offset
        values = {_norm(k): (v or "").strip() for k, v in raw.items() if k is not None}
        extra_cells = any(value.strip() for value in raw.get(None, ()))
        if not any(values.values()) and not extra_cells:
            continue
        if len(out) >= owner.MAX_IMPORT_ROWS:
            raise _too_many_rows()
        get = values.get
        problem = None
        if fmt == "collection":
            row = {"name": get("name", ""), "set": get("set", "").lower(),
                   "collector_number": get("collector number", ""), "finish": _finish(get("finish"), fmt),
                   "quantity": get("quantity", ""), "condition": _condition(get("condition"), fmt),
                   "language": _language(get("language")), "notes": get("notes", "")}
            set_name = None
        elif fmt == "manabox":
            row = {"name": get("name", ""), "set": get("set code", "").lower(),
                   "collector_number": get("collector number", ""), "finish": _finish(get("foil"), fmt),
                   "quantity": get("quantity", ""), "condition": _condition(get("condition"), fmt),
                   "language": _language(get("language")), "notes": ""}
            set_name = get("set name")
        elif fmt in vendors.FORMATS:
            row, set_name, problem = vendors.convert(values, fmt, finish=_finish, condition=_condition, language=_language)
        else:
            code = get("edition code", "") if fmt == "deckbox" else get("edition", "")
            row = {"name": get("name", ""), "set": code.lower(),
                   "collector_number": get("card number" if fmt == "deckbox" else "collector number", ""),
                   "finish": _finish(get("foil"), fmt), "quantity": get("count", ""),
                   "condition": _condition(get("condition"), fmt), "language": _language(get("language")),
                   "notes": ""}
            set_name = get("edition") if fmt == "deckbox" else None
        if extra_cells:
            problem = "This row has more values than the CSV has columns."
        row, problem = _checked(row, set_name, problem)
        if problem is None:
            marks, problem = copy_notes.source_flags(values, fmt, row["quantity"])
            row["notes"] = rules.merge_notes(row["notes"], marks)
        out.append((line, row, set_name, problem))
    return out


def _text_rows(text):
    out = []
    for number, text_line in enumerate(text.splitlines(), 1):
        line = text_line.strip()
        if not line or line.startswith("#") or line in decks.SECTIONS:
            continue
        if len(out) >= owner.MAX_IMPORT_ROWS:
            raise _too_many_rows()
        problem = None
        try:
            parsed = decks.parse_line(re.sub(r"^(\d+x?)\t+", r"\1 ", line))
            row = {"name": parsed.name, "set": parsed.set or "", "collector_number": parsed.number or "",
                   "finish": parsed.finish, "quantity": str(parsed.quantity), "condition": "", "language": "", "notes": ""}
        except (decks.DecklistError, ValueError):
            row = {**dict.fromkeys(owner.FIELDS, ""), "name": line[:owner.MAX_NAME], "finish": "nonfoil"}
            problem = "This isn't a qty Name (SET) number card line. Check it before importing."
        row, problem = _checked(row, None, problem)
        out.append((number, row, None, problem))
    return out


def _looks_text(text):
    return any(re.match(r"\d+x?[ \t]+\S", line.strip()) for line in text.splitlines())


def _read_source(text):
    """The detected format and converted source rows, before matching or merging."""
    text = text.lstrip("﻿")
    try:
        lines = text.splitlines(keepends=True)
        directive = lines[0].rstrip("\r\n").strip('"').lower() if lines else ""
        offset = int(directive in ("sep=,", "sep=;", "sep=\t"))
        csv_text = "".join(lines[offset:])
        choices = [directive[4:]] if offset else [",", "\t", ";"]
        fmt = None
        header_error = None
        for separator in choices:
            reader = csv.DictReader(io.StringIO(csv_text, newline=""), delimiter=separator, strict=True)
            try:
                headers = reader.fieldnames or []
            except csv.Error as error:
                # A quoted header may fail with the wrong delimiter. Only its matching
                # delimiter should determine whether the rows are valid CSV.
                header_error = header_error or error
                continue
            fmt = detect(headers)
            if fmt is not None:
                break
        if fmt is None:
            if not offset and _looks_text(text):
                return "text", _text_rows(text)
            if header_error is not None:
                raise header_error
            raise ApiError(400, "That file isn't a known layout. Accepted: " + ACCEPTED + ".")
        if len({_norm(header) for header in headers}) != len(headers):
            raise ApiError(400, "The CSV needs unique column names. Accepted: " + ACCEPTED + ".")
        source = _source_rows(text, fmt, reader, line_offset=offset)
    except csv.Error as e:
        raise ApiError(400, f"That file can't be read as CSV: {_public(e)}") from None
    return fmt, source


def review_rows(source_rows, skip_groups=()):
    """Merge retained, already checked source contributions without matching again.

    Source lines and groups belong to the preview, before equal printing identities
    merge. Work on copies so a review never changes that immutable source evidence.
    """
    excluded = set(skip_groups)
    rows, by_key, dropped = [], {}, 0
    for source in source_rows:
        if source["group"] in excluded:
            continue
        row, line, problem = source["row"], source["line"], source["problem"]
        if source["dropped_basic"]:
            dropped += int(row["quantity"])
            continue
        if problem is None and rules.ident(row) in by_key:
            first = by_key[rules.ident(row)]
            first.update(copy_notes.merge(first, row))
            continue
        entry = {**{k: row.get(k, "") for k in owner.FIELDS}, "line": line, "problem": problem}
        rows.append(entry)
        if problem is None:
            by_key[rules.ident(entry)] = entry
    problems = [{"line": r["line"], "message": r["problem"]} for r in rows if r["problem"]]
    return rows, problems, dropped


def _set_label(code, name):
    """A bounded single-line display label; source values remain in the review rows."""
    label = f"{name} ({code.upper()})" if name and code else name or code.upper() or "Unknown set"
    return " ".join(owner._CONTROL_RE.sub(" ", label).split())[:owner.MAX_NAME] or "Unknown set"


def read_review(text, existing=()):
    """An upload's original source groups and unmerged checked contributions.

    Group by the supplied set code, else its supplied name, else Unknown set.
    Matching may resolve a different final printing; it never changes group membership.
    Group ids are short server-assigned labels meaningful only with this preview token.
    """
    fmt, source = _read_source(text)
    existing = set(existing)
    source_rows, groups, by_set = [], [], {}
    for line, row, set_name, problem in source:
        code, name = row["set"], set_name or ""
        key = ("code", code.casefold()) if code else ("name", name.casefold()) if name else ("unknown", "")
        if key not in by_set:
            group = {"id": f"g{len(groups) + 1}", "code": code, "name": name, "label": _set_label(code, name),
                     "rows": 0, "problem_rows": 0, "valid_rows": 0, "valid_cards": 0,
                     "dropped_basics": 0, "lines": []}
            by_set[key] = group
            groups.append(group)
        group = by_set[key]
        # Basics are checked before matching, as read_upload has always done.
        basic = problem is None and rules.ordinary_basic(row) and rules.ident(row) not in existing
        if problem is None and not basic:
            row, problem = owner.match(row, set_name)
        source_rows.append({"line": line, "group": group["id"], "source_set": {"code": code, "name": name},
                            "row": {k: row.get(k, "") for k in owner.FIELDS}, "problem": problem,
                            "dropped_basic": basic})
        group["rows"] += 1
        group["lines"].append(line)
        if problem is not None:
            group["problem_rows"] += 1
        elif basic:
            group["dropped_basics"] += int(row["quantity"])
        else:
            group["valid_rows"] += 1
            group["valid_cards"] += int(row["quantity"])
    rows, problems, dropped = review_rows(source_rows)
    return {"format": fmt, "rows": rows, "problems": problems, "dropped_basics": dropped,
            "source_rows": source_rows, "groups": groups}


def read_upload(text, existing=()):
    """(format, rows, problems, dropped_basics), preserving the existing parser contract.

    Matched rows have the eight collection fields, line and problem; duplicate printing
    identities merge at the first line, and ordinary basics are omitted unless tracked.
    """
    review = read_review(text, existing)
    return review["format"], review["rows"], review["problems"], review["dropped_basics"]


def scan_changes(existing, additions):
    """Show what the additive merge will do to each reviewed printing."""
    keys = {rules.ident(row) for row in additions}
    before = {rules.ident(row): row for row in existing if rules.ident(row) in keys}
    try:
        merged, _ = rules.merge_rows(before.values(), [("Scanned cards", additions)])
    except rules.InvalidCards as error:
        raise ApiError(409, _public(error)) from None
    changes = []
    for row in merged:
        old = before.get(rules.ident(row), {})
        changes.append({**{field: row[field] for field in ("name", "set", "collector_number", "finish")},
                        "before_quantity": int(old.get("quantity", 0)), "after_quantity": int(row["quantity"]),
                        "changed_fields": [field for field in ("condition", "language", "notes")
                                           if old and row[field] != old[field]]})
    return changes


# Define the re-exported functions before importing their mutable owner, so
# either module can be imported first without reading a partial definition.
from . import collection_edit as owner
