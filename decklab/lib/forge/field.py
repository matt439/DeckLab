"""The field view (simulation wave 3's R13, forge-trial/sim-wave3-contract.md section 10): how a
list does against the current decks of its format. A field run is a set of ordinary matchup
runs (each pair under its own key, stream and base), a floor of games against each opponent
then APT allocation (seqstats.apt_pick); the view adds the equal-weight field average, a
Bradley-Terry rating with a starter term, and residual flags.

Per-card numbers from field runs: a field run's games are ordinary matchup results, so
cardstats.list_cards pools them with Mantel-Haenszel weights, which lean toward close opponents
(APT gives them more games); valid per stratum, but not the field average's equal-weight
estimand. Equal-weight per-card pooling over field opponents isn't built (section 7.7).

    BUDGETS                 ("quick", "standard", "thorough"); "fixed:N" and an int are the
                            command line's and the harness's
    field_lists(fmt)        the field's lists of a format (section 10.1): [entry]
    field_notes(fmt)        why lists that would be in the field aren't (deck files with
                            errors, bad simulation.json names), as sentences
    opponents(entry, opponents=None)
                            the field minus every list with entry's deck id, limited to the
                            "<deck id>[@version]" names in opponents when given
    plan(entry, budget, results_dir=None, opponents=None)
                            what a field run would play now: the per-opponent target and
                            each opponent's new games (the floor's, and APT's spread evenly)
    run_field(entry, budget="standard", *, by, progress=None, results_dir=None, pool=None,
              local=False, seed_base=None, log_dir=None, log_every=1, inflight=None, opponents=None)
                            the field run (section 10.3); returns its note (section 10.3)
    view(entry, results_dir=None)
                            the field view (sections 10.4 and 15)
    averages(fmt, results_dir=None)
                            every field list's field average and when it was tested (the
                            library's Forge line)
    last_note(entry, results_dir=None)
                            the last field run's note of this list, or None (never a group
                            run's)

The optional space/public/visible arguments select a member's field: its own
space plus spaces accepted by public(space_id), then visible(deck_id) filters
the viewer's opponents and their notes. keep(result) filters saved numbers and
ratings. product_notes=False hides home product diagnostics from outsiders.
Callers on the page supply all these checks; command-line defaults retain home's
field even when the entry is a member's deck. No filtered field is cached.

The field is worked out again for every call (decks.list_decks() and products/status.csv): it's
cheap, and a deck file edited a moment ago counts at once. decklab/simulation.json's "field"
section ({"Constructed": {"add": [...], "remove": [...]}, "Commander": {...}}, each name
"<deck id>[@version]") adds lists the rules leave out (a Beginner Box pairing, a product whose
"intact" is still blank) and takes lists out (a house deck built from a precon that's also kept
whole).
"""
import json
import re
import threading
import time
import traceback

from . import common, deck_identity, engine, lifecycle, lists, runner, saved, seqstats, views
from .common import ForgeError


def _split_deck_id(deck_id):
    parts = (deck_id or "").split("/")
    if len(parts) >= 2 and parts[0] in ("casual", "commander", "product", "pairing"):
        return "home", parts[0], "/".join(parts[1:])
    if len(parts) >= 3 and parts[1] in ("casual", "commander", "product", "pairing"):
        return parts[0], parts[1], "/".join(parts[2:])
    return "home", "", deck_id or ""


def _space_of(deck_id):
    return _split_deck_id(deck_id)[0]

BUDGETS = ("quick", "standard", "thorough")
BUDGET_GAMES = {"quick": None, "standard": 400, "thorough": 800}   # APT's games per opponent (None: the floor only)
ENGINE_CHANGED = "The engine changed during this run: play it again."
NO_OPPONENTS = "There's no other deck in the {fmt} field for it to play."
BUSY_TWICE = "it was being played elsewhere twice, so the field run left it out"
FAILED = "an error in Deck Lab ({name})"
NO_GAMES_PLAYED = "No new games could be played. Every matchup that needed games failed; the server log says why."
NOTES_DIR = "field"             # <card_sha>-<format>-<space>.json; legacy files belong to home
NOTE_WAIT = 30                  # seconds a note waits for another process writing the same file
LOOP_S = 0.2                    # how often the coordinator looks at its pair runs (and reports)
_SPACE_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_notes_lock = threading.Lock()


def _notify_exclusions(observer, method, *args):
    """Best-effort notification to an optional exclusion observer."""
    if observer is None:
        return
    try:
        getattr(observer, method)(*args)
    except Exception:
        try:
            observer.unavailable()
        except Exception:
            pass


def _validate_space(space):
    if space != "home" and not (isinstance(space, str) and _SPACE_RE.match(space)):
        raise ValueError(f"not a space id: {space!r}")
    return space


# ============================================================ the field

def _simulation_edits(fmt, *, exclusions=None):
    """(add, remove) of decklab/simulation.json's field section for fmt: lists of "<deck
    id>[@version]" names; ([], []) when the file or the section is missing, and when it can't be
    read (logged)."""
    from . import pilots            # pilots names the file; it comes before this part
    path = pilots.SIMULATION_FILE
    try:
        path = pilots.simulation_file()
        with open(path, encoding="utf-8-sig") as f:
            found = json.load(f)
    except (OSError, ValueError) as e:
        if isinstance(e, FileNotFoundError) and path == pilots.SIMULATION_FILE:
            _notify_exclusions(exclusions, "configuration", [])
            return [], []
        common._log(f"decklab/simulation.json can't be read, so the field has no edits: {e}")
        _notify_exclusions(exclusions, "unavailable")
        return [], []
    configuration_ok = True
    if exclusions is not None and (not isinstance(found, dict) or
                                   (found.get("field") is not None and not isinstance(found["field"], dict))):
        configuration_ok = False
        _notify_exclusions(exclusions, "unavailable")
    if exclusions is not None and isinstance(found, dict) and isinstance(found.get("field"), dict):
        raw_section = found["field"].get(fmt)
        if raw_section is not None and not isinstance(raw_section, dict):
            configuration_ok = False
            _notify_exclusions(exclusions, "unavailable")
    section = ((found.get("field") if isinstance(found, dict) else None) or {}).get(fmt) or {}
    if not isinstance(section, dict):
        _notify_exclusions(exclusions, "unavailable")
        return [], []
    if exclusions is not None and any(not isinstance(section.get(part, []), list) or
                                      any(not isinstance(name, str) for name in section.get(part, []))
                                      for part in ("add", "remove")):
        configuration_ok = False
        _notify_exclusions(exclusions, "unavailable")
    names = [[name for name in (section.get(part) or []) if isinstance(name, str) and name.strip()]
             for part in ("add", "remove")]
    add, remove = [name.strip() for name in names[0]], [name.strip() for name in names[1]]
    _notify_exclusions(exclusions, "configuration", remove, configuration_ok)
    return add, remove


def _split_name(name):
    """("<deck id>", version or None) of a "<deck id>[@version]" name."""
    deck_id, _, version = name.partition("@")
    return deck_id.strip(), (version.strip() or None)


def _same_id(a, b):
    """True for current/former deck ids and a pairing's halves in either order."""
    return deck_identity.same(a, b)


def _field(fmt, *, space="home", public=None, visible=None, product_notes=True, exclusions=None,
           refused=None):
    """Standalone builds have no household deck library; return ([], notes)."""
    _notify_exclusions(exclusions, "begin")
    add, _remove = _simulation_edits(fmt, exclusions=exclusions)
    notes = []
    for name in add:
        deck_id, _version = _split_name(name)
        owner = _space_of(deck_id)
        if (visible is not None and not visible(deck_id)) or \
                (owner != space and not (space == "home" and public is None) and not (public and public(owner))):
            notes.append("A simulation.json field addition isn't visible and was skipped.")
            continue
        if product_notes or not deck_id.startswith(("product/", "pairing/")):
            notes.append(f"simulation.json adds {name} to the {fmt} field, but there's no such deck that can be read.")
    _notify_exclusions(exclusions, "finish")
    return [], notes


def field_lists(fmt, *, space="home", public=None, visible=None, product_notes=True):
    """The field of a format ("Constructed" or "Commander"): [entry] (section 10.1), sorted by
    title. Every deck file of the format with one list (its Built version when the deck is built
    and has that line, else its target list), and the product decks whose products/status.csv
    row is owned, preordered or ordered with intact "yes"; then simulation.json's field edits. A
    blank intact is "not decided yet", so such a product stays out until the owner sets it."""
    return _field(fmt, space=space, public=public, visible=visible, product_notes=product_notes)[0]


def field_notes(fmt, *, space="home", public=None, visible=None, product_notes=True):
    """Why lists that would be in fmt's field aren't (section 10.1), as sentences."""
    return _field(fmt, space=space, public=public, visible=visible, product_notes=product_notes)[1]


def _opponents(entry, names, field):
    """opponents() over a field already worked out: never the house deck itself, nor a list
    identical to it (the same card_sha: a mirror, such as a deck that is exactly a gauntlet
    precon)."""
    sha = entry.get("card_sha")
    out = [e for e in field if not _same_id(e["id"], entry["id"]) and not (sha and e.get("card_sha") == sha)]
    if names is None:
        return out
    wanted = [_split_name(name) for name in names if name and name.strip()]
    unknown = [name for name, (deck_id, version) in zip(names, wanted)
               if not any(_same_id(e["id"], deck_id) and version in (None, e["version"]) for e in out)]
    if unknown:
        raise ValueError(f"Not in the {lists.fmt_for(entry['kind'])} field as an opponent: {', '.join(unknown)}.")
    return [e for e in out if any(_same_id(e["id"], deck_id) and version in (None, e["version"])
                                  for deck_id, version in wanted)]


def opponents(entry, opponents=None, *, space="home", public=None, visible=None, product_notes=True,
              fail_closed=False):
    """entry's opponents in the field of its format (section 10.1): the field minus every list
    with entry's deck id, so entry can be any list (a field list, an owned-only list, a product
    deck). opponents, a list of "<deck id>[@version]" names, limits them to those (ValueError,
    with a sentence, for a name that isn't one of them). With fail_closed (a run about to start), a
    ForgeError when field choices can't be read."""
    return _opponents(entry, opponents, _run_field_lists(lists.fmt_for(entry["kind"]), fail_closed, space=space,
                                                         public=public, visible=visible, product_notes=product_notes))


def _run_field_lists(fmt, fail_closed, **options):
    """field_lists(fmt, **options); with fail_closed, a ForgeError instead while no run may start."""
    refused = []
    found = _field(fmt, refused=refused, **options)[0]
    if fail_closed and refused:
        raise ForgeError(refused[0])
    return found


# ============================================================ saved numbers

def _games(result):
    return views._games(result) if result is not None else []


def _run_counts(entry, result):
    """(games, entry's wins, games without a winner) that the run which saved result last added:
    the games of its run record, and the wins and others of the batches with that run's ordinal
    (a v2 result's batches carry it as "n"). Wins and others are None for a result whose batches
    don't say which run played them (one saved by the v1 runner). Never totals: the result may
    have games of another run (the page's, or ones saved under the key before this run)."""
    runs = result.get("runs") or []
    if not runs:
        return 0, None, None
    played = runs[-1].get("played") or 0
    if not isinstance(result.get("seeds"), dict):
        return played, None, None
    ordinal = len(runs) - 1
    games = [g for b in result.get("batches", []) if b.get("n") == ordinal for g in b.get("games", [])]
    p = views._perspective(result, entry["card_sha"])
    return played, sum(1 for g in games if g["w"] == p), sum(1 for g in games if g["w"] is None)


def _dedup_pairs(entry, opps, results_dir, *, keep=None, extra=None):
    pairs, seen = [], set()
    for o in opps:
        ps = _pair_state(entry, o, results_dir, keep=keep)
        if ps["key"] not in seen:
            seen.add(ps["key"])
            pairs.append({**ps, "opponent": o, **(extra or {})})
    return pairs


def _pair_state(entry, opponent, results_dir, *, keep=None):
    """What's saved of entry against opponent with today's engine: {"key", "n", "pi",
    "meaningful", "result"}."""
    key = lists.matchup_key(entry, opponent)
    result = saved.load(key, results_dir)
    if result is not None and keep is not None and not keep(result):
        result = None
    return _numbers({"key": key}, entry, result)


def _numbers(pair, entry, result):
    """pair with "n", "pi", "meaningful" and "result" from a saved result (None: nothing yet)."""
    games = _games(result)
    pi = None
    if games:
        p = views._perspective(result, entry["card_sha"])
        try:
            pi = seqstats.decided_share(games, p)["pi"]
        except NotImplementedError:
            pi = None
    pair.update(n=len(games), pi=pi, meaningful=result is None or not views._not_meaningful(result), result=result)
    return pair


# ============================================================ budgets and plans

def _budget(budget):
    """(floor, target, fixed) for a budget: floor the games every opponent is brought up to
    first, target APT's games per opponent (None: no APT), fixed True for "fixed:N" (every
    opponent topped up to N, no APT). ValueError for a budget that isn't one."""
    if isinstance(budget, str) and budget in BUDGETS:
        return seqstats.FIELD_FLOOR, BUDGET_GAMES[budget], False
    if isinstance(budget, str) and budget.startswith("fixed:") and budget[6:].isdigit() and int(budget[6:]) >= 1:
        return int(budget[6:]), None, True
    if isinstance(budget, str) and budget.isascii() and budget.isdigit():
        budget = int(budget)
    if isinstance(budget, int) and not isinstance(budget, bool) and budget >= 1:
        target = min(budget, seqstats.FIELD_CAP)
        return min(seqstats.FIELD_FLOOR, target), target, False
    raise ValueError(f"A field budget is one of {', '.join(BUDGETS)}, fixed:<games> or a number of games, "
                     f"not {budget!r}.")


def _per_opponent(budget):
    """The games per opponent a budget aims at (the page's "about 400 games a deck")."""
    floor, target, _ = _budget(budget)
    return target if target is not None else floor


def _alloc_left(pairs, floor, target):
    """APT games still to play: target per meaningful opponent less what they have (each counted
    up to FIELD_CAP, and at least the floor once it's played)."""
    if target is None:
        return 0
    counted = [p for p in pairs if p["meaningful"] and not p.get("dropped")]
    have = sum(min(max(p["n"], floor), seqstats.FIELD_CAP) for p in counted)
    return max(0, target * len(counted) - have)


def plan(entry, budget, results_dir=None, opponents=None, *, space="home", public=None, visible=None,
         keep=None, product_notes=True, opponent_entries=None):
    """What a field run of entry with budget would play now (nothing plays): {"budget",
    "per_opponent", "floor", "allocate" (APT's games, not yet given to opponents), "new_games",
    "pairs": [{"opponent": entry, "key", "have", "floor", "games"}]}, each pair's "games" its
    floor games plus an even share of APT's (for time estimates)."""
    floor, target, fixed = _budget(budget)
    opps = _opponents(entry, opponents, list(opponent_entries) if opponent_entries is not None else field_lists(
        lists.fmt_for(entry["kind"]), space=space, public=public, visible=visible, product_notes=product_notes))
    pairs = _dedup_pairs(entry, opps, results_dir, keep=keep)
    for p in pairs:
        p["floor_games"] = max(0, floor - p["n"])
    allocate = _alloc_left(pairs, floor, None if fixed else target)
    counted = [p for p in pairs if p["meaningful"]] or pairs
    share = allocate / len(counted) if counted else 0
    out = []
    for p in pairs:
        games = p["floor_games"] + (round(share) if p in counted and allocate else 0)
        out.append({"opponent": p["opponent"], "key": p["key"], "have": p["n"], "floor": p["floor_games"],
                    "games": games})
    return {"budget": budget, "per_opponent": _per_opponent(budget), "floor": sum(p["floor_games"] for p in pairs),
            "allocate": allocate, "new_games": sum(p["floor_games"] for p in pairs) + allocate, "pairs": out}


# ============================================================ the field run

def _who(e):
    return {"id": e["id"], "version": e["version"], "title": e["title"]}


def _inflight_setting():
    try:
        value = int(common._settings().get("forge_field_inflight") or 4)
    except (TypeError, ValueError, OSError):
        value = 4
    return max(1, value)


def _notes_path(entry, results_dir, *, space="home", legacy=False):
    _validate_space(space)
    suffix = "" if legacy else f"-{space}"
    return common._results_dir(results_dir) / NOTES_DIR / f"{entry['card_sha']}-{lists.fmt_for(entry['kind'])}{suffix}.json"


@lifecycle.writing("entry", "note")
def _append_note(entry, results_dir, note, *, space="home"):
    """Append a field run's note to <results_dir>/field/<card_sha>-<format>-<space>.json as
    runner.update_result writes a result: under the file's lock (runner._claim, waiting up to
    NOTE_WAIT seconds for another process), read, add, written whole. A note that can't be
    written is logged."""
    path = _notes_path(entry, results_dir, space=space)
    deadline = time.monotonic() + NOTE_WAIT
    with _notes_lock:
        while True:
            try:
                lock = runner._claim(path.parent, path.stem)
                break
            except ForgeError as e:
                if str(e) != runner.BUSY or time.monotonic() > deadline:
                    common._log(f"A field run's note couldn't be saved in {path.parent}: {e}")
                    return
                time.sleep(0.2)
        try:
            try:
                found = json.loads(path.read_text(encoding="utf-8"))
                runs = found.get("runs") if isinstance(found, dict) and isinstance(found.get("runs"), list) else []
            except (OSError, ValueError):
                runs = []
            runs.append(note)
            common._write_atomic(path, json.dumps({"runs": runs}, ensure_ascii=False, separators=(",", ":")))
        except OSError as e:
            common._log(f"A field run's note couldn't be saved as {path}: {e}")
        finally:
            runner._release(lock, path.parent / f"{path.stem}.lock")


def last_note(entry, results_dir=None, *, space="home", visible=None, keep=None):
    """The last field run's note of entry's list in its format (section 10.3), or None."""
    path = _notes_path(entry, results_dir, space=space)
    if not path.exists() and space == "home":
        path = _notes_path(entry, results_dir, legacy=True)
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    runs = found.get("runs") if isinstance(found, dict) else None
    # A historical group run's note isn't a run of the whole field.
    runs = [r for r in runs if not (isinstance(r, dict) and "group" in r)] if isinstance(runs, list) else None
    note = runs[-1] if isinstance(runs, list) and runs and isinstance(runs[-1], dict) else None
    if note is None or (visible is not None and not visible((note.get("deck") or {}).get("id", ""))):
        return None
    if keep is not None:
        kept = {key for key in (note.get("per_opponent") or {}) if
                (result := saved.load(key, results_dir)) is not None and keep(result)}
        old_counts = note.get("per_opponent") or {}
        note["per_opponent"] = {key: value for key, value in old_counts.items() if key in kept}
        note["dropped"] = {key: value for key, value in (note.get("dropped") or {}).items() if key in kept}
        if len(kept) != len(old_counts):
            # Totals, errors and timing also describe the now-hidden opponents.
            for key in ("planned", "played", "wall_s", "error"):
                note.pop(key, None)
    return note


class _FieldRun:
    """One field run's coordinator (run_field): its pairs, what's playing, and the progress
    detail of section 10.3. Pair runs are threads that call runner.run; everything they change
    is under self.lock."""

    def __init__(self, entry, opps, budget, by, progress, results_dir, session, seed_base, log_dir, log_every,
                 inflight, keep=None):
        self.entry, self.budget, self.by, self.progress = entry, budget, by, progress
        self.results_dir, self.session, self.seed_base = results_dir, session, seed_base
        self.log_dir, self.log_every, self.inflight = log_dir, log_every, inflight
        self.floor, self.target, self.fixed = _budget(budget)
        self.lock = threading.Lock()
        self.finished = []              # (pair, outcome, value) handed back by pair threads
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.threads = []
        self.pairs = _dedup_pairs(
            entry, opps, results_dir, keep=keep,
            extra={"fixed_key": None, "dropped": None, "busy": 0, "waiting": False, "playing": False,
                   "done": 0, "total": 0, "wins": 0, "other": 0, "run_games": 0,
                   "run_done": 0, "run_wins": 0, "run_other": 0},
        )
        for p in self.pairs:
            p["floor_need"] = max(0, self.floor - p["n"])
            p["total"] = p["floor_need"]
        self.phase = "floor"
        self.planned = sum(p["floor_need"] for p in self.pairs) + _alloc_left(
            self.pairs, self.floor, None if self.fixed else self.target)
        self.played = 0
        self.error = None
        self.stopped_by = None

    # ------------------------------------------------------------ progress

    def detail(self):
        with self.lock:
            pairs = {}
            for p in self.pairs:
                pairs[p["key"]] = {"opponent": _who(p["opponent"]), "done": p["done"] + p["run_done"],
                                   "total": max(p["total"], p["done"] + p["run_done"]),
                                   "wins": p["wins"] + p["run_wins"], "other": p["other"] + p["run_other"],
                                   "playing": p["playing"]}
                if p["dropped"]:
                    pairs[p["key"]]["dropped"] = p["dropped"]
            done = sum(p["done"] + p["run_done"] for p in self.pairs)
            return done, {"budget": self.budget, "phase": self.phase, "deck": _who(self.entry), "pairs": pairs}

    def report(self):
        done, detail = self.detail()
        total = max(self.planned, done)
        if self.progress is not None:
            self.progress(done, total, detail)

    # ------------------------------------------------------------ pair runs

    def _pair_progress(self, pair):
        mine = 0 if self.entry["card_sha"] <= pair["opponent"]["card_sha"] else 1

        def progress(done, total, detail):
            if self.stopping.is_set():
                raise common.Stopped("Stopped")
            wins = (detail or {}).get("wins") or [0, 0]
            with self.lock:
                pair["run_done"], pair["run_wins"] = done, wins[mine]
                pair["run_other"] = (detail or {}).get("other", 0)
        return progress

    def _play(self, pair, games):
        """A pair run's thread: runner.run, its outcome handed back to the coordinator."""
        kwargs = {}
        if self.log_dir is not None:
            kwargs = {"log_dir": self.log_dir, "log_every": self.log_every}
        try:
            result = runner.run(self.entry, pair["opponent"], games, by=self.by, progress=self._pair_progress(pair),
                                results_dir=self.results_dir, pool=self.session, exact=True,
                                seed_base=self.seed_base, **kwargs)
            outcome = ("done", result)
        except ForgeError as e:
            outcome = ("busy", None) if str(e) == runner.BUSY else ("forge", str(e))
        except common.STOPS as e:
            outcome = ("stopped", e)
        except Exception as e:      # a bug: logged, and the other opponents go on
            common._log(f"A field run's games of {self.entry['title']} against {pair['opponent']['title']} "
                        f"failed:\n{traceback.format_exc()}")
            outcome = ("bug", FAILED.format(name=type(e).__name__))
        with self.lock:
            self.finished.append((pair, games, *outcome))
        self.wake.set()

    def start(self, pair, games):
        with self.lock:
            pair["playing"] = True
            pair["run_games"], pair["run_done"], pair["run_wins"], pair["run_other"] = games, 0, 0, 0
            pair["total"] = max(pair["total"], pair["done"]) + (games if self.phase == "allocate" else 0)
        thread = threading.Thread(target=self._play, args=(pair, games), daemon=True,
                                  name=f"field-{pair['opponent']['id']}")
        self.threads.append(thread)
        thread.start()

    def _settle(self, pair, games, outcome, value):
        """A pair run has ended: count its games, check its key, and drop it or mark it waiting
        for its one retry (a BUSY pair, tried again once nothing else plays)."""
        with self.lock:
            pair["playing"] = False
            if outcome == "done":
                result = value
                pair["busy"] = 0
                if pair["fixed_key"] is None:
                    pair["fixed_key"] = result.get("key")
                    if result.get("key") != pair["key"]:
                        # Saved under another key than today's engine gave before the run (an engine
                        # that was still being worked out): the pair's games are that result's.
                        pair["key"] = result.get("key")
                elif result.get("key") != pair["fixed_key"]:
                    self.error = ENGINE_CHANGED
                if result.get("key") == pair["fixed_key"]:
                    _numbers(pair, self.entry, result)
                # This run's own games, never the result's totals: the result can hold games the
                # page added between two pair runs, or ones saved under the key before this run.
                new, wins, other = _run_counts(self.entry, result)
                if wins is None:
                    wins, other = pair["run_wins"], pair["run_other"]
                pair["done"] += new
                pair["wins"] += wins
                pair["other"] += other
                self.played += new
            elif outcome == "stopped":
                saved_games = getattr(value, "saved_games", None) or 0
                pair["done"] += saved_games
                pair["wins"] += pair["run_wins"] if saved_games else 0
                pair["other"] += pair["run_other"] if saved_games else 0
                self.played += saved_games
                by = getattr(value, "by", None)
                if by and self.stopped_by is None:
                    self.stopped_by = by
                self.stopping.set()
            elif outcome == "busy":
                pair["busy"] += 1
                if pair["busy"] > 1:
                    pair["dropped"] = f"couldn't be played: {BUSY_TWICE}"
                else:
                    pair["waiting"] = True
            else:
                pair["dropped"] = f"couldn't be played: {value}"
            pair["run_games"] = pair["run_done"] = pair["run_wins"] = pair["run_other"] = 0
            if pair["dropped"]:
                self.planned = max(self.played, self.planned - max(0, pair["total"] - pair["done"]))
                pair["total"] = pair["done"]

    # ------------------------------------------------------------ the loop

    def _running(self):
        return sum(1 for p in self.pairs if p["playing"])

    def _alloc_rows(self):
        """apt_pick's rows: every pair still in the run, except those waiting for their retry."""
        return [{"id": p["key"], "n": p["n"], "pi": p["pi"], "inflight": p["playing"],
                 "meaningful": p["meaningful"] and not p["dropped"]}
                for p in self.pairs if not p["dropped"] and not p["waiting"]]

    @staticmethod
    def _alloc_retry_games(pair):
        """The games a waiting pair's retry plays in the APT phase: one pick's."""
        return max(0, min(seqstats.FIELD_STEP, seqstats.FIELD_CAP - pair["n"])) if pair["meaningful"] else 0

    def _alloc_starts(self, free):
        """The APT picks to start now: [(pair, games)]. The games a waiting pair's retry will
        play are kept out of what's left for the others."""
        with self.lock:
            left = _alloc_left(self.pairs, self.floor, self.target) - sum(
                p["run_games"] for p in self.pairs if p["playing"]) - sum(
                self._alloc_retry_games(p) for p in self.pairs if p["waiting"] and not p["dropped"])
            if left <= 0 or free <= 0:
                return []
            picks = seqstats.apt_pick(self._alloc_rows(), free)
            by_key = {p["key"]: p for p in self.pairs}
            out = []
            for key in picks:
                pair = by_key.get(key)
                if pair is None or left <= 0:
                    continue
                games = min(seqstats.FIELD_STEP, seqstats.FIELD_CAP - pair["n"], left)
                if games > 0:
                    out.append((pair, games))
                    left -= games
            return out

    def _retry_waiting(self, games_for):
        """Start the retries of the pairs waiting after a BUSY (each is tried once more), as
        many as inflight allows; called once nothing else plays or is left to start. True while
        a retry started or is still waiting."""
        free = self.inflight - self._running()
        busy = False
        for pair in self.pairs:
            if not pair["waiting"]:
                continue
            if pair["dropped"]:
                pair["waiting"] = False
                continue
            if free <= 0:
                busy = True
                continue
            with self.lock:
                pair["waiting"] = False
                games = games_for(pair)
                if self.phase == "allocate":
                    games = min(games, _alloc_left(self.pairs, self.floor, self.target))
            if games > 0:
                self.start(pair, games)
                free -= 1
                busy = True
        return busy

    def run(self):
        """Play the floor, then APT rounds; returns when nothing is left to play or the run
        stops. A BUSY pair waits, left out of the floor queue and APT's picks, until nothing
        else plays or is left to start; then it's tried once more. Raises common.Stopped,
        common.Stopped or KeyboardInterrupt (the run's own) after every pair run has saved."""
        floor = [(p, p["floor_need"]) for p in self.pairs if p["floor_need"] > 0]
        interrupt = None
        while True:
            try:
                self.wake.wait(LOOP_S)
                self.wake.clear()
                with self.lock:
                    finished, self.finished = self.finished, []
                for pair, games, outcome, value in finished:
                    self._settle(pair, games, outcome, value)
                    if outcome == "stopped" and interrupt is None and not self.error:
                        interrupt = value       # a pair run stopped on its own (DECKLAB_STOP_FILE, say)
                if self.error:
                    self.stopping.set()
                if not self.stopping.is_set():
                    free = self.inflight - self._running()
                    while free > 0 and self.phase == "floor" and floor:
                        pair, games = floor.pop(0)
                        if games > 0 and not pair["dropped"] and not pair["playing"]:
                            self.start(pair, games)
                            free -= 1
                    if (self.phase == "floor" and not floor and not self._running()
                            and not self._retry_waiting(lambda p: max(0, self.floor - p["n"]))):
                        if self.fixed or self.target is None:
                            break
                        self.phase = "allocate"
                        with self.lock:
                            self.planned = self.played + _alloc_left(self.pairs, self.floor, self.target)
                    if self.phase == "allocate":
                        for pair, games in self._alloc_starts(self.inflight - self._running()):
                            self.start(pair, games)
                        if (not self._running() and not self._alloc_starts(1)
                                and not self._retry_waiting(self._alloc_retry_games)):
                            break
                elif not self._running():
                    break
                self.report()
            except common.STOPS as e:
                # The page's Stop (the job's progress raised), the server stopping, or Ctrl+C:
                # every pair run stops at its next progress call and saves its finished games.
                if interrupt is None:
                    interrupt = e
                    if getattr(e, "by", None) and self.stopped_by is None:
                        self.stopped_by = e.by
                self.stopping.set()
                with common._interrupts_held():
                    for thread in self.threads:
                        while thread.is_alive():
                            thread.join(0.2)
                    with self.lock:
                        finished, self.finished = self.finished, []
                    for pair, games, outcome, value in finished:
                        self._settle(pair, games, outcome, value)
                break
            except BaseException:
                # A bug here: stop the pair runs (each saves its games) before it goes on up.
                self.stopping.set()
                for thread in self.threads:
                    thread.join()
                raise
        for thread in self.threads:
            thread.join()
        with self.lock:
            finished, self.finished = self.finished, []
        for pair, games, outcome, value in finished:
            self._settle(pair, games, outcome, value)
        return interrupt


@lifecycle.writing("entry", "opponents")
def run_field(entry, budget="standard", *, by, progress=None, results_dir=None, pool=None, local=False,
              seed_base=None, log_dir=None, log_every=1, inflight=None, opponents=None, space="home",
              public=None, visible=None, keep=None, product_notes=True, opponent_entries=None, note_extra=None):
    """Play entry against the field of its format (section 10.3): a floor of games against each
    opponent (FIELD_FLOOR, or fewer for a smaller budget), then APT rounds (seqstats.apt_pick, each
    pick FIELD_STEP games) until the budget's games are played. Each pair is an ordinary matchup
    run (runner.run, exact=True) under its own key, stream and base, so its games stay that
    matchup's results; at most inflight pair runs at once (config forge_field_inflight), each on
    its own thread, all in one pool session (the server's pool in the server; pool and local as
    runner.run's). progress(done, total, detail) gets the new games, the plan's new games and
    section 10.3's detail.

    A pair whose run is already being played (runner.BUSY) is tried again once, after the
    others; a ForgeError drops that opponent ("couldn't be played: <sentence>"); a run that comes
    back under another key than the pair's first stops the field run (ENGINE_CHANGED, raised as a
    ForgeError once every pair run has saved). Stop (progress raising), common.Stopped or
    Ctrl+C stops every pair run (each saves its finished games), writes the note and is raised
    again, with "saved_games".

    Returns the note appended to <results_dir>/field/<card_sha>-<format>-<space>.json: {"when", "by",
    "budget", "planned", "played", "wall_s", "stopped", "per_opponent": {key: games played},
    "deck": {"id", "version", "title"}, "dropped": {key: sentence}, "error": sentence or None}.
    ValueError for a budget or opponent names that don't suit, ForgeError when the field has no
    opponent for it or home's saved field choices can't be read (it fails closed, E3-S23).
    opponent_entries, when given, replace the field (the gauntlet's sample; no field policy applies);
    note_extra, a dict, is added to the note (the gauntlet's sample id and catalogue sha). A run
    that drops opponents without playing any new games saves its note, then raises ForgeError;
    already-complete matchups and stopped runs are not failures."""
    from . import pool as pools         # pool.py comes after lists; field comes after both
    _budget(budget)
    fmt = lists.fmt_for(entry["kind"])
    opps = _opponents(entry, opponents, list(opponent_entries) if opponent_entries is not None else
                      _run_field_lists(fmt, True, space=space, public=public, visible=visible,
                                       product_notes=product_notes))
    if not opps:
        raise ForgeError(NO_OPPONENTS.format(fmt=fmt))
    inflight = int(inflight) if inflight is not None else _inflight_setting()
    if inflight < 1:
        raise ValueError("inflight must be at least 1")
    when, began = common._now(), time.monotonic()
    with pools.session(local=local) if pool is None else _given(pool) as session:
        coordinator = _FieldRun(entry, opps, budget, by, progress, results_dir, session, seed_base, log_dir,
                                log_every, inflight, keep=keep)
        coordinator.report()
        interrupt = coordinator.run()
        if interrupt is None:
            try:
                coordinator.report()        # the finished pairs, none playing
            except common.STOPS:
                pass                        # Stop pressed as the last games ended: they're all saved
    dropped = [p for p in coordinator.pairs if p["dropped"]]
    if interrupt is None and not coordinator.error and not coordinator.played and dropped:
        reasons = {p["dropped"].removeprefix("couldn't be played: ") for p in dropped}
        # The same failure for every attempted pair commonly names an unsupported card in the
        # tested list. Existing job visibility and API path scrubbing still apply to this error.
        error = f"No new games could be played. {next(iter(reasons))}" if len(reasons) == 1 else NO_GAMES_PLAYED
        coordinator.error = error if len(error) <= 1000 else error[:997] + "..."
        # Failed pairs may have no saved result: keep every reason in the local log as well.
        common._log(f"No new games could be played in the run of {entry['title']}:\n" + "\n".join(
            f"{p['opponent']['title']}: {p['dropped']}" for p in dropped))
    note = {"when": when, "by": by, "budget": budget, "planned": coordinator.planned, "played": coordinator.played,
            "wall_s": round(time.monotonic() - began, 1), "stopped": interrupt is not None,
            "per_opponent": {p["key"]: p["done"] for p in coordinator.pairs}, "deck": _who(entry),
            "dropped": {p["key"]: p["dropped"] for p in coordinator.pairs if p["dropped"]},
            "error": coordinator.error}
    if interrupt is not None and coordinator.stopped_by:
        note["stopped_by"] = coordinator.stopped_by
    note.update(note_extra or {})
    _append_note(entry, results_dir, note, space=space)
    if interrupt is not None:
        try:
            interrupt.saved_games = coordinator.played
        except (AttributeError, TypeError):
            pass
        raise interrupt
    if coordinator.error:
        raise ForgeError(coordinator.error)
    return note


from .field_view import (  # noqa: E402
    _given,
    _side_id, _bt_data, _rating, _r, _rows, _row, _average, view, averages,
)
