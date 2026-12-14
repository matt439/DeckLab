"""Precon preview keeps playable cards and links to Tokens instead of inline token-import choices."""
import unittest

from decklab.tests import test_collection_guards_ui as collection_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PreconTokensUiTests(unittest.TestCase):
    def run_js(self, scenario):
        collection_ui.CollectionGuardsUiTests.run_js(self, r'''
          const offer=extra=>({ready:true,editable:true,rows:[
            {front:'Dog',quantity:2,source_row:1,notes:'Unconfirmed printing, finish and reverse face'},
            {front:'The Monarch',quantity:1,source_row:2,notes:'Unconfirmed printing, finish and reverse face'}],
            cards:3,sha256:'a'.repeat(64),source_sha256:'c'.repeat(64),problems:[],...extra});
          const preview=extra=>({ready:true,editable:true,sha256:'collection-first',title:'Fixture deck',kind:'casual',
            deck:{file:'Fixture_TST',name:'Fixture precon',code:'tst',set_name:'Fixture set',type:'Casual deck'},
            counts:{Deck:24},adds:{rows:1,cards:4},left_out:{},tokens:[{count:2,name:'Dog'},{count:1,name:'The Monarch'}],
            lists:{Deck:[{qty:4,name:'Llanowar Elves',set:'fdn',number:'227',finish:'nonfoil',card:alpha}]},
            token_import:offer(),...extra});
          const added=extra=>({collection:{added:{rows:1,cards:4}},deck:{id:'casual/fixture',title:'Fixture deck',created:true},...extra});
          const open=async(p=preview())=>{
            colCloseSheets();clear(main);state.saved=null;as('matt',MAY.admin);location.hash='#/collection';
            const made=await make();made.ctx.sheet.close();
            api=async path=>{if(path.startsWith('/api/precons/preview?'))return p;if(path.startsWith('/api/precons?'))return {decks:[]};throw Error(path);};
            const ctx=openPreconSheet(made.cv);await flush();await previewPrecon(ctx,p.deck);return ctx;
          };
          const addButton=ctx=>ctx.sheet.foot.querySelectorAll('button').find(node=>node.getAttribute('data-action')==='add');
          const textButton=(ctx,text)=>ctx.sheet.foot.querySelectorAll('button').find(node=>node.textContent===text);
        ''' + scenario)

    def test_owned_precon_link_opens_the_exact_read_only_preview(self):
        self.run_js(r'''
          const made = await make(), p = preview(), paths = [];
          made.ctx.sheet.close();
          const hash = ownedPreconHref('home', p.deck.file);
          location.hash = hash;
          api = async path => { paths.push(path); return p; };
          apiWrite = async () => { throw new Error('The link must not add copies'); };
          const params = parseHash().params;
          colOpenAsked(made.cv, params.get('open'), params.get('precon'));
          flushTimers(); await flush();
          same(paths, ['/api/precons/preview?file=Fixture_TST']);
          const ctxSheet = [...colSheets].at(-1);
          assert.equal(ctxSheet.heading.textContent, p.deck.name);
          assert.equal(ctxSheet.foot.querySelector('[data-action="add"]').textContent, `Add ${p.deck.name}`);
        ''')

    def test_preview_lists_tokens_links_to_tokens_page_and_omits_token_write_fields(self):
        self.run_js(r'''
          const ctx=await open(), calls=[];
          assert.equal(ctx.area.querySelector('input[type="checkbox"]'), null);
          assert(ctx.area.textContent.includes('2 Dog'));
          assert(ctx.area.textContent.includes('1 The Monarch'));
          const link = ctx.area.querySelector('a[href="#/tokens"]');
          assert(link && link.textContent.includes('Tokens'));
          apiWrite=async(path,body)=>{calls.push([path,body]);return added();};
          await addPrecon(ctx);
          same(calls,[['/api/precons/add',{space:'home',file:'Fixture_TST',title:'Fixture deck',sha256:'collection-first'}]]);
          assert(!('tokens' in state.saved.answer.precon));
        ''')

    def test_custom_title_and_duplicate_save_guard_remain_intact(self):
        self.run_js(r'''
          const ctx=await open(); ctx.titleInput.value='My custom precon';
          const calls=[]; let resolve;
          apiWrite=(path,body)=>{calls.push([path,body]);return new Promise(done=>resolve=done);};
          const pending=addPrecon(ctx); addPrecon(ctx); await flush();
          assert.equal(calls.length,1);
          same(calls[0],['/api/precons/add',{space:'home',file:'Fixture_TST',title:'My custom precon',sha256:'collection-first'}]);
          resolve(added()); await pending;
          assert.equal(state.saved.profile,'matt');
        ''')

    def test_read_only_preview_has_no_add_button_and_keeps_space_token_link(self):
        self.run_js(r'''
          const blocked=await open(preview({editable:false}));
          assert(!addButton(blocked));
          assert(blocked.area.querySelector('a[href="#/tokens"]'));
        ''')


if __name__ == "__main__":
    unittest.main()
