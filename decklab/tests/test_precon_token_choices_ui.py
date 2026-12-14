"""Precon previews omit the retired per-token-face choice UI and link cleanly to Tokens."""
import unittest

from decklab.tests import test_precon_tokens_ui as precon_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PreconTokenChoicesUiTests(unittest.TestCase):
    def run_js(self, scenario):
        precon_ui.PreconTokensUiTests.run_js(self, r'''
          const physical=extra=>offer({ready:false,rows:[],cards:0,problems:[{line:1,message:'Source count unknown'}],
            choices_ready:true,choice_problems:[],options:[{source_row:1,source_name:'Dog',fronts:['Dog'],quantity:null},
              {source_row:2,source_name:'Goblin // Zombie Knight',fronts:['Goblin','Zombie Knight'],quantity:2}],...extra});
          const openChoices=extra=>open(preview({token_import:physical(extra)}));
        ''' + scenario)

    def test_token_choice_payload_does_not_render_inline_token_form_or_send_token_fields(self):
        self.run_js(r'''
          const ctx=await openChoices();
          assert.equal(ctx.area.querySelector('input[type="checkbox"]'), null);
          assert.equal(ctx.area.querySelector('input[type="number"]'), null);
          assert(ctx.area.querySelector('a[href="#/tokens"]'));
          let body;
          apiWrite=async(path,payload)=>{body=payload;return added();};
          await addPrecon(ctx);
          for(const field of ['add_tokens','tokens_sha256','tokens_source_sha256','tokens_choices'])
            assert(!Object.hasOwn(body,field),field);
        ''')


if __name__ == "__main__":
    unittest.main()
