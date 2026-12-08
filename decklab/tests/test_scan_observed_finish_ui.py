"""Observed finish marks and declared stack finishes belong to the captured physical copy."""
import unittest

from decklab.tests import test_scan_audit_capture_ui as audit_ui
from decklab.tests import test_collection_scan_ui as scan_ui


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class ObservedFinishTests(unittest.TestCase):
    def run_js(self, scenario):
        audit_ui.AuditCaptureTests.run_js(self, """
          const name = 'Llanowar Elves';
          const p = proposal(name,'fdn','227','name and number',{finishes:['nonfoil','foil']});
          const read = {name,name_exact:true,sets:['FDN'],numbers:['227'],foil:false};
          const answer = fields => ({ok:true,space:'home',read:{...read,...fields},proposals:[p]});
        """ + scenario)

    def test_positive_dot_confirms_finish_only_on_an_identified_edition(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section',rows:[{...p,finish:'nonfoil'}]});
          assert.equal(drawScanResult(ctx,answer({}),'Photo 1'),'review');
          assert.equal(drawScanResult(ctx,answer({nonfoil:true,foil_conflict:true}),'Photo 2'),'review');
          ctx.stackFinish.value = 'foil';
          assert.equal(drawScanResult(ctx,answer({nonfoil:true}),'Photo 3'),'added');
          assert.equal(drawScanResult(ctx,answer({foil:true}),'Photo 4'),'added');
          const competing = {...p,set:'plst',collector_number:'FDN-227'};
          assert.equal(drawScanResult(ctx,{...answer({nonfoil:true}),proposals:[p,competing]},'Photo 5'),'review');
          same(ctx.pending.map(c=>[c.finish,c.quantity]),[['nonfoil',1],['foil',1]]);
          same(ctx.unsure.map(e=>e.source),['Photo 1','Photo 2','Photo 5']);
          ctx.sheet.close();
          const deck = openAuditScan({...target,mode:'deck'});
          drawScanResult(deck,answer({nonfoil:true}),'Photo 1');
          same(deck.pending[0].printingSuggestions,[{set:'fdn',collector_number:'227',finish:'nonfoil',quantity:1}]);
          assert(!deck.retryCopies?.get(deck.pending[0]));
        """)

    def test_missing_mark_on_retry_retains_dot_and_opposite_mark_requires_review(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section'});
          const partial = answer({numbers:[],nonfoil:true});
          partial.proposals = [{...p,how:'name'}];
          for (let i=1;i<=3;i++) drawScanResult(ctx,partial,'Photo '+i);
          colScanRetryPhoto = async () => 'jpeg';
          const [whole,closeup,disputed] = ctx.unsure;
          apiWrite = async (_path,body) => {
            if (body.footer) same(body.footer,{name,set:'FDN',nonfoil:true});
            return answer({});
          };
          await retryAuditPhoto(ctx,whole,false);
          await retryAuditPhoto(ctx,closeup,true);
          same(ctx.pending.map(c=>[c.finish,c.quantity]),[['nonfoil',2]]);
          apiWrite = async () => answer({foil:true});
          await retryAuditPhoto(ctx,disputed,false);
          same(ctx.pending.map(c=>c.quantity),[2]);
          const [waiting] = ctx.unsure;
          assert(waiting.needsFinish && !waiting.foil && !waiting.nonfoil);
          assert(!waiting.footer.foil && !waiting.footer.nonfoil);
          same(ctx.result.querySelectorAll('.col-scan-pick').length,2);
        """)

    def test_premium_and_contradictory_marks_need_a_compatible_finish(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section'});
          const capture = (fields, finishes, stack) => {
            ctx.stackFinish.value=stack;
            return drawScanResult(ctx,{...answer(fields),proposals:[{...p,finishes}]});
          };
          assert.equal(capture({foil:true},['nonfoil','foil','etched'],'nonfoil'),'review');
          assert.equal(capture({foil:true},['foil','etched'],''),'review');
          assert.equal(capture({foil:true},['nonfoil','foil','etched'],'etched'),'added');
          assert.equal(capture({foil:true},['nonfoil','etched'],''),'added');
          assert.equal(capture({foil:true},['nonfoil'],'nonfoil'),'review');
          assert.equal(capture({nonfoil:true},['foil'],'foil'),'review');
          assert.equal(capture({foil_conflict:true},['nonfoil'],'nonfoil'),'review');
          assert.equal(capture({foil_conflict:true},['foil','nonfoil'],'foil'),'review');
          assert.equal(capture({foil:true,nonfoil:true},['nonfoil'],'nonfoil'),'review');
          same(ctx.pending.map(c=>[c.finish,c.quantity]),[['etched',2]]);
          const disputed = ctx.unsure.find(e=>e.foil_conflict && e.stackFinish==='foil');
          colScanRetryPhoto = async () => 'jpeg';
          apiWrite = async () => answer({});
          await retryAuditPhoto(ctx,disputed,false);
          assert(ctx.unsure.includes(disputed));
          same(ctx.pending.map(c=>c.quantity),[2]);
        """)

    def test_camera_setting_binds_to_each_scan_before_queued_images_are_read(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section'});
          let releaseFirst, calls=0;
          apiWrite = async () => ++calls === 1 ? new Promise(done=>{releaseFirst=done;}) : answer({});
          await start(ctx);
          assert(ctx.live.settingsPanel.contains(ctx.stackFinish));
          await frames(card,8);
          await frames(mat,6);
          assert.equal(calls,1);
          ctx.live.element.querySelector('.col-scan-camera-settings').click();
          assert(!ctx.stackFinishField.hidden && !ctx.stackFinish.disabled);
          ctx.stackFinish.value='foil';
          clickText(ctx.live.settingsPanel,'Back to camera');
          await frames(mat,6); await frames(card,8);
          ctx.live.element.querySelector('.col-scan-camera-settings').click();
          ctx.stackFinish.value='nonfoil';
          releaseFirst(answer({})); await flush();
          assert.equal(calls,2);
          same(ctx.unsure.map(e=>[e.source,e.stackFinish]),[['Live card 1','']]);
          same(ctx.pending.map(c=>[c.finish,c.quantity]),[['foil',1]]);
          clickText(ctx.live.settingsPanel,'Back to camera');
          clickText(ctx.live.element,'Stop camera'); await flush();
          assert(ctx.stackFinishSlot.contains(ctx.stackFinish));
          assert.equal(ctx.stackFinish.value,'nonfoil');
        """)
