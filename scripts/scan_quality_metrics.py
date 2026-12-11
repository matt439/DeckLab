"""Score automatic scanner decisions on labelled presentations, including missed captures.

    python scripts/scan_quality_metrics.py LABELLED.json [--out REPORT.json]

The input object contains a presentations array. Each row describes one presented
card or one no-card trial. Supply expected and accepted objects with optional
name, set, collector_number and finish (nonfoil, foil or etched). An empty expected object means
a card with unknown labels. Set expected to null for a no-card trial. Missing
accepted values mean the scanner withheld that field. A missed_capture row has
an empty accepted object. Count the first automatic decision before human review.

For storage, record storage_review as automatic, finish_only, printing_check,
or finish_first while a finish choice could still lead to a printing check.
Once that user choice settles the copy, record its actual review category while
leaving accepted unchanged. Count a duplicate shutter in a separate no-card
row with duplicate_capture=true. Older rows lacking review data stay unclassified.

For name and set specificity, preregister one plausible wrong alternative in
the optional impostor object for each field challenged. Count presenting a
different known card without that challenge only in sensitivity. Grouping
related frames as separate rows yields descriptive rates only. A confidence
claim requires independent held-out trials representative of actual usage.

For an end-to-end physical audit, attach an audit_id to every card and to
every extra no-card capture in that audit. List finished audit IDs in the
top-level complete_audits array. Each declared audit must label the true name
on exactly 3,000 card presentations. Report every missed capture and abstention.
Per-automatic-name error and completed-audit reliability use separate denominators.
"""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path


TARGETS = {
    "name": {"sensitivity": .98, "specificity": .999, "false_discovery_rate": 1 / 300_000,
             "complete_audit_zero_wrong": .99},
    "set": {"sensitivity": .95, "specificity": .995},
    "holo": {"specificity": .995},
    "storage": {"printing_checks_per_100_below": 10},
}
FINISHES = ("foil", "etched", "nonfoil")
ALPHA = .05  # one-sided 95% Clopper-Pearson lower confidence limit
AUDIT_SIZE = 3000


def _labels(value, keys, where):
    if not isinstance(value, dict) or value.keys() - keys:
        raise ValueError(f"{where} must be an object with optional {', '.join(sorted(keys))} fields")
    labels = {}
    for key, text in value.items():
        if text is None:
            continue
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{where}.{key} must be a nonempty label or null")
        label = text.strip().casefold()
        if key == "finish" and label not in FINISHES:
            raise ValueError(f"{where}.finish must be foil, etched or nonfoil")
        labels[key] = label
    return labels


def _presentation(row, index):
    where = f"presentation {index}"
    if not isinstance(row, dict) or "expected" not in row or "accepted" not in row:
        raise ValueError(f"{where} needs expected and accepted fields")
    keys = {"name", "set", "collector_number", "finish"}
    expected = None if row["expected"] is None else _labels(row["expected"], keys, f"{where}.expected")
    accepted = _labels(row["accepted"], keys, f"{where}.accepted")
    impostor = _labels(row.get("impostor", {}), {"name", "set"}, f"{where}.impostor")
    for key, wrong in impostor.items():
        if expected is None or key not in expected or wrong == expected[key]:
            raise ValueError(f"{where}.impostor.{key} needs a known, different expected label")
    missed = row.get("missed_capture", False)
    if not isinstance(missed, bool) or (missed and accepted):
        raise ValueError(f"{where}.missed_capture must be boolean and a missed capture has no accepted fields")
    if missed and expected is None:
        raise ValueError(f"{where}.missed_capture needs a presented card")
    return expected, accepted, impostor, missed


def _lower_bound_95(k, n):
    """Invert P(Binomial(n, p) >= k) = .05 for independent Bernoulli trials."""
    if not n:
        return None
    if not k:
        return 0.
    if k == 1:
        return -math.expm1(math.log1p(-ALPHA) / n)
    if k == n:
        return math.exp(math.log(ALPHA) / n)

    if min(k, n - k) < 32:
        log_choose = math.log(math.comb(n, k))
    else:
        log_choose = math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
    low, high = 0., k / n
    for _ in range(56):
        p = (low + high) / 2
        if p == low or p == high:
            break
        term = math.exp(log_choose + k * math.log(p) + (n - k) * math.log1p(-p))
        tail = term
        odds = p / (1 - p)
        for j in range(k, n):
            ratio = odds * (n - j) / (j + 1)
            # In this bracket successive PMF ratios decrease from below one.
            # Bound the remaining tail geometrically once the decision is clear.
            if tail >= ALPHA or (ratio < 1 and tail + term * ratio / (1 - ratio) < ALPHA):
                break
            term *= ratio
            tail += term
        if tail < ALPHA:
            low = p
        else:
            high = p
    return low


def _rate(numerator, denominator, target=None, **counts):
    point = numerator / denominator if denominator else None
    lower = _lower_bound_95(numerator, denominator)
    result = {"numerator": numerator, "denominator": denominator, "estimate": point,
              "lower_bound_95": lower, **counts}
    if target is not None:
        result.update(target=target, point_meets_target=None if point is None else point >= target,
                      lower_bound_meets_target=None if lower is None else lower >= target,
                      minimum_independent_all_correct=math.ceil(math.log(ALPHA) / math.log(target)))
    return result


def _identity(field, cards, controls):
    correct = wrong = abstained = unknown = accepted_unknown = 0
    challenge = Counter()
    for expected, accepted, impostor, _ in cards:
        truth, result = expected.get(field), accepted.get(field)
        if truth is None:
            unknown += 1
            accepted_unknown += result is not None
            continue
        if result is None:
            abstained += 1
        elif result == truth:
            correct += 1
        else:
            wrong += 1
        if field in impostor:
            if result is None:
                challenge["abstained"] += 1
            elif result == impostor[field]:
                challenge["accepted_impostor"] += 1
            elif result == truth:
                challenge["accepted_correct_other"] += 1
            else:
                challenge["accepted_wrong_other"] += 1
    total = sum(challenge.values())
    target = TARGETS[field]
    return {
        "sensitivity": _rate(correct, correct + wrong + abstained, target["sensitivity"],
                             wrong=wrong, abstained=abstained, unknown_truth=unknown,
                             accepted_on_unknown_truth=accepted_unknown),
        "specificity": _rate(total - challenge["accepted_impostor"], total, target["specificity"],
                             accepted_impostor=challenge["accepted_impostor"],
                             accepted_correct_other=challenge["accepted_correct_other"],
                             accepted_wrong_other=challenge["accepted_wrong_other"],
                             abstained=challenge["abstained"], no_challenge=len(cards) - total),
        "no_card_specificity": _no_card(field, controls, target["specificity"]),
    }


def _no_card(field, controls, target):
    accepted = sum(field in fields for _, fields, _, _ in controls)
    return _rate(len(controls) - accepted, len(controls), target, falsely_accepted=accepted)


def _holo(cards, controls):
    positive = Counter()
    negative = Counter()
    exact = Counter()
    finishes = {finish: Counter() for finish in FINISHES}
    unknown = accepted_unknown = 0
    for expected, accepted, _, _ in cards:
        truth, result = expected.get("finish"), accepted.get("finish")
        if truth is None:
            unknown += 1
            accepted_unknown += result is not None
            continue
        finishes[truth][result or "abstained"] += 1
        outcome = negative if truth == "nonfoil" else positive
        if result is None:
            outcome["abstained"] += 1
            exact["abstained"] += 1
        else:
            outcome["nonfoil" if result == "nonfoil" else "holo"] += 1
            exact["correct" if truth == result else "wrong"] += 1
    negatives = sum(negative.values())
    target = TARGETS["holo"]
    no_card = _no_card("finish", controls, target["specificity"])
    wrong_finishes = exact["wrong"] + no_card["falsely_accepted"]
    return {
        "labelled_by_finish": {finish: sum(row.values()) for finish, row in finishes.items()},
        "finish_confusion": {truth: {label: row[label] for label in (*FINISHES, "abstained")}
                             for truth, row in finishes.items()},
        "unknown_truth": unknown, "accepted_on_unknown_truth": accepted_unknown,
        "sensitivity": _rate(positive["holo"], sum(positive.values()),
                             wrong_nonfoil=positive["nonfoil"], abstained=positive["abstained"]),
        "specificity": _rate(negatives - negative["holo"], negatives, target["specificity"],
                             false_holo=negative["holo"], accepted_nonfoil=negative["nonfoil"],
                             abstained=negative["abstained"]),
        "explicit_nonfoil": _rate(negative["nonfoil"], negatives,
                                  false_holo=negative["holo"], abstained=negative["abstained"]),
        "exact_finish": _rate(exact["correct"], sum(exact.values()), wrong=exact["wrong"],
                              abstained=exact["abstained"]),
        "exact_finish_precision": _rate(exact["correct"], exact["correct"] + wrong_finishes,
                                        wrong=wrong_finishes, no_card=no_card["falsely_accepted"],
                                        accepted_on_unknown_truth=accepted_unknown),
        "no_card_specificity": no_card,
    }


def _edition_label(row, key, fields):
    if key in row:
        value = row[key]
        if value is None:
            return None
        if (not isinstance(value, str) or value.count("/") != 1
                or not all(part.strip() for part in value.split("/"))):
            raise ValueError(f"{key} must be a set/number string or null")
        return "/".join(part.strip().casefold() for part in value.split("/"))
    if fields.get("set") and fields.get("collector_number"):
        return fields["set"] + "/" + fields["collector_number"]
    return None


def _storage_field(truth, result, recorded):
    if not recorded:
        return "unrecorded"
    if result is None:
        return "withheld"
    if truth is None:
        return "accepted_unknown_truth"
    return "correct" if result == truth else "wrong"


def storage_first_pass(presentations):
    """Separate observed inspection work from the accuracy of automatic storage decisions."""
    return _storage_report((row, _presentation(row, index)) for index, row in enumerate(presentations, 1))


def _storage_report(rows):
    review = dict.fromkeys(("automatic", "finish_only", "printing_check", "finish_first", "missed", "unclassified"), 0)
    editions = dict.fromkeys(("correct", "wrong", "withheld", "accepted_unknown_truth", "unrecorded"), 0)
    finishes = editions.copy()
    verified = wrong_copy = unknown_finish = unknown_edition = controls = duplicates = extra_editions = 0
    for index, (row, (expected, accepted, _, missed)) in enumerate(rows, 1):
        duplicate = row.get("duplicate_capture", False)
        if not isinstance(duplicate, bool) or (duplicate and expected is not None):
            raise ValueError(f"presentation {index}: duplicate_capture needs a separate no-card row")
        category = row.get("storage_review")
        if category is not None and category not in ("automatic", "finish_only", "printing_check", "finish_first"):
            raise ValueError(f"presentation {index}: invalid storage_review")
        # Browser replays have separate intake and storage decisions. Only
        # storage-specific fields can be compared when that representation is used.
        separate_storage = "storage_edition" in row or "storage_finish" in row
        edition = _edition_label(row, "storage_edition", {} if separate_storage else accepted)
        if separate_storage:
            finish = _labels({"finish": row.get("storage_finish")}, {"finish"}, f"presentation {index} storage").get("finish")
            finish_recorded = "storage_finish" in row
        else:
            finish = accepted.get("finish")
            finish_recorded = True
        if missed and (edition or finish or category):
            raise ValueError(f"presentation {index}: a missed capture has no storage decision")
        if category == "automatic" and (not edition or not finish):
            raise ValueError(f"presentation {index}: automatic storage review requires an accepted printing and finish")
        if expected is None:
            controls += 1
            duplicates += duplicate
            extra_editions += edition is not None
            continue
        truth = _edition_label(row, "expected_edition", expected)
        unknown_edition += truth is None
        unknown_finish += "finish" not in expected
        edition_recorded = ("storage_edition" in row if separate_storage else
                            truth is not None or category is not None or edition is not None or missed)
        edition_result = _storage_field(truth, edition, edition_recorded)
        finish_result = _storage_field(expected.get("finish"), finish, finish_recorded or missed)
        editions[edition_result] += 1
        finishes[finish_result] += 1
        review["missed" if missed else category or "unclassified"] += 1
        if category == "automatic":
            verified += edition_result == finish_result == "correct"
            wrong_copy += "wrong" in (edition_result, finish_result)
    cards = sum(review.values())
    checks = review["printing_check"]
    pending = review["unclassified"] + review["finish_first"] + review["missed"]
    limit = TARGETS["storage"]["printing_checks_per_100_below"]
    # An unanswered finish-first prompt can end with either one easy tap or
    # small-print inspection. Misses and old unsplit review data cannot qualify a run.
    per_100 = 100 * checks / cards if cards and not pending else None
    upper = 100 * (1 - _lower_bound_95(cards - checks, cards)) if per_100 is not None else None
    return {"presentations": cards, "review": review,
            "presentations_requiring_review": checks + review["finish_only"] + review["finish_first"],
            "automatic_edition": editions,
            "automatic_finish": finishes, "unknown_edition_labels": unknown_edition,
            "unknown_finish_labels": unknown_finish, "fully_automatic_correct": verified,
            "fully_automatic_wrong": wrong_copy, "no_card": controls, "duplicate_captures": duplicates,
            "no_card_editions_accepted": extra_editions,
            "printing_checks_per_100": {"checks": checks, "presentations": cards, "estimate": per_100,
                                       "unclassified_or_missed": pending, "target_below": limit,
                                       "upper_bound_95": upper,
                                       "point_meets_target": None if per_100 is None else per_100 < limit,
                                       "upper_bound_meets_target": None if upper is None else upper < limit}}


def _name_outcome(expected, accepted):
    name = accepted.get("name")
    if not name:
        return "abstained"
    if expected is None:
        return "phantom_no_card_names"
    if "name" not in expected:
        return "unlabelled_accepted"
    return "correct" if name == expected["name"] else "wrong_card_names"


def _operational_names(counts):
    wrong = counts["wrong_card_names"] + counts["phantom_no_card_names"]
    correct = counts["correct"]
    labelled = wrong + correct
    complete = not counts["unlabelled_accepted"]
    target = TARGETS["name"]["false_discovery_rate"]
    precision = _rate(correct, labelled, 1 - target)
    point = wrong / labelled if labelled else None
    upper = None
    if labelled:
        # Avoid loss of precision in the all-correct, large-sample limit.
        upper = 1 - precision["lower_bound_95"] if wrong else -math.expm1(math.log(ALPHA) / labelled)
    if not complete:
        precision.update(point_meets_target=None, lower_bound_meets_target=None)
    fdr = {"numerator": wrong, "denominator": labelled, "estimate": point, "upper_bound_95": upper,
           "target": target, "point_meets_target": point <= target if complete and point is not None else None,
           "upper_bound_meets_target": upper <= target if complete and upper is not None else None}
    return {"precision": precision, "false_discovery_rate": fdr,
            "wrong_card_names": counts["wrong_card_names"], "phantom_no_card_names": counts["phantom_no_card_names"],
            "unlabelled_accepted": counts["unlabelled_accepted"], "complete_labels": complete,
            "expected_errors_per_3000_automatic_names": point * AUDIT_SIZE if labelled else None,
            "upper_95_errors_per_3000_automatic_names": upper * AUDIT_SIZE if labelled else None}


def _audit_id(value):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError("audit IDs must be nonempty strings without leading or trailing whitespace")
    return value


def _name_reports(rows, presentations, complete_audits):
    if complete_audits is None:
        complete_audits = []
    if not isinstance(complete_audits, list):
        raise ValueError("complete_audits must be an array of audit IDs")
    declared = {_audit_id(value) for value in complete_audits}
    if len(declared) != len(complete_audits):
        raise ValueError("complete_audits contains a duplicate ID")
    counts = Counter()
    groups = defaultdict(Counter)
    for (expected, accepted, _, _), raw in zip(rows, presentations):
        outcome = _name_outcome(expected, accepted)
        counts[outcome] += 1
        if raw.get("audit_id") is None:
            continue
        group = groups[_audit_id(raw["audit_id"])]
        group[outcome] += 1
        group["cards"] += expected is not None
        group["unknown_names"] += expected is not None and "name" not in expected
    bad_audits = wrong_cards = phantoms = 0
    for audit_id in declared:
        group = groups.get(audit_id)
        if group is None or group["cards"] != AUDIT_SIZE or group["unknown_names"]:
            raise ValueError(f"each complete audit needs exactly {AUDIT_SIZE} card presentations with known names")
        wrong_cards += group["wrong_card_names"]
        phantoms += group["phantom_no_card_names"]
        bad_audits += bool(group["wrong_card_names"] or group["phantom_no_card_names"])
    completed = len(declared)
    audit = {"completed_audits": completed, "undeclared_audits": len(groups) - completed,
             "audits_with_wrong_names": bad_audits, "wrong_card_names": wrong_cards,
             "phantom_no_card_names": phantoms,
             "zero_wrong_rate": _rate(completed - bad_audits, completed, TARGETS["name"]["complete_audit_zero_wrong"])}
    return _operational_names(counts), audit


def evaluate(presentations, complete_audits=None):
    """Return field-level counts and point estimates for a list of labelled observations."""
    if not isinstance(presentations, list):
        raise ValueError("presentations must be an array")
    rows = [_presentation(row, i) for i, row in enumerate(presentations, 1)]
    cards = [r for r in rows if r[0] is not None]
    controls = [r for r in rows if r[0] is None]
    operational_name, audit_name = _name_reports(rows, presentations, complete_audits)
    return {
        "presentations": len(rows), "cards": len(cards), "no_card": len(controls),
        "missed_captures": sum(r[3] for r in cards),
        "no_card_with_any_acceptance": sum(bool(r[1]) for r in controls),
        "operational_name": operational_name, "audit_name": audit_name,
        "name": _identity("name", cards, controls),
        "set": _identity("set", cards, controls),
        "holo": _holo(cards, controls),
        "storage_first_pass": _storage_report(zip(presentations, rows, strict=True)),
        "confidence": ("lower_bound_95 is the one-sided exact Clopper-Pearson limit assuming independent "
                       "trials. The FDR upper limit is its complement for precision. Limits and scaled error counts "
                       "require representative card, blank and extra-capture frequencies. Each audit-level trial "
                       "is one complete audit. Physical qualification requires independent held-out trials. Related "
                       "frames and repeated digital variants have descriptive scores only. minimum_independent_all_correct "
                       "is the smallest independent all-success sample whose lower bound meets the target."),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("labelled", type=Path)
    parser.add_argument("--out", type=Path, help="write the report as UTF-8 JSON")
    args = parser.parse_args(argv)
    try:
        document = json.loads(args.labelled.read_text(encoding="utf-8-sig"))
        if not isinstance(document, dict) or "presentations" not in document:
            raise ValueError("expected an object with a presentations array")
        report = json.dumps(evaluate(document["presentations"], document.get("complete_audits")), indent=2) + "\n"
        if args.out:
            args.out.write_text(report, encoding="utf-8")
        else:
            print(report, end="")
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
