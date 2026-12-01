"""Whole accessory-record recovery in guarded disposable PostgreSQL fixtures."""
import copy
import json
import os
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest import mock

from decklab.lib import access, accessories, config, inventory
from decklab.lib.api import accessory_undo as api
from decklab.lib.inventory import Op, accessory_undo as undo, pg, rules
from decklab.lib.state import Actor
from decklab.lib.state import pg as state_pg
from decklab.tests import accessory_undo_support as fixture, db_support, household_config

ACTOR = Actor("matt", "Matt", source="web", via="tunnel")
TABLES = (*db_support.INVENTORY_TABLES, "collection_import_content", "inventory_revision", "decks_revision",
          "visibility", "audit.change_set", "audit.row_change")
OMIT = object()


class AccessoryRecordUndoPgTests(db_support.DbTestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="decklab-accessory-record-undo-pg-")
        cls.addClassCleanup(folder.cleanup)
        path = Path(folder.name) / "config.json"
        path.write_text(json.dumps({"profiles": household_config.PROFILES}), encoding="utf-8")
        for patcher in (mock.patch.object(config, "CONFIG_FILE", path),
                        mock.patch.dict(os.environ, {config.EXTRA_ENV: ""})):
            patcher.start()
            cls.addClassCleanup(patcher.stop)
        super().setUpClass()
        if not cls.dbname.startswith(db_support.PREFIX):
            raise AssertionError("Record recovery needs a disposable database")
        db_support.seed_membership(cls.dbname, household_config.PROFILES)

    def setUp(self):
        db_support.reset(self.dbname, (*db_support.INVENTORY_TABLES, "visibility"))
        initial = fixture.snapshot().replace(imports={})
        deck = initial.deck("casual/fixture")
        initial = initial.with_deck(replace(deck, text=deck.text.replace("- **Sleeves:** a-sleeves\n", "")))
        pg.write_model(initial, ACTOR, "Seed unused photographed record fixture", contents={}, dbname=self.dbname,
                       decks=True, images={"a-sleeves.jpg": b"synthetic fixture picture",
                                           "c-hidden.jpg": b"synthetic private picture"})
        self.backend = pg.PgInventory(dbname=self.dbname, breaker=state_pg.Breaker())
        self.addCleanup(inventory.use(self.backend))
        self.enterContext(access.using({"profile": "matt", "email": "matt@example.com", "remote": True}))

    def sql(self, statement, args=()):
        with self.connect("ro") as c:
            return c.execute(statement, args).fetchall()

    def persisted(self):
        return {table: self.sql(f"select row_to_json(t)::text from {table} t order by 1") for table in TABLES}

    def fresh(self):
        return pg.PgInventory(dbname=self.dbname, breaker=state_pg.Breaker()).load()

    def edit(self, fields, rid="a-sleeves", owners=fixture.OWNERS):
        listing = accessories.from_sheet(self.fresh().accessories, strict=True)
        inventory.apply(Op("accessory.edit", {"id": rid, "row": fields, "image": "keep", "owners": owners,
            "sha256": accessories.view_sha256(listing, owners)}), ACTOR, "Correct a disposable accessory record")
        return self.sql("select max(id) from audit.change_set")[0][0]

    def add(self, kind, quantity=1, name="Record fixture"):
        from decklab.tests.test_accessory_fetch import jpeg
        listing = accessories.from_sheet(self.fresh().accessories, strict=True)
        _, summary = inventory.apply(Op("accessory.add", {"row": {"kind": kind, "owner": "home",
            "name": name, "quantity": quantity, "capacity": "100" if kind == "deck_box" else "",
            "crop": "0.1,0.1,0.8,0.8", "notes": "Historical record note"},
            "owners": fixture.OWNERS, "image": jpeg(), "sha256": accessories.view_sha256(listing, fixture.OWNERS)}),
            ACTOR, "Add an unused photographed record fixture")
        return summary.extra["id"]

    def apply(self, cid, preview, confirm_record=True, **extra):
        body = {"profile": "matt", "id": cid, "expect": preview["expect"], **extra}
        if confirm_record is not OMIT:
            body["confirm_record"] = confirm_record
        return api.apply_accessory_undo(json.dumps(body).encode())

    def kit(self, rid):
        deck = self.fresh().deck("casual/fixture")
        return inventory.apply(Op("kit.set", {"holders": [{"id": deck.id, "expected": deck.sha256}],
            "changes": [{"holder": deck.id, "field": "sleeves", "value": rid}], "owners": fixture.OWNERS}),
            ACTOR, "Assign a disposable kit fixture")

    def assert_other_data(self, before, snapshot):
        after = self.persisted()
        for table in TABLES:
            if table not in ("accessory", "decks_revision", "audit.change_set", "audit.row_change"):
                self.assertEqual(after[table], before[table], table)
        self.assertEqual(self.fresh().accessory_images, snapshot.accessory_images)

    def test_kind_and_quantity_changes_restore_the_whole_record(self):
        switches = state_pg.PgStore(dbname=self.dbname, breaker=state_pg.Breaker())
        switches.visibility_set("home", "accessories", True, ACTOR, "Synthetic current owner visibility")
        self.add("deck_box", name="A box survivor")
        self.add("playmat", name="A playmat survivor")
        cases = ((("sleeves", 0), ("deck_box", 1)), (("deck_box", 1), ("sleeves", 100)),
                 (("sleeves", 100), ("playmat", 0)), (("playmat", 0), ("deck_box", 2)))
        for number, (historical, current) in enumerate(cases):
            old_kind, old_quantity = historical
            kind, quantity = current
            rid = self.add(old_kind, old_quantity, f"Middle record fixture {number}")
            cid = self.edit({"kind": kind, "quantity": quantity,
                             "capacity": "40" if kind == "deck_box" else "", "notes": "Changed record note"}, rid)
            source, before, snapshot = self.backend.undo_audit(cid), self.persisted(), self.fresh()
            with self.subTest(historical=historical, current=current):
                preview = api.accessory_undo_view(cid)
                self.assertEqual((preview["action"], preview["record_confirmation_required"]), ("accessory_record_update", True))
                self.assertEqual(len(preview["restored"]), 11)
                self.assertEqual(preview["restored"], undo.stock_meta(source[0]["before"]))
                self.assertEqual([field["field"] for field in preview["fields"]],
                                 [field for field in undo.RECORD_FIELDS if source[0]["before"][field] != source[0]["after"][field]])
                receipt = self.apply(cid, preview)
                self.assertEqual(receipt["restored"], preview["restored"])
                expected = sorted([source[0]["before"] if row["id"] == rid else row for row in undo.raw_rows(snapshot)],
                                  key=rules.accessory_sort_key)
                self.assertEqual(undo.raw_rows(self.fresh()), expected)
                actual = self.backend.undo_audit(self.sql("select max(id) from audit.change_set")[0][0])
                self.assertEqual(len(actual), 1)
                self.assertEqual((actual[0]["op"], actual[0]["before"], actual[0]["after"]),
                                 ("UPDATE", source[0]["after"], source[0]["before"]))
                self.assertEqual(receipt["revision"], str(actual[0]["id"]))
                self.assertEqual(self.backend.undo_audit(cid), source)
                self.assert_other_data(before, snapshot)

    def test_kind_and_quantity_record_rechecks_holder_before_undo(self):
        self.edit({"kind": "playmat", "quantity": 40})
        cid = self.edit({"kind": "sleeves", "quantity": 100})
        preview = api.accessory_undo_view(cid)
        self.kit("b-shared")
        self.assertEqual(api.accessory_undo_view(cid)["expect"], preview["expect"])
        known = self.fresh()
        self.apply(cid, preview)
        self.assertEqual(self.fresh().decks, known.decks)
        cid = self.edit({"kind": "sleeves", "quantity": 100})
        preview = api.accessory_undo_view(cid)
        self.kit("a-sleeves")
        before = self.persisted()
        with self.assertRaises(api.ApiError) as error:
            self.apply(cid, preview)
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(self.persisted(), before)
        with self.assertRaises(api.ApiError) as held:
            api.accessory_undo_view(cid)
        self.assertEqual(held.exception.status, 409)

    def test_record_consent_is_exact_exclusive_and_not_reused_for_zero_or_single_category_sources(self):
        cid = self.edit({"kind": "playmat", "quantity": 1})
        preview, before = api.accessory_undo_view(cid), self.persisted()
        for value in (OMIT, None, False, 1, "true", [], {}):
            with self.subTest(consent=value), self.assertRaises(api.ApiError) as error:
                self.apply(cid, preview, confirm_record=value)
            self.assertEqual(error.exception.status, 400)
            self.assertEqual(self.persisted(), before)
        for flag in ("reason", "confirm_restore", "confirm_stock", "confirm_owner", "confirm_kind"):
            for value in (None, True):
                with self.subTest(flag=flag, value=value), self.assertRaises(api.ApiError) as error:
                    self.apply(cid, preview, **{flag: value})
                self.assertEqual(error.exception.status, 400)
                self.assertEqual(self.persisted(), before)
        with access.using({"profile": "user2", "email": "user2@example.com", "remote": True}), \
                self.assertRaises(api.ApiError) as hidden:
            api.apply_accessory_undo(json.dumps({"profile": "user2", "id": cid, "expect": "bad", "confirm_record": None}).encode())
        self.assertEqual((hidden.exception.status, hidden.exception.message), (404, api.NO_CHANGE))
        self.assertEqual(self.persisted(), before)
        for fields, action in (({"notes": "Metadata only"}, "accessory_update"),
                               ({"quantity": 2}, "accessory_stock_update"),
                               ({"kind": "deck_box", "capacity": "100"}, "accessory_kind_update")):
            cid = self.edit(fields)
            preview, before = api.accessory_undo_view(cid), self.persisted()
            self.assertEqual(preview["action"], action)
            with self.assertRaises(api.ApiError) as error:
                self.apply(cid, preview)
            self.assertEqual(error.exception.status, 400)
            self.assertEqual(self.persisted(), before)

    def test_global_mixed_source_is_not_partial(self):
        listing = accessories.from_sheet(self.fresh().accessories, strict=True)
        class Mixed:
            kind = "fixture.mixed-record"
            def run(inner, snapshot):
                after, summary = Op("accessory.edit", {"id": "a-sleeves", "row": {"kind": "playmat", "quantity": 1},
                    "owners": fixture.OWNERS, "image": "keep", "sha256": accessories.view_sha256(listing, fixture.OWNERS)}).run(snapshot)
                return after.with_accessories([{**row, "notes": "Private unrelated source mutation"} if row["id"] == "c-hidden" else row
                                               for row in undo.raw_rows(after)]), summary
        inventory.apply(Mixed(), ACTOR, "Mixed disposable record source")
        cid, before = self.sql("select max(id) from audit.change_set")[0][0], self.persisted()
        with self.assertRaises(api.ApiError) as hidden:
            api.accessory_undo_view(cid)
        self.assertEqual((hidden.exception.status, hidden.exception.message), (404, api.NO_CHANGE))
        self.assertEqual(self.persisted(), before)

    def test_wrong_actual_owner_kind_quantity_and_direct_audit_reason_roll_back_then_same_review_saves(self):
        cid = self.edit({"kind": "playmat", "quantity": 0})
        preview, before, snapshot = api.accessory_undo_view(cid), self.persisted(), self.fresh()
        original = undo.verify_saved
        for field, value in (("owner", "shared"), ("kind", "playmat"), ("quantity", "0")):
            def wrong(old, after, plan, actual):
                actual = copy.deepcopy(actual)
                actual[0]["after"][field] = value
                return original(old, after, plan, actual)
            with self.subTest(field=field), mock.patch.object(undo, "verify_saved", side_effect=wrong), self.assertRaises(api.ApiError) as error:
                self.apply(cid, preview)
            self.assertEqual(error.exception.status, 409)
            self.assertEqual(self.persisted(), before)
            self.assertEqual(self.fresh(), snapshot)
        operation = undo.MetadataRestore(cid, fixture.OWNERS, preview["expect"], store=self.backend, confirm_record=True)
        with self.assertRaises(inventory.Conflict):
            inventory.apply(operation, ACTOR, "Direct disposable record recovery", reason="Unreviewed fixture reason")
        self.assertEqual(self.persisted(), before)
        self.assertEqual(self.fresh(), snapshot)
        self.assertEqual(self.apply(cid, preview)["restored"], preview["restored"])
        self.assertEqual(self.sql("select reason from audit.change_set order by id desc limit 1"), [(None,)])

    def test_scoped_hidden_compound_edit_preserves_preview_but_visible_change_and_record_aba_refuse(self):
        cid = self.edit({"kind": "deck_box", "quantity": 1, "capacity": "100"})
        preview = api.accessory_undo_view(cid)
        self.edit({"kind": "playmat", "quantity": 1}, "c-hidden", frozenset({"user3"}))
        self.assertEqual(api.accessory_undo_view(cid)["expect"], preview["expect"])
        self.edit({"notes": "Shared correction"}, "b-shared")
        before = self.persisted()
        with self.assertRaises(api.ApiError) as stale:
            self.apply(cid, preview)
        self.assertEqual(stale.exception.status, 409)
        self.assertEqual(self.persisted(), before)
        self.edit({"kind": "sleeves", "quantity": 100, "capacity": ""})
        self.edit({"kind": "deck_box", "quantity": 1, "capacity": "100"})
        before = self.persisted()
        with self.assertRaises(api.ApiError) as aba:
            api.accessory_undo_view(cid)
        self.assertEqual(aba.exception.status, 409)
        self.assertEqual(self.persisted(), before)
