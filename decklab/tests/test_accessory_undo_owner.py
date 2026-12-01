"""Audit records remain readable without allowing Undo to change an accessory's collection."""
import copy
import unittest
from unittest import mock

from decklab.lib import inventory, profiles
from decklab.lib.inventory import accessory_undo as undo
from decklab.tests import accessory_undo_support as support, household_config


class AccessoryOwnerUndoTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(profiles, "read", return_value=household_config.PROFILES))
        self.store = support.AuditAccessoryInventory()
        self.addCleanup(inventory.use(self.store))

    def test_historical_sharing_and_cross_collection_moves_cannot_be_reversed(self):
        for restored, current in (("matt", "shared"), ("shared", "home"), ("user1", "home"),
                                  ("user2", "home"), ("home", "user2")):
            with self.subTest(restored=restored, current=current):
                self.store.seed(owner=current)
                self.store.audit[support.CHANGE_ID][0]["before"]["owner"] = restored
                before = copy.deepcopy(self.store.audit)
                with self.assertRaises(undo.UndoUnsupported):
                    undo.review(support.CHANGE_ID, None, self.store.snapshot, self.store)
                with self.assertRaises(undo.UndoMissing):
                    undo.review(support.CHANGE_ID, frozenset({"home"}), self.store.snapshot, self.store)
                self.assertEqual(self.store.audit, before)
                self.assertEqual(self.store.writes, [])
