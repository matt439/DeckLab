"""Find the printed rarity and collector number above the set/language on a handheld card."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from . import scan, scan_frame, scan_printing_footer, scan_printing_review, scan_set_model

ROW_MARGIN = 18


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


def _locate_number(region, path):
    from PIL import ImageChops, ImageFilter, ImageOps

    # Subtract the local background so pale letters under reflections survive.
    strokes = ImageChops.subtract(region, region.filter(ImageFilter.GaussianBlur(5)))
    contrast = strokes.point(lambda value: 255 - min(255, value * 8))
    ImageOps.expand(contrast, ROW_MARGIN, fill=255).save(path)
    words = []
    scan_printing_footer._lines(path, positions=words)
    return _number_row(words)


def rectified_code(photo, corners, number):
    """Read code and language directly below an independently located modern collector number."""
    if not corners or scan._powershell():  # This reader needs Tesseract word positions.
        return {}
    try:
        from PIL import Image, ImageOps

        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as source, TemporaryDirectory() as tmp:
            # Keep perspective and type size consistent across handheld poses. The
            # left quarter contains the two modern collector rows before the artist.
            matrix = scan_frame.panel_transform(corners, source.size, 800, 1117, 12, 1016)
            if matrix is None:
                return {}
            panel = source.convert("L").transform((224, 101), Image.Transform.PERSPECTIVE, matrix,
                                                   Image.Resampling.BICUBIC)
            path = Path(tmp) / "row.png"
            row = _locate_number(panel, path)
            if not row or scan._number(row[1][0]) != number:
                return {}
            _, x, y, _, h = row[0]
            x, y = x - ROW_MARGIN, y - ROW_MARGIN
            box = tuple(round(n) for n in (x - .4 * h, y + 1.23 * h, x + 7.2 * h, y + 3.05 * h))
            if min(box[:2]) < 0 or box[2] > panel.width or box[3] > panel.height:
                return {}
            # Use the unsharpened pixels for the text. A noisy separator can still
            # separate two readable words but supplies no physical finish evidence.
            line = ImageOps.autocontrast(ImageOps.invert(panel.crop(box)), cutoff=2)
            line = line.resize((round(line.width * 17 / line.height), 17), Image.Resampling.LANCZOS)
            ImageOps.expand(line, 18, fill=255).save(path)
            lines = scan_printing_footer._lines(path, single_line=True)
    except (ImportError, OSError, ValueError, scan.OcrUnavailable):
        return {}
    if len(lines) != 1:
        return {}
    words = "".join(ch if ch.isalnum() else " " for ch in lines[0]).upper().split()
    if len(words) == 2 and words[1] in scan.LANGUAGES:
        return {"set": words[0].lower(), "language": scan.LANGUAGES[words[1]]}
    return {}


def compact_code(photo, corners, number):
    """Read the two collector rows at normal text size and under local contrast.

    Require both views to repeat the physical number and agree on the set. Small
    punctuation is sensitive to resampling, so neither view supplies a finish.
    """
    try:
        from PIL import Image, ImageChops, ImageFilter, ImageOps

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "panel.png"
            if not scan_printing_footer._write_panel(photo, corners, path):
                return {}
            with Image.open(path) as panel:
                # Omit the white OCR margin and the right-hand artist credit.
                rows = panel.crop((12, 12, int(panel.width * .62), panel.height - 12))
            reads = []
            for width, local_contrast in ((350, False), (300, True)):
                view = rows.resize((width, round(rows.height * width / rows.width)), Image.Resampling.LANCZOS)
                if local_contrast:
                    strokes = ImageChops.subtract(view.filter(ImageFilter.GaussianBlur(4)), view)
                    view = ImageOps.invert(ImageOps.autocontrast(strokes, cutoff=1))
                else:
                    view = ImageOps.autocontrast(view, cutoff=2)
                ImageOps.expand(view, 12, fill=255).save(path)
                read = scan.read_lines(scan_printing_footer._lines(path))
                if not read.get("set_near_number") or read["numbers"] != [number]:
                    return {}
                reads.append(read)
    except (ImportError, OSError, ValueError, scan.OcrUnavailable):
        return {}
    first, second = reads
    if first["sets"] != second["sets"]:
        return {}
    result = {"set": first["sets"][0].lower()}
    if first["language"] == second["language"]:
        result["language"] = first["language"]
    else:
        result["language_conflict"] = True
    return result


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
        from PIL import Image, ImageOps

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
            path = Path(tmp) / "collector.png"
            row = _locate_number(small, path)
            if not row:
                return {}
            (_, x, y, _, h), (word, nx, ny, nw, nh) = row
            number = scan._number(word)
            x, y, nx, ny = (value - ROW_MARGIN for value in (x, y, nx, ny))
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
            codes = {word.upper() for key, p in paper.items()
                     for word in (scan_set_model.footer_identity(key, registry)[0] if p and "set" in p else (key[0],))}
            observed = scan.read_footer(scan_printing_footer._lines(path, single_line=True), codes)
    except (ImportError, OSError, ValueError, scan.OcrUnavailable):
        return {}
    if len(observed["sets"]) != 1 or not observed["language"]:
        return {}
    fields = {"set": observed["sets"][0].lower(), "number": number, "language": observed["language"]}
    return fields if any(scan_printing_review._matches_footer(key, fields, registry) for key in paper) else {}
