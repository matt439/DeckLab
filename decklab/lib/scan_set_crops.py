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
            if not (2.8*h <= lang[0]-x <= 9*h and 0 <= last[0]-lang[2] <= .6*h
                    and abs(last[1]-lang[1]) <= .24*h):
                continue
            # Adjacent letters inside a long printed code can resemble the
            # language pair. The separator leaves a wider gap before the pair.
            if any(0 <= lang[0] - b[2] < .7*h for b in lower if b[0] < lang[0] and b[3]-b[1] >= .85*h):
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
        for index in range(1, min(7, len(row) - 1)):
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
                    or not 1.1 * h <= previous[2] - x <= 7 * h):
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


def _symbol_box(cv, np, region, *, min_edge=16, max_height=78):
    """Find the type-line borders, then isolate its rightmost contrasting glyph."""
    # A pair of horizontal edges spanning half the search window distinguishes
    # the narrow type line from art and rules, even on a bottom-line full art.
    grey = cv.cvtColor(region[:, :150], cv.COLOR_RGB2GRAY).astype(np.int16)
    edges = np.median(np.abs(grey[2:] - grey[:-2]), axis=1)
    top = 50 + int(np.argmax(edges[50:106]))
    bottom = top + 58 + int(np.argmax(edges[top+58:top+95]))
    if min(edges[top], edges[bottom]) < min_edge:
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
        if ys.size and 12 <= ys[-1]-ys[0]+1 <= max_height:
            return int(x), int(top+4+ys[0]), int(right), int(top+5+ys[-1])
    return None


def _sample(cv, np, source, matrix, box, output):
    """Warp only this rectangle directly from the capture, at the requested size."""
    x, y, right, bottom = box
    width, height = output
    sx, sy = width / (right-x), height / (bottom-y)
    local = np.float64(((sx, 0, -x*sx), (0, sy, -y*sy), (0, 0, 1))) @ matrix
    return cv.warpPerspective(source, local, output, flags=cv.INTER_CUBIC, borderMode=cv.BORDER_REPLICATE)


def _line_rows(cv, np, left, right):
    """Locate the same pair of long horizontal borders independently at both ends."""
    starts = np.arange(40, 114)[:, None]
    heights = np.arange(52, 96)
    pairs = []
    for strip in (left, right):
        grey = cv.cvtColor(strip, cv.COLOR_RGB2GRAY).astype(np.int16)
        change = np.median(np.abs(grey[2:] - grey[:-2]), axis=1)
        upper, lower = change[starts], change[starts+heights]
        weaker = np.minimum(upper, lower)
        pairs.append(np.where(weaker >= 23, weaker + .15*(upper+lower), 0))
    # The strongest individual line may belong to the illustration or rules.
    # Compare complete pairs across the card; a pair on the opposite side can
    # be higher or lower through tilt and a little taller through perspective.
    near, far = pairs
    nearby = cv.dilate(far, np.ones((29, 9), np.uint8))
    common = np.minimum(near, nearby)
    if not common.any():
        return None
    best = np.where(common > 0, common + .12*(near+nearby), 0)
    row, col = np.unravel_index(np.argmax(best), best.shape)
    top = int(starts[row, 0])
    left_pair = (top, top + int(heights[col]))
    y, x = max(0, row-14), max(0, col-4)
    window = far[y:row+15, x:col+5]
    dy, dx = np.unravel_index(np.argmax(window), window.shape)
    top = int(starts[y+dy, 0])
    return left_pair, (top, top + int(heights[x+dx]))


def _type_text_end(cv, np, panel):
    """Right edge of a run of small printed letters on the left part of the type bar."""
    grey = cv.cvtColor(panel, cv.COLOR_RGB2GRAY)
    grey = cv.GaussianBlur(grey, (0, 0), 1)
    residual = cv.absdiff(grey, cv.medianBlur(grey, 17))
    mask = (residual > 25).astype(np.uint8)
    _, _, stats, _ = cv.connectedComponentsWithStats(mask)
    letters = [(int(x), int(x+w), int(y+h)) for x, y, w, h, area in stats[1:]
               if 3 <= w <= 46 and 13 <= h <= 53 and area >= 14 and x > 4]
    # A textured paper pattern can produce isolated strokes. Require a run of
    # aligned letters originating in the expected left part of the type bar.
    runs = []
    for x, _, base in letters:
        if x >= 125:
            continue
        row = sorted((start, end) for start, end, baseline in letters if start >= x and abs(baseline-base) <= 6)
        if sum(start <= x+200 for start, _ in row) < 3:
            continue
        run = []
        for start, end in row:
            # Touching letters can form larger components between the detected ones.
            if run and start-run[-1] > 120:
                break
            run.append(end)
        if len(run) >= 3:
            runs.append((len(run), max(run)))
    return max(runs)[1] if runs else None


def _clear_paper(cv, np, stock, slot):
    """The expected mark area must be clear stock continuous with its neighbor."""
    def texture(rgb):
        smooth = cv.GaussianBlur(rgb, (0, 0), 1.6)
        grey = cv.cvtColor(smooth, cv.COLOR_RGB2GRAY)
        grad = cv.magnitude(cv.Sobel(grey, cv.CV_32F, 1, 0), cv.Sobel(grey, cv.CV_32F, 0, 1))
        return smooth.astype(np.int16), grad

    adjacent, stock_gradient = texture(stock)
    scene, slot_gradient = texture(slot)
    background = np.median(adjacent, axis=(0, 1))
    if np.max(np.abs(np.median(scene, axis=(0, 1)) - background)) > 29:
        return False
    contrast = np.max(np.abs(scene-background), axis=2)
    variation = np.max(np.abs(adjacent-background), axis=2)
    if (np.percentile(contrast, 98) > min(98, 28 + 1.95*np.percentile(variation, 95))
            or np.percentile(slot_gradient, 98) > min(98, 22 + 1.9*np.percentile(stock_gradient, 98))):
        return False
    # A small remaining printed stroke may occupy less than two percent of
    # the slot. It still prevents calling the visible area unmarked.
    ink = ((contrast > 65) & (slot_gradient > 95)).astype(np.uint8)
    _, _, components, _ = cv.connectedComponentsWithStats(ink)
    if any(area >= 4 for area in components[1:, cv.CC_STAT_AREA]):
        return False
    for part in np.array_split(scene, 4, axis=1):
        if (part.min(axis=2) > 237).mean() > .18 or (part.max(axis=2) < 15).mean() > .35:
            return False
    # A hard blur or flat cover on a textured type line destroys the stock's
    # detail under the mark while leaving it visible on either side.
    return np.median(slot_gradient) >= .22 * np.median(stock_gradient)


def _type_context(cv, np, source, matrix, region):
    """Return whether the type line is located and an optional patch of a clear unmarked slot."""
    left, right = 40, 975
    upper, lower = region[1], region[3]
    view = _sample(cv, np, source, matrix, (left, upper, right, lower), (right-left, lower-upper))
    sides = _line_rows(cv, np, view[:, 110:300], view[:, 610:785])
    if sides is None:
        return False, None
    near, far = sides

    def frame_at(x, index):
        return upper + near[index] + (far[index]-near[index]) * (x-245)/492.5

    # Use independently detected rails on the two sides to correct a small
    # residual tilt. Inspect the art, type line and rules box in one coordinate system.
    frame = np.float32(((left, frame_at(left, 0)), (right, frame_at(right, 0)),
                        (right, frame_at(right, 1)), (left, frame_at(left, 1))))
    target = np.float32(((0, 34), (right-left, 34), (right-left, 104), (0, 104)))
    transform = cv.getPerspectiveTransform(frame, target) @ matrix
    corners = np.float32([[(0, 0), (right-left, 0), (right-left, 139), (0, 139)]])
    native = cv.perspectiveTransform(corners, cv.invert(transform)[1])[0]
    h, w = source.shape[:2]
    if ((native < 1).any() or (native > (w-2, h-2)).any()
            or min(np.linalg.norm(native[3]-native[0]), np.linalg.norm(native[2]-native[1])) < 42):
        return False, None
    panel = cv.warpPerspective(source, transform, (right-left, 140), flags=cv.INTER_CUBIC)
    delta = np.max(cv.absdiff(panel[:, 3:], panel[:, :-3]), axis=2)
    borders = []
    for strip in (delta[4:30, 845-left:936-left], delta[109:136, 845-left:936-left]):
        strength = np.median(strip, axis=0)
        if strength.max() < 23:
            return False, None
        borders.append(845 + int(np.argmax(strength)))
    if abs(borders[0]-borders[1]) > 42:
        return False, None
    boundary = max(borders)
    text_end = _type_text_end(cv, np, panel[41:98, 65-left:620-left])
    if text_end is None:
        return False, None
    if not _clear_paper(cv, np, panel[48:91, 575-left:708-left], panel[48:91, 744-left:boundary-2-left]):
        return True, None
    # Keep type letters legible at the left and the art/rules corner at the
    # right. Compress the intervening stretch of paper, preserving the whole
    # prospective symbol slot. All spans come from the same type line.
    text_end += 65
    context = cv.GaussianBlur(panel[22:117], (0, 0), .9)
    bounds = (text_end-31, text_end+4, 710, boundary, 960)
    widths = (32, 18, 94, 16)
    return True, np.concatenate([cv.resize(context[:, x-left:r-left], (width, 96), interpolation=cv.INTER_AREA)
                                 for x, r, width in zip(bounds, bounds[1:], widths)], axis=1)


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
    # Relaxed symbol thresholds are used only here (printing_check ranking via
    # scan_set_model), never for unnumbered auto-add in scan_printing_match.
    box = (_code_box(cv, np, window) if task == "code"
           else _symbol_box(cv, np, window, min_edge=8, max_height=88))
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
    def rail(band):
        changed = (band[:, :-1] > 26) & (band[:, 1:] > 26)
        first = np.where(changed.any(axis=1), changed.argmax(axis=1), 18)
        thin, typical, thick = np.percentile(first, (10, 50, 90))
        return typical if thick-thin <= 2 else 0

    # The first persistent colour change across each scanline is the inner
    # frame edge. A table margin, tilted frame or sleeve lip changes its
    # thickness, symmetry or straightness. Modern black footers share the
    # bottom border. Older cards may have a wider printed rim around a
    # coloured credit panel: require a fourth, equally straight bottom rail.
    widths = [rail(distance[50:219, :18]), rail(distance[50:219, ::-1][:, :18]),
              rail(distance[:18, 40:160].T)]
    if min(widths) >= 5.5 and max(widths) <= 10 and max(widths)-min(widths) <= 2:
        return True
    bottom = rail(distance[::-1][:18, 40:160].T)
    return (min(widths) >= 8.5 and max(widths) <= 13.5 and max(widths)-min(widths) <= 3
            and 8.5 <= bottom <= 15 and abs(bottom - np.median(widths)) <= 3.5)


def _frame_alignment(np, quad, w, h):
    """Put the image corners in the detector's upright card order."""
    full = np.float32(((0, 0), (w, 0), (w, h), (0, h)))
    size = np.float32((w, h))
    turns = min(range(4), key=lambda i: np.max(np.abs(quad - np.roll(full, i, axis=0)) / size))
    full = np.roll(full, turns, axis=0)
    return turns, full, np.abs(quad - full) / size


def _frame_thumbnail(cv, np, source, turns):
    size = (280, 200) if turns % 2 else (200, 280)
    return np.rot90(cv.resize(source, size, interpolation=cv.INTER_AREA), -turns)


def _guide_outline(cv, np, source, quad):
    """Correct a slightly inset detector only when the photo resolves the entire printed border."""
    h, w = source.shape[:2]
    turns, full, offset = _frame_alignment(np, quad, w, h)
    aspect = h/w if turns % 2 else w/h
    if abs(aspect - .716) > .015 or offset.max() < .003 or offset.max() > .14 or np.median(offset) > .075:
        return quad
    if not _even_card_border(np, _frame_thumbnail(cv, np, source, turns)):
        return quad
    target = np.float32(((0, 0), (200, 0), (200, 280), (0, 280)))
    detected = cv.warpPerspective(source, cv.getPerspectiveTransform(quad, target), (200, 280),
                                  borderMode=cv.BORDER_REPLICATE)
    return quad if _even_card_border(np, detected) else full


def _absence_frame_visible(cv, np, source, quad):
    """A clipped detector can report the image boundary as a card edge."""
    h, w = source.shape[:2]
    if np.all(quad >= (2, 2)) and np.all(quad <= (w-2, h-2)):
        return True
    # A real card can fill a guide. Verify a whole card from its printed rim
    # in that case, including sideways guides. A clamped side in a larger
    # scene cannot establish the physical position of a missing cue.
    turns, _, offset = _frame_alignment(np, quad, w, h)
    if offset.max() > .015:
        return False
    native_width = np.linalg.norm(quad[1]-quad[0])
    native_height = np.linalg.norm(quad[3]-quad[0])
    if not native_height or abs(native_width/native_height-.716) > .025:
        return False
    return _even_card_border(np, _frame_thumbnail(cv, np, source, turns))


def cue_patches(photo, corners, *, consider_absence=True):
    """Return HWC patches and the tasks whose contextual ROI may support an absent mark."""
    if not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}, set()
    try:
        import cv2 as cv
        import numpy as np
        from PIL import Image
    except (ImportError, OSError):
        return {}, set()
    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as im:
            if min(im.size) < 64 or max(im.size) > 4000:
                return {}, set()
            if corners is None:
                # A scanner guide can supply an already upright, closely cropped
                # card even when the independent illustration model is absent.
                left, upper, right, lower = scan_focus.card_bounds(im)
                if abs((right-left)/(lower-upper) - .716) > .035:
                    return {}, set()
                quad = np.float32(((left, upper), (right, upper), (right, lower), (left, lower)))
            else:
                quad = scan_printing_match.source_quad(cv, np, corners, im.size)
            if quad is None:
                return {}, set()
            w, h = CARD_SIZE
            target = np.float32(((0, 0), (w, 0), (w, h), (0, h)))
            with im.convert("RGB") as rgb:
                source = np.asarray(rgb)
                quad = _guide_outline(cv, np, source, quad)
                matrix = cv.getPerspectiveTransform(quad, target)
                consider_absence = consider_absence and _absence_frame_visible(cv, np, source, quad)
                result, contextual = {}, set()
                code = _patch(cv, np, source, matrix, CODE_REGION, "code")
                if code is None and consider_absence:
                    from . import scan_set_footer_absence
                    code = scan_set_footer_absence.patch(cv, np, source, matrix)
                    if code is not None:
                        contextual.add("code")
                if code is not None:
                    result["code"] = code

                blank = None
                for region in (SYMBOL_REGION, LOWER_SYMBOL_REGION):
                    if consider_absence:
                        located, clear = _type_context(cv, np, source, matrix, region)
                        if clear is not None:
                            blank = clear
                            continue
                        if blank is not None and not located:
                            # A decoration or word in the rules box may look
                            # like a symbol. A second type line needs its own
                            # anchors to override a verified regular one.
                            continue
                    symbol = _patch(cv, np, source, matrix, region, "symbol")
                    if symbol is not None:
                        result["symbol"] = symbol
                        break
                else:
                    if blank is not None:
                        result["symbol"] = blank
                        contextual.add("symbol")
                return result, contextual
    except (Image.DecompressionBombError, OSError, OverflowError, SyntaxError, TypeError, ValueError, cv.error):
        return {}, set()


def patches(photo, corners):
    """Visible marks only, retaining the original ranked-classification interface."""
    return cue_patches(photo, corners, consider_absence=False)[0]
