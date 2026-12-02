"""Collection kit choices and recovery of deck drafts written before the home conversion."""
import json
import subprocess
import unittest

from decklab.tests.test_editor_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


KIT_SETUP = SETUP + """
  state.profile = {id:'matt', name:'Matt', space:'home'};
  state.may = {deck_spaces:['home'], see_accessories:true, accessories:true};
  routeToken = 7;
  const item = (id, kind, extra={}) => ({id, kind, label:id, quantity:100, editable:true, used_by:[], ...extra});
  const items = [item('green-sleeves','sleeves'), item('blue-sleeves','sleeves'),
    item('large-box','deck_box'), item('other-box','deck_box'),
    item('public-kit','sleeves',{editable:false})];
  const make = (extra={}) => {
    const ed = edit({space:'home', editable_fields:['status','archetype','sleeves','deck_box'],
      fields:{status:'built', sleeves:'green-sleeves', deck_box:'large-box'},
      accessories:kitRowsOf(items), ...extra});
    ed.space=ed.view.space; ed.brackets=[]; ed.dom.page=el('div'); main.append(ed.dom.page);
    ed.dom.page.append(detailsPart()); ed.dom.keyboardOwner={page:ed.dom.page,token:routeToken,profile:ed.profile};
    changed = opts => {ed.dirty=isDirty(); if(opts?.history!==false)recordHistory(ed);};
    return ed;
  };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class EditorCollectionKitUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), KIT_SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_collection_kit_is_chosen_without_a_player_and_undo_restores_the_box(self):
        self.run_js("""
          for (const space of ['home','user2']) {
            const ed=make({space});
            assert(!ed.dom.page.textContent.includes('Played by'));
            assert(!ed.dom.page.textContent.includes('Review player and kit'));
            assert.deepEqual(kitRows('sleeves').map(row => row.id), ['green-sleeves','blue-sleeves']);
            ed.dom.page.querySelector('[data-focus="field:deck_box:other-box"]').click();
            same(draftBody().fields,{deck_box:'other-box'});
            same(draftBody().kit_rows,[{field:'deck_box',id:'other-box'}]);
            drawEditor=()=>{}; assert(undoLast());
            assert.equal(ed.fields.deck_box,'large-box');
            assert(!Object.hasOwn(draftBody(),'fields'));
          }
        """)

    def test_resume_and_rebase_old_drafts_preserve_private_prose_and_recognized_kit(self):
        self.run_js("""
          const ed=make(), saved=draftRecord(ed);
          saved.fields={...saved.fields,player:'wife',sleeves:'blue-sleeves'};
          saved.prose={...saved.prose,notes:'Private draft note'};
          saved.playerKitRows=[{field:'sleeves',id:'blue-sleeves'},{field:'deck_box',id:'large-box'}];
          drawEditor=()=>{}; loadKeptDraft=()=>{}; readDraft=()=>saved;
          for (const sha256 of [ed.sha256,'b'.repeat(64)]) {
            startEditor({mode:'edit',view:{...ed.view,sha256}});
            const body=draftBody();
            assert(!Object.hasOwn(editor.fields,'player'));
            same(body.fields,{sleeves:'blue-sleeves'});
            same(body.kit_rows,[{field:'sleeves',id:'blue-sleeves'}]);
            assert.equal(body.prose.notes,'Private draft note');
            assert.equal(body.sha256,sha256);
            assert.equal(draftRecord(editor).fields.deck_box,'large-box');
          }
        """)

    def test_removed_recognized_id_requires_a_replacement_but_legacy_text_can_stay(self):
        self.run_js("""
          const ed=make();
          ed.fields.sleeves='deleted-row'; ed.fields.deck_box='Old box description';
          restoreEditorKit(ed,{playerKitRows:[{field:'sleeves',id:'deleted-row'}]}); drawDetails();
          const sleeveField=ed.dom.page.querySelector('[data-kit="sleeves"]');
          assert(sleeveField.textContent.includes('deleted-row is no longer available'));
          assert(!sleeveField.querySelector('[data-focus="field:sleeves:deleted-row"]'));
          assert(ed.dom.page.querySelector('[data-kit="deck_box"]').textContent.includes('Old box description'));
          same(draftBody().kit_rows,[{field:'sleeves',id:'deleted-row'}]);
          setField('sleeves','blue-sleeves');
          same(draftBody().kit_rows,[{field:'sleeves',id:'blue-sleeves'}]);
          setField('sleeves',null);
          assert(!Object.hasOwn(draftBody(),'kit_rows'));
          same(draftBody().fields,{sleeves:null,deck_box:'Old box description'});
        """)

    def test_loading_after_confirmed_add_keeps_the_existing_kit_until_replaced(self):
        self.run_js("""
          const ed=make(), added=item('new-sleeves','sleeves');
          let options, complete, fail, reads=0;
          openAccessorySheet=opts => { options=opts; };
          toast=()=>{};
          api=path => {
            assert.equal(path, '/api/accessories'); reads++;
            return new Promise((resolve, reject) => { complete=resolve; fail=reject; });
          };
          addKitRow('sleeves');
          options.onSaved({saved:true, changed_id:added.id, data:null}, 'Sleeves added.');
          same(kitRows('sleeves').map(row => row.id), ['green-sleeves','blue-sleeves']);
          assert.equal(ed.fields.sleeves,'green-sleeves');
          fail(new Error('Please try again.'));
          await Promise.resolve();
          same(kitRows('deck_box').map(row => row.id), ['large-box','other-box']);
          const field=ed.dom.page.querySelector('[data-kit="sleeves"]');
          const retry=field.querySelectorAll('button').find(button=>button.textContent==='Try again');
          assert(retry, 'failed read leaves a retry in the editor');
          retry.click(); complete({items:[...items,added]});
          await Promise.resolve();
          assert.equal(reads,2);
          assert.equal(ed.fields.sleeves,'green-sleeves');
          ed.dom.page.querySelector('[data-focus="field:sleeves:new-sleeves"]').click();
          same(draftBody().kit_rows,[{field:'sleeves',id:'new-sleeves'}]);

          addKitRow('sleeves');
          options.onLatest({items:[...items,added,item('another','sleeves')]});
          assert(kitRows('sleeves').some(row => row.id === 'another'));
          assert.equal(ed.fields.sleeves,'new-sleeves', 'checking the list never assigns an accessory');
        """)

    def test_a_damaged_choice_record_can_be_reset_without_losing_other_draft_changes(self):
        self.run_js("""
          const ed=make(); ed.fields.sleeves='unknown'; ed.prose.notes='Keep this change';
          restoreEditorKit(ed,{playerKitRows:{bad:true}}); drawDetails();
          assert.strictEqual(draftBody().kit_rows,null);
          const restore=ed.dom.page.querySelectorAll('button').find(button=>button.textContent==='Restore saved kit');
          restore.click(); assert.equal(ed.fields.sleeves,'green-sleeves');
          assert(!Object.hasOwn(draftBody(),'kit_rows')); assert.equal(draftBody().prose.notes,'Keep this change');
        """)

    def test_public_trial_keeps_the_collectors_kit_out_of_the_editor(self):
        self.run_js("""
          const ed=make(); ed.readOnly=true; drawDetails();
          assert(!ed.dom.page.querySelector('[data-kit]'));
          openAccessorySheet=()=>{throw new Error('Unexpected accessory editor');};
          addKitRow('sleeves'); assert(!Object.hasOwn(draftBody(),'fields'));
        """)
