"""Native <details> packing steps keep tasks visible, show done badges, and preserve explicit toggles."""
import unittest

from decklab.tests import test_assembly_completion_ui as completion
from decklab.tests import test_assembly_switcher_ui as switcher
from decklab.tests.test_workspace_ui import NODE, WEB


SETUP = switcher.SETUP + """
  const steps=v=>v.stepState.records;
  const stepOf=(v,index=0)=>steps(v).find(s=>s.body.contains(v.ticks[index].node));
  const outside=()=>{const button=el('button',{text:'Another current place'});main.append(button);button.focus();return button;};
  const checkAll=async v=>{for(const t of v.ticks.filter(t=>!t.done)) t.node.click();await settle();};
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class AssemblyStepsUiTests(unittest.TestCase):
    def run_js(self, scenario):
        completion.AssemblyCompletionUiTests.run_js(self, SETUP + scenario)

    def test_confirmed_completion_marks_done_badge_without_auto_folding_or_removing_tasks(self):
        self.run_js("""
          const v=draw();await settle();const nodes=v.ticks.map(t=>t.node),tiles=v.ticks.map(t=>t.tile),scope=v.progress.scope;
          const entries=v.packViewerEntries.slice(),place=outside();await checkAll(v);await settle();
          const real=steps(v).filter(s=>v.ticks.some(t=>s.body.contains(t.node)));
          assert(real.every(s=>s.done&&s.node.open),'native steps stay open without auto-folding');
          assert(steps(v).every(s=>s.node.tag==='details'));
          assert(real.every(s=>s.node.classList.contains('is-done')&&s.badge.textContent===''&&s.spoken.textContent.includes('done')));
          assert(v.ticks.every((t,i)=>t.node===nodes[i]&&t.tile===tiles[i]&&t.node.isConnected));
          assert(v.packViewerEntries.every((e,i)=>e===entries[i]));assert.equal(v.progress.scope,scope);
          assert.equal(v.bar.progress.copies.textContent,'4 / 4');assert(packCanFinish(v));assert(document.activeElement===place);
        """)

    def test_manual_toggle_survives_sort_rerender_and_unchecking_reopens_closed_step(self):
        self.run_js("""
          const v=draw(1);await settle();const step=stepOf(v),place=outside();
          await checkAll(v);assert(step.done&&step.node.open);
          step.summary.click();assert(!step.node.open);
          v.order='storage';renderAssemblyPlan(v,v.data);await settle();
          const fresh=stepOf(v);assert(fresh!==step);assert(!fresh.node.open);
          assert(document.activeElement===place);
          v.ticks[0].node.click();await settle();
          assert(fresh.node.open&&!fresh.done);assert(fresh.badge.textContent==='1');
          assert(document.activeElement===place);
        """)

    def test_viewer_return_and_finish_guide_expand_closed_step_before_focus(self):
        self.run_js("""
          const v=draw();await settle();fakeViewer();const origin=v.packViewerEntries[0].trigger,first=stepOf(v);
          origin.click();await checkAll(v);
          first.node.open=false;closePacking(v);assert(first.node.open);assert(document.activeElement===origin);
          v.ticks[1].node.click();await settle();const second=stepOf(v,1);outside();second.summary.click();assert(!second.node.open);
          const ids=v.ticks.map(t=>t.id),original=v.ticks[1].node;const calls=[];apiWrite=async(p,b)=>{calls.push([p,b]);throw new Error('guide must only focus');};
          builtButton().click();assert(second.node.open);assert(!v.switcher.panels[1].node.hidden);assert(document.activeElement===original);
          assert.equal(second.deck.version,'owned');same(v.ticks.map(t=>t.id),ids);same(calls,[]);assert(!v.ticks[1].done);
        """)

    def test_information_only_steps_never_become_done_and_version_scope_is_distinct(self):
        self.run_js("""
          const d=item();d.steps=[];d.kit={sleeves:{state:'missing'},need:0};d.sleeves_need=0;
          media.matches=false;drawAssembly(plan([d]),routeToken);await settle();const v=packingProgressView,info=steps(v)[0];
          assert(info&&info.node.open&&!info.done);assert.equal(info.badge.textContent,'1');assert(packCanFinish(v));
          renderAssemblyPlan(v,dataFor(1));await settle();const old=stepOf(v);old.summary.click();assert(!old.node.open);
          const changed={...v.data,decks:v.data.decks.map(deck=>({...deck,version:'owned'}))};renderAssemblyPlan(v,changed);await settle();
          const fresh=stepOf(v);assert.notEqual(fresh.key,old.key);assert(fresh.node.open&&!fresh.done);
        """)

    def test_all_packed_status_distinguishes_ready_plan_from_plan_with_missing_cards(self):
        self.run_js("""
          const missingPlan=plan([item()]);
          missingPlan.ready=false;missingPlan.totals={missing:2,waiting:0};
          missingPlan.completion.can_mark_built=false;missingPlan.completion.reason='Some cards are still missing.';
          const v=drawAssembly(missingPlan,routeToken);await settle();
          checkCards();await settle();
          assert.equal(v.bar.progress.state.textContent,'Available cards checked.');
          assert(!v.bar.progress.state.textContent.includes('All packed.'));
          clear(main);
          const readyView=drawAssembly(plan([item()]),routeToken);await settle();
          checkCards();await settle();
          assert.equal(readyView.bar.progress.state.textContent,'All packed.');
        """)

    def test_physical_placeholders_are_demoted_below_step_one(self):
        self.run_js("""
          const deck=item();
          deck.standins={rows:[],retired:[],choices:[],version:'target',editable:true,sha256:'s'.repeat(64),
            needs:[{for:'Beta',qty:2,suggestion:'Alpha'}],candidates:[{name:'Alpha',free:2}],warnings:[]};
          drawAssembly(plan([deck]),routeToken);await settle();
          const panel=main.querySelector('.pack-deck');
          const children=panel.children;
          const stepIndex=children.findIndex(n=>n.matches('.pack-step'));
          const standinIndex=children.findIndex(n=>n.matches('.pack-standins'));
          assert(stepIndex>=0&&standinIndex>stepIndex,'Step 1 precedes Physical placeholder choices');
        """)


class AssemblyStepsSourceTests(unittest.TestCase):
    def test_native_steps_stay_in_assembly_css_and_finish_js_without_auto_fold(self):
        self.assertFalse((WEB / 'assembly-steps.js').exists())
        self.assertFalse((WEB / 'assembly-steps.css').exists())
        css = (WEB / 'assembly.css').read_text(encoding='utf-8')
        self.assertIn('.pack-step-summary::before { display: none; }', css)
        self.assertIn('.pack-step-chevron {', css)
        self.assertIn('.pack-step:not([open]) > .pack-step-body', css)
        source = (WEB / 'assembly-finish.js').read_text(encoding='utf-8')
        self.assertNotIn('focusout', source)
        self.assertNotIn('keydown', source)
        self.assertNotIn('apiWrite', source)
        self.assertNotIn('localStorage', source)
