"""Recover the retired second list and its notes from one saved deck revision."""
from . import deckfile
from .decklist import format_decklist


_LIST_HEADINGS = ("owned-only version", "substitute version")
_STANDARD_TITLES = {"substitutes", *_LIST_HEADINGS, "owned-only version (build this now)",
                    "substitute version (owned and incoming cards)"}
_GENERATED = "<!-- decklab:substitute-availability -->"


def published_notes(text):
    """The current Substitutes write-up that the deck's Public switch has always covered."""
    lines = deckfile._lines(text)
    headings = deckfile._headings(lines)
    start = next((i for i, level, title in headings if i and level == 2 and title.strip().lower() == "substitutes"),
                 None)
    if start is None:
        return None
    end = deckfile._section_end(lines, headings, start, 2)
    end = next((i for i, _, title in headings if start < i < end and title.lower().startswith(_LIST_HEADINGS)), end)
    notes = [line.text for line in lines[start + 1:end] if not line.text.lstrip().startswith(_GENERATED)]
    return "\n".join(notes).strip("\n") or None


def _parts(text, *, include_availability=False):
    """Source lines of the legacy sections, excluding enclosing unrelated sections."""
    lines = deckfile._lines(text)
    headings = deckfile._headings(lines)
    included, labels = set(), set()
    start, depth = None, 0
    for i, level, title in headings:
        if start is not None and level <= depth:
            included.update(range(start, i))
            start = None
        title = title.strip().lower()
        if i and (level == 2 and (title == "substitutes" or include_availability and title.startswith("owned vs"))
                  or title.startswith(_LIST_HEADINGS)):
            labels.add(i)
            if start is None:
                start, depth = i, max(2, level)
    if start is not None:
        included.update(range(start, len(lines)))
    return lines, included, labels


def visible_prose(text):
    """Deck text for the publishing preview, excluding the collection's raw archives."""
    lines, hidden, _ = _parts(text, include_availability=True)
    kept = [line.text for i, line in enumerate(lines) if i not in hidden]
    kept.append(published_notes(text) or "")
    return "\n".join(kept)


def archive(deck, *, own_space, current=False):
    """Recover the raw text for its collection. Public decks expose the parsed cards."""
    if deck is None:
        return None
    if not own_space:
        prose = published_notes(deck.text) if current else None
        cards = format_decklist(deck.owned) if deck.owned is not None else None
        return {"list": cards, "substitutes": prose} if cards is not None or prose else None
    lines, included, labels = _parts(deck.text)
    span = deck.spans.get("owned")
    card_list = deck.text[slice(*span)] if span else None
    notes = []
    for i in sorted(included):
        line = lines[i]
        if i in labels and line.text.lstrip("#").strip().lower() in _STANDARD_TITLES:
            continue
        # Include handwritten paragraphs on either side of the fenced list.
        if span and line.end >= span[0] and line.start <= span[1]:
            continue
        if line.text.lstrip().startswith(_GENERATED):
            continue
        notes.append(line.text)
    prose = "\n".join(notes).strip("\n")
    if card_list is None and not prose.strip():
        return None
    return {"list": card_list, "substitutes": prose or None}


def _source(deck):
    if deck is None:
        return None
    lines, included, _ = _parts(deck.text)
    # The original empty Substitutes placeholder has no user data.
    if "owned" not in deck.spans and all(
        not lines[i].text.strip() or lines[i].text.strip().lower() == "## substitutes" for i in included
    ):
        return None
    return "\n".join(lines[i].text for i in sorted(included)).strip("\n")


def require_unchanged(before, after):
    """A raw deck push must carry its existing archive forward. New decks have none."""
    if _source(before) != _source(after):
        raise ValueError("the archived Alternative list and its substitution notes are read-only. "
                         "Edit the saved decklist or create a separate idea")
