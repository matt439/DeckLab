"""The normaliser for the committed reader goldens (decklab/tests/fixtures/inventory_goldens),
kept from phase 4's gate (decklab/db/gate_p4.py until phase 5b retired the gates), with the
receipt-preview refresh plan and the other items golden_dump.deck_items asks this module for.

EXPECTED_P4 is the fixed list of differences phase 4's areas make on purpose, each a function run
on both dumps (the golden and this checkout's) before compare(), so the golden is never recorded
again or edited by hand for them: an area may only make the differences listed here.
- "no-git": deck saves no longer commit to git (R1, R8), so the "uncommitted", "commit_pending",
  "commit" and "committed" fields of the deck pages, the editor, the library and the Accessories
  page are dropped.
- "deck-ids": the pages name a deck by its id, not its file (R8): a "source" that's a deck file's
  path (magic/decks/<kind>/<slug>.md, magic/people/<id>/decks/<kind>/<slug>.md) becomes the id.
- "hidden-inventory": a viewer who can't see a deck's space's inventory (permissions.
  sees_inventory) sees no owned, missing or on-the-way counts, token chips, substitute
  availability or owned-vs-needed table (R6d): those fields of their deck pages, library entries
  and editor views are dropped.
- "per-viewer-accessory-token": the Accessories page's list token is worked out over only the
  rows the viewer may see (R6b), so a profile's view "sha256" is dropped; the local viewer's
  (everything) is still compared.

EXPECTED_P5 is phase 5's (normalise() applies it after EXPECTED_P4), for the goldens recorded by
older code (the committed tests/fixtures/inventory_goldens):
- "deck-id-messages": every message names a deck by its id, not its file: a deck file's path
  (DECK_PATH_IN) anywhere in a string value (never a key: deck_table's are the gate's own) becomes
  the id, as "deck-ids" does for a whole "source" ("magic/decks/casual/broken.md can't be read: ..."
  becomes "casual/broken can't be read: ..."). A bare "<slug>.md" (the deck-table refresh's own
  refusals) names no space, so it can't be mapped; no kept golden has one.
- "phase-5-wording": the advice and file names phase 5 reworded (phase5_wording(): the pool's
  "move the order file" and "set its status to owned" advice, "fix it by hand", "no deck file",
  a product order's "Change it by hand", the collection import's and the home-only accessories'
  file names, the editor's "The file has", the deck page's token line and the Tokens page's
  re-sort note; E11-S12's row-parse problems, status rows, product and payload paths) become
  the new words.
- "ui-additions": the fields the UI redesign added to the page answers (ui_additions()): a deck's
  "cover", "colors", "revision", "cover_card" and "edited" in the library and the deck page, the
  packing plan's "cards", a wishlist entry's "source_deck" and "short_in" (E5-S30) and the wishlist
  view's "short_warnings" (E5-S30) are dropped.
- "stat-source-defaults": E1-S30 adds per-colour land-source totals for Compare. Only a complete
  all-zero map in a deck-view stats answer with no land sources is dropped. Nonzero, malformed
  maps and every existing stat still compare; test_stats checks real counts independently.
- "card-reference-urls": E1-S31 adds outbound reference URLs to public card projections. Only
  exact expected URLs in that full card shape are dropped; malformed links and all card data compare.
- "kit-editability": E10-S33 adds Boolean summary.kit.editable to deck-view answers so public
  kit readers get no Choose controls. Only that exact additive field is dropped; every kit value,
  warning and other editable field still compares. test_golden_kit_editability checks this boundary
  and verifies the real kit projection for its owner and a public reader.
- "shared-sleeves": several holders may use one sleeve design since E8-S20 (shared_sleeves()):
  the kit warnings and accessories check problems about a design or colour another holder has are
  dropped, the built-without-sleeves warning loses "(no two built decks share a colour)", and a
  kit's "shared_with" and the packing plan's "sleeve_notes" are dropped.
- "incoming-sources": E6-S03 adds source identities and ordered/preordered status to the pool,
  owned-vs-needed rows and their API labels. Only the new "incoming_sources" fields are dropped;
  the legacy labels and all counts still compare unchanged. test_api_incoming checks the new
  fields, their allocated quantities, snapshot consistency and inventory privacy.
- "assembly-completion": the builder now saves assembled decks, so its old plan-only note
  becomes the current note. The new plan and per-deck "completion" metadata and per-deck
  "finishes" are dropped only within assembly answers. test_assembly_completion and
  test_assembly_finishes cover these additions, including the snapshot-dependent fingerprint.
- "assembly-progress": E4-S02 saves shared checks. The note names shared progress and the
  additive token task hashes are dropped only from assembly answers; test_assembly_token_keys
  covers their physical identity rules independently.
- "usual-opponents": E4-S22 adds reciprocal opponent links to deck pages, library summaries
  and packing choices, plus a synthetic-pairing lookup on the library and packing answers.
  Only that new API metadata is dropped. test_opponents checks its values, same-space and
  visibility rules, header preservation, save races and audited database writes separately.
- "stand-in-defaults": E4-S21 adds physical-marker projections. Only empty deck mappings and
  holder warnings, and assembly metadata without saved mappings, retirements or warnings are
  dropped. Logical totals and shortages are dropped only when they duplicate the legacy
  totals and steps; every previous allocation field still compares. test_standins and the
  assembly stand-in tests cover saved mappings, physical allocation and inventory privacy.
- "rename-defaults": E1-S19 adds a library revision token and packing rename generations.
  Only the library index's token and a packing plan's consistent all-zero generation fields
  are dropped. Nonzero generations, mismatched maps, aliases and every allocation/privacy field
  still compare; test_golden_rename_defaults checks this boundary, while the rename tests check
  old links, immutable history and generation changes independently.
- "assembly-section-defaults": E4-S24/E5-S23 add optional sideboard recipes and physical-build
  projections. Only consistent implicit whole-list selections with no physical snapshot key,
  empty known-version sideboard choices (or choices matching already-compared deck sections),
  matching whole-list scope counts, empty retained intent
  and unchanged full-build projections matching existing summary counts are dropped. Explicit
  recipes, partial builds, snapshot keys, remaining intent, malformed metadata and every legacy
  allocation still compare. test_section_goldens checks this boundary independently; the section,
  assembled-model and intent tests cover the new behavior.
- "swap-defaults": E2-S07 adds deck_view's "swaps", the swaps a saved Play-now list makes,
  worked out from the two lists and the Substitutes prose the goldens already compare. Only that
  new key is dropped; test_swaps_core and test_swaps_api check its values and privacy.
- "considering-defaults": E2-S23 adds deck_view's "considering", a deck text's Considering list.
  No golden deck has one, so only an absent list (None) or an empty one is dropped; a list with
  cards still compares. test_deck_considering checks its values and privacy.
- "box-label-defaults": E8-S21 adds deck_view's "box_label" on an intact product's deck pages,
  for home-records viewers: the product's name, colours, link and decks, worked out from the
  product list the goldens already compare. Only that new key is dropped; test_product_label
  checks its values and privacy.
- "assembly-colors": packing participants carry the Planned/library "colors" already in their
  deck summaries. Only that new key is dropped from assembly answers; test_assembly_colors
  checks its values and privacy.
- "assembly-token-pictures": Build decks' token tiles add picture fields to the plan's token cards
  and the card or stand-in each need shows, and its shared-tokens note was shortened. Only those
  keys are dropped from assembly answers; test_assembly_tokens checks the pictures and that packing
  keys don't change.
- "storage-location-defaults": E8-S22 adds the packing plan's "storage_locations", where the
  cards it pulls from storage or puts back are kept. No golden collection records a location, so
  only an answer with none ({"ready": true, "cards": {}}) is dropped; a recorded location still
  compares. test_collection_locations checks its values. E8-S25 slice 5 adds the plan's
  "storage_order"; no golden scenario saves a storage setup, so only home's built-in box's
  (BUILT_IN_ORDER: {"rule": "colour-type", "container": "Storage box", "sleeved": False, "sections":
  its rows' groups}, slices 6 and 7; one container, so no slice 7 "containers") is dropped. test_assembly_storage_order
  checks its values.
- "played-defaults": E1-S27 adds each library summary's "played" (when it was last played at
  home and its games). No golden scenario records a game, so only the no-games answer
  ({"last": None, "games": 0}) or the unread one (None) is dropped from decks_index summaries;
  a recorded game still compares. test_library_played checks its values. Its second slice adds
  deck_view's "played" too, dropped only as {"last": None, "games": 0, "since": None} or None
  (E11-S61's "can_record" and the exact empty pod counts beside it ignored).
- "keep-rule-defaults": E4-S09 adds deck_view's "keep_rule" (the practice games' keep rule, the
  same constant for every deck and viewer) and each Deck line's "keep_land"; both are dropped
  (test_keep_rule checks their values).
- "departed-defaults": E2-S27 adds deck_view's guide "departed", the cards its How to play guide
  names that have left the deck. No golden deck's guide names a former card, so only the empty
  answer ({"names": [], "count": 0}) or the unread one (None) is dropped; a departed card still
  compares. test_guide_departed checks its values and privacy.
- "counter-defaults": E7-S24 adds deck_view's tokens "counters", the counters and dice the
  list's cards call for (read from their text, never from the inventory). No golden deck's
  cards use any, so only the empty answer ({"needs": [], "note": counters.NOTE}) is dropped; a
  deck with a counter still compares. test_token_counters checks its values and privacy. Its
  second slice adds the counters' "owned" (whether owned dice and counters cover them); no golden
  space records any, so the empty answer with no items owned is dropped the same way
  (test_dice_counters checks it).
- "opponent-token-defaults": E7-S23 adds the library summaries' tokens "opponent", the tokens
  only the opponent gets (read from the cards' text) that no card covers, counted apart from
  "none", "differs" and "incoming". No golden deck's cards give a token away, so only the empty
  answer ([]) is dropped; a deck with one still compares. test_token_sides checks its values.
- "token-peak-defaults": E7-S08 adds deck_view's tokens "forge" and each counted need's "forge",
  suggested token counts read from the list's saved Forge results (as "practice" and "matchups",
  which the dump already leaves out, never the inventory). Only those two keys are dropped; every
  other token field still compares. test_token_peaks checks their values and privacy.
- "category-defaults": E2-S24 adds DeckLine.category, the builder's own category on a decklist
  line, so a line dumped as a whole object ({quantity, name, set, number, finish}) gains
  "category". Only a None category on exactly such an object is dropped: a line with a
  category, and every other field, still compares. test_deck_categories checks the categories.
- "role-target-defaults": E9-S26 adds deck_view's stats "role_targets", the Command Zone
  template's Commander role targets beside the list's counts. Constructed decks answer None,
  and no golden deck is a Commander deck, so only None is dropped; a Commander deck's targets
  still compare. test_role_targets checks its values. E9-S35's stats "answers" (what a Commander
  deck can answer) is None for constructed decks the same way and dropped only then
  (test_stats_answers checks it).
- "absent-shop-prices": E5-S08 adds an explicit missing-card shop check to deck Prices. Only
  the exact typed 15-field not-checked default is dropped from positive integer shortfalls
  in synthetic home deck_view answers: the raw script, the exact local-script sentinel and
  configured home profiles. Covered rows, members/outside viewers, other paths and all saved,
  malformed or additional facts still compare. test_golden_shop_prices checks this boundary;
  deck shop-price tests separately check production prices and permissions.
- "listed-printings": E5-S31 adds the listed printing's price beside the cheapest to deck pages'
  live owned-vs-needed rows (and the gate's owned_vs_needed_priced). Only the additive row fields listed_printing, listed_finish,
  listed_aud_each, listed_aud_missing and listed_material and the totals' as_listed and
  aud_missing_as_listed are dropped; every count, cheapest price and label still compares.
  test_listed_prices checks the fields themselves.
- "owned-printings": E2-S30 adds which printing the space has of a card whose Planned list names
  one to the same live rows (deck pages, and the gate's owned_vs_needed with and without prices).
  Only the additive row fields own_printing, own_printing_label, own_printing_more and
  own_printing_on_the_way are dropped; every count, price and label still compares.
  test_listed_owned_printings checks the fields themselves.
- "trial-defaults": E3-S39 adds a deck summary's "trial" (the precon file of a trial deck);
  only a None "trial" is dropped (trial_defaults()), so a golden still compares every other field.
- "building-holders": a deck being built may hold kit (building_holders()): the scan's and the
  Accessories page's additive holder "status", building decks holding no kit there, and the need
  of a building deck page's kit holding none (now its Planned list's) are dropped.
"""
import copy
import re
import urllib.parse

from decklab.lib import config
from decklab.tests import golden_dump as gate
from decklab.tests import golden_shop_prices

LOCAL = "(local)"                    # the viewer key of a request on the home network naming nobody
RECEIVED_ON = "2026-12-31"           # the date a receipt preview receives every pending component on
NO_GIT = ("uncommitted", "commit_pending", "commit", "committed")
HIDDEN_PAGE = ("owned", "table", "tokens")
HIDDEN_INDEX = ("missing", "on_the_way", "availability_confirmed", "tokens")
HIDDEN_EDIT = ("table",)
# Build decks' storage_order for home's built-in box (E8-S25 slices 5-7), dropped as a default.
BUILT_IN_ORDER = {"rule": "colour-type", "container": "Storage box", "sleeved": False,
                  "sections": {"creatures": "Row 1", "spells": "Row 2", "lands": "Row 3", "tokens": "Row 4"}}
BUILT_IN_SECTION_ORDER = {**BUILT_IN_ORDER, "section_order": ["Row 1", "Row 2", "Row 3", "Row 4"]}
DECK_ITEMS = ("list_decks", "beginner_box_pairings", "load_deck", "decks_index", "deck_view", "assembly",
              "by_viewer", "accessories", "accessories_p4")
DECK_PATH = re.compile(r"^magic/(?:people/([a-z0-9]+(?:-[a-z0-9]+)*)/)?decks/(casual|commander)/([^/]+)\.md$")
# A deck file's path inside a message (also after golden_dump._plain's <ROOT>/ for a tree outside the repo).
DECK_PATH_IN = re.compile(r"(?:<ROOT>/)?magic/(?:people/([a-z0-9]+(?:-[a-z0-9]+)*)/)?decks/(casual|commander)/"
                          r"([^/\s:'\"()]+)\.md")


# ------------------------------------------------------------------ the normaliser (H1)

def _drop_keys(value, keys):
    if isinstance(value, dict):
        for key in keys:
            value.pop(key, None)
        for item in value.values():
            _drop_keys(item, keys)
    elif isinstance(value, list):
        for item in value:
            _drop_keys(item, keys)


def deck_id_of(path):
    """The deck id a deck file's repo path names, or None."""
    m = DECK_PATH.match(path) if isinstance(path, str) else None
    if m is None:
        return None
    space, kind, slug = m.groups()
    return f"{kind}/{slug}" if space is None else f"{space}/{kind}/{slug}"


def _deck_sources(value):
    if isinstance(value, dict):
        found = deck_id_of(value.get("source"))
        if found is not None:
            value["source"] = found
        for item in value.values():
            _deck_sources(item)
    elif isinstance(value, list):
        for item in value:
            _deck_sources(item)


def no_git(dump):
    for key in DECK_ITEMS:
        _drop_keys(dump.get(key), NO_GIT)


def deck_ids(dump):
    for key in DECK_ITEMS:
        _deck_sources(dump.get(key))


def _space_of(deck_id):
    parts = deck_id.split("/")
    return parts[0] if len(parts) == 3 and parts[0] not in ("product", "pairing") else "home"


def _profiles():
    from decklab.lib import profiles as profile_list
    try:
        return {p["id"]: p for p in profile_list.read(config.load())}
    except (OSError, ValueError):
        return {}


def hidden_inventory(dump):
    from decklab.lib import permissions
    profiles = _profiles()
    for viewer, mine in (dump.get("by_viewer") or {}).items():
        if not isinstance(mine, dict):
            continue
        profile = None if viewer == LOCAL else profiles.get(viewer)

        def sees(space):
            return permissions.sees_inventory(profile, space, script=viewer == LOCAL)

        for key, view in (mine.get("deck_view") or {}).items():
            if isinstance(view, dict) and not sees(_space_of(key.rsplit("@", 1)[0])):
                for field in HIDDEN_PAGE:
                    view.pop(field, None)
        index = mine.get("decks_index")
        for entry in (index.get("decks") or []) if isinstance(index, dict) else []:
            if isinstance(entry, dict) and not sees(entry.get("space") or "home"):
                for field in HIDDEN_INDEX:
                    entry.pop(field, None)
        for deck_id, view in (mine.get("edit_view") or {}).items():
            if isinstance(view, dict) and not sees(_space_of(deck_id)):
                for field in HIDDEN_EDIT:
                    view.pop(field, None)


def per_viewer_accessory_token(dump):
    for viewer, mine in ((dump.get("accessories_p4") or {}).get("by_viewer") or {}).items():
        view = mine.get("view") if isinstance(mine, dict) else None
        if viewer != LOCAL and isinstance(view, dict):
            view.pop("sha256", None)


def _rewrite_strings(value, fn, skip=()):
    """value with fn applied to every string in it, dict keys left alone, and so are the values of
    the keys in skip (in place for a dict or list; returns the result)."""
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, dict):
        for key, item in value.items():
            if key not in skip:
                value[key] = _rewrite_strings(item, fn, skip)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            value[i] = _rewrite_strings(item, fn, skip)
    return value


def _id_for(m):
    space, kind, slug = m.groups()
    return f"{kind}/{slug}" if space is None else f"{space}/{kind}/{slug}"


def deck_id_messages(dump):
    # A "source" is "deck-ids"' in the deck items; elsewhere it's data (a watchlist row's), kept.
    _rewrite_strings(dump, lambda text: DECK_PATH_IN.sub(_id_for, text) if ".md" in text else text,
                     skip=("source",))


def _words(text):
    """A re.sub replacement that puts text in as it is (no group references)."""
    return lambda _: text


def _token_cards(space):
    """How E11-S12 names a space's token cards (tokens.label_for's words; space None: home's)."""
    return "the home token cards" if space is None else f"{space}'s token cards"


def phase5_wording():
    """[(the old words as a compiled pattern, the new words as re.sub's replacement)]: what
    "phase-5-wording" rewrites, with the new words from this checkout's code (imported here, not at the top: record() runs this module over older
    code, which hasn't these names)."""
    from decklab.lib import pool
    from decklab.lib.inventory import rules
    from decklab.lib.tokens import ops as token_ops
    merged = r"is already in collection\.csv; if it has arrived and been merged, (?:move the order file to " \
             r"orders/received/|set its status to owned in products/status\.csv), or its cards count twice"
    return [
        (re.compile(merged),
         _words(f"is already in the collection; if it has arrived and been merged, {pool.RECEIVE_IT}, or its "
                f"cards count twice")),
        (re.compile(r"; fix it by hand"), _words(rules.UNTIL_PUT_RIGHT)),
        (re.compile(r"\b([Nn])o deck file (?=[a-z0-9])"), r"\1o deck "),
        (re.compile(r"\(its card list and status row stay\)\. Change it by hand\."),
         _words("(its card list and status row stay). There's no command yet to change or remove a pending "
                "product.")),
        (re.compile(r"Deckbox or collection\.csv export"), _words("Deckbox or collection-columns export")),
        (re.compile(r"^The file has (?=no fenced decklist block)"), _words("The deck has ")),
        (re.compile(r"\((?:magic/)?accessories\.csv is home's\)"), _words("(the accessories are home's)")),
        (re.compile(r"^tokens\.csv line (\d+) couldn't be read; see the Tokens page$"),
         r"Token cards line \1 couldn't be read; see the Tokens page"),
        (re.compile(r"^Also sorted magic/tokens\.csv into the standard order \(no other row changed\)$"),
         _words(token_ops.RESORTED)),
        # E11-S12: the database's words for token rows and products, not the old files'.
        (re.compile(r"^magic/(?:people/([a-z0-9-]+)/)?tokens\.csv: not in the standard order; the next Tokens "
                    r"page save sorts it$"),
         lambda m: f"{_token_cards(m.group(1)).capitalize()} aren't in the standard order; the next Tokens "
                   f"page save sorts them"),
        (re.compile(r"^magic/(?:people/([a-z0-9-]+)/)?tokens\.csv line (\d+): "),
         lambda m: f"Row {int(m.group(2)) - 1} of {_token_cards(m.group(1))}: "),
        (re.compile(r"products/status\.csv lists ([a-z0-9][a-z0-9-]*)\.csv, which isn't in magic/products/"),
         r"Product \1 has a status but no card list, so it isn't counted"),
        (re.compile(r"\b([a-z0-9][a-z0-9-]*)\.csv isn't in products/status\.csv, so it counts as owned and not "
                    r"intact"),
         r"Product \1 has no status, so it counts as owned and not intact"),
        # E11-S12, the row-parse problems and the product and payload paths: a row by its number
        # (the old line less the header's), a status row by its product, a payload by its order.
        (re.compile(r"\bstatus\.csv line \d+: ([a-z0-9][a-z0-9-]*)\.csv has status "), r"Product \1's status is "),
        (re.compile(r"\bstatus\.csv line \d+: ([a-z0-9][a-z0-9-]*)\.csv has sleeves or a deck box but isn't "),
         r"Product \1's status has sleeves or a deck box but the product isn't "),
        (re.compile(r"\bstatus\.csv line \d+: ([a-z0-9][a-z0-9-]*)\.csv has "), r"Product \1's status has "),
        (re.compile(r"(?:magic/)?products/status\.csv is missing"), _words("The products' status list is missing")),
        (re.compile(r"\b(?:magic/(?:people/([a-z0-9-]+)/)?)?collection\.csv line (\d+): "),
         lambda m: f"Row {int(m.group(2)) - 1} of {_owner(m.group(1))} collection: "),
        (re.compile(r"\bmagic/products/([a-z0-9][a-z0-9-]*)\.csv(?= can't be read)"), r"Product \1's card list"),
        (re.compile(r"\bmagic/products/([a-z0-9][a-z0-9-]*)\.csv: "), r"Product \1: "),
        (re.compile(r"\b([a-z0-9][a-z0-9-]*)\.csv line (\d+): "),
         lambda m: f"Row {int(m.group(2)) - 1} of product {m.group(1)}'s card list: "),
        (re.compile(r"\bmagic/orders/(tokens/)?(?:(received|cancelled)/)?([a-z0-9][a-z0-9-]*)\.csv"
                    r"(?=: missing order record| can't be read)"), _payload_words),
    ]


def _owner(space):
    """E11-S12's owner words for a space's collection (space None: home's)."""
    return "the home" if space is None else f"{space}'s"


def _payload_words(m):
    """E11-S12's words for an old payload path (paths.describe's): "Order x's received cards",
    capitalised where it starts a message or a "; "- or ": "-separated part of one."""
    starts = m.start() == 0 or m.string[m.start() - 2:m.start()] in ("; ", ": ")
    state = f"{m.group(2)} " if m.group(2) else ""
    return f"{'O' if starts else 'o'}rder {m.group(3)}'s {state}{'token cards' if m.group(1) else 'cards'}"


def phase5_reworded(dump):
    wording = phase5_wording()

    def fix(text):
        for pattern, new in wording:
            text = pattern.sub(new, text)
        return text

    _rewrite_strings(dump, fix)


# The page answers' fields the UI redesign (stage 2, 2026-10) added; nothing they already had changed.
UI_SUMMARY = ("cover", "colors", "revision", "cover_card", "edited")


def ui_additions(dump):
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        if not isinstance(mine, dict):
            continue
        for entry in mine.get("list_decks") or [] if isinstance(mine.get("list_decks"), list) else []:
            if isinstance(entry, dict):
                entry.pop("cover_card", None)
        index = mine.get("decks_index")
        for entry in (index.get("decks") or []) if isinstance(index, dict) else []:
            if isinstance(entry, dict):
                for field in UI_SUMMARY:
                    entry.pop(field, None)
        for view in (mine.get("deck_view") or {}).values() if isinstance(mine.get("deck_view"), dict) else []:
            summary = view.get("summary") if isinstance(view, dict) else None
            if isinstance(summary, dict):
                for field in UI_SUMMARY:
                    summary.pop(field, None)
        for answer in (mine.get("assembly") or {}).values() if isinstance(mine.get("assembly"), dict) else []:
            if isinstance(answer, dict):
                answer.pop("cards", None)
        for view in (mine.get("wishlist_view") or {}).values() if isinstance(mine.get("wishlist_view"), dict) else []:
            for entry in (view.get("entries") or []) if isinstance(view, dict) else []:
                if isinstance(entry, dict):
                    entry.pop("source_deck", None)
                    entry.pop("short_in", None)         # E5-S30: the owner's decks short of the card
            if isinstance(view, dict):
                view.pop("short_warnings", None)    # E5-S30: why the decks short of them can't be said


def kit_editability(dump):
    """Only additive Boolean kit permissions on the deck page and accessory holder choices."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        if not isinstance(mine, dict):
            continue
        views = mine.get("deck_view")
        for view in views.values() if isinstance(views, dict) else []:
            summary = view.get("summary") if isinstance(view, dict) else None
            kit = summary.get("kit") if isinstance(summary, dict) else None
            if isinstance(kit, dict) and type(kit.get("editable")) is bool:
                kit.pop("editable")
    for mine in ((dump.get("accessories_p4") or {}).get("by_viewer") or {}).values():
        view = mine.get("view") if isinstance(mine, dict) else None
        for holder in (view.get("holders_options") or []) if isinstance(view, dict) else []:
            if isinstance(holder, dict) and type(holder.get("editable")) is bool:
                holder.pop("editable")


# The warnings and check problems the one-holder sleeves rule gave (E8-S20 dropped the rule), and
# the built-without-sleeves warning's old ending.
_ONE_HOLDER = re.compile(r"sleeves are (?:also )?recorded for .+: one design belongs to one deck"
                         r"|sleeves too: no two built decks share a colour"
                         r"|^.+ have .+ sleeves: no two built decks share a colour$")
_NO_SLEEVES_OLD = " (no two built decks share a colour)"


def shared_sleeves(dump):
    """"shared-sleeves": E8-S20 lets several holders use one sleeve design (Matt's decision of
    2026-10-13), so the warnings and problems about a shared design or colour are dropped from
    every list of strings, the built-without-sleeves warning loses its "(no two built decks share
    a colour)", a kit's "shared_with" (the other holders in its sleeves) and the packing plan's
    "sleeve_notes" are dropped."""
    def walk(value):
        if isinstance(value, dict):
            if "need" in value and "short" in value and "warnings" in value:
                value.pop("shared_with", None)          # a kit (accessories.kit)
            if "decks" in value and "token_plan" in value:
                value.pop("sleeve_notes", None)         # a packing plan answer
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            value[:] = [item for item in value if not (isinstance(item, str) and _ONE_HOLDER.search(item))]
            for i, item in enumerate(value):
                if isinstance(item, str) and item.endswith(_NO_SLEEVES_OLD):
                    value[i] = item[:-len(_NO_SLEEVES_OLD)]
                else:
                    walk(item)
    walk(dump)


def incoming_sources(dump):
    """E6-S03's additive metadata, absent from the historical reader snapshots."""
    _drop_keys(dump, ("incoming_sources",))


def assembly_completion(dump):
    """Builder additions from 2026-10-14; preserve every pre-existing allocation field."""
    old_note = ("This is a plan. Other built decks stay reserved. "
                "Nothing is moved, marked built or written to inventory.")
    new_note = ("Checking cards keeps progress in this browser. Mark as built saves the assembled lists; "
                "other built decks stay reserved.")
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        if not isinstance(mine, dict):
            continue
        plans = mine.get("assembly")
        for plan in plans.values() if isinstance(plans, dict) else []:
            if not isinstance(plan, dict):
                continue
            plan.pop("completion", None)
            if plan.get("note") == old_note:
                plan["note"] = new_note
            for deck in plan.get("decks") or []:
                if isinstance(deck, dict):
                    deck.pop("completion", None)
                    deck.pop("finishes", None)


def assembly_progress(dump):
    """E4-S02's additive task hashes and shared-progress wording; allocations stay unchanged."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        plans = mine.get("assembly") if isinstance(mine, dict) else None
        for plan in plans.values() if isinstance(plans, dict) else []:
            if not isinstance(plan, dict):
                continue
            if isinstance(plan.get("note"), str):
                plan["note"] = plan["note"].replace("keeps progress in this browser", "saves shared progress")
            for deck in plan.get("decks") or []:
                for need in (deck.get("tokens") or {}).get("needs", []):
                    need.pop("packing_key", None)


def usual_opponents(dump):
    """E4-S22's additive links; keep every legacy deck count, choice and packing allocation."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        if not isinstance(mine, dict):
            continue
        index = mine.get("decks_index")
        if isinstance(index, dict):
            index.pop("usual_opponents", None)
            for summary in index.get("decks") or []:
                if isinstance(summary, dict):
                    summary.pop("usual_opponents", None)
        views = mine.get("deck_view")
        for view in views.values() if isinstance(views, dict) else []:
            if isinstance(view, dict):
                view.pop("usual_opponents", None)
                if isinstance(view.get("summary"), dict):
                    view["summary"].pop("usual_opponents", None)
        plans = mine.get("assembly")
        for plan in plans.values() if isinstance(plans, dict) else []:
            if isinstance(plan, dict):
                plan.pop("usual_opponents", None)
                for choice in plan.get("choices") or []:
                    if isinstance(choice, dict):
                        choice.pop("usual_opponents", None)


def standin_defaults(dump):
    """Ignore only E4-S21's no-marker projections, retaining discrepancies and saved evidence."""
    plan_fields = {"version", "rows", "choices", "needs", "candidates", "retired", "warnings", "editable", "sha256"}
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        if not isinstance(mine, dict):
            continue
        pools = mine.get("pools")
        for pool in pools.values() if isinstance(pools, dict) else []:
            for holder in pool.get("in_use") or [] if isinstance(pool, dict) else []:
                if isinstance(holder, dict) and holder.get("standin_warnings") == []:
                    holder.pop("standin_warnings")
        views = mine.get("deck_view")
        for view in views.values() if isinstance(views, dict) else []:
            if not isinstance(view, dict):
                continue
            projection = view.get("standins")
            if projection is None or projection == {"version": view.get("version"), "rows": [], "warnings": []}:
                view.pop("standins", None)
        plans = mine.get("assembly")
        for plan in plans.values() if isinstance(plans, dict) else []:
            if not isinstance(plan, dict):
                continue
            if isinstance(plan.get("totals"), dict) and plan.get("logical_totals") == plan["totals"]:
                plan.pop("logical_totals", None)
            for deck in plan.get("decks") or []:
                if not isinstance(deck, dict):
                    continue
                steps = deck.get("steps")
                if isinstance(steps, list) and all(isinstance(step, dict) and
                        {"name", "waiting", "missing"} <= step.keys() for step in steps):
                    shortages = [{key: step[key] for key in ("name", "waiting", "missing")}
                                 for step in steps if step["waiting"] or step["missing"]]
                    if deck.get("logical_shortages") == shortages:
                        deck.pop("logical_shortages", None)
                projection = deck.get("standins")
                if (isinstance(projection, dict) and projection.keys() == plan_fields
                        and projection["version"] == deck.get("version")
                        and all(projection[key] == [] for key in ("rows", "choices", "retired", "warnings"))
                        and isinstance(projection["needs"], list) and isinstance(projection["candidates"], list)
                        and isinstance(projection["editable"], bool)
                        and (projection["sha256"] is None or isinstance(projection["sha256"], str))):
                    deck.pop("standins")


def swap_defaults(dump):
    """Drop only E2-S07's new "swaps" key on deck pages (derived from fields that still compare)."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            if isinstance(view, dict):
                view.pop("swaps", None)


def considering_defaults(dump):
    """Drop only E2-S23's new "considering" key on deck pages, when it holds no card."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            found = view.get("considering", False) if isinstance(view, dict) else False
            if found is None or (isinstance(found, dict) and found.get("lines") == []):
                view.pop("considering")


def box_label_defaults(dump):
    """Drop only E8-S21's new "box_label" key on an intact product's deck pages."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            if isinstance(view, dict):
                view.pop("box_label", None)


def assembly_colors(dump):
    """Drop only the packing participants' new "colors" key (copied from their deck summaries)."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        plans = mine.get("assembly") if isinstance(mine, dict) else None
        for plan in plans.values() if isinstance(plans, dict) else []:
            for deck in (plan.get("decks") or []) if isinstance(plan, dict) else []:
                if isinstance(deck, dict):
                    deck.pop("colors", None)


def assembly_token_pictures(dump):
    """Drop only the token tiles' picture fields and the reworded shared-tokens note from plans."""
    pictures = ("img", "back_img", "example_art")
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        plans = mine.get("assembly") if isinstance(mine, dict) else None
        for plan in plans.values() if isinstance(plans, dict) else []:
            if not isinstance(plan, dict):
                continue
            plan.pop("token_plan_note", None)
            found = list(plan.get("tokens") or [])
            for deck in plan.get("decks") or []:
                for need in (deck.get("tokens") or {}).get("needs", []):
                    need.pop("example", None)
                    found += (need.get("cards") or []) + (need.get("stand_ins") or [])
            for item in found:
                for key in pictures:
                    item.pop(key, None)


def storage_location_defaults(dump):
    """Drop only E8-S22's empty "storage_locations" on packing plans (none recorded)."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        plans = mine.get("assembly") if isinstance(mine, dict) else None
        for plan in plans.values() if isinstance(plans, dict) else []:
            if isinstance(plan, dict) and plan.get("storage_locations") == {"ready": True, "cards": {}}:
                plan.pop("storage_locations")
            if isinstance(plan, dict) and plan.get("storage_order") in (BUILT_IN_ORDER, BUILT_IN_SECTION_ORDER):
                plan.pop("storage_order")


def played_defaults(dump):
    """Drop no-games defaults and the additive, separately tested Game log link metadata."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        index = mine.get("decks_index") if isinstance(mine, dict) else None
        for summary in (index.get("decks") or []) if isinstance(index, dict) else []:
            if isinstance(summary, dict) and summary.get("played", 0) in (None, {"last": None, "games": 0}):
                summary.pop("played")
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            if not isinstance(view, dict):
                continue
            played = view.get("played", 0)
            if isinstance(played, dict):    # E11-S61's can_record, the viewer's play.record answer, compares nowhere
                played = {k: v for k, v in played.items() if k != "can_record"}
                if played.get("pods") == {"last": None, "three_player": 0, "four_player": 0}:
                    played.pop("pods")
            if played in (None, {"last": None, "games": 0, "since": None}):
                view.pop("played")
            link = view.get("play_list", False)
            if link is None or (isinstance(link, dict) and link.keys() <= {"sha256", "packed_match"}
                                and isinstance(link.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", link["sha256"])
                                and ("packed_match" not in link or ("owned" in view and type(link["packed_match"]) is bool))):
                view.pop("play_list")


def keep_rule_defaults(dump):
    """Drop E4-S09's deck_view "keep_rule" and its Deck lines' "keep_land"."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            if not isinstance(view, dict):
                continue
            view.pop("keep_rule", None)
            for line in ((view.get("sections") or {}).get("Deck") or []) if isinstance(view.get("sections"), dict) else []:
                if isinstance(line, dict):
                    line.pop("keep_land", None)


def departed_defaults(dump):
    """Drop only E2-S27's empty (or unread) "departed" on deck pages' guides."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            guide = view.get("guide") if isinstance(view, dict) else None
            if isinstance(guide, dict) and guide.get("departed", 0) in (None, {"names": [], "count": 0}):
                guide.pop("departed")


def counter_defaults(dump):
    """Drop only empty counter defaults with nothing owned, including E4-S29's plan summary."""
    from decklab.lib.api import assembly_counters
    from decklab.lib.tokens import counters, dice_cover
    empty = dice_cover.cover({"needs": [], "note": counters.NOTE}, [])
    empty_plan = dice_cover.cover({"needs": [], "note": assembly_counters.NOTE, "details": counters.NOTE}, [])
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        entries = list(views.values()) if isinstance(views, dict) else []
        plans = mine.get("assembly") if isinstance(mine, dict) else None
        for plan in plans.values() if isinstance(plans, dict) else []:
            if isinstance(plan, dict):
                if plan.get("counters") == empty_plan:
                    plan.pop("counters")
                entries.extend(plan.get("decks") or [])
        for view in entries:
            found = view.get("tokens") if isinstance(view, dict) else None
            if isinstance(found, dict) and found.get("counters", 0) in ({"needs": [], "note": counters.NOTE}, empty):
                found.pop("counters")


def role_target_defaults(dump):
    """Drop only E9-S26's None "role_targets" on deck pages' stats (constructed decks)."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            stats = view.get("stats") if isinstance(view, dict) else None
            for key in ("role_targets", "answers"):         # E9-S35's "answers" is None for them too
                if isinstance(stats, dict) and key in stats and stats[key] is None:
                    stats.pop(key)


def opponent_token_defaults(dump):
    """Drop only E7-S23's empty "opponent" on library summaries' tokens."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        index = mine.get("decks_index") if isinstance(mine, dict) else None
        for summary in (index.get("decks") or []) if isinstance(index, dict) else []:
            found = summary.get("tokens") if isinstance(summary, dict) else None
            if isinstance(found, dict) and found.get("opponent", 0) == []:
                found.pop("opponent")


def token_peak_defaults(dump):
    """Drop only E7-S08's Forge-derived "forge" on deck pages' tokens and their needs."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            found = view.get("tokens") if isinstance(view, dict) else None
            if not isinstance(found, dict):
                continue
            found.pop("forge", None)
            for need in found.get("needs") or []:
                if isinstance(need, dict):
                    need.pop("forge", None)


def game_changer_flags(value):
    """Drop only E9-S30's boolean "game_changer" from card JSON (card_lookup._card_json: a dict with a
    name, a type line and its pictures); a flag of any other type, or on anything else, stays."""
    if isinstance(value, dict):
        if type(value.get("game_changer")) is bool and {"name", "type_line", "img", "img_small"} <= set(value):
            value.pop("game_changer")
        for item in value.values():
            game_changer_flags(item)
    elif isinstance(value, list):
        for item in value:
            game_changer_flags(item)


_LINE_KEYS = {"quantity", "name", "set", "number", "finish", "category"}


def category_defaults(value):
    """Drop only E2-S24's empty "category" on whole decklist-line objects, anywhere in the dump."""
    if isinstance(value, dict):
        if value.keys() == _LINE_KEYS and value["category"] is None:
            value.pop("category")
        for item in value.values():
            category_defaults(item)
    elif isinstance(value, list):
        for item in value:
            category_defaults(item)


def rename_defaults(dump):
    """Only additive default generations; retain malformed or changed rename evidence."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        if not isinstance(mine, dict):
            continue
        index = mine.get("decks_index")
        if isinstance(index, dict):
            index.pop("decks_revision", None)
        plans = mine.get("assembly")
        for plan in plans.values() if isinstance(plans, dict) else []:
            if not isinstance(plan, dict):
                continue
            decks, generations = plan.get("decks"), plan.get("rename_versions")
            if not isinstance(decks, list) or not isinstance(generations, dict):
                continue
            if not all(isinstance(deck, dict) and isinstance(deck.get("id"), str)
                       and type(deck.get("rename_version")) is int and deck["rename_version"] == 0 for deck in decks):
                continue
            expected = {deck["id"]: 0 for deck in decks}
            if len(expected) != len(decks) or generations != expected or not all(type(v) is int for v in generations.values()):
                continue
            plan.pop("rename_versions")
            for deck in decks:
                deck.pop("rename_version")


def _whole(value):
    return type(value) is int and value >= 0


def _quantity_total(rows, field):
    if not isinstance(rows, list) or not all(isinstance(row, dict) and _whole(row.get(field)) for row in rows):
        return None
    return sum(row[field] for row in rows)


def _default_sideboards(choice, views):
    maps, versions = choice.get("sideboards"), choice.get("versions")
    if (not isinstance(choice.get("id"), str) or not choice["id"]
            or not isinstance(maps, dict) or not isinstance(versions, list)
            or not all(version in ("target", "owned") for version in versions)
            or len(set(versions)) != len(versions) or set(maps) - set(versions)):
        return False
    for version, rows in maps.items():
        if not isinstance(rows, list) or not all(
                isinstance(row, dict) and set(row) == {"name", "quantity"}
                and isinstance(row["name"], str) and bool(row["name"])
                and _whole(row["quantity"]) and row["quantity"] > 0 for row in rows):
            return False
        view = views.get(f"{choice.get('id')}@{version}") if isinstance(views, dict) else None
        sections = view.get("sections") if isinstance(view, dict) else None
        if isinstance(sections, dict):
            counts = {}
            lines = sections.get("Sideboard", [])
            if not isinstance(lines, list):
                return False
            for line in lines:
                if not isinstance(line, dict) or not isinstance(line.get("name"), str) or not _whole(line.get("qty")):
                    return False
                counts[line["name"]] = counts.get(line["name"], 0) + line["qty"]
            if rows != [{"name": name, "quantity": qty} for name, qty in sorted(counts.items())]:
                return False
        elif rows != []:
            return False
    return True


def _full_scope(deck, choices, views):
    scope = deck.get("build_scope")
    if not isinstance(scope, dict) or set(scope) != {
            "mode", "label", "main_count", "sideboard_count", "sideboard_intended", "return_count"}:
        return False
    fields = ("main_count", "sideboard_count", "sideboard_intended", "return_count")
    if not all(_whole(scope[field]) for field in fields):
        return False
    sideboard = scope["sideboard_count"]
    if (scope["mode"] != "all" or sideboard != scope["sideboard_intended"]
            or scope["label"] != ("Main deck + whole sideboard" if sideboard else "Main deck only")):
        return False
    choice = next((choice for choice in choices if isinstance(choice, dict)
                   and choice.get("id") == deck["id"]), None)
    if not choice or not _default_sideboards(choice, views):
        return False
    maps = choice["sideboards"]
    if deck["version"] in maps:
        if _quantity_total(maps[deck["version"]], "quantity") != sideboard:
            return False
    elif not choice["id"].startswith(("product/", "pairing/")) or sideboard:
        return False
    steps, basics = _quantity_total(deck.get("steps"), "need"), _quantity_total(deck.get("basics"), "quantity")
    returns = _quantity_total(deck.get("returns"), "quantity")
    return (steps is not None and basics is not None and returns is not None
            and scope["main_count"] + sideboard == steps + basics and scope["return_count"] == returns)


def _unchanged_assembled(value, summary):
    if (not isinstance(value, dict) or not isinstance(summary, dict)
            or summary.get("status") != "built" or set(value) != {
                "version", "intended_version", "main_count", "sideboard_count", "sideboard_intended",
                "remaining_count", "remaining", "changed"}):
        return False
    fields = ("main_count", "sideboard_count", "sideboard_intended", "remaining_count")
    return (all(_whole(value[field]) for field in fields)
            and _whole(summary.get("card_count")) and _whole(summary.get("sideboard_count"))
            and value["version"] == value["intended_version"] == "target"
            and value["main_count"] == summary["card_count"]
            and value["sideboard_count"] == value["sideboard_intended"] == summary["sideboard_count"]
            and value["remaining_count"] == 0 and value["remaining"] == [] and value["changed"] is False)


def assembly_section_defaults(dump):
    """Normalize only neutral whole-list additions, retaining partial builds and allocation evidence."""
    from decklab.lib import permissions
    profiles = _profiles()
    for viewer, mine in [(None, dump), *((dump.get("by_viewer") or {}).items())]:
        if not isinstance(mine, dict):
            continue

        def visible(summary):
            if viewer is None or viewer == LOCAL:
                return True
            deck_id = summary.get("id") if isinstance(summary, dict) else None
            return (isinstance(deck_id, str)
                    and permissions.sees_inventory(profiles.get(viewer), _space_of(deck_id)))

        views = mine.get("deck_view")
        plans = mine.get("assembly")
        for plan in plans.values() if isinstance(plans, dict) else []:
            if not isinstance(plan, dict):
                continue
            participants, choices = plan.get("decks"), plan.get("choices")
            if isinstance(participants, list) and isinstance(choices, list) and all(
                    isinstance(deck, dict) and isinstance(deck.get("id"), str)
                    and deck.get("version") in ("target", "owned") for deck in participants):
                expected = [{"id": deck["id"], "version": deck["version"]} for deck in participants]
                if (len({deck["id"] for deck in participants}) == len(participants)
                        and plan.get("selections") == expected and plan.get("assembly_keys") == {}
                        and all("assembly_key" in deck and deck["assembly_key"] is None for deck in participants)):
                    plan.pop("selections")
                    plan.pop("assembly_keys")
                    for deck in participants:
                        deck.pop("assembly_key")
                        if _full_scope(deck, choices, views):
                            deck.pop("build_scope")
                            if deck.get("remaining_intent") == []:
                                deck.pop("remaining_intent")
            for choice in choices if isinstance(choices, list) else []:
                if isinstance(choice, dict) and _default_sideboards(choice, views):
                    choice.pop("sideboards", None)
        index = mine.get("decks_index")
        for summary in (index.get("decks") or []) if isinstance(index, dict) else []:
            if (isinstance(summary, dict) and visible(summary)
                    and _unchanged_assembled(summary.get("assembled"), summary)):
                summary.pop("assembled")
        for view in views.values() if isinstance(views, dict) else []:
            if not isinstance(view, dict):
                continue
            summary = view.get("summary")
            if visible(summary) and _unchanged_assembled(view.get("assembled"), summary):
                view.pop("assembled")
            if (isinstance(summary, dict) and visible(summary)
                    and _unchanged_assembled(summary.get("assembled"), summary)):
                summary.pop("assembled")


LISTED_ROW_FIELDS = ("listed_printing", "listed_finish", "listed_aud_each", "listed_aud_missing",
                     "listed_material")


def listed_printings(dump):
    """Drop only E5-S31's listed-printing fields from deck pages' owned-vs-needed answers and the
    gate's priced owned-vs-needed item."""
    answers = []
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        answers += [view.get("owned") for view in views.values() if isinstance(view, dict)] if isinstance(views, dict) else []
        priced = mine.get("owned_vs_needed_priced") if isinstance(mine, dict) else None
        answers += list(priced.values()) if isinstance(priced, dict) else []
    for owned in answers:
        if not isinstance(owned, dict):
            continue
        for row in owned.get("rows") or []:
            if isinstance(row, dict):
                for field in LISTED_ROW_FIELDS:
                    row.pop(field, None)
        totals = owned.get("totals")
        if isinstance(totals, dict):
            totals.pop("as_listed", None)
            totals.pop("aud_missing_as_listed", None)


OWN_PRINTING_FIELDS = ("own_printing", "own_printing_label", "own_printing_more", "own_printing_on_the_way")


def owned_printings(dump):
    """Drop only E2-S30's owned-printing note fields from deck pages' owned-vs-needed answers and
    the gate's owned-vs-needed items."""
    answers = []
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        if not isinstance(mine, dict):
            continue
        views = mine.get("deck_view")
        answers += [view.get("owned") for view in views.values() if isinstance(view, dict)] if isinstance(views, dict) else []
        for item in ("owned_vs_needed", "owned_vs_needed_priced"):
            found = mine.get(item)
            answers += list(found.values()) if isinstance(found, dict) else []
    for owned in answers:
        for row in (owned.get("rows") or []) if isinstance(owned, dict) else []:
            if isinstance(row, dict):
                for field in OWN_PRINTING_FIELDS:
                    row.pop(field, None)


def absent_shop_prices(dump):
    golden_shop_prices.normalise(dump, _profiles())


def building_holders(dump):
    """"building-holders": a deck being built may hold kit (E8-S24), so accessories._scan lists
    every building deck as a holder and gives each deck holder its "status", and the Accessories
    page's holders_options gives each option its "status"; a building deck's page counts its
    kit's need from its Planned list, whichever list is shown. Only that additive "status", the
    building decks holding no kit (no golden scenario has one with kit) and the need of a
    building deck page's kit holding none are dropped."""
    def keep(entry):
        return not (isinstance(entry, dict) and entry.get("status") == "building"
                    and not entry.get("sleeves") and not entry.get("deck_box"))

    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        views = mine.get("deck_view") if isinstance(mine, dict) else None
        for view in views.values() if isinstance(views, dict) else []:
            summary = view.get("summary") if isinstance(view, dict) else None
            kit = summary.get("kit") if isinstance(summary, dict) else None
            if isinstance(kit, dict) and summary.get("status") == "building" \
                    and not kit.get("sleeves") and not kit.get("deck_box"):
                kit.pop("need", None)

    def walk(value):
        if isinstance(value, dict):
            for key in ("found", "holders_options"):
                entries = value.get(key)
                if isinstance(entries, list):
                    value[key] = [entry for entry in entries if keep(entry)]
                    for entry in value[key]:
                        if isinstance(entry, dict) and ("sections" in entry or "holder_sha256" in entry):
                            entry.pop("status", None)
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    walk(dump)


def trial_defaults(dump):
    """Drop only E3-S39's additive deck-summary "trial" when it's None (no deck in a golden is a
    trial deck): any dict with an "id" whose "trial" is None, wherever the summaries are."""
    def walk(value):
        if isinstance(value, dict):
            if "id" in value and "trial" in value and value["trial"] is None:
                value.pop("trial")
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    walk(dump)


EXPECTED_P4 = (("no-git", no_git), ("deck-ids", deck_ids), ("hidden-inventory", hidden_inventory),
               ("per-viewer-accessory-token", per_viewer_accessory_token))


def stat_source_defaults(dump):
    """Only the new all-zero map for old fixtures whose lists have no land sources."""
    for mine in [dump, *((dump.get("by_viewer") or {}).values())]:
        if not isinstance(mine, dict) or not isinstance(mine.get("deck_view"), dict):
            continue
        for view in mine["deck_view"].values():
            stats = view.get("stats") if isinstance(view, dict) else None
            colours = stats.get("colours") if isinstance(stats, dict) else None
            if not isinstance(colours, dict) or not isinstance(colours.get("sources"), list):
                continue
            counts = colours.get("land_sources_by_colour")
            if (isinstance(counts, dict) and set(counts) == set("WUBRGC")
                    and all(type(value) in (int, float) and value == 0 for value in counts.values())
                    and all(isinstance(source, dict) and source.get("kind") not in ("land", "fetch", "special", "mdfc")
                            for source in colours["sources"])):
                colours.pop("land_sources_by_colour")


def card_reference_urls(value):
    """Drop only deterministic outbound metadata from the public card JSON shape."""
    from decklab.lib import edhrec
    from decklab.lib.api.card_lookup import reference_url
    if isinstance(value, dict):
        if all(key in value for key in ("name", "mana_cost", "cmc", "type_line", "colors", "color_identity", "roles", "img", "img_small", "oracle_text")):
            image = re.fullmatch(r"/img/([^/]+)/([^/]+)/(?:normal|small)", value.get("img") or value.get("img_small") or "")
            printing = {"set": image[1], "collector_number": urllib.parse.unquote(image[2])} if image else None
            if value.get("scryfall_url") == reference_url(value["name"], printing):
                value.pop("scryfall_url")
            if value.get("edhrec_url") == "https://edhrec.com/cards/" + edhrec.name_slug(value["name"]):
                value.pop("edhrec_url")
        for child in value.values():
            card_reference_urls(child)
    elif isinstance(value, list):
        for child in value:
            card_reference_urls(child)


from decklab.tests import golden_card_defaults  # noqa: E402

EXPECTED_P5 = (("intrinsic-card-defaults", golden_card_defaults.normalise),
               ("deck-id-messages", deck_id_messages), ("phase-5-wording", phase5_reworded),
               ("ui-additions", ui_additions), ("kit-editability", kit_editability), ("shared-sleeves", shared_sleeves),
               ("incoming-sources", incoming_sources), ("assembly-completion", assembly_completion),
               ("assembly-progress", assembly_progress), ("usual-opponents", usual_opponents),
               ("stand-in-defaults", standin_defaults), ("rename-defaults", rename_defaults),
               ("assembly-section-defaults", assembly_section_defaults), ("swap-defaults", swap_defaults),
               ("assembly-colors", assembly_colors), ("assembly-token-pictures", assembly_token_pictures),
               ("considering-defaults", considering_defaults),
               ("box-label-defaults", box_label_defaults), ("category-defaults", category_defaults),
               ("storage-location-defaults", storage_location_defaults), ("played-defaults", played_defaults),
               ("departed-defaults", departed_defaults), ("counter-defaults", counter_defaults),
               ("opponent-token-defaults", opponent_token_defaults), ("token-peak-defaults", token_peak_defaults),
               ("absent-shop-prices", absent_shop_prices), ("role-target-defaults", role_target_defaults),
               ("game-changer-flags", game_changer_flags),
               ("listed-printings", listed_printings), ("owned-printings", owned_printings),
               ("trial-defaults", trial_defaults), ("stat-source-defaults", stat_source_defaults), ("card-reference-urls", card_reference_urls),
               ("building-holders", building_holders), ("keep-rule-defaults", keep_rule_defaults))


def normalise(dump):
    """A copy of a dump with every EXPECTED_P4 and EXPECTED_P5 entry applied (see the module
    docstring)."""
    out = copy.deepcopy(dump)
    for _, fn in EXPECTED_P4 + EXPECTED_P5:
        fn(out)
    return out


# ------------------------------------------------------------------ the extra items

def receipt_refresh_plan(root):
    """{received: [order ids], skipped: [[order id, why]], plan: {deck id: sha256}}: the refresh
    plan after a pinned preview of receiving every pending component of every order (in name
    order, each preview on the one before; products kept whole: no), as plan_refresh gives it."""
    import hashlib

    from decklab.lib import inventory
    from decklab.lib.inventory import receive
    snapshot = inventory.current()
    received, skipped = [], []
    for order in snapshot.orders:
        if order.error is not None:
            continue
        pending = [c for c in order.components if c.status == "pending"]
        if not pending:
            continue
        chosen = [{"id": c.id, "verified": True, **({"intact": "no"} if c.kind == "product" else {})}
                  for c in pending]
        try:
            with inventory.pinned(snapshot):
                snapshot = gate.reader("inventory.preview", root, receive.op(order.id, chosen, RECEIVED_ON))
        except Exception as e:     # noqa: BLE001 - a refusal is part of what's compared
            skipped.append([order.id, gate._plain(f"{type(e).__name__}: {e}", root)])
            continue
        received.append(order.id)
    with inventory.pinned(snapshot):
        planned = gate.reader("decks.refresh_plan", root)
    ids = {rel: deck_id_of(rel) or rel for rel, _ in planned}
    return {"received": received, "skipped": skipped,
            "plan": {ids[rel]: hashlib.sha256(new).hexdigest() for rel, new in planned}}


def preview_snapshot(op):
    """inventory.preview(op)'s snapshot, without the in-op table refresh where preview has one
    (so the plan after it is the refresh's, as before phase 4)."""
    import inspect

    from decklab.lib import inventory
    if "refresh" in inspect.signature(inventory.preview).parameters:
        return inventory.preview(op, refresh=False)[0]
    return inventory.preview(op)[0]


def image_answer(name):
    """What a viewer's GET /accessory-img/<name>?v=<version> gives: {type, size, sha256} of the
    picture, at the address the page names it by (v from its sha256: accessories.image_version;
    any v for a picture the inventory doesn't have, which is 404 whatever v is). The pre-phase-4
    code (a --live or fixture golden dumped by GOLDEN_REV_P4's readers) has no v: its
    image_file(name) is called as it was."""
    import hashlib
    import inspect

    from decklab.lib import accessories, inventory
    from decklab.lib.api import accessories as api_accessories
    if "version" not in inspect.signature(api_accessories.image_file).parameters:
        data, kind = api_accessories.image_file(name)
        return {"type": kind, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    meta = inventory.current().image_meta(name) if isinstance(name, str) else None
    version = accessories.image_version(meta) if meta is not None else "0" * 8
    data, kind = api_accessories.image_file(name, version)
    return {"type": kind, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


# ------------------------------------------------------------------ the fixture (H2)
