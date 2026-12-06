"""Undo one physical presentation through its count, printing checks and later corrections."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui
from decklab.tests.test_collection_scan_visual_ui import VISUAL
from decklab.tests.test_scan_burst_ui import BURST


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class CaptureUndoTests(unittest.TestCase):
    def run_js(self, scenario):
        capture = """
          const showCopy = async () => { await frames(mat, 6); await frames(card, 12); };
          const counts = ctx => ctx.pending.map(row => [row.name, row.quantity]);
        """
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + VISUAL + BURST + capture + scenario)

    def test_one_duplicate_can_be_undone_once_and_the_camera_remains_armed_for_the_next_copy(self):
        for mode in ("intake", "section"):
            with self.subTest(mode=mode):
                self.run_js(f"const mode = '{mode}';" + """
                  const ctx = mode === 'intake' ? intake() : audit(mode);
                  const requests = [];
                  apiWrite = async path => { requests.push(path); return exact; };
                  await start(ctx); await showCopy();
                  const first = ctx.lastCapture;
                  await showCopy();
                  const second = ctx.lastCapture;
                  assert(first && second && first !== second);
                  same(counts(ctx), [[cardName, 2]]);
                  assert.equal(colScanUndoCapture(ctx, first), false);
                  assert.equal(colScanUndoCapture(ctx, second), true);
                  assert.equal(colScanUndoCapture(ctx, second), false);
                  await frames(card, 15);
                  assert(ctx.live.active);
                  same(counts(ctx), [[cardName, 1]]);
                  await showCopy();
                  same(counts(ctx), [[cardName, 2]]);
                  same(requests, [scanPath, scanPath, scanPath]);
                """)

    def test_undo_optional_deck_retry_releases_only_that_copy_and_keeps_confirmed_printing(self):
        self.run_js("""
          const ctx = audit('deck');
          const answers = [exact, nameRead, nameRead];
          apiWrite = async path => path === comparePath ? ranked : answers.shift();
          await start(ctx); await showCopy(); await showCopy(); await showCopy();
          const row = ctx.pending[0];
          const [earlier, latest] = ctx.retryCopies.get(row);
          assert.equal(earlier.source, 'Live card 2');
          assert.equal(latest.source, 'Live card 3');
          assert(ctx.reviewPhotos.has(earlier) && ctx.reviewPhotos.has(latest));
          const handle = ctx.lastCapture;
          assert(colScanUndoCapture(ctx, handle));
          same(counts(ctx), [[cardName, 2]]);
          same(row.printingSuggestions, [{set:'c17',collector_number:'222',finish:'nonfoil',quantity:1}]);
          assert(ctx.reviewPhotos.has(earlier));
          assert(!ctx.reviewPhotos.has(latest));
          assert.deepEqual(ctx.retryCopies.get(row), [earlier]);
        """)

    def test_undo_sees_the_confirmed_edition_of_a_previously_partial_deck_copy(self):
        self.run_js("""
          const ctx = audit('deck');
          const answers = [exact, nameRead];
          apiWrite = async path => path === comparePath ? ranked : answers.shift();
          await start(ctx); await showCopy(); await showCopy();
          const handle = ctx.lastCapture;
          ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          pickPrinting = async () => ({set:'c17',number:'222',finish:'foil'});
          button(ctx.cameraReview.panel, 'Choose printing').click(); await flush();
          const row = ctx.pending[0];
          assert.equal(row.printingSuggestions.length, 2);
          assert(colScanUndoCapture(ctx, handle));
          same(counts(ctx), [[cardName, 1]]);
          same(row.printingSuggestions, [{set:'c17',collector_number:'222',finish:'nonfoil',quantity:1}]);
        """)

    def test_undo_follows_a_name_correction_without_removing_the_other_copy_of_the_original(self):
        self.run_js("""
          const ctx = audit('deck');
          const answers = [exact, nameRead];
          apiWrite = async path => path === comparePath ? ranked : answers.shift();
          await start(ctx); await showCopy(); await showCopy();
          const handle = ctx.lastCapture;
          ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          button(ctx.cameraReview.panel, 'Correct this scan').click(); await flush();
          api = async () => ({name:'Mountain',printings:[{set:'abc',collector_number:'13',finishes:['nonfoil']}]});
          ctx.name.value = 'Mountain'; await findScanName(ctx);
          ctx.result.querySelector('.col-scan-pick').click(); await flush();
          same(counts(ctx), [[cardName, 1], ['Mountain', 1]]);
          assert(colScanUndoCapture(ctx, handle));
          same(counts(ctx), [[cardName, 1]]);
          same(ctx.pending[0].printingSuggestions, [{set:'c17',collector_number:'222',finish:'nonfoil',quantity:1}]);
        """)

    def test_undo_removes_a_manually_resolved_wrong_section_copy_from_its_new_group(self):
        self.run_js("""
          const ctx = audit('section');
          const answers = [exact, GHALTA];
          apiWrite = async path => path === comparePath ? ranked : answers.shift();
          await start(ctx); await showCopy(); await showCopy();
          const handle = ctx.lastCapture;
          ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          matchingButton(ctx.cameraReview.panel, 'RIX 130').click(); await flush();
          same(counts(ctx), [[cardName, 1], ['Ghalta, Primal Hunger', 1]]);
          assert(colScanUndoCapture(ctx, handle));
          same(counts(ctx), [[cardName, 1]]);
          same(ctx.unsure, []);
          assert.equal(ctx.skipped, 0);
        """)

    def test_manual_decrement_invalidates_the_capture_handle_before_a_second_subtraction(self):
        self.run_js("""
          const ctx = audit('section');
          apiWrite = async () => exact;
          await start(ctx); await showCopy(); await showCopy();
          const handle = ctx.lastCapture;
          clickText(ctx.live.element, 'Stop camera'); await flush();
          const copies = ctx.list.querySelector('input[type="number"]');
          copies.value = '1'; copies.fire('change');
          same(counts(ctx), [[cardName, 1]]);
          assert.equal(colScanUndoCapture(ctx, handle), false);
          same(counts(ctx), [[cardName, 1]]);
        """)

    def test_undo_of_a_skipped_capture_also_clears_its_mandatory_audit_check(self):
        self.run_js("""
          const ctx = audit('section');
          const answers = [exact, GHALTA];
          apiWrite = async () => answers.shift();
          await start(ctx); await showCopy(); await showCopy();
          const handle = ctx.lastCapture;
          ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          button(ctx.cameraReview.panel, 'Skip this photo').click(); await flush();
          assert.equal(ctx.skipped, 1);
          const skipped = ctx.skippedEntries[0];
          assert(ctx.reviewPhotos.get(skipped).photo);
          assert(colScanUndoCapture(ctx, handle));
          assert(!ctx.reviewPhotos.has(skipped));
          same(counts(ctx), [[cardName, 1]]);
          assert.equal(ctx.skipped, 0);
          same(ctx.skippedEntries, []);
          same(ctx.unsure, []);
        """)

    def test_excluded_capture_cannot_be_removed_a_second_time(self):
        self.run_js("""
          const ctx = audit('section');
          const answers = [exact, GHALTA];
          apiWrite = async () => answers.shift();
          await start(ctx); await showCopy(); await showCopy();
          const handle = ctx.lastCapture;
          ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          button(ctx.cameraReview.panel, 'Exclude from this section').click(); await flush();
          assert.equal(colScanUndoCapture(ctx, handle), false);
          same(counts(ctx), [[cardName, 1]]);
          same(ctx.unsure, []);
          assert.equal(ctx.skipped, 0);
        """)

    def test_undoing_the_newest_capture_preserves_an_earlier_in_flight_result(self):
        self.run_js("""
          const ctx = audit('section');
          let releaseEarlier, earlierSignal, calls = 0;
          apiWrite = async (path, data, method, options) => {
            assert.equal(path, scanPath); calls++;
            earlierSignal = options.signal;
            return new Promise(resolve => { releaseEarlier = resolve; });
          };
          await start(ctx); await showCopy(); await showCopy();
          assert.equal(calls, 1);
          assert(colScanUndoCapture(ctx, ctx.lastCapture));
          assert(!earlierSignal.aborted);
          releaseEarlier(exact); await flush(); await frames(mat, 5);
          assert.equal(calls, 1);
          same(counts(ctx), [[cardName, 1]]);
          same(ctx.unsure, []);
        """)
