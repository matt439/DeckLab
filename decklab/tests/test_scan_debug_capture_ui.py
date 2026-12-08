"""Record a synthetic storage-audit attempt through the live camera controls."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui


RECORDING = r"""
  as('matt', MAY.admin);
  const open = () => openAuditScan({title:'Private storage fixture', mode:'section',
    space:'home', current:()=>true, finish(){throw Error('The diagnostic saved an audit');}});
  const saved = [];
  globalThis.Blob = class {constructor(parts) {this.data = parts.join('');}};
  URL.createObjectURL = blob => {saved.push(JSON.parse(blob.data)); return 'blob:recording';};
  URL.revokeObjectURL = () => {};
  const makeNode = document.createElement;
  document.createElement = tag => {
    const node = makeNode(tag);
    if (tag === 'canvas') node.toDataURL = () => 'data:image/jpeg;base64,QUJD';
    return node;
  };
  const settings = ctx => ctx.live.element.querySelector('.col-scan-camera-settings').click();
  function beginRecording(ctx) {
    settings(ctx);
    clickText(ctx.live.element, 'Record next scan');
  }
  function download(ctx) {
    clickText(ctx.sheet.body, 'Download scan recording');
    const recording = saved.at(-1);
    assert(recording);
    assert.equal(recording.format, 'decklab-scan-debug');
    assert.equal(recording.version, 1);
    assert(recording.events.length, 'Recording lost the camera state transitions');
    assert(!JSON.stringify(recording).includes('Private storage fixture'));
    return recording;
  }
"""


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class ScanDebugCaptureUiTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + RECORDING + scenario)

    def test_unavailable_camera_records_why_it_could_not_start(self):
        self.run_js(r"""
          window.isSecureContext = false;
          const ctx = open();
          clickText(ctx.sheet.body, 'Record next scan');
          const recording = download(ctx);
          assert.match(recording.end_reason, /HTTPS or localhost/);
          assert.equal(recording.captures.length, 0);
          assert(!ctx.live.active);
          ctx.sheet.close();
        """)

    def test_failed_submission_keeps_only_the_opted_in_capture_and_reason(self):
        self.run_js(r"""
          const ctx = open(), requests = [];
          apiWrite = async (path, body) => {
            assert.equal(path, '/api/collection/scan');
            requests.push(body);
            throw new ApiError(413, 'The submitted photo exceeded the request limit.');
          };
          await start(ctx);
          await frames(card, 6); await frames(mat, 6);
          assert.equal(ctx.unsure.length, 1);
          beginRecording(ctx);
          await frames(card, 8);
          assert.equal(ctx.unsure.length, 2);
          clickText(ctx.live.element, 'Stop camera'); await flush();
          const recording = download(ctx);
          assert.equal(recording.captures.length, 1);
          const read = recording.captures[0];
          assert.equal(read.source, 'Live card 2');
          assert.equal(read.photo, requests[1].photo);
          assert.equal(read.error.stage, 'request');
          assert.equal(read.error.status, 413);
          assert.match(read.error.message, /request limit/);
          assert.equal(ctx.pending.length, 0);
          assert.equal(requests.length, 2, 'Recording must not issue its own recognition request');
          const staleDownload = button(ctx.sheet.body, 'Download scan recording');
          ctx.sheet.close();
          staleDownload.click();
          assert.equal(saved.length, 1, 'Closed audit must release the private recording');
        """)

    def test_guide_samples_can_be_downloaded_when_no_presentation_fires(self):
        self.run_js(r"""
          const ctx = open();
          apiWrite = () => assert.fail('An empty guide does not submit a scan');
          await start(ctx); beginRecording(ctx); await frames(mat, 18);
          settings(ctx);
          clickText(ctx.live.element, 'Stop recording');
          const recording = download(ctx);
          assert.equal(recording.captures.length, 0);
          assert(recording.samples.some(sample => sample.photo === 'QUJD'));
          assert(recording.samples.every(sample => !sample.outline_input),
            'An empty calibrated guide skips the search, so it cannot supply an outline input');
          assert(recording.motion.some(step => step.luma && atob(step.luma).length === mat.length),
            'The empty-guide gate must be replayable even though OCR was never requested');
          assert.equal(ctx.pending.length, 0);
          clickText(ctx.sheet.body, 'Discard recording');
          assert.equal(saved.length, 1);
          const action = button(ctx.sheet.body, 'Download scan recording');
          assert(!action || action.disabled || action.hidden);
          ctx.sheet.close();
        """)

    def test_records_the_exact_outline_pixels_and_raw_corners_as_a_quick_capture_settles(self):
        self.run_js(r"""
          const ctx = open();
          const hits = [];
          colOutlineCorners = (pixels, width, height) => {
            const corners = hits.length ? [[6,5],[width-8,6],[width-7,height-10],[5,height-9]] : null;
            hits.push({width, height, corners, luma:btoa(String.fromCharCode(...pixels))});
            return corners;
          };
          const normalSample = colLiveSample;
          let outlineReads = 0;
          colLiveSample = (canvas, video, crop) => {
            const pixels = normalSample(canvas, video, crop);
            if (canvas.width === 100) pixels[0] = ++outlineReads;
            return pixels;
          };
          apiWrite = async () => ELVES;
          await start(ctx); hits.length = 0; outlineReads = 0;
          beginRecording(ctx);
          await frames(mat, 1); await frames(card, 5);
          assert.equal(hits.length, outlineReads, 'No second camera read to reconstruct an outline sample');
          clickText(ctx.live.element, 'Stop camera'); await flush();
          const recording = download(ctx);
          assert.equal(recording.captures.length, 1);
          const inputs = recording.samples.map(sample => sample.outline_input).filter(Boolean);
          assert.equal(inputs.length, 3);
          for (const [i, input] of inputs.entries()) {
            const {region, ...read} = input;
            same(read, hits[i]);
            const sample = recording.samples.find(s => s.outline_input === input);
            assert(region.width > sample.crop.width && region.height > sample.crop.height);
            assert.equal(region.sideways, true);
          }
          assert.equal(inputs[0].corners, null);
          assert.equal(recording.samples.at(-1).state, 'capture');
          ctx.sheet.close();
        """)

    def test_record_from_stopped_camera_and_reject_download_after_profile_change(self):
        self.run_js(r"""
          const ctx = open();
          apiWrite = async () => ({...ELVES, lines:['Llanowar Elves','FDN 227'],
            read:{name:'Llanowar Elves',name_exact:true,sets:['FDN'],numbers:['227']},
            selected_frame:'primary'});
          clickText(ctx.sheet.body, 'Record next scan'); await flush(); await frames(card, 6);
          clickText(ctx.live.element, 'Capture card'); await frames(card, 3);
          settings(ctx);
          const [capture] = download(ctx).captures;
          assert.equal(capture.source, 'Live card 1');
          assert.equal(capture.recognition.read.name, 'Llanowar Elves');
          assert.equal(capture.recognition.selected_frame, 'primary');
          assert(!('owned' in capture.recognition.proposals[0]), 'Private inventory quantities stay outside the export');
          assert(capture.outcome.status);
          const stale = button(ctx.sheet.body, 'Download scan recording');
          as('user2', MAY.user2);
          stale.click();
          assert.equal(saved.length, 1, 'Switching profile invalidates the old recording');
          ctx.sheet.close();
        """)
