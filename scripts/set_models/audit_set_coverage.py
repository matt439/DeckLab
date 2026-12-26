"""Audit the installed scanner's set routes against the two public catalogue inputs.

    python -m scripts.set_models.audit_set_coverage --json decklab/data/set-coverage.json

Coverage counts describe catalogue routing and available visual classes. A route
check uses named cue labels and does not measure image recognition accuracy.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
from datetime import date

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from decklab.lib import card_index
from decklab.lib.scan import bundle, set_model

DATA = ROOT / "decklab/data"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def released(row, cutoff):
    return not cutoff or not row.get("released_at") or row["released_at"] <= cutoff


def independent_sources(public_sets, printings, cutoff):
    """Independently enumerate released paper IDs; preserve each app index's scope."""
    api = {row["code"] for row in public_sets if not row.get("digital") and released(row, cutoff)}
    set_rows = {row["code"]: row for row in public_sets}
    counts = Counter()
    flows = defaultdict(set)
    for row in printings:
        code = row["set"]
        parent = set_rows.get(code)
        parent_ok = released(parent, cutoff) if parent and parent.get("released_at") else released(row, cutoff)
        if row.get("digital") or "paper" not in row.get("games", ()) or not parent_ok:
            continue
        counts[code] += 1
        if card_index._is_game_card(row):
            flows[code].add("card")
        elif card_index._token_kind(row):
            flows[code].add("token")
        else:
            flows[code].add("other_insert")
    return api, counts, flows


def route_labels(task, models, sets, runtime_result, issues):
    """Inject each confident identity into the actual decoder and public review response."""
    meta = models[task][1]
    labels = defaultdict(list)
    tentative = defaultdict(list)
    observed_count = 0
    if meta["min_confidence"] >= 1:
        return labels, tentative, observed_count
    for label in sorted(meta["labels"]):
        if label.startswith("_"):
            continue
        votes, states, observed = set_model.classify_scores({task: [(label, 1.)]}, models, set())
        routed = runtime_result(sets, votes, states, observed)
        shown = routed.get("observed", {}).get(task, {}).get("labels", ())
        if label in shown:
            observed_count += 1
        else:
            issues.append(f"High-confidence {task} identity {label} is missing from the review observation")
        aliases = meta.get("aliases", {}).get(label, ())
        candidates = {r["code"] for r in routed["suggestions"] if task in r["reasons"]}
        if candidates != set(aliases) or not candidates <= sets.keys():
            issues.append(f"{task} label {label} does not resolve to its declared catalogue aliases")
        for code in candidates:
            labels[code].append(label)
        weak = {r["code"] for r in routed.get("catalogue_matches", ()) if task in r["reasons"]}
        if candidates & weak:
            issues.append(f"{task} label {label} gives duplicate physical and tentative candidates")
        for code in weak:
            cue = "footer" if task == "code" else "symbol"
            if code not in sets or sets[code][cue]["status"] != "uncertain":
                issues.append(f"{task} label {label} gives an incompatible tentative match for {code}")
            tentative[code].append(label)
    return labels, tentative, observed_count


def coverage(registry, api, counts, flows, code_meta, symbol_meta, runtime_result):
    sets = registry["sets"]
    expected = api | counts.keys()
    issues = []
    states = {"code": "unreadable", "symbol": "unreadable"}
    fallback = runtime_result(sets, {}, states, {})
    candidates = {row["code"] for row in fallback["catalogue"]}
    if len(candidates) != len(fallback["catalogue"]):
        issues.append("Duplicate codes in the runtime catalogue")
    if fallback["suggestions"] or fallback.get("catalogue_matches") or fallback.get("observed"):
        issues.append("Unreadable cues generated suggestions or an observed mark")
    if set(candidates) != expected or sets.keys() != expected:
        issues.append("Released paper IDs differ among inputs, installed registry and runtime catalogue")
    blank = runtime_result(sets, {}, {**states, "symbol": "absent"}, {})
    declared_unmarked = {row["code"] for row in blank["suggestions"] if "unmarked" in row["reasons"]}
    incompatible = sorted(code for code in declared_unmarked if not sets[code]["symbol"]["can_be_absent"])
    if incompatible:
        issues.append("Blank type line suggested sets without a compatible physical region: " +
                      ", ".join(incompatible))
    absent_active = ("_absent" in symbol_meta["labels"] and symbol_meta.get("min_absence_confidence", 1) < 1)
    unmarked = declared_unmarked if absent_active else set()
    models = {"code": (None, code_meta), "symbol": (None, symbol_meta)}
    footer_labels, weak_codes, seen_codes = route_labels("code", models, sets, runtime_result, issues)
    glyph_labels, weak_symbols, seen_glyphs = route_labels("symbol", models, sets, runtime_result, issues)
    code_vocab, glyph_vocab = set(code_meta["labels"]), set(symbol_meta["labels"])
    printed_words = {word for row in sets.values() for word in row["footer"]["families"]}
    missing_words = sorted((sets.keys() | printed_words) - code_vocab)
    if missing_words:
        issues.append("Catalogue identifiers or printed words missing from the code vocabulary: " +
                      ", ".join(missing_words))
    catalog_icons = {r["label"] for table in ("catalogue_icons", "symbol_assets")
                     for r in registry.get(table, {}).values() if r.get("label")}
    missing_icons = sorted(catalog_icons - glyph_vocab)
    if missing_icons:
        issues.append("Available catalogue icon shapes missing from the symbol vocabulary: " + ", ".join(missing_icons))
    multiplicity = {cue: Counter(label for values in table.values() for label in values)
                    for cue, table in (("code", footer_labels), ("symbol", glyph_labels))}
    evidence_counts, by_type, by_release = Counter(), defaultdict(Counter), defaultdict(Counter)
    rows = {}
    for code in sorted(expected | sets.keys() | set(candidates)):
        row = sets.get(code)
        if not row:
            rows[code] = {"runtime_lookup": code in candidates, "in_registry": False}
            continue
        footer, glyph = footer_labels[code], glyph_labels[code]
        expected_words = set(row["footer"]["families"]) & code_vocab
        if code_meta["min_confidence"] < 1 and set(footer) != expected_words:
            issues.append(f"{code} runtime footer votes differ from its registry physical families")
        if "symbol_assets" in registry:
            expected_glyphs = {registry["symbol_assets"].get(family, {}).get("label")
                               for family in row["symbol"]["families"]}
            if symbol_meta["min_confidence"] < 1 and set(glyph) != expected_glyphs & glyph_vocab:
                issues.append(f"{code} runtime symbol votes differ from its registry physical families")
        reasons, exclusive = [], []
        for key, labels in (("footer", footer), ("symbol", glyph)):
            info = row[key]
            if labels:
                own_label = code if key == "footer" else registry.get("symbol_assets", {}).get(code, {}).get("label")
                if (own_label in labels and code in info["families"]
                        and info["status"] in {"own", "conditional"}):
                    reasons.append("own_" + key)
                elif info["status"] in {"inherited", "conditional", "reproduced"}:
                    reasons.append("shared_" + key)
                cue = "code" if key == "footer" else "symbol"
                if any(multiplicity[cue][label] == 1 for label in labels):
                    exclusive.append(cue)
        direct = any(r.startswith("own_") for r in reasons)
        if direct:
            mode = "direct"
        elif reasons:
            mode = "shared_or_reproduced"
        elif code in unmarked:
            mode = "absence_group_only"
        else:
            mode = "manual_only"
        if code in unmarked:
            reasons.append("visible_symbol_absence")
        release = row.get("release_status", "released")
        rows[code] = {"name": row["name"], "set_type": row["set_type"], "mode": mode,
                      "runtime_lookup": code in candidates, "paper_printings": counts[code],
                      "release_status": release,
                      "printing_indexes": sorted(flows.get(code, ())), "available_cues": reasons,
                      "has_unshared_positive_label": bool(exclusive),
                      "tentative_code_labels": weak_codes[code], "tentative_symbol_glyphs": weak_symbols[code],
                      "trained_code_labels": footer, "trained_symbol_glyphs": glyph,
                      "footer_status": row["footer"]["status"], "symbol_status": row["symbol"]["status"]}
        evidence_counts[mode] += 1
        by_type[row["set_type"]][mode] += 1
        by_release[release][mode] += 1
    vocabulary = {}
    for task, meta in (("code", code_meta), ("symbol", symbol_meta)):
        identities = {label for label in meta["labels"] if not label.startswith("_")}
        mapped = {label for label in identities if meta.get("aliases", {}).get(label)}
        vocabulary[task] = {"trained": len(identities), "with_physical_aliases": len(mapped),
                            "without_physical_aliases": len(identities - mapped),
                            "reported_observed": seen_codes if task == "code" else seen_glyphs,
                            "positive_gate_active": meta["min_confidence"] < 1}
    return {"as_of": registry["as_of"], "issues": issues, "paper_sets": len(expected), "api_sets": len(api),
            "scope": "Set-only review before a card name or collector number is known. "
                     "Counts measure catalogue and cue routes, including ambiguous and partial treatment coverage. "
                     "Known-title review can additionally use reference images and printing-specific reprint data.",
            "bulk_sets": len(counts), "printing_rows": sum(counts.values()), "runtime_sets": len(set(candidates)),
            "api_only": sorted(api - counts.keys()), "bulk_only": sorted(counts.keys() - api),
            "missing_registry": sorted(expected - sets.keys()), "extra_registry": sorted(sets.keys() - expected),
            "missing_runtime": sorted(expected - set(candidates)), "extra_runtime": sorted(set(candidates) - expected),
            "blank_symbol_group": sorted(unmarked), "registry_unmarked_group": sorted(declared_unmarked),
            "blank_symbol_gate_active": absent_active, "modes": dict(evidence_counts),
            "output_labels": vocabulary,
            "manual_only_with_tentative_match":
                sum(r.get("mode") == "manual_only" and bool(r["tentative_code_labels"] or r["tentative_symbol_glyphs"])
                    for r in rows.values()),
            "sets_with_unshared_positive_label": sum(r.get("has_unshared_positive_label", False)
                                                     for r in rows.values()),
            "by_release": {k: dict(v) for k, v in sorted(by_release.items())},
            "set_types": {k: dict(v) for k, v in sorted(by_type.items())}, "sets": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--public-sets", type=Path, default=DATA / "set-dataset-assets/scryfall-sets.json")
    parser.add_argument("--bulk", type=Path, default=DATA / "scryfall/default_cards.jsonl.gz")
    parser.add_argument("--models", type=Path, help="bundle export folder (default: verified active installation)")
    parser.add_argument("--json", type=Path, help="write complete per-set evidence and gaps")
    args = parser.parse_args(argv)
    directory = args.models or bundle.installed_directory()
    if not directory:
        parser.exit(1, "No verified expanded model bundle is installed.\n")
    try:
        from decklab.lib.scan.eval.set_resolve import result

        path = directory / "paper-set-catalogue.json"
        registry = read_json(path)
        cutoff = registry["as_of"]
        if cutoff:
            date.fromisoformat(cutoff)
        public = read_json(args.public_sets)
        if public.get("has_more"):
            parser.error("the public set listing is incomplete")
        api, counts, flows = independent_sources(public["data"], card_index._iter_jsonl(args.bulk),
                                                  None if registry.get("includes_announced") else cutoff)
        code, symbol = (set_model._bind_catalogue(read_json(directory / f"{name}.json"), directory, name)
                        for name in ("code", "symbol"))
        report = coverage(registry, api, counts, flows, code, symbol, result)
        report["catalogue_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        report["model_sha256"] = {}
        for task, meta in (("code", code), ("symbol", symbol)):
            with (directory / f"{task}.onnx").open("rb") as stream:
                graph_sha = hashlib.file_digest(stream, "sha256").hexdigest()
            report["model_sha256"][task] = graph_sha
            if graph_sha != meta["sha256"]:
                report["issues"].append(f"The {task} graph differs from its class metadata")
        if any(meta.get("catalogue_sha256") != report["catalogue_sha256"] for meta in (code, symbol)):
            report["issues"].append("Installed code and symbol metadata must identify this catalogue SHA-256")
        for name, snapshot in (("bulk", args.bulk), ("sets", args.public_sets)):
            with snapshot.open("rb") as source:
                report[name + "_sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
            if registry["sources"][name + "_sha256"] != report[name + "_sha256"]:
                report["issues"].append(f"Installed registry was built with a different public {name} snapshot")
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({k: report[k] for k in ("as_of", "paper_sets", "bulk_sets", "api_sets",
                                                 "runtime_sets", "by_release", "issues")}, indent=2))
        return int(bool(report["issues"]))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Set coverage audit could not complete: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
