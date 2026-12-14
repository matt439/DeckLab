"""Intact-product review links validate and group payloads cleanly, and deck selection changes keep URL/heading fresh."""
import unittest

from decklab.tests import test_assembly_completion_ui as completion
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, 'Node.js is not installed')
class AssemblyProductReviewUiTests(unittest.TestCase):
    def run_js(self, scenario):
        completion.AssemblyCompletionUiTests.run_js(self, r'''
          const product={id:'opaque-product-stem',title:'Verified intact product',deck_id:'product/opaque-product-stem/actual-deck'};
          const holder=(extra={})=>({id:'holder-id-is-not-a-deck-route',title:'Holding record',quantity:2,intact_product:{...product},...extra});
          const row=(extra={})=>({name:'Alpha',missing:2,waiting:0,held_elsewhere:[holder()],...extra});
          const productPlan=(extra={})=>({...plan(),rows:[row()],ready:false,totals:{missing:2,waiting:0},...extra});
          const openProductPlan=async data=>{const view=drawAssembly(data||productPlan(),routeToken);await settle();return view;};
          const reviewLink=view=>view.results.querySelector('.pack-intact-products').querySelector('a');
          const recipe=()=>[{id:'casual/a',version:'owned',sideboard:{Beta:1}},{id:'casual/b',version:'target',sideboard:{}}];
          const chosenPlan=()=>productPlan({decks:[item('casual/a','owned'),item('casual/b','target')],selections:recipe(),
            choices:[{id:'casual/a',title:'Elves',status:'building',versions:['target','owned'],sideboards:{owned:[{name:'Beta',quantity:3}]}},
              {id:'casual/b',title:'Burn',status:'building',versions:['target','owned']}]});
          const primary=(link,extra={})=>link.fire('click',{button:0,detail:1,...extra});
        ''' + scenario)

    def test_only_explicit_valid_product_payloads_supply_grouped_short_or_waiting_review_links(self):
        self.run_js(r'''
          const view=await openProductPlan(productPlan({rows:[
            row(),row({name:'Beta',missing:0,waiting:3,held_elsewhere:[holder({quantity:4})]}),
            row({name:'Ready',missing:0,waiting:0}),
            row({name:'Unverified',held_elsewhere:[holder({id:'product/guessable',intact_product:undefined})]})]}));
          const part=view.results.querySelector('.pack-intact-products');assert(part);
          assert.equal(part.querySelectorAll('a').length,1);assert(part.textContent.includes('2 x Alpha held in this product'));
          assert(part.textContent.includes('4 x Beta held in this product'));assert(!part.textContent.includes('Ready'));
          assert(!part.textContent.includes('Unverified'));assert(part.textContent.includes('saved packing checklist will reopen'));
          assert.equal(reviewLink(view).getAttribute('href'),deckHref(product.deck_id));
          for(const intact_product of [null,[],{}, {...product,title:''},{...product,deck_id:'casual/guess'},
            {...product,deck_id:'product/a?extra=1'},{...product,id:12},{...product,title:'Bad\nname'}]) {
            assert.equal(packIntactProduct(holder({intact_product})),null);
          }
          assert.equal(packIntactProduct(holder({intact_product:undefined,id:'product/looks-like-one'})),null);
          assert.equal(view.results.querySelectorAll('.pack-intact-products').length,1);
        ''')

    def test_one_physical_product_groups_its_multiple_generated_deck_routes(self):
        self.run_js(r'''
          const other={...product,deck_id:'product/opaque-product-stem/second-actual-deck'};
          const view=await openProductPlan(productPlan({rows:[row({held_elsewhere:[holder(),holder({intact_product:other})]})]}));
          const part=view.results.querySelector('.pack-intact-products');assert.equal(part.querySelectorAll('a').length,1);
          assert(part.textContent.includes('4 x Alpha held in this product'));
          assert.equal(reviewLink(view).getAttribute('href'),deckHref(product.deck_id));
        ''')

    def test_review_link_uses_plain_navigation_without_one_shot_return_state(self):
        self.run_js(r'''
          const data=chosenPlan(),view=await openProductPlan(data),before=JSON.stringify(data);
          assert.equal(typeof packProductReviewReturn,'undefined');
          const event=primary(reviewLink(view));assert(!event.defaultPrevented);
          assert.equal(reviewLink(view).getAttribute('href'),deckHref(product.deck_id));
          assert.equal(JSON.stringify(data),before);
        ''')

    def test_changing_selection_clears_stale_deck_query_and_updates_heading(self):
        self.run_js(r'''
          location.hash='#/assembly?deck=casual%2Fa';
          const replaced=[];
          history.replaceState=(s,t,url)=>{replaced.push(url);location.hash=url;};
          const data=plan([item('casual/a')]);
          data.choices=[{id:'casual/a',title:'Elves',status:'building',versions:['target']},
            {id:'casual/b',title:'Burn',status:'building',versions:['target']}];
          const view=drawAssembly(data,routeToken);await settle();
          assert.equal(view.headSlot.querySelector('h1').textContent,'Build deck');
          assert(view.headSlot.querySelector('a').textContent.includes('Elves'));
          view.selected.push({id:'casual/b',version:'target'});
          packChanged(view);
          same(replaced,['#/assembly']);
          assert.equal(location.hash,'#/assembly');
          assert.equal(view.hash,'#/assembly');
          assert.equal(view.headSlot.querySelector('h1').textContent,'Pack decks');
          assert(view.headSlot.querySelector('a').textContent.includes('Collection'));
        ''')

    def test_failed_initial_preview_keeps_recipe_for_explicit_retry_without_replaying_old_plan(self):
        self.run_js(r'''
          const expected=recipe();let fail=true;const previews=[];
          mockApi((path,body)=>{assert.equal(path,'/api/assembly/preview');previews.push(body);
            if(fail)throw Error('Fixture preview unavailable');return chosenPlan();});
          const initial=chosenPlan(),view=drawAssembly(initial,routeToken,expected);await settle();
          same(view.selected,expected);assert.equal(view.data,null);assert.equal(view.results.querySelector('.pack-deck'),null);
          assert(view.results.textContent.includes('Your decks are still chosen'));
          const retry=view.results.querySelector('button');assert.equal(retry.textContent,'Try again');fail=false;retry.click();await settle();
          assert.equal(previews.length,2);same(previews[1],{decks:expected});assert(view.results.querySelector('.pack-deck'));
          assert(view.progress.loaded);
          retry.disabled=false;retry.click();await settle();assert.equal(previews.length,2);
        ''')
