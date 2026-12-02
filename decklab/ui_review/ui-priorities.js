'use strict';
// Rendered synthetic checks for publication and the current storage setup.
const path = require('node:path');
const assert = require('node:assert/strict');
const {run} = require('./common.js');
run('ui-priorities', async review => {
  review.report.results=[];
  review.report.scope='Synthetic publication confirmation, current storage capacity, section audit and setup preview. No saves or live records.';
  for (const theme of ['light','dark']) for (const width of review.options.smoke ? [393] : [393,1280]) {
    const spec={width,height:900,theme,coarse:width<1000};
    let context;
    const result={spec,status:'failed',page_errors:[],http_errors:[],screenshots:[]};
    try {
      review.select('matt'); context=await review.context(spec); const page=await context.newPage();
      page.setDefaultTimeout(10000);
      review.observe(page,result.page_errors,result.http_errors);
      await page.route('**/api/visibility',route=>route.request().method()==='GET'
        ? route.fulfill({status:200,json:{profile:'matt',switches:[{owner:'home',thing:'decks',public:false}]}})
        : route.fallback());
      let failedPreview=false;
      await page.route('**/api/visibility/preview?*',route=>route.fulfill({status:200,json:{
        profile:'matt',owner:'home',thing:'decks', ...(failedPreview
          ? {available:false,message:'Synthetic preview unavailable.'}
          : {available:true,counts:{decks:3},mentions:[{title:'Synthetic purchase notes'}],more_mentions:0})
      }}));
      const capture=async name=>{
        await page.evaluate(()=>document.fonts.ready);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth),false,'Horizontal page overflow');
        const filename=`${name}-${width}-${theme}.png`;result.screenshots.push(filename);
        await page.screenshot({path:path.join(review.out,filename),fullPage:true,animations:'disabled'});
      };
      await page.goto(review.pageUrl('/#/visibility',theme),{waitUntil:'domcontentloaded'});
      await page.locator('[data-public=true]').click();
      let dialog=page.locator('dialog[open]').last();
      await dialog.getByRole('button',{name:'Make public',exact:true}).waitFor();
      assert((await dialog.innerText()).includes('visitors on the home network, even without a chosen profile'));
      assert((await dialog.innerText()).includes('Away from home, sign-in is required'));
      assert.equal(await page.evaluate(() => document.activeElement?.textContent?.trim()),'Keep private');
      await capture('public-preview');
      await dialog.getByRole('button',{name:'Keep private',exact:true}).click();
      await page.waitForFunction(()=>!document.querySelector('dialog[open]'));
      assert.equal(await page.locator('[data-public=false]').getAttribute('aria-pressed'),'true');
      failedPreview=true;
      await page.locator('[data-public=true]').click();
      dialog=page.locator('dialog[open]').last();
      await dialog.getByRole('button',{name:'Make public without preview',exact:true}).waitFor();
      assert.equal(await dialog.locator('.note-warn[role=alert]').count(),1);
      await capture('public-preview-unavailable');
      await page.keyboard.press('Escape');
      await page.waitForFunction(()=>!document.querySelector('dialog[open]'));
      assert.equal(await page.locator('[data-public=false]').getAttribute('aria-pressed'),'true');
      const box={id:'box',name:'Synthetic storage box',kind:'box',capacity:100,sections:['Row 1','Row 2'],order:'name',sleeved:false};
      const section={id:'fixture-row-1',label:'Row 1',container:box.name,place:'Row 1',quantity:2,auditable:true};
      await page.route('**/api/collection/storage-map*',route=>{
        const base={space:'home',editable:true,ready:true};
        const detail=new URL(route.request().url()).searchParams.get('section');
        const json=detail===section.id ? {...base,section,expect:'fixture-proof',excluded_names:['Forest'],
          scan:{available:true},rows:[
            {name:'Llanowar Elves',key:'fdn|227|nonfoil',quantity:1,set:'fdn',collector_number:'227',finish:'nonfoil',location:'Row 1, A'},
            {name:'Llanowar Elves',key:'fdn|227|foil',quantity:1,set:'fdn',collector_number:'227',finish:'foil',location:'Row 1, B'},
          ]}
          : {...base,containers:[{name:box.name,sections:box.sections,capacity:box.capacity}],
            sections:[section,{...section,id:'fixture-row-2',label:'Row 2',place:'Row 2',quantity:138}]};
        return route.fulfill({status:200,json});
      });
      await page.route('**/api/storage?*',route=>route.fulfill({status:200,json:{
        ready:true,can_edit:true,revision:1,storage:{default:box.id,containers:[box]},
      }}));
      let countsError=null;
      await page.route('**/api/storage/preview',route=>{
        assert.equal(route.request().method(),'POST');
        const {space,storage}=route.request().postDataJSON();
        assert.equal(space,'home');
        assert.equal(storage.containers[0].order,'set');
        return route.fulfill({status:200,json:{storage,
          now:{containers:[{...box,cards:140}],unplaced:4,elsewhere:9},
          after:{containers:[{...storage.containers[0],cards:140}],unplaced:4,elsewhere:9},
          moves:[{from:null,to:storage.containers[0].name,locations:2}],counts_error:countsError,
        }});
      });
      await page.goto(review.pageUrl('/#/collection?view=map',theme),{waitUntil:'domcontentloaded'});
      await page.locator('.col-map-capacity.box-warn').filter({hasText:'140 of 100 places · 40 over capacity'}).waitFor();
      await capture('storage-capacity');
      await page.getByRole('button',{name:/Synthetic storage box.*Row 1.*2 cards/}).click();
      dialog=page.locator('dialog[open]').last();
      await dialog.getByRole('heading',{name:'Expected cards',exact:true}).waitFor();
      const audit=dialog.locator('.col-map-check');
      assert.equal(await audit.getAttribute('open'),null);
      assert.equal(await dialog.getByRole('button',{name:'Count by hand',exact:true}).count(),0);
      await dialog.getByRole('searchbox',{name:'Find in this section'}).fill('Llanowar row 1, B');
      const expected=dialog.locator('.col-map-contents li');
      assert.equal(await expected.count(),1);
      assert.match(await expected.innerText(),/FDN 227 · Foil · Row 1, B/);
      await capture('storage-find-printing');
      await audit.locator('summary').click();
      await dialog.getByRole('button',{name:'Count by hand',exact:true}).waitFor();
      await dialog.getByRole('button',{name:'Scan',exact:true}).waitFor();
      assert((await dialog.innerText()).includes('save a dated audit'));
      assert((await dialog.innerText()).includes('Review and save the count.'));
      await capture('storage-check');
      await dialog.locator('[data-action=close]').click();
      assert.equal(await page.getByRole('button',{name:'Storage setup',exact:true}).count(),0);
      await page.getByRole('button',{name:'Collection tools',exact:true}).click();
      await page.getByRole('menuitem',{name:'Storage setup',exact:true}).click();
      dialog=page.locator('dialog[open]').last();
      await dialog.locator('.storage-name').fill('Synthetic renamed box');
      assert.equal(await dialog.locator('.storage-container > fieldset > legend').innerText(),'Synthetic renamed box');
      assert.equal(await dialog.locator('select').last().locator('option:checked').innerText(),'Synthetic renamed box');
      assert.equal(await dialog.locator('.storage-options').getAttribute('open'),null);
      await dialog.getByLabel(/^Filing order/).selectOption('set');
      await capture('storage-edit');
      await dialog.getByText('Kind, section contents and sleeves',{exact:true}).click();
      await dialog.locator('.storage-options select[id*=-kind-]').waitFor({state:'visible'});
      await capture('storage-options');
      await dialog.getByRole('button',{name:'Preview',exact:true}).click();
      await dialog.getByText('Before you save',{exact:true}).waitFor();
      assert((await dialog.locator('.storage-impact').innerText()).includes('40 cards over capacity'));
      assert((await dialog.locator('.storage-impact').innerText()).includes('4 cards'));
      assert((await dialog.locator('.storage-filing-order').innerText()).includes('Synthetic renamed box · By set and collector number'));
      assert.equal(await dialog.locator('.storage-comparison > li').count(),1);
      await capture('storage-impact');
      await dialog.getByRole('button',{name:'Back',exact:true}).click();
      assert.equal(await dialog.locator('.storage-name').inputValue(),'Synthetic renamed box');
      countsError='Synthetic collection unavailable.';
      await dialog.getByRole('button',{name:'Preview',exact:true}).click();
      await dialog.getByText('Before you save',{exact:true}).waitFor();
      assert.equal(await dialog.locator('.storage-comparison').count(),0);
      assert((await dialog.locator('.storage-impact').innerText()).includes('counts are unavailable'));
      await capture('storage-unknown');
      await page.keyboard.press('Escape');
      await page.waitForFunction(()=>!document.querySelector('dialog[open]'));
      assert.equal(result.page_errors.length,0);
      assert(!result.http_errors.some(error=>error.category==='unexpected_http_error'));
      result.status='captured';
    } catch(error) {result.error=review.safeText(error.message);}
    finally {if(context)await context.close();review.report.results.push(result);review.save();}
    review.checkCancelled();
  }
  assert.equal(review.report.results.filter(result=>result.status!=='captured').length,0,'UI priority checks failed');
});
