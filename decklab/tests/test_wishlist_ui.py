"""Wishlist interactions with the real browser functions and deterministic API promises."""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


@unittest.skipUnless(NODE, "Node.js isn't installed")
class WishlistInteractionTests(unittest.TestCase):
    def run_js(self, scenario):
        setup = """
          clear(main);
          document.body.append(el("p", {id: "toast"}));
          state.profiles = [{id: "user1", name: "User1"}, {id: "matt", name: "Matt"}];
          state.profile = state.profiles[0];
          location.hash = "#/wishlist";
          closeVariantTestSheets = () => {};
          const entry = (card, extra = {}) => ({name: card.name, set: "fdn", number: "1",
            card, have: {owned: 0, on_the_way: 0}, notes: "A useful recommendation.",
            source: "magic/buylists/2026-10-01-user1-suggestions.md", ...extra});
          const saved = (cards, extra = {}) => ({profile: state.profile.id,
            entries: cards.map(card => entry(card)), warnings: [], saved: true, changed: true, ...extra});
          const show = (cards = []) => drawWishlist(saved(cards), state.profile, routeToken);
          const flush = async (n = 40) => { for (let i = 0; i < n; i++) await Promise.resolve(); };
          const button = (root, text) => root.querySelectorAll("button").find((b) => b.textContent.trim() === text) || null;
          const openDialog = () => document.querySelectorAll("dialog").pop();
          openCardViewer = (items, index, opts) => {
            inspections.push({card: items[index].card || items[index], items, index, trigger: opts.trigger});
          };
        """
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), setup + scenario]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_phone_route_loads_personal_list_with_context_and_inspector(self):
        self.run_js("""
          assert.equal(canBuildDecks(), false);
          closeEditor = () => {}; stopMatchupRefresh = () => {};
          noteVisit = () => {};          // the router's visits beacon (test_visits) isn't one of the page's reads
          const reads = [];
          const pictured = {...alpha, img_small: "/img/fdn/1/small", img: "/img/fdn/1/normal"};
          api = async path => { reads.push(path); return saved([alpha], {
            entries: [entry(pictured, {have: {owned: 2, on_the_way: 3}})]}); };
          await route();
          same(reads, ["/api/profiles/user1/wishlist"]);
          assert(main.textContent.includes("Private to User1"));
          assert.equal(main.querySelector('[data-shop-task="want"]').getAttribute("aria-current"), "page");
          assert(main.textContent.includes("2 owned · 3 on the way"));
          // A tap opens the card's sheet: its notes and source, and Zoom opens the viewer over the whole list.
          const tile = main.querySelector(".card-tile-open");
          assert.equal(tile.getAttribute("data-viewer"), "wishlist");
          tile.click();
          const sheet = openDialog();
          assert.equal(sheet.querySelector("textarea").value, "A useful recommendation.");
          assert(sheet.textContent.includes("Suggested in User1 suggestions · 2026-10-01"));
          const zoom = sheet.querySelector(".wishlist-sheet-pic");
          zoom.click();
          assert.equal(inspections.length, 1);
          assert.equal(inspections[0].card.name, "Alpha");
          assert.equal(inspections[0].trigger, zoom);
          assert(sheet.isConnected);
          assert.equal(main.querySelector(".desktop-handoff"), null);
        """)

    def test_zero_counts_are_hidden_and_the_card_sheet_shows_the_source_deck(self):
        self.run_js("""
          const view = drawWishlist(saved([alpha], {entries: [entry(alpha, {source: "magic/decks/casual/gruul-ramp.md",
            source_deck: {id: "casual/gruul-ramp", title: "Gruul Ramp"}})]}), state.profile, routeToken);
          assert(!view.cards.textContent.includes("0 owned"));
          assert(!view.cards.textContent.includes("0 on the way"));
          assert(view.cards.textContent.includes("None in your collection yet"));
          assert(!view.cards.textContent.includes("Gruul Ramp"));
          view.cards.querySelector(".card-tile-open").click();
          const sheet = openDialog();
          const link = sheet.querySelectorAll("a").find((a) => a.textContent === "Gruul Ramp");
          assert(link); assert.equal(link.getAttribute("href"), deckHref("casual/gruul-ramp"));
          assert.equal(sheet.querySelector(".wishlist-source-edit"), null);
          assert(!sheet.textContent.includes("Edit source link"));
        """)

    def test_unknown_zero_and_positive_availability_in_tiles_and_sheets_and_recovery(self):
        self.run_js("""
          const cases = [
            [undefined, "Collection counts unavailable"], [null, "Collection counts unavailable"],
            [{owned: null, on_the_way: null}, "Collection counts unavailable"],
            [{owned: 3, on_the_way: null}, "Collection counts unavailable"],
            [{owned: null, on_the_way: 1}, "Collection counts unavailable"],
            [{owned: 0, on_the_way: 0}, "None in your collection yet"],
            [{owned: 3, on_the_way: 1}, "3 owned · 1 on the way"],
            [{owned: 0, on_the_way: 1}, "1 on the way"],
          ];
          const view = show();
          for (const [have, words] of cases) {
            view.data = saved([], {entries: [entry(alpha, {have})]});
            updateWishlist(view);
            assert(view.cards.textContent.includes(words));
            const tile = view.cards.querySelector(".card-tile-open");
            assert(tile.getAttribute("aria-label").includes(words));
            tile.click();
            const sheet = openDialog();
            assert(sheet.textContent.includes(words));
            if (words === "Collection counts unavailable") {
              assert(!sheet.textContent.includes("None in your collection yet"));
              assert(!view.cards.textContent.includes("None in your collection yet"));
            }
            sheet.querySelector(".sheet-close").click();
          }
        """)

    def test_zoom_keeps_all_draft_fields_list_group_and_explicit_save(self):
        self.run_js("""
          const pictured = {...alpha, img_small: "/img/fdn/1/small"};
          const view = show([beta, pictured]);
          const writes = [];
          apiWrite = async (path, body) => { writes.push(body); return saved([beta, pictured]); };
          view.cards.querySelectorAll(".card-tile-open")[1].click();
          const sheet = openDialog();
          sheet.querySelector("textarea").value = "Local notes";
          pickPrinting = async () => ({set: "m19", number: "314", set_name: "Core Set 2019"});
          button(sheet, "Choose…").click(); await flush();
          const zoom = sheet.querySelector(".wishlist-sheet-pic");
          zoom.click();
          assert.equal(inspections[0].index, 1);
          same(inspections[0].items.map(item => item.card.name), ["Beta", "Alpha"]);
          assert.equal(inspections[0].trigger, zoom);
          // The viewer returns to this very sheet and focus target, without recreating any inputs.
          inspections[0].trigger.focus();
          assert.equal(document.activeElement, zoom);
          assert.equal(openDialog(), sheet);
          assert(sheet.isConnected);
          assert.equal(sheet.querySelector("textarea").value, "Local notes");
          assert(sheet.textContent.includes("M19 314"));
          assert.equal(writes.length, 0);
          sheet.querySelector('[data-action="save"]').click(); await flush();
          same(writes, [{profile: "user1", action: "set", name: "Alpha", notes: "Local notes",
            set: "m19", number: "314"}]);
        """)

    def test_zoom_and_late_printing_do_not_act_on_a_replaced_page_or_person(self):
        self.run_js("""
          for (const leave of [() => { routeToken++; }, () => { state.profile = state.profiles[1]; }]) {
            state.profile = state.profiles[0]; clear(main);
            const view = show([{...alpha, img_small: "/img/fdn/1/small"}]);
            view.cards.querySelector(".card-tile-open").click();
            const sheet = openDialog();
            let resolvePick;
            pickPrinting = () => new Promise(resolve => {resolvePick = resolve;});
            button(sheet, "Choose…").click();
            leave();
            resolvePick({set: "m19", number: "314"}); await flush();
            assert(!sheet.textContent.includes("M19 314"));
            sheet.querySelector(".wishlist-sheet-pic").click();
            assert.equal(inspections.length, 0);
            sheet.querySelector(".sheet-close").click();
          }
        """)

    def test_route_and_profile_cleanup_dispose_private_sheet_and_owned_nested_context(self):
        self.run_js("""
          closeEditor = () => {}; stopMatchupRefresh = () => {}; noteVisit = () => {};
          drawShell = () => {}; loadSimulations = () => {}; loadArrivalNotices = () => {};
          state.remote = true; state.forcedTheme = true;
          api = async () => saved([]);
          let closedViewers = 0;
          closeViewer = () => { closedViewers++; viewerState = null; };
          openCardViewer = () => (viewerState = {owned: true});
          for (const cleanup of [() => route(), () => chooseProfile(state.profiles[1]), () => drawWho()]) {
            for (const nested of ["viewer", "picker"]) {
              state.profile = state.profiles[0]; clear(main);
              const view = show([{...alpha, img_small: "/img/fdn/1/small"}]);
              view.cards.querySelector(".card-tile-open").click();
              const sheet = openDialog();
              let picker, resolvePick;
              if (nested === "viewer") sheet.querySelector(".wishlist-sheet-pic").click();
              else {
                pickPrinting = (name, opts) => new Promise(resolve => {
                  resolvePick = resolve; picker = openSheet({title: "Old private printing"}); opts.onOpen(picker);
                });
                button(sheet, "Choose…").click();
              }
              await cleanup(); await flush();
              assert(!sheet.isConnected);
              assert.equal(wishlistSheets.size, 0);
              if (picker) {
                assert(picker.closed); assert(!picker.dialog.isConnected);
                resolvePick({set: "m19", number: "314"}); await flush();
                assert(!sheet.textContent.includes("M19 314"));
              } else assert.equal(viewerState, null);
            }
          }
          assert.equal(closedViewers, 3);
        """)

    def test_add_and_remove_use_captured_profile_and_render_persisted_answers(self):
        self.run_js("""
          const view = show();
          const card = {...alpha, default: {set: "fdn", number: "1"}};
          view.matches = [card]; drawWishlistSearch(view);
          const writes = [];
          apiWrite = async (path, body) => {
            writes.push([path, body]);
            return saved(body.action === "add" ? [card] : []);
          };
          button(view.searchResults, "Add").click(); await flush();
          // Defaults to any printing unless explicitly toggled.
          same(writes[0], ["/api/profiles/user1/wishlist",
            {profile: "user1", action: "add", name: "Alpha"}]);
          assert.equal(view.cards.querySelectorAll(".card-tile").length, 1);
          const added = view.searchResults.querySelector(".wishlist-mutate");
          assert(added.disabled); assert.equal(added.textContent, "Added");
          await removeWishlist(view, view.data.entries[0]);
          same(writes[1][1], {profile: "user1", action: "remove", name: "Alpha"});
          assert(view.cards.textContent.includes("Your wishlist is empty"));
          assert.equal(view.searchResults.querySelector(".wishlist-mutate").disabled, false);
          assert(view.message.textContent.includes("removed"));
          // Toggling specific printing opens the picker on Add.
          view.exactToggle.checked = true;
          pickPrinting = async () => ({set: "m19", number: "314"});
          button(view.searchResults, "Add").click(); await flush();
          same(writes[2], ["/api/profiles/user1/wishlist",
            {profile: "user1", action: "add", name: "Alpha", set: "m19", number: "314"}]);
        """)

    def test_remove_has_an_undo_that_puts_the_card_back_as_it_was(self):
        self.run_js("""
          const view = show([beta, alpha]);
          const writes = [];
          apiWrite = async (path, body) => { writes.push(body); return saved(body.action === "add" ? [beta, alpha] : [beta]); };
          // Remove sits at the bottom of the card's sheet.
          view.cards.querySelectorAll(".card-tile-open")[1].click();
          const sheet = openDialog();
          const actions = sheet.querySelector(".sheet-foot").querySelectorAll("button");
          assert.equal(actions[actions.length - 1].textContent, "Remove");
          actions[actions.length - 1].click(); await flush();
          same(writes[0], {profile: "user1", action: "remove", name: "Alpha"});
          const toastBox = document.getElementById("toast-undo");
          assert(toastBox.textContent.includes("Alpha removed from your wishlist."));
          button(toastBox, "Undo").click(); await flush();
          // Back at its old place (the second card), with its printing, notes and source.
          same(writes[1], {profile: "user1", action: "add", name: "Alpha", at: 1, set: "fdn", number: "1",
            notes: "A useful recommendation.", source: "magic/buylists/2026-10-01-user1-suggestions.md"});
          assert.equal(view.data.entries.length, 2);
        """)

    def test_undo_still_puts_the_card_back_after_leaving_the_page(self):
        self.run_js("""
          const view = show([alpha]);
          const writes = [];
          apiWrite = async (path, body) => { writes.push([path, body]); return saved(body.action === "add" ? [alpha] : []); };
          await removeWishlist(view, view.data.entries[0]);
          const toastBox = document.getElementById("toast-undo");
          // The page is left (another route draws) while the Undo toast is still up.
          routeToken += 1; clear(main).append("Deck library");
          button(toastBox, "Undo").click(); await flush();
          same(writes[1], ["/api/profiles/user1/wishlist", {profile: "user1", action: "add", name: "Alpha", at: 0,
            set: "fdn", number: "1", notes: "A useful recommendation.",
            source: "magic/buylists/2026-10-01-user1-suggestions.md"}]);
          assert.equal(main.textContent, "Deck library");
          assert(document.getElementById("toast").textContent.includes("Alpha is back on your wishlist."));
          // A lost Undo reply asks for the current list.
          const again = show([alpha]);
          await removeWishlist(again, again.data.entries[0]);
          apiWrite = async () => { throw new ApiError(0, "Connection lost"); };
          button(document.getElementById("toast-undo"), "Undo").click(); await flush();
          assert(again.message.textContent.includes("The undo could not be confirmed"));
          assert(button(again.message, "Check current wishlist"));
        """)

    def test_the_sheet_says_why_a_save_was_not_sent(self):
        self.run_js("""
          const view = show([alpha]);
          view.cards.querySelector(".card-tile-open").click();
          const sheet = openDialog();
          sheet.querySelector("textarea").value = "Changed";
          view.busy = true;
          sheet.querySelector('[data-action="save"]').click(); await flush();
          assert(sheet.querySelector(".box-crit").textContent.includes("Another change is still being saved"));
        """)

    def test_the_sheet_changes_notes_and_printing(self):
        self.run_js("""
          const view = show([alpha]);
          const writes = [];
          apiWrite = async (path, body) => { writes.push(body); return saved([alpha]); };
          view.cards.querySelector(".card-tile-open").click();
          let sheet = openDialog();
          assert.equal(sheet.querySelector(".wishlist-source-edit"), null);
          sheet.querySelector("textarea").value = "For the Elves deck";
          sheet.querySelector('[data-action="save"]').click(); await flush();
          same(writes[0], {profile: "user1", action: "set", name: "Alpha", notes: "For the Elves deck"});
          // Nothing changed: Save just closes.
          view.cards.querySelector(".card-tile-open").click();
          sheet = openDialog();
          sheet.querySelector('[data-action="save"]').click(); await flush();
          assert.equal(writes.length, 1);
          // A printing chosen with the picker, then reset back to any printing.
          view.cards.querySelector(".card-tile-open").click();
          sheet = openDialog();
          pickPrinting = async () => ({set: "m19", number: "314", finish: "nonfoil", set_name: "Core Set 2019"});
          button(sheet, "Choose…").click(); await flush();
          assert(sheet.textContent.includes("M19 314"));
          sheet.querySelector('[data-action="save"]').click(); await flush();
          same(writes[1], {profile: "user1", action: "set", name: "Alpha", set: "m19", number: "314"});
          view.cards.querySelector(".card-tile-open").click();
          sheet = openDialog();
          button(sheet, "Any printing").click();
          assert(sheet.textContent.includes("Any printing"));
          sheet.querySelector('[data-action="save"]').click(); await flush();
          same(writes[2], {profile: "user1", action: "set", name: "Alpha", set: "", number: ""});
        """)

    def test_wrong_profile_read_never_displays_its_entries(self):
        self.run_js("""
          api = async () => saved([alpha], {profile: 'matt'});
          await showWishlist(routeToken);
          assert(!main.textContent.includes('Alpha'));
          assert(main.textContent.includes("Your want-later list couldn't be loaded"));
        """)

    def test_unconfirmed_edit_freezes_the_form_and_checks_the_saved_entry(self):
        self.run_js("""
          const before = entry(alpha, {expect: 'a'.repeat(64)});
          const view = drawWishlist(saved([], {entries: [before]}), state.profile, routeToken);
          view.cards.querySelector('.card-tile-open').click();
          const modal = openDialog();
          const notes = modal.querySelector('textarea');
          notes.value = 'A revised private note';
          let complete, reads = 0, writes = 0;
          apiWrite = (path, body) => {
            writes++; assert.equal(body.expect, before.expect);
            return new Promise(resolve => { complete = resolve; });
          };
          api = async (path, options) => {
            reads++;
            assert.equal(path, '/api/profiles/user1/wishlist');
            assert.equal(options.wakeHop, false);
            return saved([], {entries:[{...before, notes:'A revised private note', expect:'b'.repeat(64)}]});
          };
          button(modal, 'Save').click(); await flush();
          assert(notes.disabled);
          modal.querySelector('.sheet-close').click(); assert(modal.isConnected);
          complete({saved:true}); await flush();
          assert(modal.isConnected); assert.equal(notes.value,'A revised private note');
          assert(!button(modal,'Save'));
          button(modal,'Check current wishlist').click(); await flush();
          assert.equal(reads,1); assert.equal(writes,1);
          button(modal,'Open current entry').click(); await flush();
          assert(!modal.isConnected);
          assert.equal(openDialog().querySelector('textarea').value,'A revised private note');
        """)

    def test_undo_cannot_act_or_leave_a_private_notice_after_profile_changes(self):
        self.run_js("""
          const view = show([alpha]);
          let writes = 0;
          apiWrite = async () => { writes++; return saved([], {saved:true, changed:true}); };
          await removeWishlist(view, view.data.entries[0]);
          const toastBox = document.getElementById('toast-undo');
          const undo = button(toastBox, 'Undo');
          assert(undo && toastBox.textContent.includes('Alpha'));
          closeEditor = () => {}; stopMatchupRefresh = () => {}; noteVisit = () => {};
          drawShell = () => {}; loadSimulations = () => {}; loadArrivalNotices = () => {};
          state.remote = true; state.forcedTheme = true;
          api = async () => saved([]);
          await chooseProfile(state.profiles[1]);
          assert(!toastBox.textContent.includes('Alpha'));
          undo.click(); await flush();
          assert.equal(writes,1);
          assert(!document.getElementById('toast').textContent.includes('Alpha'));
        """)

    def test_current_entry_check_returns_an_uncommitted_edit_to_explicit_save(self):
        self.run_js("""
          const before = entry(alpha, {expect: 'a'.repeat(64)});
          const view = drawWishlist(saved([], {entries:[before]}), state.profile, routeToken);
          view.cards.querySelector('.card-tile-open').click();
          const modal = openDialog();
          const notes = modal.querySelector('textarea');
          notes.value = 'Still in this editor';
          const writes = [];
          apiWrite = async (path, body) => {
            writes.push(body);
            if (writes.length === 1) throw new ApiError(0, 'Connection lost');
            return saved([], {entries:[{...before, notes:body.notes, expect:'b'.repeat(64)}]});
          };
          api = async () => saved([], {entries:[before]});
          button(modal, 'Save').click(); await flush();
          button(modal, 'Check current wishlist').click(); await flush();
          assert.equal(writes.length,1);
          assert.equal(notes.value,'Still in this editor');
          assert(button(modal,'Save')); assert(!notes.disabled);
          button(modal,'Save').click(); await flush();
          assert.equal(writes.length,2); assert.equal(writes[1].expect,before.expect);
          assert(!modal.isConnected);
          assert.equal(view.data.entries[0].notes,'Still in this editor');
        """)

    def test_add_and_remove_confirm_the_save(self):
        self.run_js("""
          const view = show();
          apiWrite = async (path, body) => saved(body.action === "add" ? [alpha] : []);
          await changeWishlist(view, {action: "add", name: "Alpha"}, "Alpha is on your wishlist.");
          assert.equal(view.data.entries.length, 1);
          assert(view.message.textContent.includes("on your wishlist"));
          assert.equal(view.cards.querySelector(".wishlist-mutate").disabled, false);
          await changeWishlist(view, {action: "remove", name: "Alpha"}, "Alpha removed.");
          assert.equal(view.data.entries.length, 0);
          assert.equal(view.warnings.textContent, "");
          assert.equal(view.busy, false);
        """)

    def test_loading_shows_saved_cards_and_says_the_list_is_private(self):
        self.run_js("""
          api = async () => saved([alpha]);
          await showWishlist(routeToken);
          assert(main.textContent.includes("Alpha"));
          assert(main.textContent.includes("Only you can see this list."));
          assert(!main.textContent.includes("history"));
          assert.equal(main.querySelector(".box-warn"), null);
          assert.equal(main.querySelector(".wishlist-mutate").disabled, false);
        """)

    def test_navigation_may_wake_only_while_the_wishlist_and_profile_are_current(self):
        self.run_js("""
          let mayWake;
          openWakeGate = async current => { mayWake = current; return current(); };
          await showWishlist(routeToken);
          assert.equal(mayWake(), true);
          location.hash = "#/library";
          assert.equal(mayWake(), false);
          location.hash = "#/wishlist";
          state.profile = state.profiles[1];
          assert.equal(mayWake(), false);
        """)

    def test_typing_invalidates_results_and_late_search_cannot_replace_new_query(self):
        self.run_js("""
          const view = show(); const pending = [];
          api = path => new Promise(resolve => pending.push({path, resolve}));
          view.input.value = "al";
          const old = searchWishlist(view);
          view.matches = [alpha]; drawWishlistSearch(view);
          view.input.value = "be"; view.input.fire("input");
          assert.equal(view.matches.length, 0);
          assert.equal(view.searchResults.children.length, 0);
          const current = searchWishlist(view);
          pending[1].resolve({cards: [beta]}); await current;
          pending[0].resolve({cards: [alpha]}); await old;
          assert.equal(view.matches[0].name, "Beta");
          assert(view.searchResults.textContent.includes("Beta"));
          assert(!view.searchResults.textContent.includes("Alpha"));
          assert(pending[1].path.includes("detail=1"));
        """)

    def test_profile_switch_and_navigation_discard_late_reads_searches_and_writes(self):
        self.run_js("""
          let resolveRead;
          api = () => new Promise(resolve => {resolveRead = resolve;});
          const loading = showWishlist(routeToken);
          state.profile = state.profiles[1];
          clear(main); const matt = show();
          resolveRead(saved([alpha])); await loading;
          assert(main.textContent.includes("Matt's want later"));
          assert(!main.textContent.includes("Alpha"));

          state.profile = state.profiles[0]; clear(main); const user1 = show([alpha]);
          let resolveSearch, resolveWrite; let request;
          api = () => new Promise(resolve => {resolveSearch = resolve;});
          apiWrite = (path, body) => {request = {path, body}; return new Promise(resolve => {resolveWrite = resolve;});};
          user1.input.value = "be"; const search = searchWishlist(user1);
          const writing = changeWishlist(user1, {action: "remove", name: "Alpha"}, "Alpha removed.");
          state.profile = state.profiles[1]; clear(main); const next = show();
          resolveSearch({cards: [beta]}); resolveWrite(saved([]));
          await search; await writing;
          assert.equal(request.body.profile, "user1");
          assert.equal(next.cards.querySelectorAll(".card-tile").length, 0);
          assert.equal(next.message.textContent, "");
          assert.equal(user1.matches.length, 0);
          assert.equal(user1.data.entries.length, 1);
          const calls = [];
          apiWrite = async () => calls.push(1);
          await changeWishlist(user1, {action: "add", name: "Beta"}, "Beta added.");
          assert.equal(calls.length, 0);

          let resolveNavigation;
          api = () => new Promise(resolve => {resolveNavigation = resolve;});
          const leaving = showWishlist(routeToken);
          routeToken += 1; clear(main).append("Deck library");
          resolveNavigation(saved([alpha])); await leaving;
          assert.equal(main.textContent, "Deck library");
        """)

    def test_failed_write_preserves_cards_until_a_current_list_check(self):
        self.run_js("""
          const view = show([alpha]); let rejectWrite, writes = 0;
          apiWrite = () => {writes++; return new Promise((resolve, reject) => {rejectWrite = reject;});};
          const pending = changeWishlist(view, {action: "remove", name: "Alpha"}, "Alpha removed.");
          assert(view.cards.querySelector(".wishlist-mutate").disabled);
          await changeWishlist(view, {action: "remove", name: "Alpha"}, "Alpha removed.");
          assert.equal(writes, 1);
          rejectWrite(new ApiError(0, "Connection lost")); await pending;
          assert.equal(view.data.entries.length, 1);
          assert(view.cards.querySelector(".wishlist-mutate").disabled);
          assert(view.message.textContent.includes("Connection lost"));
          api = async () => saved([alpha]);
          button(view.message, "Check current wishlist").click(); await flush();
          assert.equal(view.cards.querySelector(".wishlist-mutate").disabled, false);
          assert.equal(writes, 1);
          apiWrite = async () => saved([]);
          await changeWishlist(view, {action: "remove", name: "Alpha"}, "Alpha removed.");
          assert.equal(view.data.entries.length, 0);
        """)

    def test_offline_cards_can_be_removed(self):
        self.run_js("""
          const data = saved([alpha], {
            entries: [entry(alpha, {card: null, have: {owned: null, on_the_way: null}})]});
          const view = drawWishlist(data, state.profile, routeToken);
          assert(!view.cards.textContent.includes("0 owned"));
          assert(view.cards.textContent.includes("Card details unavailable"));
          let body;
          apiWrite = async (path, value) => {body = value; return saved([]);};
          view.cards.querySelector(".card-tile-open").click();
          button(openDialog(), "Remove").click(); await flush();
          same(body, {profile: "user1", action: "remove", name: "Alpha"});
          assert.equal(view.data.entries.length, 0);
        """)

    def test_removal_moves_focus_to_the_next_card(self):
        self.run_js("""
          const view = show([alpha, beta]);
          apiWrite = async () => saved([beta]);
          document.activeElement = document.body;
          await removeWishlist(view, view.data.entries[0]);
          const next = view.cards.querySelector(".card-tile-open");
          assert.equal(next.disabled, false);
          assert.equal(document.activeElement, next);
          assert.equal(next.focusOptions.preventScroll, true);
        """)

    def test_search_errors_empty_results_and_initial_error_remain_recoverable(self):
        self.run_js("""
          const view = show();
          view.input.value = "al";
          api = async () => {throw new ApiError(503, "Card data loading");};
          await searchWishlist(view);
          assert(view.searchStatus.textContent.includes("Card data loading"));
          assert(view.cards.textContent.includes("Your wishlist is empty"));
          api = async () => ({cards: []});
          await searchWishlist(view);
          assert(view.searchStatus.textContent.includes("No cards found"));
          api = async () => {throw new ApiError(500, "List unreadable");};
          await showWishlist(routeToken);
          assert(main.textContent.includes("Your want-later list couldn't be loaded"));
          assert(main.textContent.includes("Try again"));
        """)


if __name__ == "__main__":
    unittest.main()
