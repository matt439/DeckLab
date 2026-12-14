'use strict';
const assert = require('node:assert/strict');
const {run} = require('./common.js');

const TITLE = 'Woodland Study';
const FILE = 'WoodlandStudy_SFT';
const LEGACY = 'casual/old-woodland-trial';
const KEEP = 'Keep as a deck idea';

function open(review, page, hash) {
  return page.goto(review.pageUrl(hash), {waitUntil: 'domcontentloaded'});
}

function readDeck(review, context, id) {
  return review.readFixture(context, '/api/deck?id=' + encodeURIComponent(id) + '&omit=matchups');
}

function readStock(review, context, space) {
  return review.readFixture(context, '/api/collection/rows?space=' + space);
}

async function submit(page, endpoint, action) {
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === endpoint),
    action(),
  ]);
  const result = await response.json();
  assert(response.ok(), endpoint + ' ' + JSON.stringify(result));
  return result;
}

async function discoverIdea(review, context, page, space) {
  const initialStock = await readStock(review, context, space);
  await open(review, page, '#/library');
  await page.locator('.page-head').getByRole('button', {name: 'More', exact: true}).click();
  await page.getByRole('menuitem', {name: 'Find a deck to build…', exact: true}).click();
  const chooser = page.getByRole('dialog', {name: 'Find a deck to build'});
  await chooser.getByRole('button', {name: /^Find commanders/}).click();
  const commanders = page.getByRole('dialog', {name: 'Commanders we could build'});
  await commanders.getByRole('searchbox', {name: 'Find a commander by name'}).waitFor();
  await page.evaluate(() => history.back());
  await commanders.waitFor({state: 'hidden'});
  assert.equal(new URL(page.url()).hash, '#/library');
  await chooser.getByRole('button', {name: /^Find precons/}).click();
  const ranking = page.getByRole('dialog', {name: 'Precons we could build'});
  await ranking.getByRole('button', {name: new RegExp(TITLE)}).click();
  const detail = page.getByRole('dialog', {name: TITLE});
  await detail.getByLabel("New deck's title").fill('Woodland idea from ranking');
  const expectedId = (space === 'home' ? '' : space + '/') + 'casual/woodland-idea-from-ranking';
  const save = () => detail.getByRole('button', {name: 'Start a deck from it', exact: true}).click();
  let created;
  if (space === 'home') {
    const endpoint = review.origin + '/api/precons/start';
    let writes = 0;
    const countWrite = request => { if (request.url() === endpoint && request.method() === 'POST') writes++; };
    page.on('request', countWrite);
    await page.route(endpoint, async route => {
      assert.equal(route.request().method(), 'POST');
      const response = await route.fetch({maxRedirects: 0, maxRetries: 0});
      assert(response.ok());
      created = await response.json();
      await route.fulfill({response, json: {created: true}});
    }, {times: 1});
    await save();
    await detail.getByText(/The idea could not be confirmed/).waitFor();
    assert.equal(new URL(page.url()).hash, '#/library');
    await detail.getByRole('button', {name: 'Check saved idea', exact: true}).press('Enter');
    await detail.getByRole('button', {name: 'Open the saved deck', exact: true}).press('Enter');
    await page.waitForURL(url => url.hash.startsWith('#/deck?id='));
    page.off('request', countWrite);
    assert.equal(writes, 1);
  } else {
    created = await submit(page, '/api/precons/start', save);
  }
  assert.equal(created.id, expectedId);
  assert.equal((await readDeck(review, context, created.id)).summary.status, 'idea');
  assert.deepEqual((await readStock(review, context, space)).rows, initialStock.rows);
  return created.id;
}

async function discoverCommanderIdea(review, context, page, space) {
  const stock = await readStock(review, context, space);
  await open(review, page, '#/library');
  await page.locator('.page-head').getByRole('button', {name: 'More', exact: true}).click();
  await page.getByRole('menuitem', {name: 'Find a deck to build…', exact: true}).click();
  const chooser = page.getByRole('dialog', {name: 'Find a deck to build'});
  await chooser.getByRole('button', {name: /^Find commanders/}).click();
  const ranking = page.getByRole('dialog', {name: 'Commanders we could build'});
  const field = ranking.getByRole('searchbox', {name: 'Find a commander by name'});
  await field.fill('Marwyn');
  await field.press('Enter');
  await ranking.getByRole('button', {name: /^Marwyn, the Nurturer/}).first().press('Enter');
  const detail = page.getByRole('dialog', {name: 'Marwyn, the Nurturer', exact: true});
  await detail.getByRole('link', {name: 'New deck from it', exact: true}).press('Enter');
  await page.waitForURL(url => url.hash.startsWith('#/new?'));
  const title = page.locator('#f-title');
  await page.waitForFunction(() => document.querySelector('#f-title')?.value === 'Marwyn, the Nurturer');
  assert.equal(await title.inputValue(), 'Marwyn, the Nurturer');
  const saved = await submit(page, '/api/decks', () => page.locator('button.bar-save').click());
  const expectedId = (space === 'home' ? '' : space + '/') + 'commander/marwyn-the-nurturer';
  assert.equal(saved.id, expectedId);
  const idea = await readDeck(review, context, saved.id);
  assert.equal(idea.summary.status, 'idea');
  assert.deepEqual(idea.sections.Commander.map(row => [row.name, row.qty]), [['Marwyn, the Nurturer', 1]]);
  assert.deepEqual((await readStock(review, context, space)).rows, stock.rows);
  return saved.id;
}

async function startIdea(review, context, page, space) {
  const initialStock = await readStock(review, context, space);
  const bookmark = space === 'home' ? '#/matchups?open=precon' : '#/library?open=precon';
  await open(review, page, bookmark);
  const picker = page.getByRole('dialog', {name: 'Use a published precon list'});
  await picker.getByRole('button', {name: 'Cancel', exact: true}).click();
  await picker.waitFor({state: 'hidden'});
  await page.getByText('Other ways to start', {exact: true}).click();
  assert.equal(await page.getByRole('button', {name: 'Try a precon', exact: true}).count(), 0);
  const ownedLink = await page.getByRole('link', {name: 'I own this precon'}).getAttribute('href');
  await page.getByRole('button', {name: 'Use a published precon list', exact: true}).click();
  const selected = picker.getByRole('button', {name: new RegExp(TITLE)});
  await selected.click();
  await picker.waitFor({state: 'hidden'});
  assert.equal(await page.locator('#f-title').inputValue(), TITLE);
  const expectedId = (space === 'home' ? '' : space + '/') + 'casual/woodland-study';
  await page.waitForFunction(() => document.querySelector('.check-summary')?.textContent.includes('No blocking list problems.'));
  const saved = await submit(page, '/api/decks', () => page.locator('button.bar-save').click());
  assert.equal(saved.id, expectedId);
  const idea = await readDeck(review, context, saved.id);
  assert.equal(idea.summary.status, 'idea');
  assert(!idea.summary.trial);
  assert.deepEqual(idea.sections.Deck.map(row => [row.name, row.qty]).sort(),
    [['Elvish Mystic', 4], ['Forest', 52], ['Llanowar Elves', 4]]);
  await page.waitForURL(url => url.hash.startsWith('#/edit?'));
  await open(review, page, '#/deck?id=' + encodeURIComponent(saved.id));
  await page.getByRole('tab', {name: 'Analysis', exact: true}).click();
  await page.locator('.deck-tests > summary').click();
  const tests = page.locator('#sec-gauntlet');
  await tests.getByRole('heading', {name: 'Forge gauntlet', exact: true}).waitFor();
  assert.match(await tests.innerText(), /Popular 60-card decks \(1v1\)/);
  assert.deepEqual((await readStock(review, context, space)).rows, initialStock.rows);

  await open(review, page, ownedLink);
  const sheet = page.getByRole('dialog');
  await sheet.getByRole('button', {name: new RegExp(TITLE)}).click();
  await sheet.locator('.precon-title-note').filter({hasText: saved.id}).waitFor();
  await sheet.locator('.precon-title input').fill('Owned woodland');
  assert.match(await sheet.locator('.precon-summary').innerText(), /8 cards go into/);
  assert.deepEqual((await readStock(review, context, space)).rows, initialStock.rows);
  const intake = await submit(page, '/api/precons/add', () =>
    sheet.getByRole('button', {name: 'Add ' + TITLE, exact: true}).click());
  assert.equal(intake.collection.added.cards, 8);
  assert.equal((await readDeck(review, context, intake.deck.id)).summary.status, 'built');
  const stockAfter = await readStock(review, context, space);
  const quantities = rows => rows.reduce((sum, row) => sum + Number(row.quantity), 0);
  assert.equal(quantities(stockAfter.rows) - quantities(initialStock.rows), 8);
  assert.equal((await readDeck(review, context, saved.id)).summary.status, 'idea');
  return {bookmark, idea: saved.id, owned: intake.deck.id, copies_added: 8};
}

async function earlierResult(page) {
  const tests = page.locator('#sec-gauntlet');
  await tests.getByText('History & earlier lists', {exact: true}).click();
  const receipt = tests.getByText(/^Standard sample.*8 games added/);
  await receipt.click();
  const detail = receipt.locator('..');
  await detail.getByText('Riverbank Patrol', {exact: true}).waitFor();
  assert.match(await detail.innerText(), /Forge fixture-archive/);
  await detail.getByText('View tested list', {exact: true}).click();
  await detail.getByText('52 Forest', {exact: true}).waitFor();
  const listId = (await detail.innerText()).match(/List ID ([a-f0-9]{64})/);
  assert(listId, 'The saved test must identify its list');
  return listId[1];
}

async function viewLegacy(review, context, page, editable) {
  const before = await readDeck(review, context, LEGACY);
  assert.equal(before.summary.trial, FILE);
  await open(review, page, '#/deck?id=' + LEGACY);
  await page.getByRole('heading', {name: 'Saved precon trial'}).waitFor();
  const keep = page.getByRole('button', {name: KEEP, exact: true});
  assert.equal(await keep.count(), editable ? 1 : 0);
  await page.locator('[aria-labelledby="h-overview-trial"]').getByRole('link', {name: 'Analysis'}).click();
  const originalList = await earlierResult(page);
  if (!editable) {
    return originalList;
  }
  await page.getByRole('tab', {name: 'Cards', exact: true}).click();
  await keep.waitFor();
  const initialStock = await readStock(review, context, 'home');
  await keep.click();
  await page.getByRole('dialog').getByRole('button', {name: 'Cancel', exact: true}).click();
  assert.equal((await readDeck(review, context, LEGACY)).summary.trial, FILE);
  await keep.click();
  await submit(page, '/api/precons/trial/keep', () =>
    page.getByRole('dialog').getByRole('button', {name: KEEP, exact: true}).click());
  await page.getByRole('heading', {name: 'Saved precon trial'}).waitFor({state: 'detached'});
  const after = await readDeck(review, context, LEGACY);
  assert(!after.summary.trial);
  assert.equal(after.summary.id, LEGACY);
  assert.equal(after.summary.status, 'idea');
  assert.deepEqual(after.sections, before.sections);
  assert.deepEqual((await readStock(review, context, 'home')).rows, initialStock.rows);
  await open(review, page, '#/deck?id=' + LEGACY + '&tab=analysis&part=gauntlet');
  assert.equal(await earlierResult(page), originalList);
  return originalList;
}

run('precon-ideas', async review => {
  const report = review.report;
  report.page_errors = [];
  report.http_errors = [];
  report.spaces = {};
  // View the published legacy deck as a personal collector before the owner converts it.
  for (const [profile, space] of [['user2', 'user2'], ['matt', 'home']]) {
    review.select(profile);
    const context = await review.context(space === 'home' ? {width: 1280, height: 920}
      : {width: 393, height: 852, coarse: true});
    const page = await context.newPage();
    page.setDefaultTimeout(9000);
    review.observe(page, report.page_errors, report.http_errors);
    const retired = [];
    const precons = [];
    page.on('request', request => {
      const path = new URL(request.url()).pathname;
      if (path === '/api/precons/trial') retired.push(request.method());
      if (path.startsWith('/api/precons/')) precons.push(path);
    });
    try {
      report.spaces[space] = await startIdea(review, context, page, space);
      assert.deepEqual(precons, ['/api/precons/list', '/api/precons/preview', '/api/precons/add']);
      report.spaces[space].discovery_idea = await discoverIdea(review, context, page, space);
      report.spaces[space].commander_idea = await discoverCommanderIdea(review, context, page, space);
      report.spaces[space].legacy_tested_list = await viewLegacy(review, context, page, space === 'home');
      assert.deepEqual(retired, []);
      assert.deepEqual(report.page_errors, []);
      assert.deepEqual(report.http_errors, []);
    } catch (error) {
      const sheet = page.locator('dialog[open]').last();
      report.stage = {space, url: new URL(page.url()).hash,
        text: (await (await sheet.count() ? sheet : page.locator('#main')).innerText()).slice(-3000)};
      throw error;
    } finally {
      await context.close();
    }
  }
  assert.equal(report.spaces.home.legacy_tested_list, report.spaces.user2.legacy_tested_list);
});
