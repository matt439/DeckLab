"""Read a card's illustration against the optional, locally installed Oracle ONNX catalogue.

Each result carries the representative of an illustration. Several different
printings can share that illustration. The caller also gets the detected corners
in the upright card's order, relative to the uploaded image's width and height.
"""
import json
import logging
import math
import os
import threading
import time
from io import BytesIO

from decklab.lib import accessory_fetch, cards, scan, scan_model, scan_ort, scan_trace
from decklab.lib.card_index import NON_GAME_LAYOUTS

# The pinned bundle takes a 256-square detector window in a 640px scene. Its
# orientation magnitude measures agreement between four rotated detections.
SCENE_SIZE = 640
WINDOW_SIZE = 256
MIN_ORIENTATION = 0.5
MIN_CARD_EDGE = 60
REVIEW_SCORE = 0.60
STRONG_SCORE = 0.75
STRONG_MARGIN = 0.08
# This particular Whiteout printing has a blank white illustration.
BLANK_ILLUSTRATION = "8cef2ecb-4c23-4af8-940e-86a381e92330"

_load_lock = threading.Lock()
_scan_lock = threading.Lock()
_loaded = None
_generation = None
_retry_at = 0
_warmed_runtime = None


def card_name(hit):
    """Resolve the pictured face to a playable paper card in this installation's catalogue."""
    printing = cards.printing(hit["set"], hit["collector_number"])
    if printing:
        if scan._paper(printing) and cards.printing_card(hit["set"], hit["collector_number"]):
            return cards.resolve(printing["name"])
        return None
    # The local catalogue can be older than the model's representative printing.
    if hit["layout"] in NON_GAME_LAYOUTS:
        return None
    name = cards.resolve(hit["name"])
    return name if name and cards.card(name).get("paper") else None


def _window(np, scene, center, side):
    """Sample the detector's square at pixel centers, extending the closest edge pixel."""
    height, width = scene.shape[:2]
    offsets = (np.arange(WINDOW_SIZE) - WINDOW_SIZE / 2) * (side / WINDOW_SIZE)
    x = np.clip(offsets + center[0], 0, width - 1)
    y = np.clip(offsets + center[1], 0, height - 1)
    left, top = x.astype(int), y.astype(int)
    right, bottom = np.minimum(left + 1, width - 1), np.minimum(top + 1, height - 1)
    dx = (x - left)[:, None]
    dy = (y - top)[:, None, None]
    upper = scene[top[:, None], left] * (1 - dx) + scene[top[:, None], right] * dx
    lower = scene[bottom[:, None], left] * (1 - dx) + scene[bottom[:, None], right] * dx
    return np.rint(upper * (1 - dy) + lower * dy).astype(np.uint8)


def _usable_quad(quad, orientation, width, height):
    """Reject weak orientation votes, implausible geometry and background detections."""
    if not math.isfinite(orientation) or orientation < MIN_ORIENTATION or len(quad) != 4:
        return False
    if any(not (-.15 * width <= x <= 1.15 * width and -.15 * height <= y <= 1.15 * height)
           for x, y in quad):
        return False
    edges = [(quad[(i + 1) % 4][0] - x, quad[(i + 1) % 4][1] - y)
             for i, (x, y) in enumerate(quad)]
    # The model orders corners clockwise relative to the card's title.
    if any(dx * edges[(i + 1) % 4][1] - dy * edges[(i + 1) % 4][0] <= 0
           for i, (dx, dy) in enumerate(edges)):
        return False
    lengths = [math.hypot(dx, dy) for dx, dy in edges]
    return min(lengths[0] + lengths[2], lengths[1] + lengths[3]) / 2 >= MIN_CARD_EDGE


def _answer(arts, indices, scores, corners, orientation=None):
    """Apply the score and separation tests *before* filtering the other suggestions."""
    if len(scores) < 2 or len(indices) != len(scores) or not all(math.isfinite(s) for s in scores):
        scan_trace.event("artwork-search", outcome="invalid-scores")
        return None
    if any(i < 0 or i >= len(arts) for i in indices):
        scan_trace.event("artwork-search", outcome="invalid-catalogue-indices")
        return None
    strong = scores[0] >= STRONG_SCORE and scores[0] - scores[1] >= STRONG_MARGIN
    cutoff = max(REVIEW_SCORE, scores[0] - STRONG_MARGIN)
    if scores[0] < REVIEW_SCORE:
        outcome = "score-below-review"
    elif arts[indices[0]]["illustration_id"] == BLANK_ILLUSTRATION:
        outcome = "blank-illustration"
    else:
        outcome = "strong" if strong else "review"
    if scan_trace.enabled():
        candidates = []
        for rank, (i, score) in enumerate(zip(indices[:scan_trace.MAX_CHOICES], scores), 1):
            art = arts[i]
            shown = (outcome in ("strong", "review") and (rank == 1 or not strong) and score >= cutoff
                     and art["illustration_id"] != BLANK_ILLUSTRATION)
            candidates.append({k: art[k] for k in ("name", "set", "collector_number")}
                              | {"score": round(float(score), 4), "eligible": bool(shown)})
        scan_trace.event("artwork-search", outcome=outcome, candidates=candidates, corners=corners,
                         cutoff=round(float(cutoff), 4), top_margin=round(float(scores[0] - scores[1]), 4))
    if outcome not in ("strong", "review"):
        return None
    contenders = zip(indices[:1], scores[:1]) if strong else zip(indices, scores)
    candidates = [dict(arts[i], score=float(s)) for i, s in contenders
                  if s >= cutoff and arts[i]["illustration_id"] != BLANK_ILLUSTRATION]
    result = {"confidence": outcome, "corners": corners, "candidates": candidates}
    if orientation is not None:
        result["orientation"] = round(float(orientation), 4)
    return result


def _fills_frame(corners, width, height):
    """Whether the detected card is already larger than a corner tile can accept."""
    xs = [x * width for x, _ in corners]
    ys = [y * height for _, y in corners]
    return max(max(xs) - min(xs), max(ys) - min(ys)) > SCENE_SIZE * .57 * 1.1


def _needs_strong_art(expected_name):
    """Whether downstream printing checks can use front_illustration_id for this card."""
    if not expected_name:
        return True
    try:
        printings = [p for p in cards.printings(expected_name) if scan._paper(p)]
    except cards.INDEX_ERRORS:
        return False
    return len(printings) >= 2


def _same_card(first, second):
    """Overlap the detected locations; repeated tiles can see the same card."""
    def bounds(result):
        xs, ys = zip(*result["corners"])
        return min(xs), min(ys), max(xs), max(ys)

    l1, t1, r1, b1 = bounds(first)
    l2, t2, r2, b2 = bounds(second)
    overlap = max(0, min(r1, r2) - max(l1, l2)) * max(0, min(b1, b2) - max(t1, t2))
    union = (r1 - l1) * (b1 - t1) + (r2 - l2) * (b2 - t2) - overlap
    return overlap >= .55 * union


def _reduce_reflection(np, scene):
    """Estimate locally added white light from the darkest channel in a neighbourhood."""
    from PIL import Image, ImageFilter

    height, width = scene.shape[:2]
    darkest = scene[:, :, :3].min(axis=2)
    # A light streak raises even the darkest channel across a patch. Ignore
    # small specular dots and isolated bright pixels. Preserve the unaltered
    # view for evidence when the brighter patch is part of the illustration.
    with Image.fromarray(darkest) as plane, plane.resize(
            (max(1, width // 4), max(1, height // 4)), Image.Resampling.BILINEAR) as small, \
            small.filter(ImageFilter.MinFilter(3)) as floor:
        if np.percentile(np.asarray(floor), 99) < 145:
            return None
        with floor.resize((width, height), Image.Resampling.BILINEAR) as expanded:
            local = np.asarray(expanded, dtype=np.float32)
    # Allow a normal shadow level before subtracting the light. Clamp the
    # estimate so almost-white regions never blow up quantization noise.
    veil = np.clip((local - 46) * (255 / (255 - 46)), 0, 225)[:, :, None]
    adjusted = scene.copy()
    adjusted[:, :, :3] = np.clip((scene[:, :, :3] - veil) * (255 / (255 - veil)), 0, 255)
    return adjusted


def _decode_scene(np, photo):
    """Decode JPEG/PNG bytes and resize to SCENE_SIZE RGBA using OpenCV when available, else Pillow."""
    ext = accessory_fetch.sniff(photo)
    if ext not in ("jpg", "png"):
        raise ValueError("Unsupported image format")
    dims = accessory_fetch.dimensions(photo, ext)
    if dims is not None and (min(dims) < 16 or max(dims) > 4000):
        scan_trace.event("artwork-detect", outcome="image-size")
        return None
    try:
        import cv2
    except (ImportError, OSError):
        cv2 = None
    if cv2 is not None:
        try:
            buf = np.frombuffer(photo, dtype=np.uint8)
            flags = cv2.IMREAD_COLOR | getattr(cv2, "IMREAD_IGNORE_ORIENTATION", 0)
            bgr = cv2.imdecode(buf, flags)
            if bgr is not None and bgr.ndim == 3 and bgr.shape[2] >= 3:
                src_h, src_w = bgr.shape[:2]
                if min(src_w, src_h) < 16 or max(src_w, src_h) > 4000:
                    scan_trace.event("artwork-detect", outcome="image-size")
                    return None
                scale = SCENE_SIZE / max(src_w, src_h)
                size = (max(1, round(src_w * scale)), max(1, round(src_h * scale)))
                interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
                resized = cv2.resize(bgr[:, :, :3], size, interpolation=interp)
                return cv2.cvtColor(resized, cv2.COLOR_BGR2RGBA)
        except cv2.error:
            pass
    from PIL import Image

    with Image.open(BytesIO(photo), formats=("JPEG", "PNG")) as original:
        if min(original.size) < 16 or max(original.size) > 4000:
            scan_trace.event("artwork-detect", outcome="image-size")
            return None
        scale = SCENE_SIZE / max(original.size)
        size = tuple(max(1, round(n * scale)) for n in original.size)
        with original.convert("RGBA") as rgba, rgba.resize(size, Image.Resampling.LANCZOS) as small:
            return np.asarray(small)


class _Runtime:
    def __init__(self, directory):
        # These packages belong to the optional install. Normal scans still work without them.
        import numpy as np
        import onnxruntime as ort

        self.np = np
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.detector, self.embedder, self.search = (
            scan_ort.create_session(directory / filename, options, ort_module=ort)
            for filename in ("detector.onnx", "embed.onnx", "search.onnx"))
        fields = ("name", "illustration_id", "set", "collector_number", "face", "layout")
        with (directory / "arts.json").open(encoding="utf-8") as gallery:
            self.arts = [{key: row[key] for key in fields} for row in json.load(gallery)]
        self.mask = np.ones(len(self.arts), dtype=np.float32)

    def _detect_window(self, scene, center, side):
        window = _window(self.np, scene, center, side)
        quad, up, midpoint, short_edge = self.detector.run(None, {"window": window})
        scale = side / WINDOW_SIZE
        origin = self.np.asarray(center, dtype=self.np.float32) - side / 2
        return (quad * scale + origin, float(self.np.linalg.norm(up)) / 4,
                midpoint * scale + origin, float(short_edge.item()) * scale)

    def _search_window(self, scene, start, side, *, tile=False):
        height, width = scene.shape[:2]
        _, _, center, short_edge = self._detect_window(scene, start, side)
        if not (self.np.isfinite(center).all() and math.isfinite(short_edge) and short_edge > 0):
            scan_trace.event("artwork-detect", outcome="no-initial-outline")
            return None
        # Recenter on the detection, with a card filling ~60% of the refined window.
        quad, orientation, _, _ = self._detect_window(scene, center, max(64, short_edge * (88 / 63) / .6))
        if not _usable_quad(quad, orientation, width, height):
            scan_trace.event("artwork-detect", outcome="unusable-outline",
                             orientation=round(orientation, 4) if math.isfinite(orientation) else None)
            return None
        if tile:
            # A tile is looking for a smaller physical card missed by the whole
            # scene. Ignore a detector wandering into another tile, or zooming
            # into the artwork of a large card already in the frame.
            midpoint = quad.mean(axis=0)
            if (max(abs(midpoint - start)) > side * .42 or
                    max(self.np.ptp(quad, axis=0)) > side * 1.1):
                return None
        scan_trace.event("artwork-detect", outcome="outline-found", orientation=round(orientation, 4))
        embedding, = self.embedder.run(None, {"scene": scene, "quad": quad})
        indices, scores = self.search.run(None, {"embeddings": embedding, "mask": self.mask})
        corners = tuple((float(x) / width, float(y) / height) for x, y in quad)
        return _answer(self.arts, indices, scores, corners, orientation)

    def warm(self):
        """Run one dummy detector+embed+search pass so CUDA/cuDNN and ORT kernels compile before the first scan."""
        scene = self.np.zeros((SCENE_SIZE, 460, 4), dtype=self.np.uint8)
        window = _window(self.np, scene, (230.0, SCENE_SIZE / 2), SCENE_SIZE)
        self.detector.run(None, {"window": window})
        quad = self.np.array([[100.0, 80.0], [360.0, 80.0], [360.0, 560.0], [100.0, 560.0]], dtype=self.np.float32)
        embedding, = self.embedder.run(None, {"scene": scene, "quad": quad})
        self.search.run(None, {"embeddings": embedding, "mask": self.mask})

    def identify(self, photo, *, expected_name=None):
        scene = _decode_scene(self.np, photo)
        if scene is None:
            return None
        height, width = scene.shape[:2]
        center = (width / 2, height / 2)
        initial = self._search_window(scene, center, SCENE_SIZE)
        if initial and initial["confidence"] == "strong":
            return initial
        expected_match = bool(expected_name and initial and initial["candidates"]
                              and card_name(initial["candidates"][0]) == expected_name)
        if expected_match and len(initial["candidates"]) == 1 and not _needs_strong_art(expected_name):
            return initial

        # Measure the luminance range, ignoring isolated highlights and black
        # pixels. One common transfer function preserves colour differences.
        dots = scene[::6, ::6, :3]
        luma = dots @ self.np.array([.299, .587, .114])
        low, high = self.np.percentile(luma, (1, 99.5))
        if high - low < 12:
            return initial  # stretching a nearly uniform frame amplifies noise
        if high - low < 110:
            lut = self.np.clip((self.np.arange(256) - low) * 235 / (high - low) + 8, 0, 255)
            adjusted = scene.copy()
            adjusted[:, :, :3] = lut.astype(self.np.uint8)[scene[:, :, :3]]
            source = "exposure"
        else:
            adjusted = _reduce_reflection(self.np, scene)
            source = "reflection"
        if adjusted is not None:
            scan_trace.event("artwork-retry", source=source)
            scene = adjusted
            corrected = self._search_window(scene, center, SCENE_SIZE)
            # Enhancement can make a background texture resemble artwork.
            # Keep suggestions seen only after enhancement to strong matches.
            if corrected and corrected["confidence"] == "strong":
                if initial and not _same_card(initial, corrected):
                    return initial
                return corrected

        # Corner tiles only recover small/distant cards; skip them when the card
        # already fills the frame or already localized the expected card's corners.
        if initial and (_fills_frame(initial["corners"], width, height) or expected_match):
            return initial

        # A distant card in a corner occupies too little of the model's first
        # window to predict an outline. Check overlapping smaller windows.
        # Keep all locations in scene coordinates for downstream footer reads.
        scan_trace.event("artwork-retry", source="tiles")
        match = None
        for x in (.26, .74):
            for y in (.26, .74):
                hit = self._search_window(scene, (width * x, height * y), SCENE_SIZE * .57, tile=True)
                if not hit or hit["confidence"] != "strong":
                    continue
                if initial and not _same_card(initial, hit):
                    return initial
                if match and (hit["candidates"][0]["illustration_id"] != match["candidates"][0]["illustration_id"]
                              or not _same_card(match, hit)):
                    scan_trace.event("artwork-retry", outcome="multiple-cards")
                    return initial
                if not match or hit["candidates"][0]["score"] > match["candidates"][0]["score"]:
                    match = hit
        return match or initial


def _runtime():
    """Load only a verified installation. An install or repair takes effect on the next scan."""
    global _loaded, _generation, _retry_at
    directory = scan_model.MODEL_DIR
    with _load_lock:
        try:
            stamps = []
            for name, (size, _) in scan_model.ASSETS.items():
                stat = (directory / name).stat()
                if stat.st_size != size:
                    return None
                stamps.append(stat.st_mtime_ns)
        except OSError:
            return None
        generation = (directory, tuple(stamps))
        if generation == _generation and (_loaded is not None or time.monotonic() < _retry_at):
            return _loaded
        _generation, _loaded = generation, None
        try:
            if scan_model.verified(directory):
                _loaded = _Runtime(directory)
        except Exception as error:  # noqa: BLE001 - native loaders define backend-specific exceptions
            logging.getLogger(__name__).warning("Could not load the local visual scanner (%s).", type(error).__name__)
        _retry_at = time.monotonic() + 60
        return _loaded


def available():
    """Whether this process can use the installed local gallery and all three ONNX graphs."""
    return _runtime() is not None


def warm():
    """Load the visual runtime and run one dummy inference pass so GPU/ORT kernels are warm."""
    global _warmed_runtime
    if not available():
        return False
    runtime = _runtime()
    if runtime is None:
        return False
    with _scan_lock:
        if _warmed_runtime is runtime:
            return True
        try:
            runtime.warm()
        except Exception as error:  # noqa: BLE001 - best-effort warmup never breaks scans
            logging.getLogger(__name__).debug("Visual scan warm-up skipped (%s).", type(error).__name__)
            return False
        _warmed_runtime = runtime
        return True


def identify(photo, *, expected_name=None):
    """Return ranked illustration evidence, or None if unavailable or the photo cannot identify a card."""
    if not isinstance(photo, bytes) or not photo or len(photo) > 4 * 1024 * 1024:
        scan_trace.event("artwork-detect", outcome="invalid-image")
        return None
    runtime = _runtime()
    if runtime is None:
        scan_trace.event("artwork-detect", outcome="model-unavailable")
        return None
    with _scan_lock:
        try:
            return runtime.identify(photo, expected_name=expected_name)
        except Exception as error:  # noqa: BLE001 - a native inference or decode error leaves OCR usable
            scan_trace.event("artwork-detect", outcome="inference-or-decode-failed")
            logging.getLogger(__name__).debug("Visual scan unavailable for this image (%s).", type(error).__name__)
            return None
