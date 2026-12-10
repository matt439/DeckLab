"""Grouped deck edits identify the physical copies used in the box section handoff."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class GroupedScanQuantityTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, """
          const name = ELVES.proposals[0].name;
          const sectionRows = [{physical:{kind:'card',name,quantity:1}}], handoffs = [];
          draw();
          const ctx = startBoxSectionScan('Deck',sectionRows,{space:'home',deckTitle:'Test deck',
            scan:{available:true},current:()=>true,reviewInCamera:true,maxExtras:10,
            useCount:(quantities,extra,printings)=>handoffs.push({quantities,extra,printings})});
          const read = (p, source) => drawScanResult(ctx,{read:{name,name_exact:true,sets:[p.set],numbers:[p.collector_number]},
            proposals:[{...p,how:'name and number',finishes:['nonfoil']}]},source);
          const edit = count => {
            const input=pick(ctx, 'Copies of ' + name); input.value=String(count); input.fire('change');
          };
          const finish = () => foot(ctx,'finish').click();
          const editions = row => row.printingSuggestions.map(p=>[p.set,p.collector_number,p.finish,p.quantity]);
        """ + scenario)

    def test_quantity_reduction_selects_a_capture_and_hands_off_the_survivor(self):
        self.run_js("""
          read(ELVES.proposals[0],'Photo 1'); read(ELVES.proposals[1],'Photo 2');
          edit(1); finish(); assert(!ctx.auditReview);
          const picker=pick(ctx,'Copy of ' + name + ' to remove');
          same(options(picker),['Choose a copy','Photo 1 · FDN 227 · Non-foil','Photo 2 · M19 314 · Non-foil']);
          assert.equal(ctx.pending[0].quantity,2); assert.equal(editions(ctx.pending[0]).length,2);
          button(picker.parentNode,'Cancel').click(); assert.equal(ctx.pending[0].quantity,2);
          edit(1);
          const selected=pick(ctx,'Copy of ' + name + ' to remove');
          selected.value='0'; selected.fire('change');
          const remove=button(selected.parentNode,'Remove selected copy'); remove.click(); remove.click();
          assert.equal(ctx.pending[0].quantity,1); assert(!ctx.list.textContent.includes('1 × FDN 227'));
          assert(ctx.list.textContent.includes('1 × M19 314'));
          finish(); foot(ctx,'save-audit').click();
          same(handoffs.map(h=>[h.quantities,h.extra,editions(h.printings[0])]),[[[1],[],[['m19','314','nonfoil',1]]]]);
        """)

    def test_hand_total_and_multi_copy_selection_keep_numbered_copies_separate(self):
        self.run_js("""
          read(ELVES.proposals[0],'Photo 1'); read(ELVES.proposals[1],'Photo 2');
          edit(6); edit(2);
          const panel = ctx.list.querySelector('[data-scan-removal]');
          const apply = button(panel,'Remove selected copies');
          panel.querySelector('[aria-label="Copies to remove from Photo 1 · FDN 227 · Non-foil"]').value='1';
          apply.click(); assert.equal(ctx.pending[0].quantity,6);
          panel.querySelector('[aria-label="Copies to remove from Hand count · Printing unrecorded"]').value='3';
          apply.click(); assert.equal(ctx.pending[0].quantity,2);
          same(editions(ctx.pending[0]),[['m19','314','nonfoil',1]]);
          same(colScanReductionOptions(ctx,ctx.pending[0]).map(o=>[o.label,o.quantity]),
            [['Photo 2 · M19 314 · Non-foil',1],['Hand count · Printing unrecorded',1]]);
          finish(); foot(ctx,'save-audit').click();
          same(handoffs.map(h=>[h.quantities,h.extra,editions(h.printings[0])]),[[[2],[],[['m19','314','nonfoil',1]]]]);
        """)
