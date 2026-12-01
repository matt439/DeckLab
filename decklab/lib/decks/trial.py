"""Read the Trial header on previously saved precon ideas.

    - **Trial:** precon KeenEngineering_FDC

Ordinary edits preserve the header. Keeping the idea or changing its status to
building or built removes it. Existing exports can still round-trip the header.
"""
from decklab.lib.precons import FILE_RE

TRIAL_FIELD = "Trial"
PREFIX = "precon"


def parse_trial(value):
    """The precon file a Trial value names ("precon <FILE>"), or None for anything else."""
    parts = (value or "").split()
    if len(parts) != 2 or parts[0].casefold() != PREFIX or not FILE_RE.fullmatch(parts[1]):
        return None
    return parts[1]


def remove_trial(deck):
    """Remove every Trial header while preserving all other fields."""
    deck.header[:] = [field for field in deck.header if field.key.casefold() != TRIAL_FIELD.casefold()]


def trial_of(deck):
    """The precon file of a trial deck: the Trial line's, while the deck's status is idea or blank."""
    file = parse_trial(deck.get_field(TRIAL_FIELD))
    return file if file is not None and deck.status in (None, "idea") else None
