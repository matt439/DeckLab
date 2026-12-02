"""The History page's picture strip as one row (history.js historyStripFit): as many pictures as fit the column,
then a "+N" tile for the rest, so "+N" always ends the first row.

Loads every page script into the event/DOM double (fixtures/workspace_ui_runner.js): no browser or server.
"""
import json
import subprocess
import unittest

from decklab.tests import test_quick_editor_ui as quick
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

SCENARIO = r"""
  // A phone (327 px column, 60 px tiles, 8 px gaps): 4 slots, 3 pictures and "+N".
  same(historyStripFit(327, 60, 8, 12, 55), { shown: 3, more: 52 });
  // A MacBook (910 px, 72 px tiles): 11 slots, 10 pictures and "+N".
  same(historyStripFit(910, 72, 8, 12, 55), { shown: 10, more: 45 });
  // QHD (781 px, 88 px tiles): 8 slots.
  same(historyStripFit(781, 88, 8, 12, 55), { shown: 7, more: 48 });
  // Everything fits: no tile.
  same(historyStripFit(910, 72, 8, 5, 5), { shown: 5, more: 0 });
  // Every picture fits but some changes have none: the tile still ends the row.
  same(historyStripFit(910, 72, 8, 5, 7), { shown: 5, more: 2 });
  // Exactly full without a tile; one more change makes room for it.
  same(historyStripFit(320, 72, 8, 4, 4), { shown: 4, more: 0 });
  same(historyStripFit(320, 72, 8, 4, 5), { shown: 3, more: 2 });
  // Too narrow for even a picture: just the tile.
  same(historyStripFit(50, 72, 8, 4, 5), { shown: 0, more: 5 });
  // The tile is made whenever the strip could open the sheet, so the fit can show it at any width.
  const card = (name) => ({ name, img_small: `/img/${name}/small` });
  const entries = [1, 2, 3].map((i) => ({ list: "target", section: "Deck", name: `C${i}`, delta: 1, card: card(`C${i}`) }));
  const strip = historyPictures(entries, "g", 0, () => {});
  assert(strip.querySelector(".history-pic-more-item"));
  assert.equal(strip.getAttribute("data-total"), "3");
  assert.equal(historyPictures(entries, "g", 0, null).querySelector(".history-pic-more-item"), null);
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class HistoryStripTests(unittest.TestCase):
    def run_js(self, script):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), script, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_one_row_with_its_more_tile(self):
        self.run_js(SCENARIO)

    def test_first_open_of_saved_list_loads_the_cards_and_keeps_differences_optional(self):
        self.run_js(r"""
          const rev = { revision: 7, op: 'M', author: 'Matt', date: '2026-10-06T12:00:00Z',
            change: { kind: 'cards', cards: [], fields: [], lists: ['target'], size: { target: 59 } } };
          const reads = [];
          state.profile = { id: 'matt' };
          api = async (path) => {
            reads.push(path);
            return { id:'casual/test', revision:7, version:'target',
              current: { id:'casual/test', lists: { target: { Deck: [{ name: 'Forest', qty: 60 }] } } },
              sections: { Deck: [{ name: 'Forest', qty: 59 }] }, archived_table: 'An archived table' };
          };
          const sheet = historySheet(rev, { may_save: true }, 'casual/test', 'target', routeToken);
          const saved = sheet.body.querySelector('.history-compare');
          assert.equal(saved.querySelector('summary').textContent, 'View saved list');
          same(reads, []);
          saved.open = true; saved.fire('toggle');
          await Promise.resolve(); await Promise.resolve();
          same(reads, ['/api/deck/revision?id=casual%2Ftest&version=target&revision=7']);
          const card = saved.querySelectorAll('li').find(node => node.textContent === '59 × Forest');
          assert(card); assert.equal(card.closest('details'), saved);
          same(saved.querySelectorAll('details').map(node => node.querySelector('summary').textContent),
            ['Card differences from the current list', 'Archived availability table']);
          assert(sheet.foot.textContent.includes('Open planned list as a draft'));
          saved.open = false; saved.fire('toggle'); saved.open = true; saved.fire('toggle');
          assert.equal(reads.length, 1);
        """)

    def test_saved_list_cancels_obsolete_reads_and_checks_the_returned_revision(self):
        self.run_js(r"""
          const rev = {revision:7, op:'M', author:'Matt', date:'2026-10-06T12:00:00Z'};
          const pending = [], flush = async () => { for (let i = 0; i < 8; i++) await null; };
          state.profile = {id:'matt'};
          api = (path, options) => new Promise(resolve => pending.push({path, options, resolve}));
          const sheet = historySheet(rev, {may_save:true}, 'casual/test', 'target', routeToken);
          const saved = sheet.body.querySelector('.history-compare');
          const toggle = open => { saved.open = open; saved.fire('toggle'); };
          const reply = (revision, name) => ({id:'casual/test', revision, version:'target', current:null,
            current_unavailable:true, retired:false, sections:{Deck:[{qty:2, name, set:'fdn', number:'227', finish:'foil'}]}});
          toggle(true);
          assert.equal(pending[0].options.wakeHop, false);
          toggle(false);
          assert(pending[0].options.signal.aborted);
          toggle(true);
          assert.equal(pending.length, 2);
          pending[0].resolve(reply(7, 'Old request'));
          await flush();
          assert(!saved.textContent.includes('Old request'));
          pending[1].resolve(reply(8, 'Wrong revision'));
          await flush();
          assert(!saved.textContent.includes('Wrong revision'));
          assert(saved.textContent.includes("couldn't be loaded"));
          saved.querySelector('button').click();
          pending[2].resolve(reply(7, 'Forest'));
          await flush();
          assert(saved.textContent.includes('2 × Forest (FDN 227 · foil)'));
          assert(saved.textContent.includes('The current deck list is unavailable'));
          assert(!saved.textContent.includes('Restore the deck'));
        """)

    def test_history_and_legacy_revision_do_not_replace_a_newer_address_or_view(self):
        self.run_js(r"""
          state.profile = {id:'matt'};
          const pending = [];
          api = (path, options) => new Promise(resolve => pending.push({path, options, resolve}));
          const cases = [
            [showHistory, '#/history?id=casual%2Fone',
              {id:'casual/one', title:'One', revisions:[]}],
            [showRevisionEditor, '#/edit?id=casual%2Fone&v=owned&revision=7',
              {id:'casual/one', title:'One', revision:7, version:'target', sections:{},
                legacy_alternative:{list:'Original list'}, archived_table:'Original shelf note'}],
          ];
          for (const [show, from, data] of cases) {
            location.hash = from;
            const response = show(parseHash().params, routeToken);
            const read = pending.at(-1);
            location.hash = '#/history?id=casual%2Ftwo';
            clear(main).append(el('h1', {text:'Two: history'}));
            read.resolve(data);
            await response;
            await Promise.resolve();
            assert.equal(location.hash, '#/history?id=casual%2Ftwo');
            assert.equal(main.textContent, 'Two: history');
            assert.equal(read.options.wakeHop(), false);
          }
        """)

    def test_saved_revisions_can_be_distinguished_before_opening_them(self):
        self.run_js(r"""
          state.profile = {id:'matt'};
          const save = {op:'M', author:'Matt', date:'2026-10-06T12:00:00Z', subject:'Saved notes'};
          clear(main);
          historyDraw({title:'One', revisions:[
            {...save, revision:9, change:{kind:'details', fields:[{key:'Status', after:'built'}]}},
            {...save, revision:8, change:{kind:'none'}},
            {...save, revision:7, change:{kind:'none'}},
          ]}, 'casual/one', 'target', routeToken);
          const open = main.querySelector('.history-open');
          const revisionInfo = document.getElementById(open.getAttribute('aria-describedby'));
          assert(revisionInfo?.textContent.includes('Revision 9'));
          const buttons = main.querySelectorAll('.history-folded-row');
          assert(buttons[0].textContent.includes('Revision 8'));
          assert(buttons[1].textContent.includes('Revision 7'));
        """)

    def test_missing_legacy_revision_bookmark_leads_back_to_that_decks_history(self):
        self.run_js(r"""
          state.profile = {id:'matt'};
          location.hash = '#/edit?id=casual%2Fone&v=owned&revision=7';
          api = async () => { throw new ApiError(404, 'This deck has no revision 7'); };
          const pending = showRevisionEditor(parseHash().params, routeToken);
          await pending;
          await Promise.resolve();
          assert(main.textContent.includes("The saved revision couldn't be loaded"));
          assert.equal(main.querySelector('a').getAttribute('href'), deckHistoryHref('casual/one'));
        """)

    def test_readable_old_list_and_archives_stay_available_without_a_current_list(self):
        self.run_js(r"""
          state.profile = {id:'matt'};
          const rev = {revision:7, op:'M', author:'Matt', date:'2026-10-06T12:00:00Z',
            change:{kind:'cards', cards:[], fields:[], lists:['target'], size:{target:5}}};
          api = async () => ({id:'casual/one', revision:7, version:'target',
            sections:{Deck:[{name:'Forest', qty:5}]}, current:null, current_unavailable:true,
            legacy_alternative:{list:'Deck\n4 Forest'}, archived_table:'Original shelf note'});
          const sheet = historySheet(rev, {current_unavailable:true, may_save:false}, 'casual/one', 'target', routeToken);
          assert(!sheet.body.textContent.includes('Compare stats with the deck now'));
          assert(!sheet.foot.textContent.includes('Open planned list as a draft'));
          const saved = sheet.body.querySelector('.history-compare');
          assert.equal(saved.querySelector('summary').textContent, 'View saved list');
          saved.open = true; saved.fire('toggle');
          await Promise.resolve(); await Promise.resolve();
          assert(saved.textContent.includes('5 × Forest'));
          same(saved.querySelectorAll('details').map(node => node.querySelector('summary').textContent),
            ['Archived Alternative list', 'Archived availability table']);
          assert(saved.textContent.includes('Original shelf note'));
          sheet.close();
          const notesOnly = {...rev, revision:6, change:{...rev.change, size:{target:null}}};
          api = async () => ({id:'casual/one', revision:6, version:'target', sections:{}, has_list:false,
            legacy_alternative:{substitutes:'Original substitution notes'}, archived_table:'Original shelf note'});
          const notes = historySheet(notesOnly, {may_save:false}, 'casual/one', 'target', routeToken);
          const archived = notes.body.querySelector('.history-compare');
          assert.equal(archived.querySelector('summary').textContent, 'View archived records');
          archived.open = true; archived.fire('toggle');
          await Promise.resolve(); await Promise.resolve();
          assert(archived.textContent.includes('Original substitution notes'));
        """)

    def test_historical_draft_checks_identity_and_does_not_replace_a_later_local_draft(self):
        self.run_js(r"""
          clear(main); state.profile = {id:'matt'}; location.hash = '#/edit?id=casual%2Fa&revision=7';
          const sections = {Deck:[{qty:4, name:'Alpha'}]};
          const old = {id:'casual/a', version:'target', revision:7, sections,
            current:{id:'casual/a', editable:true, sha256:'current',
              lists:{target:{Deck:[{qty:3, name:'Alpha'}]}}, fields:{status:'built'}}};
          let answer = {...old, revision:8}, saved = 0, opened = 0, localDraft = '{observed draft}';
          load = (path, token, draw) => draw(answer);
          local.get = () => localDraft;
          startEditor = options => { opened++; editor = {...options, history:[], lists:options.view.lists.target,
            fields:options.view.fields, snap:null}; editor.snap = snapshot(editor); };
          syncSections = () => {}; isDirty = () => true; drawEditor = () => {}; scheduleCheck = () => {}; toast = () => {};
          saveDraft = () => { saved++; };
          const open = () => showRevisionEditor(new URLSearchParams('id=casual/a&revision=7'), routeToken);
          open();
          assert(!main.textContent.includes('You already have a draft'));
          assert.equal(opened, 0); assert.equal(saved, 0);
          clear(main); answer = old; open();
          assert(main.textContent.includes('You already have a draft'));
          const replace = main.querySelector('button');
          localDraft = '{newer draft}';
          replace.click();
          assert.equal(opened, 0); assert.equal(saved, 0);
          assert(main.textContent.includes('The draft changed'));
          clear(main); localDraft = null; open();
          assert.equal(opened, 1); assert.equal(saved, 1);
          assert.equal(editor.lists.Deck[0].qty, 4);
          assert.equal(editor.history.length, 1);
          assert.equal(JSON.parse(editor.history[0]).lists.Deck[0].qty, 3);
        """)

    def test_explicit_historical_replacement_persists_over_an_unreadable_draft(self):
        self.run_js(quick.SETUP + r"""
          const current = view(), key = draftKey({mode:'edit', profile:'matt', id:current.id, version:'target'});
          const broken = JSON.stringify({v:1, saved:1, fields:{}, base:{lists:{}, fields:{}},
            lists:{Deck:[{qty:'2', name:elves.name}]}});
          const old = {id:current.id, revision:4, version:'target', current, sections:{Deck:[{qty:2, name:elves.name}]}};
          load = (_path, _token, draw) => draw(old);
          const messages = []; toast = words => messages.push(words);
          const store = local.set;
          for (const writable of [true, false]) {
            store(key, broken);
            local.set = writable ? store : () => false;
            clear(main);
            location.hash = editHref(current.id, 'target') + '&revision=4';
            showRevisionEditor(parseHash().params, routeToken);
            assert(main.textContent.includes('You already have a draft'));
            assert.equal(local.get(key), broken);
            button(main, 'Replace draft with this revision').click();
            assert.equal(editor.lists.Deck[0].qty, 2);
            if (writable) {
              assert.equal(readDraft(editor).lists.Deck[0].qty, 2);
              assert(!editor.draftConflict);
              assert(messages.at(-1).includes('opened as a draft'));
            } else {
              assert.equal(local.get(key), broken);
              assert(messages.at(-1).includes("this browser couldn't keep it"));
            }
          }
        """)


if __name__ == "__main__":
    unittest.main()
