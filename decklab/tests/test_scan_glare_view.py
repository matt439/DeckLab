"""The live reflection markers stay with the corresponding text on the camera preview."""
import unittest

from decklab.tests import test_scan_tilt_ui as tilt


@unittest.skipUnless(tilt.scan.NODE, "Node.js is not installed")
class GlareViewTests(unittest.TestCase):
    def run_js(self, scenario):
        tilt.ScanTiltTests.run_js(self, """
          const title = {field:'title',corners:[[.12,.09],[.28,.09],[.28,.13],[.12,.13]]};
          const symbol = {field:'symbol',corners:[[.76,.67],[.8,.67],[.8,.72],[.76,.72]]};
          const collector = {field:'collector',corners:[[.13,.88],[.25,.88],[.25,.92],[.13,.92]]};
          let regions = [], sequence = 0;
          colLiveTextQuality = () => ({score:10,hash:++sequence,title:5,footer:5,issue:'',glareRegions:regions});
          const overlayOf = host => host.querySelector('.col-scan-glare-overlay');
          const fieldOf = (overlay, field) => overlay.querySelector('[data-field="' + field + '"]');
        """ + scenario)

    def test_live_shows_current_fields_and_clears_them_on_capture_and_stop(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await start(ctx);
          manualShutter(ctx.live.element);
          const overlay = overlayOf(ctx.live.element), status = ctx.live.element.querySelector('.col-scan-live-status');
          regions = [title,symbol,collector];
          await frames(card,1);
          assert(overlay.hidden,'A transient glint has no outline');
          await frames(card,2);
          assert(!overlay.hidden);
          assert.match(status.textContent,/Glare over the name, set symbol area and collector text/);
          assert.equal(fieldOf(overlay,'title').querySelector('polygon').getAttribute('points'),
            '120,90 280,90 280,130 120,130');
          regions = [symbol];
          await frames(card,1);
          assert(fieldOf(overlay,'title').hidden && fieldOf(overlay,'collector').hidden);
          assert.match(status.textContent,/Glare over the set symbol area/);
          assert.equal(ctx.pending.length,0);
          assert(!button(ctx.live.element,'Capture card').disabled);
          await frames(card,18);
          assert(overlay.hidden && !status.textContent.includes('Glare'));
          assert.equal(ctx.pending[0].quantity,1,'The existing time limit permits a capture despite persistent glare');
          await frames(mat,20); regions=[collector]; await frames(card,3);
          assert(!overlay.hidden);
          regions=[]; await frames(card,2);
          assert(overlay.hidden && !status.textContent.includes('Glare'));
          assert.equal(ctx.pending[0].quantity,2,'A clean frame releases the quality hold');
          ctx.live.stop(); assert(overlay.hidden);
        """)

    def test_tilt_retry_uses_only_fresh_measurements_and_clears_on_cancel(self):
        self.run_js("""
          for (const live of [true,false]) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = live ? openScanSheet(draw()) : openAuditScan({...target,mode:'section'});
            regions = [];
            apiWrite = async () => reading(['FDN'],[]);
            if (live) { await start(ctx); await frames(card,12); }
            else await shoot(ctx);
            tiltButton(ctx).click(); await flush();
            const controls = live ? ctx.live.element.querySelector('.col-scan-inline-retry') :
              [...document.querySelectorAll('dialog[open]')].at(-1);
            if (!live) { clickText(controls,'Start live camera'); await flush(); }
            const overlay = overlayOf(live ? ctx.live.element : controls);
            const guide = colScanLiveCrop(1280,720,true);
            colOutlineFrame = () => [[.1,.1],[.9,.1],[.9,.9],[.1,.9]].map(([u,v]) =>
              [(guide.x+v*guide.width)/1280,(guide.y+(1-u)*guide.height)/720]);
            regions = [collector];
            await frames(card,7);
            assert(!overlay.hidden && !fieldOf(overlay,'collector').hidden);
            assert.match(controls.textContent,/Glare over the collector text/);
            assert(!button(controls,'Capture tilted card').disabled);
            await frames(card,15,false);
            assert(overlay.hidden && !controls.textContent.includes('Glare over'));
            await frames(card,6); assert(!overlay.hidden);
            clickText(controls,'Cancel retry'); await flush();
            assert(overlay.hidden);
            ctx.sheet.close();
          }
        """)
