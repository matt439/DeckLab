"""The Collection page's "Storage setup…" (E8-S25 slice 4, storage-setup.js), over the real scripts with fixture answers."""
import json
import subprocess
import unittest

from decklab.tests.test_accounts_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


FIXTURE = SETUP + """
  const rows = [{name: 'Llanowar Elves', set: 'fdn', collector_number: '227', finish: 'nonfoil', quantity: '4',
    condition: 'NM', language: 'en', notes: ''}];
  const BOX = {id: 'box', name: 'Storage box', kind: 'box', capacity: 2400, sections: ['Row 1', 'Row 2', 'Row 3', 'Row 4'],
    order: 'colour-type', sleeved: false};
  const counted = (c, cards) => ({id: c.id, name: c.name, kind: c.kind, capacity: c.capacity, sleeved: c.sleeved, cards,
    over: c.capacity !== null && cards > c.capacity});
  const setupOf = (containers, extra = {}) => ({source: 'saved', default: containers.length ? containers[0].id : null,
    containers, elsewhere: 0, unplaced: 0, not_counted: 0, suggestions: ['Row 1'], ...extra});
  const VIEW = {space: 'home', revision: 0, ready: true, source: 'default', storage: {v: 1, default: 'box', containers: [BOX]},
    can_edit: true, kinds: ['box', 'binder', 'shelf', 'other'], orders: ['colour-type', 'set', 'name', 'none'],
    limits: {containers: 20, sections: 50, name: 40, capacity: 100000}};
  const draw = (data = {}) => { clear(main); as('matt', MAY.admin);
    return drawCollectionRows({space: 'home', sha256: 's1', rows, editable: true,
      storage_setup: setupOf([counted(BOX, 3)]), ...data}, 'home'); };
  const foot = (ctx, action) => ctx.sheet.foot.querySelector(`[data-action="${action}"]`);
  const type = (input, value, event = 'input') => { input.value = value; input.fire(event); };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class StorageSetupUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_add_a_binder_preview_then_save_with_the_revision_read(self):
        self.run_js("""
          const cv = draw();
          const gets = [];
          api = async (path) => { gets.push(path); return VIEW; };
          const ctx = await openStorageSetup(cv); await flush();
          same(gets, ['/api/storage?space=home']);
          assert.equal(ctx.edit.querySelectorAll('.storage-container').length, 1);
          assert.equal(ctx.edit.querySelector('.storage-name').value, 'Storage box');
          button(ctx.edit, 'Add a container').click();
          const names = ctx.edit.querySelectorAll('.storage-name');
          assert.equal(names.length, 2);
          type(names[1], 'Binder');
          const binder = ctx.edit.querySelectorAll('.storage-container')[1];
          type(binder.querySelector('textarea'), '3 rows');
          const inputs = binder.querySelectorAll('input');
          type(inputs[1], '360');                                    // Holds (cards)
          inputs[2].checked = true; inputs[2].fire('change');        // kept sleeved
          const writes = [];
          const after = setupOf([counted(BOX, 2), {id: 'binder', name: 'Binder', kind: 'binder', capacity: 360, sleeved: true,
            cards: 1, over: false}], {suggestions: ['Row 1', 'Row 2', 'Row 3', 'Row 4', 'Row 1']});
          const proposed = {v: 1, default: 'box', containers: [BOX, {id: 'binder', name: 'Binder', kind: 'binder', capacity: 360,
            sections: ['Row 1', 'Row 2', 'Row 3'], order: 'none', sleeved: true}]};
          apiWrite = async (path, body, method = 'POST') => { writes.push([path, body, method]);
            if (path === '/api/storage/preview') return {space: 'home', storage: proposed, now: setupOf([counted(BOX, 3)]), after,
              moves: [{from: null, to: 'Binder', locations: 2}], counts_error: null};
            return {...VIEW, revision: 1, source: 'saved', storage: proposed}; };
          foot(ctx, 'preview').click(); await flush();
          same(writes[0], ['/api/storage/preview', {space: 'home', storage: {default: 'box', containers: [
            {id: 'box', name: 'Storage box', kind: 'box', capacity: 2400, sections: ['Row 1', 'Row 2', 'Row 3', 'Row 4'],
             order: 'colour-type', sleeved: false},
            {name: 'Binder', kind: 'binder', capacity: 360, sections: ['Row 1', 'Row 2', 'Row 3'], order: 'none', sleeved: true}]}},
            'POST']);
          const review = ctx.reviewBox.textContent;
          same(ctx.reviewBox.querySelector('.storage-filing-order').querySelectorAll('li').map(li => li.textContent),
            ['Storage box · By card group, colour and mana value', 'Binder · No particular order']);
          assert(review.includes(`Storage box: about 3 of ${thousands(2400)} places`), review);
          assert(review.includes('Binder: about 1 of 360 places'), review);
          assert(review.includes('2 recorded locations would move from somewhere else to Binder.'), review);
          assert(review.includes('Cards with no location go to Storage box.'), review);
          assert(!ctx.reviewBox.hidden && ctx.edit.hidden);
          foot(ctx, 'save').click(); await flush();
          same(writes[1], ['/api/storage', {profile: 'matt', space: 'home', expect: 0, storage: proposed}, 'PUT']);
          assert(ctx.sheet.closed);
          const lines = main.querySelector('.col-storage-box').querySelectorAll('.col-storage-line').map(s => s.textContent);
          assert.equal(lines[1], 'Binder: about 1 of 360 places.');
          assert(main.querySelector('.col-message').textContent.includes('Storage setup saved.'));
        """)

    def test_a_missing_name_or_bad_capacity_stops_the_preview(self):
        self.run_js("""
          const cv = draw();
          api = async () => VIEW;
          let previews = 0;
          apiWrite = async () => { previews += 1; return {}; };
          const ctx = await openStorageSetup(cv); await flush();
          button(ctx.edit, 'Add a container').click();
          foot(ctx, 'preview').click(); await flush();
          assert(ctx.message.textContent.includes('Container 2 needs a name.'), ctx.message.textContent);
          type(ctx.edit.querySelectorAll('.storage-name')[1], 'Shelf');
          type(ctx.edit.querySelectorAll('.storage-container')[1].querySelectorAll('input')[1], '0');
          foot(ctx, 'preview').click(); await flush();
          assert(ctx.message.textContent.includes("Shelf's capacity must be a whole number of cards from 1 to"), ctx.message.textContent);
          assert.equal(previews, 0);
        """)

    def test_move_remove_and_the_default_follow_the_draft(self):
        self.run_js("""
          const cv = draw();
          api = async () => ({...VIEW, revision: 4, source: 'saved', storage: {v: 1, default: 'box', containers: [BOX,
            {id: 'binder', name: 'Binder', kind: 'binder', capacity: null, sections: [], order: 'set', sleeved: true}]}});
          const ctx = await openStorageSetup(cv); await flush();
          button(ctx.edit, 'Move down').click();
          same(ctx.edit.querySelectorAll('.storage-name').map(i => i.value), ['Storage box', 'Binder'].reverse());
          assert.equal(document.activeElement.getAttribute('aria-label'), 'Move Storage box up');
          const removes = ctx.edit.querySelectorAll('button').filter(b => b.textContent === 'Remove');
          removes[1].click();                                        // the box, now second, was the default
          same(ctx.edit.querySelectorAll('.storage-name').map(i => i.value), ['Binder']);
          assert.equal(document.activeElement.value, 'Binder');
          same(storageRecord(ctx), {default: null, containers: [{id: 'binder', name: 'Binder', kind: 'binder', capacity: null,
            sections: [], order: 'set', sleeved: true}]});
          same(storageSections('4 rows'), ['Row 1', 'Row 2', 'Row 3', 'Row 4']);
          same(storageSections(' Page 1-20 \\n\\n Page  21-40'), ['Page 1-20', 'Page 21-40']);
          button(ctx.edit, 'Remove').click();
          assert.equal(document.activeElement.textContent, 'Add a container');
        """)

    def test_a_setup_saved_meanwhile_offers_the_latest_and_saves_nothing(self):
        self.run_js("""
          const cv = draw();
          api = async () => VIEW;
          const ctx = await openStorageSetup(cv); await flush();
          const latest = {...VIEW, revision: 2, source: 'saved', storage: {v: 1, default: null, containers: []}};
          apiWrite = async (path) => {
            if (path === '/api/storage/preview') return {space: 'home', storage: VIEW.storage, now: null, after: null, moves: [],
              counts_error: "The collection couldn't be read, so the counts aren't shown."};
            throw new ApiError(409, 'The storage setup changed. Reload it before saving.', {latest}); };
          foot(ctx, 'preview').click(); await flush();
          assert(ctx.reviewBox.textContent.includes("The collection couldn't be read"));
          foot(ctx, 'save').click(); await flush();
          assert(!ctx.sheet.closed);
          assert(ctx.message.textContent.includes('changed somewhere else while this sheet was open. Nothing was saved.'));
          foot(ctx, 'latest').click(); await flush();
          assert.equal(ctx.revision, 2);
          assert.equal(ctx.edit.querySelectorAll('.storage-container').length, 0);
          assert(ctx.edit.textContent.includes('the built-in storage box is turned off once this is saved'));
        """)

    def test_dismissal_waits_for_a_storage_setup_save(self):
        self.run_js("""
          const cv = draw();
          api = async () => VIEW;
          const ctx = await openStorageSetup(cv);
          let finish;
          apiWrite = async (path) => {
            if (path === '/api/storage/preview') return {space: 'home', storage: VIEW.storage, counts_error: 'No counts'};
            return new Promise(resolve => { finish = resolve; });
          };
          foot(ctx, 'preview').click(); await flush();
          foot(ctx, 'save').click(); await flush();
          ctx.sheet.dismiss();
          assert(!ctx.sheet.closed, 'dismissing the sheet during a PUT hides its result');
          assert(ctx.sheet.dialog.querySelector('.sheet-close').disabled);
          finish({...VIEW, revision: 1, source: 'saved'}); await flush();
          assert(ctx.sheet.closed);
          assert(main.querySelector('.col-message').textContent.includes('Storage setup saved.'));
        """)

    def test_lost_save_reply_checks_the_record_before_allowing_another_write(self):
        self.run_js("""
          const cv = draw();
          let record = VIEW, gets = 0, failRead = false;
          api = async (path, options) => {
            if (path === '/api/storage?space=home') {
              gets += 1;
              if (gets > 1) assert.equal(options.wakeHop, false);
              if (failRead) throw new ApiError(503, 'Try again later');
              return record;
            }
            assert.equal(path, '/api/collection/rows?space=home');
            return {space: 'home', rows, sha256: 's1'};
          };
          const ctx = await openStorageSetup(cv);
          type(ctx.edit.querySelector('.storage-name'), 'Shelf');
          const proposed = {...VIEW.storage, containers: [{...BOX, name: 'Shelf',
            holds: {'Row 1': 'creatures', 'Row 2': 'lands'}}]};
          let writes = 0;
          apiWrite = async (path) => {
            if (path === '/api/storage/preview') return {space: 'home', storage: proposed, counts_error: 'No counts'};
            writes += 1;
            if (writes === 1) throw new ApiError(0, 'Connection closed');
            // A success response for a different record cannot confirm the changes.
            return {...VIEW, revision: 1, source: 'saved'};
          };
          foot(ctx, 'preview').click(); await flush();
          const save = foot(ctx, 'save');
          save.click(); await flush();
          assert(!ctx.sheet.closed);
          assert(!foot(ctx, 'save'), 'Save should wait until the current storage setup has been checked');
          assert(ctx.reviewBox.textContent.includes('Shelf'));
          assert(ctx.message.textContent.includes('The save could not be confirmed.'));
          assert.equal(gets, 1);
          save.click(); await flush();
          assert.equal(writes, 1);

          failRead = true;
          foot(ctx, 'check-saved').click(); await flush();
          assert.equal(gets, 2);
          assert(ctx.message.textContent.includes('Try again later'));
          assert(!foot(ctx, 'save'));
          failRead = false;
          foot(ctx, 'check-saved').click(); await flush();
          assert.equal(gets, 3);
          foot(ctx, 'back').click(); await flush();
          assert.equal(ctx.edit.querySelector('.storage-name').value, 'Shelf');
          foot(ctx, 'preview').click(); await flush();
          foot(ctx, 'save').click(); await flush();
          assert.equal(writes, 2);
          assert(!foot(ctx, 'save'), 'A mismatched response cannot re-enable Save');
          assert(!ctx.sheet.closed);

          // A committed setup can come back with object keys in a different order.
          record = {...VIEW, revision: 1, source: 'saved', storage: {
            containers: [{...BOX, name: 'Shelf', holds: {'Row 2': 'lands', 'Row 1': 'creatures'}}],
            default: 'box', v: 1,
          }};
          foot(ctx, 'check-saved').click(); await flush();
          assert.equal(gets, 4);
          assert(ctx.sheet.closed);
          assert(main.querySelector('.col-message').textContent.includes('Storage setup saved.'));
        """)

    def test_before_the_migration_and_for_a_reader_nothing_can_be_saved(self):
        self.run_js("""
          let cv = draw();
          api = async () => ({...VIEW, ready: false});
          let ctx = await openStorageSetup(cv); await flush();
          assert(ctx.message.textContent.includes("Deck Lab's database needs updating on the PC"));
          assert.equal(foot(ctx, 'preview'), null);
          ctx.sheet.close();
          cv = draw({editable: false});
          assert.equal(await openStorageSetup(cv), null);            // a reader gets no sheet
          assert.equal(main.querySelector('.col-storage-change'), null);
        """)

    def test_what_each_section_holds_for_a_colour_type_container(self):
        """E8-S25 slice 7: a "holds" choice per section, sent as holds; one group once; other orders send none."""
        self.run_js("""
          const cv = draw();
          api = async () => ({...VIEW, storage: {v: 1, default: 'box', containers: [{...BOX,
            holds: {'Row 1': 'creatures', 'Row 2': 'spells', 'Row 3': 'lands', 'Row 4': 'tokens'}}]}});
          const ctx = await openStorageSetup(cv); await flush();
          const box = ctx.edit.querySelector('.storage-holds');
          assert(!box.hidden);
          const selects = () => ctx.edit.querySelector('.storage-holds').querySelectorAll('select');
          same(selects().map(s => s.getAttribute('aria-label')), ['What Row 1 of Storage box holds', 'What Row 2 of Storage box holds',
            'What Row 3 of Storage box holds', 'What Row 4 of Storage box holds']);
          same(selects().map(s => s.querySelectorAll('option').find(o => o.getAttribute('selected') !== null).getAttribute('value')), ['creatures', 'spells', 'lands', 'tokens']);
          same(storageRecord(ctx).containers[0].holds, {'Row 1': 'creatures', 'Row 2': 'spells', 'Row 3': 'lands', 'Row 4': 'tokens'});
          type(selects()[1], '', 'change');                         // Row 2: any cards
          type(selects()[3], 'creatures', 'change');                // Row 4 now creatures too
          let previews = 0;
          apiWrite = async () => { previews += 1; return {}; };
          foot(ctx, 'preview').click(); await flush();
          assert(ctx.message.textContent.includes('Storage box has two sections holding creatures. Choose one.'), ctx.message.textContent);
          assert.equal(previews, 0);
          type(selects()[0], '', 'change');
          same(storageRecord(ctx).containers[0].holds, {'Row 3': 'lands', 'Row 4': 'creatures'});
          type(ctx.edit.querySelector('textarea'), 'Row 1\\nRow 4', 'input');
          ctx.edit.querySelector('textarea').fire('change');       // the sections change: the choices follow them
          same(selects().map(s => s.getAttribute('aria-label')), ['What Row 1 of Storage box holds', 'What Row 4 of Storage box holds']);
          same(storageRecord(ctx).containers[0].holds, {'Row 4': 'creatures'});
          const order = ctx.edit.querySelectorAll('select').find(s => s.id.includes('-order-'));
          type(order, 'set', 'change');
          assert(ctx.edit.querySelector('.storage-holds').hidden);
          assert(!Object.hasOwn(storageRecord(ctx).containers[0], 'holds'));
          type(order, 'colour-type', 'change');
          const proposed = {v: 1, default: 'box', containers: [{...BOX, sections: ['Row 1', 'Row 4'], holds: {'Row 4': 'creatures'}}]};
          apiWrite = async (path, body) => ({space: 'home', storage: proposed, now: null, after: null, moves: [], counts_error: 'x'});
          foot(ctx, 'preview').click(); await flush();
          assert(ctx.reviewBox.textContent.includes('What each section holds'), ctx.reviewBox.textContent);
          assert(ctx.reviewBox.textContent.includes('Storage box: Row 4 holds creatures'), ctx.reviewBox.textContent);
          const review = storageHoldsReview({containers: [{...BOX, sections: ['Row 3', 'Row 1'],
            holds: {'Row 1': 'lands', 'Row 3': 'creatures'}}]});
          assert(review[1].textContent.includes('Row 3 holds creatures, Row 1 holds lands'));
        """)

    def test_filing_guide_follows_each_drafts_rule_before_preview(self):
        self.run_js("""
          const cv = draw();
          const binder = {...BOX, id: 'binder', name: 'Binder', order: 'set', sections: []};
          api = async () => ({...VIEW, storage: {...VIEW.storage, containers: [BOX, binder]}});
          const ctx = await openStorageSetup(cv);
          const [boxRow, binderRow] = ctx.edit.querySelectorAll('.storage-container');
          const guide = row => row.querySelector('.storage-filing-guide');
          const visible = row => !!guide(row) && !guide(row).hidden;
          assert(visible(boxRow)); assert(!visible(binderRow));
          assert(guide(boxRow).matches('details'));
          assert.equal(guide(boxRow).querySelector('summary').textContent, 'Colour order and where artifacts go');
          const words = guide(boxRow).textContent.toLowerCase();
          for (const phrase of ['White → Blue → Black → Red → Green → Multicolour → Colourless',
            'artifact creatures', 'artifact lands', 'colour identity', 'creature tokens']) {
            assert(words.includes(phrase.toLowerCase()), phrase);
          }
          const order = row => row.querySelectorAll('select').find(s => s.id.includes('-order-'));
          type(order(boxRow), 'set', 'change'); assert(!visible(boxRow));
          type(order(binderRow), 'colour-type', 'change'); assert(visible(binderRow));
          type(order(boxRow), 'colour-type', 'change'); assert(visible(boxRow));
          assert.equal(ctx.review, null);
        """)

    def test_the_count_lines_change_opens_it(self):
        self.run_js("""
          const cv = draw();
          const gets = [];
          api = async (path) => { gets.push(path); return VIEW; };
          const change = main.querySelector('.col-storage-change');
          assert.equal(change.textContent, 'Change…');
          change.click(); await flush();
          same(gets, ['/api/storage?space=home']);
          assert(openDialog().textContent.includes('Storage setup for'));
        """)

if __name__ == "__main__":
    unittest.main()
