"""Read collector text on a straightened card for on-demand printing suggestions."""
import math
import re
from bisect import bisect_left
from io import BytesIO
from itertools import accumulate, groupby
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from decklab.lib import scan, scan_frame, scan_set_model
from decklab.lib.accessory_fetch import MAX_IMAGE

OCR_SECONDS = 3
CARD_WIDTH = 1700


def _write_panel(photo, corners, path):
    """Sample the lower-left collector panel directly from the original camera pixels."""
    try:
        from PIL import Image, ImageOps, ImageStat
    except (ImportError, OSError):
        return False
    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as source:
            if min(source.size) < 64 or max(source.size) > 4000:
                return False
            # Use the same region as the focused collector OCR. Only this small
            # rectangle is resampled; the input skips the recognition thumbnail.
            width, height = CARD_WIDTH, 2375
            left, top = round(width * .015), round(height * .907)
            matrix = scan_frame.panel_transform(corners, source.size, width, height, left, top)
            if matrix is None:
                return False
            size = (round(width * .53), height - top)
            with source.convert("L") as grey, grey.transform(size, Image.Transform.PERSPECTIVE, matrix,
                                                            Image.Resampling.BICUBIC) as panel, \
                    ImageOps.autocontrast(panel) as contrast:
                if ImageStat.Stat(contrast).median[0] < 128:
                    with ImageOps.invert(contrast) as inverted:
                        contrast.paste(inverted)
                with ImageOps.expand(contrast, border=12, fill=255) as sheet:
                    sheet.save(path, "PNG", compress_level=1)
        return True
    except (Image.DecompressionBombError, OSError, ArithmeticError, SyntaxError, TypeError, ValueError):
        return False


def _lines(path, *, positions=None, single_line=False):
    if scan._powershell():
        return scan.windows_ocr(path, timeout=OCR_SECONDS)
    executable = scan._tesseract()
    if not executable:
        return []
    mode = ("stdout", "-l", "eng", "--psm", "7", "tsv") if single_line else scan.TESSERACT_FALLBACK
    tsv = scan._run([executable, str(path), *mode],
                    env=scan._tesseract_env(), explain=scan._tesseract_error,
                    memory_limit=scan.TESSERACT_MEMORY, timeout=OCR_SECONDS)
    return scan._tsv_lines(tsv, min_conf=0, positions=positions)


def _codes(printings, registry):
    codes = set()
    for p in printings:
        if "collector_number" in p:
            words, _ = scan_set_model.footer_identity((p["set"], p["collector_number"]), registry)
        else:
            words = (p["set"],)  # the set-only scanner supplies its verified literal vocabulary directly
        codes.update(word.upper() for word in words)
    return codes


def _fields(lines, codes, include_marks, *, locate_separator=False):
    read = scan.read_footer([line[:200] for line in lines[:60]], codes)
    if len(read["numbers"]) > 1 or len(read["sets"]) > 1:
        return None
    fields = {}
    if read["sets"]:
        fields["set"] = read["sets"][0].lower()
    if read["numbers"]:
        fields["number"] = read["numbers"][0]
    if fields and include_marks:
        if read["language"]:
            fields["language"] = read["language"]
        for mark in ("foil", "nonfoil", "language_conflict", "foil_conflict", "finish_mark_near_number", "finish_confirmed"):
            if read.get(mark):
                fields[mark] = True
        if locate_separator and read.get("set_near_number"):
            fields["set_near_number"] = True
            if read.get("foil_asterisk"):
                fields["foil_asterisk"] = True
    return fields


def _language_box(positions, code, language, *, fuzzy_code=False):
    # OCR may merge the line, split it around the mark, or omit the separator.
    # Match both ends of the actual OCR line before inspecting any pixels.
    if not code:
        return None
    suffixes = {word for word, tag in scan.LANGUAGES.items() if tag == language}
    if not suffixes:
        return None

    def matches_code(word):
        return word == code or (fuzzy_code and len(word) == len(code) and sum(a != b for a, b in zip(word, code)) <= 1)

    def matches_code_with_sep(word):
        return matches_code(word) or (fuzzy_code and len(word) == len(code) + 1 and matches_code(word[:-1]))

    boxes = []
    for index, (word, x, y, w, h) in enumerate(positions):
        letters = "".join(ch for ch in word.upper() if ch.isalnum())
        if len(letters) > 2 and matches_code_with_sep(letters[:-2]) and letters[-2:] in suffixes:
            boxes.append(((x, y, x + w, y + h), h))
        elif matches_code_with_sep(letters):
            for tail, tx, ty, tw, th in positions[index + 1:index + 3]:
                end = "".join(ch for ch in tail.upper() if ch.isalnum())
                end_ok = (end in suffixes or (fuzzy_code and .65 * h <= th <= 1.35 * h and (
                    (len(end) == 2 and end.isalpha()) or (len(end) == 3 and end[-2:] in suffixes))))
                if (end_ok and x + w <= tx <= x + w + 3 * h
                        and abs((y + h / 2) - (ty + th / 2)) <= .45 * max(h, th)):
                    boxes.append(((x, min(y, ty), tx + tw, max(y + h, ty + th)), max(h, th)))
    if len(boxes) != 1:
        return None
    (left, top, right, bottom), line_h = boxes[0]
    if not (0 <= left <= 250 and 18 <= line_h <= 60 and 3 * line_h <= right - left <= 9 * line_h):
        return None
    return (left, top, right, bottom)


def _fraction_above_language(positions, code, language):
    """Read an older number/total and rarity directly above the set/language pair."""
    box = _language_box(positions, code, language)
    if not box:
        return None
    left, top, _, bottom = box
    height = bottom - top
    numbers = []
    for word, x, y, w, h in positions:
        fraction = re.fullmatch(r"(\d{1,4})([a-z]?)/\d{3,4}", word, re.I)
        if (not fraction or abs(x - left) > .55 * height or not .65 * height <= h <= 1.5 * height
                or not 0 <= top - (y + h) <= height):
            continue
        if any(r.upper() in scan._RARITY_MARKS and 0 <= rx - (x + w) <= 1.5 * h
               and abs(ry - y) <= .35 * h and .65 * h <= rh <= 1.35 * h
               for r, rx, ry, _, rh in positions):
            numbers.append((fraction[1].lstrip("0") or "0") + fraction[2].lower())
    return numbers[0] if len(numbers) == 1 else None


def _hull_solidity(shape):
    from PIL import Image, ImageDraw

    w, h = shape.size
    pts = [(x, y) for y in range(h) for x in range(w) if shape.getpixel((x, y))]
    if len(pts) < 4:
        return 0.0

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    pts = sorted(set(pts))
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    if len(hull) < 3:
        return 0.0
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(hull, fill=255)
    hull_area = mask.histogram()[255]
    return shape.histogram()[255] / hull_area if hull_area else 0.0


def _dot_metrics(shape):
    w, h = shape.size
    if min(w, h) < 8 or not (.58 <= w / h <= 1.60):
        return None
    pts = [(x + .5, y + .5) for y in range(h) for x in range(w) if shape.getpixel((x, y))]
    n = len(pts)
    if n < 45:
        return None
    mx = sum(x for x, _ in pts) / n
    my = sum(y for _, y in pts) / n
    cxx = sum((x - mx) ** 2 for x, _ in pts) / n + 1 / 12
    cyy = sum((y - my) ** 2 for _, y in pts) / n + 1 / 12
    cxy = sum((x - mx) * (y - my) for x, y in pts) / n
    tr = cxx + cyy
    disc = math.sqrt(max(0.0, (cxx - cyy) ** 2 + 4 * cxy * cxy))
    a = 2.0 * math.sqrt(max(1e-6, (tr + disc) / 2))
    b = 2.0 * math.sqrt(max(1e-6, (tr - disc) / 2))
    if a / b > 1.85:
        return None
    theta = .5 * math.atan2(2 * cxy, cxx - cyy)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    common = union = edges = 0
    boundary = []
    for y in range(h):
        for x in range(w):
            inked = bool(shape.getpixel((x, y)))
            dx, dy = (x + .5) - mx, (y + .5) - my
            u = dx * cos_t + dy * sin_t
            v = -dx * sin_t + dy * cos_t
            in_ellipse = (u / a) ** 2 + (v / b) ** 2 <= 1.0
            if inked and in_ellipse:
                common += 1
            if inked or in_ellipse:
                union += 1
            if inked:
                is_edge = False
                for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + ox, y + oy
                    if not (0 <= nx < w and 0 <= ny < h) or not shape.getpixel((nx, ny)):
                        edges += 1
                        is_edge = True
                if is_edge:
                    boundary.append((math.atan2(v, u), math.hypot(u / a, v / b)))
    iou = common / union if union else 0.0
    solidity = _hull_solidity(shape)
    circ = (64 * n) / (math.pi * edges * edges) if edges else 0.0
    star5 = 0.0
    if boundary:
        mean_r = sum(r for _, r in boundary) / len(boundary)
        if mean_r:
            c5 = sum((r - mean_r) * math.cos(5 * phi) for phi, r in boundary)
            s5 = sum((r - mean_r) * math.sin(5 * phi) for phi, r in boundary)
            star5 = math.hypot(c5, s5) / (len(boundary) * mean_r)
    cx0, cy0 = w // 3, h // 3
    cx1, cy1 = max(cx0 + 1, 2 * w // 3), max(cy0 + 1, 2 * h // 3)
    center = shape.crop((cx0, cy0, cx1, cy1))
    center_fill = center.histogram()[255] / ((cx1 - cx0) * (cy1 - cy0))
    return {"iou": iou, "solidity": solidity, "circ": circ, "star5": star5, "center": center_fill}


def _is_compact_dot(shape, *, metrics=None):
    m = _dot_metrics(shape) if metrics is None else metrics
    return bool(m and m["iou"] >= .85 and m["solidity"] >= .88 and m["circ"] >= .72
                and m["star5"] <= .048 and m["center"] >= .7)


def _reject_dark_shape(metrics):
    """At dark thresholds (frac <= 0.35), abort only on star/non-dot geometry, not a Manhattan circ dip."""
    if metrics is None:
        return True
    return (metrics["iou"] < .85 or metrics["solidity"] < .92
            or metrics["star5"] > .045 or metrics["center"] < .7)


def _centered_dot(path, positions, code, language, *, fuzzy_code=False, box=None):
    """Check the glyph on the original panel between the observed set and language."""
    from PIL import Image

    if box is None:
        box = _language_box(positions, code, language, fuzzy_code=fuzzy_code)
    if box is None:
        return False
    left, top, right, bottom = box
    with Image.open(path) as image:
        crop_box = (max(0, left - 3), max(0, top - 3), min(image.width, right + 3), min(image.height, bottom + 3))
        if crop_box[2] <= crop_box[0] or crop_box[3] <= crop_box[1]:
            return False
        with image.crop(crop_box) as row:
            # Measure the ink and stock on this row. Fixed thresholds can erase
            # parts of a legible letter under sleeve reflections.
            histogram = list(accumulate(row.histogram()))
            pixels = row.width * row.height
            dark, light = bisect_left(histogram, .05 * pixels), bisect_left(histogram, .80 * pixels)
            if light - dark < 75:
                return False
            passing = []
            for fraction in (.30, .35, .45, .55, .60):
                level = dark + fraction * (light - dark)
                ink = row.point(lambda value: 255 if value < level else 0)
                runs = []
                for occupied, group in groupby(enumerate(ink.getprojection()[0]), key=lambda item: bool(item[1])):
                    if occupied:
                        columns = list(group)
                        lo, hi = columns[0][0], columns[-1][0] + 1
                        bbox = ink.crop((lo, 0, hi, row.height)).getbbox()
                        if bbox:
                            _, first, _, last = bbox
                            runs.append((lo, hi, first, last, last - first, (lo + hi) / 2, (first + last) / 2))
                if len(runs) < 3:
                    continue
                tall = [r for r in runs if r[4] >= .55 * max(item[4] for item in runs)]
                if len(tall) < 2:
                    continue
                letter_h = median(r[4] for r in tall)
                sep_candidates = [i for i, r in enumerate(runs)
                                  if 0 < i < len(runs) - 1 and r[4] < .62 * letter_h]
                if len(sep_candidates) != 1:
                    continue
                sep_idx = sep_candidates[0]
                left_runs, sep, right_runs = runs[:sep_idx], runs[sep_idx], runs[sep_idx + 1:]
                if not left_runs or not right_runs:
                    continue
                if any(not (.62 * letter_h <= r[4] <= 1.25 * letter_h) for r in (*left_runs, *right_runs)):
                    continue
                if left_runs[-1][1] - left_runs[0][0] < 1.5 * letter_h or right_runs[-1][1] - right_runs[0][0] < .8 * letter_h:
                    continue
                if sep[0] - left_runs[-1][1] < 1 or right_runs[0][0] - sep[1] < 1:
                    continue
                sep_size = sep[4]
                if not (.22 * letter_h <= sep_size <= .55 * letter_h):
                    continue
                lx, ly = left_runs[-1][5], left_runs[-1][6]
                rx, ry = right_runs[0][5], right_runs[0][6]
                expected_mid = ly + (ry - ly) * (sep[5] - lx) / (rx - lx) if rx > lx else (ly + ry) / 2
                if abs(sep[6] - expected_mid) > .16 * letter_h:
                    continue
                glyph = ink.crop((sep[0], sep[2], sep[1], sep[3]))
                metrics = _dot_metrics(glyph)
                if not _is_compact_dot(glyph, metrics=metrics):
                    if fraction <= .35 and min(glyph.size) >= 7 and _reject_dark_shape(metrics):
                        return False
                    continue
                passing.append((fraction, glyph.width))
            if len(passing) < 2:
                return False
            fracs = [f for f, _ in passing]
            widths = [w for _, w in passing]
            return (.45 in fracs and (.35 in fracs or .55 in fracs)
                    and (.60 not in fracs or .55 in fracs)
                    and max(widths) <= 1.5 * min(widths))


def _isolated_panel(source, output):
    from PIL import Image, ImageFilter, ImageOps, ImageStat

    # Isolate the number, code and language from the artist credit, bringing
    # out the fine edges in small letters blurred by the phone camera.
    try:
        with Image.open(source) as panel, panel.crop((0, 0, 12 + round(.24 * CARD_WIDTH), panel.height)) as crop:
            # Trim an inverted bright text box at the top so contrast stretching
            # focuses on the low-contrast collector lettering on foil cards.
            inner = crop.crop((12, 12, crop.width, max(13, crop.height - 12)))
            if inner.height >= 40:
                top_band = inner.crop((0, 0, inner.width, round(inner.height * .26)))
                bot_band = inner.crop((0, round(inner.height * .32), inner.width, inner.height))
                if ImageStat.Stat(top_band).median[0] < 95 and ImageStat.Stat(bot_band).median[0] > 155:
                    for y in range(round(inner.height * .38)):
                        row = inner.crop((0, y, inner.width, y + 1))
                        if ImageStat.Stat(row).median[0] >= 120:
                            inner = inner.crop((0, max(0, y - 4), inner.width, inner.height))
                            break
            contrasted = ImageOps.autocontrast(inner, cutoff=1)
            with contrasted.filter(ImageFilter.UnsharpMask(radius=2, percent=175, threshold=2)) as sharpened, \
                    ImageOps.expand(sharpened, 8, fill=255) as sheet:
                sheet.save(output, "PNG")
        return True
    except (OSError, ValueError):
        return False


def _code_line(source, output, code, positions, language=None):
    """Isolate Tesseract's unrecognized code and its adjacent language at normal type size."""
    from PIL import Image, ImageOps

    words = [(x, y, w, h) for word, x, y, w, h in positions if word.upper() == code]
    pair = _language_box(positions, code, language)
    if not code or (not pair and len(words) != 1):
        return False
    if pair:
        x, y, right, bottom = pair
        w, h = right - x, bottom - y
    else:
        x, y, w, h = words[0]
    if not (0 <= x <= 250 and 0 <= y <= 220 and 6 <= w <= 220 and 6 <= h <= 60):
        return False
    with Image.open(source) as panel:
        margin = round((.45 if pair else .77) * h)
        box = (max(0, x - margin), max(0, y - margin),
               min(panel.width, x + (w if pair else 3*w) + margin), min(panel.height, y + h + margin))
        with panel.crop(box) as line:
            # OCR has already located the capitals. Aim for a 16-pixel cap
            # height so small holes in curved letters survive segmentation.
            # At typical panel sizes, halve directly. Subpixel resampling of
            # capitals which already span about 32px can erase their hairlines.
            scale = .5 if not pair and 24 <= h <= 36 else 16 / h
            size = tuple(max(1, int(side * scale)) for side in line.size)
            with line.resize(size, Image.Resampling.LANCZOS) as sized, ImageOps.expand(sized, 30, fill=255) as sheet:
                sheet.save(output, "PNG")
    return True


def _optional_collector_lines(photo, corners):
    from . import scan_collector_line

    return scan_collector_line._optional_lines(photo, corners)


_DEFAULT_OPTIONAL_LINES = _optional_collector_lines


def _optional_collector_fields(photo, corners):
    from . import scan_collector_line

    helper = getattr(scan_collector_line, "optional_fields", None)
    if helper is None:
        return {}
    return helper(photo, corners) or {}


def _paddle_language_box(photo, corners, panel_path, target_code, language, opt_fields):
    from PIL import Image

    code_field = (opt_fields.get("fields") or {}).get("code") or {}
    quad = code_field.get("source_quad")
    if not quad or len(quad) != 4:
        return None
    suffixes = {word for word, tag in scan.LANGUAGES.items() if tag == language}
    text = "".join(ch for ch in scan._clean(code_field.get("text", "")).upper() if ch.isalnum())
    if len(text) <= 2 or text[-2:] not in suffixes:
        return None
    prefix = text[:-2]
    matches = (prefix == target_code or (len(prefix) == len(target_code) and sum(a != b for a, b in zip(prefix, target_code)) <= 1)
               or (len(prefix) == len(target_code) + 1 and (
                   prefix[:-1] == target_code or sum(a != b for a, b in zip(prefix[:-1], target_code)) <= 1)))
    if not matches:
        return None
    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as src:
            src_size = src.size
        with Image.open(panel_path) as panel_img:
            panel_w, panel_h = panel_img.size
    except (OSError, ValueError):
        return None
    width, height = CARD_WIDTH, 2375
    matrix = scan_frame.panel_transform(corners, src_size, width, height, round(width * .015), round(height * .907))
    if matrix is None:
        return None
    a, b, c, d, e, f, g, h = matrix
    inv = (e - f * h, c * h - b, b * f - c * e,
           f * g - d, a - c * g, c * d - a * f,
           d * h - e * g, b * g - a * h, a * e - b * d)
    pts = []
    for px, py in quad:
        denom = inv[6] * px + inv[7] * py + inv[8]
        if abs(denom) < 1e-9:
            return None
        pts.append(((inv[0] * px + inv[1] * py + inv[2]) / denom + 12,
                    (inv[3] * px + inv[4] * py + inv[5]) / denom + 12))
    left = max(0, math.floor(min(x for x, _ in pts)))
    top = max(0, math.floor(min(y for _, y in pts)))
    right = min(panel_w, math.ceil(max(x for x, _ in pts)))
    bottom = min(panel_h, math.ceil(max(y for _, y in pts)))
    box_h = bottom - top
    if not (0 <= left <= 250 and 18 <= box_h <= 65 and 3 * box_h <= right - left <= 10 * box_h):
        return None
    return (left, top, right, bottom)


def _strip_marks(fields):
    for mark in ("foil", "nonfoil", "foil_conflict", "finish_mark_near_number", "finish_confirmed"):
        fields.pop(mark, None)
    return fields


def _attested_printing(fields, printings, registry):
    if not fields or "set" not in fields or "number" not in fields:
        return False
    from . import scan_printing_review

    code = fields["set"]
    candidates = [code]
    if not scan.known_set_code(code, registry):
        candidates.extend(v for v in scan._set_variants(code)[1:])
    for p in printings:
        key = p["set"], p["collector_number"]
        if any(scan_printing_review._matches_footer(key, {"set": c, "number": fields["number"]}, registry)
               for c in candidates):
            return True
    return False


def _merge_fields(first, second, codes, registry):
    for key in ("number", "set"):
        if key in first and key in second and first[key] != second[key]:
            # One OCR pass can confuse O and D (or another common pair).
            # Require an independent literal reading from the catalogue and
            # agreement on any collector number; never generate a set by substitution.
            if key == "set" and (first[key].upper() in codes) != (second[key].upper() in codes):
                known, other = (first[key], second[key]) if first[key].upper() in codes else (second[key], first[key])
                one_char = len(known) == len(other) and sum(a != b for a, b in zip(known, other)) == 1
                if (second[key] in scan._set_variants(first[key]) or one_char) and not scan.known_set_code(other, registry):
                    merged = dict(first, **second)
                    merged[key] = known
                    second = merged
                else:
                    return None
            elif key == "set" and first[key].upper() not in codes and second[key].upper() not in codes:
                short, long = sorted((first[key], second[key]), key=len)
                if (len(short) == 3 and len(long) == 4 and long[:3] == short
                        and long[3].lower() in frozenset("axe4*+s5")
                        and not scan.known_set_code(short, registry)
                        and not scan.known_set_code(long, registry)
                        and any(v.upper() in codes for v in scan._set_variants(short)[1:])):
                    merged = dict(first, **second)
                    merged[key] = short
                    second = merged
                else:
                    return None
            else:
                return None
    merged = first | second
    if (merged.get("language_conflict") or ("language" in first and "language" in second
                                            and first["language"] != second["language"])):
        merged.pop("language", None)
        merged["language_conflict"] = True
    return merged


def evidence(photo, printings, corners, *, registry=None, include_marks=False, first_pass_only=False, expected_code=None):
    """Unambiguous text on the panel. Automatic capture also needs to know about conflicting reads."""
    if corners is None or not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}
    first = {}
    observed_dot = False
    corrected_pair = conflicting_star = False
    disputed = {"conflict": True} if include_marks else {}
    printings = list(printings)
    full_printings = bool(printings) and all("collector_number" in p for p in printings)
    opt_fields = None

    def get_opt_fields():
        nonlocal opt_fields
        if opt_fields is None:
            opt_fields = _optional_collector_fields(photo, corners)
        return opt_fields

    def get_opt_lines():
        if _optional_collector_lines is not _DEFAULT_OPTIONAL_LINES:
            return _optional_collector_lines(photo, corners)
        return get_opt_fields().get("lines") or []

    try:
        with TemporaryDirectory(prefix="decklab-collector-") as folder:
            path = Path(folder) / "panel.png"
            if not _write_panel(photo, corners, path):
                return {}
            if registry is None:
                registry = scan_set_model.catalogue()
            codes = _codes(printings, registry)
            positions = []
            lines = _lines(path, positions=positions)
            first = _fields(lines, codes, include_marks, locate_separator=bool(positions))
            if first is None:
                if not first_pass_only and full_printings:
                    if opt_lines := get_opt_lines():
                        opt = _fields(opt_lines, codes, include_marks)
                        if opt:
                            _strip_marks(opt)
                            if _attested_printing(opt, printings, registry):
                                return opt
                return disputed
            code = first.get("set", "").upper()
            adjacent = first.pop("set_near_number", False)
            asterisk = first.pop("foil_asterisk", False)
            if (positions and include_marks and code and first.get("language")
                    and (adjacent or "number" not in first)
                    and not first.get("nonfoil") and not first.get("foil_conflict")):
                observed_dot = _centered_dot(path, positions, code, first["language"])
            if (first_pass_only and expected_code and positions and include_marks
                    and not first.get("nonfoil") and (not first.get("foil") or asterisk)
                    and not first.get("foil_conflict")):
                target = expected_code.upper()
                if code in ("", target) or code not in codes:
                    for lang in ((first["language"],) if first.get("language") else ("en",)):
                        dot_ok = (observed_dot and first.get("language") == lang
                                  and (code == target or target.lower() in scan._set_variants(code.lower())))
                        if not dot_ok:
                            dot_ok = _centered_dot(path, positions, target, lang, fuzzy_code=True)
                        if not dot_ok:
                            box = _paddle_language_box(photo, corners, path, target, lang, get_opt_fields())
                            if box:
                                dot_ok = _centered_dot(path, positions, target, lang, fuzzy_code=True, box=box)
                        if not dot_ok:
                            continue
                        if code == target and first.get("language") == lang:
                            first.pop("foil", None)
                            first.update(nonfoil=True, pixel_dot=True)
                            if adjacent or "number" in first:
                                first["finish_mark_near_number"] = True
                            observed_dot = True
                            break
                        opt_lines = get_opt_lines()
                        opt = _fields(opt_lines, codes, True) if opt_lines else {}
                        if opt is None or ("number" in opt and "number" in first and opt["number"] != first["number"]):
                            break
                        if "set" in opt and opt["set"] != target.lower() and target.lower() not in scan._set_variants(opt["set"]):
                            break
                        if opt.get("language") and opt["language"] != lang:
                            break
                        first.pop("foil", None)
                        first.update(set=target.lower(), language=lang, nonfoil=True, pixel_dot=True)
                        if "number" in opt and "number" not in first:
                            first["number"] = opt["number"]
                        if "number" not in first and (number := _fraction_above_language(positions, target, lang)):
                            first["number"] = number
                        if "number" in first:
                            first["finish_mark_near_number"] = True
                        code, observed_dot = target, True
                        break
            conflicting_star = False
            if code not in codes:
                conflicting_star = bool(first.get("foil") and not asterisk)
                first.pop("foil", None)
                first.pop("nonfoil", None)
                first.pop("finish_mark_near_number", None)
                first.pop("finish_confirmed", None)
            elif observed_dot:
                if first.pop("foil", False) and not asterisk:
                    first.pop("finish_mark_near_number", None)
                    first.pop("finish_confirmed", None)
                    first["foil_conflict"] = True
                else:
                    # A dot needs a collector number alongside it and corroboration
                    # on another physical frame to establish a finish automatically.
                    first.update(nonfoil=True, pixel_dot=True)
                    if first_pass_only and "number" not in first and (
                            number := _fraction_above_language(positions, code, first["language"])):
                        first["number"] = number
                        adjacent = True
                    if adjacent:
                        first["finish_mark_near_number"] = True
            unattested = (not first_pass_only and full_printings and "set" in first and "number" in first
                          and not _attested_printing(first, printings, registry))
            was_partial = code not in codes or "number" not in first or (include_marks and not first.get("language"))
            if not first_pass_only and (was_partial or unattested or (full_printings and include_marks)):
                if opt_lines := get_opt_lines():
                    opt = _fields(opt_lines, codes, include_marks)
                    if opt is None:
                        return disputed
                    _strip_marks(opt)
                    if unattested and _attested_printing(opt, printings, registry):
                        return opt
                    if opt:
                        merged = _merge_fields(first, opt, codes, registry)
                        if merged is None:
                            return disputed
                        first = merged
                        code = first.get("set", "").upper()
                        unattested = (full_printings and "set" in first and "number" in first
                                      and not _attested_printing(first, printings, registry))
            if conflicting_star and observed_dot and code in codes:
                first["foil_conflict"] = True
            if (not first_pass_only and was_partial and positions and include_marks
                    and code in codes and "number" in first and first.get("language")
                    and not first.get("nonfoil") and (not first.get("foil") or asterisk)
                    and not first.get("foil_conflict") and not conflicting_star):
                dot_ok = observed_dot or _centered_dot(path, positions, code, first["language"], fuzzy_code=True)
                if not dot_ok:
                    box = _paddle_language_box(photo, corners, path, code, first["language"], get_opt_fields())
                    if box:
                        dot_ok = _centered_dot(path, positions, code, first["language"], fuzzy_code=True, box=box)
                if dot_ok:
                    first.pop("foil", None)
                    first.update(nonfoil=True, pixel_dot=True, finish_mark_near_number=True)
                    observed_dot = True
            if first_pass_only or (code in codes and "number" in first and not unattested):
                return first
            isolated = path.with_name("code-and-language.png")
            single = code not in codes and _code_line(path, isolated, code, positions, first.get("language"))
            if not single and not _isolated_panel(path, isolated):
                return first
            second = _fields(_lines(isolated, single_line=single), codes, include_marks)
            corrected_pair = (single and second is not None and second.get("set", "").upper() in codes
                              and second.get("language") == first.get("language") and not second.get("language_conflict"))
            if corrected_pair:
                conflicting_star = conflicting_star or second.get("foil") or second.get("foil_conflict")
            # Try the wider crop when the isolated word was unreadable or merely
            # repeated the first read. Keep any new evidence, including a competing code.
            if single and second is not None and second.items() <= first.items():
                if _isolated_panel(path, isolated):
                    second = _fields(_lines(isolated), codes, include_marks)
    except (scan.OcrUnavailable, OSError):
        return first or {}
    if second is None:
        return disputed
    # Sharpening a soft dot can make it look star-shaped. Only the original
    # panel can establish a treatment. A contrary read of the same mark
    # still leaves its treatment unresolved.
    if code in codes and second.get("set") == first.get("set") and scan.merged_finish_marks(first, second)["foil_conflict"]:
        first.pop("foil", None)
        first.pop("nonfoil", None)
        first.pop("finish_mark_near_number", None)
        first.pop("finish_confirmed", None)
        first["foil_conflict"] = True
    _strip_marks(second)
    merged = _merge_fields(first, second, codes, registry)
    if merged is None:
        return disputed
    if corrected_pair and observed_dot and adjacent:
        # The tightly cropped code/language pair corrected a letter, so the
        # separator measured on that same line belongs to the corrected footer.
        if conflicting_star:
            merged["foil_conflict"] = True
        else:
            merged.update(nonfoil=True, pixel_dot=True, finish_mark_near_number=True)
    return merged
