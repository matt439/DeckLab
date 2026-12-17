"""Normalize deck identities for Forge comparisons and results."""


def canonical(deck_id):
    if not isinstance(deck_id, str):
        return deck_id
    if deck_id.startswith("pairing/"):
        return "pairing/" + "+".join(sorted(deck_id[8:].split("+")))
    return deck_id


def lineage(deck_id):
    return (canonical(deck_id),)


def same(first, second):
    return first == second or canonical(first) == canonical(second)
