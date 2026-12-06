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
const SCAN = '/api/collection/scan';
const dialog = page => page.locator('dialog[open]').last();
const button = (root, name) => root.getByRole('button', {name, exact: true});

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
  const shown = await control.evaluate(async node => {
    await new Promise(requestAnimationFrame);
    const b = node.getBoundingClientRect();
    return [b.top + 2, b.bottom - 2].every(y => node.contains(document.elementFromPoint(b.left + b.width / 2, y)));
  });
  assert(shown, (await control.innerText()) + ' should be in view and clear of the heading and action bar');
}

/** Tap where the control is displayed, without Playwright scrolling to it. */
async function tapInView(page, control) {
  await checkInView(control);
  const box = await control.boundingBox();
  assert(box);
  await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
}

async function choosePhoto(page, input) {
  const [picker] = await Promise.all([page.waitForEvent('filechooser'), input.click()]);
  await picker.setFiles(PHOTO);
}

async function startSyntheticCamera(page, scan, phone = false) {
  await page.evaluate(portrait => {
    const start = OscillatorNode.prototype.start;
    window.auditCueNotes = [];
    OscillatorNode.prototype.start = function (...args) {
      window.auditCueNotes.push(this.frequency.value);
      return start.apply(this, args);
    };
    navigator.mediaDevices.getUserMedia = async () => {
      const surface = document.createElement('canvas');
      surface.width = portrait ? 540 : 960; surface.height = portrait ? 960 : 540;
      const context = surface.getContext('2d');
      const stream = surface.captureStream(15);
      const timer = setInterval(() => {
        if (stream.getVideoTracks()[0].readyState === 'ended') { clearInterval(timer); return; }
        if (window.auditFixtureCloseup) {
          context.fillStyle = '#262b28'; context.fillRect(0, 0, surface.width, surface.height);
          context.fillStyle = 'white'; context.font = 'bold 77px sans-serif';
          context.fillText('FDN • EN', 200, 305);
          window.auditFooterDrawn = true;
          return;
        }
        context.fillStyle = '#888'; context.fillRect(0, 0, surface.width, surface.height);
        if (portrait && !window.auditFixtureCard) return;
        context.save();
        if (portrait) context.translate(56, 194);
        else { context.translate(194, 484); context.rotate(-Math.PI / 2); }
        context.fillStyle = '#e9e5cf'; context.fillRect(0, 0, 428, 572);
        if (portrait) {
          context.fillStyle = '#557151'; context.fillRect(18, 50, 392, 340);
          context.strokeStyle = '#c8d5bb'; context.lineWidth = 6;
          for (let x = 40; x < 400; x += 24) {
            context.beginPath(); context.moveTo(x, 365); context.lineTo(410 - x, 70); context.stroke();
          }
          context.fillStyle = '#283529'; context.font = '19px sans-serif';
          context.fillText('Creature — Elf Druid', 18, 422);
        }
        context.fillStyle = '#283529'; context.font = '25px sans-serif'; context.fillText('Llanowar Elves', 20, 36);
        context.font = '16px sans-serif'; context.fillText('0227', 18, 547);
        context.restore();
      }, 65);
      return stream;
    };
  }, phone);
  await button(scan, 'Start live camera').click();
}

/** Keep the device in one hand and move physical copies through the guide with the other. */
async function checkHandsFreeReview(review, page, scan, profile) {
  const viewport = page.viewportSize();
  const width = viewport.width;
  const camera = scan.getByRole('region', {name: 'Live camera', exact: true});
  const status = camera.locator('.col-scan-live-status');
  const check = camera.locator('.col-scan-live-review');
  const releaseGuide = () => page.evaluate(() => { window.auditFixtureCard = false; });
  const presentCard = () => page.evaluate(() => { window.auditFixtureCard = true; });
  const captureNext = button(camera, 'Capture next card');
  const scene = profile === 'matt' ? 'intake' : 'storage';
  const layouts = {};
  const recordLayout = () => scan.evaluate(node => {
    const bounds = selector => {
      const {x, y, width, height} = node.querySelector(selector).getBoundingClientRect();
      return [x, y, width, height].map(Math.round);
    };
    return {viewport: [innerWidth, innerHeight], scrollTop: node.querySelector('.sheet-body').scrollTop,
      status: bounds('.col-scan-live-status'), guide: bounds('.col-scan-live-guide'),
      review: bounds('.col-scan-live-review'), controls: bounds('.col-scan-camera-controls')};
  });
  let reads = 0;
  const count = request => { if (request.method() === 'POST' && new URL(request.url()).pathname === SCAN) reads++; };
  page.on('request', count);
  try {
    if (width === 393) await page.setViewportSize({width, height: 700});
    if (scene === 'storage') {
      // Exercise the space a named row and divider take up on a household phone.
      await scan.getByRole('heading', {name: 'Household box', exact: true}).evaluate(title => {
        title.textContent = 'Fixture box · Row 1 · Artifact creatures';
      });
    }
    review.select(profile, scene === 'intake' ? 'scan-artwork' : 'scan-missing-set');
    await startSyntheticCamera(page, scan, true);
    await button(camera, 'Start auto-capture').click();
    await submit(page, SCAN, presentCard);
    await check.waitFor();
    await checkInView(status);
    await checkInView(check);
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-partial-' + width));

    // Removing a card should rearm hands-free capture for an identical replacement.
    // Check status here before placing the next card, as a person would do.
    await releaseGuide();
    await button(camera, 'Capture card').waitFor();
    review.select(profile);
    await submit(page, SCAN, presentCard);
    const outcome = camera.locator('.col-scan-outcome[data-state="added"]');
    await outcome.filter({hasText: 'Live card 2'}).waitFor();
    await captureNext.and(camera.locator('button:enabled')).waitFor();
    await checkInView(status);
    await checkInView(outcome);
    await checkInView(captureNext);
    await checkInView(check); // The previous card still needs a decision.
    layouts.beforeTap = await recordLayout();
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-next-' + width));

    // A new card can also be counted manually if a moving phone never sees the calibrated mat.
    await submit(page, SCAN, () => tapInView(page, captureNext));
    await outcome.filter({hasText: 'Live card 3'}).waitFor();
    layouts.afterTap = await recordLayout();
    await tapInView(page, check);
    const reviewCard = scan.locator('.col-scan-card-review');
    await reviewCard.waitFor();
    assert.match(await reviewCard.innerText(), /Live card 1/);
    const back = button(scan, 'Back to camera');
    await checkInView(back);
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-review-' + width));
    await tapInView(page, back);
    await reviewCard.waitFor({state: 'hidden'});
    await checkInView(status);
    await tapInView(page, check);
    if (scene === 'intake') {
      await reviewCard.getByRole('button', {name: /Suggested by artwork/}).first().click();
      await reviewCard.getByRole('button', {name: /Llanowar Elves \(FDN 227/}).first().click();
    } else await reviewCard.getByRole('button', {name: /FDN 227.*Non-foil/}).first().click();
    await reviewCard.waitFor({state: 'hidden'});
    await check.waitFor({state: 'hidden'});
    await checkInView(status);
    assert.equal(reads, 3, 'Review and return should not count a fourth copy');
    await button(camera, 'Stop camera').click();
    if (scene === 'intake') await button(scan, 'Review 3 cards').waitFor();
    else assert.equal(await scan.getByRole('spinbutton', {name: 'Copies of Llanowar Elves', exact: true}).inputValue(), '3');
  } catch (error) {
    await saveAuditImage(page, path.join(review.out, 'hands-free-' + scene + '-failure-' + width));
    throw new Error(error.message + '\nScanner: ' + (await scan.innerText()).slice(0, 1400), {cause: error});
  } finally {
    page.off('request', count);
    review.select(profile);
    await writeFile(path.join(review.out, 'hands-free-' + scene + '-' + width + '.json'),
      JSON.stringify(layouts, null, 2) + '\n');
    if (width === 393) await page.setViewportSize(viewport);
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
    await scan.locator('.col-scan-captured').evaluate(node => {
      window.auditCaptureSeen = false;
      const changes = new MutationObserver(() => {
        if (node.getClientRects().length && /captured/.test(node.textContent)) {
          window.auditCaptureSeen = true;
          changes.disconnect();
        }
      });
      changes.observe(node, {subtree: true, childList: true, attributes: true});
    });
  }
  if (live) await startSyntheticCamera(page, scan);
  let answer = await submit(page, SCAN, () => live ? button(scan, 'Capture card').click() : choosePhoto(page, photo));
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
    await button(scan, 'FDN 227 Non-foil').click();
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
    await checkInView(partial);
    const indicators = scan.locator('.col-scan-indicators');
    const primary = live ? indicators.locator('.col-scan-live-review') :
      button(indicators, footer ? 'Read set close-up' : 'Retry card');
    await primary.waitFor();
    await checkInView(primary);
    await saveAuditImage(page, path.join(review.out, 'partial-' + retry + '-' + page.viewportSize().width));
    await primary.click();
    if (live) await button(scan.locator('.col-scan-card-review'), footer ? 'Read set close-up' : 'Retry card').click();
    const closeup = dialog(page);
    if (footer) {
      await closeup.getByRole('heading', {name: 'Rescan set code', exact: true}).waitFor();
      assert.match(await closeup.innerText(), /Frame just the set code/);
      assert.match(await closeup.innerText(), /#227/);
    }
    if (live) {
      await page.evaluate(() => { window.auditFixtureCloseup = true; });
      await page.waitForFunction(() => window.auditFooterDrawn);
      await closeup.locator('video').evaluate(video => new Promise(resolve => video.requestVideoFrameCallback(resolve)));
      const guide = await closeup.locator('.col-scan-live-guide').boundingBox();
      assert(guide && guide.width > 3 * guide.height, 'Collector text should use a wide close-up guide');
      await saveAuditImage(page, path.join(review.out, 'live-footer-guide-' + page.viewportSize().width));
    }
    review.select('user1', footer ? 'scan-set-only' : 'complete');
    answer = await submit(page, SCAN, () => live ? button(closeup, 'Capture set text').click() :
      choosePhoto(page, closeup.getByLabel(footer ? 'Take a close-up photo of the set code' :
        'Take a new photo of the whole card', {exact: true})), sent => {
      assert.equal(sent.audit, true);
      if (footer) {
        assert.equal(sent.footer.name, 'Llanowar Elves');
        assert.equal(sent.footer.number, '227');
      } else assert.equal(sent.footer, undefined);
    });
    if (footer) assert.deepEqual(answer.lines, ['FDN • EN'], 'The retry used only the set text to complete the previous scan');
    review.select('user1');
  }
  assert(answer.proposals.some(p => p.set === 'fdn' && p.collector_number === '227'));
  const complete = scan.locator('.col-scan-outcome:is([data-state="added"], [data-state="confirmed"])');
  await complete.filter({hasText: /FDN 227/}).waitFor();
  if (retry) await checkInView(complete);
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
  if (width < 500 && context.browser().browserType().name() === 'chromium') {
    // Test the scanner on a separate audit, then discard that unsaved count.
    const scan = dialog(page);
    await scan.getByRole('combobox', {name: 'Finish of this stack'}).selectOption('nonfoil');
    await checkHandsFreeReview(review, page, scan, 'user1');
    await page.goto(review.pageUrl('/#/audit'), {waitUntil: 'domcontentloaded'});
    await picker.selectOption(section);
    await button(page, 'Scan section').click();
  }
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
  return {scan: scanResult, selected: ['Llanowar Elves (SFT 1) — scanned 3', 'Synthetic spare Elf (SFT 11) — current 1'],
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

module.exports = {runSharedAudit, checkHandsFreeReview};
if (require.main === module) run('shared-audits', async review => {
  review.report.results = [];
  for (const [width, height] of [[320, 568], [393, 852], [1440, 900]]) {
    review.report.results.push(await runSharedAudit(review, {width, height, commit: width === 1440}));
    review.save();
  }
});
