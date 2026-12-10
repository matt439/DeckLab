"""Withdraw a selected physical presentation even when a later copy owns the latest Undo."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class EarlierCaptureTests(unittest.TestCase):
    def run_js(self, code):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + code)

    def test_withdraw_queued_and_inflight_captures_keeps_latest_and_ignores_late_result(self):
        self.run_js("""
          const ctx = openScanSheet(draw()), actions = ctx.feedback.corrections;
          let calls = 0, first, signal;
          const reviews = [];
          ctx.live.debug.review = (source, action) => reviews.push([source, action]);
          apiWrite = async (_path, _body, _method, options) => {
            if (++calls === 1) { signal = options.signal; return new Promise(done => {first = done;}); }
            return ELVES;
          };
          await start(ctx);
          for (let i = 0; i < 3; i++) { await frames(card, 8); await frames(mat, 6); }
          const last = ctx.lastCapture;
          assert.equal(last.source, 'Live card 3');
          const choose = actions.querySelector('[aria-label="Earlier capture to withdraw"]');
          const withdraw = button(actions, 'Withdraw');
          same(choose.querySelectorAll('option').map(option => option.value),
            ['', 'Live card 1', 'Live card 2']);
          choose.value = 'Live card 2'; choose.fire('change'); withdraw.click();
          assert(!signal.aborted && withdraw.disabled);
          assert.equal(ctx.captures.get('Live card 2').state, 'discarded');
          choose.value = 'Live card 1'; choose.fire('change'); withdraw.click();
          assert(signal.aborted);
          assert.equal(ctx.captures.get('Live card 1').state, 'discarded');
          assert.strictEqual(ctx.lastCapture, last);
          assert.strictEqual(document.activeElement, button(actions, 'Undo #3'));
          first(GHALTA); await flush();
          assert.equal(calls, 2);
          same(ctx.unsure, []);
          same(ctx.pending.map(c => [c.name,c.quantity]), [['Llanowar Elves',1]]);
          assert.equal(ctx.captures.get(last.source).state, 'counted');
          same(reviews, [['Live card 2','undone'], ['Live card 1','undone']]);
          button(actions, 'Undo #3').click();
          same(ctx.pending, []);
          ctx.sheet.close();
        """)

    def test_settling_selected_capture_clears_choice_while_other_reads_remain(self):
        self.run_js("""
          const ctx = openScanSheet(draw()), actions = ctx.feedback.corrections;
          const requests = [];
          apiWrite = () => new Promise(done => {requests.push(done);});
          await start(ctx);
          for (let i = 0; i < 3; i++) { await frames(card, 8); await frames(mat, 6); }
          const choose = actions.querySelector('[aria-label="Earlier capture to withdraw"]');
          const withdraw = button(actions, 'Withdraw');
          choose.value = 'Live card 1'; choose.fire('change');
          requests[0](ELVES); await flush();
          assert.equal(choose.value, '');
          assert(withdraw.disabled);
          withdraw.click();
          assert.equal(ctx.captures.get('Live card 2').state, 'reading');
          requests[1](ELVES); await flush();
          requests[2](ELVES); await flush();
          assert.equal(ctx.pending[0].quantity, 3);
          assert(!actions.contains(choose));
          ctx.sheet.close();
        """)
