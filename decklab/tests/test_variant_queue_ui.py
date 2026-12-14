"""Regression checks for the simplified variant page: embedded mini-Shopping removed, clear CTA hierarchy."""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class VariantQueueUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_embedded_shopping_widget_is_retired_and_better_verdict_promotes_editor_review(self):
        self.run_js("""
          state.profile = {id: 'matt', name: 'Matt', role: 'admin', space: 'home', collector: true};
          state.may = deriveMay(state.profile, false); routeToken = 9;
          assert.equal(typeof vtBuyingSection, 'undefined');
          assert.equal(typeof vtQueueSheet, 'undefined');
          const data = {status: 'done', may_edit: true, may_extend: true, verdict: 'better',
            words: 'Better: +3.0 points', field: {delta: 0.03, low: 0.01, high: 0.05}, opponents: [],
            buying: {ready: true, rows: [{name: 'New Card', added: 1, missing_added: 1, queued: []}]},
            test: {test: 'a'.repeat(64), base: {id: 'casual/example', title: 'Example', version: 'target', card_sha: '1'.repeat(64)},
              against: 'gauntlet:sample:000000000001', looks: [{games_per_opponent: 200}],
              variant: {card_sha: '2'.repeat(64), changes: {remove: [[1, 'Shock']], add: [[1, 'Opt']]}}}};
          const page = {token: routeToken, test: 'a'.repeat(64), profile: 'matt', host: el('div'), problem: el('p')};
          main.append(page.host);
          vtDraw(page, data, false);
          assert(!page.host.querySelector('.vt-buying'));
          assert(!page.host.querySelector('.vt-by').textContent.includes('11111111'));
          assert(page.host.querySelector('.vt-how').textContent.includes('11111111 → 22222222'));
          assert(!page.host.querySelector('.vt-title').textContent.includes('planned list'));
          const buttons = page.host.querySelector('.vt-actions').querySelectorAll('button');
          assert.equal(buttons[0].textContent, 'Review tested change in editor');
          assert(buttons[0].getAttribute('class').includes('btn-primary'));
          assert.equal(buttons[1].textContent, 'Simulate more games');
          assert(!buttons[1].getAttribute('class').includes('btn-primary'));
          assert.equal(buttons[2].textContent, 'Open current editor');
        """)


if __name__ == "__main__":
    unittest.main()
