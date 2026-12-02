'use strict';
// Real renderer and controls over explicitly intercepted synthetic simulator responses.
// No request reaches a simulator, database write or installed Deck Lab server.
const path = require('node:path');
const assert = require('node:assert/strict');
const { run } = require('./common.js');

const HOME = 'casual/safari-fixture';
const OTHER = 'casual/synthetic-opponent';
const SHA = 'b'.repeat(64), TEST = 'c'.repeat(64);
const EARLIER = 'e'.repeat(64);
const STOP = 'stop:'+'f'.repeat(32);

function response(state, chosen, match, asked = 20, done = 7) {
  const reference = (id, title) => ({id, title, version:'target', card_sha:SHA});
  const baseline = reference(match.home, 'Synthetic home woodland deck');
  const opponent = reference(match.other, 'Synthetic woodland opponent');
  const counts = (wins, failed = 0) => ({asked, completed:asked-failed, wins, losses:asked-failed-wins,
    draws:0, failed, timeouts:0, cancelled:0, unplayed:0, win_rate:100*wins/(asked-failed),
    win_rate_interval:{low:20,high:80,confidence:0.95}});
  const saved = ['saved','partial'].includes(state);
  const answer = {deck:baseline, opponent:chosen ? opponent : null, format:match.format, mode:'one-on-one',
    choices:[opponent], games_choices:[10,20,50], default_games:10, may_start:true, why_not:null,
    ready:state !== 'unavailable', test:saved || state === 'running' ? TEST : null,
    status:state === 'running' ? 'running' : saved ? 'done' : 'none', job:null, result:null,
    engines:{forge:{ready:true,version:'synthetic-forge',problem:null},
      xmage:{ready:state !== 'unavailable',version:'synthetic-xmage',problem:state === 'unavailable'
        ? 'XMage is not set up on this synthetic server.' : null}},
    note:'These are 1v1 games, including Commander; they do not predict a multiplayer pod.'};
  if(state === 'running') answer.job = {test:TEST,status:'running',by:'Matt',done,total:2*asked,ahead:0,games_per_engine:asked,
    baseline,opponent,may_stop:true,stop_handle:STOP,error:null,cancelled_by:null};
  if(saved) answer.result = {id:TEST,plan_id:TEST,format:match.format,mode:'one-on-one',games_per_arm:asked,
    has_variant:false,current:true,status:state === 'partial' ? 'partial' : 'done',
    decks:{baseline,opponent},engines:{
      forge:{status:'done',version:'synthetic-forge',baseline:counts(asked*0.6),variant:null,problem:null},
      xmage:{status:state === 'partial' ? 'partial' : 'done',version:'synthetic-xmage',
        baseline:counts(asked === 20 ? 7 : 3,state === 'partial' ? 3 : 0),variant:null,
        problem:state === 'partial' ? 'Synthetic incomplete game.' : null,
        coverage:{status:'supported',missing:[]}}},
    agreement:{status:'not_applicable',text:'Two independent scores; no combined win rate.'}};
  return answer;
}

run('crosscheck', async review => {
  review.report.scope='Cross-check renderer, states and intercepted explicit start; synthetic responses only, no engine or database writes.';
  review.report.results=[];
  const specs=[];
  for(const theme of ['light','dark']) {
    for(const width of (review.options.smoke ? [393,1440] : [320,393,820,1440]))
      specs.push({theme,width,state:'saved'});
    for(const state of (review.options.smoke ? ['unavailable','running'] : ['unavailable','running','partial','failed','loading']))
      specs.push({theme,width:393,state});
  }
  review.report.expected_captures=specs.length;
  for(const spec of specs) {
    const normalEntry=spec.state==='saved' && spec.width===393 && spec.theme==='light';
    const match=normalEntry ? {home:'commander/woodland-council',other:'commander/synthetic-river',format:'commander'}
      : {home:HOME,other:OTHER,format:'casual'};
    const result={spec,status:'failed',page_errors:[],http_errors:[],synthetic_writes:[]};
    let context,release;
    try {
      review.select();
      context=await review.context({...spec,height:900,coarse:spec.width<1000});
      const page=await context.newPage();
      review.observe(page,result.page_errors,result.http_errors);
      const failureText='Failed to load resource: the server responded with a status of 503 (Service Unavailable)';
      let expectedFailureConsole=0;
      if(spec.state==='failed' && review.options.strictConsole) page.on('console',message=>{
        const source=message.location().url;
        if(message.type()!=='error' || message.text()!==failureText || !source.startsWith(review.origin+'/api/crosscheck?')) return;
        const url=new URL(source);
        if(url.searchParams.get('id')===HOME && url.searchParams.get('version')==='target') expectedFailureConsole++;
      });
      const gate=new Promise(resolve=>{release=resolve;});
      let reads=0,simulationState=spec.state,progress=15,releaseProgress=false;
      await page.route('**/api/crosscheck**',async route=>{
        const request=route.request(),url=new URL(request.url());
        assert.equal(url.origin,review.origin);
        if(request.method()==='POST') {
          assert(normalEntry);
          const body=request.postDataJSON();
          assert.equal(body.profile,'matt');
          if(url.pathname==='/api/crosscheck/run') {
            assert.equal(body.id,match.home);assert.equal(body.opponent,match.other);
            assert.equal(body.expected_card_sha,SHA);assert.equal(body.expected_opponent_card_sha,SHA);
            assert.equal(body.games,10);simulationState='running';
            result.synthetic_writes.push('start');
            return route.fulfill({status:202,json:{status:'running',test:EARLIER}});
          }
          assert.equal(url.pathname,'/api/crosscheck/stop');assert.equal(body.test,TEST);
          assert.equal(body.stop_handle,STOP);
          assert.equal(progress,18,'Stop should be confirmed after a fresh progress response');
          simulationState='partial';result.synthetic_writes.push('stop');
          const answer=response('partial',true,match,10);
          answer.status='error';
          answer.job={test:TEST,status:'error',error:'stopped',may_stop:false,done:18,total:20,
            games_per_engine:10,baseline:answer.deck,opponent:answer.opponent};
          return route.fulfill({status:200,json:answer});
        }
        assert.equal(url.pathname,'/api/crosscheck','Capture only permits read requests');
        assert.equal(request.method(),'GET');
        assert.equal(url.searchParams.get('id'),match.home);
        reads++;
        if(spec.state==='loading') await gate;
        if(spec.state==='failed') return route.fulfill({status:503,json:{error:'Synthetic simulator check is temporarily unavailable.'}});
        if(normalEntry && simulationState==='running') {
          if(!releaseProgress) assert.equal(url.searchParams.get('test'),null,'Recovery must read the chosen pair without the older check');
          else progress=18;
        }
        const answer = response(simulationState,!!url.searchParams.get('opponent'),match,
          normalEntry && simulationState!=='saved' ? 10 : 20,normalEntry ? progress : 7);
        if (spec.state === 'saved' && answer.result) {
          const archived = {id:match.format+'/archived',title:'Archived river deck',version:'target',card_sha:EARLIER};
          answer.history = [
            {id:TEST,baseline:answer.deck,opponent:answer.result.decks.opponent,finished:'2000-02-01T00:00:00Z',status:'done'},
            {id:EARLIER,baseline:answer.deck,opponent:archived,finished:'2000-01-01T00:00:00Z',status:'partial'},
          ];
          if (url.searchParams.get('test') === EARLIER) {
            const earlier = response('partial',false,match).result;
            Object.assign(earlier, {id:EARLIER,plan_id:EARLIER,current:false});
            earlier.decks.opponent = archived;
            answer.result = earlier;
            answer.test = EARLIER;
            answer.status = 'partial';
          }
        }
        return route.fulfill({status:200,json:answer});
      });
      if(normalEntry) {
        await page.goto(review.pageUrl(review.config.ready.routes.commander,spec.theme),{waitUntil:'domcontentloaded'});
        await page.getByRole('tab',{name:'Analysis',exact:true}).click();
        for(const selector of ['.deck-tests > summary','.deck-other-tests > summary']) {
          const disclosure=page.locator(selector);
          await disclosure.focus();
          await page.keyboard.press('Enter');
          assert(await disclosure.evaluate(node=>node.parentElement.open));
        }
        await page.waitForURL(/(?:[?&])part=advanced(?:&|$)/);
        await page.reload({waitUntil:'domcontentloaded'});
        await page.getByRole('button',{name:'Choose a pod',exact:true}).waitFor();
        result.advancedDisclosuresReopened=true;
      } else {
        await page.goto(review.pageUrl('/#/deck?id='+encodeURIComponent(match.home)+'&v=target&tab=analysis&part=crosscheck',spec.theme),
          {waitUntil:'domcontentloaded'});
      }
      const section=page.locator('#sec-crosscheck');
      await section.waitFor({state:'visible'});
      assert.equal(reads,0,'Collapsed feature unexpectedly read simulator state');
      await section.getByRole('button',{name:'Open simulator checks',exact:true}).click();
      if(spec.state==='loading') await section.getByText('Loading the simulator check…',{exact:true}).waitFor();
      else if(spec.state==='failed') await section.getByText(/temporarily unavailable/).waitFor();
      else await section.locator('#cc-opponent').waitFor();
      await page.evaluate(()=>document.fonts.ready);
      await section.evaluate(node=>scrollTo(0,Math.max(0,scrollY+node.getBoundingClientRect().top-80)));
      await page.waitForTimeout(150);
      if(spec.state==='saved') {
        assert.equal(await section.getByRole('rowheader').count(),2);
        assert.equal(await section.getByRole('columnheader').count(),5);
        assert(await section.locator('.cc-table').evaluate(node => node.scrollWidth <= node.clientWidth + 1),
          'All simulator scores should fit without horizontal scrolling');
        for(const label of ['Forge','XMage']) {
          const heading = section.getByRole('rowheader',{name:label,exact:true});
          await heading.scrollIntoViewIfNeeded();
          const unoccluded=await heading.evaluate(node=>{
            const box=node.getBoundingClientRect();
            return node.contains(document.elementFromPoint(box.left+box.width/2,box.top+box.height/2));
          });
          assert(unoccluded,`The ${label} result is covered by another element`);
        }
        assert(await section.getByText('60.0%',{exact:true}).isVisible());
        assert(await section.getByText('35.0%',{exact:true}).isVisible());
        assert(await section.getByText(/no combined win rate/).first().isVisible());
        await section.locator('.cc-result').scrollIntoViewIfNeeded();
        if (normalEntry) {
          await section.getByText('Other saved checks (1)', {exact:true}).click();
          await section.getByRole('button', {name:/vs Archived river deck/}).click();
          await section.getByRole('heading', {name:/Saved check: .* vs Archived river deck/}).waitFor();
          const cells = await section.getByRole('row').filter({has:page.getByRole('rowheader', {name:'XMage'})})
            .locator('.cc-value').allTextContents();
          assert.equal(cells[0], '17');
          assert.equal(cells.at(-1), '3');
          await section.getByText('Lists tested', {exact:true}).click();
          assert((await section.locator('.cc-result').innerText()).includes('List ID ' + EARLIER.slice(0, 8)));
          assert.deepEqual(result.synthetic_writes, []);
          result.earlier_check = {completed:17, unfinished:3, opponent:'Archived river deck'};
        }
        await section.locator('#cc-opponent').selectOption(match.other);
        await page.waitForTimeout(150);
        assert.equal(await section.locator('#cc-opponent').inputValue(),match.other);
        assert(!(await section.getByRole('button',{name:'Run both simulators',exact:true}).isDisabled()));
      }
      if(spec.state==='unavailable') assert(await section.getByRole('button',{name:'Run both simulators',exact:true}).isDisabled());
      if(spec.state==='running') assert(await section.getByRole('button',{name:'Stop check',exact:true}).isVisible());
      result.metrics=await section.evaluate(node=>({text:node.innerText,width:innerWidth,
        scrollWidth:document.documentElement.scrollWidth,clientWidth:document.documentElement.clientWidth,
        overflow:[...node.querySelectorAll('*')].filter(n=>{
          const b=n.getBoundingClientRect();return b.width>0 && (b.right>innerWidth+1 || b.left < -1);
        }).slice(0,10).map(n=>({tag:n.tagName,text:n.textContent.trim().slice(0,80)}))}));
      assert(result.metrics.scrollWidth<=result.metrics.clientWidth+1,'Cross-check introduced document overflow');
      result.png=`${spec.state}-${spec.width}-${spec.theme}.png`;
      await page.screenshot({path:path.join(review.out,result.png),fullPage:false,animations:'disabled'});
      if(normalEntry) {
        await section.getByRole('button',{name:'Run both simulators',exact:true}).click();
        await section.getByText(/Refresh this check before trying again/).waitFor();
        assert(await section.getByRole('button',{name:'Run both simulators',exact:true}).isDisabled());
        await section.getByRole('button',{name:'Refresh check',exact:true}).click();
        await section.getByText('The simulator check is playing.',{exact:true}).waitFor();
        assert.deepEqual(result.synthetic_writes,['start']);
        assert.equal(new URL(page.url()).hash.includes(TEST),true);
        result.recoveredAfterUnconfirmedStart=true;
        await section.getByText('15 of 20 games processed.',{exact:true}).waitFor();
        await section.getByRole('button',{name:'Stop check',exact:true}).click();
        const dialog=page.getByRole('dialog');
        await dialog.waitFor();
        releaseProgress=true;
        await section.getByText('18 of 20 games processed.',{exact:true}).waitFor();
        await dialog.getByRole('button',{name:'Stop check',exact:true}).click();
        await section.getByText(/The check was stopped/).waitFor();
        assert.deepEqual(result.synthetic_writes,['start','stop']);
        result.explicitStartAndStop=true;
        result.stoppedAfterProgressRefresh=true;
      }
      if(spec.state==='failed') {
        const expected=result.http_errors.filter(error=>{
          const url=new URL(error.url,review.origin);
          return error.status===503 && url.pathname==='/api/crosscheck' && url.searchParams.get('id')===HOME
            && url.searchParams.get('version')==='target';
        });
        assert.equal(expected.length,1,'Expected exactly one synthetic cross-check failure');
        expected[0].category='expected_failure_state';
        const index=result.page_errors.indexOf('Console error: '+failureText);
        if(expectedFailureConsole===1 && index>=0)
          result.expected_console_error=result.page_errors.splice(index,1)[0];
      }
      assert.equal(result.page_errors.length,0,'Uncaught cross-check page error');
      assert(!result.http_errors.some(error=>error.category==='unexpected_http_error'),'Unexpected cross-check HTTP failure');
      result.reads=reads;result.status='captured';
    } catch(error) {result.error=review.safeText(error.message);}
    finally {if(release)release();if(context)await context.close();review.report.results.push(result);review.save();}
    review.checkCancelled();
  }
  assert.equal(review.report.results.filter(result=>result.status!=='captured').length,0,'Cross-check capture failed');
});
