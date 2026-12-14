"""Local physical-box observations and guarded date saves over fixture APIs only."""
import unittest

from decklab.tests import test_assembly_takeapart_ui as take_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js is not installed")
class BoxCheckUiTests(unittest.TestCase):
    def run_js(self, scenario):
        take_ui.AssemblyTakeApartUiTests.run_js(self, r'''
          const boxMeta=extra=>({expect:'b'.repeat(64),recipe_sha256:'d'.repeat(64),checked_on:null,editable:true,why_not:null,...extra});
          const boxPlan=(physical=contents(),meta=boxMeta())=>{const data=takePlan(physical);data.decks[0].box_check=meta;
            data.cards['Recorded Elf']={...alpha,name:'Recorded Elf',img_small:'/img/intended-printing',finish:'foil'};
            data.box_check_cards={'Recorded Elf':{...alpha,name:'Recorded Elf',img_small:'/img/name-only-art'},
              'Missing spell':{...alpha,name:'Missing spell',img_small:'/img/represented-spell'}};return data;};
          const mountBox=async(physical=contents(),meta=boxMeta())=>{reset();state.may=null;mockApi(()=>{throw Error('Unexpected fixture request');});const data=boxPlan(physical,meta);
            const view=drawAssembly(data,routeToken);await settle();return{data,view,button:view.results.querySelector('.pack-box-check')};};
          const openBox=async(physical=contents(),meta=boxMeta())=>{
            reset();state.may=null;mockApi(()=>{throw Error('Unexpected fixture request');});
            const data=boxPlan(physical,meta);
            location.hash=boxCheckAddress('casual/a',true);
            const root=el('div',{class:'box-check-page'});main.append(root);
            const view={token:routeToken,hash:location.hash,profile:state.profile?.id,root,data,
              selected:[{id:'casual/a',version:'target'}]};
            const body=el('div'),progress=el('span'),bar=actionBar({status:progress});
            bar.node.classList.add('box-check-bar');root.append(body,bar.node);
            const foot=bar.node.querySelector('.actions');
            let closed=false,reloads=0;
            const close=()=>{closed=true;root.remove();location.hash=deckHref('casual/a');};
            const check=packReviewBoxCheck(view,data.decks[0],{body,foot,progress,close,reload:()=>{reloads++;}});
            const sheet={body,foot,dialog:root,close,get closed(){return closed||!root.isConnected;},get reloads(){return reloads;},check};
            return{data,view,sheet,page:root,check};
          };
          const nums=sheet=>sheet.body.querySelectorAll('input').filter(input=>input.getAttribute('type')==='number'
            && !input.closest('.box-check-printing'));
          const found=(sheet,index,value)=>{const input=nums(sheet)[index];input.value=value;input.fire('input');return input;};
          const reviewButton=sheet=>button(sheet.dialog,'Review count')||button(sheet.dialog,'Review scan findings');
          const dateButton=sheet=>button(sheet.dialog,'Accept & save check date');
          const allFound=sheet=>button(sheet.body,'Unentered counts match').click();
          const reviewed=sheet=>{allFound(sheet);reviewButton(sheet).click();return sheet;};
          const observed=()=>[{section:'Commander',row:0,quantity:1},{section:'Companion',row:0,quantity:1},
            {section:'Deck',row:0,quantity:2},{section:'Deck',row:1,quantity:20},{section:'Deck',row:2,quantity:1},
            {section:'Deck',row:3,quantity:1},{section:'Sideboard',row:0,quantity:3}];
          const boxAnswer=extra=>({saved:true,id:'casual/a',revision:1,sha256:'c'.repeat(64),recipe_sha256:'d'.repeat(64),
            checked_on:'2026-10-27',missing:[],extra:[],expected_cards:29,found_cards:29,...extra});
          const extraInput=(sheet,label)=>sheet.body.querySelectorAll('input').filter(input=>input.getAttribute('aria-label')===label).at(-1);
          const extraCard=(sheet,name='Mountain',quantity='2',section='Sideboard')=>{
            button(sheet.body,'Add extra card').click();const named=extraInput(sheet,'Extra card exact canonical name');
            named.value=name;named.fire('input');const input=extraInput(sheet,'Extra physical quantity');input.value=quantity;input.fire('input');
            const choice=sheet.body.querySelectorAll('select').at(-1);choice.value=section;choice.fire('change');return{named,input,choice};
          };
          const openBoxScan=async(meta={},physical=contents({sections:{Deck:[real('Recorded Elf',2),real('Forest',1,true)],
            Sideboard:[real('Recorded Elf',1)]},card_count:4}),direct=false)=>{
            reset();state.may=null;
            const data=boxPlan(physical,boxMeta({scan:{available:false},...meta}));
            load=(path,token,draw)=>{
              assert.equal(path,'/api/deck/box-check?id=casual%2Fa');
              assert.equal(token,routeToken);draw(data);
            };
            const oldApi=api;
            api=async path=>{
              const prefix='/api/printings?name=';
              if(!path.startsWith(prefix))return oldApi(path);
              return {name:decodeURIComponent(path.slice(prefix.length)),
                printings:[{set:'fdn',collector_number:'1',finishes:['nonfoil']}]};
            };
            location.hash=boxCheckAddress('casual/a',true,direct);
            showBoxReview('casual/a',routeToken);await settle();
            const page=main.querySelector('.box-check-page');
            if (!direct) page.querySelectorAll('details').find(group=>
              group.querySelector('summary')?.textContent==='Scan box by section').open=true;
            return page;
          };
          const countScan=async(page,section,names)=>{
            button(page,'Scan '+section).click();
            const dialog=document.querySelectorAll('dialog[open]').at(-1);
            const field=dialog.querySelector('input[placeholder]');
            for(const name of names){
              field.value=name;field.fire('input');button(dialog,'Find card').click();await settle();
              button(dialog,name).click();
            }
            button(dialog,'Finish audit').click();
            return dialog;
          };
          const differenceRow=(page,section,name)=>{
            const matches=page.querySelectorAll('fieldset').filter(row=>row.querySelector('legend')?.textContent===name
              && row.querySelector('.audit-difference-detail')?.textContent.includes(section));
            assert.equal(matches.length,1,'One decision for '+section+' / '+name);
            return matches[0];
          };
          const selectCount=(page,section,name,value)=>{
            const radio=differenceRow(page,section,name).querySelectorAll('input').find(input=>input.value===value);
            assert(radio && !radio.disabled,'Available '+value+' choice for '+name);
            radio.checked=true;radio.fire('change');
          };
          const resolveAll=(root,value)=>{
            const fields=root.querySelectorAll('.audit-difference');
            assert(fields.length>0,'Differences to resolve');
            for(const field of fields){
              const radio=field.querySelectorAll('input').find(input=>input.value===value);
              assert(radio&&!radio.disabled);radio.checked=true;radio.fire('change');
            }
          };
          const carryPrintingScan=async(page,section,photos)=>{
            let scan;
            const start=startCardAudit;
            globalThis.startCardAudit=target=>{scan=start(target);return scan;};
            try { button(page,'Scan '+section).click(); } finally { globalThis.startCardAudit=start; }
            for(const [name,printing] of photos){
              const read={name,name_exact:true,sets:printing?[printing.set.toUpperCase()]:[],
                numbers:printing?[printing.collector_number]:[],foil:printing?.finish==='foil'};
              const proposal={name,...printing,finishes:printing?[printing.finish]:[],how:printing?'name and number':'name'};
              assert.equal(drawScanResult(scan,{read,proposals:[proposal]}),'added');
            }
            button(scan.sheet.dialog,'Finish audit').click();
            button(scan.sheet.dialog,'Use this count').click();await settle();
          };
          const scanMove=async(page,extras=[])=>{
            const mainScan=await countScan(page,'Main deck',['Recorded Elf','Forest']);
            assert(mainScan.textContent.includes('Missing (1)'));
            button(mainScan,'Use this count').click();await settle();
            const sideScan=await countScan(page,'Sideboard',['Recorded Elf','Recorded Elf',...extras]);
            assert(sideScan.textContent.includes(`Extra (${1+extras.length})`));
            button(sideScan,'Use this count').click();await settle();
            button(page,'Review scan findings').click();
            assert(differenceRow(page,'Main deck','Recorded Elf'));
            assert(differenceRow(page,'Sideboard','Recorded Elf'));
          };
        ''' + scenario)

    def test_box_scan_shortcut_starts_its_main_deck_audit_on_entry(self):
        self.run_js(r'''
          let scan;
          const start = startCardAudit;
          globalThis.startCardAudit = target => { scan = start(target); return scan; };
          await openBoxScan({}, undefined, true);
          assert(scan && scan.cameraSession.active === scan);
          assert.equal(scan.audit.mode, 'deck');
          assert.equal(scan.audit.title, 'Scan Main deck');
          assert.equal(scan.audit.space, 'home');
          assert.equal(scan.modeButtons.querySelector('[data-scan-mode="audit"]').getAttribute('aria-pressed'), 'true');
          assert.equal(document.querySelectorAll('dialog[open]').length, 1);
          assert(!scan.sheet.dialog.querySelector('.scan-target-panel'), 'A known deck bypasses the target picker');
        ''')

    def test_camera_picker_scans_the_selected_section_of_an_owned_built_box(self):
        self.run_js(r'''
          reset(); state.may = {spaces:[], audit_spaces:['home']};
          const host = el('div'), reads = [], picked = [];
          main.append(host);
          const data = boxPlan(contents({sections:{Deck:[real('Forest',1,true)],Sideboard:[real('Packed sideboard card',3)]},card_count:4}),
            boxMeta({scan:{available:false}}));
          const deck = {id:'casual/a', kind:'casual', status:'built', title:'Home box', space:'home'};
          data.decks[0].title = deck.title;
          api = async path => {
            reads.push(path);
            if (path === '/api/decks') return {decks:[deck, {...deck, status:'idea', id:'casual/idea', title:'Idea'},
              {...deck, id:'user2/casual/box', space:'user2', title:'Other collection'}]};
            assert.equal(path, '/api/deck/box-check?id=casual%2Fa');
            return data;
          };
          apiWrite = () => { throw Error('Choosing a box must not save it'); };
          drawScannerAuditTargets(host,{space:'home',current:() => true,choose:item => picked.push(item),cancel(){}});
          host.querySelector('button[aria-label="Deck box"]').click(); await settle();
          assert(!host.textContent.includes('Idea') && !host.textContent.includes('Other collection'));
          host.querySelector('button[aria-label="Home box"]').click(); await settle();
          assert.equal(picked.length,0);
          const side = host.querySelector('button[aria-label="Sideboard"]');
          assert(side.textContent.includes('3 expected'));
          side.click();
          same(reads, ['/api/decks','/api/deck/box-check?id=casual%2Fa']);
          assert.equal(picked.length,1); assert(picked[0].label.includes('Sideboard'));
          const scan = picked[0].open(), dialog = scan.sheet.dialog, writes = [];
          assert.equal(scan.audit.mode,'deck');
          same(scan.audit.rows.map(row => [row.name,row.quantity]), [['Packed sideboard card',3]]);
          for (let i=0; i<2; i++) addScanCard(scan,{name:'Packed sideboard card'});
          button(dialog,'Finish audit').click();
          button(dialog,'Use this count').click(); await settle();
          assert.equal(document.querySelectorAll('dialog[open]').length,1);
          const box = scan.cameraSession.active.sheet;
          same(nums(box).map(input=>input.value),['','2']);
          found(box,0,'1');
          button(dialog,'Review scan findings').click();
          selectCount(dialog,'Sideboard','Packed sideboard card','current');
          apiWrite = async (path,body) => { writes.push([path,body]); return boxAnswer({expected_cards:4,found_cards:4}); };
          button(dialog,'Accept & save check date').click(); await settle();
          assert.equal(writes.length,1); assert.equal(writes[0][0],'/api/deck/box-check');
          assert.equal(writes[0][1].expect,data.decks[0].box_check.expect);
          same(writes[0][1].rows,[{section:'Deck',row:0,quantity:1},{section:'Sideboard',row:0,quantity:3}]);
          assert(button(dialog,'Done'));
        ''')

    def test_camera_box_review_waits_for_a_corrected_box_save_before_dismissal(self):
        self.run_js(r'''
          reset(); state.may = {spaces:[], audit_spaces:['home']};
          const data = boxPlan(contents({sections:{Deck:[real('Forest',2,true)]},card_count:2}),
            boxMeta({scan:{available:false}})), deck = data.decks[0];
          const scan = scannerBoxTarget(data, deck, packBoxCheckEvidence(deck), 'Deck', () => true).open();
          addScanCard(scan, {name:'Forest'});
          button(scan.sheet.foot,'Finish audit').click();
          button(scan.sheet.foot,'Use this count').click();
          const box = scan.cameraSession.active, {sheet} = box;
          button(sheet.foot,'Review scan findings').click();
          selectCount(sheet.body,'Main deck','Forest','scanned');
          const preview = {id:deck.id, recipe_sha256:deck.box_check.recipe_sha256, result_sha256:'e'.repeat(64),
            preview:true,version:'owned',card_count:1,sections:{Deck:[real('Forest',1,true)]},
            freed:[],held:[],tokens:{cards:[]}};
          let finish;
          apiWrite = async (_path,body) => body.confirm ? new Promise(resolve => { finish = resolve; }) : preview;
          button(sheet.foot,'Preview corrected box').click(); await settle();
          button(sheet.foot,'Save corrected box').click(); await settle();
          assert(finish);
          sheet.dismiss();
          assert(box.busy && !sheet.closed && !sheet.confirmingDiscard());
          finish({...preview,saved:true,sha256:'c'.repeat(64),checked_on:'2026-10-27'}); await settle();
          assert(!box.busy && button(sheet.foot,'Done'));
        ''')

    def test_every_recorded_section_basic_and_installed_marker_starts_unreviewed(self):
        self.run_js(r'''
          const {sheet}=await openBox();assert.equal(localChecks(sheet).length,7);assert(localChecks(sheet).every(input=>!input.checked));
          same(nums(sheet).map(input=>input.value),['','','','','','','']);assert(reviewButton(sheet).disabled);
          for(const words of ['Commander','Companion','Main deck','Sideboard','Recorded commander','Recorded companion','Recorded Elf','Forest',
            'Named physical marker (marked for Represented spell)','Unnamed physical placeholder (marked for Missing spell)','Packed sideboard card',
            'Tick a card when every copy matches','Unentered counts match'])assert(sheet.body.textContent.includes(words),words);
          assert(!sheet.body.textContent.includes('2 x Alpha'));assert(!dateButton(sheet));
        ''')

    def test_art_uses_only_separate_name_map_and_anonymous_marker_has_no_intended_target_art(self):
        self.run_js(r'''
          const {sheet}=await openBox(),images=sheet.body.querySelectorAll('img');
          assert.equal(images.length,0);
          const rows=sheet.body.querySelectorAll('.box-check-row');assert.equal(rows.length,7);
          assert(rows.every(row=>!(row.getAttribute('class')||'').includes('is-foil')));
          assert(rows[5].textContent.includes('Unnamed physical placeholder'));
          // Unentered counts match fills only blank inputs and leaves already-entered counts intact.
          found(sheet,2,'1');
          button(sheet.body,'Unentered counts match').click();
          same(nums(sheet).map(i=>i.value),['1','1','1','20','1','1','3']);
          assert(button(sheet.body,'Unentered counts match').disabled);
          // Add extra card attaches a datalist populated from /api/cards/search.
          const searches=[];
          api=async path=>{searches.push(path);return {cards:[{name:'Mountain'},{name:'Mountain Valley'}]};};
          const extra=extraCard(sheet,'Mo','1','Sideboard');
          const listId=extra.named.getAttribute('list');assert(listId);
          flushTimers();await settle();
          same(searches,['/api/cards/search?q=Mo&limit=8']);
          same(sheet.body.querySelector('#'+listId).querySelectorAll('option').map(o=>o.value),['Mountain','Mountain Valley']);
        ''')

    def test_ticks_fill_full_quantity_and_untick_returns_to_unreviewed_zero_is_explicit(self):
        self.run_js(r'''
          const {sheet}=await openBox();localChecks(sheet)[3].checked=true;localChecks(sheet)[3].fire('change');assert.equal(nums(sheet)[3].value,'20');
          localChecks(sheet)[3].checked=false;localChecks(sheet)[3].fire('change');assert.equal(nums(sheet)[3].value,'');
          allFound(sheet);assert(!reviewButton(sheet).disabled);found(sheet,3,'0');assert(!localChecks(sheet)[3].checked);
          assert(!reviewButton(sheet).disabled);found(sheet,3,'21');assert(!localChecks(sheet)[3].checked);assert(!reviewButton(sheet).disabled);
          found(sheet,3,'20');assert(localChecks(sheet)[3].checked);found(sheet,3,'');assert(!localChecks(sheet)[3].checked);
          assert(reviewButton(sheet).disabled);
        ''')

    def test_local_counts_cancel_and_reopen_make_no_requests_or_saved_packing_ticks(self):
        self.run_js(r'''
          const {sheet}=await openBox();const calls=[];apiWrite=async(path,body)=>{calls.push([path,body]);throw Error('Local counts must not write');};
          allFound(sheet);found(sheet,2,'1');extraCard(sheet);
          assert(button(sheet.body,'Remove extra').getAttribute('class').includes('btn-sm'));
          button(sheet.dialog,'Decline audit').click();
          const confirm=document.querySelectorAll('dialog[open]').at(-1);
          assert(confirm.classList.contains('sheet-confirm'));
          button(confirm,'Return to review').click();assert(!sheet.closed);
          button(sheet.dialog,'Decline audit').click();
          button(document.querySelectorAll('dialog[open]').at(-1),'Decline and discard').click();
          assert(sheet.closed);assert.equal(calls.length,0);
          const reopened=await openBox();const fresh=reopened.sheet;assert(fresh!==sheet);
          assert(nums(fresh).every(input=>input.value===''));assert.equal(localChecks(fresh).length,7);assert.equal(calls.length,0);
        ''')

    def test_deck_review_loads_the_box_count_without_the_packing_checklist_or_modal(self):
        self.run_js(r'''
          reset();state.profile={id:'user1',space:'home',role:'member'};
          state.may={spaces:[],deck_spaces:[],audit_spaces:['home']};
          assert(!canPackCollection());assert(canAuditCollection());
          let reads=0;
          load=(path,token,draw)=>{
            assert.equal(path,'/api/deck/box-check?id=casual%2Fa');
            assert.equal(token,routeToken);reads++;
            draw(boxPlan());
          };
          location.hash=boxCheckAddress('casual/a',true);
          showBoxReview('casual/a',routeToken);await settle();
          assert.equal(reads,1);assert.equal(assemblySheets.size,0);
          const page=main.querySelector('.box-check-page');
          assert.equal(page.querySelectorAll('.box-check-row').length,7);
          for(const row of page.querySelectorAll('.box-check-row')) {
            const group=row.closest('.box-check-section');
            assert(group.matches('.panel'));
            assert(group.querySelector('h2').textContent);
          }
          assert(page.textContent.includes('Recorded Elf'));assert(button(page,'Review count').disabled);
          assert(!main.querySelector('.pack-choose'));
          button(page,'Decline audit').click();assert.equal(location.hash,deckHref('casual/a'));

          state.profile={id:'user2',space:'user2'};
          state.may={spaces:['user2'],see_inventory:['home','user2']};
          showBoxReview('casual/a',routeToken);
          assert.equal(reads,1);
          assert(!main.querySelector('.box-check-page'));
          assert(main.textContent.includes('your own collection'));
        ''')

    def test_renamed_box_link_reviews_and_saves_the_current_deck(self):
        self.run_js(r'''
          reset();state.may=null;
          const oldId='casual/old-name',data=boxPlan();
          data.selections=[{id:'casual/a',version:'target'}];
          load=(path,token,draw)=>{
            assert.equal(path,'/api/deck/box-check?id=casual%2Fold-name');
            draw(data);
          };
          const calls=[];
          apiWrite=async(path,body)=>{calls.push([path,body.id]);return boxAnswer();};
          location.hash=boxCheckAddress(oldId,true);
          showBoxReview(oldId,routeToken);await settle();
          const page={body:main.querySelector('.box-check-page')};
          assert(page.body.querySelectorAll('.box-check-row').length);
          allFound(page);button(page.body,'Review count').click();button(page.body,'Accept & save check date').click();await settle();
          same(calls,[['/api/deck/box-check','casual/a']]);
          button(page.body,'Done').click();assert.equal(location.hash,deckHref('casual/a'));
        ''')

    def test_all_current_choices_keep_the_recorded_sections_and_save_one_check(self):
        self.run_js(r'''
          const page=await openBoxScan(),calls=[];
          apiWrite=async(path,body)=>{
            calls.push([path,body]);return boxAnswer({expected_cards:4,found_cards:4});
          };
          await scanMove(page);
          assert.equal(calls.length,0);
          assert(page.textContent.includes('Choose a count for each difference'));
          assert(!button(page,'Accept & save check date'));
          assert(!button(page,'Preview corrected box'));
          selectCount(page,'Main deck','Recorded Elf','current');
          assert(!button(page,'Accept & save check date'));
          selectCount(page,'Sideboard','Recorded Elf','current');
          assert.equal(calls.length,0);
          const fixed=button(page,'Accept & save check date');
          fixed.click();await settle();fixed.click();
          same(calls,[['/api/deck/box-check',{id:'casual/a',expect:'b'.repeat(64),recipe_sha256:'d'.repeat(64),
            rows:[{section:'Deck',row:0,quantity:2},{section:'Deck',row:1,quantity:1},
              {section:'Sideboard',row:0,quantity:1}],extras:[]}]]);
          assert(page.textContent.includes('2026-10-27'));
          assert(button(page,'Done'));
        ''')

    def test_misplaced_copies_are_used_once_and_a_named_marker_keeps_its_role(self):
        self.run_js(r'''
          const row=(section,quantity,kind='card')=>({section,quantity,name:'Forest',kind,for:'Opt'});
          const moves=boxCheckMoveList({missing:[row('Deck',3),row('Commander',1),row('Deck',1,'marker')],
            extra:[row('Sideboard',2),row('Companion',1),row('Commander',2,'marker')]});
          same(moves.querySelectorAll('li').map(item=>item.textContent),[
            'Move 2 × Forest from Sideboard to Main deck.',
            'Move 1 × Forest from Companion to Main deck.',
            'Find 1 × Forest for Commander.',
            'Find 1 × Forest (marked for Opt) for Main deck.',
            'Take 2 × Forest (marked for Opt) out of Commander.'
          ]);
        ''')

    def test_rejected_physical_fix_keeps_original_scanned_rows_available_for_review(self):
        self.run_js(r'''
          const page=await openBoxScan(),writes=[];
          apiWrite=async(path,body)=>{writes.push([path,body]);throw new ApiError(400,'Check the card');};
          await scanMove(page,['Opt']);
          for(const [section,name] of [['Main deck','Recorded Elf'],['Sideboard','Recorded Elf'],['Sideboard','Opt']])
            selectCount(page,section,name,'current');
          button(page,'Accept & save check date').click();await settle();
          assert.equal(writes.length,1);same(writes[0][1].extras,[]);
          button(page,'Review scan findings').click();
          assert(differenceRow(page,'Main deck','Recorded Elf'));
          assert(differenceRow(page,'Sideboard','Recorded Elf'));
          assert(differenceRow(page,'Sideboard','Opt'));
        ''')

    def test_box_scan_confirms_only_observed_printings_with_the_existing_box_check_save(self):
        self.run_js(r'''
          const elf = 'Recorded Elf';
          const foundPrinting = (set, collector_number) => ({set, collector_number, finish:'nonfoil'});
          const fdn = foundPrinting('fdn','227'), m19 = foundPrinting('m19','314');
          const fdnFoil = {...fdn,finish:'foil'}, fdnFinishes = ['nonfoil','foil'];
          const offers = {[elf]:{held:3,recorded:1,options:[
            {...fdn,label:'FDN 227',set_name:'Foundations',free:3,recorded:1},
            {...fdnFoil,label:'FDN 227 foil',set_name:'Foundations',free:3,recorded:0},
            {...m19,label:'M19 314',set_name:'Core Set 2019',free:3,recorded:0},
          ]}};
          const photo = (name, printing, exact=false, finishes=['nonfoil']) => ({
            ok:true,space:'home',read:{name,name_exact:true,sets:exact?[printing.set.toUpperCase()]:[],
              numbers:exact?[printing.collector_number]:[],foil:printing.finish==='foil'},
            proposals:[{name,...printing,finishes,how:exact?'name and number':'name'}],
          });
          const page = await openBoxScan({scan:{available:true},printings:offers});
          colScanShrink = async () => 'QUJD';
          const replies = [photo(elf,m19,true),photo(elf,fdn,true,fdnFinishes),photo('Forest',fdn),
            photo(elf,fdnFoil,true,fdnFinishes),photo(elf,m19,true)];
          const writes = [];
          apiWrite = async (path,body) => {
            if (path === '/api/collection/scan') return replies.shift();
            writes.push([path,body]);
            return boxAnswer({expected_cards:4,found_cards:4,printings_changed:true});
          };
          let scan;
          const start = startCardAudit;
          globalThis.startCardAudit = target => { scan=start(target); return scan; };
          const scanSection = async (section,count) => {
            button(page,'Scan '+section).click();
            for (let i=0;i<count;i++) assert.equal(await scanPhoto(scan,{}),'added');
            button(scan.sheet.dialog,'Finish audit').click();
            button(scan.sheet.dialog,'Use this count').click();
            await settle();
          };
          await scanSection('Main deck',3);
          await scanSection('Sideboard',1);
          await scanSection('Sideboard',1);
          same(replies,[]);
          same(writes,[]);
          const printingCount = printing => page.querySelector(`[aria-label="${elf}: copies of ${printing} in the box"]`);
          assert.equal(printingCount('M19 314').value,'0');
          assert.equal(printingCount('FDN 227').value,'1');
          assert(page.textContent.includes('Review scanned printings'));
          assert(page.textContent.includes('FDN 227 · finish to check'));
          button(page,'Use scanned printings').click();
          assert.equal(printingCount('M19 314').value,'2');
          assert.equal(printingCount('FDN 227').value,'0');
          assert.equal(printingCount('FDN 227 foil').value,'0');
          same(writes,[]);
          button(page,'Review scan findings').click();
          assert(differenceRow(page,'Printings in box',elf).textContent.includes('M19 314'));
          selectCount(page,'Printings in box',elf,'scanned');
          button(page,'Save printings and check date').click();await settle();
          assert.equal(writes.length,1);
          assert.equal(writes[0][0],'/api/deck/box-check');
          same(writes[0][1].printings,{[elf]:[{...m19,quantity:2}]});
          assert(button(page,'Done'));
        ''')

    def test_same_count_rescan_discards_an_old_scan_choice_and_keeps_manual_choices(self):
        self.run_js(r'''
          const elf='Recorded Elf', opt='Opt';
          const fdn={set:'fdn',collector_number:'227',finish:'nonfoil'};
          const m19={set:'m19',collector_number:'314',finish:'nonfoil'};
          const clb={set:'clb',collector_number:'827',finish:'nonfoil'};
          const xln={set:'xln',collector_number:'65',finish:'nonfoil'};
          const dom={set:'dom',collector_number:'60',finish:'nonfoil'};
          const offer=(...options)=>({held:1,recorded:0,options:options.map(p=>({...p,
            label:p.set.toUpperCase()+' '+p.collector_number,set_name:'Fixture set',free:1,recorded:0}))});
          const page=await openBoxScan({scan:{available:true},printings:{[elf]:offer(fdn,m19,clb),[opt]:offer(xln,dom)}},
            contents({sections:{Deck:[real(elf,1),real(opt,1)]},card_count:2}));
          await carryPrintingScan(page,'Main deck',[[elf,fdn],[opt]]);
          for(const [name,index] of [[elf,'2'],[opt,'1']]){
            const manual=page.querySelector(`[aria-label="${name}: which printing is in the box"]`);
            manual.value=index;manual.fire('change');
          }
          button(page,'Use scanned printings').click();
          await carryPrintingScan(page,'Main deck',[[elf,m19],[opt]]);

          const writes=[];
          apiWrite=async(path,body)=>{
            writes.push([path,body]);return boxAnswer({expected_cards:2,found_cards:2,printings_changed:true});
          };
          button(page,'Review scan findings').click();
          selectCount(page,'Printings in box',elf,'scanned');
          selectCount(page,'Printings in box',opt,'scanned');
          button(page,'Save printings and check date').click();await settle();
          assert.equal(writes.length,1);
          assert.equal(writes[0][0],'/api/deck/box-check');
          same(writes[0][1].printings,{[elf]:[{...clb,quantity:1}],[opt]:[{...dom,quantity:1}]});
        ''')

    def test_focused_count_can_pause_with_explicit_zero_blank_rows_and_an_unfinished_extra(self):
        self.run_js(r'''
          const page=await openBoxScan(), calls=[];
          apiWrite=async(path,body)=>{calls.push([path,body]);throw Error('Pausing must not write');};
          const counts=root=>root.querySelectorAll('.box-check-row').map(row=>row.querySelector('input[type="number"]'));
          const status=root=>root.querySelector('.action-bar-status');
          assert.equal(status(page).textContent,'0 of 3 entries counted');
          const [first]=counts(page); first.value='0';first.fire('input');
          extraCard({body:page},'','1','Sideboard');
          assert.equal(status(page).textContent,'1 of 3 entries counted');
          assert(button(page,'Review count').disabled);
          button(page,'Pause count').click();
          main.replaceChildren();location.hash=boxCheckAddress('casual/a',true);showBoxReview('casual/a',routeToken);await settle();
          const resumed=main.querySelector('.box-check-page');
          same(counts(resumed).map(input=>input.value),['0','','']);
          assert.equal(extraInput({body:resumed},'Extra physical quantity').value,'1');
          assert.equal(resumed.querySelector('select').value,'Sideboard');
          assert(resumed.textContent.includes('Your paused count is ready to continue.'));
          assert.equal(status(resumed).textContent,'1 of 3 entries counted');
          assert(button(resumed,'Review count').disabled);
          assert.equal(calls.length,0);
        ''')

    def test_pausing_two_focused_boxes_in_the_same_tab_keeps_both_counts(self):
        self.run_js(r'''
          reset();state.may=null;
          const open=async id=>{
            const data=boxPlan();data.decks[0].id=id;data.selections=[{id,version:'target'}];
            load=(path,token,draw)=>{clear(main);draw(data);};
            location.hash=boxCheckAddress(id,true);showBoxReview(id,routeToken);await settle();
            return {body:main.querySelector('.box-check-page')};
          };
          const a=await open('casual/a');found(a,0,'0');button(a.body,'Pause count').click();
          const b=await open('casual/b');found(b,0,'2');button(b.body,'Pause count').click();
          const first=await open('casual/a');assert.equal(nums(first)[0].value,'0');
          button(first.body,'Decline audit').click();
          button(document.querySelectorAll('dialog[open]').at(-1),'Decline and discard').click();
          assert(!pausedBoxChecks.has('casual/a'));
          const second=await open('casual/b');assert.equal(nums(second)[0].value,'2');
        ''')

    def test_reload_after_a_save_conflict_keeps_the_count_for_the_same_physical_box(self):
        self.run_js(r'''
          reset();state.may=null;
          let expect='b'.repeat(64), resumeKey='f'.repeat(64), opened=[];
          const id='casual/a';location.hash=boxCheckAddress(id,true);
          load=(path,token,draw)=>{
            clear(main);draw(boxPlan(contents({sha256:expect}),boxMeta({expect,resume_key:resumeKey})));
            opened.push({body:main.querySelector('.box-check-page')});
          };
          showBoxReview(id,routeToken);let page=opened.at(-1);
          allFound(page);found(page,3,'19');extraCard(page);
          button(page.body,'Review count').click();const writes=[];
          apiWrite=async(path,body)=>{writes.push({path,body});throw new ApiError(409,'The deck changed.',{});};
          resolveAll(page.body,'current');
          button(page.body,'Accept & save check date').click();await settle();
          assert.equal(writes.length,1);assert(!button(page.body,'Accept & save check date'));
          expect='c'.repeat(64);button(page.body,'Reload box').click();await settle();page=opened.at(-1);
          assert.equal(writes.length,1,'Reload never retries the write');
          assert(page.body.textContent.includes('The packed checklist still matches'));
          button(page.body,'Back to counts').click();assert.equal(nums(page)[3].value,'19');
          assert.equal(extraInput(page,'Extra card exact canonical name').value,'Mountain');
          button(page.body,'Review count').click();assert(!button(page.body,'Accept & save check date'));
          resolveAll(page.body,'current');button(page.body,'Accept & save check date').click();await settle();
          assert.equal(writes.length,2);assert.equal(writes[1].body.expect,expect);
          resumeKey='e'.repeat(64);button(page.body,'Reload box').click();await settle();page=opened.at(-1);
          assert(page.body.textContent.includes('The box changed since your saved count'));
          assert(nums(page).every(input=>input.value===''));assert(button(page.body,'Review count').disabled);
        ''')

    def test_box_scan_can_keep_the_observed_sections_and_explicitly_correct_the_record(self):
        self.run_js(r'''
          const page=await openBoxScan(),calls=[];
          apiWrite=async(path,body)=>{
            calls.push([path,structuredClone(body)]);
            const result={id:'casual/a',recipe_sha256:'d'.repeat(64),result_sha256:'e'.repeat(64),
              freed:[],held:[],missing:[],extra:[]};
            if(body.confirm)return{...result,saved:true,revision:2,sha256:'c'.repeat(64),checked_on:'2026-10-27'};
            return {...result,preview:true,version:'owned',card_count:5,pool_unknown:false,
              sections:{Deck:[real('Recorded Elf',1),real('Forest',1,true)],Sideboard:[real('Recorded Elf',2),real('Opt',1)]},
              tokens:{recorded:false,cards:[],no_longer_made:[],newly_made:[]}};
          };
          await scanMove(page,['Opt']);
          assert.equal(calls.length,0);
          for(const [section,name] of [['Main deck','Recorded Elf'],['Sideboard','Recorded Elf'],['Sideboard','Opt']])
            selectCount(page,section,name,'scanned');
          button(page,'Preview corrected box').click();await settle();
          const payload={id:'casual/a',expect:'b'.repeat(64),recipe_sha256:'d'.repeat(64),
            rows:[{section:'Deck',row:0,quantity:1},{section:'Deck',row:1,quantity:1},
              {section:'Sideboard',row:0,quantity:2}],extras:[{section:'Sideboard',name:'Opt',quantity:1}]};
          same(calls,[['/api/deck/box-repair',payload]]);
          button(page,'Save corrected box').click();await settle();
          same(calls[1],['/api/deck/box-repair',{...payload,confirm:true,result_sha256:'e'.repeat(64)}]);
          assert(page.textContent.includes('The recorded box now matches this check'));
          assert(button(page,'Done'));
        ''')

    def test_mixed_choices_preview_and_save_only_the_selected_section_changes(self):
        self.run_js(r'''
          const page=await openBoxScan(),calls=[];
          apiWrite=async(path,body)=>{
            calls.push([path,structuredClone(body)]);
            const receipt={id:'casual/a',recipe_sha256:'d'.repeat(64),result_sha256:'e'.repeat(64)};
            if(body.confirm)return {...receipt,saved:true,sha256:'c'.repeat(64),checked_on:'2026-10-27'};
            const sideboard=[real('Recorded Elf',1)];
            if(body.extras.length)sideboard.push(real('Opt',1));
            return {...receipt,preview:true,version:'owned',card_count:3+body.extras.length,
              sections:{Deck:[real('Recorded Elf',1),real('Forest',1,true)],Sideboard:sideboard},
              freed:[{name:'Recorded Elf',quantity:1}],held:body.extras.length?[{name:'Opt',quantity:1}]:[],
              pool_unknown:false,tokens:{cards:[]}};
          };
          await scanMove(page,['Opt']);
          selectCount(page,'Main deck','Recorded Elf','scanned');
          selectCount(page,'Sideboard','Recorded Elf','current');
          assert(!button(page,'Preview corrected box'));
          selectCount(page,'Sideboard','Opt','scanned');
          button(page,'Preview corrected box').click();await settle();
          const rows=[{section:'Deck',row:0,quantity:1},{section:'Deck',row:1,quantity:1},
            {section:'Sideboard',row:0,quantity:1}];
          const base={id:'casual/a',expect:'b'.repeat(64),recipe_sha256:'d'.repeat(64),rows};
          same(calls,[['/api/deck/box-repair',{...base,extras:[{section:'Sideboard',name:'Opt',quantity:1}]}]]);
          const previousSave=button(page,'Save corrected box');
          assert(previousSave);
          selectCount(page,'Sideboard','Opt','current');
          previousSave.click();await settle();
          assert.equal(calls.length,1,'Changing a choice invalidates the old preview');
          assert(!button(page,'Save corrected box'));
          button(page,'Preview corrected box').click();await settle();
          button(page,'Save corrected box').click();await settle();
          same(calls.slice(1),[
            ['/api/deck/box-repair',{...base,extras:[]}],
            ['/api/deck/box-repair',{...base,extras:[],confirm:true,result_sha256:'e'.repeat(64)}],
          ]);
          assert(button(page,'Done'));
        ''')

    def test_rescanning_a_different_quantity_requires_a_new_decision(self):
        self.run_js(r'''
          const page=await openBoxScan();
          apiWrite=async()=>{throw Error('Choosing and rescanning must not save');};
          await scanMove(page);
          selectCount(page,'Main deck','Recorded Elf','current');
          selectCount(page,'Sideboard','Recorded Elf','scanned');
          assert(button(page,'Preview corrected box'));
          button(page,'Back to counts').click();
          const rescan=await countScan(page,'Main deck',['Forest']);
          button(rescan,'Use this count').click();await settle();
          button(page,'Review scan findings').click();
          const changed=differenceRow(page,'Main deck','Recorded Elf');
          assert(changed.querySelectorAll('input').every(radio=>!radio.checked));
          assert(!button(page,'Preview corrected box'));
        ''')

    def test_named_standin_and_playable_extra_with_the_same_name_can_be_resolved_separately(self):
        self.run_js(r'''
          const physical=contents({sections:{Deck:[marker('Forest',1,'Missing spell')]},card_count:1});
          const page=await openBoxScan({},physical);
          button(page,'Scan Main deck').click();
          const scan=document.querySelectorAll('dialog[open]').at(-1);
          const markerName='Forest (marked for Missing spell)';
          const count=scan.querySelector(`[aria-label="Counted for ${markerName}"]`);
          count.value='0';count.fire('input');
          const field=scan.querySelector('input[placeholder]');
          field.value='Forest';field.fire('input');button(scan,'Find card').click();await settle();
          button(scan,'Forest').click();
          button(scan,'Finish audit').click();button(scan,'Use this count').click();await settle();
          button(page,'Review scan findings').click();
          selectCount(page,'Main deck',markerName,'current');
          selectCount(page,'Main deck','Forest','scanned');
          const calls=[];
          apiWrite=async(path,body)=>{
            calls.push([path,body]);
            return {preview:true,id:'casual/a',version:'owned',recipe_sha256:'d'.repeat(64),result_sha256:'e'.repeat(64),
              sections:{Deck:[marker('Forest',1,'Missing spell'),real('Forest',1,true)]},
              card_count:2,freed:[],held:[],pool_unknown:false,tokens:{cards:[]}};
          };
          button(page,'Preview corrected box').click();await settle();
          same(calls,[['/api/deck/box-repair',{id:'casual/a',expect:'b'.repeat(64),recipe_sha256:'d'.repeat(64),
            rows:[{section:'Deck',row:0,quantity:1}],extras:[{section:'Deck',name:'Forest',quantity:1}]}]]);
          assert(button(page,'Save corrected box'));
        ''')

    def test_corrected_box_keeps_a_recorded_printing_reconfirmed_by_the_scan(self):
        self.run_js(r'''
          const name = 'Recorded Elf';
          const fdn = {set:'fdn',collector_number:'227',finish:'nonfoil'};
          const page = await openBoxScan({scan:{available:true},printings:{[name]:{held:2,recorded:1,options:[
            {...fdn,label:'FDN 227',set_name:'Foundations',free:2,recorded:1},
            {set:'m19',collector_number:'314',finish:'nonfoil',label:'M19 314',set_name:'Core Set 2019',free:2,recorded:0},
          ]}}},contents({sections:{Deck:[real(name,2)]},card_count:2}));
          let scan;
          const start = startCardAudit;
          globalThis.startCardAudit = target => { scan=start(target);return scan; };
          button(page,'Scan Main deck').click();
          drawScanResult(scan,{read:{name,name_exact:true,sets:['FDN'],numbers:['227'],foil:false},
            proposals:[{name,...fdn,finishes:['nonfoil'],how:'name and number'}]});
          button(scan.sheet.dialog,'Finish audit').click();
          button(scan.sheet.dialog,'Use this count').click();await settle();
          button(page,'Use scanned printings').click();
          button(page,'Review scan findings').click();
          selectCount(page,'Main deck',name,'scanned');
          const writes = [];
          const printings = {[name]:[{...fdn,quantity:1}]};
          apiWrite = async (path,payload) => {
            writes.push([path,payload]);
            return {preview:true,id:'casual/a',version:'target',recipe_sha256:'d'.repeat(64),result_sha256:'e'.repeat(64),
              sections:{Deck:[real(name,1)]},card_count:1,freed:[{name,quantity:1}],held:[],pool_unknown:false,
              tokens:{cards:[]},printings};
          };
          button(page,'Preview corrected box').click();await settle();
          assert.equal(writes.length,1);
          assert.equal(writes[0][0],'/api/deck/box-repair');
          same(writes[0][1].printings,printings);
          assert(button(page,'Save corrected box'));
        ''')

    def test_corrected_box_can_save_both_printings_when_the_observed_count_increases(self):
        self.run_js(r'''
          const name='Recorded Elf';
          const fdn={set:'fdn',collector_number:'227',finish:'nonfoil'};
          const m19={set:'m19',collector_number:'314',finish:'nonfoil'};
          let page=await openBoxScan({scan:{available:true},printings:{[name]:{held:1,recorded:1,options:[
            {...fdn,label:'FDN 227',set_name:'Foundations',free:1,recorded:1},
            {...m19,label:'M19 314',set_name:'Core Set 2019',free:1,recorded:0},
          ]}}},contents({sections:{Deck:[real(name,1)]},card_count:1}));
          await carryPrintingScan(page,'Main deck',[[name,fdn],[name,m19]]);
          button(page,'Use scanned printings').click();
          button(page,'Review scan findings').click();
          selectCount(page,'Main deck',name,'scanned');
          selectCount(page,'Printings in box',name,'scanned');
          assert(button(page,'Preview corrected box'));
          button(page,'Pause count').click();
          main.replaceChildren();location.hash=boxCheckAddress('casual/a',true);
          showBoxReview('casual/a',routeToken);await settle();
          page=main.querySelector('.box-check-page');
          assert(button(page,'Preview corrected box'),'Paused choices against unchanged evidence can resume');
          selectCount(page,'Main deck',name,'current');
          assert(!button(page,'Preview corrected box'));
          const keep=button(page,'Accept & save check date');
          assert(!keep||keep.disabled,'Two selected printings cannot fit one accepted copy');
          selectCount(page,'Main deck',name,'scanned');
          selectCount(page,'Printings in box',name,'scanned');

          const writes=[],printings={[name]:[{...fdn,quantity:1},{...m19,quantity:1}]};
          apiWrite=async(path,body)=>{
            writes.push([path,body]);
            const receipt={id:'casual/a',recipe_sha256:'d'.repeat(64),result_sha256:'e'.repeat(64),printings};
            if(body.confirm)return {...receipt,saved:true,sha256:'c'.repeat(64),checked_on:'2026-10-27'};
            return {...receipt,preview:true,version:'target',sections:{Deck:[real(name,2)]},card_count:2,
              freed:[],held:[{name,quantity:1}],pool_unknown:false,tokens:{cards:[]}};
          };
          const payload={id:'casual/a',expect:'b'.repeat(64),recipe_sha256:'d'.repeat(64),
            rows:[{section:'Deck',row:0,quantity:2}],extras:[],printings};
          button(page,'Preview corrected box').click();await settle();
          same(writes,[['/api/deck/box-repair',payload]]);
          button(page,'Save corrected box').click();await settle();
          same(writes[1],['/api/deck/box-repair',{...payload,confirm:true,result_sha256:'e'.repeat(64)}]);
          assert(button(page,'Done'));
        ''')

    def test_unresolved_photo_cannot_supply_a_confirmable_box_count(self):
        self.run_js(r'''
          const page=await openBoxScan();
          apiWrite=async()=>{throw Error('An incomplete scan must not write');};
          let scan;
          const start=startCardAudit;
          globalThis.startCardAudit=target=>{scan=start(target);return scan;};
          button(page,'Scan Main deck').click();
          const dialog=scan.sheet.dialog;
          drawScanResult(scan,{proposals:[],message:'Unreadable photo'});
          button(dialog,'Finish audit').click();
          assert(dialog.textContent.includes('1 unresolved photo'));
          assert(!button(dialog,'Use this count'));
          assert(!button(dialog,'Done'));
          button(dialog,'Review unidentified photos').click();
          assert.equal(scan.unsure.length,1);
          button(dialog,'Cancel').click();button(dialog,'Discard batch').click();await settle();
          const review=button(page,'Review scan findings');
          assert(!review||review.disabled);
          assert(!button(page,'Accept & save check date'));
        ''')

    def test_paused_review_requires_same_physical_generation_and_uses_fresh_deck_hash(self):
        self.run_js(r'''
          const key='f'.repeat(64), opened=await openBox(contents(),boxMeta({resume_key:key})),profile=state.profile;
          allFound(opened.sheet);found(opened.sheet,2,'1');extraCard(opened.sheet,'Opt','2','Sideboard');
          reviewButton(opened.sheet).click();button(opened.sheet.dialog,'Pause count').click();
          assert(opened.sheet.closed);
          clear(main);routeToken++;location.hash=boxCheckAddress('casual/a');
          const newHash='e'.repeat(64);
          const fresh=boxPlan(contents({sha256:newHash}),boxMeta({resume_key:key,expect:newHash}));
          const view=drawAssembly(fresh,routeToken);await settle();
          assert.equal(state.profile,profile);
          const link=view.results.querySelector('.pack-box-check');
          assert.equal(link.textContent,'Resume box check');
          assert.equal(link.getAttribute('href'),boxCheckAddress('casual/a',true));
          clear(main);location.hash=boxCheckAddress('casual/a',true);
          load=(path,token,draw)=>draw(fresh);
          showBoxReview('casual/a',routeToken);await settle();
          const root=main.querySelector('.box-check-page');
          const sheet={body:root,dialog:root,foot:root.querySelector('.box-check-bar .actions')};
          assert(!dateButton(sheet));assert(differenceRow(sheet.dialog,'Sideboard','Opt'));
          for(const text of ['Deck: 1 x Recorded Elf','Sideboard: 2 x Opt','The packed checklist still matches']) assert(sheet.body.textContent.includes(text),text);
          assert.equal(packBoxCheckDraftFor(fresh.decks[0]),null);
          button(sheet.dialog,'Pause count').click();
          const changed=boxPlan(contents({sha256:newHash}),boxMeta({resume_key:'d'.repeat(64),expect:newHash}));
          clear(main);routeToken++;
          const after=drawAssembly(changed,routeToken);await settle();
          assert.equal(after.results.querySelector('.pack-box-check').textContent,'Review box');
          assert(after.results.textContent.includes('could not be matched to this box'));
          state.profile={...profile};retireDepartedBoxChecks();assert.equal(pausedBoxChecks.size,0);
        ''')

    def test_blur_change_of_last_extra_count_keeps_review_button_and_its_first_click(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);const extra=extraCard(sheet,'Opt','2','Sideboard');
          extra.input.focus();const review=reviewButton(sheet);assert(!review.disabled);
          // A spinbutton emits input while typing, then change when pointer focus leaves
          // for Review. The original button must survive until that same click lands.
          extra.input.fire('change');assert(review.isConnected);assert.equal(reviewButton(sheet),review);
          review.focus();review.click();assert(!dateButton(sheet));assert(differenceRow(sheet.dialog,'Sideboard','Opt'));
          assert(sheet.body.textContent.includes('Sideboard: 2 x Opt'));
          assert.equal(button(sheet.dialog,'Back to counts').disabled,false);
        ''')

    def test_all_rows_and_extra_fields_must_be_reviewed_with_bounded_whole_counts(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);
          for(const value of ['','-1','1.5','10000','NaN','1e2']){found(sheet,1,value);assert(reviewButton(sheet).disabled,value);}
          found(sheet,1,'0');assert(!reviewButton(sheet).disabled);const extra=extraCard(sheet,'Mountain','0');assert(reviewButton(sheet).disabled);
          extra.input.value='1';extra.input.fire('input');assert(!reviewButton(sheet).disabled);
          extra.named.value=' Mountain';extra.named.fire('input');assert(reviewButton(sheet).disabled);
          extra.named.value='Mountain';extra.named.fire('input');assert(!reviewButton(sheet).disabled);
        ''')

    def test_section_aware_deficits_excess_and_explicit_extra_do_not_cancel_each_other(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);found(sheet,0,'0');found(sheet,2,'1');found(sheet,3,'21');found(sheet,5,'0');extraCard(sheet);
          reviewButton(sheet).click();const text=sheet.body.textContent;
          for(const words of ['Commander: 1 x Recorded commander','Deck: 1 x Recorded Elf','Deck: 1 x Unnamed physical placeholder (marked for Missing spell)',
            'Deck: 1 x Forest','Sideboard: 2 x Mountain','29 counted · 29 recorded','6 card copies differ · 3 missing · 3 extra'])assert(text.includes(words),words);
          assert(sheet.body.querySelector('.audit-summary').getAttribute('class').includes('box-warn'));
          assert(!dateButton(sheet));assert.equal(sheet.body.querySelectorAll('.audit-difference').length,5);
          button(sheet.dialog,'Back to counts').click();same(nums(sheet).slice(0,7).map(input=>input.value),['0','1','1','21','1','0','3']);
          assert(reviewButton(sheet));assert(!dateButton(sheet));
        ''')

    def test_exact_sha_recipe_and_all_observations_sent_once_date_save_changes_no_other_recipe(self):
        self.run_js(r'''
          const {sheet,view}=await openBox();const before=JSON.stringify(view.selected),kit=view.buildKit={a:{sleeves:'keep'}};reviewed(sheet);
          let resolve;const calls=[];apiWrite=(path,body)=>{calls.push([path,body]);return new Promise(r=>resolve=r);};
          const old=dateButton(sheet);old.focus();old.click();old.fire('click');assert.equal(calls.length,1);assert(button(sheet.dialog,'Saving check date.').disabled);
          same(calls,[['/api/deck/box-check',{id:'casual/a',expect:'b'.repeat(64),recipe_sha256:'d'.repeat(64),rows:observed(),extras:[]}]]);
          assert(nums(sheet).every(input=>input.disabled));resolve(boxAnswer());await settle();assert(button(sheet.dialog,'Done'));
          assert(sheet.body.textContent.includes('Last box check recorded: 2026-10-27'));
          assert(sheet.body.textContent.includes('Box count matches'));
          assert(sheet.body.querySelector('.audit-summary').getAttribute('class').includes('box-good'));
          assert.equal(JSON.stringify(view.selected),before);assert.equal(view.buildKit,kit);old.fire('click');assert.equal(calls.length,1);
        ''')

    def test_matching_provisional_count_confirms_the_box_even_after_a_discrepant_check_today(self):
        self.run_js(r'''
          const {sheet}=await openBox(contents(),boxMeta({provisional:true,checked_on:'2026-10-27'}));
          reviewed(sheet);
          apiWrite=async()=>boxAnswer({box_confirmed:true});
          button(sheet.dialog,'Confirm box contents').click();
          await settle();
          assert(sheet.body.textContent.includes('Box contents confirmed on 2026-10-27'));
          assert(button(sheet.dialog,'Done'));
        ''')

    def test_confirmed_difference_receipt_matches_exact_named_and_anonymous_observations(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);found(sheet,0,'0');found(sheet,2,'1');found(sheet,3,'21');found(sheet,5,'0');extraCard(sheet);
          reviewButton(sheet).click();resolveAll(sheet.dialog,'scanned');
          assert(!dateButton(sheet));
          let body;apiWrite=async(path,payload)=>{assert.equal(path,'/api/deck/box-repair');body=payload;
            const result={id:'casual/a',recipe_sha256:'d'.repeat(64),result_sha256:'e'.repeat(64)};
            if(payload.confirm)return {...result,saved:true,sha256:'c'.repeat(64),checked_on:'2026-10-27'};
            return {...result,preview:true,version:'owned',card_count:29,sections:{Deck:[real('Recorded Elf',1)]},freed:[],held:[],tokens:{cards:[]}};
          };
          button(sheet.dialog,'Preview corrected box').click();await settle();
          button(sheet.dialog,'Save corrected box').click();await settle();assert(button(sheet.dialog,'Done'));
          same(body.extras,[{section:'Sideboard',name:'Mountain',quantity:2}]);assert.equal(body.rows[5].quantity,0);
          assert.equal(body.result_sha256,'e'.repeat(64));
        ''')

    def test_duplicate_explicit_extra_in_same_section_is_blocked_but_other_section_is_distinct(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);extraCard(sheet,'Mountain','1','Deck');const second=extraCard(sheet,'Mountain','2','Deck');
          assert(reviewButton(sheet).disabled);second.choice.value='Sideboard';second.choice.fire('change');assert(!reviewButton(sheet).disabled);
          button(sheet.body,'Remove extra').click();assert(!reviewButton(sheet).disabled);
        ''')

    def test_unavailable_or_malformed_evidence_has_no_save_or_mutable_intended_fallback(self):
        self.run_js(r'''
          for(const [physical,meta] of [[contents({available:false,reason:'Physical record unavailable'}),boxMeta()],
            [contents(),boxMeta({expect:'x'})],[contents(),boxMeta({recipe_sha256:'x'})],[contents(),boxMeta({expect:'c'.repeat(64)})],
            [contents(),boxMeta({checked_on:'2026-02-30'})],[contents({card_count:28}),boxMeta()],
            [contents({sections:{Deck:[real('A',10000)]},card_count:10000}),boxMeta()],
            [contents({sections:{Deck:[real('A',1),real('A',1)]},card_count:2}),boxMeta()]]){
            const {sheet}=await openBox(physical,meta);assert.equal(nums(sheet).length,0);assert(!reviewButton(sheet));assert(!dateButton(sheet));
            assert(!sheet.body.textContent.includes('Alpha'));assert(button(sheet.dialog,'Close'));
          }
        ''')

    def test_read_only_review_explains_permission_in_both_stages_and_never_saves(self):
        self.run_js(r'''
          const {sheet}=await openBox(contents({can_take_apart:false}),boxMeta({editable:false,why_not:'This deck cannot be edited.'}));
          assert(sheet.body.textContent.includes('This deck cannot be edited.'));reviewed(sheet);assert(dateButton(sheet).disabled);
          let calls=0;apiWrite=async()=>{calls++;return boxAnswer();};dateButton(sheet).fire('click');assert.equal(calls,0);
        ''')

    def test_button_guards_exact_original_page_recipe_busy_progress_and_connected_trigger(self):
        self.run_js(r'''
          for(const mode of ['profile','route','hash','data','recipe','saving','reviewing','previewing','progress','pending','error','detached','modal']){
            const {view,button:trigger}=await mountBox();let top;
            if(mode==='profile')state.profile={id:'user1'};if(mode==='route')routeToken++;if(mode==='hash')location.hash='#/library';
            if(mode==='data')view.data={...view.data};if(mode==='recipe')view.selected[0].version='owned';if(mode==='saving')view.saving=true;
            if(mode==='reviewing')view.reviewing=true;if(mode==='previewing')view.previewing=true;if(mode==='progress')view.progress.loaded=false;
            if(mode==='pending')view.progress.pending.set('p',{});if(mode==='error')view.progress.error='Cannot save';if(mode==='detached')trigger.remove();
            if(mode==='modal')top=openSheet('Other modal');trigger.fire('click');assert.equal(assemblySheets.size,0,mode);top?.close();
          }
        ''')

    def test_nonbuilt_product_other_collection_or_absent_metadata_gets_no_box_button(self):
        self.run_js(r'''
          for(const mode of ['notbuilt','product','personal','noinfo']){
            const made=await mountBox();made.view.root.remove();const deck=made.data.decks[0];
            if(mode==='notbuilt')deck.completion.status='building';if(mode==='product')deck.id='product/fixture/blue';
            if(mode==='personal')state.profile={id:'user2',space:'user2'};if(mode==='noinfo')delete deck.box_check;
            const view=drawAssembly(made.data,routeToken);await settle();assert(!view.results.querySelector('.pack-box-check'),mode);
          }
        ''')

    def test_member_can_count_their_own_box_and_save_its_date(self):
        self.run_js(r'''
          const id='user2/casual/a',data=boxPlan(),deck={...data.decks[0],id};
          data.space='user2';data.decks=[deck];data.selections=[{id,version:deck.version}];
          data.choices=[{...data.choices[0],id}];data.completion={can_mark_built:false,decks:[]};
          state.profile={id:'user2',space:'user2',role:'member'};
          state.may={spaces:['user2'],deck_spaces:['user2'],see_inventory:['user2'],see_home_records:false};
          location.hash=boxCheckAddress(id,deck.version);
          const view=drawAssembly(data,routeToken);await settle();
          const link=view.results.querySelector('.pack-box-check');
          assert.equal(link.getAttribute('href'),boxCheckAddress(id,true));
          clear(main);location.hash=boxCheckAddress(id,true);
          load=(path,token,draw)=>{assert.equal(path,'/api/deck/box-check?id='+encodeURIComponent(id));draw(data);};
          showBoxReview(id,routeToken);await settle();
          const root=main.querySelector('.box-check-page');
          const sheet={body:root,dialog:root,foot:root.querySelector('.box-check-bar .actions')};
          reviewed(sheet);assert(!dateButton(sheet).disabled);
          const writes=capture((path,body)=>{
            assert.equal(path,'/api/deck/box-check');assert.equal(body.id,id);
            return boxAnswer({id});
          });
          dateButton(sheet).click();await settle();assert.equal(writes.length,1);
          assert(sheet.body.textContent.includes('Last box check recorded: 2026-10-27'));
        ''')

    def test_stale_or_hidden_input_changes_roll_back_and_reviewed_controls_cannot_change(self):
        self.run_js(r'''
          for(const mode of ['profile','route','hash','recipe','data','metadata','modal','review']){
            const {sheet,view,data}=await openBox();allFound(sheet);let top;
            if(mode==='profile')state.profile={id:'other'};if(mode==='route')routeToken++;if(mode==='hash')location.hash='#/library';
            if(mode==='recipe')view.selected[0].sideboard={Changed:1};if(mode==='data')view.data={...view.data};
            if(mode==='metadata')data.decks[0].box_check.recipe_sha256='e'.repeat(64);if(mode==='modal')top=openSheet('Other');
            if(mode==='review')reviewButton(sheet).click();found(sheet,2,'99');assert.equal(nums(sheet)[2].value,'2',mode);
            const tick=localChecks(sheet)[2];tick.checked=false;tick.fire('change');assert(tick.checked,mode);top?.close();
          }
        ''')

    def test_retired_review_back_save_and_disconnected_expected_control_cannot_write(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);const oldReview=reviewButton(sheet);oldReview.click();const oldSave=dateButton(sheet);
          button(sheet.dialog,'Back to counts').click();let calls=0;apiWrite=async()=>{calls++;return boxAnswer();};oldSave.fire('click');assert.equal(calls,0);
          nums(sheet)[0].remove();oldReview.fire('click');assert(!dateButton(sheet));assert.equal(calls,0);
        ''')

    def test_network_conflict_or_malformed_receipt_requires_reload_without_blind_retry(self):
        self.run_js(r'''
          for(const failure of [Error('Lost response'),new ApiError(409,'Changed',{}),null]){
            const {sheet}=await openBox();reviewed(sheet);let calls=0;apiWrite=async()=>{calls++;if(failure)throw failure;return boxAnswer({found_cards:28});};
            const old=dateButton(sheet);old.focus();old.click();await settle();assert(button(sheet.dialog,'Reload box'));assert(!dateButton(sheet));
            assert(sheet.body.textContent.includes('Reload the box before saving again'));old.fire('click');assert.equal(calls,1);
          }
        ''')

    def test_every_receipt_field_and_diff_identity_must_match_before_historical_date_is_confirmed(self):
        self.run_js(r'''
          const invalid=[{saved:1},{saved:false},{sha256:'b'.repeat(64)},{id:'casual/b'},{revision:-1},{sha256:'short'},{recipe_sha256:'e'.repeat(64)},{checked_on:'2026-02-30'},
            {expected_cards:30},{found_cards:28},{missing:[{section:'Deck',kind:'card',name:'Recorded Elf',for:null,quantity:1}]},
            {extra:[{section:'Sideboard',kind:'marker',name:null,for:'Secret',quantity:1}]}];
          for(const extra of invalid){const {sheet}=await openBox();reviewed(sheet);apiWrite=async()=>boxAnswer(extra);dateButton(sheet).click();await settle();
            assert(!button(sheet.dialog,'Done'));assert(button(sheet.dialog,'Reload box'));assert(!sheet.body.textContent.includes('Last box check recorded: 2026-10-27'));}
        ''')

    def test_known_400_exact_name_refusal_preserves_counts_and_requires_new_local_review(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);extraCard(sheet,'mountain','2');reviewButton(sheet).click();
          resolveAll(sheet.dialog,'scanned');
          apiWrite=async()=>{throw new ApiError(400,'Use exact canonical name Mountain',{});};
          button(sheet.dialog,'Preview corrected box').click();await settle();
          assert(!button(sheet.dialog,'Save corrected box'));assert(sheet.body.textContent.includes('Use exact canonical name Mountain'));
          button(sheet.dialog,'Back to counts').click();
          assert(reviewButton(sheet));assert(!dateButton(sheet));assert(!button(sheet.dialog,'Reload plan'));assert.equal(extraInput(sheet,'Extra card exact canonical name').value,'mountain');
          assert(sheet.body.textContent.includes('Use exact canonical name Mountain'));assert(nums(sheet).slice(0,7).every(input=>input.value!==''));
        ''')

    def test_same_day_noop_confirms_only_unchanged_hash_and_already_recorded_date(self):
        self.run_js(r'''
          const date='2026-10-27';
          const {sheet}=await openBox(contents(),boxMeta({checked_on:date}));reviewed(sheet);
          apiWrite=async()=>boxAnswer({saved:false,sha256:'b'.repeat(64),checked_on:date});dateButton(sheet).click();await settle();
          assert(button(sheet.dialog,'Done'));assert(!button(sheet.dialog,'Reload box'));
          for(const [meta,answer] of [[boxMeta(),boxAnswer({saved:false,sha256:'b'.repeat(64)})],
              [boxMeta({checked_on:date}),boxAnswer()]]){
            const current=await openBox(contents(),meta);reviewed(current.sheet);apiWrite=async()=>answer;
            dateButton(current.sheet).click();await settle();assert(!button(current.sheet.dialog,'Done'));
            assert(button(current.sheet.dialog,'Reload box'));
          }
        ''')

    def test_done_refreshes_same_exact_recipe_only_after_history_landing_and_keeps_other_choices(self):
        self.run_js(r'''
          const {sheet,view,data}=await openBox();const before=JSON.stringify(view.selected);
          reviewed(sheet);apiWrite=async()=>boxAnswer();dateButton(sheet).click();await settle();
          assert.equal(view.boxCheckRefresh.data,data);
          button(sheet.dialog,'Done').click();
          assert(sheet.closed);assert.equal(location.hash,deckHref('casual/a'));
          assert.equal(JSON.stringify(view.selected),before);assert.equal(view.data,data);
        ''')

    def test_closed_pending_known_success_reconciles_only_original_owner_without_repeating_save(self):
        self.run_js(r'''
          const {sheet,view}=await openBox();reviewed(sheet);let resolve,calls=0;
          apiWrite=()=>{calls++;return new Promise(r=>resolve=r);};dateButton(sheet).click();sheet.close();assert(sheet.closed);
          resolve(boxAnswer());await settle();assert.equal(calls,1);assert(!sheet.body.textContent.includes('Last box check recorded'));
        ''')

    def test_count_sheet_cannot_be_dismissed_while_correcting_the_record(self):
        self.run_js(r'''
          const {sheet}=await openBox();allFound(sheet);found(sheet,0,'0');reviewButton(sheet).click();
          resolveAll(sheet.dialog,'scanned');
          const preview={id:'casual/a',recipe_sha256:'d'.repeat(64),result_sha256:'e'.repeat(64),
            preview:true,version:'owned',card_count:28,sections:{Deck:[real('Recorded Elf',1)]},
            freed:[],held:[],tokens:{recorded:false,cards:[]}};
          let resolve;apiWrite=async(path,body)=>body.confirm ? new Promise(done=>resolve=done) : preview;
          button(sheet.dialog,'Preview corrected box').click();await settle();
          button(sheet.dialog,'Save corrected box').click();await settle();assert(resolve);
          assert(button(sheet.dialog,'Decline audit').disabled);
          button(sheet.dialog,'Decline audit').fire('click');assert(!sheet.closed);
          resolve({...preview,saved:true,revision:2,sha256:'c'.repeat(64),checked_on:'2026-10-27'});await settle();
          assert(button(sheet.dialog,'Done'));
        ''')

    def test_late_pending_result_and_later_history_event_cannot_take_over_changed_profile_page_or_recipe(self):
        self.run_js(r'''
          for(const mode of ['profile','route','hash','data','recipe','metadata']){
            const {sheet,view,data}=await openBox();reviewed(sheet);let resolve;
            apiWrite=()=>new Promise(r=>resolve=r);dateButton(sheet).click();
            if(mode==='profile')state.profile={id:'other'};if(mode==='route')routeToken++;if(mode==='hash')location.hash='#/library';
            if(mode==='data')view.data={...view.data};if(mode==='recipe')view.selected[0].prefer=['Different'];
            if(mode==='metadata')data.decks[0].box_check.expect='e'.repeat(64);resolve(boxAnswer());await settle();
            assert(!view.boxCheckRefresh,mode);assert(!sheet.body.textContent.includes('Last box check recorded'),mode);
          }
        ''')

    def test_confirmation_and_error_focus_only_when_request_still_owns_focus(self):
        self.run_js(r'''
          for(const moved of [false,true])for(const failed of [false,true]){
            const {sheet}=await openBox();reviewed(sheet);let resolve,reject;apiWrite=()=>new Promise((r,no)=>{resolve=r;reject=no;});
            const other=el('button',{text:'Other'});main.append(other);
            dateButton(sheet).focus();dateButton(sheet).click();if(moved)other.focus();
            if(failed)reject(Error('Lost response'));else resolve(boxAnswer());await settle();
            if(moved)assert.equal(document.activeElement,other);else assert.equal(document.activeElement.getAttribute('role'),failed?'alert':'status');
          }
        ''')

    def test_historical_deck_date_is_private_calendar_valid_and_does_not_certify_current_contents(self):
        self.run_js(r'''
          const data={summary:{id:'casual/a',status:'built'},version:'target',versions:['target'],owned:{rows:[],totals:{missing:0,aud_missing:0}},box_checked_on:'2026-10-27'};
          const box=deckAssemblySection(data);assert(box.textContent.includes('Last box check recorded: 2026-10-27'));
          assert(box.textContent.includes('Contents may have changed since'));assert.equal(box.querySelector('time').getAttribute('datetime'),'2026-10-27');
          delete data.owned;assert.equal(deckAssemblySection(data),null);
          assert.equal(boxCheckDate('2026-02-30'),null);assert.equal(boxCheckDate('2026-02-29'),null);assert.equal(boxCheckDate('2024-02-29'),'2024-02-29');
          assert.equal(boxCheckDateNote({box_checked_on:null}),null);assert.equal(boxCheckDateNote({box_checked_on:'not a date'}),null);
        ''')

    def test_stage1_surfaces_printing_mismatch_and_stage3_bulk_controls_skip_blocked_diffs(self):
        self.run_js(r'''
          const elf='Recorded Elf';
          const opt=(set,num,free,rec=0,finish='nonfoil')=>({set,collector_number:num,finish,label:set.toUpperCase()+' '+num,set_name:'',free,recorded:rec});
          const physical=contents({sections:{Deck:[real(elf,1)]},card_count:1});
          const page=await openBoxScan({scan:{available:true},audit_printings:{[elf]:{held:1,recorded:0,options:[opt('fdn','227',1)]}}},physical);
          let scan; const start=startCardAudit; globalThis.startCardAudit=t=>(scan=start(t));
          try { button(page,'Scan Main deck').click(); } finally { globalThis.startCardAudit=start; }
          drawScanResult(scan,{read:{name:elf,name_exact:true,sets:['FDN'],numbers:['227'],foil:true},
            proposals:[{name:elf,set:'fdn',collector_number:'227',finish:'foil',finishes:['foil'],how:'name and number'}]});
          button(scan.sheet.dialog,'Finish audit').click();
          // Stage 1 must NOT show green clean match when scanned printing differs from sole owned printing.
          assert(scan.sheet.body.querySelector('.audit-summary').getAttribute('class').includes('box-warn'));
          assert(scan.sheet.body.textContent.includes('1 printing differs'));
          assert(!scan.sheet.body.textContent.includes('No differences'));
          button(scan.sheet.dialog,'Use this count').click(); await settle();
          extraCard({body: page},'Opt','1','Sideboard');
          button(page,'Review scan findings').click();
          const summary=page.querySelector('.audit-summary');
          assert(summary.getAttribute('class').includes('box-warn') && summary.textContent.includes('1 card copy differs · 1 extra · 1 printing differs'));
          assert(button(page,'Accept all scanned').getAttribute('class').includes('btn-sm'));
          button(page,'Accept all scanned').click();
          const printField=differenceRow(page,'Printings in box',elf);
          assert(!printField.querySelectorAll('input')[1].checked,'Blocked printing must stay unchecked');
          assert(differenceRow(page,'Sideboard','Opt').querySelectorAll('input')[1].checked);
          assert(page.textContent.includes('1 blocked difference cannot be accepted automatically'));
          button(page,'Keep all current').click();
          assert(button(page,'Accept & save check date'));
          button(page,'Clear choices').click();
          assert(button(page,'Preview chosen values').disabled);
        ''')


if __name__ == "__main__":
    unittest.main()
