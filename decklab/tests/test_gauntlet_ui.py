"""The deck page's Forge gauntlet (web/gauntlet.js) through its real renderers over an isolated
Node DOM: the missing catalogue's command, the standard benchmark, archived samples, the groups and opponents, and a
run's poll and Stop. Every answer is a fixture; no live server, network, configuration, database or simulation
is used.

Run with python scripts/test_fixtures.py decklab.tests.test_gauntlet_ui.
"""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

# A fixed 2 Nov of this year at noon UTC: 2 Nov in every time zone the PC and CI run in, and no year shown.
DAY = "const day=`${new Date().getFullYear()}-11-02T12:00:00Z`;const hasClass=(n,c)=>!!n&&(n.getAttribute('class')||'').split(' ').includes(c);"


SETUP = PAGE + """
  clear(main);editor=null;state.profile={id:'matt',name:'Matt'};state.may=null;
  const calls=[],writes=[];let answers=[];
  api=async path=>{calls.push(path);const next=answers.length>1?answers.shift():answers[0];
    if(next instanceof Error)throw next;return structuredClone(next);};
  apiWrite=async(path,body)=>{writes.push({path,body});return structuredClone(answers[0]);};
  toast=()=>{};
  const settle=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
  const sha='a'.repeat(64);
  const base=(extra={})=>({deck:{id:'casual/test',version:'target',title:'Test Deck',card_sha:sha},format:'constructed',
    build_command:'python -m decklab.lib.forge gauntlet build --format constructed',credit:'Average decks from EDHREC.',
    options:{sizes:[12,24,36],colours:'WUBRG',styles:['aggro','midrange','control','combo','ramp'],
      tiers:['precon','easy','medium','hard','very hard'],budgets:['fixed:50','fixed:100','fixed:200']},
    default_budget:'fixed:100',default_size:24,forge:{ready:true},catalogue:{playable:3},is_standard:true,
    sample:{id:'sample:0123456789ab',size:24,filters:{colours:null,styles:null,tiers:['hard','medium']},decks:3},
    opponents:[],groups:{},games:0,note:null,notes:[],status:'none',job:null,notice:null,error:null,
    budgets:{'fixed:100':{games:100,new_games:300,minutes:[3,5]}},...extra});
  const rate=(value)=>({value,low:value-.1,high:value+.1});
  const opponent=(id,title,value,source)=>({id,title,tier:'medium',identity:'R',style:'aggro',games:100,rate:rate(value),
    lead:null,not_meaningful:false,problem:null,source});
  const played=()=>base({games:300,note:'Each range covers these 3 sampled opponents only, not every deck of that colour.',
    opponents:[opponent('gauntlet:edhrec/krenko-core','Krenko, Mob Boss',.3,{kind:'edhrec',url:'https://edhrec.com/average-decks/krenko/core',rank:4,decks:12000}),
      opponent('gauntlet:precon/x','Some Precon',.5,{kind:'mtgjson',url:null}),
      opponent('gauntlet:forge/duels/y','Some Duel',.7,{kind:'forge'})],
    groups:{colour:[{key:'R',label:'Red',opponents:3,games:300,rate:.5,low:.4,high:.6,spread:[.3,.7],note:'overlapping'}],
      style:[{key:'aggro',label:'Aggro',opponents:1,games:100,rate:.3,low:.2,high:.4,spread:[.3,.3],note:'one opponent, not a group'}],
      identity_size:[],tier:[]}});
  const draw=async()=>{const node=gauntletSection({summary:{id:'casual/test',title:'Test Deck'},version:'target'});
    main.append(node);await settle();return node;};
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class GauntletUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_a_saved_run_link_opens_analysis_at_the_gauntlet(self):
        self.run_js("""
          answers=[base()];const jumps=[];jumpTo=(id)=>jumps.push(id);
          open('#/deck?id=casual%2Ftest&v=target&part=gauntlet');await settle();
          flushTimers();
          assert.equal(panel('analysis').hidden,false);assert.equal(panel('cards').hidden,true);
          assert(panel('analysis').querySelector('#sec-gauntlet'));
          same(jumps,['sec-gauntlet']);
          assert.equal(parseHash().params.get('part'), 'gauntlet');
          assert.equal(parseHash().params.get('tab'), 'analysis');
        """)

    def test_deck_entry_opens_the_gauntlet_without_starting_a_run(self):
        self.run_js("""
          answers=[base()];const jumps=[];jumpTo=id=>jumps.push(id);
          open('#/deck?id=casual%2Ftest');
          const entry=()=>main.querySelector('.deck-head-actions')
            .querySelector('a[aria-label="Test deck with Forge gauntlet"]');
          const shortcut=entry();
          assert.equal(tab('cards').getAttribute('aria-selected'),'true');
          assert(shortcut);
          assert.equal(shortcut.textContent,'Test');
          assert.equal(main.querySelector('.deck-top').querySelector('.btn-feature'),null);
          tab('analysis').click();await settle();
          assert.equal(entry(),shortcut);
          const analysis=panel('analysis');
          const href=shortcut.getAttribute('href');
          assert.equal(href, '#/deck?id=casual%2Ftest&v=target&tab=analysis&part=gauntlet');
          assert(!analysis.querySelectorAll('a').some(a=>a.getAttribute('href')===href));
          assert(!analysis.querySelector('#sec-gauntlet'));
          assert(!calls.some(path=>path.startsWith('/api/gauntlet?')));
          state.scroll.set(href,{y:700});
          shortcut.fire('click',{ctrlKey:true});
          assert(state.scroll.has(href));
          shortcut.click();
          assert(!state.scroll.has(href));
          open(href);await settle();flushTimers();
          const section=panel('analysis').querySelector('#sec-gauntlet');
          assert(panel('analysis').querySelector('.deck-tests').open);
          assert(buttonText(section,'Start Forge gauntlet'));
          assert(section.querySelector('.gt-time').textContent.includes('300 new games'));
          same(jumps,['sec-gauntlet']);
          assert.equal(parseHash().params.get('part'),'gauntlet');
          entry().click();
          same(jumps,['sec-gauntlet','sec-gauntlet']);
          assert.equal(calls.filter(path=>path.startsWith('/api/gauntlet?')).length,1);
          assert.equal(writes.length,0);
          const half=makePage();half.summary.id='product/fdn-beginner-box/cats';
          clear(main);drawDeck(half, {tab:'cards',filter:'all'});
          assert.equal(entry(),null);
        """)

    def test_only_the_selected_deck_shows_its_test_results_after_navigation(self):
        self.run_js("""
          const pending = new Map();
          api = async path => {
            if (path.startsWith('/api/gauntlet?')) {
              const id = new URLSearchParams(path.split('?')[1]).get('id');
              return new Promise(resolve => pending.set(id, resolve));
            }
            return path === '/api/decks' ? {decks: []} : {tests: []};
          };
          const loadDeck = id => {
            clear(main); routeToken++;
            location.hash = deckHref(id, 'target') + '&tab=analysis&part=gauntlet';
            const data = makePage(); data.summary.id = id;
            drawDeck(data, deckViewOf(parseHash().params));
          };
          loadDeck('casual/first');
          loadDeck('casual/test');
          pending.get('casual/test')(base()); await settle();
          const evidence = panel('analysis').querySelector('#sec-gauntlet');
          assert(evidence.textContent.includes('Popular 60-card decks (1v1)'));
          assert(!evidence.textContent.includes('Planned list'));
          assert(evidence.textContent.includes('No games against popular decks yet.'));
          const shown = evidence.textContent;
          pending.get('casual/first')(played()); await settle();
          assert.equal(evidence.textContent, shown);
          assert.equal(writes.length, 0);
        """)

    def test_a_missing_catalogue_shows_the_command_and_no_play(self):
        self.run_js("""
          answers=[base({catalogue:null,sample:null,budgets:{}})];
          const node=await draw();
          assert(node.textContent.includes('There are no popular 60-card decks on the PC yet.'));
          assert.equal(node.querySelector('code').textContent,'python -m decklab.lib.forge gauntlet build --format constructed');
          assert(!buttonText(node,'Start Forge gauntlet'));
          assert.equal(calls.length,1);assert(calls[0].startsWith('/api/gauntlet?id=casual%2Ftest&version=target'));
          assert.equal(writes.length,0);
          // Anyone but an admin gets no command (the server gives none).
          answers=[base({catalogue:null,sample:null,budgets:{},build_command:null})];
          const member=await draw();
          assert(member.textContent.includes('An admin builds them once on the PC.'));
          assert(!member.querySelector('code'));
        """)

    def test_a_playing_other_sample_has_no_back_to_the_standard_sample(self):
        self.run_js("""
          answers=[base({standard:{id:'sample:ffffffffffff',size:24,tiers:['hard','medium']},is_standard:false,
            status:'running',job:{status:'running',done:0,total:100,ahead:0,pairs:{}},budgets:{}})];
          const node=await draw();
          assert(!buttonText(node,'Back to the standard sample'));
          assert(node.textContent.includes('This run uses an earlier opponent sample.'));
        """)

    def test_an_earlier_sample_stays_selected_while_its_run_finishes(self):
        self.run_js("""
          const sample={id:'sample:fedcba987654',size:24,decks:3,saved:true};
          const standard={id:'sample:0123456789ab',size:24,tiers:['hard','medium']};
          answers=[base({sample,standard,is_standard:false,status:'running',job:{done:2,total:10,pairs:{}}})];
          const node=await draw();
          api=async path=>{
            const query=new URLSearchParams(path.split('?')[1]);
            return query.get('sample')===sample.id ? base({sample,standard,is_standard:false,status:'done',games:10}) : base();
          };
          flushTimers();await settle();
          assert(buttonText(node,'Back to the standard sample'));
          assert(node.textContent.includes('Results for an earlier opponent sample'));
        """)

    def test_the_empty_state_plays_the_standard_sample_with_the_saved_list(self):
        self.run_js("""
          const a=base();a.sample.review_id='sample:aaaabbbbcccc';answers=[a];
          const node=await draw();
          assert(node.textContent.includes('No games against popular decks yet.'));
          assert(node.textContent.includes('3 opponents · 300 new games · about 3–5 minutes.'));
          assert.equal(buttonText(node,'100').getAttribute('aria-pressed'),'true');
          const play=buttonText(node,'Start Forge gauntlet');assert(play&&!play.disabled);
          play.click();await settle();
          assert.equal(writes.length,1);assert.equal(writes[0].path,'/api/gauntlet/run');
          same(writes[0].body,{id:'casual/test',version:'target',budget:'fixed:100',expected_card_sha:sha,
            expected_sample:'sample:aaaabbbbcccc'});
        """)

    def test_the_opponent_preview_lists_all_names_before_any_games(self):
        self.run_js("""
          const opponents=Array.from({length:24},(_,i)=>({title:'Outside deck '+(i+1),games:0}));
          answers=[base({opponents})];const node=await draw();
          assert(!node.querySelector('.gt-choices'));assert(!buttonText(node,'Same commander'));
          assert(node.textContent.includes('Opponents awaiting games (24)'));
          assert(node.textContent.includes('Outside deck 24'));
          assert.equal(calls.length,1);assert.equal(writes.length,0);
        """)

    def test_results_by_group_with_the_caveat_and_each_opponent_hardest_first(self):
        self.run_js("""
          answers=[played()];
          const node=await draw();
          const groups=node.querySelector('.gt-groups');
          assert(groups.textContent.includes('Red'));assert(groups.textContent.includes('3 opponents · 300 games'));
          assert(groups.textContent.includes('from 30% to 70% by opponent'));
          assert(node.textContent.includes('Each range covers these 3 sampled opponents only'));
          buttonText(node,'Style').click();
          assert(node.querySelector('.gt-groups').textContent.includes('one opponent, not a group'));
          assert.equal(node.querySelector('.gt-groups').querySelector('.gt-muted').querySelector('.gt-name').textContent,'Aggro');
          const names=node.querySelector('.gt-rows').querySelectorAll('.gt-name').map(n=>n.textContent);
          same(names,['Krenko, Mob Boss','Some Precon','Some Duel']);
          const link=node.querySelector('.gt-rows').querySelector('a');
          assert.equal(link.getAttribute('href'),'https://edhrec.com/average-decks/krenko/core');
          assert.equal(link.getAttribute('rel'),'noopener noreferrer');
          assert(node.textContent.includes('Average deck from EDHREC (rank 4, 12,000 decks)'));
          assert(node.textContent.includes('Wizards precon, from MTGJSON'));
          assert(node.textContent.includes('A deck bundled with Forge'));
          assert(node.textContent.includes('Average decks from EDHREC.'));
        """)

    def test_a_run_polls_and_stops_after_asking(self):
        self.run_js("""
          const handle='stop:'+'1'.repeat(32);
          const job={status:'running',done:50,total:200,by:'someone',may_stop:true,stop_handle:handle,ahead:0,
            pairs:{k:{opponent:{id:'gauntlet:forge/duels/y',title:'Some Duel'},done:50,total:200,playing:true}}};
          answers=[base({status:'running',job,budgets:{}})];
          const node=await draw();
          assert(node.textContent.includes('Playing: Some Duel'));assert(node.textContent.includes('Started by someone'));
          const before=calls.length;flushTimers();await settle();assert.equal(calls.length,before+1);
          let asked=0;ask=async()=>{asked++;return 'stop';};
          answers=[base()];
          buttonText(node,'Stop').click();await settle();
          assert.equal(asked,1);assert.equal(writes.at(-1).path,'/api/gauntlet/stop');
          same(writes.at(-1).body,{id:'casual/test',version:'target',stop_handle:handle});
          assert(buttonText(node,'Start Forge gauntlet'));
        """)

    def test_no_stop_without_the_right_and_late_answers_leave_another_page_alone(self):
        self.run_js("""
          answers=[base({status:'queued',job:{status:'queued',done:0,total:300,ahead:2,may_stop:false,pairs:{}},budgets:{}})];
          const node=await draw();
          assert(node.textContent.includes('Waiting: 2 runs ahead of it'));assert(!buttonText(node,'Stop'));
          let release;api=()=>new Promise(r=>{release=r;});
          flushTimers();routeToken++;release(played());await settle();
          assert(node.textContent.includes('Waiting: 2 runs ahead of it'));
        """)

    def test_the_stop_prompt_cannot_stop_a_replacement_run(self):
        self.run_js("""
          const job={status:'running',done:7,total:20,may_stop:true,pairs:{},stop_handle:'stop:'+'1'.repeat(32)};
          answers=[base({status:'running',job})];
          const node=await draw();
          let confirm;ask=()=>new Promise(resolve=>{confirm=resolve;});
          buttonText(node,'Stop').click();
          answers=[base({status:'running',job:{...job,done:1,stop_handle:'stop:'+'2'.repeat(32)}})];
          flushTimers();await settle();
          assert(node.textContent.includes('1 of 20 games'));
          confirm('stop');await settle();
          assert.equal(writes.length,0);
        """)

    def test_a_poll_keeps_the_open_opponent_disclosure_and_its_focus(self):
        self.run_js("""
          const live={status:'running',played:1,of:3,job:{done:2,total:15,may_stop:true,pairs:{}}};
          const opponents=[{title:'A',games:0},{title:'B',games:0},{title:'C',games:0}];
          answers=[base({...live,opponents})];
          const node=await draw(), content=node.querySelector('.gt-content');
          // The fixture's minimal selector only accepts one selector per call.
          const lookup=content.querySelectorAll.bind(content);
          content.querySelectorAll=selector=>selector.split(',').flatMap(part=>lookup(part.trim()));
          const disclosure=()=>content.querySelectorAll('summary').find(n=>n.textContent.startsWith('Opponents awaiting'));
          disclosure().parentNode.setAttribute('open','');disclosure().focus();
          const next=[{title:'A',games:2},{title:'B',games:0},{title:'C',games:0}];
          answers=[base({...live,opponents:next,played:1,games:2})];
          flushTimers();await settle();
          assert.equal(disclosure().textContent,'Opponents awaiting games (2)');
          assert(disclosure().parentNode.open);
          assert.equal(document.activeElement,disclosure());
        """)

    def test_a_transient_poll_failure_keeps_progress_and_retries(self):
        self.run_js("""
          const job={status:'running',done:7,total:20,may_stop:true,pairs:{}};
          answers=[base({status:'running',job})];
          const node=await draw();
          answers=[new ApiError(503,'Temporarily unavailable'),base({status:'running',job:{...job,done:9}})];
          flushTimers();await settle();
          assert(node.textContent.includes('7 of 20 games'));
          assert(buttonText(node,'Stop'));
          assert(node.textContent.includes('Showing the last update'));
          flushTimers();await settle();
          assert(node.textContent.includes('9 of 20 games'));
          assert(!node.textContent.includes('Showing the last update'));
        """)

    def test_earlier_list_response_is_discarded_when_a_poll_finds_a_new_saved_list(self):
        self.run_js("""
          let finish;
          const job={status:'running',done:7,total:20,may_stop:true,pairs:{}};
          let current=base({status:'running',job});
          api=async path=>{
            if(path.startsWith('/api/gauntlet/history')){
              if(path.includes('archive=samples'))return {samples:[]};
              return new Promise(r=>{finish=r;});
            }
            return structuredClone(current);
          };
          const node=await draw();
          const disc=node.querySelector('.gt-history-disclosure');
          disc.open=true;disc.fire('toggle');await settle();
          current=base({deck:{...current.deck,card_sha:'b'.repeat(64)}});
          flushTimers();await settle();
          finish({lists:[]});await settle();
          assert(buttonText(node,'Reload earlier lists'));
          assert(!node.textContent.includes('No earlier list of this deck has results'));
        """)

    # ------------------------------------------------------------------ E3-S33: the standard sample and headline

    def test_analysis_offers_the_outside_duel_for_either_format_and_pods_for_commander(self):
        self.run_js("""
          answers=[base()];
          open('#/deck?id=casual%2Ftest&v=target&tab=analysis&part=gauntlet');await settle();
          const evidence=()=>panel('analysis').querySelector('#sec-gauntlet');
          assert.equal(evidence().querySelector('h2').textContent, 'Forge gauntlet');
          assert(!panel('analysis').querySelector('#sec-pod'));
          clear(main);location.hash='#/deck?id=commander%2Ftest&v=target&tab=analysis&part=gauntlet';
          const page=makePage();page.summary={...page.summary,id:'commander/test',kind:'commander'};
          drawDeck(page,deckViewOf(parseHash().params));await settle();
          assert.equal(evidence().querySelector('h2').textContent, 'Forge gauntlet');
          assert(panel('analysis').querySelector('#sec-pod'));
          assert.equal(writes.length,0);
        """)

    def test_the_headline_and_verdicts_come_before_the_play_box(self):
        self.run_js("""
          const a=played();
          a.opponents[0].verdict='behind';a.opponents[0].updated=new Date().toISOString();
          a.opponents[1].verdict='about even';a.opponents[2].verdict='slightly ahead';
          Object.assign(a,{overall:{key:'all',label:'All these opponents',opponents:3,games:300,rate:.47,low:.39,high:.55},
            played:3,of:3,tally:{ahead:1,even:1,behind:1,unsettled:0},updated:new Date().toISOString(),
            standard:{id:'sample:0123456789ab',size:24,tiers:['hard','medium']},is_standard:true});
          answers=[a];
          const node=await draw();
          const layout=node.querySelector('.gt-layout');
          same(layout.children.map(n=>n.getAttribute('class')),['gt-main','gt-side']);
          const head=node.querySelector('.gt-headline');
          assert.equal(layout.querySelector('.gt-main').children[0],head);
          assert(node.textContent.includes('Popular 60-card decks (1v1)'));
          assert(head.textContent.includes('47'));assert(head.textContent.includes('300 games'));
          assert.equal(head.querySelector('.gt-tally').textContent,'Ahead of 1 · even with 1 · behind 1');
          assert(head.querySelector('.fresh'));assert(!head.textContent.includes('tested so far'));
          const rows=node.querySelector('.gt-rows').querySelectorAll('.gt-row');
          assert(rows[0].textContent.includes('Behind · Aggro · Medium · 100 games'),rows[0].textContent);
          assert(rows[0].querySelector('.fresh'));assert(!rows[1].querySelector('.fresh'));
          assert(rows[2].textContent.includes('Slightly ahead'));
          assert(node.textContent.includes('Standard sample · 24 60-card opponents'));
          assert(node.textContent.includes('Opponent tiers are Hard, Medium.'));
          assert(!buttonText(node,'Back to the standard sample'));
          // Some opponents still untested: the headline says how many so far.
          answers=[{...a,played:2,tally:{ahead:1,even:0,behind:1,unsettled:1}}];
          const again=await draw();
          assert(again.querySelector('.gt-headline').textContent.includes('2 of 3 opponents tested so far.'));
          assert.equal(again.querySelector('.gt-tally').textContent,'Ahead of 1 · behind 1 · not settled against 1');
        """)

    def test_shared_results_show_distinct_counts_and_every_source_in_testing(self):
        self.run_js("""
          const a=played(), shared='0123456789abcdef';
          const [first,second,third]=a.opponents;
          Object.assign(first,{games:20,key:shared});
          Object.assign(second,{games:10,key:'second'});
          Object.assign(third,{games:10,key:'third'});
          a.opponents.push({...first,id:'gauntlet:mtgjson/alias',title:'Same list in another source',
            source:{kind:'mtgjson'}});
          const coverage={opponents:4,matchups:3,played_matchups:3,games:40,entry_games:60};
          Object.assign(a,{played:4,of:4,games:40,overall:{...coverage,rate:.5,low:.4,high:.6}});
          Object.assign(a.groups.colour[0],coverage);
          answers=[a];const node=await draw();
          const head=node.querySelector('.gt-headline');
          assert(head.textContent.includes('4 of 4 catalogue entries · 3 of 3 distinct matchups'));
          assert(head.textContent.includes('40 distinct games · 60 games across catalogue entries'));
          assert(node.querySelector('.gt-groups').textContent.includes('40 distinct games · 60 games across catalogue entries'));
          const rows=node.querySelectorAll('.gt-row');
          assert.equal(rows.length,4);
          for(const i of [0,3]) {
            assert(rows[i].textContent.includes('20 games'));
            assert(rows[i].textContent.includes('Shared matchup 0123456789ab'));
          }
          assert(rows[0].textContent.includes('Average deck from EDHREC'));
          assert(rows[3].textContent.includes('Wizards precon, from MTGJSON'));
        """)

    def test_a_run_before_any_games_shows_only_the_play_box(self):
        self.run_js("""
          answers=[base({status:'running',job:{status:'running',done:0,total:100,ahead:0,pairs:{}},budgets:{}})];
          const node=await draw();
          same(node.querySelector('.gt-layout').children.map(n=>n.getAttribute('class')),['gt-side']);
          assert(!node.querySelector('.gt-headline'));
        """)

    def test_another_sample_stays_in_the_address_and_back_to_the_standard_sample(self):
        self.run_js("""
          const std={id:'sample:ffffffffffff',size:24,tiers:['hard','medium']};
          const saved={...base().sample,saved:true};
          const other={...played(),standard:std,is_standard:false,sample:saved};
          answers=[other];
          open('#/deck?id=casual%2Ftest&v=target&tab=analysis&part=gauntlet&gsample=sample:0123456789ab');await settle();
          const asked=calls.filter(c=>c.startsWith('/api/gauntlet?'));
          assert(asked[0].includes('sample=sample%3A0123456789ab'),asked[0]);
          assert(!asked[0].includes('size='));
          assert(location.hash.includes('gsample=sample%3A0123456789ab'),location.hash);
          // The tabs' address keeps it (deckAddress), so a reload asks for the same sample.
          tab('cards').click();assert(location.hash.includes('gsample=sample%3A0123456789ab'),location.hash);
          tab('analysis').click();
          const node=main.querySelector('#sec-gauntlet');
          assert(node.textContent.includes('Results for an earlier opponent sample.'));
          assert(node.textContent.includes('Some Precon'));assert(node.textContent.includes('300 games'));
          assert(!buttonText(node,'Start Forge gauntlet'));assert(!node.textContent.includes('Try a change against this sample'));
          assert.equal(writes.length,0);
          answers=[base({standard:{...std,id:'sample:0123456789ab'},is_standard:true})];
          buttonText(node,'Back to the standard sample').click();await settle();
          same([...new URLSearchParams(calls.at(-1).split('?')[1]).keys()],['id','version','profile']);
          assert(!location.hash.includes('gsample'),location.hash);
          assert(node.textContent.includes('Standard sample · 24 60-card opponents'));
        """)

    def test_a_sample_that_isnt_saved_falls_back_to_the_standard_sample(self):
        self.run_js("""
          location.hash='#/deck?id=casual%2Ftest&v=target&tab=analysis&part=gauntlet&gsample=sample:0123456789ab';
          answers=[new ApiError(404,"There's no saved gauntlet sample with that id."),
            base({standard:{id:'sample:0123456789ab',size:24,tiers:['hard','medium']},is_standard:true})];
          const node=await draw();
          assert(calls[0].includes('sample=sample%3A0123456789ab'));assert(!calls[1].includes('sample='));
          assert(!node.textContent.includes("couldn't be loaded"));
          assert(!location.hash.includes('gsample'),location.hash);
          assert(node.textContent.includes("That sample isn't saved on the PC. Standard sample · 24 60-card opponents"),
            node.textContent);
          // A bad id in the address isn't asked for at all.
          calls.length=0;location.hash='#/deck?id=casual%2Ftest&v=target&gsample=nonsense';
          answers=[base()];await draw();
          assert(!calls[0].includes('sample='));
        """)

    # ------------------------------------------------------------------ E3-S38: larger runs

    def test_the_run_time_is_plain_and_says_when_its_an_overnight_run(self):
        self.run_js("""
          answers=[base({budgets:{'fixed:50':{games:50,new_games:1200,minutes:[20,40],overnight:false},
            'fixed:100':{games:100,new_games:2400,minutes:[180,300],overnight:true},
            'fixed:200':{games:200,new_games:0,minutes:[0,0],overnight:false}}})];
          const node=await draw();
          const time=()=>node.querySelector('.gt-time-part');
          assert.equal(time().querySelector('.gt-time').textContent,'This run: 3 opponents · 2,400 new games · about 3–5 hours.');
          const night=time().querySelector('.gt-overnight');
          assert(night);assert(night.getAttribute('class').split(' ').includes('note'));
          assert.equal(night.textContent,"That's an overnight run: start it in the evening and leave the PC on. Deck Lab keeps the PC awake while it plays.");
          assert(node.textContent.includes('Games per opponent'));
          // The run's time follows the budget chosen, without asking the server again.
          const before=calls.length;
          buttonText(node,'50').click();
          assert.equal(calls.length,before);
          assert.equal(time().textContent,'This run: 3 opponents · 1,200 new games · about 20–40 minutes.');
          buttonText(node,'200').click();
          assert.equal(time().textContent,'Nothing new to play: every opponent has these games.');
          const start=buttonText(node,'Start Forge gauntlet');
          assert(start.disabled);start.click();await settle();assert.equal(writes.length,0);
          buttonText(node,'100').click();assert(!start.disabled);
          // Without the server's overnight flag, the minutes over overnight_minutes still say it.
          same(gtRunTime({budgets:{x:{games:1,new_games:5,minutes:[100,121]}},options:{overnight_minutes:120},
            sample:{decks:1}},'x').filter(Boolean).length,2);
          assert.equal(gtMinutesWords([0,0.5]),'under a minute');
          assert.equal(gtMinutesWords([60,60]),'about 60 minutes');
          assert.equal(gtMinutesWords([300,600]),'about 5–10 hours');
        """)

    def test_no_run_time_when_runs_arent_allowed(self):
        self.run_js("""
          mayStartRuns=()=>false;
          answers=[base({budgets:{'fixed:100':{games:100,new_games:2400,minutes:[180,300],overnight:true}}})];
          const node=await draw();
          assert.equal(node.querySelector('.gt-time-part').hidden,true);
        """)

    # ------------------------------------------------------------------ E3-S34: kept through a change

    def test_a_changed_list_shows_its_figure_before_the_change_muted_and_plays_only_when_asked(self):
        self.run_js(DAY + """
          const std={id:'sample:0123456789ab',size:24,tiers:['hard','medium']};
          answers=[base({standard:std,is_standard:true,before:{rate:.41,low:.33,high:.49,played:3,of:3,games:300,
            updated:day},compare:null,older:null})];
          const node=await draw();
          const before=node.querySelector('.gt-stale').querySelector('.gt-before');
          assert.equal(before.querySelector('p').textContent,'The list changed since its last test (2 Nov). Before: 41% (33–49).');
          const bar=before.querySelector('.range-bar');assert(bar.getAttribute('class').split(' ').includes('is-muted'));
          assert(!bar.querySelector('.range-band'));
          assert(hasClass(before.querySelector('.fresh'),'is-stale'));
          assert(!node.textContent.includes('No games against popular decks yet.'));
          assert(node.textContent.includes("Play 3 popular decks to test this list with today's Forge."));
          // Figures in ink: no strong or weak colours.
          assert(!node.querySelector('.flag'));assert(!node.querySelector('.is-good'));
          // Nothing plays by itself; Play is the usual button.
          flushTimers();await settle();assert.equal(writes.length,0);
          buttonText(node,'Start Forge gauntlet').click();await settle();
          assert.equal(writes.length,1);assert.equal(writes[0].path,'/api/gauntlet/run');
        """)

    def test_after_a_retest_both_lists_over_the_same_opponents_and_moved_only_when_set(self):
        self.run_js(DAY + """
          const a=played();
          Object.assign(a,{overall:{key:'all',opponents:3,games:300,rate:.47,low:.39,high:.55},played:3,of:3,
            tally:{ahead:1,even:1,behind:1,unsettled:0},updated:new Date().toISOString(),is_standard:true,
            standard:{id:'sample:0123456789ab',size:24,tiers:['hard','medium']},
            before:{rate:.41,low:.33,high:.49,played:3,of:3,games:300,updated:day},
            compare:{same:3,before:{rate:.41,low:.33,high:.49},now:{rate:.47,low:.39,high:.55},moved:1}});
          a.opponents[0].before={rate:.6,low:.52,high:.68};a.opponents[0].moved=true;
          a.opponents[1].before={rate:.48,low:.4,high:.56};a.opponents[1].moved=false;
          answers=[a];
          const node=await draw();
          const results=node.querySelector('.gt-main');
          const line=results.querySelector('.gt-before');
          assert.equal(results.children[1],line);
          assert.equal(line.querySelector('p').textContent,'Before this change 41% (33–49) · Now 47% (39–55), same 3 opponents.');
          assert(line.textContent.includes("1 opponent moved: the two ranges don't overlap."));
          assert(!/significan|better|worse/i.test(line.textContent),line.textContent);
          const rows=node.querySelector('.gt-rows').querySelectorAll('.gt-row');
          assert(rows[0].textContent.includes('Moved'));assert(rows[0].textContent.includes('Before: 60% (52–68)'));
          assert(!rows[1].textContent.includes('Moved'));assert(rows[1].textContent.includes('Before: 48% (40–56)'));
          assert(!rows[2].textContent.includes('Before:'));
          assert.equal(rows[0].querySelector('.status-info').textContent,'Moved');
          // Fewer opponents compared than tested: the sentence says how many.
          answers=[{...a,played:2,compare:{...a.compare,same:2,moved:0}}];
          const again=await draw();
          assert(again.textContent.includes('same 2 opponents.'));assert(again.textContent.includes('2 of 3 opponents tested so far.'));
          assert(!again.querySelector('.gt-before').textContent.includes('moved'));
        """)

    def test_older_results_are_said_plainly_for_each_reason(self):
        self.run_js(DAY + """
          const older=(reason,extra={})=>base({is_standard:true,before:null,compare:null,
            older:{reason,opponents:18,of:20,updated:day,overall:{rate:.41,low:.33,high:.49},...extra}});
          answers=[older('forge')];let node=await draw();
          let part=node.querySelector('.gt-older');
          assert.equal(part.querySelectorAll('p')[0].textContent,"Results from an older Forge aren't shown.");
          assert.equal(part.querySelectorAll('p')[1].textContent,'With the older Forge: 41% (33–49), 18 of 20 opponents (2 Nov).');
          assert(hasClass(part.querySelector('.range-bar'),'is-muted'));
          answers=[older('forge',{overall:null})];node=await draw();
          assert.equal(node.querySelector('.gt-older').textContent,"Results from an older Forge aren't shown.");
          answers=[older('settings',{overall:null})];node=await draw();
          assert(node.textContent.includes("Results played with other Forge settings aren't shown."));
          answers=[older('pilot',{overall:null})];node=await draw();
          assert(node.textContent.includes("Results played with another AI pilot aren't shown."));
          answers=[older('catalogue',{opponents:3})];node=await draw();
          assert.equal(node.querySelector('.gt-older').textContent,
            "3 opponents' lists changed when popular decks were rebuilt, so their results aren't shown.");
          answers=[older('unknown',{opponents:null,overall:null})];node=await draw();
          assert.equal(node.querySelector('.gt-older').textContent,
            "Forge's version on the PC can't be confirmed now, so older results can't be matched.");
          // An earlier list's older results (the list and Forge both changed) say the list changed first.
          answers=[older('forge',{earlier:true})];node=await draw();
          part=node.querySelector('.gt-older');
          assert.equal(part.querySelectorAll('p')[0].textContent,
            "The list changed since its last test. Results from an older Forge aren't shown.");
          assert.equal(part.querySelectorAll('p')[1].textContent,
            'Before the change, with the older Forge: 41% (33–49), 18 of 20 opponents (2 Nov).');
          assert.equal(writes.length,0);
          // With games for this list, the sentence is a small note under the headline, without the old figure.
          const a=played();
          Object.assign(a,{overall:{key:'all',opponents:3,games:300,rate:.47,low:.39,high:.55},played:3,of:3,
            older:{reason:'forge',opponents:3,of:3,updated:null,overall:{rate:.41,low:.33,high:.49}}});
          answers=[a];node=await draw();
          const note=node.querySelector('.gt-main').querySelector('.gt-older');
          assert.equal(note.textContent,"Results from an older Forge aren't shown.");
          assert(!node.textContent.includes('With the older Forge'));
        """)

    def test_no_before_fields_draw_nothing_new(self):
        self.run_js(DAY + """
          answers=[played()];const node=await draw();
          assert(!node.querySelector('.gt-before'));assert(!node.textContent.includes('Moved'));
          assert(!node.textContent.includes('Before:'));
          assert.equal(gtBeforeLine({}),null);assert.equal(gtOlderLine({older:{reason:'nonsense'}}),null);
        """)

    def test_the_part_says_when_the_popular_decks_list_was_built(self):
        self.run_js(DAY + """
          const year=new Date().getFullYear();
          answers=[played()];let node=await draw();
          assert(!node.querySelector('.gt-built'));           // the fixture's catalogue has no build time
          clear(main);
          answers=[{...played(),catalogue:{playable:3,built:day,sha:'1a2b3c4d',age_days:3,old:false}}];
          node=await draw();
          let line=node.querySelector('.gt-built');
          assert.equal(line.textContent,`Popular decks list built 2 November ${year} (1a2b3c4d).`);
          assert(hasClass(line,'gt-small'));
          // Before any games too, and with its age once it's old.
          clear(main);
          answers=[base({catalogue:{playable:3,built:day,sha:'1a2b3c4d',age_days:200,old:true}})];
          node=await draw();
          assert.equal(node.querySelector('.gt-built').textContent,
            `Popular decks list built 2 November ${year} (1a2b3c4d), 6 months ago.`);
          // No catalogue: the build command only.
          clear(main);answers=[base({catalogue:null})];node=await draw();
          assert(!node.querySelector('.gt-built'));
        """)

    def test_gauntlet_jump_scrolls_deck_tests_disclosure_and_realigns_after_async_load(self):
        self.run_js(r"""
          let resolveGauntlet;
          api = path => {
            calls.push(path);
            if (path.startsWith('/api/gauntlet?')) return new Promise(resolve => { resolveGauntlet = resolve; });
            if (path.startsWith('/api/variants?')) return Promise.resolve({tests: []});
            if (path.startsWith('/api/deck?')) return Promise.resolve({...makePage(), matchups: {results: [], running: []}});
            return Promise.resolve({decks: []});
          };
          open('#/deck?id=casual%2Ftest&v=target&part=gauntlet');
          const details = panel('analysis').querySelector('.deck-tests');
          const section = panel('analysis').querySelector('#sec-gauntlet');
          assert(details.open && section);
          flushTimers();
          assert.equal(document.activeElement, section);
          assert.equal(section.getAttribute('tabindex'), '-1');
          assert.equal(details.scrolled, 1);
          same(details.scrollOptions, {block: 'start'});
          assert.equal(section.scrolled, undefined);
          // Async gauntlet results arriving while the jump is still active re-align Deck tests.
          resolveGauntlet(base());
          await settle();
          assert.equal(details.scrolled, 2);
          // Once the user interacts, later redraws do not yank the page back to Deck tests.
          window.fire('pointerdown');
          keepPlace(() => {});
          assert.equal(details.scrolled, 2);
          // Nested test sections scroll their own disclosure while focusing the section; #sec-advanced scrolls itself.
          const page = makePage(); page.summary.id = 'commander/test'; page.summary.kind = 'commander';
          deckPodLink = () => el('section', {id: 'sec-pod'});
          clear(main); location.hash = '#/deck?id=commander%2Ftest&v=target&tab=analysis&part=tests';
          drawDeck(page, deckViewOf(parseHash().params));
          const testsCard = panel('analysis').querySelector('.deck-tests');
          const secTests = panel('analysis').querySelector('#sec-tests');
          const testsFold = secTests.parentNode;
          flushTimers();
          assert.equal(document.activeElement, secTests);
          assert.equal(testsFold.scrolled, 1);
          assert.equal(secTests.scrolled, undefined);
          assert.equal(testsCard.scrolled, undefined);
          const matchupsFold = testsCard.querySelectorAll('summary').find(s => s.textContent === 'Saved one-on-one matchups').parentNode;
          matchupsFold.open = true; matchupsFold.fire('toggle');
          const secMatchups = panel('analysis').querySelector('#sec-matchups');
          jumpTo('sec-matchups');
          assert.equal(document.activeElement, secMatchups);
          assert.equal(matchupsFold.scrolled, 1);
          assert.equal(secMatchups.scrolled, undefined);
          const advanced = panel('analysis').querySelector('#sec-advanced');
          advanced.open = true; advanced.fire('toggle');
          jumpTo('sec-advanced');
          assert.equal(document.activeElement, advanced);
          assert.equal(advanced.scrolled, 1);
          assert.equal(testsCard.scrolled, undefined);
        """)

    def test_deck_tests_css_keeps_scroll_margin_and_internal_spacing(self):
        css = (WEB / "deck-tools.css").read_text(encoding="utf-8")
        self.assertIn("details.more.deck-tests {", css)
        self.assertIn("scroll-margin-top: calc(var(--shell-top) + var(--tap) + var(--s-3));", css)
        self.assertIn("details.more.deck-tests > .actions { margin-top: var(--s-3); }", css)
        self.assertIn("details.more.deck-tests > .deck-section {", css)
        self.assertIn("padding-block: var(--s-4) var(--s-3);", css)

