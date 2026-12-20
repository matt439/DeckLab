"""Unsupported synthetic identities must exclude alternate drawings of known marks."""
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from scripts.set_models import set_model_oov


class UnsupportedIdentityTests(unittest.TestCase):
    def test_year_named_font_alias_does_not_make_a_known_svg_a_negative(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            css = root / "icons.css"
            css.write_text('.ss-psalvat05:before { content: "\\e909"; }', encoding="utf-8")
            (root / "sources").mkdir()
            known = "svg-" + "a" * 64
            (root / "sources/icon-phuk.json").write_text(json.dumps({"label": known}), encoding="utf-8")
            shapes = {label: Image.new("L", (20, 20)) for label in (known, "e909", "e999")}
            ImageDraw.Draw(shapes[known]).ellipse((0, 0, 19, 19), fill=255)
            ImageDraw.Draw(shapes["e909"]).ellipse((0, 0, 17, 18), fill=255)
            ImageDraw.Draw(shapes["e999"]).polygon([(0, 0), (0, 19), (19, 19)], fill=255)
            with patch("scripts.set_models.lib.set_dataset_symbols.load_symbols", return_value={"e909": (), "e999": ()}), \
                    patch("scripts.set_models.lib.set_dataset_symbols.symbol_mask", side_effect=lambda label, *args: shapes[label]):
                unused = set_model_oov.unseen_symbols(css, root / "font", {known, "_absent", "_unreadable"},
                                                      symbol_icons=root)
                self.assertEqual(unused, ("e999",))
                self.assertIn("e909", set_model_oov.unseen_symbols(css, root / "font", {"_unreadable"},
                                                                   symbol_icons=root))

    def test_outside_words_never_render_the_reserved_state_labels(self):
        known = {"fdn", "pmps06", "_absent", "_unreadable"}
        for _, words in set_model_oov.code_identities(known, "holdout", 12, random.Random(41)):
            self.assertEqual(len(words), 12)
            self.assertTrue(all(word.isalnum() and word.lower() not in known for word in words))
            self.assertTrue(all(set_model_oov.in_cohort("code", word, "holdout") for word in words))
