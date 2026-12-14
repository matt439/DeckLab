"""Opening the deck editor from a box review uses plain navigation and leaves saved editor drafts untouched."""
import unittest

from decklab.tests import test_box_check_ui as boxes
from decklab.tests.test_box_editor_ui import SETUP
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js is not installed")
class BoxEditorDraftUiTests(unittest.TestCase):
    def run_js(self, scenario):
        boxes.BoxCheckUiTests.run_js(self, SETUP + r'''
          const draftText=(view,version='target',quantity=5,extra={})=>JSON.stringify({v:1,saved:1000,sha256:view.sha256,starting:false,
            base:{lists:sendList(view.lists[version]),fields:pickFields(view.fields),prose:proseOf(view)},
            lists:{Deck:view.lists[version].Deck.map(line=>({...line,qty:quantity}))},fields:pickFields(view.fields),prose:proseOf(view),addSection:'Sideboard',...extra});
          const key=(id='casual/a',version='target')=>draftKey({mode:'edit',profile:'matt',id,version});
        ''' + scenario)

    def test_existing_current_draft_bytes_are_preserved_with_no_box_handoff_leakage(self):
        self.run_js(r'''
          const view=editorView(),raw=draftText(view,'target',7);local.set(key(),raw);
          const {sheet}=await listReview();listActions(sheet)[0].fire('click',{button:0});
          clear(main);editor=null;openSavedDeckEditor(view,'target');
          assert(editor);assert.equal(editor.lists.Deck[0].qty,7);assert.equal(editor.addSection,'Sideboard');
          assert.equal(local.get(key()),raw);assert.equal(editor.notice.kind,'draft');
          assert.equal(main.querySelector('.box-editor-note'),null);assert.equal(editor.boxObservation,undefined);
          assert(saveDraft(editor));assert(!JSON.stringify(draftBody()).includes('Recorded Elf'));
        ''')

    def test_alias_draft_choice_runs_normally_after_plain_editor_navigation(self):
        self.run_js(r'''
          const view=editorView({aliases:['casual/old-a']}),raw=draftText(view,'target',6,{sha256:'a'.repeat(64)});
          local.set(key('casual/old-a'),raw);
          const {sheet}=await listReview();listActions(sheet)[0].fire('click',{button:0});
          clear(main);editor=null;openSavedDeckEditor(view,'target');
          assert.equal(editor,null);assert(main.textContent.includes('Choose a saved draft'));
          button(main,'Review draft from casual/old-a').click();
          const dialog=[...deckRetirementSheets].at(-1);button(dialog.dialog,'Use this draft').click();await settle();
          assert(editor);assert.equal(editor.lists.Deck[0].qty,6);assert.equal(editor.notice.kind,'draft-changed');
          assert.equal(local.get(key()),raw);assert.equal(local.get(key('casual/old-a')),null);
        ''')


if __name__ == "__main__":
    unittest.main()
