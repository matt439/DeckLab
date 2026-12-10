"""The reference issued at capture follows the physical photo through review and recovery."""
import unittest

from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js isn't installed")
class ScanPhotoIdentityTests(unittest.TestCase):
    run_js = scan.CollectionScanUiTests.run_js

    def test_add_uses_the_original_number_after_an_earlier_photo_staged(self):
        self.run_js("""
          const ctx = openScanSheet(draw()), answers = [ELVES, GHALTA, GHALTA];
          apiWrite = async () => answers.shift();
          await shoot(ctx); await shoot(ctx); await shoot(ctx);
          same(ctx.unsure.map(e => [e.id,e.source]), [[2,'Photo 2'],[3,'Photo 3']]);
          const row = ctx.checkList.querySelector('[data-scan-photo="2"]');
          assert.equal(row.querySelector('strong').textContent,'Photo 2');
          button(row,'Discard scan').click();
          assert(ctx.message.textContent.includes('Removed Photo 2 from this batch'));
          assert.equal(ctx.captures.get('Photo 2').state,'discarded');
          const third = ctx.unsure[0], capture = third.capture;
          const thirdRow = ctx.checkList.querySelector('[data-scan-photo="3"]');
          assert.equal(thirdRow.querySelector('strong').textContent,'Photo 3');
          colScanRetryPhoto = async () => 'replacement';
          const exact = {...GHALTA,proposals:[{...GHALTA.proposals[0],how:'name and number'}]};
          apiWrite = async () => exact;
          button(thirdRow,'Retry card').click(); await flush();
          same(ctx.pending.map(p => [p.name,p.quantity]), [['Llanowar Elves',1],['Ghalta, Primal Hunger',1]]);
          assert.equal(ctx.unsure.length,0); assert.equal(capture.state,'counted');
          assert.equal(ctx.captures.get('Photo 3'),capture); assert.equal(capture.attempt,2);
          assert.equal(ctx.nextPhoto,3);
        """)

    def test_audit_retake_after_tab_hide_keeps_the_id_and_ignores_the_old_answer(self):
        self.run_js("""
          draw();
          const ctx = openAuditScan({mode:'deck',space:'home',current:()=>true,title:'Main deck'});
          let late;
          apiWrite = () => new Promise(resolve => late = resolve);
          await shoot(ctx);
          const first = ctx.captures.get('Photo 1');
          assert.equal(first.state,'reading'); assert.equal(first.id,1);
          document.hidden = true; document.fire('visibilitychange');
          document.hidden = false; document.fire('visibilitychange');
          assert.equal(ctx.unsure[0].capture,first); assert.equal(first.state,'needs-check');
          assert(!ctx.reviewPhotos?.size);
          colScanRetryPhoto = async () => 'replacement';
          const exact = {...ELVES,read:{name:'Llanowar Elves',name_exact:true,sets:['FDN'],numbers:['227']}};
          apiWrite = async () => exact;
          const retry = button(ctx.checkList,'Retry card') || button(ctx.feedback.indicators,'Retry card');
          retry.click(); await flush();
          assert.equal(ctx.unsure.length,0); assert.equal(first.state,'counted');
          late(GHALTA); await flush();
          same(ctx.pending.map(p => [p.name,p.quantity]),[['Llanowar Elves',1]]);
          assert.equal(ctx.nextPhoto,1); assert.equal(ctx.unsure.length,0);
          assert.equal(ctx.captures.get('Photo 1'),first);
        """)
