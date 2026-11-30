"""The Simulate policy summary and action-specific refusal follow the current server setting."""
import json
import subprocess
import unittest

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

    def test_policy_changes_in_place_beside_the_action_and_keeps_pods_separate(self):
        self.run_js("""
          clear(main); state.simulations=null;
          state.profile={id:'matt'};api=async()=>({format:'Constructed',rows:[],groups:[]});
          drawMatchups({decks:[],halves:[]},{running:[],results:[]},new URLSearchParams('view=rankings'),routeToken);
          const control=main.querySelector('.mu-run-control');
          assert(!control.querySelector('button').disabled);
          renderSimulations({mode:'paused',may_start:false,why_not:'Simulations are paused.'});
          assert(main.querySelector('.page-head-title').textContent.includes('Simulations: Paused'));
          assert(control.hidden);assert(main.querySelector('.mu-rankings'));
          const tab=main.querySelectorAll('button').find(b=>b.textContent==='Deck vs deck');tab.click();
          assert(!control.hidden);assert(control.querySelector('button').disabled);
          assert.equal(control.querySelector('.run-blocked').textContent,'Simulations are paused.');
          assert(main.querySelectorAll('a').some(a=>a.getAttribute('href')==='#/forge-pods'&&!control.contains(a)));
          renderSimulations({mode:'admins',unavailable:true,may_edit:false,may_start:false,why_not:'Only an admin can start simulations.'});
          const summary=main.querySelector('[data-simulation-policy]');
          assert(summary.getAttribute('title').includes('fallback setting'));
          assert(control.querySelector('.run-blocked').textContent.includes('Only an admin'));
          renderSimulations({mode:'everyone',may_edit:false,may_start:true});
          assert(!control.querySelector('button').disabled);assert(!control.querySelector('.run-blocked'));
          assert(!summary.textContent.includes('Matt'));stopMatchupRefresh();
        """)
