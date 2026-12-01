"""Tests for the paired variant tests' API (decklab/lib/api/variant_page.py, simulation wave 3's
R15, forge-trial/sim-wave3-contract.md section 11.5): POST /api/variant/run (the editor's draft
read with the editor's checks; a size change, a sideboard-only change and no change refused;
deck-order-1 needed), GET /api/variant (status, job, words), POST /api/variant/stop and /more
("Play more", refused once the list has changed), GET /api/variants (running tests, "saved") and
GET /api/variant/estimate.

They use the real forge package over test_api's Sandbox, as test_matchups_api's RealForgeTests
do, with forge.variants.run_test replaced by a stand-in that writes a summary (the coordinator
itself is test_forge_variants.py's), and a fresh COORD_JOBS runner per test.

Run from the repo root: python scripts/test_fixtures.py decklab.tests.test_variant_api
"""
import json
import os
import sys
import threading
from unittest import mock

from decklab.lib import api, cards, decks, jobs
from decklab.lib import forge as real_forge
from decklab.lib.api import variant_page
from decklab.tests import test_forge
from decklab.tests.test_api import ApiTestCase, _write
from decklab.tests.test_matchups_api import deck_file

GREEN_ID, RED_ID = "casual/green-test", "casual/red-test"
WAIT = 5
ORDER = ["attack-requirements-in-order-1", "deck-order-1"]


def body(**data):
    return json.dumps(data).encode("utf-8")


def editor_list(text):
    """A decklist as the editor sends it to /api/deck/check: {section: [{qty, name, set?, number?}]}."""
    out = {}
    for section, lines in decks.parse_decklist(text).items():
        out[section] = []
        for line in lines:
            item = {"qty": line.quantity, "name": line.name}
            if line.set:
                item["set"] = line.set
                if line.number:
                    item["number"] = line.number
            out[section].append(item)
    return out


SWAPPED = test_forge.GREEN.replace("1 Fiery Annihilation\n", "").replace("2 Giant Growth", "3 Giant Growth")


class VariantApiCase(ApiTestCase):

    def setUp(self):
        super().setUp()
        root = self.box.root
        test_forge.make_forge(root / "forge-app")
        settings = {"forge_dir": str(root / "forge-app"), "forge_java": sys.executable, "forge_workers": 2,
                    "forge_batch_games": 200, "forge_clock_s": 120, "forge_xmx": "1024m",
                    "forge_variant_margin": 0.02, "forge_variant_margin_one": 0.03, "forge_field_inflight": 4}
        self.calls = []
        self.gate = threading.Event()
        self.gate.set()
        self.started = threading.Event()
        for target, name, value in ((real_forge.common, "DATA_DIR", self.box.data / "forge"),
                                    (real_forge.common, "_settings", lambda: dict(settings)),
                                    (real_forge.runner, "build_command", test_forge.fake_command),
                                    (real_forge.ai, "TAG_FILE", test_forge.TAGS_FILE),
                                    (real_forge.variants, "run_test", self.fake_run_test),
                                    (real_forge, "status", lambda *a, **k: {"ready": True, "problem": None}),
                                    (real_forge.engine, "today", lambda kind=None: self.today()),
                                    (api.forge_runs, "COORD_JOBS", api.forge_runs._coord_runner())):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        test_forge.pin_override_sets(self)
        self.patches = ORDER
        self.addCleanup(self.forget)
        self.forget()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        index = cards.build_index(test_forge.HERE / "forge_cards.jsonl", test_forge.TAGS_FILE,
                                  {"default_cards": "2026-09-28"}, log=lambda *a: None)
        cards.write_index(index, cards.INDEX_FILE)
        cards._index = None
        _write(self.box.magic / "decks" / "casual" / "red-test.md", deck_file("Red Test", test_forge.RED))
        _write(self.box.magic / "decks" / "casual" / "green-test.md", deck_file("Green Test", test_forge.GREEN))
        sys.modules["decklab.lib.forge"] = real_forge
        self.addCleanup(sys.modules.__setitem__, "decklab.lib.forge", self.box.forge)
        self.addCleanup(self.drain)

    def today(self):
        deployed = real_forge.engine._deployed(self.box.data / "forge" / "user",
                                               {"index": {}, "hash": real_forge.engine.NO_OVERRIDES})
        real = dict(real_forge.engine._engine("decklab", "2.0.15", 120, list(self.patches), deployed, {}, True))
        return real

    def forget(self):
        real_forge.install._status = None
        real_forge.install._scripts.clear()
        real_forge.saved._read_cache.clear()
        cards._tag_cache.clear()

    def drain(self):
        self.gate.set()
        coord = api.forge_runs.COORD_JOBS
        coord.stop()
        coord.join(WAIT)

    def fake_run_test(self, base_entry, variant_cards, against, mode="ahead", *, by, progress=None, results_dir=None,
                      pool=None, local=False, log_dir=None, log_every=1, opponents=None, extend=None,
                      field_options=None):
        raise AssertionError("This fixture only reads historic results")

    def archived(self, opponent=RED_ID):
        """A saved result made before new paired runs switched to the standard outside benchmark."""
        v = real_forge.variants
        base, other = v.base_entry(GREEN_ID), v.base_entry(opponent)
        cards_, _ = variant_page._draft_cards(real_forge, GREEN_ID, "target", editor_list(SWAPPED))
        variant = v.variant_entry(base, cards_)
        tid = v.test_id(base, variant, other, "quick")
        summary = v._new_summary(tid, base, variant, other, "quick", [other], 0.03, "Matt", None)
        summary["looks"] = [{"games_per_opponent": 200, "delta": 0.024, "low": 0.006, "high": 0.042,
                             "z": 2.6, "bound": 2.008, "interim": False, "stopped": False,
                             "decision": "better"}]
        summary["outcome"] = "better"
        v._write_summary(summary, None)
        return tid

    def start(self, text=SWAPPED, against=None, mode=None, profile="matt", version="target"):
        data = {"profile": profile, "id": GREEN_ID, "version": version, "list": editor_list(text),
                "against": against or "gauntlet"}
        if mode is not None:
            data["mode"] = mode
        return api.run_variant(body(**data))

    def wait_done(self, test):
        job = api.forge_runs.COORD_JOBS.get(f"variant:{test}")
        self.assertTrue(job.wait(WAIT))
        return api.variant_view(test)


class RunTests(VariantApiCase):

    def test_only_the_standard_opponents_start_a_new_test(self):
        for against in ("field", {"id": RED_ID, "version": "target"}, "gauntlet:sample:000000000039"):
            with self.subTest(against=against):
                self.assertApiError(400, lambda: self.start(against=against), contains="standard outside")
        self.assertEqual(self.calls, [])

    def test_refusals(self):
        removed = test_forge.GREEN.replace("1 Fiery Annihilation\n", "")
        self.assertApiError(400, lambda: self.start(removed), contains="Keep the same number of cards")
        sideboard = test_forge.GREEN.replace("2 Lightning Bolt", "1 Lightning Bolt")
        self.assertApiError(400, lambda: self.start(sideboard), contains="Sideboard changes aren't tested")
        self.assertApiError(400, lambda: self.start(test_forge.GREEN), contains="no change to test")
        unknown = SWAPPED.replace("3 Giant Growth", "2 Giant Growth\n1 Giant Grwoth")
        self.assertApiError(400, lambda: self.start(unknown), contains="isn't a card name")
        self.assertApiError(400, lambda: self.start(mode="slow"))
        self.assertApiError(403, lambda: self.start(profile="nobody"))
        self.patches = ["attack-requirements-in-order-1"]
        self.assertApiError(503, lambda: self.start(), contains="deck-order patch")
        self.assertEqual(self.calls, [])
        self.assertApiError(400, lambda: api.variant_view("nope"))
        self.assertApiError(404, lambda: api.variant_view("a" * 64))


class ListAndEstimateTests(VariantApiCase):

    def test_the_tests_of_a_list(self):
        test = self.archived()
        listed = api.variant_tests(GREEN_ID, "target")["tests"]
        self.assertEqual([t["test"] for t in listed], [test])
        item = listed[0]
        self.assertEqual((item["against"], item["verdict"], item["saved"], item["running"]),
                         ("Red Test", "better", False, False))
        self.assertEqual(item["changes"]["add"], [[1, "Giant Growth"]])
        # The last look's difference and its range (the swap result's verdict pill and range line).
        self.assertEqual((item["delta"], item["low"], item["high"]), (0.024, 0.006, 0.042))
        self.assertEqual(api.variant_tests(GREEN_ID, "owned")["tests"], [])
        # Once the deck is saved with the tested change, it's marked saved.
        _write(self.box.magic / "decks" / "casual" / "green-test.md", deck_file("Green Test", SWAPPED))
        self.assertTrue(api.variant_tests(GREEN_ID, "target")["tests"][0]["saved"])

    def test_current_deck_includes_a_saved_alternative_test(self):
        test = self.archived()
        summary = real_forge.variants.load_summary(test)
        summary["base"]["version"] = "owned"
        real_forge.variants._write_summary(summary, None)
        listed = api.variant_tests(GREEN_ID)["tests"]
        self.assertEqual([(item["test"], item["version"], item["saved"]) for item in listed],
                         [(test, "owned", False)])
        view = api.variant_view(test)
        self.assertFalse(view["may_edit"])
        self.assertNotIn("buying", view)

    def test_archived_opponents_are_read_only(self):
        test = self.archived()
        self.assertFalse(api.variant_view(test)["may_extend"])
        self.assertApiError(409, lambda: api.more_variant(body(profile="matt", test=test)), contains="archived")
        for opponent in ("field", RED_ID):
            self.assertApiError(400, lambda: api.variant_estimate(GREEN_ID, "target", opponent),
                                contains="standard outside")
