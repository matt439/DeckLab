"""The "Commanders we could build" ranking (E9-S28, commander-candidates.js), over the real scripts
with fixture answers."""
import json
import subprocess
import unittest

from decklab.tests.test_accounts_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

FIXTURE = SETUP + """
  const cat = (category, label, target, count, inCoverage, extra = {}) => ({category, label, target, about: false, count,
    short: inCoverage && count < target, in_coverage: inCoverage, measure: '', ...extra});
  const lead = (name, colours, covered, short, extra = {}) => ({name, colours, covered, of: 40, share: covered / 40, free: 1,
    cards: 12, lands: 3, partner: [], card: null, short,
    categories: [cat('lands', 'Lands', 38, 3, false), cat('ramp', 'Ramp', 10, 10, true), cat('card advantage', 'Card advantage', 12, 8, true),
      cat('targeted disruption', 'Targeted disruption', 12, 9, true), cat('mass disruption', 'Mass disruption', 6, 3, true),
      cat('plan', 'Plan cards', 30, null, false, {about: true})], ...extra});
  const RANKED = {space: 'home', total: 3, tags_available: true,
    source: {id: 'command-zone-658', title: 'Commander Deckbuilding Template', url: 'https://example.com/658', episode_date: '2025-02-18', checked: '2026-10-31'},
    candidates: [lead('Ghalta, Primal Hunger', ['G'], 30, ['Card advantage', 'Targeted disruption', 'Mass disruption']),
      lead('Kraum, Ludevic\\'s Opus', ['U', 'R'], 20, ['Ramp'], {partner: ['partner']})]};
  const pic = (name) => ({name, mana_cost: '{G}', type_line: 'Creature', cmc: 1, color_identity: ['G'], img_small: null});
  const row = (name, free = 1) => ({name, free, card: pic(name)});
  const CARDS = {space: 'home', name: "Kraum, Ludevic's Opus", colours: ['U', 'R'], source: RANKED.source,
    categories: [{category: 'lands', label: 'Lands', target: 38, count: 1, short: false, in_coverage: false, cards: [row('Shivan Reef')], more: 0},
      {category: 'ramp', label: 'Ramp', target: 10, count: 12, short: false, in_coverage: true, cards: [row('Sol Ring', 2)], more: 11},
      {category: 'mass disruption', label: 'Mass disruption', target: 6, count: 0, short: true, in_coverage: true, cards: [], more: 0}],
    others: {cards: [row('Grizzly Bears')], more: 0, count: 1}};
  const make = (data = {}) => { as('matt', MAY.admin); location.hash = '#/collection';
    return drawCollectionRows({space: 'home', sha256: 's1', rows: [], editable: true, ...data}, 'home'); };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class CommanderCandidatesUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_ranking_and_one_candidate(self):
        self.run_js("""
          const cv = make();
          const asked = [];
          api = async (path) => { asked.push(path); return path.startsWith('/api/commanders/candidate?') ? CARDS : RANKED; };
          const ctx = openCommanderCandidates(cv); await flush();
          same(asked, ['/api/commanders/candidates?']);
          const list = ctx.area.textContent;
          assert(list.includes('Ghalta, Primal Hunger') && list.includes('75% of the role targets · 30 of 40'), list);
          assert(list.includes('Short of card advantage, targeted disruption, mass disruption'), list);
          assert(list.indexOf('Ghalta') < list.indexOf('Kraum'));
          assert(list.includes('has partner') && list.includes('The best 2 of 3.'), list);
          assert(list.includes('Commander Deckbuilding Template') && list.includes('figures checked 2026-10-31'), list);
          // Opening one: each category against its target.
          ctx.area.querySelectorAll('.pcov-pick')[1].click(); await flush();
          assert.equal(ctx.sheet.heading.textContent, "Kraum, Ludevic's Opus");
          assert.equal(ctx.area.querySelector('.ccand-card-options').getAttribute('open'), null);
          same(asked, ['/api/commanders/candidates?']);
          const roles = ctx.area.querySelector('.ccand-card-options');
          roles.open = true; roles.fire('toggle'); await flush();
          const words = ctx.area.textContent;
          assert(words.includes('Targeted disruption') && words.includes('Not counted') && words.includes('Basics fill the rest'), words);
          assert(words.includes('its pairs with free cards are rows of their own'), words);
          assert(ctx.area.querySelectorAll('.ccand-short').length === 3);
          // Its free cards by name, asked once it's opened.
          same(asked, ['/api/commanders/candidates?', '/api/commanders/candidate?name=Kraum%2C+Ludevic%27s+Opus']);
          assert(words.includes('Available cards by role') && words.includes('Sol Ring') && words.includes('2 free now'), words);
          assert(words.includes('12 of 10') && words.includes('11 more cards not listed.'), words);
          assert(words.includes('0 of 6, 6 short') && words.includes('No cards listed for this group.'), words);
          assert(words.includes('Shivan Reef') && words.includes('Basics fill the rest'), words);
          assert(words.includes('Other covered cards') && words.includes('Grizzly Bears'), words);
          roles.open = false; roles.fire('toggle');
          roles.open = true; roles.fire('toggle'); await flush();
          assert.equal(asked.length, 2, 'Reopening the same role list should use the answer already displayed');
          // New deck from it: the new-deck editor with it as the commander.
          const link = ctx.area.querySelector('.ccand-actions').querySelector('a');
          assert.equal(link.textContent, 'New deck from it');
          assert.equal(link.getAttribute('href'), "#/new?kind=commander&commander=Kraum%2C+Ludevic%27s+Opus");
          assert.equal(ctx.area.querySelector('.ccand-actions').querySelectorAll('a').length, 1);
          // See EDHREC ideas: deck-edhrec.js's sheet for this commander and space, no deck.
          button(ctx.area, 'See EDHREC ideas…').click(); await flush();
          assert.equal(asked[2], "/api/deck/edhrec?commander=Kraum%2C%20Ludevic's%20Opus&space=home");
          // Back draws the ranking again without asking.
          ctx.sheet.foot.querySelector('[data-action="back"]').click(); await flush();
          assert.equal(asked.length, 3);
          assert(ctx.area.textContent.includes('Ghalta'));
        """)

    def test_a_members_space_asks_for_it_and_failures_show(self):
        self.run_js("""
          const cv = make({space: 'user2'}); cv.space = 'user2';
          const asked = [];
          api = async (path) => { asked.push(path); throw new ApiError(403, "That collection isn't public."); };
          const ctx = openCommanderCandidates(cv); await flush();
          same(asked, ['/api/commanders/candidates?space=user2']);
          assert(ctx.message.textContent.includes("That collection isn't public."), ctx.message.textContent);
          // A viewer who may not add decks in the space gets no New deck from it.
          state.may = {...state.may, create: [{space: 'home', player: null}]};
          assert.equal(candidateNewDeckHref(ctx, {name: 'Ghalta, Primal Hunger'}), null);
          state.may = {...state.may, create: [{space: 'user2', player: null}]};
          assert.equal(candidateNewDeckHref(ctx, {name: 'Ghalta, Primal Hunger'}), '#/new?kind=commander&commander=Ghalta%2C+Primal+Hunger&space=user2');
          api = async () => ({...RANKED, space: 'user2', candidates: [], total: 0, tags_available: false});
          await rankCandidates(ctx);
          assert(ctx.area.textContent.includes('Role tags are unavailable'), ctx.area.textContent);
          assert(ctx.area.textContent.includes('No card that may be a commander'), ctx.area.textContent);
        """)

    def test_candidate_navigation_keeps_keyboard_focus_and_ranking_disclosures(self):
        self.run_js("""
          const cv = make();
          api = async () => RANKED;
          const ctx = openCommanderCandidates(cv); await flush();
          const result = ctx.area.querySelectorAll('.pcov-pick')[1];
          const about = ctx.area.querySelector('details');
          about.open = true;
          result.focus(); result.click();
          assert.equal(document.activeElement === ctx.sheet.heading, true, 'Opening details must focus its heading');
          ctx.sheet.foot.querySelector('[data-action="back"]').click();
          assert.equal(document.activeElement === result, true, 'Back must return to the same result');
          assert(result.isConnected);
          assert.equal(ctx.area.querySelector('details').open, true);
        """)

    def test_rank_search_cancels_old_reads_and_rejects_another_spaces_rows(self):
        self.run_js("""
          const cv = make(), requests = [];
          api = (path, options) => new Promise(resolve => requests.push({path, options, resolve}));
          const ctx = openCommanderCandidates(cv);
          assert.equal(requests[0].options?.wakeHop, false);
          ctx.input.value = 'Kraum';
          ctx.input.fire('input');
          assert.equal(requests[0].options.signal.aborted, true);
          ctx.search.fire('submit');
          assert.equal(requests.length, 2);
          requests[0].resolve(RANKED);
          requests[1].resolve({...RANKED, space: 'user2'});
          await flush();
          assert(!ctx.area.textContent.includes('Kraum'));
          assert(button(ctx.message, 'Try again'));
          button(ctx.message, 'Try again').click();
          assert.equal(document.activeElement === ctx.input, true);
          assert.equal(requests[2].path, '/api/commanders/candidates?q=Kraum');
          ctx.sheet.dialog.fire('close');
          assert.equal(requests[2].options.signal.aborted, true);
        """)

    def test_search_waits_for_input_composition_to_finish(self):
        self.run_js("""
          const cv = make(), paths = [];
          api = async path => { paths.push(path); return RANKED; };
          const ctx = openCommanderCandidates(cv); await flush();
          ctx.input.fire('compositionstart');
          ctx.input.value = 'K';
          ctx.input.fire('input', {isComposing: true});
          flushTimers();
          ctx.search.fire('submit');
          assert.equal(paths.length, 1);
          ctx.input.value = 'Kraum';
          ctx.input.fire('compositionend');
          flushTimers(); await flush();
          same(paths, ['/api/commanders/candidates?', '/api/commanders/candidates?q=Kraum']);
        """)

    def test_late_collection_details_stay_hidden_after_switching_profile(self):
        self.run_js("""
          const cv = make();
          let show;
          api = path => path.startsWith('/api/commanders/candidate?') ? new Promise(resolve => { show = resolve; })
            : Promise.resolve(RANKED);
          const ctx = openCommanderCandidates(cv); await flush();
          ctx.area.querySelectorAll('.pcov-pick')[1].click();
          const roles = ctx.area.querySelector('.ccand-card-options');
          roles.open = true; roles.fire('toggle');
          as('user2', {...MAY.user2, see_inventory: ['user2']});
          show(CARDS); await flush();
          assert(!ctx.cards.textContent.includes('Sol Ring'));
        """)

    def test_detail_reads_are_bound_to_the_candidate_and_cancel_on_back(self):
        self.run_js("""
          const cv = make(), requests = [];
          api = (path, options) => path.startsWith('/api/commanders/candidate?')
            ? new Promise(resolve => requests.push({options, resolve})) : Promise.resolve(RANKED);
          const ctx = openCommanderCandidates(cv); await flush();
          ctx.area.querySelectorAll('.pcov-pick')[1].click();
          const roles = ctx.area.querySelector('.ccand-card-options');
          roles.open = true; roles.fire('toggle');
          assert.equal(requests[0].options?.wakeHop, false);
          requests[0].resolve({...CARDS, names: ['Ghalta, Primal Hunger']});
          await flush();
          assert(!ctx.cards.textContent.includes('Sol Ring'));
          button(ctx.cards, 'Try again').click();
          assert.equal(requests.length, 2);
          ctx.sheet.foot.querySelector('[data-action="back"]').click();
          assert.equal(requests[1].options.signal.aborted, true);
          requests[1].resolve(CARDS); await flush();
          assert(!ctx.area.textContent.includes('Sol Ring'));
        """)

    def test_stale_availability_is_labelled_and_missing_tags_do_not_get_a_zero_score(self):
        self.run_js("""
          const cv = make(), cache = {...RANKED, inventory_stale: 'synthetic unavailable', tags_available: false};
          api = async path => path.startsWith('/api/commanders/candidate?')
            ? {...CARDS, collection_incomplete: true} : cache;
          const ctx = openCommanderCandidates(cv); await flush();
          assert(ctx.area.textContent.includes('Last recorded collection'));
          assert(!ctx.area.textContent.includes('free now'));
          assert(!ctx.area.textContent.includes('% of the role targets'));
          ctx.area.querySelectorAll('.pcov-pick')[1].click();
          assert(ctx.area.textContent.includes('Last recorded collection'));
          const roles = ctx.area.querySelector('.ccand-card-options');
          roles.open = true; roles.fire('toggle'); await flush();
          assert(ctx.cards.textContent.includes('Collection coverage is incomplete'));
        """)


    def test_public_collection_readers_can_open_both_rankings(self):
        self.run_js("""
          const asked = [];
          api = async path => {
            asked.push(path);
            if (path.startsWith('/api/commanders/candidates?')) return RANKED;
            if (path.startsWith('/api/commanders/candidate?')) return CARDS;
            return {space:'home', decks:[], total:0, types:[], status:{}};
          };
          make();
          assert.equal(button(main, 'Find commanders…'), null);
          assert.equal(button(main, 'Find precons…'), null);
          as('user2', {...MAY.user2, see_inventory:['home', 'user2']});
          location.hash = '#/collection?space=home';
          drawCollection({space:'home', cards:[], total:0, editable:false}, new URLSearchParams(), 'home');
          assert.equal(button(main, 'Add a card'), null);
          button(main, 'Explore collection').click();
          button(main, 'Find commanders…').click(); await flush();
          const commanders = openDialog();
          assert(commanders.textContent.includes('Ghalta, Primal Hunger'));
          commanders.querySelectorAll('.pcov-pick')[1].click(); await flush();
          assert.equal(commanders.querySelector('.ccand-actions a'), null);
          commanders.querySelector('.sheet-close').click();
          button(main, 'Explore collection').click();
          button(main, 'Find precons…').click(); await flush();
          assert(openDialog().textContent.includes('No precon lists have been read yet.'));
          same(asked, ['/api/commanders/candidates?', '/api/precons/coverage?']);
        """)


PAIRS = """
  const PAIR = lead("Kraum, Ludevic's Opus and Tymna the Weaver", ['W', 'U', 'B', 'R'], 34, ['Mass disruption'],
    {kind: 'pair', names: ["Kraum, Ludevic's Opus", 'Tymna the Weaver'], pairing: 'partner',
     faces: [{name: "Kraum, Ludevic's Opus", free: 1, card: null}, {name: 'Tymna the Weaver', free: 2, card: null}]});
  const HELD = lead('Ghalta, Primal Hunger', ['G'], 30, [], {kind: 'held', free: 0,
    held_by: [{id: 'commander/stompy', title: 'Ghalta Stompy', quantity: 1}, {id: null, title: 'one of the home decks', quantity: 1}]});
  const WITH = {...RANKED, total: 3, candidates: [PAIR, ...RANKED.candidates], pairs: {found: 120, left_out: 20, untried: 4},
    held: [HELD], held_total: 1};
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class CommanderPairsUiTests(unittest.TestCase):
    """E9-S28's third slice: pair rows, the caps' words, and the held rows apart, naming their decks."""

    def run_js(self, code):
        CommanderCandidatesUiTests.run_js(self, PAIRS + code)

    def test_a_pair_opens_with_both(self):
        self.run_js("""
          const cv = make();
          const asked = [];
          api = async (path) => { asked.push(path); return path.startsWith('/api/commanders/candidate?')
            ? {...CARDS, name: PAIR.name, names: PAIR.names} : WITH; };
          const ctx = openCommanderCandidates(cv); await flush();
          const list = ctx.area.textContent;
          assert(list.includes("Kraum, Ludevic's Opus and Tymna the Weaver") && list.includes('together by partner'), list);
          assert(list.includes("20 more pairs of the 120 found aren't listed.") && list.includes("4 cards that may pair weren't tried"), list);
          ctx.area.querySelector('.ccand-pair').querySelector('.pcov-pick').click(); await flush();
          const roles = ctx.area.querySelector('.ccand-card-options');
          roles.open = true; roles.fire('toggle'); await flush();
          same(asked.slice(1), ["/api/commanders/candidate?name=Kraum%2C+Ludevic%27s+Opus&partner=Tymna+the+Weaver"]);
          assert.equal(ctx.area.querySelector('.ccand-tile').children.length, 2);
          const words = ctx.area.textContent;
          assert(words.includes('Two commanders together (partner)') && words.includes('2 free'), words);
          const link = ctx.area.querySelector('.ccand-actions').querySelector('a');
          assert.equal(link.getAttribute('href'), "#/new?kind=commander&commander=Kraum%2C+Ludevic%27s+Opus&partner=Tymna+the+Weaver");
          button(ctx.area, 'See EDHREC ideas…').click(); await flush();
          assert.equal(asked[2], "/api/deck/edhrec?commander=Kraum%2C%20Ludevic's%20Opus&commander2=Tymna%20the%20Weaver&space=home");
        """)

    def test_held_rows_come_after_naming_their_decks(self):
        self.run_js("""
          const cv = make();
          api = async (path) => path.startsWith('/api/commanders/candidate?') ? CARDS : WITH;
          const ctx = openCommanderCandidates(cv); await flush();
          const list = ctx.area.textContent;
          assert(list.indexOf('Held in decks or products') > list.indexOf('Kraum, Ludevic'), list);
          const held = ctx.area.querySelector('.ccand-held-list');
          assert(held.textContent.includes('in Ghalta Stompy and one of the home decks'), held.textContent);
          assert.equal(ctx.area.querySelectorAll('.ccand-held').length, 1);
          held.querySelector('.pcov-pick').click(); await flush();
          const words = ctx.area.textContent;
          assert(words.includes('Every copy is in Ghalta Stompy and one of the home decks') && words.includes('None free'), words);
        """)

    def test_single_and_pair_arrivals_keep_only_the_planning_action(self):
        self.run_js("""
          const incoming = {name: "Tymna the Weaver", free: 0, incoming: 1, card: null};
          const single = lead(incoming.name, ['W'], 3, [], {faces: [incoming], free: 0, colour_choice: true});
          const pair = {...PAIR, faces: [PAIR.faces[0], incoming]};
          const cv = make(), asked = [];
          api = async path => {
            asked.push(path);
            return path.includes('/candidate?') ? CARDS : {...RANKED, candidates: [single, pair]};
          };
          const ctx = openCommanderCandidates(cv); await flush();
          ctx.input.value = 'Tymna'; ctx.search.fire('submit'); await flush();
          assert(asked.includes('/api/commanders/candidates?q=Tymna'));
          for (const item of ctx.area.querySelectorAll('.pcov-pick')) assert(item.textContent.includes('1 on the way'));
          for (const c of [single, pair]) {
            openCandidate(ctx, c); await flush();
            assert(ctx.area.textContent.includes('1 on the way'));
            assert(!ctx.area.textContent.includes('Build from cards free tonight'));
            assert(ctx.area.textContent.includes('New deck from it'));
            if (c.colour_choice) assert(ctx.area.textContent.includes('Your pregame colour choice'));
            backToCandidates(ctx);
          }
        """)
