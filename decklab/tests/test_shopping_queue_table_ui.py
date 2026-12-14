"""The unified responsive purchase queue preserves group order, full metadata, and write guards."""
import unittest

from decklab.tests import test_shopping_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingQueueTableInteractionTests(unittest.TestCase):
    run_js = test_shopping_ui.ShoppingInteractionTests.run_js

    def run_queue_js(self, scenario):
        self.run_js("""
          state.may = {admin: true, orders: true, see_inventory: ['home']};
          const cardData = name => ({name, type_line:'Creature', mana_cost:'', img:'/img/test/1/normal', img_small:'/img/test/1/small'});
          const data = queue => ({...empty, queue_revision:'q1', to_buy:queue});
          const qrow = (name, n, extra={}) => row(name, {queue_row:n, card:cardData(name), ...extra});
          const entry = n => main.querySelectorAll('[data-shop-queue]').find(node=>Number(node.getAttribute('data-shop-queue'))===n);
          const edit = n => main.querySelectorAll('.shop-queue-edit').find(node=>Number(node.dataset.queueRow)===n);
          const move = n => main.querySelectorAll('.shop-category-move').find(node=>Number(node.dataset.queueRow)===n);
          const viewTrigger = n => entry(n).querySelector('.card-row');
          const choose = value => { const radio=main.querySelectorAll('.shop-store-radio').find(node=>node.value===value);
            radio.checked=true; radio.fire('change'); return radio; };
          const goMove = (n, label) => {move(n).click(); entry(n).querySelectorAll('[role=menuitem]').find(node=>node.textContent===label).click();};
          const settle = async () => {for(let i=0;i<8;i++) await Promise.resolve();};
          const deferred = () => {let resolve,reject; const promise=new Promise((a,b)=>{resolve=a;reject=b}); return {promise,resolve,reject};};
          toast=()=>{};
        """ + scenario)

    def test_unified_queue_renders_groups_exact_intent_and_visible_research_facts(self):
        self.run_queue_js("""
          const queue=[qrow('Deferred',1,{state:'deferred',quantity:4}),
            qrow('Reprint',2,{state:'waiting_for_reprint', printing:'exact',set:'fdn',collector_number:'7',finish:'foil'}),
            qrow('Ready',3,{listed_aud:'0',listed_at:' Store ',checked:'2026-10-24',in_stock:'yes',deck:{id:'casual/otters',title:'Otters'}}),
            qrow('Stock',4,{state:'waiting_for_stock',in_stock:'no'}), qrow('Unknown',5,{state:'legacy',card:null})];
          const before=JSON.stringify(queue); drawShopping(data(queue));
          assert.equal(main.querySelector('.shop-queue-table'), null, 'no dual table DOM');
          // Ready to buy has no redundant "Ready · 1 row" sub-header; Waiting / Deferred / Unknown groups keep clear headings.
          const waitingGroups = main.querySelectorAll('.shop-queue-group');
          same(waitingGroups.map(node => node.querySelector('h3').textContent),
            ['Waiting \u00b7 2 rows', 'Deferred \u00b7 1 row', 'State not recorded \u00b7 1 row']);
          same(main.querySelectorAll('[data-shop-queue]').map(node=>Number(node.getAttribute('data-shop-queue'))), [3,2,4,1,5]);
          assert(entry(3).textContent.includes('A$0.00'));
          assert(entry(3).textContent.includes('Store'));
          assert(entry(3).textContent.includes('In stock when checked'));
          assert.equal(entry(3).querySelector('.shop-queue-deck').getAttribute('href'),'#/deck?id=casual%2Fotters&v=target');
          assert.equal(entry(2).querySelector('.shop-printing-meta').querySelector('.sr-only').textContent,'Exact: FDN 7 foil');
          assert.equal(entry(2).querySelector('.chip-foil').textContent,'Foil');
          assert(entry(2).textContent.includes('Waiting for reprint'));
          assert(entry(4).textContent.includes('Out of stock when checked'));
          assert(entry(5).textContent.includes('Not checked at a shop yet'));
          assert.equal(main.querySelectorAll('[data-viewer]').length,4);
          assert.equal(main.querySelectorAll('.shop-queue-edit').length,5);
          assert.equal(JSON.stringify(queue),before);
        """)

    def test_viewer_close_returns_to_same_trigger_and_notes_are_visible_inline(self):
        self.run_queue_js("""
          drawShopping(data([qrow('Alpha',1,{notes:'Keep this note'})]));
          const trigger=viewTrigger(1);
          assert.equal(trigger.getAttribute('aria-label'),'Alpha, 1 copy');
          assert.equal(entry(1).querySelector('.shop-queue-notes').textContent,'Keep this note');
          const group=viewerGroup(trigger); openCardViewer(group.items,group.index,{trigger});
          assert(viewerState.trigger===trigger);
          viewerClosed(); assert(document.activeElement===trigger);
          assert.equal(main.querySelectorAll('.shop-queue-write').filter(node=>Number(node.dataset.queueRow)===1).length,2);
          assert.equal(main.querySelectorAll('[data-viewer]').length,1);
        """)

    def test_pending_move_and_matching_reveal_keep_writes_disabled_and_focus_saved_row(self):
        self.run_queue_js("""
          const pending=deferred(), writes=[];
          apiWrite=(path,body)=>{writes.push(body);return pending.promise};
          const queue=[qrow('Now',1),...Array.from({length:14},(_,i)=>qrow('Later '+i,i+2,
            {state:'long_term',for:'Later',listed_at:i===13?'Shop':'Other'}))];
          const view=drawShopping(data(queue)); goMove(1,'Long-term plan');
          choose('shop:Shop');
          assert.equal(main.querySelectorAll('[data-shop-queue]').length,15);
          assert(main.querySelectorAll('.shop-queue-write').every(node=>node.disabled));
          pending.resolve({revision:'q2'}); await settle();
          assert.equal(view.data.queue_revision,'q2'); assert.equal(queue[0].state,'long_term');
          assert(document.activeElement===move(1)); assert(!move(1).disabled);
          assert(move(1).scrolled>0); assert.equal(writes[0].row,1); assert.equal(writes[0].expect,'q1');
          assert.equal(main.querySelectorAll('[data-viewer]').length,15);
        """)

    def test_conflict_alert_and_retry_keep_writes_disabled(self):
        self.run_queue_js("""
          const pending=deferred(); apiWrite=()=>pending.promise;
          drawShopping(data([qrow('Alpha',1)])); goMove(1,'Deferred');
          const error=entry(1).querySelector('.form-error');
          pending.reject(Object.assign(new Error('Changed elsewhere'),{status:409})); await settle();
          assert(error.isConnected); assert(!error.hidden); assert(error.textContent.includes('Changed elsewhere'));
          assert(main.querySelectorAll('.shop-queue-write').every(node=>node.disabled));
          assert(error.querySelector('button').isConnected);
          assert.equal(entry(1).getAttribute('data-shop-queue'),'1');
        """)

    def test_longterm_matching_reveals_and_clear_keeps_expansion(self):
        self.run_queue_js("""
          const queue=['A','B'].flatMap((group,g)=>Array.from({length:14},(_,i)=>qrow(group+i,g*14+i+1,
            {state:'long_term',for:group,listed_at:i===13?'Shop':'Other'})));
          drawShopping(data(queue)); const first=viewTrigger(1), firstMove=move(1);
          assert.equal(main.querySelectorAll('[data-shop-queue]').length,24);
          choose('shop:Shop'); assert.equal(main.querySelectorAll('[data-shop-queue]').length,28);
          assert(viewTrigger(1)===first && move(1)===firstMove);
          assert.equal(main.querySelectorAll('[data-shop-match=true]').length,2);
          main.querySelector('.shop-clear-match').click();
          assert.equal(main.querySelectorAll('[data-shop-queue]').length,28);
          assert.equal(main.querySelectorAll('[data-shop-match=true]').length,0);
          assert.equal(main.querySelectorAll('.shop-long-more').length,0);
          assert.equal(main.querySelectorAll('[data-viewer]').length,28);
          assert.equal(document.activeElement.value,'all');
        """)

    def test_readonly_and_unknown_card_rows_render_no_write_controls(self):
        self.run_queue_js("""
          state.may.admin=false; state.may.orders=false;
          drawShopping(data([qrow('Unknown card',1,{card:null,notes:'Keep this instruction',listed_at:'Secret shop'})]));
          const textRow=viewTrigger(1);
          assert.equal(textRow.tag,'div'); assert.equal(textRow.getAttribute('tabindex'),'-1');
          assert.equal(entry(1).querySelector('.shop-queue-notes').textContent,'Keep this instruction');
          assert.equal(main.querySelectorAll('.shop-queue-write').length,0);
          assert.equal(main.querySelectorAll('[data-viewer]').length,0);
        """)

    def test_remove_renumbers_rows_and_next_move_uses_saved_revision(self):
        self.run_queue_js("""
          const queue=[qrow('Alpha',1),qrow('Beta',2)], writes=[];
          apiWrite=async(path,body)=>{writes.push(body);return {revision:'q'+(writes.length+1)}};
          const view=drawShopping(data(queue)), old=move(2);
          edit(1).click(); const sheet=[...shopQueueSheets][0];
          await shopSaveQueue(view,sheet,sheet.queueError,{action:'remove',row:1,reason:'Duplicate'},queue[0]);
          assert.equal(queue.length,1); assert.equal(queue[0].name,'Beta'); assert.equal(queue[0].queue_row,1);
          assert.equal(view.data.queue_revision,'q2'); assert(!old.isConnected);
          goMove(1,'Deferred'); await settle();
          assert.equal(writes[1].row,1); assert.equal(writes[1].expect,'q2');
          assert.equal(queue[0].state,'deferred'); assert.equal(view.data.queue_revision,'q3');
          assert(document.activeElement===move(1)); assert(move(1).scrolled>0);
        """)

    def test_full_saved_words_and_deck_titles_remain_untruncated(self):
        self.run_queue_js("""
          const shop='A shop name long enough to wrap across several lines',
            purpose='An unlinked saved deck purpose that is much longer than its column',
            title='A linked deck title longer than its column';
          drawShopping(data([qrow('Alpha',1,{for:purpose,listed_at:shop,state:'waiting_for_reprint',
            printing:'exact',set:'fdn',collector_number:'123',finish:'foil',checked:'2026-10-24',in_stock:'no'}),
            qrow('Beta',2,{deck:{id:'casual/long-title',title}})]));
          assert(entry(1).textContent.includes(purpose));
          assert(entry(1).textContent.includes(shop));
          const deck=entry(2).querySelector('.shop-queue-deck');
          assert.equal(deck.textContent,title);
          assert.equal(deck.getAttribute('href'),'#/deck?id=casual%2Flong-title&v=target');
          assert.equal(entry(1).querySelector('.shop-printing-meta').querySelector('.sr-only').textContent,'Exact: FDN 123 foil');
          assert.equal(entry(1).querySelector('.chip-foil').textContent,'Foil');
          assert(entry(1).textContent.includes('Out of stock when checked'));
          choose('shop:'+shop); assert.equal(entry(1).getAttribute('data-shop-match'),'true');
          assert.equal(viewerGroup(viewTrigger(1)).items.length,2);
        """)
