'use strict';
const assert = require('node:assert/strict');
const {run} = require('./common.js');

run('draft-recovery', async review => {
  const context = await review.context({width: 393, height: 852, coarse: true, acceptDownloads: true});
  const page = await context.newPage();
  const errors = [], httpErrors = [];
  review.observe(page, errors, httpErrors);
  try {
    async function openRecovery() {
      const recovery = page.locator('#help-recovery');
      assert.equal(await recovery.evaluate(node => node.open), false);
      await recovery.locator(':scope > summary').click();
    }
    async function open(profile) {
      review.select(profile);
      await page.goto('about:blank');
      await page.goto(review.pageUrl('/#/help'), {waitUntil: 'domcontentloaded'});
      await openRecovery();
      await page.getByRole('button', {name: 'Recover a deck draft'}).click();
    }
    async function downloadFile(action, filename) {
      const [file] = await Promise.all([page.waitForEvent('download'),
        page.getByRole('button', {name: action}).click()]);
      assert.equal(file.suggestedFilename(), filename);
      const chunks = [];
      for await (const chunk of await file.createReadStream()) chunks.push(chunk);
      return JSON.parse(Buffer.concat(chunks).toString('utf8'));
    }
    async function download(kind, key) {
      await page.getByLabel('Draft to recover').selectOption(kind);
      if (key) await page.getByLabel('Original deck').fill(key);
      return downloadFile('Download draft (JSON)', 'decklab-deck-draft.json');
    }
    await open('user1');
    const member = await page.evaluate(() => ({id: state.profile.id, create: state.may.create, decks: state.may.deck_spaces}));
    assert.deepEqual(member, {id: 'user1', create: [], decks: []});
    await page.evaluate(() => localStorage.setItem('decklab.draft.user1.new.scratch', JSON.stringify({
      v: 1, lists: {Deck: [{name: 'Forest', qty: 4}]}, fields: {}, base: {}, prose: {notes: 'Browser-only test note'}
    })));
    const scratch = await download('scratch');
    assert.equal(scratch.profile, 'user1');
    assert.equal(scratch.device.prose.notes, 'Browser-only test note');
    assert.equal(scratch.kept.content.prose.notes, 'Private former player draft');
    const saved = await download('target', 'casual/safari-fixture');
    assert.equal(saved.kept.content.fields.player, 'wife');
    assert.equal(saved.kept.content.prose.notes, 'Private former player draft');
    assert.equal(await page.getByText('Your original accessory notes', {exact:true}).count(), 0);
    assert.equal(await page.getByRole('button', {name: /Download.*game history/i}).count(), 0);

    review.select('matt');  // The login changed before this tab noticed.
    await page.getByRole('button', {name: 'Download draft (JSON)'}).click();
    await page.getByText(/Reopen Help under the account that made the draft/).waitFor();

    // A different login on the same browser must not recover the former player's drafts.
    await open('matt');
    await page.getByRole('button', {name: 'Download draft (JSON)'}).click();
    await page.getByText(/No draft was found for this choice/).waitFor();
    const other = await download('target', 'casual/safari-fixture');
    assert.equal(other.profile, 'matt');
    assert(!JSON.stringify(other).includes('Private former player draft'));
    assert(!JSON.stringify(other).includes('Browser-only test note'));
    assert.equal(await page.getByText('Your original accessory notes', {exact:true}).count(), 0);
    assert.equal(await page.getByRole('button', {name: /Download.*game history/i}).count(), 0);

    review.select('user2');
    await page.goto('about:blank');
    await page.goto(review.pageUrl('/#/help'), {waitUntil:'domcontentloaded'});
    await openRecovery();
    assert.equal(await page.getByRole('button', {name: /Download.*game history/i}).count(), 0);
    assert.deepEqual(errors, []);
    assert.deepEqual(httpErrors, []);
    review.report.recovered = ['saved list', 'new deck', 'same-browser copy'];
    review.report.differentProfileIsolated = true;
    review.report.retired_downloads_absent = true;
  } finally {
    await context.close();
    review.save();
  }
});
