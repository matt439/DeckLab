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

    python -m decklab.lib.scan.eval.ocr PHOTO [PHOTO ...] [--json] [--engine auto|windows|tesseract]
    python -m decklab.lib.scan.eval.ocr --text FILE      # lines already read, one per line
    python -m decklab.lib.scan.eval.ocr PHOTO --tokens   # a token card: propose token, emblem and reminder faces
    python -m decklab.lib.scan.eval.ocr --status [--json] # whether this PC has an engine (exit 1 if not)
"""
import difflib
import re
import unicodedata

from decklab.lib import cards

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
        from .. import set_model
        registry = set_model.catalogue()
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
    from .. import set_model
    registry = set_model.catalogue()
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
    from .. import set_model
    registry = set_model.catalogue()
    if not registry:
        return proposals
    literal, number = read["sets"][0].lower(), read["numbers"][0].lower()
    seen = {(p["set"], p["collector_number"]): p for p in proposals}
    for p in proposals:
        # A literal catalogue ID with no evidence of that printed footer is
        # useful for manual review. It cannot by itself authenticate a printing.
        key = p["set"], p["collector_number"]
        if set_model.printed_identity(key)[0] == literal and literal in registry:
            words, _ = set_model.footer_identity(key, registry)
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
            words, printed_number = set_model.footer_identity(key, registry)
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
    from . import collector_line_match
    normalized = [collector_line_match.normalize_footer_line(raw, codes) for raw in lines]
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
    from .. import set_model
    printings = [p for code, number in cards.named_printing_keys(name) if _paper(p := cards.printing(code, number))]
    registry = set_model.catalogue()
    identities = {key: set_model.footer_identity(key, registry)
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
    for line in read["names"][:NAME_LINES]:     # lower down, "Vigilance" is a keyword, not the card
        name = cards.resolve(line)
        if not name and (mana := _MANA_TAIL.search(line)):
            name = cards.resolve(line[:mana.start()])
        if name:
            # A later exact match may be rules or flavour text when OCR missed the title.
            name_exact = line == title
            break
    name_direct = name is not None
    if name_direct and not read["sets"]:
        for code in read["set_fragments"]:
            if any(_paper(p) and cards.resolve(p["name"]) == name for number in read["numbers"]
                   if (p := cards.printing(code, number))):
                read["sets"].append(code)
    if name is None:
        name = _numbered_title(read)
    if name is None and read["names"]:
        prefix, _, mark = read["names"][0].rpartition(" ")
        if prefix and 1 <= len(mark) <= 2:
            name = cards.resolve(prefix)
            name_direct = name is not None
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
                break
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

# OCR engine runners, host readiness probe, and CLI live in ocr_engines.py;
# keep them exported here so existing callers and test patches use one binding.
from .ocr_engines import (  # noqa: E402, F401
    ENGINES,
    LINE_GAP,
    LIST_TIMEOUT,
    MIN_CONF,
    STATUS_TTL,
    TESSERACT_ARGS,
    TESSERACT_FALLBACK,
    _powershell,
    _printing_found,
    _printing_text,
    _probe,
    _run,
    _same_line,
    _status,
    _status_lock,
    _tesseract,
    _tesseract_env,
    _tesseract_error,
    _tesseract_languages,
    _tsv_lines,
    engine_status,
    main,
    ocr,
    platform_engines,
    status_detail,
    tesseract_ocr,
    windows_ocr,
)


if __name__ == "__main__":
    raise SystemExit(main())
