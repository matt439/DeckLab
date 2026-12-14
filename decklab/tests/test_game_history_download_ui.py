"""Retired browser game-history downloads are absent from Help, home chooser and old #/play bookmarks."""
import unittest

from decklab.tests import test_accounts_ui as accounts


@unittest.skipUnless(accounts.NODE, "Node.js isn't installed")
class GameHistoryDownloadUiTests(unittest.TestCase):
    def run_js(self, scenario):
        accounts.AccountsUiTests.run_js(self, scenario)

    def test_retired_game_history_download_is_absent_on_chooser_help_and_play_redirect(self):
        self.run_js(r'''
          const requests = [];
          fetch = async path => { requests.push(path); throw new Error("unexpected fetch: " + path); };
          for (const [viewer, page] of [[null, "who"], ["user2", "help"], ["matt", "play"]]) {
            if (viewer) as(viewer, viewer === "matt" ? MAY.admin : MAY.user2);
            if (page === "who") { state.profile = null; state.remote = false; drawWho(); }
            if (page === "help") { location.hash = "#/help"; showTerminology(); }
            if (page === "play") {
              location.hash = "#/play?id=casual%2Ftest&action=record&history=pods";
              history.replaceState = (_state, _title, url) => { location.hash = url; };
              noteVisit = () => {};
              route();
              assert.equal(location.hash, "#/help");
              assert.equal(document.title, "Help – Deck Lab");
              assert.equal(main.querySelector(".play-form"), null);
            }
            assert.equal(button(main, "Download game history (JSON)"), null);
            assert.equal(button(main, "Download public game history (JSON)"), null);
            assert.equal(main.querySelector("#help-game-history"), null);
            if (viewer) assert(button(main, "Recover a deck draft"));
          }
          same(requests, []);
        ''')
