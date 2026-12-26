"""Generate labeled synthetic MTG set-code and expansion-symbol image archives."""
import argparse
import hashlib
import json
import random
import sys
import tempfile
import zipfile
import zlib
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from decklab.lib import venv
from decklab.lib.card_index import _iter_jsonl

venv.activate()
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter
from scripts.set_models.lib.set_dataset_classic import classic_context_example, context_fonts
from scripts.set_models.lib.set_dataset_codes import code_fonts, code_vocabulary, render_camera_code
from scripts.set_models.lib.set_dataset_geometry import rectification
from scripts.set_models.lib.set_dataset_negatives import absent_example, negative_assets, negative_example
from scripts.set_models.lib.set_dataset_symbols import BLACK_MARKS, load_symbols, render_symbol
from scripts.set_models.lib.set_dataset_paper import procedural_type_line

DATA = ROOT / "decklab/data"
KEYRUNE = DATA / "set-dataset-assets/keyrune-v3.19.0"
BULK = DATA / "scryfall/default_cards.jsonl.gz"
REGISTRY = DATA / "set-dataset-assets/paper-set-catalogue.json"
SYMBOL_ICONS = DATA / "set-dataset-assets/scryfall-icons"
UNKNOWN = "_unreadable"
ABSENT = "_absent"
CONDITIONS = ("clean", "grain", "defocus", "downsample", "glare", "partial", "motion", "jpeg")
ABSENT_CONDITIONS = ("clean", "light-grain", "light-defocus", "light-downsample", "light-jpeg")


def digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def sample_rng(seed, task, split, label, index):
    return random.Random(f"decklab-set-images-v4/{seed}/{task}/{split}/{label}/{index}")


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
    # A no-mark label requires visible context in its expected slot.
    if condition == "light-grain":
        return add_grain(image, rng.randint(2, 8), rng)
    if condition == "light-defocus":
        return image.filter(ImageFilter.GaussianBlur(rng.uniform(.25, .7)))
    if condition == "light-downsample":
        return reduce_resolution(image, rng.uniform(.77, .91))
    if condition == "light-jpeg":
        return jpeg_loss(image, rng.randint(69, 90))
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
    if label == ABSENT:
        return absent_example(task, split, index, assets, rng)
    if label == UNKNOWN:
        image, extra = negative_example(task, split, index, assets, rng)
    elif task == "code":
        font = rng.choice(assets["fonts"][split])
        image = render_camera_code(label.upper(), split, {split: [font]}, rng)
        extra = {"source_group": f"font:{Path(font).name}"}
    else:
        image = render_symbol(label, assets["symbol_font"], rng, split, codes=assets["aliases"].get(label, ()),
                              icon_dir=assets.get("symbol_icons"))
        extra = {"source_group": f"symbol-style:{split}"}
        # Marked and unmarked old cards can have the same type-line stock. Keep
        # native mark-centered crops in training while sampling the contextual view.
        period = 5 if label in assets["classic_shapes"] else 19
        phase = zlib.crc32(f"{split}/{label}".encode("ascii"))
        # A full-context symbol is small enough for the opaque partial-condition
        # streak to erase it completely. Use the normal tight crop for that case.
        if (index + phase) % period == 0 and CONDITIONS[index % len(CONDITIONS)] != "partial":
            image = classic_context_example(split, index, rng, assets.get("fonts"), mark_image=image)
            extra.update(contextual_crop=True, material="classic-marked-context")
    if (task == "symbol" and not extra.get("contextual_crop")
            and extra.get("negative_kind") not in ("fully-obscured", "frame-fragment")):
        image = procedural_type_line(image, rng, split, unknown=label == UNKNOWN)
    return image, extra


def render_class(args, assets):
    task, split, label, start, stop, seed = args
    samples = []
    for index in range(start, stop):
        rng = sample_rng(seed, task, split, label, index)
        conditions = ABSENT_CONDITIONS if label == ABSENT else CONDITIONS
        condition = conditions[index % len(conditions)]
        image, extra = render(task, split, label, index, assets, rng)
        image, geometry = rectification(image, task, split, label, index, rng)
        image = camera(image, condition, rng, split)
        encoded = BytesIO()
        image.save(encoded, format="PNG", compress_level=1)
        name = f"class_{label}/{index:05d}.png"
        row = dict(path=name, label=label, condition=condition, **extra, **geometry)
        samples.append((row, encoded.getvalue()))
    return samples


_WORKER_ASSETS = None


def initialize_worker(assets):
    # A Windows-spawned process only needs the complete catalogue/font bank once.
    global _WORKER_ASSETS
    _WORKER_ASSETS = assets


def render_worker(batch):
    return render_class(batch, _WORKER_ASSETS)


def write_split(output, task, split, counts, seed, assets, pool):
    stem = f"{task}-{split}"
    batches = [(task, split, label, start, min(start + 128, count), seed)
               for label, count in counts.items() for start in range(0, count, 128)]
    # Limit queued PNGs while letting each worker render and encode a class.
    results = (pool.map(render_worker, batches, buffersize=24) if pool and sys.version_info >= (3, 14)
               else pool.map(render_worker, batches) if pool else (render_class(batch, assets) for batch in batches))
    with zipfile.ZipFile(output / f"{stem}.zip", "x") as archive, \
            (output / f"{stem}.jsonl").open("x", encoding="utf8", newline="\n") as manifest:
        for samples in results:
            for row, data in samples:
                archive.writestr(zipfile.ZipInfo(row["path"]), data)
                manifest.write(json.dumps(row, separators=(",", ":")) + "\n")
    print(f"{stem}: {sum(counts.values()):,} images, {len(counts):,} classes", flush=True)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf8")


def code_words(bulk_path, requested, registry):
    if requested:
        return sorted({code.lower() for code in requested})
    words = {code.lower() for code in code_vocabulary(bulk_path)}
    if registry:
        for code, entry in registry["sets"].items():
            # The output names a sequence of printed glyphs. The separate registry
            # describes which editions actually use it and where it can be absent.
            footer = entry.get("footer", {})
            observed = {word for words in footer.get("printing_families", {}).values() for word in words}
            for word in (code, *footer.get("families", ()), *observed):
                if isinstance(word, str) and word.isascii() and word.isalnum() and 2 <= len(word) <= 6:
                    words.add(word.lower())
    return sorted(words)


def classic_shapes(aliases, bulk_path=None):
    early = BLACK_MARKS
    if bulk_path is not None:
        early = {card["set"] for card in _iter_jsonl(bulk_path) if card.get("set") and not card.get("digital")
                 and card.get("frame") in {"1993", "1997"} and "paper" in (card.get("games") or ())}
    return {shape for shape, codes in aliases.items() if early.intersection(codes)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new dataset directory")
    parser.add_argument("--tasks", nargs="+", choices=("code", "symbol"), default=["code", "symbol"])
    parser.add_argument("--bulk", type=Path, default=BULK)
    parser.add_argument("--codes", nargs="+", help="explicit visible codes / symbol aliases, e.g. FDN BLB")
    parser.add_argument("--registry", type=Path, help="paper-set-catalogue.json generated by scripts.set_models.set_catalogue; "
                        "supply it with --codes when generating a subset for model training")
    parser.add_argument("--train-font", type=Path, action="append")
    parser.add_argument("--validation-font", type=Path, action="append")
    parser.add_argument("--symbol-css", type=Path, default=KEYRUNE / "keyrune.css")
    parser.add_argument("--symbol-font", type=Path, default=KEYRUNE / "keyrune.ttf")
    parser.add_argument("--symbol-icons", type=Path, default=SYMBOL_ICONS, help="catalogue expansion-symbol masks")
    parser.add_argument("--train-per-class", type=int, default=192)
    parser.add_argument("--validation-per-class", type=int, default=40)
    parser.add_argument("--train-unknown", type=int, default=12288, help="training negatives per task (default: 12288)")
    parser.add_argument("--validation-unknown", type=int, default=3200, help="validation negatives per task (default: 3200)")
    parser.add_argument("--train-no-mark", type=int, default=2048, help="clear no-mark training samples per task")
    parser.add_argument("--validation-no-mark", type=int, default=800, help="clear no-mark validation samples per task")
    parser.add_argument("--workers", type=int, default=1, help="parallel rendering processes")
    parser.add_argument("--seed", type=int, default=804261)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("output directory already exists; choose a new directory")
    unknown_counts = {"train": args.train_unknown, "validation": args.validation_unknown}
    absent_counts = {"train": args.train_no_mark, "validation": args.validation_no_mark}
    if min(args.train_per_class, args.validation_per_class, args.workers,
           *unknown_counts.values(), *absent_counts.values()) < 1:
        parser.error("image counts and worker count must be positive")
    if args.codes and any(not code.isascii() or not code.isalnum() or not 2 <= len(code) <= 6
                          for code in args.codes):
        parser.error("set codes must be 2 to 6 ASCII letters or digits")
    tasks = list(dict.fromkeys(args.tasks))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        assets, classes, sources = {}, {}, {}
        registry_path = args.registry
        if not registry_path and not args.codes and (args.bulk.resolve() == BULK.resolve() or "symbol" in tasks):
            registry_path = REGISTRY
        registry = None
        if registry_path:
            from scripts.set_models.set_catalogue import load_registry
            registry = load_registry(registry_path)
            registry_bytes = registry_path.read_bytes()
            sources["catalogue_registry_sha256"] = hashlib.sha256(registry_bytes).hexdigest()
        if not args.codes or (args.bulk.is_file() and ("code" in tasks or registry is not None)):
            sources["catalogue_sha256"] = digest(args.bulk)
        # Type-line and absent-footer context also contains adjacent printed text.
        # A symbol-only run should use the same split fonts as a combined run.
        fonts = code_fonts(args.train_font, args.validation_font)
        assets["fonts"] = {split: [str(p) for p in paths] for split, paths in fonts.items()}
        sources["fonts"] = {split: {Path(p).name: digest(p) if Path(p).is_file() else p for p in paths}
                            for split, paths in assets["fonts"].items()}
        if "code" in tasks:
            classes["code"] = code_words(args.bulk, args.codes, registry)
        if "symbol" in tasks:
            sources["classic_context_fonts"] = {
                split: {Path(p).name: digest(p) if Path(p).is_file() else p for p in context_fonts(split, fonts)}
                for split in ("train", "validation")}
            if registry is None:
                assets["aliases"] = load_symbols(args.symbol_css, args.symbol_font, args.codes)
            else:
                from scripts.set_models.lib.set_dataset_symbols import load_registry_symbols
                aliases = load_registry_symbols(registry, args.symbol_css, args.symbol_font, args.symbol_icons)
                if args.codes:
                    wanted = {code.lower() for code in args.codes}
                    drawings = {mark.get("label") for mark in registry.get("catalogue_icons", {}).values()
                                if wanted.intersection(mark["sets"])}
                    aliases = {mark: sorted(wanted.intersection(codes)) for mark, codes in aliases.items()
                               if mark in drawings or wanted.intersection(codes)}
                assets["aliases"] = aliases
            assets["symbol_icons"] = str(args.symbol_icons)
            assets["symbol_font"] = str(args.symbol_font)
            classes["symbol"] = sorted(assets["aliases"])
            assets["classic_shapes"] = classic_shapes(assets["aliases"],
                                                      args.bulk if "catalogue_sha256" in sources else None)
            sources["symbol_css_sha256"] = digest(args.symbol_css)
            sources["symbol_font_sha256"] = digest(args.symbol_font)
        if any(not values for values in classes.values()):
            parser.error("no eligible labels for a requested task")
        assets["negatives"] = negative_assets(tasks, classes, bulk_path=args.bulk, symbol_css=args.symbol_css,
                                              symbol_font=args.symbol_font, symbol_icons=args.symbol_icons)
        metadata = {"version": 4, "seed": args.seed, "classes": classes, "unknown_label": UNKNOWN,
                    "no_mark_label": ABSENT, "sources": sources,
                    "counts_per_class": {"train": args.train_per_class, "validation": args.validation_per_class},
                    "unknown_counts": unknown_counts, "no_mark_counts": absent_counts,
                    "recipe": {"source_pixels": "fully procedural",
                               "unsupported_identity_buckets": {"stress": 0, "train": 1, "validation": 2},
                               "set_codes": "literal catalogue words only, font-family holdout, camera-scale rasterized glyphs",
                               "no_mark": "intact neighboring print and frame around a clear empty mark slot",
                               "classic_symbol_context": "procedural historic stock, illustration and rules borders, type-line fragments and occluded controls",
                               "classic_marked_crops": "except opaque partial occlusion: one in five on shapes compatible with 1993/1997 frames, one in nineteen otherwise",
                               "geometry": "residual rectification before camera damage; per-sample parameters in the manifest",
                               "type_lines": "procedural paper, ink, frame edges, split-specific tints and texture",
                               "compound_conditions": {"downsample": ["downsample", "JPEG"],
                                                       "glare": ["glare", "downsample", "JPEG"],
                                                       "partial": ["partial occlusion", "downsample", "JPEG"]}}}
        with tempfile.TemporaryDirectory(prefix=".set-images-", dir=args.output.parent) as stage:
            output = Path(stage) / "dataset"
            output.mkdir()
            if "symbol" in tasks:
                write_json(output / "symbol-aliases.json", assets["aliases"])
            if registry_path:
                (output / "paper-set-catalogue.json").write_bytes(registry_bytes)
            pool = (ProcessPoolExecutor(max_workers=args.workers, initializer=initialize_worker,
                                        initargs=(assets,)) if args.workers > 1 else None)
            try:
                for task in tasks:
                    for split, count in metadata["counts_per_class"].items():
                        counts = dict.fromkeys(classes[task], count)
                        counts.update({ABSENT: absent_counts[split], UNKNOWN: unknown_counts[split]})
                        write_split(output, task, split, counts, args.seed, assets, pool)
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
