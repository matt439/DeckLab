'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {run} = require('./common.js');
const {deckBenchmark, SAMPLE} = require('./deck-benchmark.js');
const variantTemplate = require('./data/variant.json');

const HOME = 'commander/woodland-council';
const PERSONAL = 'user2/commander/woodland-study';
const MANA_REVIEW = 'casual/mana-source-review';
const LAND_REVIEW = 'casual/land-count-review';
const COMMANDER_REVIEW = 'commander/table-rules-review';
const ARCHIVE_REVIEW = 'casual/saved-list-recovery';
const TESTED_CHANGE = 'a'.repeat(64);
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

async function saveWithDelayedReply(page) {
  // Let the normal fixture network guard handle the actual POST. Hold its reply only
  // inside the fixture page so the editor stays pending until the interaction is exercised.
  await page.evaluate(() => {
    const originalFetch = window.fetch;
    const paused = new Promise(resolve => { window.releaseTestDeckSave = resolve; });
    window.fetch = async (url, options) => {
      const response = originalFetch(url, options);
      if (url === '/api/deck/save' && options?.method === 'POST') {
        window.fetch = originalFetch;
        await paused;
      }
      return response;
    };
  });
  const request = page.waitForRequest(r => new URL(r.url()).pathname === '/api/deck/save' && r.method() === 'POST');
  return post(page, '/api/deck/save', async () => {
    try {
      await page.getByRole('button', {name: /^Save(?: \(unsaved changes\))?$/}).click();
      const body = (await request).postDataJSON();
      assert.equal(body.lists.target.Deck.find(row => row.name === 'Forest').qty, 93);
      const editorPage = page.locator('.edit-page');
      const step = editorPage.locator('button[aria-label="One more Forest"]');
      await step.scrollIntoViewIfNeeded();
      const bounds = await step.boundingBox();
      assert(bounds);
      await page.mouse.click(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
      assert.equal(await editorPage.locator('input[aria-label="Copies of Forest"]').inputValue(), '93',
        'Card controls accept changes after the save was submitted');
      assert.equal(await editorPage.getAttribute('inert'), '');
    } finally {
      await page.evaluate(() => { window.releaseTestDeckSave(); delete window.releaseTestDeckSave; });
    }
  });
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

async function openExport(page) {
  await page.getByRole('button', {name: 'More for this deck', exact:true}).click();
  await page.getByRole('menuitem', {name: 'Export & print', exact: true}).click();
  return page.getByRole('dialog', {name: 'Export & print'});
}

async function checkProxySheet(review, report) {
  // Use a fresh context so successful images from the Cards page can't satisfy the print request.
  const context = await review.context(SIZE);
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  review.observe(page, report.page_errors, report.http_errors);
  let unavailableImages = 0;
  try {
    const personal = await readDeck(review, context, PERSONAL);
    const missing = personal.owned.totals.missing;
    assert(missing > 0);
    await page.route('**/img/**', route => {
      assert.equal(new URL(route.request().url()).origin, review.origin);
      unavailableImages++;
      return route.fulfill({status:200, contentType:'image/jpeg', body:'Undecodable review fixture picture.'});
    });
    await open(review, page, '#/deck?id=' + PERSONAL);
    const sheet = await openExport(page);
    await sheet.locator('summary').click();
    await page.evaluate(() => {
      window.print = () => {
        const printed = document.querySelector('.proxy-sheet');
        window.testProxySheet = {
          pages: [...printed.querySelectorAll('.card-page')].map(row => row.querySelectorAll('.proxy-card').length),
          textCards: [...printed.querySelectorAll('.proxy-text')].map(card => card.querySelector('.proxy-name strong').textContent),
          unusablePictures: [...printed.querySelectorAll('img')].filter(img => !img.complete || img.naturalWidth === 0).length,
        };
      };
    });
    await sheet.getByRole('button', {name:'Print missing-card proxies', exact:true}).click();
    await page.waitForFunction(() => !!window.testProxySheet);
    const printed = await page.evaluate(() => window.testProxySheet);
    assert(printed.pages.every(count => count > 0 && count <= 9));
    assert.equal(printed.pages.reduce((sum, count) => sum + count, 0), missing);
    assert(printed.textCards.includes('Llanowar Elves'), JSON.stringify(printed));
    assert(unavailableImages > 0);
    assert.equal(printed.unusablePictures, 0);
    await page.emulateMedia({media:'print'});
    const dimensions = await page.locator('.proxy-card').first().evaluate(card => {
      const bounds = card.getBoundingClientRect();
      return [bounds.width, bounds.height].map(pixels => Math.round(pixels * 25.4 / 96));
    });
    assert.deepEqual(dimensions, [63, 88]);
    await page.screenshot({path:path.join(review.out, 'proxy-print-fallback.png')});
    await page.emulateMedia({media:null});
    await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
    assert.equal(await page.locator('.proxy-sheet').count(), 0);
    await sheet.getByRole('button', {name:'Close', exact:true}).click();

    await open(review, page, '#/deck?id=' + HOME);
    const publicSheet = await openExport(page);
    await publicSheet.locator('summary').click();
    assert(await publicSheet.getByRole('button', {name:'Download decklist', exact:true}).isVisible());
    assert.equal(await publicSheet.getByRole('button', {name:'Print missing-card proxies', exact:true}).count(), 0);
    await publicSheet.getByRole('button', {name:'Close', exact:true}).click();
    return {missing, text_fallback_cards:printed.textCards.length, page_sizes:printed.pages, dimensions_mm:dimensions,
      private_collection_not_printable:true};
  } finally {
    await context.close();
  }
}

async function checkDeckRecords(review, context, page, currentList) {
  await open(review, page, '#/deck?id=' + HOME);
  const more = page.getByRole('button', {name:'More for this deck', exact:true});
  const sheet = await openExport(page);
  const copy = sheet.getByRole('button', {name: 'Copy decklist', exact: true});
  assert.match(await copy.getAttribute('class'), /btn-primary/);
  const extras = sheet.locator('details');
  assert.equal(await extras.evaluate(node => node.open), false);
  await page.evaluate(() => {
    navigator.clipboard.writeText = async text => {
      if (window.testClipboardDenied) throw new DOMException('Fixture clipboard denied', 'NotAllowedError');
      window.testClipboard = text;
    };
    window.print = () => {
      window.testPrint = document.querySelector('.print-sheet pre').innerText;
      window.dispatchEvent(new Event('afterprint'));
    };
  });
  await copy.click();
  assert.equal((await page.evaluate(() => window.testClipboard)).trimEnd(), currentList);
  const [file] = await Promise.all([page.waitForEvent('download'),
    sheet.getByRole('button', {name: 'Download decklist'}).click()]);
  assert.equal(file.suggestedFilename(), 'commander-woodland-council-target.txt');
  const saved = await fs.readFile(await file.path(), 'utf8');
  assert.equal(saved.trimEnd(), currentList);
  await extras.locator('summary').click();
  await page.evaluate(() => { window.testClipboardDenied = true; });
  await extras.getByRole('button', {name:'Copy with categories', exact:true}).click();
  const manual = page.getByRole('dialog', {name:'Copy the decklist with categories'});
  const area = manual.getByRole('textbox', {name:'Decklist with categories to copy'});
  await area.waitFor();
  const copied = await area.evaluate(node => ({value:node.value, start:node.selectionStart, end:node.selectionEnd,
    focused:document.activeElement === node}));
  assert.equal(copied.value.trimEnd(), currentList.replace('1 Llanowar Elves (SFT) 1', '1 Llanowar Elves (SFT) 1 #Ramp'));
  assert.deepEqual([copied.start, copied.end, copied.focused], [0, copied.value.length, true]);
  await page.screenshot({path:path.join(review.out, 'categorized-copy-fallback.png')});
  await manual.getByRole('button', {name:'Done', exact:true}).click();
  await extras.getByRole('button', {name: 'Print play sheet', exact: true}).click();
  assert.equal((await page.evaluate(() => window.testPrint)).trimEnd(), currentList);
  const [playFile] = await Promise.all([page.waitForEvent('download'),
    extras.getByRole('button', {name:'Download play sheet', exact:true}).click()]);
  assert.equal(playFile.suggestedFilename(), 'commander-woodland-council-target-play-sheet.html');
  const playText = await fs.readFile(await playFile.path(), 'utf8');
  const offline = await page.evaluate(html => {
    const document = new DOMParser().parseFromString(html, 'text/html');
    return {list:document.querySelector('pre').textContent, links:document.querySelectorAll('a, script, img').length,
      title:document.querySelector('h1').textContent};
  }, playText);
  assert.equal(offline.list.trimEnd(), currentList);
  assert.equal(offline.links, 0);
  assert.match(offline.title, /Woodland council/);
  assert(!playText.includes('Check the green divider.'), 'Current play sheet contains an archived availability note');

  // Route within the running app so the dialog cleanup is exercised without replacing the document.
  await page.evaluate(() => { location.hash = '#/help'; });
  await sheet.waitFor({state:'hidden'});
  await page.getByRole('heading', {name:'Help', exact:true}).waitFor();
  await open(review, page, '#/deck?id=' + HOME);
  await more.click();
  await page.getByRole('menuitem', {name: 'History', exact: true}).click();
  await page.getByRole('button', {name: 'Created the deck', exact: true}).click();
  const revision = page.locator('dialog[open]');
  const savedList = revision.locator('.history-compare');
  assert.equal(await savedList.evaluate(node => node.open), false);
  await savedList.locator('summary').click();
  await savedList.getByRole('heading', {name: 'Commander', exact: true}).waitFor();
  assert.match(await savedList.getByRole('button', {name: /Harmonize/}).innerText(), /SFT 9/);
  assert.match(await savedList.getByRole('button', {name: /Forest/}).innerText(), /92/);

  let writes = 0;
  const countDeckWrite = request => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/deck/save') writes++;
  };
  page.on('request', countDeckWrite);
  try {
    await revision.getByRole('button', {name: 'Open list as a draft', exact: true}).click();
    await page.waitForFunction(() => document.querySelector('input[aria-label="Copies of Forest"]')?.value === '92');
    assert.equal(await page.locator('input[aria-label="Copies of Harmonize"]').inputValue(), '1');
    await page.getByRole('button', {name: 'Undo last change', exact: true}).click();
    await page.waitForFunction(() => document.querySelector('input[aria-label="Copies of Forest"]')?.value === '93');
    assert.equal(await page.locator('input[aria-label="Copies of Harmonize"]').count(), 0);
    assert.equal(writes, 0);
    assert.equal(listText((await readDeck(review, context, HOME)).sections), currentList);
  } finally {
    page.off('request', countDeckWrite);
  }
  return {copied_and_downloaded_list:true, categorized_clipboard_fallback:true, print_in_other_formats:true,
    offline_play_sheet:true, closed_on_navigation:true, saved_list_in_one_step:true,
    historical_printing: 'SFT 9', historical_draft_undone: true};
}

async function checkHistoryRecovery(review, page, report) {
  const recoveryRead = value => {
    const url = new URL(value, review.origin);
    return url.origin === review.origin && url.pathname === '/api/deck'
      && url.searchParams.get('id') === ARCHIVE_REVIEW;
  };
  const knownConsole = [];
  const listen = message => {
    if (message.type() === 'error' && message.location().url && recoveryRead(message.location().url)
        && /status of 500/.test(message.text())) knownConsole.push('Console error: ' + message.text());
  };
  page.on('console', listen);
  try {
    const [reply] = await Promise.all([
      page.waitForResponse(r => recoveryRead(r.url()) && r.request().method() === 'GET'),
      open(review, page, '#/deck?id=' + ARCHIVE_REVIEW),
    ]);
    assert.equal(reply.status(), 500);
    assert.equal((await reply.json()).history_available, true);
    await page.getByRole('link', {name:'View saved history', exact:true}).click();
    await page.getByRole('button', {name:'Created the deck', exact:true}).click();
    const savedList = page.locator('dialog[open] .history-compare');
    await savedList.getByText('View saved list', {exact:true}).click();
    assert.match(await savedList.getByRole('button', {name:/Forest/}).innerText(), /56/);
    assert.match(await savedList.getByRole('button', {name:/Llanowar Elves/}).innerText(), /SFT 1/);

    const http = report.http_errors.filter(error => error.status === 500 && recoveryRead(error.url));
    assert.equal(http.length, 1);
    report.http_errors.splice(report.http_errors.indexOf(http[0]), 1);
    if (review.options.strictConsole) {
      assert.equal(knownConsole.length, 1);
      const index = report.page_errors.indexOf(knownConsole[0]);
      assert(index >= 0);
      report.page_errors.splice(index, 1);
    }
    return {prior_cards_visible:true, expected_http_status:http[0].status, expected_console_errors:knownConsole.length};
  } finally {
    page.off('console', listen);
  }
}

async function addPersonalCopy(review, page, context, before) {
  const edit = () => review.readFixture(context, '/api/deck/edit?id=' + encodeURIComponent(PERSONAL));
  const revision = (await edit()).sha256;
  assert.match(revision, /^[0-9a-f]{64}$/);
  const banner = page.locator('.deck-avail');
  assert((await banner.innerText()).includes(before.owned.totals.missing + ' missing from recorded copies'));
  await open(review, page, '#/collection?space=user2');
  await page.getByRole('button', {name: 'Add a card', exact: true}).click();
  const sheet = page.locator('dialog[open]');
  await sheet.getByLabel('Card name', {exact: true}).fill('Harmonize');
  await sheet.getByRole('button', {name: 'Find its printings'}).click();
  assert.equal(await sheet.getByLabel('Language', {exact: true}).isVisible(), false);
  await post(page, '/api/collection/save', () => sheet.getByRole('button', {name: 'Add', exact: true}).click());
  const recordedCopies = async () => (await review.readFixture(context, '/api/collection/rows?space=user2'))
    .rows.filter(row => row.name === 'Harmonize');
  const added = await recordedCopies();
  assert.equal(added.length, 1);
  assert.deepEqual([added[0].set, added[0].collector_number, added[0].finish, Number(added[0].quantity)], ['sft', '9', 'nonfoil', 1]);
  assert.deepEqual([added[0].condition, added[0].language, added[0].notes], ['', '', '']);
  await open(review, page, '#/collection?space=user2');
  const search = page.getByRole('searchbox', {name: 'Search', exact: true});
  await search.fill('Harmonize');
  await search.press('Enter');
  await page.waitForFunction(() => new URLSearchParams(location.hash.split('?')[1]).get('q') === 'Harmonize');
  await page.getByRole('button', {name: 'Free now', exact: true}).click();
  const free = page.getByRole('button', {name: /^Harmonize, 1 free now/});
  await free.waitFor();
  await page.reload({waitUntil: 'domcontentloaded'});
  await free.waitFor();
  assert.equal(await search.inputValue(), 'Harmonize');
  const filters = page.getByRole('button', {name: 'Filter cards', exact: true});
  const colour = page.locator('#collection-color');
  assert.equal(await filters.getAttribute('aria-expanded'), 'false');
  assert.equal(await colour.isVisible(), false, 'Detailed collection filters start folded');
  await filters.click();
  await colour.waitFor({state: 'visible'});
  await filters.click();
  await page.getByRole('link', {name: 'Card list', exact: true}).click();
  const rowSearch = page.getByRole('searchbox', {name: 'Search the list', exact: true});
  await rowSearch.fill('SFT #9');
  await page.getByRole('button', {name: /^View Harmonize/}).click();
  const editCopies = page.getByRole('button', {name: 'Edit copies', exact: true});
  await editCopies.press('Enter');
  assert.equal(await sheet.getByRole('spinbutton', {name: 'Copies', exact: true}).inputValue(), '1');
  await sheet.getByRole('button', {name: 'One more', exact: true}).click();
  await sheet.getByText('Condition, language, notes & location', {exact: true}).click();
  await sheet.getByRole('combobox', {name: 'Language', exact: true}).selectOption('en');
  await post(page, '/api/collection/save', () => sheet.getByRole('button', {name: 'Save', exact: true}).click());
  await sheet.waitFor({state: 'hidden'});
  assert.equal(await rowSearch.inputValue(), 'SFT #9');
  assert(await editCopies.evaluate(node => node === document.activeElement), 'The saved row lost its Edit copies focus');
  const copies = await recordedCopies();
  assert.equal(copies.length, 1);
  assert.equal(Number(copies[0].quantity), 2);
  assert.equal(copies[0].language, 'en');
  await open(review, page, '#/deck?id=' + PERSONAL);
  const after = await readDeck(review, context, PERSONAL);
  const card = after.owned.rows.find(row => row.name === 'Harmonize');
  assert.equal(card.owned, 2);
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
  const tools = page.getByRole('button', {name:'Collection tools', exact:true});
  await tools.click();
  const menu = page.getByRole('menu');
  await menu.getByRole('menuitem', {name:'Download collection (CSV)', exact:true}).waitFor();
  assert.equal(await menu.getByRole('menuitem', {name:/trade|loan/i}).count(), 0);
  assert.equal(await menu.getByRole('menuitem', {name:'Import', exact:true}).count(), 0);
  await tools.click();
  await page.getByRole('button', {name:'Import', exact:true}).click();
  await page.getByRole('menuitem', {name:'Scan new copies', exact:true}).click();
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
  assert.equal(await page.locator('.deck-considering').count(), 0);
  await page.getByRole('link', {name:'Edit cards', exact:true}).click();
  await page.locator('.editor-considering-add').click();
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
    const panel = stats.locator('[aria-labelledby="' + id + '"]');
    const fold = panel.locator('..').locator(':scope > summary');
    if (id === 'h-curve') assert.equal(await panel.isVisible(), true);
    else {
      assert.equal(await panel.isVisible(), false);
      await fold.click();
    }
    readings[id] = await panel.innerText();
    assert.match(readings[id], /\d/, 'Expected an actual measurement for ' + id);
    if (id !== 'h-curve') await fold.click();
  }
  const commander = stats.locator('.commander-readiness');
  const ruleDetails = commander.locator('.commander-rules');
  assert.equal(await ruleDetails.evaluate(node => node.open), false);
  assert.match(await commander.locator('.commander-brackets').innerText(), /Detected minimum/);
  await ruleDetails.locator(':scope > summary').click();
  const rules = ruleDetails.locator('[aria-labelledby="h-commander"]');
  readings.rules = await rules.locator('p').first().innerText();
  readings.bracket = await rules.locator('.formula').innerText();
  assert.match(readings.bracket, /Minimum bracket/);
  await ruleDetails.locator(':scope > summary').click();
  const lands = stats.locator('summary').filter({hasText: /^Land count$/});
  await lands.click();
  readings.opening_lands = await stats.locator('.opening-lands').innerText();
  assert.match(readings.opening_lands, /%/);
  await lands.click();
  const oddsFold = stats.locator('summary').filter({hasText: /^Chance to draw$/});
  await oddsFold.click();
  const odds = stats.locator('[aria-labelledby="h-odds"]');
  await odds.getByRole('checkbox', {name: /Harmonize/}).check();
  await odds.getByRole('button', {name: 'On the play', exact: true}).click();
  await odds.getByRole('spinbutton').fill('1');
  readings.opening_draw = await odds.locator('.odds-result').innerText();
  assert.match(readings.opening_draw, /7\.1%/);
  await oddsFold.click();
  const roles = stats.locator('summary').filter({hasText: /^Card types and roles$/});
  await roles.click();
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
  await roles.click();
  await stats.locator('.verdict-strip').scrollIntoViewIfNeeded();
  await page.screenshot({path: path.join(review.out, profile + '-analysis.png')});
  await cards.click();
  return readings;
}

async function compare(page, {keepIdea = false, testBaseline, testProof} = {}) {
  await page.getByRole('button', {name: 'Compare lists', exact: true}).click();
  const sheet = page.getByRole('dialog', {name: 'Compare lists', exact: true});
  const table = sheet.getByRole('table', {name: 'Changes to cards and printings'});
  await table.waitFor();
  assert.match(await sheet.locator('.proposal-mana').innerText(), /Lands 92 to 93 · average mana value/);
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
    const estimates = [], starts = [];
    await page.route('**/api/variant/estimate?*', route => {
      const params = new URL(route.request().url()).searchParams;
      estimates.push([params.get('id'), params.get('against')]);
      return route.fulfill({json: {against:'gauntlet', sample:SAMPLE, available:true, opponents:2, default:'quick'}});
    });
    await page.route('**/api/variant/run', route => {
      starts.push(route.request().postDataJSON());
      return route.fulfill({status:202, json:{test:{test:TESTED_CHANGE}}});
    });
    await sheet.getByRole('button', {name:'Test this change'}).click();
    const test = page.getByRole('dialog', {name:'Simulate this change'});
    await test.getByText(/same 1v1 games against 2 decks/).waitFor();
    assert.deepEqual(estimates, [[HOME, 'gauntlet']]);
    assert.deepEqual(starts, []);
    await test.getByRole('button', {name:'Start', exact:true}).click();
    await test.getByRole('button', {name:'See the test'}).waitFor();
    assert.equal(starts.length, 1);
    const {list, ...launch} = starts[0];
    assert.deepEqual(launch, {id:HOME, version:'target', against:'gauntlet', profile:'matt',
      expected_card_sha:testBaseline, expected_sample:SAMPLE, mode:'quick'});
    assert.equal(list.Deck.find(row => row.name === 'Forest').qty, 93);
    assert.equal(list.Deck.some(row => row.name === 'Harmonize'), false);
    assert.equal([...list.Commander, ...list.Deck].reduce((sum,row) => sum + row.qty, 0), 100);
    testProof.cards = {Commander: list.Commander.map(row => [row.qty, row.name]), Main: list.Deck.map(row => [row.qty, row.name])};
    await test.getByRole('button', {name:'Keep editing'}).click();
  } else {
    await sheet.getByRole('button', {name: 'Keep editing'}).click();
  }
  return values;
}

async function reviewPairedEvidence(review, context, report, baseline, proof) {
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  review.observe(page, report.page_errors, report.http_errors);
  const result = structuredClone(variantTemplate), proposed = 'd'.repeat(64);
  const changes = {remove: [[1, 'Harmonize']], add: [[1, 'Forest']]};
  Object.assign(result.test, {test: TESTED_CHANGE, against: 'gauntlet:' + SAMPLE, by: 'Matt'});
  Object.assign(result.test.base, {id: HOME, card_sha: baseline, kind: 'commander', title: 'Woodland council'});
  Object.assign(result.test.variant, {card_sha: proposed, changes, cards: proof.cards});
  result.sample = SAMPLE;
  let listReads = 0;
  try {
    await page.route('**/api/variants?*', route => {
      assert.equal(new URL(route.request().url()).searchParams.get('id'), HOME);
      listReads++;
      return route.fulfill({json: {tests: [{test: TESTED_CHANGE, changes, against:'gauntlet', delta: .03, low: .01,
        high: .05, verdict:'better', version:'target', games_per_opponent: 200}]}});
    });
    await page.route('**/api/variant?*', route => {
      assert.equal(new URL(route.request().url()).searchParams.get('test'), TESTED_CHANGE);
      return route.fulfill({json: result});
    });
    await open(review, page, '#/deck?id=' + HOME);
    await page.getByRole('tab', {name: 'Analysis', exact: true}).click();
    await page.locator('.deck-tests > summary').click();
    assert.equal(listReads, 0);
    await page.locator('summary').filter({hasText: /^Saved change tests$/}).click();
    await page.waitForURL(url => new URLSearchParams(url.hash.split('?')[1]).get('part') === 'tests');
    const saved = page.locator('#sec-tests a.vt-test-link');
    assert.match(await saved.innerText(), /Harmonize.*Forest/s);
    await saved.click();
    await page.waitForURL(url => url.hash === '#/variant?test=' + TESTED_CHANGE);
    assert(!new RegExp(baseline.slice(0, 8)).test(await page.locator('.vt-by').innerText()));
    await page.locator('.vt-how > summary').click();
    assert.match(await page.locator('.vt-how').innerText(), new RegExp(`${baseline.slice(0, 8)}.*${proposed.slice(0, 8)}`));
    assert.match(await page.locator('.vt-verdict h2').innerText(), /\+3\.0 points/);
    const recipe = page.locator('.vt-tested-list');
    await recipe.locator('summary').click();
    assert.deepEqual(await recipe.getByRole('listitem').allTextContents(),
      [...proof.cards.Commander, ...proof.cards.Main].map(([qty, name]) => `${qty} × ${name}`));
    const breakdown = page.locator('.vt-rows').filter({has: page.locator('.vt-list')});
    await breakdown.getByText('Red Burn', {exact: true}).waitFor();
    assert.match(await breakdown.innerText(), /opponent list could not be read/);
    await page.goBack();
    await saved.waitFor();
    return {test: TESTED_CHANGE, baseline, proposal: proposed, returns_to_saved_change_tests: true};
  } finally {
    await page.close();
  }
}

async function reviewManaSwap(review, report, {width, height, large = false}) {
  const context = await review.context({width, height, coarse: true, theme: large ? 'dark' : 'light'});
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  review.observe(page, report.page_errors, report.http_errors);
  try {
    const before = await readDeck(review, context, MANA_REVIEW);
    const blue = before.stats.colours.colours.find(colour => colour.colours === 'U');
    assert.equal(blue.ok, false);
    assert.equal(blue.land_sources, 1);
    await open(review, page, '#/deck?id=' + MANA_REVIEW);
    if (large) await page.evaluate(() => { document.documentElement.style.fontSize = '200%'; });
    await page.getByRole('tab', {name: 'Analysis', exact: true}).click();
    const colour = page.locator('details.analysis-detail').filter({
      has: page.locator('section[aria-labelledby="h-colours"]'),
    });
    const sources = page.locator('.verdict-strip').getByRole('button', {name: 'Inspect sources', exact: true});
    await assertFindingShortcutStyle(sources);
    await sources.press('Enter');
    assert(await colour.evaluate(node => node.open && document.activeElement === node.querySelector('summary')),
      'A verdict action should open and focus its finding');
    await colour.locator('summary').filter({hasText: /^Free dual lands for blue$/}).click();
    const candidate = colour.locator('.swap-row').filter({hasText: 'Synthetic woodland shore'});
    assert.match(await candidate.innerText(), /1 free · for 1 Forest/);
    await candidate.getByRole('button', {name: /^Propose Synthetic woodland shore for Forest/}).click();
    await page.waitForURL(url => url.hash.startsWith('#/edit?'));
    await page.getByRole('button', {name: 'Compare lists', exact: true}).click();
    const sheet = page.getByRole('dialog', {name: 'Compare lists', exact: true});
    const table = sheet.getByRole('table', {name: 'Changes to cards and printings'});
    await table.waitFor();
    const forest = table.getByRole('row').filter({has: page.getByRole('rowheader', {name: 'Forest', exact: true})});
    const shore = table.getByRole('row').filter({has: page.getByRole('rowheader', {name: 'Synthetic woodland shore', exact: true})});
    assert.deepEqual(await forest.locator('td.num > span:first-child').allTextContents(), ['53', '52']);
    assert.deepEqual(await shore.locator('td.num > span:first-child').allTextContents(), ['0', '1']);
    assert.equal((await shore.locator('.compare-difference-printing').innerText()).trim(), 'SFT 13');
    assert.match(await sheet.locator('.proposal-mana').innerText(), /blue land sources 1 to 2/i);
    assert(await forest.getByRole('rowheader').evaluate(node => {
      const bounds = node.getBoundingClientRect();
      const scrollArea = node.closest('.sheet-body').getBoundingClientRect();
      return bounds.top >= scrollArea.top && bounds.bottom <= scrollArea.bottom;
    }), 'The comparison starts with its card differences below the visible area');
    assert.deepEqual((await readDeck(review, context, MANA_REVIEW)).sections, before.sections);
    assert(await sheet.locator('.sheet-body').evaluate(node => node.scrollWidth <= node.clientWidth + 1),
      'The proposed list expands the comparison beyond the sheet');
    report.mana_swaps_from_analysis.push({width, large, blue_lands: [1, 2], reviewed_printing: 'SFT 13'});
    await page.screenshot({path: path.join(review.out, `analysis-proposed-swap-${width}.png`)});
  } catch (error) {
    report.mana_swap_stage = (await page.locator('#main').innerText({timeout: 1000}).catch(() => '')).slice(-3000);
    throw error;
  } finally {
    await context.close();
  }
}

async function initialAnalysisAction(action) {
  await action.waitFor();
  const bounds = await action.evaluate(node => {
    const {top, bottom} = node.getBoundingClientRect();
    const tabsBottom = document.querySelector('.deck-tabs').getBoundingClientRect().bottom;
    const tabbar = document.getElementById('tabbar');
    const viewportBottom = tabbar?.getClientRects().length ? tabbar.getBoundingClientRect().top : innerHeight;
    return {top, bottom, tabsBottom, viewportBottom};
  });
  assert(bounds.top >= bounds.tabsBottom && bounds.bottom <= bounds.viewportBottom,
    `${await action.innerText()} must appear in the first Analysis view: ${JSON.stringify(bounds)}`);
  return bounds;
}

async function assertFindingShortcutStyle(action) {
  assert.deepEqual(await action.evaluate(button => [
    getComputedStyle(button).textDecorationLine,
    getComputedStyle(button).textDecorationStyle,
    getComputedStyle(button, '::after').content,
  ]), ['underline', 'dotted', 'none'], await action.innerText());
}

async function openAnalysisFinding(action, summary) {
  await assertFindingShortcutStyle(action);
  assert.equal(await summary.evaluate(node => node.parentElement.open), false);
  await action.press('Enter');
  const opened = await summary.evaluate(node => {
    const box = node.getBoundingClientRect();
    return {
      open: node.parentElement.open,
      focused: document.activeElement === node,
      heading_top: box.top,
      heading_unobscured: node.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)),
    };
  });
  assert(opened.open && opened.focused && opened.heading_unobscured,
    `${await summary.innerText()} must open and receive focus above the sticky navigation: ${JSON.stringify(opened)}`);
  return opened;
}

async function reviewHealthyLandCount(review, report, {width, height, textScale = 100}) {
  const context = await review.context({width, height, coarse: width < 600, theme: 'light'});
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(8500);
    review.observe(page, report.page_errors, report.http_errors);
    const {stats} = await readDeck(review, context, LAND_REVIEW);
    assert.equal(stats.lands.effective, 20);
    assert.equal(stats.lands.verdict, 'ok');
    await open(review, page, '#/deck?id=' + LAND_REVIEW);
    await page.evaluate(percent => { document.documentElement.style.fontSize = `${percent}%`; }, textScale);
    assert.equal(await page.getByRole('tab', {name: 'Cards', exact: true}).getAttribute('aria-selected'), 'true');
    await page.getByRole('tab', {name: 'Analysis', exact: true}).click();
    const verdict = page.locator('.verdict').filter({has: page.getByText('Lands', {exact: true})});
    const action = verdict.getByRole('button', {name: 'Inspect lands', exact: true});
    const entry = await initialAnalysisAction(action);
    assert.equal(await verdict.getByText('Lands', {exact: true}).evaluate(label =>
      Boolean(label.closest('a,button,[role=link],[role=button]'))), false);
    assert.equal(await verdict.locator('.verdict-value').innerText(), '20');
    assert.match(await verdict.locator('.verdict-hint').innerText(), /^Ok;/);
    assert.equal(await page.getByRole('button', {name: 'Pregame disclosures', exact: true}).count(), 0);
    const landCount = page.locator('[aria-labelledby="h-lands"]');
    const summary = landCount.locator('..').locator(':scope > summary');
    const route = page.url();
    const finding = await openAnalysisFinding(action, summary);
    assert.match(await landCount.innerText(), /This deck: 20/);
    assert.match(await landCount.innerText(), /chance of 2–4 lands in your opening seven/);
    assert.equal(page.url(), route);
    report.land_count_shortcuts.push({width, height, textScale, entry, finding});
  } finally {
    await context.close();
  }
}

async function reviewCommanderDisclosures(review, report, {width, height, textScale = 100, profile}) {
  review.select(profile);
  const theme = textScale === 200 ? 'dark' : 'light';
  const context = await review.context({width, height, coarse: width < 600, theme});
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(8500);
    review.observe(page, report.page_errors, report.http_errors);
    const cardData = await readDeck(review, context, COMMANDER_REVIEW);
    assert.equal(cardData.stats.commander.ok, false);
    assert(cardData.stats.commander.legality.banned.some(card => card.name === 'Black Lotus'));
    assert.deepEqual(cardData.stats.commander.bracket.game_changers.map(card => card.name), ['Farewell']);
    assert.equal(cardData.stats.commander.bracket.minimum, 3);
    await page.goto(review.pageUrl('#/deck?id=' + COMMANDER_REVIEW, theme));
    await page.evaluate(percent => { document.documentElement.style.fontSize = `${percent}%`; }, textScale);
    assert.equal(await page.getByRole('tab', {name: 'Cards', exact: true}).getAttribute('aria-selected'), 'true');
    await page.getByRole('tab', {name: 'Analysis', exact: true}).click();
    const table = page.locator('.commander-readiness');
    await table.getByRole('heading', {name: 'At the Commander table', exact: true}).waitFor();
    assert.match(await table.locator('.commander-brackets').innerText(), /Bracket 2.*Bracket 3/s);
    assert.match(await table.locator('.commander-brackets').innerText(), /Above the declared aim/);
    const verdict = page.locator('#sec-stats .verdict-strip');
    const originalVerdict = await verdict.innerText();
    const pregame = page.locator('#sec-stats').getByRole('button', {name: 'Pregame disclosures', exact: true});
    const pregameEntry = width >= 393 ? await initialAnalysisAction(pregame) : null;
    const effects = table.locator('#commander-pregame');
    assert.equal(await pregame.getAttribute('aria-controls'), await effects.getAttribute('id'));
    const effectsSummary = effects.locator(':scope > summary').filter({hasText: /^What opponents will face/});
    const route = page.url();
    const pregameFinding = await openAnalysisFinding(pregame, effectsSummary);
    await effects.getByRole('button', {name: 'Farewell', exact: true}).waitFor();
    assert.match(await effects.innerText(), /Game Changers:\s*Farewell/);
    assert.equal(await verdict.innerText(), originalVerdict);
    assert.equal(page.url(), route);
    await effectsSummary.press('Enter');
    assert.equal(await effects.evaluate(node => node.open), false);
    const deckRules = verdict.locator('.verdict').filter({hasText: 'Deck rules'});
    const shortcut = deckRules.getByRole('button', {name: 'Sources and limits', exact: true});
    await assertFindingShortcutStyle(shortcut);
    const about = table.locator(':scope > .commander-about');
    const sourceHeading = about.locator(':scope > summary');
    assert.equal(await shortcut.getAttribute('aria-controls'), await about.getAttribute('id'));
    assert.equal(await about.evaluate(node => node.open), false);
    const shortcutLayout = await shortcut.evaluate(node => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return {
        label_lines: range.getClientRects().length,
        label_width: range.getBoundingClientRect().width,
        button_width: node.getBoundingClientRect().width,
        tile_width: node.parentElement.getBoundingClientRect().width,
      };
    });
    if (width === 393) assert.equal(shortcutLayout.label_lines, 1, JSON.stringify(shortcutLayout));
    await shortcut.press('Enter');
    const sourcesCheck = await sourceHeading.evaluate(node => {
      const box = node.getBoundingClientRect();
      return {
        open: node.parentElement.open,
        focused: document.activeElement === node,
        heading_top: box.top,
        viewport_height: innerHeight,
        heading_unobscured: node.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)),
      };
    });
    assert(sourcesCheck.open && sourcesCheck.focused && sourcesCheck.heading_unobscured);
    assert.equal(await verdict.innerText(), originalVerdict);
    assert.equal(page.url(), route);
    assert.match(await about.innerText(), /Scryfall card data.*Commander Spellbook/s);
    await sourceHeading.press('Enter');
    assert.equal(await about.evaluate(node => node.open), false);
    if (profile === 'matt') {
      const rulesAction = verdict.getByRole('button', {name: 'Review rules', exact: true});
      await assertFindingShortcutStyle(rulesAction);
      await rulesAction.press('Enter');
      assert(await table.locator('.commander-rules[open] > summary').evaluate(node => node === document.activeElement));
      await table.locator('.commander-rules > summary').press('Enter');
    }
    await table.getByRole('link', {name: 'Review rules', exact: true}).press('Enter');
    const rules = table.locator('.commander-rules[open]');
    await rules.waitFor();
    assert.match(await rules.innerText(), /Banned.*Black Lotus/is);
    const heading = rules.getByRole('heading', {name: 'Commander rules', exact: true});
    assert(await heading.evaluate(node => node === document.activeElement), 'Review rules should focus the detailed check');
    await page.screenshot({path: path.join(review.out, `commander-rules-${width}-${textScale}.png`)});
    await effectsSummary.press('Enter');
    assert.equal(await effects.evaluate(node => node.open), true);
    await sourceHeading.click();
    assert.match(await about.innerText(), /Scryfall card data.*Commander Spellbook/s);
    const source = about.getByRole('link', {name: 'Commander brackets and Game Changers', exact: true});
    assert.equal(new URL(await source.getAttribute('href')).hostname.replace(/^www\./, ''), 'magic.wizards.com');
    const night = table.locator('.commander-night');
    if (profile === 'matt') await night.getByText(/Fixture Commander night/).waitFor();
    else assert.equal(await night.count(), 0, 'The public deck leaked the household venue');
    assert(await table.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await page.screenshot({path: path.join(review.out, `commander-disclosures-${width}-${textScale}.png`)});
    report.commander_disclosures.push({width, textScale, profile, banned_card: 'Black Lotus', game_changer: 'Farewell',
      pregame_shortcut: {entry: pregameEntry, finding: pregameFinding},
      sources_shortcut: {...sourcesCheck, ...shortcutLayout, verdict_preserved: true}});
  } finally {
    await context.close();
  }
}

run('deck-evaluation', async review => {
  const report = review.report;
  report.page_errors = [];
  report.http_errors = [];
  report.mana_swaps_from_analysis = [];
  report.land_count_shortcuts = [];
  report.commander_disclosures = [];
  const session = async profile => {
    review.select(profile);
    const context = await review.context({...SIZE, acceptDownloads: true});
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    review.observe(page, report.page_errors, report.http_errors);
    return {context, page};
  };

  let {context, page} = await session('matt');
  try {
    await reviewManaSwap(review, report, {width: 393, height: 852});
    if (!review.options.smoke) await reviewManaSwap(review, report, {width: 320, height: 700, large: true});
    await reviewHealthyLandCount(review, report, {width: 393, height: 852, textScale: 125});
    await reviewCommanderDisclosures(review, report, {width: 393, height: 852, profile: 'matt'});
    if (!review.options.smoke) {
      await reviewHealthyLandCount(review, report, {width: 1280, height: 900});
      await reviewCommanderDisclosures(review, report, {width: 1280, height: 900, profile: 'matt'});
      await reviewCommanderDisclosures(review, report, {width: 393, height: 852, textScale: 125, profile: 'matt'});
      await reviewCommanderDisclosures(review, report, {width: 320, height: 700, textScale: 200, profile: 'user2'});
      review.select('matt');
    }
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
    report.proxy_sheet = await checkProxySheet(review, report);
    await archives(review, page, false);
    report.personal_collection = await collectionAndVisits(review, page, 'user2');

    await context.close();
    ({context, page} = await session('matt'));
    await open(review, page, '#/deck?id=' + HOME);
    const homeFindings = await analysis(review, page, 'home');
    report.home_test = await deckBenchmark(review, context, HOME, 'matt');
    assert.deepEqual(emptyFindings, homeFindings);
    report.identical_findings = homeFindings;
    await page.getByRole('tab', {name: 'Analysis', exact: true}).click();
    await page.locator('.deck-tests > summary').click();
    await page.getByRole('link', {name: 'Test a proposed change', exact: true}).click();
    assert.equal(await page.getByRole('button', {name: /alternative list|owned-only version/i}).count(), 0);
    await page.getByRole('button', {name: 'Remove Harmonize', exact: true}).click();
    await page.getByRole('button', {name: 'One more Forest', exact: true}).click();
    const testProof = {};
    report.proposed = await compare(page, {testBaseline:report.home_test.tested_list, testProof});
    report.paired_evidence = await reviewPairedEvidence(review, context, report, report.home_test.tested_list, testProof);
    await page.getByRole('button', {name: 'More ways to save'}).click();
    await post(page, '/api/deck/draft', () => page.getByText('Save draft for later', {exact: true}).click());
    const unchanged = await readDeck(review, context, HOME);
    assert.equal(listText(unchanged.sections), sourceList);
    assert.deepEqual(box(unchanged), packed);

    await context.close();
    ({context, page} = await session('matt'));
    await open(review, page, '#/deck?id=' + HOME);
    await page.getByRole('link', {name: 'Edit cards', exact: true}).click();
    await page.getByText('A draft kept for later', {exact: true}).click();
    await page.getByRole('button', {name: 'Resume draft', exact: true}).click();
    await page.getByRole('heading', {name: 'You picked up the draft kept for later'}).waitFor();
    assert.deepEqual(await compare(page, {keepIdea:true}), report.proposed);
    const idea = await readDeck(review, context, 'commander/woodland-variation');
    assert.equal(idea.summary.status, 'idea');
    assert.equal(idea.sections.Deck.find(row => row.name === 'Forest').qty, 93);
    assert.equal(idea.sections.Deck.some(row => row.name === 'Harmonize'), false);
    assert.deepEqual(box(await readDeck(review, context, HOME)), packed);
    await saveWithDelayedReply(page);
    await page.waitForFunction(() => editor && !editor.dirty && !editor.dom.page.inert);
    const changed = await readDeck(review, context, HOME);
    assert.equal(changed.sections.Deck.find(row => row.name === 'Forest').qty, 93);
    assert.equal(changed.sections.Deck.some(row => row.name === 'Harmonize'), false);
    assert.equal(listText(idea.sections), listText(changed.sections));
    assert.equal(changed.assembled.changed, true);
    assert.deepEqual(box(changed), packed);
    assert.equal(await archives(review, page, true), table);
    report.deck_records = await checkDeckRecords(review, context, page, listText(changed.sections));
    report.history_recovery = await checkHistoryRecovery(review, page, report);
    report.unchanged_box = packed;
    report.pending_save = {submitted_quantity: 93, later_row_click_ignored: true, editor_unlocked: true};
    assert.deepEqual(report.page_errors, []);
    assert.deepEqual(report.http_errors, []);
  } catch (error) {
    const sheet = page.locator('dialog[open]');
    const content = await sheet.count() ? sheet.last() : page.locator('#main');
    report.stage = (await content.innerText({timeout: 1000}).catch(() => '')).slice(-3000);
    report.failure_line = error.stack?.match(/deck-evaluation\.js:(\d+:\d+)/)?.[1];
    throw error;
  } finally {
    await context.close();
  }
});
