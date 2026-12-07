"""Render synthetic type-line paper and crop it in the detector's 160 x 96 format."""
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat


SIZE = (160, 96)
# Paper and outer-frame inks. Validation has its own tints and texture scales.
_PALETTES = {
    "train": [((227, 220, 199), (167, 159, 141)), ((195, 210, 221), (57, 111, 158)),
              ((191, 207, 184), (65, 114, 78)), ((228, 199, 181), (168, 76, 51)),
              ((191, 187, 183), (68, 65, 70)), ((225, 206, 160), (140, 108, 60)),
              ((42, 43, 46), (94, 84, 77))],
    "validation": [((240, 227, 202), (177, 165, 138)), ((188, 214, 215), (61, 112, 138)),
                   ((210, 216, 189), (86, 117, 72)), ((218, 190, 187), (143, 74, 65)),
                   ((207, 204, 201), (76, 75, 73)), ((216, 200, 170), (131, 99, 53)),
                   ((51, 49, 57), (95, 88, 95))],
}


def _colored(rgb, delta):
    return tuple(min(255, max(0, value + delta)) for value in rgb)


def _texture(rng, split, paper):
    # Bilinear/Bicubic fields simulate unevenly distributed ink; fine noise gives paper tooth.
    grid = rng.choice(((8, 3), (5, 7), (12, 4)) if split == "train" else ((3, 8), (7, 5), (6, 11)))
    coarse = Image.frombytes("L", grid, rng.randbytes(grid[0] * grid[1]))
    coarse = coarse.resize(SIZE, Image.Resampling.BICUBIC)
    low = rng.randint(5, 20)
    colored = ImageOps.colorize(coarse, _colored(paper, -low), _colored(paper, low))
    amplitude = rng.randint(2, 8)
    speckle = Image.frombytes("L", SIZE, rng.randbytes(SIZE[0] * SIZE[1]))
    fine = speckle.point([round(2 * amplitude * i / 255) for i in range(256)])
    return ImageChops.add(colored, fine.convert("RGB"), offset=-amplitude)


def _ribbon(rng, paper, rim, texture):
    # Layer several shaded narrow bands: the right end is an elliptical cap
    # joined to the straight rails. Many centered camera crops only catch a sliver.
    tip = rng.randint(137, 178)
    top, bottom = rng.randint(-13, 11), rng.randint(83, 109)
    curve, depth = rng.randint(10, 30), rng.randint(4, 9)
    frame = Image.new("RGB", SIZE, rim)
    grad = ImageDraw.Draw(frame)
    for y in range(SIZE[1]):
        grad.line((0, y, SIZE[0], y), fill=_colored(rim, round(14 * y / SIZE[1] - 7)))
    for inset, shade in ((0, _colored(rim, -45)), (depth // 3, _colored(rim, 36)),
                         (depth // 2, _colored(rim, -70)), (depth, None)):
        right = tip - inset
        y0, y1 = top + inset, bottom - inset
        cap = max(3, curve - inset)
        mask = Image.new("L", SIZE)
        draw = ImageDraw.Draw(mask)
        draw.rectangle((0, y0, right - cap, y1), fill=255)
        draw.ellipse((right - 2 * cap, y0, right, y1), fill=255)
        frame.paste(texture if shade is None else shade, mask=mask.filter(ImageFilter.GaussianBlur(.48)))
    if rng.random() < .32:
        font = ImageFont.load_default(size=rng.randint(25, 37))
        ImageDraw.Draw(frame).text((rng.randint(0, 15), rng.randint(40, 53)), rng.choice(("re", "der", "er")),
                                   font=font, anchor="rm", fill=_colored(paper, -125))
    return frame


def _ink(rendered):
    # The existing renderer uses a constant colour behind its central glyph. Drop its synthetic rails.
    flat = Image.new("RGB", SIZE, rendered.getpixel((158, 40)))
    ink = flat.copy()
    ink.paste(rendered.crop((0, 8, 160, 88)), (0, 8))
    bands = ImageChops.difference(ink, flat).split()
    distance = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
    box = distance.point(lambda v: 255 if v > 2 else 0).getbbox()
    if not box:
        return None
    alpha = distance.point(lambda v: min(255, v * 18))
    core = distance.point(lambda v: 255 if v else 0).filter(ImageFilter.MinFilter(3))
    return ink.crop(box), ImageChops.lighter(alpha, core).crop(box)


def procedural_type_line(rendered, rng, split, *, unknown=False):
    """Reprint a clean symbol on invented paper; most samples use the runtime's local-median matte."""
    if rendered.mode != "RGB" or rendered.size != SIZE:
        raise ValueError("Synthetic type-line input must be a 160 x 96 RGB patch.")
    ink = _ink(rendered)
    if unknown and ink is None and all(low == high for low, high in rendered.getextrema()):
        return rendered.copy()  # Preserve the intended fully obscured sample.
    paper, rim = rng.choice(_PALETTES[split])
    paper = _colored(paper, rng.randint(-10, 10))
    texture = _texture(rng, split, paper)
    matted = rng.random() < .77
    if ink is None:
        return Image.new("RGB", SIZE, paper) if matted else _ribbon(rng, paper, rim, texture)
    rgb, alpha = ink
    # Match the usual 88 x 57 fit while sampling slight crop-registration and size differences.
    scale = min(rng.uniform(83, 95) / rgb.width, rng.uniform(53, 63) / rgb.height)
    size = tuple(max(1, round(n * scale)) for n in rgb.size)
    rgb = rgb.resize(size, Image.Resampling.LANCZOS)
    alpha = alpha.resize(size, Image.Resampling.LANCZOS)
    if rng.random() < .48:
        factor = rng.uniform(.32, .65)
        native = tuple(max(1, round(n * factor)) for n in size)
        rgb = rgb.resize(native, Image.Resampling.BOX).resize(size, Image.Resampling.BICUBIC)
        alpha = alpha.resize(native, Image.Resampling.BOX).resize(size, Image.Resampling.BICUBIC)
    x = (SIZE[0] - size[0]) // 2 + rng.randint(-3, 3)
    y = (SIZE[1] - size[1]) // 2 + rng.randint(-2, 2)
    box = (max(0, x - 3), max(0, y - 3), min(SIZE[0], x + size[0] + 3), min(SIZE[1], y + size[1] + 3))
    if matted:
        patch = texture.crop(box)
        tone = tuple(round(channel) for channel in ImageStat.Stat(patch).median)
        result = Image.new("RGB", SIZE, tone)
        result.paste(patch, box[:2])
    else:
        result = _ribbon(rng, paper, rim, texture)
    if max(paper) < 85:
        # On dark frames the printed outline supplies contrast even for common black ink.
        mark = Image.new("L", SIZE)
        mark.paste(alpha, (x, y))
        result.paste((213, 210, 196), mask=mark.filter(ImageFilter.MaxFilter(3)))
    if rng.random() < .16:
        # Shallow metallic highlights; the eroded mask leaves the dark contours intact.
        interior = alpha.filter(ImageFilter.MinFilter(5)).point(lambda v: v // 5)
        rgb.paste(_colored(paper, 12), mask=interior)
    result.paste(rgb, (x, y), alpha)
    return result
