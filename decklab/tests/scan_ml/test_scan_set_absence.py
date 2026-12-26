"""A missing crop and a clear, visibly unmarked type line carry different evidence."""
from io import BytesIO
import unittest

from PIL import Image, ImageDraw, ImageFont

from decklab.lib.scan import set_crops as scan_set_crops


def _has_cv_numpy():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


def front(mark=None, *, type_text=True):
    width, height = scan_set_crops.CARD_SIZE
    im = Image.new("RGB", (width, height), (24, 22, 20))
    draw = ImageDraw.Draw(im)
    draw.rectangle((47, 42, 952, 1345), fill=(136, 161, 148))
    draw.rectangle((102, 149, 898, 770), fill=(81, 100, 117), outline=(22, 24, 24), width=5)
    draw.rectangle((109, 832, 890, 1268), fill=(219, 211, 185), outline=(41, 40, 38), width=4)
    if type_text:
        draw.text((99, 780), "Summon Swans", font=ImageFont.load_default(size=32),
                  anchor="lt", fill=(35, 39, 34))
    if mark == "ink":
        draw.polygon(((801, 789), (874, 778), (847, 819), (835, 797)), fill=(34, 36, 30))
    elif mark == "fragment":
        draw.rectangle((845, 798, 848, 801), fill=(26, 26, 26))
    elif mark == "glare":
        draw.rectangle((791, 775, 884, 824), fill=(249, 250, 250))
    return im


def png(im):
    buf = BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


@unittest.skipUnless(_has_cv_numpy(), "optional OpenCV contextual set cues")
class SetAbsenceTests(unittest.TestCase):
    corners = ((0., 0.), (1., 0.), (1., 1.), (0., 1.))

    def test_wide_legacy_rim_requires_its_bottom_edge_to_correct_an_inset_detector(self):
        import cv2 as cv
        import numpy as np

        with front() as im:
            draw = ImageDraw.Draw(im)
            for box in ((0, 0, 53, 1394), (948, 0, 999, 1394), (0, 0, 999, 59), (0, 1332, 999, 1394)):
                draw.rectangle(box, fill=(24, 22, 20))
            data = np.array(im)
        full = np.float32(self.corners) * np.float32((1000, 1395))
        inset = np.float32(((40, 28), (974, 36), (960, 1340), (48, 1337)))
        np.testing.assert_array_equal(scan_set_crops._guide_outline(cv, np, data, inset), full)
        # A broad blackout along the bottom can be a sleeve or a clipped
        # guide. Its other three straight rails alone do not establish a card.
        data[-120:] = (24, 22, 20)
        np.testing.assert_array_equal(scan_set_crops._guide_outline(cv, np, data, inset), inset)

    def test_attested_context_is_only_for_absence_aware_callers(self):
        with front() as im:
            photo = png(im)
        patches, contextual = scan_set_crops.cue_patches(photo, self.corners)
        self.assertIn("symbol", contextual)
        self.assertEqual(patches["symbol"].shape, (96, 160, 3))
        self.assertNotIn("symbol", scan_set_crops.patches(photo, self.corners))

    def test_unanchored_lower_rules_decoration_keeps_verified_regular_type_line(self):
        with front() as im:
            draw = ImageDraw.Draw(im)
            draw.rectangle((650, 1176, 949, 1255), fill=(201, 191, 173), outline=(37, 36, 35), width=4)
            draw.ellipse((874, 1197, 916, 1236), fill=(60, 64, 73))
            photo = png(im)
        # The isolated decoration resembles an expansion symbol. The lower
        # location has no printed type extending across the card.
        self.assertIn("symbol", scan_set_crops.patches(photo, self.corners))
        self.assertIn("symbol", scan_set_crops.cue_patches(photo, self.corners)[1])

    def test_printed_ink_glare_and_missing_type_context_do_not_attest_absence(self):
        for mark, type_text in (("ink", True), ("fragment", True), ("glare", True), (None, False)):
            with self.subTest(mark=mark, type_text=type_text), front(mark, type_text=type_text) as im:
                patches, contextual = scan_set_crops.cue_patches(png(im), self.corners)
                self.assertNotIn("symbol", contextual)
                if mark == "ink":
                    self.assertIn("symbol", patches)
        with Image.new("RGB", scan_set_crops.CARD_SIZE, (140, 160, 150)) as flat:
            self.assertNotIn("symbol", scan_set_crops.cue_patches(png(flat), self.corners)[1])

    def test_small_corner_error_still_locates_type_line_but_clipped_or_wrong_regions_do_not(self):
        import cv2 as cv
        import numpy as np

        with front() as im:
            a = np.array(im)
        original = np.float32(((0, 0), (1000, 0), (1000, 1395), (0, 1395)))
        target = np.float32(((115, 50), (851, 94), (822, 1066), (76, 1087)))
        size = (940, 1120)
        shift = np.float32(((4, -3), (-4, 5), (7, 2), (-2, -4)))
        def scan(actual, reported):
            rgb = cv.warpPerspective(a, cv.getPerspectiveTransform(original, actual), size,
                                     borderValue=(83, 56, 70))
            return scan_set_crops.cue_patches(png(Image.fromarray(rgb)), reported / np.float32(size))[1]

        self.assertIn("symbol", scan(target, target + shift))
        self.assertNotIn("symbol", scan(target, target + (0, 120)))
        clipped = target + np.float32((255, 0))
        self.assertNotIn("symbol", scan(clipped, clipped + shift))
        # A detector can report the sensor edge instead of the off-screen
        # corner. Both blank slots then need explicit human confirmation.
        clipped_left = target - np.float32((165, 0))
        clamped = np.clip(clipped_left, (0, 0), size).astype(np.float32)
        self.assertFalse(scan(clipped_left, clamped))
