"""Decklist parsing and formatting for Deck Lab Simulator and Forge.

Re-exports the public API of ``decklist.py`` plus ``REPLACE_WAITS`` for atomic file writes.
"""
from . import decklist
from .decklist import (
    _BASIC_KEYS,
    BASIC_LANDS,
    CATEGORY_MAX,
    LINE_RE,
    MAIN_SECTIONS,
    SECTIONS,
    SET_IN_NAME_RE,
    DeckFileError,
    DeckLine,
    DecklistError,
    _section_name,
    card_count,
    categories,
    clean_category,
    clean_sections,
    format_decklist,
    format_line,
    is_basic_land,
    parse_decklist,
    parse_line,
    section_header,
    tag_count,
)

REPLACE_WAITS = (0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.8)

__all__ = [
    "decklist",
    "_BASIC_KEYS",
    "BASIC_LANDS",
    "CATEGORY_MAX",
    "LINE_RE",
    "MAIN_SECTIONS",
    "REPLACE_WAITS",
    "SECTIONS",
    "SET_IN_NAME_RE",
    "DeckFileError",
    "DeckLine",
    "DecklistError",
    "_section_name",
    "card_count",
    "categories",
    "clean_category",
    "clean_sections",
    "format_decklist",
    "format_line",
    "is_basic_land",
    "parse_decklist",
    "parse_line",
    "section_header",
    "tag_count",
]
