"""The Simulate policy summary and action-specific refusal follow the current server setting."""
import json
import subprocess
import unittest

from decklab.tests.test_gauntlet_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, WEB, RUNNER


@unittest.skipUnless(NODE, "Node.js isn't installed")
class SimulationChipUiTests(unittest.TestCase):
    def run_js(self, scenario):
        done = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), scenario, True]),
                              capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_modes_follow_new_answers_without_guessing(self):
        self.run_js("""
          clear(main); state.simulations = null;
          const summary = simulationPolicySummary(); main.append(summary);
          assert.equal(summary.hidden, true); assert.equal(summary.textContent, '');
          for (const [mode, label] of [['admins', 'Admins only'], ['everyone', 'Anyone'], ['paused', 'Paused']]) {
            renderSimulations({mode, may_edit: false, may_start: mode === 'everyone'});
            assert.equal(summary.hidden, false);
            assert.equal(summary.textContent, 'Simulations: ' + label);
            assert.equal(summary.getAttribute('role'), null);
          }
          renderSimulations({mode: 'unknown', may_edit: false});
          assert.equal(summary.hidden, true); assert.equal(summary.textContent, '');
        """)

    def test_deck_analysis_updates_policy_and_the_benchmark_control_in_place(self):
        self.run_js(SETUP + """
          state.simulations=null;
          api=async path => path.startsWith('/api/gauntlet?') ? base() : {tests:[], decks:[]};
          open('#/deck?id=casual%2Ftest&tab=analysis&part=gauntlet'); await settle();
          const section=panel('analysis');
          const control=section.querySelector('#sec-gauntlet').querySelector('[data-run]');
          const summary=section.querySelector('[data-simulation-policy]');
          assert(control && summary);
          renderSimulations({mode:'paused',may_start:false,why_not:'Simulations are paused.'});
          assert.equal(summary.textContent,'Simulations: Paused');
          assert(control.disabled); assert(section.querySelector('.run-blocked').textContent.includes('paused'));
          renderSimulations({mode:'admins',unavailable:true,may_edit:false,may_start:false,why_not:'Only an admin can start simulations.'});
          assert(summary.getAttribute('title').includes('fallback setting'));
          assert(section.querySelector('.run-blocked').textContent.includes('Only an admin'));
          renderSimulations({mode:'everyone',may_edit:false,may_start:true});
          assert(!control.disabled); assert(!summary.textContent.includes('Matt'));
          same(writes,[]); stopMatchupRefresh();
        """)
