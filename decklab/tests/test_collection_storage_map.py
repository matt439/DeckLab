"""Synthetic collection snapshots, storage filing and physical audit receipts."""
import json
import unittest
from collections import Counter
from datetime import datetime
from unittest import mock

from decklab.lib import inventory, pool, state, tokens
from decklab.lib.api import collection_edit
from decklab.lib.api import collection_storage_map as storage_map
from decklab.lib.api import collection_storage_sections as sections
from decklab.lib.api import guard
from decklab.tests.test_api import COLLECTION, _write
from decklab.tests.test_collection_edit import CollectionEditTestCase
from decklab.tests.test_server import WRITE, ServerTestCase


class FilingTests(unittest.TestCase):
    def test_dividers_follow_front_face_artifact_and_land_filing(self):
        cases = (
            ({"type_line": "Creature — Human", "colors": ["W"]}, "White creatures"),
            ({"type_line": "Adventure // Creature", "colors": ["B"],
              "faces": [{"type_line": "Creature — Human", "colors": ["W"]},
                        {"type_line": "Sorcery — Adventure", "colors": ["B"]}]}, "White creatures"),
            ({"type_line": "Legendary Artifact Creature — Golem", "colors": ["W"]}, "Artifact creatures"),
            ({"type_line": "Artifact — Equipment", "colors": ["G"]}, "Artifacts"),
            ({"type_line": "Artifact Land", "produced_mana": ["W", "U"], "color_identity": ["W"]},
             "Multicolour lands"),
            ({"type_line": "Land", "produced_mana": ["C"], "color_identity": ["W"]}, "White lands"),
            ({"type_line": "Instant", "colors": [], "color_identity": ["U"]}, "Colourless spells"),
            (None, "Other cards"),
        )
        for card, label in cases:
            with self.subTest(label=label, card=card):
                self.assertEqual(sections.DIVIDERS[sections._divider(card)][0], label)


class StorageMapTests(CollectionEditTestCase):
    def section(self, label="Green creatures", space="home", place=None):
        return next(section for section in storage_map.view(space)["sections"]
                    if section["label"] == label and (place is None or section["place"] == place))

    def review(self, label="Green creatures", space="home", place=None):
        return storage_map.view(space, self.section(label, space, place)["id"])

    def record(self, review, counts=None, extra=0, profile="matt", **overrides):
        data = {"space": review["space"], "section": review["section"]["id"], "expect": review["expect"],
                "counts": {row["key"]: row["quantity"] for row in review["rows"]} if counts is None else counts,
                "extra": extra, **overrides}
        return self.call(storage_map.record, profile, **data)

    def test_map_uses_actual_loose_quantities_and_recorded_section(self):
        _write(self.box.magic / "collection.csv", COLLECTION + "Aerie Mystics,con,1,nonfoil,9,NM,en,\n"
               "Forest,fdn,280,foil,7,NM,en,full art\n")
        _write(self.box.magic / "locations.csv", "set,collector_number,finish,location\ncon,1,nonfoil,Row 2\n")
        elk = pool.InUse("casual/piled", "Hidden title", "built", Counter({"Llanowar Elves": 2}))
        packed = pool.InUse("casual/packed", "Hidden box", "built", Counter({"Llanowar Elves": 1}),
                            recorded=Counter({("Llanowar Elves", "fdn", "227", "nonfoil"): 1}))
        different = pool.Pool(Counter({"Llanowar Elves": 70}), {"Llanowar Elves": [("in the mail", 65)]}, [elk, packed])
        with mock.patch.object(pool, "load_pool", return_value=different):
            answer = storage_map.view()
            self.assertTrue(answer["ready"])
            self.assertEqual(answer["containers"],
                             [{"name": "Storage box", "sections": ["Row 1", "Row 2", "Row 3", "Row 4"],
                               "capacity": 2400}])
            populated = {section["label"]: (section["quantity"], section["place"])
                         for section in answer["sections"] if section["quantity"]}
            self.assertEqual(populated, {"Green creatures": (3, "Row 1"), "White creatures": (9, "Row 2"),
                                         "Artifacts": (1, "Row 2")})
            self.assertTrue(any(item["quantity"] == 7 and "basic" in item["label"].lower()
                                for item in answer["excluded"]))
            green = self.review()
        self.assertEqual({row["key"]: row["quantity"] for row in green["rows"]},
                         {"fdn|227|nonfoil": 2, "cmm|648|nonfoil": 1})
        self.assertNotIn("Hidden", str(green))
        self.assertNotIn("in the mail", str(answer))

    def test_storage_map_qualifies_printing_hints_and_provisional_boxes(self):
        _write(self.box.magic / "collection.csv", COLLECTION + "Llanowar Elves,m19,314,nonfoil,1,NM,en,\n")
        printing = Counter({("Llanowar Elves", "fdn", "227", "nonfoil"): 1})
        allocation = pool.InUse("casual/piled", "Hidden title", "built", Counter({"Llanowar Elves": 1}),
                                printings=printing)
        fixture = pool.Pool(Counter(), {}, [allocation])
        with mock.patch.object(pool, "load_pool", return_value=fixture):
            hinted = self.review()
            self.assertIn("estimated", storage_map.view()["notice"])
            audit = self.record(hinted)["section"]["audit"]
            self.assertTrue(audit["current"])
            self.assertTrue(audit["estimated"])
            self.assertTrue(self.section()["audit"]["estimated"])
            allocation.recorded = printing
            exact = self.review()
            self.assertNotIn("notice", storage_map.view())
            allocation.provisional = True
            provisional = self.review()
        expected = {"fdn|227|nonfoil": 4, "m19|314|nonfoil": 1, "cmm|648|nonfoil": 1}
        for report in (hinted, exact, provisional):
            self.assertEqual({row["key"]: row["quantity"] for row in report["rows"]}, expected)
            self.assertTrue(report["editable"])
        for report in (hinted, provisional):
            self.assertEqual({row["key"] for row in report["rows"] if row["estimated"]},
                             {"fdn|227|nonfoil", "m19|314|nonfoil"})
        self.assertFalse(any(row["estimated"] for row in exact["rows"]))

    def test_map_and_card_list_use_the_same_printing_without_an_exchange_rate(self):
        _write(self.box.magic / "collection.csv", COLLECTION + "Llanowar Elves,m19,314,nonfoil,1,NM,en,\n")
        allocation = pool.InUse("casual/piled", "Hidden title", "built", Counter({"Llanowar Elves": 1}))

        def usd(set_code, _number, _finish):
            return {"fdn": 1.25, "m19": 0.25}.get(set_code)

        with (mock.patch.object(pool, "load_pool", return_value=pool.Pool(Counter(), {}, [allocation])),
              mock.patch.object(collection_edit.cards, "usd_to_aud", side_effect=RuntimeError("no rate")),
              mock.patch.object(collection_edit.cards, "printing_usd", side_effect=usd)):
            detail = self.review()
            card_list = self.rows()
        self.assertEqual(card_list["prices"]["rows"], {})
        self.assertEqual(card_list["storage"]["rows"]["m19|314|nonfoil"]["held"], 1)
        self.assertEqual({row["key"]: row["quantity"] for row in detail["rows"]},
                         {"fdn|227|nonfoil": 5, "cmm|648|nonfoil": 1})

    def test_configured_sections_keep_the_setup_order_including_empty_ones(self):
        record = {"default": "box", "containers": [
            {"id": "box", "name": "Box", "kind": "box", "sections": ["Back", "Front"],
             "order": "colour-type", "holds": {"Front": "creatures"}, "capacity": 6},
            {"id": "binder", "name": "Binder", "kind": "binder", "sections": [], "order": "set"},
        ]}
        self.box.state.space_storage_put("home", record, 0, state.Actor("matt", "Matt", "home"), "Set storage")
        answer = storage_map.view()
        self.assertEqual(answer["containers"], [{"name": "Box", "sections": ["Back", "Front"], "capacity": 6},
                                                {"name": "Binder", "sections": [], "capacity": None}])
        self.assertFalse(any(item["place"] == "Back" for item in answer["sections"]))

    def test_double_faced_tokens_count_once_and_packed_copies_are_excluded(self):
        token = dict.fromkeys(tokens.FIELDS, "")
        token.update(front="Goblin", back="Treasure", quantity="5", notes="Fixture note")
        _write(self.box.magic / "tokens.csv", ",".join(tokens.FIELDS) + "\n"
               + ",".join(token[field] for field in tokens.FIELDS) + "\n")
        holds = {"built": {"rows": {0: 2}, "unmatched": []}}
        with mock.patch.object(tokens.reserve, "holds", return_value=holds):
            review = self.review("Token cards")
            row, = review["rows"]
            saved = self.record(review, counts={row["key"]: 2})["section"]["audit"]
        self.assertEqual((review["section"]["quantity"], review["section"]["place"]), (3, "Row 4"))
        self.assertEqual(review["section"]["token_quantity"], 3)
        self.assertEqual([row["quantity"] for row in review["rows"]], [3])
        self.assertIn("Goblin", review["rows"][0]["name"])
        self.assertIn("Treasure", review["rows"][0]["name"])
        self.assertNotIn("Fixture note", str(review))
        difference, = saved["differences"]
        self.assertEqual((difference["key"], difference["token"]), (row["key"], row["token"]))
        self.assertTrue(difference["estimated"])
        self.assertNotIn("notes", difference["token"])

    def test_saved_discrepancies_use_exact_rows_without_inventory_writes(self):
        _write(self.box.magic / "collection.csv", COLLECTION + "Elvish Mystic,cmm,648,foil,2,NM,en,\n")
        with mock.patch.object(pool, "load_pool", return_value=pool.Pool(Counter(), {}, [])):
            review = self.review()
            before = self.magic_files()
            counts = {row["key"]: row["quantity"] for row in review["rows"]}
            counts.update({"cmm|648|foil": 0, "cmm|648|nonfoil": 3})
            with self.as_("user1"):
                household = self.review()
                self.assertTrue(household["can_audit"])
                self.assertFalse(household["editable"])
                self.assertEqual(household["expect"], review["expect"])
                self.assertFalse(storage_map.view()["editable"])
                result = self.record(household, counts, extra=1, profile="user1")["section"]["audit"]
            reread = self.review()["section"]["audit"]
            adjacent = self.section("White creatures")["audit"]
        self.assertEqual(reread, result)
        self.assertTrue(reread["current"])
        self.assertIsNotNone(datetime.fromisoformat(reread["audited_at"]).tzinfo)
        self.assertEqual({key: reread[key] for key in ("expected", "observed", "missing", "surplus", "extra",
                                                       "mismatch_rows")},
                         {"expected": 8, "observed": 9, "missing": 2, "surplus": 2, "extra": 1,
                          "mismatch_rows": 2})
        self.assertEqual({(row["set"], row["collector_number"], row["finish"]): (row["expected"], row["observed"])
                          for row in reread["differences"]},
                         {("cmm", "648", "foil"): (2, 0), ("cmm", "648", "nonfoil"): (1, 3)})
        self.assertIsNone(adjacent)
        self.assertEqual(self.magic_files(), before)
        self.assertEqual(self.writes, [])

    def test_invalid_counts_do_not_mark_the_section_audited(self):
        review = self.review()
        exact = {row["key"]: row["quantity"] for row in review["rows"]}
        key = next(iter(exact))
        for counts, extra in (({}, 0), ({**exact, "fake": 1}, 0), ({**exact, key: True}, 0),
                              ({**exact, key: -1}, 0), ({**exact, key: 0.5}, 0), ({**exact, key: "1"}, 0),
                              (exact, -1), (exact, True), (exact, 2**53)):
            with self.subTest(counts=counts, extra=extra):
                self.assertApiError(400, self.record, review, counts, extra)
        self.assertIsNone(self.section()["audit"])

    def test_known_wrong_finish_and_unidentified_extras_are_kept_for_recheck(self):
        with mock.patch.object(pool, "load_pool", return_value=pool.Pool(Counter(), {}, [])):
            review = self.review()
            counts = {row["key"]: row["quantity"] for row in review["rows"]}
            counts["fdn|227|nonfoil"] -= 1
            result = self.record(review, counts, extra=2, unlisted=[
                {"set": "FDN", "collector_number": "227", "finish": "foil", "quantity": 1},
            ])
            saved = result["section"]["audit"]
            self.assertEqual((saved["expected"], saved["observed"], saved["missing"], saved["surplus"], saved["extra"],
                              saved["unidentified_extra"], saved["mismatch_rows"]), (6, 8, 1, 0, 3, 2, 2))
            self.assertTrue(saved["needs_review"])
            self.assertEqual([(row["key"], row["expected"], row["observed"]) for row in saved["differences"]],
                             [("fdn|227|nonfoil", 5, 4), ("fdn|227|foil", 0, 1)])
            self.assertEqual(saved, self.review()["section"]["audit"])
            self.assertEqual(result["expect"], self.review()["expect"])

            _write(self.box.magic / "collection.csv", COLLECTION.replace("227,nonfoil,5", "227,nonfoil,4"))
            old = self.section()["audit"]
            self.assertFalse(old["current"])
            self.assertTrue(old["needs_review"])
            self.assertNotIn("differences", old)
            self.assertApiError(409, self.record, {**review, "expect": result["expect"]})
            matched = self.record(self.review())["section"]["audit"]
            self.assertTrue(matched["current"])
            self.assertFalse(matched["needs_review"])
            self.assertEqual(matched["differences"], [])

    def test_invalid_unlisted_printings_do_not_save_a_report(self):
        review = self.review()
        foil = {"set": "fdn", "collector_number": "227", "finish": "foil", "quantity": 1}
        bad = ([{**foil, "finish": "nonfoil"}], [{**foil, "finish": "etched"}], [{**foil, "quantity": True}],
               [{**foil, "quantity": 0}], [{**foil, "set": "xxxx"}], [{**foil, "collector_number": "unknown"}],
               [{**foil, "name": "Someone supplied this name"}], [foil, {**foil, "set": "FDN"}],
               [foil] * (storage_map.MAX_UNLISTED + 1), {"printing": foil})
        for rows in bad:
            with self.subTest(rows=rows if not isinstance(rows, list) or len(rows) < 3 else "oversized"):
                self.assertApiError(400, self.record, review, unlisted=rows)
        self.assertIsNone(self.section()["audit"])

    def test_legacy_difference_gets_edit_key_only_while_exact_row_can_be_proved(self):
        with mock.patch.object(pool, "load_pool", return_value=pool.Pool(Counter(), {}, [])):
            review = self.review()
            ident = review["section"]["id"]
            row = next(row for row in review["rows"] if row["name"] == "Llanowar Elves")
            difference = {field: row[field] for field in ("name", "set", "collector_number", "finish")}
            difference.update(expected=row["quantity"], observed=row["quantity"] - 1)
            expected = review["section"]["quantity"]
            stored = {"digest": review["expect"].split(":", 1)[1], "expected": expected, "observed": expected - 1,
                      "extra": 0, "missing": 1, "surplus": 0, "mismatch_rows": 1, "differences": [difference]}
            state.store().collection_audit_record("home", ident, 0, lambda *_: stored,
                                                  state.Actor("matt", "Matt", "home"), "Record fixture audit")
            self.assertEqual(self.review()["section"]["audit"]["differences"], [{**difference, "key": row["key"]}])
            _write(self.box.magic / "collection.csv", COLLECTION.replace("fdn,227,nonfoil,5", "fdn,227,foil,5"))
            after = self.review()["section"]["audit"]
            self.assertFalse(after["current"])
            self.assertEqual(after["differences"], [difference])

    def test_an_empty_configured_divider_can_record_unlisted_cards(self):
        review = self.review("White creatures")
        self.assertEqual((review["section"]["quantity"], review["rows"]), (0, []))
        result = self.record(review, extra=4)["section"]["audit"]
        self.assertEqual((result["observed"], result["mismatch_rows"], result["extra"]), (4, 0, 4))

    def test_revision_blocks_a_second_audit_from_the_same_receipt(self):
        review = self.review()
        saved = self.record(review)["section"]["audit"]
        self.assertApiError(409, self.record, review, extra=4)
        self.assertEqual(self.review()["section"]["audit"], saved)

    def test_fresh_snapshot_rejects_quantity_change_even_in_a_pinned_request(self):
        review = self.review()
        self.record(review)
        open_again = self.review()
        with inventory.pinned():
            _write(self.box.magic / "collection.csv", COLLECTION.replace("227,nonfoil,5", "227,nonfoil,6"))
            self.assertApiError(409, self.record, open_again)
        audit = self.section()["audit"]
        self.assertFalse(audit["current"])
        self.assertEqual(audit["observed"], open_again["section"]["quantity"])

    def test_cached_inventory_cannot_confirm_a_saved_audit_is_current(self):
        review = self.review()
        saved = self.record(review)["section"]["audit"]
        cached = inventory.current().replace(stale="Fixture database is unavailable")
        _write(self.box.magic / "collection.csv", COLLECTION.replace("227,nonfoil,5", "227,nonfoil,6"))
        with mock.patch.object(self.backend, "load", return_value=cached):
            summary = self.section()["audit"]
            detail = self.review()
        self.assertIsNone(summary["current"])
        historical = {key: value for key, value in saved.items() if key != "estimated"}
        self.assertEqual(detail["section"]["audit"], {**historical, "current": None})
        self.assertFalse(detail["ready"])
        self.assertIsNone(detail["expect"])
        self.assertNotIn("scan", detail)
        self.assertFalse(self.section()["audit"]["current"])

    def test_unreadable_token_counts_leave_saved_audit_freshness_unknown(self):
        token = dict.fromkeys(tokens.FIELDS, "")
        token.update(front="Goblin", back="Treasure", quantity="5")
        path = self.box.magic / "tokens.csv"
        content = ",".join(tokens.FIELDS) + "\n" + ",".join(token[field] for field in tokens.FIELDS) + "\n"
        _write(path, content)
        review = self.review("Token cards")
        row, = review["rows"]
        saved = self.record(review, counts={row["key"]: 4})["section"]["audit"]
        _write(path, "invalid,header\n")
        summary = self.section("Token cards")
        detail = self.review("Token cards")
        self.assertFalse(summary["auditable"])
        self.assertIsNone(summary["audit"]["current"])
        historical = {key: value for key, value in saved.items() if key != "estimated"}
        self.assertEqual(detail["section"]["audit"], {**historical, "current": None})
        self.assertIsNone(detail["expect"])
        self.assertNotIn("scan", detail)
        self.assertTrue(self.review()["editable"])
        _write(path, content)
        self.assertEqual(self.review("Token cards")["section"]["audit"], saved)

    def test_same_total_printing_swap_marks_previous_audit_out_of_date(self):
        with mock.patch.object(pool, "load_pool", return_value=pool.Pool(Counter(), {}, [])):
            review = self.review()
            saved = self.record(review)["section"]["audit"]
            _write(self.box.magic / "collection.csv", COLLECTION.replace("227,nonfoil,5", "227,foil,5"))
            reloaded = self.review()
        self.assertEqual(reloaded["section"]["quantity"], saved["expected"])
        self.assertFalse(reloaded["section"]["audit"]["current"])
        self.assertIn("fdn|227|foil", {row["key"] for row in reloaded["rows"]})

    def test_a_manually_filed_empty_divider_keeps_its_last_audit(self):
        location_file = self.box.magic / "locations.csv"
        _write(location_file, "set,collector_number,finish,location\nfdn,227,nonfoil,Row 3\n")
        review = self.review(place="Row 3")
        self.record(review)
        location_file.unlink()
        after = self.review(place="Row 3")
        self.assertEqual(after["section"]["id"], review["section"]["id"])
        self.assertEqual((after["section"]["quantity"], after["rows"]), (0, []))
        self.assertFalse(after["section"]["audit"]["current"])

    def test_unreadable_location_source_cannot_be_replaced_with_a_default_guess(self):
        _write(self.box.magic / "locations.csv", "invalid,header\n")
        self.assertApiError(409, storage_map.view, contains="locations")

    def test_publishing_collection_does_not_publish_section_audits(self):
        home = self.review()
        self.record(home)
        with (
            self.as_("user2"),
            mock.patch.object(guard, "public_spaces", return_value=frozenset({"home"})),
            mock.patch.object(state.store(), "collection_audits", side_effect=AssertionError("private read")),
        ):
            self.assertApiError(403, storage_map.view, "home")
            self.assertApiError(403, storage_map.view, "home", home["section"]["id"])
            self.assertApiError(403, self.record, home, profile="user2")
        with self.as_("matt"):
            self.assertApiError(403, storage_map.view, "user2")  # administrative role is scoped to home
        with self.as_("user2"):
            own = self.section("No storage location", "user2")
            self.assertEqual(own["quantity"], 2)
            self.assertFalse(own["auditable"])
            self.assertIsNone(own["audit"])

    def test_missing_audit_migration_cannot_record_a_previously_open_section(self):
        review = self.review()
        self.box.state.collection_audits_ready = False
        view = storage_map.view()
        self.assertFalse(view["ready"])
        self.assertApiError(409, self.record, review)
        self.assertApiError(409, self.call, storage_map.record, "matt", space="home",
                            section=review["section"]["id"], expect=review["expect"], saved=True, dismiss=True)

    def test_dismiss_saved_audit_clears_current_and_stale_audits_without_inventory_writes(self):
        with mock.patch.object(pool, "load_pool", return_value=pool.Pool(Counter(), {}, [])):
            review = self.review()
            before = self.magic_files()
            counts = {row["key"]: row["quantity"] for row in review["rows"]}
            counts["fdn|227|nonfoil"] -= 1
            saved = self.record(review, counts, extra=1)
            self.assertTrue(saved["section"]["audit"]["current"])
            self.assertTrue(saved["section"]["audit"]["needs_review"])

            # Shared home auditor (cards.audit without collection.edit) can dismiss a current saved audit.
            with self.as_("user1"):
                cleared = self.call(storage_map.record, "user1", space="home", section=review["section"]["id"],
                                    expect=saved["expect"], saved=True, dismiss=True)
            self.assertIsNone(cleared["section"]["audit"])
            self.assertEqual(cleared["rows"], review["rows"])
            self.assertTrue(cleared["expect"].startswith("0:"))
            self.assertEqual(cleared["expect"], self.review()["expect"])
            self.assertIsNone(self.review()["section"]["audit"])
            self.assertEqual(self.magic_files(), before)
            self.assertEqual(self.writes, [])
            # Dismissing again with the old revision conflicts.
            self.assertApiError(409, self.call, storage_map.record, "user1", space="home",
                                section=review["section"]["id"], expect=saved["expect"], saved=True, dismiss=True)

            # Record again, then change inventory so the saved audit becomes stale (current: False, needs_review: True).
            again = self.record(self.review(), counts)
            _write(self.box.magic / "collection.csv", COLLECTION.replace("227,nonfoil,5", "227,nonfoil,4"))
            stale_before = self.magic_files()
            stale = self.review()
            self.assertFalse(stale["section"]["audit"]["current"])
            self.assertTrue(stale["section"]["audit"]["needs_review"])
            with self.as_("user1"):
                dismissed = self.call(storage_map.record, "user1", space="home", section=stale["section"]["id"],
                                      expect=stale["expect"], saved=True, dismiss=True)
            self.assertIsNone(dismissed["section"]["audit"])
            self.assertEqual(dismissed["rows"], stale["rows"])
            self.assertEqual(dismissed["expect"], self.review()["expect"])
            self.assertTrue(dismissed["expect"].startswith("0:"))
            self.assertEqual(self.magic_files(), stale_before)
            self.assertEqual(self.writes, [])

            # Integer revision is also accepted and allows recording a fresh audit afterwards.
            third = self.record(self.review(), {row["key"]: row["quantity"] for row in stale["rows"]}, extra=1)
            dismissed_int = self.call(storage_map.record, "matt", space="home", section=stale["section"]["id"],
                                      expect=third["section"]["audit"]["revision"], saved=True, dismiss=True)
            self.assertIsNone(dismissed_int["section"]["audit"])
            fresh = self.record(self.review())
            self.assertEqual(fresh["section"]["audit"]["revision"], 1)
            self.assertFalse(fresh["section"]["audit"]["needs_review"])
            self.assertEqual(again["section"]["audit"]["revision"], 1)

    def test_dismiss_saved_audit_for_manually_filed_empty_divider_returns_clean_empty_section(self):
        location_file = self.box.magic / "locations.csv"
        _write(location_file, "set,collector_number,finish,location\nfdn,227,nonfoil,Row 3\n")
        review = self.review(place="Row 3")
        self.record(review, extra=1)
        location_file.unlink()
        stale = self.review(place="Row 3")
        self.assertFalse(stale["section"]["audit"]["current"])
        cleared = self.call(storage_map.record, "matt", space="home", section=stale["section"]["id"],
                            expect=stale["expect"], saved=True, dismiss=True)
        self.assertIsNone(cleared["section"]["audit"])
        self.assertEqual(cleared["rows"], [])
        self.assertIsNone(cleared["expect"])
        self.assertFalse(any(item["id"] == stale["section"]["id"] for item in storage_map.view()["sections"]))

    def test_dismiss_saved_audit_enforces_permissions_non_disclosure_and_payload_validation(self):
        home = self.review()
        saved = self.record(home, extra=1)
        ident = home["section"]["id"]
        valid = {"space": "home", "section": ident, "expect": saved["expect"], "saved": True, "dismiss": True}

        # Personal collector can dismiss their own saved audit.
        self.box.state.space_storage_put("user2", [{"name": "Box", "order": "colour-type"}], 0,
                                         state.Actor("user2", "User2", "tunnel"), "Set user2 box")
        with self.as_("user2"):
            own = self.review("Green creatures", "user2")
            own_saved = self.record(own, extra=1, profile="user2")
            own_cleared = self.call(storage_map.record, "user2", space="user2", section=own["section"]["id"],
                                    expect=own_saved["expect"], saved=True, dismiss=True)
            self.assertIsNone(own_cleared["section"]["audit"])

            # Other space cannot dismiss home's audit even when home's collection is Public or payload is invalid.
            with mock.patch.object(guard, "public_spaces", return_value=frozenset({"home"})):
                self.assertApiError(403, self.call, storage_map.record, "user2", **valid,
                                    contains=guard.COLLECTION_HIDDEN)
                self.assertApiError(403, self.call, storage_map.record, "user2", space="home", section="bad",
                                    expect="bad", saved=False, dismiss=True, contains=guard.COLLECTION_HIDDEN)

        # Admin cannot dismiss another space's audit.
        with self.as_("matt"):
            self.assertApiError(403, self.call, storage_map.record, "matt", space="user2",
                                section=ident, expect=saved["expect"], saved=True, dismiss=True,
                                contains=guard.COLLECTION_HIDDEN)

        # Home member without shared_audits cannot dismiss.
        with self.as_("user1"):
            with mock.patch("decklab.lib.api.settings._config_profiles",
                            return_value=[{"id": "user1", "name": "User1", "role": "member",
                                           "space": "home", "shared_audits": False}]):
                self.assertApiError(403, self.call, storage_map.record, "user1", **valid,
                                    contains=guard.COLLECTION_HIDDEN)

        # Conflicting or malformed payloads return 400 without modifying the saved audit.
        bad_payloads = (
            {**valid, "saved": False},
            {k: v for k, v in valid.items() if k != "saved"},
            {**valid, "preview": True},
            {**valid, "decisions": {"fdn|227|nonfoil": "current"}},
            {**valid, "receipt": "a" * 64},
            {**valid, "counts": {}, "extra": 0},
            {**valid, "dismiss": "yes"},
            {**valid, "expect": "bad"},
            {**valid, "expect": "1"},
            {**valid, "expect": None},
            {**valid, "expect": True},
            {**valid, "expect": -1},
            {**valid, "section": "not-a-hash"},
        )
        for bad in bad_payloads:
            with self.subTest(bad=bad):
                self.assertApiError(400, self.call, storage_map.record, "matt", **bad)

        # Revision mismatch returns 409 without modifying the saved audit.
        for wrong in ("0:" + "a" * 64, "9:" + "a" * 64, 0, 9):
            with self.subTest(wrong=wrong):
                self.assertApiError(409, self.call, storage_map.record, "matt", **{**valid, "expect": wrong})
        self.assertEqual(self.review()["section"]["audit"], saved["section"]["audit"])


class StorageMapHttpTests(ServerTestCase):
    def test_named_same_origin_audit_round_trip(self):
        endpoint = "/api/collection/storage-map"
        named = {"X-Deck-Lab-Viewer": "user1"}
        code, _, _ = self.request("GET", endpoint, script=False)
        self.assertEqual(code, 403)
        map_data = self.get_json(endpoint, headers=named)
        section = next(item for item in map_data["sections"] if item["label"] == "Green creatures")
        detail_url = endpoint + "?section=" + section["id"]
        review = self.get_json(detail_url, headers=named)
        observed = {row["key"]: row["quantity"] for row in review["rows"]}
        body = json.dumps({"space": "home", "profile": "user1", "section": section["id"], "expect": review["expect"],
                           "counts": observed, "extra": 1}).encode()
        write = {**named, **WRITE}
        origin = {**write, "Origin": f"http://127.0.0.1:{self.port}"}
        self.assertError(endpoint, 403, "POST", body, {**write, "Origin": "http://untrusted.example"})
        saved = self.get_json(endpoint, method="POST", headers=origin, body=body)
        loaded = self.get_json(detail_url, headers=named)
        self.assertEqual(loaded["section"], saved["section"])
        self.assertEqual(loaded["section"]["audit"]["observed"], section["quantity"] + 1)

        dismiss_body = json.dumps({"space": "home", "profile": "user1", "section": section["id"],
                                   "expect": saved["expect"], "saved": True, "dismiss": True}).encode()
        self.assertError(endpoint, 403, "POST", dismiss_body, {**write, "Origin": "http://untrusted.example"})
        cleared = self.get_json(endpoint, method="POST", headers=origin, body=dismiss_body)
        self.assertIsNone(cleared["section"]["audit"])
        self.assertEqual(self.get_json(detail_url, headers=named)["section"]["audit"], None)
        self.assertError(endpoint, 409, "POST", dismiss_body, origin)
