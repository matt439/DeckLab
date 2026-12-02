"""The benchmark's action-specific refusal follows the current server setting."""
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

    def test_deck_analysis_updates_the_benchmark_control_in_place(self):
        self.run_js(SETUP + """
          state.simulations=null;
          api=async path => path.startsWith('/api/gauntlet?') ? base() : {tests:[], decks:[]};
          open('#/deck?id=casual%2Ftest&tab=analysis&part=gauntlet'); await settle();
          const section=panel('analysis');
          const control=section.querySelector('#sec-gauntlet').querySelector('[data-run]');
          assert(control && !control.disabled);
          renderSimulations({mode:'paused',may_start:false,why_not:'Simulations are paused.'});
          assert(control.disabled); assert(section.querySelector('.run-blocked').textContent.includes('paused'));
          renderSimulations({mode:'admins',unavailable:true,may_edit:false,may_start:false,why_not:'Only an admin can start simulations.'});
          assert(section.querySelector('.run-blocked').textContent.includes('Only an admin'));
          assert(section.querySelector('.run-blocked').textContent.includes('may not be the saved setting'));
          renderSimulations({mode:'everyone',may_edit:false,may_start:true});
          assert(!control.disabled); assert(!section.querySelector('.run-blocked'));
          same(writes,[]); stopMatchupRefresh();
        """)
