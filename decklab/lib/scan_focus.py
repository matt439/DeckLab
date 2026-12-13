"""Read the title and the small collector block together on an upright card photo."""
import re
from difflib import SequenceMatcher
from io import BytesIO
from itertools import zip_longest

from decklab.lib import scan, scan_partial_title, scan_scene_text, scan_tesseract_card, scan_trace

_LEADING_BORDER = re.compile(r"^[(\[|{]\s*(?=[A-Za-z])")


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


def _write_title(image, corners, frame, box, destination, cutoff=0):
    from PIL import Image, ImageOps
    from . import scan_frame

    left, top, width, height = box
    matrix = scan_frame.panel_transform(corners, image.size, *frame, left, top)
    if matrix is None:
        return False
    with image.convert("L") as grey, grey.transform((width, height), Image.Transform.PERSPECTIVE, matrix,
                                                    Image.Resampling.BICUBIC) as title, \
            ImageOps.autocontrast(title, cutoff=cutoff) as contrast, ImageOps.expand(contrast, 12, fill=255) as sheet:
        sheet.save(destination, "PNG")
    return True


def rectified_title(path, ocr, corners=None):
    """Read the name bar from observed corners in title-first order, or find the printed rim."""
    try:
        from PIL import Image
        from . import scan_frame
        with Image.open(path, formats=("JPEG", "PNG")) as image:
            if min(image.size) < 220 or max(image.size) > 4000:
                return []
            if corners is None:
                corners = scan_frame.printed_corners(image, allow_clipped=True)
            if not corners:
                return []
            # With the rim partly outside the photo the oval end of the title
            # bar often becomes an extra OCR character. Isolate the type at its
            # normal reading size in that case.
            clipped = any(n < 0 or n > 1 for corner in corners for n in corner)
            frame, box = ((800, 1117), (44, 54, 592, 73)) if clipped else ((1000, 1395), (58, 67, 752, 82))
            title_path = path.with_name("rectified-title.png")
            if not _write_title(image, corners, frame, box, title_path):
                return []
            lines = ocr(title_path)
            use_line_reader = ocr is scan.ocr and scan.platform_engines() == ("tesseract",)
            if not use_line_reader or exact_title(lines):
                return lines
            # Sparse page recognition can mistake the raised end of the title
            # bar for a bracket. Read slightly farther in at normal type size,
            # asking Tesseract for a single line.
            from . import scan_printing_footer
            try:
                if _write_title(image, corners, (640, 894), (41, 41, 493, 67), title_path, cutoff=1):
                    closer = scan_printing_footer._lines(title_path, single_line=True)
                    if exact_title(closer):
                        return closer
            except scan.OcrUnavailable:
                pass
            return lines
    except (ImportError, OSError, ValueError, scan.OcrUnavailable):
        return []


def _longer_faces(shorter, expected):
    if not shorter or not expected:
        return set()
    short_faces = scan.cards.fold(shorter).split(" // ")
    return {face for face in scan.cards.fold(expected).split(" // ")
            if any(short != face and f" {short} " in f" {face} " for short in short_faces)}


def verified_longer_title(path, ocr, corners, shorter, expected, *, widen_left=False):
    """Check whether a shorter catalogue title is just the legible part of a longer printed name."""
    faces = _longer_faces(shorter, expected)
    if not corners or not faces:
        return None
    try:
        from PIL import Image
        from . import scan_printing_footer
        with Image.open(path, formats=("JPEG", "PNG")) as image:
            if min(image.size) < 220 or max(image.size) > 4000:
                return None
            dest = path.with_name("full-name-bar.png")
            # Keep the full cap-height and descenders when the camera tilts.
            # A partially read name on a borderless card can lose its first word
            # along the left edge. Read the full line at its printed height.
            box = (41, 63, 792, 78) if widen_left else (58, 67, 752, 96)
            if not _write_title(image, corners, (1000, 1395), box, dest, cutoff=1):
                return None
        lines = (scan_printing_footer._lines(dest, single_line=True)
                 if ocr is scan.ocr and scan.platform_engines() == ("tesseract",) else ocr(dest))
    except (ImportError, OSError, ValueError, scan.OcrUnavailable):
        return None
    words = [line.strip() for line in lines if line.strip()]
    return words[0] if len(words) == 1 and scan.cards.fold(words[0]) in faces else None


def _corroborates_name(name, located, whole_lines):
    """Check a noisy reread inside the physical name bar against the literal title and type line."""
    if not located or located["name"] != name or not located["names"]:
        return False
    card = scan.cards.card(name) or {}
    type_line = scan.cards.fold(card.get("type_line", ""))
    if not type_line or not any(scan.cards.fold(line) == type_line for line in whole_lines[1:4]):
        return False
    seen = scan.cards.fold(located["names"][0])
    return any(len(face) >= 6 and SequenceMatcher(None, seen, face).ratio() >= .88
               for face in scan.cards.fold(name).split(" // "))


def _title_disagreement(answer, located):
    choices = {}
    for pair in zip_longest(answer["proposals"], located["proposals"]):
        for printing in pair:
            if printing:
                choices.setdefault((printing["set"], printing["collector_number"]), dict(printing, how="name"))
    scan_trace.event("title-check", outcome="conflicting-text")
    review = dict(scan.propose([]), proposals=list(choices.values()), name_conflict=True,
                  message="The name bar and the other text suggest different cards. Check the name.")
    names = {answer["read"]["name"], located["read"]["name"]}
    names.update(p["canonical_name"] for p in answer["proposals"] if p["how"] != "name")
    names.discard(None)
    # A wider title reread can resolve a shorter name. It cannot resolve
    # separate collector details contributed by the competing crop.
    if len(names) == 2 and not (located["read"]["sets"] or located["read"]["numbers"]):
        first, second = names
        for shorter, longer in ((first, second), (second, first)):
            if _longer_faces(shorter, longer):
                review["title_observations"] = (answer, shorter, longer)
                break
    return review


def _direct_title(line):
    name = scan.cards.resolve(line)
    if not name and (mana := scan._MANA_TAIL.search(line)):
        name = scan.cards.resolve(line[:mana.start()])
    return name


def exact_title(lines):
    """Return the canonical card name when the first non-blank line resolves directly (O(1), no fuzzy scan)."""
    lines = tuple(lines)
    title = next(filter(None, map(scan._clean, lines)), None)
    if not title:
        return None
    read = scan.read_lines(lines)
    for line in read["names"][:scan.NAME_LINES]:
        name = _direct_title(line)
        if name:
            return name if line == title else None
    return None


def _clean_focused_lines(lines):
    """Strip a leading border glyph or 1-3 char noise line preceding an exact focused title."""
    cleaned = [line for raw in lines if (line := scan._clean(raw))]
    if not cleaned:
        return lines
    first = cleaned[0]
    stripped = _LEADING_BORDER.sub("", first)
    if stripped != first and (resolved := _direct_title(stripped)) and len(resolved) > 2:
        return [stripped, *cleaned[1:]]
    if (len(cleaned) >= 2 and len(first) <= 3 and not _direct_title(first)
            and not scan.read_lines([first])["sets"] and not scan.read_lines([first])["numbers"]):
        second = _LEADING_BORDER.sub("", cleaned[1])
        resolved = _direct_title(second)
        if resolved and len(resolved) > 2:
            return [second, *cleaned[2:]]
    return lines


def _high_similarity_title(read):
    if not read["name"] or read["name_exact"]:
        return False
    if read.get("name_direct"):
        return True
    candidate = next((line for line in read["names"][:scan.NAME_LINES]
                      if sum(ch.isalnum() for ch in line) >= 3), None)
    if not candidate:
        return False
    observed = scan.cards.fold(candidate)
    return any(SequenceMatcher(None, observed, face).ratio() >= .85
               for face in scan.cards.fold(read["name"]).split(" // "))


def read_card(path, ocr, cut_lines, review_choices=None, *, defer_whole=False, prefocused=None, corners=None):
    """(bounded OCR lines, proposals), reading the original if the strips aren't conclusive."""
    focused_names = set()
    fractions = {}
    rectified_cache = []

    def get_rectified():
        if not rectified_cache:
            rectified_cache.append(
                rectified_title(path, ocr, corners=corners) if corners else rectified_title(path, ocr)
            )
        return rectified_cache[0]

    def interpret(raw_lines, source):
        lines = cut_lines(raw_lines)
        for total, rows in scan.fraction_rows(lines).items():
            # Carry the slash that locates the set size. A readable numerator
            # stays with the crop and title in which it actually appeared.
            fractions.setdefault(total, set()).update(row[row.index("/"):] for row in rows)
        answer = scan.propose(lines)
        if source in ("focused", "collector-panel") and answer["read"]["name_exact"]:
            focused_names.add(answer["read"]["name"])
        if review_choices and any(p["how"] == "number" for p in answer["proposals"]):
            answer["proposals"] = review_choices(answer)
        scan_trace.read("ocr-pass", lines, answer, source=source)
        return lines, answer

    def restore_fraction(result):
        lines, answer = result
        if not fractions.keys() & set(answer["read"]["numbers"]):
            return result
        # A fraction split over two OCR lines still supplies its own numerator,
        # including the last card in a set (for example, 227/227).
        joined = list(scan._footer_lines(lines))
        restored = []
        for line in joined:
            detached = scan._DETACHED_TOTAL.fullmatch(scan._clean(line))
            observed = fractions.get(scan._number(detached[1])) if detached else None
            restored.extend(sorted(observed) if observed else [line])
        if restored == joined:
            return result
        lines, corrected = interpret(restored, "collector-fraction")
        # The earlier result may already combine the whole photo and its first
        # crop. Fixing the number must not settle a disputed finish or language.
        previous = answer["read"]
        if previous.get("foil_conflict"):
            corrected = scan.apply_finish_marks(corrected, scan.merged_finish_marks(previous))
        if previous.get("language_conflict"):
            corrected = scan.merge_language(corrected, previous, corrected["read"])
        return lines, corrected

    def best_read(original, enlarged):
        from . import scan_art
        original, enlarged = restore_fraction(original), restore_fraction(enlarged)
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
            footer_only_crop = (not whole["read"]["name"] and not crop["read"]["name"]
                                and len(crop["read"]["sets"]) == 1
                                and not crop["read"].get("language_conflict")
                                and bool(crop["read"]["numbers"] and crop["proposals"]))
            ordered = (enlarged, original) if footer_only_crop else (original, enlarged)
            lines, answer = max(ordered, key=lambda result: _quality(result[1]))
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
        result = restore_fraction(result)
        lines, answer = result
        read = answer["read"]
        if not native_engines:
            return result
        # Whole-photo OCR may begin with rules text or a label on the table.
        # Check its location before counting an otherwise unsupported title.
        known_printing, _, matched_number, *_ = _quality(answer)
        needs_proof = read["name_exact"] and not matched_number
        flat = (needs_proof or matched_number) and scan_scene_text.is_flat_label(path)
        if flat and matched_number and not any(p["how"] == "art and number" for p in answer["proposals"]):
            # A storage divider can print the exact title, set and number in their
            # usual positions. Preserve suggestions until the actual art corroborates them.
            return lines, scan_scene_text.numbered_label(answer)
        # A fixed guide strip can read "Ow" or "X" from a textured empty
        # table. For such a short title, locate the physical name bar first.
        unlocalized = needs_proof and (read["name"] not in focused_names or flat or len(read["name"]) <= 2)
        if (read["name_exact"] and not unlocalized) or known_printing:
            return result
        title = get_rectified()
        located_name = exact_title(title) if title else None
        if located_name:
            corroborated_footer = any(p["how"] in ("number", "name and number", "art and number")
                                      and p["canonical_name"] == located_name for p in answer["proposals"])
            short_noise = (unlocalized and not flat and len(read["name"]) <= 2 and len(located_name) > 2
                           and (read["name"] not in focused_names or corroborated_footer))
            different_title = unlocalized and located_name != read["name"] and not short_noise
            different_footer = any(p["how"] in ("number", "name and number", "art and number")
                                   and p["canonical_name"] != located_name for p in answer["proposals"])
            if different_title or different_footer:
                return cut_lines([*title, *lines]), _title_disagreement(answer, scan.propose(title))
            reread = interpret([*title, *lines], "rectified-title")
            if reread[1]["read"]["name_exact"]:
                marks = scan.merged_finish_marks(answer["read"], reread[1]["read"])
                titled = scan.merge_language(reread[1], answer["read"], reread[1]["read"])
                return reread[0], scan.apply_finish_marks(titled, marks)
        if unlocalized:
            located = scan.propose(title)["read"] if title and not flat else None
            if not flat and (_corroborates_name(read["name"], located, lines)
                             or scan_partial_title.matches(path, ocr, read["name"])):
                return result
            return lines, scan_scene_text.unlocalized(answer)
        if not lines and not answer["proposals"]:
            return scan_scene_text.suggest(path, ocr) or result
        return result

    native_engines = scan.platform_engines() if ocr is scan.ocr else ()
    if prefocused is not None:
        if prefocused[0] is None:
            return with_title(interpret(ocr(path), "whole"))
        focused = prefocused
        for total, rows in scan.fraction_rows(focused[0]).items():
            fractions.setdefault(total, set()).update(row[row.index("/"):] for row in rows)
        if focused[1]["read"].get("name_exact"):
            focused_names.add(focused[1]["read"]["name"])
    else:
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
            if defer_whole and native_engines == ("tesseract",):
                return [], dict(scan.propose([]), _whole_deferred="none")
            return with_title(interpret(ocr(path), "whole"))
        focused = restore_fraction(interpret(_clean_focused_lines(focused_lines), "focused"))
        if _quality(focused[1])[0] or (native_engines == ("tesseract",) and focused[1]["read"]["name_exact"]):
            return with_title(focused)
        # When deferring whole OCR for visual-first localization, defer heuristic
        # rectified-title too so scan_visual supplies exact corners first.
        if defer_whole and native_engines == ("tesseract",):
            return focused[0], dict(focused[1], _whole_deferred="focused")
    # On Linux, try the fast rectified title crop before expensive whole-card Tesseract
    # when focused OCR already read a high-similarity title or a literal collector number.
    # Runs both on direct calls and on prefocused visual-review retries (reusing visual corners).
    early_trigger = _high_similarity_title(focused[1]["read"]) or focused[1]["read"]["numbers"]
    if native_engines == ("tesseract",) and early_trigger and not scan_scene_text.is_flat_label(path):
        title = get_rectified()
        located_name = exact_title(title) if title else None
        if located_name:
            f_read = focused[1]["read"]
            different_footer = any(p["how"] in ("number", "name and number", "art and number")
                                   and p["canonical_name"] != located_name for p in focused[1]["proposals"])
            different_direct = (f_read.get("name_direct") and f_read["name"] != located_name
                                and len(f_read["name"]) > 2)
            if different_footer or different_direct:
                return cut_lines([*title, *focused[0]]), _title_disagreement(focused[1], scan.propose(title))
            reread = interpret([*title, *focused[0]], "rectified-title")
            if reread[1]["read"]["name_exact"]:
                marks = scan.merged_finish_marks(f_read, reread[1]["read"])
                titled = scan.merge_language(reread[1], f_read, reread[1]["read"])
                return reread[0], scan.apply_finish_marks(titled, marks)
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
            if close_read["name_exact"] and not _quality(best[1])[2]:
                return cut_lines([*best[0], *closer[0]]), _title_disagreement(best[1], closer[1])
            return with_title(best)
        best = best_read(best, closer)
    return with_title(best)
