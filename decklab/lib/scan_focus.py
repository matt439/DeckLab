"""Read the title and the small collector block together on an upright card photo."""

from decklab.lib import scan, scan_tesseract_card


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


def _strip(image, box, width):
    from PIL import Image

    with image.crop(box) as cropped, cropped.convert("L") as grey:
        return grey.resize((width, round(grey.height * width / grey.width)), Image.Resampling.LANCZOS)


def _write_strips(path, destination):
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
            # Preserve wide alternate frames and leave space round both sets of text.
            # The footer is enlarged separately so its smallest letters reach the OCR engine.
            with _strip(image, (left, top, right, top + round(height * .22)), 860) as head, \
                    _strip(image, (left, bottom - round(height * .22), right, bottom), 1480) as foot, \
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
    return (len(matched) == 1, bool(matched), bool(read["name_exact"]), scan.title_with_mark(read),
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


def read_card(path, ocr, cut_lines, review_choices=None):
    """(bounded OCR lines, proposals), reading the original if the strips aren't conclusive."""
    def interpret(raw_lines):
        lines = cut_lines(raw_lines)
        answer = scan.propose(lines)
        if review_choices and any(p["how"] == "number" for p in answer["proposals"]):
            answer["proposals"] = review_choices(answer)
        return lines, answer

    if ocr is scan.ocr and scan.platform_engines() == ("tesseract",):
        # Native block recognition can read three separate pages in one process.
        # Other engines (including an injected reader) use a single composite.
        try:
            focused_lines = scan_tesseract_card.focused_lines(path, card_bounds)
        except scan.OcrUnavailable:
            focused_lines = None
    else:
        strips = path.with_name("title-footer.png")
        focused_lines = ocr(strips) if _write_strips(path, strips) else None
    if focused_lines is None:
        return interpret(ocr(path))
    focused = interpret(focused_lines)
    matched, any_match, *_ = _quality(focused[1])
    if matched or (any_match and focused[1]["read"]["sets"]):
        return focused
    try:
        whole = interpret(ocr(path))
    except scan.OcrUnavailable:
        if focused[1]["proposals"]:
            return focused
        raise
    if not _quality(whole[1])[1] and _has_complementary_evidence(whole[1], focused[1]):
        title = next(line for line in whole[0] if line.strip())
        lines = cut_lines([title, *focused[0]])
        return lines, scan.propose(lines)
    return max((whole, focused), key=lambda result: _quality(result[1]))
