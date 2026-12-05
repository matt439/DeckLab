"""Install or check the optional local artwork recognizer for the card scanner.

    python -m decklab.lib.scan_model install
    python -m decklab.lib.scan_model status
"""
import argparse
import hashlib
import http.client
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from . import venv
from .config import DATA, DECKLAB

VERSION = "retrain-20261202T164227090042Z"
MODEL_DIR = DATA / "scan-model" / VERSION
RELEASE = f"https://github.com/cfbender/manavault/releases/download/scanner-bundle-{VERSION}"
# Upstream release asset sizes and SHA256SUMS. Pin the catalogue and graphs together:
# search.onnx returns row indices into the corresponding arts.json.
ASSETS = {
    "arts.json": (18116994, "a3ef36117e890b3065e6b88e418ce0c03a08ccba916091d3ec296b2ea8964c3c"),
    "detector.onnx": (12576317, "803758d955a549cb81cd3147367d554b25cfe35401c228a5ca7b0167b8f47476"),
    "embed.onnx": (5118408, "50aa79f456f4396a0e98b09d219bd7213f9330caff55acf302d2600dbaa296d4"),
    "manifest.json": (2146, "22179816525edc6c66cdf6d1094ebccfeada0f1fc779f3adf795f14270b9720e"),
    "search.onnx": (14266722, "9fc56752651cd740be2e0999241ec4467c7fbf198ac709edb5f1cdde6d78bfee"),
}


def _matches(directory, name, *, checksum):
    size, digest = ASSETS[name]
    file = directory / name
    try:
        if not file.is_file() or file.stat().st_size != size:
            return False
        if checksum:
            with file.open("rb") as stream:
                return hashlib.file_digest(stream, "sha256").hexdigest() == digest
        return True
    except OSError:
        return False


def installed(directory=None):
    """Cheap presence and size check for the pinned files."""
    return all(_matches(directory or MODEL_DIR, name, checksum=False) for name in ASSETS)


def verified(directory=None):
    """Check every local file against the shipped SHA-256 pins before loading a model."""
    return all(_matches(directory or MODEL_DIR, name, checksum=True) for name in ASSETS)


def _download(name, destination):
    request = urllib.request.Request(f"{RELEASE}/{name}", headers={"User-Agent": "DeckLab-Scan-Setup"})
    size = ASSETS[name][0]
    with urllib.request.urlopen(request, timeout=60) as response, destination.open("wb") as out:
        while block := response.read(256 * 1024):
            if out.tell() + len(block) > size:
                raise ValueError(f"{name} exceeded the pinned download size")
            out.write(block)


def install(directory=None):
    """Fetch missing/damaged assets; publish only verified files, reusing good local copies."""
    directory = directory or MODEL_DIR
    needed = [name for name in ASSETS if not _matches(directory, name, checksum=True)]
    if not needed:
        return False
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".scan-model-", dir=directory.parent) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        for name in needed:
            _download(name, stage / name)
            if not _matches(stage, name, checksum=True):
                raise ValueError(f"{name} did not match the pinned size and SHA-256")
        if len(needed) == len(ASSETS) and not directory.exists():
            try:
                stage.rename(directory)  # fresh install appears as one complete directory
                return True
            except OSError:
                if not directory.is_dir():  # another installer may have finished first
                    raise
        # Repair an existing installation. Different versions live in separate directories.
        # A concurrent repair can only publish identical, verified bytes for this version.
        for name in needed:
            if not _matches(directory, name, checksum=True):
                os.replace(stage / name, directory / name)
    return True


def _status():
    if not verified():
        print("The visual scanner model is missing or damaged. Run python -m decklab.lib.scan_model install.")
        return 1
    from . import scan_visual
    try:
        import cv2
        import onnxruntime
    except (ImportError, OSError) as error:
        print(f"The visual scanner packages could not load ({error}). Run python -m decklab.lib.scan_model install.")
        return 1
    if not scan_visual.available():
        print("The visual scanner could not load its CPU model. Run python -m decklab.lib.scan_model install.")
        return 1
    print(f"Visual scanner ready: {VERSION}, ONNX Runtime {onnxruntime.__version__} (CPU), "
          f"OpenCV {cv2.__version__}.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("install", "status"))
    args = parser.parse_args(argv)
    problem = venv.activate()
    if args.command == "status":
        return _status()
    if problem:
        print(f"Create Deck Lab's .venv with this Python first ({problem}).", file=sys.stderr)
        return 1
    python = venv.VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r",
                        str(DECKLAB / "requirements-scan.txt")], check=True)
        print("Checking the local visual scanner model and downloading any missing files.", flush=True)
        install()
    except (OSError, ValueError, http.client.HTTPException, subprocess.CalledProcessError) as error:
        print(f"Visual scanner installation failed: {error}", file=sys.stderr)
        return 1
    return _status()


if __name__ == "__main__":
    sys.exit(main())
