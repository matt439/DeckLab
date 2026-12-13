"""A scanner's section counts and full-box review share a single session."""
import unittest

from decklab.tests import test_box_check_ui as box


@unittest.skipUnless(box.NODE, "Node.js is not installed")
class ScannerBoxDraftTests(unittest.TestCase):
    def run_js(self, code):
        box.BoxCheckUiTests.run_js(self, r"""
          reset(); state.may = {spaces:[], audit_spaces:['home']};
          const data = boxPlan(contents({sections:{Deck:[real('Forest',1,true)],Sideboard:[real('Recorded Elf',1)]},
            card_count:2}), boxMeta({scan:{available:false}})), deck = data.decks[0];
          const target = (section, snapshot = data) => scannerBoxTarget(snapshot, snapshot.decks[0],
            packBoxCheckEvidence(snapshot.decks[0]), section, () => true);
          const side = target('Sideboard').open(), session = side.cameraSession, dialog = side.sheet.dialog;
          const use = () => { button(dialog,'Finish audit').click(); button(dialog,'Use this count').click(); };
        """ + code)

    def test_box_editor_resumes_parked_section_and_retires_used_counts_after_save(self):
        self.run_js(r"""
          addScanCard(side,{name:'Recorded Elf'});
          session.choose(target('Companion'));
          const unfinished = session.active;
          addScanCard(unfinished,{name:'Kept for another count'});
          session.choose(target('Deck'));
          const mainScan = session.active;
          addScanCard(mainScan,{name:'Forest'});
          use();
          const editor = session.active;
          assert(editor.boxReview);
          same(nums(editor.sheet).map(input=>input.value), ['1','']);
          button(dialog,'Scan Sideboard').click();
          assert.equal(session.active,side);
          assert.equal(document.querySelectorAll('dialog[open]').length,1);
          assert.equal(side.pending[0].quantity,1);
          use();
          assert.equal(session.active,editor);
          same(nums(editor.sheet).map(input=>input.value), ['1','1']);
          button(dialog,'Scan Main deck').click();
          assert.equal(session.active,mainScan);
          assert.equal(mainScan.pending[0].quantity,1);
          use();
          const writes=[];
          apiWrite=async(path,body)=>{writes.push([path,body]);return boxAnswer({expected_cards:2,found_cards:2});};
          button(dialog,'Review scan findings').click();
          (button(dialog,'Accept & save check date') || button(dialog,'Save check date')).click(); await settle();
          assert.equal(writes.length,1);
          same(writes[0][1].rows, [{section:'Deck',row:0,quantity:1},{section:'Sideboard',row:0,quantity:1}]);
          assert(side.sheet.closed && mainScan.sheet.closed);
          button(dialog,'Done').click(); await settle();
          assert.equal(session.active,unfinished);
          session.choose(target('Sideboard'));
          assert.notEqual(session.active,side);
          assert.equal(session.active.pending.length,0);
        """)

    def test_existing_box_page_uses_its_same_sideboard_scanner_through_the_picker(self):
        box.BoxCheckUiTests.run_js(self, r"""
          const page=await openBoxScan();
          let side;
          const start=startCardAudit;
          globalThis.startCardAudit=target=>{side=start(target);return side;};
          button(page,'Scan Sideboard').click();
          globalThis.startCardAudit=start;
          const session=side.cameraSession, dialog=side.sheet.dialog;
          addScanCard(side,{name:'Recorded Elf'});
          const data=boxPlan(contents({sections:{Deck:[real('Recorded Elf',2),real('Forest',1,true)],
            Sideboard:[real('Recorded Elf',1)]},card_count:4}),boxMeta({scan:{available:false}}));
          const deck=data.decks[0], info={id:deck.id,title:deck.title,kind:'casual',status:'built',space:'home'};
          api=async path=>path==='/api/decks'?{decks:[info]}:data;
          side.targetButton.click();
          dialog.querySelector('[aria-label="Deck box"]').click(); await settle();
          dialog.querySelector('[aria-label="'+deck.title+'"]').click(); await settle();
          dialog.querySelector('[aria-label="Main deck"]').click(); await settle();
          assert.notEqual(session.active,side);
          addScanCard(session.active,{name:'Forest'});
          button(dialog,'Finish audit').click(); button(dialog,'Use this count').click();
          assert(session.active.boxReview);
          button(dialog,'Scan Sideboard').click();
          assert.equal(document.querySelectorAll('dialog[open]').length,1);
          assert.equal(session.active,side);
          assert.equal(side.pending[0].quantity,1);
          button(dialog,'Finish audit').click(); button(dialog,'Use this count').click();
          same(nums(session.active.sheet).map(row=>row.value),['0','1','1']);
        """)

    def test_refreshing_an_existing_target_uses_new_expectation_and_keeps_count(self):
        self.run_js(r"""
          addScanCard(side,{name:'Recorded Elf'});
          session.choose(target('Deck'));
          const physical = contents({sha256:'e'.repeat(64),sections:{Deck:[real('Forest',1,true)],
            Sideboard:[real('Forest',2,true)]},card_count:3});
          const newer = boxPlan(physical,boxMeta({expect:'e'.repeat(64),scan:{available:false}}));
          session.choose(target('Sideboard',newer));
          assert.equal(session.active,side);
          button(dialog,'Finish audit').click();
          assert(dialog.textContent.includes('Missing (2)'));
          assert(dialog.textContent.includes('Extra (1)'));
          button(dialog,'Use this count').click();
          const editor = session.active;
          assert.equal(nums(editor.sheet)[1].value,'0');
          assert.equal(extraInput(editor.sheet,'Extra card exact canonical name').value,'Recorded Elf');
          button(dialog,'Pause count').click();
          assert.equal(pausedBoxChecks.get(deck.id).expect,newer.decks[0].box_check.expect);
        """)

    def test_changed_box_rebases_full_editor_counts_extra_cards_and_placeholders(self):
        box.BoxCheckUiTests.run_js(self, r"""
          reset(); state.may={spaces:[],audit_spaces:['home']};
          const data=boxPlan(contents({sections:{Deck:[real('Forest',2,true)],Sideboard:[
            real('Leaving card',1),marker(null,1,'Old spell'),marker('Island',1,'Kept spell')]},card_count:5}),
            boxMeta({scan:{available:false}}));
          const deck=data.decks[0], side=scannerBoxTarget(data,deck,packBoxCheckEvidence(deck),'Sideboard',()=>true).open();
          const session=side.cameraSession, dialog=side.sheet.dialog;
          addScanCard(side,{name:'Leaving card'});addScanCard(side,{name:'New card'});addScanCard(side,{name:'New card'});
          dialog.querySelector('[aria-label="Counted for Unnamed physical placeholder (marked for Old spell)"]').value='2';
          dialog.querySelector('[aria-label="Counted for Island (marked for Kept spell)"]').value='3';
          button(dialog,'Finish audit').click();button(dialog,'Use this count').click();
          const box=session.active;
          found(box.sheet,0,'7');
          button(dialog,'Scan Main deck').click();
          const fresh=boxPlan(contents({sha256:'e'.repeat(64),sections:{Deck:[real('Forest',2,true)],Sideboard:[
            marker('Island',1,'Kept spell'),real('New card',1),real('Absent card',1)]},card_count:5}),
            boxMeta({expect:'e'.repeat(64),recipe_sha256:'f'.repeat(64),scan:{available:false}}));
          session.choose(scannerBoxTarget(fresh,fresh.decks[0],packBoxCheckEvidence(fresh.decks[0]),'Companion',()=>true));
          button(dialog,'Finish audit').click();button(dialog,'Use this count').click();
          assert.equal(session.active,box);
          const counted=title=>dialog.querySelector('[aria-label="'+title+'"]').value;
          assert.equal(counted('Deck: found physical quantity for Forest'),'7');
          assert.equal(counted('Sideboard: found physical quantity for New card'),'2');
          assert.equal(counted('Sideboard: found physical quantity for Absent card'),'0');
          assert.equal(counted('Sideboard: found physical quantity for Island (marked for Kept spell)'),'3');
          same(dialog.querySelectorAll('[aria-label="Extra card exact canonical name"]').map(node=>node.value),['Leaving card']);
          assert.equal(counted('Extra physical quantity'),'1');
          assert(dialog.textContent.includes('2 × Unnamed physical placeholder (marked for Old spell)'));
          button(dialog,'Pause count').click();
          assert.equal(pausedBoxChecks.get(deck.id).expect,'e'.repeat(64));
        """)

    def test_newly_expected_placeholder_needs_a_hand_count_when_the_section_reopens(self):
        self.run_js(r"""
          addScanCard(side,{name:'Recorded Elf'});
          session.choose(target('Deck'));
          const physical = contents({sha256:'e'.repeat(64),sections:{Deck:[real('Forest',1,true)],
            Sideboard:[real('Recorded Elf',1),marker('Forest',1,'Missing spell')]},card_count:3});
          const newer = boxPlan(physical,boxMeta({expect:'e'.repeat(64),scan:{available:false}}));
          session.choose(target('Sideboard',newer));
          button(dialog,'Finish audit').click();
          assert.equal(session.active,side);
          assert(!side.auditReview);
          assert.match(side.message.textContent, /Enter a whole count/);
          const hand = document.activeElement;
          assert.equal(hand.value,'');
          hand.value = '0';
          button(dialog,'Finish audit').click();
          assert(side.auditReview);
          assert.match(dialog.textContent, /Missing \(1\)/);
        """)

    def test_box_review_decline_uses_decline_copy_and_return_to_review(self):
        self.run_js(r"""
          addScanCard(side, {name: 'Recorded Elf'});
          use();
          const editor = session.active;
          assert(editor.boxReview);
          editor.sheet.discardBox();
          assert(dialog.classList.contains('sheet-confirm'));
          assert.equal(editor.sheet.heading.textContent, 'Decline this box audit?');
          assert(dialog.textContent.includes('No counts or changes will be saved.'));
          const back = button(dialog, 'Return to review');
          const decline = button(dialog, 'Decline and discard');
          assert(back && back.matches('.btn-primary'));
          assert(decline && decline.matches('.btn-danger'));
          back.click();
          assert(!dialog.classList.contains('sheet-confirm'));
          editor.sheet.dismiss();
          assert(button(dialog, 'Return to review'));
          button(dialog, 'Discard batch').click();
          assert(editor.sheet.closed);
        """)
