"""An unsupported title on uniform stock can be a bin label."""
from pathlib import Path
import tempfile
import unittest

from decklab.lib import scan_scene_text


class FlatLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            raise unittest.SkipTest("Pillow is unavailable")
        cls.image, cls.draw = Image, ImageDraw

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "front.png"

    def test_card_name_on_low_contrast_paper(self):
        for paper in ((201, 199, 180), (42, 40, 31)):
            with self.subTest(paper=paper), self.image.new("RGB", (672, 936), paper) as image:
                # Two tones on the page and small printed text at usual card-title height.
                image.paste(tuple(x + 8 for x in paper), (0, 0, 330, 936))
                self.draw.Draw(image).text((40, 49), "Llanowar Elves", fill=(20, 19, 18))
                image.save(self.path)
                self.assertTrue(scan_scene_text.is_flat_label(self.path))

    def test_coloured_art_and_dark_low_contrast_card_remain_eligible(self):
        for paper, ink in (((201, 198, 185), (201, 199, 79)), ((18, 20, 20), (38, 43, 39))):
            with self.subTest(paper=paper), self.image.new("RGB", (672, 936), paper) as image:
                for y in range(150, 590, 45):
                    image.paste(ink, (60, y, 600, y + 24))
                image.save(self.path)
                self.assertFalse(scan_scene_text.is_flat_label(self.path))

    def test_missing_corrupt_and_oversize_images_provide_no_veto(self):
        self.assertFalse(scan_scene_text.is_flat_label(self.path))
        self.path.write_bytes(b"not a picture")
        self.assertFalse(scan_scene_text.is_flat_label(self.path))
        with self.image.new("RGB", (4001, 18), (60, 60, 60)) as image:
            image.save(self.path)
        self.assertFalse(scan_scene_text.is_flat_label(self.path))
