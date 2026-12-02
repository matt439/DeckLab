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
          for(const id of ['shop-combined','shop-to-buy','shop-long-term','shop-by-shop'])
            assert(buy.contains(main.querySelector('#'+id)),id);
          assert.equal(main.querySelector('.shop-list-pane'),null);
          assert.equal(buy.querySelector('.shop-research').getAttribute('open'),null);
          same(buy.querySelectorAll('.shop-queue-edit').map(node=>Number(node.dataset.queueRow)),[1,2]);
          assert(main.querySelector('.shop-jumps'));assert.equal(view.data.to_buy,queued);
          location.hash='#/shopping?view=orders';clear(main);drawShopping(data);
          const deliveries=main.querySelector('.shop-list-pane');
          for(const id of ['shop-on-the-way','shop-follow-ups'])assert(deliveries.contains(main.querySelector('#'+id)),id);
          assert(deliveries.querySelector('.shop-history'));assert.equal(main.querySelector('.shop-detail-pane'),null);
        """)

    def test_stacked_jump_moves_keyboard_focus_without_changing_the_route(self):
        self.run_js(r"""
          drawShopping({...empty,to_buy:[row('Alpha',{queue_row:1})],orders:[order()]});
          const target=main.querySelector('#shop-to-buy'),nav=main.querySelector('.shop-jumps');
          const link=nav.querySelectorAll('a').find(node=>node.getAttribute('href')==='#shop-to-buy');
          link.focus();const event=link.fire('click');
          assert(event.defaultPrevented);assert.equal(location.hash,'#/shopping');
          assert.equal(document.activeElement,target);assert.equal(target.getAttribute('tabindex'),'-1');
          assert(target.scrolled);clear(main);link.fire('click');
          assert.equal(location.hash,'#/shopping','a stale jump does not route away');
        """)

    def test_shortcuts_group_primary_counts_and_keep_secondary_destinations_in_one_disclosure(self):
        self.run_js(r"""
          const parts=[
            {id:'shop-on-the-way',label:'On the way',count:2,number:2},
            {id:'shop-to-buy',label:'To buy',count:4,number:4},
            {id:'shop-waiting',label:'Waiting / later',count:7,number:7},
            {id:'shop-combined',label:'Cards to buy',count:true,number:36},
            {id:'shop-by-shop',label:'By shop',count:4,number:0},
            {id:'shop-follow-ups',label:'Follow-ups',count:2,number:2},
            {id:'shop-long-term',label:'Long-term plan',count:0,number:0}];
          const nav=shopJumps(parts);main.append(nav);
          same(nav.querySelector('.shop-jump-primary').querySelectorAll('a').map(a=>a.getAttribute('href')),
            parts.slice(0,4).map(p=>'#'+p.id));
          const more=nav.querySelector('.shop-jump-more');
          assert.equal(more.tag,'details');assert.equal(more.getAttribute('open'),null);
          assert.equal(more.querySelector('summary').textContent,'More sections');
          same(more.querySelectorAll('a').map(a=>a.getAttribute('href')),['#shop-by-shop','#shop-follow-ups']);
          const first=nav.querySelector('a');assert.equal(first.textContent,'On the way\u00a02');
          assert.equal(first.querySelector('.shop-jump-count').closest('a'),first);
          assert.equal(nav.querySelector('.shop-count'),null,'counts have no separate badge');
          const heading=el('h2',{id:'shop-follow-ups',text:'Follow-ups'});main.append(heading);
          more.setAttribute('open','');more.querySelectorAll('a')[1].click();
          assert.equal(document.activeElement,heading);assert.equal(location.hash,'#/shopping');
          assert.equal(more.getAttribute('open'),'','jumping does not reset the local disclosure');
        """)

    def test_shortcuts_handle_unavailable_counts_and_secondary_only_content(self):
        self.run_js(r"""
          const nav=shopJumps([
            {id:'shop-combined',label:'Cards to buy',count:true,number:0},
            {id:'shop-to-buy',label:'To buy',count:1,number:1}]);
          assert.equal(nav.querySelector('.shop-jump-more'),null);
          same(nav.querySelectorAll('a').map(a=>a.textContent),['Cards to buy','To buy']);
          const secondary=shopJumps([
            {id:'shop-by-shop',label:'By shop',count:1,number:0},
            {id:'shop-long-term',label:'Long-term plan',count:1,number:0}]);
          assert.equal(secondary.querySelector('details'),null,'secondary-only pages expose their destinations');
          assert.equal(secondary.querySelectorAll('a').length,2);
          assert.equal(shopJumps([{id:'shop-to-buy',label:'To buy',count:1,number:1}]),null);
        """)

    def test_empty_and_populated_queue_keep_the_deck_chooser_available(self):
        self.run_queue_js(r"""
          for(const category of ['ready','long_term']){
            clear(main);const writes=[];
            apiWrite=async(path,body)=>{writes.push(body);return saved(body,
              body.action==='add'?row('Alpha',{...body.values,name:'Alpha',quantity:1}):null,'q'+writes.length);};
            drawShopping({...queueData([]),shopping_decks:[{id:'casual/otters',title:'Otters'}]});
            const layout=main.querySelector('.shop-layout'),pane=main.querySelector('.shop-detail-pane');
            assert(layout.contains(pane));assert(pane.querySelector('.shop-combined-choose'));
            const sheet=openAdd();type(sheet,'name','Alpha');field(sheet,'state').value=category;
            action(sheet,'Add card').click();await settle();
            assert(pane.querySelector(category==='ready'?'#shop-to-buy':'#shop-long-term'));
            const parent=openDetails(1);action(parent,'Remove\u2026').click();const confirm=latestSheet();
            type(confirm,'reason','No longer needed');action(confirm,'Remove card').click();await settle();
            assert.equal(main.querySelector('.shop-layout'),layout);assert.equal(main.querySelector('.shop-detail-pane'),pane);
            assert(pane.querySelector('.shop-combined-choose'));assert.equal(pane.querySelectorAll('[data-shop-queue]').length,0);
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
            assert.equal(links[1].getAttribute('aria-current'),'page');
            location.hash=links[0].getAttribute('href');clear(main);drawShopping({...empty,queue_revision:'q1'});
            const addButton=main.querySelector('.shop-queue-add');
            assert.equal(!!addButton,addCard);assert(!main.querySelector('.shop-order-add'));
            if(addButton)assert(!addButton.matches('.btn-primary'));
            assert(main.querySelector('#shop-combined'));
          }
          clear(main);state.may={admin:true,orders:true};drawShopping(empty);
          assert.equal(main.querySelector('.shop-order-add'),null);assert.equal(main.querySelector('.shop-queue-add'),null);
        """)


class ShoppingLayoutStyleTests(unittest.TestCase):
    def test_active_task_fills_the_layout_and_inactive_task_is_hidden(self):
        css=(WEB/'shopping.css').read_text(encoding='utf-8')
        initial=re.search(r'\.shop-layout \{([^}]+)\}',css).group(1)
        self.assertNotIn('grid-template-columns',initial)
        self.assertIn('.shop-main[hidden], .shop-side[hidden], .shop-research[hidden] { display: none; }',css)
        self.assertIn('.shop-jumps { display: none; }',css.split('@media (min-width: 1281px)',1)[1])
        self.assertNotRegex(css,r'@media \(min-width: (?:1000|1281|1600)px\) \{\n\s*\.shop-layout')
        self.assertIn('min-width: 0',re.search(r'\.shop-main, \.shop-side \{([^}]+)\}',css).group(1))
