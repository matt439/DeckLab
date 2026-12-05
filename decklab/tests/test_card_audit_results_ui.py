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
          foot(ctx,'done').click(); assert(ctx.sheet.closed); same(writes, []);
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
          button(ctx.sheet.body,'Skip this photo').click(); finish(ctx);
          assert(words(ctx).includes('1 photo skipped') && !words(ctx).includes('All expected cards accounted for.'));
          const done = foot(ctx,'done');
          as('user2', MAY.user2); done.click(); assert(!ctx.sheet.closed);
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
          button(ctx.sheet.body, 'Skip this photo').click(); finish(ctx);
          assert(!foot(ctx, 'save-audit'));
          button(ctx.sheet.body, 'Identify skipped photos').click();
          assert.equal(ctx.unsure.length,1); assert.equal(ctx.pending[0].quantity,1);
          ctx.checkList.querySelector('.col-scan-pick').click();
          drawScanResult(ctx, {proposals:[], message:'No card in frame'});
          button(ctx.sheet.body, 'Empty or duplicate photo').click();
          finish(ctx); assert(foot(ctx, 'save-audit'));
          assert(words(ctx).includes('2 counted · 2 expected'));
          assert.equal(writes.length,0);
        """)
