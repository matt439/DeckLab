"""Recover a collector's exact packing choices only after previewing the selected lists again."""
import unittest

from decklab.tests import test_assembly_sheets_ui as sheets
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class AssemblyChecklistUiTests(unittest.TestCase):
    def run_js(self, scenario):
        sheets.AssemblySheetsUiTests.run_js(self, """
          const data = kitReview(plan([item('casual/a','target')]));
          const selection = {id:'casual/a',version:'target',sideboard:{},prefer:['Alpha']};
          data.selections = [selection];
          const printing = number => ({set:'tst',collector_number:number,finish:'nonfoil',
            label:'TST '+number,free:2});
          data.decks[0].printing_choices = {Alpha:{options:[printing('1'),printing('2')]}};
          let previews=[];
          const reopen = () => {
            clear(main); routeToken++;
            load = (paths, token, draw) => draw([{...data,decks:[],selections:[]},structuredClone(record)]);
            return showAssembly(parseHash().params,routeToken);
          };
          mockApi((path,body) => {
            assert.equal(path,'/api/assembly/preview');
            previews.push(structuredClone(body.decks));
            return {...data,selections:body.decks};
          });
        """ + scenario)

    def test_selection_printing_kit_and_checked_pull_resume_together(self):
        self.run_js("""
          drawChecklist(data); await settle();
          const print = main.querySelector('.pack-printing-select');
          print.value='1'; print.fire('change'); await settle();
          checkCards(); await settle(); builtButton().click(); await settle();
          const box=select('Elves: deck box');
          box.value='Box'; box.fire('change'); await settle();
          action('Cancel').click(); await settle();
          same(record.checklist.decks,[selection]);
          assert.equal(record.checklist.ticks.length,1);
          same(record.checklist.kit,{'casual/a':{sleeves:null,deck_box:'Box'}});
          same(record.checklist.printings['casual/a'],[{name:'Alpha',set:'tst',collector_number:'2',finish:'nonfoil',quantity:2}]);
          const before=record.revision;
          const opened=reopen(); await settle();
          same(previews,[[selection]]); same(checked(),['true']);
          assert.equal(main.querySelector('.pack-printing-select').value,'1');
          assert.equal(opened.buildKit['casual/a'].deck_box,'Box');
          builtButton().click(); await settle(); assert.equal(select('Elves: deck box').value,'Box');
          assert.equal(record.revision,before);
        """)

    def test_invalid_saved_recipe_gets_a_fresh_list_and_requires_explicit_review(self):
        self.run_js("""
          drawChecklist(data); await settle(); checkCards(); await settle();
          const before=record.revision;
          mockApi((path,body) => {
            assert.equal(path,'/api/assembly/preview'); previews.push(body.decks);
            if(body.decks[0].prefer) throw Object.assign(new Error('A card priority changed.'),{status:400});
            return {...data,selections:body.decks,plan_key:'c'.repeat(64)};
          });
          const opened=reopen(); await settle();
          same(previews,[[selection],[{id:'casual/a',version:'target'}]]);
          assert.equal(record.revision,before);
          assert(opened.checklist.review); assert(builtBlocked()); same(checked(),['false']);
          const accept=opened.progressNote.querySelector('button');
          assert.equal(accept.textContent,'Use updated checklist');
          accept.click(); await settle(); assert.equal(record.revision,before+1);
          same(record.checklist.ticks,[]); same(record.checklist.decks,[{id:'casual/a',version:'target'}]);
          assert.equal(record.checklist.plan_key,'c'.repeat(64));
        """)

    def test_lost_access_to_a_kit_draft_requires_review_even_when_the_plan_key_matches(self):
        self.run_js("""
          drawChecklist(data); await settle(); checkCards(); await settle();
          record.review_required=true; record.checklist.ticks=[];
          const before=record.revision;
          const opened=reopen(); await settle();
          assert(opened.checklist.review); same(checked(),['false']);
          assert(builtBlocked()); assert.equal(before,record.revision);
        """)

    def test_same_tab_return_reads_the_checklist_after_queued_writes_finish(self):
        self.run_js("""
          drawChecklist(data); await settle();
          const responses = [];
          apiWrite = (path,body) => {
            if (path === '/api/assembly/preview') return {...data,selections:body.decks};
            assert.equal(path,'/api/assembly/checklist');
            return new Promise(resolve => responses.push(() => resolve(storeChecklist(body))));
          };
          checkCards(); await settle();
          main.querySelector('.pack-printing-select').value='1';
          main.querySelector('.pack-printing-select').fire('change'); await settle();
          assert.equal(responses.length,1);
          clear(main); routeToken++;
          let reads = 0;
          load = (paths, token, draw) => {
            reads++;
            return draw([{...data,decks:[],selections:[]},structuredClone(record)]);
          };
          const returning = showAssembly(parseHash().params,routeToken); await settle();
          assert.equal(reads,0,'do not reopen a checklist while its earlier write is still in flight');
          responses[0](); await settle();
          assert.equal(responses.length,2);
          assert.equal(reads,0,'the coalesced choice must also reach the server first');
          responses[1](); await returning; await settle();
          assert.equal(reads,1);
          same(checked(),['true']);
          assert.equal(main.querySelector('.pack-printing-select').value,'1');
          assert.equal(record.revision,2);
        """)

    def test_waiting_to_resume_does_not_delay_or_replace_another_profiles_page(self):
        self.run_js("""
          drawChecklist(data); await settle();
          let savedResponse;
          apiWrite = (path,body) => {
            assert.equal(path,'/api/assembly/checklist');
            return new Promise(resolve => { savedResponse = () => resolve(storeChecklist(body)); });
          };
          checkCards(); await settle();
          const loads = [];
          load = () => { loads.push(state.profile.id); };
          clear(main); routeToken++;
          const previous = showAssembly(parseHash().params,routeToken);
          state.profile = {id:'user1',name:'User1',space:'home',role:'member'};
          routeToken++;
          showAssembly(parseHash().params,routeToken);
          same(loads,['user1']);
          savedResponse(); await previous; await settle();
          same(loads,['user1']);
        """)

    def test_retrying_a_failed_preview_preserves_ticks_when_the_plan_still_matches(self):
        self.run_js("""
          const packing=drawChecklist(data); await settle(); checkCards(); await settle();
          const snapshot=JSON.stringify(record);
          mockApi(() => { throw Object.assign(new Error('Inventory unavailable'),{status:503}); });
          await packing.run(); await packing.run();
          assert.equal(packing.data,null); same(checked(),[]);
          const retry=packing.results.querySelector('.pack-failed').querySelector('button');
          mockApi((path,body) => ({...data,selections:body.decks}));
          retry.click(); await settle();
          same(checked(),['true']); assert(!packing.checklist.review);
          assert.equal(JSON.stringify(record),snapshot);
        """)

    def test_retrying_a_failed_preview_requires_review_if_physical_allocations_changed(self):
        self.run_js("""
          const packing=drawChecklist(data); await settle(); checkCards(); await settle();
          const snapshot=JSON.stringify(record);
          mockApi(() => { throw Object.assign(new Error('Inventory unavailable'),{status:503}); });
          await packing.run();
          mockApi((path,body) => ({...data,selections:body.decks,plan_key:'b'.repeat(64)}));
          packing.results.querySelector('.pack-failed').querySelector('button').click(); await settle();
          assert(packing.checklist.review);
          same(checked(),['false']); assert(builtBlocked()); assert.equal(JSON.stringify(record),snapshot);
        """)

    def test_old_single_deck_bookmark_resumes_canonical_checklist_and_links_to_current_deck(self):
        self.run_js("""
          drawChecklist(data); await settle(); checkCards(); await settle();
          for (const param of ['deck','id']) {
            clear(main); routeToken++; location.hash=`#/assembly?${param}=casual%2Fformer`;
            load=(paths,token,draw) => {
              same(paths,['/api/assembly?deck=casual%2Fformer&version=target','/api/assembly/checklist']);
              return draw([{...data,selections:[{id:'casual/a',version:'target'}]},structuredClone(record)]);
            };
            const packing=await showAssembly(parseHash().params,routeToken); await settle();
            assert(packing.checklist.resumed); same(packing.selected,[selection]); same(checked(),['true']);
            const crumb=packing.root.querySelectorAll('a').find(a=>a.getAttribute('href')===deckHref('casual/a'));
            assert(crumb); assert(crumb.textContent.endsWith('Elves'));
          }
          same(previews,[[selection],[selection]]);
        """)
