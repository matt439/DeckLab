'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const pairTemplate = require('./data/pair.json');

const OPPONENTS = ['River Expedition', 'Lantern Assembly'];
const OFFER = '1'.repeat(32);
const SAMPLE = 'sample:0123456789ab';
const STOP = 'stop:' + '2'.repeat(32);

async function earlierDuel(review, page) {
  await page.unroute('**/api/gauntlet?*');
  const pair = structuredClone(pairTemplate);
  const [owner, opponent] = pair.sides;
  Object.assign(opponent, {id:'casual/river-research',title:'River Research'});
  const current = {...pair.result, key:'c'.repeat(64), sides:structuredClone(pair.sides), format:pair.format};
  owner.current = false;
  owner.version = 'owned';
  const earlier = {...pair.result, key:pair.key, sides:pair.sides, format:pair.format};
  await page.route('**/api/deck?*', async route => {
    const params = new URL(route.request().url()).searchParams;
    if (params.get('id') !== owner.id || params.has('omit')) return route.fallback();
    const response = await route.fetch(), data = await response.json();
    assert(response.ok());
    data.matchups = {running:[], results:[current, earlier], forge:pair.forge};
    return route.fulfill({json:data});
  });
  await page.route('**/api/matchup?*', route => {
    assert.equal(new URL(route.request().url()).searchParams.get('key'), pair.key);
    return route.fulfill({json:pair});
  });
  await page.goto(review.pageUrl('#/deck?id=' + encodeURIComponent(owner.id) + '&tab=analysis&part=matchups'));
  const history = page.locator('.mu-earlier-results');
  await history.locator('summary').click();
  const row = history.getByRole('link', {name:/River Research/});
  assert.match(await row.innerText(), /archived Alternative list/);
  assert.match(await row.innerText(), /800 games/);
  const href = await row.getAttribute('href');
  assert.equal(new URLSearchParams(href.split('?')[1]).get('key'), pair.key);
  await row.click();
  await page.getByRole('heading', {name:/Synthetic home woodland deck.*vs River Research/}).waitFor();
  assert.match(await page.locator('.mu-head').innerText(), /1v1/);
  assert.match(await page.locator('.mu-sides').innerText(), /alternative list/i);
  return href;
}

function benchmark(deck, phase) {
  const completed = phase === 'stopped';
  const opponents = OPPONENTS.map((title, index) => ({
    id: 'gauntlet:precon/' + index, title, source: {kind: 'mtgjson'},
    games: completed ? 12 : 0, rate: completed ? {value: .5, low: .25, high: .75} : null,
  }));
  return {
    deck, format: 'commander', forge: {ready: true}, catalogue: {playable: 2},
    standard: {id: SAMPLE, size: 2, tiers: ['precon']}, is_standard: true,
    sample: {id: SAMPLE, size: 2, decks: 2}, default_budget: 'fixed:100',
    budgets: {'fixed:100': {games: 100, new_games: completed ? 176 : 200}},
    opponents, of: 2, played: completed ? 2 : 0, games: completed ? 24 : 0,
    overall: completed ? {rate: .5, low: .3, high: .7} : null,
    status: completed ? 'done' : phase, notice: completed ? 'Stopped. Finished games were kept.' : null,
    job: phase === 'running' ? {done: 24, total: 200, may_stop: true, stop_handle: STOP, pairs: {}} : null,
  };
}

// Read the actual header controls in DOM order, including their touch targets at enlarged text.
async function headerActions(page, {built, singleRow, touch = false}) {
  const header = page.locator('.deck-head-actions');
  const packingName = built ? 'Review box' : 'Build deck';
  const expected = ['Edit', packingName, 'Test'];
  const links = header.getByRole('link');
  assert.deepEqual(await links.allTextContents(), expected);
  for (const [i, name] of ['Edit cards', packingName, 'Test deck with Forge gauntlet'].entries()) {
    assert.equal(await header.getByRole('link', {name, exact: true}).innerText(), expected[i]);
  }
  assert(await header.getByRole('button', {name: 'More for this deck', exact: true}).isVisible());
  assert.equal(await page.locator('.deck-top > .btn-feature').count(), 0);
  const result = await header.evaluate(root => {
    const controls = Array.from(root.querySelectorAll('a.btn, .menu-button')).map(el => {
      const {x, y, width, height} = el.getBoundingClientRect();
      return {x, y, width, height};
    });
    return {controls, width: document.documentElement.clientWidth, scrollWidth: document.documentElement.scrollWidth};
  });
  assert.equal(result.controls.length, expected.length + 1);
  assert.equal(result.scrollWidth, result.width);
  for (const [i, box] of result.controls.entries()) {
    assert(box.x >= 0 && box.x + box.width <= result.width + 1);
    if (touch) assert(box.width >= 44 && box.height >= 44, 'Phone controls need full tap targets');
    if (!i) continue;
    const previous = result.controls[i - 1];
    const sameRow = Math.abs(box.y + box.height / 2 - previous.y - previous.height / 2) <= 1;
    assert(sameRow ? box.x >= previous.x + previous.width - 1 : !singleRow && box.y >= previous.y + previous.height - 1,
      'Unexpected header wrapping, order or overlap: ' + JSON.stringify(result));
  }
  return result;
}

async function phoneHeader(review, id) {
  const context = await review.context({width: 393, height: 852, coarse: true});
  try {
    const page = await context.newPage();
    review.observe(page, review.report.page_errors, review.report.http_errors);
    await page.goto(review.pageUrl('#/deck?id=' + encodeURIComponent(id)));
    await page.locator('.deck-head-actions .menu-button').waitFor();
    await page.evaluate(() => document.fonts.ready);
    const layouts = [];
    for (const [width, percent] of [[393, 100], [320, 100], [320, 200]]) {
      await page.setViewportSize({width, height: 852});
      await page.evaluate(scale => { document.documentElement.style.fontSize = scale + '%'; }, percent);
      const layout = await headerActions(page, {built: true, singleRow: false, touch: true});
      layouts.push({percent, ...layout});
      await page.locator('.deck-head-actions').scrollIntoViewIfNeeded();
      await page.screenshot({path: path.join(review.out, `deck-actions-${width}-${percent}.png`), animations: 'disabled'});
    }
    const more = page.locator('.deck-head-actions').getByRole('button', {name: 'More for this deck'});
    await more.click();
    await page.getByRole('menuitem', {name: 'Pack or take apart', exact: true}).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await more.getAttribute('aria-expanded'), 'false');
    return layouts;
  } finally {
    await context.close();
  }
}

// The collector's real disposable deck and editor supply the list ID. Only engine activity is intercepted.
async function deckBenchmark(review, context, id, profile) {
  const data = await review.readFixture(context, '/api/deck/edit?id=' + encodeURIComponent(id));
  const deck = {id, version: 'target', card_sha: data.forge_lists.target};
  const frozen = Object.fromEntries(Object.entries(data.lists.target).filter(([zone]) => zone !== 'Sideboard')
    .map(([zone, lines]) => [zone, lines.map(line => [line.qty, line.name])]));
  assert.match(deck.card_sha, /^[a-f0-9]{64}$/);
  const link = '#/deck?id=' + encodeURIComponent(id) + '&tab=analysis&part=gauntlet';
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  review.observe(page, review.report.page_errors, review.report.http_errors);
  const writes = [], retired = [], archive = [];
  let phase = 'none', offer = true;
  try {
    page.on('request', request => {
      const url = new URL(request.url());
      if (url.pathname.startsWith('/api/field') || url.pathname === '/api/gauntlet/board') retired.push(url.pathname);
    });
    await page.route('**/api/gauntlet?*', route => {
      const params = new URL(route.request().url()).searchParams;
      assert.equal(params.get('id'), id);
      assert.equal(params.get('version'), 'target');
      for (const name of ['opponents','size','styles','tiers','commander','sample']) assert(!params.has(name));
      return route.fulfill({json: benchmark(deck, phase)});
    });
    await page.route('**/api/gauntlet/history?*', route => {
      const params = new URL(route.request().url()).searchParams;
      assert.equal(params.get('id'), id);
      if (!params.get('archive')) return route.fulfill({json: {deck: {id, version: 'target'}, format: 'commander',
        state: 'none', sample: {id: SAMPLE, size: 2}, lists: [], steps: [], complete: true, notes: []}});
      archive.push(params.get('archive'));
      if (params.get('archive') === 'samples') return route.fulfill({json: {samples: [{
        sample: SAMPLE, list_sha: deck.card_sha, versions: ['target'], standard: true, current: true,
        when: '2000-01-01T00:00:00Z', games_added: 24, matchups: 2,
      }]}});
      assert.equal(params.get('archive'), SAMPLE);
      assert.equal(params.get('list_sha'), deck.card_sha);
      return route.fulfill({json: {cards: frozen, runs: 1, opponents: benchmark(deck, 'stopped').opponents}});
    });
    for (const action of ['run', 'stop']) {
      await page.route('**/api/gauntlet/' + action, route => {
        assert.equal(route.request().method(), 'POST');
        const expected = {id, profile, version: 'target'};
        if (action === 'run') {
          Object.assign(expected, {expected_card_sha: deck.card_sha, expected_sample: SAMPLE, budget: 'fixed:100'});
          assert.equal(phase, 'none');
          phase = 'running';
        } else {
          expected.stop_handle = STOP;
          assert.equal(phase, 'running');
          phase = 'stopped';
        }
        assert.deepEqual(route.request().postDataJSON(), expected);
        writes.push(action);
        return route.fulfill({json: benchmark(deck, phase)});
      });
    }
    await page.route('**/api/matchups?running=1', route => route.fulfill({json: {
      running: phase === 'running' ? [{key: 'synthetic-standard-run', kind: 'gauntlet', link,
        title: 'Woodland study against outside opponents', status: 'running', done: 24, total: 200, may_stop: true}] : [],
    }}));
    await page.route('**/api/forge/unfinished', route => route.fulfill({json: {available: true, unfinished: offer
      ? [{id: OFFER, kind: 'gauntlet', title: 'Interrupted outside-opponent test', created: '2000-01-01T00:00:00Z',
        may_resume: true, why_not: null, link}] : []}}));
    await page.route('**/api/forge/resume', route => {
      assert.deepEqual(route.request().postDataJSON(), {id: OFFER, profile});
      assert(offer);
      offer = false;
      writes.push('resume');
      return route.fulfill({json: {complete: true}});
    });
    const phone = profile !== 'matt';
    await page.setViewportSize(phone ? {width: 393, height: 852} : {width: 1280, height: 900});
    if (profile === 'matt') {
      await page.goto(review.pageUrl('#/matchups'));
      await page.waitForURL(url => url.hash.startsWith('#/library'));
      await page.goto(review.pageUrl('#/matchups?a=' + encodeURIComponent(id)));
      await page.waitForURL(url => url.hash.startsWith('#/deck?'));
      const location = new URLSearchParams(new URL(page.url()).hash.split('?')[1]);
      assert.equal(location.get('id'), id);
      assert.equal(location.get('tab'), 'analysis');
      assert.equal(location.get('part'), 'matchups');
      await page.locator('.deck-tests[open] #sec-matchups').waitFor();
    }
    await page.goto(review.pageUrl('#/deck?id=' + encodeURIComponent(id)), {waitUntil: 'domcontentloaded'});
    if (phone) await page.evaluate(() => { document.documentElement.style.fontSize = '125%'; });
    const shortcut = page.locator('.deck-head-actions').getByRole('link', {name: 'Test deck with Forge gauntlet', exact: true});
    await shortcut.waitFor();
    assert.equal(await page.getByRole('tab', {name: 'Cards', exact: true}).getAttribute('aria-selected'), 'true');
    const firstView = await headerActions(page, {built: !phone, singleRow: !phone});
    const destination = new URLSearchParams((await shortcut.getAttribute('href')).split('?')[1]);
    assert.equal(destination.get('id'), id);
    assert.equal(destination.get('tab'), 'analysis');
    assert.equal(destination.get('part'), 'gauntlet');
    assert.equal(await shortcut.evaluate(link => getComputedStyle(link).textDecorationLine), 'none');
    await page.screenshot({path: path.join(review.out, profile + '-gauntlet-entry.png')});
    const originTab = phone ? 'Cards' : 'Analysis';
    if (!phone) await page.getByRole('tab', {name: originTab, exact: true}).click();
    assert.equal(await shortcut.count(), 1);
    assert.equal(await page.locator('.deck-tests[open]').count(), 0);
    const overviewURL = page.url();
    await shortcut.click();
    await page.waitForURL(url => new URLSearchParams(url.hash.split('?')[1]).get('part') === 'gauntlet');
    const tests = page.locator('.deck-tests[open]');
    const duel = tests.locator('#sec-gauntlet');
    await duel.getByRole('heading', {name: 'Forge gauntlet', exact: true}).waitFor();
    await duel.getByText(/200 new games/).waitFor();
    assert.deepEqual(writes, []);
    await page.waitForFunction(() => document.activeElement.id === 'sec-gauntlet');
    await page.screenshot({path: path.join(review.out, profile + '-after-test-click.png')});
    const aligned = await tests.evaluate(card => {
      const tabsBottom = document.querySelector('.deck-tabs').getBoundingClientRect().bottom;
      const tabbar = document.getElementById('tabbar');
      const viewportBottom = tabbar?.getClientRects().length ? tabbar.getBoundingClientRect().top : innerHeight;
      const testsBox = card.getBoundingClientRect();
      const summaryBox = card.querySelector(':scope > summary').getBoundingClientRect();
      const editBox = card.querySelector(':scope > .actions a').getBoundingClientRect();
      const headingBox = card.querySelector('#sec-gauntlet h2').getBoundingClientRect();
      const clamped = window.scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
      return {
        tabsBottom, viewportBottom, clamped,
        testsTop: testsBox.top, summaryBottom: summaryBox.bottom,
        editTop: editBox.top, editBottom: editBox.bottom,
        headingTop: headingBox.top, headingBottom: headingBox.bottom,
      };
    });
    assert(aligned.testsTop >= aligned.tabsBottom + 6,
      'Deck tests card must land cleanly below sticky tabs: ' + JSON.stringify(aligned));
    if (!aligned.clamped) {
      assert(aligned.testsTop - aligned.tabsBottom <= 20,
        'Deck tests card must align right below sticky tabs: ' + JSON.stringify(aligned));
    }
    assert(aligned.editTop >= aligned.summaryBottom + 8 && aligned.editTop >= aligned.tabsBottom,
      'Deck tests actions must sit clear of the summary and sticky tabs: ' + JSON.stringify(aligned));
    assert(aligned.headingTop >= aligned.editBottom + 8,
      'Forge gauntlet heading must sit clear of the actions above it: ' + JSON.stringify(aligned));
    assert(aligned.headingBottom <= aligned.viewportBottom,
      'Forge gauntlet heading must stay visible in the initial viewport: ' + JSON.stringify(aligned));
    await page.goBack();
    await page.waitForURL(overviewURL);
    await tests.waitFor({state: 'hidden'});
    assert.equal(await page.getByRole('tab', {name: originTab, exact: true}).getAttribute('aria-selected'), 'true');
    assert(await shortcut.evaluate(link => {
      const box = link.getBoundingClientRect();
      return link.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2));
    }), 'Back must return to the visible Forge gauntlet shortcut');
    await shortcut.press('Enter');
    await duel.getByRole('heading', {name: 'Forge gauntlet', exact: true}).waitFor();
    await page.waitForFunction(() => document.activeElement.id === 'sec-gauntlet');
    assert.deepEqual(writes, []);
    if (phone) await page.setViewportSize({width: 820, height: 1000});
    const edit = tests.getByRole('link', {name: 'Test a proposed change', exact: true});
    const editURL = new URLSearchParams((await edit.getAttribute('href')).split('?')[1]);
    assert.equal(editURL.get('id'), id);
    await edit.click();
    await page.waitForURL(url => url.hash.startsWith('#/edit?'));
    await page.locator('.edit-page').waitFor();
    await page.goBack();
    await duel.getByRole('heading', {name: 'Forge gauntlet', exact: true}).waitFor();
    for (const name of ['Saved change tests', 'Four-player pod tests', 'Saved one-on-one matchups']) {
      await tests.getByText(name, {exact: true}).waitFor();
    }
    const order = await tests.locator(':scope > details > summary').allTextContents();
    assert.deepEqual(order, ['Saved change tests', 'Saved one-on-one matchups', 'Four-player pod tests']);
    assert.equal(await tests.getByRole('heading', {name: 'Four-player Commander pod', exact: true}).count(), 0,
      'The benchmark should not open the optional pod setup');
    assert.equal(await tests.locator('#sec-matchups').count(), 0, 'Read saved duels only when opened');
    assert.equal(await tests.locator('#sec-tests').count(), 0, 'Read saved change tests only when opened');
    assert.equal(await page.getByRole('link', {name: 'Simulate', exact: true}).count(), 0);
    await duel.getByText(/Opponents awaiting games/).click();
    for (const title of OPPONENTS) await duel.getByText(title, {exact: true}).waitFor();
    assert.match(await duel.innerText(), /Popular .* decks \(1v1\)/);
    assert.match(await duel.innerText(), /200 new games/);
    assert.deepEqual(writes, []);
    await duel.getByRole('button', {name: 'Start Forge gauntlet', exact: true}).click();
    await duel.getByText(/24 of 200 games/).waitFor();
    const activity = tests.getByRole('button', {name: 'Active and unfinished runs'});
    await activity.click();
    const details = page.locator('#run-details');
    await details.getByText(/Woodland study against outside opponents/).first().waitFor();
    const target = await details.getByRole('link', {name: 'Open it'}).getAttribute('href');
    assert.equal(new URLSearchParams(target.split('?')[1]).get('id'), id);
    await page.keyboard.press('Escape');
    await duel.getByRole('button', {name: 'Stop', exact: true}).click();
    assert.deepEqual(writes, ['run']);
    await page.getByRole('dialog').getByRole('button', {name: 'Stop it'}).click();
    const summary = duel.locator('.gt-headline');
    await summary.waitFor();
    assert.match(await summary.innerText(), /50%/);
    assert.match(await summary.innerText(), /30.*70/);
    assert.match(await summary.innerText(), /24 games/);
    await duel.getByText('Results by group and opponent', {exact: true}).click();
    for (const title of OPPONENTS) await duel.getByText(title, {exact: true}).waitFor();
    assert.deepEqual(archive, []);
    await duel.locator('summary').filter({hasText: /^History & earlier lists$/}).click();
    await duel.locator('summary').filter({hasText: /Current saved list/}).click();
    await duel.locator('summary').filter({hasText: /^View tested list$/}).click();
    const recipe = duel.locator('details[open]').filter({has: page.locator('summary', {hasText: /View tested list/})}).last();
    for (const [zone, lines] of Object.entries(frozen)) {
      const group = recipe.locator('div').filter({has: page.locator('strong', {hasText: new RegExp('^' + zone + '$')})});
      assert.deepEqual(await group.getByRole('listitem').allTextContents(), lines.map(([qty, name]) => `${qty} ${name}`));
    }
    assert.deepEqual(archive, ['samples', SAMPLE]);
    await summary.scrollIntoViewIfNeeded();
    await page.screenshot({path: path.join(review.out, profile + '-benchmark.png')});
    await activity.click();
    await details.getByText('Interrupted outside-opponent test', {exact: true}).waitFor();
    await Promise.all([
      page.waitForResponse(response => response.url().endsWith('/api/forge/resume')),
      details.getByRole('button', {name: 'Play the rest'}).click(),
    ]);
    assert.deepEqual(writes, ['run', 'stop', 'resume']);
    assert.deepEqual(retired, []);
    const earlier_duel = profile === 'matt' ? await earlierDuel(review, page) : null;
    return {deck: id, tested_list: deck.card_sha, opponents: OPPONENTS, games_kept: 24, simulated_requests: writes,
      entry: firstView, phone_header: phone ? null : await phoneHeader(review, id), earlier_duel};
  } finally {
    await page.close();
  }
}

module.exports = {deckBenchmark, SAMPLE};
