"""Low-contrast camera scenes seen by the live outline and presentation detectors."""

import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan
from decklab.tests import test_scan_handheld_capture as handheld


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class OutlineExposureTests(unittest.TestCase):
    def test_visible_card_with_title_outside_the_central_guide_reaches_recognition(self):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + handheld.SCENE + """
          assert(colLiveInGuide([[2,-2],[38,-2],[38,58],[2,58]]),
            'Both long sides cross the guide while the wider search sees the ends');
          assert(!colLiveInGuide([[43,8],[71,8],[71,47],[43,47]]), 'Card entirely beside the guide');
          const guide = colScanLiveCrop(1280, 720);
          const captures = [], keep = colLiveKeepStill;
          colLiveKeepStill = (canvas, video, crop) => { captures.push(crop); keep(canvas,video,crop); };
          // The top 11% lies outside the guide on the landscape phone.
          await observe(heldCard(0, -.26), 18);
          assert.equal(submissions,1);
          assert.equal(ctx.pending[0].quantity,1);
          assert(captures.length && captures.every(crop => crop.x <= guide.x - .11 * guide.width));
        """)

    def test_faint_sloping_rim_survives_washout_and_a_local_reflection(self):
        scan.CollectionScanUiTests.run_js(self, """
          const w = 100, h = 140;
          const corners = [[20,18],[78,23],[72,104],[14,99]];
          function inside(x, y) {
            return corners.every(([ax, ay], i) => {
              const [bx, by] = corners[(i+1)%4];
              return (bx-ax)*(y-ay) >= (by-ay)*(x-ax);
            });
          }
          for (const [light, glare] of [[25,false],[200,false],[25,true]]) {
            const frame = Uint8Array.from({length:w*h}, (_,i) => {
              const x = i%w, y = Math.floor(i/w);
              let v = light + (inside(x,y) ? 0 : 14) + (i*97%3);
              if (inside(x-4,y-4) && inside(x+4,y+4) && inside(x,y))
                v += ((x+2*y)%11<4 ? 8 : 3);
              if (glare && Math.abs(y-.4*x-39)<4) v = 240;
              return v;
            });
            const found = colOutlineCorners(frame,w,h);
            assert(found && found.every(([x,y],i) => Math.hypot(x-corners[i][0],y-corners[i][1])<4),
              'Measured outer rim under ' + JSON.stringify({light,glare,found}));
          }
        """)

    def test_dim_surface_detail_does_not_trigger_a_capture(self):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + """
          const w = 40, h = 56;
          const scenes = [
            (x,y) => 22 + (x+y)%3,
            (x,y) => 20 + (x>>2)%2*14 + (y%3),
            (x,y) => 18 + ((x>>2)+(y>>2))%2*16,
            (x,y) => 23 + Math.floor(x/4) + Math.floor(y/5),
            (x,y) => 22 + ((x*7 + y*19 + x*y)%17),
            (x,y) => (Math.abs(y-.5*x-14)<2 ? 145 : 28) + x%3,
          ];
          for (const render of scenes) {
            const frame = Uint8Array.from({length:w*h},(_,i) => render(i%w,Math.floor(i/w)));
            assert.equal(colOutlineCorners(frame,w,h),null);
            const detector = new ColScanLiveDetector();
            detector.reset();
            for (let i=0; i<14; i++) assert.notEqual(detector.advance(frame,now+=90),'capture');
          }
        """)

    def test_subtle_card_on_the_learned_mat_counts_once_per_presentation(self):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + """
          const empty = mat.map((_,i) => 39 + i%3);
          const faint = empty.map((v,i) => {
            const x=i%40, y=Math.floor(i/40);
            if (x<5 || x>32 || y<8 || y>47) return v;
            if (x<8 || x>29 || y<11 || y>44) return 24;
            return 27 + (x+2*y)%7;
          });
          assert(colLivePlainFrame(faint), 'A legitimate card fits within the plain-surface threshold');
          assert(colLiveDifference(faint,empty).fraction < .10, 'Most changed pixels fall below the old gate');
          function count(detector,frame,n) {
            let hits = 0;
            for (let i=0; i<n; ++i) if (detector.advance(frame,now+=90)==='capture') hits++;
            return hits;
          }
          for (const withMat of [false,true]) {
            const detector = new ColScanLiveDetector();
            detector.reset();
            if (withMat) { assert.equal(count(detector,empty,12),0); assert(detector.empty); }
            assert.equal(count(detector,faint,24),1);
            assert.equal(count(detector,empty,16),0);
            assert.equal(count(detector,faint,24),1);
          }
        """)
