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
  await page.getByRole('button', {name: 'More for this deck'}).click();
  await page.getByRole('menuitem', {name: 'Export & print'}).click();
  const exports = page.getByRole('dialog', {name: 'Export & print'});
  await exports.getByText('Printing and other formats', {exact: true}).click();
  await exports.getByRole('button', {name: 'Print box label', exact: true}).click();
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
  const tools = page.getByRole('button', {name: 'Collection tools', exact: true});
  const menu = page.getByRole('menu');
  if (checkStorage) {
    const home = result.profile === 'matt';
    const container = home ? 'Household box' : 'Personal box';
    await tools.click();
    await menu.getByRole('menuitem', {name: 'Sleeves & boxes', exact: true}).click();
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
    await tools.click();
    await menu.getByRole('menuitem', {name: 'Storage map', exact: true}).click();
    const map = page.locator('.col-map-capacity.box-warn');
    await map.waitFor();
    result.storageCapacity = await map.innerText();
    assert.equal(result.storageCapacity, home
      ? 'Household box · About 6 of 2 places, including 3 loose token cards · 4 over capacity'
      : 'Personal box · About 4 of 2 places · 2 over capacity');
  }
  await page.getByRole('link', {name: 'Pack decks', exact: true}).click();
  await page.locator('.pack-choose').waitFor();
  await page.locator('[data-route="collection"][aria-current="page"]:visible').first().waitFor();
  return page;
}

async function reviewStorageAudit(review, result) {
  const context = await review.context({width: 393, height: 852, coarse: true});
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(8500);
    review.observe(page, result.page_errors, result.http_errors);
    const home = result.profile === 'matt';
    const collection = '/api/collection/rows?space=' + (home ? 'home' : result.profile);
    const before = await review.readFixture(context, collection);
    await page.goto(review.pageUrl('/#/collection'), {waitUntil: 'domcontentloaded'});
    await page.getByRole('button', {name: 'Collection tools', exact: true}).click();
    await page.getByRole('menuitem', {name: 'Storage map', exact: true}).click();
    const section = page.locator('.col-map-row .col-map-section').filter({hasText: home ? 'Household box' : 'Personal box'});
    await section.click();
    const dialog = page.getByRole('dialog');
    const expected = dialog.locator('.col-map-contents');
    await expected.getByRole('searchbox', {name: 'Find in this section'}).fill('SFT #11');
    assert.equal(await expected.getByRole('listitem').count(), 1);
    assert.match(await expected.getByRole('listitem').innerText(), /Synthetic spare Elf[\s\S]*SFT 11/);
    await dialog.getByRole('button', {name: 'Count by hand', exact: true}).click();
    await dialog.getByRole('button', {name: 'Unentered counts match', exact: true}).click();
    await dialog.getByRole('textbox', {name: /^Counted for Synthetic spare Elf, SFT 11/}).fill('0');
    await dialog.getByRole('button', {name: 'Review count', exact: true}).press('Enter');
    const discrepancy = dialog.locator('.audit-summary.box-warn').filter({hasText: '1 missing'});
    await discrepancy.waitFor();
    assert.equal(await dialog.getByRole('button', {name: 'Preview choices', exact: true}).isDisabled(), true);
    await dialog.getByRole('button', {name: 'Decline audit', exact: true}).click();
    const declineConfirm = page.locator('dialog.sheet-confirm[open]').last();
    await declineConfirm.getByRole('heading', {name: 'Decline this audit?', exact: true}).waitFor();
    await declineConfirm.getByRole('button', {name: 'Return to review', exact: true}).click();
    const answer = await submitted(page, '/api/collection/storage-map', () =>
      dialog.getByRole('button', {name: 'Save for later', exact: true}).press('Enter'));
    const audit = answer.section.audit;
    assert.equal(audit.revision, 1);
    assert.equal(audit.missing, 1);
    assert.deepEqual(audit.differences.map(row => [row.name, row.collector_number, row.finish, row.expected, row.observed]),
      [[CARD, '11', 'nonfoil', 1, 0]]);
    const after = await review.readFixture(context, collection);
    assert.deepEqual([after.sha256, after.rows], [before.sha256, before.rows], 'An audit changes observations only');
    const history = dialog.getByRole('heading', {name: /^Last audited /});
    await history.waitFor();
    assert(await history.evaluate(node => node === document.activeElement), 'Focus must move to the saved audit');
    await page.screenshot({path: path.join(review.out, result.profile + '-storage-audit.png'), animations: 'disabled'});
    await dialog.getByRole('button', {name: 'Keep for later', exact: true}).click();
    assert.match(await section.innerText(), /Needs review/);
    await page.getByRole('link', {name: 'Scan', exact: true}).click();
    await page.locator('dialog.card-scan-sheet[open]').waitFor();
    await page.keyboard.press('Escape');
    const savedSection = page.getByRole('link', {name: home ? /^Review Household box/ : /^Review Personal box/});
    await savedSection.click();
    await history.waitFor();
    await discrepancy.waitFor();
    await dialog.getByRole('button', {name: 'Decline saved audit', exact: true}).waitFor();
    const correction = dialog.getByRole('button', {name: /^Review collection copies: Synthetic spare Elf, SFT 11/});
    await correction.click();
    const panel = page.getByRole('region', {name: 'Storage audit difference', exact: true});
    await panel.getByText('Short 1 in this section', {exact: true}).waitFor();
    await panel.getByText(/^Total owned: 1\b/).waitFor();
    await panel.getByRole('button', {name: 'Review owned total', exact: true}).waitFor();
    await panel.getByRole('link', {name: 'Back to audit', exact: true}).click();
    await history.waitFor();
    await correction.waitFor();
    assert.equal((await review.readFixture(context, collection)).sha256, after.sha256);
    result.savedStorageAuditWithoutChangingCopies = true;
  } finally {
    await context.close();
  }
}

async function reviewBuiltBox(review, result, deckId, packingSelections) {
  const context = await review.context({width: 393, height: 852, coarse: true});
  try {
    const page = await context.newPage();
    review.observe(page, result.page_errors, result.http_errors);
    const packingPath = '/api/assembly/checklist';
    const original = await review.readFixture(context, packingPath);
    assert.deepEqual(original.checklist.decks.map(({id}) => id), packingSelections);
    const packingRequests = [];
    page.on('request', request => {
      const pathname = new URL(request.url()).pathname;
      if ([packingPath, '/api/assembly/preview'].includes(pathname)) packingRequests.push(pathname);
    });
    await page.goto(review.pageUrl('/#/deck?id=' + encodeURIComponent(deckId)), {waitUntil: 'domcontentloaded'});
    const entry = page.locator('.deck-head-actions').getByRole('link', {name: 'Review box', exact: true});
    await entry.waitFor();
    const edit = page.getByRole('link', {name: 'Edit cards', exact: true});
    for (const link of [edit, entry]) {
      assert.equal(await link.evaluate(node => getComputedStyle(node).textDecorationLine), 'none',
        (await link.innerText()) + ' uses its button shape as the click cue');
    }
    const cards = page.locator('#deck-panel-cards');
    const order = await cards.evaluate(node => {
      const list = node.querySelector('#sec-cards');
      return ['.deck-assembly', '.deck-avail'].map(selector =>
        list.compareDocumentPosition(node.querySelector(selector)) & Node.DOCUMENT_POSITION_FOLLOWING);
    });
    assert.deepEqual(order, [4, 0], 'The saved cards follow compact availability and precede the full box details');
    assert.doesNotMatch(await cards.innerText(), /Planned list/);
    const availability = cards.locator('.deck-avail-fold');
    assert.equal(await availability.getAttribute('open'), null);
    assert.match(await availability.locator('summary').textContent(), /^Collection availability\s+·\s+.+/);
    await availability.locator('summary').click();
    await availability.getByRole('link', {name: 'Find and buy cards', exact: true}).waitFor();
    await page.getByRole('tab', {name: 'Analysis', exact: true}).click();
    await page.getByRole('button', {name: 'More for this deck', exact: true}).click();
    const repack = page.getByRole('menuitem', {name: 'Pack or take apart', exact: true});
    assert.equal(await repack.getAttribute('href'), '#/assembly?deck=' + encodeURIComponent(deckId) + '&version=target');
    await page.getByRole('menuitem', {name: 'Collection availability', exact: true}).click();
    await availability.locator('section').waitFor();
    assert.notEqual(await availability.getAttribute('open'), null);

    const box = page.locator('.box-check-page');
    const found = box.getByRole('spinbutton', {name: 'Deck: found physical quantity for ' + CARD});
    async function openBox() {
      await entry.click();
      await page.waitForURL(url => url.hash === '#/box-review?id=' + encodeURIComponent(deckId));
      await box.waitFor();
      assert.equal(await page.locator('.pack-chooser-launcher, .pack-takealong, .pack-built, .pack-counters').count(), 0);
      assert.equal(await page.locator('dialog[open]').count(), 0);
      await page.locator('[data-route="library"][aria-current="page"]:visible').first().waitFor();
    }
    await openBox();
    await found.waitFor();
    const visibleFirst = await found.evaluate(input => {
      const rect = input.getBoundingClientRect();
      const actions = document.querySelector('.box-check-bar').getBoundingClientRect();
      return rect.top >= 0 && rect.bottom <= actions.top && scrollY === 0
        && document.documentElement.scrollWidth <= innerWidth;
    });
    assert(visibleFirst, 'The first count is available in the initial phone viewport');
    const progress = box.locator('.box-check-bar').getByRole('status');
    assert.equal(await progress.innerText(), '0 of 1 entry counted');
    await page.screenshot({path: path.join(review.out, result.profile + '-review-box.png'), animations: 'disabled'});

    await found.fill('0');
    assert.equal(await progress.innerText(), '1 of 1 entry counted');
    await box.getByRole('button', {name: 'Pause count', exact: true}).click();
    await openBox();
    assert.equal(await found.inputValue(), '0', 'Pausing before review preserves the explicit count');
    await box.getByText('Your paused count is ready to continue.', {exact: true}).waitFor();
    await found.fill('0');
    await box.getByRole('button', {name: 'Decline audit', exact: true}).click();
    const confirmDecline = page.locator('dialog.sheet-confirm[open]').last();
    await confirmDecline.getByRole('heading', {name: 'Decline this box audit?', exact: true}).waitFor();
    await confirmDecline.getByRole('button', {name: 'Return to review', exact: true}).click();
    assert.equal(await found.inputValue(), '0', 'Returning from decline keeps the unfinished count');
    await box.getByRole('button', {name: 'Decline audit', exact: true}).click();
    await confirmDecline.getByRole('button', {name: 'Decline and discard', exact: true}).click();
    await openBox();
    await found.waitFor();
    assert.equal(await found.inputValue(), '', 'Declining discards an unfinished count');
    await box.getByRole('checkbox', {name: 'Deck: all 1 ' + CARD + ' found', exact: true}).check();
    await box.getByRole('button', {name: 'Review count', exact: true}).click();
    await box.getByRole('button', {name: 'Pause count', exact: true}).click();
    await openBox();
    await box.getByRole('button', {name: 'Back to counts', exact: true}).click();
    assert.equal(await found.inputValue(), '1', 'Keeping a count restores it on the next visit');
    await box.getByRole('button', {name: 'Review count', exact: true}).click();
    await box.locator('.audit-summary.box-good').waitFor();
    const saved = await submitted(page, '/api/deck/box-check', () =>
      box.getByRole('button', {name: 'Accept & save check date', exact: true}).click());
    assert.equal(saved.id, deckId);
    assert.equal(saved.expected_cards, 1);
    assert.equal(saved.found_cards, 1);
    assert.deepEqual([saved.missing, saved.extra], [[], []]);
    await box.getByRole('button', {name: 'Done', exact: true}).click();
    await entry.waitFor();

    await page.getByRole('link', {name: 'Scan for differences', exact: true}).click();
    await page.waitForURL(url => url.hash === '#/box-review?id=' + encodeURIComponent(deckId) + '&scan=1');
    const scan = page.locator('dialog[open]');
    await scan.getByRole('heading', {name:/Main deck/i}).waitFor();
    await scan.getByRole('button', {name: 'Finish audit', exact: true}).click();
    await scan.getByRole('heading', {name: 'Missing (1)', exact: true}).waitFor();
    await scan.getByRole('button', {name: 'Use this count', exact: true}).click();
    await scan.waitFor({state: 'hidden'});
    const findings = box.getByRole('button', {name: 'Review scan findings', exact: true});
    await findings.waitFor();
    assert.equal(await found.inputValue(), '0');
    await findings.click();
    await box.getByRole('heading', {name: 'Choose a count for each difference', exact: true}).waitFor();
    const difference = box.getByRole('group', {name: CARD, exact: true});
    await difference.getByRole('radio', {name: 'Accept scanned 0', exact: true}).waitFor();
    await difference.getByRole('radio', {name: 'Keep current 1', exact: true}).check();
    const fixed = await submitted(page, '/api/deck/box-check', () =>
      box.getByRole('button', {name: 'Accept & save check date', exact: true}).click());
    assert.deepEqual([fixed.expected_cards, fixed.found_cards, fixed.missing, fixed.extra], [1, 1, [], []]);
    await box.getByRole('button', {name: 'Done', exact: true}).click();
    await entry.waitFor();
    assert.deepEqual(packingRequests, [], 'Box review must be independent of the saved packing checklist');
    const updatedDeck = await review.readFixture(context, '/api/deck?id=' + encodeURIComponent(deckId));
    assert.equal(updatedDeck.box_checked_on, saved.checked_on);
    assert.deepEqual(await review.readFixture(context, packingPath), original);
    result.reviewedBoxOnPhone = true;
    result.reviewedScanFindingsOnPhone = true;
  } finally {
    await context.close();
  }
}

async function reviewCorrectedBox(review, context, page, result, deckId) {
  const readDeck = () => review.readFixture(context, '/api/deck?id=' + encodeURIComponent(deckId));
  const space = result.profile === 'matt' ? 'home' : 'user2';
  async function held() {
    const collection = await review.readFixture(context, '/api/collection/rows?space=' + space);
    assert(collection.rows.some(row => row.name === CARD && row.collector_number === '11' && Number(row.quantity) === 1));
    return collection.storage.rows['sft|11|nonfoil']?.held || 0;
  }
  await page.goto(review.pageUrl('/#/deck?id=' + encodeURIComponent(deckId)), {waitUntil: 'domcontentloaded'});
  const before = await readDeck();
  assert.equal(await held(), 1);
  await page.locator('.deck-head-actions').getByRole('link', {name: 'Review box', exact: true}).click();
  const box = page.locator('.box-check-page');
  await box.getByRole('spinbutton', {name: 'Deck: found physical quantity for ' + CARD}).fill('0');
  await box.getByRole('button', {name: 'Add extra card', exact: true}).click();
  await box.getByRole('combobox', {name: 'Extra card exact canonical name'}).fill('Forest');
  await box.getByRole('spinbutton', {name: 'Extra physical quantity'}).fill('1');
  await box.getByRole('button', {name: 'Review count', exact: true}).click();
  await box.getByRole('group', {name: CARD, exact: true}).getByRole('radio', {name: 'Accept counted 0', exact: true}).check();
  await box.getByRole('group', {name: 'Forest', exact: true}).getByRole('radio', {name: 'Accept counted 1', exact: true}).check();

  const preview = await submitted(page, '/api/deck/box-repair', () =>
    box.getByRole('button', {name: 'Preview corrected box', exact: true}).press('Enter'));
  const heading = box.getByRole('heading', {name: 'The corrected box record', exact: true});
  await heading.waitFor();
  assert.equal(await box.locator('.box-repair-list').getAttribute('open'), null);
  assert(await heading.evaluate(node => node === document.activeElement), 'Keyboard focus was lost after previewing the correction');
  assert.deepEqual(preview.freed.map(row => [row.name, row.quantity]), [[CARD, 1]]);
  assert.equal(preview.sections.Deck[0].name, 'Forest');
  assert.equal(await held(), 1, 'Preview must leave the existing reservation in place');

  const saved = await submitted(page, '/api/deck/box-repair', () =>
    box.getByRole('button', {name: 'Save corrected box', exact: true}).press('Enter'));
  const status = box.locator('.box-repair-saved');
  await status.waitFor();
  assert(await status.evaluate(node => node === document.activeElement), 'Keyboard focus was lost after saving the correction');
  assert.equal(saved.saved, true);
  assert.equal(saved.result_sha256, preview.result_sha256);
  const after = await readDeck();
  assert.deepEqual(after.sections, before.sections, 'Correcting a physical box must preserve the intended deck list');
  assert.equal(after.assembled.remaining_count, 1);
  assert.equal(after.box_checked_on, saved.checked_on);
  assert.equal(await held(), 0, 'The corrected box must release the copy for other decks');
  result.correctedBoxAndReleasedCopy = true;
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
      await reviewStorageAudit(review, result);
      // Each selection goes through the normal chooser and real preview API.
      await choose(page, a, true);
      const both = await choose(page, b, true);
      counts(both, [2, 1, 1, 1]);
      await page.getByText('1 copy not available for this plan.', {exact: true}).waitFor();
      result.combinedShortage = both.totals.missing;
      await choose(page, b, false);
      assert.equal(await page.locator('[data-pack-control="version:owned"]').count(), 0);

      assert.match(await page.locator('.pack-step:visible h3').first().innerText(), /Pull from storage/);
      for (const [choice, item, assignment] of [
        ['Choose sleeves', 'Packing sleeves', 'Sleeves: Packing sleeves'],
        ['Choose a deck box', 'Packing box', 'Deck box: Packing box'],
      ]) {
        await page.getByRole('button', {name: choice, exact: true}).click();
        await submitted(page, '/api/accessories/assign', () =>
          page.locator('dialog[open] .acc-pick-tile').filter({hasText: item}).click());
        await page.locator('.pack-kit-row').filter({hasText: assignment}).waitFor();
      }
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
      assert(await page.locator('.pack-kit-row').filter({hasText: 'Sleeves: Packing sleeves'}).isVisible());
      result.resumed = true;
      await page.locator('.pack-built[aria-disabled="false"]').click();
      const built = await submitted(page, '/api/assembly/built', () =>
        page.locator('dialog[open]').getByRole('button', {name: 'Mark as built', exact: true}).click());
      assert.equal(built.built[0].id, a);

      await choose(page, a, false);
      counts(await choose(page, b, true), [1, 1, 0, 1]);
      await page.getByText('Held in another deck', {exact: true}).waitFor();
      await page.getByText('Packing checklist saved.', {exact: true}).waitFor();
      await reviewBuiltBox(review, result, a, [b]);
      await choose(page, b, false);
      await choose(page, a, true);
      await page.getByText('Packing checklist saved.', {exact: true}).waitFor();
      const takeApart = page.getByRole('button', {name: 'Packing deck A: review taking apart the packed cards'});
      assert.equal(await takeApart.isVisible(), false, 'The destructive action stays out of the packing steps');
      await page.getByText('Take this deck apart', {exact: true}).click();
      await takeApart.click();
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
      await reviewCorrectedBox(review, context, page, result, a);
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
