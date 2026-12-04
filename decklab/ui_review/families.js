'use strict';
// Real page renderers, disposable read adapters and a scoped sharing change.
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

function tokenRead(review, page, space) {
  return page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.origin === review.origin && url.pathname === '/api/tokens' && response.request().method() === 'GET' &&
      (url.searchParams.get('space') || 'home') === space;
  },{timeout:12000});
}

async function openTokensFromCollection(review, page, theme, space = 'home') {
  await page.goto(review.pageUrl('/#/collection',theme),{waitUntil:'domcontentloaded'});
  await page.getByRole('button',{name:'Collection tools',exact:true}).click();
  const [response] = await Promise.all([tokenRead(review,page,space),page.getByRole('menuitem',{name:'Tokens',exact:true}).click()]);
  assert(response.ok(),'Token inventory should load from Collection tools');
  await page.waitForSelector('.tok-page');
  return response.json();
}

async function tokenWalkthrough(review, page, data, result) {
  assert.equal(data.space,'home');
  assert.equal(data.cards,data.rows.reduce((sum,row)=>sum+row.quantity,0));
  const stored=data.rows.find(row=>row.front==='Dog'&&row.back==='Beast');
  assert(stored,'The fixture must have a physical double-sided token');
  assert.equal(stored.quantity,1);
  const search=page.getByRole('searchbox',{name:'Search by face name'});
  const tiles=page.locator('.tok-grid .card-tile-open');
  const pair=page.locator('.tok-grid').getByRole('button',{name:'Edit Dog / Beast',exact:true});
  for(const face of [stored.front,stored.back]) {
    await search.fill(face);
    await pair.waitFor();
    assert.equal(await tiles.count(),1,`Searching ${face} should show one card kind`);
    assert.equal(await pair.evaluate(node=>node.closest('[data-key]').getAttribute('data-key')),stored.key);
    assert.match(await page.locator('.tok-count').innerText(),/\(1 physical card\)/);
  }
  await pair.click();
  const edit=page.getByRole('dialog',{name:'Dog / Beast',exact:true});
  await edit.waitFor();
  assert.equal(await edit.getByLabel('Front: token name',{exact:true}).inputValue(),stored.front);
  assert.equal(await edit.getByLabel('Back: token name',{exact:true}).inputValue(),stored.back);
  assert.equal(await edit.getByLabel('Quantity',{exact:true}).inputValue(),String(stored.quantity));
  await edit.getByRole('button',{name:'Close',exact:true}).click();
  await edit.waitFor({state:'hidden'});

  const needed=page.getByText('Tokens still needed (1)',{exact:true});
  const treasure=page.locator('.tok-missing').getByRole('button',{name:'Synthetic Treasure',exact:false});
  const playingCardReads=[];
  const watch=request=>{
    const url=new URL(request.url());
    if(url.origin===review.origin&&url.pathname.startsWith('/api/cards/')) playingCardReads.push(url.pathname);
  };
  assert(await treasure.isHidden());
  page.on('request',watch);
  try {
    await needed.click();await treasure.click();
    const viewer=page.getByRole('dialog',{name:'Synthetic Treasure',exact:true});
    await viewer.waitFor();
    await viewer.getByRole('button',{name:'Close',exact:true}).click();
    await viewer.waitFor({state:'hidden'});
  } finally {page.off('request',watch);}
  assert.deepEqual(playingCardReads,[],'A physical token opened playing-card references');
  assert(await treasure.evaluate(node=>node===document.activeElement),'Missing-token viewer should return focus to its card');
  await needed.click();assert(await treasure.isHidden());

  const tokens=page.locator('.tok-page');
  await tokens.getByRole('button',{name:'More',exact:true}).click();
  await tokens.getByRole('menuitem',{name:'Dice and counters',exact:true}).click();
  await tokens.getByRole('heading',{name:'Dice and counters',exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>document.activeElement.textContent),'Dice and counters');

  const [response]=await Promise.all([tokenRead(review,page,'home'),page.reload({waitUntil:'domcontentloaded'})]);
  assert(response.ok());
  const reloaded=await response.json();
  assert.equal(reloaded.sha256,data.sha256,'Read-only token walkthrough changed the inventory');
  await search.waitFor();
  assert.equal(await search.inputValue(),stored.back,'Token search preference was lost on reload');
  await pair.waitFor();
  result.tokenWalkthrough={name:'Dog / Beast',faces:[stored.front,stored.back],quantity:stored.quantity,
    missingCard:'Synthetic Treasure',savedSearch:stored.back,inventoryUnchanged:true};
}

async function memberTokensStaySeparate(review, context, page, result) {
  await page.close();
  review.select('user2');
  const member=await context.newPage();
  review.observe(member,result.page_errors,result.http_errors);
  const requested=[];
  member.on('request',request=>{
    const url=new URL(request.url());
    if(url.origin===review.origin&&url.pathname==='/api/tokens'&&request.method()==='GET')
      requested.push(url.searchParams.get('space')||'home');
  });
  const data=await openTokensFromCollection(review,member,result.spec.theme,'user2');
  assert.equal(data.space,'user2');
  assert.deepEqual(data.rows,[]);
  const [response]=await Promise.all([tokenRead(review,member,'user2'),
    member.goto(review.pageUrl('/#/tokens?space=home',result.spec.theme),{waitUntil:'domcontentloaded'})]);
  assert(response.ok());
  assert.equal((await response.json()).space,'user2');
  await member.getByText('No token cards recorded yet.',{exact:true}).waitFor();
  assert.equal(await member.getByText('Dog / Beast',{exact:false}).count(),0);
  assert(requested.length>=2&&requested.every(space=>space==='user2'),'A home bookmark requested the private home tokens');
  result.memberTokenIsolation=true;
}

function qualifyFailedReads(result, injected, consoleErrors, strictConsole) {
  const nativeError='Console error: Failed to load resource: the server responded with a status of 503 (Service Unavailable)';
  const diagnosed=[];
  assert(injected.size,'The failure state must exercise a disposable fixture response');
  for(const [url,count] of injected) {
    const responses=result.http_errors.filter(error=>error.url===url&&error.status===503);
    assert.equal(responses.length,count,`Failed fixture responses for ${url}`);
    for(const response of responses) response.category='expected_failure_state';
    if(!strictConsole) continue;
    const diagnostics=consoleErrors.filter(entry=>entry.url===url&&entry.text===nativeError);
    assert.equal(diagnostics.length,count,`Native 503 diagnostics for ${url}`);
    diagnosed.push(...diagnostics);
  }
  if(!diagnosed.length) return;
  result.expected_console_errors=diagnosed.map(({url,text})=>({url,status:503,text}));
  for(const entry of diagnosed.sort((a,b)=>b.index-a.index)) {
    assert.equal(result.page_errors[entry.index],entry.text);
    result.page_errors.splice(entry.index,1);
  }
}

async function sharingWalkthrough(review) {
  const spec = {name:'visibility', state:'share-and-revoke', width:393, height:852, coarse:true, theme:'light'};
  const result = {spec, status:'failed', page_errors:[], http_errors:[]};
  const withPage = async (profile, walk) => {
    review.select(profile);
    const context = await review.context(spec);
    try {
      const page = await context.newPage();
      page.setDefaultTimeout(10000);
      review.observe(page, result.page_errors, result.http_errors);
      return await walk(page);
    } finally {
      await context.close();
    }
  };
  const responseFor = (page, method, pathname) => page.waitForResponse(response =>
    response.request().method() === method && new URL(response.url()).pathname === pathname);
  const switches = page => page.getByRole('group', {name:'Collection and tokens', exact:true});
  const openSharing = async page => {
    await page.goto(review.pageUrl('/#/library'), {waitUntil:'domcontentloaded'});
    await page.locator('#avatar-button').click();
    const read = responseFor(page, 'GET', '/api/visibility');
    await page.locator('#menu-visibility').click();
    const response = await read;
    assert(response.ok());
    return response.json();
  };
  const checkMember = (space, canEdit) => withPage('user2', async page => {
    const read = responseFor(page, 'GET', '/api/collection');
    await page.goto(review.pageUrl('/#/collection?space=home'), {waitUntil:'domcontentloaded'});
    const response = await read;
    assert(response.ok());
    const data = await response.json();
    assert.equal(data.space, space);
    await page.locator('.collection-page').waitFor();
    assert.equal(await page.getByRole('button', {name:'Add a card', exact:true}).count(), Number(canEdit));
  });
  try {
    await checkMember('user2', true);
    await withPage('matt', async page => {
      const before = await openSharing(page);
      const row = switches(page);
      assert.equal(await row.getByRole('button', {name:'Private', exact:true}).getAttribute('aria-pressed'), 'true');
      const endpoint = review.origin + '/api/visibility';
      let writes = 0, committed;
      page.on('request', request => { if (request.url() === endpoint && request.method() === 'PUT') writes++; });
      // Complete the actual isolated settings write, then deliver an incomplete reply to the page.
      await page.route(endpoint, async route => {
        if (route.request().method() !== 'PUT') return route.fallback();
        assert.deepEqual(route.request().postDataJSON(), {profile:'matt', owner:'home', thing:'collection', public:true});
        const response = await route.fetch({maxRedirects:0, maxRetries:0});
        assert(response.ok());
        committed = await response.json();
        await route.fulfill({response, json:{switches:[]}});
      });
      const previewRead = responseFor(page, 'GET', '/api/visibility/preview');
      await row.getByRole('button', {name:'Public', exact:true}).press('Enter');
      const preview = page.getByRole('dialog', {name:'Make collection and tokens Public?', exact:true});
      await preview.getByText(/Public gives read-only access/).waitFor();
      const previewResponse = await previewRead;
      assert(previewResponse.ok());
      assert.equal((await previewResponse.json()).available, true);
      await preview.getByRole('button', {name:'Make public', exact:true}).press('Enter');
      await page.getByRole('button', {name:'Check saved sharing', exact:true}).press('Enter');
      const selected = switches(page).getByRole('button', {name:'Public', exact:true, pressed:true});
      await selected.waitFor();
      await page.getByText('Current setting: Public.', {exact:true}).waitFor();
      assert(await selected.evaluate(node => node === document.activeElement));
      assert.equal(writes, 1);
      assert.equal(committed.switches.find(item => item.thing === 'collection').public, true);
      const other = data => data.switches.filter(item => item.thing !== 'collection');
      assert.deepEqual(other(committed), other(before));
    });
    await checkMember('home', false);
    await withPage('matt', async page => {
      await openSharing(page);
      const reversed = responseFor(page, 'PUT', '/api/visibility');
      await switches(page).getByRole('button', {name:'Private', exact:true}).press('Enter');
      const response = await reversed;
      assert(response.ok());
      assert.equal((await response.json()).switches.find(item => item.thing === 'collection').public, false);
      await switches(page).getByRole('button', {name:'Private', exact:true, pressed:true}).waitFor();
      result.png = 'sharing-revoked.png';
      await page.screenshot({path:path.join(review.out, result.png), animations:'disabled'});
    });
    await checkMember('user2', true);
    assert.deepEqual(result.page_errors, []);
    assert.deepEqual(result.http_errors, []);
    result.memberReadAfterPublishAndRevoke = true;
    result.status = 'captured';
  } catch (error) {
    result.error = review.safeText(error.message);
  } finally {
    review.report.results.push(result);
    review.save();
  }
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
  review.report.expected_captures=specs.length+1;
  for(const spec of specs) {
    const result={spec,status:'failed',page_errors:[],http_errors:[]};let context,release;
    const injectedFailures=new Map(), consoleErrors=[];
    try {
      review.select();context=await review.context(spec);const page=await context.newPage();
      review.observe(page,result.page_errors,result.http_errors,spec.state==='failed'?{consoleErrors}:undefined);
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
        await page.route(`${review.origin}/api/tokens`,async route=>{
          if(route.request().method()!=='GET') return route.fallback();
          const response=await route.fetch({maxRedirects:0});
          assert(response.ok());
          const data=await response.json();
          data.missing=[{name:'Synthetic Treasure',decks:[]}];
          return route.fulfill({response,json:data});
        });
      }
      if(spec.name==='visibility') {
        await page.route('**/api/visibility/preview?*',route=>route.fulfill({json:{profile:'matt',owner:'home',thing:'collection',available:true,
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
          if(spec.state==='failed') {
            const resource=review.safeUrl(url.href);
            injectedFailures.set(resource,(injectedFailures.get(resource)||0)+1);
            return route.fulfill({status:503,json:{error:'Synthetic review: this page is temporarily unavailable.',reason:'database'}});
          }
          const response=await route.fetch({maxRedirects:0});
          assert(response.ok(),'Empty-state adapter requires an ordinary successful read');
          return route.fulfill({response,json:empty(await response.json(),spec.name)});
        });
        result.reached=reached;
      }
      const route = spec.name==='settings' && spec.state!=='populated' ? '/#/settings?part=maintenance' : spec.route;
      const tokenData = spec.name==='tokens'&&spec.state==='populated'
        ? await openTokensFromCollection(review,page,spec.theme) : null;
      if(!tokenData) await page.goto(review.pageUrl(route,spec.theme),{waitUntil:'domcontentloaded'});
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
      if(tokenData) {
        await tokenWalkthrough(review,page,tokenData,result);
        if(spec.width===393&&spec.theme==='light') await memberTokensStaySeparate(review,context,page,result);
      }
      if(spec.name==='visibility') {
        assert.match(await page.locator('#main').innerText(), /^Who sees what\b/);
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
      if(spec.state==='failed') qualifyFailedReads(result,injectedFailures,consoleErrors,review.options.strictConsole);
      assert.equal(result.page_errors.length,0,'Uncaught page error');
      assert(!result.http_errors.some(e=>e.category==='unexpected_http_error'),'Unexpected HTTP failure');
      // Overflow is retained as a diagnosis, never hidden by a harness CSS override.
      result.status='captured';
    } catch(error) {delete result.reached;result.error=review.safeText(error.message);}
    finally {if(release)release();if(context)await context.close();review.report.results.push(result);review.save();}
    review.checkCancelled();
  }
  await sharingWalkthrough(review);
  assert.equal(review.report.results.filter(r=>r.status!=='captured').length,0,'Page-family capture failed');
});
