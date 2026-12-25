"""Unsupported identities stay outside the classifier vocabulary and evaluation cohort."""
import json
import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from scripts.set_models.lib import set_dataset_negatives as negatives
from scripts.set_models.set_model_oov import stress_bucket


class SetDatasetNegativeTests(unittest.TestCase):
    def test_code_negatives_exclude_catalogue_visual_twins_and_stress(self):
        with tempfile.TemporaryDirectory() as root:
            bulk = Path(root) / "data.jsonl"
            bulk.write_text(json.dumps({"set": "l0t"}) + "\n", encoding="utf-8")
            pools = negatives.negative_assets(["code"], {"code": ["lot", "aaa"]}, bulk_path=bulk,
                                             symbol_css=None, symbol_font=None)
        all_seen = set()
        for split, bucket in negatives.SPLITS.items():
            groups = pools["code"][split]
            near, far = set(groups["neighbour"]), set(groups["unrelated"])
            self.assertTrue(near and far)
            self.assertLessEqual(len(near), 4096)
            self.assertEqual(len(far), 4096)
            self.assertEqual({len(code) for code in far}, {2, 3, 4, 5, 6})
            self.assertFalse(near & far)
            self.assertFalse((near | far) & {"I0T", "LOT", "L0T", "AAA"})
            self.assertTrue(all(stress_bucket("code", value) == bucket for value in near | far))
            self.assertFalse(all_seen & (near | far))
            all_seen.update(near | far)
        assets = {"fonts": {split: ["pillow-default"] for split in negatives.SPLITS}, "negatives": pools}
        by_condition = Counter()
        for i in range(40):
            image, row = negatives.negative_example("code", "train", i, assets, random.Random(i))
            self.assertEqual((image.mode, image.size), ("RGB", (128, 48)))
            if "unsupported_identity" in row:
                by_condition[i % 8] += 1
                self.assertIn(row["unsupported_identity"].upper(), all_seen)
        self.assertEqual(by_condition, dict.fromkeys(range(8), 3))

    def test_unknown_shapes_are_identity_stable_and_split_specific(self):
        with patch.object(negatives, "unseen_symbols", return_value=()):
            pools = negatives.negative_assets(["symbol"], {"symbol": ["e000"]}, bulk_path=None,
                                             symbol_css=None, symbol_font=None)
        seen = set()
        for split, bucket in negatives.SPLITS.items():
            ids = set(pools["symbol"][split])
            self.assertTrue(ids)
            self.assertTrue(all(stress_bucket("symbol", value) == bucket for value in ids))
            self.assertFalse(ids & seen)
            seen.update(ids)
            assets = {"symbol_font": "unused.ttf", "negatives": pools}
            image, row = negatives.negative_example("symbol", split, 0, assets, random.Random(3))
            again, repeated = negatives.negative_example("symbol", split, 0, assets, random.Random(3))
            self.assertEqual((image.mode, image.size), ("RGB", (160, 96)))
            self.assertEqual((row, image.tobytes()), (repeated, again.tobytes()))
            self.assertIn(row["unsupported_identity"], ids)
            self.assertEqual(row["negative_kind"], "unsupported-unfamiliar-ink")
            self.assertGreater(len(image.getcolors()), 2)

    def test_absence_preserves_clear_slot_and_readable_physical_context(self):
        assets = {"fonts": {split: ["pillow-default"] for split in negatives.SPLITS}}
        for task, size, slot, context in (
            ("symbol", (160, 96), (60, 27, 132, 68), (0, 17, 40, 69)),
            ("code", (128, 48), (8, 23, 67, 37), (69, 0, 127, 35)),
        ):
            train_kinds, groups = set(), set()
            for split in negatives.SPLITS:
                split_groups = set()
                indices = (*range(12), 17, 26) if task == "symbol" else range(12)
                split_kinds = set()
                for i in indices:
                    im, row = negatives.absent_example(task, split, i, assets, random.Random(i))
                    self.assertEqual((im.mode, im.size), ("RGB", size))
                    self.assertIn("absence_kind", row)
                    self.assertNotIn("negative_kind", row)
                    split_groups.add(row["source_group"])
                    split_kinds.add(row["absence_kind"])
                    if split == "train":
                        train_kinds.add(row["absence_kind"])
                    # The open surface has paper variation; the adjacent printing
                    # carries much stronger contrast than the empty slot.
                    s_low, s_high = im.crop(slot).convert("L").getextrema()
                    c_low, c_high = im.crop(context).convert("L").getextrema()
                    if row["absence_kind"] == "classic-type-line":
                        self.assertTrue(row["contextual_crop"])
                        # Historical stock has visible print-screen and marble
                        # texture in the clear slot, including dark card colours.
                        self.assertGreater(s_high - s_low, 20)
                        self.assertGreater(c_high - c_low, 43)
                    else:
                        self.assertGreater(c_high - c_low, s_high - s_low + 25)
                    copy, meta = negatives.absent_example(task, split, i, assets, random.Random(i))
                    self.assertEqual((im.tobytes(), row), (copy.tobytes(), meta))
                self.assertTrue(groups.isdisjoint(split_groups))
                groups.update(split_groups)
                if task == "symbol":
                    self.assertEqual(split_kinds, {"classic-type-line", "legacy-type-line", "clear-type-line"})
            self.assertGreater(len(train_kinds), 1)

    def test_featureless_symbol_remains_unreadable_and_svg_without_masks_does_not_supply_false_negatives(self):
        assets = {"symbol_font": "unused.ttf"}
        for index in (4, 9, 14):
            im, row = negatives.negative_example("symbol", "train", index, assets, random.Random(index))
            self.assertIn(row["negative_kind"], ("featureless-crop", "fully-obscured"))
            self.assertEqual(len(im.getcolors()), 1)
            self.assertNotIn("absence_kind", row)
        with patch.object(negatives, "unseen_symbols") as discover:
            pools = negatives.negative_assets(["symbol"], {"symbol": ["e000", "svg-a", "_absent"]},
                                             bulk_path=None, symbol_css=None, symbol_font=None)
            discover.assert_not_called()
        self.assertTrue(all(label.startswith("stain-") for split in negatives.SPLITS
                            for label in pools["symbol"][split]))
        with patch.object(negatives, "unseen_symbols", return_value=()) as discover:
            negatives.negative_assets(["symbol"], {"symbol": ["e000", "svg-a", "_absent", "_unreadable"]},
                                      bulk_path=None, symbol_css="icons.css", symbol_font="icons.ttf",
                                      symbol_icons="prepared-masks")
            discover.assert_called_once_with("icons.css", "icons.ttf", ["e000", "svg-a"], symbol_icons="prepared-masks")
