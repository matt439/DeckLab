"""Corroborate a damaged set word with its printed fraction and the identified front."""
from functools import lru_cache
import json
import re

from . import precons, scan, scan_collector_line_match, scan_printing_review, scan_printing_verifier, scan_set_model

_ROW = re.compile(rf"(\d{{3,4}})\s*/\s*(\d{{3,4}})\s+[{scan.RARITIES}]")


@lru_cache(maxsize=1)
def _read_sizes(path, stamp):
    # MTGJSON may substitute totalSetSize when the base size is unknown. Only
    # a separately reported, smaller base size corroborates a printed fraction.
    raw = json.loads(path.read_bytes())
    sizes = {}
    for row in raw["data"]:
        if not isinstance(row, dict) or not isinstance(row.get("code"), str) or row.get("isOnlineOnly"):
            continue
        base, total = row.get("baseSetSize"), row.get("totalSetSize")
        sizes[row["code"].lower()] = base if type(base) is int and type(total) is int and 0 < base < total else None
    return sizes


def cached_sizes():
    """Use the existing public precon cache. Scanning never downloads a set list."""
    path = precons._cache_dir() / "SetList.json"
    try:
        stat = path.stat()
        if 0 < stat.st_size <= precons.MAX_SETS_BYTES:
            return _read_sizes(path, (stat.st_mtime_ns, stat.st_size))
    except (KeyError, OSError, TypeError, ValueError):
        pass
    return {}


def _nearby(token, total, sizes, registry):
    # Choose against all possible set words before looking up this card's
    # printings. Removing its true catalogue entry must not pick a new winner.
    if token in sizes or scan.known_set_code(token, registry):
        return None
    possible = []
    for code in sizes.keys() | registry.keys():
        if (len(token) != len(code) or sum(x != y for x, y in zip(token, code)) != 1
                or registry.get(code, {}).get("footer", {}).get("status") == "unmarked"):
            continue
        if sizes.get(code) in (None, total):
            possible.append(code)
    if len(possible) == 1 and sizes.get(possible[0]) == total:
        return possible[0]
    return None


def resolve(views, name, visual, paper, registry):
    """Only a complete and undisputed rarity-marked fraction can repair one set glyph."""
    illustration = visual.get("front_illustration_id")
    if not (name and visual.get("confidence") == "strong" and visual.get("names") == [name] and illustration):
        return {}
    rows, labels = set(), set()
    adjacent = False
    for view in views:
        row = None
        for line in scan._footer_lines(scan._clean(text).upper() for text in view):
            if match := _ROW.fullmatch(line):
                row = scan._number(match[1]), int(match[2])
                rows.add(row)
            elif match := scan._SET_LINE.match(line):
                if language := scan.LANGUAGES.get(match[2]):
                    token = match[1].lower()
                    labels.add((token, language))
                    if row is not None:
                        adjacent = True
                row = None
            else:
                row = None
    if not adjacent or len(rows) != 1 or len({language for _, language in labels}) != 1:
        return {}
    (number, total), = rows
    if int(number) > total:
        return {}
    # A clipped fraction or another marked number disputes this read even
    # when its view contained no set word.
    for view in views:
        _, known_labels, numbers, clipped = scan_collector_line_match._observations(view, set(), registry)
        if known_labels or numbers - {number} or clipped - {str(total)}:
            return {}
    sizes = cached_sizes()
    if not sizes:
        return {}
    codes = {_nearby(token, total, sizes, registry) for token, _ in labels}
    if len(codes) != 1 or None in codes:
        return {}
    code, = codes
    language = next(iter(labels))[1]
    fields = {"set": code, "number": number, "language": language}
    source = code, number
    front = paper.get(source, {})
    if (registry.get(code, {}).get("footer", {}).get("status") != "own"
            or not scan_printing_review._matches_footer(source, fields, registry)
            or front.get("illustration_id") != illustration
            or front.get("illustration_id_back") or front.get("illustration_id_front_alt")
            or scan_printing_verifier._compatible(fields, paper, registry) != {source}
            or scan_printing_review.may_share_marks(source, paper, registry)):
        return {}
    # A different set with this exact physical number and illustration also
    # needs a literal set word. Missing art on a numbered rival cannot exclude it.
    for key, printing in paper.items():
        if (key != source and scan_printing_review._matches_footer(key, {"number": number}, registry)
                and (not printing.get("illustration_id") or scan_set_model._same_art(printing, illustration))):
            return {}
    return dict(fields, set_inferred_from_fraction=True, damaged_set_words=sorted({token for token, _ in labels}))
