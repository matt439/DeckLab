'use strict';
// Native pod choices and reviewed Start, with every simulator reply intercepted in the browser.
const path = require('node:path');
const assert = require('node:assert/strict');
const {run} = require('./common.js');

const KEY = 'a'.repeat(64);
const OTHER_KEY = 'b'.repeat(64);
const STOP = 'stop:'+'f'.repeat(32);
const SIDES = [
  ['commander/woodland-council', 'Synthetic woodland council and the very patient forest', 2],
  ['commander/synthetic-river', 'Synthetic river explorers', 2],
  ['user2/commander/synthetic-public', 'Synthetic public mountain assembly', 3],
  ['commander/synthetic-night', 'Synthetic midnight conclave', 3],
].map(([id,title,target_bracket],index) => ({id,title,target_bracket,kind:'commander',version:'target',
  card_sha:String(index+1).repeat(64),public:id.startsWith('user2/')}));
const PRECON_SIDES = [SIDES[0], ...[
  ['FixtureWoodland_FDC','Synthetic woodland precon'],
  ['FixtureDragon_FDC','Synthetic dragon precon'],
  ['FixtureRiver_FDC','Synthetic river precon'],
].map(([file,title],i)=>({id:'gauntlet:precon/'+file,title,target_bracket:2,kind:'commander',version:'target',
  card_sha:String(i+5).repeat(64),source_name:'MTGJSON',source_url:`https://mtgjson.com/api/v5/decks/${file}.json`}))];
const LINEUP = {id:'published-precons',title:'Bracket 2 precons',target_bracket:2,precons:PRECON_SIDES.slice(1)};

function saved(partial = false, sides = SIDES, lineup = null) {
  const counted = partial ? 6 : 16, wins = partial ? [2,1,1,1] : [5,4,4,3];
  return {key:KEY,kind:'pods',sides,decks:sides,lineup,games:16,planned:16,completed:partial?8:16,
    remaining:partial?8:0,state:partial?'stopped':'done',statistical_only:true,
    note:'Synthetic statistics only; clock stops are excluded.',
    summary:{pods:partial?8:16,counted,draws:partial?1:0,clock_stops:partial?2:0,failed_batches:partial?1:0,
      by_deck:Object.fromEntries(sides.map((side,index) => [side.id,{wins:wins[index],pods:counted,
        rate:wins[index]/counted,range:[0.08,0.62]}]))}};
}

function answer(mode, stage = 'none', precon = false) {
  const blocked = mode === 'blocked';
  const sides=precon ? PRECON_SIDES : SIDES, lineup=precon ? LINEUP.id : null;
  const result = mode === 'partial' ? saved(true,sides,lineup) : stage === 'done' ? saved(false,sides,lineup) : null;
  return {key:stage==='none' && mode!=='partial'?null:KEY,status:mode==='partial'?'done':stage,
    sides:stage==='none' && mode!=='partial'?[]:sides,result,lineups:precon?[LINEUP]:[],lineup,
    ...(stage==='none' && mode!=='partial'?{}:{games:16}),
    job:stage==='running'?{status:'running',done:4,total:16,ahead:0,may_stop:true,stop_handle:STOP}:null,
    notice:mode==='partial'?'The pod run was stopped; every game that finished is kept.':null,error:null,
    choices:SIDES,results:result?[result]:mode==='ready'?[saved()]:[],
    running:mode==='ready' && stage==='none'?[{key:'pods:'+OTHER_KEY,kind:'pods',
      title:'Synthetic active Commander pod with a long descriptive title',status:'running',
      done:4,total:16,may_stop:false,link:'#/forge-pods?key='+OTHER_KEY}]:[],
    game_choices:[16,32,64,128],default_games:16,
    simulations:{may_start:!blocked,why_not:blocked?'Only an admin can start simulations right now.':null},
    forge:{ready:true,problem:null}};
}

async function checkAdvancedDisclosure(page, advanced) {
  const summary = advanced.locator(':scope > summary');
  const part = name => page.waitForURL(url => new URLSearchParams(url.hash.split('?')[1]).get('part') === name);
  const alignSummaryAtBottom = () => summary.evaluate(node => {
    const floor = document.querySelector('.tabbar')?.getBoundingClientRect();
    const visibleBottom = floor?.height ? Math.min(innerHeight, floor.top) : innerHeight;
    window.scrollBy(0, node.getBoundingClientRect().bottom - visibleBottom + 4);
    const {left, right, top, bottom} = node.getBoundingClientRect();
    return {x: (left + right) / 2, y: (top + bottom) / 2, scrollY, visibleBottom, summaryBottom: bottom};
  });
  const measure = () => summary.evaluate(async node => {
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const heading = node.parentElement.querySelector('#h-pod').getBoundingClientRect();
    const tabs = document.querySelector('.deck-tabs').getBoundingClientRect();
    return {scrollY, headingTop: heading.top, headingBottom: heading.bottom, tabsBottom: tabs.bottom,
      focused: node === document.activeElement};
  });
  const receipts = [];
  await summary.focus();
  for (const input of ['keyboard', 'pointer']) {
    const before = await alignSummaryAtBottom();
    assert(before.summaryBottom <= before.visibleBottom && before.summaryBottom > before.visibleBottom - 8,
      'The disclosure starts at the bottom of the usable viewport');
    if (input === 'keyboard') await page.keyboard.press('Enter');
    else await page.mouse.click(before.x, before.y);
    await part('advanced');
    assert.equal(await advanced.evaluate(node => node.open), true);
    const after = await measure();
    assert(after.scrollY > before.scrollY && after.headingTop >= after.tabsBottom &&
      after.headingBottom <= before.visibleBottom, 'Opening must reveal the complete pod heading: ' + JSON.stringify({before, after}));
    assert(after.focused, 'Opening leaves focus on the native summary');
    receipts.push({input, before, after});
    if (input === 'keyboard') {
      await page.keyboard.press('Tab');
      assert(await advanced.getByRole('button', {name: 'Choose a pod', exact: true})
        .evaluate(node => node === document.activeElement), 'Tab enters the newly revealed test controls');
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Enter');
      await part('gauntlet');
      assert.equal(await advanced.evaluate(node => node.open), false);
      assert(await summary.evaluate(node => node === document.activeElement), 'Closing retains summary focus');
    }
  }
  return receipts;
}

run('forge-pods', async review => {
  review.report.scope='Synthetic saved opponents and published-precon lineup, explicit review and Start, recovery after an unconfirmed Start, and complete or partial results. All simulator requests are intercepted; no Forge, state or inventory write.';
  review.report.results=[];
  const specs=[];
  for(const theme of ['light','dark']) {
    for(const width of (review.options.smoke?[393]:[320,393,820,1440])) specs.push({theme,width,mode:'ready'});
    specs.push({theme,width:393,mode:'blocked'},{theme,width:820,mode:'partial'});
  }
  specs.push({theme:'light',width:393,mode:'precon'});
  for (const textScale of [100, 125]) specs.push({theme:'light',width:1280,height:852,mode:'ready',textScale});
  review.report.expected_captures=specs.length;
  for(const spec of specs) {
    const precon=spec.mode==='precon', sides=precon?PRECON_SIDES:SIDES;
    const layout = `${spec.width}-${spec.theme}${spec.textScale ? `-root${spec.textScale}` : ''}`;
    const result={spec,status:'failed',page_errors:[],http_errors:[],synthetic_requests:[]};let context;
    try {
      review.select('matt');context=await review.context({...spec,height:spec.height??1000,coarse:spec.width<1000});
      const page=await context.newPage();page.setDefaultTimeout(10000);review.observe(page,result.page_errors,result.http_errors);
      let stage='none',checks=0,starts=0,stops=0,reads=0,finish=false;
      await page.route('**/api/forge/pods**',async route => {
        const request=route.request(),url=new URL(request.url());
        assert.equal(url.origin,review.origin,'Only the owned fixture origin may be intercepted');
        if(url.pathname==='/api/forge/pods') {
          assert.equal(request.method(),'GET');
          reads++;
          if (spec.mode !== 'partial') assert.equal(url.searchParams.get('deck'), SIDES[0].id);
          if(precon && stage!=='none') assert.equal(url.searchParams.get('key'),KEY);
          if(stage==='running' && finish) stage='done';
          return route.fulfill({status:200,json:answer(stops?'partial':spec.mode,stage,precon)});
        }
        assert.equal(request.method(),'POST');
        const body=request.postDataJSON();result.synthetic_requests.push({path:url.pathname,body});
        const selections=(precon?SIDES.slice(0,1):SIDES).map(side => ({id:side.id,version:'target'}));
        const requestChoices={profile:'matt',decks:selections,games:16,...(precon?{lineup:LINEUP.id}:{})};
        if(url.pathname==='/api/forge/pods/plan') {
          checks++;if(!stops) assert.equal(starts,0);assert.deepEqual(body,requestChoices);
          const plan=answer(stops?'partial':spec.mode,stops?'done':'none',precon);plan.key=KEY;plan.sides=sides;
          plan.plan=stops?{games:16,remaining:8,completed:8,estimated_seconds:576}
            :precon?{games:16,remaining:12,completed:4,estimated_seconds:864}:{games:16,remaining:16,completed:0};
          return route.fulfill({status:200,json:plan});
        }
        if(url.pathname==='/api/forge/pods/stop') {
          assert(precon);stops++;assert.equal(starts,1);assert.equal(stops,1);
          assert.deepEqual(body,{profile:'matt',key:KEY,stop_handle:STOP});
          stage='done';
          return route.fulfill({status:200,json:answer('partial',stage,true)});
        }
        assert.equal(url.pathname,'/api/forge/pods/run');starts++;assert.equal(checks,1);assert.equal(starts,1);
        assert(spec.mode==='ready' || precon);
        assert.deepEqual(body,{...requestChoices,expected_key:KEY});
        stage='running';
        const started=answer(spec.mode,stage,precon);
        if(precon) started.key=OTHER_KEY;
        return route.fulfill({status:202,json:started});
      });
      await page.route('**/api/matchups**',route => {
        assert.equal(route.request().method(),'GET');
        return route.fulfill({status:200,json:{running:stage==='running'?[{
          key:'pods:'+KEY,kind:'pods',title:'Four-player Commander pod',status:'running',
          done:4,total:16,ahead:0,sides:null,by:'Matt',may_stop:true,link:'#/forge-pods?key='+KEY,
        }]:[]}});
      });
      const fromDeck = spec.mode !== 'partial';
      if (fromDeck) {
        await page.goto(review.pageUrl(review.config.ready.routes.commander,spec.theme), {waitUntil:'domcontentloaded'});
        if (spec.textScale) await page.evaluate(scale => document.documentElement.style.fontSize = `${scale}%`, spec.textScale);
        await page.getByRole('tab',{name:'Analysis',exact:true}).click();
        const tests = page.locator('.deck-tests');
        await tests.locator(':scope > summary').click();
        await tests.getByRole('heading',{name:'Forge gauntlet',exact:true}).waitFor();
        assert.equal(await tests.getByRole('button',{name:'Choose a pod',exact:true}).count(), 0);
        if (spec.textScale) result.advancedDisclosure = await checkAdvancedDisclosure(page, tests.locator('#sec-advanced'));
        else await tests.getByText('Four-player pod tests',{exact:true}).click();
        await tests.getByRole('heading',{name:'Four-player Commander pod',exact:true}).waitFor();
        assert.equal(await tests.locator('#sec-crosscheck').count(), 0);
        assert.equal(reads,0);
        await tests.getByRole('button',{name:'Choose a pod',exact:true}).click();
      } else {
        await page.goto(review.pageUrl('/#/forge-pods'+(spec.mode==='partial'?'?key='+KEY:''),spec.theme),
          {waitUntil:'domcontentloaded'});
      }
      await page.getByRole('heading',{name:fromDeck?'Choose the pod':'Pod win shares',exact:true}).waitFor();
      if (!fromDeck) assert.equal(await page.locator('.fp-chooser').count(), 0);
      if (fromDeck) {
        assert.equal(await page.locator('#fp-deck-0').inputValue(), SIDES[0].id+'|target');
        assert(await page.locator('#fp-deck-0').isDisabled());
        assert.equal(await page.getByLabel('This deck', {exact:true}).count(), 1);
        assert.equal(await page.getByLabel('Opponent 3', {exact:true}).count(), 1);
      }
      await page.evaluate(() => document.fonts.ready);
      if(spec.mode==='ready') {
        const active=page.locator('[aria-labelledby="fp-running-heading"]');
        const history=page.locator('.fp-history-list');
        await active.waitFor({state:'visible'});await history.waitFor({state:'visible'});
        assert((await active.innerText()).includes('Synthetic active Commander pod'));
        assert((await history.innerText()).includes('Synthetic woodland council'));
        for(const [name,rows] of [['active-list',active],['saved-list',history]]) {
          await rows.scrollIntoViewIfNeeded();
          result[name+'Metrics']=await rows.evaluate(node => ({text:node.innerText,
            documentOverflow:document.documentElement.scrollWidth>document.documentElement.clientWidth+1,
            rows:[...node.querySelectorAll('.mu-row')].map(row=>({text:row.innerText,
              width:row.getBoundingClientRect().width,names:row.querySelector('.mu-names')?.innerText}))}));
          assert(!result[name+'Metrics'].documentOverflow,'Pod list row document overflow');
          assert(result[name+'Metrics'].rows.every(row=>row.names),'Shared row-name helper missing');
          result[name+'Png']=`${name}-${layout}.png`;
          await page.screenshot({path:path.join(review.out,result[name+'Png']),fullPage:false,animations:'disabled'});
        }
      }
      if(spec.mode==='partial') {
        await page.getByRole('heading',{name:'Pod win shares',exact:true}).waitFor();
        assert.equal(await page.locator('.fp-share').count(),4);
        assert.equal(await page.locator('.fp-completion').innerText(), 'Stopped · 8 of 16 games completed · 6 counted');
        const layout = await page.locator('.fp-page').evaluate(root => ({
          crumb: root.querySelector('.fp-back nav').getClientRects().length,
          backWrapper: root.querySelector('.fp-back').getClientRects().length,
          refreshWrapper: root.querySelector('.mu-refresh').getClientRects().length,
          status: root.querySelector('.mu-refresh [role="status"]') !== null,
          headerBack: document.querySelector('.topbar-back')?.getClientRects().length,
          firstRowTop: root.querySelector('.fp-share').getBoundingClientRect().top,
          barTop: document.querySelector('#tabbar').getBoundingClientRect().top,
        }));
        assert(layout.status && !layout.backWrapper && !layout.refreshWrapper);
        if (spec.width < 600) assert(!layout.crumb && layout.headerBack && layout.firstRowTop < layout.barTop);
        if (spec.width >= 1000) assert(layout.crumb);
      } else {
        if(precon) {
          await page.getByLabel('Lineup',{exact:true}).selectOption(LINEUP.id);
          assert.equal(await page.getByLabel('Opponent 3',{exact:true}).isVisible(),false);
          for(const deck of LINEUP.precons) {
            const source=page.getByRole('link',{name:`MTGJSON list for ${deck.title}`,exact:true});
            assert.equal(await source.getAttribute('href'),deck.source_url);
          }
        } else {
          for(let index=1;index<4;index++) await page.locator('#fp-deck-'+index).selectOption(SIDES[index].id+'|target');
        }
        const start=page.getByRole('button',{name:'Start',exact:true});
        assert.equal(await page.getByRole('button',{name:'Check this pod',exact:true}).count(),0);
        assert.equal(await start.count(),1);assert.equal(starts,0);
        if(spec.mode==='blocked') {
          assert(await start.isDisabled());
          assert(await page.locator('.fp-blocked').isVisible());
          assert((await page.locator('#fp-start-reason').innerText()).includes('Only an admin'));
          await page.waitForTimeout(250);
          assert.equal(checks,0);assert.equal(starts,0,'Blocked start should not plan or launch a run');
        } else {
          await page.getByRole('heading',{name:'Ready to start',exact:true}).waitFor();
          assert.equal(checks,1);assert.equal(starts,0,'Live plan check never launches a run');
          assert(await start.isEnabled());
          if(precon) {
            const plan=page.locator('.fp-plan');
            assert(await plan.getByText(/4 of 16.*12 remaining games.*rotating seats/).isVisible());
            assert(await plan.getByText(/About .* for 12 remaining games with one Forge worker/).isVisible());
          }
          result.reviewPng=`${precon?'precon-review':'review'}-${layout}.png`;
          await page.screenshot({path:path.join(review.out,result.reviewPng),fullPage:false,animations:'disabled'});
          await start.click();
          if(precon) {
            const refresh=page.locator('.fp-message').getByRole('button',{name:'Refresh',exact:true});
            await refresh.waitFor();
            assert.equal(new URL(page.url()).hash.includes(OTHER_KEY),false);
            await refresh.click();
          }
          await page.getByRole('heading',{name:'Playing this pod',exact:true}).waitFor();
          assert.equal(starts,1);assert((await page.locator('.fp-live').innerText()).includes('4 of 16'));
          if(precon) assert.equal(new URL(page.url()).hash.includes(KEY),true);
          const activity=page.locator('#shell-status .run-activity');await activity.waitFor();await activity.click();
          await page.locator('#run-details').waitFor({state:'visible'});
          assert((await page.locator('#run-details').innerText()).includes('Four-player Commander pod'));
          result.runningPng=`${precon?'precon-running':'running'}-${layout}.png`;
          await page.screenshot({path:path.join(review.out,result.runningPng),fullPage:false,animations:'disabled'});
          await page.keyboard.press('Escape');
          if(precon) {
            await page.locator('.fp-live').getByRole('button',{name:'Stop',exact:true}).click();
            await page.getByRole('dialog').getByRole('button',{name:'Stop it',exact:true}).click();
            await page.getByText(/The pod run was stopped/).waitFor();
          } else finish=true;
          await page.getByRole('heading',{name:'Pod win shares',exact:true}).waitFor({timeout:15000});
          assert.equal(await page.locator('.fp-share').count(),4);
          assert.equal(await page.locator('.fp-completion').innerText(),
            precon ? 'Stopped · 8 of 16 games completed · 6 counted' : '16 of 16 games completed');
          if(precon) result.recoveredAndStoppedPublishedLineup=true;
        }
      }
      const target=spec.mode==='blocked'?page.locator('.fp-chooser'):page.locator('.fp-results');
      if(spec.mode!=='blocked') {
        const shares=target.locator('.fp-share'),details=target.locator('.fp-result-details');
        assert.deepEqual(await shares.locator('h3').allTextContents(),sides.map(side=>side.title));
        assert((await shares.allInnerTexts()).every(text=>text.includes('Range ')));
        assert(!(await target.innerText()).includes('95% Wilson intervals'));
        const edges=await shares.evaluateAll(nodes=>nodes.map(row=>({
          name:row.querySelector('h3').getBoundingClientRect().left,
          share:row.querySelector('.fp-share-value').getBoundingClientRect().right,
        })));
        assert(edges.every(edge=>Math.abs(edge.name-edges[0].name)<1 && Math.abs(edge.share-edges[0].share)<1),
          'Deck names and win shares must align down the four rows');
        assert(!(await target.innerText()).includes('List ID'),'A closed result exposes revision details');
        await details.locator('summary').focus();await page.keyboard.press('Enter');
        assert.equal((await details.innerText()).split('95% Wilson intervals').length-1,1);
        assert.equal((await details.innerText()).split('25% equal share').length-1,1);
        if (spec.mode==='partial' || precon) {
          for(const fact of ['6 counted pod games','1 draw included','2 clock stops excluded','1 failed batch']) {
            assert((await details.innerText()).includes(fact));
          }
        }
        for(const side of sides) assert((await details.innerText()).includes('List ID '+side.card_sha.slice(0,8)));
        await page.keyboard.press('Enter');
        assert.equal(await details.getAttribute('open'),null);
        if(spec.width===320) {
          result.enlargedShareWidths=await target.evaluate(node=>{
            const style=document.documentElement.style, prior=style.fontSize;
            style.fontSize='200%';
            try {
              return [...node.querySelectorAll('.fp-share')].map(row=>({width:row.clientWidth,content:row.scrollWidth}));
            } finally {style.fontSize=prior;}
          });
          assert(result.enlargedShareWidths.every(row=>row.content<=row.width+1),'An enlarged pod share overflows its row');
        }
      }
      await target.scrollIntoViewIfNeeded();
      result.metrics=await page.evaluate(() => ({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,
        clientWidth:document.documentElement.clientWidth,shares:[...document.querySelectorAll('.fp-share')].map(node=>node.innerText),
        choices:[...document.querySelectorAll('.fp-deck')].map(node=>({value:node.value,width:node.getBoundingClientRect().width}))}));
      assert(result.metrics.scrollWidth<=result.metrics.clientWidth+1,'Document overflow');
      assert.equal(result.synthetic_requests.length,precon?3:spec.mode==='ready'?2:0);
      result.png=`${spec.mode}-${layout}.png`;
      await page.screenshot({path:path.join(review.out,result.png),fullPage:false,animations:'disabled'});
      assert.equal(result.page_errors.length,0,'Uncaught browser error');
      assert(!result.http_errors.some(error=>error.category==='unexpected_http_error'),'Unexpected HTTP failure');
      result.status='captured';
    } catch(error) {result.error=review.safeText(error.message);}
    finally {if(context)await context.close();review.report.results.push(result);review.save();}
    review.checkCancelled();
  }
  assert.equal(review.report.results.filter(result=>result.status!=='captured').length,0,'Pod review failed');
});
