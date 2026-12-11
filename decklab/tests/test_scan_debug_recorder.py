"""Bound multi-card diagnostic recordings and keep each download with its owner."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class ScanDebugRecorderTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, """
          let now = 100.125, current = true, downloads = [], changes = [];
          globalThis.performance = {now: () => now};
          globalThis.Blob = class { constructor(parts) { this.text = parts.join(''); } };
          URL.createObjectURL = blob => { downloads.push(JSON.parse(blob.text)); return 'blob:recording'; };
          URL.revokeObjectURL = () => {};
          const debug = colScanDebug({current: () => current, onChange: value => changes.push(value),
            onStart: () => debug.motion('snapshot', {samples:0})});
          main.append(debug.element);
          const click = words => button(debug.element, words).click();
          const start = () => click('Record scans');
          const save = () => click('Download scan recording');
          const stats = () => downloads.at(-1);
        """ + scenario)

    def test_a_finish_answer_records_the_original_question_and_its_effort_separately(self):
        self.run_js("""
          start();
          debug.capture('Live card 1');
          debug.firstRead('Live card 1','finish_first');
          debug.outcome('Live card 1', {status:'review', storage_review:'finish_first'});
          debug.capture('Live card 2');
          debug.firstRead('Live card 2','finish_only');
          debug.outcome('Live card 2', {status:'review', storage_review:'finish_only'});
          debug.capture('Live card 3');
          debug.error('Live card 3', {stage:'encoding'});
          debug.firstRead('Live card 3','printing_check');
          debug.stop();
          debug.finishChoice('Live card 1','printing_check');
          debug.finishChoice('Live card 1','finish_only');
          debug.finishChoice('Live card 2','printing_check');
          save();
          const [one,two,three] = stats().captures;
          assert.equal(one.outcome.storage_review,'finish_first');
          assert.equal(one.storage_review,'printing_check');
          assert.equal(two.outcome.storage_review,'finish_only');
          assert.equal(two.storage_review,'finish_only');
          assert.equal(three.storage_review,'printing_check');
        """)

    def test_multiple_queued_presentations_retain_their_own_payload_and_result(self):
        self.run_js("""
          debug.event('off'); let sampled = 0;
          debug.sample({}, () => { sampled++; }); assert.equal(sampled, 0);
          start();
          debug.capture('Live card 1', {mode:'auto'});
          debug.images('Live card 1', 'first', 'alternate');
          debug.recognition('Live card 1', {selected_frame:'alternate'});
          debug.capture('Live card 2'); debug.images('Live card 2', 'second');
          debug.outcome('Live card 2', {status:'partial'});
          assert(debug.active); now += 42.5;
          debug.outcome('Live card 1', {status:'added'}); assert(debug.active);
          debug.error('Live card 1', {message:'late'}); click('Stop recording'); save(); save();
          assert.equal(downloads.length, 2); same(downloads[0], downloads[1]);
          same(stats().captures, [{source:'Live card 1', mode:'auto', ms:0, photo:'first',
            alternate_photo:'alternate', recognition:{selected_frame:'alternate'}, outcome:{status:'added'}},
            {source:'Live card 2', ms:0, photo:'second', outcome:{status:'partial'}}]);
          same(stats().events, []); same(stats().motion, [{ms:0,action:'snapshot',samples:0}]);
          assert.equal(stats().duration_ms, 43); assert.equal(stats().end_reason, 'manual');
          assert.equal(stats().format, 'decklab-scan-debug'); assert.equal(stats().version, 2);
          same(changes, ['recording','ready']);
          current = false; save(); assert.equal(downloads.length, 2);
          debug.discard(); current = true; save(); assert.equal(downloads.length, 2);
          same(changes, ['recording','ready','idle']);
        """)

    def test_timed_out_detector_run_retains_card_samples_and_bounded_timeline(self):
        self.run_js("""
          start();
          const sample = (photo, background) => debug.sample({background}, () => 'data:image/jpeg;base64,' + photo);
          sample('empty', true); now += 1500; sample('card1', false);
          sample('too soon', false); now += 1500; sample('card2', false);
          now += 1500; sample('card3', false); now += 1500; sample('empty again', true);
          for (let i=0; i<1230; i++) { debug.event('state', {i}); debug.motion('frame', {i}, now + i + .25); }
          now += 600000; flushTimers(); save();
          same(stats().samples.map(s => s.photo), ['card1','card2','card3']);
          same(stats().events.map(e => e.i), Array.from({length:160}, (_, i) => i+1070));
          assert.equal(stats().dropped_events,1070); assert.equal(stats().motion.length,1200);
          assert.equal(stats().motion[1].ms, 6000.25);
          assert.equal(stats().dropped_motion,31); same(stats().captures, []);
          assert.equal(stats().end_reason,'time-limit');
        """)

    def test_tilt_records_handling_time_on_its_first_capture_even_after_stop(self):
        self.run_js("""
          start();
          debug.capture('Live card 1');
          debug.outcome('Live card 1', {status:'partial'});
          assert.equal(debug.beginTilt('Live card 2'), undefined);
          const finish = debug.beginTilt('Live card 1');
          click('Stop recording'); now += 3200;
          finish('resolved', 'Forest', {set:'fdn',collector_number:'280',finish:'nonfoil',owned:18});
          finish('cancelled');
          const stale = debug.beginTilt('Live card 1');
          save();
          const [first] = stats().captures;
          same(first.outcome, {status:'partial'});
          same(first.review, [{action:'guided-tilt',ms:3200,duration_ms:3200,outcome:'resolved',
            name:'Forest',set:'fdn',collector_number:'280',finish:'nonfoil'}]);
          click('Discard recording'); start(); debug.capture('Live card 1');
          stale('conflict'); debug.outcome('Live card 1', {status:'partial'});
          click('Stop recording'); save();
          assert.equal(stats().captures[0].review, undefined);
        """)

    def test_failed_encoding_stalled_read_and_discarded_timer(self):
        self.run_js("""
          const timers = new Map(); let key=0;
          globalThis.setTimeout = (fn, ms) => { timers.set(++key, [fn, ms]); return key; };
          globalThis.clearTimeout = id => timers.delete(id);
          start();
          const [stale, delay] = [...timers.values()][0]; assert.equal(delay, 600000);
          click('Discard recording'); start(); stale(); assert(debug.active);
          debug.capture('Live card 4'); assert.equal(timers.size,1);
          const [timeout, grace] = [...timers.values()][0]; assert.equal(grace,600000);
          debug.images('Live card 4', 'saved'); timeout();
          const [giveUp, wait] = [...timers.values()][0]; assert.equal(wait, 45000);
          giveUp(); save();
          assert.equal(stats().capture_end_reason, 'time-limit'); assert.equal(stats().end_reason, 'recognition-timeout');
          assert.equal(stats().captures[0].photo,'saved');
          click('Discard recording'); start(); debug.capture('Live card 5');
          debug.error('Live card 5', {stage:'encoding'}); assert(debug.active); click('Stop recording'); save();
          same(stats().captures[0].error, {stage:'encoding'}); assert.equal(stats().captures[0].photo,undefined);
          click('Discard recording'); start(); current=false;
          debug.stop(); current=true; save(); assert.equal(downloads.length,2); assert(!debug.owns('Live card 5'));
        """)

    def test_capture_and_image_limits_retain_the_last_result_and_omit_whole_bursts(self):
        self.run_js("""
          start();
          const frame = 'A'.repeat(4 * 1024 * 1024);
          for (let i = 1; i <= 100; i++) {
            const source = 'Live card ' + i;
            debug.capture(source);
            if (i <= 7) debug.images(source, frame, frame);
            if (i !== 7) debug.outcome(source, {status:'added'});
          }
          assert(!debug.active && debug.owns('Live card 7'), 'Finishing the accepted cards');
          debug.capture('Live card 101'); assert(!debug.owns('Live card 101'));
          debug.error('Live card 7', {stage:'request'}); assert(!debug.active); save();
          assert.equal(stats().end_reason,'capture-limit'); assert.equal(stats().captures.length,100);
          assert(stats().captures.slice(0, 6).every(c => c.photo === frame && c.alternate_photo === frame));
          const skipped = stats().captures[6];
          assert(skipped.images_omitted && !skipped.photo && !skipped.alternate_photo && skipped.error);
          same(stats().captures[6].error, {stage:'request'});
        """)

    def test_server_send_keeps_twenty_ordered_capture_references_and_leaves_phone_download_intact(self):
        self.run_js("""
          as('matt', MAY.admin);
          const recorder = colScanDebug({space:'home', current:()=>current});
          main.append(recorder.element);
          const act = label => button(recorder.element,label).click();
          const uploads = [];
          apiWrite = async (path, body) => {
            assert.equal(path,'/api/collection/scan-diagnostics'); uploads.push(body);
            return {ok:true, id:'fixture-recording', captures:20, with_photos:19};
          };
          act('Record scans');
          const primary = 'A'.repeat(512 * 1024), alternate = 'B'.repeat(256 * 1024), references = [];
          for (let number = 1; number <= 20; number++) {
            const source = 'Live card ' + number;
            recorder.capture(source); recorder.images(source, primary, alternate);
            references.push(recorder.request(source));
            recorder.recognition(source, {selected_frame:number % 2 ? 'primary' : 'alternate'});
            recorder.outcome(source, {result:number % 2 ? 'review' : 'added'});
          }
          recorder.capture('Live card 21');
          assert(!recorder.active && !recorder.owns('Live card 21'));
          recorder.review('Live card 3', 'identified', {name:'Forest'});
          assert.equal(uploads.length,0);
          act('Send diagnostics to PC'); await flush();
          assert.equal(uploads.length,1);
          const {recording, session} = uploads[0];
          assert.match(session,/^[0-9a-f]{32}$/);
          same(references, Array.from({length:20}, (_, i) => ({diagnostics:true, recording:{id:session, capture:i + 1}})));
          assert.equal(recording.transfer,'server');
          assert.equal(recording.end_reason,'capture-limit');
          assert.equal(recording.captures.length,20);
          assert(recording.captures.every(c => !c.photo && !c.alternate_photo && c.outcome && c.recognition));
          assert(colScanDiagnosticJsonBytes(uploads[0]) < 20 * 1024);
          assert.equal(recording.captures[2].review[0].name,'Forest');
          assert(recorder.element.textContent.includes('19 of 20 scans have server photos'));
          act('Download scan recording');
          assert(!stats().transfer && stats().captures.every(c => c.photo === primary && c.alternate_photo === alternate));
          act('Clear local recording');
          assert.equal(uploads.length,1);
        """)

    def test_server_send_envelope_fits_with_twenty_verbose_captures_and_keeps_the_evidence(self):
        self.run_js("""
          as('matt', MAY.admin);
          const words = '界'.repeat(200), lines = Array(60).fill(words);
          const stages = Array(64).fill({stage:'ocr', lines:Array(12).fill(words)});
          const candidate = {name:'Forest', set:'fdn', collector_number:'275', how:'name and number', finish:'nonfoil'};
          const motion = Array(1200).fill({action:'frame', luma:'A'.repeat(2988)});
          const samples = Array(3).fill({photo:'B'.repeat(192 * 1024)});
          const captures = Array.from({length:20}, (_, index) => ({source:'Live card ' + (index + 1), photo:'C'.repeat(64 * 1024),
            shown_choices:[candidate], outcome:{result:'added'},
            recognition:colScanBoundTrace({lines, diagnostics:stages, proposals:Array(36).fill(candidate)})}));
          captures[19].review = [{action:'replaced', name:'Mountain'}];
          captures[19].photo = 'D'.repeat(2 * 1024 * 1024);
          const recording = colScanServerRecording({motion, samples, captures});
          const envelope = {profile:'matt', space:'home', session:'f'.repeat(32), recording};
          assert(colScanDiagnosticJsonBytes(envelope) <= COL_SCAN_DIAGNOSTIC_BODY_MAX);
          assert.equal(recording.motion.length,1200);
          same(recording.samples, samples);
          assert(recording.captures.every(c => c.outcome && c.shown_choices.length === 1 && !c.photo));
          assert.equal(recording.captures[19].review[0].name,'Mountain');
          assert(recording.captures[0].recognition.diagnostics.length > 0);
          assert.equal(recording.captures[0].recognition.lines.length,60);
          assert.equal(captures[0].photo.length,64 * 1024);
        """)

    def test_full_recording_bounds_each_deep_trace_and_keeps_its_final_decision(self):
        self.run_js("""
          start();
          const source = 'Live card 1';
          debug.capture(source);
          const trace = Array(64).fill({stage:'ocr', lines:Array(12).fill('界'.repeat(160))});
          trace[63] = {stage:'result', selected_frame:'alternate'};
          debug.recognition(source, {diagnostics:trace});
          debug.outcome(source, {status:'review'});
          click('Stop recording'); save();
          const logged = stats().captures[0].recognition;
          assert(logged.diagnostics_abbreviated);
          assert(logged.diagnostics.length > 1 && logged.diagnostics.length < trace.length);
          assert(colScanDiagnosticJsonBytes(logged.diagnostics) <= COL_SCAN_DIAGNOSTIC_TRACE_MAX);
          same(logged.diagnostics.at(-1), trace.at(-1));
        """)

    def test_stop_freezes_presentations_and_offers_an_immediate_partial_download(self):
        self.run_js("""
          start(); debug.capture('Live card 1'); debug.capture('Live card 2');
          debug.outcome('Live card 1', {status:'added'});
          click('Stop recording'); same(changes, ['recording','finishing']);
          debug.capture('Live card 3'); assert(!debug.owns('Live card 3'));
          debug.sample({}, () => assert.fail('Guide sampling continued after Stop'));
          debug.images('Live card 2', 'queued');
          debug.event('request', {source:'Live card 2'});
          debug.event('request', {source:'Live card 3'});
          save(); same(changes, ['recording','finishing']);
          assert.equal(stats().end_reason, 'download-before-results');
          same(stats().events.map(e => e.source), ['Live card 2']);
          same(stats().captures.map(c => c.source), ['Live card 1', 'Live card 2']);
          assert.equal(stats().captures[1].photo, 'queued');
          debug.outcome('Live card 2', {status:'added'}); same(changes, ['recording','finishing','ready']);
          save(); assert.equal(stats().end_reason, 'manual');
          assert.equal(downloads[0].captures[1].outcome, undefined);
          same(stats().captures[1].outcome, {status:'added'});
        """)

    def test_manual_recording_keeps_the_seen_outline_after_the_card_is_removed(self):
        self.run_js("""
          start();
          const seen = {width:2, height:2, luma:new Uint8Array(4), corners:[[0,0],[1,0],[1,1],[0,1]]};
          const sample = (photo, corners) => {
            now += 1500;
            debug.sample({background:false, state:'manual'}, () => 'data:image/jpeg;base64,' + photo, {...seen, corners});
          };
          sample('seen', seen.corners);
          for (let i=0; i<5; i++) sample('empty'+i, null);
          click('Stop recording'); save();
          assert.equal(stats().samples.length,3);
          assert(stats().samples.some(frame => frame.photo === 'seen' && frame.outline_input.corners));
          assert.equal(stats().samples.at(-1).photo,'empty4');
        """)

    def test_keyboard_focus_follows_explicit_recorder_actions(self):
        self.run_js("""
          const record = button(debug.element, 'Record scans'), stop = button(debug.element, 'Stop recording'),
            download = button(debug.element, 'Download scan recording'), discard = button(debug.element, 'Discard recording');
          record.focus(); record.click(); assert.equal(document.activeElement, stop);
          stop.click(); assert.equal(document.activeElement, download);
          discard.focus(); discard.click(); assert.equal(document.activeElement, record);
          record.click(); discard.focus(); discard.click(); assert.equal(document.activeElement, record);
          record.click(); main.focus(); debug.capture('Live card 1'); debug.outcome('Live card 1', {});
          assert.equal(document.activeElement, main); debug.discard(); assert.equal(document.activeElement, main);
        """)

    def test_guide_jpeg_failure_preserves_detector_pixels_and_the_last_usable_photo(self):
        self.run_js("""
          start();
          const outline = {width:3, height:3, luma:new Uint8Array(9), corners:null};
          debug.sample({background:true}, () => 'data:image/jpeg;base64,QUJD');
          const failures = [() => { throw Error('snapshot lost'); }, () => 'data:,',
            () => 'data:image/jpeg;base64,' + 'A'.repeat(192 * 1024 + 1)];
          for (let i=0; i<failures.length; i++) {
            now += 1500;
            outline.luma[0] = i+1;
            debug.sample({background:false}, failures[i], outline);
          }
          click('Stop recording'); save();
          const {samples, events} = stats();
          assert.equal(samples.length, 3);
          same(samples.map(sample => sample.photo || null), ['QUJD',null,null]);
          same(samples.slice(1).map(s => atob(s.outline_input.luma).charCodeAt(0)), [2,3]);
          assert.equal(events.filter(e => e.type === 'sample-unavailable').length, 3);
        """)
