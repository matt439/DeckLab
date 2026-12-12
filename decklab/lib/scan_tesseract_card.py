"""Read an upright Magic card's title and two collector-number layouts in one Tesseract run."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from decklab.lib import scan, scan_frame


def _region(image, bounds, fractions, width):
    from PIL import Image

    left, top, right, bottom = bounds
    x1, y1, x2, y2 = fractions
    box = (left + round((right - left) * x1), top + round((bottom - top) * y1),
           left + round((right - left) * x2), top + round((bottom - top) * y2))
    with image.crop(box) as crop, crop.convert("L") as grey:
        return grey.resize((width, round(crop.height * width / crop.width)), Image.Resampling.LANCZOS)


def _warp_region(grey, corners, box, width):
    from PIL import Image

    left, top, right, bottom = box
    matrix = scan_frame.panel_transform(corners, grey.size, 1000, 1395, left, top)
    if matrix is None:
        return None
    w, h = right - left, bottom - top
    with grey.transform((w, h), Image.Transform.PERSPECTIVE, matrix, Image.Resampling.BICUBIC) as warped:
        return warped.resize((width, round(h * width / w)), Image.Resampling.LANCZOS)


def _prepare_band(part, *, contrast=False):
    from PIL import ImageOps, ImageStat

    if contrast:
        with closing(part):
            part = ImageOps.autocontrast(part, cutoff=1)
    if ImageStat.Stat(part).median[0] < 132:
        with closing(ImageOps.invert(part)) as light:
            part.paste(light)
    return part


def _write_pages(path, output, card_bounds):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return False
    try:
        with Image.open(path, formats=("JPEG", "PNG")) as image:
            if not (220 <= image.width <= 4000 and 220 <= image.height <= 4000):
                return False
            corners = scan_frame.printed_corners(image, allow_clipped=True)
            title = footer = wide = None
            warped = False
            if corners:
                with image.convert("L") as grey:
                    title = _warp_region(grey, corners, (52, 58, 768, 150), 640)
                    footer = _warp_region(grey, corners, (25, 1288, 460, 1388), 680)
                    wide = _warp_region(grey, corners, (0, 1265, 1000, 1395), 1040)
                if title is None or footer is None or wide is None:
                    for part in (title, footer, wide):
                        if part is not None:
                            part.close()
                    title = footer = wide = None
                else:
                    warped = True
            if title is None:
                box = card_bounds(image)
                left, top, right, bottom = box
                if not .59 <= (right - left) / (bottom - top) <= .84:
                    return False
                # The table detector leaves a margin around the card. Tighten it for
                # the modern name and number panels; keep the full width for old frames.
                if box != (0, 0, image.width, image.height):
                    dx, dy = round(image.width * .02), round(image.height * .015)
                    left, top, right, bottom = left + dx, top + dy, right - dx, bottom - dy
                frame = (left, top, right, bottom)
                title = _region(image, frame, (.052, .038, .82, .114), 640)
                footer = _region(image, frame, (.035, .920, .46, .988), 680)
                wide = _region(image, box, (0, .91, 1, 1), 1040)
            try:
                footer = _prepare_band(footer, contrast=warped)
                wide = _prepare_band(wide, contrast=warped)
            except Exception:
                for part in (title, footer, wide):
                    part.close()
                raise
            with closing(title), closing(footer), closing(wide):
                # With separate pages, Tesseract's block mode never joins the
                # artist or copyright line to the title. White margins preserve
                # letters touching the edge of a crop.
                pages = [ImageOps.expand(part, border=12, fill=255) for part in (title, footer, wide)]
                try:
                    pages[0].save(output, format="TIFF", save_all=True, append_images=pages[1:])
                finally:
                    for page in pages:
                        page.close()
        return True
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        return False


def focused_lines(path, card_bounds):
    """Return focused text, or None when the normal photo reader should handle this image."""
    exe = scan._tesseract()
    if exe is None:
        return None
    with TemporaryDirectory(prefix="decklab-ocr-") as directory:
        pages = Path(directory) / "card-regions.tiff"
        if not _write_pages(path, pages, card_bounds):
            return None
        tsv = scan._run([exe, str(pages), *scan.TESSERACT_FALLBACK], env=scan._tesseract_env(),
                        explain=scan._tesseract_error, memory_limit=scan.TESSERACT_MEMORY)
    # On the narrow title and footer, a faint word is often part of a real
    # name or set code. The card index checks the evidence across both regions.
    return scan._tsv_lines(tsv, min_conf=0)
