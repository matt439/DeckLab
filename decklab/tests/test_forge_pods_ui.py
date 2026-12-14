"""Four-player Forge pods through the actual page functions and isolated Node DOM.

All choices, plans and results are fixtures. No server, private records, network,
database or Forge process is used.
"""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = r"""
  clear(main); editor=null;
  state.profile={id:'matt',name:'Matt'}; state.profiles=[state.profile]; state.may=null;
  location.hash='#/forge-pods';
  history.replaceState=(saved,title,hash)=>{location.hash=hash;};
  const calls=[],writes=[];let readAnswer=null,writeAnswers=[];
  api=async(path,options)=>{calls.push({path,options});
    if(readAnswer instanceof Error)throw readAnswer;
    return typeof readAnswer==='function'?readAnswer(path,options):structuredClone(readAnswer);};
  apiWrite=async(path,body,method,options)=>{writes.push({path,body,options});const answer=writeAnswers.length>1?writeAnswers.shift():writeAnswers[0];
    if(answer instanceof Error)throw answer;return typeof answer==='function'?answer(path,body,options):structuredClone(answer);};
  toast=()=>{}; syncRunsPill=()=>{};
  const settle=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
  const liveCheck=async()=>{flushTimers();await settle();};
  const poll=async()=>{flushTimers();await settle();flushTimers();await settle();};
  const key='a'.repeat(64),otherKey='b'.repeat(64);
  const choices=['a','b','c','d','e'].map((letter)=>({id:'commander/'+letter,version:'target',
    title:'Deck '+letter.toUpperCase(),target_bracket:2,public:false,card_sha:letter.repeat(64)}));
  const packet=(extra={})=>({choices,results:[],forge:{ready:true,problem:null},
    simulations:{may_start:true,why_not:null},status:'none',key:null,sides:[],job:null,result:null,
    notice:null,error:null,game_choices:[16,32,64,128],default_games:16,...extra});
  const planned=(extra={})=>packet({key,sides:choices.slice(0,4),plan:{key,games:16,completed:0,remaining:16},...extra});
  const button=(text)=>main.querySelectorAll('button').find((node)=>node.textContent===text);
  const blocked=(node)=>!node||node.disabled||node.getAttribute('aria-disabled')==='true';
  const choose=(seat,index)=>{const select=main.querySelectorAll('.fp-deck')[seat];
    const option=select.querySelectorAll('option').find((node)=>node.textContent.includes(choices[index].title));
    assert(option,'available deck choice');select.value=option.getAttribute('value');select.fire('change');};
  const chooseFour=()=>{for(let seat=0;seat<4;seat++)choose(seat,seat);};
  const draw=async(extra={})=>{readAnswer=packet(extra);location.hash=extra.key?fpHref(extra.key):'#/forge-pods';
    await showForgePods(new URLSearchParams(extra.key?{key:extra.key}:{}),routeToken);await settle();};
  const summary={pods:13,counted:10,wins:8,draws:2,clock_stops:3,failed_batches:1,
    by_deck:Object.fromEntries(choices.slice(0,4).map((deck,i)=>[deck.id,{wins:[4,2,1,1][i],pods:10,
      rate:[.4,.2,.1,.1][i],range:[[.17,.69],[.06,.51],[.02,.4],[.02,.4]][i]}]))};
  const result={key,sides:choices.slice(0,4),games:16,planned:16,completed:13,remaining:3,
    summary,statistical_only:true,note:'Statistics only: four-player games do not replay exactly.'};
  const precons=[
    {id:'precon:one',title:'First Precon',source_url:'https://example.com/decks/one.json',source_name:'MTGJSON',card_sha:'1'.repeat(64)},
    {id:'precon:two',title:'Second Precon',source_url:'https://example.com/decks/two.json',source_name:'MTGJSON',card_sha:'2'.repeat(64)},
    {id:'precon:three',title:'Third Precon',source_name:'Forge bundled precon',card_sha:'3'.repeat(64)},
  ];
  const lineup={id:'published-precons',title:'Bracket 2 precons',target_bracket:2,precons};
  const preconSides=[choices[0],...precons];
  const preconPacket=(extra={})=>({choices:[choices[0]],lineups:[lineup],...extra});
  const selectLineup=(value=lineup.id)=>{
    const select=main.querySelector('#fp-lineup');select.value=value;select.fire('change');
  };
"""


@unittest.skipUnless(NODE, "Node.js is not installed")
class ForgePodsUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_choosing_checks_live_and_never_starts_games_before_explicit_start(self):
        self.run_js(r"""
          await draw();assert.equal(main.querySelectorAll('.fp-deck').length,4,main.textContent);
          assert.equal(button('Check this pod'),undefined);
          assert(blocked(button('Start')));
          assert(main.textContent.includes('target bracket 2'));
          writeAnswers=[planned(),planned({status:'queued',job:{status:'queued',done:0,total:16,may_stop:true}})];
          chooseFour();assert.equal(writes.length,0);
          assert(main.querySelector('.fp-plan').textContent.includes('Checking this pod'));
          await liveCheck();
          assert.equal(writes.length,1);assert.equal(writes[0].path,'/api/forge/pods/plan');
          same(writes[0].body,{decks:choices.slice(0,4).map(({id,version})=>({id,version})),games:16});
          const start=button('Start');assert(!blocked(start));start.click();start.click();await settle();
          assert.equal(writes.length,2);assert.equal(writes[1].path,'/api/forge/pods/run');
          same(writes[1].body,{decks:choices.slice(0,4).map(({id,version})=>({id,version})),games:16,expected_key:key});
          assert(main.querySelector('.fp-live'));
        """)

    def test_rapid_changes_debounce_into_one_live_check(self):
        self.run_js(r"""
          await draw();
          const altSides=[choices[0],choices[1],choices[2],choices[4]];
          writeAnswers=[planned({key:otherKey,sides:altSides,plan:{key:otherKey,games:16,completed:0,remaining:16}})];
          chooseFour();choose(3,4);
          assert.equal(writes.length,0);
          await liveCheck();
          assert.equal(writes.length,1);
          same(writes[0].body,{decks:altSides.map(({id,version})=>({id,version})),games:16});
          assert(!blocked(button('Start')));
        """)

    def test_changing_a_checked_pod_disables_start_and_ignores_stale_live_check(self):
        self.run_js(r"""
          await draw();
          const altSides=[choices[0],choices[1],choices[2],choices[4]];
          const pending=[];
          writeAnswers=[planned(),
            (path,body,options)=>new Promise(resolve=>pending.push({resolve,body,signal:options?.signal})),
            (path,body,options)=>new Promise(resolve=>pending.push({resolve,body,signal:options?.signal}))];
          chooseFour();await liveCheck();assert(!blocked(button('Start')));
          choose(3,4);assert(blocked(button('Start')));
          button('Start').click();await settle();
          assert.equal(writes.length,1,'an obsolete plan cannot start new choices');
          await liveCheck();assert.equal(writes.length,2);assert.equal(pending.length,1);
          const games=main.querySelector('#fp-games');games.value='32';games.fire('change');
          assert.equal(pending[0].signal.aborted,true);
          assert(blocked(button('Start')));
          await liveCheck();assert.equal(writes.length,3);assert.equal(pending.length,2);
          pending[0].resolve(planned({key:otherKey,sides:altSides,plan:{key:otherKey,games:16,completed:0,remaining:16}}));
          await settle();
          assert(blocked(button('Start')),'stale check reply must not enable Start');
          pending[1].resolve(planned({key:otherKey,sides:altSides,plan:{key:otherKey,games:32,completed:0,remaining:32}}));
          await settle();
          assert(!blocked(button('Start')));
          assert(main.querySelector('.fp-plan').textContent.includes('32 pod games'));
        """)

    def test_analysis_opens_the_scoped_chooser_with_its_deck_fixed_in_seat_one(self):
        self.run_js(r"""
          const deckSummary={id:choices[2].id,kind:'commander'};
          assert.equal(deckPodLink({summary:{...deckSummary,kind:'casual'},version:'target'}),null);
          location.hash=deckHref(deckSummary.id)+'&tab=analysis';
          deckScreen={view:{tab:'analysis'}};
          main.append(deckPodLink({summary:deckSummary,version:'target'}));
          readAnswer=packet({results:[result]});assert.equal(calls.length,0);
          button('Choose a pod').click();await settle();
          assert.equal(calls[0].path,'/api/forge/pods?deck=commander%2Fc');
          same(main.querySelectorAll('.fp-deck').map(select=>select.value),[fpChoiceKey(choices[2]),'','','']);
          assert(main.querySelector('#fp-deck-0').disabled);assert(blocked(button('Start')));
          const saved=main.querySelector('.fp-history').querySelector('a');
          assert.equal(saved.getAttribute('href'),fpHref(key,choices[2].id));
          readAnswer=packet({choices:choices.filter(deck=>deck.id!==choices[2].id)});
          await [...embeddedMatchupWatchers][0].refresh();
          same(main.querySelectorAll('.fp-deck').map(select=>select.value),['','','','']);
          assert(blocked(button('Start')));same(writes,[]);
        """)

    def test_embedded_pod_start_keeps_a_reloadable_deck_address(self):
        self.run_js(r"""
          const deck={summary:{id:choices[0].id,kind:'commander'},version:'target'};
          location.hash=fpDeckHref(deck.summary.id);deckScreen={view:{tab:'analysis',part:'pod'}};
          readAnswer=packet();main.append(deckPodLink(deck));await settle();
          for(let seat=1;seat<4;seat++)choose(seat,seat);
          const running=planned({status:'running',job:{done:3,total:16,may_stop:true}});
          writeAnswers=[planned(),running];await liveCheck();
          button('Start').click();await settle();assert.equal(writes.length,2);
          const query=new URLSearchParams(location.hash.split('?')[1]);
          assert.equal(query.get('pod'),key);assert.equal(query.get('part'),'pod');
          assert.equal(query.get('id'),deck.summary.id);
          stopMatchupRefresh();clear(main);readAnswer=running;
          main.append(deckPodLink(deck));await settle();
          assert.equal(calls.at(-1).path,'/api/forge/pods?key='+key+'&deck=commander%2Fa');
          assert(main.querySelector('.fp-live').textContent.includes('3 of 16'));
          assert(button('Stop'));assert.equal(writes.length,2);
        """)

    def test_start_finishing_on_cards_keeps_the_tab_and_follows_the_run_on_return(self):
        self.run_js(r"""
          const deck={summary:{id:choices[0].id,kind:'commander'},version:'target'};
          location.hash=fpDeckHref(deck.summary.id);deckScreen={view:{tab:'analysis',part:'pod'}};
          readAnswer=packet();main.append(deckPodLink(deck));await settle();
          for(let seat=1;seat<4;seat++)choose(seat,seat);
          let reply;writeAnswers=[planned(),()=>new Promise(resolve=>{reply=resolve;})];
          await liveCheck();button('Start').click();await settle();
          deckScreen.view={tab:'cards'};location.hash=deckHref(deck.summary.id);
          const running=planned({status:'running',job:{done:3,total:16,may_stop:true}});
          reply(running);await settle();assert.equal(location.hash,deckHref(deck.summary.id));
          deckScreen.view={tab:'analysis'};location.hash+='&tab=analysis';
          readAnswer=planned({status:'running',job:{done:5,total:16,may_stop:true}});
          await [...embeddedMatchupWatchers][0].refresh();
          assert(main.querySelector('.fp-live').textContent.includes('5 of 16'));
          assert.equal(calls.at(-1).path,'/api/forge/pods?key='+key+'&deck=commander%2Fa');
          assert(button('Stop'));assert.equal(writes.length,2);
        """)

    def test_one_saved_deck_can_review_and_start_against_published_precons(self):
        self.run_js(r"""
          await draw(preconPacket());selectLineup();choose(0,0);
          assert.equal(writes.length,0);
          assert(main.textContent.includes('awaiting qualification on the installed Forge engine'));
          assert(!main.querySelector('#fp-deck-0').parentNode.hidden);
          assert(main.querySelectorAll('.fp-deck').slice(1).every(node=>node.parentNode.hidden));
          assert(blocked(button('Start')));
          const plan=packet(preconPacket({key,lineup:lineup.id,sides:preconSides,
            plan:{games:16,completed:3,remaining:13,estimated_seconds:960}}));
          writeAnswers=[plan,{...plan,status:'queued',job:{done:3,total:16,may_stop:true}}];
          await liveCheck();
          assert.equal(writes.length,1);
          const body={decks:[{id:choices[0].id,version:'target'}],lineup:lineup.id,games:16};
          same({path:writes[0].path,body:writes[0].body},{path:'/api/forge/pods/plan',body});
          const review=main.querySelector('.fp-plan');
          for(const deck of precons)assert(review.textContent.includes(deck.title));
          assert(review.textContent.includes('Forge bundled precon'));
          same(review.querySelectorAll('a').map(link=>link.getAttribute('href')),precons.slice(0,2).map(deck=>deck.source_url));
          assert(review.textContent.includes('16 min for 13 remaining games with one Forge worker'));
          assert(!blocked(button('Start')));button('Start').click();await settle();
          same({path:writes[1].path,body:writes[1].body},{path:'/api/forge/pods/run',body:{...body,expected_key:key}});
          assert.equal(writes.length,2);
        """)

    def test_lineup_change_invalidates_a_checked_precon_pod(self):
        self.run_js(r"""
          await draw(preconPacket());selectLineup();choose(0,0);
          writeAnswers=[packet(preconPacket({key,lineup:lineup.id,sides:preconSides,plan:{games:16,completed:0,remaining:16}}))];
          await liveCheck();assert(!blocked(button('Start')));
          selectLineup('');assert(blocked(button('Start')));
          assert(main.querySelectorAll('.fp-deck').every(node=>!node.parentNode.hidden));
          assert.equal(main.querySelector('.fp-plan').textContent,'');
          selectLineup();assert(blocked(button('Start')));assert.equal(writes.length,1);
        """)

    def test_saved_precon_pod_names_lineup_and_verified_results_by_seat(self):
        self.run_js(r"""
          const bySeat={1:{wins:2,pods:4},2:{wins:1,pods:3},3:{wins:0,pods:3},4:{wins:0,pods:0}};
          const byDeck=Object.fromEntries(preconSides.map((deck,i)=>[deck.id,
            {...summary.by_deck[choices[i].id],...(i===0?{by_seat:bySeat}:{})}]));
          const saved={...result,lineup:lineup.id,sides:preconSides,summary:{...summary,by_deck:byDeck}};
          readAnswer=packet(preconPacket({key,lineup:lineup.id,sides:preconSides,status:'done',
            result:saved,results:[{...saved,key:otherKey}]}));
          location.hash='#/forge-pods?key='+key;
          await showForgePods(new URLSearchParams('key='+key),routeToken);await settle();
          assert(!main.querySelector('.fp-chooser'));assert(!main.querySelector('#fp-lineup'));assert(!main.querySelector('#fp-deck-0'));
          assert.equal(button('Start'),undefined);assert.equal(writes.length,0);
          const loaded=main.querySelector('.fp-results');
          for(const deck of preconSides)assert(loaded.textContent.includes(deck.title));
          assert(loaded.textContent.includes('10 counted pod games'));
          const seats=loaded.querySelector('.fp-seat-results');
          assert(seats.textContent.includes('Deck A by seat'));
          assert(seats.textContent.includes('Seat 1 · 2 wins in 4 counted pods'));
          assert(seats.textContent.includes('Seat 2 · 1 win in 3 counted pods'));
          assert(seats.textContent.includes('Seat 4 · no counted pod games'));
          assert(main.querySelector('.fp-history').textContent.includes('Third Precon'));
        """)

    def test_simulation_refusal_explains_start_without_any_run_or_plan_write(self):
        self.run_js(r"""
          const simulations={may_start:false,why_not:'Simulations are paused. Ask an admin to enable them.'};
          await draw({simulations});
          // Refusal is surfaced immediately before choosing 4 decks.
          assert(main.querySelector('.fp-blocked').textContent.includes(simulations.why_not));
          assert.equal(main.querySelector('.fp-blocked').hidden,false);
          assert(blocked(button('Start')));
          chooseFour();writeAnswers=[planned({simulations})];
          await liveCheck();
          assert(main.textContent.includes(simulations.why_not));
          const start=button('Start');assert(blocked(start));
          assert.equal(start.getAttribute('aria-describedby'),'fp-start-reason');
          assert(main.querySelector('#fp-start-reason').textContent.includes(simulations.why_not));
          start.click();await settle();
          assert.equal(writes.length,0);
        """)

    def test_results_name_each_deck_range_draws_and_statistics_only_caveat(self):
        self.run_js(r"""
          clear(main);main.append(fpResultPart(packet({key,result,sides:result.sides,status:'done'})));
          for(const deck of result.sides)assert(main.textContent.includes(deck.title));
          assert(main.textContent.includes('40%'));assert(main.textContent.includes('17–69%'));
          assert.equal(main.textContent.split('95% Wilson intervals').length-1,1);
          assert.equal(main.textContent.split('25% equal share').length-1,1);
          same(main.querySelector('.fp-axis-scale').children.map(n=>n.textContent),['0%','25%','100%']);
          assert(main.textContent.includes('10 counted pod games'));
          assert(main.textContent.includes('4 wins in 10 counted pods'));
          assert(main.textContent.includes('2 draws included'));assert(main.textContent.includes('3 clock stops excluded'));
          assert(main.textContent.includes('1 failed batch'));
          assert(/statistics only/i.test(main.textContent));assert(/cannot be replayed exactly/i.test(main.textContent));
          assert.equal(writes.length,0);assert.equal(calls.length,0);
        """)

    def test_share_rows_distinguish_zero_from_unknown_and_keep_revision_details_together(self):
        self.run_js(r"""
          const sides=result.sides.map(side=>({...side,card_sha:key}));
          const by_deck={...summary.by_deck,
            [sides[0].id]:{wins:0,rate:0,range:[0,.27]},
            [sides[1].id]:{wins:2,rate:.2,range:null},
            [sides[2].id]:{wins:1,rate:null,range:null}};
          const saved={...result,sides,summary:{...summary,by_deck}};
          const section=fpResultPart(packet({key,result:saved}));
          const rows=section.querySelectorAll('.fp-share');
          same(rows.map(row=>row.querySelector('h3').textContent),sides.map(side=>side.title));
          assert.equal(rows[0].querySelector('.fp-share-value').textContent,'0%');
          assert(rows[0].textContent.includes('Range 0–27%'));
          assert.equal(rows[1].querySelector('.fp-share-value').textContent,'20%');
          assert(rows[1].textContent.includes('Range unavailable'));
          assert(rows[2].textContent.includes('Share unavailable'));assert(!rows[2].querySelector('.fp-share-plot'));
          assert(!section.querySelector('.fp-shares').textContent.includes('List ID'));
          assert(section.querySelector('details').textContent.includes('List ID aaaaaaaa'));
          assert.equal(writes.length,0);assert.equal(calls.length,0);
        """)

    def test_stop_requires_confirmation_and_keeps_finished_result(self):
        self.run_js(r"""
          await draw({key,sides:result.sides,result,status:'running',
            job:{key,status:'running',done:3,total:16,may_stop:true}});
          assert(main.querySelector('.fp-live').textContent.includes('3'));
          let asked=0;ask=async()=>{asked++;return 'keep';};
          button('Stop').click();await settle();assert.equal(asked,1);assert.equal(writes.length,0);
          ask=async()=>{asked++;return 'stop';};writeAnswers=[packet({key,result,sides:result.sides,status:'done',notice:'Stopped.'})];
          button('Stop').click();await settle();assert.equal(asked,2);
          assert.equal(writes.length,1);same({path:writes[0].path,body:writes[0].body},{path:'/api/forge/pods/stop',body:{key}});
          assert(main.textContent.includes('Deck A'));assert(main.textContent.includes('40%'));
        """)

    def test_late_initial_read_cannot_replace_another_profiles_page(self):
        self.run_js(r"""
          let release;readAnswer=()=>new Promise(resolve=>{release=resolve;});
          const waiting=showForgePods(new URLSearchParams(),routeToken);await settle();
          state.profile={id:'user2',name:'User2'};
          clear(main).append(el('p',{text:'The other profile is here'}));
          release(packet({result,sides:result.sides,key,status:'done'}));await waiting;await settle();
          assert.equal(main.textContent,'The other profile is here');assert.equal(writes.length,0);
        """)

    def test_late_checked_plan_cannot_write_or_reveal_after_profile_switch(self):
        self.run_js(r"""
          await draw();let release;
          writeAnswers=[()=>new Promise(resolve=>{release=resolve;})];
          chooseFour();await liveCheck();assert.equal(writes.length,1);
          state.profile={id:'user2',name:'User2'};routeToken++;
          clear(main).append(el('p',{text:'New profile'}));
          release(planned());await settle();assert.equal(main.textContent,'New profile');
          assert.equal(writes.length,1);
        """)

    def test_unknown_or_distant_brackets_and_duplicate_deck_versions_cannot_be_checked(self):
        self.run_js(r"""
          await draw({choices:choices.map((deck,index)=>({...deck,target_bracket:index===3?null:2}))});
          chooseFour();await liveCheck();assert(blocked(button('Start')));
          assert(main.textContent.includes('Set a target bracket'));
          await draw({choices:choices.map((deck,index)=>({...deck,target_bracket:index===3?4:2}))});
          chooseFour();await liveCheck();assert(blocked(button('Start')));
          assert(main.textContent.includes('at most one apart'));
          await draw({choices:[...choices,{...choices[0],version:'owned'}]});chooseFour();
          const fourth=main.querySelectorAll('.fp-deck')[3];
          fourth.value=fourth.querySelectorAll('option').find(node=>node.textContent.includes('Alternative list')).getAttribute('value');
          fourth.fire('change');await liveCheck();assert(blocked(button('Start')));
          assert(main.textContent.includes('four different decks'));assert.equal(writes.length,0);
        """)

    def test_fresh_choices_invalidate_review_and_remove_a_deck_no_longer_visible(self):
        self.run_js(r"""
          await draw();writeAnswers=[planned()];
          chooseFour();await liveCheck();assert(!blocked(button('Start')));
          readAnswer=packet({choices:choices.filter(deck=>deck.id!=='commander/d')});await poll();
          assert(blocked(button('Start')));
          assert.equal(main.querySelectorAll('.fp-deck')[3].value,'');
          assert(!main.querySelector('.fp-chooser').textContent.includes('Deck D'));
          assert.equal(writes.length,1);
        """)

    def test_polling_privacy_refusal_removes_previously_visible_pod_contents(self):
        self.run_js(r"""
          await draw({key,sides:result.sides,result,status:'running',
            job:{key,status:'running',done:3,total:16,may_stop:true}});
          assert(main.textContent.includes('Deck A'));
          readAnswer=new ApiError(404,'No pod is available at this address.');await poll();
          assert(!main.textContent.includes('Deck A'));assert(!main.textContent.includes('40%'));
          assert(!main.querySelector('.fp-chooser'));assert.equal(writes.length,0);
        """)

    def test_uncertain_start_preserves_choices_and_requires_explicit_refresh_before_retry(self):
        self.run_js(r"""
          await draw();writeAnswers=[planned(),new Error('The connection ended.'),planned()];
          chooseFour();await liveCheck();button('Start').click();await settle();
          assert.equal(writes.length,2);assert(blocked(button('Start')));
          assert(main.textContent.includes('did not confirm whether the run started'));
          const selected=main.querySelectorAll('.fp-deck').map(node=>node.value);
          assert(selected.every(Boolean));button('Start').click();await liveCheck();assert.equal(writes.length,2);
          const readsBefore=calls.length;
          readAnswer=path=>{if(path==='/api/forge/pods?key='+key)throw new ApiError(404,'No saved pod run.');return packet();};
          button('Refresh').click();await settle();
          same(calls.slice(readsBefore).map(({path})=>path),['/api/forge/pods?key='+key,'/api/forge/pods']);
          assert.equal(JSON.stringify(main.querySelectorAll('.fp-deck').map(node=>node.value)),JSON.stringify(selected));
          await liveCheck();
          assert(!blocked(button('Start')));
          assert.equal(writes.length,3);assert.equal(writes[2].path,'/api/forge/pods/plan');
        """)

    def test_chooser_uses_history_for_empty_state_and_keeps_focus_on_a_saved_run(self):
        self.run_js(r"""
          await draw();const savedRuns=main.querySelector('.fp-history');
          assert.equal(main.querySelector('.fp-result').textContent,'');
          assert(savedRuns.textContent.includes('No saved pod runs yet.'));
          readAnswer=packet({results:[result,{...result,key:otherKey}]});await matchupRefresh.refresh();
          assert(!main.textContent.includes('No saved'));assert.equal(main.querySelector('.fp-result').textContent,'');
          const link=savedRuns.querySelectorAll('a')[1];link.focus();
          readAnswer=packet({results:[{...result,key:otherKey,summary:{...summary,counted:11}},result]});
          await matchupRefresh.refresh();
          assert(savedRuns.contains(document.activeElement));
          assert.equal(document.activeElement.getAttribute('href'),fpHref(otherKey));
          assert(document.activeElement.textContent.includes('11 counted pod games'));
          assert.equal(writes.length,0);
        """)

    def test_saved_run_bookmark_reads_its_key_and_history_links_saved_statistics(self):
        self.run_js(r"""
          readAnswer=packet({key,result,sides:result.sides,status:'done',results:[{...result,key:otherKey}]});
          location.hash='#/forge-pods?key='+key;
          await showForgePods(new URLSearchParams('key='+key),routeToken);await settle();
          assert(calls[0].path.includes('key='+key));assert(main.textContent.includes('40%'));
          assert(!main.querySelector('.fp-chooser'));
          const link=main.querySelector('.fp-history').querySelector('a');
          assert.equal(link.getAttribute('href'),'#/forge-pods?key='+otherKey);
          for(const deck of result.sides)assert(link.textContent.includes(deck.title));
          assert.equal(writes.length,0);
        """)

    def test_embedded_partial_sample_initializes_its_size_and_resumes_only_remaining_games(self):
        self.run_js(r"""
          const deck={summary:{id:choices[0].id,kind:'commander'},version:'target'};
          location.hash=fpDeckHref(deck.summary.id)+'&pod='+key;deckScreen={view:{tab:'analysis',part:'pod'}};
          readAnswer=packet({key,sides:result.sides,status:'done',
            result:{...result,games:32,planned:32,completed:9,remaining:23}});
          writeAnswers=[planned({plan:{key,games:32,completed:9,remaining:23}}),
            planned({status:'queued',job:{status:'queued',done:9,total:32,may_stop:true}})];
          main.append(deckPodLink(deck));await settle();await liveCheck();
          assert.equal(writes[0].body.games,32);
          assert(main.querySelector('.fp-plan').textContent.includes('9 of 32 planned pod games are already saved'));
          assert(main.querySelector('.fp-plan').textContent.includes('resumes the 23 remaining games'));
          button('Start').click();await settle();assert.equal(writes.length,2);
          assert.equal(writes[1].path,'/api/forge/pods/run');
          assert.equal(writes[1].body.games,32);assert.equal(writes[1].body.expected_key,key);
          assert(main.querySelector('.fp-live').textContent.includes('9 of 32'));
        """)

    def test_saved_permalink_is_read_only_for_partial_and_stopped_runs(self):
        self.run_js(r"""
          readAnswer=packet({key,sides:result.sides,status:'done',
            result:{...result,games:32,planned:32,completed:9,remaining:23,state:'stopped'}});
          location.hash=fpHref(key);
          await showForgePods(new URLSearchParams('key='+key),routeToken);await settle();await liveCheck();
          assert(!main.querySelector('.fp-chooser'));assert(!main.querySelector('select'));
          assert.equal(button('Start'),undefined);assert.equal(writes.length,0);
          assert(main.querySelector('.fp-results').textContent.includes('40%'));
          const stopped=packet({key,games:64,sides:choices.slice(0,4),status:'stopped',
            notice:'This pod was stopped before any games finished.'});
          await draw(stopped);await liveCheck();
          assert(!main.querySelector('.fp-chooser'));assert(!main.textContent.includes('Pod win shares'));
          assert(main.textContent.includes('stopped before any games finished'));assert.equal(writes.length,0);
        """)

    def test_complete_checked_sample_has_no_start_write(self):
        self.run_js(r"""
          await draw();writeAnswers=[planned({plan:{key,games:16,completed:16,remaining:0}})];
          chooseFour();await liveCheck();
          assert(main.querySelector('.fp-plan').textContent.includes('All 16 planned pod games are already saved'));
          assert(blocked(button('Start')));button('Start').click();await settle();
          assert.equal(writes.length,1);assert(!writes.some(({path})=>path.endsWith('/run')));
          assert(main.querySelector('#fp-start-reason').textContent.includes('all its planned games'));
        """)

    def test_saved_partial_and_stopped_results_keep_actual_completion_and_draw_denominator(self):
        self.run_js(r"""
          for(const state of ['stopped','failed','error']){
            clear(main);main.append(fpResultPart(packet({key,result:{...result,state},sides:result.sides,status:'done'})));
            const status=main.querySelector('.fp-completion').textContent;
            assert(status.includes('13 of 16 games completed · 10 counted'));
            assert(status.includes(state==='stopped'?'Stopped':'Run incomplete'));
            assert(main.querySelector('.fp-result-details').textContent.includes('3 planned games remaining'));
            assert(main.textContent.includes('Completed games are kept'));
            assert(main.textContent.includes('10 counted pod games'));assert(main.textContent.includes('2 draws included'));
            assert(main.textContent.includes('4 wins in 10 counted pods'));assert(main.textContent.includes('3 clock stops excluded'));
            assert(!main.textContent.includes('16 counted pod games'));
          }
          assert.equal(calls.length,0);assert.equal(writes.length,0);
        """)

    def test_landing_lists_visible_pods_running_now_with_exact_run_links_and_progress(self):
        self.run_js(r"""
          await draw({running:[{key:'pods:'+key,status:'running',title:'The visible pod',done:9,total:32},
            {key:'pods:'+otherKey,status:'running',hidden:true,title:'Hidden pod must stay hidden',done:1,total:16},
            {key:'pods:missing',status:'running',title:'Invalid key must not link',done:2,total:16}]});
          const link=main.querySelector('.fp-live').querySelector('a');assert(link);
          assert.equal(link.getAttribute('href'),'#/forge-pods?key='+key);
          assert(link.textContent.includes('The visible pod'));assert(link.textContent.includes('9 of 32 pod games completed'));
          assert(!main.textContent.includes('Hidden pod must stay hidden'));
          assert(!main.textContent.includes('Invalid key must not link'));assert.equal(writes.length,0);
        """)

    def test_unconfirmed_start_refresh_finds_exact_run_without_repeating_start(self):
        self.run_js(r"""
          await draw();writeAnswers=[planned(),new Error('Start response was lost.')];
          chooseFour();await liveCheck();button('Start').click();await settle();
          const before=calls.length;readAnswer=packet({key,sides:result.sides,status:'running',
            job:{key,status:'running',done:5,total:16,may_stop:true}});
          button('Refresh').click();await settle();
          same(calls.slice(before).map(({path})=>path),['/api/forge/pods?key='+key]);
          assert.equal(location.hash,'#/forge-pods?key='+key);
          assert(main.querySelector('.fp-live').textContent.includes('5 of 16'));
          assert(blocked(button('Start')));assert.equal(writes.length,2);
          assert.equal(writes.filter(({path})=>path.endsWith('/run')).length,1);
        """)

    def test_unmatched_pod_review_never_offers_start(self):
        self.run_js(r"""
          for(const reply of [planned({sides:[choices[0],choices[1],choices[2],choices[4]]}),
            planned({sides:[{...choices[0],version:'owned'},...choices.slice(1,4)]}),
            planned({plan:{games:32,completed:0,remaining:32}}), planned({plan:{games:16,remaining:16}}),
            planned({plan:{games:16,completed:3,remaining:16}})]){
            await draw();writeAnswers=[reply];
            chooseFour();await liveCheck();
            assert(blocked(button('Start')));assert(!main.textContent.includes('Ready to start'));
            assert(main.textContent.includes('did not return a reviewed pod'));
            assert(button('Try again'));
          }
          assert(!writes.some(({path})=>path.endsWith('/run')));
        """)

    def test_unmatched_start_requires_exact_read_and_preserves_the_choices(self):
        self.run_js(r"""
          await draw();
          const running=planned({status:'running',job:{done:3,total:16,may_stop:true}});
          writeAnswers=[planned(),{...running,key:otherKey}];
          chooseFour();await liveCheck();button('Start').click();await settle();
          assert.equal(location.hash,'#/forge-pods');
          assert(!main.textContent.includes('Playing this pod'));assert(blocked(button('Start')));
          assert(main.textContent.includes('did not confirm whether the run started'));
          const selected=main.querySelectorAll('.fp-deck').map(select=>select.value);
          let release;readAnswer=()=>new Promise(resolve=>{release=resolve;});
          const before=calls.length;button('Refresh').click();button('Refresh').click();await settle();
          assert.equal(calls.length,before+1);assert.equal(calls.at(-1).path,'/api/forge/pods?key='+key);
          release({...running,key:otherKey});await settle();
          assert.equal(location.hash,'#/forge-pods');assert(blocked(button('Start')));
          assert.deepEqual(main.querySelectorAll('.fp-deck').map(select=>select.value),selected);
          readAnswer=running;button('Refresh').click();await settle();
          assert.equal(location.hash,fpHref(key));assert(main.textContent.includes('Playing this pod'));
          assert.equal(writes.filter(({path})=>path.endsWith('/run')).length,1);
        """)

    def test_live_check_keeps_keyboard_focus_on_the_active_control(self):
        self.run_js(r"""
          await draw();let release;
          writeAnswers=[()=>new Promise(resolve=>{release=resolve;})];
          const fourth=main.querySelector('#fp-deck-3');fourth.focus();
          chooseFour();await liveCheck();
          release(planned());await settle();
          assert.equal(document.activeElement,fourth);
          assert(!blocked(button('Start')));
        """)

    def test_embedded_stop_rechecks_for_resume_and_completed_run_stays_clear(self):
        self.run_js(r"""
          const deck={summary:{id:choices[0].id,kind:'commander'},version:'target'};
          location.hash=fpDeckHref(deck.summary.id);deckScreen={view:{tab:'analysis',part:'pod'}};
          readAnswer=packet();main.append(deckPodLink(deck));await settle();
          for(let seat=1;seat<4;seat++)choose(seat,seat);
          const running=planned({status:'running',job:{done:8,total:16,may_stop:true,stop_handle:'stop:'+'9'.repeat(32)}});
          const stopped=packet({key,sides:choices.slice(0,4),status:'done',notice:'Stopped.',
            result:{...result,games:16,planned:16,completed:8,remaining:8,state:'stopped'}});
          const resumePlan=planned({key,sides:choices.slice(0,4),result:stopped.result,notice:'Stopped.',
            plan:{key,games:16,completed:8,remaining:8}});
          writeAnswers=[planned(),running,stopped,resumePlan];
          await liveCheck();button('Start').click();await settle();
          ask=async()=> 'stop';button('Stop').click();await settle();await liveCheck();
          assert.equal(writes.map(({path})=>path).join(','),
            '/api/forge/pods/plan,/api/forge/pods/run,/api/forge/pods/stop,/api/forge/pods/plan');
          assert(!blocked(button('Start')));
          assert(main.querySelector('.fp-plan').textContent.includes('8 of 16 planned pod games are already saved'));
          // A finished embedded pod reports completion clearly instead of a failed check.
          const finished=packet({key,sides:choices.slice(0,4),status:'done',
            result:{...result,games:16,planned:16,completed:16,remaining:0,state:'done'}});
          stopMatchupRefresh();clear(main);writes.length=0;
          location.hash=fpDeckHref(deck.summary.id)+'&pod='+key;readAnswer=finished;
          main.append(deckPodLink(deck));await settle();await liveCheck();
          assert.equal(writes.length,0);assert(blocked(button('Start')));
          assert(main.querySelector('#fp-start-reason').textContent.includes('all its planned games'));
          assert(!main.querySelector('#fp-start-reason').textContent.includes('did not complete'));
        """)

    def test_stop_confirmation_cannot_stop_a_replacement_of_the_same_pod(self):
        self.run_js(r"""
          const live=handle=>planned({status:'running',job:{done:3,total:16,may_stop:true,stop_handle:handle}});
          const firstHandle='stop:'+'1'.repeat(32),currentHandle='stop:'+'2'.repeat(32);
          await draw(live(firstHandle));let answer;ask=()=>new Promise(resolve=>{answer=resolve;});
          button('Stop').click();await settle();readAnswer=live(currentHandle);await matchupRefresh.refresh();
          answer('stop');await settle();assert.equal(writes.length,0);
          ask=async()=> 'stop';writeAnswers=[packet({key,result,sides:result.sides,status:'done',notice:'Stopped.'})];
          button('Stop').click();await settle();
          same(writes.map(({path,body})=>({path,body})),[{path:'/api/forge/pods/stop',body:{key,stop_handle:currentHandle}}]);
          assert(main.textContent.includes('Stopped.'));
        """)
