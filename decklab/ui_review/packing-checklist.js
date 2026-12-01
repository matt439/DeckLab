'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');

const CARD = 'Synthetic spare Elf';
const WIDTH = {width: 1440, height: 970};

async function submitted(page, path, action) {
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === path && r.request().method() === 'POST'),
    action(),
  ]);
  const body = await response.json();
  assert(response.ok(), path + ' returned ' + response.status() + ' ' + JSON.stringify(body));
  return body;
}

async function choose(page, id, checked) {
  const box = page.locator('[data-pack-control="choose"][data-pack-id="' + id + '"]');
  return submitted(page, '/api/assembly/preview', () => box.setChecked(checked));
}

function counts(plan, wanted) {
  const row = plan.rows.find(row => row.name === CARD);
  assert(row, 'Preview omitted the competing copy');
  assert.deepEqual([row.need, row.owned_now, row.from_storage, row.missing], wanted);
}

async function printedLabel(review, page, deckId, title, decks, profile) {
  await page.goto(review.pageUrl('/#/deck?id=' + encodeURIComponent(deckId)), {waitUntil: 'domcontentloaded'});
  await page.evaluate(() => {
    window.printCalled = false;
    window.print = () => { window.printCalled = true; };
  });
  await page.getByRole('button', {name: 'Print box label', exact: true}).click();
  await page.waitForFunction(() => window.printCalled);
  await page.emulateMedia({media: 'print'});
  const label = page.locator('.label-sheet .box-label');
  await label.waitFor({state: 'visible'});
  assert.equal(await label.getByRole('heading').innerText(), title);
  assert.deepEqual(await label.getByRole('listitem').allTextContents(), decks);
  assert.equal(await label.locator('a, svg, canvas').count(), 0);
  assert.doesNotMatch(await label.innerText(), /scan|https?:\/\//i);
  const size = await label.boundingBox();
  assert(Math.abs(size.width - 63 * 96 / 25.4) < 1 && Math.abs(size.height - 88 * 96 / 25.4) < 1);
  await label.screenshot({path: path.join(review.out, profile + (decks.length ? '-product' : '-deck') + '-label.png')});
  await page.emulateMedia({media: 'screen'});
  await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
  assert.equal(await label.count(), 0);
}

async function transferCopy(review, context, page, from, to) {
  // Build B with the copy freed by taking A apart, then change only B's saved list.
  await page.locator('[data-pack-tick="pull|' + CARD + '"]').click();
  await page.locator('.pack-built[aria-disabled="false"]').click();
  await submitted(page, '/api/assembly/built', () =>
    page.locator('dialog[open]').getByRole('button', {name: 'Mark as built', exact: true}).click());
  const recorded = async id => (await review.readFixture(context, '/api/deck?id=' + encodeURIComponent(id))).printings_in_box?.recorded || [];
  const copy = await recorded(from);
  assert.deepEqual(copy.map(row => [row.name, row.label, row.quantity]), [[CARD, 'SFT 11', 1]]);
  const editor = await context.newPage();
  try {
    await editor.goto(review.pageUrl('/#/edit?id=' + encodeURIComponent(from)));
    await editor.getByRole('button', {name: 'Remove ' + CARD, exact: true}).click();
    await editor.getByRole('searchbox', {name: 'Card name', exact: true}).fill('Forest');
    await editor.getByRole('button', {name: 'Add Forest', exact: true}).click();
    await submitted(editor, '/api/deck/save', () =>
      editor.getByRole('button', {name: /^Save(?: \(unsaved changes\))?$/}).click());
  } finally {
    await editor.close();
  }
  assert.deepEqual(await recorded(from), copy);
  const plan = await choose(page, to, true);
  assert.equal(plan.totals.transfers, 1);
  const move = page.locator('.card-tile').filter({has: page.locator('[data-pack-tick^="move|"]')});
  const line = 'from Packing deck B to Packing deck A';
  assert((await move.innerText()).toLowerCase().includes(line.toLowerCase()));
  assert.match(await move.innerText(), /SFT 11/);
  await move.locator('.card-tile-open').click();
  const viewer = page.locator('dialog[open]');
  assert((await viewer.innerText()).includes('Move 1 ' + line));
  assert.match(await viewer.innerText(), /SFT 11/);
  await viewer.locator('.pack-viewer-tick').click();
  await page.keyboard.press('Escape');
  await page.locator('[data-pack-tick="basic|Forest"]').click();
  await page.locator('.pack-built[aria-disabled="false"]').click();
  const dialog = page.locator('dialog[open]');
  await dialog.getByText('1 × ' + CARD + ' ' + line + ' · 1 × SFT 11', {exact: true}).waitFor();
  assert.deepEqual(await recorded(from), copy);
  assert.deepEqual(await recorded(to), []);
  await submitted(page, '/api/assembly/built', () =>
    dialog.getByRole('button', {name: 'Mark 2 decks built', exact: true}).click());
  assert.deepEqual(await recorded(from), []);
  assert.deepEqual(await recorded(to), copy);
}

async function openFromCollection(review, context, result, checkStorage = false) {
  const page = await context.newPage();
  page.setDefaultTimeout(8500);
  review.observe(page, result.page_errors, result.http_errors);
  await page.goto(review.pageUrl('/#/collection'), {waitUntil: 'domcontentloaded'});
  const tools = page.getByRole('navigation', {name: 'Collection tools'});
  for (const name of ['Storage map', 'Tokens', 'Sleeves & boxes']) {
    await tools.getByRole('link', {name, exact: true}).waitFor();
  }
  if (checkStorage) {
    const home = result.profile === 'matt';
    const container = home ? 'Household box' : 'Personal box';
    await tools.getByRole('link', {name: 'Sleeves & boxes', exact: true}).click();
    const box = page.locator(`[data-id="${home ? 'home' : 'user2'}-packing-box"]`);
    await box.getByRole('button', {name: 'Edit Packing box'}).click();
    const sheet = page.locator('dialog[open]');
    assert.equal(await sheet.getByLabel('Quantity', {exact: true}).inputValue(), '1');
    assert.equal(await sheet.getByLabel('Holds (sleeved cards)', {exact: false}).inputValue(), '100');
    assert.equal(await sheet.getByLabel('Whose').count(), 0);
    await sheet.locator('.sheet-close').click();
    assert.equal(await page.locator(`[data-id="${home ? 'user2' : 'home'}-packing-box"]`).count(), 0);
    await page.goto(review.pageUrl('/#/collection'), {waitUntil: 'domcontentloaded'});
    await page.getByRole('link', {name: 'Card list', exact: true}).click();
    const capacity = page.locator('.col-storage-details');
    await capacity.getByText('Storage capacity · Over capacity', {exact: true}).click();
    assert((await capacity.innerText()).toLowerCase().includes(container.toLowerCase()));
    assert((await capacity.innerText()).includes(`about ${home ? 3 : 4} cards for about 2 places`));
    await tools.getByRole('link', {name: 'Storage map', exact: true}).click();
    const map = page.locator('.col-map-capacity.box-warn');
    await map.waitFor();
    result.storageCapacity = await map.innerText();
    assert.equal(result.storageCapacity, home
      ? 'Household box · About 6 of 2 places, including 3 loose token cards · 4 over capacity'
      : 'Personal box · About 4 of 2 places · 2 over capacity');
  }
  await tools.getByRole('link', {name: 'Pack decks', exact: true}).click();
  await page.locator('.pack-choose').waitFor();
  await page.locator('[data-route="collection"][aria-current="page"]:visible').first().waitFor();
  return page;
}

run('packing-checklist', async review => {
  review.report.results = [];
  for (const profile of ['matt', 'user2']) {
    const result = {profile, page_errors: [], http_errors: []};
    review.report.results.push(result);
    review.select(profile);
    const own = profile === 'matt' ? '' : profile + '/';
    const a = own + 'casual/packing-a', b = own + 'casual/packing-b';
    let context = await review.context(WIDTH);
    let page = await openFromCollection(review, context, result, true);
    try {
      // Each selection goes through the normal chooser and real preview API.
      await choose(page, a, true);
      const both = await choose(page, b, true);
      counts(both, [2, 1, 1, 1]);
      await page.getByText('1 copy not available for this plan.', {exact: true}).waitFor();
      result.combinedShortage = both.totals.missing;
      await choose(page, b, false);
      assert.equal(await page.locator('[data-pack-control="version:owned"]').count(), 0);

      const kit = page.getByRole('button', {name: 'Choose a deck box', exact: true});
      await kit.click();
      await submitted(page, '/api/accessories/assign', () =>
        page.locator('dialog[open] .acc-pick-tile').filter({hasText: 'Packing box'}).click());
      await page.locator('.pack-kit-row').filter({hasText: 'Deck box: Packing box'}).waitFor();
      const pull = '[data-pack-tick="pull|' + CARD + '"]';
      const saved = page.waitForResponse(async response => {
        if (new URL(response.url()).pathname !== '/api/assembly/checklist' || response.request().method() !== 'POST') return false;
        const checklist = response.request().postDataJSON().checklist;
        return response.ok() && checklist?.ticks?.some(id => id.includes('pull|' + CARD));
      });
      await page.locator(pull).click();
      await saved;
      await context.close();

      // A new context has no previous DOM, localStorage or cookies.
      context = await review.context(WIDTH);
      page = await openFromCollection(review, context, result);
      await page.locator(pull + '[aria-pressed="true"]').waitFor();
      assert(await page.locator('[data-pack-control="choose"][data-pack-id="' + a + '"]').isChecked());
      assert.equal(await page.locator('[data-pack-control="choose"]:checked').count(), 1);
      assert(await page.locator('.pack-kit-row').filter({hasText: 'Deck box: Packing box'}).isVisible());
      result.resumed = true;
      await page.locator('.pack-built[aria-disabled="false"]').click();
      const built = await submitted(page, '/api/assembly/built', () =>
        page.locator('dialog[open]').getByRole('button', {name: 'Mark as built', exact: true}).click());
      assert.equal(built.built[0].id, a);

      await choose(page, a, false);
      counts(await choose(page, b, true), [1, 1, 0, 1]);
      await page.getByText('Held in another deck', {exact: true}).waitFor();
      await choose(page, b, false);
      await choose(page, a, true);
      await page.getByText('Packing checklist saved.', {exact: true}).waitFor();
      await page.getByRole('button', {name: 'Packing deck A: review taking apart the packed cards'}).click();
      const dialog = page.locator('dialog[open]');
      for (const check of await dialog.getByRole('checkbox').all()) await check.check();
      const release = await submitted(page, '/api/deck/save', () =>
        dialog.getByRole('button', {name: 'Mark deck taken apart'}).click());
      assert.equal(release.id, a);
      await submitted(page, '/api/assembly/preview', () => dialog.getByRole('button', {name: 'Done'}).click());
      counts(await choose(page, b, true), [1, 1, 1, 0]);
      result.checkedReservationAndRelease = true;
      await transferCopy(review, context, page, b, a);
      result.confirmedTransfer = true;
      await printedLabel(review, page, a, 'Packing deck A', [], profile);
      if (profile === 'matt') {
        await printedLabel(review, page, 'product/fixture-pair/second-deck', 'Fixture Pair',
          ['First deck', 'Second deck'], profile);
      }
      assert.deepEqual(result.page_errors, []);
      assert.deepEqual(result.http_errors, []);
    } catch (error) {
      result.stage = (await page.locator('#main').innerText()).slice(-2200);
      throw error;
    } finally {
      await context.close();
      review.save();
    }
  }
});
