"""Moving Considering cards into Main or Sideboard behaves as an ordinary local edit.

Uses the real page scripts with frozen cards and local storage.
No browser, server, database or Forge runtime is involved.
"""
import json
import subprocess
import unittest

from decklab.tests import test_editor_considering_ui as considering
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = considering.SETUP + r"""
  const moveRows = [candidates[0], candidates[1],
    {qty: 3, name: elves.name, set: 'fdn', number: '227', category: 'Ramp', card: elves}];
  function beginMove(extra = {}, opts = {}, isQuick = true, rows = moveRows) {
    return openConsidering(extra, opts, isQuick, rows);
  }
  function moveControl(ed, index = 0, section = 'Deck') {
    const uid = ed.considering[index].uid;
    const row = main.querySelector(`.editor-considering-row[data-considering-uid="${uid}"]`);
    assert(row);
    const control = row.querySelector(section === 'Deck' ? '.editor-considering-move-main' : '.editor-considering-move-side');
    assert(control, `Move to ${section} control`);
    return control;
  }
  function cardFor(name) {
    return [elves, forest, bolt].find(card => card.name.toLowerCase() === name.toLowerCase()) || null;
  }
  function checkedSections(sections) {
    return Object.fromEntries(Object.entries(sections || {}).map(([section, lines]) =>
      [section, lines.map(line => ({...line, card: cardFor(line.name)}))]));
  }
  function checkedMove(body, extra = {}) {
    return consideringCheck({
      changes: {decklist: true, categories: false, considering: true, fields: [], prose: [], marker: false},
      lists: {
        target: checkedSections(body.lists?.target),
        considering: (body.lists?.considering || []).map(line => ({...line, card: cardFor(line.name)})),
      },
      ...extra,
    });
  }
  const exactCopies = (sections, line) => Object.values(sections || {}).flat()
    .filter(other => lineKey(other) === lineKey(line) && (other.category || '') === (line.category || ''))
    .reduce((total, other) => total + other.qty, 0);
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class EditorConsideringMovesUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run(
            [NODE, str(RUNNER)],
            input=json.dumps([str(WEB), SETUP + scenario, True,
                              {"innerWidth": 393, "innerHeight": 852, "coarse": True,
                               "visual": {"width": 393, "height": 852}}]),
            capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_moves_row_into_main_or_sideboard_locally_without_preflight(self):
        self.run_js(r"""
          let requests = 0;
          apiWrite = async () => { requests++; throw new Error('Move must be a local edit'); };
          for (const isQuick of [true, false]) for (const section of ['Deck', 'Sideboard']) {
            const ed = beginMove({}, {}, isQuick), original = structuredClone(ed.view.lists);
            const source = sendLine(ed.considering[0]), before = exactCopies(ed.lists, source);
            const remainingUids = ed.considering.slice(1).map(line => line.uid);
            moveControl(ed, 0, section).click();
            assert.equal(requests, 0);
            assert.equal(exactCopies(ed.lists, source), before + source.qty);
            const destination = ed.lists[section].find(line => lineKey(line) === lineKey(source) && line.category === source.category);
            same(sendLine(destination), source);
            same(plainConsidering(ed), moveRows.slice(1).map(sendLine));
            same(ed.considering.map(line => line.uid), remainingUids);
            assert.equal(ed.history.length, 1);
            assert(isDirty());
            same(ed.view.lists, original);
            same(draftBody().lists, {target: sendList(ed.lists), considering: plainConsidering(ed)});
          }
        """)

    def test_merges_matching_line_up_to_99_and_keeps_distinct_categories_and_overflow_separate(self):
        self.run_js(r"""
          const source = moveRows[0], differentCategory = {...source, qty: 4, category: 'Other purpose'};
          const differentPrinting = {...source, qty: 5, set: 'm10', number: '146', finish: 'nonfoil'};
          const ed = beginMove({lists: {target: {Deck: [{...source, qty: 97}, differentCategory, differentPrinting]},
            owned: structuredClone(list)}}, {}, true, [source]);
          moveControl(ed).click();
          assert.equal(exactCopies(ed.lists, source), 99);
          assert.equal(exactCopies(ed.lists, differentCategory), 4);
          assert.equal(exactCopies(ed.lists, differentPrinting), 5);
          same(ed.considering, []);

          // Over 99 stays on a separate line rather than clamping away copies.
          const one = {...source, qty: 1}, fullRow = {...source, qty: 99};
          const ed2 = beginMove({lists: {target: {Deck: [fullRow]}, owned: structuredClone(list)}}, {}, true, [one]);
          moveControl(ed2).click();
          assert.equal(exactCopies(ed2.lists, source), 100);
          same(ed2.considering, []);
        """)

    def test_move_is_one_undo_step_and_persists_in_local_draft(self):
        self.run_js(r"""
          const ed = beginMove(), planned = sendList(ed.lists), alternatives = plainConsidering(ed);
          moveControl(ed, 0, 'Sideboard').click();
          assert.equal(ed.history.length, 1);
          const movedTarget = sendList(ed.lists), movedConsidering = plainConsidering(ed);
          assert(saveDraft(ed));
          startEditor({mode: 'edit', view: consideringView({}, moveRows), version: 'target'});
          same(sendList(editor.lists), movedTarget);
          same(plainConsidering(editor), movedConsidering);
          assert(isDirty());

          // Undo on the original editor reverts both lists in one step.
          const ed2 = beginMove();
          moveControl(ed2, 0, 'Sideboard').click();
          assert(undoLast());
          same(sendList(ed2.lists), planned);
          same(plainConsidering(ed2), alternatives);
          assert.equal(ed2.history.length, 0);
          assert(!isDirty());
          assert.equal(draftBody().lists, undefined);
        """)

    def test_move_saves_cleanly_through_normal_check_and_save_without_promotion_ack(self):
        self.run_js(r"""
          const ed = beginMove(), requests = [];
          moveControl(ed).click();
          const paired = {target: sendList(ed.lists), considering: plainConsidering(ed)};
          apiWrite = async (path, body) => {
            requests.push([path, body]);
            if (path === '/api/deck/check') return checkedMove(body);
            assert.equal(path, '/api/deck/save');
            return {id: ed.id, title: ed.title, changed: true,
              deck: consideringView({sha256: 'b'.repeat(64), lists: {target: checkedSections(paired.target), owned: structuredClone(list)}}, ed.considering)};
          };
          await saveNow();
          same(requests.map(([path]) => path), ['/api/deck/check', '/api/deck/save']);
          for (const [, body] of requests) same(body.lists, paired);
          assert(editor !== ed);
          assert(!isDirty());
          same(sendList(editor.lists), paired.target);
          same(plainConsidering(editor), paired.considering);
          assert.equal(document.querySelector('dialog'), null);
        """)

    def test_rebase_uses_ordinary_list_and_considering_reapply(self):
        self.run_js(r"""
          const ed = beginMove();
          moveControl(ed).click();
          const theirs = structuredClone(list);
          theirs.Deck[0].qty = 5;
          api = async () => consideringView({sha256: 'b'.repeat(64), lists: {target: theirs, owned: structuredClone(list)}}, moveRows);
          await reapplyLatest(null, {message: 'Fixture concurrent edit'}, null);
          assert.equal(ed.lists.Deck[0].qty, 5);
          assert.equal(exactCopies(ed.lists, moveRows[0]), moveRows[0].qty);
          same(plainConsidering(ed), moveRows.slice(1).map(sendLine));
          assert.equal(document.querySelector('.editor-promotion-ack'), null);
        """)

    def test_read_only_absent_api_invalid_qty_and_stale_controls_refuse_move(self):
        self.run_js(r"""
          beginMove({may_save: false});
          assert(!main.querySelector('.editor-considering-move-main'));
          assert(!main.querySelector('.editor-considering-move-side'));

          startEditor({mode: 'edit', view: view(), version: 'target', restoreDraft: false});
          assert(!main.querySelector('.editor-considering-move-main'));

          for (const qty of [0, 100, 1.5]) {
            const ed = beginMove({}, {}, true, [{...moveRows[0], qty}]);
            const before = snapshot(ed);
            moveControl(ed).click();
            assert.equal(snapshot(ed), before);
            assert.equal(ed.history.length, 0);
          }

          const ed = beginMove(), before = snapshot(ed), stale = moveControl(ed);
          drawEditorConsidering();
          stale.click();
          assert.equal(snapshot(ed), before);
          assert.equal(ed.history.length, 0);
        """)


if __name__ == "__main__":
    unittest.main()
