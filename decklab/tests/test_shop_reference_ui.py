"""Manual snapshot-to-reference copying is retired; live snapshots render compactly without contradictions."""
import unittest

from decklab.tests import test_shopping_ui as fixture
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShopReferenceUiTests(unittest.TestCase):
    run_js = fixture.ShoppingInteractionTests.run_js

    def test_manual_reference_copy_ui_is_retired_and_live_stock_replaces_stale_stock_contradiction(self):
        self.run_js("""
          state.profile = state.profiles[1];
          state.may = {admin: true, orders: true, see_inventory: ['home']};
          assert.equal(typeof shopReferenceButton, 'undefined');
          assert.equal(typeof shopPriceReview, 'undefined');
          const card = row('Alpha', {queue_row: 1, quantity: 3, state: 'waiting_for_stock', listed_aud: '0.50',
            listed_at: 'Old shop', in_stock: 'no', checked: '2026-11-01',
            shop_snapshots: [
              {shop: 'MTGMate', status: 'in_stock', price_aud: '3.00', stock: 3, back_in_stock: true,
                set: 'fdn', collector_number: '227', finish: 'nonfoil', condition: 'Near Mint', language: 'English',
                fetched_at: '2026-11-11T12:00:00Z', reference_receipt: 'a'.repeat(64)},
              {shop: 'Games Portal', status: 'unknown', fetched_at: '2026-11-11T12:00:00Z'},
            ]});
          drawShopping({...empty, queue_revision: 'q1', to_buy: [card]});
          const rendered = main.querySelector('.shop-queue-row');
          assert(rendered, 'Queue row renders on the Purchase queue tab');
          assert.equal(rendered.querySelector('.shop-reference-open'), null);
          assert(!rendered.textContent.includes('Use this as the reference'));
          assert(rendered.textContent.includes('Back in stock'));
          assert(rendered.textContent.includes('MTGMate'));
          assert(!rendered.textContent.includes('Games Portal'), 'Noisy unknown shop is hidden');
          assert(!rendered.textContent.includes('Out of stock when checked'), 'Live stock suppresses stale stock contradiction');
        """, task="queue")
