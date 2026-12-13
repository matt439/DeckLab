"""Live captures can wait for recognition without losing their physical-copy identity."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live
from decklab.tests import test_collection_scan_ui as scan


@unittest.skipUnless(scan.NODE, "Node.js is not installed")
class LiveScanQueueTests(unittest.TestCase):
    def run_js(self, code):
        scan.CollectionScanUiTests.run_js(self, live.CAMERA + code)

    def test_confirming_an_empty_guide_rearms_without_staging_a_capture(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let uploads = 0;
          apiWrite = async () => { uploads++; return ELVES; };
          await start(ctx);
          const empty = button(ctx.live.element, 'Guide is empty');
          const status = ctx.live.element.querySelector('.col-scan-live-status');
          assert(empty.hidden);
          await frames(card, 8);
          assert.equal(uploads, 1); assert(empty.hidden);
          await frames(card, 24);
          assert(!empty.hidden && !button(ctx.live.element,'Capture next card').hidden);
          // A stale confirmation cannot calibrate a frozen image. Neither can a
          // tap while the camera is parked for review.
          now += 1400; empty.click(); assert(!empty.hidden);
          await frames(card, 1);
          const pause = await ctx.live.pauseForRetry(() => true);
          assert(empty.hidden); empty.click();
          pause.resume(); await frames(card, 1); assert(!empty.hidden);
          // The user clears the view and confirms before the next automatic sample.
          const background = sharp => mat.map((_, i) => Math.floor(i / 40) < 17 ? 230 :
            (i % 40 < 23 ? 160 : 185) + ((i % 40 + Math.floor(i / 40)) % 2 ? sharp : 0));
          image = background(6); empty.click();
          assert(empty.hidden); assert(status.textContent.includes('Place the next card'));
          empty.click();
          await frames(image, 10);
          assert.equal(uploads, 1); assert.equal(encoded.length, 1);
          assert.equal(ctx.unsure.length, 0); assert.equal(ctx.pending[0].quantity, 1);
          await frames(card, 12);
          assert.equal(uploads, 2); assert.equal(ctx.pending[0].quantity, 2);
          // The now-sharper table would ordinarily look partly occupied.
          await frames(background(28), 20);
          await frames(card, 16);
          assert.equal(uploads, 3); assert.equal(ctx.pending[0].quantity, 3);
        """)

    def test_return_from_batch_review_respects_the_last_observed_card_removal(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await start(ctx);
          const review = async () => {
            ctx.trayButton.click(); await flush();
            foot(ctx,'camera').click(); await flush();
          };
          await review();
          await frames(card, 9);
          assert.equal(ctx.pending[0]?.quantity, 1, 'Reviewing an empty tray must leave the first capture armed');
          await review();
          await frames(card, 9);
          assert.equal(ctx.pending[0].quantity, 1, 'A card still in the guide must stay latched');
          await frames(mat, 9);
          await review();
          await frames(card, 9);
          assert.equal(ctx.pending[0].quantity, 2, 'The previous card already left before the tray opened');
        """)

    def test_intake_retry_preserves_observed_marks_and_language_and_reviews_disagreement(self):
        self.run_js("""
          const ctx = openScanSheet(draw()), name = 'Llanowar Elves';
          const read = {name,name_exact:true,numbers:[],sets:[],foil:true,finish_confirmed:true,language:'ja'};
          const p = proposal(name,'fdn','227','name',{finish:'foil',finishes:['nonfoil','foil'],language:'ja'});
          apiWrite = async () => ({...ELVES,read,proposals:[p]});
          await start(ctx); await frames(card, 9);
          assert.equal(ctx.unsure.length, 1);
          colScanRetryPhoto = async () => 'freshPhoto';
          apiWrite = async () => ({...ELVES,read:{...read,numbers:['227'],sets:['FDN'],foil:false,finish_confirmed:false,language:''},
            proposals:[{...p,how:'name and number',finish:'nonfoil',language:''}]});
          button(ctx.cameraReview.panel,'Tilt and rescan').click(); await flush();
          assert(ctx.unsure[0].needsFinish, 'A mark without a bound edition cannot confirm the fresh printing');
          button(ctx.result,'Foil').click(); await flush();
          assert.equal(ctx.unsure.length, 0);
          assert.equal(ctx.pending[0].finish, 'foil');
          assert.equal(ctx.pending[0].language, 'ja');

          apiWrite = async () => ({...ELVES,read,proposals:[p]});
          await frames(mat, 9); await frames(card, 9);
          apiWrite = async () => ({...ELVES,read:{...read,numbers:['227'],sets:['FDN'],foil:false,nonfoil:true,language:'en'},
            proposals:[{...p,how:'name and number',finish:'nonfoil',language:'en'}]});
          button(ctx.cameraReview.panel,'Tilt and rescan').click(); await flush();
          assert.equal(ctx.pending[0].quantity, 1, 'Disputed marks must not stage another foil');
          assert(ctx.unsure[0].needsFinish);
          assert.equal(ctx.cameraReview.entry, ctx.unsure[0]);
          const choices = ctx.result.querySelectorAll('.col-scan-pick');
          assert.equal(choices.length, 2);
          choices[0].click(); await flush();
          same(ctx.pending.map(c=>[c.finish,c.quantity]), [['foil',1],['nonfoil',1]]);
          assert.equal(ctx.pending[1].language, '');
        """)

    def test_batch_tray_corrects_a_counted_printing_and_keeps_queued_intake_in_order(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          assert(ctx.batchPanel.hidden && !ctx.batchPanel.contains(ctx.live.element));
          let releaseRead, calls = 0;
          apiWrite = async () => ++calls === 1 ? new Promise(r => {releaseRead = r;}) : GHALTA;
          await start(ctx);
          await frames(card, 8); await frames(mat, 6); await frames(card, 8);
          assert.match(ctx.trayButton.getAttribute('aria-label'), /2 scanned cards.*2 awaiting recognition/);
          ctx.trayButton.click(); await flush();
          assert(!ctx.workspace.hidden);
          releaseRead(ELVES); await flush();
          const tray = ctx.cameraReview.panel;
          assert.match(tray.textContent, /1 pending.*1 awaiting recognition/);
          assert(tray.contains(ctx.list) && !ctx.list.hidden);
          let picker, finishPick;
          pickPrinting = async (name, opts) => {
            picker = colOpenSheet(name);
            opts.onOpen(picker);
            return new Promise(resolve => {finishPick = resolve;});
          };
          button(tray, 'Other printings…').click(); await flush();
          await frames(card, 12);
          assert(ctx.live.active && ctx.cameraReview.panel === tray && calls === 1 && ctx.picking);
          picker.close(); finishPick({set:'m19',number:'314',finish:'foil'}); await flush();
          assert.deepEqual([ctx.pending[0].set, ctx.pending[0].finish], ['m19','foil']);
          assert(ctx.feedback.outcome.hidden, 'The prior printing no longer describes this card.');
          foot(ctx,'camera').click(); await flush();
          assert(ctx.live.active && !ctx.workspace.hidden);
          assert.equal(hardware.track.stops, 0); assert.equal(calls,2);
          assert.match(ctx.trayButton.getAttribute('aria-label'), /2 scanned cards.*1 pending.*1 to check$/);
          const earlier = ctx.unsure[0];
          assert.equal(ctx.cameraReview.entry, earlier);
          assert.equal(earlier.source, 'Live card 2');
          foot(ctx,'camera').click();
          assert.equal(document.activeElement,ctx.trayButton);
          assert.equal(ctx.unsure.length,1);
        """)

    def test_removing_an_earlier_row_keeps_the_other_result_until_that_copy_is_removed(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let calls = 0;
          apiWrite = async () => ++calls === 1 ? ELVES : {...ELVES,
            proposals:[proposal('Forest','abc','12','name and number')]};
          await start(ctx); await frames(card, 12); await frames(mat, 6); await frames(card, 12);
          ctx.trayButton.click(); await flush();
          const tray = ctx.cameraReview.panel;
          assert.equal(ctx.pending.length, 2);
          const removeOne = () => button(tray,'Remove one copy').click();
          removeOne();
          assert(!ctx.feedback.outcome.hidden && ctx.feedback.outcome.textContent.includes('Forest'));
          removeOne(); foot(ctx,'camera').click();
          assert(ctx.feedback.outcome.hidden && !ctx.pending.length && ctx.live.active);
        """)

    def test_batch_tray_removes_optional_printing_actions_when_the_counted_copy_is_removed(self):
        self.run_js("""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Scan Main deck',space:'home',mode:'deck',current:()=>true,finish(){}});
          const name = 'Llanowar Elves';
          drawScanResult(ctx,{read:{name,name_exact:true,numbers:['227']},
            proposals:[proposal(name,'fdn','227','name')]},'Photo 1');
          await start(ctx);
          ctx.trayButton.click(); await flush();
          const tray = ctx.cameraReview.panel;
          assert.match(tray.textContent, /1 optional printing/);
          const check = tray.querySelector('.col-scan-check').querySelector('button');
          assert(check.textContent.includes('Photo 1'));
          button(tray, 'Remove one copy').click();
          assert(!tray.contains(check));
          assert.match(tray.textContent, /0 counted/);
          foot(ctx,'camera').click();
          assert(!ctx.workspace.hidden && ctx.live.active && !ctx.pending.length);
        """)

    def test_existing_checks_remain_available_while_parked_captures_reserve_room(self):
        self.run_js("""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Scan Main deck',space:'home',mode:'deck',current:()=>true,finish(){}});
          const name = 'Llanowar Elves';
          drawScanResult(ctx, {read:{name,name_exact:true,numbers:['227']},
            proposals:[proposal(name,'fdn','227','name')]}, 'Photo 1');
          const optional = ctx.retryCopies.get(ctx.pending[0])[0];
          const interrupted = Array.from({length:COL_SCAN_UNSURE_MAX - 2}, (_, i) => 'Earlier card ' + (i + 1));
          const camera = colScanCaptureOptions(ctx,'grid');
          interrupted.forEach(source => camera.accept(source));
          camera.interrupted(interrupted);
          const earlier = ctx.unsure.at(-1);
          let releaseRead, calls = 0;
          apiWrite = async () => ++calls === 1 ? new Promise(resolve => {releaseRead = resolve;}) : ELVES;
          await start(ctx);
          await frames(card, 8); await frames(mat, 6); await frames(card, 8);
          ctx.trayButton.click(); await flush();
          releaseRead({...ELVES,proposals:[]}); await flush();
          const check = entry => ctx.cameraReview.checkRows.get(entry).querySelector('button');
          assert.equal(ctx.unsure.length, COL_SCAN_UNSURE_MAX - 1);
          assert(!check(earlier).disabled);
          check(optional).click(); await flush();
          button(ctx.cameraReview.panel, 'Correct this scan').click();
          assert.match(ctx.message.textContent, /Resolve another check/);
          assert(ctx.pending.includes(optional.card) && ctx.cameraReview.entry === optional);
          foot(ctx,'camera').click(); await flush();
          assert.equal(calls, 2);
          assert.equal(ctx.pending.reduce((total, card) => total + card.quantity, 0), 2);
          assert.equal(ctx.unsure.length, COL_SCAN_UNSURE_MAX - 1);
          assert.equal(ctx.cameraReview.entry.source,'Live card 1');
          foot(ctx,'camera').click(); await flush();
          ctx.trayButton.click(); await flush();
          assert(!check(earlier).disabled);
          check(earlier).click(); await flush();
          assert.strictEqual(ctx.cameraReview.entry,earlier); assert(ctx.unsure.includes(earlier));
        """)

    def test_removing_a_manually_identified_copy_clears_its_partial_count_banner(self):
        self.run_js("""
          as('matt', MAY.admin);
          const ctx = openAuditScan({title:'Scan Main deck',space:'home',mode:'deck',current:()=>true,finish(){}});
          apiWrite = async () => ({...ELVES, proposals:[
            proposal('Forest','xyz','12','name'), proposal('Island','xyz','13','name')]});
          await start(ctx); await frames(card,12);
          assert.equal(ctx.cameraReview.entry, ctx.unsure[0]);
          ctx.result.querySelector('.col-scan-pick').click(); await flush();
          assert.match(ctx.feedback.outcome.textContent, /Counted Forest/);
          assert.equal(ctx.feedback.outcome.dataset.source, 'Live card 1');
          ctx.trayButton.click(); await flush();
          button(ctx.cameraReview.panel,'Remove one copy').click();
          foot(ctx,'camera').click();
          assert.equal(ctx.pending.length, 0);
          assert(ctx.live.active && ctx.feedback.outcome.hidden);
        """)

    def test_withdraw_before_encoding_preserves_other_presentations_and_ignores_late_failures(self):
        self.run_js("""
          const encodes = [], events = [], reads = [], errors = [];
          colScanEncodeCanvas = () => new Promise(resolve => encodes.push(resolve));
          const camera = colScanLive({
            isCurrent: () => true, canScan: () => true, canCapture: () => true,
            onCapture: label => events.push('shutter ' + label),
            feedback: {unlock() {}, capture: label => events.push('cue ' + label)},
            submit: async (photo, current, label) => {
              assert(current()); reads.push([label, photo]); return 'added';
            },
            interrupted: labels => errors.push(...labels), captureError: label => errors.push(label),
          });
          document.body.append(camera.element);
          await camera.start(); await frames(mat, 12);
          for (let i = 0; i < 3; i++) {
            await frames(card, 8); await frames(mat, 6);
          }
          same(events, [1, 2, 3].flatMap(i => ['shutter Live card ' + i, 'cue Live card ' + i]));
          assert(camera.withdraw('Live card 3'));
          assert(!camera.withdraw('Live card 3'));
          assert(camera.withdraw('Live card 1'));
          encodes[1]('second'); await flush();
          same(reads, [['Live card 2', 'second']]); // First encoder is still waiting.
          encodes[2](null); encodes[0](null); await flush();
          assert(!camera.withdraw('Live card 2'));
          clickText(camera.element, 'Stop camera');
          same(errors, []); assert(!camera.active);
        """)

    def test_withdraw_during_recognition_aborts_that_read_and_keeps_the_guide_latched(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let calls = 0, signal, answer;
          apiWrite = async (_path, _body, _method, options) => {
            if (++calls === 1) { signal = options.signal; return new Promise(r => { answer = r; }); }
            return ELVES;
          };
          await start(ctx); await frames(card, 8);
          assert(ctx.live.withdraw('Live card 1')); assert(signal.aborted);
          assert(!ctx.live.withdraw('Live card 1'));
          await frames(card, 12);
          assert.equal(calls, 1, 'Holding the withdrawn copy still must not count it again');
          await frames(mat, 6); await frames(card, 8);
          answer(GHALTA); await flush(); // A stale, uncertain reply cannot open a check.
          assert.equal(calls, 2);
          same(ctx.pending.map(c => [c.name, c.quantity]), [['Llanowar Elves', 1]]);
          same(ctx.unsure, []); assert(!ctx.reviewPhotos?.size);
          assert.equal(ctx.lastLiveSettled, 'Live card 2'); assert(ctx.live.active);
        """)

    def test_withdraw_during_drain_cancels_only_the_busy_retry(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let calls = 0, first;
          apiWrite = async (_path, _body, _method, options) => {
            if (++calls === 1) { first = options.signal; throw new ApiError(429, 'Scanner busy'); }
            return ELVES;
          };
          await start(ctx);
          for (let i = 0; i < 3; i++) { await frames(card, 8); await frames(mat, 6); }
          clickText(ctx.live.element, 'Stop camera'); assert(ctx.live.draining);
          assert(ctx.live.withdraw('Live card 1'));
          assert(first.aborted);
          await flush(); flushTimers(); await flush();
          assert.equal(calls, 3, 'Only the two remaining cards were read');
          same(ctx.pending.map(c => c.quantity), [2]); same(ctx.unsure, []);
          assert(!ctx.live.active);
        """)

    def test_encoder_reservations_shrink_to_actual_size_and_reads_keep_capture_order(self):
        self.run_js("""
          const encode = [], reads = [], reservations = [], interrupted = [];
          let finishFirst;
          colScanEncodeCanvas = () => new Promise(r => encode.push(r));
          const camera = colScanLive({
            isCurrent: () => true, canScan: () => true,
            canCapture: (n, size) => { reservations.push([n, size]); return true; },
            feedback: {unlock() {}, capture() {}},
            interrupted: labels => interrupted.push(...labels), captureError: () => assert.fail('unexpected failure'),
            submit: async (photo, _current, label, alternate) => {
              reads.push([photo, label, alternate]);
              if (reads.length === 1) await new Promise(r => { finishFirst = r; });
              return 'added';
            },
          });
          document.body.append(camera.element);
          await camera.start(); await frames(mat, 12);
          // Identical synthetic frames produce one JPEG per presentation. The next
          // burst reserves space for two encodes until the camera has chosen its frames.
          const max = Math.floor(COL_LIVE_QUEUE_BYTES / COL_SCAN_IMAGE_CHARS) - 1;
          for (let i = 0; i < max; i++) {
            await frames(card, 8); await frames(mat, 6);
            assert.equal(encode.length, i + 1);
          }
          await frames(card, 8);
          assert.equal(encode.length, max, 'Incomplete JPEGs must reserve their maximum size');
          // Finish encoding in reverse order. No later capture can overtake the first.
          for (let i = max - 1; i > 0; i--) encode[i]('photo' + i);
          await frames(card, 8);
          assert.equal(encode.length, max + 1, 'Small encodings free room for the waiting card');
          assert.equal(reads.length, 0);
          assert(reservations.some(([n, bytes]) => n === max && bytes === COL_SCAN_IMAGE_CHARS + 6 * (max - 1)));
          encode[max]('photo' + max);
          encode[0]('photo0'); await frames(card, 5);
          clickText(camera.element, 'Stop camera');
          assert.equal(hardware.track.stops, 1);
          assert.equal(reads.length, 1);
          finishFirst(); await frames(card, 5);
          same(reads, Array.from({length:max + 1}, (_, i) => ['photo' + i, 'Live card ' + (i+1), null]));
          assert(!camera.active);
          same(interrupted, []);
        """)

    def test_rejected_reader_and_unsettled_submit_leave_their_own_review_entries(self):
        self.run_js("""
          const reads = [], checks = [];
          colScanEncodeCanvas = async () => 'image';
          const camera = colScanLive({
            isCurrent: () => true, canScan: () => true, canCapture: () => true,
            feedback: {unlock() {}, capture() {}},
            interrupted: labels => checks.push(...labels), captureError: label => checks.push(label),
            submit: async (_photo, _current, label) => {
              reads.push(label);
              if (reads.length === 1) throw Error('reader failed');
              return reads.length === 2 ? 'failed' : 'added';
            },
          });
          document.body.append(camera.element);
          await camera.start(); await frames(mat, 12);
          for (let i = 0; i < 3; i++) {
            await frames(card, 8); await frames(mat, 6);
          }
          same(reads, ['Live card 1','Live card 2','Live card 3']);
          same(checks, ['Live card 1','Live card 2']);
          camera.stop();
        """)

    def test_focused_review_waits_for_active_read_and_parks_later_captures_in_order(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let requests = 0, finishActive;
          apiWrite = async () => {
            requests++;
            if (requests === 1) return GHALTA;
            if (requests === 2) return new Promise(resolve => { finishActive = resolve; });
            return ELVES;
          };
          await start(ctx);
          await frames(card, 10);
          assert.equal(ctx.cameraReview.entry.source, 'Live card 1');
          foot(ctx,'camera').click(); await frames(mat, 4);
          for (let copy = 1; copy < 5; copy++) {
            await frames(card, 10); await frames(mat, 4);
          }
          assert.equal(requests, 2);
          ctx.live.element.querySelector('.col-scan-live-review').click();
          await flush();
          assert(!ctx.workspace.hidden);
          finishActive(GHALTA); await flush();
          assert(!ctx.workspace.hidden && ctx.live.element.contains(ctx.cameraReview.panel));
          assert.equal(ctx.cameraReview.entry.source, 'Live card 1');
          assert.equal(requests, 2, 'Review is usable before the rest of the queue starts');
          foot(ctx, 'camera').click(); await flush();
          assert.equal(ctx.cameraReview.entry.source, 'Live card 2', 'The read that settled behind review also needs a prompt');
          assert.equal(requests, 2);
          foot(ctx, 'camera').click(); await frames(mat, 8);
          assert.equal(requests, 5, 'Back processes all remaining copies once');
          assert(ctx.live.active);
          assert.equal(ctx.pending[0].quantity, 3);
          same(ctx.unsure.map(entry => entry.source), ['Live card 1','Live card 2']);
          ctx.sheet.close();
        """)

    def test_each_required_queued_capture_prompts_before_the_next_read(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let release, reads = 0;
          api = async () => ({name:GHALTA.proposals[0].name,printings:GHALTA.proposals.map(p=>({...p,finishes:['nonfoil']}))});
          apiWrite = async () => {
            if (++reads === 1) return new Promise(resolve => { release = resolve; });
            return reads === 2 ? GHALTA : ELVES;
          };
          await start(ctx);
          for (let i = 0; i < 3; i++) { await frames(card, 10); await frames(mat, 6); }
          release(GHALTA); await flush();
          assert.equal(reads, 1);
          assert.equal(ctx.cameraReview.entry.source, 'Live card 1');
          foot(ctx,'camera').click(); await flush();
          assert.equal(reads, 2);
          assert.equal(ctx.cameraReview.entry.source, 'Live card 2');
          button(ctx.result,'Ghalta, Primal Hunger').click(); await flush();
          ctx.result.querySelector('.col-scan-printing-tile').click(); await flush();
          assert.equal(reads, 3);
          assert(!ctx.cameraReview && ctx.live.active);
          same(ctx.unsure.map(entry => entry.source), ['Live card 1']);
          same(ctx.pending.map(row => [row.name, row.quantity]), [['Ghalta, Primal Hunger',1],['Llanowar Elves',1]]);
          assert.equal(hardware.track.stops, 0);
        """)

    def test_keep_a_draining_batch_before_or_after_the_last_read(self):
        self.run_js("""
          for (const keepEarly of [true, false]) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = openScanSheet(draw());
            let calls = 0, release;
            apiWrite = async () => ++calls === 1 ? new Promise(r => { release = r; }) : ELVES;
            await start(ctx);
            for (let i = 0; i < 3; i++) { await frames(card, 10); await frames(mat, 4); }
            clickText(ctx.live.element, 'Stop camera');
            assert(ctx.live.draining);
            foot(ctx, 'cancel').click();
            assert(ctx.sheet.body.hidden && ctx.sheet.confirmingDiscard());
            assert.equal(ctx.sheet.heading.textContent, 'Discard this batch?');
            const keep = button(ctx.sheet.dialog, 'Keep scanning');
            if (keepEarly) keep.click();
            release(GHALTA); await flush();
            assert.equal(calls, 3); assert(!ctx.live.active);
            if (!keepEarly) {
              assert(ctx.sheet.body.hidden && ctx.sheet.confirmingDiscard());
              assert(document.activeElement === keep, 'Drain completion must leave the decision focused');
              keep.click();
            }
            assert(!ctx.sheet.body.hidden && !ctx.sheet.closed);
            same(ctx.unsure.map(e => e.source), ['Live card 1']);
            assert.equal(ctx.reviewPhotos.get(ctx.unsure[0]).photo, 'QUJD');
            assert.equal(ctx.pending[0].quantity, 2);
            ctx.sheet.close();
          }
        """)

    def test_discard_a_draining_batch_immediately_aborts_busy_retry_and_waiting_photos(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          let calls = 0, signal;
          apiWrite = async (_path, _body, _method, options) => {
            calls++; signal = options.signal; throw new ApiError(429, 'Scanner busy');
          };
          await start(ctx);
          for (let i = 0; i < 3; i++) { await frames(card, 10); await frames(mat, 4); }
          clickText(ctx.live.element, 'Stop camera');
          ctx.sheet.dialog.querySelector('.sheet-close').click();
          assert(ctx.sheet.confirmingDiscard() && !signal.aborted);
          clickText(ctx.sheet.dialog, 'Discard batch');
          assert(ctx.sheet.closed && signal.aborted && !ctx.live.active);
          flushTimers(); await flush();
          assert.equal(calls, 1);
          assert.equal(ctx.pending.length, 0); assert.equal(ctx.unsure.length, 0);
        """)

    def test_drain_question_does_not_extend_capture_beyond_its_visible_viewer_and_route(self):
        self.run_js("""
          const originalRoute = location.hash;
          for (const leave of ['tab', 'viewer', 'route']) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = openScanSheet(draw());
            let calls = 0, release;
            apiWrite = async () => { calls++; return new Promise(r => { release = r; }); };
            await start(ctx);
            for (let i = 0; i < 2; i++) { await frames(card, 10); await frames(mat, 4); }
            clickText(ctx.live.element, 'Stop camera'); foot(ctx, 'cancel').click();
            assert(ctx.sheet.body.hidden && ctx.sheet.confirmingDiscard());
            if (leave === 'tab') { document.hidden = true; document.fire('visibilitychange'); }
            else if (leave === 'route') location.hash = '#/audit';
            else state.profile = PROFILES[1];
            release(GHALTA); await frames(card, 8);
            assert.equal(calls, 1); assert(!ctx.live.active);
            assert.equal(ctx.reviewPhotos?.size || 0, 0);
            assert.equal(ctx.pending.length, 0);
            document.hidden = false; location.hash = originalRoute;
            ctx.sheet.close();
          }
        """)

    def test_settled_review_opens_without_flashing_finishing_current_card(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          const status = ctx.live.element.querySelector('.col-scan-live-status');
          const seen = [];
          const protoDesc = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(status), 'textContent');
          let ownText = status.textContent;
          Object.defineProperty(status, 'textContent', {
            configurable: true,
            get() { return protoDesc?.get ? protoDesc.get.call(this) : ownText; },
            set(value) {
              seen.push(String(value));
              if (protoDesc?.set) protoDesc.set.call(this, value);
              else ownText = String(value);
            },
          });
          let reads = 0, releaseInFlight;
          apiWrite = async () => {
            if (++reads === 1) return GHALTA;
            return new Promise(resolve => { releaseInFlight = resolve; });
          };
          await start(ctx);
          await frames(card, 6);
          assert.equal(ctx.cameraReview?.entry?.source, 'Live card 1');
          assert(!seen.some(t => t.includes('Finishing the current card before review')),
            'Settled card with nothing in flight must not flash Finishing the current card');
          assert(!status.textContent.includes('Finishing the current card before review'));

          // Opening batch review while a second read IS actually in flight still shows the wait message.
          foot(ctx, 'camera').click(); await frames(mat, 6);
          await frames(card, 6);
          assert(releaseInFlight, 'Second read must be in flight');
          ctx.live.element.querySelector('.col-scan-live-review').click();
          assert(status.textContent.includes('Finishing the current card before review'),
            'True in-flight read still informs the collector before opening review');
          releaseInFlight(ELVES); await flush();
          ctx.sheet.close();
        """)
