'use strict';
// Receipt pointer, last-row and footer clearance qualification. All edits remain local.
const path = require('node:path');
const assert = require('node:assert/strict');
const { run } = require('./common.js');

function matrix(smoke) {
  const result=[];
  for(const theme of ['light','dark']) {
    const add=(width,height,textScale=100,coarse=width<1000,parcel='receipt') => result.push({
      width,height,textScale,coarse,theme,parcel,
      name:`${parcel}-${width}x${height}${textScale===100?'':`-root${textScale}`}-${coarse?'coarse':'fine'}-${theme}` });
    for(const width of (smoke?[393]:[320,393,600,820,1440])) add(width,width===820?1106:width>=1000?900:700);
    for(const width of [320,600]) add(width,700,200);
    if(!smoke) add(740,360,100,false);
    add(393,852,100,true,'large_receipt');
    add(393,852,125,true,'large_receipt');
    add(393,700,100,true,'split_receipt');
    if(!smoke) for(const parcel of ['large_receipt','split_receipt']) add(820,1106,100,true,parcel);
  }
  return result;
}

async function measure(page) {
  return page.evaluate(() => {
    const box=node => {
      if(!node) return null;
      const b=node.getBoundingClientRect(),s=getComputedStyle(node);
      const cx=b.x+b.width/2,cy=b.y+b.height/2,hit=document.elementFromPoint(cx,cy);
      return {x:b.x,y:b.y,width:b.width,height:b.height,right:b.right,bottom:b.bottom,
        position:s.position,fontSize:s.fontSize,text:node.textContent.trim().slice(0,180),
        disabled:node.disabled??null,ariaDisabled:node.getAttribute('aria-disabled'),
        centerReceivesPointer:!!hit&&(node===hit||node.contains(hit))};
    };
    const bar=document.querySelector('.rcpt-bar'),sheet=document.querySelector('dialog[open]');
    return {innerWidth,innerHeight,scrollY,rootFont:getComputedStyle(document.documentElement).fontSize,
      documentOverflow:document.documentElement.scrollWidth>document.documentElement.clientWidth,
      bar:box(bar),toolbar:box(document.querySelector('.rcpt-toolbar')),grid:box(document.querySelector('.rcpt-grid')),
      exactShortcut:box(document.querySelector('.rcpt-everything')),orderDetails:box(document.querySelector('.rcpt-order-details summary')),
      checks:[...document.querySelectorAll('.rcpt-tick')].map(node=>({...box(node),checked:node.checked})),
      parts:[...document.querySelectorAll('.rcpt-arrived input')].map(node=>node.checked),
      date:box(document.querySelector('.rcpt-date')),primary:box(document.querySelector('.rcpt-bar .btn-primary')),
      active:box(document.activeElement),sheet:box(sheet),
      sheetBody:box(sheet?.querySelector('.sheet-body')),shellTop:box(document.querySelector('.topbar')),
      shellBottom:box(document.querySelector('.tabbar')),inline:bar?.classList.contains('is-inline')??false};
  });
}

async function shot(review,page,result,suffix) {
  const file=`${result.spec.name}-${suffix}.png`;
  await page.screenshot({path:path.join(review.out,file),fullPage:false,animations:'disabled'});
  result.screenshots.push(file);
}

async function setTextScale(page,{textScale}) {
  if(textScale!==100) await page.evaluate(scale=>{document.documentElement.style.fontSize=`${scale}%`;},textScale);
}

async function checkCase(review,page,result,context) {
  result.pointerFailures=[];
  // A failed pointer operation is retained as evidence. Keyboard fallback only arranges the next
  // diagnostic; it never turns a pointer failure into a pass.
  const click=async(locator,name,fallback='Enter') => {
    try {await locator.click({timeout:1800});return true;}
    catch(error) {
      result.pointerFailures.push({name,error:review.safeText(error.message),metrics:await measure(page)});
      await shot(review,page,result,`blocked-${result.pointerFailures.length}`);
      if(fallback) {await locator.focus();await locator.press(fallback);}
      return false;
    }
  };
  const order=new URLSearchParams(review.config.ready.routes[result.spec.parcel].split('?')[1]).get('order');
  const api='/api/receipt?order='+encodeURIComponent(order);
  const savedBefore=await review.readFixture(context,api);
  const parts=page.locator('.rcpt-arrived input');
  const exact=page.getByRole('button',{name:'Everything arrived as ordered',exact:true});
  assert.equal(await exact.count(),1,'The delivery shortcut was missing or repeated');
  assert(await exact.evaluate(node=>node.closest('.rcpt-page-head')&&!node.closest('details, .rcpt-board, .rcpt-bar')));
  const phoneParcel=result.spec.parcel==='large_receipt'&&result.spec.width===393;
  if(phoneParcel) {
    await page.evaluate(()=>scrollTo(0,0));
    const layout=await measure(page),{exactShortcut,orderDetails,shellTop,shellBottom}=layout;
    assert.equal(layout.rootFont,`${16*result.spec.textScale/100}px`);
    assert(exactShortcut.centerReceivesPointer&&exactShortcut.height>=44,'Shortcut is obscured or too small');
    assert(exactShortcut.y>=shellTop.bottom&&exactShortcut.bottom<=Math.min(orderDetails.y,shellBottom.y),
      'Shortcut must be visible in the header before Order details at first load');
    assert(exactShortcut.x>=0&&exactShortcut.right<=layout.innerWidth&&!layout.documentOverflow);
    result.initialShortcut=exactShortcut;
    await shot(review,page,result,'initial-shortcut');
  }
  await click(exact,'open exact delivery shortcut');
  const bulk=page.getByRole('dialog',{name:'Everything arrived as ordered?',exact:true});
  await click(bulk.getByRole('button',{name:'Cancel',exact:true}),'close exact delivery shortcut');
  assert.equal(await page.locator('.rcpt-tick:checked, .rcpt-arrived input:checked').count(),0);
  if(phoneParcel) {
    assert(await exact.evaluate(node=>node===document.activeElement),'Cancel did not return focus to the shortcut');
    await exact.press('Enter');
    await click(bulk.getByRole('button',{name:'Tick everything',exact:true}),'confirm exact delivery checks');
    await exact.waitFor({state:'hidden'});
    assert.equal(await page.locator('.rcpt-tick:checked').count(),savedBefore.components[0].rows.length);
    assert.equal(await page.getByRole('dialog',{name:'Record this arrival?'}).count(),0);
    assert.deepEqual(await review.readFixture(context,api),savedBefore,'Exact delivery recorded without review');
    result.shortcutCheckedOnly=true;
    await page.reload({waitUntil:'domcontentloaded'});
    await setTextScale(page,result.spec);
    await click(page.getByRole('button',{name:'Start again',exact:true}),'reset the local exact delivery check');
  }
  for(let n=0;n<await parts.count();n++) await click(parts.nth(n),`select arrived part ${n+1}`,'Space');
  const blocker=page.locator('.rcpt-guidance-checks .rcpt-blocker').first();
  assert.deepEqual(await blocker.evaluate(button=>[
    getComputedStyle(button).textDecorationLine,
    getComputedStyle(button, '::after').content,
  ]), ['underline', 'none']);
  if(result.spec.parcel==='split_receipt') {
    assert.equal(await parts.count(),2,'Multipart fixture is missing a part');
    const toolbar=page.locator('.rcpt-toolbar').first();
    await click(toolbar.locator('[data-filter=ticked]'),'filter out unchecked copies');
    await click(exact,'open bulk action with unchecked copies hidden');
    assert(await bulk.getByText('This includes copies hidden by the current filter.',{exact:true}).isVisible());
    await click(bulk.getByRole('button',{name:'Cancel',exact:true}),'cancel bulk action with filtered copies');
    await page.getByRole('button',{name:'Show all',exact:true}).first().press('Enter');
    assert(await toolbar.locator('[data-filter=all]').evaluate(node=>node===document.activeElement),
      'Resetting the empty filter should return focus to All');
    assert.equal(await page.locator('.rcpt-tick:checked').count(),0);
    result.filteredBulkScope=true;
  }
  const first=page.locator('.rcpt-board .rcpt-tick').first();
  await click(first,'first card check','Space');
  assert(await first.isChecked(),'Initial local selection missing');
  if(result.spec.parcel==='split_receipt') {
    const count=await page.locator('.rcpt-board .rcpt-tick').count();
    await click(page.locator('.rcpt-picture-inspect').first(),'inspect copies before split');
    const sheet=page.locator('dialog[open]');
    await click(sheet.getByRole('button',{name:'Split copies',exact:true}),'split one copy locally');
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('.rcpt-board .rcpt-tick').count(),count+1,'Split did not add one working tile');
    assert(await first.isChecked(),'Split lost the original checked part');
    assert(!await page.locator('.rcpt-board .rcpt-tick').nth(1).isChecked(),'Split marked pending copies arrived');
    await click(page.getByRole('button',{name:'Check all remaining copies',exact:true}),'open bulk action after splitting copies');
    const remaining=page.getByRole('dialog',{name:'Check all remaining copies?',exact:true});
    assert(await remaining.getByText('Your split copies and corrections stay as entered.',{exact:true}).isVisible());
    await click(remaining.getByRole('button',{name:'Cancel',exact:true}),'cancel bulk action to leave copies pending');
    assert(!await page.locator('.rcpt-board .rcpt-tick').nth(1).isChecked(),'Cancel checked the pending split copies');
    result.splitBulkScope=true;
    result.splitChecked=true;
  }
  await page.evaluate(()=>scrollTo(0,0));
  result.top=await measure(page);await shot(review,page,result,'top');
  const tools=page.locator('.rcpt-toolbar').first().getByRole('button',{name:'Tools',exact:true});
  let scope=page.locator('.rcpt-toolbar').first();
  if(await tools.isVisible()) {
    await click(tools,'open Tools');
    scope=page.getByRole('dialog',{name:'Tools',exact:true});
    await scope.waitFor({state:'visible'});
    result.tools=await measure(page);await shot(review,page,result,'tools');
  }
  const layout=scope.getByRole('group',{name:'Layout',exact:true});
  await click(layout.getByRole('button',{name:'List',exact:true}),'switch to List');
  assert.equal(await layout.getByRole('button',{name:'List',exact:true}).getAttribute('aria-pressed'),'true');
  assert(await first.isChecked(),'List layout lost the checked copy');
  await click(layout.getByRole('button',{name:'Pictures',exact:true}),'return to Pictures');
  if(await scope.getAttribute('role')==='dialog'||await scope.evaluate(node=>node.tagName==='DIALOG')) {
    await click(scope.getByRole('button',{name:'Done',exact:true}),'close Tools');
  }
  const last=page.locator('.rcpt-grid input[type=checkbox]').last();
  const wasChecked=await last.isChecked();
  await click(last,'last card check','Space');
  assert.equal(await last.isChecked(),!wasChecked,'Last card selection did not change locally');
  result.lastRow=await measure(page);await shot(review,page,result,'last-row');
  await last.press('Tab');
  result.keyboardFocus=await measure(page);
  const a=result.keyboardFocus.active,t=result.keyboardFocus.shellTop,b=result.keyboardFocus.shellBottom;
  const bar=result.keyboardFocus.bar;
  result.focusClear=!!a&&a.y>=Math.max(0,t?.bottom||0)&&a.bottom<=Math.min(innerHeightFor(result),
    b&&b.height?b.y:Infinity,bar?.position==='sticky'?bar.y:Infinity);
  await shot(review,page,result,'focus');
  const when=page.getByRole('combobox',{name:'When it arrived',exact:true});
  await click(when,'arrival date choice',null);
  await when.selectOption('other');
  const date=page.getByRole('textbox',{name:'Arrival date',exact:true});
  // HTML date inputs have no textbox role in Chromium; retain the exact accessible name selector.
  const input=await date.count()?date:page.locator('input[aria-label="Arrival date"]');
  await click(input,'arrival date input',null);
  result.footer=await measure(page);await shot(review,page,result,'footer');
  await when.selectOption('today');
  assert(await first.isChecked(),'Footer controls lost the original local selection');
  const primary=page.locator('.rcpt-bar .btn-primary');
  // Trial performs native scrolling/actionability checks without emitting a click or preview request.
  await primary.click({trial:true,timeout:2500});
  result.primaryPointer=await measure(page);await shot(review,page,result,'primary');
  await when.focus();
  await when.press('Tab');
  assert(await primary.evaluate(node=>node===document.activeElement),'Native Tab did not reach Review arrival');
  result.primaryKeyboard=await measure(page);
  const p=result.primaryKeyboard.primary,pt=result.primaryKeyboard.shellTop,pb=result.primaryKeyboard.shellBottom;
  assert(p.centerReceivesPointer,'Focused Review arrival is covered');
  assert(p.y>=Math.max(0,pt?.bottom||0)&&p.bottom<=Math.min(result.primaryKeyboard.innerHeight,
    pb&&pb.height?pb.y:Infinity),'Focused Review arrival is obscured by shell chrome');
  await shot(review,page,result,'primary-focus');
  // Persisted receipt fields require explicit Resume after reload. Clean-notes preference is
  // intentionally only per page and is not asserted to survive a browser reload.
  await click(page.locator('.rcpt-toolbar').first().locator('[data-filter=ticked]'),'show checked cards');
  const draftBefore=await page.evaluate(()=>Object.entries(localStorage)
    .filter(([key])=>key.startsWith('decklab.receipt:')).map(([key,value])=>[key,JSON.parse(value)]));
  await page.reload({waitUntil:'domcontentloaded'});
  await setTextScale(page,result.spec);
  await page.getByRole('button',{name:'Resume your check',exact:true}).waitFor({state:'visible'});
  await click(page.getByRole('button',{name:'Resume your check',exact:true}),'resume local check after reload');
  assert(await first.isChecked(),'Reload/resume lost the first checked part');
  const draftAfter=await page.evaluate(()=>Object.entries(localStorage)
    .filter(([key])=>key.startsWith('decklab.receipt:')).map(([key,value])=>[key,JSON.parse(value)]));
  assert.deepEqual(draftAfter,draftBefore,'Reload/resume changed persisted checking values');
  assert.equal(await page.locator('.rcpt-toolbar').first().locator('[data-filter=ticked]').getAttribute('aria-pressed'),'true');
  assert.equal(await page.locator('.rcpt-toolbar').first().locator('[data-layout=pictures]').getAttribute('aria-pressed'),'true');
  if(result.spec.parcel==='split_receipt') assert.equal(await page.locator('.rcpt-arrived input:checked').count(),2);
  result.reloadRestoredDraft=true;
  result.resumed=await measure(page);await shot(review,page,result,'resumed');
  assert.deepEqual(await review.readFixture(context,api),savedBefore,'Local checking changed the saved receipt');
  result.savedReceiptUnchanged=true;
  result.localOnly=true;
}

function innerHeightFor(result) {return result.keyboardFocus.innerHeight;}

async function openReceipt(review, page, spec) {
  const target=review.config.ready.routes[spec.parcel];
  await page.goto(review.pageUrl('/#/shopping?view=orders',spec.theme),{waitUntil:'domcontentloaded'});
  await setTextScale(page,spec);
  const href=target.slice(target.indexOf('#'));
  const link=page.locator(`a.shop-receive[href="${href}"]`);
  await link.waitFor({state:'visible'});
  await link.scrollIntoViewIfNeeded();
  const layout=await link.evaluate(node=>{
    const {left,right,height}=node.getBoundingClientRect();
    return {left,right,height,viewport:document.documentElement.clientWidth,
      open:node.parentNode.querySelector('details').open};
  });
  assert(!layout.open,'Receive needed an expanded order');
  assert(layout.height>=44&&layout.left>=0&&layout.right<=layout.viewport,'Receive left the viewport or lost its touch target');
  await link.click();
  await page.waitForURL(url=>url.hash===href);
  return layout;
}

run('receipt-layout',async review => {
  const specs=matrix(review.options.smoke);review.report.results=[];review.report.expected_captures=specs.length;
  review.report.scope='Direct Receive from a collapsed order, receipt layout/date controls, first/last card selection, native Tab clearance, explicit reload/resume and larger/multipart parcels. CSS root-font stress and short landscape are synthetic. All checks are local.';
  for(const spec of specs) {
    let context,page;const result={spec,status:'failed',page_errors:[],http_errors:[],screenshots:[]};
    try {
      review.select();context=await review.context(spec);page=await context.newPage();
      review.observe(page,result.page_errors,result.http_errors);
      result.receiveLink=await openReceipt(review,page,spec);
      await page.waitForSelector('.rcpt-grid');await page.evaluate(()=>document.fonts.ready);
      await page.waitForTimeout(250);
      await checkCase(review,page,result,context);
      assert.equal(result.pointerFailures.length,0,'Receipt controls could not receive pointer input');
      assert(result.focusClear,'Last-row Tab focus is obscured by page chrome');
      assert.equal(result.page_errors.length,0,'Uncaught page error');
      assert(!result.http_errors.some(e=>e.category==='unexpected_http_error'),'Unexpected fixture HTTP error');
      for(const key of ['top','tools','lastRow','keyboardFocus','footer','primaryPointer','primaryKeyboard','resumed']) {
        if(result[key]) assert(!result[key].documentOverflow,`Document overflow at ${key}`);
      }
      result.status='captured';
    } catch(error) {
      result.error=review.safeText(error.message);
      if(page&&!page.isClosed()) try {result.failureMetrics=await measure(page);await shot(review,page,result,'failed');} catch(_) {}
    } finally {if(context) await context.close();review.report.results.push(result);review.save();}
    console.log(JSON.stringify({id:spec.name,status:result.status}));review.checkCancelled();
  }
  assert.equal(review.report.results.filter(r=>r.status!=='captured').length,0,'Receipt qualification failed');
});
