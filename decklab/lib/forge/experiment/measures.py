"""Experiment measure aggregation and recommendation builders.

Split out of decklab.lib.forge.experiment (which re-exports every symbol here).
"""
from pathlib import Path

from . import CONTROL, _games, _layout
from .analysis import _arm_measures, _blocking_error, _paired, _speed, _strata, _timeouts
from .logs import read_logs
from .spec import (
    _arm_cards, _arm_sides, _control_side, _list_cards, _seat_side, _spec, _stored_side,
)
from .. import cardlog, common, overrides, saved, seqstats, views
from ..common import _now, norm

# ============================================================ measures

def measures(spec, *, results_dir=None, logs_dir=None, control_dir=None, control_logs_dir=None, only=None, games=None,
             entries=None, eng=None):
    """The measures per arm against the control, and the recommendations (sections 12.3-12.4),
    from what's saved: {"experiment", "games", "results_dir", "arms": {arm: {"kind": "override",
    "pilot" or "other", "pairs": [{"pair", "key", "control_key", "perspective", "games": {"arm",
    "control", "paired", "logged"}, "matchup": paired_diff's answer (+ "clearly_negative"),
    "mirror": {"value", "low", "high"} or None, "speed", "timeouts", "errors"}], "pooled":
    {"matchup", "speed", "timeouts", "errors"}, "cards": {card: {...}}, "recommendation":
    "adopt" / "dont_adopt" / "more_games" / None, "why": [sentences], "games_per_pair"}},
    "skipped": [{"arm", "pair", "why"}]}."""
    spec = _spec(spec)
    lay = _layout(spec, results_dir=results_dir, logs_dir=logs_dir, control_dir=control_dir,
                  control_logs_dir=control_logs_dir, only=only, games=games, entries=entries, eng=eng)
    arms = {arm: how for arm, how in spec["arms"].items() if not only or arm in only}
    cards_of = {arm: _arm_cards(spec, how, lay["adopted"]) for arm, how in arms.items()}
    every_card = sorted({c for cards, _ in cards_of.values() for c in cards})    # one reading of each log
    log_cache = {}
    out = {"experiment": spec["name"], "games": lay["games"], "results_dir": str(lay["results"]),
           "measures": spec["measures"], "arms": {}, "skipped": []}
    for arm, how in arms.items():
        items = [i for i in lay["items"] if i["arm"] == arm]
        out["skipped"] += [{"arm": arm, "pair": i["pair"], "why": i["skipped"]} for i in items if i["skipped"]]
        cards, targets = cards_of[arm]
        needs_logs = bool(cards) or how["overrides"] is not None
        pairs = [_pair_measures(item, lay, cards, every_card, log_cache, needs_logs)
                 for item in items if not item["skipped"]]
        out["arms"][arm] = _arm_measures(how, pairs, cards, targets)
    return out


def _logs_for(folder, key, flip, names, cache, games):
    """read_logs of a result's logs (<folder>/<key>/) for the games numbered games[0] to games[1],
    read once a measures() call."""
    if folder is None or games is None:
        return {}
    path = Path(folder) / key
    found = cache.get((str(path), flip, games))
    if found is None:
        found = read_logs(path, flip, names, games)
        cache[(str(path), flip, games)] = found
    return found


def _pair_measures(item, lay, cards, names, cache, needs_logs=True):
    control = lay["controls"][item["control"]]
    found = saved.load(item["key"], lay["results"] / item["arm"])
    row = {"pair": item["pair"], "key": item["key"], "control_key": control["key"], "perspective": item["pair"][
        item["perspective"]], "changes": item.get("changes", []), "games": {"arm": 0, "control": 0, "paired": 0,
                                                                            "logged": 0},
           "matchup": None, "mirror": None, "speed": None, "timeouts": None, "errors": None, "cards": {}}
    if found is None or control["result"] is None:
        return row
    numbers = set(control["numbers"])
    cgames = {g["g"]: g for g in _games(control["result"]) if g["g"] in numbers}
    seed = lay["controls"][item["seed_control"]]
    seed_numbers = set(seed["numbers"])
    agames = {g["g"]: g for g in _games(found) if g["g"] in seed_numbers}
    row["games"]["arm"], row["games"]["control"] = len(agames), len(cgames)
    guess = _arm_sides(item["entries"], lay["eng"])
    p = item["perspective"]
    a_sides = [_stored_side(found, item["entries"][i], i, guess[i]) for i in (0, 1)]
    if item["entries"][0]["card_sha"] == item["entries"][1]["card_sha"]:
        c_sides = [_seat_side(a_sides[i], found["seeds"]["flip"], control["result"]["seeds"]["flip"]) for i in (0, 1)]
    else:
        c_sides = [_control_side(control["result"], item["entries"][i], i) for i in (0, 1)]
    common_g = sorted(set(cgames) & set(agames))
    row["games"]["paired"] = len(common_g)
    cg, ag = [cgames[g] for g in common_g], [agames[g] for g in common_g]
    diff = _paired(cg, ag, c_sides[p], a_sides[p])
    row["matchup"] = diff
    if found["sides"][0]["card_sha"] == found["sides"][1]["card_sha"] and "pilot" in item.get("changes", []):
        rate = views.balanced(*_strata(list(agames.values()), a_sides[p]))
        row["mirror"] = {"value": rate[0], "low": rate[1], "high": rate[2]} if rate else None
    row["speed"] = {"arm": _speed(found, list(agames.values())), "control": _speed(control["result"], cg)}
    row["timeouts"] = {"arm": _timeouts(list(agames.values())), "control": _timeouts(list(cgames.values()))}
    # The logs only matter for named cards and for an override arm's new errors (section 12.4).
    span = (min(control["numbers"]), max(control["numbers"])) if control["numbers"] and needs_logs else None
    alogs = _logs_for(lay["logs"] / item["arm"], item["key"], found["seeds"]["flip"], names, cache, span)
    clogs = _logs_for(control["logs"], control["key"], control["result"]["seeds"]["flip"], names, cache, span)
    if control["source"] == "control_dir" and not clogs:
        clogs = _logs_for(lay["logs"] / CONTROL, control["key"], control["result"]["seeds"]["flip"], names, cache,
                          span)
    aerr = sorted({e for g in agames if g in alogs for e in alogs[g]["errors"]})
    cerr = sorted({e for g in cgames if g in clogs for e in clogs[g]["errors"]})
    new = [e for e in aerr if e not in cerr]
    row["errors"] = {"arm": aerr, "control": cerr, "new": new,
                     "new_blocking": [e for e in new if _blocking_error(e, cards)],
                     "new_games": {e: sum(1 for g in agames if g in alogs and e in alogs[g]["errors"]) for e in new},
                     "arm_error_games": sum(1 for g in agames.values() if g.get("r") == "error"),
                     "control_error_games": sum(1 for g in cgames.values() if g.get("r") == "error")}
    logged = [g for g in common_g if g in alogs and g in clogs]
    row["games"]["logged"] = len(logged)
    row["cards"] = _card_numbers(item, cards, logged, alogs, clogs, cgames, agames, a_sides, c_sides)
    return row


def _card_numbers(item, cards, logged, alogs, clogs, cgames, agames, a_sides, c_sides):
    """Per named card, per element of the pair whose list holds it: the per-game numbers both
    arms' logs give, for _card_measures to pool."""
    out = {}
    for card in cards:
        key = norm(card)
        units = []
        for i in (0, 1):
            if key not in _list_cards(item["entries"][i]):
                continue
            unit = {"element": i, "games": []}
            for g in logged:
                a, c = alogs[g], clogs[g]
                if a["cards"] is None or c["cards"] is None:
                    continue
                arow = a["cards"][a_sides[i]].get(key) or [0] * 10
                crow = c["cards"][c_sides[i]].get(key) or [0] * 10
                unit["games"].append({"g": g, "arm": arow, "control": crow,
                                      "arm_lost": a["lost"][a_sides[i]].get(key) or [0, 0],
                                      "control_lost": c["lost"][c_sides[i]].get(key) or [0, 0],
                                      "arm_game": agames[g], "control_game": cgames[g]})
            unit["arm_side"], unit["control_side"] = a_sides[i], c_sides[i]
            units.append(unit)
        if units:
            out[card] = units
    return out
