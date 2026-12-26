"""Process-local accident guards for fixture tests; not a malicious-code sandbox.

Install before test-package imports. Ordinary explicit qualification workflows do not use
this runner. Guards do not modify local config or opt-in Forge test environments.
"""
import builtins
import errno
import io
import os
from pathlib import Path
import site
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_SKIPS = {}
_installed = False
_installing = False
_root = None
_protected = frozenset()
_audit_installed = False


def _lexical(path):
    """Normalize a path without resolving links or probing any protected file."""
    if isinstance(path, int):
        return None
    try:
        text = os.fsdecode(os.fspath(path))
        if os.name == "nt":
            text = text.replace("/", "\\")
            # Extended-length paths name the same files; normalize without resolving
            # links, reading a directory or touching the requested file.
            if text[:8].upper() == "\\\\?\\UNC\\":
                text = "\\\\" + text[8:]
            elif text.startswith("\\\\?\\"):
                text = text[4:]
        return os.path.normcase(os.path.abspath(text))
    except TypeError:
        return None


def _excluded(path):
    return _lexical(path) in _protected


def _refuse(path):
    raise FileNotFoundError(errno.ENOENT, "File excluded from fixture checks", os.fspath(path))


def _file_guards(root):
    global _protected
    known = [root / "decklab" / leaf for leaf in ("config.json", "simulation.local.json")]
    _protected = frozenset(_lexical(path) for path in known)

    leaves = {Path(p).name for p in _protected}

    def check(path, dir_fd=None):
        if _excluded(path):
            _refuse(path)
        # A directory descriptor has no lexical path. Fail closed for a protected
        # leaf rather than resolving a descriptor through OS inspection.
        if dir_fd is not None and not isinstance(path, int):
            text = os.fsdecode(os.fspath(path))
            if not os.path.isabs(text) and os.path.normcase(os.path.basename(text)) in leaves:
                _refuse(path)

    def guarded_open(original):
        def open_file(path=None, *args, **kwargs):
            if path is None and "file" in kwargs:
                path = kwargs.pop("file")
            check(path, kwargs.get("dir_fd"))
            return original(path, *args, **kwargs)
        return open_file

    builtins.open = guarded_open(builtins.open)
    io.open = guarded_open(io.open)
    Path.open = guarded_open(Path.open)
    os.open = guarded_open(os.open)

    def absent(original):
        def exists(path, *args, **kwargs):
            return False if _excluded(path) else original(path, *args, **kwargs)
        return exists

    # pathlib may use platform-native fast paths instead of the Python os.stat binding.
    for name in ("exists", "is_file", "is_dir", "is_symlink"):
        setattr(Path, name, absent(getattr(Path, name)))
    Path.stat = guarded_open(Path.stat)
    for name in ("exists", "lexists", "isfile", "isdir", "islink"):
        setattr(os.path, name, absent(getattr(os.path, name)))
    for name in ("stat", "lstat", "unlink", "remove", "truncate", "chmod", "utime"):
        setattr(os, name, guarded_open(getattr(os, name)))
    for name in ("rename", "replace", "link"):
        original = getattr(os, name)

        def two_paths(source=None, destination=None, *args, _original=original, **kwargs):
            if source is None and "src" in kwargs:
                source = kwargs.pop("src")
            if destination is None and "dst" in kwargs:
                destination = kwargs.pop("dst")
            check(source, kwargs.get("src_dir_fd"))
            check(destination, kwargs.get("dst_dir_fd"))
            return _original(source, destination, *args, **kwargs)
        setattr(os, name, two_paths)
    _lexical_rmtree()


def _lexical_rmtree():
    """Make shutil.rmtree remove by full path, so the guards above see what it removes.

    rmtree's descriptor walk unlinks bare leaf names, which the dir_fd check refuses for
    any `config.json`; rmtree reads that refusal as "already gone" and then can't remove
    the folder, so a test's own temporary config breaks its cleanup. Python 3.14 imports
    shutil after these guards and so already picks the path walk (the patched functions
    aren't in os.supports_dir_fd); 3.13 imports it earlier, through importlib.abc and
    tempfile, and kept the descriptor walk. Choose the path walk whatever the import order.
    """
    import shutil
    shutil._use_fd_functions = False
    if hasattr(shutil, "_rmtree_unsafe") and hasattr(shutil, "_rmtree_impl"):
        shutil._rmtree_impl = shutil._rmtree_unsafe
    shutil.rmtree.avoids_symlink_attacks = False


def _raw_open_guard():
    """Catch C-level FileIO opens too, without replacing the FileIO class API."""
    global _audit_installed
    if _audit_installed:
        return
    seen = False
    marker = object()

    def audit(event, args):
        nonlocal seen
        if event == "decklab.fixture_guard.ready" and args == (marker,):
            seen = True
        elif event == "open" and args and _excluded(args[0]):
            _refuse(args[0])

    sys.addaudithook(audit)
    # An earlier audit hook may silently refuse registration. Fail closed before
    # imports rather than assume this hook was accepted.
    sys.audit("decklab.fixture_guard.ready", marker)
    if not seen:
        raise RuntimeError("Fixture raw-file guard could not be installed")
    _audit_installed = True


def _safe_activate():
    """Use the existing interpreter/version checks without executing venv .pth code."""
    from decklab.lib import venv
    original = site.addsitedir

    def path_only(path, known_paths=None):
        text = os.path.abspath(os.fspath(path))
        if text not in sys.path:
            sys.path.append(text)
        return known_paths
    site.addsitedir = path_only
    try:
        venv.activate()
    finally:
        site.addsitedir = original


def install(root=ROOT):
    """Install once, before discovery, including saved-script __mp_main__ imports.

    Unexpected startup failures propagate: the caller must not continue discovery.
    Unit tests may temporarily replace guarded APIs with their explicit fakes.
    """
    global _installed, _installing, _root
    normalized = _lexical(root)
    if _installed:
        if normalized != _root:
            raise RuntimeError("Fixture guards already belong to another checkout")
        return
    if _installing:
        raise RuntimeError("Recursive fixture guard installation")
    _installing = True
    try:
        _file_guards(Path(root))
        _raw_open_guard()
        # Real Forge games remain a separate opt-in qualification; an inherited
        # request or external override/data path must never leak into fixture runs.
        for key in ("DECKLAB_FORGE_TESTS", "DECKLAB_CONFIG_EXTRA", "DECKLAB_DATA_DIR"):
            os.environ.pop(key, None)
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        _safe_activate()
        _root, _installed = normalized, True
    finally:
        _installing = False


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def protect_suite(suite):
    """Retain any explicitly registered runtime skips in discovery with honest skip results."""
    install()
    for test in cases(suite):
        name = test.id()
        for prefix, reason in RUNTIME_SKIPS.items():
            if name == prefix or name.startswith(prefix + "."):
                cls = type(test)
                if prefix == f"{cls.__module__}.{cls.__name__}":
                    cls.__unittest_skip__, cls.__unittest_skip_why__ = True, reason
                else:
                    method = getattr(cls, test._testMethodName)
                    method.__unittest_skip__, method.__unittest_skip_why__ = True, reason
    return suite
