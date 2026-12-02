"""Deck-page packed-token entry, confirmations and physical sleeve guidance."""
import unittest

from decklab.tests import test_feature_ui_tokens as token_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckTokenPackingUiTests(unittest.TestCase):
    def run_js(self, scenario):
        token_ui.TokensUiTests.run_js(self, token_ui.TokensUiTests.TOKENS + r"""
          const choice = extra => ({row: 0, front: 'Zombie', back: 'Zombie Knight', set: '', number: '',
            quantity: 8, free: 6, packed: 2, ...extra});
          const packed = extra => ({written: true, expect: 'b'.repeat(64), tokens_sha256: 'a'.repeat(64),
            lines: [{text:'2 Zombie // Zombie Knight', quantity:2, rows:[{row:0,front:'Zombie',back:'Zombie Knight',quantity:2}]}],
            choices: [choice()], ...extra});
          const data = (token = packed(), needs = deckTokensResult.needs) => ({summary:{id:'casual/zed', player:'user'},
            tokens:{...deckTokensResult, needs, packed:token}});
          const mount = (value = data()) => {
            closeAllSheets();clear(main);location.hash='#/deck?id=casual/zed';state.may=null;
            state.profile={id:'matt', space:'home'};
            deckScreen={data:value};
            const section=tokensSection(value);main.append(section);return section;
          };
          const opened = value => {
            const section=mount(value);
            button(section,'Change packed token cards…').click();
            return sheets().at(-1);
          };
          const receipt = extra => ({saved:true,id:'casual/zed',revision:2,token_cards:'3 Zombie // Zombie Knight',...extra});
        """ + scenario)

    def test_allocation_can_be_corrected_after_the_deck_stops_making_that_token(self):
        self.run_js(r"""
          const section=mount(data(packed(), []));
          assert(section.textContent.includes('No tokens or reminders are linked'));
          assert(section.textContent.includes('Packed: 2 Zombie // Zombie Knight'));
          assert(button(section,'Change packed token cards…'));
        """)

    def test_an_empty_incomplete_counter_estimate_stays_visible(self):
        self.run_js(r"""
          const value=data(packed(),[]);
          value.tokens.counters={incomplete:true,needs:[],owned:{ready:false,words:'Some cards could not be checked.'}};
          const section=mount(value).querySelector('.deck-counters');
          assert.equal(section.querySelector('summary').textContent,'Counters and dice');
          assert(section.textContent.includes('Some cards could not be checked.'));
          assert(!section.querySelector('.token-counters'));
          assert.equal(tokenCountersPart({needs:[]}),null);
        """)

    def test_same_faces_with_different_sleeving_instructions_stay_separate(self):
        self.run_js(r"""
          const front=need('Zombie','ready','', {cards:[
            {...card('Zombie','Zombie Knight',1,'front','agrees'),row:0},
            {...card('Zombie','Zombie Knight',1,'front','agrees'),row:1}]});
          const back=need('Zombie Knight','ready','', {cards:[
            {...card('Zombie','Zombie Knight',1,'back','agrees'),row:1}]});
          const section=mount(data(packed(),[front,back]));
          const grab=section.querySelectorAll('.token-grab').find(list=>list.getAttribute('aria-label')==='Grab');
          const lines=grab.querySelectorAll('li').map(line=>line.textContent);
          same(lines,[
            'Grab Zombie / Zombie Knight ×1, Zombie side only, can be sleeved',
            'Grab Zombie / Zombie Knight ×1, Zombie side (both sides used)']);
        """)

    def test_write_stays_open_and_uses_a_single_explicit_confirmation(self):
        self.run_js(r"""
          const sheet=opened(data(packed({choices:[choice({packed:7})]})));
          const input=sheet.querySelector('input');
          assert.equal(input.value,'7','show the recorded overcommitted count');
          let release, writes=0, routed=0;
          route=()=>{routed++;};
          apiWrite=()=>{writes++;return new Promise(resolve=>{release=resolve;});};
          button(sheet,'Save').click();await settle();
          assert.equal(writes,0);
          input.value='3';const old=button(sheet,'Save');old.click();old.fire('click');
          assert.equal(writes,1);assert(input.disabled);
          sheet.querySelector('.sheet-close').click();
          assert(sheet.isConnected);
          release(receipt());await settle();
          assert(!sheet.isConnected);assert.equal(routed,1);
          old.fire('click');assert.equal(writes,1);
        """)

    def test_uncertain_save_requires_a_deck_reload_and_never_replays(self):
        self.run_js(r"""
          for(const reply of [receipt({id:'casual/other'}), receipt({token_cards:'2 Zombie'}),
            new ApiError(409,'The token cards changed'), Error('Response lost')]){
            const sheet=opened();let writes=0,routed=0;route=()=>{routed++;};
            apiWrite=async()=>{writes++;if(reply instanceof Error)throw reply;return reply;};
            sheet.querySelector('input').value='3';
            const save=button(sheet,'Save');save.focus();save.click();await settle();
            assert(sheet.isConnected);assert(!button(sheet,'Save'));
            assert(button(sheet,'Reload deck'));assert.equal(document.activeElement.getAttribute('role'),'alert');
            save.fire('click');assert.equal(writes,1);assert.equal(routed,0);
            button(sheet,'Reload deck').click();assert.equal(routed,1);
          }
        """)

    def test_owner_change_closes_the_editor_and_late_receipt_cannot_refresh(self):
        self.run_js(r"""
          const sheet=opened();let finish,writes=0,routed=0;route=()=>{routed++;};
          apiWrite=()=>{writes++;return new Promise(resolve=>{finish=resolve;});};
          sheet.querySelector('input').value='3';button(sheet,'Save').click();
          closeAllSheets();state.profile={id:'user2',space:'user2'};
          assert(!sheet.isConnected);
          finish(receipt());await settle();assert.equal(writes,1);assert.equal(routed,0);
          assert(!document.querySelector('#toast').textContent.includes('saved'));
        """)

    def test_visible_other_space_uses_its_read_only_token_list(self):
        self.run_js(r"""
          const other=data();
          other.summary={id:'user2/casual/zed',space:'user2'};
          state.profile={id:'matt',space:'home'};
          state.may={spaces:['home'],deck_spaces:['home'],see_inventory:['home','user2']};
          const section=tokensSection(other), link=section.querySelector('.deck-tokens-edit').querySelector('a');
          assert.equal(link.getAttribute('href'),'#/tokens?space=user2');
          assert.equal(link.textContent,'View tokens');
          assert(!button(section,'Change packed token cards…'));
        """)
