"""Check the handoff from a live presentation to recognition, review and physical copy counts."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui
from decklab.tests.test_collection_scan_visual_ui import VISUAL

BURST = """
  const scanPath = '/api/collection/scan', comparePath = scanPath + '/printings';
  const primary = 'cHJpbWFyeQ==', alternate = 'YWx0ZXJuYXRl';
  const exact = {ok:true, space:'home', read:{name:cardName, name_exact:true, sets:['C17'], numbers:['222']},
    proposals:[proposal(cardName, 'c17', '222', 'name and number', {finishes:['nonfoil']})]};
  // The camera queue provides the two encoded frames it kept for this presentation.
  const present = (ctx, label) =>
    colScanCaptureOptions(ctx, 'grid').submit(primary, () => true, label, alternate);
"""


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class BurstCaptureHandoffTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + VISUAL + BURST + scenario)

    def test_selected_view_stays_with_its_presentation_while_the_next_copy_is_counted(self):
        self.run_js("""
          const ctx = audit('section');
          const reads = [], comparisons = [];
          let finishComparison;
          apiWrite = async (path, body) => {
            if (path === comparePath) {
              comparisons.push(body);
              return new Promise(resolve => {finishComparison = resolve;});
            }
            assert.equal(path, scanPath);
            reads.push(body);
            return reads.length === 1
              ? {...nameRead, visual:{corners}, selected_frame:'alternate'}
              : {...exact, selected_frame:'primary'};
          };
          await start(ctx);
          await present(ctx, 'Live card 1'); await flush();
          same(ctx.pending, []);
          assert.equal(ctx.unsure.length, 1);
          assert.equal(comparisons.length, 0, 'Live captures defer /api/collection/scan/printings until requested');
          matchingButton(ctx.result, 'Compare printings with photo').click(); await flush();
          assert.equal(comparisons.length, 1);
          same([comparisons[0].photo, comparisons[0].corners, comparisons[0].name], [alternate, corners, cardName]);

          await present(ctx, 'Live card 2');
          same(reads.map(b => [b.photo, b.alternate_photo, b.space, b.audit]),
            [[primary, alternate, 'home', true], [primary, alternate, 'home', true]]);
          same(ctx.pending.map(c => [c.name, c.quantity]), [[cardName, 1]]);
          assert.equal(ctx.unsure[0].source, 'Live card 1');
          finishComparison(ranked); await flush();
          clickText(ctx.live.element, 'Stop camera'); await flush();
          const row = ctx.checkList.querySelector('.col-scan-check');
          const thumbnail = row.querySelector('.col-scan-source-photo').querySelector('img');
          assert.equal(thumbnail.getAttribute('src'), 'data:image/jpeg;base64,' + alternate);
          const pickPrinting = matchingButton(row, 'C17 222');
          pickPrinting.click(); pickPrinting.click(); await flush();
          same(ctx.pending.map(c => [c.name, c.set, c.collector_number, c.quantity]), [[cardName, 'c17', '222', 2]]);
          same(ctx.unsure, []);
          assert.equal(reads.length, 2);
          assert.equal(comparisons.length, 1);
        """)

    def test_conflicting_frames_do_not_autocount_or_start_an_edition_comparison(self):
        for mode in ("intake", "deck", "section"):
            with self.subTest(mode=mode):
                self.run_js(f"const mode = '{mode}';" + """
                  const ctx = mode === 'intake' ? intake() : audit(mode);
                  const requests = [];
                  api = async () => ({name:cardName, printings:[{set:'c17', collector_number:'222', finishes:['nonfoil']}]});
                  apiWrite = async (path, body) => {
                    requests.push(path);
                    if (path === comparePath) return ranked;
                    // Even a strong individual frame can belong to the wrong physical copy.
                    return {...exact, selected_frame:'primary', frame_conflict:true};
                  };
                  await start(ctx);
                  await frames(card, 12);
                  same(requests, [scanPath]);
                  same(ctx.pending, []);
                  assert.equal(ctx.unsure.length, 1);
                  assert.strictEqual(ctx.cameraReview.entry, ctx.unsure[0]);
                  const choice = matchingButton(ctx.cameraReview.panel, cardName);
                  choice.click(); await flush();
                  if (mode !== 'deck') {
                    same(ctx.pending, []);
                    const printing = matchingButton(ctx.cameraReview.panel, 'C17 222');
                    printing.click(); printing.click(); await flush();
                  }
                  same(ctx.pending.map(c => [c.name, c.quantity]), [[cardName, 1]]);
                  same(ctx.unsure, []);
                  assert(ctx.live.active && !ctx.cameraReview);
                  await frames(card, 15);
                  assert.equal(requests.filter(path => path === scanPath).length, 1);
                """)

    def test_agreed_title_counts_once_in_a_deck_but_a_printing_disagreement_still_needs_review_elsewhere(self):
        for mode in ("deck", "section", "intake"):
            with self.subTest(mode=mode):
                self.run_js(f"const mode = '{mode}';" + """
                  const ctx = mode === 'intake' ? intake() : audit(mode);
                  const message = 'Both frames read Sol Ring. Check the printing and finish on this copy.';
                  api = async () => ({name:cardName, printings:[{set:'c21', collector_number:'263', finishes:['nonfoil','foil']}]});
                  apiWrite = async path => {
                    assert.equal(path, scanPath);
                    return {ok:true, space:'home', selected_frame:'primary', frame_conflict:true, agreed_name:cardName,
                      message, read:{name:null, name_exact:false, sets:[], numbers:[], foil:false},
                      proposals:['c17','c21'].map((s,i) => proposal(cardName,s,i ? '263' : '222','name',
                        {finishes:['nonfoil','foil']}))};
                  };
                  await start(ctx);
                  await frames(card, 12);
                  if (mode === 'deck') {
                    same(ctx.pending, [{name:cardName, quantity:1}]);
                    same(ctx.unsure, []);
                    assert(!ctx.cameraReview, 'An optional printing does not interrupt a deck name count');
                    const outcome = ctx.feedback.indicators.querySelector('.col-scan-outcome');
                    assert.equal(outcome.dataset.state, 'partial');
                    assert(outcome.textContent.includes('Counted Sol Ring'));
                    assert(outcome.textContent.includes('disagree on the printing'));
                  } else {
                    same(ctx.pending, []);
                    assert.equal(ctx.unsure.length, 1);
                    assert.equal(ctx.unsure[0].message, message);
                    assert.strictEqual(ctx.cameraReview.entry, ctx.unsure[0]);
                    const edition = matchingButton(ctx.cameraReview.panel, 'C21 263');
                    edition.click();
                    const finish = button(ctx.cameraReview.panel, 'Foil');
                    finish.click(); finish.click(); await flush();
                    same(ctx.pending.map(c => [c.name,c.set,c.finish,c.quantity]), [[cardName,'c21','foil',1]]);
                    same(ctx.unsure, []);
                  }
                """)

    def test_copy_that_exceeds_the_intake_limit_keeps_its_selected_photo_for_review(self):
        self.run_js("""
          const ctx = intake();
          apiWrite = async () => ({...exact, selected_frame:'alternate'});
          const existing = addScanCard(ctx, exact.proposals[0]);
          const quantity = pick(ctx, 'Copies of ' + cardName);
          quantity.value = '999'; quantity.fire('change');
          assert.equal(existing.quantity, 999);
          await start(ctx);
          await present(ctx, 'Live card 1'); await flush();
          assert.equal(ctx.unsure.length, 1);
          assert(ctx.unsure[0].message.includes('999'));
          clickText(ctx.live.element, 'Stop camera'); await flush();
          const row = ctx.checkList.querySelector('.col-scan-check');
          assert(row.textContent.includes('Live card 1'));
          const thumbnail = row.querySelector('.col-scan-source-photo').querySelector('img');
          assert.equal(thumbnail.getAttribute('src'), 'data:image/jpeg;base64,' + alternate);
          same(ctx.pending.map(c => [c.name, c.quantity]), [[cardName, 999]]);
        """)

    def test_one_photo_upload_still_accepts_an_original_single_frame_response(self):
        self.run_js("""
          const ctx = intake(), requests = [];
          apiWrite = async (path, body) => {requests.push([path, body]); return exact;};
          await shoot(ctx);
          same(requests, [[scanPath, {photo:jpeg, space:'home'}]]);
          same(ctx.pending.map(c => [c.name, c.quantity]), [[cardName, 1]]);
          same(ctx.unsure, []);
        """)
