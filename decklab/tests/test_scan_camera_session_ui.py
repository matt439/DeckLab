"""Changing the camera's purpose keeps each physical stack and its outstanding reads together."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class ScannerModeTests(unittest.TestCase):
    def run_js(self, code):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + """
          const cv = draw(), viewer = state.profile, route = routeToken;
          const current = () => cv.root.isConnected && state.profile === viewer && routeToken === route;
          let starts = 0;
          navigator.mediaDevices.getUserMedia = async () => { starts++; return hardware.stream; };
          const finishes = [];
          const storage = id => ({key:'storage/' + id, label:id, open:() =>
            openAuditScan({title:id, mode:'section', instructions:'Count this section.', space:'home',
              current, scan:{available:true}, finish:cards => finishes.push({id, cards})})});
          async function launch() {
            const session = openScanCamera({space:'home', current, initialMode:'add', cv});
            await flush();
            return session;
          }
          async function choose(session, target) {
            session.chooseAudit();
            await flush();
            await session.choose(target);
            await flush();
          }
        """ + code)

    def test_add_is_selected_while_the_collection_is_loading(self):
        self.run_js("""
          let loaded;
          loadScannerAddView = () => new Promise(resolve => { loaded = resolve; });
          const session = openScanCamera({space:'home', current});
          await flush();
          assert.equal(starts, 1, 'Open the camera before the collection lookup finishes.');
          const selected = () => session.active.modeButtons.querySelector('[aria-pressed="true"]').textContent;
          assert.equal(selected(), 'Add');
          loaded(cv);
          await flush();
          assert.equal(selected(), 'Add');
          assert.equal(starts, 1);
          session.active.sheet.close();
        """)

    def test_pending_recognition_stays_with_add_while_selecting_storage(self):
        self.run_js("""
          const calls = [];
          let finishFirst;
          apiWrite = (path) => {
            calls.push(path);
            assert.equal(path, '/api/collection/scan');
            return calls.length === 1 ? new Promise(resolve => { finishFirst=resolve; }) : Promise.resolve(GHALTA);
          };
          const session = await launch(), add = session.active;
          await frames(card, 12);
          assert.equal(typeof finishFirst, 'function');
          await frames(mat, 8); await frames(card, 12);
          assert.equal(calls.length, 1, 'Second image is queued behind the first read.');
          session.chooseAudit();
          await flush();
          const switching = session.choose(storage('Row 1'));
          await flush();
          assert.equal(hardware.track.stops, 0);
          finishFirst(ELVES);
          await switching; await flush();
          const audit = session.active;
          assert.equal(audit.audit.mode, 'section');
          assert.equal(audit.pending.length, 0);
          assert.equal(audit.unsure.length, 0);
          assert.equal(calls.length, 2, 'Both images queued in Add were recognized.');
          await session.selectAdd(); await flush();
          assert.deepEqual(session.active.pending.map(row => [row.name, row.quantity]), [['Llanowar Elves', 1]]);
          assert.equal(session.active.unsure.length, 1, 'The ambiguous printing also follows its batch.');
          assert.equal(finishes.length, 0);
          assert.equal(starts, 1);
          assert.equal(hardware.track.stops, 0);
        """)

    def test_target_picker_owns_the_next_action_until_the_collector_returns(self):
        self.run_js("""
          const session = await launch(), add = session.active;
          add.live.stop();
          addScanCard(add, ELVES.proposals[0]);
          const reviewButton = foot(add, 'review');
          let requests = 0;
          apiWrite = async () => { requests++; return ELVES; };
          session.chooseAudit();
          await flush();
          reviewButton.click();
          assert.equal(reviewScan(add), null);
          await scanPhoto(add, {});
          await add.live.start();
          assert(!add.live.active);
          assert.equal(requests, 0);
          assert.equal(add.pending[0].quantity, 1);

          button(add.sheet.dialog.querySelector('.scan-target-panel'), 'Cancel').click();
          await scanPhoto(add, {});
          assert.equal(requests, 1);
          assert.equal(add.pending[0].quantity, 2);
        """)

    def test_selecting_a_target_releases_the_pinned_copy_and_drains_its_queued_reads(self):
        self.run_js("""
          const session = await launch(), add = session.active;
          let reads = 0, finishSecond;
          apiWrite = async () => ++reads === 2 ? new Promise(done => finishSecond = done) : ELVES;
          const copy = async () => { await frames(mat, 6); await frames(card, 12); };
          await copy(); await copy(); await copy();
          assert.equal(reads, 2);
          const toggle = add.feedback.latestToggle;
          toggle.click();
          assert.equal(toggle.dataset.source, 'Live card 1');
          await choose(session, storage('Row 1'));
          assert.equal(session.active, add);
          finishSecond(GHALTA); await flush();
          assert.equal(reads, 3);
          assert.equal(session.active.audit.mode, 'section');
          assert.equal(session.active.pending.length, 0);
          await session.selectAdd(); await flush();
          assert.equal(session.active, add);
          assert.equal(add.pending[0].quantity, 2);
          assert.deepEqual(add.unsure.map(entry => entry.source), ['Live card 2']);
          assert.equal(starts, 1);
        """)

    def test_staying_in_the_same_batch_after_target_selection_opens_a_deferred_prompt(self):
        for action in ("cancel", "same target"):
            with self.subTest(action=action):
                self.run_js(f"const action = '{action}';" + """
                  let finishRead;
                  apiWrite = () => new Promise(resolve => { finishRead = resolve; });
                  const session = await launch(), target = storage('Row 1');
                  if (action === 'same target') await choose(session, target);
                  const batch = session.active;
                  await frames(card, 12);
                  assert.equal(typeof finishRead, 'function');
                  session.chooseAudit(); await flush();
                  finishRead(GHALTA); await flush();
                  assert(session.choosing && !batch.cameraReview);
                  assert.equal(batch.unsure[0].source, 'Live card 1');
                  if (action === 'cancel') {
                    button(batch.sheet.dialog.querySelector('.scan-target-panel'), 'Cancel').click();
                  } else await session.choose(target);
                  await flush();
                  assert.equal(session.active, batch);
                  assert.strictEqual(batch.cameraReview?.entry, batch.unsure[0]);
                  assert(batch.cameraReview.panel);
                  assert.equal(starts, 1);
                  assert.equal(hardware.track.stops, 0);
                """)

    def test_backgrounding_during_collection_or_audit_lookup_keeps_the_result(self):
        self.run_js("""
          let loaded;
          loadScannerAddView = () => new Promise(resolve => { loaded = resolve; });
          const session = openScanCamera({space:'home', current});
          await flush();
          document.hidden = true; document.fire('visibilitychange');
          loaded(cv); await flush();
          document.hidden = false; document.fire('visibilitychange'); await flush();
          assert.equal(session.active.sessionKey, 'add');
          assert(!session.active.live.active);
          session.chooseAudit(); await flush();
          const panel = session.active.sheet.dialog.querySelector('.scan-target-panel');
          api = () => new Promise(resolve => { loaded = resolve; });
          panel.querySelector('[aria-label="Storage section"]').click();
          document.hidden = true; document.fire('visibilitychange');
          loaded({space:'home', can_audit:true, sections:[]}); await flush();
          document.hidden = false; document.fire('visibilitychange'); await flush();
          assert.match(panel.textContent, /No storage sections are available/);
          assert.equal(starts, 1, 'Resolving a lookup cannot reopen backgrounded camera hardware.');
        """)

    def test_two_storage_targets_and_an_add_batch_reopen_with_distinct_counts(self):
        self.run_js("""
          const session = await launch(), one = storage('Row 1'), two = storage('Row 2');
          const printing = ELVES.proposals[0];
          apiWrite = async path => { throw Error('Switching modes wrote to ' + path); };
          addScanCard(session.active, printing);
          await choose(session, one);
          addScanCard(session.active, printing); addScanCard(session.active, printing);
          await choose(session, two);
          assert.equal(session.active.pending.length, 0);
          addScanCard(session.active, printing); addScanCard(session.active, printing); addScanCard(session.active, printing);
          await choose(session, one);
          assert.deepEqual(session.active.pending.map(row => row.quantity), [2]);
          await session.selectAdd(); await flush();
          assert.deepEqual(session.active.pending.map(row => row.quantity), [1]);
          await choose(session, two);
          assert.deepEqual(session.active.pending.map(row => row.quantity), [3]);
          assert.equal(finishes.length, 0);
          assert.equal(starts, 1, 'The same permitted camera covers the whole scanning session.');
        """)

    def test_parked_name_lookup_preserves_input_and_can_be_retried(self):
        self.run_js("""
          const session = await launch(), add = session.active;
          add.live.stop();
          const normalApi = api, lookups = [];
          api = (path, ...args) => path.startsWith('/api/printings?')
            ? new Promise(resolve => lookups.push(resolve)) : normalApi(path, ...args);
          const name = 'Llanowar Elves';
          const printing = {set:'fdn', collector_number:'227', finishes:['nonfoil']};
          add.name.value = name;
          const first = findScanName(add);
          assert.equal(lookups.length, 1);
          await choose(session, storage('Row 1'));
          await session.selectAdd(); await flush();
          assert.equal(session.active, add);
          assert.equal(add.name.value, name);
          assert(!add.message.textContent.includes('Finding'));
          assert.equal(add.nameRequest, null);
          lookups[0]({name, printings:[printing]});
          await first;
          assert.equal(add.result.querySelector('button'), null, 'A parked lookup must not change the restored form.');
          const second = findScanName(add);
          lookups[1]({name, printings:[printing]});
          await second;
          assert(add.result.querySelector('.col-scan-pick'));
        """)

    def test_switching_and_finishing_manual_batches_keeps_the_camera_stopped(self):
        self.run_js("""
          navigator.mediaDevices.getUserMedia = async () => { starts++; return trackFixture().stream; };
          const session = await launch(), add = session.active;
          add.live.stop();
          await choose(session, storage('Row 1'));
          const audit = session.active;
          assert.equal(audit.audit.mode, 'section');
          assert(!audit.live.active);
          addScanCard(audit, ELVES.proposals[0]);
          await session.selectAdd(); await flush();
          assert.equal(session.active, add);
          assert(!add.live.active);
          session.savedImport(add);
          await flush();
          assert.equal(session.active, audit);
          assert(!audit.live.active);
          assert.equal(starts, 1, 'Manual batches must not request the camera again.');
        """)

    def test_returning_to_add_requires_another_presentation_before_counting_the_same_card(self):
        self.run_js("""
          const session = await launch(), reads = [];
          apiWrite = async path => { reads.push(path); return ELVES; };
          await frames(card, 18);
          assert.equal(session.active.pending[0].quantity, 1);
          await choose(session, storage('Row 1'));
          await frames(card, 18);
          assert.equal(session.active.unsure.length, 1, 'A new target reads the first card and asks for its finish.');
          assert(session.active.unsure[0].needsFinish);
          assert.strictEqual(session.active.cameraReview.entry, session.active.unsure[0]);
          foot(session.active, 'camera').click(); await flush();
          await session.selectAdd(); await flush();
          await frames(card, 18);
          assert.equal(session.active.pending[0].quantity, 1, 'Returning to Add does not duplicate its held card.');
          await frames(mat, 12); await frames(card, 18);
          assert.equal(session.active.pending[0].quantity, 2);
          same(reads, Array(3).fill('/api/collection/scan'));
        """)

    def test_add_import_back_save_and_uncertain_recovery_keep_the_parked_audit(self):
        self.run_js("""
          const session = await launch(), printing = ELVES.proposals[0];
          const reloads = [];
          colReload = (view, words) => reloads.push([view.space, words]);
          addScanCard(session.active, printing);
          await choose(session, storage('Row 1'));
          const audit = session.active;
          addScanCard(audit, printing); addScanCard(audit, printing);
          await session.selectAdd(); await flush();
          const add = session.active;
          add.live.stop();
          let applies = 0;
          apiWrite = async (path, body) => {
            if (path === '/api/collection/import/preview') {
              assert(body.scanned && body.space === 'home');
              return {token:'preview-1', sha256:'s1', adds:{rows:1, cards:1}, rows:[printing], problems:[],
                scan_changes:[{...printing, before_quantity:0, after_quantity:1, changed_fields:[]}],
                repeat_imports:applies > 1 ? [{name:'matched.csv', imported_at:'2026-12-08T12:00:00Z'}] : []};
            }
            assert.equal(path, '/api/collection/import/apply');
            if (++applies > 1) throw new ApiError(0, 'Disconnected');
            return {ok:true, sha256:'s2', added:{cards:1, rows:1}};
          };
          let form = reviewScan(add); await flush();
          form.sheet.dialog.querySelector('.sheet-close').click();
          assert.equal(session.active, add); assert.equal(add.pending[0].quantity,1);
          form = reviewScan(add); await flush();
          form.sheet.foot.querySelector('[data-action="back"]').click();
          assert.equal(session.active, add);
          assert.equal(add.pending[0].quantity,1); assert.equal(applies,0);
          await choose(session, storage('Row 1'));
          assert.equal(session.active, audit); assert.equal(audit.pending[0].quantity,2);
          await session.selectAdd(); await flush();
          form = reviewScan(add); await flush();
          await applyImport(form, false);
          assert.equal(applies,1);
          assert.equal(session.active,audit); assert.equal(audit.pending[0].quantity,2);
          await session.selectAdd(); await flush();
          assert.equal(session.active.pending.length,0, 'The successful import consumes only Add');

          // A new batch loses its confirmation response while the same audit is still parked.
          const next = session.active;
          addScanCard(next, printing); next.live.stop();
          form = reviewScan(next); await flush();
          await applyImport(form, false);
          button(form.sheet.foot,'Check import history').click(); await flush();
          const link = form.area.querySelector('a[target="_blank"]');
          assert.equal(link.getAttribute('href'),'#/collection');
          assert.equal(form.sheet.foot.querySelector('[data-action="import"]'), null);
          form.sheet.foot.querySelector('[data-action="back"]').click();
          assert.equal(session.active, next); assert.equal(next.pending[0].quantity,1);
          await choose(session, storage('Row 1'));
          assert.equal(session.active, audit); assert.equal(audit.pending[0].quantity,2);
          assert.equal(applies,2,'Checking import history must not resubmit a batch');
          assert.equal(reloads.length, 0, 'Refreshing early would dismiss the audit');
          audit.sheet.dismiss(); await flush();
          button(audit.sheet.dialog, 'Discard all batches').click(); await flush();
          assert.equal(reloads.length, 1, 'Closing the camera refreshes the underlying collection');
          assert.equal(reloads[0][0], 'home');
          assert.match(reloads[0][1], /Imported 1 card/);
        """)

    def test_a_late_read_cannot_reopen_a_target_for_a_departed_viewer(self):
        self.run_js("""
          let finishRead, opened = 0, writes = 0;
          apiWrite = async path => {
            assert.equal(path, '/api/collection/scan');
            writes++; return new Promise(resolve => { finishRead=resolve; });
          };
          const session = await launch();
          await frames(card, 12);
          assert.equal(typeof finishRead, 'function');
          session.chooseAudit(); await flush();
          const target = storage('Row 1');
          const switching = session.choose({...target, open:() => { opened++; return target.open(); }});
          state.profile = PROFILES[1];
          routeToken++;
          colCloseSheets();
          finishRead(ELVES); await switching; await flush();
          assert.equal(opened, 0);
          assert.equal(document.querySelectorAll('dialog').length, 0);
          assert.equal(hardware.track.stops, 1);
          assert.equal(writes, 1, 'Only the original recognition request was sent.');
          assert.equal(finishes.length, 0);
        """)

    def test_handoff_tracks_physical_removal_even_when_the_last_scan_was_undone(self):
        self.run_js("""
          const session = await launch(), other = storage('Row 1');
          apiWrite = async () => ELVES;
          await frames(card, 18);
          const add = session.active;
          assert(colScanUndoCapture(add, add.lastCapture));
          await choose(session, other);
          await session.selectAdd(); await flush(); await frames(card, 18);
          assert.equal(session.active.pending.length, 0, 'Returning does not reinstate an undone card still in view.');
          await frames(mat, 16); await frames(card, 18);
          assert.equal(session.active.pending[0].quantity, 1);
          await frames(mat, 16);  // Physically remove it before switching.
          await choose(session, other);
          await session.selectAdd(); await flush(); await frames(card, 18);
          assert.equal(session.active.pending[0].quantity, 2, 'An already-cleared viewfinder accepts the next card.');
        """)

    def test_dismissing_an_empty_target_still_protects_a_staged_add_batch(self):
        self.run_js("""
          const session = await launch();
          addScanCard(session.active, ELVES.proposals[0]);
          await choose(session, storage('Empty section'));
          const ctx = session.active;
          assert.equal(ctx.pending.length, 0);
          ctx.sheet.dismiss(); await flush();
          assert(!ctx.sheet.closed);
          const keep = button(ctx.sheet.dialog, 'Keep scanning');
          assert(keep, 'Leaving an empty mode must still account for the parked new acquisition.');
          keep.click(); await flush();
          await session.selectAdd(); await flush();
          assert.deepEqual(session.active.pending.map(row => [row.name, row.quantity]), [['Llanowar Elves', 1]]);
          assert.equal(finishes.length, 0);
        """)

    def test_losing_add_permission_drops_its_late_result_but_keeps_audit_available(self):
        self.run_js("""
          const session = await launch(), add = session.active;
          let finish;
          apiWrite = async path => {
            assert.equal(path, '/api/collection/scan');
            return new Promise(resolve => { finish=resolve; });
          };
          await frames(card, 18);
          assert.equal(typeof finish, 'function');
          state.may = {...MAY.admin, spaces:[], audit_spaces:['home']};
          finish(ELVES); await flush();
          assert.deepEqual(add.pending, []);
          assert.equal(add.unsure.length, 0);
          await choose(session, storage('Row 1'));
          assert.equal(session.active.audit.mode, 'section');
          await session.selectAdd(); await flush();
          assert.equal(session.active.audit.mode, 'section');
          assert.equal(finishes.length, 0);
        """)

    def test_late_camera_permission_cannot_replace_a_reopened_sessions_stream(self):
        self.run_js("""
          const requests = [];
          navigator.mediaDevices.getUserMedia = () => new Promise(resolve => requests.push(resolve));
          const first = await launch();
          assert.equal(requests.length, 1);
          colCloseSheets();
          const next = await launch(), secondCamera = trackFixture();
          assert.equal(requests.length, 2);
          requests[1](secondCamera.stream); await flush();
          requests[0](hardware.stream); await flush();
          assert.equal(hardware.track.stops, 1);
          assert.equal(secondCamera.track.stops, 0);
          assert(next.active.live.active);
          assert(!first.active?.live?.active);
          colCloseSheets();
          assert.equal(secondCamera.track.stops, 1);
        """)

    def test_dismiss_after_losing_edit_access_protects_the_parked_audit(self):
        self.run_js("""
          const session = await launch();
          await choose(session, storage('Row 1'));
          const audit = session.active;
          addScanCard(audit, ELVES.proposals[0]);
          await session.selectAdd(); await flush();
          const add = session.active;
          state.may = {...MAY.admin, spaces:[], audit_spaces:['home']};
          add.sheet.dismiss(); await flush();
          assert(add.sheet.dialog.isConnected);
          assert.equal(session.active, audit);
          assert(!audit.live.active, 'Dismissing a sheet should not reopen the camera.');
          button(audit.sheet.dialog, 'Keep scanning').click(); await flush();
          assert.equal(audit.pending[0].quantity, 1);
        """)

    def test_add_target_badge_empty_boxes_section_loading_title_and_problem_actions(self):
        self.run_js("""
          const session = await launch(), add = session.active;
          const badge = add.live.targetSlot.querySelector('.scan-target-badge');
          assert(badge && badge.textContent === 'Add to collection');
          const task = add.sheet.heading.parentNode.querySelector('.col-scan-task');
          assert(task && task.textContent === 'Adding to home collection');
          add.live.stop();
          assert(!add.live.targetSlot.querySelector('.scan-target-badge'));

          // Target picker uses emptyBox for empty decks/storage and section-specific title while loading.
          session.chooseAudit(); await flush();
          const panel = add.sheet.dialog.querySelector('.scan-target-panel');
          api = async () => ({decks: []});
          panel.querySelector('[aria-label="Deck box"]').click(); await flush();
          assert(panel.querySelector('.empty'), 'Empty deck list uses emptyBox');
          button(panel, 'Back').click();
          let finishDetail;
          api = path => path.includes('section=s1')
            ? new Promise(resolve => { finishDetail = resolve; })
            : Promise.resolve({space: 'home', can_audit: true, sections: [
              {id: 's1', label: 'Green creatures', place: 'Row 1', colour: 'G', quantity: 10, auditable: true}]});
          panel.querySelector('[aria-label="Storage section"]').click(); await flush();
          panel.querySelector('[aria-label="Row 1 · Green creatures"]').click();
          assert.equal(panel.querySelector('h3').textContent, 'Opening Row 1 · Green creatures');
          finishDetail({space: 'home', can_audit: false, section: {id: 's1', auditable: false}}); await flush();
          button(panel, 'Back').click(); await flush();
          button(panel, 'Cancel').click();

          // Target open failure wraps recovery buttons in .actions.
          session.choose({key: 'broken', label: 'Broken', open: () => null});
          await flush();
          const errPanel = add.sheet.dialog.querySelector('.scan-target-panel');
          const actions = errPanel.querySelector('.actions');
          assert(actions && button(actions, 'Close'));
        """)
