"""Rank a known card's reference printings by aligned details visible in one photo."""
from functools import lru_cache
from io import BytesIO
from itertools import islice
from pathlib import Path
import struct

from decklab.lib import scan_focus

MAX_IMAGE = 4 * 1024 * 1024  # matches accessory_fetch.MAX_IMAGE
_SOF_MARKERS = frozenset((0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF))
SIZE = (420, 584)
MAX_REFERENCES = 160
# Fractional card coordinates. The lower-left patch includes the reprint mark on The List.
REGIONS = ((.78, .52, .95, .67), (.008, .87, .38, .984), (.08, .15, .91, .49), (.10, .64, .90, .85))


def sniff_image(data):
    """The extension for data's first bytes: 'jpg', 'png', 'webp' or None."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _jpeg_size(data):
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            return None
        while i < len(data) and data[i] == 0xFF:
            i += 1
        marker = data[i]
        i += 1
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            continue
        if marker in (0xD9, 0xDA):
            return None
        length = struct.unpack(">H", data[i:i + 2])[0]
        if marker in _SOF_MARKERS:
            height, width = struct.unpack(">HH", data[i + 3:i + 7])
            return width, height
        if length < 2:
            return None
        i += length
    return None


def image_dimensions(data, ext):
    """(width, height) from a JPEG or PNG header, or None."""
    try:
        if ext == "png":
            return struct.unpack(">II", data[16:24]) if data[12:16] == b"IHDR" else None
        if ext == "jpg":
            return _jpeg_size(data)
    except (struct.error, IndexError):
        return None
    return None


@lru_cache(maxsize=1)
def _libraries():
    import cv2
    import numpy as np
    from PIL import Image

    if not hasattr(cv2, "SIFT_create"):
        raise ImportError("OpenCV needs SIFT")
    cv2.setNumThreads(2)
    return cv2, np, Image


def available():
    try:
        _libraries()
    except (ImportError, OSError, RuntimeError):
        return False
    return True


def source_quad(cv, np, corners, image_size):
    """Convert a convex clockwise card boundary from normalized coordinates to image pixels."""
    quad = np.asarray(corners, dtype=np.float32)
    if (quad.shape != (4, 2) or not np.isfinite(quad).all()
            or (quad < -.15).any() or (quad > 1.15).any()
            or not cv.isContourConvex(quad) or cv.contourArea(quad, oriented=True) < .01):
        return None
    return quad * np.float32(image_size)


def _image(source, corners=None, *, locate=False):
    cv, np, Image = _libraries()
    try:
        with Image.open(source, formats=("JPEG", "PNG")) as image:
            if min(image.size) < 64 or max(image.size) > 4000:
                return None
            if corners is not None:
                source_quad_pixels = source_quad(cv, np, corners, image.size)
                if source_quad_pixels is None:
                    return None
                transform = cv.getPerspectiveTransform(source_quad_pixels, _card_corners(np))
                with image.convert("L") as grey:
                    return cv.warpPerspective(np.asarray(grey), transform, SIZE)
            box = scan_focus.card_bounds(image) if locate else (0, 0, *image.size)
            with image.crop(box) as crop, crop.convert("L") as grey:
                return cv.resize(np.asarray(grey), SIZE, interpolation=cv.INTER_AREA)
    except (Image.DecompressionBombError, OSError, OverflowError, SyntaxError, TypeError, ValueError, cv.error):
        return None


def _card_corners(np):
    width, height = SIZE
    return np.float32([(0, 0), (width - 1, 0), (width - 1, height - 1), (0, height - 1)])


def _features(image):
    cv, np, _ = _libraries()
    points, descriptors = cv.SIFT_create(nfeatures=800).detectAndCompute(image, None)
    return np.float32([p.pt for p in points]), descriptors


def _boxes():
    return [(round(x0 * SIZE[0]), round(y0 * SIZE[1]), round(x1 * SIZE[0]), round(y1 * SIZE[1]))
            for x0, y0, x1, y1 in REGIONS]


@lru_cache(maxsize=MAX_REFERENCES)
def _reference(path, mtime_ns, size):
    """Cache exclusively public reference features. File replacement invalidates the key."""
    cv, np, _ = _libraries()
    if not 0 < size <= MAX_IMAGE:
        return None
    image = _image(path)
    if image is None:
        return None
    points, descriptors = _features(image)
    blurred = cv.GaussianBlur(image, (5, 5), 1.25)
    patches = [np.ascontiguousarray(blurred[y0:y1, x0:x1]) for x0, y0, x1, y1 in _boxes()]
    return points, descriptors, patches


def _alignment(query, reference):
    """Register the camera image to one reference; reject degenerate/text-only homographies."""
    cv, np, _ = _libraries()
    source_points, descriptors = query
    target_points, reference_descriptors, _ = reference
    if reference_descriptors is None or len(reference_descriptors) < 2:
        return None
    neighbors = cv.BFMatcher(cv.NORM_L2).knnMatch(descriptors, reference_descriptors, k=2)
    matches = [first for first, second in neighbors if first.distance < .76 * second.distance]
    if len(matches) < 10:
        return None
    source = np.float32([source_points[m.queryIdx] for m in matches])
    target = np.float32([target_points[m.trainIdx] for m in matches])
    matrix, mask = cv.findHomography(source, target, cv.RANSAC, 3, maxIters=300)
    if matrix is None or mask is None:
        return None
    inliers = mask.ravel().astype(bool)
    count = int(np.count_nonzero(inliers))
    if count < 10 or cv.contourArea(cv.convexHull(target[inliers])) < .018 * SIZE[0] * SIZE[1]:
        return None
    # A handful of unrelated words can produce an extreme or mirrored perspective transform.
    # Project the reference boundary back into the photographed card to check the entire shape.
    invertible, inverse = cv.invert(matrix)
    if not invertible:
        return None
    boundary = cv.perspectiveTransform(_card_corners(np)[None], inverse)[0]
    area = cv.contourArea(boundary, oriented=True) / (SIZE[0] * SIZE[1])
    if not np.isfinite(boundary).all() or not cv.isContourConvex(boundary) or not .06 < area < 2:
        return None
    return count, matrix


def _detail_score(image, matrix, patches):
    cv, np, _ = _libraries()
    warped = cv.warpPerspective(image, matrix, SIZE)
    blurred = cv.GaussianBlur(warped, (3, 3), .75)
    scores = []
    for (x0, y0, x1, y1), patch in zip(_boxes(), patches):
        margin = 4
        sample = blurred[max(0, y0 - margin):y1 + margin, max(0, x0 - margin):x1 + margin]
        # A uniformly coloured patch gets a perfect normalized correlation in OpenCV.
        if np.ptp(patch) < 8 or np.ptp(sample) < 8:
            scores.append(0.)
        else:
            scores.append(float(cv.matchTemplate(sample, patch, cv.TM_CCOEFF_NORMED).max()))
    symbol, footer, art, rules = scores
    # Older frames and alternative treatments can put edition details outside the usual patches.
    return symbol + footer + .18 * (art + rules)


@lru_cache(maxsize=MAX_REFERENCES)
def _printed_marks(path, mtime_ns, size):
    """Locate just the ink of the set code and symbol on a public reference."""
    from decklab.lib import scan_set_crops as crops

    cv, np, _ = _libraries()
    image = _image(path)
    if image is None:
        return {}
    guide = cv.resize(cv.cvtColor(image, cv.COLOR_GRAY2RGB), crops.CARD_SIZE)
    scale = SIZE[0] / crops.CARD_SIZE[0]
    regions = (("code", crops.CODE_REGION, crops._code_box),
               ("symbol", crops.SYMBOL_REGION, crops._symbol_box),
               ("symbol", crops.LOWER_SYMBOL_REGION, crops._symbol_box))
    patches = {}
    for task, (left, top, right, bottom), locate in regions:
        if task in patches:
            continue
        local = locate(cv, np, guide[top:bottom, left:right])
        if local is None:
            continue
        x0, y0, x1, y1 = local
        x0, y0, x1, y1 = (round(v * scale) for v in (left+x0-2, top+y0-2, left+x1+2, top+y1+2))
        patch = image[y0:y1, x0:x1]
        if patch.size and np.ptp(patch) >= 25:
            patches[task] = (x0, y0, x1, y1), cv.GaussianBlur(patch, (3, 3), .7)
    return patches


def confirm_marks(photo, references, corners=None):
    """Identify an edition by *both* aligned marks, only among a complete set of candidates.

    The review ranking deliberately includes approximate matches. Its broad frame, footer
    and art scores can be high even on the wrong edition. Here the reference defines two
    small ink patches. Compare those same positions in the photograph after registration.
    """
    if not references or not available():
        return None
    cv, np, _ = _libraries()
    image = _image(BytesIO(photo), corners, locate=corners is None)
    if image is None:
        return None
    query = _features(image)
    if query[1] is None or len(query[1]) < 10:
        return None
    scores = []
    for code, number, path in references:
        try:
            stat = path.stat()
            ref = _reference(path, stat.st_mtime_ns, stat.st_size)
            marks = _printed_marks(path, stat.st_mtime_ns, stat.st_size) if ref is not None else {}
        except OSError:
            return None
        if len(marks) != 2:
            return None
        alignment = _alignment(query, ref)
        if alignment is None:
            return None
        _, matrix = alignment
        aligned = cv.warpPerspective(image, matrix, SIZE)
        agreement = []
        for (x0, y0, x1, y1), patch in marks.values():
            sample = aligned[max(0, y0-4):y1+4, max(0, x0-4):x1+4]
            if np.ptp(sample) < 25:
                agreement.append(0.)
                continue
            sample = cv.GaussianBlur(sample, (3, 3), .7)
            agreement.append(float(cv.matchTemplate(sample, patch, cv.TM_CCOEFF_NORMED).max()))
        scores.append((min(agreement), (code, number)))
    scores.sort(reverse=True)
    if scores[0][0] >= .90 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= .08):
        return scores[0][1]
    return None


def rank(photo, references, corners=None):
    """(Ordered (set, collector number) suggestions, count of readable references compared).

    corners are normalized TL, TR, BR, BL in the upright card's frame. A caller without
    corners may supply an upright guide crop. The camera image and its features live in
    this call only. Missing and unreadable reference files are skipped.
    """
    if not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE or not available():
        return [], 0
    image = _image(BytesIO(photo), corners, locate=corners is None)
    if image is None:
        return [], 0
    query = _features(image)
    if query[1] is None or len(query[1]) < 10:
        return [], 0
    matches = []
    compared = 0
    for set_code, number, path in islice(references, MAX_REFERENCES):
        path = Path(path)
        try:
            stat = path.stat()
            reference = _reference(path, stat.st_mtime_ns, stat.st_size)
        except OSError:  # a download or cache eviction overlapped this comparison
            continue
        if reference is None:
            continue
        compared += 1
        alignment = _alignment(query, reference)
        if alignment is not None:
            count, matrix = alignment
            matches.append((count, matrix, reference[2], (set_code, number)))
    if not matches:
        return [], compared
    minimum = max(10, .4 * max(match[0] for match in matches))
    scores = [(_detail_score(image, matrix, patches), count, key)
              for count, matrix, patches, key in matches if count >= minimum]
    return [key for _, _, key in sorted(scores, reverse=True)], compared
