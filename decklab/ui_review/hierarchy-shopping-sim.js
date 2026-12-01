'use strict';
// Read-only, synthetic answers for the two worked examples in the hierarchy review.
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');

const DECKS = [
  {id: 'commander/woodland-council', title: 'Woodland Council', need: 4, missing_alone: 0},
  {id: 'commander/lantern-spirits', title: 'Lantern Spirits of the Long Forgotten Woodland', need: 4, missing_alone: 0},
];
const CARD = 'Lantern of Echoes';
const queue = {queue_row: 1, name: CARD, quantity: 2, state: 'ready', printing: 'any', for: 'Both decks'};

function shoppingAnswer() {
  const row = {...queue, status: 'in_stock', copies: 2, stock: 2, unpriced_copies: 1, known_aud: '3.25',
    listing: {set: 'fdn', collector_number: '1', price_aud: '3.25', copies: 1, stock: 1},
    more: [{set: 'm19', collector_number: '2', price_aud: null, copies: 1, stock: 1}]};
  const shop = {key: 'mtgmate', shop: 'MTGMate', read: true, counts_stock: true, rows: [row],
    cards: 2, total_aud: '3.25', priced: 0, unpriced: 1, fetched_at: '2026-11-10T00:00:00Z',
    postage: {known: true, postage_aud: '8.00', charged_aud: '8.00', at_least: true}};
  return {to_buy: [queue], orders: [], checks: [], warnings: [], decks_missing: [], queue_decks: DECKS,
    queue_revision: 'fixture', baskets: {queue_revision: 'fixture', shops: [shop]}};
}

function combinedAnswer(covered) {
  const syntheticCard = name => ({name, type_line: 'Artifact', img: '/img/sft/1/normal', img_small: '/img/sft/1/small'});
  const row = {name: CARD, card: syntheticCard(CARD), need: 8, available: 4, missing: 4, missing_alone: 0, decks: DECKS,
    on_the_way: [{source: 'Synthetic order', copies: 1}], held_elsewhere: [{title: 'A third deck', copies: 2}]};
  const second = {name: 'Mossbank Scout', card: syntheticCard('Mossbank Scout'), need: 4, available: 2, missing: 2,
    missing_alone: 0, decks: DECKS.map(deck => ({...deck, need: 2})), on_the_way: [], held_elsewhere: []};
  return {ready: true, decks: DECKS, rows: covered ? [] : [row, second],
    totals: {cards: covered ? 0 : 2, copies: covered ? 0 : 6, copies_alone: 0, on_the_way: covered ? 7 : 1}};
}

async function capture(review, page, result, name, target, items) {
  await target.evaluate(node => window.scrollTo(0, scrollY + node.getBoundingClientRect().top - 80));
  const metrics = await items.evaluateAll(nodes => {
    const boxes = nodes.map(node => node.getBoundingClientRect());
    const width = document.documentElement.clientWidth;
    const tabbar = document.querySelector('.tabbar')?.getBoundingClientRect();
    const visibleBottom = tabbar?.height ? Math.min(innerHeight, tabbar.top) : innerHeight;
    const overflow = nodes.flatMap(node => [node, ...node.querySelectorAll('*')])
      .filter(node => node.checkVisibility() && !node.closest('.sr-only') && node.getBoundingClientRect().width)
      .filter(node => node.getBoundingClientRect().left < -1 || node.getBoundingClientRect().right > width + 1)
      .map(node => node.className || node.tagName);
    return {width, documentWidth: document.documentElement.scrollWidth, overflow,
      height: Math.round(boxes[0].height), completeInView: boxes.filter(box => box.top >= 0 && box.bottom <= visibleBottom).length,
      text: nodes[0].innerText, rootFont: getComputedStyle(document.documentElement).fontSize};
  });
  const {width, theme, large} = result.spec;
  metrics.snapshot = await items.first().ariaSnapshot();
  metrics.screenshot = `${name}-${width}-${theme}${large ? '-root200' : ''}.png`;
  await page.screenshot({path: path.join(review.out, metrics.screenshot), animations: 'disabled'});
  result[name] = metrics;
  assert.equal(metrics.width, width);
  assert(metrics.documentWidth <= width + 1, name + ' document overflow');
  assert.deepEqual(metrics.overflow, [], name + ' content outside the viewport');
}

async function navigate(review, page, result, route) {
  await page.goto(review.pageUrl(route, result.spec.theme), {waitUntil: 'domcontentloaded'});
  await page.evaluate(async large => {
    if (large) document.documentElement.style.fontSize = '200%';
    await document.fonts.ready;
  }, result.spec.large);
}

// Composite each ancestor background behind the text; an ink token alone does not establish contrast.
async function textStyle(locator) {
  return locator.first().evaluate(node => {
    const rgb = style => style.match(/[.\d]+/g).map(Number);
    const over = (fg, bg) => bg.map((value, i) => (fg[3] ?? 1) * fg[i] + (1 - (fg[3] ?? 1)) * value);
    const luminance = color => color.reduce((sum, v, i) => sum + [0.2126, 0.7152, 0.0722][i]
      * (v <= 10.31475 ? v / 3294.6 : ((v / 255 + 0.055) / 1.055) ** 2.4), 0);
    const ancestors = [];
    for (let el = node; el; el = el.parentElement) ancestors.unshift(el);
    const surface = ancestors.reduce((bg, el) => over(rgb(getComputedStyle(el).backgroundColor), bg), [255, 255, 255]);
    const style = getComputedStyle(node);
    const background = luminance(surface), foreground = luminance(over(rgb(style.color), surface));
    return {size: parseFloat(style.fontSize),
      contrast: (Math.max(background, foreground) + 0.05) / (Math.min(background, foreground) + 0.05)};
  });
}

async function simulations(review, page, result) {
  await navigate(review, page, result, review.config.ready.routes.home_variant);
  const verdict = page.locator('.vt-verdict');
  await verdict.waitFor();
  await capture(review, page, result, 'paired', verdict, verdict);
  result.paired.verdict = await textStyle(verdict.locator('h2'));
  result.paired.how = await textStyle(verdict.locator('summary'));
  const how = verdict.locator('.vt-how');
  await how.locator('summary').focus();
  await page.keyboard.press('Enter');
  assert.match(await how.innerText(), /200 games a deck/);
}

async function shopping(review, page, result) {
  let covered = false;
  await page.route('**/api/shopping', route => route.fulfill({json: shoppingAnswer()}));
  await page.route('**/api/shopping/combined?*', route => {
    assert.deepEqual(new URL(route.request().url()).searchParams.get('decks').split(','), DECKS.map(deck => deck.id));
    return route.fulfill({json: combinedAnswer(covered)});
  });
  await navigate(review, page, result, '/#/shopping');
  await page.getByRole('button', {name: 'Choose decks…', exact: true}).click();
  const dialog = page.getByRole('dialog');
  for (const deck of DECKS) await dialog.getByRole('checkbox', {name: deck.title}).check();
  await dialog.getByRole('button', {name: 'Show what to buy'}).click();
  const rows = page.locator('.shop-combined-card'), row = rows.first();
  await row.waitFor();
  await page.getByText('Shop research and baskets', {exact: true}).click();
  await capture(review, page, result, 'combined', row, rows);
  result.combined.quantity = await textStyle(row.locator('.shop-combined-shortage > span, .name > small'));
  await row.locator('summary').focus(); await page.keyboard.press('Enter');
  result.combined.expandedWidth = await page.evaluate(() => document.documentElement.scrollWidth);
  assert.deepEqual(await row.locator('.shop-missing-decks a').evaluateAll(links => links.map(link => link.getAttribute('href'))),
    DECKS.map(deck => '#/deck?id=' + encodeURIComponent(deck.id) + '&v=target&tab=cards'));
  assert.match(await row.innerText(), /A third deck/);
  covered = true;
  await page.getByRole('button', {name: 'Change decks…', exact: true}).click();
  await dialog.getByRole('button', {name: 'Show what to buy'}).click();
  await page.getByText(/Nothing to buy.*7 incoming copies/).waitFor();
  const research = page.getByText('Shop research and baskets', {exact: true});
  if (!await research.evaluate(node => node.closest('details').open)) await research.click();
  const basket = page.locator('[data-basket="mtgmate"]');
  await basket.waitFor();
  await capture(review, page, result, 'basket', basket, basket);
  result.basket.subtotal = await textStyle(basket.locator('.shop-basket-amount'));
  result.basket.qualification = await textStyle(basket.locator('.shop-basket-total-note'));
}

function verifyHierarchy({paired, combined, basket}) {
  for (const part of [paired.verdict, paired.how, combined.quantity, basket.subtotal, basket.qualification]) {
    assert(part.contrast >= 4.5, 'Contrast below 4.5:1: ' + JSON.stringify(part));
  }
  assert.match(paired.text, /against the sampled popular decks/);
  assert.match(paired.text, /\+3\.0 points of win rate \(\+1\.0 to \+5\.0\)/);
  assert.match(combined.text, /4\s+copies to buy/i);
  assert.match(combined.text, /8 wanted/i);
  assert.match(combined.text, /3 available now/i);
  assert.match(combined.text, /1 incoming|1 on the way/i);
  assert.match(combined.text, /2 (?:copies )?(?:in (?:the )?purchase queue|queued)/i);
  assert(combined.expandedWidth <= combined.width + 1, 'Expanded incoming/shared stock facts overflow the viewport');
  assert.match(basket.text, /Known card subtotal\s*A\$3.25/i);
  assert.match(basket.text, /Some copies unpriced/i);
  assert.match(basket.text, /Postage/i);
}

run('hierarchy-shopping-sim', async review => {
  review.report.results = [];
  const layouts = [{width: 393, height: 852, coarse: true}, {width: 1440, height: 900, coarse: false}];
  if (!review.options.smoke) layouts.push({width: 820, height: 1180, coarse: true}, {width: 320, height: 700, coarse: true, large: true});
  for (const theme of ['light', 'dark']) for (const layout of layouts) {
    const spec = {...layout, theme}, result = {spec, status: 'failed', page_errors: [], http_errors: []};
    review.select('matt');
    const context = await review.context(spec);
    try {
      const page = await context.newPage();
      review.observe(page, result.page_errors, result.http_errors);
      page.setDefaultTimeout(5000);
      await simulations(review, page, result);
      await shopping(review, page, result);
      verifyHierarchy(result);
      assert.deepEqual(result.page_errors, []);
      assert(!result.http_errors.some(error => error.category === 'unexpected_http_error'));
      result.status = 'captured';
    } catch (error) {
      result.error = review.safeText(error.message);
      throw error;
    } finally {
      await context.close();
      review.report.results.push(result);
      review.save();
    }
  }
});
