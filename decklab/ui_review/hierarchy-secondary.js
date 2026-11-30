'use strict';
// Render production components with identical invented records at both densities.
// Route suites cover navigation and writes. These comparisons isolate the answers inside the rows.
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');

function mountFixtures(spec) {
  const main = clear(document.querySelector('#main'));
  // Component screenshots can span scroll positions; hide the fixed bars that would overlay a middle row.
  for (const bar of document.querySelectorAll('#topbar, #tabbar')) bar.style.visibility = 'hidden';
  if (spec.enlarged) document.documentElement.style.fontSize = '200%';
  const block = (name, title, content) => {
    main.append(el('section', {'data-review':name}, el('h2', {text:title}), content));
  };
  const titles = ['Woodland Council and the Patient Forest', 'Lantern Spirits', 'Midnight Explorers', 'River Assembly'];
  const decks = titles.map((title, i) => ({
    title, id:'commander/synthetic-' + i, kind:'commander', status:'built', player:'either', versions:['target'],
    card_count:100, missing:{target:0}, on_the_way:{target:0}, assembled:{
      changed:true, intended_version:'target', version:'target', main_count:98, remaining_count:2,
      sideboard_count:0, sideboard_intended:0,
    },
  }));
  state.libraryGauntlet = {profile:state.profile?.id ?? null, formats:{commander:{state:'ok'}}, decks:{
    [decks[0].id]:{format:'commander', state:'partial', overall:{rate:.64, low:.61, high:.67}, played:3, of:20, games:120},
    [decks[1].id]:{format:'commander', state:'stale_list', before:{rate:.52, low:.49, high:.55}},
  }};
  const lab = spec.width >= 1000;
  for (const sort of ['ready','popular']) {
    const context = {sort, lab, selected:decks[0].id, select:() => {}};
    block('library-' + sort, sort === 'ready' ? 'Ready first' : 'Strongest vs popular decks',
      el('ul', {class:lab ? 'deck-rows' : 'deck-grid'}, decks.slice(0,2).map(deck => el('li', {},
        lab ? deckRow(deck,context) : deckCard(deck,null,false,false,context)))));
  }
  block('rankings', 'Rankings', el('div', {class:'mu-rankings'}, el('ul', {class:'mu-ranking-list'},
    muRankingRow({...decks[0], games:120, version:'target', unsettled:true,
      rating:{value:.61, low:.54, high:.68, rank:3, of:8, rank_low:2, rank_high:6}}),
    muRankingRow({...decks[1], version:'target', in_field:false, exclusion:'Excluded from the current field.'}))));
  const entries = [{item:{games:120, updated:'2026-10-30'}, muted:false, side:{
    them:{...decks[1], version:'target'}, me:{current:true}, href:'#/matchup?id=synthetic',
    rate:{value:.61, low:.54, high:.68},
  }}];
  block('opponents','Deck vs deck',el('div', {},matchupOpponentLinks(entries),matchupOpponentTable(entries)));
  block('real-pods','Real games',podResultsPart({status:'ready', minimum_games:8, decided:12, wins:4, draws:1,
    fair_share:.29, range:{low:.13,high:.61}, excluded:2, outside_winners:[]}));
  block('sim-pods','Simulated games',fpResultPart({result:{sides:decks, planned:16, completed:12, state:'stopped',
    summary:{counted:10, draws:1, clock_stops:2, failed_batches:0,
      by_deck:Object.fromEntries(decks.map((deck,i) => [deck.id,{wins:[4,3,2,0][i],rate:[.4,.3,.2,0][i],
        range:i === 1 ? null : [0,.65]}]))}}}));
  const owner = {holder:decks[1].id, title:decks[1].title};
  for (const field of ['sleeves','deck_box']) {
    const grid = el('div');
    const items = field === 'sleeves'
      ? [{id:'synthetic-sleeves', label:'Forest green sleeves', quantity:90}]
      : [{id:'synthetic-box', label:'Small box', capacity:85, quantity:1},
        {id:'synthetic-unknown', label:'Spare box', capacity:null, quantity:1}];
    drawKitPicker({grid, field, holder:decks[0].id, what:ACC_KINDS[field].title, words:ACC_KINDS[field], current:'',
      need:100, data:{items:items.map((item,i) => ({...item, kind:field, used_by:i ? [] : [owner]})),
        holders_options:[{id:decks[1].id,editable:true}]}});
    block('kit-' + field, ACC_KINDS[field].title, grid);
  }
  const host = el('div',{class:'settings-fields', id:'settings-maintenance-content'});
  const jobs = MAINTENANCE_JOBS.map(([kind], i) => {
    const day = [28,24,27,24][i];
    const success = {outcome:'success',started_at:'2026-10-' + day + 'T09:00:00Z',
      finished_at:'2026-10-' + day + 'T09:01:00Z'};
    const latest = i === 2 ? {outcome:'failure',started_at:'2026-10-28T09:00:00Z',finished_at:'2026-10-28T09:01:00Z'} : success;
    return {kind, latest, last_success:success, recent:[latest], health:['success','stale','failure','success'][i],
      freshness:i === 1 ? 'stale' : 'current', interval:{value:kind === 'restore_check' ? 28 : 36,
        unit:kind === 'restore_check' ? 'days' : 'hours'}};
  });
  renderSettingsMaintenance(host,{jobs, checked_at:'2026-10-28T09:30:00Z'});
  block('maintenance','Database maintenance',el('div', {class:'panel settings-part', id:'settings-maintenance'}, host));
}

async function verifyHierarchy(page) {
  const text = async name => page.locator('[data-review="' + name + '"]').innerText();
  assert.match(await text('library-ready'), /Recorded box differs from the planned list/i);
  const strength = await text('library-popular');
  assert.match(strength, /partly tested/i);
  assert.match(strength, /earlier list/i);
  const rankings = await text('rankings');
  const rank = rankings.search(/rank 3 of 8/i), rating = rankings.search(/rating/i);
  assert(rank >= 0 && rank < rating);
  assert.match(rankings, /likely rank 2–6/i);
  assert.match(rankings, /Unsettled/);
  assert.match(await text('opponents'), /95% range/i);
  const real = await text('real-pods');
  assert.match(real, /won 4 of 12 decided pods\s+1 draw counted separately/i);
  assert.match(real, /for these table sizes\s+29.0%/i);
  assert.match(real, /2 ambiguous or incomplete pods left out/);
  assert.equal(await page.locator('.fp-share').count(), 4);
  const simulated = await text('sim-pods');
  assert.equal(simulated.match(/95%/g)?.length, 1);
  assert.equal(simulated.match(/25%/g)?.length, 1);
  assert.match(simulated, /Range unavailable/);
  assert.match(simulated, /River Assembly\s+0%/);
  const sleeves = await text('kit-sleeves');
  assert(sleeves.indexOf('10 sleeves short') >= 0 && sleeves.indexOf('10 sleeves short') < sleeves.indexOf('90 owned'));
  const boxes = await text('kit-deck_box');
  assert.match(boxes, /Box too small\s+Holds 85 cards/);
  assert.match(boxes, /Requires moving a box/);
  assert.match(boxes, /Capacity unknown/);
  const job = page.locator('[data-maintenance-job]').first();
  assert.equal(await job.getAttribute('data-maintenance-job'), 'check');
  assert.match(await job.locator('h4').innerText(), /Failed/);
}

run('hierarchy-secondary',async review => {
  review.report.scope = 'Native component renderers mounted on the synthetic help route. Inventory, saved results, kit and maintenance records are invented.';
  review.report.results = [];
  for (const theme of ['light','dark']) {
    for (const width of (review.options.smoke ? [393,1440] : [320,393,820,1440])) {
      const spec = {theme,width,height:width === 393 ? 852 : 900, coarse:width < 1000, enlarged:width === 320};
      const result = {spec, page_errors:[], http_errors:[], surfaces:{}};
      const context = await review.context(spec);
      try {
        review.select('matt');
        const page = await context.newPage();
        page.setDefaultTimeout(8000);
        review.observe(page,result.page_errors,result.http_errors);
        await page.goto(review.pageUrl('/#/help',theme));
        await page.getByText('Physical placeholder',{exact:true}).waitFor();
        await page.evaluate(mountFixtures,spec);
        await page.evaluate(() => document.fonts.ready);
        for (const target of await page.locator('[data-review]').all()) {
          const name = await target.getAttribute('data-review');
          const png = name + '-' + width + '-' + theme + '.png';
          const metrics = await target.evaluate(node => ({
            text:node.innerText, width:node.clientWidth, contentWidth:node.scrollWidth,
            pastEdge:[...node.querySelectorAll('*')].filter(item =>
              item.getBoundingClientRect().right > node.getBoundingClientRect().right + 1)
              .map(item => ({class:item.className, text:item.innerText?.slice(0,50)})).slice(0,8),
            focusOrder:[...node.querySelectorAll('a,button,summary')].filter(item => item.getClientRects().length)
              .map(item => item.getAttribute('aria-label') || item.innerText),
          }));
          result.surfaces[name] = {...metrics, accessibility:await target.ariaSnapshot()};
          if (width === 393 || width === 1440) {
            await target.screenshot({path:path.join(review.out,png),animations:'disabled',scale:'css'});
            result.surfaces[name].screenshot = png;
          }
        }
        await verifyHierarchy(page);
        const recent = page.locator('[data-maintenance-job]').first().locator('summary');
        await recent.focus();
        await page.keyboard.press('Enter');
        assert(await recent.evaluate(node => node.parentElement.open));
        await page.keyboard.press('Enter');
        assert.equal(await recent.evaluate(node => node.parentElement.open), false);
        assert.equal(result.page_errors.length,0);
        assert(!result.http_errors.some(error => error.category === 'unexpected_http_error'));
        const overflowing = Object.keys(result.surfaces).filter(name => result.surfaces[name].pastEdge.length);
        assert.deepEqual(overflowing, [], 'Sections with content outside their edges at ' + width);
      } catch (error) {
        result.error = review.safeText(error.message);
      } finally {
        await context.close();
        review.report.results.push(result);
        review.save();
      }
    }
  }
  assert(!review.report.results.some(result => result.error),'Secondary hierarchy check failed');
});
