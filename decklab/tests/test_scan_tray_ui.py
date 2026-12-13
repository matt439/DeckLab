"""The camera's batch tray hands reviewed cards to the actual intake or audit flow."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan
from decklab.tests.test_collection_scan_visual_ui import VISUAL
from decklab.tests.test_scan_burst_ui import BURST


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class ScanTrayTests(unittest.TestCase):
    def run_js(self, code):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + code)

    def test_finish_from_tray_drains_every_capture_before_import_preview(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let release, reads = 0;
          const writes = [];
          apiWrite = async (path, body) => {
            if (path === '/api/collection/scan') return ++reads === 1 ? new Promise(r => release = r) : ELVES;
            writes.push([path, body]);
            return {token:'t'.repeat(32), format:'collection', rows:[], problems:[], adds:{rows:1, cards:2},
              dropped_basics:0, sha256:'s1', repeat_imports:[]};
          };
          await start(ctx);
          assert(!ctx.trayButton.hidden);
          assert.equal(ctx.trayButton.querySelector('.col-scan-tray-count').textContent, 'Review 0');
          ctx.trayButton.click(); await flush();
          assert(button(ctx.cameraReview.panel, 'Review import').disabled);
          foot(ctx, 'camera').click(); await flush();
          await frames(mat, 9); await frames(card, 9); await frames(mat, 6); await frames(card, 9);
          ctx.trayButton.click(); await flush();
          release(ELVES); await flush();
          const finish = button(ctx.cameraReview.panel, 'Review import');
          assert(!finish.disabled);
          finish.click(); finish.click(); await flush();
          assert.equal(reads, 2);
          assert.equal(hardware.track.stops, 1);
          same(writes.map(([path]) => path), ['/api/collection/import/preview']);
          assert.match(writes[0][1].text, /Llanowar Elves,fdn,227,nonfoil,2,/);
          assert(ctx.sheet.closed);
        """)

    def test_ambiguous_last_queued_card_prevents_handoff_and_remains_reviewable(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let release, reads = 0;
          apiWrite = async path => {
            assert.equal(path, '/api/collection/scan');
            return ++reads === 1 ? new Promise(r => release = r) : GHALTA;
          };
          await start(ctx);
          await frames(card, 9); await frames(mat, 6); await frames(card, 9);
          ctx.trayButton.click(); await flush();
          release(ELVES); await flush();
          button(ctx.cameraReview.panel, 'Review import').click(); await flush();
          assert(!ctx.sheet.closed && !ctx.live.active && !ctx.cameraReview);
          assert.equal(ctx.unsure.length, 1);
          assert.equal(ctx.pending[0].quantity, 1);
          assert.match(ctx.message.textContent, /Resolve or discard/);
          assert.equal(document.activeElement, ctx.checks);
        """)

    def test_required_earlier_scan_can_be_checked_and_returned_to_the_batch(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let reads = 0;
          apiWrite = async () => ++reads === 1 ? GHALTA : ELVES;
          await start(ctx); await frames(card, 9);
          assert.equal(ctx.cameraReview.entry, ctx.unsure[0]);
          foot(ctx, 'camera').click(); await flush();
          const staleRetry = button(ctx.feedback.corrections, 'Retry #1');
          assert(staleRetry);
          for (let i = 0; i < 3; i++) { await frames(mat, 6); await frames(card, 9); }
          const latest = ctx.feedback.latestToggle;
          assert.equal(latest.dataset.source, 'Live card 4');
          latest.click();
          assert.equal(latest.getAttribute('aria-expanded'), 'true');
          assert(!ctx.feedback.corrections.querySelector('.col-scan-on-feed'));
          staleRetry.click(); await flush();
          assert(!ctx.retryOpening && !ctx.cameraReview);
          assert.equal(ctx.trayButton.querySelector('.col-scan-tray-check').textContent, '1 to check');
          ctx.trayButton.click(); await flush();
          assert.equal(latest.getAttribute('aria-expanded'), 'false');
          assert(button(ctx.cameraReview.panel, 'Review import').disabled);
          button(ctx.cameraReview.panel, 'Check Live card 1').click(); await flush();
          assert.equal(ctx.cameraReview.entry, ctx.unsure[0]);
          assert(button(ctx.cameraReview.panel, 'Retry card'));
          button(ctx.cameraReview.panel, 'Back to batch').click(); await flush();
          assert(ctx.cameraReview.batchPanel && button(ctx.cameraReview.panel, 'Check Live card 1'));
          button(ctx.cameraReview.panel, 'Check Live card 1').click(); await flush();
          foot(ctx, 'discard-scan').click(); await flush();
          assert(ctx.cameraReview.batchPanel && !ctx.unsure.length);
          assert(!button(ctx.cameraReview.panel, 'Review import').disabled);
          foot(ctx,'camera').click(); await flush();
          assert.equal(latest.getAttribute('aria-expanded'), 'false');
          assert.equal(hardware.track.stops, 0);
        """)

    def test_finish_audit_uses_its_target_and_skips_the_acquisition_preview(self):
        self.run_js("""
          as('matt', MAY.admin);
          const finished = [];
          const ctx = openAuditScan({current: () => true, space:'home', mode:'deck', title:'Main deck',
            scan:{available:true}, finish: (rows, unresolved) => finished.push({rows,unresolved})});
          let reads = 0;
          apiWrite = async path => {
            assert.equal(path, '/api/collection/scan');
            return ++reads === 1 ? ELVES : {...ELVES,proposals:[],read:null};
          };
          await start(ctx); await frames(card, 9);
          await frames(mat, 6); await frames(card, 9);
          assert.strictEqual(ctx.cameraReview.entry,ctx.unsure[0]);
          foot(ctx,'camera').click(); await flush();
          ctx.trayButton.click(); await flush();
          const finish = button(ctx.cameraReview.panel, 'Finish audit');
          assert(!finish.disabled); finish.click(); await flush();
          assert.equal(finished.length, 1);
          assert.equal(finished[0].unresolved, 1);
          assert.equal(finished[0].rows[0].name, 'Llanowar Elves');
          assert.equal(finished[0].rows[0].quantity, 1);
          assert(!ctx.live.active);
        """)

    def test_earlier_optional_printing_is_available_only_in_batch_on_later_clean_deck_read(self):
        self.run_js(VISUAL + BURST + """
          const ctx = audit('deck');
          let reads = 0;
          apiWrite = async () => ++reads === 1 ? nameRead : exact;
          await start(ctx); await present(ctx, 'Live card 1');
          const latest = ctx.feedback.latestToggle;
          const first = ctx.retryCopies.get(ctx.pending[0])[0];
          assert.equal(first.source, 'Live card 1');
          assert(button(ctx.feedback.corrections, 'Retry #1'));
          await present(ctx, 'Live card 2');
          assert.equal(latest.dataset.source, 'Live card 2');
          latest.click();
          assert(!ctx.feedback.corrections.querySelector('.col-scan-on-feed'));
          ctx.trayButton.click(); await flush();
          assert.equal(latest.getAttribute('aria-expanded'), 'false');
          assert.equal(ctx.trayButton.querySelector('.col-scan-tray-check').textContent, '1 optional');
          const earlier = ctx.cameraReview.checkRows.get(first);
          earlier.querySelector('button').click(); await flush();
          assert.equal(ctx.cameraReview.entry, first);
          assert(button(ctx.cameraReview.panel, 'Retry card'));
        """)

    def test_audit_hud_and_tray_show_expected_progress_over_state_and_manual_counts(self):
        self.run_js("""
          as('matt', MAY.admin);
          const ctx = openAuditScan({current: () => true, space: 'home', mode: 'deck', title: 'Main deck',
            scan: {available: true},
            rows: [{name: 'Llanowar Elves', quantity: 2}, {name: 'Marked placeholder', quantity: 1, manual: true}],
            finish() {}});
          const manual = el('section', {class: 'manual-test'}, el('h3', {text: 'Count by hand'}),
            el('input', {type: 'text', value: '1', 'aria-label': 'Counted for Marked placeholder'}));
          ctx.manualCountsGroup = manual;
          ctx.countsPanel.append(manual);
          apiWrite = async () => ELVES;
          await start(ctx);
          const hud = ctx.live.element.querySelector('.col-scan-hud-count');
          assert(!hud.hidden && hud.textContent === '0 / 2 expected', hud.textContent);
          assert(!hud.getAttribute('data-over'));
          assert.equal(ctx.trayButton.querySelector('.col-scan-tray-count').textContent, 'Review 0/2');
          await frames(card, 9);
          assert.equal(hud.textContent, '1 / 2 expected');
          assert.equal(ctx.trayButton.querySelector('.col-scan-tray-count').textContent, 'Review 1/2');
          await frames(mat, 6); await frames(card, 9);
          assert.equal(hud.textContent, '2 / 2 expected');
          assert(!hud.getAttribute('data-over'));
          await frames(mat, 6); await frames(card, 9);
          assert.equal(hud.textContent, '3 / 2 (+1)');
          assert.equal(hud.getAttribute('data-over'), 'true');
          assert.equal(ctx.trayButton.querySelector('.col-scan-tray-count').textContent, 'Review 3/2');
          ctx.trayButton.click(); await flush();
          const tray = ctx.cameraReview.panel;
          assert(ctx.cameraReview.headline.textContent.startsWith('3 of 2 expected (1 over) · 1 by hand · 0 to check'), ctx.cameraReview.headline.textContent);
          assert(!ctx.cameraReview.summary.textContent.includes('First pass'));
          assert(tray.contains(manual), 'Hand-counted group renders inside tray before Finish audit');
          foot(ctx, 'camera').click(); await flush();
          assert(ctx.countsPanel.contains(manual), 'Hand-counted group restores to countsPanel on leaving tray');
          ctx.live.stop();
          assert.equal(ctx.countedTitle.textContent, 'Counted cards (3 of 2 expected)');
          ctx.sheet.close();
        """)
