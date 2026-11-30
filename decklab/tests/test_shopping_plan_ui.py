"""Shopping's Baskets with postage and the fewest-shops plan, and Settings' Shops' postage, under Node (E5-S27).

Run: python scripts/test_fixtures.py decklab.tests.test_shopping_plan_ui
Nothing is read or written: answers are supplied, writes are recorded fakes.
"""
import json
import subprocess
import unittest

from decklab.tests import test_shopping_baskets_ui, test_shopping_ui
from decklab.tests.test_shell_ui import SETUP as SHELL
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

PLAN = r"""
  const planShop = (key, shop, rows, extra = {}) => ({key, shop, rows, subtotal_aud: '3.70', unpriced: 0,
    cards: rows.reduce((n, r) => n + r.copies, 0), postage: {postage_aud: '8.00', free_over_aud: null, charged_aud: '8.00',
    free: false, short_by_aud: null, at_least: false, known: true}, ...extra});
  const planRow = (name, number, copies = 1, line_aud = '1.00') => ({queue_row: number, name, quantity: String(copies),
    state: 'ready', for: 'Otters', printing: 'any', set: '', collector_number: '', finish: '', copies, line_aud});
  const option = (shops, extra = {}) => ({shops, keys: shops.map(s => s.key), cards: 3, uncovered: [], cards_aud: '3.70',
    unpriced: 0, postage_aud: '8.00', postage_unknown: [], total_aud: '11.70', ...extra});
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShoppingPlanTests(unittest.TestCase):
    run_js = test_shopping_ui.ShoppingInteractionTests.run_js
    run_baskets_js = test_shopping_baskets_ui.ShoppingBasketsTests.run_baskets_js

    def test_plan_names_the_fewest_shops_and_the_card_by_card_way(self):
        self.run_baskets_js(PLAN + r"""
          const mtgRows = [planRow('Sol Ring', 1), planRow('Llanowar Elves', 2), planRow('Counterspell', 3)];
          const best = option([planShop('mtgmate', 'MTGMate', mtgRows)]);
          const split = option([planShop('mtgmate', 'MTGMate', [planRow('Counterspell', 3)]),
            planShop('gamesportal', 'Games Portal', [planRow('Sol Ring', 1), planRow('Llanowar Elves', 2)])],
            {cards_aud: '3.40', postage_aud: '15.00', total_aud: '18.40'});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate', {rows: [line('Sol Ring', 1)], total_aud: '1.00', priced: 1})],
            plan: {recommended: best, by_price: split, options: [best, split], wanted: 3, weighed: true, saves_aud: '6.70'}}));
          const plan = main.querySelector('.shop-plan');
          assert.equal(plan.querySelector('.shop-plan-destination').textContent,'Buy from MTGMate');
          same(plan.querySelector('.shop-plan-best').querySelectorAll('.shop-plan-figure').map(node=>node.textContent),
            ['CardsA$3.70','Postage countedA$8.00','TotalA$11.70']);
          assert.equal(plan.querySelector('.shop-plan-coverage').textContent,'3 of 3 cards covered.');
          assert.equal(shopPlanSum(best),'A$3.70 cards + A$8.00 postage = A$11.70');
          const comparison=plan.querySelector('[data-plan-by-price]');
          assert(comparison.textContent.includes('Each card where it\'s cheapest'));
          assert(comparison.querySelector('[data-plan-breakdown="mtgmate"]').textContent.includes('1 × Counterspell'));
          assert(comparison.querySelector('[data-plan-breakdown="gamesportal"]').textContent.includes('1 × Sol Ring, 1 × Llanowar Elves'));
          same(comparison.querySelectorAll('.shop-plan-figure').map(node=>node.querySelector('strong').textContent),['A$3.40','A$15.00','A$18.40']);
          assert.equal(comparison.querySelector('.shop-plan-savings').textContent,'The recommended plan saves A$6.70 including postage.');
          assert(plan.querySelector('[data-plan-row="Counterspell"]'));
          assert(plan.querySelector('.shop-plan-others').textContent.includes('Other ways (1)'));
          assert(!plan.querySelector('[data-plan-unweighed]'));
          plan.querySelector('.shop-plan-copy').click(); await settle();
          assert.equal(copies.length, 1);
          assert.equal(copies[0], '1 Sol Ring\n1 Llanowar Elves\n1 Counterspell\n');
        """)

    def test_unknown_postage_says_it_was_not_weighed(self):
        self.run_baskets_js(PLAN + r"""
          const shop = planShop('mtgmate', 'MTGMate', [planRow('Sol Ring', 1)], {postage: {postage_aud: null, free_over_aud: null,
            charged_aud: null, free: false, short_by_aud: null, at_least: false, known: false}});
          const best = option([shop], {postage_aud: '0.00', postage_unknown: ['MTGMate'], total_aud: '1.00', cards_aud: '1.00', cards: 1});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate', {rows: [line('Sol Ring', 1)], total_aud: '1.00', priced: 1})],
            plan: {recommended: best, by_price: best, options: [best], wanted: 1, weighed: false, saves_aud: null}}));
          const plan = main.querySelector('.shop-plan');
          assert(plan.querySelector('[data-plan-unweighed]').textContent.includes("postage isn't set"));
          assert(plan.textContent.includes('plus postage not known at MTGMate'));
          assert(plan.textContent.includes('Postage not known.'));
          assert.equal(plan.querySelector('.shop-plan-figure-total').querySelector('span').textContent,'Known total');
          assert(plan.querySelector('.shop-plan-caveats').textContent.includes('postage not known at MTGMate'));
          assert(!plan.querySelector('.shop-plan-others'));
        """)

    def test_coverage_lists_missing_copies_and_distinguishes_failed_shop_checks(self):
        self.run_baskets_js(PLAN + r"""
          const shop = planShop('mtgmate', 'MTGMate', [planRow('Sol Ring', 1)]);
          const missing = {queue_row: 2, name: 'Elves', copies: 2, shops: [
            {shop: 'MTGMate', status: 'out_of_stock'}, {shop: 'Games Portal', status: 'unknown'}]};
          const best = option([shop], {cards: 1, uncovered: [missing]});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate', {rows: [line('Sol Ring', 1)],
            add_ons: [line('Later', 3, {state: 'long_term', copies: 4, add_on: true})]}),
            basket('gamesportal', 'Games Portal', {unknown: [line('Elves', 2, {status: 'unknown'})]})],
            unavailable: [missing], plan: {recommended: best, by_price: best, options: [best], wanted: 3, weighed: true}}));
          const plan = main.querySelector('.shop-plan');
          assert.equal(plan.querySelector('.shop-plan-coverage').textContent, '1 of 3 cards covered.');
          const uncovered = plan.querySelector('.shop-plan-uncovered');
          assert.equal(uncovered.querySelector('summary').textContent, '2 cards still needed');
          const contents = uncovered.querySelector('li').textContent;
          for (const fact of ['2 × Elves', 'MTGMate: out of stock', "Games Portal: couldn't be read"]) assert(contents.includes(fact), fact);
          assert(!plan.textContent.includes('Later'));
          assert.equal(main.querySelector('.shop-basket-unavailable'), null);
        """)

    def test_zero_stock_still_lists_needed_printings_and_unread_checks(self):
        self.run_baskets_js(PLAN + r"""
          const missing = {queue_row: 1, name: 'Sol Ring', copies: 2, printing: 'exact', set: 'fdn',
            collector_number: '1', finish: 'foil', shops: [{shop: 'MTGMate', status: 'out_of_stock'},
              {shop: 'Games Portal', status: 'unread'}]};
          const best = option([], {cards: 0, uncovered: [missing], cards_aud: '0.00', postage_aud: '0.00', total_aud: '0.00'});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate'), basket('gamesportal', 'Games Portal', {read: false})],
            plan: {recommended: best, by_price: best, options: [], wanted: 2, weighed: false}}));
          const plan = main.querySelector('.shop-plan');
          assert.equal(plan.querySelector('.shop-plan-coverage').textContent, '0 of 2 cards covered.');
          assert.equal(plan.querySelector('summary').textContent, '2 cards still needed');
          for (const fact of ['2 × Sol Ring (FDN 1 foil)', 'MTGMate: out of stock', 'Games Portal: no saved check']) {
            assert(plan.textContent.includes(fact), fact);
          }
          for (const selector of ['.shop-plan-destination', '.shop-plan-figures', '.shop-plan-copy', '[data-plan-unweighed]']) {
            assert.equal(plan.querySelector(selector), null, selector);
          }
        """)

    def test_add_ons_without_ready_demand_do_not_show_a_plan(self):
        self.run_baskets_js(PLAN + r"""
          const emptyOption = option([], {cards: 0});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate', {add_ons: [line('Later', 2,
            {state: 'long_term', add_on: true})]})], plan: {recommended: emptyOption, wanted: 0}},
            {to_buy: [row('Later', 1, {state: 'long_term', queue_row: 2})]}));
          assert.equal(main.querySelector('.shop-plan'), null);
          assert(main.querySelector('.shop-basket-addons').textContent.includes('Later'));
        """)

    def test_split_by_price_can_share_the_recommendation_and_report_uncounted_stock(self):
        self.run_baskets_js(PLAN + r"""
          const mtg = planShop('mtgmate', 'MTGMate', [planRow('Elves', 1, 1, '1.00')]);
          const gp = planShop('gamesportal', 'Games Portal', [planRow('Elves', 1, 1, '5.00')]);
          const best = option([mtg, gp], {cards: 2, cards_aud: '6.00', postage_aud: '0.00', total_aud: '6.00',
            stock_unknown: ['Games Portal']});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate'), basket('gamesportal', 'Games Portal')],
            plan: {recommended: best, by_price: structuredClone(best), options: [best], wanted: 2, weighed: true}}));
          const plan = main.querySelector('.shop-plan');
          assert.equal(plan.querySelector('[data-plan-total]').getAttribute('data-plan-total'), '6.00');
          const same = plan.querySelector('[data-plan-by-price]');
          assert.equal(same.getAttribute('data-plan-by-price'), '6.00');
          assert(same.textContent.includes('same shop lists and total'));
          assert(plan.textContent.includes("Stock counts weren't shown at Games Portal"));
          assert.equal(plan.querySelectorAll('[data-plan-row="Elves"]').length, 2);
          assert.equal(plan.querySelector('.shop-plan-others'), null);
        """)

    def test_different_allocations_in_the_same_shops_are_shown_separately(self):
        self.run_baskets_js(PLAN + r"""
          const mtg = (copies, amount) => planShop('mtgmate', 'MTGMate', [planRow('Elves', 1, copies, amount)]);
          const gp = (copies, amount) => planShop('gamesportal', 'Games Portal', [planRow('Elves', 1, copies, amount)]);
          const best = option([mtg(1, '1.00'), gp(2, '10.00')], {cards: 3, total_aud: '19.00'});
          const split = option([mtg(2, '20.00'), gp(1, '5.00')], {cards: 3, total_aud: '33.00'});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate'), basket('gamesportal', 'Games Portal')],
            plan: {recommended: best, by_price: split, options: [best, split], wanted: 3, weighed: true}}));
          const compared = main.querySelector('.shop-plan-comparison');
          assert(compared.querySelector('[data-plan-breakdown="mtgmate"]').textContent.includes('2 × Elves'));
          assert(compared.querySelector('[data-plan-breakdown="gamesportal"]').textContent.includes('1 × Elves'));
          assert(compared.textContent.includes('A$8.00 postage'));
          assert(main.querySelector('.shop-plan-others').textContent.includes('Other ways (1)'));
        """)

    def test_plan_row_uses_its_allocated_prefix_total_rather_than_the_full_shop_basket(self):
        self.run_baskets_js(PLAN + r"""
          const source=line('Elves',1,{copies:4,line_aud:'1.90'});
          const chosen=planRow('Elves',1,2,'0.90');
          const best=option([planShop('mtgmate','MTGMate',[chosen])]);
          const packet=answer({shops:[basket('mtgmate','MTGMate',{rows:[source]})],
            plan:{recommended:best,by_price:best,options:[best],wanted:2,weighed:true}}),before=JSON.stringify(packet);
          drawShopping(packet);
          const planned=main.querySelector('[data-plan-row="Elves"]'),stocked=main.querySelector('[data-basket-row="Elves"]');
          assert.equal(planned.querySelector('.shop-basket-name').textContent,'2 × Elves');
          assert.equal(planned.querySelector('.shop-basket-line-total').textContent,'Row totalA$0.90');
          assert.equal(stocked.querySelector('.shop-basket-line-total').textContent,'Row totalA$1.90');
          assert.equal(planned.querySelector('.shop-basket-stock'),null,'a plan row has no stock observation');
          assert.equal(planned.querySelector('time'),null,'a plan row has no shop fetch timestamp');
          assert.equal(JSON.stringify(packet),before);
        """)

    def test_postage_saving_shows_and_copies_the_chosen_printings(self):
        self.run_baskets_js(PLAN + r"""
          const tier = (set, number, copies, price) => ({set, collector_number: number, copies, price_aud: price, finish: 'nonfoil'});
          const selected = {...planRow('Elves', 1, 2, '10.00'), listing: tier('m19', '1', 1, '4.00'),
            more: [tier('fdn', '2', 1, '6.00')]};
          const cheaper = {...selected, line_aud: '9.00', more: [tier('dmu', '3', 1, '5.00')]};
          const best = option([planShop('mtgmate', 'MTGMate', [selected])], {cards: 2, total_aud: '10.00'});
          const other = option([planShop('mtgmate', 'MTGMate', [cheaper])], {cards: 2, total_aud: '15.00'});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate')], plan: {recommended: best, by_price: other,
            wanted: 2, weighed: true, saves_aud: '5.00'}}));
          const planned = main.querySelector('[data-plan-row="Elves"]');
          assert(planned.textContent.includes('1 × FDN 2 nonfoil · A$6.00 each'));
          assert(main.querySelector('.shop-plan-savings').textContent.includes('A$5.00'));
          main.querySelector('.shop-plan-copy').click(); await settle();
          assert.equal(copies[0], '1 Elves (M19) 1 [nonfoil]\n1 Elves (FDN) 2 [nonfoil]\n');
        """)

    def test_conditional_postage_and_bounded_search_are_explicit(self):
        self.run_baskets_js(PLAN + r"""
          const shop = planShop('mtgmate', 'MTGMate', [planRow('Elves', 1)], {postage: {postage_aud: '6.00',
            free_over_aud: '10.00', charged_aud: null, conditional: true, known: false, at_least: true}});
          const best = option([shop], {cards: 1, cards_aud: '9.00', postage_aud: '0.00', total_aud: '9.00',
            postage_unknown: ['MTGMate'], unpriced_copies: 1});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate')], plan: {recommended: best, by_price: best,
            options: [best], wanted: 1, weighed: false, search_complete: false}}));
          const plan = main.querySelector('.shop-plan');
          assert(plan.querySelector('[data-plan-unweighed]').textContent.includes('Unpriced copies'));
          assert(plan.querySelector('[data-plan-limited]').textContent.includes('Another allocation could cost less'));
          assert(plan.querySelector('.shop-basket-postage').textContent.includes('free from A$10.00'));
          assert.equal(plan.querySelector('.shop-plan-figure-total').textContent, 'Known totalA$9.00');
        """)

    def test_plan_uses_its_known_subtotal_and_allocated_add_ons(self):
        self.run_baskets_js(PLAN + r"""
          const chosen = {...planRow('Elves', 1, 2, null), known_aud: '0.75', unpriced_copies: 1};
          const shop = planShop('mtgmate', 'MTGMate', [chosen], {subtotal_aud: '0.75', unpriced: 1});
          shop.add_ons = [line('Later', 2, {copies: 1, state: 'long_term', add_on: true, line_aud: '1.00'})];
          shop.postage = {...shop.postage, reach: {rows: [2], reaches: true, total_aud: '1.00'}};
          const best = option([shop], {cards: 2, cards_aud: '0.75', total_aud: '8.75', unpriced: 1, unpriced_copies: 1});
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate', {rows: [line('Elves', 1)]})],
            plan: {recommended: best, by_price: best, options: [best], wanted: 2, weighed: true}}));
          const lineTotal = main.querySelector('[data-plan-row="Elves"]').querySelector('.shop-basket-line-total');
          assert.equal(lineTotal.textContent, 'Known row subtotalA$0.75plus 1 copy without a price');
          assert(main.querySelector('.shop-plan-caveats').textContent.includes('plus 1 copy without a price'));
          assert(main.querySelector('[data-plan-reach]').textContent.includes('1 × Later (A$1.00)'));
          assert.equal(main.querySelector('.shop-plan-shop').querySelector('.shop-basket-total').textContent,
            'Known card subtotal A$0.75 Some copies unpriced');
          const unknownShop = {...shop, subtotal_aud: '0.00', unpriced_copies: 2};
          assert.equal(shopPlanShop({data: {baskets: {}}}, unknownShop).querySelector('.shop-basket-total').textContent,
            'Card subtotal No prices known');
          assert.equal(main.querySelector('.shop-basket-addons'), null);
        """)

    def test_basket_postage_and_add_ons_that_reach_free_postage(self):
        self.run_baskets_js(r"""
          drawShopping(answer({shops: [basket('mtgmate', 'MTGMate', {rows: [line('Sol Ring', 1, {line_aud: '40.00'})],
            total_aud: '40.00', priced: 1,
            postage: {postage_aud: '8.50', free_over_aud: '50.00', charged_aud: '8.50', free: false, short_by_aud: '10.00', at_least: false, known: true},
            reach: {rows: [2], total_aud: '11.00', reaches: true},
            add_ons: [line('Arcane Signet', 2, {state: 'long_term', add_on: true, lifts: true, line_aud: '11.00'}),
              line('Swords', 3, {state: 'long_term', add_on: true, lifts: false})],
            add_ons_totals: {total_aud: '12.00', priced: 2, unpriced: 0, cards: 2}})]}));
          const mtg = shopNode('mtgmate');
          assert.equal(mtg.querySelector('.shop-basket-postage').textContent, 'Postage A$8.50. Free from A$50.00, A$10.00 more.');
          const lifted = mtg.querySelectorAll('[data-basket-row]').filter(node => node.textContent.includes('Reaches free postage'));
          assert.equal(lifted.length, 1); assert(lifted[0].textContent.includes('Arcane Signet'));
          assert(mtg.querySelector('[data-basket-reach]').textContent.includes('(A$11.00) reaches free postage, saving A$8.50 in postage'));
          assert(!main.querySelector('#shop-baskets').closest('section').textContent.includes("Postage isn't counted"));
        """)

    def test_add_ons_use_known_prices_without_claiming_an_unknown_charge_or_all_possible_add_ons(self):
        self.run_baskets_js(r"""
          const postage = {postage_aud: '8.50', free_over_aud: '50.00', charged_aud: null,
            at_least: true, known: false, conditional: true};
          const reach = {rows: [2], total_aud: '11.00', reaches: true};
          const summary = (rate, addOns) => shopBasketReach({postage: rate, reach: addOns}).textContent;
          assert.equal(summary(postage, reach),
            'Adding the marked add-ons (A$11.00) reaches free postage. The basket may already qualify once all copies are priced.');
          assert.equal(summary({...postage, postage_aud: null, conditional: false, at_least: false}, reach),
            'Adding the marked add-ons (A$11.00) reaches free postage.');
          const short = summary(postage, {...reach, reaches: false});
          assert(short.includes('With the fully priced add-ons checked (A$11.00), the known card subtotal is still below'));
          const group = basket('mtgmate', 'MTGMate', {reach: {...reach, rows: [2, 3]}});
          assert(shopBasketLine(line('Opt', 2, {lifts: true, add_on: true}), group).textContent.includes('Part of free-postage group'));
        """)

    def test_free_and_unset_postage_words(self):
        self.run_baskets_js(r"""
          const words = postage => shopBasketPostageWords(postage);
          assert.equal(words({postage_aud: '8.50', free_over_aud: '50.00', charged_aud: '0.00', free: true}), 'Free postage from A$50.00.');
          assert.equal(words({postage_aud: '0.00', free_over_aud: null, charged_aud: '0.00', free: true}), 'Free postage.');
          assert.equal(words({postage_aud: null, free_over_aud: '50.00', charged_aud: null, free: false, short_by_aud: '5.00', at_least: true}),
            'Postage not known. Known card prices are A$5.00 below the A$50.00 free-postage threshold.');
          assert.equal(words(null), null);
        """)


SETTINGS = SHELL + r"""
  const plainApi = api;
  let reply = {revision: 2, can_edit: true, shops: [
    {key: 'mtgmate', shop: 'MTGMate', site: '', postage_aud: '8.50', free_over_aud: '100.00'},
    {key: 'gamesportal', shop: 'Games Portal', site: '', postage_aud: null, free_over_aud: null}]}, sent = [], fail = null;
  api = async (path) => path === '/api/shop-postage' ? structuredClone(reply) : plainApi(path);
  apiWrite = async (path, body, method) => { sent.push({path, body, method}); if (fail) throw fail;
    return {...reply, revision: body.expect + 1}; };
  showFooter = () => {}; loadServerRestart = () => {}; settingsSimulations = () => {}; loadCommanderNightSettings = () => {};
  loadSettingsMembers = () => {}; loadSettingsMaintenance = () => {}; loadVisits = () => {}; loadReferenceFacts = () => {};
  const openPostage = async (who = 'matt') => { as(who, false); location.hash = '#/settings';
    showSettings(new URLSearchParams(), routeToken); await flush(); return main.querySelector('.postage-form'); };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class PostageSettingsTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETTINGS + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_changing_sections_and_following_an_admin_deep_link_retains_unsaved_postage(self):
        self.run_js(r"""
          const form = await openPostage(), field = byId('postage-mtgmate');
          history.replaceState = (_state, _title, hash) => { if (hash) location.hash = hash; };
          const sections = byId('settings-sections').querySelectorAll('button');
          sections[1].click();
          assert.equal(location.hash, '#/settings?part=buying');
          field.value = '12.50';
          sections[2].click();
          assert(byId('settings-buying').hidden);
          const follow = part => {
            const oldURL = 'http://localhost/' + location.hash;
            location.hash = '#/settings?part=' + part;
            window.fire('hashchange', { oldURL });
          };
          follow('about');
          assert(!byId('settings-service').hidden);
          assert.equal(document.activeElement.id, 'settings-about');
          follow('postage');
          assert(!byId('settings-buying').hidden);
          assert.equal(document.activeElement.id, 'settings-postage');
          assert.equal(main.querySelector('.postage-form'), form);
          assert.equal(byId('postage-mtgmate').value, '12.50');
          assert.equal(sent.length, 0);
        """)

    def test_home_admin_saves_each_shops_postage_with_blank_as_unknown(self):
        self.run_js(r"""
          const form = await openPostage();
          assert(form);
          assert.equal(byId('postage-mtgmate').value, '8.50');
          assert.equal(byId('postage-free-gamesportal').value, '');
          byId('postage-gamesportal').value = '7'; byId('postage-free-mtgmate').value = 'A$120';
          form.fire('submit'); await flush();
          assert.equal(sent.length, 1);
          assert.equal(sent[0].path, '/api/shop-postage'); assert.equal(sent[0].method, 'PUT');
          assert.equal(sent[0].body.expect, 2);
          assert.deepEqual(sent[0].body.shops, {mtgmate: {postage_aud: '8.50', free_over_aud: '120'},
            gamesportal: {postage_aud: '7', free_over_aud: null}});
          assert(main.querySelector('.postage-form').textContent.includes('Postage saved.'));
        """)

    def test_bad_amounts_and_conflicts_never_lose_entries(self):
        self.run_js(r"""
          let form = await openPostage();
          byId('postage-mtgmate').value = '8.505'; form.fire('submit'); await flush();
          assert.equal(sent.length, 0);
          assert(form.querySelector('.form-error').textContent.includes("MTGMate's postage must be an amount"));
          byId('postage-mtgmate').value = '9'; fail = new ApiError(409, 'changed'); form.fire('submit'); await flush();
          assert.equal(sent.length, 1);
          assert(form.querySelector('.form-error').textContent.includes('changed while this form was open'));
          assert.equal(byId('postage-mtgmate').value, '9');
        """)

    def test_members_and_other_spaces_never_see_or_read_it(self):
        self.run_js(r"""
          let reads = 0; api = async (path) => { if (path === '/api/shop-postage') reads += 1; return plainApi(path); };
          for (const who of ['user1', 'user2']) { await openPostage(who); assert.equal(byId('settings-postage'), null); }
          assert.equal(reads, 0);
        """)


if __name__ == "__main__":
    unittest.main()
