"""The deck page's stand-ins for missing cards (E2-S07, deck-swaps.js) under Node: the Missing filter's
inline substitute counts (only with the collection, asked for once), its sheet and the way into the editor
for whoever may change the deck, and the Play-now list's swaps with their notes.

Runs the real page scripts in tests/fixtures/workspace_ui_runner.js; nothing is sent to a server.
"""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

SETUP = PAGE + """
  const shock = card('Shock', 'Instant', 1, ['R']);
  const swapsAnswer = {deck_id: 'casual/test', version: 'target', kind: 'casual', colours: ['G', 'R'], warnings: [],
    rate: 1.43, rate_date: '2026-10-12', price_date: '2026-10-12', cards: [
      {name: 'Bolt', section: 'Deck', missing: 3, aud_each: 1.25, card: bolt, type: 'instant', colours: ['R'], mv: 1,
       in_list: 3, list_missing: 3, more: 0, candidates: [{name: 'Shock', card: shock, default: null, free: 2, here: 0, max_qty: 2,
         basic: false, aud: 0.2, note: {severity: 0, words: 'Close to even', text: 'Close to even: the same job.'}}]},
      {name: 'Ghost', section: 'Deck', missing: 1, aud_each: 9, card: null, type: 'creature', colours: ['G'], mv: 2,
       in_list: 0, list_missing: 1, more: 0, candidates: []}]};
  const calls = [];
  api = async (path) => { if (path === '/api/decks') return {decks: []}; calls.push(path); return swapsAnswer; };
  const settle = async () => { for (let i = 0; i < 6; i += 1) await Promise.resolve(); };
  const cardsPanel = () => main.querySelector('.deck-cards');
  const finder = () => cardsPanel().querySelector('.deck-card-substitutes');
  const substitutes = () => buttonText(cardsPanel(), '1 substitute');
  const showMissing = (page) => { clear(main); location.hash = '#/deck?id=casual%2Ftest&tab=cards&filter=missing';
    drawDeck(page, deckViewOf(parseHash().params)); };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckSwapsUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_substitutes_are_a_separate_target_on_the_missing_card(self):
        self.run_js("""
          showMissing(makePage());
          assert(finder());
          await settle();
          same(calls, ['/api/deck/swaps?id=casual%2Ftest&version=target']);
          const list = cardsPanel().querySelector('.card-list');
          assert.equal(list.children.length, 1);
          const viewer = list.querySelector('.card-row');
          assert(viewer.textContent.includes('3 missing') && viewer.textContent.includes('FDN 3'));
          assert.equal(viewer.getAttribute('data-viewer'), 'deck');
          assert.equal(substitutes().getAttribute('aria-label'), '1 substitute for Bolt');
          assert.equal(substitutes().closest('li'), viewer.parentNode);
          assert.equal(substitutes().closest('.card-row'), null);
          // Asked for once: back to All and Missing again uses the same answer.
          buttonText(main, 'All').click(); assert.equal(finder(), null);
          main.querySelectorAll('button').find((b) => b.textContent.startsWith('Missing')).click();
          await settle();
          same(calls.length, 1);
          // See them: the stand-ins, with the way into the editor's Play-now list.
          substitutes().click();
          const sheet = document.body.querySelectorAll('dialog').pop();
          assert(sheet.textContent.includes('Close to even: the same job.'));
          assert(sheet.textContent.includes('On the way'));
          const link = sheet.querySelectorAll('a').find((a) => a.textContent === 'Swap into the alternative list');
          const href = link.getAttribute('href'), params = new URLSearchParams(href.split('?')[1]);
          assert(href.startsWith('#/edit?')); same([...params.keys()], ['id', 'v', 'swap', 'swapSection', 'swapLine']);
          same([...params.values()], ['casual/test', 'owned', 'Bolt', 'Deck', JSON.stringify(['fdn','3','nonfoil',''])]);
        """)

    def test_resolved_names_match_inventory_and_substitutes_across_listed_printings(self):
        self.run_js("""
          const page = makePage(), name = 'Fire // Ice';
          const resolved = card(name, 'Instant', 2, ['R', 'U']);
          const leader = card('Leader', 'Legendary Creature', 3);
          page.sections = {Deck: [
            {qty: 1, name: 'fire', set: 'tst', number: '1', card: resolved},
            {qty: 2, name, set: 'tst', number: '2', card: resolved}
          ], Commander: [{qty: 1, name: 'leader', card: leader}]};
          page.owned.rows = [row(name, 3, 2, [], [['Other deck', 1]]), row('Leader', 1, 1)];
          page.owned.conflicts = [{name, need: 3, owned: 2, missing: 2, decks: [['Other deck', 1]]}];
          swapsAnswer.cards[0].name = name;
          showMissing(page); await settle();
          const list = cardsPanel(), rows = list.querySelectorAll('.card-row');
          assert.equal(rows.length, 2);
          assert(rows[0].parentNode.textContent.includes('Commander · cannot substitute'));
          assert(rows[1].textContent.includes('2 of 3 missing'));
          assert(rows[1].textContent.includes('TST 1 ×1 · TST 2 ×2'));
          assert.equal(substitutes().getAttribute('aria-label'), '1 substitute for Fire // Ice');
          substitutes().click();
          const sheet = document.body.querySelectorAll('dialog').pop();
          const links = sheet.querySelectorAll('a');
          same(links.map(a => a.textContent), ['TST 1', 'TST 2']);
          same(links.map(a => JSON.parse(new URLSearchParams(a.getAttribute('href').split('?')[1]).get('swapLine'))),
            [['tst','1','nonfoil',''], ['tst','2','nonfoil','']]);
          page.sections.Deck.pop();
          const held = conflictsBox(page.owned, page.sections).querySelector('.card-row');
          assert.equal(held.querySelector('.thumb').tag, 'img');
          assert.equal(held.tag, 'button');
        """)

    def test_no_swap_when_the_play_now_list_covers_it(self):
        self.run_js("""
          // The Planned list is short of Bolt, but the Play-now list plays the copies owned and something else.
          swapsAnswer.cards[0].in_list = 2; swapsAnswer.cards[0].list_missing = 0;
          showMissing(makePage()); await settle();
          substitutes().click();
          const sheet = document.body.querySelectorAll('dialog').pop();
          assert.equal(sheet.querySelectorAll('a').length, 0);
          assert(sheet.textContent.includes("isn't short of it"));
        """)

    def test_selecting_a_stand_in_prefills_the_deck_checklist_without_saving(self):
        self.run_js(r"""
          const openDialog = () => document.body.querySelectorAll('dialog').pop();
          const previousApi = api;
          const linked = '/api/profiles/matt/deck-checklist?deck=casual%2Ftest';
          api = async path => path === linked
            ? {revision: 1, title: '', rows: [{name: 'Forest', choice: 'set_aside'}]}
            : previousApi(path);
          apiWrite = async () => assert.fail('Choosing a stand-in must not save any lists');
          showMissing(makePage()); await settle();
          substitutes().click();
          const standIns = openDialog();
          buttonText(standIns, 'Add one to checklist').click(); await settle();
          const checklist = openDialog();
          assert(checklist && !standIns.isConnected);
          const rows = checklist.querySelector('.upgrade-checklist-rows');
          assert(rows.textContent.includes('Shock'));
          same(rows.querySelectorAll('select').map(field => field.value), ['set_aside', 'check']);
          assert.equal(buttonText(checklist, 'Save checklist').disabled, false);
        """)

    def test_no_match_exclusions_and_retry_are_distinct(self):
        self.run_js("""
          const page = makePage();
          const ghost = card('Ghost', 'Creature', 2), leader = card('Leader', 'Legendary Creature', 3);
          page.sections.Deck.push({qty: 1, name: 'Ghost', card: ghost});
          page.sections.Commander = [{qty: 1, name: 'Leader', card: leader}];
          page.owned.rows.push(row('Ghost', 1, 1), row('Leader', 1, 1));
          const regular = api;
          api = async path => { if (path.startsWith('/api/deck/swaps')) throw new Error('Offline'); return regular(path); };
          showMissing(page); await settle();
          const cards = cardsPanel();
          assert(cards.textContent.includes('Commander · cannot substitute'));
          assert(cards.querySelector('.load-failed'));
          assert(!cards.textContent.includes('No close substitute'));
          api = regular;
          buttonText(cards, 'Try again').click(); await settle();
          assert(!cards.querySelector('.load-failed'));
          assert(cards.textContent.includes('No close substitute'));
          assert(substitutes());
          buttonText(main, 'Pictures').click(); await settle();
          const tile = substitutes().closest('.card-tile');
          assert(tile.textContent.includes('3 missing') && tile.textContent.includes('FDN 3'));
          assert.equal(substitutes().closest('.card-tile-open'), null);
        """)

    def test_held_rows_distinguish_the_total_shortage_and_covered_copies(self):
        self.run_js("""
          const owned = makePage().owned;
          owned.rows = [row('Elf', 3, 0, [['order x', 2]]), row('Bolt', 4, 3), row('Ghost', 2, 2)];
          owned.rows[0].on_the_way = 2;
          owned.conflicts = [
            {name: 'Elf', need: 3, missing: 0, owned: 4, short: 0, decks: [['Visible deck', 1]]},
            {name: 'Bolt', need: 4, missing: 3, owned: 2, short: 1, decks: [['one of the home decks', 1]]},
            {name: 'Ghost', need: 2, missing: 2, owned: 0, short: 0, decks: [['Another', 1]]}];
          const box = conflictsBox(owned, makePage().sections);
          const urgent = box.querySelector('ul').children;
          assert.equal(urgent.length, 2);
          assert(urgent[0].textContent.includes('3 missing'));
          assert(urgent[0].textContent.includes('1 of the missing copies held elsewhere'));
          assert(urgent[0].textContent.includes('1 in one of the home decks'));
          assert(urgent[1].textContent.includes('Ghost') && urgent[1].textContent.includes('2 missing'));
          const covered = box.querySelector('details');
          assert.equal(covered.querySelector('summary').textContent, 'Enough copies · 1 card');
          assert(covered.textContent.includes('Counting on 2 incoming'));
          assert(!covered.textContent.includes('Ghost') && !covered.open);
        """)

    def test_read_only_and_no_collection(self):
        self.run_js("""
          const page = makePage(); page.summary.read_only = true;
          showMissing(page); await settle();
          substitutes().click();
          const sheet = document.body.querySelectorAll('dialog').pop();
          assert.equal(sheet.querySelectorAll('a').length, 0);         // read-only: the list, no swap
          // A visitor who may not see the collection gets no owned rows, so neither the filter nor the box.
          calls.length = 0;
          const hidden = makePage(); delete hidden.owned;
          showMissing(hidden); await settle();
          assert.equal(finder(), null); same(calls, []);
          // A product has no Play-now list.
          const product = makePage(); product.summary.id = 'product/fdc-test';
          showMissing(product); await settle();
          assert.equal(finder(), null);
        """)

    def test_the_play_now_lists_swaps(self):
        self.run_js("""
          const page = makePage(); page.version = 'owned';
          page.swaps = {swaps: [
            {for: 'Bolt', out_qty: 3, using: [{name: 'Shock', qty: 2, card: shock}], note: 'Close to even.', note_line: '', card: bolt},
            {for: 'Ghost', out_qty: 1, using: [], note: null, note_line: null, card: null}],
            unpaired: [{name: 'Elf', qty: 1, card: elf}]};
          page.owned.rows.push(row('Shock', 2, 0, [['order x', 2]])); page.owned.rows.at(-1).on_the_way = 2;
          clear(main); drawDeck(page, {tab: 'cards', filter: 'all'});
          const section = main.querySelector('.deck-swaps');
          assert(section && section.parentNode.querySelector('#h-improve'), 'Improve deck groups list changes');
          const text = section.textContent;
          assert(text.includes('Substitute cards from the planned list'));
          assert(text.includes('2 Shock for 3 Bolt'));
          assert(text.includes('Close to even.'));
          assert(text.includes('1 Ghost out'));
          assert(text.includes('No note yet in Substitutes'));
          assert(text.includes('Also in the alternative list: 1 Elf.'));
          assert(text.includes('On the way'));
          assert.equal(section.querySelector('a').getAttribute('href'), '#/edit?id=casual%2Ftest&v=owned&tab=notes');
          // The Planned list doesn't show them; a read-only visitor gets no Edit notes.
          assert.equal(deckSwapsSection({...page, version: 'target'}), null);
          page.summary.read_only = true;
          assert.equal(deckSwapsSection(page).querySelectorAll('a').length, 0);
          assert.equal(deckSwapsSection({...page, swaps: null}), null);
        """)
