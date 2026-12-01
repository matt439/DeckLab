"""Historical purchase targets round trip as nullable AUD unit amounts."""
from decimal import Decimal
import unittest

from decklab.lib.inventory import watchlist_targets as targets


class WatchlistTargetRulesTests(unittest.TestCase):
    def test_unset_and_exact_aud_cents_are_canonical_without_rounding(self):
        for value in (None, "", "   "):
            self.assertIsNone(targets.normalize(value))
        for value, expected in (("0", "0.00"), (0, "0.00"), ("00.50", "0.50"), ("3.5", "3.50"),
                                (Decimal("4.20"), "4.20"), ("999999999.99", "999999999.99")):
            self.assertEqual(targets.normalize(value), expected)
        for value in (True, False, -1, "1.005", "1e2", float("nan"), "Infinity", "1000000000", {}, "A$5"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                targets.normalize(value)
