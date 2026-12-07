"""Synthetic symbol labels follow visible outlines and ordinary paper releases."""
import gzip
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

from scripts import set_dataset_symbols as symbols


class SetDatasetSymbolsTests(unittest.TestCase):
    def test_catalog_omits_early_english_cores_reproductions_and_digitals(self):
        base = {"lang": "en", "set_type": "core", "games": ["paper"]}
        overrides = [{"set": "lea"}, {"set": "abc", "games": ["arena"]}, {"set": "6ed"},
                     {"set": "plst", "set_type": "masters"}, {"set": "arn", "set_type": "expansion"},
                     {"set": "otc", "set_type": "commander"}, {"set": "test", "set_type": "token"}]
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "cards.jsonl.gz"
            with gzip.open(data, "wt", encoding="utf-8") as writer:
                for row in overrides:
                    writer.write(json.dumps(base | row) + "\n")
            self.assertEqual(symbols.symbol_codes(data), {"6ed", "arn", "otc"})

    def test_aliases_and_duplicate_drawings_share_one_class(self):
        css = r'''
            .ss-aaa:before, .ss-bbb::before { content: "\e001"; }
            .ss-ccc:before {content:"\e002";}
            .ss-ddd:before, .ss-lea:before {content:"\e003";}
            .ss-missing:before {content:"\e004";}
            .ss-blank:before {content:"\e005";}
            .ss-duo.ss-aaa::before {content:"\e006";}
        '''
        icons = {0xe001: 70, 0xe002: 70, 0xe003: 150, 0xe004: 25, 0x10FFFF: 25}

        def mask(font_path, point):
            return Image.new("L", (4, 4), icons[point]) if point in icons else None

        with tempfile.TemporaryDirectory() as tmp, patch.object(symbols, "_mark", mask):
            root = Path(tmp)
            (root / "font.ttf").touch()
            (root / "test.css").write_text(css, encoding="utf-8")
            result = symbols.load_symbols(root / "test.css", root / "font.ttf",
                                          ["aaa", "bbb", "ccc", "ddd", "missing", "blank", "lea"])
        self.assertEqual(result, {"e001": ("aaa", "bbb", "ccc"), "e003": ("ddd",)})

    def test_absent_symbol_keeps_same_paper_and_held_out_styles_differ(self):
        glyph = Image.new("L", (40, 45), 255)
        with patch.object(symbols, "_mark", return_value=glyph):
            def render(code, split="train"):
                return symbols.render_symbol(code, "font.ttf", random.Random(142), split, codes=("arn",))

            positive, absent = render("e001"), render(None)
            self.assertEqual(render("e001").tobytes(), positive.tobytes())
            self.assertNotEqual(render("e001", "validation").tobytes(), positive.tobytes())
            self.assertEqual(positive.size, (160, 96))
            diff = ImageChops.difference(positive, absent).getbbox()
            self.assertIsNotNone(diff)
            self.assertGreater(diff[0], 10)
            self.assertLess(diff[2], 150)
