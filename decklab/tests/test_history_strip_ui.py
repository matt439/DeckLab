"""The History page's picture strip as one row (history.js historyStripFit): as many pictures as fit the column,
then a "+N" tile for the rest, so "+N" always ends the first row.

Loads every page script into the event/DOM double (fixtures/workspace_ui_runner.js): no browser or server.
"""
import json
import subprocess
import unittest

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


if __name__ == "__main__":
    unittest.main()
