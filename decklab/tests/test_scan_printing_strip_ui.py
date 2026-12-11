"""Choosing a live scan's edition and finish from its camera strip."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class PrintingStripTests(unittest.TestCase):
    def run_js(self, scenario):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + """
          as('matt', MAY.admin);
          const ctx = openAuditScan({mode:'section', scan:{available:true}, space:'home',
            title:'Check this section', rows:[], current:() => true, finish() {}});
          const name = 'Sol Ring';
          const printing = (number, finishes = ['nonfoil','foil']) => ({set:'c17', set_name:'Commander 2017',
            collector_number:String(number), finishes, img_small:'/img/c17/' + number + '/small'});
          const readName = {ok:true, space:'home', read:{name, name_exact:true}, proposals:[
            proposal(name,'c17','5','name',{...printing(5), finish:''}),
            proposal(name,'c17','1','name',{...printing(1), finish:''})]};
          apiWrite = async path => { assert.equal(path, '/api/collection/scan'); return readName; };
          const strip = () => ctx.cameraReview.panel.querySelector('.col-scan-printing-strip');
          const edition = number => strip().querySelector('[aria-label="Choose Commander 2017 · C17 ' + number + '"]');
          const copies = () => ctx.pending.map(row => [row.collector_number,row.finish,row.quantity]);
        """ + scenario)

    def test_scroll_choices_include_catalogue_editions_and_select_one_physical_finish(self):
        self.run_js("""
          let reply;
          api = path => {
            assert.equal(path, '/api/printings?name=Sol%20Ring');
            return new Promise(resolve => { reply = resolve; });
          };
          await start(ctx); await frames(card, 12);
          assert.equal(strip().getAttribute('aria-label'), 'Printings of Sol Ring');
          assert.equal(strip().querySelectorAll('button').length, 2, 'OCR choices precede the catalogue response');
          assert(edition(5) && edition(1));
          const all = Array.from({length:27}, (_, i) => printing(i + 1));
          reply({name, printings:all}); await flush();
          assert.equal(strip().querySelectorAll('button').length, 27, 'Each paper edition appears once');
          const late = edition(27);
          assert.equal(late.querySelector('img').getAttribute('src'), all[26].img_small);
          late.click(); await flush();
          same(copies(), []);
          assert.equal(ctx.unsure.length, 1, 'The selected edition still needs a physical finish');
          const finishes = ctx.cameraReview.panel.querySelector('[aria-label="Choose finish"]');
          assert(button(finishes, 'Non-foil') && button(finishes, 'Foil'));
          const foil = button(finishes, 'Foil');
          foil.click(); await flush();
          same(copies(), [['27','foil',1]]);
          assert(!ctx.cameraReview && ctx.live.active);
          await frames(mat, 8); await frames(card, 12);
          assert.equal(ctx.cameraReview.entry.source, 'Live card 2');
          late.click(); foil.click();
          same(copies(), [['27','foil',1]]);
          assert.equal(ctx.unsure.length, 1, 'Detached controls cannot resolve another physical copy');
        """)

    def test_single_finish_edition_can_count_before_the_complete_catalogue_arrives(self):
        self.run_js("""
          let reply;
          api = () => new Promise(resolve => { reply = resolve; });
          readName.proposals[0].finishes = ['etched'];
          await start(ctx); await frames(card, 12);
          edition(5).click(); await flush();
          same(copies(), [['5','etched',1]]);
          assert(!ctx.cameraReview && ctx.live.active);
          reply({name, printings:[printing(5),printing(9)]}); await flush();
          assert(!ctx.cameraReview, 'A late catalogue response cannot reopen a completed scan');
          same(copies(), [['5','etched',1]]);
        """)

    def test_unknown_finish_waits_for_verified_catalogue_data(self):
        self.run_js("""
          const replies = [];
          api = () => new Promise((resolve, reject) => { replies.push({resolve, reject}); });
          Object.assign(readName.proposals[0], {finishes:[], finish:'nonfoil'});
          await start(ctx); await frames(card, 12);
          edition(5).click(); await flush();
          const finishes = () => ctx.cameraReview.panel.querySelector('[aria-label="Choose finish"]');
          const noFinish = () => assert(!button(finishes(), 'Non-foil') && !button(finishes(), 'Foil'));
          noFinish();
          replies[0].reject(Error('Catalogue temporarily unavailable')); await flush();
          noFinish();
          button(finishes(), 'Retry finish lookup').click();
          replies[1].resolve({name, printings:[printing(1)]}); await flush();
          noFinish();
          same(copies(), []);
          assert.equal(ctx.unsure.length, 1);
          button(finishes(), 'Retry finish lookup').click();
          replies[2].resolve({name, printings:[printing(5, ['foil'])]}); await flush();
          same(copies(), [['5','foil',1]]);
          assert(!ctx.cameraReview && ctx.live.active);
        """)

    def test_pending_tile_lookup_preserves_a_name_correction(self):
        self.run_js("""
          let reply;
          api = () => new Promise(resolve => { reply=resolve; });
          readName.proposals[0].finishes=[];
          await start(ctx); await frames(card,12);
          const panel = ctx.cameraReview.panel;
          edition(5).click(); await flush();
          button(panel,'Change card name').click();
          ctx.name.value='Darksteel Ingot';
          reply({name,printings:[printing(5,['foil'])]}); await flush();
          same(copies(),[]); assert.equal(ctx.unsure.length,1);
          assert(!ctx.typed.hidden); assert.equal(ctx.name.value,'Darksteel Ingot');
          assert(button(panel.querySelector('[aria-label="Choose finish"]'),'Foil'));
        """)

    def test_recorded_finish_can_be_checked_against_the_catalogue_after_selecting_a_tile(self):
        self.run_js("""
          ctx.audit.rows.push({...readName.proposals[0],finish:'nonfoil'});
          readName.proposals[0].finishes=[];
          api = async () => ({name,printings:[]});
          await start(ctx); await frames(card,12);
          edition(5).click();
          const finishes = ctx.cameraReview.panel.querySelector('[aria-label="Choose finish"]');
          assert(button(finishes,'Confirm recorded finish · Non-foil'));
          api = async () => ({name,printings:[printing(5,['foil'])]});
          button(finishes,'Retry finish lookup').click(); await flush();
          same(copies(),[['5','foil',1]]); assert(!ctx.cameraReview && !ctx.unsure.length);
        """)
