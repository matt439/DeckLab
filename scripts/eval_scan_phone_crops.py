"""Replay the public Reilley64/mtgscan straightened phone crops through Deck Lab.

    python scripts/eval_scan_phone_crops.py PATH/TO/scanner-evidence/real --out results.json

Use the source revision in decklab/design/scanner-robustness-investigation.md.
The scanner sees one JPEG at a time. Labels are used only for scoring.
Nothing is downloaded. The local scanner models and public card cache must be installed.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from decklab.lib import cards
from decklab.lib.card_index import _iter_jsonl


def load_panel(directory):
    source = (directory / "labels.json").read_bytes()
    labels = json.loads(source)
    needed = {row["scryfallId"] for row in labels["cards"]}
    catalogue = {card["id"]: card for card in _iter_jsonl(cards.bulk_path("default_cards"))
                 if card["id"] in needed}
    if missing := needed - catalogue.keys():
        raise ValueError(f"The card catalogue lacks {len(missing)} labelled printing(s): {sorted(missing)}")
    samples = [(row["crop"], catalogue[row["scryfallId"]]) for row in labels["cards"]]
    samples.extend((path, None) for path in labels["nonCards"])
    return samples, hashlib.sha256(source).hexdigest()


def compare_published(rows, directory):
    """Match decisions by crop. The other scanner's accept reasons are in its own report."""
    source = json.loads((directory / "expected-full.json").read_text(encoding="utf-8"))
    upstream = {row["input"]: row for row in source["result"]["scans"]}
    counts = Counter()
    reasons = Counter()
    for row in rows:
        truth = row["expected_edition"]
        if truth is None:
            continue
        other = upstream[row["crop"]]
        if other["truth"] != row["scryfall_id"]:
            raise ValueError(f"Published result disagrees with the label for {row['crop']}")
        local_correct = row["storage_edition"] == truth
        other_correct = other["accepted"] == other["truth"]
        if local_correct and other_correct:
            counts["both_correct"] += 1
        elif local_correct:
            counts["decklab_only_correct"] += 1
        elif other_correct:
            counts["upstream_only_correct"] += 1
            reason = other["reason"]
            if reason.startswith("collector line "):
                reason = "collector line"
            elif reason.startswith("only printing of its art"):
                reason = "only printing of its art"
            reasons[reason] += 1
        else:
            counts["neither_correct"] += 1
    return {"correct_storage_edition": counts, "upstream_only_reasons": reasons}


def collector_options(parser):
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--native-only", action="store_true", help="disable the optional collector model for this replay")
    mode.add_argument("--collector-model", type=Path, help="use this pinned local collector model for the replay")


def check_report_path(args, parser, *sources):
    """Keep evidence, baselines and the installed or explicitly selected model intact."""
    from decklab.lib import scan_model

    output = args.out.resolve()
    for path in (*sources, scan_model.COLLECTOR_MODEL, args.collector_model):
        if path is not None and output.is_relative_to(path.resolve()):
            parser.error("Write the report outside the original inputs and scanner model.")


def configure_collector(args, parser):
    """Identify and verify the reader for this evaluator process without changing the installation."""
    from decklab.lib import scan_field_reader, scan_model

    model = args.collector_model or scan_model.COLLECTOR_MODEL
    if args.native_only or (not args.collector_model and (model is None or not model.is_file())):
        scan_model.COLLECTOR_MODEL = None
        return "native"
    try:
        if model.stat().st_size != scan_model.COLLECTOR_SIZE:
            raise ValueError("Wrong collector model size.")
        scan_field_reader.PaddleReader(model)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        parser.error(f"Cannot evaluate the pinned collector model: {error}")
    scan_model.COLLECTOR_MODEL = model
    return "native + PP-OCRv5 " + scan_field_reader.MODEL_SHA


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--compare", type=Path, help="previous run of this panel and OCR engine")
    collector_options(parser)
    args = parser.parse_args()
    directory = args.directory.resolve()
    check_report_path(args, parser, directory, args.compare)
    from scripts.eval_scan_robustness import recognize, scan, scan_set_model, scan_visual, score
    from scripts.scan_quality_metrics import storage_first_pass
    reader = configure_collector(args, parser)
    samples, labels_sha = load_panel(directory)
    engines = {"ocr": scan.engine_status(), "artwork": scan_visual.available(),
               "set_model": scan_set_model.available()}
    if not engines["ocr"]["available"] or not engines["artwork"]:
        parser.exit(1, "The comparison requires native OCR and the local artwork recognizer.\n")
    rows = []
    for index, (path, card) in enumerate(samples, 1):
        expected = {"name": card["name"], "set": card["set"]} if card else None
        edition = f"{card['set']}/{card['collector_number']}" if card else None
        source = (directory / path).resolve()
        if not source.is_relative_to(directory):
            raise ValueError(f"Crop path leaves the evidence pack: {path}")
        photo = source.read_bytes()
        row = recognize(expected, "card" if card else "control", photo, edition=edition)
        rows.append(dict(row, crop=path, scryfall_id=card["id"] if card else None))
        if index % 25 == 0:
            print(f"{index}/{len(samples)} crops", flush=True, file=sys.stderr)
    totals = score(rows)
    by_edition, control_editions = Counter(), Counter()
    for row in rows:
        expected = row["expected_edition"]
        observed = row["storage_edition"]
        counts = by_edition if expected else control_editions
        counts["withheld" if observed is None else "correct" if observed == expected else "wrong"] += 1
    report = {"engines": engines, "collector_reader": reader, "labels_sha256": labels_sha, "summary": totals,
              "storage_editions": by_edition, "noncard_storage_editions": control_editions,
              "storage_first_pass": storage_first_pass(rows),
              "comparison_with_published": compare_published(rows, directory),
              "crops": rows}
    if args.compare:
        from scripts.eval_scan_collector import summarize

        baseline = json.loads(args.compare.read_text(encoding="utf-8"))
        if baseline["engines"] != engines or baseline["labels_sha256"] != labels_sha:
            parser.error("The baseline uses different labels or recognition engines.")
        report["comparison_with_baseline"] = summarize(rows, baseline["crops"])
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "crops"}, indent=2))


if __name__ == "__main__":
    main()
