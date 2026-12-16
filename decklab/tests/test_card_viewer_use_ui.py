"""The card viewer's deck-use line (E1-S29's first slice, web/card-viewer.js viewerUsePart) with the real page
functions and deterministic API promises: which pages ask, the words, a quick swipe, refusals and failures.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_card_viewer_use_ui
"""
import json
import re
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


class ViewerUseLayoutTests(unittest.TestCase):
    """The use line has a grid row of its own (cards-ui.css): in no layout may it share a column with Previous
    or Next, which it would run under on a portrait phone if it sat in the counter's auto-width column."""

    def test_every_viewer_layout_keeps_the_use_line_clear_of_the_buttons(self):
        css = re.sub(r"/\*.*?\*/", "", (WEB / "cards-ui.css").read_text(encoding="utf-8"), flags=re.S)
        self.assertRegex(re.search(r"\.viewer-use\s*\{([^}]+)\}", css).group(1), r"grid-area:\s*use;")
        layouts = re.findall(r"grid-template-areas:\s*((?:\"[^\"]*\"\s*)+);", css)
        viewer = [rows for rows in layouts if "count" in rows]
        self.assertEqual(len(viewer), 5, viewer)
        for areas in viewer:
            with self.subTest(areas=areas):
                grid = [row.split() for row in re.findall(r'"([^"]*)"', areas)]
                columns = [set(column) for column in zip(*grid)]
                rows = [row for row in grid if "use" in row]
                self.assertTrue(rows, "the layout has no row for the use line")
                # A row with the line holds Previous or Next only where they have a column of their own (a phone
                # on its side), never as the 1fr tracks either side of the counter's auto-width one.
                for row in rows:
                    for button in ("prev", "next"):
                        for i, cell in enumerate(row):
                            if cell == button:
                                self.assertEqual(columns[i], {button}, f"{button} shares a row with the use line")

    def test_the_line_keeps_its_room_while_it_loads(self):
        css = (WEB / "cards-ui.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.viewer-use\.is-loading\s*\{\s*visibility:\s*hidden;\s*\}")
        self.assertRegex(css, r"\.viewer-use\[hidden\]\s*\{\s*display:\s*none;\s*\}")
        stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        rules = re.findall(r"(?<![.\w-])\.viewer-use\s*\{([^}]+)\}", stripped)
        self.assertEqual(len(rules), 2, "expected base and landscape-phone .viewer-use rules")
        self.assertRegex(rules[0], r"(?<!max-)block-size:\s*min\(")
        self.assertRegex(rules[0], r"overflow:\s*auto;")
        self.assertRegex(rules[1], r"(?<!max-)block-size:\s*min\(")


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ViewerUseLineTests(unittest.TestCase):
    def run_js(self, scenario):
        setup = """
          state.profiles = [{id: "matt", name: "Matt", space: "home"}, {id: "user2", name: "User2", space: "user2"}];
          state.profile = state.profiles[0];
          state.may = {see_inventory: ["home"]};
          const flush = async (n = 20) => { for (let i = 0; i < n; i++) await Promise.resolve(); };
          const elves = {name: "Llanowar Elves", type_line: "Creature — Elf Druid"};
          const lotus = {name: "Black Lotus", type_line: "Artifact"};
          const reads = [];
          const answers = {};
          api = (path) => { if (path.startsWith("/api/cards/rulings") || path.startsWith("/api/cards/combos")) return Promise.resolve({available: true, rulings: []});
            reads.push(path); const a = answers[path];
            return a instanceof Error ? Promise.reject(a) : Promise.resolve(a); };
          const path = (name, space) => "/api/cards/decks?" + new URLSearchParams(space ? {name, space} : {name});
          // This DOM double's <dialog> has no showModal or close: open and shut it as the browser would.
          const show = (items) => { openCardViewer(items, 0); viewerDom.dialog.open = true; };
          const shut = () => { viewerDom.dialog.open = false; viewerClosed(); };
          const line = () => viewerDom.use;
          const words = nodes => nodes.map(node => node.tag === "ul"
            ? Array.from(node.children, row => row.textContent).join(", ") : node.textContent).join(" · ");
          const shown = () => line().hidden || line().classList.contains("is-loading") ? null : words(Array.from(line().children));
          const answer = (extra = {}) => ({name: "Llanowar Elves", space: "home", basic: false, more: false, decks_complete: true,
            holds: [{id: "casual/elf-stompy", title: "Elf Stompy", why: "built", copies: 1},
                    {id: "product/fdn-beginner-box/cats", title: "Cats", why: "intact product", copies: 1}],
            wants: [{id: "casual/gruul-test", title: "Gruul Test", status: "building", copies: 6}],
            owned: 5, incoming: 0, free: 3, ...extra});
        """
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), setup + scenario]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_deck_page_shows_availability_then_a_named_list_with_one_row_per_deck(self):
        self.run_js("""
          location.hash = "#/deck?id=casual/gruul-test";
          answers[path("Llanowar Elves")] = answer();
          show([elves]);
          await flush();
          assert.deepEqual(reads, [path("Llanowar Elves")]);
          assert.equal(shown(), "3 free now · In decks · Elf Stompy holds 1, Cats holds 1, Gruul Test wants 6");
          assert.equal(line().children[0].getAttribute("class"), "viewer-availability");
          const list = line().querySelector("ul");
          assert.equal(list.getAttribute("aria-labelledby"), line().querySelector(".viewer-use-title").id);
          assert.deepEqual(Array.from(list.children, item => item.tag), ["li", "li", "li"]);
          assert.equal(list.children[0].children[1].textContent.trim(), "holds 1");
          assert.equal(line().querySelector(".icon-decks").getAttribute("aria-hidden"), "true");
          // The line is a row of its own, after the foot with the opening list's own chips.
          const kids = viewerDom.dialog.children;
          assert.equal(kids.indexOf(line()), kids.indexOf(viewerDom.foot) + 1);
          assert.ok(!viewerDom.foot.children.includes(line()));
          // The same card again in this opening isn't asked twice; a new opening asks afresh.
          show([elves]);
          await flush();
          assert.equal(reads.length, 1);
          shut();
          show([elves]);
          await flush();
          assert.equal(reads.length, 2);
        """)

    def test_words_for_no_decks_none_owned_on_the_way_many_decks_and_basic_lands(self):
        self.run_js("""
          location.hash = "#/deck?id=casual/gruul-test";
          const describe = extra => words(viewerUseContent(answer(extra)));
          assert.equal(describe({holds: [], wants: [], owned: 0, free: 0}), "None recorded in this collection · In no decks");
          assert.equal(describe({holds: [], wants: [], decks_complete: undefined}), "3 free now");
          assert.equal(describe({holds: [], wants: [], owned: 0, free: 0, incoming: 2}), "2 on the way · In no decks");
          assert.equal(describe({incoming: 1}),
                       "3 free now · 1 on the way · In decks · Elf Stompy holds 1, Cats holds 1, Gruul Test wants 6");
          const many = Array.from({length: 6}, (_, i) => ({id: `casual/d${i}`, title: `D${i}`, status: "idea", copies: 1}));
          const allRows = many.map(deck => deck.title + " wants 1").join(", ");
          assert.equal(describe({holds: [], wants: many}), "3 free now · In decks · " + allRows);
          assert.equal(describe({holds: [], wants: many, more: true}),
            "3 free now · In decks · " + allRows + " · Additional decks use this card.");
          answers[path("Forest")] = {name: "Forest", space: "home", basic: true, holds: [], wants: [], owned: null, free: null};
          show([{name: "Forest", type_line: "Basic Land — Forest"}]);
          await flush();
          assert.equal(shown(), "Basic land: its copies in decks aren't tracked.");
        """)

    def test_incomplete_check_shows_known_matches_and_free_copies_without_a_false_zero(self):
        self.run_js("""
          location.hash = "#/deck?id=casual/gruul-test";
          answers[path("Llanowar Elves")] = answer({decks_complete: false, holds: []});
          show([elves]); await flush();
          assert.equal(shown(), "3 free now · In decks · Gruul Test wants 6 · Deck check incomplete");
          shut();
          answers[path("Llanowar Elves")] = answer({decks_complete: false, holds: [], wants: []});
          show([elves]); await flush();
          assert.equal(shown(), "3 free now · Deck check incomplete");
        """)

    def test_last_recorded_deck_use_is_qualified_and_rechecks_on_return(self):
        self.run_js("""
          location.hash = "#/deck?id=casual/gruul-test";
          answers[path("Llanowar Elves")] = answer({inventory_stale: "Database unavailable"});
          show([elves]); await flush();
          assert.equal(shown(), "Last recorded · 3 free · In decks · Elf Stompy holds 1, Cats holds 1, Gruul Test wants 6");
          answers[path("Llanowar Elves")] = answer({holds: [], wants: [], owned: 0, free: 0});
          drawViewer(); await flush();
          assert.equal(shown(), "None recorded in this collection · In no decks");
          assert.equal(reads.length, 2);
          assert.equal(words(viewerUseContent(answer({free_estimated:true}))),
            "3 estimated free · In decks · Elf Stompy holds 1, Cats holds 1, Gruul Test wants 6");
        """)

    def test_a_late_failure_from_a_closed_viewer_cannot_expire_the_next_openings_answer(self):
        self.run_js("""
          let lost;
          const stub = api;
          api = (url, options) => {
            if (url.startsWith("/api/cards/decks")) {
              assert.equal(options?.wakeHop, false);
              if (!lost) {
                reads.push(url);
                return new Promise((_, reject) => { lost = reject; });
              }
            }
            return stub(url);
          };
          show([elves]); shut();
          answers[path("Llanowar Elves")] = answer();
          show([elves]); await flush();
          lost(new ApiError(503, "No collection")); await flush();
          drawViewer(); await flush();
          assert.equal(reads.length, 2);
          assert(shown().includes("3 free now"));
        """)

    def test_a_members_deck_and_collection_page_ask_for_their_own_space(self):
        self.run_js("""
          state.profile = state.profiles[1];
          state.may = {see_inventory: ["user2"]};
          location.hash = "#/deck?id=user2/casual/r-elves";
          answers[path("Llanowar Elves", "user2")] = answer({space: "user2", holds: [], wants: []});
          show([elves]);
          await flush();
          assert.deepEqual(reads, [path("Llanowar Elves", "user2")]);
          shut();
          location.hash = "#/collection?view=rows";
          show([elves]);
          await flush();
          assert.deepEqual(reads, [path("Llanowar Elves", "user2"), path("Llanowar Elves", "user2")]);
          assert.equal(shown(), "3 free now · In no decks");
        """)

    def test_search_results_keep_their_collection_scope_over_a_different_deck(self):
        self.run_js("""
          state.profile = state.profiles[1];
          state.may = {see_inventory: ["user2", "home"]};
          location.hash = "#/deck?id=casual/gruul-test";
          answers[path("Llanowar Elves", "user2")] = answer({space:"user2", holds:[], wants:[], free:1});
          openCardViewer([elves], 0, {inventorySpace:"user2"});
          viewerDom.dialog.open = true;
          await flush();
          assert.deepEqual(reads, [path("Llanowar Elves", "user2")]);
          assert.equal(shown(), "1 free now · In no decks");
          shut();
          state.may = {see_inventory:["home"]};
          openCardViewer([elves], 0, {inventorySpace:"user2"});
          await flush();
          assert.equal(shown(), null);
          assert.equal(reads.length, 1);
        """)

    def test_no_request_without_the_spaces_inventory(self):
        self.run_js("""
          // A public deck of a space whose inventory the viewer can't see: nothing asked, nothing shown.
          state.may = {see_inventory: ["user2"]};
          location.hash = "#/deck?id=casual/gruul-test";
          show([elves]);
          await flush();
          assert.deepEqual(reads, []);
          assert.equal(shown(), null);
          shut();
          // Another page names a space whose inventory the viewer can't see: nothing either.
          location.hash = "#/tokens?space=home";
          show([elves]);
          await flush();
          assert.deepEqual(reads, []);
        """)

    def test_every_other_page_asks_for_the_pages_or_the_viewers_own_space(self):
        self.run_js("""
          answers[path("Llanowar Elves")] = answer();
          state.may = {see_inventory: ["home"]};
          for (const hash of ["#/library", "#/wishlist", "#/shopping", "#/edit?id=casual/gruul-test", "#/tokens"]) {
            location.hash = hash;
            show([elves]);
            await flush();
            assert.equal(shown(), "3 free now · In decks · Elf Stompy holds 1, Cats holds 1, Gruul Test wants 6", hash);
            shut();
          }
          assert.deepEqual(reads, Array(5).fill(path("Llanowar Elves")));
          // A member's own space wherever they open a card; the editor of their deck asks its space too.
          reads.length = 0;
          state.profile = state.profiles[1];
          state.may = {see_inventory: ["user2"]};
          answers[path("Llanowar Elves", "user2")] = answer({space: "user2", holds: [], wants: []});
          for (const hash of ["#/library", "#/edit?id=user2/casual/r-elves"]) {
            location.hash = hash;
            show([elves]);
            await flush();
            shut();
          }
          assert.deepEqual(reads, [path("Llanowar Elves", "user2"), path("Llanowar Elves", "user2")]);
        """)

    def test_a_quick_swipe_never_shows_another_cards_decks(self):
        self.run_js("""
          location.hash = "#/deck?id=casual/gruul-test";
          let release;
          api = (p) => { if (p.startsWith("/api/cards/rulings") || p.startsWith("/api/cards/combos")) return Promise.resolve({available: true, rulings: []});
            reads.push(p); return p === path("Llanowar Elves")
            ? new Promise((resolve) => { release = () => resolve(answer()); })
            : Promise.resolve(answer({name: "Black Lotus", holds: [], wants: [], owned: 1, free: 1})); };
          show([elves, lotus]);
          // While its answer loads, the line keeps its room, unseen.
          assert.equal(line().hidden, false);
          assert.ok(line().classList.contains("is-loading"));
          assert.equal(shown(), null);
          goViewer(1);
          await flush();
          assert.equal(shown(), "1 free now · In no decks");
          release();
          await flush();
          assert.equal(shown(), "1 free now · In no decks", "the slow answer for the card swiped away is dropped");
        """)

    def test_refusals_show_nothing_and_failures_say_so_and_are_asked_again(self):
        self.run_js("""
          location.hash = "#/deck?id=casual/gruul-test";
          answers[path("Llanowar Elves")] = new ApiError(403, "That collection isn't public.");
          show([elves]);
          await flush();
          assert.equal(shown(), null);
          assert.equal(line().hidden, true, "a refusal gives the room back");
          shut();
          answers[path("Black Lotus")] = new ApiError(503, "The card data isn't ready yet.");
          show([lotus]);
          await flush();
          assert.equal(shown(), "Which decks use this card couldn't load.");
          answers[path("Black Lotus")] = answer({name: "Black Lotus", holds: [], wants: [], owned: 1, free: 1});
          drawViewer();
          await flush();
          assert.equal(shown(), "1 free now · In no decks");
        """)


if __name__ == "__main__":
    unittest.main()
