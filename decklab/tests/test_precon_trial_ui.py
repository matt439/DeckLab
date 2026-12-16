"""Saved precon trial compatibility shim is retired; ordinary precon idea decks keep working."""
import json
import subprocess
import unittest

from decklab.tests.test_accounts_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PreconIdeaWithoutTrialShimUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_saved_trial_shim_filter_and_pill_are_retired(self):
        self.run_js("""
          as('matt', MAY.admin);
          assert.equal(typeof ptrDeckNotice, 'undefined');
          assert.equal(typeof openBookmarkedPreconStart, 'undefined');
          const decks = [
            {id: 'commander/a', title: 'A Idea', kind: 'commander', status: 'idea', space: 'home', trial: null},
            {id: 'commander/b', title: 'B Precon Idea', kind: 'commander', status: 'idea', space: 'home', trial: 'Dinos_TST'},
            {id: 'commander/c', title: 'C Built', kind: 'commander', status: 'built', space: 'home', trial: null},
          ];
          const rows = el('div', {}, statusRows(decks, {sort: 'name', select() {}, lab: true}));
          const heads = rows.querySelectorAll('.lib-status-head').map(h => h.textContent.replace(/\\(\\d+\\)$/, ''));
          same(heads, ['Built', 'Ideas']);
          const groups = rows.querySelectorAll('.deck-rows').map(u => u.textContent);
          assert(groups[1].includes('A Idea') && groups[1].includes('B Precon Idea'), groups[1]);
          assert.equal(deckStatusPill(decks[1]).textContent, 'Idea');
          assert.equal(deckStatusPill(decks[0]).textContent, 'Idea');
        """)

    def test_ordinary_precon_idea_start_still_populates_new_deck_draft(self):
        self.run_js("""
          as('user2', {...MAY.user2, see_inventory: ['user2']});
          const reads = [], posts = [];
          apiWrite = async p => { posts.push(p); return {blocks: [], warnings: []}; };
          api = async p => {
            reads.push(p);
            if (p === '/api/precons') return {decks: [
              {file: 'Dinos_TST', name: 'Test Dinos', code: 'tst', type: 'Theme Deck'}]};
            if (p === '/api/precons/list?file=Dinos_TST') {
              return {title: 'Test Dinos', kind: 'casual', lists: {Deck: [{name: alpha.name, qty: 2, card: alpha}]}};
            }
            return p === '/api/decks' ? {decks: [], warnings: [], halves: []} : {};
          };
          startEditor({mode: 'new', kind: 'casual', restoreDraft: false});
          openPreconStart();
          await flush();
          const sheet = openDialog();
          assert.equal(sheet?.querySelector('h2')?.textContent, 'Use a published precon list');
          sheet.querySelector('.choice-item').click();
          await flush();
          assert.equal(editor.fields.status, 'idea');
          assert.equal(editor.fields.title, 'Test Dinos');
          same(editor.lists.Deck.map(card => [card.name, card.qty]), [[alpha.name, 2]]);
          assert(posts.every(p => p === '/api/deck/check'));
          same(reads.filter(p => p.startsWith('/api/precons')), ['/api/precons', '/api/precons/list?file=Dinos_TST']);
        """)


if __name__ == "__main__":
    unittest.main()
