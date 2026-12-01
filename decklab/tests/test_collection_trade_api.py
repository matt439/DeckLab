"""Older Collection pages can no longer submit or preview trades."""
import json

from decklab.tests.test_server import ServerTestCase


class RetiredTradeRoutesTests(ServerTestCase):
    def test_old_trade_preview_and_save_cannot_change_the_collection(self):
        before = self.get_json("/api/collection/rows?space=home")
        body = json.dumps({
            "profile": "matt", "space": "home", "sha256": before["sha256"],
            "gave": [{"set": "fdn", "collector_number": "227", "finish": "nonfoil", "quantity": 1}],
            "got": [{"name": "Black Lotus", "set": "lea", "collector_number": "232",
                     "finish": "nonfoil", "quantity": 1}],
        }).encode()
        for path in ("/api/collection/trade/preview", "/api/collection/trade"):
            with self.subTest(path=path):
                self.assertError(path, 404, "POST", body)
        after = self.get_json("/api/collection/rows?space=home")
        self.assertEqual(after["sha256"], before["sha256"])
