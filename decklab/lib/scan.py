"""Proposing printings from a photo of a card (E7-S32's recognition spike).

A modern card (2015 onwards) prints its collector number, rarity, set code and
language in the bottom-left corner: "R 0107" over "FDN • EN" since Foundations,
"0227 C" before it and "002/274 C" before 2023. Read that line, and the name at
the top, with an OCR engine the PC already has, and the card index turns them
into printings: the set code and number name one printing, and the name says
whether it's the right card. On older cards the copyright line may carry a
collector number and year. Printings sharing the available evidence remain choices.

OCR: on Windows, Windows' own engine (Windows.Media.Ocr, part of Windows 10 and
11, through PowerShell; nothing to install), else Tesseract when it's on the
PATH; on Linux and macOS, Tesseract only (Debian and Ubuntu's tesseract-ocr
package, which brings its English data). Neither is a Python package and
nothing is fetched. Tesseract's TSV output is regrouped into lines in reading
order (_tsv_lines), as Windows' engine gives them. When no engine is on this
host, OcrUnavailable says so in one fixed sentence (NOT_SET_UP) and
engine_status() says why; propose() works on any text, so a phone's own text
reading or a typed line can feed it too. The findings are in
decklab/design/scanning-spike.md.

    python -m decklab.lib.scan PHOTO [PHOTO ...] [--json] [--engine auto|windows|tesseract]
    python -m decklab.lib.scan --text FILE      # lines already read, one per line
    python -m decklab.lib.scan PHOTO --tokens   # a token card: propose token, emblem and reminder faces
    python -m decklab.lib.scan --status [--json] # whether this PC has an engine (exit 1 if not)
"""
import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

from decklab.lib import cards, scan_trace, scan_windows

OCR_TIMEOUT = 60            # seconds; Windows' engine takes about one on a phone photo
TESSERACT_MEMORY = 512 * 1024 * 1024  # Linux address-space cap, enforced without preexec_fn in server threads
TESSERACT_LIMITER_HELP = "Install util-linux so prlimit can bound Tesseract's memory."
MAX_NAME_ONLY = 12          # printings offered when only the name could be read
REFERENCE_MATCH = "collector detail and reference"
NAME_LINES = 2              # the card's name is one of the first lines read (a type line may come first)
TOKEN_CUTOFF = 0.8          # how close a misread token name must be to a face name to be proposed

# Rarity letters on the bottom line: common, uncommon, rare, mythic, special,
# land (basic), token, promo.
RARITIES = "CURMSLTP"
# The language as printed (JP, not JA; CS and CT for Chinese) -> Scryfall's code.
LANGUAGES = {"EN": "en", "DE": "de", "FR": "fr", "IT": "it", "ES": "es", "SP": "es", "PT": "pt",
             "JP": "ja", "JA": "ja", "KO": "ko", "KR": "ko", "RU": "ru", "CS": "zhs", "CT": "zht"}
# Letters OCR reads for digits in a collector number, and the reverse in a set code.
_DIGIT_FOR = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "I": "1", "l": "1", "|": "1", "i": "1"})
_SET_SWAPS = {"0": "OD", "O": "0D", "D": "O0", "1": "IL", "I": "1L", "L": "I1", "5": "S", "S": "5",
              "8": "B", "B": "8", "2": "Z", "Z": "2"}

_NUM = r"[0-9OoDQIl|i]{1,4}"
_RARITY_FIRST = re.compile(rf"^([{RARITIES}])(?:\1(?=\s+\d{{3,4}}\b))?(?:\s+|(?=\d))({_NUM}[a-z]?)\b(?![)\]}}])", re.IGNORECASE)
_SHORT_JOINED_NUMBER = re.compile(rf"^([{RARITIES}]\d{{1,2}}[a-z]?[.,]?)(?:\s+(.*))?$", re.IGNORECASE)
_NUMBER_FIRST = re.compile(rf"^({_NUM}[a-z]?)(?:\s*/\s*({_NUM}))?(?:\s+([{RARITIES}]))?\b(?![)\]}}])", re.IGNORECASE)
_COPYRIGHT = re.compile(r"\bWizards?\b|\bCoast\b|©", re.IGNORECASE)
_PRINT_YEAR = re.compile(r"(?<!\d)(?:199\d|20\d\d)(?!\d)")
_OLD_FRACTION = re.compile(r"(?<![\w/])(\d{1,3})(?:\s*/\s*|\s+)\d{3}$")
# Between the set code and the language: a dot, which OCR may read as another mark ("-", "+", "°",
# "»"), as a lone "e" or "o" (only with spaces round it) or not at all. Only a star makes the card foil.
_SET_MARKS = r"[•·*★☆.,:+°»«\-]"
_SET_LINE = re.compile(rf"^([A-Z0-9]{{3,6}}|[A-Z0-9]{{2}}(?=\s*{_SET_MARKS}))"
                       rf"(?:\s*{_SET_MARKS}{{1,3}}\s*|\s+[eo]\s+|\s*)([A-Z]{{2}})\b")
_INTERLEAVED_FOOTER = re.compile(
    rf"^(?:([A-Z0-9]{{3,6}})\s+([{RARITIES}])|([{RARITIES}])\s+([A-Z0-9]{{3,6}}))"
    rf"\s+(\d{{3,4}})(?:\s*{_SET_MARKS}{{1,3}}\s*|\s+)([A-Z]{{2}})\b")
_SET_FRAGMENT = re.compile(rf"[A-Z0-9]{{2,6}}\s*{_SET_MARKS}?")
_PARTIAL_SET = re.compile(r"^([A-Z0-9]{2,6})(?:$|\s*[•·★☆*])")
_SET_WITH_BROKEN_LANGUAGE = re.compile(r"^([A-Z0-9]{2,6})\s+[A-Za-z]\b")
_SPLIT_CODE = re.compile(rf"^([A-Z0-9]{{1,2}}) ([A-Z0-9]{{1,2}})(?=\s*{_SET_MARKS})")
_LANGUAGE_START = re.compile(r"^(" + "|".join(LANGUAGES) + r")\b")
_BARE_NUMBER = re.compile(r"(\d{3,4}[a-z]?)", re.IGNORECASE)
# A second crop may drop the slash in an old set-size fraction ("S/ 302 C"
# becomes "302 C"). Only compare shapes that can be whole collector rows.
# Smaller totals need the rarity so a power/toughness box is never a footer.
_SET_TOTAL = rf"(\d{{3,4}}|\d{{1,2}}(?=\s+[{RARITIES}]\b))(?:\s+[{RARITIES}])?[.,]?"
_FRACTION_ROW = re.compile(rf"""["'’]?[\w?]{{0,5}}\s*/\s*{_SET_TOTAL}""", re.I)
_DETACHED_TOTAL = re.compile(_SET_TOTAL, re.I)
_RARITY_MARKS = frozenset(RARITIES)
# A title and its mana cost sometimes arrive as one line. Restrict stripping to
# distinct mana glyphs so a final word or numeral in a real card name survives.
_MANA_TAIL = re.compile(r"\s+(?:\{(?:\d{1,2}|[WUBRGCSXP](?:/[WUBRGP])?)\}\s*|[○●◇◆]\s*)+$")
_STARS = frozenset("★☆*")
NOT_SET_UP = "Scanning isn't set up on this server. Type the card's name instead."


class OcrUnavailable(Exception):
    """No OCR engine could read the photo; the message says why in plain words. detail, when
    given, is fix-it text for the PC's command line and doctor, never sent to a page."""

    def __init__(self, message, detail=None):
        super().__init__(message)
        self.detail = detail


class OcrMissing(OcrUnavailable):
    """The engine isn't on this host at all (rather than there and failing on the photo)."""


def _clean(line):
    return " ".join(unicodedata.normalize("NFKC", str(line)).split())


def _number(token):
    """A collector number as Scryfall writes it: confusions fixed, leading zeros dropped."""
    fixed = token.translate(_DIGIT_FOR).lower()
    digits = fixed.rstrip("abcdefghijklmnopqrstuvwxyz")
    if not digits.isdigit():
        return None
    suffix = fixed[len(digits):]
    # A split OCR word such as "OF" in "R OF 23" would otherwise invent 0f
    # and dispute the collector number read from the original exposure.
    if suffix and len(digits) == 1 and not token[0].isdigit():
        return None
    return (digits.lstrip("0") or "0") + suffix


def _footer_lines(lines):
    """Reassemble collector rows when OCR put their pieces on separate lines."""
    lines = [line for raw in lines if (line := _clean(raw))]
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        split = _SPLIT_CODE.match(line)
        if split and len(split[1] + split[2]) == 3:
            line = split[1] + split[2] + line[split.end():]
        interleaved = _INTERLEAVED_FOOTER.match(line)
        if interleaved:
            code = interleaved[1] or interleaved[4]
            rarity = interleaved[2] or interleaved[3]
            if interleaved[6] in LANGUAGES and any(c.isalpha() for c in code):
                yield f"{rarity} {interleaved[5]}"
                yield f"{code} {interleaved[6]}"
                continue
        if i < len(lines):
            following = lines[i]
            if line.endswith("/") or (following.startswith("/") and re.fullmatch(r"\d{1,4}[A-Za-z]?", line)):
                joined = line + following
                if following == "/" and i + 1 < len(lines) and _FRACTION_ROW.fullmatch(joined + lines[i + 1]):
                    yield joined + lines[i + 1]
                    i += 2
                    continue
                if _FRACTION_ROW.fullmatch(joined):
                    yield joined
                    i += 1
                    continue
            join_set = _SET_FRAGMENT.fullmatch(line) and _LANGUAGE_START.match(following)
            join_number = ((line.upper() in _RARITY_MARKS and _BARE_NUMBER.fullmatch(following))
                           or (_BARE_NUMBER.fullmatch(line) and following.upper() in _RARITY_MARKS))
            if join_set or join_number:
                line += " " + following
                i += 1
        yield line


def fraction_rows(lines):
    """Observed collector rows grouped by the number printed after their slash."""
    rows = {}
    for line in _footer_lines(lines):
        if match := _FRACTION_ROW.fullmatch(line):
            rows.setdefault(_number(match[1]), []).append(line)
    return rows


def _collector_prefix(line):
    """Number and text following the printed number/rarity, or (None, whole line)."""
    m = _SET_LINE.match(line)
    if m and m[2] in LANGUAGES:   # C17 • EN is the set line, despite its leading rarity letter.
        return None, line
    m = _RARITY_FIRST.match(line)
    if m:
        return _number(m[2]), line[m.end():].lstrip()
    m = _NUMBER_FIRST.match(line)
    if m and (m[3] or (m[2] and len(m[2]) >= 3)):
        # Reject power/toughness noise ("1/1 C") and lone non-digit letters ("i R Artist").
        if m[2] and len(m[2]) < 2:
            return None, line
        if not m[2] and not any(ch.isdigit() for ch in m[1]):
            return None, line
        return _number(m[1]), line[m.end():].lstrip()
    return None, line


def _unlocated_short_number(lines, i):
    # A lone "U4" or rules-line prefix ("m4 to its...", "4 m As type...") can
    # look like a rarity and a clipped number. Accept short unpadded forms only
    # beside a printed set line (or, with a space and >=2 chars or rarity-first, alone).
    line = lines[i]
    if (s := _SET_LINE.match(line)) and s[2] in LANGUAGES:
        return False
    if m := _SHORT_JOINED_NUMBER.match(line):
        tail = m[2] or ""
    elif (((m := _RARITY_FIRST.match(line)) and len(m[2]) <= 2 and line[m.end():].strip())
          or ((m := _NUMBER_FIRST.match(line)) and m[3] and not m[2]
              and (len(m[1]) == 1 or (len(m[1]) <= 2 and line[m.end():].strip())))):
        tail = line[m.end():].lstrip()
    else:
        return False
    neighbours = ([tail] if tail else []) + lines[max(0, i - 1):i] + lines[i + 1:i + 2]
    return not any(s[2] in LANGUAGES for n in neighbours if (s := _SET_LINE.match(n)))


def read_lines(lines):
    """What the text read off a card says: the lines that may be its name, the
    collector numbers and set codes found, a foil star and the language.
    Nothing is checked against the card index here."""
    found = {"names": [], "numbers": [], "sets": [], "foil": False, "language": "",
             "year": "", "set_fragments": []}
    lines = list(_footer_lines(lines))
    languages, finish_marks = set(), set()
    centered_dot = False
    glyphs = {}
    set_lines = []
    number_lines = []
    last_number = -3
    for i, line in enumerate(lines):
        if _unlocated_short_number(lines, i):
            continue
        number, tail = _collector_prefix(line)
        # A bare number needs adjacent set/language evidence. A power, toughness,
        # year in a copyright line or number in rules text isn't a collector number.
        if not number:
            first, _, after = line.partition(" ")
            if _BARE_NUMBER.fullmatch(first):
                neighbours = [after] if after else lines[max(0, i - 1):i] + lines[i + 1:i + 2]
                if any(m[2] in LANGUAGES for n in neighbours if (m := _SET_LINE.match(n))):
                    number, tail = _number(first), after
        m = _SET_LINE.match(tail)
        has_set = m and m[2] in LANGUAGES
        if has_set:
            set_lines.append(i)
            if m[1] not in found["sets"]:
                found["sets"].append(m[1])
            languages.add(LANGUAGES[m[2]])
            separator = tail[m.end(1):m.start(2)].strip()
            if separator in ("★", "☆", "•", "·"):
                glyphs[i] = separator
            if separator in _STARS:
                finish_marks.add("star")
            elif separator in ("•", "·", "."):
                finish_marks.add("dot")
                centered_dot |= separator in ("•", "·")
            # Some engines read both footer rows as one line, in either order.
            if not number:
                number, _ = _collector_prefix(tail[m.end():].lstrip())
        if _COPYRIGHT.search(line):
            years = _PRINT_YEAR.findall(line)
            if years:
                found["year"] = years[-1]
            if not number and (fraction := _OLD_FRACTION.search(line)):
                number = _number(fraction[1])
        if number:
            last_number = i
            number_lines.append(i)
            if number not in found["numbers"]:
                found["numbers"].append(number)
        # A detached code without a language could also be an artist's name.
        # Retain it only near a number, for checking against the index in propose().
        if not has_set and i - last_number <= 2:
            partial = _PARTIAL_SET.match(tail)
            # The set may survive next to a single garbled language/finish glyph.
            # Only use this layout immediately below an isolated rarity/number.
            if not partial and i == last_number + 1 and _RARITY_FIRST.fullmatch(lines[last_number]):
                partial = _SET_WITH_BROKEN_LANGUAGE.match(tail)
            if partial and partial[1] not in found["set_fragments"]:
                found["set_fragments"].append(partial[1])
        if not number and not has_set and any(ch.isalpha() for ch in line) and len(line) <= 60:
            found["names"].append(line)
    if len(languages) == 1:
        found["language"] = languages.pop()
    elif len(languages) > 1:
        found["language_conflict"] = True
    found["foil"] = finish_marks == {"star"}
    if found["foil"] and not any(mark in ("★", "☆") for mark in glyphs.values()):
        found["foil_asterisk"] = True
    # A missing mark, period or noisy separator can locate the language without
    # establishing the treatment. A centered dot is positive nonfoil evidence.
    found["nonfoil"] = centered_dot and finish_marks == {"dot"}
    if len(finish_marks) > 1:
        found["foil_conflict"] = True
    if len(found["sets"]) == len(found["numbers"]) == 1 and found["language"]:
        adjacent = {n + offset for n in number_lines for offset in (-1, 0, 1)}
        if adjacent.intersection(set_lines):
            found["set_near_number"] = True
        nearby_glyphs = {glyph for i, glyph in glyphs.items() if i in adjacent}
        if len(finish_marks) == 1 and nearby_glyphs:
            found["finish_mark_near_number"] = True
            # The outlined star needs a second physical view. An OCR asterisk
            # or detached punctuation never qualifies as a literal finish glyph.
            if nearby_glyphs - {"☆"}:
                found["finish_confirmed"] = True
    return found


def merged_finish_marks(*reads):
    """Combine observed treatment marks from compatible views of one physical copy."""
    foil = any(read.get("foil") for read in reads)
    nonfoil = any(read.get("nonfoil") for read in reads)
    conflict = (foil and nonfoil) or any(read.get("foil_conflict") for read in reads)
    usable = (foil or nonfoil) and not conflict
    return {"foil": foil and not conflict, "nonfoil": nonfoil and not conflict, "foil_conflict": conflict,
            "foil_asterisk": usable and foil and all(r.get("foil_asterisk", False) for r in reads if r.get("foil")),
            "pixel_dot": usable and nonfoil and any(r.get("pixel_dot") for r in reads),
            **{key: usable and any(r.get(key) for r in reads)
               for key in ("finish_mark_near_number", "finish_confirmed")}}


def _set_variants(code):
    """The set code read, then each spelling one OCR confusion away, lowercase."""
    code = code.lower()
    seen = [code]
    for i, ch in enumerate(code.upper()):
        for swap in _SET_SWAPS.get(ch, ""):
            variant = (code[:i] + swap + code[i + 1:]).lower()
            if variant not in seen:
                seen.append(variant)
    return seen


def _single_char_ocr_noise(target, candidate):
    """Whether two set codes are the same word or differ by one OCR character."""
    a, b = target.lower(), candidate.lower()
    return (a in _set_variants(b) or b in _set_variants(a)
            or (len(a) == len(b) >= 3 and sum(x != y for x, y in zip(a, b)) == 1))


def known_set_code(code, registry=None):
    """Protect a literal catalogue code or printed alias from OCR spelling corrections."""
    code = code.lower()
    if registry is None:
        from . import scan_set_model
        registry = scan_set_model.catalogue()
    if code in registry:
        return True
    try:
        if cards.has_set(code):
            return True
    except cards.INDEX_ERRORS:
        return True  # Without the index we cannot rule out a real competing edition.
    return any(code in row.get("footer", {}).get("families", ()) for row in registry.values())


def _disputed_footer(read):
    if len(read["numbers"]) > 1:
        return True
    codes = [code.lower() for code in read["sets"]]
    if len(codes) < 2:
        return False
    from . import scan_set_model
    registry = scan_set_model.catalogue()
    known = [code for code in codes if known_set_code(code, registry)]
    # Two readings such as FDN and FON can still identify the same printed word.
    return len(known) != 1 or any(not _single_char_ocr_noise(known[0], code) for code in codes)


def _finish(printing, foil):
    finishes = printing.get("finishes") or []
    if foil:
        if "foil" in finishes:
            return "foil"
        if "etched" in finishes:
            return "etched"
    if "nonfoil" in finishes:
        return "nonfoil"
    return finishes[0] if finishes else ""


def apply_finish_marks(answer, marks):
    """Carry physical mark evidence into both the read and its printing suggestions."""
    read = answer["read"]
    if all(bool(read.get(key)) == value for key, value in marks.items()):
        return answer
    choices = answer["proposals"]
    if read["foil"] != marks["foil"]:
        choices = [dict(p, finish=_finish(cards.printing(p["set"], p["collector_number"]) or {}, marks["foil"]))
                   for p in choices]
    return dict(answer, read=read | marks, proposals=choices)


def merge_language(answer, *reads, compatible=True):
    """Keep the language seen on this copy, clearing it wherever the observations disagree."""
    languages = {r["language"] for r in reads if r.get("language")}
    conflict = len(languages) > 1 or any(r.get("language_conflict") for r in reads)
    read = answer["read"]
    language = next(iter(languages), "") if compatible else read["language"]
    if conflict:
        language = ""
    if language == read["language"] and conflict == bool(read.get("language_conflict")):
        return answer
    read = dict(read, language=language, language_conflict=conflict)
    return dict(answer, read=read, proposals=[dict(p, language=language) for p in answer["proposals"]])


def _proposal(printing, canonical_name, how, read):
    return {"name": printing["name"], "canonical_name": canonical_name,
            "set": printing["set"], "collector_number": printing["collector_number"],
            "set_name": printing.get("set_name") or printing["set"].upper(),
            "finish": _finish(printing, read["foil"]), "language": read["language"], "how": how}


def _paper(printing):
    return (printing is not None and not printing.get("digital")
            and "paper" in (printing.get("games") or ("paper",)))


def _numbered_title(read):
    """Corroborate a footer against a whole printed title followed by short OCR debris."""
    if _disputed_footer(read):
        return None
    matches = set()
    for code in read["sets"]:
        for number in read["numbers"]:
            printing = cards.printing(code, number)
            if not _paper(printing) or cards.printing_card(code, number) is None:
                continue
            front = cards.fold(printing["name"]).split(" // ")[0]
            for line in read["names"][:NAME_LINES]:
                title = cards.fold(line)
                stripped = re.sub(r"^[^\w]+", "", title)
                exact_punct = stripped != title and stripped == front
                if not exact_punct:
                    if not stripped.startswith(front + " "):
                        continue
                    # A mana symbol may look like "Le", or the final word can be
                    # duplicated where two title bands overlap on adventure cards.
                    tail = stripped[len(front) + 1:].removeprefix(front.split()[-1] + " ")
                    if not (len(tail) <= 12 and re.fullmatch(r"[a-z]{1,2}|[\d\W]+", tail)):
                        continue
                name = cards.resolve(printing["name"])
                if name:
                    matches.add(name)
    return matches.pop() if len(matches) == 1 else None


def title_with_mark(read):
    """Was the whole card name followed by a short stray OCR mark in the title band?"""
    if not read.get("name") or not read.get("names"):
        return False
    name = cards.fold(read["name"]).split(" // ")[0]
    observed = cards.fold(read["names"][0])
    return observed.startswith(name + " ") and 1 <= len(observed) - len(name) - 1 <= 2


def _list_reprints(proposals, read, exact_title=None):
    """The List reproduces the original set code and number, including its illustration."""
    out, seen = [], set()
    for p in proposals:
        key = (p["set"], p["collector_number"])
        if key in seen:
            continue
        out.append(p)
        seen.add(key)
        if p["how"] not in ("name and number", "number"):
            continue
        number = f"{p['set'].upper()}-{p['collector_number']}"
        if ("plst", number) in seen:
            continue
        reprint = cards.printing("plst", number)
        if _paper(reprint) and p["canonical_name"] and cards.resolve(reprint["name"]) == p["canonical_name"]:
            out.append(_proposal(reprint, p["canonical_name"], p["how"], read))
            seen.add(("plst", number))
    return _shared_footer_choices(out, read, exact_title)


def _shared_footer_choices(proposals, read, exact_title=None):
    """Retain other paper editions that can carry this exact name, footer word and printed number."""
    if len(read["sets"]) != 1 or len(read["numbers"]) != 1:
        return proposals
    from . import scan_set_model
    registry = scan_set_model.catalogue()
    if not registry:
        return proposals
    literal, number = read["sets"][0].lower(), read["numbers"][0].lower()
    seen = {(p["set"], p["collector_number"]): p for p in proposals}
    for p in proposals:
        # A literal catalogue ID with no evidence of that printed footer is
        # useful for manual review. It cannot by itself authenticate a printing.
        key = p["set"], p["collector_number"]
        if scan_set_model.printed_identity(key)[0] == literal and literal in registry:
            words, _ = scan_set_model.footer_identity(key, registry)
            if literal not in words:
                p["how"] = "name"
    known = {p["canonical_name"]: "number" for p in proposals if p["canonical_name"] and p["how"] == "number"}
    known.update({p["canonical_name"]: "name and number" for p in proposals
                  if p["canonical_name"] and p["how"] == "name and number"})
    if exact_title:
        # A printed promo code such as PRM may have no paper catalogue entry of
        # its own. Use the title to find verified printing-specific footer words.
        known[exact_title] = "name and number"
    for name, how in known.items():
        for code, num in cards.named_printing_keys(name):
            key = code, num
            words, printed_number = scan_set_model.footer_identity(key, registry)
            if literal not in words or re.sub(r"^0+(?=\d)", "", printed_number.lower()) != number:
                continue
            record = cards.printing(code, num)
            if not _paper(record):
                continue
            if key in seen:
                if seen[key]["how"] == "name":
                    seen[key]["how"] = how
                continue
            # Multiple number-backed contenders force review, including promo
            # pack stamps whose catalogue collector number has a p/s suffix.
            item = _proposal(record, name, how, read)
            proposals.append(item)
            seen[key] = item
    order = {"name and number": 0, "number": 1, "name": 2}
    return sorted(proposals, key=lambda p: order[p["how"]])


def read_footer(lines, codes):
    """Read the isolated collector panel, including a single field from a known set."""
    # Windows sometimes reads C15 • EN as "c 15 • EN". Only normalize a known
    # set and language; "C 0015" by itself still means collector number 15.
    from . import scan_collector_line_match
    normalized = [scan_collector_line_match.normalize_footer_line(raw, codes) for raw in lines]
    read = read_lines(normalized)
    # A close-up can show just FDN or just 0227. In a whole-card photo an isolated
    # word or number could instead come from the title, rules or power/toughness.
    for raw in normalized:
        line = _clean(raw)
        if (match := _PARTIAL_SET.match(line.upper())) and match[1] in codes and match[1] not in read["sets"]:
            read["sets"].append(match[1])
        if _BARE_NUMBER.fullmatch(line) and not _PRINT_YEAR.fullmatch(line):
            number = _number(line)
            if number not in read["numbers"]:
                read["numbers"].append(number)
    return read


def propose_footer(lines, name, previous):
    """Read a close-up of the same copy. Its known name constrains the search for printings."""
    from . import scan_set_model
    printings = [p for code, number in cards.named_printing_keys(name) if _paper(p := cards.printing(code, number))]
    registry = scan_set_model.catalogue()
    identities = {key: scan_set_model.footer_identity(key, registry)
                  for key in ((p["set"], p["collector_number"]) for p in printings)}
    read = read_footer(lines, {word.upper() for words, _ in identities.values() for word in words})
    read.update(name=name, name_exact=False)  # The name came from the earlier scan.
    observed = bool(read["sets"] or read["numbers"])
    for field, key in (("sets", "set"), ("numbers", "number")):
        earlier = previous.get(key)
        if earlier and earlier not in read[field]:
            read[field].append(earlier)
    read.update(merged_finish_marks(read, previous))
    languages = {lang for lang in (read["language"], previous.get("language")) if lang}
    if len(languages) > 1:
        read["language_conflict"] = True
    read["language"] = languages.pop() if len(languages) == 1 and not read.get("language_conflict") else ""
    sets, numbers = read["sets"], read["numbers"]
    proposals = []
    if not observed:
        message = "No set code or collector number was legible in the close-up."
    else:
        compatible = []
        for p in printings:
            words, number = identities[p["set"], p["collector_number"]]
            if ((not sets or any(word.upper() in sets for word in words)) and
                    (not numbers or (_number(number) or number.lower()) in numbers)):
                compatible.append(p)
        # Include The List copies carrying the original footer even when the set
        # or number alone only narrows the choices. Ambiguity stays visible.
        exact_pair = len(sets) == len(numbers) == 1
        # A per-copy finish can separate these printings. Every compatible
        # edition must participate even when the review list shows fewer rows.
        choices = compatible if exact_pair else compatible[:MAX_NAME_ONLY]
        proposals = _list_reprints([_proposal(p, name, "name and number", read) for p in choices], read)
        if not exact_pair:
            for p in proposals:
                p["how"] = "name"
        if len(sets) > 1 or len(numbers) > 1:
            message = "The scans disagree on the collector details. Check the set and number on this copy."
        elif not proposals:
            message = f"The collector details do not match a known printing of {name}. Check the card or retry."
        elif not (sets and numbers):
            missing = "collector number" if sets else "set code"
            message = f"The {missing} is still missing. Retry the close-up or choose the printing."
        else:
            message = _message(read, name, proposals)
    return {"read": read, "proposals": proposals, "message": message}


def propose(lines):
    """Printings the text read off one card may be, best first, from the card index.

    Each proposal has name (that printing's name), canonical_name (its deck identity if known),
    set, collector_number, set_name, finish (foil only
    when a star was read), language ("" when unread) and how: "name and number"
    (the number read, and the set code when one was, name a printing of the
    card whose name was read; several of them when reprints share the number
    and no set code agreed, so none is certain),
    "number" (they name a printing, but the name wasn't read or differs) or
    "name" (the name suggests possibilities, but the printing needs review).
    Raises FileNotFoundError or RuntimeError without a usable card index."""
    lines = tuple(lines)
    read = read_lines(lines)
    title = next(filter(None, map(_clean, lines)), None)
    name = None
    name_exact = False
    source, similarity = "no-title-match", None
    for line in read["names"][:NAME_LINES]:     # lower down, "Vigilance" is a keyword, not the card
        name = cards.resolve(line)
        if not name and (mana := _MANA_TAIL.search(line)):
            name = cards.resolve(line[:mana.start()])
        if name:
            # A later exact match may be rules or flavour text when OCR missed the title.
            name_exact = line == title
            source = "first-line" if name_exact else "later-line"
            break
    name_direct = name is not None
    if name_direct and not read["sets"]:
        for code in read["set_fragments"]:
            if any(_paper(p) and cards.resolve(p["name"]) == name for number in read["numbers"]
                   if (p := cards.printing(code, number))):
                read["sets"].append(code)
    if name is None:
        name = _numbered_title(read)
        if name is not None:
            source = "partial-title-and-footer"
    if name is None and read["names"]:
        prefix, _, mark = read["names"][0].rpartition(" ")
        if prefix and 1 <= len(mark) <= 2:
            name = cards.resolve(prefix)
            name_direct = name is not None
            if name_direct:
                source = "trimmed-title"
    candidate = next((line for line in read["names"][:NAME_LINES] if sum(ch.isalnum() for ch in line) >= 3), None)
    if name is None and candidate:
        # The name is the card's first line; OCR may misread a letter ("Éowynt Lady of Rohan").
        # The catalog's autocomplete also matches small interior fragments. A
        # fragment such as "tart" is too little to propose "Brazen Upstart".
        observed = cards.fold(candidate)
        for possible in cards.close_names(candidate, limit=3):
            printed_names = cards.fold(possible).split(" // ")
            score = max(difflib.SequenceMatcher(None, observed, face).ratio() for face in printed_names)
            if score >= .75:
                name = possible
                source, similarity = "similar-title", round(score, 4)
                break
    scan_trace.event("title-resolution", outcome=source, name=name, similarity=similarity)
    confirmed, numbered, seen = [], [], set()
    for code in read["sets"]:
        variants = _set_variants(code)
        if len(variants) > 1 and known_set_code(code):
            variants = variants[:1]
        for variant in variants:
            matches_name = False
            for number in read["numbers"]:
                printing = cards.printing(variant, number)
                if not _paper(printing) or cards.printing_card(variant, number) is None:
                    continue
                exact = cards.resolve(printing["name"])
                agrees = name is not None and exact == name
                matches_name |= agrees
                key = (variant, number)
                if key not in seen:
                    seen.add(key)
                    (confirmed if agrees else numbered).append(
                        _proposal(printing, exact, "name and number" if agrees else "number", read))
            if matches_name and variant == code.lower():
                break       # a matching literal code takes precedence over OCR substitutions
    preferred = confirmed
    if name and not confirmed:
        # No set code agreed with the name (or none was read): the name's printings,
        # those with a number read first ("322" alone picks Path of Ancestry's BLC printing).
        others = [p for p in cards.printings(name) if _paper(p) and (p["set"], p["collector_number"]) not in seen]
        # The set and copyright year can narrow the choices even if the number
        # is lost. Neither makes a choice certain, including equal-number reprints.
        codes = {variant for code in read["sets"] for variant in _set_variants(code)}
        others.sort(key=lambda p: (p["set"] not in codes,
                                   bool(read["year"]) and (p.get("released_at") or "")[:4] != read["year"]))
        how = "name and number" if name_exact and not read["sets"] else "name"
        preferred = [_proposal(p, name, how, read) for p in others if p["collector_number"] in read["numbers"]]
        rest = [p for p in others if p["collector_number"] not in read["numbers"]]
        numbered += [_proposal(p, name, "name", read) for p in rest[:MAX_NAME_ONLY]]
    disputed = _disputed_footer(read)
    if not disputed and len(read["sets"]) > 1 and confirmed:
        matched_sets = {p["set"] for p in confirmed}
        kept = [code for code in read["sets"] if code.lower() in matched_sets]
        if len(kept) == 1:
            read["sets"] = kept
    proposals = _list_reprints(preferred + numbered, read, name if name_exact else None)
    if disputed:
        for proposal in proposals:
            if proposal["how"] == "name and number":
                proposal["how"] = "name"
    return {"read": dict(read, name=name, name_exact=name_exact, name_direct=name_direct),
            "proposals": proposals, "message": _message(read, name, proposals)}


def _token_name(read, title):
    """The possible face name and whether it matches the first printed line."""
    for line in read["names"][:NAME_LINES]:
        name = cards.token_face(line)
        if name:
            return name.split(" // ")[0], line == title
    if read["names"]:
        names = {cards.fold(n): n for n in cards.token_face_names()}
        close = difflib.get_close_matches(cards.fold(read["names"][0]), list(names), n=1, cutoff=TOKEN_CUTOFF)
        if close:
            return names[close[0]].split(" // ")[0], False
    return None, False


def token_printed_faces(set_code, number):
    """Ordered physical faces of the token printing, including names shared by both sides."""
    found = cards.token_faces_at(set_code, number)
    if found is None:
        return []
    oracle_id, names = found
    token = cards.token(oracle_id)
    faces = token.get("faces") if token else None
    return [face["name"] for face in faces] if faces else names


def _token_printing(code, number):
    """(printing, face names) of the token printing the set code and number read name: a token card
    prints its main set's code ("BLB"), which Scryfall files under "t" + the code ("tblb")."""
    for candidate in (f"t{code}", code):
        printing = cards.printing(candidate, number)
        if _paper(printing):
            faces = token_printed_faces(candidate, number)
            if faces:
                return printing, faces
    return None, None


def propose_tokens(lines):
    """The token cards the text read off one card may be, best first, from the card index's token,
    emblem and reminder faces (the Tokens page's Scan token cards).

    Each proposal has front (a face name), faces (the printing's face names, or [front] without
    one), set and collector_number ("" when no printing was read), set_name and how: "name and
    number" (the set code and number name a physical printing and the title names its face),
    "number" (a physical printing whose photographed face still needs checking), "name" (only
    the title was read), or "possible name" (a similar name or a name from another line). Nothing about
    the back of the card is proposed: a double-faced printing's faces are only offered. Raises
    FileNotFoundError or RuntimeError without a usable card index."""
    lines = tuple(lines)
    read = read_lines(lines)
    title = next(filter(None, map(_clean, lines)), None)
    name, name_exact = _token_name(read, title)
    folded_name = cards.fold(name) if name else None
    confirmed, numbered, seen = [], [], set()
    for code in read["sets"]:
        for variant in _set_variants(code):
            matched_variant = False
            for number in read["numbers"]:
                printing, faces = _token_printing(variant, number)
                if printing is None or (printing["set"], number) in seen:
                    continue
                set_code = printing["set"]
                seen.add((set_code, number))
                preferred = next((face for face in faces if cards.fold(face) == folded_name), None)
                matches = name_exact and preferred is not None
                matched_variant |= matches
                candidates = [preferred] if matches else sorted(dict.fromkeys(faces), key=lambda face: face != preferred)
                (confirmed if matches else numbered).extend(
                    {"front": front, "faces": list(faces), "set": set_code, "collector_number": number,
                     "set_name": printing.get("set_name") or set_code.upper(),
                     "how": "name and number" if matches else "number"} for front in candidates)
            if matched_variant:
                break
    proposals = confirmed + numbered
    if name and not confirmed:
        proposals.insert(0, {"front": name, "faces": [name], "set": "", "collector_number": "", "set_name": "",
                             "how": "name" if name_exact else "possible name"})
    return {"read": dict(read, name=name), "proposals": proposals, "message": _token_message(read, name, proposals)}


def _token_message(read, name, proposals):
    if not proposals:
        if read["numbers"] or read["sets"]:
            return "The bottom line was read but names no token printing Deck Lab knows: type the token's name instead."
        return "No token name or set code could be read: try a sharper photo, or type the token's name."
    first = proposals[0]
    if first["how"] == "name and number":
        if len(proposals) > 1 and proposals[1]["how"] == "name and number":
            return f"More than one printing matches {first['front']}. Check the set and collector number."
        return f"Read {first['front']}, {first['set'].upper()} {first['collector_number']}."
    if first["how"] == "number":
        return "The set code and number identify a printing. Choose the face in the photo."
    if first["how"] == "possible name":
        return "The token's name is uncertain. Check the face and printing before adding it."
    if len(proposals) > 1:
        return f"Read {name}, but the set code and number name another token: choose which this card is."
    return f"Read {name}; its printing wasn't read, so none is recorded unless you choose one."


def _message(read, name, proposals):
    if not proposals:
        if read["numbers"] or read["sets"]:
            return "The bottom line was read but names no printing Deck Lab knows: type the card's name instead."
        return "No card name or set code could be read: try a sharper photo, or type the card's name."
    if proposals[0]["how"] == "name and number":
        if len(proposals) > 1 and proposals[1]["how"] == "name and number":
            # Reprints often share a number: without the set code read, which one isn't known.
            if any(p["set"] == "plst" and p["how"] == "name and number" for p in proposals):
                return f"Read {name}. The original and The List reprint share a footer. Check the lower-left planeswalker stamp and choose the printing."
            return f"Read {name}, but more than one printing has that number: choose the printing."
        return f"Read {name}, {proposals[0]['set'].upper()} {proposals[0]['collector_number']}."
    if proposals[0]["how"] == "number":
        return "The set code and number name a printing, but the name didn't match: check it's this card."
    return f"Read {name}, but couldn't confirm its printing: choose the printing."


# --- OCR engines -----------------------------------------------------------

def _powershell():
    if sys.platform != "win32":
        return None
    return shutil.which("powershell") or shutil.which("powershell.exe")


def _run(command, env=None, explain=None, *, memory_limit=None, timeout=OCR_TIMEOUT):
    """The engine's stdout as text. explain(stderr) gives the plain reason a failed run names
    (None for none); without it, the last plain stderr line is the reason."""
    if memory_limit is not None and sys.platform.startswith("linux"):
        limiter = shutil.which("prlimit")
        if limiter is None:
            raise OcrUnavailable("Reading photos safely isn't set up on this server.",
                                 detail=TESSERACT_LIMITER_HELP)
        command = [limiter, f"--as={memory_limit}", "--", *command]
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, env=env,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise OcrUnavailable("Reading the photo took too long.") from None
    except OSError as e:
        raise OcrUnavailable(f"The OCR engine couldn't start ({e.strerror or e}).") from None
    if done.returncode != 0:
        stderr = done.stderr.decode("utf-8", "replace")
        if explain is not None:
            reason = explain(stderr)
        else:
            # Only plain lines: PowerShell's CLIXML records (a "#< CLIXML" line, then
            # one "<Objs ...>" line) are never shown.
            error = [line.strip() for line in stderr.splitlines()
                     if line.strip() and not line.lstrip().startswith(("#< CLIXML", "<Objs", "<"))]
            reason = error[-1] if error else None
        reason = (reason or "").rstrip(". ")
        raise OcrUnavailable("The OCR engine couldn't read the photo" + (f": {reason}." if reason else "."))
    return done.stdout.decode("utf-8-sig", "replace")


def windows_ocr(path, *, timeout=OCR_TIMEOUT):
    """The lines Windows' OCR engine reads in the photo at path."""
    shell = _powershell()
    if shell is None:
        raise OcrMissing("Windows' OCR engine is only on Windows.")
    try:
        return scan_windows.worker.read(shell, path, timeout)
    except scan_windows.WorkerError as error:
        raise OcrUnavailable(str(error)) from None


# Tesseract (the tesseract-ocr package): English, sparse text (a card's lines are scattered over
# its art), TSV output so the words' positions rebuild the lines. Tesseract 4 and 5 already try
# each line inverted (white on black, as a card's bottom line is). One thread, so a scan doesn't
# fight Forge's workers for every core.
TESSERACT_ARGS = ("stdout", "-l", "eng", "--psm", "11", "tsv")
# The second pass when the first finds no collector number or set line: uniform blocks of text,
# which reads a card's lines that sparse mode misses (E11-S58's WSL qualification, Tesseract 5.5).
TESSERACT_FALLBACK = ("stdout", "-l", "eng", "--psm", "6", "tsv")
MIN_CONF = 30               # Tesseract's word confidence (0-100) below which a word is art, not text
LINE_GAP = 2                # word heights apart that two pieces of one line may be
_MARKS = "•·★☆*"            # marks kept though they're no letter or digit: a set line's dot or foil star
_TSV_KEYS = ("level", "page_num", "block_num", "par_num", "line_num", "left", "top", "width", "height", "conf", "text")


def _tesseract():
    return shutil.which("tesseract")


def _tesseract_env():
    return dict(os.environ, OMP_THREAD_LIMIT="1")


def _tesseract_error(stderr):
    """The plain reason a failed Tesseract run names, or None: never its own (Leptonica's) words."""
    if "Failed loading language" in stderr or "Error opening data file" in stderr:
        return "Tesseract has no English language data (install tesseract-ocr-eng)"
    if any(word in stderr for word in ("pixRead", "Unknown format", "Unsupported image type", "image file not found")):
        return "it isn't a picture Tesseract can open (JPEG or PNG)"
    return None


def _same_line(a, b):
    """Whether two pieces of text sit on one line: their middles within half a word's height,
    and at most LINE_GAP word heights apart side by side."""
    height = max(a["bottom"] - a["top"], b["bottom"] - b["top"], 1)
    middles = abs((a["top"] + a["bottom"]) - (b["top"] + b["bottom"])) / 2
    gap = max(a["left"], b["left"]) - min(a["right"], b["right"])
    return middles <= height / 2 and gap <= LINE_GAP * height


def _printing_text(words):
    """Whether words ([(left, word)]) read left to right are a set line or collector number."""
    read = read_lines([" ".join(word for _, word in sorted(words, key=lambda w: w[0]))])
    return bool(read["sets"] or read["numbers"])


def _tsv_lines(text, *, min_conf=MIN_CONF, positions=None):
    """The lines in Tesseract's TSV output, in reading order, as Windows' engine gives them.

    Its words (level 5) of confidence MIN_CONF or more, with a letter, digit or one of _MARKS
    (or every such word of a line that reads as a set line or number only with its fainter ones),
    are put in Tesseract's own lines (block, paragraph and line numbers); lines side by side
    are joined again (sparse mode splits "R" from "0227" and "FDN" from "EN"), each line's
    words left to right, and the lines sorted top to bottom, then left to right, so the card's
    name comes first and its bottom line last. Raises OcrUnavailable for output that isn't TSV."""
    rows = text.splitlines()
    header = next((i for i, row in enumerate(rows) if row.split("\t")[:1] == ["level"]), None)
    if header is None:
        if any(row.strip() for row in rows):
            raise OcrUnavailable("The OCR engine couldn't read the photo.")
        return []
    at = {name: i for i, name in enumerate(rows[header].split("\t"))}
    if any(key not in at for key in _TSV_KEYS):
        raise OcrUnavailable("The OCR engine couldn't read the photo.")
    groups = {}
    for row in rows[header + 1:]:
        cells = row.split("\t")
        try:
            if cells[at["level"]] != "5":
                continue
            word = _clean(cells[at["text"]] if at["text"] < len(cells) else "")
            conf = float(cells[at["conf"]])
            left, top, width, height = (int(cells[at[key]]) for key in ("left", "top", "width", "height"))
            key = tuple(int(cells[at[name]]) for name in ("page_num", "block_num", "par_num", "line_num"))
        except (IndexError, ValueError):
            continue
        if not word or not any(ch.isalnum() or ch in _MARKS for ch in word):
            continue
        if positions is not None:
            positions.append((word, left, top, width, height))
        line = groups.setdefault(key, {"page": key[0], "left": left, "top": top, "right": left + width, "bottom": top + height,
                                       "words": [], "faint": []})
        line.update(left=min(line["left"], left), top=min(line["top"], top),
                    right=max(line["right"], left + width), bottom=max(line["bottom"], top + height))
        line["faint"].append((left, word))
        if conf >= min_conf:
            line["words"].append((left, word))
    pieces = []
    for piece in groups.values():
        # Tesseract 5 may give a card's printed set line ("FDN-EN") confidence 0: a line of words
        # under MIN_CONF is kept whole when it reads as a set line or collector number, never as a name.
        if _printing_text(piece["faint"]) and not _printing_text(piece["words"]):
            piece["words"] = piece["faint"]
        if piece["words"]:
            pieces.append(piece)
    lines = []
    for piece in sorted(pieces, key=lambda g: (g["left"], g["top"])):
        line = next((line for line in lines if line["page"] == piece["page"] and _same_line(line, piece)), None)
        if line is None:
            lines.append({**piece, "words": list(piece["words"])})
            continue
        line.update(left=min(line["left"], piece["left"]), top=min(line["top"], piece["top"]),
                    right=max(line["right"], piece["right"]), bottom=max(line["bottom"], piece["bottom"]))
        line["words"] += piece["words"]
    lines.sort(key=lambda line: (line["page"], line["top"], line["left"]))
    return [" ".join(word for _, word in sorted(line["words"], key=lambda w: w[0])) for line in lines]


def tesseract_ocr(path):
    """The lines Tesseract reads in the photo at path, when it's installed: sparse text first,
    then, when that finds no collector number or no set line, uniform blocks, keeping the pass
    that read more of the printing. Prefer the first pass's text on a tie and keep it if the
    second pass fails."""
    exe = _tesseract()
    if exe is None:
        raise OcrMissing("Tesseract isn't installed.")
    lines = _tsv_lines(_run([exe, str(path), *TESSERACT_ARGS], env=_tesseract_env(), explain=_tesseract_error,
                          memory_limit=TESSERACT_MEMORY))
    printing_found = _printing_found(lines)
    if printing_found == 2:
        return lines
    try:
        again = _tsv_lines(_run([exe, str(path), *TESSERACT_FALLBACK], env=_tesseract_env(), explain=_tesseract_error,
                               memory_limit=TESSERACT_MEMORY))
    except OcrUnavailable:
        if not lines:
            raise
        return lines
    return again if not lines or _printing_found(again) > printing_found else lines


def _printing_found(lines):
    """How much of a printing lines read: 1 for a collector number, 1 for a set line."""
    read = read_lines(lines)
    return bool(read["numbers"]) + bool(read["sets"])


ENGINES = {"windows": windows_ocr, "tesseract": tesseract_ocr}


def platform_engines(platform=None):
    """The engines "auto" tries on this platform, in order: Windows' own, then Tesseract on
    Windows; only Tesseract elsewhere."""
    return ("windows", "tesseract") if (platform or sys.platform) == "win32" else ("tesseract",)


def ocr(path, engine="auto"):
    """The lines read in the photo at path, by the engine named or the first one
    that reads text. Return an empty list if an engine ran but read nothing. Raise
    OcrUnavailable if an installed engine failed, or OcrMissing if none was installed."""
    if not Path(path).is_file():
        raise OcrUnavailable(f"No photo at {path}.")
    names = platform_engines() if engine == "auto" else [engine]
    problems = []
    failed = read_empty = False
    for name in names:
        try:
            lines = ENGINES[name](path)
            scan_trace.event("ocr-engine", engine=name, outcome="read" if lines else "empty")
            if lines:
                return lines
            read_empty = True
        except OcrMissing as e:
            scan_trace.event("ocr-engine", engine=name, outcome="missing")
            problems.append(str(e))
        except OcrUnavailable as e:
            scan_trace.event("ocr-engine", engine=name, outcome="failed")
            problems.append(str(e))
            failed = True
    if read_empty:
        return []
    if not failed:
        raise OcrMissing(NOT_SET_UP, detail=" ".join(problems))
    raise OcrUnavailable(" ".join(problems) + " Type the card's name instead.")


# --- Whether this server can scan ------------------------------------------

STATUS_TTL = 60             # seconds engine_status() is kept, so installing Tesseract shows without a restart
LIST_TIMEOUT = 5            # seconds `tesseract --list-langs` may take
_status = {"at": None, "value": None}
_status_lock = threading.Lock()


def _tesseract_languages(exe):
    """The language data Tesseract has (a set of codes), or None when it didn't answer."""
    try:
        done = subprocess.run([exe, "--list-langs"], capture_output=True, timeout=LIST_TIMEOUT,
                              env=_tesseract_env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    # Its list ("List of available languages ..." then a code a line) is on stdout, or stderr before 4.1.
    text = (done.stdout + b"\n" + done.stderr).decode("utf-8", "replace")
    return {line.strip() for line in text.splitlines() if line.strip() and " " not in line.strip()}


def status_detail(reason, platform=None):
    """Fix-it text for engine_status's reason, for the PC's command line and doctor only."""
    windows = (platform or sys.platform) == "win32"
    return {
        "ready": None,
        "missing": ("Windows' OCR engine needs Windows PowerShell, and Tesseract isn't installed." if windows
                    else "Tesseract isn't installed: install the tesseract-ocr package (sudo apt install tesseract-ocr)."),
        "no_language": "Tesseract has no English language data: install the tesseract-ocr-eng package.",
        "no_limiter": TESSERACT_LIMITER_HELP,
        "unusable": "Tesseract is installed but didn't answer: check that tesseract --list-langs runs.",
    }.get(reason, "The OCR engine couldn't be checked.")


def _probe():
    problem = None
    for name in platform_engines():
        if name == "windows":
            if _powershell():
                return {"engine": "windows", "available": True, "reason": "ready"}
            continue
        exe = _tesseract()
        if exe is None:
            continue
        languages = _tesseract_languages(exe)
        if languages is None:
            problem = problem or "unusable"
        elif "eng" not in languages:
            problem = problem or "no_language"
        elif sys.platform.startswith("linux") and shutil.which("prlimit") is None:
            problem = problem or "no_limiter"
        else:
            return {"engine": "tesseract", "available": True, "reason": "ready"}
    return {"engine": None, "available": False, "reason": problem or "missing"}


def engine_status(refresh=False):
    """{engine ("windows", "tesseract" or None), available, reason ("ready", "missing",
    "no_language", "no_limiter" or "unusable"), detail (status_detail's, None when ready)}: whether "auto"
    has an engine to read photos with on this server. Cheap checks only (the PATH, and
    Tesseract's language list once), kept STATUS_TTL seconds; nothing is read or written.
    Only available is ever sent to a page: the rest names the PC's software."""
    now = time.monotonic()
    with _status_lock:
        if not refresh and _status["value"] is not None and now - _status["at"] < STATUS_TTL:
            return dict(_status["value"])
    try:
        value = _probe()
    except Exception:           # noqa: BLE001 - a broken check is "can't scan", never a failed page
        value = {"engine": None, "available": False, "reason": "unusable"}
    value["detail"] = status_detail(value["reason"])
    with _status_lock:
        _status.update(at=now, value=dict(value))
    return value


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m decklab.lib.scan",
                                     description="Propose printings from photos of cards (a spike, E7-S32).")
    parser.add_argument("photos", nargs="*", help="photos of single cards (JPEG or PNG)")
    parser.add_argument("--text", help="a file of lines already read off one card, instead of a photo")
    parser.add_argument("--engine", choices=("auto", *ENGINES), default="auto")
    parser.add_argument("--json", action="store_true", help="print the answers as JSON")
    parser.add_argument("--tokens", action="store_true", help="the photos are of token cards: propose token faces")
    parser.add_argument("--status", action="store_true", help="say whether this PC has an OCR engine (exit 1 if not)")
    args = parser.parse_args(argv)
    if args.status:
        found = engine_status(refresh=True)
        if args.json:
            print(json.dumps(found, indent=1))
        else:
            engine = {"windows": "Windows' own", "tesseract": "Tesseract's"}.get(found["engine"], found["engine"])
            print(f"Photo scanning is set up: {engine} OCR engine reads the photos." if found["available"] else
                  f"Photo scanning isn't set up. {found['detail']}")
        return 0 if found["available"] else 1
    if not args.photos and not args.text:
        parser.error("give a photo or --text FILE")
    jobs = [(args.text, None)] if args.text else [(photo, args.engine) for photo in args.photos]
    answers, status = [], 0
    for source, engine in jobs:
        try:
            lines = (Path(source).read_text(encoding="utf-8-sig").splitlines() if engine is None
                     else ocr(source, engine))
        except (OcrUnavailable, OSError) as e:
            answers.append({"source": source, "error": str(e),
                            **({"detail": e.detail} if getattr(e, "detail", None) else {})})
            status = 1
            continue
        try:
            answers.append(dict((propose_tokens if args.tokens else propose)(lines), source=source, lines=lines))
        except (FileNotFoundError, RuntimeError) as e:      # no card index yet
            print(e, file=sys.stderr)
            return 1
    if args.json:
        print(json.dumps(answers, indent=1, ensure_ascii=False))
        return status
    for answer in answers:
        print(f"{answer['source']}:")
        if "error" in answer:
            print(f"  {answer['error']}")
            if answer.get("detail"):
                print(f"  {answer['detail']}")
            continue
        print(f"  read: {' | '.join(answer['lines']) or '(nothing)'}")
        print(f"  {answer['message']}")
        for p in answer["proposals"]:
            if args.tokens:
                printing = f" ({p['set'].upper()}) {p['collector_number']}" if p["set"] else ""
                print(f"  - {p['front']}{printing}  [{p['how']}]")
                continue
            print(f"  - {p['name']} ({p['set'].upper()}) {p['collector_number']} {p['finish']}"
                  f"{' ' + p['language'] if p['language'] else ''}  [{p['how']}]")
    return status


if __name__ == "__main__":
    sys.exit(main())
