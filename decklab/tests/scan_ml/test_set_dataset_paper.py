"""Procedural type-line examples preserve their mark and cover both sides of the crop guide."""
import random
import unittest

from PIL import Image, ImageChops, ImageDraw

from scripts.set_models.set_dataset_paper import procedural_type_line


class ProceduralTypeLineTests(unittest.TestCase):
    def test_centered_ink_and_hole_survive_matte_and_frame_styles(self):
        stock = (198, 211, 183)
        reference = Image.new("RGB", (160, 96), stock)
        draw = ImageDraw.Draw(reference)
        draw.ellipse((55, 28, 105, 69), fill=(8, 9, 8))
        draw.ellipse((65, 38, 95, 59), fill=stock)
        draw.line((0, 3, 159, 3), fill=(70, 70, 70))
        original = reference.tobytes()
        matte, rail, dark = 0, 0, 0
        for seed in range(35):
            output = procedural_type_line(reference, random.Random(seed), "train")
            self.assertEqual(output.size, (160, 96))
            self.assertEqual(output.mode, "RGB")
            self.assertEqual(reference.tobytes(), original)
            edges = [output.getpixel((x, y)) for x, y in ((0, 0), (0, 48), (159, 95))]
            if len(set(edges)) == 1:
                matte += 1
                dark += int(max(edges[0]) < 85)
            else:
                rail += 1
            # A dark outline remains distinguishable from paper through its central hole.
            strip = output.convert("L").crop((38, 48, 122, 49))
            low, high = strip.getextrema()
            self.assertGreater(high - low, 35)
            if max(output.getpixel((80, 48))) > 100:
                self.assertGreater(sum(output.getpixel((80, 48))) / 3 - low, 45)
        self.assertGreater(matte, 10)
        self.assertGreater(rail, 0)
        self.assertGreater(dark, 0)

    def test_reproducible_with_disjoint_validation_recipes_and_unknowns(self):
        clean = Image.new("RGB", (160, 96), (215, 206, 188))
        ImageDraw.Draw(clean).polygon([(70, 27), (111, 46), (67, 70)], fill=(43, 48, 52))
        train = procedural_type_line(clean, random.Random(42), "train")
        repeat = procedural_type_line(clean, random.Random(42), "train")
        validation = procedural_type_line(clean, random.Random(42), "validation")
        self.assertIsNone(ImageChops.difference(train, repeat).getbbox())
        self.assertIsNotNone(ImageChops.difference(train, validation).getbbox())
        with Image.new("RGB", (160, 96), (230, 230, 230)) as glare:
            obscured = procedural_type_line(glare, random.Random(42), "validation", unknown=True)
            self.assertEqual(obscured.tobytes(), glare.tobytes())
