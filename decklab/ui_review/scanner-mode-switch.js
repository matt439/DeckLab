'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {installSyntheticCamera, holdNextScanResponse} = require('./shared-audit-camera.js');

/** A card is already on the table when Scan opens. Its late Add reply must stay with
 * Add while a collector selects a storage target and counts a different physical stack. */
async function checkScannerModes(review) {
  review.select('matt');
  const context = await review.context({width:393, height:852, coarse:true});
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const result = {case:'camera-first mode switching', profile:'matt', page_errors:[], http_errors:[]};
  const observed = [];
  page.on('request', request => {
    if (request.method() === 'POST') observed.push(new URL(request.url()).pathname);
  });
  review.observe(page, result.page_errors, result.http_errors);
  const button = (name) => page.getByRole('button', {name, exact:true});
  const inventory = () => review.readFixture(context, '/api/collection/rows?space=home');
  const waitFrames = async () => {
    const start = await page.evaluate(() => window.auditDrawnFrames);
    await page.waitForFunction(n => window.auditDrawnFrames >= n + 16, start);
  };
  async function selectStorage() {
    await button('Storage section').click();
    await page.getByRole('button', {name:/Household box/}).click();
  }
  async function checkMode(name) {
    await page.getByRole('button', {name, exact:true, pressed:true}).waitFor();
  }
  const reviewCount = (count, bucket) => page.getByRole('button', {
    name:new RegExp('^Review ' + count + ' scanned cards?\\. ' + count + ' ' + bucket + '\\b'),
  });
  try {
    await page.goto(review.pageUrl('/#/collection'));
    const before = await inventory();
    await installSyntheticCamera(page, true, true);
    await holdNextScanResponse(page);
    await page.getByRole('link', {name:'Scan', exact:true}).first().click();
    await checkMode('Add');
    await page.waitForFunction(() => Boolean(window.firstBurstAnswer));
    await page.evaluate(() => {
      const feed = [...document.querySelectorAll('video')].find(video => video.srcObject);
      window.firstCameraTrack = feed.srcObject.getVideoTracks()[0];
    });
    await button('Audit').click();
    await button('Storage section').waitFor();
    await page.evaluate(() => { window.auditFixtureCard = false; });
    await waitFrames();
    await page.evaluate(() => { window.auditFixtureCard = 'red'; });
    await waitFrames();
    assert.equal(observed.filter(p => p === '/api/collection/scan').length, 1);
    assert.equal(await page.evaluate(() => window.firstCameraTrack.readyState), 'live', 'The live feed should continue behind the chooser');
    await page.screenshot({path:path.join(review.out, 'scanner-audit-target-picker-393.png'), animations:'disabled'});
    await page.evaluate(() => { window.auditFixtureCard = false; });
    await waitFrames();
    await selectStorage();
    await page.evaluate(() => window.releaseScannerResponse());
    await checkMode('Audit');
    await reviewCount(0, 'counted').waitFor();
    review.select('matt', 'scan-mystic');
    await page.evaluate(() => { window.auditFixtureCard = 'mystic'; });
    await reviewCount(1, 'counted').waitFor();
    const active = page.locator('.col-scan-latest-name:visible');
    assert.match(await active.innerText(), /Elvish Mystic/);
    await page.screenshot({path:path.join(review.out, 'scanner-storage-bottom-tray-393.png'), animations:'disabled'});
    await page.evaluate(() => { window.auditFixtureCard = false; });
    await waitFrames();

    await button('Add').click();
    await checkMode('Add');
    await reviewCount(1, 'pending').waitFor();
    assert.match(await active.innerText(), /Llanowar Elves/, 'The late result retained its original Add batch');
    for (const [width, height] of [[320,568], [393,852]]) {
      await page.setViewportSize({width, height});
      await page.evaluate(() => new Promise(requestAnimationFrame));
      for (const control of [button('Add'), button('Audit'), reviewCount(1, 'pending')]) {
        const bounds = await control.boundingBox();
        assert(bounds && bounds.x >= 0 && bounds.y >= height / 2 &&
          bounds.x + bounds.width <= width + 1 && bounds.y + bounds.height <= height + 1,
          'Bottom tray control should fit before any scroll at ' + width + ': ' + JSON.stringify(bounds));
        assert(await control.evaluate(node => {
          const rect = node.getBoundingClientRect();
          return node.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2));
        }), 'Bottom tray control was obscured at ' + width);
      }
      await page.screenshot({path:path.join(review.out, 'scanner-add-bottom-tray-' + width + '.png'), animations:'disabled'});
    }

    await button('Audit').click();
    await selectStorage();
    await reviewCount(1, 'counted').waitFor();
    assert.match(await active.innerText(), /Elvish Mystic/, 'The same section recovers its own audit batch');
    assert.equal(await page.evaluate(() => window.firstCameraTrack.readyState), 'live');
    assert.equal(observed.filter(p => p === '/api/collection/scan').length, 2);
    // Keep an older partial read pending while scanning two complete printings in the resumed audit.
    for (const [fixtureCase, total] of [['scan-missing-set', 2], ['complete', 3], ['complete', 4]]) {
      review.select('matt', fixtureCase);
      await page.evaluate(() => { window.auditFixtureCard = true; });
      const count = total - 1;
      await page.getByRole('button', {name:new RegExp('^Review ' + total + ' scanned cards. ' + count + ' counted · 1 to check')}).waitFor();
      if (total < 4) {
        await page.evaluate(() => { window.auditFixtureCard = false; });
        await waitFrames();
      }
    }
    assert.match(await active.innerText(), /Llanowar Elves/);
    await page.locator('.col-scan-main-camera .col-scan-live-snap').waitFor({state:'hidden'});
    await page.screenshot({path:path.join(review.out, 'collector-storage-4-scans-1-to-check-393.png'), animations:'disabled'});
    await page.evaluate(() => { window.auditFixtureCard = false; });
    await waitFrames();
    assert.equal((await inventory()).sha256, before.sha256, 'Switching modes must never write the inventory');
    await page.keyboard.press('Escape');
    await button('Discard batch').click();
    await page.waitForFunction(() => !document.querySelector('dialog[open]') && window.firstCameraTrack.readyState === 'ended');
    assert.equal(new URL(page.url()).hash.split('?')[0], '#/audit');
    await page.getByRole('link', {name:'Scan', exact:true}).first().click();
    await checkMode('Add');
    await reviewCount(0, 'pending').waitFor();
    assert.equal((await inventory()).sha256, before.sha256, 'Discarding the session clears Add and Audit without saving either batch');
    await page.keyboard.press('Escape');
    await page.locator('dialog[open]').waitFor({state:'hidden'});
    await page.getByRole('link', {name:'Collection', exact:true}).first().click();
    await button('Collection tools').click();
    await page.getByRole('menuitem', {name:'Storage map', exact:true}).click();
    await page.locator('.col-map-row .col-map-section').filter({hasText:'Household box'}).click();
    await page.locator('[data-section-scan]').click();
    await checkMode('Audit');
    await reviewCount(0, 'counted').waitFor();
    await page.getByRole('button', {name:/Household box/}).last().waitFor();
    assert.equal(await button('Storage section').count(), 0, 'An explicit storage target should open directly on its camera');
    assert(!observed.some(p => ['/api/collection/import/apply', '/api/collection/storage-map', '/api/deck/box-repair'].includes(p)));
    assert.deepEqual(result.page_errors, []);
    assert.deepEqual(result.http_errors, []);
    return result;
  } catch (error) {
    await page.screenshot({path:path.join(review.out, 'scanner-mode-switch-failure.png'), animations:'disabled'});
    throw new Error(error.message + '\n' + (await page.locator('body').innerText()).slice(-2300), {cause:error});
  } finally {
    await page.evaluate(() => window.releaseScannerResponse?.()).catch(() => {});
    await context.close();
    review.select('user1');
  }
}

module.exports = {checkScannerModes};
