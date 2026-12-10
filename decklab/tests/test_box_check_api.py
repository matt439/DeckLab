"""A box check observes physical rows and saves only a historical date, in temp data."""
import copy
import json
import re
from unittest import mock

from decklab.lib import access, decks, inventory, state
from decklab.lib.api import assembly_takeapart, box_check, collection, collection_edit, deck_page, editor, guard, history
from decklab.lib.api.common import ApiError
from decklab.lib.decks import assembled, boxcheck, printings, standins
from decklab.lib.inventory import Op, files, ops_decks
from decklab.lib.state import Actor
from decklab.lib.state.memory import MemoryStore
from decklab.tests import household_config
from decklab.tests import test_collection_assembly as preparation
from decklab.tests import test_pool as pool_fixture

setUpModule = pool_fixture.setUpModule
tearDownModule = pool_fixture.tearDownModule

ELF = "Llanowar Elves"
MYSTIC = "Elvish Mystic"
POISON = "Pick Your Poison"
WHEN = "2026-10-26"
MAIN = f"Deck\n4 {ELF}\n20 Forest\n\nSideboard\n2 {MYSTIC}\n"


class BoxCheckCase(preparation.PreparationCase):
    def setUp(self):
        super().setUp()
        household_config.use(self)
        self.addCleanup(state.use(MemoryStore()))
        active = access.using({"profile": "matt", "email": "matt@example.com", "remote": True})
        active.__enter__()
        self.addCleanup(active.__exit__, None, None, None)
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 8),
                       (MYSTIC, "cmm", "648", "nonfoil", 8), (POISON, "mkm", "170", "nonfoil", 3))
        self.deck("a", "A", "built", MAIN, owned=f"Deck\n2 {MYSTIC}\n20 Forest\n", built_version="target")
        patcher = mock.patch.object(box_check, "_box_check_today", return_value=WHEN)
        patcher.start()
        self.addCleanup(patcher.stop)

    def record(self):
        return inventory.current().deck("casual/a")

    def parsed(self):
        return ops_decks.parsed_deck(self.record())

    def write_parsed(self, deck):
        self.write("decks/casual/a.md", decks.render_deck_file(deck))

    def remove_printing(self, pick):
        _, sha256 = collection_edit._read("home")
        original = {key: pick[key] for key in ("set", "collector_number", "finish")}
        body = {"profile": "matt", "action": "remove", "sha256": sha256,
                "reason": "Remove one test printing", "original": original}
        self.assertTrue(collection_edit.save_card(json.dumps(body))["ok"])

    def member_box(self):
        path = self.magic / "people/user2/decks/casual/own.md"
        path.parent.mkdir(parents=True)
        self.write("people/user2/decks/casual/own.md", self.record().text.replace("- **Played by:** either\n", ""))
        self.cards_csv("people/user2/collection.csv", (ELF, "m19", "314", "nonfoil", 4),
                       (MYSTIC, "cmm", "648", "nonfoil", 2))
        return "user2/casual/own"

    def offer(self, version="target"):
        return self.preview(("a", version))["decks"][0]

    def payload(self):
        offer = self.offer()
        return {"profile": "matt", "id": "casual/a", "expect": offer["box_check"]["expect"],
                "recipe_sha256": offer["box_check"]["recipe_sha256"],
                "rows": [{"section": section, "row": index, "quantity": row["quantity"]}
                         for section, rows in offer["take_apart"]["sections"].items() for index, row in enumerate(rows)],
                "extras": []}

    def save(self, data=None, **changes):
        body = self.payload() if data is None else copy.deepcopy(data)
        body.update(changes)
        return box_check.save_box_check(json.dumps(body).encode())

    def refused(self, status, data=None, **changes):
        with self.assertRaises(ApiError) as caught:
            self.save(data, **changes)
        self.assertEqual(caught.exception.status, status, caught.exception.message)
        return caught.exception


class BoxCheckApiTests(BoxCheckCase):
    def test_reconfirmed_printing_is_checked_even_on_a_same_day_noop(self):
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 8), (ELF, "m19", "314", "foil", 1))
        deck = self.parsed()
        boxcheck.record_date(deck, WHEN)
        printings.set_printings(deck, [printings.PrintingLine(1, ELF, "m19", "314", "foil")])
        self.write_parsed(deck)
        body = self.payload()
        pick = {"set": "m19", "collector_number": "314", "finish": "foil", "quantity": 1}
        self.assertFalse(self.save(body, printings={ELF: [pick]})["saved"])
        before = self.record()
        request_snapshot = inventory.current()
        self.remove_printing(pick)
        with inventory.pinned(request_snapshot):
            error = self.refused(400, body, printings={ELF: [pick]})
        self.assertIn("collection has no M19 314 foil", error.message)
        self.assertEqual(self.record(), before)
        self.assertFalse(self.save(body)["saved"])

    def test_reconfirmed_quantity_requires_current_capacity_for_its_printing(self):
        self.cards_csv("collection.csv", (ELF, "fdn", "227", "nonfoil", 8), (ELF, "m19", "314", "nonfoil", 2),
                       (MYSTIC, "cmm", "648", "nonfoil", 1))
        deck = self.parsed()
        printings.set_printings(deck, [printings.PrintingLine(2, MYSTIC, "cmm", "648"),
                                       printings.PrintingLine(2, ELF, "m19", "314")])
        self.write_parsed(deck)
        key = {"set": "m19", "collector_number": "314", "finish": "nonfoil"}
        selected = {ELF: [{**key, "quantity": 2}]}
        self.assertTrue(self.save(printings=selected)["saved"])
        body = self.payload()
        before = self.record()
        _, sha256 = collection_edit._read("home")
        edit = {"profile": "matt", "action": "edit", "sha256": sha256, "original": key,
                "row": {**key, "name": ELF, "quantity": 1}}
        self.assertTrue(collection_edit.save_card(json.dumps(edit))["ok"])
        error = self.refused(409, body, printings=selected)
        self.assertIn("the collection has 1", error.message)
        self.assertEqual(self.record(), before)

    def test_scan_counts_the_saved_build_across_zones_and_marks_unnamed_stand_ins_for_manual_count(self):
        deck = self.parsed()
        physical = decks.parse_decklist(f"Deck\n4 {ELF}\n12 Forest\n\nSideboard\n1 {ELF}\n")
        assembled.install(deck, "owned", physical)
        standins.set_stand_ins(deck, {"target": [], "owned": [], "built": {"version": "owned", "cards": [
            {"for": ELF, "using": POISON, "qty": 1}, {"for": ELF, "using": None, "qty": 1}]}})
        self.write_parsed(deck)
        snapshot = inventory.current()
        self.deck("a", "A", "built", f"Deck\n1 {MYSTIC}\n")
        with inventory.pinned(snapshot), mock.patch.object(self.inventory, "apply", side_effect=AssertionError("Read wrote data")):
            result = deck_page.deck_view("casual/a", version="target", omit="matchups")["scan_audit"]
        self.assertEqual(result["rows"], [{"name": "Forest", "quantity": 12}, {"name": ELF, "quantity": 3},
                                          {"name": POISON, "quantity": 1},
                                          {"name": f"Unspecified stand-in for {ELF}", "quantity": 1, "manual": True}])
        self.assertIsInstance(result["scan"]["available"], bool)

    def test_scan_is_available_to_member_for_own_built_deck_but_never_visitors_to_public_inventory(self):
        path = self.magic / "people/user2/decks/casual/own.md"
        path.parent.mkdir(parents=True)
        path.write_text(self.record().text.replace("- **Played by:** either\n", ""), encoding="utf-8")
        self.deck("idea", "Later", "idea", MAIN)
        self.assertNotIn("scan_audit", deck_page.deck_view("casual/idea", omit="matchups"))
        for switch in ("decks", "collection"):
            state.store().visibility_set("home", switch, True, Actor("matt", "Matt", source="web"), "Publish fixture")
        with access.using({"profile": "user2", "email": "user2@example.com", "remote": True}):
            own = deck_page.deck_view("user2/casual/own", omit="matchups")
            self.assertEqual(sum(row["quantity"] for row in own["scan_audit"]["rows"]), 26)
            self.assertTrue(guard.sees_inventory("home"))
            with mock.patch.object(box_check, "physical", side_effect=AssertionError("Outside physical deck read")):
                self.assertNotIn("scan_audit", deck_page.deck_view("casual/a", omit="matchups"))

    def test_unreadable_scan_recipe_does_not_report_an_empty_box(self):
        deck = self.parsed()
        deck.header.append(decks.HeaderField("Assembled", "{bad"))
        self.write_parsed(deck)
        page = deck_page.deck_view("casual/a", omit="matchups")
        self.assertNotIn("scan_audit", page)
        self.assertTrue(any("scan audit" in warning for warning in page["warnings"]))

    def test_assembly_offer_uses_saved_physical_sections_and_has_no_read_side_effects(self):
        deck = self.parsed()
        physical = decks.parse_decklist(f"Deck\n1 {MYSTIC}\n12 Forest\n\nSideboard\n1 {POISON}\n")
        assembled.install(deck, "owned", physical)
        self.write_parsed(deck)
        before = files.render(inventory.current(), decks=True)
        with mock.patch.object(self.inventory, "apply", side_effect=AssertionError("Read wrote data")), \
                mock.patch.object(collection, "scan_flag", return_value={"available": False}):
            offer = self.offer()
        info = offer["box_check"]
        self.assertEqual(set(info["audit_printings"]), {MYSTIC, POISON})
        self.assertEqual({key: val for key, val in info.items() if key != "audit_printings"},
                         {"expect": self.record().sha256, "checked_on": None, "editable": True, "why_not": None,
                                "recipe_sha256": box_check.recipe_sha256("owned", offer["take_apart"]["sections"]),
                                "resume_key": box_check.resume_key(deck, self.record(),
                                                                  box_check.recipe_sha256("owned", offer["take_apart"]["sections"])),
                                "printings": {}, "scan": {"available": False}})
        self.assertEqual(offer["take_apart"]["version"], "owned")
        self.assertEqual(offer["take_apart"]["card_count"], 14)
        self.assertEqual(files.render(inventory.current(), decks=True), before)

    def test_resume_key_tracks_physical_generation_instead_of_unrelated_deck_edits(self):
        deck = self.parsed()
        physical = decks.parse_decklist(f"Deck\n1 {MYSTIC}\n12 Forest\n")
        assembled.install(deck, "target", physical)
        self.write_parsed(deck)
        original = self.offer()["box_check"]
        decks.set_sleeves(deck, "fixture sleeves")
        self.write_parsed(deck)
        renamed_kit = self.offer()["box_check"]
        self.assertNotEqual(original["expect"], renamed_kit["expect"])
        self.assertEqual(original["resume_key"], renamed_kit["resume_key"])
        assembled.install(deck, "target", physical, force=True)
        self.write_parsed(deck)
        repacked = self.offer()["box_check"]
        self.assertEqual(original["recipe_sha256"], repacked["recipe_sha256"])
        self.assertNotEqual(original["resume_key"], repacked["resume_key"])

    def test_legacy_save_adds_only_date_without_freezing_or_changing_any_other_data(self):
        deck = self.parsed()
        decks.set_sleeves(deck, "fixture older sleeves")
        decks.set_deck_box(deck, "fixture older box")
        decks.set_token_cards(deck, [decks.TokenCardLine(1, "Dog", "Beast")])
        standins.set_stand_ins(deck, {"target": [], "owned": [], "built": {
            "version": "target", "cards": [{"for": ELF, "using": POISON, "qty": 1}]}})
        self.write_parsed(deck)
        before = self.record().text
        inventory_before = files.render(inventory.current())
        answer = self.save()
        after = self.record()
        self.assertTrue(answer["saved"])
        self.assertEqual((answer["id"], answer["checked_on"], answer["expected_cards"], answer["found_cards"]),
                         ("casual/a", WHEN, 26, 26))
        self.assertEqual((answer["missing"], answer["extra"], answer["sha256"]), ([], [], after.sha256))
        self.assertEqual(re.sub(r"^- \*\*Box checked:\*\* .*\n", "", after.text, flags=re.M), before)
        self.assertIsNone(assembled.get(self.parsed()))
        self.assertEqual(files.render(inventory.current()), inventory_before)

    def test_shortages_overages_and_explicit_extras_are_returned_but_never_persisted(self):
        body = self.payload()
        rows = self.offer()["take_apart"]["sections"]
        elf = next(index for index, row in enumerate(rows["Deck"]) if row["name"] == ELF)
        forest = next(index for index, row in enumerate(rows["Deck"]) if row["name"] == "Forest")
        for row in body["rows"]:
            if row["section"] == "Deck" and row["row"] == elf:
                row["quantity"] -= 1
            if row["section"] == "Deck" and row["row"] == forest:
                row["quantity"] += 1
        body["extras"] = [{"section": "Sideboard", "name": POISON, "quantity": 2}]
        before = self.record().text
        with mock.patch.object(self.inventory, "apply", wraps=self.inventory.apply) as apply:
            answer = self.save(body)
        self.assertEqual(answer["missing"], [{"section": "Deck", "kind": "card", "name": ELF, "for": None, "quantity": 1}])
        self.assertEqual(answer["extra"], [{"section": "Deck", "kind": "card", "name": "Forest", "for": None, "quantity": 1},
                                           {"section": "Sideboard", "kind": "card", "name": POISON, "for": None, "quantity": 2}])
        self.assertEqual((answer["expected_cards"], answer["found_cards"]), (26, 28))
        self.assertEqual(re.sub(r"^- \*\*Box checked:\*\* .*\n", "", self.record().text, flags=re.M), before)
        self.assertEqual(apply.call_count, 1)
        op, _, message = apply.call_args.args[:3]
        self.assertEqual(set(op.params), {"deck_id", "text", "base_sha256"})
        self.assertEqual(message, "Record a box check for A")
        self.assertNotIn(POISON, op.params["text"])

    def test_installed_named_and_anonymous_markers_keep_their_roles_and_all_sections(self):
        deck = self.parsed()
        assembled.install(deck, "target", deck.target)
        standins.set_stand_ins(deck, {"target": [{"for": ELF, "using": POISON, "qty": 4}], "owned": [],
                                     "built": {"version": "target", "cards": [
                                         {"for": ELF, "using": POISON, "qty": 1}, {"for": ELF, "using": None, "qty": 1}]}})
        self.write_parsed(deck)
        before = assembled.get(deck), assembled.generation(deck), standins.get_stand_ins(deck)
        offer = self.offer()
        physical = offer["take_apart"]["sections"]
        anonymous = next(index for index, row in enumerate(physical["Deck"]) if row["kind"] == "marker" and row["name"] is None)
        body = self.payload()
        next(row for row in body["rows"] if row["section"] == "Deck" and row["row"] == anonymous)["quantity"] = 0
        body["extras"] = [{"section": "Deck", "name": ELF, "quantity": 1}]
        answer = self.save(body)
        self.assertEqual(answer["missing"], [{"section": "Deck", "kind": "marker", "name": None, "for": ELF, "quantity": 1}])
        self.assertEqual(answer["extra"], [{"section": "Deck", "kind": "card", "name": ELF, "for": None, "quantity": 1}])
        after = self.parsed()
        self.assertEqual((assembled.get(after), assembled.generation(after), standins.get_stand_ins(after)), before)
        self.assertEqual(answer["expected_cards"], 26)
        illustrated = self.preview(("a", "target"))["box_check_cards"]
        self.assertIn(POISON, illustrated)
        self.assertNotIn(None, illustrated)

    def test_incomplete_duplicate_unoffered_and_invalid_counts_refuse_without_writes(self):
        body = self.payload()
        bad = [body["rows"][:-1], body["rows"] + body["rows"][:1], [body["rows"][0]] * len(body["rows"])]
        bad.extend([[dict(body["rows"][0], **change), *body["rows"][1:]] for change in (
            {"quantity": True}, {"quantity": "1"}, {"quantity": -1}, {"quantity": 10000},
            {"row": True}, {"section": "Unknown"}, {"extra": 1})])
        before = files.render(inventory.current(), decks=True)
        for rows in bad:
            with self.subTest(rows=rows):
                self.refused(400, body, rows=rows)
                self.assertEqual(files.render(inventory.current(), decks=True), before)

    def test_extra_names_counts_roles_and_shapes_are_strict(self):
        body = self.payload()
        invalid = [{"section": "Deck", "name": name, "quantity": 1} for name in ("Unknown fixture card", ELF.lower(), f" {ELF} ")]
        invalid += [dict(section="Deck", name=POISON, quantity=value) for value in (True, 0, -1, "1", 10000)]
        invalid += [dict(section="Not a section", name=POISON, quantity=1),
                    dict(section="Deck", name=POISON, quantity=1, set="mkm")]
        before = self.record().text
        for extra in invalid:
            with self.subTest(extra=extra):
                self.refused(400, body, extras=[extra])
                self.assertEqual(self.record().text, before)
        self.refused(400, body, extras=[{"section": "Deck", "name": POISON, "quantity": 1}] * 2)

    def test_changed_recipe_receipt_refuses_before_interpreting_any_row(self):
        body = self.payload()
        with mock.patch.object(boxcheck, "compare", side_effect=AssertionError("Stale row indices interpreted")):
            error = self.refused(409, body, recipe_sha256="0" * 64)
        self.assertIn("physical checklist changed", error.message)
        self.assertIsNone(boxcheck.checked_on(self.parsed()))

    def test_changed_canonical_card_names_with_same_text_invalidate_row_meaning(self):
        body = self.payload()
        original = assembly_takeapart._name
        with mock.patch.object(assembly_takeapart, "_name", side_effect=lambda name: POISON if name == ELF else original(name)), \
                mock.patch.object(boxcheck, "compare", side_effect=AssertionError("Changed canonical rows interpreted")):
            self.refused(409, body)
        self.assertEqual(self.record().sha256, body["expect"])

    def test_old_deck_hash_refuses_whole_check_and_never_reuses_observations(self):
        body = self.payload()
        self.write("decks/casual/a.md", self.record().text.replace("# A\n", "# Renamed A\n", 1))
        error = self.refused(409, body)
        self.assertIn("conflict", error.extra)
        self.assertIsNone(boxcheck.checked_on(self.parsed()))

    def test_full_lowercase_hashes_and_strict_request_keys_are_required(self):
        body = self.payload()
        for key in ("expect", "recipe_sha256"):
            for value in (None, 0, True, "a" * 12, "A" * 64):
                with self.subTest(key=key, value=value):
                    self.refused(400, body, **{key: value})
        self.refused(400, body, unexpected=True)

    def test_same_day_recheck_returns_current_differences_without_duplicate_write(self):
        self.save()
        before = self.record().text
        body = self.payload()
        body["extras"] = [{"section": "Deck", "name": POISON, "quantity": 1}]
        with mock.patch.object(self.inventory, "apply", wraps=self.inventory.apply) as apply:
            answer = self.save(body)
        self.assertFalse(answer["saved"])
        self.assertEqual(answer["checked_on"], WHEN)
        self.assertEqual(answer["found_cards"], 27)
        self.assertEqual(self.record().text, before)
        self.assertEqual(apply.call_count, 1)  # An unchanged save still checks the receipt under lock.

    def test_unbuilt_product_and_pairing_sources_cannot_save_a_box_date(self):
        body = self.payload()
        self.deck("a", "A", "building", MAIN)
        self.refused(400, body, expect=self.record().sha256)
        self.refused(400, body, id="product/fixture/deck")
        self.refused(400, body, id="pairing/a+b")

    def test_hidden_deck_lookup_precedes_home_or_hash_errors(self):
        body = self.payload()
        for deck_id in ("casual/a", "casual/never-was"):
            with access.using({"profile": "user2", "email": "user2@example.com", "remote": True}), \
                    mock.patch.object(boxcheck, "checked_on", side_effect=AssertionError("Hidden metadata read")):
                error = self.refused(404, body, profile="user2", id=deck_id, expect="bad", recipe_sha256="bad")
                self.assertEqual(error.message, f"No deck '{deck_id}'")

    def test_home_auditor_can_count_a_box_but_cannot_open_packing_or_edit_the_deck(self):
        deck = self.parsed()
        decks.set_player(deck, "user")
        self.write_parsed(deck)
        body = self.payload()
        with access.using({"profile": "user1", "email": "user1@example.com", "remote": True}):
            with self.assertRaises(ApiError) as caught:
                self.offer()
            self.assertEqual(caught.exception.status, 403)
            page = box_check.box_view("casual/a")
            self.assertEqual(set(page), {"decks", "selections", "today"})
            self.assertEqual(page["today"], WHEN)
            box, = page["decks"]
            self.assertEqual(box["id"], "casual/a")
            self.assertTrue(box["box_check"]["editable"])
            self.assertFalse(box["take_apart"]["can_take_apart"])
            self.assertFalse(guard.allowed(guard.viewer(), "deck.edit", deck))
            self.assertEqual(box["box_check"]["recipe_sha256"], body["recipe_sha256"])
            self.assertTrue(self.save(body, profile="user1")["saved"])
            self.assertEqual(deck_page.deck_view("casual/a", omit="matchups")["box_checked_on"], WHEN)

    def test_box_review_refuses_foreign_private_and_public_decks(self):
        self.member_box()
        with self.assertRaises(ApiError) as hidden:
            box_check.box_view("user2/casual/own")
        self.assertEqual(hidden.exception.status, 404)
        for switch in ("decks", "collection"):
            state.store().visibility_set("user2", switch, True, Actor("user2", "User2", source="web"), "Fixture public")
        with self.assertRaises(ApiError) as public:
            box_check.box_view("user2/casual/own")
        self.assertEqual(public.exception.status, 403)

    def test_member_box_check_saves_only_own_printing_and_date(self):
        body = self.payload()
        deck_id = self.member_box()
        body.update(id=deck_id, profile="user2", expect=inventory.current().deck(deck_id).sha256)
        with access.using({"profile": "user2", "email": "user2@example.com", "remote": True}):
            self.assertEqual(box_check.box_view(deck_id)["decks"][0]["box_check"]["expect"], body["expect"])
            self.refused(400, body, printings={ELF: [{"set": "fdn", "collector_number": "227",
                                                      "finish": "nonfoil", "quantity": 1}]})
            self.assertTrue(self.save(body, printings={ELF: [{"set": "m19", "collector_number": "314",
                                                              "finish": "nonfoil", "quantity": 1}]})["saved"])
            page = deck_page.deck_view(deck_id, omit="matchups")
            self.assertEqual(page["box_checked_on"], WHEN)
            self.assertEqual([r["label"] for r in page["printings_in_box"]["recorded"]], ["M19 314"])
            self.assertIsNone(boxcheck.checked_on(self.parsed()))
        for switch in ("decks", "collection"):
            state.store().visibility_set("user2", switch, True, Actor("user2", "User2", source="web"), "Fixture public")
        public = deck_page.deck_view(deck_id, omit="matchups")
        self.assertNotIn("box_checked_on", public)
        self.refused(403, body, profile="matt")

    def test_recipe_unavailable_for_malformed_assembly_never_falls_back_to_intended(self):
        deck = self.parsed()
        deck.header.append(decks.HeaderField("Assembled", "{bad"))
        self.write_parsed(deck)
        with mock.patch.object(collection, "scan_flag", side_effect=AssertionError("Unavailable box checked scanner")):
            info = box_check.project(deck, self.record(), {"available": False, "reason": "Physical source unavailable"})
        self.assertFalse(info["editable"])
        self.assertIsNone(info["recipe_sha256"])
        self.assertNotIn("scan", info)
        self.refused(409, {"profile": "matt", "id": "casual/a", "expect": self.record().sha256,
                           "recipe_sha256": "0" * 64, "rows": [], "extras": []})

    def test_malformed_packed_token_header_disables_ui_and_refuses_date_before_observations(self):
        body = self.payload()
        deck = self.parsed()
        deck.header.append(decks.HeaderField("Token cards", "not a valid quantity"))
        self.write_parsed(deck)
        body["expect"] = self.record().sha256
        info = box_check.project(deck, self.record(), assembly_takeapart.project(deck, self.record(), None))
        self.assertFalse(info["editable"])
        self.assertIsNone(info["recipe_sha256"])
        before = files.render(inventory.current(), decks=True)
        with mock.patch.object(boxcheck, "compare", side_effect=AssertionError("Malformed physical metadata interpreted")):
            self.refused(409, body)
        self.assertEqual(files.render(inventory.current(), decks=True), before)

    def test_late_index_failure_is_static_and_writes_no_date(self):
        body = self.payload()
        with mock.patch.object(assembly_takeapart, "_name", side_effect=RuntimeError("private fixture index path")):
            error = self.refused(503, body)
        self.assertNotIn("private fixture", error.message)
        self.assertIsNone(boxcheck.checked_on(self.parsed()))

    def test_separate_physical_art_map_does_not_change_intended_printing_or_claim_markers_printing(self):
        self.deck("a", "A", "built", f"Deck\n4 {ELF} (FDN) 227 *F*\n20 Forest\n")
        result = self.preview(("a", "target"))
        self.assertEqual(result["cards"][ELF]["img_small"], "/img/fdn/227/small")
        physical = result["decks"][0]["take_apart"]["sections"]
        self.assertTrue(all("finish" not in row and "set" not in row for rows in physical.values() for row in rows))
        self.assertIn(ELF, result["box_check_cards"])
        self.assertLessEqual(set(result["box_check_cards"]), {ELF, "Forest"})

    def test_historical_date_is_private_and_stays_out_of_editor_history_and_prose_fields(self):
        self.save()
        own = deck_page.deck_view("casual/a", omit="matchups")
        self.assertEqual(own["box_checked_on"], WHEN)
        self.assertNotIn("Box checked", editor.edit_view("casual/a")["fields"])
        self.assertNotIn("Box checked", history._fields(self.parsed(), ()))
        state.store().visibility_set("home", "decks", True, Actor("matt", "Matt", source="web"), "Fixture public deck")
        with access.using({"profile": "user2", "email": "user2@example.com", "remote": True}):
            self.assertTrue(guard.sees_deck("casual/a"))
            public = deck_page.deck_view("casual/a", omit="matchups")
            self.assertNotIn("box_checked_on", public)
            self.assertNotIn("Box checked", json.dumps(public))
            self.refused(403, {"profile": "user2", "id": "casual/a", "expect": self.record().sha256,
                               "recipe_sha256": "0" * 64, "rows": [], "extras": []})

    def test_write_lock_receipt_preserves_a_concurrent_edit_and_saves_no_date(self):
        body = self.payload()
        original = box_check.apply_op
        def change_then_apply(op, *args, **kwargs):
            held = self.record()
            changed = held.text.replace("# A\n", "# Concurrent A\n", 1)
            inventory.apply(Op("deck.save", {"deck_id": held.id, "text": changed, "base_sha256": held.sha256}),
                            Actor("claude", "Claude", source="cli"), "Fixture concurrent edit")
            return original(op, *args, **kwargs)
        with mock.patch.object(box_check, "apply_op", side_effect=change_then_apply):
            self.refused(409, body)
        self.assertEqual(self.parsed().title, "Concurrent A")
        self.assertIsNone(boxcheck.checked_on(self.parsed()))
