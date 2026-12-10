"""Read the title and the small collector block together on an upright card photo."""
from io import BytesIO

from decklab.lib import scan, scan_tesseract_card, scan_trace


def card_bounds(image):
    """Find an upright card when a uniform table surrounds it, otherwise use the whole image."""
    whole = (0, 0, image.width, image.height)
    w, h = 64, 88
    with image.resize((w, h)) as small, small.convert("RGB") as rgb:
        pixels = rgb.tobytes()
        corners = [rgb.getpixel((x, y)) for x in (1, w - 2) for y in (1, h - 2)]
    if any(max(channel) - min(channel) > 24 for channel in zip(*corners)):
        return whole
    back = [sum(channel) // 4 for channel in zip(*corners)]
    rows, columns = [0] * h, [0] * w
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 3
            if max(abs(pixels[i + c] - back[c]) for c in range(3)) > 25:
                rows[y] += 1
                columns[x] += 1
    xs = [x for x, count in enumerate(columns) if count > h * .35]
    ys = [y for y, count in enumerate(rows) if count > w * .35]
    if not xs or not ys:
        return whole
    # Leave two sample pixels on all sides for a slight rotation or a card border
    # close in colour to the table. Never crop a sleeve or frame filling the image.
    left, right = xs[0] - 2, xs[-1] + 3
    top, bottom = ys[0] - 2, ys[-1] + 3
    if not (0 < left < right < w and 0 < top < bottom < h):
        return whole
    width = (right - left) * image.width / w
    height = (bottom - top) * image.height / h
    if (right - left) * (bottom - top) < w * h * .42 or not .62 <= width / height <= .82:
        return whole
    return (round(left * image.width / w), round(top * image.height / h),
            round(right * image.width / w), round(bottom * image.height / h))


def guide_corners(photo, *, allow_clipped=False):
    """Locate the card's printed frame, falling back to an upright card-shaped guide."""
    try:
        from PIL import Image
        from . import scan_frame
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as image:
            corners = scan_frame.printed_corners(image, allow_clipped=allow_clipped)
            if corners is not None:
                return corners
            left, top, right, bottom = card_bounds(image)
            if abs((right - left) / (bottom - top) - .716) <= .035:
                return [[x / image.width, y / image.height] for x, y in
                        ((left, top), (right, top), (right, bottom), (left, bottom))]
    except (ImportError, OSError, ValueError):
        pass
    return None


def _strip(image, box, width):
    from PIL import Image

    with image.crop(box) as cropped, cropped.convert("L") as grey:
        return grey.resize((width, round(grey.height * width / grey.width)), Image.Resampling.LANCZOS)


def _write_footer(path, prepared):
    """The close-up already fills the image. Give small or light-on-dark type a clear margin for OCR."""
    try:
        from PIL import Image, ImageOps, ImageStat
    except ImportError:
        return False
    try:
        with Image.open(path, formats=("JPEG", "PNG")) as image:
            if max(image.size) > 4000:
                raise scan.OcrUnavailable("The collector text photo is too large.")
            scale = min(3, max(1, 1200 / max(image.size)))
            size = tuple(round(side * scale) for side in image.size)
            with image.convert("L") as grey, grey.resize(size, Image.Resampling.LANCZOS) as enlarged, \
                    ImageOps.autocontrast(enlarged) as contrast:
                if ImageStat.Stat(contrast).median[0] < 128:
                    with ImageOps.invert(contrast) as dark_text:
                        contrast.paste(dark_text)
                with ImageOps.expand(contrast, border=12, fill=255) as sheet:
                    sheet.save(prepared, "PNG", compress_level=1)
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        return False
    return True


def read_footer(path, ocr, interpret):
    def observe(raw_lines, source):
        lines, answer = interpret(raw_lines)
        scan_trace.read("ocr-pass", lines, answer, source=source)
        return lines, answer

    prepared = path.with_name("collector-text.png")
    if not _write_footer(path, prepared):
        return observe(ocr(path), "footer-original")
    try:
        prepared_lines = ocr(prepared)
    except scan.OcrMissing:
        raise
    except scan.OcrUnavailable:
        return observe(ocr(path), "footer-original")
    lines, answer = observe(prepared_lines, "footer-focused")
    if any(p["how"] == "name and number" for p in answer["proposals"]):
        return lines, answer
    try:
        original = ocr(path)
    except scan.OcrUnavailable:
        return lines, answer
    # A second look can supply a missing field. Keep conflicting observations
    # from either pass so a disagreement still goes to manual review.
    return observe(list(dict.fromkeys([*lines, *original])), "footer-combined")


def _write_strips(path, destination, *, collector_panel=False):
    # The live guide and grid both send one upright card. A portrait phone photo
    # can also have this shape with the card off centre, so keep the original.
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        with Image.open(path, formats=["JPEG", "PNG"]) as image:
            if not (220 <= image.width <= 4000 and image.height <= 4000):
                return False
            left, top, right, bottom = card_bounds(image)
            width, height = right - left, bottom - top
            if not 0.59 <= width / height <= 0.84:
                return False
            # Keep the full footer for older frames. On a second look, the small
            # modern collector panel can use the full width of the OCR image.
            foot_box = ((left, bottom - round(height * .102), left + round(width * .56), bottom)
                        if collector_panel else (left, bottom - round(height * .22), right, bottom))
            with _strip(image, (left, top, right, top + round(height * .22)), 860) as head, \
                    _strip(image, foot_box, 1180 if collector_panel else 1480) as foot, \
                    Image.new("L", (foot.width + 32, head.height + foot.height + 64), "white") as sheet:
                sheet.paste(head, (16, 16))
                sheet.paste(foot, (16, head.height + 48))
                sheet.save(destination, "PNG", compress_level=1)
        return True
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        return False


def _quality(answer):
    """Rank independently observed evidence. Prefer the original photo on a tie."""
    proposals = answer["proposals"]
    matched = [p for p in proposals if p["how"] in ("name and number", "art and number")]
    read = answer["read"]
    return (bool(matched and read["sets"]), len(matched) == 1, bool(matched),
            bool(read["name_exact"]), scan.title_with_mark(read),
            bool(read["sets"] and read["numbers"] and proposals), bool(read["name"]), bool(proposals))


def _has_complementary_evidence(whole, focused):
    """Use the full frame's title with an enlarged footer, retaining conflicts for review."""
    title = whole["read"]
    footer = focused["read"]
    if (not title["name_exact"] or (footer["name_exact"] and title["name"] != footer["name"])
            or len(footer["sets"]) != 1 or len(footer["numbers"]) != 1):
        return False
    if any(title[field] and title[field] != footer[field] for field in ("sets", "numbers")):
        return False
    return any(p["how"] == "number" and p["set"] == footer["sets"][0].lower()
               and p["collector_number"] == footer["numbers"][0]
               for p in focused["proposals"])


def _rectified_title(path, ocr):
    """Reread the name bar of an off-centre handheld card at a consistent size."""
    try:
        from PIL import Image, ImageOps
        from . import scan_frame
        with Image.open(path, formats=("JPEG", "PNG")) as image:
            if min(image.size) < 220 or max(image.size) > 4000:
                return []
            corners = scan_frame.printed_corners(image, allow_clipped=True)
            if not corners:
                return []
            # With the rim partly outside the photo the oval end of the title
            # bar often becomes an extra OCR character. Isolate the type at its
            # normal reading size in that case.
            clipped = any(n < 0 or n > 1 for corner in corners for n in corner)
            frame, box = ((800, 1117), (44, 54, 592, 73)) if clipped else ((1000, 1395), (58, 67, 752, 82))
            left, top, width, height = box
            matrix = scan_frame.panel_transform(corners, image.size, *frame, left, top)
            if matrix is None:
                return []
            with image.convert("L") as grey, grey.transform((width, height), Image.Transform.PERSPECTIVE, matrix,
                                                            Image.Resampling.BICUBIC) as title, \
                    ImageOps.autocontrast(title) as contrast, ImageOps.expand(contrast, 12, fill=255) as sheet:
                title_path = path.with_name("rectified-title.png")
                sheet.save(title_path, "PNG")
        return ocr(title_path)
    except (ImportError, OSError, ValueError, scan.OcrUnavailable):
        return []


def read_card(path, ocr, cut_lines, review_choices=None):
    """(bounded OCR lines, proposals), reading the original if the strips aren't conclusive."""
    def interpret(raw_lines, source):
        lines = cut_lines(raw_lines)
        answer = scan.propose(lines)
        if review_choices and any(p["how"] == "number" for p in answer["proposals"]):
            answer["proposals"] = review_choices(answer)
        scan_trace.read("ocr-pass", lines, answer, source=source)
        return lines, answer

    def best_read(original, enlarged):
        from . import scan_art
        whole, crop = original[1], enlarged[1]
        if not _quality(whole)[0] and _has_complementary_evidence(whole, crop):
            title = next(line for line in original[0] if line.strip())
            lines = cut_lines([title, *enlarged[0]])
            answer = scan.propose(lines)
        elif (crop["read"]["name_direct"] and not crop["read"]["sets"] and not crop["read"]["numbers"]
              and not whole["read"]["name_direct"]
              and (printing := scan_art.unique_footer(whole["proposals"], whole["read"]))
              and printing["canonical_name"] == crop["read"]["name"]):
            # The focused crop read the title, while a stray word in the whole
            # image produced a fuzzy guess. Its literal footer corroborates the crop.
            lines = cut_lines([*enlarged[0], *original[0]])
            answer = scan.propose(lines)
        else:
            lines, answer = max((original, enlarged), key=lambda result: _quality(result[1]))
        first, second = whole["read"], crop["read"]
        marks = scan.merged_finish_marks(first, second)
        # Transfer a physical mark between crops only on the same literal set
        # line. A dispute still invalidates both treatments on this photograph.
        same_footer = (len(first["sets"]) == 1 and first["sets"] == second["sets"]
                       and not (first["numbers"] and second["numbers"] and first["numbers"] != second["numbers"])
                       and not (first["name_direct"] and second["name_direct"] and first["name"] != second["name"]))
        if marks["foil_conflict"] or same_footer:
            answer = scan.apply_finish_marks(answer, marks)
        if same_footer:
            answer = scan.merge_language(answer, first, second)
        return lines, answer

    def with_title(result):
        lines, answer = result
        if not native_engines or answer["read"]["name_exact"] or _quality(answer)[0]:
            return result
        title = _rectified_title(path, ocr)
        if title:
            reread = interpret([*title, *lines], "rectified-title")
            if reread[1]["read"]["name_exact"]:
                marks = scan.merged_finish_marks(answer["read"], reread[1]["read"])
                titled = scan.merge_language(reread[1], answer["read"], reread[1]["read"])
                return reread[0], scan.apply_finish_marks(titled, marks)
        return result

    native_engines = scan.platform_engines() if ocr is scan.ocr else ()
    if native_engines == ("tesseract",):
        # Native block recognition can read three separate pages in one process.
        # Other engines (including an injected reader) use a single composite.
        try:
            focused_lines = scan_tesseract_card.focused_lines(path, card_bounds)
        except scan.OcrUnavailable:
            focused_lines = None
        scan_trace.event("ocr-engine", engine="tesseract-blocks",
                         outcome="unavailable" if focused_lines is None else "read" if focused_lines else "empty")
    else:
        strips = path.with_name("title-footer.png")
        focused_lines = ocr(strips) if _write_strips(path, strips) else None
    if focused_lines is None:
        return with_title(interpret(ocr(path), "whole"))
    focused = interpret(focused_lines, "focused")
    if _quality(focused[1])[0]:
        return focused
    try:
        whole = interpret(ocr(path), "whole")
    except scan.OcrUnavailable:
        if not focused[1]["proposals"]:
            raise
        best = focused
    else:
        best = best_read(whole, focused)

    # Tesseract already enlarges this panel independently in its first pass.
    # Retry Windows' native reader only while the printing is unresolved.
    if ("windows" in native_engines and not _quality(best[1])[0]
            and _write_strips(path, strips, collector_panel=True)):
        try:
            closer = interpret(ocr(strips), "collector-panel")
        except scan.OcrUnavailable:
            return with_title(best)
        read, close_read = best[1]["read"], closer[1]["read"]
        if read["name_exact"] and close_read["name_direct"] and read["name"] != close_read["name"]:
            return best
        best = best_read(best, closer)
    return with_title(best)
