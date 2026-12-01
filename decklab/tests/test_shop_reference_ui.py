"""Explicit reference reviews keep their original person, row and page."""
import unittest

from decklab.tests import test_shopping_ui as fixture
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShopReferenceUiTests(unittest.TestCase):
    run_js = fixture.ShoppingInteractionTests.run_js

    def review_js(self, scenario):
        self.run_js("""
          state.profile = state.profiles[1];
          state.may = {admin: true, orders: true, see_inventory: ['home']};
          const card = row('Alpha', {queue_row: 1, quantity: 3, notes: 'Keep the note', listed_aud: '0.50',
            listed_at: 'Old shop', in_stock: 'no', checked: '2026-11-01'});
          const snap = {shop: 'MTGMate', shop_key: 'mtgmate', status: 'in_stock', price_aud: '3.00', stock: 3,
            set: 'fdn', collector_number: '227', finish: 'nonfoil', condition: 'Near Mint', language: 'English',
            fetched_at: '2026-11-11T12:00:00Z', reference_receipt: 'a'.repeat(64)};
          card.shop_snapshots = [snap];
          const root = el('div'); main.append(root);
          let redraws = 0;
          const view = {root, token: routeToken, profile: state.profile.id, busy: false, stale: false,
            data: {...empty, queue_revision: 'q1', to_buy: [card]}, expanded: new Set(['long_term']),
            shop: 'mtgmate', queueOrder: 'name', redraw: () => {redraws += 1;}};
          const button = (ctx, text) => ctx.sheet.foot.querySelectorAll('button').find(item => item.textContent === text);
          const tick = async () => {for (let n = 0; n < 8; n++) await null;};
          const change = {row: 1, name: 'Alpha', old: {listed_aud: '0.50', listed_at: 'Old shop', in_stock: 'no', checked: '2026-11-01'},
            new: {listed_aud: '3.00', listed_at: 'MTGMate', in_stock: 'yes', checked: '2026-11-11'}};
        """ + scenario)

    def test_four_field_review_requires_confirmation_then_refreshes_without_losing_view_state(self):
        self.review_js("""
          const writes = [], reads = [], messages = [], queue = view.data.to_buy;
          toast = words => messages.push(words);
          apiWrite = async (path, body) => {writes.push([path, body]);
            return body.action.endsWith('_preview') ? {preview: 'p1', changed: 1, changes: [change]}
              : {saved: true, revision: 'q2', changes: [change]};};
          api = async path => {reads.push(path); return {...empty, queue_revision: 'q2', to_buy: [{...card, ...change.new}]};};
          const ctx = shopPriceReview(view, card, snap);
          same(writes, []);
          button(ctx, 'Preview').click(); await tick();
          same(writes, [['/api/shopping/queue', {action: 'reference_preview', expect: 'q1',
            requests: [{row: 1, shop: 'mtgmate', receipt: 'a'.repeat(64)}]}]]);
          for (const text of ['Old shop', 'MTGMate', '0.50', '3.00', '2026-11-01', '2026-11-11']) assert(ctx.review.textContent.includes(text));
          assert.equal(card.listed_aud, '0.50'); same(reads, []);
          button(ctx, 'Save reference').click(); await tick();
          same(writes[1], ['/api/shopping/queue', {action: 'reference_apply', preview: 'p1'}]);
          same(reads, ['/api/shopping']); assert.equal(redraws, 1); assert.equal(ctx.sheet.closed, true);
          assert.equal(view.data.to_buy, queue); assert.equal(view.data.queue_revision, 'q2');
          assert.equal(view.data.to_buy[0].notes, 'Keep the note'); assert.equal(view.data.to_buy[0].quantity, 3);
          assert(view.expanded.has('long_term')); assert.equal(view.shop, 'mtgmate'); assert.equal(view.queueOrder, 'name');
          same(messages, ['Reference saved.']);
        """)

    def test_conflict_or_unknown_save_removes_retry_and_never_refreshes_automatically(self):
        self.review_js("""
          let reads = 0; api = async () => {reads += 1;};
          for (const status of [409, 500]) {
            view.stale = false; const writes = [];
            apiWrite = async (path, body) => {writes.push(body); if (body.action.endsWith('_apply')) throw new ApiError(status, 'Changed');
              return {preview: 'p1', changed: 1, changes: [change]};};
            const ctx = shopPriceReview(view, card, snap);
            button(ctx, 'Preview').click(); await tick(); const oldSave = button(ctx, 'Save reference');
            oldSave.click(); await tick(); oldSave.click(); await tick();
            assert.equal(writes.length, 2); assert.equal(button(ctx, 'Save reference'), undefined);
            assert.equal(view.stale, status === 409); assert.equal(ctx.unknown, status === 500);
            assert(ctx.message.textContent.includes(status === 500 ? "couldn't be confirmed" : 'Nothing saved'));
            assert.equal(card.listed_aud, '0.50'); ctx.sheet.close();
          }
          assert.equal(reads, 0);
        """)

    def test_wrong_person_stale_queue_detached_or_nested_controls_cannot_write(self):
        self.review_js("""
          const writes = []; apiWrite = async (path, body) => {writes.push(body); return {preview: 'p1', changed: 1, changes: [change]};};
          const ctx = shopPriceReview(view, card, snap), preview = button(ctx, 'Preview');
          const nested = openSheet({title: 'Another sheet'}); preview.click(); await tick(); same(writes, []); nested.close();
          state.profile = state.profiles[0]; preview.click(); await tick(); same(writes, []); state.profile = state.profiles[1];
          view.data.queue_revision = 'newer'; preview.click(); await tick(); same(writes, []); view.data.queue_revision = 'q1';
          preview.remove(); preview.click(); await tick(); same(writes, []);
          ctx.sheet.close(); view.stale = true;
          assert.equal(shopReferenceButton(card, snap, view), null);
          view.stale = false;
          assert.equal(shopReferenceButton(card, {...snap, carried: true}, view), null);
          assert.equal(shopReferenceButton(card, {...snap, reference_receipt: null}, view), null);
          state.may = {...state.may, admin: false}; assert.equal(shopReferenceButton(card, snap, view), null);
        """)

    def test_late_success_stays_with_original_page(self):
        self.review_js("""
          let finish; const writes = []; apiWrite = (path, body) => {writes.push(body); return new Promise(resolve => {finish = resolve;});};
          const ctx = shopPriceReview(view, card, snap); button(ctx, 'Preview').click();
          routeToken += 1; root.remove(); finish({preview: 'p1', changed: 1, changes: [change]}); await tick();
          assert.equal(ctx.preview, null); assert.equal(card.listed_aud, '0.50'); assert.equal(redraws, 0);
          assert.equal(writes.length, 1);
        """)
