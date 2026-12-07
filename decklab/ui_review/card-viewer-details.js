'use strict';
// Card links and private printing facts over the isolated fixture's real read-only API routes.
const path=require('node:path');
const assert=require('node:assert/strict');
const {run}=require('./common.js');

async function checkExtraCase(review, spec, check) {
  const result = {spec, status: 'failed', page_errors: [], http_errors: []};
  review.select('matt');
  const context = await review.context(spec);
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(8500);
    review.observe(page, result.page_errors, result.http_errors);
    await check(review, page, result);
    assert.deepEqual(result.page_errors, []);
    assert(!result.http_errors.some(error => error.category === 'unexpected_http_error'));
    result.status = 'captured';
  } catch (error) {
    result.error = review.safeText(error.message);
  } finally {
    await context.close();
    review.report.results.push(result);
    review.save();
  }
}

async function lookupFromSearch(review, page, result) {
  let request;
  await page.route('**/api/cards/rulings?*', route => {
    request = new URL(route.request().url()).searchParams;
    return route.fulfill({json: {available: true,
      rulings: [{date: '2001-01-01', source: 'wotc', text: 'Synthetic ruling for this review.'}]}});
  });
  await page.goto(review.pageUrl('/#/library'), {waitUntil: 'domcontentloaded'});
  await page.waitForFunction(() => document.querySelector('#main h1')?.textContent.trim()
    && !document.querySelector('#topbar-actions')?.hidden);
  if (result.spec.coarse) await page.locator('.gs-open').click();
  else {
    await page.locator('#avatar-button').focus();
    await page.keyboard.press('/');
  }
  const field = page.locator(result.spec.coarse ? '#gs-sheet-input' : '#gs-bar-input');
  await field.waitFor();
  assert(await field.evaluate(node => node === document.activeElement));
  await field.fill('Llanowar Elves');
  const group = result.spec.coarse ? '#gs-sheet-results' : '#gs-bar-results';
  const match = page.locator(group).locator('.gs-collection .gs-card').filter({hasText: 'Llanowar Elves'});
  await match.press('Enter');
  const viewer = page.locator('dialog.viewer[open]');
  await viewer.waitFor();
  const rules = viewer.getByRole('button', {name: 'Rules', exact: true});
  if (await rules.isVisible()) await rules.click();
  await viewer.getByText('Rulings (1)', {exact: true}).click();
  await viewer.getByText('Synthetic ruling for this review.', {exact: true}).waitFor();
  await viewer.getByText('Card links', {exact: true}).click();
  const href = await viewer.getByRole('link', {name: 'Card link', exact: true}).getAttribute('href');
  const linked = new URL(href.replace(/^#\/card/, '/card'), review.origin).searchParams;
  assert.equal(request.get('name'), 'Llanowar Elves');
  assert(linked.get('set') && linked.get('number'));
  assert.equal(request.get('set'), linked.get('set'));
  assert.equal(request.get('number'), linked.get('number'));
  result.png = `search-to-rulings-${result.spec.width}.png`;
  await page.screenshot({path: path.join(review.out, result.png), animations: 'disabled'});
  await viewer.getByRole('button', {name:'Close', exact:true}).press('Enter');
  await match.waitFor();
  await page.waitForFunction(selector => document.activeElement?.matches(selector + ' .gs-card'), group);
  assert(await match.evaluate(node => node === document.activeElement));
  if (result.spec.coarse) {
    await page.keyboard.press('Escape');
    await page.locator('dialog.gs-sheet[open]').waitFor({state: 'hidden'});
    assert(await page.locator('.gs-open').evaluate(node => node === document.activeElement));
  }
}

async function exactPrintingFromShortlist(review, page, result) {
  const ownedFixturePage = review.origin + '/api/cards/printings?name=Llanowar%20Elves';
  let total;
  // Simulate the catalogue cap by showing only the fixture's first printing. Exact lookups still use the real route.
  await page.route(ownedFixturePage, async route => {
    assert.equal(route.request().method(), 'GET');
    const response = await route.fetch({maxRedirects: 0});
    assert(response.ok());
    const data = await response.json();
    total = data.total;
    const shortlist = data.printings.filter(row => row.set === 'sft');
    assert(shortlist.length && shortlist.length < total);
    await route.fulfill({response, json: {...data, printings: shortlist}});
  }, {times: 1});
  await page.goto(review.pageUrl('/#/collection'), {waitUntil: 'domcontentloaded'});
  await page.getByRole('button', {name: 'Add a card', exact: true}).click();
  const editor = page.getByRole('dialog', {name: 'Add a card', exact: true});
  await editor.getByLabel('Card name', {exact: true}).fill('Llanowar Elves');
  await editor.getByRole('button', {name: 'Find its printings', exact: true}).click();
  await editor.getByRole('button', {name: 'Bigger pictures…', exact: true}).click();
  const picker = page.getByRole('dialog', {name: 'Llanowar Elves: printing', exact: true});
  const search = picker.getByRole('searchbox', {name: 'Set and collector number', exact: true});
  await search.fill('Foundations');
  const finishes = picker.getByRole('group', {name: /^Finish of FDN 227/});
  await finishes.waitFor();
  assert(await search.evaluate(node => node === document.activeElement));
  assert.equal(await picker.getByRole('button', {name: /^SFT 1,/}).count(), 0);
  await search.fill('FDN #227');
  const found = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === '/api/cards/printings' && url.searchParams.get('set') === 'fdn'
      && url.searchParams.get('number') === '227';
  });
  await search.press('Enter');
  const response = await found;
  assert(response.ok());
  const exact = await response.json();
  assert.deepEqual(exact.printings.map(row => [row.set, row.number, row.finish]).sort(),
    [['fdn', '227', 'foil'], ['fdn', '227', 'nonfoil']]);
  await finishes.getByRole('button', {name: 'Foil', exact: true}).waitFor();
  result.png = 'find-outside-printing-shortlist.png';
  await page.screenshot({path: path.join(review.out, result.png), animations: 'disabled'});
  await finishes.getByRole('button', {name: 'Foil', exact: true}).press('Enter');
  await picker.waitFor({state: 'hidden'});
  const chosen = editor.getByRole('button', {name: /^FDN 227, Foundations/, pressed: true});
  await chosen.waitFor();
  assert(await chosen.evaluate(node => node === document.activeElement));
  assert.equal(await editor.locator('.col-finish [aria-pressed="true"]').innerText(), 'Foil');
  result.shortlistEligibleOptions = total;
}

run('card-viewer-details',async review=>{
  review.report.results=[];
  review.report.scope='Synthetic fixture card lookup/copy reads; actual card modal, native disclosure and outbound anchor properties. External navigation and all writes are excluded.';
  for(const mode of ['commander','casual','foreign','overpage'])for(const theme of ['light','dark'])
    for(const width of (review.options.smoke?[393]:[393,820,1440])){
      const spec={mode,theme,width,height:900,coarse:width<1000};
      const result={spec,status:'failed',page_errors:[],http_errors:[],console_errors:[],reads:[]};let context;
      try{
        review.select('matt');context=await review.context(spec);const page=await context.newPage();
        review.observe(page,result.page_errors,result.http_errors);
        page.on('console',message=>{if(message.type()==='error')result.console_errors.push(review.safeText(message.text()));});
        page.on('request',request=>{const url=new URL(request.url());if(url.pathname.startsWith('/api/'))result.reads.push(url.pathname);});
        await page.route('**/img/**',route=>route.fulfill({status:200,contentType:'image/svg+xml',
          body:'<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#2d603e"/><text x="30" y="80" fill="white" font-size="30">Synthetic card image</text></svg>'}));
        await page.route('**/api/cards/rulings?*',route=>route.fulfill({json:{available:true,
          rulings:[{date:'2001-01-01',source:'wotc',text:'Synthetic ruling for this review.'}]}}));
        const q=new URLSearchParams({name:'Llanowar Elves',set:'sft',number:'1'});
        if(mode==='commander')q.set('commander','1');if(mode==='foreign')q.set('space','user2');
        const address=`#/card?${q}`;
        if(mode==='overpage'){
          await page.goto(review.pageUrl('/#/help',theme),{waitUntil:'domcontentloaded'});
          await page.getByRole('heading',{name:'Help',exact:true}).waitFor();
          await page.evaluate(hash=>{location.hash=hash;},address);
        }else await page.goto(review.pageUrl('/'+address,theme),{waitUntil:'domcontentloaded'});
        const dialog=page.locator('dialog.viewer[open]');await dialog.waitFor({state:'visible'});
        const rules=dialog.getByRole('button',{name:'Rules',exact:true});if(await rules.isVisible())await rules.click();
        const rulings=dialog.getByText('Rulings (1)',{exact:true});await rulings.waitFor();
        const rule=dialog.getByText('Synthetic ruling for this review.',{exact:true});
        assert(await rule.isHidden());
        await rulings.click();await rule.waitFor();
        await rulings.click();
        assert(!result.reads.includes('/api/cards/copies'),'Copies read before disclosure');
        const copies=dialog.locator('.viewer-copies');
        const use = dialog.getByRole('region', {name:'Deck use and availability'});
        if(mode==='foreign') {
          assert.equal(await copies.count(),0);
          assert.equal(await use.count(),0);
          assert(!result.reads.includes('/api/cards/decks'), 'Hidden inventory triggered a deck-use read');
        }
        else{
          const list = use.getByRole('list', {name:'In decks'});
          await list.waitFor();
          const layout = await list.evaluate(node => ({
            first:node.parentNode.firstElementChild.textContent,
            rows:[...node.children].map(row => ({
              top:row.offsetTop, height:row.offsetHeight, quantity:row.lastElementChild.textContent.trim(),
            })),
            width:node.clientWidth, contentWidth:node.scrollWidth, align:getComputedStyle(node).textAlign,
          }));
          assert.match(layout.first, /free now/);
          assert(layout.rows.some(row => /^holds \d+$/.test(row.quantity)) && layout.rows.some(row => /^wants \d+$/.test(row.quantity)));
          assert(layout.rows.slice(1).every((row, i) => row.top >= layout.rows[i].top + layout.rows[i].height - 1));
          assert(['start','left'].includes(layout.align) && layout.contentWidth <= layout.width + 1);
          await copies.locator('summary').click();await copies.getByText('Location not recorded',{exact:true}).first().waitFor();
          assert((await copies.innerText()).includes('SFT 1'));assert(result.reads.includes('/api/cards/copies'));
        }
        const scryfall=dialog.getByRole('link',{name:'Open on Scryfall',exact:true});
        assert(await scryfall.isHidden());
        await dialog.getByText('Card links',{exact:true}).click();await scryfall.waitFor();
        assert.equal(await scryfall.getAttribute('href'),'https://scryfall.com/card/sft/1');
        assert.equal(await scryfall.getAttribute('target'),'_blank');assert.equal(await scryfall.getAttribute('rel'),'noopener noreferrer');
        assert.equal(await dialog.getByRole('link',{name:'Open on EDHREC',exact:true}).count(),mode==='commander'?1:0);
        assert((await dialog.getByRole('link',{name:'Card link',exact:true}).getAttribute('href')).includes('set=sft'));
        result.metrics=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>document.documentElement.clientWidth,
          copies:document.querySelector('.viewer-copies')?.innerText||null,underlay:document.querySelector('#main h1')?.innerText}));
        assert.equal(result.metrics.overflow,false);if(mode==='overpage')assert.equal(result.metrics.underlay,'Help');
        result.png=`${mode}-${width}-${theme}.png`;await page.screenshot({path:path.join(review.out,result.png),fullPage:false,animations:'disabled'});
        await dialog.getByRole('button',{name:'Close',exact:true}).click();await page.waitForFunction(()=>!document.querySelector('dialog.viewer[open]'));
        await page.waitForFunction(expected=>location.hash===expected,mode==='overpage'?'#/help':'#/library');
        assert.equal(result.page_errors.length,0);assert.equal(result.console_errors.length,0);
        assert(!result.http_errors.some(error=>error.category==='unexpected_http_error'));result.status='captured';
      }catch(error){result.error=review.safeText(error.message);}
      finally{if(context)await context.close();review.report.results.push(result);review.save();}review.checkCancelled();
    }
  for (const width of [393, 1440]) {
    await checkExtraCase(review, {mode: 'search', width, height: 900, coarse: width < 1000, theme: 'light'}, lookupFromSearch);
  }
  await checkExtraCase(review, {mode: 'printing', width: 393, height: 900, coarse: true, theme: 'light'}, exactPrintingFromShortlist);
  assert.equal(review.report.results.filter(result=>result.status!=='captured').length,0,'Card viewer detail capture failed');
});
