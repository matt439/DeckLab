"""Who sees what real page scripts over deterministic DOM and API responses."""
import json
import subprocess
import unittest

from decklab.tests.test_shell_ui import SETUP as SHELL
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

SETUP = SHELL + r"""
  let switches = [{owner:'home',thing:'decks',public:false},{owner:'home',thing:'accessories',public:false}];
  let sent = [], refreshes = [], previews = [], sharingReads = [], failSave = false, failRefresh = false, failPreview = false;
  let pendingPreview = null, pendingSave = null, incompleteSave = false;
  let previewAnswer = {available:true,counts:{decks:3},mentions:[{id:'casual/shop',title:'Shop Deck'}],more_mentions:0};
  const otherApi = api;
  api = async (path, options) => {
    if (path === '/api/visibility') {sharingReads.push(options); return {profile:state.profile.id,switches};}
    if (path.startsWith('/api/visibility/preview?')) {previews.push(path); if(failPreview) throw new Error('preview down');
      const query = new URLSearchParams(path.split('?')[1]);
      return {profile:state.profile.id,owner:query.get('owner'),thing:query.get('thing'),more_mentions:0,
        ...(await (pendingPreview || previewAnswer))};}
    if (path === '/api/me') {refreshes.push(path); if(failRefresh) throw new Error('refresh down');
      return {profile:state.profile.id,may:{...state.may,visibility:switches}};}
    if (path === '/api/profiles') {refreshes.push(path); return {profiles:PROFILES,admins:['Admin']};}
    return otherApi(path);
  };
  apiWrite = async (path,body,method) => {
    sent.push({path,body,method}); if(failSave) throw new ApiError(409, 'switch unavailable');
    if(pendingSave) await pendingSave;
    switches = switches.map(row => row.owner===body.owner && row.thing===body.thing ? {...row,public:body.public} : row);
    return incompleteSave ? {} : {profile:body.profile,switches};
  };
  const openVisibility = async (rows=switches) => {
    as('matt',false); switches=rows; state.may={...state.may,visibility:rows}; location.hash='#/visibility';
    await showVisibility(new URLSearchParams(),routeToken); await flush();
  };
  const sheet = () => document.querySelectorAll('dialog').at(-1);
  const answer = async (action) => { sheet().querySelector(`[data-action=${action}]`).click(); await flush(); };
  const row = (owner,thing) => main.querySelectorAll('[data-visibility-owner]').find(
    node => node.dataset.visibilityOwner===owner && node.dataset.visibilityThing===thing);
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class VisibilityUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_page_explains_public_readonly_deck_text_and_defaults_private(self):
        self.run_js(r"""
          await openVisibility();
          assert(main.textContent.includes('All categories private'));
          assert(main.textContent.includes('read-only access to everyone signed in to Deck Lab'));
          assert(main.textContent.includes('visitors on the home network, even without a chosen profile'));
          assert(main.textContent.includes('Away from home, sign-in is required'));
          assert(main.textContent.includes('archived Alternative cards and any substitution notes previously shared'));
          assert(main.textContent.includes('Only your collection can read the original archive text'));
          assert(main.textContent.includes('Your write-up can mention cards you own or ordered'));
          assert(main.textContent.includes('Sleeves, deck boxes and playmats'));
          for(const node of main.querySelectorAll('[data-visibility-owner]')) {
            assert.equal(node.querySelector('[data-public=false]').getAttribute('aria-pressed'),'true');
            assert.equal(node.querySelector('[data-public=true]').getAttribute('aria-pressed'),'false');
            assert(node.querySelector('[role=group]').getAttribute('aria-describedby').includes('public-audience'));
          }
          assert.equal(sent.length,0);
        """)

    def test_retired_game_history_switch_is_hidden_leaving_three_active_cards(self):
        self.run_js(r"""
          await openVisibility([
            {owner:'home',thing:'collection',public:false},
            {owner:'home',thing:'decks',public:false},
            {owner:'home',thing:'games',public:true},
            {owner:'home',thing:'accessories',public:false},
          ]);
          same(main.querySelectorAll('[data-visibility-thing]').map(node => node.dataset.visibilityThing),
            ['collection', 'decks', 'accessories']);
          assert(!main.textContent.includes('Game history'));
          assert(main.textContent.includes('All categories private'));
        """)

    def test_flip_is_one_put_then_me_and_roster_refresh_and_current_value_changes(self):
        self.run_js(r"""
          await openVisibility(); state.library={old:true};
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          assert.equal(sent.length,0,'nothing changes until Confirm'); await answer('confirm');
          same(sent,[{path:'/api/visibility',body:{profile:'matt',owner:'home',thing:'decks',public:true},method:'PUT'}]);
          same(refreshes.sort(),['/api/me','/api/profiles']);
          assert.equal(state.library,null);
          assert.equal(row('home','decks').querySelector('[data-public=true]').getAttribute('aria-pressed'),'true');
          assert.equal(document.activeElement, row('home','decks').querySelector('[data-public=true]'));
          assert(main.textContent.includes('1 of 2 categories public'));
          assert.equal(row('home','accessories').querySelector('[data-public=false]').getAttribute('aria-pressed'),'true');
          assert.equal(state.may.visibility[0].public,true);
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          assert.equal(sent.length,1,'clicking selected state writes nothing');
        """)

    def test_failure_keeps_previous_state_and_allows_retry(self):
        self.run_js(r"""
          await openVisibility(); failSave=true;
          const node=row('home','decks'); node.querySelector('[data-public=true]').fire('click'); await flush();
          await answer('confirm');
          assert(node.textContent.includes("Couldn't save: switch unavailable"));
          assert.equal(node.querySelector('[data-public=false]').getAttribute('aria-pressed'),'true');
          assert(node.querySelectorAll('button').every(button=>!button.disabled));
          assert.equal(refreshes.length,0);
          failSave=false; failRefresh=true;
          node.querySelector('[data-public=true]').fire('click'); await flush(); await answer('confirm');
          assert.equal(row('home','decks').querySelector('[data-public=true]').getAttribute('aria-pressed'),'true');
          assert(!main.textContent.includes("Couldn't save"),'a failed me refresh cannot misreport the saved flip');
        """)

    def test_public_asks_with_own_counts_and_purchase_mentions_before_one_put(self):
        self.run_js(r"""
          await openVisibility();
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          same(previews,['/api/visibility/preview?owner=home&thing=decks']);
          const text = sheet().textContent;
          assert(text.includes('Make decks Public?'));
          assert(text.includes('3 decks'));
          assert(text.includes('mention orders or purchases: Shop Deck'));
          assert(text.includes('visitors on the home network, even without a chosen profile'));
          assert(text.includes('Choose Private to remove this read access later'));
          assert.equal(row('home','decks').querySelector('[role=status]').textContent,'',
            'status clears as soon as the confirmation sheet opens');
          assert.equal(document.activeElement, sheet().querySelector('[data-action=cancel]'));
          assert.equal(sent.length,0);
          await answer('cancel');
          assert.equal(sent.length,0,'Keep private writes nothing');
          assert.equal(row('home','decks').querySelector('[data-public=false]').getAttribute('aria-pressed'),'true');
          assert(row('home','decks').querySelectorAll('button').every(button=>!button.disabled));
          previewAnswer={available:true,counts:{kit_rows:2,kit_pictures:1},mentions:[],more_mentions:0};
          row('home','accessories').querySelector('[data-public=true]').fire('click'); await flush();
          assert(sheet().textContent.includes('2 accessories (sleeves, deck boxes and playmats), 1 with pictures'));
          assert(sheet().textContent.includes('Make sleeves'));
          await answer('confirm');
          same(sent.map(s=>[s.body.owner,s.body.thing,s.body.public]),[['home','accessories',true]]);
        """)

    def test_failed_preview_still_offers_confirm_and_private_is_one_tap(self):
        self.run_js(r"""
          await openVisibility(); failPreview=true;
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          assert(sheet().textContent.includes("couldn't work out what this would show"));
          assert(sheet().textContent.includes('visitors on the home network, even without a chosen profile'));
          await answer('confirm');
          assert.equal(sent.length,1);
          assert.equal(row('home','decks').querySelector('[data-public=true]').getAttribute('aria-pressed'),'true');
          const opened = previews.length;
          previewAnswer={available:false,message:'Server says unknown.'}; failPreview=false;
          row('home','decks').querySelector('[data-public=false]').fire('click'); await flush();
          assert.equal(previews.length,opened,'turning Private asks nothing');
          assert.equal(document.querySelectorAll('dialog').length,0);
          same(sent.at(-1).body,{profile:'matt',owner:'home',thing:'decks',public:false});
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          assert(sheet().textContent.includes('Server says unknown.'));
          await answer('cancel');
          assert.equal(sent.length,2);
        """)

    def test_a_late_preview_cannot_open_over_another_page(self):
        self.run_js(r"""
          await openVisibility();
          let resolvePreview;
          pendingPreview = new Promise(resolve => { resolvePreview = resolve; });
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          assert.equal(previews.length,1);
          location.hash='#/library';
          resolvePreview(previewAnswer); await flush();
          assert.equal(document.querySelectorAll('dialog').length,0);
          assert.equal(sent.length,0);
        """)

    def test_already_open_confirmation_closes_when_leaving_and_old_controls_do_not_open_another(self):
        self.run_js(r"""
          await openVisibility();
          const oldSwitch=row('home','decks').querySelector('[data-public=true]');
          oldSwitch.fire('click'); await flush();
          assert(sheet().textContent.includes('Shop Deck'));
          closeAllSheets();
          as('user1',false);
          await flush();
          assert.equal(document.querySelectorAll('dialog').length,0);
          oldSwitch.fire('click'); await flush();
          assert.equal(previews.length,1);
          assert.equal(sent.length,0);
        """)

    def test_mismatched_or_incomplete_preview_does_not_claim_known_counts(self):
        self.run_js(r"""
          await openVisibility();
          previewAnswer={...previewAnswer,owner:'user2'};
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          assert(sheet().textContent.includes('Make public without preview'));
          assert(!sheet().textContent.includes('Shop Deck'));
          await answer('cancel');
          previewAnswer={available:true,counts:{}};
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush();
          assert(sheet().textContent.includes('Make public without preview'));
          assert(!sheet().textContent.includes('0 decks'));
          await answer('cancel');
        """)

    def test_account_switch_before_initial_read_finishes_does_not_replace_new_view(self):
        self.run_js(r"""
          as('matt',false); location.hash='#/visibility';
          let finish;
          api=()=>new Promise(resolve=>{finish=resolve;});
          const pending=showVisibility(new URLSearchParams(),routeToken);
          await flush();
          as('user1',false);
          main.textContent='New view';
          finish({profile:'matt',switches}); await pending;
          assert.equal(main.textContent,'New view');
          assert.equal(sent.length,0);
        """)

    def test_pending_save_blocks_old_events_in_other_categories(self):
        self.run_js(r"""
          await openVisibility();
          let finish;
          pendingSave = new Promise(resolve=>{finish=resolve;});
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush(); await answer('confirm');
          const accessory = row('home','accessories').querySelector('[data-public=true]');
          assert(accessory.disabled);
          accessory.fire('click'); await flush();
          assert.equal(previews.length,1);
          finish(); await flush();
          assert.equal(sent.length,1);
          assert(!row('home','accessories').querySelector('[data-public=true]').disabled);
        """)

    def test_incomplete_save_requires_read_only_check_before_accepting_current_setting(self):
        self.run_js(r"""
          await openVisibility();
          incompleteSave = true;
          row('home','decks').querySelector('[data-public=true]').fire('click'); await flush(); await answer('confirm');
          const previous = row('home','decks');
          assert(previous.textContent.includes('The save could not be confirmed'));
          assert.equal(previous.querySelector('[data-public=false]').getAttribute('aria-pressed'),'true');
          assert(previous.querySelector('[data-public=true]').disabled);
          const check = previous.querySelector('[data-visibility-check]');
          assert.equal(check.textContent,'Check saved sharing');
          assert.equal(document.activeElement,check);
          assert.equal(sent.length,1);
          check.click(); await flush();
          assert.equal(sent.length,1);
          assert.equal(sharingReads.at(-1).wakeHop,false);
          assert.equal(sharingReads.at(-1).cache,'no-store');
          assert(row('home','decks').textContent.includes('Current setting: Public.'));
          assert.equal(document.activeElement,row('home','decks').querySelector('[data-public=true]'));
          assert.equal(row('home','decks').querySelector('[data-public=true]').getAttribute('aria-pressed'),'true');
        """)

    def test_only_server_offered_controls_appear_and_empty_ready_list_has_no_buttons(self):
        self.run_js(r"""
          await openVisibility([{owner:'home',thing:'collection',public:false}]);
          assert.equal(main.querySelectorAll('[data-visibility-owner]').length,1);
          assert(main.textContent.includes('Collection and tokens'));
          assert.equal(row('home','decks'),undefined);
          await openVisibility([]);
          assert(main.textContent.includes('This profile has no sharing switches'));
          assert.equal(main.querySelectorAll('[data-public]').length,0);
          assert.equal(routeVisible(routeFor('visibility')),false);
        """)

    def test_avatar_and_phone_account_navigation_use_server_owned_controls(self):
        self.run_js(r"""
          document.body.append(el('a',{id:'menu-visibility'}));
          await openVisibility(); syncAccountMenu();
          assert.equal(byId('menu-visibility').hidden,false);
          assert(navRoutes('account').some(route=>route.path==='visibility'));
          state.may={...state.may,visibility:[]}; syncAccountMenu();
          assert.equal(byId('menu-visibility').hidden,true);
          assert(!navRoutes('account').some(route=>route.path==='visibility'));
        """)


if __name__ == "__main__":
    unittest.main()
