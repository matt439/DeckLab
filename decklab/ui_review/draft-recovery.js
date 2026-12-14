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
    const olderNotes = page.getByText('Your original accessory notes', {exact:true});
    assert.equal(await olderNotes.evaluate(node => node.parentElement.open), false);
    await olderNotes.click();
    const oldNotes = await downloadFile('Download accessory notes (JSON)', 'decklab-accessory-notes.json');
    assert.deepEqual(oldNotes.notes, [{id:'fixture-box', name:'Box', notes:"Former owner's accessory note"}]);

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
    await olderNotes.click();
    const collectorNotes = await downloadFile('Download accessory notes (JSON)', 'decklab-accessory-notes.json');
    assert.deepEqual(collectorNotes.notes, [{id:'fixture-sleeves', name:'Sleeves', notes:"Collector's original note"}]);

    const title = 'Download game history (JSON)';
    const gameFile = 'decklab-game-history.json';
    const button = page.getByRole('button', {name:title, exact:true});
    let reads = 0, gameDownloads = 0;
    page.on('download', file => { if (file.suggestedFilename() === gameFile) gameDownloads++; });
    await page.route('**/api/play/download', route => {
      const request = route.request();
      assert.equal(new URL(request.url()).origin, review.origin);
      assert.equal(request.method(), 'GET');
      reads++;
      if (reads === 1) return route.fulfill({status:200, json:{version:1}});
      return route.fallback();
    });
    await button.focus();
    await page.keyboard.press('Enter');
    await page.getByText(/Game history couldn't be downloaded/).waitFor();
    assert.equal(gameDownloads, 0);
    assert(await button.evaluate(node => document.activeElement === node));

    const shared = '0'.repeat(31) + '1', privateGame = '2'.repeat(32);
    const household = await downloadFile(title, gameFile);
    assert.deepEqual(household.games.map(game => game.id), [privateGame, shared]);
    assert.equal(household.games[0].notes, 'Fixture notes for the household only.');
    assert.equal(household.games[0].sides[0].title, 'Earlier woodland list');
    assert.equal(household.games[0].sides[0].sections.Deck[0].qty, 58);
    assert.equal(household.games[1].sides[1].hidden, true);
    assert.equal(household.games[1].sides[1].sections, undefined);

    review.select('user2');
    await page.goto('about:blank');
    await page.goto(review.pageUrl('/#/help'), {waitUntil:'domcontentloaded'});
    await openRecovery();
    await button.waitFor();
    assert.equal(reads, 2, 'Opening Help must not read game history');
    const participant = await downloadFile(title, gameFile);
    assert.deepEqual(participant.games.map(game => game.id), [shared]);
    assert.equal(participant.games[0].notes, '');
    assert.equal(participant.games[0].sides[1].title, 'Fixture member deck');
    assert.deepEqual(participant.games[0].sides[1].sections.Deck[0], {name:'Island', qty:60, finish:'nonfoil'});
    assert.equal(reads, 3);
    assert.equal(gameDownloads, 2);
    review.report.game_history = {recovered_after_invalid_reply:true, household_games:2, participant_games:1,
      hidden_opponent_redacted:true, recorded_lists_preserved:true};
    assert.deepEqual(errors, []);
    assert.deepEqual(httpErrors, []);
    review.report.recovered = ['saved list', 'new deck', 'same-browser copy'];
    review.report.differentProfileIsolated = true;
  } finally {
    await context.close();
    review.save();
  }
});
