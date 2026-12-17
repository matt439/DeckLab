"""Procedural camera crops preserve code evidence and the runtime input geometry."""
import random
import unittest
from itertools import groupby

from scripts.set_models.set_dataset_codes import render_camera_code, render_code


class TestSetCameraCodes(unittest.TestCase):
    def setUp(self):
        self.fonts = {"train": ["pillow-default"]}

    def render(self, text, seed=91):
        return render_camera_code(text, "train", self.fonts, random.Random(seed))

    def test_repeatable_camera_formation_for_known_and_unsupported_words(self):
        for word in ("KHC", "4XYZ", "• EN", ""):
            with self.subTest(word=word):
                image = self.render(word)
                self.assertEqual((image.size, image.mode), ((128, 48), "RGB"))
                self.assertEqual(image.tobytes(), self.render(word).tobytes())
        self.assertNotEqual(self.render("KHC").tobytes(), self.render("FDN").tobytes())
        self.assertNotEqual(self.render("KHC", 1).tobytes(), self.render("KHC", 2).tobytes())
        self.assertNotEqual(self.render("KHC").tobytes(),
                            render_code("KHC", "train", self.fonts, random.Random(91)).tobytes())

    def test_normalized_ink_and_surrounding_paper(self):
        for seed in (3, 13, 21, 87):
            image = self.render("KHC", seed)
            paper = image.getpixel((0, 0))
            self.assertEqual(image.getpixel((127, 47)), paper)
            grey = image.convert("L")
            threshold = (grey.getpixel((0, 0)) + grey.getextrema()[1]) / 2
            left, top, right, bottom = grey.point(lambda value: 255 if value > threshold else 0).getbbox()
            self.assertTrue(19 <= bottom-top <= 38)
            self.assertTrue(42 <= right-left <= 117)
            self.assertAlmostEqual((left+right)/2, 64, delta=6)
            self.assertAlmostEqual((top+bottom)/2, 24, delta=4)

    def test_absent_mark_has_no_word(self):
        for seed in range(8):
            grey = self.render("", seed).convert("L")
            threshold = grey.getpixel((0, 0)) + 50
            self.assertLess(sum(grey.histogram()[threshold:]), 12)

    def test_complete_short_and_long_catalogue_words_fit_the_runtime_crop(self):
        for word in ("AB", "CON", "PMPS06", "WWWWWW"):
            for seed in (1, 3, 12, 17):
                with self.subTest(word=word, seed=seed):
                    grey = self.render(word, seed).convert("L")
                    paper = grey.getpixel((0, 0))
                    threshold = paper + .4 * (grey.getextrema()[1] - paper)
                    ink = [grey.crop((x, 7, x+1, 41)).getextrema()[1] > threshold for x in range(128)]
                    self.assertFalse(ink[0] or ink[-1])
                    self.assertEqual(sum(present for present, _ in groupby(ink)), len(word))
