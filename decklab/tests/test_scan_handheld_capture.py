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
