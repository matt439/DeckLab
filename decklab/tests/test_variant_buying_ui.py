"""Saved-variant refresh, focus, stop-handle, and response ownership over disposable Node DOM."""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = """
  state.profile = {id: 'matt', name: 'Matt', role: 'admin', space: 'home', collector: true};
  state.may = deriveMay(state.profile, false); routeToken = 9;
  let writes = 0;
  apiWrite = () => { writes += 1; throw new Error('Read path must be read-only'); };
  const answer = (words = 'Better') => ({status: 'done', test: {test: 'a'.repeat(64),
    base: {id: 'casual/example', title: 'Example', version: 'target'}, variant: {changes: {add: [[3, 'New Card']], remove: []}}},
    opponents: [], field: null, verdict: 'better', words});
  const makePage = (data = answer()) => {
    const page = {token: routeToken, test: 'a'.repeat(64), profile: state.profile.id, timer: 0, refreshSeq: 0,
      host: el('div', {class: 'vt-page'}), problem: el('p'), data};
    main.append(page.problem, page.host); return page;
  };
  const savedVerdictPanel = vtVerdictPanel;
  vtRows = () => el('div');
  const deferred = () => { let resolve, reject; const promise = new Promise((a,b) => {resolve = a; reject = b;});
    return {promise, resolve, reject}; };
  const newerAnswer = label => answer(label);
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class VariantBuyingUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_older_success_cannot_replace_newer_same_page_evidence(self):
        self.run_js("""
          const page = makePage(), a = deferred(), b = deferred(); let reads = 0;
          api = () => (++reads === 1 ? a.promise : b.promise);
          const old = vtRefresh(page), fresh = vtRefresh(page), latest = newerAnswer('Newer card');
          b.resolve(latest); await fresh; a.resolve(newerAnswer('Older card')); await old;
          assert.equal(page.data, latest); assert(page.host.textContent.includes('Newer card'));
          assert(!page.host.textContent.includes('Older card')); assert.equal(writes, 0);
        """)

    def test_a_background_update_keeps_focus_in_the_shell(self):
        self.run_js("""
          const page = makePage(), control = el('button', {text: 'More destinations'});
          document.body.append(control); control.focus();
          afterRender = () => main.focus();
          api = async () => newerAnswer('Refreshed');
          await vtRefresh(page, {timer: true});
          assert(page.host.textContent.includes('Refreshed'));
          assert.equal(document.activeElement, control);
        """)

    def test_progress_updates_keep_focused_controls_and_the_open_tested_list(self):
        self.run_js("""
          vtVerdictPanel = savedVerdictPanel;
          const current = answer(); current.status = 'running';
          current.test.variant.cards = {Commander: [], Main: [[1, 'New Card']]};
          current.job = {status: 'running', may_stop: true, done: 1, total: 10, pairs: {}};
          const page = makePage(current);
          vtDraw(page, current, false);
          const list = page.host.querySelector('.vt-tested-list'); list.open = true;
          let stop = page.host.querySelector('.vt-stop'); stop.focus();
          afterRender = () => { throw Error('Background polls should preserve the page position'); };
          api = async () => ({...current, job: {...current.job, done: 2}});
          await vtRefresh(page, {timer: true});
          stop = page.host.querySelector('.vt-stop');
          assert(document.activeElement === stop, 'Stop should keep focus while the test is running');
          assert(page.host.querySelector('.vt-tested-list').open);
          api = async () => ({...current, status: 'done', job: null});
          await vtRefresh(page, {timer: true});
          assert(document.activeElement === page.host.querySelector('.vt-words'), 'The result should replace the focused Stop');
          assert(page.host.querySelector('.vt-tested-list').open);
        """)

    def test_stop_confirms_that_same_submission_even_if_progress_changes_while_asking(self):
        self.run_js("""
          const current = answer(); current.status = 'running';
          const original = 'stop:' + 'a'.repeat(32), replacement = 'stop:' + 'b'.repeat(32);
          current.job = {status: 'running', may_stop: true, stop_handle: original};
          const page = makePage(current), calls = [], notices = [];
          toast = text => notices.push(text);
          let confirm;
          ask = () => new Promise(resolve => { confirm = resolve; });
          apiWrite = async (path, body) => { calls.push([path, body]); return answer(); };
          const stale = vtStop(page);
          page.data = {...current, job: {...current.job, stop_handle: replacement}};
          confirm('stop'); await stale; same(calls, []);
          assert(notices.some(text => text.includes('run changed')));
          page.data = current;
          const sent = vtStop(page);
          page.data = {...current, job: {...current.job, done: 2}};
          confirm('stop'); await sent;
          same(calls, [['/api/variant/stop', {test: page.test, stop_handle: original}]]);
        """)

    def test_more_games_cannot_submit_twice_or_update_after_a_profile_change(self):
        self.run_js("""
          vtVerdictPanel = savedVerdictPanel;
          const current = answer(); current.may_extend = true;
          current.test.looks = [{games_per_opponent: 200}];
          const page = makePage(current), pending = deferred(), calls = [];
          vtDraw(page, current, false);
          const more = page.host.querySelector('[data-vt-focus="more"]');
          apiWrite = (path, body) => { calls.push([path, body]); return pending.promise; };
          const started = vtMore(page, more);
          assert(more.disabled);
          await vtMore(page, more);
          same(calls, [['/api/variant/more', {test: page.test}]]);
          state.profile = {id: 'user2', role: 'member', space: 'user2'};
          pending.resolve({...current, status: 'running'}); await started;
          assert.equal(page.data, current); assert.equal(page.moreBusy, false);
        """)

    def test_archived_list_returns_to_analysis_and_a_revoked_result_is_cleared(self):
        self.run_js("""
          for (const code of [403,404]) {
            const data=answer();data.test.base.version='owned';
            const page=makePage(data);vtDraw(page,data,false);
            const link=page.host.querySelector('a').getAttribute('href');
            assert.equal(link,deckHref('casual/example','target')+'&tab=analysis&part=tests');
            api=async()=>{throw new ApiError(code,'This test is unavailable.');};
            await vtRefresh(page,{timer:true});
            assert(!page.host.textContent.includes('Example'));
            assert(!page.host.textContent.includes('New Card'));assert(!page.host.querySelector('a'));
            assert(!document.title.includes('Example'));
            assert.equal(page.data,null);assert.equal(page.timer,0);
          }
        """)

    def test_older_failure_cannot_replace_success_or_schedule_an_old_retry(self):
        self.run_js("""
          const page = makePage(), a = deferred(), b = deferred(); let reads = 0;
          api = () => (++reads === 1 ? a.promise : b.promise);
          const old = vtRefresh(page), fresh = vtRefresh(page), latest = newerAnswer('Newest');
          b.resolve(latest); await fresh; a.reject(new ApiError(503, 'old failure')); await old;
          assert.equal(page.data, latest); assert.equal(page.problem.textContent, ''); assert.equal(page.timer, 0);
        """)

    def test_explicit_new_draw_invalidates_a_pending_get(self):
        self.run_js("""
          const page = makePage(), a = deferred(); api = () => a.promise;
          const old = vtRefresh(page), latest = newerAnswer('Action result');
          vtDraw(page, latest); a.resolve(newerAnswer('Old poll')); await old;
          assert.equal(page.data, latest); assert(!page.host.textContent.includes('Old poll'));
        """)

    def test_profile_or_route_changes_discard_late_success_and_failure(self):
        self.run_js("""
          for (const fail of [false, true]) {
            state.profile = {id: 'matt', role: 'admin', space: 'home', collector: true}; state.may = deriveMay(state.profile, false);
            const page = makePage(), previous = page.data, pending = deferred(); api = () => pending.promise;
            const read = vtRefresh(page);
            state.profile = {id: 'user2', role: 'member', space: 'user2'}; state.may = deriveMay(state.profile, true);
            if (fail) pending.reject(new ApiError(503, 'old private error')); else pending.resolve(newerAnswer('Private late row'));
            await read; assert.equal(page.data, previous); assert.equal(page.problem.textContent, '');
            assert(!page.host.textContent.includes('Private late row'));
          }
          state.profile = {id: 'matt', role: 'admin', space: 'home', collector: true};
          const page = makePage(), pending = deferred(), previous = page.data; api = () => pending.promise;
          const read = vtRefresh(page); routeToken += 1; pending.resolve(newerAnswer('Wrong route')); await read;
          assert.equal(page.data, previous);
        """)

    def test_refresh_clears_scheduled_timer(self):
        self.run_js("""
          const page = makePage();
          const cleared = []; clearTimeout = value => cleared.push(value); page.timer = 42;
          let reads = 0; api = async () => {reads += 1; return answer();};
          await vtRefresh(page); assert(cleared.includes(42)); assert.equal(reads, 1); assert.equal(writes, 0);
        """)

    def test_initial_load_answer_belongs_to_the_starting_profile(self):
        self.run_js("""
          let respond; load = (path, token, ready) => {respond = ready;};
          showVariant(new URLSearchParams({test: 'a'.repeat(64)}), routeToken);
          state.profile = {id: 'user2', role: 'member', space: 'user2'}; state.may = deriveMay(state.profile, true);
          respond(newerAnswer('Late private buying')); assert(!main.textContent.includes('Late private buying'));
        """)
