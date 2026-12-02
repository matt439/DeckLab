"""Home box reservations inferred from an older Alternative list, using fixture decks."""
import json

from decklab.lib import access, decks, inventory, pool
from decklab.lib.api import deck_page, editor, saving
from decklab.lib.api.common import ApiError
from decklab.lib.decks import assembled, printings, standins
from decklab.lib.state import Actor
from decklab.tests.test_assembly_completion import TABLE
from decklab.tests.test_box_check_api import BoxCheckCase, ELF, MYSTIC, POISON
from decklab.tests.test_pool import setUpModule, tearDownModule  # noqa: F401

PLANNED = f"Deck\n4 {ELF}\n20 Forest\n"
ALTERNATIVE = f"Deck\n2 {MYSTIC} (CMM) 648\n20 Forest\n\nSideboard\n1 {POISON}\n"


class ProvisionalBoxTests(BoxCheckCase):
    def setUp(self):
        super().setUp()
        self.deck("a", "A", "built", PLANNED, owned=ALTERNATIVE, built_version="owned-only", table=TABLE)

    def availability(self, deck_id="casual/a"):
        return deck_page.deck_view(deck_id, omit={"matchups"})["owned"]

    def holdings(self):
        return {held.id: held.cards for held in pool.load_pool().in_use}

    def test_only_this_box_and_competing_nonbasic_cards_are_provisional(self):
        self.deck("competing", "Competing", "idea", f"Deck\n8 {MYSTIC}\n")
        self.deck("unrelated", "Unrelated", "idea", PLANNED)
        self.deck("basics", "Basics", "idea", "Deck\n20 Forest\n")
        for deck_id in ("casual/a", "casual/competing"):
            with self.subTest(deck_id=deck_id):
                owned = self.availability(deck_id)
                self.assertTrue(owned["provisional_box"])
                self.assertFalse(owned["availability_confirmed"])
        self.assertEqual(self.availability("casual/competing")["totals"]["missing"], 2)
        for deck_id in ("casual/unrelated", "casual/basics"):
            with self.subTest(deck_id=deck_id):
                owned = self.availability(deck_id)
                self.assertFalse(owned.get("provisional_box"))
                self.assertTrue(owned["availability_confirmed"])

    def test_only_a_matching_check_confirms_an_inferred_box(self):
        observed = self.payload()
        observed["rows"][0]["quantity"] -= 1
        self.assertTrue(self.save(observed)["missing"])
        self.assertTrue(self.availability()["provisional_box"])
        self.assertTrue(self.save()["saved"])
        self.assertFalse(self.availability().get("provisional_box"))
        self.assertTrue(self.availability()["availability_confirmed"])
        self.assertEqual(self.holdings(), {"casual/a": {MYSTIC: 2, POISON: 1}})

    def test_cached_inventory_retains_counts_without_confirming_availability(self):
        deck = self.parsed()
        assembled.install(deck, "target", decks.parse_decklist(f"Deck\n2 {ELF}\n20 Forest\n"))
        self.write_parsed(deck)
        record = self.record()
        draft = json.dumps({"id": record.id, "sha256": record.sha256, "profile": "matt"})

        fresh = deck_page.deck_view(record.id, omit={"matchups"})
        self.assertTrue(fresh["owned"]["availability_confirmed"])
        self.assertEqual(fresh["assembled"]["remaining"][0]["missing"], 0)
        with inventory.pinned(self.inventory.load().replace(stale="Fixture database unavailable")):
            index = next(row for row in deck_page.decks_index()["decks"] if row["id"] == record.id)
            view = deck_page.deck_view(record.id, omit={"matchups"})
            check = editor.check_draft(draft)

        self.assertEqual(index["missing"]["target"], 0)
        self.assertFalse(index["availability_confirmed"]["target"])
        self.assertEqual(view["owned"]["rows"], fresh["owned"]["rows"])
        self.assertFalse(view["owned"]["availability_confirmed"])
        self.assertIsNone(view["assembled"]["remaining"][0]["missing"])
        self.assertIsNone(index["assembled"]["remaining"][0]["missing"])
        self.assertEqual(check["availability"]["target"]["totals"]["missing"], 0)
        self.assertFalse(check["availability"]["target"]["availability_confirmed"])

    def test_confirming_quantities_preserves_an_existing_unverified_printing_record(self):
        deck = self.parsed()
        old = [printings.PrintingLine(4, MYSTIC, "cmm", "648")]
        printings.set_printings(deck, old)  # The name count in the box only supports two.
        self.write_parsed(deck)
        receipt = self.save()
        self.assertTrue(receipt["box_confirmed"])
        self.assertFalse(receipt["printings_changed"])
        self.assertEqual(printings.printings(self.parsed()), old)

    def test_personal_alternative_and_explicit_home_box_have_independent_evidence(self):
        personal = self.member_box()
        with access.using({"profile": "user2", "email": "user2@example.com", "remote": True}):
            owned = self.availability(personal)
            self.assertFalse(owned.get("provisional_box"))
            self.assertTrue(owned["availability_confirmed"])
        deck = self.parsed()
        assembled.install(deck, "owned", deck.owned)
        self.write_parsed(deck)
        owned = self.availability()
        self.assertFalse(owned.get("provisional_box"))
        self.assertTrue(owned["availability_confirmed"])

    def test_refusing_a_new_alternative_preserves_the_original_planned_box(self):
        self.deck("a", "A", "built", PLANNED, table=TABLE)
        record = self.record()
        draft = json.dumps({"id": record.id, "sha256": record.sha256, "profile": "matt",
                            "lists": {"owned": {"Deck": [{"name": MYSTIC, "qty": 2}]}}})
        for action in (editor.check_draft, saving.save_deck):
            with self.assertRaisesRegex(ApiError, "read-only"):
                action(draft)
        self.assertEqual(self.record().sha256, record.sha256)
        self.assertIsNone(self.parsed().owned)
        self.assertEqual(assembled.sections(self.parsed()), decks.parse_decklist(PLANNED))
        self.assertEqual(self.holdings(), {"casual/a": {ELF: 4}})
        self.assertFalse(self.availability().get("provisional_box"))

    def test_raw_header_only_switch_cannot_move_legacy_reservations(self):
        record = self.record()
        text = record.text.replace("- **Built version:** owned-only", "- **Built version:** target")
        with self.assertRaisesRegex(inventory.Conflict, "Pack decks"):
            inventory.preview(inventory.Op("deck.save", {"deck_id": record.id, "base_sha256": record.sha256, "text": text}))
        self.assertEqual(self.holdings(), {"casual/a": {MYSTIC: 2, POISON: 1}})

    def test_old_missing_alternative_keeps_its_planned_reservations_after_edit(self):
        self.deck("a", "A", "built", PLANNED, built_version="owned-only", table=TABLE)
        record = self.record()
        changed = record.text.replace(f"4 {ELF}", f"2 {ELF}")
        inventory.apply(inventory.Op("deck.save", {"deck_id": record.id, "base_sha256": record.sha256, "text": changed}),
                        Actor("matt", "Matt", source="cli"), "Change the intended quantity")
        self.assertEqual(self.holdings(), {"casual/a": {ELF: 4}})
        self.assertEqual(assembled.version(self.parsed()), "target")
        self.assertEqual(self.parsed().target["Deck"][0].quantity, 2)

    def test_removing_fallback_alternative_preserves_markers_printing_and_section(self):
        self.deck("a", "A", "built", PLANNED, owned=ALTERNATIVE, table=TABLE)
        deck = self.parsed()
        standins.install_stand_ins(deck, "owned", [{"for": MYSTIC, "using": ELF, "qty": 1}])
        self.write_parsed(deck)
        record = self.record()
        raw = record.text.partition("\n## Substitutes\n")[0]
        inventory.apply(inventory.Op("deck.save", {"deck_id": record.id, "base_sha256": record.sha256, "text": raw}),
                        Actor("matt", "Matt", source="cli"), "Remove an old Alternative list")
        after = self.parsed()
        self.assertIsNone(after.owned)
        self.assertEqual(assembled.sections(after), decks.parse_decklist(ALTERNATIVE))
        self.assertEqual(standins.installed_for(after), standins.installed_for(deck))
        self.assertEqual(self.holdings(), {"casual/a": {MYSTIC: 1, ELF: 1, POISON: 1}})
        self.assertTrue(self.availability()["provisional_box"])
        self.assertTrue(self.save()["saved"])
        self.assertFalse(self.availability().get("provisional_box"))
