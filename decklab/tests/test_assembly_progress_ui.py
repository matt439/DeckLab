"""Private packing checklist progress with deterministic requests, without a running server."""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = """
  clear(main);
  window.matchMedia('(min-width: 1000px)').matches = true;
  location.hash = '#/assembly';
  state.profile = {id:'matt',name:'Matt',space:'home',role:'admin',plays_as:'user'};
  state.profiles = [state.profile];
  const saved = {};
  window.localStorage = {getItem:k => saved[k] ?? null,
    setItem:(k,v) => { saved[k] = String(v); }, removeItem:k => { delete saved[k]; }};
  const server = new Set(), posts = [], records = new Map();
  const record = () => records.get(state.profile.id) ||
    {space:state.profile.space, revision:0, checklist:null};
  const apply = body => {
    if (body.expect !== record().revision) throw Object.assign(new Error('The checklist changed.'), {status:409});
    const answer = {space:state.profile.space, revision:body.expect+1, checklist:structuredClone(body.checklist)};
    records.set(state.profile.id, answer);
    server.clear();
    for (const id of answer.checklist?.ticks || []) server.add(id);
    return answer;
  };
  apiWrite = async (path,body) => {
    assert.equal(path,'/api/assembly/checklist');
    posts.push(body); return apply(body);
  };
  const item = (id='casual/a', extra={}) => ({id,title:id,version:'target',
    sleeves:null,kit:null,sleeves_need:null,tokens:null,basics:[],returns:[],
    steps:[{name:'Alpha',keep:0,storage:2,transfers:[],waiting:0,missing:0}],...extra});
  const plan = (decks=[item()], fingerprint='first') => ({
    choices:decks.map(d => ({id:d.id,title:d.title,status:'building',versions:['target','owned']})),
    decks,plan_key:'a'.repeat(64),rows:[],ready:true,counts_confirmed:true,unresolved:[],warnings:[],note:'',token_note:'',
    totals:{waiting:0,missing:0},tokens:[],token_plan:[],cards:{Alpha:alpha,Beta:beta},
    completion:{fingerprint,can_mark_built:false,reason:'Read only.',decks:[]}});
  const open = data => {
    drawAssembly(data,routeToken,null,false,record(),true);
    return main.children.at(-1);
  };
  const tiles = root => root.querySelectorAll('.pack-tick');
  const checked = root => tiles(root).map(t => t.getAttribute('aria-pressed'));
  const settle = async () => { for (let i=0;i<32;i++) await null; };
  const poll = async () => { flushTimers(); await settle(); };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class AssemblyProgressUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_only_the_same_profile_resumes_its_checked_task(self):
        self.run_js("""
          const first = open(plan()); await settle();
          tiles(first)[0].click(); await settle(); assert.equal(server.size,1);
          clear(main); const second = open(plan()); await settle(); same(checked(second),['true']);
          state.profile = {id:'user1',name:'User1',space:'home',role:'member',plays_as:'wife'};
          clear(main); const other = open(plan()); await settle(); same(checked(other),['false']);
          assert.equal(posts.length,1);
        """)

    def test_selection_title_sort_and_unrelated_revisions_keep_unchanged_tasks(self):
        self.run_js("""
          let root = open(plan()); await settle();
          tiles(root)[0].click(); await settle();
          clear(main); root = open(plan([item('casual/a',{title:'Renamed'}),item('casual/b')],'new-deck'));
          await settle(); same(checked(root),['true','false']);
          const storage = root.querySelector('.pack-sort').querySelectorAll('button')
            .find(b => b.textContent === 'Storage order');
          storage.click(); await settle(); same(checked(root),['true','false']);
          clear(main); root = open(plan([item('casual/a',{title:'Renamed'})],'unrelated-save'));
          await settle(); same(checked(root),['true']);
        """)

    def test_changed_quantity_source_finish_and_list_require_a_new_check(self):
        self.run_js("""
          let root = open(plan()); await settle(); tiles(root)[0].click(); await settle();
          const changed = [
            item('casual/a',{steps:[{name:'Alpha',keep:0,storage:3,transfers:[],waiting:0,missing:0}]}),
            item('casual/a',{steps:[{name:'Alpha',keep:0,storage:0,
              transfers:[{from:'casual/b',from_title:'B',quantity:2}],waiting:0,missing:0}]}),
            item('casual/a',{finishes:{Alpha:[{finish:'foil',quantity:2}]}}),
            item('casual/a',{version:'owned'})
          ];
          for (const deck of changed) {
            clear(main); root = open(plan([deck])); await settle(); same(checked(root),['false']);
          }
          clear(main); root = open(plan()); await settle(); same(checked(root),['true']);
        """)

    def test_identically_named_sleeves_and_boxes_keep_distinct_progress(self):
        self.run_js("""
          const data = (sleevesId,boxId) => plan([item('casual/a',{
            sleeves:'Red',sleeves_need:60,kit:{need:60,warnings:[],
              sleeves:{id:sleevesId,state:'linked',label:'Red',quantity:100},
              deck_box:{id:boxId,state:'linked',label:'Deck box',quantity:1}}})]);
          const kitTicks = root => root.querySelectorAll('[data-pack-tick]').filter(n => n.tag === 'input');
          let root = open(data('sleeves-a','box-a')); await settle();
          assert.equal(kitTicks(root).length,2);
          kitTicks(root).forEach(t => { t.checked=true; t.fire('change'); }); await settle();
          assert(kitTicks(root).every(t => t.checked)); assert.equal(server.size,2);
          clear(main); root=open(data('sleeves-b','box-b')); await settle();
          assert(kitTicks(root).every(t => !t.checked),'matching labels cannot tick different physical kit');
          clear(main); root=open(data('sleeves-a','box-a')); await settle();
          assert(kitTicks(root).every(t => t.checked));
          const renamed=data('sleeves-a','box-a');
          renamed.decks[0].kit.sleeves.label='Red sleeves'; renamed.decks[0].kit.deck_box.label='Favourite box';
          clear(main); root=open(renamed); await settle();
          assert(kitTicks(root).every(t => t.checked),'renaming the same kit keeps its physical checks');
        """)

    def test_token_physical_variants_are_distinct_and_unrelated_row_moves_keep_progress(self):
        self.run_js("""
          const elf={front:'Elf',back:'',set:'tfdn',front_collector_number:'1',back_collector_number:'',
            finish:'nonfoil',quantity:1,front_details:'1/1; green',back_details:'',notes:'Original notes'};
          const other={...elf,front:'Goblin',front_collector_number:'2',front_details:'1/1; red'};
          const data=(rows,row) => ({...plan([item('casual/a',{tokens:{needs:[{
            name:'Elf',state:'ready',cards:[{front:'Elf',back:'',quantity:1,side:'front',row}]}]}})]),tokens:rows});
          const tokenTick=root => root.querySelector('.pack-tick-optional');
          const ticked=root => tokenTick(root).getAttribute('aria-pressed') === 'true';
          let root=open(data([elf],0)); await settle();
          tokenTick(root).click(); await settle();
          assert.equal(server.size,1);
          for (const changed of [{...elf,set:'tother'}, {...elf,front_details:'1/1; green; deathtouch'}]) {
            clear(main); root=open(data([changed],0)); await settle(); assert.equal(ticked(root),false);
          }
          clear(main); root=open(data([other,{...elf,notes:'Edited notes',key:'different-position'}],1)); await settle();
          assert.equal(ticked(root),true,'row positions and notes do not change the physical token');
        """)

    def test_server_token_identity_bounds_large_alternative_labels_and_tracks_physical_changes(self):
        self.run_js("""
          const make = (packingKey,reverse=false) => {
            let rows=Array.from({length:25},(_,i) => ({front:'Elf '+String(i)+'x'.repeat(60),back:'Goblin',
              set:'tfdn',front_collector_number:String(i),back_collector_number:'99',finish:'nonfoil',
              quantity:1,front_details:'x'.repeat(300),back_details:'x'.repeat(300),notes:'Notes'}));
            if (reverse) rows=rows.reverse().map(r => ({...r,notes:'Unrelated edited notes'}));
            return {...plan([item('casual/a',{tokens:{needs:[{key:'elf-green-1-1',name:'Elf',state:'ready',
              packing_key:packingKey,cards:rows.map((r,row) => ({front:r.front,back:r.back,
                quantity:1,side:'front',row}))}]}})]),tokens:rows};
          };
          const tokenTick=root => root.querySelector('.pack-tick-optional');
          const ticked=root => tokenTick(root).getAttribute('aria-pressed') === 'true';
          let root=open(make('a'.repeat(64))); await settle();
          const caption=viewerGroup(root.querySelector('.pack-token-tiles').querySelector('.card-tile-open')).items[0].caption;
          assert(caption.length>1000,'the viewer caption can be long');
          assert(packingProgressView.ticks.find(t => !t.tile).id.length<250,'server key keeps request identity bounded');
          tokenTick(root).click(); await settle();
          clear(main); root=open(make('a'.repeat(64),true)); await settle();
          assert.equal(ticked(root),true,'same physical alternatives survive display reordering');
          clear(main); root=open(make('b'.repeat(64))); await settle();
          assert.equal(ticked(root),false,'changed physical identity needs a fresh check');
        """)

    def test_sort_and_redraw_drop_detached_tick_controls(self):
        self.run_js("""
          const root = open(plan()); await settle();
          const old = tiles(root)[0];
          root.querySelector('.pack-sort').querySelectorAll('button').find(b => b.textContent === 'Storage order').click();
          await settle(); old.fire('click'); await settle(); same(checked(root),['false']); assert.equal(posts.length,0);
          tiles(root)[0].click(); await settle(); same(checked(root),['true']); assert.equal(server.size,1);
        """)

    def test_a_stale_save_ack_cannot_overwrite_a_newer_local_uncheck(self):
        self.run_js("""
          const root = open(plan()); await settle();
          const pending = [];
          apiWrite = (path,body) => new Promise(resolve => pending.push({body,resolve}));
          const tick = tiles(root)[0]; tick.click(); await settle();
          assert.equal(pending.length,1); assert.equal(pending[0].body.checklist.ticks.length,1);
          tick.click(); same(checked(root),['false']);
          pending[0].resolve(apply(pending[0].body)); await settle();
          same(checked(root),['false']); assert.equal(pending.length,2);
          pending[1].resolve(apply(pending[1].body)); await settle();
          assert.equal(server.size,0); same(checked(root),['false']);
        """)

    def test_completed_checklist_keeps_the_receipt_and_disables_check_changes(self):
        self.run_js("""
          const root = open(plan()); await settle();
          const tick = tiles(root)[0]; tick.click(); await settle();
          const view = packingProgressView, previous = posts.length;
          view.builtMessage = 'The deck is now marked built.';
          packProgress(view);
          const clearButton = root.querySelector('.pack-clear');
          assert(tick.disabled); assert(clearButton.disabled);
          tick.fire('click'); clearButton.fire('click'); await settle();
          same(checked(root),['true']); assert.equal(posts.length,previous);
        """)

    def test_failed_save_keeps_visible_work_and_retry_saves_it(self):
        self.run_js("""
          const root = open(plan()); await settle();
          apiWrite = async () => { throw new Error('Connection lost'); };
          tiles(root)[0].click(); await settle(); same(checked(root),['true']);
          assert.equal(server.size,0);
          assert(root.textContent.includes('Connection lost'),root.textContent);
          const retry = root.querySelectorAll('button').find(b => /retry/i.test(b.textContent));
          assert(retry);
          apiWrite = async (path,body) => { posts.push(body); return apply(body); };
          retry.focus(); retry.click(); await settle(); assert.equal(server.size,1); same(checked(root),['true']);
          assert(document.activeElement === packingProgressView.progressNote,'Retry should keep focus on the save status');
          assert(packingProgressView.progressNote.textContent.includes('Packing checklist saved.'));
        """)

    def test_clear_undo_cannot_reapply_ticks_to_a_different_selection(self):
        self.run_js("""
          const root=open(plan()); await settle(); const view=packingProgressView;
          tiles(root)[0].click(); await settle(); let undo;
          showToast=(text,options) => { undo=options?.undo; return {close() {}}; };
          root.querySelector('.pack-clear').click(); await settle(); assert.equal(server.size,0);
          renderAssemblyPlan(view,plan([item('casual/b')])); await settle();
          undo(); await settle(); same(checked(root),['false']); assert.equal(server.size,0);
        """)

    def test_clear_and_undo_restore_checked_tasks(self):
        self.run_js("""
          const root = open(plan([item(),item('casual/b')])); await settle();
          const [first, second] = tiles(root); first.click(); await settle(); second.click(); await settle();
          assert.equal(server.size,2);
          let undo;
          showToast = (text,options) => { undo=options?.undo; return {close() {}}; };
          root.querySelector('.pack-clear').click(); await settle();
          same(checked(root),['false','false']); assert.equal(server.size,0);
          assert.equal(typeof undo,'function'); undo(); await settle();
          same(checked(root),['true','true']); assert.equal(server.size,2);
        """)

    def test_clear_undo_preserves_checks_the_collector_edited_again(self):
        self.run_js("""
          const root = open(plan([item(),item('casual/b')])); await settle();
          const [first, second] = tiles(root);
          first.click(); await settle(); second.click(); await settle();
          let undo;
          showToast = (text,options) => { undo = options?.undo; return {close() {}}; };
          root.querySelector('.pack-clear').click(); await settle();
          first.click(); await settle(); first.click(); await settle();
          undo(); await settle();
          same(checked(root),['false','true']);
          same([...server],[packingProgressView.ticks[1].id]);
        """)

    def test_clear_undo_cannot_restore_checks_invalidated_by_a_new_plan(self):
        self.run_js("""
          const root = open(plan()); await settle(); const view = packingProgressView;
          tiles(root)[0].click(); await settle();
          let undo;
          showToast = (text,options) => { undo = options?.undo; return {close() {}}; };
          root.querySelector('.pack-clear').click(); await settle();
          const scope = view.progress.scope;
          const revised = {...view.data,plan_key:'b'.repeat(64)};
          packAcceptChecklistPlan(view,revised);
          renderAssemblyPlan(view,revised); await settle();
          assert(view.checklist.review);
          assert.equal(view.progress.scope,scope);
          view.progressNote.querySelector('button').click(); await settle();
          assert(!view.checklist.review);
          const writes = posts.length;
          undo(); await settle();
          same(checked(root),['false']); assert.equal(server.size,0);
          assert.equal(posts.length,writes);
        """)

    def test_previous_browser_and_old_shared_ticks_never_seed_a_new_personal_checklist(self):
        self.run_js("""
          saved['decklab.packing.casual/a:target.first'] = JSON.stringify(['casual/a:target|pull|Alpha']);
          const root = open(plan()); await settle(); same(checked(root),['false']);
          assert.equal(server.size,0); assert.equal(posts.length,0);
        """)
