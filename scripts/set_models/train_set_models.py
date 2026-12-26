"""Train and export the two optional CPU scanner classifiers from generated image archives.

Run with the training Python (PyTorch, NumPy, Pillow, ONNX and ONNX Runtime).
The scanner itself only consumes the exported ONNX and its JSON metadata.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import zipfile

import numpy as np
from PIL import Image
import torch
from torch import nn
from torch.nn import functional as F

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.set_models.lib.set_model_metrics import assess_rows, calibrate, calibrate_absence, partition_validation


SIZES = {"code": (128, 48), "symbol": (160, 96)}
UNKNOWN = "_unreadable"
ABSENT = "_absent"
SPECIAL = {ABSENT, UNKNOWN}
CATALOGUE = "paper-set-catalogue.json"
# The glyph and word classifiers have different open-set error distributions.
# Selected on development renders, before the frozen synthetic reporting cohort.
MAX_UNKNOWN_VOTE = {"code": .02, "symbol": .025}
EXPANDED_UNKNOWN_VOTE = {"code": .04, "symbol": .025}
MIN_ABSENCE_CONFIDENCE = .70


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def negative_group(row):
    if row["label"] != UNKNOWN:
        return ""
    kind = row.get("negative_kind", "")
    return kind if kind.startswith("unsupported-") else "blank-or-other"


class Split:
    def __init__(self, directory, task, split, labels=None):
        stem = f"{task}-{split}"
        archive = directory / f"{stem}.zip"
        manifest = directory / f"{stem}.jsonl"
        with manifest.open(encoding="utf-8") as stream:
            self.rows = [json.loads(line) for line in stream if line.strip()]
        counts = Counter(row["label"] for row in self.rows)
        if UNKNOWN not in counts or not set(counts) - SPECIAL:
            raise ValueError(f"{stem} needs a visible class and {UNKNOWN}")
        self.labels = sorted(counts) if labels is None else labels
        if set(self.labels) != set(counts):
            raise ValueError(f"{stem} classes differ from the training classes")
        label_indices = {label: i for i, label in enumerate(self.labels)}
        self.targets = torch.tensor([label_indices[row["label"]] for row in self.rows])
        self.counts = counts
        self.digests = {"archive_sha256": file_sha(archive), "manifest_sha256": file_sha(manifest)}
        width, height = SIZES[task]
        pixels = np.empty((len(self.rows), height, width, 3), dtype=np.uint8)
        with zipfile.ZipFile(archive) as images:
            paths = [row["path"] for row in self.rows]
            if len(images.infolist()) != len(paths) or len(set(paths)) != len(paths) or set(images.namelist()) != set(paths):
                raise ValueError(f"{stem} does not contain exactly the manifest's image paths")
            for i, path in enumerate(paths):
                with Image.open(io.BytesIO(images.read(path))) as image:
                    if image.size != (width, height) or image.mode != "RGB":
                        raise ValueError(f"{stem}/{path} expected RGB {width}x{height}")
                    pixels[i] = image
        self.images = torch.from_numpy(pixels)

    def cache(self, device):
        # Byte input keeps even a large corpus compact. Stay on host if a GPU is too small.
        if device.type == "cuda" and self.images.numel() < torch.cuda.mem_get_info(device)[0] * .38:
            self.images = self.images.to(device)
            self.targets = self.targets.to(device)

    def batch(self, indices, device):
        indices = indices.to(self.images.device)
        images = self.images[indices].permute(0, 3, 1, 2).to(device, dtype=torch.float32)
        return images.mul_(1 / 255), self.targets[indices].to(device)


def conv(in_channels, out_channels, stride=1, kernel=3):
    return nn.Sequential(
        nn.Conv2d(in_channels, out_channels, kernel, stride, kernel // 2, bias=False),
        nn.BatchNorm2d(out_channels), nn.ReLU(inplace=True),
    )


class Block(nn.Module):
    def __init__(self, channels):
        super().__init__()
        self.body = nn.Sequential(conv(channels, channels),
                                  nn.Conv2d(channels, channels, 3, padding=1, bias=False),
                                  nn.BatchNorm2d(channels))

    def forward(self, x):
        return F.relu(self.body(x) + x)


class Classifier(nn.Module):
    """Learn glyph shape with a small spatial head that retains character order."""

    def __init__(self, task, classes, *, contextual=False):
        super().__init__()
        self.contextual = contextual
        self.register_buffer("luma", torch.tensor([.299, .587, .114]).view(1, 3, 1, 1))
        self.features = nn.Sequential(
            conv(3 if contextual else 2, 24, stride=2, kernel=5), Block(24),
            conv(24, 40, stride=2), Block(40),
            conv(40, 64, stride=2), Block(64),
            conv(64, 96, stride=2), Block(96),
        )
        self.pool = nn.AvgPool2d(2) if task == "symbol" else nn.Identity()
        tiles = 15 if task == "symbol" else 24
        hidden = 512 if classes > 500 else 256
        self.head = nn.Sequential(nn.Flatten(), nn.Linear(96 * tiles, hidden), nn.LayerNorm(hidden),
                                  nn.ReLU(), nn.Dropout(.1), nn.Linear(hidden, classes))

    def forward(self, image):
        grey = (image * self.luma).sum(dim=1, keepdim=True)
        # Shape should survive changes in exposure, paper tint and metallic ink colour.
        # Refer the reduction to a local pixel first. Uniform exposure or flat
        # glare should center to zero on both PyTorch and the CPU ONNX backend.
        relative = grey - grey[:, :, :1, :1] if self.contextual else grey
        centered = relative - relative.mean(dim=(2, 3), keepdim=True)
        norm = centered * torch.rsqrt(centered.square().mean((2, 3), keepdim=True) + .0025)
        detail = norm - F.avg_pool2d(norm, 5, stride=1, padding=2, count_include_pad=False)
        # Keep absolute exposure for contextual crops. Centering alone makes a wiped-out
        # white region identical to a dark footer with no resolved text.
        cues = (norm, detail, grey - .5) if self.contextual else (norm, detail)
        features = self.features(torch.cat(cues, dim=1))
        return self.head(self.pool(features))


def jitter(images):
    """Vary the crop registration and contrast between presentations of a training row."""
    n = len(images)
    values = torch.rand((n, 6), device=images.device)
    angle = (values[:, 0] - .5) * .14
    sx, sy = .93 + values[:, 1] * .14, .92 + values[:, 2] * .16
    affine = torch.stack((angle.cos() * sx, -angle.sin() * sy, (values[:, 3] - .5) * .08,
                          angle.sin() * sx, angle.cos() * sy, (values[:, 4] - .5) * .10), dim=1)
    grid = F.affine_grid(affine.view(n, 2, 3), images.shape, align_corners=False)
    images = F.grid_sample(images, grid, padding_mode="border", align_corners=False)
    return torch.where((values[:, 5] < .08).view(n, 1, 1, 1), 1 - images, images)


def predict(model, data, indices, device, batch_size):
    model.eval()
    outputs = []
    with torch.inference_mode():
        for batch in torch.as_tensor(indices).split(batch_size):
            images, _ = data.batch(batch, device)
            outputs.append(model(images).float().cpu().numpy())
    return np.concatenate(outputs)


def fit(model, train, val, tune, args, device):
    start = time.monotonic()
    # Equalize visible set classes. The generator intentionally samples many different
    # unseen glyphs, words and washed-out crops into the single rejection class.
    visible_counts = [n for label, n in train.counts.items() if label not in SPECIAL]
    typical = float(np.median(visible_counts))
    weights = {label: typical / n for label, n in train.counts.items()}
    weights[UNKNOWN] = 1.
    if ABSENT in train.counts:
        # Both special states vary independently of vocabulary size. Keep a larger
        # catalogue from diluting their training signal to one class in a thousand.
        visible_count = sum(visible_counts)
        weights[UNKNOWN] = max(1., .08 * visible_count / train.counts[UNKNOWN])
        weights[ABSENT] = max(1., .025 * visible_count / train.counts[ABSENT])
    weights = [weights[label] for label in train.labels]
    loss_fn = nn.CrossEntropyLoss(weight=torch.tensor(weights, device=device), label_smoothing=.015)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.0025, weight_decay=.001)
    best_val, best_epoch, best = -1, 0, None
    history = []
    for epoch in range(1, args.epochs + 1):
        torch.manual_seed(args.seed + epoch)
        model.train()
        indices = torch.randperm(len(train.rows))
        running_loss = torch.zeros((), device=device)
        progress = (epoch - 1) / max(1, args.epochs - 1)
        lr = .00015 + .00235 * (1 + math.cos(math.pi * progress)) / 2
        optimizer.param_groups[0]["lr"] = lr
        for batch in indices.split(args.batch_size):
            images, targets = train.batch(batch, device)
            optimizer.zero_grad(set_to_none=True)
            images = jitter(images)
            with torch.autocast(device_type=device.type, dtype=torch.bfloat16,
                                enabled=device.type == "cuda" and torch.cuda.is_bf16_supported()):
                logits = model(images)
            loss = loss_fn(logits.float(), targets)
            loss.backward()
            optimizer.step()
            running_loss += loss.detach() * len(batch)
        predicted = predict(model, val, tune, device, args.batch_size)
        truth = val.targets.cpu().numpy()[tune]
        accuracy = float((predicted.argmax(axis=1) == truth).mean())
        loss = float(running_loss / len(indices))
        history.append({"epoch": epoch, "loss": loss, "tuning_top1": accuracy})
        if accuracy > best_val or (accuracy == best_val and epoch > best_epoch):
            best_val, best_epoch = accuracy, epoch
            best = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
        print(f"epoch {epoch}/{args.epochs} loss={loss:.4f} tuning top1={accuracy:.4f} "
              f"elapsed={time.monotonic()-start:.0f}s", flush=True)
    model.load_state_dict(best)
    return history, best_epoch


def export_verified(model, path, examples):
    import onnx
    import onnxruntime as ort

    model = model.cpu().eval().to(memory_format=torch.contiguous_format)
    examples = examples.cpu().contiguous()
    with torch.inference_mode():
        expected = model(examples).numpy()
        torch.onnx.export(model, (examples[:1],), str(path), dynamo=False, opset_version=17,
                          input_names=["image"], output_names=["logits"], external_data=False,
                          dynamic_axes={"image": {0: "batch"}, "logits": {0: "batch"}})
    onnx.checker.check_model(str(path))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    observed, = session.run(None, {"image": examples.numpy()})
    np.testing.assert_allclose(observed, expected, rtol=1e-4, atol=2e-4)
    return session, {"cpu_onnx_examples": len(examples), "max_abs_logit_difference":
                     float(np.max(np.abs(observed - expected))), "onnxruntime": ort.__version__}


def validation_policy(task, args, labels, rows, logits, *, aliases, bound_registry, tune_indices=None, held_indices=None):
    """Select vote gates on the calibration rows and report the disjoint held-out remainder."""
    if tune_indices is None or held_indices is None:
        tune, held = partition_validation(rows, args.seed)
    else:
        tune, held = tune_indices, held_indices
    lookup = {label: i for i, label in enumerate(labels)}
    truth = np.array([lookup[row["label"]] for row in rows])
    groups = np.array([negative_group(row) for row in rows])
    challenge = any(group.startswith("unsupported-") for group in groups)
    has_absence = ABSENT in labels
    limits = EXPANDED_UNKNOWN_VOTE if has_absence else MAX_UNKNOWN_VOTE
    max_false = args.max_unknown_false_vote or limits[task]
    temperature, threshold = calibrate(logits[tune], truth[tune], labels,
                                       unknown_groups=groups[tune] if challenge else None, max_false_vote=max_false)
    if challenge and set(groups) - set(groups[tune]):
        threshold = 1.
    absence_threshold = 1.
    settings = {"temperature": temperature, "min_confidence": threshold}
    if has_absence:
        calibrated = calibrate_absence(logits[tune], truth[tune], labels, temperature)
        absence_threshold = max(MIN_ABSENCE_CONFIDENCE, calibrated)
        settings["min_absence_confidence"] = absence_threshold
    physical_labels = {label for label, codes in aliases.items() if codes} if bound_registry else None
    report = assess_rows(logits[held], truth[held], labels, [rows[i] for i in held],
                         temperature, threshold, absence_threshold, task=task, physical_labels=physical_labels)
    report.update(settings)
    report["calibration_policy"] = {"precision_lower95": .98, "unknown_group_false_vote_upper95": max_false if challenge else None,
                                    "absence_precision_lower95": .98 if has_absence else None,
                                    "false_absence_upper95": .02 if has_absence else None,
                                    "min_absence_floor": MIN_ABSENCE_CONFIDENCE if has_absence else None,
                                    "backend": "ONNX Runtime CPU" if has_absence else "training device"}
    return settings, report


def exported_policy(task, args, labels, aliases, bound_registry, session, validation_digests, *,
                    tune_indices=None, held_indices=None):
    from scripts.set_models.evaluate_set_models import Split as Archive, predict as cpu_predict

    validation = Archive(args.data, task, "validation")
    if validation.digests != validation_digests:
        raise ValueError("Calibration requires the model's original validation ZIP and manifest")
    logits, _ = cpu_predict(session, validation, SIZES[task], labels, 64)
    return validation_policy(task, args, labels, validation.rows, logits, aliases=aliases,
                             bound_registry=bound_registry, tune_indices=tune_indices, held_indices=held_indices)


def recalibrate(task, args):
    """Reapply the training policy to intact exported weights and the exact original tuning archive."""
    from scripts.set_models.evaluate_set_models import load_graph

    session, meta = load_graph(args.out, task)
    path = args.out / "evaluation" / f"{task}.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    if (ABSENT not in meta["labels"] or report["graph_sha256"] != meta["sha256"] or report["seed"] != args.seed
            or report["dataset_metadata_sha256"] != file_sha(args.data / "dataset.json")):
        raise ValueError("Expected the expanded model and its original fitting seed and corpus")
    if meta.get("catalogue_sha256") and file_sha(args.out / CATALOGUE) != meta["catalogue_sha256"]:
        raise ValueError("Model catalogue has changed")
    settings, scores = exported_policy(task, args, meta["labels"], meta["aliases"], bool(meta.get("catalogue_sha256")),
                                       session, report["validation_data"])
    meta.update(settings)
    report.update(scores)
    with tempfile.TemporaryDirectory(dir=args.out) as staging:
        stage = Path(staging)
        write_json(stage / "metadata.json", meta)
        write_json(stage / "metrics.json", report)
        (stage / "metadata.json").replace(args.out / f"{task}.json")
        (stage / "metrics.json").replace(path)
    print(f"Calibrated exported {task} graph on its original tuning partition: {settings}", flush=True)


def run(task, args):
    started = time.monotonic()
    device = torch.device(("cuda" if torch.cuda.is_available() else "cpu")
                          if args.device == "auto" else args.device)
    torch.manual_seed(args.seed)
    corpus = args.data / "dataset.json"
    generation = json.loads(corpus.read_text(encoding="utf-8"))
    catalogue_digest = generation.get("sources", {}).get("catalogue_registry_sha256")
    if generation.get("no_mark_label") == ABSENT and not catalogue_digest:
        raise ValueError("The scanner needs a paper catalogue for models with an absence class. "
                         "Generate the dataset with --registry before training.")
    catalogue_bytes = b""
    if catalogue_digest:
        catalogue_bytes = (args.data / CATALOGUE).read_bytes()
        if hashlib.sha256(catalogue_bytes).hexdigest() != catalogue_digest:
            raise ValueError("Catalogue fingerprint differs from dataset.json")
        existing = args.out / CATALOGUE
        if existing.exists() and file_sha(existing) != catalogue_digest:
            raise ValueError("Choose a new output directory for a different paper catalogue")
    print(f"Loading {task} archives on {device}", flush=True)
    train = Split(args.data, task, "train")
    val = Split(args.data, task, "validation", labels=train.labels)
    aliases = {}
    visible = set(train.labels) - SPECIAL
    if task == "symbol":
        aliases = json.loads((args.data / "symbol-aliases.json").read_text(encoding="utf-8"))
        if set(aliases) != visible:
            raise ValueError("Every visible symbol class needs its list of set-code aliases")
    elif catalogue_bytes:
        candidates = defaultdict(set)
        for code, record in json.loads(catalogue_bytes)["sets"].items():
            for literal in record["footer"]["families"]:
                norm = literal.lower()
                if norm in visible:
                    candidates[norm].add(code)
        aliases = {literal: sorted(codes) for literal, codes in candidates.items()}
    if set(generation["classes"][task]) != visible:
        raise ValueError(f"{task} class manifest differs from image labels")
    has_absence = ABSENT in train.labels
    if has_absence != (generation.get("no_mark_label") == ABSENT):
        raise ValueError("Dataset must explicitly declare and label contextual absence")
    tune, held = partition_validation(val.rows, args.seed)
    # Keep checkpoint selection (select) disjoint from post-hoc temperature/cutoff calibration (calibrate).
    rng_split = np.random.default_rng(args.seed + 1)
    perm = rng_split.permutation(tune)
    mid = max(1, len(perm) // 2)
    select_idx = np.sort(perm[:mid]) if len(perm) > 1 else tune
    calib_idx = np.sort(perm[mid:]) if len(perm) > 1 else tune
    train.cache(device)
    val.cache(device)
    model = Classifier(task, len(train.labels), contextual=has_absence).to(device=device, memory_format=torch.channels_last)
    print(f"{len(train.labels)} classes, {len(train.rows)} train, {len(select_idx)} select, "
          f"{len(calib_idx)} calibrate, {len(held)} held-out validation", flush=True)
    history, best_epoch = fit(model, train, val, select_idx, args, device)
    # Verify a mixture of classes with CPU ORT; the source manifests are often in label order.
    example_indices = held[np.linspace(0, len(held) - 1, min(32, len(held)), dtype=int)]
    examples, _ = val.batch(torch.as_tensor(example_indices), device)
    args.out.mkdir(parents=True, exist_ok=True)
    evaluation = args.out / "evaluation"
    evaluation.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out) as staging:
        stage = Path(staging)
        graph = stage / f"{task}.onnx"
        session, parity = export_verified(model, graph, examples)
        if has_absence:
            settings, report = exported_policy(task, args, train.labels, aliases, bool(catalogue_digest),
                                               session, val.digests, tune_indices=calib_idx, held_indices=held)
        else:
            logits = np.concatenate([
                session.run(None, {"image": np.stack([val.images[i].numpy() for i in range(start, min(start + args.batch_size, len(val.rows)))])})[0]
                for start in range(0, len(val.rows), args.batch_size)
            ])
            settings, report = validation_policy(task, args, train.labels, val.rows, logits,
                                                 aliases=aliases, bound_registry=bool(catalogue_digest),
                                                 tune_indices=calib_idx, held_indices=held)
        meta = {"version": 1, "task": task, "labels": train.labels, "size": list(SIZES[task]),
                "temperature": settings["temperature"], "min_confidence": settings["min_confidence"],
                "aliases": aliases, "sha256": file_sha(graph)}
        if has_absence:
            meta["min_absence_confidence"] = settings["min_absence_confidence"]
        if catalogue_digest:
            meta["catalogue_sha256"] = catalogue_digest
            (stage / CATALOGUE).write_bytes(catalogue_bytes)
        write_json(stage / f"{task}.json", meta)
        report.update({"task": task, "seed": args.seed, "epochs": args.epochs, "best_epoch": best_epoch,
                       "dataset_seed": generation["seed"], "dataset_metadata_sha256": file_sha(corpus),
                       "catalogue_sha256": catalogue_digest, "visible_class_count": len(visible),
                       "batch_size": args.batch_size, "class_count": len(train.labels),
                       "train_count": len(train.rows), "validation_tune_count": len(tune),
                       "validation_report_count": len(held), "train_per_class": dict(train.counts),
                       "train_data": train.digests, "validation_data": val.digests,
                       "history": history, "export": parity, "graph_sha256": meta["sha256"],
                       "torch": str(torch.__version__), "device": str(device),
                       "device_name": torch.cuda.get_device_name(device) if device.type == "cuda" else "CPU",
                       "elapsed_seconds": round(time.monotonic() - started, 2)})
        write_json(stage / "metrics.json", report)
        if catalogue_digest:
            (stage / CATALOGUE).replace(args.out / CATALOGUE)
        graph.replace(args.out / graph.name)
        (stage / f"{task}.json").replace(args.out / f"{task}.json")
        (stage / "metrics.json").replace(evaluation / f"{task}.json")
    print(f"Saved {task} classifier and {evaluation / (task + '.json')}", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=ROOT / "decklab/data/set-dataset-v4.1-final")
    p.add_argument("--out", type=Path, default=ROOT / "decklab/data/set-models-expanded")
    p.add_argument("--task", choices=("both", "code", "symbol"), default="both")
    p.add_argument("--epochs", type=int, default=24)
    p.add_argument("--batch-size", type=int, default=192)
    p.add_argument("--seed", type=int, default=20261207)
    p.add_argument("--max-unknown-false-vote", type=float,
                   help="override the expanded tuning upper bound per unreadable group (code .04, symbol .025)")
    p.add_argument("--calibrate-only", action="store_true",
                   help="apply the vote policy to exported CPU graphs on their original tuning rows")
    p.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    args = p.parse_args()
    if args.epochs < 1 or args.batch_size < 1:
        p.error("Epochs and batch size must be positive")
    if args.max_unknown_false_vote is not None and not 0 < args.max_unknown_false_vote <= 1:
        p.error("max-unknown-false-vote must be greater than zero and at most one")
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.set_num_threads(min(6, os.cpu_count() or 1))
    torch.use_deterministic_algorithms(True)
    for task in (SIZES if args.task == "both" else (args.task,)):
        if args.calibrate_only:
            recalibrate(task, args)
        else:
            run(task, args)


if __name__ == "__main__":
    main()
