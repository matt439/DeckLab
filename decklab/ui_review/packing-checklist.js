'use strict';
const assert = require('node:assert/strict');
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

async function openFromCollection(review, context, result) {
  const page = await context.newPage();
  page.setDefaultTimeout(8500);
  review.observe(page, result.page_errors, result.http_errors);
  await page.goto(review.pageUrl('/#/collection'), {waitUntil: 'domcontentloaded'});
  const tools = page.getByRole('navigation', {name: 'Collection tools'});
  for (const name of ['Storage map', 'Tokens', 'Sleeves & boxes']) {
    await tools.getByRole('link', {name, exact: true}).waitFor();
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
    let page = await openFromCollection(review, context, result);
    try {
      // Each selection goes through the normal chooser and real preview API.
      await choose(page, a, true);
      const both = await choose(page, b, true);
      counts(both, [2, 1, 1, 1]);
      await page.getByText('1 copy not available for this plan.', {exact: true}).waitFor();
      result.combinedShortage = both.totals.missing;
      await choose(page, b, false);
      const version = '[data-pack-id="' + a + '"][data-pack-control="version:owned"]';
      await submitted(page, '/api/assembly/preview', () => page.locator(version).click());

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
      assert.equal(await page.locator(version).getAttribute('aria-pressed'), 'true');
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
