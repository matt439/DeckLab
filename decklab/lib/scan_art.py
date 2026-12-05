"""Compare a photographed illustration with cached references for the OCR's candidates."""
from functools import lru_cache
from io import BytesIO
from math import sqrt, sumprod

from decklab.lib import cards, scan, scan_focus

# Heavily reprinted basics can have over a thousand versions. Bound both disk
# probes and decodes on the shared scanner, and never fetch a missing picture.
MAX_CANDIDATES = 256
MAX_REFERENCES = 32
MIN_CORRELATION = 0.86
NUMBER_CORRELATION = 0.95


def _art_vector(image, inset):
    """Spatial colour pattern inside the illustration, clear of the frame and text."""
    width, height = image.size
    # inset allows a small clear margin all around a card in the camera guide.
    def bounds(start, end, size):
        return tuple(round((inset + fraction * (1 - 2 * inset)) * size) for fraction in (start, end))

    left, right = bounds(0.12, 0.88, width)
    top, bottom = bounds(0.17, 0.46, height)
    with image.resize((8, 6), box=(left, top, right, bottom)) as sample:
        pixels = sample.tobytes()
    means = [sum(pixels[c::3]) / 48 for c in range(3)]
    centered = [v - means[i % 3] for i, v in enumerate(pixels)]
    length = sqrt(sumprod(centered, centered))
    if length < 8 * sqrt(len(centered)):  # blank or too little visible structure
        return None
    return tuple(v / length for v in centered)


def _vectors(source, margins, *, locate=False):
    try:
        from PIL import Image
    except ImportError:
        return []
    try:
        with Image.open(source, formats=("JPEG", "PNG")) as original:
            if max(original.size) > 4000 or min(original.size) < 64:
                return []
            original.thumbnail((160, 224))
            with original.convert("RGB") as image:
                samples = []
                if 0.62 <= image.width / image.height <= 0.85:
                    samples = [v for inset in margins if (v := _art_vector(image, inset)) is not None]
                if locate:
                    box = scan_focus.card_bounds(image)
                    if box != (0, 0, image.width, image.height):
                        with image.crop(box) as card:
                            samples.extend(v for inset in margins if (v := _art_vector(card, inset)) is not None)
                return samples
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        return []


@lru_cache(maxsize=512)
def _reference(path, mtime_ns, size):
    """Cache only public reference vectors. A replaced cache file gets a fresh vector."""
    return next(iter(_vectors(path, (0,))), None)


def _references(candidates):
    if len(candidates) > MAX_CANDIDATES:
        # Keep sampling across older editions as well as the first page of choices.
        candidates = [candidates[i * (len(candidates) - 1) // (MAX_CANDIDATES - 1)] for i in range(MAX_CANDIDATES)]
    found = 0
    for p in candidates:
        for size in ("small", "normal", "large"):
            path = cards.image_cache_path(p["set"], p["collector_number"], size)
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_size > 4 * 1024 * 1024:
                continue
            yield p, path, stat
            found += 1
            if found >= MAX_REFERENCES:
                return
            break


def _unique_footer(original, read):
    """One paper printing agrees with the literal set and number and no title contradicts it.

    scan.propose includes List reprints that carry their source printing's footer
    and illustration. Multiple proposals must remain a choice, even for identical art.
    """
    numbered = [p for p in original if p["how"] != "name"]
    if len(numbered) != 1 or numbered[0]["how"] != "number":
        return None
    p = numbered[0]
    direct_title = read.get("name_direct") or read.get("name_exact")
    if (read["sets"] == [p["set"].upper()] and read["numbers"] == [p["collector_number"]]
            and (not direct_title or read["name"] == p["canonical_name"])):
        return p
    return None


def review_choices(photo, answer):
    """Rank art for review, or corroborate a unique literal footer with a near-identical image."""
    original = answer["proposals"]
    read = answer["read"]
    footer = _unique_footer(original, read)
    if not original or not (footer or read.get("name_exact") or scan.title_with_mark(read)):
        return original
    numbered = [p for p in original if p["how"] == "name and number"]
    if footer:
        candidates = [footer]
    elif len(numbered) > 1:
        # Reprints sometimes share the collector number. Keep every numbered
        # match ahead of the name-only choices even after comparing pictures.
        candidates = numbered
    elif all(p["how"] == "name" for p in original):
        sets = {s.lower() for s in read["sets"]}
        candidates = [p for p in cards.printings(read["name"]) if scan._paper(p) and (not sets or p["set"] in sets)
                      and (not read["numbers"] or p["collector_number"] in read["numbers"])]
    else:
        return original
    # Leave the original photo compressed when there is no usable reference.
    samples = None
    matches = []
    for printing, path, stat in _references(candidates):
        reference = _reference(path, stat.st_mtime_ns, stat.st_size)
        if reference is None:
            continue
        if samples is None:
            samples = _vectors(BytesIO(photo), (0, 0.035, 0.07), locate=True)
            if not samples:
                return original
        correlation = max(sumprod(reference, sample) for sample in samples)
        if footer:
            if correlation >= NUMBER_CORRELATION:
                return [dict(printing, how="art and number")]
        elif correlation >= MIN_CORRELATION:
            matches.append((correlation, printing))
    if not matches:
        return original
    matches.sort(key=lambda match: match[0], reverse=True)
    similar = [dict(p if numbered else scan._proposal(p, read["name"], "name", read), similar_art=True)
               for _, p in matches]
    promoted = {(p["set"], p["collector_number"]) for p in similar}
    return similar + [p for p in original if (p["set"], p["collector_number"]) not in promoted]
