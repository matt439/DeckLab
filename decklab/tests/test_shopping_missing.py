"""Home shopping records, their read permissions, and shared inventory fixtures for purchase lists."""
import contextlib
import csv
import http.client
import io
import json
import threading
import unittest
from unittest import mock

from decklab.lib import access, cards, config, decks, inventory, pool, server_http
from decklab.lib.api import collection_edit, common, shopping, shopping_queue
from decklab.lib.api.common import ApiError
from decklab.lib.inventory import rules
from decklab.lib.inventory.model import Component, Order, QUEUE_FIELDS
from decklab.lib.shops.rows import is_token
from decklab.tests import db_support, test_inventory_contract as contract, test_pool

RIDER = "Murderous Rider // Swift End"


def queue_row(name, purpose, state="ready", **fields):
    return {**dict.fromkeys(QUEUE_FIELDS, ""), "name": name, "quantity": "1", "for": purpose,
            "printing": "any", "state": state, **fields}


def missing_tree(case):
    case.cards_csv("collection.csv", ("Elvish Mystic", "cmm", "648", "nonfoil", 1),
                   (RIDER, "eld", "97", "nonfoil", 1),
                   ("Llanowar Elves", "fdn", "227", "nonfoil", 3),
                   ("Ghalta, Primal Hunger", "rix", "130", "nonfoil", 1))
    case.product("fdn-beginner-box.csv", ("Elves", "Llanowar Elves", 1), ("Cats", "Llanowar Elves", 1))
    case.product("reference-only.csv", ("deck", "Sol Ring", 1), column="section")
    case.status(("fdn-beginner-box.csv", "owned", "yes"), ("reference-only.csv", "preordered", ""))
    records = [
        Order.build("beginner-box", components=[Component.build("box", "product", "fdn-beginner-box.csv", "received")]),
        Order.build("reference", components=[Component.build("precon", "product", "reference-only.csv")]),
        Order.build("incoming", components=[Component.build("cards", "cards", "incoming.csv")],
                    audit_notes="Extra copies of owned printings: cards."),
    ]
    for record in records:
        case.write(f"orders/records/{record.file}", rules.json_bytes(record.data).decode("utf-8"))
    case.cards_csv("orders/incoming.csv", ("Elvish Mystic", "cmm", "648", "nonfoil", 1),
                   ("Llanowar Elves", "fdn", "227", "nonfoil", 1))
    case.deck("alpha", "Alpha", "building",
              "Deck\n4 Llanowar Elves\n3 Elvish Mystic\n2 Murderous Rider\n1 Murderous Rider // Swift End\n20 Forest\n"
              "Sideboard\n1 Llanowar Elves\n", owned="Deck\n20 Forest\n")
    case.deck("beta", "Beta", "idea", f"Deck\n3 Llanowar Elves\n1 Elvish Mystic\n1 {RIDER}\n20 Forest\n")
    case.deck("gamma", "Gamma", "idea",
              "Commander\n1 Ghalta, Primal Hunger\nDeck\n1 Llanowar Elves\n1 Pick Your Poison\n", kind="commander")
    case.deck("holding", "Holding", "built", "Deck\n1 Llanowar Elves\n", built_version="target")
    person = case.magic / "people/user2/decks/casual"
    person.mkdir(parents=True, exist_ok=True)
    text = test_pool.deck_md("User2 secret", "idea", "Deck\n4 Black Lotus\n")
    (person / "private.md").write_text(text.replace("- **Played by:** either\n", ""), encoding="utf-8", newline="\n")
    rows = []
    for purpose, state in (("Alpha", "ready"), ("Later", "waiting_for_stock"), ("Reprint", "waiting_for_reprint"),
                           ("Someday", "deferred"), ("Long term", "long_term")):
        rows.append(queue_row("Llanowar Elves", purpose, state, quantity="7"))
    rows[0].update(source="magic/decks/casual/alpha.md", listed_aud="0.50", listed_at="Fixture shop",
                   in_stock="yes", checked="2026-10-15", notes="Reference listing")
    rows[1].update(printing="exact", set="fdn", collector_number="227", finish="nonfoil")
    rows += [queue_row("Murderous Rider", "Beta", "deferred", source="magic/decks/casual/beta.md"),
             queue_row(RIDER, "Future", "waiting_for_reprint"),
             queue_row("Elvish Mystic", "Alpha", quantity="10"),
             queue_row("Pick Your Poison", "Gamma", "deferred", printing="exact", set="mkm",
                       collector_number="170", finish="nonfoil"), queue_row("Opt", "Unrelated"),
             queue_row("Llanowar Elves", "Token marker", printing="exact", set="ttsr", collector_number="12",
                       finish="nonfoil")]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, QUEUE_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    case.write("watchlist.csv", stream.getvalue())


class _Fixture:
    def setUp(self):
        super().setUp()
        self.case = contract.build_tree(missing_tree, adapted=False)
        self.addCleanup(self.case.doCleanups)
        self.root = self.case.inventory.root
        self.backend = self.case.inventory
        self.logs = []
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contract.fixture_world())
        source = self.root / "cards-with-tokens.jsonl"
        source.write_bytes((test_pool.FIXTURES / "default_cards.jsonl").read_bytes() + b"\n"
                           + (test_pool.FIXTURES / "tokens_cards.jsonl").read_bytes())
        index = cards.build_index(source, test_pool.FIXTURES / "oracle_tags.jsonl", {}, log=lambda *args: None)
        index_file = self.root / "fixture-index.json.gz"
        cards.write_index(index, index_file)
        stack.enter_context(mock.patch.object(cards, "INDEX_FILE", index_file))
        stack.enter_context(mock.patch.object(cards, "_index", None))
        stack.enter_context(mock.patch.object(config, "REPO", self.root))
        stack.enter_context(mock.patch.object(common, "_log", self.logs.append))
        stack.enter_context(inventory.use(self.backend))
        stack.enter_context(access.using({"profile": "matt", "email": "", "remote": True}))

    def overview(self, profile="matt"):
        with access.using({"profile": profile, "email": "", "remote": True}):
            return shopping.shopping_overview()


class FileShoppingOverviewTests(_Fixture, unittest.TestCase):
    def test_opening_home_records_does_not_load_a_pool_or_compute_shortages(self):
        with mock.patch.object(pool, "load_pool", side_effect=AssertionError("only chosen decks are counted")), \
                mock.patch.object(self.backend, "load", wraps=self.backend.load) as load:
            answer = self.overview()
        load.assert_called_once()
        self.assertTrue(answer["orders"] and answer["to_buy"])
        self.assertEqual({d["id"] for d in answer["shopping_decks"]},
                         {"casual/alpha", "casual/beta", "casual/holding", "commander/gamma"})
        self.assertNotIn("missing_cards", answer)
        self.assertNotIn("decks_missing", answer)
        self.assertNotIn("User2 secret", json.dumps(answer))

    def test_token_classification_needs_positive_evidence_and_playable_printings_take_priority(self):
        self.assertIsNone(cards.resolve("The Monarch"))
        self.assertIsNotNone(cards.token_face("The Monarch"))
        for row, expected in (({"name": "The Monarch"}, True),
                              ({"name": "Llanowar Elves", "set": "ttsr", "collector_number": "12"}, True),
                              ({"name": "Llanowar Elves"}, False),
                              ({"name": "Unknown fixture name"}, False),
                              ({"name": "The Monarch", "set": "fdn", "collector_number": "227"}, False)):
            with self.subTest(row=row):
                self.assertIs(is_token(row), expected)

    def test_unavailable_card_cache_never_marks_unknown_queue_rows_as_tokens(self):
        with mock.patch.object(cards, "INDEX_FILE", self.root / "missing-index.json.gz"), \
                mock.patch.object(cards, "_index", None):
            answer = self.overview()
        self.assertTrue(answer["orders"] and answer["to_buy"])
        self.assertTrue(all("is_token" not in row for row in answer["to_buy"]))

    def test_queue_add_and_identity_edits_return_token_markers_only_for_the_current_printing(self):
        def change(action, **fields):
            return shopping_queue.save_queue_state(json.dumps({"profile": "matt", "action": action,
                         "expect": self.backend.load().revision, **fields}))

        added = change("add", values={"name": "The Monarch", "for": "Reminder"})
        self.assertIs(added["item"]["is_token"], True)
        edited = change("edit", row=added["row"], values={"name": "Llanowar Elves", "set": "fdn",
                        "collector_number": "227", "printing": "exact"})
        self.assertNotIn("is_token", edited["item"])
        edited = change("edit", row=added["row"], values={"set": "ttsr", "collector_number": "12"})
        self.assertIs(edited["item"]["is_token"], True)

    def test_pending_copies_count_in_shopping_and_only_present_copies_count_in_storage(self):
        answer = self.overview()
        incoming = next(order for order in answer["orders"] if order["id"] == "incoming")
        component, = incoming["components"]
        self.assertEqual((component["status"], component["quantity"]), ("pending", 2))
        self.assertNotIn("storage_fill", answer)
        rows = collection_edit.rows_view("home")
        box, = rows["storage_setup"]["containers"]
        self.assertEqual((box["cards"], box["capacity"], box["over"]), (3, 2400, False))
        self.assertNotIn("storage_forecast", rows)

    def test_global_deck_listing_failure_keeps_private_details_only_in_the_log(self):
        title, deck_id = "User2 Private Hydra", "user2/casual/secret"
        detail = f"{title} ({deck_id}): private list could not be read"
        with mock.patch.object(decks, "list_decks", side_effect=OSError(detail)):
            answer = self.overview()
        self.assertEqual(answer["queue_decks"], [])
        self.assertEqual(answer["shopping_decks"], [])
        self.assertIn("The home decks could not be listed. Try reloading Shopping.", answer["warnings"])
        self.assertTrue(answer["orders"] and answer["to_buy"])
        for secret in (title, deck_id, "private list could not be read"):
            self.assertNotIn(secret, json.dumps(answer))
        self.assertTrue(any(detail in line for line in self.logs))

    def test_foreign_deck_ids_are_excluded_even_when_space_metadata_is_missing_or_wrong(self):
        found = decks.list_decks()
        deck_id, title, detail = "user2/casual/secret", "User2 Private Hydra", "Secret private inventory detail"
        for metadata in ({}, {"space": "home"}):
            foreign = {"id": deck_id, "title": title, "kind": "casual", "status": "idea",
                       "source": "magic/people/user2/decks/casual/secret.md", "versions": ["target"],
                       "error": detail, **metadata}
            with self.subTest(metadata=metadata), mock.patch.object(decks, "list_decks", return_value=[*found, foreign]):
                answer = self.overview()
            for choices in ("queue_decks", "shopping_decks"):
                self.assertNotIn(deck_id, [row["id"] for row in answer[choices]])
            for secret in (deck_id, title, detail):
                self.assertNotIn(secret, json.dumps(answer))

    def test_home_members_can_read_and_person_space_members_are_refused_before_inventory_data(self):
        self.assertEqual(self.overview("matt")["to_buy"], self.overview("user1")["to_buy"])
        for profile in ("user2", "user3", "user4"):
            with self.subTest(profile=profile), mock.patch.object(inventory, "current", side_effect=AssertionError("guard first")), \
                    mock.patch.object(shopping.purchases, "overview", side_effect=AssertionError("guard first")):
                with self.assertRaises(ApiError) as caught:
                    self.overview(profile)
                self.assertEqual(caught.exception.status, 403)


class PgShoppingOverviewTests(_Fixture, db_support.DbTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from decklab.db import profiles_sync
        profiles_sync.sync(listed=contract.FIXTURE_PROFILES, dbname=cls.dbname)

    def test_postgresql_matches_the_same_file_snapshot_without_changes_or_new_audit_history(self):
        from decklab.lib.inventory import pg
        from decklab.lib.state import pg as state_pg
        expected = self.overview("user1")
        db_support.reset(self.dbname, db_support.INVENTORY_TABLES)
        pg.write_model(contract.adapt(self.backend.load()), contract.CLAUDE, "Import shopping fixture",
                       contents={}, dbname=self.dbname, decks=True)
        self.backend = pg.PgInventory(dbname=self.dbname, breaker=state_pg.Breaker())
        self.addCleanup(inventory.use(self.backend))
        before = self.backend.load()
        with self.connect() as connection:
            count = connection.execute("select count(*) from audit.change_set").fetchone()[0]
        answer = self.overview("user1")
        for field in ("shopping_decks", "queue_decks", "orders", "to_buy", "checks"):
            self.assertEqual(answer[field], expected[field])
        self.assertEqual(self.backend.load(), before)
        with self.connect() as connection:
            self.assertEqual(connection.execute("select count(*) from audit.change_set").fetchone()[0], count)


class ShoppingRecordsHttpTests(_Fixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        web = self.root / "web"
        web.mkdir()
        patches = contextlib.ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(mock.patch.object(server_http, "log", self.logs.append))
        patches.enter_context(mock.patch.object(server_http.visits, "recorder", return_value=mock.Mock()))
        self.httpd = server_http.make_server("127.0.0.1", 0, web_dir=web)
        self.addCleanup(self.httpd.server_close)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.httpd.shutdown)

    def request(self, profile, method="GET"):
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        try:
            connection.request(method, "/api/shopping", headers={access.VIEWER_HEADER: profile})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_shopping_get_and_head_deliver_home_records(self):
        for profile in ("matt", "user1"):
            with self.subTest(profile=profile):
                status, body = self.request(profile)
                self.assertEqual(status, 200, body)
                self.assertTrue(json.loads(body)["to_buy"])
        self.assertEqual(self.request("matt", "HEAD"), (200, b""))

    def test_http_read_guard_runs_before_home_records(self):
        with mock.patch.object(shopping.purchases, "overview", side_effect=AssertionError("guard first")):
            for method in ("GET", "HEAD"):
                with self.subTest(method=method):
                    status, body = self.request("user2", method)
                    self.assertEqual(status, 403, body)
