"""Forge AI matchup simulation engine for Deck Lab.

Runs Magic: The Gathering deck matchups, Commander pods, sparring gauntlets,
paired A/B variant tests, and experiments against Deck Lab's Forge build using
a warm worker pool, per-card logs, and sequential statistics.

Command-line entry point:
    python -m decklab.lib.forge <command> [options]

    Common commands: status, audit, play, game, list, cards, gauntlet, variant,
    experiment, pilots, overrides, cardlog-check, serve-check, engine-check,
    decisions, replay, pool, slots, staged-move, soak-probe, upgrade-check.

Package architecture & patch contract:
    Core runtime submodules (`common`, `simjar`, `install`, `lists`, `engine`,
    `runner`, `pool`, `saved`, `cardstats`, `ai`, `views`, `seqstats`, `field`,
    `variants`, `pods`, `presets`, `gauntlet`) are re-exported here for callers.
    Dev CLI and experiment modules (`servecheck`, `estimate`, `adaptive`,
    `experiment`, `cli`) load lazily via `__getattr__` so Deck Lab Simulator
    never eagerly imports the CLI/experiment stack.

    Mutable state and patchable hooks listed in `_OWNED` live only on their
    owning submodule (for example `forge.common.DATA_DIR`, `forge.install._status`,
    `forge.saved._read_cache`); setting or patching them on this package raises
    AttributeError so patches always reach the authoritative binding.
"""
import importlib
import sys
import types

from . import (common, seeds, cores, simjar, install, lists, overrides, pilots, engine, processes, cardlog, logreader,
               saved, cardstats, runner, pool, ai, views, seqstats, field, variants)
# Wave 3's parts (forge-trial/sim-wave3-contract.md) are reached through their modules
# (forge.seqstats.look, forge.field.view, ...); none is re-exported here.
# Every name the module had before Milestone 7 split it up, except those in _OWNED below.
from .common import (
    FORGE_RUN_VERSION, GAME_CHOICES, DEFAULT_GAMES, AI_PROFILES, MIXED_KINDS, ForgeError, Stopped, STOPS,
    _decks_dir, _results_dir, _user_dir, _now, _interrupts_held, norm, forge_name, _os_reason)
from .simjar import (
    CHECKED, CHECKED_BUILDS, MAIN, readiness, checked_versions, record_checked, record_failed, forge_build)
from .install import (
    JAR_GLOB, JAR_RE, SCRIPTS_ZIP, VERSION_FILE, _version_tuple, find_java, _find_jar, _setup, _known_lock,
    _remember_version, forge_version, _status_lock, status, SPECIALIZE_FACE, _read_script, _scripts_lock,
    _forge_card, _log_names)
from .lists import (
    SEED_BASE, SMALL_BATCH, FORMATS, SOURCE_TTL, SOURCE_CACHE_MAX, fmt_for, _merge_lines, _list_text, _dck,
    _section_cards, _sources_lock, _source, entry, card_sha, entry_from_dck, matchup_key,
    _key, _list_lines, plan, _batch_size)
from .processes import (
    _job_lock, _new_job, _job_handle, _own_job, _close_job, kill_process, _end_process, in_job)
if sys.platform == "win32":     # processes.py's Windows-only names
    from .processes import (
        _k32, _BASIC_LIMIT, _IO_COUNTERS, _EXTENDED_LIMIT, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, PROCESS_TERMINATE, PROCESS_SET_QUOTA, PROCESS_SUSPEND_RESUME,
        PROCESS_QUERY_LIMITED_INFORMATION, _SPAWN_FLAGS, _SUSPENDED)
from .logreader import (
    RE_HEADER, RE_RESULT_WIN, RE_RESULT_DRAW, RE_ROUNDS, RE_OUTCOME, RE_TURN, RE_CAST, RE_LAND,
    RE_KEPT, RE_UNSUPPORTED, RE_NOLOAD, RE_EXC, EXPECTED_EXC, AI_TIMEOUT, SLOW_STOP, LogReader)
from .saved import (
    READ_CACHE_MAX, _read_lock, GAME_KEYS, _is_result, _read_result, load, _stored, _counted, _pooled,
    _pooled_cards)
from .cardstats import newcombe, side_cards
from .runner import (
    JVM_FLAGS, PREFERENCES, HEARTBEAT, KILL_WAIT, TAIL_LINES, KEEP_FAILURE_LOGS, EVENT_POLL_S, BUSY,
    CANT_SAVE, NOT_SAVED, UNREADABLE, _Batch, STOP_KILL, _prepare_user_dir, _read, _save_failure_log, _kill,
    _play, _side, _seen, _check_names, _write_decks, _claim, _release, run, _run, _record)
from .ai import (
    TEAM_PUMP_TAGS, TEAM_PUMP_MIN, _card_fields, _types, _is_land, _merged_cards, _index_or_problem,
    _cannot_play, _limits, ai_limits, list_ai, _side_cards, _commander_unplayable)
from .views import (
    wilson, balanced, _r, _games, _perspective, _winrate, page_kind, _page_side, _not_meaningful, view,
    _items, results, results_for)

# Dev CLI / experiment / adaptive modules loaded lazily on attribute access so
# Deck Lab Simulator never eagerly pulls in the Forge CLI/experiment stack.
_LAZY_MODULES = frozenset(("servecheck", "estimate", "adaptive", "experiment", "cli"))
_LAZY_CLI = frozenset((
    "_CliError", "engine_kind", "_cli_list", "_cli_entry", "_positive", "_games_problem",
    "_stopped_message", "_pct", "_print_limits", "main", "_main",
))

# The names that live only in their part, not here: the tests patch or reset them, or
# they change at run time, so a copy here would be one a patch or reset doesn't reach.
# Patch, set and read them on their part (forge.common.DATA_DIR, forge.install._status).
# The api calls forge.list_item, forge.side_ai and forge.list_cards, so those three read
# through to their part, and a patch there reaches the api too.
_OWNED = {name: part for part, names in (
    (common, ("DATA_DIR", "_settings", "_log", "_write_atomic")),
    (simjar, ("card_log", "_built", "_builds", "_build", "_manifest", "_replace", "_failed", "SOURCE",
              "LOCK_WAIT")),
    (install, ("_status", "_known", "_scripts", "_build_index", "script_index")),
    (lists, ("_sources",)),
    (processes, ("_job", "_job_warned", "_ntdll", "start_process")),
    (saved, ("_read_cache",)),
    (cardstats, ("MIN_CARD_GAMES", "MIN_SPLIT_GAMES", "card_rows", "list_cards")),
    (runner, ("build_command", "_tidy_user_dir", "PROGRESS_GAP", "GAME_GRACE", "HEADER_TIMEOUT")),
    (ai, ("TAG_FILE", "MIN_GAMES_NEVER_CAST", "side_ai")),
    (views, ("list_item",)),
) for name in names}
_READ_THROUGH = ("list_item", "side_ai", "list_cards")


def _elsewhere(name):
    """The error for using a name in _OWNED on the package."""
    return AttributeError(f"forge.{name} is {_OWNED[name].__name__}.{name}: patch, set and read it there")


def __getattr__(name):
    """Read-through names, lazy CLI/experiment submodules, or a helpful error for _OWNED names."""
    if name in _READ_THROUGH:
        return getattr(_OWNED[name], name)
    if name in _OWNED:
        raise _elsewhere(name)
    if name in _LAZY_MODULES:
        mod = importlib.import_module(f".{name}", __name__)
        globals()[name] = mod
        return mod
    if name in _LAZY_CLI:
        cli_mod = importlib.import_module(".cli", __name__)
        return getattr(cli_mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _Package(types.ModuleType):
    """The package, which won't take a name its parts own (_OWNED): forge._status = None,
    or a patch of forge.list_item, would change a copy nothing reads, so it fails."""

    def __setattr__(self, name, value):
        if name in _OWNED:
            raise _elsewhere(name)
        super().__setattr__(name, value)

    def __delattr__(self, name):
        if name in _OWNED:
            raise _elsewhere(name)
        super().__delattr__(name)


sys.modules[__name__].__class__ = _Package
