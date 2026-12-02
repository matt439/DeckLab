"""GET and POST /api/deck/draft (and /api/deck/new-draft): an editor draft kept for later on the PC (E2-S16), so the same
profile can pick it up on another device (state/deck_drafts.py has the store's rules).

A draft is one profile's: only that profile reads or writes it, a named viewer on the page
(the tunnel's login, or at home the profile the chooser picked). Nobody else, an admin or a
script naming nobody included, can read, replace or discard it, and nothing is said of
whether another profile has one. The deck's privacy is checked again on every read and write
(a deck the viewer may not see answers as a missing one, before anything of the draft is
read), and keeping a draft needs deck.edit on it, as saving it would; discarding one needs
only that the deck can be seen, so a draft can always be cleared away. Only a saved deck's
lists have drafts at /api/deck/draft: a product deck or pairing is read-only.

A new deck, which has no id yet, has its own at /api/deck/new-draft (new_draft_view,
save_new_draft): one per profile, space and source (none for a deck started from nothing,
else the deck it copies). Keeping a draft requires deck.create in that space.
A profile can recover and discard its own earlier drafts in its own space.
A hidden or missing space gives the same 403. A hidden source deck gives a
missing-deck response before anything of the draft is read.

Without migration 0018 (0019 for a new deck's) the read answers {"available": false} and the
editor behaves as before (drafts on that device only); a save or discard then answers 503 with
the migration's words.
Neither keeps an audit row: a draft isn't a change to Deck Lab's data, and publishing it is
still the editor's ordinary reviewed Save.

Each draft says which saved revision of the deck it started from: on a save, when the draft's
sha256 (the deck text it was opened on) is the deck's text now, the server records that
revision in the draft as deck_revision (a value the page sent is never kept), and a read says
whether the draft still starts from the deck as saved now ("started": {revision, current}).
"""
from decklab.lib import decks, inventory, permissions, spaces, state
from decklab.lib.state import deck_drafts as rules

from . import deck_aliases, guard
from .common import ApiError, _keys, _parse_body, state_errors
from .drafts import _new_space
from .library import _find_summary, check_deck_id
from .settings import _writer

MAX_BODY = rules.MAX_CONTENT + 16 * 1024        # the draft and its envelope
NOBODY = "Choose who you are first: a draft kept for later belongs to one person."
OWN_ONLY = "You can only keep your own drafts."
ONLY_SAVED = "Only a saved deck's changes can be kept for later. A product deck's changes are saved as a new deck."


def _owner():
    """The viewer whose drafts these are; 403 for nobody (a login not set up raises its own)."""
    profile = guard.viewer()
    if profile is None:
        raise ApiError(403, NOBODY)
    return profile


def _version(value):
    if value not in rules.VERSIONS:
        raise ApiError(400, "version must be target or owned")
    return value


def _summary(deck_id, profile):
    """The deck's library summary, seen by profile; the missing deck's 404 when it may not."""
    check_deck_id(deck_id)
    guard.require_sees_deck(deck_id, profile)       # a hidden deck answers as a missing one, first
    summary = _find_summary(deck_id)
    guard.require_sees_deck(summary, profile, deck_id=deck_id)
    if spaces.split_deck_id(summary["id"])[1] not in decks.KINDS:
        raise ApiError(400, ONLY_SAVED)
    return summary


def _deck_now(deck_id):
    """(the deck text's sha256, its revision) from the request's fresh snapshot when known."""
    with state_errors():
        snapshot = inventory.current()
        if snapshot.stale:
            return None, None
        found = snapshot.deck(deck_id)
    if found is None or found.text is None:
        return None, None
    return found.sha256, found.revision or None


def _answer(summary, version, saved):
    sha, revision = _deck_now(summary["id"])
    out = {"available": True, "id": summary["id"], "version": version, "deck_revision": revision,
           "deck_sha256": sha, **saved}
    if out["draft"] is not None:
        content = out["draft"]["content"]
        started = content.get("deck_revision")
        out["draft"]["started"] = {"revision": started if type(started) is int else None,
                                   "current": sha is not None and content.get("sha256") == sha}
    return out


def _stamped(content, deck_id):
    """The draft to keep, with deck_revision the server's: the revision of the deck text it
    started from when that is the deck's text now, else none."""
    if not isinstance(content, dict):
        return content
    content = {key: value for key, value in content.items() if key != "deck_revision"}
    sha, revision = _deck_now(deck_id)
    if revision is not None and sha is not None and content.get("sha256") == sha:
        content["deck_revision"] = revision
    return content


def draft_view(deck_id=None, version=None):
    """GET /api/deck/draft?id=<deck id>&version=target|owned: the viewer's own draft of that
    list, {profile, available, id, version, revision, deck_revision, deck_sha256 (the deck's now,
    each None when unknown),
    draft: {saved_at, device, content, started: {revision, current}} or None}. revision is 0
    with no draft yet; send it back as expect. available False (and nothing
    else of a draft) before migration 0018."""
    profile = _owner()
    if deck_id is None:
        raise ApiError(400, "Which deck? Give its id")
    version = _version(version or "target")
    summary = _summary(deck_id, profile)
    with state_errors():
        try:
            saved = state.store().deck_draft(profile["id"], summary["id"], version)
        except rules.MissingSchema:
            return deck_aliases.metadata({"profile": profile["id"], "available": False, "id": summary["id"],
                                          "version": version}, deck_id)
    return deck_aliases.metadata({"profile": profile["id"], **_answer(summary, version, saved)}, deck_id)


def save_draft(body):
    """POST /api/deck/draft {profile, id, version, expect, draft, device?}: keep the editor's
    draft (an object) for later, or discard it (draft null). expect is the revision last read;
    another answers 409 and changes nothing, so two devices never silently overwrite each
    other's draft. Answers as draft_view does, with the new revision."""
    data = _parse_body(body, MAX_BODY)
    _keys(data, ("profile", "id", "version", "expect", "draft"), ("device",))
    profile = _writer(data)
    viewer = _owner()
    if viewer["id"] != profile["id"]:
        raise ApiError(403, OWN_ONLY)
    version = _version(data["version"])
    keeping = data["draft"] is not None
    if keeping:
        deck_aliases.reject_alias(data["id"], profile)     # an old id after a rename: 409, reload first
    summary = _summary(data["id"], profile)
    if keeping:
        guard.require(profile, "deck.edit", summary)
        if version == "owned":
            raise ApiError(400, "This Alternative draft is read-only. Download it from Help or discard it.")
    content = _stamped(data["draft"], summary["id"])
    with state_errors():
        try:
            saved = state.store().deck_draft_put(profile["id"], summary["id"], version, content,
                                                 data["expect"], device=data.get("device"))
        except rules.MissingSchema:
            raise ApiError(503, rules.MIGRATE, reason="drafts") from None
    return {"profile": profile["id"], **_answer(summary, version, saved)}


# ------------------------------------------------------------------ a new deck's draft

def _new_where(profile, space, source, *, keeping=False):
    """Authorize the collection and optional source before accessing this profile's draft."""
    space = _new_space({"space": space}, profile)      # as POST /api/decks: hidden and missing alike
    if not guard.sees_deck({"space": space}, profile):
        raise ApiError(403, guard.HIDDEN_SPACE)
    # A former home player can recover or discard their own private draft. Creating or
    # replacing one still requires the same collection access as publishing a deck.
    if keeping or space != permissions._space_of(profile):
        guard.require(profile, "deck.create", {"space": space})
    if source in (None, rules.SCRATCH):
        return space, rules.SCRATCH
    if not isinstance(source, str):
        raise ApiError(400, "source must be the id of the deck it copies, or left out")
    check_deck_id(source)
    guard.require_sees_deck(source, profile)
    return space, source


def _new_answer(space, source, saved):
    return {"available": True, "space": space, "source": source or None, **saved}


def new_draft_view(space=None, source=None):
    """GET /api/deck/new-draft?space=<space>&source=<deck id>: the viewer's own draft of a new deck
    in that space (source: the deck it copies, left out for one started from nothing), {available,
    space, source, revision, draft: {saved_at, device, content} or None}; available False before
    migration 0019."""
    profile = _owner()
    space, source = _new_where(profile, space, source)
    with state_errors():
        try:
            saved = state.store().new_deck_draft(profile["id"], space, source)
        except rules.MissingSchema:
            return {"profile": profile["id"], "available": False, "space": space, "source": source or None}
    return {"profile": profile["id"], **_new_answer(space, source, saved)}


def save_new_draft(body):
    """POST /api/deck/new-draft {profile, space, source?, expect, draft, device?}: keep a new deck's
    draft for later, or discard it (draft null), with save_draft's revision check. Answers as
    new_draft_view does."""
    data = _parse_body(body, MAX_BODY)
    _keys(data, ("profile", "space", "expect", "draft"), ("source", "device"))
    profile = _writer(data)
    viewer = _owner()
    if viewer["id"] != profile["id"]:
        raise ApiError(403, OWN_ONLY)
    space, source = _new_where(profile, data["space"], data.get("source"), keeping=data["draft"] is not None)
    with state_errors():
        try:
            saved = state.store().new_deck_draft_put(profile["id"], space, source, data["draft"], data["expect"],
                                                     device=data.get("device"))
        except rules.MissingSchema:
            raise ApiError(503, rules.MIGRATE, reason="drafts") from None
    return {"profile": profile["id"], **_new_answer(space, source, saved)}
