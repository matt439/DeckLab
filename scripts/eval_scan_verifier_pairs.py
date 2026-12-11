"""Replay original exposures from the public Sol Ring videos through the printing verifier.

    python scripts/eval_scan_verifier_pairs.py SOLRING_DATASET MODEL.onnx --out pairs.json

Use corners.csv and data/frames from the revision pinned in eval_scan_field_reader.
Only frame paths and copy labels come from the annotations. Geometry is detected
on each photograph. Pair the first view of every copy with the second of every
copy, including itself. On a mixed pair, any single automatic edition is wrong.
The four printed controls, empty sleeve and empty table are generated locally.
"""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import csv
from functools import cache
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def sample_pairs(directory):
    from decklab.lib import cards
    from decklab.lib.card_index import _iter_jsonl
    from scripts.eval_scan_field_reader import ANNOTATIONS_SHA

    directory = directory.resolve()
    annotations = directory / "corners.csv"
    if hashlib.sha256(annotations.read_bytes()).hexdigest() != ANNOTATIONS_SHA:
        raise ValueError("Use the pinned Sol Ring corners.csv.")
    groups = defaultdict(list)
    with annotations.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            groups[row["card_id"]].append(row)
    truths = {row["id"]: f"{row['set']}/{row['collector_number']}"
              for row in _iter_jsonl(cards.bulk_path("default_cards")) if row["id"] in groups}
    if len(groups) != 21 or set(groups) != truths.keys() or len(set(truths.values())) != len(groups):
        raise ValueError("All 21 distinct labelled printings must be in the public catalogue.")

    for uid, rows in sorted(groups.items()):
        first, second = sorted(rows, key=lambda row: int(row["frame_number"]))[:2]
        frames = []
        for row in (first, second):
            path = (directory / row["img_path"]).resolve()
            if not path.is_relative_to(directory):
                raise ValueError("A frame path leaves the dataset.")
            frames.append(path.read_bytes())
        yield truths[uid], frames


def labels_and_backgrounds(bench):
    yield from bench.negatives(20261211)
    # An inventory divider can carry a real title, set and number together.
    # A plain card-shaped crop with those fields has no supporting illustration.
    label = bench.np.full((1117, 800, 3), 35, bench.np.uint8)
    for text, origin, scale, weight in (("Llanowar Elves", (55, 94), 1.6, 2),
                                        ("INVENTORY LABEL", (95, 280), 1.25, 2),
                                        ("227", (44, 1065), .7, 1), ("FDN EN", (44, 1085), .7, 1)):
        bench.cv.putText(label, text, origin, bench.cv.FONT_HERSHEY_SIMPLEX, scale, (220, 220, 220),
                         weight, bench.cv.LINE_AA)
    yield "title-and-footer-label", bench.jpeg(label)


def run(directory, model):
    from scripts import eval_scan_robustness as bench
    from scripts.eval_scan_verifier import outcome
    from decklab.lib import scan_field_reader, scan_model, scan_trace, scan_verification_replay as replay

    registry = bench.scan_set_model.catalogue()
    engine = bench.scan.engine_status()
    if not registry or not engine["available"] or not bench.scan_visual.available():
        raise ValueError("Install the public set catalogue, artwork recognizer and native OCR.")
    reader = scan_field_reader.PaddleReader(model)
    pairs = list(sample_pairs(directory))
    # 441 comparisons share 42 identical input photos. The burst decision and
    # collector retry still run afresh for each pair, using independent answers.
    read_frame = bench.collection_scan._read_frame

    @cache
    def read_original(photo, ext, recover_line):
        with scan_trace.capture() as events:
            try:
                answer = read_frame(photo, ext, recover_line=recover_line)
            except bench.scan.OcrUnavailable:
                return None, None
        return answer, replay.located_native(events, "primary")

    @cache
    def observation(photo, name, recover_line):
        _, native = read_original(photo, "jpg", recover_line)
        return replay.observed_card(photo, name, reader, geometry="artwork", native=native)

    cases = [(("genuine" if a == b else "mixed"), (first[0], second[1]), [a, b])
             for a, first in pairs for b, second in pairs]
    cases.extend((label, (photo,), []) for label, photo in labels_and_backgrounds(bench))
    totals = defaultdict(Counter)
    rows = []

    def originals(photo, ext, *, recover_line=True, **_):
        # A burst receives the original decisions for its two genuine exposures.
        # Its collector-line recovery compares the pair after the handoff check.
        answer, _ = read_original(photo, ext, recover_line)
        if answer is None:
            raise bench.scan.OcrUnavailable("No scanner read for this exposure.")
        return deepcopy(answer)

    # Keep the reader under test out of the baseline, even when the same
    # optional model happens to be installed on this machine.
    with (patch.object(scan_model, "COLLECTOR_MODEL", None),
          patch.object(bench.cards, "image_path", return_value=None),
          patch.object(bench.collection_scan, "_read_frame", side_effect=originals)):
        answers = []
        for condition, photos, sources in cases:
            expected = {"name": "Sol Ring"} if sources else None
            row = bench.recognize(expected, condition, *photos, edition=sources[0] if condition == "genuine" else None)
            row["conflict"] = any(row["answer"].get(k) for k in ("frame_conflict", "collector_conflict", "name_conflict"))
            answers.append(row)
        bench.score(answers)
        for (condition, photos, sources), row in zip(cases, answers, strict=True):
            name = row["accepted"].get("name")
            baseline, truth = row["storage_edition"], row["expected_edition"]
            recover_line = len(photos) == 1 or photos[0] == photos[1]
            frames = [observation(p, name, recover_line) for p in photos]
            verified = replay.decide(name, frames, registry, baseline=baseline)
            field_only = verified["reader_edition"]
            extension = baseline or field_only
            result, reasons = verified["edition"], verified["reasons"]
            if row["conflict"]:
                result, reasons = None, ["disputed-capture"]
            elif any("native" not in frame["evidence"] for frame in frames):
                result, reasons = None, ["missing-original-read"]
            group = condition if sources else "controls"
            for method, edition in (("baseline", baseline), ("reader_only", field_only),
                                    ("baseline_plus_reader", extension), ("verified", result)):
                totals[group + "/" + method][outcome(edition, truth)] += 1
            rows.append({"condition": condition, "source_editions": sources, "expected": truth, "name": name,
                         "frame_sha256": row["frame_sha256"], "baseline": baseline, "reader_only": field_only,
                         "baseline_plus_reader": extension,
                         "verified": result, "reasons": reasons, "observations": verified["observations"]})
    return {"summary": dict(totals), "engine": engine, "baseline_collector_reader": "native",
            "model_sha256": scan_field_reader.MODEL_SHA,
            "presentations": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.resolve().is_relative_to(args.directory.resolve()) or args.out.resolve() == args.model.resolve():
        parser.error("Write the report outside the source data and model.")
    report = run(args.directory, args.model)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
