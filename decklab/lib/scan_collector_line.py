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
_warmed_reader = None


def get_reader():
    """Return the cached, checksum-pinned local PP-OCRv5 reader, or None when unavailable."""
    global _loaded_key, _reader
    path = scan_model.COLLECTOR_MODEL
    if path is None:
        return None
    with _model_lock:
        try:
            stat = path.stat()
            if stat.st_size != scan_model.COLLECTOR_SIZE:
                return None
        except OSError:
            return None
        key = path, stat.st_mtime_ns, stat.st_ctime_ns
        if key != _loaded_key:
            _loaded_key, _reader = key, None
            try:
                _reader = scan_field_reader.PaddleReader(path)
            except Exception as error:  # optional native libraries define their own errors
                scan_trace.event("collector-line-model", outcome="unavailable", error=type(error).__name__)
        return _reader


def warm():
    """Load the collector PP-OCRv5 runtime and run one dummy 48x320 forward pass so GPU/ORT kernels are warm."""
    global _warmed_reader
    reader = get_reader()
    if reader is None:
        return False
    with _model_lock:
        if _warmed_reader is reader:
            return True
        try:
            reader.warm()
        except Exception:  # noqa: BLE001 - best-effort warmup never breaks scans
            return False
        _warmed_reader = reader
        return True


def optional_fields(photo, corners):
    """Use the locally installed, checksum-pinned row reader on the original exposure."""
    if not corners or not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}
    reader = get_reader()
    if reader is None:
        return {}
    with _model_lock:
        try:
            result = scan_field_reader.read_fields(photo, corners, reader, geometry="artwork")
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


def _views_cv(photo, corners):
    """Fast OpenCV perspective warps for the two collector strips; returns None to fall back to Pillow."""
    from . import accessory_fetch

    ext = accessory_fetch.sniff(photo)
    if ext not in ("jpg", "png"):
        return []
    dims = accessory_fetch.dimensions(photo, ext)
    if dims is not None and (min(dims) < 64 or max(dims) > 4000):
        return []
    try:
        import cv2 as cv
        import numpy as np
    except (ImportError, OSError):
        return None
    try:
        flags = cv.IMREAD_GRAYSCALE | getattr(cv, "IMREAD_IGNORE_ORIENTATION", 0)
        grey = cv.imdecode(np.frombuffer(photo, np.uint8), flags)
        if grey is None or grey.ndim != 2:
            return None
        src_h, src_w = grey.shape
        if min(src_w, src_h) < 64 or max(src_w, src_h) > 4000:
            return []
        src_size = (src_w, src_h)
        strips = []
        for height, left, top, right, bottom, normalize in (
                (2000, 0, .84, 1, 1, False), (1900, .02, .902, .37, .997, True)):
            width = round(.716 * height)
            card = scan_frame.panel_transform(corners, src_size, width, height, 0, 0)
            if card is None or not _visible_footer(card, src_size, (width, height)):
                return []
            x1, y1, x2, y2 = round(width*left), round(height*top), round(width*right), round(height*bottom)
            transform = scan_frame.panel_transform(corners, src_size, width, height, x1, y1)
            matrix = scan_printing_footer._pil_to_cv_matrix(np, transform)
            strip = cv.warpPerspective(
                grey, matrix, (x2 - x1, y2 - y1),
                flags=cv.INTER_CUBIC | cv.WARP_INVERSE_MAP,
            )
            if normalize:
                lo, hi = np.percentile(strip, (0.5, 99.5))
                if hi > lo:
                    strip = np.clip((strip.astype(np.float32) - lo) * (255.0 / (hi - lo)) + 0.5, 0, 255).astype(np.uint8)
                if float(np.median(strip)) < 128:
                    strip = 255 - strip
            sheet = cv.copyMakeBorder(strip, 12, 12, 12, 12, cv.BORDER_CONSTANT, value=255 if normalize else 0)
            ok, encoded = cv.imencode(".png", sheet, [cv.IMWRITE_PNG_COMPRESSION, 1])
            if not ok:
                return None
            strips.append(encoded.tobytes())
        return strips
    except (ArithmeticError, OSError, TypeError, ValueError, cv.error):
        return None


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
    observations = []
    cv_strips = _views_cv(photo, corners)
    try:
        if cv_strips is not None:
            if not cv_strips:
                return {}
            with TemporaryDirectory(prefix="decklab-collector-line-") as tmp:
                path = Path(tmp) / "strip.png"
                for payload in cv_strips:
                    path.write_bytes(payload)
                    observations.append(scan_printing_footer._lines(path))
        else:
            try:
                from PIL import Image
            except ImportError:
                return {}
            with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as original:
                if min(original.size) < 64 or max(original.size) > 4000:
                    return {}
                with original.convert("L") as grey, TemporaryDirectory(prefix="decklab-collector-line-") as tmp:
                    path = Path(tmp) / "strip.png"
                    for strip in _views(grey, corners):
                        with strip:
                            strip.save(path, compress_level=1)
                        observations.append(scan_printing_footer._lines(path))
    except (OSError, ArithmeticError, ValueError, TypeError, SyntaxError, scan.OcrUnavailable):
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
