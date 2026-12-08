"""Keep counting a physical deck while preserving evidence for copies whose names still need review."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui
from decklab.tests.test_collection_scan_grid_ui import GRID_IMAGE
from decklab.tests.test_collection_scan_live_ui import CAMERA
from decklab.tests.test_collection_scan_visual_ui import VISUAL
from decklab.tests.test_scan_burst_ui import BURST


@unittest.skipUnless(scan_ui.NODE, "Node.js is not installed")
class DeckOptionalReviewTests(unittest.TestCase):
    def run_js(self, capture, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, capture + VISUAL + BURST + scenario)

    def test_stopping_after_tray_review_restores_the_partial_copy_and_its_photo(self):
        self.run_js(CAMERA, """
          const ctx = audit('deck');
          apiWrite = async () => nameRead;
          await shoot(ctx);
          const [row] = ctx.pending, [entry] = ctx.retryCopies.get(row);
          await start(ctx);
          ctx.trayButton.click(); await flush();
          assert(ctx.cameraReview.batchPanel.querySelector('.col-scan-check'));
          assert(!ctx.list.querySelector('[data-retry-copies]'));
          foot(ctx,'camera').click();
          clickText(ctx.live.element,'Stop camera'); await flush();
          const review = ctx.list.querySelector('[data-retry-copies]');
          assert(review); review.open = true; review.fire('toggle');
          assert(review.textContent.includes(entry.source));
          assert.equal(review.querySelector('img').getAttribute('src'), 'data:image/jpeg;base64,' + jpeg);
          button(review,'Adjust this copy').click();
          assert(button(ctx.result,'Choose printing'));
          assert.equal(ctx.last, row);
        """)

    def test_still_photos_keep_names_and_edition_without_resolving_skipped_or_unknown_names(self):
        self.run_js("", """
          const ctx = audit('deck'), photos = ['photo-1', 'photo-2', 'photo-3', 'photo-4'];
          const mixed = {...exact, proposals:[{...exact.proposals[0],finishes:['nonfoil','foil']}]};
          const answers = [vision,vision,exact,mixed];
          apiWrite = async () => answers.shift();
          colScanShrink = async () => photos.shift();
          await shoot(ctx);
          const skipped = ctx.unsure[0];
          matchingButton(ctx.checks, 'Skip this photo').click();
          await shoot(ctx);
          const unidentified = ctx.unsure[0];
          await shoot(ctx); await shoot(ctx);
          const counted = ctx.pending[0], editions = counted.printingSuggestions.map(p => ({...p}));
          const optional = ctx.retryCopies.get(counted)[0];
          assert.equal(ctx.reviewPhotos.get(optional).photo,'photo-4');
          const keep = button(ctx.feedback.element,'Keep counted names and continue');
          keep.click(); keep.click();
          assert.equal(ctx.pending[0].quantity,2); same(ctx.pending[0].printingSuggestions,editions);
          assert.equal(ctx.retryCopies.get(counted).length,0);
          assert.equal(ctx.skippedEntries[0],skipped); assert.equal(ctx.unsure[0],unidentified);
          assert.equal(ctx.reviewPhotos.get(skipped).photo,'photo-1');
          assert.equal(ctx.reviewPhotos.get(unidentified).photo,'photo-2');
          assert(!ctx.reviewPhotos.has(optional)); assert(!keep.isConnected);
        """)

    def test_a_full_camera_deck_can_continue_in_place_and_last_capture_undo_still_works(self):
        self.run_js(CAMERA, """
          const ctx = audit('deck');
          apiWrite = async () => nameRead;
          for (let i = 0; i < 49; i++) await shoot(ctx);
          assert(!colScanCanHoldPhoto(ctx,1));
          assert.equal(colScanPhotoRoomHint(ctx,1),'','The final slot reserved for an in-flight read may still become free.');
          await start(ctx); await frames(card,12); await frames(mat,8);
          const row = ctx.pending[0];
          assert.equal(row.quantity,50); assert.equal(ctx.reviewPhotos.size,50);
          const keep = button(ctx.feedback.indicators,'Keep counted names and continue');
          assert(keep && !keep.disabled);
          keep.click();
          assert(ctx.live.active); assert.equal(row.quantity,50); assert.equal(ctx.reviewPhotos.size,0);
          assert(colScanUndoCapture(ctx, ctx.lastCapture));
          assert.equal(row.quantity,49);
          await frames(mat,6); await frames(card,12);
          assert.equal(row.quantity,50); assert.equal(ctx.reviewPhotos.size,1);
        """)

    def test_bulk_action_resumes_remaining_scanner_files_at_the_next_selected_copy(self):
        self.run_js(GRID_IMAGE, """
          const ctx = audit('deck'), files = Array.from({length:100}, (_,i)=>({...file,name:'card-'+i+'.jpg'}));
          let reads = 0;
          apiWrite = async () => ++reads === 1 ? vision : nameRead;
          button(ctx.sheet.body,'Grid or scanner images').click();
          await loadGridImage(ctx.grid, files);
          gridAction(ctx.grid,'Scan selected files'); await flush(3000);
          const row = ctx.pending[0], unidentified = ctx.unsure[0];
          assert.equal(row.quantity,49); assert(ctx.grid.active && !ctx.grid.running);
          assert.equal(ctx.reviewPhotos.size,50);
          const keep = button(ctx.grid.actions,'Keep counted names and continue');
          assert(keep && !keep.disabled && ctx.counted.hidden);
          keep.click(); await flush(2000);
          assert.equal(reads,99); assert.equal(row.quantity,98);
          button(ctx.grid.actions,'Keep counted names and continue').click(); await flush(200);
          assert.equal(reads,100); assert.equal(row.quantity,99);
          assert.equal(ctx.unsure[0],unidentified); assert(ctx.reviewPhotos.has(unidentified));
          assert.equal(ctx.reviewPhotos.size,2);
          assert(button(ctx.grid.element,'Finish batch')); assert(ctx.grid.active && !ctx.grid.running);
        """)

    def test_cancelled_retake_with_an_empty_guide_accepts_the_next_copy_immediately(self):
        self.run_js(CAMERA, """
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit',space:'home',mode:'deck',current:()=>true,finish(){}});
          apiWrite = async () => ({...ELVES,read:{name:'Llanowar Elves',name_exact:true,numbers:['227']}});
          await start(ctx); await frames(card,7); await frames(mat,8);
          const entry = ctx.retryCopies.get(ctx.pending[0])[0];
          assert(!ctx.live.holdingCard);
          const retry = retryAuditPhoto(ctx,entry,false); await flush();
          clickText(ctx.live.element.querySelector('.col-scan-inline-retry'),'Cancel retry');
          await retry; assert(!ctx.live.holdingCard);
          await frames(card,7);
          assert.equal(ctx.pending[0].quantity,2,'There is no phantom previous card to remove');
          ctx.sheet.close();
        """)

    def test_stopping_camera_during_inline_retry_still_processes_the_parked_pile(self):
        self.run_js(CAMERA, """
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit',space:'home',mode:'deck',current:()=>true,finish(){}});
          const name = 'Forest';
          drawScanResult(ctx,{read:{name,name_exact:true},proposals:[proposal(name,'fdn','1','name')]},'Photo 1');
          const entry = ctx.retryCopies.get(ctx.pending[0])[0];
          let calls = 0, release;
          apiWrite = async () => ++calls === 1 ? new Promise(r => { release = r; }) : ELVES;
          await start(ctx);
          await frames(card,6); await frames(mat,4); await frames(card,6);
          const retry = retryAuditPhoto(ctx,entry,false); await flush();
          release(ELVES); await flush();
          assert(ctx.live.element.querySelector('.col-scan-inline-retry'));
          clickText(ctx.live.element,'Stop camera'); await retry; await flush();
          assert.equal(hardware.track.stops,1);
          assert.equal(calls,2); assert(!ctx.live.active); assert(colScanRetryExists(ctx,entry));
          same(ctx.pending.map(c=>[c.name,c.quantity]),[['Forest',1],['Llanowar Elves',2]]);
          assert.equal(ctx.unsure.length,0);
          ctx.sheet.close();
        """)

    def test_cancelling_a_camera_retry_reenables_bulk_release_at_capacity(self):
        self.run_js(CAMERA, """
          const ctx = audit('deck');
          apiWrite = async () => nameRead;
          for (let i = 0; i < 49; i++) await shoot(ctx);
          const entry = ctx.retryCopies.get(ctx.pending[0])[0];
          let finishLast;
          apiWrite = () => new Promise(resolve => { finishLast = resolve; });
          await start(ctx); await frames(card,8);
          const retry = retryAuditPhoto(ctx,entry,false);
          finishLast(nameRead); await flush();
          const popup = ctx.live.element.querySelector('.col-scan-inline-retry');
          assert.equal(document.querySelectorAll('dialog[open]').length,1); assert.equal(ctx.reviewPhotos.size,50);
          clickText(popup,'Cancel retry'); await retry;
          const keep = button(ctx.feedback.indicators,'Keep counted names and continue');
          assert(keep && !keep.disabled); keep.click();
          assert.equal(ctx.reviewPhotos.size,0); assert.equal(ctx.pending[0].quantity,50);
          assert(ctx.live.active);
          ctx.sheet.close();
        """)
