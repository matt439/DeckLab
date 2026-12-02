"""Recovery downloads the signed-in profile's local and kept edits through the existing draft reads."""
import unittest

from decklab.tests import test_accounts_ui as accounts


@unittest.skipUnless(accounts.NODE, "Node.js isn't installed")
class DraftRecoveryUiTests(unittest.TestCase):
    def run_js(self, script):
        accounts.AccountsUiTests.run_js(self, """
          const saved = new Map();
          window.localStorage = {getItem: k => saved.get(k), setItem: (k, v) => saved.set(k, v)};
        """ + script)

    def test_recovers_the_exact_profile_list_or_new_draft_without_writing(self):
        self.run_js(r'''
          const files = [], requests = [];
          downloadJsonFile = (file, filename) => files.push([file, filename]);
          const content = n => ({v: 1, lists: {Deck: [{name: "Forest", qty: n}]},
            fields: {player: "wife"}, base: {}, prose: {notes: "Draft notes"}});
          as("user1", {...MAY.user1, spaces: [], create: []});
          location.hash = "#/help";
          for (const [mode, id, path] of [
            ["scratch", "", "/api/deck/new-draft?space=home"],
            ["target", "casual/list", "/api/deck/draft?id=casual%2Flist&version=target"],
            ["owned", "casual/list", "/api/deck/draft?id=casual%2Flist&version=owned"],
            ["copy", "pairing/cats+dogs", "/api/deck/new-draft?space=home&source=pairing%2Fcats%2Bdogs"]
          ]) {
            const isNew = ["scratch", "copy"].includes(mode);
            const ed = {profile: "user1", mode: isNew ? "new" : "edit", space: "home", from: id || null, id, version: mode};
            local.set(draftKey(ed), JSON.stringify(content(2)));
            local.set(draftKey({...ed, profile: "matt"}), JSON.stringify(content(99)));
            const key = isNew ? {space:"home", source: id || null} : {id, version: mode};
            const kept = {content: content(3), device: "iPad", saved_at: "2026-12-01"};
            api = async (url, options) => {
              same(options, {wakeHop: false}); requests.push(url);
              if (url === "/api/decks?profile=user1") return {decks: [{id:"casual/list", title:"List"}]};
              assert.equal(url, path); return {profile:"user1", available:true, ...key, draft: kept};
            };
            showTerminology();
            const previous = requests.length;
            button(main, "Recover a deck draft").click(); await flush();
            assert.equal(requests.length, previous + 1);
            const kind = main.querySelector("select"), deck = main.querySelector("input");
            kind.value = mode; kind.fire("change"); deck.value = id && "https://decklab.example.com/#/deck?id=" + encodeURIComponent(id);
            button(main, "Download draft (JSON)").click(); await flush();
            assert.equal(requests.length, previous + 2);
            const [file, name] = files[files.length - 1];
            assert.equal(name, "decklab-deck-draft.json");
            same(file.device, content(2)); same(file.kept, kept); assert.equal(file.profile, "user1");
          }
          assert.equal(files.length, 4);
        ''')

    def test_no_local_fallback_after_a_refusal_profile_switch_or_stale_page(self):
        self.run_js(r'''
          let files = 0, requests = 0, reply;
          downloadJsonFile = () => files++;
          const currentData = {profile:"user1", available: true, space:"home", source:null, draft:null};
          local.set("draft.user1.new.scratch", JSON.stringify({v:1, lists:{}, fields:{}, base:{}}));
          api = async url => url === "/api/decks?profile=user1" ? {decks:[]} : (++requests, new Promise(resolve => {reply = resolve;}));
          for (const change of [() => {state.profile = PROFILES[0];}, () => {routeToken++;},
              () => {location.hash = "#/library";}, () => clear(main)]) {
            as("user1", MAY.user1); location.hash = "#/help"; showTerminology();
            button(main, "Recover a deck draft").click(); await flush();
            const action = button(main, "Download draft (JSON)"); action.click(); action.click();
            change(); reply(currentData); await flush();
          }
          assert.equal(files, 0); assert.equal(requests, 4);
          as("user1", MAY.user1); location.hash = "#/help"; showTerminology();
          button(main, "Recover a deck draft").click(); await flush();
          api = async () => {throw new ApiError(403, "Access denied.");};
          const action = button(main, "Download draft (JSON)"); action.click(); await flush();
          assert(main.textContent.includes("Access denied.")); assert(!action.disabled);
          api = async () => ({...currentData, space: "other"});
          action.click(); await flush();
          assert(main.textContent.includes("could not be verified")); assert.equal(files, 0);
          api = async () => ({...currentData, profile:"matt"});
          action.click(); await flush(); assert(main.textContent.includes("Reopen Help")); assert.equal(files, 0);
          api = async () => ({...currentData, available:false});
          action.click(); await flush(); assert.equal(files, 1);
          state.profile = null; showTerminology(); assert(!button(main, "Recover a deck draft"));
        ''')

    def test_renamed_deck_download_keeps_each_old_address_draft_separate(self):
        self.run_js(r'''
          as("user1", MAY.user1); location.hash = "#/help";
          const old = "casual/early-name", current = "casual/new-name", files = [];
          downloadJsonFile = data => files.push(data);
          const content = id => ({v:1, lists:{}, fields:{title:id}, base:{}});
          local.set(draftKey({profile:"user1", mode:"edit", id:old, version:"target"}), JSON.stringify(content(old)));
          api = async url => url === "/api/decks?profile=user1" ? {decks:[{id:current, title:"New name"}]}
            : {profile:"user1", available:true, id:current, aliases:[old], requested_id:old, version:"target", draft:null};
          showTerminology(); button(main, "Recover a deck draft").click(); await flush();
          main.querySelector("select").value = "target"; main.querySelector("select").fire("change");
          main.querySelector("input").value = old;
          button(main, "Download draft (JSON)").click(); await flush();
          assert.equal(files.length, 1); assert.equal(files[0].id, current);
          assert.equal(files[0].device, null); same(files[0].earlier_addresses, [{id:old, device:content(old)}]);
        ''')

    def test_kept_and_old_address_records_must_match_the_recovery_choice(self):
        self.run_js(r'''
          as("user1", MAY.user1); location.hash = "#/help";
          const id = "casual/early-name", files = [];
          const draft = {v:1, lists:{}, fields:{title:"My draft"}, base:{}};
          const kept = {saved_at:"2026-12-01", device:"PC", content:draft};
          const answer = {profile:"user1", available:true, id, version:"target", draft:kept};
          downloadJsonFile = data => files.push(data);
          api = async () => ({decks:[]});
          showTerminology(); button(main, "Recover a deck draft").click(); await flush();
          const kind = main.querySelector("select"), name = main.querySelector("input");
          kind.value = "target"; kind.fire("change"); name.value = id;
          const download = button(main, "Download draft (JSON)");
          for (const bad of [
            {...answer, available:false},
            {...answer, draft:{...kept, content:"not a deck draft"}},
            {...answer, draft:{...kept, content:{...draft, lists:[]}}},
            {...answer, id:"user2/casual/new-name", requested_id:id, aliases:[id]},
            {...answer, id:"commander/new-name", requested_id:id, aliases:[id]},
            {...answer, aliases:["user2/casual/unrelated"]},
            {...answer, aliases:[null]},
            {...answer, aliases:[id]}
          ]) {
            api = async () => bad;
            download.click(); await flush();
            assert.equal(files.length, 0);
            assert(main.textContent.includes("could not be verified"));
          }
          api = async () => answer;
          download.click(); await flush();
          assert.equal(files.length, 1);
          same(files[0].kept, kept);
        ''')

    def test_original_accessory_notes_download_is_private_to_the_current_home_profile(self):
        self.run_js(r'''
          const files = [], replies = [];
          downloadJsonFile = (data, name) => files.push({data, name});
          api = path => {
            assert.equal(path, "/api/accessories/original-notes?profile=user1");
            return new Promise(resolve => replies.push(resolve));
          };
          const title = "Download accessory notes (JSON)";
          as("user2", MAY.user2); location.hash = "#/help"; showTerminology();
          assert(!button(main, title));
          as("user1", MAY.user1); showTerminology();
          const answer = {version:1, profile:"user1", notes:[{id:"box", name:"Box", notes:"My note"}]};
          button(main, title).click(); replies.shift()({...answer, notes:[]}); await flush();
          assert(main.textContent.includes("No original accessory notes")); assert.equal(files.length, 0);
          button(main, title).click(); replies.shift()({...answer, profile:"matt"}); await flush();
          assert(main.textContent.includes("Reopen Help")); assert.equal(files.length, 0);
          button(main, title).click(); replies.shift()(answer); await flush();
          same(files, [{data:answer, name:"decklab-accessory-notes.json"}]);
          button(main, title).click(); state.profile=PROFILES[0]; replies.shift()(answer); await flush();
          assert.equal(files.length, 1);
        ''')
