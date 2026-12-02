"""Plain printed labels from a built deck or intact product, using the deck page fixture."""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

SETUP = PAGE + """
  let printed = 0; window.print = () => { printed += 1; };
  const settle = async () => { for (let i = 0; i < 5; i++) { await null; flushTimers(); } };
  const sheet = () => document.querySelector('.label-sheet');
  const slow = new Set();
  Object.defineProperties(Node.prototype, {
    complete: {get() {return !slow.has(this.getAttribute('src'));}},
    naturalWidth: {get() {return this.complete ? 63 : 0;}}
  });
  const built = () => { const page = makePage(); page.summary.status = 'built'; return page; };
  let exports;
  const boxLabel = (page) => {
    exports?.close();
    clear(main);
    location.hash = '#/deck?id=' + encodeURIComponent(page.summary.id);
    drawDeck(page);
    assert(!buttonText(panel('cards'), 'Print box label'));
    assert(!deckMoreItems(page).some(item => item?.label === 'Print box label'));
    exports = openDeckExportSheet(page);
    const print = buttonText(exports.body, 'Print box label');
    if (print) {
      const formats = print.closest('details');
      assert.equal(formats.querySelector('summary').textContent, 'Printing and other formats');
      assert.equal(formats.getAttribute('open'), null);
      formats.open = true;
    }
    return print;
  };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckLabelUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)],
                                input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_offered_only_on_built_decks_and_intact_product_boxes(self):
        self.run_js("""
          assert(!boxLabel(makePage()));
          const idea = makePage(); idea.summary.status = 'idea';
          assert(!boxLabel(idea));
          assert(boxLabel(built()));
          const publicDeck = built(); delete publicDeck.owned;
          boxLabel(publicDeck).click(); await settle();
          assert.equal(printed, 1);
          const product = built(); product.summary.id = 'product/fdc-test'; product.summary.read_only = true;
          assert(!boxLabel(product));
          product.box_label = {name: 'Test Box', colors: ['G'], decks: [{id: 'product/fdc-test', title: 'Test Box'}]};
          assert(boxLabel(product));
          const pairing = built(); pairing.summary.id = 'pairing/a+b'; pairing.summary.read_only = true;
          assert(!boxLabel(pairing));
          state.profile = {id: 'user2', space: 'user2'};
          state.may = {see_home_records: false, see_inventory: ['home', 'user2']};
          assert(!boxLabel(product), 'A published home inventory cannot grant product label access');
        """)

    def test_prints_the_deck_identity_even_with_a_long_route(self):
        self.run_js("""
          const page = built(); page.summary.id = 'casual/' + 'x'.repeat(220);
          boxLabel(page).click(); await settle();
          assert.equal(printed, 1);
          const label = sheet().querySelector('.box-label');
          assert.equal(label.parentNode.getAttribute('class'), 'card-page');
          assert.equal(label.querySelector('.box-label-title').textContent, 'Test Deck');
          assert.equal(label.querySelector('.box-label-player'), null);
          same(label.querySelector('.box-label-colours').querySelectorAll('img').map(i => i.getAttribute('src')),
               ['/sym/R.svg', '/sym/G.svg']);
          assert.equal(label.querySelector('svg'), null);
          assert(!label.textContent.includes('Scan'));
          window.fire('afterprint');
          assert.equal(sheet(), null);
        """)

    def test_a_personal_label_has_no_played_by(self):
        self.run_js("""
          state.profile = {id: 'user2', space: 'user2'};
          state.may = {see_inventory: ['user2']};
          const page = built(); page.summary.id = 'user2/casual/elves'; page.summary.space = 'user2';
          page.summary.player = null;
          boxLabel(page).click(); await settle();
          assert.equal(printed, 1);
          assert.equal(sheet().querySelector('.box-label-player'), null);
          assert.equal(sheet().querySelector('.box-label-title').textContent, 'Test Deck');
        """)

    def test_leaving_the_deck_during_image_load_cancels_print(self):
        self.run_js("""
          const page = built();
          slow.add('/sym/R.svg');
          boxLabel(page).click();
          location.hash = '#/collection';
          await settle(); assert.equal(printed, 0); assert.equal(sheet(), null);
          boxLabel(page).click();
          state.profile = {id: 'user2', space: 'user2'};
          await settle(); assert.equal(printed, 0); assert.equal(sheet(), null);
          boxLabel(page).click();
          exports.close();
          assert.equal(sheet(), null, 'Closing exports retires the pending print immediately');
          await settle(); assert.equal(printed, 0); assert.equal(sheet(), null);
        """)

    def test_timeout_preserves_the_colour_on_the_label(self):
        self.run_js("""
          const page = built(); slow.add('/sym/R.svg');
          boxLabel(page).click(); assert.equal(printed, 0);
          await settle(); assert.equal(printed, 1);
          const colours = sheet().querySelector('.box-label-colours');
          assert.equal(colours.querySelector('span').textContent, 'R');
          assert.equal(colours.querySelector('img').getAttribute('src'), '/sym/G.svg');
        """)

    def test_an_intact_products_label_names_its_decks(self):
        self.run_js("""
          const page = makePage(); page.summary = {...page.summary, id: 'product/box/control', title: 'Control (Box)',
            status: undefined, read_only: true, player: null};
          page.box_label = {name: 'Box', colors: ['W', 'U', 'G'],
            decks: [{id: 'product/box/elves', title: 'Elves'}, {id: 'product/box/control', title: 'Control'}]};
          boxLabel(page).click(); await settle();
          assert.equal(printed, 1);
          const label = sheet().querySelector('.box-label');
          assert.equal(label.querySelector('.box-label-title').textContent, 'Box');
          assert.equal(label.querySelector('.box-label-player'), null);
          same(label.querySelector('.box-label-decks').querySelectorAll('li').map(li => li.textContent), ['Elves', 'Control']);
          same(label.querySelector('.box-label-colours').querySelectorAll('img').map(i => i.getAttribute('src')),
               ['/sym/W.svg', '/sym/U.svg', '/sym/G.svg']);
          assert.equal(label.querySelector('svg'), null);
          assert(!label.textContent.includes('Scan'));
          assert(!offersBoxLabel({...page, box_label: {name: 'Box', decks: []}}));
          const list = productBoxDecks(page);
          same(list.querySelectorAll('a').map(a => [a.textContent, a.getAttribute('href')]),
               [['Elves', '#/deck?id=product%2Fbox%2Felves']]);
          assert(list.textContent.includes('Control (this deck)'));
          assert.equal(productBoxDecks({...page, box_label: {...page.box_label, decks: page.box_label.decks.slice(1)}}), null);
        """)

    def test_a_product_with_many_decks_shows_the_overflow_count(self):
        self.run_js("""
          const decks = Array.from({length: 15}, (_, i) => ({id: `product/box/d${i + 1}`, title: `Deck ${i + 1}`}));
          assert.equal(boxLabelDecks(decks.slice(0, 12)).querySelectorAll('li').length, 12);
          const many = boxLabelDecks(decks).querySelectorAll('li').map(li => li.textContent);
          assert.equal(many.length, 12);
          same(many.slice(-2), ['Deck 11', 'and 4 more']);
        """)

    def test_a_single_deck_products_label_prints_a_distinct_deck_name_once(self):
        self.run_js("""
          const page = makePage(); page.summary = {...page.summary, id: 'product/solo', title: 'Solo', read_only: true};
          page.box_label = {name: 'Solo', colors: [], decks: [{id: 'product/solo', title: 'Solo'}]};
          boxLabel(page).click(); await settle();
          const label = sheet().querySelector('.box-label');
          assert.equal(label.querySelector('.box-label-title').textContent, 'Solo');
          assert.equal(label.querySelector('.box-label-decks'), null);
          assert.equal(label.querySelector('.box-label-colours').getAttribute('aria-label'), 'Colourless');
          page.box_label.decks[0].title = 'Elves';
          assert.equal(boxLabelPiece(page).querySelector('li').textContent, 'Elves');
        """)


if __name__ == "__main__":
    unittest.main()
