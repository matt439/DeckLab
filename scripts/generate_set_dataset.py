"""Generate labeled synthetic MTG set-code and expansion-symbol image archives."""
import argparse
import hashlib
import json
import random
import sys
import tempfile
import zipfile
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from decklab.lib import venv

venv.activate()
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter
from scripts.set_dataset_codes import code_fonts, code_vocabulary, render_camera_code
from scripts.set_dataset_negatives import negative_assets, negative_example
from scripts.set_dataset_symbols import load_symbols, render_symbol, symbol_codes
from scripts.set_dataset_paper import procedural_type_line

DATA = ROOT / "decklab/data"
KEYRUNE = DATA / "set-dataset-assets/keyrune-v3.19.0"
UNKNOWN = "_unreadable"
CONDITIONS = ("clean", "grain", "defocus", "downsample", "glare", "partial", "motion", "jpeg")


def digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def sample_rng(seed, task, split, label, index):
    return random.Random(f"decklab-set-images-v3/{seed}/{task}/{split}/{label}/{index}")


def add_grain(image, amount, rng):
    noise = Image.frombytes("L", image.size, rng.randbytes(image.width * image.height))
    values = [round(amount * 2 * n / 255) for n in range(256)]
    return ImageChops.add(image, noise.point(values).convert("RGB"), offset=-amount)


def streak(image, rng, split, partial):
    width, height = image.size
    middle = width * (rng.uniform(.24, .76) if partial else rng.uniform(.35, .65))
    radius = width * rng.uniform(.075, .13) if partial else width * rng.uniform(.09, .27)
    slope = rng.uniform(-.38, .38) if split == "train" else rng.uniform(-.6, .6)
    mask = Image.new("L", image.size)
    points = [(middle + edge * radius + (y - height / 2) * slope, y)
              for edge, y in ((-1, 0), (1, 0), (1, height), (-1, height))]
    opacity = rng.randint(243, 255) if partial else rng.randint(110, 208)
    ImageDraw.Draw(mask).polygon(points, fill=opacity)
    mask = mask.filter(ImageFilter.GaussianBlur(rng.uniform(.4, 1.5) if partial else radius * .55))
    shade = rng.randint(4, 37) if partial and rng.random() < .45 else rng.randint(215, 255)
    return Image.composite(Image.new("RGB", image.size, (shade, shade, min(255, shade + 4))), image, mask)


def reduce_resolution(image, factor):
    size = tuple(max(1, round(n * factor)) for n in image.size)
    return image.resize(size, Image.Resampling.BOX).resize(image.size, Image.Resampling.BILINEAR)


def jpeg_loss(image, quality):
    raw = BytesIO()
    image.save(raw, "JPEG", quality=quality, subsampling=2)
    raw.seek(0)
    with Image.open(raw) as compressed:
        return compressed.convert("RGB")


def camera(image, condition, rng, split):
    if condition == "clean":
        return image
    # A camera at a small angle, or an imprecisely placed crop, also shifts a sharp mark.
    tilt = rng.uniform(-.075, .075)
    image = image.transform(image.size, Image.Transform.AFFINE,
                            (1, tilt, -tilt * image.height / 2 + rng.uniform(-2, 2),
                             0, 1, rng.uniform(-1.5, 1.5)), Image.Resampling.BILINEAR,
                            fillcolor=image.getpixel((0, 0)))
    image = ImageEnhance.Brightness(image).enhance(rng.uniform(.78, 1.17))
    if condition == "grain":
        return add_grain(image, rng.randint(8, 30), rng)
    if condition == "defocus":
        return image.filter(ImageFilter.GaussianBlur(rng.uniform(.7, 2.1)))
    if condition == "downsample":
        return jpeg_loss(reduce_resolution(image, rng.uniform(.23, .58)), rng.randint(48, 88))
    if condition in ("partial", "glare"):
        image = streak(image, rng, split, condition == "partial")
        return jpeg_loss(reduce_resolution(image, rng.uniform(.56, .87)), rng.randint(50, 87))
    if condition == "motion":
        dx, dy = rng.randint(2, 5), rng.choice((-2, -1, 0, 1, 2))
        result = image
        for i, direction in enumerate((-1, 1), start=2):
            result = Image.blend(result, ImageChops.offset(image, dx * direction, dy * direction), 1 / i)
        return result
    if condition == "jpeg":
        return jpeg_loss(image, rng.randint(22, 58))
    raise ValueError(f"unknown camera condition {condition}")


def render(task, split, label, index, assets, rng):
    if label == UNKNOWN:
        image, extra = negative_example(task, split, index, assets, rng)
    elif task == "code":
        font = rng.choice(assets["fonts"][split])
        image = render_camera_code(label.upper(), split, {split: [font]}, rng)
        extra = {"source_group": f"font:{Path(font).name}"}
    else:
        image = render_symbol(label, assets["symbol_font"], rng, split, codes=assets["aliases"].get(label, ()))
        extra = {"source_group": f"symbol-style:{split}"}
    if task == "symbol" and extra.get("negative_kind") != "fully-obscured":
        image = procedural_type_line(image, rng, split, unknown=label == UNKNOWN)
    return image, extra


def render_class(args):
    task, split, label, start, stop, seed, assets = args
    samples = []
    for index in range(start, stop):
        rng = sample_rng(seed, task, split, label, index)
        condition = CONDITIONS[index % len(CONDITIONS)]
        image, extra = render(task, split, label, index, assets, rng)
        image = camera(image, condition, rng, split)
        encoded = BytesIO()
        image.save(encoded, format="PNG", compress_level=1)
        name = f"class_{label}/{index:05d}.png"
        row = dict(path=name, label=label, condition=condition, **extra)
        samples.append((row, encoded.getvalue()))
    return samples


def write_split(output, task, split, labels, count, unknown_count, seed, assets, pool):
    stem = f"{task}-{split}"
    batches = [(task, split, label, 0, count, seed, assets) for label in labels if label != UNKNOWN]
    batches.extend((task, split, UNKNOWN, start, min(start + 128, unknown_count), seed, assets)
                   for start in range(0, unknown_count, 128))
    # Limit queued PNGs while letting each worker render and encode a class.
    results = (pool.map(render_class, batches, buffersize=12) if pool and sys.version_info >= (3, 14)
               else pool.map(render_class, batches) if pool else map(render_class, batches))
    with zipfile.ZipFile(output / f"{stem}.zip", "x") as archive, \
            (output / f"{stem}.jsonl").open("x", encoding="utf8", newline="\n") as manifest:
        for samples in results:
            for row, data in samples:
                archive.writestr(zipfile.ZipInfo(row["path"]), data)
                manifest.write(json.dumps(row, separators=(",", ":")) + "\n")
    print(f"{stem}: {count * (len(labels) - 1) + unknown_count:,} images, {len(labels):,} classes", flush=True)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new dataset directory")
    parser.add_argument("--tasks", nargs="+", choices=("code", "symbol"), default=["code", "symbol"])
    parser.add_argument("--bulk", type=Path, default=DATA / "scryfall/default_cards.jsonl.gz")
    parser.add_argument("--codes", nargs="+", help="explicit visible codes / symbol aliases, e.g. FDN BLB")
    parser.add_argument("--train-font", type=Path, action="append")
    parser.add_argument("--validation-font", type=Path, action="append")
    parser.add_argument("--symbol-css", type=Path, default=KEYRUNE / "keyrune.css")
    parser.add_argument("--symbol-font", type=Path, default=KEYRUNE / "keyrune.ttf")
    parser.add_argument("--train-per-class", type=int, default=192)
    parser.add_argument("--validation-per-class", type=int, default=40)
    parser.add_argument("--train-unknown", type=int, default=4096, help="training negatives per task (default: 4096)")
    parser.add_argument("--validation-unknown", type=int, default=1600, help="validation negatives per task (default: 1600)")
    parser.add_argument("--workers", type=int, default=1, help="parallel rendering processes")
    parser.add_argument("--seed", type=int, default=675822)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("output directory already exists; choose a new directory")
    unknown_counts = {"train": args.train_unknown, "validation": args.validation_unknown}
    if min(args.train_per_class, args.validation_per_class, args.workers, *unknown_counts.values()) < 1:
        parser.error("image counts and worker count must be positive")
    if args.codes and any(not code.isascii() or not code.isalnum() or not 2 <= len(code) <= 6
                          for code in args.codes):
        parser.error("set codes must be 2 to 6 ASCII letters or digits")
    tasks = list(dict.fromkeys(args.tasks))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        assets, classes, sources = {}, {}, {}
        if not args.codes or ("code" in tasks and args.bulk.is_file()):
            sources["catalogue_sha256"] = digest(args.bulk)
        if "code" in tasks:
            codes = args.codes or code_vocabulary(args.bulk)
            classes["code"] = sorted({code.lower() for code in codes})
            fonts = code_fonts(args.train_font, args.validation_font)
            assets["fonts"] = {split: [str(p) for p in paths] for split, paths in fonts.items()}
            sources["fonts"] = {split: {Path(p).name: digest(p) if Path(p).is_file() else p for p in paths}
                                for split, paths in assets["fonts"].items()}
        if "symbol" in tasks:
            codes = {c.lower() for c in args.codes} if args.codes else symbol_codes(args.bulk)
            assets["aliases"] = load_symbols(args.symbol_css, args.symbol_font, codes)
            assets["symbol_font"] = str(args.symbol_font)
            classes["symbol"] = sorted(assets["aliases"])
            sources["symbol_css_sha256"] = digest(args.symbol_css)
            sources["symbol_font_sha256"] = digest(args.symbol_font)
        if any(not values for values in classes.values()):
            parser.error("no eligible labels for a requested task")
        assets["negatives"] = negative_assets(tasks, classes, bulk_path=args.bulk, symbol_css=args.symbol_css,
                                              symbol_font=args.symbol_font)
        metadata = dict(version=3, seed=args.seed, classes=classes, unknown_label=UNKNOWN, sources=sources,
                        counts_per_class=dict(train=args.train_per_class, validation=args.validation_per_class),
                        unknown_counts=unknown_counts,
                        recipe={"source_pixels": "fully procedural",
                                "unsupported_identity_buckets": {"stress": 0, "train": 1, "validation": 2},
                                "set_codes": "font-family holdout, camera-scale rasterized glyphs",
                                "type_lines": "procedural paper, ink, frame edges, split-specific tints and texture",
                                "compound_conditions": {"downsample": ["downsample", "JPEG"],
                                                        "glare": ["glare", "downsample", "JPEG"],
                                                        "partial": ["partial occlusion", "downsample", "JPEG"]}})
        with tempfile.TemporaryDirectory(prefix=".set-images-", dir=args.output.parent) as stage:
            output = Path(stage) / "dataset"
            output.mkdir()
            if "symbol" in tasks:
                write_json(output / "symbol-aliases.json", assets["aliases"])
            pool = ProcessPoolExecutor(max_workers=args.workers) if args.workers > 1 else None
            try:
                for task in tasks:
                    for split, count in metadata["counts_per_class"].items():
                        write_split(output, task, split, [*classes[task], UNKNOWN], count,
                                    unknown_counts[split], args.seed, assets, pool)
            finally:
                if pool:
                    pool.shutdown(cancel_futures=True)
            write_json(output / "dataset.json", metadata)
            if args.output.exists():
                parser.error("output appeared while rendering; choose a new directory")
            output.rename(args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
