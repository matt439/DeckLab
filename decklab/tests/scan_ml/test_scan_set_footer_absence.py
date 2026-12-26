"""A visible old credit panel and a missing modern footer carry different information."""
import unittest

from decklab.lib.scan import set_footer_absence as scan_set_footer_absence


def _has_cv_numpy():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


@unittest.skipUnless(_has_cv_numpy(), "optional scanner image libraries")
class TestLegacyCredit(unittest.TestCase):
    def test_credit_requires_surrounding_paper_print_ink_and_correct_geometry(self):
        import cv2 as cv
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont

        source = np.full((1395, 1000, 3), 24, np.uint8)
        tint = np.int16([92, 125, 104])
        texture = np.random.default_rng(71).integers(-9, 10, (160, 920, 1), dtype=np.int16)
        source[1178:1338, 40:960] = tint + texture
        image = Image.fromarray(source)
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=18)
        for i, letter in enumerate("Example Artist"):
            draw.text((175+19*i, 1282), letter, fill=(224, 231, 227), font=font, anchor="lt")
        original = np.asarray(image)
        matrix = np.eye(3)
        read = scan_set_footer_absence.patch(cv, np, original, matrix)
        self.assertEqual(read.shape, (48, 128, 3))
        self.assertIsNone(scan_set_footer_absence.patch(cv, np, source, matrix))
        glare = original.copy()
        glare[1303:1337, 42:210] = 253
        self.assertIsNone(scan_set_footer_absence.patch(cv, np, glare, matrix))
        # The camera clipped the old credit at its left edge. Border replication
        # during rectification cannot stand in for the missing physical region.
        self.assertIsNone(scan_set_footer_absence.patch(cv, np, original[:, 120:], np.float64(
            ((1, 0, 120), (0, 1, 0), (0, 0, 1)))))
