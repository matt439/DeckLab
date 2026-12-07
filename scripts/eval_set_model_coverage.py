"""Exercise the expanded set recognizer and printing picker on unchanged Scryfall fronts.

Use --truth labelled.jsonl --images cache/ for independently inspected faces. Without
--truth, sample the app's public image cache across paper categories. Catalog set
identity scores printing suggestions; it never supplies a visual label for an unverified mark.
Only the supplied corner estimates change across pose trials. No reference is downloaded.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import eval_set_model_references as refs, set_eval_geometry
from scripts.set_eval_geometry import corner_error, estimated_corners
from decklab.lib import cards, scan, scan_printing_review as review, scan_set_crops, scan_set_model, scan_visual, set_model_bundle
from decklab.lib.card_index import _iter_jsonl

DATA = ROOT / "decklab/data"
REVIEWED = ROOT / "decklab/tests/fixtures/set-review-originals.jsonl"
PROMO_EVIDENCE = ROOT / "decklab/design/evidence/printed-promo-codes.jsonl"
OUTLINE = [(0., 0.), (1., 0.), (1., 1.), (0., 1.)]
DEVELOPMENT_FAMILIES = {
    "5748ebf1-24e3-499d-ab7c-c2cebd462a24", "7744bae4-a8b7-44a5-9b4c-0048ad4cc448",
    "63c1eda1-3e6f-4af2-9c66-cd38f72daff2", "60ba93eb-39e6-4af2-9c66-cd38f72daff2",
}
# Entire Oracle families behind the extra legacy development positives/near-controls
# are excluded even on other machines whose public cache already contains these cards.
DEVELOPMENT_PRINTINGS = {tuple(key.split("/")) for key in (
    "lea/42 lea/153 leb/65 leb/96 2ed/268 2ed/208 3ed/131 4ed/100 5ed/284 5ed/275 ced/285 cei/44 "
    "arn/59 atq/78 leg/127 drk/66 fem/11 ice/266 vis/132 wth/75 tmp/81 exo/22 usg/260 ulg/120 "
    "uds/109 mmq/287 nem/25 pcy/16 inv/88 pls/75 apc/3 ons/39").split()}
TRIALS = ("exact", "detected", "mild", "severe", "missing")


def load_truth(path):
    truth = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        key = row["set"], str(row["number"])
        if key in truth or row["oracle_id"] in DEVELOPMENT_FAMILIES or key[0] in refs.DEVELOPMENT_SETS:
            raise ValueError(f"Duplicate or development reference {key}")
        for cue in ("code", "symbol"):
            state = row[f"{cue}_state"]
            if state not in ("present", "absent", "unknown"):
                raise ValueError(f"Unknown {cue} annotation in {key}")
            if state == "absent" and row.get(f"{cue}_identity"):
                raise ValueError(f"Absent {cue} has an identity in {key}")
        truth[key] = row
    if not truth:
        raise ValueError("No labelled sources")
    return truth


def development_sources(bulk, registry, promo_manifest):
    """Track exact catalog exemplars separately from families used for direct crop/OCR development."""
    observed_families = set(DEVELOPMENT_FAMILIES)
    if promo_manifest.is_file():
        for line in promo_manifest.read_text(encoding="utf-8").splitlines():
            if line.strip():
                observed_families.add(json.loads(line)["oracle_id"])
    exemplars = set()
    if registry.is_file():
        sets = json.loads(registry.read_text(encoding="utf-8"))["sets"]
        for entry in sets.values():
            for cue in ("symbol", "footer"):
                for url in entry[cue]["sources"]:
                    parsed = urlsplit(url)
                    parts = parsed.path.strip("/").split("/")
                    if parsed.hostname == "scryfall.com" and len(parts) >= 3 and parts[0] == "card":
                        exemplars.add((parts[1], unquote(parts[2])))
    exemplar_families = set()
    for row in _iter_jsonl(bulk):
        key = row["set"], row["collector_number"]
        oracle = row.get("oracle_id")
        if oracle and key in exemplars:
            exemplar_families.add(oracle)
        if oracle and key in DEVELOPMENT_PRINTINGS:
            observed_families.add(oracle)
    return exemplars, exemplar_families, observed_families


def sources(bulk, cache, truth, seed, limit, provenance):
    eligible = []
    exemplars, exemplar_families, observed_families = provenance
    excluded = exemplar_families | observed_families
    if set(truth) & exemplars or {r["oracle_id"] for r in truth.values()} & observed_families:
        raise ValueError("A labelled evaluation source was used as a catalog exemplar or crop/OCR development family")
    if not truth and REVIEWED.exists():
        excluded.update(row["oracle_id"] for row in load_truth(REVIEWED).values())
    for row in _iter_jsonl(bulk):
        key = row["set"], row["collector_number"]
        if key not in cache or not scan._paper(row):
            continue
        if truth:
            if key in truth and row.get("oracle_id") == truth[key]["oracle_id"]:
                eligible.append(row)
        elif key[0] in refs.DEVELOPMENT_SETS:
            excluded.add(row.get("oracle_id"))
        elif (row.get("oracle_id") and refs.reference_bucket(row["oracle_id"]) in (1, 2)
              and row.get("image_status") not in ("placeholder", "missing")):
            eligible.append(row)
    if truth:
        if len(eligible) != len(truth):
            raise ValueError("Some labelled originals are missing from the public catalog or cache")
        return sorted(eligible, key=lambda row: (row["set"], row["collector_number"]))
    # Favor category and layout coverage, then distinct sets and oracle families.
    # Source selection uses neither model output nor printed-mark annotations.
    eligible = sorted((r for r in eligible if r["oracle_id"] not in excluded),
                      key=lambda row: refs.stable_seed(seed, row["id"]))
    seen, result = set(), []
    for keys in (("set_type", "layout"), ("set",), ("oracle_id",)):
        groups = set()
        for row in eligible:
            signature = tuple(row[k] for k in keys)
            if signature in groups or row["oracle_id"] in seen:
                continue
            groups.add(signature)
            seen.add(row["oracle_id"])
            result.append(row)
            if len(result) == limit:
                return result
    return result


@lru_cache(maxsize=2)
def visible_labels(models):
    """Shape identity can be measured even when the runtime offers only a tentative catalog association."""
    meta = {task: json.loads((models / f"{task}.json").read_bytes()) for task in ("code", "symbol")}
    codes = {label: {label} for label in meta["code"]["labels"]}
    symbols = {}
    registry = models / "paper-set-catalogue.json"
    if registry.is_file():
        data = json.loads(registry.read_bytes())
        # A source family names the visible printed design. A catalogue-only design
        # (e.g. the owl) can still be judged by shape on an individually inspected face.
        for icon in data.get("catalogue_icons", {}).values():
            for code in icon["sets"]:
                if icon.get("label"):
                    symbols.setdefault(code, set()).add(icon["label"])
        for code, asset in data["symbol_assets"].items():
            if asset.get("label"):
                symbols[code] = {asset["label"]}
    else:
        for label, aliases in meta["symbol"]["aliases"].items():
            for code in aliases:
                symbols.setdefault(code, set()).add(label)
    return {"code": codes, "symbol": symbols}


def cue_observation(cue, truth, votes, states, ranked=(), visible=(), observed=None, source_set=None):
    wanted = truth.get(cue + "_state", "unknown")
    identity = truth.get(cue + "_identity")
    state = states.get(cue, "unreadable")
    attested = votes.get(cue, ())
    details = (observed or {}).get(cue, {})
    tentative = details.get("catalogue_matches", ())
    rank = next((i for i, (label, _) in enumerate(ranked, 1) if label in visible), None)
    accepted_label = details.get("label") if state == "present" else None
    return {"expected": wanted, "expected_identity": identity, "state": state, "votes": attested,
            "visible_labels": sorted(visible), "raw_rank": rank,
            "raw_top_label": ranked[0][0] if ranked else None, "accepted_label": accepted_label,
            "absence_basis": details.get("absence_basis"), "tentative_catalogue_matches": tentative,
            "contains_physical_set": source_set in attested, "tentatively_contains_physical_set": source_set in tentative,
            "false_absence": state == "absent" and wanted == "present",
            "correct_identity": bool(accepted_label and accepted_label in visible),
            "wrong_identity": bool(accepted_label and (wanted == "absent" or (visible and accepted_label not in visible)))}


@lru_cache(maxsize=512)
def cached_digest(path, mtime_ns, size):
    with path.open("rb") as image:
        return hashlib.file_digest(image, "sha256").hexdigest()


def printing_workflow(photo, card, available, models, detected, digest):
    """Run the ordinary named review, restricting its image search to cached siblings."""
    key = card["set"], card["collector_number"]
    keys = {tuple(k) for k in cards.named_printing_keys(card["name"])}
    if key not in keys:
        return {"eligible": False}  # tokens and some non-card inserts have distinct scanner entry points

    identical = []

    def gallery(paper, art, footer):
        found = []
        for p in paper:
            candidate = p["set"], p["collector_number"]
            path = available.get(candidate)
            if not path or candidate == key:
                continue
            stat = path.stat()
            if cached_digest(path, stat.st_mtime_ns, stat.st_size) == digest:
                identical.append(candidate)  # another physical product can reuse the exact front
            else:
                found.append((*candidate, path))
        return found, False, False

    with (patch.object(set_model_bundle, "installed_directory", return_value=models),
          patch.object(scan_visual, "identify", return_value=detected),
          patch.object(review, "_references", side_effect=gallery)):
        answer = review.review(photo, card["name"])
    choices = answer.get("proposals", [])
    unmarked = answer.get("unmarked_choices", [])
    return {"eligible": True, "symbol_state": answer.get("symbol_state"), "compared": answer["compared"],
            "identical_reference_siblings_withheld": identical,
            "ocr": answer.get("matched_footer"), "top_sets": list(dict.fromkeys(p["set"] for p in choices)),
            "top_printings": [(p["set"], p["collector_number"]) for p in choices],
            "tentative_catalogue_printings": [(p["set"], p["collector_number"]) for p in choices
                                             if p.get("catalogue_cues")],
            "unmarked_sets": sorted({p["set"] for p in unmarked}),
            "unmarked_printings": [(p["set"], p["collector_number"]) for p in unmarked]}


def measure(card, cache, truth, models, seed, run_workflow):
    from PIL import Image

    key = card["set"], card["collector_number"]
    photo = cache[key].read_bytes()
    digest = hashlib.sha256(photo).hexdigest()
    if truth.get("sha256") and truth["sha256"] != digest:
        raise ValueError(f"Image differs from the visually inspected source for {key}")
    with Image.open(BytesIO(photo)) as image:
        shape = image.size
    detection = scan_visual.identify(photo)
    fingerprint = refs.stable_seed(seed, card["id"])
    trials = {}
    for trial in TRIALS:
        if trial == "detected":
            quad = detection.get("corners") if detection else None
        else:
            quad = estimated_corners(OUTLINE, trial, fingerprint, shape)
        scores, heads, empty_slots = scan_set_model._predict(photo, quad, models)
        votes, states, observed = scan_set_model.classify_scores(scores, heads, empty_slots)
        labels = visible_labels(models)
        trials[trial] = {"input_corner_error": corner_error(OUTLINE, quad, shape),
                         **{cue: cue_observation(cue, truth, votes, states, scores.get(cue, ()),
                                                labels[cue].get(truth.get(cue + "_identity"), ()), observed, key[0])
                            for cue in ("code", "symbol")}}
    workflow = printing_workflow(photo, card, cache, models, detection, digest) if run_workflow else {}
    expected = truth.get("expected_unmarked_sets", [])
    if expected and workflow.get("eligible"):
        workflow["expected_unmarked_sets"] = expected
        workflow["all_expected_available"] = set(expected) <= set(workflow["unmarked_sets"])
        workflow["identified_and_all_expected_available"] = (
            workflow["symbol_state"] == "unmarked" and workflow["all_expected_available"])
    if workflow.get("eligible"):
        forbidden = truth.get("forbidden_sets", ())
        workflow["forbidden_sets"] = list(forbidden)
        workflow["offered_forbidden_sets"] = sorted(set(forbidden) & set(workflow["unmarked_sets"]))
        if truth.get("symbol_state") == "absent":
            workflow["true_unmarked_printing_available"] = key in workflow["unmarked_printings"]
    return {"set": key[0], "number": key[1], "name": card["name"], "id": card["id"],
            "oracle_id": card["oracle_id"], "frame": card.get("frame"), "layout": card.get("layout"),
            "lang": card.get("lang"), "set_type": card.get("set_type"), "width": shape[0],
            "height": shape[1], "sha256": digest, "detected": bool(detection),
            "trials": trials, "workflow": workflow}


def summary(rows):
    from statistics import mean

    result = {}
    for trial in TRIALS:
        views = [r["trials"][trial] for r in rows]
        errors = [v["input_corner_error"] for v in views if v["input_corner_error"] is not None]
        stats = {"mean_input_corner_error": mean(errors) if errors else None}
        for cue in ("code", "symbol"):
            values = [v[cue] for v in views]
            unknown = sum(v["expected"] == "unknown" for v in values)
            stats[cue] = {
                "unlabelled": unknown, "states": dict(Counter(v["state"] for v in values)),
                "verified_identities": sum(bool(v["expected_identity"]) for v in values),
                "known_visible_class_targets": sum(bool(v["visible_labels"]) for v in values),
                "raw_identity_top1": sum(v["raw_rank"] == 1 for v in values),
                "raw_identity_top3": sum(v["raw_rank"] in (1, 2, 3) for v in values),
                "positive_votes": sum(bool(v["votes"]) for v in values),
                "named_set_in_attested_votes": sum(v["contains_physical_set"] for v in values),
                "only_named_set_in_attested_votes": sum(v["contains_physical_set"] and len(v["votes"]) == 1
                                                        for v in values),
                "named_set_in_tentative_feedback": sum(v["tentatively_contains_physical_set"] for v in values),
                "confusion": dict(Counter(v["expected"] + "/" + v["state"] for v in values
                                          if v["expected"] != "unknown")),
                "correct_identity": sum(v["correct_identity"] for v in values),
                "wrong_identity": sum(v["wrong_identity"] for v in values),
                "false_absence": sum(v["false_absence"] for v in values)}
        result[trial] = stats
    workflows = [r for r in rows if r["workflow"].get("eligible")]
    ambiguous = [r["workflow"] for r in workflows if "all_expected_available" in r["workflow"]]
    no_symbol = [r["workflow"] for r in workflows if "true_unmarked_printing_available" in r["workflow"]]
    return {"trials": result, "workflow": {
        "eligible": len(workflows), "correct_first_set": sum(r["workflow"]["top_sets"][:1] == [r["set"]]
                                                            for r in workflows),
        "correct_top3_set": sum(r["set"] in r["workflow"]["top_sets"][:3] for r in workflows),
        "workflows_with_tentative_catalogue_choices": sum(bool(r["workflow"]["tentative_catalogue_printings"])
                                                         for r in workflows),
        "unmarked_ambiguity_cases": len(ambiguous),
        "all_expected_unmarked_sets_available": sum(w["all_expected_available"] for w in ambiguous),
        "affirmatively_unmarked_with_all_expected_sets": sum(w["identified_and_all_expected_available"] for w in ambiguous),
        "forbidden_set_controls": sum(bool(r["workflow"]["forbidden_sets"]) for r in workflows),
        "wrong_unmarked_set_offers_in_forbidden_controls": sum(len(r["workflow"]["offered_forbidden_sets"]) for r in workflows),
        "verified_blank_symbol_named_fronts": len(no_symbol),
        "true_unmarked_printing_available": sum(w["true_unmarked_printing_available"] for w in no_symbol),
        "automatic_unmarked": sum(r["workflow"]["symbol_state"] == "unmarked" for r in workflows)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--truth", type=Path, help="JSONL of separately inspected visual identities")
    parser.add_argument("--images", type=Path, help="additional original normal/large public cache")
    parser.add_argument("--limit", type=int, default=96, help="size of the unlabelled broad sample")
    parser.add_argument("--workflow-limit", type=int, default=24, help="maximum named reviews in broad mode")
    parser.add_argument("--seed", type=int, default=67105519)
    parser.add_argument("--require-frozen", action="store_true",
                        help="refuse a report if the bundle, evaluator or scanner source changes during inference")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.limit < 1 or args.workflow_limit < 0:
        parser.error("--limit must be positive and --workflow-limit nonnegative")
    truth = load_truth(args.truth) if args.truth else {}
    bulk = cards.bulk_path("default_cards")
    cache = refs.cached_fronts(cards.IMAGES_DIR, bulk)
    if args.images:
        cache.update(refs.cached_fronts(args.images, bulk))
    provenance = development_sources(bulk, args.models / "paper-set-catalogue.json", PROMO_EVIDENCE)
    cohort = sources(bulk, cache, truth, args.seed, args.limit, provenance)
    if not cohort or not scan_set_model.available(args.models) or not scan_visual.available():
        parser.exit(1, "The named models, artwork detector and eligible original fronts must be available.\n")
    files = [args.models / f"{task}.{ext}" for task in ("code", "symbol") for ext in ("json", "onnx")]
    if (args.models / "paper-set-catalogue.json").is_file():
        files.append(args.models / "paper-set-catalogue.json")
    scanner_dir = Path(scan_set_crops.__file__).parent
    implementation = sorted({Path(m.__file__) for m in (sys.modules[__name__], set_eval_geometry, scan_set_crops,
                                                         scan_set_model, review, scan_visual)}
                            | set(scanner_dir.glob("scan_set_*.py")) | set(scanner_dir.glob("scan_printing_*.py")))
    manifests = [p for p in (args.truth, PROMO_EVIDENCE) if p is not None and p.is_file()]
    paths = files + implementation + manifests
    digests = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    print(f"{len(cohort)} unchanged originals; {len({r['set'] for r in cohort})} sets.", flush=True)
    rows = []
    for i, row in enumerate(cohort):
        label = truth.get((row["set"], row["collector_number"]), {})
        rows.append(measure(row, cache, label, args.models, args.seed, bool(truth) or i < args.workflow_limit))
        if (i+1) % 25 == 0:
            print(f"{i+1}/{len(cohort)}", flush=True)
    changed = [p.name for p in paths if hashlib.sha256(p.read_bytes()).hexdigest() != digests[p]]
    if args.require_frozen and changed:
        parser.exit(1, f"Inputs changed during evaluation: {', '.join(changed)}\n")
    report = {"seed": args.seed, "cohort": "inspected" if truth else "broad unlabelled",
              "model_sha256": {p.name: digests[p] for p in files}, "changed_during_run": changed,
              "implementation_sha256": {p.name: digests[p] for p in implementation},
              "truth_sha256": digests.get(args.truth), "promo_evidence_sha256": digests.get(PROMO_EVIDENCE),
              "source_overlap": {"registry_exemplar_printings": len(provenance[0]),
                                 "registry_exemplar_families": len(provenance[1]),
                                 "development_families": len(provenance[2]),
                                 "exact_exemplars_in_sample": sum((r["set"], r["number"]) in provenance[0] for r in rows),
                                 "related_registry_families_in_sample": sum(r["oracle_id"] in provenance[1] for r in rows),
                                 "development_families_in_sample": sum(r["oracle_id"] in provenance[2] for r in rows)},
              "scope": ("Original edge-to-edge digital fronts. Perturbing supplied corners can still permit "
                        "the scanner's own verified frame-edge correction. The named review excludes the true "
                        "printing's reference image and any byte-identical sibling image, retaining actual footer OCR. "
                        "Printing ranks describe the order of choices for confirmation, including tied unmarked alternatives."),
              "unique_sets": len({r["set"] for r in rows}), "unique_oracle_families": len({r["oracle_id"] for r in rows}),
              "unique_front_images": len({r["sha256"] for r in rows}),
              "frames": dict(Counter(r["frame"] for r in rows)),
              "set_types": dict(Counter(r["set_type"] for r in rows)), "layouts": dict(Counter(r["layout"] for r in rows)),
              "summary": summary(rows), "rows": rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
