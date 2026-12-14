"""Tokens page polish: retired token scanner removed, no duplicate no-art text, and no CSV sort leak."""
import unittest

from decklab.tests import test_feature_ui_tokens as tokens_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class TokenScanUiTests(unittest.TestCase):
    def run_js(self, scenario):
        tokens_ui.TokensUiTests.run_js(self, tokens_ui.TokensUiTests.TOKENS + r'''
          local.get=()=>null;local.set=()=>true;
        ''' + scenario)

    def test_tokens_page_omits_token_scanner_and_csv_sort_leak_and_cleans_no_art_tiles(self):
        self.run_js(r'''
          clear(main);
          state.may = null;
          state.profile = {id: 'matt', name: 'Matt', space: 'home'};
          const noArt = {
            index: 0, key: 't-noart', front: 'Beast', front_details: '3/3; green', back: '', back_details: '',
            quantity: 2, set: '', front_collector_number: '', back_collector_number: '', finish: '', notes: '',
            single_sided: true, image: null, back_image: null, example: false, unconfirmed: [], uses: [], packed: [], shared: [],
          };
          drawTokens({...tokensData, rows: [noArt], total: 2, kinds: 1}, routeToken, 'home');
          assert.equal(typeof openTokenScan, 'undefined');
          assert(!button(main, 'Scan token cards…'));
          assert(!main.textContent.includes('CSV'), 'No internal CSV sort notice leaked to users');
          const tile = main.querySelector('.tok-grid').querySelector('.card-tile');
          assert(tile && tile.getAttribute('class').split(' ').includes('is-text'));
          const pic = tile.querySelector('.card-tile-pic');
          assert(!pic.textContent.includes('Beast'), 'No-art picture box does not duplicate token name');
          assert(!pic.textContent.includes('3/3'), 'No-art picture box does not duplicate P/T');
          assert(tile.textContent.includes('Beast') && tile.textContent.includes('3/3'));
        ''')


if __name__ == "__main__":
    unittest.main()
