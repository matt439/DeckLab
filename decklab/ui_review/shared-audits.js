'use strict';
const assert = require('node:assert/strict');
const {writeFile} = require('node:fs/promises');
const path = require('node:path');
const {run} = require('./common.js');

const DECK = 'casual/token-kit';
const PHOTO = path.join(__dirname, '../safari/card.jpg');
const BOX = '/api/deck/box-check?id=' + encodeURIComponent(DECK);
const INVENTORY = '/api/collection/rows?space=home';
const SECTION = '/api/collection/storage-map';
const dialog = page => page.locator('dialog[open]').last();
const button = (root, name) => root.getByRole('button', {name, exact: true});

async function submit(page, endpoint, action) {
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === endpoint && r.request().method() === 'POST'),
    action(),
  ]);
  assert(response.ok(), endpoint + ' ' + response.status() + ': ' + await response.text());
  return response.json();
}

async function scanOne(page) {
  const scan = dialog(page);
  const photo = scan.getByLabel('Take a photo of a card', {exact: true});
  await photo.waitFor({state: 'attached'});
  const finish = scan.getByRole('combobox', {name: 'Finish of this stack'});
  if (await finish.count()) await finish.selectOption('nonfoil');
  const answer = await submit(page, '/api/collection/scan', () =>
    photo.setInputFiles(PHOTO));
  assert(answer.proposals.some(p => p.set === 'fdn' && p.collector_number === '227'));
  await scan.locator('.col-scan-outcome').filter({hasText: /✓ Counted.*Llanowar Elves/}).waitFor();
  for (const entry of await scan.getByRole('textbox', {name: /^Counted for/}).all()) {
    if (!(await entry.inputValue())) await entry.fill('0');
  }
  await button(scan, 'Finish audit').click();
}

async function choose(page, card, radio, printing) {
  let row = page.getByRole('group', {name: new RegExp('^' + card + '(?:$|\\s|,)')});
  if (printing) row = row.filter({hasText: printing});
  await row.getByRole('radio', {name: radio, exact: true}).check();
}

async function saveAuditImage(page, filename) {
  if (page.context().browser().browserType().name() !== 'webkit') {
    return page.screenshot({path: filename + '.png', animations: 'disabled'});
  }
  // Playwright injects an inline stylesheet to sync animations for WebKit screenshots.
  // A browser-generated frame captures the same viewport under the app's normal CSP.
  let receive, timer;
  const frame = new Promise(resolve => { receive = resolve; });
  await page.screencast.start({size: page.viewportSize(), quality: 95, onFrame: ({data}) => receive(data)});
  try {
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error('Timed out capturing the WebKit audit viewport')), 5000);
    });
    await writeFile(filename + '.jpg', await Promise.race([frame, timeout]));
  } finally {
    clearTimeout(timer);
    await page.screencast.stop();
  }
}

async function recordLayout(review, page, width, name) {
  await page.getByRole('group').filter({has: page.getByRole('radio', {checked: true})}).first().waitFor();
  const overflowing = await page.evaluate(() => {
    const owner = [...document.querySelectorAll('dialog[open]')].at(-1) || document.querySelector('#main');
    return [...owner.querySelectorAll('fieldset.audit-difference')].filter(row => {
      const b = row.getBoundingClientRect();
      return b.width > 0 && (row.scrollWidth > row.clientWidth + 2 || b.left < -2 || b.right > innerWidth + 2);
    }).map(row => row.querySelector('legend').textContent);
  });
  assert.deepEqual(overflowing, [], 'Difference rows must fit inside the viewport');
  await saveAuditImage(page, path.join(review.out, name + '-' + width));
}

async function stickyBoxAction(page, label) {
  const action = button(page.locator('.box-check-bar'), label);
  await action.waitFor();
  const reachable = await action.evaluate(node => {
    const b = node.getBoundingClientRect();
    return b.top >= 0 && b.bottom <= innerHeight &&
      node.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2));
  });
  assert(reachable, label + ' should be reachable in the visible action bar');
  return action;
}

async function auditStorage(review, context, page, viewport) {
  const {width, commit} = viewport;
  const inventory = () => review.readFixture(context, INVENTORY);
  const before = await inventory();
  assert.equal(before.editable, false, 'This fixture profile may only reconcile household audits');
  await page.goto(review.pageUrl('/#/collection'));
  await page.getByRole('link', {name: 'Audit cards', exact: true}).waitFor();
  assert.equal(await button(page, 'Add a card').count(), 0);
  await page.locator('a[data-route="audit"]:visible').first().click();
  const picker = page.getByRole('combobox', {name: 'Storage section', exact: true});
  const section = await picker.locator('option').filter({hasText: 'Household box'}).getAttribute('value');
  await picker.selectOption(section);
  await button(page, 'Scan section').click();
  await scanOne(page);
  const scan = dialog(page);
  await button(scan, 'Recount differences').click();
  await scan.getByRole('textbox', {name: /Recount Llanowar Elves.*SFT 1/}).fill('3');
  await button(scan, 'Review corrected counts').click();
  await choose(scan, 'Llanowar Elves', 'Accept scanned 3', 'SFT 1');
  await choose(scan, 'Synthetic spare Elf', 'Keep current 1');
  await recordLayout(review, page, width, 'storage-differences');
  await submit(page, SECTION, () => button(scan, 'Preview choices').click());
  await button(scan, 'Save reviewed choices').waitFor();
  assert.deepEqual((await inventory()).rows, before.rows, 'Preview wrote to the household collection');
  if (commit) {
    await submit(page, SECTION, () => button(scan, 'Save reviewed choices').click());
    await dialog(page).getByText('Accepted scanned', {exact: true}).first().waitFor();
    const reopened = await context.newPage();
    try {
      await reopened.goto(review.pageUrl('/#/audit'));
      await reopened.getByRole('link', {name: 'Review Household box', exact: true}).click();
      await dialog(reopened).getByText('Accepted scanned', {exact: true}).first().waitFor();
    } finally {
      await reopened.close();
    }
    const latest = await inventory();
    const expected = before.rows.map(r => r.set === 'sft' && r.collector_number === '1' ? {...r, quantity: '4'} : r);
    assert.deepEqual(latest.rows, expected, 'Apply the loose delta of +1 to three total owned, preserving other rows');
    const sectionData = await review.readFixture(context, SECTION + '?space=home&section=' + encodeURIComponent(section));
    const decisions = sectionData.section.audit.differences;
    assert(decisions.some(row => row.key === 'sft|1|nonfoil' && row.choice === 'scanned' && row.expected === 2 && row.observed === 3));
    assert(decisions.some(row => row.key === 'sft|11|nonfoil' && row.choice === 'current'));
    assert(decisions.some(row => row.key === 'fdn|227|nonfoil' && !row.choice), 'An unselected printing was resolved');
  }
  return {selected: ['Llanowar Elves (SFT 1) — scanned 3', 'Synthetic spare Elf (SFT 11) — current 1'],
    reloadedOwnedQuantity: commit ? 4 : null};
}

async function auditDeck(review, context, page, viewport) {
  const before = await review.readFixture(context, BOX);
  const intended = () => review.readFixture(context, '/api/deck?id=' + encodeURIComponent(DECK));
  const savedList = await intended();
  const collection = await review.readFixture(context, INVENTORY);
  await page.goto(review.pageUrl('/#/audit'));
  await page.getByRole('combobox', {name: 'Deck box', exact: true}).selectOption(DECK);
  await button(page, 'Scan deck').click();
  await button(page, 'Scan Main deck').click();
  await scanOne(page);
  await button(dialog(page), 'Use this count').click();
  await button(page, 'Review scan findings').click();
  await choose(page, 'Forest', 'Keep current 59');
  await choose(page, 'Marwyn, the Nurturer', 'Keep current 1');
  await choose(page, 'Llanowar Elves', 'Accept scanned 1');
  const printing = page.getByRole('group', {name: 'Llanowar Elves', exact: true})
    .filter({hasText: 'Printings in box'});
  await printing.getByRole('radio', {name: 'Keep current None recorded'}).check();
  await recordLayout(review, page, viewport.width, 'deck-differences');
  const advance = await stickyBoxAction(page, 'Preview corrected box');
  const preview = await submit(page, '/api/deck/box-repair', () => advance.click());
  const save = await stickyBoxAction(page, 'Save corrected box');
  assert.equal(preview.card_count, 61);
  const box = async () => (await review.readFixture(context, BOX)).decks[0].take_apart;
  assert.deepEqual((await box()).sections, before.decks[0].take_apart.sections, 'Preview changed the recorded box');
  if (viewport.commit) {
    await submit(page, '/api/deck/box-repair', () => save.click());
    await page.locator('.box-repair-saved').waitFor();
    await page.reload({waitUntil: 'domcontentloaded'});
    const after = await box();
    assert.equal(after.can_take_apart, false);
    assert.deepEqual(after.sections.Deck.map(row => [row.name, row.quantity]).sort(),
      [['Forest', 59], ['Llanowar Elves', 1], ['Marwyn, the Nurturer', 1]]);
    const reloaded = await intended();
    assert.deepEqual(reloaded.sections, savedList.sections, 'A physical audit modified the intended deck list');
    assert.deepEqual(reloaded.printings_in_box.recorded, savedList.printings_in_box.recorded,
      'Keeping the current printing must leave the accepted copy unassigned');
    assert.deepEqual((await review.readFixture(context, INVENTORY)).rows, collection.rows, 'A box audit modified owned quantities');
  }
  return {countBefore: before.decks[0].take_apart.card_count, previewCount: preview.card_count,
    reloadedCount: viewport.commit ? 61 : null};
}

async function runSharedAudit(review, viewport) {
  review.select('user1');
  const context = await review.context({width: viewport.width, height: viewport.height, coarse: viewport.width < 500});
  const page = await context.newPage();
  page.setDefaultTimeout(8500);
  const result = {profile: 'user1', ...viewport, page_errors: [], http_errors: []};
  review.observe(page, result.page_errors, result.http_errors);
  try {
    result.storage = await auditStorage(review, context, page, viewport);
    result.deck = await auditDeck(review, context, page, viewport);
    assert.deepEqual(result.page_errors, []);
    assert.deepEqual(result.http_errors, []);
    return result;
  } catch (error) {
    await saveAuditImage(page, path.join(review.out, 'failure-' + viewport.width));
    throw new Error(error.message + '\nVisible controls: ' + (await page.locator('body').innerText()).slice(-1800), {cause: error});
  } finally {
    await context.close();
  }
}

module.exports = {runSharedAudit};
if (require.main === module) run('shared-audits', async review => {
  review.report.results = [];
  for (const [width, height] of [[320, 568], [393, 852], [1440, 900]]) {
    review.report.results.push(await runSharedAudit(review, {width, height, commit: width === 1440}));
    review.save();
  }
});
