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


class TestPrintingReviewApi(CollectionEditTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(review, "available", return_value=True))
        self.enterContext(patch.object(review.scan_visual, "identify", return_value=None))
        self.footer = self.enterContext(patch.object(review.scan_printing_footer, "evidence", return_value=[]))
        self.refs = self.enterContext(patch.object(review, "_references", return_value=([("fdn", "227", Path("ref.jpg"))], True, False)))
        self.rank = self.enterContext(patch.object(review.scan_printing_match, "rank", return_value=([("fdn", "227")], 1)))

    def compare(self, profile="matt", **data):
        return self.call(scan_printings.compare, profile, **{"space": "home", "name": "Llanowar Elves", "photo": PHOTO, **data})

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
        self.footer.return_value = [("m19", "314")]
        result = self.compare(corners=CORNERS)
        self.assertEqual([(p["set"], p["footer_match"], p["image_match"]) for p in result["proposals"]],
                         [("m19", True, False), ("fdn", False, True)])
        self.assertIn("different printings", result["message"])
        self.assertTrue(all(p["how"] == "printing comparison" and p["finish"] == "" for p in result["proposals"]))

    def test_cold_offline_still_offers_the_rectified_collector_text(self):
        self.footer.return_value = [("fdn", "227")]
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
