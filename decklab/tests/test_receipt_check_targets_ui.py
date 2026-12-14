"""Arrival checks stay cleanly in the part-level To check box, even when legacy target proofs are sent."""
import unittest

from decklab.tests import test_receipts_ui
from decklab.tests.test_workspace_ui import NODE


SETUP = r'''
  const targeted = () => {
    const data=delivery(), c=data.components[0];
    c.rows.forEach(row=>{row.condition='NM';row.language='en';row.notes='';});
    c.rows[1].name='Alpha';c.rows[1].collector_number='2';
    c.checks=['Check exact art','General Alpha reminder'];
    c.check_targeting={available:true,payload_sha256:'a'.repeat(64),row_sha256s:['b'.repeat(64),'c'.repeat(64)]};
    c.check_targets=[{row:2,row_sha256:'c'.repeat(64)},null];
    return data;
  };
  const draw = (data=targeted()) => {clear(main);return drawReceipt(data,routeToken);};
  const canonicalChecks = c => c.section.querySelectorAll('.rcpt-check').map(label=>label.querySelector('input'));
'''


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ReceiptCheckTargetUiTests(unittest.TestCase):
    def run_js(self, scenario):
        test_receipts_ui.ReceiptBoardTests.run_js(self, SETUP + scenario, draw=False)

    def test_checks_stay_in_to_check_without_injecting_into_tiles_sheets_or_selected_summary(self):
        self.run_js(r'''
          let reads=0,writes=0;api=async()=>{reads++;};apiWrite=async()=>{writes++;};
          const v=draw(),c=v.comps[0];
          assert.equal(main.querySelector('.rcpt-row-checks'),null);
          assert.equal(canonicalChecks(c).length,2);
          for(const input of c.checkBoxes) assert(c.checkPanel.contains(input));
          assert(c.checkPanel.contains(c.checksDone), 'All checks done lives inside To check');
          assert(c.checkPanel.textContent.includes('Check exact art'));
          assert(c.checkPanel.textContent.includes('General Alpha reminder'));
          c.rows.forEach(row=>assert.equal(rcptFlag(c,row),''));
          rcptOpenSheet(v,c,c.rows[1]);
          assert.equal(v.sheet.sheet.body.querySelector('.rcpt-row-checks'),null);
          assert.equal(v.selectedFacts.querySelector('.rcpt-row-checks'),null);
          v.sheet.sheet.close();
          v.layout='list';rcptRefreshAll(v);
          assert.equal(main.querySelector('.rcpt-row-checks'),null);
          assert.equal(canonicalChecks(c).length,2);
          assert.equal(reads,0);assert.equal(writes,0);
        ''')

    def test_legacy_or_malformed_target_proofs_keep_component_wide_verification_without_leaking_proofs(self):
        self.run_js(r'''
          for(const mutate of [
            c=>{delete c.check_targets;delete c.check_targeting;},
            c=>{c.check_targets=[];},c=>{c.check_targets[0].row_sha256='bad';},
            c=>{c.check_targeting.available=false;}]) {
            const d=targeted();mutate(d.components[0]);const v=draw(d),c=v.comps[0];
            assert.equal(main.querySelector('.rcpt-row-checks'),null);
            assert.equal(canonicalChecks(c).length,2);
            c.rows[0].ticked=true;assert.equal(rcptRequest(v).components[0].verified,false);
            assert(rcptClientBlockers(v).some(x=>x.text.includes('2 checks not ticked: Check exact art')));
            c.checks=[true,true];assert.equal(rcptRequest(v).components[0].verified,true);
            assert(!JSON.stringify(rcptRequest(v)).includes('check_targets'));
            assert(!JSON.stringify(rcptRequest(v)).includes('row_sha256'));
          }
        ''')

    def test_drafts_do_not_carry_association_authority_and_resume_restores_component_checks(self):
        self.run_js(r'''
          const v=draw(),c=v.comps[0];c.checks=[true,false];c.rows[1].values.collector_number='99';
          rcptChanged(v);const raw=[...store.values()].find(value=>value.includes('"comps"'));assert(raw);
          assert(!raw.includes('check_targets'));assert(!raw.includes('row_sha256'));assert(!raw.includes('payload_sha256'));
          const draft=JSON.parse(raw);const next=draw();rcptApplyDraft(next,draft);
          assert.equal(next.comps[0].checks[0],true);
          assert.equal(next.comps[0].checkBoxes[0].checked,true);
          assert.equal(next.comps[0].checkBoxes[1].checked,false);
          assert.equal(main.querySelector('.rcpt-row-checks'),null);
        ''')

    def test_nonpending_product_and_read_only_checks_stay_visible_without_controls(self):
        self.run_js(r'''
          for(const kind of ['product','cards']) {
            const d=targeted(),c=d.components[0];c.kind=kind;c.status='received';c.items=[];
            state.may={admin:false,receipts:false};const v=draw(d);
            assert.equal(main.querySelector('.rcpt-row-checks'),null);
            assert(main.textContent.includes('Check exact art'));
            assert.equal(main.querySelector('.rcpt-check input'),null);
          }
        ''')
