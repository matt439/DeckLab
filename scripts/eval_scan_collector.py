"""Replay difficult collector panels using public fronts and production scan decisions.

    python scripts/eval_scan_collector.py --cards 8 --out panels.json
    python scripts/eval_scan_collector.py --cards 8 --compare panels.json --out revised.json
    python scripts/eval_scan_collector.py --cards 8 --denoise-collector --compare revised.json --out denoised.json

Run both checkouts against the same cache, dependencies and engine. Missing-reference
trials hide the true cached printing image, leaving the public catalogue and local
artwork index available. A fresh simulated view measures what a change of angle
can reveal, independently of browser handling time. Digital fronts lack foil truth.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
from shutil import which
from statistics import median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def scanner_fingerprint():
    lib = ROOT / "decklab/lib"
    web = ROOT / "decklab/web"
    files = [*lib.glob("scan*.py"), lib / "api/collection_scan.py",
             *web.glob("collection-scan*.js"), web / "collection.js"]
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return digest.hexdigest()


def photo(front, seed, view, *, glare=False, oblique=False, low_light=False):
    """Independent exposures with a common dim footer or a stationary opaque sleeve reflection."""
    from scripts import eval_scan_robustness as bench
    cv, np = bench.cv, bench.np
    rng = np.random.default_rng(bench.stable_seed(seed, view))
    h, w = front.shape[:2]
    y = np.arange(h)[:, None, None] / h
    light = 1 - .75 * np.clip((y - .73) / .18, 0, 1)
    if view == "fresh":
        # The same source remains in the guide. The dark band/reflection moved off the footer.
        light = .93
    if low_light:
        light = .38
    lit = front * light + rng.normal(0, 8 if low_light else 4, front.shape)
    if glare:
        lit[int(h * .91):] = 249 + rng.normal(0, 1.5, lit[int(h * .91):].shape)
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    quad = np.float32([[25, 17], [480, 21], [484, 677], [21, 684]])
    if oblique:
        quad = np.float32([[163, 28], [486, 142], [336, 688], [18, 543]])
    if view == "fresh":
        quad += np.float32([[8, 14], [-11, 2], [7, -8], [2, -12]])
    quad += rng.uniform(-2, 2, quad.shape).astype(np.float32)
    result = cv.warpPerspective(np.uint8(np.clip(lit, 0, 255)), cv.getPerspectiveTransform(src, quad),
                                (505, 705), borderValue=(70, 62, 52))
    return bench.jpeg(result)


def sources(cache, bulk, count, seed):
    # Same-art pairs are selected before recognition, only by public catalogue attributes.
    from scripts import eval_scan_robustness as bench
    by_family = defaultdict(list)
    for key in sorted(cache):
        card = bench.cards.printing(*key)
        if bench.cards.is_paper_printing(card) and card.get("illustration_id"):
            by_family[card["name"], card["illustration_id"]].append(key)
    chosen = bench.select_sources(cache, "holdout", seed, len(cache), bulk)
    modern = [c for c in chosen if c.get("frame") == "2015"]
    pairs = []
    for group in by_family.values():
        distinct = list({key[0]: key for key in group}.values())
        if len(distinct) > 1:
            pairs.append(tuple(distinct[:2]))
    pairs.sort(key=lambda pair: bench.stable_seed(seed, *pair))
    return modern[:count], pairs[:count]


def summarize(rows, baseline=None):
    totals = defaultdict(Counter)
    if baseline is not None and len(rows) != len(baseline):
        raise ValueError("The baseline has a different number of cases")
    for i, row in enumerate(rows):
        counts = totals[row["condition"]]
        counts["cases"] += 1
        attempts = row.get("collector_retry", [])
        reads = [stage["source"] for stage in attempts if stage["outcome"] == "read-panel"]
        if reads:
            counts["collector_panel_trials"] += 1
        counts["genuine_panel_reads"] += reads.count("primary") + reads.count("alternate")
        counts["denoised_panel_reads"] += reads.count("denoised")
        if any(stage["outcome"] == "corroborated-edition" for stage in attempts):
            counts["collector_panel_matches"] += 1
        old = baseline[i] if baseline is not None else None
        if old is not None:
            for key in ("condition", "expected", "expected_edition", "frame_sha256"):
                if old[key] != row[key]:
                    raise ValueError(f"Baseline case {i + 1} differs in {key}")
        for field in ("name", "automatic_edition", "storage_edition"):
            # For a same-art handoff the title is common, but neither edition represents both photos.
            truth = (row["expected"] or {}).get("name") if field == "name" else row["expected_edition"]
            current = row["accepted"].get("name") if field == "name" else row[field]
            counts[field + ("_review" if current is None else "_correct" if current == truth else "_wrong")] += 1
            if old is not None:
                previous = old["accepted"].get("name") if field == "name" else old[field]
                if current != previous:
                    if truth and current == truth:
                        counts[field + "_recovered"] += 1
                    if truth and previous == truth:
                        counts[field + "_lost"] += 1
                    if current is not None and current != truth:
                        counts[field + "_new_wrong"] += 1
    for condition, counts in totals.items():
        counts["median_recognition_ms"] = round(median(row["milliseconds"] for row in rows
                                                       if row["condition"] == condition))
    return totals


def main():
    from scripts import eval_scan_robustness as bench
    from decklab.lib import scan_trace
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20261210)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--denoise-collector", action="store_true",
                        help="also trial OCR of a locally registered pair of dark collector panels")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.cards < 1:
        parser.error("--cards must be positive")
    if not which("node"):
        parser.exit(1, "Install Node.js for the browser decision replay before starting this trial.\n")
    source = scanner_fingerprint()
    bulk = bench.cards.bulk_path("default_cards")
    cache = bench.cached_fronts(bench.cards.IMAGES_DIR, bulk)
    bench.cards.info()
    chosen, pairs = sources(cache, bulk, args.cards, args.seed)
    if min(len(chosen), len(pairs)) < args.cards:
        parser.exit(1, "Insufficient modern card families or same-art pairs in the public cache.\n")
    engine = bench.scan.engine_status()
    if not engine["available"]:
        parser.exit(1, "Collector-panel replay needs a native OCR engine.\n")
    rows = []

    def recognize(*inputs, **options):
        attempts = []

        def record(stage, **details):
            if stage == "collector-retry":
                attempts.append({k: details[k] for k in ("source", "outcome") if k in details})

        with patch.object(scan_trace, "event", record):
            if args.denoise_collector:
                options["denoise_collector"] = True
            result = bench.recognize(*inputs, **options)
        return dict(result, collector_retry=attempts)

    real_path = bench.cards.image_cache_path
    with TemporaryDirectory() as folder:
        absent = Path(folder) / "absent.jpg"
        for card, (first, other) in zip(chosen, pairs, strict=True):
            key = card["set"], card["collector_number"]
            truth = {"name": card["name"], "set": key[0]}
            seed = bench.stable_seed(args.seed, card["id"])
            front = bench.cv.imread(str(cache[key]))
            dark = [photo(front, seed, i) for i in (0, 1)]
            low_light = [photo(front, seed, i, low_light=True) for i in (0, 1)]
            oblique = [photo(front, seed, i, oblique=True) for i in (0, 1)]
            glare = [photo(front, seed, i, glare=True) for i in (0, 1)]

            def missing(code, number, size):
                return absent if (code, number) == key else real_path(code, number, size)

            for condition, frames in (("dim-footer", dark), ("low-light", low_light), ("oblique", oblique),
                                      ("missing-reference", dark),
                                      ("persistent-glare", glare), ("fresh-view", [photo(front, seed, "fresh")])):
                mask = patch.object(bench.cards, "image_cache_path", missing)
                with mask if condition == "missing-reference" else nullcontext():
                    rows.append(recognize(truth, condition, *frames, edition="/".join(key)))
            # Two genuine, distinguishable catalogue editions with identical illustration and title.
            frames = [photo(bench.cv.imread(str(cache[k])), seed, i) for i, k in enumerate((first, other))]
            swapped = recognize({"name": bench.cards.printing(*first)["name"]}, "same-art-handoff", *frames)
            swapped["source_editions"] = ["/".join(k) for k in (first, other)]
            rows.append(swapped)
            print(f"{len(rows)} cases read", file=sys.stderr, flush=True)
    bench.score(rows)
    baseline = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    if baseline and baseline["engine"] != engine:
        parser.error("The baseline uses a different native OCR engine")
    totals = summarize(rows, baseline["presentations"] if baseline else None)
    if scanner_fingerprint() != source:
        parser.exit(1, "Scanner sources changed during recognition. Repeat the trial on one revision.\n")
    report = {"seed": args.seed, "scanner_sha256": source, "denoise_collector": args.denoise_collector,
              "engine": engine, "summary": totals, "presentations": rows}
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
