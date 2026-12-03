"""The top bar's global search (global-search.js, E11-S31): the groups in order, See all, the card viewer,
the `/` key (not in the Editor), stale and other-person answers dropped, and the phone's sheet.

Real page functions over the event/DOM double (fixtures/workspace_ui_runner.js) with the API stubbed: no
browser, server, database write or Forge run.
"""
import json
import subprocess
import unittest

from decklab.tests.test_shell_ui import SETUP as SHELL
from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

SETUP = SHELL + r'''
  document.body.append(el("div", { id: "global-search", hidden: true }));
  const ELVES = { name: "Llanowar Elves", type_line: "Creature — Elf Druid", img_small: "/img/lea/211/small" };
  const MYSTIC = { name: "Elvish Mystic", type_line: "Creature — Elf Druid" };
  const ANSWER = { q: "elv", groups: [
    { id: "decks", label: "Your decks", items: [{ id: "user2/casual/r-elves", title: "Elves", kind: "casual", format: "casual",
      status: "built" }], total: 7, capped: false, more: true },
    { id: "collection", label: "Collection & arrivals", space: "user2", items: [{ name: "Llanowar Elves", owned: 2, incoming: 1,
      in_use: 2, free: 0, basic: false, card: ELVES }], total: 1, capped: false, more: false },
    { id: "cards", label: "Card catalogue", items: [{ name: "Elvish Mystic", card: MYSTIC }], total: 200, capped: true, more: true }] };
  let searches = [], pending = [];
  const realApi = api;
  api = async (path) => {
    if (path.startsWith("/api/search")) {
      searches.push(path);
      return new Promise((resolve) => pending.push(resolve));
    }
    return realApi(path);
  };
  const viewed = [];
  openCardViewer = (items, start, opts) => { viewed.push({items, space: opts.inventorySpace}); };
  const box = () => gsBar;
  async function type(text) {
    box().input.value = text; box().input.fire("input"); flushTimers(); await flush();
  }
  async function answer(data = ANSWER, at = pending.length - 1) { pending[at](structuredClone(data)); await flush(); }
  function start(id = "user2") {
    as(id); setUpShell(); drawShell(); location.hash = "#/library"; syncShell("library");
    byId("avatar-menu").hidden = true;          // closed, as index.html has it
    window.matchMedia(GS_FIELD_QUERY).matches = true;     // 600 px and up: the field in the top bar
  }
'''


@unittest.skipUnless(NODE, "Node.js isn't installed")
class GlobalSearchUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_groups_in_order_with_counts_links_and_see_all(self):
        self.run_js(r'''
          start();
          assert.equal(byId("global-search").hidden, false);
          box().input.focus();
          await type("elv");
          same(searches, ["/api/search?q=elv"]);
          await answer();
          const results = box().results;
          assert.equal(results.hidden, false);
          assert.equal(box().input.getAttribute("aria-expanded"), null);
          same(results.querySelectorAll("h3").map((h) => h.textContent), ["Your decks", "Collection & arrivals", "Card catalogue"]);
          const deck = results.querySelector("a");
          assert.equal(deck.getAttribute("href"), "#/deck?id=user2%2Fcasual%2Fr-elves&v=target");
          assert(deck.textContent.includes("casual · built"));
          const items = results.querySelectorAll(".gs-item");
          assert(items[0].querySelector(".link-label"));
          assert(items[1].querySelector(".inspect-label"));
          assert(items[1].textContent.includes("0 free now · 2 held · 1 on the way"));
          const image = items[1].querySelector("img");
          assert.equal(image.getAttribute("src"), ELVES.img_small);
          assert.equal(image.getAttribute("alt"), "");
          image.onerror();
          assert(items[1].querySelector(".thumb-missing"));
          assert(items[2].querySelector(".thumb-missing"));
          items[1].click();
          assert.equal(inspections.at(-1).card.name, "Llanowar Elves");
          const all = results.querySelectorAll(".gs-all");
          same(all.map((a) => a.textContent), ["See all 7", "Browse first 50 of 200+"]);
          assert(results.textContent.includes("Refine your search"));
          assert.equal(all[0].getAttribute("href"), "#/library?all=1&q=elv");
          all[1].click(); await flush();
          assert.equal(searches.at(-1), "/api/search?q=elv&group=cards&limit=50");
          await answer({ q: "elv", groups: [{ id: "cards", items: [{ name: "A", card: MYSTIC }, { name: "B", card: ELVES }] }] });
          same(viewed[0].items.map((c) => c.name), ["Elvish Mystic", "Llanowar Elves"]);
          assert.equal(viewed[0].space, "user2");
          assert(box().status.textContent.includes("3 results"));
        ''')

    def test_results_say_their_deck_use_in_short_form(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("elv");
          const data = structuredClone(ANSWER);
          Object.assign(data.groups[1].items[0], { decks: 2, free: 1, decks_complete: false });
          data.groups[1].items.push({ name: "Plains", owned: 3, incoming: 0, in_use: null, free: null, basic: true, card: null });
          data.groups[2].items = [{ name: "Elvish Mystic", decks: 1, free: 0, basic: false, card: MYSTIC },
            { name: "Lone Card", decks: 0, free: 0, basic: false, decks_complete: true, card: { name: "Lone Card", type_line: "Instant" } },
            { name: "Unknown", decks: 0, free: 0, decks_complete: false, card: { name: "Unknown", type_line: "Aura" } },
            { name: "Forest", basic: true, card: { name: "Forest", type_line: "Basic Land — Forest" } },
            { name: "Hidden", card: { name: "Hidden", type_line: "Sorcery" } },
            { name: "Free unknown", decks: 1, free: null, card: { name: "Free unknown", type_line: "Enchantment" } }];
          await answer(data);
          const staticCard = box().results.querySelectorAll(".gs-item").find(item => item.disabled);
          assert(staticCard && !staticCard.querySelector(".inspect-label"));
          const meta = box().results.querySelectorAll(".gs-item").slice(1).map((b) => b.querySelector(".gs-meta").textContent);
          same(meta, ["1 free now · 1 on the way · in at least 2 decks", "3 owned · in decks not tracked",
            "Creature — Elf Druid · in 1 deck · 0 free now", "Instant · in no decks · 0 free now",
            "Aura · deck check incomplete · 0 free now",
            "Basic Land — Forest · in decks not tracked", "Sorcery", "Enchantment · in 1 deck"]);
        ''')

    def test_collection_see_all_goes_to_the_collection_search(self):
        self.run_js(r'''
          start("matt"); box().input.focus(); await type("sol");
          const data = structuredClone(ANSWER);
          data.q = "sol"; data.groups[1].more = true; data.groups[1].total = 9; data.groups[1].space = "home";
          await answer(data);
          const link = box().results.querySelectorAll(".gs-all")[1];
          assert.equal(link.getAttribute("href"), "#/collection?q=sol");
          assert.equal(link.textContent, "See all in Collection");   // its search matches rules text too: no count
        ''')

    def test_nothing_found_and_an_error_say_so(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("zzz");
          await answer({ q: "zzz", groups: [{ id: "cards", label: "Other cards", items: [], total: 0, more: false }] });
          assert(box().results.textContent.includes("Nothing matches “zzz”."));
          await type("x"); pending.at(-1);
          const failing = pending.length - 1;
          pending[failing] = null;
          api = async () => { throw new ApiError(503, "Deck Lab's database can't be reached."); };
          await type("y");
          assert(box().results.textContent.includes("database can't be reached"));
        ''')

    def test_unavailable_cards_leave_deck_links_first_and_can_retry(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("elv");
          const unavailable = { ...ANSWER.groups[2], items: [], more: false, total: 0,
            error: "Card data is still loading.", retry: true };
          await answer({ q: "elv", groups: [ANSWER.groups[0], unavailable] });
          const deck = box().results.querySelector(".gs-item");
          assert.equal(deck.getAttribute("href"), "#/deck?id=user2%2Fcasual%2Fr-elves&v=target");
          assert(box().status.textContent.includes("Unavailable: Card catalogue."));
          box().input.fire("keydown", { key: "ArrowDown" });
          assert.equal(document.activeElement, deck);
          const retry = box().results.querySelector(".gs-cards").querySelector("button");
          assert.equal(retry.textContent, "Retry card search");
          retry.click(); flushTimers(); await flush();
          assert.equal(document.activeElement, box().input);
          same(searches, ["/api/search?q=elv", "/api/search?q=elv"]);
          await answer();
          assert.equal(box().results.querySelectorAll(".gs-card").length, 2);
          assert(!box().status.textContent.includes("Unavailable"));
        ''')

    def test_new_query_removes_previous_targets_and_cancels_pending_browse(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("elv"); await answer();
          const oldPick = box().results.querySelector(".gs-item");
          let followed = 0; oldPick.addEventListener("click", () => { followed += 1; });
          box().results.querySelectorAll(".gs-all").at(-1).click();
          box().input.value = "dragon"; box().input.fire("input");
          assert.equal(oldPick.isConnected, false);
          assert.equal(box().results.hidden, true);
          box().form.fire("submit");                         // during debounce
          flushTimers(); await flush();
          assert.equal(searches.at(-1), "/api/search?q=dragon");
          box().form.fire("submit");                         // waiting for dragon
          assert.equal(box().results.querySelector(".gs-pick"), null);
          assert.equal(followed, 0);
          await answer({ q: "elv", groups: [ANSWER.groups[2]] }, 1);
          assert.equal(viewed.length, 0);                    // previous browse response arrived late
          const data = structuredClone(ANSWER);
          data.q = "dragon"; data.groups[0].items[0].title = "Dragons";
          data.groups[2].total = 50; data.groups[2].capped = false;
          await answer(data);
          const updated = box().results.querySelector(".gs-item");
          assert(updated.textContent.includes("Dragons"));
          assert.equal(box().results.querySelectorAll(".gs-all").at(-1).textContent, "See all 50");
          updated.addEventListener("click", () => { followed += 1; });
          box().form.fire("submit"); assert.equal(followed, 1);
        ''')

    def test_dismissed_search_stays_closed_on_success_or_error_and_can_retry(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("elv");
          assert(box().input.fire("keydown", { key: "Escape" }).defaultPrevented);
          await answer();
          assert(box().results.hidden);
          box().input.fire("keydown", { key: "ArrowDown" });
          assert(!box().results.hidden);
          document.fire("focusin", { target: byId("avatar-button") });
          assert(box().results.hidden);

          let fail;
          api = () => new Promise((_resolve, reject) => { fail = reject; });
          box().input.focus(); await type("elv");
          document.fire("click", { target: main });
          fail(new Error("Temporary search failure")); await flush();
          assert(box().results.hidden && box().status.hidden);
          box().input.focus();
          const retry = box().results.querySelector("button");
          assert.equal(retry.textContent, "Try again");
          assert(!box().results.hidden);
          let retried;
          api = async path => { retried = path; return ANSWER; };
          retry.click();
          document.fire("click", { target: retry, composedPath: () => [retry, box().results, box().root, document] });
          flushTimers(); await flush();
          assert.equal(retried, "/api/search?q=elv");
          assert(!box().results.hidden && box().results.querySelector(".gs-card"));
          assert.equal(document.activeElement, box().input);
          const viewer = el("dialog", { class: "viewer" }, el("button"));
          document.body.append(viewer);
          for (const type of ["focusin", "click"]) document.fire(type, { target: viewer.querySelector("button") });
          assert(!box().results.hidden, "The card that opened its viewer must be able to receive focus back");
        ''')

    def test_older_text_and_another_persons_answers_are_dropped(self):
        self.run_js(r'''
          start(); box().input.focus();
          await type("el"); await type("elv");
          assert.equal(pending.length, 2);
          await answer(ANSWER, 0);                      // the answer to "el" arrives after "elv" was typed
          assert.equal(box().results.querySelectorAll("h3").length, 0);
          await answer(ANSWER, 1);
          assert.equal(box().results.querySelectorAll("h3").length, 3);
          await type("elf");
          as("user1"); drawShell();                     // another person chose before the answer came
          assert.equal(box().input.value, "");
          await answer(ANSWER, 2);
          assert.equal(box().results.querySelectorAll("h3").length, 0);
        ''')

    def test_slash_focuses_the_search_but_not_in_the_editor_or_a_field(self):
        self.run_js(r'''
          start();
          let event = document.fire("keydown", { key: "/", target: main });
          assert(event.defaultPrevented); assert.equal(document.activeElement, box().input);
          assert.equal(box().input.getAttribute("aria-keyshortcuts"), "/");
          document.activeElement = null;
          const field = el("input"); main.append(field);
          assert(!document.fire("keydown", { key: "/", target: field }).defaultPrevented);
          assert(!document.fire("keydown", { key: "/", target: main, ctrlKey: true }).defaultPrevented);
          location.hash = "#/edit?id=casual%2Fa"; syncShell("edit");
          assert.equal(box().input.getAttribute("aria-keyshortcuts"), null);
          event = { key: "/", target: main, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
          gsSlash(event);
          assert(!event.defaultPrevented); assert.notEqual(document.activeElement, box().input);
          location.hash = "#/library"; syncShell("library");
          setKeyboardCharactersEnabled(false);
          event = { key: "/", target: main, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
          gsSlash(event);
          assert(!event.defaultPrevented);
        ''')

    def test_keys_move_through_results_and_escape_closes_them(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("elv"); await answer();
          const picks = box().results.querySelectorAll(".gs-pick");
          box().input.fire("keydown", { key: "ArrowDown", preventDefault() {} });
          assert.equal(document.activeElement, picks[0]);
          box().results.fire("keydown", { key: "ArrowDown", preventDefault() {} });
          assert.equal(document.activeElement, picks[1]);
          box().results.fire("keydown", { key: "ArrowUp", preventDefault() {} });
          box().results.fire("keydown", { key: "ArrowUp", preventDefault() {} });
          assert.equal(document.activeElement, box().input);
          box().input.fire("keydown", { key: "Escape", preventDefault() {} });
          assert.equal(box().results.hidden, true);
          box().input.fire("keydown", { key: "ArrowDown" });
          assert.equal(document.activeElement, picks[0]);
          box().results.fire("keydown", { key: "Escape" });
          assert.equal(document.activeElement, box().input);
          assert.equal(box().results.hidden, true);
          let followed = 0; picks[0].addEventListener("click", () => { followed += 1; });
          box().form.fire("submit", { preventDefault() {} });
          assert.equal(followed, 1);
        ''')

    def test_a_phone_gets_the_search_in_a_sheet(self):
        self.run_js(r'''
          start();
          window.matchMedia(GS_FIELD_QUERY).matches = false;   // a phone
          document.fire("keydown", { key: "/", target: main });
          assert(gsSheet && !gsSheet.closed);
          const input = gsSheet.box.input;
          assert.equal(document.activeElement, input);
          input.value = "elv"; input.fire("input"); flushTimers(); await flush();
          await answer();
          assert.equal(gsSheet.box.results.hidden, false);
          assert.equal(gsSheet.box.results.querySelectorAll("h3").length, 3);
          gsSheet.close();
          assert.equal(gsSheet, null);
        ''')

    def test_navigation_and_away_lock_discard_old_search_results(self):
        self.run_js(r'''
          start();
          await type("elv"); await answer();
          box().input.focus(); assert(!box().results.hidden);
          closeAllSheets();
          assert(box().results.hidden);
          assert(!box().results.querySelector(".gs-item"));
          box().input.focus(); flushTimers(); await flush();
          assert.equal(searches.length, 2);
          await answer();
          const sheet = openGlobalSearchSheet();
          sheet.box.input.value = "elv";
          sheet.box.input.fire("input"); flushTimers(); await flush(); await answer();
          assert(sheet.box.results.querySelector(".gs-item"));
          closeAllSheets();
          assert.equal(gsSheet, null);
          assert(!sheet.dialog.isConnected);
          hideShell();
          assert.equal(box().input.value, "");
          assert(!box().results.querySelector(".gs-item"));
        ''')

    def test_catalogue_browse_ignores_repeat_and_yields_to_an_individual_card(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("elv"); await answer();
          const browse = box().results.querySelectorAll(".gs-all").at(-1);
          browse.focus(); browse.click(); browse.click(); await flush();
          assert.equal(searches.length, 2);
          assert.equal(browse.getAttribute("aria-busy"), "true");
          box().results.querySelector(".gs-card").click();
          assert.equal(inspections.at(-1).card.name, "Llanowar Elves");
          assert.equal(browse.getAttribute("aria-busy"), null);
          await answer({q: "elv", groups: [{id: "cards", items: [{card: MYSTIC}]}]});
          assert.equal(viewed.length, 0);
        ''')

    def test_composition_waits_for_confirmation_and_cancels_the_previous_read(self):
        self.run_js(r'''
          start(); box().input.focus();
          let previous, requests = 0;
          api = async (path, options) => {
            if (!path.startsWith("/api/search")) return realApi(path);
            assert.equal(options.wakeHop, false);
            if (++requests === 1) {
              previous = options.signal;
              return new Promise(() => {});
            }
            return {q: box().input.value, groups: []};
          };
          await type("elv");
          assert.equal(previous, box().request?.signal);
          box().input.fire("compositionstart");
          assert(previous.aborted);
          box().input.value = "ド"; box().input.fire("input", {isComposing: true});
          const navigation = box().input.fire("keydown", {key: "ArrowDown", isComposing: true});
          assert(!navigation.defaultPrevented);
          flushTimers(); await flush(); assert.equal(requests, 1);
          box().input.value = "ドラゴン"; box().input.fire("compositionend");
          box().input.fire("input"); flushTimers(); await flush(); assert.equal(requests, 2);
        ''')

    def test_incomplete_response_is_retryable_and_cached_counts_are_marked(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("elv");
          await answer({q: "elv", groups: [{id: "cards"}]});
          assert.equal(box().results.querySelector("button").textContent, "Try again");
          await type("elv"); await answer({...ANSWER, inventory_stale: "Database is unavailable"});
          assert(box().results.textContent.includes("Last recorded collection counts"));
          assert(!box().results.textContent.includes("free now"));
        ''')

    def test_free_counts_label_provisional_reservations_in_both_card_groups(self):
        self.run_js(r'''
          start(); box().input.focus(); await type("elv");
          const found = structuredClone(ANSWER);
          for (const group of found.groups.filter(group => group.id !== "decks")) {
            Object.assign(group.items[0], {free: 1, free_estimated: true});
          }
          await answer(found);
          const results = box().results.querySelectorAll(".gs-card");
          assert.equal(results.length, 2);
          for (const card of results) {
            assert(card.textContent.includes("1 estimated free"), card.textContent);
            assert(!card.textContent.includes("free now"));
          }
        ''')

    def test_the_who_are_you_screen_hides_it(self):
        self.run_js(r'''
          start(); hideShell();
          assert.equal(byId("global-search").hidden, true);
          assert(!document.fire("keydown", { key: "/", target: main }).defaultPrevented);
        ''')


if __name__ == "__main__":
    unittest.main()
