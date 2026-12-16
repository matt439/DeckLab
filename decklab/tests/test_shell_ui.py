"""The app shell (decklab/UI-REVIEW.md 2.2, WP4): the routes table, the top bar's navigation and the phone's tab
bar for each kind of profile, the avatar menu ("This is my device", Settings for admins), crumbs, the page head's
More menu, the Settings page and the card-data footer.

Loads every page script in its real order into the event/DOM double (fixtures/workspace_ui_runner.js), with the
API stubbed: no browser, server, database write or Forge run.
"""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB

SETUP = r"""
  editor = null;
  // The shell's fixed parts in index.html.
  for (const [tag, id] of [["nav", "main-nav"], ["nav", "tabbar"], ["div", "more-list"], ["span", "avatar-initial"],
      ["button", "avatar-button"], ["div", "avatar-menu"], ["span", "menu-name"], ["button", "my-device"],
      ["button", "menu-reload"], ["button", "menu-logout"], ["button", "switch-profile"],
      ["span", "profile-name"], ["span", "signed-in"], ["div", "topbar-actions"],
      ["a", "topbar-back"], ["span", "topbar-back-label"], ["span", "topbar-title"], ["header", "topbar"],
      ["div", "admin-sep"], ["a", "menu-settings"], ["p", "toast"], ["p", "footer-data"]]) {
    document.body.append(el(tag, { id }));
  }
  document.body.append(el("a", { class: "skip" }));
  setUpDialog = () => {}; setUpPeek = () => {}; startVersionMonitor = () => {};
  // Recovery polling is outside shell scenarios; its real functions have their own promise/owner tests.
  if (typeof pollRunRecovery === "function") pollRunRecovery = () => {};
  const store = (data = {}) => ({ getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); },
    removeItem: (k) => { delete data[k]; }, data });
  window.localStorage = store(); window.sessionStorage = store();
  const PROFILES = [
    { id: "matt", name: "Matt", plays_as: "user", role: "admin", space: "home" },
    { id: "user1", name: "User1", plays_as: "wife", role: "member", space: "home" },
    { id: "user2", name: "User2", role: "member", space: "user2" }];
  const MAY = {
    matt: { admin: true, spaces: ["home"], see_accessories: true, see_inventory: null },
    user1: { admin: false, spaces: [], audit_spaces: ["home"], see_accessories: true, see_inventory: ["home"] },
    user2: { admin: false, spaces: ["user2"], see_accessories: false, see_inventory: ["user2"] },
  };
  state.profiles = PROFILES;
  function as(id, remote = true) {
    state.profile = PROFILES.find((p) => p.id === id);
    state.may = MAY[id];
    state.remote = remote;
    clear(main);
  }
  async function flush(n = 40) { for (let i = 0; i < n; i++) await Promise.resolve(); }
  const labels = (root) => root.querySelectorAll("[data-route]").map((a) => a.querySelector("span").textContent);
  const current = () => document.querySelectorAll("[aria-current]").map((a) => a.getAttribute("data-route"));
  api = async (path) => {
    if (path === "/api/status") return { pending_deliveries: 2 };
    if (path === "/api/shopping") return { orders: [{ components: [{ status: "pending" }] },
      { components: [{ status: "received" }, { status: "pending" }] }, { components: [{ status: "received" }] }] };
    if (path.endsWith("/settings")) return { theme: "system" };
    if (path === "/api/decks") return { warnings: [], halves: [], decks: [] };
    if (path === "/api/simulations") return { mode: "admins", may_start: true, may_edit: true, max_workers: 8, workers: null };
    throw new Error("unexpected " + path);
  };
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class ShellUiTests(unittest.TestCase):
    def run_js(self, scenario):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + scenario, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_reload_is_available_to_members_from_the_avatar_menu(self):
        self.run_js("""
          let reloads = 0;
          reloadDeckLab = () => { reloads += 1; };
          as("user1", false);
          setUpShell(); drawShell();
          assert.equal(byId("menu-reload").hidden, false);
          byId("menu-reload").fire("click");
          assert.equal(reloads, 1);
        """)

    def test_home_logout_ends_the_visit_and_reopens_at_the_chooser(self):
        self.run_js("""
          const otherRead = api;
          api = async path => path === "/api/profiles" ? {profiles: PROFILES}
            : path === "/api/me" ? {remote: false, profile: state.profile?.id} : otherRead(path);
          let reloads = 0;
          location.reload = () => { reloads++; };
          history.replaceState = (state, title, url) => {
            if (!url) return;
            const dest = new URL(url, location.href);
            location.href = dest.href; location.search = dest.search; location.hash = dest.hash;
          };
          location.href = "http://localhost/?theme=dark&profile=matt#/audit";
          location.search = "?theme=dark&profile=matt"; location.hash = "#/audit";
          await start(); await flush();
          assert.equal(state.profile.id, "matt");
          toggleMyDevice(); local.set("draft.matt", "private draft");
          assert.equal(byId("menu-logout").textContent, "Log out");
          const canLeave = leaveEditor; leaveEditor = async () => false;
          byId("menu-logout").click(); await flush();
          assert.equal(reloads, 0); assert.equal(session.get("profile"), "matt");
          assert.equal(myDeviceId(), "matt");
          leaveEditor = canLeave;
          byId("menu-logout").click(); await flush();
          assert.equal(reloads, 1); assert.equal(session.get("profile"), null);
          assert.equal(myDeviceId(), null); assert.equal(local.get("draft.matt"), "private draft");
          assert.equal(location.href, "http://localhost/?theme=dark#/library");
          state.profile = null; await start(); await flush();
          assert(main.textContent.includes("Who are you?"));
        """)

    def test_guest_logout_keeps_the_device_owners_preference(self):
        self.run_js("""
          as("user1", false); local.set("myDevice", "matt"); session.set("profile", "user1");
          location.reload = () => {};
          await logOut();
          assert.equal(myDeviceId(), "matt");
          state.profile = null;
          const otherRead = api;
          api = async path => path === "/api/profiles" ? {profiles: PROFILES}
            : path === "/api/me" ? {remote: false, profile: null} : otherRead(path);
          session.set("hiddenAt", String(Date.now() - 60 * 60 * 1000));
          await start(); await flush();
          assert(main.textContent.includes("Who are you?"));
          await chooseProfile(PROFILES[1]);
          assert.equal(session.get("profile"), "user1");
        """)

    def test_tunnel_logout_opens_access_and_revalidates_a_restored_page(self):
        self.run_js("""
          const otherRead = api;
          api = async path => path === "/api/profiles" ? {profiles: PROFILES}
            : path === "/api/me" ? {remote: true, profile: "user2", may: MAY.user2} : otherRead(path);
          let logoutUrl = null, reloads = 0;
          location.replace = url => { logoutUrl = url; };
          location.reload = () => { reloads++; };
          await start(); await flush();
          assert.equal(byId("menu-logout").textContent, "Log out of Cloudflare Access");
          assert.equal(session.get("profile"), "user2");
          byId("menu-logout").click(); await flush();
          assert.equal(logoutUrl, "/cdn-cgi/access/logout");
          assert.equal(session.get("profile"), null);
          window.fire("pageshow", {persisted: true});
          assert.equal(reloads, 1);
        """)

    def test_keyboard_shortcuts_are_offered_only_with_a_mouse_or_trackpad(self):
        self.run_js("""
          document.body.append(el("button", { id: "menu-shortcuts" }));
          const fine = window.matchMedia("(any-pointer: fine)");
          fine.matches = false;                         // a phone: touch only
          as("matt", false);
          setUpShell(); drawShell();
          assert.equal(byId("menu-shortcuts").hidden, true);
          fine.matches = true; fine.fire("change");     // a trackpad keyboard plugged into an iPad
          assert.equal(byId("menu-shortcuts").hidden, false);
          fine.matches = false; fine.fire("change");
          assert.equal(byId("menu-shortcuts").hidden, true);
        """)

    def test_an_open_dialog_holds_the_page_still_both_ways(self):
        css = (WEB / "base.css").read_text(encoding="utf-8")
        self.assertIn(":root:has(dialog[open]) { overflow: hidden; }", css)
        self.assertIn("dialog[open] { overscroll-behavior: contain; }", css)

    def test_one_name_per_page_from_the_routes_table(self):
        self.run_js("""
          const names = Object.fromEntries(ROUTES.map((r) => [r.path, r.label]));
          same(names, { library: "Decks", collection: "Collection", audit: "Scan", shopping: "Shopping",
            assembly: "Pack decks", tokens: "Tokens", accessories: "Sleeves & boxes",
            activity: "Changes & undo", help: "Help", visibility: "Who sees what",
            settings: "Administration", deck: "Deck", "box-review": "Review box", edit: "Edit deck",
            new: "New deck", history: "History", compare: "Compare decks", variant: "Test of a change", receipt: "Receive delivery",
            matchup: "Matchup", "forge-pods": "Simulate a four-player pod" });
          location.hash = "#/wishlist";
          assert.equal(parseHash().path, "shopping"); assert.equal(parseHash().alias, true);
          assert.equal(parseHash().params.get("tab"), "want");
          for (const r of ROUTES) assert(r.nav || r.parent, r.path);
          // A child page sits under its parent's place in the nav.
          assert.equal(routeSection("deck").path, "library");
          assert.equal(routeSection("box-review").path, "library");
          assert.equal(routeSection("history").path, "library");
          assert.equal(routeSection("receipt").path, "shopping");
          for (const path of ["assembly", "tokens", "accessories"]) assert.equal(routeSection(path).path, "collection");
          assert.equal(routeSection("matchup").path, "library");
          assert.equal(routeSection("forge-pods").path, "library");
          assert.equal(routeSection("nowhere").path, "library");
          // Old hub links land in Decks or the linked deck. Specific results keep their address.
          for (const old of ["matchups", "testing", "simulate"]) {
            location.hash = `#/${old}?view=rankings`;
            const parsed = parseHash();
            assert.equal(parsed.path, "library"); assert.equal(parsed.alias, true);
            assert.equal(parsed.params.toString(), "");
            location.hash = `#/${old}?a=user2%2Fcasual%2Ftest&av=owned`;
            assert.equal(parseHash().path, "deck");
            assert.equal(parseHash().params.get("id"), "user2/casual/test");
            assert.equal(parseHash().params.get("tab"), "analysis");
          }
          location.hash = "#/forge-pods?deck=user2%2Fcommander%2Fone&v=owned";
          assert.equal(parseHash().path, "deck"); assert.equal(parseHash().params.get("part"), "pod");
          location.hash = "#/forge-pods"; assert.equal(parseHash().path, "library");
          for (const hash of ["#/matchup?key=old", "#/forge-pods?key=old", "#/variant?test=old"]) {
            location.hash = hash;
            assert.equal(parseHash().alias, false);
          }
          // The lists' names (decision 2), for every page.
          same(LIST_NAME, { target: "Planned list", owned: "Alternative list" });
          assert.equal(listName("owned"), "Alternative list");
          assert.equal(listName("target", true), "planned list");
          assert.equal(listName("anything"), "Planned list");
          setTitle("Gruul Ramp");
          assert.equal(document.title, "Gruul Ramp – Deck Lab");
          assert.equal(document.getElementById("topbar-title").textContent, "Gruul Ramp");
        """)

    def test_the_nav_and_tab_bar_follow_who_is_looking(self):
        self.run_js("""
          as("matt", false);
          location.hash = "#/library";
          drawShell(); await flush();
          const nav = document.getElementById("main-nav"), bar = document.getElementById("tabbar");
          const destinations = ["Changes & undo", "Help"];
          same(labels(nav), ["Decks", "Collection", "Scan", "Shopping", ...destinations]);
          same(labels(bar), ["Decks", "Collection", "Scan", "Shopping"]);
          assert(bar.textContent.includes("More"));
          // Account items (Who sees what, Administration) stay in the Avatar menu rather than duplicating in phone More.
          same(labels(document.getElementById("more-list")), destinations);
          assert.equal(byId("more-list").querySelectorAll("section").length, 0);
          assert.equal(nav.querySelectorAll("[role=group]").length, 0);
          assert(document.body.classList.contains("has-shell"));
          // Child task routes mark body[data-task-route="1"] so phone CSS hides the bottom tabbar.
          syncShell("assembly"); assert.equal(document.body.getAttribute("data-task-route"), "1");
          syncShell("edit"); assert.equal(document.body.getAttribute("data-task-route"), "1");
          syncShell("receipt"); assert.equal(document.body.getAttribute("data-task-route"), "1");
          syncShell("library"); assert.equal(document.body.getAttribute("data-task-route"), null);
          // The deliveries waiting: orders with a part still pending.
          const badge = nav.querySelector("[data-deliveries]");
          assert.equal(badge.hidden, false);
          assert.equal(badge.textContent, "2");
          // The badge is aria-hidden; its words are in the link's name, which starts with the visible word.
          assert.equal(badge.getAttribute("aria-hidden"), "true");
          assert.equal(badge.getAttribute("aria-label"), null);
          assert.equal(badge.closest("a").getAttribute("aria-label"), "Shopping, 2 deliveries waiting");
          assert.equal(bar.querySelector("[data-deliveries]").closest("a").getAttribute("aria-label"), "Shopping, 2 deliveries waiting");
          // Administration is an admin's.
          assert.equal(document.getElementById("menu-settings").hidden, false);
          assert.equal(document.getElementById("avatar-initial").textContent, "M");

          // A page marks its section in the top bar and the phone tabs.
          syncShell("audit");
          same(current(), ["audit", "audit"]);
          syncShell("deck");
          assert(current().every((path) => path === "library") && current().length >= 2);
          for (const path of ["assembly", "tokens", "accessories"]) {
            syncShell(path);
            assert(current().every((route) => route === "collection") && current().length >= 2);
            assert(!bar.querySelector(".tab-more").classList.contains("is-current"));
          }
          for (const path of ["help", "activity"]) {
            syncShell(path);
            assert(current().every((route) => route === path) && current().length === 2);
            assert(nav.querySelector(".nav-more").classList.contains("is-current"));
            assert(bar.querySelector(".tab-more").classList.contains("is-current"));
          }
          syncShell("library");
          assert(!nav.querySelector(".nav-more").classList.contains("is-current"));

          // A second household participant can open Scan without collection editing.
          as("user1");
          drawShell(); await flush();
          assert.equal(document.getElementById("menu-settings").hidden, true);
          same(labels(document.getElementById("more-list")), destinations);
          assert(labels(nav).includes("Shopping"));
          assert(labels(nav).includes("Scan") && labels(bar).includes("Scan"));
          // User2 (his own space) keeps Changes & undo and Help in More.
          as("user2");
          state.may = { ...state.may, see_inventory: ["home", "user2"], see_home_records: false };
          const reads = [], read = api;
          api = (path) => { reads.push(path); return read(path); };
          drawShell(); await flush();
          same(labels(nav), ["Decks", "Collection", "Scan", "Shopping", ...destinations]);
          same(labels(document.getElementById("more-list")), destinations);
          same(labels(bar), ["Decks", "Collection", "Scan", "Shopping"]);
          assert.equal(nav.querySelector("[data-deliveries]"), null);
          assert(!reads.includes("/api/shopping"), "Public collection access does not open home deliveries");
          assert(!reads.includes("/api/status"), "Non-home space does not poll home delivery badge");
          assert.equal(document.getElementById("my-device").hidden, true);       // over the tunnel: the login is him
          hideShell();
          assert.equal(document.getElementById("main-nav").hidden, true);
          assert.equal(document.getElementById("tabbar").hidden, true);
          assert(!document.body.classList.contains("has-shell"));
        """)

    def test_more_indicates_active_simulations(self):
        self.run_js("""
          document.body.append(el("div", { id: "shell-status" }));
          as("matt");
          location.hash = "#/library";
          drawShell(); await flush();
          const tab = byId("tabbar").querySelector(".tab-more");
          assert(tab && !tab.classList.contains("has-run"));
          noteRuns([{ status: "running", sides: [{ title: "A" }, { title: "B" }], done: 3, games: 10 }]);
          assert(tab.classList.contains("has-run"));
          assert.equal(tab.getAttribute("aria-label"), "More destinations, simulations active");
          const activity = byId("more-list").querySelector("[data-run-activity]");
          assert(!activity.hidden); activity.click();
          assert(byId("run-details").textContent.includes("A vs B"));
          noteRuns([]);
          assert(activity.hidden);
          assert(!tab.classList.contains("has-run"));
          assert.equal(tab.getAttribute("aria-label"), "More destinations");
          stopRunsPill();
        """)

    def test_this_is_my_device_skips_who_and_the_away_timeout(self):
        self.run_js("""
          as("matt", false);
          drawShell(); await flush();
          assert.equal(isMyDevice(), false);
          toggleMyDevice();
          assert.equal(local.get("myDevice"), "matt");
          assert.equal(document.getElementById("my-device").getAttribute("aria-pressed"), "true");
          // Away for an hour: still Matt.
          session.set("hiddenAt", String(Date.now() - 60 * 60 * 1000));
          backFromAway();
          assert.equal(state.profile.id, "matt");
          // Opening Deck Lab again: no "Who are you?".
          state.profile = null; session.remove("profile");
          api = async (path) => {
            if (path === "/api/profiles") return { profiles: PROFILES };
            if (path === "/api/me") return { profile: null, name: null, remote: false, may: MAY.matt };
            if (path.endsWith("/settings")) return { theme: "system" };
            if (path === "/api/decks") return { warnings: [], halves: [], decks: [] };
            if (path === "/api/status") return { pending_deliveries: 0 };
            if (path === "/api/shopping") return { orders: [] };
            throw new Error("unexpected " + path);
          };
          await start(); await flush();
          assert.equal(state.profile.id, "matt");
          assert(!main.textContent.includes("Who are you?"));
          // Turned off: the shared iPad asks again after a while away.
          toggleMyDevice();
          assert.equal(local.get("myDevice"), null);
          session.set("hiddenAt", String(Date.now() - 60 * 60 * 1000));
          backFromAway(); await flush();
          assert.equal(state.profile, null);
          assert(main.textContent.includes("Who are you?"));
          // Someone else's device: User1 choosing on Matt's device doesn't make it hers.
          local.set("myDevice", "matt");
          await chooseProfile(PROFILES[1]); await flush();
          assert.equal(isMyDevice(), false);
        """)

    def test_crumbs_page_heads_and_menus(self):
        self.run_js("""
          as("matt", false);
          location.hash = "#/receipt?order=x";
          let chosen = 0;
          const head = pageHead({ crumb: ["#/shopping", "Shopping"], title: "Receive delivery", description: "MTGMate",
            primary: el("button", { class: "btn btn-primary", text: "Preview" }),
            more: [{ label: "Print", onclick: () => { chosen += 1; } }, "sep", { label: "Shopping", href: "#/shopping" }, null] });
          main.append(...head.filter(Boolean));
          same(state.crumb, { href: "#/shopping", label: "Shopping" });
          assert.equal(main.querySelector(".crumbs").textContent, "Shopping");
          assert(main.querySelector(".crumbs").querySelector(".ui-icon"));
          assert.equal(main.querySelector("h1").textContent, "Receive delivery");
          // The phone's top bar shows the same way back.
          const back = document.getElementById("topbar-back");
          assert.equal(back.hidden, false);
          assert.equal(back.getAttribute("href"), "#/shopping");
          assert.equal(document.getElementById("topbar-back-label").textContent, "Shopping");
          // One primary, the rest under More: it opens, closes on Esc, and a choice runs and closes it.
          const button = main.querySelector(".menu-button"), menu = main.querySelector(".menu");
          assert.equal(button.getAttribute("aria-haspopup"), "menu");
          assert.equal(menu.hidden, true);
          button.click();
          assert.equal(menu.hidden, false);
          assert.equal(button.getAttribute("aria-expanded"), "true");
          assert.equal(menu.querySelectorAll("[role=menuitem]").length, 2);
          menu.fire("keydown", { key: "Escape" });
          assert.equal(menu.hidden, true);
          assert.equal(button.getAttribute("aria-expanded"), "false");
          button.click();
          menu.querySelector("button").click();
          assert.equal(chosen, 1);
          assert.equal(menu.hidden, true);
          // A click elsewhere closes it, even on something that opens a dialog (a card row opening the viewer
          // has aria-haspopup); a click on its own button is left to the button.
          button.click();
          document.fire("click", { target: button });
          assert.equal(menu.hidden, false);
          const row = el("button", { "aria-haspopup": "dialog" });
          main.append(row);
          document.fire("click", { target: row });
          assert.equal(menu.hidden, true);
          assert.equal(button.getAttribute("aria-expanded"), "false");
          // A child page without a crumb of its own goes back to its parent route; a top page has the logo.
          state.crumb = null; location.hash = "#/matchup?key=k"; syncShellBack();
          assert.equal(back.hidden, true);   // the result supplies its own deck crumb once loaded
          location.hash = "#/collection"; syncShellBack();
          assert.equal(back.hidden, true);
        """)

    def test_a_menu_item_the_stylesheet_hides_takes_no_focus(self):
        # This DOM double gives hidden items no client rects, like the browser.
        self.run_js("""
          as("matt", false);
          location.hash = "#/library";
          drawShell(); await flush();
          const nav = document.getElementById("main-nav");
          const button = nav.querySelector(".nav-more"), menu = document.getElementById("nav-more-menu");
          const items = menu.querySelectorAll("[role=menuitem]");
          for (const item of items) item.getClientRects = () => item.dataset.route === "activity" ? [] : [{}];
          const label = () => document.activeElement.textContent;
          const key = (k) => menu.fire("keydown", { key: k, target: document.activeElement });
          same(items.map((a) => a.textContent).slice(0, 2), ["Changes & undo", "Help"]);
          button.click();
          assert.equal(menu.hidden, false);
          assert.equal(label(), "Help", "opening skips a hidden first item");
          assert(key("ArrowDown").defaultPrevented);
          assert.equal(label(), "Help", "ArrowDown skips the hidden item");
          key("ArrowUp"); assert.equal(label(), "Help", "and so does ArrowUp");
          for (const item of items) item.getClientRects = () => [{}];
          key("ArrowDown"); assert.equal(label(), "Changes & undo");
          key("ArrowDown"); assert.equal(label(), "Help");
          closeMenus();

          // A hidden first item: opening focuses the first one shown, and wrapping skips the hidden one both ways.
          const hidden = (text) => { const a = el("a", { role: "menuitem", href: "#/x", text }); a.getClientRects = () => []; return a; };
          const shown = (text) => { const a = el("a", { role: "menuitem", href: "#/x", text }); a.getClientRects = () => [{}]; return a; };
          const own = el("button", { type: "button", "aria-haspopup": "menu", "aria-expanded": "false" });
          const list = el("div", { class: "menu", role: "menu", hidden: true }, hidden("One"), shown("Two"), shown("Three"), hidden("Four"));
          main.append(own, list);
          wireMenu(own, list);
          own.click();
          assert.equal(list.hidden, false);
          assert.equal(document.activeElement.textContent, "Two", "the first item shown, not the hidden first one");
          list.fire("keydown", { key: "ArrowUp", target: document.activeElement });
          assert.equal(document.activeElement.textContent, "Three", "ArrowUp wraps past hidden Four and One");
          list.fire("keydown", { key: "ArrowDown", target: document.activeElement });
          assert.equal(document.activeElement.textContent, "Two", "ArrowDown wraps past them too");
          closeMenus();
        """)

    def test_settings_are_an_admins_and_the_footer_reports_card_data_availability(self):
        self.run_js("""
          showFooter = () => {}; loadServerRestart = () => {};          // the version check is version.js's (test_version_ui)
          as("user1");
          showSettings(new URLSearchParams(), routeToken);
          assert(main.textContent.includes("Administration is for admins"));
          assert.equal(main.querySelector("#sim-mode"), null);
          as("matt", false);
          location.hash = "#/settings";
          let maintReads = 0, restartReads = 0, visitReads = 0;
          const baseApi = api;
          api = async (path, opts) => {
            if (path === "/api/settings/maintenance") maintReads++;
            if (path === "/api/server/restart") restartReads++;
            if (path.startsWith("/api/visits")) visitReads++;
            return baseApi(path, opts);
          };
          showSettings(new URLSearchParams(), routeToken); await flush();
          assert.equal(document.title, "Administration – Deck Lab");
          const sections = main.querySelector(".settings-jumps").querySelectorAll('[role="tab"]');
          same(sections.map(button => button.textContent), ["Household", "System"]);
          const shown = () => sections.filter(button => !byId(button.getAttribute("aria-controls")).hidden);
          same(shown().map(button => button.textContent), ["Household"]);
          same(sections.map(button => button.getAttribute("aria-selected")), ["true", "false"]);
          assert.equal(maintReads, 0, "System panels stay lazy until System tab opens");
          assert.equal(visitReads, 0, "Visits stays lazy until System tab opens");
          sections[1].click(); await flush();
          assert.equal(document.activeElement.id, "settings-system");
          same(shown().map(button => button.textContent), ["System"]);
          same(sections.map(button => button.getAttribute("aria-selected")), ["false", "true"]);
          assert.equal(maintReads, 1);
          assert.equal(visitReads, 1);
          showSettings(new URLSearchParams("part=postage"), routeToken);
          assert.equal(document.activeElement.id, "settings-prices");
          assert(!byId("settings-household").hidden);
          showSettings(new URLSearchParams("part=service"), routeToken);
          assert.equal(document.activeElement.id, "settings-system");
          assert(!byId("settings-system").hidden);
          assert.equal(byId("settings-pricing"), null);
          assert.equal(byId("settings-errors"), null);
          assert.equal(byId("settings-scan-diagnostics"), null);
          for (const id of ["sim-mode", "sim-workers", "build-version", "build-check", "build-checked"]) {
            assert(main.querySelector("#" + id), id);
          }
          renderSimulations({ mode: "paused", may_start: false, may_edit: true, max_workers: 8, workers: 4, why_not: "paused" });
          same(main.querySelectorAll("[data-mode]").map((b) => [b.dataset.mode, b.getAttribute("aria-pressed")]),
            [["admins", "false"], ["everyone", "false"], ["paused", "true"]]);
          assert.equal(main.querySelector("#sim-settings").hidden, false);
          // About carries the prices' date and rate. The footer surfaces unavailable card data.
          const priced = { cards: { ready: true, price_date: "2026-10-12" }, fx: { rate: 1.4237, date: "2026-10-09" } };
          renderVersionStatus(priced);
          assert.equal(document.querySelector("#footer-data").textContent, "");
          assert(main.querySelector("#settings-cards").textContent.includes("prices of 2026-10-12. 1 USD = 1.4237 AUD"));
          assert.equal(footerLine({ cards: { ready: false }, updating: true }), "Card data is downloading from Scryfall");
          assert.equal(footerLine({ cards: { ready: false }, fx: priced.fx }), "No card data yet");
          // The address works for everyone through route(), and its nav place is an admin's only.
          assert.equal(navRoutes("account", PROFILES[1], MAY.user1).length, 0);
          assert.equal(navRoutes("account", PROFILES[0], MAY.matt)[0].path, "settings");
        """)

    def test_back_closes_a_sheet_and_the_tap_that_closes_a_menu_does_nothing_else(self):
        self.run_js("""
          const log = [];
          history.state = { pos: 0 }; history.length = 1;
          history.pushState = (s) => { log.push(["push", s]); history.state = s; history.length += 1; };
          history.replaceState = (s) => { log.push(["replace", s]); history.state = s; };
          history.back = () => { log.push(["back"]); history.state = { pos: 0 }; window.fire("popstate"); };
          const backs = () => log.filter((e) => e[0] === "back").length;
          // A sheet gets an entry at the next place; Back (onto place 0) closes it, and nothing steps back again.
          let closed = 0;
          const a = openSheet("A", { onClose: () => { closed += 1; } });
          same(log, [["push", { pos: 1, sheet: 1 }]]);
          history.state = { pos: 0 }; window.fire("popstate");
          assert(a.closed); assert.equal(closed, 1);
          flushTimers(); assert.equal(backs(), 0);
          // Closed with its button: Back steps off its entry, once.
          const b = openSheet("B"); b.close(); flushTimers();
          same(log.slice(-2), [["push", { pos: 1, sheet: 2 }], ["back"]]);
          // One closed and another opened at once (the receipt's Next card): the new one takes the old entry.
          const c = openSheet("C"), d = openSheet("D");
          d.close(); const e = openSheet("E"); flushTimers();
          same(history.state, { pos: 2, sheet: 5 }); assert.equal(backs(), 1);
          // Back closes only the sheets opened after the place it lands on.
          history.state = { pos: 1, sheet: 3 }; window.fire("popstate");
          assert(e.closed && !c.closed);
          c.close(); flushTimers(); assert.equal(backs(), 2);
          // The editor's "Leave without saving?" opens while the browser moves through history: no entry.
          const n = log.length; const f = openSheet("F", { history: false }); f.close(); flushTimers();
          assert.equal(log.length, n);

          // A tap outside an open menu closes it and does nothing else on a touch screen; a mouse click goes on.
          let coarse = true;
          window.matchMedia = (q) => ({ matches: q === "(pointer: coarse)" && coarse });
          const button = el("button", { "aria-controls": "test-menu" }), menu = el("div", { id: "test-menu", role: "menu" });
          const tile = el("button");
          document.body.append(button, menu, tile);
          menu.hidden = true; wireMenu(button, menu);
          const tap = () => document.fire("click", { target: tile, stopPropagation() { this.stopped = true; } });
          button.click(); assert.equal(menu.hidden, false);
          let ev = tap();
          assert(menu.hidden && ev.defaultPrevented && ev.stopped);
          ev = tap(); assert(!ev.defaultPrevented && !ev.stopped);           // no menu open: an ordinary tap
          coarse = false; button.click(); ev = tap();
          assert(menu.hidden && !ev.defaultPrevented && !ev.stopped);
        """)

    def test_the_same_space_order_everywhere(self):
        self.run_js("""
          state.profiles = [...PROFILES, { id: "user3", name: "User3", role: "member", space: "user3" },
            { id: "anna", name: "anna", role: "member", space: "anna" }];
          same(spaceList().map((s) => s.id), ["home", "anna", "user2", "user3"]);
          same(sortSpaces([{ id: "user2", name: "User2" }, { id: "home", name: "Home" }, { id: "anna", name: "anna" }])
            .map((s) => s.id), ["home", "anna", "user2"]);
        """)


if __name__ == "__main__":
    unittest.main()
