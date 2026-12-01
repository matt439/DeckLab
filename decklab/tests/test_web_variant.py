"""Checks of the page's tests of changes (decklab/web/variant.js and variant.css, simulation wave 3's
R15, forge-trial/sim-wave3-contract.md section 11.6), in test_web's way: they read the files, and run
a few of the page's functions under Node.js when it's installed.

- The editor's Test row: retained in its labelled Forge panel; shown while the deck or commander
  differs from the saved list, disabled with its visible reason for a size change or sideboard-only change.
- The test page while it plays: progress, the next check, the dashed live range and Stop, and no
  verdict words; it stops asking once its page is left.
- "Save this change" asks before replacing another unsaved draft of that list.
- Every class variant.js and variant.css make starts with "vt-".

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_web_variant
"""
import json
import re
import unittest

from decklab.tests import test_editor_panes_ui as panes
from decklab.tests.test_web import NODE, _function, _run_page, _styles, _text

SCRIPT = _text("variant.js")
CSS = _text("variant.css")
# Classes of the page's own that variant.css styles only in context (it makes none of them).
SHARED = {"edit-bar", "sheet-inner", "progress", "btn", "sub", "actions", "crumbs", "run-blocked",
          "fresh",      # sim-ui.js's freshness badge, beside a test in the deck page's list
          "spinner", "sr-only"}   # core's waiting spinner, and a status line only a screen reader hears


class VariantPageTests(unittest.TestCase):

    def test_every_class_starts_with_vt(self):
        for name in re.findall(r"\.([a-zA-Z][\w-]*)", re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)):
            with self.subTest(name=name):
                self.assertTrue(name.startswith("vt-") or name in SHARED, name)
        names = []
        for plain, template in re.findall(r'class: (?:"([^"]*)"|`((?:[^`$]|\$\{[^}]*\})*)`)', SCRIPT):
            names += plain.split()
            names += re.sub(r"\$\{[^}]*\}", " ", template).split()
            for inner in re.findall(r"\$\{([^}]*)\}", template):
                names += [x for q in re.findall(r'"([^"]*)"', inner) for x in q.split()
                          if re.fullmatch(r"[a-z][\w-]*", x)]
        self.assertIn("vt-chip-add", names)
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(name.startswith(("vt-", "btn")) or name in SHARED, name)

    def test_the_test_row_lives_in_the_retained_forge_panel(self):
        self.assertRegex(CSS, r"\.vt-test-btn \{[^}]*min-height: 44px")
        self.assertIn(".vt-test-row[hidden], .vt-test-why[hidden] { display: none; }", CSS)
        self.assertNotIn(".edit-bar:has(> .vt-test-row", CSS)
        side = _function(_text("editor-screen.js"), "sidePanel")
        self.assertIn('ed.dom.forgeTest = typeof vtTestRow === "function" ? vtTestRow() : null;', side)
        self.assertIn('"aria-labelledby": "h-editor-forge"', side)
        self.assertIn('ed.dom.stats, ed.dom.forge', side)
        # drawStats replaces the numbers only; the original action and its reason stay attached.
        stats = _function(_text("editor-screen.js"), "drawStats")
        self.assertNotIn("ed.dom.forge", stats)
        bar = _function(_text("editor-screen.js"), "drawBar")
        self.assertIn("p.test = ed.dom.forgeTest || null;", bar)
        self.assertIn("vtSyncTestRow(p.test)", bar)
        self.assertIn("ed.dom.forge.hidden = p.test.hidden", bar)
        self.assertNotIn("add(bar, [p.test", bar)
        self.assertNotIn(".edit-bar .vt-test-why", _styles())

    def test_the_live_state_has_no_verdict(self):
        live = _function(SCRIPT, "vtLivePanel")
        self.assertNotIn("data.words", live)
        self.assertIn("Live range:", live)
        self.assertIn("dashed: true", live)
        self.assertIn("Next check at", live)
        self.assertIn('text: "Stop"', live)
        draw = _function(SCRIPT, "vtDraw")
        self.assertIn("page.token !== routeToken || !page.host || !page.host.isConnected", draw)
        self.assertIn("vtLive(data) ? vtLivePanel(page, data) : vtVerdictPanel(page, data)", draw)
        stop = _function(SCRIPT, "vtStop")
        self.assertLess(stop.index("ask("), stop.index("apiWrite("))

    def test_save_this_change_asks_first(self):
        save = _function(SCRIPT, "vtEditorHandoff")
        self.assertIn("Replace your unsaved changes to ${base.title} with this tested change?", save)
        self.assertLess(save.index("const previous = local.get(key)"), save.index("ask("))
        self.assertLess(save.index("ask("), save.index("local.set(key"))
        # The key is the editor's own draft key for that list (editor-drafts.js draftKey).
        self.assertIn("`draft.${profile}.${base.id}.${version}`", save)
        self.assertIn("draft.${ed.profile}.${ed.id}.${ed.version}", _text("editor-drafts.js"))


@unittest.skipUnless(NODE, "needs Node.js")
class VariantScriptTests(unittest.TestCase):

    NAMES = ("core.js", "sim-ui.js", "deck.js", "editor.js", "editor-drafts.js", "variant.js")

    def state(self, base, now, kind="casual"):
        return (f"(editor = {{mode: 'edit', hasFileList: true, kind: {json.dumps(kind)}, "
                f"base: {{lists: {json.dumps(base)}}}, lists: {json.dumps(now)}}}, "
                f"JSON.stringify(vtTestState(editor)))")

    def test_when_test_applies(self):
        deck = [{"qty": 4, "name": "Grizzly Bears"}, {"qty": 56, "name": "Forest"}]
        side = [{"qty": 2, "name": "Lightning Bolt"}]
        swapped = [{"qty": 3, "name": "Grizzly Bears"}, {"qty": 57, "name": "Forest"}]
        calls = [self.state({"Deck": deck, "Sideboard": side}, {"Deck": deck, "Sideboard": side}),
                 self.state({"Deck": deck, "Sideboard": side}, {"Deck": swapped, "Sideboard": side}),
                 self.state({"Deck": deck, "Sideboard": side}, {"Deck": deck, "Sideboard": [{"qty": 1, "name": "Lightning Bolt"}]}),
                 self.state({"Deck": deck}, {"Deck": swapped[:1]}),
                 # A printing change alone is no change to test.
                 self.state({"Deck": deck}, {"Deck": [{"qty": 4, "name": "Grizzly Bears", "set": "fdn"}, deck[1]]})]
        found = [json.loads(x) for x in _run_page(calls, self.NAMES)]
        self.assertEqual(found[0], {"show": False})
        self.assertEqual(found[1], {"show": True, "ok": True, "why": None})
        self.assertEqual(found[2], {"show": True, "ok": False, "why": "Sideboard changes aren't tested (games are best of one)"})
        self.assertEqual(found[3], {"show": True, "ok": False, "why": "Keep the same number of cards to test a change"})
        self.assertEqual(found[4], {"show": False})

    def test_switching_commanders_within_the_list_is_a_playable_change(self):
        old = {"qty": 1, "name": "Old leader"}
        new = {"qty": 1, "name": "New leader"}
        saved = {"Commander": [old], "Deck": [new]}
        moved = {"Commander": [new], "Deck": [old]}
        both = {"Commander": [new, old], "Deck": []}
        ok, chips, resized = _run_page([self.state(saved, moved, "commander"),
                                       "vtDraftChips(editor)", self.state(saved, both, "commander")], self.NAMES)
        self.assertEqual(json.loads(ok), {"show": True, "ok": True, "why": None})
        self.assertIn("Commander change−1 Old leader+1 New leader", chips)
        self.assertIn("Main deck change−1 New leader+1 Old leader", chips)
        self.assertEqual(json.loads(resized), {"show": True, "ok": False,
                                              "why": "Keep the same number of commanders to test a change"})

    def test_words_and_the_change(self):
        calls = ["vtChangeWords({remove: [[1, 'Fiery Annihilation']], add: [[1, 'Rabid Gnaw']]}).join(', ')",
                 "vtPoints(0.024) + ' ' + vtPoints(-0.006) + ' ' + vtPoints(0)",
                 "vtMinutes([25, 40], false) + ' / ' + vtMinutes([25, 110], true)",
                 "JSON.stringify(vtApplyChange({Deck: [{qty: 2, name: 'Fire // Ice', set: 'apc'}, {qty: 3, name: 'Shock'}]},"
                 " {remove: [[1, 'Fire']], add: [[1, 'Shock'], [2, 'Opt']]}))"]
        words, points, minutes, applied = _run_page(calls, self.NAMES)
        self.assertEqual(words, "−1 Fiery Annihilation, +1 Rabid Gnaw")
        self.assertEqual(points, "+2.4 −0.6 0.0")
        self.assertEqual(minutes, "about 25-40 minutes / up to about 1 h 50 min")
        self.assertEqual(json.loads(applied), {"Deck": [{"qty": 1, "name": "Fire // Ice", "set": "apc"},
                                                        {"qty": 4, "name": "Shock"}, {"qty": 2, "name": "Opt"}]})

    def test_the_panels_draw(self):
        done = {"status": "done", "may_edit": True, "verdict": "better", "words": "Better against the field: +2.4 points of win rate (+0.6 to +4.2)",
                "margin": 0.02, "field": {"delta": 0.024, "low": 0.006, "high": 0.042}, "error": None,
                "test": {"test": "a" * 64, "base": {"id": "casual/gruul-ramp", "version": "target", "title": "Gruul Ramp"},
                         "against": "field:Constructed", "outcome": "better", "starter_mismatch": {"games": 30, "of": 1800},
                         "looks": [{"games_per_opponent": 400, "decision": "better", "stopped": False}],
                         "variant": {"changes": {"remove": [[1, "Fiery Annihilation"]], "add": [[1, "Rabid Gnaw"]]}}},
                "opponents": [{"id": "casual/izzet", "title": "Izzet", "base_key": "b" * 64,
                               "paired": {"delta": 0.03, "low": 0.0, "high": 0.06, "n": 400, "same": 0.64,
                                          "saved_share": 0.5}, "games": 400},
                              {"id": "casual/red", "title": "Red", "dropped": "couldn't be played: no."}]}
        live = dict(done, status="running", words=None, verdict=None,
                    job={"done": 1800, "total": 14400, "next_look": 400, "seconds": 600, "ahead": 0,
                         "pairs": {"k": {"opponent": {"title": "Izzet"}, "done": 200, "total": 400}},
                         "range": {"delta": 0.02, "low": -0.03, "high": 0.07}})
        verdict, playing, rows = _run_page([f"vtVerdictPanel({{}}, {json.dumps(done)})",
                                            # (the stand-in document has no style: progress bars set it)
                                            "(Object.defineProperty(Node.prototype, 'style', {get() { return this._s "
                                            "|| (this._s = {}); }, configurable: true}), "
                                            f"vtLivePanel({{}}, {json.dumps(live)}))", f"vtRows({json.dumps(done)})"],
                                           self.NAMES)
        self.assertIn("Better against the field", verdict)
        self.assertIn("Pairing the games saved about 50%", verdict)
        self.assertIn("didn't get the same games (30 of 1,800", verdict)
        self.assertIn("Simulate more games", verdict)
        self.assertIn("Save this change", verdict)
        self.assertIn("1,800 of up to 14,400 games", playing)
        self.assertIn("Next check at 400 games a deck", playing)
        self.assertIn("Live range: −3.0 to +7.0 points", playing)
        self.assertNotIn("Better", playing)
        self.assertIn("played out the same in 64% of games", rows)
        self.assertIn("couldn't be played: no.", rows)
        self.assertIn("−10 · worse0better · +10", rows)          # one shared scale with its axis (MU-10)

    POPULAR = {"status": "done", "verdict": "better", "margin": 0.02,
               "words": "Better against the sampled popular decks: +3.0 points of win rate (+1.0 to +5.0)",
               "field": {"delta": 0.03, "low": 0.01, "high": 0.05}, "error": None, "sample": "sample:000000000003",
               "note": "Each difference covers these 2 sampled opponents only, not every deck of that colour, style or tier.",
               "test": {"test": "a" * 64, "base": {"id": "casual/gruul-ramp", "version": "target", "title": "Gruul Ramp"},
                        "against": "gauntlet:sample:000000000003", "outcome": "better",
                        "looks": [{"games_per_opponent": 200, "decision": "better", "stopped": False}],
                        "variant": {"changes": {"remove": [[1, "Shock"]], "add": [[1, "Opt"]]}}},
               "opponents": [{"id": "gauntlet:forge/duels/red-burn", "title": "Red Burn", "base_key": "b" * 64,
                              "paired": {"delta": 0.04, "low": 0.0, "high": 0.08, "n": 200}, "games": 200},
                             {"id": "gauntlet:forge/duels/izzet", "title": "Izzet Shocks", "base_key": "c" * 64,
                              "paired": {"delta": 0.02, "low": -0.02, "high": 0.06, "n": 200}, "games": 200}],
               "groups": {"colour": [{"key": "U", "label": "Blue", "opponents": 1, "delta": 0.02, "low": -0.02,
                                      "high": 0.06, "note": "A deck of several colours counts in each"},
                                     {"key": "R", "label": "Red", "opponents": 2, "delta": 0.03, "low": 0.01,
                                      "high": 0.05, "note": ""}],
                          "identity_size": [{"key": "mono", "label": "One colour", "opponents": 1, "delta": None,
                                             "low": None, "high": None, "note": "Only one deck"}],
                          "style": [], "tier": [{"key": "hard", "label": "Hard", "opponents": 1, "delta": -0.12,
                                                 "low": -0.2, "high": -0.04, "note": ""}]}}

    def test_a_popular_decks_test_by_group(self):
        data = json.dumps(self.POPULAR)
        field = json.dumps(dict(self.POPULAR, test=dict(self.POPULAR["test"], against="field:Constructed")))
        groups, none, rows, verdict, against, item, links, span = _run_page([
            f"vtGroups({data})", f"String(vtGroups({field}))", f"vtRows({data})", f"vtVerdictPanel({{}}, {data})",
            f"vtAgainst({data}.test)",
            # (sim-ui.js's swap result and badge, stood in for: only the facts line is checked)
            "(globalThis.swapResult = (o) => el('span', {text: o.gamesText}), globalThis.freshnessBadge = () => null, "
            "vtTestItem({test: 'a'.repeat(64), against: 'gauntlet', changes: {remove: [[1, 'Shock']], add: [[1, 'Opt']]},"
            " delta: 0.03, low: 0.01, high: 0.05, verdict: 'better', games_per_opponent: 200}))",
            # A popular deck's games are in the gauntlet's own results: no matchup link to them.
            "(globalThis.vtCount = (n, tag) => (n.tag === tag ? 1 : 0) + (n.children || []).reduce((a, c) => a + vtCount(c, tag), 0), "
            f"String(vtCount(vtRows({data}), 'a')))",
            f"String(vtSpan({data}))"], self.NAMES)
        for words in ("By group", "By colour", "By number of colours", "By tier", "Blue", "Red", "One colour", "Hard",
                      "these 2 sampled opponents only", "+2.0 points (−2.0 to +6.0)", "No difference yet",
                      "A deck of several colours counts in each", "Only one deck"):
            self.assertIn(words, groups)
        self.assertNotIn("By style", groups)           # a grouping with no rows isn't drawn
        self.assertEqual(none, "null")                 # only a popular-decks test has groups
        self.assertIn("Against each popular deck", rows)
        self.assertEqual(links, "0")
        self.assertIn("within 2 points of win rate against popular decks.", verdict)
        self.assertEqual(against, "popular decks")
        self.assertIn("against popular decks", item)
        self.assertEqual(span, "0.2")                  # the groups share the page's one scale

    def test_group_reflow_keeps_named_tables_headers_and_counts(self):
        tables, = _run_page([f"""(() => {{
          const all = n => [n, ...(n.children || []).flatMap(all)];
          return JSON.stringify(all(vtGroups({json.dumps(self.POPULAR)})).filter(n => n.tag === 'table').map(table => ({{
            role: table.getAttribute('role'), label: table.getAttribute('aria-labelledby'),
            columns: all(table).filter(n => n.getAttribute('scope') === 'col').map(n =>
              [n.textContent, n.getAttribute('role')]),
            rows: all(table).filter(n => n.tag === 'tbody').flatMap(n => n.children).map(row => ({{
              role: row.getAttribute('role'), header: [row.children[0].textContent,
                row.children[0].getAttribute('scope'), row.children[0].getAttribute('role')],
              count: row.children[1].children[0].textContent,
              unit: [row.children[1].children[1].textContent, row.children[1].children[1].getAttribute('aria-hidden')]
            }})),
            decorativeFoot: all(table).find(n => n.tag === 'tfoot').getAttribute('aria-hidden')
          }})));
        }})()"""], self.NAMES)
        tables = json.loads(tables)
        self.assertEqual([t["label"] for t in tables],
                         ["vt-groups-colour", "vt-groups-identity_size", "vt-groups-tier"])
        for table in tables:
            self.assertEqual(table["role"], "table")
            self.assertEqual(table["columns"], [[name, "columnheader"] for name in ("Group", "Decks", "Difference")])
            self.assertEqual(table["decorativeFoot"], "true")
            for row in table["rows"]:
                self.assertEqual(row["role"], "row")
                self.assertEqual(row["header"][1:], ["row", "rowheader"])
                self.assertEqual(row["unit"][1], "true")
        self.assertEqual([(r["count"], r["unit"][0]) for r in tables[0]["rows"]], [("1", " deck"), ("2", " decks")])

    def test_shared_rows_keep_their_labels_and_do_not_weight_the_pairing_savings(self):
        opp, other = self.POPULAR["opponents"]
        rows = [dict(opp, title="Red", paired={"saved_share": 0.8, "n": 200}),
                dict(opp, id="gauntlet:forge/precons/red", title="Red", shared_evidence=True,
                     paired={"saved_share": 0.8, "n": 200}),
                dict(other, paired={"saved_share": 0.2, "n": 0}),
                dict(other, title="Dropped", dropped="Unavailable", paired={"saved_share": 1})]
        data = json.dumps(dict(self.POPULAR, opponents=rows, distinct_matchups=2,
                               test=dict(self.POPULAR["test"], looks=[], outcome=None, needs_recheck=True)))
        rendered, how, verdict = _run_page([f"vtRows({data})", f"vtHowItWorks({data})",
                                            f"vtVerdictPanel({{}}, {data})"], self.NAMES)
        for label in ("Red (forge/duels/red-burn)", "Red (forge/precons/red)", "200 paired games · shared matchup",
                      "0 paired games"):
            self.assertIn(label, rendered)
        self.assertIn("saved about 50%", how)
        self.assertIn("Simulate more games", verdict)

    def test_one_scale_coloured_by_verdict(self):
        # Every difference bar on the page shares one span (the widest end, rounded up to 5 points) and its axis;
        # a bar's colour is its verdict: its whole range above 0 helps, below 0 hurts, across 0 is even.
        data = {"field": {"delta": 0.024, "low": 0.006, "high": 0.042},
                "opponents": [{"paired": {"delta": -0.06, "low": -0.11, "high": -0.02}}, {"dropped": "no"}]}
        span, kinds = _run_page([f"String(vtSpan({json.dumps(data)}))",
                                 "[vtDiffKind(0.01, 0.05), vtDiffKind(-0.05, -0.01), vtDiffKind(-0.01, 0.02)].join(',')"],
                                self.NAMES)
        self.assertEqual(span, "0.15")
        self.assertEqual(kinds, "good,crit,even")


@unittest.skipUnless(NODE, "needs Node.js")
class VariantSavedSampleSheetTests(unittest.TestCase):
    def run_js(self, scenario):
        panes.EditorPanesUiTests.run_js(self, r'''
          const sid='sample:000000000039', custom='gauntlet:'+sid;
          const requests=[],writes=[];
          const estimate=(against,opponents,extra={})=>({against,opponents,available:opponents>0,...extra});
          let savedEstimate=async()=>estimate(custom,1);
          let standardEstimate=async()=>estimate('gauntlet',2);
          let fieldEstimate=async()=>estimate('field',3);
          let launched=async()=>({test:{test:'a'.repeat(64)}});
          api=async path=>{
            if(!path.startsWith('/api/variant/estimate?'))return {};
            const q=new URLSearchParams(path.split('?')[1]);
            const against=q.get('against');
            requests.push([q.get('id'),q.get('version'),against]);
            if(against===custom)return savedEstimate();
            if(against==='gauntlet')return standardEstimate();
            if(against==='field')return fieldEstimate();
            return estimate(against,2);
          };
          apiWrite=async (path,body)=>{writes.push({path,body});return launched();};
          load=(path,token,show)=>{assert.equal(path,'/api/deck/edit?id=casual%2Fsample');show(view());};
          state.library={decks:[]};state.simulations={may_start:true};syncRunsPill=()=>{};
          const drain=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
          const data={catalogue:{},sample:{id:sid,saved:true,decks:2},is_standard:false};
          const context={id:'casual/sample',version:'target',canTestChange:true};
          function openTest(useSaved=true) {
            const handoff=gtTrySampleChange(context,data);
            assert(handoff.textContent.includes('Try a change against this sample'));
            location.hash=useSaved?handoff.querySelector('a').getAttribute('href'):editHref(context.id,context.version);
            showEditor(parseHash().params,routeToken);
            const ed=editor;
            setQty(ed.lists.Deck[0].uid,3);
            setQty(ed.lists.Deck[1].uid,57);
            const draft=JSON.stringify(draftBody());
            ed.dom.forgeTest.vt.button.click();
            const dialog=document.querySelector('.vt-sheet')||document.querySelector('dialog');
            return {ed,draft,dialog,start:button(dialog,'Start')};
          }
        ''' + scenario)

    def test_standard_sample_leads_when_available_without_overriding_an_explicit_choice(self):
        self.run_js(r'''
          let release;
          standardEstimate=()=>new Promise(resolve=>{release=resolve;});
          let {dialog,start}=openTest(false);
          assert(start.disabled);await drain();assert(start.disabled);
          standardEstimate=async()=>estimate('gauntlet',2);
          release(estimate('gauntlet',2));await drain();
          assert(dialog.querySelector('input[value="gauntlet"]').getAttribute('checked')!==null);
          start.click();await drain();assert.equal(writes[0].body.against,'gauntlet');
          closeAllSheets();

          standardEstimate=()=>new Promise(resolve=>{release=resolve;});
          ({dialog,start}=openTest(false));await drain();
          const field=dialog.querySelector('input[value="field"]');
          assert.equal(field.getAttribute('checked'),null);
          field.click();await drain();
          release(estimate('gauntlet',2));await drain();
          assert(dialog.querySelector('input[value="field"]').getAttribute('checked')!==null);
          start.click();await drain();assert.equal(writes[1].body.against,'field');
        ''')

    def test_missing_outside_catalogue_never_substitutes_a_different_opponent(self):
        self.run_js(r'''
          standardEstimate=async()=>estimate('gauntlet',0,{problem:"Build the outside catalogue first."});
          const {dialog,start}=openTest(false);await drain();
          assert(dialog.textContent.includes("Build the outside catalogue first."));
          assert(dialog.querySelector('input[value="gauntlet"]').getAttribute('checked')!==null);
          assert(start.disabled);start.fire('click');await drain();
          same(requests.map(r=>r[2]),['gauntlet']);same(writes,[]);
          dialog.querySelector('input[value="field"]').click();await drain();
          assert(!start.disabled);start.click();await drain();
          assert.equal(writes[0].body.against,'field');
        ''')

    def test_unavailable_explicit_field_requires_a_new_choice(self):
        self.run_js(r'''
          let releaseField;
          fieldEstimate=()=>new Promise(resolve=>{releaseField=resolve;});
          const {dialog,start}=openTest(false);
          dialog.querySelector('input[value="field"]').click();
          releaseField(estimate('field',0));await drain();
          assert(dialog.querySelector('input[value="field"]').getAttribute('checked')!==null);
          assert(dialog.textContent.includes('The household field is unavailable.'));
          assert(start.disabled);start.click();assert.equal(writes.length,0);
          dialog.querySelector('input[value="gauntlet"]').fire('change');await drain();
          assert(!start.disabled);start.click();await drain();
          assert.equal(writes[0].body.against,'gauntlet');
        ''')

    def test_the_current_testing_sample_is_selected_and_only_start_sends_it(self):
        self.run_js(r'''
          assert.equal(gtTrySampleChange(context,{...data,is_standard:true}),null);
          assert.equal(gtTrySampleChange(context,{...data,sample:{id:sid,saved:false}}),null);
          assert.equal(gtTrySampleChange({...context,canTestChange:false},data),null);
          const {ed,draft,dialog,start}=openTest();
          assert(start.disabled);assert.equal(writes.length,0);await drain();
          assert.equal(ed.version,'target');
          same(requests,[['casual/sample','target',custom]]);
          assert(dialog.querySelector('input[value="'+custom+'"]').getAttribute('checked')!==null);
          assert(dialog.textContent.includes('Saved popular-deck sample (1 deck)'));
          assert(!start.disabled);assert.equal(writes.length,0);
          start.click();start.click();await drain();
          assert.equal(writes.length,1);
          assert.equal(writes[0].path,'/api/variant/run');
          assert.equal(writes[0].body.id,ed.id);
          assert.equal(writes[0].body.version,'target');
          assert.equal(writes[0].body.against,custom);
          assert.equal(JSON.stringify(draftBody()),draft);
          assert(dialog.textContent.includes('The test has started'));
          const see=button(dialog,'See the test'),hash=location.hash;
          start.fire('click');await drain();assert.equal(writes.length,1);
          closeAllSheets();
          assert(!dialog.isConnected);
          see.fire('click');assert.equal(location.hash,hash);
        ''')

    def test_sample_with_shared_lists_shows_its_distinct_matchup_count(self):
        self.run_js(r'''
          savedEstimate=async()=>estimate(custom,3,{distinct_matchups:2});
          const {dialog,start}=openTest(); await drain();
          assert(dialog.textContent.includes('Saved popular-deck sample (3 decks, 2 distinct matchups)'));
          assert(!start.disabled);
        ''')

    def test_unavailable_sample_or_estimate_keeps_the_draft_and_blocks_start(self):
        self.run_js(r'''
          for(const message of ["There's no saved gauntlet sample with that id.",
              "That popular-decks sample is for commander decks, not constructed.", "Fixture estimate request failed."]) {
            savedEstimate=async()=>{
              if(message.startsWith('Fixture'))throw Error(message);
              return estimate(custom,0,{problem:message});
            };
            const {ed,draft,dialog,start}=openTest();
            await drain();
            assert(dialog.textContent.includes(message));
            assert(start.disabled);start.fire('click');
            assert.equal(writes.length,0);assert.equal(editor,ed);
            assert.equal(JSON.stringify(draftBody()),draft);
            button(dialog,'Cancel').click();
          }
        ''')

    def test_refused_start_keeps_the_draft_and_drops_an_earlier_estimate(self):
        self.run_js(r'''
          let initial;
          savedEstimate=()=>new Promise(resolve=>{initial=resolve;});
          const {ed,draft,dialog,start}=openTest();
          await drain();
          dialog.querySelector('input[value="gauntlet"]').fire('change');await drain();
          savedEstimate=async()=>estimate(custom,1);
          dialog.querySelector('input[value="'+custom+'"]').fire('change');await drain();
          initial(estimate(custom,0,{problem:'Old estimate'}));await drain();
          assert(!dialog.textContent.includes('Old estimate'));assert(!start.disabled);
          launched=async()=>{throw new ApiError(403,'Fixture start refusal');};
          start.click();await drain();
          assert(dialog.textContent.includes('Fixture start refusal'));assert(!start.disabled);
          assert.equal(writes.length,1);assert.equal(writes[0].body.against,custom);
          assert.equal(editor,ed);assert.equal(JSON.stringify(draftBody()),draft);
          location.hash='#/library';routeToken++;
          start.fire('click');await drain();assert.equal(writes.length,1);
        ''')


if __name__ == "__main__":
    unittest.main()
