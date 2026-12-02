"""Find substitutes for missing cards and propose them in the current list. UI fixture under Node."""
import json
import subprocess
import unittest

from decklab.tests.test_editor_ui import NODE, RUNNER, SETUP as EDITOR, WEB

SETUP = EDITOR + """
  const shock = card("Shock", "Instant", 1, {color_identity: ["R"]});
  const note = (text) => ({severity: 0, words: "Close to even", text});
  const shockOption = {name: "Shock", card: shock, default: {set: "m21", number: "159", finish: "nonfoil"},
    free: 3, here: 2, max_qty: 2, note: note("Close to even: the same job at the same cost."), basic: false, aud: 0.2};
  const answer = {deck_id: "casual/gruul", version: "target", kind: "casual", colours: ["G", "R"],
    rate: 1.5, rate_date: "2026-10-19", price_date: "2026-10-19", warnings: [],
    cards: [{name: "Lightning Bolt", section: "Deck", missing: 2, aud_each: 1.5, card: bolt, type: "instant",
      colours: ["R"], mv: 1, in_list: 2, candidates: [shockOption], more: 0}]};
  const drawSwapFrame = drawEditor; // Mount real ownership before the existing redraw stubs.
  function proposal(substitutes = "") {
    edit();
    editor.lists = copyList({Deck: [{qty: 2, name: "Lightning Bolt", card: bolt}, {qty: 9, name: "Forest", card: forest}],
      Sideboard: [{qty: 1, name: "Ravenous Giant", card: giant}]});
    editor.prose = {notes: "", substitutes};
    editor.snap = snapshot(editor);
    drawSwapFrame();
    editor.check = {availability: {target: {rows: [{name: "Lightning Bolt", missing: 2}, {name: "Ravenous Giant", missing: 1},
      {name: "Llanowar Elves", missing: 0}]}}};
    editor.checkError = null;
    return editor;
  }
  const line = (name) => Object.values(editor.lists).flat().find((l) => l.name === name);
  drawEditor = () => {}; drawLines = () => {}; drawMain = () => {};
  changed = (opts) => { editor.dirty = isDirty(); if (!opts || opts.history !== false) recordHistory(editor); };
  let toastUndo = null; const toasts = [];
  showToast = (message, opts) => { toasts.push(message); toastUndo = opts && opts.undo; return {close() {}}; };
  toast = (t) => toasts.push(t);
  const posts = [];
  apiWrite = async (path, body) => { posts.push([path, body]); return answer; };
  const settle = async () => { for (let i = 0; i < 5; i += 1) await Promise.resolve(); };
  const dialogs = () => document.body.querySelectorAll("dialog");
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class EditorSwapsUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, False, None]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_only_short_current_deck_and_sideboard_lines(self):
        self.run_js("""
          proposal();
          assert.equal(swapsAvailableFor(line("Lightning Bolt")), true);
          assert.equal(swapsAvailableFor(line("Ravenous Giant")), true);
          assert.equal(swapsAvailableFor(line("Forest")), false);
          // The ⋯ menu has the item only then.
          let items = null; openMenu = (anchor, list) => { items = list; };
          rowMenuButton(line("Lightning Bolt")).click();
          assert(items.some((i) => i && i.text === "Find substitute cards"));
          rowMenuButton(line("Forest")).click();
          assert(!items.some((i) => i && i.text === "Find substitute cards"));
          editor.lists.Commander = copyList({Commander: [{qty: 1, name: "Lightning Bolt", card: bolt}]}).Commander;
          assert.equal(swapsAvailableFor(editor.lists.Commander[0]), false);
          assert.equal(swapsAvailableFor(line("Lightning Bolt")), false);
          // Not on a retired list, nor while the check hasn't answered, nor without the collection.
          editor.version = "owned";
          assert.equal(swapsAvailableFor(line("Lightning Bolt")), false);
          proposal(); editor.check = null;
          assert.equal(swapsAvailableFor(line("Lightning Bolt")), false);
          proposal(); state.may = {see_inventory: ["user2"]};
          assert.equal(swapsAvailableFor(line("Lightning Bolt")), false);
          state.may = null;
        """)

    def test_the_sheet_and_use(self):
        self.run_js("""
          proposal();
          await openSwapSheet(line("Lightning Bolt").uid);
          assert.equal(posts.length, 1);
          assert.equal(posts[0][0], "/api/deck/swaps");
          same(posts[0][1].card, "Lightning Bolt");
          same(posts[0][1].list.Deck.map((l) => [l.qty, l.name]), [[2, "Lightning Bolt"], [9, "Forest"]]);
          const [sheet] = dialogs();
          assert(sheet.textContent.includes("2 copies missing · Instant, red, mana value 0–2"));
          assert(sheet.textContent.includes("Buying it: about A$1.50 each (prices of 2026-10-19)."));
          assert(sheet.textContent.includes("1 mana · 2 here, 1 on the way"));
          assert(sheet.textContent.includes("Close to even: the same job at the same cost."));
          const use = sheet.querySelectorAll("button").find((b) => b.textContent === "Use 2");
          assert.equal(use.getAttribute("class"), "btn swap-use");        // no primary: one per view
          use.click();
          assert.equal(dialogs().length, 0);
          assert.equal(line("Lightning Bolt"), undefined);
          same([line("Shock").qty, line("Shock").set, line("Shock").number], [2, "m21", "159"]);
          assert(editor.lists.Deck.includes(line("Shock")));
          assert.equal(editor.prose.substitutes, "");
          assert.equal(toasts.pop(), "2 Shock proposed for 2 Lightning Bolt.");
          // One step takes back the proposed change.
          toastUndo();
          assert.equal(line("Lightning Bolt").qty, 2);
          assert.equal(line("Shock"), undefined);
          assert.equal(editor.prose.substitutes, "");
        """)

    def test_fewer_copies_and_a_line_already_there(self):
        self.run_js("""
          proposal("Some words first.");
          editor.lists.Deck.push(newLine({qty: 1, name: "Shock", set: "m21", number: "159", card: shock}));
          applySwap(line("Lightning Bolt").uid, answer.cards[0], shockOption, 1);
          same([line("Lightning Bolt").qty, line("Shock").qty], [1, 2]);
          assert.equal(editor.prose.substitutes, "Some words first.");
          applySwap(line("Lightning Bolt").uid, answer.cards[0], {...shockOption, name: "Spark", card: shock, default: null}, 1);
          assert.equal(line("Lightning Bolt"), undefined);
          assert.equal(editor.prose.substitutes, "Some words first.");
          // After another change, the toast's Undo leaves things as they are (Ctrl+Z steps back).
          editor.fields.status = "building"; changed({list: false});
          toastUndo();
          assert.equal(line("Spark").qty, 1);
        """)

    def test_sideboard_link_keeps_its_section_resolved_name_and_quantity(self):
        self.run_js("""
          proposal();
          const side = newLine({qty: 1, name: "lightning bolt", card: bolt});
          editor.lists.Sideboard.push(side);
          assert(swapsAvailableFor(side));
          const params = new URLSearchParams({v: "target", swap: "Lightning Bolt", swapSection: "Sideboard"});
          openSwapsFromRoute(params, editor.id); await settle();
          same(posts[0][1].card, "Lightning Bolt");
          const [sheet] = dialogs();
          assert(sheet.textContent.includes("1 copy · Sideboard"));
          const use = sheet.querySelector(".swap-use"); assert.equal(use.textContent, "Use 1");
          use.click();
          assert.equal(line("Lightning Bolt").qty, 2);
          assert(editor.lists.Sideboard.every(l => l.uid !== side.uid));
          assert(editor.lists.Sideboard.some(l => l.name === "Shock" && l.qty === 1));
          openSwapsFromRoute(params, editor.id); await settle();
          assert.equal(dialogs().length, 0); assert(toasts.pop().includes("isn't in that section"));
        """)

    def test_substitute_cannot_use_copies_covered_in_the_selected_section(self):
        self.run_js("""
          proposal();
          const main = line("Lightning Bolt"), side = newLine({qty: 1, name: "lightning bolt", card: bolt});
          Object.assign(main, {set: "tst", number: "1", category: "Burn"});
          const other = newLine({...main, qty: 1, number: "2", category: "Removal"});
          editor.lists.Deck.push(other);
          editor.lists.Sideboard.push(side);
          const params = new URLSearchParams({swap: main.name, swapSection: "Deck", swapLine: swapLineKey(main)});
          await openSwapsFromRoute(params, editor.id); await settle(); // Two missing, one in each section.
          const [sheet] = dialogs(), use = sheet.querySelector(".swap-use");
          assert.equal(use.textContent, "Use 1");
          use.click();
          same([main.qty, other.qty, side.qty, line("Shock").qty, line("Shock").category], [1, 1, 1, 1, "Burn"]);
          editor.check.availability.target.rows[0].missing = 1;
          assert.equal(swapsAvailableFor(main), false);
          assert.equal(swapsAvailableFor(side), true);
          apiWrite = async () => ({...answer, cards: [{...answer.cards[0], missing: 1}]});
          await openSwapSheet(main.uid);  // A saved deep link reopened after a copy came in.
          const [covered] = dialogs();
          assert.equal(covered.querySelector(".swap-use"), null);
          assert(covered.textContent.includes("This section has enough copies"));
        """)

    def test_a_full_basic_land_line_keeps_all_copies_after_a_swap(self):
        self.run_js("""
          proposal();
          line("Forest").qty = MAX_COPIES;
          applySwap(line("Lightning Bolt").uid, answer.cards[0], {name: "Forest", card: forest, basic: true, max_qty: 2,
            note: note("A basic land.")}, 2);
          same(editor.lists.Deck.filter(l => l.name === "Forest").map(l => l.qty), [MAX_COPIES, 2]);
          assert(!line("Lightning Bolt"));
        """)

    def test_link_requires_the_selected_printing_finish_and_category(self):
        self.run_js("""
          proposal();
          const base = line("Lightning Bolt");
          const extra = values => { const item = newLine({...base, ...values}); editor.lists.Deck.push(item); return item; };
          Object.assign(base, {set: 'tst', number: '1', finish: 'nonfoil', category: 'Burn'});
          extra({number: '2'}); extra({finish: 'foil'}); extra({finish: 'etched', category: 'Other'});
          const desired = extra({finish: 'etched'}), any = extra({set: null, number: null, finish: 'foil'});
          let opened = []; openSwapSheet = uid => opened.push(uid);
          const params = new URLSearchParams({swap: base.name, swapSection: 'Deck'});
          for (const item of [desired, any]) {
            params.set('swapLine', swapLineKey(item));
            await openSwapsFromRoute(params, editor.id);
          }
          same(opened, [desired.uid, any.uid]);
          editor.lists.Deck = editor.lists.Deck.filter(l => l.uid !== any.uid);
          await openSwapsFromRoute(params, editor.id);
          same(opened, [desired.uid, any.uid]); assert(toasts.pop().includes("isn't in this section"));
        """)

    def test_identical_printings_let_the_player_choose_the_draft_line(self):
        self.run_js("""
          proposal();
          history.replaceState = (_state, _title, hash) => { if (hash) location.hash = hash; };
          const first = line("Lightning Bolt"), second = newLine({...first, qty: 1});
          editor.lists.Deck.push(second);
          const params = new URLSearchParams({swap: first.name, swapSection: 'Deck', swapLine: swapLineKey(first)});
          let opened = []; openSwapSheet = uid => opened.push(uid);
          const pick = openSwapsFromRoute(params, editor.id);
          const [sheet] = dialogs();
          assert(sheet.textContent.includes('Which line of Lightning Bolt?')); same(opened, []);
          const choices = sheet.querySelectorAll('button');
          choices.find(b => b.textContent.includes('Line 3 · 1 copy')).click(); await pick;
          same(opened, [second.uid]);
          const next = openSwapsFromRoute(params, editor.id);
          second.qty = 2;
          dialogs()[0].querySelectorAll('button').find(b => b.textContent.includes('Line 3')).click(); await next;
          same(opened, [second.uid]);
        """)

    def test_stale_substitute_and_different_printing_or_category(self):
        self.run_js("""
          proposal();
          const source = line("Lightning Bolt");
          await openSwapSheet(source.uid);
          source.category = "Burn";
          dialogs()[0].querySelector(".swap-use").click();
          assert.equal(source.qty, 2);
          const other = newLine({qty: 1, name: "Shock", set: "abc", number: "2", category: "Removal", card: shock});
          editor.lists.Deck.push(other);
          applySwap(source.uid, answer.cards[0], shockOption, 1);
          same(editor.lists.Deck.filter(l => l.name === "Shock").map(l => [l.qty, l.set, l.category]).sort(),
            [[1, "abc", "Removal"], [1, "m21", "Burn"]]);
        """)

    def test_a_late_answer_is_dropped(self):
        self.run_js("""
          proposal();
          let reply; apiWrite = () => new Promise((resolve) => { reply = resolve; });
          const opening = openSwapSheet(line("Lightning Bolt").uid);
          const [sheet] = dialogs();
          proposal();                                  // another editor (a reload, another person)
          reply(answer); await opening;
          assert(!sheet.textContent.includes("Use 2"));
          assert(sheet.textContent.includes("Looking through your cards"));
        """)

    def test_no_stand_in_offers_my_collection(self):
        self.run_js("""
          proposal();
          apiWrite = async () => ({...answer, cards: [{...answer.cards[0], candidates: []}]});
          let searched = 0; focusSearch = () => { searched += 1; editor.ac = {colors: new Set(), mode: "search"}; };
          refilter = (ac) => { ac.refiltered = true; }; drawAddTo = () => {};
          await openSwapSheet(line("Lightning Bolt").uid);
          const [sheet] = dialogs();
          assert(sheet.textContent.includes("No free card fits"));
          sheet.querySelectorAll("button").find((b) => b.textContent === "Search My collection").click();
          same([searched, editor.ac.mode, [...editor.ac.colors], editor.ac.type, editor.ac.refiltered], [1, "collection", ["R"], "instant", true]);
        """)

    def test_the_deck_pages_links(self):
        self.run_js("""
          proposal();
          let opened = []; openSwapSheet = (uid) => opened.push(uid);
          openSwapsFromRoute(new URLSearchParams("id=casual/gruul&v=target&swap=Lightning Bolt"), "casual/gruul");
          same(opened, [line("Lightning Bolt").uid]);
          proposal();
          openSwapsFromRoute(new URLSearchParams("id=casual/gruul&v=target&tab=notes"), "casual/gruul");
          same([editor.tab, opened.length], ["notes", 1]);
          openSwapsFromRoute(new URLSearchParams("id=casual/gruul&v=target&swap=Nothing"), "casual/gruul");
          assert(toasts.pop().startsWith("Nothing isn't in the"));
          openSwapsFromRoute(new URLSearchParams("id=casual/other&swap=Lightning Bolt"), "casual/other");
          same(opened.length, 1);
        """)
