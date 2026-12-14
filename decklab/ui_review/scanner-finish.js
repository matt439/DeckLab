'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');
const {installSyntheticCamera} = require('./shared-audit-camera.js');

async function checkFinish(review, mode, width, height) {
  review.select('matt');
  const context = await review.context({width, height, coarse:true});
  const page = await context.newPage();
  const result = {mode, width, height, page_errors:[], http_errors:[]};
  review.observe(page, result.page_errors, result.http_errors);
  page.setDefaultTimeout(8000);
  const button = (root, name) => root.getByRole('button', {name, exact:true});
  let captures = 0;
  page.on('request', req => {
    if (req.method() === 'POST' && new URL(req.url()).pathname === '/api/collection/scan') captures++;
  });
  try {
    await page.goto(review.pageUrl('/#/collection'));
    await page.getByRole('link', {name:'Scan', exact:true}).first().waitFor();
    assert.equal(await page.evaluate(() => colScanDebugEnabled()), true, 'Scan diagnostics are enabled automatically for admins');
    const inventory = () => review.readFixture(context, '/api/collection/rows?space=home');
    const before = await inventory();
    assert.match(before.sha256, /^[0-9a-f]{64}$/, 'Inventory comparison requires the fixture revision');
    await installSyntheticCamera(page, true);
    await page.getByRole('link', {name:'Scan', exact:true}).first().click();
    const scan = page.locator('dialog[open]').last();
    if (mode === 'storage') {
      await button(scan, 'Audit').tap();
      await button(scan, 'Storage section').tap();
      await scan.getByRole('button', {name:/Household box/}).tap();
    }
    const camera = scan.getByRole('region', {name:'Live camera', exact:true});
    const editor = camera.getByRole('region', {name:'Check captured card'});
    const finishes = editor.getByRole('group', {name:'Finish of this copy'});
    const tray = scan.getByRole('region', {name:'Review scanned cards'});
    async function present(fixtureCase, n) {
      review.select('matt', fixtureCase);
      await camera.locator('.col-scan-live-guide[data-state="ready"]').waitFor();
      const response = page.waitForResponse(reply => new URL(reply.url()).pathname === '/api/collection/scan');
      await page.evaluate(card => { window.auditFixtureCard = card; },
        fixtureCase === 'scan-shared-footer' ? {name:'Finish Witness', collector:'TST 151'} :
          {name:'Printing Witness', collector:'TST 101'});
      const answer = await (await response).json();
      await page.evaluate(() => { window.auditFixtureCard = false; });
      await finishes.waitFor();
      assert.match(await editor.innerText(), new RegExp('Live card ' + n));
      return answer;
    }
    const family = await present('scan-shared-footer', 1);
    assert(family.stamp_check, 'Fixture recognition must retain the stamped sibling');
    assert.deepEqual(await finishes.getByRole('button').allTextContents(), ['Non-foil', 'Foil']);
    assert(!(await editor.innerText()).includes(family.stamp_check), 'Only ask about the stamp after finish leaves a choice');
    const nonfoil = button(finishes, 'Non-foil');
    assert(await nonfoil.evaluate(node => {
      const r = node.getBoundingClientRect();
      return r.x >= 0 && r.right <= innerWidth + 1 && r.y >= 0 && r.bottom <= innerHeight + 1 &&
        node.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    }), 'The finish choice must be visible and tappable at phone width');
    await page.screenshot({path:path.join(review.out, mode + '-finish-question-' + width + '.png'), animations:'disabled'});
    await button(editor, 'View batch').tap();
    await tray.getByText('Choose finish', {exact:true}).waitFor();
    assert.doesNotMatch(await tray.innerText(), /First pass|finish choice pending/);
    assert.match(await scan.locator('.col-scan-diag-details .col-scan-first-pass').textContent(),
      /First pass · 1 live scan · 0 printing checks \(0%\) · 0 finish-only prompts · 1 finish choice pending/);
    await tray.getByRole('button', {name:/^Check .*Live card 1/}).tap();
    await nonfoil.tap();
    if (await tray.isVisible()) await button(scan, 'Back to camera').tap();

    async function checkDiagnostics(pattern) {
      await camera.getByRole('button', {name:/^Camera settings/}).tap();
      const diag = camera.locator('.col-scan-diag-details');
      await diag.waitFor();
      if (!(await diag.evaluate(node => node.open))) await diag.locator('summary').tap();
      await diag.locator('.col-scan-first-pass').filter({hasText: pattern}).waitFor();
      await button(camera, 'Back to camera').tap();
    }

    await present('scan-shared-footer', 2);
    await button(finishes, 'Foil').tap();
    const matching = editor.getByRole('group', {name:'Matching printings'});
    assert.equal(await matching.getByRole('button').count(), 2, 'Foil must keep both compatible editions');
    assert((await editor.innerText()).includes(family.stamp_check));
    const promo = matching.getByRole('button', {name:/PTST 151s/i});
    await promo.tap();
    await present('scan-missing-finish', 3);
    await button(finishes, 'Non-foil').tap();
    await checkDiagnostics(/First pass · 3 live scans · 1 printing check \(33\.3%\) · 2 finish-only prompts/);
    await camera.locator('.col-scan-tray-button').tap();
    await tray.waitFor();
    assert.doesNotMatch(await tray.innerText(), /First pass/);
    const groups = tray.locator('.col-scan-line');
    assert.equal(await groups.count(), 3);
    for (const group of await groups.all()) assert.equal(await group.getByRole('spinbutton').inputValue(), '1');
    await button(scan, 'Back to camera').tap();
    await present('scan-shared-footer', 4);
    await editor.getByText('Choose the printing directly', {exact:true}).tap();
    await editor.getByRole('button', {name:/^Choose PTST 151s/i}).tap();
    await checkDiagnostics(/First pass · 4 live scans · 2 printing checks \(50%\) · 2 finish-only prompts/);
    await camera.locator('.col-scan-tray-button').tap();
    await tray.waitFor();
    assert.doesNotMatch(await tray.innerText(), /First pass/);
    assert.equal(await groups.count(), 3, 'Choosing the promo directly must increase its existing group');
    result.counted = [];
    for (const group of await groups.all()) {
      const printing = await group.locator('.col-scan-what').innerText();
      const finish = mode === 'intake' ? await group.locator('[data-scan-editor="finish"]').inputValue() :
        printing.includes('Non-foil') ? 'nonfoil' : printing.includes('Foil') ? 'foil' : null;
      const qty = Number(await group.getByRole('spinbutton').inputValue());
      result.counted.push({printing, finish, qty});
    }
    for (const [pattern, count, finish] of [[/\(TST 151\b/,1,'nonfoil'], [/\(PTST 151s\b/,2,'foil'], [/\(TST 101\b/,1,'nonfoil']]) {
      const row = result.counted.find(r => pattern.test(r.printing));
      assert(row && row.qty === count && row.finish === finish, JSON.stringify(result.counted));
    }
    assert.equal(captures, 4, 'Each physical copy should produce exactly one scan request');
    assert.equal((await inventory()).sha256, before.sha256);
    await page.screenshot({path:path.join(review.out, mode + '-finish-review-' + width + '.png'), animations:'disabled'});
    assert.deepEqual(result.page_errors, []);
    assert.deepEqual(result.http_errors, []);
    return result;
  } catch (error) {
    if (!page.isClosed()) {
      await page.screenshot({path:path.join(review.out, mode + '-failure.png'), animations:'disabled'}).catch(() => {});
      const dialogs = await page.locator('dialog[open]').allInnerTexts().catch(() => []);
      if (dialogs.length) throw new Error(error.message + '\nScanner: ' + dialogs.at(-1).slice(-2600), {cause:error});
    }
    throw error;
  } finally {
    await context.close();
    review.select('matt');
  }
}

run('scanner-finish', async review => {
  review.report.results = [];
  for (const [mode, width, height] of [['intake', 320, 568], ['storage', 393, 852]]) {
    review.report.results.push(await checkFinish(review, mode, width, height));
    review.save();
  }
});
