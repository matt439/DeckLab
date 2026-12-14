"""Record synthetic storage-audit batches through the live camera controls."""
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
    clickText(ctx.live.element, 'Record scans');
  }
  function download(ctx) {
    clickText(ctx.sheet.body, 'Download scan recording');
    const recording = saved.at(-1);
    assert(recording);
    assert.equal(recording.format, 'decklab-scan-debug');
    assert.equal(recording.version, 2);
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
          clickText(ctx.sheet.body, 'Record scans');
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
            const error = new ApiError(413, 'The submitted photo exceeded the request limit.');
            error.stack = 'apiWrite@https://decklab.example.com/api.js?v=7250cf5a:30:19';
            throw error;
          };
          await start(ctx);
          await frames(card, 6);
          assert.equal(ctx.unsure.length, 1);
          foot(ctx,'camera').click(); await frames(mat,6);
          beginRecording(ctx);
          await frames(card, 8);
          assert.equal(ctx.unsure.length, 2);
          foot(ctx,'camera').click();
          clickText(ctx.live.element, 'Stop camera'); await flush();
          const recording = download(ctx);
          assert.equal(recording.captures.length, 1);
          const read = recording.captures[0];
          assert.equal(read.source, 'Live card 2');
          assert.equal(read.photo, requests[1].photo);
          assert.equal(read.error.stage, 'request');
          assert.equal(read.error.status, 413);
          assert.equal(read.error.file, 'api.js:30:19');
          assert(!JSON.stringify(read).includes('decklab.example.com'));
          assert.match(read.error.message, /request limit/);
          assert.equal(ctx.pending.length, 0);
          assert.equal(requests.length, 2, 'Recording must not issue its own recognition request');
          assert.equal(requests[0].diagnostics, undefined);
          assert.equal(requests[0].recording, undefined);
          assert.equal(requests[1].diagnostics, true);
          assert.match(requests[1].recording.id, /^[0-9a-f]{32}$/);
          assert.equal(requests[1].recording.capture, 1);
          const staleDownload = button(ctx.sheet.body, 'Download scan recording');
          ctx.sheet.close();
          staleDownload.click();
          assert.equal(saved.length, 1, 'Closed audit must release the private recording');
        """)

    def test_guide_samples_can_be_downloaded_when_no_presentation_fires(self):
        self.run_js(r"""
          const ctx = open();
          apiWrite = () => assert.fail('An empty guide does not submit a scan');
          await start(ctx);
          const control = ctx.live.element.querySelector('.col-scan-camera-settings');
          const settingsIcon = control.textContent;
          assert(!settingsIcon.toLowerCase().includes('recording'));
          assert(!/recording/i.test(control.getAttribute('aria-label')));
          beginRecording(ctx);
          assert.equal(control.textContent, settingsIcon);
          assert.equal(control.dataset.diagnostic, 'recording');
          assert.match(control.getAttribute('aria-label'), /recording/i);
          await frames(mat, 18);
          settings(ctx);
          clickText(ctx.live.element, 'Stop recording');
          assert.equal(control.textContent, settingsIcon);
          assert.equal(control.dataset.diagnostic, 'ready');
          const recording = download(ctx);
          assert.equal(recording.captures.length, 0);
          assert(recording.samples.some(sample => sample.photo === 'QUJD'));
          assert(recording.samples.every(sample => !sample.outline_input),
            'An empty calibrated guide skips the search, so it cannot supply an outline input');
          assert(recording.motion.some(step => step.luma && atob(step.luma).length === mat.length),
            'The empty-guide gate must be replayable even though OCR was never requested');
          assert.equal(ctx.pending.length, 0);
          clickText(ctx.sheet.body, 'Discard recording');
          assert.equal(control.dataset.diagnostic, undefined);
          assert.equal(control.getAttribute('aria-label'), 'Camera settings');
          assert.equal(saved.length, 1);
          const action = button(ctx.sheet.body, 'Download scan recording');
          assert(!action || action.disabled || action.hidden);
          ctx.sheet.close();
        """)

    def test_replacement_recording_excludes_the_previous_retry_and_records_two_queued_cards(self):
        self.run_js(r"""
          const ctx = open();
          let rejectFirst, retryFirst;
          const requests = [];
          const schedule = globalThis.setTimeout;
          globalThis.setTimeout = (fn, ms) => {
            if (ms !== 350) return schedule(fn, ms);
            retryFirst = fn;
            return -1;
          };
          apiWrite = async (path, body) => {
            assert.equal(path, '/api/collection/scan');
            requests.push(body.recording);
            return requests.length === 1 ? new Promise((_, reject) => { rejectFirst = reject; }) : ELVES;
          };
          await start(ctx); beginRecording(ctx); await frames(card, 5);
          assert(ctx.live.debug.owns('Live card 1'));
          settings(ctx); clickText(ctx.live.element, 'Discard recording');
          clickText(ctx.live.element, 'Record scans');
          await frames(mat, 6); await frames(card, 5);
          assert(ctx.live.debug.owns('Live card 2'));
          await frames(mat, 6); await frames(card, 5);
          settings(ctx); clickText(ctx.live.element, 'Stop recording');
          assert(!ctx.live.debug.active && ctx.live.debug.owns('Live card 3'));
          rejectFirst(new ApiError(429, 'Scanner busy')); await flush();
          retryFirst(); await flush();
          const recording = download(ctx);
          assert.equal(recording.end_reason, 'manual');
          same(recording.events.filter(e => e.type.startsWith('request')).map(e => [e.type, e.source]),
            [['request', 'Live card 2'], ['request', 'Live card 3']]);
          same(recording.captures.map(c => c.source), ['Live card 2', 'Live card 3']);
          assert(recording.captures.every(c => c.outcome && c.recognition && c.photo));
          same(requests[0], requests[1]);
          assert.notEqual(requests[0].id, requests[2].id);
          assert.equal(requests[2].capture, 1);
          same(requests[3], {id:requests[2].id, capture:2});
          ctx.sheet.close();
        """)

    def test_rejected_response_is_excluded_from_the_recording(self):
        self.run_js(r"""
          const ctx = open();
          apiWrite = async () => ({...ELVES, space:'user2', lines:['Unrelated OCR text']});
          await start(ctx); beginRecording(ctx); await frames(card, 6);
          settings(ctx); clickText(ctx.live.element, 'Stop recording');
          const recording = download(ctx);
          assert.equal(recording.captures[0].error.stage, 'response');
          assert(!recording.captures[0].recognition);
          assert(!JSON.stringify(recording).includes('Unrelated OCR text'));
          ctx.sheet.close();
        """)

    def test_send_retries_and_includes_a_card_identified_after_recording_stops(self):
        self.run_js(r"""
          const ctx = open(), uploads = [];
          let captureReference;
          apiWrite = async (path, body, method) => {
            if (path === '/api/collection/scan') {
              assert.equal(body.diagnostics, true);
              assert.equal(body.recording.capture, 1);
              captureReference = body.recording;
              return {...GHALTA, diagnostics:[{stage:'recognition', text_name:null}]};
            }
            assert.equal(path, '/api/collection/scan-diagnostics');
            assert.equal(method, 'POST');
            assert.equal(body.space, 'home');
            assert.equal(body.session, captureReference.id);
            assert.equal(body.recording.transfer, 'server');
            assert(body.recording.captures.every(c => !c.photo && !c.alternate_photo));
            uploads.push(body.recording);
            if (uploads.length === 1) throw new Error('PC temporarily unavailable.');
            return {ok:true, id:'fixture-123', captures:1, with_photos:1};
          };
          await start(ctx); beginRecording(ctx); await frames(card, 6);
          clickText(ctx.live.element, 'Stop camera'); await flush();
          assert.equal(uploads.length, 0);
          const send = button(ctx.sheet.body, 'Send diagnostics to PC');
          assert(!send.hidden && !send.disabled);
          send.click(); await flush();
          assert(ctx.live.debug.element.textContent.includes('PC temporarily unavailable.'));
          assert(!send.disabled);
          send.click(); await flush();
          assert(send.disabled && ctx.live.debug.element.textContent.includes('fixture-123'));
          assert.equal(uploads[1].captures[0].recognition.diagnostics[0].stage, 'recognition');
          same(uploads[1].captures[0].shown_choices.map(p => p.name), GHALTA.proposals.map(p => p.name));

          clickText(ctx.checks, 'Find by name…');
          ctx.name.value = 'Forest';
          api = async () => ({name:'Forest', printings:[{set:'fdn', collector_number:'275', finishes:['nonfoil']}]});
          await findScanName(ctx);
          ctx.result.querySelector('.col-scan-pick').click();
          assert(!send.disabled, 'A corrected recording can be sent again');
          send.click(); await flush();
          const latest = uploads[2].captures[0].review.at(-1), {ms, ...selected} = latest;
          assert(ms >= 0);
          same(selected, {action:'identified', name:'Forest', set:'fdn', collector_number:'275', finish:'nonfoil'});
          assert(!JSON.stringify(uploads).includes('Private storage fixture'));
          ctx.sheet.close();
        """)

    def test_send_is_available_for_home_intake_and_both_home_audits(self):
        self.run_js(r"""
          const audit = (mode, space = 'home') => openAuditScan({title:'Audit', mode, space,
            current:()=>true, finish(){throw Error('Saved audit');}});
          const transfers = [];
          apiWrite = async (path, body) => {
            assert.equal(path, '/api/collection/scan-diagnostics');
            assert.match(body.session, /^[0-9a-f]{32}$/);
            transfers.push(body.recording.events[0].mode);
            return {ok:true, id:'fixture', captures:0, with_photos:0};
          };
          for (const make of [() => openScanSheet(draw()), () => audit('deck'), () => audit('section')]) {
            const ctx = make();
            clickText(ctx.sheet.body, 'Record scans'); await flush();
            clickText(ctx.live.element, 'Stop camera');
            const send = button(ctx.sheet.body, 'Send diagnostics to PC');
            assert(!send.hidden && !send.disabled);
            send.click(); await flush();
            ctx.sheet.close();
          }
          same(transfers, ['intake','deck','section']);

          as('user1', MAY.user1);
          const shared = audit('section');
          clickText(shared.sheet.body, 'Record scans'); await flush();
          clickText(shared.live.element, 'Stop camera');
          assert(!button(shared.sheet.body, 'Send diagnostics to PC').hidden);
          shared.sheet.close();
          as('user2', MAY.user2);
          const own = audit('section', 'user2');
          clickText(own.sheet.body, 'Record scans'); await flush();
          clickText(own.live.element, 'Stop camera');
          assert(button(own.sheet.body, 'Send diagnostics to PC').hidden);
          assert(!button(own.sheet.body, 'Download scan recording').hidden);
          own.sheet.close();
        """)

    def test_twenty_live_captures_send_each_photo_once_and_finish_as_one_batch(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw()), scans = [], uploads = [];
          apiWrite = async (path, body) => {
            if (path === '/api/collection/scan') {
              scans.push(body);
              return ELVES;
            }
            assert.equal(path, '/api/collection/scan-diagnostics');
            uploads.push(body);
            return {ok:true, id:'fixture-batch', captures:20, with_photos:20};
          };
          await start(ctx); beginRecording(ctx);
          for (let i = 0; i < 20; i++) { await frames(card, 10); await frames(mat, 5); }
          assert.equal(scans.length, 20);
          assert(!ctx.live.debug.active);
          assert.equal(uploads.length, 0);
          clickText(ctx.live.element, 'Stop camera'); await flush();
          clickText(ctx.sheet.body, 'Send diagnostics to PC'); await flush();
          assert.equal(uploads.length, 1);
          const {session, recording} = uploads[0];
          same(scans.map(body => body.recording), Array.from({length:20}, (_, i) => ({id:session, capture:i + 1})));
          assert(scans.every(body => body.photo === 'QUJD'));
          same(recording.captures.map(entry => entry.source), Array.from({length:20}, (_, i) => 'Live card ' + (i + 1)));
          assert(recording.captures.every(entry => entry.outcome && !entry.photo && !entry.alternate_photo));
          assert(ctx.live.debug.element.textContent.includes('20 of 20 scans have server photos'));
          ctx.sheet.close();
        """)

    def test_recording_can_finish_behind_its_retry_camera_with_parked_jpegs(self):
        self.run_js(r"""
          const timers = new Map(), schedule = globalThis.setTimeout;
          globalThis.setTimeout = (fn, delay) => {
            if (delay === 600000 || delay === 45000) timers.set(delay, fn);
            return schedule(fn, delay);
          };
          const ctx = open(); drawScanResult(ctx, GHALTA, 'Photo 1', null, 'earlier');
          let release, parkImages = false;
          const queuedEncodings = [], Reader = globalThis.FileReader;
          globalThis.FileReader = class extends Reader {
            readAsDataURL(blob) {
              if (parkImages) queuedEncodings.push(() => super.readAsDataURL(blob));
              else super.readAsDataURL(blob);
            }
          };
          apiWrite = async () => release ? ELVES : new Promise(resolve => { release = resolve; });
          await start(ctx); beginRecording(ctx); await frames(card, 6);
          parkImages = true; await frames(mat, 6); await frames(card, 6);
          const retry = retryAuditPhoto(ctx, ctx.unsure[0], false); await flush();
          release(ELVES); await flush();
          const popup = ctx.live.element.querySelector('.col-scan-inline-retry');
          assert.equal(document.querySelectorAll('dialog[open]').length,1);
          assert(queuedEncodings.length); queuedEncodings.forEach(encode => encode()); await flush();
          timers.get(600000)(); timers.get(45000)();
          clickText(ctx.sheet.body, 'Download scan recording'); assert.equal(saved.length, 0);
          clickText(popup, 'Cancel retry'); await retry; await flush();
          foot(ctx,'camera').click();
          const result = download(ctx);
          assert.equal(result.capture_end_reason, 'time-limit'); assert.equal(result.end_reason, 'recognition-timeout');
          same(result.captures.map(c => c.source), ['Live card 1','Live card 2']);
          assert(result.captures[0].outcome && result.captures[1].photo === 'QUJD');
          assert(!result.captures[1].outcome);
          ctx.sheet.close();
        """)

    def test_manual_shutter_during_stabilization_does_not_claim_an_auto_quality_score(self):
        self.run_js(r"""
          const ctx = open();
          apiWrite = async () => ELVES;
          await start(ctx); manualShutter(ctx.live.element); beginRecording(ctx); await frames(card, 1);
          assert.match(ctx.live.element.querySelector('.col-scan-live-status').textContent, /Hold still/);
          clickText(ctx.live.element, 'Capture card'); await flush();
          settings(ctx); clickText(ctx.live.element, 'Stop recording');
          const [capture] = download(ctx).captures;
          assert.equal(capture.method, 'manual'); assert(capture.photo);
          assert.equal(capture.primaryQuality, undefined); assert.equal(capture.alternateQuality, undefined);
          ctx.sheet.close();
        """)

    def test_records_the_exact_outline_pixels_and_raw_corners_as_a_quick_capture_settles(self):
        self.run_js(r"""
          const ctx = open();
          const hits = [];
          const findCorners = colOutlineCorners;
          colOutlineCorners = (pixels, width, height) => {
            if (width !== 100) return findCorners(pixels, width, height);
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
          clickText(ctx.sheet.body, 'Record scans'); await flush();
          await frames(mat, 9); await frames(card, 6);
          settings(ctx); clickText(ctx.live.element, 'Stop recording');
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

    def test_diagnostics_controls_show_for_admins_and_require_opt_in_for_members(self):
        self.run_js(r"""
          const admin = open();
          assert.equal(admin.live.element.querySelector('.col-scan-debug').hidden, false);
          admin.sheet.close();
          as('user1', MAY.user1);
          const plain = open();
          assert.equal(plain.live.element.querySelector('.col-scan-debug').hidden, true);
          plain.sheet.close();
          location.hash = '#/audit?debug=1';
          const byQuery = open();
          assert.equal(byQuery.live.element.querySelector('.col-scan-debug').hidden, false);
          byQuery.sheet.close();
          location.hash = '#/audit';
          const mem = new Map();
          window.localStorage = {getItem: k => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, String(v))};
          window.localStorage.setItem('decklab_scan_debug', '1');
          const byFlag = open();
          assert.equal(byFlag.live.element.querySelector('.col-scan-debug').hidden, false);
          byFlag.sheet.close();
          mem.clear();
          as('user2', MAY.user2);
          const personal = openAuditScan({title:'Personal audit', mode:'section',
            space:'user2', current:()=>true, finish(){}});
          assert.equal(personal.live.element.querySelector('.col-scan-debug').hidden, true);
          personal.sheet.close();
        """)
