"""Straighten two genuine collector panels and optionally denoise aligned low-light text."""
from io import BytesIO

from . import scan_frame
from .accessory_fetch import MAX_IMAGE
from .scan_set_crops import CARD_SIZE, CODE_REGION


def _washed_out(panel):
    """A broad reflection can have a sharp boundary without leaving any letters to read."""
    from PIL import ImageFilter

    if sum(panel.histogram()[225:]) < panel.width * panel.height * .55:
        return False
    # Preserve small readable islands anywhere in the crop (including dark
    # letters on pale stock). Across a letter, the intensity changes and
    # returns within a few pixels. A single edge against the table does not.
    with panel.filter(ImageFilter.GaussianBlur(.7)) as smooth:
        pixels = smooth.tobytes()
    for y in range(0, panel.height, 2):
        row = pixels[y*panel.width:(y+1)*panel.width]
        first = None
        for x in range(3, len(row)-3):
            left, right = row[x] - row[x-3], row[x] - row[x+3]
            if min(left, right) >= 12 or max(left, right) <= -12:
                if first is None:
                    first = x
                elif x - first >= 5:
                    return False
    return True


def _sample(photo, corners):
    from PIL import Image, ImageChops, ImageFilter, ImageStat

    if not (isinstance(photo, bytes) and 0 < len(photo) <= MAX_IMAGE and corners):
        return None
    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as image:
            if min(image.size) < 160 or max(image.size) > 4000:
                return None
            left, top, right, bottom = CODE_REGION
            matrix = scan_frame.panel_transform(corners, image.size, *CARD_SIZE, left, top)
            if not matrix:
                return None
            # A projected rim can extend off screen. Never register or combine
            # the black padding Pillow would supply for missing camera pixels.
            size = (right - left, bottom - top)
            a, b, c, d, e, f, g, h = matrix
            for x in (0, size[0]):
                for y in (0, size[1]):
                    k = 1 + g*x + h*y
                    if not (0 <= (a*x+b*y+c)/k < image.width and 0 <= (d*x+e*y+f)/k < image.height):
                        return None
            card = scan_frame.panel_transform(corners, image.size, 48, 67, 2, 2)
            with image.convert("L") as gray:
                # Modern cards have a black footer even in full light. Check
                # the photographed card's exposure as well as the text region.
                thumb = gray.transform((44, 63), Image.Transform.PERSPECTIVE, card, Image.Resampling.BILINEAR)
                dark = sum(thumb.histogram()[155:]) < thumb.width * thumb.height * .1
                panel = gray.transform(size, Image.Transform.PERSPECTIVE, matrix, Image.Resampling.BICUBIC)
        if _washed_out(panel):
            panel.close()
            return None
        # Measure strokes inside the two rows. A hard boundary at the rules
        # box or a clipped sleeve reflection should not win the sharpness vote.
        inner = panel.crop((8, 20, panel.width - 8, panel.height - 8))
        smooth = inner.filter(ImageFilter.GaussianBlur(.7))
        stroke = ImageChops.difference(smooth, smooth.filter(ImageFilter.GaussianBlur(1.5)))
        detail = ImageStat.Stat(stroke).rms[0]
        histogram = inner.histogram()
        glare = sum(histogram[238:]) / (inner.width * inner.height)
        score = detail * max(0., 1 - 6 * glare)
        if detail < 1.1:
            return None
        return panel, score, dark and glare < .001
    except (ArithmeticError, Image.DecompressionBombError, OSError, SyntaxError, TypeError, ValueError):
        return None


def _prepared(panel):
    from PIL import Image, ImageOps, ImageStat

    contrast = ImageOps.autocontrast(panel, cutoff=.5)
    if ImageStat.Stat(contrast).median[0] < 128:
        contrast = ImageOps.invert(contrast)
    return ImageOps.expand(contrast.resize((2 * panel.width, 2 * panel.height),
                                           Image.Resampling.LANCZOS), 12, fill=255)


def _denoise(base, other):
    try:
        import cv2 as cv
        import numpy as np
        from PIL import Image
    except (ImportError, OSError):
        return None
    try:
        pixels = _align_and_average(cv, np, base, other)
    except (cv.error, ValueError, ArithmeticError):
        return None
    return Image.fromarray(pixels) if pixels is not None else None


def _align_and_average(cv, np, base, other):
    first, second = (np.asarray(view).astype(np.float32) for view in (base, other))
    if np.array_equal(first, second):
        return None
    # Register the letters themselves. A whole-card warp can be accurate at
    # the artwork and still displace a collector digit by its stroke width.
    def strokes(raw):
        smooth = cv.GaussianBlur(raw, (0, 0), 1)
        return smooth - cv.GaussianBlur(smooth, (0, 0), 4)

    margin = 8
    inside = (slice(margin, -margin), slice(margin, -margin))
    left, right = strokes(first), strokes(second)
    scores = cv.matchTemplate(right, left[inside], cv.TM_CCOEFF_NORMED)
    _, match, _, (x, y) = cv.minMaxLoc(scores)
    if match < .90 or not (0 < x < 2*margin and 0 < y < 2*margin):
        return None

    def peak(a, b, c):
        curvature = 2 * (2*b - a - c)
        return float((c-a) / curvature) if curvature > 1e-6 else 0.

    dx = x - margin + peak(*scores[y, x-1:x+2])
    dy = y - margin + peak(*scores[y-1:y+2, x])
    matrix = np.float32(((1, 0, dx), (0, 1, dy)))
    aligned = cv.warpAffine(second, matrix, base.size, flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP,
                            borderMode=cv.BORDER_REPLICATE)
    reference, candidate = left[inside], strokes(aligned)[inside]
    gain = float(np.sum(reference * candidate) / max(1., np.sum(candidate * candidate)))
    if not .7 <= gain <= 1.4:
        return None
    # Compare local stroke energy, including small patches where just one
    # numeral differs between otherwise identical reprints. Require several
    # visible letter groups. Card art or an empty black border cannot qualify.
    residual = (reference - gain*candidate)**2
    energy = (reference**2 + (gain*candidate)**2) / 2
    window = (9, 9)
    signal = cv.blur(energy, window)
    active = signal > 16
    error = cv.blur(residual, window)
    if np.count_nonzero(active) < 220:
        return None
    # The outline scales phone pixels to a common size. The same sensor noise
    # can cover several output pixels on a low-resolution camera; measure it
    # on blank stock, while capping how much local disagreement it can excuse.
    background = error[~active]
    noise = np.clip(3 * np.median(background), 4, 14) if background.size else 4
    if np.any(error[active] > noise + .20*signal[active]):
        return None
    # A broad highlight or intense ink in a dark scene is a poor candidate
    # for averaging. Keep both raw views for the existing disagreement checks.
    if any(np.max(cv.blur(raw, (9, 9))[inside]) > max(145, np.median(raw) + 80) for raw in (first, second)):
        return None
    offset = float(np.median(first[inside] - gain*aligned[inside]))
    corrected = gain*aligned + offset
    if np.mean(np.abs(first[inside] - corrected[inside])) < 1:
        return None
    # Use only the overlap; the surrounding pixels stay genuine. Restore the
    # same contrast and output size as the genuine panel for a matched read.
    blend = first.copy()
    blend[inside] = .5 * (first[inside] + corrected[inside])
    return np.clip(np.rint(blend), 0, 255).astype(np.uint8)


def panels(photos, outlines, *, denoise=False):
    """Yield genuine OCR crops best first. A replay may also request low-light registration."""
    try:
        import PIL.Image  # noqa: F401
    except (ImportError, OSError):
        return
    if len(photos) != 2 or len(outlines) != 2:
        return
    samples = []
    try:
        for label, photo, outline in zip(("primary", "alternate"), photos, outlines):
            sample = _sample(photo, outline)
            if sample:
                samples.append((label, *sample))
        if not samples:
            return
        samples.sort(key=lambda sample: sample[2], reverse=True)
        label, best, _, dark = samples[0]
        yield label, _prepared(best)
        if len(samples) != 2 or photos[0] == photos[1]:
            return
        other_label, other, _, other_dark = samples[1]
        if best.tobytes() == other.tobytes():
            return
        yield other_label, _prepared(other)
        if denoise and dark and other_dark:
            combined = _denoise(best, other)
            if combined is not None:
                with combined:
                    yield "denoised", _prepared(combined)
    finally:
        for _, panel, _, _ in samples:
            panel.close()
