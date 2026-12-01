'use strict';
// Phone interactions on the disposable fixture with a render-only packing checklist.
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');
const {adaptChecklist} = require('./checklist-adapter.js');

const COMMANDER = 'commander/woodland-council';

async function capture(review, page, result, name, anchor) {
  if (anchor) await anchor.evaluate(node => {
    const clearance = node.closest('#sec-cards') ? 120 : 72;
    window.scrollTo(0, scrollY + node.getBoundingClientRect().top - clearance);
  });
  const bounds = await page.evaluate(() => ({
    width: document.documentElement.clientWidth, documentWidth: document.documentElement.scrollWidth,
    rootFont: getComputedStyle(document.documentElement).fontSize,
  }));
  assert.equal(bounds.width, result.spec.width, 'Layout viewport expanded');
  assert(bounds.documentWidth <= bounds.width + 1, 'Document overflow: ' + JSON.stringify(bounds));
  const file = name + '-' + result.spec.width + '-' + result.spec.theme + (result.spec.large ? '-root200' : '') + '.png';
  await page.screenshot({path: path.join(review.out, file), animations: 'disabled'});
  result.captures.push({file, ...bounds});
}

async function navigate(review, page, spec, hash) {
  await page.goto(review.pageUrl(hash, spec.theme), {waitUntil: 'domcontentloaded'});
  await page.evaluate(async large => {
    await document.fonts.ready;
    if (large) document.documentElement.style.fontSize = '200%';
  }, spec.large);
}

async function deckCards(review, page, result) {
  // Use the public deck/private inventory fixture unchanged for the visitor's view.
  const hidden = result.spec.workflow === 'private-inventory';
  const route = '/#/deck?id=' + COMMANDER + '&tab=cards&filter=missing';
  let lookups = 0;
  if (hidden) {
    page.on('request', req => { if (new URL(req.url()).pathname === '/api/deck/swaps') lookups++; });
    await navigate(review, page, result.spec, route);
    const rows = page.locator('#sec-cards .card-row');
    await rows.first().waitFor();
    assert(await rows.count() > 1, 'Public list is unreadable');
    assert.equal(await page.locator('.deck-card-substitutes, .deck-filter button:has-text("Missing"), .deck-swap-status').count(), 0);
    assert.equal(lookups, 0, 'Private inventory caused a substitutes request');
    await capture(review, page, result, 'public-deck-private-inventory', rows.first());
    return;
  }

  const deck = await review.readFixture(page.context(), '/api/deck?id=' + COMMANDER + '&omit=matchups');
  const line = name => deck.sections.Deck.find(row => row.name === name);
  const spell = line('Harmonize'), creature = line('Reclamation Sage');
  const candidates = [line('Llanowar Visionary'), line('Beast Whisperer')];
  const commander = deck.sections.Commander[0];
  deck.sections = {Commander: [commander], Deck: [creature, spell], Sideboard: [{...spell, number: '99'}]};
  creature.card = {...creature.card, img: null, img_small: null};
  deck.owned.rows = [commander, creature, spell].map(row => ({
    name: row.name, need: row === spell ? 2 : 1, missing: row === spell ? 2 : 1,
    owned: 0, available: 0, on_the_way: 0, on_the_way_from: [], in_use_elsewhere: [],
    labels: {on_the_way: [], in_use: []}, aud_each: null,
  }));
  deck.owned.totals = {cards: 3, need: 4, missing: 4, aud_missing: 0, unpriced: []};
  deck.owned.conflicts = [];
  await page.route('**/api/deck?*', route => route.fulfill({json: deck}));
  await page.route('**/api/deck/swaps?*', route => {
    lookups++;
    return route.fulfill({json: {cards: [
      {name: spell.name, missing: 2, list_missing: 1, type: 'sorcery', colours: ['G'], mv: 4, more: 0,
        candidates: candidates.map((row, i) => ({...row, free: 1, here: 1 - i, note: {text: 'Synthetic card draw.'}}))},
      {name: creature.name, missing: 1, list_missing: 1, candidates: [], more: 0},
    ]}});
  });
  await navigate(review, page, result.spec, route);
  const rows = page.locator('#sec-cards .card-list li');
  const first = rows.filter({has: page.locator('.card-row small', {hasText: /SFT 9$/})}).filter({hasText: spell.name});
  const candidatesButton = first.getByRole('button', {name: '2 substitutes for Harmonize'});
  await candidatesButton.waitFor();
  await page.waitForFunction(() => document.activeElement?.id === 'sec-cards');
  const firstName = await rows.first().locator('.name').boundingBox();
  const stickyTabs = await page.locator('.deck-tabs').boundingBox();
  const bottomBar = await page.locator('#tabbar').boundingBox();
  assert(firstName && stickyTabs && firstName.y >= stickyTabs.y + stickyTabs.height - 1 &&
    firstName.y + firstName.height <= (bottomBar?.y ?? result.spec.height), 'The linked card list starts out of view');
  assert.equal(await rows.count(), 4, 'Filtered list lost a section or repeated a missing card');
  assert.equal(await rows.filter({hasText: 'Harmonize'}).count(), 2, 'Same card in two sections lost its printing line');
  assert.match(await rows.filter({hasText: 'SFT 99'}).innerText(), /Harmonize/);
  assert.match(await rows.filter({hasText: commander.name}).innerText(), /Commander.*cannot substitute/i);
  const noMatch = rows.filter({hasText: creature.name});
  assert.match(await noMatch.innerText(), /no close substitute/i);
  assert.equal(await noMatch.locator('.thumb-missing').count(), 1);
  const viewer = first.locator('.card-row');
  if (result.spec.width === 393) {
    const lines = await viewer.locator('.name').evaluate(name => {
      const range = document.createRange();
      range.selectNodeContents(name.firstChild);
      return range.getClientRects().length;
    });
    assert.equal(lines, 1, 'Substitutes forced an ordinary card name to break mid-word');
  }
  const thumb = viewer.locator('img.thumb');
  await thumb.scrollIntoViewIfNeeded();
  await thumb.evaluate(async image => {
    await image.decode();
    if (getComputedStyle(image).filter.includes('grayscale')) throw new Error('Missing card art lost its colour');
  });
  const [a, b] = await Promise.all([viewer.boundingBox(), candidatesButton.boundingBox()]);
  assert(a && b && [a, b].every(box => box.width >= 44 && box.height >= 44), 'Missing card targets under 44px');
  assert(a.x + a.width <= b.x + 1 || a.y + a.height <= b.y + 1 ||
    b.x + b.width <= a.x + 1 || b.y + b.height <= a.y + 1, 'Viewer and substitute targets overlap');
  await capture(review, page, result, 'missing-cards', rows.first());
  await viewer.click();
  await page.locator('dialog.viewer[open] #viewer-title').getByText(spell.name).waitFor();
  await page.keyboard.press('Escape');
  await candidatesButton.click();
  const sheet = page.locator('dialog.swap-sheet[open]');
  await sheet.getByRole('heading', {name: 'Substitute cards for Harmonize'}).waitFor();
  assert.match(await sheet.innerText(), /1 free/);
  assert.match(await sheet.innerText(), /1 on the way/);
  const propose = sheet.getByRole('link', {name: 'Propose a substitute'});
  assert.equal(new URLSearchParams((await propose.getAttribute('href')).split('?')[1]).get('v'), 'target');
  await capture(review, page, result, 'substitute-choice');
  await page.keyboard.press('Escape');
  await rows.filter({hasText: 'SFT 99'}).getByRole('button', {name: '2 substitutes for Harmonize'}).click();
  const edit = await sheet.locator('a[href*="swap="]').getAttribute('href');
  assert.equal(new URLSearchParams(edit.split('?')[1]).get('swapSection'), 'Sideboard');
  await page.keyboard.press('Escape');
  assert.equal(lookups, 1);
}

async function packing(review, page, result) {
  let selected, previews = 0;
  await page.route('**/api/assembly/preview', async route => {
    // The fixture's read-only preselected GET computes the same plan as a single-deck preview.
    assert.equal(route.request().method(), 'POST');
    const body = route.request().postDataJSON();
    assert.deepEqual(body.decks, [{id: selected, version: 'target'}]);
    previews++;
    const url = new URL('/api/assembly', review.origin);
    url.searchParams.set('deck', selected);
    const response = await page.context().request.get(url.href, {maxRedirects: 0});
    assert(response.ok(), 'Synthetic preselected plan could not be read');
    return route.fulfill({json: await response.json()});
  });
  await adaptChecklist(page, checklist => {
    assert(!(checklist?.ticks || []).length, 'Review tried to change a packing tick');
  });
  await navigate(review, page, result.spec, '/#/assembly');
  const choose = page.getByRole('button', {name: 'Choose decks', exact: true});
  await choose.waitFor();
  assert.equal(await page.locator('.pack-page button[aria-haspopup=dialog]:visible').count(), 1);
  await capture(review, page, result, 'empty-plan');
  await choose.click();
  const dialog = page.locator('dialog.pack-decks-sheet[open]');
  const checkbox = dialog.locator('input[type=checkbox][data-pack-control=choose]:visible').first();
  selected = await checkbox.getAttribute('data-pack-id');
  const title = await checkbox.locator('..').innerText();
  await checkbox.check();
  await dialog.locator('.pack-chooser-dismiss').click();
  await page.locator('.pack-deck').first().waitFor();
  assert.equal(previews, 1);
  assert((await page.locator('.pack-selected-names').innerText()).includes(title.trim()));
  await page.getByRole('button', {name: 'Change decks', exact: true}).click();
  assert(await dialog.locator('[data-pack-control=choose]:checked').isChecked());
  await dialog.locator('.pack-chooser-dismiss').click();
  await dialog.waitFor({state: 'hidden'});
  const empty = await page.context().newPage();
  review.observe(empty, result.page_errors, result.http_errors);
  await adaptChecklist(empty);
  await empty.route('**/api/assembly?*', route => route.fulfill({json: {
    choices: [], decks: [], selections: [], ready: true, warnings: [], rows: [], totals: {},
  }}));
  await navigate(review, empty, result.spec, '/#/assembly');
  await empty.getByRole('link', {name: 'Go to the library', exact: true}).waitFor();
  assert.equal(await empty.locator('.pack-chooser-launcher:visible').count(), 0);
}

async function simulations(review, page, result) {
  const board = structuredClone(require('./data/board-commander.json'));
  const original = board.rows[0];
  original.deck.id = COMMANDER;
  const noResult = state => ({...original, state, overall: null, of: 20, played: 0, games: 0,
    deck: {...original.deck, id: 'commander/synthetic-' + state, title: 'Synthetic ' + state},
    before: null, older: null, notes: [], updated: null});
  board.rows.push(noResult('untested'), {...noResult('done'), played: 1, games: 12});
  await page.route('**/api/gauntlet/board?*', route => route.fulfill({json: board}));
  await page.route('**/api/gauntlet?*', route => route.fulfill({json: {
    deck: original.deck, is_standard: true, sample: {decks: 20}, default_budget: 'fixed:100',
    budgets: {'fixed:100': {new_games: 200, minutes: [3, 5]}},
  }}));
  await navigate(review, page, result.spec, '/#/matchups?view=popular');
  const tested = page.locator('.gb-row[data-deck="' + COMMANDER + '"]');
  await tested.waitFor();
  assert.match(await tested.innerText(), /average win rate/i);
  assert.match(await tested.innerText(), /estimated range/i);
  assert(!/95%/.test(await tested.innerText()), 'Confidence level repeated as a row figure');
  const help = page.locator('.gb-help');
  await help.locator('summary').click();
  await help.getByText(/95% confidence interval/).waitFor();
  await help.locator('summary').click();
  assert.match(await page.locator('.gb-row[data-state=partial]').innerText(), /partly tested/i);
  assert.match(await page.locator('.gb-row[data-state=stale_list]').innerText(), /earlier|previous|before|older|changed/i);
  assert.equal(await page.locator('.gb-row[data-state=unreadable] .gb-actions button').count(), 0);
  const untested = page.locator('.gb-row[data-state=untested]');
  assert.match(await untested.innerText(), /Untested/);
  assert.match(await untested.locator('.gb-actions button').innerText(), /Test deck/);
  assert.equal(await untested.locator('.gb-art img').count(), 0, 'Unlisted deck loaded another deck’s art');
  assert(await untested.locator('.gb-art').isVisible(), 'Missing authorised art has no identity fallback');
  assert.match(await page.locator('.gb-row[data-deck="commander/synthetic-done"]').innerText(), /no usable win rate/i);
  await capture(review, page, result, 'popular-decks', tested);
  result.board = await page.locator('.gb-row').evaluateAll(rows => rows.map(row => ({
    title: row.querySelector('.gb-title').innerText, state: row.dataset.state,
    height: Math.round(row.getBoundingClientRect().height),
    top: Math.round(row.getBoundingClientRect().top),
  })));
  await tested.locator('.gb-actions button').click();
  const estimate = page.locator('dialog[open]');
  await estimate.getByText(/200 new games/).waitFor();
  await estimate.getByRole('button', {name: 'Cancel'}).click();
  assert.equal(await page.locator('dialog[open]').count(), 0);
}

async function historyDownload(review, page, result) {
  const member = result.spec.workflow === 'member-history';
  // A bookmarked game launcher should also lead the returning player to their archive.
  await navigate(review, page, result.spec, member ? '/#/help' : '/#/play?id=' + COMMANDER + '&action=start');
  await page.waitForURL(url => url.hash === '#/help');
  const button = page.getByRole('button', {name: 'Download game history (JSON)', exact: true});
  await button.waitFor();
  assert.equal(await page.locator('a[href^="#/play"]').count(), 0);
  const [file] = await Promise.all([page.waitForEvent('download'), button.click()]);
  assert.equal(file.suggestedFilename(), 'decklab-game-history.json');
  const chunks = [];
  for await (const chunk of await file.createReadStream()) chunks.push(chunk);
  const archive = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  assert.equal(archive.version, 1);
  assert.deepEqual(archive.warnings, []);
  assert.equal(archive.games.length, 1);
  const [duel] = archive.games;
  assert.equal(duel.id, '00000000000000000000000000000001');
  const ownDeck = member ? 'user2/casual/member-fixture' : COMMANDER;
  assert(duel.sides.some(side => side.id === ownDeck && side.sections));
  assert.equal(duel.notes, member ? '' : 'Fixture game notes');
  if (!member) {
    assert(duel.sides.some(side => side.hidden && !side.sections));
    assert(!JSON.stringify(archive).includes('user2/casual/member-fixture'));
  }
  await capture(review, page, result, 'history-download-' + (member ? 'member' : 'home'), button);

  await navigate(review, page, result.spec, '/#/deck?id=' + COMMANDER);
  await page.getByRole('tab', {name: 'Analysis', exact: true}).click();
  const checks = page.locator('.commander-readiness');
  await checks.waitFor();
  const night = checks.locator('.commander-night');
  if (member) {
    assert.equal(await night.count(), 0, 'Public deck exposed household venue notes');
  } else {
    await night.getByRole('heading', {name: 'Fixture Commander night'}).waitFor();
    const notes = await night.innerText();
    for (const fact of ['Fixture hall', 'Bracket 2', 'Brackets 1–3', 'Discuss optional rules before play.']) {
      assert(notes.includes(fact), 'Commander checks omitted ' + fact);
    }
    await night.getByRole('link', {name: 'Edit venue notes'}).click();
    await page.waitForURL(url => url.hash === '#/settings?part=commander-night');
    const form = page.locator('#commander-night-settings form');
    await form.waitFor();
    assert.equal(await form.locator('#night-venue').inputValue(), 'Fixture hall');
  }
}

run('phone-workflows', async review => {
  review.report.results = [];
  const layouts = [{width: 393, height: 852, theme: 'light'}, {width: 320, height: 700, theme: 'dark'}];
  if (!review.options.smoke) layouts.push({width: 320, height: 700, theme: 'dark', large: true});
  const workflows = {cards: deckCards, 'private-inventory': deckCards, packing, simulations,
    'home-history': historyDownload, 'member-history': historyDownload};
  for (const layout of layouts) for (const [workflow, walk] of Object.entries(workflows)) {
    const spec = {...layout, coarse: true, workflow, acceptDownloads: workflow.endsWith('-history')};
    const result = {spec, status: 'failed', page_errors: [], http_errors: [], captures: []};
    review.select(['private-inventory', 'member-history'].includes(workflow) ? 'user2' : 'matt');
    const context = await review.context(spec);
    try {
      const page = await context.newPage();
      page.setDefaultTimeout(6000);
      review.observe(page, result.page_errors, result.http_errors);
      await walk(review, page, result);
      assert.deepEqual(result.page_errors, []);
      assert(!result.http_errors.some(error => error.category === 'unexpected_http_error'), 'Unexpected HTTP error');
      result.status = 'captured';
    } catch (error) {
      result.error = review.safeText(error.message);
    } finally {
      await context.close();
      review.report.results.push(result);
      review.save();
    }
    review.checkCancelled();
  }
  assert(review.report.results.every(row => row.status === 'captured'), 'Phone workflow walkthrough failed');
});
