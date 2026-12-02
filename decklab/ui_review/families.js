'use strict';
// Remaining real page renderers, with explicitly synthetic GET-only state adapters.
const path = require('node:path');
const assert = require('node:assert/strict');
const { run } = require('./common.js');

const PAGES = [
  {name:'collection', route:'/#/collection', endpoint:'/api/collection', ready:'.collection-page'},
  {name:'collection-rows', route:'/#/collection?view=rows', endpoint:'/api/collection/rows', ready:'.collection-page'},
  {name:'shopping', route:'/#/shopping', endpoint:'/api/shopping', ready:'.shop-page'},
  {name:'tokens', route:'/#/tokens', endpoint:'/api/tokens', ready:'.tok-page'},
  {name:'accessories', route:'/#/accessories', endpoint:'/api/accessories', ready:'.acc-page'},
  {name:'activity', route:'/#/activity', endpoint:'/api/activity', ready:'.activity-layout'},
  {name:'visibility', route:'/#/visibility', endpoint:'/api/visibility', ready:'[data-visibility-thing="collection"]'},
  {name:'settings', route:'/#/settings', endpoint:'/api/settings/maintenance', ready:'.settings-group:not([hidden]) .settings-part'},
  {name:'wishlist', route:'/#/wishlist', endpoint:'/api/profiles/matt/wishlist', ready:'.wishlist-page'},
];

function empty(data, name) {
  for (const key of Object.keys(data)) if (Array.isArray(data[key])) data[key] = [];
  if (name === 'collection') { data.total=0; data.shown=0; }
  if (name === 'tokens') {data.cards=0;data.sorted=true;}
  if (name === 'shopping') for(const key of ['missing','combined']) if(data[key]&&typeof data[key]==='object') {
    for(const sub of Object.keys(data[key])) if(Array.isArray(data[key][sub])) data[key][sub]=[];
  }
  return data;
}

async function measure(page) {
  return page.evaluate(() => {
    const visible = n => {const b=n.getBoundingClientRect(); return b.width>0 && b.height>0 && getComputedStyle(n).visibility!=='hidden';};
    const sample = selector => [...document.querySelectorAll(selector)].filter(visible).slice(0,6).map(n=>{
      const b=n.getBoundingClientRect(),s=getComputedStyle(n);
      return {text:n.textContent.trim().slice(0,160),x:b.x,y:b.y,width:b.width,height:b.height,
        fontFamily:s.fontFamily,fontSize:s.fontSize,fontWeight:s.fontWeight,fontStyle:s.fontStyle,
        lineHeight:s.lineHeight,textTransform:s.textTransform,letterSpacing:s.letterSpacing,
        color:s.color,background:s.backgroundColor,padding:s.padding,gap:s.gap,opacity:s.opacity};
    });
    return {width:innerWidth,height:innerHeight,scrollY,clientWidth:document.documentElement.clientWidth,
      scrollWidth:document.documentElement.scrollWidth,rootFont:getComputedStyle(document.documentElement).fontSize,
      title:document.querySelector('#main h1')?.textContent,
      samples:Object.fromEntries(['#main h1','#main h2','#main h3','#main .sub','#main table.data th',
        '#main table.data td','#main .group-row','#main .card-name','#main .btn-primary',
        '#main .btn','#main .box-crit','#main .empty','#main [role=status]',
        '.shop-jumps','.activity-change','.col-find-name','.col-detail-code','.col-results',
        '.col-storage-box','.col-storage-details > summary','.field-hint','.field > span:not(.field-hint)'].map(s=>[s,sample(s)])),
      text:document.querySelector('#main')?.innerText.slice(0,6000),
      overflow:[...document.querySelectorAll('#main *')].filter(visible).filter(n=>{
        const b=n.getBoundingClientRect();return b.right>innerWidth+1 || b.left < -1;
      }).slice(0,15).map(n=>({tag:n.tagName,class:n.className,text:n.textContent.trim().slice(0,80)}))};
  });
}

async function settingsLayout(page) {
  return page.evaluate(() => {
    const shown = node => node.checkVisibility({visibilityProperty:true}) && node.getClientRects().length>0;
    const panels=[...document.querySelectorAll('.settings-part')];
    const rows=panels.flatMap(panel=>[panel,...panel.querySelectorAll('input,select,textarea,button,fieldset,summary,a[href]')]
      .filter(shown).map(node=>{
        const b=node.getBoundingClientRect(),p=panel.getBoundingClientRect();
        return {tag:node.tagName,id:node.id,panel:panel.id,left:b.left,right:b.right,width:b.width,
          panelLeft:p.left,panelRight:p.right,disabled:node.disabled===true};
      }));
    const controls=panels.flatMap(panel=>[...panel.querySelectorAll('input,select,textarea,button,summary,a[href]')])
      .filter(node=>shown(node)&&!node.disabled);
    let horizontalScroll=false;
    const focusFailures=[];
    for(const control of controls) {
      control.focus();
      horizontalScroll ||= Math.abs(scrollX)>1;
      if(document.activeElement!==control) focusFailures.push(control.id || control.outerHTML.slice(0, 120));
    }
    document.activeElement?.blur();
    scrollTo(innerWidth, innerHeight);
    const attemptedScroll={x:scrollX,y:scrollY};
    scrollTo(0,0);
    return {width:innerWidth,clientWidth:document.documentElement.clientWidth,scrollWidth:document.documentElement.scrollWidth,
      needsVerticalScroll:document.documentElement.scrollHeight>innerHeight,
      rows,controls:controls.length,horizontalScroll,focusFailures,attemptedScroll};
  });
}

async function settingsSections(page, width) {
  const sections = [
    ['deck-settings', ['#sim-workers', '#night-target']], ['buying', ['#pricing-minimum-condition']],
    ['people', ['#settings-member-id']], ['service', ['#settings-maintenance-refresh']],
  ];
  const layouts = {};
  const nav = page.getByRole('navigation', {name:'Administration sections'});
  const select = part => nav.locator(`button[aria-controls="settings-${part}"]`);
  assert.equal(await select('deck-settings').getAttribute('aria-expanded'), 'true');
  const name = page.locator('#night-name'), original = await name.inputValue();
  await name.fill('Synthetic unsaved entry');
  for (const [part, fields] of sections) {
    await select(part).click();
    assert.equal(await page.locator('.settings-group:visible').count(), 1);
    assert.equal(await select(part).getAttribute('aria-expanded'), 'true');
    assert.equal(await page.evaluate(() => document.activeElement.id), `settings-${part}`);
    assert.equal(new URL(page.url()).hash, `#/settings?part=${part}`);
    for (const field of fields) await page.locator(field).first().waitFor();
    const layout = await settingsLayout(page);
    assert.equal(layout.width,width,'Settings expanded the layout viewport');
    assert(layout.scrollWidth<=layout.clientWidth+1,'Settings makes the document scroll horizontally');
    assert.equal(layout.attemptedScroll.x,0,'Settings allows a sideways scroll');
    if (layout.needsVerticalScroll) assert(layout.attemptedScroll.y>0,'Settings can no longer scroll vertically');
    assert(layout.rows.every(row=>row.left>=-1&&row.right<=layout.clientWidth+1),'Settings content extends beyond the viewport');
    assert(layout.rows.every(row=>row.left>=row.panelLeft-1&&row.right<=row.panelRight+1),'Settings controls extend beyond their panel');
    assert(layout.controls>0,`No focusable controls in Settings ${part}`);
    assert(!layout.horizontalScroll,`Focusing a control in Settings ${part} scrolls horizontally`);
    assert.deepEqual(layout.focusFailures, [], `Settings ${part} controls that did not receive focus`);
    layouts[part] = layout;
  }
  await select('deck-settings').click();
  assert.equal(await name.inputValue(), 'Synthetic unsaved entry');
  await name.fill(original);
  await page.evaluate(() => scrollTo(0,0));
  return layouts;
}

run('families', async review => {
  review.report.results=[];
  review.report.scope='Synthetic remaining page families; GET adapters for empty, unavailable and pending reads. No final writes.';
  const specs=[];
  for(const theme of ['light','dark']) for(const p of PAGES) {
    const widths=p.name==='settings' ? (review.options.smoke ? [320,393,1440] : [320,375,393,430,820,1440])
      : (review.options.smoke ? [393,1440] : [393,820,1440]);
    for(const width of widths)
      specs.push({...p,theme,width,height:width<600?700:900,state:'populated',coarse:width<1000});
    if(p.name==='settings') for(const width of [320,393])
      specs.push({...p,theme,width,height:700,state:'populated',coarse:true,root200:true});
    if(!review.options.smoke&&p.name!=='visibility') for(const state of ['empty','failed','busy']) {
      if(p.name==='settings' && state==='empty') continue;
      specs.push({...p,theme,width:393,height:700,coarse:true,state});
    }
  }
  review.report.expected_captures=specs.length;
  for(const spec of specs) {
    const result={spec,status:'failed',page_errors:[],http_errors:[]};let context,release;
    try {
      review.select();context=await review.context(spec);const page=await context.newPage();
      review.observe(page,result.page_errors,result.http_errors);
      if(spec.name==='settings') {
        await page.route('**/api/settings/members',async route=>{
          if(new URL(route.request().url()).origin!==review.origin||route.request().method()!=='GET') return route.fallback();
          const response=await route.fetch({maxRedirects:0});
          assert(response.ok(),'Settings member adapter requires an ordinary successful read');
          const data=await response.json();
          data.members[0].emails.unshift(`${'a'.repeat(64)}@example.com`);
          return route.fulfill({response,json:data});
        });
        await page.route('**/api/pricing-setting',async route=>{
          if(new URL(route.request().url()).origin!==review.origin||route.request().method()!=='GET') return route.fallback();
          const response=await route.fetch({maxRedirects:0});
          assert(response.ok(),'Settings price adapter requires an ordinary successful read');
          const data=await response.json();
          data.listing_preferences={saved:{minimum_condition:'MP',english_only:true},effective:{minimum_condition:'MP',english_only:true},
            conditions:[{code:'NM',label:'Near Mint'},{code:'LP',label:'Lightly Played'},{code:'MP',label:'Moderately Played'},
              {code:'HP',label:'Heavily Played'},{code:'DMG',label:'Damaged'}]};
          return route.fulfill({response,json:data});
        });
      }
      if(spec.name==='tokens'&&spec.state==='populated') {
        await page.route('**/api/tokens',async route=>{
          const response=await route.fetch({maxRedirects:0});
          assert(response.ok());
          const data=await response.json();
          data.missing=[{name:'Synthetic Treasure',decks:[]}];
          return route.fulfill({response,json:data});
        });
      }
      if(spec.name==='visibility') {
        await page.route('**/api/visibility/preview?*',route=>route.fulfill({json:{available:true,
          counts:{collection_cards:2,collection_rows:1,token_cards:1,token_rows:1}}}));
      }
      if(spec.state!=='populated') {
        let reachedResolve;const reached=new Promise(resolve=>{reachedResolve=resolve;});
        const gate=new Promise(resolve=>{release=resolve;});
        let requests=0;
        await page.route('**/api/**',async route=>{
          const request=route.request(),url=new URL(request.url());
          if(url.origin!==review.origin || request.method()!=='GET' || url.pathname!==spec.endpoint) return route.fallback();
          if(spec.state==='busy'&&spec.name==='collection'&&++requests===1) return route.fallback();
          reachedResolve();
          if(spec.state==='busy') {await gate;return route.continue();}
          if(spec.state==='failed') return route.fulfill({status:503,json:{error:'Synthetic review: this page is temporarily unavailable.',reason:'database'}});
          const response=await route.fetch({maxRedirects:0});
          assert(response.ok(),'Empty-state adapter requires an ordinary successful read');
          return route.fulfill({response,json:empty(await response.json(),spec.name)});
        });
        result.reached=reached;
      }
      const route = spec.name==='settings' && spec.state!=='populated' ? '/#/settings?part=maintenance' : spec.route;
      await page.goto(review.pageUrl(route,spec.theme),{waitUntil:'domcontentloaded'});
      if(spec.root200) await page.evaluate(()=>{document.documentElement.style.fontSize='200%';});
      if(spec.state==='busy'&&spec.name==='collection') {
        await page.waitForSelector(spec.ready);
        await page.locator('.col-filter-q input').fill('Opt');
      }
      if(result.reached) {await Promise.race([result.reached,new Promise((_,reject)=>setTimeout(()=>reject(new Error('State endpoint was not requested')),12000))]);delete result.reached;}
      if(spec.state==='failed') await page.locator('#main .box-crit:visible,#main .load-failed:visible,#main [role=alert]:visible')
        .first().waitFor({state:'visible',timeout:15000});
      else if(spec.state!=='busy') await page.waitForSelector(spec.ready,{timeout:15000});
      if(spec.name==='settings'&&spec.state==='populated') await page.locator('#night-target').waitFor();
      await page.evaluate(()=>document.fonts.ready);await page.waitForTimeout(250);
      if(spec.name==='settings'&&['failed','busy'].includes(spec.state)) {
        await page.locator('#settings-maintenance').evaluate(node=>{
          scrollTo(0,Math.max(0,scrollY+node.getBoundingClientRect().top-80));
        });
      }
      result.metrics=await measure(page);
      if(spec.name==='settings'&&spec.state==='populated') {
        const hints=result.metrics.samples['.field-hint'],labels=result.metrics.samples['.field > span:not(.field-hint)'];
        assert(hints.length&&hints.every(row=>row.fontWeight==='400'),'Settings helper copy inherited label emphasis');
        assert(labels.length&&labels.every(row=>row.fontWeight==='600'),'Settings labels lost their hierarchy');
        result.settingsLayouts=await settingsSections(page,spec.width);
      }
      result.png=`${spec.name}-${spec.state}-${spec.width}-${spec.theme}${spec.root200?'-root200':''}.png`;
      await page.screenshot({path:path.join(review.out,result.png),fullPage:false,animations:'disabled'});
      if(spec.state==='populated'&&spec.name==='collection-rows') {
        const storage=page.locator('.col-storage-details');
        assert.equal(await storage.evaluate(node=>node.open),false);
        await storage.getByText('Storage capacity',{exact:true}).click();
        assert.match(await storage.locator('.col-storage-box').innerText(),/2 of 2,400 places/);
        result.capacityPng=`${spec.name}-${spec.width}-${spec.theme}-storage.png`;
        await page.screenshot({path:path.join(review.out,result.capacityPng),fullPage:false,animations:'disabled'});
        await storage.locator(':scope > summary').click();
        assert.equal(await storage.evaluate(node=>node.open),false);
        result.capacityDisclosure=true;
      }
      if(spec.name==='tokens'&&spec.state==='populated') {
        const needed=page.getByText('Tokens still needed (1)',{exact:true});
        const treasure=page.getByRole('button',{name:'Synthetic Treasure',exact:false});
        assert(await treasure.isHidden());
        await needed.click();await treasure.waitFor();
        await needed.click();assert(await treasure.isHidden());
        const tokens=page.locator('.tok-page');
        await tokens.getByRole('button',{name:'More',exact:true}).click();
        await tokens.getByRole('menuitem',{name:'Dice and counters',exact:true}).click();
        await tokens.getByRole('heading',{name:'Dice and counters',exact:true}).waitFor();
        assert.equal(await page.evaluate(()=>document.activeElement.textContent),'Dice and counters');
        await page.locator('#tok-search').fill('Dog');
        await page.reload({waitUntil:'domcontentloaded'});
        await page.waitForSelector('#tok-search');
        assert.equal(await page.locator('#tok-search').inputValue(),'Dog','Token search preference was lost on reload');
        result.persistence={tokenSearchReload:true};
      }
      if(spec.name==='visibility') {
        const group=page.getByRole('group',{name:'Collection and tokens',exact:true});
        const makePublic=group.getByRole('button',{name:'Public',exact:true});
        assert.equal(await group.getByRole('button',{name:'Private',exact:true}).getAttribute('aria-pressed'),'true');
        await makePublic.click();
        const preview=page.getByRole('dialog',{name:'Make collection and tokens Public?'});
        await preview.getByText('1 collection row (2 cards) and 1 token card row (1 token card).',{exact:true}).waitFor();
        await preview.getByRole('button',{name:'Keep private',exact:true}).click();
        assert.equal(await makePublic.getAttribute('aria-pressed'),'false');
        await page.waitForFunction(()=>document.activeElement?.matches('[data-visibility-thing="collection"] [data-public="true"]'));
      }
      if(spec.state==='failed') for(const e of result.http_errors) if(e.status===503 && new URL(e.url,review.origin).pathname===spec.endpoint) e.category='expected_failure_state';
      assert.equal(result.page_errors.length,0,'Uncaught page error');
      assert(!result.http_errors.some(e=>e.category==='unexpected_http_error'),'Unexpected HTTP failure');
      // Overflow is retained as a diagnosis, never hidden by a harness CSS override.
      result.status='captured';
    } catch(error) {delete result.reached;result.error=review.safeText(error.message);}
    finally {if(release)release();if(context)await context.close();review.report.results.push(result);review.save();}
    review.checkCancelled();
  }
  assert.equal(review.report.results.filter(r=>r.status!=='captured').length,0,'Page-family capture failed');
});
