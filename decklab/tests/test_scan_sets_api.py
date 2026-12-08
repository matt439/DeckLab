"""A set lookup accepts unnamed paper objects and never changes an inventory."""
from datetime import date, timedelta
from unittest.mock import patch

from decklab.lib import feature_routes, scan_set_model
from decklab.lib.api import collection_scan, scan_sets
from decklab.tests.test_collection_edit import CollectionEditTestCase
from decklab.tests.test_scan_printing_review import CORNERS, PHOTO


def entry(name, kind, *, footer=(), blank=False):
    return {"name": name, "set_type": kind, "footer": {"families": list(footer), "can_be_absent": blank},
            "symbol": {"status": "unmarked" if blank else "uncertain", "can_be_absent": blank}}


class TestSetLookup(CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.entries = {"fdn": entry("Foundations", "core", footer=["fdn"]),
                        "tfdn": entry("Foundations Tokens", "token", footer=["fdn"]),
                        "afdn": entry("Foundations Art Series", "memorabilia"),
                        "emp": entry("A set with no indexed cards", "promo"),
                        "lea": entry("Limited Edition Alpha", "core", blank=True),
                        "leb": entry("Limited Edition Beta", "core", blank=True)}
        self.catalogue = self.enterContext(patch.object(scan_set_model, "catalogue", create=True, return_value=self.entries))
        self.inspect = self.enterContext(patch.object(scan_set_model, "inspect_details", create=True, return_value=({}, {}, {})))
        self.footer = self.enterContext(patch.object(scan_sets.scan_printing_footer, "evidence", return_value={}))
        self.loaded = self.enterContext(patch.object(scan_sets.cards, "_get",
                              return_value=scan_sets.cards._prepare({"cards": {}, "printings": {}})))

    def lookup(self, profile="matt", **fields):
        return self.call(scan_sets.lookup, profile, **{"space": "home", **fields})

    def test_catalogue_without_photo_or_title_includes_all_entries(self):
        upcoming = (date.today() + timedelta(days=30)).isoformat()
        self.entries["emp"].update({"release_status": "announced", "released_at": upcoming})
        route = ("collection", "scan", "sets")
        self.assertEqual(feature_routes.declared_access("POST", route), "cards-audit")
        self.assertEqual(feature_routes.route_tables()[1][route], (scan_sets.lookup, collection_scan.MAX_SCAN_BODY))
        with patch.object(scan_sets.cards, "resolve", side_effect=AssertionError("no title needed")):
            answer = self.lookup(mode="token")
        self.assertEqual(set(self.entries), {row["code"] for row in answer["catalogue"]})
        future = next(row for row in answer["catalogue"] if row["code"] == "emp")
        self.assertEqual((future["release_status"], future["released_at"]), ("announced", upcoming))
        self.assertEqual(answer["suggestions"], [])
        self.inspect.assert_not_called()
        self.footer.assert_not_called()
        self.assertFalse(self.writes)

    def test_set_code_and_symbol_share_candidates_and_preserve_conflict(self):
        self.inspect.return_value = ({"symbol": ("tfdn", "afdn")}, {"symbol": "present"}, {})
        self.footer.return_value = {"set": "fdn"}
        answer = self.lookup(mode="token", photo=PHOTO, corners=CORNERS)
        self.assertEqual(answer["suggestions"][0], {"code": "tfdn", "reasons": ["code", "symbol"]})
        self.assertCountEqual(answer["suggestions"][1:], [{"code": "fdn", "reasons": ["code"]},
                                                           {"code": "afdn", "reasons": ["symbol"]}])
        self.assertEqual(answer["cues"], {"code": "present", "symbol": "present"})
        self.assertFalse(self.writes)

    def test_blank_is_different_from_blur_and_absent_symbol_doesnt_override_printed_code(self):
        self.inspect.return_value = ({}, {"symbol": "absent", "code": "absent"}, {})
        # A set without a type line cannot explain a clearly inspected, empty type line.
        self.entries["afdn"]["symbol"] = {"status": "unmarked", "can_be_absent": False}
        # A modern unmarked treatment retaining the printed footer fits an unreadable
        # code, but a positively blank code rules out that treatment.
        self.entries["emp"]["symbol"] = {"status": "unmarked", "can_be_absent": True}
        self.entries["4ed"] = entry("Fourth Edition", "core", blank=True)
        answer = self.lookup(photo=PHOTO, corners=CORNERS)
        self.assertEqual([row["code"] for row in answer["suggestions"]], ["4ed", "lea", "leb"])
        self.assertEqual(answer["suggestions"][0]["reasons"], ["unmarked"])
        self.inspect.return_value = ({}, {"symbol": "absent", "code": "unreadable"}, {})
        self.assertIn("emp", {hit["code"] for hit in self.lookup(photo=PHOTO, corners=CORNERS)["suggestions"]})
        self.inspect.return_value = ({}, {"symbol": "unreadable", "code": "unreadable"}, {})
        self.assertEqual(self.lookup(photo=PHOTO, corners=CORNERS)["suggestions"], [])
        self.inspect.return_value = ({"code": ("tfdn",)}, {"code": "present", "symbol": "absent"}, {})
        self.assertEqual(self.lookup(photo=PHOTO, corners=CORNERS)["suggestions"], [{"code": "tfdn", "reasons": ["code"]}])
        self.inspect.return_value = ({}, {"code": "present", "symbol": "absent"}, {})
        self.assertEqual(self.lookup(photo=PHOTO, corners=CORNERS)["suggestions"], [])

    def test_observed_literal_can_differ_from_catalogue_id(self):
        self.entries["afdn"]["footer"]["families"] = ["art"]
        self.footer.return_value = {"set": "art"}
        answer = self.lookup(photo=PHOTO, corners=CORNERS)
        self.assertEqual(answer["suggestions"], [{"code": "afdn", "reasons": ["code"]}])

    def test_unverified_catalogue_matches_and_observed_letters_are_separate(self):
        self.entries["emp"]["footer"]["status"] = "uncertain"
        self.entries["lea"]["footer"]["status"] = "unmarked"
        self.inspect.return_value = ({}, {"code": "present", "symbol": "present"}, {
            "code": {"label": "emp", "catalogue_matches": ["emp"]},
            "symbol": {"label": "e321", "catalogue_matches": ["emp"]}})
        self.footer.return_value = {"set": "lea"}
        answer = self.lookup(photo=PHOTO, corners=CORNERS)
        self.assertEqual(answer["suggestions"], [])
        self.assertEqual(answer["observed"]["code"]["labels"], ["emp", "lea"])
        self.assertEqual(answer["catalogue_matches"], [{"code": "emp", "reasons": ["code", "symbol"]}])
        self.inspect.return_value = ({}, {}, {})
        self.footer.return_value = {"set": "emp"}
        self.assertEqual(self.lookup(photo=PHOTO, corners=CORNERS)["catalogue_matches"],
                         [{"code": "emp", "reasons": ["code"]}])

    def test_missing_models_keeps_existing_local_index_searchable(self):
        self.catalogue.return_value = {}
        with patch.object(scan_sets, "_index_sets", return_value={"afdn": self.entries["afdn"]}):
            answer = self.lookup()
        self.assertEqual(answer["source"], "local_index")
        self.assertEqual(answer["catalogue"][0]["name"], "Foundations Art Series")

    def test_ocr_set_word_finds_an_index_only_set_without_verified_face_data(self):
        self.loaded.return_value = scan_sets.cards._prepare({"cards": {}, "printings": {
            "dsc": {"253": {"set_name": "Duskmourn: House of Horror Commander", "games": ["paper"]}}}})
        for registry in ({}, self.entries):
            with self.subTest(installed_registry=bool(registry)):
                self.catalogue.return_value = registry
                self.footer.return_value = {"set": "dsc", "number": "253"}
                answer = self.lookup(photo=PHOTO, corners=CORNERS)
                self.assertEqual(answer["observed"]["code"]["labels"], ["dsc"])
                self.assertEqual(answer["catalogue_matches"], [{"code": "dsc", "reasons": ["code"]}])
                self.assertEqual(answer["suggestions"], [])
                self.footer.return_value = {"number": "253"}
                number_only = self.lookup(photo=PHOTO, corners=CORNERS)
                self.assertEqual((number_only["suggestions"], number_only["catalogue_matches"]), ([], []))

    def test_refreshed_index_adds_only_paper_set_ids_without_inventing_face_matches(self):
        class CountReads(dict):
            reads = 0

            def values(self):
                self.reads += 1
                return super().values()

        def printing(name, games, released="2001-01-01", **extra):
            return {"set_name": name, "set_type": "token", "games": games, "released_at": released, **extra}

        self.assertNotIn("new", {row["code"] for row in self.lookup()["catalogue"]})
        known = CountReads(one=printing("Unrelated header", ["paper"]))
        digital = CountReads(one=printing("Digital only", ["arena"]),
                             two=printing("Digital promotional", ["paper"], digital=True),
                             three=printing("Availability unknown", []))
        new = CountReads(one=printing("New tokens", ["paper"], "2001-02-01"),
                         two=printing("New tokens", ["paper"]))
        self.loaded.return_value = scan_sets.cards._prepare(
            {"cards": {}, "printings": {"fdn": known, "ddg": digital, "new": new}})
        self.inspect.return_value = ({"code": ("new", "fdn", "tfdn")}, {"code": "present"}, {})
        answer = self.lookup(photo=PHOTO, corners=CORNERS)
        public = {row["code"]: row for row in answer["catalogue"]}
        self.assertEqual(public["new"], {"name": "New tokens", "code": "new", "set_type": "token",
                                         "released_at": "2001-01-01", "release_status": "released",
                                         "catalogue_source": "local_index"})
        self.assertNotIn("ddg", public)
        self.assertEqual(public["fdn"]["name"], "Foundations")
        self.assertEqual({r["code"] for r in answer["suggestions"]}, {"tfdn", "fdn"})
        self.assertEqual((known.reads, digital.reads, new.reads), (0, 1, 1))
        self.lookup()
        self.assertEqual((known.reads, digital.reads, new.reads), (0, 1, 1))
        self.assertNotIn("new", self.entries)
        self.loaded.return_value = scan_sets.cards._prepare({"cards": {}, "printings": {
            "ddg": {"one": printing("Now also released on paper", ["arena", "paper"])}}})
        latest = {row["code"]: row for row in self.lookup()["catalogue"]}
        self.assertEqual(latest["ddg"]["catalogue_source"], "local_index")
        self.assertNotIn("new", latest)

    def test_announced_set_reaches_release_date_and_registry_survives_missing_index(self):
        self.entries["emp"].update({"release_status": "announced", "released_at": "2000-01-01"})
        self.loaded.side_effect = FileNotFoundError("index missing")
        answer = self.lookup()
        public = {row["code"]: row for row in answer["catalogue"]}
        self.assertEqual(set(public), set(self.entries))
        self.assertEqual(public["emp"]["release_status"], "released")
        self.assertEqual(self.entries["emp"]["release_status"], "announced")

    def test_privacy_gate_precedes_photo_validation_and_lookup(self):
        for mode in ("collection", "audit", "token"):
            with self.subTest(mode=mode):
                self.assertApiError(403, self.lookup, "user2", mode=mode, photo=None)
        self.assertApiError(400, self.lookup, mode="bogus")
        self.assertApiError(400, self.lookup, mode="token", corners=CORNERS)
        self.catalogue.assert_not_called()
        self.inspect.assert_not_called()
        self.assertFalse(self.writes)
