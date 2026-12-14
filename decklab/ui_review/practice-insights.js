'use strict';
// Synthetic saved goldfish facts over a disposable deck; no simulation, save or inventory writes.
const path=require('node:path');
const assert=require('node:assert/strict');
const {run}=require('./common.js');
const ID='commander/woodland-council';

function practice(){
  const turns=[1,2,3,4,5,6,7,8];
  const row={mulligans:{rate:.2,free_rate:.1,kept:[{cards:7,share:.8},{cards:6,share:.2}]},
    land_drops:{on_time:turns.map(turn=>({turn,chance:.9})),mana:turns.map(turn=>({turn,chance:.8,average:turn+.2}))},
    stuck:{games:.2,turns:[2,3,4],missed_drops:1,missed_turns:6},flood:{turns:.1,games:.2,from_turn:4,to_turn:8,game_turns:3},
    colours:{by_turn:[{colour:'G',name:'green',chances:[.6,.7,.8,.9,.95]}],screw_turns:.1,screw_wasted_turns:.05},
    mana_used:{share:.7,all_used:.6,by_turn:turns.map(turn=>({turn,share:.7,all_used:.6}))},
    first_big:{min_mv:4,in_deck:0,note:'No large spell in the synthetic timing adapter.',by_turn:null},
    commanders:[{name:'Synthetic first commander',average_turn:3.4,never:.2,by_turn:turns.map(turn=>({turn,chance:Math.min(.8,turn/10)}))},
      {name:'Synthetic partner commander',average_turn:4,never:.4,by_turn:turns.map(turn=>({turn,chance:Math.min(.6,turn/10)}))}],
    castability:[{name:'Llanowar Elves',games_seen:900,held_turns:1600,enough_mana_turns:1000,blocked_turns:250,games_waited:200,blocked_share:.25,average_wait:1.25}]};
  return {kind:'commander',games:20000,turns:8,seed:77,seed_source:'given',seconds:1,workers:1,saved:true,cached:true,cache_key:'a'.repeat(40),
    deck:{cards:100,lands:37,spell_lands:0},setups:[{id:'multiplayer',label:'Multiplayer',text:'Three or more players.'},{id:'play',label:'On the play',text:'A two-player game.'}],
    results:{multiplayer:row,play:structuredClone(row)},warnings:[],cards:{special:[{name:'Lotus Petal',qty:1,rule:'Self-sacrifice mana is available once; the source leaves the battlefield.'}],not_modelled:[]},rules:[],sources:{}};
}

run('practice-insights', async review => {
  review.report.results = [];
  review.report.scope = 'Opening hands, mana screw/flood, key land drops and commander timing from a saved synthetic mana model.';
  for (const theme of ['light', 'dark']) {
    for (const width of review.options.smoke ? [393] : [393, 820, 1440]) {
      const spec = { theme, width, height: 900, coarse: width < 1000 };
      const result = { spec, status: 'failed', page_errors: [], http_errors: [], requests: [] };
      let context;
      try {
        review.select('matt');
        context = await review.context(spec);
        const page = await context.newPage();
        review.observe(page, result.page_errors, result.http_errors);
        page.on('request', request => {
          const endpoint = new URL(request.url()).pathname;
          if (endpoint.startsWith('/api/')) result.requests.push(endpoint);
        });
        const data = await review.readFixture(context, `/api/deck?id=${ID}&omit=matchups`);
        data.practice = { status: 'done', result: practice() };
        await page.route('**/api/deck?*', route => route.fulfill({status: 200, json: data}));
        await page.goto(review.pageUrl(`/#/deck?id=${ID}&tab=analysis`, theme), {waitUntil: 'domcontentloaded'});
        const root = page.locator('#sec-practice');
        await root.locator('summary').first().click();
        await root.getByRole('heading', { name: 'Opening hands', exact: true }).waitFor();
        const rootText = await root.innerText();
        assert(rootText.includes('Keepable 7-card hands'));
        assert(rootText.includes('Kept fewer than 7'));
        assert(rootText.includes('Mana screw and flood'));
        assert(rootText.includes('Land drops on time'));
        assert(rootText.includes('Synthetic partner commander'));
        assert.equal(await root.locator('table').count(), 0);
        await root.getByRole('button', { name: 'On the play, 1v1, you go first' }).click();
        assert.equal(await root.getByRole('combobox').count(), 0);
        assert.equal(await root.getByRole('button', { name: 'Run land trials' }).count(), 0);
        await root.getByRole('heading', { name: 'Land drops on time' }).scrollIntoViewIfNeeded();
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth), false);
        result.png = `land-drops-${width}-${theme}.png`;
        await page.screenshot({path: path.join(review.out, result.png), animations: 'disabled'});
        assert(!result.requests.some(url => url.startsWith('/api/goldfish')));
        assert.equal(result.page_errors.length, 0);
        assert(!result.http_errors.some(error => error.category === 'unexpected_http_error'));
        result.status = 'captured';
      } catch (error) {
        result.error = review.safeText(error.message);
      } finally {
        if (context) await context.close();
        review.report.results.push(result);
        review.save();
      }
      review.checkCancelled();
    }
  }
  assert.equal(review.report.results.filter(result => result.status !== 'captured').length, 0, 'Opening and mana capture failed');
});
