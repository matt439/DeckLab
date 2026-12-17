"""Deck lists and Markdown deck files for Deck Lab Simulator and Forge.

Provides decklist parsing/formatting (decklist.py), Markdown deck-file parsing
(deckfile.py), header/table editing (edit.py), lossless rendering (render.py),
and metadata helpers (cover, printings, tokencards, opponents, considering, trial).
"""
import hashlib
import re
import unicodedata
from pathlib import Path

from decklab.lib.config import MAGIC

from . import cover, deckfile, decklist, edit, printings, render, tokencards, trial
from .cover import (COVER_FIELD, COVER_SECTIONS, auto_cover_line, cover_field, format_cover, parse_cover, set_cover)
from .tokencards import (TOKEN_CARDS_FIELD, TokenCardLine, format_token_cards, has_token_cards,
                         parse_token_cards, set_token_cards, token_cards)
from .printings import (PRINTINGS_FIELD, PrintingLine, format_printings, has_printings, parse_printings,
                        set_printings)
from .opponents import USUAL_OPPONENTS_FIELD, parse_usual_opponents, set_usual_opponents
from .considering import format_considering, parse_considering
from .trial import parse_trial, remove_trial, trial_of
from .deckfile import (
    _ABOUT, _AMOUNT_AFTER_RE, _AMOUNT_BEFORE_RE, _CONTEXT_START_RE, _CUR, _NUM, _ONE, _QUOTE_CUT_RE,
    BUILT_VERSIONS, COUNT_RE, DATE_RE, FIELD_RE, FORMATS, HEADING_RE, HOLDER_STATUSES, KINDS, MARKER, MARKER_RE,
    OWNED_FIELDS, PLAYERS, PRICE_NOTE, PRICE_STAMP, PRICE_STAMP_RE, RATE_CONTEXT_RE, RATE_FORMS,
    RATE_NEAR, STATUSES, TABLE_COLUMNS, TABLE_HEADER, TABLE_RULE, TOTAL_RE, DeckFile, HeaderField,
    PRICE_STAMP_TEMPLATE, PriceStamp, TableRow, TotalRow, _count, _find_block, _headings, _leading_word, _Line,
    _lines, _one_line, _paragraphs, _parse_row, _rate_in, _section_end, _unbold, _without_stamp, frees_kit,
    parse_deck, price_note, price_stamp_words, read_deck_file as _read_file, stamp_from, table_columns, table_header)
from .decklist import (
    _BASIC_KEYS, BASIC_LANDS, CATEGORY_MAX, LINE_RE, MAIN_SECTIONS, SECTIONS, SET_IN_NAME_RE, DeckFileError,
    DeckLine, DecklistError, _section_name, card_count, categories, clean_category, clean_sections,
    format_decklist, format_line, is_basic_land, parse_decklist, parse_line, section_header, tag_count)
from .edit import (
    BRACKET_NUMBERS, EDIT_FIELDS, LABEL_RE, _card_key, _check_rows_match_target, _merge_notes,
    _owned_key, _set_leading_word, _split_notes, apply_edit, clean_label, format_aud,
    mark_decklist_changed, set_built_version, set_deck_box, set_field, set_player, set_sleeves, set_status,
    set_table, set_target_bracket, sort_table_rows, table_changes)
from .render import (
    _block_text, _cell, _header_line, _lead, _marker_text, _plain, _price_text, _read_rows,
    _read_stamp, _render_header, _row, _with_endings, format_field, format_table_row,
    format_total_row, new_deck_text, other_rate, render_deck_file)

HOME = "home"
DECKS_DIR = MAGIC / "decks"
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RESERVED_SLUGS = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(10)}
MAX_SLUG = 60
REPLACE_WAITS = (0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.8)
NO_DECKLIST = ("no fenced decklist block under a '## Decklist' heading, so its Planned list "
               "can't be read")
BEGINNER_BOX = "fdn-beginner-box"


class DeckNotFound(LookupError):
    """No deck with that id, or no such version of it."""


def _slug_problem(slug):
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        return f"bad deck slug {slug!r}: use lowercase letters, digits and single hyphens"
    if slug in RESERVED_SLUGS:
        return f"bad deck slug {slug!r}: it's a Windows device name, which can't be a file name"
    return None


def valid_slug(slug):
    return _slug_problem(slug) is None


_ASCII_LETTERS = str.maketrans({"æ": "ae", "Æ": "Ae", "œ": "oe", "Œ": "Oe", "ø": "o", "Ø": "O",
                                "ß": "ss", "ð": "d", "Ð": "D", "þ": "th", "Þ": "Th", "ł": "l", "Ł": "L"})
_APOSTROPHES = str.maketrans(dict.fromkeys("'’‘ʼ`´"))


def clean_title(text):
    text = "".join(ch for ch in str(text) if unicodedata.category(ch) != "Cf")
    return " ".join(text.split())


def title_slug(title):
    text = str(title).translate(_ASCII_LETTERS).translate(_APOSTROPHES)
    text = unicodedata.normalize("NFKD", text).translate(_APOSTROPHES)
    text = "".join(ch for ch in text if not unicodedata.combining(ch) and unicodedata.category(ch) != "Cf")
    text = "".join(ch if ch.isascii() and ch.isalnum() else "-" for ch in text.lower())
    slug = re.sub(r"-+", "-", text).strip("-")
    return slug[:MAX_SLUG].rstrip("-")


def _slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def deck_dir(kind, space=HOME):
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")
    return DECKS_DIR / kind


def deck_path(kind, slug, space=HOME):
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")
    problem = _slug_problem(slug)
    if problem:
        raise ValueError(problem)
    return deck_dir(kind, space) / f"{slug}.md"


def split_id(deck_id):
    parts = (deck_id or "").split("/")
    if len(parts) == 2 and parts[0] in KINDS and parts[1]:
        return HOME, parts[0], parts[1]
    if len(parts) == 3 and parts[0] and parts[1] in KINDS and parts[2]:
        return parts[0], parts[1], parts[2]
    raise ValueError(f"{deck_id!r} isn't a deck file's id")


def path_for_id(deck_id):
    space, kind, slug = split_id(deck_id)
    return deck_path(kind, slug, space)


def deck_id_of(path):
    path = Path(path)
    if path.parent.name not in KINDS:
        return None
    return f"{path.parent.name}/{path.stem}"


def read_deck_file(path, kind=None, space=None):
    return _read_file(path, kind=kind, space=space or HOME)


def text_sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def deck_files(space=None):
    return []


def list_decks(only_space=None):
    return []


def beginner_box_pairings():
    return []


def find_deck_file(kind, slug, space=HOME):
    path = deck_path(kind, slug, space)
    return path if path.is_file() else None


def find_deck_id(deck_id):
    try:
        space, kind, slug = split_id(deck_id)
    except ValueError:
        return None
    return find_deck_file(kind, slug, space)


def load_deck(deck_id, version="target"):
    raise DeckNotFound(f"no deck {deck_id!r}")


def _pairing_halves(deck_id):
    return sorted(deck_id.split("/", 1)[1].split("+"))


def find_summary(deck_id):
    return None


def engine_kind(summary):
    return "commander" if summary["kind"] == "commander" else "constructed"
