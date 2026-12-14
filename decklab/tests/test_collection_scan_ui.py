"""The Collection page's "Scan cards…" (E7-S32, collection-scan.js), over the real scripts with fixture answers.

The photo's shrinking (a canvas, in the browser) is stood in for; POST /api/collection/scan's answers are
fixtures, and Review hands the pending list to the Import cards sheet's preview as a collection-columns CSV.
"""
import json
import subprocess
import unittest

from decklab.tests.test_accounts_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

FIXTURE = SETUP + """
  let scanSessionSeed = 0;
  globalThis.crypto = {getRandomValues: values => values.fill(++scanSessionSeed)};
  const rows = [{name: 'Llanowar Elves', set: 'fdn', collector_number: '227', finish: 'nonfoil', quantity: '4',
    condition: 'NM', language: 'en', notes: ''}];
  const draw = (data = {}) => { clear(main); as('matt', MAY.admin);
    return drawCollectionRows({space: 'home', sha256: 's1', rows, editable: true, ...data}, 'home'); };
  const proposal = (name, set, number, how, extra = {}) => ({name, set, collector_number: number, set_name: set.toUpperCase(),
    finish: 'nonfoil', language: 'en', how, img_small: null, owned: 0, ...extra});
  const ELVES = {ok: true, space: 'home', unread: false, message: 'Read Llanowar Elves, FDN 227.',
    proposals: [proposal('Llanowar Elves', 'fdn', '227', 'name and number', {owned: 4}),
                proposal('Llanowar Elves', 'm19', '314', 'name')]};
  const GHALTA = {ok: true, space: 'home', unread: false, message: 'Read Ghalta, Primal Hunger, but not its set code: choose the printing.',
    proposals: [proposal('Ghalta, Primal Hunger', 'rix', '130', 'name'), proposal('Ghalta, Primal Hunger', 'cmm', '289', 'name')]};
  const shrinkCameraPhoto = colScanShrink;
  colScanShrink = async () => 'QUJD';
  const foot = (ctx, action) => ctx.sheet.foot.querySelector(`[data-action="${action}"]`);
  const pick = (ctx, label) => ctx.list.querySelector(`[aria-label="${label}"]`);
  const options = (select) => [...select.querySelectorAll('option')].map((o) => o.textContent);
  const shoot = async (ctx) => { ctx.input.files = [{name: 'photo.jpg'}]; ctx.input.fire('change'); await flush(); };
  const showBatch = (ctx) => {
    if (ctx.batchPanel.hidden) button(ctx.sheet.body, 'Batch tools').click();
    assert.equal(ctx.batchToggle.getAttribute('aria-expanded'), 'true');
  };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class CollectionScanUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_photo_capture_and_read_have_separate_cues_and_can_be_muted(self):
        self.run_js("""
          const tones = [];
          window.AudioContext = class {
            state = 'running'; currentTime = 0;
            createOscillator() { return {frequency:{},connect(){},disconnect(){},
              start(){tones.push(this.frequency.value);}, stop(){this.onended();}}; }
            createGain() {return {gain:{setValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){},disconnect(){}};}
            close() { return Promise.resolve(); }
          };
          const ctx = openScanSheet(draw());
          let answer;
          apiWrite = () => new Promise(resolve => { answer=resolve; });
          await shoot(ctx);
          assert(ctx.feedback.element.textContent.includes('Photo 1 captured'));
          same(tones, [640]);
          answer(ELVES); await flush();
          assert(ctx.feedback.element.textContent.includes('Staged to add · Photo 1 · Llanowar Elves (FDN 227)'));
          same(tones, [640,660,990]);
          const sound = ctx.feedback.element.querySelector('input');
          sound.checked=false; sound.fire('change');
          apiWrite=async()=>GHALTA;
          await shoot(ctx);
          assert(ctx.feedback.element.textContent.includes('Check this card · Photo 2'));
          same(tones, [640,660,990]);
          assert(button(ctx.feedback.element, 'Test sound').disabled);
          sound.checked=true; sound.fire('change');
          button(ctx.feedback.element, 'Test sound').click(); await flush();
          same(tones, [640,660,990,660,990]);
          ctx.feedback.capture('Live card 4');
          const capture = ctx.feedback.indicators.querySelector('.col-scan-captured');
          ctx.feedback.result('partial', 'Live card 3 · Unread set code.', 'Live card 3');
          assert.equal(capture.dataset.settled, undefined, 'An older result cannot hide a newer capture.');
          ctx.feedback.result('added', 'Live card 4 · Llanowar Elves', 'Live card 4');
          assert.equal(capture.dataset.settled, 'true');
        """)

    def test_detection_pulses_only_on_supported_visible_scanners_with_vibration_enabled(self):
        self.run_js("""
          const unsupported = colScanFeedback(false);
          assert(!unsupported.element.textContent.includes('Vibrate on detection'));
          unsupported.detected();
          const pulses = [];
          navigator.vibrate = duration => { pulses.push(duration); return true; };
          const feedback = colScanFeedback(false);
          const checkbox = feedback.cueControls.querySelector('input');
          assert(feedback.cueControls.textContent.includes('Vibrate on detection') && checkbox.checked);
          feedback.detected();
          feedback.capture('Live card 1');
          feedback.result('added', 'Sol Ring', 'Live card 1');
          feedback.ready();
          same(pulses, [25]);
          checkbox.checked = false; feedback.detected();
          checkbox.checked = true; document.hidden = true; feedback.detected();
          same(pulses, [25]);
          document.hidden = false; feedback.detected();
          same(pulses, [25,25]);
          navigator.vibrate = () => { throw Error('Vibration blocked'); };
          feedback.detected();
          feedback.capture('Live card 3');
          assert(feedback.element.textContent.includes('Live card 3 captured'));
        """)

    def test_hand_count_picks_only_unlisted_paper_finishes_and_preserves_edits(self):
        self.run_js("""
          draw();
          let current = true;
          const results = [];
          const settings = {
            space: 'home', rows, excludedNames: ['Forest'],
            current: () => current, finish: selected => results.push(selected)
          };
          const printings = [{set:'fdn', collector_number:'227', finishes:['nonfoil','foil']},
            {set:'m19', collector_number:'314', finishes:['nonfoil']}];
          api = async path => ({name:path.endsWith('Forest') ? 'Forest' : 'Llanowar Elves', printings});
          apiWrite = () => { throw Error('The lookup must stay local'); };
          const lookUp = async (ctx, name) => { ctx.name.value = name; await findScanName(ctx); };
          const ctx = openStorageAuditUnlisted(settings);
          assert(!ctx.live && !ctx.sheet.body.querySelector('input[type="file"]'));
          assert.equal(foot(ctx, 'finish').textContent, 'Use these printings');
          await lookUp(ctx, 'Forest');
          assert(ctx.message.textContent.includes('outside this audit'));
          assert.equal(ctx.result.querySelector('button'), null);
          await lookUp(ctx, 'Llanowar Elves');
          ctx.result.querySelector('button').click();
          const pickFinish = pick(ctx, 'Finish of Llanowar Elves');
          same(options(pickFinish), ['Foil']);
          const count = pick(ctx, 'Copies of Llanowar Elves');
          count.value = '2'; count.fire('change');
          foot(ctx, 'finish').click();
          assert(ctx.sheet.closed);
          const exact = rows => rows.map(({name,set,collector_number,finish,quantity}) =>
            [name,set,collector_number,finish,quantity]);
          same(exact(results[0]), [['Llanowar Elves','fdn','227','foil',2]]);
          const again = openStorageAuditUnlisted({...settings, initial: results[0]});
          await lookUp(again, 'Llanowar Elves');
          again.result.querySelector('button').click();
          same(exact(again.pending), [['Llanowar Elves','fdn','227','foil',3]]);
          again.list.querySelector('.col-scan-more-actions').open = true;
          button(again.sheet.body, 'Remove all 3 copies').click();
          foot(again, 'finish').click();
          same(results[1], []);
          const stale = openStorageAuditUnlisted(settings);
          current = false;
          foot(stale, 'finish').click();
          assert(!stale.sheet.closed);
          assert.equal(results.length, 2);
        """)

    def test_dismissal_protects_copies_and_unresolved_photos_until_discarded(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          drawScanResult(ctx, ELVES);
          drawScanResult(ctx, GHALTA);
          const details = '1 card and 1 unresolved photo';
          ctx.sheet.dialog.querySelector('.sheet-close').click();
          assert(ctx.sheet.dialog.textContent.includes(details));
          assert.equal(document.activeElement.textContent, 'Keep scanning');
          button(ctx.sheet.dialog, 'Keep scanning').click();
          assert.equal(ctx.pending.length, 1); assert.equal(ctx.unsure.length, 1);
          const cancel = ctx.sheet.dialog.fire('cancel');
          assert(cancel.defaultPrevented);
          button(ctx.sheet.dialog, 'Discard batch').click();
          assert(ctx.sheet.closed);
          const empty = openScanSheet(draw());
          foot(empty, 'cancel').click();
          assert(empty.sheet.closed);
        """)

    def test_large_batch_pages_editors_and_reviews_every_copy(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          for (let i = 1; i <= 50; i++) {
            addScanCard(ctx, proposal('Card ' + i, 'fdn', String(i), 'name and number'));
          }
          const pages = () => pick(ctx, 'Pending printings to show');
          const changePage = (page) => { const p = pages(); p.value = String(page); p.fire('change'); };
          assert.equal(pages().value, '2');
          assert.equal(ctx.list.querySelectorAll('.col-scan-line').length, 2);
          const oldRemove = pick(ctx, 'Remove one copy of Card 50 from this batch');
          changePage(0);
          assert.equal(document.activeElement, pages());
          oldRemove.click();  // A control from the previous page cannot edit its copy.
          assert.equal(ctx.pending.length, 50);
          assert.equal(ctx.list.querySelectorAll('.col-scan-line').length, 24);
          const qty = pick(ctx, 'Copies of Card 1');
          qty.value = '3'; qty.fire('change');
          addScanCard(ctx, proposal('Card 50', 'fdn', '50', 'name and number'));
          assert.equal(pages().value, '0');
          changePage(2);
          assert.equal(pick(ctx, 'Copies of Card 50').value, '2');
          assert.equal(foot(ctx, 'review').textContent, 'Review 53 cards');
          const all = colScanCsv(ctx.pending).trimEnd().split(String.fromCharCode(10));
          assert.equal(all.length, 51);
          assert(all[1].includes('Card 1,fdn,1,nonfoil,3,'));
          assert(all[50].includes('Card 50,fdn,50,nonfoil,2,'));
          let body;
          apiWrite = async (_path, data) => { body = data; throw new ApiError(503, 'Fixture stopped at preview'); };
          const importing = reviewScan(ctx); await flush();
          assert.equal(importing.scanned.length, 50);
          assert.equal(body.text.trimEnd(), all.join(String.fromCharCode(10)));
        """)

    def test_confirming_a_review_dismissal_keeps_the_scanned_list_for_correction(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          addScanCard(ctx, ELVES.proposals[0]);
          apiWrite = async () => { throw new ApiError(503, 'Try again'); };
          const importing = reviewScan(ctx); await flush();
          importing.sheet.dialog.querySelector('.sheet-close').click();
          assert(importing.sheet.dialog.textContent.includes('1 card'));
          button(importing.sheet.dialog, 'Keep scanning').click();
          foot(importing, 'back').click();
          assert([...colSheets].at(-1).body.textContent.includes('Llanowar Elves (FDN 227)'));
        """)

    def test_manual_lookup_offers_the_full_catalogue_before_its_shortlist(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          ctx.defaults.finish = 'etched';
          api = async () => ({name:'Llanowar Elves', printings:Array.from({length:20}, (_,i) => ({
            set:'fdn', set_name:'Foundations', collector_number:String(i+1), finishes:['nonfoil','foil','etched']}))});
          ctx.name.value = 'Llanowar Elves'; await findScanName(ctx);
          const choices = ctx.result.querySelectorAll('.col-scan-pick');
          assert.equal(choices.length, 3);
          const search = button(ctx.result, 'Search all printings');
          const buttons = ctx.result.querySelectorAll('button');
          assert(search && buttons.indexOf(search) < buttons.indexOf(choices[0]));
          let result = null;
          pickPrinting = async (name, opts) => {
            assert.equal(name,'Llanowar Elves'); assert(opts.exact); assert(!opts.initialFilter);
            assert.equal(opts.preferredFinish,'etched');
            return result;
          };
          search.click(); await flush(); same(ctx.pending, []);
          result = {set:'fdn', number:'20', finish:'foil', finish_choices:['nonfoil','foil','etched'], set_name:'Foundations'};
          search.click(); await flush();
          same(ctx.pending.map(c=>[c.set, c.collector_number, c.finish, c.quantity]), [['fdn','20','foil',1]]);
        """)

    def test_partial_number_surfaces_a_late_match_and_can_find_an_edition_outside_the_scan_suggestions(self):
        self.run_js("""
          const ctx = openScanSheet(draw()), name = 'Llanowar Elves';
          const proposals = Array.from({length:12}, (_,i) =>
            proposal(name, 'fdn', String(i + 1), 'name', {finishes:['nonfoil','foil']}));
          apiWrite = async () => ({ok:true, space:'home', read:{name, name_exact:true, numbers:['12']}, proposals});
          await shoot(ctx);
          same(ctx.pending, []); assert.equal(ctx.unsure.length, 1);
          const choices = ctx.result.querySelectorAll('.col-scan-pick');
          assert.equal(choices.length, 6, 'Three suggested editions each have two possible finishes');
          assert(choices[0].textContent.includes('FDN 12'), choices[0].textContent);
          pickPrinting = async (card, opts) => {
            assert.equal(card,name); assert.equal(opts.initialFilter,'12'); assert(opts.exact);
            return {set:'m19', number:'12', finish:'foil', finish_choices:['nonfoil','foil'], set_name:'Core Set 2019'};
          };
          button(ctx.result,'Search all printings').click(); await flush();
          same(ctx.pending.map(c=>[c.name,c.set,c.collector_number,c.finish,c.quantity]), [[name,'m19','12','foil',1]]);
          same(ctx.unsure, []);
        """)

    def test_corrected_name_does_not_inherit_the_old_names_printed_set(self):
        self.run_js("""
          const ctx = openScanSheet(draw()), name = 'Llanowar Elves';
          const prints = Array.from({length:16}, (_,i) => proposal(name,'fdn',String(i+1),'name',{finishes:['nonfoil']}));
          // OCR can return only a few proposals even when the catalogue has many editions of this card.
          drawScanResult(ctx,{ok:true,space:'home',read:{name,name_exact:true,sets:['FDN']},proposals:prints.slice(0,2)});
          const queries = [];
          pickPrinting = async (card, opts) => { queries.push([card, opts.initialFilter || '']); return null; };
          button(ctx.result,'Search all printings').click(); await flush();
          const corrected = 'Forest';
          api = async () => ({name:corrected, printings:prints.map(p=>({...p, name:corrected}))});
          ctx.name.value = corrected; await findScanName(ctx);
          button(ctx.result,'Search all printings').click(); await flush();
          same(queries,[[name,'FDN'],[corrected,'']]); same(ctx.pending, []);
        """)

    def test_opening_search_uses_the_set_read_by_the_later_photo_comparison(self):
        self.run_js("""
          const name = 'Sol Ring';
          const ctx = openScanSheet(draw({scan:{available:true,printing_review:true}}));
          let compare;
          apiWrite = async path => {
            if (path === '/api/collection/scan/printings') return new Promise(resolve => { compare = resolve; });
            assert.equal(path,'/api/collection/scan');
            return {ok:true,space:'home',read:{name,name_exact:true},proposals:[
              proposal(name,'c17','222','name',{finishes:['nonfoil','foil']})]};
          };
          await shoot(ctx);
          const search = button(ctx.result,'Search all printings'), filters = [];
          pickPrinting = async (card, opts) => { assert.equal(card,name); filters.push(opts.initialFilter || ''); return null; };
          search.click(); await flush();
          compare({ok:true, space:'home', name, matched_footer:{set:'khc'}, proposals:[
            proposal(name,'khc','104','visual',{footer_part:'set',finishes:['nonfoil','foil']})]});
          await flush(); button(ctx.result,'Search all printings').click(); await flush();
          same(filters,['','KHC']); same(ctx.pending, []); assert.equal(ctx.unsure.length,1);
        """)

    def test_full_catalogue_respects_unlisted_audit_finishes_and_a_retired_scan(self):
        self.run_js("""
          draw();
          let current = true;
          const name = 'Llanowar Elves';
          const ctx = openStorageAuditUnlisted({space:'home',rows,excludedNames:[],current:()=>current,finish:()=>{}});
          api = async () => ({name,printings:Array.from({length:18}, (_,i) => ({
            set:'fdn', collector_number:String(220+i), finishes:['nonfoil','foil']}))});
          ctx.name.value = name; await findScanName(ctx);
          const search = button(ctx.result,'Search all printings');
          let resolveChoice;
          const selected = {set:'fdn',number:'227',finish:'foil',finish_choices:['foil']};
          pickPrinting = (card, opts) => {
            assert.equal(card,name); assert(opts.exact);
            assert.equal(opts.allowFinish({...selected,finish:'nonfoil'}),false);
            assert.equal(opts.allowFinish(selected),true);
            return new Promise(resolve => {resolveChoice=resolve;});
          };
          search.click(); resolveChoice({...selected,finish:'nonfoil'}); await flush();
          same(ctx.pending, []);
          search.click(); current = false; resolveChoice(selected); await flush();
          same(ctx.pending, []);
        """)

    def test_editing_the_manual_lookup_name_retires_its_reply_and_printing_choices(self):
        self.run_js("""
          const ctx = openScanSheet(draw()); let respond;
          api = () => new Promise(resolve => respond = resolve);
          const answer = {name:'Llanowar Elves', printings:[{set:'fdn', collector_number:'227', finishes:['nonfoil']}]};
          ctx.name.value = answer.name;
          const lookup = findScanName(ctx);
          ctx.name.value = 'Opt'; ctx.name.fire('input'); respond(answer); await lookup;
          assert.equal(ctx.name.value,'Opt'); assert.equal(ctx.result.textContent,'');
          ctx.name.value = answer.name; api = async () => answer; await findScanName(ctx);
          const oldChoice = ctx.result.querySelector('button');
          ctx.name.value = 'Opt'; ctx.name.fire('input'); oldChoice.click();
          assert.equal(ctx.pending.length,0); assert.equal(ctx.result.textContent,'');
        """)

    def test_discarding_a_photo_retires_the_pending_lookup_and_keeps_its_status(self):
        self.run_js("""
          const ctx = openScanSheet(draw()); let respond;
          api = () => new Promise(resolve => respond = resolve);
          drawScanResult(ctx, GHALTA);
          button(ctx.checkList, 'Find by name…').click();
          const lookup = findScanName(ctx);
          const discard = button(ctx.checkList, 'Discard scan');
          discard.focus(); discard.click();
          respond({name: 'Ghalta, Primal Hunger', printings: [{set: 'rix', collector_number: '130', finishes: ['nonfoil']}]});
          await lookup;
          assert.equal(ctx.pending.length, 0);
          assert.equal(ctx.unsure.length, 0);
          assert.equal(ctx.result.textContent, '');
          assert(ctx.message.textContent.includes('Removed photo 1 from this batch.'));
          assert(document.activeElement === ctx.name);
        """)

    def test_lookup_keeps_the_batch_and_visibly_follows_keyboard_focus(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          ctx.name.focus(); ctx.name.value = 'Llanowar Elves';
          api = async (path, options) => {
            assert.equal(path, '/api/printings?name=Llanowar%20Elves');
            assert.equal(options?.wakeHop, false);
            return {name: 'Llanowar Elves', printings: [{set: 'fdn', collector_number: '227', finishes: ['nonfoil', 'foil']}]};
          };
          await findScanName(ctx);
          const printing = ctx.result.querySelector('.col-scan-pick');
          assert(printing && document.activeElement === printing);
          printing.click();
          assert(document.activeElement === ctx.name);
          const finish = pick(ctx, 'Finish of Llanowar Elves');
          same(options(finish), ['Non-foil', 'Foil']);
          finish.focus(); finish.value = 'foil'; finish.fire('change');
          assert(document.activeElement === pick(ctx, 'Finish of Llanowar Elves'));
          assert.equal(ctx.pending[0].finish, 'foil');
        """)

    def test_unconfirmed_responses_keep_the_photos_for_identification_without_staging_cards(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          const answers = [{}, {...ELVES, space: 'user2'}, {...ELVES, proposals: [{}]}, ELVES];
          apiWrite = async () => answers.shift();
          await shoot(ctx); await shoot(ctx); await shoot(ctx);
          assert.equal(ctx.pending.length, 0);
          same(ctx.unsure.map(entry => [entry.source, entry.proposals]), [['Photo 1',[]],['Photo 2',[]],['Photo 3',[]]]);
          assert(ctx.message.textContent.includes('could not be confirmed'));
          assert(!ctx.input.disabled);
          await shoot(ctx);
          assert.equal(ctx.pending.length, 1);
        """)

    def test_discarding_the_single_photo_sheet_aborts_in_flight_recognition(self):
        self.run_js("""
          const ctx = openScanSheet(draw()); let signal, respond;
          apiWrite = (_path, _body, _method, options) => {
            signal = options.signal;
            return new Promise(resolve => respond = resolve);
          };
          const reading = scanPhoto(ctx, {name: 'photo.jpg'}); await flush();
          assert(signal && !signal.aborted);
          ctx.sheet.dismiss();
          assert(ctx.sheet.confirmingDiscard() && !signal.aborted);
          button(ctx.sheet.dialog, 'Discard batch').click();
          assert(ctx.sheet.closed && signal.aborted);
          respond(ELVES); await reading;
          assert.equal(ctx.pending.length, 0);
        """)

    def test_photos_fill_the_pending_list_and_review_previews_them_as_an_import(self):
        self.run_js("""
          const cv = draw();
          const ctx = openScanSheet(cv);
          assert.equal(ctx.input.getAttribute('capture'), 'environment');
          assert.equal(ctx.input.getAttribute('accept'), 'image/*');
          assert.equal(foot(ctx, 'review'), null);                    // nothing to review yet
          const calls = [];
          const answers = [ELVES, ELVES, GHALTA];
          apiWrite = async (path, body) => { calls.push([path, body]);
            if (path === '/api/collection/scan') return answers.shift();
            return {token: 't'.repeat(32), format: 'collection', rows: [], problems: [], adds: {rows: 2, cards: 3},
              dropped_basics: 0, sha256: 's1', repeat_imports: []}; };
          await shoot(ctx);
          same(calls[0], ['/api/collection/scan', {space: 'home', photo: 'QUJD'}]);
          assert(ctx.message.textContent.includes('Added Llanowar Elves (FDN 227).'), ctx.message.textContent);
          assert(ctx.result.textContent.includes('Not that one?'), ctx.result.textContent);
          await shoot(ctx);                                             // a second copy of the same printing
          assert.equal(ctx.pending.length, 1);
          assert.equal(ctx.pending[0].quantity, 2);
          await shoot(ctx);                                             // only the name read: nothing added until chosen
          assert.equal(ctx.pending.length, 1);
          assert(ctx.message.textContent.includes('choose the printing'), ctx.message.textContent);
          button(ctx.result, 'Ghalta, Primal Hunger (RIX 130) · RIX').click();
          assert.equal(ctx.pending.length, 2);
          const condition = pick(ctx, 'Condition of Ghalta, Primal Hunger');
          condition.value = 'LP'; condition.fire('change');
          assert.equal(foot(ctx, 'review').textContent, 'Review 3 cards');
          foot(ctx, 'review').click(); await flush();
          assert(ctx.sheet.closed);
          const [path, body] = calls[calls.length - 1];
          assert.equal(path, '/api/collection/import/preview');
          assert.equal(body.space, 'home');
          assert(/^scan-\\d{4}-\\d{2}-\\d{2}\\.csv$/.test(body.filename), body.filename);
          assert.equal(body.text, 'name,set,collector_number,finish,quantity,condition,language,notes\\n'
            + 'Llanowar Elves,fdn,227,nonfoil,2,,en,\\n'
            + '"Ghalta, Primal Hunger",rix,130,nonfoil,1,LP,en,\\n');
        """)

    def test_a_server_that_cant_read_photos_offers_only_the_typed_name(self):
        self.run_js("""
          const off = openScanSheet(draw({scan: {available: false}}));
          assert(!off.sheet.body.contains(off.input), 'no photo to take');
          const warn = off.sheet.body.querySelector('.col-scan-off');
          assert.equal(warn.textContent, "Photos can't be read on this server, so type each card's name instead.");
          assert(!off.sheet.body.textContent.includes('Take a photo'), off.sheet.body.textContent);
          assert(off.sheet.body.textContent.includes("Type a card's name"), off.sheet.body.textContent);
          let sent = 0;
          apiWrite = async () => { sent++; return ELVES; };
          await shoot(off);
          assert.equal(sent, 0);                                       // nothing is sent to be read
          api = async () => ({name: 'Llanowar Elves', printings: [{set: 'fdn', set_name: 'Foundations',
            collector_number: '227', finishes: ['nonfoil'], released: '2024-11-15'}]});
          off.name.value = 'Llanowar Elves';
          button(off.sheet.body, 'Find its printings').click(); await flush();
          button(off.result, 'Llanowar Elves (FDN 227) · Foundations').click();
          assert.equal(off.pending.length, 1);
          off.sheet.close();
          for (const data of [{scan: {available: true}}, {}]) {      // an older server says nothing: offer photos
            const on = openScanSheet(draw(data));
            assert(on.sheet.body.contains(on.input));
            assert.equal(on.sheet.body.querySelector('.col-scan-off'), null);
            on.sheet.close();
          }
        """)

    def test_choosing_another_printing_replaces_the_one_added(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await shoot(ctx);
          button(ctx.result, 'Llanowar Elves (M19 314) · M19').click();
          same(ctx.pending.map((c) => [c.set, c.collector_number, c.quantity]), [['m19', '314', 1]]);
        """)

    def test_reprints_sharing_the_number_read_are_chosen_not_guessed(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ({ok: true, space: 'home', unread: false,
            message: 'Read Llanowar Elves, but more than one printing has that number: choose the printing.',
            proposals: [proposal('Llanowar Elves', 'aaa', '314', 'name and number'),
                        proposal('Llanowar Elves', 'bbb', '314', 'name and number')]});
          await shoot(ctx);
          assert.equal(ctx.pending.length, 0);
          assert(ctx.message.textContent.includes('choose the printing'), ctx.message.textContent);
          assert(ctx.result.textContent.includes('Choose its printing:'), ctx.result.textContent);
          button(ctx.result, 'Llanowar Elves (BBB 314) · BBB').click();
          same(ctx.pending.map((c) => [c.set, c.collector_number, c.quantity]), [['bbb', '314', 1]]);
        """)

    def test_a_preview_with_problems_or_failing_goes_back_to_the_scanned_list(self):
        self.run_js("""
          const cv = draw();
          let ctx = openScanSheet(cv);
          const previews = [
            {token: 't'.repeat(32), format: 'collection', rows: [], problems: [{line: 2, message: 'No foil printing.'}],
              adds: {rows: 1, cards: 1}, dropped_basics: 0, sha256: 's1', repeat_imports: []},
            new ApiError(503, 'The database can\\'t be reached.')];
          apiWrite = async (path) => { if (path === '/api/collection/scan') return ELVES;
            const next = previews.shift(); if (next instanceof Error) throw next; return next; };
          await shoot(ctx);
          pick(ctx, 'Finish of Llanowar Elves').value = 'foil';
          pick(ctx, 'Finish of Llanowar Elves').fire('change');
          foot(ctx, 'review').click(); await flush();
          let importing = [...colSheets][colSheets.size - 1];
          assert(importing.body.textContent.includes('go back to the scanned list'), importing.body.textContent);
          importing.foot.querySelector('[data-action="back"]').click();
          assert(importing.closed);
          importing = [...colSheets][colSheets.size - 1];
          const list = importing.body.querySelector('.col-scan-pending');
          assert(list.textContent.includes('Llanowar Elves (FDN 227)'), list.textContent);
          assert.equal(list.querySelector('[aria-label="Finish of Llanowar Elves"]').value, 'foil');
          importing.foot.querySelector('[data-action="review"]').click(); await flush();
          const failed = [...colSheets][colSheets.size - 1];
          assert(failed.body.textContent.includes("can't be reached"), failed.body.textContent);
          failed.foot.querySelector('[data-action="back"]').click();
          assert([...colSheets][colSheets.size - 1].body.querySelector('.col-scan-pending').textContent.includes('Llanowar Elves'));
        """)

    def test_an_unread_photo_offers_the_name_and_its_printings(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ({ok: true, space: 'home', unread: true, proposals: [], read: null, lines: [],
            message: "Scanning isn't set up on this server. Type the card's name instead."});
          await shoot(ctx);
          assert(ctx.message.textContent.includes("Type the card's name instead."), ctx.message.textContent);
          assert.equal(ctx.pending.length, 0);
          const asked = [];
          api = async (path) => { asked.push(path);
            if (path.includes('Nonsense')) throw new ApiError(404, "No card named 'Nonsense'");
            return {name: 'Arcane Signet', printings: [{set: 'm3c', set_name: 'Modern Horizons 3 Commander',
              collector_number: '283', finishes: ['foil', 'nonfoil'], released: '2024-06-14'}]}; };
          ctx.name.value = 'Nonsense';
          button(ctx.sheet.body, 'Find its printings').click(); await flush();
          assert(ctx.message.textContent.includes('There\\'s no card named "Nonsense"'), ctx.message.textContent);
          ctx.name.value = 'arcane signet';
          button(ctx.sheet.body, 'Find its printings').click(); await flush();
          assert.equal(asked[1], '/api/printings?name=arcane%20signet');
          button(ctx.result, 'Arcane Signet (M3C 283 · Non-foil) · Modern Horizons 3 Commander').click();
          same(ctx.pending.map((c) => [c.name, c.finish, c.language, c.condition]), [['Arcane Signet', 'nonfoil', '', '']]);
        """)

    def test_a_failed_scan_says_why_and_takes_another_photo(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => { throw new ApiError(429, 'Another photo is being read right now; try again in a moment.'); };
          await shoot(ctx);
          assert(ctx.message.textContent.includes('Another photo is being read'), ctx.message.textContent);
          assert.equal(ctx.busy, false);
          assert.equal(ctx.input.disabled, false);
        """)

    def test_only_where_the_visitor_may_change_the_collection(self):
        self.run_js("""
          assert.equal(openScanSheet(draw({editable: false})), null);
          assert.equal(colSheets.size, 0);
          const more = main.textContent;
          assert(!more.includes('Scan cards'), 'read-only page offers no scan');
        """)

    def test_a_pending_card_s_printing_is_chosen_from_the_scan_s_proposals(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await shoot(ctx);
          const printing = pick(ctx, 'Printing of Llanowar Elves');
          same(options(printing), ['FDN 227 · 4 listed', 'M19 314']);
          assert.equal(printing.value, '0');
          ctx.pending[0].finish = 'foil';                               // a finish the choice may not have
          printing.value = '1'; printing.fire('change');
          same(ctx.pending.map((c) => [c.set, c.collector_number, c.finish, c.quantity]), [['m19', '314', 'nonfoil', 1]]);
          assert(ctx.list.textContent.includes('Llanowar Elves (M19 314)'), ctx.list.textContent);
          await shoot(ctx);                                             // FDN 227 again: a row of its own
          same(ctx.pending.map((c) => [c.set, c.quantity]), [['m19', 1], ['fdn', 1]]);
          const printings = ctx.list.querySelectorAll('[data-scan-editor="printing"]');
          assert(printings[0].getAttribute('aria-label').includes('M19 314'));
          assert(printings[1].getAttribute('aria-label').includes('FDN 227'));
          const second = printings[1];
          second.focus();
          second.value = '1'; second.fire('change');                    // now the same printing: the two join
          same(ctx.pending.map((c) => [c.set, c.collector_number, c.quantity]), [['m19', '314', 2]]);
          assert(document.activeElement === pick(ctx, 'Printing of Llanowar Elves'));
          same(options(pick(ctx, 'Printing of Llanowar Elves')), ['FDN 227 · 4 listed', 'M19 314']);
        """)

    def test_a_proposal_s_finish_stays_when_the_printing_chosen_has_it(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ({...ELVES, proposals: [
            proposal('Llanowar Elves', 'fdn', '227', 'name and number', {finishes: ['nonfoil', 'foil']}),
            proposal('Llanowar Elves', 'm19', '314', 'name', {finishes: ['nonfoil', 'foil']})]});
          await shoot(ctx);
          pick(ctx, 'Finish of Llanowar Elves').value = 'foil';
          pick(ctx, 'Finish of Llanowar Elves').fire('change');
          const printing = pick(ctx, 'Printing of Llanowar Elves');
          printing.value = '1'; printing.fire('change');
          same(ctx.pending.map((c) => [c.set, c.finish]), [['m19', 'foil']]);
        """)

    def test_other_printings_open_the_shared_printing_picker(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ELVES;
          await shoot(ctx);
          const asked = [];
          let answer = null;
          pickPrinting = async (name, opts) => { asked.push([name, opts.current, opts.exact, opts.wakeHop]);
            assert(!opts.preferredFinish, "The old edition's finish does not preselect a different printing's finish");
            const sheet = {closed: false}; opts.onOpen(sheet); assert(colSheets.has(sheet)); return answer; };
          button(ctx.list, 'Other printings…').click(); await flush();
          same(asked[0], ['Llanowar Elves', {set: 'fdn', number: '227', finish: 'nonfoil'}, true, false]);
          same(ctx.pending.map((c) => [c.set, c.collector_number]), [['fdn', '227']]);   // closed: nothing changes
          answer = {set: null, number: null, finish: 'nonfoil'};                          // a basic's Any printing isn't one
          button(ctx.list, 'Other printings…').click(); await flush();
          same(ctx.pending.map((c) => [c.set, c.collector_number]), [['fdn', '227']]);
          answer = {set: 'jmp', number: '393', finish: 'foil', set_name: 'Jumpstart', owned: 1,
            finish_choices: ['nonfoil', 'foil']};
          button(ctx.list, 'Other printings…').click(); await flush();
          same(ctx.pending.map((c) => [c.set, c.collector_number, c.finish, c.quantity]), [['jmp', '393', 'foil', 1]]);
          // FDN 227's 4 listed are nonfoil, so not shown beside a foil card.
          same(options(pick(ctx, 'Printing of Llanowar Elves')), ['FDN 227', 'M19 314', 'JMP 393 · Jumpstart · 1 listed']);
          assert.equal(pick(ctx, 'Printing of Llanowar Elves').value, '2');
          assert.equal(colSheets.size, 1);                              // the picker's sheet is let go
          // The picked printing keeps its finishes: chosen again, the card's finish stays when it has it.
          pick(ctx, 'Finish of Llanowar Elves').value = 'nonfoil';
          pick(ctx, 'Finish of Llanowar Elves').fire('change');
          let printing = pick(ctx, 'Printing of Llanowar Elves');
          printing.value = '1'; printing.fire('change');
          printing = pick(ctx, 'Printing of Llanowar Elves');
          printing.value = '2'; printing.fire('change');
          same(ctx.pending.map((c) => [c.set, c.finish]), [['jmp', 'nonfoil']]);
          same(options(pick(ctx, 'Printing of Llanowar Elves')), ['FDN 227 · 4 listed', 'M19 314', 'JMP 393 · Jumpstart']);
        """)

    def test_covered_remove_button_cannot_change_the_row_being_selected_in_a_picker(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          const answers = [ELVES, ELVES, GHALTA];
          apiWrite = async () => answers.shift();
          await shoot(ctx);
          const printing = pick(ctx, 'Printing of Llanowar Elves');
          printing.value = '1'; printing.fire('change');                // M19 314
          await shoot(ctx);                                             // FDN 227: a row of its own
          await shoot(ctx);
          button(ctx.result, 'Ghalta, Primal Hunger (RIX 130) · RIX').click();
          same(ctx.pending.map((c) => [c.set, c.quantity]), [['m19', 1], ['fdn', 1], ['rix', 1]]);
          let resolve;
          pickPrinting = () => new Promise((r) => { resolve = r; });
          button(ctx.list, 'Other printings…').click();                // the M19 row's
          button(ctx.list, 'Remove one copy').click();
          same(ctx.pending.map(c => [c.set, c.quantity]), [['m19', 1], ['fdn', 1], ['rix', 1]]);
          resolve({set: 'fdn', number: '227', finish: 'nonfoil', finish_choices: ['nonfoil']}); await flush();
          same(ctx.pending.map((c) => [c.name, c.set, c.quantity]),
            [['Llanowar Elves', 'fdn', 2], ['Ghalta, Primal Hunger', 'rix', 1]]);
        """)

    def test_a_card_s_printing_choices_are_only_its_own_name_s(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          apiWrite = async () => ({...ELVES, proposals: [...ELVES.proposals,
            proposal('Elvish Mystic', 'xyz', '227', 'number')]});
          await shoot(ctx);
          same(options(pick(ctx, 'Printing of Llanowar Elves')), ['FDN 227 · 4 listed', 'M19 314']);
          assert(ctx.result.textContent.includes('Elvish Mystic (XYZ 227)'), ctx.result.textContent);
          button(ctx.result, 'Elvish Mystic (XYZ 227) · XYZ').click();   // instead: that card, with its own choices
          same(ctx.pending.map((c) => [c.name, c.set]), [['Elvish Mystic', 'xyz']]);
          same(options(pick(ctx, 'Printing of Elvish Mystic')), ['XYZ 227']);
        """)

    def test_language_is_as_read_else_not_recorded_and_goes_to_the_preview(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          const calls = [];
          apiWrite = async (path, body) => { calls.push([path, body]);
            if (path === '/api/collection/scan') return ELVES;
            return {token: 't'.repeat(32), format: 'collection', rows: [], problems: [{line: 2, message: 'Check it.'}],
              adds: {rows: 2, cards: 2}, dropped_basics: 0, sha256: 's1', repeat_imports: []}; };
          api = async () => ({name: 'Arcane Signet', printings: [{set: 'm3c', set_name: 'Modern Horizons 3 Commander',
            collector_number: '283', finishes: ['foil', 'nonfoil'], released: '2024-06-14'}]});
          await shoot(ctx);
          ctx.name.value = 'Arcane Signet';
          button(ctx.sheet.body, 'Find its printings').click(); await flush();
          button(ctx.result, 'Arcane Signet (M3C 283) · Modern Horizons 3 Commander').click();
          assert.equal(pick(ctx, 'Language of Llanowar Elves').value, 'en');           // printed on the card, read
          const signet = pick(ctx, 'Language of Arcane Signet');
          assert.equal(signet.value, '');                                              // not read: never assumed English
          assert.equal(options(signet)[0], 'Not recorded');
          assert(options(signet).includes('Japanese (ja)'));
          signet.value = 'ja'; signet.fire('change');
          same(options(pick(ctx, 'Printing of Arcane Signet')), ['M3C 283 · Modern Horizons 3 Commander']);
          foot(ctx, 'review').click(); await flush();
          assert.equal(calls[calls.length - 1][1].text, 'name,set,collector_number,finish,quantity,condition,language,notes\\n'
            + 'Llanowar Elves,fdn,227,nonfoil,1,,en,\\n' + 'Arcane Signet,m3c,283,nonfoil,1,,ja,\\n');
          // Back to the scanned list: the same languages and printing choices.
          const importing = [...colSheets][colSheets.size - 1];
          importing.foot.querySelector('[data-action="back"]').click();
          const again = [...colSheets][colSheets.size - 1].body.querySelector('.col-scan-pending');
          assert.equal(again.querySelector('[aria-label="Language of Arcane Signet"]').value, 'ja');
          same(options(again.querySelector('[aria-label="Printing of Llanowar Elves"]')), ['FDN 227 · 4 listed', 'M19 314']);
        """)

    def test_a_language_change_joining_another_row_adds_its_copies(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          const answers = [ELVES, {...ELVES, proposals: [proposal('Llanowar Elves', 'fdn', '227', 'name and number',
            {language: ''})]}];
          apiWrite = async () => answers.shift();
          await shoot(ctx); await shoot(ctx);
          same(ctx.pending.map((c) => [c.language, c.quantity]), [['en', 1], ['', 1]]);
          const languages = ctx.list.querySelectorAll('[data-scan-editor="language"]');
          assert(languages[0].getAttribute('aria-label').includes('English'));
          const blank = languages[1];
          assert(blank.getAttribute('aria-label').includes('language unrecorded'));
          blank.focus();
          blank.value = 'en'; blank.fire('change');
          same(ctx.pending.map((c) => [c.language, c.quantity]), [['en', 2]]);
          assert(document.activeElement === pick(ctx, 'Language of Llanowar Elves'));
        """)

    def test_quantity_input_refuses_overflow_and_fraction_without_clipping(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          addScanCard(ctx, ELVES.proposals[0]);
          const qty = pick(ctx, 'Copies of Llanowar Elves');
          for (const bad of ['1000', '0', '-2', '1.5', '2junk', '']) {
            qty.value = bad; qty.fire('change');
            assert.equal(ctx.pending[0].quantity, 1);
            assert.equal(qty.value, '1');
            assert(ctx.message.textContent.includes('Nothing was clipped'));
          }
          qty.value = '999'; qty.fire('change'); assert.equal(ctx.pending[0].quantity, 999);
        """)

    def test_scan_at_limit_retains_the_new_card_as_unresolved(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          addScanCard(ctx, ELVES.proposals[0]); ctx.pending[0].quantity = 999;
          drawScanResult(ctx, ELVES);
          assert.equal(ctx.pending[0].quantity, 999);
          assert.equal(ctx.unsure.length, 1);
          assert.equal(ctx.unsure[0].proposals[0].collector_number, '227');
          assert(ctx.message.textContent.includes('still pending'));
          assert.equal(reviewScan(ctx), null);
        """)

    def test_join_and_replacement_overflow_leave_both_rows_and_metadata_intact(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          const first = addScanCard(ctx, ELVES.proposals[0]); first.quantity = 999;
          const second = addScanCard(ctx, {...ELVES.proposals[0], language: 'ja'});
          assert.equal(colScanEdit(ctx, second, {language: 'en'}), false);
          same(ctx.pending.map(c => [c.language,c.quantity]), [['en',999],['ja',1]]);
          assert.equal(colScanSetPrinting(ctx, second, {...ELVES.proposals[0], set: 'm19', collector_number:'314'}), true);
          second.language='en'; ctx.last=second;
          const replacement=colScanChoices(ctx,[ELVES.proposals[0]],true);
          ctx.result.append(replacement); replacement.querySelector('button').fire('click');
          same(ctx.pending.map(c => [c.set,c.quantity]), [['fdn',999],['m19',1]]);
          assert.equal(ctx.last, second);
          assert(ctx.message.textContent.includes('Nothing was clipped'));
          first.quantity=998;
          replacement.querySelector('button').fire('click');
          same(ctx.pending.map(c => [c.set,c.quantity]), [['fdn',999]]);
        """)

    def test_add_mode_eyebrow_and_confirm_sheet_classes(self):
        self.run_js("""
          const ctx = openScanSheet(draw());
          const task = ctx.sheet.heading.parentNode.querySelector('.col-scan-task');
          assert(task && task.textContent === 'Adding to home collection');
          addScanCard(ctx, ELVES.proposals[0]);
          ctx.sheet.dismiss();
          assert(ctx.sheet.dialog.classList.contains('sheet-confirm'));
          assert(button(ctx.sheet.dialog, 'Keep scanning').matches('.btn-primary'));
          assert(button(ctx.sheet.dialog, 'Discard batch').matches('.btn-danger'));
          button(ctx.sheet.dialog, 'Keep scanning').click();
          assert(!ctx.sheet.dialog.classList.contains('sheet-confirm'));
          ctx.sheet.close();
        """)

    def test_photos_preserve_detail_and_retry_only_the_captured_jpeg_when_too_large(self):
        self.run_js(r"""
          const bitmap = {width: 4200, height: 6000, closes: 0, close() { this.closes++; }};
          const decoded = [], drawings = [];
          const file = {type: 'image/jpeg', name: 'synthetic-card.jpg', size: 4096};
          globalThis.createImageBitmap = async (source, options) => {
            decoded.push({source, options}); return bitmap;
          };
          const originalCreate = document.createElement;
          document.createElement = (tag) => {
            const node = originalCreate(tag);
            if (tag === 'canvas') {
              node.getContext = () => ({
                drawImage: (...args) => drawings.push({args, width: node.width, height: node.height}),
                clearRect() {}, strokeRect() {}, fillRect() {}, save() {}, restore() {},
              });
              node.toBlob = (finish) => finish({size: 3, type: 'image/jpeg'});
              node.toDataURL = () => 'data:image/jpeg;base64,QUJD';
            }
            return node;
          };
          globalThis.FileReader = class {
            readAsDataURL() { this.result = 'data:image/jpeg;base64,QUJD'; this.onload(); }
          };
          assert.equal(await shrinkCameraPhoto(file), 'QUJD');
          same([drawings[0].width, drawings[0].height], [2100, 3000]);
          assert.equal(decoded[0].options.imageOrientation, 'from-image');
          assert.equal(bitmap.closes, 1);
          const still = document.createElement('canvas');
          still.width = 3000; still.height = 2100;
          const tooBig = {size: 4 * 1024 * 1024 + 1};
          let encoded;
          still.toBlob = callback => { encoded = callback; };
          const pending = colScanEncodeCanvas(still);
          // A phone rotation and the next presentation can replace the live canvas in flight.
          still.width = 10; still.height = 20;
          encoded(tooBig);
          assert.equal(await pending, 'QUJD');
          assert.equal(decoded[1].source, tooBig);
          assert.equal(drawings[1].args[0], bitmap);
          same([drawings[1].width, drawings[1].height], [2000, 1400]);
          assert.equal(bitmap.closes, 2);

          still.toBlob = callback => callback(tooBig);
          await assert.rejects(colScanEncodeCanvas(still), /more than 4 MiB/);
          assert.equal(decoded.length, 2, 'The retry has a fixed lower size bound');
        """)
