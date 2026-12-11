"""Compare the lower-left planeswalker mark of known List/source siblings in replay."""
import hashlib
from io import BytesIO
from pathlib import Path

from . import cards, scan_printing_match, scan_set_model
from .accessory_fetch import MAX_IMAGE

# Sample only the lower-left panel, directly from the native exposure. Coordinates
# below are in a 630 x 876 card; the panel starts at card row 777.
WIDTH, HEIGHT = 630, 876
TOP = 777
PANEL_SIZE = (160, 92)
FOOTER = (46, 43, 124, 73)
RULES_CORNER = (29, 19, 66, 44)
STAMP_SEARCH = (5, 40, 39, 76)
# A known digital specimen used only to challenge a lone source printing.
# Never use it to challenge its own family, including when hiding true images.
EXEMPLAR = ("plst", "BRO-30")


def cached_references(keys):
    """Read only public cache paths. Preserve an entry even when it has no front."""
    references = {}
    for key in keys:
        references[key] = None
        for size in ("normal", "large"):
            path = cards.image_cache_path(*key, size)
            if path.is_file():
                references[key] = path
                break
    return references


def _panel(source, corners):
    cv, np, Image = scan_printing_match._libraries()
    with Image.open(source, formats=("JPEG", "PNG")) as image:
        if min(image.size) < 128 or max(image.size) > 4096:
            return None
        if corners is None:  # Only the catalogue reference caller supplies None.
            w, h = image.size
            corners = [(0, 0), ((w-1)/w, 0), ((w-1)/w, (h-1)/h), (0, (h-1)/h)]
        src = scan_printing_match.source_quad(cv, np, corners, image.size)
        if src is None:
            return None
        dst = np.float32([(0, -TOP), (WIDTH-1, -TOP), (WIDTH-1, HEIGHT-1-TOP), (0, HEIGHT-1-TOP)])
        inverse = cv.getPerspectiveTransform(dst, src)
        coverage = np.float32([[(4, 16), (135, 16), (135, 80), (4, 80)]])
        native = cv.perspectiveTransform(coverage, inverse)[0]
        if (not np.isfinite(native).all() or np.any(native < 0)
                or np.any(native >= np.asarray(image.size)) or cv.contourArea(native) < 2400):
            return None
        with image.convert("L") as gray:
            panel = cv.warpPerspective(np.asarray(gray), inverse, PANEL_SIZE,
                                       flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP)
            return panel, inverse


def _crop(panel, box):
    x0, y0, x1, y1 = box
    return panel[y0:y1, x0:x1]


def _register(reference, sample):
    """Require fine footer strokes and the corner of the box above at the same offset."""
    cv, np, _ = scan_printing_match._libraries()
    offsets = []
    for box, threshold in ((FOOTER, .65), (RULES_CORNER, .80)):
        template = _crop(reference, box)
        x, y, r, b = box
        window = sample[y-10:b+10, x-10:r+10]
        if np.ptp(template) < 56 or np.ptp(window) < 38:
            return None
        matches = cv.matchTemplate(window, template, cv.TM_CCOEFF_NORMED)
        _, score, _, (dx, dy) = cv.minMaxLoc(matches)
        if score < threshold:
            return None
        offsets.append((dx-10, dy-10))
    if max(abs(a-b) for a, b in zip(*offsets)) > 3:
        return None
    return offsets[0]


def _stamp_box(marked):
    """Locate the separated light glyph on black stock, using the marked reference only."""
    cv, np, _ = scan_printing_match._libraries()
    region = _crop(marked, STAMP_SEARCH)
    if np.median(region) > 68:
        return None
    _, _, components, _ = cv.connectedComponentsWithStats((region > 118).astype(np.uint8))
    glyphs = [(x, y, w, h) for x, y, w, h, area in components[1:]
              if 8 <= w <= 24 and 10 <= h <= 28 and .25*w*h <= area <= .8*w*h
              and 0 < x and 0 < y and x+w < region.shape[1] and y+h < region.shape[0]]
    if len(glyphs) != 1:
        return None
    x, y, width, height = glyphs[0]
    # The crown has separate tines, a broad joined middle and one centered
    # tapered foot. Text or another white symbol in this slot isn't a template.
    ink = region[y:y+height, x:x+width] > 118
    tines = np.diff(np.pad(ink[:height//2], ((0, 0), (1, 0))).astype(int), axis=1)
    foot = np.flatnonzero(ink[height*4//5])
    if ((tines == 1).sum(axis=1).max() < 3 or ink.sum(axis=1).max() < width*.75
            or not 0 < len(foot) < width*.45 or abs(foot.mean()-(width-1)/2) > width*.2):
        return None
    x, y = int(x + STAMP_SEARCH[0]), int(y + STAMP_SEARCH[1])
    return x-2, y-2, int(x+width+2), int(y+height+2)


def _shift(box, offset, pad=0):
    x0, y0, x1, y1 = box
    dx, dy = offset
    return x0+dx-pad, y0+dy-pad, x1+dx+pad, y1+dy+pad


def _contained(box, image):
    x0, y0, x1, y1 = box
    return 0 <= x0 < x1 <= image.shape[1] and 0 <= y0 < y1 <= image.shape[0]


def _compare(marked, plain, sample):
    cv, np, _ = scan_printing_match._libraries()
    box = _stamp_box(marked)
    plain_offset = _register(marked, plain)
    sample_offset = _register(marked, sample)
    if box is None or plain_offset is None or sample_offset is None:
        return None
    # The source reference itself must show a dark, unmarked area at the same
    # position. Never infer a mark from the catalogue name or a missing picture.
    other_box = _shift(box, plain_offset)
    observed_box = _shift(box, sample_offset)
    # The overprint can shift a few pixels relative to the source footer.
    search = _shift(observed_box, (0, 0), pad=6)
    if not _contained(other_box, plain) or not _contained(search, sample):
        return None
    other = _crop(plain, other_box)
    if np.percentile(other, 95) > 73 or np.ptp(other) > 70:
        return None
    patch = _crop(sample, observed_box)
    lo, p10, med, p90, hi = np.percentile(patch, [5, 10, 50, 90, 97])
    if med > 85 or med < 6:
        return None
    template = _crop(marked, box)
    _, similarity, _, (dx, dy) = cv.minMaxLoc(cv.matchTemplate(_crop(sample, search), template, cv.TM_CCOEFF_NORMED))
    matched_box = _shift(observed_box, (dx-6, dy-6))
    light, dark = np.percentile(_crop(sample, matched_box), [97, 5])
    if light-dark > 65 and similarity >= .76:
        return "present", matched_box
    # Require neighboring legible strokes, surviving paper detail in the mark
    # slot, and a dark uninterrupted border. A flat mask or clipped shadows
    # cannot establish that an unmarked area was visible.
    if p90-p10 >= 2 and hi-lo <= 20 and similarity < .56 and np.ptp(patch) <= 45:
        # Uneven lighting on an opaque cover also produces a range of shades.
        # Require at least half the contrast to survive removing that ramp,
        # and exceed a single grey level of rounding.
        y, x = np.indices(patch.shape)
        plane = np.column_stack((x.ravel(), y.ravel(), np.ones(patch.size)))
        pixels = patch.ravel()
        shading = plane @ np.linalg.lstsq(plane, pixels, rcond=None)[0]
        texture = np.ptp(np.percentile(pixels - shading, [10, 90]))
        if texture > max(1, (p90 - p10) / 2):
            return "absent", observed_box
    return None


def _veto(marked, plain, sample):
    """Test if a visible crown contradicts the located corner on a sole source reference."""
    cv, np, _ = scan_printing_match._libraries()
    box = _stamp_box(marked)
    offset = _register(plain, sample)
    if box is None or offset is None:
        return None
    template = _crop(marked, box)
    region = _shift((4, 37, 45, 80), offset)
    if not _contained(region, sample):
        return None
    matches = cv.matchTemplate(_crop(sample, region), template, cv.TM_CCOEFF_NORMED)
    _, similarity, _, (dx, dy) = cv.minMaxLoc(matches)
    if similarity < .84:
        return None
    x, y = region[0]+dx, region[1]+dy
    observed = (x, y, x+template.shape[1], y+template.shape[0])
    opposite = _crop(plain, _shift(observed, (-offset[0], -offset[1])))
    lo, med, hi = np.percentile(_crop(sample, observed), [5, 50, 97])
    if (np.percentile(opposite, 95) <= 73 and np.ptp(opposite) <= 70
            and 6 <= med <= 85 and hi-lo > 65):
        return "present", observed
    return None


def read_stamp(photo, corners, *, references):
    """Report only the actual compared sides of an explicit List/source pair.

    references maps exact (set, collector_number) tuples to public front paths
    or None. Other editions, even other products sharing the stamp, receive no
    exclusion. For a sole source, an unrelated digital crown may contradict its
    own unmarked corner; that does not establish which other printing is shown.
    corners is normalized TL, TR, BR, BL from this original exposure (a
    straightened crop uses its bounds).
    """
    result = {"field": "planeswalker_stamp", "state": "unreadable", "supports": [], "excludes": [],
              "frame_sha256": hashlib.sha256(photo).hexdigest()}
    pairs = [(key, scan_set_model.printed_identity(key)) for key in references
             if key[0] == "plst" and "-" in key[1] and scan_set_model.printed_identity(key) in references]
    if corners is None or not 0 < len(photo) <= MAX_IMAGE or not scan_printing_match.available():
        return result
    if len(pairs) == 1:
        marked, plain = pairs[0]
        paths = references[marked], references[plain]
    elif len(references) == 1:
        plain, = references
        if (plain[0] == "plst" or scan_set_model.may_reproduce_front(plain)
                or plain == scan_set_model.printed_identity(EXEMPLAR) or not references[plain]):
            return result
        paths = cached_references([EXEMPLAR])[EXEMPLAR], references[plain]
    else:
        return result
    if not all(paths):
        return result
    cv, np, Image = scan_printing_match._libraries()
    try:
        panels = []
        for path in paths:
            path = Path(path)
            if not 0 < path.stat().st_size <= MAX_IMAGE:
                return result
            panels.append(_panel(path, None))
        panels.append(_panel(BytesIO(photo), corners))
        if any(panel is None for panel in panels):
            return result
        compare = _compare if pairs else _veto
        observation = compare(*(panel for panel, _ in panels))
    except (Image.DecompressionBombError, OSError, TypeError, ValueError, cv.error):
        return result
    if observation:
        state, (x0, y0, x1, y1) = observation
        native = cv.perspectiveTransform(np.float32([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]), panels[2][1])
        result.update(state=state, source_quad_px=native[0].round(2).tolist())
        if pairs:
            winner, loser = (marked, plain) if state == "present" else (plain, marked)
            result.update(supports=["/".join(winner)], excludes=["/".join(loser)])
        else:
            result.update(kind="unmatched_planeswalker_stamp", excludes=["/".join(plain)])
    return result
