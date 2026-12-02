"""The Collection page's "Add a precon": a published precon's cards added to a
space's collection and a built deck made from its list, in one go
(PLAN.md, "Adding a precon"). Imported when first needed, by
feature_routes.dispatch.

Secret Lair drops opt into the same source and token review, but import cards
only: no deck, deck history or reservations are created (E7-S40).

    GET  /api/precons?q=<words>                    precons_view(): paper decks MTGJSON lists, newest first
    GET  /api/precons/list?file=<f>                list_view(): the published list for a deck draft
    GET  /api/precons/product?file=<f>             product_list_view(): a sealed product's list, bonus card included
    GET  /api/precons/preview?file=<f>&space=<id>  precon_preview(): what adding it would do
    POST /api/precons/add                          add_precon(body): add its cards, then make its deck

The lists come from MTGJSON (lib/precons.py), most from Wizards' published
lists. A deck is matched card by card to Scryfall with the Collection page's
import rules (collection_edit.read_upload): its own printing and finish,
condition and language left blank (AGENTS.md: never assumed), plain basics
left out of the collection (kept when MTGJSON says they're full art). A
display commander that's a real card (the foil-etched copy in precons from
2022 to mid-2024) goes into the collection too, but not the deck; an oversized or
thick-stock one is only counted. A precon with any card that can't be
matched (a set Scryfall doesn't have in full yet, or a list MTGJSON hasn't
finished), or whose list breaks a rule every new deck is checked against
(drafts._read_draft: a gold-bordered printing, more than 99 copies on a
line), can't be added: the preview says which.

Adding one is one change (the inventory's precon.add: the collection's
import and the deck's creation together, so either both are saved or
neither is), as Activity shows it:

    import 66 cards into User4's collection from the Keen Engineering precon; new deck Sai: Keen
    Engineering   (by Matt)

The generated rows are kept as one of the space's raw imports
(<date>-<set>-<name>.csv, like any import), and the deck is made with
status built and the list as printed (plain basics as "34 Island", with no
printing). Everything is checked before anything is saved: collection.edit
and deck.create on the space, the collection's sha256 (409 when it
changed), a title whose deck name is free (409), and a deck draft with no
blocks.

A person's space has no products (AGENTS.md, "Spaces"), so a precon there is
cards and a deck. At home it's the same: products bought through a recorded
order still arrive through the Receipts page instead. Token cards with explicit source counts
can optionally be recorded in that same change as separate unconfirmed rows. Printing, finish,
characteristics and back stay blank; the Tokens page remains where physical facts are checked.

plan_add() is everything an add checks and works out, without saving: the
page's add_precon and the command line's `python -m decklab.db collection
add-precon` (decklab/db/inv_collection.py, E10-S36, which passes no profile:
the command line writes every space) both save what it plans.
"""
import csv
import io
import re
from datetime import date

from decklab.lib import cards, decks, inventory, precons, precon_tokens
from decklab.lib.inventory import files as inventory_files
from decklab.lib.inventory import ops_collection as ops
from decklab.lib.inventory import rules
from decklab.lib.inventory.model import refuse_unreadable_tokens
from decklab.lib.tokens import ops as token_ops

from . import collection_edit as ce
from . import common, drafts, guard, precon_bonus, saving
from .card_lookup import _pickable
from .carddata import _require_cards
from .collection import space_param
from .common import ApiError, _keys, _parse_body, _public
from .settings import _writer

MAX_QUERY = 100
SEARCH_LIMIT = 40
_CURRENT_TOKENS = object()          # CLI: plan against the fresh token snapshot, not a past preview
_NO_TOKEN_CHOICES = object()


def _added_on():
    """Today's date for the deck's Notes (the tests fix it)."""
    return date.today().isoformat()


def _entry(file, *, products=False):
    if not isinstance(file, str) or not precons.FILE_RE.fullmatch(file):
        raise ApiError(400, "file must be a deck's file name from /api/precons")
    try:
        entry = precons.find(file, products=products)
    except precons.PreconError as e:
        raise ApiError(502, _public(e)) from None
    if entry is None:
        raise ApiError(404, f"MTGJSON lists no paper deck called {file}")
    return entry


def precons_view(q=None, products=None):
    """GET /api/precons?q=<words>[&products=1]: {"date" (MTGJSON's build date), "decks"
    [{"file", "name", "code", "set_name" (MTGJSON's, or ""), "type",
    "released", "source"}], "more" (more match than are shown)}. products=1 lists
    Secret Lair drops too, for a sealed product's list (product_list_view). 502 when
    MTGJSON can't be reached and nothing is cached."""
    if q is not None and (not isinstance(q, str) or len(q) > MAX_QUERY):
        raise ApiError(400, f"q must be at most {MAX_QUERY} characters")
    if products not in (None, "", "0", "1"):
        raise ApiError(400, "products must be 0 or 1")
    try:
        found, more, built = precons.search(q, SEARCH_LIMIT, products=products == "1")
    except precons.PreconError as e:
        raise ApiError(502, _public(e)) from None
    return {"date": built, "decks": found, "more": more}


def product_list_view(file=None, bonus=None):
    """GET /api/precons/product?file=<f>[&bonus=0] (E6-S29): a sealed product's card list filled
    from MTGJSON, for Shopping's Record an order: {"deck" (its /api/precons entry), "stem" (a
    suggested product reference), "name", "format", "columns", "csv", "checks" (one arrival check
    a bonus card), "bonus" [{"card", "words"}] (cards MTGJSON says every box holds, in the list's
    extras section unless bonus=0), "varies", "random", "other", "left_out" (words: what isn't
    added)}. It fetches the set file (lib/sealed.py) only here, never while an order is saved.
    For a home admin who records orders (orders.edit, home records); 502 when MTGJSON can't be read."""
    from decklab.lib import sealed
    profile = guard.viewer()
    guard.require(profile, "orders.edit")
    guard.require_sees_home_records(profile)
    if bonus not in (None, "", "0", "1"):
        raise ApiError(400, "bonus must be 0 or 1")
    if not isinstance(file, str) or not precons.FILE_RE.fullmatch(file):
        raise ApiError(400, "file must be a deck's file name from /api/precons")
    try:
        entry = precons.find(file, products=True)
        if entry is None:
            raise ApiError(404, f"MTGJSON lists no deck or Secret Lair drop called {file}")
        data = precons.deck(file)
        found = sealed.contents(entry, data, fetch=True)
    except precons.PreconError as e:
        raise ApiError(502, _public(e)) from None
    except LookupError:
        raise ApiError(404, f"MTGJSON lists no deck or Secret Lair drop called {file}") from None
    _require_cards()
    made = sealed.product_list(entry, data, found, include_bonus=bonus != "0",
                               pickable=lambda line: bool(_pickable(cards.printing(line["set"], line["number"]))))
    stem = decks._slugify(f"{entry['code']}-{entry['name']}")[:80].strip("-")
    return {"deck": entry, "stem": stem, "name": made["name"], "format": made["format"],
            "columns": made["columns"], "csv": rules.csv_bytes(made["rows"], made["columns"]).decode("utf-8"),
            "checks": made["checks"], "bonus": made["bonus"], "varies": made["varies"], "random": made["random"],
            "other": made["other"], "left_out": made["left_out"]}


def _short(name):
    """A commander's name as a deck title starts with it: "Sai" for "Sai, Master Thopterist"."""
    return name.split(" // ")[0].split(",")[0].strip()


def _source_data(entry):
    """Read the published deck file, including any extra product contents."""
    _require_cards()
    try:
        return precons.deck(entry["file"])
    except precons.PreconError as e:
        raise ApiError(502, _public(e)) from None
    except LookupError:
        raise ApiError(404, f"MTGJSON lists no paper deck called {entry['file']}") from None


def _deck_list(entry, lines):
    """Playable sections shared by the deck editor and physical precon intake."""
    has_commander = any(line["section"] == "Commander" for line in lines)
    kind = "commander" if entry["type"] == "Commander Deck" and has_commander else "casual"
    sections = {}
    for line in lines:
        name = cards.resolve(line["name"]) or line["name"]
        section = line["section"] if kind == "commander" or line["section"] != "Commander" else "Deck"
        row = {"name": name, "finish": line["finish"], "notes": "; full art" if line["full_art"] else ""}
        if rules.ordinary_basic(row):
            card = {"name": name, "qty": line["count"]}
        else:
            card = {"name": name, "qty": line["count"], "set": line["set"], "number": line["number"],
                    "finish": line["finish"]}
        same = next((c for c in sections.setdefault(section, []) if c.keys() == card.keys()
                     and all(c[k] == card[k] for k in card if k != "qty")), None)
        if same:
            same["qty"] += card["qty"]
        else:
            sections[section].append(card)
    sections = {s: sections[s] for s in decks.SECTIONS if sections.get(s)}
    commanders = [c["name"] for c in sections.get("Commander", [])]
    title = f"{' & '.join(_short(n) for n in commanders)}: {entry['name']}" if commanders else entry["name"]
    return {"kind": kind, "title": title[:saving.MAX_TITLE], "sections": sections}


def _published_draft(entry, read):
    """Build the editor's published list and collect its validation problems."""
    deck = _deck_list(entry, read["lines"])
    problems = list(read["problems"])
    if not deck["sections"] and not problems:
        problems.append("The published list has no playable cards.")
    draft = drafts._read_draft({"lists": {"target": deck["sections"]}}, deck["kind"])
    problems.extend(block["problem"] for block in draft.blocks)
    return deck, problems


def published_list(file):
    """A complete, editor-valid stock list. Every non-basic carries its published printing."""
    entry = _entry(file)
    deck, problems = _published_draft(entry, precons.cards_of(_source_data(entry)))
    if problems:
        raise ApiError(400, f"{entry['name']} couldn't be loaded as a complete deck. {problems[0]}",
                       problems=[{"line": None, "message": problem} for problem in problems])
    return entry, deck


def list_view(file=None):
    """GET /api/precons/list: public source and card data for the ordinary new-deck editor."""
    _, deck = published_list(file)
    return {"kind": deck["kind"], "title": deck["title"], "lists": _lists_with_cards(deck["sections"])}


def _build(entry, space, *, fetch_bonus=False, bonus_choices=None, bonus_source_sha256=None):
    """Everything a physical intake preview shows and an add writes, for a listed product."""
    data = _source_data(entry)
    read = precons.cards_of(data)
    cards_only = entry["type"] in precons.PRODUCT_TYPES
    lines, left_out = read["lines"], dict(read["left_out"])
    note = f"{entry['name']} {'drop' if cards_only else 'precon'} ({entry['set_name'] or entry['code'].upper()})"
    # A display commander is a card for the collection when it's one to play with, else only counted.
    display = [line for line in read["display"] if _pickable(cards.printing(line["set"], line["number"]))]
    shown = sum(line["count"] for line in read["display"] if line not in display)
    if shown:
        left_out["display commander"] = shown
    existing, sha = ce._read(space)
    bonus, bonus_rows, notes = precon_bonus.offer(entry, data, existing, fetch=fetch_bonus,
                                               choices=bonus_choices, source_sha256=bonus_source_sha256)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=ce.FIELDS, lineterminator="\n")
    writer.writeheader()
    for line, extra in [(line, "") for line in lines] + [(line, "; display commander") for line in display]:
        basic = line["name"] in rules.BASIC_LANDS
        writer.writerow({"name": line["name"], "set": line["set"], "collector_number": line["number"],
                         "finish": line["finish"], "quantity": line["count"], "condition": "", "language": "",
                         "notes": note + extra + ("; full art" if basic and line["full_art"] else "")})
    writer.writerows(bonus_rows)
    text = out.getvalue()
    _, rows, problems, dropped = ce.read_upload(text, {rules.ident(r) for r in existing})
    problems = [{"line": None, "message": m} for m in read["problems"]] + problems
    if cards_only and not lines and not read["problems"]:
        problems.append({"line": None, "message": "This drop has no published card list yet. Nothing can be added."})
    good = [r for r in rows if not r["problem"]]

    deck = _deck_list(entry, lines)
    # The checks every new deck's list gets (plan_new_deck's), so a list the add would refuse isn't offered.
    draft = None if cards_only else drafts._read_draft({"lists": {"target": deck["sections"]}}, deck["kind"], space=space)
    deck_problems = [{"line": None, "message": b["problem"]} for b in draft.blocks] if draft else []

    return {**deck, "entry": entry, "text": text, "rows": rows,
            "good": good, "problems": problems, "deck_problems": deck_problems, "dropped": dropped,
            "left_out": left_out, "tokens": read["tokens"], "sha256": sha,
            "bonus_import": bonus, "notes": notes, "cards_only": cards_only,
            "source_tokens": [{"name": item["name"].strip(), "count": precons._count(item)}
                              for item in precons._entries(data, "tokens")
                              if isinstance(item, dict) and precons._text(item.get("name"), 164)
                              and not any(c in item["name"] for c in "\r\n\0")],
            "token_candidates": precon_tokens.candidates(data, entry["file"]),
            "csv_name": f"{entry['code']}-{ce._safe_stem(entry['name'])}.csv"}


def _may_add(space, cards_only=False):
    profile = guard.viewer()
    return guard.sees_deck({"space": space}, profile) and guard.allowed(profile, "collection.edit", space) and \
        (cards_only or guard.allowed(profile, "deck.create", {"space": space}))


def _token_import(built, space, profile):
    """Public source options plus legacy declared rows. Only authorized adders receive the
    private token hash or an actionable ready/choices_ready flag; source choices never
    infer physical quantity, printing or reverse-face pairing."""
    candidate = built["token_candidates"]
    editable = guard.sees_deck({"space": space}, profile) and guard.allowed(profile, "collection.edit", space) \
        and (built["cards_only"] or guard.allowed(profile, "deck.create", {"space": space})) \
        and guard.allowed(profile, "tokens.edit", space)
    result = {"editable": editable, "ready": False, "rows": precon_tokens.offered_rows(candidate),
        "cards": candidate["cards"], "source_sha256": precon_tokens.source_sha256(candidate),
        "problems": list(candidate["problems"]), "options": candidate.get("options", []),
        "choices_ready": False, "choice_problems": list(candidate.get("choice_problems", []))}
    if not editable:
        return result
    with common.state_errors():
        sheet = inventory.current().token_set(space)
        try:
            refuse_unreadable_tokens(sheet)
        except inventory.Conflict:
            problem = {"line": None, "message": "The token cards need fixing before more can be added."}
            result["problems"].append(problem)
            result["choice_problems"].append(problem)
            return result
        result["sha256"] = inventory_files.rendered_sha256(sheet) if sheet.exists else None
    result["ready"] = bool(result["rows"]) and not result["problems"]
    result["choices_ready"] = bool(candidate.get("choices_ready"))
    return result


def _lists_with_cards(sections):
    """The preview's lists with each line's "card" (card_lookup._card_json, with its own printing's picture
    when it names a printing of that card, else the card's usual one; None for a name Scryfall doesn't know), for the
    page's pictures and card viewer. Copies: the sections themselves are what an add saves."""
    from .card_lookup import _card_json, _shown_printing
    out = {}
    for section, lines in sections.items():
        out[section] = []
        for line in lines:
            exact = cards.resolve(line["name"])
            card = cards.card(exact) if exact else None
            shown = None
            if card is not None:
                p = cards.printing(line["set"], line["number"]) if line.get("set") and line.get("number") else None
                # Only a printing of this card: a wrong or shifted collector number in the list would
                # otherwise show another card's picture under this name (as collection_edit._pictures checks).
                printed = cards.printing_card(line["set"], line["number"]) if p else None
                if not printed or printed["name"] != card["name"]:
                    p = None
                shown = _card_json(card, p or _shown_printing(card))
            out[section].append({**line, "card": shown})
    return out


def precon_preview(file=None, space=None):
    """GET /api/precons/preview?file=<f>&space=<id>: what adding it would do,
    without changing anything. {"deck" (its /api/precons entry), "kind"
    (commander or casual), "title" (a suggested one), "exists" (the deck id
    already using that title's file name, or None; always None in a space
    whose decks the visitor can't see, E10-S30), "lists" ({section:
    [{"qty", "name", "set"?, "number"?, "finish"?, "card"}]}: card is the
    card's data with that printing's picture, _lists_with_cards), "counts" ({section:
    cards}), "rows" (the collection rows, as an import preview's, with
    problems), "problems" (cards that can't be matched), "deck_problems"
    (what stops its list being made into a deck), "adds" {"rows", "cards"},
    "dropped_basics", "left_out" ({"display commander": 1, ...}: cards not
    added), "notes" (sentences on what a box held beyond its fixed list:
    precons.notes), "tokens" ([{"name", "count"}], the token cards it comes with),
    "ready" (neither kind of problem), "sha256" (the collection's now),
    "bonus_import" ({source_sha256, rows}: fixed bonus cards, their exact printings,
    owned quantities and default checkboxes; random contents appear by name in notes),
    "editable" (may this visitor add it here: never in a space whose decks
    it can't see)}. 403 for a space whose
    inventory the visitor may not see (guard.require_sees_inventory), and for
    one whose collection it may not change (collection.edit: E10-S29, so an
    admin can't preview a precon in a member's space and no deck id there is
    probed; guard.require_space_write)."""
    space = space_param(space)
    guard.require_space_write(guard.viewer(), "collection.edit", space)
    built = _build(_entry(file, products=True), space, fetch_bonus=True)
    title = built["title"] if built["cards_only"] else _free_title(built, space)
    slug = decks.title_slug(title)
    return {"deck": built["entry"], "kind": built["kind"], "title": title,
            "exists": (decks.existing_deck_id(slug, space)
                       if not built["cards_only"] and decks.valid_slug(slug) and guard.sees_deck({"space": space}) else None),
            "lists": _lists_with_cards(built["sections"]),
            "counts": {s: sum(c["qty"] for c in lines) for s, lines in built["sections"].items()},
            "rows": built["rows"], "problems": built["problems"], "deck_problems": built["deck_problems"],
            "adds": {"rows": len(built["good"]), "cards": sum(int(r["quantity"]) for r in built["good"])},
            "dropped_basics": built["dropped"], "left_out": built["left_out"], "tokens": built["tokens"],
            "notes": built["notes"], "bonus_import": built["bonus_import"], "cards_only": built["cards_only"],
            "ready": not built["problems"] and not built["deck_problems"], "sha256": built["sha256"],
            "editable": _may_add(space, built["cards_only"]), "token_import": _token_import(built, space, guard.viewer())}


def _free_title(built, space, profile=False):
    """Offer a distinct title if a visible older trial of this precon already uses the default."""
    title = built["title"]
    slug = decks.title_slug(title)
    taken = decks.existing_deck_id(slug, space) if decks.valid_slug(slug) else None
    if taken is None:
        return title
    with common.state_errors():
        if not guard.sees_deck(taken, profile):
            return title
        existing = decks.find_summary(taken)
        if not existing or existing.get("space") != space or existing.get("trial") != built["entry"]["file"]:
            return title
        for n in range(2, 100):
            suffix = f" {n}"
            stem = title[:saving.MAX_TITLE - len(suffix)].rstrip()
            while len(decks.title_slug(stem)) > decks.MAX_SLUG - len(suffix):
                stem = stem[:-1].rstrip()
            candidate = stem + suffix
            slug = decks.title_slug(candidate)
            if decks.valid_slug(slug) and decks.existing_deck_id(slug, space) is None:
                return candidate
    return title


def _token_words(built):
    """Public source descriptions; an absent quantity is never a physical copy."""
    known, unknown = {}, []
    for item in built["source_tokens"]:
        name, count = item["name"], item["count"]
        if count is None:
            if name not in unknown:
                unknown.append(name)
        else:
            known[name] = known.get(name, 0) + count
    return ", ".join([f"{count} {name}" for name, count in sorted(known.items())]
                     + [f"{name} (physical quantity unknown)" for name in unknown])


def _notes(built, author, add_tokens=False, confirmed=False):
    entry = built["entry"]
    released = f", released {entry['released']}" if entry["released"] else ""
    source = entry["source"]
    text = (f"Added in Deck Lab on {_added_on()} by {author} from the {entry['name']} precon "
            f"({entry['set_name'] or entry['code'].upper()}, {entry['type']}{released}). The list is MTGJSON's"
            + ((f", from Wizards' published list: {source}" if precons.from_wizards(source) else f", from {source}")
               if source else "") + ".")
    tokens = (", ".join(f"{item['row']['quantity']} {item['row']['front']}" for item in built["token_candidates"]["rows"])
              if add_tokens else _token_words(built))
    if tokens:
        quantities = "confirmed physical quantities" if confirmed else "MTGJSON's declared quantities"
        text += ((" These token cards were recorded as separate token rows with printing and reverse face "
                  f"unconfirmed ({quantities}; check the cards themselves on the Tokens page): "
                  if add_tokens else " It comes with these token cards (MTGJSON's list; check the cards themselves before "
                  "recording them on the Tokens page): ")
                 + tokens + ".")
    return text


def add_precon(body):
    """POST /api/precons/add {"profile", "file", "title", "sha256", "space"?,
    "fields"?, "add_tokens"?, "tokens_sha256"?, "tokens_source_sha256"?, "tokens_choices"?,
    "bonus_choices"?, "bonus_source_sha256"?}: add the precon's cards to the space's collection and make
    its deck (title; fields as POST /api/decks takes them, status built by
    default), in one change (precon.add). sha256 is the collection's, as the
    preview gave it. Returns {"collection": import/apply's answer without
    its rows, or None when only plain basics were left to add,
    "deck": POST /api/decks's answer or None for a cards-only product}. 400 with "problems" for a precon that
    can't be added as it is; 409 for a changed collection ({error, sha256,
    rows}) or a taken title ({error, conflict}); 403 without collection.edit
    and deck.create. Nothing is saved when anything is refused."""
    data = _parse_body(body)
    profile = _writer(data)
    _keys(data, ("profile", "file", "title", "sha256"), ("space", "fields", "add_tokens", "tokens_sha256", "tokens_source_sha256", "tokens_choices",
                                                     "bonus_choices", "bonus_source_sha256"))
    space = space_param(data.get("space"))
    guard.require_space_write(profile, "collection.edit", space)
    add_tokens = data.get("add_tokens", False)
    if not isinstance(add_tokens, bool):
        raise ApiError(400, "add_tokens must be true or false")
    if add_tokens:
        guard.require_space_write(profile, "tokens.edit", space)
        if "tokens_sha256" not in data:
            raise ApiError(400, "tokens_sha256 must be the token hash from the precon preview (null before token cards exist)")
        token_sha = data["tokens_sha256"]
        if token_sha is not None and not (isinstance(token_sha, str) and re.fullmatch(r"[0-9a-f]{64}", token_sha)):
            raise ApiError(400, "tokens_sha256 must be the token hash from the precon preview (null before token cards exist)")
        if not (isinstance(data.get("tokens_source_sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", data["tokens_source_sha256"])):
            raise ApiError(400, "tokens_source_sha256 must be the source hash from the precon preview")
    sha = ce._request_sha(data["sha256"])
    if "bonus_choices" in data or "bonus_source_sha256" in data:
        if not isinstance(data.get("bonus_choices"), list) or not isinstance(data.get("bonus_source_sha256"), str) \
                or not re.fullmatch(r"[0-9a-f]{64}", data["bonus_source_sha256"]):
            raise ApiError(400, "bonus_choices and the bonus_source_sha256 from the preview are required together")
    fields = data.get("fields")
    if fields is not None and not isinstance(fields, dict):
        raise ApiError(400, "fields must be a JSON object")
    made = plan_add(space, data["file"], data["title"], fields, profile, profile["name"], sha=sha,
                    add_tokens=add_tokens, tokens_sha256=data.get("tokens_sha256"),
                    tokens_source_sha256=data.get("tokens_source_sha256"),
                    tokens_choices=data.get("tokens_choices", _NO_TOKEN_CHOICES), capture_filing=True,
                    bonus_choices=data.get("bonus_choices"), bonus_source_sha256=data.get("bonus_source_sha256"))
    if made["built"]["cards_only"] and "bonus_source_sha256" not in data:
        raise ApiError(400, "Preview this cards-only drop and send its source receipt before adding it.")
    if made["built"]["good"]:
        from . import collection_filing
    try:
        after, summary = saving.apply_op(made["op"], profile, made["message"], made["refused"])
    except ValueError as e:     # the files backend: an upload's name already taken on disk (nothing saved)
        raise ApiError(409, _public(e)) from None
    added = None
    if made["built"]["good"]:
        _, now = ce._view(after.collection(space))
        counts = summary.counts
        added = {"ok": True, "sha256": now, "added": {"rows": counts["added_rows"], "cards": counts["cards"]},
                 "skipped": 0, "raw": summary.extra["raw"][0]}
    with inventory.pinned(after):
        if added is not None:
            facts, proof = summary.extra.get("added_printings"), summary.extra.get("created_deck")
            try:
                added["filing"] = (collection_filing.after_import(after, space, profile, facts, counts["cards"])
                                   if made["built"]["cards_only"] else
                                   collection_filing.after_precon(after, space, profile, facts, counts["cards"], proof))
            except Exception:      # optional advice cannot fail a saved precon or encourage adding it twice
                added["filing"] = collection_filing.unknown(space, profile, facts, counts["cards"])
                added["filing"]["message"] = collection_filing.PRECON_UNKNOWN
        return {"collection": added, "cards_only": made["built"]["cards_only"],
                "deck": None if made["built"]["cards_only"] else saving.created_answer(made["plan"], made["deck_id"], made["text"]),
                **({"tokens": {"cards": summary.counts["token_cards"], "rows": summary.counts["token_rows"]}} if add_tokens else {})}


def plan_add(space, file, title, fields, profile, author, sha=None, *, add_tokens=False,
             tokens_sha256=_CURRENT_TOKENS, tokens_source_sha256=_CURRENT_TOKENS, tokens_choices=_NO_TOKEN_CHOICES,
             capture_filing=False, bonus_choices=None, bonus_source_sha256=None, preview=False):
    """Everything adding a precon checks and works out before anything is saved, for the page's
    add_precon and the command line's collection add-precon (decklab/db/inv_collection.py):
    {"built" (_build's), "plan" (saving.plan_new_deck's), "whose", "deck_id", "text" (the deck's), "op"
    (the precon.add operation to apply), "message" (the page's words for the change),
    "refused" (_precon_refused, for saving.apply_op)}. profile: whose rights the checks are
    made with (None: a script naming nobody, such as the command line, which may do
    everything); title: the deck's (None: the preview's suggestion); author: the name in the
    deck's Notes ("by Matt"); sha: the collection's
    sha256 the add is made against (None: as it is now). ApiError for a refusal: a precon that
    can't be added as it is (400 with "problems"), a taken title (409 with "conflict", naming
    the deck that has it), a changed collection (409). Explicit tokens_choices confirm every
    source row once, with zero skipping it; omission keeps the legacy declared-count opt-in.
    bonus_choices is an explicit list of one-based bonus source rows (or the CLI's
    include/skip); saves with fixed bonus cards require it. preview=True permits fetching
    the set extract and the owned-printing defaults for a CLI dry run. Otherwise only
    the cached extract is read. Page choices require their preview's source receipt.
    Source receipts are compared before resolving choices and token inventory receipts are
    checked again by precon.add under its write lock. capture_filing opts the page into
    JSON-only addition/new-deck proofs; the command line's default is unchanged. Nothing is written here."""
    if not isinstance(add_tokens, bool):
        raise ApiError(400, "add_tokens must be true or false")
    guard.require_space_write(profile, "collection.edit", space)
    confirmed = tokens_choices is not _NO_TOKEN_CHOICES
    if confirmed and not add_tokens:
        raise ApiError(400, "tokens_choices needs add_tokens: true; leave both out to skip token cards")
    if add_tokens:
        guard.require_space_write(profile, "tokens.edit", space)
    built = _build(_entry(file, products=True), space, fetch_bonus=preview, bonus_choices=bonus_choices,
                   bonus_source_sha256=bonus_source_sha256)
    if built["cards_only"] and fields:
        raise ApiError(400, "Cards-only drops don't have deck details. Nothing was added.")
    if built["bonus_import"]["rows"] and not preview and bonus_choices is None:
        raise ApiError(400, "Choose the bonus cards in the preview, or use --bonus-cards include or skip. Nothing was added.")
    name = built["entry"]["name"]
    if built["problems"]:
        raise ApiError(400, f"{name} can't be added yet: Deck Lab can't match "
                            f"{len(built['problems'])} of its cards to Scryfall's data.", problems=built["problems"])
    if built["deck_problems"]:
        raise ApiError(400, f"{name} can't be added: its list can't be made into a deck "
                            f"({built['deck_problems'][0]['message']}).", problems=built["deck_problems"])
    token_params = {}
    if add_tokens:
        offer = _token_import(built, space, profile)
        if not offer["editable"]:
            raise ApiError(403, "You can't add token cards here.")
        source_expected = offer["source_sha256"] if tokens_source_sha256 is _CURRENT_TOKENS else tokens_source_sha256
        if source_expected != offer["source_sha256"]:
            raise _token_stale()
        if not offer["choices_ready" if confirmed else "ready"]:
            raise ApiError(400, "The precon's token cards need checking before they can be added.",
                           token_problems=offer["choice_problems" if confirmed else "problems"])
        expected = offer["sha256"] if tokens_sha256 is _CURRENT_TOKENS else tokens_sha256
        if expected != offer["sha256"]:
            raise _token_stale()
        if confirmed:
            try:
                built["token_candidates"] = precon_tokens.resolve(built["token_candidates"], file, tokens_choices)
            except ValueError as e:
                raise ApiError(400, str(e)) from None
        token_params = {"token_rows": [item["row"] for item in built["token_candidates"]["rows"]], "tokens_sha256": expected}
    plan = None
    if not built["cards_only"]:
        title = _free_title(built, space, profile) if title is None else title
        request = {"title": title, "kind": built["kind"], "space": space,
                   "fields": {"status": "built", **(fields or {})}, "lists": {"target": built["sections"]}}
        plan = saving.plan_new_deck(request, profile, notes=_notes(built, author, add_tokens, confirmed))
        saving.check_free(plan)
    whose = ce._whose(space)
    record = {"filename": built["csv_name"], "text": built["text"], "format": "collection",
              "good": built["good"], "problems": [], "dropped_basics": built["dropped"]}
    collection = ce.import_params(space, built["sha256"] if sha is None else sha, record,
                                  message=f"import {{cards}} cards into {whose} from the {name} {'drop' if built['cards_only'] else 'precon'}")
    with common.state_errors():
        cards_words = ops.message(inventory.current(), "collection.import", collection)
    refused = _precon_refused(space, whose, plan)
    deck_id, text = saving.new_deck_text(plan) if plan else (None, None)
    op = inventory.Op("precon.add", {"space": space, "kind": plan["kind"] if plan else None,
                                     "slug": plan["slug"] if plan else None, "text": text,
                                     "collection": collection, "owners": guard.accessory_owners(profile), **token_params,
                                     **({"cards_only": True} if built["cards_only"] else {}),
                                     **({"capture_filing": True} if capture_filing else {})})
    if preview:
        try:
            inventory.preview(op)
        except (inventory.Invalid, inventory.Conflict, inventory.Unavailable) as e:
            raise (refused(e) or saving._refused(e)) from None
        except ValueError as e:
            raise ApiError(409, _public(e)) from None
    message = (f"{cards_words}; cards only, no deck created" if built["cards_only"] else
               f"{cards_words}; new deck {plan['title']}" if built["good"] else
               f"add the {name} precon's deck {plan['title']} to {whose}")
    if add_tokens:
        message += f"; add {built['token_candidates']['cards']} token cards with printing and reverse face unconfirmed"
    return {"built": built, "plan": plan, "whose": whose, "deck_id": deck_id, "text": text,
            "op": op, "message": message, "refused": refused}


def _token_stale():
    return ApiError(409, "The token cards or their source list changed since this preview. Preview the precon again before adding its token cards.",
                    token_conflict=True)


def _precon_refused(space, whose, plan):
    """saving.apply_op's refused for precon.add: the collection's refusals as the Collection
    page answers them (a changed collection 409 with its rows, a full imports folder 413), a
    deck name taken meanwhile 409."""
    taken = saving.new_deck_refused(plan) if plan else lambda error: None

    def refused(e):
        if isinstance(e, (token_ops.Stale, precon_tokens.TokenConflict)):
            return _token_stale()
        if isinstance(e, ops.Stale):
            return ce._stale(space)
        if isinstance(e, ops.Missing):
            rows, now = ce._read(space, fresh=True)
            return ApiError(409, str(e), sha256=now, rows=ce._rows_json(rows))
        if isinstance(e, ops.TooLarge):
            return ApiError(413, f"The imports folder of {whose} holds {ce._mb(e.held)}, and this precon's list "
                                 f"({ce._mb(e.size)}) would take it over its limit of {e.limit // (1024 * 1024)} MB: "
                                 f"ask an admin to tidy {ops.paths.imports_dir(space)} first.")
        return taken(e)
    return refused
