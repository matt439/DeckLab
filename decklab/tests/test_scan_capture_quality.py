"""Pixel-level camera quality measurements and the one-copy burst handoff."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui


@unittest.skipUnless(scan_ui.NODE, "Node.js is not installed")
class CaptureQualityTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + scenario)

    def test_panels_follow_an_offset_tilted_card_in_both_camera_orientations(self):
        self.run_js("""
          // Local (u,v) maps the printed card to an offset parallelogram within the still.
          const point = (u,v) => [.28+.55*u-.09*v, .13+.06*u+.65*v];
          const points = [point(0,0),point(1,0),point(1,1),point(0,1)];
          let mode = 'legible';
          function pixel(x,y) {
            const dx=x/320-.28, dy=y/447-.13, det=.55*.65+.09*.06;
            const u=(.65*dx+.09*dy)/det, v=(-.06*dx+.55*dy)/det;
            const paper = u>0 && u<1 && v>0 && v<1;
            const ink = Math.floor(x/2)%4===0 && Math.floor(y/4)%3!==0;
            if (!paper) return mode==='legible' ? 114 : ink ? 230 : 15;
            if (mode==='dark') return ink ? 18 : 23;
            if (mode==='glare') return 255;
            const line = (u>.08 && u<.72 && v>.045 && v<.12) || (u>.05 && u<.53 && v>.92 && v<.975);
            if (mode==='washed footer') return v>.80 ? 255 : line && ink ? 30 : 155;
            if (mode==='blurred title') return v>.90 && line && ink ? 30 : 155;
            if (mode==='blurred footer') {
              // Sharp title, sharp frame border at y=0.90, and sharp artist text at x>0.42,
              // but a completely soft bottom-left collector box [.045,.39,.926,.973].
              if (u>.08 && u<.72 && v>.045 && v<.12) return ink ? 30 : 155;
              if (v>.89 && v<.915) return ink ? 30 : 155;
              if (u>.45 && u<.66 && v>.92 && v<.98) return ink ? 30 : 155;
              return 155;
            }
            if (mode==='white border') return v>.9 ? 255 : line && ink ? 30 : 155;
            if (mode==='dark print') return line && ink ? 195 : 17;
            return line && ink && mode==='legible' ? 30 : 155;
          }
          const canvas = {getContext:()=>({setTransform(){},resetTransform(){},drawImage(){},
            getImageData(x,y,w,h) {
              const data=new Uint8ClampedArray(4*w*h);
              for (let i=0; i<w*h; i++) data.fill(pixel(x+i%w,y+Math.floor(i/w)),4*i,4*i+3);
              return {data};
            }})};
          for (const sideways of [true,false]) {
            const video = {videoWidth:sideways?640:400,videoHeight:sideways?400:640};
            const crop = {sideways,x:24,y:32,width:sideways?447:320,height:sideways?320:447};
            const quad = points.map(([u,v])=>[(crop.x+(sideways?v:u)*crop.width)/video.videoWidth,
              (crop.y+(sideways?1-u:v)*crop.height)/video.videoHeight]);
            const measure = (kind, nameOnly = false) => {
              mode=kind;
              return colLiveTextQuality(canvas,video,crop,mat,quad,nameOnly);
            };
            const focused=measure('legible');
            assert(focused.title>10 && focused.footer>10);
            assert.equal(focused.issue,'');
            assert.equal(measure('white border').issue,'');
            assert.equal(measure('dark print').issue,'');
            assert.equal(measure('washed footer').issue,'glare');
            assert.equal(measure('washed footer',true).issue,'','Only the name bar matters for a deck count');
            assert.equal(measure('blurred title',true).issue,'blur','A crisp footer cannot make the title legible');
            const softFooter = measure('blurred footer', false);
            assert(softFooter.title > 10 && softFooter.footer < 3,
              'Border and artist text outside the printing box must not inflate footer sharpness: ' + softFooter.footer);
            assert.equal(softFooter.issue, 'blur', 'Soft printing box holds edition capture to align with Focus set code');
            assert.equal(measure('blurred footer', true).issue, '', 'Deck name-only mode ignores soft collector text');
            const clippedQuad = [[.008, .20], [.80, .20], [.80, .82], [.06, .82]];
            mode = 'legible';
            assert.equal(colLiveTextQuality(canvas, video, crop, mat, clippedQuad, false).issue, 'clipped',
              'Card edge within 1.5% of sensor boundary holds capture before cropping out title/set text');
            for (const issue of ['glare','dark','blur']) {
              const bad=measure(issue);
              assert.equal(bad.issue, issue);
              assert(focused.score>bad.score, 'sharp mat detail outside the printed card must not win');
            }
          }
        """)

    def test_marks_point_back_to_the_clipped_text_in_both_video_orientations(self):
        self.run_js("""
          const marked = {
            title: [.11, .29, .03, .132], collector: [.07, .24, .905, .98],
            symbol: [.84, .94, .54, .635], art: [.12, .65, .22, .50]
          };
          const corners = [[.08,.05],[.94,.08],[.90,.97],[.04,.94]];
          const point = (u,v) => [.08 + .86*u - .04*v, .05 + .03*u + .89*v];
          let lights = [], white = false;
          const canvas = {getContext: () => ({setTransform(){},resetTransform(){},drawImage(){},
            getImageData(x,y,w,h) {
              const data = new Uint8ClampedArray(w*h*4), det = .86*.89+.04*.03;
              for (let i=0; i<w*h; i++) {
                const dx=(x+i%w)/canvas.width-.08, dy=(y+Math.floor(i/w))/canvas.height-.05;
                const u=(.89*dx+.04*dy)/det, v=(-.03*dx+.86*dy)/det;
                const glow=lights.some(field => {
                  const [l,r,t,b] = marked[field]; return u>=l && u<=r && v>=t && v<=b;
                });
                const stroke = Math.floor(100*u)%3===0 && Math.floor(140*v)%4!==0;
                const gray = glow ? 253 : stroke ? 65 : white ? 249 : 140;
                data.fill(gray, 4*i, 4*i+3);
              }
              return {data};
            }})};
          for (const sideways of [false,true]) {
            const video = {videoWidth:sideways?710:500,videoHeight:sideways?500:710};
            const crop = {sideways,x:23,y:17,width:sideways?640:455,height:sideways?455:640};
            const source = ([u,v])=>[(crop.x+(sideways?v:u)*crop.width)/video.videoWidth,
              (crop.y+(sideways?1-u:v)*crop.height)/video.videoHeight];
            const quad = corners.map(source);
            const measure = () => colLiveTextQuality(canvas,video,crop,[],quad);
            for (const target of [['collector'],['title'],['symbol'],['title','collector'],['art'],[]]) {
              lights = target;
              const fields = target.filter(f => f !== 'art');
              const result=measure();
              same(result.glareRegions.map(r=>r.field).sort(), [...fields].sort());
              assert.equal(result.issue, '', 'A small localized reflection is separate from whole-field glare');
              for (const {field,corners:box} of result.glareRegions) {
                const [l,r,t,b] = marked[field], expected=source(point((l+r)/2,(t+b)/2));
                const center = box.reduce(([x,y],[u,v]) => [x+u/4,y+v/4], [0,0]);
                assert(Math.hypot(center[0]-expected[0],center[1]-expected[1])<.035, field);
              }
            }
            white = true;
            same(measure().glareRegions, [], 'Readable dark type on bright stock');
            white = false; lights = ['title'];
            same(colLiveTextQuality(canvas,video,crop,[],null).glareRegions, [],
              'A reflection on the table has no known card field');
          }
        """)

    def test_cleared_field_beats_higher_edge_energy_and_duplicate_reports_current_quality(self):
        self.run_js("""
          const session = {still:document.createElement('canvas'),detector:{samples:1}};
          const video = {videoWidth:640,videoHeight:900}, guide=colScanLiveCrop(640,900);
          colLiveKeepStill = () => {};
          let measured;
          colLiveTextQuality = () => measured;
          function tryFrame(hash,score,glareRegions) {
            measured={hash,score,title:10,footer:10,glareRegions}; session.detector.samples++;
            return colLiveConsiderFrame(session,video,guide,mat,null);
          }
          const glare = [{field:'symbol',corners:[]}];
          const first = tryFrame(7,25,glare);
          const clear = tryFrame(7,12,[]);
          assert.equal(session.best,clear,'A cleared symbol takes priority even when lettering hashes match');
          const repeat = tryFrame(7,23,glare);
          assert.equal(session.best,clear); assert.equal(repeat,measured); assert.notEqual(repeat,first);
        """)

    def test_alternate_keeps_a_clear_footer_when_the_best_frames_share_title_detail(self):
        self.run_js("""
          const session = {still:document.createElement('canvas'),detector:{samples:0}};
          const video = {videoWidth:640,videoHeight:900};
          const guide=colScanLiveCrop(640,900);
          let next;
          colLiveTextQuality = () => next;
          colLiveKeepStill = canvas => { canvas.exposure=next.hash; };
          function retain(hash,title,footer) {
            next={hash,title,footer,score:title+footer+Math.min(title,footer)};
            session.detector.samples++;
            colLiveConsiderFrame(session,video,guide,mat,null);
          }
          retain('first',28,2); retain('footer',1,22); retain('better',30,3); retain('similar',29,3);
          same([session.still.exposure,session.alternateStill.exposure],['better','footer']);
          same([session.best.hash,session.second.hash],['better','footer']);
          session.detector.samples=0;
          retain('new copy',6,4);
          assert.equal(session.second,null);
        """)

    def test_deck_prefers_the_clear_name_and_keeps_complementary_edition_details(self):
        self.run_js("""
          const session = {still:document.createElement('canvas'),detector:{samples:0},nameOnly:true};
          const video = {videoWidth:640,videoHeight:900}, guide=colScanLiveCrop(640,900);
          let measured;
          colLiveTextQuality = () => measured;
          colLiveKeepStill = canvas => { canvas.exposure=measured.hash; };
          function retain(hash,title,footer,fields) {
            measured={hash,title,footer,score:title+footer+Math.min(title,footer),glareRegions:fields.map(field=>({field}))};
            session.detector.samples++;
            colLiveConsiderFrame(session,video,guide,mat,null);
          }
          retain('clear footer',9,26,[]);
          retain('sharp name',18,2,['collector']);
          retain('glare on name',29,34,['title']);
          same([session.still.exposure,session.alternateStill.exposure],['sharp name','clear footer']);
        """)

    def test_live_shutter_and_count_use_the_fields_required_by_the_scan_target(self):
        self.run_js("""
          const target = {space:'home',title:'Audit this stack',current:()=>true,finish(){}};
          as('matt', MAY.admin);
          for (const mode of ['deck','section','intake']) {
            navigator.mediaDevices.getUserMedia = async () => trackFixture().stream;
            const ctx = mode === 'intake' ? openScanSheet(draw()) : openAuditScan({...target,mode});
            const name = GHALTA.proposals[0].name, requests = [];
            apiWrite = async (path, body) => {
              requests.push(body);
              return {...GHALTA,read:{name,name_exact:true,sets:[],numbers:[]}};
            };
            let blocked = ['collector','symbol'], hash = 0;
            colLiveTextQuality = () => ({hash:++hash,title:14,footer:5,score:24,issue:'',
              glareRegions:blocked.map(field=>({field,corners:[[0,0],[1,0],[1,1],[0,1]]}))});
            await start(ctx); await frames(card,4);
            const status = ctx.live.element.querySelector('.col-scan-live-status');
            if (mode === 'deck') {
              assert.equal(requests.length,1,'A clear name is enough to release the shutter');
              assert.equal(ctx.pending[0].name,name); assert.equal(ctx.pending[0].quantity,1);
              assert(!status.textContent.includes('Tilt'));
              await frames(card,15);
              assert.equal(requests.length,1,'The same held card is still one copy');
              await frames(mat,6); blocked=['title']; await frames(card,4);
              assert.equal(requests.length,1); assert.match(status.textContent,/Glare over the card name/);
              blocked=['symbol']; await frames(card,2);
              assert.equal(ctx.pending[0].quantity,2,'The next identical name follows a real removal');
            } else {
              assert.equal(requests.length,0,'A clear name alone cannot release the edition shutter');
              assert.match(status.textContent,/collector text/);
              blocked=[]; await frames(card,2);
              assert.equal(requests.length,1); assert.equal(ctx.pending.length,0);
              assert.equal(ctx.unsure.length,1,'The reader still requires the missing printing');
            }
            ctx.live.stop(); ctx.sheet.close();
          }
        """)

    def test_symbol_revealed_between_frames_is_kept_while_the_title_still_has_glare(self):
        self.run_js("""
          const session = {still:document.createElement('canvas'),detector:{samples:0}};
          const video = {videoWidth:640,videoHeight:900}, guide=colScanLiveCrop(640,900);
          let measured;
          colLiveTextQuality = () => measured;
          colLiveKeepStill = canvas => { canvas.exposure = measured; };
          function retain(hash,score,...fields) {
            measured = {hash,score,title:10,footer:10,glareRegions:fields.map(field => ({field}))};
            session.detector.samples++;
            colLiveConsiderFrame(session,video,guide,mat,null);
            return measured;
          }
          retain(7,30,'title','symbol');
          // The title and footer hashes stayed the same while the symbol cleared.
          const symbolClear = retain(7,20,'title');
          assert.equal(session.still.exposure,symbolClear);
          // A third exposure shows the title, and a fourth adds no new readable field.
          const titleClear = retain(8,24,'symbol');
          retain(9,26,'symbol');
          assert.equal(session.alternateStill.exposure,symbolClear,
            'The second upload must keep the one readable symbol');
          assert.notEqual(session.still.exposure,titleClear);
        """)

    def test_manual_shutter_uses_the_edge_seen_at_the_instant_of_capture(self):
        self.run_js("""
          const ctx=openScanSheet(draw());
          apiWrite=async()=>ELVES;
          await start(ctx); manualShutter(ctx.live.element);
          const guide=colScanLiveCrop(1280,720), saved=[];
          const keep=colLiveKeepStill;
          colLiveKeepStill=(canvas,video,crop)=>{saved.push(crop);keep(canvas,video,crop);};
          const quad=[[.13,.85],[.13,.15],[.73,.15],[.73,.85]];
          colOutlineFrame=()=>quad;
          clickText(ctx.live.element,'Capture card'); await flush();
          same(saved,[colOutlineStillCrop(videos[0],guide,quad)]);
          assert(saved[0].x<guide.x, 'The title outside the guide stays in the submitted manual frame');
          assert.equal(ctx.pending[0].quantity,1);
          ctx.sheet.close();
        """)

    def test_a_perspective_widened_card_fits_when_the_guide_hits_the_sensor_height(self):
        self.run_js("""
          const video = {videoWidth:1280, videoHeight:720};
          const guide = colScanLiveCrop(1280,720,false);
          // A card tipped toward the phone still has four measured edges inside the sensor.
          const edges = [[370,44],[910,44],[910,676],[370,676]];
          const quad = edges.map(([x,y]) => [x/1280,y/720]);
          const crop = colOutlineStillCrop(video,guide,quad);
          for (const [x,y] of edges)
            assert(x>=crop.x && x<crop.x+crop.width && y>=crop.y && y<crop.y+crop.height,
              'The upload must include every measured edge');
          assert(crop.x >= 0 && crop.x+crop.width <= 1280 && crop.y >= 0 && crop.y+crop.height <= 720);
        """)

    def test_capture_scores_the_card_found_after_the_preview_rim_fails_verification(self):
        self.run_js("""
          const ctx=openScanSheet(draw());
          apiWrite=async()=>ELVES;
          await start(ctx);
          const guide=colScanLiveCrop(1280,720), measurements=[];
          const wrong=[[12,17],[29,17],[29,40],[12,40]];
          assert(!colOutlineHasBorder(card,COL_LIVE_WIDTH,COL_LIVE_HEIGHT,wrong));
          function videoQuad(corners) {
            return corners.map(([x,y])=>[(guide.x+y*guide.width/COL_LIVE_HEIGHT)/1280,
              (guide.y+(1-x/COL_LIVE_WIDTH)*guide.height)/720]);
          }
          colOutlineFrame=()=>videoQuad(wrong);
          const measure=colLiveTextQuality;
          colLiveTextQuality=(...args)=>{measurements.push(args[4]);return measure(...args);};
          await frames(card,8);
          assert.equal(ctx.pending[0].quantity,1);
          const accepted=colLiveCardCorners(card,wrong,true);
          assert(accepted && accepted!==wrong);
          for(const quad of measurements) same(quad,videoQuad(accepted));
          ctx.sheet.close();
        """)

    def test_a_persistent_capture_hint_exposes_the_shutter_without_opening_settings(self):
        self.run_js("""
          const ctx=openScanSheet(draw());
          apiWrite=async()=>ELVES;
          await start(ctx);
          await frames(mat,30);
          const shutter=button(ctx.live.element,'Capture card');
          assert(shutter.hidden, 'An empty guide needs no recovery shutter');
          const advance=ColScanLiveDetector.prototype.advance;
          ColScanLiveDetector.prototype.advance=()=>'steady';
          await frames(card,8);
          assert(shutter.hidden, 'Give automatic capture time to settle');
          await frames(card,20);
          assert(!shutter.hidden && !shutter.disabled);
          ColScanLiveDetector.prototype.advance=advance;
          shutter.click(); await flush(); await frames(card,12);
          assert.equal(ctx.pending[0].quantity,1);
          await frames(mat,10);
          assert(shutter.hidden, 'Removal restores the normal automatic controls');
          ctx.sheet.close();
        """)

    def test_unreadable_burst_waits_for_focus_then_counts_once_and_persistent_blur_has_a_limit(self):
        self.run_js("""
          const ctx=openScanSheet(draw());
          const calls=[];
          apiWrite=async(path,body)=>{calls.push(body); return ELVES;};
          const measure=colLiveTextQuality;
          let blurred=true;
          colLiveTextQuality=(...args)=>blurred ? {hash:1,score:0,title:0,footer:0,issue:'blur'} : measure(...args);
          await start(ctx);
          await frames(card,7); assert.equal(calls.length,0);
          blurred=false; await frames(card,1); assert.equal(calls.length,1);
          await frames(card,16); assert.equal(calls.length,1);
          await frames(mat,4); blurred=true;
          await frames(card,7); assert.equal(calls.length,1);
          await frames(card,15); assert.equal(calls.length,2);
          await frames(card,15); assert.equal(calls.length,2);
          ctx.sheet.close();
        """)

    def test_defocused_frame_holds_blur_and_af_ramp_waits_for_focus_plateau(self):
        self.run_js("""
          // A defocused frame with blurred border edges (title ~4, footer ~7, score ~15)
          // must still flag blur instead of clearing the old < 3 floor (80ef C06 regression).
          const video = {videoWidth: 400, videoHeight: 640};
          const crop = {sideways: false, x: 0, y: 0, width: 400, height: 640};
          const quad = [[.15, .10], [.85, .10], [.85, .90], [.15, .90]];
          function makeCanvas(pixel) {
            return {getContext: () => ({setTransform(){}, resetTransform(){}, drawImage(){},
              getImageData(x, y, w, h) {
                const data = new Uint8ClampedArray(4 * w * h);
                for (let i = 0; i < w * h; i++) data.fill(pixel(x + i % w, y + Math.floor(i / w)), 4 * i, 4 * i + 3);
                return {data};
              }})};
          }
          // Soft gentle wave: edge detail ~4-5 (would have passed < 3, must fail < 8 / score < 26).
          const soft = colLiveTextQuality(makeCanvas((x, y) => Math.round(130 + 9 * Math.sin(x * .6) * Math.sin(y * .6))),
            video, crop, mat, quad, false);
          assert(soft.title > 3 && soft.title < COL_LIVE_BLUR_MIN, 'Expected soft title detail in (3, 8): ' + soft.title);
          assert.equal(soft.issue, 'blur');

          // Sticky blur + AF-ramp hold via colLiveObserveSteadyFrame.
          const session = {still: document.createElement('canvas'), detector: {samples: 1}, nameOnly: false};
          colLiveKeepStill = () => {};
          let next;
          colLiveTextQuality = () => next;
          next = {hash: 1, title: 9, footer: 9, score: 27, issue: '', glareRegions: []};
          colLiveObserveSteadyFrame(session, video, crop, card, quad);
          assert.equal(session.textIssue, '');
          session.detector.samples = 2;
          next = {hash: 2, title: 4, footer: 5, score: 13, issue: 'blur', glareRegions: []};
          colLiveObserveSteadyFrame(session, video, crop, card, quad);
          assert.equal(session.textIssue, 'blur', 'Borderline best frame must not mask ongoing blur');
          // AF jump >= 1.22x holds for a plateau without triggering a movement hint.
          session.detector.samples = 1;
          next = {hash: 3, title: 11, footer: 11, score: 33, issue: '', glareRegions: []};
          colLiveObserveSteadyFrame(session, video, crop, card, quad);
          assert.equal(session.textIssue, '');
          session.detector.samples = 2;
          next = {hash: 4, title: 16, footer: 16, score: 48, issue: '', glareRegions: []};
          colLiveObserveSteadyFrame(session, video, crop, card, quad);
          assert.equal(session.textIssue, 'focus', 'Active AF sharpening (+45%) holds one frame');
          assert.equal(colScanFrameHint(session, 'steady', card, null), null);
          session.detector.samples = 3;
          next = {hash: 5, title: 17, footer: 17, score: 51, issue: '', glareRegions: []};
          colLiveObserveSteadyFrame(session, video, crop, card, quad);
          assert.equal(session.textIssue, '', 'Focus plateau releases capture');
        """)

    def test_title_strip_excludes_outer_frame_and_crisp_frame_replaces_weak_second(self):
        self.run_js("""
          const video = {videoWidth: 400, videoHeight: 640};
          const crop = {sideways: false, x: 0, y: 0, width: 400, height: 640};
          const quad = [[.15, .10], [.85, .10], [.85, .90], [.15, .90]];
          function measure(pixel) {
            const canvas = {getContext: () => ({setTransform(){}, resetTransform(){}, drawImage(){},
              getImageData(x, y, w, h) {
                const data = new Uint8ClampedArray(4 * w * h);
                for (let i = 0; i < w * h; i++) data.fill(pixel(x + i % w, y + Math.floor(i / w)), 4 * i, 4 * i + 3);
                return {data};
              }})};
            return colLiveTextQuality(canvas, video, crop, mat, quad, false);
          }
          // Sharp frame border above (.028-.042) and below (.108-.137) the title text strip,
          // sharp mana symbols at u>=.77, and sharp collector box, but soft inner title [.060,.75,.049,.101].
          const softInnerTitle = measure((x, y) => {
            const u = (x / 400 - .15) / .70, v = (y / 640 - .10) / .80;
            const ink = Math.floor(x / 2) % 2 === 0 && Math.floor(y / 2) % 2 === 0;
            if ((v >= .025 && v <= .042) || (v >= .108 && v <= .14)) return ink ? 30 : 195;
            if (u >= .77 && v >= .042 && v <= .108) return ink ? 30 : 195;
            if (v >= .92 && v <= .98) return ink ? 30 : 195;
            return 155;
          });
          assert(softInnerTitle.title < 2 && softInnerTitle.footer > 10,
            'Outer frame strokes must not inflate inner title detail: ' + softInnerTitle.title);
          assert.equal(softInnerTitle.issue, 'blur');

          // Score uses direct title + footer + min(title, footer) without directional anisotropy distortion.
          const crisp = measure((x, y) => (Math.floor(y / 2) % 2) ? 45 : 195);
          assert(Math.abs(crisp.score - (crisp.title + crisp.footer + Math.min(crisp.title, crisp.footer))) < 1e-6);

          // A 1.00-1.03x crisp frame must still replace a weak/blurry second frame instead of being dropped.
          let measured;
          colLiveTextQuality = () => measured;
          colLiveKeepStill = canvas => { canvas.exposure = measured.hash; };
          const s = {still: document.createElement('canvas'), detector: {samples: 0}};
          const feed = q => { measured = q; s.detector.samples++; colLiveConsiderFrame(s, video, crop, card, null); };
          feed({hash: 1, title: 4, footer: 4, score: 12, issue: 'blur', glareRegions: []});
          feed({hash: 2, title: 18, footer: 18, score: 54, issue: '', glareRegions: []});
          assert.equal(s.best.hash, 2);
          assert.equal(s.second.hash, 1);
          feed({hash: 3, title: 18.2, footer: 18.2, score: 54.6, issue: '', glareRegions: []});
          assert.equal(s.best.hash, 2);
          assert.equal(s.second.hash, 3, 'Crisp 1.01x frame must replace blurry alternate');
          assert.equal(s.alternateStill.exposure, 3);
        """)

    def test_live_payload_cap_and_blur_copy_skip(self):
        self.run_js("""
          // Live still caps long side to COL_LIVE_SIDE (1800) and encodes at COL_LIVE_QUALITY (0.80).
          const video = {videoWidth: 2160, videoHeight: 3840};
          const crop = colScanLiveCrop(2160, 3840, false);
          const still = document.createElement('canvas');
          colLiveKeepStill(still, video, crop, COL_LIVE_SIDE);
          assert.equal(Math.max(still.width, still.height), COL_LIVE_SIDE);
          const qualities = [];
          const realToBlob = still.toBlob;
          still.toBlob = (cb, type, q) => { qualities.push([type, q]); realToBlob(cb, type, q); };
          const session = {still, best: {score: 50}, second: null};
          const {best} = encodePresentation(session, true, COL_LIVE_QUALITY);
          await best;
          same(qualities, [['image/jpeg', COL_LIVE_QUALITY]]);

          // colLiveConsiderFrame skips redundant high-res canvas copies during blur and <3% jitter.
          let copies = 0, measured;
          colLiveKeepStill = () => { copies++; };
          colLiveTextQuality = () => measured;
          const s = {still: document.createElement('canvas'), detector: {samples: 0}};
          const feed = q => { measured = q; s.detector.samples++; colLiveConsiderFrame(s, video, crop, card, null); };
          feed({hash: 1, title: 4, footer: 4, score: 12, issue: 'blur', glareRegions: []});
          assert.equal(copies, 1);
          feed({hash: 2, title: 4.1, footer: 4.1, score: 12.3, issue: 'blur', glareRegions: []});
          assert.equal(copies, 1, 'Repeated blur with <5% change skips redundant copy');
          feed({hash: 3, title: 18, footer: 18, score: 54, issue: '', glareRegions: []});
          feed({hash: 4, title: 17, footer: 17, score: 51, issue: '', glareRegions: []});
          assert.equal(copies, 3);
          feed({hash: 5, title: 18.1, footer: 18.1, score: 54.5, issue: '', glareRegions: []});
          assert.equal(copies, 3, 'Sub-3% score jitter with both slots filled skips redundant copy');
          feed({hash: 6, title: 4, footer: 4, score: 12, issue: 'blur', glareRegions: []});
          assert.equal(copies, 3, 'Blur frame cannot overwrite clear primary or alternate');
        """)
