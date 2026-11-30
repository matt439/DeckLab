'use strict';
// Read-only, synthetic answers for the two worked examples in the hierarchy review.
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');
const boardTemplate = require('./data/board-commander.json');

const DECKS = [
  {id: 'commander/woodland-council', title: 'Woodland Council', need: 4, missing_alone: 0},
  {id: 'commander/lantern-spirits', title: 'Lantern Spirits of the Long Forgotten Woodland', need: 4, missing_alone: 0},
];
const CARD = 'Lantern of Echoes';
const queue = {queue_row: 1, name: CARD, quantity: 2, state: 'ready', printing: 'any', for: 'Both decks'};

function boardAnswer() {
  const board = structuredClone(boardTemplate);
  board.rows.forEach(row => { row.notes = []; });
  const [first, partial] = board.rows;
  Object.assign(first.deck, DECKS[0]);
  Object.assign(partial.deck, DECKS[1]);
  first.overall = {rate: 0.64, low: 0.61, high: 0.67};
  partial.overall = {rate: 0.67, low: 0.49, high: 0.82, rated_games: 200, rated_matchups: 2, played_matchups: 3};
  function variation(id, title, fields) {
    return {...first, deck: {...first.deck, id: 'commander/' + id, title}, ...fields};
  }
  board.rows.push(variation('zero', 'Zero result', {overall: {rate: 0, low: null, high: null}}),
    variation('excluded', 'One seat only', {overall: {rate: null, rate_unavailable: 'both_seats'}}),
    variation('untested', 'New list', {state: 'untested', overall: null, games: 0, played: 0, updated: null}));
  return board;
}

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
  const board = boardAnswer();
  await page.route('**/api/gauntlet/board?*', route => route.fulfill({json: board}));
  await page.route('**/api/gauntlet?*', route => {
    assert.equal(new URL(route.request().url()).searchParams.get('id'), DECKS[0].id);
    return route.fulfill({json: {deck: board.rows[0].deck, is_standard: true, sample: {decks: 20},
      default_budget: 'fixed:100', budgets: {'fixed:100': {new_games: 200, minutes: [3, 5]}}}});
  });
  await navigate(review, page, result, '/#/matchups?view=popular');
  const rows = page.locator('.gb-row'), first = rows.first();
  await first.waitFor();
  await capture(review, page, result, 'board', first, rows);
  result.board.rate = await textStyle(first.locator('.gb-value, .wr-value'));
  result.board.range = await textStyle(first.locator('.gb-range, .gb-score > .gb-meta'));
  result.board.partial = await textStyle(rows.nth(1).locator('.status'));
  result.board.states = await rows.allInnerTexts();
  result.board.helpClosed = await page.locator('.gb-board').innerText();
  const help = page.locator('.gb-help > summary');
  await help.focus(); await page.keyboard.press('Enter');
  result.board.help = await page.locator('.gb-help').innerText();
  assert.match(result.board.help, /Forge/i);
  const details = first.getByRole('link', {name: /Details/i});
  assert((await details.getAttribute('href')).includes(encodeURIComponent(DECKS[0].id)));
  await first.getByRole('button', {name: /Review run estimate/i}).click();
  await page.getByRole('dialog').getByText(/200 new games/).waitFor();
  await page.getByRole('button', {name: 'Cancel', exact: true}).click();
  assert.equal(await page.locator('dialog[open]').count(), 0);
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

function verifyHierarchy({board, combined, basket}) {
  for (const part of [board.rate, board.range, board.partial, combined.quantity, basket.subtotal, basket.qualification]) {
    assert(part.contrast >= 4.5, 'Contrast below 4.5:1: ' + JSON.stringify(part));
  }
  assert(board.rate.size > board.range.size);
  assert.match(board.helpClosed, /Forge[^\n]*Commander[^\n]*1v1/i);
  assert.doesNotMatch(board.helpClosed, /95%/);
  assert.match(board.help, /95% confidence interval/i);
  assert.match(board.text, /64%/);
  assert.match(board.text, /Estimated range[\s\S]*61[–-]67%/i);
  for (const fact of ['64%', '61–67%', '20 of 20 opponents', '2,000 games']) {
    assert.equal(board.snapshot.split(fact).length - 1, 1, 'Expected one accessible occurrence of ' + fact);
  }
  assert.match(board.states[1], /Partly tested[\s\S]*3 of 20/i);
  assert.match(board.states[1], /2 of 3 played matchups/i);
  assert.match(board.states[2], /Earlier list[\s\S]*48%/i);
  assert.match(board.states[4], /cannot be read/i);
  assert.doesNotMatch(board.states[4], /Test deck|Review run estimate/i);
  assert.match(board.states[5], /\b0%[\s\S]*range\s+unavailable/i);
  assert.match(board.states[6], /No usable win rate[\s\S]*play and on the draw/i);
  assert.match(board.states[7], /Untested[\s\S]*Test deck/i);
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
