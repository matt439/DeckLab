"""The physical finish can distinguish two verified printing candidates for one capture."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui
from decklab.tests import test_scan_audit_capture_ui as audit_ui


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class FinishFirstReviewTests(unittest.TestCase):
    def run_js(self, scenario):
        audit_ui.AuditCaptureTests.run_js(self, """
          const name = 'Llanowar Elves';
          const read = {name, name_exact:true, sets:['FDN'], numbers:['227'], language:'en'};
          const base = proposal(name,'fdn','227','name and number',{finishes:['nonfoil','foil']});
          const promo = proposal(name,'pfdn','227s','name and number',{
            finishes:['foil'], footer_codes:['fdn'], footer_number:'227'
          });
          const answer = {ok:true,space:'home',read,proposals:[base,promo],
            stamp_check:'Check the artwork for a prerelease date stamp.'};
          const open = mode => mode === 'add' ? openScanSheet(draw()) : openAuditScan({...target,mode});
          const finishGroup = root => root.querySelector('[aria-label="Finish of this copy"]');
          const copies = ctx => ctx.pending.map(p=>[p.set,p.collector_number,p.finish,p.quantity]);
        """ + scenario)

    def test_unique_finish_resolves_the_numbered_photo_once_in_intake_and_storage(self):
        self.run_js("""
          for (const mode of ['add','section']) {
            const ctx = open(mode);
            apiWrite = async path => { assert.equal(path,'/api/collection/scan'); return answer; };
            await shoot(ctx);
            same(copies(ctx),[]);
            const [entry] = ctx.unsure;
            assert.equal(entry.source,'Photo 1');
            const choices = finishGroup(ctx.result);
            assert(choices,mode);
            const choose = button(choices,'Non-foil');
            assert(choose && button(choices,'Foil') && !button(choices,'Etched'));
            choose.click(); choose.click();
            same(copies(ctx),[['fdn','227','nonfoil',1]]);
            same(ctx.unsure,[]);
            assert(ctx.printingCaptures.get(ctx.pending[0]).has('Photo 1'));
            ctx.sheet.close();
          }
        """)

    def test_parked_live_review_keeps_shared_foil_printings_open(self):
        self.run_js("""
          for (const mode of ['add','section']) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = open(mode);
            apiWrite = async () => answer;
            await start(ctx); await frames(card,12);
            const [entry] = ctx.unsure, panel = ctx.cameraReview.panel;
            assert.strictEqual(ctx.cameraReview.entry,entry);
            const group = finishGroup(panel);
            assert(group,mode);
            button(group,'Foil').click();
            same(copies(ctx),[]);
            assert.strictEqual(ctx.unsure[0],entry);
            assert.strictEqual(ctx.cameraReview.entry,entry);
            const remaining = panel.querySelector('[aria-label="Matching printings"]');
            assert(remaining);
            const editions = remaining.querySelectorAll('button');
            assert.equal(editions.length,2);
            const choose = editions.find(b=>b.textContent.includes('PFDN'));
            assert(choose);
            choose.click(); choose.click(); await flush();
            same(copies(ctx),[['pfdn','227s','foil',1]]);
            assert(!ctx.unsure.length && !ctx.cameraReview && ctx.live.active);
            ctx.sheet.close();
          }
        """)

    def test_finish_question_needs_a_complete_reliable_family(self):
        self.run_js("""
          const ctx = open('section');
          for (const changes of [
            {frame_conflict:true},{name_conflict:true},{collector_conflict:true},{read:{...read,language_conflict:true}},
            {proposals:[{...base,set:''},promo]},{proposals:[{...base,collector_number:null},promo]},
            {proposals:[base,{...promo,name:'Elvish Mystic',canonical_name:'Elvish Mystic'}]},
            {proposals:[base,{...promo,finishes:[]}]},
            {proposals:[base,{...promo,finishes:['foil','unknown']}]},
            {proposals:[base,{...promo,finishes:['nonfoil','foil']}]}
          ]) {
            assert.equal(drawScanResult(ctx,{...answer,...changes}),'review');
            same(copies(ctx),[]);
            assert(!finishGroup(ctx.result),JSON.stringify(changes));
          }
          ctx.sheet.close();
          const deck = open('deck');
          assert.equal(drawScanResult(deck,answer),'added');
          assert(!finishGroup(deck.result));
          same(deck.pending.map(p=>[p.name,p.quantity]),[[name,1]]);
        """)

    def test_observed_finish_conflict_can_be_answered_on_an_agreed_printed_footer(self):
        self.run_js("""
          const ctx = open('section');
          drawScanResult(ctx,{...answer,read:{...read,foil_conflict:true}},'Photo 1');
          same(copies(ctx),[]);
          const choices = finishGroup(ctx.result);
          assert(choices);
          button(choices,'Non-foil').click();
          same(copies(ctx),[['fdn','227','nonfoil',1]]);
        """)

    def test_weaker_retake_keeps_the_family_and_rejects_a_finish_contradiction(self):
        self.run_js("""
          const ctx = open('add');
          const ordinary = {...base,owned:7};
          drawScanResult(ctx,{...answer,proposals:[ordinary,promo]},'Photo 1');
          const [entry] = ctx.unsure;
          button(finishGroup(ctx.result),'Foil').click();
          colScanRetryPhoto = async () => 'retake';
          apiWrite = async () => ({ok:true,space:'home',read:{name,name_exact:true},visual:{names:[name]},
            proposals:[{...ordinary,how:'name'}]});
          await retryAuditPhoto(ctx,entry,false);
          assert.strictEqual(ctx.unsure[0],entry);
          assert.equal(entry.chosenFinish,'foil');
          apiWrite = async () => ({ok:true,space:'home',read:{...read,finish_confirmed:true,nonfoil:true},
            proposals:[ordinary]});
          await retryAuditPhoto(ctx,entry,false);
          same(copies(ctx),[]);
          assert.strictEqual(ctx.unsure[0],entry);
          const matching = ctx.result.querySelector('[aria-label="Matching printings"]');
          matching.querySelectorAll('button').find(b=>b.textContent.includes('FDN 227')).click();
          same(copies(ctx),[['fdn','227','foil',1]]);
          const row = ctx.pending[0];
          assert(!colScanChoiceWords(row.choices[0],row).includes('7 listed'));
        """)

    def test_language_dispute_on_a_retained_family_cannot_import_the_old_language(self):
        self.run_js("""
          const ctx = open('add');
          drawScanResult(ctx,answer,'Photo 1');
          const [entry] = ctx.unsure, oldButton = button(finishGroup(ctx.result),'Non-foil');
          colScanRetryPhoto = async () => 'retake';
          apiWrite = async () => ({ok:true,space:'home',read:{name,name_exact:true,language:'fr'},
            proposals:[{...base,how:'name',language:'fr'}]});
          await retryAuditPhoto(ctx,entry,false);
          assert.strictEqual(ctx.unsure[0],entry);
          assert(!finishGroup(ctx.checkList));
          oldButton.click();
          same(copies(ctx),[]);
          const edition = ctx.checkList.querySelectorAll('.col-scan-pick').find(b=>b.textContent.includes('FDN 227'));
          assert(edition); edition.click();
          assert.equal(ctx.pending[0].language,'');
        """)

    def test_a_parked_photo_can_switch_from_foil_to_etched_without_changing_a_later_copy(self):
        self.run_js("""
          const ctx = open('section');
          const etched = {...promo,set:'pf2',collector_number:'227e',finishes:['etched']};
          const first = {...answer,proposals:[base,promo,etched]};
          assert.equal(drawScanResult(ctx,first,'Photo 1'),'review');
          assert.equal(drawScanResult(ctx,answer,'Photo 2'),'review');
          const parked = ctx.checkList.querySelector('[data-scan-photo="1"]');
          const group = finishGroup(parked);
          button(group,'Foil').click();
          same(copies(ctx),[]);
          const oldOption = parked.querySelector('[aria-label="Matching printings"]').querySelector('button');
          button(group,'Etched').click();
          oldOption.click();
          same(copies(ctx),[['pf2','227e','etched',1]]);
          same(ctx.unsure.map(e=>e.source),['Photo 2']);
          assert(ctx.printingCaptures.get(ctx.pending[0]).has('Photo 1'));
          button(finishGroup(ctx.result),'Non-foil').click();
          same(copies(ctx),[['pf2','227e','etched',1],['fdn','227','nonfoil',1]]);
          same(ctx.unsure,[]);
        """)

    def test_a_printing_past_the_visible_choices_still_counts_as_a_finish_match(self):
        self.run_js("""
          const ctx = open('section');
          const family = Array.from({length:12}, (_, i) => i === 0 ? base :
            {...promo,set:'alt'+i,finishes:i === 8 ? ['nonfoil'] : i === 11 ? ['etched'] : ['foil']});
          drawScanResult(ctx,{...answer,proposals:family},'Photo 1');
          drawScanResult(ctx,{...answer,proposals:family},'Photo 2');
          const older = ctx.checkList.querySelector('[data-scan-photo="1"]');
          const shortcut = finishGroup(older);
          assert(shortcut);
          button(shortcut,'Non-foil').click();
          same(copies(ctx),[]);
          same(ctx.unsure.map(e=>e.source),['Photo 1','Photo 2']);
          const matches = older.querySelector('[aria-label="Matching printings"]').querySelectorAll('button');
          assert.equal(matches.length,2);
          assert(matches.some(b=>b.textContent.includes('FDN 227')));
          matches.find(b=>b.textContent.includes('ALT8')).click();
          same(copies(ctx),[['alt8','227s','nonfoil',1]]);
          same(ctx.unsure.map(e=>e.source),['Photo 2']);
          button(finishGroup(ctx.result),'Etched').click();
          same(copies(ctx),[['alt8','227s','nonfoil',1],['alt11','227s','etched',1]]);
          same(ctx.unsure,[]);
        """)
