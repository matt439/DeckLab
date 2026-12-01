"""Editor kit choices and older player-bearing drafts on a disposable inventory."""
import csv
import io
from unittest import mock

from decklab.lib import access, accessories, api, decks, inventory
from decklab.lib.api import saving
from decklab.lib.inventory import files
from decklab.tests.test_api import _write
from decklab.tests.test_api_permissions import PermissionTestCase
from decklab.tests.test_editor import sandbox_accessories


DECK_ID = "casual/player-kit"
DECK = """# Player kit fixture

- **Format:** Casual 60-card, 1v1
- **Status:** {status}
{built}{kit}
## Decklist

```
Deck
4 Llanowar Elves (FDN) 227
56 Forest
```

## Owned vs needed

| Card | Need | Owned | Missing | ~AUD each | ~AUD missing | Notes |
|---|---|---|---|---|---|---|
| Llanowar Elves | 4 | 4 | 0 | | | |
| **Total to buy** | | | **0** | | | |

## Notes

Keep this fixture prose.
"""


class CollectorKitSaveTests(PermissionTestCase):
    STATUS = "built"

    def setUp(self):
        super().setUp()
        sandbox_accessories(self)
        self.backend = inventory.backend()
        self.deck_path = self.box.magic / "decks/casual/player-kit.md"
        self.rows = []
        for owner, prefix in (("home", "first"), ("home", "next"), ("user2", "foreign")):
            for kind in ("sleeves", "deck_box"):
                self.rows.append({"id": f"{prefix}-{kind.replace('_', '-')}", "kind": kind, "owner": owner,
                                  "brand": "Fixture", "name": f"{prefix} {kind}", "quantity": 120 if kind == "sleeves" else 2,
                                  "capacity": "" if kind == "sleeves" else 100})
        self.write_accessories()
        self.write_deck("first-sleeves", "first-deck-box")

    def write_accessories(self):
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=accessories.FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(self.rows)
        _write(self.box.magic / "accessories.csv", stream.getvalue())

    def write_deck(self, sleeves=None, deck_box=None):
        kit = "".join(f"- **{header}:** {value}\n" for header, value in
                      (("Sleeves", sleeves), ("Deck box", deck_box)) if value)
        built = "- **Built version:** target\n" if self.STATUS == "built" else ""
        _write(self.deck_path, DECK.format(kit=kit, status=self.STATUS, built=built))

    def saved_deck(self):
        saved = self.backend.load().deck(DECK_ID)
        return decks.parse_deck(saved.data, saved.slug, saved.kind, space=saved.space)

    def save(self, fields, *, profile="matt", sha=None, **extra):
        if sha is None:
            sha = self.backend.load().deck(DECK_ID).sha256
        with access.using({"profile": profile, "email": "", "remote": True}), inventory.pinned():
            return api.save_deck(self.body(profile, id=DECK_ID, sha256=sha, fields=fields, **extra))

    def check(self, fields, *, profile="matt", sha=None, **extra):
        if sha is None:
            sha = self.backend.load().deck(DECK_ID).sha256
        with access.using({"profile": profile, "email": "", "remote": True}), inventory.pinned():
            return api.check_draft(self.body(profile, id=DECK_ID, sha256=sha, fields=fields, **extra))

    def test_older_draft_ignores_the_player_and_applies_its_other_changes(self):
        fields = {"player": "wife", "archetype": "Elves", "sleeves": "next-sleeves"}
        choice = [{"field": "sleeves", "id": "next-sleeves"}]
        self.assertTrue(self.check(fields, kit_rows=choice)["ok"])
        with mock.patch.object(self.backend, "apply", wraps=self.backend.apply) as applied:
            result = self.save(fields, kit_rows=choice)
        applied.assert_called_once()
        self.assertEqual((applied.call_args.args[0].kind, applied.call_args.args[1].id), ("deck.save", "matt"))
        self.assertNotIn("player", result["deck"]["fields"])
        deck = self.saved_deck()
        self.assertEqual((deck.player, deck.sleeves, deck.deck_box), (None, "next-sleeves", "first-deck-box"))
        self.assertEqual(deck.get_field("Archetype"), "Elves")
        self.assertIn("Keep this fixture prose.", deck.text)

    def test_legacy_free_text_and_an_explicit_clear(self):
        self.save({"sleeves": "old green sleeves", "deck_box": None})
        deck = self.saved_deck()
        self.assertEqual((deck.sleeves, deck.deck_box), ("old green sleeves", None))

    def test_former_player_cannot_replace_or_inspect_the_collectors_kit_by_sending_an_old_draft(self):
        fields = {"player": "wife", "sleeves": "next-sleeves"}
        before = files.render(self.backend.load())
        with mock.patch.object(saving, "_check_kit_rows", side_effect=AssertionError("Kit reader ran")):
            for endpoint in (self.check, self.save):
                self.assertApiError(403, lambda: endpoint(fields, profile="user1",
                                    kit_rows=[{"field": "sleeves", "id": "next-sleeves"}]))
        self.assertEqual(files.render(self.backend.load()), before)

    def test_foreign_kit_is_refused(self):
        before = self.deck_path.read_bytes()
        self.assertApiError(400, lambda: self.save({"sleeves": "foreign-sleeves"}))
        self.assertEqual(self.deck_path.read_bytes(), before)

    def test_recognized_kit_rows_match_the_submitted_fields(self):
        for wrong in (None, [{"id": "next-sleeves"}], [{"field": "sleeves", "id": "first-sleeves"}],
                      [{"field": "deck_box", "id": "next-deck-box"}],
                      [{"field": "sleeves", "id": "next-sleeves"}] * 2):
            for endpoint in (self.check, self.save):
                with self.subTest(wrong=wrong, call=endpoint.__name__):
                    self.assertApiError(400, lambda: endpoint({"sleeves": "next-sleeves"}, kit_rows=wrong))

    def test_a_deleted_reviewed_id_is_never_saved_as_unchecked_text(self):
        before = self.deck_path.read_bytes()
        fields = {"deck_box": "next-deck-box"}
        reviewed = [{"field": "deck_box", "id": "next-deck-box"}]
        self.assertTrue(self.check(fields, kit_rows=reviewed)["ok"])
        apply = self.backend.apply

        def remove_before_operation(op, *args, **kwargs):
            self.rows = [row for row in self.rows if row["id"] != "next-deck-box"]
            self.write_accessories()
            return apply(op, *args, **kwargs)

        with mock.patch.object(self.backend, "apply", side_effect=remove_before_operation):
            self.assertApiError(409, lambda: self.save(fields, kit_rows=reviewed))
        for endpoint in (self.check, self.save):
            self.assertApiError(409, lambda: endpoint(fields, kit_rows=reviewed))
        self.assertEqual(self.deck_path.read_bytes(), before)

    def test_a_changed_kind_is_rechecked(self):
        self.rows = [dict(row, kind="sleeves", capacity="") if row["id"] == "next-deck-box" else row
                     for row in self.rows]
        self.write_accessories()
        self.assertApiError(409, lambda: self.save({"deck_box": "next-deck-box"},
                            kit_rows=[{"field": "deck_box", "id": "next-deck-box"}]))

    def test_stale_deck_sha_refuses_before_any_assignment(self):
        sha = self.backend.load().deck(DECK_ID).sha256
        _write(self.deck_path, self.deck_path.read_text(encoding="utf-8") + "\nAnother fixture edit.\n")
        before = self.deck_path.read_bytes()
        self.assertApiError(409, lambda: self.save({"sleeves": "next-sleeves"}, sha=sha))
        self.assertEqual(self.deck_path.read_bytes(), before)


class BuildingCollectorKitSaveTests(CollectorKitSaveTests):
    STATUS = "building"

    def test_making_a_building_deck_an_idea_frees_its_kit(self):
        self.save({"status": "idea"})
        deck = self.saved_deck()
        self.assertEqual((deck.status, deck.sleeves, deck.deck_box), ("idea", None, None))
