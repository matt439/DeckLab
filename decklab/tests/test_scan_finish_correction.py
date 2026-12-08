"""One physical copy can change finish without moving the other copies or their evidence."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui
from decklab.tests.test_collection_scan_visual_ui import VISUAL


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class AuditFinishCorrectionTests(unittest.TestCase):
    def run_js(self, test):
        scan_ui.CollectionScanUiTests.run_js(self, VISUAL + """
          const finishes = ['nonfoil', 'foil'];
          const old = {set:'c17', collector_number:'222', finish:'foil'};
          const normal = {...old, finish:'nonfoil'};
          const p = {...printed, ...old, finishes, how:'name and number'};
          const answer = {read:{name:cardName,name_exact:true,sets:['C17'],numbers:['222'],foil:true},proposals:[p]};
          const shootDeck = (ctx,source) => {
            colScanRememberCapture(ctx,source);
            drawScanResult(ctx,answer,source);
            button(ctx.result,'Foil').click();
          };
          const add = (ctx,source,finish) => { colScanRememberCapture(ctx,source);
            return addScanCard(ctx,{...p,finish,explicitFinish:true},[p],null,source); };
          const change = colScanChangeOneFinish;
        """ + test)

    def test_deck_changes_only_the_selected_source_and_retains_unchecked_copies(self):
        self.run_js("""
          const ctx=audit('deck'); shootDeck(ctx,'A'); shootDeck(ctx,'B');
          drawScanResult(ctx,nameRead,'C',null,jpeg);
          const row=ctx.pending[0], partial=ctx.retryCopies.get(row)[0];
          ctx.finishCapture={source:'A',card:row,printing:{...old}};
          same(colScanFinishOptions(ctx,row,old),finishes);
          assert.equal(change(ctx,row,old,'etched','A'),null);
          assert.equal(change(ctx,row,old,'nonfoil','C'),null);
          assert.equal(change(ctx,row,old,'nonfoil','A'),row);
          assert.equal(change(ctx,row,old,'nonfoil','A'),null);
          assert.equal(change(ctx,row,old,'nonfoil'),null,'A grouped change must not steal a numbered deck observation');
          assert.equal(row.quantity,3); same(ctx.finishCapture.printing,normal); same(ctx.lastCapture.printing,old);
          assert.equal(ctx.retryCopies.get(row)[0],partial); assert(ctx.reviewPhotos.has(partial));
          assert(colScanUndoCapture(ctx,ctx.lastCapture));
          same(row.printingSuggestions,[{...normal,quantity:1}]); assert.equal(row.quantity,2);
          assert(ctx.reviewPhotos.has(partial));
        """)

    def test_older_unnumbered_printing_can_be_corrected_independently(self):
        self.run_js("""
          const ctx=audit('deck'); shootDeck(ctx,'A'); const row=ctx.pending[0];
          row.quantity++; countDeckScanPrinting(row,old,1);
          assert.equal(change(ctx,row,old,'nonfoil'),row);
          same(ctx.lastCapture.printing,old); assert.equal(change(ctx,row,old,'nonfoil'),null);
          same(row.printingSuggestions,[{...old,quantity:1},{...normal,quantity:1}]);
          assert.equal(colScanFinishOptions(ctx,row,{...old,set:'missing'}).length,0);
        """)

    def test_deck_name_correction_retracts_the_updated_treatment(self):
        self.run_js("""
          const ctx=audit('deck'); shootDeck(ctx,'A'); shootDeck(ctx,'B');
          const row=ctx.pending[0]; ctx.finishCapture={source:'B',card:row,printing:{...old}};
          const correct=button(ctx.result,'Correct this scan');
          assert.equal(change(ctx,row,old,'nonfoil','B'),row);
          correct.click();
          same(row.printingSuggestions,[{...old,quantity:1}]);
          assert.equal(row.quantity,1); assert.equal(ctx.unsure[0].source,'B');
        """)

    def test_storage_split_merge_and_undo_preserve_the_captured_source(self):
        self.run_js("""
          const ctx=audit('section'), row=add(ctx,'A','foil'); add(ctx,'B','foil');
          ctx.finishCapture={source:'A',card:row,printing:{...old}};
          const split=change(ctx,row,old,'nonfoil');
          assert(split && split!==row); assert.equal(split.quantity,1); assert.equal(row.quantity,1);
          same(colScanStorageFinishSources(ctx,row),['B']); same(colScanStorageFinishSources(ctx,split),['A']);
          assert.equal(ctx.lastCapture.card,row); assert.equal(ctx.finishCapture.card,split);
          assert.equal(change(ctx,row,old,'nonfoil','A'),null);
          assert.equal(change(ctx,row,old,'nonfoil','B'),split);
          assert.equal(split.quantity,2); assert.equal(ctx.pending.length,1); assert.equal(ctx.lastCapture.card,split);
          same(ctx.lastCapture.printing,normal);
          assert(colScanUndoCapture(ctx,ctx.lastCapture)); assert.equal(split.quantity,1);
          same(colScanStorageFinishSources(ctx,split),['A']); assert.equal(ctx.finishCapture.card,split);
          assert.equal(change(ctx,split,normal,'foil','A'),split); same(ctx.finishCapture.printing,old);
        """)

    def test_storage_alternative_printing_follows_the_corrected_copy_and_preserves_supported_finish(self):
        self.run_js("""
          for (const explicit of [false,true]) {
            const ctx=audit('section'), row=add(ctx,'A','foil'); add(ctx,'B','foil');
            ctx.last=row; ctx.finishCapture={source:'B',card:row,printing:{...old}};
            const newEdition={...p,set:'c21',collector_number:'263',finish:'foil',explicitFinish:explicit};
            ctx.result.append(colScanChoices(ctx,[newEdition],true,[newEdition],null,'B'));
            const alternate=ctx.result.querySelector('button');
            const updated=change(ctx,row,old,'nonfoil','B'); assert(updated && updated!==row);
            alternate.click();
            same(ctx.pending.map(p=>[p.set,p.finish,p.quantity]),[['c17','foil',1],['c21',explicit ? 'foil' : 'nonfoil',1]]);
            same(colScanStorageFinishSources(ctx,row),['A']); same(colScanStorageFinishSources(ctx,ctx.pending[1]),['B']);
            ctx.sheet.close();
          }
        """)

    def test_uncatalogued_expected_finishes_are_not_offered_as_physical_corrections(self):
        self.run_js("""
          const ctx=audit('section');
          const [recorded]=sectionScanFinishes(ctx,[{...p,finishes:null,expectedFinishes:finishes}],null);
          const row=addScanCard(ctx,{...colScanProposal(recorded),finish:'foil'},[],null,'A');
          same(colScanFinishOptions(ctx,row,old),[]);
          colScanAddChoices(row,[p]); same(colScanFinishOptions(ctx,row,old),finishes);
          colScanSetQuantity(row,0,ctx);
          assert.equal(change(ctx,row,old,'nonfoil','A'),null);
        """)

    def test_group_edition_edit_merges_sources_and_refreshes_the_displayed_result(self):
        self.run_js("""
          const ctx=audit('section');
          const other={...p,set:'fdn',collector_number:'10',finish:'nonfoil'};
          const existing=addScanCard(ctx,other,[other],null,'A');
          const row=add(ctx,'B','foil'); add(ctx,'C','foil');
          ctx.feedback.result('added','Old C17 222','C',row,old);
          assert(colScanSetPrinting(ctx,row,other,true));
          same(ctx.pending.map(p=>[p.set,p.finish,p.quantity]),[['fdn','nonfoil',3]]);
          same(colScanStorageFinishSources(ctx,existing),['A','B','C']);
          assert.equal(ctx.lastCapture.card,existing); assert.equal(ctx.finishCapture.card,existing);
          assert(!ctx.feedback.outcome.textContent.includes('C17')); assert(ctx.feedback.outcome.textContent.includes('FDN 10'));
          assert(ctx.feedback.outcome.textContent.includes('Non-foil'));
          assert.equal(change(ctx,row,old,'nonfoil','C'),null); assert(colScanUndoCapture(ctx,ctx.lastCapture));
          same(colScanStorageFinishSources(ctx,existing),['A','B']); assert.equal(existing.quantity,2);
        """)
