"""Draw historical type-line contexts and apply the scanner's four-span crop."""
import math
import random
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageFont

from scripts.set_models.lib.set_dataset_codes import _camera_font
from scripts.set_models.lib.set_dataset_paper import _colored, _ink


# Independently sampled paper colours cover pale, dark and strongly coloured early frames.
_PAPER = {
    "train": ((62, 96, 71), (92, 110, 71), (114, 83, 66), (144, 103, 79), (67, 93, 99),
              (95, 161, 194), (68, 135, 171), (128, 126, 119), (208, 191, 167), (230, 210, 186)),
    "validation": ((73, 109, 81), (78, 97, 54), (105, 89, 73), (130, 85, 64), (88, 107, 133),
                   (90, 174, 200), (81, 146, 193), (125, 119, 111), (217, 198, 182), (196, 179, 149)),
}
_WORDS = {
    "train": ("Summon Goblins", "Summon Wall", "Artifact", "Interrupt", "Enchant Land", "Summon Elemental"),
    "validation": ("Instant", "Summon Spirit", "Enchant Artifact", "Summon Orcs", "Summon Dryads", "Summon Troll"),
}


@lru_cache(maxsize=4)
def _serifs(split):
    names = (("times.ttf", "LiberationSerif-Regular.ttf", "Times New Roman.ttf") if split == "train"
             else ("georgia.ttf", "DejaVuSerif.ttf", "Georgia.ttf"))
    usable = []
    for name in names:
        try:
            usable.append(str(ImageFont.truetype(name, 28).path))
        except OSError:
            continue
    return usable


def context_fonts(split, fonts=None):
    """Resolved serif faces or the same split-specific fallback used by the renderer."""
    return _serifs(split) or (fonts or {}).get(split) or ["pillow-default"]


def _field(size, grid, rng):
    noise = Image.frombytes("L", grid, rng.randbytes(grid[0] * grid[1]))
    return noise.resize(size, Image.Resampling.BICUBIC)


def _screen(size, rng, amplitude):
    # Two rows of differently angled dots form a repeatable fine print screen.
    n = rng.choice((11, 13, 15, 17))
    a, b = rng.choice(((3, 2), (4, 1), (2, 3)))
    tile = Image.frombytes("L", (n, n), bytes(round(128 + amplitude * .5 * (
        math.cos(math.tau * (a*x + b*y)/n) + math.cos(math.tau * (b*x - a*y)/n)))
        for y in range(n) for x in range(n)))
    while tile.width < size[0] or tile.height < size[1]:
        w, h = tile.size
        larger = Image.new("L", (min(size[0], 2*w), min(size[1], 2*h)))
        for x in range(0, larger.width, w):
            for y in range(0, larger.height, h):
                larger.paste(tile, (x, y))
        tile = larger
    return tile


def _stock(size, tint, split, rng):
    width, height = size
    long_grid = (rng.randint(8, 17), rng.randint(3, 6)) if split == "train" else (rng.randint(14, 23), rng.randint(4, 9))
    coarse = _field(size, long_grid, rng)
    middle = _field(size, (max(8, width // rng.randint(4, 8)), rng.randint(12, 29)), rng)
    cloud = Image.blend(coarse, middle, rng.uniform(.28, .55))
    swing = rng.randint(18, 52)
    stock = ImageOps.colorize(cloud, _colored(tint, -swing), _colored(tint, swing))
    veins = stock.copy()
    painter = ImageDraw.Draw(veins)
    for _ in range(rng.randint(8, 26)):
        x, y = rng.randrange(width), rng.randrange(-35, height)
        dx, dy = rng.randint(-15, 12), rng.randint(9, 33)
        pigment = rng.choice(((62, 49, 85), (192, 167, 125), (64, 107, 124), (88, 62, 45)))
        painter.line(((x, y), (x + dx//3, y + dy//2), (x + dx, y + dy)), fill=pigment, width=rng.randint(1, 3))
    stock = Image.blend(stock, veins, rng.uniform(.12, .38))
    amplitude = rng.randint(8, 24)
    dot = rng.randint(6, 23)
    fine = Image.frombytes("L", size, rng.randbytes(width * height))
    fine = fine.point([128 + round(amplitude * (v/127.5 - 1)) for v in range(256)])
    grain = ImageChops.add(fine, _screen(size, rng, dot), offset=-128)
    return ImageChops.add(stock, grain.convert("RGB"), offset=-128)


def _band(panel, end, y0, y1, upper, rng):
    """Separate printing plates for illustration and rules with independent edges and slopes."""
    w, h = panel.size
    art_tints = ((67, 73, 65), (112, 117, 147), (155, 126, 83), (133, 103, 90),
                 (80, 114, 133), (158, 128, 148), (182, 170, 145), (127, 138, 92))
    tint = (_colored(rng.choice(art_tints), rng.randint(-34, 30)) if upper
            else rng.choice(((229, 219, 203), (211, 214, 191), (206, 187, 164), (181, 203, 212), (139, 118, 93))))
    swing = rng.randint(22, 63) if upper else rng.randint(7, 20)
    face = ImageOps.colorize(_field(panel.size, (rng.randint(10, 20), rng.randint(2, 7)), rng),
                             _colored(tint, -swing), _colored(tint, swing))
    # The two slivers show illustrated and typeset areas on the same printed
    # stock. Keep their own detail and grain inside the borders.
    detail = ImageDraw.Draw(face)
    if upper:
        for _ in range(54):
            x, y = rng.randrange(w), rng.randint(-8, 23)
            detail.line((x, y, x + rng.randint(-17, 17), y + rng.randint(2, 12)),
                        fill=_colored(tint, rng.randint(-47, 47)), width=rng.randint(1, 3))
    elif rng.random() < .5:
        font = _camera_font("pillow-default", rng.randint(21, 34))
        detail.text((rng.randint(-60, 20), rng.randint(89, 99)), "creature " * 10,
                    font=font, fill=_colored(tint, -99), anchor="lt")
    grain = Image.frombytes("L", panel.size, rng.randbytes(w * h))
    grain = grain.point([round(v/13) for v in range(256)])
    face = ImageChops.add(face, grain.convert("RGB"), offset=-10)
    # The outer stock continues beyond that area's own right border. The
    # type line between these two corners often has no printed right outline.
    direction = -1 if upper else 1
    edge = [(0, y0), (end // 2, (y0 + y1) // 2 + rng.randint(-2, 2)), (end - 3, y1),
            (end, y1 + direction * rng.randint(2, 8)), (end + rng.randint(-2, 2), 0 if upper else h)]
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).polygon([*edge, (0, 0 if upper else h)], fill=255)
    panel.paste(face, mask=mask)
    draw = ImageDraw.Draw(panel)
    # Engraved edges range from gentle shading to a narrow dark rule. Art and
    # rules box carry independently adjusted strokes, even on the same card.
    draw.line([(x, y - direction * 2) for x, y in edge], fill=_colored(tint, rng.randint(4, 24)), width=rng.randint(1, 2))
    draw.line(edge, fill=_colored(tint, -rng.randint(18, 85)), width=rng.randint(1, 4))


def _print_mark(panel, rendered, pos, rng):
    glyph = _ink(rendered)
    if glyph is None:
        raise ValueError("Classic marked contexts require a visible rendered symbol.")
    rgb, alpha = glyph
    scale = min(rng.uniform(43, 85)/rgb.width, rng.uniform(35, 53)/rgb.height)
    size = tuple(max(1, round(s * scale)) for s in rgb.size)
    rgb = rgb.resize(size, Image.Resampling.LANCZOS)
    alpha = alpha.resize(size, Image.Resampling.LANCZOS)
    xy = (round(pos[0] - size[0]/2), round(pos[1] - size[1]/2))
    panel.paste(rgb, xy, alpha)


def classic_context_example(split, index, rng, fonts=None, *, mark_image=None, damage=None):
    """Procedurally print one scene, then normalize using the context detector's four spans.

    The left characters, compressed gap, complete candidate slot, and outside
    edge come from the same generated surface. All texture comes from the RNG.
    """
    text_end, boundary = rng.randint(155, 595), rng.randint(849, 927)
    origin = text_end - 31
    end, outer = boundary - origin, 960 - origin
    size = (outer, 96)
    tone = _colored(rng.choice(_PAPER[split]), rng.randint(-13, 14))
    image = _stock(size, tone, split, rng)
    top, bottom = rng.randint(10, 17), rng.randint(78, 85)
    _band(image, end - rng.randint(0, 14), top, top + rng.randint(-6, 6), True, rng)
    _band(image, end - rng.randint(0, 14), bottom, bottom + rng.randint(-5, 5), False, rng)
    if rng.random() < .27:
        x = outer - rng.randint(1, 13)
        ImageDraw.Draw(image).line((x, 0, x - rng.randint(-1, 2), 96), fill=_colored(tone, -40), width=2)
    use = context_fonts(split, fonts)
    font = _camera_font(rng.choice(use), rng.randint(37, 56))
    word = rng.choice(_WORDS[split])
    x, y = 31 + rng.randint(-3, 2), rng.randint(63, 72)
    draw = ImageDraw.Draw(image)
    shade = rng.randint(7, 37)
    draw.text((x+1, y+1), word, anchor="rs", font=font, fill=_colored(tone, rng.randint(44, 103)), stroke_width=1,
              stroke_fill=_colored(tone, rng.randint(19, 51)))
    draw.text((x, y), word, anchor="rs", font=font, fill=(shade,) * 3)
    # Preserve an identical scene and camera blur when testing the same seed
    # with and without a mark. Only the stamp may change.
    stamp_rng = random.Random(rng.getrandbits(64))
    if mark_image is not None:
        span = end - (710 - origin)
        location = 710 - origin + span * stamp_rng.uniform(.40, .63)
        _print_mark(image, mark_image, (location, stamp_rng.randint(44, 51)), stamp_rng)
    if damage == "covered-slot":
        # An opaque reflection/obstruction erases the whole location; framing survives.
        x0, x1 = 710 - origin, end+3
        color = rng.choice(((242, 242, 232), (43, 44, 45), _colored(tone, 24)))
        draw.polygon([(x0-9, 16), (x1+6, 14), (x1+16, 83), (x0-16, 82)], fill=color)
    elif damage == "missing-context":
        # Partial capture from blank stock retains only the lower edge and
        # no type letters or illustration boundary to locate the prospective slot.
        image = image.crop((40, 22, outer, 94)).resize(size, Image.Resampling.BILINEAR)
    elif damage == "defocused-slot":
        # Resample to a few pixels before enlarging. No legible ink survives in the slot.
        box = (710-origin-5, 15, end+3, 82)
        lost = image.crop(box).resize((3, 2), Image.Resampling.BOX)
        image.paste(lost.resize((box[2]-box[0], box[3]-box[1]), Image.Resampling.BICUBIC), box[:2])
    elif damage is not None:
        raise ValueError(f"Unknown classic context damage {damage!r}")
    context = image.filter(ImageFilter.GaussianBlur(rng.uniform(.3, .8)))
    bounds = (0, 35, 710 - origin, end, outer)
    output = Image.new("RGB", (160, 96))
    x = 0
    for left, right, width in zip(bounds, bounds[1:], (32, 18, 94, 16)):
        output.paste(context.crop((left, 0, right, 96)).resize((width, 96), Image.Resampling.BOX), (x, 0))
        x += width
    return output
