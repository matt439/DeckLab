"""Resolve the saved library list used by deck simulation tests."""
from decklab.lib import decks

from .common import ApiError, _public
from .library import _deck_sections, _half_title, is_half


def _field_entry(forge, deck_id, version):
    """(summary, entry) of a deck's list as it is today; ApiError as deck_view for the id or
    version, and 400 for a Beginner Box half (it only plays in a pairing)."""
    return _field_list(forge, deck_id, version)[::2]


def _field_list(forge, deck_id, version, *, archived=False):
    """(summary, sections, entry): _field_entry's, with the decklist it was made from."""
    version = "target" if version is None else version
    summary, sections = _deck_sections(deck_id, version, archived=archived)
    if is_half(summary):
        raise ApiError(400, f"{_half_title(summary)} is half of a Beginner Box deck, which is only played "
                            f"shuffled together with another half: look at a pairing of two halves.")
    try:
        entry = forge.entry(summary["id"], version, summary["title"], decks.engine_kind(summary), sections)
    except forge.ForgeError as e:
        raise ApiError(400, _public(e)) from None
    return summary, sections, entry
