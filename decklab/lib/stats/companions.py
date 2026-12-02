"""Constructed Commander companion checks (CR 103.2b, 702.139 and 903.11).

The conditions are from Wizards' Ikoria release notes. Evaluate cards as they
exist in the starting deck, before putting the commander in the command zone.
"""
import math
import re

from .cardtext import subtypes, type_words
from .constants import (ABILITY_WORD_RE, BANNED_AS_COMPANION, CARD_TYPES, COMMANDER_SIZE, LAND_TYPES,
                        OFF_BATTLEFIELD_CREATURE_RE, REMINDER_RE, SYMBOL_RE)

_CARD_TYPES = frozenset((*CARD_TYPES, "kindred", "conspiracy", "dungeon", "phenomenon", "plane", "scheme", "vanguard"))
_PERMANENT_TYPES = frozenset(("artifact", "battle", "creature", "enchantment", "land", "planeswalker"))
_KAHEERA_TYPES = frozenset(("beast", "cat", "dinosaur", "elemental", "nightmare"))
# CR 702: each of these keyword families has an activated ability. Check the
# applicable face's text as the index's keyword list can include both faces.
_ACTIVATED_KEYWORD = re.compile(
    r"^(?:(?:equip(?: [\w-]+)?|(?:[\w'-]+ )?[\w'-]*cycling|(?:commander )?ninjutsu|transmute|aura swap|fortify|"
    r"transfigure|reinforce|unearth|level up|scavenge|outlast|crew|embalm|eternalize|encore|reconfigure|"
    r"craft with .+?|saddle) (?:\{|\d)|station$|forecast\s*[—–-])", re.IGNORECASE)
_ACTIVATED_KEYWORDS = frozenset(("aura swap", "craft", "crew", "cycling", "embalm", "encore", "equip", "eternalize",
                                 "forecast", "fortify", "level up", "ninjutsu", "outlast", "reconfigure", "reinforce",
                                 "saddle", "scavenge", "station", "transfigure", "transmute", "unearth"))
_ACTIVATION_COST = re.compile(
    r"^(?:\{|(?:\[?[+−-]\d+\]?|\[?0\]?)(?:$|[, ])|(?:pay|sacrifice|exile|tap|untap|discard|remove|"
    r"put|reveal|return|shuffle|mill|skip)\b)", re.IGNORECASE)
_QUOTED_TEXT = re.compile(r'"[^"]*"|“[^”]*”')


def _characteristic(card, key):
    faces = card.get("faces")
    if faces and card.get("layout") != "split":
        return faces[0].get(key)
    return card.get(key)


def _types(card):
    line = _characteristic(card, "type_line")
    if not isinstance(line, str) or not line:
        return None
    words = {word.casefold() for word in type_words(line)}
    if "tribal" in words:
        words.add("kindred")
    text = _characteristic(card, "oracle_text")
    if isinstance(text, str) and OFF_BATTLEFIELD_CREATURE_RE.search(text.casefold()):
        words.add("creature")
    return words & _CARD_TYPES or None


def _mana_value(card):
    value = card.get("cmc")
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def _matches_mana(card, matches, *, only=None, except_land=False):
    if only is not None or except_land:
        kinds = _types(card)
        if kinds is None:
            return None
        if (only is not None and not kinds & only) or (except_land and "land" in kinds):
            return True
    value = _mana_value(card)
    return matches(value) if value is not None else None


def _distinct_symbols(card):
    cost = _characteristic(card, "mana_cost")
    if not isinstance(cost, str) or SYMBOL_RE.sub("", cost).replace("/", "").strip():
        return None
    symbols = SYMBOL_RE.findall(cost.upper())
    return len(symbols) == len(set(symbols))


def _kaheera(card):
    kinds = _types(card)
    if kinds is None or "creature" not in kinds:
        return None if kinds is None else True
    text = _characteristic(card, "oracle_text")
    if not isinstance(text, str):
        return None
    clean = REMINDER_RE.sub("", text).casefold()
    abilities = [line.strip().rstrip(".").strip() for line in clean.splitlines()]
    if any({"changeling"} & set(line.split(", ")) for line in abilities):
        return True
    names = (card.get("name", "").casefold(), "this card")
    if any(f"{name} is every creature type" in abilities for name in names):
        return True
    line = _characteristic(card, "type_line")
    special = OFF_BATTLEFIELD_CREATURE_RE.search(clean)
    if special and "insect creature" not in special[0]:
        return None    # The type granted by the characteristic-defining ability is not modeled.
    return any(value.casefold() in _KAHEERA_TYPES for value in subtypes(line))


def _has_activated_ability(card):
    kinds = _types(card)
    if kinds is None or not kinds & _PERMANENT_TYPES:
        return None if kinds is None else True
    line = _characteristic(card, "type_line")
    if "land" in kinds and any(value.casefold() in LAND_TYPES for value in subtypes(line)):
        return True    # A basic land type supplies a mana ability (CR 305.6).
    if not card.get("faces") and any(isinstance(keyword, str) and keyword.casefold() in _ACTIVATED_KEYWORDS
                                     for keyword in card.get("keywords") or ()):
        return True
    text = _characteristic(card, "oracle_text")
    if not isinstance(text, str):
        return None
    clean = _QUOTED_TEXT.sub("", REMINDER_RE.sub("", text))
    unclear = False
    for paragraph in clean.splitlines():
        ability = ABILITY_WORD_RE.sub("", paragraph.strip())
        if _ACTIVATED_KEYWORD.match(ability):
            return True
        cost, colon, _ = ability.partition(":")
        if colon:
            if _ACTIVATION_COST.match(cost.strip()):
                return True
            unclear = True
    return None if unclear else False


def _names(values):
    return list(dict.fromkeys(values))


def _rows(entries, predicate):
    rejected, unchecked = [], []
    for entry in entries:
        result = predicate(entry.card)
        if result is False:
            rejected.append(entry.name)
        elif result is None:
            unchecked.append(entry.name)
    return _names(rejected), _names(unchecked)


def _umori(entries):
    shared, witnesses, unchecked = None, [], []
    for entry in entries:
        kinds = _types(entry.card)
        if kinds is None:
            unchecked.append(entry.name)
        elif "land" not in kinds:
            next_shared = kinds if shared is None else shared & kinds
            if next_shared != shared:
                witnesses.append(entry.name)
            shared = next_shared
            if not shared:
                return _names(witnesses), []
    return [], _names(unchecked)


_CONDITIONS = {
    "Gyruda, Doom of Depths": ("requires cards with even mana values",
                                lambda card: _matches_mana(card, lambda value: value % 2 == 0)),
    "Jegantha, the Wellspring": ("requires each card's mana symbols to be distinct", _distinct_symbols),
    "Kaheera, the Orphanguard": ("requires each creature to be a Cat, Elemental, Nightmare, Dinosaur or Beast", _kaheera),
    "Keruga, the Macrosage": ("requires nonland cards to have mana value 3 or more",
                             lambda card: _matches_mana(card, lambda value: value >= 3, except_land=True)),
    "Lurrus of the Dream-Den": ("requires permanent cards to have mana value 2 or less",
                                lambda card: _matches_mana(card, lambda value: value <= 2, only=_PERMANENT_TYPES)),
    "Obosh, the Preypiercer": ("requires nonland cards to have odd mana values",
                               lambda card: _matches_mana(card, lambda value: value % 2 == 1, except_land=True)),
    "Zirda, the Dawnwaker": ("requires each permanent to have an activated ability", _has_activated_ability),
}


def companion_rules(companions, in_deck, unresolved, *, minimum_size=COMMANDER_SIZE):
    """Return confirmed problems and limitations as (message, card names) pairs."""
    unknown = [name for section, name in unresolved if section == "Companion"]
    count = sum(entry.qty for entry in companions) + sum(unresolved["Companion", name] for name in unknown)
    if count > 1:
        return [(f"{count} companions are listed. Choose at most one companion.",
                 _names([entry.name for entry in companions] + unknown))], []
    if unknown:
        return [], [("The companion's card data is unavailable.", unknown)]
    if not companions:
        return [], []
    companion = companions[0]
    name = companion.name
    if name in BANNED_AS_COMPANION:
        return [], []    # The format ban already explains why this card cannot be chosen.

    unknown_start = [name for section, name in unresolved if section in ("Commander", "Deck")]
    if name == "Yorion, Sky Nomad":
        required = minimum_size + 20
        size = sum(entry.qty for entry in in_deck) + sum(qty for (section, _), qty in unresolved.items()
                                                         if section in ("Commander", "Deck"))
        problems = [(f"{name} requires at least {required} cards in the starting deck as a companion. This deck has {size}.",
                     [name])] if size < required else []
        return problems, []
    if name == "Umori, the Collector":
        requirement = "requires every nonland card to share a card type"
        rejected, unchecked = _umori(in_deck)
    elif name in _CONDITIONS:
        requirement, predicate = _CONDITIONS[name]
        rejected, unchecked = _rows(in_deck, predicate)
    else:
        text = _characteristic(companion.card, "oracle_text")
        if (not isinstance(text, str) or re.search(r"^Companion\s*[—–-]", text, re.MULTILINE | re.IGNORECASE)
                or "Companion" in (companion.card.get("keywords") or ())):
            return [], [(f"Deck Lab couldn't verify {name}'s companion requirement.", [name])]
        return [(f"{name} does not have a companion ability.", [name])], []

    if rejected:
        return [(f"As companion, {name} {requirement} in the starting deck. Check {', '.join(rejected)}.",
                 [name, *rejected])], []
    unchecked = _names(unchecked + unknown_start)
    if unchecked:
        return [], [(f"Deck Lab couldn't verify {name}'s companion requirement for {', '.join(unchecked)}.",
                     [name, *unchecked])]
    return [], []
