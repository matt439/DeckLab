"""Localize a name on a card whose bottom is outside the camera frame."""

from . import cards, scan, scan_trace


def _visible_art(gray, x1, x2, slope, offset, span):
    # Below a Magic title is a broad illustration. A rectangle around a label
    # also has a top and side, but its empty paper cannot corroborate a name.
    detailed = 0
    for fraction in (.23, .42, .61, .8):
        x = round(x1 + (x2 - x1) * fraction)
        y = round(slope * x + offset + span * .20)
        radius = round(span * .055)
        block = gray[max(0, y):y + 2 * radius, max(0, x - radius):x + radius]
        if y >= 0 and block.shape[0] >= radius and block.shape[1] >= radius and block.std() >= 9:
            detailed += 1
    return detailed >= 2


def _title_bands(cv, np, gray):
    height, width = gray.shape
    edges = cv.Canny(gray, 35, 90)
    segments = cv.HoughLinesP(edges, 1, np.pi / 360, 38, minLineLength=round(width * .14),
                              maxLineGap=round(width * .02))
    if segments is None:
        return []
    tops, sides = [], []
    for x, y, xx, yy in segments.reshape(-1, 4):
        dx, dy = xx - x, yy - y
        if abs(dx) > width * .23 and abs(dy) < abs(dx) * .6:
            tops.append((x, y, xx, yy) if dx > 0 else (xx, yy, x, y))
        if abs(dy) > width * .13 and abs(dx) < abs(dy) * .65:
            sides.append((x, y, xx, yy) if dy > 0 else (xx, yy, x, y))

    # A top rail meets the beginning of a downward side near one of its ends.
    # The bottom and the other side may be outside the photo.
    tops.sort(key=lambda line: line[2] - line[0], reverse=True)
    sides.sort(key=lambda line: line[3] - line[1], reverse=True)
    candidates = []
    for left, top, right, bottom in tops[:32]:
        span = right - left
        slope = (bottom - top) / span
        for x, y, xx, yy in sides[:32]:
            lean = (xx - x) / (yy - y)
            if abs(lean + slope) > .5:
                continue
            cross_y = (top + slope * (x - left - lean * y)) / (1 - slope * lean)
            cross_x = x + lean * (cross_y - y)
            near = min(abs(cross_x - left), abs(cross_x - right))
            gap = abs(cross_y - y)
            if not (0 <= cross_x < width and 0 <= cross_y < height and gap <= span * .16 and near <= span * .25):
                continue
            if abs(cross_x - left) < abs(cross_x - right):
                x1, x2 = cross_x, right + span * .3
            else:
                x1, x2 = left - span * .3, cross_x
            score = span + min(yy - y, span * .5) - gap - near
            candidates.append((score, max(0, x1), min(width - 1, x2), slope, top - slope * left, span))

    bands = []
    for _, x1, x2, slope, offset, span in sorted(candidates, reverse=True):
        center = (x1 + x2) / 2
        if any(abs((slope - m) * center + offset - b) < span * .05 and abs(x1 - left) < span * .35
               for left, _, m, b, _ in bands):
            continue
        if not _visible_art(gray, x1, x2, slope, offset, span):
            continue
        bands.append((x1, x2, slope, offset, span))
        if len(bands) == 4:
            break
    return bands


def matches(path, ocr, name):
    """Require an independent literal read inside a possible upper card frame."""
    try:
        import cv2 as cv
        import numpy as np
        from PIL import Image, ImageOps
    except (ImportError, OSError):
        return False
    try:
        with Image.open(path, formats=("JPEG", "PNG")) as image:
            if min(image.size) < 220 or max(image.size) > 4000:
                return False
            with image.convert("L") as gray:
                gray.thumbnail((576, 576), Image.Resampling.LANCZOS)
                pixels = np.asarray(gray)
                mask = np.zeros_like(pixels)
                for x1, x2, slope, top, span in _title_bands(cv, np, pixels):
                    x1, x2 = max(0, x1 - span * .07), min(gray.width - 1, x2 + span * .07)
                    left, right = slope * x1 + top - span * .016, slope * x2 + top - span * .016
                    depth = span * .17
                    polygon = np.int32([(x1, left), (x2, right), (x2, right + depth), (x1, left + depth)])
                    cv.fillConvexPoly(mask, polygon, 255)
                # A set of candidate strips covering most of the scene no longer
                # tells us where its words were. Leave those names for review.
                visible = np.count_nonzero(mask)
                if not 0 < visible <= mask.size * 2 / 3:
                    return False
                with ImageOps.autocontrast(gray, cutoff=1) as contrast:
                    with Image.fromarray(np.where(mask, np.asarray(contrast), 235).astype(np.uint8)) as bands:
                        prepared = path.with_name("partial-title.png")
                        bands.save(prepared, "PNG", compress_level=1)
        names = {known for line in ocr(prepared) if (known := cards.resolve(line.strip().lstrip("([{ ")))}
    except (OSError, ValueError, Image.DecompressionBombError, cv.error, scan.OcrUnavailable):
        return False
    matched = names == {name}
    scan_trace.event("partial-title", outcome="confirmed" if matched else "unconfirmed")
    return matched
