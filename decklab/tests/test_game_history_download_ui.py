"""Game history downloads from Help, retired bookmarks and the home chooser use the current viewer."""
import unittest

from decklab.tests import test_accounts_ui as accounts


@unittest.skipUnless(accounts.NODE, "Node.js isn't installed")
class GameHistoryDownloadUiTests(unittest.TestCase):
    def run_js(self, scenario):
        accounts.AccountsUiTests.run_js(self, scenario)

    def test_help_chooser_and_retired_bookmarks_download_only_on_click_for_current_viewer(self):
        self.run_js(r'''
          const requests = [], files = [], clicked = [], released = [];
          const payload = {version: 1, games: [], pods: [], sideboards: [], warnings: []};
          fetch = async (path, options) => {
            requests.push([path, options.method || "GET", options.headers["X-Deck-Lab-Viewer"] || null]);
            return {ok: true, headers: {get: () => null}, json: async () => payload};
          };
          globalThis.Blob = class {constructor(parts, options) {this.text = parts.join(""); this.type = options.type;}};
          URL.createObjectURL = blob => {files.push(blob); return "blob:history";};
          URL.revokeObjectURL = url => released.push(url);
          const make = document.createElement;
          document.createElement = tag => {
            const node = make(tag);
            if (tag === "a") node.click = () => {
              assert(node.isConnected);
              clicked.push([node.getAttribute("href"), node.getAttribute("download")]);
            };
            return node;
          };
          for (const [viewer, page] of [[null, "who"], ["user2", "help"], ["matt", "play"]]) {
            const n = requests.length;
            if (viewer) as(viewer, viewer === "matt" ? MAY.admin : MAY.user2);
            if (page === "who") {state.profile = null; state.remote = false; drawWho();}
            if (page === "help") {location.hash = "#/help"; showTerminology();}
            if (page === "play") {
              location.hash = "#/play?id=casual%2Ftest&action=record&history=pods";
              history.replaceState = (_state, _title, url) => {location.hash = url;};
              noteVisit = () => {};
              route();
              assert.equal(location.hash, "#/help");
              assert.equal(document.title, "Help – Deck Lab");
              assert.equal(main.querySelector(".play-form"), null);
              payload.warnings = ["Some records were unavailable."];
            }
            assert.equal(requests.length, n);
            const download = button(main, viewer ? "Download game history (JSON)" : "Download public game history (JSON)");
            assert(download && download.matches(".btn-secondary"));
            assert.equal(download.querySelector(".icon-download").getAttribute("aria-hidden"), "true");
            download.click(); download.click(); await flush();
            same(requests[n], ["/api/play/download", "GET", viewer]);
            assert.equal(requests.length, n + 1); assert.equal(files.length, n + 1);
            same(JSON.parse(files[n].text), payload); assert(files[n].type.startsWith("application/json"));
            same(clicked[n], ["blob:history", "decklab-game-history.json"]);
            assert(!document.body.querySelector("a[download]")); flushTimers();
            assert.equal(released.length, n + 1); assert(!download.disabled);
            assert(main.textContent.includes(payload.warnings.length ? "Some records could not be included" : "Download requested."));
          }
        ''')

    def test_refusals_are_retryable_and_late_replies_never_download(self):
        self.run_js(r'''
          as("user2", MAY.user2); location.hash = "#/help"; showTerminology();
          let files = 0, reply;
          globalThis.Blob = class {constructor() {files++;}};
          const action = () => button(main, "Download game history (JSON)");
          api = async () => {throw new ApiError(503, "History is unavailable.");};
          action().click(); await flush();
          assert(main.textContent.includes("History is unavailable.")); assert(!action().disabled);
          api = async () => ({});
          action().click(); await flush();
          assert(main.textContent.includes("unrecognized game history file"));
          api = () => new Promise(resolve => {reply = resolve;});
          for (const leave of [() => state.profile = PROFILES[0], () => routeToken++,
                                () => location.hash = "#/library", () => clear(main)]) {
            as("user2", MAY.user2); location.hash = "#/help"; showTerminology();
            action().click(); leave(); reply({version: 1, games: [], pods: [], sideboards: [], warnings: []});
            await flush();
          }
          assert.equal(files, 0);
        ''')

    def test_keyboard_focus_stays_available_while_one_download_is_pending(self):
        self.run_js(r'''
          as("user2", MAY.user2); location.hash = "#/help"; showTerminology();
          const action = button(main, "Download game history (JSON)");
          const next = button(main, "Recover a deck draft");
          let requests = 0, reject;
          api = () => { requests++; return new Promise((_, stop) => { reject = stop; }); };
          action.focus(); action.click(); action.click();
          assert.equal(requests, 1);
          assert.equal(action.disabled, false);
          assert.equal(action.getAttribute("aria-disabled"), "true");
          assert.equal(document.activeElement, action);
          assert(action.parentNode.querySelector('[role="status"]').textContent.startsWith("Reading game history"));
          next.focus(); reject(new Error("The connection was interrupted.")); await flush();
          assert.equal(document.activeElement, next);
          assert.equal(action.getAttribute("aria-disabled"), null);
          assert(main.textContent.includes("The connection was interrupted."));
          action.click(); assert.equal(requests, 2);
          reject(new Error("Still unavailable.")); await flush();
        ''')

    def test_only_the_current_download_view_can_follow_the_wake_gate(self):
        self.run_js(r'''
          const origin = "http://192.0.2.1:8642", gate = "http://192.0.2.2:8650";
          const assigned = [], requested = [];
          let failDownload, releaseGate;
          Object.assign(location, { origin, pathname: "/", assign: url => assigned.push(url) });
          window.localStorage = { getItem: key => key === STORE + "wakeGate" ? gate : null };
          fetch = path => {
            requested.push(path);
            if (path === "/api/play/download") return new Promise((_, reject) => { failDownload = reject; });
            if (path !== gate + "/__status") throw new Error("Unexpected request: " + path);
            return new Promise(resolve => { releaseGate = () => resolve({ ok: true, json: async () => ({ pc: origin }) }); });
          };
          const help = () => {
            as("matt", MAY.admin); location.hash = "#/help"; showTerminology();
            return button(main, "Download game history (JSON)");
          };
          help().click(); location.hash = "#/library";
          failDownload(new TypeError("Network lost")); await flush();
          same(requested, ["/api/play/download"]); same(assigned, []);
          help().click(); failDownload(new TypeError("Network lost")); await flush();
          assert.equal(requested.at(-1), gate + "/__status");
          state.profile = PROFILES[1]; releaseGate(); await flush();
          same(assigned, []);
          help().click(); failDownload(new TypeError("Network lost")); await flush();
          releaseGate(); await flush();
          same(assigned, [gate + "/#/help"]);
        ''')
