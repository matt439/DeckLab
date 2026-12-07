"""Unsupported identities stay outside the classifier vocabulary and evaluation cohort."""
import json
import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from scripts import set_dataset_negatives as negatives
from scripts.set_model_oov import stress_bucket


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
        self.assertEqual(by_condition, {i: 3 for i in range(8)})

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
            self.assertEqual(row["negative_kind"], "unfamiliar-ink")
            self.assertGreater(len(image.getcolors()), 2)
