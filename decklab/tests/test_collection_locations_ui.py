"""Storage locations (E8-S22) and the storage box's count (E8-S19) on the Collection page and Build
decks, over the real scripts with fixture answers (no network)."""
import json
import subprocess
import unittest

from decklab.tests.test_accounts_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


FIXTURE = SETUP + """
  const original = {name: 'Llanowar Elves', set: 'fdn', collector_number: '227', finish: 'nonfoil', quantity: 4,
    condition: 'NM', language: 'en', notes: ''};
  const located = {ready: true, rows: {'fdn|227|nonfoil': 'Row 2, B'}};
  const storage = {rows: {'fdn|227|nonfoil': {held: 1, guess: false}}, error: null};
  const draw = (data = {}) => { as('matt', MAY.admin);
    return drawCollectionRows({space: 'home', sha256: 's1', rows: [original], editable: true, storage,
      locations: located, storage_box: {cards: 3, capacity: 2400, over: false, not_counted: 0}, ...data}, 'home'); };
  const sheet = async (cv) => {
    api = async () => ({name: original.name, printings: [{set: 'fdn', set_name: 'Foundations',
      collector_number: '227', finishes: ['nonfoil'], released: '2024'}]});
    const ctx = openCollectionSheet(cv, original); await flush(); return ctx;
  };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class CollectionLocationsUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_rows_show_their_location_and_the_box_count(self):
        self.run_js("""
          const cv = draw();
          assert.equal(colStorageWords(cv, original), '1 copy in decks \\u00b7 3 free \\u00b7 Row 2, B');
          const note = main.querySelector('.col-storage-box');
          assert(!note.hidden); assert(note.textContent.includes('about 3 of'), note.textContent);
          assert.equal(cv.storageSummary.textContent, 'Storage capacity');
          assert(!cv.storageDetails.hidden);
          assert(cv.storageDetails.textContent.includes('Card list counts exclude token cards.'));
          cv.rowSearch.value = 'missing'; cv.rowSearch.fire('input');
          assert.equal(colShownRows(cv).length, 0);
          assert(cv.storageDetails.contains(note)); assert(note.textContent.includes('about 3 of'));
          const full = draw({storage_box: {cards: 2500, capacity: 2400, over: true, not_counted: 2}});
          const over = main.querySelector('.col-storage-box');
          assert(over.className.includes('box-warn'));
          assert(over.textContent.includes('over capacity')); assert(over.textContent.includes('Basic lands (2 cards)'));
          assert.match(full.storageSummary.textContent, /over capacity/i);
          draw({storage_box: {cards: 2, capacity: 2400, over: false, not_counted: 0, elsewhere: 1}});
          assert(main.querySelector('.col-storage-box').textContent.includes("box's rows (1 card, such as in a binder)"));
          const unknown = draw({storage_box: null}); assert(unknown.storageDetails.hidden);
        """)

    def test_one_place_capacity_and_overflow_match_in_current_and_legacy_responses(self):
        self.run_js("""
          const box = {id: 'box', name: 'Storage box', kind: 'box', capacity: 1};
          for (const quantity of [1, 2]) {
            const container = {...box, cards: quantity, over: quantity > 1};
            for (const response of [{storage_box: container}, {storage_setup: {containers: [container], suggestions: []}}]) {
              const cv = draw({editable: false, ...response});
              assert.equal(cv.boxNote.textContent, quantity === 1 ? 'Storage box: about 1 of 1 place (free copies).'
                : 'The storage box is over capacity: about 2 cards for about 1 place.');
              assert.equal(cv.storageSummary.textContent.toLowerCase().includes('over capacity'), quantity > 1);
            }
          }
        """)

    def test_location_picker_and_concurrent_row_readers_share_the_current_answer(self):
        self.run_js("""
          const cv = draw();
          cv.rows = cv.sha256 = cv.locations = null;
          const requests = [];
          api = path => new Promise(resolve => requests.push({path, resolve}));
          const picker = colOpenSheet('Fixture location'), ctx = {cv, sheet: picker};
          picker.body.append(colLocationField(ctx, original, key => 'fixture-' + key));
          assert(ctx.location.input.disabled);
          const first = colEnsureRows(cv), second = colEnsureRows(cv);
          same(requests.map(r => r.path), ['/api/collection/rows']);
          requests[0].resolve({sha256: 'latest', rows: [original], locations: located});
          await Promise.all([first, second]); await flush();
          assert.equal(cv.sha256, 'latest'); assert.equal(cv.rows.length, 1);
          assert(!ctx.location.input.disabled); assert.equal(ctx.location.input.value, 'Row 2, B');
          assert.equal(cv.rowsPending, null);
        """)

    def test_a_late_home_rows_read_cannot_update_a_personal_collection(self):
        self.run_js("""
          const old = draw();
          let resolve;
          api = () => new Promise(done => { resolve = done; });
          const pending = colEnsureRows(old, {refresh: true});
          as('user2', MAY.user2);
          location.hash = '#/collection?space=user2&view=rows';
          const personal = drawCollectionRows({space: 'user2', sha256: 'personal', rows: [], editable: true,
            storage_setup: {containers: [{id:'binder', name:'Personal binder', cards: 0, capacity: 12}], suggestions: []}},
            'user2', ++routeToken);
          resolve({sha256: 'late-home', rows: [original], storage_box: {cards: 1000, capacity: 900, over: true}});
          await assert.rejects(pending, /collection view changed/);
          assert.equal(personal.sha256, 'personal'); assert.equal(personal.rows.length, 0);
          assert(personal.boxNote.textContent.includes('Personal binder: about 0 of 12 places'));
          assert.equal(old.sha256, 's1');
        """)

    def test_find_refresh_without_rows_invalidates_the_pending_read_and_allows_retry(self):
        self.run_js("""
          as('matt', MAY.admin); location.hash = '#/collection';
          const find = {space:'home', cards:[], total:0, page:1, pages:1};
          const cv = drawCollection(find, new URLSearchParams(), 'home', ++routeToken);
          let resolve;
          api = path => path.startsWith('/api/collection/rows') ? new Promise(done => { resolve = done; })
            : Promise.resolve(find);
          const pending = colEnsureRows(cv);
          await colLoadFind(cv, new URLSearchParams(), false);
          resolve({sha256: 'stale', rows: [original]});
          await assert.rejects(pending, /collection view changed/);
          assert.equal(cv.rows, null); assert.equal(cv.sha256, null);
          api = async () => ({sha256: 'current', rows: [original]});
          await colEnsureRows(cv); assert.equal(cv.sha256, 'current'); assert.equal(cv.rows.length, 1);
        """)

    def test_the_card_sheet_sends_a_changed_location_only(self):
        self.run_js("""
          const cv = draw(); let ctx = await sheet(cv);
          const input = ctx.location.input;
          assert.equal(input.value, 'Row 2, B'); assert(!input.disabled);
          const options = ctx.location.list.querySelectorAll('option').map(o => o.getAttribute('value'));
          same(options, ['Row 1', 'Row 2', 'Row 3', 'Row 4', 'Row 2, B']);
          const calls = [];
          apiWrite = async (path, body) => { calls.push(body);
            return {ok: true, sha256: 's2', rows: [original],
              locations: {ready: true, rows: {'fdn|227|nonfoil': body.location ?? 'Row 2, B'}}}; };
          ctx.inputs.quantity.value = '4';
          await saveCollectionSheet(ctx); await flush();
          assert.equal(calls.length, 1); assert(!Object.hasOwn(calls[0], 'location'));
          ctx = await sheet(cv);
          ctx.location.input.value = '  Binder '; ctx.location.input.fire('input');
          await saveCollectionSheet(ctx); await flush();
          assert.equal(calls[1].location, 'Binder');
          assert.equal(calls[1].expected_location, 'Row 2, B');
          assert.equal(colLocationOf(cv, original), 'Binder');
        """)

    def test_conflicting_locations_offer_a_choice_and_keep_other_edits(self):
        self.run_js("""
          for (const keepTheirs of [true, false]) {
            const cv = draw(); const ctx = await sheet(cv); const calls = [];
            ctx.location.input.value = 'Binder'; ctx.location.input.fire('input');
            ctx.inputs.notes.value = 'Check  page  3';
            const theirPlaces = {ready: true, rows: {'fdn|227|nonfoil': 'Row 4'}};
            apiWrite = async (path, body) => {
              calls.push(body);
              if (calls.length === 1) throw new ApiError(409, 'Changed elsewhere',
                {sha256: 's1', rows: [original], locations: theirPlaces});
              return {ok: true, sha256: 's2', rows: [body.row], locations: theirPlaces};
            };
            await saveCollectionSheet(ctx);
            const conflict = ctx.sheet.body.querySelector('.col-clash');
            assert(conflict.textContent.includes('Storage location'));
            assert(conflict.textContent.includes('Yours: Binder'));
            assert(conflict.textContent.includes('Theirs: Row 4'));
            if (keepTheirs) conflict.querySelectorAll('input')[1].fire('change');
            button(ctx.sheet.foot, 'Save with these choices').click(); await flush();
            assert.equal(calls.length, 2); assert.equal(calls[1].row.notes, 'Check  page  3');
            assert.equal(calls[1].location, keepTheirs ? undefined : 'Binder');
            assert.equal(calls[1].expected_location, keepTheirs ? undefined : 'Row 4');
            assert(ctx.sheet.closed);
          }
        """)

    def test_without_the_migration_the_field_is_off_and_says_why(self):
        self.run_js("""
          const cv = draw({locations: {ready: false, rows: {}}}); const ctx = await sheet(cv);
          assert(ctx.location.input.disabled);
          assert(ctx.location.hint.textContent.includes('database needs updating'));
          const calls = []; apiWrite = async (path, body) => { calls.push(body); return {ok: true, sha256: 's2', rows: [original]}; };
          ctx.inputs.quantity.value = '5'; await saveCollectionSheet(ctx); await flush();
          assert.equal(calls.length, 1); assert(!Object.hasOwn(calls[0], 'location'));
        """)

    def test_the_storage_setup_draws_one_line_per_container(self):
        self.run_js("""
          const box = {id: 'box', name: 'Storage box', kind: 'box', capacity: 2400, sleeved: false, cards: 3, over: false};
          const binder = {id: 'binder', name: 'Binder', kind: 'binder', capacity: 360, sleeved: true, cards: 310, over: false};
          // Read-only, so the line has no Change… (test_storage_setup_ui has that).
          const setup = (containers, extra = {}) => ({editable: false, storage_setup: {source: 'saved', default: 'box', containers,
            elsewhere: 0, unplaced: 0, not_counted: 0, suggestions: ['Row 1', 'Binder'], ...extra}});
          draw(setup([box]));
          let note = main.querySelector('.col-storage-box');
          assert.equal(note.textContent,
            `Storage box: about 3 of ${thousands(2400)} places (free copies).`);
          draw(setup([box, binder, {...binder, id: 'shelf', name: 'Shelf', capacity: null, cards: 12}], {elsewhere: 2}));
          note = main.querySelector('.col-storage-box');
          const lines = note.querySelectorAll('.col-storage-line').map(span => span.textContent);
          same(lines.slice(0, 3), [`Storage box: about 3 of ${thousands(2400)} places.`, 'Binder: about 310 of 360 places.',
            'Shelf: about 12 cards.']);
          assert(lines[3].includes("somewhere that isn't one of these (2 cards)"), lines[3]);
          assert(!note.className.includes('box-warn'));
          draw(setup([box, {...binder, cards: 400, over: true}]));
          note = main.querySelector('.col-storage-box');
          assert(note.className.includes('box-warn'));
          assert(note.textContent.includes('Binder is over capacity: about 400 cards for about 360 places.'));
          draw(setup([{...box, cards: 2500, over: true}], {elsewhere: 1, not_counted: 2}));
          note = main.querySelector('.col-storage-box');           // one container keeps the box's sentences
          assert(note.className.includes('box-warn'));
          assert.equal(note.textContent, `The storage box is over capacity: about ${num(2500)} cards for about ${thousands(2400)}`
            + " places. Basic lands (2 cards) aren't counted. Cards kept outside the storage box (1 card, such as in a"
            + " binder) aren't counted.");
          draw(setup([{...binder, id: 'binder2', name: 'Ultimate Guard binder'}], {unplaced: 3}));
          assert.equal(main.querySelector('.col-storage-box').textContent, 'Ultimate Guard binder: about 310 of 360 places'
            + " (free copies). Cards with no location recorded (3 cards)"
            + " aren't counted in the Ultimate Guard binder.");
          draw(setup([binder], {elsewhere: 4}));
          assert(main.querySelector('.col-storage-box').textContent.endsWith(
            "Cards kept outside the binder (4 cards) aren't counted."));
          draw(setup([])); assert(main.querySelector('.col-storage-box').hidden);
          draw(setup([{...box, cards: null}])); assert(main.querySelector('.col-storage-box').hidden);
          draw({storage_setup: {containers: 'bad'}});              // a bad answer falls back to storage_box
          assert(main.querySelector('.col-storage-box').textContent.includes('about 3 of'));
        """)

    def test_suggestions_follow_the_setup_and_a_member_gets_no_home_rows(self):
        self.run_js("""
          let cv = draw({storage_setup: {source: 'saved', default: 'binder', containers: [], elsewhere: 0, unplaced: 0,
            not_counted: 0, suggestions: ['Page 1', 'Page 2']}});
          same(colLocationChoices(cv), ['Page 1', 'Page 2', 'Row 2, B']);
          assert.equal(colLocationExample(cv), 'Such as Page 2, B or Binder');
          cv = draw({storage_setup: {source: 'none', default: null, containers: [], elsewhere: 0, unplaced: 0,
            not_counted: 0, suggestions: []}});
          same(colLocationChoices(cv), ['Row 2, B']);
          assert.equal(colLocationExample(cv), 'Such as Binder or Shelf 2');
          same(colLocationChoices({space: 'user2', locations: {rows: {}}}), []);     // an older server
          same(colLocationChoices({space: 'home', locations: {rows: {}}}), ['Row 1', 'Row 2', 'Row 3', 'Row 4']);
        """)

    def test_packing_tiles_name_where_cards_are_kept(self):
        self.run_js("""
          const view = {data: {storage_locations: {ready: true, cards: {'Llanowar Elves': ['Row 2, B', 'Binder']}}}};
          assert.equal(packLocationMeta(view, 'Llanowar Elves'), 'Row 2, B \\u00b7 Binder');
          assert.equal(packLocationMeta(view, 'Shock'), null);
          assert.equal(packLocationNote(view), null);
          const off = packLocationNote({data: {storage_locations: {ready: false, cards: {}}}});
          assert(off.textContent.includes('database needs updating'));
        """)


if __name__ == "__main__":
    unittest.main()
