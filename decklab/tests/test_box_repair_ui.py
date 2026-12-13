"""Correcting the recorded box from a reviewed check: preview first, then one confirmed save."""
import unittest

from decklab.tests import test_box_check_ui as boxes
from decklab.tests.test_workspace_ui import NODE

SETUP = r'''
  const repairPreview=extra=>({preview:true,id:'casual/a',version:'target',recipe_sha256:'d'.repeat(64),result_sha256:'e'.repeat(64),
    sections:{Deck:[{kind:'card',name:'Recorded Elf',for:null,quantity:1,basic:false}]},card_count:28,
    freed:[{name:'Recorded Elf',quantity:1}],held:[],pool_unknown:false,tokens:{recorded:true,cards:['1 Dog // Beast'],no_longer_made:[],newly_made:[]},
    missing:[],extra:[],expected_cards:29,found_cards:28,...extra});
  const repairAnswer=extra=>({saved:true,id:'casual/a',revision:2,sha256:'c'.repeat(64),checked_on:'2026-10-27',recipe_sha256:'d'.repeat(64),
    result_sha256:'e'.repeat(64),freed:[],held:[],missing:[],extra:[],...extra});
  const previewButton=sheet=>button(sheet.foot,'Preview corrected box')||null;
  const repairSave=sheet=>button(sheet.foot,'Save corrected box')||null;
  const missingOne=async()=>{
    const made=await openBox(),sheet=made.sheet;
    allFound(sheet);found(sheet,2,'1');reviewButton(sheet).click();
    assert(!previewButton(sheet));assert(!repairSave(sheet));assert(!dateButton(sheet));
    selectCount(sheet.dialog,'Main deck','Recorded Elf','scanned');
    return made;
  };
'''


@unittest.skipUnless(NODE, "Node.js is not installed")
class BoxRepairUiTests(unittest.TestCase):
    def run_js(self, scenario):
        boxes.BoxCheckUiTests.run_js(self, SETUP + scenario)

    def test_matching_box_or_read_only_review_offers_no_correction(self):
        self.run_js(r'''
          let made=await openBox();reviewed(made.sheet);assert.equal(previewButton(made.sheet),null);
          made=await openBox(contents(),boxMeta({editable:false,why_not:'Not yours'}));allFound(made.sheet);found(made.sheet,2,'1');
          reviewButton(made.sheet).click();assert.equal(previewButton(made.sheet),null);
        ''')

    def test_preview_writes_with_the_review_and_shows_build_tokens_and_reservations(self):
        self.run_js(r'''
          const {sheet}=await missingOne();const calls=[];apiWrite=async(path,body)=>{calls.push([path,body]);return repairPreview({
            held:[{name:'Opt',quantity:2,owned:1,elsewhere:0,short:1}],printings_to_check:['Recorded Elf']});};
          previewButton(sheet).click();await settle();
          assert.equal(calls.length,1);assert.equal(calls[0][0],'/api/deck/box-repair');assert.equal(calls[0][1].confirm,undefined);
          assert.equal(calls[0][1].expect,'b'.repeat(64));assert.equal(calls[0][1].rows[2].quantity,1);
          for(const words of ['1 x Recorded Elf','Free for other decks again: 1 Recorded Elf','Now held by this deck: 2 Opt','1 more Opt',
            'Packed token cards stay as recorded: 1 Dog // Beast','Recheck exact printings for Recorded Elf'])assert(sheet.body.textContent.includes(words),words);
          const fullList = sheet.body.querySelector('.box-repair-list');
          assert(fullList && fullList.tag === 'details' && !fullList.open);
          assert(fullList.querySelector('summary').textContent.includes('Show full corrected box list (28 cards)'));
          assert(fullList.querySelector('.box-repair-rows'));
          const text = sheet.body.textContent;
          assert(text.indexOf('Free for other decks again:') < text.indexOf('Show full corrected box list'));
          assert(repairSave(sheet));assert(!dateButton(sheet));
        ''')

    def test_confirm_sends_the_previewed_result_then_offers_done(self):
        self.run_js(r'''
          const {sheet}=await missingOne();const calls=[];apiWrite=async(path,body)=>{calls.push(body);return body.confirm?repairAnswer():repairPreview();};
          previewButton(sheet).click();await settle();repairSave(sheet).click();await settle();
          assert.equal(calls.length,2);assert.equal(calls[1].confirm,true);assert.equal(calls[1].result_sha256,'e'.repeat(64));
          assert(button(sheet.dialog,'Done'));assert(!dateButton(sheet));assert(sheet.body.textContent.includes('The recorded box now matches this check'));
        ''')

    def test_mixed_hand_count_previews_and_saves_the_selected_quantities(self):
        self.run_js(r'''
          const {sheet}=await openBox();
          allFound(sheet);found(sheet,2,'1');found(sheet,3,'21');reviewButton(sheet).click();
          selectCount(sheet.dialog,'Main deck','Recorded Elf','scanned');
          assert(!previewButton(sheet));assert(!dateButton(sheet));
          selectCount(sheet.dialog,'Main deck','Forest','current');
          const calls=[];
          apiWrite=async(path,body)=>{calls.push([path,body]);return body.confirm?repairAnswer():repairPreview();};
          previewButton(sheet).click();await settle();
          const rows=observed();rows[2].quantity=1;
          const payload={id:'casual/a',expect:'b'.repeat(64),recipe_sha256:'d'.repeat(64),rows,extras:[]};
          same(calls,[['/api/deck/box-repair',payload]]);
          repairSave(sheet).click();await settle();
          same(calls[1],['/api/deck/box-repair',{...payload,confirm:true,result_sha256:'e'.repeat(64)}]);
          assert(button(sheet.foot,'Done'));
        ''')

    def test_corrected_box_previews_and_saves_the_reviewed_printings(self):
        self.run_js(r'''
          const elf = 'Recorded Elf';
          const edition = (set, collector_number) => ({set,collector_number,finish:'nonfoil',
            label:set.toUpperCase()+' '+collector_number,set_name:'',free:2,recorded:0});
          const {sheet} = await openBox(contents(),boxMeta({printings:{
            [elf]:{held:2,recorded:0,options:[edition('fdn','227'),edition('m19','314')]},
          }}));
          allFound(sheet);found(sheet,2,'1');
          const printing = sheet.body.querySelector(`[aria-label="${elf}: copies of M19 314 in the box"]`);
          printing.value='1';printing.fire('input');
          reviewButton(sheet).click();
          selectCount(sheet.dialog,'Main deck',elf,'scanned');
          selectCount(sheet.dialog,'Printings in box',elf,'scanned');
          const expected = {[elf]:[{set:'m19',collector_number:'314',finish:'nonfoil',quantity:1}]};
          const calls = [];
          let echoPrintings = false;
          apiWrite = async (path,payload) => {
            calls.push([path,payload]);
            return payload.confirm ? repairAnswer({printings:expected})
              : repairPreview(echoPrintings ? {printings:expected} : {});
          };
          previewButton(sheet).click();await settle();
          assert(!repairSave(sheet),'A preview that omits the chosen printings must not be confirmable');
          calls.length=0;echoPrintings=true;
          previewButton(sheet).click();await settle();
          assert.equal(calls.length,1);
          assert.equal(calls[0][0],'/api/deck/box-repair');
          same(calls[0][1].printings,expected);
          assert.equal(calls[0][1].confirm,undefined);
          const preview = sheet.body.querySelectorAll('h4').find(heading=>heading.textContent==='The corrected box record');
          assert(preview.parentNode.textContent.includes('Recorded Elf: M19 314'));
          repairSave(sheet).click();await settle();
          same(calls[1],['/api/deck/box-repair',{...calls[0][1],confirm:true,result_sha256:'e'.repeat(64)}]);
          assert(button(sheet.dialog,'Done'));
        ''')

    def test_mismatched_preview_is_refused_and_a_conflict_needs_the_plan_again(self):
        self.run_js(r'''
          const {sheet}=await missingOne();apiWrite=async()=>repairPreview({card_count:27});previewButton(sheet).click();await settle();
          assert.equal(repairSave(sheet),null);assert(sheet.body.textContent.includes("couldn't be worked out"));
          apiWrite=async(path,body)=>{if(body.confirm)throw new ApiError(409,'Changed since.');return repairPreview();};
          previewButton(sheet).click();await settle();repairSave(sheet).click();await settle();
          assert(button(sheet.dialog,'Reload plan'));assert(sheet.body.textContent.includes('Reload before'));
        ''')

    def test_unsupported_printing_notice_does_not_offer_a_save(self):
        self.run_js(r'''
          const {sheet}=await missingOne();apiWrite=async()=>repairPreview({printings_to_check:'Recorded Elf'});
          previewButton(sheet).click();await settle();
          assert(previewButton(sheet));assert.equal(repairSave(sheet),null);
          assert(sheet.body.textContent.includes("couldn't be worked out"));
        ''')

    def test_conflicting_preview_reloads_instead_of_repeating_the_old_count(self):
        self.run_js(r'''
          const {sheet}=await missingOne();apiWrite=async()=>{throw new ApiError(409,'The box changed.')};
          previewButton(sheet).click();await settle();
          assert(button(sheet.dialog,'Reload plan'));assert.equal(previewButton(sheet),null);
          assert(sheet.body.textContent.includes('The box changed.'));
        ''')

    def test_uncertain_confirmation_requires_a_fresh_read_before_another_write(self):
        self.run_js(r'''
          for(const failure of [null,new ApiError(0,'Connection lost'),new ApiError(200,'Unreadable reply'),new ApiError(503,'Unavailable')]) {
            const {sheet}=await missingOne();
            apiWrite=async(path,body)=>{if(!body.confirm)return repairPreview();if(failure)throw failure;return {};};
            previewButton(sheet).click();await settle();repairSave(sheet).click();await settle();
            assert(button(sheet.dialog,'Reload plan'));assert.equal(repairSave(sheet),null);assert(!dateButton(sheet));
            assert(sheet.body.textContent.includes('The save could not be confirmed.'));
            sheet.close();
          }
        ''')

    def test_lost_repair_response_checks_exact_previewed_record_without_a_second_save(self):
        self.run_js(r'''
          for (const applied of [true, false]) {
            const {sheet} = await missingOne();
            const sha = 'a'.repeat(64), checked = '2026-10-27';
            let writes = 0, reads = 0, finishRead;
            apiWrite = async (path, body) => {
              if (!body.confirm) return repairPreview({deck_sha256:sha});
              writes++;
              throw Error('Response lost');
            };
            api = async path => {
              assert.equal(path, '/api/deck/box-check?id=casual%2Fa'); reads++;
              return new Promise(resolve => finishRead = resolve);
            };
            previewButton(sheet).click(); await settle();
            const save = repairSave(sheet); save.click(); await settle();
            save.fire('click'); assert.equal(reads, 1); assert.equal(writes, 1);
            const expect = applied ? sha : 'b'.repeat(64);
            finishRead(boxPlan(contents({sha256:expect}), boxMeta({expect,checked_on:checked})));
            await settle(); assert.equal(writes, 1);
            assert(button(sheet.dialog, applied ? 'Done' : 'Reload plan'));
            sheet.close();
          }
        ''')

    def test_back_from_repair_preview_requires_another_preview_for_the_edited_count(self):
        self.run_js(r'''
          const {sheet} = await missingOne(), calls = [];
          apiWrite = async (path, body) => {
            calls.push(body);
            return repairPreview({card_count:body.rows[2].quantity + 27});
          };
          previewButton(sheet).click(); await settle();
          const stale = repairSave(sheet);
          button(sheet.dialog,'Back to counts').click();
          found(sheet,2,'0'); reviewButton(sheet).click();
          selectCount(sheet.dialog,'Main deck','Recorded Elf','scanned');
          stale.fire('click'); assert.equal(calls.length,1); assert(!repairSave(sheet));
          previewButton(sheet).click(); await settle();
          assert.equal(calls.length,2); assert.equal(calls[1].rows[2].quantity,0);
          assert(repairSave(sheet));
        ''')

    def test_uncertain_check_date_reads_current_generation_date_and_chosen_printings(self):
        self.run_js(r'''
          for (const mode of ['saved','other box','old date','other printing']) {
            const key = 'f'.repeat(64), sha = 'a'.repeat(64), today = '2026-10-27';
            const edition = (set, number, recorded) => ({set,collector_number:number,recorded,
              label:set,finish:'nonfoil',free:2,set_name:''});
            const printings = (one, two) => ({'Recorded Elf':{held:2,recorded:one+two,
              options:[edition('fdn','227',one),edition('m19','314',two)]}});
            const {sheet} = await openBox(contents(), boxMeta({resume_key:key,printings:printings(0,0)}));
            allFound(sheet);
            const qty = sheet.body.querySelector('[aria-label="Recorded Elf: copies of fdn in the box"]');
            qty.value='1'; qty.fire('input'); reviewButton(sheet).click();
            selectCount(sheet.dialog,'Printings in box','Recorded Elf','scanned');
            let reads = 0, writes = 0;
            apiWrite = async () => { writes++; throw new ApiError(503,'Lost response'); };
            api = async path => {
              assert.equal(path,'/api/deck/box-check?id=casual%2Fa'); reads++;
              const fresh = boxPlan(contents({sha256:sha}), boxMeta({expect:sha,
                resume_key:mode==='other box'?'c'.repeat(64):key,
                checked_on:mode==='old date'?'2026-10-26':today,
                printings:mode==='other printing'?printings(0,1):printings(1,0)}));
              return {...fresh,today};
            };
            button(sheet.dialog,'Save printings and check date').click(); await settle();
            assert.equal(writes,1); assert.equal(reads,1);
            assert(button(sheet.dialog,mode==='saved'?'Done':'Reload plan'),mode);
            sheet.close();
          }
        ''')
