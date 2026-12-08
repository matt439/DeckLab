"""Synthetic handheld presentations through the live camera's capture and recognition queue."""

import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


SCENE = """
  // Render the same view at the two independent camera sample sizes.
  let scene;
  const sampleCamera = colLiveSample;
  colLiveSample = (canvas, video, crop) => {
    if (!scene) return sampleCamera(canvas, video, crop);
    const {width, height} = canvas;
    return Uint8Array.from({length: width * height}, (_, i) =>
      scene((i % width + .5) / width, (Math.floor(i / width) + .5) / height));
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
    await frames(mat, count, delivered);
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
