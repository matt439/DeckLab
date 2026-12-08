"""Score the visible set code and expansion symbol for explicit printing review on CPU."""
import hashlib
import json
import logging
import math
from functools import lru_cache
from collections import defaultdict
from pathlib import Path

from . import scan_set_crops, set_model_bundle
from .accessory_fetch import MAX_IMAGE

SIZES = {"code": (128, 48), "symbol": (160, 96)}
UNREADABLE = "_unreadable"
ABSENT = "_absent"
SPECIAL = {UNREADABLE, ABSENT}
# These products can reproduce an older card face without encoding its source
# set in their catalogue number. A matching illustration leaves a possible twin.
STAMPED_REPRINTS = {"mb1", "fmb1", "mb2", "mbc"}

# Also usable on an installation without trained models or a registry.
EARLY_NAMES = {"lea": "Limited Edition Alpha", "leb": "Limited Edition Beta", "2ed": "Unlimited Edition",
               "3ed": "Revised Edition", "4ed": "Fourth Edition", "5ed": "Fifth Edition",
               "fbb": "Foreign Black Border", "4bb": "Fourth Edition Foreign Black Border",
               "sum": "Summer Magic / Edgar", "ced": "Collectors' Edition", "cei": "Intl. Collectors' Edition"}


def set_name(code, printing, registry):
    return printing.get("set_name") or registry.get(code, {}).get("name") or EARLY_NAMES.get(code, code.upper())


@lru_cache(maxsize=2)
def _catalogue(path, stamp):
    with path.open(encoding="utf-8") as stream:
        registry = json.load(stream)
    sets = registry["sets"]
    if registry.get("schema") != 1 or not isinstance(sets, dict) or not sets or not all(
            isinstance(row, dict) and isinstance(row.get("symbol"), dict) and isinstance(row.get("footer"), dict)
            for row in sets.values()):
        raise ValueError("Invalid paper set catalogue")
    return registry


def catalogue(directory=None):
    """The installed classifiers' catalogue. Standalone and legacy installations can lack it."""
    directory = Path(directory) if directory is not None else set_model_bundle.installed_directory()
    if directory is None:
        return {}
    path = directory / "paper-set-catalogue.json"
    try:
        stat = path.stat()
        return _catalogue(path, (stat.st_size, stat.st_mtime_ns))["sets"]
    except (KeyError, OSError, TypeError, ValueError):
        return {}


def _bind_catalogue(meta, directory, task):
    """Separate attested physical families from tentative printed-word or catalogue-icon matches."""
    directory = Path(directory)
    path = directory / "paper-set-catalogue.json"
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != meta["catalogue_sha256"]:
            raise ValueError("Classifiers and paper set catalogue differ")
    stat = path.stat()
    registry = _catalogue(path, (stat.st_size, stat.st_mtime_ns))
    aliases = defaultdict(list)
    tentative = defaultdict(set)
    for code, record in registry["sets"].items():
        cue = record["symbol" if task == "symbol" else "footer"]
        for family in cue["families"]:
            label = (registry["symbol_assets"].get(family, {}).get("label") if task == "symbol"
                     else family.lower())
            if label and code not in aliases[label]:
                aliases[label].append(code)
        if task == "code" and cue["status"] == "uncertain":
            tentative[code].add(code)
    if task == "symbol":
        for icon in registry.get("catalogue_icons", {}).values():
            if icon.get("label"):
                tentative[icon["label"]].update(code for code in icon["sets"]
                    if registry["sets"][code]["symbol"]["status"] == "uncertain")
    return {**meta, "aliases": {label: [code for code in values if code in aliases[label]]
                                for label, values in meta.get("aliases", {}).items()},
            "catalogue_matches": {label: sorted(codes) for label, codes in tentative.items()}}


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
            expanded = bool(meta.get("catalogue_sha256"))
            if ABSENT in labels:
                if (not 0 <= meta["min_absence_confidence"] <= 1 or not expanded
                        or not isinstance(aliases, dict)):
                    raise ValueError("Invalid absence calibration or catalogue")
            if not isinstance(aliases, dict) or any(
                label not in labels or label in SPECIAL or not isinstance(values, list) or (not values and not expanded)
                or not all(isinstance(code, str) and code.isalnum() for code in values)
                for label, values in aliases.items()
            ):
                raise ValueError("Invalid visible set code aliases")
            if task == "symbol" and any(label not in aliases for label in labels if label not in SPECIAL):
                raise ValueError("Missing expansion symbol identities")
            if expanded:
                meta = _bind_catalogue(meta, directory, task)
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
        path = directory / "paper-set-catalogue.json"
        if path.exists():
            stat = path.stat()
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
        return {}, {}, set()
    models = _models(directory)
    if not models:
        return {}, {}, set()
    scores = {}
    absence_capable = set()
    try:
        if any(ABSENT in meta.get("labels", ()) for _, meta in models.values()):
            patches, absence_capable = scan_set_crops.cue_patches(photo, corners)
        else:
            patches = scan_set_crops.patches(photo, corners)
    except Exception as error:
        logging.getLogger(__name__).debug("Set regions unavailable for this scan (%s).", type(error).__name__)
        return {}, models, set()
    for task, patch in patches.items():
        try:
            session, meta = models[task]
            ranked = _scores(patch, session, meta)
            if ranked:
                scores[task] = ranked
        except Exception as error:  # a platform-specific inference failure leaves the other cue usable
            logging.getLogger(__name__).debug("Set classification unavailable for %s (%s).", task, type(error).__name__)
    return scores, models, absence_capable


def predict(photo, corners, *, directory=None):
    """Per-cue calibrated probabilities, including the unreadable class (used for offline evaluation)."""
    return _predict(photo, corners, directory)[0]


def classify_scores(scores, models, absence_capable):
    """Interpret calibrated labels only after confirming that the appropriate physical region was sampled."""
    votes = {}
    observed = {}
    states = dict.fromkeys(models, "unreadable")
    for task, ranked in scores.items():
        label, confidence = ranked[0]
        meta = models[task][1]
        if task in absence_capable:
            absence_threshold = meta.get("min_absence_confidence", 1)
            if label == ABSENT and absence_threshold < 1 and confidence >= absence_threshold:
                states[task] = "absent"
            continue
        threshold = meta["min_confidence"]
        if label in SPECIAL or threshold == 1 or confidence < threshold:
            continue
        states[task] = "present"
        observed[task] = {"label": label, "confidence": confidence,
                          "catalogue_matches": list(meta.get("catalogue_matches", {}).get(label, ()))}
        aliases = meta.get("aliases", {}).get(label, ())
        if task == "code" and not meta.get("catalogue_sha256") and not aliases:
            aliases = (label.lower(),)
        if aliases:
            votes[task] = tuple(aliases)
    if (states.get("symbol") == "unreadable" and states.get("code") == "absent"
            and {"symbol", "code"} <= absence_capable and scores.get("symbol")):
        label, confidence = scores["symbol"][0]
        # The symbol locator positively resolved the type-line lettering, the
        # frame edges and continuous paper where the mark goes. A separately
        # resolved legacy artist-credit panel, classified as lacking a footer
        # code, corroborates this interpretation when the symbol classifier
        # itself can only say unreadable. Neither a failed crop nor a voted
        # symbol is allowed to support this second route.
        symbol_meta = models["symbol"][1]
        if ((label in SPECIAL or confidence < symbol_meta["min_confidence"])
                and symbol_meta.get("min_absence_confidence", 1) < 1):
            states["symbol"] = "absent"
            observed["symbol"] = {"label": label, "confidence": confidence, "catalogue_matches": [],
                                  "absence_basis": "clear_type_line_and_legacy_footer"}
    return votes, states, observed


def inspect_details(photo, corners=None, *, directory=None):
    """Return physical set votes, cue states and observed labels from the same model passes."""
    return classify_scores(*_predict(photo, corners, directory))


def inspect(photo, corners=None, *, directory=None):
    """Positive catalogue votes and a physical state per cue; unlocalized regions stay unreadable."""
    votes, states, _ = inspect_details(photo, corners, directory=directory)
    return votes, states


def evidence(photo, corners, *, directory=None):
    """Return only positive votes, for existing callers ranking possible printings."""
    return inspect(photo, corners, directory=directory)[0]


def printed_identity(key):
    """The List can preserve the original set code, symbol and footer number."""
    code, number = key
    if code == "plst" and "-" in number:
        code, number = number.lower().split("-", 1)
    return code, number


def may_reproduce_front(key):
    """Whether a Mystery Booster printing may preserve another edition's printed marks."""
    code, number = key
    # Wizards' MB2 checklist numbers 1–264 are the white-border, Future Sight
    # and acorn slots. They have their own printed edition, even with reused art.
    # https://magic.wizards.com/en/news/feature/whats-inside-mystery-booster-2
    # https://media.wizards.com/2024/downloads/card-sets/MB2_Cardlist_08192024.pdf
    if code == "mb2" and number.isdecimal() and 1 <= int(number) <= 264:
        return False
    return code in STAMPED_REPRINTS


def _same_art(p, illustration):
    known = {p.get(field) for field in ("illustration_id", "illustration_id_back", "illustration_id_front_alt")} - {None}
    return not illustration or not known or illustration in known


def unmarked_printings(by_key, art=None, *, directory=None):
    """Actual paper printings of this name that can have an empty expansion-symbol position."""
    sets = catalogue(directory)
    illustration = (art or {}).get("illustration_id")
    found = set()
    for key, p in by_key.items():
        code, _ = printed_identity(key)
        if not _same_art(p, illustration) or (code == "5ed" and p.get("lang") == "zhs"):
            continue
        symbol = sets.get(code, {}).get("symbol", {})
        if code in STAMPED_REPRINTS:
            continue  # This set's mixed treatments alone cannot establish an unmarked front.
        if code in EARLY_NAMES or symbol.get("can_be_absent") is True:
            found.add(key)
    illustrations = {by_key[key].get("illustration_id") for key in found} - {None}
    found.update(key for key, p in by_key.items() if may_reproduce_front(key)
                 and p.get("illustration_id") in illustrations and _same_art(p, illustration))
    return sorted(found, key=lambda key: (by_key[key].get("released_at") or "", key))


def footer_identity(key, registry):
    """Possible visible collector-line words and catalogue number for a known paper printing."""
    code, number = printed_identity(key)
    row = registry.get(code)
    if not row:
        return (code,), number
    footer = row["footer"]
    families = footer.get("printing_families", {}).get(number, footer.get("general_families", footer["families"]))
    words = tuple(word.lower() for word in families)
    if (row.get("set_type") == "promo" and row.get("parent") in words and number.lower().endswith(("p", "s"))
            and number[:-1].isdigit()):
        number = number[:-1]
    return words, number


def promote(ranked, by_key, cues, art=None, *, observed=None, registry=None):
    """Candidate printing -> supporting cues. Preserve ambiguous shared marks and reference order."""
    if not cues:
        return {}
    illustration = (art or {}).get("illustration_id")
    candidates = {}
    for key in dict.fromkeys([*ranked, *by_key]):
        p = by_key[key]
        if _same_art(p, illustration):
            candidates[key] = printed_identity(key)[0]
    # An incomplete code may look like a real set that never printed this
    # card. It cannot veto an independently usable symbol (or vice versa).
    literal = (observed or {}).get("code", {}).get("label")
    matches = {}
    for cue, codes in cues.items():
        keys = {key for key, code in candidates.items() if code in codes}
        if cue == "code" and literal and registry:
            keys = {key for key in keys if literal in footer_identity(key, registry)[0]}
        matches[cue] = keys
    applicable = {cue: keys for cue, keys in matches.items() if keys}
    if not applicable:
        return {}
    compatible = set.intersection(*applicable.values())
    direct = {key: tuple(applicable) for key in candidates if key in compatible}
    images = {by_key[key].get("illustration_id") for key in direct} - {None}
    twins = {key: ("reprint",) for key in candidates if may_reproduce_front(key)
             and key not in direct and by_key[key].get("illustration_id") in images}
    matches = {**direct, **twins}
    return {key: matches[key] for key in dict.fromkeys([*ranked, *matches]) if key in matches}
