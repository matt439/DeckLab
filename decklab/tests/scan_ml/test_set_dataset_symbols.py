"""Synthetic symbol labels follow visible outlines and ordinary paper releases."""
import gzip
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

from scripts.set_models import set_dataset_symbols as symbols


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

    def test_catalogue_only_shape_has_no_physical_alias_and_parent_rows_share_a_class(self):
        def row(code, icon, families, status):
            return {"code": code, "icon_svg_uri": f"https://svgs.scryfall.io/sets/{icon}.svg",
                    "symbol": {"status": status, "families": families}}
        rows = [row("fdn", "fdn", ["fdn"], "own"), row("tfdn", "fdn", ["fdn"], "inherited"),
                row("xyz", "xyz", [], "uncertain"), row("lea", "lea", [], "unmarked"),
                row("zzz", "default", [], "uncertain")]
        registry = {"sets": {r["code"]: r for r in rows}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            css = root / "keyrune.css"
            css.write_text(r'.ss-fdn:before {content:"\0041"} .ss-xyz:before {content:"\0042"}')
            with patch.object(symbols, "load_symbols", return_value={"0041": ("fdn",), "0042": ("xyz",)}):
                symbols.attach_symbol_assets(registry, css, root / "font.ttf", root)
                mapping = symbols.load_registry_symbols(registry, css, root / "font.ttf")
        self.assertEqual(mapping, {"0041": ("fdn", "tfdn"), "0042": ()})
        self.assertEqual(registry["catalogue_icons"]["lea"]["kind"], "unprinted")
        self.assertEqual(registry["catalogue_icons"]["default"]["kind"], "generic")
