"""Unsupported identities and absent marks for set-code and symbol classifiers."""
import math
import random
import string
from pathlib import Path

from PIL import Image, ImageDraw

from decklab.lib.card_index import _iter_jsonl
from scripts.set_models.lib.set_dataset_classic import classic_context_example
from scripts.set_models.lib.set_dataset_codes import _camera_font, render_camera_code
from scripts.set_models.lib.set_dataset_paper import _colored, _PALETTES, _ribbon, _texture
from scripts.set_models.lib.set_dataset_symbols import render_symbol
from scripts.set_models.set_model_oov import stress_bucket, unseen_symbols


SPLITS = {"train": 1, "validation": 2}
_ALPHABET = string.ascii_uppercase + string.digits
_CONFUSABLES = str.maketrans({"0": "O", "1": "I", "L": "I"})
_POOL_LIMIT = 4096


def _code_pools(labels, bulk_path):
    """Mix near misses and unrelated codes. Exclude every catalog code and its visual twins."""
    trained = sorted(label.upper() for label in labels if label.isascii() and label.isalnum())
    blocked = set(trained)
    if bulk_path and Path(bulk_path).is_file():
        blocked.update(row["set"].upper() for row in _iter_jsonl(bulk_path) if row.get("set"))
    blocked_shapes = {label.translate(_CONFUSABLES) for label in blocked}
    neighbours = {base[:i] + char + base[i + 1:] for base in trained
                  for i in range(len(base)) for char in _ALPHABET}
    # Partition the candidates once. The serialized pools copied to Windows
    # rendering workers stay bounded as new code classes enter the catalogue.
    near_by_bucket = {bucket: [] for bucket in SPLITS.values()}
    for label in sorted(neighbours):
        bucket = stress_bucket("code", label)
        if bucket in near_by_bucket and label.translate(_CONFUSABLES) not in blocked_shapes:
            near_by_bucket[bucket].append(label)
    pools = {}
    for split, bucket in SPLITS.items():
        rng = random.Random(f"set-negative-words-v4/{split}")
        near = near_by_bucket[bucket]
        rng.shuffle(near)
        # Guarantee representation of the longest/shortest neighbor forms
        # when they exist but would be diluted by ordinary three-letter words.
        by_length = {n: [s for s in near if len(s) == n] for n in range(2, 7)}
        reserve = {s for values in by_length.values() for s in values[:64]}
        near = sorted(reserve) + [s for s in near if s not in reserve][:_POOL_LIMIT - len(reserve)]
        rng.shuffle(near)
        far = []
        seen = set()
        while len(far) < _POOL_LIMIT:
            label = "".join(rng.choices(_ALPHABET, k=rng.choice((2, 3, 3, 3, 3, 4, 4, 5, 6))))
            if (label not in neighbours and label not in seen and label.translate(_CONFUSABLES) not in blocked_shapes
                    and stress_bucket("code", label) == bucket):
                far.append(label)
                seen.add(label)
        pools[split] = {"neighbour": near, "unrelated": far}
    return pools


def negative_assets(tasks, classes, *, bulk_path, symbol_css, symbol_font, symbol_icons=None):
    """Serializable identity pools for each split. Bucket zero belongs to the independent stress test."""
    result = {}
    if "code" in tasks:
        result["code"] = _code_pools(classes["code"], bulk_path)
    if "symbol" in tasks:
        labels = [label for label in classes["symbol"] if not label.startswith("_")]
        if not any(label.startswith("svg-") for label in labels):
            glyphs = unseen_symbols(symbol_css, symbol_font, labels)
        elif symbol_icons is None:
            # Without those masks we cannot exclude a supported silhouette in the other font.
            glyphs = ()
        else:
            glyphs = unseen_symbols(symbol_css, symbol_font, labels, symbol_icons=symbol_icons)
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


def absent_example(task, split, index, assets, rng):
    """An intact legacy footer/type line with its expected mark location in view."""
    if task == "symbol" and index % 9 != 8:
        image = classic_context_example(split, index, rng, assets.get("fonts"))
        return image, {"source_group": f"classic-context:{split}", "absence_kind": "classic-type-line",
                       "contextual_crop": True}
    tone, rim = rng.choice(_PALETTES[split])
    paper = _colored(tone, rng.randint(-9, 9))
    texture = _texture(rng, split, paper)
    font_path = rng.choice(assets.get("fonts", {}).get(split) or ["pillow-default"])
    # Use readable physical context that legitimately occurs on the card. A flat
    # crop has no evidence of where on the card it came from and remains unreadable.
    if task == "symbol":
        # Only every ninth symbol reaches this block. Choose the style by
        # its ordinal among those samples so each split includes both frames.
        if (index // 9) % 3 != 2:
            name = "legacy-type-line"
            image = texture
            draw = ImageDraw.Draw(image)
            top, bottom, right = rng.randint(9, 16), rng.randint(77, 86), rng.randint(143, 157)
            draw.rectangle((right, 0, 159, 95), fill=rim)
            for y, direction in ((top, -1), (bottom, 1)):
                draw.line((0, y + 2 * direction, right, y + 2 * direction),
                          fill=_colored(paper, 28), width=rng.randint(1, 3))
                draw.line((0, y, right, y), fill=_colored(rim, -40), width=rng.randint(1, 3))
            draw.line((right, 0, right, 95), fill=_colored(rim, -22), width=rng.randint(1, 3))
        else:
            name = "clear-type-line"
            image = _ribbon(rng, paper, rim, texture)
        # The last few letters can still be seen near the left edge. The
        # original English core sets include type lines without an expansion symbol.
        text = rng.choice(("Summon", "Artifact", "Land") if split == "train" else ("Interrupt", "Creature", "Instant"))
        font = _camera_font(font_path, rng.randint(17, 28))
        ink = _colored(paper, -115 if max(paper) > 100 else 138)
        ImageDraw.Draw(image).text((rng.randint(14, 39), rng.randint(41, 54)), text, anchor="rm", fill=ink, font=font)
    else:
        # On an older frame the low left region can be clear while a credit,
        # copyright year or collector fraction remains visible near its edge.
        image = texture.resize((128, 48), Image.Resampling.BILINEAR)
        draw = ImageDraw.Draw(image)
        bottom = rng.randint(39, 45)
        draw.rectangle((0, bottom, 127, 47), fill=_colored(rim, -56))
        draw.line((0, bottom - 1, 127, bottom - 1), fill=_colored(rim, 35), width=rng.randint(1, 2))
        font = _camera_font(font_path, rng.randint(8, 13))
        if index % 3 == 0:
            name = "legacy-collector-fraction"
            text = f"{rng.randint(12, 128)}/{rng.choice((143, 165, 249, 350))}"
        elif index % 3 == 1:
            name = "legacy-copyright"
            text = f"© 1993–{rng.randint(1995, 2009)}"
        else:
            name = "legacy-artist-credit"
            text = "Illus."
        ink = _colored(paper, -136 if max(paper) > 100 else 140)
        draw.text((rng.randint(71, 94), rng.randint(9, 22)), text, font=font, fill=ink, anchor="lm")
    return image, {"source_group": f"legacy-{task}:{split}:{Path(font_path).name}", "absence_kind": name}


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
                name = "unsupported-unfamiliar-ink"
            else:
                image = render_symbol(identity, font, rng, split)
                name = "unsupported-glyph"
            return image, {"source_group": group, "negative_kind": name, "unsupported_identity": identity}
        if kind == 3 and cycle % 4 != 3:
            damage = ("covered-slot", "missing-context", "defocused-slot")[cycle % 4]
            image = classic_context_example(split, index, rng, assets.get("fonts"), damage=damage)
            return image, {"source_group": f"classic-context:{split}", "negative_kind": f"uninspectable-{damage}",
                           "contextual_crop": True}
        # Without the framing rails this patch cannot establish whether the
        # expansion-symbol location was captured, even if the paper is sharp.
        paper = rng.choice(_PALETTES[split])[0]
        image = Image.new("RGB", (160, 96), _colored(paper, rng.randint(-10, 10)))
        name = "featureless-crop"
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
