'use strict';
const assert = require('node:assert/strict');

module.exports = async function checkSearchResults(page) {
  const input = page.locator('#gs-bar-input'), results = page.locator('#gs-bar-results');
  const query = 'Llanowar Elves';
  const search = '**/api/search?*';
  await page.route(search, route => route.fulfill({json: {q: query, groups: [
    {id: 'decks', label: 'Your decks', items: [{id: 'casual/safari-fixture', title: 'Example Elves deck'}]},
    {id: 'cards', label: 'Card catalogue', items: [], error: 'Card data is still loading.', retry: true},
  ]}}), {times: 1});
  await input.fill(query);
  const title = results.getByRole('link', {name: 'Example Elves deck'});
  await title.waitFor();
  await input.press('ArrowDown');
  assert(await title.evaluate(node => document.activeElement === node), 'Card failure displaced the deck result');
  await results.getByRole('button', {name: 'Retry card search'}).click();
  const card = results.getByRole('button', {name: /Llanowar Elves/i}).first();
  await card.waitFor();
  await input.fill('');
  let release;
  const delay = new Promise(resolve => { release = resolve; });
  await page.route(search, async route => {
    await delay;
    await route.fulfill({contentType: 'text/plain', body: 'Interrupted fixture response'});
  }, {times: 1});
  const request = page.waitForRequest(search);
  try {
    await input.fill(query);
    await request;
    await input.press('Escape');
  } finally {
    release();
  }
  const retry = results.locator('button', {hasText: 'Try again'});
  await retry.waitFor({state: 'attached'});
  assert(await results.isHidden(), 'A late failure reopened the dismissed search');
  await input.press('Tab');
  await input.focus();
  await retry.click();
  await card.click();
  await page.locator('dialog.viewer').getByRole('button', {name: 'Close', exact: true}).click();
  await page.waitForFunction(() => document.activeElement?.matches('#gs-bar-results .gs-card'));
  await results.locator('.gs-pick:enabled, a.gs-pick').last().focus();
  await page.keyboard.press('Tab');
  assert(await results.isHidden(), 'Tabbing out of the search left it over the page');
};
