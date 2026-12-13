"""Localized collector-line OCR on a single genuine exposure.

The two-row locator targets the modern lower-left collector block. Its literal
readings and their source quadrilaterals can be compared with printing records.
Neither an OCR confidence nor a readable field establishes the name or edition.
"""
import hashlib
import math
from io import BytesIO
from pathlib import Path
import re
import statistics

from . import accessory_fetch, scan, scan_ort, scan_printing_match
from .accessory_fetch import MAX_IMAGE

MODEL_SHA = "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8"
CARD_WIDTH, CARD_HEIGHT = 800, 1117
# Includes both baselines and their entire vertical search range in card coordinates.
PANEL_LEFT, PANEL_TOP, PANEL_RIGHT, PANEL_BOTTOM = 38, 1026, 166, 1100


class PaddleReader:
    """Local English mobile PP-OCRv5 recognizer with a checksum-pinned model."""

    def __init__(self, model):
        from .scan_model import COLLECTOR_SIZE

        model = Path(model)
        with model.open("rb") as source:
            payload = source.read(COLLECTOR_SIZE + 1)
        if len(payload) != COLLECTOR_SIZE or hashlib.sha256(payload).hexdigest() != MODEL_SHA:
            raise ValueError("Pass the pinned English mobile PP-OCRv5 model.")
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = scan_ort.create_session(payload, options, ort_module=ort)
        labels = self.session.get_modelmeta().custom_metadata_map["character"].splitlines()
        self.alphabet = ["", *labels, " "]

    def warm(self):
        """Run one dummy 48x320 inference pass so CUDA/cuDNN and ORT kernels compile before the first scan."""
        import numpy as np

        tensor = np.zeros((1, 3, 48, 320), dtype=np.float32)
        self.session.run(None, {"x": tensor})

    def _infer_probs(self, line):
        import cv2 as cv
        import numpy as np

        height, width = line.shape[:2]
        resized_width = math.ceil(48 * width / height)
        view = cv.resize(line, (resized_width, 48), interpolation=cv.INTER_LINEAR)
        tensor = np.zeros((1, 3, 48, max(320, resized_width)), np.float32)
        tensor[:, :, :, :resized_width] = view.transpose(2, 0, 1).astype(np.float32) / 127.5 - 1
        return self.session.run(None, {"x": tensor})[0][0]

    def _infer(self, line):
        import numpy as np

        predictions = self._infer_probs(line)
        tokens, scores = [], []
        last = None
        for step in predictions:
            char = int(np.argmax(step))
            if char and char != last:
                tokens.append(self.alphabet[char])
                scores.append(float(step[char]))
            last = char
        return "".join(tokens), statistics.mean(scores) if scores else 0

    def read_logprobs(self, line):
        """Return 1-2 (T, C) float64 CTC log-probability matrices for original and contrast-stretched BGR."""
        import cv2 as cv
        import numpy as np

        gray = cv.cvtColor(line, cv.COLOR_BGR2GRAY)
        if np.median(gray) < 128:
            line = 255 - line
            gray = 255 - gray
        variants = [line]
        p2, p98 = np.percentile(gray, (2, 98))
        if 20 <= p98 - p2 < 130:
            stretched = np.clip((line.astype(np.float32) - p2) * (235.0 / (p98 - p2)) + 10.0, 0, 255).astype(np.uint8)
            variants.append(stretched)
        return [np.log(np.clip(self._infer_probs(img), 1e-12, 1.0)).astype(np.float64) for img in variants]

    def read(self, line):
        import cv2 as cv
        import numpy as np

        gray = cv.cvtColor(line, cv.COLOR_BGR2GRAY)
        if np.median(gray) < 128:
            line = 255 - line
            gray = 255 - gray
        text, score = self._infer(line)
        p2, p98 = np.percentile(gray, (2, 98))
        if 20 <= p98 - p2 < 130 and (not text.strip() or score < 0.93):
            stretched = np.clip((line.astype(np.float32) - p2) * (235.0 / (p98 - p2)) + 10.0, 0, 255).astype(np.uint8)
            alt_text, alt_score = self._infer(stretched)
            if alt_text.strip() and (not text.strip() or alt_score > score):
                return alt_text, alt_score
        return text, score


def _rect(left, top, right, bottom):
    return [(left, top), (right, top), (right, bottom), (left, bottom)]


def located_lines(image, corners, *, native_detail=True):
    """Return the validated corners and line locations sampled from the input BGR image.

    Retain finer source detail when the camera resolves more than the canonical
    800-pixel card. The original fixed-size benchmark uses native_detail=False.
    Corners are normalized and ordered relative to the title, including sideways cards.
    """
    import cv2 as cv
    import numpy as np

    height, width = image.shape[:2]
    quad = scan_printing_match.source_quad(cv, np, corners, (width, height))
    if quad is None:
        return None, {}
    card = np.float32(_rect(0, 0, CARD_WIDTH, CARD_HEIGHT))
    to_source = cv.getPerspectiveTransform(card, quad)

    def projected(left, top, right, bottom):
        region = np.float32([_rect(left, top, right, bottom)])
        return cv.perspectiveTransform(region, to_source)[0]

    width_at_card, height_at_card = PANEL_RIGHT-PANEL_LEFT, PANEL_BOTTOM-PANEL_TOP
    footprint = projected(PANEL_LEFT, PANEL_TOP, PANEL_RIGHT, PANEL_BOTTOM)
    scale = 1.
    if native_detail:
        native_width = max(np.linalg.norm(footprint[i] - footprint[j]) for i, j in ((1, 0), (2, 3)))
        native_height = max(np.linalg.norm(footprint[i] - footprint[j]) for i, j in ((3, 0), (2, 1)))
        # The model resizes every line to 48 pixels high. Extreme perspective
        # can stretch a single edge across the whole image; bound that sampling
        # without discarding normal close-up detail.
        scale = min(5., max(scale, native_width / width_at_card, native_height / height_at_card))
    size = (math.ceil(width_at_card * scale), math.ceil(height_at_card * scale))
    sx, sy = size[0] / width_at_card, size[1] / height_at_card
    offset = np.float64(((sx, 0, -sx*PANEL_LEFT), (0, sy, -sy*PANEL_TOP), (0, 0, 1)))
    panel = cv.warpPerspective(image, offset @ cv.getPerspectiveTransform(quad, card), size, flags=cv.INTER_CUBIC)
    small = cv.resize(panel, (width_at_card, height_at_card), interpolation=cv.INTER_AREA)
    grey = cv.cvtColor(small, cv.COLOR_BGR2GRAY)
    edges = np.abs(np.diff(grey[:, 51-PANEL_LEFT:92-PANEL_LEFT].astype(float), axis=1)).mean(axis=1)
    energy = np.convolve(edges, np.ones(9) / 9, "same")
    rows = range(round(CARD_HEIGHT * .929) - PANEL_TOP, round(CARD_HEIGHT * .954) - PANEL_TOP)
    row_medians = np.median(grey[:, 15:110], axis=1)
    dark_rows = [y for y in rows if row_medians[y] < 130 and row_medians[y + 20] < 130]
    top = max(dark_rows or rows, key=lambda y: energy[y] + energy[y+20])
    result = {}
    for field, y, right in (("number", top-10, PANEL_RIGHT), ("code", top+10, 149)):
        source = projected(PANEL_LEFT, y+PANEL_TOP, right, y+PANEL_TOP+21)
        if (source < 0).any() or (source[:, 0] > width-1).any() or (source[:, 1] > height-1).any():
            continue  # padding at a clipped edge cannot provide printed evidence
        line = panel[round(y*sy):round((y+21)*sy), :round((right-PANEL_LEFT)*sx)]
        result[field] = (line, source.tolist())
    return np.asarray(corners, dtype=float).tolist(), result


def literal_value(field, text):
    """A literal set token or leading collector numerator. Keep raw OCR alongside it."""
    text = text.strip().upper()
    if field == "code":
        match = re.match(r"^([A-Z0-9]{2,5})(?:[^A-Z0-9]|$)", text)
        if not match:
            return ""
        word = match[1].lower()
        return word[:-2] if len(word) == 5 and word.endswith("en") else word
    # A shifted or merged crop can contain the set/language line here. In
    # particular, C19 EN is not a common card with collector number 19.
    if (set_line := scan._SET_LINE.match(text)) and set_line[2] in scan.LANGUAGES:
        return ""
    match = re.match(r"^(?:[CURMSL]\s*)?([0-9]{1,4})(?=[\s/.,]|[CURMSL]$|$)", text)
    return (match[1].lstrip("0") or "0") if match else ""


def _decode_bgr(photo, cv, np):
    """Decode JPEG/PNG bytes to BGR using OpenCV first, falling back to Pillow."""
    ext = accessory_fetch.sniff(photo)
    if ext not in ("jpg", "png"):
        return None
    dims = accessory_fetch.dimensions(photo, ext)
    if dims is not None and (min(dims) < 64 or max(dims) > 4000):
        return None
    try:
        buf = np.frombuffer(photo, dtype=np.uint8)
        flags = cv.IMREAD_COLOR | getattr(cv, "IMREAD_IGNORE_ORIENTATION", 0)
        image = cv.imdecode(buf, flags)
        if image is not None and image.ndim == 3 and image.shape[2] >= 3:
            height, width = image.shape[:2]
            if min(width, height) < 64 or max(width, height) > 4000:
                return None
            return image[:, :, :3]
    except cv.error:
        pass
    from PIL import Image

    try:
        with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as original:
            if min(original.size) < 64 or max(original.size) > 4000:
                return None
            with original.convert("RGB") as rgb:
                return cv.cvtColor(np.asarray(rgb), cv.COLOR_RGB2BGR)
    except (Image.DecompressionBombError, OSError, OverflowError, SyntaxError, TypeError, ValueError, cv.error):
        return None


def read_fields(photo, corners, reader, *, geometry):
    """Return literal fields and original pixel locations for exactly one source.

    Only 'crop' means the input is already an upright, tightly rectified card.
    Missing geometry on an original exposure cannot be replaced with its image bounds.
    """
    import cv2 as cv
    import numpy as np

    if geometry not in ("artwork", "labelled", "crop"):
        raise ValueError("Choose artwork, labelled or crop geometry.")
    if geometry == "crop" and corners is not None:
        raise ValueError("A rectified crop already supplies its four corners.")
    result = {"frame_sha256": hashlib.sha256(photo).hexdigest(), "geometry": geometry,
              "locator": "modern_two_rows", "corners": None, "fields": {}}
    if not 0 < len(photo) <= MAX_IMAGE or (geometry != "crop" and corners is None):
        return result
    try:
        image = _decode_bgr(photo, cv, np)
        if image is None:
            return result
        height, width = image.shape[:2]
        if geometry == "crop":
            corners = _rect(0, 0, (width-1) / width, (height-1) / height)
        result["corners"], lines = located_lines(image, corners)
    except (OSError, OverflowError, SyntaxError, TypeError, ValueError, cv.error):
        return result
    for field, (line, source) in lines.items():
        text, score = reader.read(line)
        result["fields"][field] = {"text": text, "value": literal_value(field, text),
                                   "confidence": score, "source_quad": source}
    return result


def score_printings_ctc(photo, corners, paper, registry=None, *, reader=None, hint_language=""):
    """Score a known card's legal paper printings using constrained BGR CTC over PP-OCRv5."""
    from . import scan_ctc

    return scan_ctc.score_printings_ctc(photo, corners, paper, registry, reader=reader, hint_language=hint_language)
