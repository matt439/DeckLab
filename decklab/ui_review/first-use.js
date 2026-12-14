'use strict';
// First-use guidance and writable intake over an owned disposable collection.
const path = require('node:path');
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const {run} = require('./common.js');
const {checkHandsFreeReview} = require('./shared-audits.js');
const {scanRequestBody} = require('./scanner-mode-switch.js');
const {installSyntheticCamera} = require('./shared-audit-camera.js');
const {verifyScannerGlare} = require('./scanner-glare.js');

async function post(page, endpoint, action) {
  const [response] = await Promise.all([
    page.waitForResponse(reply => new URL(reply.url()).pathname === endpoint && reply.request().method() === 'POST'),
    action(),
  ]);
  assert(response.ok(), endpoint + ' failed with ' + response.status());
  return response.json();
}

async function openScanTabCamera(page) {
  await page.getByRole('link', {name: 'Scan', exact: true}).click();
  await page.waitForFunction(() => Boolean(document.querySelector('dialog[open]') || document.querySelector('[data-open-scanner]')));
  if (!(await page.locator('dialog[open]').count())) {
    await page.getByRole('button', {name: 'Open camera', exact: true}).click();
  }
}

async function openIntake(page, method) {
  await page.getByRole('button', {name: 'Import', exact: true}).click();
  await page.getByRole('menuitem', {name: new RegExp('^' + method.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '…?$')}).click();
  return page.locator('dialog[open]').last();
}

async function denyCamera(page) {
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException('Declined in disposable camera fixture', 'NotAllowedError');
    };
  });
}

async function checkUnmarkedSetReview(page, review) {
  const sheet = await openIntake(page, 'Scan new copies');
  const lookup = sheet.getByText('Identify a set without adding a card', {exact:true});
  const catalogue = await post(page, '/api/collection/scan/sets', () => lookup.click());
  assert.equal(catalogue.source, 'local_index');
  await sheet.getByRole('searchbox', {name:'Search all paper sets by name or code'}).fill('fdn');
  await sheet.getByRole('button', {name:'Foundations (FDN)'}).click();
  await sheet.getByText('Selected Foundations (FDN).').waitFor();
  assert.equal(await sheet.getByRole('button', {name:'Review 1 card', exact:true}).count(), 0);
  await lookup.click();

  await sheet.getByPlaceholder("The card's exact name").fill('Black Lotus');
  await sheet.getByRole('button', {name:'Find its printings', exact:true}).click();
  const unmarked = sheet.locator('details.col-scan-unmarked');
  const previousSize = page.viewportSize();
  await page.setViewportSize({width:393,height:852});
  await unmarked.getByText('No set symbol on this card?', {exact:true}).click();
  const beta = unmarked.getByRole('button', {name:/^Choose Limited Edition Beta.*LEB 233.*Non-?foil/i});
  await beta.waitFor();
  assert(await unmarked.getByRole('button', {name:/Limited Edition Alpha.*LEA 232/i}).isVisible());
  assert(await unmarked.getByRole('button', {name:/Unlimited Edition.*2ED 233/i}).isVisible());
  await unmarked.scrollIntoViewIfNeeded();
  for (const button of await unmarked.getByRole('button').all()) {
    assert.match(await button.innerText(), /^Choose .*\n.*Non-?foil/i);
    const box = await button.boundingBox();
    assert(box && box.height >= 44 && box.x >= 0 && box.x + box.width <= 393);
    assert(await button.evaluate(node => {
      const style = getComputedStyle(node);
      return parseFloat(style.borderTopWidth) >= 1 && style.borderTopStyle === 'solid' &&
        style.borderTopColor !== 'transparent' && style.borderTopColor !== 'rgba(0, 0, 0, 0)';
    }));
  }
  await page.screenshot({path:path.join(review.out, 'unmarked-set-choice.png'), animations:'disabled'});
  await beta.click();
  await sheet.getByRole('button', {name:'Review 1 card', exact:true}).waitFor();
  await sheet.getByRole('button', {name:'Cancel', exact:true}).click();
  await sheet.getByRole('button', {name:'Discard batch', exact:true}).click();
  await page.setViewportSize(previousSize);
}

async function collectionEntryPoints(page, {empty = false} = {}) {
  const single = page.getByRole('button', {name: 'Add a card', exact: true});
  const intake = page.getByRole('button', {name: 'Import', exact: true});
  const mapTab = page.getByRole('link', {name: 'Storage map', exact: true});
  const {width, height} = page.viewportSize();
  for (const action of (empty ? [single, intake] : [single, intake, mapTab])) {
    await action.waitFor();
    const box = await action.boundingBox();
    assert(box && box.x >= 0 && box.y >= 0 && box.x + box.width <= width && box.y + box.height <= height,
      'The intake and view actions should fit in the first viewport');
  }
  assert.equal(await page.getByRole('button', {name: 'Collection tools', exact: true}).getAttribute('aria-expanded'), 'false');
  assert.equal(await page.locator('dialog[open]').count(), 0);
  return {single, intake};
}

function checkedRow(answer, set, number) {
  const row = answer.rows.find(item => item.set === set && item.collector_number === number && item.finish === 'nonfoil');
  assert(row, 'No saved fixture row for ' + set + ' ' + number);
  return [row.name, Number(row.quantity), row.condition, row.language];
}

async function verifyLiveIntake(review, context, page) {
  const rowsPath = '/api/collection/rows?space=home';
  const before = await review.readFixture(context, rowsPath);
  await installSyntheticCamera(page, true);
  await openScanTabCamera(page);
  const batch = page.locator('dialog[open]').last();
  const camera = batch.getByRole('region', {name:'Live camera', exact:true});
  const add = batch.getByRole('button', {name:'Add', exact:true, pressed:true});
  const audit = batch.getByRole('button', {name:'Audit', exact:true});
  await add.waitFor();
  // The initial preview has its own video while the collection loads. The Add
  // batch's review control and ready guide appear after the camera handoff.
  await camera.locator('.col-scan-tray-button').waitFor();
  await camera.locator('.col-scan-live-guide[data-state="ready"]').waitFor();
  const originalSize = page.viewportSize();
  for (const [width, height] of [[320, 568], [393, 852]]) {
    await page.setViewportSize({width, height});
    for (const task of [add, audit]) {
      const box = await task.boundingBox();
      assert(box && box.height >= 44 && box.width >= 44 && box.x >= 0 && box.x + box.width <= width
        && box.y >= 0 && box.y + box.height <= height, 'Camera modes must fit at ' + width);
    }
    await page.screenshot({path:path.join(review.out, 'scan-add-live-' + width + '.png'), animations:'disabled'});
  }
  await page.setViewportSize(originalSize);
  await checkHandsFreeReview(review, page, batch, 'matt');
  await page.evaluate(() => { window.auditFixtureCard = false; });
  await camera.getByRole('button', {name:'Start live camera', exact:true}).click();
  await camera.locator('.col-scan-tray-button').click();
  const staged = await post(page, '/api/collection/import/preview', () =>
    batch.getByRole('button', {name:'Review import', exact:true}).click());
  assert.equal(staged.adds.cards, 4);
  assert.equal((await review.readFixture(context, rowsPath)).sha256, before.sha256);
  await batch.getByRole('button', {name:'Back to the scanned list', exact:true}).click();
  await batch.getByRole('button', {name:'Cancel', exact:true}).click();
  await batch.getByRole('button', {name:'Discard batch', exact:true}).click();
}

async function verifyLiveDecisions(review, context, page) {
  const inventory = () => review.readFixture(context, '/api/collection/rows?space=home');
  const before = await inventory();
  await installSyntheticCamera(page, true);
  review.select('matt', 'scan-name-only');
  await openScanTabCamera(page);
  const batch = page.locator('dialog[open]').last();
  const camera = batch.getByRole('region', {name:'Live camera', exact:true});
  const editor = camera.getByRole('region', {name:'Check captured card', exact:true});
  const ready = camera.locator('.col-scan-live-guide[data-state="ready"]');
  await ready.waitFor();
  const cameraUrl = page.url();
  const track = await camera.locator('video').evaluateHandle(video => video.srcObject.getVideoTracks()[0]);
  const dialogCount = await page.locator('dialog[open]').count();
  await page.evaluate(() => { window.auditFixtureCard = {name:'Printing Witness', collector:''}; });
  const strip = editor.getByRole('group', {name:'Printings of Printing Witness', exact:true});
  await strip.waitFor();
  await page.waitForFunction(node => node.querySelectorAll('button').length === 12, await strip.elementHandle());
  await strip.locator('img').first().evaluate(img => img.decode());
  const last = strip.getByRole('button').last();
  const number = /TST (\d+)/.exec(await last.getAttribute('aria-label'))[1];
  // The actual selection comes from the full paper catalogue, beyond the recognition shortlist.
  const firstView = await last.boundingBox();
  assert(firstView && (firstView.x >= 320 || firstView.x + firstView.width > 320));
  await page.screenshot({path:path.join(review.out, 'scan-choose-printing-320.png'), animations:'disabled'});
  const touch = await context.newCDPSession(page);
  try {
    const box = await strip.boundingBox();
    for (const [type, fraction] of [['touchStart', .9], ['touchMove', .7], ['touchMove', .5], ['touchMove', .1]]) {
      await touch.send('Input.dispatchTouchEvent', {type, touchPoints:[
        {x:box.x + box.width * fraction, y:box.y + box.height / 2}
      ]});
    }
    await touch.send('Input.dispatchTouchEvent', {type:'touchEnd', touchPoints:[]});
    await page.waitForFunction(node => node.scrollLeft > 0, await strip.elementHandle());
  } finally { await touch.detach(); }
  await page.evaluate(() => { window.auditFixtureCard = false; });
  await editor.getByRole('button', {name:'Tilt and rescan', exact:true}).click();
  const cancel = camera.getByRole('button', {name:'Cancel retry', exact:true});
  await cancel.waitFor();
  assert.equal(page.url(), cameraUrl);
  assert.equal(await page.locator('dialog[open]').count(), dialogCount);
  assert(await camera.locator('video').evaluate((video, original) =>
    video.srcObject?.getVideoTracks()[0] === original && original.readyState === 'live', track));
  await cancel.click();
  await strip.waitFor();
  await last.scrollIntoViewIfNeeded();
  await last.click();
  const foil = editor.getByRole('button', {name:'Foil', exact:true});
  await foil.click();
  await editor.waitFor({state:'hidden'});
  await ready.waitFor();

  review.select('matt', 'scan-missing-finish');
  await page.evaluate(() => { window.auditFixtureCard = {name:'Printing Witness', collector:'0101 TST EN'}; });
  const regular = editor.getByRole('button', {name:'Non-foil', exact:true});
  await regular.waitFor();
  assert(await foil.isVisible());
  assert.equal(await editor.getByRole('button', {name:'Etched', exact:true}).count(), 0);
  assert.equal(await strip.count(), 0);
  assert.equal(await editor.getByRole('searchbox').count(), 0);
  assert.equal(await editor.getByRole('textbox').count(), 0);
  await page.screenshot({path:path.join(review.out, 'scan-choose-finish-320.png'), animations:'disabled'});
  await regular.click();
  await camera.getByRole('button', {name:/^Review 2 scanned cards\. 2 pending/}).click();
  const preview = await post(page, '/api/collection/import/preview', () =>
    batch.getByRole('button', {name:'Review import', exact:true}).click());
  assert.deepEqual(preview.scan_changes.map(row => [row.collector_number, row.finish, row.after_quantity]).sort(),
    [['101', 'nonfoil', 1], [number, 'foil', 1]].sort());
  await batch.getByRole('button', {name:'Back to the scanned list', exact:true}).click();
  await batch.getByRole('button', {name:'Cancel', exact:true}).click();
  await batch.getByRole('button', {name:'Discard batch', exact:true}).click();
  assert.equal((await inventory()).sha256, before.sha256);
}

async function verifyTiltedIntake(review, context, page) {
  const url = '/api/collection/scan', reads = [];
  const before = await review.readFixture(context, '/api/collection/rows?space=home');
  page.on('request', request => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === url) reads.push(scanRequestBody(request));
  });
  await installSyntheticCamera(page, true);
  review.select('matt', 'scan-name-only');
  await openScanTabCamera(page);
  const batch = page.locator('dialog[open]').last();
  const camera = batch.getByRole('region', {name:'Live camera', exact:true});
  const editor = camera.getByRole('region', {name:'Check captured card', exact:true});
  await camera.locator('.col-scan-live-guide[data-state="ready"]').waitFor();
  const first = await post(page, url, () => page.evaluate(() => {
    window.auditFixtureCard = {name:'Printing Witness', collector:''};
  }));
  assert.equal(first.read.name, 'Printing Witness');
  assert.equal(first.read.name_exact, true);
  const retry = editor.getByRole('button', {name:'Tilt and rescan', exact:true});
  await retry.waitFor();
  assert.match(await editor.innerText(), /Live card 1/);
  for (const [fixture, marker, angle] of [['scan-mystic', 'mystic', -4],
    ['scan-missing-finish', {name:'Printing Witness', collector:'0101 TST EN'}, 4]]) {
    await retry.click();
    const inline = camera.locator('.col-scan-inline-retry');
    const capture = inline.getByRole('button', {name:/^Capture tilted card\b/});
    await capture.waitFor();
    assert.match(await inline.innerText(), /Printing Witness/);
    review.select('matt', fixture);
    const serial = await page.evaluate(({marker, angle}) => {
      window.auditFixtureCard = marker;
      window.auditCardPose = {x:80, y:180, scale:.9, angle};
      return window.auditDrawnFrames;
    }, {marker, angle});
    await page.waitForFunction(start => window.auditDrawnFrames >= start + 4, serial);
    const answer = await post(page, url, () => capture.click());
    const fresh = reads.at(-1);
    assert.equal(fresh.audit, undefined);
    assert.equal(fresh.footer, undefined);
    assert.equal(fresh.alternate_photo, undefined);
    assert(!reads.slice(0, -1).some(prior => [prior.photo, prior.alternate_photo].includes(fresh.photo)));
    if (fixture === 'scan-mystic') {
      assert.equal(answer.read.name, 'Elvish Mystic');
      await retry.waitFor();
      assert.match(await editor.innerText(), /Printing Witness/);
      assert.equal(await camera.locator('.col-scan-tally').innerText(), '0 pending · 1 to check');
    }
  }
  await editor.getByRole('button', {name:'Non-foil', exact:true}).click();
  await camera.getByRole('button', {name:/^Review 1 scanned card\. 1 pending/}).click();
  const preview = await post(page, '/api/collection/import/preview', () =>
    batch.getByRole('button', {name:'Review import', exact:true}).click());
  assert.equal(reads.length, 3);
  assert.deepEqual(preview.rows.map(row => [row.name, row.set, row.collector_number, Number(row.quantity)]),
    [['Printing Witness', 'tst', '101', 1]]);
  assert.equal((await review.readFixture(context, '/api/collection/rows?space=home')).sha256, before.sha256);
}

async function verifyScannedImport(review, context, page) {
  const rowsPath = '/api/collection/rows?space=home';
  const before = await review.readFixture(context, rowsPath);
  await page.goto(review.pageUrl('/#/library'));
  await denyCamera(page);
  await page.goto(review.pageUrl('/#/collection?open=scan'));
  const sheet = page.locator('dialog[open]').last();
  await sheet.getByPlaceholder("The card's exact name").waitFor();
  await sheet.getByText(/Camera access was declined/).waitFor();
  const photo = await fs.readFile(path.join(__dirname, '..', 'safari', 'card.jpg'));
  const result = await post(page, '/api/collection/scan', () => sheet.getByLabel('Take a photo of a card').setInputFiles({
    name: 'disposable-card.jpg', mimeType: 'image/jpeg', buffer: photo,
  }));
  assert.equal(result.space, 'home');
  assert.deepEqual(result.proposals.slice(0, 1).map(row => [row.set, row.collector_number, row.how]), [
    ['fdn', '227', 'name and number'],
  ]);
  await sheet.getByRole('status').filter({hasText: /Photo 1 captured/}).waitFor();
  await sheet.getByRole('status').filter({hasText: /Staged to add.*Llanowar Elves.*FDN 227/}).waitFor();
  await sheet.getByRole('button', {name: 'Review 1 card', exact: true}).waitFor();
  await sheet.getByPlaceholder("The card's exact name").fill('Elvish Mystic');
  await sheet.getByRole('button', {name: 'Find its printings', exact: true}).click();
  await sheet.getByRole('button', {name: /Elvish Mystic \(SFT 2\)/}).click();
  const openPreview = () => post(page, '/api/collection/import/preview', () =>
    sheet.getByRole('button', {name: 'Review 2 cards', exact: true}).click());
  const preview = await openPreview();
  assert.equal(preview.adds.cards, 2);
  assert.equal(preview.sha256, before.sha256);
  assert.equal((await review.readFixture(context, rowsPath)).sha256, before.sha256);
  await sheet.getByRole('heading', {name: 'Add scanned copies to the collection?', exact: true}).waitFor();
  await page.goBack();
  await sheet.getByRole('button', {name: 'Review 2 cards', exact: true}).waitFor();
  assert.deepEqual((await sheet.locator('.col-scan-pending .col-scan-what').allTextContents()).sort(),
    ['Elvish Mystic (SFT 2)', 'Llanowar Elves (FDN 227)']);
  assert.equal((await openPreview()).adds.cards, 2);
  const saved = await post(page, '/api/collection/import/apply', () =>
    sheet.getByRole('button', {name: 'Add 2 copies to collection', exact: true}).press('Enter'));
  assert.equal(saved.added.cards, 2);
  const after = await review.readFixture(context, rowsPath);
  assert.equal(after.sha256, saved.sha256);
  assert.deepEqual(checkedRow(after, 'fdn', '227'), ['Llanowar Elves', 1, '', 'en']);
  assert.deepEqual(checkedRow(after, 'sft', '2'), ['Elvish Mystic', 1, '', '']);
  await page.locator('#main').getByText(/Imported 2 cards/).waitFor();
  await page.waitForFunction(() => !history.state?.sheet && !document.querySelector('dialog[open]'));
  await page.goBack();
  assert.equal(new URL(page.url()).hash, '#/library', 'Back should return to the page before the scan link');
  await page.goto(review.pageUrl('/#/collection'));

  const duplicate = await openIntake(page, 'Scan new copies');
  await duplicate.getByText(/Camera access was declined/).waitFor();
  await post(page, '/api/collection/scan', () => duplicate.getByLabel('Take a photo of a card').setInputFiles({
    name: 'previously-owned.jpg', mimeType: 'image/jpeg', buffer: photo,
  }));
  const repeated = await post(page, '/api/collection/import/preview', () =>
    duplicate.getByRole('button', {name: 'Review 1 card', exact: true}).click());
  assert.deepEqual(repeated.scan_changes.map(row => [row.set, row.collector_number, row.before_quantity, row.after_quantity]),
    [['fdn', '227', 1, 2]]);
  assert(await duplicate.getByRole('button', {name: 'Add 1 copy to collection', exact: true}).isDisabled());
  await duplicate.getByRole('button', {name: 'Open audits', exact: true}).click();
  const targets = duplicate.locator('.scan-target-panel');
  await targets.getByRole('heading', {name:'What are you auditing?'}).waitFor();
  await targets.getByRole('button', {name:'Cancel', exact:true}).click();
  await duplicate.getByRole('button', {name:'Review 1 card', exact:true}).waitFor();
  await duplicate.getByRole('button', {name:'Cancel', exact:true}).click();
  await duplicate.getByRole('button', {name: 'Discard batch', exact: true}).click();
  assert.equal((await review.readFixture(context, rowsPath)).sha256, after.sha256);
  return after.sha256;
}

async function verifyFileImport(review, context, page) {
  const rowsPath = '/api/collection/rows?space=user2';
  const before = await review.readFixture(context, rowsPath);
  const sample = {name: 'fixture-card-list.txt', mimeType: 'text/plain', buffer: Buffer.from('1 Llanowar Elves (FDN) 227\n')};
  const sheet = await openIntake(page, 'Import a list');
  const preview = await post(page, '/api/collection/import/preview', () =>
    sheet.getByLabel('Collection file (.csv or .txt)').setInputFiles(sample));
  assert.equal(preview.sha256, before.sha256);
  assert.equal(preview.source_rows[0].line, 1, 'A headerless list begins with a card at line one');
  assert.equal(preview.adds.cards, 1);
  assert.deepEqual(preview.repeat_imports, []);
  assert.equal((await review.readFixture(context, rowsPath)).sha256, before.sha256);
  const apply = review.origin + '/api/collection/import/apply';
  let saved, writes = 0;
  const countWrite = request => {
    if (request.url() === apply && request.method() === 'POST') writes++;
  };
  page.on('request', countWrite);
  await page.route(apply, async route => {
    assert.equal(route.request().url(), apply);
    assert.equal(route.request().method(), 'POST');
    const response = await route.fetch({maxRedirects:0, maxRetries:0});
    assert(response.ok());
    saved = await response.json();
    await route.fulfill({response, json:{ok:true}});
  }, {times:1});
  await post(page, '/api/collection/import/apply', () =>
    sheet.getByRole('button', {name: 'Import 1 card', exact: true}).press('Enter'));
  assert.equal(saved.added.cards, 1);
  await sheet.getByRole('button', {name: 'Check import history', exact: true}).press('Enter');
  const currentCollection = sheet.getByRole('button', {name: 'View collection', exact: true});
  await currentCollection.waitFor();
  assert.equal(await sheet.getByRole('button', {name: 'Import 1 card', exact: true}).count(), 0);
  await page.screenshot({path:path.join(review.out, 'file-import-recovery.png'), animations:'disabled'});
  await currentCollection.press('Enter');
  await sheet.waitFor({state:'hidden'});
  const after = await review.readFixture(context, rowsPath);
  assert.equal(after.sha256, saved.sha256);
  assert.deepEqual(checkedRow(after, 'fdn', '227'), ['Llanowar Elves', 1, '', '']);
  const repeat = await openIntake(page, 'Import a list');
  const repeated = await post(page, '/api/collection/import/preview', () =>
    repeat.getByLabel('Collection file (.csv or .txt)').setInputFiles(sample));
  assert.equal(repeated.repeat_imports.length, 1);
  await repeat.getByRole('heading', {name: 'This file was already imported', exact: true}).waitFor();
  await repeat.getByRole('button', {name: 'Cancel', exact: true}).click();
  assert.equal((await review.readFixture(context, rowsPath)).sha256, after.sha256);
  page.off('request', countWrite);
  assert.equal(writes, 1);
}

async function qualifyIntake(review) {
  let savedHome;
  const operations = [['scan-save', 'matt', verifyScannedImport], ['file-save', 'user2', verifyFileImport]];
  if (review.browser.browserType().name() === 'chromium')
    operations.unshift(['scan-decisions', 'matt', verifyLiveDecisions], ['scan-tilt', 'matt', verifyTiltedIntake],
      ['scan-live', 'matt', verifyLiveIntake],
      ['glare-upright', 'matt', (r, c, p) => verifyScannerGlare(r, c, p, true)],
      ['glare-sideways', 'matt', (r, c, p) => verifyScannerGlare(r, c, p, false)]);
  for (const [mode, profile, operation] of operations) {
    const spec = {mode, width:mode === 'scan-decisions' ? 320 : 393, height:mode === 'scan-decisions' ? 568 : 900,
      coarse:true, theme:'light'};
    const result = {spec, status:'failed', page_errors:[], http_errors:[]};
    review.select(profile);
    const context = await review.context(spec);
    try {
      const page = await context.newPage();
      page.setDefaultTimeout(10000);
      review.observe(page, result.page_errors, result.http_errors);
      await page.goto(review.pageUrl('/#/collection'), {waitUntil:'domcontentloaded'});
      await collectionEntryPoints(page);
      const sha = await operation(review, context, page);
      if (mode === 'scan-save') savedHome = sha;
      assert.deepEqual(result.page_errors, []);
      assert.deepEqual(result.http_errors, []);
      result.png = spec.mode + '.png';
      await page.screenshot({path:path.join(review.out, result.png), animations:'disabled'});
      result.status = 'captured';
    } catch (error) {
      result.error = review.safeText(error.message);
    } finally {
      await context.close();
      review.report.results.push(result);
      review.save();
    }
  }
  if (savedHome) {
    review.select('matt');
    const context = await review.context({width:393, height:900, coarse:true});
    try {
      assert.equal((await review.readFixture(context, '/api/collection/rows?space=home')).sha256, savedHome,
        'Importing in a personal collection must leave the home collection unchanged');
    } finally {
      await context.close();
    }
  }
}

run('first-use', async review => {
  review.report.results = [];
  review.report.scope = 'Synthetic empty collection guidance and disposable intake saves with simulated OCR. No real profiles, photos, or device acceptance.';
  for (const mode of ['help','empty','import','pile']) for (const theme of ['light','dark'])
    for (const width of (review.options.smoke ? [393] : [393,820,1440])) {
      const spec = {mode,theme,width,height:900,coarse:width<1000};
      const result = {spec,status:'failed',page_errors:[],http_errors:[],console_errors:[]};
      let context;
      try {
        review.select('matt');context = await review.context({...spec,acceptDownloads:mode==='pile'});const page = await context.newPage();
        review.observe(page,result.page_errors,result.http_errors);
        page.on('console',message=>{if(message.type()==='error')result.console_errors.push(review.safeText(message.text()));});
        await page.route('**/api/collection?*',route=>route.fulfill({status:200,json:{
          space:'home',editable:true,total:0,page:1,pages:1,cards:[],sha256:'a'.repeat(64),warnings:[],
          filters:{},spaces:[{id:'home',name:'Home'}]}}));
        const target = mode==='help' ? '/#/help' : '/#/collection';
        await page.goto(review.pageUrl(target,theme),{waitUntil:'domcontentloaded'});
        if(mode==='help') {
          await page.getByRole('heading',{name:'Help',exact:true}).waitFor();
          const glossary = page.locator('section').filter({has: page.getByRole('heading',{name:'Deck Lab terms',exact:true})});
          await glossary.waitFor();
          assert((await glossary.innerText()).includes('Purchase list'));
          assert.equal(await page.locator('#help-recovery').evaluate(node => node.open), false);
        } else {
          const {single, intake} = await collectionEntryPoints(page, {empty: true});
          assert.equal(await page.getByRole('navigation',{name:'Collection view'}).count(),0);
          assert.equal(await page.getByRole('button',{name:'Filter cards'}).count(),0);
          const methods = ['Scan new copies','Import a list…','Add a precon…'];
          for(const name of methods) assert.equal(await page.getByRole('menuitem',{name,exact:true}).count(),0);
          if(mode==='empty') {
            await single.click();
            const sheet = page.locator('dialog[open]').last();
            await sheet.getByLabel('Card name',{exact:true}).waitFor();
            for(const name of methods) assert.equal(await sheet.getByRole('button',{name,exact:true}).count(),0);
            await sheet.locator('[data-action=cancel]').click();
          } else await intake.click();
          if(mode==='pile') {
            const importMenu = page.getByRole('menu');
            for(const name of methods) assert.equal(await importMenu.getByRole('menuitem',{name,exact:true}).count(),1);
            await page.screenshot({path:path.join(review.out,`guide-${width}-${theme}.png`),fullPage:false});
            await denyCamera(page);
            await importMenu.getByRole('menuitem',{name:'Scan new copies',exact:true}).click();
            let sheet=page.locator('dialog[open]').last();
            await sheet.getByText(/Camera access was declined/).waitFor();
            await sheet.getByRole('button',{name:'Find its printings',exact:true}).waitFor();
            assert(await sheet.getByLabel('Take a photo of a card',{exact:true}).isVisible());
            const batch = sheet.getByRole('button',{name:'Batch tools',exact:true});
            assert.equal(await batch.getAttribute('aria-expanded'),'false');
            const live = sheet.getByRole('button',{name:'Start live camera',exact:true});
            const files=sheet.getByLabel('Choose grid or scanner images',{exact:true});
            assert(await live.isVisible() && !await files.isVisible());
            await page.screenshot({path:path.join(review.out,`scan-${width}-${theme}.png`),fullPage:false});
            await batch.click();
            await live.waitFor();
            assert(await files.isVisible());
            assert(await files.evaluate(input=>input.multiple && input.accept==='image/*'));
            await batch.click();
            await page.route('**/api/printings?*', route=>route.fulfill({status:200,json:{
              name:'Llanowar Elves',printings:Array.from({length:21},(_,index)=>({set:'fdn',
                collector_number:String(207+index),set_name:'Foundations',finishes:['nonfoil']}))}}), {times:1});
            await sheet.getByPlaceholder("The card's exact name").fill('Llanowar Elves');
            await sheet.getByRole('button',{name:'Find its printings',exact:true}).click();
            await sheet.getByRole('button',{name:'Search all printings',exact:true}).click();
            const picker = page.locator('dialog[open]').last();
            await picker.getByRole('searchbox',{name:'Set and collector number'}).fill('0227');
            await picker.getByRole('button',{name:/^FDN 227\b.*Foundations, Nonfoil/i}).click();
            await sheet.getByRole('button',{name:'Review 1 card',exact:true}).waitFor();
            const download=page.waitForEvent('download');
            assert(!await sheet.getByRole('button',{name:'Download pending batch',exact:true}).isVisible());
            await batch.click();
            await sheet.getByRole('button',{name:'Download pending batch',exact:true}).click();
            const file=await download;
            assert(file.suggestedFilename().startsWith('pending-collection-'));
            const savedText=await fs.readFile(await file.path(),'utf8');
            assert.match(savedText, /^Llanowar Elves,fdn,227,nonfoil,1,/m);
            assert(!savedText.includes('data:image'));
            assert.equal(await file.failure(),null);
            assert((await sheet.innerText()).includes('Nothing was added now'));
            await batch.click();
            await page.route('**/api/collection/import/preview', route => route.fulfill({status:200,json:{
              token:'a'.repeat(32),format:'collection',sha256:'a'.repeat(64),
              rows:[{line:2,name:'Llanowar Elves',set:'fdn',collector_number:'227',finish:'nonfoil',quantity:1}],
              scan_changes:[{name:'Llanowar Elves',set:'fdn',collector_number:'227',finish:'nonfoil',
                before_quantity:2,after_quantity:3,changed_fields:[]}],
              problems:[],adds:{rows:1,cards:1},dropped_basics:0}}));
            await sheet.getByRole('button',{name:'Review 1 card',exact:true}).click();
            await sheet.getByRole('heading',{name:'Add scanned copies to the collection?',exact:true}).waitFor();
            const saveScan = sheet.getByRole('button',{name:'Add 1 copy to collection',exact:true});
            assert(await saveScan.isDisabled(), 'A previously recorded printing needs confirmation');
            await sheet.getByRole('checkbox',{name:'These are additional physical copies.',exact:true}).check();
            assert(await saveScan.isEnabled());
            assert.equal(await sheet.locator('input[type=file], .col-import-help').count(),0);
            const preview = sheet.getByRole('list',{name:'Owned quantities after adding'});
            assert((await preview.innerText()).includes('FDN 227'));
            assert((await preview.innerText()).includes('2 owned → 3 after adding'));
            assert.equal(await preview.getByRole('columnheader',{name:'Line',exact:true}).count(),0);
            await page.screenshot({path:path.join(review.out,`scan-review-${width}-${theme}.png`),fullPage:false});
            await sheet.getByRole('button',{name:'Back to the scanned list',exact:true}).click();
            for(const dismiss of [()=>page.keyboard.press('Escape'),()=>page.evaluate(()=>history.back()),
              ()=>sheet.getByRole('button',{name:'Close',exact:true}).click()]) {
              await dismiss();
              await sheet.getByRole('heading',{name:'Discard this batch?'}).waitFor();
              assert((await sheet.innerText()).includes('1 card'));
              await sheet.getByRole('button',{name:'Keep scanning',exact:true}).click();
              await sheet.getByRole('button',{name:'Review 1 card',exact:true}).waitFor();
            }
            await sheet.getByRole('button',{name:'Cancel',exact:true}).click();
            await sheet.getByRole('button',{name:'Discard batch',exact:true}).click();
            await intake.click();
            await page.getByRole('menu').waitFor({state:'visible'});
            await page.keyboard.press('Escape');
            assert.equal(await page.locator('dialog[open]').count(),0);
            if (width === 393 && theme === 'light') await checkUnmarkedSetReview(page, review);
          }
          if(mode==='import') {
            await page.getByRole('menuitem',{name:'Import a list…',exact:true}).click();
            const sheet = page.locator('dialog[open]').last();
            const file = sheet.locator('input[type=file]'), sourceHelp = sheet.locator('.col-import-help');
            await file.waitFor();
            assert((await file.boundingBox()).y < (await sourceHelp.boundingBox()).y, 'Import should open on the file picker');
            assert.equal(await sourceHelp.evaluate(node => node.open),false);
            await sourceHelp.locator('summary').click();
            const source = sourceHelp.getByRole('combobox',{name:'Export source'});
            await source.selectOption('ManaBox');
            assert(await sourceHelp.getByRole('link',{name:'ManaBox help'}).isVisible());
            await source.selectOption('Moxfield');
            assert(await sourceHelp.getByRole('link',{name:'Moxfield help'}).isVisible());
            assert.equal(await sourceHelp.getByRole('link',{name:'ManaBox help'}).count(),0);
            await sheet.getByRole('button',{name:'Download blank collection CSV',exact:true}).waitFor();
            assert((await sheet.innerText()).includes('name-only list'));
          }
        }
        await page.evaluate(()=>document.fonts.ready);
        result.overflow = await page.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth);
        assert.equal(result.overflow,false);
        result.png = `${mode}-${width}-${theme}.png`;
        await page.screenshot({path:path.join(review.out,result.png),fullPage:false,animations:'disabled'});
        assert.equal(result.page_errors.length,0);assert.equal(result.console_errors.length,0);
        assert(!result.http_errors.some(error=>error.category==='unexpected_http_error'));
        result.status='captured';
      } catch(error) {result.error=review.safeText(error.message);}
      finally {if(context)await context.close();review.report.results.push(result);review.save();}
      review.checkCancelled();
    }
  await qualifyIntake(review);
  const failed = review.report.results.filter(row => row.status !== 'captured');
  assert.deepEqual(failed.map(row => [row.spec.mode, row.error]), [], 'First-use capture failed');
});
