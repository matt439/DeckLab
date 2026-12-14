"""WS-A/WS-D client tests: outline bottom-rim fix, strip-only ROI, rVFC/timeout cadence,
deferred review mode, lazy live printing comparisons, and align border debounce."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class ScanDeferReviewAndSmoothnessTests(unittest.TestCase):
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

    def test_outline_bottom_rim_skips_collector_bump_while_keeping_playmat_seam_guard(self):
        self.run_js(r"""
          const width = 100, height = 140, left = 14, right = 88, top = 16, bottom = 122;
          const innerBottom = 113; // ~8.5% dark bottom border (9 px in 100x140 sample)
          function makeCard({collectorBump = false, bumpGray = 85, bumpHeight = 2} = {}) {
            const frame = new Uint8Array(width * height).fill(188);
            for (let y = top; y <= bottom; y++) for (let x = left; x <= right; x++) {
              let gray = 20;
              if (x >= left + 4 && x <= right - 4 && y >= top + 4 && y <= innerBottom) {
                gray = y < 74 ? 95 + (x * 5 + y * 3) % 35 : 206;
              }
              // Realistic bilinear-downsampled collector text / holo bump (1-2 px tall,
              // luma <= 142) inside the dark bottom border, returning to black border before desk.
              if (collectorBump && y >= innerBottom + 3 && y < innerBottom + 3 + bumpHeight &&
                  x >= left + 5 && x <= right - 6) gray = bumpGray;
              frame[y * width + x] = gray;
            }
            return frame;
          }
          // Test both realistic 2-px gray=85 (<= 142, tests falling + 2-px rising edges) and 1-px bright bump.
          for (const [bumpGray, bumpHeight] of [[85, 2], [180, 1]]) {
            const withBump = colOutlineCorners(makeCard({collectorBump: true, bumpGray, bumpHeight}), width, height);
            assert(withBump, 'Card with collector bump must still be outlined');
            const bottomY = (withBump[2][1] + withBump[3][1]) / 2;
            assert(Math.abs(bottomY - bottom) < 2.5,
              `Bottom rim (gray=${bumpGray}, h=${bumpHeight}) must reach physical edge (~122), got ` + bottomY);
            assert(Math.abs(withBump[2][1] - withBump[3][1]) < 2.5,
              'Bottom edge must not tilt across collector/holo bump: ' + JSON.stringify(withBump));
          }

          // Playmat-seam guard on medium mat (mat=78, border=22, bright seam=240 at +4 px)
          // and dark mat (mat=5, border=55, bright seam=240 at +4 px; tests real falling edge onto darker mat).
          for (const [matGray, borderGray, label] of [[78, 22, 'medium mat'], [5, 55, 'dark mat']]) {
            const matCard = new Uint8Array(width * height).fill(matGray);
            for (let y = bottom + 4; y < height; y++) for (let x = 0; x < width; x++) matCard[y * width + x] = 240;
            for (let y = top; y <= bottom; y++) for (let x = left; x <= right; x++) {
              let gray = borderGray;
              if (x >= left + 4 && x <= right - 4 && y >= top + 4 && y <= bottom - 5) {
                gray = y < 74 ? 95 + (x * 5 + y * 3) % 35 : 206;
              }
              matCard[y * width + x] = gray;
            }
            const innerCorners = [[left + 4, top + 4], [right - 4, top + 4], [right - 4, bottom - 5], [left + 4, bottom - 5]];
            const outer = colOutlineOuterEdges(matCard, width, height, innerCorners);
            const seamBottomY = (outer[2][1] + outer[3][1]) / 2;
            assert(Math.abs(seamBottomY - bottom) < 2.5,
              `Playmat-seam guard (${label}) must stop at physical rim (~122), not seam (~126): ` + seamBottomY);
          }

          // Off-frame bottom rim (d+3 hits NaN beyond height): collector bump must not cause a false falling-edge trap.
          const clippedH = 120;
          const clipped = new Uint8Array(width * clippedH).fill(188);
          for (let y = top; y < clippedH; y++) for (let x = left; x <= right; x++) {
            let gray = 20;
            if (x >= left + 4 && x <= right - 4 && y >= top + 4 && y <= innerBottom) gray = 206;
            if (y >= innerBottom + 3 && y <= innerBottom + 4 && x >= left + 5 && x <= right - 6) gray = 85;
            clipped[y * width + x] = gray;
          }
          const innerClipped = [[left + 4, top + 4], [right - 4, top + 4], [right - 4, innerBottom], [left + 4, innerBottom]];
          const outerClipped = colOutlineOuterEdges(clipped, width, clippedH, innerClipped);
          assert(outerClipped.every(([x, y]) => Number.isFinite(x) && Number.isFinite(y)));
          assert(Math.abs((outerClipped[2][1] + outerClipped[3][1]) / 2 - innerBottom) < 1,
            'Off-frame bottom rim must not latch onto collector bump falling edge');
        """)

    def test_strip_only_roi_drawing_matches_full_card_and_stabilizes_canvas_width(self):
        self.run_js(r"""
          function makeVideoPixels(vw, vh) {
            const data = new Uint8ClampedArray(vw * vh * 4);
            for (let y = 0; y < vh; y++) for (let x = 0; x < vw; x++) {
              const i = 4 * (y * vw + x);
              const v = (37 * x + 91 * y + ((x >> 2) ^ (y >> 2)) * 19) & 255;
              data[i] = v; data[i + 1] = (v * 3) & 255; data[i + 2] = (255 - v); data[i + 3] = 255;
            }
            return {videoWidth: vw, videoHeight: vh, data};
          }
          // Real affine-transforming software canvas mock to compare colLiveDrawCard vs colLiveDrawCardRegion.
          function makeRasterCanvas(width, height) {
            const c = {width, height, draws: []};
            let buf = new Uint8ClampedArray(width * height * 4);
            let mat2d = [1, 0, 0, 1, 0, 0];
            function ensureSize() {
              if (buf.length !== c.width * c.height * 4) buf = new Uint8ClampedArray(c.width * c.height * 4);
            }
            c.getContext = () => ({
              setTransform(a, b, cc, d, e, f) { mat2d = [a, b, cc, d, e, f]; },
              resetTransform() { mat2d = [1, 0, 0, 1, 0, 0]; },
              drawImage(src, sx, sy, sw, sh, dx, dy, dw, dh) {
                ensureSize();
                c.draws.push({sx, sy, sw, sh, dx, dy, dw, dh});
                const [a, b, cc, d, e, f] = mat2d;
                for (let py = 0; py < Math.ceil(dh); py++) for (let px = 0; px < Math.ceil(dw); px++) {
                  const tx = dx + px + .5, ty = dy + py + .5;
                  const cx = Math.floor(a * tx + cc * ty + e), cy = Math.floor(b * tx + d * ty + f);
                  if (cx < 0 || cx >= c.width || cy < 0 || cy >= c.height) continue;
                  const vx = Math.max(0, Math.min(src.videoWidth - 1, Math.floor(sx + (px + .5) * sw / dw)));
                  const vy = Math.max(0, Math.min(src.videoHeight - 1, Math.floor(sy + (py + .5) * sh / dh)));
                  const si = 4 * (vy * src.videoWidth + vx), di = 4 * (cy * c.width + cx);
                  buf[di] = src.data[si]; buf[di + 1] = src.data[si + 1];
                  buf[di + 2] = src.data[si + 2]; buf[di + 3] = 255;
                }
              },
              getImageData(x, y, w, h) {
                ensureSize();
                const out = new Uint8ClampedArray(4 * w * h);
                for (let row = 0; row < h; row++) {
                  const srcOff = 4 * ((y + row) * c.width + x);
                  out.set(buf.subarray(srcOff, srcOff + 4 * w), 4 * row * w);
                }
                return {data: out};
              },
            });
            return c;
          }
          for (const sideways of [false, true]) {
            const vw = sideways ? 640 : 400, vh = sideways ? 400 : 640;
            const video = makeVideoPixels(vw, vh);
            const crop = {sideways, x: 24, y: 32, width: sideways ? 447 : 320, height: sideways ? 320 : 447};
            const full = makeRasterCanvas(320, 447), partial = makeRasterCanvas(320, 447);
            colLiveDrawCard(full.getContext('2d'), video, crop, 320, 447);
            const rect = [22, 398, 128, 36];
            colLiveDrawCardRegion(partial.getContext('2d'), video, crop, 320, 447, ...rect);
            same([...partial.getContext('2d').getImageData(...rect).data],
              [...full.getContext('2d').getImageData(...rect).data]);

            // colLiveTextQuality must draw only tight strip ROIs (<25% of full canvas area).
            const probe = makeRasterCanvas(1, 1);
            const quad = [[.10, .10], [.90, .10], [.90, .90], [.10, .90]].map(([u, v]) => [
              (crop.x + (sideways ? v : u) * crop.width) / vw,
              (crop.y + (sideways ? 1 - u : v) * crop.height) / vh,
            ]);
            colLiveTextQuality(probe, video, crop, mat, quad, false);
            assert(probe.draws.length >= 2 && probe.draws.length <= 3, 'Expected tight strip draws: ' + probe.draws.length);
            const drawnArea = probe.draws.reduce((sum, d) => sum + d.dw * d.dh, 0);
            assert(drawnArea < .25 * probe.width * probe.height,
              'Strip-only ROI draws must rasterize <25% of card area, got ' + (drawnArea / (probe.width * probe.height)));
          }

          // High-res 4K stream quantizes qualityCanvas width to 64px steps so outline jitter never reallocates it.
          let resizeCount = 0;
          const highRes = {videoWidth: 2160, videoHeight: 3840};
          const highCrop = colScanLiveCrop(2160, 3840, false);
          let cw = 0, ch = 0;
          const tracked = {
            get width() { return cw; }, set width(v) { if (v !== cw) resizeCount++; cw = v; },
            get height() { return ch; }, set height(v) { ch = v; },
            getContext: () => ({setTransform(){}, resetTransform(){}, drawImage(){},
              getImageData: (_, __, w, h) => ({data: new Uint8ClampedArray(4 * w * h)})}),
          };
          for (const dx of [0, .003, -.004, .002, -.002]) {
            const q = [[.15 + dx, .10], [.85 - dx, .10], [.85 - dx, .90], [.15 + dx, .90]];
            colLiveTextQuality(tracked, highRes, highCrop, mat, q, false);
          }
          assert.equal(cw % 64, 0, 'High-res quality canvas width should be quantized to 64px: ' + cw);
          assert.equal(resizeCount, 1, 'Small outline jitter must not reallocate qualityCanvas');
        """)

    def test_non_overlapping_rvfc_and_timeout_scheduling_with_frozen_stream_fallback(self):
        self.run_js(r"""
          let setIntervalCalls = 0;
          const prevInterval = globalThis.setInterval;
          globalThis.setInterval = window.setInterval = (...args) => { setIntervalCalls++; return prevInterval(...args); };
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          const video = videos[0];
          let rvfc = null, frameNo = 0;
          video.requestVideoFrameCallback = cb => { rvfc = cb; return 1; };
          video.cancelVideoFrameCallback = () => { rvfc = null; };
          await start(ctx);
          assert.equal(setIntervalCalls, 0, 'Live loop must use non-overlapping setTimeout/rVFC, not setInterval');
          assert(rvfc, 'rVFC callback registered on video');

          // Drive ticks purely through rVFC (without manually firing intervals) once >= 90 ms elapsed.
          image = card;
          for (let i = 0; i < 6; i++) {
            now += 95;
            rvfc(now, {presentedFrames: ++frameNo});
            await flush();
          }
          assert.equal(ctx.pending[0]?.quantity, 1, 'rVFC-driven ticks capture card cleanly without setInterval');
          assert.equal(intervals.size, 1, 'Exactly one fallback watchdog timeout stays armed');

          // If rVFC stops firing (frozen camera), the fallback timeout still detects the stalled stream.
          await frames(card, 16);
          assert(ctx.live.element.textContent.includes('Waiting for a new camera frame'));
          ctx.sheet.close();
          assert.equal(intervals.size, 0, 'Stopping camera clears fallback timeout');
          assert.equal(rvfc, null);
        """)

    def test_defer_review_mode_queues_unsure_cards_to_tray_and_reviews_on_stop(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let calls = 0;
          apiWrite = async () => {
            calls++;
            return {...GHALTA, read: {name: GHALTA.proposals[0].name, name_exact: true}};
          };
          assert.equal(colScanDeferReviewEnabled(), false, 'Immediate review stays the default');
          await start(ctx);
          const toggle = ctx.live.settingsPanel.querySelector('.col-scan-defer-review');
          assert(toggle && !toggle.parentNode.hidden && !toggle.checked);
          toggle.checked = true; toggle.fire('change');
          assert.equal(colScanDeferReviewEnabled(), true);
          assert.equal(local.get('scan-defer-review'), '1');

          // Scan 3 unsure cards continuously: camera must NOT pause or open blocking cameraReview mid-stack.
          for (let i = 1; i <= 3; i++) {
            await frames(card, 6);
            assert.equal(calls, i);
            assert(!ctx.cameraReview, 'Deferred mode must not interrupt live camera on unsure card #' + i);
            assert(ctx.live.active, 'Live camera stays active for next card');
            assert.equal(ctx.unsure.length, i);
            assert.equal(ctx.trayCheck.textContent, i + ' to check');
            assert(!ctx.trayCheck.hidden);
            if (i < 3) await frames(mat, 6);
          }

          // Stopping the camera presents all 3 deferred cards in Check these for sequential review.
          clickText(ctx.live.element, 'Stop camera'); await flush();
          assert(!ctx.live.active);
          assert(!ctx.checks.hidden);
          assert.equal(ctx.checkList.querySelectorAll('.col-scan-check').length, 3);
          assert.equal(document.activeElement, ctx.checks);

          // Resolve all 3 cards sequentially from Check these.
          for (let remaining = 3; remaining >= 1; remaining--) {
            assert.equal(ctx.unsure.length, remaining);
            ctx.checkList.querySelector('.col-scan-pick').click();
            await flush();
          }
          assert.equal(ctx.unsure.length, 0);
          assert.equal(ctx.pending[0].quantity, 3);
          ctx.sheet.close();

          // Reopening a new sheet remembers the persisted toggle and allows opting back out.
          navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
          const next = openScanSheet(draw());
          await start(next);
          const nextToggle = next.live.settingsPanel.querySelector('.col-scan-defer-review');
          assert(nextToggle.checked, 'Preference persists across sessions');
          nextToggle.checked = false; nextToggle.fire('change');
          assert.equal(colScanDeferReviewEnabled(), false);
          await frames(card, 6);
          assert(next.cameraReview, 'Disabling deferred mode restores immediate review');
          next.sheet.close();
        """)

    def test_live_camera_printings_comparison_is_lazy_until_details_opens(self):
        self.run_js(r"""
          as('matt', MAY.admin);
          const name = 'Sol Ring';
          const printing = number => ({set: 'c17', set_name: 'Commander 2017',
            collector_number: String(number), finishes: ['nonfoil', 'foil'], img_small: '/img/c17/' + number});
          const readName = {ok: true, space: 'home', read: {name, name_exact: true},
            proposals: [proposal(name, 'c17', '5', 'name', {...printing(5), finish: ''}),
                        proposal(name, 'c17', '1', 'name', {...printing(1), finish: ''})]};
          const ctx = openAuditScan({mode: 'section', scan: {available: true, printing_review: true},
            space: 'home', title: 'Audit section', rows: [], current: () => true, finish() {}});
          const paths = [];
          api = async path => {
            if (path.startsWith('/api/printings')) return {name, printings: [printing(5), printing(1)]};
            throw Error('Unexpected GET ' + path);
          };
          apiWrite = async path => {
            paths.push(path);
            if (path === '/api/collection/scan') return readName;
            if (path === '/api/collection/scan/printings') {
              return {ok: true, space: 'home', name, proposals: [printing(5)], compared: 2, message: 'Best match C17 5.'};
            }
            throw Error('Unexpected POST ' + path);
          };
          await start(ctx);
          await frames(card, 8);
          assert(ctx.cameraReview && ctx.cameraReview.panel, 'Live camera review opened');
          same(paths, ['/api/collection/scan'], 'Live camera review must not eagerly call /api/collection/scan/printings');

          // Expanding "Compare with captured photo" lazily fires /api/collection/scan/printings once.
          const details = [...ctx.cameraReview.panel.querySelectorAll('details')]
            .find(d => d.textContent.includes('Compare with captured photo'));
          assert(details && !details.open);
          details.open = true; details.fire('toggle'); await flush();
          same(paths, ['/api/collection/scan', '/api/collection/scan/printings']);
          details.open = false; details.fire('toggle');
          details.open = true; details.fire('toggle'); await flush();
          assert.equal(paths.length, 2, 'Reopening already-compared details does not repeat request');
          ctx.sheet.close();
        """)

    def test_align_border_flicker_is_suppressed_under_200ms(self):
        self.run_js(r"""
          const session = {lastCapture: -Infinity, crop: {sideways: false}, holdUntil: 0};
          const first = colScanMovementPrompt(session, 'align', false, null, 1000, null, null);
          assert.equal(first.state, 'waiting', 'Initial align frame must not flicker amber border');
          assert(first.words.includes('Place a card inside the corners'));
          const brief = colScanMovementPrompt(session, 'align', false, null, 1150, null, null);
          assert.equal(brief.state, 'waiting', 'Align under 200ms stays quiet');
          const persistent = colScanMovementPrompt(session, 'align', false, null, 1200, null, null);
          assert.equal(persistent.state, 'align', 'Align >= 200ms shows align state');
          assert.equal(persistent.words, 'Fit all four card edges inside the corners.');
          // Leaving align resets the debounce timer.
          colScanMovementPrompt(session, 'waiting', true, null, 1290, null, null);
          const again = colScanMovementPrompt(session, 'align', false, null, 1380, null, null);
          assert.equal(again.state, 'waiting', 'New brief align blip starts a fresh 200ms window');
        """)

    def test_live_tick_cadence_paces_from_tick_start_and_enforces_16ms_floor(self):
        self.run_js(r"""
          // Record every timer delay requested by scheduleTick and expose rVFC hook.
          const scheduledDelays = [];
          const pendingTimers = new Map();
          let rvfcCb = null, frameSeq = 0;
          const origSetTimeout = globalThis.setTimeout, origClearTimeout = globalThis.clearTimeout;
          globalThis.setTimeout = window.setTimeout = (fn, ms, ...args) => {
            if (ms >= 16 && ms <= 90) {
              scheduledDelays.push(ms);
              const id = ++elapsedId;
              pendingTimers.set(id, () => { pendingTimers.delete(id); fn(...args); });
              return id;
            }
            return origSetTimeout(fn, ms, ...args);
          };
          globalThis.clearTimeout = window.clearTimeout = id => pendingTimers.delete(id) || origClearTimeout(id);

          const realSample = colLiveSample;
          let tickWorkMs = 0, sampleCalls = 0;
          colLiveSample = (sample, ...args) => {
            if (sample.width === COL_LIVE_WIDTH) {
              sampleCalls++;
              now += tickWorkMs;
            }
            return realSample(sample, ...args);
          };
          const ctx = openScanSheet(draw());
          const video = ctx.live.element.querySelector('video');
          video.requestVideoFrameCallback = cb => { rvfcCb = cb; return ++frameSeq; };
          video.cancelVideoFrameCallback = () => { rvfcCb = null; };
          await start(ctx);
          scheduledDelays.length = 0;
          sampleCalls = 0;

          // 1. A 65ms tick schedules the next timer in 25ms (90ms from start, not 155ms).
          now = 1000;
          tickWorkMs = 65;
          image = mat;
          rvfcCb(now, {presentedFrames: ++frameSeq});
          assert.equal(sampleCalls, 1);
          assert.equal(now, 1065, 'Mock tick advanced clock by 65ms');
          assert.equal(scheduledDelays.at(-1), 25,
            'Expected 25ms remaining budget (90ms from tick start), got ' + scheduledDelays.at(-1));

          // 2. rVFC at +80ms from start (15ms after end) must wait; at +90ms from start (25ms after end) runs.
          now = 1080;
          rvfcCb(now, {presentedFrames: ++frameSeq});
          assert.equal(sampleCalls, 1, 'rVFC before 90ms from tick start must not run early');
          now = 1090;
          tickWorkMs = 85;
          rvfcCb(now, {presentedFrames: ++frameSeq});
          assert.equal(sampleCalls, 2, 'rVFC at 90ms from tick start runs on budget');
          assert.equal(now, 1175);
          assert.equal(scheduledDelays.at(-1), 16,
            'Heavy 85ms tick must clamp timer delay to 16ms breathing room');

          // 3. After an 85ms tick (end=1175), rVFC at +95ms from start (1185, only 10ms after end) must yield.
          now = 1185;
          tickWorkMs = 0;
          rvfcCb(now, {presentedFrames: ++frameSeq});
          assert.equal(sampleCalls, 2, 'rVFC must yield at least 16ms after tick end');
          now = 1191;
          rvfcCb(now, {presentedFrames: ++frameSeq});
          assert.equal(sampleCalls, 3, 'rVFC runs once both >=90ms from start and >=16ms from end hold');

          colLiveSample = realSample;
          globalThis.setTimeout = window.setTimeout = origSetTimeout;
          globalThis.clearTimeout = window.clearTimeout = origClearTimeout;
          ctx.live.stop(); ctx.sheet.close();
        """)

    def test_shared_high_res_readback_matches_outline_and_motion_with_one_draw(self):
        self.run_js(r"""
          function makeCardVideo(vw, vh, sideways) {
            const data = new Uint8ClampedArray(vw * vh * 4);
            const crop = colScanLiveCrop(vw, vh, sideways);
            for (let y = 0; y < vh; y++) for (let x = 0; x < vw; x++) {
              // Map (x, y) into normalized card coords inside crop.
              const u = (x - crop.x) / crop.width, v = (y - crop.y) / crop.height;
              const cx = sideways ? 1 - v : u, cy = sideways ? u : v;
              let lum = 190;
              if (cx >= 0.10 && cx <= 0.90 && cy >= 0.10 && cy <= 0.90) {
                if (cx < 0.16 || cx > 0.84 || cy < 0.15 || cy > 0.85) lum = 22;
                else lum = ((Math.floor(cx * 20) + Math.floor(cy * 24)) % 2) ? 60 : 185;
              }
              const k = 4 * (y * vw + x);
              data[k] = data[k + 1] = data[k + 2] = lum; data[k + 3] = 255;
            }
            return {videoWidth: vw, videoHeight: vh, data, crop};
          }
          function makeHighResCanvas(width, height, counter) {
            const c = {width, height, toDataURL() { return 'data:,'; }};
            let buf = new Uint8ClampedArray(width * height * 4);
            let mat2d = [1, 0, 0, 1, 0, 0];
            function ensureSize() {
              if (buf.length !== c.width * c.height * 4) buf = new Uint8ClampedArray(c.width * c.height * 4);
            }
            c.getContext = () => ({
              setTransform(a, b, cc, d, e, f) { mat2d = [a, b, cc, d, e, f]; },
              resetTransform() { mat2d = [1, 0, 0, 1, 0, 0]; },
              drawImage(src, sx, sy, sw, sh, dx, dy, dw, dh) {
                ensureSize();
                counter.draws++;
                const [a, b, cc, d, e, f] = mat2d;
                for (let py = 0; py < Math.ceil(dh); py++) for (let px = 0; px < Math.ceil(dw); px++) {
                  const tx = dx + px + .5, ty = dy + py + .5;
                  const cx = Math.floor(a * tx + cc * ty + e), cy = Math.floor(b * tx + d * ty + f);
                  if (cx < 0 || cx >= c.width || cy < 0 || cy >= c.height) continue;
                  const vx = Math.max(0, Math.min(src.videoWidth - 1, Math.floor(sx + (px + .5) * sw / dw)));
                  const vy = Math.max(0, Math.min(src.videoHeight - 1, Math.floor(sy + (py + .5) * sh / dh)));
                  const si = 4 * (vy * src.videoWidth + vx), di = 4 * (cy * c.width + cx);
                  buf[di] = src.data[si]; buf[di + 1] = src.data[si + 1];
                  buf[di + 2] = src.data[si + 2]; buf[di + 3] = 255;
                }
              },
              getImageData(x, y, w, h) {
                ensureSize();
                counter.reads++;
                const out = new Uint8ClampedArray(4 * w * h);
                for (let row = 0; row < h; row++) {
                  const off = 4 * ((y + row) * c.width + x);
                  out.set(buf.subarray(off, off + 4 * w), 4 * row * w);
                }
                return {data: out};
              },
            });
            return c;
          }
          const origCreate = document.createElement;
          let activeCounter = {draws: 0, reads: 0};
          document.createElement = tag => tag === 'canvas' ? makeHighResCanvas(1, 1, activeCounter) : origCreate(tag);
          try {
            for (const sideways of [false, true]) {
              const vw = sideways ? 1280 : 720, vh = sideways ? 720 : 1280;
              const video = makeCardVideo(vw, vh, sideways);

              activeCounter = {draws: 0, reads: 0};
              const sampleOld = makeHighResCanvas(40, 56, activeCounter);
              const outlineOld = makeHighResCanvas(100, 140, activeCounter);
              const frameOld = colLiveSample(sampleOld, video, video.crop);
              const quadOld = colOutlineFrame(outlineOld, video, video.crop);
              assert.equal(activeCounter.draws, 2);
              assert.equal(activeCounter.reads, 2);

              activeCounter = {draws: 0, reads: 0};
              const sampleNew = makeHighResCanvas(40, 56, activeCounter);
              const outlineNew = makeHighResCanvas(100, 140, activeCounter);
              const shared = colOutlineFrameAndSample(outlineNew, sampleNew, video, video.crop);
              assert(shared, 'High-res stream must take the shared readback path');
              assert.equal(activeCounter.draws, 1, 'Shared readback must draw video once');
              assert.equal(activeCounter.reads, 1, 'Shared readback must call getImageData once');
              same(shared.quad, quadOld, 'Outline quad must match colOutlineFrame exactly');
              const tileDiff = colLiveDifference(colLiveTiles(frameOld), colLiveTiles(shared.frame));
              assert(tileDiff.mean <= 3.5, `Expected low tile diff for sideways=${sideways}, got ${tileDiff.mean}`);
            }
          } finally {
            document.createElement = origCreate;
          }
        """)

    def test_observe_light_dim_streak_resets_between_cards(self):
        self.run_js(r"""
          const torchTrack = trackFixture();
          torchTrack.track.getCapabilities = () => ({torch: true});
          torchTrack.track.getSettings = () => ({torch: false});
          torchTrack.track.applyConstraints = async () => {};
          navigator.mediaDevices.getUserMedia = async () => torchTrack.stream;
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await start(ctx);
          const torch = ctx.live.element.querySelector('.col-scan-torch');
          const dimCard = Uint8Array.from(card, v => Math.round(v * .45));
          const realQuality = colLiveTextQuality;
          colLiveTextQuality = () => ({hash: 1, title: 18, footer: 18, score: 54, issue: ''});
          // Two dark-art cards that each settle cleanly and capture must not accumulate dimStreak to 8.
          await frames(dimCard, 4);
          await frames(mat, 4);
          await frames(dimCard, 4);
          assert.equal(torch.getAttribute('data-nudge'), null,
            'Separate dark-art cards must reset dimStreak on capture/non-steady and not false-nudge torch');
          colLiveTextQuality = realQuality;
          ctx.live.stop(); ctx.sheet.close();
        """)


if __name__ == "__main__":
    unittest.main()
