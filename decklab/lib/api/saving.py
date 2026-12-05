"""Validate and save an editor draft in one guarded inventory change."""
import contextlib
import threading
from datetime import date

from decklab.lib import decks, inventory, spaces
from decklab.lib.inventory import ops_decks

from . import drafts, guard
from .carddata import _require_cards
from .commits import _conflict, _deck_file, _parse_file, _stored
from .common import _CONTROL_RE, DATABASE_DOWN, ApiError, _flag, _keys, _parse_body, _public, _sha
from .drafts import _blocks_error, _bracket_names, _new_fields, _rule_warnings, _warnings_json
from .editor import _new_source, edit_view
from .settings import _web_actor, _writer

MAX_TITLE = 100                 # characters in a new deck's title
# Held around every inventory write with the files backend (inventory_write_lock: deck
# saves, accessory and kit saves, collection and token saves, receipts).
_save_lock = threading.Lock()


def inventory_write_lock():
    """What an inventory write holds around inventory.apply (the lock order: _save_lock first,
    then apply's own lock). With the files backend,
    _save_lock: a second writer in this server waits here instead of finding the inventory lock
    taken (BUSY). With
    the database, nothing: its advisory lock queues the writers (phase 3 design, P6). Every deck
    write (deck.*, precon.add) and every accessory write (accessory.*, image.*, and kit.set: any
    sleeve or deck-box move between decks and products is one operation, api/accessories.py)
    goes through it."""
    return _save_lock if getattr(inventory.backend(), "name", None) == "files" else contextlib.nullcontext()


def _today():
    """Today's date for the "Decklist changed" line (the tests fix it)."""
    return date.today().isoformat()


# ---- running a deck operation

class _KitThenSave:
    """deck.save of the page's text and kit.set for that deck's Sleeves and Deck box, as one
    change (inventory.apply runs any object with run(inv)): a save that chooses, changes or
    clears a deck's kit (deck.save alone refuses any change to those lines, ops_decks.same_kit).
    The order follows the deck's status, since kit.set gives sleeves or a deck box only to a
    building or built deck: a save that makes an idea building or built saves the text first
    (with the kit lines as they were) and then chooses its kit; any other (a deck taken apart or
    made an idea, or one that stays building or built) has its kit changed first, then the text
    saved on what that leaves."""
    kind = "deck.save"

    def __init__(self, deck_id, text, base_sha256, changes, owners, building=False, *, known_rows=()):
        self.params = {"deck_id": deck_id, "text": text, "base_sha256": base_sha256, "changes": changes,
                       "owners": owners}
        self.building = building
        self.known_rows = frozenset(known_rows)

    def _kit(self, inv, expected):
        p = self.params
        return inventory.Op("kit.set", {"holders": [{"id": p["deck_id"], "expected": expected}],
                                        "changes": p["changes"], "owners": p["owners"]}).run(inv)

    def _save(self, inv, text, base):
        return inventory.Op("deck.save", {"deck_id": self.params["deck_id"], "text": text,
                                          "base_sha256": base}).run(inv)

    def run(self, inv):
        p = self.params
        if self.known_rows:
            held = ops_decks._current(inv, p["deck_id"], p["base_sha256"])
            _check_kit_rows(inv, self.known_rows, held.id)
            final = decks.parse_deck(p["text"].encode("utf-8"), held.slug, held.kind, None, held.space)
            ops_decks.check_kit(inv, held.id, final, p["owners"])
        if not p["changes"]:
            return self._save(inv, p["text"], p["base_sha256"])
        if self.building:
            inv, _ = self._save(inv, _with_kit(p["text"], inv.deck(p["deck_id"])), p["base_sha256"])
            return self._kit(inv, _held_sha(inv, p["deck_id"], p["base_sha256"]))
        inv, _ = self._kit(inv, p["base_sha256"])
        return self._save(inv, p["text"], _held_sha(inv, p["deck_id"], p["base_sha256"]))


def _held_sha(inv, deck_id, fallback):
    held = inv.deck(deck_id)
    return held.sha256 if held is not None else fallback


def _with_kit(text, held):
    """text (the page's for the deck inventory model.Deck held stores) with the Sleeves and Deck
    box lines held has: the page's text without the kit it chooses, for the deck.save before
    kit.set chooses it (text as it is when held is gone or won't parse: deck.save refuses then)."""
    kit = ops_decks.kit_of(ops_decks.parsed_deck(held))
    if held is None:
        return text
    try:
        deck = decks.parse_deck(text.encode("utf-8"), held.slug, held.kind, None, held.space)
    except decks.DeckFileError:
        return text
    if ops_decks.kit_of(deck) == kit:
        return text
    decks.set_sleeves(deck, kit[0])
    decks.set_deck_box(deck, kit[1])
    return decks.render_deck_file(deck)


def _refused(e):
    """The page's answer to an inventory refusal that isn't about a particular deck: Invalid
    400, Unavailable 503 (the database down, or not holding the decks yet), Conflict 409."""
    if isinstance(e, inventory.Unavailable):
        if str(e) == inventory.DECK_SAVES_PAUSED:
            return ApiError(503, inventory.DECK_SAVES_PAUSED)
        return ApiError(503, DATABASE_DOWN, reason="database")
    if isinstance(e, inventory.Invalid):
        return ApiError(400, _public(e))
    return ApiError(409, _public(e))


def apply_op(op, profile, message, refused=None, *, reason=None):
    """inventory.apply(op) as profile (settings._web_actor), under inventory_write_lock: (the
    inventory after, Summary). refused(error) turns a refusal into the page's answer first
    (an ApiError, or None to leave it to the default: a DeckRefused with its code and words,
    else _refused)."""
    try:
        with inventory_write_lock():
            return inventory.apply(op, _web_actor(profile), message, **({"reason": reason} if reason is not None else {}))
    except (inventory.Invalid, inventory.Conflict, inventory.Unavailable) as e:
        mapped = refused(e) if refused is not None else None
        if mapped is not None:
            raise mapped from None
        if isinstance(e, ops_decks.DeckRefused):    # kit.set's refusals too (they add extra keys)
            raise ApiError(e.code, _public(e), **(getattr(e, "extra", None) or {})) from None
        raise _refused(e) from None


def _deck_refused(deck_id, title, profile, *, action="deck.edit"):
    """apply_op's refused for an operation on one deck (deck.save, and kit.set in a _KitThenSave):
    a deck changed since (409) or gone (404: the 409 for a deleted deck) gets _conflict's answer."""
    def refused(e):
        if not isinstance(e, ops_decks.DeckRefused):
            return None
        if e.reason == "changed":
            return _conflict(deck_id, title, viewer=profile)
        if e.code == 404 and e.reason is None:
            from .deck_aliases import after_refusal
            moved = after_refusal(deck_id, profile, action=action)
            if moved is not None:
                return moved
            return _conflict(deck_id, title, deleted=True, viewer=profile)
        return None
    return refused


def _kit_changes(deck_id, before, after):
    """kit.set's changes for a save that leaves the deck with after's (Sleeves, Deck box)
    instead of before's ([] when they're the same). Each is loose: the editor's header values are
    checked as a deck save checks them (older free text kept as written, sleeves another deck has
    a warning, not a refusal), unlike the picker's choices (api/accessories.py)."""
    return [{"holder": deck_id, "field": field, "value": now or None, "loose": True}
            for field, was, now in zip(ops_decks.KIT_FIELDS, ops_decks.kit_of(before), ops_decks.kit_of(after))
            if (was or None) != (now or None)]


def _check_kit_rows(inv, pairs, deck_id):
    """A recognized choice cannot become unchecked legacy text after a deletion."""
    from decklab.lib import accessories
    try:
        rows = accessories.from_sheet(inv.accessories, strict=True).rows_by_id
    except (ValueError, OSError):
        raise ops_decks.DeckRefused("The accessories could not be checked. Review the kit again.",
                                   409, "kit", [deck_id]) from None
    if any(row_id not in rows or rows[row_id]["kind"] != field for field, row_id in pairs):
        raise ops_decks.DeckRefused("The accessories changed after this kit was chosen. "
                                   "Review them again.", 409, "kit", [deck_id])


def reviewed_kit_rows(data, deck, fields, profile):
    """Optional recognized-choice intent, bound to the request's complete final fields; never authority."""
    from decklab.lib import accessories
    if "kit_rows" not in data:
        return frozenset()
    raw = data["kit_rows"]
    if deck is None or not isinstance(raw, list) or len(raw) > 2:
        raise ApiError(400, "The chosen sleeves or deck box could not be verified. Review the kit again.")
    _sha(data.get("sha256"))
    pairs = set()
    for row in raw:
        if not isinstance(row, dict) or set(row) != {"field", "id"} or row["field"] not in ops_decks.KIT_FIELDS \
                or not isinstance(row["id"], str) or not accessories.valid_id(row["id"]) \
                or row["id"] != fields.get(row["field"]) or any(field == row["field"] for field, _ in pairs):
            raise ApiError(400, "The chosen sleeves or deck box could not be verified. Review the kit again.")
        pairs.add((row["field"], row["id"]))
    guard.require(profile, "deck.edit", deck)
    guard.require_kit_choice(profile, deck, fields)
    try:
        _check_kit_rows(inventory.current(), pairs, deck.deck_id)
    except ops_decks.DeckRefused as error:
        raise ApiError(error.code, _public(error)) from None
    return frozenset(pairs)


# ---- the endpoints

def save_deck(body):
    """POST /api/deck/save {"profile", "id", "sha256", "lists"?, "fields"?, "confirm_empty"?}.

    The deck must still have sha256 (else ApiError 409 with "conflict", see
    commits._conflict); a draft with blocks is refused (400 with "blocks");
    the lists and fields are applied (decks.apply_edit, which adds the
    "Decklist changed" line when a list changed). A change of kit is saved with the deck.

    prose ({"notes"?: text}) replaces the editable notes, and mark_current
    true takes the "Decklist changed" line off (it isn't added either, when
    the list changes in the same save). Neither changes the table.

    Returns saved, id, title, sha256 (the deck's new hash), changed, marked
    (the "Decklist changed" date, when a list changed and the line wasn't
    taken off), unmarked, bracket, warnings, warning_cards and the saved editor view.

    An empty target list for a deck that has cards needs "confirm_empty":
    true (a block otherwise). Taking a built deck apart (status built ->
    building or idea) removes its Built version, Sleeves and Deck box; a
    building deck made an idea loses its Sleeves and Deck box too (a deck
    being built keeps any it was given)."""
    data = _parse_body(body)
    profile = _writer(data)
    _keys(data, ("profile", "id", "sha256"), ("lists", "fields", "confirm_empty", "prose", "mark_current", "kit_rows"))
    _flag(data, "confirm_empty")
    mark_current = _flag(data, "mark_current")
    kind, slug, path = _deck_file(data["id"])
    sha = _sha(data["sha256"])
    deck_id = data["id"]
    _require_cards()
    stored = _stored(deck_id, viewer=profile)
    deck = _parse_file(stored.data, kind, slug, path, deck_id)
    before = _parse_file(stored.data, kind, slug, path, deck_id)
    guard.require(profile, "deck.edit", deck)
    if stored.sha256 != sha:        # who changed it is told only to someone who may edit it
        raise _conflict(deck_id, deck.title, viewer=profile)
    if not deck.has_decklist:
        raise ApiError(500, f"{deck_id} can't be saved: it has {decks.NO_DECKLIST}")
    prose = drafts._read_prose(data)
    draft = drafts._read_draft(data, kind, deck)
    reviewed_rows = reviewed_kit_rows(data, deck, draft.fields, profile)
    choosing = guard.accessories_changed(deck, draft.fields)
    if choosing:
        guard.require_kit_choice(profile, deck, draft.fields)
    bracket = _rule_warnings(draft, deck)
    if draft.blocks:
        raise _blocks_error(draft.blocks)
    try:
        changes = decks.apply_edit(deck, draft.lists["target"], None, draft.fields,
                                   _today(), _bracket_names(), considering=draft.lists["considering"])
    except ValueError as e:
        raise ApiError(400, f"The deck can't be saved: {e}") from None
    if mark_current:
        # The write-up is current (the editor's "Mark write-up as current"): the line goes, even when this
        # save changes the list too.
        deck.changed_on = None
    try:
        out = decks.render_deck_file(deck)
    except (decks.DeckFileError, ValueError) as e:
        raise ApiError(500, f"{deck_id} can't be saved: {_public(e)}") from None
    if prose:
        out = _with_prose(out, prose, deck, slug, kind, path)
    new_sha = sha
    if out != stored.text:
        kit = _kit_changes(deck_id, before, decks.parse_deck(out.encode("utf-8"), slug, kind, path, deck.space))
        # A kit only freed (a deck taken apart) is no choice to check: anyone who may edit the deck may.
        # kit.set gives kit only to a building or built deck: an idea made one is saved first.
        building = before.status not in decks.HOLDER_STATUSES and deck.status in decks.HOLDER_STATUSES
        if kit or reviewed_rows:
            owners = guard.accessory_owners(profile) if choosing or reviewed_rows else None
            op = _KitThenSave(deck_id, out, sha, kit, owners, building, known_rows=reviewed_rows)
        else:
            op = inventory.Op("deck.save", {"deck_id": deck_id, "text": out, "base_sha256": sha})
        after, _ = apply_op(op, profile, f"save {deck.title}", _deck_refused(deck_id, deck.title, profile))
        # As stored: kit.set may place a kit line elsewhere than the page's text did.
        new_sha = _held_sha(after, deck_id, decks.text_sha(out))
    shown, about = _warnings_json(draft.warnings, draft.about)
    return {"saved": True, "id": deck_id, "title": deck.title, "sha256": new_sha, "changed": out != stored.text,
            "marked": deck.changed_on if changes["decklist"] else None,
            "unmarked": bool(mark_current and before.changed_on),
            "bracket": bracket, "warnings": shown, "warning_cards": about,
            "deck": edit_view(deck_id)}


def _with_prose(out, prose, deck, slug, kind, path):
    """out (a deck's rendered text) with its write-up replaced (drafts.with_prose); ApiError 400 when the new
    text would read differently anywhere but the write-up (its lists, table, header or marker)."""
    from decklab.lib.decks import legacy_alternative
    text = drafts.with_prose(out, prose, deck.newline)
    if text == out:
        return out
    try:
        was = decks.parse_deck(out.encode("utf-8"), slug, kind, path, deck.space)
        now = decks.parse_deck(text.encode("utf-8"), slug, kind, path, deck.space)
        legacy_alternative.require_unchanged(was, now)
    except (decks.DeckFileError, ValueError) as e:
        raise ApiError(400, f"The write-up can't be saved: {_public(e)}") from None
    same = lambda d: (d.title, d.fields, d.target, d.owned, d.considering, d.rows, d.total, d.changed_on,  # noqa: E731
                      d.prices)
    if same(was) != same(now):
        raise ApiError(400, "The write-up can't be saved: it would change how the deck's lists, table or header "
                            "are read")
    return text


def create_deck(body):
    """POST /api/decks {"profile", "title", "kind" | "from", "space"?, "fields"?, "lists"?}: a new deck.

    From scratch ("kind": casual or commander) or "Save as a new deck" from
    any visible library deck ("from"; the kind follows it). A proposed edit supplies
    its source list in from_version (target or owned) so existing printings are preserved.
    Its new idea gets its own notes. lists holds only "target" (default: the source's
    list, or empty). fields: archetype, status (default idea), sleeves and deck_box (a building or
    built deck's: an accessory id, or free text) and, for Commander, target_bracket
    (default 2). space (lib/spaces.py) is whose deck it is: "home" or a
    person's space (ApiError 404 for one config.json doesn't list); by
    default the profile's own (drafts._new_space). A member may create only
    in the collection they manage. Its sleeves and box come from that collection,
    and its id is
    "<space>/<kind>/<slug>". The slug comes from the title
    (decks.title_slug); one taken by a deck of either kind in the space is
    ApiError 409 with "conflict". The text is saved as "new deck <Title>" (deck.create).
    Returns created, id, title, sha256, bracket, warnings, warning_cards and the editor view."""
    data = _parse_body(body)
    profile = _writer(data)
    _keys(data, ("profile", "title"), ("kind", "from", "from_version", "space", "fields", "lists"))
    # A copied proposal can later be made public separately from the deck it was tried on.
    return write_new_deck(plan_new_deck(data, profile, notes="" if "from_version" in data else None))


def plan_new_deck(data, profile, notes=None):
    """Everything create_deck checks before it saves, for data (its body,
    parsed) by profile: ApiError for a refusal or a draft with blocks.
    Returns the plan write_new_deck() takes. notes: the new deck's Notes
    section, instead of create_deck's "Started in Deck Lab ..." line."""
    space = drafts._new_space(data, profile)
    require_sees_space(space, profile)
    guard.require(profile, "deck.create", {"space": space})
    _require_cards()
    kind, source, summary = _new_source(data)
    draft = drafts._read_draft(data, kind, source=source, space=space)
    title = data["title"]
    # Invisible characters (a zero-width space, a bidi override) are dropped first,
    # so a title of nothing else is empty, and the text, slug and message agree.
    title = decks.clean_title(title) if isinstance(title, str) and not _CONTROL_RE.search(title) else None
    if not title or len(title) > MAX_TITLE:
        draft.block(f"The title must be one line of 1-{MAX_TITLE} characters", field="title")
        title, slug = "", ""
    else:
        slug = decks.title_slug(title)
        if not decks.valid_slug(slug):
            draft.block("The title needs some letters or digits for the deck's name (and can't be a Windows "
                        "device name such as con or aux)", field="title")
    if draft.lists["target"] is None:
        draft.lists["target"] = decks.clean_sections(source)
    draft.fields = fields = _new_fields(draft, kind)
    if guard.accessories_changed(None, fields):
        guard.require_kit_choice(profile, {"space": space}, fields)
    bracket = _rule_warnings(draft, None)
    if draft.blocks:
        raise _blocks_error(draft.blocks)
    header = [("Format", decks.FORMATS[kind])]
    if fields.get("archetype"):
        header.append(("Archetype", fields["archetype"]))
    header.append(("Status", fields["status"]))
    if kind == "commander":
        name = _bracket_names().get(fields["target_bracket"])
        header.append(("Target bracket", f"{fields['target_bracket']} ({name})" if name else
                       str(fields["target_bracket"])))
    if fields.get("sleeves"):
        header.append(("Sleeves", fields["sleeves"]))
    if fields.get("deck_box"):
        header.append(("Deck box", fields["deck_box"]))
    if notes is None:
        notes = (f"Started in Deck Lab on {_today()} by {profile['name']}, from {summary['title']}."
                 if summary else "")
    try:        # the text, made now so a caller saves nothing else before a refusal
        deck = decks.parse_deck(decks.new_deck_text(title, kind, header, draft.lists["target"], notes=notes)
                                .encode("utf-8"), slug, kind, decks.deck_path(kind, slug, space), space)
    except (decks.DeckFileError, ValueError) as e:
        raise ApiError(400, f"The deck can't be created: {_public(e)}") from None
    return {"profile": profile, "space": space, "kind": kind, "title": title, "slug": slug, "deck": deck,
            "draft": draft, "bracket": bracket}


# The 403 for a new deck in a space whose decks the viewer can't see (E10-S30).
HIDDEN_SPACE = guard.HIDDEN_SPACE


def require_sees_space(space, profile=False):
    """ApiError 403 (HIDDEN_SPACE) unless profile (the request's viewer by default) may see
    space's decks (guard.sees_deck, no admin override, E10-S30): checked before deck.create
    and before the name is looked up, so a new deck's 409 never tells whether a hidden deck
    has that name, and nothing is saved that its maker couldn't then open."""
    if not guard.sees_deck({"space": space}, profile):
        raise ApiError(403, HIDDEN_SPACE)


def _taken(slug, existing):
    """The 409 for a new deck whose name another deck of the space has."""
    return ApiError(409, f"There's already a deck called {slug} ({existing}): pick another title.",
                    conflict={"reason": "exists", "id": existing})


def check_free(plan):
    """ApiError 409 (_taken) when the plan's slug is taken in its space, by a deck of either
    kind (compared without case; deck.create checks again as it saves)."""
    existing = decks.existing_deck_id(plan["slug"], plan["space"])
    if existing:
        raise _taken(plan["slug"], existing)


def new_deck_text(plan):
    """The new deck id and text, ready for its atomic write."""
    space, kind, slug, deck = (plan[k] for k in ("space", "kind", "slug", "deck"))
    try:
        text = decks.render_deck_file(deck)
    except (decks.DeckFileError, ValueError) as e:
        raise ApiError(400, f"The deck can't be created: {_public(e)}") from None
    return spaces.join_deck_id(space, kind, slug), text


def new_deck_refused(plan):
    """apply_op's refused for an operation creating plan's deck: a name taken meanwhile is 409
    (_taken)."""
    def refused(e):
        if isinstance(e, ops_decks.DeckRefused) and e.reason == "exists":
            return _taken(plan["slug"], e.ids[0] if e.ids else plan["slug"])
        return None
    return refused


def created_answer(plan, deck_id, text, warnings=None):
    """create_deck's answer for the deck just saved."""
    warnings = list(warnings or [])
    draft = plan["draft"]
    shown, about = _warnings_json(draft.warnings + warnings, draft.about)
    return {"created": True, "id": deck_id, "title": plan["title"], "sha256": decks.text_sha(text),
            "bracket": plan["bracket"], "warnings": shown, "warning_cards": about,
            "deck": edit_view(deck_id)}


def write_new_deck(plan):
    """Save the deck plan_new_deck() planned (deck.create, "new deck <Title>"): create_deck's
    answer."""
    check_free(plan)
    deck_id, text = new_deck_text(plan)
    apply_op(inventory.Op("deck.create", {"space": plan["space"], "kind": plan["kind"], "slug": plan["slug"],
                                          "text": text, "owners": guard.accessory_owners(plan["profile"])}),
             plan["profile"], f"new deck {plan['title']}", new_deck_refused(plan))
    return created_answer(plan, deck_id, text)
