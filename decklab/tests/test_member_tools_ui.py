"""Member-only personal controls preserve page/profile ownership and make no saved plan."""
import json
import subprocess
import unittest

from decklab.tests.test_accounts_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class MemberToolsUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_home_and_other_public_space_have_no_personal_download(self):
        self.run_js("""
          as('matt',MAY.admin);assert.equal(memberOwnSpace(),false);
          as('user2',MAY.user2);assert.equal(memberOwnSpace(),true);
          const cv={space:'home',editable:false,kind:'find',data:{},query:new URLSearchParams(),profile:'user2',token:routeToken};
          assert(!colHead(cv,new URLSearchParams()).map(x=>x?.textContent||'').join('').includes('Download my space'));
          let calls=0;api=async()=>{calls++;};await downloadMemberSpace(cv);assert.equal(calls,0);
        """)

    def test_late_download_does_not_cross_route(self):
        self.run_js("""
          let resolve;api=()=>new Promise(done=>resolve=done);
          as('user2',MAY.user2);const cv={space:'user2',profile:'user2',token:routeToken,message:el('div')};
          let downloaded=0;URL.createObjectURL=()=>{downloaded++;return 'blob:synthetic';};
          const pending=downloadMemberSpace(cv);routeToken++;resolve({});await pending;
          assert.equal(downloaded,0);assert.equal(cv.personalBusy,false);
        """)
