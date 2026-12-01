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

    def test_late_field_growth_keeps_the_jump_until_the_reader_scrolls(self):
        self.run_js("""
          let release, fieldContext;
          api = (url) => url.startsWith('/api/field?') ? new Promise((resolve) => release = resolve)
            : Promise.resolve(url === '/api/decks' ? {decks: []} : url.startsWith('/api/deck?')
              ? {...makePage(), matchups: null} : {tests: []});
          const actualDraw = fvDraw;
          fvDraw = (ctx, answer) => { fieldContext = ctx; actualDraw(ctx, answer);
            target.box.top += 300; target.box.bottom += 300; };
          const settle = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };
          open('#/deck?id=casual%2Ftest&v=target&tab=analysis&part=matchups'); await settle();
          const target = main.querySelector('#sec-tests'); target.box = {top: 200, bottom: 400, left: 0, right: 800};
          const scrolls = []; window.scrollBy = (x, y) => scrolls.push(y);
          jumpTo('sec-tests'); release({format: 'casual', opponents: []}); await settle();
          assert(scrolls.includes(300), 'late content keeps the destination at its prior screen line');
          window.fire('wheel'); const before = scrolls.length;
          const refreshing = fvRefresh(fieldContext); release({format: 'casual', opponents: []}); await refreshing;
          assert.equal(scrolls.length, before, 'manual scrolling releases the jump anchor');
        """)

    def test_late_opponent_library_keeps_the_tests_jump_in_place(self):
        self.run_js("""
          clear(main); state.library = null;
          let release, target = null;
          api = (url) => url === '/api/decks' ? new Promise((resolve) => release = resolve)
            : Promise.resolve({tests: []});
          const actualDraw = drawDeckMatchups;
          drawDeckMatchups = (host, data, matchups) => {
            actualDraw(host, data, matchups);
            if (target && state.library) { target.box.top += 240; target.box.bottom += 240; }
          };
          const data = {...makePage(), matchups: {results: [], running: []}};
          main.append(deckMatchupsPart(data), variantTestsSection(data));
          target = main.querySelector('#sec-tests');
          target.box = {top: 200, bottom: 400, left: 0, right: 800};
          const scrolls = []; window.scrollBy = (x, y) => scrolls.push(y);
          jumpTo('sec-tests');
          release({decks: [data.summary, {id: 'casual/other', title: 'Other', kind: 'casual'}]});
          for (let i = 0; i < 8; i++) await Promise.resolve();
          assert(main.querySelector('#sec-matchups').textContent.includes('Not played yet against: Other.'));
          assert(scrolls.includes(240), 'late opponent names keep the tests heading at its prior screen line');
          assert.equal(document.activeElement, target);
        """)
