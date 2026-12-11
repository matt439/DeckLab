"""Read collector text on a straightened card for on-demand printing suggestions."""
import re
from bisect import bisect_left
from io import BytesIO
from itertools import accumulate, groupby
from pathlib import Path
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
    suffixes = {word for word, tag in scan.LANGUAGES.items() if tag == language}
    if not suffixes:
        return None
    def matches_code(word):
        return word == code or (fuzzy_code and len(word) == len(code) and sum(a != b for a, b in zip(word, code)) <= 1)

    boxes = []
    for index, (word, x, y, w, h) in enumerate(positions):
        letters = "".join(ch for ch in word.upper() if ch.isalnum())
        if len(letters) > 2 and matches_code(letters[:-2]) and letters[-2:] in suffixes:
            boxes.append((x, y, x + w, y + h))
        elif matches_code(letters):
            for tail, tx, ty, tw, th in positions[index + 1:index + 3]:
                end = "".join(ch for ch in tail.upper() if ch.isalnum())
                if ((end in suffixes or (fuzzy_code and len(end) == 2 and end.isalpha() and .65 * h <= th <= 1.35 * h))
                        and x + w <= tx <= x + w + 3 * h and abs(y - ty) < h / 3):
                    boxes.append((x, min(y, ty), tx + tw, max(y + h, ty + th)))
    if len(boxes) != 1:
        return None
    left, top, right, bottom = boxes[0]
    height = bottom - top
    if not (0 <= left <= 250 and 18 <= height <= 60 and 3 * height <= right - left <= 9 * height):
        return None
    return boxes[0]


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


def _centered_dot(path, positions, code, language, *, fuzzy_code=False):
    """Check the glyph on the original panel between the observed set and language."""
    from PIL import Image, ImageChops, ImageDraw

    box = _language_box(positions, code, language, fuzzy_code=fuzzy_code)
    if box is None:
        return False
    left, top, right, bottom = box
    height = bottom - top
    with Image.open(path) as image, image.crop((left - 3, top - 3, right + 3, bottom + 3)) as row:
        # A faint or blurred star can resemble a round center at one threshold.
        # Require a small, compact disc surrounded by full-height capitals at both ink levels.
        # Measure the ink and stock on this row. Fixed thresholds can erase
        # parts of a legible letter under sleeve reflections.
        histogram = list(accumulate(row.histogram()))
        pixels = row.width * row.height
        dark, light = bisect_left(histogram, .05 * pixels), bisect_left(histogram, .80 * pixels)
        if light - dark < 75:
            return False
        core_width = 0
        for fraction in (.30, .60):
            level = dark + fraction * (light - dark)
            ink = row.point(lambda value: 255 if value < level else 0)
            runs = []
            for occupied, group in groupby(enumerate(ink.getprojection()[0]), key=lambda item: bool(item[1])):
                if occupied:
                    columns = list(group)
                    runs.append((columns[0][0], columns[-1][0] + 1))
            if len(runs) != len(code) + 3:
                return False
            glyphs = [ink.crop((lo, 0, hi, row.height)) for lo, hi in runs]
            centers = []
            for i, glyph in enumerate(glyphs):
                _, first, _, last = glyph.getbbox()
                size = last - first
                if i == len(code):
                    mid = (first + last) / 2
                    if not (.23 * height <= size <= .48 * height and .77 <= glyph.width / size <= 1.28):
                        return False
                    shape = glyph.crop(glyph.getbbox())
                    ellipse = Image.new("L", shape.size)
                    ImageDraw.Draw(ellipse).ellipse((0, 0, shape.width - 1, shape.height - 1), fill=255)
                    common = ImageChops.darker(shape, ellipse).histogram()[255]
                    union = ImageChops.lighter(shape, ellipse).histogram()[255]
                    if common < .83 * union or (core_width and glyph.width > 1.5 * core_width):
                        return False
                    core_width = glyph.width
                else:
                    if not (.68 * height <= size <= 1.2 * height):
                        return False
                    centers.append((first + last) / 2)
            if any(abs(m - mid) > .16 * height for m in (centers[len(code)-1], centers[len(code)])):
                return False
    return True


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


def _merge_fields(first, second, codes, registry):
    for key in ("number", "set"):
        if key in first and key in second and first[key] != second[key]:
            # One OCR pass can confuse O and D (or another common pair).
            # Require an independent literal reading from the catalogue and
            # agreement on any collector number; never generate a set by substitution.
            if (key == "set" and (first[key].upper() in codes) != (second[key].upper() in codes)
                    and second[key] in scan._set_variants(first[key])):
                known, other = (first[key], second[key]) if first[key].upper() in codes else (second[key], first[key])
                if scan.known_set_code(other, registry):
                    return None
                second[key] = known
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
                return disputed
            code = first.get("set", "").upper()
            adjacent = first.pop("set_near_number", False)
            asterisk = first.pop("foil_asterisk", False)
            if (positions and include_marks and code and first.get("language") and (adjacent or "number" not in first)
                    and not first.get("nonfoil") and not first.get("foil_conflict")):
                observed_dot = _centered_dot(path, positions, code, first["language"])
            if (first_pass_only and expected_code and positions and include_marks and not observed_dot
                    and not first.get("nonfoil") and not first.get("foil") and not first.get("foil_conflict")):
                target = expected_code.upper()
                if code != target and code not in codes:
                    for lang in ((first["language"],) if first.get("language") else ("en",)):
                        if not _centered_dot(path, positions, target, lang, fuzzy_code=True):
                            continue
                        opt_lines = _optional_collector_lines(photo, corners)
                        opt = _fields(opt_lines, codes, True) if opt_lines else {}
                        if opt is None or ("number" in opt and "number" in first and opt["number"] != first["number"]):
                            break
                        if "set" in opt and opt["set"] != target.lower() and target.lower() not in scan._set_variants(opt["set"]):
                            break
                        if opt.get("language") and opt["language"] != lang:
                            break
                        first.update(set=target.lower(), language=lang, nonfoil=True, pixel_dot=True,
                                     finish_mark_near_number=True)
                        if "number" in opt and "number" not in first:
                            first["number"] = opt["number"]
                        code, observed_dot = target, True
                        break
            if code not in codes:
                conflicting_star = first.get("foil") and not asterisk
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
            if not first_pass_only and (code not in codes or "number" not in first):
                if opt_lines := _optional_collector_lines(photo, corners):
                    opt = _fields(opt_lines, codes, include_marks)
                    if opt is None:
                        return disputed
                    for mark in ("foil", "nonfoil", "foil_conflict", "finish_mark_near_number", "finish_confirmed"):
                        opt.pop(mark, None)
                    if opt:
                        merged = _merge_fields(first, opt, codes, registry)
                        if merged is None:
                            return disputed
                        first = merged
                        code = first.get("set", "").upper()
            if first_pass_only or (code in codes and "number" in first):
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
    second.pop("foil", None)
    second.pop("nonfoil", None)
    second.pop("foil_conflict", None)
    second.pop("finish_mark_near_number", None)
    second.pop("finish_confirmed", None)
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
