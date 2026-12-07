"""Score frozen set classifiers on every row of a newly seeded synthetic validation archive."""
import argparse
from collections import Counter
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import onnxruntime as ort
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.set_model_metrics import evaluate, unknown_report


SIZES = {"code": (128, 48), "symbol": (160, 96)}
UNKNOWN = "_unreadable"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class Split:
    def __init__(self, directory, task, split):
        stem = f"{task}-{split}"
        manifest = directory / f"{stem}.jsonl"
        self.archive = directory / f"{stem}.zip"
        with manifest.open(encoding="utf-8") as stream:
            self.rows = [json.loads(line) for line in stream if line.strip()]
        self.paths = [row["path"] for row in self.rows]
        if not self.rows or len(set(self.paths)) != len(self.rows):
            raise ValueError(f"Empty or duplicate manifest paths in {manifest}")
        for row in self.rows:
            prefix = f"class_{row['label']}/"
            name = row["path"].removeprefix(prefix)
            if (not row["path"].startswith(prefix) or not name.endswith(".png") or not name[:-4].isascii()
                    or not name[:-4].isdigit() or not row.get("condition")):
                raise ValueError(f"Unlabelled or misplaced image in {manifest}: {row['path']}")
        self.digests = {"manifest_sha256": sha(manifest), "archive_sha256": sha(self.archive)}

    def samples(self, size):
        with ZipFile(self.archive) as archive:
            if sorted(archive.namelist()) != sorted(self.paths):
                raise ValueError(f"{self.archive} entries differ from the indexed paths")
            for row in self.rows:
                with Image.open(BytesIO(archive.read(row["path"])), formats=("PNG",)) as image:
                    if image.mode != "RGB" or image.size != size:
                        raise ValueError(f"Expected RGB {size} in {self.archive}/{row['path']}")
                    pixels = np.asarray(image)
                yield row, pixels, hashlib.sha256(pixels).digest()


def load_graph(models, task):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    graph = (models / f"{task}.onnx").read_bytes()
    meta = load_json(models / f"{task}.json")
    labels = meta["labels"]
    width, height = SIZES[task]
    if (meta["version"] != 1 or meta["task"] != task or hashlib.sha256(graph).hexdigest() != meta["sha256"]
            or not isinstance(labels, list) or UNKNOWN not in labels or len(set(labels)) != len(labels)
            or meta["size"] != [width, height] or not 0 < meta["temperature"] < float("inf")
            or not 0 <= meta["min_confidence"] <= 1):
        raise ValueError(f"Invalid {task} model metadata or graph hash")
    session = ort.InferenceSession(graph, sess_options=opts, providers=["CPUExecutionProvider"])
    source, = session.get_inputs()
    output, = session.get_outputs()
    if (source.name != "image" or source.type != "tensor(float)" or source.shape[1:] != [3, height, width]
            or output.name != "logits" or output.type != "tensor(float)" or output.shape[1:] != [len(labels)]):
        raise ValueError(f"Incompatible {task} graph inputs or outputs")
    return session, meta


def predict(session, split, size, labels, batch_size):
    logits = np.empty((len(split.rows), len(labels)), dtype=np.float32)
    validation_pixels = {}
    batch = []
    for index, (row, pixels, digest) in enumerate(split.samples(size), 1):
        # Fully obscured patches can have exactly one RGB colour. The generator may
        # independently render the same blank negative in several splits.
        uniform_negative = row["label"] == UNKNOWN and bool(np.all(pixels == pixels[0, 0]))
        validation_pixels[digest] = uniform_negative and validation_pixels.get(digest, True)
        batch.append(pixels)
        if len(batch) == batch_size or index == len(split.rows):
            image = np.ascontiguousarray(np.stack(batch).transpose(0, 3, 1, 2), dtype=np.float32) / 255
            output, = session.run(["logits"], {"image": image})
            if output.shape != (len(batch), len(labels)) or not np.isfinite(output).all():
                raise ValueError("Unexpected or nonfinite classifier output")
            logits[index - len(batch):index] = output
            batch.clear()
    return logits, validation_pixels


def compare(source, size, validation_pixels):
    blanks = 0
    for row, _, digest in source.samples(size):
        if digest not in validation_pixels:
            continue
        if not validation_pixels[digest] or row["label"] != UNKNOWN:
            raise ValueError(f"Validation pixels repeat {source.archive.name}/{row['path']}")
        blanks += 1
    return {**source.digests, "rows": len(source.rows), "repeated_uniform_negative_rows": blanks,
            "other_repeated_rows": 0}


def score(task, args, dataset):
    session, meta = load_graph(args.models, task)
    labels = meta["labels"]
    size = SIZES[task]
    validation = Split(args.data, task, "validation")
    counts = Counter(row["label"] for row in validation.rows)
    if set(counts) != set(labels) or set(dataset["classes"][task]) != set(labels) - {UNKNOWN}:
        raise ValueError(f"Validation and model classes differ for {task}")
    expected = dataset["counts_per_class"]["validation"]
    unknown_count = dataset.get("unknown_counts", {}).get("validation", expected)
    if any(count != (unknown_count if label == UNKNOWN else expected) for label, count in counts.items()):
        raise ValueError(f"{task} validation counts differ from dataset.json")
    if task == "symbol" and load_json(args.data / "symbol-aliases.json") != meta["aliases"]:
        raise ValueError("Validation and model expansion-symbol aliases differ")
    reference = args.models / "evaluation" / f"{task}.json"
    training = load_json(reference) if reference.is_file() else {}
    if training and training["graph_sha256"] != meta["sha256"]:
        raise ValueError(f"{reference} belongs to a different graph")
    if training.get("dataset_seed") == dataset["seed"]:
        raise ValueError("Frozen evaluation requires a fresh dataset seed")
    if args.training_data and training.get("dataset_metadata_sha256"):
        if training["dataset_metadata_sha256"] != sha(args.training_data / "dataset.json"):
            raise ValueError("Supplied original dataset metadata differs from the training report")
    for key in ("train_data", "validation_data"):
        prior = training.get(key, {})
        if any(prior.get(k) == value for k, value in validation.digests.items()):
            raise ValueError(f"{task} validation repeats the model's recorded {key} archive or manifest")
    logits, validation_pixels = predict(session, validation, size, labels, args.batch_size)
    sources = {}
    # Audit the new corpus's own train partition when supplied (validation-only exports work too).
    if any((args.data / f"{task}-train.{ext}").exists() for ext in ("zip", "jsonl")):
        sources["same_seed_train"] = compare(Split(args.data, task, "train"), size, validation_pixels)
    if args.training_data:
        for split in ("train", "validation"):
            original = Split(args.training_data, task, split)
            if training and original.digests != training[f"{split}_data"]:
                raise ValueError(f"Supplied original {split} differs from the training report")
            if any(value == original.digests[k] for k, value in validation.digests.items()):
                raise ValueError(f"Fresh evaluation repeats the original {split} archive or manifest")
            sources[f"original_{split}"] = compare(original, size, validation_pixels)
    truth = [row["label"] for row in validation.rows]
    conditions = [row["condition"] for row in validation.rows]
    # Match the trainer's unsupported-identity families and combined blank/fragment group.
    groups = [("" if row["label"] != UNKNOWN else row["negative_kind"]
               if row.get("negative_kind", "").startswith("unsupported-") else "blank-or-other")
              for row in validation.rows]
    temperature, threshold = meta["temperature"], meta["min_confidence"]
    report = evaluate(logits, truth, labels, conditions, temperature, threshold)
    report.update({"graph_sha256": meta["sha256"], "metadata_sha256": sha(args.models / f"{task}.json"),
                   "temperature": temperature, "min_confidence": threshold, "validation_data": validation.digests,
                   "training_report_sha256": sha(reference) if training else None, "row_pixel_checks": sources,
                   "unknown_groups": unknown_report(logits, truth, labels, groups, temperature, threshold)})
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="fresh generated dataset")
    parser.add_argument("--models", type=Path, default=ROOT / "decklab/data/set-models",
                        help="directory of frozen graphs and class maps")
    parser.add_argument("--output", type=Path, required=True, help="new JSON report file")
    parser.add_argument("--task", choices=("both", *SIZES), default="both")
    parser.add_argument("--training-data", type=Path, help="original corpus for checking cross-corpus pixel overlap")
    parser.add_argument("--batch-size", type=int, default=64)
    args = parser.parse_args(argv)
    if args.output.exists() or args.batch_size < 1:
        parser.error("Choose a new report path and a positive batch size")
    try:
        dataset = load_json(args.data / "dataset.json")
        report = {"evaluation": "frozen synthetic validation, all rows", "onnxruntime": ort.__version__,
                  "provider": "CPUExecutionProvider", "dataset_seed": dataset["seed"],
                  "dataset_metadata_sha256": sha(args.data / "dataset.json"), "tasks": {}}
        if args.training_data:
            original = load_json(args.training_data / "dataset.json")
            if original["seed"] == dataset["seed"]:
                raise ValueError("Supplied original corpus uses the evaluation seed")
            report["original_dataset_seed"] = original["seed"]
            report["original_dataset_metadata_sha256"] = sha(args.training_data / "dataset.json")
        for task in SIZES if args.task == "both" else (args.task,):
            result = report["tasks"][task] = score(task, args, dataset)
            print(f"{task}: {result['count']} rows; known top-1 {result['known_top1']:.2%}, "
                  f"{result['accepted_count']} accepted, {result['accepted_wrong']} wrong", flush=True)
        output = json.dumps(report, indent=2, allow_nan=False) + "\n"
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as file:
            file.write(output)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
