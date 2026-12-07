"""Unsupported identities and absent marks for set-code and symbol classifiers."""
import math
import random
import string
from pathlib import Path

from PIL import Image, ImageDraw

from decklab.lib.card_index import _iter_jsonl
from scripts.set_dataset_codes import render_camera_code
from scripts.set_dataset_symbols import render_symbol
from scripts.set_model_oov import stress_bucket, unseen_symbols


SPLITS = {"train": 1, "validation": 2}
_ALPHABET = string.ascii_uppercase + string.digits
_CONFUSABLES = str.maketrans({"0": "O", "1": "I", "L": "I"})


def _code_pools(labels, bulk_path):
    """Mix near misses and unrelated codes. Exclude every catalog code and its visual twins."""
    trained = sorted(label.upper() for label in labels if label != "_unreadable")
    blocked = set(trained)
    if bulk_path and Path(bulk_path).is_file():
        blocked.update(row["set"].upper() for row in _iter_jsonl(bulk_path) if row.get("set"))
    blocked_shapes = {label.translate(_CONFUSABLES) for label in blocked}
    neighbours = {base[:i] + char + base[i + 1:] for base in trained
                  for i in range(len(base)) for char in _ALPHABET}
    pools = {}
    for split, bucket in SPLITS.items():
        rng = random.Random(f"set-negative-words-v2/{split}")
        near = sorted(label for label in neighbours
                      if label.translate(_CONFUSABLES) not in blocked_shapes and stress_bucket("code", label) == bucket)
        rng.shuffle(near)
        # The catalogue mostly uses three glyphs, but includes longer and numeric codes.
        far = []
        seen = set(neighbours)
        while len(far) < 1800:
            label = "".join(rng.choices(_ALPHABET, k=rng.choice((3, 3, 3, 4))))
            if (label not in seen and label.translate(_CONFUSABLES) not in blocked_shapes
                    and stress_bucket("code", label) == bucket):
                far.append(label)
                seen.add(label)
        pools[split] = {"neighbour": near, "unrelated": far}
    return pools


def negative_assets(tasks, classes, *, bulk_path, symbol_css, symbol_font):
    """Serializable identity pools for each split. Bucket zero belongs to the independent stress test."""
    result = {}
    if "code" in tasks:
        result["code"] = _code_pools(classes["code"], bulk_path)
    if "symbol" in tasks:
        glyphs = unseen_symbols(symbol_css, symbol_font, classes["symbol"])
        pools = {}
        for split, bucket in SPLITS.items():
            identities = [label for label in glyphs if stress_bucket("symbol", label) == bucket]
            if not identities:
                # Tiny user vocabularies/fonts can exhaust the printable symbols. Draw unique
                # ink marks with stable geometry so they can still be held out by identity.
                identities = [f"stain-{i}" for i in range(256)
                              if stress_bucket("symbol", f"stain-{i}") == bucket]
            random.Random(f"set-negative-marks-v2/{split}").shuffle(identities)
            pools[split] = identities
        result["symbol"] = pools
    return result


def _stain(label, font, rng, split):
    patch = render_symbol(None, font, rng, split)
    draw = ImageDraw.Draw(patch)
    shape = random.Random(label)
    x, y = (rng.randint(74, 86), rng.randint(43, 53))
    paper = patch.getpixel((x, y))
    size = rng.uniform(.8, 1.05)
    points = []
    for i in range(16):
        angle = i * math.tau / 16
        radius = shape.uniform(.42, 1.05) * size
        points.append((x + 38 * radius * math.cos(angle), y + 25 * radius * math.sin(angle)))
    shade = rng.randint(27, 90)
    draw.polygon(points, fill=(shade, shade - 5, shade - 8))
    for _ in range(4):
        px, py = x + shape.randrange(-14, 15), y + shape.randrange(-9, 10)
        draw.ellipse((px, py, px + shape.randrange(2, 8), py + shape.randrange(2, 7)), fill=paper)
    return patch


def negative_example(task, split, index, assets, rng):
    """Return a clean unreadable-class sample and metadata before shared camera augmentation."""
    cycle, kind = divmod(index, 5)
    hard = kind < 3
    ordinal = cycle * 3 + kind
    if task == "code":
        font = rng.choice(assets["fonts"][split])
        fonts = {split: [font]}
        group = f"font:{Path(font).name}"
        if hard:
            pools = assets["negatives"]["code"][split]
            family = "neighbour" if ordinal % 2 == 0 and pools["neighbour"] else "unrelated"
            values = pools[family]
            identity = values[(ordinal // 2) % len(values)]
            image = render_camera_code(identity, split, fonts, rng)
            return image, {"source_group": group, "negative_kind": f"unsupported-{family}-code",
                           "unsupported_identity": identity.lower()}
        glyphs = rng.choice(("• EN", "★", "/", f"{rng.randrange(1000):03d}/", "• JP"))
        image = render_camera_code(glyphs if kind == 3 else "", split, fonts, rng)
        name = "footer-fragment" if kind == 3 else "empty-code"
    else:
        font = assets["symbol_font"]
        group = f"symbol-style:{split}"
        if hard:
            values = assets["negatives"]["symbol"][split]
            identity = values[ordinal % len(values)]
            if identity.startswith("stain-"):
                image = _stain(identity, font, rng, split)
                name = "unfamiliar-ink"
            else:
                image = render_symbol(identity, font, rng, split)
                name = "unsupported-glyph"
            return image, {"source_group": group, "negative_kind": name, "unsupported_identity": identity}
        image = render_symbol(None, font, rng, split)
        name = "empty-type-line"
        if kind == 3:
            # A misplaced crop can catch a frame seam or lettering at the edge.
            draw = ImageDraw.Draw(image)
            x, y = rng.randint(-20, 10), rng.randint(12, 56)
            draw.line([(x, y), (x + 12, y + 12), (x + 25, y - 2)], fill=(65, 58, 49), width=4)
            name = "frame-fragment"
    if kind == 4 and cycle % 3 == 0:
        value = rng.choice((18, 33, 220, 230, 241, 254))
        image = Image.new("RGB", image.size, (value,) * 3)
        name = "fully-obscured"
    return image, {"source_group": group, "negative_kind": name}
