"""New feature routes through real loopback HTTP, over a temporary repository.

Mutation handlers are mocked: even valid receipt requests never touch user
data. Collection and assembly reads use the sandbox's real inventory and cards.
"""
from contextlib import ExitStack
import json
from unittest import mock

from decklab.lib import config, pool
from decklab.lib.api import card_combos, card_details, precons
from decklab.lib.api import deck_cuts, edhrec
from decklab.lib.api import bracket_fixes
from decklab.lib.api import forge_pods
from decklab.lib.api import (accessories, activity, activity_undo, assembly, assembly_checklist, assembly_completion, collection, compare, comparison_lists, cover, editor, history, play_records,
                             precon_coverage, precon_trial, receipts, shopping, shopping_order_changes, shopping_orders, shopping_queue, tokens)
from decklab.tests.test_server import ServerTestCase, WRITE


GETS = (
    ("/api/forge/pods", forge_pods, "pods_view", "key=" + "a" * 64, {"key": "a" * 64}),
    ("/api/deck/edhrec", edhrec, "edhrec_view", "id=commander%2Felf-commander&view=cuts", {"deck_id": "commander/elf-commander", "view": "cuts"}),
    ("/api/cards/lookup", card_details, "card_view", "name=Llanowar+Elves&set=fdn&number=227", {"name": "Llanowar Elves", "set": "fdn", "number": "227"}),
    ("/api/cards/combos", card_combos, "card_combos", "name=Rhystic+Study", {"name": "Rhystic Study"}),
    ("/api/cards/copies", card_details, "copies_view", "name=Llanowar+Elves&space=home", {"name": "Llanowar Elves", "space": "home"}),
    ("/api/collection", collection, "collection_view", "q=elves&color=G&limit=3", {"q": "elves", "color": "G", "limit": "3"}),
    ("/api/assembly/checklist", assembly_checklist, "checklist_view", "", {}),
    ("/api/assembly", assembly, "assembly_view", "deck=casual%2Fgruul-test&version=owned",
     {"deck": "casual/gruul-test", "version": "owned"}),
    ("/api/compare/shared", compare, "shared_view", "a=casual%2Fgruul-test&av=target&b=commander%2Felf-commander&bv=owned",
     {"a": "casual/gruul-test", "av": "target", "b": "commander/elf-commander", "bv": "owned"}),
    ("/api/compare/deck", comparison_lists, "current_view", "id=casual%2Fgruul-test&version=owned", {"deck_id": "casual/gruul-test", "version": "owned"}),
    ("/api/compare/precon", comparison_lists, "precon_view", "file=TestDinos_TST", {"file": "TestDinos_TST"}),
    ("/api/precons/list", precons, "list_view", "file=TestDinos_TST", {"file": "TestDinos_TST"}),
    ("/api/play/download", play_records, "play_history_download", "", {}),
    ("/api/deck/history", history, "deck_history", "id=casual%2Fgruul-test", {"deck_id": "casual/gruul-test"}),
    ("/api/deck/revision", history, "deck_revision", "id=casual%2Fgruul-test&version=owned&revision=" + "a" * 40,
     {"deck_id": "casual/gruul-test", "version": "owned", "revision": "a" * 40}),
    ("/api/deck/revision", history, "deck_revision", "id=casual%2Fgruul-test&version=target&revision=3&stats=1",
     {"deck_id": "casual/gruul-test", "version": "target", "revision": "3", "stats": "1"}),
    # Two deck reads with near names: the picture picker's cards and the editor's card finder.
    ("/api/deck/cards", cover, "cover_cards", "id=casual%2Fgruul-test", {"deck_id": "casual/gruul-test"}),
    ("/api/deck/find", editor, "find_cards", "q=bolt&scope=all", {"q": "bolt", "scope": "all", "deck_id": None}),
    ("/api/receipt", receipts, "receipt_view", "order=fixture-order", {"order": "fixture-order"}),
    ("/api/accessories", accessories, "accessories_view", "", {}),
    ("/api/tokens", tokens, "tokens_view", "", {}),
    ("/api/activity", activity, "activity_view", "before=10&limit=50&kind=decks&actor=matt",
     {"before": "10", "limit": "50", "kind": "decks", "actor": "matt"}),
    ("/api/activity/undo", activity_undo, "undo_view", "id=17", {"id": "17"}),
    ("/api/precons/coverage", precon_coverage, "coverage_view", "space=user2&format=commander&type=Theme+Deck&limit=5",
     {"space": "user2", "format": "commander", "type": "Theme Deck", "limit": "5"}),
    ("/api/precons/coverage/deck", precon_coverage, "coverage_deck", "file=TestDinos_TST&space=user2",
     {"file": "TestDinos_TST", "space": "user2"}),
)
POSTS = (
    ("/api/forge/pods/plan", forge_pods, "plan_pods"),
    ("/api/forge/pods/run", forge_pods, "run_pods"),
    ("/api/forge/pods/stop", forge_pods, "stop_pods"),
    ("/api/deck/bracket-replacements", bracket_fixes, "replacements"),
    ("/api/deck/cuts", deck_cuts, "preview_cuts"),
    ("/api/activity/undo", activity_undo, "apply_undo"),
    ("/api/assembly/preview", assembly, "assembly_preview"),
    ("/api/assembly/built", assembly_completion, "mark_built"),
    ("/api/assembly/checklist", assembly_checklist, "save_checklist"),
    ("/api/receipt/preview", receipts, "preview_receipt"),
    ("/api/receipt/apply", receipts, "apply_receipt"),
    ("/api/shopping/check", shopping, "resolve_check"),
    ("/api/shopping/queue", shopping_queue, "save_queue_state"),
    ("/api/shopping/order/preview", shopping_orders, "preview_order"),
    ("/api/shopping/order/apply", shopping_orders, "apply_order"),
    ("/api/shopping/order/change/preview", shopping_order_changes, "preview_order_change"),
    ("/api/shopping/order/change/apply", shopping_order_changes, "apply_order_change"),
    ("/api/accessories/fetch", accessories, "fetch_picture"),
    ("/api/accessories/save", accessories, "save_accessory"),
    ("/api/accessories/assign", accessories, "assign_accessory"),
    ("/api/tokens/save", tokens, "save_token"),
    ("/api/precons/start", precon_coverage, "start_deck"),
    ("/api/precons/trial/keep", precon_trial, "keep_trial"),
)


class FeatureRouteTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.paths = ExitStack()
        for module in (config, pool):
            cls.paths.enter_context(mock.patch.object(module, "REPO", cls.box.root))
        cls.paths.enter_context(mock.patch.object(config, "MAGIC", cls.box.magic))
        cls.paths.enter_context(mock.patch.object(config, "DATA", cls.box.data))

    @classmethod
    def tearDownClass(cls):
        try:
            super().tearDownClass()
        finally:
            cls.paths.close()

    def test_get_and_head_dispatch_expected_arguments(self):
        for path, module, name, query, expected in GETS:
            with self.subTest(path=path), mock.patch.object(module, name, return_value={"route": path}) as handler:
                self.assertEqual(self.get_json(path + "?" + query), {"route": path})
                handler.assert_called_once_with(**expected)
                handler.reset_mock()
                code, headers, body = self.request("HEAD", path + "?" + query)
                self.assertEqual((code, body), (200, b""))
                self.assertGreater(int(headers["Content-Length"]), 0)
                handler.assert_called_once_with(**expected)

    def test_post_dispatch_preserves_browser_profile_envelope(self):
        body = b'{"profile":"matt","fixture":"read-only test"}'
        for path, module, name in POSTS:
            with self.subTest(path=path), mock.patch.object(module, name, return_value={"route": path}) as handler:
                result = self.get_json(path, method="POST", body=body,
                                       headers=dict(WRITE, Origin=f"http://127.0.0.1:{self.port}"))
                self.assertEqual(result, {"route": path})
                handler.assert_called_once_with(body)

    def test_read_routes_reject_mutation_methods_unknown_and_duplicate_queries(self):
        for path, module, name, query, expected in GETS:
            with self.subTest(path=path), mock.patch.object(module, name) as handler:
                self.assertError(path + "?unrecognised=yes", 400)
                for parameter in list(expected)[:1]:        # a route with no parameters has none to repeat
                    parameter = "id" if parameter == "deck_id" else parameter
                    self.assertError(path + f"?{parameter}=one&{parameter}=two", 400)
                for method in ("POST", "PUT", "DELETE", "OPTIONS"):
                    if method == "POST" and any(write[0] == path for write in POSTS):
                        continue  # A combined read/write route has its POST guards checked below.
                    self.assertError(path + "?" + query, 405, method=method, body=b"{}" if method == "POST" else None)
                handler.assert_not_called()

    def test_write_routes_reject_reads_queries_and_preflight(self):
        for path, module, name in POSTS:
            with self.subTest(path=path), mock.patch.object(module, name) as handler:
                for method in ("GET", "HEAD", "PUT", "DELETE", "OPTIONS"):
                    if method in ("GET", "HEAD") and any(read[0] == path for read in GETS):
                        continue  # Its GET/HEAD query contract is checked by the read-route cases.
                    code, headers, body = self.request(method, path)
                    self.assertEqual(code, 405)
                    self.assertFalse([key for key in headers if key.lower().startswith("access-control-")])
                self.assertError(path + "?profile=matt", 400, method="POST", body=b"{}")
                handler.assert_not_called()

    def test_every_post_uses_same_origin_custom_header_and_json_guards(self):
        own = f"http://127.0.0.1:{self.port}"
        refused = (
            ({"Content-Type": "application/json"}, 403),
            ({"X-Deck-Lab": "1"}, 415),
            (dict(WRITE, Origin="http://untrusted.example"), 403),
            (dict(WRITE, Origin="null"), 403),
            (dict(WRITE, Origin=f"http://127.0.0.1:{self.port + 1}"), 403),
            ({**WRITE, "Origin": own, "Sec-Fetch-Site": "cross-site"}, 403),
        )
        for path, module, name in POSTS:
            with self.subTest(path=path), mock.patch.object(module, name) as handler:
                for headers, status in refused:
                    self.assertError(path, status, method="POST", body=b"{}", headers=headers)
                handler.assert_not_called()

    def test_the_git_commit_retries_are_gone(self):
        # Phase 4: the inventory is the database's, so nothing is left to commit or retry.
        for path in ("/api/tokens/commit", "/api/collection/commit", "/api/accessories/commit"):
            with self.subTest(path=path):
                self.assertError(path, 404, method="POST", body=b'{"profile":"matt"}',
                                 headers=dict(WRITE, Origin=f"http://127.0.0.1:{self.port}"))

    def test_precon_trial_creation_and_preview_are_retired(self):
        self.assertError("/api/precons/trial?file=TestDinos_TST&space=home", 404)
        self.assertError("/api/precons/trial", 404, method="POST", body=b'{"profile":"matt","file":"TestDinos_TST"}')

    def test_loan_routes_are_retired(self):
        self.assertError("/api/collection/loans?space=home", 404)
        for action in ("lend", "return"):
            with self.subTest(action=action):
                self.assertError("/api/collection/" + action, 404, method="POST", body=b'{"profile":"matt"}')
        self.assertEqual(self.box.state.changes(), [])

    def test_automatic_commander_list_generation_is_retired(self):
        self.assertError("/api/commanders/draft", 404, method="POST", body=b'{"profile":"matt","name":"Test Elf"}')

    def test_one_basic_trial_route_is_retired(self):
        self.assertError("/api/goldfish/what-if", 404, method="POST", body=b'{"profile":"matt"}')

    def test_specialist_swap_routes_are_retired(self):
        for path in ("/api/deck/small-swaps", "/api/deck/precon-upgrades"):
            with self.subTest(path=path):
                self.assertError(path, 404, method="POST", body=b'{"profile":"matt"}')

    def test_at_the_table_routes_are_retired(self):
        for path in ("play", "play/pairs", "commander-night/lineup", "play/sideboard-preview", "play/sideboard-tests"):
            with self.subTest(path=path):
                self.assertError("/api/" + path, 404)
        for path in ("play/game", "play/game/delete", "play/pod", "play/sideboard", "play/sideboard-test"):
            with self.subTest(path=path):
                self.assertError("/api/" + path, 404, method="POST", body=b'{"profile":"matt"}')
        self.assertEqual(self.box.state.play_list("games"), [])
        self.assertEqual(self.box.state.play_list("sideboards"), [])
        self.assertEqual(self.box.state.changes(), [])

    def test_id_routes_normalize_pairing_plus_but_refuse_traversal(self):
        with mock.patch.object(history, "deck_history", return_value={}) as handler:
            self.get_json("/api/deck/history?id=pairing/cats+elves")
            handler.assert_called_once_with(deck_id="pairing/cats+elves")
        for path in ("/api/deck/history", "/api/deck/revision"):
            self.assertError(path + "?id=casual%2F..%2Foutside", 400)

    def test_real_collection_and_assembly_reads_only_the_sandbox(self):
        before = {path.relative_to(self.box.magic).as_posix(): path.read_bytes()
                  for path in self.box.magic.rglob("*") if path.is_file()}
        found = self.get_json("/api/collection?q=Llanowar%20Elves&availability=all")
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["cards"][0]["name"], "Llanowar Elves")
        self.assertEqual(found["cards"][0]["owned"], 5)
        plan = self.get_json("/api/assembly?deck=casual%2Fgruul-test&version=owned")
        self.assertEqual(plan["decks"][0]["id"], "casual/gruul-test")
        self.assertEqual(plan["decks"][0]["version"], "target")
        self.assertEqual(plan["totals"]["need"], 16)
        body = json.dumps({"profile": "matt", "decks": [{"id": "casual/gruul-test", "version": "target"}]}).encode()
        preview = self.get_json("/api/assembly/preview", method="POST", body=body)
        self.assertEqual(plan["usual_opponents"], {})
        self.assertEqual(preview, {key: value for key, value in plan.items() if key not in ("choices", "usual_opponents")})
        after = {path.relative_to(self.box.magic).as_posix(): path.read_bytes()
                 for path in self.box.magic.rglob("*") if path.is_file()}
        self.assertEqual(after, before)
        self.assertEqual(self.box.state.play_list("games"), [])
        self.assertEqual(self.box.state.changes(), [])
