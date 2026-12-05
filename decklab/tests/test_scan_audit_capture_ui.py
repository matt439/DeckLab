"""Physical audits use the real scanner without sending a batch to collection import."""
import unittest

from decklab.tests import test_collection_scan_live_ui as live_ui
from decklab.tests import test_collection_scan_ui as scan_ui


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class AuditCaptureTests(unittest.TestCase):
    def run_js(self, scenario):
        fixture = """
          as('matt', MAY.admin);
          let current = true;
          const results = [];
          const target = {title: 'Audit this stack', instructions: 'Scan the entire stack.', space: 'home',
            current: () => current, finish: (cards, skipped, ctx) => {
              results.push({cards, skipped});
              ctx.auditReview = true;
              sheetActions(ctx.sheet, [{text: 'Audit result', value: 'result'}]);
            }};
        """
        scan_ui.CollectionScanUiTests.run_js(self, live_ui.CAMERA + fixture + scenario)

    def test_live_count_tracks_each_presentation_and_reports_explicit_skips_without_import(self):
        self.run_js("""
          const ctx = openAuditScan(target), calls = [], replies = [ELVES, ELVES, GHALTA];
          apiWrite = async (path, body) => { calls.push([path, body.space]); return replies.shift(); };
          await start(ctx);
          for (let presentation = 0; presentation < 3; presentation++) {
            await frames(card, 12);
            await frames(mat, 6);
          }
          assert.equal(foot(ctx, 'finish'), null);
          clickText(ctx.sheet.body, 'Stop camera');
          assert(hardware.track.stops > 0);
          assert.equal(foot(ctx, 'download'), null);
          foot(ctx, 'finish').click();
          assert.equal(results.length, 0);
          assert.equal(document.activeElement, ctx.checks);
          button(ctx.checks, 'Skip this photo').click();
          foot(ctx, 'finish').click();
          same(results[0].cards.map(row => [row.name, row.quantity]), [['Llanowar Elves', 2]]);
          assert.equal(results[0].skipped, 1);
          assert(!ctx.sheet.closed);
          same(calls, Array(3).fill(['/api/collection/scan', 'home']));
          results[0].cards[0].choices[0].set = 'changed';
          assert.equal(ctx.pending[0].choices[0].set, 'fdn');
          drawScanFoot(ctx);
          assert(foot(ctx, 'result'));
          ctx.name.value = 'Llanowar Elves';
          api = () => { throw new Error('No lookup during report'); };
          await findScanName(ctx);
          await scanPhoto(ctx, {});
          assert.equal(calls.length, 3);
          ctx.auditReview = false; drawScanFoot(ctx);
          assert(foot(ctx, 'finish'));
        """)

    def test_empty_and_manual_audits_can_finish_on_a_server_without_ocr(self):
        self.run_js("""
          let manual = false;
          const ctx = openAuditScan({...target, scan: {available: false},
            manualDescription: () => manual ? 'Discard your hand count?' : ''});
          assert(!ctx.live && !ctx.grid);
          assert(ctx.sheet.body.textContent.includes("type each card's name"));
          foot(ctx, 'finish').click();
          same(results[0], {cards: [], skipped: 0});
          ctx.auditReview = false; drawScanFoot(ctx);
          manual = true;
          foot(ctx, 'cancel').click();
          assert(ctx.sheet.dialog.textContent.includes('Discard your hand count?'));
          button(ctx.sheet.dialog, 'Keep scanning').click();
          ctx.name.value = 'Llanowar Elves';
          api = async () => ({name: 'Llanowar Elves', printings: [
            {set: 'fdn', set_name: 'Foundations', collector_number: '227', finishes: ['nonfoil', 'foil']} ]});
          await findScanName(ctx);
          ctx.result.querySelector('button').click();
          const finish = foot(ctx, 'finish');
          const count = pick(ctx, 'Copies of Llanowar Elves');
          count.value = '3'; count.fire('change');
          assert.equal(foot(ctx, 'finish'), finish, 'Quantity blur keeps the pressed Finish button mounted');
          finish.click();
          same(results[1].cards.map(row => [row.set, row.quantity]), [['fdn', 3]]);
        """)

    def test_capture_and_completion_stay_with_the_original_audit_owner(self):
        self.run_js("""
          assert.equal(openAuditScan({...target, space: 'user2'}), null);
          const ctx = openAuditScan(target), calls = [];
          let resolve, signal;
          apiWrite = (path, body, method, options) => {
            calls.push(path); signal = options.signal; return new Promise(r => { resolve = r; });
          };
          await start(ctx); await frames(card, 12);
          assert.equal(calls.length, 1);
          current = false;
          await frames(card, 6);
          assert(signal.aborted);
          assert(hardware.track.stops > 0);
          resolve(ELVES); await flush();
          same(ctx.pending, []);
          current = true;
          const finish = foot(ctx, 'finish');
          const hash = location.hash;
          location.hash = '#/other'; finish?.click(); reviewScan(ctx);
          location.hash = hash; state.profile = PROFILES[1]; finish?.click(); reviewScan(ctx);
          assert.equal(results.length, 0);
          state.profile = PROFILES[0]; ctx.sheet.close(); finish?.click(); reviewScan(ctx);
          assert.equal(results.length, 0);
          same(calls, ['/api/collection/scan']);
        """)

    def test_confirmed_art_and_footer_count_a_printing_but_reprints_with_shared_footers_do_not(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'deck'});
          const name = 'Llanowar Elves', read = {sets:['FON'],numbers:['227']};
          const exact = proposal(name, 'fdn', '227', 'art and number', {finishes:['nonfoil']});
          assert.equal(drawScanResult(ctx, {read,proposals:[exact]}), 'added');
          assert(ctx.message.textContent.includes('FDN 227'));
          assert(ctx.list.textContent.includes('1 × FDN 227'));
          const reprint = proposal(name, 'plst', 'FDN-227', 'name and number', {finishes:['nonfoil']});
          assert.equal(drawScanResult(ctx, {read,proposals:[exact,reprint]}), 'added');
          assert(ctx.message.textContent.includes('printing unread'));
          assert.equal(ctx.pending[0].quantity, 2);
          assert.equal(ctx.pending[0].printingSuggestions[0].quantity, 1);
          ctx.sheet.close();
          const intake = openScanSheet(draw());
          assert.equal(drawScanResult(intake, {read,proposals:[exact,reprint]}), 'review');
          same(intake.pending, []);
          assert.equal(drawScanResult(intake, {read,proposals:[exact]}), 'added');
        """)

    def test_section_offers_expected_edition_and_art_for_confirmation_after_name_only_read(self):
        self.run_js("""
          const name = 'Llanowar Elves', expected = {name,set:'old',collector_number:'3'};
          const ctx = openAuditScan({...target, mode:'section', rows:['nonfoil','foil'].map(finish => ({...expected,finish}))});
          const alternative = proposal(name, 'fdn', '227', 'name', {similar_art:true,img_small:'/img/fdn/227/small',finishes:['nonfoil']});
          const answer = {read:{name,name_exact:true},proposals:[alternative]};
          assert.equal(drawScanResult(ctx, answer), 'review');
          assert.equal(ctx.result.querySelector('img').getAttribute('src'), '/img/fdn/227/small');
          assert(ctx.result.textContent.includes('Similar art'));
          assert(ctx.result.textContent.includes('OLD 3'));
          assert(ctx.result.textContent.includes('Recorded in this section'));
          const choices = [...ctx.result.querySelectorAll('.col-scan-pick')];
          const recorded = choices.filter(node => node.textContent.includes('OLD 3'));
          assert.equal(recorded.length, 2);
          recorded.find(node => node.textContent.includes('Foil')).click();
          same(ctx.pending.map(p => [p.set,p.finish,p.quantity]), [['old','foil',1]]);
        """)

    def test_single_photo_failure_after_capture_is_retained_for_audit_review(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode:'deck'});
          apiWrite = async () => { throw new ApiError(429,'Scanner is busy'); };
          await shoot(ctx);
          assert(ctx.feedback.element.textContent.includes('Photo 1 captured'));
          assert(ctx.feedback.element.textContent.includes('Scan failed'));
          assert.equal(ctx.unsure[0].source, 'Photo 1');
          foot(ctx,'finish').click();
          same(results, []);
          button(ctx.checkList,'Skip this photo').click();
          foot(ctx,'finish').click();
          same(results[0], {cards:[],skipped:1});
        """)

    def test_deck_counts_confirmed_names_across_printings_and_can_correct_one_copy(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const forest = {read: {name: 'Forest', name_exact: true}, proposals: [
            proposal('Forest // Forest', 'rex', '1', 'name', {canonical_name: 'Forest'}),
            proposal('Forest', 'fdn', '2', 'name', {canonical_name: 'Forest'})]};
          assert.equal(drawScanResult(ctx, forest), 'added');
          assert.equal(drawScanResult(ctx, forest), 'added');
          same(ctx.pending, [{name: 'Forest', quantity: 2}]);
          assert(!ctx.list.querySelector('select'));
          assert(!ctx.list.textContent.includes('REX'));
          foot(ctx, 'finish').click();
          ctx.auditReview = false; drawScanFoot(ctx);
          button(ctx.result, 'Correct this scan').click();
          same(ctx.pending, [{name: 'Forest', quantity: 1}]);
          assert.equal(ctx.unsure.length, 1);
          ctx.name.value = 'Island';
          api = async () => ({name: 'Island', printings: [
            {set: 'fdn', collector_number: '3', finishes: ['nonfoil']},
            {set: 'eld', collector_number: '4', finishes: ['nonfoil']} ]});
          await findScanName(ctx);
          button(ctx.result, 'Island').click();
          assert.equal(ctx.unsure.length, 0);
          same(ctx.pending, [{name: 'Forest', quantity: 1}, {name: 'Island', quantity: 1}]);
          const dfc = {proposals: [proposal('Day // Night', 'mid', '21', 'name and number',
            {canonical_name: 'Day // Night'})]};
          assert.equal(drawScanResult(ctx, dfc), 'added');
          assert.equal(ctx.pending[2].name, 'Day // Night');
        """)

    def test_deck_refuses_fuzzy_name_number_only_and_conflicts_beyond_display_limit(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const base = {read: {name: 'Forest', name_exact: false}, proposals: [proposal('Forest', 'fdn', '1', 'name')]};
          assert.equal(drawScanResult(ctx, base), 'review');
          assert.equal(drawScanResult(ctx, {proposals: [proposal('Forest', 'eld', '4', 'number')]}), 'review');
          const many = Array.from({length: 12}, (_, i) => proposal('Forest', 'eld', String(i), 'name'));
          many.push(proposal('Island', 'fdn', '1', 'number'));
          assert.equal(drawScanResult(ctx, {read: {name: 'Forest', name_exact: true}, proposals: many}), 'review');
          same(ctx.pending, []);
          assert.equal(ctx.result.querySelectorAll('.col-scan-pick').length, 2);
          button(ctx.result, 'Island').click();
          same(ctx.pending, [{name: 'Island', quantity: 1}]);
          assert.equal(ctx.unsure.length, 2);
        """)

    def test_choose_printing_for_one_counted_copy_from_similar_art_or_the_full_picker(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const cardName = 'Forest';
          const forest = {read: {name: cardName, name_exact: true}, proposals: [
            proposal(cardName, 'abc', '9', 'name', {similar_art: true, finishes: ['nonfoil', 'foil']}),
            proposal(cardName, 'xyz', '8', 'name', {similar_art: true, finishes: ['nonfoil']})]};
          drawScanResult(ctx, forest); drawScanResult(ctx, forest);
          const compare = ctx.result.querySelector('details');
          compare.open = true; compare.setAttribute('open', ''); compare.fire('toggle');
          ctx.result.querySelector('[aria-label="ABC 9 Foil"]').click();
          same(ctx.pending[0].printingSuggestions, [{set:'abc', collector_number:'9', finish:'foil', quantity:1}]);
          pickPrinting = async (name, opts) => {
            assert.equal(name, cardName); assert.equal(opts.current.finish, 'foil');
            return {set:'xyz', number:'8', finish:'nonfoil'};
          };
          button(ctx.result, 'Choose printing').click(); await flush();
          assert.equal(ctx.pending[0].quantity, 2);
          same(ctx.pending[0].printingSuggestions, [{set:'xyz', collector_number:'8', finish:'nonfoil', quantity:1}]);
          button(ctx.result, 'Correct this scan').click();
          assert.equal(ctx.pending[0].quantity, 1); same(ctx.pending[0].printingSuggestions, []);
          assert.equal(ctx.unsure.length, 1);
        """)

    def test_printing_picker_cannot_apply_to_a_different_scan_or_viewer(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const forest = {read: {name: 'Forest', name_exact: true}, proposals: [proposal('Forest','abc','9','name')]};
          drawScanResult(ctx, forest);
          let resolve; pickPrinting = () => new Promise(r => { resolve = r; });
          button(ctx.result, 'Choose printing').click();
          current = false;
          resolve({set:'abc', number:'9', finish:'foil'}); await flush();
          same(ctx.pending, [{name:'Forest', quantity:1}]);
          current = true;
          button(ctx.result, 'Choose printing').click();
          drawScanResult(ctx, forest);
          resolve({set:'abc', number:'9', finish:'foil'}); await flush();
          same(ctx.pending, [{name:'Forest', quantity:2}]);
        """)

    def test_deck_carries_only_observed_printing_suggestions_with_the_name_count(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'deck'});
          const elves = 'Llanowar Elves';
          const confirmed = (set, number, finish, finishes, foil = false) => ({
            read: {name: elves, name_exact: true, sets: [set.toUpperCase()], numbers: [number], foil},
            proposals: [proposal(elves, set, number, 'name and number', {finish, finishes})],
          });
          const foundation = confirmed('fdn', '227', 'nonfoil', ['nonfoil', 'foil']);
          const modern = confirmed('m19', '314', 'foil', ['nonfoil', 'foil'], true);
          const suggestion = (set, collector_number, finish) => ({set, collector_number, finish, quantity: 1});
          const fdn = suggestion('fdn', '227', '');
          const m19 = suggestion('m19', '314', 'foil');
          assert.equal(drawScanResult(ctx, foundation), 'added');
          // An exact title and collector number can identify the name when the set wasn't read.
          const noSet = {...modern, read: {...modern.read, sets: []}};
          assert.equal(drawScanResult(ctx, noSet), 'added');
          assert.equal(drawScanResult(ctx, modern), 'added');
          foot(ctx, 'finish').click();
          same(results[0].cards, [{name: elves, quantity: 3, printingSuggestions: [fdn, m19]}]);
          ctx.auditReview = false; drawScanFoot(ctx);
          button(ctx.result, 'Correct this scan').click();
          same(ctx.pending, [{name: elves, quantity: 2, printingSuggestions: [fdn]}]);
          api = async () => ({name: elves, printings: [
            {set: 'm19', collector_number: '314', finishes: ['nonfoil', 'foil']} ]});
          ctx.name.value = elves;
          await findScanName(ctx);
          button(ctx.result, elves).click();
          const count = pick(ctx, 'Copies of ' + elves);
          count.value = '4'; count.fire('change');
          foot(ctx, 'finish').click();
          same(results[1].cards, [{name: elves, quantity: 4, printingSuggestions: [fdn]}]);
          same(results[0].cards, [{name: elves, quantity: 3, printingSuggestions: [fdn, m19]}]);
        """)

    def test_section_retains_canonical_names_and_printing_choices_across_report(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'section'});
          const raw = 'Forest // Forest';
          const first = proposal(raw, 'rex', '1', 'name and number', {canonical_name: 'Forest', finishes: ['nonfoil']});
          const second = proposal(raw, 'a25', '2', 'name', {canonical_name: 'Forest'});
          drawScanResult(ctx, {proposals: [first, second]});
          foot(ctx, 'finish').click();
          assert.equal(results[0].cards[0].canonical_name, 'Forest');
          assert.equal(results[0].cards[0].name, raw);
          ctx.auditReview = false; drawScanFoot(ctx);
          ctx.result.querySelector('.col-scan-pick').click();
          assert.equal(ctx.pending[0].set, 'a25');
          assert.equal(ctx.pending[0].canonical_name, 'Forest');
          drawScanResult(ctx, {read: {name: 'Forest', name_exact: true}, proposals: [{...first, how: 'name'}, second]});
          assert.equal(ctx.unsure.length, 1);
        """)

    def test_section_confirms_treatment_and_preserves_deferred_physical_choice(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'section'});
          const read = {name:'Forest', name_exact:true, numbers:['1'], sets:['rex']};
          const forest = {read, proposals:[proposal('Forest','rex','1','name and number',
            {finishes:['nonfoil','foil','etched']})]};
          assert.equal(ctx.stackFinish.value, '');
          assert.equal(drawScanResult(ctx, forest, 'Live card 1'), 'review');
          assert(ctx.message.textContent.includes('Choose its finish'));
          assert.equal(ctx.result.querySelectorAll('.col-scan-pick').length, 3);
          assert.equal(ctx.pending.length, 0);
          ctx.stackFinish.value = 'nonfoil';
          assert.equal(drawScanResult(ctx, forest, 'Live card 2'), 'added');
          assert.equal(drawScanResult(ctx, {...forest, read:{...read, foil:true}}, 'Live card 3'), 'added');
          const other = {...forest.proposals[0], set:'abc', finishes:['etched']};
          assert.equal(drawScanResult(ctx, {read, proposals:[other]}, 'Live card 4'), 'added');
          const chooseEtched = ctx.checkList.querySelectorAll('.col-scan-pick').find(p => p.textContent.includes('Etched'));
          assert(chooseEtched, 'The earlier mixed-stack card keeps all its choices');
          chooseEtched.click(); chooseEtched.click();
          same(ctx.pending.map(p => [p.set,p.finish,p.quantity]),
            [['rex','nonfoil',1], ['rex','foil',1], ['abc','etched',1], ['rex','etched',1]]);
          assert.equal(ctx.unsure.length, 0);
        """)

    def test_section_name_lookup_uses_the_finish_from_when_the_card_was_captured(self):
        self.run_js("""
          const ctx = openAuditScan({...target, mode: 'section'});
          const printings = [{set:'fdn', collector_number:'227', finishes:['nonfoil','foil']}];
          api = async () => ({name:'Llanowar Elves', printings});
          drawScanResult(ctx, {proposals:[]}, 'Photo 1');
          ctx.stackFinish.value = 'foil';
          ctx.name.value = 'Llanowar Elves'; await findScanName(ctx);
          const choices = ctx.result.querySelectorAll('.col-scan-pick');
          assert.equal(choices.length, 2);
          choices.find(p => p.textContent.includes('Non-foil')).click();
          ctx.name.value = 'Llanowar Elves'; await findScanName(ctx);
          assert.equal(ctx.result.querySelectorAll('.col-scan-pick').length, 1);
          ctx.result.querySelector('.col-scan-pick').click();
          same(ctx.pending.map(p => [p.finish,p.quantity]), [['nonfoil',1], ['foil',1]]);
        """)
