"""Compile Deck Lab's prebuilt decklab-sim.jar and decklab-sim.json manifest.

    python scripts/build_simjar.py --forge-dir <dir> --out <dir> [--java <path>] [--json]

Compiles decklab/lib/forge/java/decklab/*.java against the Forge fork jar in --forge-dir
and writes decklab-sim.jar plus decklab-sim.json into --out so Deck Lab can run the warm
worker pool and card log on a JRE-only machine without javac or jar.
"""
import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from decklab.lib import config  # noqa: E402
from decklab.lib.forge import simjar  # noqa: E402
from decklab.lib.forge.common import ForgeError  # noqa: E402


def _default_forge_dir():
    try:
        return config.load().get("forge_dir") or config.DEFAULTS["forge_dir"]
    except Exception:
        return config.DEFAULTS["forge_dir"]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build prebuilt decklab-sim.jar and decklab-sim.json manifest.")
    parser.add_argument("--forge-dir", default=None,
                        help="Folder holding Deck Lab's Forge jar (default: configured or default forge_dir)")
    parser.add_argument("--out", default=str(simjar.PREBUILT_DIR),
                        help="Output directory for decklab-sim.jar and decklab-sim.json")
    parser.add_argument("--java", default=None,
                        help="Path to JDK java executable (default: auto-detected Java 21+ JDK)")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="Print the written manifest details as JSON")
    args = parser.parse_args(argv)
    forge_dir = Path(args.forge_dir) if args.forge_dir else Path(_default_forge_dir())
    out_dir = Path(args.out)
    try:
        built = simjar.build_prebuilt(forge_dir, out_dir, java=args.java)
    except (ForgeError, OSError, ValueError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1
    if args.as_json:
        print(json.dumps(built, indent=2, sort_keys=True))
    else:
        print(f"Built {built['jar']}")
        print(f"Manifest: {built['manifest']}")
        print(f"Forge: {built['forge_version']} | source: {built['source_sha256'][:12]} | jar: {built['jar_sha256'][:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
