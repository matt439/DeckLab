"""Measure first-pass live storage checks and completed scan-to-import throughput."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui
from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests.test_collection_scan_visual_ui import VISUAL
from decklab.tests.test_scan_burst_ui import BURST


@unittest.skipUnless(scan_ui.NODE, "Node.js is not installed")
class LiveStorageCheckRateTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + VISUAL + BURST + scenario)

    def test_only_settled_live_captures_count_and_the_original_check_survives_retry(self):
        self.run_js("""
          const ctx = audit('section');
          const unclear = {ok:true, space:'home', read:null, proposals:[]};
          let finishSecond, reads = 0;
          apiWrite = async () => ++reads === 1 ? exact : new Promise(resolve => {finishSecond=resolve;});
          await start(ctx); await frames(card, 12);
          const pass = 'First pass · 1 live scan · 0 printing checks (0%) · 0 finish-only prompts';
          assert.equal(colScanFirstPassSummary(ctx),pass);
          button(ctx.feedback.corrections,'+1').click();
          await frames(mat, 6); await frames(card, 12);
          assert(ctx.busy); assert.equal(colScanFirstPassSummary(ctx),pass);
          finishSecond(unclear); await flush();
          const half = 'First pass · 2 live scans · 1 printing check (50%) · 0 finish-only prompts';
          const diag = () => ctx.live.element.querySelector('.col-scan-diag-details')?.querySelector('.col-scan-first-pass');
          button(ctx.cameraReview.panel,'View batch').click(); await flush();
          assert(!ctx.cameraReview.summary.textContent.includes('First pass'),ctx.cameraReview.summary.textContent);
          assert(!diag().hidden && diag().textContent === half, diag().textContent);
          foot(ctx,'camera').click(); await flush();
          clickText(ctx.live.element, 'Stop camera'); await flush();
          assert(ctx.captureHint.hidden && !ctx.captureHint.textContent.includes('First pass'));
          assert(!diag().hidden && diag().textContent === half);
          const held = ctx.unsure[0];
          assert.equal(drawScanResult(ctx,exact,held.source,held),'added');
          assert.equal(ctx.unsure.length,0); assert.equal(ctx.pending[0].quantity,3);
          drawScanResult(ctx,exact,'Photo 1'); drawScanResult(ctx,exact,'Page 1 · Card 2');
          assert.equal(colScanFirstPassSummary(ctx),half);
          assert(colScanUndoCapture(ctx,ctx.lastCapture));
          assert.equal(diag().textContent,pass);
          assert(ctx.captureHint.hidden);
        """)

    def test_interrupted_failed_and_excluded_captures_have_one_outcome_each(self):
        self.run_js("""
          const ctx = audit('section'), camera = colScanCaptureOptions(ctx,'grid');
          camera.accept('Live card 1');
          camera.interrupted(['Live card 1']); camera.interrupted(['Live card 1']);
          camera.accept('Live card 2');
          camera.captureError('Live card 2','No JPEG was encoded.');
          colScanRememberCapture(ctx,'Live card 2');
          assert(colScanUndoCapture(ctx,ctx.lastCapture));
          assert.equal(ctx.unsure.length,1);
          assert.equal(colScanFirstPassSummary(ctx),'First pass · 1 live scan · 1 printing check (100%) · 0 finish-only prompts');
          button(ctx.checks,'Exclude from this section').click();
          assert.equal(ctx.unsure.length,0); assert.equal(colScanFirstPassSummary(ctx),'');
          assert(ctx.captureHint.hidden);
        """)

    def test_still_needing_finish_does_not_count_as_a_printing_check_for_intake_or_storage(self):
        self.run_js("""
          const mixed = {...exact, proposals:[{...exact.proposals[0], finishes:['foil','nonfoil']}]};
          for (const ctx of [intake(), audit('section')]) {
            assert.equal(drawScanResult(ctx, mixed, 'Live card 1'), 'review');
            assert(ctx.unsure[0].needsFinish);
            drawScanResult(ctx, exact, 'Live card 2');
            const words = 'First pass · 2 live scans · 0 printing checks (0%) · 1 finish-only prompt';
            assert.equal(colScanFirstPassSummary(ctx), words);
            assert.equal(ctx.live.element.querySelector('.col-scan-diag-details')?.querySelector('.col-scan-first-pass')?.textContent, words);
            assert(!ctx.captureHint.textContent.includes('First pass'));
            // Selecting a finish cannot turn the original question into an automatic read.
            assert.equal(drawScanResult(ctx, exact, 'Live card 1', ctx.unsure[0]), 'added');
            assert.equal(colScanFirstPassSummary(ctx), words);
          }
          const deck = audit('deck');
          drawScanResult(deck, mixed, 'Live card 1');
          assert.equal(colScanFirstPassSummary(deck), '');
        """)

    def test_first_pass_records_whether_the_finish_prompt_was_enough(self):
        self.run_js("""
          const ordinary = {...exact.proposals[0], finishes:['foil','nonfoil']};
          const stamp = {...ordinary, set:'pc17', collector_number:'222s', finishes:['foil']};
          const family = {...exact, stamp_check:'Check the artwork for a date stamp.', proposals:[ordinary, stamp]};
          for (const choice of ['Non-foil','Foil']) {
            const ctx = intake();
            assert.equal(drawScanResult(ctx, family, 'Live card 1'), 'review');
            const initial = 'First pass · 1 live scan · 0 printing checks (0%) · 0 finish-only prompts · 1 finish choice pending';
            assert.equal(colScanFirstPassSummary(ctx), initial);
            button(ctx.result.querySelector('.col-scan-finish-options'), choice).click();
            const summary = choice === 'Non-foil'
              ? 'First pass · 1 live scan · 0 printing checks (0%) · 1 finish-only prompt'
              : 'First pass · 1 live scan · 1 printing check (100%) · 0 finish-only prompts';
            assert.equal(colScanFirstPassSummary(ctx), summary);
            assert.equal(ctx.live.element.querySelector('.col-scan-diag-details')?.querySelector('.col-scan-first-pass')?.textContent, summary);
            assert(!ctx.captureHint.textContent.includes('First pass'), ctx.captureHint.textContent);
            ctx.sheet.close();
          }
        """)


@unittest.skipUnless(scan_ui.NODE, "Node.js is not installed")
class ScanRateTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, r"""
          const start = Date.UTC(2026, 10, 20, 9);
          let now = start, receipt;
          Date.now = () => now;
          colReload = (_view, words) => { receipt = words; };
          const preview = { token: 't'.repeat(32), format:'collection', rows:[], problems:[],
            adds:{rows:1, cards:4}, dropped_basics:2, sha256:'s1', repeat_imports:[],
            scan_changes:[{...rows[0], before_quantity:0, after_quantity:4, changed_fields:[]}] };
          const applied = {ok:true, added:{cards:4, rows:1}, skipped:1, sha256:'s2'};
          let lastImport;
          const makeImport = openImportSheet;
          openImportSheet = (view, scanned) => (lastImport = makeImport(view, scanned));
        """ + scenario)

    def test_start_survives_review_back_and_stale_preview_retry(self):
        self.run_js(r"""
          let attempts = 0;
          apiWrite = async path => {
            if (path.endsWith('/preview')) return preview;
            assert.equal(path, '/api/collection/import/apply');
            if (++attempts === 1) throw new ApiError(409, 'Repeat imports changed', {repreview_required:true});
            return applied;
          };
          const ctx = openScanSheet(draw());
          // Six copies staged. Only the four the server actually saved count towards the rate.
          for (let i=0;i<6;i++) drawScanResult(ctx, ELVES);
          now += 30000;
          reviewScan(ctx); await flush();
          assert.equal(receipt, undefined);
          assert(lastImport.area.textContent.includes('2 plain basic lands left out'), lastImport.area.textContent);
          lastImport.sheet.foot.querySelector('[data-action="back"]').click();
          now += 30000;
          const reopened = [...colSheets].at(-1);
          reopened.foot.querySelector('[data-action="review"]').click(); await flush();
          await applyImport(lastImport, false);
          assert.equal(receipt, undefined);
          now += 60000;
          button(lastImport.sheet.foot,'Preview again').click(); await flush();
          await applyImport(lastImport, false);
          assert(receipt.includes('Imported 4 cards'), receipt);
          assert(receipt.includes('2 min (120 saved copies/hour)'), receipt);
          assert(receipt.includes('1 row with problems skipped'), receipt);
        """)

    def test_file_import_opens_separately_and_does_not_report_scanner_pace(self):
        self.run_js(r"""
          apiWrite = async path => path.endsWith('/preview') ? preview : applied;
          const view = draw(), ctx = openScanSheet(view);
          drawScanResult(ctx, ELVES);
          reviewScan(ctx); await flush();
          assert.equal(lastImport.sheet.body.querySelector('input[type=file]'), null);
          assert.equal(lastImport.sheet.body.querySelector('.col-import-help'), null);
          lastImport.sheet.dialog.querySelector('.sheet-close').click();
          button(lastImport.sheet.dialog,'Discard batch').click();
          const input = openImportSheet(view).input;
          input.files = [{name:'scan-2026-11-20.csv', size:16,
            arrayBuffer:async () => new TextEncoder().encode('a different source').buffer}];
          input.fire('change'); await flush();
          now += 60000;
          await applyImport(lastImport, false);
          assert(receipt.includes('Imported 4 cards'), receipt);
          assert(!receipt.includes('copies/hour'), receipt);
          assert(!receipt.includes('Scan to import'), receipt);
        """)

    def test_existing_printings_require_confirmation_and_offer_guarded_audit_exit(self):
        self.run_js(r"""
          let applies = 0;
          preview.scan_changes = [{...rows[0], before_quantity:2, after_quantity:6, changed_fields:['condition','notes']}];
          apiWrite = async (path, body) => {
            if (path.endsWith('/preview')) { assert.equal(body.scanned,true); return preview; }
            applies++; assert.equal(body.confirm_existing,true); return applied;
          };
          const capture = openScanSheet(draw());
          drawScanResult(capture, ELVES); reviewScan(capture); await flush();
          const review = lastImport, startingRoute = location.hash;
          assert(review.area.textContent.includes('2 owned → 6 after adding'));
          assert(review.area.textContent.includes('condition, notes'));
          assert(button(review.sheet.foot,'Add 4 copies to collection').disabled);
          await applyImport(review,false); assert.equal(applies,0);
          button(review.sheet.body,'Open audits').click();
          assert.equal(review.sheet.heading.textContent,'Discard this batch?');
          button(review.sheet.dialog,'Keep scanning').click(); assert.equal(location.hash,startingRoute);
          review.confirmExisting.checked=true; review.confirmExisting.fire('change');
          button(review.sheet.foot,'Add 4 copies to collection').click(); await flush();
          assert.equal(applies,1);
          const next = openScanSheet(draw());
          drawScanResult(next, ELVES); reviewScan(next); await flush();
          button(lastImport.sheet.body,'Open audits').click();
          button(lastImport.sheet.dialog,'Discard batch').click();
          assert.equal(location.hash,'#/audit?mode=audit'); assert.equal(applies,1);
        """)

    def test_missing_count_or_clock_reversal_never_claims_a_rate(self):
        self.run_js(r"""
          assert.equal(colScanImportRate(start + 1000, applied), '');
          assert.equal(colScanImportRate(start, applied), '');
          now += 60000;
          for (const added of [undefined, {}, {cards:0}, {cards:'4'}, {cards:-1}]) {
            assert.equal(colScanImportRate(start, {ok:true, added}), '');
          }
          assert.equal(colScanImportRate(null, applied), '');
        """)
