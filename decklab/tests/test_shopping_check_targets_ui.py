"""Arrival checks stay part-level in Edit order; row targeting was removed with tile check injection.

Node DOM/API doubles only; no real order, browser or database writes.
"""
import unittest

from decklab.tests import test_shopping_order_edit_ui as support
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingCheckTargetsUiTests(unittest.TestCase):
    run_js = support.ShoppingOrderEditInteractionTests.run_js

    def target_js(self, scenario):
        support.ShoppingOrderEditInteractionTests.edit_js(self, r'''
          const payloadHash='a'.repeat(64), rowHashes=['b'.repeat(64),'c'.repeat(64)];
          const targetCardRow=(extra={})=>({name:'Fixture Card',set:'fdn',collector_number:'227',finish:'nonfoil',
            quantity:'2',condition:'',language:'',notes:'',...extra});
          const cardPart=(extra={})=>component({checks:['Confirm the art','Check the reverse'],
            edit_rows:[targetCardRow(),targetCardRow({set:'tst',collector_number:'9',finish:'foil',quantity:'1'})],
            check_targeting:{available:true,payload_sha256:payloadHash,row_sha256s:[...rowHashes]},...extra});
          const openCheck=(part=cardPart(),number=null)=>{
            clear(main);
            const targetOrder={...pending,components:[part]},view=drawShopping({...data,orders:[targetOrder]});
            const parent=shopOrderEditSheet(targetOrder,view);
            assert(parent,'Target order editor opens');
            if(number===null)button(parent.body,'Add check\u2026').click();
            else parent.body.querySelectorAll('button').filter(node=>node.textContent==='Withdraw\u2026')[number-1].click();
            return{sheet:latest(),part,parent,view};
          };
          const hasSave=sheet=>sheet.foot.querySelectorAll('button').some(node=>node.textContent==='Save change');
        ''' + scenario)

    def test_add_check_is_part_level_only_without_row_targeting_select(self):
        self.target_js(r'''
          const {sheet}=openCheck(),writes=[];apiWrite=async(path,body)=>{writes.push([path,body]);return previewAnswer;};
          assert.equal(sheet.body.querySelector('[data-order-change-field=check_target]'),null);
          type(sheet,'check','A general inspection');action(sheet,'Preview change').click();await settle();
          same(writes,[['/api/shopping/order/change/preview',{expect:'revision-1',order:pending.id,action:'checks',component:'cards',add:['A general inspection']}]]);
          assert.equal(writes[0][1].target,undefined);
          assert(hasSave(sheet));assert.equal(sheet.body.querySelector('.shop-order-check-target'),null);
        ''')

    def test_general_text_blur_keeps_the_pointer_down_preview_button_and_previews_once(self):
        self.target_js(r'''
          const {sheet}=openCheck(),writes=[];apiWrite=async(path,body)=>{writes.push([path,body]);return previewAnswer;};
          type(sheet,'check','A general inspection');
          const preview=action(sheet,'Preview change');preview.fire('pointerdown');
          field(sheet,'check').fire('change');
          assert.equal(action(sheet,'Preview change'),preview);assert(preview.isConnected);
          preview.fire('pointerup');preview.click();await settle();
          assert.equal(writes.length,1);assert.equal(writes[0][1].target,undefined);assert(hasSave(sheet));
        ''')

    def test_withdraw_and_late_preview_guards_stay_enforced(self):
        self.target_js(r'''
          const {sheet}=openCheck(cardPart(),1),writes=[];
          apiWrite=async(path,body)=>{writes.push([path,body]);return previewAnswer;};
          assert.equal(sheet.body.querySelector('[data-order-change-field=check_target]'),null);
          action(sheet,'Preview change').click();await settle();
          same(writes,[['/api/shopping/order/change/preview',{expect:'revision-1',order:pending.id,action:'checks',component:'cards',withdraw:[1]}]]);
          assert(hasSave(sheet));
        ''')


if __name__ == "__main__":
    unittest.main()
