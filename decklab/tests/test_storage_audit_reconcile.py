"""A physical section count changes only the selected, provable loose copies."""
from collections import Counter
from unittest import mock

from decklab.lib import inventory, pool, storage_setting
from decklab.lib.api import collection_storage_reconcile as reconcile, collection_storage_sections as sections
from decklab.lib.inventory.model import TokenRow
from decklab.tests.test_collection_edit import CollectionEditTestCase


class ReconcileTests(CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.setup = storage_setting.read("home", seed=False)
        self.snapshot = inventory.current()
        self.pool = self.enterContext(mock.patch.object(pool, "load_pool", return_value=pool.Pool(Counter(), {}, [])))

    def section(self, label="Green creatures"):
        with inventory.pinned(self.snapshot):
            found, _ = sections.build("home", self.setup, ())
        return next(s for s in found if s["label"] == label)

    @staticmethod
    def difference(row, observed):
        return {**row, "expected": row["quantity"], "observed": observed}

    def apply(self, section, differences, choices=None):
        if choices is None:
            choices = {row["key"]: "scanned" for row in differences}
        return reconcile.apply_choices(self.snapshot, "home", self.setup, section, differences, choices)

    def test_accept_selected_loose_counts_preserving_packed_copies_other_rows_and_metadata(self):
        exact = Counter({("Llanowar Elves", "fdn", "227", "nonfoil"): 2})
        deck = pool.InUse("casual/test", "Test", "built", Counter({"Llanowar Elves": 2}), recorded=exact)
        self.pool.return_value = pool.Pool(Counter(), {}, [deck])
        section = self.section()
        elf = next(row for row in section["rows"] if row["name"] == "Llanowar Elves")
        mystic = next(row for row in section["rows"] if row["name"] == "Elvish Mystic")
        diffs = [self.difference(elf, 1), self.difference(mystic, 4)]
        opts = reconcile.review_options(self.snapshot, "home", self.setup, section, diffs)
        self.assertEqual(opts[elf["key"]], {"owned": 5, "next_owned": 3, "blocked": None})
        after = self.apply(section, diffs, {elf["key"]: "scanned", mystic["key"]: "current"})
        before_rows = {r.name: r for r in self.snapshot.collection().rows}
        after_rows = {r.name: r for r in after.collection().rows}
        self.assertEqual(after_rows, {**before_rows, elf["name"]: before_rows[elf["name"]].replace(quantity=3)})
        self.assertIs(self.apply(section, diffs, {elf["key"]: "current"}), self.snapshot)

    def test_final_copy_removes_only_its_location(self):
        self.snapshot = self.snapshot.with_locations("home", {("fdn", "227", "nonfoil"): "Row 1",
                                                              ("cmm", "648", "nonfoil"): "Row 1"})
        section = self.section()
        row = next(r for r in section["rows"] if r["name"] == "Elvish Mystic")
        after = self.apply(section, [self.difference(row, 0)])
        self.assertEqual(after.locations_of(), {("fdn", "227", "nonfoil"): "Row 1"})
        self.assertNotIn(row["name"], [r.name for r in after.collection().rows])

    def test_unlisted_printing_added_at_selected_location_without_guessing_metadata(self):
        self.setup = {"ready": True, "storage": {"default": "box", "containers": [
            {"id": "box", "name": "Box", "order": "set", "sections": []},
            {"id": "binder", "name": "Binder", "order": "name", "sections": ["Page 1"]}]}}
        section = self.section("Page 1")
        row = {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227", "finish": "foil",
               "key": "fdn|227|foil", "expected": 0, "observed": 2, "estimated": False}
        after = self.apply(section, [row])
        card = next(r for r in after.collection().rows if r.finish == "foil")
        self.assertEqual((card.qty, card.condition, card.language, card.notes), (2, "", "", ""))
        self.assertEqual(after.locations_of()[("fdn", "227", "foil")], "Binder, Page 1")
        elsewhere = {**row, "finish": "nonfoil", "key": "fdn|227|nonfoil"}
        self.assertApiError(409, self.apply, section, [row, elsewhere], contains="filed elsewhere")

    def test_new_printing_cannot_enter_wrong_colour_divider(self):
        row = {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227", "finish": "foil",
               "key": "fdn|227|foil", "expected": 0, "observed": 2, "estimated": False}
        self.assertApiError(409, self.apply, self.section("White creatures"), [row], contains="different storage divider")

    def test_reject_unproven_allocation_after_adding_a_second_printing(self):
        deck = pool.InUse("casual/test", "Test", "built", Counter({"Llanowar Elves": 2}))
        self.pool.return_value = pool.Pool(Counter(), {}, [deck])
        section = self.section()
        row = {"name": "Llanowar Elves", "set": "fdn", "collector_number": "227", "finish": "foil",
               "key": "fdn|227|foil", "expected": 0, "observed": 2, "estimated": False}
        self.assertApiError(409, self.apply, section, [row], contains="packed cards")

    def test_unambiguous_token_preserves_id_and_notes_ambiguous_rows_remain_unchanged(self):
        row = TokenRow.make(front="Goblin", set="tfdn", front_collector_number="1", finish="nonfoil", quantity=4,
                            notes="Fixture note", id=81)
        self.snapshot = self.snapshot.with_tokens("home", [row])
        section = self.section("Token cards")
        after = self.apply(section, [self.difference(section["rows"][0], 2)])
        updated, = after.token_set("home").rows
        self.assertEqual((updated.id, updated.notes, updated.qty), (81, "Fixture note", 2))
        self.snapshot = self.snapshot.with_tokens("home", [row, TokenRow.make(row.as_dict(), notes="Elsewhere", id=82)])
        section = self.section("Token cards")
        diffs = [self.difference(section["rows"][0], 3)]
        self.assertApiError(409, self.apply, section, diffs, contains="one physical token row")

    def test_estimated_stale_and_overflowing_choices_cannot_write(self):
        section = self.section()
        first = section["rows"][0]
        diff = self.difference(first, 2**31)
        self.assertApiError(409, self.apply, section, [diff], contains="supported range")
        self.assertApiError(409, self.apply, section, [{**diff, "estimated": True}], contains="estimate")
        self.assertApiError(409, self.apply, section, [{**diff, "expected": 0}], contains="loose count changed")
