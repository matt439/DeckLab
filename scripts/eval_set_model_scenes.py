"""Run the scanner's set classifiers on invented full-card scenes with known corners.

    python scripts/eval_set_model_scenes.py --models decklab/data/set-models --cases 48

Draws the complete front from geometric shapes, Aileron text and Keyrune glyphs.
All camera variants of a scene share the same front and pose. Nothing is sampled
from the training archives, card reference images, inventory or photographs.
"""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from decklab.lib import venv

venv.activate()
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from decklab.lib import scan_set_crops, scan_set_model


CARD = (1000, 1395)
DATA = ROOT / "decklab/data"
CONDITIONS = ("clear", "code_glare", "symbol_glare", "motion", "low_resolution", "obscured", "absent")
UNKNOWN = "_unreadable"


@lru_cache(maxsize=32)
def typeface(size):
    return ImageFont.load_default(size=size)


def select_marks(metadata, seed, limit):
    """Cover shared set codes plus classes that have only one of the two cues."""
    codes = set(metadata["code"]["labels"]) - {UNKNOWN}
    by_set = {code: glyph for glyph, aliases in metadata["symbol"]["aliases"].items() for code in aliases}
    groups = {"both": [], "code_only": [], "symbol_only": []}
    for code in sorted(codes | set(by_set)):
        group = "both" if code in codes and code in by_set else ("code_only" if code in codes else "symbol_only")
        groups[group].append((code, code if code in codes else None, by_set.get(code), group))
    rng = random.Random(seed)
    for entries in groups.values():
        rng.shuffle(entries)
    marks = []
    while len(marks) < limit and any(groups.values()):
        for group in ("both", "both", "both", "both", "code_only", "symbol_only"):
            if groups[group] and len(marks) < limit:
                marks.append(groups[group].pop())
    return marks


def make_front(code, glyph, glyph_font, seed, *, absent=False):
    rng = random.Random(seed)
    edge = tuple(rng.randint(10, 30) for _ in range(3))
    frame = rng.choice(((77, 85, 133), (108, 79, 54), (66, 108, 91), (115, 86, 120)))
    paper = tuple(rng.randint(197, 232) for _ in range(3))
    im = Image.new("RGB", CARD, edge)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((28, 27, 972, 1289), radius=32, fill=frame)
    draw.rounded_rectangle((47, 56, 951, 146), radius=25, fill=paper, outline=edge, width=5)
    draw.text((73, 76), f"Prism Study {rng.randrange(10, 100)}", font=typeface(44), fill=edge)
    draw.rectangle((61, 157, 939, 768), fill=(84, 102, 120), outline=edge, width=5)
    for _ in range(28):
        points = [(rng.randint(67, 932), rng.randint(167, 759)) for _ in range(3)]
        draw.polygon(points, fill=tuple(rng.randrange(50, 212) for _ in range(3)))
    top = rng.randint(774, 788)
    bottom = top + rng.randint(65, 78)
    draw.rounded_rectangle((46, top, 952, bottom), radius=16, fill=paper, outline=edge, width=5)
    draw.text((70, top + 12), "Artifact Creature", font=typeface(33), fill=edge)
    draw.rectangle((60, bottom + 10, 940, 1237), fill=paper, outline=edge, width=6)
    draw.text((84, bottom + 48), "Rotate the painted rings.", font=typeface(38), fill=edge)

    boxes = {}
    if glyph:
        char = chr(int(glyph, 16))
        box = glyph_font.getbbox(char)
        ink = Image.new("L", (box[2] - box[0], box[3] - box[1]))
        ImageDraw.Draw(ink).text((-box[0], -box[1]), char, font=glyph_font, fill=255)
        ink = ImageOps.contain(ink, (rng.randint(55, 68), rng.randint(39, 46)), Image.Resampling.LANCZOS)
        left = rng.randint(907, 918) - ink.width
        y = (top + bottom - ink.height) // 2
        skin = rng.choice(((33, 30, 37), (122, 116, 127), (152, 113, 46), (160, 78, 38)))
        if not absent:
            im.paste(edge, (left + 1, y + 1), ink)
            im.paste(skin, (left, y), ink)
            boxes["symbol"] = (left, y, left + ink.width + 1, y + ink.height + 1)
    foot_x = rng.randint(58, 68)
    colour = tuple(rng.randint(213, 245) for _ in range(3))
    foot = typeface(rng.randint(20, 23))
    draw.text((foot_x, 1302), f"U {rng.randrange(1000):04}", anchor="lt", font=foot, fill=colour)
    if code and not absent:
        y = rng.randint(1330, 1336)
        word = code.upper()
        box = draw.textbbox((foot_x, y), word, anchor="lt", font=foot)
        draw.text((foot_x, y), word, anchor="lt", font=foot, fill=colour)
        draw.text((box[2] + 5, y), "• EN", anchor="lt", font=foot, fill=colour)
        boxes["code"] = box
    return np.asarray(im), boxes


def render_camera(front, boxes, condition, seed):
    rng = random.Random(seed)
    src = front.copy()
    if condition in ("code_glare", "symbol_glare"):
        cue = condition.split("_")[0]
        if cue in boxes:
            left, top, right, bottom = boxes[cue]
            halfband = max(1., (right - left) * .12)
            patch = src[top-3:bottom+4, left-4:right+5]
            yy, xx = np.ogrid[:patch.shape[0], :patch.shape[1]]
            distance = xx - 4 - (right - left) * .48 - (yy - patch.shape[0] / 2) * .19
            alpha = (.985 * np.exp(-.5 * (distance / halfband)**2))[..., None]
            patch[:] = np.rint(patch * (1 - alpha) + 253 * alpha).astype(np.uint8)
    if condition == "obscured":
        for left, top, right, bottom in boxes.values():
            src[top-3:bottom+4, left-3:right+4] = (245, 246, 249)

    width, height = 880, 1160
    corners = np.float32(((70, 62), (807, 70), (802, 1093), (73, 1090)))
    corners += np.float32([(rng.uniform(-19, 19), rng.uniform(-18, 18)) for _ in corners])
    w, h = CARD
    source = np.float32(((0, 0), (w, 0), (w, h), (0, h)))
    transform = cv.getPerspectiveTransform(source, corners)
    rgb = cv.warpPerspective(src, transform, (width, height), borderValue=(59, 32, 48))
    quality = 92
    if condition == "low_resolution":
        rgb = cv.resize(rgb, (350, 461), interpolation=cv.INTER_AREA)
        rgb = cv.GaussianBlur(rgb, (3, 3), .65)
        noise = np.random.default_rng(seed).normal(0, 2.8, (*rgb.shape[:2], 1))
        rgb = np.clip(rgb.astype(np.float32) + noise, 0, 255).astype(np.uint8)
        quality = 62
    elif condition == "motion":
        rgb = cv.filter2D(rgb, -1, np.eye(5, dtype=np.float32) / 5)
        quality = 77
    ok, encoded = cv.imencode(".jpg", cv.cvtColor(rgb, cv.COLOR_RGB2BGR), [cv.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("Could not encode mock card scene")
    return encoded.tobytes(), (corners / np.float32((width, height))).tolist()


def evaluate(args):
    if not scan_set_model.available(args.models):
        raise ValueError(f"Could not load the trained code and symbol models in {args.models}")
    meta = {task: json.loads((args.models / f"{task}.json").read_text(encoding="utf8")) for task in ("code", "symbol")}
    glyph_font = ImageFont.truetype(str(args.font), 110)
    marks = select_marks(meta, args.seed, args.cases)
    if not marks:
        raise ValueError("The two metadata files contain no visible labels")
    totals = {condition: {task: Counter() for task in ("code", "symbol")} for condition in CONDITIONS}
    rows = []
    quiet = Counter({"obscured": 0, "absent": 0})
    for index, (set_code, code, glyph, group) in enumerate(marks):
        seed = args.seed + index
        front, boxes = make_front(code, glyph, glyph_font, seed)
        for condition in CONDITIONS:
            if condition == "absent":
                pixels, positions = make_front(code, glyph, glyph_font, seed, absent=True)
            else:
                pixels, positions = front, boxes
            photo, corners = render_camera(pixels, positions, condition, seed)
            predictions = scan_set_model.predict(photo, corners, directory=args.models)
            evidence = scan_set_model.evidence(photo, corners, directory=args.models)
            row = {"set": set_code, "group": group, "condition": condition}
            if condition in ("obscured", "absent") and not evidence:
                quiet[condition] += 1
            for task, mark in (("code", code), ("symbol", glyph)):
                target = None if condition in ("obscured", "absent") else mark
                ranked = predictions.get(task, ())
                vote = evidence.get(task, ())
                top = ranked[0][0] if ranked else None
                correct_vote = bool(target and set_code in vote)
                counter = totals[condition][task]
                counter.update({"images": 1, "visible": int(bool(target)), "localized": int(bool(ranked)),
                                "localized_visible": int(bool(ranked and target)),
                                "raw_top1_correct_visible": int(bool(target and top == target)),
                                "accepted_correct": int(correct_vote), "accepted_wrong": int(bool(vote and not correct_vote)),
                                "accepted_on_hidden": int(bool(vote and not target)), "no_vote": int(not vote)})
                row[task] = {"target": target, "top": top, "probability": round(ranked[0][1], 5) if ranked else None,
                             "suggested_sets": vote}
            rows.append(row)
    bundle_files = [args.models / f"{task}.{ext}" for task in ("code", "symbol") for ext in ("onnx", "json")]
    return {"seed": args.seed, "cases": len(marks), "groups": Counter(m[3] for m in marks),
            "kind": "procedural mock fronts; known corners; ordinary upright layout",
            "models_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in bundle_files},
            "runtime_sha256": {module.__name__: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
                               for module in (scan_set_crops, scan_set_model)},
            "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "keyrune_font_sha256": hashlib.sha256(args.font.read_bytes()).hexdigest(),
            "text_font": typeface(18).getname(), "conditions": totals, "both_no_vote": quiet, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--font", type=Path, default=DATA / "set-dataset-assets/keyrune-v3.19.0/keyrune.ttf")
    parser.add_argument("--cases", type=int, default=48, help="number of distinct code/alias cases")
    parser.add_argument("--seed", type=int, default=894329)
    parser.add_argument("--out", type=Path, default=DATA / "set-model-evaluation/procedural-scenes.json")
    args = parser.parse_args()
    if args.cases < 1 or args.seed < 0 or not args.font.is_file():
        parser.error("Supply a positive case count, a nonnegative seed and the local Keyrune font")
    report = evaluate(args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(f"{report['cases']} procedural fronts, {len(report['rows'])} whole-card views: {args.out}")
    for name, counters in report["conditions"].items():
        summary = ", ".join(f"{task} {scores['accepted_correct']} correct, {scores['accepted_wrong']} wrong, "
                            f"{scores['no_vote']} no vote" for task, scores in counters.items())
        print(f"{name}: {summary}")


if __name__ == "__main__":
    main()
