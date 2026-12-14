"""Component arrival checks stay canonical inside To check and enforce all edit guards.

Real page functions with deterministic DOM/API doubles; no browser or data writes.
"""
import unittest

from decklab.tests import test_receipt_check_targets_ui as support
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ReceiptInlineChecksUiTests(unittest.TestCase):
    def run_js(self, scenario):
        support.ReceiptCheckTargetUiTests.run_js(self, r'''
          const changeCheck=(comp,index,checked)=>{const input=comp.checkBoxes[index];input.checked=checked;input.fire('change');return input;};
          const onlyCanonical=(comp,inputs=comp.checkBoxes)=>{
            const found=canonicalChecks(comp);assert.equal(found.length,comp.c.checks.length);
            assert.equal(new Set(found).size,found.length);
            for(const input of inputs)assert.equal(found.filter(node=>node===input).length,1);
          };
          const noNestedControls=comp=>{
            comp.checkBoxes.forEach((input,index)=>{
              assert(comp.checkLabels[index].contains(input));assert.equal(input.parentNode,comp.checkLabels[index]);
              for(let node=comp.checkLabels[index].parentNode;node&&node!==comp.section;node=node.parentNode)
                assert(!['label','button'].includes(node.tag),'Canonical check must not nest in another control');
            });
          };
        ''' + scenario)

    def test_component_checks_stay_in_to_check_and_never_mutate_card_copies(self):
        self.run_js(r'''
          let writes=0;apiWrite=async()=>{writes++;};const v=draw(),c=v.comps[0],inputs=[...c.checkBoxes];
          const before=JSON.stringify(c.rows.map(row=>row.values)),tickStates=c.rows.map(row=>row.ticked);
          for(const input of inputs) assert(c.checkPanel.contains(input));
          changeCheck(c,0,true);assert.equal(c.checks[0],true);assert.equal(c.checks[1],false);
          assert.equal(JSON.stringify(c.rows.map(row=>row.values)),before);same(c.rows.map(row=>row.ticked),tickStates);
          assert.equal(rcptProgress(v).ticked,0);assert.equal(writes,0);onlyCanonical(c,inputs);noNestedControls(c);
          changeCheck(c,0,false);assert.equal(c.checks[0],false);
        ''')

    def test_checks_still_gate_whole_component_when_only_another_original_row_arrived(self):
        self.run_js(r'''
          const v=draw(),c=v.comps[0];rcptTick(v,c,c.rows[0],true);
          assert(!c.rows[1].ticked);assert.equal(rcptRequest(v).components[0].verified,false);
          assert(rcptClientBlockers(v).some(item=>item.text.includes('2 checks not ticked: Check exact art')));
          assert(v.recordReason.textContent.includes('2 checks not ticked'));
          assert(!v.recordReason.textContent.includes('General Alpha reminder'), 'sticky bar uses concise summary');
          changeCheck(c,0,true);assert.equal(rcptRequest(v).components[0].verified,false);changeCheck(c,1,true);
          const sent=rcptRequest(v).components[0];assert.equal(sent.verified,true);same(sent.take,[{row:1}]);
          assert(!JSON.stringify(sent).includes('check_targets'));assert(!JSON.stringify(sent).includes('row_sha256'));
          assert(!c.rows[1].ticked);
        ''')

    def test_pictures_list_splits_and_filters_preserve_canonical_check_controls_and_focus(self):
        self.run_js(r'''
          const v=draw(),c=v.comps[0],inputs=[...c.checkBoxes],labels=[...c.checkLabels];
          for(const layout of ['pictures','list']){
            v.layout=layout;rcptRefreshAll(v);onlyCanonical(c,inputs);noNestedControls(c);
            assert.equal(c.checkLabels[0],labels[0]);assert.equal(c.checkLabels[1],labels[1]);
          }
          inputs[0].focus();rcptSplit(v,c,c.rows[0],1);assert.equal(document.activeElement,inputs[0]);
          rcptSetFilter(v,'ticked');assert.equal(document.activeElement,inputs[0]);onlyCanonical(c,inputs);
          await rcptMerge(v,c,c.rows[1]);onlyCanonical(c,inputs);
        ''')

    def test_unselected_component_rejects_check_changes_until_selected(self):
        self.run_js(r'''
          const d=targeted();d.components.push({...d.components[0],id:'cards-2',checks:[],check_targets:[],
            rows:d.components[0].rows.map(row=>({...row})),pictures:[...d.components[0].pictures]});
          const v=draw(d),c=v.comps[0],inputs=[...c.checkBoxes],arrived=c.section.querySelector('.rcpt-arrived').querySelector('input');
          assert.equal(c.selected,false);changeCheck(c,0,true);assert.equal(c.checks[0],false);assert.equal(inputs[0].checked,false);
          arrived.checked=true;arrived.fire('change');assert(c.selected);changeCheck(c,0,true);assert(c.checks[0]);
          arrived.checked=false;arrived.fire('change');changeCheck(c,0,false);
          assert.equal(c.checks[0],true);assert.equal(inputs[0].checked,true);onlyCanonical(c,inputs);
        ''')

    def test_stale_detached_profile_route_busy_or_reload_events_cannot_change_saved_check_state(self):
        self.run_js(r'''
          for(const mode of ['detached','retired','profile','route','busy','reload']){
            state.profile={id:'matt',name:'Matt'};state.may=null;const v=draw(),c=v.comps[0],check=c.checkBoxes[0];
            if(mode==='detached')check.remove();if(mode==='retired')draw();if(mode==='profile')state.profile={id:'user1',name:'User1'};
            if(mode==='route')routeToken++;if(mode==='busy')v.busy=true;if(mode==='reload')v.reloadRequired=true;
            check.checked=true;check.fire('change');assert.equal(c.checks[0],false,mode);assert.equal(check.checked,false,mode);
            assert(c.rows.every(row=>!row.ticked));assert.equal(c.rows[0].values.quantity,'2');assert.equal(c.rows[1].values.quantity,'1');
          }
        ''')


if __name__ == "__main__":
    unittest.main()
