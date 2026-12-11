"""Score Deck Lab's single-photo scanner on the public Decaf v1.0 physical MTG photos.

    python scripts/eval_scan_decaf.py real_dataset.zip --long-edge 3000 --out decaf-3000.json

Get real_dataset.zip from https://github.com/knedl1k/decaf/releases/tag/v1.0 .
Requires the same local scanner dependencies, catalogue and Node as eval_scan_robustness.
Each JPEG shows one labelled front card. Some photographs contain other cards underneath.
The source labels give a name, set and collector number. Finish and handling time are unknown.
"""
import argparse
import hashlib
import io
import json
import re
import sys
import unicodedata
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ARCHIVE_SHA256 = "fd639c5891f486c1b8387606d83a67f352788f09cf3d46b5e35dd1040dbd7e74"


def slug(name):
    plain = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", plain)


def truth(member, cards):
    set_code, number, name = PurePosixPath(member).stem.split("_", 2)
    card = cards.printing(set_code, number)
    if not card:
        raise ValueError(f"Printing missing from the local catalogue: {set_code}/{number}")
    # The release misspells Mystical Teachings on this one filename.
    if member == "real_dataset/mm3_44_mystical-teachnigs.jpg":
        name = "mystical-teachings"
    canonical = card["name"]
    if slug(name) not in {slug(canonical), slug(canonical.split(" // ")[0])}:
        raise ValueError(f"Filename disagrees with the catalogue: {member} / {canonical}")
    return {"name": canonical, "set": set_code, "collector_number": number}


def encode_photo(source, long_edge):
    """Approximate the browser's orientation, no-upscaling, JPEG quality and upload size."""
    from PIL import Image, ImageOps

    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original)
    for size in dict.fromkeys((long_edge, min(long_edge, 2000))):
        reduced = image.copy()
        reduced.thumbnail((size, size), Image.Resampling.LANCZOS)
        encoded = io.BytesIO()
        reduced.convert("RGB").save(encoded, format="JPEG", quality=85)
        data = encoded.getvalue()
        if len(data) <= 4 * 1024 * 1024:
            return data
    raise ValueError("Photo exceeds the scanner upload limit")


def count_outcomes(rows, field):
    counts = {"correct": 0, "wrong": 0, "review": 0}
    for row in rows:
        if field == "automatic_name":
            observed = row["accepted"].get("name")
        else:
            observed = row[field]
        expected = row["expected"]["name"] if field.endswith("name") else row["expected_edition"]
        counts["review" if observed is None else "correct" if observed == expected else "wrong"] += 1
    return counts


def main():
    from scripts.eval_scan_phone_crops import collector_options, configure_collector

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="locally downloaded Decaf v1.0 real_dataset.zip")
    parser.add_argument("--long-edge", type=int, default=3000, help="maximum input image dimension (default 3000)")
    parser.add_argument("--out", type=Path, required=True, help="JSON report, including per-photo decisions")
    collector_options(parser)
    args = parser.parse_args()
    if not 16 <= args.long_edge <= 3000 or args.out.resolve() == args.archive.resolve():
        parser.error("Choose a long edge from 16 to 3000 and a report separate from the input ZIP.")
    with args.archive.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != ARCHIVE_SHA256:
            parser.error("The file does not match the published SHA-256 for Decaf v1.0 real_dataset.zip.")

    from scripts import eval_scan_robustness as bench
    from scripts.scan_quality_metrics import storage_first_pass
    reader = configure_collector(args, parser)

    engines = {"ocr": bench.scan.engine_status(), "artwork": bench.scan_visual.available(),
               "set_models": bench.scan_set_model.available()}
    if not engines["ocr"]["available"] and not engines["artwork"]:
        parser.error("The evaluation needs a scanner engine.")
    rows = []
    with ZipFile(args.archive) as archive:
        members = sorted(p for p in archive.namelist() if p.endswith(".jpg"))
        cases = [(p, truth(p, bench.cards)) for p in members]
        for member, label in cases:
            with archive.open(member) as source:
                data = encode_photo(source, args.long_edge)
            edition = f"{label['set']}/{label['collector_number']}"
            row = bench.recognize(label, "physical", data, edition=edition)
            rows.append(dict(row, file=member))
    bench.score(rows)  # Applies the same deck-audit, intake and storage decisions as the browser.
    fields = ("automatic_name", "automatic_edition", "storage_edition", "first_name", "first_edition")
    summary = {field: count_outcomes(rows, field) for field in fields}
    report = {"archive_sha256": ARCHIVE_SHA256, "long_edge": args.long_edge, "cases": len(rows),
              "engines": engines, "collector_reader": reader, "summary": summary,
              "storage_first_pass": storage_first_pass(rows), "presentations": rows}
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
