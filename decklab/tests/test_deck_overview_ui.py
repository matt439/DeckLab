"""Saved simulation evidence in deck Analysis, including stale responses and deep links."""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, WEB, RUNNER

@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckAnalysisEvidenceUiTests(unittest.TestCase):
    def run_js(self, code):
        done = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), PAGE + code, True]),
                              capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_opening_deck_quality_defers_simulation_reads_until_opening_deck_tests(self):
        self.run_js(r"""
          const reads = [], writes = [];
          api = async path => {
            reads.push(path);
            return path === '/api/decks' ? {decks: []} : {tests: []};
          };
          apiWrite = async path => { writes.push(path); return {}; };
          const evidenceReads = () => reads.filter(path => /^\/api\/(?:field|gauntlet|variants)(?:[/?]|$)/.test(path));
          open('#/deck?id=casual%2Ftest&v=target');
          same(evidenceReads(), []);
          tab('analysis').click();
          same(evidenceReads(), []);
          const details = panel('analysis').querySelector('.deck-tests');
          details.open = true;
          details.fire('toggle');
          assert.equal(evidenceReads().filter(path => path.startsWith('/api/gauntlet?')).length, 1);
          assert(!evidenceReads().some(path => path.startsWith('/api/variants?')));
          assert(!reads.some(path => /^\/api\/(?:forge\/pods|crosscheck|deck\?)/.test(path)));
          same(writes, []);
          reads.length = 0;
          open('#/deck?id=casual%2Ftest&v=target&tab=analysis&part=tests');
          const variants = evidenceReads().filter(path => path.startsWith('/api/variants?'));
          assert.equal(variants.length, 1);
          const requested = new URLSearchParams(variants[0].split('?')[1]);
          assert.equal(requested.get('id'), 'casual/test');
          assert.equal(requested.get('version'), 'target');
          assert(evidenceReads().filter(path => path.startsWith('/api/gauntlet?')).length <= 1);
          assert(!evidenceReads().some(path => path.startsWith('/api/gauntlet/summary?')));
          same(writes, []);
        """)

    def test_member_deck_can_reach_all_tests(self):
        self.run_js("""
          api = async () => ({tests: []});
          const page = makePage(); page.summary.id = 'user2/casual/test';
          const tests = variantTestsSection(page); main.append(tests);
          assert.equal(tests.getAttribute('id'), 'sec-tests');
          await Promise.resolve();
          assert(tests.textContent.includes('No tests of changes yet'));
          page.summary.read_only = true; assert.equal(variantTestsSection(page), null);
        """)

    def test_manually_opened_tests_stay_in_the_deck_address(self):
        self.run_js(r"""
          api = async () => ({tests: []});
          open('#/deck?id=casual%2Ftest&tab=analysis');
          const visiblePart = () => parseHash().params.get('part');
          const toggle = (details, value) => { details.open = value; details.fire('toggle'); };
          const tests = panel('analysis').querySelector('.deck-tests');
          assert.equal(visiblePart(), null);
          toggle(tests, true);
          assert.equal(visiblePart(), 'gauntlet');
          const changes = tests.querySelectorAll('summary').find(node => node.textContent === 'Saved change tests').parentNode;
          toggle(changes, true);
          assert.equal(visiblePart(), 'tests');
          toggle(changes, false);
          assert.equal(visiblePart(), 'gauntlet');
          toggle(tests, false);
          assert.equal(visiblePart(), null);
        """)

    def test_a_late_history_read_stays_with_its_original_viewer(self):
        self.run_js(r"""
          let answer;
          api = () => new Promise(resolve => { answer = resolve; });
          const section = variantTestsSection(makePage());
          main.append(section);
          state.profile = {id: 'user2'};
          answer({tests: [{test: 'a'.repeat(64), running: true, changes: {remove: [[1, 'Elf']]}}]});
          await Promise.resolve();
          assert.equal(section.querySelector('.vt-test-list'), null);
        """)

    def test_incoming_all_tests_link_jumps_only_while_its_deck_remains(self):
        self.run_js("""
          api = async path => path === '/api/decks' ? {decks: []} : {tests: []};
          const jumped = []; jumpTo = (id) => jumped.push(id);
          const address = '#/deck?id=casual%2Ftest&v=target&tab=analysis&part=tests';
          open(address); flushTimers();
          same(jumped, ['sec-tests']);
          open(address); routeToken++; flushTimers();
          same(jumped, ['sec-tests']);
          open(address); clear(main); flushTimers();
          same(jumped, ['sec-tests']);
        """)

    def test_former_field_and_group_links_reach_saved_duels_without_reading_the_field(self):
        self.run_js("""
          const reads = [];
          api = async url => {
            reads.push(url);
            return url.startsWith('/api/deck?') ? {...makePage(), matchups: {results: [], running: []}} : {tests: []};
          };
          for (const part of ['field','group']) {
            open('#/deck?id=casual%2Ftest&v=target&part='+part);
            assert.equal(parseHash().params.get('part'), 'matchups');
            assert(main.querySelector('#sec-matchups'));
            assert(!main.querySelector('#sec-field'));assert(!main.querySelector('#sec-group'));
          }
          assert(!reads.some(url => url.startsWith('/api/field')));
        """)

    def test_saved_duels_need_only_the_selected_deck(self):
        self.run_js("""
          clear(main); state.library = null;
          const reads = []; api = async url => { reads.push(url); return {results: []}; };
          const data = {...makePage(), matchups: {results: [], running: []}};
          main.append(deckMatchupsPart(data));
          assert(main.querySelector('#sec-matchups').textContent.includes('No matchups played'));
          assert(!reads.includes('/api/decks'));
        """)

    def test_revoked_deck_read_clears_its_evidence_on_initial_or_later_fetch(self):
        self.run_js("""
          let withdrawn = 0, onLost;
          route = () => { clear(main); withdrawn++; };
          watchMatchupUpdates = opts => { onLost = opts.onLost; };
          api = async () => { throw new ApiError(404, 'Missing'); };
          main.append(deckMatchupsPart(makePage()));
          for (let i = 0; i < 8; i++) await Promise.resolve();
          assert.equal(withdrawn, 1); assert(!main.querySelector('#sec-matchups'));
          const page = {...makePage(), matchups: {results: [], running: []}};
          main.append(deckMatchupsPart(page)); onLost(new ApiError(503, 'Offline'));
          assert(main.querySelector('#sec-matchups')); onLost(new ApiError(403, 'Private'));
          assert.equal(withdrawn, 2); assert(!main.querySelector('#sec-matchups'));
        """)
