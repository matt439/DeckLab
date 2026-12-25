"""Deck Lab Simulator desktop app package.

Provides local SQLite deck storage, analysis, Forge AI simulation, and
Moxfield/Archidekt/ManaBox interop over strictly loopback HTTP (127.0.0.1).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Deck Lab"
VERSION = "1.0.0"
DEFAULT_PORT = 8644


def default_data_dir() -> Path:
    """Return the writable local data directory for the companion app."""
    env = os.environ.get("DECKLAB_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA", "").strip()
        root = Path(base) if base else Path.home() / "AppData" / "Local"
        return root / "DeckLab"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    root = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return root / "DeckLab"


def configure_data_dir(path: str | Path | None = None) -> Path:
    """Ensure the companion data directory exists and export DECKLAB_DATA_DIR.

    Call before importing ``decklab.lib.cards`` / ``forge`` modules so shared
    libraries resolve caches inside the user-writable Deck Lab data dir.
    """
    target = Path(path).expanduser() if path is not None else default_data_dir()
    target.mkdir(parents=True, exist_ok=True)
    if path is not None:
        os.environ["DECKLAB_DATA_DIR"] = str(target)
    else:
        os.environ.setdefault("DECKLAB_DATA_DIR", str(target))
    return target


def resource_root() -> Path:
    """Return the root folder containing bundled read-only web and Forge assets."""
    try:
        from decklab.lib import config as _cfg
        fn = getattr(_cfg, "resource_root", None)
        if callable(fn):
            return Path(fn())
    except Exception:  # noqa: BLE001 - safe fallback before config loads
        pass
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[2]


def companion_web_dir() -> Path:
    """Locate the companion SPA static asset directory."""
    bundled = resource_root() / "decklab" / "companion" / "web"
    if bundled.is_dir():
        return bundled
    return Path(__file__).resolve().parent / "web"


def companion_assets_dir() -> Path:
    """Locate bundled desktop assets (such as decklab.ico)."""
    bundled = resource_root() / "decklab" / "companion" / "assets"
    if bundled.is_dir():
        return bundled
    return Path(__file__).resolve().parent / "assets"


def brand_assets_dir() -> Path:
    """Locate bundled shared brand assets (fonts and icons under decklab/assets/)."""
    bundled = resource_root() / "decklab" / "assets"
    if bundled.is_dir():
        return bundled
    return Path(__file__).resolve().parents[1] / "assets"
