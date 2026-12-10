"""Test the Sol Ring footer reader on an independent panel of straightened phone crops.

    python scripts/eval_scan_footer_transfer.py PANEL_DIR BASELINE.json MODEL.onnx --out results.json

BASELINE is the result of eval_scan_phone_crops.py on the same JPEGs. Read one
pair of strips per crop with the pinned field model and locator from
eval_scan_field_reader.py. Only an automatic deck name and one compatible paper
printing can propose an edition. No score cutoff, finish inference or writes to
the app. The separate missing-edition challenge removes the true catalogue key
before matching. Keeping the baseline name isolates the printed-pair decision.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.eval_scan_field_reader import MODEL_SHA, PaddleReader, cv, field_lines, np
from decklab.lib import cards, scan_set_model


def read_footer(photo, reader):
    image = cv.imdecode(np.frombuffer(photo, np.uint8), cv.IMREAD_COLOR)
    if image is None:
        raise ValueError("Could not decode a phone crop.")
    h, w = image.shape[:2]
    right, bottom = (w - 1) / w, (h - 1) / h
    lines = field_lines(image, [(0, 0), (right, 0), (right, bottom), (0, bottom)])
    reads = {}
    for field, line in lines.items():
        reads[field] = reader.read(line)[0].strip().upper()
    number = re.match(r"^(?:[CURMSL]\s*)?(\d{1,4})(?=[\s/]|[CURMSL]$|$)", reads["number"])
    code = re.match(r"^([A-Z0-9]{2,5})(?:[^A-Z0-9]|$)", reads["code"])
    word = code[1].lower() if code else ""
    if len(word) == 5 and word.endswith("en"):
        word = word[:-2]
    return reads, word, str(int(number[1])) if number else ""


def compatible(name, word, number, registry, *, missing=None):
    if not (name and word and number):
        return []
    hits, possible_reprints = {}, {}
    for key in cards.named_printing_keys(name):
        edition = "/".join(key)
        if edition == missing:
            continue
        printing = cards.printing(*key)
        if not cards.is_paper_printing(printing):
            continue
        words, printed_number = scan_set_model.footer_identity(key, registry)
        if word in words and (printed_number.lstrip("0") or "0").lower() == number:
            hits[edition] = printing
        if scan_set_model.may_reproduce_front(key):
            possible_reprints[edition] = printing
    # A commercial reprint can reuse the footer without encoding its source
    # in its own catalogue number. An unknown art ID leaves that option open.
    if hits:
        arts = {p.get("illustration_id") for p in hits.values()}
        for edition, printing in possible_reprints.items():
            art = printing.get("illustration_id")
            if not art or None in arts or art in arts:
                hits[edition] = printing
    return sorted(hits)


def run(directory, baseline, model):
    registry = scan_set_model.catalogue()
    if not registry:
        raise ValueError("Install the public set catalogue before running this experiment.")
    reader = PaddleReader(model)
    panel = directory.resolve()
    counts = defaultdict(Counter)
    results = []
    for row in baseline["crops"]:
        source = (panel / row["crop"]).resolve()
        if not source.is_relative_to(panel):
            raise ValueError("A phone crop path leaves the panel directory.")
        photo = source.read_bytes()
        if [hashlib.sha256(photo).hexdigest()] != row["frame_sha256"]:
            raise ValueError(f"Phone crop differs from the baseline: {row['crop']}")
        reads, word, number = read_footer(photo, reader)
        name = row["accepted"].get("name")
        hits = compatible(name, word, number, registry)
        proposal = hits[0] if len(hits) == 1 else None
        truth, existing = row["expected_edition"], row["storage_edition"]
        if truth is None:
            group = "controls"
        elif existing is None:
            group = "withheld"
        else:
            group = "previously_correct" if existing == truth else "previously_wrong"
        missing_hits = compatible(name, word, number, registry, missing=truth) if truth else []
        totals = counts[group]
        totals["samples"] += 1
        totals["trusted_name"] += bool(name)
        totals["parsed_pair"] += bool(word and number)
        totals["ambiguous"] += len(hits) > 1
        totals["truth_in_ambiguous"] += len(hits) > 1 and truth in hits
        totals["withheld"] += proposal is None
        totals["correct"] += bool(proposal and proposal == truth)
        totals["wrong"] += bool(proposal and proposal != truth)
        totals["wrong_with_true_edition_removed"] += len(missing_hits) == 1
        results.append({"crop": row["crop"], "baseline_storage_edition": existing, "expected": truth,
                        "reads": reads, "word": word, "number": number, "candidates": hits,
                        "true_edition_removed_candidates": missing_hits})
    return {"baseline_engines": baseline["engines"], "model_sha256": MODEL_SHA,
            "summary": counts, "crops": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.directory, json.loads(args.baseline.read_text(encoding="utf-8")), args.model)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
