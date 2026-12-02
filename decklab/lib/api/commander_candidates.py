"""The Collection page's "Commanders we could build" (E9-S28): the space's free legendary creatures (and
pairs of them) ranked by how much of a Commander deck the rest of its free pool covers in their colours,
counted by the Command Zone template's role targets. Writes nothing; imported when first needed, by
feature_routes.dispatch.

    GET /api/commanders/candidates?space=<id>&limit=<n>&q=<name>    candidates_view()
    GET /api/commanders/candidate?name=<card>&partner=<card>&space=<id>
                                                            candidate_view(): one candidate's (or pair's)
                                                            free cards by name (E9-S28's second slice)

What counts is lib/decks/commander_pool.py's. The answer is the space's inventory's
(guard.require_sees_inventory: the Collection page's 403, "That collection isn't public.", for a space the
viewer may not see or that doesn't exist). Role coverage includes deliveries. Reservations come out of
physical stock, and each card's stock separates loose copies from those still on the way.

E9-S28's third slice: pairs of free cards that may be two commanders together (partners, partner with,
partner—[text] such as Friends forever, Choose a Background with a Background, Doctor's companion with a
Time Lord Doctor: lib/stats/commander.py's _pairing, each half able to lead or being that Background) rank
with the single candidates; and a card that may lead whose every copy a built deck or intact product holds
is a held row, listed apart after the free ones ("held", never mixed into the ranking), naming the decks
holding it as the Collection page names holders (collection._holders: a deck the viewer may not see is
"one of the home decks", and a product only to home's record readers).
"""
from decklab.lib import cards, pool
from decklab.lib.decks import commander_pool

from . import guard
from .card_lookup import _card_json, _shown_printing
from .carddata import _require_cards
from .collection import _integer, space_param
from .common import ApiError, MAX_NAME, _CONTROL_RE
from .precon_coverage import _collection_incomplete, _pool
from .role_cards import _tag_counts

MAX_LIMIT = 200

# _pairing's kinds in words (partner—[text] is already its words, such as "partner—Friends forever").
PAIRING_WORDS = {"partner": "partner", "partner with": "partner with", "background": "Choose a Background",
                 "doctor": "Doctor's companion"}


class _Rules:
    """lib/stats' rules, imported when first asked for (the API tests' stand-in stats module leaves its
    submodules in place): may_lead, partners (in words), pairable, pair_rule, the template's categories
    and its source."""

    def __init__(self):
        from decklab.lib.stats import commander, role_targets
        self.commander = commander
        self.may_lead = commander._can_be_commander
        self.chooses_colour = commander._chooses_colour
        self.categories = role_targets.CATEGORIES
        self.source = {"id": role_targets.SOURCE_ID, "episode": role_targets.EPISODE,
                       "episode_date": role_targets.EPISODE_DATE, "checked": role_targets.CHECKED,
                       "title": role_targets.SOURCE["title"], "url": role_targets.SOURCE["url"]}

    def partners(self, card):
        return list(self.commander._partner_abilities(card).values())

    def pairable(self, card):
        c = self.commander
        return bool(c._partner_abilities(card)) or c._is_background(card) or c._is_doctor(card)

    def pair_rule(self, a, b):
        """The pairing's words when a and b may be your two commanders (702.124), else None: _pairing's
        kinds, each half able to be a commander, or the Background a Choose a Background commander takes."""
        c = self.commander
        kind = c._pairing(a, b)
        if kind is None:
            return None
        for card in (a, b):
            if not c._can_be_commander(card) and not (kind == "background" and c._is_background(card)):
                return None
        return PAIRING_WORDS.get(kind, kind)


def _rules():
    return _Rules()


def eligibility_view(name=None, partner=None):
    """The guided editor checks only public card rules, including an optional existing commander."""
    names = _candidate_names(name, partner)
    choices = [cards.card(n) for n in names]
    for n, card in zip(names, choices):
        if card is None:
            raise ApiError(404, f"No card named {n} was found.")
        if card.get("commander_legality") != "legal":
            return {"eligible": False, "reason": f"{n} isn't legal in Commander."}
    rules = _rules()
    if len(choices) == 1:
        if rules.commander._is_background(choices[0]):
            return {"eligible": False, "reason": 'First add a commander with “Choose a Background”.'}
        if not rules.may_lead(choices[0]):
            return {"eligible": False, "reason": f"{names[0]} can't lead a Commander deck."}
    elif names[0] == names[1] or not rules.pair_rule(*choices):
        return {"eligible": False, "reason": f"{names[0]} and {names[1]} can't be commanders together."}
    return {"eligible": True}


def _copies(name, free, physical):
    return {"free": physical[name], "incoming": free[name] - physical[name]}


def _faces(row, free, physical, rules):
    return [{"name": n, **_copies(n, free, physical), "card": _card_json(c, _shown_printing(c)),
             "colour_choice": rules.chooses_colour(c)}
            for n in row["names"] for c in [cards.card(n)]]


def candidates_view(space=None, limit=None, q=None):
    """GET /api/commanders/candidates: {"space", "candidates" (single candidates and pairs, best first by
    the same coverage, at most limit; each with "kind" ("single" or "pair"), "names", "faces" ([{"name",
    "free" (physical), "incoming", "card"}], one a name), its first face's "card" and "free" copies,
    and a pair's "pairing"). With q, match the name before limiting results, exact name first.
    "total" (how many there are), "pairs" ({"found", "left_out", "untried"}: commander_pool.pairs' caps),
    "held" (held rows, best first, at most commander_pool.MAX_HELD, each with "held_by": [{"id", "title",
    "quantity"}], a deck the viewer may not see by its space's words and no id), "held_total", "source"
    (the role targets' template), "tags_available" (False when the card data holds no role tag: every
    role count is then 0), "collection_incomplete" (whether counted stock is incomplete or provisional).
    Each candidate says whether its pregame colour choice can affect its printed-colour coverage.
    403 as the Collection page for a space the viewer may not see."""
    space = space_param(space)
    guard.require_sees_inventory(space)
    limit = _integer(limit, "limit", commander_pool.LIMIT, MAX_LIMIT)
    if q is not None and (not isinstance(q, str) or len(q) > MAX_NAME or _CONTROL_RE.search(q)):
        raise ApiError(400, "Enter part of a commander's name.")
    query = cards.fold((q or "").strip())
    _require_cards()
    p = _pool(space)
    free = pool.free_copies(p, separate_arrivals=True)
    physical = pool.physical_free_copies(p, free)
    rules = _rules()
    singles = commander_pool.candidates(free, cards.card, rules.may_lead, rules.categories, rules.partners)
    paired, caps = commander_pool.pairs(free, cards.card, rules.pairable, rules.pair_rule, rules.categories,
                                        commander_pool.MAX_PAIRABLE, commander_pool.MAX_PAIRS, query=query)
    ranked = commander_pool.best_first([row for row in singles + paired if query in cards.fold(row["name"])])
    if query:
        ranked.sort(key=lambda row: cards.fold(row["name"]) != query)
    shown = []
    for row in ranked[:limit]:
        faces = _faces(row, free, physical, rules)
        shown.append({**row, "faces": faces, "free": faces[0]["free"], "card": faces[0]["card"],
                      "colour_choice": any(face["colour_choice"] for face in faces)})
    held_rows = commander_pool.held(p.owned, free, cards.card, rules.may_lead, rules.categories, rules.partners)
    held_rows = [row for row in held_rows if query in cards.fold(row["name"])]
    from .collection import _holders
    sees = guard.deck_reader()
    held = []
    for row in held_rows[:commander_pool.MAX_HELD]:
        faces = _faces(row, free, physical, rules)
        held.append({**row, "faces": faces, "free": 0, "card": faces[0]["card"], "colour_choice": faces[0]["colour_choice"],
                     "held_by": _holders(p, row["name"], sees)})
    tagged = _tag_counts()
    return {"space": space, "candidates": shown, "total": len(ranked), "pairs": caps,
            "held": held, "held_total": len(held_rows), "source": rules.source,
            "collection_incomplete": _collection_incomplete(p),
            "tags_available": any(tagged.get(role) for role in cards.ROLES)}


def _name(value, what):
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_NAME or _CONTROL_RE.search(value):
        raise ApiError(400, f"{what} is required: the candidate's card name, 1-{MAX_NAME} characters.")
    return value.strip()


def _candidate_names(name, partner):
    names = [_name(name, "name")]
    if partner not in (None, ""):
        names.append(_name(partner, "partner"))
    _require_cards()
    return [cards.resolve(name) or name for name in names]


def candidate_view(name=None, space=None, partner=None):
    """GET /api/commanders/candidate?name=&partner=&space=: one candidate's free cards by name
    (commander_pool.cards_for), each with "card" (its JSON, for its picture): {"space", "name", "names",
    "colours", "categories", "others", "source", "pairing" (a pair's words, else None), "held_by" (a held
    candidate's holders, as candidates_view's; [] for a free one), "colour_choice" (whether a pregame
    colour choice could change the coverage), "collection_incomplete" (as in the ranking)}.
    partner names a pair's second card.
    The same reading rule as candidates_view (403 first); then 400 for a missing or malformed name and
    404 for a card (or pair) that isn't a candidate in the space (no copy free and not held, not legal in
    Commander, or not one that may be a commander, or two that can't be commanders together), naming no
    deck holding it."""
    space = space_param(space)
    guard.require_sees_inventory(space)
    names = _candidate_names(name, partner)
    p = _pool(space)
    free = pool.free_copies(p, separate_arrivals=True)
    physical = pool.physical_free_copies(p, free)
    rules = _rules()
    held = [n for n, qty in p.owned.items() if qty > 0 and free.get(n, 0) <= 0] if len(names) == 1 else []
    found = commander_pool.cards_for(names if len(names) == 2 else names[0], free, cards.card, rules.may_lead,
                                     rules.categories, pair_rule=rules.pair_rule, held=held)
    if found is None:
        what = " and ".join(names)
        raise ApiError(404, f"{what} isn't a commander we could build from this collection: it needs a copy "
                            "free (or held by a deck), to be legal in Commander and to be able to lead a deck"
                            + (", and the two must be able to be commanders together." if len(names) == 2 else "."))

    def pictured(rows):
        return [{**row, **_copies(row["name"], free, physical), "card": _card_json(c, _shown_printing(c))}
                for row in rows for c in [cards.card(row["name"])]]

    for part in found["categories"]:
        part["cards"] = pictured(part["cards"])
    found["others"]["cards"] = pictured(found["others"]["cards"])
    leads = [cards.card(n) for n in names]
    identity = set().union(*(lead.get("color_identity") or () for lead in leads))
    pairing = rules.pair_rule(*leads) if len(leads) == 2 else None
    held_by = []
    if len(names) == 1 and free.get(names[0], 0) <= 0:
        from .collection import _holders
        held_by = _holders(p, names[0], guard.deck_reader())
    return {"space": space, "name": " and ".join(names), "names": names,
            "colours": [x for x in "WUBRG" if x in identity], **found, "source": rules.source,
            "pairing": pairing, "held_by": held_by, "collection_incomplete": _collection_incomplete(p),
            "colour_choice": any(rules.chooses_colour(lead) for lead in leads)}
