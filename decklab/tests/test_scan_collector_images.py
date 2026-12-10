"""Only low-light exposures with locally agreeing collector letters supply a denoised reading."""
from contextlib import closing
from importlib.util import find_spec
from io import BytesIO
import random
import unittest
from unittest.mock import patch

from decklab.lib import scan_collector_images as images


CORNERS = ((0., 0.), (1., 0.), (1., 1.), (0., 1.))


def exposure(*, seed=0, blur=False, bright=False, glare=False, number="0227", shift=(0, 0), lower_shift=0):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    scene = Image.new("L", images.CARD_SIZE, 210 if bright else 70)
    panel = Image.new("L", (225, 105), 28)
    draw = ImageDraw.Draw(panel)
    font = ImageFont.load_default(size=17)
    x, y = shift
    draw.text((20+x, 31+y), "R " + number, fill=116, font=font)
    draw.text((20+x+lower_shift, 53+y), "FDN · EN", fill=116, font=font)
    if glare:
        draw.ellipse((45, 43, 74, 83), fill=248)
    if blur:
        panel = panel.filter(ImageFilter.GaussianBlur(2))
    if seed:
        rng = random.Random(seed)
        panel = Image.frombytes("L", panel.size, bytes(max(0, min(255, value + rng.randint(-6, 6)))
                                                        for value in panel.tobytes()))
    scene.paste(panel, images.CODE_REGION[:2])
    stream = BytesIO()
    scene.save(stream, "PNG", compress_level=1)
    return stream.getvalue()


def sources(first, second, outlines=(CORNERS, CORNERS)):
    with closing(images.panels((first, second), outlines, denoise=True)) as stream:
        labels = []
        for label, panel in stream:
            labels.append(label)
            with panel:
                assert panel.mode == "L" and panel.getpixel((0, 0)) == 255
        return labels


@unittest.skipUnless(find_spec("PIL"), "Pillow is unavailable")
class CollectorImageTests(unittest.TestCase):
    def test_first_read_is_the_sharp_genuine_panel_and_leaves_registration_lazy(self):
        with patch.object(images, "_denoise", side_effect=AssertionError("unneeded registration")):
            with closing(images.panels((exposure(blur=True), exposure()), (CORNERS, CORNERS))) as stream:
                label, image = next(stream)
                with image:
                    self.assertEqual(label, "alternate")
                    self.assertEqual(image.size, (474, 234))

    def test_bright_card_black_footer_and_reflection_keep_originals_only(self):
        for kwargs in ({"bright": True}, {"glare": True}):
            with self.subTest(kwargs=kwargs), patch.object(images, "_denoise", side_effect=AssertionError):
                self.assertEqual(set(sources(exposure(seed=1, **kwargs), exposure(seed=2, **kwargs))),
                                 {"primary", "alternate"})

    def test_unusable_inputs_and_projected_offscreen_panel_abstain(self):
        first, second = exposure(seed=1), exposure(seed=2)
        missing_bottom = tuple((x, y+.14) for x, y in CORNERS)
        self.assertEqual(sources(first, second, (missing_bottom, None)), [])
        self.assertEqual(sources(b"unreadable", second, (CORNERS, None)), [])
        self.assertEqual(sources(b"unreadable", second), ["alternate"])

    def test_missing_registration_library_preserves_originals(self):
        with patch.dict("sys.modules", cv2=None):
            self.assertEqual(len(sources(exposure(seed=1), exposure(seed=2))), 2)

    def test_different_png_encoding_of_identical_pixels_supplies_one_original(self):
        from PIL import Image

        first = exposure(seed=1)
        stream = BytesIO()
        with Image.open(BytesIO(first)) as image:
            image.save(stream, "PNG", compress_level=6)
        second = stream.getvalue()
        self.assertNotEqual(first, second)
        self.assertEqual(sources(first, second), ["primary"])

    def test_noise_and_table_edge_around_an_opaque_reflection_do_not_trigger_panel_ocr(self):
        from PIL import Image, ImageDraw, ImageFont

        panel = Image.new("L", (225, 105), 59)
        rng = random.Random(5)
        glare = bytes(rng.randint(246, 252) for _ in range(198 * 90))
        panel.paste(Image.frombytes("L", (198, 90), glare), (27, 0))

        def frame():
            card = Image.new("L", images.CARD_SIZE)
            card.paste(panel, images.CODE_REGION[:2])
            stream = BytesIO()
            card.save(stream, "PNG")
            return stream.getvalue()

        self.assertEqual(sources(frame(), frame()), [])
        # Just a few remaining letters on a pale background still deserve OCR.
        ImageDraw.Draw(panel).text((32, 34), "R 0227", font=ImageFont.load_default(size=14), fill=139)
        self.assertEqual(sources(frame(), frame()), ["primary"])

    def test_local_registration_reduces_noise_without_blending_a_changed_digit(self):
        try:
            import numpy as np
            import cv2  # noqa: F401
        except (ImportError, OSError):
            self.skipTest("optional scanner registration packages unavailable")
        first = exposure(seed=1)
        second = exposure(seed=2, shift=(3, -2))
        self.assertEqual(sources(first, second)[2:], ["denoised"])
        with images._sample(first, CORNERS)[0] as raw, images._sample(second, CORNERS)[0] as other, \
                images._sample(exposure(), CORNERS)[0] as expected, images._denoise(raw, other) as combined:
            truth = np.asarray(expected).astype(float)
            self.assertLess(np.mean((np.asarray(combined) - truth)**2), np.mean((np.asarray(raw) - truth)**2))
        self.assertEqual(sources(first, first), ["primary"])
        for bad in (exposure(seed=2, number="0221"), exposure(seed=2, lower_shift=3),
                    exposure(seed=2, shift=(15, 0))):
            self.assertEqual(len(sources(first, bad)), 2)
        eight = exposure(seed=1, number="0288")
        self.assertEqual(len(sources(eight, exposure(seed=2, number="0286"))), 2)
