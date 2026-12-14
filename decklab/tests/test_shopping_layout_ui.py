"""Shopping's P1 frame: pane ownership without changing buying decisions or write lifecycles."""
import re
import unittest

from decklab.tests import test_shopping_ui, test_shopping_queue_manage_ui
from decklab.tests.test_workspace_ui import NODE, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingLayoutUiTests(unittest.TestCase):
    run_js = test_shopping_ui.ShoppingInteractionTests.run_js
    run_queue_js = test_shopping_queue_manage_ui.ShoppingQueueManagementInteractionTests.run_queue_js

    def test_existing_sections_belong_to_their_shopping_tasks(self):
        self.run_js(r"""
          state.may={admin:true,orders:true,receipts:true};
          const pending=order(),past=order({id:'past',status:'received',components:[component({status:'received'})]});
          const queued=[row('Alpha',{queue_row:1,listed_at:'Shop'}),row('Beta',{queue_row:2,state:'long_term',listed_at:'Shop'})];
          const data={...empty,queue_revision:'q1',to_buy:queued,orders:[pending,past],
            checks:[{order_id:'past',component_id:'cards',status:'received',text:'Check token'}]};
          const view=drawShopping(data),buy=main.querySelector('.shop-detail-pane');
          assert(buy.contains(main.querySelector('#shop-combined')));
          assert.equal(main.querySelector('.shop-list-pane'),null);
          assert.equal(main.querySelector('.shop-queue-pane'),null);
          assert.equal(main.querySelector('.shop-jumps'),null);assert.equal(view.data.to_buy,queued);
          location.hash='#/shopping?view=queue';clear(main);drawShopping(data);
          const qpane=main.querySelector('.shop-queue-pane');
          for(const id of ['shop-to-buy','shop-later','shop-by-shop'])
            assert(qpane.contains(main.querySelector('#'+id)),id);
          assert.equal(qpane.querySelector('.shop-research'),null);
          same(qpane.querySelectorAll('.shop-queue-edit').map(node=>Number(node.dataset.queueRow)),[1,2]);
          location.hash='#/shopping?view=orders';clear(main);drawShopping(data);
          const deliveries=main.querySelector('.shop-list-pane');
          for(const id of ['shop-on-the-way','shop-follow-ups'])assert(deliveries.contains(main.querySelector('#'+id)),id);
          assert(deliveries.querySelector('.shop-history'));assert.equal(main.querySelector('.shop-detail-pane'),null);
        """)

    def test_empty_and_populated_queue_keep_the_queue_pane_and_add_button_available(self):
        self.run_queue_js(r"""
          for(const category of ['ready','long_term']){
            clear(main);const writes=[];
            apiWrite=async(path,body)=>{writes.push(body);return saved(body,
              body.action==='add'?row('Alpha',{...body.values,name:'Alpha',quantity:1}):null,'q'+writes.length);};
            drawShopping({...queueData([]),shopping_decks:[{id:'casual/otters',title:'Otters'}]});
            const layout=main.querySelector('.shop-layout'),pane=main.querySelector('.shop-queue-pane');
            assert(layout.contains(pane));assert(main.querySelector('.shop-queue-add'));
            const sheet=openAdd();type(sheet,'name','Alpha');field(sheet,'state').value=category;
            action(sheet,'Add card').click();await settle();
            assert(pane.querySelector(category==='ready'?'#shop-to-buy':'#shop-later'));
            const parent=openDetails(1);action(parent,'Remove\u2026').click();const confirm=latestSheet();
            type(confirm,'reason','No longer needed');action(confirm,'Remove card').click();await settle();
            assert.equal(main.querySelector('.shop-layout'),layout);assert.equal(main.querySelector('.shop-queue-pane'),pane);
            assert.equal(pane.querySelectorAll('[data-shop-queue]').length,0);
            assert(main.querySelector('.shop-queue-add'));assert.equal(writes.length,2);
          }
        """)

    def test_delivery_only_hides_the_detail_pane_and_keeps_read_only_delivery_details(self):
        self.run_js(r"""
          location.hash='#/shopping?view=orders';
          state.may={admin:false,orders:false,receipts:false};drawShopping({...empty,queue_revision:'q1',orders:[order()]});
          const left=main.querySelector('.shop-list-pane'),right=main.querySelector('.shop-detail-pane');
          assert(left.querySelector('.shop-delivery'));assert.equal(right,null);
          assert.equal(left.querySelector('.shop-receive'),null);
          const link=left.querySelector('.shop-delivery').querySelector('.actions').querySelector('a');
          assert.equal(link.textContent,'Delivery details');assert(link.getAttribute('href').startsWith('#/receipt?order='));
          assert.equal(main.querySelector('.shop-order-add'),null);assert.equal(main.querySelector('.shop-queue-add'),null);
          assert(!main.querySelector('#shop-combined'));
        """)

    def test_order_and_queue_actions_appear_in_their_own_tasks_with_the_existing_permissions(self):
        self.run_js(r"""
          for(const [may,newOrder,addCard] of [[{admin:true,orders:true},true,true],[{admin:false,orders:true},false,true],
              [{admin:false,orders:false},false,false]]){
            clear(main);state.may=may;location.hash='#/shopping?view=orders';drawShopping({...empty,queue_revision:'q1'});
            const orderButton=main.querySelector('.shop-order-add');
            assert.equal(!!orderButton,newOrder);assert(!main.querySelector('.shop-queue-add'));
            if(orderButton)assert(orderButton.matches('.btn-primary'));
            const links=main.querySelector('.shop-tasks').querySelectorAll('a');
            same(links.map(a=>a.dataset.shopTask),['buy','want','queue','orders']);
            assert.equal(links[3].getAttribute('aria-current'),'page');
            location.hash=links[2].getAttribute('href');clear(main);drawShopping({...empty,queue_revision:'q1'});
            const addButton=main.querySelector('.shop-queue-add');
            assert.equal(!!addButton,addCard);assert(!main.querySelector('.shop-order-add'));
            if(addButton)assert(addButton.matches('.btn-primary'));
            location.hash=links[0].getAttribute('href');clear(main);drawShopping({...empty,queue_revision:'q1'});
            assert(main.querySelector('#shop-combined'));assert(!main.querySelector('.shop-queue-add'));
          }
          clear(main);state.may={admin:true,orders:true};drawShopping(empty);
          assert.equal(main.querySelector('.shop-order-add'),null);assert.equal(main.querySelector('.shop-queue-add'),null);
        """)


class ShoppingLayoutStyleTests(unittest.TestCase):
    def test_active_task_fills_the_layout_and_inactive_task_is_hidden(self):
        css=(WEB/'shopping.css').read_text(encoding='utf-8')
        initial=re.search(r'\.shop-layout \{([^}]+)\}',css).group(1)
        self.assertNotIn('grid-template-columns',initial)
        self.assertIn('.shop-main[hidden], .shop-side[hidden] { display: none; }',css)
        self.assertNotIn('.shop-jumps',css)
        self.assertNotIn('.shop-research',css)
        self.assertNotRegex(css,r'@media \(min-width: (?:1000|1281|1600)px\) \{\n\s*\.shop-layout')
        self.assertIn('min-width: 0',re.search(r'\.shop-main, \.shop-side \{([^}]+)\}',css).group(1))
