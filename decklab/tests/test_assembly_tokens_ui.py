"""Build decks' tokens as pictures: plainly optional, and never in the way of finishing."""
import unittest

from decklab.tests import test_assembly_completion_ui as completion
from decklab.tests.test_workspace_ui import NODE, WEB


SETUP = """
  window.matchMedia('(min-width: 1000px)').matches = false;
  const zombie = {key:'k-zombie', name:'Zombie', kind:'token', state:'ready', image:'/img/tfdn/1/small', packing_key:'a'.repeat(64),
    cards:[{row:0, front:'Zombie', back:'Zombie Knight', side:'front', quantity:3, img:'/img/tfdn/1/small', back_img:'/img/tfdn/2/small', example_art:false}]};
  const noCard = {key:'k-ape', name:'Ape', kind:'token', state:'none', image:'/img/tfdn/3/small', cards:[], stand_ins:[]};
  const coming = {key:'k-fish', name:'Fish', kind:'token', state:'incoming', image:null, on_the_way:2, cards:[], stand_ins:[]};
  const monarch = {key:'k-monarch', name:'The Monarch', kind:'reminder', state:'ready', image:null, packing_key:'b'.repeat(64),
    cards:[{row:1, front:'The Monarch', back:'', side:'front', quantity:1, img:null, back_img:null}]};
  const spirit = {key:'k-spirit', name:'Spirit', kind:'token', side:'opponent', state:'ready', image:null, packing_key:'c'.repeat(64),
    cards:[{row:2, front:'Spirit', back:'', side:'front', quantity:1, img:'/img/tfdn/4/small', back_img:null, example_art:true}]};
  const tokened = (needs=[zombie], extra={}) => ({...item(), tokens:{needs, copies:[], unlisted:[], ...extra}});
  const tokenTicks = () => main.querySelectorAll('.pack-tick-optional');
  const tokenStep = () => main.querySelectorAll('.pack-step').find(s => s.textContent.includes('Tokens (optional)'));
  const openPlan = (decks, extra={}, resume=false) => { drawChecklist({...plan(decks), ...extra}, resume); return packingProgressView; };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class AssemblyTokensUiTests(unittest.TestCase):
    def run_js(self, scenario):
        completion.AssemblyCompletionUiTests.run_js(self, SETUP + scenario)

    def test_a_token_is_a_picture_with_its_name_and_one_short_line(self):
        self.run_js("""
          openPlan([tokened([zombie, noCard, coming, monarch, spirit])]); await settle();
          const step = tokenStep(), tiles = step.querySelectorAll('.card-tile');
          assert(!step.open);
          same(tiles.map(t => t.querySelector('.card-tile-name').textContent), ['Zombie', 'Ape', 'Fish', 'The Monarch', 'Spirit']);
          same(tiles.map(t => t.querySelector('.card-tile-meta')?.textContent ?? null), ['Zombie side', 'No card available', '2 on the way', null, null]);
          // Both faces, the copies, and a dimmed example where there's no card.
          assert.equal(tiles[0].querySelector('.card-tile-img').getAttribute('src'), '/img/tfdn/1/small');
          assert.equal(tiles[0].querySelector('.card-tile-back').getAttribute('src'), '/img/tfdn/2/small');
          assert.equal(tiles[0].querySelector('.card-tile-qty').textContent, '×3');
          assert.equal(tiles[1].querySelector('.card-tile-img').getAttribute('src'), '/img/tfdn/3/small');
          assert(tiles[1].classList.contains('is-missing'));
          assert(!tiles[0].classList.contains('is-missing'));
          // No card and on the way have no tick.
          assert.equal(tokenTicks().length, 3);
          // Reminders and the opponent's are told apart by a heading, not more words on each tile.
          same(step.querySelectorAll('h4').map(h => h.textContent), ['Reminders', 'For your opponent']);
          // No list of sentences: one short line for the whole step.
          assert.equal(step.querySelector('.pack-list'), null);
          same(step.querySelector('.pack-step-body').children.filter(n => n.tag === 'p').map(p => p.textContent),
            ['Bring the token cards you want to use. Markers work too.']);
        """)

    def test_longer_words_open_in_the_tokens_own_viewer_group(self):
        self.run_js("""
          openPlan([tokened([zombie, noCard, spirit])]); await settle();
          const opens = tokenStep().querySelectorAll('.card-tile-open');
          const group = viewerGroup(opens[0]);
          assert.equal(opens[0].getAttribute('data-viewer'), 'pack-tokens');
          same(group.items.map(i => i.caption), ['Grab Zombie / Zombie Knight ×3 (Zombie side only, can be sleeved) for Zombie',
            'No Ape token card is available to pack. Example art: printing not recorded.',
            'For your opponent: Grab Spirit ×1 for Spirit. Example art: printing not recorded.']);
          assert.equal(group.items[0].card.img, '/img/tfdn/1/normal');
          assert(group.items[1].card.name.startsWith('Example art'));
          assert(!group.items[0].card.name.startsWith('Example art'));
          // The cards' viewer stays the cards': no token joins it.
          assert.equal(main.querySelector('.pack-tiles').querySelector('.card-tile-open').getAttribute('data-viewer'), 'packing');
        """)

    def test_a_token_tile_offers_the_normal_picture_at_the_cards_size(self):
        self.run_js("""
          openPlan([tokened()]); await settle();
          const img = tokenStep().querySelector('.card-tile-img');
          assert.equal(img.getAttribute('srcset'), '/img/tfdn/1/small 146w, /img/tfdn/1/normal 488w');
          assert.equal(img.getAttribute('sizes'), PACK_TILE_SIZES);
        """)

    def test_a_token_ticks_from_the_big_view_as_a_card_does(self):
        self.run_js("""
          const v = openPlan([tokened([zombie, noCard, spirit])]); await settle();
          tokenStep().querySelector('summary').click();
          const opens = tokenStep().querySelectorAll('.card-tile-open');
          opens[0].click(); viewerDom.dialog.open = true; viewerDom.dialog.setAttribute('open', '');
          const panel = v.viewerPanel, tick = v.ticks.find(t => t.optional);
          // Only the tokens: their own group, not the cards.
          assert.equal(viewerState.items.length, 3);
          assert.equal(panel.task.textContent, 'Elves: Grab Zombie / Zombie Knight ×3 (Zombie side only, can be sleeved) for Zombie');
          assert.equal(panel.tick.textContent, 'Tick off'); assert(panel.slot.hidden);
          panel.tick.click(); await settle();
          assert(tick.done); assert.equal(tokenTicks()[0].getAttribute('aria-pressed'), 'true');
          assert.equal(panel.tick.textContent, 'Ticked');
          // Still optional: the big view's tick counts for nothing either.
          assert(v.bar.progress.other.hidden); assert.equal(tick.tile, null);
          // No card, so no tick, but its words are in sight.
          goViewer(1);
          assert(panel.tick.hidden); assert(panel.note.hidden); assert(!viewerDom.marks.hidden);
          assert(panel.task.textContent.startsWith('Elves: No Ape token card is available to pack.'));
          goViewer(2); assert(!panel.tick.hidden); assert.equal(panel.tick.textContent, 'Tick off');
        """)

    def test_a_token_with_no_picture_doesnt_talk_about_rules_text(self):
        self.run_js("""
          openPlan([tokened([coming, monarch])]); await settle();
          const items = viewerGroup(tokenStep().querySelector('.card-tile-open')).items;
          assert.equal(items[0].card.oracle_text, undefined);
          assert.equal(items[1].card.type_line, 'Reminder');
          tokenStep().querySelector('summary').click();
          tokenStep().querySelector('.card-tile-open').click();
          const words = viewerDom.dialog.textContent;
          assert(words.includes('No picture of this token.'), words);
          assert(!words.includes('read the card text')); assert(!words.includes("Card text isn't available"));
        """)

    def test_a_full_reservation_is_distinct_from_a_card_the_collection_does_not_have(self):
        self.run_js("""
          const packed = {...zombie, available:0, state:'none', cards:[], in_use:[
            {row:0, front:'Zombie', back:'Zombie Knight', side:'front', quantity:3, decks:['Packed Elves']}]};
          const inbound = {...packed, state:'incoming', on_the_way:2};
          const [held, missing, ordered] = assemblyTokenItems({needs:[packed, noCard, inbound]});
          assert.equal(held.short, 'Packed elsewhere');
          assert(held.caption.includes('Already packed in Packed Elves'));
          assert(ordered.caption.includes('Already packed in Packed Elves'));
          assert(ordered.caption.includes('2 on the way'));
          assert(!ordered.caption.includes('No Zombie token yet'));
          assert.equal(missing.short, 'No card available');
          assert([held, missing, ordered].every(row => !row.tick));
        """)

    def test_example_art_matches_the_face_used_and_checks_are_qualified_per_copy(self):
        self.run_js("""
          const unconfirmed = {...zombie.cards[0], side:'back', verdict:'check', img:null, back_img:null};
          const exact = {row:1, front:'Zombie Knight', back:'', side:'front', verdict:'exact', quantity:1};
          const [token] = assemblyTokenItems({needs:[{...zombie, name:'Zombie Knight', state:'ready',
            image:'/img/tfdn/2/small', cards:[unconfirmed, exact]}]});
          assert.equal(token.picture.token.front, 'Zombie');
          assert.equal(token.picture.token.back, 'Zombie Knight');
          assert.equal(token.picture.token.img, null);
          assert.equal(token.picture.token.back_img, '/img/tfdn/2/small');
          assert(token.picture.example);
          assert(token.caption.includes('details not recorded) or Zombie Knight ×1'));
          assert(token.tick);
        """)

    def test_shared_tokens_identify_both_same_titled_decks_and_the_faces_they_use(self):
        self.run_js("""
          const first = 'casual/elves', second = 'casual/other-elves';
          const part = assemblySharedTokens({decks:[{id:first, version:'owned'}, {id:second, version:'target'}],
            tokens:[{set:'tfdn', front_collector_number:'1', back_collector_number:'2', finish:'foil'}],
            token_plan:[{row:0, front:'Zombie', back:'Zombie Knight', quantity:8, available:2, wanted_by:[
              {deck:first, title:'Elves', side:'front'}, {deck:second, title:'Elves', side:'back'}]}]});
          const links = part.querySelectorAll('a');
          same(links.map(link => link.getAttribute('href')), [deckHref(first,'owned'), deckHref(second)]);
          assert(part.textContent.includes('Zombie / Zombie Knight'));
          assert(part.textContent.includes('TFDN 1 / 2 · foil'));
          assert(part.textContent.includes('2 copies available to these decks'));
          assert(part.textContent.includes('front: Zombie'));
          assert(part.textContent.includes('back: Zombie Knight'));
          assert.notEqual(links[0].textContent, links[1].textContent);
        """)

    def test_token_collection_details_link_to_inventory_without_repeating_the_gallery(self):
        self.run_js("""
          const rows = [{quantity:2, front:'Zombie', back:'', notes:'', key:'2', img:'/img/tfdn/1/small', back_img:null, example_art:false}];
          openPlan([tokened([zombie], {copies:['Gandalf'], unlisted:['Elrond']})], {tokens:rows, token_problems:['line 4: bad'],
            token_note:'Worked out from links, so it is approximate.'}); await settle();
          const fold = tokenStep().querySelector('.pack-fold');
          assert.equal(fold.querySelector('summary').textContent, 'Check by hand (2 cards)');
          assert(!fold.open);
          const panel = main.querySelector('.pack-optional-extras');
          assert(!panel.open);
          assert.equal(panel.querySelector('summary').textContent, 'Token collection');
          assert(panel.querySelector('p').textContent.includes('approximate'));
          assert.equal(panel.querySelector('a').getAttribute('href'), '#/tokens');
          assert.equal(panel.querySelector('.card-tile-open'), null);
          const problems = main.querySelector('.pack-token-problems');
          assert(!problems.open);
          assert.equal(problems.querySelector('summary').textContent, "Some token rows can't be read (1)");
        """)

    def test_a_token_ticks_identity_is_the_saved_progress_ones(self):
        self.run_js("""
          const unkeyed = {key:'k-elf', name:'Elf', kind:'token', state:'ready',
            cards:[{row:0, front:'Elf', back:'', side:'front', quantity:1}]};
          const differs = {key:'k-rat', name:'Rat', kind:'token', state:'differs', cards:[],
            stand_ins:[{row:0, front:'Elf', back:'', side:'front', quantity:1, why:['not a Rat']}]};
          const row = {front:'Elf', back:'', set:'tfdn', front_collector_number:'1', back_collector_number:'', finish:'nonfoil',
            quantity:1, front_details:'1/1', back_details:'', notes:''};
          const v = openPlan([tokened([zombie, unkeyed, differs])], {tokens:[row]}); await settle();
          const place = 'casual/a:target', facts = ['front','Elf','','tfdn','1','','nonfoil',1,'1/1',''];
          const ids = v.ticks.filter(t => t.optional).map(t => t.id);
          same(ids, [JSON.stringify([place,'token|k-zombie',1,JSON.stringify('a'.repeat(64))]),
                     JSON.stringify([place,'token|k-elf',1,JSON.stringify([facts])]),
                     JSON.stringify([place,'token|k-rat',1,JSON.stringify(facts)])]);
          // Reopening the same saved checklist restores this physical token.
          tokenTicks()[0].click(); await settle();
          clear(main); openPlan([tokened([zombie, unkeyed, differs])], {tokens:[row]},true); await settle();
          assert.equal(tokenTicks()[0].getAttribute('aria-pressed'), 'true');
          assert(tokenTicks()[0].closest('.card-tile').classList.contains('is-ticked'));
        """)

    def test_a_token_tick_looks_like_a_tile_but_is_no_card_task(self):
        self.run_js("""
          const v = openPlan([tokened()]); await settle();
          const token = v.ticks.find(t => t.optional);
          assert.equal(token.tile, null);
          assert.equal(v.ticks.filter(t => t.tile).length, 1);
          const before = v.bar.progress.copies.textContent;
          assert(v.bar.progress.other.hidden);
          tokenTicks()[0].click(); await settle();
          assert.equal(tokenTicks()[0].getAttribute('aria-pressed'), 'true');
          assert.equal(v.bar.progress.copies.textContent, before);
          assert(v.bar.progress.other.hidden);
          assert.equal(v.bar.progress.state.textContent, '');
          // Tick all card checks leaves it alone, and Clear takes it off with the rest.
          tokenTicks()[0].click(); await settle();
          main.querySelector('.pack-bulk-tick').click(); await settle();
          assert.equal(tokenTicks()[0].getAttribute('aria-pressed'), 'false');
          tokenTicks()[0].click(); await settle();
          packClearTicks(v); await settle();
          assert.equal(tokenTicks()[0].getAttribute('aria-pressed'), 'false');
        """)

    def test_all_packed_and_finishing_never_wait_for_tokens(self):
        self.run_js("""
          const posts = [];
          const data = plan([tokened([zombie, noCard, spirit])]);
          mockApi(async (path, body) => { posts.push([path, body]);
            return {saved:true, built:data.completion.decks, plan:completed(data), warnings:[], tables:{}}; });
          drawAssembly(data, routeToken); await settle();
          const v = packingProgressView;
          assert(!/token/i.test(v.finish.message.textContent));
          checkCards(); await settle();
          assert(v.ticks.some(t => t.optional && !t.done));
          assert.equal(v.bar.progress.state.textContent, 'All packed.');
          assert(packCanFinish(v)); assert(!builtBlocked());
          assert(!/token/i.test(v.finish.message.textContent), v.finish.message.textContent);
          assert(!/token/i.test(main.querySelector('.pack-completion').textContent));
          builtButton().click(); await settle();
          same(posts, [['/api/assembly/built', {decks:[{id:'casual/a',version:'target'}], fingerprint:'first-plan', confirmed:true}]]);
        """)

    def test_a_plan_with_only_token_ticks_has_nothing_required(self):
        self.run_js("""
          const deck = tokened(); deck.steps = [];
          const v = openPlan([deck]); await settle();
          assert(packCanFinish(v));
          assert.equal(v.bar.progress.state.textContent, '');
          assert(v.bar.progress.other.hidden);
        """)

    def test_a_token_tick_saving_or_failing_never_holds_the_finish_back(self):
        self.run_js("""
          const v = openPlan([tokened()]); await settle();
          checkCards(); await settle();
          assert(packCanFinish(v));
          // Saving: a token tick on its way to the server.
          let release;
          apiWrite = () => new Promise((resolve, reject) => { release = reject; });
          tokenTicks()[0].click();
          assert(v.progress.pending.size); assert(packCanFinish(v));
          assert(!/saving/i.test(v.finish.message.textContent));
          // Failing: its Retry stays beside the ticks, and the finish goes on.
          release(new Error('No network')); await settle();
          assert(v.progress.error); assert(packCanFinish(v));
          assert(!/save your checklist/i.test(v.finish.message.textContent));
          assert(v.progressNote.textContent.includes('No network'));
          // A card tick that couldn't be saved still holds it.
          apiWrite = async () => { throw new Error('No network'); };
          main.querySelector('.pack-tick').click(); await settle();
          main.querySelector('.pack-tick').click(); await settle();
          assert(v.ticks.filter(t => t.tile).every(t => t.done));
          assert(v.progress.error); assert(!packCanFinish(v));
          assert(/save your checklist/i.test(v.finish.message.textContent));
        """)

    def test_tokens_step_is_outside_the_numbered_sequence(self):
        self.run_js("""
          const deck = tokened(); deck.kit = {need:1, warnings:[], deck_box:{id:'box', label:'Box', state:'linked', quantity:1}};
          openPlan([deck]); await settle();
          const step = tokenStep();
          assert(step.getAttribute('class').includes('is-optional'));
          assert.equal(step.querySelector('.pack-step-n').textContent, '');
          assert.equal(step.querySelector('.pack-step-spoken').textContent, 'Optional step. ');
          const numbers = main.querySelectorAll('.pack-step').filter(s => s !== step).map(s => s.querySelector('.pack-step-n').textContent);
          assert(numbers.length >= 2);
          assert.equal(numbers.join(), numbers.map((_, i) => i + 1).join());
          assert.equal(main.querySelectorAll('.pack-step').at(-1), step);
          assert(!step.open);
          packStepsResize(packingProgressView, true);
          assert(!step.open);
          step.querySelector('summary').click();
          assert(step.open);
          packStepsResize(packingProgressView, false);
          assert(step.open);
        """)

    def test_tokens_that_cant_be_read_are_one_short_line(self):
        self.run_js("""
          const deck = item(); deck.tokens = {error:"Tokens couldn't be worked out; the server log has the details."};
          const v = openPlan([deck], {token_problems:["The token cards couldn't be read."]}); await settle();
          assert.equal(tokenStep().querySelectorAll('p').length, 1);
          assert.equal(tokenTicks().length, 0);
          checkCards(); await settle(); assert(packCanFinish(v));
        """)

    def test_counter_kinds_show_plan_wide_coverage_and_sources_without_ticks_or_counts(self):
        self.run_js("""
          const a = tokened([]), b = {...item('casual/b'), tokens:{needs:[]}};
          const counters = {note:'An estimate of kinds only. Coverage is checked across all chosen decks together.',
            needs:[{key:'poison',name:'Poison counters',group:'player',cover:{state:'generic',words:'A generic counter stands in'},
              decks:[{id:a.id,title:a.title},{id:b.id,title:b.title,sideboard_only:true}]},
              {key:'energy',name:'Energy counters',group:'player',cover:{state:'none',words:'No spare generic counter'},
              decks:[{id:b.id,title:b.title}]}]};
          const v = openPlan([a,b], {counters}); await settle();
          const blocks = main.querySelectorAll('.pack-counters');
          assert.equal(blocks.length, 1);
          const [block] = blocks;
          assert(!block.closest('.pack-optional-extras').open);
          assert.equal(block.querySelector('h3').textContent, 'Counters and dice');
          assert.equal(block.querySelectorAll('li').length, 2);
          assert(block.textContent.includes('Used by Elves, Burn (sideboard only)'));
          assert(block.textContent.includes('Any-kind stands in'));
          assert(block.textContent.includes('Not covered'));
          assert(!block.querySelector('button') && !block.querySelector('input'));
          assert.equal(tokenTicks().length, 0);
          assert.equal(v.ticks.length, 2);
          checkCards(); await settle(); assert(packCanFinish(v));
          assert.equal(v.bar.progress.state.textContent, 'All packed.');
        """)

    def test_unavailable_counter_coverage_is_unknown_and_still_optional(self):
        self.run_js("""
          const counters = {error:"Counters and dice couldn't be checked; the rest of the plan still works.",
            needs:[{key:'poison',name:'Poison counters',decks:[{id:'casual/a',title:'Elves'}]}]};
          const v = openPlan([tokened([])], {counters}); await settle();
          const block = main.querySelector('.pack-counters');
          assert(block.textContent.includes(counters.error));
          assert.equal(block.querySelector('.dice-cover'), null);
          assert(!block.textContent.includes('No dice'));
          assert.equal(tokenTicks().length, 0);
          checkCards(); await settle(); assert(packCanFinish(v));
          clear(main); openPlan([tokened([])], {counters:{needs:[],owned:{ready:true}}}); await settle();
          assert.equal(main.querySelector('.pack-counters'), null);
        """)


class AssemblyTokensSourceTests(unittest.TestCase):
    def test_token_tiles_are_as_big_as_the_cards_and_a_blank_one_says_its_words_once(self):
        grid = (WEB / 'assembly.css').read_text(encoding='utf-8')
        self.assertIn('.card-tiles.pack-tiles, .card-tiles.pack-token-tiles { grid-template-columns: repeat(auto-fill, minmax(min(100%, 220px)', grid)
        css = (WEB / 'assembly-tokens.css').read_text(encoding='utf-8')
        self.assertIn('.is-text .card-tile-name { display: none; }', css)
        self.assertIn('.is-text .tile-tick:not([aria-pressed="true"])::before { box-shadow: 0 0 0 2px var(--border-strong); }', css)
