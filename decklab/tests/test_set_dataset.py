"""Synthetic set-code images have reproducible labels and independent validation sources."""
import gzip
import hashlib
import json
import os
import random
import shutil
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from PIL import Image

from scripts import generate_set_dataset as dataset


def system_fonts():
    """Use two real font families so the renderer and source checks both run."""
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for root, names in (
        (windows, ("arial.ttf", "consola.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu"), ("DejaVuSans.ttf", "DejaVuSansMono.ttf")),
        (Path("/System/Library/Fonts/Supplemental"), ("Arial.ttf", "Courier New.ttf")),
    ):
        paths = tuple(root / name for name in names)
        if all(path.is_file() for path in paths):
            return paths
    return None


class SyntheticSetDatasetTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bulk = self.root / "cards.jsonl.gz"
        with gzip.open(self.bulk, "wt", encoding="utf-8") as stream:
            for code, year in (("fdn", 2024), ("m21", 2020)):
                item = {"set": code, "set_type": "core", "frame": "2015", "layout": "normal",
                        "games": ["paper"], "lang": "en", "released_at": f"{year}-11-01"}
                stream.write(json.dumps(item) + "\n")

    def args(self, output, seed=1234):
        fonts = system_fonts()
        if not fonts:
            self.skipTest("requires two installed TrueType font families")
        return ["--output", str(output), "--bulk", str(self.bulk), "--tasks", "code",
                "--codes", "FDN", "M21", "--train-per-class", "4", "--validation-per-class", "3",
                "--train-unknown", "4", "--validation-unknown", "3",
                "--seed", str(seed), "--train-font", str(fonts[0]), "--validation-font", str(fonts[1])]

    def run_cli(self, args, *, success=True):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = dataset.main(args)
            except SystemExit as exc:
                status = exc.code
        if success:
            self.assertIn(status, (0, None), stderr.getvalue())
        else:
            self.assertNotIn(status, (0, None), stdout.getvalue())

    def assert_split(self, directory, split, count, *, task="code", labels=("fdn", "m21", "_unreadable")):
        records = [json.loads(row) for row in (directory / f"{task}-{split}.jsonl").read_text(
            encoding="utf-8").splitlines()]
        self.assertEqual(Counter(row["label"] for row in records), {label: count for label in labels})
        sources, pixels = set(), set()
        size = (128, 48) if task == "code" else (160, 96)
        with ZipFile(directory / f"{task}-{split}.zip") as archive:
            self.assertCountEqual(archive.namelist(), [row["path"] for row in records])
            self.assertEqual(len(records), len(set(archive.namelist())))
            for row in records:
                path = PurePosixPath(row["path"])
                self.assertEqual(path.parent.as_posix(), "class_" + row["label"])
                self.assertEqual(path.suffix, ".png")
                self.assertTrue(row["condition"])
                with Image.open(BytesIO(archive.read(row["path"]))) as image:
                    self.assertEqual((image.format, image.mode, image.size), ("PNG", "RGB", size))
                    if row["label"] != "_unreadable":
                        self.assertTrue(row["source_group"])
                        sources.add(row["source_group"])
                        pixels.add(hashlib.sha256(image.tobytes()).hexdigest())
        return sources, pixels

    def test_balanced_images_and_independent_validation(self):
        out = self.root / "data"
        self.run_cli(self.args(out))
        self.assertEqual(json.loads((out / "dataset.json").read_text(encoding="utf-8"))["seed"], 1234)
        train_groups, train_pixels = self.assert_split(out, "train", 4)
        val_groups, val_pixels = self.assert_split(out, "validation", 3)
        self.assertTrue(train_groups.isdisjoint(val_groups))
        self.assertTrue(train_pixels.isdisjoint(val_pixels))

    def test_negative_count_can_increase_without_changing_per_set_counts(self):
        out = self.root / "unknowns"
        self.run_cli([*self.args(out), "--train-unknown", "29", "--validation-unknown", "13"])
        for split, positive_count, unknown_count in (("train", 4, 29), ("validation", 3, 13)):
            rows = [json.loads(s) for s in (out / f"code-{split}.jsonl").read_text().splitlines()]
            self.assertEqual(Counter(row["label"] for row in rows),
                             {"fdn": positive_count, "m21": positive_count, "_unreadable": unknown_count})
            self.assertTrue(all(row["negative_kind"] for row in rows if row["label"] == "_unreadable"))
        meta = json.loads((out / "dataset.json").read_text())
        self.assertEqual(meta["unknown_counts"], {"train": 29, "validation": 13})
        self.assertEqual(meta["recipe"]["source_pixels"], "fully procedural")
        self.assertEqual(meta["version"], 3)

    def test_camera_conditions_are_sampled_per_class_and_partial_glare_leaves_visible_pixels(self):
        out = self.root / "conditions"
        args = self.args(out)
        for option in ("--train-per-class", "--validation-per-class", "--train-unknown", "--validation-unknown"):
            args[args.index(option) + 1] = "8"
        self.run_cli(args)
        for split in ("train", "validation"):
            rows = [json.loads(row) for row in (out / f"code-{split}.jsonl").read_text().splitlines()]
            for label in ("fdn", "m21", "_unreadable"):
                self.assertCountEqual([r["condition"] for r in rows if r["label"] == label],
                                      ("clean", "grain", "defocus", "downsample", "glare", "partial", "motion", "jpeg"))
        # Dark occluders and bright glare each leave detail visible elsewhere.
        centers = []
        shades = set()
        with Image.new("RGB", (128, 48), (125, 125, 125)) as base:
            for seed in range(18):
                with dataset.streak(base, random.Random(seed), "train", partial=True) as reflected:
                    center = [reflected.getpixel((x, 24))[0] for x in range(128)]
                    covered = [i for i, value in enumerate(center) if abs(value - 125) > 50]
                    self.assertTrue(covered)
                    self.assertEqual((center[0], center[-1]), (125, 125))
                    centers.append(sum(covered) / len(covered))
                    shades.add(center[covered[len(covered) // 2]] > 125)
        self.assertEqual(shades, {True, False})
        self.assertLess(min(centers), 50)
        self.assertGreater(max(centers), 78)

    def test_default_vocabulary_filters_nonphysical_and_reproduced_labels(self):
        out = self.root / "catalogue"
        base = {"set_type": "masters", "layout": "normal", "frame": "2015", "released_at": "2024-12-01",
                "lang": "en", "games": ["paper"]}
        with gzip.open(self.bulk, "at", encoding="utf-8") as stream:
            for data in ({"set": "mb2"}, {"set": "plst"}, {"set": "mas", "games": ["arena"]},
                         {"set": "pmo", "promo": True}, {"set": "old", "frame": "2003"},
                         {"set": "pre", "released_at": "2010-01-01"}, {"set": "tok", "layout": "token"},
                         {"set": "fdn"}):
                stream.write(json.dumps(base | data) + "\n")
        args = self.args(out)
        i = args.index("--codes")
        del args[i:i + 3]
        self.run_cli(args)
        self.assert_split(out, "train", 4)
        self.assert_split(out, "validation", 3)

    def test_seed_reproduces_manifests_and_samples(self):
        first, repeat, changed = (self.root / name for name in ("one", "two", "three"))
        for directory, seed in ((first, 40), (repeat, 40), (changed, 41)):
            self.run_cli(self.args(directory, seed))
        for split in ("train", "validation"):
            manifest = f"code-{split}.jsonl"
            self.assertEqual((first / manifest).read_bytes(), (repeat / manifest).read_bytes())
            name = f"code-{split}.zip"
            with ZipFile(first / name) as a, ZipFile(repeat / name) as b, ZipFile(changed / name) as c:
                self.assertEqual(a.namelist(), b.namelist())
                self.assertEqual(a.namelist(), c.namelist())
                self.assertTrue(all(a.read(n) == b.read(n) for n in a.namelist()))
                self.assertTrue(any(a.read(n) != c.read(n) for n in a.namelist()))

    def test_symbol_fixture_groups_shared_glyphs_and_keeps_holdout_styles(self):
        out = self.root / "symbols"
        fonts = system_fonts()
        if not fonts:
            self.skipTest("requires an installed TrueType test font")
        style = self.root / "fixture.css"
        style.write_text(r'.ss-fdn:before, .ss-m21:before { content: "\0041"; }' + "\n" +
                         r'.ss-eld:before { content: "\005a"; }', encoding="utf-8")
        self.run_cli(["--output", str(out), "--tasks", "symbol", "--codes", "FDN", "M21", "ELD",
                      "--symbol-css", str(style), "--symbol-font", str(fonts[0]),
                      "--train-per-class", "3", "--validation-per-class", "2", "--train-unknown", "3", "--validation-unknown", "2"])
        labels = ("0041", "005a", "_unreadable")
        train_groups, _ = self.assert_split(out, "train", 3, task="symbol", labels=labels)
        val_groups, _ = self.assert_split(out, "validation", 2, task="symbol", labels=labels)
        self.assertTrue(train_groups.isdisjoint(val_groups))
        aliases = json.loads((out / "symbol-aliases.json").read_text(encoding="utf-8"))
        self.assertCountEqual(aliases["0041"], ["fdn", "m21"])
        self.assertEqual(aliases["005a"], ["eld"])

    def test_validation_rejects_a_renamed_copy_of_training_font(self):
        out = self.root / "output"
        args = self.args(out)
        copy = self.root / "renamed.ttf"
        shutil.copyfile(args[args.index("--train-font") + 1], copy)
        args[args.index("--validation-font") + 1] = str(copy)
        self.run_cli(args, success=False)
        self.assertFalse(out.exists())

    def test_refuses_to_overwrite_or_publish_an_invalid_split(self):
        out = self.root / "exists"
        out.mkdir()
        sentinel = out / "keep.txt"
        sentinel.write_text("existing data", encoding="utf-8")
        self.run_cli(self.args(out), success=False)
        self.assertEqual(list(out.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "existing data")

        for option in ("--train-per-class", "--validation-per-class"):
            with self.subTest(option=option):
                invalid = self.root / "invalid"
                args = self.args(invalid)
                args[args.index(option) + 1] = "0"
                self.run_cli(args, success=False)
                self.assertFalse(invalid.exists())
