"""A retained photo's comparison follows its scanner draft across target switches."""
import unittest

from decklab.tests import test_collection_scan_visual_ui as visual
from decklab.tests import test_scan_camera_session_ui as camera


@unittest.skipUnless(camera.scan.NODE, "Node.js is not installed")
class ParkedComparisonTests(unittest.TestCase):
    def test_two_comparisons_settle_once_in_their_original_add_draft(self):
        for return_early in (False, True):
            with self.subTest(return_early=return_early):
                camera.ScannerModeTests.run_js(self, visual.VISUAL
                    + f"const returnEarly = {str(return_early).lower()};" + """
                  cv.data.scan = flags;
                  const session = await launch(), add = session.active, target = storage('Row 1');
                  add.live.stop();
                  const requests = [];
                  let photos = 0;
                  colScanShrink = async () => 'copy-' + ++photos;
                  apiWrite = async (path, body) => {
                    if (!path.endsWith('/printings')) return nameRead;
                    return new Promise(resolve => requests.push({photo:body.photo, resolve}));
                  };
                  await shoot(add); await shoot(add);
                  const [first, second] = add.unsure.map(entry => add.reviewPhotos.get(entry));
                  same(requests.map(r => r.photo), ['copy-1']);
                  await choose(session, target);
                  const shelf = session.active;
                  if (returnEarly) await session.selectAdd();
                  requests[0].resolve({...ranked, message:'First copy compared'}); await flush();
                  if (!returnEarly) {
                    assert.equal(requests.length, 1, 'The parked batch waits before starting another comparison.');
                    assert(!shelf.sheet.body.textContent.includes('First copy compared'));
                    await session.selectAdd();
                  }
                  await flush();
                  assert.equal(session.active, add);
                  assert.equal(first.answer?.message, 'First copy compared');
                  same(requests.map(r => r.photo), ['copy-1','copy-2']);
                  await choose(session, target); await session.selectAdd(); await flush();
                  assert.equal(requests.length, 2, 'Reopening while a comparison is active must not replay it.');
                  requests[1].resolve({...ranked, message:'Second copy compared'}); await flush();
                  assert.equal(second.answer?.message, 'Second copy compared');
                  const panel = add.result.querySelector('.col-scan-compare-photo');
                  assert.match(panel.textContent, /Second copy compared/);
                  assert(!matchingButton(panel,'Compare printings with photo').disabled);
                  same([add.unsure.length, shelf.unsure.length, add.pending.length], [2,0,0]);
                """)

    def test_another_targets_photo_waits_for_the_shared_worker(self):
        camera.ScannerModeTests.run_js(self, visual.VISUAL + """
          cv.data.scan = flags;
          const session = await launch(), add = session.active, requests = [];
          add.live.stop();
          apiWrite = async (path, body) => {
            if (!path.endsWith('/printings')) return nameRead;
            return new Promise((resolve, reject) => requests.push({body, resolve, reject}));
          };
          await shoot(add);
          await choose(session, {key:'storage/row', open:() => openAuditScan({title:'Row', mode:'section',
            instructions:'Count.', space:'home', current, scan:flags, rows:[], finish:()=>{}})});
          const shelf = session.active;
          await shoot(shelf);
          assert.equal(requests.length, 1);
          requests[0].reject(new ApiError(400, 'Retake this photo')); await flush();
          assert.equal(requests.length, 2);
          assert.equal(requests[1].body.audit, true);
          requests[1].resolve(ranked); await flush();
          assert.equal(shelf.reviewPhotos.get(shelf.unsure[0]).answer, ranked);
          await session.selectAdd(); await flush();
          const panel = add.result.querySelector('.col-scan-compare-photo');
          assert.match(panel.textContent, /Retake this photo/);
          const retry = matchingButton(panel,'Compare printings with photo');
          assert(!retry.disabled);
          retry.click(); await flush();
          assert.equal(requests.length, 3);
          assert(!requests[2].body.audit);
          requests[2].resolve(ranked); await flush();
          assert.equal(add.reviewPhotos.get(add.unsure[0]).answer, ranked);
        """)
