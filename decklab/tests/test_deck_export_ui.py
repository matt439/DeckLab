"""Lossless export choices and clipboard fallbacks stay with their original visible deck."""
import unittest

from decklab.tests import test_deck_page_ui as page_ui


@unittest.skipUnless(page_ui.NODE, "Node.js is not installed")
class DeckExportUiTests(unittest.TestCase):
    run_js = page_ui.DeckPageUiTests.run_js

    def test_lossless_copy_and_fallback_keep_finishes_and_categories(self):
        self.run_js(r'''
          const data=makePage();data.sections.Deck[0].category='Ramp';data.sections.Deck[1].finish='etched';data.sections.Deck[1].category='Draw';
          const expected=exportedDeck(data,{categories:true}),copied=[];navigator.clipboard={writeText:async text=>copied.push(text)};
          await copyDeck(data,{categories:true});same(copied,[expected]);assert(expected.includes(' #Ramp'));assert(expected.includes(' *E* #Draw'));
          navigator.clipboard={writeText:async()=>{throw Error('Unavailable');}};await copyDeck(data,{categories:true});
          const dialog=document.querySelector('dialog[open]');assert(dialog);assert.equal(dialog.querySelector('textarea').value,expected);
        ''')

    def test_plain_export_precedes_other_formats_and_a_stale_dialog_cannot_copy(self):
        self.run_js(r'''
          const data=makePage();location.hash=deckHref(data.summary.id);drawDeck(data);
          const item=deckMoreItems(data).find(item=>item?.label==='Export & print');assert(item);item.onclick();
          const dialog=document.querySelector('dialog[open]');
          const chosen=buttonText(dialog,'Copy with categories'), copies=buttonText(dialog,'Copy decklist');
          assert.equal(copies.getAttribute('class'),'btn btn-primary');
          assert(!copies.closest('details'));
          assert(!buttonText(dialog,'Download decklist').closest('details'));
          const more=chosen.closest('details');
          assert.equal(more.getAttribute('open'),null);
          assert.equal(more.querySelector('summary').textContent,'Printing and other formats');
          for(const label of ['Print play sheet','Download play sheet','Print missing-card proxies'])
            assert.equal(buttonText(dialog,label).closest('details'),more);
          more.open=true;
          const calls=[];copyDeck=(...args)=>calls.push(args);chosen.click();assert.equal(calls.length,1);same(calls[0][1],{categories:true});
          state.profile={id:'user2',space:'user2'};chosen.click();assert.equal(calls.length,1);
          copies.click();assert.equal(calls.length,1);
        ''')

    def test_late_clipboard_failure_cannot_relay_private_list_to_a_new_frame_profile_or_route(self):
        self.run_js(r'''
          for(const change of ['profile','route','hash','frame','list']){
            state.profile={id:'matt',name:'Matt',plays_as:'user'};location.hash='#/deck?id=casual/test';
            const data=makePage();let reject;navigator.clipboard={writeText:()=>new Promise((resolve,fail)=>reject=fail)};
            const pending=copyDeck(data,{categories:true});
            if(change==='profile')state.profile={id:'user2'};if(change==='route')routeToken++;
            if(change==='hash')location.hash='#/collection';if(change==='list')data.sections.Deck[0].qty=99;
            if(change==='frame'){document.getElementById('main').remove();document.body.append(el('main',{id:'main'}));}
            reject(Error('Unavailable'));await pending;assert.equal(document.querySelectorAll('dialog[open]').length,0,change);
          }
        ''')

    def test_copy_completion_is_visible_inside_the_focused_export_sheet(self):
        self.run_js(r'''
          const data=makePage();data.sections.Deck[0].category='Ramp';location.hash=deckHref(data.summary.id);drawDeck(data);
          deckMoreItems(data).find(item=>item?.label==='Export & print').onclick();
          const dialog=keyboardDialog(), plain=buttonText(dialog,'Copy decklist'), tagged=buttonText(dialog,'Copy with categories');
          const status=dialog.querySelector('[data-deck-export-status]');assert(status);assert.equal(status.getAttribute('role'),'status');
          const written=[];navigator.clipboard={writeText:async text=>written.push(text)};
          plain.focus();const first=copyDeck(data,{},plain);
          await first;assert.equal(status.textContent,'Decklist copied.');assert(document.activeElement===plain);
          tagged.closest('details').open=true;tagged.focus();
          await copyDeck(data,{categories:true},tagged);
          assert.equal(status.textContent,'Decklist with categories copied.');assert(document.activeElement===tagged);
          assert.equal(written.length,2);assert(!written[0].includes(' #Ramp'));assert(written[1].includes(' #Ramp'));
        ''')

    def test_export_and_copy_fallback_are_closed_on_navigation(self):
        self.run_js(r'''
          const data=makePage();location.hash=deckHref(data.summary.id);drawDeck(data);
          deckMoreItems(data).find(item=>item?.label==='Export & print').onclick();
          const exportSheet=keyboardDialog(), plain=buttonText(exportSheet,'Copy decklist');plain.focus();
          navigator.clipboard={writeText:async()=>{throw Error('Unavailable');}};
          await copyDeck(data,{},plain);
          assert.equal(document.querySelectorAll('dialog[open]').length,2);
          const fallback=keyboardDialog(), area=fallback.querySelector('textarea');
          assert(document.activeElement===area);assert(area.selected);
          buttonText(fallback,'Done').click();assert(document.activeElement===plain);
          await copyDeck(data,{},plain);
          assert.equal(document.querySelectorAll('dialog[open]').length,2);
          closeAllSheets();
          assert.equal(document.querySelectorAll('dialog[open]').length,0);
        ''')

    def test_late_clipboard_failure_keeps_the_new_dialog_in_control(self):
        self.run_js(r'''
          const data=makePage();location.hash=deckHref(data.summary.id);drawDeck(data);
          deckMoreItems(data).find(item=>item?.label==='Export & print').onclick();
          const plain=buttonText(keyboardDialog(),'Copy decklist');let reject;
          navigator.clipboard={writeText:()=>new Promise((resolve,fail)=>reject=fail)};
          const pending=copyDeck(data,{},plain);
          const other=openSheet({title:'Another review'});other.heading.focus();
          reject(Error('Unavailable'));await pending;
          assert(keyboardDialog()===other.dialog);
          assert.equal(document.querySelectorAll('dialog[open]').length,2);
          assert(document.activeElement===other.heading);
        ''')

    def test_the_latest_copy_keeps_its_format_when_an_earlier_write_is_pending(self):
        self.run_js(r'''
          const data=makePage();data.sections.Deck[0].category='Ramp';
          const calls=[],notes=[];toast=text=>notes.push(text);
          let finish;
          navigator.clipboard={writeText:text=>{
            calls.push(text);
            return calls.length===1 ? new Promise(resolve=>{finish=resolve;}) : Promise.resolve();
          }};
          const plain=copyDeck(data), tagged=copyDeck(data,{categories:true});
          same(calls,[exportedDeck(data)]);
          finish();await Promise.all([plain,tagged]);
          same(calls,[exportedDeck(data),exportedDeck(data,{categories:true})]);
          same(notes,['Decklist with categories copied.']);
        ''')

    def test_stale_or_superseded_clipboard_failure_cannot_open_another_copy_sheet(self):
        self.run_js(r'''
          for(const change of ['profile reselection', 'deck redraw', 'newer copy']){
            const data=makePage();location.hash=deckHref(data.summary.id);drawDeck(data);
            deckMoreItems(data).find(item=>item?.label==='Export & print').onclick();
            const dialog=document.querySelector('dialog[open]');
            const copy=buttonText(dialog,'Copy decklist');
            let reject,calls=0;
            navigator.clipboard={writeText:()=>++calls===1?new Promise((resolve,fail)=>{reject=fail;}):Promise.resolve()};
            const pending=copyDeck(data,{},copy,()=>deckScreen.data===data);
            let next;
            if(change==='profile reselection')state.profile={...state.profile};
            if(change==='deck redraw'){clear(main);drawDeck(makePage());}
            if(change==='newer copy')next=copyDeck(data,{categories:true},copy);
            reject(Error('Unavailable'));await Promise.all([pending,next]);
            same(document.querySelectorAll('dialog[open]').map(node=>node.querySelector('h2').textContent),['Export & print']);
            closeAllSheets();clear(main);
          }
        ''')

    def test_empty_or_failed_download_keeps_the_tools_open_and_can_be_retried(self):
        self.run_js(r'''
          const data=makePage(),empty=makePage(),notes=[],downloads=[],revoked=[];
          data.version='owned';data.sections.Deck[1].finish='etched';data.sections.Companion=[{qty:1,name:'Companion card'}];
          empty.sections={};toast=text=>notes.push(text);
          navigator.clipboard={writeText:async()=>{throw Error('empty copy was attempted');}};
          let blob,allocations=0,refused=true;
          globalThis.Blob=class{constructor(parts,options){blob={text:parts.join(''),type:options.type};}};
          URL.createObjectURL=()=>`blob:fixture-${++allocations}`;
          URL.revokeObjectURL=url=>revoked.push(url);
          const build=el;el=(tag,attrs,...children)=>{
            const node=build(tag,attrs,...children);
            if(tag==='a' && attrs.download) node.click=()=>{
              if(refused) throw Error('Fixture refused download');
              downloads.push({filename:attrs.download,...blob});
            };
            return node;
          };
          await copyDeck(empty);downloadDeck(empty);
          assert.equal(allocations,0);assert.equal(document.querySelectorAll('dialog').length,0);
          same(notes,['This list has no cards to export.','This list has no cards to export.']);
          location.hash=deckHref(data.summary.id);drawDeck(data);
          deckMoreItems(data).find(item=>item?.label==='Export & print').onclick();
          const dialog=document.querySelector('dialog[open]');
          const download=buttonText(dialog,'Download decklist');
          const status=dialog.querySelector('[data-deck-export-status]');assert(status);
          download.click();assert.equal(dialog.isConnected,true);
          assert.match(status.textContent,/couldn't be downloaded.*Copy decklist/);
          same(revoked,['blob:fixture-1']);assert.equal(document.querySelectorAll('a[download]').length,0);
          refused=false;download.click();flushTimers();
          assert.equal(status.textContent,'');
          const expected=exportedDeck(data);assert(expected.includes(' *E*'));assert(expected.includes('Companion\n1 Companion card'));
          same(downloads,[{filename:'casual-test-owned.txt',text:expected,type:'text/plain;charset=utf-8'}]);
          same(revoked,['blob:fixture-1','blob:fixture-2']);
        ''')
