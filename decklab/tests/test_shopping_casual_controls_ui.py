"""Unified purchase queue controls: stationary Add card, top By shop filter, and write/navigation guards."""
import unittest

from decklab.tests import test_shopping_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingCasualControlsInteractionTests(unittest.TestCase):
    run_js = test_shopping_ui.ShoppingInteractionTests.run_js

    def run_queue_js(self, scenario):
        self.run_js("""
          state.may={admin:true,orders:true,see_inventory:['home']};
          api=()=>{throw new Error('Filter must not read')};
          apiWrite=()=>{throw new Error('Filter must not write')}; toast=()=>{};
          const cardData=name=>({name,type_line:'Creature',mana_cost:'',img:'/img/test/1/normal',img_small:'/img/test/1/small'});
          const qrow=(name,n,extra={})=>row(name,{queue_row:n,source:'',card:cardData(name),...extra});
          const queueData=queue=>({...empty,queue_revision:'q1',to_buy:queue,queue_decks:[]});
          const entries=()=>main.querySelectorAll('[data-shop-queue]');
          const entry=n=>entries().find(node=>Number(node.getAttribute('data-shop-queue'))===n);
          const trigger=n=>entry(n).querySelector('.card-row');
          const edit=n=>entry(n).querySelector('.shop-queue-edit');
          const move=n=>entry(n).querySelector('.shop-category-move');
          const choose=value=>{const radios=main.querySelectorAll('.shop-store-radio'),radio=radios.find(node=>node.value===value);assert(radio);
            radios.forEach(node=>{node.checked=node===radio});radio.focus();radio.fire('change');return radio};
          const sameNodes=(actual,expected)=>{assert.equal(actual.length,expected.length);actual.forEach((node,index)=>assert(node===expected[index]))};
          const action=(sheet,text)=>{const button=sheet.foot.querySelectorAll('button').find(node=>node.textContent===text);assert(button);return button};
          const field=(sheet,key)=>{const input=sheet.body.querySelector('[data-queue-field='+key+']');assert(input);return input};
          const settle=async()=>{for(let i=0;i<8;i++)await Promise.resolve()};
          const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no});return {promise,resolve,reject}};
          const goMove=(n,label)=>{const btn=move(n);assert.equal(btn.textContent,'Move to '+label);btn.click()};
        """ + scenario, task="queue")

    def test_top_by_shop_marks_matching_rows_and_reveals_long_term_groups(self):
        self.run_queue_js("""
          const later=Array.from({length:14},(_,i)=>qrow('Later '+i,i+3,{state:'long_term',for:'Later deck',listed_at:i===13?'Match':'Other'}));
          const view=drawShopping(queueData([qrow('Now',1,{listed_at:'Match'}),qrow('Other',2,{listed_at:'Other'}),...later]));
          assert.equal(main.querySelector('.shop-research'), null, 'no duplicate bottom By shop disclosure');
          assert(main.querySelector('.shop-queue-pane').contains(main.querySelector('#shop-by-shop')));
          const long=main.querySelector('#shop-later').closest('section'), first=entry(3), firstViewer=trigger(3), firstMove=move(3);
          assert.equal(long.querySelectorAll('[data-shop-queue]').length,12);
          choose('shop:Match');
          assert.equal(long.querySelectorAll('[data-shop-queue]').length,14);
          assert(view.expanded.has('Later deck'));
          assert(entry(3)===first && trigger(3)===firstViewer && move(3)===firstMove);
          assert.equal(main.querySelectorAll('[data-shop-match=true]').length,2);
          main.querySelector('.shop-clear-match').click();
          assert.equal(view.shopChoice,'all');
          assert.equal(main.querySelectorAll('[data-shop-match=true]').length,0);
          assert.equal(long.querySelectorAll('[data-shop-queue]').length,14);
          assert.equal(long.querySelector('.shop-long-more'),null);
        """)

    def test_stationary_add_button_respects_permissions_and_keeps_sheet_open(self):
        self.run_queue_js("""
          for(const admin of [false,true]){
            clear(main);state.may={admin,orders:true,see_inventory:['home']};
            const view=drawShopping(queueData([qrow('Alpha',1)])), add=view.addButton;
            assert.equal(main.querySelectorAll('.shop-queue-add').length,1);
            assert(add.closest('.page-head-buttons'));
            assert(add.matches('.btn-primary'));
            assert.equal(main.querySelector('.shop-order-add'),null);
            add.focus();add.click();const sheet=[...shopQueueSheets][0];assert(sheet);
            assert(!sheet.closed);sheet.close();
          }
          clear(main);state.may={admin:false,orders:false,see_inventory:['home']};
          drawShopping(queueData([qrow('Read only',1)]));
          assert.equal(main.querySelector('.shop-queue-add'),null);
          assert.equal(main.querySelectorAll('.shop-queue-write').length,0);
        """)

    def test_first_successful_add_keeps_add_button_stationary_enabled_and_focused(self):
        self.run_queue_js("""
          const writes=[];apiWrite=async(path,body)=>{writes.push([path,body]);return {revision:'q2',item:qrow('Alpha',1,{...body.values,name:'Alpha'})}};
          const view=drawShopping(queueData([])), add=view.addButton;
          assert(add.closest('.page-head-buttons'));
          add.focus();add.click();const sheet=[...shopQueueSheets][0];field(sheet,'name').value='Alpha';field(sheet,'quantity').value='2';
          action(sheet,'Add card').click();await settle();
          assert(sheet.closed);assert(view.addButton===add);assert(add.closest('.page-head-buttons'));assert(!add.disabled);
          assert(document.activeElement===add);assert.equal(main.querySelectorAll('.shop-queue-add').length,1);
          assert.equal(view.data.queue_revision,'q2');assert.equal(entry(1).getAttribute('data-shop-queue'),'1');
          assert.equal(writes.length,1);assert.equal(writes[0][0],'/api/shopping/queue');assert.equal(writes[0][1].expect,'q1');
          assert.equal(writes[0][1].values.quantity,2);
        """)

    def test_last_immediate_move_to_long_term_and_back_preserves_add_and_focus(self):
        self.run_queue_js("""
          const writes=[];apiWrite=async(path,body)=>{writes.push(body);return {revision:'q'+(writes.length+1)}};
          const queued=qrow('Alpha',1), view=drawShopping(queueData([queued])), add=view.addButton;
          goMove(1,'Later');await settle();
          assert(add.isConnected && add.closest('.page-head-buttons'));
          assert(document.activeElement===move(1));
          assert.equal(queued.state,'long_term');assert.equal(main.querySelectorAll('.shop-queue-add').length,1);
          goMove(1,'Ready to buy');await settle();
          assert(add.closest('.page-head-buttons'));assert(document.activeElement===move(1));
          same(writes.map(body=>[body.row,body.expect]),[[1,'q1'],[1,'q2']]);
        """)

    def test_last_immediate_remove_keeps_add_connected_and_focused(self):
        self.run_queue_js("""
          const writes=[];apiWrite=async(path,body)=>{writes.push(body);return {revision:'q2'}};
          const view=drawShopping(queueData([qrow('Alpha',1)])), add=view.addButton;
          edit(1).click();const parent=[...shopQueueSheets][0];action(parent,'Remove\u2026').click();
          const confirm=[...shopQueueSheets].at(-1);field(confirm,'reason').value='Changed purchase plan';
          action(confirm,'Remove card').click();await settle();
          assert(parent.closed && confirm.closed);assert.equal(view.data.to_buy.length,0);assert.equal(view.data.queue_revision,'q2');
          assert(add.isConnected && add.closest('.page-head-buttons'));assert(document.activeElement===add);assert(!add.disabled);
          assert(main.textContent.includes('Your purchase queue is empty.'));assert.equal(main.querySelectorAll('.shop-queue-add').length,1);
          same(writes,[{action:'remove',row:1,reason:'Changed purchase plan',expect:'q1'}]);
        """)

    def test_pending_and_conflicted_writes_keep_add_disabled(self):
        self.run_queue_js("""
          for(const conflict of [false,true]){
            clear(main);const pending=deferred(), writes=[];apiWrite=(path,body)=>{writes.push(body);return pending.promise};
            const view=drawShopping(queueData([qrow('Alpha',1,{listed_at:'A'}),qrow('Beta',2,{listed_at:'B'})])), add=view.addButton;
            goMove(1,'Later');const error=entry(1).querySelector('.form-error');
            assert(view.addButton===add && add.disabled);assert(main.querySelectorAll('.shop-queue-write').every(node=>node.disabled));
            assert.equal(writes.length,1);assert.equal(shopQueueSheet(view),null);
            if(conflict)pending.reject(new ApiError(409,'Saved queue changed'));else pending.resolve({revision:'q2'});await settle();
            assert(view.addButton===add);assert.equal(writes.length,1);
            if(conflict){assert(view.stale && add.disabled);assert(error.isConnected && !error.hidden);assert(error.textContent.includes('Saved queue changed'));
              assert(main.querySelectorAll('.shop-queue-write').every(node=>node.disabled));assert.equal(shopQueueSheet(view),null);assert.equal(view.data.queue_revision,'q1')}
            else{assert(!add.disabled);assert.equal(view.data.queue_revision,'q2');assert.equal(view.data.to_buy[0].state,'long_term')}
          }
        """)

    def test_profile_route_and_detached_controls_cannot_open_add_sheets_or_mutate_queue(self):
        self.run_queue_js("""
          for(const departure of ['profile','route','detached']){
            clear(main);state.profile=state.profiles[0];
            const view=drawShopping(queueData([qrow('Current',1,{listed_at:'Shop'})]));
            const radio=main.querySelectorAll('.shop-store-radio').find(n=>n.value==='shop:Shop');
            const add=view.addButton, before=entries(), source=JSON.stringify(view.data.to_buy);
            if(departure==='profile')state.profile=state.profiles[1];else if(departure==='route')routeToken++;else clear(main);
            radio.checked=true;radio.fire('change');add.click();
            assert.equal(view.shopChoice,'all');assert.equal(shopQueueSheets.size,0);
            assert.equal(JSON.stringify(view.data.to_buy),source);assert.equal(view.data.queue_revision,'q1');
            if(departure!=='detached')sameNodes(entries(),before);else assert.equal(main.children.length,0);
          }
        """)
