"""Keep a previously saved precon trial as an ordinary idea in the same collection."""
from decklab.lib import decks, inventory

from . import common, deck_aliases, guard
from .commits import _conflict, _deck_file, _parse_file, _stored
from .common import ApiError, _keys, _parse_body, _public
from .opponents import _visible_summary
from .saving import _deck_refused, apply_op
from .settings import _writer


def keep_trial(body):
    """POST /api/precons/trial/keep {"profile", "id", "expected_sha"}: the trial deck's Trial line
    removed (deck.edit on it), one deck save; it stays an idea deck. 404 as any deck reader for
    a deck the viewer can't see; 409 when the deck was saved since expected_sha; 400 when it
    isn't a trial deck. Returns {"ok", "id", "sha256"}."""
    data = _parse_body(body)
    profile = _writer(data)
    _keys(data, ("profile", "id", "expected_sha"))
    with common.state_errors():
        deck_aliases.reject_alias(data["id"], profile)
        summary = _visible_summary(data["id"])
        kind, slug, path = _deck_file(summary["id"])
        stored = _stored(summary["id"], viewer=profile)
        deck = _parse_file(stored.data, kind, slug, path, summary["id"])
        guard.require(profile, "deck.edit", deck)
        sha = data["expected_sha"]
        if not isinstance(sha, str) or not common._SHA_RE.fullmatch(sha):
            raise ApiError(400, "expected_sha must be the deck's 64-character text hash")
        if sha != stored.sha256:
            raise _conflict(summary["id"], deck.title, viewer=profile)
        if decks.trial_of(deck) is None:
            raise ApiError(400, f"{deck.title} isn't a trial deck.")
        try:
            decks.remove_trial(deck)
            text = decks.render_deck_file(deck)
        except (decks.DeckFileError, ValueError) as error:
            raise ApiError(400, f"The deck can't be saved: {_public(error)}") from None
        operation = inventory.Op("deck.save", {"deck_id": summary["id"], "text": text, "base_sha256": stored.sha256})
        after, _ = apply_op(operation, profile, f"keep {deck.title} as a deck idea, no longer a trial",
                            _deck_refused(summary["id"], deck.title, profile))
        return {"ok": True, "id": summary["id"], "sha256": after.deck(summary["id"]).sha256}
