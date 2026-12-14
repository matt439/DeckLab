"""Opening and mana analysis runs only for an explicitly opened list, with or without inventory access."""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

SETUP = PAGE + r'''
  state.profile = {id: 'matt', space: 'home'};
  location.hash = '#/deck?id=casual/test&tab=analysis';
  const data = makePage(), result = {kind: 'commander', turns: 4};
  const metrics={commanders:[{name:'Leader A',average_turn:2.5,never:.2,by_turn:[{turn:1,chance:0},{turn:4,chance:.8}]},
    {name:'Leader B',average_turn:3,never:.4,by_turn:[{turn:1,chance:0},{turn:4,chance:.6}]}],
    castability:[{name:'Bolt',blocked_share:.5,blocked_turns:10,enough_mana_turns:20,games_waited:5,average_wait:2}]};
  const openModel = node => { node.open = true; node.fire('toggle'); };
  keepPlace = change => change();
  const flush=async()=>{for(let i=0;i<30;i++)await null;};
'''


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PracticeInsightUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_headline_panels_keep_opening_hands_screw_flood_and_commander_timing_without_secondary_tables(self):
        self.run_js(r'''
          const turns = [1, 2, 3, 4, 5].map(turn => ({turn, chance: 0.9, average: turn + 0.2}));
          const run = {
            mulligans: {rate: 0.2, free_rate: 0.1, kept: [{cards: 7, share: 0.8}, {cards: 6, share: 0.2}]},
            land_drops: {on_time: turns, mana: turns},
            stuck: {games: 0.15, turns: [2, 3, 4], missed_drops: 0.8, missed_turns: 6},
            flood: {turns: 0.1, games: 0.2, from_turn: 4, to_turn: 8, game_turns: 3},
            colours: {by_turn: [{colour: 'G', name: 'green', chances: [0.8, 0.9]}], screw_turns: 0.05},
            commanders: metrics.commanders,
          };
          const panels = setupPanels(result, run);
          assert.equal(panels.length, 4);
          const allText = panels.map(p => p.textContent).join('\n');
          assert(allText.includes('Keepable 7-card hands') && allText.includes('80.0%'));
          assert(allText.includes('Mana screw and flood') && allText.includes('15.0%') && allText.includes('5.0%'));
          assert(allText.includes('Land drops on time'));
          const timing = practiceCommanderPanel(result, metrics);
          assert(timing.textContent.includes('Leader A') && timing.textContent.includes('Leader B'));
          assert(timing.textContent.includes('earliest affordable') && timing.textContent.includes('among games with a cast'));
          assert(timing.textContent.includes('20.0%') && timing.textContent.includes('40.0%'));
          for (const panel of panels) assert.equal(panel.querySelector('table'), null);
        ''')

    def test_exact_opening_land_odds_count_only_the_library_before_mulligans(self):
        self.run_js(r"""
          const odds = (deck, lands, extra = {}) => openingLandOdds({
            counts: {deck, commander: 1, sideboard: 15},
            lands: {lands, mdfc: {tapped: 1, untapped: 0}}, ...extra
          }, data);
          // Drawing seven of eight leaves exactly one card out. With two total lands
          // the opening seven has two lands precisely when one of six spells is left out.
          assert(odds(8, 1).textContent.includes('75.0% chance of 2–4 lands'));
          assert(odds(8, 1).textContent.includes('Includes 1 spell // land card'));
          assert(odds(7, 3).textContent.includes('100.0%'));
          assert(odds(7, 4).textContent.startsWith('0.0%'));
          assert.equal(odds(6, 2), null);
          assert(odds(60, 23, {unresolved: [{section: 'Deck'}]}).textContent.includes('unavailable'));
          assert(odds(60, 23, {unresolved: [{section: 'Sideboard'}]}).textContent.includes('%'));
          data.summary.id = BOX_PREFIX + 'elves';
          assert.equal(odds(20, 7), null);
        """)

    def test_model_is_lazy_and_cached_read_is_independent_of_collection_access(self):
        self.run_js(r'''
          for (const owns of [true, false]) {
            const page = makePage();
            if (!owns) delete page.owned;
            page.practice = {status: 'done', result: {games: 20}};
            let draws = 0;
            drawPractice = (body, value) => { draws++; body.textContent = value.games + ' games'; };
            api = () => { throw Error('A saved opening result never needs another request'); };
            clear(main).append(statsSection(page, {opening: practiceSection(page)}));
            const fold = main.querySelector('#sec-practice');
            assert(!fold.open);
            assert.equal(draws, 0);
            openModel(fold);
            assert.equal(draws, 1);
            assert(fold.textContent.includes('20 games'));
            fold.open = false; fold.fire('toggle'); openModel(fold);
            assert.equal(draws, 1);
          }
        ''')

    def test_short_list_opens_the_editor_only_for_an_editable_deck(self):
        self.run_js(r'''
          const reply = {status: 'error', error: 'The simulation needs at least 8 cards.', retryable: false};
          for (const loadedWithDeck of [true, false]) {
            for (const editable of [true, false]) {
              const page = makePage();
              state.may = {deck_spaces: editable ? ['home'] : ['user2']};
              page.practice = loadedWithDeck ? reply : null;
              api = async () => reply;
              const fold = practiceSection(page); clear(main).append(fold);
              openModel(fold); await flush();
              assert(fold.textContent.includes('at least 8 cards'));
              assert(!buttonText(fold, 'Try again'));
              const edit = fold.querySelector('a');
              if (editable) {
                assert.equal(edit.textContent, 'Edit cards');
                assert.equal(edit.getAttribute('href'), editHref(page.summary.id, page.version));
              } else assert.equal(edit, null);
            }
          }
        ''')

    def test_new_model_uses_current_list_and_background_polls_only_after_request(self):
        self.run_js(r'''
          const calls = [];
          data.version = 'owned';
          delete data.owned;
          location.hash = '#/deck?id=casual/test&v=owned&tab=analysis';
          api = async (url, options) => {
            calls.push([url, options.poll]);
            return calls.length === 1 ? {status: 'running', progress: {done: 1, total: 2}}
              : {status: 'done', result: {games: 5}};
          };
          sleep = async () => {}; drawPractice = (body, r) => { body.textContent = r.games + ' games'; };
          const fold = practiceSection(data); main.append(fold);
          assert.equal(calls.length, 0);
          openModel(fold); await flush();
          const url = '/api/goldfish?id=casual%2Ftest&version=owned';
          same(calls, [[url, false], [url, true]]);
          assert(fold.textContent.includes('5 games'));
        ''')

    def test_late_output_and_retry_belong_to_original_deck_version_and_viewer(self):
        self.run_js(r'''
          for (const change of ['viewer', 'version', 'id', 'route']) {
            state.profile = {id: 'matt', space: 'home'};
            location.hash = '#/deck?id=casual/test&tab=analysis';
            const fold = practiceSection(data); clear(main).append(fold);
            let resolve, calls = 0;
            api = () => { calls++; return new Promise(done => resolve = done); };
            openModel(fold); assert.equal(calls, 1);
            resolve({status: 'error', error: 'Please retry'}); await flush();
            const retry = buttonText(fold, 'Try again');
            retry.click(); assert.equal(calls, 2);
            if (change === 'viewer') state.profile = {id: 'user2', space: 'user2'};
            if (change === 'version') location.hash += '&v=owned';
            if (change === 'id') location.hash = '#/deck?id=casual/another';
            if (change === 'route') routeToken++;
            resolve({status: 'error', error: 'Previous list failure'}); await flush();
            assert(!fold.textContent.includes('Previous list failure'));
          }
        ''')
