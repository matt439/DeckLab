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
    x = np.array(logits, dtype=np.float64, copy=True)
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
    absent = labels.index("_absent") if "_absent" in labels else -1
    x -= x.max(axis=1, keepdims=True)
    return x, y, unknown, absent


def _scores(centered, temperature):
    """Top class probability. Only the per-row normalizer is needed for the winner."""
    if not np.isfinite(temperature) or temperature <= 0:
        raise ValueError("Temperature must be positive and finite.")
    scores = np.empty(len(centered))
    for start in range(0, len(centered), 1024):
        batch = centered[start:start + 1024] / temperature
        np.exp(batch, out=batch)
        scores[start:start + len(batch)] = 1 / batch.sum(axis=1)
    return scores


def _temperature(centered, y):
    """NLL is convex in inverse temperature; bisect its derivative on [1/20, 20]."""
    if not centered.any():
        return 1.0
    correct = centered[np.arange(len(y)), y]
    low, high = 0.05, 20.0
    for _ in range(24):
        inverse = (low + high) / 2
        derivative = -correct.sum()
        for start in range(0, len(centered), 1024):
            batch = centered[start:start + 1024]
            weights = batch * inverse
            np.exp(weights, out=weights)
            derivative += (np.einsum("ij,ij->i", weights, batch) / weights.sum(axis=1)).sum()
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


def _cutoff(scores, predicted, y, eligible, negative_masks, min_precision, max_false_vote):
    """Largest tied prefix meeting precision and each negative group's false-positive limit."""
    if not 0 < min_precision <= 1:
        raise ValueError("min_precision must be in (0, 1].")
    if not 0 <= max_false_vote <= 1:
        raise ValueError("max_false_vote must be in [0, 1].")
    candidates = np.flatnonzero(eligible)
    scores = np.minimum(scores, np.nextafter(1.0, 0.0))
    ordered = candidates[np.argsort(-scores[candidates], kind="stable")]
    if not len(ordered):
        return 1.0
    # A threshold admits every tied score. Evaluate only complete tied groups.
    ranked = scores[ordered]
    ends = np.flatnonzero(np.r_[ranked[:-1] != ranked[1:], True])
    successes = np.cumsum(predicted[ordered] == y[ordered])[ends]
    viable = ends[_wilson_lower(successes, ends + 1) >= min_precision]
    for mask in negative_masks:
        total = int(mask.sum())
        if not total:
            return 1.0
        group_scores = np.sort(scores[mask & eligible])
        # searchsorted(left) counts every score tied at the candidate cutoff.
        false_votes = len(group_scores) - np.searchsorted(group_scores, ranked[viable], side="left")
        viable = viable[_false_upper(false_votes, total) <= max_false_vote]
    return float(ranked[viable[-1]]) if len(viable) else 1.0


def calibrate(logits, truth, labels, min_precision=0.98, unknown_groups=None, max_false_vote=0.05):
    """Choose a cutoff for visible set marks; 1.0 disables votes."""
    centered, y, unknown, absent = _data(logits, truth, labels)
    temperature = _temperature(centered, y)
    masks = _unknown_masks(y, unknown, unknown_groups) if unknown_groups is not None else {}
    if unknown_groups is not None and not masks:
        return temperature, 1.0
    negatives = list(masks.values())
    if absent >= 0:
        negatives.append(y == absent)
    predicted = centered.argmax(axis=1)
    eligible = (predicted != unknown) & (predicted != absent)
    cutoff = _cutoff(_scores(centered, temperature), predicted, y, eligible, negatives,
                     min_precision, max_false_vote)
    return temperature, cutoff


def calibrate_absence(logits, truth, labels, temperature, *, min_precision=.98, max_false_vote=.02):
    """Calibrate positive no-mark evidence against both readable marks and unreadable crops."""
    centered, y, unknown, absent = _data(logits, truth, labels)
    predicted = centered.argmax(axis=1)
    visible = (y != unknown) & (y != absent)
    return _cutoff(_scores(centered, temperature), predicted, y, predicted == absent,
                   (visible, y == unknown), min_precision, max_false_vote)


def unknown_report(logits, truth, labels, groups, temperature, threshold):
    """Visible-mark votes on unreadable groups and on a clearly absent mark."""
    if not 0 <= threshold <= 1:
        raise ValueError("Threshold must be in [0, 1].")
    centered, y, unknown, absent = _data(logits, truth, labels)
    scores = _scores(centered, temperature)
    predicted = centered.argmax(axis=1)
    accepted = (threshold < 1) & (predicted != unknown) & (predicted != absent) & (scores >= threshold)
    return _unknown_summary(y, accepted, groups, unknown, absent)


def _unknown_summary(y, accepted, groups, unknown, absent):
    masks = _unknown_masks(y, unknown, groups)
    if absent >= 0 and np.any(y == absent):
        masks["_absent"] = y == absent
    report = {}
    for group, mask in masks.items():
        n, votes = int(mask.sum()), int(accepted[mask].sum())
        report[str(group)] = {"count": n, "false_votes": votes, "false_vote_rate": votes / n,
                              "false_vote_upper95": float(_false_upper(votes, n))}
    return report


def _ratio(numerator, denominator):
    return float(numerator / denominator) if denominator else None


def absence_report(logits, truth, labels, temperature, threshold):
    """Report a distinct no-mark vote on crops whose true state is known."""
    if not 0 <= threshold <= 1:
        raise ValueError("Threshold must be in [0, 1].")
    centered, y, unknown, absent = _data(logits, truth, labels)
    winner = centered.argmax(axis=1)
    accepted = (threshold < 1) & (winner == absent) & (_scores(centered, temperature) >= threshold)
    return _absence_summary(y, winner, accepted, unknown, absent)


def _absence_summary(y, winner, accepted, unknown, absent):
    is_absent = y == absent
    actual, votes = int(is_absent.sum()), int(accepted.sum())
    correct = int((is_absent & accepted).sum())
    report = {"absent_count": actual, "raw_absent_recall": _ratio((is_absent & (winner == absent)).sum(), actual),
              "accepted_count": votes, "correct_absent": correct, "accepted_precision": _ratio(correct, votes),
              "absent_recall": _ratio(correct, actual), "false_absent_count": votes - correct, "by_truth": {}}
    for name, mask in (("visible", ~is_absent & (y != unknown)), ("unreadable", y == unknown)):
        total, wrong = int(mask.sum()), int((mask & accepted).sum())
        report["by_truth"][name] = {"count": total, "false_absent": wrong,
                                    "false_absent_rate": _ratio(wrong, total),
                                    "false_absent_upper95": float(_false_upper(wrong, total)) if total else None}
    return report


def _summary(y, predicted, correct3, accepted, unknown, absent):
    right = predicted == y
    known = (y != unknown) & (y != absent)
    count, known_count = len(y), int(known.sum())
    unreadable = int((y == unknown).sum())
    absent_count = int((y == absent).sum())
    known_votes = int((accepted & known).sum())
    votes, wrong = int(accepted.sum()), int((accepted & ~right).sum())
    return {"count": count, "top1": _ratio(right.sum(), count), "top3": _ratio(correct3.sum(), count),
            "known_count": known_count, "known_top1": _ratio((right & known).sum(), known_count),
            "known_top3": _ratio((correct3 & known).sum(), known_count), "known_accepted": known_votes,
            "known_coverage": _ratio(known_votes, known_count), "accepted_count": votes,
            "accepted_precision": _ratio(votes - wrong, votes), "accepted_wrong": wrong,
            "coverage": _ratio(votes, count), "wrong_coverage": _ratio(wrong, count),
            "unreadable_count": unreadable, "unreadable_recall": _ratio((right & (y == unknown)).sum(), unreadable),
            "unreadable_accepted": int((accepted & (y == unknown)).sum()), "absent_count": absent_count,
            "absent_raw_recall": _ratio((right & (y == absent)).sum(), absent_count),
            "absent_as_visible": int((accepted & (y == absent)).sum())}


def evaluate(logits, truth, labels, conditions, temperature, threshold):
    """Return JSON-safe counts, fractions and confidence metrics; undefined ratios are null."""
    return _evaluate(logits, truth, labels, temperature, threshold, 1.0, {"by_condition": conditions})


def geometry_report(logits, truth, labels, geometry, temperature, threshold, absence_threshold):
    """Break down visible and absent votes by a geometry category or severity."""
    return _evaluate(logits, truth, labels, temperature, threshold, absence_threshold,
                     {"by_geometry": geometry})["by_geometry"]


def assess_rows(logits, truth, labels, rows, temperature, threshold, absence_threshold=1.0, *,
                task=None, physical_labels=None):
    """Score all rows once, including positive absence, each camera condition and geometry."""
    breakdowns = {"by_condition": [r["condition"] for r in rows]}
    if task == "code":
        breakdowns["by_code_length"] = [str(len(r["label"])) if not r["label"].startswith("_")
                                        else "no-visible-code" for r in rows]
    if physical_labels is not None:
        breakdowns["by_catalogue_evidence"] = [
            "no-visible-mark" if row["label"].startswith("_") else
            "linked-to-paper-family" if row["label"] in physical_labels else "catalogue-only"
            for row in rows]
    for key in ("geometry", "geometry_severity"):
        if any(key in row for row in rows):
            breakdowns[f"by_{key}"] = [row.get(key, "unspecified") for row in rows]
    for key in ("negative_kind", "absence_kind"):
        if any(row.get(key) for row in rows):
            breakdowns[f"by_{key}"] = [row.get(key, "") for row in rows]
    groups = []
    for row in rows:
        if row["label"] == "_unreadable":
            kind = row.get("negative_kind", "")
            groups.append(kind if kind.startswith("unsupported-") else "blank-or-other")
        else:
            groups.append("")
    result = _evaluate(logits, truth, labels, temperature, threshold, absence_threshold, breakdowns, groups)
    result.setdefault("by_geometry", {})
    result.setdefault("by_geometry_severity", {})
    return result


def _evaluate(logits, truth, labels, temperature, threshold, absence_threshold, breakdowns, groups=None):
    labels = list(labels)
    centered, y, unknown, absent = _data(logits, truth, labels)
    if not 0 <= threshold <= 1 or not 0 <= absence_threshold <= 1:
        raise ValueError("Thresholds must be in [0, 1].")
    predicted = centered.argmax(axis=1)
    scores = _scores(centered, temperature)
    # Count labels before the true class, including earlier tied labels. This
    # preserves the stable class order without sorting a whole catalogue per row.
    correct3 = np.empty(len(y), dtype=bool)
    label_indices = np.arange(len(labels))
    for start in range(0, len(y), 1024):
        batch = centered[start:start + 1024]
        targets = y[start:start + len(batch)]
        correct = batch[np.arange(len(batch)), targets][:, None]
        before = (batch > correct) | ((batch == correct) & (label_indices < targets[:, None]))
        correct3[start:start + len(batch)] = np.count_nonzero(before, axis=1) < 3
    accepted = (threshold < 1) & (predicted != unknown) & (predicted != absent) & (scores >= threshold)
    no_mark = (absence_threshold < 1) & (predicted == absent) & (scores >= absence_threshold)
    metrics = _summary(y, predicted, correct3, accepted, unknown, absent)
    for field, values in breakdowns.items():
        values = np.asarray(values, dtype=str)
        if values.shape != y.shape:
            raise ValueError(f"Supply one {field} category per row.")
        by_value = metrics[field] = {}
        for name in np.unique(values):
            if not name and field in {"by_negative_kind", "by_absence_kind"}:
                continue
            mask = values == name
            part = _summary(y[mask], predicted[mask], correct3[mask], accepted[mask], unknown, absent)
            if groups is not None or field != "by_condition":
                part["absence"] = _absence_summary(y[mask], predicted[mask], no_mark[mask], unknown, absent)
            by_value[str(name)] = part
    if groups is not None:
        metrics["absence"] = _absence_summary(y, predicted, no_mark, unknown, absent)
        metrics["unknown_groups"] = _unknown_summary(y, accepted, groups, unknown, absent)
    totals = np.bincount(y, minlength=len(labels))
    correct = np.bincount(y[y == predicted], minlength=len(labels))
    represented = totals > 0
    metrics["class_support"] = {"represented": int(represented.sum()), "total": len(labels),
                                "min": int(totals.min()), "max": int(totals.max())}
    metrics["macro_top1"] = float((correct[represented] / totals[represented]).mean())
    if groups is not None:
        passed = np.bincount(y[accepted], minlength=len(labels))
        right_votes = np.bincount(y[accepted & (y == predicted)], minlength=len(labels))
        in_top3 = np.bincount(y[correct3], minlength=len(labels))
        metrics["per_visible_class"] = {label: {"count": int(totals[i]), "top1_correct": int(correct[i]),
                                                "top3_correct": int(in_top3[i]), "votes": int(passed[i]),
                                                "correct_votes": int(right_votes[i])}
                                        for i, label in enumerate(labels) if i != unknown and i != absent}
    metrics["nll"] = float((-np.log(scores) - centered[np.arange(len(y)), y] / temperature).mean())
    bins = np.minimum((scores * 10).astype(int), 9)
    metrics["ece"] = float(sum(abs((scores[bins == i] - (predicted == y)[bins == i]).sum())
                               for i in range(10)) / len(y))
    confusion = Counter((labels[a], labels[b]) for a, b in zip(y, predicted) if a != b)
    metrics["top_confusions"] = [{"actual": a, "predicted": b, "count": n}
                                 for (a, b), n in confusion.most_common(12)]
    return metrics
