'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');
const {deckBenchmark} = require('./deck-benchmark.js');

const HOME = 'commander/woodland-council';
const PERSONAL = 'user2/commander/woodland-study';
const SIZE = {width: 1440, height: 960};

async function post(page, endpoint, action) {
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === endpoint && r.request().method() === 'POST'),
    action(),
  ]);
  const answer = await response.json();
  assert(response.ok(), endpoint + ' ' + response.status() + ' ' + JSON.stringify(answer)
    + ' submitted fields ' + JSON.stringify(response.request().postDataJSON().fields || {}));
  return answer;
}

function open(review, page, route) {
  return page.goto(review.pageUrl(route), {waitUntil: 'domcontentloaded'});
}

function readDeck(review, context, id) {
  return review.readFixture(context, '/api/deck?id=' + encodeURIComponent(id) + '&omit=matchups');
}

function box(deck) {
  assert.equal(deck.summary.status, 'built');
  assert.equal(deck.assembled.main_count, 100);
  assert.deepEqual(deck.printings_in_box.stale, []);
  return {
    held: deck.printings_in_box.cards.map(({name, held}) => [name, held]),
    printings: deck.printings_in_box.recorded,
  };
}

function listText(sections) {
  return ['Commander', 'Deck'].map(section => [section, ...sections[section].map(row =>
    row.qty + ' ' + row.name + (row.set ? ' (' + row.set.toUpperCase() + ') ' + row.number : ''))].join('\n')).join('\n\n');
}

async function archives(review, page, owner, editBookmark = false) {
  await open(review, page, '#/' + (editBookmark ? 'edit' : 'deck') + '?id=' + HOME + '&v=owned');
  const old = page.locator('#sec-legacy[open]');
  await old.waitFor();
  assert.match(await old.innerText(), /1 Opt/);
  assert.match(await old.innerText(), /98 Forest/);
  assert((await old.innerText()).includes('Use Opt while looking for a spare Harmonize.'));
  const privateNote = 'The spare is under the green divider.';
  const table = page.locator('details').filter({has: page.getByText('Archived availability table', {exact: true})});
  if (owner) {
    assert((await old.innerText()).includes(privateNote));
    await table.locator('summary').click();
    const saved = await table.locator('pre').innerText();
    for (const words of ['2000-01-15', '1.25', 'Check the green divider.']) assert(saved.includes(words));
    return saved;
  }
  assert.equal(await table.count(), 0);
  assert(!(await old.innerText()).includes(privateNote));
  assert.equal(await page.locator('#sec-owned').count(), 0);
}

async function addPersonalCopy(review, page, context, before) {
  const edit = () => review.readFixture(context, '/api/deck/edit?id=' + encodeURIComponent(PERSONAL));
  const revision = (await edit()).sha256;
  assert.match(revision, /^[0-9a-f]{64}$/);
  const banner = page.locator('.deck-avail');
  assert((await banner.innerText()).includes(before.owned.totals.missing + ' missing from recorded copies'));
  await open(review, page, '#/collection?space=user2');
  await page.getByRole('button', {name: 'Add cards', exact: true}).click();
  await page.getByRole('button', {name: 'Enter one', exact: true}).click();
  const sheet = page.locator('dialog[open]');
  await sheet.getByLabel('Card name', {exact: true}).fill('Harmonize');
  await sheet.getByRole('button', {name: 'Find its printings'}).click();
  await post(page, '/api/collection/save', () => sheet.getByRole('button', {name: 'Add', exact: true}).click());
  await open(review, page, '#/deck?id=' + PERSONAL);
  const after = await readDeck(review, context, PERSONAL);
  const card = after.owned.rows.find(row => row.name === 'Harmonize');
  assert.equal(card.owned, 1);
  assert.equal(card.missing, 0);
  assert.equal(after.owned.totals.missing, before.owned.totals.missing - 1);
  assert((await banner.innerText()).includes(after.owned.totals.missing + ' missing from recorded copies'));
  assert.equal((await edit()).sha256, revision);
  assert.equal(await page.getByRole('button', {name: /update.*table|refresh.*table/i}).count(), 0);
  return after.owned.totals.missing;
}

async function personalImport(review, page, text) {
  await open(review, page, '#/new?space=user2&kind=commander');
  await page.locator('#f-title').fill('Woodland study');
  await page.getByRole('button', {name: 'Import a list', exact: true}).click();
  const sheet = page.locator('dialog[open]');
  await sheet.locator('#paste-text').fill(text);
  const parsed = await post(page, '/api/decklist/parse', () => sheet.getByRole('button', {name: 'Check the list'}).click());
  assert.deepEqual(parsed.unknown, []);
  assert.deepEqual(parsed.errors, []);
  await sheet.getByRole('button', {name: 'Add 100 cards', exact: true}).click();
  await page.getByRole('button', {name: 'More ways to save'}).click();
  const saved = await post(page, '/api/decks', () => page.getByText('Create & view deck', {exact: true}).click());
  assert.equal(saved.id, PERSONAL);
}

async function collectionAndVisits(review, page, space) {
  await open(review, page, '#/collection?space=' + space);
  await page.getByRole('button', {name:'Manage collection', exact:true}).click();
  const menu = page.getByRole('menu');
  await menu.getByRole('menuitem', {name:'Download collection (CSV)', exact:true}).waitFor();
  assert.equal(await menu.getByRole('menuitem', {name:/trade|loan/i}).count(), 0);
  await page.keyboard.press('Escape');
  await page.getByRole('button', {name:'Add cards', exact:true}).click();
  await page.getByRole('button', {name:'Scan', exact:true}).click();
  await page.getByRole('dialog').getByRole('button', {name:'Find its printings'}).waitFor();
  await page.getByRole('button', {name:'Cancel', exact:true}).click();

  await open(review, page, '#/settings?part=people');
  if (space === 'home') {
    const panel = page.getByRole('region', {name:'Visits', exact:true});
    await panel.getByText('Not seen yet', {exact:true}).waitFor();
    return {collection_scan:true, visit_report:true};
  }
  await page.getByText(/Administration is for admins/).waitFor();
  assert.equal(await page.getByRole('heading', {name:'Visits', exact:true}).count(), 0);
  return {collection_scan:true, visit_report:false};
}

async function consideringMove(review, page, context) {
  const id = 'casual/river-research';
  const save = () => post(page, '/api/deck/save', () =>
    page.getByRole('button', {name:/^Save(?: \(unsaved changes\))?$/}).click());
  await open(review, page, '#/deck?id=' + id);
  await page.getByRole('link', {name:'Add a card to consider…'}).click();
  const sheet = page.getByRole('dialog', {name:'Add a card to consider'});
  await sheet.getByLabel('Card name').fill('Opt');
  await sheet.getByRole('button', {name:'Add', exact:true}).click();
  await save();
  const before = await readDeck(review, context, id);
  assert.equal(before.sections.Deck.reduce((n, card) => n + card.qty, 0), 60);
  assert.deepEqual(before.considering.lines.map(card => card.name), ['Opt']);
  await open(review, page, '#/deck?id=' + id);
  const choices = page.getByRole('region', {name:'Considering', exact:true});
  await choices.getByRole('link', {name:'Edit Considering'}).waitFor();
  assert.equal(await choices.getByRole('button', {name:/suggest a small swap/i}).count(), 0);
  await choices.getByRole('link', {name:'Edit Considering'}).click();
  await page.getByRole('button', {name:'Opt: Move to Planned sideboard', exact:true}).click();
  await page.waitForFunction(() => editor.lists.Sideboard?.some(card => card.name === 'Opt'));
  await save();
  const after = await readDeck(review, context, id);
  assert.deepEqual(after.sections.Deck, before.sections.Deck);
  assert.deepEqual(after.considering.lines, []);
  assert.equal(after.sections.Sideboard.find(card => card.name === 'Opt').qty, 1);
  return {from:'Considering', to:'Sideboard', card:'Opt'};
}

async function analysis(review, page, profile) {
  const tabs = page.getByRole('tablist').filter({has: page.getByRole('tab', {name: 'Analysis', exact: true})});
  const cards = tabs.getByRole('tab', {name: 'Cards', exact: true});
  await cards.waitFor();
  assert.deepEqual(await tabs.getByRole('tab').allTextContents(), ['Cards', 'Analysis']);
  assert.equal(await cards.getAttribute('aria-selected'), 'true');
  await tabs.getByRole('tab', {name: 'Analysis', exact: true}).click();
  const stats = page.locator('#sec-stats');
  const verdicts = await stats.locator('.verdict-strip').innerText();
  assert.match(verdicts, /Deck rules/);
  assert.match(verdicts, /Average mana value/);
  assert.match(verdicts, /Colour sources/);
  const readings = {verdicts};
  for (const id of ['h-curve', 'h-lands', 'h-colours', 'h-types']) {
    readings[id] = await stats.locator('[aria-labelledby="' + id + '"]').innerText();
    assert.match(readings[id], /\d/, 'Expected an actual measurement for ' + id);
  }
  const rules = stats.locator('[aria-labelledby="h-commander"]');
  readings.rules = await rules.locator('p').first().innerText();
  readings.bracket = await rules.locator('.formula').innerText();
  assert.match(readings.bracket, /Minimum bracket/);
  readings.opening_lands = await stats.locator('.opening-lands').innerText();
  assert.match(readings.opening_lands, /%/);
  await stats.locator('summary').filter({hasText: /^Chance to draw$/}).click();
  const odds = stats.locator('[aria-labelledby="h-odds"]');
  await odds.getByRole('checkbox', {name: /Harmonize/}).check();
  await odds.getByRole('button', {name: 'On the play', exact: true}).click();
  await odds.getByRole('spinbutton').fill('1');
  readings.opening_draw = await odds.locator('.odds-result').innerText();
  assert.match(readings.opening_draw, /7\.1%/);
  const pool = stats.locator('.role-pool-part');
  await pool.locator('summary').click();
  await pool.getByRole('heading', {name: 'Ramp', exact: true}).waitFor();
  if (profile === 'home') {
    const alternative = pool.getByRole('listitem').filter({hasText: 'Synthetic spare Elf'});
    assert.match(await alternative.innerText(), /1 free now/);
  } else {
    assert.match(await pool.innerText(), /No copies free now/);
    assert.equal(await pool.getByText('Synthetic spare Elf').count(), 0);
  }
  await pool.locator('summary').click();
  await stats.locator('.verdict-strip').scrollIntoViewIfNeeded();
  await page.screenshot({path: path.join(review.out, profile + '-analysis.png')});
  await cards.click();
  return readings;
}

async function compare(page, {keepIdea = false, testBaseline} = {}) {
  await page.getByRole('button', {name: 'Compare lists', exact: true}).click();
  const sheet = page.getByRole('dialog', {name: 'Saved list and proposed edit'});
  const table = sheet.getByRole('table');
  await table.waitFor();
  assert.deepEqual(await table.getByRole('columnheader').allTextContents(), ['Section', 'Card', 'Saved list', 'Proposed edit']);
  const values = {};
  for (const name of ['Harmonize', 'Forest']) {
    const row = table.getByRole('row').filter({hasText: name});
    const cells = await row.getByRole('cell').allTextContents();
    values[name] = cells.slice(-2).map(text => Number.parseInt(text, 10));
  }
  assert.deepEqual(values, {Harmonize: [1, 0], Forest: [92, 93]});
  if (keepIdea) {
    await sheet.getByRole('button', {name: 'Keep as separate idea'}).click();
    const create = page.getByRole('dialog', {name: 'Keep as separate idea'});
    await create.getByRole('textbox', {name: 'Deck title'}).fill('Woodland variation');
    const idea = await post(page, '/api/decks', () => create.getByRole('button', {name: 'Create idea'}).click());
    assert.equal(idea.id, 'commander/woodland-variation');
    const saved = page.getByRole('dialog', {name: 'Separate idea saved'});
    const link = await saved.getByRole('link', {name: 'Woodland variation'}).getAttribute('href');
    assert.equal(new URLSearchParams(link.split('?')[1]).get('id'), idea.id);
    await saved.getByRole('button', {name: 'Keep editing'}).click();
  } else if (testBaseline) {
    let estimates = 0, starts = 0;
    await page.route('**/api/variant/estimate?*', route => {
      const params = new URL(route.request().url()).searchParams;
      assert.equal(params.get('id'), HOME);
      assert.equal(params.get('against'), 'gauntlet');
      estimates++;
      return route.fulfill({json: {against:'gauntlet', available:true, opponents:2, default:'quick'}});
    });
    await page.route('**/api/variant/run', route => {
      const {id, version, against, profile, expected_card_sha, mode, list} = route.request().postDataJSON();
      assert.deepEqual({id, version, against, profile, expected_card_sha, mode},
        {id:HOME, version:'target', against:'gauntlet', profile:'matt', expected_card_sha:testBaseline, mode:'quick'});
      assert.equal(list.Deck.find(row => row.name === 'Forest').qty, 93);
      assert.equal(list.Deck.some(row => row.name === 'Harmonize'), false);
      assert.equal([...list.Commander, ...list.Deck].reduce((sum,row) => sum + row.qty, 0), 100);
      starts++;
      return route.fulfill({status:202, json:{test:{test:'a'.repeat(64)}}});
    });
    await sheet.getByRole('button', {name:'Test this change'}).click();
    const test = page.getByRole('dialog', {name:'Simulate this change'});
    await test.getByText(/same 1v1 games against 2 decks/).waitFor();
    assert.equal(estimates, 1);
    assert.equal(starts, 0);
    await test.getByRole('button', {name:'Start', exact:true}).click();
    await test.getByRole('button', {name:'See the test'}).waitFor();
    assert.equal(starts, 1);
    await test.getByRole('button', {name:'Keep editing'}).click();
  } else {
    await sheet.getByRole('button', {name: 'Keep editing'}).click();
  }
  return values;
}

run('deck-evaluation', async review => {
  const report = review.report;
  report.page_errors = [];
  report.http_errors = [];
  const session = async profile => {
    review.select(profile);
    const context = await review.context(SIZE);
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    review.observe(page, report.page_errors, report.http_errors);
    return {context, page};
  };

  let {context, page} = await session('matt');
  try {
    const home = await readDeck(review, context, HOME);
    const packed = box(home);
    assert.equal(home.owned.totals.missing, 0);
    assert(packed.held.some(([name, copies]) => name === 'Harmonize' && copies === 1));
    assert(packed.printings.some(row => row.name === 'Harmonize' && row.quantity === 1));
    const sourceList = listText(home.sections);
    const table = await archives(review, page, true, true);
    report.home_collection = await collectionAndVisits(review, page, 'home');
    report.manual_move = await consideringMove(review, page, context);

    await context.close();
    ({context, page} = await session('user2'));
    await personalImport(review, page, sourceList);
    const imported = await readDeck(review, context, PERSONAL);
    assert.equal(imported.owned.totals.missing, packed.held.length);
    assert.equal(imported.owned.rows.every(row => row.owned === 0), true);
    assert.equal(listText(imported.sections), sourceList);
    report.first_personal_test = await deckBenchmark(review, context, PERSONAL, 'user2');
    const emptyFindings = await analysis(review, page, 'personal');
    report.personal_missing_after_add = await addPersonalCopy(review, page, context, imported);
    await archives(review, page, false);
    report.personal_collection = await collectionAndVisits(review, page, 'user2');

    await context.close();
    ({context, page} = await session('matt'));
    await open(review, page, '#/deck?id=' + HOME);
    const homeFindings = await analysis(review, page, 'home');
    report.home_test = await deckBenchmark(review, context, HOME, 'matt');
    assert.deepEqual(emptyFindings, homeFindings);
    report.identical_findings = homeFindings;
    await page.getByRole('link', {name: 'Edit cards', exact: true}).click();
    assert.equal(await page.getByRole('button', {name: /alternative list|owned-only version/i}).count(), 0);
    await page.getByRole('button', {name: 'Remove Harmonize', exact: true}).click();
    await page.getByRole('button', {name: 'One more Forest', exact: true}).click();
    report.proposed = await compare(page, {testBaseline:report.home_test.tested_list});
    await page.getByRole('button', {name: 'More ways to save'}).click();
    await post(page, '/api/deck/draft', () => page.getByText('Save draft for later', {exact: true}).click());
    const unchanged = await readDeck(review, context, HOME);
    assert.equal(listText(unchanged.sections), sourceList);
    assert.deepEqual(box(unchanged), packed);

    await context.close();
    ({context, page} = await session('matt'));
    await open(review, page, '#/deck?id=' + HOME);
    await page.getByRole('link', {name: 'Edit cards', exact: true}).click();
    await page.getByRole('button', {name: 'Resume it', exact: true}).click();
    await page.getByRole('heading', {name: 'You picked up the draft kept for later'}).waitFor();
    assert.deepEqual(await compare(page, {keepIdea:true}), report.proposed);
    const idea = await readDeck(review, context, 'commander/woodland-variation');
    assert.equal(idea.summary.status, 'idea');
    assert.equal(idea.sections.Deck.find(row => row.name === 'Forest').qty, 93);
    assert.equal(idea.sections.Deck.some(row => row.name === 'Harmonize'), false);
    assert.deepEqual(box(await readDeck(review, context, HOME)), packed);
    await post(page, '/api/deck/save', () => page.getByRole('button', {name: /^Save(?: \(unsaved changes\))?$/}).click());
    const changed = await readDeck(review, context, HOME);
    assert.equal(changed.sections.Deck.find(row => row.name === 'Forest').qty, 93);
    assert.equal(changed.sections.Deck.some(row => row.name === 'Harmonize'), false);
    assert.equal(listText(idea.sections), listText(changed.sections));
    assert.equal(changed.assembled.changed, true);
    assert.deepEqual(box(changed), packed);
    assert.equal(await archives(review, page, true), table);
    report.unchanged_box = packed;
    assert.deepEqual(report.page_errors, []);
    assert.deepEqual(report.http_errors, []);
  } catch (error) {
    const sheet = page.locator('dialog[open]');
    report.stage = (await (await sheet.count() ? sheet : page.locator('#main')).innerText()).slice(-3000);
    throw error;
  } finally {
    await context.close();
  }
});
