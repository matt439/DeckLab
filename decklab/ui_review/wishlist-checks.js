'use strict';
// The imported capture helpers are read-only. A direct run can change disposable wishlists.
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const path = require('node:path');

function savedDigest(answer) {
  const entries = answer.entries.map(({ name, notes, source, set, number }) => ({ name, notes, source, set, number }));
  return crypto.createHash('sha256').update(JSON.stringify(entries)).digest('hex');
}

async function checkWishlist(review, page, { unknown = false, zoom = false } = {}) {
  const api = '/api/profiles/matt/wishlist';
  const before = await review.readFixture(page.context(), api);
  const report = { saved_before: savedDigest(before), unknown, zoom };
  const tile = name => page.locator('.wishlist-grid .card-tile').filter({ has: page.getByRole('button', {
    name: new RegExp('^' + name + ',') }) });
  const expected = unknown ? 'Collection counts unavailable' : '3 owned · 1 on the way';
  assert.match(await tile('Llanowar Elves').innerText(), new RegExp(expected));
  assert.match(await tile('Forest').innerText(), new RegExp(unknown ? expected : 'None in your collection yet'));
  await tile('Llanowar Elves').getByRole('button').click();
  const sheet = page.locator('dialog.sheet').filter({ has: page.locator('.wishlist-sheet') });
  await sheet.waitFor({ state: 'visible' });
  assert((await sheet.innerText()).includes(expected));
  if (unknown) assert(!(await sheet.innerText()).includes('None in your collection yet'));
  if (zoom) {
    await sheet.locator('textarea').fill('Unsaved synthetic note retained after Zoom.');
    const source = sheet.locator('.wishlist-source-edit');
    assert.equal(await source.evaluate(node => node.open), false);
    await source.locator('summary').click();
    await sheet.locator('input[id^="wish-source-"]').fill('magic/decks/casual/safari-fixture.md');
    await sheet.getByRole('button', { name: 'Choose…', exact: true }).click();
    const picker = page.getByRole('dialog', { name: "Llanowar Elves: the printing you'd like", exact: true });
    await picker.locator('.card-tile-open').first().click();
    await picker.waitFor({ state: 'detached' });
    await sheet.locator('.wishlist-printing-words').filter({ hasText: 'SFT 1' }).waitFor();
    await page.waitForFunction(() => sheetEntries.length === 1 && history.state?.sheet === sheetEntries[0].token);
    assert((await sheet.locator('.wishlist-printing-words').innerText()).includes('SFT 1'));
    report.viewer_returns = [];
    for (const method of ['Close', 'Escape', 'Back']) {
      await sheet.getByRole('button', { name: 'Zoom: Llanowar Elves', exact: true }).click();
      const viewer = page.locator('dialog.viewer[open]');
      await viewer.waitFor({ state: 'visible' });
      // The sheet stays open under the viewer; the viewer still uses the whole Wishlist group.
      assert.equal(await sheet.getAttribute('open'), '');
      await viewer.getByRole('button', { name: 'Next card', exact: true }).click();
      await page.waitForFunction(() => document.querySelector('#viewer-title')?.textContent === 'Forest');
      await viewer.getByRole('button', { name: 'Previous card', exact: true }).click();
      if (method === 'Close') await viewer.getByRole('button', { name: 'Close', exact: true }).click();
      else if (method === 'Escape') await page.keyboard.press('Escape');
      else await page.goBack();
      await viewer.waitFor({ state: 'hidden' });
      await page.waitForFunction(() => !history.state?.cardViewer);
      assert.equal(await sheet.locator('textarea').inputValue(), 'Unsaved synthetic note retained after Zoom.');
      assert.equal(await sheet.locator('input[id^="wish-source-"]').inputValue(), 'magic/decks/casual/safari-fixture.md');
      assert((await sheet.locator('.wishlist-printing-words').innerText()).includes('SFT 1'));
      assert.equal(await sheet.getByRole('button', { name: 'Zoom: Llanowar Elves', exact: true })
        .evaluate(node => document.activeElement === node), true, 'Viewer did not restore focus to Zoom');
      report.viewer_returns.push(method);
    }
  }
  report.saved_after = savedDigest(await review.readFixture(page.context(), api));
  assert.equal(report.saved_after, report.saved_before, 'Local inspection changed the saved Wishlist');
  report.availability = expected;
  return report;
}

async function checkWishlistCancel(page) {
  const sheet = page.locator('dialog.sheet').filter({ has: page.locator('.wishlist-sheet') });
  await sheet.getByRole('button', { name: 'Close', exact: true }).click();
  await sheet.waitFor({ state: 'detached' });
  await page.waitForFunction(() => !history.state?.sheet);
  await page.locator('.wishlist-grid .card-tile-open').first().click();
  const reopened = page.locator('dialog.sheet').filter({ has: page.locator('.wishlist-sheet') });
  assert.equal(await reopened.locator('textarea').inputValue(), 'Synthetic saved note: keep me after Zoom.');
  assert((await reopened.locator('.wishlist-printing-words').innerText()).includes('Any printing'));
  return { closed_draft_without_saving: true, reopened_saved_values: true };
}

async function openWishlist(review, page, profile, name) {
  review.select(profile);
  await page.goto('about:blank');
  await page.goto(review.pageUrl('/#/library'), { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: 'More destinations', exact: true }).click();
  await page.locator('#more-sheet').getByRole('link', { name: 'Wishlist', exact: true }).click();
  await page.getByRole('heading', { name: `${name}'s wishlist`, exact: true }).waitFor();
}

function wishlistRow(page, name) {
  return page.locator('.wishlist-grid .card-tile').filter({
    has: page.getByRole('button', { name: new RegExp(`^${name},`) }),
  });
}

async function wishlistWrite(review, page, api, action, use) {
  const [response] = await Promise.all([
    page.waitForResponse(reply => reply.url() === review.origin + api && reply.request().method() === 'POST'
      && reply.request().postDataJSON().action === action),
    use(),
  ]);
  assert.equal(response.ok(), true, `Fixture wishlist ${action} failed with HTTP ${response.status()}`);
  return response.json();
}

async function addOpt(review, page, api) {
  const search = page.getByRole('searchbox', { name: 'Card name', exact: true });
  await search.fill('Opt');
  await search.press('Enter');
  const reply = await wishlistWrite(review, page, api, 'add',
    () => page.getByRole('button', { name: 'Add Opt to your wishlist', exact: true }).click());
  assert.equal(reply.saved, true);
  await wishlistRow(page, 'Opt').waitFor();
}

async function editHomeWishlist(review, page, api) {
  await wishlistRow(page, 'Opt').getByRole('button').click();
  const sheet = page.getByRole('dialog', { name: 'Opt', exact: true });
  const notes = 'Synthetic home wishlist note.';
  const source = 'magic/decks/casual/safari-fixture.md';
  await sheet.getByRole('textbox', { name: 'Notes', exact: true }).fill(notes);
  await sheet.getByText('Edit source link', { exact: true }).click();
  await sheet.getByRole('textbox', { name: 'Source', exact: true }).fill(source);
  const saved = await wishlistWrite(review, page, api, 'set',
    () => sheet.getByRole('button', { name: 'Save', exact: true }).press('Enter'));
  assert.equal(saved.saved, true);
  assert.deepEqual(saved.entries.filter(entry => entry.name === 'Opt').map(entry => [entry.notes, entry.source]),
    [[notes, source]]);
  await sheet.waitFor({ state: 'hidden' });
}

async function recoverHomeWishlistEdit(review, page, api) {
  await wishlistRow(page, 'Opt').getByRole('button').click();
  const sheet = page.getByRole('dialog', { name: 'Opt', exact: true });
  const draftSheet = await sheet.elementHandle();
  const notes = 'Synthetic home wishlist note kept after a missing confirmation.';
  await sheet.getByRole('textbox', { name: 'Notes', exact: true }).fill(notes);
  const endpoint = review.origin + api;
  let writes = 0;
  const count = request => { if (request.url() === endpoint && request.method() === 'POST') writes++; };
  page.on('request', count);
  await page.route(endpoint, async route => {
    assert.equal(route.request().method(), 'POST');
    assert.equal(route.request().postDataJSON().action, 'set');
    const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 });
    assert(response.ok());
    const saved = await response.json();
    assert.equal(saved.saved, true);
    assert.equal(saved.entries.find(entry => entry.name === 'Opt').notes, notes);
    await route.fulfill({ response, json: { saved: true } });
  }, { times: 1 });
  await sheet.getByRole('button', { name: 'Save', exact: true }).press('Enter');
  await sheet.getByRole('button', { name: 'Check current wishlist', exact: true }).press('Enter');
  await sheet.getByRole('button', { name: 'Open current entry', exact: true }).press('Enter');
  await page.waitForFunction(node => !node.isConnected, draftSheet);
  assert.equal(await sheet.getByRole('textbox', { name: 'Notes', exact: true }).inputValue(), notes);
  page.off('request', count);
  assert.equal(writes, 1, 'Checking recovery must not resubmit the edit');
  return notes;
}

async function wishlistChecks(review) {
  const context = await review.context({ width: 393, height: 852, coarse: true });
  const page = await context.newPage();
  page.setDefaultTimeout(8500);
  const errors = [], httpErrors = [];
  const result = review.report.wishlist = {};
  review.observe(page, errors, httpErrors);
  const homeApi = '/api/profiles/matt/wishlist';
  const memberApi = '/api/profiles/user1/wishlist';
  const stockApi = '/api/collection/rows?space=home';
  try {
    await openWishlist(review, page, 'matt', 'Matt');
    const stockBefore = await review.readFixture(context, stockApi);
    const homeBefore = await review.readFixture(context, homeApi);
    assert(!homeBefore.entries.some(entry => entry.name === 'Opt'));
    await addOpt(review, page, homeApi);
    await editHomeWishlist(review, page, homeApi);
    const notes = await recoverHomeWishlistEdit(review, page, homeApi);
    const homeAfter = await review.readFixture(context, homeApi);
    assert.equal(homeAfter.entries.find(entry => entry.name === 'Opt').notes, notes);
    assert.equal(homeAfter.entries.length, homeBefore.entries.length + 1);
    assert.deepEqual((await review.readFixture(context, stockApi)).rows, stockBefore.rows);
    result.homeSaveRecovered = true;
    result.screenshot = 'wishlist-reopened-entry.png';
    await page.screenshot({ path: path.join(review.out, result.screenshot), animations: 'disabled' });
    await openWishlist(review, page, 'user1', 'User1');
    const memberBefore = await review.readFixture(context, memberApi);
    assert(!memberBefore.entries.some(entry => entry.name === 'Opt'));
    assert.equal(await wishlistRow(page, 'Opt').count(), 0);
    await addOpt(review, page, memberApi);
    const memberAfter = await review.readFixture(context, memberApi);
    assert.equal(memberAfter.entries.find(entry => entry.name === 'Opt').notes, '');
    await openWishlist(review, page, 'matt', 'Matt');
    assert.equal(savedDigest(await review.readFixture(context, homeApi)), savedDigest(homeAfter));
    assert.deepEqual((await review.readFixture(context, stockApi)).rows, stockBefore.rows);
    assert.deepEqual(errors, []);
    assert.deepEqual(httpErrors, []);
    result.sharedStockPreserved = true;
    result.sameBrowserPrivateIsolation = true;
  } finally {
    await context.close();
    review.save();
  }
}

if (require.main === module) require('./common.js').run('wishlist-checks', wishlistChecks);

module.exports = { checkWishlist, checkWishlistCancel };
