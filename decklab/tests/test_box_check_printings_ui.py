"""Check box's wide sheet and its "Which printing?" choices, over fixture APIs only."""
import unittest

from decklab.tests import test_box_check_ui as box_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js is not installed")
class BoxCheckPrintingsUiTests(unittest.TestCase):
    def run_js(self, scenario):
        box_ui.BoxCheckUiTests.run_js(self, r'''
          const option=(set,number,free,recorded=0,finish='nonfoil')=>({set,collector_number:number,finish,
            label:set.toUpperCase()+' '+number+(finish==='nonfoil'?'':' '+finish),set_name:'',free,recorded});
          const offers=extra=>({'Recorded Elf':{held:2,recorded:1,options:[option('fdn','227',2,1),option('m19','314',1)]},
            'Recorded commander':{held:1,recorded:0,options:[option('sld','1',1),option('sld','2',0)]},...extra});
          const openPrintings=async(printings=offers())=>openBox(contents(),boxMeta({printings}));
          const labelled=(sheet,label)=>[...sheet.body.querySelectorAll('input'),...sheet.body.querySelectorAll('select')].find(node=>node.getAttribute('aria-label')===label);
          const elfCount=(sheet,label)=>labelled(sheet,'Recorded Elf: copies of '+label+' in the box');
          const commander=sheet=>labelled(sheet,'Recorded commander: which printing is in the box');
          const pick=(node,value)=>{node.value=value;node.fire('input');node.fire('change');};
        ''' + scenario)

    def test_complete_printing_swap_is_offered_even_when_total_matches(self):
        self.run_js(r'''
          const name='Recorded Elf';
          const fdn={set:'fdn',collector_number:'227',finish:'nonfoil',quantity:1};
          const m19={set:'m19',collector_number:'314',finish:'foil',quantity:1};
          const catalog = offers({[name]:{held:2,recorded:1,options:[
            option('fdn','227',2,1),option('m19','314',2,0,'foil')]}});
          const count=new Map([[name,2]]);
          const evidence=new Map([[name,[
            {section:'Deck',counted:1,printingSuggestions:[m19]},
            {section:'Sideboard',counted:1,printingSuggestions:[fdn]}]]]);
          const [diff]=boxAuditPrintingDifferences(catalog,evidence,{},count);
          same(diff.currentLines,[fdn]);same(diff.scannedLines,[fdn,m19]);
          assert(diff.current.includes('1 × printing unrecorded'));assert(diff.scanned.includes('M19 314 · Foil'));
          const swapped = boxAuditPrintingDifferences(catalog,new Map([[name,[
            {section:'Deck',counted:2,printingSuggestions:[{...m19,quantity:2}]}]]]),{},count);
          assert.notEqual(swapped[0].key,diff.key);
        ''')

    def test_partial_unknown_or_unavailable_printings_preserve_saved_assignments(self):
        self.run_js(r'''
          const name='Recorded Elf',m19={set:'m19',collector_number:'314',finish:'nonfoil',quantity:1};
          const fdn={set:'fdn',collector_number:'227',finish:'nonfoil',quantity:1};
          const compare = (rows,count) => boxAuditPrintingDifferences(offers(),new Map([[name,rows]]),{},new Map([[name,count]]));
          const part = (counted,printingSuggestions) => ({section:'Deck',counted,printingSuggestions});
          // Partial scan matching the recorded printing creates no noise.
          same(compare([part(1,[fdn])],2),[]);
          same(compare([part(1,[{...fdn,finish:''}])],1),[]);
          // Partial or finish-unconfirmed scan that conflicts with the recorded printing surfaces a blocked diff.
          const [partialMismatch]=compare([part(1,[m19])],2);
          assert(partialMismatch.disabledReason.includes('Only some copies had their printing scanned'));
          const [partialSection]=compare([part(2,[m19])],2);
          assert(partialSection.disabledReason.includes('Only some copies had their printing scanned'));
          const [unconfirmedFinish]=compare([part(1,[{...m19,finish:''}])],1);
          assert(unconfirmedFinish.disabledReason.includes('Finish unconfirmed in scan'));
          const [wrong]=compare([part(1,[{...m19,collector_number:'7'}])],1);
          assert(wrong.disabledReason.includes('Not in your collection'));assert(wrong.scanned.includes('M19 7'));
          const [reserved]=compare([part(2,[{...m19,quantity:2}])],2); // only one free
          assert(reserved.disabledReason.includes('too few available'));assert(reserved.scanned.includes('2 × M19 314'));
          same(compare([part(1,[{...m19,quantity:-1}])],1),[]);
        ''')

    def test_single_owned_edition_is_distinguished_from_recorded_and_wrong_finish(self):
        self.run_js(r'''
          const name='Recorded Elf';
          const meta={printings:{},audit_printings:{[name]:{held:2,recorded:0,options:[option('fdn','227',2)]}}};
          const allOffers=boxCheckPrintingOffers(meta,true);
          same(boxCheckPrintingOffers(meta),{});
          const compare=(set,number,finish,count)=>boxAuditPrintingDifferences(allOffers,new Map([[name,[{
            section:'Deck',counted:2,printingSuggestions:[{set,collector_number:number,finish,quantity:count}]
          }]]]),{},new Map([[name,2]]));
          same(compare('fdn','227','nonfoil',2),[]);
          const [other]=compare('m19','314','',1);
          assert(other.current.includes('printing unrecorded (only owned printing: FDN 227 · Non-foil)'));
          assert(other.scanned.includes('M19 314 · finish unconfirmed'));assert(other.scanned.includes('1 × printing unrecorded'));
          assert(other.disabledReason);
          const [foil]=compare('fdn','227','foil',2);
          assert(foil.disabledReason);assert(foil.scanned.includes('2 × FDN 227 · Foil'));
        ''')

    def test_manual_printing_choice_overrides_observed_evidence_and_can_clear(self):
        self.run_js(r'''
          const name='Recorded Elf',fdn={set:'fdn',collector_number:'227',finish:'nonfoil',quantity:1},
            m19={set:'m19',collector_number:'314',finish:'nonfoil',quantity:1};
          const evidence=new Map([[name,[{section:'Deck',counted:1,printingSuggestions:[m19]}]]]);
          const count=new Map([[name,1]]);
          const [cleared]=boxAuditPrintingDifferences(offers(),evidence,{[name]:[]},count);
          same(cleared.scannedLines,[]);assert(cleared.scanned.includes('printing unrecorded'));
          same(boxAuditPrintingDifferences(offers(),evidence,{[name]:[fdn]},count),[]);
          const [manual]=boxAuditPrintingDifferences(offers(),new Map(),{[name]:[m19]},count);
          same(manual.scannedLines,[m19]);
        ''')

    def test_unowned_extra_printing_is_disabled_to_prevent_preview_400(self):
        self.run_js(r'''
          const name='Spare Elf',p={set:'m19',collector_number:'314',finish:'foil',quantity:1};
          const diff=(p,count)=>boxAuditPrintingDifferences({},new Map([[name,[
            {section:'Sideboard',counted:count,printingSuggestions:[p]}
          ]]]),{},new Map([[name,count]]));
          const [extra]=diff(p,1);
          same(extra.currentLines,[]);same(extra.scannedLines,[p]);
          assert(extra.disabledReason.includes('Not in your collection'));
          same(diff({...p,finish:''},1),[]);same(diff(p,2),[]);
        ''')

    def test_sheet_is_wide_and_only_offered_cards_get_a_picker(self):
        self.run_js(r'''
          const {sheet}=await openPrintings();
          assert(sheet.dialog.getAttribute('class').includes('sheet-wide'));assert(sheet.dialog.classList.contains('box-check-sheet'));
          assert.equal(sheet.body.querySelectorAll('.box-check-printing').length,2);
          assert(commander(sheet));assert.equal(commander(sheet).value,'');
          assert.equal(elfCount(sheet,'FDN 227').value,'1');assert.equal(elfCount(sheet,'M19 314').value,'0');
          assert(sheet.body.textContent.includes('Which printing?'));assert(sheet.body.textContent.includes('choose which you found in the box to record them with the date'));
          assert(sheet.body.textContent.includes('SLD 2 (all in other boxes)'));
        ''')

    def test_no_offers_or_malformed_offers_show_no_picker(self):
        self.run_js(r'''
          for(const printings of [null,{},[],{'Recorded Elf':{held:2,recorded:0,options:[option('fdn','227',2)]}},
              {'Recorded Elf':{held:2,recorded:5,options:[option('fdn','227',2),option('m19','314',1)]}},
              {'Recorded Elf':{held:2,recorded:0,options:[option('fdn','227',2),option('fdn','227',2)]}}]){
            const {sheet}=await openPrintings(printings);assert.equal(sheet.body.querySelectorAll('.box-check-printing').length,0,JSON.stringify(printings));
            assert(!sheet.body.textContent.includes('Which printing?'));
          }
        ''')

    def test_unchanged_choices_send_no_printings(self):
        self.run_js(r'''
          const {sheet}=await openPrintings();reviewed(sheet);assert(!sheet.body.textContent.includes('Printings to record'));
          let body;apiWrite=async(path,payload)=>{body=payload;return boxAnswer();};dateButton(sheet).click();await settle();
          assert(!('printings' in body));assert(button(sheet.dialog,'Done'));
        ''')

    def test_changed_choices_are_reviewed_then_sent_with_the_date(self):
        self.run_js(r'''
          const {sheet}=await openPrintings();pick(commander(sheet),'0');pick(elfCount(sheet,'FDN 227'),'1');pick(elfCount(sheet,'M19 314'),'1');
          reviewed(sheet);resolveAll(sheet.dialog,'scanned');const text=sheet.body.textContent;
          assert(text.includes('Printings to record'));assert(text.includes('Recorded commander: SLD 1'));assert(text.includes('Recorded Elf: FDN 227, M19 314'));
          let body;apiWrite=async(path,payload)=>{body=payload;return boxAnswer({printings_changed:true});};button(sheet.dialog,'Save printings and check date').click();await settle();
          same(body.printings,{'Recorded commander':[{set:'sld',collector_number:'1',finish:'nonfoil',quantity:1}],
            'Recorded Elf':[{set:'fdn',collector_number:'227',finish:'nonfoil',quantity:1},{set:'m19',collector_number:'314',finish:'nonfoil',quantity:1}]});
          assert(button(sheet.dialog,'Done'));assert(sheet.body.textContent.includes('the printings chosen were saved'));
        ''')

    def test_clearing_a_recorded_choice_sends_an_empty_list(self):
        self.run_js(r'''
          const {sheet}=await openPrintings();pick(elfCount(sheet,'FDN 227'),'0');reviewed(sheet);
          selectCount(sheet.dialog,'Printings in box','Recorded Elf','scanned');
          assert(sheet.body.textContent.includes('Recorded Elf: not recorded'));
          let body;apiWrite=async(path,payload)=>{body=payload;return boxAnswer({printings_changed:true});};button(sheet.dialog,'Save printings and check date').click();await settle();
          same(body.printings,{'Recorded Elf':[]});
        ''')

    def test_out_of_range_choices_block_review(self):
        self.run_js(r'''
          const {sheet}=await openPrintings();allFound(sheet);assert(!reviewButton(sheet).disabled);
          pick(elfCount(sheet,'M19 314'),'2');assert(reviewButton(sheet).disabled);
          pick(elfCount(sheet,'M19 314'),'1');pick(elfCount(sheet,'FDN 227'),'2');assert(reviewButton(sheet).disabled);
          pick(elfCount(sheet,'FDN 227'),'1');assert(!reviewButton(sheet).disabled);
          pick(elfCount(sheet,'FDN 227'),'1.5');assert(reviewButton(sheet).disabled);
        ''')

    def test_printing_changes_cannot_claim_more_than_the_copies_found(self):
        self.run_js(r'''
          const {sheet}=await openPrintings();allFound(sheet);found(sheet,2,'1');
          pick(elfCount(sheet,'M19 314'),'1');reviewButton(sheet).click();
          resolveAll(sheet.dialog,'scanned');
          assert(button(sheet.dialog,'Preview chosen values').disabled);
          assert(sheet.body.textContent.includes('Recorded Elf: printings chosen for 2 copies, selected 1.'));
          let writes=0;apiWrite=async()=>{writes++;throw Error('Should not write');};
          button(sheet.dialog,'Preview chosen values').fire('click');assert.equal(writes,0);
          button(sheet.dialog,'Back to counts').click();extraCard(sheet,'Recorded Elf','1','Sideboard');
          reviewButton(sheet).click();resolveAll(sheet.dialog,'scanned');assert(!button(sheet.dialog,'Preview corrected box').disabled);
        ''')

    def test_receipt_must_agree_about_printings(self):
        self.run_js(r'''
          for(const [change,answer,ok] of [[true,{printings_changed:false,saved:true},false],[false,{printings_changed:true},false],
              [true,{printings_changed:'yes'},false],[true,{printings_changed:true,saved:true,checked_on:'2026-10-27'},true]]){
            const meta=boxMeta({printings:offers(),checked_on:'2026-10-27'}),current=await openBox(contents(),meta);
            if(change)pick(commander(current.sheet),'0');reviewed(current.sheet);
            if(change)resolveAll(current.sheet.dialog,'scanned');
            apiWrite=async()=>boxAnswer(answer);
            (change?button(current.sheet.dialog,'Save printings and check date'):dateButton(current.sheet)).click();await settle();
            assert.equal(Boolean(button(current.sheet.dialog,'Done')),ok,JSON.stringify([change,answer]));
          }
        ''')

    def test_reviewed_choices_lock_until_back_to_counts(self):
        self.run_js(r'''
          const {sheet}=await openPrintings();reviewed(sheet);assert(commander(sheet).disabled);assert(elfCount(sheet,'FDN 227').disabled);
          button(sheet.dialog,'Back to counts').click();assert(!commander(sheet).disabled);
        ''')

    def test_a_recorded_single_copy_choice_is_what_the_guards_restore(self):
        self.run_js(r'''
          const {sheet}=await openPrintings(offers({'Recorded commander':{held:1,recorded:1,options:[option('sld','1',0,1),option('sld','2',1)]}}));
          const select=commander(sheet);assert.equal(select.value,'0');reviewed(sheet);
          select.value='';select.fire('change');assert.equal(select.value,'0');
          button(sheet.dialog,'Back to counts').click();pick(select,'');reviewButton(sheet).click();
          selectCount(sheet.dialog,'Printings in box','Recorded commander','scanned');
          assert(sheet.body.textContent.includes('Recorded commander: not recorded'));
        ''')
