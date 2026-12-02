"""Compatibility for precon trials saved before the separate trial workflow retired."""
import json
import subprocess
import unittest

from decklab.tests.test_accounts_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

FIXTURE = SETUP + """
  function bookmark(hash) {
    noteVisit = () => {};
    history.replaceState = (entry, title, url) => { if (url) location.hash = url; };
    location.hash = hash;
    route();
  }
  const TRIAL = {id: 'commander/ghalta-test-dinos', title: 'Ghalta: Test Dinos', kind: 'commander', status: 'idea',
    space: 'home', trial: 'Dinos_TST'};
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PreconTrialUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), FIXTURE + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_legacy_bookmarks_open_the_ordinary_list_picker_in_the_collectors_space(self):
        for who, may, space, path in [
            ("matt", "admin", "home", "library"),
            ("user2", "user2", "user2", "matchups"),
        ]:
            with self.subTest(path=path):
                self.run_js("const [who, rights, space, path] = " + json.dumps([who, may, space, path]) + ";" + """
                  as(who, {...MAY[rights], see_inventory: [space]});
                  const reads = [], posts = [];
                  apiWrite = async p => { posts.push(p); return {blocks: [], warnings: []}; };
                  let refused = true;
                  api = async p => {
                    reads.push(p);
                    if (p === '/api/precons') return {decks: [
                      {file: 'Dinos_TST', name: 'Test Dinos', code: 'tst', type: 'Theme Deck'}]};
                    if (p === '/api/precons/list?file=Dinos_TST') {
                      if (refused) throw new ApiError(400, 'The published list has unreadable cards.');
                      return {title: 'Test Dinos', kind: 'casual', lists: {Deck: [{name: alpha.name, qty: 2, card: alpha}]}};
                    }
                    return p === '/api/decks' ? {decks: [], warnings: [], halves: []} : {};
                  };
                  bookmark('#/' + path + '?open=precon');
                  await flush(); flushTimers(); await flush();
                  assert.equal(editor.space, space);
                  assert.equal(parseHash().path, 'new');
                  assert(!parseHash().params.has('open'));
                  assert(reads.includes('/api/deck/new-draft?space=' + space));
                  const sheet = openDialog();
                  assert.equal(sheet?.querySelector('h2')?.textContent, 'Use a published precon list');
                  sheet.querySelector('.choice-item').click(); await flush();
                  assert(sheet.querySelector('[role="alert"]')?.textContent.includes('unreadable cards'));
                  assert.equal(editor.fields.title, '');
                  assert(!Object.values(editor.lists).flat().length);
                  refused = false;
                  sheet.querySelector('.choice-item').click(); await flush();
                  assert.equal(editor.fields.status, 'idea');
                  assert.equal(editor.fields.title, 'Test Dinos');
                  same(editor.lists.Deck.map(card => [card.name, card.qty]), [[alpha.name, 2]]);
                  assert(posts.every(p => p === '/api/deck/check'), posts.join(', '));
                  same(reads.filter(p => p.startsWith('/api/precons')),
                    ['/api/precons', '/api/precons/list?file=Dinos_TST', '/api/precons/list?file=Dinos_TST']);
                """)

    def test_bookmarks_preserve_local_and_kept_drafts(self):
        for origin in ["device", "server"]:
            with self.subTest(origin=origin):
                self.run_js("const origin = " + json.dumps(origin) + ";" + """
                  as('user2', {...MAY.user2, see_inventory: ['user2']});
                  const draft = {v: 1, saved: Date.now(), fields: {title: 'My draft'}, lists: {},
                    base: {fields: {title: ''}, lists: {}}};
                  const key = 'draft.user2.new.user2.scratch';
                  local.get = k => origin === 'device' && k === key ? JSON.stringify(draft) : null;
                  let finish;
                  const reads = [];
                  api = async p => {
                    reads.push(p);
                    if (p.startsWith('/api/deck/new-draft?')) return new Promise(resolve => { finish = resolve; });
                    return p === '/api/decks' ? {decks: [], warnings: [], halves: []} : {};
                  };
                  apiWrite = async p => { assert.equal(p, '/api/deck/check'); return {blocks: [], warnings: []}; };
                  bookmark('#/library?open=precon');
                  await flush();
                  assert(!openDialog());
                  finish({profile: 'user2', space: 'user2', source: null, available: true, revision: 4, draft: origin === 'server'
                    ? {content: draft, device: 'iPad', saved_at: '2026-10-29T01:00:00Z'} : null});
                  await flush(); flushTimers(); await flush();
                  assert(!openDialog());
                  if (origin === 'device') assert.equal(editor.fields.title, 'My draft');
                  else assert(button(main, 'Resume draft'), main.textContent);
                  assert(!reads.some(p => p.startsWith('/api/precons')));
                """)

    def test_a_read_only_viewer_or_foreign_space_bookmark_cannot_open_a_draft(self):
        self.run_js("""
          const reads = [];
          api = async p => { reads.push(p); return p === '/api/decks' ? {decks: [], warnings: [], halves: []} : {}; };
          for (const [who, may, url] of [
            ['user1', MAY.user1, '#/matchups?open=precon'],
            ['user2', MAY.user2, '#/library?open=precon&space=home'],
            ['user2', MAY.user2, '#/matchups?open=precon&space=home']]) {
            as(who, may);
            bookmark(url); await flush(); flushTimers(); await flush();
            assert.equal(editor, null);
            assert(!openDialog());
            assert(!reads.some(p => p.includes('/new-draft') || p.startsWith('/api/precons')), reads.join(', '));
          }
        """)

    def test_saved_trial_links_to_analysis_and_only_its_owner_can_keep_or_retire_it(self):
        self.run_js("""
          as('matt', MAY.admin); location.hash = '#/deck?id=commander%2Fghalta-test-dinos&v=target&tab=analysis&part=gauntlet';
          const data = {summary: TRIAL, version: 'target', considering: {lines: [], sha256: 'a'.repeat(64)}};
          const notice = ptrDeckNotice(data);
          main.append(notice);
          const analysis = notice.querySelectorAll('a').find(a => a.getAttribute('href')?.includes('tab=analysis'));
          assert(analysis, notice.textContent);
          const query = new URLSearchParams(analysis.getAttribute('href').split('?')[1]);
          assert.equal(query.get('id'), TRIAL.id);
          // The existing deck retirement sheet handles this action too.
          const retired = []; openRetireDeck = (d) => { retired.push(d.summary.id); return {}; };
          button(notice, 'Retire deck').click();
          same(retired, ['commander/ghalta-test-dinos']);
          // The deck page's tabs rewrite the address in place (deck.js deckAddress): still this page.
          location.hash = '#/deck?id=commander%2Fghalta-test-dinos&v=target';
          // Keep as a deck idea: asked first, then the keep write with the text this page was drawn with.
          const asked = [], calls = []; let routed = 0;
          ask = async () => 'keep'; route = () => { routed += 1; };
          api = async (path) => { asked.push(path); return {}; };
          apiWrite = async (path, body) => { calls.push([path, body]); return {saved: true}; };
          button(notice, 'Keep as a deck idea').click(); await flush();
          same(asked, []);           // no fresh read: a save since is the server's 409
          same(calls, [['/api/precons/trial/keep', {id: 'commander/ghalta-test-dinos', expected_sha: 'a'.repeat(64)}]]);
          assert.equal(routed, 1);
          // Another page: nothing.
          location.hash = '#/deck?id=commander%2Fother&v=target';
          button(notice, 'Keep as a deck idea').click(); await flush();
          assert.equal(calls.length, 1);
          location.hash = '#/deck?id=commander%2Fghalta-test-dinos&v=target';
          // Cancelled: nothing written.
          ask = async () => 'cancel';
          button(notice, 'Keep as a deck idea').click(); await flush();
          assert.equal(calls.length, 1);
          // A different profile signs in while the confirmation is open.
          let finish;
          ask = () => new Promise(resolve => { finish = resolve; });
          button(notice, 'Keep as a deck idea').click(); await flush();
          as('user1', MAY.user1);
          finish('keep'); await flush();
          assert.equal(calls.length, 1);
          // A viewer who can't change the deck reads the notice without its actions.
          const readOnly = ptrDeckNotice({summary: TRIAL, version: 'target'});
          assert.equal(button(readOnly, 'Keep as a deck idea'), null);
          assert.equal(button(readOnly, 'Retire deck'), null);
        """)

    def test_library_groups_the_trial_and_marks_its_status(self):
        self.run_js("""
          as('matt', MAY.admin);
          const decks = [{id: 'commander/a', title: 'A Idea', kind: 'commander', status: 'idea', space: 'home', trial: null},
            {id: 'commander/b', title: 'B Trial', kind: 'commander', status: 'idea', space: 'home', trial: 'Dinos_TST'},
            {id: 'commander/c', title: 'C Built', kind: 'commander', status: 'built', space: 'home', trial: null}];
          const rows = el('div', {}, statusRows(decks, {sort: 'title', select() {}, lab: true}));
          const heads = rows.querySelectorAll('.lib-status-head').map((h) => h.textContent.replace(/\\d+$/, ''));
          same(heads, ['Built', 'Ideas', 'Saved trials']);
          const groups = rows.querySelectorAll('.deck-rows').map((u) => u.textContent);
          assert(groups[1].includes('A Idea') && !groups[1].includes('B Trial'), groups[1]);
          assert(groups[2].includes('B Trial'), groups[2]);
          same(libRowOrder(decks, 'title').map((d) => d.id), ['commander/c', 'commander/a', 'commander/b']);
          assert.equal(deckStatusPill(decks[1]).textContent, 'Trial');
          assert.equal(deckStatusPill(decks[0]).textContent, 'Idea');
        """)
