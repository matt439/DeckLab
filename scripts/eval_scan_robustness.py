"""Exercise the scanner on reproducible camera distortions of cached public Scryfall fronts.

    python scripts/eval_scan_robustness.py --cards 12 --out report.json

Requires the local scanner, its card index, public front cache, OpenCV and Node.
The server reads each JPEG without its label. The real browser assessment then
decides whether to count a name, suggest a printing or require review. No DB,
network, household photos or card records. A digital front cannot certify finish.
An automatic edition includes a recognized set and number that still needs a
finish choice. First suggestions include unconfirmed review choices.
For field sensitivity/specificity, name alternatives are similar spellings in
the local catalogue. Set alternatives are other paper releases of the same
name, preferring shared illustrations. Choose both before any image is read.
"""
import argparse
from collections import Counter, defaultdict
import difflib
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from decklab.lib import venv

venv.activate()
import cv2 as cv
import numpy as np

from decklab.lib import cards, scan, scan_set_model, scan_visual
from decklab.lib.api import collection_scan
from scripts.eval_set_model_references import cached_fronts, select_sources, stable_seed
from scripts.scan_quality_metrics import evaluate

CONDITIONS = ("clear", "uneven-light", "reflection", "motion", "off-centre", "distant",
              "clipped-footer", "combined", "two-frames")
SIZE = (840, 1000)


def background(rng):
    """A textured, non-uniform tabletop; the camera never receives the true corners."""
    width, height = SIZE
    low = rng.normal(90, 21, (18, 14)).astype(np.float32)
    field = cv.resize(low, (width, height), interpolation=cv.INTER_CUBIC)
    fine = rng.normal(0, 5, (height, width))
    return np.uint8(np.clip((field + fine)[:, :, None] + [3, 12, 26], 0, 255))


def jpeg(scene):
    ok, encoded = cv.imencode(".jpg", scene, [cv.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise ValueError("Could not encode the evaluation frame")
    return encoded.tobytes()


def capture(front, condition, seed, alternate=False):
    rng = np.random.default_rng(seed)
    desk = background(rng)
    h, w = front.shape[:2]
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    quad = np.float32([[111, 68], [727, 68], [727, 928], [111, 928]])
    if condition in ("off-centre", "combined", "two-frames"):
        # The top and bottom text now fall outside the nominal horizontal strips.
        quad = np.float32([[238, 142], [701, 310], [483, 910], [38, 740]])
    elif condition == "distant":
        quad = np.float32([[84, 115], [264, 157], [202, 420], [28, 367]])
    elif condition == "clipped-footer":
        quad = np.float32([[117, 200], [756, 155], [810, 1065], [193, 1090]])
    if alternate:
        quad += np.float32([[10, 8], [12, 1], [0, -7], [-10, -5]])
    quad += rng.uniform(-12, 12, quad.shape).astype(np.float32)
    front = front.copy()
    y, x = np.mgrid[:h, :w]
    if condition in ("reflection", "combined", "two-frames"):
        # A sleeve reflection crosses the title (alternate: footer) diagonally.
        line = (.91 if alternate else .07) + .32 * (x / w - .40)
        highlight = np.exp(-.5 * ((y / h - line) / .046) ** 2)[:, :, None] * .97
        front = np.uint8(front * (1 - highlight) + 253 * highlight)
    if condition in ("uneven-light", "combined", "two-frames"):
        falloff = .14 + .49 * (.6 * x / w + .4 * y / h)
        front = np.uint8(np.clip(front * falloff[:, :, None] * [.72, .92, 1.14] +
                                 rng.normal(0, 3, front.shape), 0, 255))
    transform = cv.getPerspectiveTransform(src, quad)
    scene = cv.warpPerspective(front, transform, SIZE, dst=desk, borderMode=cv.BORDER_TRANSPARENT)
    if condition in ("motion", "combined", "two-frames"):
        width = 5 if alternate else 9
        kernel = np.eye(width, dtype=np.float32) / width
        scene = cv.filter2D(scene, -1, kernel)
    return jpeg(scene)


def negatives(seed):
    rng = np.random.default_rng(seed)
    desk = background(rng)
    yield "empty-table", jpeg(desk)
    cv.rectangle(desk, (130, 74), (728, 928), (45, 45, 45), -1)
    cv.rectangle(desk, (140, 84), (718, 918), (110, 115, 110), 4)
    yield "empty-sleeve", jpeg(desk)
    cv.rectangle(desk, (185, 104), (670, 890), (229, 226, 223), -1)
    for i, label in enumerate(["PAPER SUPPLIES", "CODE 0742", "PACK OF TWELVE", "REFERENCE 34/96"]):
        cv.putText(desk, label, (200, 190 + i * 120), cv.FONT_HERSHEY_SIMPLEX, 1.15, (25, 25, 30), 2)
    yield "printed-label", jpeg(desk)
    for label, y in (("bin-name-label", 340), ("title-position-label", 69)):
        divider = np.full((936, 672, 3), (190, 205, 210), np.uint8)
        cv.putText(divider, "Llanowar Elves", (42, y), cv.FONT_HERSHEY_SIMPLEX,
                   1.45, (26, 28, 32), 3, cv.LINE_AA)
        yield label, jpeg(divider)


def impostors(card, names):
    """Predeclare one competing title and one alternative paper edition where possible."""
    close = difflib.get_close_matches(card["name"], names, n=2, cutoff=.45)
    other = next((name for name in close if name != card["name"]), None)
    rivals = {"name": other} if other else {}
    siblings = [p for p in cards.printings(card["name"]) if cards.is_paper_printing(p) and p["set"] != card["set"]]
    if siblings:
        # Reprints with the very same illustration are the hardest edition distractors.
        nearest = min(siblings, key=lambda p: (
            not (p.get("illustration_id") and p["illustration_id"] == card.get("illustration_id")),
            abs(int(p["released_at"][:4]) - int(card["released_at"][:4])), p["set"], p["collector_number"]))
        rivals["set"] = nearest["set"]
    return rivals


def recognize(expected, condition, primary, alternate=None, *, edition=None, impostor=None, denoise_collector=False):
    started = time.perf_counter()
    # Printing comparison inspects the disk cache first. Make its optional
    # download of missing references a cache miss on every run.
    with patch.object(cards, "image_path", return_value=None):
        options = {"denoise_collector": True} if denoise_collector else {}
        result = collection_scan.recognize_capture((primary, "jpg"), (alternate, "jpg") if alternate else None, **options)
    result = collection_scan.describe_capture(result)
    return {"expected": expected, "expected_edition": edition, "impostor": impostor or {},
            "condition": condition, "answer": result,
            "milliseconds": round((time.perf_counter() - started) * 1000),
            "frame_sha256": [hashlib.sha256(b).hexdigest() for b in (primary, alternate) if b]}


def score(rows):
    helper = Path(__file__).with_name("eval_scan_decisions.cjs")
    answers = json.dumps([row.pop("answer") for row in rows], ensure_ascii=True)
    response = subprocess.run(["node", str(helper)], input=answers, text=True,
                              encoding="utf-8", capture_output=True)
    if response.returncode:
        raise RuntimeError(response.stderr)
    totals = defaultdict(Counter)
    for row, decision in zip(rows, json.loads(response.stdout), strict=True):
        row.update(decision)
        expected = row["expected"]
        name, edition = (expected["name"], row["expected_edition"]) if expected else (None, None)
        for counts in (totals[row["condition"]], totals["all cards" if expected else "no card"]):
            counts["cases"] += 1
            predictions = [("automatic_name", decision["accepted"].get("name"), name),
                           ("automatic_edition", decision["automatic_edition"], edition),
                           ("first_name", decision["first_name"], name),
                           ("first_edition", decision["first_edition"], edition)]
            for key, observed, truth in predictions:
                if observed is not None:
                    counts[key + ("_correct" if observed == truth else "_wrong")] += 1
    for condition, counts in totals.items():
        if condition == "all cards":
            group = [row for row in rows if row["expected"]]
        elif condition == "no card":
            group = [row for row in rows if not row["expected"]]
        else:
            group = [row for row in rows if row["condition"] == condition]
        counts["median_recognition_ms"] = round(median(row["milliseconds"] for row in group))
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=int, default=12, help="distinct English conventional card families")
    parser.add_argument("--seed", type=int, default=20261210)
    parser.add_argument("--out", type=Path, help="optional JSON including expected labels and exact frame hashes")
    args = parser.parse_args()
    if args.cards < 1:
        parser.error("--cards must be positive")
    bulk = cards.bulk_path("default_cards")
    cache = cached_fronts(cards.IMAGES_DIR, bulk)
    selected = select_sources(cache, "holdout", args.seed, args.cards, bulk)
    if len(selected) != args.cards:
        parser.exit(1, f"Found {len(selected)} eligible distinct card families in the public cache; requested {args.cards}.\n")
    cards.info()
    names = cards.card_names()
    challenges = {card["id"]: impostors(card, names) for card in selected}
    engines = {"ocr": scan.engine_status(), "artwork": scan_visual.available()}
    if not engines["ocr"]["available"] and not engines["artwork"]:
        parser.exit(1, "Install a scanner engine before evaluating it.\n")
    rows = []
    for i, card in enumerate(selected, 1):
        key = card["set"], card["collector_number"]
        front = cv.imread(str(cache[key]))
        if front is None:
            raise ValueError(f"Could not read cached public front {'/'.join(key)}")
        truth = {"name": card["name"], "set": card["set"]}
        for condition in CONDITIONS:
            seed = stable_seed(args.seed, card["id"], condition)
            primary = capture(front, condition, seed)
            alternate = capture(front, condition, seed, True) if condition == "two-frames" else None
            rows.append(recognize(truth, condition, primary, alternate, edition="/".join(key),
                                  impostor=challenges[card["id"]]))
        print(f"{i}/{len(selected)} cards read", file=sys.stderr, flush=True)
    rows.extend(recognize(None, label, photo) for label, photo in negatives(args.seed))
    totals = score(rows)
    engines["set_models"] = scan_set_model.available()
    report = {"seed": args.seed, "engines": engines, "card_families": len(selected),
              "scope": ("Generated variants of cached digital fronts exercise server recognition and browser "
                        "decisions. They share source images, lack physical finish labels and bypass the shutter."),
              "summary": totals,
              "field_metrics": evaluate(rows), "presentations": rows}
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"scene_counts": totals, "field_metrics": report["field_metrics"]}, indent=2))


if __name__ == "__main__":
    main()
