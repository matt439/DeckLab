'use strict';
// Native section navigation over invented Shopping data; no application write or shop request.
const path = require('node:path');
const assert = require('node:assert/strict');
const {run} = require('./common.js');

const PRIMARY = ['shop-to-buy', 'shop-waiting'];
const SECONDARY = ['shop-by-shop'];

function payload() {
  const decks = Array.from({length: 7}, (_, i) => ({id: `casual/synthetic-${i + 1}`,
    title: `Synthetic deck ${i + 1}`, kind: 'casual', status: 'idea', player: 'matt', missing: i + 1, on_the_way: 0}));
  const row = (i, state = 'ready') => ({name: `Synthetic card ${i}`, quantity: 1, queue_row: i, state,
    for: decks[0].title, deck: decks[0], printing: 'any', set: '', collector_number: '', finish: 'nonfoil',
    listed_aud: '', listed_at: '', in_stock: '', checked: '', notes: '', card: null});
  const order = (i, received = false) => ({id: `2026-11-01-synthetic-${i}`, seller: `Synthetic shop ${i}`,
    ordered_on: '2026-11-01', status: received ? 'received' : 'pending', notes: '',
    components: [{id: 'cards', kind: 'cards', status: received ? 'received' : 'pending',
      quantity: 3, received_on: received ? '2026-11-02' : '', items: []}]});
  return {queue_revision: 'synthetic-q1', to_buy: [1, 2, 3, 4].map(i => row(i)).concat(row(5, 'long_term')),
    orders: [order(1), order(2), order(3, true)],
    checks: [1, 2].map(i => ({order_id: '2026-11-01-synthetic-3', component_id: 'cards',
      status: 'received', text: `Synthetic follow-up ${i}`})),
    shopping_decks: decks, queue_decks: decks, warnings: []};
}

async function measure(page) {
  return page.evaluate(() => {
    const box = node => {
      const b = node.getBoundingClientRect();
      return {x: b.x, y: b.y, width: b.width, height: b.height, right: b.right, bottom: b.bottom};
    };
    const links = [...document.querySelectorAll('.shop-jumps a')].filter(node => node.checkVisibility());
    return {width: document.documentElement.clientWidth, innerWidth, clientWidth: document.documentElement.clientWidth,
      scrollWidth: document.documentElement.scrollWidth, rootFont: getComputedStyle(document.documentElement).fontSize,
      nav: box(document.querySelector('.shop-jumps')),
      primaryColumns: document.querySelector('.shop-jumps').checkVisibility()
        ? getComputedStyle(document.querySelector('.shop-jump-primary')).gridTemplateColumns.split(/\s+/).length : null,
      overflow: [...document.querySelectorAll('body *')].filter(node => {
        const b = node.getBoundingClientRect(); return node.checkVisibility() && b.height > 0
          && (b.x < -1 || b.right > document.documentElement.clientWidth + 1);
      }).slice(0, 12).map(node => ({tag: node.tagName, class: node.className, text: node.textContent.slice(0, 90), ...box(node)})),
      links: links.map(node => {
        const count = node.querySelector('.shop-jump-count');
        const label = [...node.children].find(child => child !== count);
        return {href: node.getAttribute('href'), text: node.textContent, ...box(node),
          decoration: getComputedStyle(node).textDecorationLine,
          count: count ? {text: count.textContent, insideLink: count.closest('a') === node, ...box(count)} : null,
          label: label ? {decoration: getComputedStyle(label).textDecorationLine, ...box(label)} : null};
      })};
  });
}

function checkGeometry(metrics) {
  assert(metrics.nav.x >= -1 && metrics.nav.right <= metrics.clientWidth + 1, 'Section navigation left the viewport');
  assert(metrics.primaryColumns <= 2, 'Primary shortcuts must stay at most two across');
  for (const link of metrics.links) {
    assert(link.height >= 44, 'Section link lost its touch target');
    assert(link.x >= -1 && link.right <= metrics.width + 1, 'Section link left the viewport');
    assert.equal(link.label?.decoration, 'underline', 'Section destination needs an underlined label before hover');
    assert.equal(link.decoration, 'none', 'The underline should be confined to the destination name');
    if (!link.count) continue;
    assert.equal(link.count.insideLink, true, 'Count is outside its section control');
    assert(link.count.x >= link.x - 1 && link.count.right <= link.right + 1, 'Count left the control');
    assert(link.count.y >= link.y - 1 && link.count.bottom <= link.bottom + 1, 'Count left the control');
    assert(link.label, 'Count needs a visible label');
    assert(link.count.x - link.label.right <= 13, 'Count is visually detached from its label');
  }
}

async function checkSelectedList(page, review, spec) {
  const decks = payload().shopping_decks.slice(0, 2);
  const card = 'Synthetic Woodland Enchanter';
  const rows = [{name: card, need: 5, missing: 2, on_the_way: [{copies: 1, source: 'Fixture parcel'}],
    decks: decks.map((deck, index) => ({...deck, need: 3 - index})),
    estimate: {aud: 1.25, currency: 'AUD', set: 'sft', collector_number: '4', finish: 'nonfoil',
      price_date: '2026-12-01'}}];
  let confirmed = true;
  await page.route('**/api/shopping/combined?*', route => route.fulfill({json: {
    ready: true, decks, rows, totals: {copies: 2, on_the_way: 1},
    ...(confirmed ? {} : {counts_confirmed: false, warnings: ['A fixture box needs a physical check.']}),
  }}));
  const ids = decks.map(deck => deck.id).join(',');
  await page.goto(review.pageUrl('/#/shopping?decks=' + encodeURIComponent(ids), spec.theme));
  if (spec.root200) await page.evaluate(() => {document.documentElement.style.fontSize = '200%';});
  const row = page.locator('[data-combined-card]').filter({hasText: card});
  const quantity = row.getByRole('spinbutton', {name: 'Copies to buy of ' + card});
  await quantity.waitFor();
  assert.equal(await quantity.inputValue(), '2');
  const copy = page.getByRole('button', {name: 'Copy list', exact: true});
  assert.equal(await page.getByRole('menuitem', {name: 'Check copies at home…'}).isVisible(), false);
  const tasks = page.getByRole('navigation', {name: 'Shopping tasks'});
  await quantity.fill('1');
  const selectedAddress = new URL(page.url()).hash;
  await tasks.getByRole('link', {name: 'What to buy'}).press('Enter');
  assert.equal(new URL(page.url()).hash, selectedAddress, 'Activating the current task reloaded the selected list');
  assert.equal(await quantity.inputValue(), '1', 'Activating the current task lost the reviewed quantity');
  await tasks.getByRole('link', {name: /^Orders & deliveries/}).click();
  await page.getByRole('heading', {name: 'On the way', exact: true}).waitFor();
  assert.equal(new URL(page.url()).hash, '#/shopping?view=orders&decks=' + encodeURIComponent(ids));
  await tasks.getByRole('link', {name: 'What to buy'}).click();
  await quantity.waitFor();
  assert.equal(new URL(page.url()).hash, '#/shopping?view=buy&decks=' + encodeURIComponent(ids));
  assert.equal(await quantity.inputValue(), '2');
  await quantity.fill('0');
  assert(await copy.isDisabled());
  await quantity.fill('1');
  assert(await copy.isEnabled());
  await row.locator('summary').focus();
  await page.keyboard.press('Enter');
  await row.getByText('1 on the way (Fixture parcel)', {exact: true}).waitFor();
  const links = row.locator('details a');
  assert.deepEqual(await links.allTextContents(), decks.map((deck, index) => deck.title + ' ×' + (3 - index)));
  assert.deepEqual(await links.first().evaluate(link => [
    getComputedStyle(link.querySelector('.link-label')).textDecorationLine,
    getComputedStyle(link, '::after').content,
  ]), ['underline', 'none']);
  const bounds = await row.evaluate(node => {
    const width = document.documentElement.clientWidth;
    return {page: document.documentElement.scrollWidth, width, outside: [...node.querySelectorAll('input, a, summary')]
      .filter(control => control.checkVisibility()).some(control => {
        const box = control.getBoundingClientRect(); return box.left < -1 || box.right > width + 1;
      })};
  });
  assert(bounds.page <= bounds.width + 1 && !bounds.outside, 'Expanded purchase list leaves the viewport: ' + JSON.stringify(bounds));
  if (spec.width === 393 || spec.root200) {
    await row.scrollIntoViewIfNeeded();
    await page.screenshot({path: path.join(review.out, `purchase-list-${spec.width}-${spec.theme}${spec.root200 ? '-root200' : ''}.png`), animations: 'disabled'});
  }
  if (spec.width === 320 && spec.root200) {
    confirmed = false;
    await page.reload({waitUntil: 'domcontentloaded'});
    await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
    const section = page.locator('section[aria-labelledby="shop-combined"]');
    const check = section.getByRole('button', {name: 'Check copies at home…', exact: true});
    await check.waitFor();
    assert.equal(await copy.count(), 0, 'Unconfirmed quantities must go through a physical check before Copy list');
    assert.equal(await row.isVisible(), true, 'Keep the combined reference rows available to check');
    assert(await check.evaluate(node => Boolean(node.compareDocumentPosition(document.querySelector('[data-combined-card]'))
      & Node.DOCUMENT_POSITION_FOLLOWING)), 'Offer the physical check before the reference rows');
    await check.scrollIntoViewIfNeeded();
    await page.screenshot({path: path.join(review.out, `purchase-reference-320-${spec.theme}-root200.png`), animations: 'disabled'});
    bounds.reference_only = true;
  }
  return bounds;
}

run('shopping-navigation', async review => {
  review.report.results = [];
  review.report.scope = 'Invented Shopping sections only: primary buying action, filtered deck selection, folded purchase queue and keyboard focus-to-section. All navigation is read-only. Root200 is CSS text stress, not browser zoom.';
  const specs = [];
  for (const theme of ['light', 'dark']) {
    for (const width of (review.options.smoke ? [393, 1440] : [320, 393, 430, 600, 820, 1280, 1440]))
      specs.push({theme, width, height: 1000, coarse: width < 1000});
    for (const width of (review.options.smoke ? [320] : [320, 600]))
      specs.push({theme, width, height: 1000, coarse: true, root200: true});
  }
  review.report.expected_captures = specs.length;
  for (const spec of specs) {
    const result = {spec, status: 'failed', page_errors: [], http_errors: [], mutations: [], blocked_visit_beacons: 0};
    let context;
    try {
      review.select('matt');
      context = await review.context(spec);
      const page = await context.newPage(); page.setDefaultTimeout(10000);
      review.observe(page, result.page_errors, result.http_errors);
      page.on('request', request => {
        // common.js fulfills visit telemetry before any application route runs.
        if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/visit') {
          result.blocked_visit_beacons++; return;
        }
        if (!['GET', 'HEAD'].includes(request.method())) result.mutations.push(review.safeUrl(request.url()));
      });
      await page.route('**/api/shopping', route => route.fulfill({status: 200, contentType: 'application/json',
        body: JSON.stringify(payload())}));
      await page.goto(review.pageUrl('/#/shopping', spec.theme), {waitUntil: 'domcontentloaded'});
      const nav = page.locator('.shop-jumps'); await nav.waitFor({state: 'attached'});
      const tasks = page.getByRole('navigation', {name: 'Shopping tasks'});
      const buy = tasks.getByRole('link', {name: 'What to buy'});
      const orders = tasks.getByRole('link', {name: /^Orders & deliveries/});
      assert.equal(await buy.getAttribute('aria-current'), 'page');
      assert.equal(await page.locator('.shop-list-pane').isVisible(), false);
      await page.evaluate(() => document.fonts.ready);
      if (spec.root200) await page.evaluate(() => {document.documentElement.style.fontSize = '200%';});
      const panel = page.locator('.shop-queue-panel'), queueSummary = panel.locator(':scope > summary');
      assert.equal(await panel.evaluate(node => node.open), false, 'Queue starts folded on the buying page');
      assert.equal(await nav.isVisible(), false);
      assert.equal(await page.getByRole('button', {name: 'Add card to the purchase queue'}).isVisible(), false);
      await page.getByRole('button', {name: 'Choose decks…'}).click();
      const picker = page.getByRole('dialog', {name: 'Choose decks'});
      const search = picker.getByRole('searchbox', {name: 'Search decks'});
      await picker.getByRole('checkbox', {name: 'Synthetic deck 1', exact: true}).check();
      await search.fill('does not exist');
      await picker.getByText('No decks match that search.', {exact: true}).waitFor();
      await search.fill('Deck 7');
      await picker.getByRole('checkbox', {name: 'Synthetic deck 7', exact: true}).check();
      assert.equal(await picker.getByRole('checkbox').count(), 1);
      await search.fill('');
      assert(await picker.getByRole('checkbox', {name: 'Synthetic deck 1', exact: true}).isChecked());
      assert(await picker.getByRole('checkbox', {name: 'Synthetic deck 7', exact: true}).isChecked());
      await picker.getByRole('button', {name: 'Cancel', exact: true}).click();
      // The page menu is a second entrance when a selected purchase list is long.
      await page.locator('.page-head').getByRole('button', {name: 'More', exact: true}).click();
      await page.getByRole('menuitem', {name: 'Purchase queue', exact: true}).click();
      assert.equal(await panel.evaluate(node => node.open), true);
      assert(await queueSummary.evaluate(node => node === document.activeElement));
      await page.waitForTimeout(100);
      result.initial = await measure(page);
      result.document_overflow = result.initial.scrollWidth > result.initial.clientWidth;
      assert.equal(result.document_overflow, false, 'Shopping caused document overflow');
      if (spec.width >= 1281) {
        assert.equal(await nav.isVisible(), false, 'Wide Shopping hides section shortcuts');
      } else {
        assert.equal(await nav.isVisible(), true);
        assert.deepEqual(await nav.locator('.shop-jump-primary a').evaluateAll(nodes => nodes.map(node => node.hash.slice(1))), PRIMARY);
        assert.deepEqual(await nav.locator('.shop-jump-secondary a').evaluateAll(nodes => nodes.map(node => node.hash.slice(1))), SECONDARY);
        const more = nav.locator('.shop-jump-more'), summary = more.locator('summary');
        assert.equal(await more.evaluate(node => node.open), false, 'Secondary destinations should start folded');
        assert.equal(await summary.innerText(), 'More sections');
        assert((await summary.boundingBox()).height >= 44, 'More sections lost its touch target');
        assert.equal(await nav.locator('.shop-jump-secondary a').first().isVisible(), false);
        checkGeometry(result.initial);
        if (spec.width === 393 && !spec.root200) {
          result.top_png = `shopping-${spec.width}-${spec.theme}-top.png`;
          await page.screenshot({path: path.join(review.out, result.top_png), animations: 'disabled'});
        }
        if (spec.root200) {
          result.stress_png = `shopping-${spec.width}-${spec.theme}-root200.png`;
          await page.screenshot({path: path.join(review.out, result.stress_png), animations: 'disabled'});
        }
        await summary.focus(); await page.keyboard.press('Enter');
        assert.equal(await more.evaluate(node => node.open), true, 'Native Enter did not open More sections');
        result.expanded = await measure(page); checkGeometry(result.expanded);
        result.nav_snapshot = await nav.ariaSnapshot();
        if (spec.width === 393 && !spec.root200) {
          result.expanded_png = `shopping-${spec.width}-${spec.theme}-expanded.png`;
          await page.screenshot({path: path.join(review.out, result.expanded_png), animations: 'disabled'});
        }
        result.pointer_jumps = [];
        if (!spec.root200) for (const id of [PRIMARY[0], SECONDARY[0]]) {
          await nav.locator(`a[href="#${id}"]`).click();
          const focus = await page.evaluate(() => ({id: document.activeElement?.id, hash: location.hash,
            tabindex: document.activeElement?.getAttribute('tabindex')}));
          assert.deepEqual(focus, {id, hash: '#/shopping', tabindex: '-1'}, 'Pointer section jump lost heading focus or changed route');
          assert.equal(await more.evaluate(node => node.open), true, 'Pointer jump closed More sections');
          result.pointer_jumps.push(focus);
        }
        result.jumps = [];
        for (const id of [...PRIMARY, ...SECONDARY]) {
          const link = nav.locator(`a[href="#${id}"]`);
          await link.focus(); await page.keyboard.press('Enter');
          const focus = await page.evaluate(() => ({id: document.activeElement?.id, hash: location.hash,
            tabindex: document.activeElement?.getAttribute('tabindex')}));
          assert.deepEqual(focus, {id, hash: '#/shopping', tabindex: '-1'}, 'Section jump changed its route or lost heading focus');
          assert.equal(await more.evaluate(node => node.open), true, 'A section jump closed More sections');
          result.jumps.push(focus);
        }
        await summary.focus(); await page.keyboard.press('Space');
        assert.equal(await more.evaluate(node => node.open), false, 'Native Space did not close More sections');
      }
      await orders.click();
      await page.getByRole('heading', {name: 'On the way', exact: true}).waitFor();
      assert.equal(await orders.getAttribute('aria-current'), 'page');
      assert.equal(new URL(page.url()).hash, '#/shopping?view=orders');
      assert.equal(await page.locator('.shop-detail-pane').isVisible(), false);
      assert.equal(await page.getByRole('button', {name: 'Record an order', exact: true}).isVisible(), true);
      result.selected_list = await checkSelectedList(page, review, spec);
      assert.equal(result.page_errors.length, 0, 'Uncaught page error');
      assert(!result.http_errors.some(error => error.category === 'unexpected_http_error'), 'Unexpected fixture HTTP failure');
      assert.equal(result.mutations.length, 0, 'Section navigation attempted a write');
      result.status = 'captured';
    } catch (error) {result.error = review.safeText(error.message);}
    finally {if (context) await context.close(); review.report.results.push(result); review.save();}
    if (result.status !== 'captured') throw new Error('Shopping navigation review failed: ' + result.error);
    review.checkCancelled();
  }
});
