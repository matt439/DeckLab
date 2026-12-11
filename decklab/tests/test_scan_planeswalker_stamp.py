"""One photographed overprint distinguishes only the two reference corners actually read."""
from io import BytesIO
from pathlib import Path
import hashlib
import random
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFilter

from decklab.lib import scan_planeswalker_stamp as stamp, scan_printing_match

PLAIN = ("tst", "123")
MARKED = ("plst", "TST-123")
CORNERS = [(0, 0), (1, 0), (1, 1), (0, 1)]


def front(marked):
    im = Image.new("L", (630, 876), 23)
    # Fine variations in the dark border of the legible photograph.
    rng = random.Random(31)
    for y in range(787, 864):
        for x in range(3, 150):
            im.putpixel((x, y), rng.randrange(18, 29))
    draw = ImageDraw.Draw(im)
    draw.rectangle((39, 741, 580, 813), fill=188)
    draw.text((45, 820), "123/300 R", fill=232)
    draw.text((45, 835), "TST - EN", fill=232)
    if marked:
        draw.polygon([(16, 828), (19, 830), (20, 824), (23, 830), (25, 820),
                      (27, 830), (30, 824), (31, 831), (34, 828), (33, 834),
                      (29, 837), (25, 844), (22, 837), (17, 834)], fill=230)
    return im


def encode(im):
    with BytesIO() as out:
        im.save(out, "PNG")
        return out.getvalue()


class StampReferenceTests(unittest.TestCase):
    def test_does_not_compare_a_missing_opponent_or_an_unrelated_printing(self):
        for refs in ({PLAIN: "missing"}, {MARKED: None, PLAIN: "missing"},
                     {("mb1", "123"): "missing", PLAIN: "missing"}):
            result = stamp.read_stamp(b"frame", CORNERS, references=refs)
            self.assertEqual((result["state"], result["excludes"]), ("unreadable", []))
            self.assertEqual(result["frame_sha256"], hashlib.sha256(b"frame").hexdigest())


@unittest.skipUnless(scan_printing_match.available(), "optional OpenCV printing matcher")
class StampPixelTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.refs = {PLAIN: directory/"plain.png", MARKED: directory/"marked.png"}
        for key, path in self.refs.items():
            with front(key == MARKED) as im:
                path.write_bytes(encode(im))

    def test_each_side_reads_its_glyph_or_visible_paper_and_keeps_unknown_siblings(self):
        for winner, loser, state in ((MARKED, PLAIN, "present"), (PLAIN, MARKED, "absent")):
            with self.subTest(state=state), front(winner == MARKED) as card:
                # Return original image coordinates even after translating and rotating a card.
                scene = Image.new("L", (1110, 760), 77)
                scene.paste(card.transpose(Image.Transpose.ROTATE_90), (81, 54))
                corners = [(81/1110, 683/760), (81/1110, 54/760),
                           (956/1110, 54/760), (956/1110, 683/760)]
                photo = encode(scene)
                result = stamp.read_stamp(photo, corners, references={**self.refs, ("mb1", "5"): None})
                self.assertEqual(result["state"], state)
                self.assertEqual((result["supports"], result["excludes"]), (["/".join(winner)], ["/".join(loser)]))
                self.assertTrue(all(892 < x < 940 and 641 < y < 678 for x, y in result["source_quad_px"]))
                self.assertEqual(result["frame_sha256"], hashlib.sha256(photo).hexdigest())

    def test_masked_clipped_bright_blurred_and_mislocated_corners_withhold(self):
        with front(True) as clear:
            for shade in (0, 23, 255):
                with self.subTest(shade=shade), clear.copy() as im:
                    ImageDraw.Draw(im).rectangle((5, 816, 42, 851), fill=shade)
                    self.assertEqual(stamp.read_stamp(encode(im), CORNERS, references=self.refs)["state"], "unreadable")
            photo = encode(clear)
            for corners in (None, [(0, 0)]*4, [(x-.14, y) for x, y in CORNERS], list(reversed(CORNERS))):
                self.assertEqual(stamp.read_stamp(photo, corners, references=self.refs)["state"], "unreadable")
            self.assertEqual(stamp.read_stamp(encode(clear.filter(ImageFilter.GaussianBlur(5))), CORNERS,
                                              references=self.refs)["state"], "unreadable")

    def test_a_flat_cover_with_compression_ringing_does_not_establish_visible_plain_paper(self):
        with front(True) as covered:
            draw = ImageDraw.Draw(covered)
            draw.rectangle((6, 816, 42, 851), fill=20)
            # A minority of ringing pixels passed the original 5th/97th percentile
            # texture test on three masked JPEGs of the physical C21 pair.
            for x in range(15, 37):
                draw.point((x, 827), fill=30)
                draw.point((x, 838), fill=25)
            self.assertEqual(stamp.read_stamp(encode(covered), CORNERS, references=self.refs)["state"], "unreadable")

    def test_a_smoothly_shaded_cover_cannot_establish_an_absent_mark(self):
        with front(True) as covered:
            # The entire crown is covered. The variation comes from illumination
            # across the cover, and therefore cannot establish visible paper.
            for y in range(816, 852):
                for x in range(5, 43):
                    covered.putpixel((x, y), 16 + (2*(x-5) + y-816)//7)
            with BytesIO() as jpeg:
                covered.save(jpeg, "JPEG", quality=85)
                for photo in (encode(covered), jpeg.getvalue()):
                    result = stamp.read_stamp(photo, CORNERS, references=self.refs)
                    self.assertEqual((result["state"], result["excludes"]), ("unreadable", []))

    def test_an_unrelated_crown_can_only_veto_a_lone_plain_front(self):
        refs = {PLAIN: self.refs[PLAIN]}
        exemplar = self.refs[MARKED]
        for source in (MARKED, PLAIN):
            photo = self.refs[source].read_bytes()
            with patch.object(stamp, "cached_references", return_value={stamp.EXEMPLAR: exemplar}):
                result = stamp.read_stamp(photo, CORNERS, references=refs)
            self.assertEqual(result["supports"], [])
            if source == MARKED:
                self.assertEqual(result["kind"], "unmatched_planeswalker_stamp")
                self.assertEqual(result["excludes"], ["/".join(PLAIN)])
            else:
                self.assertEqual(result["state"], "unreadable")
            # If this is the exemplar's own family, hiding that reference or
            # catalogue row must also hide the view used by the generic veto.
            own = {("bro", "30"): self.refs[PLAIN]}
            with patch.object(stamp, "cached_references") as cache:
                self.assertEqual(stamp.read_stamp(photo, CORNERS, references=own)["state"], "unreadable")
                cache.assert_not_called()
            with patch.object(stamp, "cached_references", return_value={stamp.EXEMPLAR: None}):
                self.assertEqual(stamp.read_stamp(photo, CORNERS, references=refs)["state"], "unreadable")

    def test_missing_indistinguishable_or_wrong_reference_cannot_veto_an_edition(self):
        for winner in (MARKED, PLAIN):
            photo = self.refs[winner].read_bytes()
            for key in (MARKED, PLAIN):
                for path in (None, Path("missing-stamp-reference.jpg"), self.refs[PLAIN if key == MARKED else MARKED]):
                    with self.subTest(winner=winner, key=key, path=path):
                        result = stamp.read_stamp(photo, CORNERS, references={**self.refs, key: path})
                        self.assertEqual((result["state"], result["excludes"]), ("unreadable", []))
        with front(False) as labelled:
            ImageDraw.Draw(labelled).ellipse((15, 823, 31, 844), fill=230)
            self.refs[MARKED].write_bytes(encode(labelled))
            self.assertEqual(stamp.read_stamp(encode(labelled), CORNERS, references=self.refs)["state"], "unreadable")
