"""Reconcile physical copies within the scanner sheet, using fixture observations only."""
import json
import subprocess
import unittest

from decklab.tests.test_collection_scan_ui import FIXTURE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class CardAuditResultTests(unittest.TestCase):
    def run_js(self, scenario):
        setup = """
          draw();
          const writes = [];
          apiWrite = async (...args) => { writes.push(args); throw Error('Unexpected write'); };
          const open = (mode, rows, extras = {}) => startCardAudit({
            title: 'Audit test', instructions: 'Count the physical cards.', space: 'home',
            current: () => true, scan: {available: false}, mode, rows, ...extras});
          const count = (ctx, p, copies) => { for (let i=0; i<copies; i++) addScanCard(ctx, p); };
          const finish = ctx => foot(ctx, 'finish').click();
          const words = ctx => ctx.sheet.body.textContent;
        """
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + setup + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_wrong_finish_does_not_net_against_expected_copy_or_untracked_basic(self):
        self.run_js("""
          const elves = ELVES.proposals[0];
          const ctx = open('section', [{...elves, quantity:2, estimated:true}], {excludedNames:['Forest']});
          count(ctx, {...elves, finish:'foil'}, 2);
          count(ctx, proposal('Forest', 'tst', '01', 'name and number'), 3);
          finish(ctx);
          assert(words(ctx).includes('2 counted · 2 expected'));
          assert(words(ctx).includes('Missing (2)') && words(ctx).includes('Extra (2)'));
          assert(words(ctx).includes('Non-foil') && words(ctx).includes('Foil') && words(ctx).includes('2 expected (estimate)'));
          assert(words(ctx).includes('Outside this audit') && words(ctx).includes('3 × Forest'));
          assert(!words(ctx).includes('No extras.'));
          foot(ctx, 'back').click();
          assert.equal(ctx.pending.reduce((n,row)=>n+row.quantity,0),5);
          same(writes, []);
        """)

    def test_deck_combines_editions_and_sections_and_counts_basics_and_markers(self):
        self.run_js("""
          const marker = 'Unspecified stand-in for Opt';
          const ctx = open('deck', [{name:'Llanowar Elves', quantity:2}, {name:'Forest', quantity:1},
            {name:marker, quantity:1, manual:true}]);
          count(ctx, ELVES.proposals[0], 1); count(ctx, {...ELVES.proposals[1], finish:'foil'}, 1);
          count(ctx, proposal('Forest', 'tst', '01', 'name and number'), 1);
          finish(ctx);
          assert(!foot(ctx,'done'));
          const hand = ctx.sheet.body.querySelector('[aria-label="Counted for Unspecified stand-in for Opt"]');
          assert.equal(document.activeElement, hand);
          hand.value = '1'; finish(ctx);
          assert(words(ctx).includes('4 counted · 4 expected'));
          assert(words(ctx).includes('All expected cards accounted for. No extras.'));
          foot(ctx,'back').click(); assert.equal(hand.value, '1');
          hand.value='0'; finish(ctx);
          assert(words(ctx).includes('Missing (1)') && words(ctx).includes(marker));
          foot(ctx,'done').click(); assert(!ctx.sheet.closed);
          button(ctx.sheet.dialog,'Keep scanning').click(); assert(ctx.auditReview);
          foot(ctx,'done').click(); button(ctx.sheet.dialog,'Discard batch').click();
          assert(ctx.sheet.closed); same(writes, []);
        """)

    def test_empty_stack_reports_entire_expected_list_and_equal_counts_disclose_skipped_photos(self):
        self.run_js("""
          const ctx = open('deck', [{name:'Llanowar Elves', quantity:3}]);
          finish(ctx);
          assert(words(ctx).includes('Missing (3)') && words(ctx).includes('0 counted · 3 expected'));
          foot(ctx,'back').click();
          count(ctx, ELVES.proposals[0], 3);
          drawScanResult(ctx, {proposals:[], message:'Unreadable'});
          finish(ctx); assert(!foot(ctx,'done'));
          button(ctx.sheet.body,'Keep for review').click(); finish(ctx);
          assert(words(ctx).includes('1 photo kept for review') && !words(ctx).includes('All expected cards accounted for.'));
          assert(!foot(ctx,'done'));
          const identify = foot(ctx,'skipped');
          as('user2', MAY.user2); identify.click(); assert(ctx.auditReview); assert(!ctx.sheet.closed);
          same(writes, []);
        """)

    def test_recount_fixes_misread_finish_and_hand_count_together_without_changing_inventory(self):
        self.run_js("""
          const printing = ELVES.proposals[0];
          const token = {key:'token-a', name:'Physical token', manual:true, quantity:1};
          const ctx = open('section', [{...printing, quantity:2}, token]);
          count(ctx, {...printing, finish:'foil'}, 2);
          ctx.sheet.body.querySelector('[aria-label="Counted for Physical token"]').value = '0';
          finish(ctx);
          const recount = () => button(ctx.sheet.body, 'Recount differences').click();
          recount();
          const inputs = ctx.sheet.body.querySelectorAll('input');
          const foil = inputs.find(input => input.getAttribute('aria-label').endsWith('Foil'));
          const regular = inputs.find(input => input.getAttribute('aria-label').endsWith('Non-foil'));
          const marker = inputs.find(input => input.getAttribute('aria-label').endsWith('Physical token'));
          foil.value = '0'; regular.value = '2'; marker.value = '-1';
          foot(ctx, 'review-recount').click(); assert.equal(document.activeElement, marker);
          assert.equal(ctx.pending[0].finish, 'foil'); assert.equal(ctx.pending[0].quantity, 2);
          marker.value = '1'; foot(ctx, 'review-recount').click();
          assert(words(ctx).includes('All expected cards accounted for.'));
          foot(ctx, 'back').click();
          assert.equal(ctx.pending.length,1); assert.equal(ctx.pending[0].quantity,2);
          assert.equal(ctx.pending[0].finish, 'nonfoil');
          assert.equal(ctx.sheet.body.querySelector('[aria-label="Counted for Physical token"]').value, '1');
          assert.equal(writes.length, 0);
        """)

    def test_recount_cancel_preserves_counts_and_a_deck_reduction_does_not_guess_printings(self):
        self.run_js("""
          const ctx = open('deck', [{name:'Llanowar Elves', quantity:1}]);
          for (const p of ELVES.proposals) addScanCard(ctx, {name:p.name, printingSuggestion:p});
          finish(ctx);
          button(ctx.sheet.body, 'Recount differences').click();
          let qty = ctx.sheet.body.querySelector('input'); qty.value = '0'; foot(ctx, 'cancel-recount').click();
          assert(words(ctx).includes('2 counted · 1 expected'));
          button(ctx.sheet.body, 'Recount differences').click();
          qty = ctx.sheet.body.querySelector('input'); qty.value = '1'; foot(ctx, 'review-recount').click();
          assert(words(ctx).includes('1 counted · 1 expected'));
          same(ctx.pending[0].printingSuggestions, []); assert.equal(writes.length, 0);
        """)

    def test_identify_skipped_scan_keeps_the_session_and_reenables_review(self):
        self.run_js("""
          const ctx = open('deck', [{name:'Llanowar Elves', quantity:2}], {
            review: ({skipped}) => ({save: skipped ? null : () => {}})});
          count(ctx, ELVES.proposals[0], 1);
          drawScanResult(ctx, {proposals:[{...ELVES.proposals[0],how:'name'}]});
          button(ctx.sheet.body, 'Keep for review').click(); finish(ctx);
          assert(!foot(ctx, 'save-audit'));
          assert(!foot(ctx,'done')); assert.equal(ctx.sheet.foot.querySelector('.btn-primary'),foot(ctx,'skipped'));
          button(ctx.sheet.foot, 'Review unidentified photos').click();
          assert.equal(ctx.unsure.length,1); assert.equal(ctx.pending[0].quantity,1);
          ctx.checkList.querySelector('.col-scan-pick').click();
          drawScanResult(ctx, {proposals:[], message:'No card in frame'});
          button(ctx.sheet.body, 'Empty or duplicate photo').click();
          finish(ctx); assert(foot(ctx, 'save-audit'));
          assert(words(ctx).includes('2 counted · 2 expected'));
          assert.equal(writes.length,0);
        """)

    def test_section_count_can_remove_one_duplicate_and_an_earlier_wrong_card_after_finish(self):
        self.run_js("""
          const elves = ELVES.proposals[0], wrong = GHALTA.proposals[0];
          const ctx = open('section', [{...elves,quantity:1}]);
          count(ctx, wrong, 1); count(ctx, elves, 2); finish(ctx);
          foot(ctx,'back').click();
          assert.equal(document.activeElement, ctx.counted);
          const one = name => pick(ctx, 'Remove one copy of ' + name + ' from this batch');
          const duplicate = one(elves.name);
          duplicate.click(); duplicate.click(); // Detached control cannot remove the other copy.
          same(ctx.pending.map(c => [c.name,c.quantity]), [[wrong.name,1],[elves.name,1]]);
          one(wrong.name).click(); finish(ctx);
          assert(words(ctx).includes('1 counted · 1 expected'));
          assert(words(ctx).includes('No extras'));
          assert(!words(ctx).includes(wrong.name));
          same(writes, []);
        """)

    def test_identical_deck_copies_keep_the_remaining_printing_after_removing_one(self):
        self.run_js("""
          const ctx = open('deck', []), elves = {...ELVES.proposals[0],
            printingSuggestion:{set:'fdn',collector_number:'227',finish:'foil'}};
          count(ctx, elves, 2);
          button(ctx.list,'Remove one copy').click();
          same(ctx.pending.map(c => [c.quantity,c.printingSuggestions]), [[1,[{...elves.printingSuggestion,quantity:1}]]]);
          same(writes, []);
        """)

    def test_wrong_section_photo_skipped_earlier_can_be_excluded_without_an_unidentified_copy(self):
        self.run_js("""
          const elves = ELVES.proposals[0];
          const ctx = open('section', [{...elves,quantity:1}]);
          count(ctx, elves, 1);
          drawScanResult(ctx, {proposals:[], message:'Read failed'}, 'Photo 2');
          button(ctx.checks, 'Keep for review').click(); finish(ctx);
          assert.equal(ctx.skipped, 1);
          button(ctx.sheet.foot, 'Review unidentified photos').click();
          button(ctx.checks, 'Exclude from this section').click();
          assert.equal(ctx.skipped, 0); same(ctx.skippedEntries, []); same(ctx.unsure, []);
          finish(ctx);
          assert(words(ctx).includes('1 counted · 1 expected'));
          assert(!words(ctx).includes('photo kept for review'));
          same(writes, []);
        """)

    def test_deck_photo_survives_a_missing_hand_count_and_a_round_trip_through_finish(self):
        self.run_js("""
          const marker = {name:'Marked placeholder', key:'marker', manual:true, quantity:1};
          const ctx = open('deck', [marker], {scan:{available:true}});
          const p = ELVES.proposals[0];
          drawScanResult(ctx,{read:{name_exact:true,name:p.name},proposals:[{...p,how:'name'}]},
            'Photo 1',null,'aW1hZ2U=');
          const card = ctx.pending[0], entry = ctx.retryCopies.get(card)[0];
          const hand = ctx.sheet.body.querySelector('[aria-label="Counted for Marked placeholder"]');
          finish(ctx); assert(!ctx.auditReview); assert.equal(document.activeElement,hand);
          assert.equal(ctx.reviewPhotos.get(entry).photo,'aW1hZ2U=');
          hand.value='0'; finish(ctx); assert(ctx.auditReview);
          foot(ctx,'back').click();
          assert.equal(ctx.reviewPhotos.get(entry).photo,'aW1hZ2U=');
          assert.equal(card.quantity,1); same(writes,[]);
          ctx.sheet.close(); assert.equal(ctx.reviewPhotos.size,0);
        """)

    def test_recount_to_zero_and_tab_hiding_restore_capacity_without_losing_other_counts(self):
        self.run_js("""
          const elves = ELVES.proposals[0], extra = GHALTA.proposals[0];
          const ctx = open('deck', [{name:elves.name, quantity:48}], {scan:{available:true, printing_review:true}});
          let next = elves, finishComparison;
          apiWrite = async path => path.endsWith('/printings') ? new Promise(resolve => { finishComparison = resolve; }) :
            {ok:true,space:'home',read:{name_exact:true,name:next.name},proposals:[{...next,how:'name'}]};
          for (let i=0; i<48; i++) await shoot(ctx);
          next = extra;
          await shoot(ctx);
          colScanRememberCapture(ctx,'Photo 50'); await shoot(ctx);
          const [kept, removed] = ctx.pending, keptEntries = [...ctx.retryCopies.get(kept)];
          const staleUndo = ctx.lastCapture;
          assert.equal(staleUndo.card,removed); assert.equal(ctx.reviewPhotos.size,50); assert(ctx.input.disabled);
          finish(ctx); button(ctx.sheet.body,'Recount differences').click();
          ctx.sheet.body.querySelector('input').value='0'; foot(ctx,'review-recount').click();
          assert(ctx.auditReview); foot(ctx,'back').click();
          same(ctx.pending.map(c => [c.name,c.quantity]),[[elves.name,48]]);
          assert.equal(ctx.reviewPhotos.size,48); assert(!ctx.input.disabled); assert(colScanCanHoldPhoto(ctx));
          assert(!ctx.retryCopies.has(removed)); assert(!ctx.deckCaptures.has(removed));
          assert.equal(ctx.lastCapture,null); assert(!colScanUndoCapture(ctx,staleUndo));
          assert(!ctx.latestRetry); assert(keptEntries.every(entry => ctx.reviewPhotos.has(entry) && colScanRetryExists(ctx,entry)));

          next=elves; await shoot(ctx); await shoot(ctx);
          assert(ctx.input.disabled); assert(!colScanCanHoldPhoto(ctx));
          const compare = ctx.result.querySelector('.col-scan-compare-photo');
          button(compare,'Compare printings with photo').click(); await flush(); assert(finishComparison);
          finish(ctx);
          finishComparison({ok:true,space:'home',name:elves.name,proposals:[],message:'No reference pictures.'}); await flush();
          assert(compare.textContent.includes('No reference pictures.'));
          document.hidden=true; document.fire('visibilitychange');
          document.hidden=false; document.fire('visibilitychange');
          assert(ctx.auditReview); foot(ctx,'back').click();
          assert(!compare.isConnected); assert(!ctx.result.querySelector('.col-scan-compare-photo'));
          assert.equal(ctx.reviewPhotos.size,0); assert.equal(kept.quantity,50);
          assert(!ctx.input.disabled); assert(colScanCanHoldPhoto(ctx));
          await shoot(ctx); assert.equal(kept.quantity,51);
        """)

    def test_skipped_deck_and_storage_copies_return_with_their_own_photos_until_the_tab_is_hidden(self):
        self.run_js("""
          for (const mode of ['deck','section']) for (const hideTab of [false,true]) {
            const ctx = open(mode, [], {scan:{available:true}});
            const photos = ['aW1hZ2UtMQ==', 'aW1hZ2UtMg=='];
            for (const [index, photo] of photos.entries()) {
              drawScanResult(ctx, {proposals:[],message:'Unreadable'}, 'Photo ' + (index + 1), null, photo);
            }
            const [first,second] = ctx.unsure;
            for (const entry of [first,second]) {
              const row = ctx.checkList.querySelector('[data-scan-photo="' + entry.id + '"]');
              button(row,'Keep for review').click();
            }
            assert.equal(ctx.skipped,2); finish(ctx); assert(ctx.auditReview);
            assert.equal(ctx.reviewPhotos.get(first).photo,photos[0]); assert.equal(ctx.reviewPhotos.get(second).photo,photos[1]);
            if (hideTab) {
              document.hidden=true; document.fire('visibilitychange');
              document.hidden=false; document.fire('visibilitychange');
              assert.equal(ctx.reviewPhotos.size,0); assert.equal(ctx.skipped,2);
            }
            assert(!foot(ctx,'done')); assert.equal(ctx.sheet.foot.querySelector('.btn-primary'),foot(ctx,'skipped'));
            foot(ctx,'skipped').click();
            assert.equal(ctx.unsure[0],first); assert.equal(ctx.unsure[1],second);
            for (const [index, entry] of [first,second].entries()) {
              const row = ctx.checkList.querySelector('[data-scan-photo="' + entry.id + '"]');
              const photo = row.querySelector('.col-scan-source-photo');
              if (hideTab) assert(!photo);
              else assert.equal(photo.querySelector('img').getAttribute('src'),'data:image/jpeg;base64,' + photos[index]);
              button(row,mode === 'deck' ? 'Empty or duplicate photo' : 'Exclude from this section').click();
              assert(!ctx.reviewPhotos.has(entry)); assert(!ctx.unsure.includes(entry)); same(ctx.pending,[]);
              if (!hideTab && entry === first) assert.equal(ctx.reviewPhotos.get(second).photo,photos[1]);
            }
            finish(ctx); assert.equal(ctx.reviewPhotos.size,0);
            assert(words(ctx).includes('0 counted · 0 expected')); assert(!words(ctx).includes('photo kept for review'));
            ctx.sheet.close();
          }
          same(writes,[]);
        """)

    def test_skipped_deck_and_storage_photos_at_the_byte_limit_can_be_reopened_before_finishing(self):
        self.run_js("""
          const image = 'A'.repeat(Math.floor(4 * 1024 * 1024 / 3) * 4);
          for (const mode of ['deck','section']) {
            const ctx = open(mode, [], {scan:{available:true}});
            let number = 0;
            while (!ctx.input.disabled && number < 14) {
              drawScanResult(ctx,{proposals:[],message:'Unreadable'},'Photo ' + (++number),null,image);
              button(ctx.checks,'Keep for review').click();
            }
            assert(ctx.input.disabled && number > 0 && number < 14);
            assert.equal(ctx.unsure.length,0); assert.equal(ctx.skipped,number); assert.equal(ctx.reviewPhotos.size,number);
            const first = ctx.skippedEntries[0], second = ctx.skippedEntries[1];
            foot(ctx,'skipped').click();
            assert(!ctx.auditReview); assert.equal(ctx.unsure[0],first); assert.equal(ctx.unsure[1],second);
            const firstRow = ctx.checkList.querySelector('[data-scan-photo="' + first.id + '"]');
            button(firstRow,mode === 'deck' ? 'Empty or duplicate photo' : 'Exclude from this section').click();
            assert(!ctx.input.disabled); assert(!ctx.reviewPhotos.has(first)); assert.equal(ctx.reviewPhotos.get(second).photo,image);
            assert.equal(ctx.unsure.length,number - 1); same(ctx.pending,[]); same(writes,[]);
            ctx.sheet.close(); assert.equal(ctx.reviewPhotos.size,0);
          }
        """)
