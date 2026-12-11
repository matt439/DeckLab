"""Compare exact-printing decisions on the public, straightened phone crops.

    python scripts/eval_scan_verifier.py PANEL BASELINE.json MODEL.onnx --out report.json

Use the unmodified labels.json and crops from eval_scan_phone_crops.py and its
baseline on those exact bytes. The automatic name is the gate for new editions.
Challenges keep that name fixed and change only the verifier's catalogue or
cached references. No downloads, native OCR reruns or inventory access.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def panel_inputs(directory, baseline, labelled_panel):
    directory = directory.resolve()
    labels, digest = labelled_panel
    rows, labels_hash = baseline["crops"], baseline.get("labels_sha256")
    if labels_hash and labels_hash != digest:
        raise ValueError("Panel labels have changed since the baseline.")
    by_crop = {row["crop"]: row for row in rows}
    if (len(by_crop) != len(rows) or len(labels) != len(rows)
            or by_crop.keys() != {path for path, _ in labels}):
        raise ValueError("Expected exactly one baseline decision for each labelled crop and control.")
    for path, label in labels:
        row = by_crop[path]
        truth = f"{label['set']}/{label['collector_number']}" if label else None
        if truth != row["expected_edition"]:
            raise ValueError(f"Baseline label differs from the panel: {path}")
        source = (directory / path).resolve()
        if not source.is_relative_to(directory):
            raise ValueError("A crop path leaves the evidence directory.")
        photo = source.read_bytes()
        if row["frame_sha256"] != [hashlib.sha256(photo).hexdigest()]:
            raise ValueError(f"Baseline and verifier must see the same bytes: {path}")
        yield row, photo


def outcome(edition, truth):
    if edition is None:
        return "withheld"
    return "correct" if edition == truth else "wrong"


def summarize(rows):
    summary = defaultdict(Counter)
    challenges = defaultdict(Counter)
    changes = defaultdict(list)
    by_printing = defaultdict(Counter)
    for row in rows:
        truth, previous = row["expected_edition"], row["baseline"]
        base = outcome(previous, truth)
        group = "cards" if truth else "noncards"
        for method in ("baseline", "reader_only", "baseline_plus_reader", "verified"):
            state = outcome(row[method], truth)
            summary[group + "/" + method][state] += 1
            if truth:
                by_printing[truth][method + "/" + state] += 1
            if method != "baseline" and row[method] != previous:
                changes[method + "/" + base + "_to_" + state].append(row["crop"])
        if truth and previous is None:
            for case, result in row["challenges"].items():
                for method, field in (("reader_only", "reader_edition"), ("verified", "edition")):
                    challenges[case + "/" + method][outcome(result[field], truth)] += 1
    return {"decisions": dict(summary), "changes_from_baseline": dict(changes),
            "baseline_withheld_challenges": dict(challenges), "by_printing": dict(by_printing)}


def short_decision(result):
    return {key: result[key] for key in ("reader_edition", "edition", "candidates", "reasons")}


def compare_crop(row, photo, reader, registry):
    from decklab.lib import scan_printing_review, scan_verification_replay

    name = row["accepted"].get("name")
    previous = row["storage_edition"]
    paper = scan_printing_review.paper_for(name) if name else {}
    frame = scan_verification_replay.observed_card(photo, name, reader, geometry="crop")

    def decide(catalogue, **options):
        return scan_verification_replay.decide(name, [frame], registry, paper=catalogue, **options)

    actual = decide(paper, baseline=previous)
    # Keep the historic automatic decision in the simple reader extension;
    # the verifier separately decides whether contradictory evidence vetoes it.
    truth = row["expected_edition"]
    challenges = {}
    if truth and previous is None:
        key = tuple(truth.split("/", 1))
        challenges["true_reference_removed"] = short_decision(decide(paper, missing_references={key}))
        challenges["true_entry_removed"] = short_decision(decide({k: p for k, p in paper.items() if k != key}))
    return {"crop": row["crop"], "expected_edition": truth, "accepted_name": name,
            "baseline": previous, "reader_only": actual["reader_edition"],
            "baseline_plus_reader": previous or actual["reader_edition"], "verified": actual["edition"],
            "verification": actual, "challenges": challenges}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    output = args.out.resolve()
    if output.is_relative_to(args.directory.resolve()) or output in {args.baseline.resolve(), args.model.resolve()}:
        parser.error("Write the report outside the original panel and input files.")
    from decklab.lib import venv
    venv.activate()
    from decklab.lib import scan_field_reader, scan_set_model, scan_visual
    from scripts.eval_scan_phone_crops import load_panel

    registry = scan_set_model.catalogue()
    if not registry or not scan_visual.available():
        parser.error("Install the set catalogue and artwork recognizer before running the comparison.")
    reader = scan_field_reader.PaddleReader(args.model)
    raw = args.baseline.read_bytes()
    baseline = json.loads(raw)
    rows = [compare_crop(row, photo, reader, registry)
            for row, photo in panel_inputs(args.directory, baseline, load_panel(args.directory))]
    report = {"baseline_sha256": hashlib.sha256(raw).hexdigest(), "engines": baseline["engines"],
              "model_sha256": scan_field_reader.MODEL_SHA, **summarize(rows), "crops": rows}
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("decisions", "baseline_withheld_challenges")}, indent=2))


if __name__ == "__main__":
    main()
