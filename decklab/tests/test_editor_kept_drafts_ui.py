"""Cross-device server kept-draft UI is retired; localStorage device drafts remain intact.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_editor_kept_drafts_ui
"""
import unittest

from decklab.tests import test_editor_keyboard_ui as keyboard, test_editor_panes_ui as panes
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, 'Node.js is not installed')
class LocalDraftWithoutServerKeptUiTests(unittest.TestCase):
    def run_js(self, scenario):
        panes.EditorPanesUiTests.run_js(self, keyboard.FIXTURE + scenario)

    def test_editor_does_not_read_or_offer_server_kept_drafts(self):
        self.run_js(r'''
          const reads = [], writes = [];
          api = async path => { reads.push(path); throw new ApiError(0, 'unexpected read ' + path); };
          apiWrite = async (path, body) => { writes.push([path, body]); return {blocks: [], warnings: []}; };
          assert.equal(typeof loadKeptDraft, 'undefined');
          assert.equal(typeof keptDraftBanner, 'undefined');
          assert.equal(typeof keptDraftMenu, 'undefined');

          const ed = full();
          setQty(ed.lists.Deck[0].uid, 6);
          ed.dom.barParts.saveMore.click();
          assert(document.body.textContent.includes('Save & view deck'));
          assert(!document.body.textContent.includes('Save draft for later'));
          assert(!main.textContent.includes('kept for later'));
          same(reads, []);

          // Quick edit has no ▾ menu without server kept drafts.
          window.matchMedia('(min-width: 600px)').matches = false;
          startEditor({mode: 'edit', view: view(), version: 'target', restoreDraft: false});
          assert(editor.quick);
          assert.equal(editor.dom.barParts.saveMore, null);

          // Local per-device autosave and reload restore still work cleanly.
          setQty(editor.lists.Deck[0].uid, 7);
          assert(saveDraft(editor));
          const key = draftKey(editor);
          assert.equal(JSON.parse(local.get(key)).lists.Deck[0].qty, 7);
          startEditor({mode: 'edit', view: view(), version: 'target'});
          assert.equal(editor.notice.kind, 'draft');
          assert.equal(editor.lists.Deck[0].qty, 7);
          same(reads, []);
        ''')

    def test_new_deck_and_copy_keep_local_drafts_without_server_draft_calls(self):
        self.run_js(r'''
          const reads = [];
          api = async path => { reads.push(path); throw new ApiError(0, 'unexpected read ' + path); };
          startEditor({mode: 'new', kind: 'casual', restoreDraft: false});
          editor.fields.title = 'Local idea';
          changed({list: false});
          assert(saveDraft(editor));
          startEditor({mode: 'new', kind: 'casual'});
          assert.equal(editor.fields.title, 'Local idea');
          assert.equal(editor.fields.status, 'idea');
          assert.equal(editor.notice.kind, 'draft');
          same(reads, []);
        ''')


if __name__ == '__main__':
    unittest.main()
