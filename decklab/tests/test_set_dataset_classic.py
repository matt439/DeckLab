"""Classic empty, marked and damaged type-line scenes share the same generated material."""
import random
import unittest

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from scripts.set_models.set_dataset_classic import classic_context_example
from scripts.set_models.set_dataset_geometry import rectification
from scripts.set_models.set_dataset_negatives import negative_example


class ClassicTypeContexts(unittest.TestCase):
    def test_paired_realistic_paper_marks_remain_visible_after_strong_crop(self):
        mark = Image.new("RGB", (160, 96), (200, 201, 190))
        ImageDraw.Draw(mark).polygon(((57, 23), (92, 24), (109, 48), (72, 72), (51, 65)),
                                     fill=(157, 119, 63), outline=(25, 25, 23), width=3)
        poses = set()
        for i in range(72):
            split = "train" if i % 2 else "validation"
            _, pose = rectification(mark, "symbol", split, "e602", i, random.Random(306+i))
            if pose["geometry"] not in ("clip-x", "clip-y"):
                continue
            poses.add(pose["geometry"])
            plain = classic_context_example(split, i, random.Random(i))
            marked = classic_context_example(split, i, random.Random(i), mark_image=mark)
            diff = ImageChops.difference(plain, marked)
            x0, y0, x1, y1 = diff.getbbox()
            self.assertTrue(47 < x0 < x1 < 145 and 11 < y0 < y1 < 84)
            cropped = [rectification(im, "symbol", split, "e602", i, random.Random(306+i))[0]
                       .filter(ImageFilter.GaussianBlur(1.0)) for im in (plain, marked)]
            histogram = ImageChops.difference(*cropped).convert("L").histogram()
            self.assertGreater(sum(histogram[12:]), 70)
        self.assertEqual(poses, {"clip-x", "clip-y"})

    def test_damage_controls_cover_the_slot_or_discard_context(self):
        assets = {"symbol_font": "unused.ttf"}
        for i, reason in ((3, "covered-slot"), (8, "missing-context"), (13, "defocused-slot")):
            with self.subTest(reason=reason):
                patch, row = negative_example("symbol", "validation", i, assets, random.Random(i))
                self.assertEqual(row["negative_kind"], "uninspectable-" + reason)
                self.assertTrue(row["contextual_crop"])
                self.assertNotIn("absence_kind", row)
                plain = classic_context_example("validation", i, random.Random(i))
                self.assertEqual((patch.mode, patch.size), ("RGB", (160, 96)))
                self.assertIsNotNone(ImageChops.difference(plain, patch).getbbox())
                if reason != "missing-context":
                    # Mid-slot grain disappears under blocking reflections or
                    # localized focus loss, although the surrounding frame survives.
                    slot = (62, 28, 132, 68)
                    grain = lambda im: ImageChops.difference(im, im.filter(ImageFilter.GaussianBlur(2))).convert("L")
                    self.assertLess(sum(grain(patch.crop(slot)).histogram()[4:]),
                                    sum(grain(plain.crop(slot)).histogram()[4:]))

    def test_splits_have_separate_render_styles_and_repeatability(self):
        def scene(split):
            return classic_context_example(split, 0, random.Random(87)).tobytes()
        self.assertEqual(scene("train"), scene("train"))
        self.assertNotEqual(scene("validation"), scene("train"))
