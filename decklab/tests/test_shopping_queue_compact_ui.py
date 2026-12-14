"""Unified queue rows keep inline MTGMate snapshots, notes, and safe unknown-error handling."""
import unittest

from decklab.tests import test_shopping_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingQueueCompactTests(unittest.TestCase):
    run_js = test_shopping_ui.ShoppingInteractionTests.run_js

    def run_compact_js(self, scenario):
        self.run_js("""
          state.may = {admin: true, orders: true, see_inventory: ['home']};
          const snap = (extra = {}) => ({shop: 'MTGMate', status: 'in_stock', fetched_at: '2026-10-28T03:05:00+11:00',
            price_aud: '4.50', stock: 2, set: '40k', collector_number: '249', finish: 'nonfoil',
            url: 'https://www.mtgmate.com.au/cards/Sol_Ring/40K/249', in_stock_printings: 2, error: null,
            back_in_stock: false, newly_in_stock: false, ...extra});
          const draw = queue => drawShopping({...empty, queue_revision: 'q1', to_buy: queue, queue_decks: []});
          const entry = n => main.querySelectorAll('[data-shop-queue]').find(node=>Number(node.getAttribute('data-shop-queue'))===n);
          toast=()=>{};
        """ + scenario)

    def test_snapshot_sits_inline_on_its_queue_row_without_duplication(self):
        self.run_compact_js("""
          draw([row('Sol Ring', {queue_row: 1, listed_aud: '6.00', listed_at: 'Card shop', checked: '2026-10-01',
            in_stock: 'yes', shop_snapshot: snap()})]);
          assert.equal(main.querySelector('.shop-queue-table'), null);
          const card = entry(1), full = card.querySelector('.shop-snapshot');
          assert.equal(full.parentNode, card);
          assert(full.textContent.includes('MTGMate: A$4.50, 2 in stock'));
          assert.equal(full.querySelector('time').getAttribute('datetime'), '2026-10-28T03:05:00+11:00');
          assert.equal(full.querySelector('a').getAttribute('href'), 'https://www.mtgmate.com.au/cards/Sol_Ring/40K/249');
          assert.equal(main.querySelectorAll('.shop-snapshot').length, 1);
        """)

    def test_notes_and_snapshot_both_show_inline_on_the_row(self):
        self.run_compact_js("""
          draw([row('Sol Ring', {queue_row: 1, notes: 'Keep me', shop_snapshot: snap()})]);
          const card = entry(1);
          assert.equal(card.querySelector('.shop-queue-notes').textContent, 'Keep me');
          assert(card.querySelector('.shop-snapshot'));
        """)

    def test_unchecked_row_shows_one_clear_line_and_no_snapshot(self):
        self.run_compact_js("""
          draw([row('Gamma', {queue_row: 1, shop_snapshot: null})]);
          assert(entry(1).textContent.includes('Not checked at a shop yet'));
          assert.equal(entry(1).querySelector('.shop-snapshot'), null);
          assert.equal(entry(1).querySelector('.shop-queue-notes'), null);
        """)

    def test_unknown_snapshot_never_shows_a_price_or_the_raw_error(self):
        self.run_compact_js("""
          const card = row('Alpha', {queue_row: 1, shop_snapshot: snap({status: 'unknown', price_aud: null, stock: null,
            set: null, url: null, error: 'SECRET raw error'})});
          draw([card]);
          const line = entry(1).querySelector('.shop-snapshot');
          assert(line.textContent.includes("the shop couldn't be read"));
          assert(!line.textContent.includes('A$'));
          assert(!line.textContent.includes('SECRET'));
          const mark = shopSnapshotMarker(card);
          assert.equal(mark.getAttribute('aria-label'), "MTGMate: price unknown, the shop couldn't be read");
          assert(!mark.getAttribute('aria-label').includes('A$'));
          assert(!mark.getAttribute('title').includes('SECRET'));
        """)

    def test_back_in_stock_stays_visible_at_a_glance(self):
        self.run_compact_js("""
          const card = row('Sol Ring', {queue_row: 1, state: 'waiting_for_stock', in_stock: 'no', listed_aud: '5.00',
            shop_snapshot: snap({back_in_stock: true, newly_in_stock: true})});
          draw([card]);
          const node = entry(1);
          assert(node.getAttribute('class').includes('shop-queue-back'));
          assert(node.querySelector('.shop-snapshot').textContent.includes('Back in stock'));
          const mark = shopSnapshotMarker(card);
          assert.equal(mark.textContent, 'Back');
          assert(mark.getAttribute('class').includes('shop-q-snap-back'));
          assert(mark.getAttribute('aria-label').startsWith('Back in stock. MTGMate: A$4.50, 2 in stock'));
        """)


if __name__ == "__main__":
    unittest.main()
