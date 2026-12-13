"""A stopped camera's accepted read and the parked drafts have distinct discard scopes."""
import unittest

from decklab.tests import test_scan_camera_session_ui as sessions


@unittest.skipUnless(sessions.scan.NODE, "Node.js is not installed")
class ScanDiscardScopeTests(unittest.TestCase):
    run_js = sessions.ScannerModeTests.run_js

    def test_close_or_discard_the_current_target_during_a_read(self):
        for action in ("keep", "batch", "all"):
            with self.subTest(action=action):
                self.run_js(f"const action = '{action}';" + """
                  const session = await launch(), add = session.active;
                  addScanCard(add, ELVES.proposals[0]);
                  const target = storage('Row 2');
                  await choose(session, target);
                  const audit = session.active;
                  let settleRead;
                  apiWrite = () => new Promise(resolve => { settleRead = resolve; });
                  await frames(card, 12);
                  assert.equal(typeof settleRead, 'function');
                  button(audit.live.element, 'Stop camera').click();
                  assert(audit.live.draining);
                  if (action === 'batch') button(audit.sheet.foot, 'Close this batch').click();
                  else audit.sheet.dialog.querySelector('.sheet-close').click();
                  assert(audit.sheet.confirmingDiscard());
                  const question = audit.sheet.dialog;
                  assert.match(question.textContent, /still processing/);
                  if (action === 'batch') {
                    assert.match(audit.sheet.heading.textContent, /Row 2/);
                    button(question, 'Discard this batch').click();
                  } else {
                    assert.equal(audit.sheet.heading.textContent, 'Discard all scan batches?');
                    assert.match(question.textContent, /Add new cards, Row 2/);
                    button(question, action === 'keep' ? 'Keep scanning' : 'Discard all batches').click();
                  }
                  settleRead(GHALTA); await flush();
                  if (action === 'all') {
                    assert(add.sheet.closed && audit.sheet.closed && !question.isConnected);
                    assert.equal(audit.unsure.length, 0);
                  } else if (action === 'batch') {
                    assert.equal(session.active, add);
                    assert.equal(add.pending[0].quantity, 1);
                    assert(audit.sheet.closed);
                    assert.equal(audit.unsure.length, 0);
                    await choose(session, target);
                    assert.notEqual(session.active, audit);
                    assert.equal(session.active.unsure.length, 0);
                    assert.equal(session.active.pending.length, 0);
                  } else {
                    assert.equal(session.active, audit);
                    assert.deepEqual(audit.unsure.map(entry => entry.source), ['Live card 1']);
                    await session.selectAdd(); await flush();
                    assert.equal(add.pending[0].quantity, 1);
                  }
                  assert.equal(finishes.length, 0);
                """)

    def test_empty_target_names_parked_work_and_can_close_on_its_own(self):
        self.run_js("""
          const session = await launch(), add = session.active;
          addScanCard(add, ELVES.proposals[0]); add.live.stop();
          await choose(session, storage('Empty section'));
          const empty = session.active;
          empty.sheet.dismiss();
          assert.equal(empty.sheet.heading.textContent, 'Discard all scan batches?');
          assert(empty.sheet.dialog.textContent.includes('unsaved cards and counts from Add new cards.'));
          const staleDiscard = button(empty.sheet.dialog, 'Discard all batches');
          button(empty.sheet.dialog, 'Keep scanning').click();
          button(empty.sheet.foot, 'Close this batch').click();
          staleDiscard.click();
          assert(empty.sheet.closed && !add.sheet.closed);
          assert.equal(session.active, add);
          assert.equal(add.pending[0].quantity, 1);
        """)

    def test_a_single_photo_can_settle_while_its_discard_question_is_open(self):
        self.run_js("""
          const session = await launch(), add = session.active;
          add.live.stop();
          let answer;
          apiWrite = () => new Promise(resolve => { answer = resolve; });
          const read = scanPhoto(add, {name:'elves.jpg'}); await flush();
          foot(add, 'cancel').click();
          const keep = button(add.sheet.dialog, 'Keep scanning');
          assert(keep && add.sheet.confirmingDiscard());
          answer(ELVES); await read;
          assert(add.sheet.confirmingDiscard());
          keep.click();
          assert(!add.sheet.confirmingDiscard());
          assert.equal(add.pending[0].quantity, 1);
          assert.equal(add.unsure.length, 0);
        """)

    def test_decline_options_apply_sheet_confirm_danger_button_and_return_to_review(self):
        self.run_js("""
          const session = await launch(), add = session.active;
          addScanCard(add, ELVES.proposals[0]); add.live.stop();
          await choose(session, storage('Row 1'));
          const audit = session.active;
          audit.live.stop();
          audit.auditReview = true;

          // Reviewing defaults retain label to Return to review and toggles sheet-confirm cleanly.
          addScanCard(audit, ELVES.proposals[0]);
          audit.sheet.beforeDismiss({title: 'Discard Row 1?', discardLabel: 'Discard this batch'});
          assert(audit.sheet.dialog.classList.contains('sheet-confirm'));
          const back = button(audit.sheet.dialog, 'Return to review');
          const discard = button(audit.sheet.dialog, 'Discard this batch');
          assert(back && back.matches('.btn-primary'));
          assert(discard && discard.matches('.btn-danger'));
          back.click();
          assert(!audit.sheet.dialog.classList.contains('sheet-confirm'));

          // cameraSession.discardBatch(ctx, opts) supports explicit Decline copy even on an empty batch.
          audit.pending.length = 0;
          session.discardBatch(audit, {title: 'Decline this audit?', body: 'No counts or changes will be saved.',
            retainLabel: 'Return to review', discardLabel: 'Decline and discard'});
          assert(audit.sheet.dialog.classList.contains('sheet-confirm'));
          assert.equal(audit.sheet.heading.textContent, 'Decline this audit?');
          assert(audit.sheet.dialog.textContent.includes('No counts or changes will be saved.'));
          const decline = button(audit.sheet.dialog, 'Decline and discard');
          assert(decline && decline.matches('.btn-danger'));
          decline.click();
          assert(audit.sheet.closed);
          assert.equal(session.active, add);
          assert(!add.sheet.dialog.classList.contains('sheet-confirm'));
        """)
