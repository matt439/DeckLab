"""Public API round trips for choosing a loose storage count independently for each printing."""
from collections import Counter
from unittest import mock

from decklab.lib import inventory, pool, state
from decklab.lib.api import collection_storage_map as storage_map
from decklab.tests.test_api import COLLECTION, _write
from decklab.tests.test_collection_edit import CollectionEditTestCase


class AuditDecisionTests(CollectionEditTestCase):
    elf = "fdn|227|nonfoil"
    mystic = "cmm|648|nonfoil"

    def setUp(self):
        super().setUp()
        hold = pool.InUse("casual/packed", "Box", "built", Counter({"Llanowar Elves": 1}),
                          recorded=Counter({("Llanowar Elves", "fdn", "227", "nonfoil"): 1}))
        self.enterContext(mock.patch.object(pool, "load_pool", return_value=pool.Pool(Counter(), {}, [hold])))
        section = next(s for s in storage_map.view()["sections"] if s["label"] == "Green creatures")
        self.detail = storage_map.view("home", section["id"])
        self.payload = {"space": "home", "section": section["id"], "expect": self.detail["expect"],
                        "counts": {self.elf: 2, self.mystic: 0}, "extra": 0}

    def post(self, **changes):
        return self.call(storage_map.record, **{**self.payload, **changes})

    def test_preview_and_accept_mixed_results_preserve_held_copy_and_actual_observations(self):
        self.assertTrue(self.detail["can_reconcile"])
        choices = {self.elf: "scanned", self.mystic: "current"}
        preview = self.post(preview=True, decisions=choices)
        self.assertEqual(preview["options"][self.elf], {"owned": 5, "next_owned": 3, "blocked": None})
        self.assertEqual(preview["options"][self.mystic]["next_owned"], 0)
        self.assertIsNone(storage_map.view("home", self.payload["section"])["section"]["audit"])
        saved = self.post(decisions=choices, receipt=preview["receipt"])
        audit = saved["section"]["audit"]
        self.assertTrue(audit["current"])
        self.assertFalse(audit["needs_review"])
        observed = {r["key"]: (r["expected"], r["observed"], r["choice"]) for r in audit["differences"]}
        self.assertEqual(observed, {self.elf: (4, 2, "scanned"), self.mystic: (1, 0, "current")})
        self.assertEqual({r["key"]: r["quantity"] for r in saved["rows"]}, {self.elf: 2, self.mystic: 1})
        self.assertEqual(saved["expect"], storage_map.view("home", self.payload["section"])["expect"])
        copies = {r.name: r for r in inventory.current().collection().rows}
        self.assertEqual((copies["Llanowar Elves"].qty, copies["Llanowar Elves"].condition), (3, "NM"))
        self.assertEqual(copies["Elvish Mystic"].qty, 1)
        self.assertApiError(409, self.post, decisions=choices, receipt=preview["receipt"])

    def test_saved_observations_can_be_resolved_in_parts_without_applying_any_delta_twice(self):
        original = self.post()
        self.payload = {"space": "home", "section": self.detail["section"]["id"],
                        "expect": original["expect"], "saved": True}
        for key, choice, needs_review in [(self.elf, "scanned", True), (self.mystic, "current", False)]:
            selected = {key: choice}
            preview = self.post(preview=True, decisions=selected)
            result = self.post(decisions=selected, receipt=preview["receipt"])
            audit = result["section"]["audit"]
            self.assertEqual(audit["needs_review"], needs_review)
            self.assertEqual(audit["audited_at"], original["section"]["audit"]["audited_at"])
            self.payload["expect"] = result["expect"]
        self.assertEqual(next(r for r in inventory.current().collection().rows if r.name == "Llanowar Elves").qty, 3)
        self.assertApiError(400, self.post, preview=True, decisions={self.elf: "scanned"})

    def test_reject_unreviewed_choices_modified_selection_and_changed_metadata(self):
        choices = {self.elf: "scanned"}
        self.assertApiError(400, self.post, decisions=choices)
        preview = self.post(preview=True, decisions=choices)
        self.assertApiError(409, self.post, decisions={self.mystic: "current"}, receipt=preview["receipt"])
        _write(self.box.magic / "collection.csv", COLLECTION.replace("227,nonfoil,5,NM", "227,nonfoil,5,LP"))
        self.assertApiError(409, self.post, decisions=choices, receipt=preview["receipt"])
        self.assertIsNone(storage_map.view("home", self.payload["section"])["section"]["audit"])

    def test_a_stale_saved_observation_cannot_be_used_to_change_the_collection(self):
        result = self.post()
        _write(self.box.magic / "collection.csv", COLLECTION.replace("227,nonfoil,5,NM", "227,nonfoil,6,NM"))
        new = storage_map.view("home", self.payload["section"])
        self.assertFalse(new["section"]["audit"]["current"])
        self.payload = {"space": "home", "section": self.detail["section"]["id"], "saved": True,
                        "expect": new["expect"]}
        self.assertApiError(409, self.post, preview=True, decisions={self.elf: "scanned"})
        self.assertEqual(storage_map.view("home", self.payload["section"])["section"]["audit"]["revision"],
                         result["section"]["audit"]["revision"])

    def test_unidentified_extras_retain_their_count_after_keeping_the_current_inventory(self):
        detail = self.detail
        self.payload.update(counts={row["key"]: row["quantity"] for row in detail["rows"]}, extra=3)
        original = self.post()
        self.payload = {"section": detail["section"]["id"], "expect": original["expect"], "saved": True}
        choices = {"unidentified": "current"}
        self.assertApiError(409, self.post, preview=True, decisions={"unidentified": "scanned"}, contains="Identify")
        preview = self.post(preview=True, decisions=choices)
        self.assertIsNone(preview["options"]["unidentified"]["owned"])
        saved = self.post(decisions=choices, receipt=preview["receipt"])
        audit = saved["section"]["audit"]
        self.assertEqual((audit["unidentified_extra"], audit["unidentified_choice"], audit["needs_review"]),
                         (3, "current", False))
        self.assertEqual(audit["observed"], original["section"]["audit"]["observed"])
        self.assertEqual(audit["differences"], [])

    def test_legacy_unidentified_row_can_keep_current_after_showing_why_scanned_is_unavailable(self):
        detail = self.detail
        difference = {"name": "An older token label", "set": "", "collector_number": "", "finish": "",
                      "expected": 1, "observed": 0}
        stored = {"digest": detail["expect"].split(":")[1], "expected": detail["section"]["quantity"],
                  "observed": detail["section"]["quantity"] - 1, "extra": 0, "missing": 1, "surplus": 0,
                  "mismatch_rows": 1, "differences": [difference]}
        state.store().collection_audit_record("home", detail["section"]["id"], 0, lambda *_: stored,
                                              state.Actor("matt", "Matt", "home"), "Historical count")
        saved = storage_map.view("home", detail["section"]["id"])
        legacy = saved["section"]["audit"]["differences"][0]["decision_key"]
        self.payload = {"section": detail["section"]["id"], "expect": saved["expect"], "saved": True}
        self.assertApiError(409, self.post, preview=True, decisions={legacy: "scanned"}, contains="older")
        choices = {legacy: "current"}
        preview = self.post(preview=True, decisions=choices)
        audit = self.post(decisions=choices, receipt=preview["receipt"])["section"]["audit"]
        self.assertFalse(audit["needs_review"])
        self.assertEqual(audit["differences"][0], {**difference, "decision_key": legacy, "choice": "current"})
