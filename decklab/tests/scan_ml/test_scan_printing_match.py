"""Exact-printing suggestions compare geometric and local features without persisting a photo."""
import random
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from decklab.lib.scan.eval import printing_match as match
from decklab.tests.scan_ml.test_scan_set_crops import card as marked_card


def card_image(edition):
    """Invented art and rules shared by both references; only the printed marks differ."""
    width, height = match.SIZE
    image = Image.new("L", (width, height), 35)
    rng = random.Random(261)
    draw = ImageDraw.Draw(image)
    for _ in range(450):
        x, y = rng.randrange(30, width - 30), rng.randrange(60, height - 100)
        r = rng.randrange(2, 8)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=rng.randrange(20, 245))
    rng.seed(edition)
    for x0, y0, x1, y1 in ((340, 305, 396, 386), (12, 519, 152, 568)):
        draw.rectangle((x0, y0, x1, y1), fill=50)
        for _ in range(42):
            x, y = rng.randrange(x0, x1 - 4), rng.randrange(y0, y1 - 6)
            draw.rectangle((x, y, x + 4, y + 6), fill=240)
    return image


def jpeg(image):
    with BytesIO() as out:
        image.save(out, "JPEG", quality=84)
        return out.getvalue()


class PrintingMatchAvailability(unittest.TestCase):
    def test_no_optional_runtime_or_empty_upload(self):
        with patch.object(match, "_libraries", side_effect=ImportError):
            self.assertFalse(match.available())
            self.assertEqual(match.rank(b"photo", []), ([], 0))
        self.assertEqual(match.rank(b"", []), ([], 0))


@unittest.skipUnless(match.available(), "optional OpenCV printing matcher")
class PrintingMatchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.refs = []
        for n in (1, 2):
            path = self.root / f"{n}.jpg"
            with card_image(n) as im:
                path.write_bytes(jpeg(im))
            self.refs.append(("tst", str(n), path))

    def test_same_art_ranked_by_footer_and_symbol_under_roll_and_margin(self):
        photo = Image.new("L", (570, 760), 90)
        with card_image(2) as im:
            photo.paste(im, (80, 90))
        ranked, compared = match.rank(jpeg(photo.rotate(7)), self.refs)
        self.assertEqual(compared, 2)
        self.assertEqual(ranked, [("tst", "2"), ("tst", "1")])

    def test_aligned_printed_marks_distinguish_same_number_and_art_and_abstain_on_a_tie(self):
        with marked_card() as first, card_image(1) as art:
            first.paste(art.resize((750, 520)), (120, 130))
            with first.copy() as second:
                draw = ImageDraw.Draw(second)
                draw.rectangle((866, 797, 923, 850), fill=(220, 210, 180))
                draw.polygon(((870, 845), (917, 845), (894, 803)), fill="black")
                for x in (64, 81, 98):
                    draw.rectangle((x, 1331, x+10, 1346), fill="black")
                    draw.rectangle((x+4, 1331, x+7, 1346), fill="white")
                refs = []
                for code, example in (("one", first), ("two", second)):
                    path = self.root / (code + ".jpg")
                    path.write_bytes(jpeg(example))
                    refs.append((code, "23", path))
                photo = jpeg(second)
                self.assertEqual(match.confirm_marks(photo, refs), ("two", "23"))
                self.assertIsNone(match.confirm_marks(photo, refs[:1]))
                self.assertIsNone(match.confirm_marks(photo, [refs[1], ("twin", "23", refs[1][2])]))

    def test_oriented_quad_and_replaced_reference(self):
        with card_image(2) as im:
            photo = jpeg(im.transpose(Image.Transpose.ROTATE_90))
        corners = [(0., 1.), (0., 0.), (1., 0.), (1., 1.)]
        ranked, _ = match.rank(photo, self.refs, corners)
        self.assertEqual(ranked[0], ("tst", "2"))
        # A public cache replacement must invalidate the extracted descriptor.
        self.refs[1][2].write_bytes(b"truncated")
        ranked, compared = match.rank(photo, self.refs, corners)
        self.assertEqual((ranked, compared), ([("tst", "1")], 1))

    def test_degenerate_quad_and_featureless_photo_abstain(self):
        with card_image(1) as im:
            photo = jpeg(im)
        invalid = ([(0, 0)] * 4, [(0, 0), (1, 1), (0, 1), (1, 0)], [(float("nan"), 0)] * 4)
        for corners in invalid:
            self.assertEqual(match.rank(photo, self.refs, corners), ([], 0))
        with Image.new("L", match.SIZE, 128) as plain:
            self.assertEqual(match.rank(jpeg(plain), self.refs), ([], 0))
        self.assertEqual(match.rank(b"not an image", self.refs), ([], 0))

    def test_missing_oversized_and_undecodable_references_are_skipped(self):
        with Image.new("L", (4001, 128), 45) as wide:
            oversized = self.root / "oversized.jpg"
            oversized.write_bytes(jpeg(wide))
        bad = self.root / "bad.jpg"
        bad.write_bytes(b"corrupt")
        refs = self.refs + [("bad", "0", p) for p in (oversized, bad, self.root / "missing.jpg")]
        ranked, compared = match.rank(self.refs[0][2].read_bytes(), refs)
        self.assertEqual(compared, 2)
        self.assertEqual(ranked[0], ("tst", "1"))
