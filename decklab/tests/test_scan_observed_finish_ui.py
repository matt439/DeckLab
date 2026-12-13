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

    def test_unconfirmed_foil_suggestion_waits_for_the_physical_finish_in_camera(self):
        for mode in ("add", "section"):
            with self.subTest(mode=mode):
                self.run_js(f"const mode = '{mode}';" + """
                  const ctx = mode === 'section' ? openAuditScan({...target,mode}) : openScanSheet(draw());
                  apiWrite = async () => ({...answer({foil:true}), proposals:[{...p,finish:'foil'}]});
                  await start(ctx); await frames(card,12);
                  assert.deepEqual(ctx.pending,[]);
                  assert(ctx.unsure[0].needsFinish);
                  assert.strictEqual(ctx.cameraReview.entry,ctx.unsure[0]);
                  const panel = ctx.cameraReview.panel;
                  assert(!panel.querySelector('.col-scan-printing-strip'));
                  const finishes = panel.querySelectorAll('.col-scan-pick');
                  assert.equal(finishes.length,2);
                  const regular = finishes.find(b => b.textContent.includes('Non-foil'));
                  regular.click(); regular.click(); await flush();
                  same(ctx.pending.map(row => [row.name,row.finish,row.quantity]),[[name,'nonfoil',1]]);
                  assert(!ctx.unsure.length && !ctx.cameraReview && ctx.live.active);
                """)

    def test_single_catalogue_finish_counts_despite_glyph_noise_only_for_the_identified_edition(self):
        self.run_js("""
          const single = {...p,finishes:['nonfoil']};
          const noisy = {...answer({foil_conflict:true}),proposals:[single]};
          for (const mode of ['add','section','deck']) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = mode === 'add' ? openScanSheet(draw()) : openAuditScan({...target,mode});
            apiWrite = async () => noisy;
            await start(ctx); await frames(card,12);
            same(ctx.pending.map(c=>[c.name,c.quantity]),[[name,1]]);
            const printing = mode === 'deck' ? ctx.pending[0].printingSuggestions[0] : ctx.pending[0];
            assert.equal(printing.finish,'nonfoil');
            assert(!ctx.unsure.length && !ctx.cameraReview);
            if (mode === 'section') assert.equal(ctx.firstLiveChecks.get('Live card 1'),'automatic');
            ctx.sheet.close();
          }
          const ctx = openAuditScan({...target,mode:'section'});
          for (const [fields,finish] of [[{foil:true},'nonfoil'],[{nonfoil:true},'foil'],
            [{foil:true,nonfoil:true},'etched']]) {
            assert.equal(drawScanResult(ctx,{...answer(fields),proposals:[{...p,finishes:[finish]}]}),'added');
            assert.equal(ctx.last.finish,finish);
          }
          for (const dispute of [{frame_conflict:true},{name_conflict:true},
            {proposals:[single,{...single,set:'other'}]}]) {
            assert.equal(drawScanResult(ctx,{...noisy,...dispute}),'review');
          }
          same(ctx.pending.map(c=>c.quantity),[1,1,1]);
        """)

    def test_verified_marks_require_an_identified_edition_and_compatible_stack(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section',rows:[{...p,finish:'nonfoil'}]});
          assert.equal(drawScanResult(ctx,answer({}),'Photo 1'),'review');
          assert.equal(drawScanResult(ctx,answer({nonfoil:true,foil_conflict:true}),'Photo 2'),'review');
          ctx.stackFinish.value = 'foil';
          assert.equal(drawScanResult(ctx,answer({nonfoil:true,finish_confirmed:true}),'Photo 3'),'review');
          const cue = colScanReadFeedback(ctx,answer({nonfoil:true,finish_confirmed:true}),'review','Photo 3');
          assert(cue.label.includes('Choose the finish') && !cue.label.includes('Non-foil'));
          assert.equal(drawScanResult(ctx,answer({foil:true,finish_confirmed:true}),'Photo 4'),'added');
          ctx.stackFinish.value = '';
          const competing = {...p,set:'plst',collector_number:'FDN-227'};
          assert.equal(drawScanResult(ctx,{...answer({nonfoil:true,finish_confirmed:true}),proposals:[p,competing]},'Photo 5'),'review');
          assert.equal(drawScanResult(ctx,answer({nonfoil:true,finish_confirmed:true}),'Photo 6'),'added');
          same(ctx.pending.map(c=>[c.finish,c.quantity]),[['foil',1],['nonfoil',1]]);
          same(ctx.unsure.map(e=>e.source),['Photo 1','Photo 2','Photo 3','Photo 5']);
          ctx.sheet.close();
          const deck = openAuditScan({...target,mode:'deck'});
          drawScanResult(deck,answer({nonfoil:true,finish_confirmed:true}),'Photo 1');
          same(deck.pending[0].printingSuggestions,[{set:'fdn',collector_number:'227',finish:'nonfoil',quantity:1}]);
          assert(!deck.retryCopies?.get(deck.pending[0]));
          drawScanResult(deck,answer({foil:true}),'Photo 2');
          assert.equal(deck.pending[0].quantity,2);
          assert.equal(deck.retryCopies.get(deck.pending[0])[0].printing.finish,'');
          same(deck.unsure,[]);
        """)

    def test_missing_finishes_can_be_recovered_for_the_exact_printing(self):
        for mode in ("add", "section"):
            with self.subTest(mode=mode):
                self.run_js(f"const mode = '{mode}';" + """
                  const ctx = mode === 'section' ? openAuditScan({...target,mode}) : openScanSheet(draw());
                  apiWrite = async () => ({...answer({}),proposals:[{...p,finish:'nonfoil',finishes:[]}]});
                  const printings = [{set:'m19',collector_number:'314',finishes:['foil']}];
                  api = async (path) => {
                    assert.equal(path,'/api/printings?name=Llanowar%20Elves');
                    return {name,printings};
                  };
                  await start(ctx); await frames(card,12);
                  assert.deepEqual(ctx.pending,[]);
                  assert.equal(ctx.cameraReview.entry.source,'Live card 1');
                  const panel = ctx.cameraReview.panel;
                  assert.equal(panel.querySelectorAll('.col-scan-pick').length,0);
                  printings.push({set:'fdn',collector_number:'227',finishes:['nonfoil','foil']});
                  clickText(panel,'Retry finish lookup'); await flush();
                  assert.equal(panel.querySelectorAll('.col-scan-pick').length,2);
                  button(panel,'Foil').click(); await flush();
                  same(ctx.pending.map(row => [row.set,row.collector_number,row.finish,row.quantity]),[['fdn','227','foil',1]]);
                """)

    def test_first_pass_looks_up_a_missing_singleton_before_interrupting_the_camera(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section'});
          let lookups = 0;
          apiWrite = async () => ({...answer({foil_conflict:true}),proposals:[{...p,finishes:[]}]});
          api = async () => { lookups++; return {name,printings:[{...p,finishes:['etched']}]}; };
          await start(ctx); await frames(card,12);
          same(ctx.pending.map(c=>[c.set,c.finish,c.quantity]),[['fdn','etched',1]]);
          assert.equal(lookups,1); assert(!ctx.cameraReview && !ctx.unsure.length && ctx.live.active);
          assert.equal(ctx.firstLiveChecks.get('Live card 1'),'automatic');
        """)

    def test_one_recorded_finish_needs_catalogue_support_before_counting_automatically(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section',rows:[{...p,finish:'nonfoil'}]});
          let lookups = 0;
          api = async () => ({name,printings:++lookups === 1 ? [] : [{...p,finishes:['foil']}]});
          apiWrite = async () => ({...answer({foil_conflict:true}),proposals:[{...p,finishes:[]}]});
          await start(ctx); await frames(card,12);
          assert.equal(lookups,1);
          assert.deepEqual(ctx.pending,[]);
          const panel = ctx.cameraReview.panel;
          assert(button(panel,'Confirm recorded finish · Non-foil'));
          clickText(panel,'Retry finish lookup'); await flush();
          same(ctx.pending.map(c=>[c.set,c.finish,c.quantity]),[['fdn','foil',1]]);
          assert(!ctx.cameraReview && !ctx.unsure.length && ctx.live.active);
        """)

    def test_deck_name_counts_without_waiting_for_missing_finish_metadata(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'deck'});
          let lookups = 0;
          api = () => { lookups++; return new Promise(() => {}); };
          apiWrite = async () => ({...answer({}),proposals:[{...p,finishes:[]}]});
          await start(ctx); await frames(card,12);
          same(ctx.pending.map(c=>[c.name,c.quantity]),[[name,1]]);
          same(ctx.pending[0].printingSuggestions,[{set:'fdn',collector_number:'227',finish:'',quantity:1}]);
          assert.equal(lookups,0); assert(!ctx.cameraReview && !ctx.unsure.length && ctx.live.active);
        """)

    def test_finish_lookup_does_not_count_after_the_collector_starts_correcting_the_name(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section'});
          let reply;
          api = async () => ({name,printings:[]});
          apiWrite = async () => ({...answer({}),proposals:[{...p,finishes:[]}]});
          await start(ctx); await frames(card,12);
          const panel = ctx.cameraReview.panel, more = panel.querySelector('.col-scan-more-actions');
          api = () => new Promise(resolve => { reply=resolve; });
          clickText(panel,'Retry finish lookup');
          more.open = true;
          clickText(panel,'Change card name');
          ctx.name.value = 'Elvish Mystic';
          reply({name,printings:[{...p,finishes:['foil']}]}); await flush();
          same(ctx.pending,[]); assert.equal(ctx.unsure.length,1);
          assert.equal(ctx.name.value,'Elvish Mystic'); assert(!ctx.typed.hidden);
          assert(button(panel,'Foil'));
        """)

    def test_deck_retry_only_looks_up_finishes_when_checking_an_already_counted_copy(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'deck'});
          let lookups = 0;
          api = async () => { lookups++; return {name,printings:[{...p,finishes:['etched']}]}; };
          apiWrite = async () => ({...answer({}),proposals:[{...p,finishes:[]}]});
          colScanRetryPhoto = async () => 'jpeg';
          drawScanResult(ctx,{proposals:[]},'Photo 1');
          await retryAuditPhoto(ctx,ctx.unsure[0],false);
          assert.equal(lookups,0); assert(!ctx.unsure.length);
          const row = ctx.pending[0];
          same([row.name,row.quantity,row.printingSuggestions[0].finish],[name,1,'']);
          await retryAuditPhoto(ctx,ctx.retryCopies.get(row)[0],false);
          assert.equal(lookups,1);
          same([row.name,row.quantity,row.printingSuggestions[0].finish],[name,1,'etched']);
        """)

    def test_missing_mark_on_retry_retains_dot_and_opposite_mark_requires_review(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section'});
          const partial = answer({numbers:[],nonfoil:true,finish_confirmed:true});
          partial.proposals = [{...p,how:'name'}];
          for (let i=1;i<=3;i++) drawScanResult(ctx,partial,'Photo '+i);
          colScanRetryPhoto = async () => 'jpeg';
          const [whole,closeup,disputed] = ctx.unsure;
          apiWrite = async (_path,body) => {
            if (body.footer) {
              assert.equal(body.footer.name,name); assert.equal(body.footer.set,'FDN');
              assert(body.footer.nonfoil && body.footer.finish_confirmed);
            }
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
          assert(!waiting.finish_confirmed && !waiting.footer.finish_confirmed);
          same(ctx.result.querySelectorAll('.col-scan-pick').length,2);
        """)

    def test_repeating_an_unconfirmed_mark_does_not_upgrade_the_finish(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section'});
          const partial = answer({numbers:[],foil:true});
          partial.proposals = [{...p,how:'name'}];
          for (let i=0;i<2;i++) drawScanResult(ctx,partial,'Photo '+i);
          colScanRetryPhoto = async () => 'jpeg';
          for (const [i,entry] of [...ctx.unsure].entries()) {
            apiWrite = async () => answer(i ? {foil:true} : {});
            await retryAuditPhoto(ctx,entry,false);
          }
          assert.deepEqual(ctx.pending,[]);
          assert(ctx.unsure.every(entry=>entry.needsFinish && !entry.finish_confirmed && !entry.footer.finish_confirmed));
        """)

    def test_confirmed_glyph_stays_with_its_identified_printing_during_review(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'section'});
          const first = {...p,finishes:['nonfoil','foil','etched']};
          const alternate = {...p,set:'m19',collector_number:'314',how:'name'};
          const original = {...answer({foil:true,finish_confirmed:true}),proposals:[first,alternate]};
          assert.equal(drawScanResult(ctx,original,'Photo 1'),'review');
          const entry = ctx.currentUnsure;
          assert(entry.needsFinish && entry.finish_confirmed);
          assert.equal(colScanFinishForChoice(entry,p,''),'foil');
          assert.equal(colScanFinishForChoice(entry,alternate,''),'');
          api = async () => ({name,printings:[first,alternate]});
          ctx.name.value=name; await findScanName(ctx);
          const choice = ctx.result.querySelectorAll('.col-scan-pick').find(b=>
            b.textContent.includes('M19 314') && b.textContent.includes('Non-foil'));
          assert(choice); choice.click();
          same(ctx.pending.map(c=>[c.set,c.finish,c.quantity]),[['m19','nonfoil',1]]);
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
          assert.equal(capture({foil:true},['nonfoil','etched'],''),'review');
          assert.equal(capture({foil:true,finish_confirmed:true},['nonfoil','etched'],''),'added');
          assert.equal(capture({foil_conflict:true},['foil','nonfoil'],'foil'),'review');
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
          assert(!ctx.cameraReview, 'A finish question waits until the collector closes camera settings');
          clickText(ctx.live.settingsPanel,'Back to camera'); await flush();
          assert.strictEqual(ctx.cameraReview.entry, ctx.unsure[0]);
          foot(ctx,'camera').click(); await flush();
          clickText(ctx.live.element,'Stop camera'); await flush();
          assert(ctx.stackFinishSlot.contains(ctx.stackFinish));
          assert.equal(ctx.stackFinish.value,'nonfoil');
        """)

    def test_live_hud_stack_finish_chip_cycles_and_syncs_with_settings_select(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'section'});
          apiWrite = async () => answer({});
          await start(ctx);
          const chip = ctx.live.modeSlot.querySelector('.col-scan-stack-finish-chip');
          assert(chip && !chip.hidden, 'Section live camera mounts 1-tap stack finish chip in modeSlot');
          assert.equal(chip.textContent, 'Finish: Mixed');
          assert.equal(chip.getAttribute('aria-pressed'), 'false');
          // Tap 1: Mixed -> Non-foil (auto-resolves multi-finish copy with zero modal).
          chip.click();
          assert.equal(ctx.stackFinish.value, 'nonfoil');
          assert.equal(chip.textContent, 'Finish: Non-foil');
          assert.equal(chip.getAttribute('aria-pressed'), 'true');
          await frames(card, 8);
          assert(!ctx.cameraReview, 'HUD Non-foil chip settles multi-finish copy without review modal');
          same(ctx.pending.map(c => [c.finish, c.quantity]), [['nonfoil', 1]]);
          // Tap 2: Non-foil -> Foil; Tap 3: Foil -> Mixed.
          chip.click();
          assert.equal(ctx.stackFinish.value, 'foil');
          assert.equal(chip.textContent, 'Finish: Foil');
          chip.click();
          assert.equal(ctx.stackFinish.value, '');
          assert.equal(chip.textContent, 'Finish: Mixed');
          // Selecting Etched in Settings syncs back to the HUD chip.
          ctx.stackFinish.value = 'etched';
          ctx.stackFinish.fire('change');
          assert.equal(chip.textContent, 'Finish: Etched');
          assert.equal(chip.getAttribute('aria-pressed'), 'true');
          // Stopping camera removes the HUD chip cleanly.
          clickText(ctx.live.element, 'Stop camera'); await flush();
          assert(!ctx.live.modeSlot.contains(chip));
          ctx.sheet.close();
        """)
