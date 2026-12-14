"""Token packing sheet helpers in product-tokens.js and Tokens page without the retired bulk allocator."""
import unittest

from decklab.tests import test_feature_ui_tokens as tokens_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ProductTokenPlanUiTests(unittest.TestCase):
    def run_js(self, scenario):
        tokens_ui.TokensUiTests.run_js(self, tokens_ui.TokensUiTests.TOKENS + r'''
          local.get=()=>null;local.set=()=>true;
        ''' + scenario)

    def test_tokens_page_omits_retired_bulk_allocator_while_keeping_missing_panel_and_sheet_closer(self):
        self.run_js(r'''
          clear(main);
          state.may = null;
          state.profile = {id: 'matt', name: 'Matt', space: 'home'};
          drawTokens(tokensData, routeToken, 'home');
          assert.equal(typeof openTokenPlan, 'undefined');
          assert(!button(main, 'Plan packed token cards'));
          assert(main.textContent.includes('Tokens still needed'));
          assert.equal(typeof closeTokenPlanSheets, 'function');
          assert.equal(typeof tokenPackingAfterClose, 'function');
          const s = openSheet('Packed token test');
          tokenPlanSheets.add(s);
          closeTokenPlanSheets();
          assert(s.closed);
          assert.equal(tokenPlanSheets.size, 0);
        ''')


if __name__ == "__main__":
    unittest.main()
