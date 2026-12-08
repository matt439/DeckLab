"""Bound the one-attempt diagnostic recording and keep each download with its owner."""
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
          const start = () => click('Record next scan');
          const save = () => click('Download scan recording');
          const stats = () => downloads.at(-1);
        """ + scenario)

    def test_first_presentation_retains_exact_payload_and_result(self):
        self.run_js("""
          debug.event('off'); let sampled = 0;
          debug.sample({}, () => { sampled++; }); assert.equal(sampled, 0);
          start();
          debug.capture('Live card 1', {mode:'auto'});
          debug.images('Live card 1', 'first', 'alternate');
          debug.recognition('Live card 1', {selected_frame:'alternate'});
          debug.capture('Live card 2'); debug.images('Live card 2', 'wrong');
          debug.outcome('Live card 2', {status:'partial'});
          assert(debug.active); assert.equal(debug.source, 'Live card 1'); now += 42.5;
          debug.outcome('Live card 1', {status:'added'}); assert(!debug.active);
          debug.error('Live card 1', {message:'late'}); save(); save();
          assert.equal(downloads.length, 2); same(downloads[0], downloads[1]);
          same(stats().captures, [{source:'Live card 1', mode:'auto', ms:0, photo:'first',
            alternate_photo:'alternate', recognition:{selected_frame:'alternate'}, outcome:{status:'added'}}]);
          same(stats().events, []); same(stats().motion, [{ms:0,action:'snapshot',samples:0}]);
          assert.equal(stats().duration_ms, 43); assert.equal(stats().end_reason, 'recognition-finished');
          assert.equal(stats().format, 'decklab-scan-debug'); assert.equal(stats().version, 1);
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
          for (let i=0; i<430; i++) { debug.event('state', {i}); debug.motion('frame', {i}, now + i + .25); }
          now += 24000; flushTimers(); save();
          same(stats().samples.map(s => s.photo), ['card1','card2','card3']);
          same(stats().events.map(e => e.i), Array.from({length:160}, (_, i) => i+270));
          assert.equal(stats().dropped_events,270); assert.equal(stats().motion.length,400);
          assert.equal(stats().motion[1].ms, 6000.25);
          assert.equal(stats().dropped_motion,31); same(stats().captures, []);
          assert.equal(stats().end_reason,'no-capture-timeout');
        """)

    def test_failed_encoding_stalled_read_and_discarded_timer(self):
        self.run_js("""
          const timers = new Map(); let key=0;
          globalThis.setTimeout = (fn, ms) => { timers.set(++key, [fn, ms]); return key; };
          globalThis.clearTimeout = id => timers.delete(id);
          start();
          const [stale, delay] = [...timers.values()][0]; assert.equal(delay, 30000);
          click('Discard recording'); start(); stale(); assert(debug.active);
          debug.capture('Live card 4'); assert.equal(timers.size,1);
          const [timeout, grace] = [...timers.values()][0]; assert.equal(grace,45000);
          debug.images('Live card 4', 'saved'); timeout(); save();
          assert.equal(stats().end_reason, 'recognition-timeout'); assert.equal(stats().captures[0].photo,'saved');
          click('Discard recording'); start(); debug.capture('Live card 5');
          debug.error('Live card 5', {stage:'encoding'}); save(); assert.equal(stats().end_reason,'scan-error');
          same(stats().captures[0].error, {stage:'encoding'}); assert.equal(stats().captures[0].photo,undefined);
          click('Discard recording'); start(); current=false;
          debug.stop(); current=true; save(); assert.equal(downloads.length,2); assert(!debug.source);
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
          const record = button(debug.element, 'Record next scan'), stop = button(debug.element, 'Stop recording'),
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
