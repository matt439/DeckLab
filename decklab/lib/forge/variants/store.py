"""Saved-file helpers, progress tracking, and stop signal for paired variant tests.

Split out of decklab.lib.forge.variants (which re-exports every symbol here).
"""
import json
import threading
import time

from . import controls, dck, evidence as variant_evidence, gauntlet as gauntlet_tests
from .. import common, deck_identity, engine, field, lifecycle, lists, runner, saved, seqstats, views
from ..common import ForgeError, _now
from ..variants import (
    DECK_ORDER, FIELD_NOT_BUILT, INFLIGHT_DEFAULT, NO_OPPONENTS, QUICK_GAMES, SUMMARY_VERSION, TESTS_DIR, TEST_ID_RE,
)

# ============================================================ saved files

def _paired_dir(results_dir=None):
    return common._results_dir(results_dir) / "paired"


def _tests_dir(results_dir=None):
    return _paired_dir(results_dir) / TESTS_DIR


def load_paired(key, results_dir=None):
    """The paired result saved under key (<results>/paired/<key>.json), or None."""
    if not TEST_ID_RE.fullmatch(key or ""):
        return None
    found = saved._read_result(_paired_dir(results_dir) / f"{key}.json")
    return json.loads(json.dumps(found)) if found is not None else None


def load_summary(test, results_dir=None):
    """A test's summary (section 14.3), or None when there's none (or it can't be read)."""
    if not isinstance(test, str) or not TEST_ID_RE.fullmatch(test):
        return None
    try:
        data = json.loads((_tests_dir(results_dir) / f"{test}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("test") != test or not isinstance(data.get("opponents"), list):
        return None
    return variant_evidence.read_summary(data)


@lifecycle.writing("summary")
def _write_summary(summary, results_dir):
    summary["version"] = SUMMARY_VERSION
    if summary.get("looks"):
        summary.pop("needs_recheck", None)
    summary["updated"] = common._now()
    path = _tests_dir(results_dir) / f"{summary['test']}.json"
    try:
        common._write_atomic(path, json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    except OSError as e:
        common._log(f"A test's summary couldn't be saved as {path}: {e}")


def _games(result):
    return views._games(result) if result else []


def _first_numbers(result, target):
    """The first target game numbers a base result holds, sorted."""
    return sorted(g["g"] for g in _games(result))[:target]


# ============================================================ the test

def _margin(field_test):
    """The "makes little difference" margin: config forge_variant_margin against the field,
    forge_variant_margin_one against one deck (a bad value: the default)."""
    name, default = (("forge_variant_margin", seqstats.VARIANT_EQUIV_FIELD) if field_test
                     else ("forge_variant_margin_one", seqstats.VARIANT_EQUIV_ONE))
    try:
        value = common._settings().get(name, default)
    except Exception:
        value = default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 0.5:
        return default
    return float(value)


def _inflight():
    try:
        value = common._settings().get("forge_field_inflight", INFLIGHT_DEFAULT)
    except Exception:
        value = INFLIGHT_DEFAULT
    return value if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 16 else INFLIGHT_DEFAULT


def _looks(mode, field_test):
    """The looks of a mode (games a deck): quick (200,), an int (N,), ahead the paired looks."""
    if mode == "quick":
        return (QUICK_GAMES,)
    if mode == "ahead":
        return tuple(seqstats.FIELD_PAIRED_LOOKS if field_test else seqstats.PAIRED_LOOKS)
    return (int(mode),)


def _ahead_looks(field_test):
    return tuple(seqstats.FIELD_PAIRED_LOOKS if field_test else seqstats.PAIRED_LOOKS)


def _opponent_entries(base_entry, against, opponents, field_options=None):
    """The opponents' entries: [against], or the field minus the base's deck id (field.opponents),
    limited to opponents' names when given; a ForgeError while home's saved field choices
    can't be read (a field test fails closed, as a field run does). A gauntlet sample's against
    ("gauntlet:<sample id>", E3-S30) is the sample's decks (field_options' "exclude_ids" left out)."""
    if gauntlet_tests.is_gauntlet(against):
        options = field_options or {}
        if options.get("opponent_entries") is not None:
            return options["opponent_entries"]
        return gauntlet_tests.opponents(base_entry, against, options.get("exclude_ids") or (),
                                        allow_rebuilt=options.get("allow_rebuilt", False))
    if against != "field":
        return [against]
    try:
        options = {k: v for k, v in (field_options or {}).items() if k in ("space", "public", "visible")}
        found = field.opponents(base_entry, opponents, fail_closed=True, **options)   # E3-S23
    except NotImplementedError:
        raise ForgeError(FIELD_NOT_BUILT) from None
    found = [e for e in found if not deck_identity.same(e.get("id"), base_entry.get("id"))]
    if not found:
        raise ForgeError(NO_OPPONENTS)
    return found


def _index_of(result, card_sha):
    """The side index of card_sha in a result (0 for a mirror: one list on both sides)."""
    shas = [s["card_sha"] for s in result["sides"]]
    if card_sha not in shas:
        raise ForgeError("The base matchup's saved games aren't this list's, so the test can't be played.")
    return shas.index(card_sha)


def _pilot_key(pilot):
    found = pilot or {}
    return (found.get("profile") or "Default", tuple(sorted(found.get("switches") or [])))


def _side_index_of(result, entry_, opponent=None):
    """The side index of entry_ in result, aware of AI pilots on same-card_sha mirrors."""
    sides = result["sides"]
    if sides[0]["card_sha"] != sides[1]["card_sha"]:
        return _index_of(result, entry_["card_sha"])
    target = _pilot_key(entry_.get("pilot"))
    matches = [i for i, side in enumerate(sides) if _pilot_key(side.get("pilot")) == target]
    if len(matches) == 1:
        return matches[0]
    if opponent is not None:
        return _variant_index(entry_, opponent)
    return 0


def _variant_index(variant, opponent):
    """ν: the variant's side index in its paired result, as runner.run orders the sides (by card_sha
    for two different lists; runner._ordered's side-list sort, wave 3's R, when they're the same
    list, so a mirror differing only in its pilot gets the run's own order)."""
    if variant["card_sha"] != opponent["card_sha"]:
        return 0 if variant["card_sha"] < opponent["card_sha"] else 1
    ordered = getattr(runner, "_ordered", None)
    if ordered is None:
        return 0
    try:
        return 0 if ordered(variant, opponent, engine.today())[0] is variant else 1
    except Exception:
        return 0


def _base_key(base_entry, opponent):
    return engine.matchup_key(base_entry, opponent)


def opponent_work(base_entry, opponents, *, matchup_key=None):
    """Group sources of one fixed test by the matchup the runner would actually play.

    The base and changed list are fixed, so equal base matchup keys also share the paired
    run. Identical cards played by different pilots can still have different keys. When
    no key is known, leave the source on its own for estimation or a normal run attempt.
    """
    key_for = matchup_key or _base_key
    groups, known = [], {}
    for opponent in opponents:
        try:
            key = key_for(base_entry, opponent) or None
        except ForgeError:
            key = None
        if key and key in known:
            known[key].append(opponent)
        else:
            entries = [opponent]
            if key:
                known[key] = entries
            groups.append((key, entries))
    return groups


def _deck_order(eng):
    return DECK_ORDER in (eng or {}).get("game_patches", [])


class _Progress:
    """The test's progress for its job: games played across every pair run, against the plan's
    total (the worst case to the last look), with each pair's record (section 10.3's "pairs")."""

    def __init__(self, outer, total, mode, stopping):
        self.outer, self.total, self.mode = outer, total, mode
        self.done = 0
        self.pairs = {}
        self.extra = {"stage": 0, "next_look": None, "games_per_opponent": 0}
        self.lock = threading.Lock()
        self.stopping = stopping
        self.last = 0.0

    def pair(self, key, opponent, total, done=0, wins=0, other=0):
        with self.lock:
            record = self.pairs.setdefault(key, {"opponent": {"id": opponent.get("id"),
                                                              "version": opponent.get("version"),
                                                              "title": opponent.get("title")},
                                                 "done": done, "total": total, "wins": 0, "other": 0,
                                                 "playing": False})
            record["total"] = total
            record["done"] = done
            record["wins"] = wins
            record["other"] = other
        return record

    def detail(self):
        return {"mode": self.mode, **self.extra, "pairs": {k: dict(v) for k, v in self.pairs.items()}}

    def tick(self, final=False):
        if self.outer is None:
            return
        now = time.monotonic()
        if not final and now - self.last < 0.25:
            return
        self.last = now
        with self.lock:
            detail = self.detail()
            done = self.done
        self.outer(done, max(self.total, done), detail)

    def runner_progress(self, key, side):
        """A pair run's progress callback: its games (side: the tested deck's side in the run's
        card_sha order, for the pair's wins) added to the test's."""
        seen = {"done": 0}
        record = self.pairs[key]
        start = record["done"]
        start_wins, start_other = record["wins"], record["other"]

        def report(done, total, counts):
            if self.stopping.is_set():
                raise common.Stopped("the test was stopped")
            with self.lock:
                self.done += done - seen["done"]
                seen["done"] = done
                record["done"] = start + done
                wins = (counts or {}).get("wins") or [0, 0]
                record["wins"] = start_wins + wins[side]
                record["other"] = start_other + (counts or {}).get("other", 0)
                record["playing"] = True
            self.tick()
        return report


