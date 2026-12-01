"""Retired purchase targets survive ordinary edits, exports and legacy queue imports."""
import argparse
import contextlib
import csv
import io

from decklab.db import inv_orders
from decklab.lib import inventory
from decklab.lib.inventory import Op, files, orders, pg_snapshot, pg_targets, rules, table_rows
from decklab.lib.state import Invalid
from decklab.tests import test_inventory_pg_snapshot_module as snapshot_fixture
from decklab.tests.test_collection_edit import CollectionEditTestCase


class WatchlistTargetBackendTests(CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        row = {**dict.fromkeys(orders.QUEUE_FIELDS, ""), "name": "Llanowar Elves",
               "quantity": "3", "printing": "any", "finish": "nonfoil", "state": "ready"}
        (self.box.magic / "watchlist.csv").write_bytes(rules.csv_bytes([row], orders.QUEUE_FIELDS))

    def current(self):
        return self.backend.load()

    def command(self, *words):
        parser = argparse.ArgumentParser()
        inv_orders.register(parser.add_subparsers())
        args = parser.parse_args(["watchlist", *words])
        output = io.StringIO()
        with contextlib.redirect_stdout(output), inventory.pinned():
            self.assertEqual(args.func(args), 0)
        return output.getvalue()

    def test_cli_no_longer_offers_the_target_flag(self):
        before = files.render(self.current(), decks=True)
        with self.assertRaises(SystemExit) as refused, contextlib.redirect_stderr(io.StringIO()):
            self.command("set", "#1", "--buy-under-aud", "2.50", "-m", "Retired setting")
        self.assertEqual(refused.exception.code, 2)
        self.assertEqual(files.render(self.current(), decks=True), before)

    def test_legacy_targets_survive_queue_edits_and_round_trip_with_both_csv_headers(self):
        initial = self.current().watchlist.rows[0].as_dict()
        initial["buy_under_aud"] = "2.50"
        (self.box.magic / "watchlist.csv").write_bytes(rules.csv_bytes([initial], orders.QUEUE_FIELDS))
        self.command("set", "#1", "--quantity", "4", "-m", "Update queue quantity")
        exported, = csv.DictReader(io.StringIO(self.command("list", "--csv")))
        self.assertEqual((exported["quantity"], exported["buy_under_aud"]), ("4", "2.50"))

        path = self.box.root / "legacy-queue.csv"
        for quantity, archived in enumerate((None, "", "1.25"), 5):
            row = {**exported, "quantity": str(quantity)}
            if archived is None:
                row.pop("buy_under_aud")
            else:
                row["buy_under_aud"] = archived
            path.write_bytes(rules.csv_bytes([row], list(row)))
            self.command("apply", "--csv", str(path), "-m", "Import queue quantities")
            current = self.current().watchlist.rows[0]
            self.assertEqual((current.quantity, current.buy_under_aud), (str(quantity), "2.50"))

    def test_optional_column_old_schema_refuses_chosen_values_and_synthesizes_blank_reads(self):
        before = self.current()
        with self.assertRaisesRegex(Invalid, "migration 0026"):
            Op("watchlist.set", {"select": "#1", "values": {"buy_under_aud": "2.50"}, "repo": str(self.box.root)}).run(
                before.replace(targets_ready=False))
        self.assertEqual(files.render(self.current()), files.render(before))
        full = table_rows.tables(before)
        old = pg_targets.compatible(full, False)
        self.assertEqual(len(old["watchlist_item"][0]), len(table_rows.WATCH_COLUMNS))
        after, _ = Op("watchlist.set", {"select": "#1", "values": {"buy_under_aud": "2.50"}, "repo": str(self.box.root)}).run(before)
        with self.assertRaisesRegex(Invalid, "migration 0026"):
            pg_targets.compatible(table_rows.tables(after), False)
        data = snapshot_fixture.rows()
        data["targets_ready"] = False
        rebuilt = pg_snapshot.snapshot(data, "legacy-target-schema")
        self.assertFalse(rebuilt.targets_ready)
        self.assertEqual(rebuilt.watchlist.rows[0].buy_under_aud, "")
