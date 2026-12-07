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


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def stress_bucket(task, label):
    key = f"set-oov-v1/{task}/{label.lower()}".encode("ascii")
    return int.from_bytes(hashlib.sha256(key).digest()[:4], "big") % 3


def is_stress_identity(task, label):
    return stress_bucket(task, label) == 0


def unseen_symbols(css_path, font_path, known_labels):
    from scripts.set_dataset_symbols import _base_glyphs, _mark, load_symbols

    aliases = _base_glyphs(Path(css_path).read_text(encoding="utf-8-sig"))
    all_points = load_symbols(css_path, font_path, aliases)

    def shape(label):
        mark = _mark(Path(font_path), int(label, 16))
        return (mark.size, mark.tobytes()) if mark is not None else None

    known = {shape(label) for label in known_labels if label != "_unreadable"}
    return tuple(sorted(label for label in all_points if shape(label) not in known))


def in_cohort(task, label, cohort):
    digest = hashlib.sha256(f"reserved-set-oov/{task}/{label.lower()}".encode("ascii")).digest()
    return is_stress_identity(task, label) and digest[0] % 2 == (cohort == "holdout")


def code_identities(known, cohort, count, rng):
    alphabet = string.ascii_uppercase + string.digits
    originals = sorted(k.upper() for k in known if k != "_unreadable")
    used = set(originals)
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
            if letters not in used and in_cohort("code", letters, cohort):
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
    from scripts.generate_set_dataset import CONDITIONS, KEYRUNE, camera
    from scripts.set_dataset_codes import code_fonts, render_code
    from scripts.set_dataset_symbols import render_symbol

    meta = json.loads((args.models / f"{task}.json").read_text(encoding="utf8"))
    known = set(meta["labels"])
    if args.vocabulary_models:
        other = json.loads((args.vocabulary_models / f"{task}.json").read_text(encoding="utf8"))
        known.update(other["labels"])
    with (args.models / f"{task}.onnx").open("rb") as graph:
        digest = hashlib.file_digest(graph, "sha256").hexdigest()
    if digest != meta["sha256"]:
        raise ValueError("Graph does not match classifier metadata")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    session = ort.InferenceSession(str(args.models / f"{task}.onnx"), opts,
                                   providers=["CPUExecutionProvider"])
    rng = random.Random(f"set-oov-crops/{args.seed}/{task}/{args.cohort}")
    symbols = args.symbol_assets or KEYRUNE
    if task == "symbol":
        rem = unseen_symbols(symbols / "keyrune.css", symbols / "keyrune.ttf", known)
        ids = [label for label in rem if in_cohort(task, label, args.cohort)]
        if not ids:
            raise ValueError("No unused symbol shapes in the reserved cohort")
        groups = [("unseen-shape", rng.sample(ids, min(args.per_group, len(ids))))]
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
    identity_log = {}
    sample_hash = hashlib.sha256()
    for family, identities in groups:
        identity_log[family] = sorted(identities)
        for identity in identities:
            images = []
            for condition in CONDITIONS:
                if task == "symbol":
                    image = render_symbol(identity, symbols / "keyrune.ttf", rng, "validation")
                else:
                    image = render_code(identity, "validation", fonts, rng)
                image = camera(image, condition, rng, "validation")
                images.append(np.asarray(image).transpose(2, 0, 1))
            pixels = np.stack(images)
            sample_hash.update(identity.encode("ascii") + b"\n")
            sample_hash.update(pixels.tobytes())
            logits, = session.run(["logits"], {"image": pixels.astype(np.float32) / 255})
            weights = np.exp((logits.astype(np.float64) - logits.max(axis=1)[:, None]) / meta["temperature"])
            probs = weights / weights.sum(axis=1)[:, None]
            for condition, score in zip(CONDITIONS, probs):
                index = score.argmax()
                winner = meta["labels"][index]
                vote = winner != "_unreadable" and meta["min_confidence"] < 1 and score[index] >= meta["min_confidence"]
                for group in ("all", family, condition):
                    results[group].update(count=1, unreadable=int(winner == "_unreadable"), false_votes=int(vote))
                if vote:
                    wrong[winner] += 1
                    accepted_per_identity[identity] += 1
    for group, tally in results.items():
        tally["false_vote_rate"] = tally["false_votes"] / tally["count"]
    return {"task": task, "cohort": args.cohort, "seed": args.seed, "graph_sha256": digest,
            "temperature": meta["temperature"], "min_confidence": meta["min_confidence"],
            "identity_count": sum(map(len, identity_log.values())), "results": dict(results),
            "sample_pixels_sha256": sample_hash.hexdigest(),
            "identities_with_any_false_vote": len(accepted_per_identity),
            "most_accepted_identities": dict(accepted_per_identity.most_common(12)),
            "known_vocabulary_sha256": hashlib.sha256("\n".join(sorted(known)).encode()).hexdigest(),
            "frequent_wrong_votes": dict(wrong.most_common(12)), "identities": identity_log}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=ROOT / "decklab/data/set-models")
    parser.add_argument("--task", choices=("both", "code", "symbol"), default="both")
    parser.add_argument("--cohort", choices=("development", "holdout"), default="development")
    parser.add_argument("--symbol-assets", type=Path)
    parser.add_argument("--catalogue", type=Path,
                        help="also render unsupported paper catalogue codes from a Scryfall JSONL.GZ")
    parser.add_argument("--vocabulary-models", type=Path,
                        help="exclude both bundles' known labels for paired comparisons")
    parser.add_argument("--seed", type=int, default=19870403)
    parser.add_argument("--per-group", type=int, default=100)
    args = parser.parse_args()
    if args.per_group < 1:
        parser.error("per-group must be positive")
    for task in (("code", "symbol") if args.task == "both" else (args.task,)):
        report = stress(task, args)
        directory = args.models / "evaluation"
        directory.mkdir(exist_ok=True)
        target = directory / f"{task}-oov-{args.cohort}.json"
        target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"{task} {args.cohort} OOV: {report['results']['all']}", flush=True)


if __name__ == "__main__":
    main()
