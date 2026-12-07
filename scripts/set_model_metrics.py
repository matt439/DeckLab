"""Calibration on synthetic tuning examples and reporting on separate held-out examples."""
from collections import Counter, defaultdict
from statistics import NormalDist

import numpy as np


def partition_validation(rows, seed):
    """Halve each stratum and keep all variants of an unsupported identity in one partition."""
    if len(rows) < 2:
        raise ValueError("Validation needs at least two examples.")
    rng = np.random.default_rng(seed)
    groups = defaultdict(lambda: defaultdict(list))
    identities = defaultdict(list)
    for index, row in enumerate(rows):
        label = row["label"]
        kind = row.get("negative_kind", "") if label == "_unreadable" else ""
        if label == "_unreadable" and row.get("unsupported_identity"):
            identities[row["unsupported_identity"]].append(index)
        else:
            groups[label][kind, row["condition"]].append(index)
    tune, holdout = [], []
    singletons = []
    for label in sorted(groups):
        odd = []
        for condition in sorted(groups[label]):
            indices = np.asarray(groups[label][condition], dtype=np.intp)
            rng.shuffle(indices)
            pairs = len(indices) // 2
            tune.extend(indices[:pairs])
            holdout.extend(indices[pairs:2 * pairs])
            odd.extend(indices[2 * pairs:])
        rng.shuffle(odd)
        if sum(map(len, groups[label].values())) == 1:
            singletons.extend(odd)
        else:
            # Alternate the extra row in an odd-sized class so the overall halves stay balanced.
            count = (len(odd) + int(len(tune) < len(holdout))) // 2
            tune.extend(odd[:count])
            holdout.extend(odd[count:])
    rng.shuffle(singletons)
    for index in singletons:
        (tune if len(tune) < len(holdout) else holdout).append(index)
    # Place large identity groups first. Prefer the partition which balances the
    # affected negative kinds, then the smaller partition when both fit equally.
    blocks = [identities[name] for name in sorted(identities)]
    rng.shuffle(blocks)
    balance = Counter()
    for batch in sorted(blocks, key=len, reverse=True):
        amounts = Counter(rows[i].get("negative_kind", "") for i in batch)
        tune_cost = sum(abs(balance[k] + n) for k, n in amounts.items())
        hold_cost = sum(abs(balance[k] - n) for k, n in amounts.items())
        if (tune_cost, len(tune)) <= (hold_cost, len(holdout)):
            tune.extend(batch)
            balance.update(amounts)
        else:
            holdout.extend(batch)
            balance.subtract(amounts)
    if not tune or not holdout:
        raise ValueError("Validation needs at least two independent examples or identities.")
    return np.asarray(sorted(tune), dtype=np.intp), np.asarray(sorted(holdout), dtype=np.intp)


def _data(logits, truth, labels):
    labels = list(labels)
    x = np.asarray(logits, dtype=np.float64)
    y = np.asarray(truth)
    if (x.ndim != 2 or y.ndim != 1 or x.shape != (len(y), len(labels)) or not len(y) or not labels
            or len(set(labels)) != len(labels) or not np.isfinite(x).all()):
        raise ValueError("Expected finite logits [rows, classes], one target per row and unique class labels.")
    if y.dtype.kind not in "iu":
        positions = {label: i for i, label in enumerate(labels)}
        try:
            y = np.array([positions[label] for label in y], dtype=np.intp)
        except KeyError as e:
            raise ValueError(f"Unknown target label {e.args[0]!r}.") from e
    if np.any(y < 0) or np.any(y >= len(labels)):
        raise ValueError("Target class index out of range.")
    unknown = labels.index("_unreadable") if "_unreadable" in labels else -1
    return x - x.max(axis=1, keepdims=True), y, unknown


def _probabilities(centered, temperature):
    if not np.isfinite(temperature) or temperature <= 0:
        raise ValueError("Temperature must be positive and finite.")
    exp = np.exp(centered / temperature)
    return exp / exp.sum(axis=1, keepdims=True)


def _temperature(centered, y):
    """NLL is convex in inverse temperature; bisect its derivative on [1/20, 20]."""
    if not centered.any():
        return 1.0
    correct = centered[np.arange(len(y)), y]
    low, high = 0.05, 20.0
    for _ in range(24):
        inverse = (low + high) / 2
        probs = _probabilities(centered, 1 / inverse)
        derivative = (np.einsum("ij,ij->i", probs, centered) - correct).mean()
        if derivative > 0:
            high = inverse
        else:
            low = inverse
    return float(1 / ((low + high) / 2))


def _wilson_lower(successes, totals):
    z = NormalDist().inv_cdf(0.95)  # one-sided 95% Wilson interval
    p = successes / totals
    margin = z * np.sqrt(p * (1 - p) / totals + z**2 / (4 * totals**2))
    return (p + z**2 / (2 * totals) - margin) / (1 + z**2 / totals)


def _unknown_masks(y, unknown, groups):
    groups = np.asarray(groups)
    if groups.shape != y.shape:
        raise ValueError("Supply one unknown-group name per row.")
    unknown_truth = y == unknown
    return {name: unknown_truth & (groups == name) for name in sorted(set(groups[unknown_truth])) if name}


def _false_upper(false_votes, total):
    # Complement the one-sided lower bound for correctly rejected examples.
    return np.clip(1 - _wilson_lower(total - false_votes, total), 0, 1)


def calibrate(logits, truth, labels, min_precision=0.98, unknown_groups=None, max_false_vote=0.05):
    """Choose maximum tuning coverage meeting all Wilson criteria; 1.0 disables votes."""
    if not 0 < min_precision <= 1:
        raise ValueError("min_precision must be in (0, 1].")
    if not 0 <= max_false_vote <= 1:
        raise ValueError("max_false_vote must be in [0, 1].")
    centered, y, unknown = _data(logits, truth, labels)
    masks = _unknown_masks(y, unknown, unknown_groups) if unknown_groups is not None else {}
    temperature = _temperature(centered, y)
    probs = _probabilities(centered, temperature)
    predicted = centered.argmax(axis=1)
    known = np.flatnonzero(predicted != unknown)
    scores = np.minimum(probs.max(axis=1), np.nextafter(1.0, 0.0))
    ordered = known[np.argsort(-scores[known], kind="stable")]
    if not len(ordered) or (unknown_groups is not None and not masks):
        return temperature, 1.0
    # A threshold admits every tied score. Evaluate only complete tied groups.
    ranked = scores[ordered]
    ends = np.flatnonzero(np.r_[ranked[:-1] != ranked[1:], True])
    successes = np.cumsum(predicted[ordered] == y[ordered])[ends]
    viable = ends[_wilson_lower(successes, ends + 1) >= min_precision]
    for mask in masks.values():
        total = int(mask.sum())
        group_scores = np.sort(scores[mask & (predicted != unknown)])
        # searchsorted(left) counts every score tied at the candidate cutoff.
        false_votes = len(group_scores) - np.searchsorted(group_scores, ranked[viable], side="left")
        viable = viable[_false_upper(false_votes, total) <= max_false_vote]
    return temperature, float(ranked[viable[-1]]) if len(viable) else 1.0


def unknown_report(logits, truth, labels, groups, temperature, threshold):
    """Known-label votes on unreadable truth, measured separately for each named group."""
    if not 0 <= threshold <= 1:
        raise ValueError("Threshold must be in [0, 1].")
    centered, y, unknown = _data(logits, truth, labels)
    masks = _unknown_masks(y, unknown, groups)
    scores = _probabilities(centered, temperature).max(axis=1)
    accepted = (threshold < 1) & (centered.argmax(axis=1) != unknown) & (scores >= threshold)
    report = {}
    for group, mask in masks.items():
        n, votes = int(mask.sum()), int(accepted[mask].sum())
        report[str(group)] = {"count": n, "false_votes": votes, "false_vote_rate": votes / n,
                              "false_vote_upper95": float(_false_upper(votes, n))}
    return report


def _ratio(numerator, denominator):
    return float(numerator / denominator) if denominator else None


def _summary(y, predicted, correct3, accepted, unknown):
    right = predicted == y
    known = y != unknown
    count, known_count = len(y), int(known.sum())
    unreadable = count - known_count
    votes, wrong = int(accepted.sum()), int((accepted & ~right).sum())
    return {"count": count, "top1": _ratio(right.sum(), count), "top3": _ratio(correct3.sum(), count),
            "known_count": known_count, "known_top1": _ratio((right & known).sum(), known_count),
            "known_top3": _ratio((correct3 & known).sum(), known_count), "accepted_count": votes,
            "accepted_precision": _ratio(votes - wrong, votes), "accepted_wrong": wrong,
            "coverage": _ratio(votes, count), "wrong_coverage": _ratio(wrong, count),
            "unreadable_count": unreadable, "unreadable_recall": _ratio((right & ~known).sum(), unreadable),
            "unreadable_accepted": int((accepted & ~known).sum())}


def evaluate(logits, truth, labels, conditions, temperature, threshold):
    """Return JSON-safe counts, fractions and confidence metrics; undefined ratios are null."""
    labels = list(labels)
    centered, y, unknown = _data(logits, truth, labels)
    conditions = np.asarray(conditions)
    if conditions.shape != y.shape or not 0 <= threshold <= 1:
        raise ValueError("Supply one condition per row and a threshold in [0, 1].")
    probs = _probabilities(centered, temperature)
    order = np.argsort(-centered, axis=1, kind="stable")[:, :3]
    predicted = order[:, 0]
    correct3 = (order == y[:, None]).any(axis=1)
    scores = probs.max(axis=1)
    accepted = (threshold < 1) & (predicted != unknown) & (scores >= threshold)
    metrics = _summary(y, predicted, correct3, accepted, unknown)
    metrics["by_condition"] = {}
    for name in sorted(set(conditions)):
        mask = conditions == name
        metrics["by_condition"][str(name)] = _summary(y[mask], predicted[mask], correct3[mask],
                                                     accepted[mask], unknown)
    totals = np.bincount(y, minlength=len(labels))
    correct = np.bincount(y[y == predicted], minlength=len(labels))
    represented = totals > 0
    metrics["class_support"] = {"represented": int(represented.sum()), "total": len(labels),
                                "min": int(totals.min()), "max": int(totals.max())}
    metrics["macro_top1"] = float((correct[represented] / totals[represented]).mean())
    scaled = centered / temperature
    metrics["nll"] = float((np.log(np.exp(scaled).sum(axis=1)) - scaled[np.arange(len(y)), y]).mean())
    bins = np.minimum((scores * 10).astype(int), 9)
    metrics["ece"] = float(sum(abs((scores[bins == i] - (predicted == y)[bins == i]).sum())
                               for i in range(10)) / len(y))
    confusion = Counter((labels[a], labels[b]) for a, b in zip(y, predicted) if a != b)
    metrics["top_confusions"] = [{"actual": a, "predicted": b, "count": n}
                                 for (a, b), n in confusion.most_common(12)]
    return metrics
