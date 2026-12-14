"""Report the server's startup version and changes to application files.

Call start() before importing the application at server startup. The baseline
is immutable for this process: status() never silently captures a later checkout
as the running server. Commits that only change collection data, deck files,
documentation or tests do not require restarting the application.

Git supplies commit identity and whether application files differ from HEAD;
content hashes, including untracked files and deletions, detect edits after
startup. Web assets have a separate hash because the server reads them on each
request. A loaded page can compare its original hash with web_revision to know
when it needs refreshing. Unknown version information is never reported current.

A release install (E11-S49: an unzipped release, with no .git) reads its identity from the
manifest the release workflow writes, decklab/release.json (scripts/make_release.py): its
version, commit and the fingerprints of the files it shipped. Its files count as changed
("dirty") when their fingerprints no longer match the manifest's. A git checkout never reads
the manifest, so everything there behaves as before.
"""

import hashlib
import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

CACHE_SECONDS = 5.0
GIT_TIMEOUT = 2.0
_DEFAULT_ROOT = Path(__file__).resolve().parents[2]
_TEXT = {".py", ".java", ".json", ".js", ".css", ".html", ".svg", ".webmanifest"}
_WEB = _TEXT - {".py", ".java"} | {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2"}
_SHA = re.compile(r"[0-9a-f]{40,64}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z][0-9A-Za-z.-]{0,30})?\Z")
MANIFEST = Path("decklab") / "release.json"     # a release's identity (scripts/make_release.py)
MANIFEST_KEYS = {"version", "commit", "runtime", "web", "migrations", "built_at"}
_lock = threading.Lock()
_root = None
_running = None
_latest = None
_checked_at = 0.0
_started_at = None
ASSET_RECHECK_SECONDS = 1.0     # asset_is_current re-reads the web files at most this often
_web_assets = None              # (root, web revision, {name: (st_mtime_ns, st_size)}) as last fingerprinted
_web_assets_checked = None      # time.monotonic() of asset_is_current's last re-read


class _Unavailable(Exception):
    pass


@dataclass(frozen=True)
class _Snapshot:
    commit: str | None = None
    dirty: bool | None = None
    runtime: str | None = None
    web: str | None = None
    error: str | None = None
    version: str | None = None


def _kind(name):
    """Runtime and served-asset files, excluding documentation and test data."""
    path = PurePosixPath(name)
    parts = path.parts
    if len(parts) < 2 or parts[0] != "decklab":
        return None
    if any(part in {"__pycache__", "tests", "fixtures", "docs", "node_modules"} for part in parts[1:-1]):
        return None
    if len(parts) == 2 and (path.suffix == ".py" or parts[1] == "config.json"):
        return "runtime"
    if parts[1] == "lib" and path.suffix in {".py", ".java"}:
        return "runtime"
    # The database package's code runs in the server too (lib/state and lib/dbstatus use
    # it); its migrations are applied by hand, never by a restart, so they don't count.
    if parts[1] == "db" and path.suffix == ".py":
        return "runtime"
    if parts[1] == "web" and path.suffix.lower() in _WEB:
        return "web"
    return None


def _files(root, kind=None):
    """Walk only source directories, never the large card/image/result cache.

    os.walk's default ignores traversal errors; reporting current despite an
    unreadable source directory would be misleading, so let those errors out.
    """
    def unreadable(error):
        raise error

    paths = []
    decklab = root / "decklab"
    if kind != "web":
        for path in decklab.iterdir():
            if path.is_file() and _kind(path.relative_to(root).as_posix()) == "runtime":
                paths.append(path)
    for folder in (("web",) if kind == "web" else ("lib", "db", "web")):
        location = decklab / folder
        if not location.exists():
            continue
        for directory, dirs, names in os.walk(location, onerror=unreadable):
            dirs[:] = [name for name in dirs if name not in {"__pycache__", "tests", "fixtures", "docs", "node_modules"}]
            for name in names:
                path = Path(directory) / name
                category = _kind(path.relative_to(root).as_posix())
                if category and (kind is None or kind == category):
                    paths.append(path)
    return sorted(paths)


def _fingerprints(root, kind=None, stats=None, *, include_config=True):
    """The runtime and web digests and the names hashed; stats, when given, is filled with
    each hashed file's {name: (st_mtime_ns, st_size)}. A release's shipped-file
    comparison excludes its user-created config; runtime restart checks include it."""
    def files():
        return [path for path in _files(root, kind)
                if include_config or path.relative_to(root).as_posix() != "decklab/config.json"]

    paths = files()
    digests = {name: hashlib.sha256() for name in ("runtime", "web")}
    names = set()
    for path in paths:
        name = path.relative_to(root).as_posix()
        category = _kind(name)
        before = path.stat()
        data = path.read_bytes()
        after = path.stat()
        if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
            raise _Unavailable("Application files changed while checking their version; try again.")
        # A CRLF checkout and its LF equivalent execute the same source.
        if path.suffix.lower() in _TEXT:
            data = data.replace(b"\r\n", b"\n")
        digests[category].update(name.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
        names.add(name)
        if stats is not None:
            stats[name] = (before.st_mtime_ns, before.st_size)
    if paths != files():
        raise _Unavailable("Application files changed while checking their version; try again.")
    return {name: digest.hexdigest() for name, digest in digests.items()}, names


def _git(root, *args):
    # Discard inherited Git overrides: they must not redirect this read to some
    # other checkout or index. None of these commands needs a writable index.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0",
               GIT_CEILING_DIRECTORIES=str(root.parent))
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        done = subprocess.run(["git", *args], cwd=root, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=GIT_TIMEOUT, **options)
    except FileNotFoundError:
        raise _Unavailable("Git is unavailable, so the application version cannot be checked.") from None
    except subprocess.TimeoutExpired:
        raise _Unavailable("Git took too long to check the application version; try again.") from None
    except OSError:
        raise _Unavailable("Git could not read the application checkout.") from None
    if done.returncode:
        raise _Unavailable("The application checkout or its latest commit could not be read.")
    return done.stdout.decode("utf-8", errors="surrogateescape")


def read_manifest(root):
    """A release's manifest (decklab/release.json) as a dict, or _Unavailable saying why it can't be used."""
    try:
        data = json.loads((Path(root) / MANIFEST).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise _Unavailable("This copy of Deck Lab is neither a git checkout nor a release, so its version "
                           "cannot be checked.") from None
    except (OSError, UnicodeError, ValueError):
        raise _Unavailable("The release's version file (decklab/release.json) cannot be read.") from None
    if not isinstance(data, dict) or set(data) != MANIFEST_KEYS or not isinstance(data["version"], str) \
            or not _VERSION.fullmatch(data["version"]) or not isinstance(data["commit"], str) \
            or not _SHA.fullmatch(data["commit"]) or any(not isinstance(data[k], str) or not _DIGEST.fullmatch(data[k])
                                                         for k in ("runtime", "web")) \
            or not isinstance(data["migrations"], list) or not all(isinstance(m, str) for m in data["migrations"]) \
            or not isinstance(data["built_at"], str):
        raise _Unavailable("The release's version file (decklab/release.json) isn't a Deck Lab release manifest.")
    return data


def is_release(root=None):
    """Whether root (this install by default) is an unzipped release rather than a git checkout."""
    root = Path(root or _root or _DEFAULT_ROOT)
    return not (root / ".git").exists() and (root / MANIFEST).is_file()


def _release_snapshot(root):
    """A release install's snapshot: the manifest's commit and version, dirty when the files differ from it."""
    try:
        manifest = read_manifest(root)
        fingerprints, _ = _fingerprints(root)
        shipped, _ = _fingerprints(root, include_config=False)
        dirty = shipped != {"runtime": manifest["runtime"], "web": manifest["web"]}
        return _Snapshot(manifest["commit"], dirty, fingerprints["runtime"], fingerprints["web"],
                         version=manifest["version"])
    except (_Unavailable, OSError, UnicodeError) as error:
        message = str(error) if isinstance(error, _Unavailable) else "Application files could not be read to check their version."
        return _Snapshot(error=message)


def _snapshot(root):
    if is_release(root):
        return _release_snapshot(root)
    try:
        commit = _git(root, "rev-parse", "--verify", "HEAD").strip()
        if not _SHA.fullmatch(commit):
            raise _Unavailable("Git did not return a valid application commit.")
        fingerprints, names = _fingerprints(root)
        tracked = set(filter(None, _git(root, "ls-tree", "-r", "--name-only", "-z", commit,
                                       "--", "decklab").split("\0")))
        tracked = {name for name in tracked if _kind(name)}
        changed = set(filter(None, _git(root, "diff", "--name-only", "-z", "--no-renames",
                                       "--no-ext-diff", "--no-textconv", commit, "--", "decklab").split("\0")))
        # A gitignored file (a checkout's own config.json) is no uncommitted change; it still
        # counts in the fingerprints, so editing it asks for a restart.
        untracked = sorted(names - tracked)
        ignored = set(filter(None, _git(root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard",
                                        "--", *untracked).split("\0"))) if untracked else set()
        dirty = names - ignored != tracked or any(_kind(name) for name in changed)
        if _git(root, "rev-parse", "--verify", "HEAD").strip() != commit:
            raise _Unavailable("The latest commit changed while checking the version; try again.")
        return _Snapshot(commit, bool(dirty), fingerprints["runtime"], fingerprints["web"])
    except (_Unavailable, OSError, UnicodeError) as error:
        message = str(error) if isinstance(error, _Unavailable) else "Application files could not be read to check their version."
        return _Snapshot(error=message)


def start(repo=None):
    """Capture the process startup once, before importing application modules."""
    global _root, _running, _latest, _checked_at, _started_at
    with _lock:
        if _running is not None:
            return
        _root = Path(repo if repo is not None else _DEFAULT_ROOT).resolve()
        _started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _running = _latest = _snapshot(_root)
        _checked_at = time.monotonic()


def web_revision():
    """Fresh fingerprint for the HTML response's loaded-assets marker.

    This intentionally bypasses the status cache and Git so a newly loaded
    page's marker describes the files currently being served. Each answer is
    also remembered, with the files' sizes and modified times, for
    asset_is_current.
    """
    global _web_assets
    root = Path(_root or _DEFAULT_ROOT)
    try:
        stats = {}
        revision = _fingerprints(root, "web", stats)[0]["web"]
    except (_Unavailable, OSError, UnicodeError):
        _web_assets = None
        return None
    _web_assets = (root, revision, stats)
    return revision


def _assets_match(remembered, root, web_dir, stats_by_name, version):
    if remembered is None or remembered[0] != root or remembered[1][:len(version)] != version or not stats_by_name:
        return False
    if any(remembered[2].get("decklab/web/" + name) != stat_key for name, stat_key in stats_by_name.items()):
        return False
    try:
        return os.path.samefile(web_dir, root / "decklab" / "web")
    except OSError:
        return False


def assets_are_current(web_dir, stats_by_name, version, length=16):
    """Whether version (a stamped URL's ?v=, the web revision's first `length` characters)
    is the current web revision and every file in stats_by_name ({name: (st_mtime_ns, st_size)})
    under web_dir matches what that revision was worked out from (E11-S64)."""
    global _web_assets_checked
    if not isinstance(version, str) or len(version) != length or not stats_by_name:
        return False
    root = Path(_root or _DEFAULT_ROOT)
    if _assets_match(_web_assets, root, web_dir, stats_by_name, version):
        return True
    now = time.monotonic()
    if _web_assets_checked is not None and now - _web_assets_checked < ASSET_RECHECK_SECONDS:
        return False
    _web_assets_checked = now
    web_revision()
    return _assets_match(_web_assets, root, web_dir, stats_by_name, version)


def asset_is_current(web_dir, name, stat_key, version, length=16):
    """Whether version (a stamped URL's ?v=, the web revision's first `length` characters)
    is the current web revision and the file `name` under web_dir (such as "app.js"), now
    at stat_key (st_mtime_ns, st_size), is the very file that revision was worked out from:
    only then may its answer be kept for good (E11-S64)."""
    return assets_are_current(web_dir, {name: stat_key}, version, length)


def status():
    """JSON-ready status: cached Git/runtime information and fresh web assets.

    Dirty means uncommitted *application* files, not unsaved deck/collection
    work. code_changed covers runtime or web changes; only runtime changes
    require restarting the server. Git/runtime checks are shared for five
    seconds; the web hash is always fresh so a newly loaded page cannot be
    mistaken for stale just because the status cache predates its assets.
    Unknown comparisons are None, never False.
    """
    global _latest, _checked_at
    with _lock:
        if _running is None:
            running = latest = _Snapshot(error="The server version was not captured at startup.")
            current_web = None
        else:
            if time.monotonic() - _checked_at >= CACHE_SECONDS:
                _latest = _snapshot(_root)
                _checked_at = time.monotonic()
            running, latest = _running, _latest
            current_web = web_revision()
        known = not running.error and not latest.error
        restart = running.runtime != latest.runtime if known else None
        assets = running.web != current_web if known and current_web is not None else None
        changed = True if restart is True or assets is True else (None if None in (restart, assets) else False)
        return {
            "version": running.version,          # a release's (E11-S49); None in a git checkout
            "latest_version": latest.version,
            "running_commit": running.commit,
            "latest_commit": latest.commit,
            "started_at": _started_at,
            "running_dirty": running.dirty,
            "latest_dirty": latest.dirty,
            "restart_required": restart,
            "assets_changed": assets,
            "code_changed": changed,
            "web_revision": current_web,
            "running_web_revision": running.web,
            "error": running.error or latest.error or (
                "Web assets could not be read to check their version." if current_web is None else None),
        }
