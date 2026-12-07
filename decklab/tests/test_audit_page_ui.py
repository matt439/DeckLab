"""The Scan tab routes own-space checks and collection intake to their respective reviews."""
import json
import subprocess
import unittest

from decklab.tests.test_collection_storage_map_ui import FIXTURE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class AuditPageTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_section_picker_enters_audit_without_opening_an_intake_batch(self):
        self.run_js("""
          const index = {space: 'home', editable: true, ready: true, sections: [white, red, unknown]};
          const deck = {id: 'casual/box', space: 'home', kind: 'casual', title: 'Built box', status: 'built'};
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
          const deckSelect = main.querySelector('select[aria-label="Deck box"]');
          same(deckSelect.querySelectorAll('option').map(o => o.getAttribute('value')), ['', 'casual/box']);
          const storage = main.querySelector('select[aria-label="Storage section"]');
          same(storage.querySelectorAll('option').map(o => o.getAttribute('value')), ['', 'white', 'red']);
          assert(button(main, 'Scan section').disabled);
          assert(main.querySelector('a[href="#/activity?kind=scans"]'));
          storage.value = 'white'; storage.fire('change'); button(main, 'Scan section').click();
          assert.equal(location.hash, '#/collection?view=map&scan-section=white');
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
          button(main, 'Scan deck').click();
          assert.equal(location.hash, '#/box-review?id=user2%2Fcasual%2Ftest&scan=1');
          as('user1', {...MAY.user1, audit_spaces: []}); location.hash = '#/audit'; calls.length = 0;
          await showCardAudits(routeToken);
          assert.equal(calls.length,0); assert(!main.querySelector('select'));
          assert(main.textContent.includes('scanning access'));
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
          assert.equal(main.querySelector('select[aria-label="Deck box"]').value, 'casual/box');
          assert.equal(main.querySelector('select[aria-label="Storage section"]').value, 'white');
          assert(!main.querySelector('.scan-intake'));
          assert(!main.querySelector('a[href="#/activity?kind=scans"]'));
          button(main, 'Scan section').click();
          assert.equal(location.hash, '#/collection?view=map&scan-section=white');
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
          assert.equal(main.querySelector('select[aria-label="Storage section"]').value, 'white');
          assert(!main.querySelector('[role="alert"]'));
        """)

    def test_scan_tab_opens_one_new_batch_only_for_the_requested_own_editable_space(self):
        self.run_js("""
          const opened = [];
          history.replaceState = (_, __, hash) => { location.hash = hash; };
          globalThis.openCardScan = (cv, audit, pending) => opened.push([cv.space, audit, pending]);
          api = async path => path === '/api/decks' ? {decks:[]} :
            {space:'user2', editable:true, ready:true, rows:[], sections:[]};
          as('user2', MAY.user2);
          location.hash = '#/audit';
          await showCardAudits(routeToken);
          const link = main.querySelector('.scan-intake');
          assert.equal(link.getAttribute('href'), '#/collection?open=scan&space=user2');
          location.hash = link.getAttribute('href');
          await showCollection(parseHash().params, routeToken); flushTimers();
          same(opened, [['user2', null, []]]);
          assert.equal(location.hash, '#/collection?space=user2');
          await showCollection(parseHash().params, routeToken); flushTimers();
          assert.equal(opened.length, 1);
          as('user2', {...MAY.user2, audit_spaces:[]});
          await showCardAudits(routeToken);
          assert(main.querySelector('.scan-intake')); assert(!main.querySelector('select'));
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
