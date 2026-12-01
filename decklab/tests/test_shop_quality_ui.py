"""Readable chosen-listing facts and preference exclusions on Shopping and Prices."""
import unittest

from decklab.tests import test_shopping_ui as shopping_fixture
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShopQualityUiTests(unittest.TestCase):
    run_js = shopping_fixture.ShoppingInteractionTests.run_js

    def test_chosen_condition_language_and_skipped_cheaper_copy_are_visible_and_spoken(self):
        self.run_js("""
          const snap = {shop: 'MTGMate', status: 'in_stock', price_aud: '3.00', stock: 1, set: 'fdn', collector_number: '227',
            finish: 'nonfoil', fetched_at: '2026-11-11T12:00:00Z', condition: 'Lightly Played', language: 'Japanese', skipped_cheaper: true};
          const chosen = shopSnapshotOne(snap);
          assert(chosen.textContent.includes('Lightly Played, Japanese'));
          assert(chosen.textContent.includes('Cheaper copy skipped by household preference'));
          assert(shopSnapshotMarker({shop_snapshots: [snap]}).getAttribute('aria-label').includes('Lightly Played, Japanese'));
          const unknown = shopSnapshotOne({...snap, condition: null, language: null, skipped_cheaper: false});
          assert(unknown.textContent.includes('Condition unknown, language unknown'));
          assert(!unknown.textContent.includes('Near Mint')); assert(!unknown.textContent.includes('English'));
        """)

    def test_no_eligible_listing_explains_the_preference_without_claiming_a_price(self):
        self.run_js("""
          const preference = {minimum_condition: 'LP', english_only: true};
          const item = shopSnapshotOne({shop: 'MTGMate', status: 'not_eligible', listing_preferences: preference, price_aud: '0.50'});
          assert(item.textContent.includes('no listing meets'));
          assert(item.textContent.includes('Lightly Played or better, English only'));
          assert(!item.textContent.includes('A$0.50'));
        """)

    def test_deck_unit_evidence_keeps_unknowns_explicit(self):
        self.run_js("""
          const unit = {shop: 'MTGMate', scope: 'nonfoil', status: 'in_stock', fetched_at: '2026-11-11T12:00:00Z',
            price_aud: '3.00', stock: 1, set: 'fdn', collector_number: '227', finish: 'nonfoil', condition: null, language: null,
            url: 'https://www.mtgmate.com.au/cards/Llanowar_Elves/FDN/227', preference_applied: true};
          const facts = shopMissingSnapshotOf(unit, 'MTGMate');
          const node = shopMissingSnapshotOne(facts, false);
          assert(node.textContent.includes('meeting the household preference'));
          assert(node.textContent.includes('Condition unknown, language unknown'));
        """)
