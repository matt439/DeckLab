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
            assert(download); download.click(); download.click(); await flush();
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
