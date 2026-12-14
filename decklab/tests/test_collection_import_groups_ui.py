"""Flat collection import preview and skip-problem-rows flow over real UI scripts and fixture APIs."""
import json
import subprocess
import unittest

from decklab.tests import test_collection_guards_ui as support
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


FIXTURE = support.FIXTURE + r"""
  const groupedPreview = (token = 'reviewed-import') => {
    const card = (name, set, number, quantity, language = '') => ({name, set, collector_number: number,
      finish: 'nonfoil', quantity: String(quantity), condition: '', language, notes: ''});
    const source = (line, row, problem = null, dropped_basic = false) =>
      ({line, row, problem, dropped_basic});
    const sources = [
      source(2, card('Llanowar Elves', 'fdn', '227', 3, 'en')),
      source(4, card('Missing FDN card', 'fdn', '999', 1), 'Printing unknown'),
      source(5, card('Unknown card', '', '', 1), 'No matching card'),
      source(7, card('Aerie Mystics', 'con', '1', 1))];
    return {token, format: 'deckbox', source_rows: sources, sha256: 's1',
      rows: [{...sources[0].row, line: 2, problem: null},
        {...sources[1].row, line: 4, problem: sources[1].problem},
        {...sources[2].row, line: 5, problem: sources[2].problem},
        {...sources[3].row, line: 7, problem: null}],
      problems: sources.filter(row => row.problem).map(row => ({line: row.line, message: row.problem})),
      adds: {rows: 2, cards: 4}, dropped_basics: 5, repeat_imports: []};
  };
  const openGrouped = async (preview = groupedPreview()) => {
    const {cv, ctx: edit} = await make(); edit.sheet.close();
    const ctx = openImportSheet(cv); ctx.preview = preview; drawImportPreview(ctx);
    return {cv, ctx, preview};
  };
  const readyGroups = () => {};
  const importAction = ctx => ctx.sheet.foot.querySelectorAll('button').find(node => node.textContent.includes('Import') || node.textContent.includes('Skip'));
  const imported = () => ({ok: true, sha256: 's2', rows: [], added: {rows: 2, cards: 4}, skipped: 2});
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class CollectionImportGroupsUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_problem_preview_offers_flat_skip_without_set_group_controls(self):
        self.run_js("""
          route = () => {};
          const {ctx, preview} = await openGrouped();
          assert.equal(ctx.sheet.dialog.querySelector('.col-import-group-check'), null);
          const action = importAction(ctx);
          assert(action && action.textContent.includes('Skip 2 rows with problems and import 4 cards'));
          const calls = [];
          apiWrite = async (path, body) => { calls.push([path, body]); return imported(); };
          action.click(); await flush();
          same(calls, [['/api/collection/import/apply', {space: 'home', token: preview.token,
            sha256: preview.sha256, skip_problems: true}]]);
          assert(ctx.sheet.closed);
        """)

    def test_clean_preview_imports_directly_and_keeps_headerless_line_one(self):
        self.run_js("""
          route = () => {};
          const preview = groupedPreview('text-preview');
          preview.format = 'text';
          preview.rows = [{...preview.rows[0], line: 1, quantity: '2'}];
          preview.problems = [];
          preview.adds = {rows: 1, cards: 2};
          preview.dropped_basics = 0;
          const {ctx} = await openGrouped(preview);
          const action = importAction(ctx);
          assert.equal(action.textContent, 'Import 2 cards');
          assert.equal(ctx.area.querySelector('tbody').children[0].children[0].textContent, '1');
          const calls = [];
          apiWrite = async (path, body) => { calls.push([path, body]); return imported(); };
          action.click(); await flush();
          same(calls, [['/api/collection/import/apply', {space: 'home', token: 'text-preview',
            sha256: 's1'}]]);
        """)

    def test_collection_sha_conflict_clears_preview_for_fresh_check(self):
        self.run_js("""
          const {ctx} = await openGrouped();
          apiWrite = async () => { throw new ApiError(409, 'Collection changed since preview.', {sha256: 's9'}); };
          await applyImport(ctx, true);
          assert(!ctx.sheet.closed);
          assert.equal(ctx.preview, null);
          assert(ctx.message.textContent.includes('Collection changed since preview.'));
          ctx.sheet.close();
        """)

    def test_profile_or_route_change_stops_apply_before_writing(self):
        self.run_js("""
          const {ctx} = await openGrouped();
          let calls = 0;
          apiWrite = async () => { calls++; return imported(); };
          as('user2', MAY.user2);
          await applyImport(ctx, true);
          assert.equal(calls, 0);
          ctx.sheet.close();
        """)


if __name__ == "__main__":
    unittest.main()
