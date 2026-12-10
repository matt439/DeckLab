"""A scan's import preview and uncertain save follow the reviewed draft through Back."""
import unittest

from decklab.tests import test_scan_camera_session_ui as camera


@unittest.skipUnless(camera.scan.NODE, "Node.js is not installed")
class ScanImportDraftTests(unittest.TestCase):
    def run_js(self, scenario):
        camera.ScannerModeTests.run_js(self, """
          const session = await launch(), draft = session.active, printing = ELVES.proposals[0];
          draft.live.stop();
          addScanCard(draft, printing);
          const csvOne = colScanCsv(draft.pending);
          function preview(text, repeats = []) {
            const count = text === csvOne ? 1 : 2;
            return {token:'preview-' + count, sha256:'s1', adds:{rows:1, cards:count},
              rows:[printing], problems:[], repeat_imports:repeats,
              scan_changes:[{...printing, before_quantity:0, after_quantity:count, changed_fields:[]}]};
          }
        """ + scenario)

    def test_back_and_edit_cannot_submit_a_previous_preview_or_double_submit_the_new_one(self):
        self.run_js("""
          const writes = [], reads = [];
          let finish;
          apiWrite = (path, body) => {
            if (path.endsWith('/preview')) { reads.push(body.text); return Promise.resolve(preview(body.text)); }
            writes.push(body); return new Promise(resolve => { finish = resolve; });
          };
          const first = reviewScan(draft); await flush();
          const oldButton = foot(first, 'import');
          foot(first, 'back').click();
          addScanCard(draft, printing);
          const edited = reviewScan(draft); await flush();
          oldButton.fire('click'); await applyImport(first, false);
          assert.equal(writes.length, 0);
          const replaced = foot(edited, 'import');
          await previewImport(edited, edited.source.filename, edited.source.text);
          replaced.fire('click');
          assert.equal(writes.length, 0);
          foot(edited, 'import').click(); await applyImport(edited, false);
          assert.equal(writes.length, 1);
          same(writes[0], {space:'home',token:'preview-2',sha256:'s1'});
          same(reads, [csvOne, colScanCsv(draft.pending), colScanCsv(draft.pending)]);
          finish({ok:true, sha256:'s2', added:{cards:2, rows:1}}); await flush();
        """)

    def test_changed_underlying_observations_require_another_review(self):
        self.run_js("""
          let writes = 0;
          apiWrite = async (path, body) => {
            if (path.endsWith('/preview')) return preview(body.text);
            writes++;
          };
          const form = reviewScan(draft); await flush();
          addScanCard(draft, printing);
          foot(form,'import').click(); await flush();
          assert.equal(writes, 0);
          assert.equal(foot(form,'import'), null);
          assert.match(form.message.textContent, /scanned list changed/);
          foot(form,'back').click();
          assert.equal(session.active.pending[0].quantity, 2);
        """)

    def test_after_an_uncertain_save_an_edited_batch_checks_the_submitted_csv_first(self):
        for matched in (True, False):
            with self.subTest(matched=matched):
                self.run_js(f"const matched = {str(matched).lower()};" + """
                  const reads = [];
                  let writes = 0;
                  apiWrite = async (path, body) => {
                    if (path.endsWith('/preview')) {
                      reads.push(body.text);
                      return preview(body.text, writes && body.text === csvOne && matched
                        ? [{name:'earlier.csv', imported_at:'2026-12-10'}] : []);
                    }
                    writes++;
                    if (matched) return {ok:true, sha256:'s2', added:{cards:7, rows:1}};
                    throw new TypeError('Connection closed');
                  };
                  const first = reviewScan(draft); await flush(); await applyImport(first,false);
                  foot(first,'back').click();
                  addScanCard(draft, printing);
                  const next = reviewScan(draft); await flush();
                  assert.equal(writes, 1);
                  if (matched) {
                    same(reads, [csvOne,csvOne]);
                    assert.equal(foot(next,'import'), null);
                    assert.match(next.message.textContent, /new matching upload/);
                  } else {
                    same(reads, [csvOne,csvOne,colScanCsv(draft.pending)]);
                    assert.equal(foot(next,'import').textContent, 'Add 2 copies to collection');
                  }
                """)

    def test_collection_change_between_history_and_edited_preview_requires_a_fresh_check(self):
        self.run_js("""
          const reads = [];
          let writes = 0;
          apiWrite = async (path, body) => {
            if (path.endsWith('/apply')) { writes++; throw new ApiError(0, 'Disconnected'); }
            reads.push(body.text);
            return {...preview(body.text), sha256:reads.length < 3 ? 's1' : 's2'};
          };
          const first = reviewScan(draft); await flush(); await applyImport(first,false);
          foot(first,'back').click();
          addScanCard(draft, printing);
          const editedCsv = colScanCsv(draft.pending), next = reviewScan(draft); await flush();
          assert.equal(foot(next,'import'), null);
          assert.match(next.message.textContent, /collection changed/);
          button(next.sheet.foot,'Check import history').click(); await flush();
          same(reads, [csvOne, csvOne, editedCsv, csvOne, editedCsv]);
          assert.equal(foot(next,'import').textContent, 'Add 2 copies to collection');
          assert.equal(writes, 1);
        """)

    def test_a_matching_submission_stays_blocked_across_back_until_the_batch_finishes(self):
        self.run_js("""
          const reads = [];
          let writes = 0;
          apiWrite = async (path, body) => {
            if (path.endsWith('/apply')) { writes++; throw new ApiError(0, 'Disconnected'); }
            reads.push(body.text);
            return preview(body.text, writes && body.text === csvOne ? [{name:'matched.csv'}] : []);
          };
          await choose(session, storage('Row 1')); const parked = session.active;
          addScanCard(parked, printing);
          await session.selectAdd(); await flush(); draft.live.stop();
          let form = reviewScan(draft); await flush(); await applyImport(form, false);
          for (let i = 0; i < 2; i++) {
            foot(form, 'back').click(); form = reviewScan(draft); await flush();
            assert.match(form.message.textContent, /new matching upload/);
            assert.equal(foot(form, 'import'), null); await applyImport(form, false);
          }
          foot(form, 'back').click(); addScanCard(draft, printing);
          form = reviewScan(draft); await flush();
          assert.equal(foot(form, 'import'), null);
          button(form.sheet.foot,'My edited list contains only additional copies').click(); await flush();
          assert.equal(foot(form, 'import').textContent,'Add 2 copies to collection');
          foot(form, 'back').click();
          const quantity = pick(draft, 'Copies of Llanowar Elves');
          quantity.value = '1'; quantity.fire('change');
          form = reviewScan(draft); await flush();
          assert.equal(foot(form,'import'), null);
          button(form.sheet.foot,'Finish this Add batch').click(); await flush();
          assert.equal(session.active, parked);
          await session.selectAdd(); await flush();
          assert.equal(session.active.pending.length, 0);
          assert.equal(writes, 1);
          assert.equal(reads.length, 3);
        """)
