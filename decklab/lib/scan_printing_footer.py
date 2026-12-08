"""Read collector text on a straightened card for on-demand printing suggestions."""
from io import BytesIO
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


def _fields(lines, codes, include_marks):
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
        for mark in ("foil", "nonfoil", "language_conflict", "foil_conflict"):
            if read.get(mark):
                fields[mark] = True
    return fields


def _isolated_panel(source, output):
    from PIL import Image, ImageFilter, ImageOps

    # Isolate the number, code and language from the artist credit, bringing
    # out the fine edges in small letters blurred by the phone camera.
    try:
        with Image.open(source) as panel, panel.crop((0, 0, 12 + round(.24 * CARD_WIDTH), panel.height)) as crop, \
                crop.filter(ImageFilter.UnsharpMask(radius=2, percent=175, threshold=2)) as sharpened, \
                ImageOps.expand(sharpened, 8, fill=255) as sheet:
            sheet.save(output, "PNG")
        return True
    except (OSError, ValueError):
        return False


def _code_line(source, output, code, positions):
    """Isolate Tesseract's unrecognized code and its adjacent language at normal type size."""
    from PIL import Image, ImageOps

    words = [(x, y, w, h) for word, x, y, w, h in positions if word.upper() == code]
    if not code or len(words) != 1:
        return False
    x, y, w, h = words[0]
    if not (0 <= x <= 250 and 0 <= y <= 220 and 6 <= w <= 220 and 6 <= h <= 60):
        return False
    with Image.open(source) as panel:
        margin = round(.77 * h)
        box = (max(0, x - margin), max(0, y - margin),
               min(panel.width, x + 3*w + margin), min(panel.height, y + h + margin))
        with panel.crop(box) as line:
            # OCR has already located the capitals. Aim for a 16-pixel cap
            # height so small holes in curved letters survive segmentation.
            # At typical panel sizes, halve directly. Subpixel resampling of
            # capitals which already span about 32px can erase their hairlines.
            scale = .5 if 24 <= h <= 36 else 16 / h
            size = tuple(max(1, int(side * scale)) for side in line.size)
            with line.resize(size, Image.Resampling.LANCZOS) as sized, ImageOps.expand(sized, 30, fill=255) as sheet:
                sheet.save(output, "PNG")
    return True


def evidence(photo, printings, corners, *, registry=None, include_marks=False, first_pass_only=False):
    """Unambiguous text on the panel. Automatic capture also needs to know about conflicting reads."""
    if corners is None or not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}
    first = {}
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
            first = _fields(_lines(path, positions=positions), codes, include_marks)
            if first is None:
                return disputed
            code = first.get("set", "").upper()
            if code not in codes:
                first.pop("foil", None)
                first.pop("nonfoil", None)
            if first_pass_only or (code in codes and "number" in first):
                return first
            isolated = path.with_name("code-and-language.png")
            single = code not in codes and _code_line(path, isolated, code, positions)
            if not single and not _isolated_panel(path, isolated):
                return first
            second = _fields(_lines(isolated, single_line=single), codes, include_marks)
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
        first["foil_conflict"] = True
    second.pop("foil", None)
    second.pop("nonfoil", None)
    second.pop("foil_conflict", None)
    for key in ("number", "set"):
        if key in first and key in second and first[key] != second[key]:
            # One OCR pass can confuse O and D (or another common pair).
            # Require an independent literal reading from the catalogue and
            # agreement on any collector number; never generate a set by substitution.
            if (key == "set" and (first[key].upper() in codes) != (second[key].upper() in codes)
                    and second[key] in scan._set_variants(first[key])):
                known, other = (first[key], second[key]) if first[key].upper() in codes else (second[key], first[key])
                if scan.known_set_code(other, registry):
                    return disputed
                second[key] = known
            else:
                return disputed
    merged = first | second
    if (merged.get("language_conflict") or ("language" in first and "language" in second
                                            and first["language"] != second["language"])):
        merged.pop("language", None)
        merged["language_conflict"] = True
    return merged
