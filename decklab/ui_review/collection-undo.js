'use strict';
// Invented audit rows only. Every POST reply is intercepted before the fixture server.
const path=require('node:path');
const assert=require('node:assert/strict');
const {run}=require('./common.js');

function preview(){
  const old={name:'Llanowar Elves',set:'fdn',collector_number:'227',finish:'nonfoil',quantity:2,condition:'NM',language:'en',notes:'Historical <img src=x> literal note'};
  const current={...old,set:'m19',collector_number:'314',quantity:3,notes:'Current synthetic record'};
  const key=row=>({set:row.set,collector_number:row.collector_number,finish:row.finish});
  const label=row=>`${row.name} (${row.set.toUpperCase()} ${row.collector_number}, ${row.finish})`;
  return {available:true,id:42,expect:'a'.repeat(64),kind:'collection',space:'home',action:'collection_change_restore',
    label:'Complete collection change (2 rows)',row_count:2,reason_required:true,physical_confirmation_required:true,
    rows:[{key:key(old),label:label(old),current:null,restored:old},{key:key(current),label:label(current),current,restored:null}],
    location_transfer:{from:key(current),to:key(old),location:'Row 4'}};
}

run('collection-undo',async review=>{
  review.report.results=[];
  review.report.scope='Synthetic complete collection recovery, exact nullable rows, current-location transfer and explicit reason/physical confirmation. Save replies and the resulting Activity feed use an in-memory adapter.';
  for(const mode of ['review','unconfirmed','confirmed'])for(const theme of ['light','dark'])
    for(const width of (review.options.smoke?[393]:[393,820,1440])){
      if(mode==='confirmed' && (theme!=='light' || width!==393)) continue;
      const spec={mode,theme,width,height:900,coarse:width<1000};
      const result={spec,status:'failed',page_errors:[],http_errors:[],console_errors:[],requests:[]};let context;
      try{
        review.select('matt');context=await review.context(spec);const page=await context.newPage(),p=preview();
        review.observe(page,result.page_errors,result.http_errors);
        page.on('console',message=>{if(message.type()==='error')result.console_errors.push(review.safeText(message.text()));});
        page.on('request',request=>{const url=new URL(request.url());if(url.pathname.startsWith('/api/'))result.requests.push({path:url.pathname,method:request.method()});});
        const original = {id:42,at:'2000-01-05T01:00:00+00:00',actor:'matt',actor_name:'Matt',source:'web',via:'home',message:'',reason:null,
          headline:'Matt corrected a synthetic collection printing',kinds:['collection'],link:null,undo:{review:true},
          rows:[{table:'collection_card',op:'DELETE',summary:'Synthetic complete row change',before:{},after:null},
            {table:'collection_card',op:'INSERT',summary:'Synthetic replacement row',before:null,after:{}}]};
        const inverse = {...original, id:43, at:'2000-01-05T01:01:00+00:00',
          headline:'Matt restored the earlier collection printing', reason:'Synthetic wrong printing', undo:null};
        let posts=0, visibleChanges=[original], releaseSave;
        const pendingSave = new Promise(resolve=>{releaseSave=resolve;});
        await page.route('**/api/activity**',route=>new URL(route.request().url()).pathname!=='/api/activity'?route.fallback():route.fulfill({
          status:200,json:{changes:visibleChanges,next:null,everything:false,cards:{}}}));
        await page.route('**/api/activity/undo?*',route=>route.fulfill({status:200,json:p}));
        await page.route('**/api/activity/undo',async route=>{
          posts++;assert.equal(route.request().method(),'POST');
          assert.deepEqual(route.request().postDataJSON(),{profile:'matt',id:42,expect:p.expect,reason:'Synthetic wrong printing',confirm_owned:true});
          if(mode==='confirmed') {
            await pendingSave;
            visibleChanges=[inverse,{...original,undo:null}];
            return route.fulfill({status:200,json:{saved:true,source_id:p.id,expect:p.expect,kind:p.kind,space:p.space,
              action:p.action,row_count:p.row_count,sha256:'b'.repeat(64),locations_sha256:'c'.repeat(64),
              rows:p.rows.map(row=>({key:row.key,row:row.restored})),summary:'Restored the earlier printing.'}});
          }
          return route.fulfill({status:200,json:{saved:false,error:'Synthetic unconfirmed outcome'}});
        });
        await page.goto(review.pageUrl('/#/activity',theme),{waitUntil:'domcontentloaded'});
        const undo=page.getByRole('button',{name:'Review undo',exact:true});
        await undo.waitFor();
        const kinds=page.getByRole('navigation',{name:'Kind of change'});
        assert(await kinds.isHidden());
        await page.getByText('Filter changes',{exact:true}).click();
        await kinds.getByRole('link',{name:'Collection',exact:true}).click();
        await page.waitForURL(url=>url.hash==='#/activity?kind=collection');
        await undo.waitFor();
        assert(await kinds.isVisible());
        const detail=page.getByText('Affected records',{exact:true});
        const rows=page.locator('.activity-rows');
        assert(await rows.isHidden());
        await detail.click();await rows.waitFor();
        await detail.click();assert(await rows.isHidden());
        await undo.click();
        const dialog=page.locator('dialog[open]');await dialog.getByText('No row',{exact:true}).first().waitFor();
        assert.equal(await dialog.locator('.activity-undo-batch-row').count(),2);
        assert.equal(await dialog.locator('img').count(),0);
        const save=dialog.getByRole('button',{name:'Save Undo',exact:true});assert.equal(await save.isDisabled(),true);
        const check=dialog.getByRole('checkbox');assert.equal(await check.count(),1);assert.equal(await check.isChecked(),false);
        await dialog.getByRole('textbox').fill('Synthetic wrong printing');assert.equal(await save.isDisabled(),true);
        await check.check();assert.equal(await save.isEnabled(),true);
        if(mode==='unconfirmed'){
          await save.click();await dialog.getByRole('button',{name:'Reload Activity',exact:true}).waitFor();
          assert.equal(await dialog.getByRole('button',{name:'Save Undo',exact:true}).count(),0);assert.equal(posts,1);
        }else if(mode==='confirmed'){
          const sent = page.waitForRequest(request=>request.method()==='POST' && new URL(request.url()).pathname==='/api/activity/undo');
          await save.click();
          try {
            await sent;
            await page.keyboard.press('Escape');
            assert(await dialog.isVisible(),'Escape closed an Undo that was still saving');
          } finally { releaseSave(); }
          await dialog.getByText('Undo saved as a new change. Restored the earlier printing.',{exact:true}).waitFor();
          assert.equal(posts,1);
        }else assert.equal(posts,0);
        result.png=`collection-undo-${mode}-${width}-${theme}.png`;
        await page.screenshot({path:path.join(review.out,result.png),fullPage:false,animations:'disabled'});
        result.metrics=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>document.documentElement.clientWidth,
          dialogOverflow:[...document.querySelectorAll('dialog[open]')].some(node=>node.scrollWidth>node.clientWidth+1)}));
        assert.equal(result.metrics.overflow,false);assert.equal(result.metrics.dialogOverflow,false);
        assert.equal(result.page_errors.length,0);assert.equal(result.console_errors.length,0);
        assert(!result.http_errors.some(error=>error.category==='unexpected_http_error'));
        assert(!result.requests.some(row=>!['GET','HEAD'].includes(row.method)&&!['/api/activity/undo','/api/visit','/api/errors/report'].includes(row.path)));
        if(mode==='confirmed'){
          await dialog.getByRole('button',{name:'Done',exact:true}).click();
          await page.getByText(inverse.headline,{exact:true}).waitFor();
          assert(await page.getByText(original.headline,{exact:true}).isVisible());
          assert.equal(new URL(page.url()).hash,'#/activity?kind=collection');
          result.inverseAndOriginalVisible=true;
        }
        result.status='captured';
      }catch(error){result.error=review.safeText(error.message);}
      finally{if(context)await context.close();review.report.results.push(result);review.save();}review.checkCancelled();
    }
  assert.equal(review.report.results.filter(result=>result.status!=='captured').length,0,'Collection recovery review failed');
});
