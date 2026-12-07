"""Vocabulary and clean glyph crops for the synthetic printed set-code dataset.

Default training families include the bundled JetBrains Mono plus installed Arial,
Consolas, Liberation Sans or DejaVu Sans Mono. Validation uses the bundled Figtree
plus installed Tahoma, Verdana or DejaVu Sans. If FreeType cannot read a bundled
webfont, install DejaVu fonts or pass paths to two different font families.
"""
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from decklab.lib.card_index import _iter_jsonl


_CODE = re.compile(r"[A-Z0-9]{3,4}")
_SET_TYPES = {"core", "expansion", "commander", "masters", "draft_innovation", "duel_deck", "eternal"}
# Public digital fronts independently verified to print these literal codes, even
# on borderless or alternate-frame treatments. Other collector products need
# their own evidence: catalog membership alone does not establish a visible mark.
_VERIFIED = {"clu", "ddn", "hoc", "j22", "j25", "jmp", "mar", "sld", "tle"}
_REPRODUCED = {"mb1", "mb2", "mbc", "plst", "slx"}
_WEBFONTS = Path(__file__).resolve().parents[1] / "decklab" / "web" / "fonts"
_DEFAULT_FONTS = {
    "train": (_WEBFONTS / "jetbrains-mono.woff2", "arialbd.ttf", "consolab.ttf",
              "Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSansMono-Bold.ttf"),
    "validation": (_WEBFONTS / "figtree.woff2", "tahomabd.ttf", "Verdana Bold.ttf",
                   "DejaVuSans-Bold.ttf"),
}


def code_vocabulary(bulk_path):
    """Candidate visible codes from sets with at least one conventional paper face."""
    codes = set()
    for card in _iter_jsonl(bulk_path):
        code = card.get("set", "")
        if code.upper() in codes:
            continue
        verified = code in _VERIFIED
        if not verified and card.get("set_type") not in _SET_TYPES:
            continue
        if (code in _REPRODUCED or not _CODE.fullmatch(code.upper())
                or card.get("frame") != "2015" or card.get("layout") != "normal"
                or (not verified and (card.get("border_color", "black") not in {"black", "white"}
                                      or any(effect != "legendary" for effect in card.get("frame_effects", ()))))
                or card.get("released_at", "") < "2014-07-01"
                or card.get("lang") != "en" or "paper" not in card.get("games", ())
                or card.get("promo") or card.get("digital") or card.get("oversized")):
            continue
        codes.add(code.upper())
    return codes


@lru_cache(maxsize=64)
def _font(descriptor):
    if descriptor == "pillow-default":
        return ImageFont.load_default(size=96)
    return ImageFont.truetype(descriptor, size=96)


def code_fonts(train_paths=None, validation_paths=None):
    """Resolve split-specific font paths, rejecting shared families even for renamed files."""
    choices = {}
    families = {}
    for split, paths in (("train", train_paths), ("validation", validation_paths)):
        selected = {}
        for path in paths or _DEFAULT_FONTS[split]:
            descriptor = str(path)
            if paths and descriptor != "pillow-default":
                if not Path(path).is_file():
                    raise ValueError(f"Cannot find {split} font {path}")
                descriptor = str(Path(path).resolve())
            try:
                font = _font(descriptor)
            except (OSError, ValueError) as error:
                if paths:
                    raise ValueError(f"Cannot load {split} font {path}: {error}") from error
                continue
            if descriptor != "pillow-default":
                descriptor = str(Path(font.path).resolve())
            selected[descriptor] = font.getname()[0].casefold()
        if not selected:
            selected["pillow-default"] = _font("pillow-default").getname()[0].casefold()
        choices[split] = list(selected)
        families[split] = set(selected.values())

    shared = sorted(families["train"] & families["validation"])
    if shared:
        raise ValueError("Training and validation require separate font families. "
                         f"Both use {', '.join(shared)}. Supply distinct font paths.")
    return choices


def render_code(label, split, fonts, rng):
    """Render code or negative-example text, centered like the runtime set-code crop."""
    dark = rng.randint(5, 39)
    light = rng.randint(195, 250)
    crop = Image.new("RGB", (128, 48), (dark,) * 3)
    if not label:
        if rng.random() < .35:
            x, y = rng.randint(116, 125), rng.randint(16, 32)
            ImageDraw.Draw(crop).ellipse((x, y, x + 3, y + 3), fill=(light,) * 3)
        return crop
    font = _font(rng.choice(fonts[split]))
    stroke = rng.choice((0, 0, 1, 2))
    left, top, right, bottom = font.getbbox(label, stroke_width=stroke)
    # A subsetted text font can lack ink for a neighbouring footer ornament.
    if right <= left or bottom <= top:
        return crop
    mask = Image.new("L", (right - left, bottom - top))
    ImageDraw.Draw(mask).text((-left, -top), label, fill=255, font=font, stroke_width=stroke)
    height = rng.randint(26, 34)
    width = min(113, round(mask.width * height / mask.height * rng.uniform(.93, 1.07)))
    mask = mask.resize((width, height), Image.Resampling.LANCZOS)
    x = min(128 - width, max(0, (128 - width) // 2 + rng.randint(-7, 7)))
    y = (48 - height) // 2 + rng.randint(-3, 3)
    crop.paste((light,) * 3, (x, y), mask)
    return crop


@lru_cache(maxsize=256)
def _camera_font(descriptor, size):
    if descriptor == "pillow-default":
        return ImageFont.load_default(size=size)
    return ImageFont.truetype(descriptor, size=size)


@lru_cache(maxsize=8192)
def _native_glyph(descriptor, size, char, monochrome):
    """Keep the native pixel grid, baseline and counters produced by FreeType hinting."""
    font = _camera_font(descriptor, size)
    left, top, right, bottom = font.getbbox(char, anchor="ls")
    if right <= left or bottom <= top:
        return None, top, round(font.getlength(char))
    glyph = Image.new("L", (right - left, bottom - top))
    draw = ImageDraw.Draw(glyph)
    draw.fontmode = "1" if monochrome else "L"
    draw.text((-left, -top), char, font=font, anchor="ls", fill=255)
    box = glyph.getbbox()
    if box is None:
        return None, top, round(font.getlength(char))
    return glyph.crop(box), top + box[1], box[2] - box[0]


def render_camera_code(label, split, fonts, rng):
    """Render a small printed word before camera resampling and runtime crop normalization.

    Neighbouring text fragments and unseen words can use the same image formation
    as labelled classes. Strong glare, partial occlusion and motion are separate
    dataset conditions applied to the normalized crop.
    """
    descriptor = rng.choice(fonts[split])
    size = round(rng.triangular(11, 39, 16))
    monochrome = size >= 14 and rng.random() < .24
    glyphs = [_native_glyph(descriptor, size, char, monochrome) for char in label]
    ink = [(glyph, top) for glyph, top, _ in glyphs if glyph is not None]
    top = min((y for _, y in ink), default=0)
    height = max((y + glyph.height for glyph, y in ink), default=10) - top
    # The footer has visibly separated capitals. At runtime's 30 px cap height,
    # approximately 6–10 px of inter-letter paper is common in the training fronts.
    gap = rng.uniform(.16, .34) * height
    width = max(1, round(sum(adv for _, _, adv in glyphs) + gap * max(0, len(glyphs)-1)))
    pad = 3
    word = Image.new("L", (width + 2*pad, height + 2*pad))
    x = float(pad)
    for glyph, y, advance in glyphs:
        if glyph is not None:
            word.paste(glyph, (round(x), pad + y - top))
        x += advance + gap

    # Small changes to ink width have a large effect on a seven-pixel letter.
    # Blend rather than applying a full one-pixel expansion/erosion.
    if ink:
        spread = rng.uniform(-.23, .48)
        extremum = ImageFilter.MaxFilter(3) if spread >= 0 else ImageFilter.MinFilter(3)
        word = Image.blend(word, word.filter(extremum), abs(spread))
        word = word.transform(word.size, Image.Transform.AFFINE,
                              (1, 0, rng.uniform(-.44, .44), 0, 1, rng.uniform(-.44, .44)),
                              Image.Resampling.BILINEAR)
    sensor_scale = max(7/height, rng.uniform(.65, 1.13))
    size = (max(1, round(word.width * sensor_scale * rng.uniform(1.0, 1.18))),
            max(1, round(word.height * sensor_scale)))
    word = word.resize(size, rng.choice((Image.Resampling.BOX, Image.Resampling.BICUBIC)))
    bbox = word.point(lambda value: 255 if value > 93 else 0).getbbox()
    if bbox:
        left, top, right, bottom = bbox
        word = word.crop((left-1, top-1, right+1, bottom+1))

    dark = round(rng.triangular(0, 85, 3))
    light = round(rng.triangular(173, 255, 252))
    cast = [rng.randint(-7, 7) for _ in range(3)]
    ground = tuple(max(0, dark + value) for value in cast)
    paper = tuple(min(255, light + value) for value in cast)
    mark = Image.composite(Image.new("RGB", word.size, paper), Image.new("RGB", word.size, ground), word)
    # Sensor noise belongs to the sampled region. The scanner extends the
    # local paper colour outside that region when it centers an observed mark.
    grain = rng.randint(1, 9)
    noise = Image.frombytes("L", word.size, rng.randbytes(word.width * word.height))
    noise = noise.point([grain + round(grain * (i - 127.5) / 127.5) for i in range(256)])
    mark = ImageChops.add(mark, noise.convert("RGB"), offset=-grain)
    crop = Image.new("RGB", (128, 48), ground)
    if bbox:
        scale = min(110 / (right-left), 30 / (bottom-top))
        out_size = (min(128, max(1, round(word.width*scale))),
                    min(48, max(1, round(word.height*scale))))
    else:
        out_size = (rng.randint(50, 105), rng.randint(25, 37))
    mark = mark.resize(out_size, Image.Resampling.BICUBIC)
    crop.paste(mark, ((128-mark.width)//2, (48-mark.height)//2))
    if rng.random() < .09:
        # A sliver of an adjacent line or separator can fall inside the one-pixel rim.
        edge_x = (128-mark.width)//2 + rng.randrange(mark.width)
        edge_y = (48-mark.height)//2 + rng.choice((0, mark.height-1))
        shade = tuple(round(.55*a + .45*b) for a, b in zip(ground, paper))
        ImageDraw.Draw(crop).line((edge_x, edge_y, edge_x + rng.randint(1, 5), edge_y), fill=shade)
    return crop
