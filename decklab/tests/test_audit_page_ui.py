"""The Scan tab routes own-space checks and collection intake to their respective reviews."""
import json
import subprocess
import unittest

from decklab.tests.test_collection_storage_map_ui import FIXTURE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


PICKERS = FIXTURE + """
  // Keep the real entry route and its return page. Camera session behavior is exercised separately.
  const launches = [], launchCamera = globalThis.openScanCamera;
  globalThis.openScanCamera = options => { launches.push(options); };
  const targetLink = href => main.querySelector('.audit-target-link[href="' + href + '"]');
  const targetUrls = host => host.querySelectorAll('.audit-target-link').map(link => link.getAttribute('href'));
  function chooseCameraOption(host, label) {
    const choices = host.querySelectorAll('button').filter(node =>
      (node.getAttribute('aria-label') || node.textContent).includes(label));
    assert.equal(choices.length, 1, 'Expected one button for ' + label + ' in ' + host.textContent);
    choices[0].click();
  }
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class AuditPageTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), PICKERS + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_camera_opens_immediately_in_the_mode_allowed_for_this_entry(self):
        self.run_js("""
          const reads = [];
          api = path => new Promise(resolve => reads.push({path, resolve}));
          for (const [profile, may, hash, expected] of [
            ['matt', MAY.admin, '#/audit', 'add'],
            ['matt', MAY.admin, '#/audit?mode=audit', 'audit'],
            ['user1', MAY.user1, '#/audit', 'audit'],
            ['user2', MAY.user2, '#/audit', 'add'],
            ['user1', {...MAY.user1, audit_spaces:[]}, '#/audit', null],
          ]) {
            as(profile, may);
            location.hash = hash;
            const launchesBefore = launches.length;
            const pending = showCardAudits(routeToken);
            assert.equal(launches.length, launchesBefore + Number(Boolean(expected)));
            if (expected) {
              const launch = launches.at(-1);
              assert.equal(launch.initialMode, expected);
              assert.equal(launch.space, ownSpace());
              assert(launch.current());
              location.hash = '#/library';
              assert(!launch.current(), 'The open camera belongs to the launching route');
              location.hash = hash;
            } else assert.equal(reads.length, 0);
            for (const {path, resolve} of reads.splice(0))
              resolve(path === '/api/decks' ? {decks:[]} : {space:ownSpace(), can_audit:true, sections:[]});
            await pending;
          }
        """)

    def test_closing_the_camera_reads_the_latest_storage_counts_and_saved_differences(self):
        self.run_js("""
          as('user1', MAY.user1); location.hash = '#/audit';
          let session, reads = 0, audited = false;
          globalThis.openScanCamera = options => (session = launchCamera(options));
          api = async path => {
            if (path === '/api/decks') return {decks:[]};
            assert.equal(path, '/api/collection/storage-map'); reads++;
            return {space:'home', can_audit:true,
              sections:[{...white, quantity:audited ? 4 : 5, audit:audited ? {needs_review:true} : null}]};
          };
          await showCardAudits(routeToken);
          assert.equal(reads, 0);
          session.active.sheet.close(); await flush();
          assert.equal(reads,1);
          const href='#/collection?view=map&scan-section=white';
          assert(targetLink(href).textContent.includes('5 cards'));
          assert(!main.querySelector('.audit-saved'));
          button(main,'Open camera').click(); audited = true;
          session.active.sheet.close(); await flush();
          assert.equal(reads,2);
          assert(targetLink(href).textContent.includes('4 cards'));
          assert(main.querySelector('.audit-saved').querySelector('a[href="#/collection?view=map&review-section=white"]'));
          assert.equal(main.querySelectorAll('.audit-target-link').length, 1);
        """)

    def test_camera_intake_checks_the_fresh_collection_before_returning_an_editor(self):
        self.run_js("""
          location.hash = '#/audit';
          const reads = [];
          api = path => new Promise(resolve => reads.push({path, resolve}));
          as('user1', MAY.user1);
          assert.equal(await loadScannerAddView('home', () => true), null);
          as('user2', MAY.user2);
          assert.equal(await loadScannerAddView('home', () => true), null);
          assert.equal(reads.length, 0);
          for (const data of [{space:'home', editable:true}, {space:'user2', editable:false}]) {
            const loading = loadScannerAddView('user2', () => true);
            const read = reads.pop(), url = new URL(read.path, 'https://example.com');
            assert.equal(url.pathname, '/api/collection');
            assert.equal(url.searchParams.get('space'), 'user2');
            read.resolve(data);
            await assert.rejects(loading, /editing access/);
          }
          let loading = loadScannerAddView('user2', () => true);
          as('user4', {...MAY.user2, spaces:['user4']});
          reads.pop().resolve({space:'user2', editable:true});
          assert.equal(await loading, null);
          as('user2', MAY.user2);
          loading = loadScannerAddView('user2', () => true);
          reads.pop().resolve({space:'user2', editable:true, ready:true, scan:{available:true}});
          const cv = await loading;
          assert(colActive(cv) && cv.editable && cv.space === 'user2');
          state.may = {...MAY.user2, spaces:[]};
          assert(!colActive(cv), 'Import loses its authority if collection-edit permission is revoked');
        """)

    def test_camera_audit_picker_checks_own_storage_detail_before_starting_a_count(self):
        self.run_js("""
          as('matt', MAY.admin); location.hash = '#/audit';
          const requested = [], writes = [];
          const cv = colView({space:'home', editable:true, scan:{available:false}}, 'home', routeToken, 'scan');
          cv.root = main;
          const session = launchCamera({space:'home', current:()=>true, initialMode:'add', cv});
          const add = session.active;
          addScanCard(add,{name:'New acquisition',set:'fdn',collector_number:'100',finish:'nonfoil'});
          let detailReads = 0;
          api = async path => {
            requested.push(path);
            if (path === '/api/collection/storage-map')
              return {space:'home', can_audit:true, sections:[white, unknown]};
            assert.equal(path, '/api/collection/storage-map?section=white');
            return detail({space:++detailReads === 1 ? 'user2' : 'home',
              can_audit:true, editable:true, excluded_names:[], scan:{available:false}});
          };
          apiWrite = (path,body) => {
            writes.push([path,body]);
            return {section:{...white,audit:{expected:5,observed:5,mismatch_rows:0,extra:0,missing:0,surplus:0,
              revision:1,differences:[],current:true}},expect:'next'};
          };
          session.chooseAudit();
          const host = add.sheet.dialog.querySelector('.scan-target-panel');
          assert.equal(requested.length, 0);
          chooseCameraOption(host,'Storage section'); await flush();
          assert(!host.textContent.includes(unknown.label));
          chooseCameraOption(host,white.label); await flush();
          assert.equal(session.active, add, 'A response for a different collection must never start a count');
          assert(host.querySelector('[role="alert"]') && !host.textContent.includes(rows[0].name));
          chooseCameraOption(host,'Try again'); await flush();
          same(requested, ['/api/collection/storage-map', '/api/collection/storage-map?section=white',
            '/api/collection/storage-map?section=white']);
          const scan = session.active, sheet = scan.sheet;
          assert.equal(scan.audit.title, 'Storage box · Row 1 · White creatures');
          same(scan.audit.rows.map(row => row.key), rows.map(row => row.key));
          for (const row of rows) for (let i=0; i<row.quantity; i++) addScanCard(scan,row);
          button(sheet.foot,'Finish audit').click(); assert.equal(writes.length,0);
          button(sheet.foot,'Accept & save audit').click(); await flush();
          same(writes, [['/api/collection/storage-map', {space:'home', section:'white', expect:'proof',
            counts:{'fdn|1|nonfoil':3, 'fdn|1|foil':2}, extra:0}]]);
          assert(sheet.body.textContent.includes('Last audited'));
          button(sheet.foot,'Done').click(); await flush();
          assert.equal(session.active,add);
          same(add.pending.map(row => [row.name,row.quantity]), [['New acquisition',1]]);
          assert.equal(document.querySelectorAll('dialog[open]').length,1);
        """)

    def test_back_and_losing_ownership_invalidate_an_in_flight_camera_picker(self):
        self.run_js("""
          for (const exit of ['back','profile']) {
            as('matt', MAY.admin); location.hash = '#/audit';
            let resolve, choices = 0;
            const profile = state.profile, host = el('div');
            main.append(host);
            api = async path => {
              if (path === '/api/collection/storage-map')
                return {space:'home', can_audit:true, sections:[white]};
              assert.equal(path, '/api/collection/storage-map?section=white');
              return new Promise(complete => { resolve = complete; });
            };
            drawScannerAuditTargets(host, {space:'home', current:() => state.profile === profile,
              choose:() => choices++, cancel(){}});
            chooseCameraOption(host,'Storage section'); await flush();
            chooseCameraOption(host,white.label); await flush();
            assert(resolve);
            if (exit === 'back') chooseCameraOption(host,'Back');
            else as('user2', MAY.user2);
            resolve(detail({can_audit:true, excluded_names:[], scan:{available:true}})); await flush();
            assert.equal(choices, 0, exit + ' must keep the old target from opening');
          }
        """)

    def test_section_picker_enters_audit_without_opening_an_intake_batch(self):
        self.run_js("""
          const index = {space: 'home', editable: true, ready: true, sections: [white, red, unknown]};
          const deck = {id: 'casual/box', space: 'home', kind: 'casual', title: 'Built box', status: 'built',
            colors: ['U', 'R'], card_count: 60};
          history.replaceState = (_, __, hash) => { location.hash = hash; };
          const requested = [];
          api = async path => {
            requested.push(path);
            if (path === '/api/decks') return {decks: [deck, {...deck, id: 'user2/casual/box', space: 'user2'},
              {...deck, id: 'casual/idea', status: 'idea'}]};
            if (path === '/api/collection/storage-map') return index;
            if (path === '/api/collection/storage-map?section=white') return detail({scan:{available:true}, excluded_names:[]});
            throw new Error(path);
          };
          apiWrite = () => { throw new Error('An audit launch cannot write'); };
          location.hash = '#/audit';
          await showCardAudits(routeToken);
          const deckLink = targetLink('#/box-review?id=casual%2Fbox&scan=1');
          same(targetUrls(deckLink.closest('details')), [deckLink.getAttribute('href')]);
          assert(deckLink.textContent.includes(deck.title));
          const pips = deckLink.querySelector('.id-pips');
          assert.equal(pips.getAttribute('aria-label'), 'Colours: blue, red');
          const section = targetLink('#/collection?view=map&scan-section=white');
          same(targetUrls(section.closest('details')),
            ['#/collection?view=map&scan-section=white', '#/collection?view=map&scan-section=red']);
          assert(section.querySelector('.col-map-swatch'));
          assert.equal(section.dataset.colour, 'white');
          assert(section.textContent.includes('5 cards'));
          assert(main.querySelector('a[href="#/activity?kind=scans"]'));
          location.hash = section.getAttribute('href');
          let target = null;
          globalThis.startCardAudit = value => { target = value; };
          await showCollection(parseHash().params, routeToken); await flush();
          assert.equal(location.hash, '#/collection?view=map');
          assert.equal(target.mode, 'section'); assert.equal(target.space, 'home');
          assert.equal(target.title, 'Storage box · Row 1 · White creatures');
          assert.deepEqual(target.rows.map(row => row.key), rows.map(row => row.key));
        """)

    def test_deck_picker_works_when_storage_fails_and_unauthorized_viewer_gets_no_data(self):
        self.run_js("""
          as('user2', MAY.user2);
          location.hash = '#/audit';
          const deck = {id: 'user2/casual/test', space: 'user2', kind: 'casual', status: 'built', title:'My deck'};
          const calls = [];
          api = async path => {
            calls.push(path);
            if (path === '/api/decks') return {decks: [deck]};
            throw new Error('Storage unavailable');
          };
          await showCardAudits(routeToken);
          assert(calls.includes('/api/collection/storage-map?space=user2'));
          assert(button(main, 'Try again'));
          assert(targetLink('#/box-review?id=user2%2Fcasual%2Ftest&scan=1'));
          as('user1', {...MAY.user1, audit_spaces: []}); location.hash = '#/audit'; calls.length = 0;
          await showCardAudits(routeToken);
          assert.equal(calls.length,0); same(targetUrls(main), []);
          assert(main.textContent.includes('scanning access'));
        """)

    def test_deck_pips_distinguish_colourless_from_unknown_and_sections_share_location_headings(self):
        self.run_js("""
          const box = {id:'casual/colourless', title:'An entirely colourless deck with a long title',
            kind:'casual', status:'built', space:'home', card_count:60, colors:[]};
          const unread = {...box, id:'casual/unread', title:'Unread deck', colors:null};
          const upstairs = {...white, container:'Upstairs storage box', id:'upstairs-white'};
          api = async path => path === '/api/decks' ? {decks:[unread, box]} :
            {space:'home', can_audit:true, sections:[white, red, upstairs]};
          location.hash = '#/audit'; await showCardAudits(routeToken);
          const colourless = targetLink('#/box-review?id=casual%2Fcolourless&scan=1');
          assert(colourless.textContent.includes(box.title));
          assert.equal(colourless.querySelector('.id-pips').getAttribute('aria-label'), 'Colourless');
          assert(!targetLink('#/box-review?id=casual%2Funread&scan=1').querySelector('.id-pips'));
          const groups = main.querySelectorAll('.audit-target-group').filter(group => group.querySelector('h2'));
          same(groups.map(group => group.querySelector('h2').textContent), ['Storage box · Row 1', 'Upstairs storage box · Row 1']);
          for (const [group, section] of [[groups[0], white], [groups[1], upstairs]]) {
            const link = targetLink('#/collection?view=map&scan-section=' + section.id);
            assert(group.contains(link) && link.textContent.includes('White creatures'));
            assert(link.getAttribute('aria-label').includes(section.container + ' · Row 1 · White creatures'));
          }
          assert(groups[0].contains(targetLink('#/collection?view=map&scan-section=red')));
        """)

    def test_divider_matching_its_physical_row_stays_with_its_neighbours(self):
        self.run_js("""
          const sections = [
            {...black, id:'artifacts', place:'Artifacts', label:'Artifacts', colour:'artifact'},
            {...black, id:'blue', place:'Artifacts', label:'Blue spells', colour:'blue'},
            {...black, id:'tokens', place:null, label:'Token cards', colour:null},
            {...white, id:'first', container:'Binder', place:'Front', label:'Front', colour:null},
            {...white, id:'last', container:'Binder', place:'Back', label:'Back', colour:null},
          ];
          api = async path => path === '/api/decks' ? {decks:[]} : {space:'home', can_audit:true, sections};
          location.hash = '#/audit'; await showCardAudits(routeToken);
          const groups = main.querySelectorAll('.audit-target-group');
          same(groups.map(group => group.querySelector('h2').textContent),
            ['Storage box · Artifacts', 'Storage box', 'Binder']);
          same(groups.map(group => group.querySelectorAll('.audit-target-name').map(name => name.textContent)),
            [['Artifacts', 'Blue spells'], ['Token cards'], ['Front', 'Back']]);
        """)

    def test_targets_arriving_after_a_profile_switch_are_discarded(self):
        self.run_js("""
          location.hash = '#/audit';
          const waiting = new Map();
          api = path => new Promise(resolve => waiting.set(path, resolve));
          const pending = showCardAudits(routeToken);
          const original = main.querySelector('.audit-page');
          state.profile = PROFILES.find(p => p.id === 'user2'); state.may = MAY.user2;
          waiting.get('/api/decks')({decks:[{id:'casual/box', space:'home', kind:'casual', status:'built', title:'Home box'}]});
          waiting.get('/api/collection/storage-map')({space:'home', can_audit:true, sections:[{...white,
            audit:{mismatch_rows:1, expected:5, observed:4}}]});
          await pending;
          same(targetUrls(original), []);
          assert(!original.textContent.includes(white.label) && !original.textContent.includes('Home box'));
        """)

    def test_second_home_account_sees_both_targets_and_no_import_undo(self):
        self.run_js("""
          as('user1', MAY.user1); location.hash = '#/audit';
          const deck = {id: 'casual/box', space:'home', kind:'casual', status:'built', title:'Home box'};
          api = async path => {
            if (path === '/api/decks') return {decks:[deck, {...deck, id:'user2/casual/other', space:'user2'}]};
            if (path === '/api/collection/storage-map') return {space:'home', editable:false, can_audit:true, sections:[white]};
            throw Error(path);
          };
          await showCardAudits(routeToken);
          assert(!canEditSpace('home') && !canPackCollection('home'));
          assert(canAuditCollection('home') && !canAuditCollection('user2'));
          same(targetUrls(main), ['#/box-review?id=casual%2Fbox&scan=1', '#/collection?view=map&scan-section=white']);
          assert(!main.querySelector('.scan-intake'));
          assert(!main.querySelector('a[href="#/activity?kind=scans"]'));
          const link = targetLink('#/box-review?id=casual%2Fbox&scan=1');
          const choices = link.closest('.audit-choices');
          assert(!choices.fire('click', {target:link}).defaultPrevented);
          state.profile = PROFILES.find(p => p.id === 'user2'); state.may = MAY.user2;
          assert(choices.fire('click', {target:link}).defaultPrevented);
        """)

    def test_slow_pickers_announce_the_number_of_links_or_an_empty_result_after_retry(self):
        self.run_js("""
          location.hash = '#/audit';
          const reads = new Map();
          api = path => new Promise((resolve, reject) => reads.set(path, {resolve, reject}));
          const pending = showCardAudits(routeToken);
          const [decks, storage] = main.querySelectorAll('details');
          decks.open = storage.open = true;
          const [deckStatus, storageStatus] = main.querySelectorAll('.sr-only[role="status"]');
          same([deckStatus.textContent, storageStatus.textContent], ['', '']);
          assert(decks.contains(deckStatus) && storage.contains(storageStatus));
          reads.get('/api/collection/storage-map').resolve({space:'home', can_audit:true, sections:[white, red, unknown]});
          await flush();
          assert.equal(storageStatus.textContent, '2 storage sections available to audit.');
          assert.equal(deckStatus.textContent, '');
          reads.get('/api/decks').reject(Error('Unavailable')); await pending;
          button(decks, 'Try again').click();
          assert(decks.textContent.includes('Loading deck box choices'));
          reads.get('/api/decks').resolve({decks:[]}); await flush();
          assert.equal(deckStatus.textContent, 'No built deck boxes are available to audit.');
          assert(!deckStatus.classList.contains('sr-only'));
          assert.equal(decks.textContent.split(deckStatus.textContent).length, 2);
          assert.equal(storageStatus.textContent, '2 storage sections available to audit.');
          assert(deckStatus.isConnected && storageStatus.isConnected);
        """)

    def test_saved_differences_retry_is_visible_without_opening_a_picker(self):
        self.run_js("""
          as('user1', MAY.user1); location.hash = '#/audit';
          let deckReads = 0, storageReads = 0, release;
          api = async path => {
            if (path === '/api/decks') { deckReads++; return {decks:[]}; }
            assert.equal(path, '/api/collection/storage-map');
            if (++storageReads === 1) throw Error('Storage unavailable');
            return new Promise(resolve => { release = resolve; });
          };
          await showCardAudits(routeToken);
          const failure = main.querySelector('[role="alert"]');
          assert(failure && !failure.closest('details'));
          assert(failure.textContent.includes("Couldn't load storage sections and saved differences"));
          button(failure, 'Try again').click();
          assert(!failure.isConnected);
          assert(main.textContent.includes('Loading storage sections and saved differences'));
          release({space:'home', can_audit:true, sections:[{...white, audit:{mismatch_rows:1, expected:5, observed:4}}]});
          await flush();
          assert.equal(deckReads, 1); assert.equal(storageReads, 2);
          const saved = main.querySelector('a[href="#/collection?view=map&review-section=white"]');
          assert(saved && !saved.closest('details') && saved.textContent.includes(white.label));
          const completion = main.querySelectorAll('.sr-only[role="status"]').find(node => !node.closest('details'));
          assert.equal(completion.textContent, '1 storage section available to audit.');
          const link = targetLink('#/collection?view=map&scan-section=white');
          assert(link.closest('details') && link.textContent.includes('Saved differences'));
          const picker = link.closest('details');
          picker.open = true; picker.fire('toggle');
          assert(!completion.isConnected);
          assert(!main.querySelector('[role="alert"]'));
        """)

    def test_scan_tab_opens_one_new_batch_only_for_the_requested_own_editable_space(self):
        self.run_js("""
          const opened = [];
          history.replaceState = (_, __, hash) => { location.hash = hash; };
          globalThis.openScanCamera = options => {
            if (options.cv) opened.push([options.space, options.initialMode, options.cv.space, options.current()]);
          };
          api = async path => path === '/api/decks' ? {decks:[]} :
            {space:'user2', editable:true, ready:true, rows:[], sections:[]};
          as('user2', MAY.user2);
          location.hash = '#/audit';
          await showCardAudits(routeToken);
          const link = main.querySelector('.scan-intake');
          assert.equal(link.getAttribute('href'), '#/collection?open=scan&space=user2');
          location.hash = link.getAttribute('href');
          await showCollection(parseHash().params, routeToken); flushTimers();
          same(opened, [['user2', 'add', 'user2', true]]);
          assert.equal(location.hash, '#/collection?space=user2');
          await showCollection(parseHash().params, routeToken); flushTimers();
          assert.equal(opened.length, 1);
          as('user2', {...MAY.user2, audit_spaces:[]});
          await showCardAudits(routeToken);
          assert(main.querySelector('.scan-intake')); same(targetUrls(main), []);
          for (const [id, may, hash] of [
            ['user1', MAY.user1, '#/collection?open=scan'],
            ['user2', MAY.user2, '#/collection?open=scan&space=home'],
            ['user2', MAY.user2, '#/collection?open=scan&space=unknown'],
          ]) {
            as(id, may); location.hash = hash; await showCollection(parseHash().params, routeToken); flushTimers();
            assert.equal(opened.length, 1); assert(main.textContent.includes('editing access'));
          }
          as('user2', MAY.user2);
          api = async () => ({space:'user2', editable:false, ready:true, rows:[]});
          location.hash = '#/collection?open=scan&space=user2';
          await showCollection(parseHash().params, routeToken); flushTimers();
          assert.equal(opened.length, 1, 'A read-only collection answer cannot open the scanner');
          let finish;
          api = () => new Promise(resolve => {finish = resolve;});
          location.hash = '#/collection?open=scan&space=user2';
          const loading = showCollection(parseHash().params, routeToken);
          as('user1', MAY.user1);
          finish({space:'user2', editable:true, cards:[]}); await loading; flushTimers();
          assert.equal(opened.length, 1);
          assert(!main.querySelector('.collection-page'), 'Discard the previous collector’s result after a switch');
        """)

    def test_saved_differences_open_the_fresh_section_review_without_starting_a_scan(self):
        self.run_js("""
          const audit = {expected:5, observed:4, missing:1, mismatch_rows:1, extra:0,
            audited_at:'2026-11-22T00:00:00Z', current:true};
          const mismatch = {...white, audit};
          const matched = {...red, audit:{...audit, expected:2, observed:2, missing:0, mismatch_rows:0}};
          const index = {space:'home', editable:true, ready:true, sections:[mismatch, matched, black]};
          const calls = [], writes = [];
          let scans = 0;
          globalThis.startCardAudit = () => { scans++; };
          apiWrite = async (path, body) => { writes.push([path, body]); };
          api = async path => {
            calls.push(path);
            if (path === '/api/decks') return {decks:[]};
            if (path === '/api/collection/storage-map') return index;
            if (path === '/api/collection/storage-map?section=white') {
              const differences = [{...rows[0], expected:3, observed:2}];
              return detail({section:{...white, audit:{...audit, differences}}, scan:{available:true}, excluded_names:[]});
            }
            throw Error(path);
          };
          history.replaceState = (_, __, hash) => { location.hash = hash; };
          location.hash = '#/audit';
          await showCardAudits(routeToken);
          const headings = [...main.querySelectorAll('h2'), ...main.querySelectorAll('h3')];
          assert(headings.some(heading => heading.textContent === 'Saved differences'));
          const reviews = main.querySelectorAll('a').filter(link => link.getAttribute('href').includes('review-section='));
          same(reviews.map(link => link.getAttribute('href')), ['#/collection?view=map&review-section=white']);
          assert(reviews[0].textContent.includes(white.label));
          location.hash = reviews[0].getAttribute('href');
          await showCollection(parseHash().params, routeToken); await flush();
          assert.equal(location.hash,'#/collection?view=map');
          assert.equal(calls.filter(path => path.includes('section=white')).length,1);
          const reviewed = openDialog().querySelector('.col-map-history');
          assert(reviewed.textContent.includes('Alpha') && reviewed.textContent.includes('FDN 1'));
          assert(button(reviewed,'Review collection copies'));
          assert.equal(scans,0); same(writes,[]);
        """)

    def test_foreign_or_read_only_section_links_do_not_open_saved_audits(self):
        self.run_js("""
          const index = space => ({space, editable:true, ready:true,
            sections:[{...white, audit:{mismatch_rows:1, expected:5, observed:4}}]});
          let detailReads = 0;
          api = async path => {
            if (path === '/api/decks') return {decks:[]};
            if (path.includes('section=')) { detailReads++; return detail(); }
            if (path === '/api/collection/storage-map?space=user2') return index('user2');
            return index('home');
          };
          history.replaceState = (_, __, hash) => { location.hash = hash; };
          for (const [person, may, explicit] of [
            ['user1', {...MAY.user1, audit_spaces:[]}, ''], ['user2', MAY.user2, '&space=home'], ['matt', MAY.admin, '&space=unknown'],
          ]) {
            as(person, may);
            location.hash = '#/collection?view=map&review-section=white'+explicit;
            await showCollection(parseHash().params,routeToken); await flush();
            assert(!document.querySelector('dialog[open]'),person);
          }
          assert.equal(detailReads,0);
          as('matt', MAY.admin); location.hash = '#/audit';
          api = async path => path === '/api/decks' ? {decks:[]} : index('user2');
          await showCardAudits(routeToken);
          assert(!main.querySelectorAll('a').some(link => link.getAttribute('href').includes('review-section=')));
          assert(!main.textContent.includes(white.label));
        """)

    def test_hub_shows_concise_saved_diff_counts_and_folds_empty_sections(self):
        self.run_js("""
          const stale = {...red, audit:{current:false, needs_review:true, missing:2, extra:1, expected:2, observed:1, mismatch_rows:2}};
          const currentDiff = {...white, audit:{current:true, needs_review:true, missing:2, extra:1, expected:5, observed:4, mismatch_rows:2}};
          const index = {space:'home', can_audit:true, ready:true, sections:[currentDiff, stale, empty]};
          api = async path => path === '/api/decks' ? {decks:[]} : index;
          location.hash = '#/audit';
          await showCardAudits(routeToken);
          const savedBox = main.querySelector('.audit-saved');
          assert(savedBox.textContent.includes('2 missing · 1 extra'));
          assert(savedBox.textContent.includes('Changed since audit'));
          const storagePicker = main.querySelectorAll('.scan-task').filter(node => node.tag === 'details')[1];
          const emptyFold = storagePicker.querySelector('.audit-empty-sections');
          assert(emptyFold && emptyFold.tag === 'details' && !emptyFold.open);
          assert(emptyFold.querySelector('summary').textContent.includes('Empty sections (1)'));
          assert(emptyFold.contains(targetLink('#/collection?view=map&scan-section=green')));
          assert(!emptyFold.contains(targetLink('#/collection?view=map&scan-section=white')));
        """)

    def test_fine_pointer_desktop_opens_scan_tools_instead_of_auto_launching_camera(self):
        self.run_js("""
          as('matt', MAY.admin);
          location.hash = '#/audit';
          window.matchMedia('(hover: hover) and (pointer: fine)').matches = true;
          window.matchMedia('(any-pointer: coarse)').matches = false;
          api = async path => path === '/api/decks' ? {decks:[]} : {space:'home', can_audit:true, sections:[]};
          const before = launches.length;
          await showCardAudits(routeToken);
          assert.equal(launches.length, before, 'Desktop without touch lands on Scan tools');
          assert(button(main, 'Open camera'));
          button(main, 'Open camera').click();
          assert.equal(launches.length, before + 1);
        """)

    def test_scan_tools_stylesheet_parity_and_spacing(self):
        css = (WEB / "collection-storage-map.css").read_text(encoding="utf-8")
        self.assertIn(".audit-secondary { margin-top: var(--s-2); }", css)
        self.assertIn("box-shadow: var(--shadow-1);", css)
        self.assertIn("mask-image: var(--icon-chevron-right);", css)
        self.assertNotIn("rotate(-45deg)", css)
        self.assertIn(".audit-target-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }", css)
        self.assertIn(".audit-target-link:hover .audit-target-name { text-decoration: underline; }", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
