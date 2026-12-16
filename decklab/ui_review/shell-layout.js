'use strict';
// Responsive shell diagnostics using ordinary read-only UI on the disposable fixture.
const path = require('node:path');
const assert = require('node:assert/strict');
const { run } = require('./common.js');

async function measure(page, configuredWidth) {
  return page.evaluate(configuredWidth => {
    const box = node => {
      if (!node) return null;
      const b = node.getBoundingClientRect(), s = getComputedStyle(node);
      return { id:node.id, tag:node.tagName, className:node.className,
        x:b.x, y:b.y, width:b.width, height:b.height, right:b.right, bottom:b.bottom,
        display:s.display, visibility:s.visibility, opacity:s.opacity,
        fontSize:s.fontSize, fontWeight:s.fontWeight, lineHeight:s.lineHeight,
        flex:s.flex, minWidth:s.minWidth, padding:s.padding, gap:s.gap,
        outline:s.outline, outlineOffset:s.outlineOffset, boxShadow:s.boxShadow,
        text:node.textContent.trim().slice(0,150), label:node.getAttribute('aria-label') };
    };
    const visible = node => {
      const b = node.getBoundingClientRect(), s = getComputedStyle(node);
      return b.width > 1 && b.height > 1 && s.display !== 'none' && s.visibility !== 'hidden';
    };
    const children = [...document.querySelector('.topbar-inner').children]
      .filter(visible).map(box);
    const overlaps = [];
    for(let i=0;i<children.length;i++) for(let j=i+1;j<children.length;j++) {
      const a=children[i],b=children[j];
      if(Math.min(a.right,b.right)-Math.max(a.x,b.x) > 1
        && Math.min(a.bottom,b.bottom)-Math.max(a.y,b.y) > 1) overlaps.push([a.id || a.className,b.id || b.className]);
    }
    const rootStyle = getComputedStyle(document.documentElement);
    const bodyStyle = getComputedStyle(document.body);
    const header = document.querySelector('#topbar');
    return { configuredWidth, innerWidth, innerHeight, scrollX, scrollY,
      clientWidth:document.documentElement.clientWidth, scrollWidth:document.documentElement.scrollWidth,
      visualViewport:window.visualViewport ? { width:visualViewport.width,height:visualViewport.height,
        scale:visualViewport.scale,offsetLeft:visualViewport.offsetLeft,offsetTop:visualViewport.offsetTop } : null,
      documentOverflow:document.documentElement.scrollWidth > document.documentElement.clientWidth,
      layoutViewportExpanded:innerWidth > configuredWidth,
      rootFont:rootStyle.fontSize,
      coarse:matchMedia('(pointer:coarse)').matches,
      header:box(header), children, overlaps,
      background: { canvas:rootStyle.backgroundColor, header:getComputedStyle(header).backgroundColor,
        body:bodyStyle.backgroundColor, bodyImage:bodyStyle.backgroundImage },
      shellOutsideViewport:children.filter(b => b.x < -1 || b.right > configuredWidth + 1),
      controls:[...document.querySelectorAll('#topbar a,#topbar button,#topbar input')]
        .filter(visible).map(box),
      searchField:box(document.querySelector('#gs-bar-input')),
      searchForm:box(document.querySelector('#global-search .gs-form')),
      searchIcon:box(document.querySelector('.gs-open')),
      activity:box(document.querySelector('.shell-status > .run-activity')),
      title:box(document.querySelector('#topbar-title')),
      avatar:box(document.querySelector('#avatar-button')),
      active:box(document.activeElement),
    };
  },configuredWidth);
}

function matrix(routes, smoke) {
  const specs = [];
  for(const theme of ['light','dark']) {
    const widths = smoke ? [393,600,1000] : [320,393,599,600,624,625,699,700,820,999,1000,1199,1200,1440];
    const add = (name,width,height,route=routes.member_variant,profile='user2',extra={}) => specs.push({
      name:`${name}-${theme}`,width,height,coarse:width<1000,route,profile,theme,...extra });
    for(const width of widths) add(`back-${width}`,width,width===820?1106:746);
    for(const width of (smoke ? [600] : [320,600,820,1000,1440]))
      add(`back-root200-${width}`,width,746,routes.member_variant,'user2',{root200:true});
    if(theme==='light') add('collection-393',393,852,'#/collection','matt',{collection:true});
    if(theme==='dark') add('collection-root200-320',320,700,'#/collection','matt',{collection:true,root200:true});
    add('account-admin',1440,830,routes.populated_library,'matt');
    add('landscape-740',740,360);
    add('landscape-admin-root200',740,360,routes.populated_library,'matt',{root200:true});
    if(!smoke) {
      for(const width of [600,820]) add(`brand-${width}`,width,1106,routes.populated_library,'matt');
      add('receipt-600',600,746,routes.receipt,'matt');
      for(const width of [600,820]) for(const root200 of [false,true])
        add(`running-${width}${root200?'-root200':''}`,width,1106,routes.member_variant,'user2',{case:'running',root200});
    }
  }
  return specs;
}

async function keyboardChecks(page, result, review) {
  // No application functions are invoked: browser keyboard events exercise the public shortcuts.
  await page.locator('#avatar-button').focus();
  await page.keyboard.press('/');
  await page.waitForFunction(() => ['gs-bar-input','gs-sheet-input'].includes(document.activeElement?.id));
  const search = page.locator('#gs-bar-input:focus,#gs-sheet-input:focus');
  assert.equal(await search.count(),1,'Slash did not focus a visible search');
  result.search = { id:await search.getAttribute('id'), metrics:await measure(page,result.spec.width) };
  assert(await search.isVisible(),'Search focus is hidden');
  if(result.spec.width===600) {
    result.search.png = result.spec.name + '-search.png';
    await page.screenshot({path:path.join(review.out,result.search.png),fullPage:false,animations:'disabled'});
  }
  await page.keyboard.press('Escape');
  if(result.search.id==='gs-sheet-input') await page.waitForSelector('.gs-sheet',{state:'detached'});
  assert.equal(await page.locator('.gs-sheet[open]').count(),0,'Search sheet did not close');
  await page.locator('#avatar-button').focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.querySelector('#avatar-button')?.getAttribute('aria-expanded')==='true');
  result.avatarMenu = { metrics:await measure(page,result.spec.width),
    snapshot:await page.locator('#avatar-menu').ariaSnapshot() };
  const panel = page.locator('#avatar-menu');
  const controls = panel.locator('button:visible:enabled,a[href]:visible');
  const focused = control => control.evaluate(node => node === document.activeElement);
  const count = await controls.count();
  assert(await focused(controls.first()),'The first account control should take focus on opening');
  assert.equal(await panel.locator('#menu-settings').isVisible(),result.spec.profile === 'matt');
  for(let i=1;i<count;i++) {
    await page.keyboard.press('Tab');
    assert(await focused(controls.nth(i)),`Tab missed account control ${i+1}`);
  }
  await page.keyboard.press('Tab');
  assert(await panel.isHidden(),'Tab beyond the last account control should close the panel');
  assert(!await page.evaluate(() => document.activeElement === document.body),'Tab lost focus after the panel');
  await page.locator('#avatar-button').focus();
  await page.keyboard.press('Enter');
  await controls.last().focus();
  for(let i=count-2;i>=0;i--) {
    await page.keyboard.press('Shift+Tab');
    assert(await focused(controls.nth(i)),`Shift+Tab missed account control ${i+1}`);
  }
  await page.keyboard.press('Shift+Tab');
  assert(await panel.isHidden() && await focused(page.locator('#avatar-button')),'Shift+Tab should exit to the avatar');
  await page.keyboard.press('Enter');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => document.querySelector('#avatar-button')?.getAttribute('aria-expanded')==='false');
  result.avatarMenu.returnedFocus = await page.evaluate(() => document.activeElement?.id);
  assert.equal(result.avatarMenu.returnedFocus,'avatar-button');
  result.keyboard_checked = true;
}

// In short landscape the header scrolls away. Its menus must scroll their own choices into reach.
async function landscapeMenus(page, result) {
  await page.evaluate(() => window.scrollTo(0,0));
  const atPoint = node => {
    const {left,right,top,bottom} = node.getBoundingClientRect();
    return left >= 0 && right <= document.documentElement.clientWidth + 1 && top >= 0 && bottom <= innerHeight + 1
      && node.contains(document.elementFromPoint((left+right)/2,(top+bottom)/2));
  };
  const actions = page.locator('#main-nav .nav-item:visible,#global-search .gs-open:visible,#avatar-button');
  for(const action of await actions.all()) {
    assert(await action.evaluate(atPoint),'A header action is offscreen or covered');
  }
  const more = page.locator('#nav-more-menu');
  await page.locator('#main-nav button.nav-more').click();
  assert(await more.evaluate(atPoint),'More extends past the available screen');
  await page.keyboard.press('ArrowUp'); // wrap from the first destination to the last
  const lastLink = more.getByRole('menuitem').last();
  assert(await lastLink.evaluate(node => node === document.activeElement) && await lastLink.evaluate(atPoint),
    'The final More destination is out of reach');
  await page.keyboard.press('Escape');
  const account = page.locator('#avatar-menu');
  await page.locator('#avatar-button').click();
  assert(await account.evaluate(atPoint),'The account panel extends past the available screen');
  const choices = account.locator('button:visible:enabled,a[href]:visible');
  for(let i=1;i<await choices.count();i++) await page.keyboard.press('Tab');
  assert(await choices.last().evaluate(node => node === document.activeElement) && await choices.last().evaluate(atPoint),
    'The last account choice is out of reach');
  await page.keyboard.press('Escape');
  result.landscape_menus_checked = true;
}

async function collectionFindChecks(page, result) {
  const search = page.getByRole('searchbox', {name:'Search',exact:true});
  const cards = page.locator('.col-results');
  await page.getByRole('button', {name:'Free now',exact:true}).click();
  const freeCopy = cards.getByRole('button', {name:/^Llanowar Elves, \d+ free now/});
  await freeCopy.waitFor();
  await page.evaluate(() => {
    const original = window.fetch;
    const hold = new Promise(resolve => {
      window.releaseCollectionSearch = () => { window.fetch = original; resolve(); };
    });
    window.fetch = async (input, ...args) => {
      const url = new URL(input, location.href);
      const reply = await original(input, ...args);
      if (url.pathname === '/api/collection' && url.searchParams.get('availability') === 'free'
          && url.searchParams.get('q') === 'Elvish Mystic') await hold;
      return reply;
    };
  });
  const asked = page.waitForRequest(req => {
    const url = new URL(req.url());
    return url.pathname === '/api/collection' && url.searchParams.get('availability') === 'free'
      && url.searchParams.get('q') === 'Elvish Mystic';
  });
  try {
    await search.fill('Elvish Mystic');
    assert(await cards.isHidden(), 'The obsolete free card remained available during the debounce');
    await asked;
    assert(await cards.isHidden(), 'The obsolete free card remained available while loading');
    await page.getByRole('button', {name:'On the way',exact:true}).click();
    await cards.getByRole('button', {name:/^Elvish Mystic, \d+ on the way/}).waitFor();
  } finally {
    await page.evaluate(() => window.releaseCollectionSearch());
  }
  await search.fill('Llanowar Elves');
  await page.getByRole('button', {name:'Held',exact:true}).click();
  await cards.getByRole('button', {name:/^Llanowar Elves, \d+ held/}).click();
  const viewer = page.locator('dialog.viewer');
  await viewer.getByRole('link', {name:/Woodland council/i}).waitFor();
  await viewer.getByRole('button', {name:'Close',exact:true}).click();
  result.collection_find_checked = true;
}

async function navigationChecks(page, result) {
  const mobile = await page.locator('#tabbar').isVisible();
  const nav = page.locator(mobile ? '#tabbar' : '#main-nav');
  const primary = await nav.locator(mobile ? ':scope > a' : 'a.nav-item')
    .evaluateAll(links => links.map(link => link.dataset.route));
  const isHome = result.spec.profile === 'matt';
  assert.deepEqual(primary, ['library','collection','audit','shopping']);
  await nav.getByRole('button',{name:/^More destinations/}).click();
  const more = page.locator(mobile ? '#more-sheet' : '#nav-more-menu');
  await more.waitFor();
  assert(await more.locator('a[data-route=help]').isVisible());
  for(const target of ['assembly','tokens','accessories','matchups','wishlist']) assert.equal(await more.locator(`a[data-route=${target}]`).count(),0);
  await more.locator('a[data-route=help]').click();
  await page.getByRole('heading',{name:'Help',level:1,exact:true}).waitFor();
  assert.equal(await more.isVisible(),false);
  await nav.getByRole('link',{name:'Collection',exact:true}).click();
  const phoneCollection = result.spec.width < 600;
  if(!phoneCollection) await page.getByRole('link',{name:'Pack decks',exact:true}).waitFor();
  if(result.spec.name==='account-admin-light') await collectionFindChecks(page,result);
  const tools = page.getByRole('button',{name:phoneCollection ? 'More collection actions' : 'Collection tools',exact:true});
  assert.equal(await tools.getAttribute('aria-expanded'),'false');
  assert.equal(await page.getByRole('menuitem',{name:'Tokens',exact:true}).count(),0);
  await page.getByRole('link',{name:'Storage map',exact:true}).waitFor();
  await tools.click();
  const collectionMenu = page.getByRole('menu');
  const order = ['Storage setup','Sleeves & boxes','Tokens'];
  if(phoneCollection) await collectionMenu.getByRole('menuitem',{name:'Pack decks',exact:true}).waitFor();
  for(const label of order) {
    await collectionMenu.getByRole('menuitem',{name:label,exact:true}).waitFor();
  }
  const labels = await collectionMenu.getByRole('menuitem').allTextContents();
  const start = phoneCollection ? labels.indexOf(order[0]) : 0;
  assert.deepEqual(labels.slice(start, start + order.length), order);
  await collectionMenu.getByRole('menuitem',{name:'Tokens',exact:true}).click();
  await page.locator('h1').filter({hasText:/tokens/i}).waitFor();
  assert.equal(await nav.getByRole('link',{name:'Collection',exact:true}).getAttribute('aria-current'),'page');
  if(isHome) {
    await page.locator('#avatar-button').click();
    await page.getByRole('link',{name:'Administration',exact:true}).click();
    await page.getByRole('heading',{name:'Administration',level:1,exact:true}).waitFor();
    await page.getByRole('tab',{name:'System',exact:true}).click();
    assert.equal(await page.evaluate(() => document.activeElement?.id),'settings-system');
  }
  result.navigation_checked = true;
}

async function collectionViewerUseChecks(page, result) {
  const viewer = page.locator('dialog.viewer[open]');
  const use = viewer.getByRole('region', {name:'Deck use and availability'});
  await use.filter({hasText:'Long Title at Night holds 4'}).waitFor();
  const geometry = await viewer.evaluate(dialog => {
    const picture = dialog.querySelector('.viewer-slide[data-at="0"] .viewer-img');
    const deckUse = dialog.querySelector('.viewer-use');
    const bounds = ({left, top, right, bottom, width, height}) => ({left, top, right, bottom, width, height});
    return {viewport:{width:innerWidth, height:innerHeight},
      image:bounds(picture.getBoundingClientRect()), use:bounds(deckUse.getBoundingClientRect()),
      clientHeight:deckUse.clientHeight, scrollHeight:deckUse.scrollHeight};
  });
  const {viewport, image, use: useBounds} = geometry;
  assert(image.width >= 110 && image.height >= 150, 'Long deck-use text squeezed the card image: ' + JSON.stringify(geometry));
  assert(useBounds.top >= 0 && useBounds.bottom <= viewport.height + 1 && useBounds.left >= 0
    && useBounds.right <= viewport.width + 1 && useBounds.height <= viewport.height / 4 + 1,
  'The deck-use panel extends beyond its available space: ' + JSON.stringify(geometry));
  assert(geometry.scrollHeight > geometry.clientHeight, 'The long deck-use fixture should overflow its panel');
  result.collection_viewer_use = geometry;
  const position = await viewer.locator('.viewer-count').textContent();
  await use.press('PageDown');
  await page.waitForFunction(() => {
    const node = document.activeElement;
    return node?.matches('.viewer-use') && node.scrollTop > 0;
  });
  result.collection_viewer_use.scrollAfterPageDown = await use.evaluate(node => node.scrollTop);
  assert.equal(await viewer.locator('.viewer-count').textContent(), position, 'Page Down changed cards instead of scrolling deck use');
  await use.press('Home');
  await page.waitForFunction(() => document.activeElement?.matches('.viewer-use') && document.activeElement.scrollTop <= 1);
  result.collection_viewer_use.returnedScroll = await use.evaluate(node => node.scrollTop);
}

async function collectionNarrowChecks(page, result, review) {
  const sheet = page.locator('dialog.sheet[open]');
  const add = page.getByRole('button', {name:'Add a card',exact:true});
  await add.click();
  await sheet.getByRole('heading', {name:'Add a card',exact:true}).waitFor();
  const name = sheet.getByLabel('Card name', {exact:true});
  assert(await name.evaluate(node => node === document.activeElement));
  await name.fill('Llanowar Elves');
  await sheet.getByRole('button', {name:'Find its printings',exact:true}).click();
  const printing = sheet.locator('.col-strip-tile').first();
  await printing.press('Enter');
  assert.equal(await printing.getAttribute('aria-pressed'), 'true');
  assert(await printing.evaluate(node => node === document.activeElement), 'Choosing a printing lost keyboard focus');
  await sheet.locator('.col-finish').getByText('Non-foil',{exact:true}).waitFor();
  const details = sheet.locator('details.col-copy-details');
  await details.locator('summary').click();
  result.collection_form = result.spec.name + '-printing.png';
  await page.screenshot({path:path.join(review.out,result.collection_form),animations:'disabled'});
  assert(await details.evaluate(node => node.open), 'The collection metadata disclosure did not open');
  await sheet.locator('.col-field-language select').waitFor();
  const geometry = await sheet.locator('.sheet-body').evaluate(node => ({
    overflow: node.scrollWidth - node.clientWidth,
    viewport: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  }));
  assert(geometry.overflow <= 1 && geometry.viewport <= 1, 'The collection form clips horizontally: ' + JSON.stringify(geometry));
  await sheet.getByRole('button', {name:'Cancel',exact:true}).click();
  await sheet.waitFor({state:'hidden'});
  await page.getByRole('link', {name:'Card list',exact:true}).click();
  await page.getByRole('searchbox', {name:'Search the list',exact:true}).fill('SFT #1');
  const row = page.getByRole('button', {name:/^Show Llanowar Elves \(SFT 1/});
  if(result.spec.root200) {
    // A long, visible deck list for one card, within this disposable viewer check.
    await page.route(url => url.origin === review.origin && url.pathname === '/api/cards/decks'
      && url.searchParams.get('name') === 'Llanowar Elves', route => {
      if(route.request().method() !== 'GET') return route.fallback();
      const holds = ['Dawn','Noon','Dusk','Night'].map((time,index) => ({
        title:'Commander Elves with a Long Title at ' + time, copies:index + 1,
      }));
      return route.fulfill({json:{space:'home', holds, wants:[], owned:13, free:3, incoming:8, decks_complete:true}});
    });
  }
  await row.click();
  const edit = page.getByRole('dialog').getByRole('button', {name:'Edit copies',exact:true});
  await edit.waitFor();
  assert(await edit.evaluate(node => {
    const bounds = node.getBoundingClientRect();
    return bounds.top >= 0 && bounds.bottom <= innerHeight && bounds.left >= 0 && bounds.right <= innerWidth;
  }), 'Edit copies is clipped in the card viewer');
  if(result.spec.root200) await collectionViewerUseChecks(page,result);
  result.collection_viewer = result.spec.name + '-card-viewer.png';
  await page.screenshot({path:path.join(review.out,result.collection_viewer),animations:'disabled'});
  await edit.click();
  const copies = sheet.getByRole('spinbutton', {name:'Copies',exact:true});
  const {rows} = await review.readFixture(page.context(), '/api/collection/rows?space=home');
  const exact = rows.find(row => row.set === 'sft' && row.collector_number === '1' && row.finish === 'nonfoil');
  assert.equal(Number(await copies.inputValue()), Number(exact.quantity));
  assert(await copies.evaluate(node => node === document.activeElement));
  await sheet.getByRole('button', {name:'Close',exact:true}).click();
  await sheet.waitFor({state:'hidden'});
  result.collection_row_checked = true;
}

run('shell-layout', async review => {
  review.report.results = [];
  const specs = matrix(review.config.ready.routes,review.options.smoke);
  review.report.expected_captures = specs.length;
  review.report.scope = 'Responsive shell, keyboard search and avatar menu on invented read-only fixtures. Overflow and overlap remain diagnostics for paired baseline comparison. Root200 is CSS root-font stress, not browser zoom.';
  for(const spec of specs) {
    let context,page;
    const result = {spec,status:'failed',page_errors:[],http_errors:[]};
    try {
      review.select(spec.profile,spec.case);
      context = await review.context(spec); page = await context.newPage();
      if(spec.collection) page.setDefaultTimeout(7500);
      review.observe(page,result.page_errors,result.http_errors);
      await page.goto(review.pageUrl(spec.route,spec.theme),{waitUntil:'domcontentloaded'});
      await page.waitForSelector('#avatar-button');
      await page.waitForFunction(() => document.querySelector('#main h1')?.textContent.trim()
        && !document.querySelector('#topbar-actions')?.hidden);
      await page.evaluate(() => document.fonts.ready);
      if(spec.root200) await page.evaluate(() => {document.documentElement.style.fontSize='200%';});
      if(spec.case==='running') await page.waitForFunction(() => !document.querySelector('#shell-status')?.hidden);
      await page.waitForTimeout(350);
      await page.evaluate(() => window.scrollTo(0,0));
      result.metrics = await measure(page,spec.width);
      result.configuredViewport = page.viewportSize();
      assert.deepEqual(result.configuredViewport,{width:spec.width,height:spec.height},'Unexpected configured viewport');
      if(spec.width < 600 || (spec.coarse && spec.height <= 500 && spec.width > spec.height)) {
        const { canvas, header, body, bodyImage } = result.metrics.background;
        assert.equal(canvas,header,'The phone canvas should continue the header during elastic scrolling');
        assert.equal(body,'rgba(0, 0, 0, 0)','The body color should let WebKit use the canvas for elastic scrolling');
        assert.notEqual(bodyImage,'none','The body should paint the page color inside the document');
      }
      result.png = spec.name + '.png';
      await page.screenshot({path:path.join(review.out,result.png),fullPage:false,animations:'disabled'});
      await keyboardChecks(page,result,review);
      if(spec.name === 'back-600-light') await require('./search-results-check.js')(page);
      if(spec.name.startsWith('landscape-')) await landscapeMenus(page,result);
      if(spec.collection) await collectionNarrowChecks(page,result,review);
      await page.evaluate(() => window.scrollTo(0,300));
      await page.waitForTimeout(100);
      result.scrolled = await measure(page,spec.width);
      if(/^back-393-|^back-820-|^account-admin-/.test(spec.name)) await navigationChecks(page,result);
      assert.equal(result.page_errors.length,0,'Uncaught page error');
      assert(!result.http_errors.some(r => r.category==='unexpected_http_error'),'Unexpected fixture HTTP failure');
      result.status='captured';
    } catch(error) {result.error=review.safeText(error.message);}
    finally {if(context) await context.close();review.report.results.push(result);review.save();}
    review.checkCancelled();
  }
  assert.equal(review.report.results.filter(r => r.status!=='captured').length,0,'Shell layout captures failed');
});
