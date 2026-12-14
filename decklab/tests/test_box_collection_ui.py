"""Box differences link directly to Collection search while pausing the box count, and shared sheet close waits for history."""
import unittest

from decklab.tests import test_box_check_ui as boxes
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js is not installed")
class BoxCollectionUiTests(unittest.TestCase):
    def run_js(self, scenario):
        boxes.BoxCheckUiTests.run_js(self, r'''
          const repairs=sheet=>sheet.body.querySelectorAll('.box-collection-open');
        ''' + scenario)

    def test_named_differences_link_to_collection_search_and_anonymous_markers_only_guide(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);found(sheet,2,'1');found(sheet,4,'0');found(sheet,5,'0');extraCard(sheet,'Opt','2');reviewButton(sheet).click();
          const links=repairs(sheet);
          same(links.map(node=>node.getAttribute('aria-label')),['Review collection copies: Recorded Elf (Deck, missing)',
            'Review collection copies: Named physical marker (Deck, missing)','Review collection copies: Opt (Sideboard, extra)']);
          same(links.map(node=>node.getAttribute('href')),[
            colHash('home','find',new URLSearchParams({q:'Recorded Elf'})),
            colHash('home','find',new URLSearchParams({q:'Named physical marker'})),
            colHash('home','find',new URLSearchParams({q:'Opt'}))]);
          assert(sheet.body.textContent.includes('Identify this physical placeholder first'));
          assert(sheet.body.textContent.includes('Returning resumes this paused count'));
          assert(!links.some(node=>node.textContent.includes('Missing spell')||node.getAttribute('href').includes('Missing')));
        ''')

    def test_clicking_collection_link_pauses_box_count_without_writing_or_blocking_native_navigation(self):
        self.run_js(r'''
          const {sheet,data}=await openBox();
          allFound(sheet);found(sheet,4,'0');reviewButton(sheet).click();
          const writes=[];apiWrite=async(path,body)=>{writes.push([path,body]);};
          const event=repairs(sheet)[0].fire('click',{button:0});
          assert(!event.defaultPrevented);assert.equal(writes.length,0);
          assert.equal(data.decks[0].box_check.checked_on,null);
          assert.equal(packBoxCheckDraftFor(data.decks[0]).rows[4].quantity,0);
          assert.equal(typeof boxCollectionHandoff,'undefined');
        ''')

    def test_personal_box_links_to_personal_collection_and_readonly_hides_links(self):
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
          assert.equal(repairs(sheet)[0].getAttribute('href'),colHash('user2','find',new URLSearchParams({q:'Recorded Elf'})));
          // Shared auditor without collection-edit access sees no Collection links.
          state.profile={id:'user1',space:'home',role:'member',shared_audits:true};
          state.may={spaces:[],deck_spaces:[],audit_spaces:['home'],see_inventory:['home']};
          const ro=await openBox();
          state.profile={id:'user1',space:'home',role:'member',shared_audits:true};
          state.may={spaces:[],deck_spaces:[],audit_spaces:['home'],see_inventory:['home']};
          clear(main);location.hash=boxCheckAddress('casual/a',true);
          load=(path,token,draw)=>draw(boxPlan());showBoxReview('casual/a',routeToken);await settle();
          const roRoot=main.querySelector('.box-check-page');
          const roSheet={body:roRoot,dialog:roRoot,foot:roRoot.querySelector('.box-check-bar .actions')};
          allFound(roSheet);found(roSheet,2,'1');reviewButton(roSheet).click();
          assert.equal(repairs(roSheet).length,0);
        ''')

    def test_modified_clicks_do_not_pause_or_intercept_navigation(self):
        self.run_js(r'''
          const {sheet,data}=await openBox();allFound(sheet);found(sheet,2,'1');reviewButton(sheet).click();
          for(const mods of [{ctrlKey:true},{metaKey:true},{shiftKey:true},{altKey:true},{button:1}]){
            pausedBoxChecks.clear();
            const event=repairs(sheet)[0].fire('click',mods);
            assert(!event.defaultPrevented);assert.equal(packBoxCheckDraftFor(data.decks[0]),null);
          }
        ''')

    def test_box_collection_after_sheet_waits_for_history_landing_before_running_callback(self):
        self.run_js(r'''
          let ran=0;
          const sheet=openSheet('Transition test');
          sheet.entry={token:500,pos:4,fromHistory:false};history.state={sheet:500,pos:4};
          boxCollectionAfterSheet(sheet,()=>true,()=>{ran++;});
          assert(sheet.closed);assert.equal(ran,0);
          history.state={pos:3};window.fire('popstate');
          assert.equal(ran,1);
          window.fire('popstate');assert.equal(ran,1);
        ''')
