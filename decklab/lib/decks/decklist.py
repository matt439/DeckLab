"""Decklists in the Arena/MTGO export format: one "4 Card Name (SET) 123
*F*" line (parse_line, format_line), whole blocks with section headers
(parse_decklist, format_decklist), card counts and basic lands. Also the
DeckFileError and DecklistError every other part of decks raises.

A line may end with the deck builder's own category (E2-S24), Moxfield's
tag form: "1 Sol Ring (CMM) 410 #Ramp". parse_line keeps it as
DeckLine.category and format_line writes it back; it never counts as part
of the card's identity (DeckLine equality ignores it), so every reader of
names, printings and quantities reads the line as if it had none.
"""
import re
from dataclasses import dataclass, field

from decklab.lib.cards import fold

# Decklist sections, in the order they are written.
SECTIONS = ("Commander", "Companion", "Deck", "Sideboard")
EXTENDED_SECTIONS = (*SECTIONS, "Considering")
MAIN_SECTIONS = ("Commander", "Deck")     # what counts towards the deck size

_SECTION_ALIASES = {
    "commander": "Commander",
    "companion": "Companion",
    "deck": "Deck",
    "main": "Deck",
    "mainboard": "Deck",
    "main deck": "Deck",
    "maindeck": "Deck",
    "sideboard": "Sideboard",
    "side": "Sideboard",
    "side board": "Sideboard",
}
_CONSIDERING_ALIASES = {
    "considering": "Considering",
    "maybeboard": "Considering",
    "maybe": "Considering",
    "maybe board": "Considering",
}
_ZONE_TAGS = {"commander": "Commander", "companion": "Companion", "sideboard": "Sideboard"}
_CONSIDERING_TAGS = {"maybeboard": "Considering", "considering": "Considering"}

BASIC_LANDS = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"}
BASIC_LANDS |= {"Snow-Covered " + name for name in BASIC_LANDS}
_BASIC_KEYS = {fold(name) for name in BASIC_LANDS}

# One "4 Card Name (SET) 123 *F*" line. The set, number and finish are optional.
# A set with no number after it must be in capitals, as Arena and MTGO write
# it, so a name ending in a word in brackets stays a name: "1 Hazmat Suit
# (Used)" is that card, not Hazmat Suit from a set called "used". A collector
# number never starts with "(".
LINE_RE = re.compile(
    r"^(\d+)x? +(.+?)"
    r"(?: +\(([A-Za-z0-9]{2,8})\) +([^\s*(]\S*)|"      # (SET) 123, the set in any case
    r" +\(([A-Z0-9]{2,8})\))?"                          # (SET) alone, in capitals
    r"(?: +\*([FfEe])\*)?$")
# A category at the end of a line: " #Ramp", " #Win condition" (Moxfield's
# "#!Ramp" global-tag form is read too, without its "!"). One per line: letters,
# digits, spaces and a little punctuation, at most CATEGORY_MAX characters.
# Moxfield exports a card with several tags as " #Ramp #Mana Rock": the first is
# kept and the rest dropped (tag_count tells a paste so). No Scryfall card name
# has a "#" in it.
CATEGORY_MAX = 30
CATEGORY_TEXT = rf"[^\W_](?:[\w '&/+.-]{{0,{CATEGORY_MAX - 2}}}[^\W_])?"
CATEGORY_RE = re.compile(CATEGORY_TEXT)
TAG_RE = re.compile(r"\s+#")
# A "(SET)" with more text after it inside a parsed name means the rest of the
# line was garbled ("1 Opt (FDN) 512 extra").
SET_IN_NAME_RE = re.compile(r"\([A-Za-z0-9]{2,8}\) +\S")
# Archidekt trailing markers: [Category], [Category]{top}, [Category{top}], ^Tag^, ^Have,#37d67a^.
_ARCHIDEKT_CARET_RE = re.compile(r"(?:\s+\^[^^]+\^)+$")
_ARCHIDEKT_FINISH_RE = re.compile(r"\s+\*([FfEe])\*$")
_ARCHIDEKT_BRACKET_RE = re.compile(r"(?:\s+\[([^\[\]]+)\](?:\{[^{}]*\})?)+$")
_ARCHIDEKT_SINGLE_BRACKET_RE = re.compile(r"\[([^\[\]]+)\](?:\{[^{}]*\})?")
_ARCHIDEKT_BRACE_RE = re.compile(r"\{[^{}]*\}")
_SB_PREFIX_RE = re.compile(r"(?i)^SB:\s*(.+)$")
_ARENA_ABOUT_RE = re.compile(r"(?i)^(?:about|name\s+.+)$")
_COMMENT_PREFIX_RE = re.compile(r"^//+\s*")
_HEADER_COUNT_RE = re.compile(r"\s*\(\d+\)\s*$")
_BLANK_SIDEBOARD_MIN_MAIN = 40
_BLANK_SIDEBOARD_MAX_CARDS = 15


class DeckFileError(ValueError):
    """A deck file or product CSV that can't be read safely."""


class DecklistError(DeckFileError):
    """A decklist block with a line that isn't in the Arena/MTGO format."""


@dataclass
class DeckLine:
    """One decklist line: quantity, exact card name and (optionally) printing."""
    quantity: int
    name: str
    set: str | None = None          # lowercase Scryfall set code
    number: str | None = None       # collector number, as printed ("227", "ELD-97")
    finish: str = "nonfoil"         # nonfoil | foil | etched
    # The deck builder's own category ("Ramp"), or None. Not part of the line's
    # identity: two lines differing only in it compare equal.
    category: str | None = field(default=None, compare=False)


def clean_category(text):
    """A category as a line holds it: spaces squeezed, None for a blank one.
    Raises ValueError for one a line can't hold (see CATEGORY_RE)."""
    if text is None:
        return None
    if not isinstance(text, str):
        raise ValueError("a category must be text")
    text = " ".join(text.split()).lstrip("#")
    if not text:
        return None
    if not CATEGORY_RE.fullmatch(text):
        raise ValueError(f"a category is 1-{CATEGORY_MAX} letters, digits, spaces and - ' & / + . "
                         f"(starting and ending with a letter or digit): {text!r}")
    return text


def categories(sections):
    """{section: [category of each line]}: what DeckLine equality leaves out, so
    two lists are the same as written when they're equal and this is too."""
    return {name: [line.category for line in lines] for name, lines in sections.items()}


def is_basic_land(name):
    """True for the basic lands (Wastes and Snow-Covered ones included)."""
    return name in BASIC_LANDS


def _split_tags(text):
    """(the line before its first " #", [each tag after it]): " #Ramp #!Draw"
    gives ["Ramp", "!Draw"]."""
    m = TAG_RE.search(text)
    if not m:
        return text, []
    return text[:m.start()], [t.strip() for t in TAG_RE.split(text[m.start():])[1:]]


def tag_count(text):
    """How many " #tag"s a line ends with: more than one means parse_line kept
    only the first (Moxfield's several tags on one card)."""
    return len(_split_tags(text.strip())[1])


def _strip_archidekt_brackets(text):
    """Strip trailing Archidekt [Category] / [Category]{top} markers (even before *F*/*E*)."""
    trailing_finish = None
    m_fin = _ARCHIDEKT_FINISH_RE.search(text)
    if m_fin and _ARCHIDEKT_BRACKET_RE.search(text[:m_fin.start()]):
        trailing_finish = m_fin.group(0)
        text = text[:m_fin.start()]
    arch_tags = []
    m_brk = _ARCHIDEKT_BRACKET_RE.search(text)
    if m_brk:
        for group in _ARCHIDEKT_SINGLE_BRACKET_RE.findall(m_brk.group(0)):
            for part in group.split(","):
                cleaned = _ARCHIDEKT_BRACE_RE.sub("", part).strip()
                if cleaned:
                    arch_tags.append(cleaned)
        text = _ARCHIDEKT_CARET_RE.sub("", text[:m_brk.start()])
    if trailing_finish and not _ARCHIDEKT_FINISH_RE.search(text):
        text = text + trailing_finish
    return text, arch_tags


def _first_valid_category(tags, *, skip=()):
    for raw in tags:
        if raw.lower() in skip:
            continue
        try:
            tag = clean_category(raw)
        except ValueError:
            continue
        if tag:
            return tag
    return None


def _parse_line_parts(text):
    """Parse one decklist line, returning (DeckLine, archidekt_tags, had_hash_tag)."""
    stripped = _ARCHIDEKT_CARET_RE.sub("", text.strip())
    stripped, tags = _split_tags(stripped)
    if "#" in stripped:
        raise DecklistError(f"a card line takes its category at its end (\" #Ramp\"): {stripped!r}")
    stripped, arch_tags = _strip_archidekt_brackets(stripped)
    category = None
    if tags:        # the first tag; any after it are dropped (Moxfield's several tags)
        first = tags[0].removeprefix("!")
        if not CATEGORY_RE.fullmatch(first):
            raise DecklistError(f"a category is 1-{CATEGORY_MAX} letters, digits, spaces and - ' & / + . "
                                f"(starting and ending with a letter or digit): {first!r}")
        category = clean_category(first)
    elif arch_tags:
        category = _first_valid_category(arch_tags)
    m = LINE_RE.match(stripped)
    if not m:
        raise DecklistError(f"not a decklist line: {stripped.strip()!r}")
    qty, name, set_code, number, bare_set, finish = m.groups()
    set_code = set_code or bare_set
    if int(qty) < 1:
        raise DecklistError(f"quantity must be at least 1: {stripped.strip()!r}")
    if SET_IN_NAME_RE.search(name):
        raise DecklistError(f"can't tell the card name from the set and number: {stripped.strip()!r}")
    finish = {"f": "foil", "e": "etched"}.get((finish or "").lower(), "nonfoil")
    line = DeckLine(int(qty), name.strip(), set_code.lower() if set_code else None,
                    number, finish, category)
    return line, arch_tags, bool(tags)


def parse_line(text):
    """Parse one '4 Card Name (SET) 123 *F* #Category' line into a DeckLine."""
    return _parse_line_parts(text)[0]


def format_line(line, category=True):
    """The Arena/MTGO text for one DeckLine, with its category at the end
    unless category is False (a physical record such as Assembled, which
    holds cards, not the builder's notes about them).

    Raises ValueError for a line that wouldn't read back the same (a newline
    in the name, a quantity below 1, a number without a set, an unknown
    finish), so bad input from the page can't damage a deck file.
    """
    text = f"{line.quantity} {line.name}"
    if line.set:
        text += f" ({line.set.upper()})"
        if line.number:
            text += f" {line.number}"
    if line.finish == "foil":
        text += " *F*"
    elif line.finish == "etched":
        text += " *E*"
    tag = clean_category(line.category) if category else None
    if category and tag != line.category:
        raise ValueError(f"can't write {line!r} as a decklist line: its category isn't as a line holds it")
    if tag:
        text += f" #{tag}"
    try:
        back = parse_line(text) if "\n" not in text and "\r" not in text else None
    except DecklistError:
        back = None
    expected = DeckLine(line.quantity, line.name, line.set.lower() if line.set else None,
                        line.number or None, line.finish)
    if back != expected or back.category != tag:
        raise ValueError(f"can't write {line!r} as a decklist line")
    return text


def _section_name(text):
    """Canonical strict section name for household product/deck records (SECTIONS only), else None."""
    word = text.strip().rstrip(":").strip().lower()
    for name in SECTIONS:
        if word == name.lower():
            return name
    return None


def _decklist_section_name(text, *, include_considering=False):
    """The canonical section name if a decklist line is a section header, else None."""
    stripped = _COMMENT_PREFIX_RE.sub("", text.strip())
    word = _HEADER_COUNT_RE.sub("", stripped.rstrip(":")).strip().lower()
    word = " ".join(word.split())
    found = _SECTION_ALIASES.get(word)
    if found:
        return found
    if include_considering:
        return _CONSIDERING_ALIASES.get(word)
    return None


def _is_considering_header(text):
    stripped = _COMMENT_PREFIX_RE.sub("", text.strip())
    word = _HEADER_COUNT_RE.sub("", stripped.rstrip(":")).strip().lower()
    return " ".join(word.split()) in _CONSIDERING_ALIASES


def section_header(text, *, include_considering=False):
    """The canonical section name if a decklist line is a section header
    ("Sideboard", "sideboard:", "Mainboard", "// COMMANDER"), else None."""
    return _decklist_section_name(text, include_considering=include_considering)


def _archidekt_zone(arch_tags, include_considering):
    """Return a canonical section name when Archidekt bracket tags name a deck zone."""
    for tag in arch_tags:
        low = tag.lower()
        if low in _ZONE_TAGS:
            return _ZONE_TAGS[low]
        if include_considering and low in _CONSIDERING_TAGS:
            return _CONSIDERING_TAGS[low]
    return None


def _try_trailing_sideboard(raw_lines, start_idx, sections, current, explicit_sideboard, include_considering):
    """Recognise an MTGO/Moxfield blank-line-separated sideboard at EOF when safe:
    no explicit Sideboard yet, >=40 maindeck cards already read, and one small
    trailing block of 1..15 valid card lines."""
    if explicit_sideboard or current not in MAIN_SECTIONS:
        return None
    if card_count(sections) < _BLANK_SIDEBOARD_MIN_MAIN:
        return None
    trailing = []
    ended = False
    for raw in raw_lines[start_idx:]:
        stripped = raw.strip()
        if not stripped:
            ended = True
            continue
        if ended:
            return None
        if _decklist_section_name(stripped, include_considering=include_considering) is not None:
            return None
        if not include_considering and _is_considering_header(stripped):
            return None
        if stripped.startswith("//") or _SB_PREFIX_RE.match(stripped):
            return None
        try:
            line, arch_tags, _ = _parse_line_parts(raw.replace("\t", " "))
        except DecklistError:
            return None
        if not include_considering and any(t.lower() in _CONSIDERING_TAGS for t in arch_tags):
            return None
        zone = _archidekt_zone(arch_tags, include_considering)
        if zone is not None and zone != "Sideboard":
            return None
        trailing.append(line)
    total = sum(line.quantity for line in trailing)
    if not 1 <= total <= _BLANK_SIDEBOARD_MAX_CARDS:
        return None
    return trailing


def parse_decklist(text, *, include_considering=False):
    """Parse a decklist block into {section: [DeckLine, ...]}.

    Sections come back in SECTIONS order (plus "Considering" when
    include_considering=True) and empty ones are dropped. Card lines before
    the first header go in "Deck". Supports Arena/MTGO/Moxfield/Archidekt/
    ManaBox headers, "SB:" prefixes, Archidekt [Category]{top} and ^Tag^
    markers, and blank-line-separated MTGO/Moxfield sideboards (<=15 trailing
    cards after >=40 maindeck cards with no explicit Sideboard header).
    """
    sections = {}
    current = None
    after_blank = False
    started = False
    explicit_sideboard = False
    raw_lines = re.sub(r"\r+\n", "\n", text).replace("\r", "\n").split("\n")
    for idx, raw in enumerate(raw_lines):
        number = idx + 1
        stripped = raw.strip()
        if not stripped:
            after_blank = True
            continue
        name = _decklist_section_name(stripped, include_considering=include_considering)
        if name:
            current = name
            started = True
            if name == "Sideboard":
                explicit_sideboard = True
            sections.setdefault(name, [])
            after_blank = False
            continue
        if stripped.startswith("//"):
            if not include_considering and _is_considering_header(stripped):
                raise DecklistError(f"line {number}: considering/maybeboard section not allowed: {stripped!r}")
            if current is None or (current in ("Commander", "Companion") and after_blank):
                current = "Deck"
            after_blank = False
            continue
        if not started and _ARENA_ABOUT_RE.fullmatch(stripped):
            continue
        sb_match = _SB_PREFIX_RE.match(stripped)
        if sb_match:
            try:
                line, arch_tags, had_hash = _parse_line_parts(sb_match.group(1).replace("\t", " "))
            except DecklistError as e:
                raise DecklistError(f"line {number}: {e}") from None
            if not had_hash and arch_tags:
                line.category = _first_valid_category(arch_tags, skip=(*_ZONE_TAGS, *_CONSIDERING_TAGS))
            sections.setdefault("Sideboard", []).append(line)
            explicit_sideboard = True
            started = True
            after_blank = False
            continue
        if after_blank and current is not None:
            inferred = _try_trailing_sideboard(raw_lines, idx, sections, current,
                                               explicit_sideboard, include_considering)
            if inferred is not None:
                sections.setdefault("Sideboard", []).extend(inferred)
                break
            raise DecklistError(f"line {number}: card after a blank line with no "
                                f"section header: {stripped!r}")
        try:
            line, arch_tags, had_hash = _parse_line_parts(raw.replace("\t", " "))
        except DecklistError as e:
            raise DecklistError(f"line {number}: {e}") from None
        zone = _archidekt_zone(arch_tags, include_considering)
        if not include_considering and any(t.lower() in _CONSIDERING_TAGS for t in arch_tags):
            raise DecklistError(f"line {number}: considering/maybeboard card not allowed: {stripped!r}")
        if zone:
            if not had_hash:
                line.category = _first_valid_category(arch_tags, skip=(*_ZONE_TAGS, *_CONSIDERING_TAGS))
            if zone == "Sideboard":
                explicit_sideboard = True
            target = zone
        else:
            current = current or "Deck"
            target = current
        sections.setdefault(target, []).append(line)
        started = True
        after_blank = False
    order = EXTENDED_SECTIONS if include_considering else SECTIONS
    return {name: sections[name] for name in order if sections.get(name)}


def format_decklist(sections, newline="\n"):
    """The text of a decklist block (ends with a newline; '' when empty).

    Sections are written in SECTIONS order with one blank line between them;
    empty sections are left out. This is the exact inverse of parse_decklist
    for every block in the repo's deck files.
    """
    unknown = set(sections) - set(SECTIONS)
    if unknown:
        raise ValueError(f"unknown decklist sections {sorted(unknown)}; use {SECTIONS}")
    blocks = []
    for name in SECTIONS:
        lines = sections.get(name) or []
        if lines:
            blocks.append(newline.join([name] + [format_line(l) for l in lines]))
    return (newline * 2).join(blocks) + newline if blocks else ""


def card_count(sections, names=MAIN_SECTIONS):
    """Number of cards in the given sections (by default Commander + Deck)."""
    return sum(l.quantity for name in names for l in sections.get(name, []))


def clean_sections(sections):
    """A decklist in SECTIONS order without empty sections, as parse_decklist
    reads it back (so two lists compare equal when the file would too)."""
    unknown = set(sections) - set(SECTIONS)
    if unknown:
        raise ValueError(f"unknown decklist sections {sorted(unknown)}; use {SECTIONS}")
    return {name: list(sections[name]) for name in SECTIONS if sections.get(name)}
