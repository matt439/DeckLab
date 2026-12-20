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


from .ocr_lines import (  # noqa: E402, F401
    _clean,
    _number,
    _footer_lines,
    fraction_rows,
    _collector_prefix,
    _unlocated_short_number,
    read_lines,
)
from .ocr_tokens import (  # noqa: E402, F401
    _token_name,
    token_printed_faces,
    _token_printing,
    propose_tokens,
    _token_message,
    _message,
)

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
