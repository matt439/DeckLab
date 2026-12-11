"""Read two views of the printed footer from one original camera exposure."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

from . import scan, scan_collector_line_match, scan_field_reader, scan_frame, scan_model, scan_printing_footer
from . import scan_trace
from .accessory_fetch import MAX_IMAGE


_model_lock = threading.Lock()
_loaded_key = _reader = None


def optional_fields(photo, corners):
    """Use the locally installed, checksum-pinned row reader on the original exposure."""
    global _loaded_key, _reader
    if not corners or not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}
    path = scan_model.COLLECTOR_MODEL
    if path is None:
        return {}
    with _model_lock:
        try:
            stat = path.stat()
            if stat.st_size != scan_model.COLLECTOR_SIZE:
                return {}
        except OSError:
            return {}
        key = path, stat.st_mtime_ns, stat.st_ctime_ns
        if key != _loaded_key:
            _loaded_key, _reader = key, None
            try:
                _reader = scan_field_reader.PaddleReader(path)
            except Exception as error:  # optional native libraries define their own errors
                scan_trace.event("collector-line-model", outcome="unavailable", error=type(error).__name__)
        if _reader is None:
            return {}
        try:
            result = scan_field_reader.read_fields(photo, corners, _reader, geometry="artwork")
        except Exception as error:  # leave the native strip OCR usable on decode/inference failure
            scan_trace.event("collector-line-model", outcome="inference-failed", error=type(error).__name__)
            return {}
        fields = result.get("fields") or {}
        if not fields:
            return {}
        lines = [fields[name]["text"] for name in ("number", "code") if name in fields]
        return {**result, "lines": lines}


def _optional_lines(photo, corners):
    """Use the locally installed, checksum-pinned row reader on the original exposure."""
    return optional_fields(photo, corners).get("lines", [])


def _visible_footer(matrix, size, frame):
    """The two collector rows must be in the photograph, including their leading digits."""
    a, b, c, d, e, f, g, h = matrix
    width, height = frame
    for x in (.035 * width, .23 * width):
        for y in (.923 * height, .978 * height):
            scale = 1 + g*x + h*y
            if scale <= 0 or not (0 <= (a*x + b*y + c) / scale < size[0]
                                  and 0 <= (d*x + e*y + f) / scale < size[1]):
                return False
    return True


def _views(grey, corners):
    from PIL import Image, ImageOps, ImageStat

    # The full strip preserves joined collector lines, including old fractions.
    # The left crop gives a block reader the two modern rows without the rules
    # text, artist credit or power/toughness competing for reading order.
    for height, left, top, right, bottom, normalize in (
            (2000, 0, .84, 1, 1, False), (1900, .02, .902, .37, .997, True)):
        width = round(.716 * height)
        card = scan_frame.panel_transform(corners, grey.size, width, height, 0, 0)
        if card is None or not _visible_footer(card, grey.size, (width, height)):
            return
        x1, y1, x2, y2 = round(width*left), round(height*top), round(width*right), round(height*bottom)
        transform = scan_frame.panel_transform(corners, grey.size, width, height, x1, y1)
        strip = grey.transform((x2 - x1, y2 - y1), Image.Transform.PERSPECTIVE, transform,
                               Image.Resampling.BICUBIC)
        if normalize:
            strip = ImageOps.autocontrast(strip, cutoff=.5)
            if ImageStat.Stat(strip).median[0] < 128:
                strip = ImageOps.invert(strip)
        yield ImageOps.expand(strip, border=12, fill=255 if normalize else 0)


def read(photo, corners, paper, registry, *, native=None, on_unresolved=None):
    """Literal fields from an observed card. The caller checks the name, art and alternative printings."""
    if not corners or not paper or not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}
    try:
        from PIL import Image
    except ImportError:
        return {}
    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as original:
            if min(original.size) < 64 or max(original.size) > 4000:
                return {}
            with original.convert("L") as grey, TemporaryDirectory(prefix="decklab-collector-line-") as tmp:
                path = Path(tmp) / "strip.png"
                observations = []
                for strip in _views(grey, corners):
                    with strip:
                        strip.save(path, compress_level=1)
                    observations.append(scan_printing_footer._lines(path))
    except (Image.DecompressionBombError, OSError, ArithmeticError, ValueError, TypeError, SyntaxError, scan.OcrUnavailable):
        return {}
    if not observations:
        return {}
    # All views contain the very same exposure. Keep each pair together and
    # preserve contradictions across both native and optional OCR backends.
    if additional := _optional_lines(photo, corners):
        observations.append(additional)
    if not any(observations) and not native:
        return {}
    fields = scan_collector_line_match.parse_views(observations, paper, registry, native=native)
    if not fields and on_unresolved is not None:
        return on_unresolved(observations, paper, registry)
    return fields
