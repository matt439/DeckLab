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
          const stepper = ctx => ctx.feedback.indicators.querySelector('.col-scan-copy-stepper');
          const confirmFoilEdition = async ctx => {
            api = async () => ({name:cardName, printings:[{...printed,finishes:['nonfoil','foil']}]});
            ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
            matchingButton(ctx.result.querySelector('.col-scan-printing-strip'),'C17 222').click();
            button(ctx.result.querySelector('.col-scan-strip-finish'),'Foil').click(); await flush();
          };
          const step = (ctx, label) => {
            const latest = ctx.feedback.indicators.querySelector('.col-scan-latest-toggle');
            if (latest.getAttribute('aria-expanded') === 'false') latest.click();
            const group = stepper(ctx);
            assert(group && !group.hidden, 'The displayed live result must offer its copy controls');
            clickText(group, label);
            if (!latest.hidden && latest.getAttribute('aria-expanded') === 'true') latest.click();
          };
        """
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + VISUAL + BURST + capture + scenario)

    def test_latest_disclosure_keeps_the_selected_copy_until_the_collector_closes_it(self):
        self.run_js("""
          for (const mode of ['intake', 'section']) {
            const ctx = mode === 'intake' ? intake() : audit(mode);
            const device = trackFixture();
            navigator.mediaDevices.getUserMedia = async () => device.stream;
            let reads = 0, settle;
            apiWrite = async path => {
              assert.equal(path, scanPath);
              return ++reads === 2 ? new Promise(done => { settle = done; }) : exact;
            };
            await start(ctx); await showCopy();
            const {indicators} = ctx.feedback;
            const latest = indicators.querySelector('.col-scan-latest-toggle');
            const stateLabel = latest.querySelector('.col-scan-latest-state');
            assert.equal(latest.querySelector('.col-scan-latest-name').textContent, cardName);
            assert.match(latest.querySelector('.col-scan-latest-detail').textContent, /C17 222.*Non-foil/);
            assert.match(stateLabel.textContent, mode === 'section' ? /Counted #1/ : /Staged #1/);
            assert.equal(latest.getAttribute('aria-expanded'), 'false');
            await showCopy(); assert.equal(reads, 2);
            latest.click();
            assert.equal(latest.getAttribute('aria-expanded'), 'true');
            assert(indicators.classList.contains('col-scan-show-corrections'));
            const plus = button(stepper(ctx), '+1');
            plus.focus(); plus.click();
            assert.equal(ctx.pending[0].quantity, 2);
            const photographs = encoded.length;
            await showCopy();
            assert.equal(encoded.length, photographs, 'Opening the corrections pauses image capture');
            settle(exact); await flush();
            assert.match(stateLabel.textContent, /#1/);
            assert.equal(ctx.pending[0].quantity, 3);
            assert.equal(latest.getAttribute('aria-expanded'), 'true');
            assert.equal(document.activeElement, plus);
            plus.click();
            assert.equal(ctx.pending[0].quantity, 4);
            latest.click(); await flush();
            assert.match(stateLabel.textContent, /#2/);
            assert.equal(latest.getAttribute('aria-expanded'), 'false');
            assert(!indicators.classList.contains('col-scan-show-corrections'));
            ctx.sheet.close();
          }
        """)

    def test_intake_can_repeat_the_displayed_copy_and_remove_it_without_rescanning(self):
        self.run_js("""
          const ctx = intake(), requests = [];
          ctx.defaults.condition = 'LP';
          ctx.defaults.finish = 'foil';
          const foil = {...exact, proposals:[{...exact.proposals[0], finish:'foil',
            finishes:['nonfoil','foil'], language:'ja'}]};
          apiWrite = async path => { requests.push(path); return foil; };
          await start(ctx); await showCopy();
          const capture = ctx.lastCapture;
          ctx.defaults.condition = 'NM'; ctx.defaults.language = 'de'; ctx.defaults.finish = 'nonfoil';
          step(ctx, '+1');
          const details = () => ctx.pending.map(p => [p.set,p.collector_number,p.finish,p.condition,p.language,p.quantity]);
          assert.equal(stepper(ctx).querySelector('small').textContent,'#1');
          same(details(), [['c17','222','foil','LP','ja',2]]);
          assert(stepper(ctx).textContent.includes('2 copies'));
          assert.strictEqual(ctx.lastCapture,capture);
          step(ctx,'−1');
          same(details(), [['c17','222','foil','LP','ja',1]]);
          assert.strictEqual(ctx.lastCapture,capture);
          assert(stepper(ctx).textContent.includes('1 copy'));
          step(ctx,'−1'); same(ctx.pending,[]);
          assert(!stepper(ctx) || stepper(ctx).hidden);
          assert(!colScanUndoCapture(ctx,capture)); same(requests,[scanPath]);
        """)

    def test_copy_stepper_respects_the_existing_intake_quantity_limit(self):
        self.run_js("""
          const ctx = intake();
          const existing = addScanCard(ctx, exact.proposals[0]);
          const quantity = pick(ctx,'Copies of ' + cardName);
          quantity.value='997'; quantity.fire('change');
          apiWrite = async () => exact;
          await start(ctx); await showCopy();
          assert.equal(existing.quantity,998);
          step(ctx,'+1'); step(ctx,'+1'); assert.equal(existing.quantity,999);
          step(ctx,'−1'); assert.equal(existing.quantity,998);
          assert(colScanUndoCapture(ctx,ctx.lastCapture)); assert.equal(existing.quantity,997);
        """)

    def test_duplicate_groups_keep_their_own_source_when_a_result_is_reopened(self):
        self.run_js("""
          for (const mode of ['intake','deck','section']) {
            const ctx = mode === 'intake' ? intake() : audit(mode);
            const device = trackFixture();
            navigator.mediaDevices.getUserMedia = async () => device.stream;
            apiWrite = async () => exact;
            await start(ctx); await showCopy();
            step(ctx, '+1'); step(ctx, '+1');
            await showCopy(); step(ctx, '+1');
            const row = ctx.pending[0], groups = () => colScanManualOptions(ctx, row).map(g => [g.origin,g.quantity]);
            same(groups(), [['Live card 1',2],['Live card 2',1]]);
            colScanShowCopies(ctx, 'Live card 1', row);
            assert(stepper(ctx).textContent.includes('3 copies'));
            step(ctx, '−1');
            same(groups(), [['Live card 1',1],['Live card 2',1]]);
            assert(colScanUndoCapture(ctx,ctx.lastCapture));
            same(groups(), [['Live card 1',1],['Live card 2',1]]);
            assert.equal(row.quantity,3); assert.equal(ctx.reviewPhotos?.size || 0,0);
            ctx.sheet.close();
          }
        """)

    def test_deck_explicit_duplicates_keep_printing_evidence_separate_from_numbered_captures(self):
        self.run_js("""
          const ctx = audit('deck');
          const second = {...exact,read:{...exact.read,sets:['C21'],numbers:['263'],foil:true,finish_confirmed:true},
            proposals:[proposal(cardName,'c21','263','name and number',{finish:'foil', finishes:['nonfoil','foil']})]};
          const answers = [exact, nameRead, second];
          apiWrite = async path => path === comparePath ? ranked : answers.shift();
          await start(ctx); await showCopy();
          step(ctx,'+1');
          await showCopy();
          const row = ctx.pending[0], [partial] = ctx.retryCopies.get(row);
          step(ctx,'+1');
          assert(ctx.reviewPhotos.has(partial) && ctx.retryCopies.get(row).length === 1);
          assert.equal(row.printingSuggestions[0].quantity,2);
          await showCopy(); step(ctx,'+1');
          const editions = () => row.printingSuggestions.map(p => [p.set,p.collector_number,p.finish,p.quantity]);
          same(editions(),[['c17','222','nonfoil',2],['c21','263','foil',2]]);
          assert.equal(row.quantity,6);
          assert(colScanUndoCapture(ctx,ctx.lastCapture));
          same(editions(),[['c17','222','nonfoil',2],['c21','263','foil',1]]);
          assert.equal(row.quantity,5);
          assert(ctx.reviewPhotos.has(partial));
          same([...ctx.deckCaptures.get(row).keys()],['Live card 1','Live card 2']);
        """)

    def test_storage_stepper_tracks_the_displayed_result_while_the_next_capture_is_unresolved(self):
        self.run_js("""
          const ctx = audit('section'), requests=[];
          let release;
          apiWrite = async path => {
            requests.push(path);
            return requests.length === 1 ? exact : new Promise(resolve => {release=resolve;});
          };
          await start(ctx); await showCopy();
          const oldPlus = button(stepper(ctx),'+1');
          await showCopy();
          assert(ctx.busy && ctx.lastCapture.source === 'Live card 2');
          step(ctx,'+1'); step(ctx,'−1'); step(ctx,'+1');
          same(ctx.pending.map(row => [row.set,row.collector_number,row.finish,row.quantity]), [['c17','222','nonfoil',2]]);
          release(GHALTA); await flush();
          assert.equal(ctx.unsure[0].source,'Live card 2');
          assert(!stepper(ctx) || stepper(ctx).hidden);
          oldPlus.click();
          assert.equal(ctx.cameraReview.entry,ctx.unsure[0]);
          foot(ctx,'camera').click();
          assert(colScanUndoCapture(ctx,ctx.lastCapture));
          same(counts(ctx),[[cardName,2]]); same(ctx.unsure,[]);
          same(requests,[scanPath,scanPath]);
        """)

    def test_finish_correction_moves_only_the_numbered_copy_and_rebinds_its_stepper(self):
        for mode in ("deck", "section"):
            with self.subTest(mode=mode):
                self.run_js(f"const mode = '{mode}';" + """
                  const ctx = audit(mode);
                  if (mode === 'section') ctx.stackFinish.value = 'nonfoil';
                  const result = {...exact, proposals:[{...exact.proposals[0], finishes:['nonfoil','foil']}]};
                  if (mode === 'deck') {
                    result.read = {...exact.read, foil:true, finish_confirmed:true};
                    result.proposals[0].finish = 'foil';
                  }
                  apiWrite = async () => result;
                  await start(ctx); await showCopy();
                  step(ctx,'+1');
                  const earlierMinus = button(stepper(ctx),'−1');
                  ctx.feedback.indicators.querySelector('.col-scan-finish').click(); await flush();
                  const corrected = mode === 'deck' ? 'nonfoil' : 'foil';
                  const original = mode === 'deck' ? 'foil' : 'nonfoil';
                  const grouped = () => (mode === 'deck' ? ctx.pending[0].printingSuggestions : ctx.pending)
                    .map(p=>[p.finish,p.quantity]).sort();
                  const oneEach = [[original,1],[corrected,1]].sort();
                  earlierMinus.click(); same(grouped(),oneEach);
                  assert(stepper(ctx).textContent.includes('1 copy'));
                  step(ctx,'+1'); same(grouped(),[[original,1],[corrected,2]].sort());
                  step(ctx,'−1'); same(grouped(),oneEach);
                  step(ctx,'−1'); same(grouped(),[[original,1]]);
                  assert(!ctx.lastCapture);
                """)

    def test_correcting_the_manual_duplicates_finish_in_review_leaves_the_camera_copy_removable(self):
        for mode in ("deck", "section"):
            with self.subTest(mode=mode):
                self.run_js(f"const mode = '{mode}';" + """
                  const ctx = audit(mode);
                  apiWrite = async () => ({...exact, read:{...exact.read,foil:true,finish_confirmed:true},
                    proposals:[{...exact.proposals[0],finish:'foil',finishes:['nonfoil','foil']}]});
                  await start(ctx); await showCopy(); step(ctx,'+1');
                  const row = ctx.pending[0], original = ctx.lastCapture;
                  ctx.trayButton.click(); await flush();
                  ctx.list.querySelector('[data-scan-editor="copy-finish"]').click();
                  const select = pick(ctx,'Which copy of ' + cardName + '?');
                  const duplicate = [...select.querySelectorAll('option')].find(o => o.textContent === 'Duplicate of Live card 1 · C17 222 · Foil');
                  assert(duplicate); select.value=duplicate.value; select.fire('change');
                  button(ctx.list.querySelector('fieldset'),'Non-foil').click();
                  foot(ctx,'camera').click(); await flush();
                  assert(stepper(ctx).textContent.includes('1 copy'));
                  assert.strictEqual(ctx.lastCapture,original);
                  step(ctx,'−1');
                  same(counts(ctx),[[cardName,1]]);
                  const corrected = mode === 'deck' ? ctx.pending[0].printingSuggestions : ctx.pending;
                  same(corrected.map(p=>[p.set,p.collector_number,p.finish,p.quantity]),[['c17','222','nonfoil',1]]);
                  const captures = mode === 'deck' ? ctx.deckCaptures : ctx.printingCaptures;
                  assert(!captures.get(row)?.has(original.source) && !captures.get(ctx.pending[0])?.has(original.source));
                  assert(!colScanUndoCapture(ctx,original));
                """)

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
          const foil = {...exact,read:{...exact.read,foil:true,finish_confirmed:true},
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
          const nonfoil = {...exact,read:{...exact.read,nonfoil:true,finish_confirmed:true},
            proposals:[{...exact.proposals[0],finish:'nonfoil',finishes:['nonfoil','foil','etched']}]};
          apiWrite = async path => {reads.push(path); return nonfoil;};
          await shoot(ctx); await shoot(ctx);
          const select = ctx.feedback.indicators.querySelector('.col-scan-finish');
          assert(select && select.tag === 'select',ctx.feedback.indicators.textContent);
          assert(select.getAttribute('aria-label').includes('Photo 2'));
          select.value='etched'; select.fire('change');
          let result;
          ctx.audit.finish = cards => { result=cards; };
          reviewScan(ctx);
          assert.equal(result.length,1); assert.equal(result[0].quantity,2);
          same(result[0].printingSuggestions.map(p=>[p.finish,p.quantity]).sort(),[['etched',1],['nonfoil',1]]);
          same(reads,[scanPath,scanPath]);
          ctx.sheet.close();
        """)

    def test_correcting_the_name_after_a_finish_edit_replaces_only_that_copy(self):
        self.run_js("""
          const ctx = audit('deck');
          apiWrite = async () => ({...exact, read:{...exact.read,foil:true,finish_confirmed:true},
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
          await confirmFoilEdition(ctx);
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
          assert.equal(ctx.cameraReview.entry,ctx.unsure[0]);
          button(ctx.cameraReview.panel,'Retry saved photo').click(); await flush();
          foot(ctx,'camera').click(); await flush();
          assert(signal.aborted && !ctx.busy && ctx.live.active);
          ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          button(ctx.cameraReview.panel,'Retry saved photo').click(); await flush();
          release(exact); await flush();
          assert.equal(captures.length,3); assert(captures.every(photo=>photo===captures[0]));
          same(counts(ctx),[[cardName,1]]); same(ctx.unsure,[]);
          assert(!ctx.cameraReview && ctx.lastCapture === capture);
          assert(colScanUndoCapture(ctx,capture)); same(counts(ctx),[]);
        """)

    def test_saved_photo_retry_prompts_for_its_remaining_finish_in_the_camera(self):
        self.run_js("""
          const ctx = audit('section'), photos = [];
          apiWrite = async (path, body) => {
            assert.equal(path, scanPath);
            photos.push(body.photo);
            if (photos.length === 1) throw Error('Disconnected');
            return {...exact, proposals:[{...exact.proposals[0], finishes:['nonfoil','foil'], finish:''}]};
          };
          await start(ctx); await showCopy();
          const capture = ctx.lastCapture, previous = ctx.cameraReview.entry;
          assert(previous.readFailed);
          button(ctx.cameraReview.panel, 'Retry saved photo').click(); await flush();
          const next = ctx.cameraReview.entry;
          assert(next.needsFinish && !next.readFailed && next.source === previous.source);
          assert.strictEqual(next, ctx.unsure[0]);
          same(photos, [photos[0], photos[0]]);
          same(counts(ctx), []);
          button(ctx.cameraReview.panel, 'Foil').click(); await flush();
          same(ctx.pending.map(c => [c.name,c.finish,c.quantity]), [[cardName,'foil',1]]);
          assert(!ctx.cameraReview && ctx.live.active && ctx.lastCapture === capture);
          assert(colScanUndoCapture(ctx, capture)); same(counts(ctx), []);
        """)

    def test_discard_during_a_saved_photo_retry_ignores_its_late_result(self):
        self.run_js("""
          const ctx = audit('section');
          let requests = 0, release, signal;
          apiWrite = async (path, body, method, options) => {
            assert.equal(path, scanPath);
            if (++requests === 1) return exact;
            if (requests === 2) throw Error('Disconnected');
            signal = options.signal;
            return new Promise(resolve => { release = resolve; });
          };
          await start(ctx); await showCopy(); await showCopy();
          const entry = ctx.cameraReview.entry;
          assert(entry.readFailed && ctx.reviewPhotos.has(entry));
          button(ctx.cameraReview.panel, 'Retry saved photo').click(); await flush();
          assert(ctx.busy && !signal.aborted);
          foot(ctx, 'discard-scan').click(); await flush();
          assert(signal.aborted && !ctx.busy && ctx.live.active && !ctx.cameraReview);
          assert(!ctx.reviewPhotos.has(entry));
          release(exact); await flush();
          same(counts(ctx), [[cardName, 1]]);
          same(ctx.unsure, []);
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
          api = async () => ({name:GHALTA.proposals[0].name,printings:GHALTA.proposals.map(p=>({...p,finishes:['nonfoil']}))});
          await start(ctx); await showCopy(); await showCopy();
          const handle = ctx.lastCapture;
          assert.equal(ctx.cameraReview.entry,ctx.unsure[0]);
          button(ctx.result,'Ghalta, Primal Hunger').click(); await flush();
          matchingButton(ctx.result.querySelector('.col-scan-printing-strip'),'RIX 130').click(); await flush();
          same(counts(ctx), [[cardName, 1], ['Ghalta, Primal Hunger', 1]]);
          assert(!ctx.cameraReview && ctx.live.active);
          step(ctx, '+1');
          same(counts(ctx), [[cardName, 1], ['Ghalta, Primal Hunger', 2]]);
          step(ctx, '−1');
          assert(colScanUndoCapture(ctx, handle));
          same(counts(ctx), [[cardName, 1]]);
          same(ctx.unsure, []);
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

    def test_undo_of_a_deferred_capture_also_clears_its_mandatory_audit_check(self):
        self.run_js("""
          const ctx = audit('section');
          const answers = [exact, GHALTA];
          apiWrite = async () => answers.shift();
          await start(ctx); await showCopy(); await showCopy();
          const handle = ctx.lastCapture;
          assert.equal(ctx.cameraReview.entry,ctx.unsure[0]);
          const deferred = ctx.cameraReview.entry;
          foot(ctx,'camera').click(); await flush();
          assert.strictEqual(ctx.unsure[0],deferred);
          assert(ctx.reviewPhotos.get(deferred).photo);
          assert(colScanUndoCapture(ctx, handle));
          assert(!ctx.reviewPhotos.has(deferred));
          same(counts(ctx), [[cardName, 1]]);
          same(ctx.unsure, []);
        """)

    def test_discard_a_noncard_from_live_review_keeps_earlier_counts_and_photos(self):
        for mode in ("intake", "deck", "section"):
            with self.subTest(mode=mode):
                self.run_js(f"const mode = '{mode}';" + """
                  const ctx = mode === 'intake' ? intake() : audit(mode);
                  const noMatch = {ok:true, space:'home', read:null, proposals:[],
                    message:'No card name or set code could be read.'};
                  const answers = [exact, noMatch, noMatch, exact];
                  apiWrite = async path => { assert.equal(path, scanPath); return answers.shift(); };
                  await start(ctx); await showCopy(); await showCopy();
                  const [earlier] = ctx.unsure;
                  const earlierPhoto = ctx.reviewPhotos.get(earlier);
                  assert(earlierPhoto?.photo);
                  foot(ctx, 'camera').click(); await flush();
                  await showCopy();
                  const [previous, unwanted] = ctx.unsure;
                  assert.strictEqual(previous, earlier);
                  assert.strictEqual(ctx.cameraReview.entry, unwanted);
                  assert(ctx.reviewPhotos.get(unwanted)?.photo);
                  const handle = ctx.lastCapture;
                  const discard = foot(ctx, 'discard-scan');
                  assert.equal(discard.textContent, 'Discard scan');
                  discard.click(); await flush();
                  assert(!ctx.cameraReview && ctx.live.active);
                  assert.equal(colScanUndoCapture(ctx, handle), false);
                  same(counts(ctx), [[cardName, 1]]);
                  same(ctx.unsure, [earlier]);
                  assert.strictEqual(ctx.reviewPhotos.get(earlier), earlierPhoto);
                  assert(!ctx.reviewPhotos.has(unwanted));
                  if (!ctx.nameOnly) same([...ctx.firstLiveChecks], [['Live card 1', 'automatic'], ['Live card 2', 'printing_check']]);
                  await showCopy();
                  same(counts(ctx), [[cardName, 2]]);
                  same(ctx.unsure, [earlier]);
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

    def test_undo_can_withdraw_a_read_while_the_batch_tray_is_opening(self):
        self.run_js("""
          const ctx = intake();
          let release, signal;
          apiWrite = async (path, data, method, options) => {
            assert.equal(path, scanPath);
            signal = options.signal;
            return new Promise(resolve => { release = resolve; });
          };
          await start(ctx); await showCopy();
          ctx.trayButton.click(); await flush();
          assert(ctx.cameraReview && !ctx.cameraReview.panel && !signal.aborted);
          ctx.captureUndo.click(); await flush();
          assert(signal.aborted && !ctx.lastCapture);
          release(exact); await flush();
          assert(ctx.cameraReview?.batchPanel);
          same(counts(ctx), []);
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
          await confirmFoilEdition(ctx);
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
          remove('Hand count · Printing unrecorded');
          assert.equal(ctx.lastCapture.source,'Live card 2'); assert.equal(row.printingSuggestions.length,2);
          remove('Live card 2 · C17 222 · Foil');
          assert.equal(ctx.lastCapture,null); assert.equal(row.quantity,1);
          same(row.printingSuggestions,[{set:'c17',collector_number:'222',finish:'nonfoil',quantity:1}]);
        """)
