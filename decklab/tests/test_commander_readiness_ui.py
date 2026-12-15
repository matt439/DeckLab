"""The pregame summary uses the shown list and never certifies a bracket.

Real page scripts over the event/DOM double; fixture cards only, no writes.
"""
import json
import subprocess
import unittest

from decklab.tests.test_deck_page_ui import PAGE
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = PAGE + """
  const announced = {date:'2026-02-09', url:'https://magic.wizards.com/en/news/announcements/commander-brackets-beta-update-february-9-2026'};
  const officialData = {official_announcement:announced, official_checked:'2026-10-14', official_unknown:false,
    rules_date:'2026-02-09', cards_older_than_announcement:false, rules_older_than_announcement:false};
  const readinessPage = (changes = {}) => {
    const data = makePage();
    data.summary = {...data.summary, id:'commander/test', kind:'commander', target_bracket:2};
    const minimum = changes.minimum ?? 1;
    data.stats = {commander:{ok:true, bracket:{minimum, label:minimum === 1 ? 'Bracket 1 or 2 (theme and intent decide)' : 'Bracket ' + minimum + ' or higher',
      game_changers:[], mass_land_denial:[], extra_turns:[], unknown_cards:[],
      combos:{checked:true, list_date:'2026-10-14T03:14:00+00:00', version:'7.3.0', matches:[]},
      data:{cards_date:'2026-10-14', tags_date:'2026-10-13', combos_date:'2026-10-14', stale:false, dates_stale:false,
        max_age_days:7, ...officialData},
      ...changes}}};
    return data;
  };
  const showReadiness = (data) => {
    clear(main);
    location.hash = versionHref(data, data.version, {tab: 'analysis'});
    state.cards = new Map(Object.values(data.sections).flat().filter(line => line.card)
      .map(line => [line.name, line.card]));
    const section = commanderReadiness(data);
    if (section) main.append(section);
    return section;
  };
  const summaryText = (node) => node.querySelector('.commander-brackets').textContent;
  const combo = (names, changes = {}) => ({names, results:['Infinite damage','Infinite lifegain','Infinite storm count'],
    class:'infinite', standalone:true, raises_floor:true, floor:4, url:'https://commanderspellbook.com/combo/1-2/', ...changes});
  const listed = (minimum, matches, changes = {}) => readinessPage({minimum, cards_minimum:1,
    combos:{checked:true, list_date:'2026-10-14T03:14:00+00:00', version:'7.3.0', matches}, ...changes});
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class CommanderReadinessUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_summary_distinguishes_the_declared_aim_and_detected_minimum(self):
        self.run_js("""
          const node = showReadiness(readinessPage());
          const brackets = node.querySelector('.commander-brackets');
          same(brackets.querySelectorAll('dt').map(n => n.textContent), ['Declared bracket aim', 'Detected minimum']);
          same(brackets.querySelectorAll('dd').map(n => n.textContent), ['Bracket 2', 'Bracket 1 or 2 (theme and intent decide)']);
          assert.equal(node.querySelector('.box-warn'), null);
          assert(node.textContent.includes("Combos of four or more cards, combos needing a card that isn't named, intent to take multiple extra turns (e.g. recursion or copy loops)"));
          assert(node.textContent.includes("Named two- and three-card combos from Commander Spellbook's list are checked, and the list can miss some."));
          assert(node.textContent.includes("Two-card combos: none found in Commander Spellbook's two-card combos (list of 2026-10-14)."));
          assert(node.textContent.includes("Commander Spellbook's two-card combos: 2026-10-14."));
          assert(node.textContent.includes("these card checks alone don't establish a bracket"));
          assert(node.textContent.includes('Bracket 2 (Battlecruiser)'));
          assert(node.textContent.includes('around eight turns'));
          assert(node.textContent.includes('At most one extra-turn card can fit'));
          assert.equal(node.querySelector('details').querySelector('summary').textContent, 'What opponents will face');
          assert(!node.querySelector('details').open);
          assert(node.textContent.includes('Scryfall card data (Game Changers and ban list): 2026-10-14'));
          assert(node.textContent.includes('Community effect tags: 2026-10-13'));
          assert(!node.textContent.includes('may be out of date'));
        """)

    def test_named_raising_cards_and_effects_count_then_open_the_existing_viewer(self):
        self.run_js("""
          const node = showReadiness(readinessPage({minimum:4, game_changers:[{name:'Elf',qty:1}],
            mass_land_denial:[{name:'Bolt',qty:1}], extra_turns:[{name:'Elf',qty:1}]}));
          assert(summaryText(node).includes('Detected minimumBracket 4 or higher'));
          assert(!summaryText(node).includes('Elf'));
          assert(!node.querySelector('details').open);
          assert.equal(node.querySelector('.commander-effect-counts').textContent, '1 Game Changer · 1 mass land denial card · 1 extra-turn card');
          let opened;
          openCardViewer = (items, start) => { opened = [items.map(i => i.card.name), start]; };
          const link = node.querySelector('details').querySelector('button');
          assert.equal(link.getAttribute('data-viewer'),'commander-readiness');
          link.click();
          same(opened, [['Elf','Bolt'],0]);
        """)

    def test_single_extra_turn_is_disclosed_without_raising_bracket_two(self):
        self.run_js("""
          const node = showReadiness(readinessPage({minimum:2,extra_turns:[{name:'Elf',qty:1}]}));
          assert(summaryText(node).includes('Detected minimumBracket 2 or higher'));
          assert(node.querySelector('details').textContent.includes('Extra turns: Elf'));
          assert(node.textContent.includes('no intent to take multiple extra turns'));
        """)

    def test_missing_tags_and_unknown_names_never_get_an_all_clear_sentence(self):
        self.run_js("""
          const noTags = showReadiness(readinessPage({mass_land_denial:null,extra_turns:null}));
          assert.equal(noTags.children[1].querySelector('h3').textContent, 'Bracket checks are incomplete');
          assert(noTags.textContent.includes('Mass land denial: not checked'));
          assert(noTags.textContent.includes('Extra turns: not checked'));
          const data = readinessPage({unknown_cards:['Mystery Card']});
          data.stats.commander.ok = false;
          data.stats.commander.problems = ['99 cards with the commander; a Commander deck has exactly 100.'];
          const unknown = showReadiness(data);
          const issue = unknown.children[1];
          assert(issue.textContent.startsWith('Deck rules need attention before play99 cards'));
          assert(issue.textContent.includes('bracket checks are also incomplete'));
          assert(unknown.querySelector('details').textContent.includes('Cards without data: Mystery Card'));
          assert.equal(issue.querySelector('a').getAttribute('href'), '#/deck?id=commander%2Ftest&v=target&tab=analysis');
          const partial = readinessPage({unknown_cards:['Mystery Card']});
          assert(showReadiness(partial).children[1].textContent.startsWith('Deck rules are only partly checked'));
          const missing = readinessPage(); missing.stats = null;
          clear(main); location.hash = versionHref(missing, 'target', {tab: 'analysis'});
          drawDeck(missing, deckViewOf(parseHash().params));
          const unavailable = panel('analysis').querySelector('.commander-readiness');
          assert(unavailable.children[1].textContent.startsWith('Commander checks are unavailable'));
          assert(summaryText(unavailable).includes('Declared bracket aimBracket 2Detected minimumUnknown'));
          const check = unavailable.querySelector('a');
          assert.equal(check.textContent, 'Review rules');
          assert.equal(check.getAttribute('href'), '#/deck?id=commander%2Ftest&v=target&tab=analysis');
          check.click();
          assert.equal(tab('analysis').getAttribute('aria-selected'), 'true');
          assert.equal(document.activeElement, panel('analysis').querySelector('#sec-stats'));
        """)

    def test_a_raising_combo_qualifies_the_floor_and_is_named_once_in_the_evidence(self):
        self.run_js("""
          const node = showReadiness(listed(4, [combo(['Elf','Bolt'])]));
          // Holding both pieces is never called a requirement: intent isn't checked.
          assert(summaryText(node).includes('Detected minimumBracket 4 or higherAssumes the two-card combo is intended.'));
          assert(!summaryText(node).includes('Elf'));
          const effects = node.querySelector('details');
          assert(!effects.open);
          assert.equal(effects.querySelector('.commander-effect-counts').textContent, '1 two-card combo');
          assert(effects.textContent.includes('Two-card combos: the list holds both pieces of this combo ' +
            "(Commander Spellbook's two-card combos, list of 2026-10-14)."));
          const item = effects.querySelector('.commander-combos').children[0];
          assert.equal(item.textContent, 'Elf + Bolt: Infinite damage, Infinite lifegain, …. None in Brackets 1-3. Commander Spellbook');
          const link = item.querySelector('a');
          same([link.getAttribute('href'), link.getAttribute('target'), link.getAttribute('rel')],
            ['https://commanderspellbook.com/combo/1-2/','_blank','noopener']);
          assert(!node.textContent.includes('breach'));
          const two = showReadiness(listed(5, [combo(['Elf','Bolt']), combo(['Bolt','Wurm'], {floor:5, class:'mass_land_denial'})]));
          assert(summaryText(two).includes('Bracket 5 or higherAssumes the two-card combos are intended.'));
          assert(two.querySelector('details').textContent.includes('Bolt + Wurm'));
          assert(two.textContent.includes('Counts as mass land denial.'));
          // A Game Changer requires Bracket 3; the combo alone takes it further.
          const mixed = showReadiness(listed(5, [combo(['Bolt','Wurm'], {floor:5, class:'mass_land_denial', standalone:false})],
            {cards_minimum:3, game_changers:[{name:'Elf',qty:1}]}));
          assert(summaryText(mixed).includes('Bracket 5 or higherAssumes the two-card combo is intended. Cards alone give a minimum of Bracket 3.'));
          assert(!mixed.textContent.includes('Needs a payoff.'));
          // A combo at the cards' own floor adds nothing to the lead, but is still named.
          const same4 = showReadiness(listed(4, [combo(['Elf','Bolt'])], {cards_minimum:4, game_changers:[{name:'Elf',qty:1}]}));
          assert(summaryText(same4).includes('Detected minimumBracket 4 or higher'));
          assert(!summaryText(same4).includes('Assumes'));
          assert(same4.querySelector('details').textContent.includes('Elf + Bolt'));
        """)

    def test_permanent_fast_mana_game_changers_are_disclosed_under_what_opponents_will_face(self):
        self.run_js("""
          const plain = showReadiness(readinessPage({minimum:3, game_changers:[{name:'Elf',qty:1}]}));
          assert(!plain.querySelector('details').textContent.includes('Permanent fast mana'));
          const fast = showReadiness(readinessPage({minimum:4, game_changers:[{name:'Elf',qty:1},{name:'Bolt',qty:1}],
            fast_mana_game_changers:[{name:'Bolt',qty:1}]}));
          const effects = fast.querySelector('details');
          assert(effects.textContent.includes('Game Changers: Elf'));
          assert(effects.textContent.includes('Permanent fast mana (Game Changers): Bolt'));
        """)

    def test_combos_that_raise_nothing_are_listed_in_softer_words(self):
        self.run_js("""
          const node = showReadiness(listed(1, [combo(['Elf','Bolt'], {standalone:false, raises_floor:false, floor:1}),
            combo(['Wurm','Elf'], {class:'lock', results:['Lock'], raises_floor:false, floor:1, standalone:false})]));
          assert(summaryText(node).includes('Detected minimumBracket 1 or 2'));
          assert(!summaryText(node).includes('Assumes'));
          const items = node.querySelector('.commander-combos').children.map((li) => li.textContent);
          // A lock needs nothing more, though Spellbook calls its "Lock" a helper result.
          same(items, ['Elf + Bolt: Infinite damage, Infinite lifegain, …. Needs a payoff. Commander Spellbook',
            'Wurm + Elf: Lock. Commander Spellbook']);
          assert(node.textContent.includes('the list holds both pieces of these 2 combos'));
          assert(!node.querySelector('details').open);
          assert.equal(node.querySelector('.commander-effect-counts').textContent, '2 two-card combos');
        """)

    def test_an_unreadable_combo_list_is_not_checked_and_incomplete(self):
        self.run_js("""
          for (const combos of [{checked:false, reason:'no list'}, undefined]) {
            const node = showReadiness(readinessPage({combos}));
            assert(node.children[1].textContent.startsWith('Bracket checks are incomplete'));
            assert.equal(node.children[1].querySelector('a').textContent, 'Review bracket findings');
            assert(!node.querySelector('details').open);
            assert(node.textContent.includes('Two-card combos: not checked (combo list unavailable).'));
            assert(!node.textContent.includes('none found in Commander Spellbook'));
          }
          const note = commanderDataNote({data:{cards_date:'2026-10-14',tags_date:'2026-10-13',combos_date:null,stale:true}});
          assert(note.textContent.includes("Commander Spellbook's two-card combos: date unknown."));
          assert(note.textContent.includes('may be out of date'));
        """)

    def test_detected_minimum_qualifies_incomplete_or_outdated_evidence(self):
        self.run_js("""
          const incomplete = readinessPage({combos:{checked:false}});
          assert(summaryText(showReadiness(incomplete)).includes('Detected minimumPartly checked'));
          const proved = readinessPage({minimum:3, game_changers:[{name:'Elf',qty:1}], extra_turns:null});
          const known = summaryText(showReadiness(proved));
          assert(known.includes('Detected minimumAt least Bracket 3'));
          assert(known.includes('Above the declared aim'));
          const stale = readinessPage();
          stale.stats.commander.bracket.data.cards_older_than_announcement = true;
          assert(summaryText(showReadiness(stale)).includes('Commander data may be out of date'));
          const fresh = showReadiness(readinessPage());
          assert(!summaryText(fresh).includes('Commander data may be out of date'));
        """)

    def test_flagged_commander_verdict_opens_and_focuses_the_rules_disclosure(self):
        self.run_js("""
          for (const [ok, checked] of [[false, true], [true, false], [true, true]]) {
            const data = readinessPage();
            data.stats.curve = {creatures: 0, noncreatures: 0, buckets: []};
            data.stats.lands = {effective: 34, recommended: 34, band: 1, verdict: 'ok'};
            Object.assign(data.stats.commander, {ok, checked, size:{cards:99,expected:100,ok}, commanders:['Elf'],
              eligibility:{ok:true,problems:[]}, singleton:{ok:true,duplicates:[],allowed:[]},
              identity:{checked:true,ok:true,outside:[]}, colour_identity:'G',
              legality:{ok:true,banned:[],banned_as_companion:[],not_legal:[]}, problems:[]});
            const section = statsSection(data);
            main.append(section);
            const rules = section.querySelector('.commander-rules');
            const shortcut = buttonText(section.querySelector('.verdict-strip'), 'Review rules');
            assert(!rules.open);
            if (ok && checked) { assert(!shortcut); continue; }
            assert(shortcut);
            shortcut.click();
            assert(rules.open);
            assert.equal(document.activeElement, rules.querySelector('summary'));
            assert(rules.scrolled > 0);
          }
        """)

    def test_rules_show_the_supported_size_exception_and_construction_notes(self):
        self.run_js("""
          const data = readinessPage();
          const note = 'The deck may include the named off-colour cards.';
          Object.assign(data.stats.commander, {checked:true, notes:[note],
            size:{cards:101,expected:100,maximum:null,ok:true,note:'At least 100 cards.'},
            commanders:['Elf'], eligibility:{ok:true,problems:[]}, singleton:{ok:true,duplicates:[],allowed:[]},
            identity:{checked:true,ok:true,outside:[],chosen:'R'}, colour_identity:'RG',
            legality:{ok:true,banned:[],banned_as_companion:[],not_legal:[]}, problems:[]});
          const rules = commanderPanel(data.stats, data.summary);
          assert(rules.textContent.includes('101 cards'));
          assert(rules.textContent.includes('At least 100 cards.'));
          assert(!rules.textContent.includes('101 of 100 cards'));
          assert(!rules.textContent.includes('every card must be too'));
          assert(rules.querySelector('[aria-label="red, green"]'));
          assert(rules.textContent.includes(note));
          assert(!statsVerdict(data.stats, data.summary).textContent.includes('100 cards, one of each, in colour'));
          assert(commanderPrintPart(data).some(node => node.textContent.includes(note)));
        """)

    def test_the_stats_panel_lists_combos_too(self):
        self.run_js("""
          const panelFor = (data, checks = {}) => {
            Object.assign(data.stats.commander, {size:{cards:100,expected:100,ok:true}, commanders:['Elf'],
              eligibility:{ok:true,problems:[]}, singleton:{ok:true,duplicates:[],allowed:[]},
              identity:{checked:true,ok:true,outside:[]}, colour_identity:'G',
              legality:{ok:true,banned:[],banned_as_companion:[],not_legal:[]}, problems:[], ...checks});
            return commanderPanel(data.stats, data.summary);
          };
          const found = panelFor(listed(4, [combo(['Elf','Bolt'])]));
          assert(found.textContent.includes('Two-card combos: 1'));
          const passed = found.querySelector('.passed-checks');
          assert(!passed.open);
          assert.equal(passed.querySelector('summary').textContent, '8 checks passed');
          assert(!passed.textContent.includes('Two-card combos: 1'));
          assert(passed.textContent.includes('One copy of each card'));
          assert(found.textContent.includes('The list holds both pieces of this combo'));
          assert(found.querySelector('.commander-combos').querySelector('a'));
          const none = panelFor(readinessPage());
          assert(none.textContent.includes("Two-card combos: 0None found in Commander Spellbook's two-card combos (list of 2026-10-14)."));
          const unread = panelFor(readinessPage({combos:{checked:false, reason:'no list'}}));
          assert(unread.textContent.includes('Two-card combos: not checked'));
          assert(unread.textContent.includes('Not checked (combo list unavailable).'));
          assert(!unread.querySelector('.passed-checks').textContent.includes('Two-card combos'));
          const noTags = panelFor(readinessPage({game_changers:null}));
          assert(noTags.querySelector('.checks').textContent.includes('Game Changers: not checked'));
          assert(!noTags.textContent.includes('Game Changers: 0'));
          const unknown = readinessPage({unknown_cards:['Unreadable card']});
          const partial = panelFor(unknown, {identity:{checked:false,ok:true,outside:[]}});
          assert(statsVerdict(unknown.stats,unknown.summary).textContent.includes('Not fully checked'));
          assert(partial.textContent.includes('only be checked in part'));
          assert(partial.textContent.includes('Cards without data: Unreadable card'));
          assert(!partial.querySelector('.passed-checks').textContent.includes('Ban list'));
          assert(!partial.textContent.includes('The commander is colourless'));
          const broken = panelFor(unknown, {ok:false, size:{cards:99,expected:100,ok:false}});
          assert(broken.querySelector('.checks').textContent.includes('99 of 100 cards'));
          assert(broken.textContent.includes('Breaks a deck rule'));
          assert(statsVerdict(unknown.stats,unknown.summary).textContent.includes('Broken'));
          const unchecked = readinessPage();
          const uncheckedText = 'The chosen companion’s deck-building condition could not be checked.';
          const unverified = panelFor(unchecked, {checked:false, unchecked:[uncheckedText]});
          assert(unverified.textContent.includes('could only be checked in part'));
          assert(unverified.textContent.includes(uncheckedText));
          assert(statsVerdict(unchecked.stats,unchecked.summary).textContent.includes('Not fully checked'));
          assert(showReadiness(unchecked).textContent.includes('Deck rules are only partly checked'));
          assert(!commanderPrintPart(unchecked).some(node => node.textContent.includes('before this list can be played')));
          assert(commanderPrintPart(unchecked).some(node => node.textContent.includes(uncheckedText)));
          const withViolation = panelFor(unchecked, {ok:false});
          assert(withViolation.textContent.includes('Breaks a deck rule'));
          assert(withViolation.textContent.includes(uncheckedText));
        """)

    def test_wizards_latest_announcement_is_shown_and_never_called_current_unless_checked(self):
        self.run_js(r"""
          const data = (changes) => ({cards_date:'2026-10-14', tags_date:'2026-10-13', combos_date:'2026-10-14',
            dates_stale:false, max_age_days:7, ...officialData, stale:true, ...changes});
          const text = (changes) => commanderDataNote({data:data(changes)}).textContent;
          const fine = commanderDataNote({data:{...data({}), stale:false}});
          assert(fine.textContent.includes("Wizards' latest Commander announcement: 2026-02-09 (last checked 2026-10-14)."));
          assert.equal(fine.querySelector('a').getAttribute('href'), announced.url);
          for (const words of ['may be out of date', 'update the card data', 'older than', 'unknown']) assert(!fine.textContent.includes(words), words);

          const later = {date:'2026-10-15', url:'https://magic.wizards.com/en/news/announcements/x'};
          const both = commanderDataNote({data:data({official_announcement:later, cards_older_than_announcement:true,
            rules_older_than_announcement:true})});
          assert(both.textContent.includes('Wizards announced a Commander change on 2026-10-15, after this card data (2026-10-14); update the card data.'));
          assert(both.textContent.includes("Deck Lab's bracket rules are older than Wizards' 2026-10-15 announcement, so they may be out of date."));
          assert(!both.textContent.includes('more than 7 days old'), 'fresh dates are not called old');
          assert.equal(JSON.stringify([...both.querySelectorAll('a')].map((a) => a.getAttribute('href'))), JSON.stringify([later.url, later.url, later.url]));
          const rules = text({official_announcement:later, rules_older_than_announcement:true});
          assert(rules.includes('bracket rules are older') && !rules.includes('update the card data'));

          assert(text({official_unknown:true, official_checked:'2026-10-01'}).includes(
            "The date of Wizards' latest Commander announcement is unknown (last checked 2026-10-01), so these checks can't say they're current."));
          assert(!text({official_unknown:true, official_checked:'2026-10-01'}).includes('latest Commander announcement: '));
          const never = {official_unknown:true, official_checked:null, official_announcement:null};
          assert(text(never).includes('is unknown (never checked)'));
          // An older server without the check: unknown, never current.
          const old = commanderDataNote({data:{cards_date:'2026-10-14', tags_date:'2026-10-13', stale:false, max_age_days:7}});
          assert(old.textContent.includes('is unknown (never checked)'));
          assert(!old.textContent.includes('may be out of date'));
          assert(commanderDataNote({}).textContent.includes('is unknown (never checked)'));
        """)

    def test_the_stats_panel_shows_the_announcement_warning_too(self):
        self.run_js("""
          const data = readinessPage({data:{cards_date:'2026-10-14', tags_date:'2026-10-13', combos_date:'2026-10-14',
            stale:true, dates_stale:false, max_age_days:7, ...officialData, rules_older_than_announcement:true,
            official_announcement:{date:'2026-10-15', url:'https://magic.wizards.com/en/news/announcements/x'}}});
          Object.assign(data.stats.commander, {size:{cards:100,expected:100,ok:true}, commanders:['Elf'],
            eligibility:{ok:true,problems:[]}, singleton:{ok:true,duplicates:[],allowed:[]},
            identity:{checked:true,ok:true,outside:[]}, colour_identity:'G',
            legality:{ok:true,banned:[],banned_as_companion:[],not_legal:[]}, problems:[]});
          const note = commanderPanel(data.stats, data.summary).querySelector('.commander-data');
          assert(note.textContent.includes("older than Wizards' 2026-10-15 announcement"));
          assert(showReadiness(data).querySelector('.commander-data').textContent.includes("older than Wizards' 2026-10-15 announcement"));
        """)

    def test_no_target_and_cedh_aim_are_not_invented_classifications(self):
        self.run_js("""
          const data = readinessPage(); delete data.summary.target_bracket;
          assert(summaryText(showReadiness(data)).startsWith('Declared bracket aimNo target set'));
          Object.assign(data.stats.commander.bracket, {minimum:3,label:'Bracket 3 or higher'});
          assert(summaryText(showReadiness(data)).includes('Detected minimumBracket 3 or higher'));
          data.summary.target_bracket = 5;
          const text = summaryText(showReadiness(data));
          assert(text.startsWith('Declared bracket aimBracket 5'));
          assert(text.endsWith('Detected minimumBracket 3 or higher'));
        """)

    def test_data_freshness_and_unknown_dates_are_visible_in_both_panels(self):
        self.run_js("""
          const br = {data:{cards_date:'2026-01-01',tags_date:null,stale:true,max_age_days:7}};
          const note = commanderDataNote(br);
          assert(note.textContent.includes('2026-01-01'));
          assert(note.textContent.includes('Community effect tags: date unknown'));
          assert(note.textContent.includes('more than 7 days old'));
          assert(commanderDataNote({}).textContent.includes('may be out of date'));
          const data = readinessPage(br), k = data.stats.commander;
          Object.assign(k, {size:{cards:100,expected:100,ok:true}, commanders:['Elf'],
            eligibility:{ok:true,problems:[]}, singleton:{ok:true,duplicates:[],allowed:[]},
            identity:{checked:true,ok:true,outside:[]}, colour_identity:'G',
            legality:{ok:true,banned:[],banned_as_companion:[],not_legal:[]}, problems:[]});
          const statsPanel = commanderPanel(data.stats,data.summary);
          assert(statsPanel.querySelector('.commander-data').textContent.includes('2026-01-01'));
        """)

    def test_tutors_are_named_under_what_opponents_will_face(self):
        self.run_js("""
          const tutors = {checked:true, count:2, tags_date:'2026-10-13',
            cards:[{name:'Elf',qty:1}, {name:'Bolt',qty:1}], land_searches:[{name:'Rampant Growth',qty:1}]};
          const node = showReadiness(readinessPage({tutors}));
          assert(!summaryText(node).includes('Tutors'));
          const effects = node.querySelector('details');
          assert(effects.textContent.includes('Tutors: Elf, Bolt.'), effects.textContent);
          assert(node.querySelector('.commander-about').textContent.includes("searches for lands only aren't counted, and tutors don't change the bracket"));
          assert(!effects.textContent.includes('Rampant Growth'));
          assert(!effects.open);
          assert.equal(effects.querySelector('.commander-effect-counts').textContent, '2 tutors');
          let opened;
          openCardViewer = (items, start) => { opened = items.map(i => i.card.name); };
          node.querySelector('[role=button]').click();
          same(opened, ['Elf', 'Bolt']);
        """)

    def test_no_tutors_unread_tags_and_older_answers(self):
        self.run_js("""
          const none = showReadiness(readinessPage({tutors:{checked:true, count:0, cards:[], land_searches:[]}}));
          assert(!summaryText(none).includes('Tutors'));
          assert(none.textContent.includes('Tutors: none found in the checked cards.'));
          const unread = showReadiness(readinessPage({tutors:{checked:false, reason:'no file'}}));
          assert.equal(unread.querySelector('.box-warn'), null);
          assert(unread.textContent.includes('Tutors: not counted (tutor tag data unavailable).'));
          const older = showReadiness(readinessPage());
          assert(!older.textContent.includes('Tutors'), 'an answer without tutors says nothing about them');
        """)

    def test_the_official_tutor_text_at_the_target_bracket(self):
        self.run_js("""
          const says = "So, after much discussion, the avenue we'd like to take is to remove the tutor restrictions.";
          const rules = {known:true, date:'2025-10-21', read_on:'2026-11-05', reviewed_through:'2026-02-09', says,
            brackets:[1,2,3,5].map((number) => ({number, says:null, limit:null}))
              .concat([{number:4, says:'Game Changers that are likely to be fast mana and tutors', limit:null}])};
          const node = showReadiness(readinessPage({tutor_rules:rules, tutors:{checked:true, count:0, cards:[], land_searches:[]}}));
          const line = node.querySelector('.tutor-rules').textContent;
          assert.equal(line, `Wizards' bracket text sets no limit on tutors at Bracket 2. Its update of 2025-10-21 ` +
            `says: “${says}” (Wording read 2026-11-05.)`);
          assert.equal(node.querySelector('details').querySelector('.tutor-rules'), null);
          assert(node.querySelector('.commander-about').querySelector('.tutor-rules'));
          assert(!summaryText(node).includes('limit'), 'the lead sentence is unchanged');
          assert(!node.querySelector('details').open);
          const four = readinessPage({tutor_rules:rules}); four.summary.target_bracket = 4;
          assert(showReadiness(four).querySelector('.tutor-rules').textContent.includes(
            'at Bracket 4. Its update of 2025-10-21 says: “' + says + '” Bracket 4 players expect ' +
            '“Game Changers that are likely to be fast mana and tutors”.'));
          const none = readinessPage({tutor_rules:rules}); delete none.summary.target_bracket;
          assert(showReadiness(none).querySelector('.tutor-rules').textContent.startsWith(
            "Wizards' bracket text sets no limit on tutors. Its update"));
          const unknown = showReadiness(readinessPage({tutor_rules:{known:false, reason:'the date is unknown'}}));
          assert.equal(unknown.querySelector('.tutor-rules').textContent,
            "What Wizards' bracket text says about tutors isn't known: the date is unknown.");
          assert(!unknown.textContent.includes('sets no limit'));
          assert.equal(showReadiness(readinessPage()).querySelector('.tutor-rules'), null);
        """)

    def test_current_list_not_inventory_controls_the_summary_and_casual_has_none(self):
        self.run_js("""
          const planned = readinessPage({minimum:3,game_changers:[{name:'Bolt',qty:1}]});
          planned.owned = null;  // the list's checks remain visible without inventory permission
          assert(showReadiness(planned).querySelector('details').textContent.includes('Game Changers: Bolt'));
          const now = readinessPage();
          assert(showReadiness(now).querySelector('details').textContent.includes('Game Changers: none found'));
          assert.equal(commanderReadiness(makePage()),null);
          assert.equal(showReadiness(makePage()),null);
        """)
