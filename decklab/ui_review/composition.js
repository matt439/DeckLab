'use strict';
// Matched populated deck/library captures with native interactions and no final writes.
const path = require('node:path');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { run } = require('./common.js');
const { adaptChecklist } = require('./checklist-adapter.js');

async function checkListShortages(review, page, context, spec) {
  const id = new URLSearchParams(spec.route.split('?')[1]).get('id');
  const base = await review.readFixture(context, '/api/deck?id=' + encodeURIComponent(id));
  const missing = {'Elvish Mystic':4, 'Llanowar Elves':1};
  const current = {...base, owned:{...base.owned,
    rows:base.owned.rows.map(row => ({...row, missing:missing[row.name] || 0})),
    totals:{...base.owned.totals, missing:5}}};
  await page.route('**/api/deck?*', route => route.fulfill({json:current}));
  await page.route('**/api/deck/swaps?*', route => route.fulfill({json:{cards:[]}}));
  await page.goto(review.pageUrl('/#/deck?id='+encodeURIComponent(id)+'&tab=cards&filter=missing',spec.theme));
  const collapsed = page.locator('.deck-avail-fold > summary');
  await page.locator('#sec-cards').waitFor();
  if (await collapsed.isVisible()) await collapsed.click();
  const buy = page.getByRole('link', {name:'Find and buy cards', exact:true});
  await buy.waitFor();
  const target = '#/shopping?deck=' + encodeURIComponent(id);
  assert.equal(await buy.getAttribute('href'), target);
  const widths = await page.evaluate(() => [innerWidth, document.documentElement.scrollWidth]);
  assert.deepEqual(widths, [spec.width, spec.width], 'Deck Cards must fit the viewport');
  await buy.click();
  await page.waitForURL(url => url.hash === target);
  await page.getByRole('heading', {name:'Shopping', exact:true}).waitFor();
}

async function checkLibraryFilters(page, narrow) {
  const results = page.locator('#library-results');
  const quick = page.locator('.lib-quick-filters');
  const disclosure = page.locator('.lib-advanced-filters > summary');
  const title = page.getByRole('searchbox', {name: 'Find a deck by title'});
  assert(await title.isVisible());
  assert.equal(await quick.isVisible(), !narrow);
  const basic = narrow ? page.getByRole('button', {name: /^Filter(?: \(\d+\))?$/}) : disclosure;
  await basic.click();
  const colour = page.locator(narrow ? '#sheet-filter-color' : '#filter-color');
  await colour.locator('[data-color="G"]').click();
  if (narrow) await page.getByRole('button', {name: /^Show \d+ decks?$/}).click();
  else {
    assert.equal(await disclosure.innerText(), 'More filters (1)');
    await disclosure.click();
    assert(!(await colour.isVisible()));
  }
  await page.waitForURL(url => new URLSearchParams(url.hash.split('?')[1]).get('color') === 'G');
  assert(await results.isVisible());
  await basic.click();
  await colour.locator('[data-color="G"]').click();
  if (narrow) await page.getByRole('button', {name: /^Show \d+ decks?$/}).click();
  else await disclosure.click();
  await page.waitForURL(url => !new URLSearchParams(url.hash.split('?')[1]).has('color'));
}

async function checkNamedPreview(page) {
  const target = 'casual/safari-fixture';
  const label = 'Preview Synthetic home woodland deck';
  const preview = page.getByRole('button', {name: label, exact: true}).and(page.locator('.lib-preview'));
  assert.equal(await preview.count(), 1, 'The deck name labels exactly one compact Preview button');
  assert.equal(await preview.innerText(), 'Preview');
  assert.equal(await preview.getAttribute('data-id'), target);
  assert.notEqual(await page.locator('.lib-detail').getAttribute('data-id'), target, 'Another deck starts selected');
  const layout = await preview.evaluate(node => {
    const range = document.createRange();
    range.selectNodeContents(node);
    const labelBox = range.getBoundingClientRect(), actionBox = node.getBoundingClientRect();
    return {
      labelLines: range.getClientRects().length,
      labelFits: labelBox.left >= actionBox.left - .5 && labelBox.right <= actionBox.right + .5,
      controlsFit: [...document.querySelectorAll('.lib-deck-row')].every(row => {
        const link = row.querySelector('.deck-row').getBoundingClientRect();
        const button = row.querySelector('.lib-preview').getBoundingClientRect();
        return (link.right <= button.left || link.bottom <= button.top)
          && button.right <= row.getBoundingClientRect().right + .5;
      }),
    };
  });
  assert.deepEqual(layout, {labelLines:1, labelFits:true, controlsFit:true});
  const previewClicks = [];
  await page.exposeFunction('fixtureSawPreviewClick', id => { previewClicks.push(id); });
  await page.evaluate(() => {
    document.addEventListener('click', event => {
      const target = event.target.closest('.lib-preview');
      if (target) window.fixtureSawPreviewClick(target.dataset.id);
    }, {capture:true});
  });
  await preview.click();
  await page.waitForFunction(() => document.querySelector('.lib-detail')?.dataset.id === 'casual/safari-fixture');
  assert.deepEqual(previewClicks, [target]);
  assert.equal(await preview.getAttribute('aria-pressed'), 'true');
  assert(await preview.evaluate(node => node === document.activeElement), 'Preview keeps its keyboard focus');
  const route = new URL(page.url()).hash;
  assert.equal(route.split('?')[0], '#/library');
  assert.equal(new URLSearchParams(route.split('?')[1]).get('deck'), target);
  return {label, ...layout, firstSelected:target};
}

async function checkLibraryRowTitles(page) {
  const fits = await page.locator('.deck-row-main').evaluateAll(nodes => nodes.length > 1 && nodes.every(node => {
    const main = node.getBoundingClientRect();
    const end = node.parentElement.querySelector('.deck-row-end').getBoundingClientRect();
    const title = node.querySelector('.deck-title');
    const range = document.createRange();
    range.selectNodeContents(title);
    return main.width > 0 && [...range.getClientRects()].every(line => line.right <= main.right + .5)
      && (main.right <= end.left + .5 || main.bottom <= end.top + .5);
  }));
  assert(fits, 'Library titles keep their own text width and do not overlap row availability');
}

async function measure(page) {
  return page.evaluate(() => {
    const box = node => {
      if (!node) return null;
      const b = node.getBoundingClientRect(), s = getComputedStyle(node);
      return { x: b.x, y: b.y, width: b.width, height: b.height, fontFamily: s.fontFamily,
        fontSize: s.fontSize, fontWeight: s.fontWeight, lineHeight: s.lineHeight,
        fontStyle: s.fontStyle, letterSpacing: s.letterSpacing,
        color: s.color, background: s.backgroundColor, padding: s.padding, gap: s.gap,
        margin: s.margin, borderRadius: s.borderRadius, opacity: s.opacity };
    };
    const typeSample = selector => {
      const node = [...document.querySelectorAll(selector)].find(n => {
        const rect = n.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 && getComputedStyle(n).visibility !== 'hidden';
      });
      return { selector, text: node?.textContent.trim().slice(0, 200) || '', box: box(node) };
    };
    return { innerWidth, innerHeight, scrollY, clientWidth: document.documentElement.clientWidth,
      scrollWidth: document.documentElement.scrollWidth, scrollHeight: document.documentElement.scrollHeight,
      coarse: matchMedia('(pointer:coarse)').matches,
      rootFont: getComputedStyle(document.documentElement).fontSize,
      bodyFont: getComputedStyle(document.body).fontSize,
      title: document.querySelector('#main h1')?.textContent,
      elements: Object.fromEntries(['.deck-page-head','.deck-title-row','.deck-avail','.deck-meta','.deck-top',
        '.deck-tabs','.lib-detail','.lib-detail-body',
        '.lib-detail h2','.lib-glance-facts','.lib-key-cards','.deck-row-main','.deck-row-title','#sec-guide']
        .map(selector => [selector, box(document.querySelector(selector))])),
      typeSamples: ['#main h1', '.deck-section h2', '.deck-section h3', '.deck-meta', '.deck-avail',
        '.deck-tabs [role="tab"]', '.lib-detail h2', '.lib-detail h3',
        '.lib-glance-facts', '.lib-key-cards', '.deck-row-title', '.deck-row .deck-availability',
        '.deck-card-title', '.deck-group h2', '.deck-group h3', '.btn-primary', '.btn-quiet',
        '#main input:not([type="checkbox"],[type="radio"],[type="hidden"])', '.nav-item', '.tabbar a',
        '#main .box-crit', '#main .empty'].map(typeSample),
      headings: [...document.querySelectorAll('#main h1,#main h2,#main h3')].map(n => n.textContent.trim()),
      libraryRows: document.querySelectorAll('.deck-row,.deck-card').length,
      selected: document.querySelector('.lib-detail')?.dataset.id,
      stateText: [...document.querySelectorAll('#main .load-failed,#main .box-crit,#main .empty')].map(n => n.textContent.trim()),
      links: [...document.querySelectorAll('#main a')].slice(0, 30).map(n => ({ text: n.textContent.trim(), href: n.getAttribute('href') })),
    };
  });
}

run('composition', async review => {
  review.report.results = [];
  const routes = review.config.ready.routes;
  const specs = [];
  for (const theme of ['light', 'dark']) {
    for (const width of [393, 1440]) {
      for (const kind of ['commander', 'casual']) specs.push({ name: `${kind}-${width}-${theme}`,
        route: routes[kind], ready: '.deck-tabs', width, height: width === 393 ? 700 : 900,
        coarse: width === 393, theme });
    }
    for (const [width, height, coarse] of (review.options.smoke
      ? [[393,700,true],[1180,746,true],[1470,830,false]]
      : [[393,700,true],[820,1106,true],[1180,746,true],[1470,830,false],[2560,1305,false]])) {
        specs.push({ name: `library-${width}-${theme}`, route: routes.populated_library,
          ready: width >= 1000 ? '.lib-glance-part' : '.deck-card', width, height, coarse, theme });
        specs.push({ name: `library-work-${width}-${theme}`, route: routes.populated_library,
          ready: width >= 1000 ? '.lib-glance-part' : '.deck-card', width, height, coarse, theme,
          scrollTo: width >= 1000 ? '.lib-split' : '.deck-grid' });
    }
    if (!review.options.smoke) {
      specs.push({ name: `commander-2560-${theme}`, route: routes.commander,
        ready: '.deck-tabs', width:2560, height:1305, theme });
      specs.push({ name: `empty-deck-393-${theme}`, route: routes.empty_deck,
        ready: '.deck-tabs', width:393, height:700, coarse:true, theme });
      specs.push({ name: `commander-guide-393-${theme}`, route: routes.commander_guide,
        ready:'#sec-guide', width:393, height:700, coarse:true, theme, scrollTo:'#sec-guide' });
      specs.push({ name: `library-filter-empty-393-${theme}`, route:routes.populated_library + '&q=NoSuchSyntheticDeck',
        ready:'.empty', width:393, height:700, coarse:true, theme });
      specs.push({ name: `library-failed-1470-${theme}`, route:routes.populated_library,
        ready:'.box-crit', width:1470, height:830, theme, case:'library-failed' });
    }
  }
  for (const textScale of [100, 125]) specs.push({name:`library-named-preview-1280-${textScale}`,
    route:routes.populated_library, ready:'.lib-glance-part', width:1280, height:852, theme:'light', textScale});
  review.report.expected_captures = specs.length;
  review.report.scope = 'Invented populated Commander, casual deck, empty idea and multi-deck library; no final writes, real-art or device acceptance.';
  for (const spec of specs) {
    let context, page;
    const result = { spec, status:'failed', page_errors:[], http_errors:[] };
    try {
      review.select('matt',spec.case); context = await review.context(spec); page = await context.newPage();
      review.observe(page,result.page_errors,result.http_errors);
      const failureText = 'Failed to load resource: the server responded with a status of 503 (Service Unavailable)';
      let libraryFailureConsole = 0;
      if (spec.case === 'library-failed' && review.options.strictConsole) page.on('console', message => {
        if (message.type() === 'error' && message.text() === failureText
          && message.location().url === `${review.origin}/api/decks`) libraryFailureConsole++;
      });
      const deckPath = '/api/deck/edit?id=commander%2Fwoodland-council';
      const digest = value => crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex');
      const before = digest(await review.readFixture(context,deckPath));
      await page.goto(review.pageUrl(spec.route,spec.theme), { waitUntil:'domcontentloaded' });
      await page.waitForSelector(spec.ready, { timeout:15000 });
      if (spec.textScale) await page.evaluate(scale => { document.documentElement.style.fontSize = `${scale}%`; }, spec.textScale);
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(500);
      if(spec.scrollTo) await page.locator(spec.scrollTo).first().evaluate(node => {
        window.scrollTo(0,Math.max(0,scrollY + node.getBoundingClientRect().top - 80));
      });
      result.metrics = await measure(page);
      result.png = spec.name + '.png';
      await page.screenshot({ path:path.join(review.out,result.png), fullPage:false, animations:'disabled' });
      if (['library-393-light', 'library-1470-light'].includes(spec.name)) {
        await checkLibraryFilters(page, spec.width < 600);
        result.checkedLibraryFilters = true;
      }
      if (spec.name === 'library-1470-light') {
        const wrapped = await page.locator('.deck-row .deck-owned-words').first().evaluate(line => {
          const facts = [...line.querySelectorAll('.fact')].map(fact => ({
            top: fact.getBoundingClientRect().top,
            separatorEnd: fact.querySelector('.fact-sep').getBoundingClientRect().right,
          }));
          return facts.slice(1).filter((fact, i) => fact.top > facts[i].top)
            .map(fact => fact.separatorEnd <= line.getBoundingClientRect().left + 0.5);
        });
        assert(wrapped.length && wrapped.every(Boolean), 'Wrapped availability lines clip their leading separators');
      }
      if (spec.name.startsWith('library-') && spec.width >= 1000 && !spec.case) {
        await checkLibraryRowTitles(page);
        result.libraryRowTitlesFit = true;
      }
      if (spec.textScale) result.namedPreview = await checkNamedPreview(page);
      else if(spec.name.startsWith('library-') && spec.width >= 1000 && !spec.case) {
        const preview = page.getByRole('button', {name:'Preview Synthetic home woodland deck', exact:true});
        await preview.click();
        await page.waitForFunction(() => document.querySelector('.lib-detail')?.dataset.id === 'casual/safari-fixture');
        assert.equal(await preview.getAttribute('aria-pressed'), 'true');
        assert(await preview.evaluate(node => node === document.activeElement), 'Preview keeps its keyboard focus');
        assert(new URLSearchParams((await page.evaluate(() => location.hash)).split('?')[1]).get('deck') === 'casual/safari-fixture');
        result.selection = { selected:'casual/safari-fixture', originalControls:true };
      }
      if (['library-393-light', 'library-1470-light'].includes(spec.name)) {
        const open = spec.width < 600 ? page.locator('a.deck-card').filter({hasText: 'Synthetic home woodland deck'})
          : page.locator('a.deck-row').filter({hasText: 'Synthetic home woodland deck'});
        assert.doesNotMatch(await open.getAttribute('href'), /filter=/);
        await open.click();
        await page.locator('#sec-cards').waitFor();
        const edit = page.locator('.deck-head-actions').getByRole('link', {name: /^Edit cards/});
        await edit.waitFor();
        assert.doesNotMatch(new URL(page.url()).hash, /filter=/);
        result.opensFullList = true;
        if (spec.width >= 1000) {
          await page.locator('.shell-crumb a').click();
          await page.waitForFunction(() => document.querySelector('.lib-detail')?.dataset.id === 'casual/safari-fixture');
          const first = page.locator('a.deck-row').first();
          const firstId = await first.getAttribute('data-id');
          await page.locator('.lib-preview').first().click();
          await page.locator('#main').focus();
          await page.keyboard.press('k');
          assert(await first.evaluate(node => node === document.activeElement), 'K at the first deck focuses its open link');
          assert.equal(await page.locator('.lib-detail').getAttribute('data-id'), firstId);
          result.returnsToPreviewAndRestoresKeyboardFocus = true;
        }
      }
      result.savedDeck = { before, after:digest(await review.readFixture(context,deckPath)) };
      assert.equal(result.savedDeck.before,result.savedDeck.after,'Read-only composition changed the saved deck');
      if (spec.route === routes.empty_deck) {
        const action = page.locator('.deck-head-actions .btn-primary');
        assert.equal(await action.count(), 1);
        assert.equal(await action.innerText(), 'Add cards');
        assert.equal(await page.getByRole('link', {name:'Build deck', exact:true}).count(), 0);
        assert.equal(await page.getByRole('tab', {name:'Cards', exact:true}).getAttribute('aria-selected'), 'true');
        assert(await page.getByText('This list has no cards yet.', {exact:true}).isVisible());
        assert.equal(await page.locator('#sec-owned').count(), 0);
        const id = new URLSearchParams(spec.route.split('?')[1]).get('id');
        await action.click();
        await page.waitForSelector('.edit-page');
        assert.equal(new URLSearchParams(new URL(page.url()).hash.split('?')[1]).get('id'), id);
        await adaptChecklist(page);
        await page.goto(review.pageUrl('/#/assembly?deck=' + encodeURIComponent(id),spec.theme));
        const finish = page.locator('.pack-built');
        await page.waitForSelector('.pack-completion-message');
        assert.equal(await finish.getAttribute('aria-disabled'), 'true');
        assert.match(await page.locator('.pack-completion-message').innerText(), /Add main-deck cards/);
        assert(!/Every card is here|Cards checked/.test(await page.locator('#main').innerText()));
      }
      if (spec.route === routes.casual && spec.theme === 'light') {
        await checkListShortages(review,page,context,spec);
        result.checkedListShortages = true;
      }
      assert.equal(result.metrics.innerWidth,spec.width);
      assert(result.metrics.scrollWidth <= result.metrics.clientWidth, 'Document-wide overflow');
      if (spec.route === routes.commander && spec.width === 393 && !spec.scrollTo) {
        const cover = page.locator('.deck-head-cover');
        const key = page.locator('#h-key');
        assert(await cover.isVisible());
        const firstCard = page.locator('#sec-cards .card-row').first();
        result.firstCardY = await firstCard.evaluate(node => scrollY + node.getBoundingClientRect().top);
        assert(result.firstCardY < 1400, 'Cards buries the deck list');
        assert(await key.isVisible(), 'Cards lost the illustrated key cards');
        await page.getByRole('tab', {name:'Analysis', exact:true}).click();
        const curve = page.locator('#h-curve');
        result.analysisCurveY = await curve.evaluate(node => scrollY + node.getBoundingClientRect().top);
        assert(result.analysisCurveY < 1600, 'Analysis buries the mana curve');
        const analysisOrder = await page.evaluate(() => ['#h-curve', '#sec-practice', '#h-lands', '#h-colours',
          '#h-types', '.deck-tests', '#h-commander-table'].map(selector => document.querySelector(selector))
          .every((node, i, nodes) => node && (!i ||
            nodes[i - 1].compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)));
        assert(analysisOrder, 'Mana and card-role analysis must come before the full test and pregame details');
        assert.equal(await page.locator('.deck-tests').evaluate(node => node.open), false);
        const mana = page.getByRole('region', {name:'Mana and opening turns', exact:true});
        assert.deepEqual(await mana.locator(':scope > details > summary').allTextContents(),
          ['Opening hands and land drops', 'Land count', 'Colour sources']);
        const roles = page.getByRole('region', {name:'Card roles and interaction', exact:true});
        assert.deepEqual(await roles.locator(':scope > details > summary').allTextContents(),
          ['Card types and roles', 'What it can answer']);
        const table = page.getByRole('region', {name:'At the Commander table', exact:true});
        assert.deepEqual(await table.locator('.commander-brackets dt').allTextContents(),
          ['Declared bracket aim', 'Detected minimum']);
        await mana.evaluate(node => {
          const tabs = document.querySelector('.deck-tabs');
          const top = parseFloat(getComputedStyle(tabs).top) + tabs.offsetHeight;
          window.scrollBy(0, node.getBoundingClientRect().top - top - 10);
        });
        result.analysisPng = spec.name + '-analysis.png';
        await page.screenshot({ path:path.join(review.out,result.analysisPng), animations:'disabled' });
        const commanderRules = page.locator('.commander-rules > summary');
        const passed = page.locator('#sec-stats .passed-checks > summary');
        assert.equal(await passed.isVisible(),false);
        await commanderRules.click();
        assert(await passed.isVisible());
        await commanderRules.click();
        await page.setViewportSize({ width: 320, height: spec.height });
        await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        const rules = page.locator('#sec-stats .verdict').filter({ hasText: 'Deck rules' });
        result.enlargedVerdict = await rules.evaluate(tile => ({
          label: tile.querySelector('.verdict-value').textContent,
          clientWidth: tile.clientWidth, scrollWidth: tile.scrollWidth,
          pageWidth: document.documentElement.scrollWidth, viewport: document.documentElement.clientWidth,
        }));
        const v = result.enlargedVerdict;
        if (v.pageWidth > v.viewport) result.overflowingAnalysis = await page.evaluate(() => [...document.querySelectorAll('#main *')]
          .map(node => [node.tagName, node.getAttribute('class'), Math.round(node.getBoundingClientRect().right)])
          .filter(([, , right]) => right > innerWidth).slice(0, 12));
        assert.equal(v.label, 'Followed');
        assert(v.scrollWidth <= v.clientWidth && v.pageWidth <= v.viewport,
          'Commander verdict overflows at 320px with doubled text');
        await page.locator('summary').filter({hasText: /^Colour sources$/}).click();
        await page.locator('.colour-list details > summary').first().click();
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth),
          'Expanded colour requirements overflow at 320px with doubled text');
        // A saved Practice bookmark opens this list's opening-hand model on Analysis.
        await page.route('**/api/goldfish?*', route => route.fulfill({json:{
          status:'error', error:'Simulation unavailable in the hand fixture.'}}));
        await page.goto(review.pageUrl(spec.route + '&tab=practice',spec.theme));
        await page.locator('#sec-practice[open]').waitFor({state:'visible'});
        assert.equal(await page.getByRole('tab', {name:'Analysis',exact:true}).getAttribute('aria-selected'), 'true');
        const summary = page.locator('#sec-practice > summary');
        assert.match(await summary.innerText(), /Opening hands and land drops/i);
        result.openingAt320 = await summary.evaluate(node => ({
          width:document.documentElement.scrollWidth, summaryWidth:node.getBoundingClientRect().width,
          viewport:document.documentElement.clientWidth,
        }));
        assert.equal(result.openingAt320.width, result.openingAt320.viewport);
      }
      if (spec.case === 'library-failed' && review.options.strictConsole) {
        const expected = result.http_errors.filter(e => e.url === '/api/decks' && e.status === 503 && e.category === 'expected_failure_state');
        assert.equal(expected.length, 1, 'The unavailable-library fixture must reply with one 503');
        assert.equal(libraryFailureConsole, expected.length, 'The console diagnostic must match the fixture response');
        const message = `Console error: ${failureText}`, index = result.page_errors.indexOf(message);
        assert(index >= 0, 'The fixture diagnostic was not recorded');
        result.expected_console_errors = result.page_errors.splice(index, 1);
      }
      assert.equal(result.page_errors.length,0,'Uncaught page error');
      assert(!result.http_errors.some(r => r.category === 'unexpected_http_error'),'Unexpected fixture HTTP failure');
      result.status = 'captured';
    } catch(error) { result.error = review.safeText(error.message); }
    finally { if(context) await context.close(); review.report.results.push(result); review.save(); }
    review.checkCancelled();
  }
  assert.equal(review.report.results.filter(r=>r.status!=='captured').length,0,'Composition captures failed');
});
