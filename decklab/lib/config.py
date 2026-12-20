"""Paths and settings shared by the Deck Lab modules.

Settings come from DEFAULTS, optionally overlaid with decklab/config.json when present
and then with the JSON file named by DECKLAB_CONFIG_EXTRA (used by Simulator and the
Forge CLI harness).
"""
import json
import os
import sys
import threading
from pathlib import Path


class InvalidConfig(ValueError):
    """A local configuration problem with a safe, actionable message."""


class ConfigSyntaxError(InvalidConfig):
    """A JSON syntax location, with no source text or parser message retained."""

    def __init__(self, line, column):
        if not valid_location(line, column):
            raise ValueError("Invalid configuration error location")
        self.line, self.column = line, column
        super().__init__(syntax_message(line, column))


def valid_location(line, column):
    return type(line) is int and type(column) is int and 0 < line <= 2 ** 31 - 1 and 0 < column <= 2 ** 31 - 1


def syntax_message(line, column):
    return f"decklab/config.json isn't valid JSON: line {line}, column {column}"


DATA_DIR_ENV = "DECKLAB_DATA_DIR"


def _env_data_dir():
    raw = os.environ.get(DATA_DIR_ENV, "").strip()
    return Path(raw).expanduser() if raw else None


REPO = Path(__file__).resolve().parents[2]
CHECKOUT = REPO                  # this checkout, even while a test points REPO at a temporary one
DECKLAB = REPO / "decklab"
_env_data = _env_data_dir()
DATA = _env_data if _env_data is not None else DECKLAB / "data"   # gitignored cache
CONFIG_FILE = DECKLAB / "config.json"


def data_dir():
    """Writable data directory: DECKLAB_DATA_DIR when set and non-empty, else DATA."""
    env = _env_data_dir()
    return env if env is not None else DATA


def resource_root():
    """Root directory for bundled read-only assets: sys._MEIPASS when frozen, else REPO."""
    if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
        return Path(sys._MEIPASS)
    return REPO

# Sent with every Scryfall / Frankfurter request (Scryfall requires one).
USER_AGENT = "DeckLab/0.1 (personal deck tool)"

# Forge defaults: up to 16 workers, each capped at 1 GB of Java heap, and
# Forge's own 120-second clock per game. forge_java is the JDK/JRE java
# executable; None auto-discovers Java 21+ (forge/install.py's find_java).
# The warm pool (forge/pool.py): forge_pool_idle_s is how long warm Forge
# workers stay up while idle (900s = 15 minutes), and forge_pin pins each
# worker to one physical core while playing.
# forge_field_inflight limits concurrent pair runs; forge_variant_margin and
# forge_variant_margin_one are paired-test equivalence margins;
# forge_performance_mode and forge_game_patches enable Deck Lab's Forge loop
# optimizations and AI patches; forge_decision_log lists card names for DLAI| logs.
FORGE_WORKERS_MAX = 16          # default cap; a smaller PC's is less (_forge_workers)
WORKER_RAM_GB = 1.5             # one Forge worker: its 1 GB heap (forge_xmx) and JVM overhead
RESERVED_RAM_GB = 6             # left for the OS and desktop applications


def _ram_gb():
    """The PC's physical memory in GB, or None when it can't be read."""
    try:
        if os.name == "nt":
            import ctypes

            class _Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                            ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("page_total", ctypes.c_ulonglong), ("page_avail", ctypes.c_ulonglong),
                            ("virtual_total", ctypes.c_ulonglong), ("virtual_avail", ctypes.c_ulonglong),
                            ("extended", ctypes.c_ulonglong)]
            status = _Status(length=ctypes.sizeof(_Status))
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return status.total / 2 ** 30
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 30
    except (AttributeError, OSError, ValueError):
        return None


def _forge_workers(cpus=None, ram_gb=None):
    """forge_workers' default (E11-S48): FORGE_WORKERS_MAX, or fewer on a PC without one physical
    core (about half the logical ones) and WORKER_RAM_GB each after RESERVED_RAM_GB; at least 1.
    This PC (32 logical, 64 GB) gets 16."""
    cpus = cpus or os.cpu_count() or 2
    ram_gb = _ram_gb() if ram_gb is None else ram_gb
    workers = min(FORGE_WORKERS_MAX, cpus // 2)
    if ram_gb is not None:
        workers = min(workers, int((ram_gb - RESERVED_RAM_GB) // WORKER_RAM_GB))
    return max(1, workers)


def _default_forge_dir(windows=None):
    """Default Forge install folder: C:\\Tools\\forge-decklab on Windows, ~/tools/forge-decklab elsewhere."""
    if (os.name == "nt") if windows is None else windows:
        return r"C:\Tools\forge-decklab"
    return str(Path.home() / "tools" / "forge-decklab")


DEFAULTS = {
    "forge_dir": _default_forge_dir(),          # Deck Lab's build of its fork of Forge (forge/simjar.py)
    "forge_java": None,
    "forge_workers": _forge_workers(),
    "forge_clock_s": 120,
    "forge_xmx": "1024m",
    "forge_pool_idle_s": 900,
    "forge_pin": True,
    "forge_field_inflight": 4,
    "forge_variant_margin": 0.02,
    "forge_variant_margin_one": 0.03,
    "forge_performance_mode": True,
    "forge_game_patches": True,
    "forge_decision_log": [],
    "scan_gpu": "auto",
}


# Environment variable naming a JSON file merged over config defaults/overrides.
EXTRA_ENV = "DECKLAB_CONFIG_EXTRA"

_said = set()                   # the extra files already logged (each once a process)
_said_lock = threading.Lock()


def load():
    """Return DEFAULTS overlaid with decklab/config.json, if present, and then with the JSON
    file DECKLAB_CONFIG_EXTRA names, if set (_extra)."""
    settings = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        try:
            configured = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as error:
            raise ConfigSyntaxError(error.lineno, error.colno) from None
        except UnicodeError:
            raise InvalidConfig("decklab/config.json isn't readable UTF-8; save it as UTF-8 and try again.") from None
        if not isinstance(configured, dict):
            raise InvalidConfig("decklab/config.json must contain a JSON object.")
        settings.update(configured)
    extra = os.environ.get(EXTRA_ENV)
    if extra:
        settings.update(_extra(extra))
    return settings


def _extra(path):
    """The settings in the file DECKLAB_CONFIG_EXTRA names: a JSON object. One log line a
    process says it's merged; a file that can't be read as one is left out, and the line says
    why (so the harness sees a knob that didn't apply)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("it isn't a JSON object")
    except (OSError, ValueError) as e:
        _say_once((path, "bad"), f"{EXTRA_ENV} names {path}, which can't be read as settings ({e}), so only "
                                 f"config.json's are used.")
        return {}
    _say_once((path, "ok"), f"Settings from {path} ({EXTRA_ENV}) are merged over config.json's: "
                            f"{', '.join(sorted(data)) or 'none'}.")
    return data


def _say_once(what, text):
    """A line on stderr (the server window's, as forge's common._log writes), the first time
    what comes up in this process."""
    with _said_lock:
        if what in _said:
            return
        _said.add(what)
    if sys.stderr is not None:
        sys.stderr.write(text.rstrip("\n") + "\n")
        sys.stderr.flush()
