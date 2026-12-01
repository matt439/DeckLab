'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');

const CARD = 'Synthetic spare Elf';
const FIRST = '2000-04-01-buying-copy';
const PARTIAL = '2000-04-02-buying-pair';
const OLD = 'commander/woodland-council';

async function request(page, endpoint, method, action) {
  const [response] = await Promise.all([page.waitForResponse(r =>
    new URL(r.url()).pathname === endpoint && r.request().method() === method
    && (endpoint !== '/api/shopping/combined' || new URL(r.url()).searchParams.has('decks')), {timeout: 10000}), action()])
    .catch(error => {throw new Error(method + ' ' + endpoint + ' on ' + new URL(page.url()).hash + ': ' + error.message);});
  const answer = await response.json();
  assert(response.ok(), endpoint + ' ' + response.status() + ' ' + JSON.stringify(answer));
  return answer;
}

function open(review, page, route) {
  return page.goto(review.pageUrl(route), {waitUntil: 'domcontentloaded'});
}

function ids(profile) {
  return ['a', 'b'].map(slug => (profile === 'matt' ? '' : profile + '/') + 'casual/packing-' + slug);
}

async function choose(page, selected) {
  await page.getByRole('button', {name: /^(Choose|Change) decks/}).click();
  const sheet = page.locator('dialog[open]');
  const choices = sheet.locator('[data-combined-deck]');
  assert(await choices.count() >= 2);
  for (const box of await choices.all()) {
    await box.setChecked(selected.includes(await box.getAttribute('data-combined-deck')));
  }
  return request(page, '/api/shopping/combined', 'GET', () =>
    sheet.getByRole('button', {name: 'Show what to buy'}).click());
}

function check(plan, selected, missing, incoming) {
  assert(plan.ready, JSON.stringify(plan.errors));
  assert.deepEqual(plan.decks.map(deck => deck.id).sort(), [...selected].sort());
  assert.deepEqual([plan.totals.copies, plan.totals.on_the_way], [missing, incoming]);
}

async function inspectList(review, page, profile, incoming, afterArrival = false) {
  const [a, b] = ids(profile);
  await open(review, page, '#/deck?id=' + encodeURIComponent(a));
  const link = page.getByRole('link', {name: 'Find and buy cards', exact: true});
  const onlyA = await request(page, '/api/shopping/combined', 'GET', () => link.click());
  check(onlyA, [a], 0, 0);
  check(await choose(page, [b]), [b], 0, 0);
  const both = await choose(page, [a, b]);
  const missing = Number(!incoming && !afterArrival);
  check(both, [a, b], missing, incoming);
  if (missing) {
    assert.deepEqual(both.rows.map(row => [row.name, row.need, row.missing]), [[CARD, 2, 1]]);
    assert.equal(both.rows[0].estimate.collector_number, '12');
    const quantity = page.getByRole('spinbutton', {name: 'Copies to buy of ' + CARD});
    assert.equal(await quantity.inputValue(), '1');
    await quantity.fill('0');
    assert(await page.getByRole('button', {name: 'Copy list', exact: true}).isDisabled());
    await quantity.fill('1');
    await page.getByRole('button', {name: 'Copy list', exact: true}).click();
    await page.waitForFunction(() => window.fixtureCopy);
    assert.equal(await page.evaluate(() => window.fixtureCopy.trim()), '1 ' + CARD);
    await page.screenshot({path: path.join(review.out, profile + '-buying-list.png')});
  }
  return both;
}

async function checklist(page, profile, save) {
  await page.getByRole('button', {name: save ? 'Check selected copies…' : 'Check copies at home…'}).click();
  const sheet = page.locator('dialog[open]');
  const lines = sheet.getByRole('list', {name: 'Cards to check'}).getByRole('listitem');
  await sheet.getByLabel('Deck name (optional)').waitFor();
  if (save) {
    assert.equal(await lines.count(), 1);
    assert((await lines.innerText()).includes(CARD));
    await sheet.getByLabel('Deck name (optional)').fill('Check my loose copy');
    await request(page, '/api/profiles/' + profile + '/deck-checklist', 'POST', () =>
      sheet.getByRole('button', {name: 'Save checklist'}).click());
  } else {
    assert.equal(await sheet.getByLabel('Deck name (optional)').inputValue(), '');
    assert.equal(await lines.count(), 0);
  }
  await sheet.getByRole('button', {name: 'Close', exact: true}).last().click();
}

async function pack(review, page, profile, owned) {
  const selected = ids(profile);
  const plan = await request(page, '/api/assembly/preview', 'POST', () =>
    open(review, page, '#/assembly?decks=' + encodeURIComponent(selected.join(','))));
  const row = plan.rows.find(row => row.name === CARD);
  assert.deepEqual([row.need, row.owned_now, row.from_storage, row.waiting, row.missing],
    [2, owned, owned, 2 - owned, 0]);
}

async function placeOrder(review, page, id, qty, fulfils) {
  if (fulfils) {
    await page.getByRole('button', {name: 'Record ordered cards…'}).click();
  } else {
    await open(review, page, '#/shopping?view=orders');
    await page.getByRole('button', {name: 'Record an order', exact: true}).click();
  }
  const sheet = page.locator('dialog[open]');
  await sheet.locator('[data-order-field="id"]').fill(id);
  if (fulfils) {
    assert.equal(await sheet.getByRole('spinbutton', {name: 'Copies of ' + CARD, exact: true}).inputValue(), String(qty));
    await sheet.getByRole('button', {name: 'Printing of ' + CARD}).click();
    await page.getByRole('button', {name: /^SFT 11/}).click();
  } else {
    await sheet.getByText('Paste a card list', {exact: true}).click();
    await sheet.getByLabel('Cards to add', {exact: true}).fill(qty + ' ' + CARD + ' (SFT) 11');
    await sheet.getByRole('button', {name: 'Add pasted cards'}).click();
  }
  await sheet.locator('[data-order-field="cards_extra"]').check();
  if (fulfils) await sheet.getByRole('checkbox', {name: new RegExp('^' + CARD)}).check();
  await request(page, '/api/shopping/order/preview', 'POST', () =>
    sheet.getByRole('button', {name: 'Preview order'}).click());
  await request(page, '/api/shopping/order/apply', 'POST', () =>
    sheet.getByRole('button', {name: 'Save order'}).click());
  await page.waitForURL(url => url.hash === '#/shopping?view=orders');
  await page.getByRole('heading', {name: 'On the way', exact: true}).waitFor();
}

async function receive(review, page, id, partial) {
  await open(review, page, '#/shopping?view=orders');
  const delivery = page.locator('details.shop-delivery').filter({has: page.locator('a[href="#/receipt?order=' + id + '"]')});
  if (!(await delivery.evaluate(node => node.open))) await delivery.locator('summary').click();
  await delivery.getByRole('link', {name: 'Receive delivery'}).click();
  if (partial) {
    await page.locator('[data-layout="list"]').click();
    await page.getByRole('button', {name: new RegExp('^' + CARD + ': check and edit')}).click();
    await page.getByRole('button', {name: 'Split into a new tile'}).click();
    await page.getByRole('button', {name: 'Different printing…'}).click();
    await page.getByRole('button', {name: /^SFT 12/}).click();
    await page.getByRole('group', {name: 'Condition', exact: true}).getByRole('button', {name: 'LP', exact: true}).click();
    await page.getByRole('combobox', {name: 'Language', exact: true}).selectOption('en');
    await page.keyboard.press('Escape');
  }
  const ticks = page.getByRole('checkbox', {name: 'Check off 1 copy of ' + CARD});
  await ticks.first().waitFor();
  assert.equal(await ticks.count(), partial ? 2 : 1, 'One receipt check per split part');
  await ticks.last().check();
  const preview = await request(page, '/api/receipt/preview', 'POST', () =>
    page.getByRole('button', {name: 'Review arrival'}).click());
  assert(preview.ready, JSON.stringify(preview.blockers));
  const saved = await request(page, '/api/receipt/apply', 'POST', () =>
    page.getByRole('button', {name: 'Record arrival'}).click());
  assert.deepEqual(saved.remaining.map(row => row.quantity), partial ? [1] : []);
}

async function printingCounts(review, context) {
  const {rows} = await review.readFixture(context, '/api/collection/rows?space=home');
  return rows.filter(row => row.name === CARD).map(row =>
    [row.collector_number, Number(row.quantity), row.condition, row.language]).sort();
}

run('buying-list', async review => {
  const result = {page_errors: [], http_errors: []};
  review.report.results = [result];
  const start = async profile => {
    review.select(profile);
    const context = await review.context(profile === 'matt' ? {width: 1280, height: 920}
      : {width: 393, height: 852, coarse: true});
    // Capture copy text within this browser context without changing the desktop clipboard.
    await context.addInitScript(() => {
      Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => { window.fixtureCopy = text; }}});
    });
    const page = await context.newPage();
    page.setDefaultTimeout(8500);
    review.observe(page, result.page_errors, result.http_errors);
    return {context, page};
  };
  const home = await start('matt');
  try {
    result.home = (await inspectList(review, home.page, 'matt', 0)).totals;
    await checklist(home.page, 'matt', true);
    await home.page.getByRole('button', {name: 'Review queue…'}).click();
    await request(home.page, '/api/shopping/queue', 'POST', () =>
      home.page.locator('dialog[open]').getByRole('button', {name: /^Queue 1 copy/}).click());
    const afterQueue = await inspectList(review, home.page, 'matt', 0);
    assert.equal(afterQueue.rows[0].missing, 1);
    await placeOrder(review, home.page, FIRST, 1, true);
    result.ordered = (await inspectList(review, home.page, 'matt', 1)).totals;
    await pack(review, home.page, 'matt', 1);
  } finally {
    await home.context.close();
  }

  // The purchase remains incoming at home while a different collector opens their own list.
  const member = await start('user2');
  try {
    result.personal = (await inspectList(review, member.page, 'user2', 0)).totals;
    await checklist(member.page, 'user2', false);
    assert.equal(await member.page.getByRole('button', {name: 'Review queue…'}).count(), 0);
    assert.equal(await member.page.getByRole('link', {name: /Orders & deliveries/}).count(), 0);
  } finally {
    await member.context.close();
  }
  const {context, page} = await start('matt');
  try {
    await receive(review, page, FIRST, false);
    await pack(review, page, 'matt', 2);
    result.received = (await inspectList(review, page, 'matt', 0, true)).totals;
    const old = await review.readFixture(context, '/api/deck?id=' + OLD);
    assert(!old.archived_table);
    const oldEdit = () => review.readFixture(context, '/api/deck/edit?id=' + OLD);
    const before = (await oldEdit()).sha256;
    assert(before);
    assert.deepEqual(await printingCounts(review, context), [['11', 2, '', '']]);
    await placeOrder(review, page, PARTIAL, 2, false);
    await receive(review, page, PARTIAL, true);
    const remaining = await review.readFixture(context, '/api/receipt?order=' + PARTIAL);
    const pending = remaining.components.filter(part => part.status === 'pending').flatMap(part => part.rows);
    assert.deepEqual(pending.map(row => [row.name, row.collector_number, Number(row.quantity)]), [[CARD, '11', 1]]);
    result.printingsAfterPartial = await printingCounts(review, context);
    assert.deepEqual(result.printingsAfterPartial, [['11', 2, '', ''], ['12', 1, 'LP', 'en']]);
    assert.equal((await oldEdit()).sha256, before);
    assert.deepEqual(result.page_errors, []);
    assert.deepEqual(result.http_errors, []);
    review.assertNetwork();
  } finally {
    await context.close();
    review.save();
  }
});
