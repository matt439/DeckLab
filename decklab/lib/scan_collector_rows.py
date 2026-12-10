"""Find the printed rarity and collector number above the set/language on a handheld card."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from . import scan, scan_printing_footer, scan_printing_review


def _number_row(words):
    """Require a single adjacent rarity and 3–4-digit number on the same baseline."""
    rows = []
    for rarity in words:
        mark, x, y, w, h = rarity
        if mark.upper() not in scan._RARITY_MARKS or not 6 <= h <= 30:
            continue
        for numeral in words:
            word, nx, ny, _, nh = numeral
            if (scan._BARE_NUMBER.fullmatch(word) and x + w <= nx <= x + w + 2 * h
                    and .65 * h <= nh <= 1.5 * h and abs(ny - y) <= .4 * h):
                rows.append((rarity, numeral))
    return rows[0] if len(rows) == 1 else None


def _inside(point, corners):
    x, y = point
    return all((bx - ax) * (y - ay) >= (by - ay) * (x - ax)
               for (ax, ay), (bx, by) in zip(corners, (*corners[1:], corners[0])))


def recover(photo, corners, paper, registry):
    """On a missing number, read two adjacent physical rows. Resampled marks cannot prove a finish."""
    # Only upright handheld views with the lower left of the card in the search area.
    # A landscape photo or an inset card continues through the usual rectified-panel path.
    if (not corners or not 0 <= corners[3][0] < .35 or not .78 < corners[3][1] <= 1.05
            or abs(corners[2][1] - corners[3][1]) > .12 or corners[2][0] - corners[3][0] < .55):
        return {}
    # This pass locates the number and the line directly below it by their word boxes.
    # Windows' OCR adapter supplies lines without coordinates.
    if scan._powershell():
        return {}
    try:
        from PIL import Image, ImageChops, ImageFilter, ImageOps

        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as source, TemporaryDirectory() as tmp:
            width, height = source.size
            if not (350 <= width <= 4000 and height <= 4000 and .55 <= width / height <= .85):
                return {}
            # The guide may include a hand or surface below the card. Look far enough
            # above its bottom to find the footer, then anchor a tight crop on the number.
            top = int(height * .78)
            region = source.crop((0, top, int(width * .4), height)).convert("L")
            scale = 380 / region.width
            small = region.resize((380, round(region.height * scale)), Image.Resampling.LANCZOS)
            strokes = ImageChops.subtract(small, small.filter(ImageFilter.GaussianBlur(5)))
            contrast = strokes.point(lambda value: 255 - min(255, value * 8))
            margin = 18
            path = Path(tmp) / "collector.png"
            ImageOps.expand(contrast, margin, fill=255).save(path)
            words = []
            scan_printing_footer._lines(path, positions=words)
            row = _number_row(words)
            if not row:
                return {}
            (_, x, y, _, h), (word, nx, ny, nw, nh) = row
            number = scan._number(word)
            x, y, nx, ny = (value - margin for value in (x, y, nx, ny))
            box = tuple(round(value / scale) for value in (x - .5 * h, y + 1.22 * h, x + 7.2 * h, y + 3.1 * h))
            left, upper, right, lower = box
            if min(left, upper) < 0 or right > region.width or lower > region.height:
                return {}
            # Include both number-row word boxes and the entire code/language crop.
            # A sloping card edge can cross either of the other two corners.
            reading_top = top + min(y, ny) / scale
            reading_right = max(right, (nx + nw) / scale)
            reading_bottom = top + max(lower, (ny + nh) / scale)
            if not all(_inside((px / width, py / height), corners)
                       for px in (left, reading_right) for py in (reading_top, reading_bottom)):
                return {}
            # Read the original pixels at small printed cap height. Local sharpening on
            # a reflective surface can make the straight edge of a D look rounded.
            line = ImageOps.invert(region.crop(box))
            size = tuple(max(1, round(side * 10 * scale / h)) for side in line.size)
            sized = line.resize(size, Image.Resampling.LANCZOS)
            ImageOps.expand(ImageOps.autocontrast(sized, cutoff=2), 20, fill=255).save(path)
            observed = scan.read_lines(scan_printing_footer._lines(path, single_line=True))
    except (ImportError, OSError, ValueError, scan.OcrUnavailable):
        return {}
    if len(observed["sets"]) != 1 or not observed["language"]:
        return {}
    fields = {"set": observed["sets"][0].lower(), "number": number, "language": observed["language"]}
    return fields if any(scan_printing_review._matches_footer(key, fields, registry) for key in paper) else {}
