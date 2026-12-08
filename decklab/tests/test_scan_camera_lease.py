"""Physical camera ownership across pending permission, mode switches and disconnects."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class ScannerCameraLeaseTests(unittest.TestCase):
    def run_js(self, code):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + """
          const lease = createScannerCameraLease();
          const automatic = {video:{facingMode:{ideal:'environment'}}};
        """ + code)

    def test_late_permission_stops_hardware_only_after_the_last_owner_releases(self):
        self.run_js("""
          let grant, openings = 0;
          const devices = {getUserMedia:() => { openings++; return new Promise(resolve => { grant=resolve; }); }};
          const first = lease.acquire(devices, automatic);
          const afterHandoff = lease.hold();
          first.release();
          const next = lease.acquire(devices, automatic);
          afterHandoff();
          assert.equal(openings, 1);
          grant(hardware.stream);
          assert.equal(await next.promise, hardware.stream);
          assert.equal(hardware.track.stops, 0);
          first.release();
          next.release();
          next.release();
          assert.equal(hardware.track.stops, 1);
          const lateDevice = trackFixture();
          const closing = lease.acquire(devices, automatic);
          closing.release();
          grant(lateDevice.stream);
          await closing.promise;
          assert.equal(lateDevice.track.stops, 1);
        """)

    def test_retry_after_denial_device_change_and_disconnection(self):
        self.run_js("""
          let deny;
          const refused = lease.acquire({getUserMedia:() => new Promise((_, reject) => { deny=reject; })}, automatic);
          deny(Error('Permission denied'));
          await assert.rejects(refused.promise);
          const grants = [hardware, trackFixture(), trackFixture()];
          let openings = 0;
          const devices = {getUserMedia:async () => grants[openings++].stream};
          const back = lease.acquire(devices, automatic);
          await back.promise;
          refused.release();
          const front = lease.acquire(devices, {video:{deviceId:{exact:'front'}}});
          await front.promise;
          back.release();
          assert.equal(hardware.track.stops, 1);
          const handoff = lease.acquire(devices, automatic);
          assert.equal(await handoff.promise, grants[1].stream);
          grants[1].track.readyState = 'ended';
          const reconnected = lease.acquire(devices, automatic);
          assert.equal(await reconnected.promise, grants[2].stream);
          assert.equal(openings, 3);
          front.release(); handoff.release(); reconnected.release();
          assert.deepEqual(grants.map(device => device.track.stops), [1,1,1]);
        """)
