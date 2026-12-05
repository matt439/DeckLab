"""Name-only scans can suggest similar cached art while keeping printing choice explicit."""
import random
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from decklab.lib import cards, scan, scan_art


def card_image(seed, sleeve=False):
    # Synthetic illustrations keep the orientation, spatial detail and colours
    # of an upright reference without checking copyrighted pictures into git.
    rng = random.Random(seed)
    with Image.frombytes("RGB", (10, 12), rng.randbytes(10 * 12 * 3)).resize((200, 280)) as image:
        if sleeve:
            framed = Image.new("RGB", image.size, "#282828")
            framed.paste(image.resize((172, 240)), (14, 20))
            image = framed
        with BytesIO() as out:
            image.save(out, "JPEG", quality=80)
            return out.getvalue()


class ScanArtTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(cards, "IMAGES_DIR", Path(root)))
        self.enterContext(patch.object(cards, "_download", side_effect=AssertionError("unexpected network fetch")))
        self.printings = [dict(name="Test Card", set="abc", collector_number=str(i), finishes=["nonfoil", "foil"])
                          for i in range(20)]
        self.printing_lookup = self.enterContext(patch.object(cards, "printings", return_value=self.printings))
        read = dict(name="Test Card", name_exact=True, numbers=[], sets=[], foil=False, language="")
        self.answer = dict(read=read, proposals=[scan._proposal(p, "Test Card", "name", read)
                                                for p in self.printings[:scan.MAX_NAME_ONLY]])

    def cache(self, index, image):
        p = self.printings[index]
        path = cards.image_cache_path(p["set"], p["collector_number"], "small")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(image)

    def test_sleeved_image_promotes_both_old_printings_with_the_same_art_for_review(self):
        self.cache(0, card_image(2))
        for index in (15, 19):
            self.cache(index, card_image(47))
        result = scan_art.review_choices(card_image(47, sleeve=True), self.answer)
        self.assertEqual([p["collector_number"] for p in result if p.get("similar_art")], ["15", "19"])
        self.assertTrue(all(p["how"] == "name" for p in result))
        self.assertEqual(result[2:], self.answer["proposals"])
        self.assertEqual([p["finish"] for p in result[:2]], ["nonfoil", "nonfoil"])

    def test_art_does_not_displace_textual_printing_evidence_or_infer_a_name(self):
        original = self.answer["proposals"]
        self.answer["read"]["name_exact"] = False
        self.assertIs(scan_art.review_choices(b"", self.answer), original)
        self.answer["read"]["name_exact"] = True
        original[0]["how"] = "name and number"
        self.assertIs(scan_art.review_choices(b"", self.answer), original)
        self.printing_lookup.assert_not_called()

    def test_complete_title_with_a_stray_mark_can_show_older_art_for_manual_review(self):
        self.answer["read"].update(name_exact=False, names=["Test Card Be"])
        self.cache(18, card_image(19))
        result = scan_art.review_choices(card_image(19), self.answer)
        self.assertEqual((result[0]["collector_number"], result[0]["how"]), ("18", "name"))
        self.assertTrue(result[0]["similar_art"])

    def test_shared_collector_number_still_has_two_number_matches_after_art_review(self):
        self.printings[1].update(set="xyz", collector_number="0")
        self.cache(0, card_image(4))
        self.cache(1, card_image(27))
        self.answer["read"]["numbers"] = ["0"]
        numbered = [scan._proposal(p, "Test Card", "name and number", self.answer["read"]) for p in self.printings[:2]]
        self.answer["proposals"] = numbered + self.answer["proposals"][2:]
        result = scan_art.review_choices(card_image(27), self.answer)
        self.assertEqual([(p["set"], p["how"], p.get("similar_art")) for p in result[:2]],
                         [("xyz", "name and number", True), ("abc", "name and number", None)])
        self.assertEqual(result[2:], self.answer["proposals"][2:])

    def test_unavailable_damaged_or_dissimilar_images_preserve_the_choices(self):
        photo = card_image(89)
        for reference in (None, b"broken file", card_image(12)):
            with self.subTest(reference_present=reference is not None):
                if reference:
                    self.cache(1, reference)
                self.assertIs(scan_art.review_choices(photo, self.answer), self.answer["proposals"])
        self.assertIs(scan_art.review_choices(b"unreadable", self.answer), self.answer["proposals"])

    def test_art_never_replaces_a_legible_but_unmatched_set_or_number(self):
        self.cache(19, card_image(34))
        for field, values in (("sets", ["XYZ"]), ("numbers", ["12"])):
            with self.subTest(field=field):
                self.answer["read"][field] = values
                self.assertIs(scan_art.review_choices(card_image(34), self.answer), self.answer["proposals"])
                self.answer["read"][field] = []

    def test_unreadable_title_with_literal_footer_and_art_identifies_the_printing(self):
        p = dict(self.answer["proposals"][0], how="number")
        self.answer.update(proposals=[p, dict(self.answer["proposals"][1], name="Fuzzy candidate")])
        self.answer["read"].update(name="Fuzzy candidate", name_exact=False, name_direct=False,
                                   sets=["ABC"], numbers=["0"])
        photo = card_image(45)
        self.cache(0, photo)
        self.assertEqual(scan_art.review_choices(photo, self.answer), [dict(p, how="art and number")])
        self.assertEqual(self.answer["read"]["name"], "Fuzzy candidate")
        self.assertEqual(self.answer["proposals"][0]["how"], "number")
        self.assertIs(scan_art.review_choices(card_image(231), self.answer), self.answer["proposals"])

    def test_matching_art_never_confirms_conflicting_text_or_ambiguous_footer(self):
        p = dict(self.answer["proposals"][0], how="number")
        photo = card_image(51)
        self.cache(0, photo)
        read = dict(self.answer["read"], name=None, name_exact=False, sets=["ABC"], numbers=["0"])
        for extra, observations in [
                ([], dict(name="A different title", name_direct=True)),
                ([], dict(sets=["A8C"])), ([], dict(numbers=[])), ([], dict(numbers=["0", "8"])),
                ([dict(p, set="plst", collector_number="ABC-0")], {}),
                ([dict(p, set="a8c")], {})]:
            with self.subTest(extra=extra, observations=observations):
                original = [p, *extra]
                self.assertIs(scan_art.review_choices(photo, dict(proposals=original, read=read | observations)), original)
