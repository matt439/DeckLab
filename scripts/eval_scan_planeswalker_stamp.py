"""Compare both sides of two physically matched Sol Ring reprint pairs.

Use HanClinto/solring-eval at 11f4c7ba2201dfc67df88093ed49ca8013f23b14
(corners.csv and data/frames/). Supply the four public Scryfall front JPGs in
Deck Lab's normal/large cache or pass --references DIR containing <card-id>.jpg.
For --model, also cache the public PLST/BRO-30 normal or large front for the
independent planeswalker-mark veto on a single surviving source.
No downloads. Both labelled and artwork-detected corners use original frames.

    python scripts/eval_scan_planeswalker_stamp.py DATASET --references DIR --model MODEL.onnx --out stamp.json

The stamp-only comparison supplies the source/List family for every pose and
scores both candidates on their pixels. It also tests
removal of either reference and an opaque cover over the stamp slot. Repeated
poses are the same four copies. With --model, the separate edition comparison
fixes the name to Sol Ring, reads the actual collector lines and applies the
verifier across its full public catalogue, then repeats with the true entry
removed. The checked edition receives no baseline decision or native OCR.
"""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decklab.lib import scan_field_reader, scan_planeswalker_stamp, scan_printing_match, scan_printing_review
from decklab.lib import scan_set_model, scan_verification_replay, scan_visual, venv

venv.activate()

# Scryfall front IDs, checked against the public printing catalogue. Two
# source-dataset filenames use product nicknames in place of catalogue codes.
PAIRS = (
    {("c18", "222"): "83a0f2eb-2f6d-4aaa-b7a9-ea06d5de7eca",
     ("plst", "C18-222"): "1b3a4537-1d51-47ac-a12e-6b8d68f530e6"},
    {("c21", "263"): "4cbc6901-6a4a-4d0a-83ea-7eefa3b35021",
     ("plst", "C21-263"): "38d347b7-dc17-417a-ab07-29fe99b9a101"},
)
ANNOTATIONS_SHA = "6ede659cb007c9895578c3c91888f916b20593da1607b5bdfab5205bb7e9f08d"


def covered_slot(photo, corners):
    """Opaque cover applied in original photo coordinates using dataset geometry."""
    import cv2 as cv
    import numpy as np

    image = cv.imdecode(np.frombuffer(photo, np.uint8), cv.IMREAD_COLOR)
    if image is None:
        raise ValueError("Unreadable public frame.")
    quad = np.float32(corners) * np.float32(image.shape[1::-1])
    matrix = cv.getPerspectiveTransform(np.float32([(0, 0), (1, 0), (1, 1), (0, 1)]), quad)
    slot = np.float32([[(.006, .927), (.068, .927), (.068, .981), (.006, .981)]])
    native = cv.perspectiveTransform(slot, matrix)[0]
    cv.fillConvexPoly(image, native.round().astype(np.int32), (20, 20, 20))
    ok, encoded = cv.imencode(".jpg", image, [cv.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        raise ValueError("Could not encode the covered-slot control.")
    return encoded.tobytes()


def edition_trials(frame, key, paper, registry, references):
    cases = {}
    missing = {k: printing for k, printing in paper.items() if k != key}
    for condition, catalogue in (("complete", paper), ("true_entry_removed", missing)):
        decision = scan_verification_replay.decide("Sol Ring", [frame], registry, paper=catalogue, references=references)
        cases[condition] = {field: decision[field] for field in
                            ("edition", "reader_edition", "candidates", "reader_candidates", "reasons", "observations")}
    return cases


def run(dataset, reference_dir, geometries, model=None):
    if not scan_printing_match.available() or ((model or "artwork" in geometries) and not scan_visual.available()):
        raise ValueError("Install the scanner dependencies and the artwork model for detected geometry.")
    dataset = dataset.resolve()
    annotations = dataset / "corners.csv"
    if hashlib.sha256(annotations.read_bytes()).hexdigest() != ANNOTATIONS_SHA:
        raise ValueError("Use corners.csv from the pinned public dataset revision.")
    by_id = {}
    hashes = {}
    paper = scan_printing_review.paper_for("Sol Ring") if model else {}
    reader = scan_field_reader.PaddleReader(model) if model else None
    registry = scan_set_model.catalogue() if model else {}
    references = scan_planeswalker_stamp.cached_references(paper) if model else {}
    if model and (not registry or any(key not in paper for pair in PAIRS for key in pair)):
        raise ValueError("Install the paper and set catalogues with all four benchmark printings.")
    if model:
        exemplar = scan_planeswalker_stamp.EXEMPLAR
        path = scan_planeswalker_stamp.cached_references([exemplar])[exemplar]
        if path is None:
            raise ValueError(f"Cache the public {'/'.join(exemplar)} front used for the independent mark veto.")
        hashes["/".join(exemplar)] = hashlib.sha256(path.read_bytes()).hexdigest()
    for pair in PAIRS:
        refs = ({key: reference_dir / (card_id + ".jpg") for key, card_id in pair.items()}
                if reference_dir else scan_planeswalker_stamp.cached_references(pair))
        for key, card_id in pair.items():
            if not refs[key] or not refs[key].is_file():
                raise ValueError(f"Provide the public front for {'/'.join(key)} ({card_id}.jpg).")
            hashes[card_id] = hashlib.sha256(refs[key].read_bytes()).hexdigest()
            by_id[card_id] = key, refs
            references[key] = refs[key]

    summary = defaultdict(Counter)
    copies = defaultdict(Counter)
    rows = []
    with annotations.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            identity = by_id.get(row["card_id"])
            if identity is None:
                continue
            key, refs = identity
            expected = "/".join(key)
            file = (dataset / row["img_path"]).resolve()
            if not file.is_relative_to(dataset):
                raise ValueError("A frame path leaves the public dataset.")
            photo = file.read_bytes()
            labelled = [(float(row[f"corner{i}_x"]), float(row[f"corner{i}_y"])) for i in range(4)]
            covered = covered_slot(photo, labelled)
            hit = (scan_visual.identify(photo) or {}) if reader or "artwork" in geometries else {}
            art = [candidate["illustration_id"] for candidate in hit.get("candidates", [])
                   if hit["confidence"] == "strong" and len(hit["candidates"]) == 1
                   and scan_visual.card_name(candidate) == "Sol Ring"]
            for geometry in geometries:
                corners = labelled if geometry == "labelled" else hit.get("corners")
                # Keep that geometry fixed for the mask intervention: this tests
                # loss of pixels at the mark without introducing a new detector.
                trials = [("observed", photo, refs), ("covered_slot", covered, refs)]
                for hidden in refs:
                    condition = "missing_marked" if hidden[0] == "plst" else "missing_source"
                    trials.append((condition, photo, {**refs, hidden: None}))
                readings = {}
                for condition, pixels, stamp_refs in trials:
                    result = scan_planeswalker_stamp.read_stamp(pixels, corners, references=stamp_refs)
                    readings[condition] = result
                    if result["state"] == "unreadable":
                        outcome = "withheld"
                    elif condition == "observed" and result["supports"] == [expected]:
                        outcome = "correct"
                    else:
                        outcome = "wrong"
                    summary[f"{geometry}/{condition}"][outcome] += 1
                    if condition == "observed":
                        copies[f"{geometry}/{expected}"][outcome] += 1
                record = {"edition": expected, "physical_copy": row["card_id"], "frame": int(row["frame_number"]),
                          "geometry": geometry, "corners": corners, "readings": readings}
                if reader:
                    frame = scan_verification_replay.observe(photo, corners, reader,
                                                             geometry=geometry, strong_illustrations=art)
                    record["catalogue"] = edition_trials(frame, key, paper, registry, references)
                    side = "marked" if key[0] == "plst" else "source"
                    for case, decision in record["catalogue"].items():
                        result = decision["edition"]
                        outcome = "withheld" if result is None else ("correct" if result == expected else "wrong")
                        summary[f"{geometry}/catalogue/{case}/{side}"][outcome] += 1
                rows.append(record)
    return {"annotations_sha256": ANNOTATIONS_SHA, "reference_sha256": hashes,
            "field_model_sha256": scan_field_reader.MODEL_SHA if reader else None,
            "summary": summary, "by_copy": copies, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--references", type=Path, help="Directory of Scryfall fronts named <card-id>.jpg.")
    parser.add_argument("--model", type=Path, help="Pinned English PP-OCRv5 ONNX for the full-catalogue comparison.")
    parser.add_argument("--geometry", choices=("both", "labelled", "artwork"), default="both")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    geometries = ("labelled", "artwork") if args.geometry == "both" else (args.geometry,)
    report = run(args.dataset, args.references, geometries, args.model)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": report["summary"], "by_copy": report["by_copy"]}, indent=2))


if __name__ == "__main__":
    main()
