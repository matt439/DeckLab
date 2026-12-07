"""Score the visible set code and expansion symbol for explicit printing review on CPU."""
import hashlib
import json
import logging
import math
from functools import lru_cache
from pathlib import Path

from . import scan_set_crops, set_model_bundle
from .accessory_fetch import MAX_IMAGE

SIZES = {"code": (128, 48), "symbol": (160, 96)}
UNREADABLE = "_unreadable"
# These products can reproduce an older card face without encoding its source
# set in their catalogue number. A matching illustration leaves a possible twin.
STAMPED_REPRINTS = {"mb1", "fmb1", "mb2", "mbc"}


@lru_cache(maxsize=2)
def _load(directory, stamps):
    """Cache by files as well as directory so replacing a trained pair takes effect."""
    try:
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        models = {}
        for task, (width, height) in SIZES.items():
            meta = json.loads((directory / f"{task}.json").read_text(encoding="utf-8"))
            graph = directory / f"{task}.onnx"
            with graph.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != meta["sha256"]:
                    raise ValueError("Mismatched graph and class map")
            labels = meta["labels"]
            if (meta.get("version") != 1 or meta.get("task") != task
                    or not isinstance(labels, list) or UNREADABLE not in labels or len(labels) < 2
                    or not all(isinstance(item, str) and item for item in labels)
                    or len(set(labels)) != len(labels) or meta["size"] != [width, height]
                    or not math.isfinite(meta["temperature"]) or meta["temperature"] <= 0
                    or not 0 <= meta["min_confidence"] <= 1):
                raise ValueError("Invalid set classifier metadata")
            aliases = meta.get("aliases", {})
            if task == "symbol" and any(not isinstance(aliases.get(label), list) or not aliases[label]
                                        or not all(isinstance(code, str) and code.isalnum() for code in aliases[label])
                                        for label in labels if label != UNREADABLE):
                raise ValueError("Missing expansion symbol identities")
            session = ort.InferenceSession(str(graph), sess_options=options, providers=["CPUExecutionProvider"])
            source, = session.get_inputs()
            output, = session.get_outputs()
            if (source.name != "image" or source.type != "tensor(float)" or source.shape[1:] != [3, height, width]
                    or output.name != "logits" or len(output.shape) != 2 or output.shape[-1] != len(labels)):
                raise ValueError("Incompatible set classifier graph")
            models[task] = session, meta
        return models
    except Exception as error:  # native loaders have platform-specific errors; other review evidence stays usable
        # lru_cache keeps successful sessions. A dependency installed later, or
        # a temporary native failure, can recover on a subsequent review.
        raise ValueError(f"Set classifiers unavailable ({type(error).__name__})") from error


def _models(directory):
    directory = Path(directory) if directory is not None else set_model_bundle.installed_directory()
    if directory is None:
        return {}
    try:
        stamps = []
        for task in SIZES:
            for ext in ("onnx", "json"):
                stat = (directory / f"{task}.{ext}").stat()
                stamps.append((stat.st_size, stat.st_mtime_ns))
        return _load(directory, tuple(stamps))
    except OSError:
        return {}
    except ValueError as error:
        logging.getLogger(__name__).debug("%s", error)
        return {}


def _scores(patch, session, meta):
    import numpy as np

    image = np.ascontiguousarray(patch.transpose(2, 0, 1)[None], dtype=np.float32) / 255
    logits, = session.run(["logits"], {"image": image})
    if logits.shape != (1, len(meta["labels"])) or not np.isfinite(logits).all():
        return []
    centered = logits[0].astype(np.float64) - logits.max()
    weights = np.exp(centered / meta["temperature"])
    return sorted(zip(meta["labels"], (weights / weights.sum()).tolist()), key=lambda item: -item[1])


def available(directory=None):
    """Whether the local scanner can extract patches and run both classifiers on CPU."""
    if not _models(directory):
        return False
    try:
        import cv2  # noqa: F401
        from PIL import Image  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


def _predict(photo, corners, directory):
    if not isinstance(photo, bytes) or not 0 < len(photo) <= MAX_IMAGE:
        return {}, {}
    models = _models(directory)
    if not models:
        return {}, {}
    scores = {}
    try:
        patches = scan_set_crops.patches(photo, corners)
    except Exception as error:
        logging.getLogger(__name__).debug("Set regions unavailable for this scan (%s).", type(error).__name__)
        return {}, models
    for task, patch in patches.items():
        try:
            session, meta = models[task]
            ranked = _scores(patch, session, meta)
            if ranked:
                scores[task] = ranked
        except Exception as error:  # a platform-specific inference failure leaves the other cue usable
            logging.getLogger(__name__).debug("Set classification unavailable for %s (%s).", task, type(error).__name__)
    return scores, models


def predict(photo, corners, *, directory=None):
    """Per-cue calibrated probabilities, including the unreadable class (used for offline evaluation)."""
    return _predict(photo, corners, directory)[0]


def evidence(photo, corners, *, directory=None):
    """Return each independently usable cue's set codes; calibration happens before candidate filtering."""
    scores, models = _predict(photo, corners, directory)
    result = {}
    for task, ranked in scores.items():
        label, confidence = ranked[0]
        meta = models[task][1]
        threshold = meta["min_confidence"]
        if label == UNREADABLE or threshold == 1 or confidence < threshold:
            continue
        result[task] = (label.lower(),) if task == "code" else tuple(meta["aliases"][label])
    return result


def printed_identity(key):
    """The List can preserve the original set code, symbol and footer number."""
    code, number = key
    if code == "plst" and "-" in number:
        code, number = number.lower().split("-", 1)
    return code, number


def promote(ranked, by_key, cues, art=None):
    """Candidate printing -> supporting cues. Preserve ambiguous shared marks and reference order."""
    if not cues:
        return {}
    illustration = (art or {}).get("illustration_id")
    candidates = {}
    for key in dict.fromkeys([*ranked, *by_key]):
        p = by_key[key]
        known_art = {p.get(field) for field in ("illustration_id", "illustration_id_back", "illustration_id_front_alt")}
        known_art.discard(None)
        if not illustration or not known_art or illustration in known_art:
            candidates[key] = printed_identity(key)[0]
    # An incomplete code may look like a real set that never printed this
    # card. It cannot veto an independently usable symbol (or vice versa).
    possible = set(candidates.values())
    observed = {cue: possible.intersection(codes) for cue, codes in cues.items()}
    applicable = {cue: codes for cue, codes in observed.items() if codes}
    if not applicable:
        return {}
    compatible = set.intersection(*applicable.values())
    direct = {key: tuple(applicable) for key, code in candidates.items() if code in compatible}
    images = {by_key[key].get("illustration_id") for key in direct} - {None}
    twins = {key: ("reprint",) for key in candidates if key[0] in STAMPED_REPRINTS
             and key not in direct and by_key[key].get("illustration_id") in images}
    matches = {**direct, **twins}
    return {key: matches[key] for key in dict.fromkeys([*ranked, *matches]) if key in matches}
