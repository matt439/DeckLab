"""Synthetic handheld presentations through the live camera's capture and recognition queue."""

import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class AutomaticStartupTests(unittest.TestCase):
    def run_detector(self, scenario):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + """
          const detector = new ColScanLiveDetector();
          detector.reset();
          function present(frame, count) {
            let captures = 0;
            for (let i=0; i<count; ++i) {
              now += 90;
              if (detector.advance(frame,now) === 'capture') captures++;
            }
            return captures;
          }
          const stripes = mat.map((_,i) => Math.floor((i % 40) / 3) % 2 ? 175 : 86);
        """ + scenario)

    def test_first_observation_can_be_a_card_and_rotation_does_not_repeat_it(self):
        self.run_detector("""
          assert.equal(present(card,20),1);
          assert(detector.latched);
          assert(!detector.empty);
          detector.reset();
          detector.latch();  // Same copy, but its old coordinates no longer apply.
          assert.equal(present(card,18),0);
          assert.equal(present(stripes,16),0);
          assert.equal(present(card,20),1);
          assert.equal(present(card,20),0);
        """)

    def test_weak_border_can_be_measured_against_the_learned_patterned_surface(self):
        self.run_detector("""
          assert.equal(present(stripes,4),0);
          assert(detector.empty);
          // A print with vertical lines the same colour as the mat has no steady
          // signed border. Both sides of its silhouette appear in the changed pixels.
          const weak = stripes.map((v,i) => {
            const x=i%40,y=Math.floor(i/40);
            return x>=6 && x<34 && y>=8 && y<48 ? 261-v : v;
          });
          assert(!colLiveCardCorners(weak));
          assert.equal(present(weak,12),1);
          assert.equal(present(stripes,4),0);
          assert.equal(present(weak,12),1);
          assert.equal(present(stripes,4),0);
          assert.equal(present(stripes.map(v => 261-v),14),0,'A changed play surface is not a card');
        """)

    def test_a_previously_clear_textured_background_rearms_the_shutter_after_focus_changes(self):
        self.run_detector("""
          detector.reset(mat, true);
          // A light wall over a dark patterned table. Refocusing reveals the
          // grain on the table without changing the overall scene.
          function background(sharp, offset = 0) {
            return mat.map((_, i) => {
              const x = i % 40 + offset, y = Math.floor(i / 40);
              if (y < 17) return 230;
              const shade = x < 23 ? 160 : 185;
              return shade + ((x + y) % 2 ? sharp : 0);
            });
          }
          const soft = background(6), clear = background(28, 1);
          assert(!colLiveMayBeOccupied(soft));
          assert(colLiveMayBeOccupied(clear));
          assert.equal(present(card, 12), 1);
          assert.equal(present(soft, 20), 0);
          assert(!detector.latched, 'The first removal establishes this empty scene');
          assert.equal(present(card, 12), 1);
          const unfamiliar = clear.map(value => 255 - value);
          assert.equal(present(unfamiliar, 20), 0);
          assert(detector.latched, 'Unrecognized occupied-looking scenery could be the same partly visible card');
          assert.equal(present(clear, 2), 0);
          detector.interrupt();
          now += 5000;  // The scanner paused while a review was open.
          assert.equal(present(card, 12), 0, 'A brief glimpse cannot count the same card twice');
          assert.equal(present(clear, 20), 0);
          assert.equal(present(card, 12), 1, 'The next copy should not need a manual capture');
          assert.equal(present(card, 20), 0);
        """)

    def test_return_from_review_requires_repeated_bare_views_of_the_known_surface(self):
        self.run_detector("""
          detector.reset(mat, true);
          detector.verifiedSurface = colLiveSurfaceSignature(stripes);
          const edge = [[1,4],[38,4],[38,52],[1,52]];
          function observe(rim) {
            return detector.advance(stripes, now += 90, rim ? edge : null);
          }
          detector.latch();
          for (let i = 0; i < 18; i++) assert.equal(observe(true), 'clear');
          assert.equal(observe(false), 'clear', 'One missed border cannot establish a removal');
          for (let i = 0; i < 8; i++) assert.equal(observe(true), 'clear');
          assert.equal(observe(false), 'clear', 'Two isolated misses cannot establish a removal either');
          detector.latch();
          for (const rim of [false, false, false, true, true, true]) assert.equal(observe(rim), 'clear');
          assert.equal(observe(false), 'waiting', 'A background edge can flicker inside the observation window');
          assert.equal(present(card, 12), 1);
        """)

    def test_a_rectangular_scene_must_be_framed_for_the_whole_card(self):
        self.run_detector("""
          const filled = mat.map((_,i) => (Math.floor(i/40)+i) % 2 ? 60 : 160);
          const oversized = [[-1,-1],[41,-1],[41,58],[-1,58]];
          for (let i=0; i<15; i++)
            assert.equal(detector.advance(filled,now+=90,oversized),'align');
          assert(!colLiveInGuide([[5,5],[24,5],[37,42],[18,42]]),'Strong sideways shear');
          assert(colLiveInGuide([[6,-1],[30,-1],[32,38],[6,36]]),'A single edge can cross the guide');
        """)

    def test_momentary_edge_loss_keeps_the_current_physical_instruction(self):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + """
          let phase = 'waiting';
          ColScanLiveDetector.prototype.advance = () => phase;
          const live = colScanLive({isCurrent:()=>true, canScan:()=>true, canCapture:()=>true,
            interrupted(){}, captureError(){}, submit(){}, feedback:{unlock(){}, capture(){}}});
          document.body.append(live.element); await live.start(); await frames(mat, 2);
          const status = live.element.querySelector('.col-scan-live-status');
          const placement = status.textContent;
          assert.match(placement, /Place a card inside the corners, top to the left/);
          for (const alignment of ['align', 'waiting', 'align', 'waiting']) {
            phase = alignment; await frames(mat, 1);
            assert.equal(status.textContent, placement, 'A single noisy frame cannot change the instruction');
          }
          phase = 'align'; await frames(mat, 4);
          assert.match(status.textContent, /Fit all four card edges/);
          phase = 'steady'; await frames(mat, 1);
          phase = 'waiting'; await frames(mat, 2);
          assert.match(status.textContent, /Hold still/);
          assert.equal(status.dataset.state, 'steady');
          await frames(mat, 4);
          assert.equal(status.textContent, placement, 'Persistent loss returns to the placement prompt');
          live.stop();
        """)

    def test_tracking_an_unsteady_card_preserves_its_art_and_rejects_a_different_card(self):
        self.run_detector("""
          function exposure(dx, other) {
            const corners=[[5+dx,7],[34+dx,7],[34+dx,48],[5+dx,48]];
            const frame=Uint8Array.from(mat,(_,i)=>{
              const x=i%40-dx, y=Math.floor(i/40);
              if (x<5 || x>34 || y<7 || y>48) return 205;
              if (x<7 || x>32 || y<9 || y>46) return 22;
              const dark=(Math.floor(x/5)+Math.floor(y/9))%2===0;
              return dark!==other ? 45 : 186;
            });
            return detector.advance(frame,now+=90,corners);
          }
          detector.reset(mat,true,true);
          for (let i=0; i<10; i++)
            assert.notEqual(exposure(i%2 ? 2 : -2, Boolean(i%2)),'capture',
              'Crossing the guide with another card cannot form one burst');
          detector.reset(mat,true,true);
          const states=Array.from({length:12},(_,i)=>exposure(i%2 ? 2 : -2,false));
          assert.equal(states.filter(s=>s==='capture').length,1,
            'The same exposed card moves 10% of the guide width between frames');
        """)

    def test_aligned_interior_handles_slightly_clipped_outer_corners(self):
        self.run_detector("""
          const clipped = [[-1.5, -2.0], [40.5, -1.5], [40.5, 56.5], [-1.5, 56.0]];
          assert(colLiveAlignedInterior(card, clipped), 'Interior 84% is in-frame even when outer rim extends slightly past guide');
          const farOutside = [[-25, -25], [10, -25], [10, 20], [-25, 20]];
          assert.equal(colLiveAlignedInterior(card, farOutside), null);
        """)

    def test_verified_handheld_surface_unlatches_faster_than_unfamiliar_background(self):
        self.run_detector("""
          const surface = mat.map((_, i) => Math.floor(i / 40) < 17 ? 230 : i % 40 < 23 ? 160 : 185);
          detector.reset(mat, true);
          assert.equal(present(card, 12), 1);
          for (let i = 0; i < 11; i++) detector.advance(surface, now += 90);
          assert(!detector.latched, 'First removal verifies surface after 900ms');
          assert.equal(present(card, 12), 1);
          assert.equal(detector.advance(surface, now += 90), 'clear');
          assert.equal(detector.advance(surface, now += 90), 'clear');
          assert.equal(detector.advance(surface, now += 90), 'clear');
          assert.equal(detector.advance(surface, now += 90), 'waiting', 'Verified surface releases after 4 frames (270ms)');
          assert.equal(present(card, 12), 1);
          const unfamiliar = surface.map(v => 255 - v);
          for (let i = 0; i < 9; i++) assert.equal(detector.advance(unfamiliar, now += 90), 'clear');
          assert(detector.latched, 'Unfamiliar textured background still stays latched');
        """)

    def test_ae_luminance_drift_and_prior_surface_unlatch_fast_without_weakening_unfamiliar_guard(self):
        self.run_detector("""
          // A textured room background whose exposure rebounds by +40 luma after card removal.
          const base = mat.map((_, i) => Math.floor(i / 40) < 17 ? 205 : i % 40 < 23 ? 135 : 165);
          const brightened = base.map(v => Math.min(255, v + 40));
          const sig = colLiveSurfaceSignature(base);
          assert(colLiveReturnedToSurface(brightened, sig),
            'Pure AE luminance shift (+40) with matching pattern must still match verifiedSurface');
          const inverted = base.map(v => 255 - v);
          assert(!colLiveReturnedToSurface(inverted, sig), 'Inverted surface must not match');

          // Card 1 verifies base (900ms); Card 2 rebounds +40 AE and unlatches fast (270ms),
          // confirming base into priorSurface; Card 3 pivots to an unfamiliar pose (900ms);
          // Card 4 returns to base and unlatches fast (270ms) via priorSurface;
          // Card 5 over an unfamiliar inverted surface still stays latched.
          detector.reset(mat, true);
          assert.equal(present(card, 12), 1);
          for (let i = 0; i < 11; i++) detector.advance(base, now += 90);
          assert(!detector.latched, 'First removal verifies base surface');
          assert.equal(present(card, 12), 1);
          for (let i = 0; i < 3; i++) assert.equal(detector.advance(brightened, now += 90), 'clear');
          assert.equal(detector.advance(brightened, now += 90), 'waiting',
            'AE +40 luminance drift unlatches in 270ms and promotes confirmed surface to priorSurface');
          assert.equal(present(card, 12), 1);
          const shiftedPose = mat.map((_, i) => (i % 40) < 20 ? 195 : 115);
          for (let i = 0; i < 11; i++) detector.advance(shiftedPose, now += 90);
          assert(!detector.latched, 'Pivoted pose unlatches after 900ms while preserving confirmed priorSurface');
          assert.equal(present(card, 12), 1);
          for (let i = 0; i < 3; i++) assert.equal(detector.advance(base, now += 90), 'clear');
          assert.equal(detector.advance(base, now += 90), 'waiting',
            'Returning to original background after one pivoted card unlatches in 270ms');
          assert.equal(present(card, 12), 1);
          for (let i = 0; i < 9; i++) assert.equal(detector.advance(inverted, now += 90), 'clear');
          assert(detector.latched, 'Unfamiliar textured background still stays latched');
        """)

    def test_two_step_box_downscale_averages_high_res_blocks(self):
        self.run_detector("""
          const sample = {width: 40, height: 56, toDataURL() { return ''; }, getContext() { throw Error('should use _down'); }};
          const createNode = document.createElement;
          document.createElement = tag => {
            const node = createNode(tag);
            if (tag === 'canvas') {
              node.getContext = () => ({
                setTransform() {}, drawImage() {}, resetTransform() {},
                getImageData(_, __, w, h) {
                  assert.equal(w, 160);
                  assert.equal(h, 224);
                  const data = new Uint8ClampedArray(w * h * 4);
                  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
                    const v = ((x % 4) < 2) ? 200 : 100;
                    const k = (y * w + x) * 4;
                    data[k] = data[k + 1] = data[k + 2] = v; data[k + 3] = 255;
                  }
                  return {data};
                },
              });
            }
            return node;
          };
          const out = colLiveSample(sample, {videoWidth: 2160, videoHeight: 3840}, {x: 0, y: 0, width: 1900, height: 2655, sideways: false});
          assert.equal(out.length, 40 * 56);
          assert(out.every(v => v >= 149 && v <= 150), 'Each 4x4 block averages 200 and 100 cleanly');
        """)

    def test_bilinear_aligned_interior_tolerates_subpixel_corner_shifts(self):
        self.run_detector("""
          // Render a sharp 3-pixel-wide striped card at integer and +0.45px shifted positions.
          // Bilinear interpolation aligns both frames closely (mean <= 6, fraction <= 0.10),
          // whereas nearest-neighbor rounding snaps across stripe edges (mean > 6).
          function render(dx, dy) {
            return Uint8Array.from(mat, (_, i) => {
              const x = i % 40 - dx, y = Math.floor(i / 40) - dy;
              if (x < 4 || x > 35 || y < 6 || y > 49) return 205;
              if (x < 6 || x > 33 || y < 8 || y > 47) return 20;
              // Smoothly band-limited 1px transition at stripe edges (realistic camera PSF).
              const phase = ((x - 6) % 6) / 6;
              const v = phase < .5 ? Math.min(1, phase * 4) : Math.max(0, 1 - (phase - .5) * 4);
              return Math.round(40 + 170 * v);
            });
          }
          const base = [[4, 6], [35, 6], [35, 49], [4, 49]];
          const shifted = [[4.45, 6.45], [35.45, 6.45], [35.45, 49.45], [4.45, 49.45]];
          const a = colLiveAlignedInterior(render(0, 0), base);
          const b = colLiveAlignedInterior(render(.45, .45), shifted);
          assert(a && b);
          const diff = colLiveDifference(a, b);
          assert(diff.mean <= 6 && diff.fraction <= .10,
            `Expected bilinear subpixel diff <= 6 / .10, got mean=${diff.mean.toFixed(2)} frac=${diff.fraction.toFixed(3)}`);
        """)

    def test_settle_promotes_prev_steady_after_noisy_anchor_and_rejects_drift_or_alternation(self):
        self.run_detector("""
          const quad = [[5, 7], [34, 7], [34, 48], [5, 48]];
          function makeCard(levelShift, invert = false) {
            return Uint8Array.from(mat, (_, i) => {
              const x = i % 40, y = Math.floor(i / 40);
              if (x < 5 || x > 34 || y < 7 || y > 48) return 205;
              if (x < 7 || x > 32 || y < 9 || y > 46) return 22;
              const hi = ((Math.floor(x / 8) + Math.floor(y / 12)) % 2 === 0) !== invert;
              const base = hi ? 175 : 55;
              // Local opposite-sign shift cannot be cancelled by global exposure shift.
              const delta = (x < 20 ? levelShift : -levelShift);
              return Math.max(0, Math.min(255, base + delta));
            });
          }
          // Frame 1 (shift 0) -> Frame 2 (shift 12) matches via rawSteady (interior is ~45% of frame,
          // so frame mean ~5.4 <= 6). Frame 3 (shift 24) fails against F1 (frame mean ~10.8,
          // coarse mean > 10, aligned interior mean ~24 > 6) but matches F2 -> promotes F2 to anchor.
          detector.reset(mat, true, true);
          const f1 = makeCard(0), f2 = makeCard(12), f3 = makeCard(24);
          assert.equal(detector.settle(f1, now += 90, quad, undefined, quad), 'steady');
          assert.equal(detector.settle(f2, now += 90, quad, undefined, quad), 'steady');
          assert.equal(detector.samples, 2);
          assert.equal(detector.settle(f3, now += 90, quad, undefined, quad), 'steady');
          assert.equal(detector.samples, 2, 'Frame 3 promotes Frame 2 to anchor instead of resetting to 1');
          assert.equal(detector.settle(f3, now += 90, quad, undefined, quad), 'capture',
            'Frame 4 captures immediately on the promoted anchor');

          // Steadily drifting frames never advance past samples=2.
          detector.reset(mat, true, true);
          for (let step = 0; step < 12; step++) {
            const drift = makeCard((step - 5) * 12);
            const state = detector.settle(drift, now += 90, quad, undefined, quad);
            assert.notEqual(state, 'capture', 'Steadily drifting card must never capture');
          }

          // Alternating Card A / Card B matches neither anchor nor prevSteady.
          detector.reset(mat, true, true);
          const cardA = makeCard(0, false), cardB = makeCard(0, true);
          for (let i = 0; i < 12; i++) {
            const state = detector.settle(i % 2 ? cardB : cardA, now += 90, quad, undefined, quad);
            assert.notEqual(state, 'capture', 'Alternating cards must never capture');
          }
        """)

    def test_latched_card_unlatches_on_verified_surface_return_only_when_patch_absent(self):
        self.run_detector("""
          const surface = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            return y < 28 ? (x < 20 ? 150 : 185) : (x < 20 ? 115 : 140);
          });
          const patternedCard = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            if (x < 5 || x > 34 || y < 7 || y > 48) return 205;
            if (x < 7 || x > 32 || y < 9 || y > 46) return 20;
            return ((Math.floor(x / 6) + Math.floor(y / 8)) % 2) ? 200 : 45;
          });
          detector.reset(mat, true);
          detector.verifiedSurface = colLiveSurfaceSignature(surface);
          // Captured scene matches surface correlation so colLiveCardLeft(surface, capturedScene) is false,
          // while capturedPatch has strong card interior contrast absent from the bare surface.
          detector.latch(colLiveTiles(surface), colLiveCardPatch(patternedCard));
          assert(!detector.previousCardMayHaveLeft(surface));
          assert(colLiveReturnedToSurface(surface, detector.verifiedSurface));
          assert(!colLivePatchVisible(surface, detector.capturedPatch));
          assert.equal(detector.advance(surface, now += 90), 'clear');
          assert.equal(detector.advance(surface, now += 90), 'clear');
          assert.equal(detector.advance(surface, now += 90), 'clear');
          assert.equal(detector.advance(surface, now += 90), 'waiting',
            'Verified surface with absent card patch unlatches in 270ms even if colLiveCardLeft is false');

          // When the captured card patch IS still visible (e.g. shifted off-center), stay latched.
          const shiftedCard = Uint8Array.from(mat, (_, i) => {
            const x = i % 40 - 8, y = Math.floor(i / 40);
            return x >= 0 ? patternedCard[y * 40 + x] : 205;
          });
          detector.latch(colLiveTiles(patternedCard), colLiveCardPatch(patternedCard));
          detector.verifiedSurface = colLiveSurfaceSignature(shiftedCard);
          assert(colLiveReturnedToSurface(shiftedCard, detector.verifiedSurface));
          assert(colLivePatchVisible(shiftedCard, detector.capturedPatch));
          for (let i = 0; i < 12; i++) assert.equal(detector.advance(shiftedCard, now += 90), 'clear');
          assert(detector.latched, 'Visible captured patch must keep the detector latched');
        """)

    def test_cleared_scene_allows_strongly_different_correlated_card_but_rejects_stray_table(self):
        self.run_detector("""
          // A textured tabletop where top is brighter than bottom.
          const table = Uint8Array.from(mat, (_, i) => {
            const y = Math.floor(i / 40);
            return y < 28 ? 160 : 120;
          });
          // A framed card with a 4px dark rim and the same top-bright / bottom-dark layout
          // (corr > 0.65) but much stronger luminance contrast (mean >= 28, fraction >= 0.5).
          const correlatedCard = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            if (x < 3 || x > 36 || y < 4 || y > 51) return y < 28 ? 220 : 100;
            if (x < 6 || x > 33 || y < 7 || y > 48) return 15;
            return y < 28 ? 245 : 25;
          });
          const quad = [[3, 4], [36, 4], [36, 51], [3, 51]];
          const tableTiles = colLiveTiles(table);
          const cardTiles = colLiveTiles(correlatedCard);
          assert(!colLiveOtherScene(cardTiles, tableTiles), 'Fixture should fail correlation check alone');
          const diff = colLiveDifference(cardTiles, tableTiles);
          assert(diff.mean >= 28 && diff.fraction >= .5,
            `Fixture should have strong difference, got mean=${diff.mean.toFixed(1)} frac=${diff.fraction.toFixed(2)}`);

          detector.reset(mat, true);
          detector.clearedScene = tableTiles;
          assert.equal(detector.advance(correlatedCard, now += 90, quad), 'steady',
            'Framed card with strong luminance difference enters steady despite correlation');

          // A bare-table frame with minor noise (mean < 20) and a stray outline stays waiting.
          const stray = table.map((v, i) => Math.max(0, Math.min(255, v + (i % 2 ? 8 : -8))));
          detector.reset(mat, true);
          detector.clearedScene = tableTiles;
          assert.equal(detector.advance(stray, now += 90, quad), 'waiting',
            'Stray bare-table outline with small difference remains rejected');
        """)

    def test_bare_gradient_surface_unlatches_at_900ms_despite_shifted_tile_correlation(self):
        self.run_detector("""
          // A card with dark upper art and pale lower rules box.
          const topDarkCard = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            if (x < 4 || x >= 36 || y < 5 || y >= 51) return 150;
            if (x < 7 || x >= 33 || y < 8 || y >= 48) return 18;
            if (y < 28) return (x + y) % 2 ? 42 : 84;
            return (x + y) % 2 ? 196 : 232;
          });
          // A smooth, low-detail desk with a vertical lighting gradient shifted downward so
          // unshifted whole-frame comparison sees a different scene, yet a shifted overlap in
          // colLiveCardLeft correlates >= 0.65 with the dark-top / pale-bottom card.
          const gradientDesk = Uint8Array.from(mat, (_, i) => {
            const y = Math.floor(i / 40);
            return Math.max(25, Math.min(175, Math.round(35 + Math.max(0, y - 16) * 3.4)));
          });
          detector.reset(mat, true);
          detector.latch(colLiveTiles(topDarkCard), colLiveCardPatch(topDarkCard), colLiveDetail(topDarkCard));
          assert(colLiveDetail(gradientDesk) <= 9.5, 'Gradient desk has low detail');
          assert(colLiveOtherScene(colLiveTiles(gradientDesk), detector.capturedScene),
            'Whole-frame scene comparison recognizes the desk is not the card');
          assert(!colLiveCardLeft(colLiveTiles(gradientDesk), detector.capturedScene),
            'Fixture reproduces shifted-tile gradient false-negative in colLiveCardLeft');
          assert(!colLivePatchVisible(gradientDesk, detector.capturedPatch));

          // Preserve the full 900ms safety window: still latched after 9 frames (810ms).
          for (let i = 0; i < 9; i++) assert.equal(detector.advance(gradientDesk, now += 90), 'clear');
          assert(detector.latched, 'Must not unlatch before the 900ms unfamiliar-surface window');
          // Unlatch cleanly once the 900ms window completes.
          let stepState = 'clear';
          for (let i = 0; i < 3 && stepState === 'clear'; i++) stepState = detector.advance(gradientDesk, now += 90);
          assert.equal(stepState, 'waiting', 'Bare low-detail gradient desk must unlatch at 900ms');
          assert(!detector.latched);
        """)

    def test_unlatch_timer_waits_for_card_outline_to_leave_before_starting(self):
        self.run_detector("""
          // A distinct outlined card frame (e.g. another card entering or the lifted card shifting)
          // whose content differs from the captured card while a real card rim is still outlined.
          const leaving = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            if (x < 5 || x > 34 || y < 7 || y > 48) return 150;
            if (x < 8 || x > 31 || y < 10 || y > 45) return 18;
            return (Math.floor(x / 3) + Math.floor(y / 4)) % 2 ? 220 : 70;
          });
          const bareDesk = Uint8Array.from(mat, (_, i) => {
            const y = Math.floor(i / 40);
            return Math.round(55 + y * 1.1);
          });
          const quad = [[5, 7], [34, 7], [34, 48], [5, 48]];
          detector.reset(mat, true);
          detector.latch(colLiveTiles(card), colLiveCardPatch(card), colLiveDetail(card));
          assert(detector.previousCardMayHaveLeft(leaving), 'Fixture looks distinct from captured card');
          assert(colLiveCardCorners(leaving, quad, true), 'Fixture has a valid outlined card rim');

          // Four ticks where the card is still outlined must not start or poison surfaceSince.
          for (let i = 0; i < 4; i++) {
            assert.equal(detector.advance(leaving, now += 90, quad), 'clear');
            assert.equal(detector.surfaceSince, null, 'surfaceSince must not start while rim is outlined');
          }
          // Once the rim is gone, a single 900ms bare window unlatches cleanly without a double-wait reset.
          let firstWaiting = 0;
          for (let i = 1; i <= 12; i++) {
            if (detector.advance(bareDesk, now += 90) === 'waiting') { firstWaiting = i; break; }
          }
          assert.equal(firstWaiting, 11, 'Bare desk should unlatch on the first 900ms window without restarting');
          assert(!detector.latched);
        """)

    def test_learn_surface_sets_verified_surface_for_fast_first_capture_unlatch(self):
        self.run_detector("""
          // Reset with an explicit mat keeps verifiedSurface null until removal.
          detector.reset(mat, true);
          assert.equal(detector.verifiedSurface, null);

          // Auto-started session learning a textured surface sets both empty and verifiedSurface.
          const surface = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            return y < 20 ? 225 : (x < 20 ? 110 : 195);
          });
          detector.reset();
          assert.equal(present(surface, 3), 0);
          assert(detector.empty, 'learnSurface should populate empty');
          assert(detector.verifiedSurface, 'learnSurface should populate verifiedSurface alongside empty');
          assert.equal(present(card, 12), 1);
          // Shifted surface (8px = 2 surface-signature tiles) differs from empty (>10% changed)
          // so it takes the handheld verifiedSurface branch and unlatches in 4 frames (270ms).
          const shifted = Uint8Array.from(mat, (_, i) => {
            const x = Math.min(39, (i % 40) + 8), y = Math.floor(i / 40);
            return surface[y * 40 + x];
          });
          assert.equal(detector.advance(shifted, now += 90), 'clear');
          assert.equal(detector.advance(shifted, now += 90), 'clear');
          assert.equal(detector.advance(shifted, now += 90), 'clear');
          assert.equal(detector.advance(shifted, now += 90), 'waiting',
            'Capture 1 in an auto-started session uses the fast 270ms verifiedSurface unlatch path');
        """)

    def test_flat_background_rectangle_is_rejected_while_cards_pass(self):
        self.run_detector("""
          // Dark grey bag/cushion rectangle against a bright room floor (span > 100 -> gain = 1,
          // strong rectangular rim, near-flat interior with intDetail ~ 1.5 and intMad ~ 3).
          const bag = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            if (x < 6 || x > 33 || y < 8 || y > 47) return y < 28 ? 210 : 185;
            return 72 + ((x * 3 + y * 5) % 4);
          });
          const bagQuad = [[6, 8], [33, 8], [33, 47], [6, 47]];
          assert(colOutlineCorners(bag, COL_LIVE_WIDTH, COL_LIVE_HEIGHT), 'Geometric rim exists on bag');
          assert.equal(colLiveCardCorners(bag, bagQuad, true), null, 'Flat bag interior is rejected');
          assert.equal(colLiveCardCorners(bag, null, true), null, 'Fallback outline also rejects flat bag');
          detector.reset(mat, true);
          for (let i = 0; i < 12; i++) assert.equal(detector.advance(bag, now += 90, bagQuad), 'waiting');
          // A legitimate printed card still passes.
          assert(colLiveCardCorners(card, null, true));
        """)

    def test_clear_phase_unlatches_despite_room_clutter_after_sharp_detail_drop(self):
        self.run_detector("""
          // Room floor with static clutter in 3 blocks (triggers colLiveMayBeOccupied) plus a flat bag,
          // but low whole-frame detail (~7, well below 50% of captured card detail ~29).
          const room = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            if (x < 16 && y < 24) return 185; // 6 plain 8x8 blocks
            if (x >= 24 && y >= 32) return ((x + y) % 2) ? 140 : 112; // 3 small cluttered blocks
            return 165;
          });
          assert(colLiveMayBeOccupied(room), 'Fixture reproduces background colLiveMayBeOccupied');
          assert(colLiveDetail(room) < 12 && colLiveDetail(room) <= .5 * colLiveDetail(card));
          detector.reset(mat, true);
          assert.equal(present(card, 12), 1);
          // First removal onto unfamiliar room floor unlatches in ~900ms (11 frames) instead of stalling forever.
          for (let i = 0; i < 11; i++) detector.advance(room, now += 90);
          assert(!detector.latched, 'Sharp detail drop prevents static clutter from wiping surfaceSince');
          // Second capture unlatches in 270ms (4 frames) on return to the now-verified room floor.
          assert.equal(present(card, 12), 1);
          for (let i = 0; i < 3; i++) assert.equal(detector.advance(room, now += 90), 'clear');
          assert.equal(detector.advance(room, now += 90), 'waiting');
        """)

    def test_low_texture_gradient_lit_surface_unlatches_fast_on_return(self):
        self.run_detector("""
          // Smooth gradient desk: range 35 (> 20 -> not plain), stddev ~ 10 (< 12 -> variance < 144).
          const desk = Uint8Array.from(mat, (_, i) => Math.round(100 + (i % 40) * .9));
          assert(!colLivePlainFrame(desk));
          detector.reset(mat, true);
          assert.equal(present(card, 12), 1);
          for (let i = 0; i < 11; i++) detector.advance(desk, now += 90);
          assert(!detector.latched);
          assert(colLiveReturnedToSurface(desk, detector.verifiedSurface),
            'Smooth gradient-lit surface matches its verified signature');
          const brightOther = Uint8Array.from(mat, (_, i) => Math.round(220 - (i % 40) * .9));
          assert(!colLiveReturnedToSurface(brightOther, detector.verifiedSurface),
            'Different smooth brightness must not match verifiedSurface');
          assert.equal(present(card, 12), 1);
          for (let i = 0; i < 3; i++) assert.equal(detector.advance(desk, now += 90), 'clear');
          assert.equal(detector.advance(desk, now += 90), 'waiting',
            'Returning to the known gradient-lit surface unlatches in 270ms instead of 900ms');
        """)

    def test_anchor_match_tolerates_two_corner_edge_snap_and_partial_bottom_edge(self):
        self.run_detector("""
          // Top edge snaps 5.5px on both top corners while the card pixels stay steady.
          const refCorners = [[5, 7], [34, 7], [34, 48], [5, 48]];
          const snappedCorners = [[5, 12.5], [34, 12.5], [34, 48], [5, 48]];
          const match = colLiveAnchorMatch(card, refCorners, refCorners, undefined,
            card, snappedCorners, snappedCorners, undefined, true, true);
          assert(match.ok, 'A 5.5px two-corner edge snap on a stationary card must not restart stabilization');

          // Card whose bottom edge sits 4px past the 56px guide height still aligns its in-frame interior.
          const lowCard = Uint8Array.from(mat, (_, i) => {
            const x = i % 40, y = Math.floor(i / 40);
            if (x < 5 || x > 34 || y < 14) return 205;
            if (x < 7 || x > 32 || y < 16) return 22;
            return ((Math.floor(x / 5) + Math.floor(y / 7)) % 2) ? 185 : 50;
          });
          const lowCorners = [[5, 14], [34, 14], [34, 60], [5, 60]];
          const shiftedLow = [[6, 14], [35, 14], [35, 60], [6, 60]];
          const lowShiftedFrame = Uint8Array.from(mat, (_, i) => {
            const x = i % 40 - 1, y = Math.floor(i / 40);
            return x >= 0 ? lowCard[y * 40 + x] : 205;
          });
          assert(colLiveAlignedInterior(lowCard, lowCorners), 'Partial-edge card retains >= 56 valid interior tiles');
          const lowMatch = colLiveAnchorMatch(lowCard, lowCorners, lowCorners, undefined,
            lowShiftedFrame, shiftedLow, shiftedLow, undefined, true, true);
          assert(lowMatch.ok, 'Partially out-of-guide card still matches via aligned interior');
        """)


SCENE = """
  // Scene coordinates are relative to the upright motion guide. The outline
  // search samples a wider camera region and can see beyond that guide.
  let scene;
  const sampleCamera = colLiveSample;
  colLiveSample = (canvas, video, crop) => {
    if (!scene) return sampleCamera(canvas, video, crop);
    const {width, height} = canvas;
    const guide = colScanLiveCrop(video.videoWidth, video.videoHeight, crop.sideways);
    return Uint8Array.from({length: width * height}, (_, i) => {
      const u = (i % width + .5) / width, v = (Math.floor(i / width) + .5) / height;
      const x = (crop.x + crop.width * (crop.sideways ? v : u) - guide.x) / guide.width;
      const y = (crop.y + crop.height * (crop.sideways ? 1 - u : v) - guide.y) / guide.height;
      return crop.sideways ? scene(1 - y, x) : scene(x, y);
    });
  };

  // The handset turns toward a shaded wall. It has no card-shaped edges and
  // never returns to the flat gray reference captured when auto-capture started.
  function wall(x, y) { return Math.round(55 + 70 * x + 35 * y); }
  function turnedWall(x, y) { return wall(1 - x, y); }
  function slats(x, y) { return turnedWall(x, y) + (Math.floor(x * 7) % 2 ? 60 : 0); }
  function heldCard(offset, verticalOffset = 0) {
    return (x, y) => {
      const u = x - .5 - offset, v = y - .5 - verticalOffset;
      if (Math.abs(u) > .35 || Math.abs(v) > .35) return wall(x, y);
      if (Math.abs(u) > .317 || Math.abs(v) > .322) return 25;
      if (v < -.23 || v > .14) return 199;
      return (Math.floor((u + .35) * 20) % 2) ? 151 : 66;
    };
  }
  async function observe(view, count = 1, delivered = true) {
    scene = view;
    // The scene supplies motion and outline geometry. Supply printed detail
    // for the higher-resolution text-quality sample of the held card as well.
    await frames(card, count, delivered);
  }
  async function jitter(count) {
    for (let i = 0; i < count; i++) await observe(heldCard(i % 2 ? .025 : 0));
  }
  as('matt', MAY.admin);
  const ctx = openAuditScan({title:'Audit storage', space:'home', mode:'section', current:()=>true, finish(){}});
  let submissions = 0;
  apiWrite = async () => {
    submissions++;
    return {...ELVES, proposals:[{...ELVES.proposals[0], finishes:['nonfoil']}]};
  };
  await start(ctx);
"""


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class HandheldCaptureTests(unittest.TestCase):
    def run_js(self, scenario):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + SCENE + scenario)

    def test_returning_from_an_older_copys_retry_requires_a_clear_guide(self):
        self.run_js("""
          drawScanResult(ctx,GHALTA,'Photo 1',null,'earlier');
          await observe(heldCard(.10), 8);
          assert.equal(submissions, 1);
          const retry = retryAuditPhoto(ctx,ctx.unsure[0],false);
          await flush();
          const popup = ctx.live.element.querySelector('.col-scan-inline-retry');
          assert.equal(document.querySelectorAll('dialog[open]').length, 1);
          clickText(popup,'Cancel retry');
          await retry; await flush();
          assert.equal(ctx.cameraReview.entry.source,'Photo 1');
          foot(ctx,'camera').click();
          await observe(heldCard(0, -.4), 16);
          await observe(heldCard(0, -.1), 10);
          assert.equal(submissions, 1, 'The retry card is still partly in the guide');
          scene = null;
          await frames(mat, 8);
          await observe(heldCard(0, -.1), 10);
          assert.equal(submissions, 2, 'The empty guide allows another copy');
        """)

    def test_wider_preview_recovers_a_jittering_card_with_one_edge_outside_the_guide(self):
        self.run_js("""
          // The top edge is visible in the outline search but outside the 40×56
          // motion sample. Fine stripes shift by one motion pixel on each frame.
          const clipped = offset => (x, y) => x >= .15 && x < .85 && y >= -.02 && y < .68
            ? (Math.floor(x * 40 + offset) % 2 ? 35 : 105) : 195;
          const preview = colOutlineFrame;
          const keep = colLiveKeepStill, stills = [];
          colLiveKeepStill = (canvas,video,crop) => { stills.push(crop); keep(canvas,video,crop); };
          colOutlineFrame = () => null;
          for (let i = 0; i < 8; i++) await observe(clipped(i % 2));
          assert.equal(submissions, 0, 'The motion sample alone cannot locate the top edge');
          colOutlineFrame = preview;
          for (let i = 0; i < 10; i++) await observe(clipped(i % 2));
          assert.equal(submissions, 1);
          assert.equal(ctx.pending[0].quantity, 1);
          const guide = colScanLiveCrop(1280,720);
          assert(stills.length > 0);
          for (const crop of stills) {
            assert(crop.sideways && crop.x < guide.x - .02 * guide.width,
              'The uploaded sideways photo includes the top edge detected left of the guide');
            assert.equal(crop.width,guide.width);
            assert.equal(crop.height,guide.height);
          }
        """)

    def test_burst_keeps_the_outline_and_crop_of_each_retained_camera_frame(self):
        self.run_js("""
          const video = {videoWidth:1080,videoHeight:1920};
          const guide = colScanLiveCrop(video.videoWidth,video.videoHeight);
          const quad = (top,bottom) => [[.12,top],[.88,top],[.88,bottom],[.12,bottom]];
          const above = quad(.14,.75), below = quad(.25,.86);
          const session = {still:document.createElement('canvas'),detector:{samples:1}};
          const crops = new Map(), keep = colLiveKeepStill;
          colLiveKeepStill = (canvas,v,crop) => { crops.set(canvas,crop); keep(canvas,v,crop); };
          let score = 1;
          colLiveTextQuality = () => ({score,hash:score++});
          colLiveConsiderFrame(session,video,guide,mat,above);
          session.detector.samples++;
          colLiveConsiderFrame(session,video,guide,mat,below);
          assert.equal(session.best.outline,below);
          assert.equal(session.second.outline,above);
          assert.equal(crops.get(session.still),session.best.crop);
          assert.equal(crops.get(session.alternateStill),session.second.crop);
          assert(session.second.crop.y < .14*video.videoHeight);
          assert(session.best.crop.y + session.best.crop.height > .86*video.videoHeight);
          for (const crop of crops.values()) {
            same([crop.width,crop.height,crop.sideways],[guide.width,guide.height,false]);
            assert(crop.y >= 0 && crop.y + crop.height <= video.videoHeight);
          }
          assert.equal(colOutlineStillCrop(video,guide,null),guide);
          assert.equal(colOutlineStillCrop(video,guide,quad(.25,.75)),guide);
          const enlarged = colOutlineStillCrop(video,guide,quad(.14,.86));
          assert(enlarged.height > guide.height && enlarged.y >= 0 && enlarged.y+enlarged.height <= video.videoHeight);
          assert(Math.abs(enlarged.width / enlarged.height - guide.width / guide.height) < .001);
        """)

    def test_a_background_glimpse_does_not_clear_the_outline_requirement(self):
        self.run_js("""
          await observe(heldCard(0), 8);
          await observe(turnedWall, 16);
          for (let i = 0; i < 2; i++) {
            scene = null;
            await frames(mat, 1);
            await observe(slats, 8);
          }
          assert.equal(submissions, 1, 'One matching frame cannot confirm the original play surface');
          scene = null;
          await frames(mat, 4);
          await frames(card, 8);
          assert.equal(submissions, 2, 'Confirmed calibration restores ordinary capture');
        """)

    def test_first_card_can_jitter_without_triggering_duplicate_submissions(self):
        self.run_js("""
          await jitter(12);
          assert.equal(submissions, 1, 'Small handheld movements still yield a first capture');
          await jitter(20);
          // The phone loses focus and darkens while still aimed at the same card.
          const sharp = heldCard(0);
          await observe((x, y) => {
            let light = 0;
            for (const dx of [-.06, 0, .06]) for (const dy of [-.06, 0, .06])
              light += sharp(x + dx, y + dy);
            return Math.round(25 + .5 * light / 9);
          }, 16);
          await jitter(12);
          assert.equal(submissions, 1, 'One held card is still one physical copy');
          assert.equal(ctx.pending[0].quantity, 1);
        """)

    def test_a_suspended_camera_timer_cannot_finish_proving_removal(self):
        self.run_js("""
          await observe(heldCard(0), 8);
          await observe(turnedWall, 5);
          // The browser resumes with a fresh frame before a timer saw the stall.
          now += 1600;
          await observe(turnedWall);
          await jitter(12);
          assert.equal(submissions, 1, 'Time with no observations cannot confirm removal');
          await observe(turnedWall, 16);
          await jitter(12);
          assert.equal(submissions, 2);
        """)

    def test_new_background_rearms_and_only_a_fresh_card_counts(self):
        self.run_js("""
          await observe(heldCard(0), 8);
          assert.equal(submissions, 1);
          await observe(turnedWall, 2);
          await jitter(8);
          assert.equal(submissions, 1, 'A brief loss of the outline is still one presentation');
          await observe(turnedWall, 16);
          await observe(slats, 12);
          assert.equal(submissions, 1, 'A textured foreground with no card must not be submitted');
          await jitter(2);
          await observe(heldCard(.025), 16, false);
          await jitter(2);
          assert.equal(submissions, 1, 'A frozen preview cannot join two partial observations');
          await jitter(12);
          assert.equal(submissions, 2, 'A second copy can follow a different nonuniform background');
          await jitter(12);
          assert.equal(ctx.pending[0].quantity, 2);
          assert.equal(submissions, 2);
        """)

    def test_partly_visible_card_returning_to_guide_still_counts_once(self):
        self.run_js("""
          const centered = heldCard(0, -.1);
          await observe(centered, 8);
          assert.equal(submissions, 1);
          await observe(heldCard(0, -.25));
          // For 1.44 seconds the upper third is outside the guide. The rest is
          // still visible, including the same lower border and printed panel.
          await observe(heldCard(0, -.4), 16);
          await observe(heldCard(0, -.25));
          await observe(centered, 10);
          assert.equal(submissions, 1, 'Returning the same partly visible copy must not add another');
          // The original calibrated background now genuinely becomes visible.
          scene = null;
          await frames(mat, 8);
          await observe(centered, 10);
          assert.equal(ctx.pending[0].quantity, 2);
          assert.equal(submissions, 2, 'A complete removal allows the next identical copy');
        """)

    def test_diagonally_clipped_card_is_still_the_same_copy(self):
        self.run_js("""
          const centered = heldCard(0);
          await observe(centered, 8);
          assert.equal(submissions, 1);
          for (const shift of [.1, .2, .3]) await observe(heldCard(shift, shift));
          await observe(heldCard(.35, .35), 18);
          for (const shift of [.3, .2, .1]) await observe(heldCard(shift, shift));
          await observe(centered, 10);
          assert.equal(submissions, 1, 'The card stayed visible in the lower-right corner');
          await observe(turnedWall, 16);
          await observe(centered, 10);
          assert.equal(submissions, 2);
          assert.equal(ctx.pending[0].quantity, 2);
        """)

    def test_rotating_card_in_place_counts_once_until_it_leaves(self):
        self.run_js("""
          const centered = heldCard(0);
          function rotated(degrees) {
            const angle = degrees * Math.PI / 180, c = Math.cos(angle), s = Math.sin(angle);
            return (x, y) => {
              const u = c * (x - .5) + s * (y - .5) * 1.4;
              const v = c * (y - .5) - s * (x - .5) / 1.4;
              return Math.abs(u) <= .35 && Math.abs(v) <= .35 ? centered(.5 + u, .5 + v) : wall(x, y);
            };
          }
          await observe(centered, 8);
          assert.equal(submissions, 1);
          for (const angle of [10, 20, 30]) await observe(rotated(angle));
          await observe(rotated(40), 18);
          for (const angle of [30, 20, 10]) await observe(rotated(angle));
          await observe(centered, 10);
          assert.equal(submissions, 1, 'Rotating the centered card never exposed an empty guide');
          await observe(turnedWall, 16);
          await observe(centered, 10);
          assert.equal(submissions, 2);
          assert.equal(ctx.pending[0].quantity, 2);
        """)
