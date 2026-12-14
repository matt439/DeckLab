"""Named box differences link cleanly to the deck editor while preserving permission boundaries and paused counts."""
import unittest

from decklab.tests import test_box_check_ui as boxes
from decklab.tests.test_workspace_ui import NODE


SETUP = r'''
  editor=null;scheduleCheck=()=>{};
  const editorView=(extra={})=>({id:'casual/a',space:'home',kind:'casual',title:'Elves',sha256:'b'.repeat(64),editable:true,may_save:true,
    sections:['Deck','Sideboard'],fields:{title:'Elves',status:'built',player:'either',built_version:'owned'},field_text:{},editable_fields:[],
    lists:{target:{Deck:[{qty:2,name:'Alpha',card:alpha}]},owned:{Deck:[{qty:3,name:'Beta',card:beta}]}},prose:{notes:'Existing notes.',substitutes:''},aliases:[],...extra});
  const listActions=sheet=>sheet.body.querySelectorAll('.box-editor-open');
  const listReview=async()=>{const made=await openBox();allFound(made.sheet);found(made.sheet,2,'1');reviewButton(made.sheet).click();return made;};
'''


@unittest.skipUnless(NODE, "Node.js is not installed")
class BoxEditorUiTests(unittest.TestCase):
    def run_js(self, scenario):
        boxes.BoxCheckUiTests.run_js(self, SETUP + scenario)

    def test_only_named_physical_differences_offer_edit_link_without_anonymous_target_lookup(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);found(sheet,2,'1');found(sheet,4,'0');found(sheet,5,'0');reviewButton(sheet).click();
          const links=listActions(sheet);
          same(links.map(node=>node.getAttribute('aria-label')),['Review a deck list: Recorded Elf (Deck, missing)',
            'Review a deck list: Named physical marker (Deck, missing)']);
          same(links.map(node=>node.getAttribute('href')),[editHref('casual/a','target'),editHref('casual/a','target')]);
          assert(sheet.body.textContent.includes('Identify this physical placeholder first'));
          assert(!links.some(node=>node.getAttribute('aria-label').includes('Missing spell')));
        ''')

    def test_deck_edit_permission_is_separate_from_collection_permission(self):
        self.run_js(r'''
          state.profile={id:'user1',space:'home',role:'member'};
          state.may={admin:false,spaces:['home'],see_inventory:['home'],see_home_records:true,deck_spaces:[],audit_spaces:['home']};
          clear(main);location.hash=boxCheckAddress('casual/a',true);
          load=(path,token,draw)=>draw(boxPlan());showBoxReview('casual/a',routeToken);await settle();
          const root=main.querySelector('.box-check-page');
          const sheet={body:root,dialog:root,foot:root.querySelector('.box-check-bar .actions')};
          allFound(sheet);found(sheet,2,'1');reviewButton(sheet).click();
          assert.equal(listActions(sheet).length,0);
          assert(sheet.body.querySelector('.box-collection-open'));
        ''')

    def test_personal_box_offers_edit_link_for_own_deck_only(self):
        self.run_js(r'''
          const id='user2/casual/a',data=boxPlan();
          data.space='user2';data.decks=[{...data.decks[0],id}];data.selections=[{id,version:'target'}];
          state.profile={id:'user2',space:'user2',role:'member'};
          state.may={spaces:['user2'],deck_spaces:['user2'],see_inventory:['home','user2']};
          clear(main);location.hash=boxCheckAddress(id,true);
          load=(path,token,draw)=>draw(data);showBoxReview(id,routeToken);await settle();
          const root=main.querySelector('.box-check-page');
          const sheet={body:root,dialog:root,foot:root.querySelector('.box-check-bar .actions')};
          allFound(sheet);found(sheet,2,'1');reviewButton(sheet).click();
          assert.equal(listActions(sheet).length,1);
          assert.equal(listActions(sheet)[0].getAttribute('href'),editHref(id,'target'));
        ''')

    def test_clicking_edit_link_pauses_count_without_writes_or_in_memory_editor_handoff(self):
        self.run_js(r'''
          const {sheet,data}=await listReview();let writes=0;apiWrite=async()=>{writes++;};
          assert.equal(typeof boxEditorHandoff,'undefined');
          const event=listActions(sheet)[0].fire('click',{button:0});
          assert(!event.defaultPrevented);assert.equal(writes,0);
          assert.equal(packBoxCheckDraftFor(data.decks[0]).rows[2].quantity,1);
          assert.equal(data.decks[0].box_check.checked_on,null);
          state.profile={id:'user1',space:'home',role:'member'};
          retireDepartedBoxChecks();
          assert.equal(pausedBoxChecks.size,0);
        ''')
