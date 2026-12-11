"""Recover a possible title when a close-up has no usable card outline or OCR text."""

from . import cards, scan, scan_partial_title, scan_trace


def is_flat_label(path):
    """Is almost the whole scene one paper colour, with room for a few printed words?"""
    try:
        from PIL import Image, ImageChops, ImageStat
    except ImportError:
        return False

    try:
        with Image.open(path, formats=("JPEG", "PNG")) as source:
            if min(source.size) < 16 or max(source.size) > 4000:
                return False
            source.thumbnail((128, 128), Image.Resampling.BICUBIC)
            with source.convert("RGB") as rgb:
                median = tuple(ImageStat.Stat(rgb).median)
                with Image.new("RGB", rgb.size, median) as paper:
                    red, green, blue = ImageChops.difference(rgb, paper).split()
                # Count pixels near the paper colour in all three channels.
                distance = ImageChops.lighter(ImageChops.lighter(red, green), blue)
                close = sum(distance.histogram()[:13])
                return close * 100 >= 95 * rgb.width * rgb.height
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


def unlocalized(answer):
    """Keep a literal name visible in the scene for artwork corroboration or manual review."""
    read = answer["read"]
    return dict(answer, read=dict(read, name_exact=False), unlocalized_name=read["name"],
                message="A possible card name was visible. Check it against the card.")


def numbered_label(answer):
    """Printed names and collector details on plain stock remain manual choices."""
    scan_trace.event("title-check", outcome="flat-numbered-label")
    return dict(unlocalized(answer), proposals=[dict(p, how="name") for p in answer["proposals"]],
                message="The name and collector text may be on a label. Check the pictured card.")


def suggest(path, ocr):
    """Try one smaller, contrast-adjusted view. An unlocalized word needs review."""
    try:
        from PIL import Image, ImageOps

        with Image.open(path, formats=("JPEG", "PNG")) as source:
            if not 576 < max(source.size) <= 4000 or min(source.size) < 220:
                return None
            with source.convert("L") as gray:
                gray.thumbnail((576, 576), Image.Resampling.LANCZOS)
                low, high = gray.getextrema()
                if high - low < 16:
                    return None
                with ImageOps.autocontrast(gray, cutoff=1) as readable:
                    thumbnail = path.with_name("reduced-scene.png")
                    readable.save(thumbnail, "PNG", compress_level=1)
        lines = [line.strip() for line in ocr(thumbnail) if line.strip()]
    except (ImportError, OSError, ValueError, scan.OcrUnavailable):
        return None

    # A title surrounded by rules text, a clipped word, or a second label on
    # the table cannot identify this copy. Look up one complete literal line.
    if len(lines) != 1 or not cards.resolve(lines[0]):
        return None
    answer = scan.propose(lines)
    if not answer["proposals"] or any(p["how"] != "name" for p in answer["proposals"]):
        return None
    # OCR located the text somewhere in the scene, possibly on the background.
    # An independent read in the partial card's title area can locate the word.
    # Otherwise it still needs artwork corroboration or a person's choice.
    if is_flat_label(path) or not scan_partial_title.matches(path, ocr, answer["read"]["name"]):
        answer = unlocalized(answer)
    scan_trace.read("ocr-pass", lines, answer, source="reduced-scene")
    return lines, answer
