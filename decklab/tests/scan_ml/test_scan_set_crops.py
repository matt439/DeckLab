"""Original-resolution model crops from synthetic card geometry only."""
import unittest
from io import BytesIO

from PIL import Image, ImageDraw

from decklab.lib.scan import set_crops as scan_set_crops


def _has_cv_numpy():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


def encode(image):
    buf = BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def glyph(draw, x, y):
    # An isolated capital E with the same dimensions as a printed footer capital.
    for box in ((0, 0, 2, 15), (0, 0, 10, 2), (0, 6, 8, 8), (0, 13, 10, 15)):
        draw.rectangle((x+box[0], y+box[1], x+box[2], y+box[3]), fill="white")


def card(*, missing=(), delimiter=True, lower_symbol=False, printed_border=False):
    image = Image.new("RGB", (1000, 1395), (30, 30, 30))
    draw = ImageDraw.Draw(image)
    if printed_border:
        draw.rectangle((40, 40, 959, 1280), fill=(98, 110, 130))
    cy = 1220 if lower_symbol else 824
    draw.rectangle((50, cy-40, 950, cy+40), fill=(220, 210, 180))
    draw.line((50, cy-33, 950, cy-33), fill="black", width=3)
    draw.line((50, cy+33, 950, cy+33), fill="black", width=3)
    draw.ellipse((870, cy-22, 919, cy+22), fill=(205, 40, 70))
    for x in (64, 87, 103, 119):
        glyph(draw, x, 1307)
    for x in (64, 81, 98, 144, 160):
        if x not in missing:
            glyph(draw, x, 1331)
    if delimiter:
        draw.ellipse((125, 1336, 130, 1341), fill="white")
    return image


@unittest.skipUnless(_has_cv_numpy(), "optional OpenCV set crop extraction")
class SetCropTests(unittest.TestCase):
    def test_entire_six_letter_code_survives_the_crop(self):
        import numpy as np

        with card(missing=(64, 81, 98, 144, 160), delimiter=False) as im:
            draw = ImageDraw.Draw(im)
            for x in (64, 81, 98, 115, 132, 149, 182, 198):
                glyph(draw, x, 1331)
            draw.ellipse((168, 1336, 173, 1341), fill="white")
            crop = scan_set_crops.patches(encode(im), None)["code"]
        ink_columns = np.any(crop[:, :, 0] > 140, axis=0)
        self.assertEqual(int(np.sum(np.diff(ink_columns.astype(int), prepend=0) == 1)), 6)

    def test_guide_filling_printed_border_can_correct_an_inset_outline(self):
        import numpy as np

        full = np.float32(((0, 0), (1, 0), (1, 1), (0, 1)))
        inset = np.float32(((.045, .023), (.96, .038), (.959, .962), (.041, .972)))
        with card(printed_border=True) as original:
            pixels = np.asarray(original)
            for turns in range(4):
                with self.subTest(turns=turns), Image.fromarray(np.rot90(pixels, turns)) as frame:
                    photo = encode(frame)
                    correct = scan_set_crops.patches(photo, full)
                    measured = scan_set_crops.patches(photo, inset)
                    for task in ("code", "symbol"):
                        np.testing.assert_array_equal(measured[task], correct[task])
                full = np.column_stack((full[:, 1], 1-full[:, 0]))
                inset = np.column_stack((inset[:, 1], 1-inset[:, 0]))

    def test_real_margins_and_perspective_keep_the_detected_outline(self):
        import cv2 as cv
        import numpy as np

        with card(printed_border=True) as original:
            data = np.array(original)
        full = np.float32(((0, 0), (1000, 0), (1000, 1395), (0, 1395)))
        for corners, background in (
            # Even a narrow, perfectly matching dark surround can have two
            # plausible borders. Preserve the measured outline in that case.
            (((5, 7), (995, 7), (995, 1388), (5, 1388)), (30, 30, 30)),
            (((20, 30), (980, 30), (980, 1365), (20, 1365)), (80, 40, 65)),
            (((10, 16), (984, 78), (940, 1382), (50, 1316)), (30, 30, 30)),
        ):
            with self.subTest(corners=corners):
                quad = np.float32(corners)
                frame = cv.warpPerspective(data, cv.getPerspectiveTransform(full, quad),
                                           original.size, borderValue=background)
                np.testing.assert_array_equal(scan_set_crops._guide_outline(cv, np, frame, quad), quad)

    def test_original_photo_corners_and_already_upright_guide(self):
        import numpy as np

        with card() as original, original.transpose(Image.Transpose.ROTATE_90) as rotated:
            normal = scan_set_crops.patches(encode(original), None)
            sideways = scan_set_crops.patches(encode(rotated), ((0, 1), (0, 0), (1, 0), (1, 1)))
            self.assertEqual(scan_set_crops.patches(encode(rotated), None), {})
        for result in (normal, sideways):
            self.assertEqual(result["code"].shape, (48, 128, 3))
            self.assertEqual(result["symbol"].shape, (96, 160, 3))
            self.assertTrue(np.allclose(result["symbol"][48, 80], (205, 40, 70), atol=3))
            red = np.max(np.abs(result["symbol"].astype(int) - (205, 40, 70)), axis=2) < 12
            self.assertGreater(np.count_nonzero(red.any(axis=1)), 50)
            self.assertGreater(int((result["code"] > 210).sum()), 100)
        self.assertLess(np.abs(normal["symbol"].astype("float32") - sideways["symbol"]).mean(), 5)

    def test_left_or_middle_letter_and_separator_can_be_missing(self):
        import numpy as np

        def word_pixels(missing):
            with card(missing=missing, delimiter=False) as im:
                return scan_set_crops.patches(encode(im), None)["code"][:, :, 0] > 180

        original, left, middle = (word_pixels(missing) for missing in ((), (64,), (81,)))
        self.assertGreater(np.count_nonzero(original[:, :45]), 60)
        self.assertLess(np.count_nonzero(left[:, :45]), 10)
        self.assertGreater(np.count_nonzero(left[:, 80:]), 60)
        self.assertLess(np.count_nonzero(middle[:, 56:67]), 6)
        with card(missing=(64, 81, 98), delimiter=False) as im:
            self.assertNotIn("code", scan_set_crops.patches(encode(im), None))

    def test_low_type_line_and_missing_geometry(self):
        with card(lower_symbol=True) as im:
            result = scan_set_crops.patches(encode(im), None)
            self.assertEqual(tuple(result["symbol"][48, 80]), (205, 40, 70))
        with Image.new("RGB", (490, 680), "gray") as empty:
            self.assertEqual(scan_set_crops.patches(encode(empty), None), {})
        self.assertEqual(scan_set_crops.patches(b"broken image", None), {})
        self.assertEqual(scan_set_crops.patches(b"", None), {})

    def test_ink_height_uses_card_pixels_inside_the_scene(self):
        with card() as original:
            for width, expect_code, expect_symbol in ((488, True, True), (320, False, True), (240, False, False)):
                height = round(original.height * width / original.width)
                small = original.resize((width, height), Image.Resampling.LANCZOS)
                with Image.new("RGB", (980, 1000), "gray") as scene:
                    scene.paste(small, (100, 100))
                    corners = tuple((x/scene.width, y/scene.height) for x, y in
                                    ((100, 100), (100+width, 100), (100+width, 100+height), (100, 100+height)))
                    found = scan_set_crops.patches(encode(scene), corners)
                    self.assertEqual("code" in found, expect_code)
                    self.assertEqual("symbol" in found, expect_symbol)

    def test_wholly_reflective_rectangle_abstains_but_printed_detail_survives(self):
        with card() as im:
            draw = ImageDraw.Draw(im)
            draw.rectangle((865, 799, 925, 849), fill=(245, 246, 249))
            self.assertEqual(set(scan_set_crops.patches(encode(im), None)), {"code"})
            # A pale rectangular emblem can carry a small printed device.
            draw.line((889, 817, 901, 832), fill=(105, 104, 100), width=3)
            self.assertIn("symbol", scan_set_crops.patches(encode(im), None))
        with card() as im:
            ImageDraw.Draw(im).rectangle((890, 798, 899, 850), fill=(245, 246, 249))
            self.assertIn("symbol", scan_set_crops.patches(encode(im), None))
