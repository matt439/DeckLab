"""Print proxies (E4-S25) on the real deck page scripts.

The deterministic DOM fixture drives the real scripts; no server, collection or
image is touched, and nothing is written.
"""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = PAGE + """
  state.may = {see_inventory: ['home']};
  let printed = 0; window.print = () => { printed += 1; };
  const toasts = []; toast = (text) => toasts.push(text);
  const settle = async () => { for (let i = 0; i < 5; i++) { await null; flushTimers(); } };
  const sheet = () => document.querySelector('.proxy-sheet');
  const images = new Map();
  Object.defineProperties(Node.prototype, {
    complete: {get() {return images.get(this.getAttribute('src')) !== 'pending';}},
    naturalWidth: {get() {return images.has(this.getAttribute('src')) ? 0 : 672;}}
  });
  const offersPrint = page => {
    const exports = openDeckExportSheet(page);
    const proxy = buttonText(exports.body, 'Print missing-card proxies');
    if (proxy) assert.equal(proxy.closest('details').querySelector('summary').textContent, 'Printing and other formats');
    exports.close();
    return !!proxy;
  };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckProxiesUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)],
                                input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_one_card_size_proxy_per_missing_copy(self):
        self.run_js("""
          const page = makePage();
          assert(offersPrint(page));
          const copies = proxyCopies(page);
          same(copies.map((c) => c.name), ['Bolt', 'Bolt', 'Bolt']);
          printProxies(page); await settle();
          assert.equal(printed, 1);
          const cards = sheet().querySelectorAll('.proxy-card');
          assert.equal(cards.length, 3);
          same(cards.map((c) => c.querySelector('img').getAttribute('src')), Array(3).fill('/img/fdn/1/large'));
          assert(sheet().textContent.includes('3 missing copies of the Planned list'));
          assert(sheet().textContent.includes('each card is 63 × 88 mm'));
          assert(sheet().textContent.includes('2 copies are on the way and not printed.'));
          assert.equal(sheet().querySelectorAll('.card-page').length, 1);
          window.fire('afterprint');
          assert.equal(sheet(), null);
        """)

    def test_missing_copies_fall_on_the_sideboard_and_pages_hold_nine(self):
        self.run_js("""
          const page = makePage();
          page.sections.Sideboard = [{qty: 2, name: 'Elf', set: 'fdn', number: '1', finish: 'nonfoil', card: elf}];
          page.owned.rows[0] = row('Elf', 8, 2); page.owned.rows[1] = row('Bolt', 3, 3);
          page.sections.Deck[2].qty = 3;
          const extra = card('Giant', 'Creature — Giant', 5);
          page.sections.Deck.push({qty: 4, name: 'Giant', set: 'fdn', number: '9', finish: 'nonfoil', card: extra});
          page.owned.rows.push(row('Giant', 4, 4));
          page.owned.totals.missing = 9;
          same(proxyCopies(page).map((c) => c.name), ['Bolt', 'Bolt', 'Bolt', 'Giant', 'Giant', 'Giant', 'Giant', 'Elf', 'Elf']);
          page.owned.rows.push(row('Ooze', 1, 1));
          page.sections.Deck.push({qty: 1, name: 'Ooze', set: 'fdn', number: '10', finish: 'nonfoil', card: card('Ooze', 'Creature', 2)});
          printProxies(page); await settle();
          same(sheet().querySelectorAll('.card-page').map((p) => p.querySelectorAll('.proxy-card').length), [9, 1]);
        """)

    def test_each_proxy_names_the_stand_in_it_covers(self):
        self.run_js("""
          const page = makePage();
          page.standins = {version: 'target', warnings: [], rows: [
            {for: 'Bolt', using: 'Shock', qty: 1, card: bolt}, {for: 'Bolt', using: null, qty: 1, card: bolt}]};
          same(proxyCopies(page).map((c) => c.covers), ['Shock', 'any card', null]);
          printProxies(page); await settle();
          same(sheet().querySelector('.proxy-list').querySelectorAll('li').map((li) => li.textContent),
               ['1. Bolt: covers the physical placeholder (Shock)', '2. Bolt: covers the physical placeholder (any card)', '3. Bolt']);
          // The Play-now list's markers aren't the Planned list's.
          page.standins.version = 'owned';
          same(proxyCopies(page).map((c) => c.covers), [null, null, null]);
        """)

    def test_backs_and_cards_without_pictures(self):
        self.run_js("""
          const page = makePage();
          bolt.faces = [{img: '/img/fdn/3/normal'}, {img: '/img/fdn/3/normal-back'}];
          bolt.img = '/img/fdn/3/normal';
          page.owned.rows[1] = row('Bolt', 3, 1);
          page.owned.totals.missing = 1;
          same(proxyCopies(page).map((c) => c.face), [0, 1]);
          printProxies(page); await settle();
          same(sheet().querySelectorAll('img').map((i) => i.getAttribute('src')), ['/img/fdn/3/large', '/img/fdn/3/large-back']);
          window.fire('afterprint');
          page.sections.Deck[2].card = null;
          printProxies(page); await settle();
          const text = sheet().querySelector('.proxy-text');
          assert(text.textContent.includes('Bolt'));
          assert.equal(sheet().querySelectorAll('img').length, 0);
        """)

    def test_only_for_viewers_who_see_the_inventory_and_something_missing(self):
        self.run_js("""
          const page = makePage();
          page.owned.rows[1] = row('Bolt', 3, 0); page.owned.totals.missing = 0;
          assert(!offersPrint(page));
          printProxies(page); await settle();
          assert.equal(printed, 0); assert(toasts.at(-1).includes('Nothing in the Planned list is missing'));
          const hidden = makePage(); delete hidden.owned;
          assert(!offersPrint(hidden));
          printProxies(hidden); await settle();
          assert.equal(printed, 0); assert.equal(sheet(), null);
          state.may = {see_inventory: ['user2']};
          assert(!offersPrint(makePage()));
        """)

    def test_archived_cards_do_not_affect_the_missing_copies_printed(self):
        self.run_js(r"""
          const shown = makePage();
          shown.legacy_alternative = {list:'Deck\n4 Archive Only',substitutes:null};
          api = async () => { throw Error('Printing uses the availability already on this page'); };
          assert(offersPrint(shown));
          printProxies(shown); await settle();
          assert.equal(sheet().querySelectorAll('.proxy-card').length, 3);
          assert(!sheet().textContent.includes('Archive Only'));
          assert.equal(printed, 1);
        """)

    def test_card_names_are_text(self):
        self.run_js("""
          const page = makePage();
          page.sections.Deck[2].card = null; page.sections.Deck[2].name = '<img src=x>';
          page.owned.rows[1] = row('<img src=x>', 3, 3);
          printProxies(page); await settle();
          assert.equal(sheet().querySelectorAll('img').length, 0);
          assert(sheet().textContent.includes('<img src=x>'));
        """)

    def test_proxies_use_the_same_section_order_and_card_names_as_availability(self):
        self.run_js("""
          const page = makePage();
          const paired = {...bolt, name: 'Bolt // Fork'};
          const line = {...page.sections.Deck[2], qty: 1, card: paired};
          const list = [{...line, card: {...paired, img: '/img/m21/1/normal'}}];
          page.sections = {Sideboard: [{...line, name: paired.name}], Deck: list};
          page.owned.rows = [row(paired.name, 2, 1)];
          page.owned.totals.missing = 1;
          const copies = proxyCopies(page);
          same(copies.map(copy => [copy.name, copy.card.img]), [[paired.name, paired.img]]);
          page.sections = {Deck: list}; page.owned.rows = [row(paired.name, 1, 1)];
          same(proxyCopies(page).map(copy => copy.name), [paired.name]);
        """)

    def test_large_failure_can_load_the_ordinary_picture_before_printing(self):
        self.run_js("""
          const page = makePage(); page.owned.rows[1] = row('Bolt', 3, 1);
          images.set('/img/fdn/1/large', 'failed');
          images.set('/img/fdn/1/normal', 'pending');
          const pending = printProxies(page);
          const image = sheet().querySelector('img');
          assert.equal(image.getAttribute('src'), '/img/fdn/1/normal');
          await null;
          assert.equal(printed, 0);
          images.delete('/img/fdn/1/normal'); image.fire('load');
          await pending;
          assert.equal(printed, 1);
          assert.equal(sheet().querySelector('.proxy-text'), null);
        """)

    def test_a_failed_or_timed_out_picture_prints_the_corresponding_face_as_text(self):
        self.run_js("""
          const page = makePage(); page.owned.rows[1] = row('Bolt', 3, 1);
          bolt.faces = [{name:'Front name', oracle_text:'Front words', img:'/img/fdn/1/normal'},
                        {name:'Back name', oracle_text:'Back words', img:'/img/fdn/1/normal-back'}];
          images.set('/img/fdn/1/large', 'pending');
          images.set('/img/fdn/1/large-back', 'pending');
          images.set('/img/fdn/1/normal-back', 'pending');
          const pending = printProxies(page);
          const back = sheet().querySelectorAll('img')[1];
          back.fire('error'); back.fire('error');
          await settle(); await pending;
          assert.equal(printed, 1);
          const text = sheet().querySelectorAll('.proxy-text');
          assert.equal(text.length, 2);
          assert(text[0].textContent.includes('Front words') && !text[0].textContent.includes('Back words'));
          assert(text[1].textContent.includes('Back words') && !text[1].textContent.includes('Front words'));
          back.fire('load'); await settle(); assert.equal(printed, 1);
        """)

    def test_shared_image_prints_both_adventure_faces_on_one_text_proxy(self):
        self.run_js("""
          const page = makePage(), img = '/img/eld/115/normal';
          const giant = {name: 'Bonecrusher Giant', mana_cost: '{2}{R}', type_line: 'Creature — Giant',
            oracle_text: 'Whenever this creature becomes the target of a spell, it deals 2 damage to that spell’s controller.',
            power: '4', toughness: '3', img};
          const stomp = {name: 'Stomp', mana_cost: '{1}{R}', type_line: 'Instant — Adventure',
            oracle_text: 'Damage can’t be prevented this turn. Stomp deals 2 damage to any target.', img};
          const name = 'Bonecrusher Giant // Stomp';
          page.sections = {Deck: [{qty: 1, name, card: {...giant, name, faces: [giant, stomp]}}]};
          page.owned.rows = [row(name, 1, 1)];
          page.owned.totals.missing = 1;
          images.set('/img/eld/115/large', 'failed');
          images.set(img, 'pending');
          const pending = printProxies(page);
          sheet().querySelector('img').fire('error');
          await pending;
          assert.equal(printed, 1);
          const proxies = sheet().querySelectorAll('.proxy-card');
          assert.equal(proxies.length, 1);
          const words = selector => proxies[0].querySelectorAll(selector).map(node => node.textContent);
          same(words('.proxy-name'), ['Bonecrusher Giant {2}{R}', 'Stomp {1}{R}']);
          same(words('.proxy-type'), [giant.type_line, stomp.type_line]);
          same(words('.proxy-rules'), [giant.oracle_text, stomp.oracle_text]);
          same(words('.proxy-stats'), ['4/3']);
        """)

    def test_print_waits_for_current_permission_and_error_cleanup_allows_retry(self):
        self.run_js("""
          const page = makePage(); page.owned.rows[1] = row('Bolt', 3, 1);
          images.set('/img/fdn/1/large', 'pending');
          const pending = printProxies(page);
          state.may = {see_inventory: []};
          await settle(); await pending;
          assert.equal(printed, 0); assert.equal(sheet(), null);

          state.may = {see_inventory: ['home']}; images.clear();
          const print = window.print;
          window.print = () => {throw Error('Unavailable');};
          await printProxies(page);
          assert.equal(sheet(), null);
          assert(toasts.at(-1).includes('print dialog'));
          window.print = print;
          await printProxies(page);
          assert.equal(printed, 1);
          window.fire('afterprint'); assert.equal(sheet(), null);
        """)

    def test_closing_export_during_picture_preparation_retires_the_print(self):
        self.run_js("""
          const page = makePage();
          location.hash = deckHref(page.summary.id); drawDeck(page);
          const exports = openDeckExportSheet(page);
          images.set('/img/fdn/1/large', 'pending');
          buttonText(exports.body, 'Print missing-card proxies').click();
          assert(sheet());
          assert.equal(exports.body.querySelector('[role=status]').textContent, 'Getting 3 cards ready to print…');
          exports.close();
          assert.equal(sheet(), null);
          await settle();
          assert.equal(printed, 0);
        """)


if __name__ == "__main__":
    unittest.main()
