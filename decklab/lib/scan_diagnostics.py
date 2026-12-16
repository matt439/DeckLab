"""Private scanner recordings sent to the Deck Lab server for local analysis."""

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import zipfile
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path

from decklab.lib import config

KEEP = 12
MAX_BATCH_CAPTURES = 20
MAX_BATCH_MANIFEST = 8 * 1024 * 1024
SESSION = re.compile(r"[0-9a-f]{32}")
FILENAME = re.compile(r"decklab-scan-debug-[0-9a-f]{24}\.(?:json|zip)")
_DRAFT_FILE = re.compile(r"([0-9a-f]{24})-(\d{2})\.zip")
_DRAFT_AGE = 24 * 60 * 60
_DRAFTS = 4
_lock = threading.Lock()


def atomic_write(path, data):
    """Replace path with data (bytes) through a synced temp file in the same folder, or unlink if None."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is None:
        path.unlink(missing_ok=True)
        return
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".",
                                         suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _folder():
    return config.data_dir() / "scan-diagnostics"


def _recordings():
    entries = []
    for path in _folder().glob("decklab-scan-debug-*"):
        if not FILENAME.fullmatch(path.name):
            continue
        try:
            info = path.stat(follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            entries.append((info.st_mtime_ns, path))
    return [path for _, path in sorted(entries, reverse=True)]


def _latest():
    recordings = _recordings()
    if not recordings:
        raise FileNotFoundError("No scan diagnostics have been sent to this PC yet.")
    return recordings[0]


def latest_recording():
    with _lock:
        return _latest()


def open_latest():
    with _lock:
        path = _latest()
        return path, path.open("rb")


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _prune(previous, path):
    others = [entry for entry in previous if entry != path]
    for old in others[KEEP - 1:]:
        old.unlink(missing_ok=True)


def save(recording):
    data = _json(recording)
    identifier = hashlib.sha256(data).hexdigest()[:24]
    path = _folder() / f"decklab-scan-debug-{identifier}.json"
    with _lock:
        # A repeated send becomes the latest without creating a second copy.
        previous = _recordings()
        if path in previous:
            os.utime(path, None)
        else:
            atomic_write(path, data)
        _prune(previous, path)
    return identifier


def _identifier(profile, session):
    return hashlib.sha256(f"{profile}\0{session}".encode()).hexdigest()[:24]


def _drafts():
    return _folder() / "pending"


def _draft_path(identifier, capture):
    return _drafts() / f"{identifier}-{capture:02d}.zip"


def _prune_drafts(keep):
    by_id = {}
    for path in _drafts().glob("*.zip"):
        match = _DRAFT_FILE.fullmatch(path.name)
        if match:
            by_id.setdefault(match[1], []).append((path.stat().st_mtime, path))
    recent = sorted(by_id, key=lambda key: max(by_id[key]), reverse=True)
    cutoff = time.time() - _DRAFT_AGE
    remaining = [key for key in recent if key != keep and max(by_id[key])[0] >= cutoff][:_DRAFTS - 1]
    for key in by_id.keys() - {keep, *remaining}:
        for _, path in by_id[key]:
            path.unlink(missing_ok=True)


def stash(profile, session, capture, primary, alternate):
    """Stage each already-validated scan request with its original image bytes."""
    identifier = _identifier(profile, session)
    draft = _draft_path(identifier, capture)
    with _lock:
        _prune_drafts(identifier)
        if draft.exists():  # The scan request can be repeated with the same capture number.
            return
        data = BytesIO()
        with zipfile.ZipFile(data, "w") as result:
            for frame, source in (("primary", primary), ("alternate", alternate)):
                if source is not None:
                    image, extension = source
                    result.writestr(f"capture/{capture:02d}-{frame}.{extension}", image)
        atomic_write(draft, data.getvalue())


def _write_assets(result, recording, identifier, previous):
    existing = set(previous.namelist()) if previous else set()
    captures = []
    for index, entry in enumerate(recording["captures"], 1):
        saved = dict(entry)
        draft = _draft_path(identifier, index)
        # Use the original frame across re-sends of a reviewed recording.
        with zipfile.ZipFile(draft) if draft.is_file() else nullcontext(previous) as source:
            names = set(source.namelist()) if source is not previous else existing
            for frame, field in (("primary", "photo_file"), ("alternate", "alternate_photo_file")):
                for extension in ("jpg", "png"):
                    name = f"capture/{index:02d}-{frame}.{extension}"
                    if name in names:
                        with source.open(name) as photo, result.open(name, "w") as member:
                            shutil.copyfileobj(photo, member)
                        saved[field] = name
                        break
        if "photo_file" not in saved:
            saved.update(images_omitted=True, images_omitted_reason="server")
        captures.append(saved)
    manifest = _json(dict(recording, captures=captures))
    if len(manifest) > MAX_BATCH_MANIFEST:
        raise ValueError("The recording metadata is too large.")
    result.writestr("recording.json", manifest)
    return sum("photo_file" in entry for entry in captures)


def finalize(profile, session, recording):
    """Publish one replayable archive, even when the camera never submitted a photo."""
    identifier = _identifier(profile, session)
    path = _folder() / f"decklab-scan-debug-{identifier}.zip"
    with _lock:
        previous = _recordings()
        _prune_drafts(identifier)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as output:
                temporary = path.with_name(os.path.basename(output.name))
                with (zipfile.ZipFile(output, "w") as result,
                      zipfile.ZipFile(path) if path in previous else nullcontext() as old):
                    with_photos = _write_assets(result, recording, identifier, old)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        _prune(previous, path)
        for index in range(1, MAX_BATCH_CAPTURES + 1):
            _draft_path(identifier, index).unlink(missing_ok=True)
    return identifier, with_photos
