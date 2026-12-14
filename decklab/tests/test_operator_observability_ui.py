"""Operational reference UI with fake APIs and DOM: no real reports or records."""
import json
import subprocess
import unittest

from decklab.tests.test_shell_ui import SETUP
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ErrorReferenceUiTests(unittest.TestCase):
    def run_js(self, source):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + source, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_browser_reports_only_fixed_metadata_and_preserves_known_api_guidance(self):
        self.run_js(r'''
          location.hash='#/deck?id=PRIVATE_DECK&name=PRIVATE_NAME';
          const sent=[];fetch=async(path,options)=>{sent.push({path,options});return {ok:true};};
          const error=new TypeError('PRIVATE_MESSAGE /private/file.js');
          const failure=pageFailure(error);assert(await failure.sent);
          assert.equal(pageFailure(error),failure,'the same error has one reference');
          assert.equal(sent.length,1);same(Object.keys(JSON.parse(sent[0].options.body)).sort(),['page','reference','type']);
          const data=JSON.parse(sent[0].options.body);assert.equal(data.page,'deck');assert.equal(data.type,'TypeError');
          assert(/^[a-f0-9]{32}$/.test(data.reference));assert.equal(sent[0].path,'/api/errors/report');
          assert.equal(sent[0].options.headers['X-Deck-Lab'],'1');assert.equal(sent[0].options.credentials,'same-origin');
          assert(!JSON.stringify(sent).includes('PRIVATE'));assert(!failure.message.includes('PRIVATE'));
          for(const status of [0,400,403,404,409,503]){
            const known=pageFailure(new ApiError(status,'Actionable setup or refusal'));
            assert.equal(known.message,'Actionable setup or refusal');assert.equal(known.reference,null);
          }
          for(let i=0;i<6;i++)await pageFailure(new Error('PRIVATE')).sent;
          assert.equal(sent.length,6,'client reports have a six-per-minute cap');
        ''')

    def test_page_errors_hide_raw_browser_message_and_failed_delivery_is_honest(self):
        self.run_js(r'''
          document.body.append(el('div',{id:'page-errors'}));fetch=async()=>{throw Error('PRIVATE_TRANSPORT');};
          window.fire('error',{message:'PRIVATE_MESSAGE',filename:'/private/file.js',lineno:10,error:new Error('PRIVATE_MESSAGE')});
          await flush();const host=byId('page-errors');assert(host.textContent.includes('Reference '));
          assert(!host.textContent.includes('PRIVATE'));assert(!host.textContent.includes('file.js'));
          assert(host.textContent.includes('only on this device'));
          for(let i=0;i<5;i++)showPageError(new Error('PRIVATE'));
          await flush();assert.equal(host.children.length,3,'panels cannot grow without a bound');
          assert(!loadFailed('A panel',new Error('PRIVATE')).textContent.includes('PRIVATE'));
          assert(!errorBox('A panel',new Error('PRIVATE'),null).textContent.includes('PRIVATE'));
        ''')

    def test_settings_omits_developer_error_and_scan_diagnostic_panels(self):
        self.run_js(r'''
          as('matt',false);location.hash='#/settings';
          showFooter=()=>{};loadServerRestart=()=>{};settingsSimulations=()=>{};loadCommanderNightSettings=()=>{};
          loadPricingSettings=()=>{};loadSettingsMembers=()=>{};loadVisits=()=>{};loadReferenceFacts=()=>{};
          loadSettingsMaintenance=()=>{};
          let reads=[];api=async path=>{reads.push(path);return {};};
          showSettings(new URLSearchParams('part=system'),routeToken);await flush();
          assert.equal(byId('settings-errors'),null);
          assert.equal(byId('settings-scan-diagnostics'),null);
          assert(byId('settings-data-sources'));
          same(reads,[]);
        ''')
