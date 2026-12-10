"""An accepted live read can settle while the collector is correcting an earlier capture."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class PinnedCopyTests(unittest.TestCase):
    def test_required_check_waits_for_the_displayed_copy_and_the_next_queued_read_waits_for_review(self):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + """
          const ctx = openScanSheet(draw());
          const copy = async () => { await frames(mat, 6); await frames(card, 12); };
          let reads = 0, settle;
          apiWrite = async () => ++reads === 2 ? new Promise(done => settle = done) : ELVES;
          await start(ctx); await copy(); await copy(); await copy();
          assert.equal(reads, 2);
          const toggle = ctx.feedback.latestToggle;
          assert.equal(toggle.dataset.source, 'Live card 1');
          toggle.click();
          const minus = ctx.copyStepper.minus;
          settle(GHALTA); await flush();
          assert.equal(ctx.unsure[0].source, 'Live card 2');
          assert.equal(toggle.dataset.source, 'Live card 1');
          assert.equal(toggle.getAttribute('aria-expanded'), 'true');
          assert(!ctx.cameraReview && reads === 2);
          minus.click(); await flush();
          assert.equal(ctx.pending.length, 0);
          assert.equal(ctx.cameraReview.entry.source, 'Live card 2');
          assert.equal(reads, 2);
          foot(ctx, 'discard-scan').click(); await flush();
          assert.equal(reads, 3);
          assert.equal(ctx.unsure.length, 0);
          assert.equal(ctx.pending[0].quantity, 1);
          assert.equal(toggle.dataset.source, 'Live card 3');
        """)
