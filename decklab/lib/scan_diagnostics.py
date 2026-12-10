"""Private scanner recordings sent to the Deck Lab server for local analysis."""

import hashlib
import json
import os
import re
import stat
import threading

from decklab.lib import config
from decklab.lib.inventory.files import atomic_write

KEEP = 12
FILENAME = re.compile(r"decklab-scan-debug-[0-9a-f]{24}\.json")
_lock = threading.Lock()


def _folder():
    return config.DATA / "scan-diagnostics"


def _recordings():
    entries = []
    for path in _folder().glob("decklab-scan-debug-*.json"):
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


def read_latest():
    with _lock:
        path = _latest()
        return path.name, path.read_bytes()


def save(recording):
    data = json.dumps(recording, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    identifier = hashlib.sha256(data).hexdigest()[:24]
    path = _folder() / f"decklab-scan-debug-{identifier}.json"
    with _lock:
        # A repeated send becomes the latest without creating a second copy.
        previous = _recordings()
        if path in previous:
            os.utime(path, None)
        else:
            atomic_write(path, data)
        others = [entry for entry in previous if entry != path]
        for old in others[KEEP - 1:]:
            old.unlink(missing_ok=True)
    return identifier
