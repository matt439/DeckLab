"""Usual opponents in the real packing chooser, without a server or Forge."""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = """
  clear(main);
  state.profile = {id:'matt',name:'Matt',space:'home',role:'admin',plays_as:'user'};
  state.profiles = [state.profile]; state.remote = false;
  // The shared DOM double has no native HTMLSelectElement option/value behavior.
  const createElement = document.createElement;
  document.createElement = tag => {
    const node = createElement(tag);
    if (tag === 'select') {
      let selected = '';
      Object.defineProperty(node, 'options', {get: () => node.querySelectorAll('option')});
      Object.defineProperty(node, 'value', {get: () => node.options.some(o => o.value === selected) ? selected
        : (node.options.find(o => o.getAttribute('selected') !== null) || node.options[0])?.value || '',
        set: value => { selected = String(value); }});
    }
    return node;
  };
  const choice = (id, title, status='building', usual_opponents=[], extra={}) =>
    ({id,title,status,usual_opponents,space:'home',kind:'casual',versions:['target'],...extra});
  const choices = () => [choice('casual/a','Alpha','built',['casual/c','casual/c','casual/missing']),
    choice('casual/b','Beta'), choice('casual/c','Gamma','idea',['casual/a']),
    choice('product/d','Delta','product')];
  const pack = (items=choices(), selected=[{id:'casual/a',version:'target'}]) => {
    window.matchMedia('(min-width: 1000px)').matches = true;
    // Use the real mounted chooser so selection callbacks satisfy its current-view/node guards.
    drawAssembly({choices:items,selections:selected,decks:[],rows:[],ready:false,counts_confirmed:true,
      unresolved:[],warnings:[],note:'Fixture plan',token_note:'',totals:{waiting:0,missing:0},tokens:[],token_plan:[]},routeToken);
    return packingProgressView;
  };
  const group = (view, title) => view.picks.querySelectorAll('.pack-group')
    .find(g => (g.querySelector('h3') || g.querySelector('summary'))?.textContent === title);
  const names = root => root.querySelectorAll('li').map(row => row.querySelector('span').textContent);
  const selectPack = (view, title, checked) => {
    const row = view.picks.querySelectorAll('li').find(item => item.querySelector('span').textContent === title);
    assert(row,title); const input = row.querySelector('input'); input.checked = checked; input.fire('change');
  };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class UsualOpponentPickerUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_packing_suggests_unselected_opponents_once_before_the_status_groups(self):
        self.run_js("""
          const view = pack();
          assert.equal(view.picks.children[0].querySelector('h3').textContent,'Usual opponents');
          same(names(group(view,'Usual opponents')),['Gamma']);
          same(names(group(view,'Built')),['Alpha']);
          assert.equal(names(view.picks).filter(name => name === 'Gamma').length,1);
          assert(!view.picks.textContent.includes('missing'));
          same(view.selected,[{id:'casual/a',version:'target'}]);
          selectPack(view,'Gamma',true);
          assert(!group(view,'Usual opponents'));
          same(names(group(view,'Ideas')),['Gamma']);
          same(view.selected,[{id:'casual/a',version:'target'},{id:'casual/c',version:'target'}]);
        """)

    def test_packing_union_changes_with_selection_without_forgetting_versions_or_selecting_extra_decks(self):
        self.run_js("""
          const items = choices(); items[1].usual_opponents = ['product/d','casual/c'];
          const view = pack(items,[{id:'casual/a',version:'target'},{id:'casual/b',version:'target'}]);
          same(names(group(view,'Usual opponents')),['Gamma','Delta']);
          selectPack(view,'Alpha',false); same(names(group(view,'Usual opponents')),['Gamma','Delta']);
          selectPack(view,'Beta',false); assert(!group(view,'Usual opponents'));
          same(view.selected,[]);
        """)

    def test_packing_maximum_still_disables_suggested_unselected_decks(self):
        self.run_js("""
          const items = choices();
          for(let n=0;n<PACK_MAX-1;n++) items.push(choice('casual/x'+n,'Extra '+n));
          const selected = items.filter(item => item.id !== 'casual/c' && item.id !== 'product/d').slice(0,PACK_MAX)
            .map(item => ({id:item.id,version:'target'}));
          const view = pack(items,selected);
          assert.equal(view.selected.length,PACK_MAX);
          assert(group(view,'Usual opponents').querySelector('input').disabled);
          assert(!group(view,'Built').querySelector('input').disabled);
        """)

    def test_packing_uses_a_resolved_pairing_choice_in_both_directions(self):
        self.run_js("""
          const items = choices(); items[0].usual_opponents = ['pairing/alpha+beta'];
          items.push(choice('pairing/alpha+beta','First + Second','built',['casual/a'],{kind:'pairing',versions:['target']}));
          const view = pack(items);
          same(names(group(view,'Usual opponents')),['First + Second']);
          selectPack(view,'First + Second',true); assert(!group(view,'Usual opponents'));
          selectPack(view,'Alpha',false); same(names(group(view,'Usual opponents')),['Alpha']);
          same(view.selected,[{id:'pairing/alpha+beta',version:'target'}]);
        """)
