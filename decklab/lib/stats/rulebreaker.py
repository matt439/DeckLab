"""Known Commander Rulebreaker permissions (CR 903.5e).

Mystery Booster Commander Edition introduced these eight commanders. See
https://magic.wizards.com/en/news/feature/mystery-booster-commander-edition-release-notes
and https://magic.wizards.com/en/news/announcements/update-to-tolabow-loch-rascals-rules-text.
"""
import re

from .cardtext import front_text, subtypes, type_words
from .constants import REMINDER_RE


_LARGE_CREATURE = "Maular, the Next Evolution"
_ARTIFACTS = "The Everforger"
_LANDS = "Grizzlegom, Hurloon Hero"
_ONE_COLOUR = "Tolabow, Loch Rascal"
_NO_MAXIMUM = "Whtz, the Bibliophile"
_REQUIRED_SUBTYPES = {
    "Seluma, Light of Aysen": "Angel",
    "The Unluckiest Planeswalker": "Aura",
    "Valko Indorian": "Phyrexian",
}
_KNOWN = {*_REQUIRED_SUBTYPES, _ARTIFACTS, _LARGE_CREATURE, _LANDS, _ONE_COLOUR, _NO_MAXIMUM}
_RULEBREAKER = re.compile(r"^Rulebreaker\s*[—–-]", re.MULTILINE | re.IGNORECASE)


def _card_parts(card):
    """Characteristics in the library: both halves of a split card, front otherwise."""
    parts = card["type_line"].split(" // ")
    return parts if card["layout"] == "split" else parts[:1]


def _all_creature_types(card):
    text = REMINDER_RE.sub("", front_text(card))
    if f"{card['name']} is every creature type." in text.splitlines():
        return True
    return any(word.strip().casefold() == "changeling" for line in text.splitlines() for word in line.split(","))


def _allows(card, rules):
    parts = _card_parts(card)
    types = type_words(" // ".join(parts))
    subs = {name for part in parts for name in subtypes(part)}
    if "Land" in types and (_LANDS in rules or "Basic" in types and rules - {_NO_MAXIMUM}):
        return True
    if _ARTIFACTS in rules and ({"Artifact", "Creature"} <= types or "Equipment" in subs):
        return True
    if _LARGE_CREATURE in rules and "Creature" in types and (card.get("cmc") or 0) >= 7:
        return True
    needed = {subtype for name, subtype in _REQUIRED_SUBTYPES.items() if name in rules}
    if subs & needed:
        return True
    return bool(needed & {"Angel", "Phyrexian"}) and _all_creature_types(card)


def commander_permissions(commanders, library, identity):
    """Return (no maximum size, colour-exempt names, unchecked Rulebreaker names).

    Only designated commanders grant permissions. Exceptions apply to cards in the
    deck, never to a companion entering the game from outside it (CR 903.11a).
    The deck itself determines whether Tolabow's off-colour cards could share
    a single extra colour. Commander identity stays the same for all other rules.
    """
    rules = {card["name"] for card in commanders if _RULEBREAKER.search(front_text(card))}
    unchecked = sorted(rules - _KNOWN)
    allowed = set()
    if colour_rules := rules & (_KNOWN - {_NO_MAXIMUM}):
        tolabow_cards = set()
        extra_colours = set()
        for card in library:
            additional = set(card.get("color_identity", [])) - identity
            if not additional:
                continue
            if _allows(card, colour_rules):
                allowed.add(card["name"])
            elif _ONE_COLOUR in colour_rules and type_words(" // ".join(_card_parts(card))) & {"Instant", "Sorcery"}:
                tolabow_cards.add(card["name"])
                extra_colours.update(additional)
        if len(extra_colours) == 1:
            allowed.update(tolabow_cards)
    return _NO_MAXIMUM in rules, allowed, unchecked
