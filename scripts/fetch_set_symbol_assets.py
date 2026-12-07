"""Fetch and verify the local Keyrune source files for synthetic symbol training.

Keyrune v3.19.0 by Andrew Gioia. The prepared font uses SIL OFL 1.1,
the CSS and glyphs use GPL 3.0, and the underlying symbols are Wizards of
the Coast trademarks. The pinned upstream LICENSE.md accompanies the assets.
"""
import argparse
import hashlib
import sys
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen


COMMIT = "e117dcf159157c45ad0d8f23dc5f5106f4ced865"
SOURCE = f"https://raw.githubusercontent.com/andrewgioia/keyrune/{COMMIT}"
DEST = Path(__file__).resolve().parents[1] / "decklab/data/set-dataset-assets/keyrune-v3.19.0"
FILES = (
    ("css/keyrune.css", 37710, "9ec792c1357a4724e246e2c1648d0fbc9838476fe45638ac25df8720f46d696d"),
    ("fonts/keyrune.ttf", 275952, "028fc985da90ecd42e05c2238a7a5f5446f81b4b240bd779a049ccad96f78b65"),
    ("LICENSE.md", 1912, "a5625090ec7ada912e8bcd25657bf7ccc2452de8643809984017dff72546947b"),
)


def fetch(destination):
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        pending = []
        for path, size, checksum in FILES:
            target = destination / Path(path).name
            if (target.is_file() and target.stat().st_size == size
                    and hashlib.sha256(target.read_bytes()).hexdigest() == checksum):
                print(f"Verified cached {target.name}")
                continue
            request = Request(f"{SOURCE}/{path}", headers={"User-Agent": "DeckLab-set-dataset"})
            with urlopen(request, timeout=30) as response:
                content = response.read(size + 1)
            if len(content) != size or hashlib.sha256(content).hexdigest() != checksum:
                raise ValueError(f"{target.name} failed pinned size or SHA-256 verification")
            staged = Path(temporary) / target.name
            staged.write_bytes(content)
            pending.append((staged, target))
        for staged, target in pending:
            staged.replace(target)
            print(f"Installed {target.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEST, help="Directory for the verified CSS, font and license")
    args = parser.parse_args()
    try:
        fetch(args.out)
    except (OSError, HTTPException, ValueError) as exc:
        print(f"Keyrune source setup failed: {exc}", file=sys.stderr)
        return 1
    print(f"Keyrune v3.19.0 ready in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
