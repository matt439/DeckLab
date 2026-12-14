"""Silent-first scanner visual cues, live printing-visibility overlay, HUD controls,
shared session Web Audio, and rear-camera torch feature detection."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class ScanFeedbackCuesTests(unittest.TestCase):
    def run_js(self, scenario):
        storage_fixture = """
          const stored = new Map();
          window.localStorage = {
            getItem: key => stored.has(key) ? stored.get(key) : null,
            setItem: (key, value) => stored.set(key, String(value)),
            removeItem: key => stored.delete(key),
          };
        """
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + storage_fixture + scenario)

    def test_peripheral_cue_flash_pulses_alternating_tokens_and_clears_after_timeout(self):
        self.run_js("""
          const frame = el('div', {class: 'col-scan-live-frame'});
          const guide = el('span', {class: 'col-scan-live-guide'});
          const snap = el('span', {class: 'col-scan-live-snap', hidden: true, text: '✓ Captured'});
          frame.append(guide, snap);
          const cues = colScanCues({frame, guide, snap});
          const flash = frame.querySelector('.col-scan-cue-flash');
          assert(flash && flash.getAttribute('aria-hidden') === 'true');
          assert.equal(cues.pulse('capture'), 'capture');
          assert.equal(flash.getAttribute('data-cue'), 'capture');
          const firstPulse = flash.getAttribute('data-pulse');
          assert(firstPulse === 'a' || firstPulse === 'b');
          assert.equal(cues.pulse('capture'), 'capture');
          assert.notEqual(flash.getAttribute('data-pulse'), firstPulse, 'Consecutive identical cues alternate pulse tokens');
          assert.equal(cues.pulse('confirmed'), 'added');
          assert.equal(flash.getAttribute('data-cue'), 'added');
          assert.equal(cues.pulse('partial'), 'review');
          assert.equal(flash.getAttribute('data-cue'), 'review');
          assert.equal(cues.pulse('duplicate'), 'duplicate');
          assert.equal(flash.getAttribute('data-cue'), 'duplicate');
          colScanSetData(guide, 'state', 'captured');
          assert.equal(cues.pulse('failed'), 'failed');
          assert.equal(guide.dataset.state, 'failed');
          flushTimers();
          assert.equal(flash.getAttribute('data-cue'), null);
          assert.equal(flash.getAttribute('data-pulse'), null);
        """)

    def test_stale_snap_badge_clears_immediately_on_uncertain_or_failed_review(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let respond;
          apiWrite = () => new Promise(resolve => { respond = resolve; });
          await start(ctx);
          const snap = ctx.live.element.querySelector('.col-scan-live-snap');
          const flash = ctx.live.element.querySelector('.col-scan-cue-flash');
          assert.equal(snap.textContent, '✓ Captured');
          await frames(card, 4);
          assert(!snap.hidden, 'Capture shows the snap badge');
          assert.equal(snap.textContent, '✓ Captured #1');
          assert.equal(flash.getAttribute('data-cue'), 'capture');
          // Resolve immediately (well before the 550ms hide timer) with an uncertain card.
          respond(GHALTA); await flush();
          assert(ctx.cameraReview && ctx.cameraReview.entry === ctx.unsure[0]);
          assert(snap.hidden, 'Entering uncertain card-check must clear the green snap badge immediately');
          assert.equal(flash.getAttribute('data-cue'), 'review');
          foot(ctx, 'discard-scan').click(); await flush();
          await frames(mat, 8);
          apiWrite = async () => { throw new ApiError(500, 'Scanner failed'); };
          await frames(card, 4);
          assert(snap.hidden, 'A failed scan must also clear the green snap badge immediately');
          assert.equal(flash.getAttribute('data-cue'), 'failed');
          ctx.sheet.close();
        """)

    def test_duplicate_scans_and_copy_stepper_pulse_qty_badge_and_latest_row(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          const withArt = {...ELVES, proposals: [
            {...ELVES.proposals[0], img_small: '/img/fdn/227/small'},
            ELVES.proposals[1],
          ]};
          apiWrite = async () => withArt;
          await start(ctx);
          const flash = ctx.live.element.querySelector('.col-scan-cue-flash');
          const latestRow = ctx.feedback.latestRow;
          const latest = ctx.feedback.latestToggle;
          const badge = latest.querySelector('.col-scan-qty-badge');
          const captured = ctx.feedback.indicators.querySelector('.col-scan-captured');
          assert(ctx.feedback.corrections.contains(latestRow));
          await frames(card, 10);
          assert(!latestRow.hidden && latestRow.contains(latest) && latestRow.contains(ctx.captureUndo));
          const thumb = latest.querySelector('.col-scan-latest-thumb');
          assert(thumb && thumb.classList.contains('col-scan-latest-image'));
          assert(badge.hidden, 'Single copy hides the duplicate quantity badge');
          assert.equal(latestRow.getAttribute('data-cue'), 'added');
          assert.equal(captured.getAttribute('data-cue'), 'added');
          // Second identical copy triggers the duplicate cue and pops the quantity badge.
          await frames(mat, 8);
          assert.equal(flash.getAttribute('data-cue'), 'ready');
          await frames(card, 10);
          assert.equal(ctx.pending[0].quantity, 2);
          assert.notEqual(flash.getAttribute('data-cue'), 'duplicate', 'No 2nd full-viewfinder flash on counted duplicate');
          assert.notEqual(flash.getAttribute('data-cue'), 'added', 'No 2nd full-viewfinder flash on counted card');
          assert.equal(latestRow.getAttribute('data-cue'), 'duplicate');
          assert.equal(captured.getAttribute('data-cue'), 'duplicate');
          assert(!badge.hidden && badge.textContent === '×2');
          const pulse2 = badge.getAttribute('data-pulse');
          assert(pulse2 === 'a' || pulse2 === 'b');
          // Incrementing and decrementing via the copy stepper updates and pulses the badge.
          latest.click();
          const plus = button(ctx.feedback.corrections, '+1');
          const minus = button(ctx.feedback.corrections, '−1');
          plus.click();
          assert.equal(ctx.pending[0].quantity, 3);
          assert.equal(badge.textContent, '×3');
          assert.notEqual(badge.getAttribute('data-pulse'), pulse2);
          minus.click(); minus.click();
          assert.equal(ctx.pending[0].quantity, 1);
          assert(badge.hidden, 'Reducing back to 1 copy hides the quantity badge');
          ctx.sheet.close();
        """)

    def test_shared_audio_context_survives_async_camera_session_switch_and_respects_silent_switch(self):
        self.run_js("""
          const contexts = [], tones = [], ramps = [];
          navigator.audioSession = {type: 'auto'};
          window.AudioContext = class FakeAudio {
            constructor() {
              this.state = 'suspended';
              this.currentTime = 0;
              this.destination = {};
              this.resumes = 0;
              this.closes = 0;
              this.primes = 0;
              this.listeners = new Map();
              contexts.push(this);
            }
            addEventListener(type, fn) {
              this.listeners.set(type, [...(this.listeners.get(type) || []), fn]);
            }
            fire(type) { for (const fn of this.listeners.get(type) || []) fn(); }
            resume() {
              this.resumes++;
              if (!this.blockResume) this.state = 'running';
              return Promise.resolve();
            }
            createBuffer() { return {}; }
            createBufferSource() {
              return {connect(){}, start: () => { this.primes++; }};
            }
            createOscillator() {
              return {type: 'sine', frequency: {}, connect(){}, disconnect(){},
                start() { tones.push([this.type, this.frequency.value]); },
                stop() { this.onended(); }};
            }
            createGain() {
              return {gain: {
                setValueAtTime(){},
                linearRampToValueAtTime(v) { ramps.push(v); },
                exponentialRampToValueAtTime(){},
              }, connect(){}, disconnect(){}};
            }
            close() { this.closes++; this.state = 'closed'; return Promise.resolve(); }
          };
          const cv = draw(), viewer = state.profile, route = routeToken;
          const current = () => cv.root.isConnected && state.profile === viewer && routeToken === route;
          let loadAdd;
          loadScannerAddView = () => new Promise(resolve => { loadAdd = resolve; });
          const session = openScanCamera({space: 'home', current});
          await flush();
          assert.equal(contexts.length, 1, 'Open camera creates one shared AudioContext synchronously');
          assert.equal(contexts[0].primes, 1, 'Primes iOS output once via a 1-sample silent buffer');
          assert.equal(navigator.audioSession.type, 'auto', 'Never hijacks iOS audioSession to bypass silent mode');
          // Async collection load disposes preview and opens Add: the same AudioContext must stay open and running.
          loadAdd(cv); await flush();
          assert.equal(session.active.sessionKey, 'add');
          assert.equal(contexts.length, 1, 'Async Add switch reuses the shared AudioContext');
          assert.equal(contexts[0].closes, 0, 'Disposing preview must not close the shared AudioContext');
          apiWrite = async () => ELVES;
          await frames(mat, 8);
          await frames(card, 10);
          assert(tones.some(([, freq]) => freq === 1040));
          assert(tones.some(([type, freq]) => type === 'sine' && freq === 640));
          assert(tones.some(([type, freq]) => type === 'triangle' && freq === 660));
          assert(tones.some(([type, freq]) => type === 'triangle' && freq === 990));
          assert(ramps.length > 0, 'Guarded anti-click attack envelope runs when supported');
          // Interrupt AudioContext (simulating iOS Safari interruption) and recover on statechange & pointerdown.
          const shared = contexts[0];
          const beforeResume = shared.resumes;
          shared.state = 'interrupted';
          shared.fire('statechange');
          await flush();
          assert.equal(shared.state, 'running');
          assert(shared.resumes > beforeResume, 'statechange recovers interrupted audio');
          shared.blockResume = true;
          shared.state = 'suspended';
          shared.fire('statechange');
          await flush();
          const soundBtn = session.active.live.element.querySelector('.col-scan-sound-toggle');
          assert.equal(soundBtn.getAttribute('data-audio-state'), 'locked');
          shared.blockResume = false;
          session.active.live.element.querySelector('.col-scan-camera-view').fire('pointerdown', {target: session.active.live.element});
          await flush();
          assert.equal(shared.state, 'running');
          assert.equal(soundBtn.getAttribute('data-audio-state'), 'ready');
          // Switching to an Audit target keeps reusing the same AudioContext.
          session.chooseAudit(); await flush();
          session.choose({key: 'storage/r1', label: 'Row 1', open: () => openAuditScan({
            title: 'Row 1', mode: 'section', space: 'home', current, scan: {available: true}, finish(){}})});
          await flush();
          assert.equal(contexts.length, 1);
          assert.equal(shared.closes, 0);
          assert.equal(navigator.audioSession.type, 'auto');
          // Closing the whole session releases the final owner and closes the shared AudioContext.
          colCloseSheets();
          assert.equal(shared.closes, 1);
        """)

    def test_hud_sound_toggle_and_settings_checkbox_stay_synced_and_persist(self):
        self.run_js("""
          const tones = [];
          window.AudioContext = class {
            state = 'running'; currentTime = 0;
            resume() { return Promise.resolve(); }
            createOscillator() { return {frequency:{}, connect(){}, disconnect(){},
              start() { tones.push(this.frequency.value); }, stop() { this.onended(); }}; }
            createGain() { return {gain:{setValueAtTime(){}, exponentialRampToValueAtTime(){}}, connect(){}, disconnect(){}}; }
            close() { return Promise.resolve(); }
          };
          const ctx = openScanSheet(draw());
          await start(ctx);
          const hud = ctx.live.element.querySelector('.col-scan-hud-actions');
          const soundBtn = hud.querySelector('.col-scan-sound-toggle');
          const settingsBtn = hud.querySelector('.col-scan-camera-settings');
          const soundCheck = ctx.feedback.cueControls.querySelector('input');
          assert(hud && soundBtn && settingsBtn);
          assert(!ctx.feedback.element.textContent.includes('Vibrate on detection'), 'Hide vibration row when unsupported');
          assert(!soundBtn.hidden);
          assert.equal(soundBtn.getAttribute('aria-pressed'), 'true');
          assert.equal(soundBtn.getAttribute('data-audio-state'), 'ready');
          assert(soundCheck.checked);
          // 1-tap mute on HUD syncs Settings checkbox and persists to localStorage.
          soundBtn.click(); await flush();
          assert.equal(soundBtn.getAttribute('aria-pressed'), 'false');
          assert.equal(soundBtn.getAttribute('data-audio-state'), 'muted');
          assert(!soundCheck.checked);
          assert(button(ctx.feedback.element, 'Test sound').disabled);
          assert.equal(local.get('scan-sound'), '0');
          tones.length = 0;
          ctx.feedback.capture('Live card 1');
          same(tones, []);
          ctx.sheet.close();
          // New batch starts muted from persisted preference.
          const next = openScanSheet(draw());
          await start(next);
          const nextBtn = next.live.element.querySelector('.col-scan-sound-toggle');
          const nextCheck = next.feedback.cueControls.querySelector('input');
          assert.equal(nextBtn.getAttribute('aria-pressed'), 'false');
          assert.equal(nextBtn.getAttribute('data-audio-state'), 'muted');
          assert(!nextCheck.checked);
          // Re-enabling in Settings syncs back to the HUD toggle and persists.
          nextCheck.checked = true; nextCheck.fire('change'); await flush();
          assert.equal(local.get('scan-sound'), '1');
          assert.equal(nextBtn.getAttribute('aria-pressed'), 'true');
          assert.equal(nextBtn.getAttribute('data-audio-state'), 'ready');
          next.feedback.capture('Live card 1');
          same(tones, [640]);
          next.sheet.close();
        """)

    def test_torch_feature_detection_toggle_handoff_and_clean_shutoff(self):
        self.run_js("""
          // Unsupported track hides the torch pill.
          const plainCtx = openScanSheet(draw());
          await start(plainCtx);
          assert(plainCtx.live.element.querySelector('.col-scan-torch').hidden);
          plainCtx.sheet.close();

          // Supported track shows the torch pill, toggles constraints, keeps state across handoff, and turns off on stop.
          const applied = [];
          let torchOn = false, rejectNext = false;
          const torchHardware = trackFixture();
          torchHardware.track.getCapabilities = () => ({torch: true});
          torchHardware.track.getSettings = () => ({deviceId: 'rear', torch: torchOn});
          torchHardware.track.applyConstraints = async constraints => {
            applied.push(constraints);
            if (rejectNext) throw Error('Hardware busy');
            torchOn = Boolean(constraints.advanced?.[0]?.torch);
          };
          navigator.mediaDevices.getUserMedia = async () => torchHardware.stream;
          const cv = draw(), viewer = state.profile, route = routeToken;
          const current = () => cv.root.isConnected && state.profile === viewer && routeToken === route;
          const session = openScanCamera({space: 'home', current, initialMode: 'add', cv});
          await flush();
          const torchBtn = session.active.live.element.querySelector('.col-scan-torch');
          assert(!torchBtn.hidden && torchBtn.getAttribute('aria-pressed') === 'false');
          torchBtn.click(); await flush();
          assert.equal(torchBtn.getAttribute('aria-pressed'), 'true');
          same(applied, [{advanced: [{torch: true}]}]);
          // Rejected constraint keeps the previous aria-pressed cleanly.
          rejectNext = true;
          torchBtn.click(); await flush();
          assert.equal(torchBtn.getAttribute('aria-pressed'), 'true');
          rejectNext = false;
          // Handoff to an Audit target keeps the physical torch lit and reflects pressed=true.
          session.chooseAudit(); await flush();
          session.choose({key: 'storage/r1', label: 'Row 1', open: () => openAuditScan({
            title: 'Row 1', mode: 'section', space: 'home', current, scan: {available: true}, finish(){}})});
          await flush();
          const auditTorch = session.active.live.element.querySelector('.col-scan-torch');
          assert(!auditTorch.hidden && auditTorch.getAttribute('aria-pressed') === 'true');
          assert.equal(torchHardware.track.stops, 0);
          // Closing the scanner turns torch off cleanly before stopping the track.
          colCloseSheets(); await flush();
          same(applied.at(-1), {advanced: [{torch: false}]});
          assert.equal(torchHardware.track.stops, 1);
        """)

    def test_live_printing_visibility_indicator_covers_clear_glare_clipped_low_and_name_only(self):
        self.run_js("""
          const cleanQuad = [[.15, .10], [.85, .10], [.85, .90], [.15, .90]];
          const clippedQuad = [[.00, .10], [.70, .10], [.70, .95], [.005, .992]];
          // Pure helper unit assertions across all 5 states.
          const clearInfo = colScanPrintingVisibility(cleanQuad, {footer: 12, issue: '', glareRegions: []}, false);
          assert.equal(clearInfo.state, 'clear');
          assert.equal(clearInfo.label, 'Set visible');
          assert.equal(clearInfo.corners.length, 4);
          assert.equal(colScanPrintingVisibility(cleanQuad, {footer: 12, issue: 'glare',
            glareRegions: [{field: 'title', corners: cleanQuad}]}, false).state, 'clear', 'Title-only glare leaves set visible');
          assert.equal(colScanPrintingVisibility(cleanQuad, {footer: 12, issue: '',
            glareRegions: [{field: 'collector', corners: cleanQuad}]}, false).state, 'glare');
          assert.equal(colScanPrintingVisibility(cleanQuad, {footer: 12, issue: '',
            glareRegions: [{field: 'symbol', corners: cleanQuad}]}, false).state, 'clear',
            'Symbol-only glare must not misattribute amber Glare on set to the bottom-left collector box');
          assert.equal(colScanPrintingVisibility(clippedQuad, {footer: 12, issue: '', glareRegions: []}, false).state, 'clipped');
          assert.equal(colScanPrintingVisibility(cleanQuad, {footer: 6.5, issue: '', glareRegions: []}, false).state, 'low');
          assert.equal(colScanPrintingVisibility(cleanQuad, {footer: 12, issue: 'blur', glareRegions: []}, false).state, 'low');
          assert.equal(colScanPrintingVisibility(cleanQuad, {footer: 12, issue: 'dark', glareRegions: []}, false).state, 'low');
          assert.equal(colScanPrintingVisibility(cleanQuad, {footer: 12, issue: '', glareRegions: []}, true).state, 'idle');
          assert.equal(colScanPrintingVisibility(null, {footer: 12, issue: '', glareRegions: []}, false).state, 'idle');

          // End-to-end DOM integration on the live scanner (storage/intake vs nameOnly deck audit).
          let mockQuality = {score: 4, hash: 1, title: 4, footer: 1.5, issue: 'blur', glareRegions: []};
          let mockQuad = cleanQuad;
          colOutlineFrame = () => mockQuad;
          colLiveTextQuality = () => ({...mockQuality, hash: ++mockQuality.hash});
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await start(ctx);
          const zone = ctx.live.element.querySelector('.col-scan-printing-zone');
          const cue = ctx.live.element.querySelector('.col-scan-printing-cue');
          const glareOverlay = ctx.live.element.querySelector('.col-scan-glare-overlay');
          assert(zone && cue && zone.hidden && cue.hidden);
          // 1. Low sharpness -> Focus set code (holds steady without premature capture).
          await frames(card, 1);
          assert(!zone.hidden && !cue.hidden);
          assert.equal(zone.getAttribute('data-state'), 'low');
          assert.equal(cue.getAttribute('data-state'), 'low');
          assert(cue.textContent.includes('Focus set code'));
          assert(zone.querySelector('polygon').getAttribute('points').split(' ').length === 4);
          assert(glareOverlay.hidden, 'Printing zone overlay stays separate from glare overlay');
          // 2. Glare on collector -> Glare on set.
          mockQuality = {score: 36, hash: 20, title: 12, footer: 12, issue: '',
            glareRegions: [{field: 'collector', corners: [[.18,.84],[.42,.84],[.42,.88],[.18,.88]]}]};
          await frames(card, 1);
          assert.equal(zone.getAttribute('data-state'), 'glare');
          assert.equal(cue.getAttribute('data-state'), 'glare');
          assert(cue.textContent.includes('Glare on set'));
          // 3. Clipped bottom-left -> Show bottom-left set.
          mockQuad = clippedQuad;
          mockQuality = {score: 4, hash: 40, title: 4, footer: 1.5, issue: 'blur', glareRegions: []};
          await frames(card, 1);
          assert.equal(zone.getAttribute('data-state'), 'clipped');
          assert.equal(cue.getAttribute('data-state'), 'clipped');
          assert(cue.textContent.includes('Show bottom-left set'));
          // 4. Clean frame after clearing mat -> Set visible, then capture clears back to idle.
          await frames(mat, 8);
          mockQuad = cleanQuad;
          mockQuality = {score: 36, hash: 60, title: 12, footer: 12, issue: '', glareRegions: []};
          await frames(card, 1);
          assert.equal(zone.getAttribute('data-state'), 'clear');
          assert.equal(cue.getAttribute('data-state'), 'clear');
          assert(cue.textContent.includes('Set visible'));
          await frames(card, 4);
          assert(zone.hidden && cue.hidden);
          assert.equal(zone.getAttribute('data-state'), 'idle');
          assert.equal(cue.getAttribute('data-state'), 'idle');
          ctx.sheet.close();

          // Deck box audit (nameOnly) keeps printing visibility indicator idle/hidden.
          mockQuad = cleanQuad;
          mockQuality = {score: 36, hash: 80, title: 12, footer: 12, issue: '', glareRegions: []};
          navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
          as('matt', MAY.admin);
          const deckCtx = openAuditScan({title: 'Main deck', space: 'home', mode: 'deck', current: () => true, finish(){}});
          await start(deckCtx);
          await frames(card, 1);
          const deckZone = deckCtx.live.element.querySelector('.col-scan-printing-zone');
          const deckCue = deckCtx.live.element.querySelector('.col-scan-printing-cue');
          assert.equal(deckZone.getAttribute('data-state'), 'idle');
          assert.equal(deckCue.getAttribute('data-state'), 'idle');
          assert(deckZone.hidden && deckCue.hidden);
          deckCtx.sheet.close();
        """)

    def test_hud_audio_listeners_do_not_leak_and_audio_primes_only_after_resume_runs(self):
        self.run_js("""
          const contexts = [];
          window.AudioContext = class FakeAudio {
            constructor() {
              this.state = 'suspended'; this.currentTime = 0; this.destination = {};
              this.primes = 0; this.blockResume = true;
              contexts.push(this);
            }
            addEventListener() {}
            resume() {
              if (!this.blockResume) this.state = 'running';
              return Promise.resolve();
            }
            createBuffer() { return {}; }
            createBufferSource() { return {connect(){}, start: () => { this.primes++; }}; }
            close() { this.state = 'closed'; return Promise.resolve(); }
          };
          assert.equal(colScanAudioListeners.size, 0);
          const idle = openScanSheet(draw());
          assert.equal(colScanAudioListeners.size, 2);
          idle.sheet.close();
          assert.equal(colScanAudioListeners.size, 0, 'Closing an unused scan sheet leaves zero audio listeners');

          navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
          const ctx = openScanSheet(draw());
          await start(ctx);
          assert.equal(colScanAudioListeners.size, 2, 'Active camera subscribes feedback + HUD sound pill');
          assert.equal(contexts[0].primes, 0, 'Suspended AudioContext must not prime before resume transitions to running');
          assert.equal(colScanSharedAudioPrimed, false);
          contexts[0].blockResume = false;
          await colScanAudioUnlock();
          assert.equal(contexts[0].state, 'running');
          assert.equal(contexts[0].primes, 1, 'Primes once after AudioContext actually reaches running');
          assert.equal(colScanSharedAudioPrimed, true);
          ctx.live.stop();
          await start(ctx);
          assert.equal(colScanAudioListeners.size, 2, 'Restarting camera keeps exactly one HUD listener');
          ctx.sheet.close();
          assert.equal(colScanAudioListeners.size, 0, 'Closing sheet tears down all audio listeners');

          // Neutral camera-session preview calls live.stop() + feedback.close() on close (no explicit dispose).
          const cv = draw(), viewer = state.profile, route = routeToken;
          const current = () => cv.root.isConnected && state.profile === viewer && routeToken === route;
          let loadAdd;
          loadScannerAddView = () => new Promise(resolve => { loadAdd = resolve; });
          const session = openScanCamera({space: 'home', current});
          await flush();
          assert.equal(colScanAudioListeners.size, 2);
          loadAdd(cv); await flush();
          assert.equal(colScanAudioListeners.size, 2, 'Disposing neutral preview cleans up its HUD listener');
          colCloseSheets();
          assert.equal(colScanAudioListeners.size, 0, 'Closing session leaves zero leaked audio listeners');
        """)

    def test_review_and_failed_bracket_pulse_survives_90ms_ticks_until_timeout_or_removal(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let respond;
          apiWrite = () => new Promise(resolve => { respond = resolve; });
          await start(ctx);
          const guide = ctx.live.element.querySelector('.col-scan-live-guide');
          await frames(card, 4);
          assert.equal(guide.dataset.state, 'clear');
          // Keep card latched (do not open modal review by using a name-only failure or paused review).
          respond({ok: true, space: 'home', unread: true, message: 'No text', proposals: []});
          await flush();
          if (ctx.cameraReview) { foot(ctx, 'camera').click(); await flush(); }
          // Trigger failed pulse while card is latched and verify subsequent 90ms ticks do not clobber it.
          colScanSetData(guide, 'state', 'clear');
          ctx.live.cues.pulse('failed');
          assert.equal(guide.dataset.state, 'failed');
          await frames(card, 2);
          assert.equal(guide.dataset.state, 'failed', '90ms ticks must not overwrite active failed bracket pulse');
          ctx.live.cues.pulse('review');
          assert.equal(guide.dataset.state, 'review');
          await frames(card, 2);
          assert.equal(guide.dataset.state, 'review', '90ms ticks must not overwrite active review bracket pulse');
          // Removing the card immediately transitions brackets out of the pulse state.
          await frames(mat, 4);
          assert.notEqual(guide.dataset.state, 'review');
          ctx.sheet.close();
        """)

    def test_printing_cue_updates_during_inline_and_modal_tilt_retry(self):
        self.run_js("""
          const cleanQuad = [[.15, .10], [.85, .10], [.85, .90], [.15, .90]];
          colOutlineFrame = () => cleanQuad;
          let quality = {score: 36, hash: 1, title: 12, footer: 12, issue: '', glareRegions: []};
          colLiveTextQuality = () => ({...quality, hash: ++quality.hash});
          const reading = {ok: true, space: 'home', read: {name: 'Llanowar Elves', name_exact: true, sets: ['FDN'], numbers: []},
            proposals: [{name: 'Llanowar Elves', set: 'fdn', collector_number: '227', how: 'name', finishes: ['nonfoil']}]};
          for (const inline of [true, false]) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = openScanSheet(draw());
            apiWrite = async () => reading;
            if (inline) {
              await start(ctx);
              await frames(card, 6);
            } else {
              drawScanResult(ctx, reading, 'Photo 1', null, 'QUJD');
              drawScanUnsure(ctx);
            }
            const trigger = button(ctx.cameraReview?.panel || ctx.checkList, 'Tilt and rescan');
            assert(trigger, 'Tilt and rescan trigger missing');
            trigger.click(); await flush();
            const host = inline ? ctx.live.element : [...document.querySelectorAll('dialog[open]')].at(-1);
            if (!inline) { clickText(host, 'Start live camera'); await flush(); }
            const zone = host.querySelector('.col-scan-printing-zone');
            const cue = host.querySelector('.col-scan-printing-cue');
            assert(zone && cue, 'Both printing zone and pill must be mounted in retry flow');
            quality = {score: 36, hash: 10, title: 12, footer: 12, issue: '',
              glareRegions: [{field: 'collector', corners: cleanQuad}]};
            await frames(card, 3);
            assert(!zone.hidden && !cue.hidden, 'Printing cue must stay visible during retry');
            assert.equal(zone.getAttribute('data-state'), 'glare');
            assert.equal(cue.getAttribute('data-state'), 'glare');
            quality = {score: 36, hash: 20, title: 12, footer: 12, issue: '', glareRegions: []};
            await frames(card, 3);
            assert.equal(zone.getAttribute('data-state'), 'clear');
            assert.equal(cue.getAttribute('data-state'), 'clear');
            clickText(host, 'Cancel retry'); await flush();
            assert(zone.hidden && cue.hidden, 'Cancelling retry clears printing cues');
            ctx.sheet.close();
          }
        """)

    def test_source_photo_collapse_before_thumb_ready_restores_fallback_placeholder(self):
        self.run_js("""
          let observeCb;
          globalThis.Blob = class {};
          globalThis.IntersectionObserver = class {
            constructor(cb) { observeCb = cb; }
            observe() {}
            disconnect() {}
          };
          URL.createObjectURL = () => 'blob:full-photo';
          URL.revokeObjectURL = () => {};
          const ctx = openScanSheet(draw());
          const entry = {id: 1, source: 'Live card 1'};
          colScanHoldPhoto(ctx, entry, 'QUJD', null);
          const frame = ctx.reviewPhotos.get(entry);
          const preview = colScanPhotoPreview(ctx, entry);
          colScanGuardPhotoThumb(preview, frame);
          const img = preview.querySelector('summary').querySelector('img');
          const fallback = preview.querySelector('.col-scan-photo-empty');
          assert(img && fallback && !fallback.hidden && img.classList.contains('col-scan-photo-pending'));
          // Expand before thumbUrl exists: full photo loads and hides fallback.
          preview.open = true; preview.fire('toggle');
          img.complete = true; img.naturalWidth = 100; img.fire('load');
          assert(fallback.hidden && !img.classList.contains('col-scan-photo-pending'));
          // Collapse before thumbUrl finishes: src is removed and fallback must reappear (no broken 1x1 gap).
          preview.open = false; preview.fire('toggle');
          assert.equal(img.getAttribute('src'), null);
          assert(!fallback.hidden, 'Collapsing before thumbUrl loads must restore fallback placeholder');
          assert(img.classList.contains('col-scan-photo-pending'));
          // Once thumbnail finishes loading, image returns cleanly.
          frame.thumbUrl = 'blob:thumb-photo';
          img.setAttribute('src', frame.thumbUrl);
          img.complete = true; img.naturalWidth = 40; img.fire('load');
          assert(fallback.hidden && !img.hidden && !img.classList.contains('col-scan-photo-pending'));
          // A broken thumbnail (error -> complete with naturalWidth 0) must stay hidden on toggle.
          img.complete = true; img.naturalWidth = 0; img.fire('error');
          assert(img.hidden && !fallback.hidden);
          preview.open = true; preview.fire('toggle');
          assert(img.hidden && !fallback.hidden, 'Toggling open a broken photo keeps fallback visible');
          preview.open = false; preview.fire('toggle');
          assert(img.hidden && !fallback.hidden, 'Toggling closed a broken photo keeps broken img hidden');
          ctx.sheet.close();
        """)

    def test_low_light_torch_nudge_and_camera_warmup_with_30fps_constraints(self):
        self.run_js("""
          // 1. Low-light torch nudge activates after 8 dim frames when torch is supported and off.
          let torchOn = false;
          const torchTrack = trackFixture();
          torchTrack.track.getCapabilities = () => ({torch: true});
          torchTrack.track.getSettings = () => ({torch: torchOn});
          torchTrack.track.applyConstraints = async c => { torchOn = Boolean(c?.advanced?.[0]?.torch); };
          const requestedConstraints = [];
          navigator.mediaDevices.getUserMedia = async constraints => {
            requestedConstraints.push(constraints);
            return torchTrack.stream;
          };
          const warms = [];
          colScanWarmScanner = realWarmScanner;
          apiWrite = async (path, body, method, options) => {
            warms.push({path, body, method, options});
            if (path === '/api/collection/scan-warm') throw new Error('offline server');
            return ELVES;
          };
          const ctx = openScanSheet(draw());
          await start(ctx);
          same(requestedConstraints[0].video.frameRate, {ideal: 30, min: 15});
          assert.equal(warms.length, 1, 'Live camera open triggers one non-blocking warm-up ping');
          same([warms[0].path, warms[0].body, warms[0].method], ['/api/collection/scan-warm', {space: 'home'}, 'POST']);
          assert(ctx.live.active, 'Warm-up rejection must never interrupt camera startup');

          const torch = ctx.live.element.querySelector('.col-scan-torch');
          assert(torch && !torch.hidden);
          assert.equal(torch.getAttribute('data-nudge'), null);
          const dimDesk = new Uint8Array(40 * 56).fill(40);
          await frames(dimDesk, 10);
          assert.equal(torch.getAttribute('data-nudge'), null, 'Empty dark desk during waiting must not nudge torch');
          const dimCard = Uint8Array.from(card, v => Math.round(v * .45));
          const realQuality = colLiveTextQuality;
          let darkSteady = true;
          colLiveTextQuality = () => darkSteady
            ? {hash: 1, title: 4, footer: 4, score: 12, issue: 'dark', glareRegions: []}
            : {hash: 2, title: 18, footer: 18, score: 54, issue: '', glareRegions: []};
          await frames(dimCard, 10);
          assert.equal(torch.getAttribute('data-nudge'), 'low-light', 'Persistent dim steady card nudges torch pill');
          assert(torch.getAttribute('aria-label').includes('low light'));
          torch.click(); await flush();
          assert.equal(torch.getAttribute('aria-pressed'), 'true');
          assert.equal(torch.getAttribute('data-nudge'), null, 'Enabling torch clears low-light nudge');
          torch.click(); await flush();
          await frames(dimDesk, 6);
          await frames(dimCard, 10);
          assert.equal(torch.getAttribute('data-nudge'), 'low-light');
          darkSteady = false;
          await frames(dimDesk, 6);
          await frames(card, 3);
          assert.equal(torch.getAttribute('data-nudge'), null, 'Bright steady card clears low-light nudge');
          colLiveTextQuality = realQuality;
          ctx.live.stop(); ctx.sheet.close();
        """)

    def test_silent_mode_capture_badge_action_pill_wait_clear_and_early_dismiss(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await start(ctx);
          const snap = ctx.live.element.querySelector('.col-scan-live-snap');
          const status = ctx.live.element.querySelector('.col-scan-live-status');
          const guide = ctx.live.element.querySelector('.col-scan-live-guide');
          const emptyGuide = ctx.live.element.querySelector('.col-scan-empty-guide');

          // Card #1 capture: top badge shows numbered confirmation; bottom pill is action-only neutral clear.
          await frames(card, 4);
          assert(!snap.hidden && snap.textContent === '✓ Captured #1');
          assert.equal(guide.dataset.state, 'clear');
          assert.equal(status.dataset.state, 'clear');
          assert(status.textContent.includes('Move card out for next.'));
          assert(!status.textContent.includes('Captured.'), 'Bottom pill must not repeat Captured.');

          // Still latched at 630ms: top badge clears, neutral clear state remains.
          await frames(card, 7);
          assert(snap.hidden, 'Snap badge clears after ~550ms');
          assert.equal(guide.dataset.state, 'clear');
          assert.equal(status.dataset.state, 'clear');

          // Latched >= 1,800ms: flips brackets and status pill to amber wait-clear; >= 2,000ms offers Guide is empty.
          await frames(card, 14);
          assert.equal(guide.dataset.state, 'wait-clear');
          assert.equal(status.dataset.state, 'wait-clear');
          assert(status.textContent.includes('Clear the corners to scan next.'));
          await frames(card, 3);
          assert(!emptyGuide.hidden, 'Guide is empty recovery still appears at >=2000ms during wait-clear');

          // Remove card and capture #2: moving card out early dismisses ✓ Captured #2 before 550ms.
          await frames(mat, 4);
          await frames(card, 4);
          assert(!snap.hidden && snap.textContent === '✓ Captured #2');
          // One shifted/leaving frame at +90ms (<550ms) clears the top snap badge early.
          const moved = Uint8Array.from(mat, (_, i) => ((Math.floor((i % 40) / 5) + Math.floor(Math.floor(i / 40) / 7)) % 2 ? 120 : 60));
          await frames(moved, 1);
          assert(snap.hidden, 'Moving card out clears top snap badge early before 550ms');
          ctx.live.stop(); ctx.sheet.close();
        """)

    def test_silent_mode_single_green_flash_hud_count_chip_and_consistent_tray_reading(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          const resolvers = [];
          apiWrite = () => new Promise(resolve => { resolvers.push(resolve); });
          await start(ctx);
          const flash = ctx.live.element.querySelector('.col-scan-cue-flash');
          const hudCount = ctx.live.element.querySelector('.col-scan-hud-count');
          const latestRow = ctx.feedback.latestRow;
          const latestReading = ctx.feedback.latestReading;
          const latestToggle = ctx.feedback.latestToggle;
          assert(hudCount && hudCount.hidden, 'HUD count chip starts hidden at zero');
          assert(latestReading && latestReading.hidden);

          // Card #1 captured: 1 green capture flash, HUD chip shows #1, inline tray shows Reading #1….
          await frames(card, 4);
          assert.equal(flash.getAttribute('data-cue'), 'capture');
          assert(!hudCount.hidden && hudCount.textContent === '#1');
          assert(!latestRow.hidden && !latestReading.hidden);
          assert.equal(latestReading.textContent, 'Reading #1…');
          assert(latestToggle.hidden, 'Card #1 uses consistent inline Reading #1… without redundant Captured #1 toggle');

          // Clear shutter flash, then settle Card #1 as added: NO 2nd green flash; HUD chip shows 1 to add.
          flushTimers();
          assert.equal(flash.getAttribute('data-cue'), null);
          resolvers.shift()(ELVES); await flush();
          assert.equal(flash.getAttribute('data-cue'), null, 'Settling added card must not fire a 2nd full-viewfinder flash');
          assert(latestReading.hidden, 'Reading indicator clears once settled');
          assert(!latestToggle.hidden && latestToggle.textContent.includes('Llanowar Elves'));
          assert(!hudCount.hidden && hudCount.textContent === '1 to add');

          // Card #2 captured while OCR is still pending: inline tray immediately shows Reading #2… while #1 stays clickable.
          await frames(mat, 4);
          await frames(card, 4);
          assert.equal(flash.getAttribute('data-cue'), 'capture');
          assert(!latestReading.hidden && latestReading.textContent === 'Reading #2…',
            'Card #2 must show inline Reading #2… immediately instead of freezing on #1');
          assert.equal(latestToggle.dataset.source, 'Live card 1', 'Card #1 remains accessible while #2 reads');
          flushTimers();
          resolvers.shift()(ELVES); await flush();
          assert.equal(flash.getAttribute('data-cue'), null, 'Duplicate added card must not fire a 2nd full-viewfinder flash');
          assert(latestReading.hidden);
          assert.equal(hudCount.textContent, '2 to add');
          assert.equal(latestToggle.dataset.source, 'Live card 2');

          // Review and failed results still fire amber/red viewfinder flashes.
          await frames(mat, 4);
          await frames(card, 4);
          flushTimers();
          resolvers.shift()(GHALTA); await flush();
          assert.equal(flash.getAttribute('data-cue'), 'review', 'Uncertain card still fires amber viewfinder flash');
          foot(ctx, 'discard-scan').click(); await flush();
          await frames(mat, 8);
          apiWrite = async () => { throw new ApiError(500, 'Read failed'); };
          await frames(card, 4);
          assert.equal(flash.getAttribute('data-cue'), 'failed', 'Failed card still fires red viewfinder flash');
          ctx.live.stop(); ctx.sheet.close();
        """)

    def test_vibrate_toggle_is_hidden_on_fine_pointer_non_touch_desktop(self):
        self.run_js("""
          navigator.vibrate = () => true;
          window.matchMedia('(hover: hover) and (pointer: fine)').matches = true;
          window.matchMedia('(any-pointer: coarse)').matches = false;
          const desktop = colScanFeedback(false);
          assert(!desktop.element.textContent.includes('Vibrate on detection'));
          window.matchMedia('(any-pointer: coarse)').matches = true;
          const touch = colScanFeedback(false);
          assert(touch.element.textContent.includes('Vibrate on detection'));
        """)


if __name__ == "__main__":
    unittest.main()
