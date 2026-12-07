"""Train and export the two optional CPU scanner classifiers from generated image archives.

Run with the training Python (PyTorch, NumPy, Pillow, ONNX and ONNX Runtime).
The scanner itself only consumes the exported ONNX and its JSON metadata.
"""
import argparse
from collections import Counter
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

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.set_model_metrics import calibrate, evaluate, partition_validation, unknown_report


SIZES = {"code": (128, 48), "symbol": (160, 96)}
UNKNOWN = "_unreadable"
# The glyph and word classifiers have different open-set error distributions.
# Selected on development renders, before the frozen synthetic reporting cohort.
MAX_UNKNOWN_VOTE = {"code": .02, "symbol": .025}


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
        if UNKNOWN not in counts or len(counts) < 2:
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

    def __init__(self, task, classes):
        super().__init__()
        self.register_buffer("luma", torch.tensor([.299, .587, .114]).view(1, 3, 1, 1))
        self.features = nn.Sequential(
            conv(2, 24, stride=2, kernel=5), Block(24),
            conv(24, 40, stride=2), Block(40),
            conv(40, 64, stride=2), Block(64),
            conv(64, 96, stride=2), Block(96),
        )
        self.pool = nn.AvgPool2d(2) if task == "symbol" else nn.Identity()
        tiles = 15 if task == "symbol" else 24
        self.head = nn.Sequential(nn.Flatten(), nn.Linear(96 * tiles, 256), nn.LayerNorm(256),
                                  nn.ReLU(), nn.Dropout(.1), nn.Linear(256, classes))

    def forward(self, image):
        grey = (image * self.luma).sum(dim=1, keepdim=True)
        # Shape should survive changes in exposure, paper tint and metallic ink colour.
        mean = grey.mean(dim=(2, 3), keepdim=True)
        norm = (grey - mean) * torch.rsqrt((grey - mean).square().mean((2, 3), keepdim=True) + .0025)
        detail = norm - F.avg_pool2d(norm, 5, stride=1, padding=2, count_include_pad=False)
        features = self.features(torch.cat((norm, detail), dim=1))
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
    typical = float(np.median([train.counts[label] for label in train.labels if label != UNKNOWN]))
    weights = [1. if label == UNKNOWN else typical / train.counts[label] for label in train.labels]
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
    return {"cpu_onnx_examples": len(examples), "max_abs_logit_difference":
            float(np.max(np.abs(observed - expected))), "onnxruntime": ort.__version__}


def run(task, args):
    started = time.monotonic()
    device = torch.device(("cuda" if torch.cuda.is_available() else "cpu")
                          if args.device == "auto" else args.device)
    torch.manual_seed(args.seed)
    print(f"Loading {task} archives on {device}", flush=True)
    train = Split(args.data, task, "train")
    val = Split(args.data, task, "validation", labels=train.labels)
    corpus = args.data / "dataset.json"
    generation = json.loads(corpus.read_text(encoding="utf-8"))
    aliases = {}
    if task == "symbol":
        aliases = json.loads((args.data / "symbol-aliases.json").read_text(encoding="utf-8"))
        if set(aliases) != set(train.labels) - {UNKNOWN}:
            raise ValueError("Every visible symbol class needs its list of set-code aliases")
    tune, held = partition_validation(val.rows, args.seed)
    train.cache(device)
    val.cache(device)
    model = Classifier(task, len(train.labels)).to(device=device, memory_format=torch.channels_last)
    print(f"{len(train.labels)} classes, {len(train.rows)} train, {len(tune)} tuning, "
          f"{len(held)} held-out validation", flush=True)
    history, best_epoch = fit(model, train, val, tune, args, device)
    logits = predict(model, val, np.arange(len(val.rows)), device, args.batch_size)
    truth = val.targets.cpu().numpy()
    groups = np.array([negative_group(row) for row in val.rows])
    challenge = any(group.startswith("unsupported-") for group in groups)
    calibration_groups = groups[tune] if challenge else None
    max_false = args.max_unknown_false_vote or MAX_UNKNOWN_VOTE[task]
    temperature, threshold = calibrate(logits[tune], truth[tune], train.labels,
                                       unknown_groups=calibration_groups, max_false_vote=max_false)
    if challenge and set(groups) - set(groups[tune]):
        threshold = 1.0
    report = evaluate(logits[held], truth[held], train.labels, [val.rows[i]["condition"] for i in held],
                      temperature, threshold)
    report["unknown_groups"] = unknown_report(logits[held], truth[held], train.labels, groups[held],
                                              temperature, threshold)
    # Verify a mixture of classes with CPU ORT; the source manifests are often in label order.
    example_indices = held[np.linspace(0, len(held) - 1, min(32, len(held)), dtype=int)]
    examples, _ = val.batch(torch.as_tensor(example_indices), device)
    args.out.mkdir(parents=True, exist_ok=True)
    evaluation = args.out / "evaluation"
    evaluation.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out) as staging:
        stage = Path(staging)
        graph = stage / f"{task}.onnx"
        parity = export_verified(model, graph, examples)
        meta = {"version": 1, "task": task, "labels": train.labels, "size": list(SIZES[task]),
                "temperature": temperature, "min_confidence": threshold, "aliases": aliases,
                "sha256": file_sha(graph)}
        write_json(stage / f"{task}.json", meta)
        report.update({"task": task, "seed": args.seed, "epochs": args.epochs, "best_epoch": best_epoch,
                       "dataset_seed": generation["seed"], "dataset_metadata_sha256": file_sha(corpus),
                       "batch_size": args.batch_size, "class_count": len(train.labels),
                       "train_count": len(train.rows), "validation_tune_count": len(tune),
                       "validation_report_count": len(held), "train_per_class": dict(train.counts),
                       "temperature": temperature, "min_confidence": threshold,
                       "calibration_policy": {"precision_lower95": .98,
                                              "unknown_group_false_vote_upper95": max_false if challenge else None},
                       "train_data": train.digests, "validation_data": val.digests,
                       "history": history, "export": parity, "graph_sha256": meta["sha256"],
                       "torch": str(torch.__version__), "device": str(device),
                       "device_name": torch.cuda.get_device_name(device) if device.type == "cuda" else "CPU",
                       "elapsed_seconds": round(time.monotonic() - started, 2)})
        write_json(stage / "metrics.json", report)
        graph.replace(args.out / graph.name)
        (stage / f"{task}.json").replace(args.out / f"{task}.json")
        (stage / "metrics.json").replace(evaluation / f"{task}.json")
    print(f"Saved {task} classifier and {evaluation / (task + '.json')}", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=ROOT / "decklab/data/set-dataset-v3")
    p.add_argument("--out", type=Path, default=ROOT / "decklab/data/set-models")
    p.add_argument("--task", choices=("both", "code", "symbol"), default="both")
    p.add_argument("--epochs", type=int, default=24)
    p.add_argument("--batch-size", type=int, default=192)
    p.add_argument("--seed", type=int, default=20261207)
    p.add_argument("--max-unknown-false-vote", type=float,
                   help="override the tuning upper bound per unreadable group (code .02, symbol .025)")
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
        run(task, args)


if __name__ == "__main__":
    main()
