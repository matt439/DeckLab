"""Compare literal collector-field reads on 19 public physical Sol Ring fronts.

Input is a local copy of HanClinto/solring-eval at 11f4c7ba2201dfc67df88093ed49ca8013f23b14
(corners.csv and data/frames/), plus the English mobile PP-OCRv5 ONNX asset from
https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/en_PP-OCRv5_rec_mobile.onnx
No downloads. Use Deck Lab's scanner dependencies. On Linux the comparator is Tesseract.
On Windows the comparator is Windows OCR; --tesseract-wsl Ubuntu adds that distro's Tesseract.

    python scripts/eval_scan_field_reader.py DATASET MODEL --out fields.json
    python scripts/eval_scan_field_reader.py DATASET MODEL --geometry artwork --out detected.json

Labelled geometry uses the dataset's supplied quadrilaterals. Artwork geometry detects the
corners with Deck Lab's installed visual scanner. Both run the same two-row locator.
Each edition contributes its first, middle and last frame by frame number.
The report scores raw top-one normalized strings, including wrong strings and abstentions.
Each field is a separate read. A plausible printed code/number is insufficient evidence
for an automatic edition. Repeated poses share the same physical copy and artwork.
"""
import argparse
import csv
import hashlib
import itertools
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decklab.lib import scan, scan_visual, venv

venv.activate()
import cv2 as cv
import numpy as np
import onnxruntime as ort

MODEL_SHA = "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8"
ANNOTATIONS_SHA = "6ede659cb007c9895578c3c91888f916b20593da1607b5bdfab5205bb7e9f08d"
# Literal visible code and numerator transcribed from the public reference fronts.
# The mb1 and phed dataset IDs resolve to https://scryfall.com/card/plst/C18-222/sol-ring
# and https://scryfall.com/card/plst/C21-263/sol-ring respectively. Their printed marks
# reproduce the originals. C13 and CMD have a different footer layout.
LABELS = {
    "khc": ("KHC", "104"), "c16": ("C16", "272"), "clb": ("CLB", "871"),
    "mb1": ("C18", "222"), "c20": ("C20", "252"), "afc": ("AFC", "215"),
    "c15": ("C15", "268"), "phed": ("C21", "263"), "nec": ("NEC", "161"),
    "c21": ("C21", "263"), "cmr": ("CMR", "472"), "c18": ("C18", "222"),
    "znc": ("ZNC", "120"), "c14": ("C14", "270"), "dmc": ("DMC", "190"),
    "c17": ("C17", "223"), "c19": ("C19", "221"), "cma": ("CMA", "231"),
    "cm2": ("CM2", "217"),
}


def field_lines(image, corners):
    width, height = 800, 1117
    quad = np.float32(corners) * np.float32(image.shape[1::-1])
    dst = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    aligned = cv.warpPerspective(image, cv.getPerspectiveTransform(quad, dst), (width, height),
                                 flags=cv.INTER_CUBIC)
    grey = cv.cvtColor(aligned, cv.COLOR_BGR2GRAY)
    # Pick two baselines that expose strokes at the left side of the collector block.
    edges = np.abs(np.diff(grey[:, 51:92].astype(float), axis=1)).mean(axis=1)
    energy = np.convolve(edges, np.ones(9) / 9, "same")
    top = max(range(round(height * .929), round(height * .954)), key=lambda y: energy[y] + energy[y + 20])
    return {"number": aligned[top-10:top+11, 38:166], "code": aligned[top+10:top+31, 38:149]}


def physical_inputs(dataset, geometry):
    groups = defaultdict(list)
    data_root = dataset.resolve()
    annotations = dataset / "corners.csv"
    if hashlib.sha256(annotations.read_bytes()).hexdigest() != ANNOTATIONS_SHA:
        raise ValueError("Use corners.csv from the pinned public dataset revision.")
    with annotations.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["set_code"] in LABELS:
                groups[row["set_code"]].append(row)
    if set(groups) != set(LABELS) or any(len(group) < 3 for group in groups.values()):
        raise ValueError("This evaluation needs all 19 labelled two-row printings and at least three poses each.")
    for edition, recordings in groups.items():
        recordings.sort(key=lambda row: int(row["frame_number"]))
        for row in (recordings[0], recordings[len(recordings) // 2], recordings[-1]):
            file = (data_root / row["img_path"]).resolve()
            if not file.is_relative_to(data_root):
                raise ValueError("A frame path leaves the public dataset.")
            photo = file.read_bytes()
            image = cv.imdecode(np.frombuffer(photo, np.uint8), cv.IMREAD_COLOR)
            if geometry == "artwork":
                corners = (scan_visual.identify(photo) or {}).get("corners")
            else:
                corners = [(float(row[f"corner{i}_x"]), float(row[f"corner{i}_y"])) for i in range(4)]
            lines = field_lines(image, corners) if corners else {}
            for field, target in zip(("code", "number"), LABELS[edition]):
                yield ({"edition": edition, "frame": int(row["frame_number"]), "field": field,
                        "expected": target, "image_sha256": hashlib.sha256(photo).hexdigest(),
                        "located": bool(corners)}, lines.get(field))


def negative_inputs():
    """Field-free blank, noisy, illegible, and printed bin-label strips, separate from physical cards."""
    rng = np.random.default_rng(20261211)
    for field, width in (("code", 111), ("number", 128)):
        for kind in ("blank-light", "blank-dark", "grain", "clipped-strokes", "bin-label"):
            roi = np.full((21, width, 3), 244 if kind == "blank-light" else 25, np.uint8)
            if kind == "grain":
                roi = rng.integers(35, 88, roi.shape, dtype=np.uint8)
            if kind == "clipped-strokes":
                cv.putText(roi, "C18" if field == "code" else "222", (3, 2), cv.FONT_HERSHEY_DUPLEX,
                           .63, (232, 232, 232), 1, cv.LINE_AA)
            if kind == "bin-label":
                cv.putText(roi, "BOX" if field == "code" else "402", (6, 17), cv.FONT_HERSHEY_DUPLEX,
                           .63, (232, 232, 232), 1, cv.LINE_AA)
            yield {"control": kind, "field": field, "expected": None}, roi


def normalized(field, text):
    text = text.strip().upper()
    if field == "code":
        match = re.match(r"^([A-Z0-9]{2,5})(?:[^A-Z0-9]|$)", text)
        if not match:
            return ""
        token = match[1]
        return token[:-2] if len(token) == 5 and token.endswith("EN") else token
    match = re.match(r"^(\d{1,4})(?:[/\s]|$)", text)
    return (match[1].lstrip("0") or "0") if match else ""


class PaddleReader:
    def __init__(self, model):
        if hashlib.sha256(model.read_bytes()).hexdigest() != MODEL_SHA:
            raise ValueError("Pass the pinned English mobile PP-OCRv5 model.")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
        labels = self.session.get_modelmeta().custom_metadata_map["character"].splitlines()
        self.alphabet = ["", *labels, " "]

    def read(self, line):
        if np.median(cv.cvtColor(line, cv.COLOR_BGR2GRAY)) < 128:
            line = 255 - line
        height, width = line.shape[:2]
        resized_width = math.ceil(48 * width / height)
        view = cv.resize(line, (resized_width, 48), interpolation=cv.INTER_LINEAR)
        tensor = np.zeros((1, 3, 48, max(320, resized_width)), np.float32)
        tensor[:, :, :, :resized_width] = view.transpose(2, 0, 1).astype(np.float32) / 127.5 - 1
        predictions = self.session.run(None, {"x": tensor})[0][0]
        tokens, scores = [], []
        last = None
        for step in predictions:
            char = int(np.argmax(step))
            if char and char != last:
                tokens.append(self.alphabet[char])
                scores.append(float(step[char]))
            last = char
        return "".join(tokens), statistics.mean(scores) if scores else 0


def wsl_path(path):
    return "/mnt/" + path.drive[0].lower() + path.as_posix()[2:]


def tesseract_lines(paths, directory, distro):
    # One invocation returns a page per line, including a page for a blank.
    command = ["wsl.exe", "-d", distro, "--", "tesseract"] if distro else ["tesseract"]
    def native_path(path):
        return wsl_path(path) if distro else str(path)
    manifest = directory / "lines.txt"
    manifest.write_text("".join(native_path(path) + "\n" for path in paths), encoding="utf-8", newline="\n")
    version = subprocess.check_output([*command, "--version"], encoding="utf-8").splitlines()[0]
    result = subprocess.run([*command, native_path(manifest), "stdout", "-l", "eng", "--psm", "7"],
                            capture_output=True, check=True, timeout=180)
    pages = result.stdout.decode("utf-8").split("\f")
    if len(pages) == len(paths) + 1 and not pages[-1].strip():
        pages.pop()
    if len(pages) != len(paths):
        raise ValueError(f"Tesseract returned {len(pages)} pages for {len(paths)} field crops.")
    return version, pages


def run(args):
    paddle = PaddleReader(args.model)
    windows = os.name == "nt" and bool(scan._powershell())
    tesseract = bool(args.tesseract_wsl or shutil.which("tesseract"))
    if not (windows or tesseract):
        raise ValueError("Install a native OCR comparator or specify --tesseract-wsl DISTRO on Windows.")
    if args.geometry == "artwork" and not scan_visual.available():
        raise ValueError("The artwork scanner is required for unlabelled corner detection.")
    engines = ["paddle"] + (["windows"] if windows else []) + (["tesseract"] if tesseract else [])
    versions = {"host": platform.platform(), "opencv": cv.__version__, "onnxruntime": ort.__version__,
                "model_sha256": MODEL_SHA, "python": platform.python_version()}
    rows, times = [], []
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp).resolve()
        paths, indices = [], []
        for row, line in itertools.chain(physical_inputs(args.dataset, args.geometry), negative_inputs()):
            row["reads"] = {}
            if line is not None:
                start = time.perf_counter()
                text, confidence = paddle.read(line)
                times.append((time.perf_counter() - start) * 1000)
                row["reads"]["paddle"] = {"text": text, "confidence": confidence}
                grey = cv.cvtColor(line, cv.COLOR_BGR2GRAY)
                if np.median(grey) < 128:
                    grey = 255 - grey
                grey = cv.resize(grey, None, fx=2, fy=2, interpolation=cv.INTER_CUBIC)
                path = scratch / f"field-{len(rows)}.png"
                if not cv.imwrite(str(path), cv.copyMakeBorder(grey, 15, 15, 15, 15, cv.BORDER_CONSTANT, value=255)):
                    raise OSError("Could not write the native OCR input.")
                if windows:
                    row["reads"]["windows"] = {"text": " ".join(scan.windows_ocr(path))}
                paths.append(path)
                indices.append(len(rows))
            rows.append(row)
        if tesseract:
            versions["tesseract"], texts = tesseract_lines(paths, scratch, args.tesseract_wsl)
            for index, text in zip(indices, texts, strict=True):
                rows[index]["reads"]["tesseract"] = {"text": text.strip()}
    totals = {}
    for row in rows:
        group = ("controls" if "control" in row else "physical") + "-" + row["field"]
        counts = totals.setdefault(group, {e: {"correct": 0, "wrong": 0, "withheld": 0} for e in engines})
        for engine in engines:
            result = row["reads"].setdefault(engine, {"text": ""})
            parsed = normalized(row["field"], result["text"])
            result["parsed"] = parsed
            outcome = ("correct" if parsed == row["expected"] else "wrong") if parsed else "withheld"
            counts[engine][outcome] += 1
    pairs = defaultdict(list)
    for row in rows:
        if "edition" in row:
            pairs[row["edition"], row["frame"]].append(row)
    both_correct = {engine: sum(all(r["reads"][engine]["parsed"] == r["expected"] for r in pair)
                                for pair in pairs.values()) for engine in engines}
    return {"geometry": args.geometry, "versions": versions, "totals": totals,
            "physical_poses": len(pairs), "both_fields_correct": both_correct,
            "median_paddle_ms_per_read": round(statistics.median(times), 2), "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--geometry", choices=("labelled", "artwork"), default="labelled")
    parser.add_argument("--tesseract-wsl", metavar="DISTRO")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.tesseract_wsl and os.name != "nt":
        parser.error("--tesseract-wsl is for Windows. Linux uses tesseract from PATH.")
    report = run(args)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"fields": report["totals"], "both_physical_fields": report["both_fields_correct"]}, indent=2))


if __name__ == "__main__":
    main()
