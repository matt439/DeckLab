"""Interact with an independent set lookup through the actual scanner UI component."""
import unittest

from decklab.tests import test_collection_scan_ui as scanner, test_tokens_scan_ui as tokens


SETUP = """
  as('matt', MAY.admin);
  const catalogue = [
    {code:'lea',name:'Limited Edition Alpha',set_type:'core'}, {code:'leb',name:'Limited Edition Beta',set_type:'core'},
    {code:'fdn',name:'Foundations',set_type:'core'}, {code:'blb',name:'Bloomburrow',set_type:'expansion'},
    ...Array.from({length:30}, (_,i)=>({code:'e'+i,name:'Example '+i,set_type:'expansion'}))];
  const answer = {ok:true,space:'home',catalogue,cues:{code:'unreadable',symbol:'unreadable'},suggestions:[]};
  const calls = [];
  const reply = (data=answer) => { apiWrite = async (path,body,method,options) => {
    calls.push({path,body,method,options}); return data; }; };
  const show = async (options={}) => {
    const panel = scanSetLookupControl({space:'home',mode:'collection',current:()=>true,...options});
    main.append(panel); assert.equal(panel.querySelector('input'),null);
    panel.open = true; panel.fire('toggle'); await flush(); return panel;
  };
  const lookup = (panel,query) => { const field = panel.querySelector('input[type="search"]');
    field.value = query; field.fire('input'); return field; };
  const select = (panel,code) => panel.querySelector('[data-set-code="'+code+'"]');
"""


@unittest.skipUnless(scanner.NODE, "Node.js isn't installed")
class ScanSetLookupUiTests(unittest.TestCase):
    def run_js(self, scenario):
        scanner.CollectionScanUiTests.run_js(self, SETUP + scenario)

    def test_manual_catalogue_works_without_model_and_choices_never_write_inventory(self):
        self.run_js("""
          reply({...answer,manual:true,source:'local_index'});
          const panel = await show();
          assert.equal(calls.length,1); assert.equal(calls[0].path,'/api/collection/scan/sets');
          same(calls[0].body,{profile:'matt',space:'home',mode:'collection'});
          assert.equal(calls[0].method,'POST'); assert(calls[0].options.signal);
          assert(panel.querySelector('input[type="file"]'));
          assert(panel.textContent.includes('Photograph a card to identify its set'));
          assert(panel.textContent.includes('local card index'));
          assert(!select(panel,'e29')); button(panel,'Show more sets').click();
          lookup(panel,'beta'); assert.equal(select(panel,'lea'),null);
          select(panel,'leb').click(); assert(panel.textContent.includes('Selected Limited Edition Beta (LEB)'));
          lookup(panel,' LEA '); select(panel,'lea').click(); assert(panel.textContent.includes('Selected Limited Edition Alpha (LEA)'));
          lookup(panel,'e29'); assert(select(panel,'e29'));
          lookup(panel,'no such set'); assert(panel.textContent.includes('No matching sets'));
          assert.equal(calls.length,1);
        """)

    def test_explicit_open_uses_photo_and_separates_missing_unreadable_and_conflicting_cues(self):
        self.run_js("""
          reply({...answer,cues:{code:'present',symbol:'present'},
            suggestions:[{code:'fdn',reasons:['code']},{code:'blb',reasons:['symbol']}]});
          const corners = [[0,0],[1,0],[1,1],[0,1]];
          const panel = await show({mode:'token', photo:()=> 'QUJD', corners:()=>corners});
          same(calls[0].body,{profile:'matt',space:'home',mode:'token',photo:'QUJD',corners});
          assert(panel.textContent.includes('Try another photo'));
          assert(panel.textContent.includes('point to different sets'));
          assert(panel.textContent.includes('Printed set code')); assert(panel.textContent.includes('Expansion symbol'));
          reply({...answer,cues:{code:'unreadable',symbol:'absent'},
            suggestions:[{code:'lea',reasons:['unmarked']},{code:'leb',reasons:['unmarked']}]});
          const file = panel.querySelector('input[type="file"]'); colScanShrink = async ()=>'REVG';
          file.files = [{name:'retake.jpg'}]; file.fire('change'); await flush();
          same(calls[1].body,{profile:'matt',space:'home',mode:'token',photo:'REVG'});
          assert(panel.textContent.includes('Printed set code unreadable'));
          assert(panel.textContent.includes('Expansion symbol absent'));
          assert.equal(panel.querySelectorAll('[data-reason="unmarked"]').length,2);
          assert.equal(panel.querySelectorAll('[data-reason="code"]').length,0);
        """)

    def test_literal_codes_and_catalogue_icons_do_not_claim_physical_set_matches(self):
        self.run_js("""
          reply({...answer,cues:{code:'present',symbol:'present'},
            observed:{code:{labels:['e3','XYZ','e3']},symbol:{labels:['e123']}},
            catalogue_matches:[{code:'e3',reasons:['code']},{code:'e5',reasons:['symbol']}]});
          const panel=await show({photo:'QUJD'});
          assert(panel.textContent.includes('Codes read: E3, XYZ.'));
          assert(!panel.textContent.includes('e123'));
          assert(!panel.querySelector('[aria-label="Possible sets from this photo"]'));
          assert(panel.textContent.includes('Catalogue matches to check'));
          const catalogueHits=panel.querySelector('[aria-label="Catalogue matches to check"]');
          assert(catalogueHits.textContent.includes('Catalogue code matches'));
          assert(catalogueHits.textContent.includes('Resembles the catalogue icon'));
          assert(!catalogueHits.textContent.includes('Printed set code'));
          assert(!panel.querySelector('[data-reason="code"]')); assert(!panel.querySelector('[data-reason="symbol"]'));
          assert(panel.textContent.includes('different catalogue entries'));
          select(catalogueHits,'e3').click(); assert(panel.textContent.includes('Selected Example 3 (E3)'));
          assert.equal(calls.length,1);
        """)

    def test_literal_lea_is_not_a_printing_suggestion_and_absent_labels_are_hidden(self):
        self.run_js("""
          reply({...answer,cues:{code:'present',symbol:'absent'},
            observed:{code:{labels:['lea','_absent','_unreadable']},symbol:{labels:['_absent']}}});
          const panel=await show({photo:'QUJD'});
          assert(panel.textContent.includes('Code read: LEA.'));
          assert(panel.textContent.includes('Expansion symbol absent'));
          assert(!panel.textContent.includes('_absent')); assert(!panel.textContent.includes('_unreadable'));
          assert(!panel.querySelector('[aria-label="Catalogue matches to check"]'));
          assert(!panel.querySelector('[aria-label="Possible sets from this photo"]'));
        """)

    def test_announced_sets_show_release_status_in_each_result_group_and_after_selection(self):
        self.run_js("""
          const releases=[
            {code:'upc',name:'Upcoming Set',release_status:'announced',released_at:'2027-02-19'},
            {code:'tbd',name:'Announced Set',release_status:'announced'},
            {code:'rel',name:'Released Set',release_status:'released',released_at:'2024-03-08'},
            {code:'old',name:'Old Response With Date',released_at:'2028-04-01'}];
          reply({...answer,catalogue:releases,suggestions:[{code:'upc',reasons:['code']}],
            catalogue_matches:[{code:'tbd',reasons:['symbol']}]});
          const panel=await show({photo:'QUJD'});
          const physical=panel.querySelector('[aria-label="Possible sets from this photo"]');
          const tentative=panel.querySelector('[aria-label="Catalogue matches to check"]');
          assert.equal(select(physical,'upc').textContent,'Upcoming Set (UPC) · Announced · 2027-02-19');
          assert.equal(select(tentative,'tbd').textContent,'Announced Set (TBD) · Announced');
          lookup(panel,'upc');
          const hits=panel.querySelectorAll('[data-set-code="upc"]');
          assert.equal(hits.length,2); assert.equal(hits[1].textContent,hits[0].textContent);
          hits[1].click(); assert(panel.textContent.includes('Selected Upcoming Set (UPC) · Announced · 2027-02-19.'));
          lookup(panel,'rel'); assert.equal(select(panel,'rel').textContent,'Released Set (REL)');
          lookup(panel,'old'); assert.equal(select(panel,'old').textContent,'Old Response With Date (OLD)');
          assert.equal(calls.length,1);
        """)

    def test_long_shared_symbol_lists_are_bounded_and_every_match_remains_reachable(self):
        self.run_js("""
          const physical=catalogue.slice(0,16).map(row=>({code:row.code,reasons:['symbol']}));
          const possible=catalogue.slice(16).map(row=>({code:row.code,reasons:['symbol']}));
          reply({...answer,cues:{code:'absent',symbol:'present'},suggestions:physical,catalogue_matches:possible});
          const panel=await show({photo:'QUJD'}), query=panel.querySelector('input[type="search"]');
          const first=panel.querySelector('[aria-label="Possible sets from this photo"]');
          const second=panel.querySelector('[aria-label="Catalogue matches to check"]');
          for(const [list,rows,label] of [[first,physical,'Show more possible sets'],[second,possible,'Show more catalogue matches']]) {
            assert.equal(list.querySelectorAll('li').length,6); const more=button(panel,label);
            assert(query.isConnected); assert(!select(list,rows[rows.length-1].code));
            more.click(); assert.equal(document.activeElement,select(list,rows[6].code));
            more.click(); assert(more.hidden); assert.equal(list.querySelectorAll('li').length,rows.length);
            assert(select(list,rows[rows.length-1].code)); assert.equal(calls.length,1);
          }
        """)

    def test_local_index_supplement_stays_searchable_when_an_announced_set_releases(self):
        self.run_js("""
          const supplement={code:'sup',name:'Supplemental Set',catalogue_source:'local_index',
            release_status:'announced',released_at:'2027-04-16'};
          const data={...answer,source:'registry',catalogue:[catalogue[0],supplement]};
          reply(data);const panel=await show();
          assert.equal(select(panel,'lea').textContent,'Limited Edition Alpha (LEA)');
          lookup(panel,'sup');const candidate=select(panel,'sup');
          assert.equal(candidate.textContent,'Supplemental Set (SUP) · Announced · 2027-04-16 · Local card index');
          candidate.click();assert(panel.textContent.includes('Selected '+candidate.textContent+'.'));
          panel.open=false;panel.fire('toggle');
          reply({...data,catalogue:[{...supplement,release_status:'released'}]});
          panel.open=true;panel.fire('toggle');await flush();
          assert.equal(select(panel,'sup').textContent,'Supplemental Set (SUP) · Local card index');
          assert(!panel.textContent.includes('Announced'));assert(!panel.textContent.includes('Using sets from the local card index.'));
          assert(!panel.querySelector('[aria-label="Possible sets from this photo"]'));
          assert.equal(calls.length,2);
        """)

    def test_close_and_stale_photo_do_not_replace_the_latest_results(self):
        self.run_js("""
          let complete; apiWrite = (p,b,m,o) => {
            calls.push(o); return new Promise(resolve=>{complete=resolve;}); };
          const panel = await show({photo:'QUJD'}); assert.equal(calls.length,1);
          panel.open=false; panel.fire('toggle'); assert(calls[0].signal.aborted);
          complete({...answer,suggestions:[{code:'fdn',reasons:['code']}]}); await flush();
          assert.equal(panel.querySelector('[data-reason="code"]'),null);
          reply(); panel.open=true;panel.fire('toggle'); await flush();
          assert(!('photo' in calls[1].body));
          let finishShrink; colScanShrink = () => new Promise(resolve=>{finishShrink=resolve;});
          const file = panel.querySelector('input[type="file"]'); file.files=[{}]; file.fire('change');
          assert(finishShrink); state.profile={id:'user2'}; finishShrink('stale-photo'); await flush();
          assert.equal(calls.length,2);
        """)

    def test_backgrounding_during_photo_preparation_does_not_upload_it_on_return(self):
        self.run_js("""
          reply(); const panel=await show({current:()=>!document.hidden});
          let finishShrink; colScanShrink=()=>new Promise(done=>{finishShrink=done;});
          const file=panel.querySelector('input[type="file"]'); file.files=[{}]; file.fire('change');
          document.hidden=true; document.fire('visibilitychange');
          document.hidden=false; document.fire('visibilitychange');
          finishShrink('stale-photo'); await flush();
          assert.equal(calls.length,1);
          assert(panel.textContent.includes('interrupted'));
          colScanShrink=async()=>'new-photo'; file.files=[{}]; file.fire('change'); await flush();
          assert.equal(calls[1].body.photo,'new-photo');
        """)

    def test_wrong_space_and_network_failure_offer_a_clean_catalogue_retry(self):
        self.run_js("""
          reply({...answer,space:'other',suggestions:[{code:'blb',reasons:['symbol']}]});
          const panel = await show({mode:'audit',photo:'QUJD'});
          assert.equal(panel.querySelector('[data-reason="symbol"]'),null); assert(!select(panel,'blb'));
          apiWrite=async()=>{throw Error('Server unreachable.');};
          button(panel,'Retry set catalogue').click(); await flush();
          assert(panel.textContent.includes('Server unreachable.'));
          reply(); button(panel,'Retry set catalogue').click(); await flush();
          same(calls[calls.length-1].body,{profile:'matt',space:'home',mode:'audit'});
          lookup(panel,'Foundations'); select(panel,'fdn').click(); assert(panel.textContent.includes('Selected Foundations (FDN)'));
        """)

    def test_removing_panel_aborts_photo_and_a_late_response_cannot_repopulate_it(self):
        self.run_js("""
          let observe, stopped=0, complete;
          globalThis.MutationObserver=class {constructor(callback){observe=callback;} observe(){} disconnect(){stopped++;}};
          apiWrite=(p,b,m,o)=>{calls.push(o); return new Promise(r=>{complete=r;});};
          const panel=await show({photo:'QUJD'});
          panel.remove(); observe();
          assert(calls[0].signal.aborted); assert.equal(stopped,1);
          assert.equal(panel.querySelector('input'),null);
          complete(answer); await flush();
          assert.equal(select(panel,'lea'),null);
        """)

    def test_transient_failure_and_reopen_use_the_copy_owners_current_photo(self):
        self.run_js("""
          let jpeg='old-frame';
          apiWrite=async(p,b)=>{calls.push(b);throw Object.assign(Error('Busy'),{status:429});};
          const panel=await show({photo:()=>jpeg});
          assert.equal(calls[0].photo,'old-frame');
          jpeg='replacement-frame'; reply();
          button(panel,'Retry photo lookup').click(); await flush();
          assert.equal(calls[1].body.photo,'replacement-frame');
          panel.open=false;panel.fire('toggle');jpeg='reopened-frame';
          panel.open=true;panel.fire('toggle');await flush();
          assert.equal(calls[2].body.photo,'reopened-frame');
          panel.open=false;panel.fire('toggle');jpeg='';
          panel.open=true;panel.fire('toggle');await flush(); assert(!('photo' in calls[3].body));
        """)

    def test_collection_sheet_offers_a_standalone_lookup_without_adding_a_card(self):
        self.run_js("""
          reply();
          const ctx=openScanSheet(draw({scan:{available:true}}));
          const panel=ctx.sheet.body.querySelector('.scan-set-lookup');
          assert.equal(panel.querySelector('summary').textContent,'Identify a set without adding a card');
          assert.equal(calls.length,0);panel.open=true;panel.fire('toggle');await flush();
          const file=panel.querySelector('input[type="file"]');file.files=[{}];file.fire('change');await flush();
          assert.equal(calls[1].body.mode,'collection');assert.equal(calls[1].body.photo,'QUJD');
          lookup(panel,'lea');select(panel,'lea').click();same(ctx.pending,[]);
        """)

    def test_token_result_reuses_last_photo_without_adding_a_token(self):
        tokens.TokenScanUiTests.run_js(self, SETUP + """
          const ctx=openTokenScan(draw({scan:{available:true}}));
          apiWrite=async(path,body)=>{
            calls.push({path,body}); return path==='/api/tokens/scan'?FISH:answer; };
          ctx.input.files=[{name:'token.jpg'}];ctx.input.fire('change');await flush();
          const panel=ctx.result.querySelector('.scan-set-lookup');
          assert.equal(panel.querySelector('summary').textContent,'Identify the set in this photo');
          assert.equal(calls.length,1);const count=ctx.pending.length;
          panel.open=true;panel.fire('toggle');await flush();
          assert.equal(calls[1].body.mode,'token');assert.equal(calls[1].body.photo,calls[0].body.photo);
          lookup(panel,'leb');select(panel,'leb').click();assert.equal(ctx.pending.length,count);
        """)
