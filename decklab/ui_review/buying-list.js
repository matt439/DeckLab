'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');

const CARD = 'Synthetic spare Elf';
const FIRST = '2000-04-01-buying-copy';
const PARTIAL = '2000-04-02-buying-pair';
const OLD = 'commander/woodland-council';

async function request(page, endpoint, method, action, selected = null) {
  // Saving to the queue can leave a combined read for the previous decks in flight.
  const decks = selected && [...selected].sort().join(',');
  const [response] = await Promise.all([page.waitForResponse(r => {
    const url = new URL(r.url());
    return url.pathname === endpoint && r.request().method() === method
      && (decks === null || url.searchParams.get('decks')?.split(',').sort().join(',') === decks);
  }, {timeout: 10000}), action()])
    .catch(error => {throw new Error(method + ' ' + endpoint + ' on ' + new URL(page.url()).hash + ': ' + error.message);});
  const answer = await response.json();
  assert(response.ok(), endpoint + ' ' + response.status() + ' ' + JSON.stringify(answer));
  return answer;
}

function open(review, page, route) {
  return page.goto(review.pageUrl(route), {waitUntil: 'domcontentloaded'});
}

function ids(profile) {
  return ['a', 'b'].map(slug => (['matt', 'user1'].includes(profile) ? '' : profile + '/') + 'casual/packing-' + slug);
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
    sheet.getByRole('button', {name: 'Show what to buy'}).click(), selected);
}

function check(plan, selected, missing, incoming) {
  assert(plan.ready, JSON.stringify(plan.errors));
  assert.deepEqual(plan.decks.map(deck => deck.id).sort(), [...selected].sort());
  assert.deepEqual([plan.totals.copies, plan.totals.on_the_way], [missing, incoming]);
}

async function moreBuying(page) {
  const more = page.locator('details.shop-buying-actions');
  if (!(await more.evaluate(node => node.open))) await more.locator('summary').click();
}

async function inspectList(review, page, profile, incoming, afterArrival = false) {
  const [a, b] = ids(profile);
  await open(review, page, '#/deck?id=' + encodeURIComponent(a));
  const link = page.getByRole('link', {name: 'Find and buy cards', exact: true});
  const onlyA = await request(page, '/api/shopping/combined', 'GET', () => link.click(), [a]);
  check(onlyA, [a], 0, 0);
  check(await choose(page, [b]), [b], 0, 0);
  const both = await choose(page, [a, b]);
  const missing = Number(!incoming && !afterArrival);
  check(both, [a, b], missing, incoming);
  if (missing) {
    assert.deepEqual(both.rows.map(row => [row.name, row.need, row.missing]), [[CARD, 2, 1]]);
    assert.equal(both.rows[0].estimate.collector_number, '12');
    const quantity = page.getByRole('spinbutton', {name: 'Copies to buy of ' + CARD});
    const copy = page.getByRole('button', {name: 'Copy list', exact: true});
    assert(await copy.evaluate(node => Boolean(node.compareDocumentPosition(document.querySelector('[data-combined-card]'))
      & Node.DOCUMENT_POSITION_FOLLOWING)), 'Copy list should precede the card rows');
    assert.equal(await page.getByRole('menuitem', {name: 'Check copies at home…'}).isVisible(), false);
    assert.equal(await page.getByRole('button', {name: 'Check selected copies…'}).isVisible(), false);
    assert.equal(await page.getByRole('button', {name: 'Add card to the purchase queue'}).isVisible(), false);
    assert.equal(await quantity.inputValue(), '1');
    await quantity.fill('0');
    assert(await copy.isDisabled());
    await quantity.fill('1');
    await copy.click();
    await page.waitForFunction(() => window.fixtureCopy);
    assert.equal(await page.evaluate(() => window.fixtureCopy.trim()), '1 ' + CARD);
    await page.screenshot({path: path.join(review.out, profile + '-buying-list.png')});
  }
  return both;
}

async function checklist(review, page, profile, save) {
  const manualCheck = async () => {
    await page.route(url => url.origin === review.origin && url.pathname === '/api/shopping/combined'
      && url.searchParams.has('decks'), async route => {
      const response = await route.fetch({maxRedirects: 0, maxRetries: 0});
      const plan = await response.json();
      await route.fulfill({response, json: {...plan, counts_confirmed: false}});
    }, {times: 1});
    await open(review, page, '#/shopping?decks=' + encodeURIComponent(ids(profile).join(',')));
    await page.locator('[aria-labelledby="shop-combined"]').getByRole('button', {name: 'Check copies at home…', exact: true}).click();
  };
  await manualCheck();
  const sheet = page.locator('dialog[open]');
  const lines = sheet.getByRole('list', {name: 'Cards to check'}).getByRole('listitem');
  const add = sheet.locator('details.upgrade-checklist-add');
  await add.waitFor();
  if (save) {
    await sheet.getByLabel('Deck name (optional)').fill('Check my loose copy');
    await sheet.getByLabel('Card names, one copy per line').fill(CARD);
    await sheet.getByRole('button', {name: 'Add cards', exact: true}).click();
    assert.equal(await lines.count(), 1);
    assert((await lines.innerText()).includes(CARD));
    await lines.getByRole('combobox').selectOption('set_aside');
    const address = review.origin + '/api/profiles/' + profile + '/deck-checklist';
    let writes = 0;
    const countWrite = request => { if (request.url() === address && request.method() === 'POST') writes++; };
    page.on('request', countWrite);
    await page.route(address, async route => {
      assert.equal(route.request().method(), 'POST');
      const response = await route.fetch({maxRedirects: 0, maxRetries: 0});
      assert(response.ok());
      const saved = await response.json();
      assert.deepEqual(saved.rows, [{name: CARD, choice: 'set_aside'}]);
      await route.fulfill({response, json: {revision: saved.revision}});
    }, {times: 1});
    await sheet.getByRole('button', {name: 'Save checklist'}).click();
    await sheet.getByRole('button', {name: 'Check saved checklist', exact: true}).press('Enter');
    await sheet.getByText('Checklist saved', {exact: true}).waitFor();
    page.off('request', countWrite);
    assert.equal(writes, 1);
  } else {
    assert.equal(await sheet.getByLabel('Deck name (optional)').inputValue(), '');
    assert.equal(await lines.count(), 0);
  }
  await sheet.getByRole('button', {name: 'Close', exact: true}).last().click();
  if (save) {
    await manualCheck();
    await sheet.getByText('Check my loose copy', {exact: true}).waitFor();
    assert.equal(await lines.count(), 1, 'Resuming must leave the saved quantity intact');
    assert.equal(await lines.getByRole('combobox').inputValue(), 'set_aside');
    assert.equal(await add.evaluate(node => node.open), false);
    await lines.getByRole('combobox').selectOption('buy');
    await sheet.getByRole('button', {name: 'Copy buy list', exact: true}).click();
    await sheet.getByText('Buy list copied.', {exact: true}).waitFor();
    assert.equal(await page.evaluate(() => window.fixtureCopy), '1 ' + CARD);
    assert.equal(await sheet.getByLabel('Buy list', {exact: true}).isVisible(), false);
    await request(page, '/api/profiles/' + profile + '/deck-checklist', 'POST', () =>
      sheet.getByRole('button', {name: 'Save checklist'}).click());
    await sheet.getByRole('button', {name: 'Close', exact: true}).last().click();
  }
}

async function linkedChecklist(review, page) {
  const deck = ids('matt')[0];
  await open(review, page, '#/deck?id=' + encodeURIComponent(deck));
  const openLinked = async () => {
    await page.getByRole('button', {name: 'More for this deck', exact: true}).click();
    await page.getByRole('menuitem', {name: 'Check copies at home', exact: true}).click();
  };
  await openLinked();
  const dialog = page.getByRole('dialog', {name: 'Check copies at home', exact: true});
  const rows = dialog.getByRole('list', {name: 'Cards to check'}).getByRole('listitem');
  const fromList = dialog.getByRole('group', {name: 'Add cards from this list'});
  await fromList.waitFor();
  assert.equal(await rows.count(), 0, 'A deck checklist must start independently of the general checklist');
  await fromList.getByRole('combobox', {name: 'Card', exact: true}).selectOption(CARD);
  await fromList.getByRole('button', {name: 'Add from list', exact: true}).press('Enter');
  await rows.getByRole('combobox').selectOption('set_aside');
  const reply = await request(page, '/api/profiles/matt/deck-checklist', 'POST', () =>
    dialog.getByRole('button', {name: 'Save checklist', exact: true}).press('Enter'));
  assert.deepEqual(reply.rows, [{name: CARD, choice: 'set_aside'}]);
  await dialog.getByText('Checklist saved', {exact: true}).waitFor();
  await dialog.getByRole('button', {name: 'Close', exact: true}).last().click();
  await openLinked();
  assert.equal(await rows.getByRole('combobox').inputValue(), 'set_aside');
  await dialog.getByRole('button', {name: 'Close', exact: true}).last().click();
}

async function checklistWhenCountsFail(review, page) {
  const intercept = () => page.route(url => url.origin === review.origin && url.pathname === '/api/shopping/combined'
    && url.searchParams.has('decks'), async route => {
    assert.equal(route.request().method(), 'GET');
    const response = await route.fetch({maxRedirects: 0, maxRetries: 0});
    assert(response.ok());
    const plan = await response.json();
    await route.fulfill({response, json: {...plan, ready: false, rows: [], errors: [{message: 'Fixture counts are unavailable.'}]}});
  }, {times: 1});
  await intercept();
  await open(review, page, '#/shopping?decks=' + encodeURIComponent(ids('matt').join(',')));
  const fallback = page.locator('[aria-labelledby="shop-combined"]').getByRole('button', {name: 'Check copies at home…', exact: true});
  await fallback.press('Enter');
  const dialog = page.getByRole('dialog', {name: 'Check copies at home', exact: true});
  await dialog.getByText('Check my loose copy', {exact: true}).waitFor();
  const rows = dialog.getByRole('list', {name: 'Cards to check'}).getByRole('listitem');
  assert.equal(await rows.count(), 1);
  assert.equal(await rows.getByRole('combobox').inputValue(), 'buy');
  await page.screenshot({path: path.join(review.out, 'checklist-while-counts-unavailable.png'), animations: 'disabled'});
  await dialog.getByRole('button', {name: 'Close', exact: true}).last().click();
  await intercept();
  await open(review, page, '#/shopping?deck=' + encodeURIComponent(ids('matt')[0]));
  await fallback.press('Enter');
  await dialog.getByText('Add more copies', {exact: true}).click();
  const fromList = dialog.getByRole('group', {name: 'Add cards from this list'});
  await fromList.getByRole('option', {name: CARD + ' (1)', exact: true}).waitFor({state: 'attached'});
  assert.equal(await rows.getByRole('combobox').inputValue(), 'set_aside');
  await dialog.getByRole('button', {name: 'Close', exact: true}).last().click();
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
  await sheet.getByText('Arrival checks and extra copies', {exact: true}).click();
  await sheet.locator('[data-order-field="cards_extra"]').check();
  if (fulfils) {
    await sheet.getByText('Apply this order to the purchase queue', {exact: true}).click();
    await sheet.getByRole('checkbox', {name: new RegExp('^' + CARD)}).check();
  }
  await request(page, '/api/shopping/order/preview', 'POST', () =>
    sheet.getByRole('button', {name: 'Preview order'}).click());
  await request(page, '/api/shopping/order/apply', 'POST', () =>
    sheet.getByRole('button', {name: 'Save order'}).click());
  await page.waitForURL(url => url.hash === '#/shopping?view=orders');
  await page.getByRole('heading', {name: 'On the way', exact: true}).waitFor();
}

async function receive(review, page, id, partial) {
  await open(review, page, '#/shopping?view=orders');
  const link = page.locator('a.shop-receive[href="#/receipt?order=' + id + '"]');
  assert.equal(await link.evaluate(node => node.parentElement.querySelector('details').open), false);
  await link.click();
  if (partial) {
    await page.locator('[data-layout="list"]').click();
    await page.getByRole('button', {name: new RegExp('^' + CARD + ': check and edit')}).click();
    await page.getByRole('button', {name: 'Split copies'}).click();
    await page.getByRole('button', {name: 'Different printing…'}).click();
    await page.getByRole('button', {name: /^SFT 12/}).click();
    await page.getByRole('group', {name: 'Condition', exact: true}).getByRole('button', {name: 'LP', exact: true}).click();
    await page.getByRole('combobox', {name: 'Language', exact: true}).selectOption('en');
    await page.keyboard.press('Escape');
  }
  const ticks = page.getByRole('checkbox', {name: 'Check off 1 copy of ' + CARD});
  await ticks.first().waitFor();
  assert.equal(await ticks.count(), partial ? 2 : 1, 'One receipt check per split part');
  if (partial) {
    await ticks.last().check();
  } else {
    await page.getByRole('button', {name: 'Everything arrived as ordered', exact: true}).click();
    await page.getByRole('dialog').getByRole('button', {name: 'Tick everything', exact: true}).click();
    await page.getByRole('checkbox', {name: 'Check off 1 copy of ' + CARD, checked: true}).waitFor();
  }
  const preview = await request(page, '/api/receipt/preview', 'POST', () =>
    page.getByRole('button', {name: 'Review arrival'}).click());
  assert(preview.ready, JSON.stringify(preview.blockers));
  const confirmation = page.getByRole('dialog', {name: 'Record this arrival?'});
  const record = () => confirmation.getByRole('button', {name: 'Record arrival', exact: true}).press('Enter');
  if (!partial) {
    const saved = await request(page, '/api/receipt/apply', 'POST', record);
    assert.deepEqual(saved.remaining, []);
    await page.getByRole('heading', {name: 'Arrival recorded', exact: true}).waitFor();
    return;
  }
  const apply = review.origin + '/api/receipt/apply';
  let saved, applyRequests = 0;
  const countApply = request => {
    if (request.url() === apply && request.method() === 'POST') applyRequests++;
  };
  page.on('request', countApply);
  // Use the disposable worker's real write while simulating a reply missing its confirmation.
  const hideConfirmation = async route => {
    assert.equal(route.request().url(), apply);
    assert.equal(route.request().method(), 'POST');
    const response = await route.fetch({maxRedirects: 0, maxRetries: 0});
    assert(response.ok());
    saved = await response.json();
    await route.fulfill({response, json: {received: true}});
  };
  await page.route(apply, hideConfirmation, {times: 1});
  await request(page, '/api/receipt/apply', 'POST', record);
  assert.deepEqual(saved.remaining.map(row => row.quantity), [1]);
  await confirmation.getByText('The arrival could not be confirmed', {exact: true}).waitFor();
  assert.equal(await confirmation.getByRole('button', {name: 'Record arrival', exact: true}).count(), 0);
  const listIndent = await confirmation.locator('.rcpt-partial li').first().evaluate(
    node => node.getBoundingClientRect().left - node.parentElement.getBoundingClientRect().left);
  assert(listIndent >= 12, 'The partial receipt list should have room for its markers');
  await page.screenshot({path: path.join(review.out, 'partial-receipt-unconfirmed.png'), animations: 'disabled'});
  await confirmation.getByRole('button', {name: 'Check current delivery', exact: true}).press('Enter');
  await page.locator('.rcpt-done').waitFor();
  assert.match(await page.locator('.rcpt-done').innerText(), /received/i);
  assert.equal(await page.getByRole('checkbox', {name: 'Check off 1 copy of ' + CARD, checked: false}).count(), 1);
  page.off('request', countApply);
  assert.equal(applyRequests, 1);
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
    await moreBuying(home.page);
    await home.page.getByRole('button', {name: 'Review queue…'}).click();
    const queueRefresh = home.page.waitForResponse(response =>
      new URL(response.url()).pathname === '/api/shopping' && response.request().method() === 'GET');
    await request(home.page, '/api/shopping/queue', 'POST', () =>
      home.page.locator('dialog[open]').getByRole('button', {name: /^Queue 1 copy/}).click());
    const queued = await (await queueRefresh).json();
    assert(queued.to_buy.some(row => row.name === CARD && Number(row.quantity) === 1));
    await home.page.locator('dialog[open]').waitFor({state: 'hidden'});
    await home.page.getByRole('navigation', {name: 'Shopping tasks'}).getByRole('link', {name: 'Purchase queue', exact: true}).click();
    const queue = home.page.locator('.shop-queue-pane');
    await queue.waitFor();
    try {
      assert.match(await queue.innerText(), new RegExp(CARD));
    } catch (error) {
      result.queue_stage = (await home.page.locator('#main').innerText()).slice(-2400);
      throw error;
    }
    result.queueVisibleAfterAdding = true;
    await checklist(review, home.page, 'matt', true);
    result.recoveredChecklistSave = true;
    const afterQueue = await inspectList(review, home.page, 'matt', 0);
    assert.equal(afterQueue.rows[0].missing, 1);
    await placeOrder(review, home.page, FIRST, 1, true);
    result.ordered = (await inspectList(review, home.page, 'matt', 1)).totals;
    await pack(review, home.page, 'matt', 1);
    await linkedChecklist(review, home.page);
    result.independentDeckChecklist = true;
  } finally {
    await home.context.close();
  }

  // The purchase remains incoming at home while a different collector opens their own list.
  const member = await start('user2');
  try {
    result.personal = (await inspectList(review, member.page, 'user2', 0)).totals;
    await checklist(review, member.page, 'user2', false);
    assert.equal(await member.page.getByRole('button', {name: 'Review queue…'}).count(), 0);
    assert.equal(await member.page.getByRole('link', {name: /Orders & deliveries/}).count(), 0);
  } finally {
    await member.context.close();
  }
  const reader = await start('user1');
  try {
    await open(review, reader.page, '#/shopping');
    await checklist(review, reader.page, 'user1', false);
    result.sameCollectionChecklistIsPrivate = true;
    await open(review, reader.page, '#/shopping?view=orders');
    const details = reader.page.locator(`a[href="#/receipt?order=${FIRST}"]`);
    await details.waitFor({state: 'attached'});
    await details.locator('xpath=ancestor::details[1]/summary').click();
    await details.click();
    await reader.page.locator('.receipt-read-only').waitFor();
    assert.equal(await reader.page.getByRole('button', {name: 'Review arrival'}).count(), 0);
    result.homeMemberCanReadDelivery = true;
  } finally {
    await reader.context.close();
  }
  const {context, page} = await start('matt');
  try {
    await checklistWhenCountsFail(review, page);
    result.resumedDuringCountFailure = true;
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
    result.recoveredPartialArrival = true;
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
