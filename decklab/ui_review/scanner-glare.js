'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {installSyntheticCamera} = require('./shared-audit-camera.js');

async function checkMarkedField(camera, field) {
  const marker = camera.locator('.col-scan-glare-overlay [data-field="' + field + '"] polygon').first();
  await marker.waitFor({state:'visible'});
  const words = {title:/glare over the card name/i, collector:/glare over the collector text/i,
    symbol:/glare over the set symbol area/i}[field];
  await camera.locator('[role="status"]').filter({hasText:words}).first().waitFor();
  const position = await marker.evaluate(polygon => {
    const video = polygon.closest('.col-scan-live-frame').querySelector('video').getBoundingClientRect();
    const [u, v] = window.auditGlareCentre;
    const spot = new DOMPoint(video.left + u * video.width, video.top + v * video.height);
    const local = spot.matrixTransform(polygon.getScreenCTM().inverse());
    const corners = Array.from(polygon.points, p => ({x:p.x, y:p.y}));
    const sides = corners.map((a, i) => {
      const b = corners[(i+1) % corners.length];
      return (b.x-a.x) * (local.y-a.y) - (b.y-a.y) * (local.x-a.x);
    });
    return {containsHighlight:sides.length === 4 && (sides.every(x => x >= 0) || sides.every(x => x <= 0)),
      stroke:getComputedStyle(polygon).stroke, corners, point:[local.x, local.y]};
  });
  assert.notEqual(position.stroke, 'none', 'The affected card field needs a visible border');
  assert(position.containsHighlight, 'The marked ' + field + ' field must cover the reflection in the live video: ' + JSON.stringify(position));
  assert.equal(await camera.locator('.col-scan-glare-overlay g:not([hidden])').count(), 1);
}

/** Present the same card with a reflection in the normal feed and during a user-controlled tilt. */
async function verifyScannerGlare(review, context, page, portrait) {
  const face = {name:'Printing Witness', collector:''};
  const label = portrait ? 'upright' : 'sideways';
  await installSyntheticCamera(page, portrait);
  review.select('matt', 'scan-name-only');
  if (!portrait) await page.setViewportSize({width:840, height:450});
  await page.evaluate(() => { window.auditFixtureGlare = 'clear'; });
  await page.getByRole('link', {name:'Scan', exact:true}).click();
  await page.waitForFunction(() => Boolean(document.querySelector('dialog[open]') || document.querySelector('[data-open-scanner]')));
  if (!(await page.locator('dialog[open]').count())) {
    await page.getByRole('button', {name:'Open camera', exact:true}).click();
  }
  const camera = page.getByRole('region', {name:'Live camera', exact:true});
  const ready = camera.locator('.col-scan-live-guide[data-state="ready"]');
  await ready.waitFor();
  await page.evaluate(card => { window.auditFixtureCard = card; window.auditFixtureGlare = 'title'; }, face);
  await checkMarkedField(camera, 'title');
  const reviewPanel = camera.getByRole('region', {name:'Check captured card', exact:true});
  await reviewPanel.getByRole('button', {name:'Tilt and rescan', exact:true}).click();
  const inline = camera.locator('.col-scan-inline-retry');
  const shutter = inline.getByRole('button', {name:/^Capture tilted card/});
  await shutter.waitFor();
  await page.evaluate(() => { window.auditFixtureGlare = 'collector'; });
  await checkMarkedField(camera, 'collector');
  assert(await shutter.isEnabled(), 'A reflection leaves the manual shutter available');
  await page.screenshot({path:path.join(review.out, 'glare-collector-' + label + '.png'), animations:'disabled'});
  await page.evaluate(() => { window.auditFixtureGlare = 'symbol'; });
  await checkMarkedField(camera, 'symbol');

  // The same bright reflection now falls on the illustration. Its old warning must clear.
  await page.evaluate(() => { window.auditFixtureGlare = 'art'; });
  await camera.locator('.col-scan-glare-overlay').waitFor({state:'hidden'});
  await inline.locator('[role="status"]').filter({hasText:/glare over/i}).waitFor({state:'hidden'});
  assert(await shutter.isEnabled());
  review.select('matt', 'scan-missing-finish');
  const [reply] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === '/api/collection/scan' && r.request().method() === 'POST'),
    shutter.click()
  ]);
  assert(reply.ok());
  await reviewPanel.getByRole('button', {name:'Non-foil', exact:true}).click();
  await camera.getByRole('button', {name:/^Review 1 scanned card\. 1 pending/}).waitFor();
}

module.exports = {verifyScannerGlare};
