"""Physical audits use the real scanner without sending a batch to collection import."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class AuditCaptureTests(unittest.TestCase):
    def run_js(self, scenario):
        fixture = """
          as('matt', MAY.admin);
          let current = true;
          const results = [];
          const target = {title: 'Audit this stack', instructions: 'Scan the entire stack.', space: 'home',
            current: () => current, finish: (cards, skipped, ctx) => {
              results.push({cards, skipped});
              ctx.auditReview = true;
              sheetActions(ctx.sheet, [{text: 'Audit result', value: 'result'}]);
            }};
        """
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + fixture + scenario)

    def test_storage_tray_explains_how_to_replace_a_wrong_card(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'section'});
          addScanCard(ctx, ELVES.proposals[0]);
          await start(ctx); ctx.trayButton.click(); await flush();
          const tray = ctx.cameraReview.panel;
          button(tray, 'Remove one copy').click();
          assert.equal(ctx.pending.length, 0);
          assert(tray.textContent.includes('use the name field with the camera stopped'));
          assert(tray.textContent.includes('Choose the matching printing.'));
          foot(ctx, 'camera').click();
          clickText(ctx.live.element, 'Stop camera'); await flush();
          assert(colScanControlHere(ctx, ctx.name));
        """)

    def test_camera_name_lookup_restores_focus_if_its_suggestion_was_removed(self):
        self.run_js("""
          for (const outcome of ['printing', 'moved', 'error']) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = openAuditScan({...target, mode:'section', scan:{available:true}});
            const name = 'Ghalta, Primal Hunger';
            let resolve, reject;
            apiWrite = async () => GHALTA;
            api = () => new Promise((done, failed) => { resolve = done; reject = failed; });
            await start(ctx); await frames(card, 12);
            const suggestion = button(ctx.result, name);
            suggestion.focus(); suggestion.click();
            assert(!suggestion.isConnected, 'Lookup removes the focused suggestion');
            const elsewhere = foot(ctx, 'camera');
            // A browser falls back to the body when the focused node is removed.
            (outcome === 'moved' ? elsewhere : document.body).focus();
            if (outcome === 'error') reject(Error('Lookup failed'));
            else resolve({name, printings:[{set:'rix', collector_number:'130', finishes:['nonfoil']}]});
            await flush();
            const expected = outcome === 'moved' ? elsewhere : outcome === 'error' ? ctx.name :
              ctx.result.querySelector('.col-scan-printing-tile');
            assert(expected); assert.equal(document.activeElement, expected, outcome);
            ctx.sheet.close();
          }
        """)

    def test_correct_finish_of_an_earlier_identified_deck_copy(self):
        self.run_js("""
          const name = 'Llanowar Elves', ctx = openAuditScan({...target, mode:'deck',scan:{available:true}});
          function capture(source, set, number, finishes) {
            colScanRememberCapture(ctx,source);
            drawScanResult(ctx,{read:{name,name_exact:true,sets:[set.toUpperCase()],numbers:[number],foil:true},
              proposals:[proposal(name,set,number,'name and number',{finishes})]},source);
            if (finishes.length > 1) button(ctx.result,'Foil').click();
          }
          capture('Live card 1','fdn','227',['nonfoil','foil']);
          capture('Live card 2','fdn','227',['nonfoil','foil']);
          capture('Live card 3','m19','314',['foil']);
          const row = ctx.pending[0], latest = ctx.lastCapture;
          const change = ctx.list.querySelector('[data-scan-editor="copy-finish"]');
          change.click();
          const picker = pick(ctx,'Which copy of ' + name + '?');
          assert.equal(document.activeElement,picker);
          same(options(picker),['Choose a copy','Live card 1 · FDN 227 · Foil','Live card 2 · FDN 227 · Foil']);
          picker.value='0'; picker.fire('change');
          const edit = picker.parentNode;
          assert(!edit.querySelectorAll('button').some(b => b.textContent === 'Etched'));
          button(edit,'Cancel').click();
          assert.equal(document.activeElement,change); assert.equal(row.printingSuggestions[0].quantity,2);
          change.click(); const again = pick(ctx,'Which copy of ' + name + '?');
          again.value='0'; again.fire('change');
          const nonfoil = button(again.parentNode,'Non-foil'); nonfoil.click(); nonfoil.click();
          same(row.printingSuggestions.map(p=>[p.set,p.finish,p.quantity]).sort(),
            [['fdn','foil',1],['fdn','nonfoil',1],['m19','foil',1]].sort());
          same(ctx.pending.map(c=>[c.name,c.quantity]),[[name,3]]);
          assert(ctx.correctionStatus.textContent.includes('Live card 1'));
          assert(ctx.correctionStatus.textContent.includes('Non-foil'));
          assert.equal(document.activeElement,ctx.list.querySelector('[data-scan-editor="copy-finish"]'));
          assert.equal(ctx.lastCapture,latest); assert(colScanUndoCapture(ctx,latest));
          same(row.printingSuggestions.map(p=>[p.set,p.finish,p.quantity]).sort(),[['fdn','foil',1],['fdn','nonfoil',1]].sort());
        """)

    def test_correcting_storage_finish_moves_one_copy_into_the_matching_group(self):
        self.run_js("""
          const p = ELVES.proposals[0], ctx = openAuditScan({...target,mode:'section',scan:{available:true}});
          const answer = {read:{name:p.name,name_exact:true,sets:['FDN'],numbers:['227']},
            proposals:[{...p,finishes:['nonfoil','foil']}]};
          ctx.stackFinish.value='nonfoil';
          drawScanResult(ctx,answer,'Photo 1'); drawScanResult(ctx,answer,'Photo 2');
          ctx.stackFinish.value='foil'; drawScanResult(ctx,answer,'Photo 3');
          const [regular,foil] = ctx.pending, from = ctx.editors.get(regular);
          assert(from.querySelector('.col-scan-what').textContent.includes('Non-foil'));
          const editions = from.querySelector('[aria-label="Printing for every copy in this row"]');
          assert(editions.querySelector('[data-scan-editor="printing"]')); assert(editions.querySelector('[data-scan-editor="other"]'));
          from.querySelector('[data-scan-editor="copy-finish"]').click();
          const finishPanel = from.querySelector('fieldset');
          assert(finishPanel.textContent.includes('FDN 227 · Non-foil'));
          assert(!finishPanel.querySelector('select')); assert(!finishPanel.querySelectorAll('button').some(b=>b.textContent==='Etched'));
          const change = button(finishPanel,'Foil'); change.click(); change.click();
          same(ctx.pending.map(c=>[c.finish,c.quantity]),[['nonfoil',1],['foil',2]]);
          assert(ctx.correctionStatus.textContent.includes('One copy changed to Foil.'));
          assert.equal(document.activeElement,ctx.editors.get(foil).querySelector('[data-scan-editor="copy-finish"]'));
          foot(ctx,'finish').click(); same(results[0].cards.map(c=>[c.finish,c.quantity]),[['nonfoil',1],['foil',2]]);
        """)

    def test_finish_merge_follows_the_surviving_storage_row_on_another_page(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'section',scan:{available:true}}), p = ELVES.proposals[0];
          addScanCard(ctx,{...p,finish:'foil',finishes:['nonfoil','foil']});
          for (let i=0; i<25; i++) addScanCard(ctx,proposal('Card ' + i,'tst',String(i),'name'));
          addScanCard(ctx,{...p,finish:'nonfoil',finishes:['nonfoil','foil']});
          const [destination] = ctx.pending, source = ctx.pending.at(-1);
          assert(!ctx.editors.has(destination)); const row = ctx.editors.get(source);
          row.querySelector('[data-scan-editor="copy-finish"]').click(); button(row.querySelector('fieldset'),'Foil').click();
          assert(!ctx.pending.includes(source)); assert.equal(ctx.pendingPage,0); assert.equal(destination.quantity,2);
          assert.equal(document.activeElement,ctx.editors.get(destination).querySelector('[data-scan-editor="copy-finish"]'));
        """)

    def test_retry_updates_only_the_selected_deck_copy_and_retains_incremental_footer_evidence(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'deck'}), name = 'Llanowar Elves', requests = [];
          const response = (read, how) => ({ok:true, space:'home', read:{name,name_exact:true,...read},
            proposals:[proposal(name,'fdn','227',how,{finishes:['nonfoil','foil']})]});
          const nameOnly = response({foil:true},'name');
          drawScanResult(ctx,nameOnly,'Photo 1'); drawScanResult(ctx,nameOnly,'Photo 2');
          const row = ctx.pending[0], copies = ctx.retryCopies.get(row), first = copies[0], second = copies[1];
          colScanRetryPhoto = async (_ctx, options) => { assert(options.current()); return 'newPhoto'; };
          const answers = [response({name_exact:false,sets:['FDN']},'name'),
            response({name_exact:false,sets:['FDN'],numbers:['227'],foil:true,finish_confirmed:true},'name and number')];
          apiWrite = async (path,body) => { requests.push(body); return answers.shift(); };
          await retryAuditPhoto(ctx,first,true);
          assert.equal(first.footer.set,'FDN'); assert.equal(row.quantity,2); assert.equal(row.printingSuggestions,undefined);
          button(ctx.feedback.indicators,'Read number close-up').click(); await flush();
          same(requests.map(r => r.footer), [{name,foil:true}, {name,foil:true,set:'FDN'}]);
          same(row.printingSuggestions,[{set:'fdn',collector_number:'227',finish:'foil',quantity:1}]);
          assert.equal(row.quantity,2); assert.equal(copies.length,1); assert.equal(copies[0],second);
          assert(!colScanRetryExists(ctx, first));
          await retryAuditPhoto(ctx,first,true);
          assert.equal(requests.length,2);
          // The hand count asks before removing the partial copy and its retained evidence.
          const quantity = pick(ctx, 'Copies of ' + name);
          quantity.value = '1'; quantity.fire('change');
          assert.equal(row.quantity,2); assert(colScanRetryExists(ctx,second));
          const picker = pick(ctx,'Copy of ' + name + ' to remove');
          picker.value = '1'; picker.fire('change'); button(picker.parentNode,'Remove selected copy').click();
          assert(!ctx.list.querySelector('[data-retry-copies]'));
          assert(!colScanRetryExists(ctx,second));
        """)

    def test_whole_retry_keeps_a_foil_read_for_confirmation_and_rejects_other_names_and_late_replies(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'deck'}), name = 'Llanowar Elves';
          const answer = card => ({ok:true,space:'home',read:{name:card,name_exact:true,sets:['FDN'],numbers:['227']},
            proposals:[proposal(card,'fdn','227','name and number',{finishes:['nonfoil','foil']})]});
          drawScanResult(ctx,{read:{name,name_exact:true,foil:true},proposals:[proposal(name,'fdn','227','name')]},'Photo 1');
          const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
          colScanRetryPhoto = async () => null;
          apiWrite = () => assert.fail('Cancel must not submit a photo');
          await retryAuditPhoto(ctx,entry,false);
          colScanRetryPhoto = async () => 'jpeg';
          apiWrite = async () => answer('Forest');
          await retryAuditPhoto(ctx,entry,false);
          assert(ctx.message.textContent.includes('Forest') && ctx.message.textContent.includes(name));
          same(ctx.pending,[{name,quantity:1}]);
          let done, signal;
          apiWrite = (_path,_body,_method,options) => { signal = options.signal; return new Promise(r => {done=r;}); };
          const interrupted = retryAuditPhoto(ctx,entry,false); await flush();
          document.hidden = true; document.fire('visibilitychange');
          assert(signal.aborted);
          document.hidden = false; done(answer(name)); await interrupted;
          same(ctx.pending,[{name,quantity:1}]);
          apiWrite = async () => answer(name);
          await retryAuditPhoto(ctx,entry,false);
          same(row.printingSuggestions,[{set:'fdn',collector_number:'227',finish:'',quantity:1}]);
          assert(colScanRetryExists(ctx,entry));
          button(ctx.result,'Foil').click();
          same(row.printingSuggestions,[{set:'fdn',collector_number:'227',finish:'foil',quantity:1}]);
        """)

    def test_section_retry_replaces_the_original_review_entry_and_uses_its_stack_finish(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'section'}), name = 'Forest';
          const partial = {read:{name,name_exact:true,numbers:['1']},
            proposals:[proposal(name,'abc','1','name',{finishes:['nonfoil','foil']})]};
          drawScanResult(ctx,partial,'Photo 1');
          drawScanResult(ctx,partial,'Photo 2');
          const second = ctx.unsure[1], id = ctx.unsure[0].id;
          ctx.stackFinish.value = 'foil';
          colScanRetryPhoto = async () => 'jpeg';
          apiWrite = async (_path,body) => {
            same(body.footer,{name,number:'1'});
            return {ok:true,space:'home',read:{name,name_exact:false,sets:['ABC'],numbers:['1']},
              proposals:[proposal(name,'abc','1','name and number',{finishes:['nonfoil','foil']})]};
          };
          button(ctx.checkList,'Read set close-up').click(); await flush();
          assert.equal(ctx.unsure.length,2); assert.equal(ctx.unsure[0].id,id); assert.equal(ctx.unsure[1],second);
          assert(ctx.unsure[0].needsFinish); same(ctx.pending,[]);
          const pickFinish = ctx.result.querySelectorAll('.col-scan-pick').find(b => b.textContent.includes('Non-foil'));
          pickFinish.click(); pickFinish.click();
          same(ctx.pending.map(c=>[c.name,c.finish,c.quantity]),[[name,'nonfoil',1]]);
          same(ctx.unsure,[second]);
        """)

    def test_retries_clear_disputed_marks_and_leave_the_finish_for_review(self):
        self.run_js("""
          const name = 'Llanowar Elves', p = proposal(name,'fdn','227','name',{finishes:['nonfoil','foil']});
          const first = {read:{name,name_exact:true,foil:true,language:'en'},proposals:[{...p,language:'en'}]};
          const settled = {ok:true,space:'home',read:{name,name_exact:true,sets:['FDN'],numbers:['227'],foil:false,language:''},
            proposals:[{...p,how:'name and number'}]};
          colScanRetryPhoto = async () => 'jpeg';
          for (const mode of ['deck','section']) {
            const ctx = openAuditScan({...target,mode});
            drawScanResult(ctx,first,'Photo 1');
            const entry = mode === 'deck' ? ctx.retryCopies.get(ctx.pending[0])[0] : ctx.unsure[0];
            same(entry.footer,{name,foil:true,language:'en'});
            apiWrite = async () => ({...settled,read:{...settled.read,foil_conflict:true,language_conflict:true}});
            await retryAuditPhoto(ctx,entry,false);
            const pending = mode === 'deck' ? entry : ctx.unsure[0];
            same(pending.footer,{name,set:'FDN',number:'227'});
            apiWrite = async () => settled;
            await retryAuditPhoto(ctx,pending,false);
            if (mode === 'deck') same(ctx.pending[0].printingSuggestions,[{set:'fdn',collector_number:'227',finish:'',quantity:1}]);
            else {
              assert(ctx.unsure[0].needsFinish); assert.equal(ctx.unsure[0].foil,false);
              assert.equal(ctx.unsure[0].language,''); same(ctx.pending,[]);
            }
            ctx.sheet.close();
          }
          const waiting = openAuditScan({...target,mode:'section'});
          drawScanResult(waiting,first,'Photo 1');
          const [entry] = waiting.unsure;
          assert.equal(entry.proposals[0].finish,'');
          apiWrite = async () => ({ok:true,space:'home',read:{name,name_exact:true,foil_conflict:true,language_conflict:true},
            proposals:[p]});
          await retryAuditPhoto(waiting,entry,false);
          same(entry.footer,{name}); assert.equal(entry.proposals[0].finish,''); assert.equal(entry.proposals[0].language,'');
          assert(waiting.checkList.querySelectorAll('.col-scan-pick').some(b => b.textContent.includes('Non-foil')));
        """)

    def test_confirming_an_uncertain_name_makes_that_copy_eligible_for_a_set_closeup(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'deck'});
          drawScanResult(ctx,{read:{name:'Forest',name_exact:false,numbers:['99']},
            proposals:[proposal('Forest','fdn','99','name')]},'Photo 1');
          button(ctx.result,'Forest').click();
          const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
          same(entry.footer,{name:'Forest'}); // The original fuzzy proposal cannot establish the number.
          assert.equal(entry.source,'Photo 1'); assert(button(ctx.feedback.indicators,'Read set close-up'));
          button(ctx.result,'Correct this scan').click();
          assert(!colScanRetryExists(ctx,entry)); same(ctx.pending,[]);
          assert.equal(ctx.unsure.length,1); assert(!button(ctx.feedback.indicators,'Read set close-up'));
        """)

    def test_a_whole_card_retry_reading_another_edition_of_the_same_name_requires_a_choice(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'deck'}), name = 'Llanowar Elves';
          drawScanResult(ctx,{read:{name,name_exact:true,sets:['FDN']},
            proposals:[proposal(name,'fdn','227','name')]},'Live card 2');
          const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
          colScanRetryPhoto = async () => 'jpeg';
          apiWrite = async () => ({ok:true,space:'home',read:{name,name_exact:true,sets:['M19'],numbers:['314']},
            proposals:[proposal(name,'m19','314','name and number',{finishes:['nonfoil']})]});
          await retryAuditPhoto(ctx,entry,false);
          same(ctx.pending,[{name,quantity:1}]); assert.equal(entry.footer.set,'FDN');
          assert(ctx.message.textContent.includes('M19 (previously FDN)'));
          assert(button(ctx.result,'Choose printing')); assert(colScanRetryExists(ctx,entry));
        """)

    def test_reference_retry_checks_the_first_photos_other_detail_against_the_printed_footer(self):
        self.run_js("""
          const name = 'Llanowar Elves', reference = proposal(name,'pabc','12p','collector detail and reference',
            {finishes:['foil'],footer_codes:['abc'],footer_number:'12'});
          colScanRetryPhoto = async () => 'jpeg';
          for (const [oldRead, retryRead, conflict] of [
              [{sets:['OLD']},{numbers:['12']},true], [{numbers:['99']},{sets:['ABC']},true],
              [{sets:['ABC']},{numbers:['12']},false], [{numbers:['12']},{sets:['ABC']},false]]) {
            const ctx = openAuditScan({...target,mode:'deck'});
            drawScanResult(ctx,{read:{name,name_exact:true,...oldRead},proposals:[{...reference,how:'name'}]},'Photo 1');
            const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
            apiWrite = async () => ({ok:true,space:'home',read:{name,name_exact:true,...retryRead},proposals:[reference]});
            await retryAuditPhoto(ctx,entry,false);
            assert.equal(ctx.pending.length,1); assert.equal(row.quantity,1);
            if (conflict) {
              assert.equal(row.printingSuggestions,undefined); assert(colScanRetryExists(ctx,entry));
              assert(ctx.message.textContent.includes('disagrees with the earlier'));
            } else {
              same(row.printingSuggestions,[{set:'pabc',collector_number:'12p',finish:'foil',quantity:1}]);
              assert(!colScanRetryExists(ctx,entry));
            }
            ctx.sheet.close();
          }
          const section = openAuditScan({...target,mode:'section'});
          assert.equal(drawScanResult(section,{read:{name,name_exact:true,sets:['ABC'],numbers:['12']},
            proposals:[{...reference,how:'name and number'}]},'Photo 1'),'added');
          same(section.pending.map(p=>[p.set,p.collector_number]),[['pabc','12p']]);
        """)

    def test_scan_feedback_distinguishes_counting_a_name_from_identifying_the_physical_copy(self):
        self.run_js("""
          const tones = [];
          window.AudioContext = class {
            state = 'running'; currentTime = 0;
            createOscillator() { return {frequency:{},connect(){},disconnect(){},
              start(){tones.push(this.frequency.value);}, stop(){this.onended();}}; }
            createGain() {return {gain:{setValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){},disconnect(){}};}
            close() { return Promise.resolve(); }
          };
          const ctx = openAuditScan({...target, mode:'deck'});
          const name = 'Llanowar Elves';
          async function check(proposals, read, state, words, notes) {
            tones.length = 0;
            apiWrite = async () => ({ok:true, space:'home', proposals, read});
            await shoot(ctx);
            const banner = ctx.feedback.element.querySelector('.col-scan-outcome');
            assert.equal(banner.dataset.state, state, banner.textContent);
            assert.equal(banner.getAttribute('aria-atomic'), 'true');
            for (const phrase of words) assert(banner.textContent.includes(phrase), banner.textContent);
            same(tones, [640, ...notes]);
          }
          const p = proposal(name,'fdn','227','name and number',{finishes:['nonfoil','foil']});
          const read = {name, name_exact:true, sets:['FDN'], numbers:['227']};
          await check([p], {...read,sets:[]}, 'partial', ['Partial scan','Counted Llanowar Elves','Number read as 227','set code'], [620,390]);
          await check([p], read, 'partial', ['FDN 227','Choose the finish'], [620,390]);
          await check([p], {...read,foil:true}, 'partial', ['FDN 227','Choose the finish'], [620,390]);
          await check([p], {...read,foil:true,finish_confirmed:true}, 'added', ['Card counted','FDN 227','Foil'], [660,990]);
          await check([], null, 'failed', ['Scan failed','No card identified'], [240,240,240]);
          assert.equal(ctx.pending[0].quantity, 4);
        """)

    def test_live_finish_choice_survives_a_later_count_and_resumes_the_same_camera(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'section'});
          const exact = (name, finishes) => ({ok:true,space:'home',read:{name,name_exact:true,sets:['ABC'],numbers:['12']},
            proposals:[proposal(name,'abc','12','name and number',{finishes})]});
          const answers = [exact('Forest',['nonfoil','foil']),exact('Mountain',['nonfoil'])];
          apiWrite = async () => answers.shift();
          await start(ctx);
          await frames(card,12);
          assert.equal(ctx.cameraReview.entry, ctx.unsure[0], 'The missing finish prompts immediately');
          assert(ctx.cameraReview.panel.querySelectorAll('.col-scan-pick').some(b => b.textContent.includes('Non-foil')));
          await frames(mat,6); await frames(card,12);
          assert.equal(encoded.length,1,'An open finish prompt pauses capture');
          foot(ctx,'camera').click(); await flush();
          await frames(mat,6); await frames(card,12);
          assert(!ctx.live.element.querySelector('.col-scan-live-review'), 'The earlier finish is not a correction for card 2.');
          assert(ctx.live.element.querySelector('.col-scan-outcome').textContent.includes('Card counted · Live card 2'));
          ctx.trayButton.click(); await flush();
          assert(ctx.cameraReview.panel.textContent.includes('Choose finish'));
          button(ctx.cameraReview.panel,'Check Live card 1 · Forest').click(); await flush();
          const panel = ctx.cameraReview.panel;
          assert(!ctx.workspace.hidden && ctx.live.element.contains(panel) && !ctx.live.previewSlot.hidden);
          assert(panel.textContent.includes('Forest') && panel.textContent.includes('Choose finish'));
          assert.equal(hardware.track.stops,0);
          const foilChoice = panel.querySelectorAll('.col-scan-pick').find(b => b.textContent.includes('Foil') && !b.textContent.includes('Non-foil'));
          foilChoice.click(); await flush();
          assert.equal(ctx.unsure.length,0); assert(ctx.cameraReview.batchPanel);
          foot(ctx,'camera').click(); await flush();
          assert(!ctx.cameraReview); assert(!ctx.workspace.hidden);
          assert.equal(hardware.track.stops,0); assert(ctx.live.active);
          same(ctx.pending.map(p=>[p.name,p.quantity,p.finish]),[['Mountain',1,'nonfoil'],['Forest',1,'foil']]);
          await frames(card,15);
          assert.equal(encoded.length,2,'The card in the guide during review is not counted again.');
        """)

    def test_camera_review_drains_captures_preserves_identity_and_invalidates_a_late_name_lookup(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let release, requests = 0;
          apiWrite = async () => ++requests === 1 ? GHALTA : new Promise(resolve => {release=resolve;});
          await start(ctx); await frames(card,12);
          const first = ctx.unsure[0];
          assert.equal(ctx.cameraReview.entry,first);
          foot(ctx,'camera').click(); await flush();
          await frames(mat,6); await frames(card,12);
          ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          assert(!ctx.workspace.hidden,'The queued read finishes before review opens');
          release(GHALTA); await flush();
          assert.equal(ctx.cameraReview.entry,first);
          assert(ctx.cameraReview.panel.contains(ctx.typed));
          let finishLookup;
          api = async () => new Promise(resolve=>{finishLookup=resolve;});
          ctx.name.value='Forest';
          const lookup = findScanName(ctx); await flush();
          foot(ctx,'camera').click();
          finishLookup({name:'Forest',printings:[{set:'abc',collector_number:'12',finishes:['nonfoil']}]}); await lookup;
          assert.equal(ctx.unsure.length,2);
          assert.equal(ctx.cameraReview.entry,ctx.unsure[1], 'The second correction waits for the first editor to close');
          assert.equal(ctx.pending.length,0);
          assert(!ctx.result.textContent.includes('Forest'));
          foot(ctx,'camera').click(); await flush();
          assert(!ctx.cameraReview && ctx.live.active);
          assert(ctx.trayButton.textContent.includes('2 to check')); ctx.trayButton.click(); await flush();
          button(ctx.cameraReview.panel,'Check Live card 1').click(); await flush();
          const chosen = ctx.cameraReview.entry;
          foot(ctx,'discard-scan').click();
          assert.equal(ctx.unsure.length,1); assert(!ctx.unsure.includes(chosen)); assert(ctx.live.active);
        """)

    def test_live_retry_replaces_one_copy_without_opening_the_tray_for_intake_or_storage(self):
        self.run_js("""
          for (const audit of [false,true]) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = audit ? openAuditScan({...target,mode:'section'}) : openScanSheet(draw());
            let requests = 0;
            apiWrite = async (_path, body) => {
              assert.equal(Boolean(body.audit), audit);
              if (++requests === 1) return {ok:true,space:'home',proposals:[]};
              return {...ELVES,read:{name:'Llanowar Elves',name_exact:true,sets:['FDN'],numbers:['227']},
                proposals:[{...ELVES.proposals[0],finishes:['nonfoil']}]};
            };
            await start(ctx); await frames(card,12);
            const entry = ctx.unsure[0], capture = ctx.lastCapture;
            assert.equal(ctx.cameraReview.entry,entry);
            colScanRetryPhoto = async (_ctx, options) => {
              assert(options.borrowed.stream && options.current());
              assert(!ctx.cameraReview && !ctx.workspace.hidden);
              assert.equal(options.source, entry.source);
              return null;
            };
            button(ctx.cameraReview.panel,'Retry card').click(); await flush();
            assert.equal(ctx.unsure[0],entry); assert.equal(ctx.cameraReview.entry,entry); assert.equal(requests,1);
            colScanRetryPhoto = async () => 'replacement';
            button(ctx.cameraReview.panel,'Retry card').click(); await flush();
            assert.equal(requests,2);
            assert(ctx.live.active && !ctx.cameraReview && ctx.lastCapture === capture);
            assert.equal(ctx.unsure.length,0);
            same(ctx.pending.map(r=>[r.name,r.quantity]),[['Llanowar Elves',1]]);
            await frames(card,12); assert.equal(requests,2);
            ctx.sheet.close();
          }
        """)

    def test_section_missing_fields_are_named_without_counting_an_inferred_set(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'section'});
          const name = 'Llanowar Elves';
          const p = proposal(name,'fdn','227','name and number',{finishes:['nonfoil']});
          let read = {name, name_exact:true, sets:[], numbers:['227']};
          apiWrite = async () => ({ok:true,space:'home',read,proposals:[p]});
          await shoot(ctx);
          const banner = ctx.feedback.element.querySelector('.col-scan-outcome');
          assert.equal(banner.dataset.state, 'partial');
          assert(banner.textContent.includes('set code')); assert(!banner.textContent.includes('collector number'));
          assert.equal(ctx.pending.length, 0);
          read = {...read, sets:['FDN'], numbers:[]}; await shoot(ctx);
          assert(banner.textContent.includes('collector number')); assert(banner.textContent.includes('Set read as FDN'));
          assert(!banner.textContent.includes('set code'));
          read.numbers=['227']; await shoot(ctx);
          assert.equal(banner.dataset.state, 'added');
          assert(banner.textContent.includes('Non-foil'));
          assert.equal(ctx.pending[0].quantity,1);
        """)

    def test_optional_deck_printing_picker_and_name_correction_keep_camera_running(self):
        self.run_js("""
          const ctx = openAuditScan({...target,mode:'deck'}), name='Forest';
          apiWrite = async () => ({ok:true,space:'home',read:{name,name_exact:true},
            proposals:[proposal(name,'abc','12','name',{finishes:['nonfoil','foil']})]});
          api = async () => ({name,printings:[{set:'abc',collector_number:'12',finishes:['nonfoil','foil']}]});
          await start(ctx); await frames(card,12);
          const openCheck = async () => {
            assert(!ctx.cameraReview, 'An optional deck printing can be checked later');
            ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
          };
          await openCheck();
          const panel = ctx.cameraReview.panel;
          const printing = panel.querySelector('.col-scan-printing-tile');
          printing.click();
          button(panel,'Change printing').click();
          assert(ctx.cameraReview.panel === panel && ctx.live.active && !ctx.picking);
          printing.click();
          button(panel,'Foil').click(); await flush();
          assert(!ctx.cameraReview && ctx.live.active);
          same(ctx.pending[0].printingSuggestions,[{set:'abc',collector_number:'12',finish:'foil',quantity:1}]);
          await frames(mat,6); await frames(card,12); await openCheck();
          button(ctx.cameraReview.panel,'Correct this scan').click(); await flush();
          assert(ctx.cameraReview.panel.contains(ctx.name)); assert(!ctx.typed.hidden);
          assert.equal(ctx.typed.parentNode,ctx.cameraReview.panel);
          api=async () => ({name:'Mountain',printings:[{set:'abc',collector_number:'13',finishes:['nonfoil']}]});
          ctx.name.value='Mountain'; await findScanName(ctx);
          ctx.result.querySelector('.col-scan-pick').click(); await flush();
          assert(!ctx.cameraReview && ctx.live.active); assert.equal(hardware.track.stops,0);
          same(ctx.pending.map(c=>[c.name,c.quantity]),[['Forest',1],['Mountain',1]]);
        """)

    def test_live_count_reports_its_outstanding_checks_alongside_counted_cards(self):
        self.run_js("""
          const ctx = openAuditScan(target), calls = [], replies = [ELVES, ELVES, GHALTA];
          apiWrite = async (path, body) => { calls.push([path, body.space]); return replies.shift(); };
          await start(ctx);
          for (let presentation = 0; presentation < 3; presentation++) {
            await frames(card, 12);
            await frames(mat, 6);
          }
          assert.equal(ctx.cameraReview.entry.source,'Live card 3');
          foot(ctx,'camera').click(); await flush();
          assert.equal(foot(ctx, 'finish'), null);
          clickText(ctx.sheet.body, 'Stop camera');
          assert(hardware.track.stops > 0);
          assert.equal(foot(ctx, 'download'), null);
          foot(ctx, 'finish').click();
          assert.equal(results.length, 1);
          same(results[0].cards.map(row => [row.name, row.quantity]), [['Llanowar Elves', 2]]);
          assert.equal(results[0].skipped, 1);
          assert(!ctx.sheet.closed);
          same(calls, Array(3).fill(['/api/collection/scan', 'home']));
          results[0].cards[0].choices[0].set = 'changed';
          assert.equal(ctx.pending[0].choices[0].set, 'fdn');
          drawScanFoot(ctx);
          assert(foot(ctx, 'result'));
          ctx.name.value = 'Llanowar Elves';
          api = () => { throw new Error('No lookup during report'); };
          await findScanName(ctx);
          await scanPhoto(ctx, {});
          assert.equal(calls.length, 3);
          ctx.auditReview = false; drawScanFoot(ctx);
          assert(foot(ctx, 'finish'));
        """)

    def test_empty_and_manual_audits_can_finish_on_a_server_without_ocr(self):
        self.run_js("""
          let manual = false;
          const ctx = openAuditScan({...target, scan: {available: false},
            manualDescription: () => manual ? 'Discard your hand count?' : ''});
          assert(!ctx.live && !ctx.grid);
          assert(ctx.sheet.body.textContent.includes("type each card's name"));
          foot(ctx, 'finish').click();
          same(results[0], {cards: [], skipped: 0});
          ctx.auditReview = false; drawScanFoot(ctx);
          manual = true;
          foot(ctx, 'cancel').click();
          assert(ctx.sheet.dialog.textContent.includes('Discard your hand count?'));
          button(ctx.sheet.dialog, 'Keep scanning').click();
          ctx.name.value = 'Llanowar Elves';
          api = async () => ({name: 'Llanowar Elves', printings: [
            {set: 'fdn', set_name: 'Foundations', collector_number: '227', finishes: ['nonfoil', 'foil']} ]});
          await findScanName(ctx);
          ctx.result.querySelector('button').click();
          const finish = foot(ctx, 'finish');
          const count = pick(ctx, 'Copies of Llanowar Elves');
          count.value = '3'; count.fire('change');
          assert.equal(foot(ctx, 'finish'), finish, 'Quantity blur keeps the pressed Finish button mounted');
          finish.click();
          same(results[1].cards.map(row => [row.set, row.quantity]), [['fdn', 3]]);
        """)

    def test_capture_and_completion_stay_with_the_original_audit_owner(self):
        self.run_js("""
          assert.equal(openAuditScan({...target, space: 'user2'}), null);
          const ctx = openAuditScan(target), calls = [];
          let resolve, signal;
          apiWrite = (path, body, method, options) => {
            calls.push(path); signal = options.signal; return new Promise(r => { resolve = r; });
          };
          await start(ctx); await frames(card, 12);
          assert.equal(calls.length, 1);
          current = false;
          await frames(card, 6);
          assert(signal.aborted);
          assert(hardware.track.stops > 0);
          resolve(ELVES); await flush();
          same(ctx.pending, []);
          current = true;
          const finish = foot(ctx, 'finish');
          const hash = location.hash;
          location.hash = '#/other'; finish?.click(); reviewScan(ctx);
          location.hash = hash; state.profile = PROFILES[1]; finish?.click(); reviewScan(ctx);
          assert.equal(results.length, 0);
          state.profile = PROFILES[0]; ctx.sheet.close(); finish?.click(); reviewScan(ctx);
          assert.equal(results.length, 0);
          same(calls, ['/api/collection/scan']);
        """)

    def test_confirmed_art_and_footer_count_a_printing_but_reprints_with_shared_footers_do_not(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'deck'});
          const name = 'Llanowar Elves', read = {sets:['FON'],numbers:['227']};
          const exact = proposal(name, 'fdn', '227', 'art and number', {finishes:['nonfoil']});
          assert.equal(drawScanResult(ctx, {read,proposals:[exact]}), 'added');
          assert(ctx.message.textContent.includes('FDN 227'));
          assert(ctx.list.textContent.includes('1 × FDN 227'));
          const reprint = proposal(name, 'plst', 'FDN-227', 'name and number', {finishes:['nonfoil']});
          assert.equal(drawScanResult(ctx, {read,proposals:[exact,reprint]}), 'added');
          assert(ctx.message.textContent.includes('printing unread'));
          assert.equal(ctx.pending[0].quantity, 2);
          assert.equal(ctx.pending[0].printingSuggestions[0].quantity, 1);
          ctx.sheet.close();
          const intake = openScanSheet(draw());
          assert.equal(drawScanResult(intake, {read,proposals:[exact,reprint]}), 'review');
          same(intake.pending, []);
          assert.equal(drawScanResult(intake, {read,proposals:[exact]}), 'added');
        """)

    def test_shared_footer_asks_storage_for_finish_and_keeps_the_deck_stamp_hint(self):
        self.run_js("""
          const name = 'Llanowar Elves', stamp = 'Look for the prerelease stamp on the card.';
          const read = {name, name_exact:true, sets:['FDN'], numbers:['227']};
          const base = proposal(name,'fdn','227','name and number',{finishes:['nonfoil','foil']});
          const promo = proposal(name,'pfdn','227s','name and number',{finishes:['foil']});
          const answer = {ok:true,space:'home',read,proposals:[base,promo],stamp_check:stamp};
          for (const mode of ['section','deck']) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = openAuditScan({...target,mode,scan:{available:true}});
            apiWrite = async () => answer;
            await start(ctx); await frames(card,12);
            const needed = mode === 'section';
            assert.equal(ctx.unsure.length, Number(needed), mode + ' required reviews');
            assert.equal(ctx.pending.length, Number(!needed), mode + ' counted cards');
            if (needed) {
              assert(/finish/i.test(ctx.feedback.outcome.textContent));
              assert(!ctx.feedback.outcome.textContent.includes(stamp));
              assert(ctx.result.textContent.includes('Which finish does this copy have?'));
              assert.equal(ctx.message.textContent,name);
              const group = ctx.cameraReview.panel.querySelector('[aria-label="Finish of this copy"]');
              button(group,'Foil').click();
              assert(group.parentNode.querySelector('[role="status"]').textContent.includes(stamp));
              same(ctx.pending,[]);
            } else {
              assert(ctx.feedback.outcome.textContent.includes(stamp));
              ctx.live.element.querySelector('.col-scan-live-review').click(); await flush();
              assert(ctx.cameraReview.panel.textContent.includes(stamp));
            }
            ctx.sheet.close();
          }
        """)

    def test_shared_art_and_footer_offer_finish_before_a_stamp_check(self):
        self.run_js("""
          const name = 'Llanowar Elves', stamp = 'Check the artwork for a prerelease date stamp.';
          const base = proposal(name,'fdn','227','art and number',{finishes:['nonfoil','foil']});
          const promo = proposal(name,'pfdn','227s','art and number',{finishes:['foil']});
          const answer = {ok:true,space:'home',read:{sets:['FDN'],numbers:['227']},
            visual:{confidence:'strong',names:[name]},proposals:[base,promo],stamp_check:stamp};
          const ctx = openAuditScan({...target,mode:'section',scan:{available:true}});
          apiWrite = async () => answer;
          await start(ctx); await frames(card,12);
          same(ctx.pending, []);
          assert(/finish/i.test(ctx.feedback.outcome.textContent));
          assert(!ctx.feedback.outcome.textContent.includes(stamp));
          assert.equal(ctx.unsure[0].footer.name, name);
          assert(!ctx.unsure[0].proposals.some(p => p.how === 'illustration'));
          assert(ctx.result.textContent.includes('Which finish does this copy have?'));
          assert.equal(ctx.message.textContent,name);
          const group = ctx.cameraReview.panel.querySelector('[aria-label="Finish of this copy"]');
          button(group,'Foil').click();
          assert(group.parentNode.querySelector('[role="status"]').textContent.includes(stamp));
          same(ctx.pending,[]);
          assert(ctx.typed.hidden);
          for (const change of [{name_conflict:true},{frame_conflict:true},{collector_conflict:true},
              {proposals:[base,{...promo,canonical_name:'Elvish Mystic',name:'Elvish Mystic'}]}])
            assert.equal(colScanStampedName({...answer,...change}), '');
        """)

    def test_partial_footer_and_confirmed_reference_settle_the_printing_across_scan_modes(self):
        self.run_js("""
          const name = 'Llanowar Elves', how = 'collector detail and reference';
          const p = proposal(name, 'fdn', '227', how, {finishes:['nonfoil','foil']});
          const answer = {read:{name,name_exact:true,sets:['FDN'],numbers:[]}, proposals:[p]};
          const numberOnly = {...answer,read:{name,name_exact:true,sets:[],numbers:['227']}};
          const deck = openAuditScan({...target,mode:'deck',scan:{available:true}});
          assert.equal(drawScanResult(deck,answer), 'added');
          const counted = deck.pending[0];
          same(counted.printingSuggestions.map(p=>[p.set,p.collector_number,p.finish]), [['fdn','227','']]);
          const [copy] = deck.retryCopies.get(counted);
          same(copy.footer,{name,set:'FDN'});
          assert.equal(colScanReadFeedback(deck,answer,'added','Photo 1').status,'partial');
          deck.sheet.close();
          const section = openAuditScan({...target,mode:'section',rows:[{name,set:'old',collector_number:'5',finish:'foil'}]});
          assert.equal(drawScanResult(section,numberOnly), 'review');
          assert(section.unsure[0].needsFinish);
          same(section.unsure[0].footer,{name,number:'227'});
          assert(section.result.textContent.includes('Choose its finish.'));
          assert(!section.result.textContent.includes('OLD 5'));
          section.stackFinish.value='foil';
          assert.equal(drawScanResult(section,numberOnly), 'added');
          same(section.pending.map(p=>[p.set,p.finish]),[['fdn','foil']]);
          assert(!section.checkList.textContent.includes('OLD 5'));
          section.sheet.close();
          const intake = openScanSheet(draw());
          assert.equal(drawScanResult(intake,answer), 'review');
          assert(intake.unsure[0].needsFinish);
          intake.result.querySelectorAll('.col-scan-pick').find(button => button.textContent.includes('Non-foil')).click();
          const shared = {...p,set:'plst',collector_number:'FDN-227'};
          for (const uncertain of [{...answer,proposals:[p,shared]}, {...answer,frame_conflict:true},
               {...answer,read:{...answer.read,sets:[]}}, {...answer,read:{...answer.read,sets:['FDN','M19']}}])
            assert.equal(drawScanResult(intake,uncertain), 'review');
          assert.equal(intake.pending[0].quantity, 1);
        """)

    def test_section_offers_expected_edition_and_art_for_confirmation_after_name_only_read(self):
        self.run_js("""
          const name = 'Llanowar Elves', expected = {name,set:'old',collector_number:'3'};
          const ctx = openAuditScan({...target, mode:'section', rows:['nonfoil','foil'].map(finish => ({...expected,finish}))});
          const alternative = proposal(name, 'fdn', '227', 'name', {similar_art:true,img_small:'/img/fdn/227/small',finishes:['nonfoil']});
          const answer = {read:{name,name_exact:true},proposals:[alternative]};
          assert.equal(drawScanResult(ctx, answer), 'review');
          assert.equal(ctx.result.querySelector('img').getAttribute('src'), '/img/fdn/227/small');
          assert(ctx.result.textContent.includes('Similar art'));
          assert(ctx.result.textContent.includes('OLD 3'));
          assert(ctx.result.textContent.includes('Recorded in this section'));
          const choices = [...ctx.result.querySelectorAll('.col-scan-pick')];
          const recorded = choices.filter(node => node.textContent.includes('OLD 3'));
          assert.equal(recorded.length, 2);
          recorded.find(node => node.textContent.includes('Foil')).click();
          same(ctx.pending.map(p => [p.set,p.finish,p.quantity]), [['old','foil',1]]);
        """)

    def test_single_photo_failure_after_capture_is_retained_for_audit_review(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'deck'});
          apiWrite = async () => { throw new ApiError(429,'Scanner is busy'); };
          await shoot(ctx);
          assert(ctx.feedback.element.textContent.includes('Photo 1 captured'));
          assert(ctx.feedback.element.textContent.includes('Scan failed'));
          assert.equal(ctx.unsure[0].source, 'Photo 1');
          foot(ctx,'finish').click();
          assert.equal(ctx.unsure[0].source,'Photo 1');
          same(results[0], {cards:[],skipped:1});
        """)

    def test_deck_counts_confirmed_names_across_printings_and_can_correct_one_copy(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const forest = {read: {name: 'Forest', name_exact: true}, proposals: [
            proposal('Forest // Forest', 'rex', '1', 'name', {canonical_name: 'Forest'}),
            proposal('Forest', 'fdn', '2', 'name', {canonical_name: 'Forest'})]};
          assert.equal(drawScanResult(ctx, forest), 'added');
          assert.equal(drawScanResult(ctx, forest), 'added');
          same(ctx.pending, [{name: 'Forest', quantity: 2}]);
          assert(!ctx.list.querySelector('select'));
          assert(!ctx.list.textContent.includes('REX'));
          foot(ctx, 'finish').click();
          ctx.auditReview = false; drawScanFoot(ctx);
          button(ctx.result, 'Correct this scan').click();
          same(ctx.pending, [{name: 'Forest', quantity: 1}]);
          assert.equal(ctx.unsure.length, 1);
          ctx.name.value = 'Island';
          api = async () => ({name: 'Island', printings: [
            {set: 'fdn', collector_number: '3', finishes: ['nonfoil']},
            {set: 'eld', collector_number: '4', finishes: ['nonfoil']} ]});
          await findScanName(ctx);
          button(ctx.result, 'Island').click();
          assert.equal(ctx.unsure.length, 0);
          same(ctx.pending, [{name: 'Forest', quantity: 1}, {name: 'Island', quantity: 1}]);
          const dfc = {proposals: [proposal('Day // Night', 'mid', '21', 'name and number',
            {canonical_name: 'Day // Night'})]};
          assert.equal(drawScanResult(ctx, dfc), 'added');
          assert.equal(ctx.pending[2].name, 'Day // Night');
        """)

    def test_deck_refuses_fuzzy_name_number_only_and_conflicts_beyond_display_limit(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const base = {read: {name: 'Forest', name_exact: false}, proposals: [proposal('Forest', 'fdn', '1', 'name')]};
          assert.equal(drawScanResult(ctx, base), 'review');
          assert.equal(drawScanResult(ctx, {proposals: [proposal('Forest', 'eld', '4', 'number')]}), 'review');
          const many = Array.from({length: 12}, (_, i) => proposal('Forest', 'eld', String(i), 'name'));
          many.push(proposal('Island', 'fdn', '1', 'number'));
          assert.equal(drawScanResult(ctx, {read: {name: 'Forest', name_exact: true}, proposals: many}), 'review');
          same(ctx.pending, []);
          assert.equal(ctx.result.querySelectorAll('.col-scan-pick').length, 2);
          button(ctx.result, 'Island').click();
          same(ctx.pending, [{name: 'Island', quantity: 1}]);
          assert.equal(ctx.unsure.length, 2);
        """)

    def test_choose_printing_for_one_counted_copy_from_similar_art_or_the_full_picker(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const cardName = 'Forest';
          const forest = {read: {name: cardName, name_exact: true}, proposals: [
            proposal(cardName, 'abc', '9', 'name', {similar_art: true, finishes: ['nonfoil', 'foil']}),
            proposal(cardName, 'xyz', '8', 'name', {similar_art: true, finishes: ['nonfoil']})]};
          drawScanResult(ctx, forest); drawScanResult(ctx, forest);
          const compare = ctx.result.querySelector('details');
          compare.open = true; compare.setAttribute('open', ''); compare.fire('toggle');
          ctx.result.querySelector('[aria-label="ABC 9 Foil"]').click();
          same(ctx.pending[0].printingSuggestions, [{set:'abc', collector_number:'9', finish:'foil', quantity:1}]);
          pickPrinting = async (name, opts) => {
            assert.equal(name, cardName); assert.equal(opts.current.finish, 'foil'); assert(!opts.preferredFinish);
            return {set:'xyz', number:'8', finish:'nonfoil'};
          };
          button(ctx.result, 'Choose printing').click(); await flush();
          assert.equal(ctx.pending[0].quantity, 2);
          same(ctx.pending[0].printingSuggestions, [{set:'xyz', collector_number:'8', finish:'nonfoil', quantity:1}]);
          button(ctx.result, 'Correct this scan').click();
          assert.equal(ctx.pending[0].quantity, 1); same(ctx.pending[0].printingSuggestions, []);
          assert.equal(ctx.unsure.length, 1);
        """)

    def test_printing_picker_cannot_apply_to_a_different_scan_or_viewer(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const forest = {read: {name: 'Forest', name_exact: true}, proposals: [proposal('Forest','abc','9','name')]};
          drawScanResult(ctx, forest);
          let resolve; pickPrinting = () => new Promise(r => { resolve = r; });
          button(ctx.result, 'Choose printing').click();
          current = false;
          resolve({set:'abc', number:'9', finish:'foil'}); await flush();
          same(ctx.pending, [{name:'Forest', quantity:1}]);
          current = true;
          button(ctx.result, 'Choose printing').click();
          drawScanResult(ctx, forest);
          resolve({set:'abc', number:'9', finish:'foil'}); await flush();
          same(ctx.pending, [{name:'Forest', quantity:2}]);
        """)

    def test_deck_carries_only_observed_printing_suggestions_with_the_name_count(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const elves = 'Llanowar Elves';
          const confirmed = (set, number, finish, finishes, foil = false) => ({
            read: {name: elves, name_exact: true, sets: [set.toUpperCase()], numbers: [number], foil},
            proposals: [proposal(elves, set, number, 'name and number', {finish, finishes})],
          });
          const foundation = confirmed('fdn', '227', 'nonfoil', ['nonfoil', 'foil']);
          const modern = confirmed('m19', '314', 'foil', ['nonfoil', 'foil'], true);
          modern.read.finish_confirmed = true;
          const suggestion = (set, collector_number, finish) => ({set, collector_number, finish, quantity: 1});
          const fdn = suggestion('fdn', '227', '');
          const m19 = suggestion('m19', '314', 'foil');
          assert.equal(drawScanResult(ctx, foundation), 'added');
          // An exact title and collector number can identify the name when the set wasn't read.
          const noSet = {...modern, read: {...modern.read, sets: []}};
          assert.equal(drawScanResult(ctx, noSet), 'added');
          assert.equal(drawScanResult(ctx, modern), 'added');
          foot(ctx, 'finish').click();
          same(results[0].cards, [{name: elves, quantity: 3, printingSuggestions: [fdn, m19]}]);
          ctx.auditReview = false; drawScanFoot(ctx);
          button(ctx.result, 'Correct this scan').click();
          same(ctx.pending, [{name: elves, quantity: 2, printingSuggestions: [fdn]}]);
          api = async () => ({name: elves, printings: [
            {set: 'm19', collector_number: '314', finishes: ['nonfoil', 'foil']} ]});
          ctx.name.value = elves;
          await findScanName(ctx);
          button(ctx.result, elves).click();
          const count = pick(ctx, 'Copies of ' + elves);
          count.value = '4'; count.fire('change');
          foot(ctx, 'finish').click();
          same(results[1].cards, [{name: elves, quantity: 4, printingSuggestions: [fdn]}]);
          same(results[0].cards, [{name: elves, quantity: 3, printingSuggestions: [fdn, m19]}]);
        """)

    def test_section_retains_canonical_names_and_printing_choices_across_report(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'section'});
          const raw = 'Forest // Forest';
          const first = proposal(raw, 'rex', '1', 'name and number', {canonical_name: 'Forest', finishes: ['nonfoil']});
          const second = proposal(raw, 'a25', '2', 'name', {canonical_name: 'Forest', finishes: ['nonfoil']});
          drawScanResult(ctx, {proposals: [first, second]});
          foot(ctx, 'finish').click();
          assert.equal(results[0].cards[0].canonical_name, 'Forest');
          assert.equal(results[0].cards[0].name, raw);
          ctx.auditReview = false; drawScanFoot(ctx);
          ctx.result.querySelector('.col-scan-pick').click();
          assert.equal(ctx.pending[0].set, 'a25');
          assert.equal(ctx.pending[0].canonical_name, 'Forest');
          drawScanResult(ctx, {read: {name: 'Forest', name_exact: true}, proposals: [{...first, how: 'name'}, second]});
          assert.equal(ctx.unsure.length, 1);
        """)

    def test_section_confirms_treatment_and_preserves_deferred_physical_choice(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'section'});
          const read = {name:'Forest', name_exact:true, numbers:['1'], sets:['rex']};
          const forest = {read, proposals:[proposal('Forest','rex','1','name and number',
            {finishes:['nonfoil','foil','etched']})]};
          assert.equal(ctx.stackFinish.value, '');
          assert.equal(drawScanResult(ctx, forest, 'Live card 1'), 'review');
          assert(ctx.message.textContent.includes('Choose its finish'));
          assert.equal(ctx.result.querySelectorAll('.col-scan-pick').length, 3);
          assert.equal(ctx.pending.length, 0);
          ctx.stackFinish.value = 'nonfoil';
          assert.equal(drawScanResult(ctx, forest, 'Live card 2'), 'added');
          const premium = {...forest, read:{...read, foil:true},
            proposals:[{...forest.proposals[0],finishes:['nonfoil','foil']}]};
          assert.equal(drawScanResult(ctx, premium, 'Live card 3'), 'review');
          const checkFinish = ctx.result.querySelectorAll('.col-scan-pick');
          assert.equal(checkFinish.length,2);
          checkFinish.find(p => p.textContent.includes('Non-foil')).click();
          ctx.stackFinish.value = '';
          const other = {...forest.proposals[0], set:'abc', finishes:['etched']};
          assert.equal(drawScanResult(ctx, {read, proposals:[other]}, 'Live card 4'), 'added');
          const chooseEtched = ctx.checkList.querySelectorAll('.col-scan-pick').find(p => p.textContent.includes('Etched'));
          assert(chooseEtched, 'The earlier mixed-stack card keeps all its choices');
          chooseEtched.click(); chooseEtched.click();
          same(ctx.pending.map(p => [p.set,p.finish,p.quantity]),
            [['rex','nonfoil',2], ['abc','etched',1], ['rex','etched',1]]);
          assert.equal(ctx.unsure.length, 0);
        """)

    def test_section_name_lookup_uses_the_finish_from_when_the_card_was_captured(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'section'});
          const printings = [{set:'fdn', collector_number:'227', finishes:['nonfoil','foil']}];
          api = async () => ({name:'Llanowar Elves', printings});
          drawScanResult(ctx, {proposals:[]}, 'Photo 1');
          ctx.stackFinish.value = 'foil';
          ctx.name.value = 'Llanowar Elves'; await findScanName(ctx);
          const choices = ctx.result.querySelectorAll('.col-scan-pick');
          assert.equal(choices.length, 2);
          choices.find(p => p.textContent.includes('Non-foil')).click();
          ctx.name.value = 'Llanowar Elves'; await findScanName(ctx);
          assert.equal(ctx.result.querySelectorAll('.col-scan-pick').length, 1);
          ctx.result.querySelector('.col-scan-pick').click();
          same(ctx.pending.map(p => [p.finish,p.quantity]), [['nonfoil',1], ['foil',1]]);
        """)

    def test_printing_search_prefers_a_declared_stack_finish_and_leaves_a_lone_foil_read_for_review(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'section'}), name = 'Forest';
          const proposals = [proposal(name, 'khc', '104', 'name', {finishes:['nonfoil','foil','etched']})];
          const preferred = [];
          pickPrinting = async (card, opts) => {
            assert.equal(card,name); preferred.push(opts.preferredFinish || ''); return null;
          };
          for (const [stack,foil] of [['etched',false],['etched',true],['',true]]) {
            ctx.stackFinish.value = stack;
            drawScanResult(ctx,{read:{name,name_exact:true,numbers:['104'],foil},proposals});
            ctx.stackFinish.value = 'nonfoil';
            button(ctx.result,'Search all printings').click(); await flush();
          }
          same(preferred,['etched','etched','']);
          same(ctx.pending,[]); assert.equal(ctx.unsure.length,3);
        """)

    def test_section_art_only_review_offers_one_tap_expected_printing_without_lookup(self):
        self.run_js("""
          const ramos = 'Ramos, Dragon Engine';
          const ctx = openAuditScan({...target, mode: 'section',
            rows: [{name: ramos, set: 'fdn', collector_number: '678', finish: 'nonfoil'}]});
          let lookups = 0;
          api = async path => {
            lookups++;
            return {name: ramos, printings: [{set: 'fdn', collector_number: '678', finishes: ['nonfoil']}]};
          };
          const artOnly = {ok: true, space: 'home', unread: false,
            read: {name: null, name_exact: false, sets: [], numbers: []},
            visual: {names: [ramos], confidence: 'strong'}, proposals: []};
          apiWrite = async () => artOnly;
          await start(ctx);
          await frames(card, 8);
          assert(ctx.cameraReview?.panel, 'Art-only capture opens focused camera review');
          const picks = [...ctx.result.querySelectorAll('.col-scan-pick')];
          assert.equal(picks.length, 1);
          assert.equal(picks[0].textContent, 'Ramos, Dragon Engine (FDN 678 · Non-foil)',
            'Expected section printing label must not duplicate the card name');
          assert(button(ctx.result, 'Other printings…'), 'Fallback lookup button stays available');
          picks[0].click(); await flush();
          assert.equal(lookups, 0, '1-tap expected pick needs zero /api/printings round-trips');
          same(ctx.pending.map(p => [p.name, p.set, p.collector_number, p.finish, p.quantity]),
            [[ramos, 'fdn', '678', 'nonfoil', 1]]);

          // Unexpected art-only card not in section rows keeps standard name lookup button.
          await frames(mat, 6);
          apiWrite = async () => ({...artOnly, visual: {names: ['Sol Ring'], confidence: 'strong'}});
          await frames(card, 8);
          const otherBtn = button(ctx.result, 'Sol Ring');
          assert(otherBtn && !button(ctx.result, 'Other printings…'),
            'Unexpected card name falls back to standard name lookup button');
          ctx.sheet.close();
        """)

    def test_ui_kit_primary_buttons_settings_heading_thumbnails_and_tile_order(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck', scan: {available: true},
            rows: [{name: 'Llanowar Elves', quantity: 2}]});
          const startBtn = button(ctx.live.element, 'Start live camera');
          const shown = node => { for (let p = node; p; p = p.parentNode) if (p.hidden) return false; return true; };
          assert(!startBtn.matches('.btn-primary'), 'Start live camera stays secondary alongside Finish audit');
          assert.equal(ctx.sheet.dialog.querySelectorAll('.btn-primary').filter(shown).length, 1);

          // Deck audit captures img_small when present and omits empty placeholder when absent.
          const withArt = {...ELVES, proposals: [{...ELVES.proposals[0], img_small: '/img/fdn-227.jpg'}]};
          drawScanResult(ctx, withArt, 'Photo 1');
          const artRow = ctx.editors.get(ctx.pending[0]);
          assert.equal(artRow.querySelector('.col-scan-batch-thumb')?.querySelector('img')?.getAttribute('src'), '/img/fdn-227.jpg');
          addScanCard(ctx, {name: 'Forest'});
          const plainRow = ctx.editors.get(ctx.pending[1]);
          assert.equal(plainRow.querySelector('.col-scan-batch-thumb-empty'), null);

          // Camera settings heading appears only while settings panel is open.
          const heading = ctx.live.settingsPanel.querySelector('h3');
          assert(heading && heading.textContent === 'Camera settings' && heading.hidden);
          await start(ctx);
          button(ctx.live.element, 'Settings').click();
          assert(!heading.hidden);
          ctx.live.closeSettings();
          assert(heading.hidden);
          ctx.sheet.close();

          // Section audit: close-up retry is secondary outside single-card review, primary inside it,
          // printing tiles keep code before set name with or without image, and finish button has .btn chrome.
          navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
          const sec = openAuditScan({...target, mode: 'section', scan: {available: true}});
          const partial = {ok: true, space: 'home', read: {name: 'Ghalta, Primal Hunger', name_exact: true, sets: ['RIX'], numbers: []},
            proposals: [proposal('Ghalta, Primal Hunger', 'rix', '130', 'name', {set_name: 'Rivals of Ixalan', img_small: '/img/rix-130.jpg'}),
              proposal('Ghalta, Primal Hunger', 'sft', '1', 'name', {set_name: 'Safari Fixture'})]};
          drawScanResult(sec, partial, 'Photo 2');
          const stoppedCloseup = button(sec.feedback.indicators, 'Read number close-up');
          assert(stoppedCloseup && !stoppedCloseup.matches('.btn-primary'));
          api = async () => ({name: 'Ghalta, Primal Hunger', printings: [
            {set: 'rix', collector_number: '130', set_name: 'Rivals of Ixalan', finishes: ['nonfoil'], img_small: '/img/rix-130.jpg'},
            {set: 'sft', collector_number: '1', set_name: 'Safari Fixture', finishes: ['nonfoil']}]});
          await start(sec);
          colScanOpenCameraReview(sec, sec.unsure[0]); await flush();
          const reviewCloseup = button(sec.cameraReview.panel, 'Read number close-up');
          assert(reviewCloseup && reviewCloseup.matches('.btn-primary'));
          const tiles = [...sec.result.querySelectorAll('.col-scan-printing-tile')];
          assert.equal(tiles.length, 2);
          for (const tile of tiles) {
            const tags = [...tile.children].map(n => (n.tagName || n.tag).toLowerCase());
            const s = tags.indexOf('strong'), sm = tags.indexOf('small');
            assert(s >= 0 && sm > s, 'Code must precede set name: ' + tags.join(','));
          }
          sec.live.stop();
          drawScanResult(sec, {read: {name: 'Llanowar Elves', name_exact: true, sets: ['FDN'], numbers: ['227']},
            proposals: [{...ELVES.proposals[0], finishes: ['nonfoil', 'foil']}]}, 'Photo 3');
          sec.result.querySelectorAll('.col-scan-pick').find(b => b.textContent.includes('Non-foil')).click();
          const changeFinish = sec.list.querySelector('[data-scan-editor="copy-finish"]');
          assert(changeFinish.matches('.btn') && !changeFinish.matches('.btn-quiet'));
          sec.sheet.close();
        """)
