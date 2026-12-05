"""The deck page (WP7 of decklab/UI-REVIEW.md) in its real script order over the event/DOM double: its tabs and
address, the availability banner, the Cards tab's marks and filters, the Overview, the Matchups tab's one row
per opponent, the stats' verdict strip and the play guide's symbols. No network, no writes."""
import json
import subprocess
import unittest
from decklab.tests.test_workspace_ui import NODE, WEB, RUNNER

# A small deck as /api/deck answers it, for a viewer who sees the collection.
PAGE = """
  const card = (name, type, cmc, ci = ['G']) => ({name, type_line: type, cmc, mana_cost: '{G}', color_identity: ci,
    oracle_text: '', img: '/img/fdn/1/normal', img_small: '/img/fdn/1/small'});
  const elf = card('Elf', 'Creature — Elf', 1), bolt = card('Bolt', 'Instant', 1, ['R']), forest = card('Forest', 'Basic Land — Forest', 0);
  const row = (name, need, missing, coming = [], held = []) => ({name, need, missing, owned: need - missing,
    available: need - missing, on_the_way: 0, on_the_way_from: coming, in_use_elsewhere: held, aud_each: 1.25,
    labels: {on_the_way: coming, in_use: held}});
  const makePage = () => ({
    summary: {id: 'casual/test', space: 'home', title: 'Test Deck', kind: 'casual', format: 'Casual 60-card, 1v1',
      player: 'user', status: 'building', read_only: false, card_count: 29, sideboard_count: 0,
      versions: ['target'], kit: null},
    version: 'target', versions: ['target'],
    sections: {Deck: [
      {qty: 4, name: 'Elf', set: 'fdn', number: '1', finish: 'nonfoil', card: elf},
      {qty: 2, name: 'Elf', set: 'm21', number: '2', finish: 'foil', card: elf},
      {qty: 3, name: 'Bolt', set: 'fdn', number: '3', finish: 'nonfoil', card: bolt},
      {qty: 20, name: 'Forest', set: null, number: null, finish: 'nonfoil', card: forest}]},
    stats: null, practice: null, guide: {sections: []}, warnings: [], info: [],
    owned: {rows: [row('Elf', 6, 0, [['order 2026-10-12-mtgmate', 2]]), row('Bolt', 3, 3, [], [['Gruul Ramp', 1]])],
      totals: {cards: 2, need: 9, missing: 3, aud_missing: 3.75, unpriced: []}, price_error: null, rate: 1.43,
      rate_date: '2026-10-12', price_date: '2026-10-12', conflicts: [], unresolved: [], warnings: []},
    tokens: null, table: null});
  state.profile = {id: 'matt', name: 'Matt', plays_as: 'user'}; state.profiles = [state.profile];
  const hashes = []; history.replaceState = (s, t, hash) => { hashes.push(hash); location.hash = hash; };
  const panel = (name) => main.querySelector('#deck-panel-' + name);
  const tab = (name) => main.querySelector('#deck-tab-' + name);
  const buttonText = (root, text) => root.querySelectorAll('button').find((b) => b.textContent === text);
  const open = (hash) => { clear(main); location.hash = hash; const params = parseHash().params;
    drawDeck(makePage(), deckViewOf(params)); };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class DeckPageUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), PAGE + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_shared_auditor_opens_the_focused_review_from_the_deck_page(self):
        self.run_js(r"""
          state.profile = {id: 'user1', space: 'home', role: 'member', shared_audits: true};
          state.may = {spaces: [], deck_spaces: [], audit_spaces: ['home'], see_inventory: ['home']};
          const data = makePage();
          data.summary.status = 'built';
          data.assembled = {version: 'target', main_count: 12, sideboard_count: 0};
          data.scan_audit = {rows: [{name: 'Forest', quantity: 12}], scan: {available: true}};
          location.hash = '#/deck?id=casual%2Ftest&v=owned';
          drawDeck(data);
          const scanLink = root => root.querySelectorAll('a').find(a => a.textContent === 'Scan for differences');
          assert.equal(scanLink(panel('cards')).getAttribute('href'), '#/box-review?id=casual%2Ftest&scan=1');
          const headerAudit = header => header.querySelectorAll('a').find(a => a.textContent === 'Audit box');
          assert.equal(headerAudit(main.querySelector('.deck-head-actions')).getAttribute('href'), '#/box-review?id=casual%2Ftest&scan=1');
          assert(!canPackCollection());assert(!canEditDeck(data.summary));
          state.profile = {id: 'user2', space: 'user2'};
          state.may = {see_inventory: ['home', 'user2'], spaces: ['user2']};
          assert(!scanLink(deckAssemblySection(data)), 'Readers of another collection cannot scan its box');
          assert(!headerAudit(deckHeader(data)));
          delete data.scan_audit;
          state.profile = state.profiles[0];
          state.may = {see_inventory: ['home'], spaces: ['home']};
          assert(!scanLink(deckAssemblySection(data)));
          assert(!headerAudit(deckHeader(data)));
        """)

    def test_buying_link_selects_only_a_saved_deck_from_this_collection(self):
        self.run_js("""
          state.profile = {id: 'user2', space: 'user2'};
          state.may = {see_inventory: ['home', 'user2']};
          const data = makePage();
          assert.equal(findAndBuyLink(data), null, 'Publishing a home deck cannot select it for the member');
          data.summary = {...data.summary, id: 'user2/casual/test', space: 'user2'};
          assert.equal(findAndBuyLink(data).getAttribute('href'), '#/shopping?deck=user2%2Fcasual%2Ftest');
          data.summary.trial = {file: 'Sample'};
          assert.equal(findAndBuyLink(data), null);
          state.profile = null;
          assert.equal(findAndBuyLink(), null);
        """)

    def test_saved_deck_checklist_selects_copies_and_reopens_to_set_purchases_aside(self):
        self.run_js(r"""
          const flush = async () => { for (let i = 0; i < 6; i++) await Promise.resolve(); };
          const openDialog = () => document.body.querySelectorAll('dialog').pop();
          const page = makePage();
          page.owned = null;
          location.hash = '#/deck?id=casual%2Ftest&tab=cards';
          drawDeck(page, deckViewOf(parseHash().params));
          const path = '/api/profiles/matt/deck-checklist?deck=casual%2Ftest';
          const reads = [], writes = [];
          let saved = {profile: 'matt', deck: 'casual/test', revision: 0, title: '', rows: []};
          const previousApi = api;
          api = async requested => {
            if (requested !== path) return previousApi(requested);
            reads.push(requested);
            return structuredClone(saved);
          };
          apiWrite = async (requested, body) => {
            assert.equal(requested, path);
            assert.equal(body.profile, 'matt');
            assert.equal(body.expect, saved.revision);
            writes.push(structuredClone(body));
            saved = {...saved, revision: saved.revision + 1, title: body.title, rows: structuredClone(body.rows)};
            return structuredClone(saved);
          };
          const banner = main.querySelector('.deck-avail');
          const link = banner.querySelectorAll('a').find(node => node.textContent === 'Find and buy cards');
          assert.equal(link.getAttribute('href'), '#/shopping?deck=casual%2Ftest');
          assert(!buttonText(banner, 'Check copies at home'));
          const launch = buttonText(main.querySelector('.deck-head-actions'), 'Check copies at home');
          assert(launch, 'More should offer a checklist without inventory data');
          assert.equal(reads.length, 0, 'Loading a deck must not read its private checklist');
          const openChecklist = async () => {
            launch.click(); await flush();
            return openDialog();
          };
          let sheet = await openChecklist();
          const chooser = sheet.querySelector('.upgrade-checklist-picker');
          const selection = chooser.querySelector('select'), qty = chooser.querySelector('input');
          assert(selection.querySelectorAll('option').some(option => option.textContent === 'Elf (6)'));
          selection.value = 'Elf'; selection.fire('change');
          qty.value = '7'; buttonText(chooser, 'Add from list').click();
          assert.equal(sheet.querySelector('.upgrade-checklist-rows').children.length, 0);
          qty.value = '2'; buttonText(chooser, 'Add from list').click();
          const plans = () => sheet.querySelector('.upgrade-checklist-rows').querySelectorAll('select');
          same(plans().map(plan => plan.value), ['check', 'check']);
          plans()[0].value = 'buy'; plans()[0].fire('change');
          assert(sheet.querySelectorAll('textarea').some(control => control.value === '1 Elf'));
          assert.equal(writes.length, 0);
          buttonText(sheet, 'Save checklist').click(); await flush();
          colCloseSheets();
          sheet = await openChecklist();
          same(plans().map(plan => plan.value), ['buy', 'check']);
          plans()[0].value = 'set_aside'; plans()[0].fire('change');
          buttonText(sheet, 'Save checklist').click(); await flush();
          same(saved.rows, [{name: 'Elf', choice: 'set_aside'}, {name: 'Elf', choice: 'check'}]);
          same(reads, [path, path]);
        """)

    def test_public_deck_has_no_linked_checklist_for_another_space(self):
        self.run_js(r"""
          state.profile = {id: 'user2', space: 'user2', name: 'User2'};
          open('#/deck?id=casual%2Ftest&tab=cards');
          assert.equal(deckUpgradeChecklistOffered(deckScreen.data), false);
        """)

    def test_tabs_are_lazy_and_in_the_address(self):
        self.run_js("""
          open('#/deck?id=casual%2Ftest&v=target');
          same(main.querySelectorAll('[role=tab]').map((b) => b.textContent), ['Cards', 'Analysis']);
          assert.equal(tab('cards').getAttribute('aria-selected'), 'true');
          assert.equal(panel('cards').hidden, false);
          assert.equal(panel('analysis').children.length, 0);
          assert.equal(hashes.length, 0);
          tab('analysis').click();
          assert.equal(panel('analysis').hidden, false); assert.equal(panel('cards').hidden, true);
          assert(panel('analysis').querySelector('#sec-stats'));
          assert(!panel('analysis').querySelector('.deck-avail'));
          assert(!panel('analysis').querySelector('#sec-matchups'));
          assert(location.hash.endsWith('&tab=analysis'));
          tab('analysis').focus();
          main.querySelector('[role=tablist]').fire('keydown', {key: 'ArrowRight', target: tab('analysis')});
          assert.equal(tab('cards').getAttribute('aria-selected'), 'true');
          assert.equal(location.hash, '#/deck?id=casual%2Ftest&v=target');
          for (const part of ['field', 'group']) {
            same(deckViewOf(new URLSearchParams('id=a&part=' + part)), {tab: 'analysis', filter: 'all', part:'matchups'});
          }
          for (const part of ['gauntlet', 'tests', 'crosscheck', 'pod']) {
            same(deckViewOf(new URLSearchParams('id=a&part=' + part)), {tab: 'analysis', filter: 'all', part});
          }
          for (const tab of ['matchups', 'testing']) {
            same(deckViewOf(new URLSearchParams('id=a&tab=' + tab)), {tab: 'analysis', filter: 'all', part: 'matchups'});
          }
          same(deckViewOf(new URLSearchParams('id=a&tab=nope&filter=nope')), {tab: 'cards', filter: 'all'});
          same(deckViewOf(new URLSearchParams('id=a&tab=overview')), {tab: 'cards', filter: 'all'});
          same(deckViewOf(new URLSearchParams('id=a&tab=stats')), {tab: 'analysis', filter: 'all'});
        """)

    def test_the_optional_tests_location_survives_reopening_the_deck(self):
        self.run_js(r"""
          const page = makePage();
          page.summary.id = 'commander/test'; page.summary.kind = 'commander';
          gauntletSection = deckMatchupsPart = () => null;
          variantTestsVisible = () => false;
          let activations = 0;
          deckPodLink = () => el('section', {id: 'sec-pod'},
            el('button', {text: 'Choose a pod', onclick: () => { activations++; }}));
          crosscheckSection = () => el('section', {id: 'sec-crosscheck'});
          const draw = hash => { clear(main); location.hash = hash; drawDeck(page, deckViewOf(parseHash().params)); };
          const part = () => parseHash().params.get('part');
          const toggle = (node, open) => { node.open = open; node.fire('toggle'); };
          draw(deckHref(page.summary.id) + '&tab=analysis');
          const tests = main.querySelector('.deck-tests');
          toggle(tests, true); assert.equal(part(), 'gauntlet');
          toggle(main.querySelector('.deck-other-tests'), true);
          assert.equal(part(), 'advanced');
          assert.equal(activations, 0);
          draw(location.hash);
          const advanced = main.querySelector('.deck-other-tests');
          assert(main.querySelector('.deck-tests').open);
          assert(advanced.open);
          assert.equal(activations, 0);
          toggle(advanced, false); assert.equal(part(), 'gauntlet');
          toggle(advanced, true); assert.equal(part(), 'advanced');
          toggle(main.querySelector('.deck-tests'), false); assert.equal(part(), null);
          toggle(main.querySelector('.deck-tests'), true); assert.equal(part(), 'advanced');
        """)

    def test_opening_a_specific_test_bookmark_keeps_its_key_until_its_part_closes(self):
        self.run_js(r"""
          const page = makePage();
          page.summary.id = 'commander/test'; page.summary.kind = 'commander';
          gauntletSection = deckMatchupsPart = () => null;
          variantTestsVisible = () => false;
          deckPodLink = () => el('section', {id: 'sec-pod'});
          crosscheckSection = () => el('section', {id: 'sec-crosscheck'});
          const key = 'a'.repeat(64);
          for (const [part, field] of [['pod', 'pod'], ['crosscheck', 'check']]) {
            clear(main);
            location.hash = `${deckHref(page.summary.id)}&tab=analysis&part=${part}&${field}=${key}`;
            drawDeck(page, deckViewOf(parseHash().params));
            const tests = main.querySelector('.deck-tests');
            const advanced = main.querySelector('.deck-other-tests');
            assert(tests.open && advanced.open);
            tests.fire('toggle'); advanced.fire('toggle');
            assert.equal(parseHash().params.get('part'), part);
            assert.equal(parseHash().params.get(field), key);
            advanced.open = false; advanced.fire('toggle');
            assert.equal(parseHash().params.get('part'), 'gauntlet');
            assert.equal(parseHash().params.get(field), null);
          }
          // The next deck can have a different format even though the navigation keeps this part.
          clear(main); deckPodLink = () => null;
          page.summary.id = 'casual/test'; page.summary.kind = 'casual';
          location.hash = `${deckHref(page.summary.id)}&part=pod&pod=${key}`;
          drawDeck(page, deckViewOf(parseHash().params));
          assert(main.querySelector('.deck-other-tests').open);
          assert(main.querySelector('#sec-crosscheck'));
          assert.equal(parseHash().params.get('part'), 'advanced');
          assert.equal(parseHash().params.get('pod'), null);
        """)

    def test_guide_destination_opens_cards_and_focuses_after_reading_restore(self):
        self.run_js("""
          for (const kind of ['casual', 'commander']) {
            const page = makePage(); page.summary.kind = kind; page.summary.id = kind + '/test';
            page.guide = {changed_on: '2026-11-01', sections: [{title: 'Game plan', markdown: 'Use Elf.'}]};
            const hash = deckHref(page.summary.id) + '&part=guide';
            clear(main); location.hash = hash;
            drawDeck(page, deckViewOf(parseHash().params));
            const guide = main.querySelector('#sec-guide');
            assert.equal(guide.scrolled, undefined, 'load must restore reading position before the destination');
            assert.equal(panel('cards').hidden, false);
            assert(guide.querySelector('.guide-stale'));
            assert(guide.textContent.includes('Use Elf.'));
            assert.equal(location.hash, hash, 'Back/Forward retains the supported destination');
            flushTimers();
            assert.equal(guide.scrolled, 1);
            assert.equal(document.activeElement, guide);
            assert.equal(guide.getAttribute('tabindex'), '-1');
            tab('cards').click();
            assert(!location.hash.includes('part='));
            assert(!location.hash.includes('tab='));
          }
          // A direct or formerly valid link still reaches an honest empty-guide state.
          open('#/deck?id=casual%2Ftest&v=target&tab=analysis&part=guide');
          const empty = main.querySelector('#sec-guide'); flushTimers();
          assert(empty.textContent.includes('No play guide yet.'));
          assert.equal(empty.scrolled, 1);
          assert.equal(panel('cards').hidden, false);
        """)

    def test_pending_guide_jump_cannot_move_a_replacement_route_person_draw_or_tab(self):
        self.run_js("""
          const hash = '#/deck?id=casual%2Ftest&v=target&part=guide';
          for (const leave of [
            () => { routeToken += 1; },
            () => { state.profile = {...state.profile, id: 'user2'}; },
            () => { location.hash = '#/library'; },
            () => { clear(main); drawDeck(makePage()); },
            () => { tab('analysis').click(); },
            () => { clear(main); }
          ]) {
            state.profile = {id: 'matt', name: 'Matt', plays_as: 'user'};
            open(hash); const guide = main.querySelector('#sec-guide');
            leave(); const nextFocus = document.activeElement;
            flushTimers();
            assert.equal(guide.scrolled, undefined);
            assert.equal(document.activeElement, nextFocus, 'a stale jump cannot reclaim focus');
          }
          // Returning through the same supported address creates a fresh, owned jump.
          open(hash); const returned = main.querySelector('#sec-guide'); flushTimers();
          assert.equal(returned.scrolled, 1);
        """)

    def test_a_direct_practice_link_reaches_the_opening_hand_model_and_preserves_a_return_position(self):
        self.run_js("""
          const hash = '#/deck?id=casual%2Ftest&v=target&tab=practice';
          open(hash);
          const hand = main.querySelector('#sec-practice');
          flushTimers();
          assert.equal(hand.scrolled, 1);
          assert.equal(document.activeElement, hand);
          assert.equal(hand.open, true);
          assert(location.hash.endsWith('&tab=analysis&part=opening'));
          state.scroll.set(location.hash, {y: 800});
          open(hash);
          flushTimers();
          assert.equal(main.querySelector('#sec-practice').scrolled, undefined);
        """)

    def test_filtered_links_reach_the_cards_and_legacy_bookmarks_open_the_saved_archive(self):
        self.run_js("""
          const address = deckHref('casual/test', 'target') + '&tab=cards&filter=missing';
          open(address); flushTimers();
          const list = main.querySelector('#sec-cards');
          assert.equal(document.activeElement, list);
          assert.equal(list.scrolled, 1);
          assert(!main.querySelector('.deck-lists'));
          buttonText(panel('cards').querySelector('.deck-filter'), 'On the way2').click();
          assert(location.hash.endsWith('&tab=cards&filter=coming'));
          tab('analysis').click();
          assert(location.hash.endsWith('&tab=analysis'));

          state.scroll.set(address, {y: 900}); open(address); flushTimers();
          assert.equal(main.querySelector('#sec-cards').scrolled, undefined);
          const page = makePage();
          page.legacy_alternative = {list: 'Deck\\n2 Old Elf (FDN) 1', substitutes: 'Handwritten reason <raw>'};
          clear(main); location.hash = deckHref('casual/test', 'owned') + '&tab=analysis';
          load = (url, token, draw) => { assert(url.includes('version=target')); draw(page); };
          showDeck(parseHash().params, routeToken); flushTimers();
          assert.equal(location.hash, deckHref('casual/test') + '&part=legacy');
          const archive = main.querySelector('#sec-legacy');
          assert(archive.getAttribute('open') != null); assert.equal(document.activeElement, archive);
          same(archive.querySelectorAll('pre').map(node => node.textContent),
            [page.legacy_alternative.list, page.legacy_alternative.substitutes]);
          assert(!archive.querySelector('textarea'));
          assert(main.querySelector('#sec-cards').textContent.includes('Forest'));
        """)

    def test_an_unreadable_current_deck_with_history_offers_recovery_from_cards(self):
        self.run_js(r"""
          location.hash = deckHref('casual/test');
          for (const [status, data, expected] of [
            [500, {history_available:true}, ['View saved history', deckHistoryHref('casual/test')]],
            [500, {}, ['Back to the library', '#/library']],
            [404, {}, ['Back to the library', '#/library']],
          ]) {
            api = async () => { throw new ApiError(status, 'Deck load failed', data); };
            await showDeck(parseHash().params, routeToken);
            await Promise.resolve();
            const link = main.querySelector('a');
            same([link.textContent, link.getAttribute('href')], expected);
          }
        """)

    def test_banner_answers_can_i_build_it(self):
        self.run_js("""
          open('#/deck?id=casual%2Ftest&v=target');
          const banner = main.querySelector('.deck-avail');
          assert(banner.textContent.includes('3 missing from recorded copies'), banner.textContent);
          assert(!banner.textContent.includes('Planned list'));
          assert(banner.textContent.includes('4 free now · 2 on the way · 1 held elsewhere'));
          same(banner.querySelectorAll('.deck-avail-count').map(n => n.querySelector('strong').textContent), ['4', '2', '1']);
          assert(!main.querySelector('.deck-lists'));
          assert(!main.querySelector('#sec-legacy'));
          // Show missing opens the Cards tab on its Missing filter.
          buttonText(banner, 'Show missing').click();
          assert.equal(tab('cards').getAttribute('aria-selected'), 'true');
          assert(location.hash.includes('tab=cards') && location.hash.includes('filter=missing'), location.hash);
          const list = panel('cards').querySelector('.deck-cards');
          assert(list.textContent.includes('Bolt')); assert(!list.textContent.includes('Elf'));
          // Every card owned: "Ready to build"; on the way only: ready once they arrive.
          const page = makePage();
          page.owned.rows = [row('Elf', 6, 0)]; page.owned.totals = {...page.owned.totals, missing: 0};
          assert(availabilityBanner(page, {view: {tab: 'cards'}}).textContent.includes('Ready to build'));
          page.owned.rows = [row('Elf', 6, 0, [['order x', 2]])];
          assert(availabilityBanner(page, {view: {tab: 'cards'}}).textContent.includes('Ready once 2 cards arrive'));
        """)

    def test_banner_distinguishes_the_selected_list_from_the_packed_box_and_unknown_counts(self):
        self.run_js("""
          const data = makePage(), view = {tab: 'cards'};
          data.summary.status = 'built';
          data.assembled = {version: 'owned', main_count: 29, sideboard_count: 0, changed: true, remaining_count: 1};
          const details = () => availabilityBanner(data, {view});
          const banner = () => details().textContent;
          assert.equal(details().querySelector('summary').textContent, 'Collection availability · 3 missing from recorded copies');
          assert.equal(details().getAttribute('open'), null);
          assert(banner().includes('3 missing from recorded copies'));
          assert(!banner().includes('Packed in this box'));
          const box = deckAssemblySection(data);
          assert(box.textContent.includes('Packed in this box'));
          assert(box.textContent.includes('29 main-deck cards'));
          assert(box.textContent.includes('The recorded contents differ from the saved deck list.'));
          assert(banner().includes('4 here for this list · 2 on the way · 1 held elsewhere'));
          assert(!banner().includes('Free now'));
          data.owned.availability_confirmed = false;
          assert(banner().includes('Availability could not be confirmed'));
          assert(!banner().includes('missing from recorded copies'));
        """)

    def test_incoming_commander_does_not_make_an_empty_main_deck_ready(self):
        self.run_js("""
          const page = makePage();
          page.summary.kind = 'commander';
          page.summary.status = 'idea';
          page.sections = {Commander: [{name: 'Commander', qty: 1}]};
          page.owned.rows = [row('Commander', 1, 0, [['order x', 1]])];
          page.owned.totals.missing = 0;
          const banner = availabilityBanner(page, {view: {tab: 'cards'}});
          assert(banner.textContent.includes('No main-deck cards yet'), banner.textContent);
          assert(banner.textContent.includes('1 on the way'));
          assert(buttonText(banner, 'Show on the way'));
          assert(!banner.textContent.includes('Ready'));
        """)

    def test_direct_missing_list_labels_stale_and_provisional_counts(self):
        self.run_js("""
          location.hash = '#/deck?id=casual%2Ftest&filter=missing';
          const data = makePage(), view = deckViewOf(parseHash().params);
          data.summary.status = 'built';
          data.inventory_stale = 'The database is unreachable.';
          data.owned.availability_confirmed = false;
          drawDeck(data, view);
          const cards = main.querySelector('#deck-panel-cards');
          assert(cards.querySelector('.deck-avail-fold').querySelector('summary').textContent.includes('Collection counts are out of date'));
          const list = cards.querySelector('#sec-cards');
          assert(list.querySelector('.deck-avail-note').textContent.includes('last recorded availability'));
          assert(list.textContent.includes('Bolt'), 'Keep the last recorded missing cards inspectable');
          clear(main);
          delete data.inventory_stale;
          data.owned.provisional_box = true;
          drawDeck(data, view);
          assert(main.querySelector('#sec-cards').querySelector('.deck-avail-note').textContent.includes('still need checking'));
          clear(main);
          delete data.owned;
          drawDeck(data, view);
          assert(!main.querySelector('.deck-avail-note'), 'A private collection has no availability note');
        """)

    def test_empty_idea_directs_the_player_to_add_cards_for_the_selected_list(self):
        self.run_js("""
          state.may = null;
          const page = makePage();
          page.summary.status = 'idea';
          page.sections = {};
          page.owned.rows = [];
          page.owned.totals.missing = 0;
          location.hash = '#/deck?id=casual%2Ftest&v=owned';
          drawDeck(page, deckViewOf(parseHash().params));
          const head = main.querySelector('.deck-page-head');
          const actions = head.querySelectorAll('.btn-primary');
          same(actions.map(a => a.textContent), ['Add cards']);
          assert.equal(actions[0].getAttribute('href'), editHref(page.summary.id, 'target'));
          assert.equal(head.querySelector('.deck-build'), null);
          assert(!main.textContent.includes('Ready to build'));
          assert(panel('cards').textContent.includes('No main-deck cards yet'));
          assert(panel('cards').textContent.includes('This list has no cards yet.'));
          assert.equal(main.querySelector('#sec-owned'), null);
        """)

    def test_viewer_who_may_not_see_the_collection_gets_no_marks(self):
        self.run_js("""
          const page = makePage(); delete page.owned; delete page.tokens; delete page.table;
          state.profile = {id: 'user2', space: 'user2'};
          state.may = {spaces: ['user2'], see_inventory: ['user2']};
          clear(main); location.hash = '#/deck?id=casual%2Ftest&v=target&tab=cards';
          drawDeck(page, deckViewOf(parseHash().params));
          assert.equal(main.querySelector('.deck-avail'), null);
          assert(!main.textContent.includes('Show missing'));
          assert.equal(main.querySelector('.deck-filter'), null);
          assert.equal(main.querySelectorAll('.status').length, 0);
          assert.equal(main.querySelector('#sec-owned'), null);
          assert.equal(availabilityBanner(page, {view: {tab: 'cards'}}), null);
        """)

    def test_incoming_only_cards_name_each_source_in_banner_cards_and_prices(self):
        self.run_js("""
          const page = makePage();
          const sources = [
            {source: 'order 2026-10-14-singles', quantity: 1, order_id: '2026-10-14-singles', status: 'ordered'},
            {source: 'Autumn Starter', quantity: 2, product_id: 'autumn-starter',
              order_id: '2026-10-14-starter', status: 'preordered'}];
          page.owned.rows = [row('Elf', 6, 0, [['order 2026-10-14-singles', 1], ['Autumn Starter, preordered', 2]])];
          page.owned.rows[0].labels.incoming_sources = sources;
          page.owned.totals.missing = 0;
          page.sections = {Deck: page.sections.Deck.slice(0, 2)};
          clear(main); location.hash = '#/deck?id=casual%2Ftest&v=target&tab=cards&filter=coming';
          drawDeck(page, deckViewOf(parseHash().params));
          const banner = main.querySelector('.deck-avail');
          assert(banner.textContent.includes('Ready once 3 cards arrive'), banner.textContent);
          const list = panel('cards').querySelector('.deck-cards');
          const prices = panel('cards').querySelector('#sec-owned');
          assert(prices.querySelector('table'), 'Incoming-only deck still has the table');
          assert(prices.textContent.includes('Price table: 3 on the way'));
          assert(prices.textContent.includes('Nothing to buy'));
          for (const node of [banner, list, prices]) {
            assert(node.textContent.includes('order 2026-10-14-singles · ordered'), node.textContent);
            assert(node.textContent.includes('Autumn Starter · order 2026-10-14-starter · preordered'), node.textContent);
          }
          const mark = cardMarks(page).get('Elf');
          for (const full of [false, true]) {
            const chips = markChips(mark, full);
            same(chips.map((chip) => chip.textContent), [
              '1 on the way · order 2026-10-14-singles · ordered',
              '2 on the way · Autumn Starter · order 2026-10-14-starter · preordered']);
            assert(chips.every((chip) => chip.classList.contains('chip-wrap')));
          }
        """)

    def test_incoming_copies_allocate_across_sections_and_banner_combines_order(self):
        self.run_js("""
          const page = makePage();
          const source = {source: 'order x', quantity: 2, order_id: 'x', status: 'ordered'};
          page.owned.rows = [row('Elf', 7, 0, [['order x', 2]]), row('Bolt', 3, 1, [['order x', 1]])];
          page.owned.rows[0].labels.incoming_sources = [source];
          page.owned.rows[1].labels.incoming_sources = [{...source, quantity: 1}];
          page.owned.totals.missing = 1;
          page.sections.Sideboard = [{...page.sections.Deck[0], qty: 1}];
          const groups = deckGroups(page), marks = lineMarks(groups, cardMarks(page));
          const elves = groups.flatMap((g) => g.lines).filter((line) => line.name === 'Elf');
          assert.equal(elves.length, 2);
          const received = {...source, quantity: 1};
          same(marks.get(elves[0]).sources, [received]);
          same(marks.get(elves[1]).sources, [received]);
          assert.equal(marks.get(elves[1]).coming, 1);
          assert.equal(source.quantity, 2, 'source rows remain unchanged');
          const banner = availabilityBanner(page, {view: {tab: 'cards'}});
          assert(banner.textContent.includes('1 missing'));
          assert.equal(banner.querySelector('.deck-avail-sources').textContent, 'On the way: 3 from order x · ordered');
          delete page.owned;
          assert.equal(cardMarks(page).size, 0);
          assert.equal(availabilityBanner(page, {view: {tab: 'cards'}}), null);
        """)

    def test_cards_tab_marks_merges_and_filters(self):
        self.run_js("""
          cardsMode = () => 'list';
          open('#/deck?id=casual%2Ftest&v=target&tab=cards');
          const cards = panel('cards');
          // Two printings of Elf are one row, its printings in its subtitle; its copies on the way are marked.
          const elfRow = cards.querySelectorAll('.card-row').find((r) => r.textContent.includes('Elf'));
          assert.equal(elfRow.getAttribute('aria-haspopup'), 'dialog');
          assert.equal(elfRow.querySelector('.inspect-label').textContent, 'Elf');
          assert(elfRow.textContent.includes('FDN 1 ×4 · M21 2 Foil ×2'), elfRow.textContent);
          assert(elfRow.textContent.includes('2 on the way'));
          // Bolt: every copy visibly marked missing, and held by another deck.
          const boltRow = cards.querySelectorAll('.card-row').find((r) => r.textContent.includes('Bolt'));
          assert(boltRow.classList.contains('is-missing'));
          assert(boltRow.textContent.includes('3 missing') && boltRow.textContent.includes('1 held by Gruul Ramp'));
          // Basic lands have no marks; the filters offer only what has cards in it.
          const forestRow = cards.querySelectorAll('.card-row').find((r) => r.textContent.includes('Forest'));
          assert.equal(forestRow.querySelectorAll('.status').length, 0);
          // The filters count copies, as the banner does ("3 missing"); the line under one counts different cards.
          same(cards.querySelector('.deck-filter').querySelectorAll('button').map((b) => b.textContent),
               ['All', 'Missing3', 'On the way2', 'Held elsewhere1']);
          buttonText(cards.querySelector('.deck-filter'), 'On the way2').click();
          assert(location.hash.endsWith('filter=coming'), location.hash);
          assert(cards.querySelector('.deck-cards').textContent.includes('1 of 3 different cards'));
          // Under a filter a group's heading counts what the filter is about.
          assert.equal(cards.querySelector('.deck-cards').querySelector('.count').textContent, '(2 on the way)');
          // Pictures: tiles in the same viewer group, remembered on the device.
          buttonText(cards, 'Pictures').click();
          assert.equal(buttonText(cards, 'Pictures').getAttribute('aria-pressed'), 'true');
          assert(cards.querySelectorAll('.card-tile').length >= 1);
          assert.equal(cards.querySelectorAll('.card-tile-open')[0].getAttribute('data-viewer'), 'deck');
          assert.equal(cardRow(null, {name: 'Unknown'}).querySelector('.inspect-label'), null);
          assert.equal(cardTile(null, {name: 'Unknown'}).querySelector('.inspect-label'), null);
          const choice = cardTile(state.cards.get('Elf'), {onclick: () => {}});
          assert.equal(choice.querySelector('.card-tile-open').getAttribute('aria-haspopup'), null);
          assert.equal(choice.querySelector('.inspect-label'), null);
          // The price table is folded, with only the cards worth a look.
          const prices = cards.querySelector('#sec-owned');
          assert(prices.textContent.includes('Price table: 3 missing, about A$3.75 at the cheapest printings'));
          assert(!prices.querySelector('table').textContent.includes('Forest'));
        """)

    def test_head_and_key_cards(self):
        self.run_js("""
          open('#/deck?id=casual%2Ftest&v=target');
          const head = main.querySelector('.deck-page-head');
          assert.equal(head.querySelector('h1').textContent, 'Test Deck');
          assert(head.textContent.includes('Building'));
          assert(head.textContent.includes('60-card · 29 cards'));
          // The deck's colour identity as P1 pips (ui.js deckColourPieces), 22 px, never cost symbols.
          const pips = head.querySelector('.deck-head-pips');
          assert.equal(pips.getAttribute('role'), 'img');
          assert.equal(pips.getAttribute('aria-label'), 'Colours: red, green');
          assert(pips.matches('.id-pips-lg'));
          assert.equal(pips.querySelectorAll('.sym').length, 0);
          // No "build on your computer" sentence; More holds the rest.
          assert(!main.textContent.includes('on your computer'));
          const more = head.querySelectorAll('[role=menuitem]').map((i) => i.textContent);
          assert(!more.includes('Start a real game') && !more.includes('View recorded games'));
          for (const words of ['History', 'Export & print'])
            assert(more.includes(words), words);
          // The library's cover picker (cover.js) for a deck text the viewer may change, never a product.
          assert(more.includes('Change library picture…'));
          const product = makePage();
          product.summary = { ...product.summary, id: 'product/box', read_only: true };
          assert(!deckMoreItems(product).some((i) => i && i.label === 'Change library picture…'));
          // Key cards: the most-copied spells, big, in their own viewer group.
          const key = panel('cards').querySelector('.deck-key-cards');
          same(key.querySelectorAll('.card-tile-name').map((n) => n.textContent), ['Elf', 'Bolt']);
          assert.equal(key.querySelectorAll('.card-tile-open')[0].getAttribute('data-viewer'), 'key');
        """)

    def test_library_picture_in_the_head_and_its_change_redraws_the_page(self):
        self.run_js("""
          const withCover = makePage();
          withCover.summary.cover = {name: 'Elf', art: '/img/fdn/1/art_crop', auto: true};
          clear(main); location.hash = '#/deck?id=casual%2Ftest&v=target';
          drawDeck(withCover, deckViewOf(parseHash().params));
          const pic = main.querySelector('.deck-head-cover');
          assert(pic && pic.parentNode.getAttribute('class') === 'deck-title-row');
          assert(pic);
          assert.equal(pic.getAttribute('aria-hidden'), 'true');
          assert.equal(pic.querySelector('img').getAttribute('src'), '/img/fdn/1/art_crop');
          // Without a cover the same slot holds the deck icon.
          open('#/deck?id=casual%2Ftest&v=target');
          assert(main.querySelector('.deck-head-cover').querySelector('.icon-decks'));
          assert.equal(main.querySelector('.deck-head-cover').querySelector('img'), null);
          // The More item opens the picker; its save draws this deck's page again (route) and forgets the library.
          let picked = null, routed = 0;
          openCoverPicker = (id, onDone) => { picked = [id, onDone]; };
          route = () => { routed += 1; };
          state.library = {decks: []};
          deckMoreItems(withCover).find((i) => i && i.label === 'Change library picture…').onclick();
          assert.equal(picked[0], 'casual/test');
          picked[1]({name: 'Bolt'}, 4);
          assert.equal(routed, 1);
          assert.equal(state.library, null);
          // Saved after the page was left: nothing is drawn again.
          location.hash = '#/library';
          picked[1]({name: 'Bolt'}, 5);
          assert.equal(routed, 1);
        """)

    def test_header_uses_computed_colours_and_a_safe_hero_fallback(self):
        self.run_js("""
          const page = makePage();
          page.summary.cover = {name: 'Elf', art: '/img/fdn/1/art_crop'};
          let head = deckHeader(page);
          const title = head.querySelector('.deck-title-row');
          assert(title.querySelector('.deck-head-cover'));
          assert(head.querySelector('.deck-stripe').getAttribute('aria-hidden') === 'true');
          assert(head.getAttribute('style').includes('var(--stripe-r)'));
          assert(head.getAttribute('style').includes('var(--stripe-g)'));
          assert(head.getAttribute('style').includes('linear-gradient(90deg'));
          assert.equal(head.querySelector('.deck-header-id').textContent, 'casual/test');
          assert.equal(head.querySelector('.deck-head-pips').parentNode.getAttribute('class'), 'deck-meta');
          // A failed picture restores the ordinary text colour and placeholder; the title never vanishes.
          head.querySelector('img').fire('error');
          assert.equal(head.querySelector('.deck-head-cover').querySelector('img'), null);
          assert(head.querySelector('.deck-head-cover').querySelector('.icon-decks'));
          assert.equal(title.querySelector('h1').textContent, 'Test Deck');
          // Unknown art URLs never become a hero request; unknown cards never claim colourless identity.
          page.summary.cover.art = 'https://example.com/picture';
          page.sections = {Deck: [{qty: 1, name: 'Unknown', card: null}]};
          head = deckHeader(page);
          assert.equal(head.querySelector('.deck-head-cover').querySelector('img'), null);
          assert.equal(head.querySelector('.deck-stripe'), null);
          assert.equal(head.querySelector('.deck-head-pips'), null);
          assert.equal(head.querySelector('h1').textContent, 'Test Deck');
          // A readable colourless list retains its explicit C and neutral stripe.
          page.sections.Deck[0].card = card('Relic', 'Artifact', 2, []);
          head = deckHeader(page);
          assert.equal(head.querySelector('.deck-head-pips').getAttribute('aria-label'), 'Colourless');
          assert(head.getAttribute('style').includes('var(--stripe-c)'));
        """)

    def test_a_token_without_a_picture_shows_labelled_example_art(self):
        self.run_js("""
          const list = tokenNeedList([
            {key: 'a', name: 'Ooze', state: 'none', image: null, example: '/img/tx/9/small', cards: []},
            {key: 'b', name: 'Zombie', state: 'ready', image: '/img/tm/1/small', example: null, cards: []},
            {key: 'name:Mystery', name: 'Mystery', state: 'none', image: null, cards: []}]);
          const needs = list.querySelectorAll('.token-need');
          assert.equal(needs[0].querySelector('.token-need-example').textContent, 'Example art');
          // E7-S33: the small picture is in the compact row's summary, the label in its body.
          assert(needs[0].querySelector('.token-row').querySelector('img'));
          assert.equal(needs[0].querySelector('.token-row').querySelector('.token-need-example'), null);
          assert(needs[0].querySelector('.token-need-body').querySelector('.token-need-example'));
          assert.equal(needs[0].querySelector('img').getAttribute('src'), '/img/tx/9/small');
          assert.equal(needs[1].querySelector('.token-need-example'), null);
          assert.equal(needs[1].querySelector('img').getAttribute('src'), '/img/tm/1/small');
          // No picture and no example: the token placeholder (a target glyph, the P/T not known), unlabelled.
          assert.equal(needs[2].querySelector('.token-need-example'), null);
          assert(needs[2].querySelector('.tok-thumb-target'));
          assert.equal(needs[2].querySelector('.tok-thumb-fallback').textContent, '');
        """)

    def test_every_live_matchup_shows_its_range_without_a_finished_verdict(self):
        self.run_js("""
          fitWidth = (host, draw) => draw(300);
          const live = liveBox({});
          const sides = [{title: 'Elves'}, {title: 'Angels'}];
          const job = {status: 'running', done: 50, total: 200, wins: [30, 18], other: 2,
            range: {value: .6, low: .3, high: .8}, mode: 'fixed'};
          for (const via of [null, {title: 'Field run of Elves', link: '#/deck?id=casual/elves&part=field'},
                                   {title: 'Test of a change to Elves', link: '#/variant?test=abc'}]) {
            live.update({sides, job: {...job, via}});
            const range = live.node.querySelector('.mu-live-range');
            assert.equal(range.hidden, false);
            assert(range.textContent.includes('Live range: wider while games are still being played'));
            const bar = range.querySelector('.range-bar');
            assert.equal(bar.getAttribute('role'), 'img');
            assert(bar.getAttribute('aria-label').includes("Elves's live range"));
            assert(bar.getAttribute('class').includes('is-live'));
            assert(!live.node.textContent.includes('About even'));
            assert(!live.node.textContent.includes('Slightly ahead'));
            assert.equal(live.node.querySelector('.actions').hidden, !!via);
          }
          live.update({sides, job: {...job, status: 'queued'}});
          assert.equal(live.node.querySelector('.mu-live-range').hidden, true);
          live.update({sides, job: {...job, done: 0, wins: [0, 0], other: 0, range: null}});
          assert.equal(live.node.querySelector('.mu-live-range').hidden, true);
        """)

    def test_stats_verdict_strip(self):
        self.run_js("""
          const st = {curve: {average_mv: 2.5}, lands: {effective: 22, recommended: 24.7, verdict: 'low'},
            colours: {colours: [{name: 'red', ok: false}, {name: 'green', ok: true}]},
            commander: {ok: true, problems: [], bracket: {label: 'Bracket 2'}}};
          const strip = statsVerdict(st, {target_bracket: 2});
          const text = strip.textContent;
          same(strip.querySelectorAll('.verdict-label').map(label => label.textContent),
            ['Average mana value', 'Lands', 'Colour sources', 'Deck rules', 'Bracket']);
          for (const words of ['Average mana value', '2.5', 'Lands', '22', 'the formula says 24.7', 'Low', 'Red',
                               'Deck rules', 'Followed', 'Bracket 2', 'aims for Bracket 2']) assert(text.includes(words), words);
          // Chips only where something's off.
          same(strip.querySelectorAll('.status').map((s) => s.textContent), ['Low', 'Short']);
          // Advice for tuning, never a blocker: amber, not red.
          assert.equal(strip.querySelectorAll('.status-crit').length, 0);
          assert.equal(strip.querySelectorAll('.status-warn').length, 2);
          assert(text.includes('Partly checked') && text.includes('Some checks unavailable'));
          st.commander.bracket.minimum = 3;
          assert(statsVerdict(st, {}).textContent.includes('At least 3'));
          const fine = statsVerdict({curve: {average_mv: 3}, lands: {effective: 24, recommended: 24, verdict: 'ok'},
            colours: {colours: [{name: 'green', ok: true}]}}, {});
          assert.equal(fine.querySelectorAll('.status').length, 0);
          assert(fine.textContent.includes('Ok; the formula says 24'));
          assert(fine.textContent.includes('Enough'));
          const unknown = statsVerdict({lands: {effective: 24}}, {});
          assert(!unknown.textContent.includes('Ok'));
        """)

    def test_stats_flags_incomplete_casual_and_colour_checks(self):
        self.run_js("""
          const data = makePage();
          const rows = [{section: 'Deck', name: 'Unrecognised card', qty: 1}];
          const st = {unresolved: rows, casual_problems: [],
            colours: {ok: null, colours: [{name: 'green', ok: true}]}};
          const verdict = statsVerdict(st, data.summary);
          assert(!verdict.textContent.includes('Enough'));
          assert(verdict.textContent.includes('Deck rulesPartly checked'));
          assert(verdict.textContent.includes('Colour sourcesPartly checked'));
          const rules = casualRulesPanel(st, data.summary);
          assert(rules.textContent.includes('Card-specific copy limits'));
          assert(!rules.textContent.includes('Meets the local 60-card rules'));
          const broken = {...st, casual_problems: ['59 cards; a casual deck has at least 60.']};
          const knownVerdict = statsVerdict(broken, data.summary);
          assert(knownVerdict.textContent.includes('Deck rulesBroken'));
          assert(knownVerdict.textContent.includes('Breaks a rule'));
          const knownRules = casualRulesPanel(broken, data.summary);
          assert(knownRules.textContent.includes('59 cards'));
          assert(knownRules.textContent.includes('Card-specific copy limits'));
          assert(landPanel({...st, lands: {effective: 20, lands: 20}}).textContent.includes('from recognised cards only'));
          const colours = colourPanel({unresolved: rows, colours: {ok: null, colours: []}});
          assert(colours.textContent.includes('among the recognised cards'));
          const assessed = statsVerdict({colours: {ok: null, colours: [{name: 'green', ok: true}]}}, {});
          assert(assessed.textContent.includes('Partly checked'));
        """)

    def test_analysis_verdict_opens_the_finding_with_keyboard_focus(self):
        self.run_js("""
          const data = makePage();
          data.stats = {casual_problems: ['This draft has too few cards.'],
            curve: {creatures: 0, noncreatures: 0, buckets: []},
            lands: {effective: 12, recommended: 24, band: 1, verdict: 'low'},
            colours: {ok: false, colours: [{colours: 'G', name: 'green', ok: false,
              hardest: {cost_in_colours: 'G', turn: 1, needed: 14, have: 4, have_lands: 4, margin: -10}}]}};
          const section = statsSection(data); main.append(section);
          for (const [name, id] of [['Inspect lands', 'h-lands'], ['Inspect sources', 'h-colours'], ['Review rules', 'h-casual-rules']]) {
            const detail = section.querySelector('#'+id).closest('details');
            assert(!detail.open);
            const action = buttonText(section.querySelector('.verdict-strip'), name);
            assert.equal(action.parentNode.querySelector('.verdict-label').tag, 'span');
            action.click();
            assert(detail.open);
            assert(document.activeElement === detail.querySelector('summary'), `Focus missing for ${name}`);
            assert(detail.scrolled > 0);
          }
          assert(!statsVerdict(data.stats, data.summary).querySelector('button'), 'Library glance stays read-only');
        """)

    def test_land_chart_keeps_tick_labels_apart_on_a_narrow_screen(self):
        self.run_js("""
          const host = el('div');
          drawLandChart(host, {effective: 92, recommended: 34, band: 2}, 240);
          const positions = host.querySelectorAll('.axis-text').map(node => Number(node.getAttribute('x')));
          assert(positions.length >= 3);
          assert(positions.slice(1).every((x, i) => x - positions[i] >= 32), positions.join(', '));
          drawLandChart(host, {effective: 0, recommended: 34, band: 2}, 240);
          assert(host.querySelectorAll('.axis-text').every(node => Number(node.textContent) >= 0));
        """)

    def test_mana_curve_keeps_focus_on_the_same_bucket_after_resizing(self):
        self.run_js("""
          const host = el('div'); main.append(host);
          const buckets = ['0', '1', '2'].map((mv, total) => ({mv, total, creatures: total, noncreatures: 0}));
          drawCurve(host, {buckets}, 640, () => {});
          host.querySelectorAll('.col')[1].focus();
          drawCurve(host, {buckets}, 240, () => {});
          assert(document.activeElement === host.querySelectorAll('.col')[1], 'Focus lost across curve redraw');
        """)

    def test_matchups_tab_one_row_per_opponent(self):
        self.run_js("""
          const side = (id, title, version = 'target') => ({id, title, version, current: true});
          const result = (b, updated, value) => ({key: b.id + updated, sides: [side('casual/test', 'Test Deck'), b],
            games: 800, winrate: {value, low: value - .02, high: value + .02, balanced: true}, updated, by: 'Matt',
            engine: {current: true}});
          const angels = side('casual/angels', 'Angels'), otters = side('casual/otters', 'Otters');
          state.library = {decks: [{id: 'casual/test', kind: 'casual', card_count: 60, title: 'Test Deck'},
            {id: 'casual/angels', kind: 'casual', card_count: 60, title: 'Angels'},
            {id: 'casual/otters', kind: 'casual', card_count: 60, title: 'Otters'},
            {id: 'casual/rabbits', kind: 'casual', card_count: 60, title: 'Rabbits'},
            {id: 'commander/gisa', kind: 'commander', card_count: 100, title: 'Gisa'},
            {id: 'product/fdn-beginner-box/cats', kind: 'casual', card_count: 20, title: 'Cats'}], halves: []};
          const page = makePage();
          page.matchups = {ai: null, running: [], forge: {ready: true}, cards: null,
            results: [result(angels, '2026-10-01T10:00:00', .4), result(otters, '2026-10-02T10:00:00', .6),
                      result(angels, '2026-10-04T10:00:00', .45)]};
          // Starting a matchup requires permission to start runs.
          runsAllowed = () => false;
          assert(!deckMatchupsPart(page).querySelectorAll('a').some((a) => a.textContent === 'Simulate a 1v1 matchup'));
          runsAllowed = () => true;
          const part = deckMatchupsPart(page); main.append(part);
          // The matchup screens' rows (deckResultParts): one per opponent, best first, the newest of a pair's
          // results shown and the earlier one folded.
          const rows = part.querySelectorAll('.mu-list')[0].children;
          assert.equal(rows.length, 2);                                  // Angels once, Otters once
          assert(rows[0].textContent.includes('Otters') && rows[0].textContent.includes('60'), rows[0].textContent);
          assert(rows[1].textContent.includes('Angels') && rows[1].textContent.includes('45'), rows[1].textContent);
          assert(part.querySelector('.mu-earlier-results').textContent.includes('Earlier results (1)'));
          assert(!part.querySelector('.mu-not-played'));
          assert(!part.querySelectorAll('a').some(link => link.textContent === 'Simulate a 1v1 matchup'));
          // Asked for only when the tab opens: a page drawn without its matchups fetches them.
          let asked = null; api = async (path) => { asked = path; return {matchups: page.matchups}; };
          const lazy = makePage(); main.append(deckMatchupsPart(lazy));
          assert.equal(asked, '/api/deck?id=casual%2Ftest&version=target');
          for (let i = 0; i < 10; i++) await null;
          assert.equal(lazy.matchups, page.matchups);
        """)

    def test_guide_names_are_text_links_with_symbols(self):
        self.run_js("""
          state.cards = new Map([['Llanowar Elves', card('Llanowar Elves', 'Creature — Elf', 1)]]);
          const parts = guideCardText('Tap Llanowar Elves ({T}) for {G}.');
          // A span with the button role, so a long name wraps like the words around it.
          const link = parts.find((p) => p.tag === 'span' && p.getAttribute('role') === 'button');
          assert(link.getAttribute('class').includes('card-link-text'));
          assert.equal(link.getAttribute('tabindex'), '0');
          assert.equal(link.getAttribute('data-viewer'), 'guide');
          assert.equal(parts.filter((p) => p.tag === 'img').length, 2);    // {T} and {G} as symbols
          assert(!parts.some((p) => typeof p === 'string' && p.includes('{T}')));
        """)

    def test_big_tile_falls_back_from_the_large_picture(self):
        self.run_js("""
          // The large picture is offered; when it can't load, the small and normal ones are, and the picture
          // stays (cardTile's own error listener used to remove it first). A second failure leaves the words.
          const tile = bigTile(elf, {qty: 4, name: 'Elf'});
          const img = tile.querySelector('.card-tile-img');
          assert.equal(img.getAttribute('srcset'), '/img/fdn/1/small 146w, /img/fdn/1/normal 488w, /img/fdn/1/large 672w');
          img.fire('error');
          assert(tile.contains(img));
          assert.equal(img.getAttribute('srcset'), '/img/fdn/1/small 146w, /img/fdn/1/normal 488w');
          img.fire('error');
          assert(!tile.contains(img));
          assert(tile.querySelector('.card-tile-text'));
          // A tile without a large picture removes a picture that fails, as before.
          const plain = cardTile(elf, {}); const p = plain.querySelector('.card-tile-img');
          p.fire('error'); assert(!plain.contains(p));
        """)

    def test_a_card_in_the_deck_and_the_sideboard_is_marked_once(self):
        self.run_js("""
          cardsMode = () => 'list';
          const page = makePage();
          page.sections.Sideboard = [{qty: 1, name: 'Bolt', set: 'fdn', number: '3', finish: 'nonfoil', card: bolt}];
          // 4 Bolts needed, 1 missing, 1 more held by Gruul Ramp: the missing copy is the sideboard's.
          page.owned.rows = [row('Elf', 6, 0), row('Bolt', 4, 1, [], [['Gruul Ramp', 1]])];
          page.owned.totals = {...page.owned.totals, missing: 1};
          clear(main); location.hash = '#/deck?id=casual%2Ftest&v=target&tab=cards';
          drawDeck(page, deckViewOf(parseHash().params));
          const rows = panel('cards').querySelectorAll('.card-row').filter((r) => r.textContent.includes('Bolt'));
          assert.equal(rows.length, 2);
          const [first, side] = rows;
          assert(!first.textContent.includes('issing') && !first.textContent.includes('Gruul Ramp'), first.textContent);
          assert(side.textContent.includes('1 missing') && side.textContent.includes('1 held by Gruul Ramp'), side.textContent);
          assert(side.classList.contains('is-missing')); assert(!first.classList.contains('is-missing'));
          same(panel('cards').querySelector('.deck-filter').querySelectorAll('button').map((b) => b.textContent),
               ['All', 'Missing1', 'Held elsewhere1']);
          buttonText(panel('cards').querySelector('.deck-filter'), 'Held elsewhere1').click();
          const held = panel('cards').querySelector('#sec-cards');
          assert(held.textContent.includes('Sideboard') && held.textContent.includes('Gruul Ramp'));
          assert.equal(held.querySelectorAll('.card-row').length, 1);
          // Some copies missing: "1 of 2 missing".
          const part = lineMarks([{lines: [{name: 'Bolt', qty: 2}]}], new Map([['Bolt', {need: 2, missing: 1, coming: 0, held: []}]]));
          const mark = [...part.values()][0];
          same(markChips(mark).map((c) => c.textContent), ['1 of 2 missing']);
          // Even a fully missing card keeps a visible count, with its need and usable copies in the viewer.
          const gone = {need: 1, missing: 1, coming: 0, held: []};
          assert(markChips(gone)[0].matches('.status-warn'));
          same(markChips(gone).map((c) => c.textContent), ['1 missing']);
          same(markChips(gone, true).map((c) => c.textContent), ['Missing · need 1, here 0']);
          same(markChips(mark, true).map((c) => c.textContent), ['1 of 2 missing · need 2, here 1']);
        """)

    def test_guide_viewer_has_each_card_once(self):
        self.run_js("""
          state.cards = new Map([['Elf', elf], ['Bolt', bolt]]);
          const p = el('p', {}, guideCardText('Elf first, then Bolt, then Elf again.'));
          main.append(p);
          const links = p.querySelectorAll('[data-viewer]');
          assert.equal(links.length, 3);
          let opened = null; openCardViewer = (items, start, opts) => { opened = {items, start, opts}; };
          links[2].click();                                   // the second "Elf"
          same(opened.items.map((i) => i.card.name), ['Elf', 'Bolt']);
          assert.equal(opened.start, 0); assert.equal(opened.opts.trigger, links[2]);
          // Enter and Space open it too (it's a span with the button role).
          opened = null; links[1].fire('keydown', {key: 'Enter'}); assert.equal(opened.start, 1);
          opened = null; links[1].fire('keydown', {key: 'a'}); assert.equal(opened, null);
          // Commander key cards follow what the guide names most, after the commander.
          const page = makePage();
          page.summary.kind = 'commander';
          const big = card('Big', 'Creature — Wurm', 7);
          page.sections = {Commander: [{qty: 1, name: 'Elf', card: elf}], Deck: [
            {qty: 1, name: 'Big', card: big}, {qty: 1, name: 'Bolt', card: bolt}]};
          state.cards = new Map([['Elf', elf], ['Big', big], ['Bolt', bolt]]);
          page.guide = {sections: [{title: 'Game plan', markdown: 'Elf, then Bolt. Bolt again.'}]};
          same(keyCardsPart(page, 3).querySelectorAll('.card-tile-name').map((n) => n.textContent), ['Elf', 'Bolt', 'Big']);
        """)

    def test_head_links_to_build_decks_beside_edit(self):
        self.run_js("""
          state.may = null;
          const buttons = (page) => { const head = deckHeader(page);
            return {head, build: head.querySelector('.deck-build'), edit: head.querySelector('.deck-actions')?.querySelector('a'),
              more: head.querySelectorAll('[role=menuitem]').map((i) => i.textContent)}; };
          const classes = (node) => node.getAttribute('class').split(' ');
          // Edit cards is primary. Packing stays beside it with the deck and list in its address.
          open('#/deck?id=casual%2Ftest&v=target');
          const headRow = main.querySelector('.deck-head-actions');
          const link = headRow.querySelector('.deck-build');
          assert.equal(link.textContent, 'Build deck');
          assert.equal(link.getAttribute('href'), '#/assembly?deck=casual%2Ftest&version=target');
          assert(!classes(link).includes('btn-primary'));
          assert.equal(main.querySelector('.deck-page-head').querySelectorAll('.btn-primary').length, 1);
          assert(classes(headRow.querySelector('.deck-actions').querySelector('a')).includes('btn-primary'));
          assert.equal(headRow.querySelector('.deck-actions').nextElementSibling, link);
          const test = link.nextElementSibling;
          assert.equal(test.textContent, 'Test');
          assert.equal(test.getAttribute('aria-label'), 'Test deck with Forge gauntlet');
          assert.equal(test.nextElementSibling.querySelector('button').getAttribute('aria-label'), 'More for this deck');
          // The head stays over every tab.
          tab('analysis').click();
          assert.equal(main.querySelector('.deck-build'), link);
          // It's left More, which keeps the rest.
          let page = makePage();
          let seen = buttons(page);
          assert(!seen.more.includes('Build decks'));
          assert.equal(buttons(page).build.getAttribute('href'), '#/assembly?deck=casual%2Ftest&version=target');
          // A trial is a precon not owned, and Build decks doesn't offer it.
          page = makePage(); page.summary = {...page.summary, status: 'idea', trial: {file: 'X_Y'}};
          assert.equal(buttons(page).build, null);
          assert(classes(buttons(page).edit).includes('btn-primary'));
          // An idea is the same.
          page = makePage(); page.summary = {...page.summary, status: 'idea'};
          assert.equal(buttons(page).build.textContent, 'Build deck');
          page.sections.Deck = [];
          assert.equal(buttons(page).edit.textContent, 'Add cards');
          assert.equal(buttons(page).build, null);
          // Built: reviewing it isn't the next step, so Edit keeps the primary.
          page = makePage(); page.summary = {...page.summary, status: 'built'};
          seen = buttons(page);
          assert.equal(seen.edit.textContent, 'Edit');
          assert.equal(seen.edit.getAttribute('aria-label'), 'Edit cards');
          assert.equal(seen.edit.getAttribute('href'), editHref(page.summary.id, 'target'));
          assert.equal(seen.build.textContent, 'Review');
          assert.equal(seen.build.getAttribute('aria-label'), 'Review box');
          assert.equal(seen.build.getAttribute('href'), '#/box-review?id=casual%2Ftest');
          assert(seen.more.includes('Collection availability'));
          assert(seen.more.includes('Pack or take apart'));
          assert(seen.more.indexOf('Pack or take apart') < seen.more.indexOf('Compare with…'));
          assert(seen.more.indexOf('Compare with…') < seen.more.indexOf('History'));
          assert(seen.more.indexOf('History') < seen.more.indexOf('Check copies at home'));
          assert(!classes(seen.build).includes('btn-primary'));
          assert(classes(seen.edit).includes('btn-primary'));
          // A product keeps Save as a new deck as its primary.
          page = makePage(); page.summary = {...page.summary, id: 'product/box', status: null, read_only: true};
          seen = buttons(page);
          assert.equal(seen.edit.textContent, 'Save as a new deck');
          assert.equal(seen.build.textContent, 'Build deck');
          assert(!classes(seen.build).includes('btn-primary'));
          // Reading a public collection never supplies a packing link for its decks.
          page = makePage(); state.profile = {id: 'user2', space: 'user2'}; state.may = {spaces: ['user2']};
          assert.equal(buttons(page).build, null);
          assert.equal(buttons(page).edit.textContent, 'Try a change');
          state.may = {spaces: ['user2'], see_inventory: ['home', 'user2'], see_home_records: false};
          assert.equal(buttons(page).build, null);
          page.summary = {...page.summary, space: 'user2', id: 'user2/casual/elves'};
          assert.equal(buttons(page).build.getAttribute('href'), '#/assembly?deck=user2%2Fcasual%2Felves&version=target');
          state.may = {spaces: [], see_inventory: ['home', 'user2']};
          assert.equal(buttons(page).build, null);
        """)

    def test_head_buttons_fit_a_phone_and_the_lab(self):
        css = (WEB / "deck.css").read_text(encoding="utf-8")
        # The title gets its own row on a phone. Enlarged text can wrap, and More's menu opens from the right.
        narrow = css.split("@media (max-width: 767px)", 1)[1].split("@media", 1)[0]
        self.assertIn(".deck-page-head:has(.deck-build) > .deck-title-row { grid-column: 1 / -1; }", narrow)
        self.assertIn("flex-wrap: wrap;", narrow)
        self.assertIn("> .menu-wrap { margin-left: auto; }", narrow)
        self.assertIn(".deck-build { flex: none; white-space: nowrap; }", css)
        # Tablet title/action allocation is measured by the populated rendered composition suite;
        # the retired art-overlay title cap is no longer a layout requirement.

    def test_head_keeps_the_title_row_and_links_keep_the_tab(self):
        self.run_js("""
          // The editor's sentence beside a product's button goes under the facts, not into the button row.
          const real = deckActions;
          deckActions = () => el('div', {class: 'deck-actions'}, el('a', {class: 'btn btn-primary', text: 'Save as a new deck'}),
            el('span', {class: 'sub', text: 'Product decks stay as they came.'}));
          open('#/deck?id=casual%2Ftest&v=target');
          deckActions = real;
          const head = main.querySelector('.deck-page-head');
          const actions = head.querySelector('.deck-head-actions');
          assert.equal(actions.querySelector('.sub'), null);
          assert.equal(head.querySelector('.deck-head-note').textContent, 'Product decks stay as they came.');
          assert.equal(actions.querySelector('.menu-button').getAttribute('aria-label'), 'More for this deck');
          // The first draw never scrolls the window to the tab strip.
          assert.equal(tab('cards').scrolled, undefined);
          tab('analysis').click();
          assert(location.hash.endsWith('&tab=analysis'));
          // "Nothing to buy" is words, not a chip.
          const fine = makePage(); fine.owned.rows = [row('Elf', 6, 0)]; fine.owned.totals = {...fine.owned.totals, missing: 0};
          const prices = ownedSection(fine);
          assert(prices.textContent.includes('Nothing to buy'));
          assert.equal(prices.querySelectorAll('.status').length, 0);
        """)

    def test_commander_rules_kept_have_no_chips(self):
        self.run_js("""
          assert.equal(checkItem(true, 'One copy of each card').querySelectorAll('.status').length, 0);
          assert(checkItem(true, 'x').querySelector('.check-ok'));
          same(checkItem(false, 'x').querySelectorAll('.status').map((c) => c.textContent), ['Problem']);
          same(checkItem(null, 'x').querySelectorAll('.status').map((c) => c.textContent), ['Not checked']);
        """)

if __name__ == "__main__":
    unittest.main()
