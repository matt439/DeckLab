"""A deck idea's kit guidance, a building or built deck's kit tiles and sleeve choices in the real UI scripts."""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = PAGE + """
  state.profile = {id: 'matt', name: 'Matt', role: 'admin', space: 'home', plays_as: 'user'};
  state.profiles = [state.profile];
  state.may = {admin: true, see_accessories: true, accessories: true, see_inventory: ['home'], spaces: ['home'], deck_spaces: ['home']};
  const withKit = () => {
    const page = makePage();
    page.summary.kit = {sleeves: null, deck_box: null, need: 29, short: 0, spare: 0, warnings: []};
    return page;
  };
  const settle = async () => { for (let index = 0; index < 8; index++) await Promise.resolve(); };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckKitUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)],
                                input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_an_idea_overview_explains_when_and_where_kit_is_chosen(self):
        self.run_js("""
          api = async () => ({lists: [], sideboards: [], games: [], warnings: [], decks: {}});
          const page = withKit(); page.version = 'owned'; page.summary.status = 'idea';
          clear(main); drawDeck(page);
          const kit = panel('overview').querySelector('.deck-kit');
          assert(kit.textContent.includes('Choose sleeves and a deck box when you start building'));
          assert(kit.textContent.includes('finish packing this deck in Build deck.'));
          assert.equal(kit.querySelector('a').getAttribute('href'), '#/assembly?deck=casual%2Ftest&version=owned');
          assert.equal(kit.querySelectorAll('button').length, 0, 'the hint does not choose kit early');
          assert.equal(kit.querySelectorAll('.deck-kit-tile').length, 0);
        """)

    def test_member_idea_guidance_uses_the_editor_not_home_build_decks(self):
        self.run_js("""
          state.profile = {id: 'user2', name: 'User2', role: 'member', space: 'user2'};
          state.profiles = [state.profile];
          state.may = {see_accessories: true, accessories: true, see_inventory: ['user2'],
            spaces: ['user2'], deck_spaces: ['user2']};
          const page = withKit(); page.summary.status = 'idea';
          page.summary.id = 'user2/casual/test'; page.summary.space = 'user2';
          for (const version of ['target', 'owned']) {
            page.version = version;
            const kit = deckKit(page);
            assert(kit.textContent.includes('Set Status to Building in Edit cards and save'));
            assert(kit.textContent.includes('Then choose its sleeves and deck box here.'));
            assert.equal(kit.querySelector('a').getAttribute('href'),
              `#/edit?id=user2%2Fcasual%2Ftest&v=${version}`);
            assert(!kit.textContent.includes('Build deck'));
            assert.equal(kit.querySelectorAll('button').length, 0);
            assert.equal(kit.querySelectorAll('.deck-kit-tile').length, 0);
          }
          delete page.summary.space;
          assert(deckKit(page).querySelector('a').getAttribute('href').startsWith('#/edit?'),
            'older summaries still use the member editor');
          page.summary.read_only = true;
          assert.equal(deckKit(page), null);
          page.summary.read_only = false; state.may.deck_spaces = [];
          assert.equal(deckKit(page), null, 'no editor hint for a deck the member cannot edit');
        """)

    def test_the_hint_respects_space_visibility_and_edit_rights(self):
        self.run_js("""
          const page = withKit(); page.summary.status = 'idea';
          page.summary.kit = null;
          assert.equal(deckKit(page), null, 'hidden or unavailable kit is not inferred');
          page.summary.kit = withKit().summary.kit;
          state.may.see_accessories = false;
          assert.equal(deckKit(page), null);
          state.may.see_accessories = true;
          page.summary.space = 'user2'; page.summary.id = 'user2/casual/test';
          assert.equal(deckKit(page), null, 'a personal deck never receives home kit guidance');
          delete page.summary.space;
          assert.equal(deckKit(page), null, 'old summaries use the deck id to check space');
          page.summary = withKit().summary; page.summary.status = 'idea';
          state.may = {see_accessories: true, deck_spaces: [], home_player: 'wife'};
          assert.equal(deckKit(page), null, 'someone unable to mark this deck built gets no action hint');
          state.may.home_player = 'user';
          assert(deckKit(page));
          page.summary.read_only = true;
          assert.equal(deckKit(page), null);
        """)

    def test_a_built_deck_keeps_its_existing_tiles(self):
        self.run_js("""
          const page = withKit(); page.summary.status = 'built';
          const kit = deckKit(page);
          assert.equal(kit.querySelectorAll('.deck-kit-tile').length, 2);
          assert(!kit.textContent.includes('when you mark it built'));
        """)

    def test_a_building_deck_shows_its_tiles_and_chooses_its_kit(self):
        # A deck being built may hold sleeves and a deck box (chosen before it's marked built).
        self.run_js("""
          api = async () => ({lists: [], sideboards: [], games: [], warnings: [], decks: {}});
          const page = withKit(); page.summary.holder_sha256 = 'a'.repeat(64);
          assert.equal(page.summary.status, 'building');
          clear(main); drawDeck(page);
          let kit = panel('overview').querySelector('.deck-kit');
          assert.equal(kit.querySelectorAll('.deck-kit-tile').length, 2);
          assert.equal(kit.querySelectorAll('.deck-kit-choose').length, 2, 'Choose… for sleeves and the deck box');
          assert(!kit.textContent.includes('An idea has no sleeves'));
          page.summary.read_only = true;
          kit = deckKit(page);
          assert.equal(kit.querySelectorAll('.deck-kit-tile').length, 2);
          assert.equal(kit.querySelectorAll('.deck-kit-choose').length, 0, 'read-only: tiles without Choose…');
          page.summary.read_only = false; page.summary.kit.editable = false;
          assert.equal(deckKit(page).querySelectorAll('.deck-kit-choose').length, 0, 'kit of another owner is not chosen here');
          page.summary.kit.editable = true; page.summary.space = 'user2'; page.summary.id = 'user2/casual/test';
          // A personal deck shows its member's own kit (E8-S26); the server sends none to anyone else.
          assert.equal(deckKit(page).querySelectorAll('.deck-kit-tile').length, 2, "a member's deck shows his own kit");
          page.summary.kit = null;
          assert.equal(deckKit(page), null, 'no kit sent: nothing shown');
        """)

    def test_shared_sleeves_are_named_plainly_on_the_tile(self):
        # Matt, 2026-10-19: the picker warns when they're chosen; afterwards the tile only says so.
        self.run_js("""
          const page = withKit(); page.summary.status = 'built';
          page.summary.kit.sleeves = {state: 'linked', id: 'ds', label: 'Dragon Shield Matte (black)', quantity: 100};
          page.summary.kit.spare = 71;
          page.summary.kit.shared_with = ['Izzet Otters', "one of User1's decks"];
          let kit = deckKit(page);
          const shared = kit.querySelector('.deck-kit-shared');
          assert.equal(shared.textContent, "Also sleeves Izzet Otters, one of User1's decks");
          assert.equal(kit.querySelectorAll('.box-warn').length, 0, 'sharing is not a warning');
          page.summary.kit.shared_with = [];
          kit = deckKit(page);
          assert.equal(kit.querySelector('.deck-kit-shared'), null);
        """)

    def test_the_sleeve_picker_shows_spare_zero_and_short_after_this_decks_need(self):
        self.run_js("""
          const sleeve = (id, quantity) => ({id, kind: 'sleeves', owner: 'matt', label: id,
            quantity, image: '', crop: '', used_by: []});
          const short = {...sleeve('Short', 60), used_by: [{holder: 'casual/other', title: 'Other deck'}]};
          api = async () => ({items: [sleeve('Roomy', 100), sleeve('Exact', 75), short],
            holders_options: [{id: 'casual/test', owner: 'matt', need: 75, sleeves: 'Short', editable: true}]});
          const sheet = kitPicker({holder: 'casual/test', field: 'sleeves', need: 75});
          await settle();
          const options = sheet.body.querySelectorAll('.acc-pick-tile');
          const textFor = name => options.find(option => option.querySelector('strong')?.textContent === name).textContent;
          assert(textFor('Roomy').includes('75 needed') && textFor('Roomy').includes('100 owned')
            && textFor('Roomy').includes('25 spare'));
          assert(textFor('Exact').includes('75 owned') && textFor('Exact').includes('0 spare'));
          const chosen = options.find(option => option.getAttribute('aria-pressed') === 'true');
          assert.equal(chosen.querySelector('.acc-pick-problem').textContent, '15 sleeves short');
          assert.deepEqual(Array.from(chosen.querySelectorAll('small'), node => node.textContent),
            ['75 needed · 60 owned', 'Also used by Other deck', 'Chosen']);
          assert(textFor('Short').indexOf('15 sleeves short') < textFor('Short').indexOf('75 needed'));
          sheet.close();
        """)

    def test_box_fit_and_availability_precede_their_evidence(self):
        self.run_js("""
          const other = {holder: 'casual/other', title: 'Other deck'};
          const box = (id, quantity, capacity, used_by = []) => ({id, label: id, kind: 'deck_box',
            owner: 'matt', quantity, capacity, used_by});
          api = async () => ({items: [box('Small', 1, 60, [other]), box('Unknown', 1, null),
            box('Held', 1, 75, [other]), box('Private', 1, 100, [{holder: null, title: 'Another deck'}]),
            box('Empty', 0, 100)], holders_options: [{id: 'casual/test', editable: true, owner: 'matt', need: 75},
              {id: other.holder, editable: true}]});
          const sheet = kitPicker({holder: 'casual/test', field: 'deck_box'});
          await settle();
          const options = sheet.body.querySelectorAll('.acc-pick-tile');
          const tile = id => options.find(node => node.querySelector('strong')?.textContent === id);
          const texts = (id, selector) => Array.from(tile(id).querySelectorAll(selector), node => node.textContent);
          assert.deepEqual(texts('Small', 'strong'), ['Small', 'Box too small']);
          assert.deepEqual(texts('Small', 'small'),
            ['Holds 60 cards · 75 needed · 1 box owned', 'Requires moving a box', 'In use: Other deck']);
          assert(tile('Small').textContent.indexOf('Box too small') < tile('Small').textContent.indexOf('Holds 60'));
          assert.equal(tile('Unknown').querySelector('.acc-pick-problem'), null);
          assert.deepEqual(texts('Unknown', 'small'), ['Capacity unknown · 75 needed · 1 box owned']);
          assert.deepEqual(texts('Held', 'strong'), ['Held', 'Requires moving a box']);
          assert.deepEqual(texts('Private', 'strong'), ['Private', 'No box available to move']);
          assert.deepEqual(texts('Empty', 'strong'), ['Empty', 'No boxes available']);
          sheet.close();
        """)


if __name__ == "__main__":
    unittest.main()
