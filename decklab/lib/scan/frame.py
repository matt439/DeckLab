"""Locate the dark printed rim of an upright card in a handheld photo."""
from collections import OrderedDict
from hashlib import blake2b
from io import BytesIO
from itertools import product
from math import hypot
import threading

_CACHE_SIZE = 16
_CACHE_MAX_BYTES = 8 * 1024 * 1024
_CACHE_LOCK = threading.Lock()
_CORNER_CACHE = OrderedDict()


def clear_cache():
    with _CACHE_LOCK:
        _CORNER_CACHE.clear()


def _bytes_key(data):
    return len(data), blake2b(data, digest_size=16).digest()


def _image_key(image):
    if image.__dict__.get("_im", image.__dict__.get("im")) is not None:
        return None
    fp = getattr(image, "fp", None)
    if fp is None or getattr(fp, "closed", False):
        return None
    if isinstance(fp, BytesIO):
        with fp.getbuffer() as view:
            return _bytes_key(view) if len(view) <= _CACHE_MAX_BYTES else None
    if not fp.seekable():
        return None
    try:
        pos = fp.tell()
        try:
            fp.seek(0, 2)
            if fp.tell() > _CACHE_MAX_BYTES:
                return None
            fp.seek(0)
            data = fp.read()
        finally:
            fp.seek(pos)
        return _bytes_key(data)
    except OSError:
        return None


def _filter_corners(raw, *, allow_clipped=False):
    if raw is None:
        return None
    margin = .075 if allow_clipped else 0.
    if all(-margin <= n <= 1 + margin for p in raw for n in p):
        return [list(p) for p in raw]
    return None


def _lines(grey, inset, slopes):
    """Vote for a near-vertical dark rail, by slope and intercept at mid-height."""
    across, along = grey.size
    pixels = grey.load()
    points = []
    for v in range(1, along - 1, 2):
        for u in range(2, across - 2):
            outer, inner = pixels[u - inset, v], pixels[u + inset, v]
            if outer < 110 and inner - outer >= 35:
                points.append((u, v - along / 2))
    peaks = []
    for slope in slopes:
        bins = [0] * across
        for u, v in points:
            intercept = round(u - v * slope)
            if 1 <= intercept < across - 1:
                bins[intercept] += 1
        for u in range(1, across - 1):
            votes = bins[u-1] + bins[u] + bins[u+1]
            if votes > along * .10:
                peaks.append((votes, u, slope))
    kept = []
    for _, u, slope in sorted(peaks, reverse=True):
        if any(abs(u - pos) < 4 and abs(slope - angle) < .10 for pos, angle in kept):
            continue
        kept.append((u, slope))
        if len(kept) == 10:
            break
    return [(pos - slope * along / 2, slope) for pos, slope in kept]


def _cross(vertical, horizontal):
    x0, dx = vertical
    y0, dy = horizontal
    x = (x0 + dx * y0) / (1 - dx * dy)
    return x, y0 + dy * x


def _lengths(quad):
    return [hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(quad, quad[1:] + quad[:1])]


def _rim(grey, quad, lengths):
    pixels = grey.load()
    w, h = grey.size
    score = 0
    def sample(x, y):
        return pixels[min(w - 1, max(0, round(x))), min(h - 1, max(0, round(y)))]

    for (x, y), (xx, yy), length in zip(quad, quad[1:] + quad[:1], lengths):
        dx, dy = xx - x, yy - y
        nx, ny = -dy / length, dx / length
        # A printed frame is light inside each edge, with a continuous dark
        # rail immediately outside. Text and a table edge rarely show all four.
        support = 0
        for i in range(12):
            t = .08 + .84 * (i + .5) / 12
            cx, cy = x + t * dx, y + t * dy
            inner, rail = sample(cx + 2 * nx, cy + 2 * ny), sample(cx - 2 * nx, cy - 2 * ny)
            if rail < 110 and inner - rail >= 24:
                support += 1
        if support < 6:
            return 0
        score += support
    return score


def _inner_frame(grey, slopes):
    from PIL import Image

    w, h = grey.size
    with grey.transpose(Image.Transpose.TRANSPOSE) as transposed:
        sides = [_lines(view, direction, slopes)
                 for view in (grey, transposed) for direction in (1, -1)]
    best = None
    for left, right, top, bottom in product(*sides):
        quad = [_cross(left, top), _cross(right, top), _cross(right, bottom), _cross(left, bottom)]
        if any(not (0 < x < w and 0 < y < h) for x, y in quad):
            continue
        if quad[1][0] - quad[0][0] < w * .35 or quad[3][1] - quad[0][1] < h * .32:
            continue
        lengths = _lengths(quad)
        ratio = (lengths[0]+lengths[2]) / (lengths[1]+lengths[3])
        if not .61 < ratio < .85:
            continue
        support = _rim(grey, quad, lengths)
        if support:
            merit = support - 50 * abs(ratio - .75)
            if best is None or merit > best[0]:
                best = merit, quad
    return best


def _check_dim_rim(grey, fit, slopes):
    """A dark rules-box edge can pass for the bottom rail and cut off the collector text."""
    from PIL import ImageOps

    if sum(grey.histogram()[155:]) >= grey.width * grey.height * .1:
        return fit
    quad = fit[1]
    lengths = _lengths(quad)
    with ImageOps.autocontrast(grey, cutoff=1) as contrast:
        if _rim(contrast, quad, lengths):
            return fit
        candidate = _inner_frame(contrast, slopes)
    if candidate:
        other = candidate[1]
        # Follow only a nearby edge of the same card. A different rectangle on
        # the table can also look like a frame after stretching the contrast.
        if (all(hypot(x-u, y-v) <= min(lengths) * .10 for (x, y), (u, v) in zip(quad, other))
                and _rim(grey, other, _lengths(other))):
            return candidate
    return fit


def _locate_printed_corners(image):
    from PIL import Image, ImageOps

    scale = min(1., 320 / max(image.size))
    size = tuple(max(1, round(n * scale)) for n in image.size)
    if min(size) < 70:
        return None
    with image.convert("L") as original, original.resize(size, Image.Resampling.LANCZOS) as grey:
        slopes = tuple(i / 32 for i in range(-5, 6))
        best = _inner_frame(grey, slopes)
        wide = tuple(i / 24 for i in range(-12, 13))
        if best is None:
            # Recover the rails on a dim or tilted card. The enhanced thumbnail
            # supplies only geometry. OCR still reads the original photo.
            low, high = grey.getextrema()
            if high - low >= 24:
                with ImageOps.autocontrast(original, cutoff=1) as adjusted, \
                        adjusted.resize(size, Image.Resampling.LANCZOS) as contrast:
                    best = _inner_frame(contrast, wide)
        else:
            # At the angle limit a line can cross the true rail and collect
            # partial support. Prefer a better four-sided fit at the actual tilt.
            quad = best[1]
            edges = [(x-u, y-v) for (x, y), (u, v) in zip(quad, quad[1:] + quad[:1])]
            if any(abs(dy) >= .155 * abs(dx) for dx, dy in edges[::2]) or any(
                    abs(dx) >= .155 * abs(dy) for dx, dy in edges[1::2]):
                alternative = _inner_frame(grey, wide)
                if alternative and alternative[0] > best[0]:
                    best = alternative
                    slopes = wide
            best = _check_dim_rim(grey, best, slopes)
    if best is None:
        return None
    # Extend the inner frame across its black top/side rails and the modern
    # collector panel. Each edge follows the photographed card's perspective.
    tl, tr, br, bl = best[1]
    result = []
    for u, v in ((-.041, -.032), (1.041, -.032), (1.041, 1.071), (-.041, 1.071)):
        upper = [(1 - u) * a + u * b for a, b in zip(tl, tr)]
        lower = [(1 - u) * a + u * b for a, b in zip(bl, br)]
        result.append(tuple(((1 - v) * a + v * b) / dimension for a, b, dimension in zip(upper, lower, size)))
    return tuple(result)


def printed_corners(image, *, allow_clipped=False):
    """Normalized outer corners from the printed inner frame, or None for an uncertain fit."""
    key = _image_key(image)
    if key is not None:
        with _CACHE_LOCK:
            if key in _CORNER_CACHE:
                _CORNER_CACHE.move_to_end(key)
                return _filter_corners(_CORNER_CACHE[key], allow_clipped=allow_clipped)
    raw = _locate_printed_corners(image)
    if key is not None:
        with _CACHE_LOCK:
            _CORNER_CACHE[key] = raw
            _CORNER_CACHE.move_to_end(key)
            while len(_CORNER_CACHE) > _CACHE_SIZE:
                _CORNER_CACHE.popitem(last=False)
    # All four observed inner rails are in the photo. The outer black border
    # can cross the edge of the guide even when the title and footer are legible.
    # Keep the projected geometry so the readers can sample the visible panel.
    return _filter_corners(raw, allow_clipped=allow_clipped)


def panel_transform(corners, image_size, width, height, left, top):
    """Map an enlarged upright panel into the camera quad for Pillow's inverse warp."""
    if len(corners) != 4 or any(len(p) != 2 or not all(-.15 <= c <= 1.15 for c in p) for p in corners):
        return None
    pts = [(x * image_size[0], y * image_size[1]) for x, y in corners]
    area = sum(ax * by - ay * bx for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1])) / 2
    if area < .01:
        return None
    edges = [(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1])]
    if any(dx * ey - dy * ex <= 0 for (dx, dy), (ex, ey) in zip(edges, edges[1:] + edges[:1])):
        return None
    # Perspective transform of the unit square. Offsets then map destination
    # pixel (0, 0) to the upper left of the footer, not the top of the card.
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = pts
    dx, dy = x0-x1+x2-x3, y0-y1+y2-y3
    det = (x1-x2)*(y3-y2) - (x3-x2)*(y1-y2)
    g = (dx*(y3-y2) - (x3-x2)*dy) / det
    h = ((x1-x2)*dy - dx*(y1-y2)) / det
    a, b = (x1*(1+g)-x0) / width, (x3*(1+h)-x0) / height
    d, e = (y1*(1+g)-y0) / width, (y3*(1+h)-y0) / height
    g, h = g / width, h / height
    denom = 1 + g*left + h*top
    return tuple(v / denom for v in (a, b, x0+a*left+b*top, d, e, y0+d*left+e*top, g, h))


def card_bounds(image):
    """Find an upright card when a uniform table surrounds it, otherwise use the whole image."""
    whole = (0, 0, image.width, image.height)
    w, h = 64, 88
    with image.resize((w, h)) as small, small.convert("RGB") as rgb:
        pixels = rgb.tobytes()
        corners = [rgb.getpixel((x, y)) for x in (1, w - 2) for y in (1, h - 2)]
    if any(max(channel) - min(channel) > 24 for channel in zip(*corners)):
        return whole
    back = [sum(channel) // 4 for channel in zip(*corners)]
    rows, columns = [0] * h, [0] * w
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 3
            if max(abs(pixels[i + c] - back[c]) for c in range(3)) > 25:
                rows[y] += 1
                columns[x] += 1
    xs = [x for x, count in enumerate(columns) if count > h * .35]
    ys = [y for y, count in enumerate(rows) if count > w * .35]
    if not xs or not ys:
        return whole
    # Leave two sample pixels on all sides for a slight rotation or a card border
    # close in colour to the table. Never crop a sleeve or frame filling the image.
    left, right = xs[0] - 2, xs[-1] + 3
    top, bottom = ys[0] - 2, ys[-1] + 3
    if not (0 < left < right < w and 0 < top < bottom < h):
        return whole
    width = (right - left) * image.width / w
    height = (bottom - top) * image.height / h
    if (right - left) * (bottom - top) < w * h * .42 or not .62 <= width / height <= .82:
        return whole
    return (round(left * image.width / w), round(top * image.height / h),
            round(right * image.width / w), round(bottom * image.height / h))


def source_quad(cv, np, corners, image_size):
    """Convert a convex clockwise card boundary from normalized coordinates to image pixels."""
    quad = np.asarray(corners, dtype=np.float32)
    if (quad.shape != (4, 2) or not np.isfinite(quad).all()
            or (quad < -.15).any() or (quad > 1.15).any()
            or not cv.isContourConvex(quad) or cv.contourArea(quad, oriented=True) < .01):
        return None
    return quad * np.float32(image_size)
