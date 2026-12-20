"""Deck stats worked out straight from a decklist: curve, land count, coloured
sources, card types/roles/tribes/keywords, and Commander rules and bracket.

From code:

    from decklab.lib import decks, stats
    sections = decks.parse_decklist(text)
    result = stats.deck_stats(sections, "commander")
    stats.headline(result)
    stats.deck_rules(sections, "constructed")

See decklab/lib/stats/analyze.py for the full methodology and result schema.

Package layout (re-exported here except commander.TAG_FILE, COMBO_FILE, and
OFFICIAL_FILE, which callers patch on decklab.lib.stats.commander directly):
    analyze.py      deck_stats, deck_rules, and headline
    constants.py    cited figures, KINDS, and card-text patterns
    cardtext.py     card parsing and mana/land ability helpers
    deckparts.py    decklist resolution, curve, lands, types, roles, tribes
    colourcheck.py  Karsten coloured-source checks
    role_targets.py Command Zone template Commander role targets
    answers.py      what a Commander deck's interaction can hit
    commander.py    Commander checks and bracket, TAG_FILE, COMBO_FILE, OFFICIAL_FILE
    formats.py      format rules and legality checks
"""
# Re-export every name the package offered before Milestone 7 split it up,
# except commander.TAG_FILE, COMBO_FILE, and OFFICIAL_FILE (tests patch them
# on decklab.lib.stats.commander; copies here would miss).
from .analyze import deck_rules, deck_stats, headline
from .constants import (
    KINDS, SOURCES, COMBO_LIST_UNREAD, CONSTRUCTED_SIZES, COMMANDER_SIZE, COMMANDER_LIBRARY, LAND_INTERCEPT,
    LAND_PER_AMV, LAND_PER_COMPANION, LAND_PER_CHEAP, COMMANDER_LAND_INTERCEPT,
    COMMANDER_LAND_PER_AMV, LAND_FORMULAS, MDFC_LAND_WEIGHTS, LAND_BAND_MIN, COMMANDER_LAND_FLOOR,
    LAND_RULES_OF_THUMB, CHEAP_MAX_MV, CHEAP_DRAW_WORDS, CHEAP_DRAW_NOT, CHEAP_DRAW_CREATURE_WORDS,
    CHEAP_LOOK_WORDS, CHEAP_LOOK_NOT, CHEAP_RAMP_NOT, CHEAP_RAMP_CREATURE_NOT, CHEAP_RAMP_AURA,
    CHEAP_RAMP_CHEAT, COLOUR_SOURCES_NEEDED, COLOUR_SOURCES_COMPUTED, COLOUR_TABLES,
    COLOUR_ASSUMED_LANDS, COLOUR_LAND_TOLERANCE, COLOUR_MAX_TURN, COLOUR_X_VALUE, GOLD_EXTRA,
    LAND_SOURCE, MDFC_SOURCE_WEIGHTS, MULTICOLOUR_FETCH_WEIGHT, DORK_WEIGHT, DORK_FIRST_TURN,
    ROCK_WEIGHT, ROCK_FIRST_TURN, RAMP2_WEIGHT, RAMP2_FIRST_TURN, RAMP3_WEIGHT, RAMP3_FIRST_TURN,
    CANTRIP_MAX_MV, CANTRIP_MAX_COUNTED, CANTRIP_ROUNDING, SPECIAL_SOURCE_WEIGHTS,
    COLOUR_SOURCE_RULES, DECK_COPIES_RE, PARTNER_WITH_RE, PARTNER_TEXT_RE,
    OFF_BATTLEFIELD_CREATURE_RE, NUMBER_WORDS, BANNED_AS_COMPANION, BRACKETS,
    CLASH_MAX_GAME_CHANGERS, UPGRADED_MAX_GAME_CHANGERS, CLASH_MAX_FAST_MANA,
    HIGH_POWER_MAX_GAME_CHANGERS, HIGH_POWER_MAX_FAST_MANA, LOW_BRACKET_MAX_EXTRA_TURNS,
    FAST_MANA_CATEGORY, GAME_CHANGER_CATEGORIES, GAME_CHANGER_CATEGORY_LABELS,
    FAST_MANA_GAME_CHANGERS, BRACKET_LABELS, MASS_LAND_DENIAL_TAG, EXTRA_TURN_TAG,
    BRACKET_NOT_AUTOMATIC, COLOURS, MANA_COLOURS, COLOUR_NAMES, CARD_TYPES, LAND_TYPES,
    TRIBAL_TYPES, MULTIWORD_SUBTYPES, CAST_EVERY_FACE, SYMBOL_RE, REMINDER_RE, TAP_ADD_RE,
    MANA_COST_PART_RE, ABILITY_WORD_RE, SEARCH_RE, ENTERS_TAPPED_RE, UNTAPPED_OPTION_RE,
    MULTIPLAYER_UNTAPPED_RE, CYCLING_RE, LAND_KINDS)
from .cardtext import (
    Entry, _r, card_list, type_words, subtypes, is_land, is_creature, _faces, front_text, land_face,
    cast_faces, _spell_text, _has_x, untapped_on_turn_one, _parse_cost, _cycles_for_one,
    _cheap_kind, mana_abilities, mana_ability, mana_kind, land_search, search_cost,
    _searchable_colours, colour_label, colour_words, _colour_name)
from .deckparts import (
    resolve_entries, _guidance, _average_mv, _curve, _lands, _land_verdict, _types, _roles, _tribes,
    _keywords)
from .colourcheck import (
    _Source, _requirements, _checks, _needed, _cost_key, _Sources, _colour_groups, _hardest_first,
    _colour_check)
from .role_targets import SOURCE_ID as ROLE_TARGETS_SOURCE_ID, role_targets as _role_targets
from . import commander as _commander_module
from .answers import answers as _answers
from .commander import (
    min_bracket, _copies_allowed, is_basic, _can_be_commander, _is_background, _is_doctor,
    _partner_abilities, _pairing, _partners, _abilities_in_words, _commander_checks)
from .formats import (
    CONSTRUCTED_MAX_COPIES, CONSTRUCTED_MIN_SIZE, SUPPORTED_FORMATS,
    _constructed_limit, _constructed_problems, format_rules)
