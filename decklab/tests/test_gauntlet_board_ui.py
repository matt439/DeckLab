"""The Testing page's Popular decks view (E3-S35, gauntlet-board.js) through the real page scripts, with isolated
DOM and API fixtures: the default view, the address, the rows, Details, each row's Play and late answers."""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class GauntletBoardUiTests(unittest.TestCase):
    def run_js(self, scenario):
        setup = """
          clear(main);editor=null;state.profile={id:'matt',name:'Matt'};state.may=null;
          const storage=new Map();window.localStorage={getItem:k=>storage.get(k)??null,
            setItem:(k,v)=>storage.set(k,String(v)),removeItem:k=>storage.delete(k)};
          const replaced=[];history.replaceState=(s,t,url)=>replaced.push(url);
          const library={halves:[],decks:[
            {id:'commander/c',title:'Commander C',kind:'commander',versions:['target']},
            {id:'commander/d',title:'Commander D',kind:'commander',versions:['target']}]};
          const data={running:[],results:[]};
          const deck=(id,title,sha=id)=>({id,title,kind:'commander',version:'target',card_sha:sha});
          const row=(id,title,extra={})=>({deck:deck(id,title),state:'untested',problem:null,overall:null,played:0,
            of:20,games:0,updated:null,hardest:null,before:null,older:null,playing:null,...extra});
          const tested=(id,title,rate,extra={})=>row(id,title,{state:'done',overall:{rate,low:rate-.08,high:rate+.08},
            played:20,games:2000,updated:new Date().toISOString(),hardest:{title:'Atraxa (core)',tier:'core',style:'combo',
            rate:.22,low:.15,high:.3,verdict:'weak',source:'edhrec'},...extra});
          const board=(format='commander',rows=[],extra={})=>({format,state:'ok',build_command:null,
            sample:{id:'sample:abcdefabcdef',size:20,tiers:['core']},default_budget:'fixed:100',note:null,notes:[],rows,...extra});
          const plan=(newGames,extra={})=>({deck:deck('commander/c','Commander C'),is_standard:true,sample:{decks:20},
            default_budget:'fixed:100',budgets:{'fixed:100':{games:100,new_games:newGames,minutes:[480,600]}},...extra});
          const button=(scope,text)=>scope.querySelectorAll('button').find(b=>b.textContent===text);
          const settle=async()=>{for(let i=0;i<10;i++)await Promise.resolve();};
          const writes=[];apiWrite=async(path,body)=>{writes.push([path,body]);return {};};
          const toasts=[];toast=m=>toasts.push(m);syncRunsPill=()=>{};
          runGate=()=>({may:true,why:null});
          const open=(params='')=>{location.hash='#/matchups'+(params?'?'+params:'');
            drawMatchups(library,data,new URLSearchParams(params),routeToken);};
        """
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), setup + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_the_page_opens_on_popular_decks_and_the_address_wins_over_storage(self):
        self.run_js("""
          assert.equal(gbInitialView(new URLSearchParams()),'popular');
          storage.set('decklab.testing.view','rankings');
          assert.equal(gbInitialView(new URLSearchParams()),'rankings');
          assert.equal(gbInitialView(new URLSearchParams('view=matchups')),'matchups');
          assert.equal(gbInitialView(new URLSearchParams('view=nope')),'rankings');
          // The old key isn't read: everyone opens on Popular decks once.
          storage.clear();storage.set('decklab.matchups.view','rankings');
          assert.equal(gbInitialView(new URLSearchParams()),'popular');
          const calls=[];api=async url=>{calls.push(url);return board('commander',[]);};
          open();await settle();
          assert.equal(main.querySelector('h1').textContent,'Simulate');
          const views=main.querySelector('.mu-view').querySelectorAll('button').map(b=>b.textContent);
          same(views,['Popular decks','Deck vs deck','Rankings']);
          assert.equal(button(main,'Popular decks').getAttribute('aria-pressed'),'true');
          same(calls,['/api/gauntlet/board?format=commander']);
          const formats=main.querySelector('.gb-format').querySelectorAll('button').map(b=>b.textContent);
          same(formats,['Commander','60-card']);
          assert(main.textContent.includes('No Commander decks to test yet.'));
          assert(!main.querySelector('.mu-opponents'));assert(!main.querySelector('.mu-rankings'));
        """)

    def test_a_view_change_rewrites_the_address_without_the_play_sheet_and_cancels_the_board(self):
        self.run_js("""
          const pending=[];api=(url,opts)=>new Promise(resolve=>pending.push({url,resolve,signal:opts&&opts.signal}));
          runGate=()=>({may:false,why:'Simulations are paused.'});
          open('view=popular&a=commander/c&av=target');
          assert.equal(pending.length,1);assert(pending[0].url.startsWith('/api/gauntlet/board'));
          button(main,'Deck vs deck').click();
          same(replaced,['#/matchups?view=matchups']);assert.equal(storage.get('decklab.testing.view'),'matchups');
          assert.equal(document.activeElement,button(main,'Deck vs deck'));
          assert(pending[0].signal.aborted);
          pending[0].resolve(board('commander',[tested('commander/c','Late answer',.5)]));await settle();
          assert(!main.textContent.includes('Late answer'));assert(!main.textContent.includes('cancelled'));
          button(main,'Popular decks').click();
          assert.equal(document.activeElement,button(main,'Popular decks'));
          same(replaced,['#/matchups?view=matchups','#/matchups?view=popular']);
          assert.equal(pending.length,2);
        """)

    def test_pairing_leads_only_on_matchups_and_historical_evidence_keeps_its_scope(self):
        self.run_js("""
          api=async()=>board('commander',[
            tested('commander/c','Current',.61),
            row('commander/s','Changed',{state:'stale_list',before:{rate:.41,low:.33,high:.49,updated:'2026-11-01T00:00:00Z'}}),
            row('commander/o','Older',{state:'stale_older',older:{reason:'forge',overall:{rate:.45,low:.4,high:.5},
              updated:'2026-10-30T00:00:00Z',earlier:false,opponents:20,of:20}})]);
          open();await settle();
          const pairing=button(main,'Simulate a 1v1 matchup');
          assert(pairing.closest('.mu-run-control').hidden);
          assert(main.querySelector('.gb-scope').textContent.includes('Commander · 1v1 · 20 sampled opponents'));
          const help=main.querySelector('.gb-help');
          assert(!help.contains(main.querySelector('.gb-scope')));
          assert.equal(help.querySelector('summary').textContent,'How to read results');
          assert(help.textContent.includes('95% confidence interval'));
          assert.equal(main.textContent.match(/95%/g).length,1);
          const rows=main.querySelectorAll('.gb-row');
          assert.equal(rows[0].querySelector('.gb-average').textContent,'61% Average win rate');
          assert(rows[1].querySelector('.gb-score-historical').textContent.startsWith('Earlier list41% Average win rate'));
          assert(rows[2].querySelector('.gb-score-historical').textContent.includes('older Forge'));
          assert(!rows[1].querySelector('.wr'));assert(!rows[2].querySelector('.wr'));
          button(main,'Deck vs deck').click();
          assert(!pairing.closest('.mu-run-control').hidden);
          button(main,'Rankings').click();
          assert(pairing.closest('.mu-run-control').hidden);
          assert.equal(writes.length,0);
        """)

    def test_rows_show_the_standing_details_and_play_and_never_play_all(self):
        self.run_js("""
          const rows=[tested('commander/c','Commander C',.61),
            row('commander/p','Partial',{state:'partial',overall:{rate:.5,low:.3,high:.7},played:3,games:300,
              updated:new Date().toISOString()}),
            row('commander/s','Changed',{state:'stale_list',before:{rate:.41,low:.33,high:.49,updated:'2026-11-01T00:00:00Z'}}),
            row('commander/o','Older',{state:'stale_older',older:{reason:'forge',overall:{rate:.45,low:.4,high:.5},
              updated:'2026-10-30T00:00:00Z',earlier:false,opponents:20,of:20}}),
            row('commander/u','Untested'),
            row('commander/x','Broken',{state:'unreadable',problem:"Forge can't read this list.",deck:{...deck('commander/x','Broken'),card_sha:null}})];
          api=async()=>board('commander',rows,{notes:["Some lists' earlier results are still being looked at."]});
          open();await settle();
          const items=main.querySelectorAll('.gb-row');
          same(items.map(n=>n.dataset.deck),['commander/c','commander/p','commander/s','commander/o','commander/u','commander/x']);
          const first=items[0];
          assert(!first.querySelector('.range-bar'));assert(first.querySelector('time').getAttribute('datetime'));
          assert(!first.querySelector('.fresh'));assert(!first.querySelector('.gb-score').querySelector('[aria-label]'));
          assert(first.textContent.includes('61%'));
          assert(first.textContent.includes('20 of 20 opponents'));assert(first.textContent.includes('2,000 games'));
          assert.equal(first.querySelector('.gb-range').textContent,'Estimated range 53–69%');
          assert(!first.textContent.includes('Hardest:'));
          const details=first.querySelectorAll('a').find(a=>a.textContent==='Details');
          assert.equal(details.getAttribute('href'),'#/deck?id=commander%2Fc&v=target&tab=analysis&part=gauntlet');
          assert(button(first,'Review run estimate'));
          assert(items[1].textContent.includes('Partly tested'));assert(items[1].textContent.includes('3 of 20 opponents'));
          assert(items[2].textContent.includes('Earlier list'));
          assert(items[3].textContent.includes('older Forge'));
          assert(items[4].textContent.includes('Untested'));assert(button(items[4],'Test deck'));
          assert(items[5].textContent.includes("Forge can't read this list."));assert(!items[5].querySelector('[data-focus="play:commander/x"]'));
          assert(main.textContent.includes('each eligible distinct matchup equal weight'));
          assert(main.textContent.includes("Some lists' earlier results are still being looked at."));
          assert(!/play all/i.test(main.textContent));
          assert(!main.textContent.includes('null'));assert(!main.textContent.includes('undefined'));
          assert.equal(writes.length,0);
        """)

    def test_results_without_rates_show_coverage_and_the_reason(self):
        self.run_js("""
          api=async()=>board('commander',[
            tested('commander/f','Flagged',.5,{overall:{rate:null,rate_unavailable:'not_meaningful'}}),
            row('commander/p','One seat',{state:'partial',played:1,games:100,
              overall:{rate:null,rate_unavailable:'both_seats'}}),
            tested('commander/m','Mixed',.5,{state:'partial',played:3,games:300,
              overall:{rate:.5,low:.4,high:.6,rated_matchups:1,played_matchups:3,rated_games:100}}),
            row('commander/u','Untested')]);
          open();await settle();
          const [flagged,oneSeat,mixed,untested]=main.querySelectorAll('.gb-row');
          assert(flagged.textContent.includes('20 of 20 opponents · 2,000 games'));
          assert(flagged.textContent.includes('Deck Lab flagged a commander as unplayable in every played matchup.'));
          assert(oneSeat.textContent.includes('1 of 20 opponents · 100 games'));
          assert(oneSeat.textContent.includes('games on the play and on the draw'));
          for(const played of [flagged,oneSeat]) {
            assert(!played.querySelector('.wr'));
            assert(!played.textContent.includes('Untested'));
          }
          assert(mixed.textContent.includes('Partly tested · 3 of 20 opponents'));
          assert(mixed.textContent.includes('300 games'));
          assert(mixed.textContent.includes('Win rate uses 100 games from 1 of 3 played matchups.'));
          assert.equal(mixed.textContent.match(/3 of 20/g).length,1);
          assert(untested.textContent.includes('Untested'));
        """)

    def test_zero_missing_intervals_and_earlier_incomplete_samples(self):
        self.run_js("""
          const zero=gbScore(row('a','Zero',{state:'done',overall:{rate:0,low:null,high:.1},played:20,games:201}));
          assert.equal(zero.querySelector('.gb-average').textContent,'0% Average win rate');
          assert.equal(zero.querySelector('.gb-range').textContent,'Estimated range unavailable');
          const before={rate:.5,low:.4,high:.6,played:6,of:20,games:200,matchups:16,played_matchups:2,
            rated_matchups:1,rated_games:100,entry_games:600};
          const stale=gbScore(row('b','Changed',{state:'stale_list',before}));
          assert(stale.textContent.startsWith('Earlier listPartly tested · 6 of 20 catalogue entries'));
          assert(stale.textContent.includes('2 of 16 distinct matchups'));
          assert(stale.textContent.includes('200 distinct games · 600 games across catalogue entries'));
          assert(stale.textContent.includes('Win rate uses 100 games from 1 of 2 played matchups.'));
          const noRate=gbScore(row('b','Changed',{state:'stale_list',before:{...before,rate:null,rate_unavailable:'both_seats'}}));
          assert(noRate.textContent.startsWith('Earlier listNo usable win rate'));
          assert(noRate.textContent.includes('games on the play and on the draw'));
          assert(!noRate.querySelector('.gb-value')); assert(!noRate.textContent.includes('Untested'));
        """)

    def test_covers_come_from_the_visible_library_and_missing_art_keeps_the_icon(self):
        self.run_js("""
          const cover='/fixture/commander-art.jpg';
          library.decks[0].cover={art:cover};
          const absent=row('commander/absent','No library art');
          absent.deck.cover={art:'/fixture/ignored.jpg'};
          api=async()=>board('commander',[tested('commander/c','Commander C',.81),absent]);
          open();await settle();
          const [testedRow,other]=main.querySelectorAll('.gb-row');
          const thumb=testedRow.querySelector('.gb-art'), image=thumb.querySelector('img');
          assert.equal(image.getAttribute('src'),cover);
          image.fire('error');assert(!thumb.querySelector('img'));assert(thumb.querySelector('.icon-decks'));
          assert(!other.querySelector('img'));assert(other.querySelector('.icon-decks'));
          assert(testedRow.textContent.includes('81%'));assert(testedRow.textContent.includes('Estimated range 73–89%'));
          assert(!testedRow.querySelector('.range-bar'));
        """)

    def test_play_asks_then_sends_the_list_on_screen_and_shows_the_servers_refusal(self):
        self.run_js("""
          const calls=[];api=async url=>{calls.push(url);return url.startsWith('/api/gauntlet?') ? plan(1499)
            : board('commander',[tested('commander/c','Commander C',.6)]);};
          open();await settle();
          button(main.querySelector('.gb-row'),'Review run estimate').click();await settle();
          const dialog=()=>document.querySelector('dialog');
          assert.equal(dialog().querySelector('h2').textContent,'Play Commander C against popular decks?');
          assert(dialog().textContent.includes('1,499 new games'));
          assert(dialog().textContent.includes('about 8–10 hours'));assert(dialog().textContent.includes('overnight'));
          assert.equal(writes.length,0);
          same(calls,['/api/gauntlet/board?format=commander','/api/gauntlet?id=commander%2Fc&version=target&profile=matt']);
          button(dialog(),'Play').click();await settle();
          same(writes,[['/api/gauntlet/run',{id:'commander/c',version:'target',expected_card_sha:'commander/c',budget:'fixed:100'}]]);
          assert.equal(calls.length,3);
          apiWrite=async()=>{const e=new Error('4 popular-deck runs are already waiting. Try again when one has finished.');e.status=503;throw e;};
          button(main.querySelector('.gb-row'),'Review run estimate').click();await settle();
          button(dialog(),'Play').click();await settle();
          same(toasts,['4 popular-deck runs are already waiting. Try again when one has finished.']);
          assert.equal(calls.length,5);
          // Cancel writes nothing.
          button(main.querySelector('.gb-row'),'Review run estimate').click();await settle();
          button(dialog(),'Cancel').click();await settle();assert.equal(toasts.length,1);
        """)

    def test_zero_additional_work_or_a_changed_list_does_not_offer_a_run(self):
        self.run_js("""
          let answer=plan(0);
          api=async url=>url.startsWith('/api/gauntlet?') ? answer : board('commander',[tested('commander/c','Commander C',.6)]);
          open();await settle();
          const review=async()=>{button(main.querySelector('.gb-row'),'Review run estimate').click();await settle();return document.querySelector('dialog');};
          let dialog=await review();
          assert(dialog.textContent.includes('Nothing new to play'));assert(!button(dialog,'Play'));button(dialog,'Close').click();
          answer=plan(100,{deck:deck('commander/c','Commander C','changed')});
          dialog=await review();assert(dialog.textContent.includes('This list changed'));assert(!button(dialog,'Play'));
          assert.equal(writes.length,0);
        """)

    def test_failed_or_abandoned_estimates_cannot_start_a_run(self):
        self.run_js("""
          let reply;
          api=async url=>url.startsWith('/api/gauntlet?') ? new Promise((resolve,reject)=>{reply={resolve,reject};})
            : board('commander',[row('commander/c','Commander C')]);
          open();await settle();button(main.querySelector('.gb-row'),'Test deck').click();
          const dialog=document.querySelector('dialog');assert(!button(dialog,'Play'));
          reply.reject(new ApiError(503,'Try again in a moment.'));await settle();
          assert(!button(dialog,'Play'));button(dialog,'Try again').click();
          button(dialog,'Cancel').click();reply.resolve(plan(50));await settle();
          assert(!document.querySelector('dialog'));assert.equal(writes.length,0);
          // The route and profile switchers close a pending or already-loaded private estimate.
          button(main.querySelector('.gb-row'),'Test deck').click();
          closeAllSheets();reply.resolve(plan(123));await settle();
          assert(!document.querySelector('dialog'));assert.equal(writes.length,0);
          button(main.querySelector('.gb-row'),'Test deck').click();reply.resolve(plan(123));await settle();
          const formerPlay=button(document.querySelector('dialog'),'Play');
          closeAllSheets();state.profile={id:'user1'};formerPlay.click();await settle();
          assert(!document.querySelector('dialog'));assert.equal(writes.length,0);
        """)

    def test_no_play_when_the_gate_refuses_or_a_run_already_waits_or_plays(self):
        self.run_js("""
          state.simulations={may_start:false,why_not:'Only an admin can start Forge runs.'};
          runGate=simulationsGate;
          api=async()=>board('commander',[tested('commander/c','Commander C',.6)]);
          open();await settle();
          const controls=main.querySelector('.gb-controls'), play=button(controls,'Review run estimate');
          assert(play.disabled);assert(controls.textContent.includes('Only an admin can start Forge runs.'));
          play.click();assert(!document.querySelector('dialog'));
          state.simulations={may_start:true};syncRunControls(controls);assert(!play.disabled);
          const host=el('div');main.append(host);const view={mode:'popular',token:routeToken,profile:'matt'};
          const playing=gbRow(view,tested('commander/c','C',.6,{playing:{status:'running',done:40,total:2000,standard:true}}));
          assert(playing.textContent.includes('Playing: 40 of 2,000 games'));assert(!playing.querySelector('[data-focus="play:commander/c"]'));
          const waiting=gbRow(view,row('commander/c','C',{playing:{status:'queued',done:0,total:2000,standard:true}}));
          assert(waiting.textContent.includes('Waiting to play'));assert(!waiting.querySelector('[data-focus="play:commander/c"]'));
          const other=gbRow(view,row('commander/c','C',{playing:{status:'running',done:1,total:9,standard:false}}));
          assert(other.textContent.includes('Playing another sample'));assert(!other.querySelector('[data-focus="play:commander/c"]'));
          assert(!other.textContent.includes('started by'));
        """)

    def test_switching_back_shows_the_selected_formats_cached_rows_while_refreshing(self):
        self.run_js("""
          const pending=[];api=url=>new Promise(resolve=>pending.push(resolve));
          open();pending.shift()(board('commander',[row('commander/c','Commander C')]));await settle();
          button(main,'60-card').click();
          pending.shift()(board('constructed',[row('casual/a','Casual A')]));await settle();
          button(main,'Commander').click();
          const visible=()=>main.querySelector('.gb-row')?.getAttribute('data-deck');
          assert.equal(visible(),'commander/c');
          // A quick second switch must restore its own cached actions, even with a read in flight.
          button(main,'60-card').click();assert.equal(visible(),'casual/a');
          pending.shift()(board('commander',[row('commander/d','Commander D')]));await settle();
          assert.equal(visible(),'casual/a');
          pending.shift()(board('constructed',[row('casual/b','Casual B')]));await settle();
          assert.equal(visible(),'casual/b');assert.equal(writes.length,0);
        """)

    def test_library_revision_refresh_drops_cached_formats_and_an_in_flight_old_board(self):
        self.run_js("""
          library.decks_revision=data.decks_revision='initial';
          noteRuns=()=>{};
          const boards=[];api=(url,options)=>{
            if(url==='/api/matchups')return Promise.resolve({...data,decks_revision:'revised'});
            if(url==='/api/decks')return Promise.resolve({...library,decks_revision:'revised'});
            return new Promise(resolve=>boards.push({url,resolve,signal:options.signal}));
          };
          open();boards.shift().resolve(board('commander',[row('commander/c','Old Commander')]));await settle();
          button(main,'60-card').click();
          boards.shift().resolve(board('constructed',[row('casual/a','Old casual')]));await settle();
          button(main,'Commander').click();const oldRead=boards.shift();
          await matchupRefresh.refresh();await settle();
          assert(oldRead.signal.aborted);assert(!main.querySelector('.gb-row'));
          assert.equal(boards.length,1);
          oldRead.resolve(board('commander',[row('commander/c','Old Commander')]));await settle();
          assert(!main.querySelector('.gb-row'));
          boards.shift().resolve(board('commander',[row('commander/d','New Commander')]));await settle();
          assert.equal(main.querySelector('.gb-title').textContent,'New Commander');
          button(main,'60-card').click();assert(!main.querySelector('.gb-row'));
          boards.shift().resolve(board('constructed',[]));await settle();
          assert(main.textContent.includes('No 60-card decks to test yet.'));assert.equal(writes.length,0);
        """)

    def test_format_switch_reads_that_format_and_late_answers_after_a_profile_change_are_dropped(self):
        self.run_js("""
          const pending=[];api=(url,opts)=>new Promise(resolve=>pending.push({url,resolve}));
          open();
          pending[0].resolve(board('commander',[tested('commander/c','Commander C',.6)]));await settle();
          button(main,'60-card').click();
          assert.equal(pending[1].url,'/api/gauntlet/board?format=constructed');
          assert.equal(storage.get('decklab.testing.popularFormat'),'constructed');
          assert.equal(button(main,'60-card').getAttribute('aria-pressed'),'true');
          state.profile={id:'user1',name:'User1'};
          pending[1].resolve(board('constructed',[tested('casual/a','Someone else',.7)]));await settle();
          assert(!main.textContent.includes('Someone else'));
        """)

    def test_a_failed_read_says_why_with_try_again_and_no_catalogue_shows_the_admins_command(self):
        self.run_js("""
          let fail=true;api=async()=>{if(fail)throw new ApiError(500,'The PC is busy.');
            return board('commander',[],{state:'no_catalogue',sample:null,build_command:'python -m decklab.lib.forge gauntlet build'});};
          open();await settle();
          assert(main.textContent.includes("Popular decks couldn't be loaded. The PC is busy."));
          fail=false;button(main,'Try again').click();await settle();
          assert(main.textContent.includes("Popular decks aren't set up on this PC yet."));
          assert.equal(main.querySelector('.gb-command').textContent,'python -m decklab.lib.forge gauntlet build');
        """)

    def test_unexpected_failure_keeps_a_safe_reference_without_private_error_text(self):
        self.run_js("""
          api=async()=>{throw new TypeError('PRIVATE_ERROR_CARD_FILENAME');};
          open();await settle();
          assert(main.textContent.includes("Popular decks couldn't be loaded. Reference "));
          assert(!main.textContent.includes('PRIVATE_ERROR_CARD_FILENAME'));
          assert(button(main,'Try again'));
        """)

    def test_older_counts_and_row_notes_show(self):
        self.run_js("""
          api=async()=>board('commander',[
            row('commander/o','Older',{state:'stale_older',older:{reason:'forge',opponents:12,of:20,
              overall:{rate:.41,low:.33,high:.49},updated:'2026-11-02T00:00:00Z',earlier:false}}),
            row('commander/k','Rebuilt',{state:'stale_older',older:{reason:'catalogue',opponents:12,of:20,overall:null,
              updated:null,earlier:false}}),
            row('commander/u','Unread',{notes:["The list's earlier versions can't be read now."]})]);
          open();await settle();
          const items=main.querySelectorAll('.gb-row');
          assert(items[0].textContent.includes('12 of 20 opponents'),items[0].textContent);
          assert(items[1].textContent.includes("12 opponents' lists changed"));
          assert(items[2].textContent.includes("The list's earlier versions can't be read now."));
          assert(items[2].textContent.includes('Untested'));
        """)

    def test_a_redraw_keeps_the_focus_on_the_same_rows_control(self):
        self.run_js("""
          let playing=null;const calls=[];
          api=async url=>{calls.push(url);return board('commander',[tested('commander/c','Commander C',.6,{playing}),
            tested('commander/d','Commander D',.5)]);};
          open();await settle();
          const view={mode:'popular',token:routeToken,profile:'matt',gbEntries:new Map(),gbFormat:'commander',
            gbHost:main.querySelector('.gb')};
          view.gbEntries.set('commander',{answer:board('commander',[tested('commander/c','Commander C',.6),
            tested('commander/d','Commander D',.5)]),error:null,asked:1});
          gbDrawEntry(view,view.gbEntries.get('commander'));
          const help=view.gbHost.querySelector('.gb-help');help.open=true;help.fire('toggle');
          help.querySelector('summary').focus();gbDrawEntry(view,view.gbEntries.get('commander'));
          assert.equal(document.activeElement.dataset.focus,'scope:commander');
          assert(main.querySelector('.gb-help').getAttribute('open')!==null);
          const second=main.querySelectorAll('.gb-row')[1];
          const details=second.querySelectorAll('a').find(a=>a.textContent==='Details');details.focus();
          const pending=[];api=(url)=>new Promise(resolve=>pending.push(resolve));
          gbRefresh(view,null,{force:true});
          assert.equal(main.querySelectorAll('.gb-row')[1],second);     // a read starting doesn't redraw
          pending[0](board('commander',[tested('commander/c','Commander C',.6),tested('commander/d','Commander D',.5)]));
          await settle();
          assert.notEqual(main.querySelectorAll('.gb-row')[1],second);
          assert.equal(document.activeElement.dataset.focus,'details:commander/d');
          assert(main.contains(document.activeElement));
          // Play focused, then the row plays: the focus goes to its Details.
          button(main.querySelectorAll('.gb-row')[0],'Review run estimate').focus();
          api=async()=>board('commander',[tested('commander/c','Commander C',.6,
            {playing:{status:'queued',done:0,total:2000,standard:true}}),tested('commander/d','Commander D',.5)]);
          gbRefresh(view,null,{force:true});await settle();
          assert.equal(document.activeElement.dataset.focus,'details:commander/c');
          assert(main.contains(document.activeElement));
          clearTimeout(view.gbTimer);
        """)

    def test_a_run_starting_or_ending_reads_the_board_again(self):
        self.run_js("""
          const calls=[];api=async url=>{calls.push(url);return board('commander',[tested('commander/c','Commander C',.6)]);};
          open();await settle();assert.equal(calls.length,1);
          const view={mode:'popular',token:routeToken,profile:'matt',gbEntries:new Map(),gbFormat:'commander',
            gbHost:main.querySelector('.gb')};
          gbRefresh(view,{running:[]});await settle();assert.equal(calls.length,2);
          gbRefresh(view,{running:[]});await settle();assert.equal(calls.length,2);
          gbRefresh(view,{running:[{id:'j1',status:'queued'}]});await settle();assert.equal(calls.length,3);
          gbRefresh(view,{running:[{id:'j1',status:'queued'}]});await settle();assert.equal(calls.length,3);
        """)

    def test_one_muted_line_says_when_the_list_was_built_and_its_age_only_when_old(self):
        self.run_js("""
          const year=new Date().getFullYear();
          const cat=(extra={})=>({built:`${year}-11-02T12:00:00Z`,sha:'1a2b3c4d',age_days:8,old:false,...extra});
          let answer=board('commander',[tested('commander/c','Commander C',.5)],{catalogue:cat()});
          api=async()=>answer;
          open();await settle();
          let lines=main.querySelectorAll('.gb-built');
          assert.equal(lines.length,1);
          assert.equal(lines[0].textContent,`Popular decks list built 2 November ${year} (1a2b3c4d).`);
          assert((lines[0].getAttribute('class')||'').split(' ').includes('gt-small'));
          // Old: its age in plain words, and never a request to rebuild.
          assert.equal(gtBuiltLine(cat({age_days:120,old:true})).textContent,
            `Popular decks list built 2 November ${year} (1a2b3c4d), 4 months ago.`);
          assert(!/rebuild|build again/i.test(gtBuiltLine(cat({age_days:400,old:true})).textContent));
          // No sha, no line without a build time, and none before a catalogue exists.
          assert.equal(gtBuiltLine(cat({sha:null})).textContent,`Popular decks list built 2 November ${year}.`);
          assert.equal(gtBuiltLine(null),null);assert.equal(gtBuiltLine({built:null,sha:'x'}),null);
          assert.equal(gtBuiltLine({built:'soon',sha:'x'}),null);
          clear(main);answer=board('commander',[],{state:'no_catalogue',sample:null,catalogue:null});
          open();await settle();
          assert(!main.querySelector('.gb-built'));
          // An answer from an older server (no catalogue) draws no line.
          clear(main);answer=board('commander',[]);open();await settle();
          assert(!main.querySelector('.gb-built'));
        """)


if __name__ == "__main__":
    unittest.main()
