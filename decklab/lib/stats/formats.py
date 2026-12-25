"""Format-specific MTG deck legality and construction rules.

Supports all 11 formats in SUPPORTED_FORMATS via format_rules(sections, format_name,
check_legality=True), returning a JSON-safe dict without requiring any database.
"""
from collections import Counter

from decklab.lib import cards, decks

from .cardtext import card_list, colour_label, colour_words, type_words
from .commander import (
    _abilities_in_words,
    _can_be_commander,
    _chooses_colour,
    _commander_checks,
    _copies_allowed,
    _identity_required,
    _is_background,
    _pairing,
    is_basic,
)
from .constants import DECK_COPIES_RE
from .deckparts import resolve_entries

SUPPORTED_FORMATS = (
    "commander",
    "standard",
    "pioneer",
    "modern",
    "pauper",
    "legacy",
    "vintage",
    "brawl",
    "limited",
    "cube",
    "casual",
)

CONSTRUCTED_MIN_SIZE = 60           # AGENTS.md: casual and 60-card formats have at least 60 cards
CONSTRUCTED_MAX_COPIES = 4          # ... and at most 4 of a card other than basic lands
CONSTRUCTED_MAX_SIDEBOARD = 15
LIMITED_MIN_SIZE = 40
BRAWL_SIZES = (60, 100)

_COMPETITIVE_60 = frozenset(("standard", "pioneer", "modern", "pauper", "legacy", "vintage"))
_LIMITED_40 = frozenset(("limited", "cube"))
_FORMAT_LABELS = {
    "commander": "Commander",
    "standard": "Standard",
    "pioneer": "Pioneer",
    "modern": "Modern",
    "pauper": "Pauper",
    "legacy": "Legacy",
    "vintage": "Vintage",
    "brawl": "Brawl",
    "limited": "Limited",
    "cube": "Cube",
    "casual": "Casual",
}


def _constructed_limit(card):
    """How many copies a 60-card deck may have (None: any number). Text that
    allows only one ("A deck can have only one card named ...") means one."""
    m = DECK_COPIES_RE.search(card["oracle_text"].lower())
    if m is None:
        return CONSTRUCTED_MAX_COPIES
    allowed = _copies_allowed(card)
    if allowed is None or m.group(1) == "only one" or m.group(3):
        return allowed
    return max(allowed, CONSTRUCTED_MAX_COPIES)


def _constructed_problems(sections, entries):
    """Check the size of the full list and the copy limits of recognised cards (casual 60-card)."""
    problems, problem_cards = [], []
    size = decks.card_count(sections)
    if size < CONSTRUCTED_MIN_SIZE:
        problems.append(f"{size} card{'' if size == 1 else 's'}; a casual deck has at least {CONSTRUCTED_MIN_SIZE}.")
        problem_cards.append([])
    copies, by_name = Counter(), {}
    for e in entries:
        copies[e.name] += e.qty
        by_name[e.name] = e.card
    in_sideboard = {e.name for e in entries if e.section == "Sideboard"}
    for name, n in sorted(copies.items()):
        card = by_name[name]
        if n < 2 or is_basic(card):
            continue
        limit = _constructed_limit(card)
        if limit is not None and n > limit:
            where = " (deck and sideboard together)" if name in in_sideboard else ""
            problems.append(f"{n} copies of {name}{where}; a deck can have at most {limit}.")
            problem_cards.append([name])
    return problems, problem_cards


def _can_be_brawl_commander(card):
    """In Brawl, any legendary creature or legendary planeswalker (plus Commander-eligible cards)
    can be your commander."""
    words = type_words(card["type_line"].split(" // ")[0])
    if "Legendary" in words and "Planeswalker" in words:
        return True
    return _can_be_commander(card)


def _is_commander_legality_problem(text):
    return (
        text.startswith("Banned in Commander:")
        or text.startswith("Not legal in Commander")
        or "is banned as a companion" in text
    )


def _commander_format(sections, entries, unresolved, warnings, check_legality):
    by_section = {s: [e for e in entries if e.section == s] for s in decks.SECTIONS}
    checks = _commander_checks(by_section, sections, unresolved, warnings)
    problems = list(checks["problems"])
    problem_cards = [list(names) for names in checks["problem_cards"]]
    commander = checks
    if not check_legality:
        kept = [(p, c) for p, c in zip(problems, problem_cards) if not _is_commander_legality_problem(p)]
        problems = [p for p, _ in kept]
        problem_cards = [c for _, c in kept]
        commander = {**checks, "ok": not problems, "problems": problems, "problem_cards": problem_cards}
    return {
        "format": "commander",
        "kind": "commander",
        "legal": not problems,
        "problems": problems,
        "problem_cards": problem_cards,
        "commander": commander,
        "warnings": warnings,
    }


def _brawl_format(sections, entries, unresolved, warnings, check_legality):
    by_section = {s: [e for e in entries if e.section == s] for s in decks.SECTIONS}
    commanders = by_section["Commander"]
    companions = by_section["Companion"]
    library = by_section["Deck"]
    in_deck = commanders + library
    problems, problem_cards = [], []

    def problem(text, names=()):
        problems.append(text)
        problem_cards.append(list(dict.fromkeys(names)))

    unknown_commanders = sum(q for (s, _), q in unresolved.items() if s == "Commander")
    n_commanders = sum(e.qty for e in commanders) + unknown_commanders
    identity_checked = bool(commanders) and not unknown_commanders
    identity = {colour for entry in commanders for colour in entry.card.get("color_identity", [])}
    choosers = [entry.name for entry in commanders if _chooses_colour(entry.card)]
    choice_short = False
    if identity_checked and choosers:
        required = {colour for entry in library + companions for colour in _identity_required(entry.card)} - identity
        choice_short = len(required) > len(choosers)
        if not choice_short:
            identity.update(required)

    size = decks.card_count(sections)
    size_ok = size in BRAWL_SIZES
    if not size_ok:
        cards_text = f"{size} card{'' if size == 1 else 's'}"
        problem(f"{cards_text}; a Brawl deck has exactly 60 (Standard Brawl) or 100 (Historic Brawl) cards, "
                f"its commander included.")

    eligibility, eligibility_cards = [], []

    def ineligible(text, names=()):
        eligibility.append(text)
        eligibility_cards.append(list(names))

    if n_commanders == 0:
        ineligible("There's no Commander section.")
    pairing = _pairing(commanders[0].card, commanders[1].card) if len(commanders) == 2 else None
    for e in commanders:
        if _is_background(e.card):
            if pairing != "background":
                ineligible(f"{e.name} is a Background: it can only be a commander alongside a "
                           f"commander that has \"Choose a Background\".", [e.name])
        elif not _can_be_brawl_commander(e.card):
            ineligible(f"{e.name} can't be a Brawl commander: it isn't a legendary creature or "
                       f"planeswalker and doesn't say it can be.", [e.name])
    if n_commanders > 2:
        ineligible(f"{n_commanders} commanders; a deck can have at most two.",
                   [e.name for e in commanders] + [n for (s, n) in unresolved if s == "Commander"])
    elif len(commanders) == 1 and commanders[0].qty > 1:
        ineligible(f"{commanders[0].qty} copies of {commanders[0].name} in Commander; a Brawl deck can have only one copy of its commander.",
                   [commanders[0].name])
    elif len(commanders) == 2 and pairing is None and not any(_is_background(e.card) for e in commanders):
        a, b = commanders
        ineligible(f"{a.name} and {b.name} can't be commanders together: {a.name} "
                   f"{_abilities_in_words(a.card)}, and {b.name} {_abilities_in_words(b.card)}. "
                   f"Two commanders need matching partner abilities.", [a.name, b.name])
    for text, names in zip(eligibility, eligibility_cards):
        problem(text, names)

    copies, written = Counter(), {}
    for e in in_deck:
        copies[e.name] += e.qty
    for (section, name), qty in unresolved.items():
        if section in ("Commander", "Deck"):
            copies[cards.fold(name)] += qty
            written.setdefault(cards.fold(name), []).append(name)
    by_name = {e.name: e.card for e in in_deck}
    duplicates, allowed = [], []
    for name, n in sorted(copies.items()):
        card = by_name.get(name)
        if n < 2 or (card is not None and is_basic(card)):
            continue
        limit = _copies_allowed(card) if card is not None else 1
        if limit is None or n <= limit:
            allowed.append({"name": name, "copies": n,
                            "rule": "any number" if limit is None else f"up to {limit}"})
        else:
            duplicates.append({"name": name, "copies": n, "limit": limit})
            problem(f"{n} copies of {name}; " + (
                "a Brawl deck has one of each card." if limit == 1 else f"its text allows {limit}."),
                written.get(name, [name]) if card is None else [name])
    for e in companions:
        if e.name in copies:
            duplicates.append({"name": e.name, "copies": copies[e.name] + e.qty, "limit": 1})
            problem(f"The companion {e.name} is also in the deck; it can only be in one place.", [e.name])

    outside = []
    if identity_checked:
        for e in library + companions:
            required = _identity_required(e.card)
            extra = required - identity
            if extra:
                outside.append({"name": e.name, "colour_identity": colour_label(required),
                                "outside": colour_label(extra)})
        if outside:
            names = [o["name"] for o in outside]
            if choice_short:
                problem(f"These cards require more colours than the commander can provide. Choose only {len(choosers)} "
                        f"more colour{'s' if len(choosers) != 1 else ''}: " + ", ".join(names) + ".", names)
            else:
                problem(f"{len(outside)} card{'s' if len(outside) != 1 else ''} outside the "
                        f"commander's colour identity ({colour_words(identity)}): " + ", ".join(names) + ".", names)

    banned, not_legal = [], []
    missing_legality = False
    if check_legality:
        legality_key = "standardbrawl" if size == 60 else "brawl"
        legality_label = "Standard Brawl" if size == 60 else "Brawl"
        for e in in_deck + companions:
            legalities = e.card.get("legalities")
            if not isinstance(legalities, dict) or not legalities:
                missing_legality = True
                continue
            if size == 60 and "standardbrawl" in legalities:
                status = legalities.get("standardbrawl", "not_legal")
            else:
                status = legalities.get("brawl", "not_legal")
            if status == "banned":
                banned.append(e)
            elif status != "legal":
                not_legal.append(e)
        if banned:
            names = sorted({e.name for e in banned})
            problem(f"Banned in {legality_label}: " + ", ".join(names) + ".", names)
        if not_legal:
            names = sorted({e.name for e in not_legal})
            problem(f"Not legal in {legality_label}: " + ", ".join(names) + ".", names)
        if missing_legality:
            warnings.append(f"The loaded card index predates v5 format legalities; {legality_label} legality wasn't checked.")

    if unresolved:
        warnings.append("Card-specific copy limits and legality require recognised names.")

    commander_info = {
        "ok": not problems,
        "commanders": [e.name for e in commanders],
        "colour_identity": colour_label(identity),
        "size": {"cards": size, "expected": list(BRAWL_SIZES), "ok": size_ok},
        "eligibility": {"ok": not eligibility, "problems": eligibility, "problem_cards": eligibility_cards},
        "singleton": {"ok": not duplicates, "duplicates": duplicates, "allowed": allowed},
        "identity": {"ok": not outside, "outside": outside, "checked": identity_checked},
        "legality": {"ok": not (banned or not_legal), "banned": card_list(banned),
                     "not_legal": card_list(not_legal)},
        "problems": list(problems),
        "problem_cards": [list(names) for names in problem_cards],
    }
    return {
        "format": "brawl",
        "kind": "commander",
        "legal": not problems,
        "problems": problems,
        "problem_cards": problem_cards,
        "commander": commander_info,
        "warnings": warnings,
    }


def _competitive_60_format(fmt, sections, entries, unresolved, warnings, check_legality):
    label = _FORMAT_LABELS[fmt]
    problems, problem_cards = [], []

    def problem(text, names=()):
        problems.append(text)
        problem_cards.append(list(dict.fromkeys(names)))

    size = decks.card_count(sections)
    if size < CONSTRUCTED_MIN_SIZE:
        problem(f"{size} card{'' if size == 1 else 's'}; a {label} deck has at least {CONSTRUCTED_MIN_SIZE}.")
    sb_size = decks.card_count(sections, ("Sideboard",))
    if sb_size > CONSTRUCTED_MAX_SIDEBOARD:
        problem(f"{sb_size} sideboard cards; a {label} sideboard has at most {CONSTRUCTED_MAX_SIDEBOARD}.")

    copies, by_name = Counter(), {}
    for e in entries:
        copies[e.name] += e.qty
        by_name[e.name] = e.card
    in_sideboard = {e.name for e in entries if e.section == "Sideboard"}

    restricted = set()
    banned_names, not_legal_names = [], []
    missing_legality = False
    if check_legality:
        for name in sorted(copies):
            legalities = by_name[name].get("legalities")
            if not isinstance(legalities, dict) or not legalities:
                missing_legality = True
                continue
            status = legalities.get(fmt, "not_legal")
            if fmt == "vintage" and status == "restricted":
                restricted.add(name)
            elif status == "banned":
                banned_names.append(name)
            elif status != "legal":
                not_legal_names.append(name)

    for name, n in sorted(copies.items()):
        card = by_name[name]
        if is_basic(card):
            continue
        where = " (deck and sideboard together)" if name in in_sideboard else ""
        if name in restricted:
            if n > 1:
                problem(f"{n} copies of {name}{where}; it is restricted to 1 copy in Vintage.", [name])
            continue
        if n < 2:
            continue
        limit = _constructed_limit(card)
        if limit is not None and n > limit:
            problem(f"{n} copies of {name}{where}; a {label} deck can have at most {limit}.", [name])

    if banned_names:
        problem(f"Banned in {label}: " + ", ".join(banned_names) + ".", banned_names)
    if not_legal_names:
        problem(f"Not legal in {label}: " + ", ".join(not_legal_names) + ".", not_legal_names)
    if missing_legality:
        warnings.append(f"The loaded card index predates v5 format legalities; {label} legality wasn't checked.")
    if unresolved:
        warnings.append("Card-specific copy limits require recognised names.")

    return {
        "format": fmt,
        "kind": "constructed",
        "legal": not problems,
        "problems": problems,
        "problem_cards": problem_cards,
        "commander": None,
        "warnings": warnings,
    }


def _limited_format(fmt, sections, warnings):
    label = _FORMAT_LABELS[fmt]
    problems, problem_cards = [], []
    size = decks.card_count(sections)
    if size < LIMITED_MIN_SIZE:
        problems.append(f"{size} card{'' if size == 1 else 's'}; a {label} deck has at least {LIMITED_MIN_SIZE}.")
        problem_cards.append([])
    return {
        "format": fmt,
        "kind": "constructed",
        "legal": not problems,
        "problems": problems,
        "problem_cards": problem_cards,
        "commander": None,
        "warnings": warnings,
    }


def format_rules(sections, format_name, check_legality=True):
    """Validate sections against any format in SUPPORTED_FORMATS.

    Returns {"format", "kind" ("commander"|"constructed"), "legal" (bool),
    "problems" ([str]), "problem_cards" ([[str]]), "commander" (dict|None),
    "warnings" ([str])}.
    """
    if not isinstance(format_name, str):
        raise ValueError(f"format_name must be one of {SUPPORTED_FORMATS}, not {format_name!r}")
    fmt = format_name.strip().lower()
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError(f"format_name must be one of {SUPPORTED_FORMATS}, not {format_name!r}")

    warnings = []
    entries, unresolved = resolve_entries(sections, warnings)

    if fmt == "commander":
        return _commander_format(sections, entries, unresolved, warnings, check_legality)
    if fmt == "brawl":
        return _brawl_format(sections, entries, unresolved, warnings, check_legality)
    if fmt in _COMPETITIVE_60:
        return _competitive_60_format(fmt, sections, entries, unresolved, warnings, check_legality)
    if fmt in _LIMITED_40:
        return _limited_format(fmt, sections, warnings)

    # casual: delegates to existing _constructed_problems
    problems, problem_cards = _constructed_problems(sections, entries)
    if unresolved:
        warnings.append("Card-specific copy limits require recognised names.")
    return {
        "format": "casual",
        "kind": "constructed",
        "legal": not problems,
        "problems": problems,
        "problem_cards": problem_cards,
        "commander": None,
        "warnings": warnings,
    }
