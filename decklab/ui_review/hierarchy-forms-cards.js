'use strict';
// Four user decisions with synthetic records, using ordinary local draft and read-only controls.
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');

const commanderId = 'commander/woodland-council';
const longCard = 'Lantern Keeper of the Long-Forgotten Woodland Council';

async function wordLines(locator, word) {
  return locator.evaluate((node, target) => {
    const text = node.firstChild;
    const start = text.textContent.indexOf(target);
    const range = document.createRange();
    range.setStart(text,start);
    range.setEnd(text,start+target.length);
    return range.getClientRects().length;
  },word);
}

async function capture(review, locator, result, name) {
  await locator.waitFor({state:'visible'});
  await locator.evaluate(node => { node.scrollIntoView({block:'start', behavior:'instant'}); scrollBy(0,-76); });
  const facts = await locator.evaluate(node => {
    const box = node.getBoundingClientRect();
    const rect = item => item?.getBoundingClientRect();
    const candidates = [...document.querySelectorAll('.col-find-row, .col-tiles > .card-tile')];
    const top = rect(document.querySelector('.topbar'))?.bottom ?? 0;
    const tabbar = rect(document.querySelector('.tabbar'));
    const bottom = tabbar?.height ? tabbar.top : innerHeight;
    const overflow = [...node.querySelectorAll('*')].filter(item => {
      const r = rect(item);
      return r.width && r.height && (r.left < -1 || r.right > document.documentElement.clientWidth+1)
        && getComputedStyle(item).position !== 'absolute';
    }).map(item => item.className || item.tagName).slice(0,5);
    return {text:node.innerText, width:box.width, height:box.height,
      rootFont:getComputedStyle(document.documentElement).fontSize, overflow,
      visibleRows:candidates.filter(item => {
        const row = rect(item);
        return row.height && row.top >= top && row.bottom <= bottom;
      }).length};
  });
  facts.tree = await locator.ariaSnapshot();
  result.states[name] = facts;
  await locator.page().screenshot({path:path.join(review.out,result.name+'-'+name+'.png'), animations:'disabled'});
  return facts;
}

async function editorCase(review, page, result) {
  const view = await review.readFixture(page.context(), '/api/deck/edit?id='+commanderId);
  const source = {...view, editable:false, new_deck:{kind:'commander', title:'Review draft'}};
  source.lists.target.Deck.find(row => row.name==='Forest').qty -= 1; // One deck-size advisory.
  await page.route('**/api/deck/edit?*', route => route.fulfill({json:source}));
  await page.goto(review.pageUrl('#/new?from='+commanderId,result.theme));
  const title = page.locator('#f-title');
  await title.fill('---');
  await page.waitForFunction(() => editor?.check && !editor.checking);
  const pane = page.locator('#edit-check');
  await page.locator('.bar-warn').press('Enter');
  await pane.getByText(/letters or digits/).first().waitFor();
  await capture(review,pane,result,'blocked');
  result.blockerFocus = await pane.evaluate(n => document.activeElement === n);
  result.footerLines = await Promise.all([
    wordLines(page.locator('.bar-n b'),'99'),
    wordLines(page.locator('.bar-of'),'100'),
    wordLines(page.locator('.bar-change-count'),'Unsaved')
  ]);
  if (result.scale===2) {
    const undo = page.locator('.bar-undo');
    await undo.evaluate(node => node.scrollIntoView({block:'center',behavior:'instant'}));
    result.footer = await undo.evaluate(node => {
      const r = node.getBoundingClientRect();
      const hit = document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
      return {position:getComputedStyle(node.closest('.edit-bar')).position, undoReachable:node.contains(hit)};
    });
  }

  await title.fill('Lantern review list');
  await page.waitForFunction(() => editor?.check && !editor.checking && !typedTitleProblem()
    && !document.querySelector('#edit-check')?.innerText.includes('letters or digits'));
  await capture(review,pane,result,'fixed');
}

async function receiptCase(review,page,result) {
  await page.goto(review.pageUrl(review.config.ready.routes.split_receipt,result.theme));
  const bar = page.locator('.rcpt-bar');
  const primary = bar.locator('.btn-primary');
  const part = page.locator('.rcpt-arrived input').first();
  await capture(review,bar,result,'unselected');
  await primary.press('Enter');
  assert(await part.evaluate(node => node === document.activeElement));
  await part.press('Space');
  await capture(review,bar,result,'blocked');
  await primary.press('Enter');
  const tick = page.locator('.rcpt-board .rcpt-tick').first();
  assert(await tick.evaluate(node => node === document.activeElement));
  await tick.press('Space');
  assert.equal(await primary.getAttribute('aria-disabled'),'false');
  await capture(review,bar,result,'ready');
}

async function commanderCase(review,page,result) {
  const deck = await review.readFixture(page.context(),'/api/deck?id='+commanderId+'&omit=matchups');
  deck.summary.target_bracket=2;
  deck.stats.commander.ok=false;
  deck.stats.commander.problems=['Deck has 99 cards. Commander needs exactly 100.'];
  Object.assign(deck.stats.commander.bracket,{minimum:3,cards_minimum:3,label:'Bracket 3 or higher',
    game_changers:[{name:'Overrun',qty:1}],unknown_cards:[],mass_land_denial:[],extra_turns:[],
    combos:{checked:true,matches:[],list_date:'2000-01-01'}});
  await page.route('**/api/deck?*',route => route.fulfill({json:deck}));
  await page.goto(review.pageUrl(review.config.ready.routes.commander,result.theme));
  await page.getByRole('tab',{name:'Analysis',exact:true}).click();
  await page.getByRole('button',{name:'At the Commander table',exact:true}).press('Enter');
  const section = page.locator('.commander-readiness');
  await section.waitFor();
  assert.equal(await section.count(),1);
  assert(await section.locator('h2').evaluate(n => document.activeElement === n));
  const effects = section.locator('#commander-effects');
  const rules = section.locator('.commander-rules');
  assert.equal(await rules.evaluate(n => n.open),false);
  assert.match(await section.locator('.commander-brackets').innerText(),/Above the declared aim/);
  assert.equal(await effects.locator('..').evaluate(n => n.open),false);
  assert.match(await effects.innerText(),/1 Game Changer/);
  await capture(review,section,result,'readiness');
  await effects.press('Enter');
  await effects.locator('..').getByRole('button',{name:'Overrun',exact:true}).waitFor();
  assert.equal(await effects.locator('..').locator('summary').filter({hasText:'Three-card combos'}).locator('..').evaluate(n => n.open),false);
  await effects.press('Enter');
  const link = section.getByRole('link',{name:'Review rules',exact:true});
  await link.press('Enter');
  assert.equal(await rules.evaluate(n => n.open),true);
  result.checkedList = await page.locator('#h-commander').evaluate(n => document.activeElement === n);

  deck.stats.commander.ok=true;
  deck.stats.commander.problems=[];
  deck.stats.commander.bracket.game_changers=[];
  deck.stats.commander.bracket.combos={checked:false};
  await page.reload({waitUntil:'domcontentloaded'});
  await section.getByRole('link',{name:'Review bracket findings',exact:true}).press('Enter');
  assert.equal(await rules.evaluate(n => n.open),false);
  assert.equal(await effects.locator('..').evaluate(n => n.open),true);
  assert(await effects.evaluate(n => document.activeElement === n));
  assert.equal(await effects.getAttribute('tabindex'),null);
  await section.getByText('Two-card combos: not checked (combo list unavailable).',{exact:true}).waitFor();
}

async function collectionCase(review,page,result) {
  // Preserve the fixture's real collection envelope and one image-bearing fixture card.
  await page.route(/\/api\/collection\?/, async route => {
    const request = route.request();
    assert.equal(request.method(),'GET');
    const url = new URL(request.url());
    const filter = url.searchParams.get('availability');
    url.searchParams.delete('availability');
    const response = await route.fetch({url:url.href, maxRedirects:0});
    assert(response.ok());
    const data = await response.json();
    const source = data.cards.find(row => row.card);
    assert(source);
    const card = {...source,name:longCard,card:{...source.card,name:longCard},
      owned:6,free_now:1,incoming:2,held:5,basic:false,holders:[]};
    const basic = {...card,name:'Synthetic snow land',card:{...card.card,name:'Synthetic snow land'},
      basic:true,owned:3,free_now:null,held:null,incoming:1};
    const others = data.cards.filter(row => row.card && !row.basic).map(row => ({
      ...row, owned:3,free_now:2,incoming:1,held:1,
      spares:filter==='spare' ? {spare:2,reason:'Two copies remain after deck reservations.',printing_uncertain:false} : null
    }));
    data.cards = filter === 'incoming' ? [card,basic,...others] : [card,...others];
    if (filter === 'spare') {
      card.spares = {spare:1,reason:'One copy remains after deck reservations.',printing_uncertain:true};
    }
    Object.assign(data,{total:data.cards.length,page:1,pages:1});
    await route.fulfill({json:data});
  });
  await page.goto(review.pageUrl('#/collection',result.theme));
  const options = page.getByRole('group',{name:'Show',exact:true});
  const rows = page.locator('.col-find-open:visible, .col-tiles .card-tile-open:visible');
  for (const [filter,label] of [['free','Free now'],['incoming','On the way'],['spare','Spare']]) {
    const reply = page.waitForResponse(r => new URL(r.url()).pathname==='/api/collection'
      && new URL(r.url()).searchParams.get('availability')===filter);
    await options.getByRole('button',{name:label,exact:true}).press('Enter');
    await reply;
    await page.waitForFunction(() => !document.querySelector('.col-results[aria-busy="true"]'));
    const entry = rows.filter({hasText:longCard}).first();
    await capture(review,entry.locator('..'),result,filter);
    const count = entry.locator('.col-find-count');
    result.states[filter].lead = await count.count() ? await count.innerText() : null;
    if (filter==='incoming') result.basic = await rows.filter({hasText:'Synthetic snow land'}).innerText();
    if (filter==='spare' && result.width<1000) result.nameLines = await wordLines(entry.locator('.col-find-name'),'Lantern');
    const calculation = entry.locator('..').locator('.col-spare-reason summary');
    if (filter==='spare' && await calculation.count()) {
      await calculation.press('Enter');
      result.calculation = await calculation.locator('..').innerText();
      await calculation.press('Enter');
    }
  }
  const entry = rows.last(); // Its original fixture identity also has rulings, combo and deck reads.
  await entry.press('Enter');
  await page.locator('dialog[open]').waitFor();
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('dialog[open]'));
  assert(await entry.evaluate(node => node===document.activeElement));
}

function verify(result) {
  const s = result.states;
  for (const state of Object.values(s)) assert.deepEqual(state.overflow,[], 'Content crossed the viewport');
  if (result.task==='editor') {
    assert.match(s.blocked.text,/1 problem blocks saving/i);
    assert(s.blocked.text.indexOf('letters or digits')<s.blocked.text.toLowerCase().indexOf('missing'));
    assert.match(s.blocked.text,/advisory about the list/i);
    assert.match(s.fixed.text,/no blocking list problems/i);
    assert(!s.fixed.text.includes('blocks saving'));
    assert(result.blockerFocus);
    assert.deepEqual(result.footerLines,[1,1,1],'Footer numbers and short words should fit intact');
    if (result.scale===2) assert.deepEqual(result.footer,{position:'static',undoReachable:true});
  } else if (result.task==='receipt') {
    assert.equal((s.unselected.text.match(/this arrived/ig)||[]).length,1);
    const instruction = s.blocked.text.toLowerCase().indexOf('tick');
    assert(instruction>=0 && instruction<s.blocked.text.indexOf('0 of 12'));
    assert.match(s.ready.text,/2\s*(\/|of)\s*12/i);
  } else if (result.task==='commander') {
    const blocker = s.readiness.text.search(/deck rules need attention/i);
    assert(blocker >= 0 && blocker < s.readiness.text.indexOf('What opponents will face'));
    assert(result.checkedList);
  } else {
    assert.equal(s.free.lead,'1 free now');
    assert.equal(s.incoming.lead,'2 on the way');
    assert.equal(s.spare.lead,'1 spare');
    assert.match(s.free.text,/6 owned/i);
    assert.match(s.spare.text,/printing assignment.*unconfirmed/i);
    assert.match(result.calculation,/One copy remains after deck reservations/);
    assert.match(result.basic,/allocation.*(untracked|not tracked|isn.t tracked)/i);
    if (result.width<1000) assert.equal(result.nameLines,1,'A short word at the start of the name should fit intact');
  }
}

run('hierarchy-forms-cards',async review => {
  review.select();
  review.report.results=[];
  for (const [width,scale] of (review.options.smoke ? [[393,1]] : [[393,1],[1440,1],[820,1],[320,2]])) {
    for (const theme of ['light','dark']) {
      for (const [task,exercise] of Object.entries({editor:editorCase,receipt:receiptCase,commander:commanderCase,collection:collectionCase})) {
        const result = {name:[task,width,theme].join('-'),task,width,theme,scale,states:{},page_errors:[],http_errors:[]};
        const context = await review.context({width,height:width===393?852:900,coarse:width<1000,theme});
        try {
          const page = await context.newPage();
          page.setDefaultTimeout(6500);
          review.observe(page,result.page_errors,result.http_errors);
          if (scale===2) await page.addInitScript(() => document.addEventListener('DOMContentLoaded',() => {
            document.documentElement.style.fontSize='200%';
          }));
          await exercise(review,page,result);
          verify(result);
          assert.deepEqual(result.page_errors,[]);
          assert(!result.http_errors.some(row => row.category==='unexpected_http_error'));
          result.status='passed';
        } catch (error) {
          result.failure=review.safeText(error.message);
          throw error;
        } finally {
          await context.close();
          review.report.results.push(result);
          review.save();
        }
      }
    }
  }
});
