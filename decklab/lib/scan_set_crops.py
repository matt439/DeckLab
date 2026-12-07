"""Find the visible footer code and expansion symbol on a rectified card.

Locate ink in small canonical search windows, then sample the original RGB
pixels at the classifier's resolution. Card corners are normalized in upright
TL, TR, BR, BL order. A missing region supplies no evidence.
"""
from io import BytesIO

from . import scan_focus, scan_printing_match
from .accessory_fetch import MAX_IMAGE


# Geometry at an upright card width of 1000 pixels, independent of camera size.
CARD_SIZE = (1000, 1395)
CODE_REGION = (15, 1265, 240, 1370)
SYMBOL_REGION = (680, 705, 974, 930)
LOWER_SYMBOL_REGION = (680, 1100, 974, 1325)


def _anchored_code(np, grey, letters):
    """Use the aligned number row and language pair when the code or separator has a gap."""
    anchors = []
    for x, y, _, bottom in letters:
        h = bottom - y
        if not (18 <= x <= 80 and 24 < y+h/2 < 64 and 9 <= h <= 23):
            continue
        upper = [b for b in letters if abs(b[1]-y) <= .3*h and abs(b[3]-bottom) <= .3*h]
        if min(b[0] for b in upper) != x or sum(x < b[0] < x+6*h for b in upper) < 2:
            continue
        lower = sorted(b for b in letters if 1.12*h <= b[1]-y <= 2.1*h and .65*h <= b[3]-b[1] <= 1.3*h)
        for lang, last in zip(lower, lower[1:]):
            if not (3.5*h <= lang[0]-x <= 6.8*h and 0 <= last[0]-lang[2] <= .6*h
                    and abs(last[1]-lang[1]) <= .24*h):
                continue
            # Recover the full span even when the first or last letter is gone.
            end = round(lang[0] - 1.62*h)
            top, low = min(lang[1], last[1]), max(lang[3], last[3])
            visible = [b for b in lower if x-.3*h <= b[0] and b[2] <= end+.3*h]
            if not visible or np.median(grey[top:low, x:end]) > 130:
                continue
            score = abs(x+CODE_REGION[0]-64) + abs((top+low)/2+CODE_REGION[1]-1340)
            top = min(top, min(b[1] for b in visible))
            end = max(end, max(b[2] for b in visible))
            low = max(low, max(b[3] for b in visible))
            anchors.append((score, (x, top, end, low)))
    return min(anchors)[1] if anchors else None


def _code_box(cv, np, region):
    """Find a light code followed by the short separator and language on the lower line."""
    grey = cv.cvtColor(region, cv.COLOR_RGB2GRAY)
    # The ordinary collector footer has white ink on dark stock. Reserving
    # some contrast rejects rules boxes and earlier artist/copyright lines.
    floor, ceiling = np.percentile(grey, (20, 98.5))
    if floor > 125 or ceiling - floor < 30:
        return None
    ink = (grey > floor + .49 * (ceiling - floor)).astype(np.uint8)
    _, _, stats, _ = cv.connectedComponentsWithStats(ink)
    boxes = [(int(x), int(y), int(x+w), int(y+h))
             for x, y, w, h, area in stats[1:] if area >= 3 and w < 100 and h < 35]
    letters = [b for b in boxes if 7 <= b[3] - b[1] <= 25]
    matches = []
    for start in letters:
        x, y, _, bottom = start
        h = bottom - y
        if not 17 <= x <= 85 or not 44 < y + h / 2 < 100:
            continue
        row = sorted((b for b in boxes if b[0] >= x and
                      abs((b[1] + b[3] - y - bottom) / 2) <= h * .32))
        for index in range(1, min(6, len(row) - 1)):
            previous, dot, following = row[index-1:index+2]
            dot_h = dot[3] - dot[1]
            if not (.12 * h <= dot_h <= .85 * h and dot[2] - dot[0] <= 1.02 * h
                    and .12 * h <= dot[0] - previous[2] <= 1.25 * h
                    and 0 <= following[0] - dot[2] <= 1.15 * h
                    and following[3] - following[1] >= .65 * h):
                continue
            word = row[:index]
            if (any(b[3] - b[1] < .62 * h for b in word)
                    or any(after[0] - before[2] > .72 * h for before, after in zip(word, word[1:]))
                    or not 1.2 * h <= previous[2] - x <= 5 * h):
                continue
            top = min(b[1] for b in word)
            low = max(b[3] for b in word)
            if np.median(grey[max(0, top-3):low+3, max(0, x-3):previous[2]+3]) > 160:
                continue
            # Several suffixes can look like valid words. Prefer the locally
            # isolated left edge and the expected position of this line.
            preceded = any(0 <= x - b[2] <= .7*h and abs(b[1]-y) <= .3*h for b in letters)
            score = abs(x + CODE_REGION[0] - 64) + .48 * abs(y+h/2 + CODE_REGION[1] - 1338) + 50*preceded
            matches.append((score, (x, top, previous[2], low)))
    strict = min(matches)[1] if matches else None
    anchored = _anchored_code(np, grey, letters)
    if anchored and (strict is None or strict[0] - anchored[0] > .5 * (strict[3]-strict[1])):
        return anchored
    return strict


def _symbol_box(cv, np, region):
    """Find the type-line borders, then isolate its rightmost contrasting glyph."""
    # A pair of horizontal edges spanning half the search window distinguishes
    # the narrow type line from art and rules, even on a bottom-line full art.
    grey = cv.cvtColor(region[:, :150], cv.COLOR_RGB2GRAY).astype(np.int16)
    edges = np.median(np.abs(grey[2:] - grey[:-2]), axis=1)
    top = 50 + int(np.argmax(edges[50:106]))
    bottom = top + 58 + int(np.argmax(edges[top+58:top+95]))
    if min(edges[top], edges[bottom]) < 16:
        return None
    cy = (top+bottom)//2
    paper = np.median(region[:, 60:119], axis=1)
    background = np.median(paper[cy-18:cy+18], axis=0)
    distance = np.max(np.abs(region.astype(np.int16)-background), axis=2)
    # Each symbol has its own silhouette; closing gaps in the column
    # projection retains disconnected letters and the holes of wide emblems.
    columns = np.mean(distance[cy-18:cy+18] > 42, axis=0) > .15
    columns = cv.morphologyEx(columns.astype(np.uint8)[None], cv.MORPH_CLOSE,
                              np.ones((1, 5), np.uint8))[0]
    changes = np.diff(np.pad(columns[:250], 1).astype(np.int16))
    starts, stops = np.flatnonzero(changes > 0), np.flatnonzero(changes < 0)
    for x, right in reversed(list(zip(starts, stops))):
        if not 171 <= right <= 250 or not 15 <= right - x <= 155:
            continue
        interior = slice(top+4, bottom-3)
        rows = np.mean(distance[interior, x:right] > 42, axis=1) > .075
        # Ignore the type bar's horizontal rim when measuring glyph height.
        rows &= np.max(np.abs(paper[interior] - background), axis=1) < 45
        ys = np.flatnonzero(rows)
        if ys.size and 12 <= ys[-1]-ys[0]+1 <= 78:
            return int(x), int(top+4+ys[0]), int(right), int(top+5+ys[-1])
    return None


def _sample(cv, np, source, matrix, box, output):
    """Warp only this rectangle directly from the capture, at the requested size."""
    x, y, right, bottom = box
    width, height = output
    sx, sy = width / (right-x), height / (bottom-y)
    local = np.float64(((sx, 0, -x*sx), (0, sy, -y*sy), (0, 0, 1))) @ matrix
    return cv.warpPerspective(source, local, output, flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE)


def _washout(np, pixels):
    """A near-white rectangle with no remaining printed outline or interior detail."""
    low = pixels.min(axis=2)
    highlight = (low >= 230) & (np.ptp(pixels, axis=2) <= 24)
    if highlight.mean() < .86 or (low < 160).mean() >= .02:
        return False
    dy, dx = max(1, pixels.shape[0] // 12), max(1, pixels.shape[1] // 12)
    return highlight[dy:-dy, dx:-dx].mean() >= .98


def _patch(cv, np, source, matrix, region_box, task):
    left, top, right, bottom = region_box
    window = _sample(cv, np, source, matrix, region_box, (right - left, bottom - top))
    box = _code_box(cv, np, window) if task == "code" else _symbol_box(cv, np, window)
    if box is None:
        return None
    x, y, right, bottom = box
    w, h = right - x, bottom - y
    if task == "symbol":
        footprint = np.float32([[(left+x, top+y), (left+right, top+y),
                                 (left+right, top+bottom), (left+x, top+bottom)]])
        native = cv.perspectiveTransform(footprint, cv.invert(matrix)[1])[0]
        # Enlarging a handful of camera pixels can make unrelated emblems look
        # alike. Measure the projected area before resampling to model size.
        if cv.contourArea(native) < 169 or _washout(np, window[y:bottom, x:right]):
            return None
        width, height = 160, 96
        scale = min(88 / w, 57 / h)
    else:
        width, height = 128, 48
        cx = left + (x+right)/2
        glyph = np.float32([[(cx, top+y), (cx, top+bottom)]])
        native = cv.perspectiveTransform(glyph, cv.invert(matrix)[1])[0]
        if np.linalg.norm(native[1]-native[0]) < 6.5:
            return None  # enlarging a few ink pixels can turn distinct codes into the same shape
        scale = min(110 / w, 30 / h)
    # Isolate the mark from adjacent letters, frame borders and neighboring
    # text. Sample its native pixels and extend the local paper color.
    bounds = (left+x-1, top+y-1, left+right+1, top+bottom+1)
    sw, sh = round((w+2)*scale), round((h+2)*scale)
    mark = _sample(cv, np, source, matrix, bounds, (sw, sh))
    bg = np.median(np.concatenate((mark[0], mark[-1], mark[:, 0], mark[:, -1])), axis=0)
    result = np.full((height, width, 3), bg, dtype=np.uint8)
    x, y = (width-sw)//2, (height-sh)//2
    result[y:y+sh, x:x+sw] = mark
    return result


def _even_card_border(np, thumbnail):
    """Measure the straight printed border at the sides and top of a 200 x 280 view."""
    thumb = thumbnail.astype(np.int16)
    strips = (thumb[28:-28, :2], thumb[28:-28, -2:], thumb[:2, 20:-20], thumb[-2:, 20:-20])
    edges = np.concatenate([s.reshape(-1, 3) for s in strips])
    border = np.median(edges, axis=0)
    if (border.max() - border.min() > 24 or 70 < border.mean() < 190
            or np.percentile(np.max(np.abs(edges-border), axis=1), 95) > 18):
        return False
    distance = np.max(np.abs(thumb - border), axis=2)
    # The first persistent colour change across each scanline is the inner
    # frame edge. A table margin, tilted frame or sleeve lip changes its
    # thickness, symmetry or straightness. The footer shares the bottom border.
    bands = (distance[50:219, :18], distance[50:219, ::-1][:, :18], distance[:18, 40:160].T)
    widths = []
    for band in bands:
        changed = (band[:, :-1] > 26) & (band[:, 1:] > 26)
        first = np.where(changed.any(axis=1), changed.argmax(axis=1), 18)
        thin, typical, thick = np.percentile(first, (10, 50, 90))
        if not (5.5 <= typical <= 10 and thick-thin <= 2):
            return False
        widths.append(typical)
    return max(widths) - min(widths) <= 2


def _guide_outline(cv, np, source, quad):
    """Correct a slightly inset detector only when the photo resolves the entire printed border."""
    h, w = source.shape[:2]
    full = np.float32(((0, 0), (w, 0), (w, h), (0, h)))
    offset = np.abs(quad - full) / np.float32((w, h))
    if abs(w/h - .716) > .015 or offset.max() < .003 or offset.max() > .14 or np.median(offset) > .075:
        return quad
    if not _even_card_border(np, cv.resize(source, (200, 280), interpolation=cv.INTER_AREA)):
        return quad
    target = np.float32(((0, 0), (200, 0), (200, 280), (0, 280)))
    detected = cv.warpPerspective(source, cv.getPerspectiveTransform(quad, target), (200, 280),
                                  borderMode=cv.BORDER_REPLICATE)
    return quad if _even_card_border(np, detected) else full


def patches(photo, corners):
    """Return available HWC RGB uint8 patches, or an empty dict for an unusable image."""
    if not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}
    try:
        import cv2 as cv
        import numpy as np
        from PIL import Image
    except (ImportError, OSError):
        return {}
    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as im:
            if min(im.size) < 64 or max(im.size) > 4000:
                return {}
            if corners is None:
                # A scanner guide can supply an already upright, closely cropped
                # card even when the independent illustration model is absent.
                left, upper, right, lower = scan_focus.card_bounds(im)
                if abs((right-left)/(lower-upper) - .716) > .035:
                    return {}
                quad = np.float32(((left, upper), (right, upper), (right, lower), (left, lower)))
            else:
                quad = scan_printing_match.source_quad(cv, np, corners, im.size)
            if quad is None:
                return {}
            w, h = CARD_SIZE
            target = np.float32(((0, 0), (w, 0), (w, h), (0, h)))
            with im.convert("RGB") as rgb:
                source = np.asarray(rgb)
                matrix = cv.getPerspectiveTransform(_guide_outline(cv, np, source, quad), target)
                result = {}
                for task, region in (("code", CODE_REGION), ("symbol", SYMBOL_REGION)):
                    patch = _patch(cv, np, source, matrix, region, task)
                    if task == "symbol" and patch is None:
                        patch = _patch(cv, np, source, matrix, LOWER_SYMBOL_REGION, task)
                    if patch is not None:
                        result[task] = patch
                return result
    except (Image.DecompressionBombError, OSError, OverflowError, SyntaxError, TypeError, ValueError, cv.error):
        return {}
