"""Collector-row cleanup, fraction assembly, and line parsing for card OCR.

Split out of decklab.lib.scan.eval.ocr (which re-exports every symbol here).
"""
import re
import unicodedata

from decklab.lib import cards
from .ocr import (
    LANGUAGES, _BARE_NUMBER, _COPYRIGHT, _DIGIT_FOR,
    _FRACTION_ROW, _INTERLEAVED_FOOTER, _LANGUAGE_START, _NUMBER_FIRST,
    _OLD_FRACTION, _PARTIAL_SET, _PRINT_YEAR, _RARITY_FIRST, _RARITY_MARKS,
    _SET_FRAGMENT, _SET_LINE, _SET_WITH_BROKEN_LANGUAGE, _SHORT_JOINED_NUMBER,
    _SPLIT_CODE, _STARS,
)

def _clean(line):
    return " ".join(unicodedata.normalize("NFKC", str(line)).split())


def _number(token):
    """A collector number as Scryfall writes it: confusions fixed, leading zeros dropped."""
    raw = str(token)
    stripped = raw.rstrip("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
    suffix = raw[len(stripped):].lower()
    if stripped:
        fixed = stripped.translate(_DIGIT_FOR).lower()
    else:
        translated = raw.translate(_DIGIT_FOR).lower()
        fixed = translated.rstrip("abcdefghijklmnopqrstuvwxyz")
        suffix = translated[len(fixed):]
    if not fixed.isdigit():
        return None
    # A split OCR word such as "OF" in "R OF 23" would otherwise invent 0f
    # and dispute the collector number read from the original exposure.
    if suffix and len(fixed) == 1 and not token[0].isdigit():
        return None
    return (fixed.lstrip("0") or "0") + suffix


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
            if _BARE_NUMBER.fullmatch(first) and not _PRINT_YEAR.fullmatch(first):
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


