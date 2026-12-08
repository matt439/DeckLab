"""On-demand edition comparison, public-reference cache coverage and scanner permissions."""
import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from decklab.lib import cards, feature_routes, scan_image
from decklab.lib import scan_printing_review as review
from decklab.lib.api import collection_scan, scan_printings
from decklab.tests.test_collection_edit import CollectionEditTestCase

PHOTO = base64.b64encode(scan_image.png(["FDN EN"], scale=2)).decode("ascii")
CORNERS = [[-.14, .01], [.99, .01], [.99, .99], [.01, .99]]


class TestPrintingReferences(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(cards, "IMAGES_DIR", Path(tmp)))
        self.enterContext(patch.dict(review._missing_until, clear=True))
        self.rows = [{"set": "fdn", "collector_number": str(i), "image_normal": "catalogue",
                      "illustration_id": "other"} for i in range(6)]
        self.fetched = []

    def put(self, code, number, size, **kwargs):
        path = cards.image_cache_path(code, number, size)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"reference")
        self.fetched.append((code, number, size))
        return path

    def test_cache_warms_in_batches_with_known_art_first_and_no_photo_in_download(self):
        self.rows[-1]["illustration_id"] = "observed"
        with patch.object(review, "MAX_DOWNLOADS", 2), patch.object(cards, "image_path", side_effect=self.put) as fetch:
            refs, more, offline = review._references(self.rows, {"illustration_id": "observed"})
            self.assertEqual([number for _, number, _ in refs], ["5", "0"])
            self.assertTrue(more)
            self.assertFalse(offline)
            for call in fetch.call_args_list:
                self.assertLessEqual(call.kwargs["timeout"], review.DOWNLOAD_SECONDS)
                self.assertEqual(call.kwargs["max_bytes"], review.MAX_IMAGE_BYTES)
            self.assertEqual(len(review._references(self.rows, {})[0]), 4)
            self.assertEqual(len(review._references(self.rows, {})[0]), 6)
            self.assertFalse(review._references(self.rows, {})[1])
        self.assertEqual(len(self.fetched), 6)

    def test_missing_gallery_entry_gracefully_advances_and_offline_uses_cached_refs(self):
        def absent(code, number, size, **options):
            if number == "0":
                raise HTTPError("test", 404, "gone", {}, None)
            return self.put(code, number, size, **options)

        with patch.object(review, "MAX_DOWNLOADS", 1), patch.object(cards, "image_path", side_effect=absent):
            self.assertEqual(review._references(self.rows, {}), ([], True, False))
            self.assertEqual(review._references(self.rows, {})[0][0][1], "1")
        with patch.object(cards, "image_path", side_effect=OSError("offline")):
            refs, more, offline = review._references(self.rows, {})
            self.assertEqual([r[1] for r in refs], ["1"])
            self.assertFalse(more)
            self.assertTrue(offline)

    def test_back_face_uses_only_back_images_and_the_back_illustration(self):
        self.rows[-2]["image_normal-back"] = self.rows[-1]["image_normal-back"] = "back"
        self.rows[-1]["illustration_id_back"] = "night"
        with patch.object(review, "MAX_DOWNLOADS", 1), patch.object(cards, "image_path", side_effect=self.put):
            refs, more, _ = review._references(self.rows, {"face": 1, "illustration_id": "night"})
            self.assertEqual(refs[0][1], "5")
            self.assertEqual(self.fetched, [("fdn", "5", "normal-back")])
            self.assertTrue(more)

    def test_large_gallery_bounds_in_memory_and_cold_downloads(self):
        self.assertEqual(review._sample(self.rows, 3), [self.rows[0], self.rows[2], self.rows[5]])
        with patch.object(review, "MAX_REFERENCES", 3), patch.object(cards, "image_path", side_effect=self.put):
            self.assertEqual(len(review._references(self.rows, {})[0]), 3)
        self.assertEqual(len(self.fetched), 3)

    def test_partial_set_and_art_together_find_a_reference_beyond_the_limit(self):
        self.rows += [dict(self.rows[0], collector_number=str(i)) for i in range(6, 80)]
        self.rows[-2]["illustration_id"] = "observed"
        with patch.object(review, "MAX_REFERENCES", 8), patch.object(review, "MAX_DOWNLOADS", 1), \
                patch.object(cards, "image_path", side_effect=self.put):
            fields = {"set": "fdn"}
            keys = {(p["set"], p["collector_number"]) for p in self.rows}
            footer = {key for key in keys if review._matches_footer(key, fields)}
            refs, more, _ = review._references(self.rows, {"illustration_id": "observed"}, footer)
            self.assertTrue(more)
            self.assertEqual([r[:2] for r in refs], [("fdn", "78")])

    def test_second_illustration_on_a_single_side_uses_front_reference_pictures(self):
        self.rows[-1]["illustration_id_front_alt"] = "second-art"
        art = {"set": "fdn", "collector_number": "5", "face": 1, "illustration_id": "second-art"}
        with patch.object(review, "MAX_DOWNLOADS", 1), patch.object(cards, "image_path", side_effect=self.put):
            review._references(self.rows, art)
        self.assertEqual(self.fetched, [("fdn", "5", "normal")])

    def test_oversized_or_incomplete_download_never_enters_cache(self):
        dest = cards.IMAGES_DIR / "ref.jpg"
        for headers in ({"Content-Length": "99"}, {}):
            response = io.BytesIO(b"x" * 20)
            response.headers = headers
            with self.subTest(headers=headers), patch.object(cards, "_open_url", return_value=response):
                with self.assertRaises(OSError):
                    cards._download("test", dest, max_bytes=10)
                self.assertEqual(list(dest.parent.iterdir()), [])

    def test_partial_number_requires_complete_reference_coverage_and_preserves_twins(self):
        self.enterContext(patch.object(review.scan_printing_match, "available", return_value=True))
        self.enterContext(patch.object(review.scan_set_model, "catalogue", return_value={}))
        keys = [("one", "23"), ("two", "23")]
        rows = {k: {"set": k[0], "collector_number": k[1], "illustration_id": "shared"} for k in keys}
        self.enterContext(patch.object(review, "paper_for", return_value=rows))
        refs = self.enterContext(patch.object(review, "_references"))
        marks = self.enterContext(patch.object(review.scan_printing_match, "confirm_marks", return_value=keys[0]))
        def confirm(**fields):
            return review.confirm_partial(b"photo", "Named Card", fields, CORNERS)
        refs.return_value = ([(*keys[0], Path("one.jpg"))], False, True)
        self.assertIsNone(confirm(numbers=["23"]))
        marks.assert_not_called()
        refs.return_value = (refs.return_value[0] + [(*keys[1], Path("two.jpg"))], False, False)
        self.assertEqual(confirm(numbers=["23"]), rows[keys[0]])
        self.assertIsNone(confirm(numbers=["23"], sets=["ONE"]))
        self.assertIsNone(confirm(numbers=["23", "24"]))
        for twin in [("plst", "ONE-23"), ("mb2", "81"), ("pone", "23p")]:
            with self.subTest(twin=twin):
                rows[twin] = dict(rows[keys[0]], set=twin[0], collector_number=twin[1])
                self.assertIsNone(confirm(numbers=["23"]))
                if twin[0] != "plst":
                    refs.return_value = ([(*twin, Path("twin.jpg"))], False, False)
                    marks.return_value = twin
                    self.assertIsNone(confirm(numbers=[twin[1]]))
                    refs.return_value = ([(*key, Path("ref.jpg")) for key in keys], False, False)
                    marks.return_value = keys[0]
                del rows[twin]


class TestPrintingReviewApi(CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(review, "available", return_value=True))
        self.enterContext(patch.object(review.scan_visual, "identify", return_value=None))
        self.footer = self.enterContext(patch.object(review.scan_printing_footer, "evidence", return_value={}))
        self.marks = self.enterContext(patch.object(review.scan_set_model, "inspect_details", return_value=({}, {}, {})))
        self.refs = self.enterContext(patch.object(review, "_references", return_value=([("fdn", "227", Path("ref.jpg"))], True, False)))
        self.rank = self.enterContext(patch.object(review.scan_printing_match, "rank", return_value=([("fdn", "227")], 1)))

    def compare(self, profile="matt", **data):
        return self.call(scan_printings.compare, profile, **{"space": "home", "name": "Llanowar Elves", "photo": PHOTO, **data})

    def use_printings(self, rows):
        index = {(p["set"], p["collector_number"]): p for p in rows}
        self.enterContext(patch.object(cards, "named_printing_keys", return_value=list(index)))
        self.enterContext(patch.object(cards, "printing", side_effect=lambda s, n: index[(s, n)]))

    def test_a_playable_reversible_card_keeps_its_back_face_for_review(self):
        art = {"name": "Ghalta, Primal Hunger", "layout": "reversible_card", "face": 1,
               "set": "sld", "collector_number": "1124", "illustration_id": "other-side"}
        self.assertEqual(review._face_hint(art["name"], {"candidates": [art]}), art)

    def test_route_and_partial_choices_require_confirmation_even_for_one_result(self):
        route = ("collection", "scan", "printings")
        self.assertEqual(feature_routes.declared_access("POST", route), "cards-audit")
        self.assertEqual(feature_routes.route_tables()[1][route], (scan_printings.compare, collection_scan.MAX_SCAN_BODY))
        with patch.object(collection_scan, "_owned_counts", side_effect=AssertionError("no private counts")):
            result = self.compare(corners=CORNERS)
        self.assertEqual(self.rank.call_args.args[2], CORNERS)
        self.assertEqual(result["compared"], 1)
        self.assertGreater(result["total"], result["compared"])
        self.assertTrue(result["more_references"])
        self.assertIn("Compare again", result["message"])
        p, = result["proposals"]
        self.assertEqual((p["how"], p["finish"], p["language"], p["owned"]), ("printing comparison", "", "", None))
        self.assertEqual(p["finishes"], ["nonfoil", "foil"])
        self.assertEqual(self.writes, [])

    def test_conflicting_image_and_footer_stay_separate_choices(self):
        self.footer.return_value = {"set": "m19", "number": "314"}
        result = self.compare(corners=CORNERS)
        self.assertEqual([(p["set"], p["footer_match"], p["image_match"]) for p in result["proposals"]],
                         [("m19", True, False), ("fdn", False, True)])
        self.assertIn("different printings", result["message"])
        self.assertEqual(result["matched_footer"], {"set": "m19", "number": "314"})
        self.assertTrue(all(p["how"] == "printing comparison" and p["finish"] == "" for p in result["proposals"]))

    def test_cold_offline_still_offers_the_rectified_collector_text(self):
        self.footer.return_value = {"set": "fdn", "number": "227"}
        self.refs.return_value = ([], False, True)
        result = self.compare(corners=CORNERS)
        self.assertEqual(result["compared"], 0)
        p, = result["proposals"]
        self.assertTrue(p["footer_match"])
        self.assertFalse(p["image_match"])
        self.assertIn("temporarily unavailable", result["message"])
        self.assertTrue(result["references_unavailable"])
        self.assertFalse(result["more_references"])
        self.rank.assert_not_called()

    def test_model_evidence_ranks_review_candidates_without_choosing_a_printing(self):
        self.marks.return_value = ({"symbol": ("m19",)}, {"symbol": "present"}, {})
        answer = self.compare(corners=CORNERS)
        self.assertEqual([p["set"] for p in answer["proposals"]][:2], ["fdn", "m19"])
        self.assertEqual(answer["proposals"][1]["set_model_cues"], ["symbol"])
        self.assertNotIn("set_model_cues", answer["proposals"][0])
        self.marks.return_value[0]["code"] = ("m19",)
        answer = self.compare(corners=CORNERS)
        self.assertEqual([p["set"] for p in answer["proposals"]][:2], ["m19", "fdn"])
        self.assertEqual(set(answer["proposals"][0]["set_model_cues"]), {"code", "symbol"})
        self.assertEqual(self.writes, [])
        self.assertTrue(all(p["finish"] == "" and p["language"] == "" for p in answer["proposals"]))
        self.footer.return_value = {"set": "fdn", "number": "227"}
        answer = self.compare(corners=CORNERS)
        self.assertEqual(answer["proposals"][0]["set"], "fdn")
        self.assertTrue(answer["proposals"][0]["footer_match"])

    def test_models_can_suggest_original_and_list_reprint_without_a_reference(self):
        original = {"name": "Test Card", "set": "fdn", "collector_number": "35"}
        self.use_printings([original, dict(original, set="plst", collector_number="FDN-35")])
        self.marks.return_value = ({"code": ("fdn",)}, {"code": "present"}, {})
        self.refs.return_value = ([], False, True)
        result = review.review(b"photo", "Test Card", CORNERS)
        self.assertEqual([p["set"] for p in result["proposals"]], ["fdn", "plst"])
        self.assertTrue(all(p["set_model_cues"] == ["code"] for p in result["proposals"]))
        self.assertNotIn("matched_footer", result)

    def test_catalogue_only_options_follow_the_aligned_reference_and_remain_explicit(self):
        self.marks.return_value = ({}, {"code": "present", "symbol": "present"}, {
            "code": {"label": "m19", "catalogue_matches": ["m19"], "confidence": .99},
            "symbol": {"label": "abcdef", "catalogue_matches": ["m19"], "confidence": .99}})
        result = self.compare(corners=CORNERS)
        base, manual = result["proposals"][:2]
        self.assertEqual((base["set"], manual["set"]), ("fdn", "m19"))
        self.assertEqual(set(manual["catalogue_cues"]), {"code", "symbol"})
        self.assertNotIn("set_model_cues", manual)
        self.assertEqual(manual["finish"], "")
        self.assertEqual(result["observed_set_marks"]["code"]["label"], "m19")
        self.assertFalse(self.writes)

    def test_disagreeing_plausible_learned_marks_keep_both_manual_choices_offline(self):
        self.marks.return_value = ({"code": ("fdn",), "symbol": ("m19",)},
                                   {"code": "present", "symbol": "present"}, {})
        self.refs.return_value = ([], False, True)
        answer = self.compare(corners=CORNERS)
        self.assertEqual([p["set"] for p in answer["proposals"][:2]], ["fdn", "m19"])
        self.assertEqual([p["conflicting_set_cues"] for p in answer["proposals"][:2]], [["code"], ["symbol"]])
        self.assertTrue(all("set_model_cues" not in p for p in answer["proposals"]))
        self.assertIn("different editions", answer["message"])

    def test_visible_modern_footer_leads_even_if_older_namesakes_can_be_unmarked(self):
        old = {"name": "Test Card", "set": "lea", "collector_number": "11"}
        beta = dict(old, set="leb")
        newer = dict(old, set="fdn", collector_number="420")
        self.use_printings([old, beta, newer])
        self.marks.return_value = ({"code": ("fdn",)}, {"symbol": "absent", "code": "present"},
                                   {"code": {"label": "fdn", "catalogue_matches": [], "confidence": .99}})
        self.footer.return_value = {"number": "420", "set": "fdn"}
        self.refs.return_value = ([], False, True)
        answer = review.review(b"photo", "Test Card", CORNERS)
        self.assertEqual(answer["symbol_state"], "unmarked")
        self.assertEqual([p["set"] for p in answer["proposals"]], ["fdn", "lea", "leb"])
        self.assertEqual([p["set_name"] for p in answer["unmarked_choices"]],
                         ["Limited Edition Alpha", "Limited Edition Beta"])

    def test_an_art_hint_reorders_but_never_hides_a_namesakes_manual_unmarked_options(self):
        keys = {("lea", "2"): {"name": "Test", "illustration_id": "first", "released_at": "1993-08"},
                ("leb", "2"): {"name": "Test", "illustration_id": "second", "released_at": "1993-10"}}
        choices = review.unmarked_choices("Test", keys, {"illustration_id": "second"})
        self.assertEqual([p["set"] for p in choices], ["leb", "lea"])
        choices = review.unmarked_choices("Test", keys, {"illustration_id": "an unrelated illustration"})
        self.assertEqual([p["set"] for p in choices], ["lea", "leb"])

    def test_automatic_unmarked_suggestions_respect_a_separately_blank_footer(self):
        original = {"name": "Test Card", "set": "leb", "collector_number": "24"}
        self.use_printings([original, dict(original, set="new")])
        registry = {code: {"footer": {"can_be_absent": code == "leb"},
                           "symbol": {"can_be_absent": True, "status": "conditional"}}
                    for code in ("leb", "new")}
        self.marks.return_value = ({}, {"symbol": "absent", "code": "absent"}, {})
        self.refs.return_value = ([], False, True)
        with patch.object(review.scan_set_model, "catalogue", return_value=registry):
            result = review.review(b"photo", "Test Card", CORNERS)
        self.assertEqual([p["set"] for p in result["proposals"]], ["leb"])
        self.assertEqual({p["set"] for p in result["unmarked_choices"]}, {"leb", "new"})

    def test_partial_footer_offers_original_and_list_editions_even_without_reference_images(self):
        original = {"name": "Test Card", "set": "fdn", "collector_number": "007a"}
        sibling = dict(original, set="plst", collector_number="FDN-007a")
        other = dict(original, set="blc", collector_number="22")
        self.refs.return_value = ([], False, True)
        self.use_printings([other, original, sibling])
        for fields in ({"set": "fdn"}, {"number": "7a"}, {"set": "fdn", "number": "7a"}):
            with self.subTest(fields=fields):
                self.footer.return_value = fields
                answer = review.review(b"fixture", "Test Card", CORNERS)
                result = answer["proposals"]
                self.assertEqual(answer["matched_footer"], fields)
                self.assertEqual([p["set"] for p in result], ["fdn", "plst"])
                self.assertTrue(all(p["footer_match"] == (len(fields) == 2) for p in result))
                self.assertTrue(all(p.get("footer_part") == (next(iter(fields)) if len(fields) == 1 else None)
                                    for p in result))
                self.assertTrue(all(p["finish"] == "" and p["how"] == "printing comparison" for p in result))
        self.footer.return_value = {"set": "fdn", "number": "22"}
        answer = review.review(b"fixture", "Test Card", CORNERS)
        self.assertEqual(answer["proposals"], [])
        self.assertNotIn("matched_footer", answer)

    def test_broad_partial_clue_keeps_a_conflicting_image_choice_in_the_shortlist(self):
        paper = [{"name": "Test Card", "set": "fdn", "collector_number": str(i)} for i in range(18)]
        paper.append(dict(paper[0], set="blc"))
        self.footer.return_value = {"set": "fdn"}
        self.rank.return_value = ([("blc", "0"), *(("fdn", str(i)) for i in range(13))], 14)
        self.use_printings(paper)
        result = review.review(b"fixture", "Test Card", CORNERS)
        self.assertEqual(len(result["proposals"]), review.MAX_CHOICES)
        self.assertIn("Read set code FDN", result["message"])
        self.assertIn("different printings", result["message"])
        alternative = next(p for p in result["proposals"] if p["set"] == "blc")
        self.assertTrue(alternative["image_match"])
        self.assertFalse(alternative["footer_match"])
        self.assertNotIn("footer_part", alternative)

    def test_collector_number_can_find_a_same_name_rules_variant(self):
        self.footer.return_value = {"number": "49d"}
        self.rank.return_value = ([], 0)
        result = self.compare(name="Very Cryptic Command", corners=CORNERS)
        p, = result["proposals"]
        self.assertEqual((p["set"], p["collector_number"], p["footer_part"]), ("ust", "49d", "number"))
        self.assertEqual(result["matched_footer"], {"number": "49d"})

    def test_permissions_checked_before_photo_model_or_catalogue(self):
        with self.as_("user1"):
            self.assertApiError(403, self.compare, "user1", photo=None)
            self.assertTrue(self.compare("user1", audit=True)["ok"])
        with self.as_("user2"):
            self.assertApiError(403, self.compare, "user2", audit=True, photo=None, contains="That collection isn't public.")
            self.assertTrue(self.compare("user2", audit=True, space="user2")["ok"])
        self.assertEqual(self.rank.call_count, 2)

    def test_bad_input_and_unknown_card_never_fetch_references(self):
        for corners in (False, [False] * 4, [[0, 0]] * 4, [[0, 0], [1, 1], [0, 1], [1, 0]],
                        [[float("nan"), 0], *CORNERS[1:]], [[0, 1.2], *CORNERS[1:]]):
            with self.subTest(corners=corners):
                self.assertApiError(400, self.compare, corners=corners)
        self.assertApiError(400, self.compare, name="Unknown Example Card")
        self.assertApiError(400, self.compare, audit="1")
        self.assertApiError(400, self.compare, photo="broken!")
        self.refs.assert_not_called()

    def test_disabled_busy_and_no_geometrical_match(self):
        with patch.object(review, "available", return_value=False):
            self.assertApiError(503, self.compare, contains="by eye")
        with scan_printings._review_lock:
            self.assertApiError(429, self.compare)
        self.rank.return_value = ([], 1)
        answer = self.compare()
        self.assertEqual(answer["proposals"], [])
        self.assertIn("No close visual match", answer["message"])
        self.assertFalse(self.writes)
