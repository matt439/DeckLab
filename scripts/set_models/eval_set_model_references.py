"""Check synthetic set models on public digital reference fronts as originally cached.

    python -m scripts.set_models.eval_set_model_references --cohort development
    python -m scripts.set_models.eval_set_model_references --cohort holdout

Reads only the public Scryfall bulk, local public image cache and model files.
The confirmatory cohort excludes crop-development sets and families used for
development. The scanner receives the original JPEG bytes.
No photographs, network downloads or inventory.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import islice
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from decklab.lib import venv  # noqa: E402

venv.activate()
from decklab.lib import cards, scan, scan_printing_footer, scan_printing_match, scan_printing_review, scan_visual  # noqa: E402
from decklab.lib.card_index import _iter_jsonl  # noqa: E402

DEVELOPMENT_SETS = {"fdn", "fdc", "blb", "m21", "mh3", "all", "m11"}
SET_TYPES = {"core", "expansion", "commander", "masters", "draft_innovation"}
REPRODUCED_FOOTERS = {"plst", "mb1", "mb2", "fmb1"}
DEFAULT_MODELS = REPO / "decklab/data/set-models"
DEFAULT_REPORTS = REPO / "decklab/data/set-model-evaluation"


def reference_bucket(oracle_id):
    digest = hashlib.sha256(("set-reference-v1/" + oracle_id).encode("ascii")).digest()
    return int.from_bytes(digest[:4], "big") % 3


def cached_fronts(image_dir, bulk_path):
    """Restore original set/number identities and prefer a large public front."""
    paths = {(p.parent.name, p.stem): p for size in ("normal", "large")
             for p in sorted((image_dir / size).glob("*/*.jpg"))}
    dirs = {code for code, _ in paths}
    fronts = {}
    for card in _iter_jsonl(bulk_path):
        code, number = card.get("set"), card.get("collector_number")
        if code and number and (directory := cards._safe_part(code)) in dirs:
            # Cache escaping is not reversible. Encode catalogue names exactly
            # as the app does, including the Windows device name con -> con_.
            path = paths.get((directory, cards._safe_part(number)))
            if path is not None:
                fronts[code, number] = path
    return fronts


def stable_seed(*parts):
    return int.from_bytes(hashlib.sha256("/".join(map(str, parts)).encode()).digest()[:8], "big")


@lru_cache(maxsize=512)
def _cached_digest(path, mtime_ns, size):
    with path.open("rb") as image:
        return hashlib.file_digest(image, "sha256").hexdigest()


def same_front(path, size, digest):
    stat = path.stat()
    return stat.st_size == size and _cached_digest(path, stat.st_mtime_ns, size) == digest


def select_sources(cache, cohort, seed, limit, bulk_path):
    by_set = defaultdict(list)
    for card in _iter_jsonl(bulk_path):
        key = card["set"], card["collector_number"]
        if (key not in cache or key[0] in REPRODUCED_FOOTERS or card.get("lang") != "en"
                or not scan._paper(card) or card.get("layout") != "normal" or card.get("set_type") not in SET_TYPES
                or card.get("frame") not in {"1997", "2003", "2015"}
                or card.get("image_status") not in {"highres_scan", "lowres"}
                or card.get("border_color") not in {"black", "white"}
                or card.get("frame_effects") or card.get("textless") or card.get("full_art")
                or card.get("promo") or not card.get("oracle_id")):
            continue
        holdout = reference_bucket(card["oracle_id"]) == 0
        if cohort == "holdout" and (not holdout or key[0] in DEVELOPMENT_SETS):
            continue
        if cohort == "development" and (holdout or key[0] not in DEVELOPMENT_SETS):
            continue
        # Select blind to scores and model label coverage. A set with hundreds
        # of cached cards gets one first example like any other set.
        by_set[key[0]].append(card)
    for group in by_set.values():
        group.sort(key=lambda card: stable_seed(seed, card["id"]))
    sets = sorted(by_set, key=lambda code: stable_seed(seed, code))
    rows, used_families = [], set()
    while len(rows) < limit and sets:
        for code in list(sets):
            group = by_set[code]
            while group and group[-1]["oracle_id"] in used_families:
                group.pop()
            if not group:
                sets.remove(code)
                continue
            row = group.pop()
            rows.append(row)
            used_families.add(row["oracle_id"])
            if len(rows) == limit:
                break
    return rows


def cue_result(scores, supported, expected):
    labels = [label for label, _ in scores]
    first = next((i for i, label in enumerate(labels, 1) if label in expected), None)
    return {"expected": sorted(expected), "rank": first,
            "top_label": labels[0] if labels else None,
            "confidence": round(float(scores[0][1]), 5) if scores else None,
            "accepted": list(supported)}


def known_candidates(card, cache):
    key = card["set"], card["collector_number"]
    by_key = {(s, n): p for s, n in cards.named_printing_keys(card["name"])
              if scan._paper(p := cards.printing(s, n))}
    if key not in by_key:
        raise ValueError(f"Printing {key} is absent from the local card index. Rebuild the matching index.")
    illustration = card.get("illustration_id")
    same_art = {k for k, p in by_key.items() if illustration and p.get("illustration_id") == illustration}
    # This is explicitly a known-name printing task. For the visual baseline use
    # all cached references for the name, prioritizing the exact artwork family.
    keys = sorted((k for k in by_key if k in cache), key=lambda k: (k not in same_art, k))
    return by_key, same_art, [(*k, cache[k]) for k in keys[:scan_printing_match.MAX_REFERENCES]]


def ranking(order, key):
    def rank(values, target):
        return values.index(target) + 1 if target in values else None
    sets = list(dict.fromkeys(k[0] for k in order))
    return {"printing": rank(order, key), "set": rank(sets, key[0]), "proposed": bool(order)}


def ranking_counts(scores):
    counts = {"n": len(scores), "proposed": sum(e["proposed"] for e in scores)}
    for metric in ("set", "printing"):
        counts["wrong_first_" + metric] = sum(e["proposed"] and e[metric] != 1 for e in scores)
        for limit in (1, 3):
            counts[f"{metric}_top{limit}"] = sum((e[metric] or sys.maxsize) <= limit for e in scores)
    return counts


def measure(card, cache, models, meta, with_ocr=False):
    from decklab.lib import scan_set_model

    key = card["set"], card["collector_number"]
    by_key, art_keys, references = known_candidates(card, cache)
    art_sets = {k[0] for k in art_keys}
    path = cache[key]
    photo = path.read_bytes()
    digest = hashlib.sha256(photo).hexdigest()
    withheld, identical = [], []
    for reference in references:
        if reference[:2] == key:
            continue
        if same_front(reference[2], len(photo), digest):
            identical.append(reference[:2])
        else:
            withheld.append(reference)
    source = {"id": card["id"], "oracle_id": card["oracle_id"], "set": key[0], "number": key[1],
              "name": card["name"], "frame": card["frame"], "rarity": card["rarity"],
              "image_sha256": digest, "identical_reference_siblings_withheld": identical,
              "paper_printings": len(by_key), "cached_references": len(references),
              "same_art_printings": len(art_keys), "same_art_sets": len(art_sets)}
    registry = scan_set_model.catalogue(models)
    words, _ = scan_set_model.footer_identity(key, registry)
    code_labels = {label for label in meta["code"]["labels"] if label.lower() in words}
    # Treat the conventional 2015-frame catalogue code as a target, and keep
    # old-frame photos in the ranking and out-of-scope cue counts.
    code_expected = code_labels if card["frame"] == "2015" else set()
    symbol_expected = {glyph for glyph, codes in meta["symbol"]["aliases"].items() if key[0] in codes}
    exact_corners = ((0., 0.), (1., 0.), (1., 1.), (0., 1.))
    detection = scan_visual.identify(photo)
    detected = detection.get("corners") if detection else None
    art = scan_printing_review._face_hint(card["name"], detection)
    row = {"condition": "original", "detected": bool(detected), "name_art_hint": bool(art),
           "cues": {}, "ranking": {}}
    if with_ocr:
        # The OCR vocabulary and the model must use the same bundle, even if the
        # workstation has a different bundle installed for normal scanner use.
        fields = scan_printing_footer.evidence(photo, by_key.values(), detected, registry=registry)
        footer = [k for k in by_key if scan_printing_review._matches_footer(k, fields, registry)] if fields else []
        partial = next(iter(fields)) if len(fields) == 1 else None
        row["ocr_fields"] = fields
    for method, corners in (("known", exact_corners), ("detected", detected)):
        predictions, heads, slots = scan_set_model._predict(photo, corners, models)
        supported, _, observed = scan_set_model.classify_scores(predictions, heads, slots)
        row["cues"][method] = {
            task: cue_result(predictions.get(task, ()), supported.get(task, ()), truth)
            for task, truth in (("code", code_expected), ("symbol", symbol_expected))}
        if method == "known":
            continue
        for gallery, refs in (("all", references), ("withheld", withheld)):
            baseline, _ = scan_printing_match.rank(photo, refs, detected) if refs else ([], 0)
            promoted = scan_set_model.promote(baseline, by_key, supported, art, observed=observed, registry=registry)
            fused = scan_printing_review._candidate_order(baseline, [], None, promoted)
            row["ranking"][gallery] = {"baseline": ranking(baseline, key), "fused": ranking(fused, key)}
            if with_ocr:
                without = scan_printing_review._candidate_order(baseline, footer, partial, {})
                with_models = scan_printing_review._candidate_order(baseline, footer, partial, promoted)
                row["ranking"][gallery]["baseline_with_ocr"] = ranking(without, key)
                row["ranking"][gallery]["fused_with_ocr"] = ranking(with_models, key)
            if len(art_sets) > 1:
                row["ranking"][gallery]["same_art_baseline"] = ranking([k for k in baseline if k in art_keys], key)
                row["ranking"][gallery]["same_art_fused"] = ranking([k for k in fused if k in art_keys], key)
    return {**source, "view": row}


def summarize(sources):
    views = [(s, s["view"]) for s in sources]
    cues, ranks = {}, {}
    for method in ("known", "detected"):
        for cue in ("code", "symbol"):
            entries = [(s, v["cues"][method][cue]) for s, v in views]
            scores = [e for _, e in entries if e["expected"]]
            accepted = [(s, e) for s, e in entries if e["accepted"]]
            correct = sum(e["rank"] == 1 and s["set"] in e["accepted"] for s, e in accepted)
            cues[method + "_" + cue] = {
                "label_in_scope": len(scores),
                "localized": sum(e["top_label"] is not None for _, e in entries),
                "abstained": len(entries) - len(accepted),
                "raw_top1": sum(e["rank"] == 1 for e in scores),
                "raw_top3": sum((e["rank"] or sys.maxsize) <= 3 for e in scores),
                "accepted": len(accepted),
                "accepted_matching_set": correct,
                "accepted_without_label": sum(not e["expected"] for _, e in accepted)}
    for gallery in ("all", "withheld"):
        ranks[gallery] = {}
        for mode in ("baseline", "fused", "same_art_baseline", "same_art_fused",
                     "baseline_with_ocr", "fused_with_ocr"):
            scores = [v["ranking"][gallery][mode] for _, v in views if mode in v["ranking"][gallery]]
            ranks[gallery][mode] = ranking_counts(scores)
    return {"views": len(views), "detected": sum(v["detected"] for _, v in views),
            "name_art_hint": sum(v["name_art_hint"] for _, v in views),
            "ocr_read": sum(bool(v.get("ocr_fields")) for _, v in views),
            "cues": cues, "ranking": ranks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", choices=("holdout", "development"), default="holdout")
    parser.add_argument("--limit", type=int, default=48, help="maximum independent printing families")
    parser.add_argument("--ocr-samples", type=int, default=8,
                        help="also run a paired comparison using actual footer OCR on this many 2015-frame sources")
    parser.add_argument("--seed", type=int, default=20261207)
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    parser.add_argument("--out", type=Path, help="JSON report path")
    parser.add_argument("--list-only", action="store_true", help="inspect the selected digital sources without inference")
    args = parser.parse_args()
    if args.limit < 1 or args.ocr_samples < 0:
        parser.error("--limit must be positive and --ocr-samples nonnegative")
    bulk = cards.bulk_path("default_cards")
    cache = cached_fronts(cards.IMAGES_DIR, bulk)
    cohort = select_sources(cache, args.cohort, args.seed, args.limit, bulk)
    if not cohort:
        parser.exit(1, "No eligible public digital sources in this cache.\n")
    print(f"{len(cohort)} printing families in {len({r['set'] for r in cohort})} sets ({args.cohort}).", flush=True)
    if args.list_only:
        print(" ".join(f"{c['set']}/{c['collector_number']}" for c in cohort))
        return
    if not scan_visual.available() or not scan_printing_match.available():
        parser.exit(1, "Install the optional artwork detector and printing comparison dependencies first.\n")
    from decklab.lib import scan_set_crops, scan_set_model
    if not scan_set_model.available(args.models):
        parser.exit(1, "Both set classifiers and their matching metadata must load on CPU.\n")
    meta = {task: json.loads((args.models / (task + ".json")).read_text(encoding="utf-8"))
            for task in ("code", "symbol")}
    model_files = [args.models / f"{task}.{ext}" for task in ("code", "symbol") for ext in ("onnx", "json")]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in model_files}
    rows = []
    modern = (c["id"] for c in cohort if c["frame"] == "2015")
    ocr_sample = set(islice(modern, args.ocr_samples))
    for i, card in enumerate(cohort, 1):
        rows.append(measure(card, cache, args.models, meta, card["id"] in ocr_sample))
        if i % 10 == 0:
            print(f"Measured {i}/{len(cohort)} printing families.", flush=True)
    report = {"cohort": args.cohort, "seed": args.seed, "models_sha256": hashes,
              "runtime_sha256": {module.__name__: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
                                 for module in (scan_set_crops, scan_set_model, scan_printing_review,
                                                scan_printing_match, scan_printing_footer, scan_visual)},
              "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "oracle_family_buckets": [0] if args.cohort == "holdout" else [1, 2],
              "excluded_holdout_sets": sorted(DEVELOPMENT_SETS),
              "frame_counts": dict(Counter(c["frame"] for c in cohort)), "sources": rows,
              "scope": ("Original cached conventional English Scryfall fronts, read byte-for-byte. "
                        "Known-name ranking, visual-only and an additional paired footer-OCR subgroup; the withheld "
                        "gallery omits the query printing and every byte-identical sibling front. "
                        "Same-art ranks condition on the true illustration. "
                        "Physical-camera acceptance is a separate test."),
              "summary": summarize(rows)}
    out = args.out or DEFAULT_REPORTS / f"digital-{args.cohort}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
