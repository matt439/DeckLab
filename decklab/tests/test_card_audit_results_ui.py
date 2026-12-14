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
          assert(words(ctx).includes('All 4 expected cards accounted for. No differences.'));
          assert(ctx.sheet.body.querySelector('.audit-summary').getAttribute('class').includes('box-good'));
          foot(ctx,'back').click(); assert.equal(hand.value, '1');
          hand.value='0'; finish(ctx);
          assert(words(ctx).includes('Missing (1)') && words(ctx).includes(marker));
          assert(!foot(ctx,'back').getAttribute('class').includes('btn-primary'));
          assert(foot(ctx,'done').getAttribute('class').includes('btn-primary'));
          foot(ctx,'done').click();
          assert(ctx.sheet.closed); assert(!ctx.auditReview); same(writes, []);
        """)

    def test_empty_stack_reports_expected_list_and_equal_counts_disclose_unresolved_photos(self):
        self.run_js("""
          const ctx = open('deck', [{name:'Llanowar Elves', quantity:3}]);
          finish(ctx);
          assert(words(ctx).includes('Missing (3)') && words(ctx).includes('0 counted · 3 expected'));
          foot(ctx,'back').click();
          count(ctx, ELVES.proposals[0], 3);
          drawScanResult(ctx, {proposals:[], message:'Unreadable'});
          finish(ctx); assert(ctx.auditReview);
          assert(words(ctx).includes('1 unresolved photo') && !words(ctx).includes('All expected cards accounted for.'));
          assert(!foot(ctx,'done'));
          const identify = foot(ctx,'checks');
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
          assert(words(ctx).includes('All 3 expected cards accounted for. No differences.'));
          foot(ctx, 'back').click();
          assert.equal(ctx.pending.length,1); assert.equal(ctx.pending[0].quantity,2);
          assert.equal(ctx.pending[0].finish, 'nonfoil');
          assert.equal(ctx.sheet.body.querySelector('[aria-label="Counted for Physical token"]').value, '1');
          assert.equal(writes.length, 0);
        """)

    def test_recount_applies_selected_copies_and_hand_counts_together(self):
        self.run_js("""
          const ctx = open('deck', [{name:'Llanowar Elves', quantity:2}, {name:'Stand-in', quantity:1, manual:true}]);
          const hand = ctx.sheet.body.querySelector('[aria-label="Counted for Stand-in"]');
          hand.value = '0';
          const [fdn, m19] = ELVES.proposals;
          for (const p of [fdn,fdn,fdn,m19,m19]) addScanCard(ctx, {name:p.name, printingSuggestion:p});
          finish(ctx);
          function recount() {
            button(ctx.sheet.body, 'Recount differences').click();
            const qty = ctx.sheet.body.querySelector('[aria-label="Recount Llanowar Elves"]');
            qty.value = '2'; qty.fire('input');
            ctx.sheet.body.querySelector('[aria-label="Recount Stand-in"]').value = '1';
            return ctx.sheet.body.querySelector('fieldset').querySelectorAll('input');
          }
          recount()[0].value = '1';
          foot(ctx, 'cancel-recount').click(); assert(words(ctx).includes('5 counted · 3 expected'));
          const [first, second] = recount();
          assert(first.getAttribute('aria-label').includes('FDN 227'));
          assert(second.getAttribute('aria-label').includes('M19 314'));
          first.value = '1'; second.value = '3';
          foot(ctx, 'review-recount').click(); assert.equal(document.activeElement,second);
          second.value = '0'; foot(ctx, 'review-recount').click();
          assert(words(ctx).includes('Choose exactly 3 copies to remove.'));
          assert.equal(ctx.pending[0].quantity,5); assert.equal(hand.value,'0');
          second.value = '2'; foot(ctx, 'review-recount').click();
          assert(words(ctx).includes('3 counted · 3 expected')); assert.equal(hand.value,'1');
          same(ctx.pending[0].printingSuggestions, [{...fdn,quantity:2}]); assert.equal(writes.length, 0);
        """)

    def test_resolving_a_deferred_scan_reenables_saving_the_audit(self):
        self.run_js("""
          const ctx = open('deck', [{name:'Llanowar Elves', quantity:2}], {
            review: ({scanned}) => ({save: () => writes.push(scanned.map(row => [row.name,row.quantity]))})});
          count(ctx, ELVES.proposals[0], 1);
          drawScanResult(ctx, {proposals:[{...ELVES.proposals[0],how:'name'}]});
          const entry = ctx.unsure[0];
          button(ctx.sheet.body, 'Check later').click();
          assert.strictEqual(ctx.unsure[0],entry); assert(!ctx.currentUnsure); finish(ctx);
          assert(!foot(ctx, 'save-audit'));
          assert(!foot(ctx,'done')); assert.equal(ctx.sheet.foot.querySelector('.btn-primary'),foot(ctx,'checks'));
          button(ctx.sheet.foot, 'Review unidentified photos').click();
          assert.equal(ctx.unsure.length,1); assert.equal(ctx.pending[0].quantity,1);
          ctx.checkList.querySelector('.col-scan-pick').click();
          drawScanResult(ctx, {proposals:[], message:'No card in frame'});
          button(ctx.sheet.body, 'Empty or duplicate photo').click();
          finish(ctx); assert(foot(ctx, 'save-audit'));
          assert(words(ctx).includes('2 counted · 2 expected'));
          assert.equal(writes.length,0);
          foot(ctx,'save-audit').click(); same(writes,[[['Llanowar Elves',2]]]);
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
          assert(words(ctx).includes('No differences.'));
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

    def test_wrong_section_photo_can_be_excluded_from_a_provisional_report(self):
        self.run_js("""
          const elves = ELVES.proposals[0];
          const ctx = open('section', [{...elves,quantity:1}]);
          count(ctx, elves, 1);
          drawScanResult(ctx, {proposals:[], message:'Read failed'}, 'Photo 2');
          finish(ctx); assert.equal(ctx.unsure.length, 1);
          button(ctx.sheet.foot, 'Review unidentified photos').click();
          button(ctx.checks, 'Exclude from this section').click();
          same(ctx.unsure, []);
          finish(ctx);
          assert(words(ctx).includes('1 counted · 1 expected'));
          assert(!words(ctx).includes('unresolved photo'));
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

    def test_unresolved_copies_return_with_their_own_photos_until_the_tab_is_hidden(self):
        self.run_js("""
          for (const mode of ['deck','section']) for (const hideTab of [false,true]) {
            const ctx = open(mode, [], {scan:{available:true}});
            const photos = ['aW1hZ2UtMQ==', 'aW1hZ2UtMg=='];
            for (const [index, photo] of photos.entries()) {
              drawScanResult(ctx, {proposals:[],message:'Unreadable'}, 'Photo ' + (index + 1), null, photo);
            }
            const [first,second] = ctx.unsure;
            finish(ctx); assert(ctx.auditReview); assert(words(ctx).includes('2 unresolved photos'));
            assert.equal(ctx.reviewPhotos.get(first).photo,photos[0]); assert.equal(ctx.reviewPhotos.get(second).photo,photos[1]);
            if (hideTab) {
              document.hidden=true; document.fire('visibilitychange');
              document.hidden=false; document.fire('visibilitychange');
              assert.equal(ctx.reviewPhotos.size,0); assert.equal(ctx.unsure.length,2);
            }
            assert(!foot(ctx,'done')); assert.equal(ctx.sheet.foot.querySelector('.btn-primary'),foot(ctx,'checks'));
            foot(ctx,'checks').click();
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
            assert(words(ctx).includes('0 counted · 0 expected')); assert(!words(ctx).includes('unresolved photo'));
            ctx.sheet.close();
          }
          same(writes,[]);
        """)

    def test_resolving_a_mandatory_photo_at_the_byte_limit_reopens_capture(self):
        self.run_js("""
          const image = 'A'.repeat(Math.floor(4 * 1024 * 1024 / 3) * 4);
          for (const mode of ['deck','section']) {
            const ctx = open(mode, [], {scan:{available:true}});
            let number = 0;
            while (!ctx.input.disabled && number < 14) {
              drawScanResult(ctx,{proposals:[],message:'Unreadable'},'Photo ' + (++number),null,image);
            }
            assert(ctx.input.disabled && number > 0 && number < 14);
            assert.equal(ctx.unsure.length,number); assert.equal(ctx.reviewPhotos.size,number);
            const [first,second] = ctx.unsure;
            finish(ctx); foot(ctx,'checks').click();
            assert(!ctx.auditReview); assert.equal(ctx.unsure[0],first); assert.equal(ctx.unsure[1],second);
            const firstRow = ctx.checkList.querySelector('[data-scan-photo="' + first.id + '"]');
            button(firstRow,mode === 'deck' ? 'Empty or duplicate photo' : 'Exclude from this section').click();
            assert(!ctx.input.disabled); assert(!ctx.reviewPhotos.has(first)); assert.equal(ctx.reviewPhotos.get(second).photo,image);
            assert.equal(ctx.unsure.length,number - 1); same(ctx.pending,[]); same(writes,[]);
            ctx.sheet.close(); assert.equal(ctx.reviewPhotos.size,0);
          }
        """)

    def test_savable_audit_shows_swap_summary_chips_recount_spacing_and_confirmed_decline(self):
        self.run_js("""
          const elves = ELVES.proposals[0];
          const token = {key:'token-a', name:'Physical token', manual:true, quantity:1};
          const ctx = open('section', [{...elves, quantity:2}, token], {
            review: () => ({label: 'Accept & save audit', save: () => writes.push('saved')}),
          });
          assert(ctx.manualCountsGroup && ctx.countsPanel.contains(ctx.manualCountsGroup));
          count(ctx, {...elves, finish:'foil'}, 2);
          ctx.sheet.body.querySelector('[aria-label="Counted for Physical token"]').value = '1';
          finish(ctx);
          const summary = ctx.sheet.body.querySelector('.audit-summary');
          assert(summary && summary.getAttribute('class').includes('box-warn') && summary.textContent.includes('4 card copies differ · 2 missing · 2 extra'));
          assert(summary.textContent.includes('3 counted · 3 expected'));
          const recount = ctx.sheet.body.querySelector('.audit-recount-bar');
          assert(recount && ctx.sheet.body.children.indexOf(recount) > ctx.sheet.body.children.indexOf(summary));
          assert(ctx.sheet.body.querySelectorAll('.audit-diff-chip').length === 2);
          const decline = foot(ctx, 'decline');
          assert(decline && decline.getAttribute('class').includes('btn-discard'));
          decline.click();
          const confirm = document.querySelectorAll('dialog[open]').at(-1);
          assert(confirm.classList.contains('sheet-confirm'));
          assert(confirm.textContent.includes('Decline this audit?'));
          button(confirm, 'Return to review').click();
          assert(!ctx.sheet.closed && ctx.auditReview);
          decline.click();
          const confirm2 = document.querySelectorAll('dialog[open]').at(-1);
          const discard = button(confirm2, 'Decline and discard');
          assert(discard.getAttribute('class').includes('btn-danger'));
          discard.click();
          assert(ctx.sheet.closed && !ctx.auditReview);
          same(writes, []);
        """)

    def test_camera_session_decline_passes_decline_copy_for_zero_diff_and_diffs(self):
        self.run_js("""
          const elves = ELVES.proposals[0];
          const calls = [];
          const ctx = open('section', [{...elves, quantity:1}], {
            review: () => ({label: 'Accept & save audit', save: () => writes.push('saved')}),
          });
          count(ctx, elves, 1);
          finish(ctx);
          ctx.cameraSession = {active: ctx, here: () => true, permitted: () => true, discardBatch: (batch, opts) => calls.push([batch, opts])};
          assert(ctx.sheet.body.querySelector('.audit-summary').getAttribute('class').includes('box-good'));
          foot(ctx, 'decline').click();
          assert.equal(calls.length, 1);
          assert.equal(calls[0][0], ctx);
          assert.equal(calls[0][1].title, 'Decline this audit?');
          assert.equal(calls[0][1].retainLabel, 'Return to review');
          assert.equal(calls[0][1].discardLabel, 'Decline and discard');
          same(writes, []);
        """)
