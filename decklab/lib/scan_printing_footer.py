"""Read collector text on a straightened card for on-demand printing suggestions."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from decklab.lib import scan, scan_printing_match
from decklab.lib.accessory_fetch import MAX_IMAGE

OCR_SECONDS = 3


def _write_panel(photo, corners, path):
    """Sample the lower-left collector panel directly from the original camera pixels."""
    try:
        import cv2 as cv
        import numpy as np
        from PIL import Image, ImageOps, ImageStat
    except (ImportError, OSError):
        return False
    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as source:
            if min(source.size) < 64 or max(source.size) > 4000:
                return False
            quad = scan_printing_match.source_quad(cv, np, corners, source.size)
            if quad is None:
                return False
            # Use the same region as the focused collector OCR. Only this small
            # rectangle is resampled; the input skips the recognition thumbnail.
            width, height = 1700, 2375
            left, top = round(width * .015), round(height * .907)
            dst = np.float32([(-left, -top), (width-left, -top),
                              (width-left, height-top), (-left, height-top)])
            matrix = cv.getPerspectiveTransform(quad, dst)
            size = (round(width * .53), height - top)
            with source.convert("L") as grey:
                region = cv.warpPerspective(np.asarray(grey), matrix, size, flags=cv.INTER_CUBIC)
        with Image.fromarray(region) as panel, ImageOps.autocontrast(panel) as contrast:
            if ImageStat.Stat(contrast).median[0] < 128:
                with ImageOps.invert(contrast) as inverted:
                    contrast.paste(inverted)
            with ImageOps.expand(contrast, border=12, fill=255) as sheet:
                sheet.save(path, "PNG", compress_level=1)
        return True
    except (Image.DecompressionBombError, OSError, OverflowError, SyntaxError, TypeError, ValueError, cv.error):
        return False


def _lines(path):
    if scan._powershell():
        return scan.windows_ocr(path, timeout=OCR_SECONDS)
    executable = scan._tesseract()
    if not executable:
        return []
    tsv = scan._run([executable, str(path), *scan.TESSERACT_FALLBACK],
                    env=scan._tesseract_env(), explain=scan._tesseract_error,
                    memory_limit=scan.TESSERACT_MEMORY, timeout=OCR_SECONDS)
    return scan._tsv_lines(tsv, min_conf=0)


def evidence(photo, printings, corners, *, registry=None):
    """Unambiguous fields observed on this card. A missing field stays unknown."""
    if corners is None or not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}
    try:
        with TemporaryDirectory(prefix="decklab-collector-") as folder:
            path = Path(folder) / "panel.png"
            if not _write_panel(photo, corners, path):
                return {}
            lines = _lines(path)
    except (scan.OcrUnavailable, OSError):
        return {}
    if not lines:
        return {}
    from . import scan_set_model
    if registry is None:
        registry = scan_set_model.catalogue()
    codes = set()
    for p in printings:
        if "collector_number" in p:
            words, _ = scan_set_model.footer_identity((p["set"], p["collector_number"]), registry)
        else:
            words = (p["set"],)  # the set-only scanner supplies its verified literal vocabulary directly
        codes.update(word.upper() for word in words)
    read = scan.read_footer([line[:200] for line in lines[:60]], codes)
    if len(read["numbers"]) > 1 or len(read["sets"]) > 1:
        return {}
    fields = {}
    if read["sets"]:
        fields["set"] = read["sets"][0].lower()
    if read["numbers"]:
        fields["number"] = read["numbers"][0]
    return fields
