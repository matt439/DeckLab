"""Experiment spec validation, override set helpers, and list/pilot/seat helpers.

experiment.py keeps the layout planner, runner, and shared constants; this module
reads shared bindings through runtime so patches on experiment.<name> reach every caller.
"""
import json
import math
from pathlib import Path

from .. import experiment as runtime
from ..common import ForgeError, forge_name, norm


# ============================================================ the spec

def load_spec(path):
    """An experiment spec read from a JSON file and checked (section 12.1): the module
    docstring's shape, with every arm's keys filled in. ValueError with a sentence when it
    can't be read or doesn't fit."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError(f"The experiment spec {path} can't be read ({runtime.common._os_reason(e)}).") from None
    except ValueError as e:
        raise ValueError(f"The experiment spec {path} isn't JSON ({e}).") from None
    return check_spec(data)


def check_spec(data):
    """A spec (a dict, as in the JSON file) checked and filled in: {"name", "games", "pairs",
    "control": {"results_dir", "logs_dir"}, "arms": {name: {"overrides": [sets] or None,
    "replace_adopted", "pilots": {deck: {"profile", "switches"}}, "sides": "a"/"b"/None,
    "seeds": {"stream_from", "seat_of"} or None, "config": {...} or None}}, "cards": {name:
    {"cast_target", "turn_target"}}, "measures": [...]}. ValueError with a sentence."""
    if not isinstance(data, dict):
        raise ValueError("An experiment spec is a JSON object.")
    unknown = sorted(set(data) - {"name", "games", "pairs", "control", "arms", "cards", "measures"})
    if unknown:
        raise ValueError(f"The experiment spec has keys it doesn't know: {', '.join(unknown)}.")
    name = data.get("name")
    if not isinstance(name, str) or not runtime.NAME_RE.fullmatch(name):
        raise ValueError("The experiment's name must be letters, digits, '-', '_' or '.' (up to 64).")
    games = data.get("games")
    if type(games) is not int or games < 1:
        raise ValueError("The experiment's games must be a whole number of 1 or more.")
    pairs = data.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("The experiment needs pairs: a list of [deck, deck].")
    seen = set()
    for pair in pairs:
        if not (isinstance(pair, list) and len(pair) == 2 and all(isinstance(d, str) and d for d in pair)):
            raise ValueError(f"A pair is [deck, deck], not {pair!r}.")
        if tuple(sorted(pair)) in seen:         # either order is one control (_control_key) and one arm key
            raise ValueError(f"The pair {pair!r} is listed twice.")
        seen.add(tuple(sorted(pair)))
    control = data.get("control") or {}
    if not isinstance(control, dict) or set(control) - {"results_dir", "logs_dir"} \
            or not all(v is None or isinstance(v, str) for v in control.values()):
        raise ValueError("The control is {\"results_dir\": folder, \"logs_dir\": folder}.")
    arms = data.get("arms")
    if not isinstance(arms, dict) or not arms:
        raise ValueError("The experiment needs arms.")
    checked = {}
    for arm, how in arms.items():
        checked[arm] = _check_arm(arm, how)
    cards = data.get("cards") or {}
    if not isinstance(cards, dict):
        raise ValueError("The cards are {name: {\"cast_target\", \"turn_target\"}}.")
    named = {}
    for card, targets in cards.items():
        if not isinstance(card, str) or not card.strip() or not isinstance(targets, dict) \
                or set(targets) - {"cast_target", "turn_target"}:
            raise ValueError(f"The card {card!r} needs {{\"cast_target\", \"turn_target\"}}.")
        cast, turn = targets.get("cast_target"), targets.get("turn_target")
        if cast is not None and not (_number(cast) and 0 < cast <= 1):
            raise ValueError(f"{card}'s cast_target must be a share from 0 to 1.")
        if turn is not None and not (_number(turn) and turn > 0):
            raise ValueError(f"{card}'s turn_target must be a turn above 0.")
        named[card] = {"cast_target": cast, "turn_target": turn}
    measures = data.get("measures") or list(runtime.MEASURES)
    if not isinstance(measures, list) or set(measures) - set(runtime.MEASURES):
        raise ValueError(f"The measures are some of {', '.join(runtime.MEASURES)}.")
    return {"name": name, "games": games, "pairs": [list(p) for p in pairs],
            "control": {"results_dir": control.get("results_dir"), "logs_dir": control.get("logs_dir")},
            "arms": checked, "cards": named, "measures": [m for m in runtime.MEASURES if m in measures]}


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _check_arm(arm, how):
    if not isinstance(arm, str) or not runtime.NAME_RE.fullmatch(arm) or arm in runtime.RESERVED:
        raise ValueError(f"An arm's name must be letters, digits, '-', '_' or '.', and not one of "
                         f"{', '.join(map(repr, runtime.RESERVED))} (the results folder's own): {arm!r}.")
    if not isinstance(how, dict):
        raise ValueError(f"The arm {arm!r} is a JSON object.")
    # A checked arm (check_spec's answer) reads as it was given: its empty keys left out.
    how = {k: v for k, v in how.items()
           if v is not None and not (k == "replace_adopted" and v is False) and not (k == "pilots" and v == {})}
    unknown = sorted(set(how) - set(runtime.ARM_KEYS))
    if unknown:
        raise ValueError(f"The arm {arm!r} has keys it doesn't know: {', '.join(unknown)}.")
    if not any(k in how for k in ("overrides", "pilots", "seeds", "config")):
        raise ValueError(f"The arm {arm!r} changes nothing: give it overrides, pilots, seeds or config.")
    out = {"overrides": None, "replace_adopted": bool(how.get("replace_adopted", False)), "pilots": {},
           "sides": how.get("sides"), "seeds": None, "config": None}
    if "overrides" in how:
        sets = how["overrides"]
        if not isinstance(sets, list) or not all(isinstance(s, str) for s in sets) or len(set(sets)) != len(sets):
            raise ValueError(f"In the arm {arm!r}, overrides are a list of set names.")
        known = _sets()
        missing = [s for s in sets if s not in known]
        if missing:
            raise ValueError(f"The arm {arm!r} names override sets sets.json doesn't have: {', '.join(missing)}.")
        out["overrides"] = list(sets)
    elif "replace_adopted" in how:
        raise ValueError(f"The arm {arm!r} has replace_adopted without overrides.")
    if "pilots" in how:
        given = how["pilots"]
        if not isinstance(given, dict) or not given:
            raise ValueError(f"In the arm {arm!r}, pilots are {{deck: {{\"profile\", \"switches\"}}}}.")
        for deck, pilot in given.items():
            out["pilots"][deck] = _check_pilot(arm, deck, pilot)
    if out["sides"] not in (None, "a", "b"):
        raise ValueError(f"In the arm {arm!r}, sides is \"a\" or \"b\".")
    if out["sides"] is not None and not out["pilots"]:
        raise ValueError(f"The arm {arm!r} has sides without pilots.")
    if "seeds" in how:
        given = how["seeds"]
        stream_from = given.get("stream_from") if isinstance(given, dict) else None
        seat_of = given.get("seat_of") if isinstance(given, dict) else None
        if not (isinstance(stream_from, list) and len(stream_from) == 2 and all(isinstance(d, str) for d in stream_from)
                and stream_from[0] != stream_from[1] and seat_of in stream_from) or set(given) - {"stream_from",
                                                                                                    "seat_of"}:
            raise ValueError(f"In the arm {arm!r}, seeds are {{\"stream_from\": [deck, deck], "
                             "\"seat_of\": one of them}.")
        out["seeds"] = {"stream_from": list(stream_from), "seat_of": seat_of}
    if "config" in how:
        if not isinstance(how["config"], dict) or not how["config"]:
            raise ValueError(f"In the arm {arm!r}, config is {{setting: value}}.")
        out["config"] = dict(how["config"])
    return out


def _check_pilot(arm, deck, pilot):
    if not isinstance(deck, str) or not deck or not isinstance(pilot, dict) or set(pilot) - {"profile", "switches"}:
        raise ValueError(f"In the arm {arm!r}, the pilot for {deck!r} is {{\"profile\", \"switches\"}}.")
    profile = pilot.get("profile", runtime.pilots.DEFAULT_PROFILE)
    switches = pilot.get("switches", [])
    if not isinstance(profile, str) or not profile or not isinstance(switches, list) \
            or not all(isinstance(s, str) and s for s in switches):
        raise ValueError(f"In the arm {arm!r}, the pilot for {deck!r} is {{\"profile\": a name, \"switches\": [ids]}}.")
    return {"profile": profile, "switches": sorted(set(switches))}


def _spec(spec):
    """A spec given as a path or a dict, checked."""
    return runtime.load_spec(spec) if isinstance(spec, (str, Path)) else runtime.check_spec(spec)


# ============================================================ override sets (sets.json)

def _sets():
    """sets.json's sets: {name: {"status", "files": {file: {"card", ...}}}}. overrides.load_sets
    (E3) when it's built, else the file as it is."""
    try:
        return runtime.overrides.load_sets()["sets"]
    except NotImplementedError:
        return json.loads(runtime.overrides.SETS_FILE.read_text(encoding="utf-8"))["sets"]


def _adopted():
    """The adopted sets, in sets.json's order."""
    try:
        return list(runtime.overrides.adopted())
    except NotImplementedError:
        return [name for name, s in _sets().items() if s.get("status") == "adopted"]


def _set_cards(names):
    """The cards (norm()'d Forge names) the sets' files are for."""
    found = _sets()
    return {norm(f["card"]) for name in names for f in (found.get(name) or {}).get("files", {}).values()
            if isinstance(f, dict) and f.get("card")}


def _arm_sets(how, adopted):
    """The sets an arm plays with (runner.run's override_sets), or None for the real folder's."""
    if how["overrides"] is None:
        return None
    if how["replace_adopted"]:
        return list(how["overrides"])
    return list(adopted) + [s for s in how["overrides"] if s not in adopted]


def _changed_cards(how, adopted):
    """The cards whose script the arm's sets change against the adopted ones."""
    sets = _arm_sets(how, adopted)
    if sets is None:
        return set()
    on, off = set(sets) - set(adopted), set(adopted) - set(sets)
    return _set_cards(on) | _set_cards(off)


def _set_targets(how, adopted):
    """{card: cast_target or None} of the files of the sets an arm changes against the adopted
    ones (sets.json's names and cast_target): the cards an override arm is judged on."""
    sets = _arm_sets(how, adopted)
    if sets is None:
        return {}
    changed = (set(sets) - set(adopted)) | (set(adopted) - set(sets))
    found = _sets()
    out = {}
    for name in [s for s in list(adopted) + list(sets) if s in changed]:
        for f in (found.get(name) or {}).get("files", {}).values():
            if isinstance(f, dict) and f.get("card"):
                target = f.get("cast_target")
                out[f["card"]] = target if _number(target) else out.get(f["card"])
    return out


def _arm_cards(spec, how, adopted):
    """(the cards an arm's numbers are given for, {card: {"cast_target", "turn_target"}}): an
    override arm's are its changed sets' cards (the spec's targets first, then sets.json's);
    any other arm's are the spec's cards."""
    if how["overrides"] is None:
        return sorted(spec["cards"]), {c: dict(t) for c, t in spec["cards"].items()}
    targets = {}
    for card, cast in _set_targets(how, adopted).items():
        given = spec["cards"].get(card) or {}
        targets[card] = {"cast_target": given.get("cast_target") if given.get("cast_target") is not None else cast,
                         "turn_target": given.get("turn_target")}
    return sorted(targets), targets


# ============================================================ lists, pilots and seats

def _entry(ref):
    """The playable entry and pilot for a current deck id, optionally followed by @target.
    Raise ForgeError when that list cannot be found."""
    with runtime.lists.one_snapshot():
        return _entry_read(ref)


def _entry_read(ref):
    clean = ref[len("file:"):] if isinstance(ref, str) and ref.startswith("file:") else ref
    if isinstance(clean, str) and clean.lower().endswith(".dck"):
        try:
            found = runtime.lists.entry_from_dck(clean)
        except FileNotFoundError:
            raise ForgeError(f"There's no deck file called {clean}.") from None
        except (OSError, ValueError) as e:
            raise ForgeError(f"The deck file {clean} can't be read ({e}).") from None
        if not found["card_count"]:
            raise ForgeError(f"The deck file {clean} has no cards in [Main] or [Commander].")
        return found
    deck_id, _, _version = ref.partition("@")
    raise ForgeError(f"There's no deck {deck_id!r} (an experiment pair).")


def _list_cards(entry_):
    """The norm()'d Forge names of an entry's Main and Commander cards."""
    cards = entry_.get("cards") or {}
    return {norm(forge_name(name)) for section in ("Commander", "Main") for _, name in cards.get(section, [])}


def _pilot_of(entry_):
    found = entry_.get("pilot") or runtime.pilots.DEFAULT_PILOT
    return {"profile": found.get("profile") or runtime.pilots.DEFAULT_PROFILE,
            "switches": sorted(found.get("switches") or [])}


def _pilot_for(how, ref, index):
    """The arm's pilot for pair element index (ref), or None: a pilot named by the deck id, or
    by "<deck id>@<version>" (which wins); only element sides when the arm says so."""
    if not how["pilots"] or (how["sides"] is not None and "ab".index(how["sides"]) != index):
        return None
    deck_id = ref.partition("@")[0]
    version = ref.partition("@")[2] or "target"
    return how["pilots"].get(f"{deck_id}@{version}") or how["pilots"].get(ref) or how["pilots"].get(deck_id)


def _side_list(entry_, eng):
    """An entry's side list (section 4.1): engine.side_list when E3 has built it, else what R's
    runner._side_list stands in with: [card_sha, its pilot's profile, the profile's SHA-256], and
    the pilot's switches when it has any."""
    built = getattr(runtime.engine, "side_list", None)
    if built is not None:
        try:
            return built(entry_, eng)
        except NotImplementedError:
            pass
    pilot = _pilot_of(entry_)
    side = [entry_["card_sha"], pilot["profile"], ((eng or {}).get("ai_sha") or {}).get(pilot["profile"])]
    return side + [pilot["switches"]] if pilot["switches"] else side


def _arm_sides(entries, eng=None):
    """[side of entries[0], side of entries[1]] in the result runner.run saves for them: runner's
    own order (R's runner._ordered) when it has one, else Python's sort of the side lists with a
    None ai_sha as "" (R's sort key), so lists of two card_shas keep wave 2's card_sha order and a
    tie keeps the order given."""
    ordered = getattr(runtime.runner, "_ordered", None)
    if ordered is not None and eng is not None:
        first = ordered(entries[0], entries[1], eng)[0]
        return [0, 1] if first is entries[0] else [1, 0]
    keys = [["" if part is None else part for part in _side_list(e, eng)] for e in entries]
    return [0, 1] if keys[0] <= keys[1] else [1, 0]


def _control_side(result, entry_, index):
    """The side of a pair's element index (entry_) in a control result: the side with its
    card_sha; in a mirror, side index (section 11.3: a variant of a mirror pairs with side 0)."""
    shas = [s["card_sha"] for s in result["sides"]]
    if shas[0] != shas[1]:
        return shas.index(entry_["card_sha"])
    return index


def _stored_side(result, entry_, index, guess):
    """The side of a pair's element index (entry_) in an arm's saved result: by card_sha, or in a
    mirror by the stored sides' pilots (guess when they don't tell)."""
    sides = result["sides"]
    shas = [s["card_sha"] for s in sides]
    if shas[0] != shas[1]:
        return shas.index(entry_["card_sha"])
    stored = [s.get("pilot") for s in sides]
    if all(isinstance(p, dict) for p in stored):
        mine = _pilot_of(entry_)
        matches = [i for i, p in enumerate(stored)
                   if p.get("profile") == mine["profile"] and sorted(p.get("switches") or []) == mine["switches"]]
        if len(matches) == 1:
            return matches[0]
    return guess


def _flip(control_flip, control_side, arm_side):
    """The arm's flip that gives the list on the control's control_side, which is the arm's
    arm_side, the same seat in every game g (section 11.3: f = (f_C + beta + nu) mod 2)."""
    return (int(control_flip) + control_side + arm_side) % 2


def _seat_side(arm_side, arm_flip, control_flip):
    """The control's side that holds the arm's arm_side's seat in every game."""
    return arm_side ^ int(arm_flip) ^ int(control_flip)
