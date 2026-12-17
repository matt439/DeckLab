# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir build specification for Deck Lab Simulator (DeckLab.exe, strictly 127.0.0.1).

Built via:
    python scripts/build_companion_exe.py [--clean] [--console] [--smoke-test] [--zip] [--version VER]

Environment knobs read at spec evaluation time:
    DECKLAB_BUILD_CONSOLE=1   Build with an attached debug console (default: 0, windowed).
    DECKLAB_BUILD_ICON=<path> Override path to the Windows .ico icon.
    DECKLAB_BUILD_ROOT=<path> Override repository root (defaults to parent of SPECPATH).
"""
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

APP_NAME = "DeckLab"
ENTRY_SCRIPT = "scripts/companion_launcher.py"

REQUIRED_DATA_DIRS = (
    ("decklab/companion/web", "decklab/companion/web"),
    ("decklab/lib/forge/ai-profiles", "decklab/lib/forge/ai-profiles"),
    ("decklab/lib/forge/overrides", "decklab/lib/forge/overrides"),
    ("decklab/lib/forge/java", "decklab/lib/forge/java"),
)

REQUIRED_DATA_FILES = (
    ("decklab/simulation.json", "decklab"),
)

OPTIONAL_DATA_DIRS = (
    ("decklab/lib/forge/prebuilt", "decklab/lib/forge/prebuilt"),
    ("decklab/fonts-licences", "decklab/fonts-licences"),
)

HIDDEN_IMPORTS = [
    "tzdata",
    "zoneinfo",
    "sqlite3",
    "ssl",
    "ctypes",
    "ctypes.wintypes",
    "decklab.companion",
    "decklab.companion.__main__",
    "decklab.companion.storage",
    "decklab.companion.addons",
    "decklab.companion.forge_runner",
    "decklab.companion.api",
    "decklab.companion.server",
    "decklab.companion.tray",
    "decklab.lib.config",
    "decklab.lib.cards",
    "decklab.lib.card_index",
    "decklab.lib.currency",
    "decklab.lib.deck_link_import",
    "decklab.lib.combos",
    "decklab.lib.stats",
    "decklab.lib.stats.formats",
    "decklab.lib.decks",
    "decklab.lib.decks.decklist",
    "decklab.lib.interop",
    "decklab.lib.interop.manabox",
    "decklab.lib.interop.deck_export",
    "decklab.lib.interop.buy_carts",
    "decklab.lib.forge",
    "decklab.lib.forge.install",
    "decklab.lib.forge.simjar",
    "decklab.lib.forge.presets",
    "decklab.lib.forge.overrides",
    "decklab.lib.forge.pilots",
    "decklab.lib.gauntlet",
    "decklab.lib.gauntlet.starter",
]

EXCLUDES = [
    "cv2",
    "onnxruntime",
    "numpy",
    "PIL",
    "pystray",
    "psycopg",
    "psycopg_binary",
    "psycopg_c",
    "psycopg_pool",
    "torch",
    "torchvision",
    "torchaudio",
    "pytest",
    "PIL._tkinter_finder",
    "tkinter",
    "_tkinter",
    "decklab.tests",
    "decklab.lib.goldfish",
    "decklab.lib.scan",
    "decklab.lib.scan_art",
    "decklab.lib.scan_collector_line",
    "decklab.lib.scan_collector_line_match",
    "decklab.lib.scan_ctc",
    "decklab.lib.scan_field_reader",
    "decklab.lib.scan_focus",
    "decklab.lib.scan_frame",
    "decklab.lib.scan_model",
    "decklab.lib.scan_ort",
    "decklab.lib.scan_partial_title",
    "decklab.lib.scan_printing_footer",
    "decklab.lib.scan_printing_match",
    "decklab.lib.scan_printing_review",
    "decklab.lib.scan_scene_text",
    "decklab.lib.scan_set_crops",
    "decklab.lib.scan_set_footer_absence",
    "decklab.lib.scan_set_model",
    "decklab.lib.scan_set_resolve",
    "decklab.lib.scan_tesseract_card",
    "decklab.lib.scan_trace",
    "decklab.lib.scan_visual",
    "decklab.lib.scan_windows",
    "decklab.lib.set_model_bundle",
]


def _collect_tree(root, rel_dir, dest_dir, *, required):
    base = root / rel_dir
    if not base.is_dir():
        if required:
            raise FileNotFoundError(f"Required companion bundle directory is missing: {base}")
        return []
    entries = []
    for path in sorted(base.rglob("*"), key=lambda p: p.relative_to(base).as_posix()):
        if not path.is_file() or path.name == ".gitattributes" or "__pycache__" in path.parts:
            continue
        parent_rel = path.relative_to(base).parent.as_posix()
        target = dest_dir if parent_rel == "." else f"{dest_dir}/{parent_rel}"
        entries.append((str(path), target))
    if required and not entries:
        raise FileNotFoundError(f"Required companion bundle directory is empty: {base}")
    return entries


def _resolve_icon(root):
    candidates = []
    env_icon = os.environ.get("DECKLAB_BUILD_ICON", "").strip()
    if env_icon:
        candidates.append(Path(env_icon))
    candidates.extend([
        root / "build" / "decklab.ico",
        root / "decklab" / "companion" / "web" / "shared" / "icons" / "icon-512.png",
    ])
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _collect_datas(root, icon_path=None):
    datas = []
    for rel_dir, dest_dir in REQUIRED_DATA_DIRS:
        datas.extend(_collect_tree(root, rel_dir, dest_dir, required=True))
    for rel_file, dest_dir in REQUIRED_DATA_FILES:
        path = root / rel_file
        if not path.is_file():
            raise FileNotFoundError(f"Required companion bundle file is missing: {path}")
        datas.append((str(path), dest_dir))
    for rel_dir, dest_dir in OPTIONAL_DATA_DIRS:
        datas.extend(_collect_tree(root, rel_dir, dest_dir, required=False))
    if icon_path is not None and Path(icon_path).is_file() and Path(icon_path).suffix.lower() == ".ico":
        datas.append((str(icon_path), "decklab/companion/assets"))
    datas.extend(collect_data_files("tzdata"))
    return datas


REPO = Path(os.environ.get("DECKLAB_BUILD_ROOT") or Path(SPECPATH).resolve().parent).resolve()
CONSOLE = os.environ.get("DECKLAB_BUILD_CONSOLE", "").strip().lower() in ("1", "true", "yes")
ICON = _resolve_icon(REPO)

a = Analysis(
    [str(REPO / ENTRY_SCRIPT)],
    pathex=[str(REPO)],
    binaries=[],
    datas=_collect_datas(REPO, icon_path=ICON),
    hiddenimports=list(HIDDEN_IMPORTS),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=list(EXCLUDES),
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=CONSOLE,
    disable_windowed_traceback=False,
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)
