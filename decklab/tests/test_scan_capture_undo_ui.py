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

    def test_correct_the_displayed_foil_while_the_next_copy_is_still_reading(self):
        self.run_js("""
          const ctx = audit('section'), seen = [];
          const foil = {...exact,read:{...exact.read,foil:true},
            proposals:[{...exact.proposals[0],finish:'foil',finishes:['nonfoil','foil']}]};
          let finishSecond;
          apiWrite = async (path,body) => {
            assert.equal(path,scanPath); seen.push(body);
            if (seen.length === 1) return foil;
            return new Promise(resolve => {finishSecond=resolve;});
          };
          await start(ctx); await showCopy();
          const action = ctx.feedback.indicators.querySelector('.col-scan-finish');
          assert(action.textContent.includes('Mark non-foil'));
          await showCopy(); assert(ctx.busy && ctx.lastCapture.source === 'Live card 2');
          assert.equal(ctx.finishCapture.source,'Live card 1');
          assert.strictEqual(ctx.feedback.indicators.querySelector('.col-scan-finish'),action);
          action.click(); action.click();
          same(ctx.pending.map(row=>[row.finish,row.quantity]),[['nonfoil',1]]);
          assert(ctx.busy && ctx.live.active);
          finishSecond(foil); await flush();
          assert.equal(ctx.finishCapture.source,'Live card 2');
          same(ctx.pending.map(row=>[row.finish,row.quantity]).sort(),[['foil',1],['nonfoil',1]]);
          action.click();
          assert(colScanUndoCapture(ctx,ctx.lastCapture));
          same(ctx.pending.map(row=>[row.finish,row.quantity]),[['nonfoil',1]]);
          assert.equal(seen.length,2);
          ctx.sheet.close();
        """)

    def test_correcting_a_deck_photo_preserves_the_count_and_supplies_the_chosen_printing(self):
        self.run_js("""
          const ctx = audit('deck'), reads = [];
          const foil = {...exact,read:{...exact.read,foil:true},
            proposals:[{...exact.proposals[0],finish:'foil',finishes:['nonfoil','foil','etched']}]};
          apiWrite = async path => {reads.push(path); return foil;};
          await shoot(ctx); await shoot(ctx);
          const select = ctx.feedback.indicators.querySelector('.col-scan-finish');
          assert(select && select.tag === 'select',ctx.feedback.indicators.textContent);
          assert(select.getAttribute('aria-label').includes('Photo 2'));
          select.value='etched'; select.fire('change');
          let result;
          ctx.audit.finish = cards => { result=cards; };
          reviewScan(ctx);
          assert.equal(result.length,1); assert.equal(result[0].quantity,2);
          same(result[0].printingSuggestions.map(p=>[p.finish,p.quantity]).sort(),[['etched',1],['foil',1]]);
          same(reads,[scanPath,scanPath]);
          ctx.sheet.close();
        """)

    def test_correcting_the_name_after_a_finish_edit_replaces_only_that_copy(self):
        self.run_js("""
          const ctx = audit('deck');
          apiWrite = async () => ({...exact, read:{...exact.read,foil:true},
            proposals:[{...exact.proposals[0],finish:'foil',finishes:['nonfoil','foil']}]});
          await shoot(ctx); await shoot(ctx);
          ctx.feedback.indicators.querySelector('.col-scan-finish').click();
          button(ctx.result,'Correct this scan').click();
          api = async () => ({name:'Mountain',printings:[{set:'abc',collector_number:'13',finishes:['nonfoil']}]});
          ctx.name.value='Mountain'; await findScanName(ctx); ctx.result.querySelector('.col-scan-pick').click();
          same(counts(ctx),[[cardName,1],['Mountain',1]]);
          same(ctx.pending[0].printingSuggestions,[{set:'c17',collector_number:'222',finish:'foil',quantity:1}]);
          ctx.sheet.close();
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

    def test_retrying_a_failed_live_photo_preserves_undo_and_ignores_an_abandoned_reply(self):
        self.run_js("""
          const ctx = audit('section'), captures = [];
          let release, signal;
          apiWrite = async (path,body,_method,options) => {
            assert.equal(path,scanPath);
            captures.push(body.photo);
            if (captures.length === 1) throw Error('Disconnected');
            if (captures.length === 2) {
              signal = options.signal;
              return new Promise(resolve => { release=resolve; });
            }
            return exact;
          };
          await start(ctx); await showCopy();
          const capture = ctx.lastCapture;
          async function retry() {
            ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
            button(ctx.cameraReview.panel,'Retry saved photo').click(); await flush();
          }
          await retry();
          foot(ctx,'camera').click(); await flush();
          assert(signal.aborted && !ctx.busy && ctx.live.active);
          await retry(); release(exact); await flush();
          assert.equal(captures.length,3); assert(captures.every(photo=>photo===captures[0]));
          same(counts(ctx),[[cardName,1]]); same(ctx.unsure,[]);
          assert(!ctx.cameraReview && ctx.lastCapture === capture);
          assert(colScanUndoCapture(ctx,capture)); same(counts(ctx),[]);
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

    def test_remove_an_earlier_deck_capture_preserves_the_other_checks_and_camera_undo(self):
        self.run_js("""
          const ctx = audit('deck'), answers = [exact, nameRead, nameRead];
          apiWrite = async path => path === comparePath ? ranked : answers.shift();
          await start(ctx); await showCopy(); await showCopy(); await showCopy();
          clickText(ctx.live.element, 'Stop camera'); await flush();
          const row = ctx.pending[0], [firstPartial, lastPartial] = ctx.retryCopies.get(row);
          const latest = ctx.lastCapture;
          button(ctx.list, 'Remove one copy').click();
          const picker = ctx.list.querySelector('[aria-label="Copy of ' + cardName + ' to remove"]');
          assert(button(ctx.list, 'Remove selected copy').disabled);
          assert(picker.textContent.includes('Live card 1 · C17 222 · Non-foil'));
          assert(picker.textContent.includes('Live card 2 · 222'));
          picker.value = '2'; picker.fire('change');
          assert(picker.parentNode.contains(ctx.reviewPhotos.get(lastPartial).preview));
          picker.value = '1'; picker.fire('change');
          assert(!picker.parentNode.contains(ctx.reviewPhotos.get(lastPartial).preview));
          assert(picker.parentNode.contains(ctx.reviewPhotos.get(firstPartial).preview));
          button(ctx.list, 'Remove selected copy').click();
          assert.equal(row.quantity, 2); assert.equal(ctx.lastCapture,latest);
          assert(!ctx.reviewPhotos.has(firstPartial)); assert(ctx.reviewPhotos.has(lastPartial));
          same(ctx.retryCopies.get(row).map(e=>e.source), ['Live card 3']);
          assert(colScanUndoCapture(ctx,latest));
          same(row.printingSuggestions,[{set:'c17',collector_number:'222',finish:'nonfoil',quantity:1}]);
          assert.equal(row.quantity,1); assert.equal(ctx.reviewPhotos.size,0);
        """)

    def test_remove_a_corrected_printing_or_hand_entered_copy_independently(self):
        self.run_js("""
          const ctx = audit('deck'), answers = [exact,nameRead];
          apiWrite = async path => path === comparePath ? ranked : answers.shift();
          await start(ctx); await showCopy(); await showCopy();
          ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          pickPrinting = async () => ({set:'c17',number:'222',finish:'foil'});
          button(ctx.cameraReview.panel, 'Choose printing').click(); await flush();
          clickText(ctx.live.element,'Stop camera'); await flush();
          const row = ctx.pending[0], qty = ctx.list.querySelector('input[type="number"]');
          qty.value='3'; qty.fire('change');
          function remove(label) {
            button(ctx.list,'Remove one copy').click();
            const picker = ctx.list.querySelector('[aria-label="Copy of ' + cardName + ' to remove"]');
            const option = [...picker.querySelectorAll('option')].find(o=>o.textContent === label);
            assert(option,label); picker.value=option.value; picker.fire('change');
            button(ctx.list,'Remove selected copy').click();
          }
          remove('Printing unrecorded');
          assert.equal(ctx.lastCapture.source,'Live card 2'); assert.equal(row.printingSuggestions.length,2);
          remove('Live card 2 · C17 222 · Foil');
          assert.equal(ctx.lastCapture,null); assert.equal(row.quantity,1);
          same(row.printingSuggestions,[{set:'c17',collector_number:'222',finish:'nonfoil',quantity:1}]);
        """)
