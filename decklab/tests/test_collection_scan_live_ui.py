"""Exercise the live scanner with synthetic camera frames, tracks and OCR replies."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui

CAMERA = r"""
  const realWarmScanner = colScanWarmScanner;
  colScanWarmScanner = () => {};
  let now = 0, elapsedId = 0;
  const intervals = new Map(), realTimeout = globalThis.setTimeout, realClear = globalThis.clearTimeout;
  globalThis.setInterval = window.setInterval = fn => (intervals.set(++elapsedId, fn), elapsedId);
  globalThis.clearInterval = window.clearInterval = id => intervals.delete(id);
  globalThis.setTimeout = window.setTimeout = (fn, ms, ...a) => {
    if (ms !== 90) return realTimeout(fn, ms, ...a);
    const id = ++elapsedId; intervals.set(id, () => { intervals.delete(id); fn(...a); }); return id; };
  globalThis.clearTimeout = window.clearTimeout = id => intervals.delete(id) || realClear(id);
  globalThis.performance = { now: () => now };
  globalThis.isSecureContext = window.isSecureContext = true;
  const mat = new Uint8Array(40 * 56).fill(205);
  const card = Uint8Array.from(mat, (_, i) => {
    const x = i % 40, y = Math.floor(i / 40);
    if (x < 5 || x >= 35 || y < 7 || y >= 49) return 205;
    if (x < 8 || x >= 32 || y < 10 || y >= 46) return 28;
    return (x + y) % 2 ? 35 : 105;
  });
  let image = mat;
  const videos = [], encoded = [];
  globalThis.FileReader = class {
    readAsDataURL() { this.result = 'data:image/jpeg;base64,QUJD'; this.onload(); }
  };
  const create = document.createElement;
  document.createElement = tag => {
    const node = create(tag);
    if (tag === 'video') {
      node.readyState = 4;
      node.HAVE_CURRENT_DATA = 2;
      node.videoWidth = 1280;
      node.videoHeight = 720;
      node.currentTime = 0;
      node.play = async () => {};
      node.pause = () => {};
      videos.push(node);
    }
    if (tag === 'canvas') {
      const rgbaCache = new WeakMap();
      node.getContext = () => ({
        setTransform() {}, drawImage() {}, resetTransform() {},
        getImageData(_, __, w, h) {
          let sizes = rgbaCache.get(image);
          if (!sizes) rgbaCache.set(image, sizes = new Map());
          const key = w + 'x' + h;
          let rgba = sizes.get(key);
          if (!rgba) {
            rgba = new Uint8ClampedArray(w * h * 4);
            const sw = image.length === mat.length ? 40 : 100, sh = image.length / sw;
            for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
              const v = image[Math.floor(y * sh / h) * sw + Math.floor(x * sw / w)], k = (y * w + x) * 4;
              rgba[k] = rgba[k + 1] = rgba[k + 2] = v; rgba[k + 3] = 255;
            }
            sizes.set(key, rgba);
          }
          return {data: rgba};
        },
      });
      node.toBlob = (ready, type) => { encoded.push([type, node.width, node.height]); ready({size:3}); };
    }
    return node;
  };
  function trackFixture() {
    const track = new Node('track');
    track.readyState = 'live';
    track.stops = 0;
    track.stop = () => { track.stops++; track.readyState = 'ended'; };
    const stream = {getTracks: () => [track], getVideoTracks: () => [track]};
    return {track, stream};
  }
  const hardware = trackFixture();
  navigator.mediaDevices = {getUserMedia: async () => hardware.stream};
  async function frames(scene, n, delivered = true) {
    image = scene;
    for (let i = 0; i < n; i++) {
      now += 90;
      if (delivered) for (const video of videos) video.currentTime = now / 1000;
      for (const tick of [...intervals.values()]) tick();
      await flush();
    }
  }
  function clickText(host, label) {
    const action = button(host, label);
    assert(action, 'Missing ' + label);
    action.click();
  }
  function manualShutter(host) {
    const option = host.querySelector('.col-scan-manual');
    option.checked = true; option.fire('change');
  }
  async function start(ctx) {
    if (!ctx.audit) showBatch(ctx);
    clickText(ctx.sheet.body, 'Start live camera');
    await flush();
    await frames(mat, 9);
  }
"""


@unittest.skipUnless(scan_ui.NODE, "Node.js is not installed")
class CollectionLiveCaptureTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, CAMERA + scenario)

    def test_camera_opens_on_a_card_and_counts_it_once_without_a_control_tap(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          image = card;
          clickText(ctx.sheet.body, 'Start live camera'); await flush();
          await frames(card, 18);
          assert.equal(ctx.pending[0].quantity, 1);
          assert(!button(ctx.live.element, 'Start auto-capture'));
          assert(!button(ctx.live.element, 'Stop auto-capture'));
          await frames(mat, 14); await frames(card, 8);
          assert.equal(ctx.pending[0].quantity, 2, 'A second identical copy after removal is a new presentation');
          clickText(ctx.live.element, 'Stop camera');
          assert.equal(hardware.track.stops, 1);
        """)

    def test_live_preview_outlines_a_moving_card_and_signals_each_presentation_once(self):
        self.run_js(r"""
          const width=100, height=140;
          function sample(offset) {
            // A tilted card with nested art and text panels, against a mottled mat.
            const frame = Uint8Array.from({length:width*height}, (_,i)=>174+(i*7%23));
            for(let y=0;y<height;y++) for(let x=0;x<width;x++) {
              const dx=x-(45+offset), dy=y-70, u=dx*.985+dy*.174, v=dy*.985-dx*.174;
              if (Math.abs(u)<28 && Math.abs(v)<39) {
                frame[y*width+x]=Math.abs(u)>25 || Math.abs(v)>36 ? 25 : 110;
                if (Math.abs(u)<21 && v>-30 && v<3) frame[y*width+x]=70+(x*5+y*7)%55;
              }
            }
            return frame;
          }
          let signals=0, count=0, finishRead;
          const live=colScanLive({isCurrent:()=>true, canScan:()=>true, canCapture:()=>true,
            interrupted(){}, captureError(){}, submit(){count++; return new Promise(done=>{finishRead=done;});},
            feedback:{unlock(){}, capture(){}, detected(){signals++;}}});
          document.body.append(live.element); await live.start();
          const outline=live.element.querySelector('.col-scan-detected-outline');
          const poly=outline.querySelector('polygon'), points=()=>poly.getAttribute('points');
          await frames(mat,3); assert(outline.getAttribute('hidden') !== null);
          await frames(sample(0),8);
          assert(outline.getAttribute('hidden') === null); assert.equal(signals,1); assert.equal(count,1);
          const first=points().split(' ').map(pair=>pair.split(',').map(Number));
          assert.equal(first.length,4);
          // The source video is sideways: moving right in the upright sample moves up on screen.
          await frames(sample(10),4);
          const moved=points().split(' ').map(pair=>pair.split(',').map(Number));
          assert(moved.every((p,i)=>p[1]<first[i][1]-45), JSON.stringify({first,moved}));
          assert.equal(signals,1);
          await frames(mat,2); await frames(sample(10),3); assert.equal(signals,1,'Brief glare');
          await frames(mat,8); assert(outline.getAttribute('hidden') !== null);
          await frames(sample(0),4); assert.equal(signals,2);
          assert.equal(count,1, 'The first read is still in flight');
          await frames(mat,8); await frames(sample(10),4);
          const latest=points();
          finishRead(); await flush(); assert.equal(points(),latest);
          assert.equal(outline.dataset.state,'detected','Queued results cannot colour a different card.');
          await frames(sample(0),15,false); assert(outline.getAttribute('hidden') !== null,'Frozen camera');
          assert.equal(signals,3);
          live.stop(); assert(outline.getAttribute('hidden') !== null); assert.equal(points(),null);
        """)

    def test_outline_requires_four_matching_edges_and_returns_measured_corners(self):
        self.run_js(r"""
          const width=100,height=140, quad=[[25,16],[86,28],[71,117],[11,104]];
          const sample=new Uint8Array(width*height).fill(200);
          for(let y=0;y<height;y++) for(let x=0;x<width;x++) {
            if (quad.every(([ax,ay],i)=>{
              const [bx,by]=quad[(i+1)%4];
              return (bx-ax)*(y-ay)-(by-ay)*(x-ax)>=0;
            })) sample[y*width+x]=38;
          }
          const found=colOutlineCorners(sample,width,height);
          assert(found && found.every(([x,y],i)=>Math.hypot(x-quad[i][0],y-quad[i][1])<4), JSON.stringify(found));
          for(let y=0;y<height;y++) for(let x=0;x<width;x++) sample[y*width+x]=((x>>2)%2)*180+40;
          assert.equal(colOutlineCorners(sample,width,height),null,'Vertical strips are not a card');
        """)

    def test_outline_follows_the_physical_rim_below_the_printed_panel(self):
        self.run_js(r"""
          const width = 100, height = 140, top = 17, bottom = 122;
          const corners = [[15, top], [91, top], [88, bottom], [17, bottom]];
          function sample(trim, footer, split) {
            const frame = new Uint8Array(width * height);
            for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
              const v = (y - top) / (bottom - top);
              const left = 15 + 2 * v, right = 91 - 3 * v, u = (x - left) / (right - left);
              // A dark object behind the top-right corner blends into part of the rim.
              let gray = y < 58 && x > split ? 30 : 170 + (x * 3 + y) % 9;
              if (v >= 0 && v <= 1 && u >= 0 && u <= 1) {
                gray = 21;
                if (v > .944 && v < .959 && u > .04 && u < .3 && x % 3) gray = 195;
                if (u >= trim && u <= 1 - trim && v >= trim && v <= 1 - footer) {
                  gray = u > .066 && u < .943 && v > .105 && v < .575 ? 90 + (x * 5 + y * 7) % 37 : 202;
                }
              }
              frame[y * width + x] = gray;
            }
            return frame;
          }
          // The right and left edges converge slightly. A fixed amount of padding on
          // the printed panel cannot fit both this wide footer and the narrower rim.
          for (const [trim, footer, split] of [[.045, .06, 65], [.025, .035, width]]) {
            const found = colOutlineCorners(sample(trim, footer, split), width, height);
            assert(found && found.every(([x, y], i) => Math.hypot(x - corners[i][0], y - corners[i][1]) < 4),
              'Expected the four physical corners: ' + JSON.stringify(found));
          }
        """)

    def test_a_stable_card_counts_once_then_an_identical_physical_replacement_counts(self):
        self.run_js(r"""
          const detector = new ColScanLiveDetector();
          detector.reset(mat);
          function presentations(scene, count) {
            let captures = 0;
            for (let i = 0; i < count; i++) {
              now += 120;
              if (detector.advance(scene, now) === 'capture') captures++;
            }
            return captures;
          }
          assert.equal(presentations(mat, 12), 0, 'The empty mat is never a card');
          assert.equal(presentations(card, 50), 1, 'A long pause represents one physical copy');
          assert.equal(presentations(mat, 1), 0);
          assert.equal(presentations(card, 12), 0, 'One bad frame must not rearm a held card');
          assert.equal(presentations(mat, 6), 0);
          assert.equal(presentations(card, 12), 1, 'The next identical copy has its own presentation');
        """)

    def test_footer_retry_has_priority_over_queued_cards_and_rearms_on_empty_mat(self):
        self.run_js(r"""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit',space:'home',mode:'deck',current:()=>true,finish(){}});
          const name = 'Llanowar Elves';
          const known = {name,name_exact:true,numbers:['227']};
          drawScanResult(ctx,{read:known,proposals:[proposal(name,'fdn','227','name')]},'Photo 1');
          const entry = ctx.retryCopies.get(ctx.pending[0])[0];
          let devices = 0, release, finishRetry;
          const calls = [];
          navigator.mediaDevices.getUserMedia = async () => { devices++; return hardware.stream; };
          apiWrite = async (_url, body) => {
            calls.push(body.footer ? 'retry' : 'card');
            if (calls.length === 1) return new Promise(r => { release = r; });
            if (body.footer) return new Promise(r => { finishRetry = r; });
            return ELVES;
          };
          await start(ctx);
          await frames(card, 5); await frames(mat, 4); await frames(card, 5);
          assert.equal(encoded.length, 2); same(calls,['card']);
          const retry = retryAuditPhoto(ctx,entry,true);
          await flush();
          assert.equal(document.querySelectorAll('dialog[open]').length, 1, 'let the active read settle first');
          release(ELVES); await frames(card, 7);
          const popup = ctx.live.element.querySelector('.col-scan-inline-retry');
          assert.equal(document.querySelectorAll('dialog[open]').length, 1);
          assert.equal(videos.length, 1, 'The retry keeps the same video element');
          const shutter = button(popup,'Capture set text');
          assert(shutter.disabled && !button(popup,'Start auto-capture'));
          assert.match(popup.textContent, /Remove Live card 2 and leave the corners empty/);
          shutter.click(); await flush(); same(calls,['card'], 'The newer copy cannot supply the older card’s set');
          await frames(mat, 16, false);
          assert(shutter.disabled, 'A frozen feed cannot prove the newer copy left');
          await frames(mat, 4); await frames(card, 4);
          assert.match(popup.textContent, /Frame just the set code\. Deck Lab already has collector number #227/);
          assert(!shutter.disabled);
          assert.equal(devices, 1); assert.equal(ctx.pending[0].quantity, 2);
          clickText(popup, 'Capture set text'); await frames(card,8);
          same(calls,['card','retry'], 'keep the remaining card parked until the retry settles');
          finishRetry({...ELVES,read:{...known,sets:['FDN']},
            proposals:[proposal(name,'fdn','227','name and number',{finishes:['nonfoil']})]});
          await retry;
          const crop = colScanFooterCrop(1280,720);
          same(encoded.at(-1), ['image/jpeg',crop.width,crop.height]);
          assert(crop.width > crop.height * 3 && crop.width > 1100);
          assert.equal(hardware.track.stops, 0);
          await frames(card, 8);
          same(calls,['card','retry','card']);
          assert.equal(ctx.pending[0].quantity,3,'the close-up updates the old copy and both queued cards count once');
          await frames(mat, 4); await frames(card, 6);
          assert.equal(calls.length, 4); assert.equal(ctx.pending[0].quantity, 4);
          ctx.sheet.close(); assert.equal(hardware.track.stops, 1);
        """)

    def test_presented_frames_gate_capture_removal_and_one_ready_cue_per_copy(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          const video = videos[0];
          let callback, frameNumber = 0, ready = 0;
          video.requestVideoFrameCallback = cb => { callback = cb; return 1; };
          video.cancelVideoFrameCallback = () => { callback = null; };
          ctx.feedback.ready = () => ready++;
          await start(ctx);
          async function deliver(scene) {
            callback(now, {presentedFrames: ++frameNumber});
            await frames(scene, 1);
          }
          for (let i = 0; i < 9; i++) await deliver(mat);
          assert.equal(ready, 1);
          await deliver(card); await frames(card, 20);
          assert.equal(encoded.length, 0, 'Timer ticks and currentTime cannot count a frozen frame');
          assert(ctx.live.element.textContent.includes('Waiting for a new camera frame'));
          assert(button(ctx.live.element, 'Capture card').disabled);
          for (let i = 0; i < 5; i++) await deliver(card);
          assert.equal(ctx.pending[0].quantity, 1);
          await deliver(mat); await frames(mat, 5);
          for (let i = 0; i < 5; i++) await deliver(card);
          assert.equal(ready, 1, 'One empty frame sampled repeatedly cannot rearm the shutter');
          assert.equal(ctx.pending[0].quantity, 1);
          for (let i = 0; i < 5; i++) await deliver(mat);
          assert.equal(ready, 2);
          assert.equal(ctx.live.element.querySelector('.col-scan-live-status').dataset.state,'ready');
          for (let i = 0; i < 6; i++) await deliver(card);
          assert.equal(ctx.pending[0].quantity, 2);
          ctx.sheet.close(); assert.equal(callback, null);
        """)

    def test_older_copy_retry_while_stopping_camera_keeps_queued_images(self):
        self.run_js("""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit',space:'home',mode:'section',current:()=>true,finish(){}});
          drawScanResult(ctx,GHALTA,'Photo 1',null,'earlier');
          drawScanResult(ctx,GHALTA,'Photo 2',null,'other');
          let calls = 0, release, devices = 0;
          navigator.mediaDevices.getUserMedia = async () => { devices++; return hardware.stream; };
          apiWrite = async () => ++calls === 1 ? new Promise(r=>{release=r;}) : ELVES;
          await start(ctx);
          for (let i=0; i<3; i++) { await frames(card,6); await frames(mat,4); }
          clickText(ctx.live.element,'Stop camera'); assert(ctx.live.draining);
          clickText(ctx.checkList,'Retry card'); release(ELVES); await frames(mat,4);
          const popup = [...document.querySelectorAll('dialog[open]')].at(-1);
          assert.notEqual(popup,ctx.sheet.dialog);
          assert(!button(popup,'Start live camera').hidden);
          assert.equal(calls,1); assert.equal(devices,1,'the stopped camera must not restart unasked');
          clickText(popup,'Cancel retry'); await frames(mat,6);
          assert.equal(calls,3); assert(!ctx.live.active);
          same(ctx.unsure.map(e=>e.source),['Photo 1','Photo 2','Live card 1','Live card 2','Live card 3']);
          for (const entry of ctx.unsure) assert(ctx.reviewPhotos.get(entry).photo);
          ctx.sheet.close();
        """)

    def test_distinct_title_and_footer_frames_are_ranked_as_one_presentation(self):
        self.run_js(r"""
          let contrast = 0;
          const scenes = {20:'YQ==', 180:'Yg==', 80:'Yw=='};
          const createNode = document.createElement;
          document.createElement = tag => {
            const node = createNode(tag);
            if (tag !== 'canvas') return node;
            const context = node.getContext();
            const motionData = context.getImageData;
            context.getImageData = (x,y,w,h) => {
              if (w === COL_LIVE_WIDTH) return motionData(x,y,w,h);
              const pixels = new Uint8ClampedArray(w*h*4);
              for (let i=0; i<w*h; i++) pixels.fill(60 + (i%2 ? node.contrast : 0), i*4, i*4+3);
              return {data:pixels};
            };
            context.drawImage = () => { node.contrast = contrast; };
            node.getContext = () => context;
            node.toBlob = ready => ready({size:1, data:scenes[node.contrast]});
            return node;
          };
          globalThis.FileReader = class {
            readAsDataURL(blob) { this.result='data:image/jpeg;base64,'+blob.data; this.onload(); }
          };
          const results = [];
          const live = colScanLive({isCurrent:()=>true, canScan:()=>true, canCapture:()=>true,
            interrupted:()=>{}, captureError:()=>assert.fail('failed to encode'),
            feedback:{unlock(){}, capture(){}},
            submit:(best,current,source,alternate)=>results.push([best,alternate,source])});
          document.body.append(live.element); await live.start();
          await frames(mat,9);
          for (const detail of [20,180,80]) { contrast=detail; await frames(card,1); }
          same(results,[['Yg==','Yw==','Live card 1']]);
          await frames(mat,4);
          contrast=180; await frames(card,1);
          // A different card slides through before the burst was complete.
          const moved = Uint8Array.from(card, pixel => 200-pixel);
          contrast=20; await frames(moved,5);
          same(results[1],['YQ==',null,'Live card 2']);
          live.stop();
        """)

    def test_ready_appears_with_an_enabled_shutter_after_a_quick_removal(self):
        self.run_js(r"""
          let capacity = true, ready = 0, copies = 0;
          const live = colScanLive({isCurrent:()=>true, canScan:()=>true, canCapture:()=>capacity,
            interrupted(){}, captureError(){assert.fail('failed to encode')}, submit(){copies++;},
            feedback:{unlock(){}, capture(){}, ready(){
              ready++;
              assert.equal(guide.dataset.state,'ready');
              assert.equal(status.dataset.state,'ready');
              assert(snap.hidden);
              assert(!button(live.element,'Capture card').disabled);
            }}});
          const guide = live.element.querySelector('.col-scan-live-guide');
          const status = live.element.querySelector('.col-scan-live-status');
          const snap = live.element.querySelector('.col-scan-live-snap');
          document.body.append(live.element);
          await live.start(); await frames(mat,9); assert.equal(ready,1);
          await frames(card,3); assert.equal(copies,1);
          await frames(mat,2);
          assert.equal(ready,1,'Clearing the guide early cannot bypass the double-tap guard');
          assert.notEqual(guide.dataset.state,'ready'); assert.notEqual(status.dataset.state,'ready');
          const waiting = button(live.element,'Capture card');
          assert(waiting.disabled); waiting.click(); assert.equal(copies,1);
          await frames(mat,2,false); assert.equal(ready,2,'The guard and the ready cue transition together');
          capacity=false; await frames(mat,2); assert(button(live.element,'Capture card').disabled);
          assert.notEqual(guide.dataset.state,'ready'); assert.notEqual(status.dataset.state,'ready');
          capacity=true; await frames(mat,3); assert.equal(ready,3);
          await frames(mat,14,false); assert(button(live.element,'Capture card').disabled);
          assert.notEqual(guide.dataset.state,'ready'); assert.notEqual(status.dataset.state,'ready');
          await frames(card,5); assert.equal(copies,2);
          live.stop();
        """)

    def test_handheld_camera_can_rearm_on_a_different_plain_surface_without_a_tap(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          const plain = Uint8Array.from(card, pixel => pixel === 35 ? 38 : 51);
          apiWrite = async () => ELVES;
          await start(ctx);
          await frames(card, 8);
          const status = ctx.live.element.querySelector('.col-scan-live-status');
          const preview = ctx.live.element.querySelector('.col-scan-camera-preview');
          const view = [...ctx.live.element.querySelector('.col-scan-camera-view').children];
          assert(ctx.live.tray.contains(ctx.feedback.indicators));
          assert(view.indexOf(preview) >= 0 && view.indexOf(preview) < view.indexOf(status));
          assert(view.indexOf(status) < view.indexOf(ctx.live.tray));
          assert(status.textContent.includes('Move card out for next'));
          await frames(plain, 3);
          await frames(card, 8);
          assert.equal(encoded.length, 1, 'Momentary loss of detail must not count the same card twice');
          await frames(plain, 12);
          assert.equal(encoded.length, 1, 'The new background itself must never be captured');
          assert(status.textContent.includes('Place the next card inside the corners'));
          await frames(card, 12);
          assert.equal(ctx.pending[0].quantity, 2, 'An identical second copy can follow the new background');
        """)

    def test_capture_next_card_can_recover_when_the_original_background_never_returns(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          const second = Uint8Array.from(card, pixel => pixel + 4);
          apiWrite = async () => ELVES;
          await start(ctx);
          await frames(card, 8);
          await frames(second, 10);
          assert.equal(encoded.length, 1, 'A changing view alone must not trigger another capture');
          const next = button(ctx.live.element, 'Capture next card');
          assert(next.hidden, 'Auto-capture gives the card time to leave the guide');
          await frames(second, 12);
          assert(!next.hidden && !next.disabled);
          next.click(); next.click();
          await frames(second, 12);
          assert.equal(encoded.length, 2, 'One deliberate capture, despite double tap and the held card');
          assert(!button(ctx.live.element, 'Stop auto-capture'));
          await frames(mat, 4); await frames(card, 8);
          assert.equal(ctx.pending[0].quantity, 3, 'Automatic capture is still active');
        """)

    def test_closeup_guide_and_file_capture_request_the_remaining_collector_text(self):
        self.run_js(r"""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit',space:'home',mode:'deck',current:()=>true,finish(){}});
          for (const [evidence, words, subject, shutter] of [
            [{set:'fdn'}, 'Frame just the collector number. Deck Lab already has the set code FDN.',
              'collector number', 'Capture collector number'],
            [{}, 'Frame the set code and collector number together.', 'set code and collector number', 'Capture collector text']
          ]) {
            const photo = colScanRetryPhoto(ctx, {footer:true,name:'Llanowar Elves',evidence,current:()=>true});
            await flush();
            const popup = [...document.querySelectorAll('dialog[open]')].at(-1);
            assert(popup.textContent.includes(words));
            assert(popup.textContent.includes('Take a close-up photo of the ' + subject));
            assert(button(popup,shutter));
            clickText(popup,'Cancel retry');
            assert.equal(await photo,null);
          }
        """)

    def test_retry_accepts_a_native_photo_after_permission_denial_and_drops_late_cancelled_frames(self):
        self.run_js(r"""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit',space:'home',mode:'deck',current:()=>true,finish(){}});
          const retryOptions = {footer:true, name:'Llanowar Elves',current:()=>true};
          navigator.mediaDevices.getUserMedia = async () => { throw Object.assign(Error(), {name:'NotAllowedError'}); };
          let photo = colScanRetryPhoto(ctx,retryOptions);
          await flush();
          let popup = [...document.querySelectorAll('dialog[open]')].at(-1);
          clickText(popup,'Start live camera'); await flush();
          assert(popup.textContent.includes('Camera access was declined'));
          let file = popup.querySelector('input[type="file"]');
          file.files = [{}]; file.fire('change');
          assert.equal(await photo,'QUJD'); assert.equal(ctx.pending.length,0);
          let grant;
          navigator.mediaDevices.getUserMedia = () => new Promise(r => { grant = r; });
          photo = colScanRetryPhoto(ctx,{...retryOptions,footer:false}); await flush();
          popup = [...document.querySelectorAll('dialog[open]')].at(-1);
          clickText(popup,'Start live camera');
          clickText(popup,'Cancel retry');
          assert.equal(await photo,null);
          grant(hardware.stream); await flush();
          assert.equal(hardware.track.stops,1); assert.equal(ctx.pending.length,0);
        """)

    def test_closing_parent_discards_a_late_retry_photo_and_releases_borrowed_video(self):
        self.run_js(r"""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit',space:'home',mode:'deck',current:()=>true,finish(){}});
          drawScanResult(ctx,{read:{name:'Forest',name_exact:true},proposals:[proposal('Forest','fdn','1','name')]},'Photo 1');
          const entry = ctx.retryCopies.get(ctx.pending[0])[0];
          await start(ctx);
          let encodedRetry;
          colScanEncodeCanvas = () => new Promise(r => { encodedRetry = r; });
          const retry = retryAuditPhoto(ctx,entry,false); await flush();
          const popup = ctx.live.element.querySelector('.col-scan-inline-retry');
          clickText(popup,'Capture card');
          ctx.sheet.close();
          await retry; assert(!popup.isConnected);
          encodedRetry('QUJD'); await flush();
          assert.equal(hardware.track.stops,1); assert.equal(ctx.pending[0].quantity,1);
        """)

    def test_whole_card_retry_waits_for_a_different_held_copy_to_leave_then_captures_once(self):
        self.run_js("""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit', space:'home', mode:'deck', current:()=>true, finish(){}});
          const forest = {ok:true, space:'home', read:{name:'Forest',name_exact:true,sets:['FDN'],numbers:['1']},
            proposals:[proposal('Forest','fdn','1','name and number',{finishes:['nonfoil']})]};
          let reads = 0, release;
          apiWrite = async () => ++reads === 1 ? new Promise(r => { release = r; }) : reads === 2 ? ELVES : forest;
          await start(ctx); await frames(card, 8); await frames(mat, 8); await frames(card, 8);
          release({ok:true,space:'home',read:null,proposals:[]}); await flush();
          assert.equal(reads, 1); assert.equal(ctx.cameraReview.entry.source, 'Live card 1');
          clickText(ctx.cameraReview.panel,'Retry card');
          await frames(card, 18);
          assert.equal(reads, 1, 'The second card still in view cannot replace the first scan');
          assert.equal(document.querySelectorAll('dialog[open]').length, 1);
          const retake = ctx.live.element.querySelector('.col-scan-inline-retry');
          const shutter = button(retake,'Capture card');
          assert(shutter.disabled); shutter.click(); await flush(); assert.equal(reads,1);
          await frames(mat, 14); await frames(card, 9);
          assert.equal(reads,1,'The camera waits until the collector has framed the replacement');
          assert(!shutter.disabled); shutter.click(); shutter.click();
          await frames(card, 15);
          assert.equal(reads, 3, 'The retry counts once and the parent waits for that card to leave');
          assert.equal(ctx.unsure.length,0);
          assert.deepEqual(ctx.pending.map(p=>[p.name,p.quantity]), [['Llanowar Elves',1],['Forest',1]]);
          assert.equal(hardware.track.stops,0);
        """)

    def test_guide_uses_the_long_axis_and_turns_the_left_title_edge_upright_for_recognition(self):
        self.run_js(r"""
          for (const [width, height] of [[1920,1080], [1080,1920], [640,480]]) {
            const crop = colScanLiveCrop(width,height);
            assert.equal(crop.sideways, width > height);
            assert(crop.x >= 0 && crop.y >= 0);
            assert(crop.x + crop.width <= width && crop.y + crop.height <= height);
            assert(Math.abs(crop.x * 2 + crop.width - width) <= 2);
            assert(Math.abs(crop.y * 2 + crop.height - height) <= 2);
            const ratio = crop.sideways ? 88 / 63 : 63 / 88;
            assert(Math.abs(crop.width / crop.height - ratio) < .025);
          }
          const wide = colScanLiveCrop(1920,1080), upright = colScanLiveCrop(1920,1080,false);
          assert(wide.width * wide.height > 1.9 * upright.width * upright.height);
          let transform, corners;
          const context = {
            setTransform(...matrix) { transform = matrix; },
            resetTransform() { transform = null; },
            drawImage(source,sx,sy,sw,sh,dx,dy,dw,dh) {
              same([sx,sy,sw,sh], [wide.x,wide.y,wide.width,wide.height]);
              const [a,b,c,d,e,f] = transform;
              const dest = (x,y) => [a*x+c*y+e,b*x+d*y+f];
              // Top-left and bottom-left of the printed card (left and right ends of the preview).
              corners = [dest(dx,dy+dh), dest(dx+dw,dy+dh)];
            }
          };
          const still = {getContext: () => context};
          colLiveKeepStill(still, {}, wide);
          same([still.width,still.height], [wide.height,wide.width]);
          same(corners, [[0,0],[0,still.height]]);
          assert.equal(transform, null);
        """)

    def test_upright_override_updates_the_guide_and_automatically_reads_the_next_card(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let reads = 0;
          apiWrite = async () => { reads++; return ELVES; };
          await start(ctx);
          assert(ctx.live.element.textContent.includes('top of the card pointing left'));
          const position = [...ctx.live.element.querySelectorAll('label')].find(
            label => label.textContent.includes('Card position')).querySelector('select');
          position.value = 'upright'; position.fire('change');
          assert(ctx.live.element.textContent.includes('Fill the guide with the card upright'));
          await frames(mat, 9);
          assert.equal(reads, 0);
          await frames(card, 12);
          assert.equal(reads, 1);
          const crop = colScanLiveCrop(1280,720,false);
          same(encoded[0], ['image/jpeg',crop.width,crop.height]);
        """)

    def test_in_flight_capture_cannot_be_repeated_or_submit_privately_after_a_profile_change(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw()), calls = [];
          let answer;
          apiWrite = (path, body) => {
            calls.push([path, body]);
            return new Promise(resolve => { answer = resolve; });
          };
          await start(ctx);
          await frames(card, 14);
          assert.equal(calls.length, 1);
          same(calls[0], ['/api/collection/scan', {space:'home', photo:'QUJD'}]);
          await frames(card, 20);
          assert.equal(calls.length, 1);
          state.profile = PROFILES[1];
          answer(ELVES);
          await frames(card, 6);
          assert.equal(ctx.pending.length, 0);
          assert.equal(ctx.unsure.length, 0);
          assert(hardware.track.stops > 0, 'Private capture must stop when its viewer changes');
        """)

    def test_identical_copies_and_unsure_card_join_the_reviewed_batch_once_each(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          const replies = [ELVES, ELVES, GHALTA], calls = [];
          apiWrite = async (path, body) => { calls.push(path); return replies.shift(); };
          await start(ctx);
          for (let physical = 0; physical < 3; physical++) {
            await frames(card, 15);
            await frames(mat, 7);
            if (physical === 0) {
              assert(ctx.captureIntro.hidden && ctx.photoField.hidden && ctx.grid.element.hidden && ctx.setLookup.hidden);
              assert(!ctx.captureHint.hidden && ctx.captureHint.textContent.includes('1 pending'));
              assert.equal(foot(ctx, 'review'), null);
              assert(ctx.downloadBatch.hidden && ctx.batchToggle.disabled);
            }
          }
          assert.deepEqual(calls, Array(3).fill('/api/collection/scan'));
          assert.equal(ctx.pending.length, 1);
          assert.equal(ctx.pending[0].quantity, 2);
          assert.equal(ctx.unsure.length, 1);
          assert(ctx.checkList.textContent.includes('Ghalta'));
          assert(ctx.checkList.textContent.includes('Live card 3'));
          const crop = colScanLiveCrop(1280, 720);
          same(encoded, Array(3).fill(['image/jpeg', crop.height, crop.width]));
          assert.strictEqual(ctx.cameraReview.entry, ctx.unsure[0]);
          foot(ctx, 'camera').click(); await flush();
          const stop = ctx.live.element.querySelector('[aria-label="Stop camera"]');
          stop.focus(); stop.click();
          assert(document.activeElement === ctx.checks, 'Stop opens the waiting physical copy for review');
          assert(!ctx.captureIntro.hidden && !ctx.photoField.hidden && !ctx.grid.element.hidden && !ctx.setLookup.hidden);
          assert(ctx.captureHint.hidden);
          assert(ctx.live.element.querySelector('.col-scan-diag-details')?.querySelector('.col-scan-first-pass')?.textContent.includes('3 live scans · 1 printing check (33.3%) · 0 finish-only prompts'));
          assert(foot(ctx, 'review') && !ctx.downloadBatch.hidden && !ctx.batchToggle.disabled);
          ctx.sheet.close();
          assert.equal(hardware.track.stops, 1);
        """)

    def test_busy_recognizer_retries_the_same_capture_without_duplicate_copies(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let calls = 0;
          apiWrite = async () => {
            if (++calls === 1) throw new ApiError(429, 'Scanner is busy');
            return ELVES;
          };
          await start(ctx);
          await frames(card, 35);
          assert.equal(calls, 1, 'Waiting for the retry delay while the card sits still');
          assert.equal(ctx.pending.length, 0);
          flushTimers(); await flush();
          assert.equal(calls, 2);
          assert.equal(ctx.pending[0].quantity, 1);
          await frames(card, 35); flushTimers(); await flush();
          assert.equal(calls, 2, 'The retry cannot create another capture');
          await frames(mat, 7);
          await frames(card, 15);
          assert.equal(calls, 3);
          assert.equal(ctx.pending[0].quantity, 2);
        """)

    def test_busy_recognizer_keeps_the_source_photo_after_bounded_retries(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          const bodies = [];
          apiWrite = async (_path, body) => { bodies.push(body); throw new ApiError(429, 'Scanner busy'); };
          await start(ctx);
          await frames(card, 12);
          for (let i = 0; i < 9; i++) { flushTimers(); await flush(); }
          assert.equal(bodies.length, 5);
          assert(bodies.every(body => body === bodies[0]));
          same(ctx.pending, []);
          const [entry] = ctx.unsure;
          assert.equal(ctx.unsure.length, 1); assert.equal(entry.source, 'Live card 1');
          assert.equal(ctx.reviewPhotos.get(entry).photo, bodies[0].photo);
          assert.strictEqual(ctx.cameraReview.entry, entry);
          assert(ctx.cameraReview.panel.contains(ctx.name) && !ctx.typed.hidden);
          assert.match(ctx.feedback.outcome.textContent, /Scanner busy.*Identify card or Retry scan/);
        """)

    def test_live_connection_failure_retries_saved_bytes_once_without_recapturing(self):
        self.run_js(r"""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Audit storage', space:'home', mode:'section', current:()=>true, finish(){}});
          const calls = [], retries = [];
          const read = colScanReadRequest;
          colScanReadRequest = (body, options) => read(body, {...options, onRetry: event => retries.push(event)});
          apiWrite = async (_path, body) => {
            calls.push(body);
            if (calls.length === 1) throw new ApiError(0, 'Connection lost');
            if (calls.length === 2) return {...ELVES, proposals:[{...ELVES.proposals[0], finishes:['nonfoil']}]};
            throw new ApiError(504, 'Recognition timed out');
          };
          await start(ctx);
          await frames(card, 16); flushTimers(); await flush();
          assert.equal(calls.length, 2);
          assert.strictEqual(calls[0], calls[1]);
          assert.equal(ctx.pending[0].quantity, 1);
          await frames(mat, 7); await frames(card, 25);
          for (let i = 0; i < 5; i++) { flushTimers(); await frames(card, 10); }
          assert.equal(calls.length, 4);
          assert.strictEqual(calls[2], calls[3]);
          assert.equal(ctx.pending[0].quantity, 1);
          assert.equal(ctx.unsure.length, 1);
          assert.equal(ctx.unsure[0].source, 'Live card 2');
          assert.match(ctx.feedback.outcome.textContent, /Recognition timed out.*Identify card or Retry scan/);
          assert.equal(ctx.reviewPhotos.get(ctx.unsure[0]).photo, calls[2].photo);
          same(retries, [{status:0, attempt:2, delayMs:1000}, {status:504, attempt:2, delayMs:1000}]);
        """)

    def test_leaving_a_live_session_cancels_a_waiting_recognition_retry(self):
        for leave in ("ctx.sheet.close();", "document.hidden = true; document.fire('visibilitychange');"):
            with self.subTest(leave=leave):
                self.run_js(r"""
                  const ctx = openScanSheet(draw()); let calls = 0, signal;
                  apiWrite = async (_path, _body, _method, options) => {
                    calls++; signal = options.signal; throw new ApiError(429, 'Busy');
                  };
                  await start(ctx); await frames(card, 14); assert.equal(calls, 1);
                """ + leave + r"""
                  flushTimers(); await flush();
                  assert(signal.aborted); assert.equal(calls, 1); same(ctx.pending, []);
                """)

    def test_a_stack_can_be_captured_during_ocr_and_stop_finishes_it_in_order(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let calls = 0, resolveFirst;
          apiWrite = async () => {
            calls++;
            return calls === 1 ? new Promise(resolve => { resolveFirst = resolve; }) : ELVES;
          };
          await start(ctx);
          await frames(card, 10);
          assert.equal(calls, 1);
          for (let replacement = 0; replacement < 7; replacement++) {
            await frames(mat, 3);
            await frames(card, 10);
          }
          assert.equal(calls, 1, 'The server handles only one crop at a time');
          assert(ctx.live.element.textContent.includes('Live card 8 captured'));
          assert(ctx.live.element.textContent.includes('1 processing · 7 queued'));
          clickText(ctx.sheet.body, 'Stop camera');
          assert.equal(hardware.track.stops, 1);
          assert(ctx.live.active);
          assert(ctx.live.element.textContent.includes('Reading 8 remaining cards'));
          assert.equal(foot(ctx, 'review'), null);
          resolveFirst(ELVES);
          await frames(mat, 12);
          assert.equal(calls, 8);
          assert.equal(ctx.pending[0].quantity, 8);
          assert(!ctx.live.active && foot(ctx, 'review'));
          assert.equal(hardware.track.stops, 1);
        """)

    def test_optional_shutter_rejects_a_double_tap_and_auto_capture_stays_active(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await start(ctx);
          const shutter = button(ctx.live.element, 'Capture card');
          assert(shutter.hidden && !ctx.live.element.querySelector('.col-scan-manual').checked);
          assert(!button(ctx.sheet.body, 'Start auto-capture') && !button(ctx.sheet.body, 'Stop auto-capture'));
          shutter.click(); await frames(card, 1);
          manualShutter(ctx.live.element);
          assert(!shutter.hidden && !shutter.disabled);
          assert.equal(encoded.length, 0, 'One frame has not yet settled');
          shutter.click(); shutter.click();
          const snap = ctx.live.element.querySelector('.col-scan-live-snap');
          assert(!snap.hidden); assert(ctx.feedback.indicators.textContent.includes('Live card 1 captured'));
          assert(ctx.live.element.textContent.includes('Live card 1 captured'));
          await frames(card, 7);
          assert(snap.hidden);
          assert.equal(ctx.pending[0].quantity, 1);
          await frames(mat, 4);
          await frames(card, 10);
          assert.equal(ctx.pending[0].quantity, 2, 'The next copy is automatic with the manual shutter still enabled');
          assert(ctx.live.active);
        """)

    def test_camera_settings_keep_the_current_read_and_pause_new_presentations(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let finishRead;
          apiWrite = () => new Promise(resolve => { finishRead = resolve; });
          await start(ctx);
          await frames(card, 8);
          assert.equal(encoded.length, 1);
          const settings = ctx.live.element.querySelector('.col-scan-camera-settings');
          settings.click();
          assert(ctx.live.element.querySelector('.col-scan-camera-view').inert);
          await frames(mat, 6);
          finishRead(ELVES); await flush(); await frames(card, 8);
          assert.equal(ctx.pending[0].quantity, 1);
          assert.equal(encoded.length, 1);
          assert.equal(hardware.track.stops, 0);
          clickText(ctx.live.settingsPanel, 'Back to camera');
          assert.equal(document.activeElement, settings);
          await frames(card, 8);
          assert.equal(encoded.length, 1, 'Returning from settings cannot recount the card still in view');
          apiWrite = async () => ELVES;
          await frames(mat, 8); await frames(card, 8);
          assert.equal(ctx.pending[0].quantity, 2);
        """)

    def test_stop_brings_every_unresolved_photo_and_its_choices_into_review(self):
        self.run_js(r"""
          for (const stopWhileProcessing of [false, true]) {
            const ctx = openScanSheet(draw());
            let finishRead;
            apiWrite = () => new Promise(resolve => { finishRead = resolve; });
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            await start(ctx);
            await frames(card, 6);
            if (!stopWhileProcessing) {
              finishRead(GHALTA); await flush();
              assert.strictEqual(ctx.cameraReview.entry, ctx.unsure[0]);
              foot(ctx, 'camera').click(); await flush();
            }
            clickText(ctx.live.element, 'Stop camera');
            if (stopWhileProcessing) {
              assert(ctx.live.active && !ctx.checks.scrolled);
              finishRead(GHALTA); await flush();
            }
            assert(!ctx.live.active && ctx.unsure.length === 1);
            assert.equal(document.activeElement, ctx.checks);
            assert.equal(ctx.checks.scrollOptions.block, 'start');
            assert(!ctx.checkCurrent.textContent.includes('above'));
            const row = ctx.checkList.querySelector('.col-scan-check');
            assert(row.querySelector('.col-scan-source-photo'));
            const choice = row.querySelector('.col-scan-pick');
            assert(choice && !button(ctx.live.element,'Start live camera').disabled);
            choice.click();
            assert.equal(ctx.pending[0].quantity, 1);
            assert.equal(ctx.unsure.length, 0);
            ctx.sheet.close();
          }
        """)

    def test_closing_drops_buffered_captures_before_upload_and_ignores_an_in_flight_answer(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let resolve, sent = 0;
          apiWrite = () => { sent++; return new Promise(r => { resolve = r; }); };
          await start(ctx);
          await frames(card, 4);
          await frames(mat, 3);
          await frames(card, 4);
          assert.equal(encoded.length, 2);
          assert.equal(sent, 1);
          clickText(ctx.sheet.body, 'Stop camera');
          ctx.sheet.close();
          resolve(ELVES); await frames(mat, 5);
          assert.equal(sent, 1);
          assert.equal(ctx.pending.length, 0);
          assert.equal(ctx.unsure.length, 0);
        """)

    def test_user_dismissal_finishes_captures_and_preserves_failed_image_for_review(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let resolve, calls = 0;
          apiWrite = () => { calls++; return new Promise(r => { resolve = r; }); };
          await start(ctx);
          await frames(card, 4);
          await frames(mat, 3);
          colScanEncodeCanvas = async () => { throw Error('image too large'); };
          await frames(card, 4);
          ctx.sheet.dialog.querySelector('.sheet-close').click();
          assert(ctx.live.active && !ctx.sheet.closed && !ctx.sheet.body.hidden);
          assert.equal(hardware.track.stops, 1);
          resolve(ELVES); await frames(mat, 4);
          assert(!ctx.live.active && !ctx.sheet.closed);
          assert.equal(calls, 1);
          assert.equal(ctx.pending[0].quantity, 1);
          assert.equal(ctx.unsure.length, 1);
          assert(ctx.checkList.textContent.includes('Live card 2'));
          ctx.sheet.dialog.querySelector('.sheet-close').click();
          assert(ctx.sheet.dialog.textContent.includes('1 card and 1 unresolved photo'));
        """)

    def test_hiding_tab_releases_images_and_keeps_only_interrupted_card_labels_to_check(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let calls = 0, resolve;
          apiWrite = async () => ++calls === 1 ? ELVES : new Promise(r => { resolve = r; });
          await start(ctx);
          for (let i = 0; i < 3; i++) {
            await frames(mat, 3);
            await frames(card, 4);
          }
          assert.equal(encoded.length, 3);
          assert.equal(calls, 2);
          assert.equal(ctx.pending[0].quantity, 1);
          document.hidden = true;
          document.fire('visibilitychange');
          window.fire('pagehide');
          assert.equal(hardware.track.stops, 1);
          assert(!ctx.live.active);
          resolve(ELVES);
          document.hidden = false;
          document.fire('visibilitychange'); await frames(mat, 6);
          assert.equal(calls, 2);
          assert.equal(ctx.pending[0].quantity, 1);
          same(ctx.unsure.map(entry => entry.source), ['Live card 2','Live card 3']);
          assert.equal(foot(ctx, 'review').disabled, false);
          foot(ctx, 'review').click();
          assert(!ctx.sheet.closed && document.activeElement === ctx.checks);
        """)

    def test_identity_change_before_tab_hides_keeps_interrupted_labels_private(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let resolve;
          apiWrite = () => new Promise(r => { resolve = r; });
          await start(ctx); await frames(card, 4);
          state.profile = PROFILES[1]; document.hidden = true;
          document.fire('visibilitychange');
          resolve(ELVES); await frames(mat, 6);
          assert(!ctx.live.active);
          assert.equal(ctx.unsure.length, 0);
          assert.equal(ctx.pending.length, 0);
        """)

    def test_permission_grant_after_sheet_closes_releases_new_tracks(self):
        self.run_js(r"""
          let grant;
          navigator.mediaDevices.getUserMedia = () => new Promise(resolve => { grant = resolve; });
          const ctx = openScanSheet(draw());
          apiWrite = () => assert.fail('A closed sheet cannot submit a frame');
          showBatch(ctx);
          clickText(ctx.sheet.body, 'Start live camera');
          await flush();
          assert(grant);
          ctx.sheet.close();
          grant(hardware.stream);
          await frames(card, 8);
          assert.equal(hardware.track.stops, 1);
          assert(!videos.some(video => video.srcObject));
        """)

    def test_review_waits_for_the_camera_to_open_without_cancelling_permission(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await shoot(ctx);
          let grant;
          navigator.mediaDevices.getUserMedia = () => new Promise(resolve => { grant = resolve; });
          clickText(ctx.sheet.body, 'Start live camera'); await flush();
          assert(ctx.trayButton.hidden);
          await colScanOpenCameraReview(ctx);
          assert(ctx.live.active && !ctx.cameraReview);
          grant(hardware.stream); await flush();
          assert.equal(hardware.track.stops, 0);
          assert(!ctx.trayButton.hidden);
          ctx.trayButton.click(); await flush();
          assert.match(ctx.cameraReview.panel.textContent, /1 pending/);
        """)

    def test_printing_picker_can_finish_after_backgrounding_stops_the_camera(self):
        self.run_js("""
          for (const confirm of [false, true]) {
            const ctx = openScanSheet(draw());
            apiWrite = async () => ELVES;
            await shoot(ctx);
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            clickText(ctx.sheet.body, 'Start live camera'); await flush();
            ctx.trayButton.click(); await flush();
            let picker, answer;
            pickPrinting = (name, opts) => new Promise(resolve => {
              picker = colOpenSheet(name, {onClose: () => resolve(answer)});
              opts.onOpen(picker);
            });
            button(ctx.cameraReview.panel, 'Other printings…').click(); await flush();
            document.hidden = true; document.fire('visibilitychange');
            document.hidden = false; document.fire('visibilitychange'); await flush();
            assert(!ctx.cameraReview && !ctx.live.active && !picker.closed);
            answer = confirm ? {set:'m19', number:'314', finish:'foil'} : null;
            picker.close(); await flush();
            same(ctx.pending.map(c => [c.set, c.finish, c.quantity]),
              [confirm ? ['m19', 'foil', 1] : ['fdn', 'nonfoil', 1]]);
            assert(!foot(ctx, 'review').disabled && !ctx.batchToggle.disabled);
            ctx.sheet.close();
          }
        """)

    def test_sensor_rotation_rearms_automatically_and_track_end_stops_capture(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          const texturedMat = Uint8Array.from(mat, (_, i) => (Math.floor(i / 40) + i) % 2 ? 100 : 165);
          let seen = 0;
          apiWrite = async () => { seen++; return ELVES; };
          showBatch(ctx);
          image = texturedMat;
          clickText(ctx.sheet.body, 'Start live camera'); await flush();
          await frames(texturedMat, 12);
          assert.equal(seen, 0, 'A patterned play surface must never be captured');
          await frames(card, 12);
          assert.equal(seen, 1);
          const video = videos.find(node => node.srcObject);
          assert(video);
          video.videoWidth = 720;
          video.videoHeight = 1280;
          video.fire('resize');
          await frames(card, 15);
          assert.equal(seen, 1, 'Rotating with the counted card still in view must not count it again');
          assert(!button(ctx.live.element,'Use empty guide'));
          await frames(mat, 8);
          await frames(texturedMat, 16);
          assert.equal(seen, 1, 'Returning to a patterned surface after a blank glimpse is not a card');
          await frames(card, 15);
          assert.equal(seen, 2, 'The new guide accepts the next presentation without an empty-guide button');
          hardware.track.readyState = 'ended';
          hardware.track.fire('ended');
          await frames(mat, 5);
          await frames(card, 10);
          assert.equal(seen, 2);
          assert(!ctx.live.active);
          assert(!video.srcObject);
        """)

    def test_waits_for_a_current_camera_image_without_ending_the_session(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let reads = 0;
          apiWrite = async () => { reads++; return ELVES; };
          await start(ctx);
          const video = videos.find(node => node.srcObject);
          manualShutter(ctx.live.element);
          const shutter = button(ctx.live.element, 'Capture card');
          shutter.focus();
          video.readyState = 1;
          await frames(card, 10);
          assert.equal(reads, 0, 'Metadata alone must not capture a card');
          assert(shutter.disabled && ctx.live.active);
          assert(document.activeElement === button(ctx.live.element, 'Stop camera'));
          assert(ctx.live.element.textContent.includes('Waiting for a camera image'));
          video.readyState = 4;
          await frames(card, 10);
          assert.equal(reads, 1);
          assert(!shutter.disabled);
        """)

    def test_a_muted_track_does_not_rearm_a_card_that_remains_in_view(self):
        self.run_js(r"""
          const ctx = openScanSheet(draw());
          let reads = 0;
          apiWrite = async () => { reads++; return ELVES; };
          await start(ctx);
          await frames(card, 10);
          assert.equal(reads, 1);
          await frames(mat, 1);
          hardware.track.muted = true;
          await frames(mat, 7);
          hardware.track.muted = false;
          await frames(card, 10);
          assert.equal(reads, 1, 'A blank interrupted feed is not evidence that a card was removed');
          await frames(mat, 7);
          await frames(card, 10);
          assert.equal(reads, 2);
        """)

    def test_an_already_ended_camera_track_leaves_the_restart_option(self):
        self.run_js(r"""
          hardware.track.readyState = 'ended';
          const ctx = openScanSheet(draw());
          showBatch(ctx);
          clickText(ctx.live.element, 'Start live camera');
          await flush();
          assert(!ctx.live.active);
          assert(!videos.some(video => video.srcObject));
          assert(!button(ctx.live.element, 'Start live camera').hidden);
          assert(ctx.live.element.textContent.includes('The camera disconnected'));
        """)

    def test_a_camera_switch_waits_until_the_current_card_is_read(self):
        self.run_js(r"""
          const next = trackFixture();
          hardware.track.getSettings = () => ({deviceId: 'phone'});
          next.track.getSettings = () => ({deviceId: 'webcam'});
          navigator.mediaDevices.enumerateDevices = async () => [
            {kind:'videoinput',deviceId:'phone',label:'Phone'},
            {kind:'videoinput',deviceId:'webcam',label:'USB camera'},
          ];
          let openings = 0, finish;
          navigator.mediaDevices.getUserMedia = async () => ++openings === 1 ? hardware.stream : next.stream;
          apiWrite = () => new Promise(resolve => { finish = resolve; });
          const ctx = openScanSheet(draw()), picker = ctx.live.element.querySelector('select');
          await start(ctx);
          picker.focus();
          await frames(card, 10);
          assert(finish && picker.disabled);
          assert(document.activeElement === button(ctx.live.element, 'Stop camera'));
          picker.value = 'webcam'; picker.fire('change');
          assert.equal(openings, 1);
          assert.equal(hardware.track.stops, 0);
          finish(ELVES);
          await frames(card, 6);
          assert.equal(ctx.pending.length, 1);
          assert(!picker.disabled);
          picker.value = 'webcam'; picker.fire('change');
          await flush();
          assert.equal(openings, 2);
          assert.equal(hardware.track.stops, 1);
          await frames(card, 15);
          assert.equal(encoded.length, 1, 'Switching cameras with the same card in view cannot count it twice');
          await frames(mat, 14); await frames(card, 10);
          assert.equal(encoded.length, 2, 'The next card counts after the new camera sees the guide clear');
          finish(ELVES); await flush();
          assert.equal(ctx.pending[0].quantity,2);
        """)

    def test_a_chosen_webcam_reads_a_card_already_in_its_view_without_setup(self):
        self.run_js(r"""
          const next = trackFixture(), requested = [];
          hardware.track.getSettings = () => ({deviceId: 'phone'});
          next.track.getSettings = () => ({deviceId: 'webcam'});
          navigator.mediaDevices.enumerateDevices = async () => [
            {kind:'videoinput',deviceId:'phone',label:'Phone'},
            {kind:'videoinput',deviceId:'webcam',label:'USB camera'},
          ];
          navigator.mediaDevices.getUserMedia = async constraints => {
            requested.push(constraints);
            return requested.length === 1 ? hardware.stream : next.stream;
          };
          const ctx = openScanSheet(draw()), picker = ctx.live.element.querySelector('select');
          let reads = 0;
          apiWrite = async () => { reads++; return ELVES; };
          await start(ctx);
          assert.equal(picker.value,'phone');
          image = card;
          picker.value = 'webcam'; picker.fire('change');
          await frames(card, 10);
          assert.equal(hardware.track.stops, 1);
          assert.equal(requested[1].video.deviceId.exact, 'webcam');
          assert.equal(requested[1].audio, false);
          assert.equal(reads, 1, 'The card already in view on the new camera counted');
          await frames(mat, 12);
          await frames(card, 10);
          assert.equal(reads, 2);
          document.hidden = true;
          document.fire('visibilitychange');
          assert.equal(next.track.stops, 1);
          assert(!ctx.live.active);
        """)

    def test_permission_refusal_keeps_still_and_typed_paths_available(self):
        self.run_js(r"""
          navigator.mediaDevices.getUserMedia = async () => {
            throw Object.assign(new Error('PRIVATE OS DETAIL'), {name:'NotAllowedError'});
          };
          const ctx = openScanSheet(draw());
          showBatch(ctx);
          clickText(ctx.sheet.body, 'Start live camera');
          await frames(card, 4);
          assert(!ctx.live.active);
          assert(!ctx.sheet.body.textContent.includes('PRIVATE OS DETAIL'));
          assert(!ctx.input.disabled);
          assert(!ctx.name.disabled);
          assert(!videos.some(video => video.srcObject));
          apiWrite = async () => ELVES;
          await shoot(ctx);
          assert.equal(ctx.pending.length, 1);
        """)
