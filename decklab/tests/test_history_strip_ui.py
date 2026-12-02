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
            return { current: { lists: { target: { Deck: [{ name: 'Forest', qty: 60 }] } } },
              sections: { Deck: [{ name: 'Forest', qty: 59 }] }, archived_table: 'An archived table' };
          };
          const sheet = historySheet(rev, { may_save: true }, 'casual/test', 'target', routeToken);
          const saved = sheet.body.querySelector('.history-compare');
          assert.equal(saved.querySelector('summary').textContent, 'View saved list');
          same(reads, []);
          saved.open = true; saved.fire('toggle');
          await Promise.resolve();
          same(reads, ['/api/deck/revision?id=casual%2Ftest&version=target&revision=7']);
          const card = saved.querySelectorAll('li').find(node => node.textContent === '59 × Forest');
          assert(card); assert.equal(card.closest('details'), saved);
          same(saved.querySelectorAll('details').map(node => node.querySelector('summary').textContent),
            ['Card differences from the current list', 'Archived availability table']);
          assert(sheet.foot.textContent.includes('Open planned list as a draft'));
          saved.open = false; saved.fire('toggle'); saved.open = true; saved.fire('toggle');
          assert.equal(reads.length, 1);
        """)


if __name__ == "__main__":
    unittest.main()
