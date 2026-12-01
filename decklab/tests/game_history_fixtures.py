"""Historical game and deck fixtures, seeded directly in the sandbox store."""
import copy
import json
import uuid
from unittest import mock

from decklab.lib import config, state
from decklab.lib.api.library import _deck_sections
from decklab.lib.state import rules
from decklab.tests.test_collection_edit import ROLES

STAMP = "2026-10-08T01:00:00+00:00"

DECK = """# Practice deck

- **Format:** Casual 60-card, 1v1
- **Played by:** either
- **Status:** building

## Decklist

```
Deck
4 Llanowar Elves (FDN) 227
4 Elvish Mystic
52 Forest

Sideboard
2 Pick Your Poison (MKM) 170
2 Sol Ring (ECC) 57
```
"""


def snapshot(deck_id):
    """Freeze the fixture deck in the historical game-record format."""
    summary, source = _deck_sections(deck_id, "target")
    sections = {section: [{"qty": row.quantity, "name": row.name, "set": row.set,
                           "number": row.number, "finish": row.finish} for row in rows]
                for section, rows in source.items()}
    captured = {"id": deck_id, "version": "target", "sections": sections}
    return {**captured, "sha256": rules.record_sha(captured), "title": summary["title"]}


def details(ids=("a", "b")):
    return {"duration_seconds": 1234, "seats": [{"seat_id": seat_id, "final_life": 18 + index,
            "out_reason": "conceded" if index == 0 else None, "out_order": 1 if index == 0 else None}
            for index, seat_id in enumerate(ids)]}


class MixedDeckFixture:
    def setUp(self):
        super().setUp()
        self.box.stack.enter_context(mock.patch.object(config, "REPO", self.box.root))
        self.deckfile = self.box.magic / "decks/casual/gruul-test.md"
        self.deckfile.write_text(DECK, encoding="utf-8")
        (self.deckfile.parent / "other.md").write_text(DECK.replace("Practice deck", "Other deck"), encoding="utf-8")
        (self.box.root / "config.json").write_text(json.dumps(ROLES), encoding="utf-8")
        person = DECK.replace("- **Played by:** either\n", "")
        for space, slug, title in (("user2", "r-elves", "User2 Elves"), ("user3", "m-elves", "User3 Elves")):
            path = self.box.magic / "people" / space / "decks" / "casual" / f"{slug}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(person.replace("Practice deck", title), encoding="utf-8")


class MixedFixture(MixedDeckFixture):
    def setUp(self):
        super().setUp()
        self.home = self.stored_game("casual/gruul-test", "casual/other", "home")
        self.mixed = self.stored_game("user2/casual/r-elves", "casual/gruul-test", "home")
        self.members_game = self.stored_game("user2/casual/r-elves", "user3/casual/m-elves", "user2")
        self.home_plan = self.stored_plan("casual/gruul-test", "casual/other")
        self.members_plan = self.stored_plan("user3/casual/m-elves", "user2/casual/r-elves")
        self.user2_plan = self.stored_plan("user2/casual/r-elves", "casual/gruul-test")

    def put(self, kind, content):
        record_id = uuid.uuid4().hex
        record = {"version": 1, "id": record_id, "kind": kind, "revision": 1, "created_on": STAMP,
                  "updated_on": STAMP, "updated_by": "Matt", **content}
        self.box.state.play_put(kind, record, None, state.Actor("test", "a test"), "Seed a record")
        return record_id

    def stored_game(self, a, b, space=None, notes="A private note."):
        sides = [{**snapshot(deck_id), "player": player, "mulligans": mulligans}
                 for deck_id, player, mulligans in ((a, "User2", 1), (b, "Matt", 0))]
        return self.put("games", {"date": "2026-10-08", "result": "a", "notes": notes, "sides": sides,
                                  **({"space": space} if space else {})})

    def stored_plan(self, deck_id, opponent):
        deck, other = snapshot(deck_id), snapshot(opponent)
        after = copy.deepcopy(deck["sections"])
        outgoing = after["Deck"][0]
        outgoing["qty"] -= 2
        incoming = after["Sideboard"].pop(0)
        after["Deck"].append(incoming)
        after["Sideboard"].append({**outgoing, "qty": 2})
        return self.put("sideboards", {"deck": deck, "opponent": other, "notes": "For this matchup.",
                                       "out": [{"name": "Llanowar Elves", "qty": 2}],
                                       "in": [{"name": "Pick Your Poison", "qty": 2}], "after": after})
