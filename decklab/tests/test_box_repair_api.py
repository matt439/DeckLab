"""Correcting a deck's recorded physical build from a box check, in temp data."""
import copy
import json
from unittest import mock

from decklab.lib import access, decks, inventory, pool
from decklab.lib.api import box_repair
from decklab.lib.api.common import ApiError
from decklab.lib.decks import assembled, boxcheck, printings, standins
from decklab.lib.inventory import files
from decklab.tests import test_pool as pool_fixture
from decklab.tests.test_box_check_api import ELF, MYSTIC, POISON, WHEN, BoxCheckCase

setUpModule = pool_fixture.setUpModule
tearDownModule = pool_fixture.tearDownModule


class BoxRepairCase(BoxCheckCase):
    def found(self, body, section, name, quantity, kind="card"):
        rows = self.offer()["take_apart"]["sections"][section]
        index = next(i for i, row in enumerate(rows) if row["name"] == name and row["kind"] == kind)
        next(row for row in body["rows"] if row["section"] == section and row["row"] == index)["quantity"] = quantity
        return body

    def repair(self, data, **changes):
        body = copy.deepcopy(data)
        body.update(changes)
        return box_repair.repair_box(json.dumps(body).encode())

    def refused_repair(self, status, data, **changes):
        with self.assertRaises(ApiError) as caught:
            self.repair(data, **changes)
        self.assertEqual(caught.exception.status, status, caught.exception.message)
        return caught.exception

    def held(self):
        p = pool.load_pool()
        return next(holder.cards for holder in p.in_use if holder.id == "casual/a")


class BoxRepairApiTests(BoxRepairCase):
    def test_member_repair_counts_and_updates_only_its_collection(self):
        body = self.payload()
        deck_id = self.member_box()
        body.update(id=deck_id, profile="user2", expect=inventory.current().deck(deck_id).sha256,
                    extras=[{"section": "Deck", "name": POISON, "quantity": 1}])
        home = self.record().sha256
        with access.using({"profile": "user2", "email": "user2@example.com", "remote": True}):
            preview = self.repair(body)
            self.assertEqual([(r["name"], r["owned"], r["short"]) for r in preview["held"]], [(POISON, 0, 1)])
            saved = self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
            self.assertTrue(saved["saved"])
            self.assertEqual(self.record().sha256, home)
            self.assertEqual(next(h.cards[POISON] for h in pool.load_pool("user2").in_use if h.id == deck_id), 1)

    def test_preview_writes_nothing_and_shows_the_corrected_build(self):
        body = self.found(self.payload(), "Deck", ELF, 3)
        body["extras"] = [{"section": "Deck", "name": POISON, "quantity": 1}]
        before = files.render(inventory.current(), decks=True)
        with mock.patch.object(self.inventory, "apply", side_effect=AssertionError("Preview wrote data")):
            answer = self.repair(body)
        self.assertTrue(answer["preview"])
        self.assertEqual(files.render(inventory.current(), decks=True), before)
        deck_rows = {row["name"]: row["quantity"] for row in answer["sections"]["Deck"]}
        self.assertEqual(deck_rows, {ELF: 3, "Forest": 20, POISON: 1})
        self.assertEqual(answer["freed"], [{"name": ELF, "quantity": 1}])
        self.assertEqual([(row["name"], row["quantity"], row["short"]) for row in answer["held"]], [(POISON, 1, 0)])
        self.assertEqual(answer["card_count"], 26)
        self.assertEqual(len(answer["result_sha256"]), 64)

    def test_confirm_saves_build_and_date_keeping_lists_tokens_and_kit(self):
        deck = self.parsed()
        decks.set_token_cards(deck, [decks.TokenCardLine(1, "Dog", "Beast")])
        self.write_parsed(deck)
        target, owned = self.parsed().target, self.parsed().owned
        body = self.found(self.payload(), "Deck", ELF, 3)
        body["extras"] = [{"section": "Sideboard", "name": POISON, "quantity": 2}]
        preview = self.repair(body)
        self.assertEqual(preview["tokens"]["cards"], ["1 Dog // Beast"])
        answer = self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
        self.assertTrue(answer["saved"])
        self.assertEqual(preview["deck_sha256"], answer["sha256"])
        self.assertEqual(answer["checked_on"], WHEN)
        after = self.parsed()
        self.assertEqual((after.target, after.owned), (target, owned))
        self.assertEqual(boxcheck.checked_on(after), WHEN)
        self.assertEqual([line.text() for line in decks.token_cards(after)], ["1 Dog // Beast"])
        physical = assembled.get(after)
        self.assertEqual(physical["version"], "target")
        self.assertEqual({line.name: line.quantity for line in physical["sections"]["Deck"]}, {ELF: 3, "Forest": 20})
        self.assertEqual({line.name: line.quantity for line in physical["sections"]["Sideboard"]}, {MYSTIC: 2, POISON: 2})
        self.assertEqual(assembled.generation(after), 1)
        held = self.held()
        self.assertEqual((held[ELF], held[POISON], held[MYSTIC]), (3, 2, 2))

    def test_recorded_printings_are_kept_and_new_copies_have_none(self):
        self.deck("a", "A", "built", f"Deck\n4 {ELF} (FDN) 227\n20 Forest\n")
        body = self.found(self.payload(), "Deck", ELF, 6)
        preview = self.repair(body)
        self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
        lines = [line for line in assembled.get(self.parsed())["sections"]["Deck"] if line.name == ELF]
        self.assertEqual([(line.quantity, line.set, line.number) for line in lines], [(4, "fdn", "227"), (2, None, None)])
        body = self.found(self.payload(), "Deck", ELF, 3)
        preview = self.repair(body)
        self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
        lines = [line for line in assembled.get(self.parsed())["sections"]["Deck"] if line.name == ELF]
        self.assertEqual([(line.quantity, line.set) for line in lines], [(3, "fdn")])

    def test_name_only_shortage_keeps_only_certain_printing_counts(self):
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 3), (ELF, "m19", "314", "foil", 1),
                       (MYSTIC, "cmm", "648", "nonfoil", 2))
        deck = self.parsed()
        fdn = printings.PrintingLine(1, ELF, "fdn", "227")
        mystic = printings.PrintingLine(2, MYSTIC, "cmm", "648")
        printings.set_printings(deck, [printings.PrintingLine(1, ELF, "m19", "314", "foil"),
                                       fdn, fdn, fdn, mystic])
        self.write_parsed(deck)
        body = self.found(self.payload(), "Deck", ELF, 3)
        preview = self.repair(body)
        self.assertEqual(len(printings.printings(self.parsed())), 5)
        self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
        self.assertEqual(printings.merged(printings.printings(self.parsed())),
                         [printings.PrintingLine(2, ELF, "fdn", "227"), mystic])
        self.assertEqual(preview["printings_to_check"], [ELF])
        self.assertEqual(self.held()[ELF], 3)

    def test_name_only_shortage_cannot_certify_the_last_partially_recorded_printing(self):
        deck = self.parsed()
        printings.set_printings(deck, [printings.PrintingLine(1, ELF, "fdn", "227")])
        self.write_parsed(deck)
        body = self.found(self.payload(), "Deck", ELF, 3)
        preview = self.repair(body)
        self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
        self.assertEqual(printings.printings(self.parsed()), [])

    def test_corrected_contents_and_confirmed_printings_save_together(self):
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 4), (ELF, "m19", "314", "foil", 1),
                       (MYSTIC, "cmm", "648", "nonfoil", 2))
        deck = self.parsed()
        mystic = printings.PrintingLine(2, MYSTIC, "cmm", "648")
        printings.set_printings(deck, [printings.PrintingLine(3, ELF, "fdn", "227"),
                                       printings.PrintingLine(1, ELF, "m19", "314", "foil"), mystic])
        self.write_parsed(deck)
        body = self.found(self.payload(), "Deck", ELF, 3)
        fdn = {"set": "FDN", "collector_number": "227", "finish": "nonfoil", "quantity": 2}
        m19 = {"set": "M19", "collector_number": "314", "finish": "foil", "quantity": 1}
        before = self.record()
        preview = self.repair(body, printings={ELF: [m19, fdn]})
        self.assertEqual(self.record(), before)
        self.assertNotIn("printings_to_check", preview)
        self.assertEqual(preview["printings"], {ELF: [{**fdn, "set": "fdn"}, {**m19, "set": "m19"}]})
        self.refused_repair(409, body, confirm=True, result_sha256=preview["result_sha256"])
        self.refused_repair(409, body, confirm=True, result_sha256=preview["result_sha256"], printings={ELF: [m19]})
        self.assertEqual(self.record(), before)
        answer = self.repair(body, confirm=True, result_sha256=preview["result_sha256"],
                             printings={ELF: [fdn, m19]})
        self.assertEqual(answer["printings"], preview["printings"])
        self.assertEqual(self.held()[ELF], 3)
        self.assertEqual(boxcheck.checked_on(self.parsed()), WHEN)
        self.assertCountEqual(printings.printings(self.parsed()),
                              [printings.PrintingLine(2, ELF, "fdn", "227"),
                               printings.PrintingLine(1, ELF, "m19", "314", "foil"), mystic])

    def test_corrected_printings_are_checked_against_observations_and_current_collection(self):
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 4), (ELF, "m19", "314", "foil", 1),
                       (MYSTIC, "cmm", "648", "nonfoil", 2))
        body = self.found(self.payload(), "Deck", ELF, 3)
        m19 = {"set": "m19", "collector_number": "314", "finish": "foil", "quantity": 1}
        self.assertIn("box count", self.refused_repair(400, body, printings={ELF: [{**m19, "quantity": 4}]}).message)
        preview = self.repair(body, printings={ELF: [m19]})
        before = self.record()
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 4), (MYSTIC, "cmm", "648", "nonfoil", 2))
        error = self.refused_repair(400, body, confirm=True, result_sha256=preview["result_sha256"], printings={ELF: [m19]})
        self.assertIn("collection has no M19 314 foil", error.message)
        self.assertEqual(self.record(), before)

    def test_reconfirmed_printing_is_rechecked_in_preview_and_confirm(self):
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 4), (ELF, "m19", "314", "foil", 1),
                       (MYSTIC, "cmm", "648", "nonfoil", 2))
        deck = self.parsed()
        printings.set_printings(deck, [printings.PrintingLine(1, ELF, "m19", "314", "foil")])
        self.write_parsed(deck)
        body = self.found(self.payload(), "Sideboard", MYSTIC, 1)
        pick = {"set": "m19", "collector_number": "314", "finish": "foil", "quantity": 1}
        selected = {ELF: [pick]}
        preview = self.repair(body, printings=selected)
        before = self.record()
        request_snapshot = inventory.current()
        self.remove_printing(pick)
        error = self.refused_repair(400, body, printings=selected)
        self.assertIn("collection has no M19 314 foil", error.message)
        with inventory.pinned(request_snapshot):
            error = self.refused_repair(400, body, printings=selected, confirm=True, result_sha256=preview["result_sha256"])
        self.assertIn("collection has no M19 314 foil", error.message)
        self.assertEqual(self.record(), before)
        self.assertTrue(self.repair(body)["preview"])

    def test_reconfirming_a_partial_assignment_does_not_warn_about_clearing_it(self):
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 4), (ELF, "m19", "314", "foil", 1))
        deck = self.parsed()
        recorded = [printings.PrintingLine(1, ELF, "m19", "314", "foil")]
        printings.set_printings(deck, recorded)
        self.write_parsed(deck)
        body = self.found(self.payload(), "Deck", ELF, 3)
        m19 = {"set": "m19", "collector_number": "314", "finish": "foil", "quantity": 1}
        fdn = {"set": "fdn", "collector_number": "227", "finish": "nonfoil", "quantity": 1}
        self.assertEqual(self.repair(body, printings={ELF: [fdn]})["printings_to_check"], [ELF])
        preview = self.repair(body, printings={ELF: [m19]})
        self.assertNotIn("printings_to_check", preview)
        self.repair(body, confirm=True, result_sha256=preview["result_sha256"], printings={ELF: [m19]})
        self.assertEqual(printings.printings(self.parsed()), recorded)

    def test_preview_identifies_a_stale_printing_that_blocks_the_correction(self):
        deck = self.parsed()
        elf = printings.PrintingLine(1, ELF, "fdn", "227")
        stale = printings.PrintingLine(1, MYSTIC, "m14", "169")
        printings.set_printings(deck, [elf, stale])
        self.write_parsed(deck)
        body = self.found(self.payload(), "Deck", ELF, 3)
        error = self.refused_repair(400, body)
        self.assertIn("M14 169", error.message)
        self.assertIn("Review Printings in box", error.message)
        self.assertEqual(printings.printings(self.parsed()), [elf, stale])
        self.assertEqual(self.held()[ELF], 4)

        printings.set_printings(deck, [elf])
        self.write_parsed(deck)
        body = self.found(self.payload(), "Deck", ELF, 3)
        preview = self.repair(body)
        saved = self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
        self.assertTrue(saved["saved"])
        self.assertEqual(self.held()[ELF], 3)

    def test_missing_stand_in_marker_is_dropped_from_the_installed_recipe(self):
        deck = self.parsed()
        assembled.install(deck, "target", deck.target)
        standins.set_stand_ins(deck, {"target": [{"for": ELF, "using": POISON, "qty": 2}], "owned": [],
                                     "built": {"version": "target", "cards": [{"for": ELF, "using": POISON, "qty": 2}]}})
        self.write_parsed(deck)
        body = self.found(self.payload(), "Deck", POISON, 1, kind="marker")
        preview = self.repair(body)
        self.assertEqual(preview["freed"], [{"name": POISON, "quantity": 1}])
        self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
        after = self.parsed()
        data = standins.get_stand_ins(after)
        self.assertEqual(data["built"]["cards"], [{"for": ELF, "using": POISON, "qty": 1}])
        self.assertEqual(data["target"], [{"for": ELF, "using": POISON, "qty": 2}])  # the choice stays as written
        self.assertEqual({line.name: line.quantity for line in assembled.get(after)["sections"]["Deck"]}, {ELF: 3, "Forest": 20})
        held = self.held()
        self.assertEqual((held[ELF], held[POISON]), (2, 1))

    def test_collection_shortfall_is_reported_but_not_blocking(self):
        self.cards_csv("orders/arrival.csv", (POISON, "mkm", "170", "nonfoil", 2))
        body = self.payload()
        self.assertEqual(sum(count for _, count in pool.load_pool().on_the_way[POISON]), 2)
        body["extras"] = [{"section": "Deck", "name": POISON, "quantity": 5}]
        preview = self.repair(body)
        self.assertEqual([(row["name"], row["owned"], row["short"]) for row in preview["held"]], [(POISON, 3, 2)])

    def test_cached_inventory_does_not_certify_a_corrected_box_shortfall(self):
        body = self.payload()
        body["extras"] = [{"section": "Deck", "name": POISON, "quantity": 1}]
        snapshot = self.inventory.load().replace(stale="Fixture database unavailable")
        with inventory.pinned(snapshot):
            preview = self.repair(body)
        self.assertTrue(preview["pool_unknown"])
        self.assertEqual(preview["held"], [{"name": POISON, "quantity": 1, "owned": None,
                                            "elsewhere": None, "short": None}])

    def test_freeing_copies_preserves_the_other_decks_recorded_table(self):
        self.deck("b", "B", "building", f"Deck\n4 {MYSTIC}\n",
                  table=f"| {MYSTIC} | 4 | 0 | 4 |  |  | 2 in use in A |\n")
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 8),
                       (MYSTIC, "cmm", "648", "nonfoil", 2), (POISON, "mkm", "170", "nonfoil", 3))
        other = inventory.current().deck("casual/b")
        self.assertEqual(self.held()[MYSTIC], 2)
        body = self.found(self.payload(), "Sideboard", MYSTIC, 0)
        preview = self.repair(body)
        answer = self.repair(body, confirm=True, result_sha256=preview["result_sha256"])
        self.assertEqual(self.held()[MYSTIC], 0)
        self.assertEqual(inventory.current().deck("casual/b"), other)
        self.assertNotIn("stale_tables", answer)

    def test_matching_box_changed_preview_and_empty_main_refuse(self):
        before = self.record().text
        self.refused_repair(400, self.payload())
        body = self.found(self.payload(), "Deck", ELF, 3)
        self.refused_repair(409, body, confirm=True, result_sha256="0" * 64)
        self.refused_repair(400, body, confirm=True)
        empty = self.found(self.found(self.payload(), "Deck", ELF, 0), "Deck", "Forest", 0)
        self.assertIn("take the deck apart", self.refused_repair(400, empty).message)
        self.assertEqual(self.record().text, before)

    def test_home_auditor_reconciles_the_current_box_and_stale_reviews_are_refused(self):
        body = self.found(self.payload(), "Deck", ELF, 3)
        self.write("decks/casual/a.md", self.record().text.replace("# A\n", "# Renamed A\n", 1))
        self.refused_repair(409, body)
        deck = self.parsed()
        decks.set_player(deck, "user")
        self.write_parsed(deck)
        body = self.found(self.payload(), "Deck", ELF, 3)
        with access.using({"profile": "user1", "email": "user1@example.com", "remote": True}):
            preview = self.repair(body, profile="user1")
            saved = self.repair(body, profile="user1", confirm=True, result_sha256=preview["result_sha256"])
            self.assertTrue(saved["saved"])
            self.assertEqual(self.held()[ELF], 3)
            self.assertEqual(self.parsed().target["Deck"][0].quantity, 4)
            self.refused_repair(409, body, profile="user1", confirm=True, result_sha256=preview["result_sha256"])

    def test_extra_card_named_like_an_installed_stand_in_refuses_without_writes(self):
        deck = self.parsed()
        assembled.install(deck, "target", deck.target)
        standins.set_stand_ins(deck, {"target": [], "owned": [],
                                     "built": {"version": "target", "cards": [{"for": ELF, "using": POISON, "qty": 1}]}})
        self.write_parsed(deck)
        before = self.record().text
        body = self.payload()
        body["extras"] = [{"section": "Deck", "name": POISON, "quantity": 1}]
        self.assertIn("stand-ins", self.refused_repair(400, body).message)
        self.assertEqual(self.record().text, before)
