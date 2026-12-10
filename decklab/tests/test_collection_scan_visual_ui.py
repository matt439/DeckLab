"""Read-only visual recognition, explicit printing choices and photo lifetime in the scanner."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui


VISUAL = """
  const cardName = 'Sol Ring';
  const jpeg = 'ZmFrZS1zY2FuLWltYWdl';
  const corners = [[0.1,0.2],[0.8,0.2],[0.8,0.9],[0.1,0.9]];
  const vision = {ok:true, space:'home', read:null, proposals:[],
    visual:{names:[cardName], confidence:'strong', corners}, message:'Check the illustration match.'};
  const flags = {available:true, printing_review:true};
  const intake = () => openScanSheet(draw({scan:flags}));
  const audit = mode => {
    as('matt', MAY.admin);
    return openAuditScan({mode, scan:flags, space:'home', title:'Audit these cards', instructions:'Scan each copy.',
      rows:[], current:()=>true, finish:()=>{}});
  };
  colScanShrink = async () => jpeg;
  const printed = proposal(cardName, 'c17', '222', 'visual', {canonical_name:cardName, finishes:['nonfoil','foil'],
    finish:'', language:''});
  const ranked = {ok:true, space:'home', name:cardName, proposals:[printed], compared:2,total:7,
    message:'Compared 2 of 7 printing references.'};
  const manual = {name:cardName, printings:[{set:'c21', collector_number:'263', finishes:['nonfoil']}]};
  const nameRead = {ok:true,space:'home',read:{name:cardName,name_exact:true,numbers:['222']},
    proposals:[proposal(cardName,'c21','263','name',{finishes:['nonfoil','foil']})]};
  const photoCount = ctx => ctx.reviewPhotos?.size || 0;
  function matchingButton(root, words) {
    const node = root.querySelectorAll('button').find(b => b.textContent.includes(words));
    assert(node, 'Missing button for ' + words + ': ' + root.textContent);
    return node;
  }
"""


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class ScanVisualUiTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, VISUAL + scenario)

    def test_conflicting_text_and_artwork_keep_both_names_for_review_in_all_targets(self):
        self.run_js("""
          const conflict = {...vision, name_conflict:true,
            read:{name:null,name_exact:false,sets:[],numbers:[],foil:false,language:''},
            proposals:[proposal('Elvish Mystic','cmm','648','name')],
            message:'The text and artwork suggest different cards. Check the name.'};
          for (const open of [intake, () => audit('deck'), () => audit('section')]) {
            const ctx=open(); apiWrite=async()=>conflict; await shoot(ctx);
            same(ctx.pending,[]); assert.equal(ctx.unsure.length,1);
            assert.equal(ctx.unsure[0].message,conflict.message);
            assert(!ctx.unsure[0].footer && !ctx.unsure[0].agreedName);
            assert(ctx.unsure[0].proposals.some(p=>p.name===cardName));
            assert(ctx.unsure[0].proposals.some(p=>p.name==='Elvish Mystic'));
            ctx.sheet.close();
          }
        """)

    def test_disputed_whole_card_retry_cannot_use_the_previous_names_footer(self):
        self.run_js("""
          const ctx = audit('section');
          ctx.printingReview = false;
          const original = {...nameRead, collector_conflict:true,
            read:{...nameRead.read, sets:['C17','C21'], language:'de'}};
          drawScanResult(ctx,original,'Photo 1',null,jpeg);
          const earlier = ctx.unsure[0];
          assert.equal(colScanCloseupLabel(earlier),'Read set close-up');
          colScanRetryPhoto = async () => 'fresh';
          apiWrite = async () => ({...vision, name_conflict:true,
            read:{name:null,name_exact:false,sets:[],numbers:[]},
            proposals:[proposal('Elvish Mystic','cmm','648','name',{language:''})]});
          await retryAuditPhoto(ctx,earlier,false);
          const [entry] = ctx.unsure;
          assert(entry.frameConflict); assert.strictEqual(entry.capture, earlier.capture);
          assert.equal(colScanCloseupLabel(entry),'');
          assert(!entry.footer); assert.equal(entry.language,'');
          assert(!entry.proposals.some(p => p.set === 'c21'));
          assert(entry.proposals.some(p => p.how === 'illustration' && p.name === cardName));
          assert.equal(ctx.pending.length,0);
        """)

    def test_unmarked_review_keeps_all_compatible_early_editions_until_the_collector_chooses(self):
        self.run_js("""
          const ctx = intake();
          const early = [['lea','Limited Edition Alpha'],['leb','Limited Edition Beta'],
            ['2ed','Unlimited Edition'],['3ed','Revised Edition']].map(([set,set_name], i) =>
            proposal(cardName,set,String(20+i),'unmarked choice',{canonical_name:cardName,set_name,
              finishes:['nonfoil'],unmarked_candidate:true}));
          let respond;
          apiWrite = async path => path.endsWith('/printings') ? new Promise(resolve => { respond=resolve; }) :
            {...nameRead,unmarked_choices:early};
          await shoot(ctx);
          const panel = ctx.result.querySelector('.col-scan-compare-photo');
          const choices = panel.querySelector('.col-scan-unmarked');
          assert(!choices.open && choices.querySelector('summary').textContent.includes('No set symbol'));
          assert(button(ctx.result, 'Search all printings'));
          respond({...ranked,symbol_state:'unmarked',proposals:early,unmarked_choices:early}); await flush();
          assert(choices.open && choices.querySelector('summary').textContent.includes('Editions without'));
          assert(choices.textContent.includes('Alpha has more rounded corners than Beta. Unlimited has a white border.'));
          for (const p of early) {
            const choose = matchingButton(choices, 'Choose ' + p.set_name);
            const classes=choose.getAttribute('class').split(' ');
            assert(classes.includes('btn') && !classes.includes('btn-quiet'));
            assert(choose.textContent.includes(p.set.toUpperCase()+' '+p.collector_number+' · Non-foil'));
          }
          assert.equal(choices.querySelectorAll('.col-scan-pick').length,4);
          same(ctx.pending,[]); assert.equal(ctx.unsure.length,1);
          matchingButton(choices,'Revised Edition').click();
          same(ctx.pending.map(p=>[p.set,p.finish,p.quantity]),[['3ed','nonfoil',1]]);
          same(ctx.unsure,[]); assert(!ctx.sheet.closed);
        """)

    def test_uncertain_or_unavailable_symbol_reader_keeps_manual_choices_specific_to_the_name(self):
        self.run_js("""
          const early = proposal(cardName,'2ed','25','unmarked choice',{canonical_name:cardName,set_name:'Unlimited Edition',
            finishes:['nonfoil'],unmarked_candidate:true});
          for (const state of ['uncertain',undefined]) {
            const ctx=openScanSheet(draw({scan:{available:true,printing_review:false}}));
            apiWrite=async()=>({...nameRead,proposals:[],unmarked_choices:[early],symbol_state:state});
            await shoot(ctx);
            const group=ctx.result.querySelector('.col-scan-unmarked');
            assert(group && !group.open);
            assert(!group.textContent.includes('Alpha') && !group.textContent.includes('Beta'));
            assert(!group.textContent.includes('Unlimited has a white border.'));
            assert.equal(group.textContent.includes('could not be read'),state==='uncertain');
            same(ctx.pending,[]); assert(button(ctx.result,'Search all printings'));
            group.open=true; group.fire('toggle');
            matchingButton(group,'Unlimited Edition').click();
            same(ctx.pending.map(p=>p.set),['2ed']);
            ctx.sheet.close();
          }
        """)

    def test_new_artwork_evidence_replaces_initial_unmarked_options_and_groups_same_set_variants(self):
        self.run_js("""
          const ctx = intake(), editions = ['lea','leb','2ed','2ed'].map((set,i) =>
            proposal(cardName,set,String(20+i),'unmarked choice',{canonical_name:cardName,
              set_name:{lea:'Alpha',leb:'Beta','2ed':'Unlimited Edition'}[set],finishes:['nonfoil']}));
          let respond;
          apiWrite=async path=>path.endsWith('/printings') ? new Promise(resolve=>{respond=resolve;})
            : {...nameRead,unmarked_choices:editions};
          await shoot(ctx);
          const panel=ctx.result.querySelector('.col-scan-compare-photo'), family=panel.querySelector('.col-scan-unmarked');
          family.open=true;
          const old=matchingButton(family,'Alpha');
          respond({...ranked,symbol_state:'unmarked',unmarked_choices:editions.slice(2),proposals:editions.slice(2)});
          await flush(); old.click(); same(ctx.pending,[]);
          assert(!family.textContent.includes('Alpha') && !family.textContent.includes('Beta'));
          const variants=family.querySelector('details');
          assert(variants.querySelector('summary').textContent.includes('Unlimited Edition · 2 printings'));
          variants.open=true; variants.fire('toggle');
          matchingButton(variants,'2ED 23').click();
          same(ctx.pending.map(p=>[p.set,p.collector_number]),[['2ed','23']]);
        """)

    def test_typed_name_shows_only_its_unmarked_printings_and_valid_finishes_without_a_model(self):
        self.run_js("""
          const ctx = openScanSheet(draw({scan:{available:false,printing_review:false}}));
          api=async()=>({name:cardName,printings:[
            {set:'lea',set_name:'Limited Edition Alpha',collector_number:'10',finishes:['nonfoil'],unmarked_candidate:true},
            {set:'c17',set_name:'Commander 2017',collector_number:'222',finishes:['nonfoil','foil']}]});
          ctx.name.value=cardName; await findScanName(ctx);
          const group=ctx.result.querySelector('.col-scan-unmarked'); assert(group && !group.open);
          group.open=true; group.fire('toggle');
          assert(group.textContent.includes('Alpha') && !group.textContent.includes('Commander 2017'));
          matchingButton(group,'Alpha').click();
          same(ctx.pending.map(p=>[p.set,p.finish]),[['lea','nonfoil']]); assert(!ctx.sheet.closed);
        """)

    def test_corner_clue_shows_without_unlimited_when_only_alpha_and_beta_are_offered(self):
        self.run_js("""
          const ctx=intake();
          const earlyEditions=['lea','leb'].map(set=>({...printed,set,unmarked_candidate:true}));
          apiWrite=async path=>path.endsWith('/printings') ? {...ranked,symbol_state:'unmarked',
            unmarked_choices:earlyEditions} : nameRead;
          await shoot(ctx);
          const group=ctx.result.querySelector('.col-scan-unmarked');
          assert(group.textContent.includes('Alpha has more rounded corners than Beta.'));
          assert(!group.textContent.includes('Unlimited has a white border.'));
          same(ctx.pending,[]);
        """)

    def test_deck_name_count_waits_for_an_explicit_unmarked_printing_and_finish(self):
        self.run_js("""
          const ctx = audit('deck');
          const early=proposal(cardName,'leb','12','unmarked choice',{canonical_name:cardName,set_name:'Limited Edition Beta',
            finishes:['nonfoil'],unmarked_candidate:true});
          apiWrite=async()=>({...nameRead,unmarked_choices:[early],symbol_state:'unmarked'});
          await shoot(ctx);
          same(ctx.pending.map(p=>[p.name,p.quantity]),[[cardName,1]]);
          assert(!ctx.pending[0].printingSuggestions?.length);
          const group=ctx.result.querySelector('.col-scan-unmarked'); assert(group.open);
          group.querySelector('button').click();
          same(ctx.pending[0].printingSuggestions,[{set:'leb',collector_number:'12',finish:'nonfoil',quantity:1}]);
          assert.equal(ctx.pending[0].quantity,1); assert(!ctx.sheet.closed);
        """)

    def test_unmarked_edition_with_two_finishes_exposes_both_visible_actions(self):
        self.run_js("""
          const ctx=intake();
          const option=proposal(cardName,'abc','12','unmarked choice',{canonical_name:cardName,
            set_name:'Example Edition',finishes:['nonfoil','foil'],unmarked_candidate:true});
          apiWrite=async path=>path.endsWith('/printings') ? {...ranked,symbol_state:'unmarked',
            unmarked_choices:[option],proposals:[option]} : nameRead;
          await shoot(ctx);
          const picks=ctx.result.querySelector('.col-scan-unmarked').querySelectorAll('button');
          same(picks.map(b=>b.querySelector('strong').textContent),['Choose Example Edition','Choose Example Edition']);
          same(picks.map(b=>b.querySelector('small').textContent),['ABC 12 · Non-foil','ABC 12 · Foil']);
          assert(picks[1].getAttribute('aria-label').includes('Example Edition · ABC 12 · Foil'));
          same(ctx.pending,[]); picks[1].click();
          same(ctx.pending.map(p=>[p.set,p.finish,p.quantity]),[['abc','foil',1]]);
        """)

    def test_tentative_catalogue_matches_stay_review_suggestions(self):
        self.run_js("""
          const ctx=intake();
          const tentative={...printed,set:'pm19',set_name:'Core Set 2019 Promos',catalogue_cues:['code','symbol']};
          apiWrite=async path=>path.endsWith('/printings') ? {...ranked,proposals:[tentative]} : nameRead;
          await shoot(ctx);
          const panel=ctx.result.querySelector('.col-scan-compare-photo');
          assert(panel.textContent.includes('Lettering resembles this set’s catalogue code'));
          assert(panel.textContent.includes('Symbol resembles this set’s catalogue icon'));
          assert(!panel.textContent.includes('Set lettering looks similar'));
          same(ctx.pending,[]); assert.equal(ctx.unsure.length,1);
          matchingButton(panel,'Non-foil').click();
          same(ctx.pending.map(p=>p.set),['pm19']); assert(!ctx.sheet.closed);
        """)

    def test_photo_choices_keep_the_language_read_from_this_copy(self):
        self.run_js("""
          for (const unmarked of [false,true]) {
            const ctx=intake();
            ctx.defaults.language='en';
            const option={...printed,language:'',set_name:'Example Edition'};
            const first={...nameRead,read:{...nameRead.read,language:'fr'}};
            const comparison={...ranked,proposals:[option],...(unmarked ?
              {symbol_state:'unmarked',unmarked_choices:[option]} : {})};
            apiWrite=async path=>path.endsWith('/printings') ? comparison : first;
            await shoot(ctx);
            const panel=ctx.result.querySelector('.col-scan-compare-photo');
            matchingButton(panel,unmarked ? 'Choose Example Edition' : 'Non-foil').click();
            same(ctx.pending.map(p=>[p.set,p.language]),[['c17','fr']]);
            ctx.sheet.close();
          }
        """)

    def test_conflicting_lettering_and_symbol_remain_separate_manual_choices(self):
        self.run_js("""
          const ctx=intake();
          const editions=[printed, {...printed,set:'c21',set_name:'Commander 2021',conflicting_set_cues:['code']},
            {...printed,set:'mkc',set_name:'Murders at Karlov Manor Commander',conflicting_set_cues:['symbol']}];
          apiWrite=async path=>path.endsWith('/printings') ? {...ranked,proposals:editions} : nameRead;
          await shoot(ctx);
          const choices=ctx.result.querySelector('.col-scan-compare-photo').querySelectorAll('.col-scan-photo-edition');
          assert.equal(choices.length,3);
          assert(choices[0].textContent.includes('C17 222'));
          assert(choices[1].textContent.includes('The lettering suggests this edition. The symbol suggests another.'));
          assert(choices[2].textContent.includes('The symbol suggests this edition. The lettering suggests another.'));
          assert(!choices[1].textContent.includes('catalogue code') && !choices[2].textContent.includes('catalogue icon'));
          same(ctx.pending,[]); assert.equal(ctx.unsure.length,1);
          matchingButton(choices[2],'Non-foil').click();
          same(ctx.pending.map(p=>[p.set,p.quantity]),[['mkc',1]]); assert(!ctx.sheet.closed);
        """)

    def test_conflicting_exact_footer_and_unmarked_area_require_a_manual_printing(self):
        self.run_js("""
          const marked=proposal(cardName,'c17','222','name and number',{canonical_name:cardName,finishes:['nonfoil']});
          const early=proposal(cardName,'leb','271','unmarked choice',{canonical_name:cardName,finishes:['nonfoil'],
            set_name:'Limited Edition Beta'});
          const read={name:cardName,name_exact:true,sets:['C17'],numbers:['222']};
          const answer={ok:true,space:'home',read,symbol_state:'unmarked',proposals:[marked],unmarked_choices:[early]};
          for (const mode of ['intake','section','deck']) {
            const ctx=mode==='intake' ? intake() : audit(mode);
            apiWrite=async path=>path.endsWith('/printings') ? {...ranked,symbol_state:'unmarked',
              unmarked_choices:[early],proposals:[marked]} : answer;
            await shoot(ctx);
            assert(ctx.feedback.element.textContent.includes('The symbol area appears unmarked.'));
            if (mode==='deck') {
              same(ctx.pending.map(p=>[p.name,p.quantity]),[[cardName,1]]);
              assert(!ctx.pending[0].printingSuggestions?.length);
              const retry=ctx.retryCopies.get(ctx.pending[0])[0];
              assert(!retry.printing);
              colScanRetryPhoto=async()=>jpeg;
              apiWrite=async()=>({ok:true,space:'home',read,proposals:[marked]});
              await retryAuditPhoto(ctx,retry,true);
              assert(!ctx.pending[0].printingSuggestions?.length);
            } else {
              same(ctx.pending,[]); assert.equal(ctx.unsure.length,1);
              assert(!ctx.unsure[0].needsFinish);
              assert(ctx.unsure[0].message.includes('The symbol area appears unmarked.'));
            }
            const choices=ctx.result.querySelector('.col-scan-unmarked');
            assert(choices.open);
            choices.querySelector('button').click();
            if (mode==='deck') same(ctx.pending[0].printingSuggestions,
              [{set:'leb',collector_number:'271',finish:'nonfoil',quantity:1}]);
            else same(ctx.pending.map(p=>[p.set,p.quantity]),[['leb',1]]);
            assert(!ctx.sheet.closed); ctx.sheet.close();
          }
        """)

    def test_compatible_unmarked_printing_and_uncertain_symbol_preserve_exact_ocr(self):
        self.run_js("""
          const ctx=intake(), row=proposal(cardName,'lea','270','art and number',{finishes:['nonfoil']});
          const other={...row,set:'leb'};
          const read={name:cardName,name_exact:true,sets:['LEA'],numbers:['270']};
          for (const [state,choices] of [['unmarked',[row,other]],['uncertain',[other]],
              [undefined,[other]],['unmarked',[]],['unmarked',[{...other,name:'Forest'}]]]) {
            const answer={read,proposals:[row],symbol_state:state,unmarked_choices:choices};
            assert(colScanAssess(ctx,answer,'').sure);
            const deck={nameOnly:true};
            const result=colScanAssess(deck,answer,'');
            assert(result.sure); assert.equal(result.suggestion.printing.set,'lea');
          }
        """)

    def test_visual_name_requires_a_click_and_counts_only_the_name_in_a_deck(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async path => { calls.push(path); return vision; };
          await shoot(ctx);
          same(ctx.pending, []); assert.equal(ctx.unsure.length, 1);
          assert(!JSON.stringify(ctx.unsure).includes(jpeg));
          assert(!ctx.feedback.element.textContent.includes('Scan failed'));
          const choose = matchingButton(ctx.result, cardName);
          choose.click(); choose.click();
          same(ctx.pending, [{name:cardName, quantity:1}]);
          same(ctx.unsure, []);
          same(calls, ['/api/collection/scan']);
        """)

    def test_visual_name_requires_an_actual_printing_and_preserves_manual_lookup(self):
        self.run_js("""
          const ctx = intake();
          const lookups = [], calls = [];
          ctx.defaults.finish = 'nonfoil';
          api = async path => {
            lookups.push(path);
            return {name:cardName, printings:[{...manual.printings[0], finishes:['nonfoil','foil']}]};
          };
          apiWrite = async path => { calls.push(path); return path.endsWith('/printings') ? ranked : vision; };
          await shoot(ctx);
          same(ctx.pending, []);
          same(calls,['/api/collection/scan'], 'A suggested illustration still needs a confirmed name.');
          matchingButton(ctx.result, cardName).click(); await flush();
          same(ctx.pending, []); assert.equal(ctx.unsure.length, 1);
          const finishChoices = ctx.result.querySelectorAll('.col-scan-pick').map(b=>b.textContent);
          assert(finishChoices.some(text=>text.includes('Non-foil')), finishChoices);
          const manualFoil = ctx.result.querySelectorAll('.col-scan-pick').find(b =>
            b.textContent.includes('C21 263') && b.textContent.includes('Foil'));
          assert(manualFoil, ctx.result.textContent); manualFoil.click();
          same(ctx.pending.map(p=>[p.name,p.set,p.collector_number,p.finish,p.quantity]),
            [[cardName,'c21','263','foil',1]]);
          same(ctx.unsure, []);
          same(lookups, ['/api/printings?name=Sol%20Ring']);
          same(calls, ['/api/collection/scan','/api/collection/scan/printings']);
          assert.equal(photoCount(ctx),0);
          assert(!colScanCsv(ctx.pending).includes(jpeg));
        """)

    def test_verified_ocr_keeps_its_printing_even_if_artwork_offers_another_name(self):
        self.run_js("""
          const ctx = intake();
          apiWrite = async () => ({...ELVES, visual:vision.visual,
            read:{name:'Llanowar Elves', name_exact:true, sets:['FDN'], numbers:['227']}});
          await shoot(ctx);
          same(ctx.pending.map(p=>[p.name,p.set,p.collector_number,p.quantity]),
            [['Llanowar Elves','fdn','227',1]]);
          same(ctx.unsure, []);
        """)

    def test_named_intake_and_storage_photos_compare_automatically_and_keep_the_source_beside_choices(self):
        self.run_js("""
          for (const mode of ['intake','section']) {
            const ctx = mode === 'intake' ? intake() : audit(mode), calls = [];
            const sameEdition = proposal(cardName,'c17','222','name',{finishes:['nonfoil','foil','etched']});
            const complete = {...ranked,compared:7,total:7,more_references:false,message:'Compared all 7 references.'};
            apiWrite = async (path, body) => {
              calls.push([path,body]);
              return path === '/api/collection/scan' ? {...nameRead,proposals:[sameEdition,...nameRead.proposals]}
                : complete;
            };
            await shoot(ctx);
            same(calls.map(c=>c[0]),['/api/collection/scan','/api/collection/scan/printings']);
            const [, request] = calls[1];
            same([request.name,request.space,request.photo,Boolean(request.audit)],[cardName,'home',jpeg,mode==='section']);
            const entry = ctx.unsure[0];
            assert.equal(ctx.reviewPhotos.get(entry).photo,jpeg); same(ctx.pending,[]);
            const image = ctx.sheet.body.querySelector('.col-scan-source-photo');
            assert(image,ctx.sheet.body.textContent);
            const thumbnail = image.querySelector('img');
            assert(thumbnail && thumbnail.getAttribute('src') === 'data:image/jpeg;base64,' + jpeg);
            assert(ctx.sheet.body.textContent.includes(complete.message));
            const group = ctx.sheet.body.querySelector('.col-scan-compare-photo');
            assert(matchingButton(group, 'Compare printings with photo').hidden);
            const originals = ctx.result.querySelectorAll('.col-scan-pick').filter(b => !group.contains(b));
            const duplicate = originals.filter(b => b.textContent.includes('C17 222') && !b.textContent.includes('Etched'));
            assert(duplicate.length > 0 && duplicate.every(b => b.hidden), 'Hide the equivalent catalogue choices');
            assert(originals.some(b => b.textContent.includes('C21 263') && !b.hidden), 'The alternate edition stays visible');
            if (mode === 'section') assert(originals.some(b => b.textContent.includes('Etched') && !b.hidden),
              'The same printing in an unmatched finish stays visible');
            matchingButton(group, 'C17 222').click(); await flush();
            assert.equal(ctx.pending.length,1); same(ctx.unsure,[]);
            assert.equal(photoCount(ctx),0); assert(!ctx.sheet.body.querySelector('.col-scan-source-photo'));
            assert(!JSON.stringify(ctx.pending).includes(jpeg));
            ctx.sheet.close();
          }
        """)

    def test_missing_references_offer_retry_and_the_corrected_name_replaces_earlier_matches(self):
        self.run_js("""
          const ctx = audit('section'), names = [], corrected = 'Forest';
          let oldReply;
          apiWrite = async (path,body) => {
            if (!path.endsWith('/printings')) return nameRead;
            names.push(body.name);
            if (names.length === 1) return {...ranked,references_unavailable:3};
            if (body.name === cardName) return new Promise(resolve => {oldReply=resolve;});
            return {ok:true,space:'home',name:corrected,proposals:[proposal(corrected,'abc','15','visual',{finishes:['nonfoil']})],
              compared:1,total:1,message:'Compared the Forest printing.'};
          };
          api = async () => ({name:corrected,printings:[{set:'def',collector_number:'16',finishes:['nonfoil']}]});
          await shoot(ctx);
          const retry = matchingButton(ctx.result,'Retry missing printing references');
          assert(!retry.hidden && !retry.disabled); retry.click(); await flush();
          assert(oldReply);
          ctx.name.value = corrected; await findScanName(ctx);
          oldReply({...ranked,message:'Old name comparison finished.'}); await flush();
          same(names,[cardName,cardName,corrected]);
          const updated = ctx.result.querySelector('.col-scan-compare-photo');
          assert(updated.textContent.includes('ABC 15')); assert(!updated.textContent.includes('C17 222'));
          assert(!ctx.result.textContent.includes('Old name comparison finished.'));
          assert(matchingButton(updated,'Compare printings with photo').hidden);
          same(ctx.pending,[]); assert.equal(ctx.unsure.length,1);
        """)

    def test_releasing_compared_photo_restores_its_catalogue_choices(self):
        self.run_js("""
          const ctx = audit('section');
          const candidate = {...printed, how:'name'};
          apiWrite = async path => path.endsWith('/printings') ? ranked : {...nameRead, proposals:[candidate]};
          await shoot(ctx);
          const comparison = ctx.result.querySelector('.col-scan-compare-photo');
          const catalogue = ctx.result.querySelectorAll('.col-scan-choices').find(group => !comparison.contains(group));
          assert(catalogue.hidden);
          colScanClearPhoto(ctx, ctx.unsure[0]);
          assert(!comparison.isConnected && !catalogue.hidden);
          const foil = matchingButton(catalogue,'Foil');
          assert(!foil.hidden); foil.click();
          same(ctx.pending.map(p => [p.set,p.finish,p.quantity]), [['c17','foil',1]]);
        """)

    def test_ranked_photo_matches_show_three_editions_and_keep_later_matches_selectable(self):
        self.run_js("""
          const ctx = intake();
          const editions = Array.from({length:8}, (_, i) => ({...printed, collector_number:String(200 + i),
            footer_part:i === 0 ? 'set' : i === 1 ? 'number' : undefined, image_match:true,
            set_model_cues:i === 2 ? ['code','symbol'] : undefined}));
          apiWrite = async path => path.endsWith('/printings') ? {...ranked, proposals:editions} : nameRead;
          await shoot(ctx);
          const panel = ctx.result.querySelector('.col-scan-compare-photo');
          assert(panel.textContent.includes('Set code matches'));
          assert(panel.textContent.includes('Collector number matches'));
          assert(panel.textContent.includes('Set lettering looks similar'));
          assert(panel.textContent.includes('Expansion symbol looks similar'));
          assert(!panel.textContent.includes('Collector text matches'));
          assert(panel.textContent.includes('C17 202') && !panel.textContent.includes('C17 203'));
          const more = panel.querySelector('details');
          assert.equal(more.querySelector('summary').textContent, 'Show 5 more photo matches');
          more.open = true; more.fire('toggle');
          same(ctx.pending, []);
          const last = more.querySelectorAll('.col-scan-pick').find(b =>
            b.textContent.includes('C17 207') && b.textContent.includes('Foil'));
          assert(last); last.click();
          same(ctx.pending.map(p => [p.set,p.collector_number,p.finish,p.quantity]), [['c17','207','foil',1]]);
          same(ctx.unsure, []);
        """)

    def test_failed_batch_reuses_the_saved_photos_and_replaces_each_check_once(self):
        self.run_js("""
          const ctx = audit('deck'), uploads = [];
          let photos = 0, connected = false;
          colScanShrink = async () => 'saved-' + (++photos);
          apiWrite = async (_path, body) => {
            uploads.push([body.photo,body.audit]);
            if (!connected) throw Error('Connection lost');
            return body.photo === 'saved-1' ? nameRead : vision;
          };
          await shoot(ctx); await shoot(ctx);
          const entries = [...ctx.unsure];
          const batch = button(ctx.checks,'Retry all 2 failed photos');
          batch.click(); await flush();
          same(ctx.unsure,entries); same(ctx.pending,[]);
          connected = true;
          const retry = button(ctx.checks,'Retry all 2 failed photos');
          retry.click(); retry.click(); await flush();
          same(uploads, [['saved-1',true],['saved-2',true],['saved-1',true],['saved-1',true],['saved-2',true]]);
          same(ctx.pending,[{name:cardName,quantity:1}]);
          assert.equal(ctx.retryCopies.get(ctx.pending[0])[0].source,'Photo 1');
          same(ctx.unsure.map(e=>[e.id,e.source]),[[entries[1].id,'Photo 2']]);
          assert.equal(ctx.reviewPhotos.get(ctx.unsure[0]).photo,'saved-2');
          assert(!button(ctx.checks,'Retry saved photo'));
          assert.equal(photos,2);
        """)

    def test_keeping_a_deck_name_releases_its_review_photo_without_changing_the_count(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async path => { calls.push(path); return nameRead; };
          await shoot(ctx);
          const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
          assert.equal(ctx.reviewPhotos.get(entry).photo,jpeg);
          const copies = ctx.list.querySelector('[data-retry-copies]');
          copies.open=true; copies.fire('toggle');
          matchingButton(copies,'Keep counted name').click(); await flush();
          assert.equal(photoCount(ctx),0); assert(!colScanRetryExists(ctx,entry));
          same(ctx.pending,[{name:cardName,quantity:1}]); same(calls,['/api/collection/scan']);
        """)

    def test_queued_comparison_cannot_resurrect_a_removed_copy_or_consume_another_photos_result(self):
        self.run_js("""
          const ctx = audit('section'), compares = [], answers = [];
          let scans = 0, inFlight = 0, peak = 0;
          colScanShrink = async () => 'whole-card-' + (++scans);
          apiWrite = async (path, body, _method, options) => {
            if (path === '/api/collection/scan') return nameRead;
            assert.equal(path,'/api/collection/scan/printings');
            compares.push([body.photo,options.signal]);
            peak = Math.max(peak,++inFlight);
            try { return await new Promise(resolve => answers.push(resolve)); }
            finally { inFlight--; }
          };
          await shoot(ctx); await shoot(ctx); await shoot(ctx);
          const [first, second, third] = ctx.unsure;
          same(ctx.pending,[]); assert.equal(photoCount(ctx),3);
          same(compares.map(c=>c[0]),['whole-card-1']); assert.equal(peak,1);
          const firstRow = ctx.checkList.querySelector('[data-scan-photo="' + first.id + '"]');
          matchingButton(firstRow,'Exclude from this section').click();
          assert(!ctx.reviewPhotos.has(first)); assert(!ctx.unsure.includes(first)); assert(compares[0][1].aborted);
          answers.shift()({...ranked,message:'Retired copy result'}); await flush();
          same(compares.map(c=>c[0]),['whole-card-1','whole-card-2']);
          assert(!ctx.sheet.body.textContent.includes('Retired copy result'));
          answers.shift()(ranked); await flush();
          same(compares.map(c=>c[0]),['whole-card-1','whole-card-2','whole-card-3']);
          assert.equal(peak,1); same(ctx.pending,[]);
          assert.equal(ctx.reviewPhotos.get(second).photo,'whole-card-2');
          assert.equal(ctx.reviewPhotos.get(third).photo,'whole-card-3');
          document.hidden=true; document.fire('visibilitychange');
          assert.equal(photoCount(ctx),0); assert(compares[2][1].aborted);
          document.hidden=false; document.fire('visibilitychange'); answers.shift()(ranked); await flush();
          same(ctx.unsure.map(e=>e.id),[second.id,third.id]);
          assert.equal(photoCount(ctx),0); same(ctx.pending,[]);
        """)

    def test_busy_automatic_comparison_retries_and_an_explicit_comparison_stops_on_429(self):
        self.run_js("""
          const ctx = intake(), photos = [];
          const partial = {...ranked, more_references:true};
          apiWrite = async (path, body) => {
            if (!path.endsWith('/printings')) return nameRead;
            photos.push(body.photo);
            if (photos.length !== 2) throw new ApiError(429, 'Comparison busy');
            return partial;
          };
          await shoot(ctx); same(photos, [jpeg]); same(ctx.pending, []);
          flushTimers(); await flush(); same(photos, [jpeg,jpeg]);
          const frame = ctx.reviewPhotos.get(ctx.unsure[0]);
          assert.equal(frame.answer, partial);
          matchingButton(ctx.sheet.body,'Compare more printing references').click(); await flush();
          for (let i = 0; i < 8; i++) { flushTimers(); await flush(); }
          assert.equal(photos.length, 3); assert.equal(frame.error,'Comparison busy');
          assert.equal(frame.photo,jpeg); same(ctx.pending, []);
        """)

    def test_replacing_a_photo_cancels_its_waiting_comparison_retry(self):
        self.run_js("""
          const ctx = audit('section'), photos = [];
          apiWrite = async (path, body) => {
            if (!path.endsWith('/printings')) return nameRead;
            photos.push(body.photo);
            if (body.photo === jpeg) throw new ApiError(429, 'Comparison busy');
            return ranked;
          };
          await shoot(ctx);
          const [entry] = ctx.unsure, original = ctx.reviewPhotos.get(entry).request;
          colScanHoldPhoto(ctx, entry, 'replacement', corners);
          colScanQueueComparison(ctx, entry, cardName);
          flushTimers(); await flush(); flushTimers(); await flush();
          assert(original.signal.aborted); same(photos, [jpeg,'replacement']);
          assert.equal(ctx.reviewPhotos.get(entry).answer, ranked);
        """)

    def test_persistent_busy_comparison_keeps_its_photo_and_releases_the_next_queued_copy(self):
        self.run_js("""
          const ctx = intake(), compared = [];
          let scans = 0;
          colScanShrink = async () => 'image-' + (++scans);
          apiWrite = async (path, body) => {
            if (!path.endsWith('/printings')) return nameRead;
            compared.push(body.photo);
            if (body.photo === 'image-1') throw new ApiError(429, 'Comparison busy');
            return ranked;
          };
          await shoot(ctx); await shoot(ctx);
          for (let i = 0; i < 9; i++) { flushTimers(); await flush(); }
          same(compared, [...Array(5).fill('image-1'), 'image-2']);
          const [first,second] = ctx.unsure.map(entry => ctx.reviewPhotos.get(entry));
          same([first.photo, first.error, second.answer], ['image-1','Comparison busy',ranked]);
          same(ctx.pending, []);
        """)

    def test_a_conflicting_fuzzy_name_and_two_illustration_matches_wait_for_the_collectors_choice(self):
        self.run_js("""
          const ctx = intake(), paths = [];
          const ambiguous = {...vision,read:{name:'Winter Orb',name_exact:false},
            proposals:[proposal('Winter Orb','5ed','411','name')],visual:{...vision.visual,names:[cardName,'Forest']}};
          apiWrite = async (path,body) => { paths.push([path,body.name]); return path.endsWith('/printings') ? ranked : ambiguous; };
          api = async () => manual;
          await shoot(ctx);
          same(paths.map(p=>p[0]),['/api/collection/scan']); same(ctx.pending,[]);
          matchingButton(ctx.result,cardName).click(); await flush();
          same(paths.at(-1),['/api/collection/scan/printings',cardName]); same(ctx.pending,[]);
          assert.equal(ctx.unsure.length,1);
          assert(ctx.sheet.body.textContent.includes('C17 222'));
        """)

    def test_retained_images_pause_the_next_capture_without_dropping_earlier_photos(self):
        self.run_js("""
          const ctx = intake();
          const largePhoto = 'A'.repeat(Math.floor(4 * 1024 * 1024 / 3) * 4);
          colScanShrink = async () => largePhoto;
          let reads = 0;
          apiWrite = async path => { assert.equal(path,'/api/collection/scan'); reads++; return vision; };
          while (!ctx.input.disabled && reads < 14) await shoot(ctx);
          assert(ctx.input.disabled && reads > 0 && reads < 14,'The byte limit must apply before the 50-copy limit.');
          assert.equal(photoCount(ctx),reads); assert.equal(ctx.unsure.length,reads);
          assert(!colScanCanHoldPhoto(ctx)); same(ctx.pending,[]);
          const first = ctx.unsure[0], last = ctx.unsure.at(-1);
          assert.equal(ctx.reviewPhotos.get(first).photo,largePhoto);
          assert.equal(ctx.reviewPhotos.get(last).photo,largePhoto);
          const row = ctx.checkList.querySelector('[data-scan-photo="' + first.id + '"]');
          matchingButton(row,'Discard scan').click();
          assert(!ctx.reviewPhotos.has(first)); assert(ctx.reviewPhotos.has(last));
          assert(colScanCanHoldPhoto(ctx)); assert(!ctx.input.disabled);
          ctx.sheet.close(); assert.equal(photoCount(ctx),0);
        """)

    def test_printing_comparison_requires_an_explicit_printing_and_finish_for_a_deck_copy(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async (path, body) => {
            calls.push([path, body]);
            return path === '/api/collection/scan' ? vision : ranked;
          };
          await shoot(ctx);
          matchingButton(ctx.result, cardName).click();
          button(ctx.result, 'Compare printings with photo').click(); await flush();
          same(calls.map(c=>c[0]), ['/api/collection/scan','/api/collection/scan/printings']);
          const request = calls[1][1];
          same([request.name,request.space,request.audit,request.photo,request.corners],
            [cardName,'home',true,jpeg,corners]);
          same(ctx.pending, [{name:cardName, quantity:1}]);
          assert(ctx.result.textContent.includes(ranked.message));
          const foil = ctx.result.querySelectorAll('button').find(node =>
            node.textContent === 'Foil' || node.getAttribute('aria-label')?.endsWith(' Foil'));
          assert(foil, ctx.result.textContent); foil.click(); foil.click();
          same(ctx.pending.map(p=>[p.name,p.quantity,p.printingSuggestions]), [[cardName,1,[
            {set:'c17',collector_number:'222',finish:'foil',quantity:1}]]]);
          assert(!JSON.stringify(ctx.pending).includes(jpeg));
        """)

    def test_late_printing_suggestion_cannot_reach_another_collection(self):
        self.run_js("""
          const ctx = audit('deck');
          let respond;
          apiWrite = async path => path === '/api/collection/scan'
            ? vision : new Promise(resolve => {respond=resolve;});
          await shoot(ctx);
          matchingButton(ctx.result, cardName).click();
          button(ctx.result, 'Compare printings with photo').click(); await flush();
          assert(respond);
          as('user2', MAY.user2);
          respond(ranked); await flush();
          assert(!ctx.result.textContent.includes('C17 222'));
          same(ctx.pending, [{name:cardName, quantity:1}]);
          ctx.sheet.close();
          assert.equal(photoCount(ctx),0);
        """)

    def test_empty_visual_comparison_leaves_the_catalogue_printing_available(self):
        self.run_js("""
          const ctx = audit('section'), requests = [];
          api = async () => manual;
          apiWrite = async (path, body) => {
            requests.push([path,body.audit]);
            return path === '/api/collection/scan' ? vision : {...ranked, proposals:[],compared:0,
              message:'No reference pictures are available.'};
          };
          await shoot(ctx);
          matchingButton(ctx.result, cardName).click(); await flush();
          same(ctx.pending, []); assert.equal(ctx.unsure.length, 1);
          assert(ctx.sheet.body.textContent.includes('No reference pictures are available.'));
          matchingButton(ctx.result, 'C21 263').click();
          same(ctx.pending.map(c=>[c.name,c.set,c.collector_number,c.finish]), [[cardName,'c21','263','nonfoil']]);
          same(requests,[['/api/collection/scan',true],['/api/collection/scan/printings',true]]);
        """)

    def test_an_earlier_counted_copy_keeps_its_source_photo_and_can_be_compared_on_request(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async (path, body) => {
            calls.push([path, body.photo]);
            return path.endsWith('/printings') ? ranked : body.photo === jpeg ? vision : ELVES;
          };
          await shoot(ctx);
          matchingButton(ctx.result, cardName).click();
          const entry = ctx.retryCopies.get(ctx.pending[0])[0];
          const retired = button(ctx.result, 'Compare printings with photo');
          assert(retired);
          colScanShrink = async () => 'next-photo';
          await shoot(ctx);
          retired.click(); await flush();
          same(calls, [['/api/collection/scan',jpeg],['/api/collection/scan','next-photo']]);
          same(ctx.pending.map(c=>c.name), [cardName, 'Llanowar Elves']);
          assert.equal(ctx.reviewPhotos.get(entry).photo,jpeg);
          const copies = ctx.list.querySelector('[data-retry-copies]');
          copies.open=true; copies.fire('toggle');
          matchingButton(copies,'Adjust this copy').click();
          matchingButton(ctx.result,'Compare printings with photo').click(); await flush();
          same(calls.at(-1),['/api/collection/scan/printings',jpeg]);
          assert(ctx.result.textContent.includes(ranked.message)); assert(!ctx.pending[0].printingSuggestions);
          ctx.sheet.close(); assert.equal(photoCount(ctx),0);
        """)

    def test_hiding_the_sheet_releases_the_image_and_keeps_the_name(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async path => { calls.push(path); return vision; };
          await shoot(ctx); matchingButton(ctx.result, cardName).click();
          const compare = button(ctx.result, 'Compare printings with photo');
          assert(compare);
          document.hidden = true; document.fire('visibilitychange');
          document.hidden = false; document.fire('visibilitychange');
          assert.equal(photoCount(ctx),0);
          compare.click(); await flush();
          same(calls, ['/api/collection/scan']);
          same(ctx.pending,[{name:cardName,quantity:1}]);
        """)

    def test_backgrounded_upload_cannot_restore_its_photo_after_return(self):
        self.run_js("""
          const ctx = intake();
          let complete;
          apiWrite = () => new Promise(resolve => {complete=resolve;});
          await shoot(ctx);
          document.hidden=true; document.fire('visibilitychange');
          document.hidden=false; document.fire('visibilitychange');
          complete(vision); await flush();
          assert.equal(photoCount(ctx),0);
          assert.equal(ctx.unsure.length,1);
          assert(matchingButton(ctx.result,cardName));
        """)

    def test_whole_card_retry_keeps_the_fuzzy_name_and_new_art_candidate_for_review(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [], fuzzy = 'Winter Orb';
          const weak = {ok:true,space:'home',read:{name:fuzzy,name_exact:false},
            proposals:[proposal(fuzzy,'5ed','411','name')]};
          colScanRetryPhoto = async () => 'whole-retry';
          apiWrite = async (path,body) => {
            calls.push([path,body]);
            return path.endsWith('/printings') ? ranked : body.photo === jpeg ? weak : vision;
          };
          await shoot(ctx);
          const first = ctx.unsure[0];
          same(ctx.pending, []); assert(!first.footer);
          await retryAuditPhoto(ctx,first,false);
          same(ctx.pending, []); assert.equal(ctx.unsure.length,1); assert.equal(ctx.unsure[0].id,first.id);
          assert(matchingButton(ctx.result,fuzzy)); matchingButton(ctx.result,cardName).click();
          same(ctx.pending,[{name:cardName,quantity:1}]);
          button(ctx.result,'Compare printings with photo').click(); await flush();
          same(calls.map(([path,body]) => [path,body.photo]), [
            ['/api/collection/scan',jpeg],['/api/collection/scan','whole-retry'],
            ['/api/collection/scan/printings','whole-retry']]);
          same(calls[2][1].corners,corners);
        """)

    def test_retrying_an_earlier_counted_name_restores_its_own_printing_comparison(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          const counted = {ok:true,space:'home',read:{name:cardName,name_exact:true,numbers:['222'],foil:true},
            proposals:[{...printed,how:'name'}]};
          const other = {...ELVES,read:{name:'Llanowar Elves',name_exact:true,sets:['FDN'],numbers:['227']},
            proposals:[{...ELVES.proposals[0],finishes:['nonfoil']}]};
          apiWrite = async (path,body) => {
            calls.push([path,body.photo,body.name]);
            if (path.endsWith('/printings')) return ranked;
            if (body.photo === jpeg) return counted;
            return body.photo === 'second-copy' ? other : vision;
          };
          await shoot(ctx);
          const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
          same(entry.footer,{name:cardName,number:'222',foil:true});
          colScanShrink = async () => 'second-copy'; await shoot(ctx);
          colScanRetryPhoto = async () => 'new-photo-of-first-copy';
          await retryAuditPhoto(ctx,entry,false);
          same(ctx.pending.map(c=>[c.name,c.quantity]),[[cardName,1],['Llanowar Elves',1]]);
          same(entry.footer,{name:cardName,number:'222',foil:true});
          assert(!row.printingSuggestions);
          const compare = button(ctx.result,'Compare printings with photo');
          assert(compare, ctx.message.textContent + ' ' + ctx.result.textContent);
          compare.click(); await flush();
          same(calls.at(-1),['/api/collection/scan/printings','new-photo-of-first-copy',cardName]);
          assert(!row.printingSuggestions);
        """)

    def test_different_or_late_visual_retry_cannot_attach_an_unrelated_photo(self):
        self.run_js("""
          const ctx = audit('deck');
          const known = {ok:true,space:'home',read:{name:cardName,name_exact:true,sets:['C17']},
            proposals:[{...printed,how:'name'}]};
          let finishRetry;
          apiWrite = async (_path,body) => {
            if (body.photo === jpeg) return known;
            if (body.photo === 'another-card') return {...vision,visual:{...vision.visual,names:['Forest']}};
            return new Promise(resolve => {finishRetry = resolve;});
          };
          await shoot(ctx);
          const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
          colScanRetryPhoto = async () => 'another-card';
          await retryAuditPhoto(ctx,entry,false);
          assert.equal(ctx.reviewPhotos.get(entry).photo,jpeg);
          same(ctx.pending,[{name:cardName,quantity:1}]); same(entry.footer,{name:cardName,set:'C17'});
          colScanRetryPhoto = async () => 'late-retry';
          const delayed = retryAuditPhoto(ctx,entry,false); await flush(); assert(finishRetry);
          as('user2',MAY.user2);
          finishRetry(vision); await delayed;
          assert(ctx.reviewPhotos.get(entry)?.photo !== 'late-retry');
          same(ctx.pending,[{name:cardName,quantity:1}]); same(entry.footer,{name:cardName,set:'C17'});
        """)
