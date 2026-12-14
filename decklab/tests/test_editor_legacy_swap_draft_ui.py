"""Legacy local drafts with retired consideringMoves fields still resume, rebase and save cleanly."""
import json
import subprocess
import unittest

from decklab.tests.test_editor_considering_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SWAP_SETUP = SETUP + r"""
  const swapSource={...candidates[0],qty:3};
  const swapView=consideringView({},[swapSource,candidates[1]]);
  function resumeSuggested() {
    const fields={status:'built',archetype:'Elves',built_version:'target',target_bracket:null,
      sleeves:null,deck_box:null};
    const prose={notes:'### Game plan\n\nMake elves.'};
    const draft={
      v:1,saved:Date.UTC(2026,10,30),sha256:swapView.sha256,starting:false,
      base:{lists:list,fields,prose,considering:[swapSource,candidates[1]]},
      lists:{Deck:[{...list.Deck[0],qty:2},list.Deck[1],{...swapSource,qty:2}],Sideboard:list.Sideboard},
      fields,prose,considering:[{...swapSource,qty:1},candidates[1]],addSection:'Deck',
      consideringMoves:[{source:{qty:2,name:'Lightning Bolt',set:'m11',number:'146',finish:'foil',category:'Try first'},
        section:'Deck'}],
      promotionReview:false,promotionAccepted:null,promotionAcknowledged:null,promotionUnavailable:false
    };
    local.set(draftKey({mode:'edit',profile:state.profile.id,id:swapView.id,version:'target'}),JSON.stringify(draft));
    startEditor({mode:'edit',view:structuredClone(swapView),version:'target'});
    return editor;
  }
  function swapChecked(body) {
    return consideringCheck({changes:{decklist:true,categories:false,considering:true,fields:[],prose:[],marker:false},
      lists:structuredClone(body.lists),counts:{target:{main:60,sideboard:1}}});
  }
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class EditorLegacySwapDraftUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SWAP_SETUP + scenario, True,
                                {"innerWidth": 393, "innerHeight": 852, "coarse": True}]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_restored_legacy_swap_draft_uses_normal_check_save_and_undo(self):
        self.run_js(r"""
          const ed=resumeSuggested();assert(isDirty());assert.equal(ed.notice.kind,'draft');
          const target=sendList(ed.lists),alternatives=plainConsidering(ed);
          assert.equal(ed.lists.Deck.find(line=>line.name===elves.name).qty,2);
          const promoted=ed.lists.Deck.find(line=>line.name===bolt.name);same(sendLine(promoted),sendLine({...swapSource,qty:2}));
          same(alternatives,[sendLine({...swapSource,qty:1}),sendLine(candidates[1])]);
          same(draftBody().lists,{target,considering:alternatives});
          assert.equal(draftBody().fields,undefined);assert.equal(draftBody().prose,undefined);
          const originalSnapshot=snapshot(ed);
          quantity(ed,0,2);assert.equal(ed.history.length,1);assert(undoLast());assert.equal(snapshot(ed),originalSnapshot);
          same(draftBody().lists,{target,considering:alternatives});
          const calls=[];apiWrite=async(path,body)=>{
            calls.push([path,structuredClone(body)]);
            if(path==='/api/deck/check')return swapChecked(body);
            assert.equal(path,'/api/deck/save');
            return {id:ed.id,sha256:'b'.repeat(64),changed:true,warnings:[],
              deck:consideringView({sha256:'b'.repeat(64),lists:{target:structuredClone(ed.lists),owned:structuredClone(list)}},ed.considering)};
          };
          await saveNow();same(calls.map(([path])=>path),['/api/deck/check','/api/deck/save']);
          for(const [,body]of calls)same(body.lists,{target,considering:alternatives});
          assert(editor!==ed);assert(!isDirty());
          same(plainConsidering(editor),alternatives);same(sendList(editor.lists),target);
          assert.equal(local.get(draftKey(editor)),null);
        """)

    def test_concurrent_edit_rebases_legacy_draft_through_ordinary_list_and_considering_rules(self):
        self.run_js(r"""
          const ed=resumeSuggested(),alternatives=plainConsidering(ed);
          assert(saveDraft(ed));
          const latest=structuredClone(swapView);latest.sha256='b'.repeat(64);
          latest.lists.target.Deck[0].qty=3;latest.lists.target.Deck[1].qty=57;
          latest.lists.considering[0].qty=4;
          startEditor({mode:'edit',view:latest,version:'target'});
          assert.equal(editor.notice.kind,'draft-changed');
          assert.equal(editor.lists.Deck.find(line=>line.name===elves.name).qty,1);
          assert.equal(editor.lists.Deck.find(line=>line.name===bolt.name).qty,2);
          same(plainConsidering(editor),alternatives);
          assert(editor.notice.notes.some(note=>/Considering changed/.test(note)));
          assert.equal(document.querySelector('.editor-promotion-ack'),null);
        """)
