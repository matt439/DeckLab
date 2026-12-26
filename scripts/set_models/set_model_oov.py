"""Test generated crops of identities outside a trained set model's vocabulary.

Bucket 0 is reserved from all training/tuning. Use its development cohort while
iterating; run the disjoint holdout identities only after freezing a bundle.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import string
import sys


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def stress_bucket(task, label):
    key = f"set-oov-v1/{task}/{label.lower()}".encode("ascii")
    return int.from_bytes(hashlib.sha256(key).digest()[:4], "big") % 3


def is_stress_identity(task, label):
    return stress_bucket(task, label) == 0


def unseen_symbols(css_path, font_path, known_labels, *, symbol_icons=None):
    from PIL import Image, ImageOps
    from scripts.set_models.lib.set_dataset_symbols import _base_glyphs, load_symbols, symbol_mask
    from scripts.set_models.set_symbol_icon_assets import ICON_DIR

    aliases = _base_glyphs(Path(css_path).read_text(encoding="utf-8-sig"))
    all_points = load_symbols(css_path, font_path, aliases)

    def shape(label):
        mark = symbol_mask(label, font_path, symbol_icons)
        if mark is None:
            return 0
        scaled = ImageOps.contain(mark, (64, 64), method=Image.Resampling.LANCZOS)
        normalized = Image.new("L", (64, 64))
        normalized.paste(scaled, ((64 - scaled.width) // 2, (64 - scaled.height) // 2))
        return int.from_bytes(normalized.point(lambda p: 255 if p >= 128 else 0).convert("1").tobytes(), "big")

    known_labels = set(known_labels)
    known = {shape(label) for label in known_labels if not label.startswith("_")}
    # Keyrune names these publications by year. Scryfall's Salvat 2005 (PSAL)
    # shares the PHUK icon, and Salvat 2011 (PS11) uses its PSAL icon. These
    # are alternate drawings of in-vocabulary marks even when outlines differ
    # by a pixel. Never train their known silhouettes as unsupported negatives.
    for slug, icon in (("psalvat05", "phuk"), ("psalvat11", "psal")):
        source = Path(symbol_icons or ICON_DIR) / "sources" / f"icon-{icon}.json"
        if slug in aliases and source.is_file():
            label = json.loads(source.read_text(encoding="utf-8"))["label"]
            if label in known_labels:
                known.add(shape(f"{aliases[slug]:04x}"))
    # The same visible shape may have a different private-use codepoint, scale or SVG source.
    output = []
    for label in sorted(all_points):
        candidate = shape(label)
        if candidate and all((candidate & other).bit_count() < .965 * (candidate | other).bit_count()
                             for other in known):
            output.append(label)
            known.add(candidate)
    return tuple(output)


def in_cohort(task, label, cohort):
    digest = hashlib.sha256(f"reserved-set-oov/{task}/{label.lower()}".encode("ascii")).digest()
    return is_stress_identity(task, label) and digest[0] % 2 == (cohort == "holdout")


_CONFUSABLES = str.maketrans({"0": "O", "1": "I", "L": "I"})


def code_identities(known, cohort, count, rng):
    alphabet = string.ascii_uppercase + string.digits
    originals = sorted(k.upper() for k in known if not k.startswith("_"))
    used = set(originals)
    blocked_shapes = {x.translate(_CONFUSABLES) for x in originals}
    for family in ("one-character-neighbour", "unrelated-code"):
        selected = []
        for _ in range(100000):
            base = rng.choice(originals)
            if family == "one-character-neighbour":
                i = rng.randrange(len(base))
                letters = base[:i] + rng.choice(alphabet) + base[i + 1:]
            else:
                letters = "".join(rng.choices(alphabet, k=len(base)))
                if any(len(x) == len(letters) and sum(a != b for a, b in zip(x, letters)) <= 1
                       for x in originals):
                    continue
            if letters not in used and letters.translate(_CONFUSABLES) not in blocked_shapes and in_cohort("code", letters, cohort):
                used.add(letters)
                selected.append(letters)
                if len(selected) == count:
                    break
        if not selected:
            raise ValueError(f"Could not sample identities for {family}")
        yield family, selected


def catalogue_codes(path, known, cohort):
    """Plausible modern paper catalogue strings outside the model, rendered as visible words."""
    from decklab.lib.card_index import _iter_jsonl

    known = {label.lower() for label in known}
    codes = {row["set"].lower() for row in _iter_jsonl(path)
             if row.get("frame") == "2015" and row.get("layout") == "normal" and "paper" in row.get("games", ())
             and row.get("set") and 3 <= len(row["set"]) <= 4 and row["set"].isascii() and row["set"].isalnum()}
    return sorted(code.upper() for code in codes - known if in_cohort("code", code, cohort))


def stress(task, args):
    import numpy as np
    import onnxruntime as ort
    from scripts.set_models.generate_set_dataset import CONDITIONS, KEYRUNE, camera
    from scripts.set_models.lib.set_dataset_codes import code_fonts, render_camera_code
    from scripts.set_models.lib.set_dataset_geometry import rectification
    from scripts.set_models.lib.set_dataset_negatives import _stain
    from scripts.set_models.lib.set_dataset_paper import procedural_type_line
    from scripts.set_models.lib.set_dataset_symbols import render_symbol

    meta = json.loads((args.models / f"{task}.json").read_text(encoding="utf8"))
    known = set(meta["labels"])
    if args.vocabulary_models:
        other = json.loads((args.vocabulary_models / f"{task}.json").read_text(encoding="utf8"))
        known.update(other["labels"])
    with (args.models / f"{task}.onnx").open("rb") as graph:
        digest = hashlib.file_digest(graph, "sha256").hexdigest()
    if digest != meta["sha256"]:
        raise ValueError("Graph does not match classifier metadata")
    registry_digest = meta.get("catalogue_sha256")
    if registry_digest:
        with (args.models / "paper-set-catalogue.json").open("rb") as catalogue:
            if hashlib.file_digest(catalogue, "sha256").hexdigest() != registry_digest:
                raise ValueError("Paper catalogue does not match classifier metadata")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    session = ort.InferenceSession(str(args.models / f"{task}.onnx"), opts,
                                   providers=["CPUExecutionProvider"])
    rng = random.Random(f"set-oov-crops/{args.seed}/{task}/{args.cohort}")
    symbols = args.symbol_assets or KEYRUNE
    if task == "symbol":
        rem = unseen_symbols(symbols / "keyrune.css", symbols / "keyrune.ttf", known, symbol_icons=args.symbol_icons)
        ids = [label for label in rem if in_cohort(task, label, args.cohort)]
        groups = [("unseen-shape", rng.sample(ids, min(args.per_group, len(ids))))] if ids else []
        # A broad catalogue may exhaust the real vector font. Reserve novel procedural
        # silhouettes by the same identity split as every generator-side unknown.
        if "_absent" in meta["labels"] or not groups:
            pool = [f"stain-{i}" for i in range(1600) if in_cohort(task, f"stain-{i}", args.cohort)]
            groups.append(("novel-silhouette", rng.sample(pool, min(args.per_group, len(pool)))))
    else:
        groups = list(code_identities(known, args.cohort, args.per_group, rng))
        if args.catalogue:
            candidates = catalogue_codes(args.catalogue, known, args.cohort)
            sampled = {label for _, ids in groups for label in ids}
            candidates = [code for code in candidates if code not in sampled]
            if candidates:
                chooser = random.Random(f"catalogue-code-stress/{args.seed}/{args.cohort}")
                groups.append(("unsupported-catalogue-string",
                               chooser.sample(candidates, min(len(candidates), args.per_group))))
        fonts = code_fonts()
    results = defaultdict(Counter)
    wrong = Counter()
    accepted_per_identity = Counter()
    false_absent_ids = set()
    identity_log = {}
    sample_hash = hashlib.sha256()
    for family, identities in groups:
        identity_log[family] = sorted(identities)
        for ordinal, identity in enumerate(identities):
            images = []
            kinds = []
            for index, condition in enumerate(CONDITIONS):
                if task == "symbol":
                    if identity.startswith("stain-"):
                        image = _stain(identity, symbols / "keyrune.ttf", rng, "validation")
                    else:
                        image = render_symbol(identity, symbols / "keyrune.ttf", rng, "validation")
                    if "_absent" in meta["labels"]:
                        image = procedural_type_line(image, rng, "validation", unknown=True)
                else:
                    image = render_camera_code(identity, "validation", fonts, rng)
                if "_absent" in meta["labels"]:
                    image, geometry = rectification(image, task, "validation", identity,
                                                    ordinal * len(CONDITIONS) + index, rng)
                    kinds.append(["geometry-" + geometry["geometry"], "severity-" + geometry["geometry_severity"]])
                else:
                    kinds.append([])
                image = camera(image, condition, rng, "validation")
                images.append(np.asarray(image).transpose(2, 0, 1))
            pixels = np.stack(images)
            sample_hash.update(identity.encode("ascii") + b"\n")
            sample_hash.update(pixels.tobytes())
            logits, = session.run(["logits"], {"image": pixels.astype(np.float32) / 255})
            weights = np.exp((logits.astype(np.float64) - logits.max(axis=1)[:, None]) / meta["temperature"])
            probs = weights / weights.sum(axis=1)[:, None]
            for condition, extra_groups, score in zip(CONDITIONS, kinds, probs):
                index = score.argmax()
                winner = meta["labels"][index]
                threshold = meta.get("min_absence_confidence", 1.) if winner == "_absent" else meta["min_confidence"]
                vote = winner != "_unreadable" and threshold < 1 and score[index] >= threshold
                absent = vote and winner == "_absent"
                for group in ("all", family, condition, *extra_groups):
                    results[group].update(count=1, unreadable=int(winner == "_unreadable"),
                                          false_votes=int(vote and not absent), false_absences=int(absent))
                if vote:
                    wrong[winner] += 1
                    if absent:
                        false_absent_ids.add(identity)
                    else:
                        accepted_per_identity[identity] += 1
    for tally in results.values():
        tally["false_vote_rate"] = tally["false_votes"] / tally["count"]
        tally["false_absence_rate"] = tally["false_absences"] / tally["count"]
    return {"task": task, "cohort": args.cohort, "seed": args.seed, "graph_sha256": digest,
            "temperature": meta["temperature"], "min_confidence": meta["min_confidence"],
            "min_absence_confidence": meta.get("min_absence_confidence", 1.), "catalogue_sha256": registry_digest,
            "identity_count": sum(map(len, identity_log.values())), "results": dict(results),
            "sample_pixels_sha256": sample_hash.hexdigest(),
            "identities_with_any_false_vote": len(accepted_per_identity),
            "identities_with_false_absence": len(false_absent_ids),
            "most_accepted_identities": dict(accepted_per_identity.most_common(12)),
            "known_vocabulary_sha256": hashlib.sha256("\n".join(sorted(known)).encode()).hexdigest(),
            "frequent_wrong_votes": dict(wrong.most_common(12)), "identities": identity_log}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=ROOT / "decklab/data/set-models-expanded")
    parser.add_argument("--task", choices=("both", "code", "symbol"), default="both")
    parser.add_argument("--cohort", choices=("development", "holdout"), default="development")
    parser.add_argument("--symbol-assets", type=Path)
    parser.add_argument("--symbol-icons", type=Path, help="directory containing catalogue SVG raster masks")
    parser.add_argument("--catalogue", type=Path,
                        help="also render unsupported paper catalogue codes from a Scryfall JSONL.GZ")
    parser.add_argument("--vocabulary-models", type=Path,
                        help="exclude both bundles' known labels for paired comparisons")
    parser.add_argument("--seed", type=int, default=19870403)
    parser.add_argument("--per-group", type=int, default=100)
    parser.add_argument("--out", type=Path, help="output JSON path (single task) or directory (default: <models>/evaluation)")
    args = parser.parse_args()
    if args.per_group < 1:
        parser.error("per-group must be positive")
    tasks = ("code", "symbol") if args.task == "both" else (args.task,)
    if args.out and len(tasks) > 1 and args.out.suffix.lower() == ".json":
        parser.error("--out must be a directory when --task is both")
    for task in tasks:
        report = stress(task, args)
        if args.out:
            if args.out.suffix.lower() == ".json":
                target = args.out
                target.parent.mkdir(parents=True, exist_ok=True)
            else:
                args.out.mkdir(parents=True, exist_ok=True)
                target = args.out / f"{task}-oov-{args.cohort}.json"
        else:
            directory = args.models / "evaluation"
            directory.mkdir(exist_ok=True)
            target = directory / f"{task}-oov-{args.cohort}.json"
        target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"{task} {args.cohort} OOV: {report['results']['all']}", flush=True)


if __name__ == "__main__":
    main()
