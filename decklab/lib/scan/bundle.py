"""Pack, install or check the optional printed set-code and expansion-symbol models."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
import zlib
from functools import lru_cache
from importlib import import_module
from pathlib import Path

from ..config import DATA

ROOT = DATA / "set-model"
MANIFEST = "bundle.json"
TASKS = ("code", "symbol")
LIMITS = {f"{task}.{suffix}": size for task in TASKS
          for suffix, size in (("json", 1024 * 1024), ("onnx", 128 * 1024 * 1024))}
CATALOGUE = "paper-set-catalogue.json"
EXPANDED_LIMITS = {**LIMITS, CATALOGUE: 32 * 1024 * 1024}
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _limits(directory):
    return EXPANDED_LIMITS if (directory / CATALOGUE).exists() else LIMITS


def _manifest(directory):
    files = {}
    for name, limit in _limits(directory).items():
        path = directory / name
        size = path.stat().st_size
        if not 0 < size <= limit:
            raise ValueError(f"Unexpected size for {name}: {size} bytes.")
        files[name] = {"bytes": size, "sha256": _sha(path)}
    for task in TASKS:
        metadata = json.loads((directory / f"{task}.json").read_bytes())
        if (not isinstance(metadata, dict) or metadata.get("version") != 1
                or metadata.get("task") != task
                or metadata.get("sha256") != files[f"{task}.onnx"]["sha256"]):
            raise ValueError(f"{task}.json does not identify the corresponding version 1 graph.")
        if CATALOGUE in files and metadata.get("catalogue_sha256") != files[CATALOGUE]["sha256"]:
            raise ValueError(f"{task}.json does not identify the source paper-set catalogue supplied with the graphs.")
        if CATALOGUE not in files and "catalogue_sha256" in metadata:
            raise ValueError(f"{task}.json requires the source paper-set catalogue.")
    if CATALOGUE in files:
        catalogue = json.loads((directory / CATALOGUE).read_bytes())
        if (not isinstance(catalogue, dict) or catalogue.get("schema") != 1
                or not isinstance(catalogue.get("sets"), dict) or not catalogue["sets"]):
            raise ValueError("The paper-set catalogue must identify its schema and catalogued sets.")
    version = 2 if CATALOGUE in files else 1
    return (json.dumps({"format": version, "files": files}, sort_keys=True, indent=2) + "\n").encode()


def _verify(directory, expected_revision):
    manifest = _manifest(directory)
    if ((directory / MANIFEST).stat().st_size != len(manifest)
            or (directory / MANIFEST).read_bytes() != manifest
            or hashlib.sha256(manifest).hexdigest() != expected_revision):
        raise ValueError("The set model files do not match the bundle manifest.")


def current_directory(root=None):
    """Read the active revision without loading a model or hashing model files."""
    root = root if root is not None else ROOT
    try:
        with (root / "current").open("rb") as stream:
            value = stream.read(66).decode("ascii").removesuffix("\n")
        if DIGEST.fullmatch(value):
            return root / value
    except (OSError, UnicodeError):
        pass
    return None


@lru_cache(maxsize=4)
def _checked(directory, stamps):
    try:
        _verify(directory, directory.name)
        return directory, None
    except (OSError, ValueError) as error:
        return None, error


def bundle_status(root=None):
    """Return (verified_directory_or_None, error_message_or_None) distinguishing missing from corrupt."""
    directory = current_directory(root)
    if directory is None:
        return None, None
    try:
        stats = [(directory / name).stat() for name in (*_limits(directory), MANIFEST)]
    except OSError as error:
        return None, f"Active set-model bundle {directory} is incomplete: {error}"
    verified, error = _checked(directory, tuple((s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino) for s in stats))
    if verified is None:
        return None, f"Active set-model bundle {directory} failed verification: {error}"
    return verified, None


def installed_directory(root=None):
    """Return the checksum-verified active pair. Recheck when installed files change."""
    directory, _ = bundle_status(root)
    return directory


def pack(source, destination):
    """Create a verified transfer of the runtime assets and their bound paper-set catalogue."""
    if destination.resolve() in {(source / name).resolve() for name in (*EXPANDED_LIMITS, MANIFEST)}:
        raise ValueError("Choose a ZIP destination separate from the exported model files.")
    manifest = _manifest(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        output = Path(tmp) / "transfer.zip"
        with zipfile.ZipFile(output, "w") as archive:
            for name in sorted((*_limits(source), MANIFEST)):
                # Fixed timestamps and file mode; storing the small graphs directly also
                # avoids different zlib builds changing the ZIP checksum across operating systems.
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                if name == MANIFEST:
                    archive.writestr(info, manifest)
                else:
                    with archive.open(info, "w") as dst, (source / name).open("rb") as src:
                        shutil.copyfileobj(src, dst)
        # Verify the archived bytes, including any source changed during packaging.
        _unpack(output, Path(tmp) / "check")
        checksum = _sha(output)
        os.replace(output, destination)
    return checksum


def _unpack(archive_path, stage):
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        limits = {**(EXPANDED_LIMITS if CATALOGUE in names else LIMITS), MANIFEST: 4096}
        if sorted(names) != sorted(limits):
            raise ValueError("Expected exactly the two graphs, their label files, bundle.json and any bound catalogue.")
        for info in archive.infolist():
            if not 0 < info.file_size <= limits[info.filename]:
                raise ValueError(f"Unexpected size for {info.filename}.")
        stage.mkdir()
        for name in limits:
            cap = limits[name]
            written = 0
            with archive.open(name) as src, (stage / name).open("wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > cap:
                        raise ValueError(f"Unexpected decompressed size for {name}.")
                    dst.write(chunk)
    revision = _sha(stage / MANIFEST)
    _verify(stage, revision)
    return revision


def _require_crop_packages():
    for module in ("PIL.Image", "numpy", "cv2"):
        try:
            import_module(module)
        except (ImportError, OSError) as error:
            raise ValueError(f"Could not load {module} for card cropping. "
                             "Run python -m decklab.lib.scan.models install.") from error


def _require_cpu(directory):
    from .. import venv
    venv.activate()
    _require_crop_packages()
    from . import set_model
    if not set_model.available(directory):
        raise ValueError("The CPU runtime could not load both set models. Check the bundle and run "
                         "python -m decklab.lib.scan.models install for the scanner packages.")


def install(archive_path, expected=None, root=None):
    """Stage and verify every file before switching the active revision atomically."""
    root = root if root is not None else ROOT
    if archive_path.stat().st_size > sum(EXPANDED_LIMITS.values()) + 1024 * 1024:
        raise ValueError("Unexpectedly large set model ZIP.")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".install-", dir=root) as tmp:
        stage = Path(tmp) / "stage"
        if expected is not None:
            if not DIGEST.fullmatch(expected.lower()):
                raise ValueError("Expected a 64-character SHA-256 for the ZIP.")
            copied = Path(tmp) / "transfer.zip"
            shutil.copyfile(archive_path, copied)
            if _sha(copied) != expected.lower():
                raise ValueError("The ZIP does not match the supplied SHA-256.")
            archive_path = copied
        revision = _unpack(archive_path, stage)
        _require_cpu(stage)
        directory = root / revision
        try:
            stage.rename(directory)
        except OSError:
            if not directory.is_dir():
                raise
            # Reapplied archives can repair a damaged copy of the same revision.
            incoming_files = _limits(stage)
            for name in (*incoming_files, MANIFEST):
                path = directory / name
                incoming = stage / name
                if (not path.is_file() or path.stat().st_size != incoming.stat().st_size
                        or _sha(path) != _sha(incoming)):
                    os.replace(incoming, path)
            stray = directory / CATALOGUE
            if CATALOGUE not in incoming_files and stray.is_file():
                # A manually copied catalogue must never supply aliases to a legacy pair.
                os.replace(stray, Path(tmp) / "unbound-catalogue")
            _verify(directory, revision)
        pointer = Path(tmp) / "current"
        pointer.write_text(revision + "\n", encoding="ascii", newline="\n")
        os.replace(pointer, root / "current")
    return directory


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("pack", help="package the two trained models for transfer")
    export.add_argument("source", type=Path, help="folder containing both graphs and label files")
    export.add_argument("zip", type=Path)
    setup = commands.add_parser("install", help="install the models from a local ZIP")
    setup.add_argument("zip", type=Path)
    setup.add_argument("--sha256", help="expected ZIP checksum from the training PC")
    commands.add_parser("status", help="verify the active bundle and load both models on the CPU")
    args = parser.parse_args(argv)
    try:
        if args.command == "pack":
            print(f"{pack(args.source, args.zip)}  {args.zip}")
        elif args.command == "install":
            print(f"Installed the set models in {install(args.zip, args.sha256)}")
        else:
            directory, error = bundle_status()
            if directory is None:
                raise ValueError(error or "No verified set models installed. Use install with the trained bundle ZIP.")
            _require_cpu(directory)
            print(f"Set models ready: {directory}")
            catalogue = directory / CATALOGUE
            if catalogue.is_file():
                contents = json.loads(catalogue.read_bytes())
                print(f"Paper-set catalogue contains {len(contents['sets']):,} entries (SHA-256 {_sha(catalogue)}).")
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as error:
        print(f"Set model {args.command} failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
