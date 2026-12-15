"""Storage-map proportions, section access, counting and stale review handling."""
import json
import subprocess
import unittest

from decklab.tests.test_accounts_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


FIXTURE = SETUP + """
  as('matt', MAY.admin);
  location.hash = '#/collection?view=map';
  const white = {id: 'white', label: 'White creatures', container: 'Storage box', place: 'Row 1',
    quantity: 5, colour: 'white', audit: null};
  const black = {id: 'black', label: 'Black spells', container: 'Storage box', place: 'Row 2',
    quantity: 1, colour: 'black', audit: null};
  const empty = {id: 'green', label: 'Green spells', container: 'Storage box', place: 'Row 2',
    quantity: 0, colour: 'green', audit: null};
  const red = {id: 'red', label: 'Red creatures', container: 'Storage box', place: 'Row 1',
    quantity: 2, colour: 'red', audit: null};
  const unknown = {id: 'unfiled', label: 'No storage location', quantity: 2, auditable: false, audit: null};
  const rows = [
    {key: 'fdn|1|nonfoil', name: 'Alpha', set: 'fdn', collector_number: '1', finish: 'nonfoil', quantity: 3, location: 'Row 1 B'},
    {key: 'fdn|1|foil', name: 'Alpha', set: 'fdn', collector_number: '1', finish: 'foil', quantity: 2, estimated: true},
  ];
  const render = (patch = {}) => drawCollectionStorageMap({space: 'home', ready: true, editable: true,
    containers: [{name: 'Storage box', sections: ['Row 1', 'Row 2', 'Row 3', 'Row 4']}],
    sections: [white, red, black, empty, unknown],
    excluded: [{label: 'Uncounted basic lands', quantity: 3}, {label: 'Token availability unknown', quantity: null}],
    ...patch}, 'home');
  const detail = (patch = {}) => ({space: 'home', ready: true, editable: true, section: white, expect: 'proof', rows, ...patch});
  const chooseSection = id => main.querySelector('.col-map-section[data-section="' + id + '"]');
  const physicalRows = () => main.querySelectorAll('.col-map-row');
  const action = words => button(openDialog(), words);
  const countInput = words => openDialog().querySelector('input[aria-label="' + words + '"]');
  const nonfoil = 'Counted for Alpha, FDN 1 · Non-foil';
  const foil = 'Counted for Alpha, FDN 1 · Foil';
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class StorageMapUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_household_auditor_can_scan_and_save_without_inventory_or_setup_controls(self):
        self.run_js("""
          as('user1', {...MAY.user1, audit_spaces: ['home']});
          const cv = render({can_audit:true, editable:false});
          assert.equal(cv.editable,false);
          assert(main.querySelector('.col-views').querySelector('a[href="#/collection?view=map"]'));
          assert(main.textContent.includes('You can count and reconcile cards in Audit.'));
          assert(!button(main,'Add a card'));
          button(main,'Collection tools').click();
          assert(!main.textContent.includes('Storage setup'));
          button(main,'Collection tools').click();
          api = async () => detail({can_audit:true, editable:false, scan:{available:true}, excluded_names:[]});
          chooseSection('white').click(); await flush();
          action('Scan').click();
          const scan=openDialog();
          assert(scan.textContent.includes('Finish audit'));
          button(scan,'Cancel').click();
          action('Count by hand').click();
          action('Unentered counts match').click(); action('Review count').click();
          const writes=[];
          apiWrite=async (path,body)=>{ writes.push([path,body]); return {section:{...white,audit:{expected:5,observed:5,
              revision:1,extra:0,missing:0,surplus:0,mismatch_rows:0,differences:[],current:true}},expect:'next'}; };
          action('Accept & save audit').click(); await flush();
          assert.equal(writes.length,1);
          assert.equal(writes[0][0],'/api/collection/storage-map');
          same(writes[0][1].counts,{'fdn|1|nonfoil':3,'fdn|1|foil':2});
          assert(openDialog().textContent.includes('Last audited'));
        """)

    def test_saving_a_direct_storage_scan_preserves_other_camera_batches(self):
        self.run_js("""
          render();
          let session, finishSave;
          const launch = openScanCamera;
          globalThis.openScanCamera = options => (session = launch(options));
          api = async path => path.includes('/storage-map?') ?
            detail({scan:{available:false}, excluded_names:[]}) : {space:'home', editable:true, scan:{available:false}};
          apiWrite = () => new Promise(resolve => { finishSave = resolve; });
          chooseSection('white').click(); await flush(); action('Look up cards').click();
          const audit = session.active;
          for (const row of rows) for (let i=0; i<row.quantity; i++) addScanCard(audit,row);
          await session.selectAdd(); await flush();
          const add = session.active;
          addScanCard(add, rows[0]);
          session.choose({key:audit.sessionKey, open:() => { throw Error('Lost the audit'); }});
          button(audit.sheet.foot,'Finish audit').click();
          button(audit.sheet.foot,'Accept & save audit').click(); await flush();
          assert(finishSave);
          audit.sheet.dismiss();
          assert(!audit.sheet.closed && audit.busy, 'The in-flight audit owns the dialog until its receipt arrives');
          finishSave({section:{...white,audit:{expected:5,observed:5,mismatch_rows:0,extra:0,missing:0,surplus:0,
            revision:1,differences:[],current:true}},expect:'next'}); await flush();
          assert.equal(session.active, add);
          assert(!add.sheet.closed && add.sheet.body.isConnected);
          same(add.pending.map(row => [row.name,row.quantity]), [['Alpha',1]]);
        """)

    def test_expected_loose_cards_match_physical_rows_including_empty_rows(self):
        self.run_js("""
          render();
          same(physicalRows().map(node => node.querySelector('.col-map-section-name').textContent), ['Row 1', 'Row 2', 'Row 3', 'Row 4']);
          same(physicalRows().map(node => node.querySelector('.col-map-section-count').textContent), ['7 cards', '1 card', '0 cards', '0 cards']);
          same(physicalRows().map(node => node.querySelector('.col-map-row-bar').style['--col-map-share']), ['70%', '10%', '0%', '0%']);
          same(physicalRows()[0].querySelectorAll('.col-map-section').map(node => node.dataset.section), ['white', 'red']);
          assert(!chooseSection('unfiled').closest('.col-map-row'));
          assert(main.textContent.includes('Uncounted basic lands (3 cards)'));
          assert(main.textContent.includes('Token availability unknown'));
          assert(!main.textContent.includes('Token availability unknown (0 cards)'));
          assert.equal(chooseSection('green').getAttribute('tabindex'), null);
          assert(chooseSection('green').closest('details').textContent.includes('Empty sections (1)'));
          assert(chooseSection('white').getAttribute('aria-label').includes('Row 1, White creatures, 5 cards'));
          api = async path => {
            assert.equal(path, '/api/collection/storage-map?section=white');
            return detail();
          };
          physicalRows()[0].setAttribute('open', '');
          chooseSection('white').click(); await flush();
          const audit = openDialog().querySelector('.col-map-check');
          assert.equal(audit.querySelector('h3').textContent, 'Audit section');
          assert.equal(button(audit, 'Count by hand').closest('details'), null);
          const search = openDialog().querySelector('.col-map-contents').querySelector('input');
          search.value = 'alpha non-foil'; search.fire('input');
          assert(openDialog().querySelector('.col-map-contents').textContent.includes('Row 1 B'));
          assert.equal(openDialog().querySelector('.col-map-contents').querySelectorAll('li').length, 1);
          search.value = 'elsewhere'; search.fire('input');
          assert(openDialog().querySelector('.col-map-contents').textContent.includes('No cards match that search.'));
          search.value = ''; search.fire('input');
          assert.equal(openDialog().querySelector('.col-map-contents').querySelectorAll('li').length, 2);
          assert(openDialog().textContent.includes('This section has never been audited.'));
          const count = action('Count by hand');
          assert.equal(document.getElementById(count.getAttribute('aria-describedby')).textContent,
            'Review your counts and save a dated audit with any differences.');
          action('Close').click(); assert.equal(document.activeElement, chooseSection('white'));
        """)

    def test_custom_containers_keep_section_order_and_separate_unassigned_counts(self):
        self.run_js("""
          const binder = {id: 'binder', label: 'Binder', container: 'Binder', quantity: 4};
          const unassigned = {...black, place: null};
          render({containers: [{name: 'Storage box', sections: ['Row 2', 'Row 1']}, {name: 'Binder', sections: []}],
            sections: [white, unassigned, binder]});
          same(physicalRows().map(node => node.querySelector('.col-map-section-name').textContent), ['Row 2', 'Row 1', 'Binder']);
          same(physicalRows().map(node => node.querySelector('.col-map-section-count').textContent), ['0 cards', '5 cards', '4 cards']);
          assert(!chooseSection('black').closest('.col-map-row'));
          assert(main.textContent.includes('Storage box · No section assigned'));
        """)

    def test_mixed_audit_choices_preview_owned_totals_then_save_exact_review(self):
        self.run_js("""
          render(); const writes = [];
          api = async () => detail({can_reconcile:true});
          const options = Object.fromEntries(rows.map(row => [row.key, {owned:7,next_owned:6,blocked:null}]));
          const diffs = rows.map((row,index) => ({...row,expected:row.quantity,observed:row.quantity-1,
            choice:index ? 'current' : 'scanned'}));
          apiWrite = async (path,body) => {
            writes.push(body); assert.equal(path, COL_STORAGE_MAP_API);
            return body.preview ? {section_id:'white',expect:'proof',options,receipt:'selection-proof'} :
              {expect:'new-proof',rows:rows.map(row=>({...row,quantity:2})),section:{...white,quantity:4,audit:{
                current:true,needs_review:false,expected:5,observed:3,mismatch_rows:2,missing:2,extra:0,differences:diffs}}};
          };
          chooseSection('white').click();await flush();
          action('Count by hand').click();countInput(nonfoil).value='2';countInput(foil).value='1';action('Review count').click();
          await flush();
          let groups=openDialog().querySelectorAll('.audit-difference');
          assert.equal(groups.length,2);assert(groups[0].textContent.includes('Keep current 3'));
          assert(groups[0].textContent.includes('Accept counted 2'));assert(groups[1].textContent.includes('Accept counted 1'));
          assert(groups[0].textContent.includes('Owned total: 7 → 6'));
          assert(groups.every(g=>g.querySelectorAll('input').every(input=>!input.checked)));
          assert(action('Preview choices').disabled);
          assert(action('Save for later'));
          const pick=(i,which)=>{const radio=groups[i].querySelectorAll('input')[which];radio.checked=true;radio.fire('change');};
          pick(0,1);pick(1,0);assert.equal(action('Accept & save audit'),null);
          action('Preview choices').click();await flush();
          const choices={[rows[0].key]:'scanned',[rows[1].key]:'current'};
          same(writes[1].decisions,choices);assert(!writes[1].receipt);
          assert(openDialog().textContent.includes('total owned 7 → 6'));
          pick(1,1);assert.equal(action('Accept & apply audit'),null);pick(1,0);
          action('Preview choices').click();await flush();
          action('Accept & apply audit').click();await flush();
          same(writes[3].decisions,choices);assert.equal(writes[3].receipt,'selection-proof');
          assert(!writes[3].preview);same(writes[3].counts,{[rows[0].key]:2,[rows[1].key]:1});
          assert(openDialog().textContent.includes('All differences reviewed'));
          assert(openDialog().textContent.includes('Accepted scanned'));assert(openDialog().textContent.includes('Kept current'));
          assert.equal(openDialog().querySelectorAll('.audit-difference').length,0);
        """)

    def test_saved_audit_resolves_only_chosen_rows_and_blocks_an_estimated_printing(self):
        self.run_js("""
          render(); const writes=[];
          const audit={current:true,needs_review:true,expected:5,observed:3,mismatch_rows:2,missing:2,extra:0,
            differences:rows.map(row=>({...row,expected:row.quantity,observed:row.quantity-1}))};
          api=async()=>detail({can_reconcile:true,section:{...white,audit}});
          const options=Object.fromEntries(rows.map(row=>[row.key,{owned:6,next_owned:5,blocked:row.estimated?'Check packed copies first.':null}]));
          apiWrite=async(path,body)=>{writes.push(body);return {section_id:'white',expect:'proof',options,receipt:'saved-proof'};};
          chooseSection('white').click();await flush();
          const groups=openDialog().querySelectorAll('.audit-difference');
          assert.equal(groups.length,2);
          const radios=groups[1].querySelectorAll('input');
          assert(!radios[0].disabled); assert(radios[1].disabled);assert(groups[1].textContent.includes('Check packed copies first.'));
          radios[0].checked=true;radios[0].fire('change');
          action('Preview choices').click();await flush();
          assert(writes[1].saved);assert(!writes[1].counts);
          same(writes[1].decisions,{[rows[1].key]:'current'});
          action('Clear choices').click();
          assert.equal(action('Accept & apply audit'),null);assert(action('Preview choices').disabled);
          assert.equal(writes.length,2);
        """)

    def test_mixed_printing_swap_previews_row_removal_and_filing_of_new_holding(self):
        self.run_js("""
          render();
          const first={...rows[0],expected:3,observed:0};
          const second={...rows[1],estimated:false,expected:0,observed:3};
          const audit={current:true,needs_review:true,expected:3,observed:3,missing:3,extra:3,
            mismatch_rows:2,differences:[first,second]};
          api=async()=>detail({can_reconcile:true,section:{...white,audit}});
          const options={[first.key]:{owned:3,next_owned:0,blocked:null},[second.key]:{owned:0,next_owned:3,blocked:null}};
          apiWrite=async(path,body)=>({section_id:'white',expect:'proof',options,receipt:'ready'});
          chooseSection('white').click();await flush();
          const groups = openDialog().querySelectorAll('.audit-difference');
          assert(groups[0].textContent.includes('Owned total: 3 → 0 · Removes printing from collection'));
          assert(groups[1].textContent.includes('Owned total: 0 → 3 · Adds new holding'));
          for(const group of groups){
            const scanned=group.querySelectorAll('input')[1];scanned.checked=true;scanned.fire('change');
          }
          action('Preview choices').click();await flush();
          assert(openDialog().textContent.includes('Removes this printing and its recorded storage location'));
          assert(openDialog().textContent.includes('Records a new holding in Storage box · Row 1 · White creatures'));
          assert(action('Accept & apply audit'));
        """)

    def test_historical_and_unidentified_differences_can_keep_current_without_adjusting_inventory(self):
        self.run_js("""
          render(); const writes=[];
          const audit={current:true,needs_review:true,expected:5,observed:7,mismatch_rows:1,missing:1,
            extra:3,unidentified_extra:3,differences:[{name:'Goblin',decision_key:'legacy-0',expected:1,observed:0}]};
          api=async()=>detail({can_reconcile:true,section:{...white,audit}});
          const blocked={owned:null,next_owned:null,blocked:'Identify the physical printing in a new count.'};
          const options={'legacy-0':blocked,unidentified:blocked};
          apiWrite=async(path,body)=>{writes.push(body);return body.preview?{section_id:'white',expect:'proof',options,receipt:'receipt'}:
            {expect:'saved',rows,section:{...white,audit:{...audit,needs_review:false,unidentified_choice:'current',
              differences:audit.differences.map(row=>({...row,choice:'current'}))}}};};
          chooseSection('white').click();await flush();
          const groups=openDialog().querySelectorAll('.audit-difference');
          assert.equal(groups.length,2);assert(groups[1].textContent.includes('Unidentified copies'));
          for(const group of groups){
            const [current,scanned]=group.querySelectorAll('input'); assert(scanned.disabled);assert(!current.disabled);
            current.checked=true;current.fire('change');
          }
          action('Preview choices').click();await flush();action('Accept & apply audit').click();await flush();
          same(writes[2].decisions,{'legacy-0':'current',unidentified:'current'});assert.equal(writes[2].receipt,'receipt');
          assert(!openDialog().textContent.includes('Needs review'));assert(!openDialog().textContent.includes('No differences'));
          assert(openDialog().textContent.includes('3 unidentified copies') && openDialog().textContent.includes('Kept current'));
        """)

    def test_changed_expectations_recompare_the_observations_and_invalidate_previous_choices(self):
        self.run_js("""
          render(); let expect='first', writes=[];
          api=async()=>detail({expect,can_reconcile:true,
            rows:expect==='first'?rows:[{...rows[0],quantity:6}],
            section:expect==='first'?white:{...white,quantity:6}});
          const options = Object.fromEntries(rows.map(row=>[row.key,{owned:8,next_owned:7,blocked:null}]));
          apiWrite=async(path,body)=>{
            writes.push(body);
            if(body.preview)return {section_id:'white',expect,options,receipt:'received'};
            expect='changed';
            throw new ApiError(409,'The records changed.');
          };
          chooseSection('white').click();await flush();action('Count by hand').click();
          countInput(nonfoil).value='2';countInput(foil).value='1';action('Review count').click();await flush();
          const pick=openDialog().querySelector('.audit-difference').querySelectorAll('input')[1];
          pick.checked=true;pick.fire('change');action('Preview choices').click();await flush();
          action('Accept & apply audit').click();await flush();assert(action('Reload section'));
          action('Reload section').click();await flush();
          assert(openDialog().textContent.includes('Your physical counts are retained'));
          assert(openDialog().textContent.includes('Keep current 6'));assert(openDialog().textContent.includes('Accept counted 2'));
          assert(openDialog().textContent.includes('Accept counted 1'));
          assert(openDialog().querySelectorAll('.audit-difference input').every(r=>!r.checked));
          same(writes[3].decisions,{});same(writes[3].counts,{[rows[0].key]:2});
          same(writes[3].unlisted,[{set:'fdn',collector_number:'1',finish:'foil',quantity:1}]);
          assert.equal(writes[3].expect,'changed');assert(writes[3].preview);
        """)

    def test_section_search_accepts_exact_printing_with_hash_and_location_queries(self):
        self.run_js("""
          render();
          const other = {...rows[0], key: 'fdn|11|nonfoil', collector_number: '11', location: 'Row 1 #2'};
          const token = {key: 'token-card', name: 'Elf Warrior / Copy', set: 'tfdn', collector_number: '4', finish: 'etched',
            quantity: 1, manualLabel: 'Elf Warrior · #4 / Copy · #3 · TFDN · etched', token: {back_collector_number: '3'}};
          api = async () => detail({rows: [...rows, other, token]});
          chooseSection('white').click(); await flush();
          const cards = openDialog().querySelector('.col-map-contents');
          const search = cards.querySelector('input');
          const find = query => {
            search.value = query; search.fire('input');
            return cards.querySelectorAll('li').map(row => row.textContent);
          };
          const first = find('FDN #1');
          assert.equal(first.length, 2);
          assert(first.every(row => row.includes('FDN 1 ·')));
          const precise = find('fdn# 1 non-foil');
          assert.equal(precise.length, 1);
          assert(precise[0].includes('Row 1 B'));
          const foilOnly = find('FDN #1 · Foil');
          assert.equal(foilOnly.length, 1);
          assert(foilOnly[0].includes('FDN 1 · Foil'));
          assert.equal(find('FDN 1 · Foil').join(), foilOnly.join());
          assert.equal(find('Alpha foil').join(), foilOnly.join());
          assert.equal(find('foil').join(), foilOnly.join());
          assert.equal(find('Alpha nonfoil').length, 2);
          assert.equal(find('Row 1 non-foil').length, 2);
          assert.equal(find('FDN 1').join(), first.join());
          assert.equal(find('Row 1 #2').length, 1);
          assert.equal(find('TFDN #3 · Etched').length, 1);
          assert.equal(find('fdn #123').length, 0);
        """)

    def test_finish_words_in_card_and_location_names_remain_searchable(self):
        self.run_js("""
          render();
          api = async () => detail({rows: [{...rows[0], name: 'Etched Champion', location: 'Foil binder'}, rows[1]]});
          chooseSection('white').click(); await flush();
          const cards = openDialog().querySelector('.col-map-contents'), search = cards.querySelector('input');
          for (const query of ['Etched Champion', 'Etched Champion nonfoil', 'non-foil Etched Champion', 'Foil binder']) {
            search.value = query; search.fire('input');
            assert.equal(cards.querySelectorAll('li').length, 1);
            assert(cards.querySelector('li').textContent.includes('Etched Champion'));
          }
          search.value = 'Etched Champion foil'; search.fire('input');
          assert.equal(cards.querySelectorAll('li').length, 0);
        """)

    def test_capacity_uses_each_collections_current_container_counts(self):
        self.run_js("""
          const containers = [{name: 'Storage box', sections: ['Row 1', 'Row 2'], capacity: 6},
            {name: 'Binder', sections: [], capacity: null}];
          const binder = {id: 'binder', label: 'Binder', container: 'Binder', quantity: 30};
          const tokens = {id: 'tokens', label: 'Token cards', container: 'Storage box', place: 'Row 2', quantity: 2, token_quantity: 2};
          render({containers, sections: [white, red, black, tokens, binder, unknown]});
          const home = main.querySelectorAll('.col-map-capacity');
          assert.equal(home.length, 1);
          assert.match(home[0].textContent, /About 10 of 6 places/);
          assert.match(home[0].textContent, /including 2 loose token cards/);
          assert.match(home[0].textContent, /4 over capacity/);
          as('user2', MAY.user2);
          drawCollectionStorageMap({space: 'user2', ready: true, editable: true,
            containers: [{name: 'Member binder', sections: [], capacity: 6}],
            sections: [{id: 'binder', label: 'Binder', container: 'Member binder', quantity: 2},
              {...tokens, container: 'Member binder', place: null, quantity: 0, token_quantity: null, auditable: false}]}, 'user2');
          const personal = main.querySelectorAll('.col-map-capacity');
          assert.equal(personal.length, 1);
          assert.match(personal[0].textContent, /At least 2 of 6 places/);
          assert.doesNotMatch(personal[0].textContent, /over capacity/);
        """)

    def test_a_detail_refresh_keeps_other_open_empty_sections_visible(self):
        self.run_js("""
          render();
          physicalRows()[0].setAttribute('open', '');
          physicalRows()[1].setAttribute('open', '');
          chooseSection('green').closest('details').setAttribute('open', '');
          api = async () => detail({section: {...white, quantity: 7}});
          chooseSection('white').click(); await flush(); action('Close').click();
          assert(chooseSection('white').textContent.includes('7 cards'));
          assert.equal(chooseSection('green').closest('details').getAttribute('open'), '');
          assert.equal(physicalRows()[1].getAttribute('open'), '');
          assert.equal(document.activeElement, chooseSection('white'));
        """)

    def test_stale_inventory_marks_the_loose_counts_and_capacity_above_the_map(self):
        self.run_js("""
          const cached = 'Deck Lab is showing its last available collection. Reload before recording an audit.';
          const containers = [{name: 'Storage box', sections: ['Row 1'], capacity: 4}];
          render({containers, sections: [white], ready: false, inventory_stale: 'Database unavailable', message: cached});
          const overview = main.querySelector('.col-map-overview');
          assert.equal(overview.children[0].textContent, cached);
          assert(overview.querySelector('h2').textContent.includes('Last recorded'));
          assert.match(overview.querySelector('.col-map-capacity').textContent, /Last recorded · About 5 of 4 places/);
          clear(main);
          render({containers, sections: [white], ready: false, message: 'Update the database to record an audit.'});
          assert.equal(main.querySelector('.col-map-overview').querySelector('h2').textContent, 'Expected loose cards');
          assert.match(main.querySelector('.col-map-capacity').textContent, /^About 5 of 4 places/);
        """)

    def test_unavailable_current_counts_keep_audit_history_without_claiming_contents_matched(self):
        self.run_js("""
          const audit = {current: null, expected: 5, observed: 5, mismatch_rows: 0, extra: 0, differences: []};
          const cached = {...white, audit};
          const reviewed = {...red, audit: {...audit, needs_review: true}};
          render({ready: false, sections: [cached, reviewed]});
          assert(chooseSection('white').textContent.includes('Current counts unavailable'));
          assert(!chooseSection('white').textContent.includes('Count matched'));
          assert(chooseSection('red').textContent.includes('Needs review'));
          assert(chooseSection('red').textContent.includes('Current counts unavailable'));
          api = async () => detail({section: cached, ready: false, editable: false});
          chooseSection('white').click(); await flush();
          const history = openDialog().querySelector('.col-map-history');
          assert(history.textContent.includes('Last audited'));
          assert(history.textContent.includes('Current counts are unavailable for comparison.'));
          assert(!history.textContent.includes('contents have changed'));
        """)

    def test_one_place_container_names_the_limit_and_warns_only_above_it(self):
        self.run_js("""
          for (const quantity of [1, 2]) {
            clear(main);
            render({containers: [{name: 'Storage box', sections: ['Row 1'], capacity: 1}],
              sections: [{...white, quantity}], excluded: []});
            assert.equal(main.querySelector('.col-map-total').textContent, quantity === 1 ? '1 card' : '2 cards');
            const line = main.querySelector('.col-map-capacity');
            assert.equal(line.textContent, quantity === 1 ? 'About 1 of 1 place' : 'About 2 of 1 place · 1 over capacity');
            assert.equal(line.matches('.box-warn'), quantity > 1);
          }
        """)

    def test_count_review_payload_and_saved_differences_are_section_scoped(self):
        self.run_js("""
          render(); const writes = [];
          physicalRows()[0].setAttribute('open', '');
          api = async () => detail();
          apiWrite = async (path, body) => {
            writes.push([path, body]);
            return {section: {...white, audit: {audited_at: '2026-11-21T03:00:00Z', current: true,
              expected: 5, observed: 3, mismatch_rows: 1, extra: 1, missing: 3, surplus: 0,
              differences: [{...rows[0], expected: 3, observed: 0}]}}};
          };
          chooseSection('white').click(); await flush();
          action('Count by hand').click();
          assert(openDialog().textContent.includes('2 expected (estimate)'));
          assert(openDialog().textContent.includes('Row 1 B'));
          const describedBy = countInput(foil).getAttribute('aria-describedby');
          assert.equal(document.getElementById(describedBy).textContent, '2 expected (estimate)');
          action('Review count').click(); assert.equal(document.activeElement, countInput(nonfoil));
          countInput(nonfoil).value = '-1'; action('Review count').click();
          assert.equal(writes.length, 0);
          countInput(nonfoil).value = '0'; countInput('Unidentified copies').value = '1';
          action('Unentered counts match').click();
          assert.equal(countInput(nonfoil).value, '0');
          assert.equal(countInput(foil).value, '2');
          action('Review count').click();
          assert(openDialog().textContent.includes('3 missing'));
          assert(openDialog().textContent.includes('1 unidentified copy'));
          assert(openDialog().textContent.includes('3 expected · 0 counted'));
          assert(!openDialog().textContent.includes('FDN 1 · Foil'));
          assert.equal(writes.length, 0);
          action('Edit count').click();
          assert.equal(countInput(nonfoil).value, '0');
          action('Review count').click(); action('Accept & save audit').click(); await flush();
          same(writes, [['/api/collection/storage-map', {space: 'home', section: 'white', expect: 'proof',
            counts: {'fdn|1|nonfoil': 0, 'fdn|1|foil': 2}, extra: 1}]]);
          assert(openDialog().textContent.includes('Audit saved.'));
          assert(openDialog().textContent.includes('Last audited'));
          assert(openDialog().textContent.includes('3 expected · 0 counted'));
          assert(chooseSection('white').textContent.includes('Needs review'));
          assert(physicalRows()[0].querySelector('summary').textContent.includes('Needs review · 1 section'));
          assert(!chooseSection('black').textContent.includes('Never audited'));
          assert.equal(physicalRows()[0].getAttribute('open'), '');
          action('Keep for later').click();
          assert.equal(document.activeElement, chooseSection('white'));
        """)

    def test_stale_and_unplaced_sections_require_new_proof_or_a_location(self):
        self.run_js("""
          render(); let reads = 0, writes = 0;
          api = async path => {
            reads++;
            if (path.endsWith('unfiled')) return detail({section: unknown, editable: false,
              message: 'Assign a storage location before starting an audit.'});
            return detail({expect: 'proof-' + reads});
          };
          apiWrite = async () => { writes++; throw new ApiError(409, 'This section changed.'); };
          chooseSection('unfiled').click(); await flush();
          assert(openDialog().textContent.includes('Assign a storage location'));
          assert(openDialog().textContent.includes('Expected cards'));
          assert(openDialog().textContent.includes('FDN 1 · Non-foil'));
          assert.equal(action('Count by hand'), null);
          assert(openDialog().querySelectorAll('button').every(button => button.textContent.trim() || button.getAttribute('aria-label')));
          action('Close').click();
          chooseSection('white').click(); await flush();
          action('Count by hand').click(); action('Unentered counts match').click();
          action('Review count').click();
          assert(openDialog().textContent.includes('All 5 expected cards match the estimates shown. No differences.'));
          assert(!openDialog().textContent.includes('null'));
          action('Accept & save audit').click(); await flush();
          assert.equal(writes, 1); assert.equal(reads, 2);
          assert(openDialog().textContent.includes('This section changed.'));
          assert.equal(action('Accept & save audit'), null);
          action('Reload section').click(); await flush();
          assert.equal(reads, 3); assert(action('Count by hand')); assert.equal(writes, 1);
        """)

    def test_unconfirmed_save_rechecks_revision_before_resuming_the_count(self):
        self.run_js("""
          const recorded = {...white, audit: {current: true, needs_review: true, expected: 5, observed: 2,
            missing: 3, mismatch_rows: 1, extra: 0, differences: [{...rows[0], expected: 3, observed: 0}]}};
          for (const committed of [false, true]) {
            clear(main); render(); let writes = 0, reads = 0;
            api = async () => {
              reads++;
              if (reads === 2) throw new ApiError(0, 'Section read interrupted');
              return committed && reads > 2 ? detail({expect: 'new-proof', section: recorded}) : detail();
            };
            apiWrite = async () => {
              writes++;
              if (committed) return {};
              throw new ApiError(0, 'Connection lost');
            };
            chooseSection('white').click(); await flush();
            action('Count by hand').click(); countInput(nonfoil).value = '0';
            action('Unentered counts match').click(); action('Review count').click();
            action('Accept & save audit').click(); await flush();
            assert.equal(action('Accept & save audit'), null);
            assert(openDialog().textContent.includes('save could not be confirmed'));
            action('Reload section').click(); await flush();
            action('Try again').click(); await flush();
            assert.equal(writes, 1);
            if (committed) {
              assert(openDialog().textContent.includes('Last audited'));
              assert.equal(action('Accept & save audit'), null);
              assert(openDialog().textContent.includes('3 expected · 0 counted'));
            } else {
              assert(openDialog().textContent.includes('Review your count'));
              assert(action('Accept & save audit'));
              action('Edit count').click();
              assert.equal(countInput(nonfoil).value, '0');
            }
            colCloseSheets();
          }
        """)

    def test_late_section_read_and_detached_controls_stay_with_the_original_profile(self):
        self.run_js("""
          render();
          let resolveRead, reads = 0;
          api = () => { reads++; return new Promise(resolve => { resolveRead = resolve; }); };
          const old = chooseSection('white');
          old.click(); const loading = openDialog();
          as('user1', MAY.user1);
          render(); resolveRead(detail()); await flush();
          assert(!loading.textContent.includes('Count by hand'));
          old.click(); assert.equal(reads, 1);
          colCloseSheets(); chooseSection('white').click(); assert.equal(reads, 2);
        """)

    def test_saved_manual_audit_keeps_named_extras_and_can_be_rechecked(self):
        self.run_js("""
          const named = {name: 'Beta', set: 'fdn', collector_number: '2', finish: 'etched', quantity: 1};
          const difference = {...named, key: 'fdn|2|etched', expected: 0, observed: 1};
          const recorded = {...white, audit: {current: false, needs_review: true, expected: 5, observed: 6,
            mismatch_rows: 1, extra: 1, unidentified_extra: 0, differences: [difference]}};
          render();
          api = async () => detail({excluded_names: ['Island']});
          let picker; const writes = [];
          globalThis.openStorageAuditUnlisted = options => { picker = options; };
          apiWrite = async (path, body) => {
            writes.push(body);
            return writes.length === 1 ? {section: recorded, expect: 'next-proof'} :
              {section: {...white, audit: {current: true, needs_review: false, expected: 5, observed: 5,
                mismatch_rows: 0, extra: 0, differences: []}}, expect: 'latest-proof'};
          };
          physicalRows()[0].setAttribute('open', '');
          chooseSection('white').click(); await flush();
          action('Count by hand').click();
          action('Identify unlisted printings').click();
          same(picker.excludedNames, ['Island']); assert(picker.current());
          picker.finish([named]);
          assert(openDialog().textContent.includes('Beta'));
          action('Unentered counts match').click(); action('Review count').click();
          assert(openDialog().textContent.includes('0 expected · 1 counted')); assert.equal(writes.length, 0);
          action('Accept & save audit').click(); await flush();
          same(writes[0].unlisted, [{set: 'fdn', collector_number: '2', finish: 'etched', quantity: 1}]);
          assert.equal(writes[0].extra, 0);
          assert(chooseSection('white').textContent.includes('Needs review'));
          assert(chooseSection('white').textContent.includes('Changed since audit'));
          assert(action('Keep for later')); assert(action('Review collection copies'));
          action('Count by hand').click(); action('Unentered counts match').click();
          action('Review count').click(); action('Accept & save audit').click(); await flush();
          assert.equal(writes[1].expect, 'next-proof'); assert(!writes[1].unlisted);
          assert(chooseSection('white').textContent.includes('Count matched'));
          assert(!physicalRows()[0].querySelector('summary').textContent.includes('Needs review'));
        """)

    def test_stale_reload_refreshes_the_collapsed_rows_follow_up_status(self):
        self.run_js("""
          const reviewed = {...white, audit: {current:false, mismatch_rows:1, extra:0, needs_review:true,
            expected:5, observed:3, missing:2, differences:[{...rows[1], expected:2, observed:0}]}};
          const matching = {...white, audit: {current:true, mismatch_rows:0, extra:0, needs_review:false,
            expected:5, observed:5, differences:[]}};
          render({sections:[reviewed, red, black, empty, unknown]});
          let reads = 0;
          api = async () => detail({section:++reads === 1 ? reviewed : matching});
          apiWrite = async () => { throw new ApiError(409, "An audit was saved elsewhere."); };
          physicalRows()[0].setAttribute('open', '');
          chooseSection('white').click(); await flush();
          assert(physicalRows()[0].querySelector('summary').textContent.includes('Needs review'));
          action('Count by hand').click(); action('Unentered counts match').click();
          action('Review count').click(); action('Accept & save audit').click(); await flush();
          action('Reload section').click(); await flush();
          assert(openDialog().textContent.includes('All 5 expected cards accounted for. No differences.'));
          action('Close').click();
          assert.equal(document.activeElement, chooseSection('white'));
          assert(chooseSection('white').textContent.includes('Count matched'));
          assert(!physicalRows()[0].querySelector('summary').textContent.includes('Needs review'));
        """)

    def test_reconcilable_review_supports_bulk_controls_save_for_later_and_confirmed_decline(self):
        self.run_js("""
          render(); let finishPreview; const writes = [];
          api = async () => detail({can_reconcile: true});
          const options = {
            [rows[0].key]: {owned: 5, next_owned: 3, blocked: null},
            [rows[1].key]: {owned: 2, next_owned: 1, blocked: 'Check packed copies first.'},
          };
          apiWrite = async (path, body) => {
            writes.push(body);
            if (body.preview && writes.length === 1) return new Promise(resolve => { finishPreview = () => resolve({section_id:'white', expect:'proof', options}); });
            if (body.preview) return {section_id:'white', expect:'proof', options, receipt:'r1'};
            return {expect:'next', rows, section:{...white, audit:{current:true, needs_review:true, expected:5, observed:2, mismatch_rows:2, missing:3, extra:0, differences:[]}}};
          };
          chooseSection('white').click(); await flush();
          action('Count by hand').click(); countInput(nonfoil).value='1'; countInput(foil).value='1';
          action('Review count').click();
          // While initial preview(true) is in flight, Preview choices is disabled and no plain rows flash.
          assert(action('Preview choices').disabled);
          assert.equal(openDialog().querySelectorAll('.audit-difference').length, 0);
          await Promise.resolve(); finishPreview(); await flush();
          assert.equal(openDialog().querySelectorAll('.audit-difference').length, 2);
          assert(action('Preview choices').disabled, 'Must not silently save with zero choices');
          assert(action('Accept all counted').getAttribute('class').includes('btn-sm'));
          assert(action('Keep all current').getAttribute('class').includes('btn-sm'));
          action('Accept all counted').click();
          const groups = openDialog().querySelectorAll('.audit-difference');
          assert(groups[0].querySelectorAll('input')[1].checked);
          assert(!groups[1].querySelectorAll('input')[1].checked, 'Blocked row must be skipped by Accept all');
          assert(openDialog().textContent.includes('1 blocked difference cannot be accepted automatically'));
          assert(!action('Preview choices').disabled);
          action('Keep all current').click();
          assert(openDialog().querySelectorAll('.audit-difference').every(g => g.querySelectorAll('input')[0].checked));
          action('Clear choices').click();
          assert(action('Preview choices').disabled);
          // Decline audit confirms and returns to section detail without writing.
          const writesBeforeDecline = writes.length;
          action('Decline audit').click();
          const confirm = openDialog();
          assert(confirm.classList.contains('sheet-confirm'));
          button(confirm, 'Return to review').click();
          assert(action('Save for later'));
          action('Decline audit').click();
          button(openDialog(), 'Decline and discard').click();
          assert.equal(writes.length, writesBeforeDecline);
          assert(action('Count by hand'));
          // Explicit Save for later writes unresolved audit intentionally.
          action('Count by hand').click(); countInput(nonfoil).value='1'; countInput(foil).value='1';
          action('Review count').click(); await flush();
          action('Save for later').click(); await flush();
          const savedWrite = writes.find(body => !body.preview);
          assert(savedWrite && !savedWrite.decisions);
        """)

    def test_saved_audit_can_be_declined_when_current_or_stale_with_cards_audit_only(self):
        self.run_js("""
          for (const current of [true, false]) {
            clear(main);
            as('user1', {...MAY.user1, audit_spaces: ['home']});
            const audit = {current, needs_review: true, expected: 5, observed: 3, missing: 2, extra: 1,
              mismatch_rows: 2, differences: [{...rows[0], expected: 3, observed: 1}]};
            render({can_audit: true, editable: false, sections: [{...white, audit}, red, black, empty, unknown]});
            assert(chooseSection('white').textContent.includes(current ? '2 missing · 1 extra' : 'Changed since audit'));
            api = async () => detail({can_audit: true, editable: false, can_reconcile: true, section: {...white, audit}});
            const writes = [];
            apiWrite = async (path, body) => {
              writes.push([path, body]);
              if (body.preview) return {section_id:'white', expect:'proof', options:{[rows[0].key]:{owned:3,next_owned:1,blocked:null}}};
              return {section: {...white, audit: null}, rows, expect: '0:fresh'};
            };
            chooseSection('white').click(); await flush();
            const declineBtn = action('Decline saved audit');
            const cls = declineBtn && declineBtn.getAttribute('class') || '';
            assert(cls.includes('btn-sm') && cls.includes('btn-secondary') && cls.includes('btn-danger'), cls);
            declineBtn.click();
            const confirm = openDialog();
            assert(confirm.classList.contains('sheet-confirm'));
            assert(button(confirm, 'Decline and discard').getAttribute('class').includes('btn-danger'));
            button(confirm, 'Decline and discard').click(); await flush();
            const dismissCall = writes.find(([, body]) => body.dismiss === true);
            same(dismissCall, ['/api/collection/storage-map', {space: 'home', section: 'white', expect: 'proof', saved: true, dismiss: true}]);
            assert(openDialog().textContent.includes('Saved audit declined and removed.'));
            assert(!chooseSection('white').textContent.includes('Needs review'));
            colCloseSheets();
          }
        """)

    def test_storage_map_errors_scroll_into_view_on_preview_save_and_dismiss(self):
        self.run_js("""
          const scrolled = [];
          Node.prototype.scrollIntoView = function(opts) { scrolled.push([this.textContent, opts]); };
          try {
            const audit = {current: true, needs_review: true, expected: 5, observed: 3, missing: 2, extra: 0,
              mismatch_rows: 1, differences: [{...rows[0], expected: 3, observed: 1}]};
            render({sections: [{...white, audit}, red, black, empty, unknown]});
            api = async () => detail({can_reconcile: true, section: {...white, audit}});
            const options = {[rows[0].key]: {owned: 3, next_owned: 1, blocked: null}};
            let mode = 'preview-409';
            apiWrite = async (path, body) => {
              if (body.preview && !Object.keys(body.decisions || {}).length) return {section_id:'white', expect:'proof', options};
              if (mode === 'preview-409') throw new ApiError(409, 'Conflict on preview.');
              if (mode === 'dismiss-409') throw new ApiError(409, 'Conflict on dismiss.');
              if (body.preview) return {section_id:'white', expect:'proof', options, receipt:'r1'};
              throw new ApiError(400, 'Save failed.');
            };
            chooseSection('white').click(); await flush();
            const radio = openDialog().querySelector('.audit-difference').querySelectorAll('input')[1];
            radio.checked = true; radio.fire('change');
            action('Preview choices').click(); await flush();
            assert(scrolled.some(([text, opts]) => text.includes('Conflict on preview.') && opts?.block === 'nearest'),
              JSON.stringify(scrolled));
            assert(action('Retry review') && action('Refresh section'));
            assert.equal(document.activeElement.getAttribute('role'), 'alert');
            scrolled.length = 0;
            mode = 'save-400';
            action('Retry review').click(); await flush();
            action('Accept & apply audit').click(); await flush();
            assert(scrolled.some(([text, opts]) => text.includes('Save failed.') && opts?.block === 'nearest'),
              JSON.stringify(scrolled));
            scrolled.length = 0;
            mode = 'dismiss-409';
            action('Decline saved audit').click();
            button(openDialog(), 'Decline and discard').click(); await flush();
            assert(scrolled.some(([text, opts]) => text.includes('Conflict on dismiss.') && opts?.block === 'nearest'),
              JSON.stringify(scrolled));
          } finally {
            delete Node.prototype.scrollIntoView;
          }
        """)

    def test_token_rows_do_not_repeat_identical_printing_subtitle(self):
        self.run_js("""
          const dup = storageMapRowIdentity({name: 'Rabbit', manualLabel: 'Rabbit'});
          assert.equal(dup.querySelector('.sub'), null);
          assert.equal(dup.textContent, 'Rabbit');
          const distinct = storageMapRowIdentity({name: 'Rabbit', set: 'tblb', collector_number: '3', finish: 'nonfoil'});
          assert.equal(distinct.querySelector('.sub').textContent, 'TBLB 3 · Non-foil');
        """)
