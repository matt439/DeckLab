"""A collector compares a proposed edit with the current saved list and can keep it as a new idea."""
import unittest

from decklab.tests import test_editor_keyboard_ui as keyboard, test_editor_panes_ui as panes
from decklab.tests import test_quick_editor_ui as quick
from decklab.tests.test_workspace_ui import NODE


SETUP = keyboard.FIXTURE + r'''
  const openDialog = () => document.querySelector('dialog[open]');
  const clicks = (root, label) => button(root, label).click();
  const comparisonAnswer = (latest, mana = {saved:null, proposed:null}) => ({
    saved: structuredClone(latest.lists.target), sha256: latest.sha256, status: latest.fields.status, mana,
  });
  async function compare(ed, latest, mana) {
    const reads = [];
    const write = apiWrite;
    apiWrite = async (path, body) => {
      reads.push([path, body]);
      return comparisonAnswer(latest, mana);
    };
    try {
      clicks(ed.dom.bar, 'Compare lists');
      await settle();
    } finally { apiWrite = write; }
    assert.equal(JSON.stringify(reads), JSON.stringify([['/api/deck/check', {
      id:ed.id, lists:{target:sendList(ed.lists)}, compare_lists:true,
    }]]));
    const dialog = openDialog();
    assert(dialog);
    assert.equal(dialog.querySelector('h2').textContent, 'Compare lists');
    return dialog;
  }
'''


@unittest.skipUnless(NODE, 'Node.js is not installed')
class EditorProposalUiTests(unittest.TestCase):
    def run_js(self, scenario):
        panes.EditorPanesUiTests.run_js(self, SETUP + scenario)

    def test_editor_qualifies_shortages_until_the_physical_box_is_confirmed(self):
        self.run_js(r'''
          const ed = full(), panel = ed.dom.check;
          const elf = ed.lists.Deck[0];
          const row = ed.dom.lines.querySelector('[data-uid="' + elf.uid + '"]');
          function checkSupply(provisional, missing) {
            const supply = {name:elf.name, need:4, owned:4, in_use_elsewhere:[], on_the_way:0, missing};
            ed.check = {blocks:[], warnings:[], availability:{target:{
              provisional_box:provisional, totals:{missing}, rows:[supply]}}};
            drawCheck();
          }
          for (const missing of [0, 2]) {
            checkSupply(true, missing);
            assert(panel.textContent.includes('Provisional availability'));
            assert(!panel.textContent.includes('Covered'));
            assert(!panel.textContent.includes('Every card is here'));
            const badge = row.querySelector('.edit-availability');
            if (missing) {
              assert.equal(badge.textContent, '2 possibly missing');
              assert(panel.textContent.includes('2 copies possibly missing'));
            } else {
              assert.equal(badge, null);
            }
          }
          checkSupply(false, 0);
          assert(panel.textContent.includes('Every card is here or on the way'));
          assert(!panel.textContent.includes('Provisional availability'));
          assert.equal(row.querySelector('.edit-availability'), null);
        ''')

    def test_compares_the_latest_saved_quantities_and_printings_without_writes(self):
        self.run_js(r'''
          const ed = full();
          ed.lists.Deck[0].qty = 3;
          ed.lists.Deck[0].number = '228';
          ed.lists.Sideboard[0].qty = 2;
          changed({list:false});
          const latest = structuredClone(ed.view);
          latest.sha256 = 'b'.repeat(64);
          latest.lists.target.Deck[0].qty = 2; // Another device saved after this editor opened.
          const before = JSON.stringify(draftBody());
          const writes = [];
          apiWrite = async (...args) => { writes.push(args); };
          const dialog = await compare(ed, latest);
          assert(!dialog.querySelectorAll('button').some(b => b.textContent === 'Test this change'));
          assert(dialog.textContent.includes('Reload the editor to reapply your draft before testing it.'));
          const table = dialog.querySelector('table');
          assert(table);
          same(table.querySelector('thead').querySelectorAll('th').map(cell => cell.textContent),
            ['Section', 'Card', 'Saved list', 'Proposed edit']);
          const rows = table.querySelector('tbody').querySelectorAll('tr');
          assert.equal(rows.length, 2, 'Only changed lines appear');
          const elf = rows.find(row => row.textContent.includes(elves.name)).children;
          assert(elf[2].textContent.includes('2') && elf[2].textContent.includes('FDN 227'));
          assert(elf[3].textContent.includes('3') && elf[3].textContent.includes('FDN 228'));
          const side = rows.find(row => row.textContent.includes(bolt.name)).children;
          assert(side[0].textContent.toLowerCase().includes('sideboard'));
          assert(side[2].textContent.includes('1') && side[3].textContent.includes('2'));
          clicks(dialog, 'Keep editing');
          assert(!openDialog());
          assert.equal(JSON.stringify(draftBody()), before);
          same(writes, []);
        ''')

    def test_pending_comparison_does_not_reveal_cards_after_profile_changes(self):
        self.run_js(r'''
          const ed = full();
          setQty(ed.lists.Deck[0].uid, 3);
          let finish;
          apiWrite = () => new Promise(resolve => { finish = resolve; });
          clicks(ed.dom.bar, 'Compare lists');
          assert(finish);
          state.profile = state.profiles[0];
          const previous = structuredClone(ed.view);
          previous.lists.target.Sideboard = [{name:'Former viewer card', qty:1}];
          finish(comparisonAnswer(previous));
          await settle();
          assert(!openDialog()?.textContent.includes('Former viewer card'));
        ''')

    def test_same_size_swap_reports_land_source_delta(self):
        self.run_js(r'''
          const ed = full();
          setQty(ed.lists.Deck[0].uid, 3);
          addCard(bolt, 'Deck', 1);
          const sources = {W:0, U:0, B:0, R:0, G:20, C:0};
          const dialog = await compare(ed, ed.view, {
            saved:{lands:20, average:1, land_sources:sources},
            proposed:{lands:20, average:1, land_sources:{...sources, U:1}},
          });
          assert.equal(dialog.querySelector('.proposal-mana').textContent, 'Blue land sources 0 to 1');
        ''')

    def test_keyboard_focus_stays_in_the_comparison_when_replies_replace_controls(self):
        self.run_js(r'''
          const ed = full(); setQty(ed.lists.Deck[0].uid, 3);
          let finish;
          apiWrite = () => new Promise(resolve => { finish = resolve; });
          clicks(ed.dom.bar, 'Compare lists');
          const dialog = openDialog();
          button(dialog, 'Keep editing').focus();
          finish(comparisonAnswer(ed.view));
          await settle();
          assert.equal(document.activeElement, button(dialog, 'Keep editing'));
          clicks(dialog, 'Keep editing');

          apiWrite = async () => ({saved:{Deck:[{name:'Forest', qty:1}]}, sha256:ed.sha256});
          clicks(ed.dom.bar, 'Compare lists');
          await settle();
          const retryDialog = openDialog(), retry = button(retryDialog, 'Try again');
          assert(retry);
          apiWrite = () => new Promise(resolve => { finish = resolve; });
          retry.focus(); retry.click();
          assert(document.activeElement.isConnected && retryDialog.contains(document.activeElement));
          finish(comparisonAnswer(ed.view));
          await settle();
          assert.equal(document.activeElement, retryDialog.querySelector('h2'));
        ''')

    def test_quick_edit_offers_an_eligible_change_test_and_respects_creation_access(self):
        scenario = r'''
          for (const person of state.profiles) {
            const home = person.space === 'home', collector = person.role === 'admin';
            state.profile = person;
            state.may = {runs:true, deck_spaces:collector ? ['home'] : [], create:collector ? [{space:'home'}] : []};
            const ed = begin({may_save:collector}, {restoreDraft:false});
            setQty(ed.lists.Deck[0].uid, 3);
            addCard(bolt, 'Deck', 1);
            const dialog = await compare(ed, ed.view);
            const test = dialog.querySelectorAll('button').find(b => b.textContent === 'Test this change');
            assert.equal(Boolean(test), home);
            if (home) {
              assert(!test.disabled);
              assert(dialog.querySelector('.sheet-body').contains(test));
            }
            else assert(main.textContent.includes('Only its collector can save changes to this deck.'));
            assert.equal(dialog.querySelectorAll('button').some(b => b.textContent === 'Keep as separate idea'), collector);
            clicks(dialog, 'Keep editing');
          }
        '''
        quick.QuickEditorUiTests.run_js(self, 'changed = ' + panes.REAL_CHANGED + ';\n' + SETUP + scenario)

    def test_personal_idea_uses_the_proposal_and_preserves_source_draft_through_retry(self):
        self.run_js(r'''
          state.profile = state.profiles[2];
          state.may = {deck_spaces:['other'], create:[{space:'other'}], see_inventory:['other']};
          const ed = full({id:'other/casual/sample', space:'other'});
          setQty(ed.lists.Deck[0].uid, 3);
          ed.lists.Sideboard[0].finish = 'foil';
          changed({list:false});
          saveDraft(ed);
          const oldDraft = readDraft(ed), source = JSON.stringify(ed.view), proposal = sendList(ed.lists);
          const dialog = await compare(ed, ed.view);
          assert(dialog.querySelector('.sheet-body').contains(button(dialog, 'Keep as separate idea')));
          clicks(dialog, 'Keep as separate idea');
          const form = openDialog(), title = form.querySelector('input');
          assert(title);
          title.value = 'Green test idea'; title.fire('input');
          const requests = [];
          let release;
          apiWrite = async (path, body) => {
            requests.push([path, structuredClone(body)]);
            if (requests.length === 1) throw new ApiError(409, 'A deck has that title.');
            return new Promise(resolve => { release = resolve; });
          };
          clicks(form, 'Create idea');
          await settle();
          assert(form.textContent.includes('A deck has that title.'));
          title.value = 'Distinct green idea'; title.fire('input');
          const submit = button(form, 'Create idea');
          submit.click(); submit.click();
          assert.equal(requests.length, 2);
          const [path, body] = requests[1];
          assert.equal(path, '/api/decks');
          assert.equal(body.title, title.value);
          assert.equal(body.space, 'other');
          assert.equal(body.from, ed.id);
          assert.equal(body.from_version, 'target');
          assert.equal(body.fields.status, 'idea');
          assert.equal(JSON.stringify(body.lists), JSON.stringify({target:proposal}));
          for (const key of ['id', 'kind', 'sha256', 'prose']) assert(!Object.hasOwn(body, key), key);
          for (const key of ['sleeves', 'deck_box', 'built_version']) assert(!Object.hasOwn(body.fields, key), key);
          release({id:'other/casual/distinct-green-idea', title:title.value, created:true});
          await settle();
          assert(openDialog().querySelectorAll('a').some(link =>
            link.getAttribute('href') === deckHref('other/casual/distinct-green-idea', 'target')));
          assert.equal(editor, ed); assert(ed.dirty);
          assert.equal(JSON.stringify(ed.view), source);
          same(readDraft(ed), oldDraft);
          assert.equal(JSON.stringify(sendList(ed.lists)), JSON.stringify(proposal));
        ''')
