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
    name: bucket === 'counted'
      ? new RegExp('^Review ' + count + ' scanned cards?\\. ' + count + ' of 3 expected · 2 by hand\\b')
      : new RegExp('^Review ' + count + ' scanned cards?\\. ' + count + ' ' + bucket + '\\b'),
  });
  async function checkBottomControl(control, width, height) {
    const bounds = await control.boundingBox();
    assert(bounds && bounds.x >= 0 && bounds.y >= height / 2 &&
      bounds.x + bounds.width <= width + 1 && bounds.y + bounds.height <= height + 1,
      'Bottom tray control should fit before any scroll at ' + width + ': ' + JSON.stringify(bounds));
    assert(await control.evaluate(node => {
      const rect = node.getBoundingClientRect();
      return node.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2));
    }), 'Bottom tray control was obscured at ' + width);
  }
  try {
    await page.goto(review.pageUrl('/#/collection'));
    const before = await inventory();
    await installSyntheticCamera(page, true, true);
    await holdNextScanResponse(page);
    await page.getByRole('link', {name:'Scan', exact:true}).first().click();
    await checkMode('Add');
    await page.locator('.scan-target-badge:visible').filter({hasText:'Add to collection'}).waitFor();
    const stopPill = page.locator('.col-scan-stop:visible');
    await stopPill.waitFor();
    assert.equal(await stopPill.evaluate(node => getComputedStyle(node, '::after').content), '"Stop"');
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
    const storageTray = reviewCount(0, 'counted');
    await storageTray.waitFor();
    assert.equal(await storageTray.locator('.col-scan-tray-count').innerText(), 'Review 0/3');
    await page.locator('.col-scan-hud-count:visible').filter({hasText:'0 / 3 expected'}).waitFor();
    review.select('matt', 'scan-mystic-star');
    const uncertainRead = page.waitForResponse(reply =>
      reply.request().method() === 'POST' && new URL(reply.url()).pathname === '/api/collection/scan');
    await page.evaluate(() => { window.auditFixtureCard = 'mystic'; });
    const observedFinish = (await (await uncertainRead).json()).read;
    assert.equal(observedFinish.foil, true);
    assert(!observedFinish.finish_confirmed, 'A single ambiguous mark is weak finish evidence');
    const finish = page.getByRole('group', {name:'Finish of this copy'});
    await finish.waitFor();
    assert.deepEqual(await finish.getByRole('button').allTextContents(), ['Non-foil', 'Foil']);
    assert.equal(await page.locator('.col-scan-card-review').getByRole('textbox').count(), 0,
      'The card and edition are already identified');
    assert.equal(await page.locator('.col-scan-card-review .col-scan-source-photo:visible').count(), 0);
    await finish.getByRole('button', {name:'Non-foil', exact:true}).click();
    await reviewCount(1, 'counted').waitFor();
    assert.equal(await page.locator('.col-scan-tray-button:visible .col-scan-tray-count').innerText(), 'Review 1/3');
    await page.locator('.col-scan-hud-count:visible').filter({hasText:'1 / 3 expected'}).waitFor();
    const active = page.locator('.col-scan-latest-name:visible');
    assert.match(await active.innerText(), /Elvish Mystic/);
    assert.match(await page.locator('.col-scan-latest-toggle:visible').innerText(), /SFT 2.*Non-foil/i,
      'An incorrect foil mark must yield to the physical finish chosen by the user');
    await page.screenshot({path:path.join(review.out, 'scanner-storage-bottom-tray-393.png'), animations:'disabled'});
    await page.evaluate(() => { window.auditFixtureCard = false; });
    await waitFrames();

    await button('Add').click();
    await checkMode('Add');
    await reviewCount(1, 'pending').waitFor();
    await page.locator('.scan-target-badge:visible').filter({hasText:'Add to collection'}).waitFor();
    await page.locator('.col-scan-hud-count:visible').filter({hasText:'1 to add'}).waitFor();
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
    // An incomplete read asks for its missing detail without opening the batch.
    // Defer it deliberately, then continue with two complete printings.
    for (const [fixtureCase, total] of [['scan-missing-set', 2], ['complete', 3], ['complete', 4]]) {
      review.select('matt', fixtureCase);
      const response = page.waitForResponse(reply =>
        reply.request().method() === 'POST' && new URL(reply.url()).pathname === '/api/collection/scan');
      await page.evaluate(() => { window.auditFixtureCard = true; });
      const answer = await (await response).json();
      if (fixtureCase === 'scan-missing-set') {
        assert.equal(answer.read?.name, 'Llanowar Elves', JSON.stringify(answer));
        const prompt = page.getByRole('region', {name:'Check captured card'});
        await prompt.waitFor();
        assert.match(await prompt.innerText(), /set code/i);
        assert.match(await prompt.innerText(), /Live card 2/);
        const feed = page.locator('.col-scan-main-camera video:visible');
        await feed.evaluate(video => { window.promptVideo = video; });
        const beforeRetry = observed.filter(p => p === '/api/collection/scan').length;
        await prompt.getByRole('button', {name:'Tilt and rescan', exact:true}).click();
        const retry = page.locator('.col-scan-inline-retry');
        await retry.waitFor();
        assert.equal(await page.locator('dialog[open]').count(), 1);
        assert(await feed.evaluate(video => video === window.promptVideo &&
          video.srcObject?.getVideoTracks()[0] === window.firstCameraTrack), 'Retry must keep the same video and camera track');
        for (const [width, height] of [[320, 568], [393, 852]]) {
          await page.setViewportSize({width, height});
          for (const label of ['Capture tilted card', 'Cancel retry']) {
            const control = retry.getByRole('button', {name:new RegExp('^' + label + '\\b')});
            assert(await control.evaluate(node => {
              const rect = node.getBoundingClientRect();
              return rect.left >= 0 && rect.right <= innerWidth + 1 && rect.top >= 0 && rect.bottom <= innerHeight + 1 &&
                node.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2));
            }), label + ' should be on screen in the camera at ' + width);
          }
          await page.screenshot({path:path.join(review.out, 'scanner-retry-in-place-' + width + '.png'), animations:'disabled'});
        }
        await retry.getByRole('button', {name:'Cancel retry'}).click();
        await prompt.waitFor();
        assert.match(await prompt.innerText(), /Live card 2/);
        assert.equal(observed.filter(p => p === '/api/collection/scan').length, beforeRetry);
        await page.getByRole('button', {name:'Check later and continue scanning'}).click();
      }
      const count = total - 1;
      await page.getByRole('button', {
        name:new RegExp('^Review ' + total + ' scanned cards\\. ' + count + ' of 3 expected · 2 by hand · 1 to check'),
      }).waitFor();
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
    review.select('matt', 'scan-mystic');
    await holdNextScanResponse(page);
    await page.evaluate(() => { window.auditFixtureCard = 'mystic'; });
    await page.waitForFunction(() => Boolean(window.firstBurstAnswer));
    const corroborated = await page.evaluate(() => window.firstBurstAnswer.read);
    assert(corroborated.nonfoil && corroborated.finish_confirmed, 'A clear, repeated mark supports automatic finish');
    await button('Undo #5').focus();
    await page.evaluate(() => window.releaseScannerResponse());
    const previousAudit = page.getByRole('button', {
      name:/^Review 5 scanned cards\. 4 of 3 expected \(1 over\) · 2 by hand · 1 to check/,
    });
    await previousAudit.waitFor();
    await page.locator('.col-scan-hud-count[data-over="true"]:visible').filter({hasText:'4 / 3 (+1)'}).waitFor();
    assert.equal(await page.getByRole('region', {name:'Check captured card'}).count(), 0);
    const latest = page.locator('.col-scan-latest-toggle:visible');
    const undo = button('Undo #5 · Elvish Mystic');
    assert(await undo.evaluate(node => document.activeElement === node), 'The same Undo should retain focus after recognition');
    assert.equal(await latest.getAttribute('aria-expanded'), 'false');
    for (const [width, height] of [[320, 568], [393, 852]]) {
      await page.setViewportSize({width, height});
      await checkBottomControl(undo, width, height);
      await checkBottomControl(previousAudit, width, height);
    }
    try {
      for (const [width, height] of [[320, 568], [393, 700]]) {
        await page.setViewportSize({width, height});
        await undo.evaluate(node => {
          document.documentElement.style.fontSize = '200%';
          node.closest('.col-scan-camera-tray').scrollTop = 0;
        });
        await checkBottomControl(undo, width, height);
        await previousAudit.scrollIntoViewIfNeeded();
        await checkBottomControl(previousAudit, width, height);
      }
    } finally {
      await page.evaluate(() => { document.documentElement.style.fontSize = ''; });
      await page.setViewportSize({width:393, height:852});
      // Restore the emulated visual viewport after the 200% text and narrow-screen stress cases.
      if (context.browser().browserType().name() === 'chromium') {
        const emulation = await context.newCDPSession(page);
        try { await emulation.send('Emulation.resetPageScaleFactor'); }
        finally { await emulation.detach(); }
      }
    }
    await page.evaluate(() => { window.auditFixtureCard = false; });
    await waitFrames();
    await page.route('**/api/collection/scan', route => route.fulfill({json:{
      ok:true, space:'home', read:null, proposals:[], message:'No card name or set code could be read.',
    }}), {times:1});
    await undo.focus();
    await holdNextScanResponse(page);
    await page.evaluate(() => { window.auditFixtureCard = 'red'; });
    await page.waitForFunction(() => Boolean(window.firstBurstAnswer));
    assert(await latest.evaluate(node => document.activeElement === node), 'A new capture should move focus to the result, away from Undo');
    await page.evaluate(() => window.releaseScannerResponse());
    const noncard = page.getByRole('region', {name:'Check captured card'});
    await noncard.waitFor();
    assert.match(await noncard.innerText(), /Live card 6/);
    const discard = button('Discard scan');
    for (const [width, height] of [[320, 568], [393, 852]]) {
      await page.setViewportSize({width, height});
      await checkBottomControl(discard, width, height);
      await checkBottomControl(button('Check later and continue scanning'), width, height);
      await page.screenshot({path:path.join(review.out, 'scanner-discard-review-' + width + '.png'), animations:'disabled'});
    }
    // The touch control is already on screen. Tap it without scrolling the parked camera sheet.
    const discardBounds = await discard.boundingBox();
    await page.touchscreen.tap(discardBounds.x + discardBounds.width / 2, discardBounds.y + discardBounds.height / 2);
    await noncard.waitFor({state:'hidden'});
    await previousAudit.waitFor();
    assert.equal(await page.evaluate(() => window.firstCameraTrack.readyState), 'live');
    assert.equal((await inventory()).sha256, before.sha256, 'Switching modes must never write the inventory');
    await page.evaluate(() => { window.auditFixtureCard = false; });
    await page.keyboard.press('Escape');
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('heading', {name:'Discard all scan batches?'}).waitFor();
    await checkCompactConfirm(dialog);
    assert.match(await dialog.innerText(), /Add new cards/);
    assert.match(await dialog.innerText(), /Household box/);
    await button('Keep scanning').click();
    await button('Close this batch').click();
    await button('Discard this batch').click();
    await checkMode('Add');
    await reviewCount(1, 'pending').waitFor();
    await button('Audit').click();
    await selectStorage();
    await checkMode('Audit');
    await reviewCount(0, 'counted').waitFor();
    await page.keyboard.press('Escape');
    await button('Discard all batches').click();
    await page.waitForFunction(() => !document.querySelector('dialog[open]') && window.firstCameraTrack.readyState === 'ended');
    assert.equal(new URL(page.url()).hash.split('?')[0], '#/audit');
    const tools = page.getByRole('heading', {name:'Scan tools', exact:true});
    const reopen = button('Open camera');
    const deckBox = page.locator('.audit-targets summary').filter({hasText:'Check a deck box'});
    const undoBatch = page.getByRole('link', {name:'Review or undo a scan-to-add batch', exact:true});
    await tools.waitFor();
    await deckBox.waitFor();
    await undoBatch.waitFor();
    for (const [width, height] of [[320, 568], [393, 852]]) {
      await page.setViewportSize({width, height});
      const area = await reopen.boundingBox();
      const firstTask = await deckBox.boundingBox();
      assert(area && firstTask && firstTask.y - area.y - area.height >= 8,
        'Open camera needs room above the first audit choice at ' + width);
      await page.screenshot({path:path.join(review.out, 'scan-tools-' + width + '.png'), animations:'disabled'});
    }
    await reopen.click();
    await checkMode('Add');
    await reviewCount(0, 'pending').waitFor();
    await page.goBack();
    await page.locator('dialog[open]').waitFor({state:'hidden'});
    assert.equal(new URL(page.url()).hash, '#/audit', 'Back from the camera shows Scan tools');
    await tools.waitFor();
    await page.getByRole('link', {name:'Scan', exact:true}).first().click();
    await checkMode('Add');
    await reviewCount(0, 'pending').waitFor();
    assert.equal((await inventory()).sha256, before.sha256, 'Discarding the session clears Add and Audit without saving either batch');

    review.select('matt', 'scan-mystic-star');
    await holdNextScanResponse(page);
    await page.evaluate(() => { window.auditFixtureCard = 'mystic'; });
    await page.waitForFunction(() => Boolean(window.firstBurstAnswer));
    await button('Audit').click();
    const chooser = page.getByRole('region', {name:'Scan options'});
    await chooser.waitFor();
    await page.evaluate(() => {
      window.auditFixtureCard = false;
      window.releaseScannerResponse();
    });
    await page.locator('.col-scan-tray-button[aria-label="Review 1 scanned card. 0 pending · 1 to check"]').waitFor();
    const deferred = page.getByRole('region', {name:'Check captured card'});
    assert.equal(await deferred.count(), 0, 'The target picker keeps the deferred card prompt closed');
    await chooser.getByRole('button', {name:'Cancel', exact:true}).click();
    await deferred.getByRole('heading', {name:'Choose finish · Live card 1', exact:true}).waitFor();
    await page.getByRole('button', {name:'Check later and continue scanning'}).click();
    await page.keyboard.press('Escape');
    await button('Discard batch').click();
    await page.locator('dialog[open]').waitFor({state:'hidden'});
    review.select('matt');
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

async function checkCompactConfirm(confirm) {
  const fit = await confirm.evaluate(node => {
    const d = node.getBoundingClientRect(), inner = node.querySelector('.sheet-inner').getBoundingClientRect();
    return {hasConfirm: node.classList.contains('sheet-confirm'), dh: Math.round(d.height),
      ih: Math.round(inner.height), vh: innerHeight};
  });
  assert(fit.hasConfirm && fit.dh <= fit.ih + 4 && fit.dh < fit.vh * .68,
    'Confirm dialog must fit its content without blank void: ' + JSON.stringify(fit));
}

async function checkStorageDeclineFlows(review, context, page, width, section, before) {
  const dialog = () => page.locator('dialog[open]').last();
  const btn = (root, name) => root.getByRole('button', {name, exact: true});
  if (width === 393) {
    await btn(dialog(), 'Decline audit').click();
    await dialog().getByRole('heading', {name: 'Decline this audit?', exact: true}).waitFor();
    await checkCompactConfirm(dialog());
    await btn(dialog(), 'Return to review').click();
    await btn(dialog(), 'Accept & apply audit').waitFor();
    await btn(dialog(), 'Decline audit').click();
    await btn(dialog(), 'Decline and discard').click();
    await page.locator('dialog[open]').waitFor({state: 'hidden'});
  } else if (width === 320) {
    const [saved] = await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/collection/storage-map'
        && r.request().method() === 'POST' && !r.request().postDataJSON()?.preview),
      btn(dialog(), 'Save for later').click(),
    ]);
    assert(saved.ok(), 'Save for later failed: ' + saved.status());
    await dialog().locator('.col-map-history .audit-difference').first().waitFor();
    const declineSaved = btn(dialog(), 'Decline saved audit');
    await declineSaved.waitFor();
    const chrome = await declineSaved.evaluate(node => {
      const s = getComputedStyle(node);
      return {border: s.borderTopStyle, borderColor: s.borderTopColor, bg: s.backgroundColor};
    });
    assert(chrome.border !== 'none' && chrome.borderColor !== 'rgba(0, 0, 0, 0)' && chrome.bg !== 'rgba(0, 0, 0, 0)',
      'Decline saved audit needs visible button chrome: ' + JSON.stringify(chrome));
    await declineSaved.click();
    await dialog().getByRole('heading', {name: 'Decline this saved audit?', exact: true}).waitFor();
    await checkCompactConfirm(dialog());
    const [dismissed] = await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/collection/storage-map'
        && r.request().method() === 'POST' && r.request().postDataJSON()?.dismiss === true),
      btn(dialog(), 'Decline and discard').click(),
    ]);
    assert(dismissed.ok(), 'Decline saved audit failed: ' + dismissed.status());
    await dialog().getByText('Saved audit declined and removed.', {exact: true}).waitFor();
  }
  const latest = await review.readFixture(context, '/api/collection/storage-map?space=home&section=' + encodeURIComponent(section));
  assert.equal(latest.section.audit, null, 'Declined audit must leave no saved audit');
  assert.deepEqual((await review.readFixture(context, '/api/collection/rows?space=home')).rows, before.rows,
    'Declining must not change inventory');
}

function scanRequestBody(request) {
  const type = request.headers()['content-type'] || '';
  if (!type.startsWith('multipart/form-data')) return request.postDataJSON();
  const boundary = /boundary=([^\s;]+)/i.exec(type)?.[1]?.replace(/^"|"$/g, '');
  const raw = request.postDataBuffer(), sep = Buffer.from('--' + boundary), crlf = Buffer.from('\r\n\r\n');
  let body = {}, pos = raw.indexOf(sep);
  while (pos >= 0) {
    const start = pos + sep.length;
    if (raw[start] === 45 && raw[start + 1] === 45) break;
    const next = raw.indexOf(sep, start);
    if (next < 0) break;
    const headEnd = raw.indexOf(crlf, start);
    if (headEnd > start && headEnd < next) {
      const name = /\bname="([^"]+)"/.exec(raw.subarray(start, headEnd).toString('utf8'))?.[1];
      const value = raw.subarray(headEnd + 4, next - 2);
      if (name === 'meta') body = {...body, ...JSON.parse(value.toString('utf8'))};
      else if (name) body[name] = value.toString('base64');
    }
    pos = next;
  }
  return body;
}

/** Measure the card guide inside the active camera, including any edges behind a floating control. */
async function phoneCameraLayout(scan) {
  return scan.evaluate(node => {
    const rect = selector => node.querySelector(selector).getBoundingClientRect();
    const coords = ({x, y, width, height}) => [x, y, width, height].map(Math.round);
    const guide = rect('.col-scan-live-guide'), preview = rect('.col-scan-camera-preview');
    const frame = node.querySelector('.col-scan-live-frame'), video = rect('.col-scan-live-frame video');
    const x = Math.max(0, preview.left, video.left), y = Math.max(0, preview.top, video.top);
    const right = Math.min(innerWidth, preview.right, video.right), bottom = Math.min(innerHeight, preview.bottom, video.bottom);
    const unobscured = [guide.top + 3, guide.top + guide.height / 2, guide.bottom - 3].every(row =>
      [guide.left + 3, guide.left + guide.width / 2, guide.right - 3].every(column =>
        frame.contains(document.elementFromPoint(column, row))));
    return {
      viewport: [innerWidth, innerHeight], scrollTop: node.querySelector('.sheet-body').scrollTop,
      clearVideo: coords({x, y, width: right - x, height: bottom - y}), guide: coords(guide), unobscured,
      status: coords(rect('.col-scan-live-status')), review: coords(rect('.col-scan-tray-button')),
      capture: coords(rect('.col-scan-shutter')),
    };
  });
}

function checkPhoneGuide(layout) {
  const [width, height] = layout.viewport;
  const [x, y, w, h] = layout.guide, [vx, vy, vw, vh] = layout.clearVideo;
  const report = JSON.stringify(layout);
  assert(x >= vx - 1 && y >= vy - 1 && x + w <= vx + vw + 1 && y + h <= vy + vh + 1,
    'The guide should fit inside the displayed video: ' + report);
  assert(layout.unobscured, 'The card name, art and collector number must stay clear of controls: ' + report);
  const [sx, sy, sw, sh] = layout.status;
  assert(sw > 80 && sh >= 16 && sx >= -1 && sy >= 0 && sx + sw <= width + 1 && sy + sh <= height + 1,
    'Keep the physical instruction readable after the latest result arrives: ' + report);
  const minimum = width === 320 ? 200 : height <= 700 ? 265 : 310;
  assert(w >= minimum, 'The guide should leave room to align a physical card at this phone size: ' + report);
}

module.exports = {checkScannerModes, checkCompactConfirm, checkStorageDeclineFlows, scanRequestBody, phoneCameraLayout, checkPhoneGuide};
