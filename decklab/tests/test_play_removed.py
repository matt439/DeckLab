"""S40: retained games/plans with exact removed-deck markers, never live removals."""
import copy
import json
import unittest

from decklab.lib import access, state
from decklab.lib.api import activity, play_records as play
from decklab.lib.state import rules
from decklab.lib.state.memory import MemoryStore
from decklab.lib.state.play import REMOVED_DECK, is_removed_deck, record_deck_ids
from decklab.tests.test_api import ApiTestCase
from decklab.tests.game_history_fixtures import MixedFixture
from decklab.tests.test_activity import ADMIN, BY_ID, _change, _row
from decklab.tests import db_support
from decklab.tests.test_state_contract import game, plan, ID_A, ID_B, MATT


class RemovedMarkerTests(unittest.TestCase):
    def test_only_the_exact_two_key_marker_is_recognised(self):
        self.assertTrue(is_removed_deck(copy.deepcopy(REMOVED_DECK)))
        for value in (None, {}, True, {"removed": 1, "title": "a removed deck"},
                      {"removed": True}, {"removed": True, "title": "Former person's deck"},
                      {**REMOVED_DECK, "id": "user2/casual/a"}, {**REMOVED_DECK, "player": "Private name"}):
            with self.subTest(value=value):
                self.assertFalse(is_removed_deck(value))

    def test_identity_contains_only_survivors_and_cannot_lose_the_owned_plan_deck(self):
        side = {"id": "casual/survivor"}
        self.assertEqual(record_deck_ids("games", {"sides": [REMOVED_DECK, side], "space": "", "notes": ""}),
                         ["casual/survivor"])
        self.assertEqual(record_deck_ids("sideboards", {"deck": side, "opponent": REMOVED_DECK}),
                         ["casual/survivor"])
        for kind, content in (("games", {"sides": [REMOVED_DECK, REMOVED_DECK]}),
                              ("games", {"sides": [REMOVED_DECK]}),
                              ("games", {"sides": [REMOVED_DECK, side], "space": "", "notes": "Private"}),
                              ("sideboards", {"deck": REMOVED_DECK, "opponent": side}),
                              ("games", {"sides": [{**REMOVED_DECK, "sha256": "private"}, side]})):
            with self.subTest(kind=kind, content=content), self.assertRaises(state.Invalid):
                record_deck_ids(kind, content)


class RemovedStoreContract:
    def test_removed_sides_keep_hash_and_only_surviving_audit_ids(self):
        records = [game(ID_A), plan(ID_B)]
        records[0]["sides"][0] = copy.deepcopy(REMOVED_DECK)
        records[0].update(space="", notes="")
        records[1]["opponent"] = copy.deepcopy(REMOVED_DECK)
        for record in records:
            saved = self.store.play_put(record["kind"], record, None, MATT, "Retain a mixed record")
            loaded = self.store.play_get(record["kind"], record["id"])
            self.assertEqual(saved, record)
            self.assertEqual(rules.record_bytes(loaded), rules.record_bytes(record))
            self.assertEqual(rules.record_sha(loaded), rules.record_sha(record))
        for change in self.store.activity()["changes"]:
            after = change["rows"][0]["after"]
            self.assertEqual(after["deck_ids"], record_deck_ids(after["kind"], after["content"]))
            self.assertEqual(len(after["deck_ids"]), 1)


class MemoryRemovedStoreTests(RemovedStoreContract, unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()


class PgRemovedStoreTests(RemovedStoreContract, db_support.DbTestCase):
    def setUp(self):
        from decklab.lib.state.pg import PgStore, Breaker
        db_support.reset(self.dbname)
        db_support.seed_membership(self.dbname)
        self.store = PgStore(dbname=self.dbname, breaker=Breaker())


class RemovedPlayTests(MixedFixture, ApiTestCase):
    def removed_game(self, *, recorder="home", removed_index=0):
        if not hasattr(self, "original_mixed"):
            self.original_mixed = copy.deepcopy(self.box.state.play_get("games", self.mixed))
        record = copy.deepcopy(self.original_mixed)
        record["sides"][removed_index] = copy.deepcopy(REMOVED_DECK)
        record["space"] = recorder
        record["notes"] = "" if not recorder else "Surviving recorder's note"
        record["updated_by"] = "someone"
        old = self.box.state.play_get("games", self.mixed)
        record["revision"] = old["revision"] + 1
        self.box.state.play_put("games", record, rules.record_sha(old), state.Actor("test", "a test"), "Seed retained game")
        return record

    def removed_plan(self):
        record = copy.deepcopy(self.box.state.play_get("sideboards", self.home_plan))
        old = copy.deepcopy(record)
        record["opponent"] = copy.deepcopy(REMOVED_DECK)
        record["revision"] += 1
        self.box.state.play_put("sideboards", record, rules.record_sha(old), state.Actor("test", "a test"), "Seed retained plan")
        return record

    def entry(self, kind, record_id):
        return next(record for record in play.play_history_download()[kind] if record["id"] == record_id)

    def test_game_reads_in_both_seat_orders_and_retains_surviving_snapshot(self):
        for index, survivor in ((0, "matt"), (1, "user2")):
            record = self.removed_game(removed_index=index)
            with access.viewing(survivor):
                shown = self.entry("games", self.mixed)
            self.assertEqual(shown["sides"][index], REMOVED_DECK)
            self.assertEqual(shown["sides"][1-index], record["sides"][1-index])

    def test_public_retained_game_hides_the_surviving_private_list(self):
        self.removed_game(recorder="")
        self.box.state.visibility_set("home", "games", True, state.Actor("test", "a test"), "Publish fixture games")
        with access.viewing("user3"):
            shown = self.entry("games", self.mixed)
        self.assertEqual(shown["sides"][0], REMOVED_DECK)
        self.assertTrue(shown["sides"][1]["hidden"])
        self.assertNotIn("sections", shown["sides"][1])

    def test_plan_with_removed_opponent_downloads_with_its_original_deck(self):
        record = self.removed_plan()
        with access.viewing("matt"):
            self.assertEqual(self.entry("sideboards", self.home_plan), record)

    def test_activity_names_removed_deck_without_recovering_its_old_identity(self):
        record = self.removed_game(recorder="")
        header, content, ids = rules.split_record("games", record)
        row = _row("play_record", "UPDATE", {"kind": "games", "id": self.mixed},
                   after={**header, "content": content, "deck_ids": ids})
        shown = activity.visible_change(_change([row], actor="matt", source="web", message="Retain game"), ADMIN, BY_ID)
        self.assertIn("a removed deck", shown["headline"])
        self.assertNotIn("User2", json.dumps(shown))


if __name__ == "__main__":
    unittest.main()
