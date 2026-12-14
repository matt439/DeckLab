'use strict';
// Exercise local editor drafts and dry checks through ordinary browser controls.
const path = require('node:path');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');
const { run } = require('./common.js');

async function state(page) {
  return page.evaluate(() => {
    const box = node => node ? { text: node.textContent.trim(), disabled: !!node.disabled,
      connected: node.isConnected, hidden: !!node.hidden, rect: (() => {
        const rect = node.getBoundingClientRect();
        return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
      })() } : null;
    const model = typeof editor === 'undefined' ? null : editor;
    return {
      href: location.href, theme: document.documentElement.dataset.theme,
      viewport: { width: innerWidth, height: innerHeight, dpr: devicePixelRatio,
        coarse: matchMedia('(pointer: coarse)').matches },
      quick: document.body.classList.contains('is-quick-edit'),
      dialogs: [...document.querySelectorAll('dialog[open]')].map(dialog => ({
        heading: dialog.querySelector('h2')?.textContent.trim() || '', text: dialog.textContent.trim(),
      })),
      bar_count: document.querySelector('.bar-count')?.textContent.trim() || '',
      undo: box(document.querySelector('.bar-undo')),
      discard: box(document.querySelector('.bar-discard')),
      save: box(document.querySelector('.bar-save')),
      row_undo: [...document.querySelectorAll('.undo-btn')].map(node => ({ label: node.getAttribute('aria-label'), ...box(node) })),
      quantities: [...document.querySelectorAll('.qty-input[aria-label]')]
        .map(node => ({ label: node.getAttribute('aria-label'), value: node.value })),
      headings: [...document.querySelectorAll('#main h2')].map(node => node.textContent.trim()),
      focused: document.activeElement ? { tag: document.activeElement.tagName,
        label: document.activeElement.getAttribute('aria-label'), text: document.activeElement.textContent?.trim().slice(0, 120) } : null,
      model_read_only: model ? { saving: model.saving, asking: model.asking, leaving: model.leaving,
        dirty: model.dirty, history_length: model.history?.length, saved_sha: model.sha256 } : null,
    };
  });
}

async function checksSettled(page) {
  await page.waitForFunction(() => typeof editor !== 'undefined' && editor && !editor.checking && !editor.saving,
    null, { timeout: 15000 });
}

function savedFields(value) {
  return { sha256: value.sha256, lists: value.lists, may_save: value.may_save };
}

function digest(value) {
  return crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex');
}

async function quickRowLayout(review, route, source) {
  const context = await review.context({width:393, height:852, coarse:true, theme:'dark'});
  try {
    const page = await context.newPage(), view = structuredClone(source);
    const line = view.lists.target.Deck.find(item => item.card);
    const name = 'Synthetic double-faced card with a long front name // A longer back face';
    Object.assign(line, {name, set:'tst', number:'PROMO-123456789', finish:'etched'});
    line.card = {...line.card, name};
    await page.route('**/api/deck/edit?*', request => request.fulfill({json:view}));
    await page.goto(review.pageUrl(route,'dark'));
    const row = page.locator('.edit-list > .edit-row').filter({has:page.getByRole('button',{name:`See ${name}`,exact:true})});
    const input = row.locator('.qty-input');
    await row.scrollIntoViewIfNeeded();
    assert((await row.locator('.edit-print-words').innerText()).includes('TST PROMO-123456789 · etched'));
    const snapshots = [];
    for (const width of [393,320]) {
      if (width === 320) {
        // Stress the space left for an active numeric field. Physical software keyboards need a device.
        await input.click();
        await page.setViewportSize({width, height:480});
        await page.evaluate(() => { document.documentElement.style.fontSize='200%'; });
        assert(await input.evaluate(node => node===document.activeElement));
      }
      const snapshot = await row.evaluate(node => {
        const rect = selector => node.querySelector(selector).getBoundingClientRect();
        const fits = selector => {
          const item=node.querySelector(selector);
          return item.scrollWidth <= item.clientWidth+1 && item.scrollHeight <= item.clientHeight+1;
        };
        return {width:innerWidth, rowHeight:node.getBoundingClientRect().height,
          thumbnailWidth:rect('.edit-thumb').width, nameFits:fits('.nm-text'), printingFits:fits('.edit-print-words'),
          pageFits:document.documentElement.scrollWidth===document.documentElement.clientWidth,
          targets:['.step-minus','.qty-input','.step-plus','.edit-more'].map(key=>[rect(key).width,rect(key).height])};
      });
      assert(snapshot.thumbnailWidth>0 && snapshot.nameFits && snapshot.printingFits && snapshot.pageFits);
      assert(snapshot.targets.every(([w,h])=>w>=44 && h>=44));
      snapshots.push(snapshot);
    }
    await row.locator('.edit-more').click();
    await page.getByRole('menuitem',{name:'Change printing…',exact:true}).waitFor();
    return snapshots;
  } finally {
    await context.close();
  }
}

function comparePlacement(button) {
  return button.evaluate(node => {
    const bounds = node.getBoundingClientRect();
    const text = document.createRange();
    text.selectNodeContents(node);
    const line = text.getBoundingClientRect();
    const centre = document.elementFromPoint(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
    return {
      rootFont: parseFloat(getComputedStyle(document.documentElement).fontSize),
      rect: {x:bounds.x, y:bounds.y, width:bounds.width, height:bounds.height},
      onScreen: bounds.left >= 0 && bounds.right <= innerWidth && bounds.top >= 0 && bounds.bottom <= innerHeight,
      labelFits: text.getClientRects().length === 1 && line.left >= bounds.left && line.right <= bounds.right,
      hit: node.contains(centre), pageFits: document.documentElement.scrollWidth <= innerWidth,
    };
  });
}

async function compareWhileChecking(review, report, route, editPath, saved, scale) {
  const context = await review.context({width:393, height:852, coarse:true, theme:'light'});
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    review.observe(page, report.page_errors, report.http_errors);
    await page.addInitScript(percent => {
      const apply = () => document.documentElement.style.setProperty('font-size', `${percent}%`, 'important');
      if (document.documentElement) apply();
      else document.addEventListener('DOMContentLoaded', apply, {once:true});
    }, scale);
    await page.goto(review.pageUrl(route));
    await checksSettled(page);
    await page.evaluate(() => document.fonts.ready);
    let release;
    const hold = new Promise(resolve => { release = resolve; });
    await page.route('**/api/deck/check', async intercepted => {
      if (!intercepted.request().postDataJSON().compare_lists) await hold;
      return intercepted.fallback();
    });
    const compare = page.getByRole('button', {name:'Compare lists', exact:true});
    const sheet = page.getByRole('dialog', {name:'Compare lists', exact:true});
    const forest = sheet.getByRole('row').filter({has:page.getByRole('rowheader', {name:'Forest', exact:true})});
    const quantity = saved.lists.target.Deck.find(row => row.name === 'Forest').qty;
    async function openComparison() {
      await compare.press('Enter');
      await forest.waitFor();
      assert.deepEqual(await forest.locator('td.num > span:first-child').allTextContents(), [String(quantity), String(quantity - 1)]);
      await sheet.getByRole('button', {name:'Keep editing', exact:true}).press('Enter');
      await sheet.waitFor({state:'hidden'});
      assert(await compare.evaluate(node => document.activeElement === node));
    }
    let pending, original;
    try {
      assert.equal(await compare.count(), 0, 'A clean list should not offer a comparison');
      await Promise.all([
        page.waitForRequest(request => new URL(request.url()).pathname === '/api/deck/check'),
        page.getByRole('button', {name:'One fewer Forest', exact:true}).click(),
      ]);
      assert(await page.evaluate(() => editor.checking));
      original = await compare.elementHandle();
      pending = await comparePlacement(compare);
      assert(pending.onScreen && pending.labelFits && pending.hit && pending.pageFits);
      assert(pending.rect.height >= 44 && pending.rect.width >= 44);
      assert.equal(pending.rootFont, 16 * scale / 100);
      await openComparison();
      assert(await page.evaluate(() => editor.checking));
    } finally {
      release();
    }
    await checksSettled(page);
    assert(await compare.evaluate((node, initial) => node === initial && node === document.activeElement, original));
    const settled = await comparePlacement(compare);
    for (const coord of ['x', 'y', 'width', 'height']) assert(Math.abs(pending.rect[coord] - settled.rect[coord]) <= 1);
    assert(settled.onScreen && settled.labelFits && settled.hit && settled.pageFits);
    await openComparison();
    let enlargedNarrow = null;
    if (scale === 125) {
      await page.setViewportSize({width:320, height:480});
      await page.evaluate(() => document.documentElement.style.setProperty('font-size', '200%', 'important'));
      await compare.scrollIntoViewIfNeeded();
      enlargedNarrow = await comparePlacement(compare);
      assert(enlargedNarrow.rootFont === 32 && enlargedNarrow.onScreen && enlargedNarrow.labelFits
        && enlargedNarrow.hit && enlargedNarrow.pageFits && enlargedNarrow.rect.height >= 44);
      await openComparison();
    }
    assert.deepEqual(savedFields(await review.readFixture(context, editPath)), savedFields(saved));
    return {scale, pending, settled, retained_focus:true, compared_saved_quantities:[quantity, quantity - 1],
      enlarged_narrow:enlargedNarrow, saved_deck_unchanged:true};
  } finally {
    await context.close();
  }
}

run('editor', async review => {
  const report = review.report;
  report.viewport = { width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true };
  report.scope = [
    'Empty-list Save review is blocked; Keep editing returns to the existing local draft.',
    'Footer disabled-state reproduction is an observation, never a requirement that the known bug remain.',
    'Visible row Undo restores the local list; saved deck and kept server draft must remain unchanged.',
    'Seeded server draft is resumed into this isolated browser; no draft publication or final Save is permitted.',
    'Page model inspection is read-only; interactions use browser clicks without DOM value setters.',
  ];
  report.page_errors = [];
  report.http_errors = [];
  report.cases = {};
  report.screenshots = [];
  review.select();
  const context = await review.context({ width: 390, height: 844, coarse: true, theme: 'light' });
  const page = await context.newPage();
  review.observe(page, report.page_errors, report.http_errors);
  page.on('dialog', async dialog => {
    report.browser_dialogs ||= [];
    report.browser_dialogs.push({ type: dialog.type(), message: review.safeText(dialog.message()) });
    await dialog.dismiss();
  });
  const editorRoute = review.config.ready.routes.editor;
  const query = new URLSearchParams(editorRoute.split('?')[1] || '');
  const deckId = query.get('id');
  assert(deckId && deckId.startsWith('casual/'), 'Missing synthetic saved editor deck');
  const editPath = '/api/deck/edit?id=' + encodeURIComponent(deckId);
  const draftPath = '/api/deck/draft?id=' + encodeURIComponent(deckId) + '&version=target';
  const screenshot = async name => {
    review.checkCancelled();
    await page.screenshot({ path: path.join(review.out, name), fullPage: false, animations: 'disabled', timeout: 30000 });
    report.screenshots.push(name);
  };
  try {
    const saved = await review.readFixture(context, editPath);
    const savedBefore = savedFields(saved);
    report.cases.quick_row_layout = await quickRowLayout(review, editorRoute, saved);
    report.cases.compare_lists = [];
    for (const scale of [100, 125]) {
      report.cases.compare_lists.push(await compareWhileChecking(review, report, editorRoute, editPath, saved, scale));
    }
    assert.equal(savedBefore.may_save, true, 'Synthetic saved deck must be editable');
    assert(!Object.hasOwn(saved.fields, 'player') && !saved.editable_fields.includes('player'));
    report.saved_before = { sha256: savedBefore.sha256, lists_digest: digest(savedBefore.lists), may_save: savedBefore.may_save };
    await page.goto(review.pageUrl(editorRoute), { waitUntil: 'networkidle', timeout: 30000 });
    await page.locator('.edit-page').waitFor({ timeout: 15000 });
    await page.evaluate(() => document.fonts.ready);
    report.actual_viewport = await page.evaluate(() => ({ width: innerWidth, height: innerHeight, dpr: devicePixelRatio }));
    assert.deepEqual(report.actual_viewport, { width: 390, height: 844, dpr: 2 }, 'Unexpected editor viewport');
    await page.getByRole('button', { name: 'More for Forest', exact: true }).waitFor({ timeout: 15000 });
    await checksSettled(page);
    assert.equal(await page.locator('#f-player').count(), 0);
    await page.getByRole('button', { name: 'Add cards', exact: true }).click();
    const searchField = page.getByRole('searchbox', { name: 'Card name', exact: true });
    const collection = page.getByRole('checkbox', { name: 'My collection', exact: true });
    const wishes = page.getByRole('checkbox', { name: 'My wishlist', exact: true });
    assert(await searchField.isVisible() && await collection.isVisible());
    assert.equal(await wishes.isVisible(), false);
    const otherSources = page.getByText('Other card sources', { exact: true });
    await otherSources.press('Enter');
    assert(await wishes.isVisible());
    await otherSources.press('Enter');
    assert.equal(await wishes.isVisible(), false);
    assert(await searchField.isVisible());
    await page.locator('dialog.sheet-search[open]').getByRole('button', { name: 'Done', exact: true }).click();
    await searchField.waitFor({ state: 'hidden' });
    report.cases.add_source_priority = { search_and_collection_direct: true, wishlist_on_request: true };
    report.cases.empty_blocker = { before: await state(page), actions: [] };
    for (const name of ['Llanowar Elves', 'Elvish Mystic', 'Forest']) {
      review.checkCancelled();
      await page.getByRole('button', { name: `More for ${name}`, exact: true }).click();
      await page.getByRole('menuitem', { name: 'Remove', exact: true }).click();
      report.cases.empty_blocker.actions.push(`More for ${name} -> Remove`);
    }
    await checksSettled(page);
    report.cases.empty_blocker.removed = await state(page);
    assert.match(report.cases.empty_blocker.removed.bar_count, /0/);
    assert.equal(report.cases.empty_blocker.removed.row_undo.length, 3, 'Each removed fixture row needs local Undo');
    await page.locator('.bar-save').click();
    const modal = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: 'Empty the deck anyway' }) });
    await modal.waitFor({ state: 'visible', timeout: 15000 });
    // The modal belongs to the active pre-save operation; saving becomes false only after Keep editing.
    await page.waitForFunction(() => typeof editor !== 'undefined' && editor && !editor.checking, null, { timeout: 15000 });
    report.cases.empty_blocker.review = await state(page);
    assert.equal(await modal.getByRole('button', { name: 'Save', exact: true }).isDisabled(), true,
      'Final Save must be blocked for an empty planned list');
    await screenshot('01-empty-list-review-390-light.png');
    await modal.getByRole('button', { name: 'Keep editing', exact: true }).click();
    await page.waitForFunction(() => !document.querySelector('dialog[open]'), null, { timeout: 15000 });
    await checksSettled(page);
    const after = await state(page);
    report.cases.empty_blocker.after_keep_editing = after;
    await screenshot('02-after-keep-editing-footer-390-light.png');
    report.cases.empty_blocker.footer_stale_disabled_reproduced = after.undo?.disabled === true
      && after.discard?.disabled === true && after.model_read_only?.saving === false
      && after.model_read_only?.history_length > 0;
    let restoredRows = 0;
    while (await page.locator('.undo-btn').count()) {
      assert(restoredRows++ < 3, 'Unexpected repeated row Undo controls');
      await page.locator('.undo-btn').first().click();
    }
    await checksSettled(page);
    report.cases.empty_blocker.after_row_undo = await state(page);
    const savedAfter = savedFields(await review.readFixture(context, editPath));
    assert.deepEqual(savedAfter, savedBefore, 'Saved deck changed during dry-run review');
    report.saved_after = { sha256: savedAfter.sha256, lists_digest: digest(savedAfter.lists), may_save: savedAfter.may_save };
    const keptBefore = await review.readFixture(context, draftPath);
    assert(keptBefore.draft, 'Disposable fixture must provide a seeded kept draft');
    report.kept_before = { present: true, digest: digest(keptBefore) };
    const resume = page.getByRole('button', { name: 'Resume draft', exact: true });
    assert.equal(await resume.isVisible(), false, 'An unselected kept draft must leave the editing path clear');
    await page.getByText('A draft kept for later', { exact: true }).click();
    assert.equal(await resume.count(), 1, 'Seeded kept draft Resume draft control is missing');
    await resume.click();
    await page.waitForFunction(() => [...document.querySelectorAll('h2')].some(node =>
      ['Use the draft kept for later?', 'You picked up the draft kept for later'].includes(node.textContent.trim())),
    null, { timeout: 10000 });
    let confirmation = null;
    const useKept = page.getByRole('button', { name: 'Use the kept draft', exact: true });
    if (await useKept.isVisible()) {
      confirmation = await state(page);
      await useKept.click(); // Explicit local replacement, never a server write.
    }
    await page.getByRole('heading', { name: 'You picked up the draft kept for later', exact: true }).waitFor();
    await checksSettled(page);
    report.cases.kept_resume = { status: 'observed_same_browser_resume_only', confirmation, after: await state(page) };
    await screenshot('03-kept-draft-resumed-390-light.png');
    const keptAfter = await review.readFixture(context, draftPath);
    assert.deepEqual(keptAfter, keptBefore, 'Server kept draft changed while resuming');
    report.kept_after = { present: true, digest: digest(keptAfter) };
    assert.deepEqual(savedFields(await review.readFixture(context, editPath)), savedBefore, 'Saved deck changed after resume');
    report.saved_deck_unchanged = true;
    report.server_kept_draft_unchanged = true;

    const commanderPage = await context.newPage();
    review.observe(commanderPage, report.page_errors, report.http_errors);
    await commanderPage.goto(review.pageUrl('#/new?kind=commander'));
    await commanderPage.getByRole('button', { name: 'Add a commander', exact: true }).waitFor();
    assert.equal(await commanderPage.getByLabel(/Played by|Whose deck/i).count(), 0);
    await commanderPage.getByRole('button', { name: 'Add a commander', exact: true }).click();
    const search = commanderPage.getByRole('searchbox', { name: 'Card name', exact: true });
    await search.fill('Forest');
    await commanderPage.getByRole('button', { name: 'Add Forest', exact: true }).click();
    await commanderPage.getByText("Forest can't lead a Commander deck.", { exact: true }).waitFor();
    const addTo = commanderPage.getByRole('group', { name: 'Add cards to', exact: true });
    assert.equal(await addTo.getByRole('button', {name: 'Commander', exact: true}).getAttribute('aria-pressed'), 'true');
    await search.fill('Marwyn');
    await commanderPage.getByRole('button', { name: 'Add Marwyn, the Nurturer', exact: true }).click();
    await commanderPage.waitForFunction(() => editor.lists.Commander?.[0]?.name === 'Marwyn, the Nurturer'
      && editor.lists.Commander.length === 1 && editor.addSection === 'Deck');
    report.cases.guided_commander = { rejected: 'Forest', accepted: 'Marwyn, the Nurturer', next: 'The 99' };

    const starterContext = await review.context({ width: 393, height: 852, coarse: true, theme: 'light' });
    const starter = await starterContext.newPage();
    review.observe(starter, report.page_errors, report.http_errors);
    const name = 'Marwyn, the Nurturer';
    const face = {name, free:1, incoming:0, card:null};
    await starter.route('**/api/commanders/candidates?*', route => {
      const found = new URL(route.request().url()).searchParams.get('q') === 'Marwyn';
      return route.fulfill({json:{space:'home', total: found ? 1 : 0, candidates: found ? [{
        name, names:[name], faces:[face], kind:'single', cards:1, lands:0, categories:[], covered:1, of:40,
      }] : []}});
    });
    await starter.route('**/api/commanders/candidate?*', route => route.fulfill({json:{space:'home', name, names:[name], categories:[
      {label:'Ramp', cards:[{name:'Llanowar Elves', free:1}], count:1, target:12, in_coverage:true, short:true},
    ]}}));
    await starter.goto(review.pageUrl('#/new?kind=commander'));
    await starter.locator('#f-title').fill('Elf project');
    await starter.getByRole('button', {name:'Build from my cards', exact:true}).click();
    await starter.getByRole('button', {name:'Find commanders', exact:true}).click();
    await starter.getByRole('searchbox', {name:'Find a commander by name'}).fill('Marwyn');
    await starter.locator('.pcov-pick').filter({hasText:name}).click();
    await starter.getByText('Available cards by role', {exact:true}).click();
    await starter.locator('.ccand-cards .ccand-group').first().waitFor();
    assert.match(await starter.locator('.ccand-cards').innerText(), /Llanowar Elves/);
    assert.equal(await starter.getByRole('button', {name:'Build from cards free tonight'}).count(), 0);
    await starter.getByRole('button', {name:'Use as commander', exact:true}).click();
    await starter.waitForFunction(() => editor.lists.Commander?.[0]?.name === 'Marwyn, the Nurturer'
      && !editor.lists.Deck?.length && !document.querySelector('dialog[open]'));
    assert.equal(await starter.locator('#f-title').inputValue(), 'Elf project');
    await starter.locator('.bar-undo').click();
    await starter.getByRole('button', {name:'Build from my cards', exact:true}).waitFor();
    report.cases.collection_starter = { searched:'Marwyn', owned_role_candidate:'Llanowar Elves', restored_empty_editor:true };
    await starterContext.close();

    review.select('user2');
    const pairContext = await review.context({width:820, height:960});
    const pairPage = await pairContext.newPage();
    review.observe(pairPage, report.page_errors, report.http_errors);
    const partners = ["Kraum, Ludevic's Opus", 'Tymna the Weaver'];
    await pairPage.route('**/api/cards/search?*', route => {
      const query = new URL(route.request().url()).searchParams.get('q');
      return route.fulfill({json:{cards:partners.filter(n => n === query).map(n => ({
        name:n, type_line:'Legendary Creature', oracle_text:'Partner', color_identity:[],
      }))}});
    });
    const bookmark = new URLSearchParams({kind:'commander', commander:partners[0], partner:partners[1], space:'user2'});
    await pairPage.goto(review.pageUrl('#/new?' + bookmark));
    await pairPage.getByRole('button', {name:'Remove ' + partners[1], exact:true}).waitFor();
    assert.deepEqual(await pairPage.evaluate(() => editor.lists.Commander.map(card => card.name)), partners);
    assert.equal(await pairPage.locator('#f-title').inputValue(), 'Kraum and Tymna the Weaver');
    await pairPage.locator('.bar-undo').click();
    await pairPage.getByRole('button', {name:'Build from my cards', exact:true}).waitFor();
    report.cases.personal_commander_bookmark = {partners, single_undo:true};
    await pairContext.close();

    assert.equal(report.screenshots.length, 3, 'Editor review screenshots are incomplete');
    assert.equal(report.page_errors.length, 0, 'Uncaught page error during editor review');
    assert(!report.http_errors.some(row => row.category === 'unexpected_http_error'), 'Unexpected editor fixture HTTP failure');
  } catch (error) {
    if (!page.isClosed()) {
      try { report.failure_state = await state(page); await screenshot('failure.png'); } catch (_) {}
    }
    throw error;
  }
});
