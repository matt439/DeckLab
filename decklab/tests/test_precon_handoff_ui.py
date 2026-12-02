"""Published-precon idea receipts and editor handoff preserve the current draft."""
import unittest

from decklab.tests import test_editor_keyboard_ui as keyboard, test_editor_panes_ui as panes
from decklab.tests import test_precon_coverage_ui as coverage
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PreconIdeaReceiptTests(unittest.TestCase):
    run_js = coverage.PreconCoverageUiTests.run_js

    def test_ranked_start_stays_open_and_rechecks_a_missing_confirmation(self):
        self.run_js("""
          const cv = make(); state.saved = null;
          const detail = {...DETAIL, space: 'home'};
          const deckId = 'commander/ghalta-test-dinos';
          let writes = 0, finish, reads = 0;
          api = async (path, options) => {
            if (path.startsWith('/api/precons/coverage/deck?')) return detail;
            if (path.startsWith('/api/precons/coverage?')) return RANKED;
            assert.equal(path, '/api/deck?id=commander%2Fghalta-test-dinos&omit=matchups');
            assert.equal(options.wakeHop, false); reads++;
            return {summary: {id: deckId, title: detail.title, status: 'idea'}};
          };
          const ctx = openCoverageSheet(cv); await flush();
          await openCoveragePrecon(ctx, RANKED.decks[0]);
          apiWrite = () => { writes++; return new Promise(resolve => { finish = resolve; }); };
          const before = location.hash;
          const saving = startCoverageDeck(ctx);
          ctx.sheet.dismiss(); assert(!ctx.sheet.closed); assert(ctx.titleInput.disabled);
          await startCoverageDeck(ctx); assert.equal(writes, 1);
          finish({created: true, id: 'user2/commander/ghalta-test-dinos'});
          await saving;
          assert.equal(location.hash, before); assert(!state.saved);
          assert(!button(ctx.sheet.foot, 'Start a deck from it'));
          button(ctx.sheet.foot, 'Check saved idea').click(); await flush();
          assert.equal(writes, 1); assert.equal(reads, 1);
          assert.equal(location.hash, before);
          button(ctx.sheet.foot, 'Open the saved deck').click();
          assert.equal(location.hash, '#/deck?id=commander%2Fghalta-test-dinos&v=target');
        """)


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PreconStartDraftTests(unittest.TestCase):
    def run_js(self, code):
        panes.EditorPanesUiTests.run_js(self, keyboard.FIXTURE + code)

    def test_malformed_published_list_leaves_the_unsaved_draft_unchanged(self):
        self.run_js("""
          location.hash = '#/new?kind=casual';
          startEditor({mode:'new',kind:'casual',restoreDraft:false});
          const entry = {file:'Fixture_TST', name:'Fixture stock list', code:'tst'};
          api = async path => path.includes('/list?') ? {kind:'commander',title:'Unconfirmed title'} : {decks:[entry]};
          const sheet = openPreconStart(); await Promise.resolve(); await Promise.resolve();
          const choice = sheet.body.querySelector('.choice-item');
          choice.click();
          for(let i=0;i<12;i++) await Promise.resolve();
          assert(!sheet.closed);
          assert.equal(editor.fields.kind,'casual'); assert.equal(editor.fields.title,'');
          assert(sheet.body.textContent.includes('complete published list'));
          assert(!choice.disabled);
        """)
