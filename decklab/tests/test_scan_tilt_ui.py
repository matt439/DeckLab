"""A guided tilt is a second whole-card reading of one numbered physical copy."""
import unittest

from decklab.tests import test_scan_audit_capture_ui as audit
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class ScanTiltTests(unittest.TestCase):
    def run_js(self, scenario):
        audit.AuditCaptureTests.run_js(self, """
          const name = 'Llanowar Elves';
          function reading(sets, numbers, how = 'name', extra = {}) {
            return {ok:true,space:'home',read:{name,name_exact:true,sets,numbers,...extra},
              proposals:[proposal(name,'fdn','227',how,{finishes:['nonfoil']})]};
          }
          function tiltButton(ctx) {
            return button(ctx.cameraReview?.panel || ctx.checkList,'Tilt and rescan') ||
              button(ctx.feedback.indicators,'Tilt and rescan');
          }
        """ + scenario)

    def test_live_and_detached_shutters_stage_one_copy_after_the_guided_tilt(self):
        self.run_js("""
          for (const live of [true,false]) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = live ? openScanSheet(draw()) : openAuditScan({...target,mode:'section'});
            const bodies = [];
            apiWrite = async (_path, body) => {
              bodies.push(body);
              if (bodies.length === 1) return reading(['FDN'],[]);
              return reading(['FDN'],['227'],'name and number');
            };
            if (live) { await start(ctx); await frames(card,12); }
            else await shoot(ctx);
            const original = ctx.unsure[0].capture;
            const outcomes = [];
            ctx.live.debug.beginTilt = source => (...args) => outcomes.push([source,...args]);
            tiltButton(ctx).click(); await flush();
            const controls = live ? ctx.live.element.querySelector('.col-scan-inline-retry') :
              [...document.querySelectorAll('dialog[open]')].at(-1);
            assert(controls.textContent.includes('Tilt it slightly to move glare off the collector number'));
            if (!live) { clickText(controls,'Start live camera'); await flush(); }
            await frames(card,12);
            assert.equal(bodies.length,1,'Wait for the collector to choose the new angle');
            colScanEncodeCanvas = async () => 'fresh';
            const capture = button(controls,'Capture tilted card'); capture.click(); capture.click(); await flush();
            const retry = bodies[1];
            assert.equal(bodies.length,2);
            assert.equal(retry.photo,'fresh'); assert.equal(Boolean(retry.audit),!live);
            assert(!('alternate_photo' in retry) && !('footer' in retry));
            same(ctx.pending.map(row=>[row.name,row.set,row.finish,row.quantity]),[[name,'fdn','nonfoil',1]]);
            assert.equal(ctx.unsure.length,0); assert.strictEqual(ctx.captures.get(original.source),original);
            same(outcomes,[[original.source,'resolved',name,{set:'fdn',collector_number:'227',finish:'nonfoil'}]]);
            ctx.sheet.close();
          }
        """)

    def test_unchanged_and_conflicting_views_preserve_the_original_and_its_observations(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => reading(['FDN'],[]);
          await shoot(ctx);
          const entry = ctx.unsure[0], original = ctx.reviewPhotos.get(entry), outcomes = [];
          ctx.live.debug.beginTilt = () => outcome => outcomes.push(outcome);
          let calls = 0, photo = original.photo, next;
          colScanRetryPhoto = async () => photo;
          apiWrite = async () => { calls++; return next; };
          await retryAuditPhoto(ctx,entry,false,null,true);
          assert.equal(calls,0);
          photo = 'fresh';
          for (const response of [reading(['FDN'],[]), reading(['M19'],['314'],'name and number'),
            {...reading([],[]),collector_conflict:true},
            {...reading(['FDN'],['227'],'name and number'),frame_conflict:true},
            {...reading(['FDN'],['227'],'name and number'),read:{name:'Forest',name_exact:true,sets:['FDN'],numbers:['227']},
              proposals:[proposal('Forest','fdn','227','name and number',{finishes:['nonfoil']})]}]) {
            next = response;
            await retryAuditPhoto(ctx,entry,false,null,true);
            assert.strictEqual(ctx.unsure[0],entry); assert.strictEqual(ctx.reviewPhotos.get(entry),original);
            assert.equal(ctx.pending.length,0);
          }
          photo = null; await retryAuditPhoto(ctx,entry,false,null,true);
          photo = 'fresh'; next = {ok:true,space:'home',unread:true,read:null,proposals:[]};
          await retryAuditPhoto(ctx,entry,false,null,true);
          same(outcomes,['unchanged','unchanged','conflict','conflict','conflict','conflict','cancelled','failed']);
        """)

    def test_complementary_fields_stay_in_review_and_only_applicable_copies_offer_tilt(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'section'}), outcomes = [];
          ctx.live.debug.beginTilt = () => outcome => outcomes.push(outcome);
          apiWrite = async () => reading([],['227']);
          await shoot(ctx);
          const entry = ctx.unsure[0];
          assert.equal(colScanTiltField(ctx,entry),'set code');
          colScanRetryPhoto = async () => 'newView';
          apiWrite = async () => reading(['FDN'],[]);
          await retryAuditPhoto(ctx,entry,false,null,true);
          const improved = ctx.unsure[0];
          assert.strictEqual(improved.capture,entry.capture);
          assert.equal(improved.footer.set,'FDN'); assert.equal(improved.footer.number,'227');
          same(ctx.pending,[]); same(outcomes,['partial']);
          for (const fields of [{frameConflict:true},{collectorConflict:true},{stampCheck:'Check stamp'},
            {needsFinish:true},{symbolState:'unmarked'}])
            assert.equal(colScanTiltField(ctx,{...entry,...fields}),'');
          assert.equal(colScanTiltField({nameOnly:true},entry),'');
        """)

    def test_guided_retry_keeps_the_original_if_art_and_footer_match_but_title_is_unreadable(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => reading(['FDN'], [], 'name', {foil:true,language:'ja'});
          await shoot(ctx);
          const entry = ctx.unsure[0], original = ctx.reviewPhotos.get(entry);
          colScanRetryPhoto = async () => 'newView';
          apiWrite = async () => ({...reading(['FDN'], ['227'], 'art and number',
            {name:null,name_exact:false,nonfoil:true,language:'en'}), visual:{names:[name],confidence:'strong'}});
          await retryAuditPhoto(ctx,entry,false,null,true);
          assert.strictEqual(ctx.unsure[0],entry);
          assert.strictEqual(ctx.reviewPhotos.get(entry),original);
          assert.equal(entry.footer.foil,true); assert.equal(entry.footer.language,'ja');
          assert.equal(ctx.pending.length,0);
        """)
