"""The Sleeves & boxes page and the kit picker, in the complete page's real script order.

Uses test_feature_ui's runner (its FeatureUiTests.run_js, with the packing plan's tick double)
and an event/DOM double, not a browser or real inventory writes.
"""
import unittest
from decklab.tests import test_feature_ui as feature_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class AccessoriesUiTests(unittest.TestCase):
    run_js = feature_ui.FeatureUiTests.run_js

    # The Accessories page's data, as GET /api/accessories gives it, and helpers for its scenarios.
    ACCESSORIES = """
      const settle = async () => { for (let i = 0; i < 30; i++) await null; };
      const sheets = () => document.body.querySelectorAll('dialog');
      const button = (root, text) => root.querySelectorAll('button').find(b => b.textContent === text);
      state.profile = {id:'matt',name:'Matt',plays_as:'user'}; state.profiles=[state.profile];
      document.body.append(el('p', {id: 'toast'}));
      const otterSleeves = {id:'ds-black',kind:'sleeves',brand:'Dragon Shield',name:'Matte',colour:'black',quantity:60,
        image:'',image_url:null,link:'',image_source:'',notes:'',label:'Dragon Shield Matte (black)',
        used_by:[{holder:'casual/izzet-otters',title:'Izzet Otters',kind:'deck',need:75}],short:15};
      const box = {id:'ug-boulder',kind:'deck_box',brand:'Ultimate Guard',name:'Boulder 100+',colour:'',quantity:2,
        image:'',image_url:null,link:'',image_source:'',notes:'',label:'Ultimate Guard Boulder 100+',used_by:[],short:0};
      const data = {sha256:'a'.repeat(64),exists:true,items:[otterSleeves,box],problems:[],
        products:[{file:'la.csv',holder:'product/la',title:'Lightning Aggro',need:75,holder_sha256:'b'.repeat(64),
          sleeves:{value:'red',id:null,state:'text',label:'red'},deck_box:null}],
        holders_options:[{id:'casual/izzet-otters',title:'Izzet Otters',kind:'deck',need:75,sleeves:'ds-black',
          deck_box:null,holder_sha256:'c'.repeat(64),status:'built'},{id:'casual/gruul',title:'Gruul',kind:'deck',need:60,
          sleeves:null,deck_box:null,holder_sha256:'d'.repeat(64)},{id:'casual/slow-build',title:'Slow Build',kind:'deck',
          need:61,sleeves:null,deck_box:null,holder_sha256:'e'.repeat(64),status:'building'}]};
    """

    def test_accessories_page_draws_and_goes_busy(self):
        # WP9: click to edit (no Edit/Remove pair on every tile), no "Not in use" chip, a dashed slot for nothing
        # chosen, the built decks without sleeves, and a product's sleeves and box chosen with Choose….
        self.run_js(self.ACCESSORIES + """
          clear(main);
          const view = drawAccessories(data, routeToken);
          const text = main.textContent;
          for (const words of ['60 sleeves', 'Izzet Otters', '15 sleeves short', '2 boxes',
                               'Products kept intact', 'Lightning Aggro', 'None chosen',
                               'Decks missing kit (2)', 'Gruul']) {
            assert(text.includes(words), words);
          }
          const issues = main.querySelector('.acc-missing-kit');
          const products = main.querySelector('.acc-products');
          assert(issues.matches('details'));
          assert.equal(issues.getAttribute('open'), null);
          assert.equal(products.getAttribute('open'), null);
          assert.equal(issues.querySelector('summary').textContent, 'Decks missing kit (2)');
          const parts = Array.from(view.root.children);
          assert(parts.indexOf(main.querySelector('.acc-filter')) < parts.indexOf(view.lists));
          assert(parts.indexOf(view.lists) < parts.indexOf(view.products));
          issues.open = true;
          // A deck being built may have no sleeves yet, so it isn't nagged (Gruul's option has no status: a built deck's).
          assert(!issues.textContent.includes('Slow Build'));
          // Unused is the usual case, so it has no chip.
          for (const words of ['Free', 'Not in use', '“red” (not in the list)']) assert(!text.includes(words), words);
          const labelled = (label) => main.querySelectorAll('button').find(b => b.getAttribute('aria-label') === label);
          assert(labelled('Choose a deck box for Izzet Otters'));
          assert(!labelled('Choose sleeves for Izzet Otters'));
          assert.equal(main.querySelectorAll('button').filter(b => b.textContent === 'Remove').length, 0);
          assert(labelled('Edit Dragon Shield Matte'));
          // The sleeves in use: the deck a chip linking to it.
          assert(main.querySelectorAll('a').find(a => a.textContent === 'Izzet Otters'));
          // No select saves on change any more.
          assert.equal(main.querySelectorAll('select').length, 0);
          assert(products.querySelector('.acc-slot-none'));
          setAccessoriesBusy(view, true);
          assert.equal(view.root.getAttribute('aria-busy'), 'true');
          assert(view.root.querySelectorAll('.acc-mutate').every(c => c.disabled));
          setAccessoriesBusy(view, false);
          // The filter shows one kind.
          button(main, 'Deck boxes').click();
          assert.equal(main.querySelector('.acc-missing-kit').getAttribute('open'), '');
          assert(!main.textContent.includes('60 sleeves · black')); assert(main.textContent.includes('2 boxes'));
          // Remove sits at the bottom of the sheet, disabled with the reason while a deck uses it.
          button(main, 'All').click();
          labelled('Edit Dragon Shield Matte').click();
          let sheet = sheets()[0];
          const remove = sheet.querySelector('[data-action="remove"]');
          assert.equal(remove.disabled, true); assert(remove.getAttribute('aria-describedby'));
          assert(sheet.textContent.includes("In use, so it can't be removed"));
          sheet.querySelector('.sheet-close').click();
          labelled('Edit Ultimate Guard Boulder 100+').click();
          sheet = sheets()[0];
          assert.equal(sheet.querySelector('[data-action="remove"]').disabled, false);
          sheet.querySelector('.sheet-close').click();
          // Choosing a product's deck box opens the kit picker; its pick assigns with status.csv's sha.
          let sent = null;
          api = async () => data;
          apiWrite = async (path, body) => { sent = {path, body}; return {data, holder: {}, warnings: []}; };
          labelled('Choose a deck box for Lightning Aggro').click(); await settle();
          const picker = sheets()[0]; assert(picker.textContent.includes('Choose deck box for Lightning Aggro'));
          picker.querySelectorAll('button').find(b => b.textContent.includes('Ultimate Guard Boulder 100+')).click();
          await settle();
          same(sent, {path: '/api/accessories/assign', body: {holder: 'product/la', field: 'deck_box', id: 'ug-boulder',
            holder_sha256: 'b'.repeat(64)}});
          // A built deck without sleeves: Choose… opens the picker for its sleeves.
          labelled('Choose sleeves for Gruul').click(); await settle();
          assert(sheets()[0].textContent.includes('Choose sleeves for Gruul'));
          sheets()[0].querySelector('.sheet-close').click();
          // A read-only visitor: a tile opens the item's details (notes, shop link, who uses it), with nothing to save.
          const realMay = mayDo;
          mayDo = () => false;
          clear(main);
          drawAccessories({...data, items: [{...otterSleeves, notes: 'Bought at the shop', link: 'https://shop.example/p/1'}, box]}, routeToken);
          mayDo = realMay;
          main.querySelectorAll('button').find(b => b.getAttribute('aria-label') === 'Dragon Shield Matte: details').click();
          const details = sheets()[0];
          assert(details.textContent.includes('Bought at the shop'));
          assert(details.textContent.includes('Shop page'));
          assert(details.textContent.includes('Izzet Otters'));
          assert.equal(details.querySelector('[data-action="save"]'), null);
          assert.equal(details.querySelector('[data-action="remove"]'), null);
        """)

    def test_directly_opened_deck_choices_follow_the_returned_permission(self):
        self.run_js(self.ACCESSORIES + """
          state.may = {accessories: true, see_accessories: true};
          state.library = null;
          for (const editable of [true, false]) {
            clear(main);
            drawAccessories({...data, holders_options: [{...data.holders_options[1], editable}]}, routeToken);
            const issues = main.querySelector('.acc-missing-kit');
            assert(issues.querySelector('a'));
            assert.equal(Boolean(issues.querySelector('button')), editable);
          }
        """)

    def test_tiles_request_thumbnails_and_open_the_original_with_the_same_crop(self):
        self.run_js(self.ACCESSORIES + """
          state.remote = false;
          const original = '/accessory-img/portrait.png?v=0123abcd';
          const crop = '0.1,0.2,0.5,0.6';
          const photo = {...otterSleeves, owner: 'matt', image: 'portrait.png', crop, image_url: `${original}#crop=${crop}`};
          for (const editable of [true, false]) {
            clear(main);
            drawAccessories({...data, items: [{...photo, editable}]}, routeToken);
            const tile = main.querySelector('.acc-tile');
            const thumb = tile.querySelector('img');
            assert.equal(thumb.getAttribute('src'), `${original}&size=thumb&viewer=matt`);
            assert(tile.querySelector('.acc-crop'));
            assert.equal(thumb.style.left, '-20%');
            tile.click();
            const sheet = sheets()[0];
            const full = sheet.querySelector('img');
            assert.equal(full.getAttribute('src'), `${original}&viewer=matt`);
            assert(sheet.querySelector('.acc-crop'));
            assert.equal(full.style.left, thumb.style.left);
            sheet.querySelector('.sheet-close').click();
          }
          state.remote = true;
          clear(main);
          drawAccessories({...data, items: [{...photo, editable: false}]}, routeToken);
          assert.equal(main.querySelector('.acc-tile').querySelector('img').getAttribute('src'), `${original}&size=thumb`);
        """)

    def test_picker_uses_current_holder_rights_and_only_loads_the_library_for_older_answers(self):
        self.run_js(self.ACCESSORIES + """
          const reads = [];
          let current = {...data, holders_options: data.holders_options.map(o => ({...o, editable: true}))};
          api = async path => { reads.push(path); return path === '/api/accessories' ? current : {decks: []}; };
          const open = () => kitPicker({holder: 'casual/gruul', field:'sleeves'});
          state.library = null;
          let sheet = open(); await settle();
          same(reads, ['/api/accessories']);
          assert(sheet.dialog.textContent.includes('Dragon Shield Matte'));
          sheet.close();
          current.holders_options[1].editable = false;
          sheet = open(); await settle();
          assert(sheet.dialog.textContent.includes('no longer change'));
          assert.equal(sheet.dialog.querySelector('.acc-pick-tile'), null);
          sheet.close();
          current = {...current, holders_options: []};
          sheet = open(); await settle();
          assert.equal(sheet.dialog.querySelector('.acc-pick-tile'), null);
          sheet.close();
          reads.length = 0; current = data;
          sheet = open(); await settle();
          same(reads, ['/api/accessories', '/api/decks']);
          assert(sheet.dialog.querySelector('.acc-pick-tile'));
          sheet.close();
        """)

    def test_picker_prioritizes_boxes_that_fit_and_keeps_moves_and_clear_available(self):
        self.run_js(self.ACCESSORIES + """
          const chosen = {...box, id:'chosen', label:'Chosen box', capacity:75};
          const fitting = {...box, id:'fitting', label:'Ready box', capacity:100};
          const small = {...box, id:'small', label:'Small box', capacity:40};
          const taken = {...box, id:'taken', label:'Taken box', capacity:100, quantity:1,
            used_by:[{holder:'casual/izzet-otters',title:'Izzet Otters',kind:'deck',need:75}]};
          data.holders_options[1].deck_box = chosen.id;
          data.items = [small, fitting, taken, chosen];
          api = async () => data;
          let write;
          apiWrite = async (path, body) => { write = {path, body}; return {data}; };
          const sheet = kitPicker({holder:'casual/gruul', field:'deck_box'});
          await settle();
          const primary = sheet.dialog.querySelector('ul[aria-label="Deck box"]');
          same(primary.querySelectorAll('.acc-pick-tile').map(tile => tile.querySelector('strong').textContent),
            ['Chosen box', 'Ready box']);
          const more = sheet.dialog.querySelector('.acc-pick-other');
          assert.equal(more.getAttribute('open'), null);
          assert(more.textContent.includes('Box too small'));
          assert(more.textContent.includes('Requires moving a box'));
          button(sheet.dialog, 'Clear deck box').click(); await settle();
          same(write, {path:'/api/accessories/assign', body:{holder:'casual/gruul', field:'deck_box', id:null,
            holder_sha256:'d'.repeat(64)}});
          data.holders_options[1].deck_box = null;
          const afterClear = kitPicker({holder:'casual/gruul', field:'deck_box'});
          await settle();
          const remaining = afterClear.dialog.querySelector('.acc-pick-other');
          remaining.open = true;
          remaining.querySelectorAll('.acc-pick-tile').find(tile => tile.textContent.includes('Taken box')).click();
          await settle();
          button(sheets()[1], 'Move it here').click(); await settle();
          same(write, {path:'/api/accessories/assign', body:{holder:'casual/gruul', field:'deck_box', id:'taken',
            holder_sha256:'d'.repeat(64), move_from:'casual/izzet-otters'}});
        """)

    def test_saved_accessory_with_unavailable_list_refreshes_without_resending(self):
        self.run_js(self.ACCESSORIES + """
          const view = drawAccessories(data, routeToken), calls = [];
          const answer = {saved:true, changed_id:'item', data:null, warnings:['Saved, but the list could not be reloaded.']};
          api = async path => { calls.push(path); return data; };
          apiWrite = async () => { throw Error('Unexpected write'); };
          accShow(view, null, 'Item added.', answer.warnings);
          assert(view.message.textContent.includes('Item added.'));
          assert(view.message.textContent.includes(answer.warnings[0]));
          button(view.message, 'Refresh accessories').click(); await settle();
          assert(view.message.textContent.includes('up to date'));
          same(calls, ['/api/accessories']);
          let added;
          openAccessorySheet = opts => { added = opts.onSaved; };
          const sheet = kitPicker({holder:'casual/gruul', field:'sleeves'});
          await settle(); sheet.dialog.querySelector('.acc-pick-add').click();
          added(answer, 'Item added.');
          assert.equal(sheet.dialog.querySelector('.acc-pick-add'), null);
          assert(sheet.dialog.textContent.includes('Item added.'));
          button(sheet.dialog, 'Refresh accessories').click(); await settle();
          assert(sheet.dialog.querySelector('.acc-pick-add'));
          assert(!sheet.dialog.textContent.includes('Refresh the list to choose it'));
          sheet.close();
        """)

    def test_accessory_edit_conflict_reapplies_onto_the_latest(self):
        self.run_js(self.ACCESSORIES + """
          clear(main);
          drawAccessories(data, routeToken);
          main.querySelectorAll('button').find(b => b.getAttribute('aria-label') === 'Edit Dragon Shield Matte').click();
          const sheet = sheets()[0]; assert(sheet);
          const name = sheet.querySelectorAll('input').find(i => i.id && i.id.startsWith('acc-name'));
          assert.equal(name.value, 'Matte'); name.value = 'Matte Dual';
          const theirs = {...otterSleeves, colour: 'jet black', quantity: 100};
          const latest = {...data, sha256: 'e'.repeat(64), items: [theirs, box]};
          const bodies = [];
          apiWrite = async (path, body) => {
            bodies.push(body);
            if (bodies.length === 1) throw new ApiError(409, 'User1 saved it in Deck Lab at 7:42 pm.',
              {conflict: {reason: 'changed', by: 'User1', when: new Date().toISOString()}, latest});
            return {saved: true, changed_id: 'ds-black', data: latest, warnings: []};
          };
          sheet.querySelector('[data-action="save"]').click(); await settle();
          assert.equal(bodies[0].action, 'edit'); assert.equal(bodies[0].image, null);
          assert(!('owner' in bodies[0].row)); assert(!('owner' in bodies[0].base));
          assert(sheet.textContent.includes('User1 changed the accessories list'));
          assert(sheet.textContent.includes('Nothing was saved'));
          button(sheet, 'Load the latest and re-apply my changes').click(); await settle();
          const again = bodies[1];
          assert.equal(again.sha256, 'e'.repeat(64));
          assert.equal(again.row.name, 'Matte Dual');          // mine
          assert.equal(again.row.colour, 'jet black');         // theirs
          assert.equal(again.row.quantity, 100);
          assert.equal(again.image, 'keep');
          assert.equal(sheets().length, 0);
          assert(main.textContent.includes('Dragon Shield Matte Dual saved.'));
        """)

    def test_catalogue_keeps_open_playmats_and_focus_after_refresh(self):
        self.run_js(self.ACCESSORIES + """
          clear(main);
          const mat = {...box, id:'blue-mat', kind:'playmat', name:'Blue playmat'};
          const catalogue = {...data, items:[...data.items, mat]};
          const view = drawAccessories(catalogue, routeToken);
          const playmats = () => view.lists.querySelector('details[aria-labelledby="acc-playmat-title"]');
          playmats().open = true;
          playmats().querySelector('summary').focus();
          api = async () => catalogue;
          await refreshAccessories(view);
          assert.equal(playmats().getAttribute('open'), '');
          assert.equal(document.activeElement, playmats().querySelector('summary'));
          button(view.root, 'Deck boxes').click();
          assert(!playmats());
          button(view.root, 'All').click();
          assert.equal(playmats().getAttribute('open'), '');
        """)

    def test_accessory_save_keeps_the_form_open_and_restores_focus_after_rejection(self):
        self.run_js(self.ACCESSORIES + """
          let rejectWrite, completeWrite, calls = 0, shown;
          apiWrite = () => new Promise((resolve, reject) => { calls++; completeWrite = resolve; rejectWrite = reject; });
          const sheet = openAccessorySheet({row: otterSleeves, sha256: data.sha256,
            onSaved: answer => { shown = answer; }});
          const save = sheet.foot.querySelector('[data-action="save"]');
          const quantity = sheet.body.querySelector('[type="number"]');
          const pack = sheet.body.querySelector('.acc-pack');
          save.focus(); save.click();
          const form = sheet.body.querySelector('form');
          assert.equal(form.getAttribute('aria-busy'), 'true');
          assert(quantity.disabled); assert(pack.disabled); assert(save.disabled);
          sheet.dialog.querySelector('.sheet-close').click();
          assert(sheet.dialog.fire('cancel').defaultPrevented);
          sheet.dismiss();
          assert(!sheet.closed); assert.equal(calls, 1);
          rejectWrite(new ApiError(400, 'Check the quantity.')); await settle();
          assert(!sheet.closed); assert(!quantity.disabled); assert(!pack.disabled);
          assert(sheet.body.textContent.includes('Check the quantity.'));
          assert.equal(document.activeElement, save);
          save.click();
          const answer = {saved: true, changed_id: otterSleeves.id, data, warnings: []};
          completeWrite(answer); await settle();
          assert(sheet.closed); assert.equal(shown, answer); assert.equal(calls, 2);
        """)

    def test_accessory_link_validation_reveals_the_field(self):
        self.run_js(self.ACCESSORIES + """
          const sheet = openAccessorySheet({row: otterSleeves, sha256: data.sha256});
          const details = sheet.body.querySelector('.acc-photo-settings');
          const link = details.querySelector('[type="url"]');
          apiWrite = () => { assert.fail('An invalid link must not be saved'); };
          link.value = 'broken link';
          sheet.foot.querySelector('[data-action="save"]').click();
          assert(details.open); assert.equal(document.activeElement, link);
          assert(sheet.body.textContent.includes('The link must be a web address'));
        """)

    def test_unconfirmed_accessory_add_checks_the_catalogue_before_retrying(self):
        self.run_js(self.ACCESSORIES + """
          clear(main);
          const view = drawAccessories(data, routeToken);
          addAccessory(view);
          const sheet = sheets()[0];
          const form = sheet.querySelector('form');
          const name = form.querySelector('.acc-field-name').querySelector('input');
          name.value = 'Blue sleeves';
          form.querySelector('[type="number"]').value = '100';
          const added = {...otterSleeves, id:'blue-sleeves', brand:'', name:name.value,
            quantity:100, used_by:[]};
          const committed = {...data, sha256:'b'.repeat(64), items:[...data.items, added]};
          let writes = 0, reads = 0;
          apiWrite = async () => {
            if (++writes === 1) throw new ApiError(0, 'Connection lost');
            throw new ApiError(409, 'Accessories changed.', {latest:committed});
          };
          api = async path => { assert.equal(path, '/api/accessories'); return ++reads === 1 ? data : committed; };
          sheet.querySelector('[data-action="save"]').click(); await settle();
          assert(sheet.textContent.includes('The save could not be confirmed'));
          form.fire('submit'); await settle(); assert.equal(writes, 1);
          button(sheet, 'Check latest accessories').click(); await settle();
          assert.equal(name.value, added.name);
          sheet.querySelector('[data-action="save"]').click(); await settle();
          assert.equal(writes, 2);
          assert(!button(sheet, 'Load the latest and re-apply my changes'));
          button(sheet, 'Check latest accessories').click(); await settle();
          button(sheet, 'Open current accessories').click(); await settle();
          assert.equal(sheets().length, 0); assert.equal(writes, 2);
          assert(view.root.textContent.includes(added.name));
        """)

    def test_first_accessory_can_be_retried_after_checking_an_empty_catalogue(self):
        self.run_js(self.ACCESSORIES + """
          clear(main);
          const empty = {...data, sha256: null, exists: false, items: []};
          const view = drawAccessories(empty, routeToken);
          addAccessory(view);
          const sheet = sheets()[0];
          const name = sheet.querySelector('.acc-field-name').querySelector('input');
          name.value = 'First sleeves';
          sheet.querySelector('[type="number"]').value = '100';
          const first = {...otterSleeves, id: 'first-sleeves', name: name.value, label: name.value};
          const saved = {...empty, sha256: 'c'.repeat(64), exists: true, items: [first]};
          let writes = 0;
          apiWrite = async (_path, body) => {
            assert.equal(body.sha256, null);
            assert.equal(body.row.name, first.name);
            if (++writes === 1) throw new ApiError(0, 'Connection lost');
            return {saved: true, changed_id: first.id, data: saved, warnings: []};
          };
          api = async () => empty;
          sheet.querySelector('[data-action="save"]').click(); await settle();
          button(sheet, 'Check latest accessories').click(); await settle();
          assert.equal(writes, 1);
          assert.equal(name.value, first.name);
          sheet.querySelector('[data-action="save"]').click(); await settle();
          assert.equal(sheets().length, 0);
          assert.equal(writes, 2);
          assert(view.root.textContent.includes(first.name));
        """)

    def test_add_from_one_kit_kind_keeps_the_kind_fixed(self):
        self.run_js(self.ACCESSORIES + """
          const sheet = openAccessorySheet({kind: 'deck_box', lockKind: true, sha256: data.sha256});
          const kind = sheet.body.querySelector('select');
          assert.equal(kind.value, 'deck_box'); assert(kind.disabled);
          sheet.close();
          const catalogue = openAccessorySheet({kind: 'deck_box', sha256: data.sha256});
          assert(!catalogue.body.querySelector('select').disabled);
        """)

    def test_accessory_conflict_clash_and_removed_row(self):
        self.run_js(self.ACCESSORIES + """
          const out = rebaseAccessory({...accBase(otterSleeves), name: 'Mine'}, accBase(otterSleeves),
            {...accBase(otterSleeves), name: 'Theirs', notes: 'n'});
          assert.equal(out.row.name, 'Mine'); assert.equal(out.row.notes, 'n');
          same(out.clashes, [{key: 'name', mine: 'Mine', theirs: 'Theirs'}]);
          // Removing a row someone else removed first: "Already removed", and the latest list shows.
          clear(main);
          const view = drawAccessories(data, routeToken);
          const latest = {...data, sha256: 'f'.repeat(64), items: [otterSleeves]};
          apiWrite = async () => { throw new ApiError(409, 'Changed.', {conflict: {reason: 'deleted'}, latest}); };
          const done = removeAccessory(view, box); await settle();
          button(sheets()[0], 'Remove').click(); await done;
          assert(main.textContent.includes('Already removed.'));
          assert(!main.textContent.includes('2 boxes'));
        """)

    def test_kit_picker_shares_or_moves_sleeves_and_kit_chip_words(self):
        self.run_js(self.ACCESSORIES + """
          same(kitChip({sleeves: {state: 'text', value: 'red'}}).textContent, 'Not in the accessories list');
          same(kitChip({sleeves: {state: 'linked', quantity: 60}, need: 75, short: 15, spare: 0}).textContent,
            '15 sleeves short');
          same(kitChip({sleeves: {state: 'linked', quantity: 100}, need: 75, short: 0, spare: 25}).textContent,
            '75 needed · 100 owned · 25 spare');
          assert.equal(kitChip({sleeves: null}), null);
          assert.equal(accessoryThumb({label: 'Matte', image_url: '//elsewhere/x.png'}, 32).querySelector('img'), null);
          assert(accessoryThumb({label: 'Matte', image_url: '/accessory-img/x.png?v=1'}, 96).querySelector('img'));
          api = async (path) => { assert.equal(path, '/api/accessories'); return data; };
          let sent = null, picked = null;
          apiWrite = async (path, body) => { sent = {path, body};
            return {data, holder: {}, warnings: []}; };
          const sheet = kitPicker({holder: 'casual/gruul', field: 'sleeves', need: 60, title: 'Gruul',
            onPicked: (answer) => { picked = answer; }});
          await settle();
          // E8-S20: sleeves another deck has can be shared as they are; the tile says who else uses them.
          assert(sheet.dialog.textContent.includes('Also used by Izzet Otters'));
          assert(!sheet.dialog.textContent.includes('In use'));
          assert(sheet.dialog.textContent.includes('60 needed · 60 owned'));
          const tileIn = (s) => s.dialog.querySelectorAll('button')
            .find(b => b.textContent.includes('Dragon Shield Matte (black)'));
          assert.equal(tileIn(sheet).getAttribute('data-taken'), null);
          tileIn(sheet).click(); await settle();
          let askSheet = sheets()[1]; assert(askSheet.textContent.includes('Use Dragon Shield Matte (black) here too?'));
          button(askSheet, 'Use them here too').click(); await settle();
          same(sent, {path: '/api/accessories/assign', body: {holder: 'casual/gruul', field: 'sleeves', id: 'ds-black',
            holder_sha256: 'd'.repeat(64)}});
          assert(picked); assert.equal(sheets().length, 0);
          // Move them here (E8-S08) is still offered beside sharing, for a holder the viewer can see.
          sent = null; picked = null;
          const again = kitPicker({holder: 'casual/gruul', field: 'sleeves', need: 60, title: 'Gruul',
            onPicked: (answer) => { picked = answer; }});
          await settle();
          tileIn(again).click(); await settle();
          askSheet = sheets()[1];
          button(askSheet, 'Move them here').click(); await settle();
          same(sent, {path: '/api/accessories/assign', body: {holder: 'casual/gruul', field: 'sleeves', id: 'ds-black',
            holder_sha256: 'd'.repeat(64), move_from: 'casual/izzet-otters'}});
          assert(picked); assert.equal(sheets().length, 0);
          // Only a holder the viewer can't see: still warned (Matt, 2026-10-19), named only as hers, with no move.
          sent = null;
          otterSleeves.used_by = [{holder: null, title: "one of User1's decks", kind: 'deck', need: 75}];
          const hidden = kitPicker({holder: 'casual/gruul', field: 'sleeves', need: 60, title: 'Gruul'});
          await settle();
          assert(hidden.dialog.textContent.includes("Also used by one of User1's decks"));
          tileIn(hidden).click(); await settle();
          askSheet = sheets()[1];
          assert(askSheet.textContent.includes("one of User1's decks uses these sleeves already"));
          assert.equal(button(askSheet, 'Move them here'), undefined);
          assert.equal(sent, null);
          button(askSheet, 'Cancel').click(); await settle();
          assert.equal(sent, null);
          tileIn(hidden).click(); await settle();
          button(sheets()[1], 'Use them here too').click(); await settle();
          same(sent, {path: '/api/accessories/assign', body: {holder: 'casual/gruul', field: 'sleeves', id: 'ds-black',
            holder_sha256: 'd'.repeat(64)}});
          assert.equal(sheets().length, 0);
        """)
