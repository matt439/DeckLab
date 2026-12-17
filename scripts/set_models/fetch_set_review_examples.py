"""Restore the unchanged public digital fronts for Deck Lab's reviewed set benchmark."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from decklab.lib import cards

MANIFEST = ROOT / "decklab/tests/fixtures/set-review-originals.jsonl"
DESTINATION = ROOT / "decklab/data/set-eval-v4-originals"


def restore(destination):
    fetched = verified = 0
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        relative = cards.image_cache_path(row["set"], row["number"], "large").relative_to(cards.IMAGES_DIR)
        target = destination / relative
        expected = row["sha256"]
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            verified += 1
            continue
        url = row["url"]
        if not url.startswith("https://cards.scryfall.io/large/front/"):
            raise ValueError(f"Unexpected source for {relative}")
        req = Request(url, headers={"User-Agent": "DeckLab/1.0 set-mark reference evaluation",
                                    "Accept": "image/jpeg"})
        with urlopen(req, timeout=30) as response:
            image = response.read(4 * 1024 * 1024 + 1)
        if len(image) > 4 * 1024 * 1024 or hashlib.sha256(image).hexdigest() != expected:
            raise ValueError(f"Public image for {relative} differs from the reviewed original")
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as folder:
            stage = Path(folder) / "front.jpg"
            stage.write_bytes(image)
            stage.replace(target)
        fetched += 1
        time.sleep(.12)
    return fetched, verified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DESTINATION)
    args = parser.parse_args()
    try:
        downloaded, existing = restore(args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{downloaded} downloaded, {existing} already verified.")


if __name__ == "__main__":
    main()
