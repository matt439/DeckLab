"""Token inventory edge cases using the normal page and disposable DOM fixtures."""
import unittest

from decklab.tests import test_feature_ui_tokens as token_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class TokenInventoryUiTests(unittest.TestCase):
    run_js = token_ui.TokensUiTests.run_js

    def check(self, script):
        self.run_js(token_ui.TokensUiTests.TOKENS + script)

    def test_matching_face_names_keep_printing_and_number_of_physical_rows_distinct(self):
        self.check("""
          clear(main); local.get = () => null;
          const a = {...zombie, set: 'tfdn', front_collector_number: '1', back_collector_number: '2'};
          const b = {...zombie, key: 'r1', index: 1, set: 'tblb', front_collector_number: '3', back_collector_number: '4'};
          const c = {...a, key: 'r2', index: 2};
          const view = drawTokens({...tokensData, rows: [a, b, c], cards: 24}, routeToken);
          view.searchInput.value = 'knight'; view.searchInput.fire('input');
          assert(view.count.textContent.includes('24 physical cards'));
          const names = main.querySelectorAll('.tok-grid')[0].querySelectorAll('.card-tile-open')
            .map(tile => tile.getAttribute('aria-label'));
          assert.equal(new Set(names).size, 3);
          assert(names.every(name => name.includes('Zombie / Zombie Knight')));
          assert(names[0].includes('TFDN 1 / 2'));
          assert(names[1].endsWith('TBLB 3 / 4'));
          assert(names[2].includes('TFDN 1 / 2'));
        """)

    def test_only_known_deck_uses_are_classified_and_private_holders_have_no_link(self):
        self.check("""
          clear(main); local.get = () => null;
          const held = {deck: null, link: null, title: 'one of the home decks', token: 'Zombie', side: 'front'};
          const candidate = {...zombie, uses: [{...held, state: 'in_use'}]};
          const standIn = {...insect, uses: [{...held, state: 'differs'}, {...held, state: 'in_use'}]};
          const packed = {...goblin, packed: [{...held, quantity: 1}]};
          const view = drawTokens({...tokensData, rows: [candidate, standIn, packed], uses_complete: false}, routeToken);
          button(main, 'In decks').click();
          assert(!labelled(main, 'Edit Zombie / Zombie Knight'));
          assert(labelled(main, 'Edit Goblin'));
          const chip = main.querySelector('.tok-grid').querySelector('.tok-deck-chip');
          assert(chip.textContent.includes('stand-in'));
          assert.equal(chip.getAttribute('href'), null);
          button(main, 'Not used').click();
          assert(!labelled(main, 'Edit Zombie / Zombie Knight'));
          assert(main.textContent.includes('Deck use could not be fully checked'));
        """)

    def test_refresh_rejects_a_different_space_and_labels_cached_results(self):
        self.check("""
          clear(main); local.get = () => null;
          const view = drawTokens({...tokensData, space: 'home'}, routeToken);
          api = async () => ({...tokensData, space: 'user2', rows: [row(0, 'Different collection', '', 1)]});
          await refreshTokens(view);
          assert(labelled(main, 'Edit Zombie / Zombie Knight'));
          assert(!main.textContent.includes('Different collection'));
          assert(view.message.textContent.includes("couldn't be loaded"));
          api = async () => ({...tokensData, space: 'home', inventory_stale: 'last available data'});
          await refreshTokens(view);
          assert(view.message.textContent.includes('last recorded'));
          assert(!view.message.textContent.includes('up to date'));
          clear(main);
          drawTokens({...tokensData, space: 'user2', info: ['Different collection']}, routeToken, 'home');
          assert(!main.textContent.includes('Different collection'));
          assert(!labelled(main, 'Edit Zombie / Zombie Knight'));
        """)

    def test_remove_with_no_confirmation_can_check_the_list_without_replaying(self):
        self.check("""
          clear(main); local.get = () => null;
          const view = drawTokens({...tokensData, space: 'home'}, routeToken);
          let writes = 0;
          apiWrite = async () => { writes++; return {}; };
          api = async () => ({...tokensData, space: 'home', rows: [insect, goblin], cards: 2});
          const done = removeToken(view, zombie); await settle();
          button(sheets()[0], 'Remove').click(); await done;
          assert(view.message.textContent.includes('could not be confirmed'));
          assert(!view.message.textContent.includes('removed.'));
          button(view.message, 'Check the tokens list').click(); await settle();
          assert.equal(writes, 1);
          assert(!labelled(main, 'Edit Zombie / Zombie Knight'));
        """)

    def test_remove_confirmation_does_not_survive_switching_the_list(self):
        self.check("""
          clear(main); local.get = () => null;
          const view = drawTokens(tokensData, routeToken);
          let writes = 0;
          apiWrite = async () => { writes++; };
          const done = removeToken(view, zombie); await settle();
          assert.equal(sheets().length, 1);
          closeAllSheets();
          assert.equal(sheets().length, 0);
          await done;
          assert.equal(writes, 0);
        """)

    def test_conflict_with_indistinguishable_rows_cannot_be_rebased(self):
        self.check("""
          const base = tokBase(zombie);
          const copy = {...zombie, index: 1, key: 'r1'};
          assert.equal(tokLocate([zombie], base, {base_state:'unchanged'}, [zombie, copy]).state, 'unsure');
          const newer = {...zombie, quantity: 3};
          const other = {...copy, notes: 'Separate physical finding'};
          assert.equal(tokLocate([newer, other], base, {base_state:'ambiguous', current:null}, [zombie]).state, 'unsure');
          assert.equal(tokLocate([newer, other], base, {base_state:'changed', current:{row:newer}}, [zombie]).state, 'unsure');
        """)

    def test_token_viewer_shows_both_recorded_faces_without_loading_playing_card_facts(self):
        self.check("""
          const reads = [];
          api = async path => { reads.push(path); return {}; };
          const paired = tokViewerCard({front: 'Goblin', back: 'Beast', front_details: '1/1 red',
            back_details: '3/3 green', img:'/img/tfdn/1/small', back_img:'/img/tfdn/2/small'}, 'TFDN 1 / 2');
          openCardViewer([paired]); await settle();
          assert(viewerDom.text.textContent.includes('Front · 1/1 red'));
          assert(viewerDom.text.textContent.includes('Back · 3/3 green'));
          assert(!viewerDom.flip.hidden);
          assert(!reads.some(path => path.startsWith('/api/cards/')));
        """)
