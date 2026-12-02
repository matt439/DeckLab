"""Shared printing picker recovery and exact choices in a capped catalogue."""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PrintingPickerUiTests(unittest.TestCase):
    def run_js(self, steps):
        setup = r"""
          state.profile = {id:'matt', space:'home'};
          const flush = async () => { for (let i=0;i<20;i++) await null; };
          const dialog = () => document.querySelector('dialog');
          const button = (root, name) => root.querySelectorAll('button').find(node => node.textContent.trim() === name);
          const row = (set, number, finish='nonfoil', extra={}) =>
            ({set, number, finish, set_name:'Fixture set', owned:0, on_the_way:0, ...extra});
        """
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), setup + steps, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_unclear_reply_keeps_the_picker_open_and_focus_follows_retry(self):
        self.run_js(r"""
          const requests = [];
          api=async (path, options)=>{requests.push(options);return requests.length===1 ?
            {printings:null} : {printings:[row('fdn','227')],total:1};};
          const pending=pickPrinting('Llanowar Elves');await flush();
          const retry=button(dialog(),'Try again');
          assert(retry,'an invalid answer should offer a retry');
          assert.equal(requests[0].wakeHop,false);
          retry.focus();retry.click();await flush();
          assert.equal(requests.length,2);
          const choice=dialog().querySelector('.card-tile-open');
          assert.equal(document.activeElement,choice);choice.click();
          assert.equal((await pending).number,'227');
        """)

    def test_cancel_aborts_the_read_and_ignores_late_inventory(self):
        self.run_js(r"""
          let finish, signal, sheet;
          api=(path,options)=>{signal=options.signal;return new Promise(resolve=>{finish=resolve;});};
          const pending=pickPrinting('Llanowar Elves',{onOpen: value=>{sheet=value;}});
          sheet.dismiss();
          assert(signal.aborted);assert.equal(await pending,null);
          finish({printings:[row('fdn','227','foil',{owned:5})],total:1});await flush();
          assert.equal(dialog(),null);
          assert(!document.body.textContent.includes('5 owned'));
        """)

    def test_capped_catalogue_finds_another_printing_and_returns_the_selected_finish(self):
        self.run_js(r"""
          const paths=[];
          api=async path=>{paths.push(path);return paths.length===1 ?
            {printings:[row('fdn','227')],total:3} : paths.length===2 ?
            {printings:[row('fdn','227')],total:1} :
            {printings:[row('m19','314'),row('m19','314','foil',{owned:2,aud:3})],total:2};};
          const pending=pickPrinting('Llanowar Elves');await flush();
          const lookup=dialog().querySelector('[aria-label="Set and collector number"]');
          assert(lookup);lookup.value='M19 #314';lookup.closest('form').fire('submit');await flush();
          assert.equal(paths.length,2);
          assert(paths[1].includes('set=m19'));assert(paths[1].includes('number=314'));
          assert(dialog().textContent.includes('different printing'));
          button(dialog(),'Try again').click();await flush();assert.equal(paths[2],paths[1]);
          const foil=button(dialog(),'Foil 2');assert(foil);foil.click();
          const choice=await pending;assert.equal(choice.set,'m19');assert.equal(choice.finish,'foil');
          assert.equal(choice.owned,2);assert.equal(choice.aud,3);same(choice.finish_choices,['nonfoil','foil']);
        """)

    def test_editor_can_select_an_unlisted_same_name_variant_and_view_its_details(self):
        self.run_js(r"""
          const name='Very Cryptic Command';
          const printed=(number, words)=>({name, oracle_text:words, img:'/img/ust/'+number+'/normal',
            scryfall_url:'https://scryfall.com/card/ust/'+number, type_line:'Instant'});
          const line=newLine({qty:1,name,set:'ust',number:'49a',card:printed('49a','First text.')});
          editor={lists:{Deck:[line]}};
          moveTargets=()=>[];changed=()=>{};toast=()=>{};
          const paths=[];
          api=async path=>{
            paths.push(path);
            const number=new URL(path,'http://localhost').searchParams.get('number');
            if(path.startsWith('/api/cards/printings')) return {name,printings:[row('ust',number || '49a')],total:1};
            if(path.startsWith('/api/cards/lookup')) return {card:printed(number,'Different variant text.')};
            if(path.startsWith('/api/cards/rulings')) return {available:true,rulings:[{text:'Ruling for '+number}]};
            return {basic:true};
          };
          const pending=openPrintings(line.uid);await flush();
          const input=dialog().querySelector('[aria-label="Set and collector number"]');
          assert(input,'exact lookup must also be available for short lists');
          input.value='UST 49d';input.closest('form').fire('submit');await flush();
          const result=dialog().querySelectorAll('.card-tile-open').find(node=>node.getAttribute('aria-label').includes('49d'));
          assert(result);result.click();await pending;
          assert.equal(line.number,'49d');
          assert.equal(line.card.img,'/img/ust/49d/normal');
          openCardViewer([line.card]);await flush();
          assert(viewerDom.text.textContent.includes('Different variant text.'));
          assert(!viewerDom.text.textContent.includes('First text.'));
          assert(viewerDom.text.textContent.includes('Ruling for 49d'));
          assert.equal(viewerDom.text.querySelector('.viewer-reference').querySelector('a').getAttribute('href'),
            'https://scryfall.com/card/ust/49d');
        """)

    def test_editor_printing_details_can_retry_and_a_cancelled_reply_cannot_select(self):
        self.run_js(r"""
          const name='Llanowar Elves'; let finish, request;
          api=async (path,options)=>{
            if(path.startsWith('/api/cards/printings'))return {name,printings:[row('fdn','227')],total:1};
            if(!request){request=options;return {card:{name,scryfall_url:'https://scryfall.com/card/m19/314'}};}
            request=options;return new Promise(done=>{finish=done;});
          };
          const pending=pickPrinting(name,{withCard:true});await flush();
          dialog().querySelector('.card-tile-open').click();await flush();
          assert(dialog().textContent.includes('different printing'));
          button(dialog(),'Try again').click();await flush();
          button(dialog(),'Cancel').click();
          assert(request.signal.aborted);assert.equal(await pending,null);
          finish({card:{name,scryfall_url:'https://scryfall.com/card/fdn/227'}});await flush();
          assert.equal(dialog(),null);
        """)
