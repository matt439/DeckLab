'use strict';
// Static first-use guidance and empty Collection, with synthetic adapters and no actual writes.
const path = require('node:path');
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const {run} = require('./common.js');

run('first-use', async review => {
  review.report.results = [];
  review.report.scope = 'Synthetic empty collection and static terminology/import guidance. No actual profiles, cards, imports or device acceptance.';
  for (const mode of ['help','empty','import','pile']) for (const theme of ['light','dark'])
    for (const width of (review.options.smoke ? [393] : [393,820,1440])) {
      const spec = {mode,theme,width,height:900,coarse:width<1000};
      const result = {spec,status:'failed',page_errors:[],http_errors:[],console_errors:[]};
      let context;
      try {
        review.select('matt');context = await review.context({...spec,acceptDownloads:mode==='pile'});const page = await context.newPage();
        review.observe(page,result.page_errors,result.http_errors);
        page.on('console',message=>{if(message.type()==='error')result.console_errors.push(review.safeText(message.text()));});
        await page.route('**/api/collection?*',route=>route.fulfill({status:200,json:{
          space:'home',editable:true,total:0,page:1,pages:1,cards:[],sha256:'a'.repeat(64),warnings:[],
          filters:{},spaces:[{id:'home',name:'Home'}]}}));
        const target = mode==='help' ? '/#/help' : '/#/collection';
        await page.goto(review.pageUrl(target,theme),{waitUntil:'domcontentloaded'});
        if(mode==='help') {
          await page.getByRole('heading',{name:'Help',exact:true}).waitFor();
          const glossary = page.locator('details').filter({has: page.getByText('Deck Lab terms', {exact: true})});
          assert.equal(await glossary.evaluate(node => node.open), false);
          await glossary.locator('summary').click();
          assert((await page.locator('#main').innerText()).includes('Purchase list'));
        } else {
          const start = page.getByRole('button',{name:'Add a card',exact:true});
          await start.waitFor();
          assert.equal(await start.count(),1);
          assert.equal(await page.getByRole('navigation',{name:'Collection view'}).count(),0);
          assert.equal(await page.getByRole('button',{name:'Filter cards'}).count(),0);
          const methods = ['Scan','Import a list','Add a precon'];
          for(const name of methods) assert.equal(await page.getByRole('button',{name,exact:true}).count(),0);
          const openBatch = async () => {
            await page.getByRole('button',{name:'Collection tools',exact:true}).click();
            await page.getByRole('menuitem',{name:'Scan or import…',exact:true}).click();
          };
          if(mode==='empty') {
            await start.click();
            const sheet = page.locator('dialog[open]').last();
            await sheet.getByLabel('Card name',{exact:true}).waitFor();
            for(const name of methods) assert.equal(await sheet.getByRole('button',{name,exact:true}).count(),0);
            await sheet.locator('[data-action=cancel]').click();
          } else await openBatch();
          if(mode==='pile') {
            let sheet=page.locator('dialog[open]').last();
            for(const name of methods) assert.equal(await sheet.getByRole('button',{name,exact:true}).count(),1);
            assert((await sheet.innerText()).includes('Start with a small pile'));
            await page.screenshot({path:path.join(review.out,`guide-${width}-${theme}.png`),fullPage:false});
            await sheet.getByRole('button',{name:'Scan',exact:true}).click();
            sheet=page.locator('dialog[open]').last();
            await sheet.getByRole('button',{name:'Find its printings',exact:true}).waitFor();
            assert(await sheet.getByLabel('Take a photo of a card',{exact:true}).isVisible());
            const batch = sheet.getByRole('button',{name:'Batch tools',exact:true});
            assert.equal(await batch.getAttribute('aria-expanded'),'false');
            const live = sheet.getByRole('button',{name:'Start live camera',exact:true});
            const files=sheet.getByLabel('Choose grid or scanner images',{exact:true});
            assert(!await live.isVisible() && !await files.isVisible());
            await page.screenshot({path:path.join(review.out,`scan-${width}-${theme}.png`),fullPage:false});
            await batch.click();
            await live.waitFor();
            assert(await files.isVisible());
            assert(await files.evaluate(input=>input.multiple && input.accept==='image/*'));
            await batch.click();
            await page.route('**/api/printings?*', route=>route.fulfill({status:200,json:{
              name:'Llanowar Elves',printings:Array.from({length:10},(_,index)=>({set:'fdn',
                collector_number:String(218+index),set_name:'Foundations',finishes:['nonfoil']}))}}));
            await sheet.getByPlaceholder("The card's exact name").fill('Llanowar Elves');
            await sheet.getByRole('button',{name:'Find its printings',exact:true}).click();
            await sheet.getByText('Other printings…',{exact:true}).click();
            await sheet.getByRole('button',{name:'Llanowar Elves (FDN 227) · Foundations',exact:true}).click();
            const download=page.waitForEvent('download');
            assert(!await sheet.getByRole('button',{name:'Download pending batch',exact:true}).isVisible());
            await batch.click();
            await sheet.getByRole('button',{name:'Download pending batch',exact:true}).click();
            const file=await download;
            assert(file.suggestedFilename().startsWith('pending-collection-'));
            const savedText=await fs.readFile(await file.path(),'utf8');
            assert(savedText.includes('Llanowar Elves'));
            assert(savedText.includes('fdn'));
            assert(!savedText.includes('data:image'));
            assert.equal(await file.failure(),null);
            assert((await sheet.innerText()).includes('Nothing was added now'));
            await batch.click();
            await page.route('**/api/collection/import/preview', route => route.fulfill({status:200,json:{
              token:'a'.repeat(32),format:'collection',
              rows:[{line:2,name:'Llanowar Elves',set:'fdn',collector_number:'227',finish:'nonfoil',quantity:1}],
              problems:[],adds:{rows:1,cards:1},dropped_basics:0}}));
            await sheet.getByRole('button',{name:'Review 1 card',exact:true}).click();
            await sheet.getByRole('heading',{name:'Review scanned cards',exact:true}).waitFor();
            await sheet.getByRole('button',{name:'Import 1 card',exact:true}).waitFor();
            assert.equal(await sheet.locator('input[type=file], .col-import-help').count(),0);
            const preview = sheet.getByRole('region',{name:'Card import preview'});
            assert((await preview.innerText()).includes('FDN 227'));
            assert.equal(await preview.getByRole('columnheader',{name:'Line',exact:true}).count(),0);
            await page.screenshot({path:path.join(review.out,`scan-review-${width}-${theme}.png`),fullPage:false});
            await sheet.getByRole('button',{name:'Back to the scanned list',exact:true}).click();
            for(const dismiss of [()=>page.keyboard.press('Escape'),()=>page.evaluate(()=>history.back()),
              ()=>sheet.getByRole('button',{name:'Close',exact:true}).click()]) {
              await dismiss();
              await sheet.getByRole('heading',{name:'Discard this batch?'}).waitFor();
              assert((await sheet.innerText()).includes('1 card'));
              await sheet.getByRole('button',{name:'Keep scanning',exact:true}).click();
              await sheet.getByRole('button',{name:'Review 1 card',exact:true}).waitFor();
            }
            await sheet.getByRole('button',{name:'Cancel',exact:true}).click();
            await sheet.getByRole('button',{name:'Discard batch',exact:true}).click();
            await openBatch();
            await page.locator('dialog[open]').last().locator('[data-action=cancel]').click();
            assert.equal(await page.locator('dialog[open]').count(),0);
          }
          if(mode==='import') {
            await page.getByRole('button',{name:'Import a list',exact:true}).click();
            const sheet = page.locator('dialog[open]').last();
            const file = sheet.locator('input[type=file]'), sourceHelp = sheet.locator('.col-import-help');
            await file.waitFor();
            assert((await file.boundingBox()).y < (await sourceHelp.boundingBox()).y, 'Import should open on the file picker');
            assert.equal(await sourceHelp.evaluate(node => node.open),false);
            await sourceHelp.locator('summary').click();
            const source = sourceHelp.getByRole('combobox',{name:'Export source'});
            await source.selectOption('ManaBox');
            assert(await sourceHelp.getByRole('link',{name:'ManaBox help'}).isVisible());
            await source.selectOption('Moxfield');
            assert(await sourceHelp.getByRole('link',{name:'Moxfield help'}).isVisible());
            assert.equal(await sourceHelp.getByRole('link',{name:'ManaBox help'}).count(),0);
            await sheet.getByRole('button',{name:'Download blank collection CSV',exact:true}).waitFor();
            assert((await sheet.innerText()).includes('name-only list'));
          }
        }
        await page.evaluate(()=>document.fonts.ready);
        result.overflow = await page.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth);
        assert.equal(result.overflow,false);
        result.png = `${mode}-${width}-${theme}.png`;
        await page.screenshot({path:path.join(review.out,result.png),fullPage:false,animations:'disabled'});
        assert.equal(result.page_errors.length,0);assert.equal(result.console_errors.length,0);
        assert(!result.http_errors.some(error=>error.category==='unexpected_http_error'));
        result.status='captured';
      } catch(error) {result.error=review.safeText(error.message);}
      finally {if(context)await context.close();review.report.results.push(result);review.save();}
      review.checkCancelled();
    }
  assert.equal(review.report.results.filter(row=>row.status!=='captured').length,0,'First-use capture failed');
});
