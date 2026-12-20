"""Consolidated dataset-renderer unit tests (codes, classic contexts, geometry, paper, symbols).

Merged from test_set_camera_codes, test_set_dataset_classic, test_set_dataset_codes,
test_set_dataset_geometry, test_set_dataset_paper, and test_set_dataset_symbols.
"""
import unittest


# --- test_set_camera_codes.py ---
import random
import unittest
from itertools import groupby

from scripts.set_models.lib.set_dataset_codes import render_camera_code, render_code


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

# --- test_set_dataset_classic.py ---
import random
import unittest

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from scripts.set_models.lib.set_dataset_classic import classic_context_example
from scripts.set_models.lib.set_dataset_geometry import rectification
from scripts.set_models.lib.set_dataset_negatives import negative_example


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

# --- test_set_dataset_codes.py ---
import json
import tempfile
import unittest
from pathlib import Path

from scripts.set_models.lib.set_dataset_codes import code_vocabulary


class TestSetCodeVocabulary(unittest.TestCase):
    def test_paper_words_include_catalogue_ids_across_eras_product_types_and_languages(self):
        rows = [
            {"set": "LEA", "lang": "en", "frame": "1993", "released_at": "1993-08-05"},
            {"set": "con", "frame": "2003"}, {"set": "pmPs06", "lang": "ja", "promo": True},
            {"set": "plst", "set_type": "masters", "collector_number": "FDN-37"},
            {"set": "tafR", "set_type": "token", "layout": "token"},
            {"set": "TUST", "lang": "de", "oversized": True}, {"set": "ab"},
            {"set": "PMPS06"}, {"set": "pabc1", "games": ["arena", "paper"]},
            {"set": "dgt", "digital": True}, {"set": "mtg", "games": ["arena", "mtgo"]},
            {"set": "non", "games": None},
        ]
        rows.extend({"set": code} for code in ("", "a", "toolong", "AB-C", "éAB", "ßx", None, 22))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cards.jsonl"
            path.write_text("".join(json.dumps({"games": ["paper"]} | row) + "\n" for row in rows),
                            encoding="utf-8")
            self.assertEqual(code_vocabulary(path),
                             {"LEA", "CON", "PMPS06", "PLST", "TAFR", "TUST", "AB", "PABC1"})

# --- test_set_dataset_geometry.py ---
import random
import unittest

from PIL import Image, ImageDraw

from scripts.set_models.lib.set_dataset_geometry import rectification


class SetDatasetGeometryTests(unittest.TestCase):
    def setUp(self):
        self.size = (128, 48)
        self.patch = Image.new("RGB", self.size, (10, 18, 24))
        draw = ImageDraw.Draw(self.patch)
        draw.rectangle((10, 9, 117, 38), fill=(54, 140, 40))
        draw.rectangle((61, 21, 66, 26), fill=(240, 15, 22))

    def warp(self, index, label="con", split="train"):
        return rectification(self.patch, "code", split, label, index, random.Random(index))

    def test_sampling_is_reproducible_and_stratified_by_camera_condition(self):
        for condition in range(8):
            seen = set()
            signed = {"roll": set(), "shift": set(), "scale": set(), "shear": set(), "keystone": set()}
            for block in range(18):
                index = 8*block + condition
                image, row = self.warp(index)
                kind, params = row["geometry"], row["geometry_params"]
                self.assertEqual((image.mode, image.size), ("RGB", self.size))
                seen.add(kind)
                if kind in signed:
                    value = {"roll": params["roll_deg"], "shift": params["shift_px"][0],
                             "scale": params["scale"]-1, "shear": params["shear"][0],
                             "keystone": params["keystone"][0]}[kind]
                    signed[kind].add(value > 0)
            self.assertEqual(seen, {"centered", "roll", "shift", "scale", "shear", "keystone",
                                    "compound", "clip-x", "clip-y"})
            self.assertTrue(all(values == {True, False} for values in signed.values()))
        first, row = self.warp(3)
        repeat, other_row = self.warp(3)
        self.assertEqual(first.tobytes(), repeat.tobytes())
        self.assertEqual(row, other_row)
        self.assertTrue(any(self.warp(i)[1] != self.warp(i, split="validation")[1] for i in range(18)))

    def test_diagnostic_projection_agrees_with_pixels_after_warp(self):
        for i in range(36):
            image, metadata = self.warp(8*i)
            params = metadata["geometry_params"]
            self.assertEqual(params["source_corners"], [[0, 0], [128, 0], [128, 48], [0, 48]])
            a, b, c, d = params["projected_corners"]
            # A homography maps the source center to the intersection of the two diagonals.
            u, v = (c[0]-a[0], c[1]-a[1]), (d[0]-b[0], d[1]-b[1])
            fraction = ((b[0]-a[0])*v[1] - (b[1]-a[1])*v[0]) / (u[0]*v[1]-u[1]*v[0])
            x, y = a[0]+fraction*u[0], a[1]+fraction*u[1]
            red = image.getchannel("R").point(lambda value: 255 if value > 165 else 0).getbbox()
            self.assertIsNotNone(red)
            self.assertAlmostEqual((red[0]+red[2])/2, x, delta=1.2)
            self.assertAlmostEqual((red[1]+red[3])/2, y, delta=1.2)
            if metadata["geometry"] == "centered":
                self.assertEqual(image.tobytes(), self.patch.tobytes())
                self.assertEqual(params["projected_corners"], params["source_corners"])

    def test_edge_clips_keep_positive_evidence_and_only_unknown_can_lose_target(self):
        clipped = set()
        for index in range(80):
            image, metadata = self.warp(index)
            geometry = metadata["geometry"]
            if geometry in ("clip-x", "clip-y"):
                green = image.getchannel("G").point(lambda value: 255 if value >= 75 else 0)
                self.assertGreater(green.histogram()[255], 108*30*.64)
                x1, y1, x2, y2 = green.getbbox()
                if ((geometry == "clip-x" and (x1 == 0 or x2 == 128))
                        or (geometry == "clip-y" and (y1 == 0 or y2 == 48))):
                    clipped.add(geometry)
            _, absent = self.warp(index, "_absent")
            self.assertIn(absent["geometry_severity"], {"none", "mild"})
        self.assertEqual(clipped, {"clip-x", "clip-y"})
        missed = set()
        for i in range(11):
            image, metadata = self.warp(i*8, "_unreadable")
            if metadata["geometry_severity"] == "unrecoverable":
                self.assertLess(image.getchannel("R").getextrema()[1], 165)
                missed.add(metadata["geometry"])
        self.assertEqual(missed, {"missed", "wrong-corner"})

# --- test_set_dataset_paper.py ---
import random
import unittest

from PIL import Image, ImageChops, ImageDraw

from scripts.set_models.lib.set_dataset_paper import procedural_type_line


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

# --- test_set_dataset_symbols.py ---
import gzip
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

from scripts.set_models.lib import set_dataset_symbols as symbols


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


if __name__ == "__main__":
    unittest.main()
