"""Live viewfinder instructions follow persistent observations from the current camera."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class ScanCameraGuidanceTests(unittest.TestCase):
    def run_js(self, scenario):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + scenario)

    def test_quality_hints_need_fresh_evidence_and_clear_on_capture(self):
        self.run_js("""
          const session = {detector: {}, lastCapture: -Infinity};
          const prompt = (state, time, frame) => colScanMovementPrompt(session, state, true, false, time, frame).words;
          for (const [issue, action] of [['clipped', 'all four card edges'], ['dark', 'from the side'], ['blur', 'blurry']]) {
            session.textIssue = issue;
            assert(!prompt('steady', 0, card).includes(action));
            assert(!prompt('steady', 400).includes(action), 'A frozen preview supplies no observations');
            assert(prompt('steady', 410, card).includes(action));
            session.textIssue = null;
            assert(prompt('waiting', 500, mat).includes(action), 'One lost edge cannot flicker the hint');
            assert.match(prompt('clear', 520, card), /Move the previous card out/);
            assert(!prompt('waiting', 600, mat).includes(action));
          }
        """)

    def test_alignment_and_movement_hints_follow_the_observed_problem(self):
        self.run_js("""
          const small = [[13, 17], [27, 17], [27, 37], [13, 37]];
          const clipped = [[-1, 0], [40, 0], [40, 54], [-1, 54]];
          const skewed = [[2, 7], [24, 7], [38, 43], [16, 43]];
          for (const [state, corners, action] of [
            ['align', small, 'Move closer'], ['align', clipped, 'Move back'], ['align', skewed, 'parallel'],
            ['steady', null, 'on a table']]) {
            const session = {};
            const prompt = time => colScanMovementPrompt(session, state, false, false, time, card, corners).words;
            assert(!prompt(0).includes(action)); assert(!prompt(180).includes(action));
            if (state === 'steady') {
              assert.match(prompt(700), /Hold still/);
              assert.match(prompt(1800), /Hold still/);
              assert(prompt(2100).includes(action), 'Offer physical support for persistent movement');
            } else assert(prompt(700).includes(action));
          }
        """)

    def test_dark_scene_hint_during_an_outline_stall_and_shutter_remains_available(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let submissions = 0;
          apiWrite = async () => { submissions++; return ELVES; };
          await start(ctx);
          manualShutter(ctx.live.element);
          const status = ctx.live.element.querySelector('.col-scan-live-status');
          const dim = mat.map((_, i) => 5 + (i % 31));
          // Hold the detection state while supplying real fresh luma samples.
          // The white table or dark art with visible print each gives enough light.
          ColScanLiveDetector.prototype.advance = function() {
            this.empty = mat; this.atBackground = image === mat; return 'waiting';
          };
          await frames(mat, 12);
          assert(!status.textContent.includes('from the side'));
          await frames(card.map((v,i) => v === 205 ? 75 : i % 15 ? 10 : 170), 12);
          assert(!status.textContent.includes('from the side'));
          await frames(dim, 3);
          assert(!status.textContent.includes('from the side'));
          await frames(dim, 9);
          assert(status.textContent.includes('from the side'));
          const shutter = ctx.live.element.querySelector('.col-scan-shutter');
          assert(!shutter.hidden && !shutter.disabled); shutter.click(); await flush();
          assert.equal(submissions, 1);
        """)

    def test_opening_on_an_unreadably_dark_view_offers_help_and_recovers_as_light_returns(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let submissions = 0;
          apiWrite = async () => { submissions++; return ELVES; };
          // A low-light sensor sees only noise, with no rim to distinguish
          // the first card from the mat. Leave the camera in automatic mode.
          const dim = mat.map((_, i) => 5 + i % 9);
          image = dim;
          videos[0].videoWidth = 640; videos[0].videoHeight = 480;
          clickText(ctx.sheet.body, 'Start live camera'); await flush();
          const status = ctx.live.element.querySelector('.col-scan-live-status');
          const shutter = ctx.live.element.querySelector('.col-scan-shutter');
          await frames(dim, 3);
          assert(!status.textContent.includes('from the side'), 'Give the camera time to expose');
          // The low-light stream only delivers a fresh exposure every second tick.
          for (let i = 0; i < 13; i++) { await frames(dim, 1); await frames(dim, 1, false); }
          assert.match(status.textContent, /from the side/);
          assert(!shutter.hidden && !shutter.disabled, 'Manual capture is available with no visit to Settings');
          assert.equal(submissions, 0);
          await frames(card, 18);
          assert.equal(submissions, 1, 'Improved light is sufficient to resume auto-capture');
          assert(!status.textContent.includes('from the side'));
        """)

    def test_whole_card_inline_retry_shows_quality_and_crops_the_current_frame(self):
        self.run_js("""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit', space:'home', mode:'section', current:()=>true, finish(){}});
          apiWrite = async () => ELVES;
          await start(ctx);
          drawScanResult(ctx, GHALTA, 'Photo 1', null, 'earlier');
          const retry = retryAuditPhoto(ctx, ctx.unsure[0], false); await flush();
          const popup = ctx.live.element.querySelector('.col-scan-inline-retry');
          const video = videos[0], guide = colScanLiveCrop(video.videoWidth, video.videoHeight, true);
          const quad = shift => [[.12,.1],[.88,.1],[.88,.9],[.12,.9]].map(([u,v]) =>
            [(guide.x + v*guide.width)/video.videoWidth, (guide.y + (1-u-shift)*guide.height)/video.videoHeight]);
          let outline = quad(0);
          colOutlineFrame = () => outline;
          colLiveTextQuality = () => ({issue:'blur'});
          await frames(card, 6);
          assert.match(popup.textContent, /text stays blurry/);
          const shutter = button(popup, 'Capture card');
          assert(!shutter.disabled, 'The user can take this photo with a quality hint visible');
          // The card moves between the last guidance sample and the shutter tap.
          outline = quad(-.16);
          const expected = colOutlineStillCrop(video, guide, outline);
          assert.notDeepEqual(expected, guide);
          let captured;
          const keep = colLiveKeepStill;
          colLiveKeepStill = (target, video, crop) => { captured = crop; keep(target, video, crop); };
          shutter.click(); await retry; await flush();
          same(captured, expected);
        """)
