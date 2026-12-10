'use strict';
const assert = require('node:assert/strict');
const {readFile, writeFile} = require('node:fs/promises');
const path = require('node:path');
const {run} = require('./common.js');
const {installSyntheticCamera, startSyntheticCamera, holdNextScanResponse} = require('./shared-audit-camera.js');

const DECK = 'casual/token-kit';
const PHOTO = path.join(__dirname, '../safari/card.jpg');
const BOX = '/api/deck/box-check?id=' + encodeURIComponent(DECK);
const INVENTORY = '/api/collection/rows?space=home';
const SECTION = '/api/collection/storage-map';
const SCAN = '/api/collection/scan';
const dialog = page => page.locator('dialog[open]').last();
const button = (root, name) => root.getByRole('button', {name, exact: true});

async function finishAuditWithHandCounts(scan) {
  for (const entry of await scan.getByRole('textbox', {name: /^Counted for/}).all()) {
    if (!(await entry.inputValue())) await entry.fill('0');
  }
  await button(scan, 'Finish audit').click();
}

async function latestActions(camera, expanded = true) {
  const toggle = camera.locator('.col-scan-latest-toggle');
  if (await toggle.getAttribute('aria-expanded') !== String(expanded)) await toggle.click();
}

async function selectStackFinish(scan) {
  const finish = scan.getByRole('combobox', {name: 'Finish of this stack', includeHidden: true});
  const settings = scan.locator('.col-scan-camera-settings').first();
  const openSettings = !(await finish.isVisible());
  if (openSettings) await settings.click();
  await finish.selectOption('nonfoil');
  if (openSettings) await button(scan, 'Back to camera').click();
}

async function submit(page, endpoint, action, checkRequest) {
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === endpoint && r.request().method() === 'POST'),
    action(),
  ]);
  assert(response.ok(), endpoint + ' ' + response.status() + ': ' + await response.text());
  if (checkRequest) checkRequest(response.request().postDataJSON());
  return response.json();
}

async function checkScannerSize(page, scan) {
  const {width, height} = page.viewportSize();
  const box = await scan.boundingBox();
  assert(box && box.width >= width * .9 && box.height >= height * .9,
    'The scanner should use most of the available viewport');
  assert(box.x >= -1 && box.y >= -1 && box.x + box.width <= width + 1 && box.y + box.height <= height + 1);
  const finish = button(scan, 'Finish audit');
  const action = await finish.boundingBox();
  assert(action && action.y >= 0 && action.y + action.height <= height, 'Finish should fit in the viewport');
  await checkInView(finish);
  assert(await scan.evaluate(node => node.scrollWidth <= node.clientWidth + 1), 'Scanner overflows horizontally');
}

async function checkInView(control) {
  const covered = await control.evaluate(async node => {
    await new Promise(requestAnimationFrame);
    const b = node.getBoundingClientRect();
    for (const y of [b.top + 2, b.bottom - 2]) {
      const hit = document.elementFromPoint(b.left + b.width / 2, y);
      if (!node.contains(hit)) return {width:innerWidth, height:innerHeight, rootFont:getComputedStyle(document.documentElement).fontSize,
        top:b.top, bottom:b.bottom, hit:hit?.className || hit?.tagName || 'outside viewport'};
    }
    return null;
  });
  assert(!covered, (await control.innerText()) + ' should be in view and clear of the heading and action bar: ' + JSON.stringify(covered));
}

/** Tap where the control is displayed, without Playwright scrolling to it. */
async function tapInView(page, control) {
  await checkInView(control);
  const box = await control.boundingBox();
  assert(box);
  await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
}

/** Swipe up over the live feed, just as a finger can accidentally do while lining up a card. */
async function checkViewfinderSwipe(page, scan) {
  const guide = scan.locator('.col-scan-live-guide').first();
  // The guide's border is visible before the first video frame sizes the crop.
  // A 100px guide gives the swipe from 80% to 20% at least 60px of travel.
  await page.waitForFunction(node => node.getBoundingClientRect().height >= 100, await guide.elementHandle());
  const box = await guide.boundingBox();
  const x = box.x + box.width / 2;
  const scrollOffsets = () => scan.evaluate(node =>
    [scrollY, node.scrollTop, node.querySelector('.sheet-body').scrollTop, node.querySelector('.col-scan-live').scrollTop]);
  const before = await scrollOffsets();
  const session = await page.context().newCDPSession(page);
  try {
    for (const [type, position] of [['touchStart', .8], ['touchMove', .7], ['touchMove', .5], ['touchMove', .2]]) {
      await session.send('Input.dispatchTouchEvent', {type, touchPoints: [{x, y: box.y + box.height * position}]});
    }
    await session.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
    await page.evaluate(() => new Promise(requestAnimationFrame));
  } finally {
    await session.detach();
  }
  assert.deepEqual(await scrollOffsets(), before, 'Swiping the viewfinder must leave the page and scanner in place');
  for (const selector of ['.sheet-body', '.col-scan-live']) {
    const extraHeight = await scan.locator(selector).first().evaluate(node => node.scrollHeight - node.clientHeight);
    assert(extraHeight <= 1, selector + ' must fit the viewfinder without vertical overflow (' + extraHeight + 'px)');
  }
  for (const selector of ['.col-scan-camera-settings', '.col-scan-stop', '.col-scan-tray-button']) {
    await checkInView(scan.locator(selector).first());
  }
  const shutter = scan.locator('.col-scan-shutter').first();
  if (await shutter.isVisible()) await checkInView(shutter);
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
      capture: coords(rect('.col-scan-shutter'))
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

async function checkAlternateCameraLayouts(page, scan, trayButton) {
  const startingSize = page.viewportSize();
  const rootFont = await page.evaluate(() => document.documentElement.style.fontSize);
  try {
    for (const [width, height, font] of [[740, 360, rootFont], [393, 700, '200%'], [320, 568, '200%']]) {
      await page.setViewportSize({width, height});
      await page.evaluate(size => { document.documentElement.style.fontSize = size; }, font);
      if (width === 740) await checkViewfinderSwipe(page, scan);
      assert(await scan.evaluate(node => node.scrollWidth <= node.clientWidth + 1 &&
        node.querySelector('.sheet-body').scrollWidth <= node.querySelector('.sheet-body').clientWidth + 1),
        'Camera controls must fit at ' + width + ' × ' + height + ' with ' + (font || 'normal') + ' text');
      if (font === '200%') {
        const topControls = ['.col-scan-camera-settings', '.col-scan-stop'];
        for (const selector of topControls) {
          const control = scan.locator(selector).first();
          await control.scrollIntoViewIfNeeded();
          await checkInView(control);
        }
        const guide = scan.locator('.col-scan-live-guide').first();
        await guide.scrollIntoViewIfNeeded();
        assert(await guide.evaluate((node, selectors) => {
          const frame = node.closest('.col-scan-camera-view');
          const boxes = [node, ...selectors.map(selector => frame.querySelector(selector))].map(el => el.getBoundingClientRect());
          return boxes.every((a, index) => boxes.slice(index + 1).every(b =>
            Math.min(a.right, b.right) <= Math.max(a.left, b.left) + 1 ||
            Math.min(a.bottom, b.bottom) <= Math.max(a.top, b.top) + 1));
        }, topControls), 'At doubled text the camera options and card guide must have separate space at ' + width);
      }
      const shutter = button(scan, 'Capture next card');
      await shutter.scrollIntoViewIfNeeded();
      await checkInView(shutter);
      if (width === 320 && font === '200%') {
        // The recovery shutter appears after two seconds while a card stays in view.
        const movement = await trayButton.evaluate(node => {
          const shutter = node.closest('.col-scan-camera-view').querySelector('.col-scan-shutter');
          try {
            shutter.hidden = true;
            node.scrollIntoView({block: 'end'});
            const before = node.getBoundingClientRect().top;
            shutter.hidden = false;
            return node.getBoundingClientRect().top - before;
          } finally { shutter.hidden = false; }
        });
        assert(Math.abs(movement) <= 1, 'Showing the recovery shutter moved Review by ' + movement + 'px');
      }
      await trayButton.scrollIntoViewIfNeeded();
      await tapInView(page, trayButton);
      await scan.locator('.col-scan-batch-review').getByRole('button', {name: /Check Live card 1\b/i}).waitFor();
      const back = button(scan, 'Back to camera');
      await back.scrollIntoViewIfNeeded();
      await tapInView(page, back);
    }
  } finally {
    await page.evaluate(size => { document.documentElement.style.fontSize = size; }, rootFont);
    await page.setViewportSize(startingSize);
  }
}

async function choosePhoto(page, input) {
  const [picker] = await Promise.all([page.waitForEvent('filechooser'), input.click()]);
  await picker.setFiles(PHOTO);
}

/** Compare the visible outline with the physical card pixels in the synthetic feed. */
async function checkCardDetection(review, page, camera) {
  const outline = camera.locator('.col-scan-detected-outline polygon');
  const waitForCardAt = async (x, angle = 0) => {
    await page.evaluate(pose => {
      window.auditCardPose = pose;
      window.auditFixtureCard = 'red';
    }, {x, y: 250, scale: .8, angle});
    await outline.waitFor();
    await page.waitForFunction(({node, x, angle}) => {
      const camera = node.closest('.col-scan-camera-view');
      const video = camera.querySelector('video').getBoundingClientRect();
      // Map the rendered SVG back to sensor pixels to verify its placement on
      // the scaled preview, including all four corners when the card is tilted.
      const corners = Array.from(node.points, point => {
        const {x, y} = point.matrixTransform(node.getScreenCTM());
        return [(x - video.left) / video.width * 540, (y - video.top) / video.height * 960];
      });
      const rad = angle * Math.PI / 180;
      return [[0, 0], [428, 0], [428, 572], [0, 572]].every(([u, v]) => {
        const left = x + .8 * (u * Math.cos(rad) - v * Math.sin(rad));
        const top = 250 + .8 * (u * Math.sin(rad) + v * Math.cos(rad));
        return corners.some(([cx, cy]) => Math.hypot(cx - left, cy - top) < 24);
      });
    }, {node: await outline.elementHandle(), x, angle});
  };
  await waitForCardAt(76);
  await page.waitForFunction(() => window.auditVibrations.length === 1 && window.auditVibrations[0] > 0);
  await waitForCardAt(118, 7);
  assert.equal(await page.evaluate(() => window.auditVibrations.length), 1, 'Moving the same card should only move its outline');
  await saveAuditImage(page, path.join(review.out, 'detected-card-' + page.viewportSize().width));
}

/** Keep the device in one hand and move physical copies through the guide with the other. */
async function checkHandsFreeReview(review, page, scan, profile) {
  const viewport = page.viewportSize();
  const width = viewport.width;
  const camera = scan.getByRole('region', {name: 'Live camera', exact: true});
  const status = camera.locator('.col-scan-live-status');
  const tally = camera.locator('.col-scan-tally');
  const trayButton = camera.locator('.col-scan-tray-button');
  const tray = scan.locator('.col-scan-batch-review');
  const releaseGuide = () => page.evaluate(() => { window.auditFixtureCard = false; window.auditCardPose = null; });
  const presentCard = color => page.evaluate(marker => { window.auditFixtureCard = marker; }, color);
  const captured = number => camera.locator(`.col-scan-captured[data-source="Live card ${number}"]`).waitFor({state: 'attached'});
  const ready = () => camera.locator('.col-scan-live-status[data-state="ready"]').waitFor();
  const captureNext = button(camera, 'Capture next card');
  const scene = profile === 'matt' ? 'intake' : 'storage';
  const recordScan = scene === 'storage' && width === 393;
  const layouts = {};
  async function reviewFirstCopy() {
    await tapInView(page, trayButton);
    const check = tray.getByRole('button', {name: /^Check Live card 1\b/});
    await check.scrollIntoViewIfNeeded();
    await tapInView(page, check);
    await camera.locator('.col-scan-card-review').waitFor();
  }
  async function resumeResolvedBatch() {
    await tray.waitFor();
    await tapInView(page, button(scan, 'Back to camera'));
    await checkInView(trayButton);
  }
  const reads = [], comparisons = [];
  const count = request => {
    if (request.method() !== 'POST') return;
    const pathname = new URL(request.url()).pathname;
    if (pathname === SCAN) reads.push(request.postDataJSON());
    if (pathname === SCAN + '/printings') comparisons.push(request.postDataJSON());
  };
  page.on('request', count);
  try {
    if (width === 393) await page.setViewportSize({width, height: 700});
    review.select(profile, scene === 'intake' ? 'scan-artwork' : 'scan-missing-set');
    await camera.locator('video').waitFor();
    if (scene === 'storage') await selectStackFinish(scan);
    const setLookup = scan.locator('.col-scan-inputs > .scan-set-lookup');
    assert.equal(await setLookup.count(), 1);
    assert.equal(await setLookup.isVisible(), false, 'Standalone set lookup must not extend the live viewfinder');
    await checkViewfinderSwipe(page, scan);
    await ready();
    assert.equal(reads.length, 0, 'An empty guide must not produce a scan');
    assert.equal(await camera.getByRole('button', {name: /auto-capture|use empty guide/i}).count(), 0);
    assert.equal(await button(camera, 'Capture card').isVisible(), false);
    if (scene === 'storage') assert.equal(await scan.locator('.col-scan-counts').isVisible(), false);
    if (recordScan) {
      await button(camera, 'Camera settings').click();
      await button(camera, 'Record scans').click();
      await button(camera, 'Back to camera').waitFor({state: 'hidden'});
      const diagnostic = camera.locator('.col-scan-camera-settings[data-diagnostic="recording"]');
      await checkInView(diagnostic);
      assert.doesNotMatch(await diagnostic.innerText(), /recording/i, 'Keep the diagnostic indicator compact');
      assert.match(await diagnostic.getAttribute('aria-label'), /recording/i);
    }
    await holdNextScanResponse(page);
    await presentCard('red');
    await page.waitForFunction(() => window.firstBurstAnswer);
    const first = await page.evaluate(() => window.firstBurstAnswer);
    assert(['primary', 'alternate'].includes(first.selected_frame), 'Burst response should identify the selected frame');
    assert(reads[0].alternate_photo && reads[0].alternate_photo !== reads[0].photo, 'Expected two distinct images from one presentation');
    const firstFrame = first.selected_frame === 'alternate' ? reads[0].alternate_photo : reads[0].photo;
    await captured(1);
    await status.filter({hasText:/move the card out/i}).waitFor();
    await checkInView(status);
    if (scene === 'storage') {
      await checkCardDetection(review, page, camera);
      assert.match(await trayButton.getAttribute('aria-label'), /1 scanned card\b/,
        'Moving the card in the viewfinder must keep the original presentation');
    }
    review.select(profile);

    // The first two copies look identical. A clear guide between them records two presentations.
    const readyTones = () => page.evaluate(() => window.auditCueNotes.filter(note => note === 1040).length);
    const beforeClear = await readyTones();
    await status.evaluate(node => {
      const observe = new MutationObserver(() => {
        if (node.dataset.state !== 'ready') return;
        const shutter = node.closest('.col-scan-camera-view').querySelector('.col-scan-shutter');
        observe.disconnect();
        window.auditReadyShutter = {label: shutter.textContent, hidden: shutter.hidden};
      });
      observe.observe(node, {attributes: true, attributeFilter: ['data-state']});
    });
    await releaseGuide();
    await ready();
    await camera.locator('.col-scan-live-guide[data-state="ready"]').waitFor();
    assert.match(await status.innerText(), /place the next card/i);
    assert.deepEqual(await page.evaluate(() => window.auditReadyShutter), {label: 'Capture card', hidden: true},
      'A ready auto-capture feed leaves the shutter out of the normal controls');
    assert.equal(await readyTones(), beforeClear + 1, 'Rearming must produce one distinct ready tone');
    await checkInView(camera.locator('.col-scan-latest-toggle'));
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-ready-' + width));
    if (scene === 'storage') {
      const clearFrame = await page.evaluate(() => window.auditDrawnFrames);
      await page.waitForFunction(serial => window.auditDrawnFrames >= serial + 12, clearFrame);
    }
    await presentCard('red'); await captured(2);
    if (scene === 'storage') {
      await page.waitForFunction(() => window.auditVibrations.length === 2 && window.auditVibrations[1] > 0);
    }
    // A direct swap without a cleared guide must leave the last capture latched.
    const frameAtSwap = await page.evaluate(() => window.auditDrawnFrames);
    await presentCard('blue');
    await page.waitForFunction(serial => window.auditDrawnFrames > serial + 16, frameAtSwap);
    await captured(2);
    await captureNext.and(camera.locator('button:enabled')).waitFor();
    await tapInView(page, captureNext);
    await captured(3);
    await releaseGuide(); await ready();
    const cameraSettings = camera.getByRole('button', {name: /^Camera settings/});
    const vibration = camera.getByRole('checkbox', {name: 'Vibrate on detection'});
    if (scene === 'storage') {
      await cameraSettings.click();
      assert(await vibration.isChecked());
      await vibration.uncheck();
      await button(camera, 'Back to camera').click();
    }
    const previousPulses = await page.evaluate(() => window.auditVibrations.length);
    await presentCard('blue'); await captured(4);
    if (scene === 'storage') {
      await camera.locator('.col-scan-detected-outline polygon').waitFor();
      assert.equal(await page.evaluate(() => window.auditVibrations.length), previousPulses,
        'A muted presentation still gets an outline and a capture');
    }
    assert.equal(reads.length, 1, 'Four copies should be captured while the first result is pending');
    assert.equal(await tally.innerText(), (scene === 'storage' ? '0 counted' : '0 pending') + ' · 0 to check');
    assert.match(await trayButton.getAttribute('aria-label'), /4 scanned cards.*4 awaiting recognition/i,
      'The review tray should count every physical presentation, including the three waiting for recognition');
    await checkInView(trayButton);
    await checkInView(camera.locator('.col-scan-latest-toggle'));
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-queued-' + width));
    await tapInView(page, trayButton);
    await page.evaluate(() => window.releaseScannerResponse());
    await tray.waitFor();
    assert.equal(reads.length, 1, 'Review should let the current read settle and hold the three later copies');
    assert.match(await tray.innerText(), /1 to check.*3 awaiting recognition/i);
    await tapInView(page, button(scan, 'Back to camera'));
    const deferred = camera.getByRole('region', {name: 'Check captured card'});
    await deferred.waitFor();
    assert.match(await deferred.innerText(), /Live card 1/);
    await tapInView(page, button(scan, 'Check later and continue scanning'));
    const outcome = camera.locator('.col-scan-outcome[data-state="added"]');
    await outcome.filter({hasText: 'Live card 4'}).waitFor();
    await captureNext.and(camera.locator('button:enabled')).waitFor();
    await checkInView(camera.locator('.col-scan-latest-toggle'));
    assert.match(await camera.locator('.col-scan-latest-toggle').innerText(), /Llanowar Elves/);
    await checkInView(captureNext);
    assert.equal(await tally.innerText(), (scene === 'storage' ? '3 counted' : '3 pending') + ' · 1 to check');
    assert.match(await trayButton.innerText(), /1 to check/i, 'The unresolved earlier card stays visible on the camera');
    await checkInView(trayButton);
    assert.equal(await camera.locator('.col-scan-latest-toggle').getAttribute('aria-expanded'), 'false');
    await checkInView(camera.locator('.col-scan-undo'));
    layouts.beforeReview = await phoneCameraLayout(scan);
    checkPhoneGuide(layouts.beforeReview);
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-next-' + width));
    if (width === 393 && viewport.height !== 700) {
      await page.setViewportSize(viewport);
      await checkViewfinderSwipe(page, scan);
      layouts.fullPhone = await phoneCameraLayout(scan);
      checkPhoneGuide(layouts.fullPhone);
      await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-next-393x' + viewport.height));
      await page.setViewportSize({width, height: 700});
      if (scene === 'storage') await checkAlternateCameraLayouts(page, scan, trayButton);
    }

    await tapInView(page, trayButton);
    await tray.waitFor();
    await saveAuditImage(page, path.join(review.out, 'scan-batch-' + scene + '-' + width));
    await tapInView(page, button(scan, 'Back to camera'));
    await checkInView(trayButton);
    assert.equal(reads.length, 4, 'Returning from the tray must not capture the card held in the guide again');
    await tapInView(page, cameraSettings);
    if (scene === 'storage') await vibration.check();
    await camera.getByRole('combobox', {name:'Card position'}).waitFor();
    if (recordScan) {
      await button(camera, 'Stop recording').click();
      const [download] = await Promise.all([page.waitForEvent('download'), button(camera, 'Download scan recording').click()]);
      const replayFile = path.join(review.out, 'synthetic-scan-recording.json');
      await download.saveAs(replayFile);
      const recording = JSON.parse(await readFile(replayFile, 'utf8'));
      assert.equal(recording.format, 'decklab-scan-debug');
      assert.deepEqual(recording.captures.map(c => c.source), ['Live card 1', 'Live card 2', 'Live card 3', 'Live card 4']);
      for (const [index, card] of recording.captures.entries()) {
        assert.equal(card.photo, reads[index].photo);
        assert(card.outcome?.status, 'Each queued presentation must keep its recognition outcome');
      }
      const [capture] = recording.captures;
      assert.equal(capture.source, 'Live card 1');
      assert.equal(capture.photo, reads[0].photo, 'Replay must use the uploaded JPEG');
      assert.equal(capture.alternate_photo, reads[0].alternate_photo, 'Retain both burst exposures');
      assert.equal(capture.recognition.selected_frame, first.selected_frame);
      assert(capture.outcome.status && recording.events.length);
      layouts.scanRecording = {selectedFrame: first.selected_frame, exposures: 2, outcome: capture.outcome.status};
      await button(camera, 'Discard recording').click();
    }
    const sound = camera.getByRole('checkbox', {name:'Sound cues'});
    assert(await sound.isChecked(), 'The phone settings should expose the active scanner sound preference');
    await sound.uncheck();
    await sound.check();
    const leaveSettings = button(camera, 'Back to camera');
    if (scene === 'storage') {
      await page.goBack();
      await leaveSettings.waitFor({state: 'hidden'});
      assert.equal(await cameraSettings.getAttribute('aria-expanded'), 'false');
      assert.equal(await tally.innerText(), '3 counted · 1 to check');
      assert.equal(await camera.locator('video').evaluate(video => video.srcObject?.getVideoTracks()[0]?.readyState), 'live');
    } else {
      await tapInView(page, leaveSettings);
    }
    await latestActions(camera);
    assert.equal(await camera.getByRole('button', {name: /retry.*(?:live card|#)\s*1\b/i}).count(), 0,
      'The latest scan cannot retry an earlier physical copy');
    await latestActions(camera, false);
    const reviewCard = camera.locator('.col-scan-card-review');
    await reviewFirstCopy();
    await releaseGuide();
    await button(reviewCard, scene === 'storage' ? 'Tilt and rescan' : 'Retry card').click();
    const retryCamera = camera.locator('.col-scan-inline-retry');
    await retryCamera.waitFor();
    assert.equal(await page.locator('dialog[open]').count(), 1, 'A live retry stays in the scanner');
    await button(retryCamera, 'Cancel retry').click();
    assert.equal(reads.length, 4, 'Cancel retry keeps the same four presentations');
    await reviewCard.waitFor();
    await presentCard('blue');
    await checkInView(camera.locator('.col-scan-camera-preview'));
    assert.equal(await camera.locator('video').evaluate(video => video.srcObject?.getVideoTracks()[0]?.readyState), 'live');
    assert.match(await reviewCard.innerText(), /Live card 1/);
    assert.equal(await reviewCard.locator('.scan-set-lookup summary').isVisible(), true,
      'Review retains the set lookup for this captured photo');
    await checkFirstFrame(reviewCard, true);
    const back = button(scan, 'Check later and continue scanning');
    await checkInView(back);
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-review-' + width));
    await tapInView(page, back);
    await reviewCard.waitFor({state: 'hidden'});
    await checkInView(camera.locator('.col-scan-latest-toggle'));
    layouts.afterReview = await phoneCameraLayout(scan);
    checkPhoneGuide(layouts.afterReview);
    if (scene === 'intake') {
      assert.equal(comparisons.length, 0, 'An artwork suggestion needs its name confirmed before comparing editions');
      await reviewFirstCopy();
      await reviewCard.getByRole('group', {name:'Card names'}).getByRole('button', {name:'Llanowar Elves'}).click();
      await reviewCard.getByRole('group', {name:'Printings of Llanowar Elves'})
        .getByRole('button', {name:/Choose .*FDN 227/i}).click();
      await reviewCard.waitFor({state: 'hidden'});
      await resumeResolvedBatch();
      assert.doesNotMatch(await trayButton.innerText(), /1 to check/i);
      await checkInView(camera.locator('.col-scan-latest-toggle'));
      await button(camera, 'Stop camera').click();
      await button(scan, 'Review 4 cards').waitFor();
      assert.equal(await setLookup.isVisible(), true, 'Stopping capture restores the standalone set lookup');
    } else if (width === 393) {
      await reviewFirstCopy();
      await reviewCard.getByRole('group', {name:'Printings of Llanowar Elves'})
        .getByRole('button', {name:/Choose .*FDN 227/i}).click();
      await reviewCard.waitFor({state: 'hidden'});
      await resumeResolvedBatch();
      assert.equal(await tally.innerText(), '4 counted · 0 to check');
      assert.equal(await camera.locator('video').evaluate(video => video.srcObject?.getVideoTracks()[0]?.readyState), 'live');
      await button(camera, 'Stop camera').click();
    } else {
      await reviewFirstCopy();
      await button(scan, 'Check later and continue scanning').click();
      await reviewCard.waitFor({state: 'hidden'});
      assert.equal(await tally.innerText(), '3 counted · 1 to check');
      await checkInView(trayButton);
      await checkInView(captureNext);
      await saveAuditImage(page, path.join(review.out, 'hands-free-storage-skipped-' + width));
      await button(camera, 'Stop camera').click();
      await scan.locator('.col-scan-counts').waitFor();
      await finishAuditWithHandCounts(scan);
      await scan.getByText(/Provisional count.*1 unresolved photo/).waitFor();
      assert.equal(await button(scan, 'Save audit').count(), 0);
      await button(scan, 'Review unidentified photos').click();
      await button(camera, 'Start live camera').click();
      assert.equal(await tally.innerText(), '3 counted · 1 to check');
      await button(camera, 'Stop camera').click();
      const entry = scan.locator('.col-scan-check[data-scan-photo]').filter({hasText: 'Live card 1'});
      await checkFirstFrame(entry);
      assert.equal(await scan.evaluate(node => document.activeElement === node.querySelector('.col-scan-unsure') ? 'review' :
        document.activeElement.outerHTML.slice(0, 240)), 'review', 'Stopping with a pending decision should focus the review');
      const copies = scan.getByRole('spinbutton', {name: 'Copies of Llanowar Elves', exact: true});
      assert.equal(await copies.inputValue(), '3', 'A suggested edition should still await confirmation');
      const match = entry.locator('.col-scan-photo-edition').filter({hasText: 'Printing details look similar'});
      await match.getByRole('button', {name: 'Foundations · FDN 227 Non-foil', exact: true}).click();
      assert.equal(await copies.inputValue(), '4');
    }
    assert.equal(comparisons.length, 1, 'Compare the uncertain copy once automatically');
    assert.equal(comparisons[0].photo, firstFrame, 'Compare the selected image of the uncertain first copy');
    assert.equal(reads.length, 4, 'Retries and review must preserve four physical copies');
    layouts.captures = reads.length; layouts.automaticComparisons = comparisons.length;
    if (scene === 'storage' && width === 320) {
      review.select(profile, 'scan-burst-conflict');
      await releaseGuide();
      await button(camera, 'Start live camera').click();
      await holdNextScanResponse(page);
      await presentCard('red');
      await page.waitForFunction(() => window.firstBurstAnswer);
      const conflict = await page.evaluate(() => window.firstBurstAnswer);
      assert.equal(conflict.frame_conflict, true, 'Different exact names across the two frames must require a decision');
      // Stopping the camera immediately after the capture cue must drain a slower final read.
      await button(camera, 'Stop camera').click();
      await page.evaluate(() => window.releaseScannerResponse());
      const row = scan.locator('.col-scan-check[data-scan-photo]').filter({hasText: 'Live card 5'});
      await checkFirstFrame(row);
      assert.equal(await scan.getByRole('spinbutton', {name: 'Copies of Llanowar Elves', exact: true}).inputValue(), '4');
      assert.equal(await scan.getByRole('spinbutton', {name: 'Copies of Elvish Mystic', exact: true}).count(), 0);
      assert.equal(comparisons.length, 1, 'An uncertain name cannot start another automatic edition comparison');
      layouts.conflictQueued = true;
    }
  } catch (error) {
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-failure-' + width));
    throw new Error(error.message + '\nScanner: ' + (await scan.innerText()).slice(0, 1400), {cause: error});
  } finally {
    await page.evaluate(() => window.releaseScannerResponse?.());
    page.off('request', count);
    review.select(profile);
    await writeFile(path.join(review.out, 'hands-free-' + scene + '-' + width + '.json'),
      JSON.stringify(layouts, null, 2) + '\n');
    if (width === 393) await page.setViewportSize(viewport);
  }

  async function checkFirstFrame(root, expand = false) {
    const source = root.locator('.col-scan-source-photo').first();
    const thumb = source.locator('summary img');
    await thumb.scrollIntoViewIfNeeded();
    await source.locator('summary img[src]').waitFor();
    const color = await thumb.evaluate(async img => {
      await img.decode();
      const canvas = document.createElement('canvas'); canvas.width = canvas.height = 100;
      const ctx = canvas.getContext('2d'); ctx.drawImage(img, 0, 0, 100, 100);
      return [...ctx.getImageData(50, 39, 1, 1).data];
    });
    assert(color[0] > color[2] + 80, 'Review must show the first red-marked copy after the blue copies were scanned');
    if (expand) {
      await source.locator('summary').click();
      await page.waitForFunction(img => img.complete && img.naturalWidth > 240, await thumb.elementHandle());
      assert(await source.evaluate(node => node.open), 'The captured card can be inspected at full resolution');
      await source.locator('summary').click();
    }
  }
}

async function scanOne(review, page, {retry, live = false, artwork = false} = {}) {
  const scan = dialog(page);
  const photo = scan.getByLabel('Take a photo of a card', {exact: true});
  await photo.waitFor({state: 'attached'});
  await checkScannerSize(page, scan);
  const finish = scan.getByRole('combobox', {name: 'Finish of this stack'});
  if (await finish.count()) await finish.selectOption('nonfoil');
  if (artwork) review.select('user1', 'scan-artwork');
  if (retry) {
    review.select('user1', 'scan-missing-set');
    // The completed read may replace the capture banner before Playwright receives the network response.
    await scan.locator(live ? '.col-scan-latest-toggle' : '.col-scan-captured').evaluate(node => {
      window.auditCaptureSeen = false;
      const changes = new MutationObserver(() => {
        if (node.getClientRects().length && /captured/i.test(node.textContent)) {
          window.auditCaptureSeen = true;
          changes.disconnect();
        }
      });
      changes.observe(node, {subtree: true, childList: true, attributes: true});
    });
  }
  // The desktop camera starts with the card already in the guide.
  let answer = await submit(page, SCAN, () => live ? startSyntheticCamera(page, scan) : choosePhoto(page, photo));
  if (artwork) {
    assert.deepEqual(answer.visual.names, ['Llanowar Elves']);
    assert.deepEqual(answer.proposals, []);
    const copies = scan.getByRole('spinbutton', {name: 'Copies of Llanowar Elves', exact: true});
    assert.equal(await copies.count(), 0, 'A proposed name must not yet count a card');
    await scan.getByRole('group', {name: 'Card names'}).getByRole('button', {name: /Llanowar Elves/}).first().click();
    assert.equal(await copies.inputValue(), '1');
    answer = await submit(page, SCAN + '/printings', () => button(scan, 'Compare printings with photo').click(), sent => {
      assert.deepEqual([sent.name, sent.space, sent.audit], ['Llanowar Elves', 'home', true]);
      assert(sent.photo.length > 0);
    });
    assert.equal(answer.proposals[0].finish, '');
    await button(scan, 'Foundations · FDN 227 Non-foil').click();
    review.select('user1');
  }
  if (retry) {
    assert(await page.evaluate(() => window.auditCaptureSeen), 'The capture must be visible before the recognition result');
    const partial = scan.locator('.col-scan-outcome[data-state="partial"]');
    await partial.filter({hasText: /set code/i}).waitFor();
    if (live) {
      const notes = await page.evaluate(() => window.auditCueNotes.splice(0));
      assert(notes.length >= 3 && notes.at(-2) > notes.at(-1), 'Capture and partial-read tones should both play');
    }
    const footer = retry === 'footer';
    await checkInView(live ? scan.locator('.col-scan-latest-toggle') : partial);
    if (live) await latestActions(scan);
    const indicators = scan.locator('.col-scan-indicators');
    const retryLabel = footer ? 'Read set close-up' : 'Tilt and rescan';
    const primary = live ? indicators.locator('.col-scan-live-review') : button(indicators, retryLabel);
    await primary.waitFor();
    await checkInView(primary);
    await saveAuditImage(page, path.join(review.out, 'partial-' + retry + '-' + page.viewportSize().width));
    await primary.click();
    if (live) await button(scan.locator('.col-scan-card-review'), retryLabel).click();
    const closeup = live ? scan.locator('.col-scan-inline-retry') : dialog(page);
    if (footer) {
      await closeup.waitFor();
      assert.match(await closeup.innerText(), /Frame just the set code/);
      assert.match(await closeup.innerText(), /#227/);
    }
    if (live) {
      await page.evaluate(() => { window.auditFixtureCloseup = true; });
      await page.waitForFunction(() => window.auditFooterDrawn);
      assert.equal(await page.locator('dialog[open]').count(), 1);
      await scan.locator('.col-scan-main-camera video').evaluate(video => new Promise(resolve => video.requestVideoFrameCallback(resolve)));
      const guide = await scan.locator('.col-scan-main-camera .col-scan-live-guide').boundingBox();
      assert(guide && guide.width > 3 * guide.height, 'Collector text should use a wide close-up guide');
      await saveAuditImage(page, path.join(review.out, 'live-footer-guide-' + page.viewportSize().width));
    }
    review.select('user1', footer ? 'scan-set-only' : 'complete');
    if (!footer) await startSyntheticCamera(page, closeup, true, 'red');
    answer = await submit(page, SCAN, () => !footer ? closeup.getByRole('button', {name:/^Capture tilted card\b/}).click() :
      live ? closeup.getByRole('button', {name:/^Capture set text\b/}).click() :
      choosePhoto(page, closeup.getByLabel('Take a close-up photo of the set code', {exact:true})), sent => {
      assert.equal(sent.audit, true);
      if (footer) {
        assert.equal(sent.footer.name, 'Llanowar Elves');
        assert.equal(sent.footer.number, '227');
      } else {
        assert.equal(sent.footer, undefined);
        assert.equal(sent.alternate_photo, undefined);
      }
    });
    if (footer) assert.deepEqual(answer.lines, ['FDN • EN'], 'The retry used only the set text to complete the previous scan');
    review.select('user1');
  }
  assert(answer.proposals.some(p => p.set === 'fdn' && p.collector_number === '227'));
  const complete = scan.locator('.col-scan-outcome:is([data-state="added"], [data-state="confirmed"])');
  await complete.filter({hasText: /FDN 227/}).waitFor();
  if (retry) await checkInView(live ? scan.locator('.col-scan-latest-toggle') : complete);
  if (live) {
    const notes = await page.evaluate(() => window.auditCueNotes);
    assert(notes.length >= 3 && notes.at(-2) < notes.at(-1), 'The retry should play capture and complete-read tones');
  }
  const stop = button(scan, 'Stop camera');
  if (await stop.isVisible()) await stop.click();
  const copies = scan.getByRole('spinbutton', {name: 'Copies of Llanowar Elves', exact: true});
  assert.equal(await copies.inputValue(), '1', 'Retry must refer to the same physical copy');
  assert.equal(await scan.locator('.col-scan-checks > li').count(), 0);
  for (const entry of await scan.getByRole('textbox', {name: /^Counted for/}).all()) {
    if (!(await entry.inputValue())) await entry.fill('0');
  }
  await button(scan, 'Finish audit').click();
  return {capture: live ? 'synthetic webcam' : 'file', retry: retry || null, artwork, confirmedCopies: 1};
}

async function choose(page, card, radio, printing) {
  let row = page.getByRole('group', {name: new RegExp('^' + card + '(?:$|\\s|,)')});
  if (printing) row = row.filter({hasText: printing});
  await row.getByRole('radio', {name: radio, exact: true}).check();
}

/** Repair a whole-card mistake at the camera and a wrong-section count later in the same unsaved audit. */
async function checkStorageScanCorrections(review, page, scan) {
  const viewport = page.viewportSize(), width = viewport.width;
  const camera = scan.getByRole('region', {name: 'Live camera', exact: true});
  const undo = camera.getByRole('button', {name: /^Undo #/i});
  const outcome = camera.locator('.col-scan-outcome[data-state="added"]');
  const countOf = name => scan.getByRole('spinbutton', {name: 'Copies of ' + name, exact: true});
  const finish = () => finishAuditWithHandCounts(scan);
  const posts = [];
  const observe = r => {
    const pathname = new URL(r.url()).pathname;
    if (r.method() !== 'POST' || pathname === '/api/visit') return;
    posts.push(pathname === SECTION && r.postDataJSON()?.preview === true ? 'audit preview' : pathname);
  };
  page.on('request', observe);
  const ready = async () => {
    await page.evaluate(() => { window.auditFixtureCard = false; });
    await camera.locator('.col-scan-live-status[data-state="ready"]').waitFor();
  };
  const present = async (number, marker = 'red') => {
    await page.evaluate(color => { window.auditFixtureCard = color; }, marker);
    await camera.locator(`.col-scan-captured[data-source="Live card ${number}"]`).waitFor({state: 'attached'});
  };
  const undoLast = async (number, stage) => {
    assert.equal(await camera.locator('.col-scan-latest-toggle').getAttribute('aria-expanded'), 'false');
    assert.match(await undo.getAttribute('aria-label'), new RegExp(`^Undo #${number}\\b`));
    await saveAuditImage(page, path.join(review.out, 'undo-' + stage + '-' + width));
    await tapInView(page, undo);
    const notice = camera.locator('.col-scan-removal').filter({hasText: `Live card ${number}`});
    await notice.waitFor();
    await checkInView(notice);
    await undo.waitFor({state: 'hidden'});
  };
  try {
    if (width === 393) await page.setViewportSize({width, height: 700});
    await selectStackFinish(scan);
    await ready();
    await present(1);
    await outcome.filter({hasText: 'Live card 1'}).waitFor();
    await ready();
    await holdNextScanResponse(page);
    await present(2);
    await page.waitForFunction(() => window.firstBurstAnswer);
    await undoLast(2, 'processing');
    await page.evaluate(() => window.releaseScannerResponse());
    const held = await page.evaluate(() => window.auditDrawnFrames);
    await page.waitForFunction(serial => window.auditDrawnFrames >= serial + 10, held);
    assert.equal(posts.filter(pathname => pathname === SCAN).length, 2, 'The card held in view after Undo must stay withdrawn');
    await ready();
    await present(3);
    await outcome.filter({hasText: 'Live card 3'}).waitFor();
    await undoLast(3, 'counted');

    // The same printing from two sections makes one group of two. Only one belongs here.
    review.select('user1', 'scan-mystic');
    for (const number of [4, 5]) {
      await ready(); await present(number, 'mystic');
      await outcome.filter({hasText: 'Live card ' + number}).filter({hasText: 'Elvish Mystic'}).waitFor();
    }
    review.select('user1');
    await ready(); await present(6);
    await outcome.filter({hasText: 'Live card 6'}).waitFor();
    review.select('user1', 'scan-missing-set');
    await ready(); await present(7);
    await camera.locator('.col-scan-card-review').waitFor();
    await button(scan, 'Check later and continue scanning').click();
    await camera.locator('.col-scan-tray-button').filter({hasText: /1 to check/i}).waitFor();
    await button(camera, 'Stop camera').click();
    const reviewSkipped = button(scan, 'Review unidentified photos');
    const exclude = scan.getByRole('button', {name: 'Exclude from this section · Live card 7', exact: true});
    if (width === 393) {
      const skipped = scan.locator('.col-scan-check[data-scan-photo]').filter({hasText: 'Live card 7'});
      const thumbnail = async () => {
        const image = skipped.locator('.col-scan-source-photo img');
        await image.scrollIntoViewIfNeeded();
        return skipped.locator('.col-scan-source-photo img[src]').evaluate(async img => {
          await img.decode();
          const canvas = document.createElement('canvas'); canvas.width = canvas.height = 64;
          canvas.getContext('2d').drawImage(img, 0, 0, 64, 64);
          return canvas.toDataURL();
        });
      };
      const evidence = await thumbnail();
      await finish();
      await reviewSkipped.click();
      await checkInView(exclude);
      assert.equal(await thumbnail(), evidence, 'Reviewing provisional differences preserves the image for this copy');
      await saveAuditImage(page, path.join(review.out, 'review-skipped-' + width));
    }
    if (width === 393) await tapInView(page, exclude);
    else await exclude.tap();
    await exclude.waitFor({state: 'hidden'});
    assert.equal(await countOf('Llanowar Elves').inputValue(), '2', 'Exactly the two genuine Llanowar Elves should remain');
    assert.equal(await countOf('Elvish Mystic').inputValue(), '2');
    const remove = scan.getByRole('button', {name: /^Remove one copy of Elvish Mystic/i});
    await remove.scrollIntoViewIfNeeded();
    await saveAuditImage(page, path.join(review.out, 'remove-one-copy-' + width));
    await tapInView(page, remove);
    assert.equal(await countOf('Elvish Mystic').inputValue(), '1');
    await finish();
    assert.equal(await reviewSkipped.count(), 0, 'Excluding an unrelated capture must not leave an unknown count');
    await button(scan, 'Back to scanning').click();
    await remove.scrollIntoViewIfNeeded(); await tapInView(page, remove);
    await countOf('Elvish Mystic').waitFor({state: 'detached'});
    assert.equal(await countOf('Llanowar Elves').inputValue(), '2', 'Deleting an earlier wrong-section printing must preserve the later correct copy');
    assert.equal(posts.filter(pathname => pathname === SCAN).length, 7);
    assert.deepEqual(posts.filter(pathname => ![SCAN, SCAN + '/printings', 'audit preview'].includes(pathname)), [],
      'Corrections in an open audit must not write to storage or inventory');
    return {presentations: 7, undone: [2, 3], excluded: 7, remainingCopies: 2};
  } catch (error) {
    await saveAuditImage(page, path.join(review.out, 'correction-failure-' + width));
    throw new Error(error.message + '\nScanner: ' + (await scan.innerText()).slice(0, 1600), {cause: error});
  } finally {
    await page.evaluate(() => window.releaseScannerResponse?.());
    page.off('request', observe);
    review.select('user1');
    if (width === 393) await page.setViewportSize(viewport);
  }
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
  const action = button(dialog(page).locator('.sheet-foot'), label);
  await action.waitFor();
  const reachable = await action.evaluate(node => {
    const b = node.getBoundingClientRect();
    return b.top >= 0 && b.bottom <= innerHeight &&
      node.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2));
  });
  assert(reachable, label + ' should be reachable in the visible action bar');
  return action;
}

async function checkScanStart(review, page, name) {
  const scan = dialog(page);
  const live = scan.getByRole('region', {name: 'Live camera', exact: true});
  await live.locator('video').waitFor();
  await checkInView(live.locator('.col-scan-tray-button'));
  await saveAuditImage(page, path.join(review.out, name + '-' + page.viewportSize().width));
  await button(live, 'Stop camera').click();
  await checkInView(button(scan, 'Finish audit'));
  const tips = scan.locator('details').filter({has: page.locator('summary').filter({hasText: /scanning tips/i})});
  assert.equal(await tips.evaluate(node => node.open), false, 'Detailed instructions should start folded');
  const grid = button(scan, 'Grid or scanner images');
  const files = scan.getByLabel('Choose grid or scanner images', {exact:true});
  assert.equal(await files.isVisible(), false, 'Batch inputs should stay tucked away on opening');
  await grid.click();
  await files.waitFor();
  await grid.click();
  assert.equal(await files.isVisible(), false);
}

async function enterScanner(review, page, card = false) {
  // Each independent batch starts in a fresh document. The fake stream is installed
  // before the ordinary Scan navigation can ask the browser for a real camera.
  await page.goto(review.pageUrl('/#/collection'));
  await page.reload();
  await page.getByRole('link', {name: 'Audit cards', exact: true}).waitFor();
  await installSyntheticCamera(page, true, card);
  await page.getByRole('link', {name:'Scan', exact:true}).first().click();
  await button(page, 'Storage section').waitFor();
}

async function auditStorage(review, context, page, viewport) {
  const {width, commit} = viewport;
  const inventory = () => review.readFixture(context, INVENTORY);
  const before = await inventory();
  assert.equal(before.editable, false, 'This fixture profile may only reconcile household audits');
  const prematureReads = [];
  const trackRead = request => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === SCAN) prematureReads.push(request.postDataJSON());
  };
  page.on('request', trackRead);
  await enterScanner(review, page, 'red');
  await page.waitForFunction(() => window.auditDrawnFrames >= 16);
  assert.equal(prematureReads.length, 0, 'The card already in the frame must wait for an audit target');
  assert.equal(await page.locator('dialog[open]').getByRole('button', {name:'Add', exact:true}).count(), 0,
    'A household auditor has no Add mode');
  page.off('request', trackRead);
  await page.evaluate(() => { window.auditFixtureCard = false; });
  const household = page.getByRole('button', {name: /Household box/i});
  const openHousehold = async () => {
    await enterScanner(review, page);
    await button(page, 'Storage section').click();
    await household.click();
  };
  await button(page, 'Storage section').click();
  const white = page.getByRole('button', {name: /Row 1.*White creatures/i});
  const blue = page.getByRole('button', {name: /Row 1.*Blue creatures/i});
  const swatch = control => control.locator('.col-map-swatch').evaluate(node => getComputedStyle(node).backgroundColor);
  assert.notEqual(await swatch(white), await swatch(blue), 'Named dividers should also retain their colours');
  await white.scrollIntoViewIfNeeded();
  await saveAuditImage(page, path.join(review.out, 'scan-storage-choices-' + width));
  const map = await review.readFixture(context, SECTION + '?space=home');
  const section = map.sections.find(row => row.container === 'Household box').id;
  assert(section);
  await white.press('Enter');
  await checkScanStart(review, page, 'scan-storage-start');
  await openHousehold();
  let corrections, finishCorrections;
  if (width < 500 && context.browser().browserType().name() === 'chromium') {
    // Test the scanner on a separate audit, then discard that unsaved count.
    const scan = dialog(page);
    await checkHandsFreeReview(review, page, scan, 'user1');
    await openHousehold();
    corrections = await checkStorageScanCorrections(review, page, dialog(page));
    assert.deepEqual((await inventory()).rows, before.rows, 'Correcting scan mistakes changed the household inventory');
    await openHousehold();
    finishCorrections = await checkStorageScanFinishes(review, page, dialog(page));
    assert.deepEqual((await inventory()).rows, before.rows, 'Correcting scan finishes changed the household inventory');
    await openHousehold();
  }
  await button(dialog(page), 'Stop camera').click();
  const scanResult = await scanOne(review, page, {retry: width === 320 ? 'whole' : undefined});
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
      await button(dialog(reopened), 'Cancel').click();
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
  return {scan: scanResult, corrections, finishCorrections, selected: ['Llanowar Elves (SFT 1) — scanned 3', 'Synthetic spare Elf (SFT 11) — current 1'],
    reloadedOwnedQuantity: commit ? 4 : null};
}

async function auditDeck(review, context, page, viewport) {
  const before = await review.readFixture(context, BOX);
  const intended = () => review.readFixture(context, '/api/deck?id=' + encodeURIComponent(DECK));
  const savedList = await intended();
  const collection = await review.readFixture(context, INVENTORY);
  await enterScanner(review, page);
  await button(page, 'Deck box').click();
  const deck = page.getByRole('button', {name: /Fixture token kit deck/i});
  await deck.getByRole('img', {name: 'Colours: green', exact:true}).waitFor();
  await saveAuditImage(page, path.join(review.out, 'scan-deck-choices-' + viewport.width));
  await deck.click();
  await button(page, 'Main deck').click();
  await checkScanStart(review, page, 'scan-deck-start');
  const scanResult = await scanOne(review, page, {retry: viewport.width >= 393 ? 'footer' : undefined,
    artwork: viewport.width === 320,
    live: viewport.width >= 1000 && context.browser().browserType().name() === 'chromium'});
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
  return {scan: scanResult, countBefore: before.decks[0].take_apart.card_count, previewCount: preview.card_count,
    reloadedCount: viewport.commit ? 61 : null};
}

async function runSharedAudit(review, viewport) {
  review.select('user1');
  const context = await review.context({width: viewport.width, height: viewport.height,
    coarse: viewport.width < 500, acceptDownloads: viewport.width === 393});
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
    throw new Error([error.message, ...result.page_errors.map(e => JSON.stringify(e)),
      'Visible controls: ' + (await page.locator('body').innerText()).slice(-1800)].join('\n'), {cause: error});
  } finally {
    await context.close();
  }
}

/** Correct one complete storage read while holding the phone, then another from its grouped row. */
async function checkStorageScanFinishes(review, page, scan) {
  const viewport = page.viewportSize(), width = viewport.width;
  const camera = scan.getByRole('region', {name: 'Live camera', exact: true});
  const outcome = camera.locator('.col-scan-outcome');
  const group = finish => scan.locator('.col-scan-line').filter({has: page.getByText(
    'Elvish Mystic (SFT 2 · ' + (finish === 'foil' ? 'Foil' : 'Non-foil') + ')', {exact: true})});
  const bounds = {};
  async function tapFinish(name, control) {
    await control.waitFor();
    const box = await control.boundingBox(), size = page.viewportSize();
    assert(box && box.x >= 0 && box.y >= 0 && box.x + box.width <= size.width + 1 && box.y + box.height <= size.height + 1,
      name + ' must fit on screen: ' + JSON.stringify(box));
    bounds[name] = [box.x, box.y, box.width, box.height].map(Math.round);
    await tapInView(page, control);
  }
  let reads = 0;
  const countRead = request => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === SCAN) reads++;
  };
  page.on('request', countRead);
  try {
    if (width === 393) await page.setViewportSize({width, height: 700});
    review.select('user1', 'scan-mystic');
    await selectStackFinish(scan);
    await page.evaluate(() => { window.auditFixtureCard = 'mystic'; });
    for (const number of [1, 2, 3]) {
      if (number > 1) {
        await page.evaluate(() => { window.auditFixtureCard = false; });
        await camera.locator('.col-scan-live-status[data-state="ready"]').waitFor();
        if (number === 3) await holdNextScanResponse(page);
        await page.evaluate(() => { window.auditFixtureCard = 'mystic'; });
      }
      if (number < 3) await outcome.and(camera.locator(`[data-state="added"][data-source="Live card ${number}"]`))
        .filter({hasText: /SFT 2.*Non-foil/i}).waitFor();
    }
    await page.waitForFunction(() => window.firstBurstAnswer);
    await latestActions(camera);
    await camera.getByRole('button', {name: 'Undo #3', exact: true}).waitFor();
    const mark = camera.getByRole('button', {name: /^Mark foil.*Live card 2/i});
    await tapFinish('live', mark);
    const corrected = outcome.and(camera.locator('[data-state="confirmed"][data-source="Live card 2"]'));
    await corrected.filter({hasText: /Elvish Mystic.*SFT 2 · Foil/i}).waitFor();
    await checkInView(camera.locator('.col-scan-latest-toggle'));
    assert.equal(await camera.locator('.col-scan-tally').innerText(), '2 counted · 0 to check');
    const tray = scan.locator('.col-scan-batch-review');
    const stepper = camera.locator('.col-scan-copy-stepper');
    const plus = stepper.getByRole('button', {name: /^Add one identical copy of /i});
    const minus = stepper.getByRole('button', {name: /^Remove one copy of /i});
    const sourceLabel = stepper.getByText('#2', {exact:true});
    await checkInView(sourceLabel);
    assert.match(await plus.getAttribute('aria-label'), /Foil.*Live card 2/i);
    await tapFinish('plusWhileReadingNext', plus);
    assert.equal(await camera.locator('.col-scan-tally').innerText(), '3 counted · 0 to check');
    await checkInView(sourceLabel);
    await tapFinish('minusWhileReadingNext', minus);
    assert.equal(await camera.locator('.col-scan-tally').innerText(), '2 counted · 0 to check');
    await saveAuditImage(page, path.join(review.out, 'finish-corrected-live-' + width));
    await page.evaluate(() => window.releaseScannerResponse());
    await camera.getByRole('button', {name:/^Review 3 scanned cards\. 3 counted · 0 to check/}).waitFor();
    await checkInView(sourceLabel);
    assert.match(await plus.getAttribute('aria-label'), /Foil.*Live card 2/i);
    await latestActions(camera, false);
    await outcome.and(camera.locator('[data-state="added"][data-source="Live card 3"]')).filter({hasText: 'Non-foil'}).waitFor();
    assert.equal(await camera.locator('.col-scan-tally').innerText(), '3 counted · 0 to check');
    await latestActions(camera);
    await checkInView(stepper.getByText('#3', {exact:true}));
    if (width === 393) await page.setViewportSize(viewport);
    await tapFinish('duplicatePlus', plus);
    await tapInView(page, plus);
    await tapFinish('duplicateMinus', minus);
    assert.equal(await camera.locator('.col-scan-tally').innerText(), '4 counted · 0 to check');
    await tapInView(page, camera.locator('.col-scan-tray-button'));
    await tray.waitFor();
    const countOf = finish => group(finish).getByRole('spinbutton');
    assert.equal(await countOf('nonfoil').inputValue(), '3', 'Adding a duplicate should repeat the last nonfoil printing');
    assert.equal(await countOf('foil').inputValue(), '1', 'The earlier foil copy must retain its finish and count');
    await tapInView(page, button(scan, 'Back to camera'));
    await latestActions(camera);
    await tapInView(page, minus);
    assert.equal(await camera.locator('.col-scan-tally').innerText(), '3 counted · 0 to check');
    assert.equal(reads, 3, 'Counting identical copies should use the recognized printing without another scan');
    if (width === 393) await page.setViewportSize({width, height: 700});
    // The completed receipts stay correctable even when there are no uncertain cards.
    if (width === 393) {
      await tapInView(page, camera.locator('.col-scan-tray-button'));
      await tray.waitFor();
    } else {
      await tapInView(page, button(camera, 'Stop camera'));
    }
    assert.equal(await countOf('nonfoil').inputValue(), '2');
    assert.equal(await countOf('foil').inputValue(), '1');
    const change = group('nonfoil').getByRole('button', {name: /^Change one copy.s finish/i});
    await change.scrollIntoViewIfNeeded();
    await tapFinish('group', change);
    const choices = group('nonfoil').getByRole('group', {name: 'Finish of one copy'});
    const foil = button(choices, 'Foil');
    await foil.scrollIntoViewIfNeeded();
    assert(await scan.evaluate(node => node.scrollWidth <= node.clientWidth + 1), 'Single-copy finish choices must fit the phone width');
    await saveAuditImage(page, path.join(review.out, 'finish-choice-one-copy-' + width));
    await tapFinish('choice', foil);
    assert.equal(await countOf('nonfoil').inputValue(), '1');
    assert.equal(await countOf('foil').inputValue(), '2');
    if (width === 393) {
      await button(scan, 'Back to camera').click();
      await checkInView(camera.locator('.col-scan-tray-button'));
      await tapInView(page, button(camera, 'Stop camera'));
      assert.equal(await countOf('foil').inputValue(), '2', 'Keep earlier copy corrections after returning to the camera');
    }
    assert.equal(reads, 3, 'Correcting a finish must not request another scan');
    return {captures: reads, correctedLiveSource: 'Live card 2', finalCopies: {nonfoil: 1, foil: 2}, bounds};
  } catch (error) {
    await saveAuditImage(page, path.join(review.out, 'finish-correction-failure-' + width));
    throw new Error(error.message + '\nScanner: ' + (await scan.innerText()).slice(0, 2000), {cause: error});
  } finally {
    await page.evaluate(() => window.releaseScannerResponse?.());
    page.off('request', countRead);
    review.select('user1');
    if (width === 393) await page.setViewportSize(viewport);
  }
}

module.exports = {runSharedAudit, checkHandsFreeReview};
if (require.main === module) run('shared-audits', async review => {
  review.report.results = [];
  review.report.results.push(await require('./scanner-mode-switch.js').checkScannerModes(review));
  review.save();
  for (const [width, height] of [[320, 568], [393, 852], [1440, 900]]) {
    review.report.results.push(await runSharedAudit(review, {width, height, commit: width === 1440}));
    review.save();
  }
});
